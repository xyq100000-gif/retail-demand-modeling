# Conditional and history-only partial pooling for sampled sales

## Target and information

Estimate the mean of recorded weekly unit sales for a queried store and item. The course extract is a sample of transaction-positive rows. It gives neither a complete assortment nor exposure to all possible store–item weeks. Forecasts and errors apply to sampled rows. No inference about sales on missing rows follows.

The history-only specification uses product ID, manufacturer, store and calendar position. The conditional specification also uses same-week regular price, actual price, display, advertising and temporary reductions. It is a counterfactual-free association model. Actual shelf information may be unavailable when a forecast must be issued. Performance in that track cannot be advertised as the accuracy of a fully prospective operational system.

## Method

Both models minimise a penalised Poisson objective with log link. An intercept remains unpenalised.

    sum_i [exp(eta_i) - y_i eta_i] + 0.5 × sum_j [penalty_j × beta_j²]

Two annual Fourier pairs (weeks 1 through 52, harmonics 1 and 2) capture broad seasonality. The conditional model adds a linear time term in years, log regular price centred on the training mean and divided by 0.1, (1 − actual / regular) divided by 0.2, and the three promotion indicators. No same-period target or target encoding is used. The design matrix contains categorical indicators for training values only. New categories have zero contribution in that block.

| Contribution to log mean | History-only | Conditional |
| --- | ---: | ---: |
| UPC | 1.5 | 1.5 |
| Store | 5 | 5 |
| Fourier term | 30 | 30 |
| Store × manufacturer | 207 | 69 |
| Store × UPC | 765 | 255 |
| Trend in years | absent | 20 |
| Each pricing or promotion term | absent | 1 |

A common store effect learns scale across products. The store × manufacturer intercept captures local affinity shared across a manufacturer's products, while store × UPC allows item-specific deviations. Penalisation keeps the residual contribution of a low-information interaction close to zero and lets informative levels move further. The result is a ridge-penalised log-linear model. It does not estimate random-effect variances or Bayesian credible intervals. The Poisson working mean does not imply equidispersion is empirically true.

The conditional estimator limits extrapolation by capping point predictions at the training-period 99.5th percentile of units. Labels, data inclusion and validation outcomes are never winsorised. Removing the cap is a predeclared sensitivity check. The cap may reduce accuracy in genuine demand spikes. The history-only estimator is uncapped.

## Selection protocol

Development used expanding training origins 48, 60, 72 and 84, each forecasting the following 12 weeks as one fixed batch. The first origin includes seven unseen product rows. The bridge to the earlier additive model uses a zero-contribution categorical fallback there. Later bridge origins have all training categories required by the baseline. Active unknown levels still need business validation.

Initial candidate families used additive or nested log-linear effects, optional recency weighting, promotion slopes, manufacturer-specific calendar effects and fixed working overdispersion. Development errors suggested over-extrapolation on extreme campaigns. Follow-up candidates tested stronger pooling, training-only price bounds and caps, then ablated calendar terms and examined sensitivity. Development scores were reused for design. They are tuning evidence.

The primary metric was the arithmetic mean of per-window RMSE. Selection favoured lighter candidates within 1% of the development minimum. In the history-only track the unpenalised-history bridge scored 13.214, the product-store mean fallback scored 14.297, and the selected penalised model scored 12.908. The best fixed-dispersion fit scored 12.831. The selected model omits its dispersion parameter. The conditional additive bridge scored 8.267 and the selected model scored 7.811. A more involved price-clipping version scored 7.746. The selected estimator avoids per-manufacturer price clipping.

The candidate family was locked before scoring subsequent windows. The fitted specification codes in peer_search.csv map to RH for historical forecasts, RP for conditional estimation and RU for the uncapped sensitivity analysis. The [local lock](peer_lock.json) records the frozen module SHA-256 c12a065d09e36785d08ac11b04f7e65be5023e996b9dd191100ca135590f2502. After the lock, fixed-origin confirmation windows start after weeks 96, 108 and 120. These are internal retrospective checks. They have not been hidden from older project-level analyses. The legacy five-origin bridge combines development origins 72 and 84 with the three confirmation origins. It is useful only to compare like with like. The original peer confirmation stops at week 132. The main release also replays RH, RP and RU from origin 132 and scores the additional archive keys as supplementary diagnostics.

## Reporting uncertainty

The unit of resampling is a calendar week with every store and item that week. Within each 12-week window sample circular blocks of three adjacent weeks with replacement, recompute each model's RMSE or MAE, then average across fixed origins. Models use identical bootstrap draws. Intervals are the 2.5th and 97.5th percentiles across 5,000 resamples of challenger minus comparator scores. Blocks of two and four weeks test sensitivity. With only three confirmation windows, this is a descriptive resampling range conditional on fitted models. It does not account for changing regimes, the full search path or re-estimation of training samples.

Weekly aggregate WAPE sums the absolute difference between the totals of recorded rows in each week and divides by their total realised units. This can mask store-level errors and changes in the row sample. Paired RMSE, MAE, bias, aggregate error and promotion subsets describe different trade-offs. Upper-tail reporting uses the training 90th percentile and is retrospective only.

## Technical checks

The frozen estimator accepts data frames and returns a vector in the original score-row order. For the history-only scenario, call fit_predict with plan=False and omit future price and promotion fields. For the conditional scenario include all five plan fields and set plan=True. The optional week_col must name an ordinal index increasing by one weekly. The fitting process reads no future outcome and uses only its own training rows to determine all statistics.

Tests verified chronological guards, label deletion and mutation, row and batch independence, future-plan redaction for history-only, unseen IDs, and training-order reproducibility to numerical tolerance. The first 72-week additive bridge matched the earlier R benchmark to within 0.000001 RMSE.


## Peer-search ledger

The local development table [peer_search.csv](../reports/evidence/peer_search.csv) contains 78 runs on four origins. This corresponds to 76 distinct parameter configurations including benchmarks, with two exact settings repeated in later sensitivity work. These are exploratory comparisons in the independent model family. They do not alter the main selection nor turn old outcomes into unseen evidence. The table is an audit record. The small release estimator implements only RH, RP and RU. RMSE at each origin is reported alongside means across origins, with equal weight on each window.

- plan selects the information set. A blank configuration designates the historical store–item mean with item and overall fallback.
- level 0 is an unpenalised additive bridge, level 1 adds the two pooled store interactions, level 2 adds varying response by manufacturer and level 3 adds manufacturer seasonality. For history-only fits level 2 controls the manufacturer trend instead of any contemporaneous response.
- half_life specifies exponential downweighting of older observations in weeks. Zero keeps all observations equally weighted.
- alpha denotes a fixed NB2 working dispersion. Zero selects Poisson. adjust scales the shrinkage of the interaction blocks. The selected Poisson estimators use adjust values 9 and 3 in the history and conditional tracks respectively.
- trend and season switch the linear drift and annual harmonics. rich and context add store, product or manufacturer promotional slopes and discount splines. lean and regularize test smaller varying-coefficient sets.
- bound clips scoring prices to the training range by manufacturer. Neither frozen estimator clips an input price. cap limits predictions at a training quantile. The sensitivity fit uses no cap.
