# From a sales record to an order

[Decision brief](../reports/Case_Study.pdf) · [All catalogue policies](../results/range.csv) · [Interactive source](../presentation/views.js)

## Order of investigation

| Stage | Evidence available | What changed |
| --- | --- | --- |
| Fixed-list development | Early UK and 811-product columns, source diagnostics, previous weekly study | Choose target methods, cost and service candidates and a compromise across the two development sets. |
| Evaluation | Fixed code and [decision record](development.json) | Compare 23 policies on later weeks. Run matched sensitivities without reselection. |
| [Regional challenge](geography.md) | Main scores already inspected | Check the UK decisions on a different set of customers in the same source. |
| [Coverage audit](assortment.md) | Geographic results and omitted volume | Add a full request denominator, a one-time refresh and rolling admission. |
| [Priority test](priority.md) | Displacement of established products in rolling admission | Protect first-year orders. Check the entire path and the effect of potential [same-day reversals](offsets.md). |
| [Feedback test](../calibration/calibration.md) | The gap between projected and actual service on all panels | Correct the requested floor using four completed arrival errors. |

Only the first row selects the main candidates. The later work is exploratory and uses the same periods again. The original weekly dataset appeared in the [previous study](https://github.com/xyq100000-gif/retail-demand-modeling/tree/archive-v2-weekly-allocation). The UK source review checked aggregate volumes across the full timeline. The code fingerprints allow reproduction. They cannot establish independent registration or an untouched external test.

## What the ledger measures

Let D be the recorded units of a product during a week. With lead L, the decision at the start of t uses completed weeks through t−1 and inventory after receipt. Before demand is served, available stock A is previous closing stock plus deliveries due this week. At L=0 it includes the new order. For each product the simulation records

- served units = min(D, A)
- lost units = D − served
- closing stock = A − served
- weekly cost points = 4 × lost units + closing stock.

Sales missed in a week disappear. Capacity constrains **orders** by week. A unit of any product uses one unit of space. No orders can arrive after the window. At the default L=1, the opening receipt is the rounded prior eight-week mean for the original lines. The final week has no new order. Variants and other leads are in the [design](design.md). There are no measured stock levels or estimates of the merchant's actual costs.

A unit fill rate is a ratio of sums. The unweighted item average excludes products with no recorded units. A never-served item is active, yet fills zero units across the entire window. The service plot considers arrivals affected by an in-window order. Policy totals include opening deliveries too. The fixed panels and the full-range experiment have different denominators.

## Three routes to an order

1. **Stock targets.** The [forecasting routines](../stocklab/targets.py) look at protection-period demand, with the period length equal to the delivery lag plus one. The policy requests the positive difference between its target and inventory position. If requests exceed the cap, allocate proportionally using integer largest remainders, with stable product-code ties. See [target definitions and screening](forecast_protocol.md) and the [496 rows](../results/forecast_screen.csv). A larger overall cap need not give every item a larger quota under this rounding rule.
2. **Direct allocation.** For each product, replay recent paths to obtain the demand still uncovered on arrival. For a given additional unit, let h of M paths need that unit. With shortage penalty r, the total reduction in one-week scenario cost is (r + 1)h − M. Marginal gains decrease within a product. Process equal-hit blocks in descending h, with proportional integer rationing within a tied block. The common-floor variant first secures the least units per group to reach the requested fill. Groups are disjoint. Taking their highest-hit units reaches this threshold at minimum quantity. An exchange within a group can always replace a lower-hit unit by an available higher-hit one without harming feasibility. Fill remaining capacity with positive marginal gains. If the initial floor is infeasible, binary search the highest feasible integer percentage up to the request. The proof concerns the empirical arrival-week problem, with no guarantee on subsequent weeks. The [carry variants](../stocklab/carry.py) separately charge for projected storage under an assumed first-in, first-out sequence.
3. **Adaptive switch.** Six separate simulated warehouses track their own past results. Each group borrows the target of its best recent expert. The adaptive policy uses its own stock and a common cap. See [selection and stress design](challenges.md). It was the cross-panel compromise in development and lost to simple alternatives on the regional follow-up.

The [perfect-information lower bound](oracle.md) uses the same physical constraints with knowledge of all future requests. The [certificate table](../results/certificates.csv) permits independent SQL checks of the dual objective, prices and primal cost. It does not impose projected service floors.

## Catalogue update

[All-range replay](../stocklab/range_study.py) admits first-year lines, previously observed additions or all products seen up to the prior week. A newly admitted line has zero opening stock. Earlier weeks without observations count as zeroes. Products whose first observed sale lies in the future cannot influence the model or its tie-breaking. The source lacks listing dates, so first observation is only a proxy for entry.

The protected policy gives the frozen list the original model, capacity and inventory. On that list, equal stock and equal inputs imply the same orders. The same orders, exogenous observations and receipts then imply the same closing stock. Induction gives path equality. Newer lines draw only from residual capacity. This mechanism assumes no substitution, coupled storage constraint or volume discount. The empirical check compares the four fields for every original item and week in both regions.

Under the original caps the UK protected policy serves 216,180 additional units and holds 179,379 additional unit-weeks relative to freezing the range. The arithmetic is 4 × 216,180 − 179,379 = 685,341 points. Holding those decisions fixed, the break-even shortage penalty is 0.830 per unit-week of holding cost. The sensitivity is accounting only. A change of penalty can also change forecasts and orders.

## Reproduction

The [main command](../reproduce.py) sets numerical thread counts to one and uses the active interpreter. Run from the repository root after installing the pinned dependencies.

```sh
python reproduce.py --full
```

The following checks can be run individually.

| Command | What it verifies |
| --- | --- |
| `python -m stocklab replay` | Recompute choices, compare code/input hashes, then check 15 CSVs against the published bytes after normalising CRLF. New results go under `runs/`. |
| `python scripts/forecast_screen.py` | Reconstruct the exploratory development grid within absolute tolerance 1e−10. |
| `python scripts/challenge.py` | Enumerate small integer decisions, test FIFO and quotas and perturb current and future demand. Synthetic cases check software only. |
| `python scripts/independent.py` | A standard-library implementation checks ten policies on both original panels, in development and evaluation. |
| `python scripts/compare_ledger.py` | Compare individual targets and stock paths for those ten policies. |
| `python scripts/check_range.py` | Compare an independent scalar simulation with every catalogue comparison, including visible histories and 21,577,400 order, receipt, fill and closing-stock values. |
| `python calibration/calibration.py --verify calibration --stress` | Recompute feedback and fixed comparisons, then change unseen requests at 61 ordering dates. |
| `python scripts/verify.py --db runs/evidence.sqlite` | Create a new local SQLite database and check the saved totals, conservation, cohort coverage and bound identities. |
| `python presentation/build.py` | Compare the regenerated self-contained interactive reader with the published HTML. |

The pinned setup is the reference for floating-point rounding. Quantile scaling near a half unit can affect an individual order. Do not discard a mismatch on another platform. First check dependency versions and the first differing decision.

The [SQL views](../sql/review.sql) expose the data in the new database. For example, use these queries in SQLite.

```sql
SELECT panel, rule, extra_served, incumbent_change, round(100 * cost_reduction, 2)
FROM changes WHERE method = 'pooled' AND budget = 'original'
ORDER BY panel, rule;

SELECT panel, projected, realised, misses FROM service_review
WHERE method = 'floor70' AND "group" = 'slow';

SELECT * FROM conservation_errors;
```

Empty results are expected for the final query. The paired uncertainty calculations omit one week at a time or resample circular four-week blocks of scored outcomes 2,000 times. They preserve stock trajectories and illustrate sensitivity to a short window. They cannot give independent periods or causal confidence bounds.

### Optional raw-source checks

Only these steps require archives. The first command that uses `--download` obtains the two public files. Keep the cache outside the repository. The archived weekly derivative has a separate [source digest and reconstruction description](../data/README.md).

```sh
python -m pip install -r requirements-sources.txt
python scripts/prepare_uk.py --cache ../uk-source --download
python scripts/prepare_export.py --cache ../uk-source
python scripts/assortment.py --cache ../uk-source
python scripts/matched_offsets.py --archive ../uk-source/502.zip
```

### Optional browser check

With Node.js, Playwright, Edge or a Chromium executable specified by `BROWSER_PATH`, and the project Python active, run `node presentation/check.cjs`. It tests five widths, both languages, exports and ten independent order comparisons against Python. Set `PYTHON` to the interpreter path if needed. The generated browser evidence stays under `runs/`. The [print source](../presentation/brief.html) is a static reading aid. Its tables refer to the committed results.
