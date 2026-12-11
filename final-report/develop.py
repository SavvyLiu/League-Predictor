"""Train the four families and calibrators on training rows, then score validation."""

import platform
import time

import joblib
import numpy as np
import pandas as pd
import scipy
import sklearn
import torch
from scipy.special import expit

from data import DATA, FEATURES, OUT, PROGRESS, SPLITS, design, digest, load_matches, match_predictions, read_json, save_json
from models import GRIDS, SEED, calibrated, fit_study_models, logistic, raw_scores


def probabilities(bundle, x):
    result = {
        "fixed_lr": bundle["fixed_lr"].predict_proba(x)[:, 1],
        "gold_lr": bundle["gold_lr"].predict_proba(x[:, :1])[:, 1],
        "train_rate": np.full(len(x), bundle["train_rate"]),
    }
    for family, item in bundle["families"].items():
        scores = raw_scores(family, item["model"], x)
        result[family + "_raw"] = expit(scores)
        result[family + "_cal"] = calibrated(scores, item["calibrator"])
    return result


def verify_pilot(predictions):
    previous = pd.read_csv(PROGRESS / "results" / "validation_predictions.csv").set_index("gameId")
    assert set(predictions.gameId) == set(previous.index)
    np.testing.assert_allclose(predictions.fixed_lr,
                               previous.loc[predictions.gameId, "core_objectives_probability"], atol=1e-12)
    y = predictions.blueWins.to_numpy()
    gold_order = np.lexsort((predictions.gameId, -predictions.gold_diff.abs()))
    model_order = np.lexsort((predictions.gameId, -(predictions.fixed_lr - 0.5).abs()))
    g = predictions.gold_diff.to_numpy() > 0
    m = predictions.fixed_lr.to_numpy() >= 0.5
    counts = (int(np.sum(g[gold_order[:371]] == y[gold_order[:371]])),
              int(np.sum(m[model_order[:371]] == y[model_order[:371]])))
    assert counts == (324, 337)
    print("Reproduced validation pilot: gold 324/371, fixed LR 337/371.", flush=True)


def main():
    started = time.perf_counter()
    OUT.mkdir(parents=True, exist_ok=True)
    assert digest(DATA) == read_json(PROGRESS / "results" / "data_audit.json")["sha256"]
    assert digest(SPLITS) == read_json(PROGRESS / "results" / "random_forest_config.json")["split_file_sha256"]
    train, valid = load_matches("train"), load_matches("validation")
    x, y, x_valid = design(train), train.blueWins.to_numpy(), design(valid)
    assert not set(train.gameId) & set(valid.gameId)
    bundle = {"fixed_lr": logistic().fit(x, y), "gold_lr": logistic().fit(x[:, :1], y),
              "train_rate": float(y.mean()), "families": {}}
    verify_pilot(match_predictions(valid, probabilities(bundle, x_valid)))
    bundle["families"], tuning, folds = fit_study_models(x, y, train.gameId.to_numpy())
    predictions = match_predictions(valid, probabilities(bundle, x_valid))
    predictions.to_csv(OUT / "validation_predictions.csv", index=False, float_format="%.17g")
    joblib.dump(bundle, OUT / "models.joblib", compress=3)
    save_json(OUT / "development.json", {
        "dataset_sha256": digest(DATA), "split_sha256": digest(SPLITS), "test_evaluated": False,
        "n_train": len(train), "n_validation": len(valid), "features": FEATURES,
        "seed": SEED, "grids": GRIDS, "tuning": tuning, "oof_folds": folds,
        "versions": {"python": platform.python_version(), "numpy": np.__version__,
                     "pandas": pd.__version__, "scipy": scipy.__version__,
                     "scikit-learn": sklearn.__version__, "torch": str(torch.__version__),
                     "joblib": joblib.__version__},
        "elapsed_seconds": round(time.perf_counter() - started, 2),
    })
    print(f"Finished training and validation in {time.perf_counter() - started:.1f}s. Test not scored.")


if __name__ == "__main__":
    main()
