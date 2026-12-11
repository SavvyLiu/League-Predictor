"""Small training/validation sensitivity checks without changing the primary inputs."""

import numpy as np
import pandas as pd
from sklearn.metrics import log_loss
from sklearn.model_selection import StratifiedKFold
from threadpoolctl import threadpool_limits

from data import FEATURES, OUT, VISION, feature_frame, load_matches, save_json
from models import SEED, logistic


def candidate_frames(data):
    features = feature_frame(data)
    features["total_gold"] = data.blueTotalGold + data.redTotalGold
    features["gold_share"] = data.blueTotalGold / features.total_gold
    features["towers"] = data.blueTowersDestroyed - data.redTowersDestroyed
    features["first_blood"] = data.blueFirstBlood - data.redFirstBlood
    return features


def prepare(fit_rows, compare_rows, method):
    a, b = fit_rows.copy(), compare_rows.copy()
    for key in VISION:
        if key not in a:
            continue
        if method == "clip":
            bound = a[key].abs().quantile(.99)
            a[key], b[key] = a[key].clip(-bound, bound), b[key].clip(-bound, bound)
        elif method == "log":
            for part in (a, b):
                part[key] = np.sign(part[key]) * np.log1p(part[key].abs())
    return a, b


def main():
    train, valid = load_matches("train"), load_matches("validation")
    tr, va = map(candidate_frames, (train, valid))
    y, v = train.blueWins.to_numpy(), valid.blueWins.to_numpy()
    choices = [
        ("core_objectives", FEATURES, None), ("vision_raw", FEATURES + VISION, None),
        ("vision_clip", FEATURES + VISION, "clip"), ("vision_log", FEATURES + VISION, "log"),
        ("total_gold", FEATURES + ["total_gold"], None), ("gold_share", FEATURES + ["gold_share"], None),
        ("towers_first_blood", FEATURES + ["towers", "first_blood"], None),
    ]
    rows = []
    with threadpool_limits(limits=2):
        folds = list(StratifiedKFold(5, shuffle=True, random_state=SEED).split(tr, y))
        for name, cols, method in choices:
            losses = []
            for fit_idx, held_idx in folds:
                a, b = prepare(tr.iloc[fit_idx][cols], tr.iloc[held_idx][cols], method)
                model = logistic().fit(a, y[fit_idx])
                losses.append(log_loss(y[held_idx], model.predict_proba(b)[:, 1]))
            a, b = prepare(tr[cols], va[cols], method)
            p = logistic().fit(a, y).predict_proba(b)[:, 1]
            rows.append({"variant": name, "features": len(cols), "cv_log_loss": float(np.mean(losses)),
                         "validation_log_loss": float(log_loss(v, p)),
                         "validation_accuracy": float(np.mean((p >= .5) == v))})
    folder = OUT / "diagnostics"
    folder.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(folder / "ablation.csv", index=False)
    save_json(folder / "training_audit.json", {
        "ward_max_blue": int(train.blueWardsPlaced.max()), "ward_max_red": int(train.redWardsPlaced.max()),
        "ward_over_50_either": int(((train.blueWardsPlaced > 50) | (train.redWardsPlaced > 50)).sum()),
        "ward_over_50_blue": int((train.blueWardsPlaced > 50).sum()),
        "counts_are_unverified": True,
        "combined_gold_mean": float(tr.total_gold.mean()),
        "combined_gold_population_sd": float(tr.total_gold.std(ddof=0)),
        "gold_diff_share_correlation": float(tr.gold.corr(tr.gold_share)),
        "blue_tower_n": int((train.blueTowersDestroyed > 0).sum()),
        "blue_tower_blue_win_fraction": float(train.blueWins[train.blueTowersDestroyed > 0].mean()),
        "used_to_select_primary_features": False,
    })
    print(pd.DataFrame(rows).to_string(index=False))


if __name__ == "__main__":
    main()
