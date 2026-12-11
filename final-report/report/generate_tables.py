"""Build all report tables and headline values from frozen-run results."""

import json
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "output" / "final-project"
TEST = OUT / "test"
TARGET = ROOT / "tmp" / "pdfs" / "final-project"
TARGET.mkdir(parents=True, exist_ok=True)


def get_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def encode(text):
    return str(text).replace("&", r"\&").replace("%", r"\%").replace("_", r"\_")


def table(name, columns, labels, rows):
    content = [r"\begin{tabular}{" + columns + "}", r"\toprule",
               " & ".join(labels) + r" \\", r"\midrule"]
    content += [" & ".join(map(str, row)) + r" \\" for row in rows]
    content += [r"\bottomrule", r"\end{tabular}"]
    (TARGET / (name + ".tex")).write_text("\n".join(content) + "\n", encoding="utf-8")


def pct(p):
    return f"{p * 100:.2f}" + r"\%"


n = pd.read_csv(TEST / "decision_swaps.csv")
intervals = get_json(TEST / "paired_intervals.json")
errors = get_json(TEST / "error_analysis.json")
audit = get_json(OUT / "diagnostics" / "training_audit.json")
proto = get_json(ROOT / "final-report" / "protocol.json")

rows = []
for coverage, part in n.groupby("target_coverage"):
    stats = part.set_index(["rank", "pick"])
    values = [f"{row.correct}/{row.n} ({pct(row.accuracy)})" for row in stats.itertuples()]
    ci = intervals[f"accuracy_{int(coverage * 100)}"]
    rows.append([f"{coverage:.0%}".replace("%", r"\%"), *values,
                 f"{100 * ci['difference']:+.2f} [{100 * ci['lo95']:+.2f}, {100 * ci['hi95']:+.2f}]"])
table("swaps", "lrrrrr",
      ["Coverage", "Gold / gold", "Gold / model", "Model / gold", "Model / model", r"Diff. [95\% CI], pp"], rows)

m = pd.read_csv(TEST / "model_metrics.csv").set_index("model")
labels = {"fixed_lr": "Fixed logistic", "gold_lr": "Gold-only logistic", "train_rate": "Training rate",
          "logistic": "Tuned logistic", "forest": "Random forest", "boosting": "Gradient boosting", "mlp": "MLP"}

rows = []
for key, row in m.iterrows():
    if key.endswith(("_cal", "_raw")):
        family, mode = key.rsplit("_", 1)
        label = labels[family]
        mode = {"cal": "Cal.", "raw": "Raw"}[mode]
    else:
        label, mode = labels[key], "--"
    rows.append([label, mode, pct(row.accuracy), f"{row.log_loss:.4f}", f"{row.brier:.4f}",
                 f"{row.aurc:.4f}", pct(row.accuracy_25), f"{int(row.threshold_calls)}/1482",
                 f"{int(row.threshold_correct)}/{int(row.threshold_calls)} ({row.threshold_accuracy * 100:.1f}\\%)"
                 if row.threshold_calls else "--"])
table("models", "llrrrrrrr", ["Model", "Map", "Acc.", "Log loss", "Brier", "AURC",
                             r"Acc. at 25\%", "Threshold calls", "Correct / calls (acc.)"], rows)

abl = pd.read_csv(OUT / "diagnostics" / "ablation.csv")
names = {"core_objectives": "Core + objectives", "vision_raw": "+ raw vision", "vision_clip": "+ clipped vision",
         "vision_log": "+ signed log vision", "total_gold": "+ combined gold", "gold_share": "+ blue gold share",
         "towers_first_blood": "+ towers and first blood"}
table("ablation", "lrrrr", ["Input variant", "Inputs", "CV loss", "Valid. loss", "Valid. acc."],
      [[names[r.variant], r.features, f"{r.cv_log_loss:.4f}", f"{r.validation_log_loss:.4f}",
        pct(r.validation_accuracy)] for r in abl.itertuples()])

bands = pd.read_csv(TEST / "gold_bands.csv").set_index(["gold_band", "xp"])
display_bands = ["1--757", "758--1,562", "1,563--2,740", "2,741 or more"]
rows = []
for i, lab in enumerate(display_bands, 1):
    a, b = (bands.loc[(str(i), key)] for key in ("agree", "oppose"))
    rows.append([lab, int(a.n), f"{int(a.gold_correct)}/{int(a.n)}", f"{int(a.model_correct)}/{int(a.n)}",
                 int(b.n), f"{int(b.gold_correct)}/{int(b.n)}", f"{int(b.model_correct)}/{int(b.n)}"])
