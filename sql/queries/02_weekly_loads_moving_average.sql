-- Section: Operations
-- Question: What is the 4-week moving average of weekly loads, and which weeks
--   fell more than 15% below the trend of the four weeks before them?
-- Why it matters: Weekly volume is noisy. A moving average shows the trend,
--   and a drop against the trailing average is an early warning for sales and
--   for planning driver home time.
-- Technique: Weekly aggregation, AVG() OVER with a ROWS frame for the moving
--   averages (one including and one excluding the current week), LAG for
--   week-over-week change.
-- Skills: window frame (ROWS BETWEEN), moving average, LAG, CASE
-- Assumptions: Weeks start on Monday (DATE_TRUNC('week')). The first four weeks
--   have no full trailing window, so their flag is NULL. Partial weeks at the
--   edges of the data are kept but are easy to spot.
WITH weekly AS (
    SELECT
        DATE_TRUNC('week', s.appointment_at)::date AS week_start,
        COUNT(*) AS loads
    FROM loads AS l
    INNER JOIN stops AS s
        ON l.load_id = s.load_id AND s.stop_sequence = 1
    WHERE l.status = 'delivered'
    GROUP BY week_start
),

trended AS (
    SELECT
        week_start,
        loads,
        loads - LAG(loads) OVER (ORDER BY week_start) AS change_vs_prior_week,
        AVG(loads) OVER (
            ORDER BY week_start ROWS BETWEEN 3 PRECEDING AND CURRENT ROW
        ) AS moving_avg_4wk,
        AVG(loads) OVER (
            ORDER BY week_start ROWS BETWEEN 4 PRECEDING AND 1 PRECEDING
        ) AS trailing_avg_4wk,
        ROW_NUMBER() OVER (ORDER BY week_start) AS week_number
    FROM weekly
)

SELECT
    week_start,
    loads,
    change_vs_prior_week,
    ROUND(moving_avg_4wk, 1) AS moving_avg_4wk,
    ROUND(trailing_avg_4wk, 1) AS trailing_avg_4wk,
    CASE
        WHEN week_number <= 4 THEN NULL
        ELSE loads < 0.85 * trailing_avg_4wk
    END AS below_trend
FROM trended
ORDER BY week_start;
