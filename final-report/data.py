"""Read only the requested match split and reuse the checked progress features."""

import csv
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT = Path(__file__).resolve().parent
ROOT = PROJECT.parent
PROGRESS = ROOT / "progress-report"
OUT = ROOT / "output" / "final-project"
DATA = PROGRESS / "data" / "high_diamond_ranked_10min.csv"
SPLITS = PROGRESS / "results" / "split_assignments.csv"
EXPECTED_COUNTS = {"train": 6915, "validation": 1482, "test": 1482}
sys.path.insert(0, str(PROGRESS / "code"))
from run_experiments import CORE, OBJECTIVES, VISION, feature_frame

FEATURES = CORE + OBJECTIVES


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def save_json(path, payload):
    Path(path).write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def split_ids():
    split = pd.read_csv(SPLITS)
    assert split.gameId.is_unique and split.split.value_counts().to_dict() == EXPECTED_COUNTS
    return {name: set(split.loc[split.split == name, "gameId"]) for name in EXPECTED_COUNTS}


def load_matches(name):
    ids = split_ids()[name]
    with DATA.open(newline="", encoding="utf-8-sig") as file:
        # Rows outside this split are never interpreted beyond the join key.
        data = pd.DataFrame(row for row in csv.DictReader(file) if int(row["gameId"]) in ids)
    data = data.apply(pd.to_numeric)
    assert data.gameId.is_unique and set(data.gameId) == ids
    assert set(data.blueWins) == {0, 1} and np.isfinite(data.to_numpy()).all()
    checks = (("blueGoldDiff", "TotalGold"), ("blueExperienceDiff", "TotalExperience"))
    for column, suffix in checks:
        np.testing.assert_array_equal(data[column], data["blue" + suffix] - data["red" + suffix])
    return data


def design(data):
    return feature_frame(data)[FEATURES].to_numpy()


def match_predictions(data, probabilities):
    frame = data[["gameId", "blueWins", "blueTotalGold", "redTotalGold", "blueTotalExperience",
                  "redTotalExperience", "blueKills", "redKills", "blueDragons", "redDragons",
                  "blueHeralds", "redHeralds"]].copy()
    frame["gold_diff"] = data["blueTotalGold"] - data["redTotalGold"]
    frame["xp_diff"] = data["blueTotalExperience"] - data["redTotalExperience"]
    for key, p in probabilities.items():
        assert len(p) == len(data) and np.isfinite(p).all() and ((p >= 0) & (p <= 1)).all()
        frame[key] = p
    return frame
