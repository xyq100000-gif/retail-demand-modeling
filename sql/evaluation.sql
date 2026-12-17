-- Run only after generating predictions. Forecast features never read these tables.
-- Positive bias means forecasts exceed actuals, denominator is total volume.
WITH slices AS (
  SELECT *, 'all' AS segment FROM scores
  UNION ALL
  SELECT *, CASE WHEN promo = 1 THEN 'promo' ELSE 'regular' END AS segment FROM scores
), rollup AS (
  SELECT origin, horizon, track, model, segment, count(*) AS n,
         sum(units) AS actual, sum(fitted) AS predicted,
         sum(abs(fitted-units)) AS sae, sum((fitted-units)*(fitted-units)) AS sse
  FROM slices GROUP BY origin,horizon,track,model,segment
)
SELECT *, sqrt(1.0*sse/n) AS rmse, 1.0*sae/n AS mae,
       sae/nullif(1.0*actual,0) AS wape, (predicted-actual)/nullif(1.0*actual,0) AS bias,
       1.0*sse/nullif(max(CASE WHEN segment='all' THEN sse END)
         OVER (PARTITION BY origin,horizon,track,model),0) AS sse_share
FROM rollup ORDER BY origin,track,model,segment;