"""Inventory replay and a separate next-order example."""

import argparse
from datetime import datetime, timezone
from pathlib import Path

from .panels import load, ROOT
from .regional import regional, load_export
from .selection import digest
from .evidence import replay
from .planner import save_plan
from .range_study import replay_range


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    commands = ap.add_subparsers(dest="command", required=True)
    run = commands.add_parser(
        "replay", help="Rebuild both studies and check the 15 ledger tables"
    )
    plan = commands.add_parser(
        "plan", help="Write an illustrative next order, outside the evaluation period"
    )
    for cmd in [run, plan]:
        cmd.add_argument(
            "--out",
            type=Path,
            help="New directory to create under the current working directory or an absolute path",
        )
    plan.add_argument("--panel", choices=("uk", "weekly", "export"), default="uk")
    plan.add_argument("--lead", type=int, choices=(0, 1, 2), default=1)
    plan.add_argument("--ratio", type=int, choices=(2, 4, 8), default=4)
    plan.add_argument(
        "--floor",
        type=int,
        default=70,
        help="Target projected group fill percentage (0 to 100)",
    )
    plan.add_argument(
        "--inventory", type=Path, help="Optional stock CSV with the right panel and lead time"
    )
    plan.add_argument(
        "--capacity",
        type=int,
        help="Integer order limit. Defaults to the last four operating weeks' mean, rounded down",
    )
    args = ap.parse_args()
    out = args.out or Path("runs") / (
        args.command + "-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    )
    out.mkdir(parents=True, exist_ok=False)
    if args.command == "replay":
        names = replay(out) + regional(out)
        replay_range(out)
        names.append("range")
        if len(set(names)) != 15:
            raise ValueError("Unexpected result list")
        for name in names:
            file = name + ".csv"
            if digest(out / file) != digest(ROOT / "results" / file):
                raise ValueError("Replay differs from published table " + file)
        print("Matched all 15 replay tables, including the regional and catalogue follow-ups.")
    else:
        panel = load_export() if args.panel == "export" else load(args.panel)
        cap = int(panel.x[:, -4:].sum()) // 4 if args.capacity is None else args.capacity
        save_plan(
            panel,
            out,
            capacity=cap,
            lead=args.lead,
            ratio=args.ratio,
            floor=args.floor,
            inventory=args.inventory,
        )
    print("Saved", out)


if __name__ == "__main__":
    main()
