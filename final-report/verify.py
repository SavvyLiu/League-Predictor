"""Independently reconstruct recorded decisions from the CSV and saved scores."""

import argparse
import math

import numpy as np
import pandas as pd
from scipy.special import expit

from data import DATA, FEATURES, OUT, PROJECT, SPLITS, digest, load_matches, read_json, split_ids


def verify(stage):
    path = OUT / stage
    frame = pd.read_csv(path / "predictions.csv", float_precision="round_trip").set_index("gameId")
    raw = load_matches(stage).set_index("gameId").loc[frame.index]
    expected = split_ids()
    log = read_json(OUT / "development.json")
    assert digest(DATA) == log["dataset_sha256"] and digest(SPLITS) == log["split_sha256"]
    held = [i for fold in log["oof_folds"] for i in fold["held_ids"]]
    assert len(held) == len(set(held)) == 6915 and set(held) == expected["train"]
    assert frame.index.is_unique and set(frame.index) == expected[stage]
    np.testing.assert_array_equal(raw.blueWins, frame.blueWins)
    np.testing.assert_array_equal(raw.blueTotalGold - raw.redTotalGold, frame.gold_diff)
    np.testing.assert_array_equal(raw.blueTotalExperience - raw.redTotalExperience, frame.xp_diff)
    if stage == "test":
        protocol = read_json(PROJECT / "protocol.json")
        assert read_json(path / "run_complete.json")["protocol_sha256"] == digest(PROJECT / "protocol.json")
        tau = protocol["threshold"]
    else:
        tau = read_json(path / "review.json")["threshold"]
        assert np.isclose(tau, sorted(np.maximum(frame.fixed_lr, 1 - frame.fixed_lr), reverse=True)[370])

    results = pd.read_csv(path / "model_metrics.csv").set_index("model")
    swaps = pd.read_csv(path / "decision_swaps.csv")
    n, y = len(frame), frame.blueWins
    share = (.25, .50, 1.0)

    def ordering(score):
        # Use Python sorting independent of the NumPy production ranking.
        return sorted(frame.index, key=lambda game_id: (-score.loc[game_id], game_id))

    def integrated_error(order, correct):
        wrong = 0
        prefixes = []
        for i, game_id in enumerate(order, 1):
            wrong += not correct.loc[game_id]
            prefixes.append(wrong / i)
        return np.mean(prefixes)

    gold_order = ordering(frame.gold_diff.abs())
    picks = frame.gold_diff > 0
    np.testing.assert_array_equal(picks, frame.gold_pick)
    for s in share:
        k = math.ceil(n * s)
        assert set(frame.index[frame[f"gold_call_{round(s * 100)}"]]) == set(gold_order[:k])
    fixed_confidence = np.maximum(frame.fixed_lr, 1 - frame.fixed_lr)
    for row in swaps.itertuples(index=False):
        order = gold_order if row.rank == "gold" else ordering(fixed_confidence)
        correct = (picks if row.pick == "gold" else (frame.fixed_lr >= .5)) == y
        k = math.ceil(row.target_coverage * n)
        assert row.n == k and row.correct == correct.loc[order[:k]].sum()
        assert np.isclose(row.accuracy, row.correct / k)
        assert np.isclose(row.aurc, integrated_error(order, correct))

    for key, row in results.iterrows():
        p = frame[key]
        conf = np.maximum(p, 1 - p)
        order = ordering(conf)
        correct = (p >= .5) == y
        selected = conf >= tau
        np.testing.assert_array_equal(frame[key + "_pick"], p >= .5)
        np.testing.assert_array_equal(frame[key + "_threshold"], selected)
        assert row.threshold_calls == selected.sum() and row.threshold_correct == (selected & correct).sum()
        if selected.any():
            assert np.isclose(row.threshold_accuracy, correct[selected].mean())
        else:
            assert np.isnan(row.threshold_accuracy)
        assert np.isclose(row.threshold_coverage, selected.mean())
        assert np.isclose(row.accuracy, correct.mean())
        assert np.isclose(row.brier, ((p - y) ** 2).mean())
        loss = -np.log(np.clip(np.where(y == 1, p, 1 - p), np.finfo(float).eps, 1)).mean()
        assert np.isclose(row.log_loss, loss)
        assert np.isclose(row.aurc, integrated_error(order, correct))
        for s in share:
            key_percent = round(s * 100)
            k = math.ceil(n * s)
            assert set(frame.index[frame[f"{key}_call_{key_percent}"]]) == set(order[:k])
            assert np.isclose(row[f"accuracy_{key_percent}"], correct.loc[order[:k]].mean())
    for family in ("logistic", "mlp"):
        np.testing.assert_array_equal(frame[family + "_raw_pick"], frame[family + "_cal_pick"])
        assert np.isclose(results.loc[family + "_raw", "aurc"], results.loc[family + "_cal", "aurc"])
    cases = read_json(path / "error_analysis.json")["examples"]
    for row in cases.values():
        if row is None:
            continue
        assert list(row["logit_contributions"]) == FEATURES
        assert row["gameId"] in frame.index
        assert np.isclose(expit(row["intercept"] + sum(row["logit_contributions"].values())),
                          frame.loc[row["gameId"], "fixed_lr"])
    delta = read_json(path / "paired_intervals.json")
    for key, result in delta.items():
        assert result["lo95"] <= result["hi95"]
        chosen = 0.25 if key == "aurc" else int(key.split("_")[-1]) / 100
        a = swaps[(swaps["rank"] == "gold") & (swaps["pick"] == "gold") & (swaps.target_coverage == chosen)].iloc[0]
        b = swaps[(swaps["rank"] == "model") & (swaps["pick"] == "model") & (swaps.target_coverage == chosen)].iloc[0]
        metric = "aurc" if key == "aurc" else "accuracy"
        assert np.isclose(result["difference"], b[metric] - a[metric])
    print(f"PASS {stage}: split membership, all coverage flags, all rule counts, probability scores, AURC, and logit cases.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("validation", "test"))
    verify(parser.parse_args().stage)
