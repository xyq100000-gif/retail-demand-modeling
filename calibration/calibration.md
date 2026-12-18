# Can realised service correct the next order?

This is an exploratory follow-up conceived after the main service comparisons. The rule below was fixed before running this follow-up. It is a diagnostic of whether one particular feedback rule transfers. No result here changes the original selections.

## One rule, three panels

Use the same frozen cohorts, recorded request history, starting receipts and external capacity schedules as the primary study. A unit arrives one operating week after ordering. Unfilled units leave immediately. The score is ending stock accumulated over every week plus four times lost units. Reuse all UK and non-UK scoring weeks and the complete date-free scoring period. The two geographic samples share a merchant and calendar. Compare each panel separately.

The reference is **floor70**. The two additional comparators are **floor85** and **pooled**. Run each on its own inventory and order history. The feedback policy keeps the same 24 historical paths and integer allocator as floor70. Only its requested common group floor can change. The intended slow-group unit fill is 70%. The selector and all existing models remain fixed.

## A delayed calibration correction

At the start of operating week t, the latest possible completed service observation belongs to arrival t−1 and order t−1−L, where L is the lead. A forecast made at order i is matched to the **total service at arrival i+L**, including available stock. This pairing follows what the model projected. It cannot attribute individual sales causally to that order.

Use arrivals t−4 through t−1 only. Four weeks match the existing capacity lookback. The first L weeks have committed opening receipts but no earlier recorded policy decisions. Continue requesting 70 until four consecutive policy arrivals are complete. Also request 70 when any of the four weeks has zero projected or realised slow-group demand. No earlier development outcomes initialise the correction.

For each completed eligible arrival u, let D_u be recorded slow-group units and S_u the units actually filled. Let P_u be the projected slow-group fill fraction **under the order actually placed**, computed as total filled units across the historical scenarios divided by their total requested units.

    correction = 100 × sum(D_u × P_u − S_u) / sum(D_u)
    requested floor = clip(70 + round(correction), 55, 85)

Use exact fractions and round ties to even. A positive correction means recent service was overpredicted. Increase the common requested floor by the same number of percentage points, bounded by the two neighbouring design levels. This is a bounded adjustment to 70 each time. It does not accumulate prior adjustments.

When capacity makes the request infeasible, retain the allocator's highest feasible whole percentage at or below the request. Use its actual projection in the next correction. This prevents treating an unachievable target as a forecast. Include such weeks and count relaxations. Among orders at the applied floor the original allocator minimises its one-arrival loss proxy.

## What would count as an improvement?

Report full-window cost, slow-group unit fill and attainment of 70% on each panel. Compare the feedback policy with every reference using paired changes in lost units, accumulated ending stock and slow-group units served. A simultaneous improvement requires no higher cost, no lower slow fill and at least one strict gain. Do not trade these criteria for a new score after seeing the results.

Show how often the floor moves, how often the cap forces relaxation and the signed and absolute projected service errors on arrivals with both denominators. These errors are weighted by realised slow demand. The pooled stock target provides no comparable scenario projection. Keep its diagnostic fields blank.

Validate the fixed policies against the archived aggregate and weekly records. Compare a fixed-floor run of the new loop to the original engine. Independently reconstruct decision inputs, physical flows and feedback dates. Test synthetic leads 0, 1 and 2, zero demand, forced relaxation and perturbations from the current decision week onward. End-of-week recorded requests are assumed observable even after a simulated stockout. Actual deployments require that signal or a separately evaluated proxy.
