# More service, still short of the target

This follow-up asked whether recent projection errors could correct the next group floor. The [rule](calibration.md) was written after seeing the main comparisons and before running this test. Its results are exploratory.

**No panel reached 70% realised slow-group fill.** Against a fixed 70% projected floor, feedback filled more slow-group units in every panel and raised total simulated cost in every panel. None of the nine paired comparisons improved one measure while preserving the other. Keep the main policy choices unchanged.

| Panel | Fixed 70 | Feedback | Fixed 85 | Pooled |
|---|---|---|---|---|
| UK | 54.68% / 4,717,659 | 64.51% / 4,924,845 | 66.48% / 5,037,631 | 69.84% / 4,612,961 |
| Date-free weekly | 50.59% / 52,381 | 59.42% / 52,411 | 64.69% / 52,552 | 62.19% / 54,173 |
| Non-UK | 48.76% / 1,475,121 | 57.11% / 1,786,424 | 57.11% / 1,787,674 | 43.64% / 1,412,665 |

Each entry shows slow-group unit fill and total cost across all products. Both include the opening week. Cost counts one per unit of weekly ending inventory and four per unfilled unit. These weights are assumptions. The values have no currency unit. Compare methods within a row. The UK and non-UK data share a merchant and calendar.

## What paid for the extra service?

| Feedback minus fixed 70 | Slow units filled | Slow fill change | All lost units | Ending inventory summed over weeks | Cost change |
|---|---|---|---|---|---|
| UK | +25,174 | +9.84 pp | −113,139 | +659,742 | +207,186 (+4.39%) |
| Date-free weekly | +67 | +8.83 pp | −57 | +258 | +30 (+0.06%) |
| Non-UK | +10,694 | +8.35 pp | −28,967 | +427,171 | +311,303 (+21.10%) |

In the UK, 659,742 extra unit-weeks of inventory outweighed 452,556 saved penalty units. Pooled achieved higher service at lower cost than feedback there. The date-free comparison came close to cost parity with fixed 70, but only 759 slow units were requested over 12 weeks. In the non-UK comparison, feedback served just five fewer slow units than fixed 85 and reduced cost by 1,250. Rounding hides the small service difference.

## What did the controller learn?

Every eligible adjustment raised the common requested floor. All 46 adjusted decisions changed at least one item order relative to fixed 70. Of those requests, 31 reached the upper bound. In the non-UK panel, 18 of 20 reached that bound and the capacity limit forced 10 of 20 below their requests. These counts exclude opening decisions.

| Panel | Updated orders | Requested 85 | Updates relaxed | Mean absolute error, fixed 70 | Mean absolute error, feedback |
|---|---|---|---|---|---|
| UK | 20 | 9 | 0 | 17.87 pp | 16.79 pp |
| Date-free weekly | 6 | 4 | 0 | 17.13 pp | 17.37 pp |
| Non-UK | 20 | 18 | 10 | 18.74 pp | 21.31 pp |

Errors compare projected and realised slow-group service for each policy's own orders. They cover every matched arrival, including orders placed during warm-up, and weight each arrival by its realised slow demand. The mean signed errors under feedback were +16.77, +17.37 and +21.17 percentage points respectively. The forecasts remained optimistic. Raising requested service did little to resolve that problem.

## Follow a single decision

The first UK feedback decision at W83 used W79–W82 service for orders W78–W81. The W82 order arrives at W83. Its realised service is still unknown when ordering at W83. The correction was +6.48 percentage points, giving a 76% request. The allocator could apply all 76%. When the order arrived at W84, the group filled 5,120 of 7,902 recorded units, or 64.79%. This observation first became eligible at W85.

The exercise assumes the operator can see every recorded request after each week, including units missed in the simulation. Transactions cannot reveal all latent demand in an actual stockout. A deployment would need an independent record of requests or a new evaluation under censored feedback.

## Reproduce

From the repository root, run

```sh
python -B calibration/calibration.py --verify calibration --stress
python -B -m unittest discover -s calibration -p test_calibration.py
```

Use `--output runs/calibration` in place of `--verify calibration` to rebuild the three aggregate tables. The script checks the archived comparisons, reconstructs inventory and projections, and checks every decision date. The stress check changes current and subsequent requests at each of 61 order times. Orders already committed, including that week's order, must be identical. Seven synthetic tests cover three lead times, 33 more perturbations, zero demand, forced relaxation, missing records, rounding and both bounds.

The [summary](calibration_summary.csv) covers four methods per panel. The [paired table](calibration_pairs.csv) subtracts each reference from feedback. The [trace](calibration_trace.csv) records one row per order. Arrival outcomes in the same row were observed later. The two latest-input columns mark the newest records the correction could use. Order differences compare two evolving stocks. They combine the current adjustment and effects of prior orders.
