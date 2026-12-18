# UK sales panel

[The CSV](../data/uk_weekly.csv) counts gross positive units recorded for UK customers of one online gift retailer. The study uses these observations as requests in a simulated inventory system. The files give no history of stock availability, product listings, lost sales or delivery times. Demand beyond recorded transactions and the retailer's actual costs remain unknown.

## Attribution and scope

The panel adapts Daqing Chen's [Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii), UCI Machine Learning Repository, 2012, [DOI 10.24432/C5CG6D](https://doi.org/10.24432/C5CG6D). The checks use Chen's [Online Retail](https://archive.ics.uci.edu/dataset/352/online+retail), 2015, [DOI 10.24432/C5BW33](https://doi.org/10.24432/C5BW33). Both sources and this aggregate adaptation are available under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Retain this credit, the licence link and a note of changes when reusing the data.

The changes are date selection, filtering, code normalisation, cohort selection and weekly aggregation. The export contains a stock code and 104 integer counts per row. It omits transaction identifiers, customer fields, descriptions and prices. The [audit file](../data/uk_source.json) records the source URLs, SHA-256 digests, row counts and checks.

## Two sheets, one timeline

Use invoice dates as stored, without a time zone conversion. Take dates before 1 December 2010 from the first sheet and all later dates from the second. Both sheets cover 1–9 December 2010. Each has 22,523 lines there. Counts match for every combination of day, normalised product, quantity, price, country and cancellation flag. This comparison ignores identifiers and time of day. Within a selected sheet, keep repeated lines because the source has no unique line identifier.

Keep the 104 full Monday–Sunday weeks from 7 December 2009 to 4 December 2011. The split between sheets falls within W51. The first 14,405 and last 17,707 lines outside full weeks are excluded. Assign every remaining line to its first applicable exclusion below.

1. The customer country differs from `United Kingdom`. UCI defines this field by residence.
2. The invoice starts with C after trimming and uppercasing, which UCI marks as a cancellation.
3. Quantity is zero or negative.
4. Unit price is zero or negative.
5. The trimmed, uppercased stock code fails a full match to `[0-9]{5}[A-Z]{0,2}`.

This last rule keeps lettered product variants while dropping codes such as postage. It can exclude unusual products and cannot certify a consistent physical item over time. Among accepted codes, 168 have multiple raw spellings. Customer identifiers and descriptions may be missing without excluding the line.

| Source | Raw lines | Accepted lines | Units before cohort selection |
| --- | ---: | ---: | ---: |
| Year 2009-2010 | 525,461 | 437,513 | 4,420,311 |
| Year 2010-2011 | 541,910 | 467,650 | 4,430,296 |
| Combined | 1,067,371 | 905,163 | 8,850,607 |

The one-year UCI release has 541,909 raw lines. The one-line count difference occurs in the excluded final partial week. From 1 December 2010 through 4 December 2011, both releases agree on all 253,263 nonempty eligible product-days and their units. This checks the extraction against a second release of overlapping observations from the same retailer. It adds no sales to the panel.

## Cohort and gaps

Keep each product with at least one qualifying line in W0–51, through 5 December 2010. Sum its units in every week. No later activity is required. Of 4,663 eligible codes, 4,013 enter the panel. Of those, 893 have no qualifying sale in W52–103. The 650 codes appearing only later account for 872,138 units outside the study. The panel contains 4,500,900 units in its first 52 weeks and 3,477,569 in its last 52. Performance on new products lies outside this design.

A zero means there was no qualifying line for that product and week. It could reflect no orders, a stockout, a product still to launch, a discontinued listing or missing records. Of 417,352 cells, 175,054 are positive. Two weeks have no source lines in **any** country, even before the sale filters.

| Week | Monday | Sunday |
| --- | --- | --- |
| W3 | 28 December 2009 | 3 January 2010 |
| W55 | 27 December 2010 | 2 January 2011 |

Both columns stay in the CSV as zeros. The [study design](design.md) omits these weeks from its main operating clock and includes them in a calendar sensitivity check. This is a retrospective convention. The source cannot establish whether the retailer closed or knew the gap in advance. The audit's daily coverage counts measure days with any source lines, across all countries.

## Large transactions

The panel retains positive bookings even if later reversed. UCI reports that the retailer served wholesalers. Thirteen eligible lines contain at least 5,000 units, including twelve in the cohort. One large line across the full eligible set has a same-day cancellation with matching product, price and opposite quantity. That pattern alone cannot attribute the cancellation to a specific sale. The largest positive line has 74,215 units and belongs to a later-only product. The largest cohort line has 10,000 units and the largest cohort weekly count is 11,366. The extraction applies no outlier cap.

## Rebuild or verify

The bundled panel and the offline checks require no download. From the repository root, run

```sh
python -m unittest discover -s tests -p "test_uk_source.py"
```

For the optional full replay, keep both source archives outside the repository. The first run can download them from UCI.

```sh
python -m pip install openpyxl==3.1.5
python scripts/prepare_uk.py --cache ../uk-source --download
```

The reader checks both archives and workbooks, rebuilds the aggregates and compares the CSV and audit JSON byte for byte with the bundled files. The CSV uses UTF-8, LF endings and lexically sorted stock codes. Preserve stock codes as strings. A changed source hash requires review.

For offline replay, put `502.zip` and `352.zip` at the cache location and omit `--download`. To write a separate aggregate copy, add `--output ../uk-copy` with a new directory outside the repository. That mode checks the pinned CSV digest and writes both files without replacing the bundled copies.
