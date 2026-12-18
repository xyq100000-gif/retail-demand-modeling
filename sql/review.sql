-- The Python verifier loads the CSVs with numeric types, then executes these
-- views in an in-memory SQLite database. Persist a copy via its --db option.
CREATE UNIQUE INDEX policies ON summary(panel,stage,scenario,method);
CREATE UNIQUE INDEX week_entries ON weeks(panel,stage,scenario,method,week);
CREATE UNIQUE INDEX tiers ON groups(panel,stage,scenario,method,"group");
CREATE UNIQUE INDEX limits ON certificates(panel,stage,scenario,week);
CREATE UNIQUE INDEX forecasts ON projection(panel,stage,scenario,method,week,"group");

CREATE VIEW weekly_movements AS
SELECT w.*,
       lag(holding,1,0) OVER win AS opening_stock,
       lag(orders,1,0) OVER win AS previous_order,
       row_number() OVER win AS step,
       count(*) OVER (PARTITION BY panel,stage,scenario,method) AS periods
FROM weeks AS w
WINDOW win AS (PARTITION BY panel,stage,scenario,method ORDER BY week);

CREATE VIEW conservation_errors AS
SELECT * FROM weekly_movements
WHERE opening_stock+received-served<>holding OR served+lost<>units
   OR step>1 AND received<>previous_order OR cost<>holding+4*lost
   OR orders>capacity OR step=periods AND orders<>0
   OR min(orders,received,holding,lost,served)<0;

CREATE VIEW service_review AS
SELECT panel,method,"group",
       count(*) AS arrivals,
       sum(applied<requested) AS relaxations,
       1.0*sum(projected_filled_sum)/nullif(sum(projected_demand_sum),0) AS projected,
       1.0*sum(served)/nullif(sum(units),0) AS realised,
       sum(CASE WHEN units>0 AND 100*served<requested*units THEN 1 ELSE 0 END) AS misses
FROM projection WHERE stage='evaluation'
GROUP BY panel,method,"group";

-- Exact ties remain visible. Strict dominance requires a cheaper
-- or better-served alternative exists without losing on the other two outcomes.
CREATE VIEW frontier AS
SELECT s.panel,s.method,s.cost,s.fill,s.slow_fill,s.zero_service
FROM summary s
WHERE s.stage='evaluation' AND s.scenario='main'
AND NOT EXISTS (
 SELECT 1 FROM summary t
 WHERE (t.panel,t.stage,t.scenario)=(s.panel,s.stage,s.scenario)
 AND t.cost<=s.cost AND t.fill>=s.fill AND t.slow_fill>=s.slow_fill
 AND (t.cost<s.cost OR t.fill>s.fill OR t.slow_fill>s.slow_fill)
);

CREATE VIEW tradeoffs AS
SELECT s.panel,s.method,s.cost,b.cost AS empirical_cost,
       1.0*(b.cost-s.cost)/b.cost AS cost_reduction,
       s.lost-b.lost AS extra_lost,s.holding-b.holding AS extra_unit_weeks,
       s.fill-b.fill AS fill_change,s.slow_fill-b.slow_fill AS slow_change,
       s.zero_service-b.zero_service AS extra_unserved
FROM summary s JOIN summary b USING(panel,stage,scenario)
WHERE s.stage='evaluation' AND s.scenario='main' AND b.method='emp12';

CREATE VIEW bounds AS
SELECT panel,stage,scenario,
       sum(opening_hold+price*(needs-incoming_limit)) AS certified,
       min(perfect_cost) AS perfect_cost,max(perfect_cost) AS max_cost,
       min(ratio) AS ratio,min(lead) AS lead
FROM certificates GROUP BY panel,stage,scenario;

CREATE UNIQUE INDEX ranges ON catalogue(panel,budget,method,rule);
CREATE UNIQUE INDEX market_stages ON coverage(panel,stage);

-- Compare within a budget. The frozen reference includes every omitted request.
CREATE VIEW changes AS
SELECT a.*, a.original_served-b.original_served AS incumbent_change,
       a.served-b.served AS extra_served, a.fill-b.fill AS fill_change,
       a.cost-b.cost AS cost_change, 1.0*(b.cost-a.cost)/b.cost AS cost_reduction
FROM catalogue a JOIN catalogue b USING(panel,method,budget)
WHERE b.rule='frozen';
