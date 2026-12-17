-- A lag is measured in calendar weeks, not rows. An absent record is unknown.
WITH spaced AS (
    SELECT week, store, item, units, promo, price, base,
           week - lag(week) OVER (PARTITION BY store, item ORDER BY week) AS gap
    FROM sales
)
SELECT count(*) AS rows, count(DISTINCT week) AS weeks,
       count(DISTINCT store) AS stores, count(DISTINCT item) AS items,
       (SELECT count(*) FROM (SELECT 1 FROM sales GROUP BY store, item)) AS pairs,
       sum(units = 0) AS zeros, sum(week > 1) AS prior_eligible,
       coalesce(sum(gap = 1),0) AS exact_week_lag, sum(price > base) AS above_base,
       sum(promo = 1 AND base = price) AS promo_no_cut,
       sum(promo) AS promo_rows
FROM spaced;