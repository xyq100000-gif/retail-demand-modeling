# Could same-day cancellations explain the range result?

This check was added after the [assortment experiment](assortment_study.md) and the [protection test](priority.md). It asks how the **same orders** would have scored with fewer recorded requests. It uses the original order limits, the pooled forecast and the two geographic samples from Daqing Chen's [Online Retail II](https://doi.org/10.24432/C5CG6D), UCI Machine Learning Repository, 2012. The [UK](uk_source.md) and [non-UK](export_source.md) extraction notes document filtering and attribution under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

## What counts as a possible reversal

Match a qualifying positive line to a negative line marked as a cancellation. Require equal calendar date, normalised product code, numeric unit price, original residence label and absolute quantity. Match within the same worksheet date rules as the sales panel. When a key repeats, take the smaller of the two line counts so each side is used at most once. Subtract matched **positive** units once. The negative lines were already absent from gross sales.

The main threshold of 5,000 units per line comes from the earlier source audit. Two broader checks use 1,000 and 1. These are nested alternatives, so their totals must not be added together. The last includes every match under this definition.

Keep each product's cohort, eligibility dates, opening stock, capacity, orders and receipts fixed at the gross-sales replay. For evaluation weeks W78–103, reduce requests by the matched units, reapply the available-stock limit and carry the revised ending balance forward. Holding costs can change after the week of a cancellation. The frozen, once, rolling and protected policies all use the same revised request stream.

## Units removed

| Residence | Minimum line quantity | W0–51 | W52–77 | W78–103 | Adjusted evaluation units |
| --- | ---: | ---: | ---: | ---: | ---: |
| UK | 5,000 | 0 | 74,215 | 0 | 2,629,859 |
| UK | 1,000 | 2,352 | 77,329 | 1,296 | 2,628,563 |
| UK | 1 | 38,835 | 82,664 | 20,341 | 2,609,518 |
| Other locations | 5,000 | 0 | 0 | 0 | 542,422 |
| Other locations | 1,000 | 0 | 0 | 0 | 542,422 |
| Other locations | 1 | 6,233 | 437 | 3,199 | 539,223 |

The large UK offset is in development. Its direct effect on the evaluation request count is zero. Changing the development record could have changed the original decisions. This fixed-order check cannot quantify that effect.

## Broadest matching rule

Possible reversals account for 0.773% of UK evaluation units and 0.590% elsewhere. The order of the four rules by simulated cost is unchanged within each market. Rolling still serves fewer units from the original catalogue than frozen. Protection preserves that service under the revised requests.

| Market and rule | Adjusted cost | Unit fill | Original units served |
| --- | ---: | ---: | ---: |
| UK frozen | 7,312,565 | 54.03% | 1,409,941 |
| UK once | 6,517,446 | 61.83% | 1,365,173 |
| UK rolling | 5,981,647 | 64.27% | 1,261,803 |
| UK protected | 6,628,255 | 62.31% | 1,409,941 |
| Other locations frozen | 2,087,610 | 41.19% | 222,091 |
| Other locations once | 2,063,011 | 47.78% | 218,051 |
| Other locations rolling | 1,982,544 | 53.53% | 210,355 |
| Other locations protected | 2,023,878 | 52.72% | 222,091 |

The key cannot prove a common order or customer. Separate transactions can happen to match, while partial refunds, later returns and price changes can evade the filter. A matched purchase might still have required inventory. These figures describe an alternative scoring convention. They cannot establish net sales or the effect of using corrected demand to learn, choose a policy or place new orders.

## Reproduce both checks

The first command uses the standard project dependencies. It builds a separate scalar replay, checks the [saved range scores](../results/range.csv) and compares product histories, orders, receipts, fills and ending stocks with the numerical program.

```sh
python scripts/check_range.py
```

The second command uses the cached archive from the [UK rebuild](uk_source.md). It verifies the archive, reconciles all product-week counts and compares the aggregate sensitivity with [offsets.json](../results/offsets.json). Both commands print a summary and leave the saved evidence unchanged.

```sh
python -m pip install openpyxl==3.1.5
python scripts/matched_offsets.py --archive ../uk-source/502.zip
```
