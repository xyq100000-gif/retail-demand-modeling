"""Follow-up evaluation using other customer locations, without any reselection."""

from collections import defaultdict
import csv
import json

import numpy as np

from .dispatch import counts
from .evidence import analyse, save
from .engine import SETTINGS
from .panels import Panel, ROOT
from .selection import digest


def load_export():
    path = ROOT / "data/export_weekly.csv"
    if digest(path) != "de29c0859473396dac52986dcac192a184a6d0d390c0da576c809f17e89ee2dd":
        raise ValueError("Unexpected geographical sample")
    with path.open(encoding="utf8", newline="") as f:
        reader = csv.reader(f)
        head = next(reader)
        products = tuple(row[0] for row in reader)
    x = counts(
        np.loadtxt(path, dtype=np.int64, skiprows=1, usecols=range(1, 105), delimiter=","), 2
    )
    if (
        products != tuple(sorted(set(products)))
        or len(products) != 2865
        or head != ["product"] + [f"W{i}" for i in range(104)]
        or x.shape != (2865, 104)
        or np.flatnonzero(~x.any(axis=0)).tolist() != [3, 55]
    ):
        raise ValueError("Unexpected labels or calendar")
    history = x[:, :52]
    positive = (history > 0).sum(axis=1)
    groups = np.where(4 * positive <= 52, 0, np.where(4 * positive >= 156, 2, 1))
    clip = int(np.quantile(history[history > 0], 0.995, method="higher"))
    weeks = np.delete(np.arange(104), [3, 55])
    return Panel(
        "export", products, np.ascontiguousarray(x[:, weeks]), groups, weeks, 51, 76, clip
    )


def regional(output):
    design = ROOT / "docs/geography.md"
    lock = ROOT / "docs/development.json"
    if (
        digest(design) != "10e44e74f8cc2a1edfff670664b5134cf1dce959ff8872a43e5d4b51afd578d4"
        or digest(lock) != "49087f39f4890fa6b3bacc2bbc1b4a068872c4f5a69293a13ea16e5773766062"
    ):
        raise ValueError("Review the study sequence before running this follow-up")
    choices = json.loads(lock.read_text(encoding="utf8"))["choices"]
    tables = defaultdict(list)
    analyse(load_export(), "evaluation", SETTINGS[0], choices, tables)
    for name, rows in tables.items():
        save(output / ("regional_" + name + ".csv"), rows)
    return sorted("regional_" + name for name in tables)
