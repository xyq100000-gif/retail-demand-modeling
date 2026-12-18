"""Offline audit of published evidence and decisions. Use --full to replay every study."""

import argparse
from pathlib import Path
import os
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent


def run(*args):
    env = os.environ.copy()
    env.update(
        {
            k: "1"
            for k in (
                "OMP_NUM_THREADS",
                "MKL_NUM_THREADS",
                "OPENBLAS_NUM_THREADS",
                "NUMEXPR_NUM_THREADS",
            )
        }
    )
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    env.pop("PYTHONPATH", None)
    print("Running", *args, flush=True)
    subprocess.run([sys.executable, "-B", *args], check=True, cwd=ROOT, env=env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    run("-m", "unittest", "discover", "-s", "tests")
    run("-m", "unittest", "discover", "-s", "calibration", "-p", "test_calibration.py")
    run("scripts/verify.py")
    run("presentation/build.py")
    run("scripts/challenge.py")
    if args.full:
        run("scripts/forecast_screen.py")
        run("scripts/independent.py")
        run("scripts/compare_ledger.py")
        run("scripts/check_range.py")
        run("calibration/calibration.py", "--verify", "calibration", "--stress")
        with tempfile.TemporaryDirectory(prefix="stocklab-") as temp:
            p = Path(temp) / "tables"
            run("-m", "stocklab", "replay", "--out", p)
            run("scripts/verify.py", "--results", p)
            run("-m", "stocklab", "plan", "--out", Path(temp) / "order")
    print(
        "Full offline replay passed."
        if args.full
        else "Offline checks passed. Use --full to refit and replay."
    )


if __name__ == "__main__":
    main()
