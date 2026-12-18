# A follow-up on customers outside the UK

This check was designed **after** inspecting both main panels. The UK-selected seasonal method spent less in the UK than the empirical 12-window comparator, but served fewer requests. The higher-service selection, pooled, traded cost against service differently and its UK slow-group fill was just below 70%. The compromise policy, adaptive, transferred better than the UK seasonal rule to the 811-product panel.

## What is new?

Use only non-UK locations in the same original transaction source. Pool them into a single regional series per product. Require a valid location under the source rules. Treat each product as independently stocked for this region. Build its cohort and frequency tiers from the first 52 calendar weeks in that region alone. Use the same 104-week calendar and remove the two globally empty weeks. Score the final 26 weeks of this regional sample. Earlier observations are available to form targets, starting inventory and capacity. **Do not run selection again.** The merchant and dates overlap with the UK, so a common wholesale event, calendar or assortment can affect both markets.

## Comparisons recorded before inspecting these scores

1. Primary question. Relative to emp12, does the higher-service selection (pooled) match or exceed both aggregate and slow-group unit fill while costing no more? Count the test as passed only if all three inequalities hold. Show each actual value even if the combined answer is no.
2. Does the compromise (adaptive) incur a smaller cost than season_trim? Does it beat the 24-week mean and the unscaled TSB rule? Show all methods to avoid hiding easy comparators.
3. Does a 70% projected minimum for the slow group translate into at least 70% recorded unit fill in the weeks its orders could influence? Compare the ratio of the totals, excluding the initial committed receipt week.

Use the fixed main setting only. Record all candidates but keep the UK development choices intact. This check uses a different mix of customer locations and a more intermittent ordering process may undermine the six-month history. A gap in observation is not evidence that a product was available.
