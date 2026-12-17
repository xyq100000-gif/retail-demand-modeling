# Methods and decision boundaries

## Why two studies?

The original store extract records a sample of positive sales rows. The analyst is given the store, item and week to score. Even perfect accuracy on those rows would leave the missing assortment unknown. Separately, a public matrix contains explicit product purchases including zeros. It supports an illustrative single-period decision model. The studies share a question about information timing. Their population, units, calendar, training labels, fitted coefficients and business interpretation stay separate.

[Local evaluation plan](protocol.md) · [Public choice](public_lock.json) · [Store choices](sample_lock.json) · [Independent challenger notes](peer.md)

## Public one-period study

### Chronology

Use all 811 products and the given order of columns. For target week w, training, calibration and features stop at w−1. At W28 the analyst has 28 historical observations per product. When W28 ends it can be used for W29. After scoring W28–W39, choose one method by total loss at the 3-to-1 assumption. Keep the rule fixed and re-estimate parameters weekly through W51. The W52 example uses all 52 historical weeks and has no observed outcome.

The SQL in [weekly_features.sql](../sql/weekly_features.sql) orders each product by week. The current quantity does not appear in the query output. Window expressions end at one preceding row. The input is a complete rectangular matrix, so this is exactly one week. Cross-sectional features use only historical portfolio counts. Normalised features and full-series extrema never enter the model.

### The action is a quantile

Write Y for a non-negative purchase count, q for a proposed integer quantity and k for the hypothetical shortage cost. Excess costs one. The single-period loss is

```text
L(q,y) = k max(y − q, 0) + max(q − y, 0).
```

Adding the j-th unit saves k if Y ≥ j and costs one otherwise. If F is the predictive CDF, the expected reduction is

```text
g(j) = k P(Y ≥ j) − P(Y < j) = k − (k+1) F(j−1).
```

Choose the smallest q for which F(q) ≥ k/(k+1). When equality holds, an extra unit can be neutral. At 3 to 1 the target is 0.75. With 12 historical purchases the specified empirical rule chooses the ninth order statistic. Every integer through the tenth observation has the same empirical loss. The comparison using the midpoint rounds halves up. Its result and the upper endpoint are post-selection checks in [tie_checks.csv](../reports/public/tie_checks.csv). They change only the empirical comparator.

