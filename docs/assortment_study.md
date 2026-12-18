# Can a change of range matter more than a better model?

This is an exploratory extension **after** the main and geographical checks. An audit of the full merchant records found that the fixed UK list covers 74.00% of evaluation units and the other locations cover 68.47%. A large portion of the omitted units belonged to products already visible in development. This led to the following design, fixed before computing its policy comparison.

## Equal information, equal resources

Use both regions separately. Count all positive units under the cleaning rules in the denominator. At the start of evaluation initialise only the original first-year range with the main study's receipts. Additional lines start with zero stock, even if their history includes recent sales. No initial inventory advantage. All versions use the same cost (4 per missed unit, 1 per ending unit each week), one-week lead and 26 evaluation weeks. The final order is zero.

Compare three information rules.

* **Frozen**. Only products recorded in the first 52 calendar weeks are eligible for the entire decision horizon. All other requests count as missed.
* **Refresh once**. Include any product observed in the region by the end of W77. Its pre-entry weeks are coded as zero. This is a simple forecast convention and can dilute a launch spike.
* **Rolling**. Admit an item at the first decision **after** a positive regional observation. An item first recorded in W78 can receive stock from the W79 order at the start of W80 at the earliest. The source sales stream is exogenous. A store observing only its own fulfilled sales might never discover the item.

Eligibility determines both the set of items fitted and the set that can be ordered. Use the same four unmodified forecasting policies with proportional order rationing. Compare the pooled service candidate with emp12, mean4 and the UK cost choice season_trim. No model search. Preserve stable product-code order to resolve ties. A cross-product forecast can change for existing items as the range expands.

**Primary**. Use the original order limits, based on the prior four recorded weeks of the fixed range, for all three rules. Show pooled's change in total unit fill, simulated points, the number of entirely missed active products and how many more or fewer units it serves on the original range. Full cost includes lost units outside the eligible set. Check that the frozen path exactly reproduces the original score after adding the price of all excluded sales.

**Sensitivity**. Set a larger common planning limit using all regional observations in the previous four weeks. Report the same three rules, four methods and two regions. Avoid attributing a gain from the higher cap to range refresh. The comparison concerns the value of admitting observed products to the ordering process. It cannot identify launch dates, true uncensored demand, margins or the causal effects of assortment changes.
