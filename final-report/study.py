"""Rehearse validation, record the frozen protocol, or score the reserved test split."""

import argparse
import hashlib
import subprocess
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import torch

from analysis import BOOTSTRAPS, COVERAGES, evaluate, validation_threshold
from data import DATA, FEATURES, OUT, PROGRESS, PROJECT, ROOT, SPLITS, design, digest, load_matches, match_predictions, read_json, save_json
from develop import probabilities, verify_pilot
from models import GRIDS, SEED

PROTOCOL = PROJECT / "protocol.json"
SOURCES = tuple(PROJECT / n for n in ("data.py", "models.py", "develop.py", "analysis.py", "study.py",
                                     "verify.py", "diagnostics.py", "requirements.txt")
                ) + (PROGRESS / "code" / "run_experiments.py",)


def source_hashes():
    return {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_text(encoding="utf-8").encode()).hexdigest()
            for p in SOURCES}


def development_artifacts():
    log = read_json(OUT / "development.json")
    assert log["dataset_sha256"] == digest(DATA) and log["split_sha256"] == digest(SPLITS)
    assert log["features"] == FEATURES and log["grids"] == GRIDS and log["test_evaluated"] is False
    model = joblib.load(OUT / "models.joblib")
    validation = pd.read_csv(OUT / "validation_predictions.csv", float_precision="round_trip")
    return log, model, validation


def rehearse():
    torch.set_num_threads(1)
    _, bundle, frame = development_artifacts()
    verify_pilot(frame)
    valid = load_matches("validation")
    np.testing.assert_array_equal(frame.gameId, valid.gameId)
    x = design(valid)
    recomputed = probabilities(bundle, x)
    for key, p in recomputed.items():
        np.testing.assert_allclose(p, frame[key], rtol=0, atol=1e-12)
    tau = validation_threshold(frame)
    train = load_matches("train")
    quartiles = np.quantile(abs(train.blueGoldDiff), [0.25, 0.5, 0.75]).tolist()
    evaluate(frame, tau, quartiles, bundle["fixed_lr"], x, OUT / "validation")
    save_json(OUT / "validation" / "review.json", {
        "threshold": tau, "gold_quartiles": quartiles,
        "predictions_sha256": digest(OUT / "validation_predictions.csv"),
        "models_sha256": digest(OUT / "models.joblib"),
        "source_sha256": source_hashes(),
    })
    print("Validation rehearsal complete; no test scores calculated.")


def freeze():
    log, _, _ = development_artifacts()
    review = read_json(OUT / "validation" / "review.json")
    assert review["source_sha256"] == source_hashes()
    assert review["models_sha256"] == digest(OUT / "models.joblib")
    assert review["predictions_sha256"] == digest(OUT / "validation_predictions.csv")
    protocol = {
        "primary": "Fixed, uncalibrated core+objectives logistic minus raw gold at ceil(0.25*n) coverage",
        "primary_cutoff_source": "25% chosen after inspecting the saved validation pilot; test remained reserved",
        "dataset_sha256": log["dataset_sha256"], "split_sha256": log["split_sha256"],
        "versions": log["versions"], "features": FEATURES, "seed": SEED,
        "coverage_points": COVERAGES, "bootstrap_pairs": BOOTSTRAPS,
        "tie_break": "Descending score then ascending gameId; raw gold calls red on an exact tie",
        "probability_tie_break": "Probability >= 0.5 calls blue",
        "threshold_rule": "Threshold is the 371st highest fixed-logistic confidence on validation, inclusive",
        "threshold": review["threshold"], "gold_quartiles": review["gold_quartiles"],
        "grids": GRIDS, "selected_and_calibrators": {
            k: {field: v[field] for field in ("selected", "outer", "calibrator")}
            for k, v in log["tuning"].items()},
        **{k: review[k] for k in ("models_sha256", "predictions_sha256", "source_sha256")},
    }
    if PROTOCOL.exists():
        raise FileExistsError("A protocol is already present; review it before replacing it.")
    save_json(PROTOCOL, protocol)
    print(f"Frozen protocol written to {PROTOCOL}; commit it before scoring test.")


def commit_of_protocol():
    checked = subprocess.run(["git", "-C", str(ROOT), "show", "HEAD:final-report/protocol.json"],
                             check=True, capture_output=True, text=True, encoding="utf-8")
    import json
    assert json.loads(checked.stdout) == read_json(PROTOCOL), "Frozen protocol must be committed unchanged"
    return subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()


def test():
    torch.set_num_threads(1)
    receipt = OUT / "test" / "run_started.json"
    assert not receipt.exists(), "Test has already been started for this output directory."
    revision = commit_of_protocol()
    protocol = read_json(PROTOCOL)
    assert protocol["source_sha256"] == source_hashes()
    assert protocol["models_sha256"] == digest(OUT / "models.joblib")
    assert protocol["predictions_sha256"] == digest(OUT / "validation_predictions.csv")
    assert protocol["dataset_sha256"] == digest(DATA) and protocol["split_sha256"] == digest(SPLITS)
    assert protocol["features"] == FEATURES and protocol["coverage_points"] == list(COVERAGES)
    assert protocol["seed"] == SEED and protocol["bootstrap_pairs"] == BOOTSTRAPS
    log, bundle, valid = development_artifacts()
    assert protocol["versions"] == log["versions"]
    assert protocol["threshold"] == validation_threshold(valid)
    assert all(spec["calibrator"] == bundle["families"][key]["calibrator"]
               for key, spec in protocol["selected_and_calibrators"].items())
    receipt.parent.mkdir(parents=True, exist_ok=True)
    with receipt.open("x", encoding="utf-8") as f:
        f.write(f'{{"frozen_commit": "{revision}", "protocol_sha256": "{digest(PROTOCOL)}"}}\n')
    holdout = load_matches("test")
    assert not set(holdout.gameId) & set(valid.gameId)
    x = design(holdout)
    frame = match_predictions(holdout, probabilities(bundle, x))
    evaluate(frame, protocol["threshold"], protocol["gold_quartiles"], bundle["fixed_lr"], x, receipt.parent)
    save_json(receipt.parent / "run_complete.json", {**read_json(receipt), "test_rows": len(holdout),
                                                     "test_evaluated": True})
    print(f"One reserved-test evaluation complete. Protocol commit: {revision}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("validation", "freeze", "test"))
    stage = parser.parse_args().stage
    {"validation": rehearse, "freeze": freeze, "test": test}[stage]()
