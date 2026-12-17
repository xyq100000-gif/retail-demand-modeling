"""Command-line entry point. Commands work locally without external services."""

from __future__ import annotations

import argparse
from importlib.metadata import version
from pathlib import Path
import platform
from tempfile import TemporaryDirectory

from threadpoolctl import threadpool_limits

from .data import ROOT, digest, panel, synthetic, weekly
from .evaluation import grocery_study, save_json, save_table
from .orders import public_study, next_period, RATIOS
from .capacity import grouped_example
from .secondary import archive_study, peer_study


def manifest(out, mode, inputs):
    scripts = [
        p
        for name in ["retail_lab", "sql"]
        for p in (ROOT / name).glob("*")
        if p.suffix in {".py", ".sql"}
    ]
    scripts += [
        ROOT / "docs" / f
        for f in (
            "sample_lock.json",
            "public_lock.json",
            "protocol.md",
            "archive_plan.md",
            "capacity_plan.md",
            "peer_lock.json",
            "depth_plan.md",
            "group_plan.md",
        )
    ]
    paths = {p.relative_to(ROOT).as_posix(): digest(p) for p in sorted(scripts)}
    packages = {
        name: version(name)
        for name in ["numpy", "scipy", "pandas", "scikit-learn", "threadpoolctl", "joblib"]
    }
    paths_out = {
        p.name: digest(p) for p in sorted(out.glob("*")) if p.is_file() and p.name != "run.json"
    }
    save_json(
        out / "run.json",
        dict(
            mode=mode,
            python=platform.python_version(),
            packages=packages,
            input_sha256=inputs,
            source_sha256=paths,
            output_sha256=paths_out,
        ),
    )


def run(args):
    mode = args.mode
    inputs = {}
    if mode in ("sample", "archive"):
        inputs["panel"] = digest(args.input)
    if mode == "archive":
        inputs["archive"] = digest(args.workbook)
    out = Path(args.out or ROOT / "runs" / mode)
    if (
        out.resolve() == ROOT.resolve()
        or out.resolve().is_relative_to((ROOT / "reports").resolve())
        or out.resolve().is_relative_to((ROOT / "data").resolve())
    ):
        raise ValueError("Use a distinct run folder to keep reference files intact.")
    if out.is_dir() and any(out.iterdir()):
        raise ValueError(f"{out} is not empty. Supply a new --out folder to avoid mixing results.")
    out.mkdir(parents=True, exist_ok=True)
    with threadpool_limits(limits=1):
        if mode == "public":
            path = ROOT / "data/public_weekly.csv"
            inputs["public"] = digest(path)
            selected = public_study(path, out)
            print("Policy selected on W28-W39:", selected)
        elif mode == "plan":
            if args.capacity is not None and args.capacity < 0:
                raise ValueError("Capacity cannot be negative")
            path = args.input or ROOT / "data/public_weekly.csv"
            inputs["matrix"] = digest(path)
            plan = next_period(weekly(path))
            save_table(out / "next_period.csv", plan)
            if args.capacity is not None:
                save_table(out / "allocation.csv", grouped_example(plan, args.ratio, args.capacity))
            print("One-week simulation. No actual next-week outcome is available.")
        elif mode == "archive":
            archive_study(args.input, args.workbook, out)
        elif mode == "sample":
            grocery_study(args.input, out, development_only=args.dev_only)
            if not args.dev_only:
                peer_study(panel(args.input), out)
        elif mode == "demo":
            with TemporaryDirectory() as folder:
                csv = Path(folder) / "practice.csv"
                synthetic().to_csv(csv, index=False)
                inputs["generated"] = digest(csv)
                grocery_study(csv, out)
                peer_study(panel(csv), out)
            print("Synthetic data only. These scores are not the private study.")
    manifest(out, mode, inputs)
    print("Results:", out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    for name, help_text in [
        ("public", "Run UCI development, evaluation, sensitivity analysis and next-week plan."),
        ("demo", "Rehearse the store-panel pipeline with synthetic data only."),
        ("sample", "Run the store-panel study on an authorised grocery CSV."),
        ("archive", "Check matching keys and evaluate additional rows with local inputs."),
        ("plan", "Apply the fixed public policy to a complete 52-week matrix."),
    ]:
        cmd = sub.add_parser(name, help=help_text)
        cmd.add_argument(
            "--out", type=Path, help="New or empty destination. Defaults to runs/<mode>."
        )
        if name in ["sample", "archive", "plan"]:
            cmd.add_argument("--input", type=Path, required=name != "plan")
        if name == "plan":
            cmd.add_argument(
                "--capacity", type=int, help="Also allocate up to this many equal-size units."
            )
            cmd.add_argument(
                "--ratio", type=int, choices=RATIOS, default=3, help="Allocation shortage weight."
            )
        if name == "sample":
            cmd.add_argument(
                "--dev-only", action="store_true", help="Stop at the week-96 boundary."
            )
        if name == "archive":
            cmd.add_argument("--workbook", type=Path, required=True)
    run(parser.parse_args())


if __name__ == "__main__":
    main()
