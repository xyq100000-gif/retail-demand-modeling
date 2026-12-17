"""Compare integers exported by verify_viewer.cjs with the Python allocation."""

from pathlib import Path
import json, sys
from pandas import read_csv
import numpy as np

qa = Path(sys.argv[1]).resolve()
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root.resolve()))
from retail_lab.orders import next_period
from retail_lab.data import weekly
from retail_lab.capacity import grouped_example

ref = next_period(weekly(root / "data/public_weekly.csv"))
browser = read_csv(qa / "ui_download.csv")
claim = read_csv(root / "reports/public/capacity_group_example.csv")
assert len(browser) == len(claim) == 811
for a, b in [
    ("public_product", "item"),
    ("capacity", "capacity"),
    ("ratio", "ratio"),
    ("unconstrained", "unconstrained"),
    ("proportional", "proportional"),
    ("shared_pool", "allocated"),
    ("within_band", "within_band"),
    ("band", "band"),
    ("selected_quantity", "allocated"),
]:
    np.testing.assert_array_equal(browser[a], claim[b])
np.testing.assert_allclose(browser["mean"], claim["mean"], atol=1e-6)
assert (browser.target_week == "W52").all()
N = 0
for k, n, *plans in json.loads((qa / "ui_allocations.json").read_text()):
    calc = grouped_example(ref, k, n)
    for p, key in zip(plans, ["proportional", "allocated", "within_band"]):
        np.testing.assert_array_equal(calc[key], p)
        N += len(p)
print(
    "Browser vs Python. Exported plan verified for 811 products. Compared",
    N,
    "individual allocation quantities.",
)
