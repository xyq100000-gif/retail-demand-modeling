# From observed purchases to target stock

The job of [`targets`](../stocklab/targets.py) is to set an inventory position for each product when an order is placed. The simulator receives outstanding deliveries, deducts the current position from each target, enforces nonnegative orders and rations shared capacity. This separation allows every target rule to face the same stock dynamics. The [inventory design](design.md) also describes separate controllers that make allocation decisions directly.

## Timing and scope

At the start of week $t$, the input contains product rows and completed weeks through $t-1$. An order arrives before requests in week $t+L$. Weekly review gives a protection horizon $H=L+1$. Each row receives a nonnegative integer target in units. Inputs are nonnegative integer counts with at least 20 weeks. The study evaluates leads 0, 1 and 2. Noninteger targets use rounding to nearest with halves up. The simulator has a separate rounding rule for its initial receipts.

The UK catalogue is fixed from the first 52 calendar weeks. The primary operating clock skips the two complete gaps at W3 and W55. There are 51 initial operating weeks followed by 25 development weeks from calendar W52 through W77. The separate UCI weekly-product panel supplies 28 initial weeks and 12 development weeks W28 through W39. Its later records already featured in an earlier one-period study. The screen selects columns from these two prefixes only. Earlier source quality checks covered the full archives.

This was an **exploratory screen**. Both development panels were inspected, including the large product-volume swings around the UK holiday period. The UK development cost ranks the target rules here. The inventory design specifies how the main study selects a policy across all controllers. The smaller panel provided an early warning about transfer. None of the suffix scores selected a target, discount, smoothing rate or seasonal weight. These are conditional calculations on recorded requests. The separate censored replay changes the input history to served units.

## Why a good quantile may produce a costly stock path

Let $r$ be the penalty for a missed unit when a unit held for one week costs one. For a standalone quantity $q$ and protection demand $D$, use

$$
\ell(q,D)=r(D-q)_+ + (q-D)_+.
$$

Adding one unit changes expected loss by $(r+1)P(D\le q)-r$. The smallest optimal integer is the lower quantile at $\tau=r/(1+r)$. In a multiweek lost-sales system, leftovers can attract several weekly holding charges. Unserved requests disappear, future orders compete for capacity and the starting state matters. The quantile is a reference decision for the standalone loss. Its optimality does not extend automatically to the full replay.

The development screen uses $L=1$, $r=4$ and a shared weekly cap equal to the prior four weeks' average volume rounded down. It also records the uncapped case. The first committed delivery uses each product's preceding eight-week mean rounded to nearest with halves to even. There are 24 UK and 11 UCI order opportunities, followed by a last week with no new order. At each opportunity, proportionally scale requested units if necessary. Allocate remaining units in descending order of fractional remainder and resolve ties by sorted product code. Hold leftover stock through the last scored week.

The `protection_loss` column sums $\ell$ over overlapping two-week outcomes at order origins. It gives a forecast diagnostic with repeated observations across adjacent windows. The `cost` column charges four per lost unit and one per unit of closing stock in **each week**. The two objectives differ even with identical forecasts.

## Twelve target rules

Write $m_k$ for a product's mean over its last $k$ weeks, using available history if shorter. The factors 0.75, 0.65 and 0.35 below were chosen during development. For sensitivity runs, the mean, smoothing and seasonal rules retain their fixed multipliers. The empirical, distributional and pooled rules update their quantile with $r$. The historical replay also updates its loss.

| Key | Target before final rounding |
| --- | --- |
| `mean4` and `mean24` | $H m_4$ or $H m_{24}$. |
| `emp12` and `emp26` | Lower empirical quantile of the last 12 or 26 completed overlapping $H$-week sums. Use all available sums if fewer exist. For $n$ observations take order statistic $\lceil n\tau\rceil$ in ascending order. |
| `poisson` | Quantile of a Poisson variable with mean $H m_{12}$. |
| `nb12` | Let $m=m_{12}$ and $v$ be sample variance with divisor 11. If $m>0$ and $v>m(1+10^{-7})$, take the negative-binomial quantile with shape $Hm^2/(v-m)$ and success probability $m/v$. Otherwise use `poisson`. This approximation assumes independent weekly counts with stable first two moments. |
| `tsb` and `tsb75` | Forecast size times probability of a nonzero week, then multiply by $H$ or $0.75H$. |
| `season_tsb` and `season_trim` | Apply the network volume calculation below to smoothed or winsorised product levels. |
| `pooled` | Calibrate relative protection demand on earlier completed windows across comparable products. |
| `lost_sales` | Compare nine candidate positions on each product's recent lost-sales history. |

