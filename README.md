# Retail Demand Lab

**Which products should receive limited space, and what information was actually available when the order was made?**

A Python, SQL and R portfolio study with two distinct datasets. It pairs a public one-week ordering simulation with a retrospective audit of sampled store sales. Each study has its own evaluation period, target and baseline.

[Read the five-page decision memo](reports/Case_Study.pdf) · [Download the bilingual dashboard](https://github.com/xyq100000-gif/retail-demand-modeling/raw/refs/heads/main/index.html) · [Review the methods](docs/methods.md) · [Check the runs](docs/verification.md)

Open the downloaded **index.html** in a browser. No server, account or data upload is required. Select **中文** to switch languages. Try the capacity comparison, then change the limit in the W52 planner and export a simulated order.

[Browse the original R and Quarto study](https://github.com/xyq100000-gif/retail-demand-modeling/tree/archive-v1-store-models) · [Original revision](https://github.com/xyq100000-gif/retail-demand-modeling/commit/13d105b4ab9c4f5b5114b41041e9c2c675a003a4)

The first version compared six models for recorded store sales. This revision reproduces those benchmarks, checks what was available at forecast time and adds a separate, fully reproducible public ordering study.

![Dashboard showing the selected rule and the specified 12-week comparator on all 12 evaluation weeks](reports/dashboard.png)

## The decision in three comparisons

| Question | Comparison | What happened |
|---|---|---|
| What if shortages cost three times as much as excess? | Specified 12-week empirical quantile vs selected model, 9,732 one-week decisions | Simulated loss fell **8.03%**, from 38,739 to 35,629. The selected rule proposed 4,718 more units. Other equally optimal empirical quantile conventions narrowed the advantage to 3.75–3.95%. |
| What if the same number of units must fit? | Proportional cuts vs allocation by expected marginal benefit, both using 81,810 units | Simulated loss fell **1.88%**, from 44,017 to 43,189. The lowest-volume group’s shortage rose from 575 to 969 units. Protection of slower sellers needs an explicit service objective. |
| Does a more elaborate store model help? | Equal-weight average RMSE across three later 12-week windows | With history alone, the selected challenger was **0.63% worse** than the historical mean. With same-week price and promotion fields, the conditional challenger reduced RMSE **4.67%** against the earlier additive model. Advance availability of these fields is unverified. |

The two ordering percentages use different comparators. They cannot be subtracted or added. The capacity analysis is exploratory. The simulated losses are hypothetical scores, with no link to realised commercial savings.

**Recommendation.** Test an allocation rule alongside existing orders with real stock, product sizes, lead times and minimum availability requirements. On the sparse sales sample, retain the simple history baseline while collecting more complete historical records. Only use planned prices if timestamped snapshots show what the forecaster actually knew.

## Run it

Use CPython 3.14 in a new environment. The checked Windows run used Python 3.14.3. Installation requires the dependencies or a local wheel cache. Execution after installation uses no network.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/reproduce.py --demo
```

On macOS or Linux, use `python3.14 -m venv .venv` and `.venv/bin/python` for the other two commands. Numerical verification was performed on Windows. Other platforms may give small floating-point differences.

The verification command creates a new folder under `runs/` and checks the public result tables, future-label perturbations, integer allocations and the W52 example. It writes a local receipt and individual logs. The optional `--demo` flag runs the store pipeline on artificial data. It cannot reproduce private sales scores.

For individual runs, use the environment's Python executable in place of `python` below. Choose a fresh folder for each command.

```sh
python -m unittest discover -s tests -v
python -m retail_lab public --out runs/public
python -m retail_lab plan --ratio 3 --capacity 7161 --out runs/plan
python -m retail_lab demo --out runs/demo
```

## Walk through the evidence

1. **Backtest.** All 15 rules were compared on W28–W39. A blend was chosen before scoring W40–W51 and ranked third at the primary cost ratio. Inspect [all policies](reports/public/summary.csv), [weekly scores](reports/public/weekly.csv) and [tie conventions](reports/public/tie_checks.csv). There are only 12 evaluation weeks.
2. **Capacity.** At the main limit the model implied 4.62% less expected loss, whereas the replay showed 1.88%. The final three weeks were worse than pro rata. Review [weekly losses](reports/public/capacity_weeks.csv) and [group totals](reports/public/capacity_bands.csv). Group quotas were introduced after seeing the initial allocation shift.
3. **W52 planner.** Try a limit of 7,161 and change the loss ratio. The [worked example](reports/public/capacity_group_example.csv) includes one row per public product. W52 is unobserved. No actual order or prediction score exists for it.
4. **Store study.** Compare [history and contemporaneous estimates](reports/sample/summary.csv) separately. A [different coverage check](reports/archive/coverage_check.csv) uses 16,763 additional same-period observations. In a separate [history experiment](reports/archive/history_depth.csv) the same simple estimator reduced pooled RMSE by 4.77% and 6.63% with richer prior histories.
5. **Evidence trail.** See the [initial plan](docs/protocol.md), [public selection](docs/public_lock.json), [store selection](docs/sample_lock.json), [independent challenger](docs/peer.md) and [later analyses](docs/methods.md). These are local design records. Older store results had already been inspected.

## Project map

| Location | Contents |
|---|---|
| [retail_lab/](retail_lab/) | Input validation, fixed-origin estimators, rolling simulation, allocation and provenance checks |
| [sql/](sql/) | Calendar-gap audit, lagged features and segmented forecast metrics in SQLite |
| [tests/](tests/) | Unit and integration tests with public, synthetic and aggregate evidence |
| [scripts/](scripts/) | Independent numerical checks, R replication, dashboard and report builders |
| [data/](data/README.md) | Public derivative, input contracts and source details |
| [reports/](reports/) | Aggregate sales evidence, public plans and reproducibility manifests |

## Scope and credit

This is an AI-assisted, post-course portfolio extension. AI assistance included model design, software implementation, numerical checks, visualisation and drafting. The earlier model summary is retained as a historical benchmark. The new experiments are separate from the original assessment. No affiliation with the retailers or deployment is implied.

Tan, J. (2014). [Sales Transactions Weekly](https://doi.org/10.24432/C5XS4Q) [Dataset]. UCI Machine Learning Repository. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The distributed derivative keeps the original product identifiers and ordered weekly counts. It removes derived fields and sorts products. See [data notes](data/README.md) for transformations, store provenance and limits on what is distributed.
