"""Frozen cohorts and dated information sets."""

import csv
import hashlib
from dataclasses import dataclass
from pathlib import Path
import numpy as np

from .dispatch import counts

ROOT = Path(__file__).resolve().parents[1]
CATALOGUES = {
    "uk": (
        "uk_weekly.csv",
        4013,
        52,
        78,
        104,
        (3, 55),
        "2353a7a135d6f75c97b8db047fe0b621d63ff0e64021360d3d9381b0a41cee5b",
    ),
    "weekly": (
        "public_weekly.csv",
        811,
        28,
        40,
        52,
        (),
        "16ca6a91fa32c51b109488d604171e086b9387fa75dc675435e47a6657bd1082",
    ),
}


@dataclass(frozen=True)
class Panel:
    name: str
    products: tuple[str, ...]
    x: np.ndarray
    groups: np.ndarray
    weeks: np.ndarray
    start: int
    evaluation: int
    clip: int

    def period(self, stage):
        if stage == "development":
            return self.start, self.evaluation
        if stage == "evaluation" and self.x.shape[1] > self.evaluation:
            return self.evaluation, self.x.shape[1]
        raise ValueError("No recorded weeks for this stage")


def load(name, *, development_only=False, calendar=False):
    file, n, train, dev, end, empty, checksum = CATALOGUES[name]
    source = ROOT / "data" / file
    if hashlib.sha256(source.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != checksum:
        raise ValueError(f"Input differs from the frozen public panel {file}")
    stop = dev if development_only else end
    x = np.loadtxt(
        source, dtype=np.int64, skiprows=1, usecols=range(1, stop + 1), delimiter=","
    )
    counts(x, 2)
    with source.open(encoding="utf-8", newline="") as f:
        rows = csv.reader(f)
        header = next(rows)
        products = tuple(r[0] for r in rows)
    if (
        len(set(products)) != n
        or tuple(sorted(products)) != products
        or x.shape != (n, stop)
        or header[1:] != [f"W{j}" for j in range(end)]
    ):
        raise ValueError("Unexpected panel labels or dimensions")
    if any(x[:, i].any() for i in empty):
        raise ValueError("Review the operating calendar")
    initial = x[:, :train]
    positive = (initial > 0).sum(axis=1)
    groups = np.where(4 * positive <= train, 0, np.where(4 * positive >= 3 * train, 2, 1))
    clip = int(np.quantile(initial[initial > 0], 0.995, method="higher"))
    weeks = np.arange(stop)
    if not calendar:
        weeks = np.delete(weeks, empty)
    return Panel(
        name,
        products,
        np.ascontiguousarray(x[:, weeks]),
        groups,
        weeks,
        int((weeks < train).sum()),
        int((weeks < dev).sum()),
        clip,
    )