This is the discrete [single-period inventory problem](https://ocw.mit.edu/courses/15-760b-introduction-to-operations-management-spring-2004/a6608e17a8ec8957ab797240629d9d6a_lec6_invntry.pdf#page=20). It ignores carry-over, substitutions, returns, existing stock, shelf constraints, supplier lead times and lost sales. Observed purchases proxy requirements. We have no estimate of actual margin or holding cost.

### Candidate families

| Codes | Mean or empirical distribution | Action |
|---|---|---|
| `mean4` | Trailing four-week product mean | Round halves up, independent of k |
| `emp4`, `emp12`, `emp24` | Empirical trailing counts | Smallest qualifying integer quantile |
| `pois4`, `pois12` | Trailing product means | Poisson quantile |
| `gamma12` | Shape = sum of 12 purchases + 0.5, rate = 12 | Gamma–Poisson predictive quantile |
| `scaled` | Product 12-week mean × total four-week mean / total 12-week mean | Poisson quantile |
| `mix` | 70% scaled + 30% four-week product mean | Poisson quantile |
| `residual` | Scaled mean, standardised prior forecast errors over 12 weeks | Pooled residual quantile by forecast band |
| `boost` | Pooled histogram gradient boosting with Poisson loss | Poisson quantile |
| `boost_cal`, `level_cal`, `recent_cal` | Boosted, scaled or four-week mean | Eight weeks of earlier forecast residuals pooled by five forecast bands |
| `boost_blend` | 60% boosted + 40% scaled | Poisson quantile |

For the boosted estimator, pool product-week examples from W12 through the week before scoring. Inputs are the previous count, four- and 12-week means, 12-week zero count, 12-week raw second moment and expanding historical mean. Use 65 iterations, learning rate 0.07, at most nine leaves, minimum 55 observations per leaf and L2 penalty 15. Early stopping is off. No product identity or current-week information enters these six inputs. The Poisson objective fits a non-negative mean. Using its quantile adds a distributional assumption.

The standardised residual is (y−m)/√(1+m) for a forecast m issued before y was observed. Earlier estimates are recomputed or cached using only their own prefixes. The five calibration bands split at 1, 3, 8 and 18. The three-band residual alternative splits at 1 and 10. Fewer than 25 calibration errors trigger a pooled fallback. Shift the current estimate by the matched residual quantile times √(1+m), round halves up and truncate below at zero. This procedure does not guarantee coverage.

Two development rounds considered 11 then four strategies. Minimise development loss, favouring lower recorded complexity among candidates within 0.5% of the minimum. At 32,611 the threshold was 32,774.055. Plain boosting scored 32,778, just outside it. Only the blend qualified. This narrow margin is a reason to retain the simpler tree in future checks. See [all development scores](../reports/public/development.csv).

### Read the diagnostics together

- The model was selected at 3 to 1. [Recomputed ratios](../reports/public/summary.csv) use a new quantile for each k. [Fixed-action losses](../reports/public/fixed_action.csv) rescore the original quantities under each k. At 2 to 1 the original rule scores 29,697 against 29,785 for the newly computed quantile. An assumed distribution can be imperfect.
- At 3 to 1, the selected rule requested 95,302 units against 90,584 for the empirical rule. Shortage fell by 1,957 and excess rose by 2,761. The change is −3,110 points. The uncapped comparison permits more units.
- The selected mean has RMSE 3.490 and pooled bias −2.30%. The mean is below the aggregate purchase total in every evaluation week. The proposed quantities can exceed this mean deliberately.
- Strict and inclusive coverage are 51.63% and 77.86%. A discrete predictive quantile need not have exact inclusive coverage of 75%. Historical strata use each product’s trailing 12-week mean. Low is below one, middle is one to below ten, high is ten or more. The high group has inclusive coverage 72.49%. This is purchase coverage, without availability data.
- [Paired resampling](../reports/public/stability.csv) keeps all product rows and compared rules together by week. Draw 3,000 circular sequences of 12 weeks using block lengths 1 through 4. With two-week blocks the middle 95% of improvements is 6.74–9.11%. This describes sensitivity to the 12 weeks observed. It omits model search and drift uncertainty.
- Dropping any one week from scoring only gives a gain range of 7.79–8.39% over the empirical comparator. Omitting W51 alone puts the blend first among all 15 methods. The full comparison retains W51, ranks the blend third and keeps the model chosen on development.

### Allocation with a shared limit

The [capacity exercise](capacity_plan.md) was added after reading the original public results. At each origin, set a unit budget B equal to the floor of 90%, 100% or 110% of the prior four weeks’ average total purchases. Reuse the selected forecasts at k = 3.

Sort useful unit increments by descending g(j), equivalently ascending F(j−1), breaking ties by earlier unit number then product code in lexical order. Each product has a non-increasing benefit sequence. Within each product, a later increment can always be replaced by an earlier skipped increment at no cost. The globally highest B positive benefits therefore form a feasible optimal prefix for each product. If fewer than B gains are positive, leave the remaining space unused. Linearity of expectation suffices for additive losses. Independence of products is unnecessary. Unequal pack sizes, minimum orders or multiple resource constraints can invalidate this simple solution.

For the proportional comparator, multiply each unconstrained action by min(1,B / total actions). Take floors and allocate residual units by largest fractional remainder, breaking ties by product code. The second comparator uses the same marginal rule with a trailing 12-week empirical distribution. At the main limit, proportional, shared Poisson and empirical rules scored 44,017, 43,189 and 44,573. With identical total allocation, shortage and excess change equally. The 207-unit reductions in both give 828 fewer points.

The [group experiment](group_plan.md) followed inspection of the allocation shift. Preserve each volume band’s proportional total and reallocate within it by the same marginal ordering. At the 100% ceiling, expected loss under the fitted model fell from 36,543 to 36,209 but replay loss rose by 52. This protects only group totals. A genuine service constraint requires a defined target and real availability information. [All group comparisons](../reports/public/capacity_bands.csv).


## Store sales study

### Availability and time

Use an expanding training prefix and predict a complete 12-week block without updating. Development origins are weeks 48, 60, 72 and 84. Later origins are 96, 108 and 120. The bridge to earlier work uses 72, 84, 96, 108 and 120. Because it overlaps development, it is useful only for like-for-like replication. The 24-week replay starts after week 132. These periods were exposed in previous project work. No store period is claimed as a fresh blind test.

A query supplies store, UPC and ordered week. The history-only candidates use historical counts and these identifiers, with a training-only product-to-maker mapping for the nested variants. Conditional candidates also see regular price, realised discount, display, feature and temporary-price-reduction indicators. D1 adds only the three flags to an additive calendar model. It tests their predictive contribution. Their availability is unverified. A real implementation would need plan snapshots timestamped before forecast issue. See [ex-ante and ex-post prediction](https://otexts.com/fpp3/regression.html) and [rolling forecast origins](https://otexts.com/fpp3/toolbox.html).

Group encodings, transformations and caps are estimated on training rows. Unseen levels have zero loading in the relevant block. H0 uses a store–product mean, then a product mean, then the global mean. Seven score rows at the earliest development origin involved an unseen product. There is no imputation of sales into absent weeks. In particular, the preceding observed row is not necessarily last week's observation. [SQL gap audit](../sql/panel_audit.sql).

### Selection and model variants

Three rounds compared 34 main candidates, plus the fixed D1 diagnostic. The first included simple means, additive count models, varying effects, regularised interactions and boosted trees. The second tested recency, omission of a linear trend, fixed-dispersion working likelihoods and blends. The third examined nested effects, response and variance ablations, trend and prediction caps. All variants are in the [main model record](sample_lock.json). The [search scores](../reports/sample/development.csv) are tuning results.

The history winner on development was H10 at 12.756. H9 at 12.856 was within the 1% preference band. Among the near-tied choices it uses a single interaction penalty and no tree ensemble or nested maker term. P9 had the best conditional development RMSE, 7.672. These selections remained unchanged after later data were scored. A parallel challenge explored 78 runs representing 76 distinct configurations, including benchmarks. Only its three designated variants were integrated. The families were not pooled into one retrospective search.

| Code | Inputs and model |
|---|---|
| H0 | Hierarchical fallback of historical means |
| H1, H2 | Additive Poisson store and product terms, with H2 adding trend and two annual Fourier pairs |
| H9 | Log mean, additive effects, two annual Fourier pairs, penalised store × item term with strength 250, fixed NB2 dispersion 0.20, no linear drift |
| M4 | Prior additive Poisson reference, store, product, linear trend, two annual harmonics, log base price, signed discount and three flags |
| P1 | M4 with a penalised store × item term of strength 90 |
| P9 | Seasonal count mean without drift, dispersion 0.12, pair penalty 160, product-level deviations for discount and the three flags with penalty 300 |
| RH, RP, RU | Independently developed pooled Poisson history, conditional capped and conditional uncapped estimators |

In the regularised log-mean models, the training mean of log base price is removed, then the result is divided by 0.25. Signed discount is five times (1 − PRICE / BASE_PRICE) for modelling. Common location and product indicators receive a small symmetric penalty to resolve aliasing with the intercept. A year is 52 weeks by convention. With η = Xβ and μ = exp(η), the fixed-α [NB2](https://www.statsmodels.org/stable/generated/statsmodels.genmod.families.family.NegativeBinomial.html) working variance is μ + αμ². The mean model minimises the following expression up to constants independent of β.

```text
Σᵢ wᵢ [(yᵢ + 1/α) log(1 + αμᵢ) − yᵢηᵢ] + ½ Σⱼ λⱼ βⱼ²
```

For α = 0 replace the bracket with μᵢ − yᵢηᵢ. For α > 0 multiply the observation weight by 1 + α × training mean to keep the penalty scale comparable near the mean. Recency variants also normalise exponential weights to mean one. L-BFGS-B operates on a diagonally rescaled sparse design. A second Fisher-scoring implementation independently builds the design for H9 and P9. These are regularised working models for observed rows, with neither a fitted sampling mechanism nor a claim that the observed positive-only distribution follows an untruncated NB2 law.

### Scoring and uncertainty

With residual e = prediction − observation, RMSE = √mean(e²), MAE = mean(|e|), WAPE = Σ|e| / Σy and bias = Σe / Σy. For the primary store comparisons, average window RMSE and MAE equally and pool the numerator and denominator of ratios. Pooled RMSE instead takes the square root after aggregating squared errors. The [results file](../reports/sample/summary.csv) provides both. For the same 2,471 rows the H0 values are 12.137 and 12.180 respectively.

Weekly circular blocks are sampled within each fixed-origin window. Each of 3,000 replicates uses the same week indices for both methods and retains the original number of weeks in the window. The three-week descriptive range for the change P9 minus M4 in average RMSE is −0.662 to −0.118. For H9 minus H0 it is −0.501 to +0.550. Only three later windows are available. These ranges omit training and selection uncertainty. [Block sensitivity](../reports/sample/block_sensitivity.csv).

The 24-week replay contains 417 promotional rows out of 1,649. Under P9, 63.90% of squared error falls on these rows, yet their WAPE is lower. The choice of loss and denominator matters. P1's lower replay RMSE comes with larger negative aggregate bias than P9. Determine a business objective before recommending any estimator.

### Scenario inputs and archive evidence

- **Price stress.** For the first 132 weeks all 5,691 unflagged training rows have zero discount. Moving every replay discount by five percentage points generates unsupported combinations. [Full stress](../reports/sample/price_stress.csv) treats that as input error. [Bounded stress](../reports/sample/pricing_support.json) changes 334 eligible promotional rows only, clipping shifts at the historical range for the same UPC and exact flag pattern. Both hold actual outcomes fixed and provide no causal price elasticity.
- **Coverage.** [Pre-check note](archive_plan.md). Use only sample history through week 132 for training, then evaluate the same fitted specifications on 16,763 other complete archive keys in the same weeks. P1 was included as a secondary comparator after its later performance was known. These scores assess coverage within the same source. The snapshot's provenance and tolerance checks are [recorded here](../reports/archive/provenance.json).
- **History depth.** [Exploratory design](depth_plan.md). Return to original sample queries and fit H0 using a richer prior record at each cutoff. Include earlier positive units even if price is missing. At week 132 the training prefix increases from 8,347 to 92,851 rows, while the median prior support per query rises from 10 to 129. Analysing identical test queries helps isolate the sensitivity to historical coverage. Changing coverage also changes the mix observed. The optional 13-week half-life made earlier pooled RMSE worse and the final block’s MAE and bias worse than the unweighted richer history. The final RMSE alone favoured recent weighting.

## Before any field trial

Define a collection date, information cutoff, product range and evaluation population. Obtain in-stock flags, sales including true zeros, planned promotion snapshots, lead times, pack sizes, stock carry, holding cost, unit margin and service requirements. Agree the comparator and objective in advance. Run shadow orders first. Evaluate a new, untouched period at the appropriate lead time, including segment harms. A commercial effect would require separate evidence.
