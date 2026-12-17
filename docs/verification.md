# Reproducibility notes

## What has been run

The reference run used a new Windows virtual environment with Python 3.14.3 and the versions in [requirements.txt](../requirements.txt). NumPy, OpenMP, MKL and related thread pools were limited during verification. R 4.5.1 was used separately to refit the six earlier models with base R. The store, archive, public, plan and synthetic modes were executed locally. This package can be inspected without any credentials.

[Public run manifest](../reports/public/run.json) · [Sample run manifest](../reports/sample/run.json) · [Archive run manifest](../reports/archive/run.json)

Run `python scripts/reproduce.py --demo` from the root of the project after installing the pinned dependencies. It writes a new time-stamped folder under `runs/`. A named output can be provided with `--out`. The script stops on errors and retains stage logs. A successful run checks the 16 public output files against the release, allowing up to 10⁻⁷ absolute difference for floating-point fields. The run metadata is checked separately. The strict public selection check requires the locked development losses, fixed information window and specified cost ratios.

The `public` program verifies the input matrix and the protocol against the selection record. The `sample` program checks the recorded model specifications and protocol. The [peer choice](peer_lock.json) includes a fingerprint of the independent estimator. SHA-256 hashes detect differences from the supplied files. A local hash is not proof of an independent timestamp, study registration or out-of-sample novelty.

The public run includes all 16 output tables and summaries. Store and archive manifests cover the aggregate files distributed here. Private input fingerprints, weekly store extracts, raw totals and local logs are excluded. Reproduction creates a new local receipt. The independent code below makes the checks inspectable without publishing workstation logs.

## Independent checks

| Check | Result | Evidence |
|---|---|---|
| Store specification replication | Base R rolling and replay RMSE and MAE for M0–M5 agreed with the prior rounded summary within 10⁻⁵. | [R implementation](../scripts/verify_legacy.R), [earlier summary](../reports/evidence/stage2_model_summary.csv) |
| Numerical fit | A separate Fisher-scoring fit reproduced 24 H9 and P9 metrics across six eligible origins. Maximum discrepancy was 4.56 × 10⁻⁷. | [Independent solver](../scripts/verify_nb2.py) |
| Matrix reconstruction | A separate public implementation bypassed the SQL and main forecast functions, refit the same scikit-learn estimator and used alternative count-quantile inversion. It matched 15 development rows, 75 totals, 900 weekly rows, 225 bands and 811 W52 rows. | [Independent calculation](../scripts/verify_orders.py) |
| Future-label perturbation | The 41,361 non-initial SQL feature rows matched raw prefixes. Replacing all quantities from W28, W40 or W51 onward left 218,970 forecast and decision entries at those origins unchanged. | [Perturbation check](../scripts/verify_no_future.py) |
| Allocation | Exhaustive tiny instances matched the discrete optimum. A separate heap allocator and direct expected-loss summation checked 108 weekly entries, nine totals and 811 example products. The group-quota calculation was also independently repeated. | [Capacity check](../scripts/verify_capacity.py), [band calculation](../scripts/verify_band_caps.py) |
| Archive | Exact row keys and field tolerance checks passed. A separate reaggregation verified all 15 history-depth records and ten block-sensitivity records. | [Match statistics](../reports/archive/provenance.json), [second implementation](../scripts/verify_depth.py) |
| Viewer | Local Edge tests covered both languages, five sections and five screen widths from 320 to 1,440 pixels. CSV quantities for 811 products matched the Python plan. Across five ratios, ten ceilings and three rules, 121,650 product quantities agreed. | [Worked plan](../reports/public/capacity_group_example.csv), [viewer source](../scripts/dashboard.template.html) |

Independent here means separate implementations or numerical routes in the same AI-assisted project. The checks do not constitute an external human review or a replication on a different business.

## Individual commands

Public checks use only the derivative, reference documents and outputs. Use ordinary Python with assertions enabled. Never use `-O` for these checks.

```sh
python -m unittest discover -s tests -v
python scripts/verify_no_future.py .
python scripts/verify_orders.py data/public_weekly.csv reports/public docs/public_lock.json
python scripts/verify_capacity.py data/public_weekly.csv reports/public
python scripts/verify_band_caps.py data/public_weekly.csv
```

For someone who already has the authorised local inputs, the following additional commands reproduce the checks of the earlier analysis. The two original inputs are excluded.

```sh
Rscript --vanilla scripts/verify_legacy.R path/to/grocery.csv reports/evidence/stage2_model_summary.csv
python scripts/verify_nb2.py path/to/grocery.csv reports/sample/comparison.csv
python scripts/verify_depth.py . path/to/grocery.csv path/to/reference.xlsx reports/archive
```

## Rebuild presentation files

```sh
python scripts/build_dashboard.py --out runs/viewer.html --language en
python scripts/build_dashboard.py --out runs/viewer_zh.html --language zh
python scripts/build_report.py --out runs/Case_Study.html
```

First create the parent folder using a normal run. Open the report in a current desktop browser and print on A4 at 100% with backgrounds enabled, no print headers or footers and no extra margins. The supplied PDF was generated using Chromium-based Edge. The report combines calculated tables with text tied to this release. If the reference experiments change, revise the narrative as well as the numbers before rebuilding.

## Interpreting a rerun

Line endings affect hashes. Most text uses LF. Git preserves the recorded byte sequences of selection files, the independent estimator and the history-depth plan. The reference output directory is protected by the command-line runner, which also rejects a non-empty destination. The supplied scripts do not access external services. Opening source links is optional. Numerical differences on other processors or libraries should be investigated from the logs rather than resolved by choosing a different winner.


## Optional browser checks

The interactive file needs no installation. To repeat the browser QA as well, the optional check uses Node.js with Playwright 1.62.1 available to Node and Microsoft Edge installed. Set `RETAIL_BROWSER_PATH` to an alternative Chromium executable if needed. Neither tool is required for the Python tests or the interactive file. Supply a fresh output folder.

```sh
node scripts/verify_viewer.cjs runs/browser
python scripts/verify_allocations.py runs/browser
```

The first script tests the controls and downloads through a local browser and records the quantities used in the interface. The second cross-checks the exported quantities against Python for all 811 public codes. Both run locally.