### Intermittent purchases

For the smoothing rule, initialise $p$ as the first four weeks' fraction with positive purchases and $z$ as the mean of their positive sizes, or zero if none occurred. At each later week set $p$ to $0.85p+0.15\,1_{\{y>0\}}$. On positive weeks update size to $0.80z+0.20y$, using the first positive size directly if $z=0$. Leave $z$ unchanged on zero weeks. The resulting weekly level is $u=pz$. This lets the estimated occurrence rate decay during inactivity.

### Seasonal levels

Let $M$ be the median of the last six weekly network totals. If one full cycle is available, let $A$ be the mean network volume over the aligned $H$ weeks one cycle earlier. Use $V=0.65A+0.35M$, falling back to $V=M$ without a complete cycle. The rule uses a cycle of 51 operating weeks, or 52 if the first available year includes an entire zero-volume week. This is a convention for these two clocks. In the short panel the primary one-week lead leaves too little history to use an annual term. At lead zero the last order could activate the 51-week rule. There is no calendar validation of seasonality in that panel.

For each product form the blend $b=0.65m_{12}+0.35m_4$. Replace just the largest of the past 12 values by the second largest and call the resulting mean $w$. Set $a=0.75w+0.25b$. The targets are

$$
S_i^{\mathrm{season\_tsb}}=0.75H u_i V/\max(1,\sum_j u_j),
\qquad
S_i^{\mathrm{season\_trim}}=0.75H a_i V/\max(1,\sum_j b_j).
$$

The second denominator uses the original blend, so capping a large isolated purchase can reduce total planned units. The common 0.75 multiplier is an empirical stock discount. It has no theoretical guarantee. Comparing `tsb`, `tsb75` and `season_tsb` separates this discount from the network-level adjustment. A single prior cycle provides limited evidence about repeated seasonal effects.

### Pooled calibration

At each historical decision origin, use only earlier observations to compute $b$, the number of positive weeks in the last 12, $m_{12}$ and the population standard deviation divided by $m_{12}+0.5$. Bin the three features after $b$ at the following lower boundaries for the next bin.

| Feature | Boundaries |
| --- | --- |
| Positive weeks | 1, 3, 6, 10, 12 |
| Weekly mean | 1, 4, 15, 60, 200 |
| Relative variation | 0.5, 1, 2 |

For the last 12 origins with a 12-week history and a fully observed protection window, collect $D/(Hb+0.5)$ within these bins. Take the lower empirical quantile at $\tau$ and multiply by the current $Hb+0.5$. Fewer than 35 matching product-window observations trigger `emp12`. Windows overlap and the effective number of independent observations can be much smaller. No coverage guarantee is assumed.

### Local inventory replay

For each product, the candidate positions are zero, `emp12`, `emp26` and six multiples of the unrounded pooled estimate, using 0.5, 0.7, 0.85, 1, 1.2 and 1.5. Round each position separately. For each fixed position $S$, start full and simulate up to 26 known weeks without a capacity cap. A unit sold creates a replacement at the next review. Hence pre-demand availability is $S$ less units served in the preceding $L$ weeks. Skip the first $L$ weeks of cost. Discount older weekly costs by a factor of 0.93 per week. Take the lowest-cost position, preferring smaller positions on ties. These are in-sample fits of constant positions. The actual rolling development score uses later requests.

## All development variants

The [screening script](../scripts/forecast_screen.py) reproduces [496 records](../results/forecast_screen.csv). The key is `panel`, `capacity`, `stage` and `variant` together. In particular, `tsb_cv` has different definitions in two stages. The 118 parameter entries below include similar or numerically coincident forecasts. Six more entries in `reference` retain the formal rules without a screen alias. Thus each panel and capacity has 124 entries. The six explicit aliases are `short_1`, `long_1`, `tsb_1`, `tsb_0.75`, `seas_tsb_0.75` and `seas_robust_0.75`. The `official_key` column identifies the 12 formal policies in each block. An empty key marks an exploratory comparison.

**Level screen, 92 entries.** Each of the following 16 weekly levels is multiplied by $H$ and a scale in 0.5, 0.75, 1, 1.25 and 1.5. Define $N(z)=Vz/\max(1,\sum_i z_i)$ for a vector of product levels.

