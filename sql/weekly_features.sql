-- Product history before each forecast. Each SKU has exactly one row per week.
-- Current-week quantity is deliberately omitted from the output.
SELECT item, week,
       lag(units) OVER (PARTITION BY item ORDER BY week) AS prev,
       avg(units) OVER w4 AS mean4,
       avg(units) OVER w12 AS mean12,
       avg(units * units) OVER w12 AS second12,
       sum(units = 0) OVER w12 AS zeros12,
       avg(units) OVER history AS past_mean,
       count(*) OVER history AS history_length
FROM weekly
WINDOW w4 AS (PARTITION BY item ORDER BY week ROWS BETWEEN 4 PRECEDING AND 1 PRECEDING),
       w12 AS (PARTITION BY item ORDER BY week ROWS BETWEEN 12 PRECEDING AND 1 PRECEDING),
       history AS (PARTITION BY item ORDER BY week ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING)
ORDER BY week, item;