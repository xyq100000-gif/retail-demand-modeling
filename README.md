# Retail demand and replenishment under a shared order limit

**Can a retailer serve new products without taking stock away from existing ones?** In a 26-week UK replay, reserving the original orders and giving spare capacity to newer products filled **216,180 additional units**. Every original product kept its order, receipt, sale and closing balance in every week. Simulated cost fell **9.33%** relative to an unchanged product list.

[Read the five-page study](reports/Case_Study.pdf) · [Download the interactive lab](https://github.com/xyq100000-gif/retail-demand-modeling/raw/refs/heads/main/index.html) · [Methods and evidence](docs/methods.md) · [Previous version](https://github.com/xyq100000-gif/retail-demand-modeling/tree/archive-v2-weekly-allocation)

![Interactive comparison of catalogue admission rules at a common UK order limit](reports/dashboard.png)

Open the downloaded HTML locally. Switch between English and Chinese, compare rules, inspect missed service targets and export a worked 4,013-product order. The page makes no network requests.

## What changed the conclusion

A forecast that appeared to serve 72.58% of requests covered only the first-year list. On the **same filled units** and all qualifying UK products, service was **53.71%**. This prompted a separate catalogue experiment after the main evaluation. All figures below use the same pooled quantile rule, initial inventory and weekly limits within each region.

| Market and policy | Unit fill | Units on original lines vs frozen | Active lines never served | Simulated cost |
| --- | ---: | ---: | ---: | ---: |
| UK · Frozen | 53.71% | 0 | 739 | 7,347,973 |
| UK · Refresh once | 61.46% | −45,108 | 513 | 6,547,465 |
| UK · Admit weekly | 63.84% | −149,433 | 142 | 6,028,600 |
| **UK · Protect originals** | **61.93%** | **0** | **166** | **6,662,632** |
| Outside UK · Frozen | 40.97% | 0 | 991 | 2,096,669 |
| Outside UK · Admit weekly | 53.25% | −11,774 | 442 | 1,990,035 |
| **Outside UK · Protect originals** | **52.44%** | **0** | **460** | **2,031,681** |

The protected policy is attractive when existing commitments bind. Unrestricted admission had lower cost and higher total fill in this comparison, at the expense of existing lines. [All 50 scenarios](results/range.csv) include a larger-capacity sensitivity and simpler forecasts. The two regions share one merchant and calendar.

**Boundary of the result.** Sales records are real. Historical gross positive purchases serve as a request proxy. Stock, one-week lead time, shared capacity and the four-to-one penalty are simulated. A product observed this week can first be ordered next week. A retailer with only its own fulfilled sales may never see a request for an unstocked product. The percentages above are conditional replay differences. There was no live trial or measured financial return.

## Tests that changed the recommendation

- **23 inventory policies.** A trimmed seasonal forecast chosen on UK development cost cut evaluation cost by 6.45% versus a 12-window empirical rule, while serving 12.28 percentage points fewer units. Its cost almost doubled the benchmark on a separate 811-product panel. [Selection record](docs/development.json) · [Evaluation](results/summary.csv)
- **Transfer.** A higher-service pooled forecast improved UK cost and fill. For customers outside the UK it increased fill by 2.24 percentage points **and cost by 2.00%**. [Follow-up design](docs/geography.md) · [Regional scores](results/regional_summary.csv)
- **Feasibility.** A discrete allocator optimises the next arrival under projected service floors. In the UK it projected 73.04% slow-item fill and realised 55.22% across matched arrivals. Correcting past errors raised service and cost in all three panels. [Feedback experiment](calibration/readout.md)
- **Information.** When forecasts saw only fulfilled units during evaluation, UK pooled fill on the first-year list fell from 72.58% to 47.79%. A [certified perfect-information benchmark](docs/oracle.md) separates the physical constraints from what a real operator could know.

## Run locally

Tested with CPython 3.14.3. The pinned numerical stack is in [requirements.txt](requirements.txt). Use a fresh environment. No raw downloads are needed for the analyses.

```sh
python -m venv .venv
# Activate .venv in the current shell, then run
python -m pip install -r requirements.txt
python reproduce.py
python reproduce.py --full
```

The short check runs unit tests, an in-memory SQL audit, exact small problems, time-order challenges and a rebuild of the offline viewer. The full command also refits forecasts, replays all policies and checks the ledger tables against independently implemented reference calculations. See [reproduction details](docs/methods.md#reproduction) for source reconstruction, tolerances and optional browser tests.

```sh
python -m stocklab plan --panel uk --capacity 52213 --floor 70
python -m stocklab replay --out runs/replay-01
python scripts/verify.py --db runs/review.sqlite
```

The first command produces a new illustrative order CSV and decision JSON under `runs/`. The projected common floor falls to 64% at this limit. Optional stock input is described in the [data guide](data/README.md). The example uses a 24-path allocator on the fixed UK list. It is separate from the catalogue study.

## Records and provenance

Chen, D. [Online Retail II](https://doi.org/10.24432/C5CG6D) and [Online Retail](https://doi.org/10.24432/C5BW33), and Tan, J. [Sales Transactions Weekly](https://doi.org/10.24432/C5XS4Q), UCI Machine Learning Repository. Data and aggregate adaptations are available under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Formatting, filtering, aggregation and validation are documented in the [UK](docs/uk_source.md), [non-UK](docs/export_source.md), [assortment](docs/assortment.md) and [weekly](data/README.md) notes. Only product-level weekly counts and aggregate results are distributed.

This is an AI-assisted research and engineering extension of the [earlier weekly allocation study](https://github.com/xyq100000-gif/retail-demand-modeling/tree/archive-v2-weekly-allocation). It retains the historical record, adds real transaction panels and changes the question to multi-period inventory. Results across versions have different denominators and cost definitions.
