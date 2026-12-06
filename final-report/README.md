# Group 27 final project

The study asks which ten-minute gold leads hold up in League of Legends. The primary comparison is the fixed core-plus-objectives logistic rule and raw gold at 25% coverage. The test run used the protocol frozen at commit b8f6c00. The accompanying report explains the selection-versus-winner experiment, the four model families, and the separate calibration check.

## Verify the submitted results

From the extracted archive's top directory, run with Python 3.12:

~~~powershell
python -m pip install -r final-report/requirements.txt
python final-report/reproduce.py
~~~

This checks the saved CSV and memberships, reconstructs the rankings, picks, all coverage selections, score summaries and case-study contributions, and rebuilds the report tables. It uses saved scores, so it does not fit models or run another test evaluation. The frozen model artifact, tuning details, fold IDs, predictions, and evaluation receipt are under output/final-project/. Data attribution is in docs/DATA.md. No API credentials are needed.

## Reproduce model fitting on a clean copy

After installing the pinned dependencies, use a separate workspace with the same data, code and preserved split, and keep any shipped outputs as the reference:

~~~powershell
python final-report/develop.py
python final-report/diagnostics.py
python final-report/study.py validation
python final-report/verify.py validation
~~~

The development run fits the four model families and calibrators and evaluates only validation. The original runs used Python 3.12.4 and CPU PyTorch. The saved model artifact and prediction fingerprints are part of the test gate. The primary test runner is for the committed frozen workspace, where it checks the hashes and records a receipt before opening the held-out rows.

## Rebuild the PDF

With MiKTeX or another LaTeX installation with pdflatex and bibtex:

~~~powershell
./final-report/report/build_report.ps1
~~~

The script regenerates the tables from the saved results and writes output/pdf/Group27_FinalReport.pdf. The course's ACL style files are included in the submission archive. In a repository checkout, copy the local course style files into final-report/report/ before compiling.

The archive includes the report PDF, the experiment and verification code, the original CSV and saved split, and the supporting evidence. Both the data and validation/test results are fixed to this historical dataset.
