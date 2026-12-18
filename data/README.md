# Sales records and reuse

The [UK source record](../docs/uk_source.md) explains the new two-year UK panel and the cross-check against another public extract. See the [regional record](../docs/export_source.md) for the later check on customers outside the UK. All public tables include only stock codes and weekly counts or aggregate evidence. Neither study contains stock histories, supplier lead times or the merchant's costs.

## Separate weekly panel

Tan, J. (2014). [Sales Transactions Weekly](https://doi.org/10.24432/C5XS4Q), UCI Machine Learning Repository. [Dataset record](https://archive.ics.uci.edu/dataset/396/sales+transactions+dataset+weekly) and [source ZIP](https://archive.ics.uci.edu/static/public/396/sales+transactions+dataset+weekly.zip). The dataset and the adapted matrix are available under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Retain attribution and identify any further changes. The sources do not endorse the analysis.

This is the same public derivative used by the [earlier weekly study](https://github.com/xyq100000-gif/retail-demand-modeling/tree/archive-v2-weekly-allocation). Sort the 811 product codes as text, retain W0 through W51 in their supplied order, and drop summary and normalised fields, which use future information. The matrix retains all 11,899 explicitly recorded zeroes. Dates and currency are unknown. The source cannot reveal suppressed demand.

| Object | SHA-256 |
| --- | --- |
| UCI ZIP in the original check | dededa20f199af8f2bb96184bb1696befda902849a700bde283fe763afc90ba9 |
| Original CSV | 6f939a928c04820bc291a6184f4f1d0be694b8de58d949e808852804f25969c3 |
| [Adapted counts](public_weekly.csv) | 16ca6a91fa32c51b109488d604171e086b9387fa75dc675435e47a6657bd1082 |

## Stock inputs for the optional planner

Use one line per product. The header for leads zero and one is `product,available`. For lead two, use `product,available,due_1`. Available is stock **after** receipts due today. The last column is the next period's committed delivery. Counts must be nonnegative integers. The planner processes an optional input locally. Keep operational files and output folders outside the repository.
