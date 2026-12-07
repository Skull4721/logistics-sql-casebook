-- Section: Operations
-- Question: How long does the first delivery leg take, by distance band, at the
--   median and at the 90th percentile?
-- Why it matters: Sales quotes transit times and customer service sets
--   appointments from them. Averages hide the long tail; P90 is what a promise
--   to a customer should be based on.
-- Technique: PERCENTILE_CONT (interpolated) and PERCENTILE_DISC (an actual
--   observed value) as ordered-set aggregates, CASE banding.
-- Skills: PERCENTILE_CONT, PERCENTILE_DISC, CASE, EXTRACT(EPOCH)
-- Assumptions: Transit = pickup departure to first delivery arrival. Legs with
--   a missing or impossible (negative) time are excluded. Distance is the road
--   distance of the first leg, approximated by the load's loaded miles for
--   single-drop loads only.
WITH first_leg AS (
    SELECT
        l.load_id,
        l.loaded_miles,
        EXTRACT(EPOCH FROM (d.arrived_at - p.departed_at)) / 3600.0 AS transit_hours
    FROM loads AS l
    INNER JOIN stops AS p
        ON l.load_id = p.load_id AND p.stop_sequence = 1
    INNER JOIN stops AS d
        ON l.load_id = d.load_id AND d.stop_sequence = 2
    WHERE
        l.status = 'delivered'
        AND NOT EXISTS (
            SELECT 1 FROM stops AS s3
            WHERE s3.load_id = l.load_id AND s3.stop_sequence = 3
        )
        AND d.arrived_at > p.departed_at
),

banded AS (
    SELECT
        transit_hours,
        loaded_miles,
        CASE
            WHEN loaded_miles < 250 THEN '1: under 250 mi'
            WHEN loaded_miles < 500 THEN '2: 250-499 mi'
            WHEN loaded_miles < 1000 THEN '3: 500-999 mi'
            ELSE '4: 1000+ mi'
        END AS distance_band
    FROM first_leg
)

SELECT
    distance_band,
    COUNT(*) AS loads,
    ROUND(AVG(loaded_miles), 0) AS avg_miles,
    ROUND(AVG(transit_hours)::numeric, 1) AS avg_hours,
    ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY transit_hours)::numeric, 1) AS p50_hours,
    ROUND(PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY transit_hours)::numeric, 1) AS p90_hours,
    ROUND(PERCENTILE_DISC(0.9) WITHIN GROUP (ORDER BY transit_hours)::numeric, 1) AS p90_observed_hours
FROM banded
GROUP BY distance_band
ORDER BY distance_band;
