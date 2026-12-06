"""Check the frozen results and rebuild the report tables without training."""

import subprocess
import sys

from data import PROJECT, ROOT
from verify import verify


if __name__ == "__main__":
    verify("validation")
    verify("test")
    subprocess.run([sys.executable, str(PROJECT / "report" / "generate_tables.py")],
                   check=True, cwd=ROOT)
    print("Saved result counts and report tables reproduced.")
