"""Fit the shared nine-feature model comparison and training-only calibrators."""

import time
from itertools import product

import numpy as np
import torch
from scipy.optimize import minimize_scalar
from scipy.special import expit, logit
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits
from torch import nn

SEED = 42
EPS = 1e-9
GRIDS = {
    "logistic": [{"C": c} for c in (0.01, 0.1, 1.0, 10.0)],
    "forest": [
        {"max_depth": depth, "min_samples_leaf": leaf, "max_features": features}
        for (depth, leaf), features in product(((6, 20), (10, 10)), ("sqrt", 1.0))
    ],
    "boosting": [
        {"max_leaf_nodes": leaves, "learning_rate": lr}
        for leaves, lr in product((7, 15), (0.03, 0.08))
    ],
    "mlp": [
        {"dropout": p, "weight_decay": decay}
        for p, decay in product((0.0, 0.15), (1e-4, 0.01))
    ],
}


def logistic(C=1.0):
    return make_pipeline(
        StandardScaler(),
        LogisticRegression(C=C, solver="lbfgs", max_iter=2000, tol=1e-6, random_state=SEED),
    )


def make_network(n_features, dropout):
    return nn.Sequential(
        nn.Linear(n_features, 32), nn.ReLU(), nn.Dropout(dropout),
        nn.Linear(32, 16), nn.ReLU(), nn.Linear(16, 1), nn.Flatten(0),
    )


def fit_mlp(x, y, params):
    torch.manual_seed(SEED)
    scaler = StandardScaler().fit(x)
    features = torch.tensor(scaler.transform(x), dtype=torch.float32)
    labels = torch.tensor(y, dtype=torch.float32)
    network = make_network(x.shape[1], params["dropout"])
    optimizer = torch.optim.AdamW(network.parameters(), lr=0.001, weight_decay=params["weight_decay"])
    criterion = nn.BCEWithLogitsLoss()
    rng = torch.Generator().manual_seed(SEED)
    network.train()
    for _ in range(40):
        for rows in torch.randperm(len(y), generator=rng).split(256):
            optimizer.zero_grad(set_to_none=True)
            loss = criterion(network(features[rows]), labels[rows])
            loss.backward()
            optimizer.step()
    network.eval()
    # Store plain arrays so the bundle does not depend on pickling a torch class.
    return {"scaler": scaler, "dropout": params["dropout"],
            "state": {k: v.detach().numpy().copy() for k, v in network.state_dict().items()}}


def fit(family, x, y, params):
    if family == "mlp":
        return fit_mlp(x, y, params)
    if family == "logistic":
        model = logistic(**params)
    elif family == "forest":
        model = RandomForestClassifier(n_estimators=160, random_state=SEED, n_jobs=4, **params)
    elif family == "boosting":
        model = HistGradientBoostingClassifier(
            max_iter=150, min_samples_leaf=30, l2_regularization=1.0,
            early_stopping=False, random_state=SEED, **params,
        )
    else:
        raise ValueError(f"Unknown model family: {family}")
    with threadpool_limits(limits=2):
        return model.fit(x, y)


def raw_scores(family, fitted, x):
    if family == "mlp":
        network = make_network(x.shape[1], fitted["dropout"])
        network.load_state_dict({k: torch.from_numpy(v) for k, v in fitted["state"].items()})
        network.eval()
        with torch.no_grad():
            features = torch.tensor(fitted["scaler"].transform(x), dtype=torch.float32)
            return network(features).numpy().astype(float)
    if hasattr(fitted, "decision_function"):
        return fitted.decision_function(x)
    p = fitted.predict_proba(x)[:, 1]
    return logit(np.clip(p, EPS, 1 - EPS))


def select_settings(family, x, y, n_splits):
    folds = list(StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=SEED).split(x, y))
    scores = []
    for params in GRIDS[family]:
        losses = []
        for train, valid in folds:
            model = fit(family, x[train], y[train], params)
            losses.append(log_loss(y[valid], expit(raw_scores(family, model, x[valid]))))
        scores.append({"params": params, "fold_log_losses": losses, "mean_log_loss": float(np.mean(losses))})
    winner = min(scores, key=lambda row: row["mean_log_loss"])
    return winner["params"], scores


def fit_map(family, scores, y):
    if family in ("logistic", "mlp"):
        opt = minimize_scalar(
            lambda a: np.mean(np.logaddexp(0, a * scores) - y * a * scores),
            bounds=(0.05, 10), method="bounded",
        )
        if not opt.success:
            raise RuntimeError("Temperature fit failed")
        return {"method": "temperature", "scale": float(opt.x), "intercept": 0.0}
    sigmoid = LogisticRegression(C=1e6, tol=1e-9, max_iter=2000).fit(scores[:, None], y)
    return {"method": "sigmoid", "scale": float(sigmoid.coef_[0, 0]),
            "intercept": float(sigmoid.intercept_[0])}


def calibrated(scores, spec):
    return expit(spec["scale"] * scores + spec["intercept"])


def fit_study_models(x, y, ids):
    torch.set_num_threads(1)
    outer = list(StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED).split(x, y))
    models, records = {}, {}
    for family in GRIDS:
        started = time.perf_counter()
        oof = np.full(len(y), np.nan)
        assignments = np.zeros(len(y), dtype=int)
        outer_settings = []
        for index, (fit_rows, held_rows) in enumerate(outer, 1):
            assert not set(fit_rows) & set(held_rows)
            params, _ = select_settings(family, x[fit_rows], y[fit_rows], n_splits=3)
            model = fit(family, x[fit_rows], y[fit_rows], params)
            oof[held_rows] = raw_scores(family, model, x[held_rows])
            assignments[held_rows] += 1
            outer_settings.append({"fold": index, "params": params})
            print(f"{family}: calibration fold {index}/5", flush=True)
        assert np.isfinite(oof).all() and np.all(assignments == 1)
        params, search = select_settings(family, x, y, n_splits=5)
        models[family] = {"model": fit(family, x, y, params), "calibrator": fit_map(family, oof, y)}
        records[family] = {"selected": params, "search": search, "outer": outer_settings,
                           "calibrator": models[family]["calibrator"],
                           "runtime_seconds": round(time.perf_counter() - started, 2)}
        print(f"{family}: refitted {params}, {records[family]['runtime_seconds']} s", flush=True)
    return models, records, [
        {"fold": i, "held_ids": [int(game_id) for game_id in ids[held]]}
        for i, (_, held) in enumerate(outer, 1)
    ]
