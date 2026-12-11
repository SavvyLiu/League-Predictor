"""Bundle the report, code, source dataset, and frozen-run evidence."""

import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output"
archive = OUT / "Group27_FinalProject.zip"
sources = [
    "final-report/README.md", "final-report/requirements.txt", "final-report/data.py",
    "final-report/models.py", "final-report/develop.py", "final-report/analysis.py",
    "final-report/diagnostics.py", "final-report/study.py", "final-report/verify.py",
    "final-report/reproduce.py", "final-report/package.py", "final-report/protocol.json",
    "final-report/report/main.tex", "final-report/report/references.bib",
    "final-report/report/generate_tables.py", "final-report/report/build_report.ps1",
    "final-report/report/acl.sty", "final-report/report/acl_natbib.bst",
    "docs/DATA.md", "project-research/final-project-work-plan.md",
    "progress-report/code/run_experiments.py", "progress-report/data/high_diamond_ranked_10min.csv",
    "progress-report/results/split_assignments.csv", "progress-report/results/validation_predictions.csv",
    "progress-report/results/data_audit.json", "progress-report/results/random_forest_config.json",
]
evidence = ["development.json", "models.joblib", "validation_predictions.csv",
            "diagnostics/ablation.csv", "diagnostics/training_audit.json"]
for stage in ("validation", "test"):
    evidence.extend(f"{stage}/{name}" for name in (
        "decision_swaps.csv", "paired_intervals.json", "model_metrics.csv", "predictions.csv",
        "reliability_bins.csv", "error_overlap.csv", "error_analysis.json", "gold_bands.csv",
        "fixed_lr_confusion.csv", "risk_coverage.pdf", "reliability.pdf"))
evidence += ["validation/review.json", "test/run_started.json", "test/run_complete.json"]
files = {p: ROOT / p for p in sources}
files.update({f"output/final-project/{p}": OUT / "final-project" / p for p in evidence})
files["Group27_FinalReport.pdf"] = OUT / "pdf" / "Group27_FinalReport.pdf"
missing = [key for key, path in files.items() if not path.is_file()]
if missing:
    raise FileNotFoundError("Cannot package: " + ", ".join(missing))

temporary = archive.with_suffix(".zip.part")
with ZipFile(temporary, "w", compression=ZIP_DEFLATED, compresslevel=6) as bundle:
    checks = []
    for name, path in sorted(files.items()):
        raw = path.read_bytes()
        bundle.writestr(name, raw)
        checks.append(f"{hashlib.sha256(raw).hexdigest()}  {name}")
    bundle.writestr("MANIFEST.sha256", "\n".join(checks) + "\n")
with ZipFile(temporary) as bundle:
    assert bundle.testzip() is None
    assert set(bundle.namelist()) == set(files) | {"MANIFEST.sha256"}
temporary.replace(archive)
print(f"{archive} ({len(files)} files plus manifest)")
