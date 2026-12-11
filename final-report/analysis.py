"""Selective decisions, paired resampling, and score-based error analysis."""

import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import log_loss, roc_auc_score

from data import FEATURES, save_json
from models import GRIDS, SEED

COVERAGES = (0.25, 0.5, 1.0)
BOOTSTRAPS = 2000
NAMES = {"fixed_lr": "Fixed logistic", "gold_lr": "Gold-only logistic", "train_rate": "Training win rate",
         "logistic": "Tuned logistic", "forest": "Random forest", "boosting": "Gradient boosting", "mlp": "MLP"}


def confidence(p):
    return np.maximum(p, 1 - p)


def rank(score, ids):
    return np.lexsort((ids, -np.asarray(score, dtype=float)))


def risks(correct, order):
    return np.cumsum(~correct[order]) / np.arange(1, len(order) + 1)


def calls(order, size):
    selected = np.zeros(len(order), dtype=bool)
    selected[order[:size]] = True
    return selected


def validation_threshold(frame):
    order = rank(confidence(frame.fixed_lr.to_numpy()), frame.gameId)
    return float(confidence(frame.fixed_lr.to_numpy())[order[math.ceil(0.25 * len(order)) - 1]])


def swap_table(y, gold_pick, model_pick, gold_order, model_order):
    rows = []
    for ranking, order in (("gold", gold_order), ("model", model_order)):
        for pick_name, pick in (("gold", gold_pick), ("model", model_pick)):
            curve = risks(pick == y, order)
            for target in COVERAGES:
                k = math.ceil(target * len(y))
                selected = order[:k]
                rows.append({"rank": ranking, "pick": pick_name, "target_coverage": target,
                             "n": k, "correct": int(np.sum(pick[selected] == y[selected])),
                             "accuracy": float(1 - curve[k - 1]),
                             "aurc": float(curve.mean())})
    return pd.DataFrame(rows)


def paired_intervals(y, gold_pick, model_pick, raw_gold, probability, ids):
    rng = np.random.default_rng(SEED)
    n = len(y)
    positions = [math.ceil(c * n) - 1 for c in COVERAGES]
    samples = np.empty((BOOTSTRAPS, len(positions) + 1))
    gd = gold_pick == y
    md = model_pick == y
    conf = confidence(probability)

    def deltas(ix):
        g = risks(gd[ix], rank(raw_gold[ix], ids[ix]))
        m = risks(md[ix], rank(conf[ix], ids[ix]))
        return np.r_[g[positions] - m[positions], m.mean() - g.mean()]

    observed = deltas(np.arange(n))
    for row in samples:
        row[:] = deltas(rng.integers(0, n, size=n))
    names = [f"accuracy_{round(c * 100)}" for c in COVERAGES] + ["aurc"]
    return {name: {"difference": float(value), "lo95": float(lo), "hi95": float(hi)}
            for name, value, lo, hi in zip(names, observed, *np.quantile(samples, (0.025, 0.975), axis=0))}


def probability_metrics(y, p, order, tau):
    pick = p >= .5
    correct = pick == y
    called = confidence(p) >= tau
    return {
        "accuracy": float(correct.mean()),
        "log_loss": float(log_loss(y, p, labels=[0, 1])),
        "brier": float(np.mean((p - y) ** 2)),
        "roc_auc": float(roc_auc_score(y, p)),
        "aurc": float(risks(correct, order).mean()),
        "threshold_calls": int(called.sum()),
        "threshold_correct": int((correct & called).sum()),
        "threshold_coverage": float(called.mean()),
        "threshold_accuracy": float(correct[called].mean()) if called.any() else None,
    }


def bins(y, p):
    assignment = np.minimum((p * 10).astype(int), 9)
    for k in range(10):
        choose = assignment == k
        if choose.any():
            yield k, int(choose.sum()), float(p[choose].mean()), float(y[choose].mean())


