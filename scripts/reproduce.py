"""One-command local verification. Writes only to a new run directory."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import os
import platform
import subprocess
import sys
import time

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "reports/public"


def validate_tables(current):
    checked = []
    ref_names = {p.name for p in REFERENCE.iterdir() if p.is_file()}
    if {p.name for p in current.iterdir()} != ref_names:
        raise ValueError("Unexpected set of public output files.")
    for f in sorted(REFERENCE.iterdir()):
        candidate = current / f.name
        if f.name == "run.json":
            config = json.loads(f.read_text())
            new = json.loads(candidate.read_text())
            for k in ("mode", "input_sha256", "source_sha256"):
                if config[k] != new[k]:
                    raise ValueError(f"Manifest differs for {k}")
            continue
        if f.suffix == ".csv":
            a = pd.read_csv(f)
            b = pd.read_csv(candidate)
            pd.testing.assert_frame_equal(a, b, check_exact=False, atol=1e-7, rtol=0, obj=f.name)
        elif f.suffix == ".json":
            if json.loads(candidate.read_text()) != json.loads(f.read_text()):
                raise ValueError(f"Different results for {f.name}")
        checked.append(f.name)
    return checked


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Fresh folder. Default runs/verify-UTCtimestamp.")
    parser.add_argument("--demo", action="store_true", help="Also run the artificial store panel.")
    args = parser.parse_args()
    start = datetime.now(timezone.utc)
    folder = (args.out or ROOT / "runs" / start.strftime("verify-%Y%m%dT%H%M%S%fZ")).resolve()
    if any(
        folder.is_relative_to((ROOT / item).resolve())
        for item in ["reports", "data", "retail_lab", "tests", "scripts", "docs", "sql"]
    ):
        raise ValueError("Choose a fresh run directory outside the source and reference folders.")
    folder.mkdir(parents=True, exist_ok=False)
    print("Run directory", folder, flush=True)
    if not __debug__ or os.environ.get("PYTHONOPTIMIZE"):
        raise RuntimeError("Use a normal interpreter with assertions enabled.")
    env = {
        **os.environ,
        "PYTHONUTF8": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "NUMEXPR_NUM_THREADS": "1",
    }
    env.pop("PYTHONPATH", None)
    timings = {}

    def run(stage, *cmd):
        t = time.perf_counter()
        print("Running", stage, flush=True)
        with (folder / (stage + ".txt")).open("wb") as log:
            p = subprocess.run(
                [sys.executable, "-B", *cmd],
                env=env,
                cwd=ROOT,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        if p.returncode:
            raise RuntimeError(f"{stage} failed. Check {folder/(stage+'.txt')}.")
        timings[stage] = round(time.perf_counter() - t, 3)

    public = folder / "public"
    matrix = "data/public_weekly.csv"
    run("tests", "-m", "unittest", "discover", "-s", "tests", "-v")
    run("public_run", "-m", "retail_lab", "public", "--out", public)
    tables = validate_tables(public)
    run("no_future", "scripts/verify_no_future.py", ".")
    run("orders", "scripts/verify_orders.py", matrix, public, "docs/public_lock.json")
    run("capacity", "scripts/verify_capacity.py", matrix, public)
    run("band_budgets", "scripts/verify_band_caps.py", matrix)
    run("next_week", "-m", "retail_lab", "plan", "--capacity", "7161", "--out", folder / "plan")
    pd.testing.assert_frame_equal(
        pd.read_csv(folder / "plan/allocation.csv"),
        pd.read_csv(public / "capacity_group_example.csv"),
        check_exact=True,
    )
    if args.demo:
        run("synthetic_store", "-m", "retail_lab", "demo", "--out", folder / "demo")

    loss = pd.read_csv(public / "summary.csv").query("ratio==3").set_index("policy").loss
    cap = pd.read_csv(public / "capacity.csv").query("percent==100").set_index("method").loss
    receipt = dict(
        start_utc=start.isoformat(),
        finish_utc=datetime.now(timezone.utc).isoformat(),
        runtime=platform.python_version(),
        os=platform.system(),
        stage_seconds=timings,
        compared_public_outputs=tables,
        loss_k3=dict(empirical=int(loss.emp12), selected=int(loss.boost_blend)),
        constrained_loss_k3=dict(proportional=int(cap.proportional), shared=int(cap.poisson)),
        private_rows_read=False,
        checks_passed=True,
    )
    (folder / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf8")
    print(f"PASS. {len(tables)} public outputs matched the reference.")
    print(f"3-to-1 loss: {loss.emp12:,} -> {loss.boost_blend:,}.")
    print(f"Equal-volume loss: {cap.proportional:,} -> {cap.poisson:,}.")
    print(
        "This is a historical simulation. All store tests in this command use artificial data or aggregates."
    )


if __name__ == "__main__":
    main()
