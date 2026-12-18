# What is the best possible cost with the entire request path known?

This is a diagnostic lower bound. It uses every future request and every capacity in the scoring window. A planner could not place these orders in real time. The calculation has no service floor. A gap above it can reflect limited information, a service commitment or a policy's choices. It does not estimate achievable savings.

## Same physical constraints

The input consists of nonnegative integer arrays. Each row of demand is an item, each column a week. An order placed in week t arrives before requests in week t+L. It consumes the shared limit for its **order week**. All units use the same space. Orders arriving after the window are forbidden.

For lead L, the opening matrix has L columns. Its first column contains all stock available in week zero. Later columns are committed arrivals in their own weeks. At L = 0 this matrix is empty and the first order is available immediately. Unfilled requests disappear. Each unit left at week end, including the final week, costs one point. Each lost unit costs p points. The study uses L in {0, 1, 2} and p in {2, 4, 8}.

## A lower bound that can be checked without a solver

First run each item with its committed opening receipts alone. Let F be total ending stock summed over these weeks and items. Let R_t be the resulting lost units in week t, summed across items. This step keeps each item's initial stock attached to that item. Another item's unsold inventory cannot meet its requests.

Let A_t be zero before week L and the cap from week t−L thereafter. In any feasible plan let X_t be its additional ending inventory above the opening-only path, aggregated over items. This difference is nonnegative because extra receipts never reduce stock in the lost-sales recursion. Let U_t be the actual lost units, and Q_t the controllable units received that week.

Subtract the two stock balances, starting with X before week zero equal to zero.

    R_t − A_t = X_(t−1) − X_t + U_t + Q_t − A_t
              ≤ X_(t−1) − X_t + U_t

Choose any weekly prices π_t with 0 ≤ π_t ≤ p and π_(t+1) − π_t ≤ 1. Set the price after the last week to zero. Multiply the inequality by π_t, sum over weeks and collect each X_t term. Its coefficient is at most one. Each lost unit has a coefficient of at most p. Consequently every feasible cost satisfies

    cost ≥ F + sum_t π_t (R_t − A_t).

The [implementation](../stocklab/oracle.py) searches integer prices from 0 through p. For each current price k, its best preceding price must be at least k−1. A backward running maximum over the preceding scores gives a dynamic programme with p+1 states per week. Each feasible price path is already a lower bound. The proof does not require assuming that integer prices are optimal.

## A matching order plan

Process the residual requests in time order. Use the latest unused arrival slots first. An order arriving p or more weeks early cannot save more than its carrying cost, so leave those slots unused. Allocate ties by input row. The returned orders are replayed with the original item-level stocks, arrival lags, limits and requests.

The function returns only if the replayed integer cost **equals the price bound exactly**. The matching feasible plan proves attainability with perfect knowledge. There can be multiple optimal plans, with different item allocations. The witness is unsuitable for comparing service by group.

For example, suppose a fast item needs one unit in week 1 and a slow item needs one in week 2. Opening stock is zero, lead is one, p = 4 and only the week 0 order can contain a single unit. Supplying the fast item costs four points in lost sales. Supplying the slow item costs five, including one week of holding. A promise to serve the slow item can therefore raise cost even under perfect foresight.

## Independent checks

Run the following in the repository root.

```sh
python -m unittest discover -s tests -p test_oracle.py
```

[The tests](../tests/test_oracle.py) enumerate integer schedules on tiny panels and solve 36 separate linear programmes with SciPy HiGHS. Those programmes keep inventory, lost sales and orders for every item and week. Their constraints enforce stock balance, lost units bounded by requests, shared order limits and no late orders. They relax integer and forced-service requirements. Agreement with a physically replayed integer plan independently verifies the optimum in those cases.

The tests also recover losses from cumulative inventory deficits, check both forms of the certificate and exercise empty opening matrices, late receipts, break-even holding time, invalid counts and the final inventory charge.
