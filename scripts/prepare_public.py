"""Recreate the attributed UCI derivative from the original unzipped CSV, offline."""

import argparse
from pathlib import Path
import sys
import json
import hashlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from retail_lab.data import digest, weekly

SOURCE = "6f939a928c04820bc291a6184f4f1d0be694b8de58d949e808852804f25969c3"


def main():
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("source", type=Path)
    cmd.add_argument("--out", type=Path, help="New CSV path. Omit to check without writing.")
    args = cmd.parse_args()
    if digest(args.source) != SOURCE:
        raise ValueError("Input does not match the original UCI CSV. Check data/README.md.")
    contents = weekly(args.source).to_csv(lineterminator="\n").encode("utf8")
    expected = json.loads((ROOT / "docs/public_lock.json").read_text(encoding="utf8"))[
        "input_sha256"
    ]
    if hashlib.sha256(contents).hexdigest() != expected:
        raise RuntimeError("The derivative differs from the recorded matrix.")
    if args.out:
        args.out.parent.mkdir(exist_ok=True, parents=True)
        with args.out.open("xb") as fh:
            fh.write(contents)
    print("Verified 811 products x 52 weeks.", expected)


if __name__ == "__main__":
    main()
