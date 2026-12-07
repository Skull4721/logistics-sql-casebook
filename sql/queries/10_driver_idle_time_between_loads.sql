-- Section: Drivers
-- Question: How long do drivers sit between finishing one load and starting
--   the next (median and P90), and how often is the gap a 34-hour reset or
--   home time?
-- Why it matters: Short gaps mean good load planning. Long, frequent gaps on a
--   board mean trucks waiting on freight. Dispatch managers use this to judge
--   planners and to place drop trailers.
-- Technique: LEAD() over each driver's loads ordered by start time to pair a
--   load with the next one, then ordered-set percentiles per driver.
-- Skills: LEAD, PERCENTILE_CONT, FILTER, GREATEST
-- Assumptions: Load start/finish come from stop times with the appointment as a
--   fallback (as in query 08). A negative gap caused by bad stop times is
--   clipped to zero. Each driver's last load has no next load and is skipped.
WITH load_spans AS (
    SELECT
        l.load_id,
        l.driver_id,
        MIN(COALESCE(s.arrived_at, s.appointment_at)) AS started_at,
        MAX(COALESCE(s.departed_at, s.appointment_at)) AS finished_at
    FROM loads AS l
    INNER JOIN stops AS s ON l.load_id = s.load_id
    WHERE l.status = 'delivered'
    GROUP BY l.load_id, l.driver_id
),

gaps AS (
    SELECT
        driver_id,
        finished_at,
        LEAD(started_at) OVER (PARTITION BY driver_id ORDER BY started_at, load_id) AS next_started_at
    FROM load_spans
),

idle AS (
    SELECT
        driver_id,
        GREATEST(0, EXTRACT(EPOCH FROM (next_started_at - finished_at)) / 3600.0) AS idle_hours
    FROM gaps
    WHERE next_started_at IS NOT NULL
)

SELECT
    i.driver_id,
    d.first_name || ' ' || d.last_name AS driver_name,
    COUNT(*) AS gaps,
    ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY i.idle_hours)::numeric, 1) AS median_idle_hours,
    ROUND(PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY i.idle_hours)::numeric, 1) AS p90_idle_hours,
    COUNT(*) FILTER (WHERE i.idle_hours >= 34) AS gaps_34h_or_more
FROM idle AS i
INNER JOIN drivers AS d ON i.driver_id = d.driver_id
GROUP BY i.driver_id, d.first_name, d.last_name
ORDER BY median_idle_hours DESC, i.driver_id ASC;