def error_artifacts(frame, y, g, m, gold_order, model_order, quartiles, coef, x, directory):
    n = len(y)
    q = math.ceil(n / 4)
    g_call, m_call = calls(gold_order, q), calls(model_order, q)
    flip = g != m
    confusion = pd.crosstab(pd.Series(y, name="actual"), pd.Series(m.astype(int), name="prediction"))
    confusion.to_csv(directory / "fixed_lr_confusion.csv")
    gdiff, xdiff = frame.gold_diff.to_numpy(), frame.xp_diff.to_numpy()
    gold_bands = np.searchsorted(quartiles, abs(gdiff), side="right")
    group_rows = []
    for band in range(4):
        for label, mask in (("agree", gdiff * xdiff > 0), ("oppose", gdiff * xdiff < 0),
                            ("xp_tied", xdiff == 0)):
            active = (gold_bands == band) & (gdiff != 0) & mask
            group_rows.append({"gold_band": band + 1, "xp": label, "n": int(active.sum()),
                               "gold_correct": int(np.sum((g == y) & active)),
                               "model_correct": int(np.sum((m == y) & active))})
    group_rows.append({"gold_band": "gold_tied", "xp": "any", "n": int(np.sum(gdiff == 0)),
                       "gold_correct": None, "model_correct": int(np.sum((m == y) & (gdiff == 0)))})
    pd.DataFrame(group_rows).to_csv(directory / "gold_bands.csv", index=False)

    groups = {
        "both_called": g_call & m_call, "only_gold_called": g_call & ~m_call,
        "only_model_called": m_call & ~g_call, "full_coverage_flips": flip,
        "model_top_quarter_flips": flip & m_call, "gold_top_quarter_flips": flip & g_call,
    }
    counts = {name: {"n": int(active.sum()), "gold_correct": int(np.sum((g == y) & active)),
                     "model_correct": int(np.sum((m == y) & active))}
              for name, active in groups.items()}
    counts["gold_xp_oppose"] = {k: int(v) for k, v in zip(
        ("n", "gold_correct", "model_correct"),
        (np.sum(gdiff * xdiff < 0), np.sum((gdiff * xdiff < 0) & (g == y)),
         np.sum((gdiff * xdiff < 0) & (m == y))))}
    candidates = [
        ("gold_only_mistake", g_call & ~m_call & (g != y), gold_order),
        ("model_only_correct", m_call & ~g_call & (m == y), model_order),
        ("high_confidence_mistake", m_call & (m != y), model_order),
        ("top_quarter_correct_override", m_call & flip & (m == y), model_order),
        ("full_coverage_correct_override", flip & (m == y), model_order),
        ("full_coverage_wrong_override", flip & (m != y), model_order),
    ]
    examples = {}
    scaler, model = coef.named_steps["standardscaler"], coef.named_steps["logisticregression"]
    terms = scaler.transform(x) * model.coef_[0]
    for label, mask, order in candidates:
        eligible = order[mask[order]]
        if not len(eligible):
            examples[label] = None
            continue
        i = int(eligible[0])
        fields = ("gameId", "blueWins", "gold_diff", "xp_diff", "blueKills", "redKills",
                  "blueDragons", "redDragons", "blueHeralds", "redHeralds")
        example = {key: int(frame[key].iat[i]) for key in fields}
        example.update({"p_blue": float(frame.fixed_lr.iat[i]), "gold_pick": int(g[i]),
                        "model_pick": int(m[i]), "intercept": float(model.intercept_[0]),
                        "logit_contributions": dict(zip(FEATURES, map(float, terms[i])))})
        examples[label] = example
    save_json(directory / "error_analysis.json", {"counts": counts, "examples": examples})


