-- Section: Fleet
-- Question: What is the mean and median time between unplanned breakdowns,
--   by truck make?
-- Why it matters: Mean time between failures (MTBF) is the standard
--   reliability measure. Comparing makes informs the next purchase and how
--   often to schedule inspections.
-- Technique: LAG() over each truck's unplanned events gives the days since the
--   previous failure; AVG and PERCENTILE_CONT summarise per make.
-- Skills: LAG, PERCENTILE_CONT, PARTITION BY, FILTER
-- Assumptions: Only unplanned events count as failures. A truck's first
--   failure has no previous one and is not an interval. Same-day events are
--   kept (a zero-day interval is a repeat failure). Makes need at least 5
--   intervals.
WITH failures AS (
    SELECT
        m.truck_id,
        t.make,
        m.event_date,
        m.event_date - LAG(m.event_date) OVER (
            PARTITION BY m.truck_id ORDER BY m.event_date, m.maintenance_event_id
        ) AS days_since_previous
    FROM maintenance_events AS m
    INNER JOIN trucks AS t ON m.truck_id = t.truck_id
    WHERE m.is_unplanned
)

SELECT
    make,
    COUNT(DISTINCT truck_id) AS trucks_with_failures,
    COUNT(*) AS failures,
    COUNT(days_since_previous) AS intervals,
    ROUND(AVG(days_since_previous), 1) AS mtbf_days,
    ROUND(
        PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY days_since_previous)::numeric, 1
    ) AS median_days_between,
    COUNT(*) FILTER (WHERE days_since_previous <= 14) AS repeat_within_14_days
FROM failures
GROUP BY make
HAVING COUNT(days_since_previous) >= 5
ORDER BY mtbf_days, make;
