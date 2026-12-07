-- Section: Drivers
-- Question: What is each driver's longest run of consecutive working days, and
--   who has gone more than 14 days without a day off?
-- Why it matters: Long stretches on the road drive fatigue, safety events and
--   turnover. Fleet managers use streaks to schedule home time before a
--   driver quits over it.
-- Technique: Gaps-and-islands. Subtracting ROW_NUMBER() from the date gives the
--   same value for every day in an unbroken run; grouping by that value
--   collapses each run into one row. A second ROW_NUMBER keeps the longest.
-- Skills: gaps-and-islands, ROW_NUMBER, GENERATE_SERIES, LATERAL, window aggregate
-- Assumptions: Working days are defined exactly as in query 08 (any day a load
--   was in progress). Ties keep the earliest streak. All time is used, not one
--   year, so a streak crossing New Year is counted once.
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

working_days AS (
    SELECT DISTINCT
        ls.driver_id,
        gs.day::date AS work_day
    FROM load_spans AS ls
    CROSS JOIN LATERAL GENERATE_SERIES(
        DATE_TRUNC('day', ls.started_at),
        DATE_TRUNC('day', ls.finished_at),
        interval '1 day'
    ) AS gs (day)
),

islands AS (
    SELECT
        driver_id,
        work_day,
        work_day - (ROW_NUMBER() OVER (PARTITION BY driver_id ORDER BY work_day))::integer
            AS island_key
    FROM working_days
),

streaks AS (
    SELECT
        driver_id,
        MIN(work_day) AS streak_start,
        MAX(work_day) AS streak_end,
        COUNT(*) AS streak_days
    FROM islands
    GROUP BY driver_id, island_key
),

ranked AS (
    SELECT
        driver_id,
        streak_start,
        streak_end,
        streak_days,
        COUNT(*) OVER (PARTITION BY driver_id) AS streaks_total,
        COUNT(*) FILTER (WHERE streak_days > 14) OVER (PARTITION BY driver_id) AS streaks_over_14_days,
        ROW_NUMBER() OVER (PARTITION BY driver_id ORDER BY streak_days DESC, streak_start ASC) AS rn
    FROM streaks
)

SELECT
    r.driver_id,
    r.streak_start,
    r.streak_end,
    r.streak_days AS longest_streak_days,
    r.streaks_total,
    r.streaks_over_14_days,
    d.first_name || ' ' || d.last_name AS driver_name
FROM ranked AS r
INNER JOIN drivers AS d ON r.driver_id = d.driver_id
WHERE r.rn = 1
ORDER BY longest_streak_days DESC, r.driver_id ASC;