| Variant stem | Weekly level |
| --- | --- |
| `short`, `base`, `long`, `tsb` | $m_4$, $m_{12}$, $m_{24}$, $u$ |
| `prior` | Each product's aligned prior-cycle two-week mean, with $m_{12}$ as fallback |
| `smooth`, `shift` | $b$ and $N(b)$ |
| `share` | $V$ times the average product share of each of the last 12 weekly totals, with denominators floored at one |
| `trim`, `wins`, `robust`, `median` | Average of the lowest 11 recent values, $w$, $a$, and median of the last 12 |
| `seas_tsb`, `seas_wins` | $N(u)$ and $N(w)$ |
| `seas_robust` | $Va/\max(1,\sum_i b_i)$ |
| `seas_blend` | 40% `prior` and 60% `share` |

The other 12 entries use `smooth`, `tsb`, `share`, `wins`, `seas_tsb` and `seas_wins`. Multiply each by $H$ and one of two factors. The `decay` factor is the smaller of one and 1.5 times the positive fraction over the last 12 weeks. The `cv` factor is 1.5 minus 0.55 times the relative variation used in pooled calibration, clipped to [0.05, 1.3].

**Group replay, 24 entries.** Use a trailing history of up to 24 decision periods, requiring 12 earlier weeks for each forecast. The four weekly levels are $N(w)$, $N(b)$, `seas_robust` and $N(u)$ with $u$ reinitialised on the latest 12 weeks. For each, simulate the 14 constant multipliers listed in `REPLAY_SCALES`. Start with a committed receipt equal to the preceding eight-week mean rounded to nearest with halves to even. Use unrestricted orders and skip the first three weekly costs. Group the remaining costs by information at the preceding order. Compare six ways to form groups.

* `active` uses the prior 12-week positive fraction with boundaries 0.01, 0.25, 0.5, 0.75 and 0.99.
* `cv` uses population standard deviation divided by $m_{12}+0.1$ with boundaries 0.25, 0.5, 0.75, 1, 1.5, 2 and 3.
* `level` bins $m_{12}$ at 1, 5, 20 and 100.
* `actx` and `cvx` cross the first two groupings respectively with `level`. The `all` comparison pools every product.

For each current group choose the multiplier that minimises its accumulated cost. Ties, including empty groups, take the smallest multiplier. The final target uses the chosen multiplier times twice the current weekly level. Combining group choices need not preserve the ranking of the constant-multiplier trials. The strongest UK replay entry, `replay/tsb_cv`, cost 4,610,098, above the simpler seasonal alternatives.

**Smoothing sensitivity, two entries.** Halve both smoothing rates to 0.075 and 0.10, or double them to 0.30 and 0.40. Keep the unscaled $Hu$ target.

## What development showed

The UK development period includes a sharp post-holiday decline. These results describe one 25-week replay after exploring many settings.

| Rule | Cost units | Lost units | Held unit-weeks | Unit fill | Slow-group fill |
| --- | --- | --- | --- | --- | --- |
| `tsb` | 5,026,003 | 495,860 | 3,042,563 | 67.62% | 63.28% |
| `tsb75` | 4,595,622 | 644,423 | 2,017,930 | 57.92% | 54.18% |
| `season_tsb` | 4,321,955 | 648,841 | 1,726,591 | 57.63% | 53.61% |
| `season_trim` | 4,302,952 | 680,025 | 1,582,852 | 55.60% | 53.36% |

Relative to `tsb`, `season_trim` saves 1,459,711 held unit-weeks while losing 184,165 additional requested units. At the specified costs the net reduction is 723,051. The number of active products receiving no service rises from 101 to 230. The gap to `season_tsb` is only 0.44%. Another development variant, `seas_wins_0.75`, trails by only 2,647 cost units. Such small gaps provide little evidence of a repeatable ranking.

The standalone forecast-loss leader, `levels/shift_1.25`, incurred 5,248,740 inventory cost units. On the smaller panel, `mean24` cost 46,255 and `season_trim` cost 90,782. The latter had no aligned annual cycle in that development window. The result warns against transferring a stock discount across panels merely because the cost ratio is unchanged.

The full CSV also reports total ending inventory in units, the number of products with positive requests but zero units served, and group fill fractions using the initial activity bands in the inventory design. Fill is the fraction of requested units served within each group. All losses are hypothetical. Inventory, supplier constraints, recorded stockouts and actual business costs are unknown.

## Verification

From the project root, `python scripts/forecast_screen.py` recalculates the development CSV and checks it against the bundled file. To write another file, use `python scripts/forecast_screen.py --out scratch/new_screen.csv` with a new path. The script verifies the six aliases at each origin. `python -m unittest discover -s tests -p test_targets.py` checks quantile conventions, alignment of historical features, seasonal fallback, order invariance and a scalar delivery simulation independent of the vectorised replay.