def figures(frame, y, gold_order, raw_gold_pick, directory):
    plt.rcParams.update({"font.size": 9, "axes.spines.top": False,
                         "axes.spines.right": False, "savefig.dpi": 180})
    coverage = np.arange(1, len(y) + 1) / len(y)
    fig, ax = plt.subplots(figsize=(7, 2.6), layout="constrained")
    ax.plot(coverage, risks(raw_gold_pick == y, gold_order), label="Raw gold", color="black", ls="--")
    fixed_p = frame.fixed_lr.to_numpy()
    fixed_order = rank(confidence(fixed_p), frame.gameId)
    ax.plot(coverage, risks((fixed_p >= .5) == y, fixed_order), label="Fixed logistic", color="gray")
    for family in GRIDS:
        p = frame[family + "_raw"].to_numpy()
        curve = risks((p >= .5) == y, rank(confidence(p), frame.gameId))
        ax.plot(coverage, curve, label=NAMES[family])
    for c in COVERAGES[:-1]:
        ax.axvline(c, lw=.65, color=".78")
    ax.set(xlabel="Coverage (fraction of matches called)", ylabel="Error among calls", xlim=(0.02, 1))
    ax.legend(ncol=2, fontsize=7, loc="upper left")
    fig.savefig(directory / "risk_coverage.pdf")
    fig.savefig(directory / "risk_coverage.png")
    plt.close(fig)

    fig, axes = plt.subplots(2, 2, figsize=(7, 3.5), sharex=True, sharey=True, layout="constrained")
    for family, ax in zip(GRIDS, axes.flat):
        ax.plot([0, 1], [0, 1], ls=":", color=".4")
        for kind, symbol in (("raw", "o"), ("cal", "s")):
            data = list(bins(y, frame[family + "_" + kind].to_numpy()))
            ax.plot([row[2] for row in data], [row[3] for row in data], marker=symbol,
                    ms=3, lw=1, label={"raw": "Raw", "cal": "Calibrated"}[kind])
        ax.set(title=NAMES[family], xlim=(0, 1), ylim=(0, 1))
    axes[0, 0].legend(fontsize=7, loc="upper left")
    fig.supxlabel("Predicted probability of a blue win")
    fig.supylabel("Observed fraction of blue wins")
    fig.savefig(directory / "reliability.pdf")
    fig.savefig(directory / "reliability.png")
    plt.close(fig)


def evaluate(frame, tau, quartiles, fixed_lr, x, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    pkeys = ["fixed_lr", "gold_lr", "train_rate"] + [f"{f}_{kind}" for f in GRIDS for kind in ("raw", "cal")]
    y, ids = frame.blueWins.to_numpy(), frame.gameId.to_numpy()
    raw_gold = frame.gold_diff.abs().to_numpy()
    g, m = frame.gold_diff.to_numpy() > 0, frame.fixed_lr.to_numpy() >= .5
    gold_order = rank(raw_gold, ids)
    model_order = rank(confidence(frame.fixed_lr.to_numpy()), ids)
    swap_table(y, g, m, gold_order, model_order).to_csv(directory / "decision_swaps.csv", index=False)
    save_json(directory / "paired_intervals.json",
              paired_intervals(y, g, m, raw_gold, frame.fixed_lr.to_numpy(), ids))
    metrics, selections, reliability = [], {}, []
    selections["gold_pick"] = g.astype(int)
    for c in COVERAGES:
        selections[f"gold_call_{round(c * 100)}"] = calls(gold_order, math.ceil(c * len(y)))
    for key in pkeys:
        p = frame[key].to_numpy()
        order = rank(confidence(p), ids)
        selections[key + "_pick"] = (p >= .5).astype(int)
        selections[key + "_threshold"] = confidence(p) >= tau
        stats = probability_metrics(y, p, order, tau)
        for c in COVERAGES:
            name = f"{key}_call_{round(c * 100)}"
            selections[name] = calls(order, math.ceil(c * len(y)))
            stats[f"accuracy_{round(c * 100)}"] = float(np.mean((p[selections[name]] >= .5) == y[selections[name]]))
        metrics.append({"model": key, **stats})
        reliability.extend((key, *row) for row in bins(y, p))
    errors = pd.DataFrame({key: selections[key + "_pick"] != y for key in
                           ("fixed_lr", "logistic_raw", "forest_raw", "boosting_raw", "mlp_raw")})
    errors.astype(int).T.dot(errors.astype(int)).to_csv(directory / "error_overlap.csv")
    pd.DataFrame(metrics).to_csv(directory / "model_metrics.csv", index=False)
    pd.DataFrame(reliability, columns=["model", "bin", "n", "mean_p", "observed"]).to_csv(
        directory / "reliability_bins.csv", index=False)
    pd.concat([frame, pd.DataFrame(selections, index=frame.index)], axis=1).to_csv(
        directory / "predictions.csv", index=False, float_format="%.17g")
    error_artifacts(frame, y, g, m, gold_order, model_order, quartiles, fixed_lr, x, directory)
    figures(frame, y, gold_order, g, directory)
