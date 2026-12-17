# Data and attribution

## Public matrix distributed with this project

Tan, J. (2014). [Sales Transactions Weekly](https://doi.org/10.24432/C5XS4Q) [Dataset]. UCI Machine Learning Repository. [UCI record 396](https://archive.ics.uci.edu/dataset/396/sales+transactions+dataset+weekly) · [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) · [Source archive](https://archive.ics.uci.edu/static/public/396/sales+transactions+dataset+weekly.zip)

[public_weekly.csv](public_weekly.csv) is a derivative of the original CSV. It includes 811 product codes in lexical order and 52 integer counts per row. The column labels W0 to W51 preserve the supplied sequence. The 11,899 explicit zeros are intact. The original MIN, MAX and Normalized columns are excluded to avoid using future information. No calendar date or currency is inferred. Neither the data provider nor the retailer endorses this project.

| Object | SHA-256 |
|---|---|
| UCI ZIP retrieved for this analysis | `dededa20f199af8f2bb96184bb1696befda902849a700bde283fe763afc90ba9` |
| Unzipped CSV | `6f939a928c04820bc291a6184f4f1d0be694b8de58d949e808852804f25969c3` |
| Released counts and product codes | `16ca6a91fa32c51b109488d604171e086b9387fa75dc675435e47a6657bd1082` |

To verify the transformation from an existing local copy of the original CSV, run the following from the project root. The optional `--out` destination must be new.

```sh
python scripts/prepare_public.py path/to/original.csv --out runs/derived.csv
```

The `public` command checks both the supplied derivative and the local analysis protocol. The `plan` command can also accept a matrix with the same names through `--input`. Provide one unique, safe product code per row and exactly one non-negative integer count in each of W0–W51. Extra columns are ignored. Use a population with enough positive observations to train a pooled count model. Do not reuse this model without validating it on a new application.

## Sampled store sales

The earlier educational extract and the comparison workbook stay outside the release. The workbook is a pinned [third-party snapshot](https://github.com/sanyamjain15/Breakfast-At-The-Frat/tree/c9277636425ee791700ddbd3c219d69f174bdd48/dunnhumby_Breakfast-at-the-Frat) of *Breakfast at the Frat*. See [dunnhumby source files](https://www.dunnhumby.com/source-files/) for context. The snapshot is used as a provenance and coverage check. It is not an independent retailer or a new forecast period. No right to redistribute either original input is assumed.

The 9,996-row sample matches one-to-one on store, UPC and week with zero mismatches across seven non-key fields at the stated tolerance. Of 111,270 positive rows for these 12 products in the reference snapshot, 111,176 are complete for all required fields. The archive coverage score uses complete additional keys for the same 24 weeks. The separate history-depth experiment allows earlier counts even when a price is missing. See the [aggregate audit](../reports/archive/provenance.json).

| Field | Constraint and role |
|---|---|
| `STORE_NUM`, `UPC` | Character identifiers. A store, item and week key may occur only once. |
| `MANUFACTURER` | Consistent within item. Used in selected auxiliary estimators. |
| `WEEK_END_DATE` | Numeric weekly marker. Successive distinct values are seven units apart. Ordinal week 1 is the first observed week. |
| `UNITS` | Non-negative integer outcome. All observed sample rows are strictly positive. |
| `BASE_PRICE`, `PRICE` | Positive prices. Signed markdown is 1 − PRICE / BASE_PRICE. Values above base are retained. |
| `DISPLAY`, `FEATURE`, `TPR_ONLY` | Binary promotional indicators. A row is promotional when at least one is 1. |

For a local authorised input, `sample` expects at least 156 consecutive weekly positions. The development-only option needs 96. `archive` checks the specific source fingerprint and exact match before producing aggregate scores. A synthetic panel cannot be passed off as a verified match.

```sh
python -m retail_lab sample --input path/to/grocery.csv --dev-only --out runs/dev
python -m retail_lab sample --input path/to/grocery.csv --out runs/sample
python -m retail_lab.provenance path/to/grocery.csv path/to/reference.xlsx
python -m retail_lab archive --input path/to/grocery.csv --workbook path/to/reference.xlsx --out runs/archive
```

Keep private inputs outside source control. The public `demo` command uses a seeded, independent data-generating process with 42 stores, nine products and 156 weeks. It deliberately subsamples rows, introduces promotional variation and uses positive counts. Its scores demonstrate the pipeline only.