table("bands", "lrrrrrr",
      ["Absolute gold lead", "Agree $n$", "Gold right", "LR right", "Oppose $n$", "Gold right", "LR right"], rows)

case_titles = {"gold_only_mistake": "Gold-only call missed", "model_only_correct": "Model-only call right",
               "high_confidence_mistake": "Both called incorrectly",
               "full_coverage_correct_override": "Override right",
               "full_coverage_wrong_override": "Override wrong"}
rows = []
for key, title in case_titles.items():
    case = errors["examples"][key]
    if case is None:
        continue
    side = lambda v: "Blue" if v else "Red"
    rows.append([title, case["gameId"], f"{case['gold_diff']:+,}", f"{case['xp_diff']:+,}",
                 f"{case['blueKills']}--{case['redKills']}", pct(case["p_blue"]),
                 side(case["gold_pick"]), side(case["model_pick"]), side(case["blueWins"])])
table("cases", "lrrrrrlll", ["Case", "Game ID", "Gold diff.", "XP diff.", "Kills", "$p_B$", "Gold",
                            "LR", "Won"], rows)

cm = pd.read_csv(TEST / "fixed_lr_confusion.csv").set_index("actual")
tn, fp = int(cm.loc[0, "0"]), int(cm.loc[0, "1"])
fn, tp = int(cm.loc[1, "0"]), int(cm.loc[1, "1"])
table("confusion", "lrrr", ["Actual outcome", "Pred. red", "Pred. blue", "Total"], [
    ["Red win", f"{tn:,}", f"{fp:,}", f"{tn + fp:,}"],
    ["Blue win", f"{fn:,}", f"{tp:,}", f"{fn + tp:,}"],
    [r"\midrule Total", f"{tn + fn:,}", f"{fp + tp:,}", f"{tn + fp + fn + tp:,}"],
])

preds = pd.read_csv(TEST / "predictions.csv")
g_only = preds[preds.gold_call_25 & ~preds.fixed_lr_call_25]
m_only = preds[preds.fixed_lr_call_25 & ~preds.gold_call_25]
g_sign = g_only.gold_diff.apply(lambda v: 1 if v > 0 else (-1 if v < 0 else 0))
m_sign = m_only.gold_diff.apply(lambda v: 1 if v > 0 else (-1 if v < 0 else 0))
g_xp = (g_only.xp_diff * g_sign)
m_xp = (m_only.xp_diff * m_sign)
g_dr = (g_only.blueDragons - g_only.redDragons) * g_sign
m_dr = (m_only.blueDragons - m_only.redDragons) * m_sign

primary = intervals["accuracy_25"]
aurc = intervals["aurc"]
macros = {
    "GoldQuarter": pct(n.iloc[0].accuracy),
    "ModelQuarter": pct(n[(n["rank"] == "model") & (n["pick"] == "model")].iloc[0].accuracy),
    "PrimaryDiff": f"{100 * primary['difference']:+.2f}",
    "PrimaryLo": f"{100 * primary['lo95']:+.2f}",
    "PrimaryHi": f"{100 * primary['hi95']:+.2f}",
    "AURCDiff": f"{aurc['difference']:+.4f}",
    "AURCLo": f"{aurc['lo95']:+.4f}",
    "AURCHi": f"{aurc['hi95']:+.4f}",
    "CallThreshold": f"{proto['threshold']:.5f}",
    "GoldCorr": f"{audit['gold_diff_share_correlation']:.4f}",
    "ReviewCommit": get_json(TEST / "run_complete.json")["frozen_commit"][:7],
    "GoldOnlyMeanGold": f"{g_only.gold_diff.abs().mean():,.0f}",
    "GoldOnlyMeanXP": f"{g_xp.mean():+,.0f}",
    "GoldOnlyDragonOpp": f"{int((g_dr < 0).sum())}",
    "ModelOnlyMeanGold": f"{m_only.gold_diff.abs().mean():,.0f}",
    "ModelOnlyMeanXP": f"{m_xp.mean():+,.0f}",
    "ModelOnlyDragonAhead": f"{int((m_dr > 0).sum())}",
    "LRScale": f"{proto['selected_and_calibrators']['logistic']['calibrator']['scale']:.3f}",
    "RFScale": f"{proto['selected_and_calibrators']['forest']['calibrator']['scale']:.3f}",
    "GBScale": f"{proto['selected_and_calibrators']['boosting']['calibrator']['scale']:.3f}",
    "MLPScale": f"{proto['selected_and_calibrators']['mlp']['calibrator']['scale']:.3f}",
}
(TARGET / "values.tex").write_text(
    "\n".join(f"\\newcommand{{\\{k}}}{{{v}}}" for k, v in macros.items()) + "\n", encoding="utf-8")
