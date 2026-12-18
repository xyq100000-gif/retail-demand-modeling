# Sales to customers outside the UK

The [regional panel](../data/export_weekly.csv) pools customer residences outside the UK for the same online retailer and dates as the [UK panel](uk_source.md). This is a geographic transfer check added after the first two evaluations. The two geographic samples use disjoint source lines and share a merchant, product range and sales calendar. Of the 2,865 products selected by early non-UK sales, 2,854 also qualify in the UK. The exercise provides limited evidence about different retailers or entirely new catalogues.

## Attribution and changes

The data adapt Daqing Chen's [Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii), UCI Machine Learning Repository, 2012, [DOI 10.24432/C5CG6D](https://doi.org/10.24432/C5CG6D). The overlapping [Online Retail](https://archive.ics.uci.edu/dataset/352/online+retail) release by Chen, 2015, [DOI 10.24432/C5BW33](https://doi.org/10.24432/C5BW33), supplies a cross-check. Both datasets and this aggregate adaptation are available under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Retain the attribution, licence and a description of changes.

This extract selects by date, residence and sale status, normalises product codes, fixes an opening cohort and pools units by product and week. It includes no transaction, customer or country breakdown. The filename uses `export` for brevity. UCI records country of residence. The file cannot establish where goods shipped or how international fulfilment worked.

## Selection

Use the same calendar, worksheet split, code pattern and gross positive sale rules as the [UK extraction](uk_source.md). Only the residence filter changes. Trim whitespace, ignore case and exclude blanks, `United Kingdom`, `Unspecified` and `European Community`. Keep geographic regions such as the Channel Islands and West Indies as part of the pooled market. No country scores are computed here.

The two worksheets contribute 35,299 and 42,185 qualifying lines. The catalogue contains every code with at least one qualifying non-UK line in W0–51. The 52 weeks ending 5 December 2010 contain 1,085,780 units in 23,328 positive product-weeks. The first-year frequency groups use the same calendar denominator in each market.

| Weeks with sales in W0–51 | Products |
| --- | ---: |
| 1–13 | 2,311 |
| 14–38 | 509 |
| 39–52 | 45 |

A zero records an absence of qualifying lines. It cannot distinguish missing transactions, unavailable items and no orders. W3 and W55 have no raw records across all countries. The data include positive orders even if subsequently reversed. Actual inventory, costs and capacity by geography are unknown.

## Verification

The [audit](../data/export_source.json) records the source digests and disjoint exclusions. The rebuild checks the worksheet overlap and all 37,587 nonempty product-days in the one-year comparison window. It also reconstructs the domestic cohort separately and verifies the original UK digest. The script outputs only the non-UK panel and its audit file.

From the repository root, the source tests run offline with the Python standard library.

```sh
python -m unittest discover -s tests -p "test_*_source.py"
```

The optional source replay uses the same external cache as the UK panel. The download flag fetches missing UCI archives. Omit it to require cached copies of `502.zip` and `352.zip`.

```sh
python -m pip install openpyxl==3.1.5
python scripts/prepare_export.py --cache ../uk-source --download
```

The default command compares the bundled CSV and JSON byte for byte. Add `--output ../export-copy` to write both aggregates to a new external directory.
