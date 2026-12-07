-- Section: Drivers
-- Question: For drivers hired in each quarter of the data window, how many left
--   within 90 and 180 days, and what was fleet headcount at each quarter end?
-- Why it matters: Driver turnover is the most expensive problem in truckload;
--   most of it happens in the first months. Quarterly hire cohorts show
--   whether onboarding changes are working.
-- Technique: GENERATE_SERIES builds a quarter calendar spine so quarters with
--   no hires still appear, LEFT JOIN for hires, a correlated scalar subquery
--   for point-in-time headcount, FILTER for the attrition windows.
-- Skills: calendar spine with GENERATE_SERIES, LEFT JOIN, scalar subquery, FILTER
-- Assumptions: The 180-day figure is NULL for quarters whose hires cannot all
--   have reached 180 days by 2025-12-31 (the data snapshot), so recent cohorts
--   are not flattered. Headcount = hired on or before and not terminated on or
--   before the quarter end.
WITH quarters AS (
    SELECT
        gs.q::date AS quarter_start,
        (gs.q + interval '3 months - 1 day')::date AS quarter_end
    FROM GENERATE_SERIES(
        date '2024-01-01', date '2025-10-01', interval '3 months'
    ) AS gs (q)
)

SELECT
    q.quarter_start,
    COUNT(d.driver_id) AS hires,
    COUNT(d.driver_id) FILTER (
        WHERE d.termination_date < d.hire_date + 90
    ) AS left_within_90d,
    CASE
        WHEN q.quarter_end + 180 <= date '2025-12-31'
            THEN COUNT(d.driver_id) FILTER (WHERE d.termination_date < d.hire_date + 180)
    END AS left_within_180d,
    ROUND(
        100.0 * COUNT(d.driver_id) FILTER (WHERE d.termination_date < d.hire_date + 90)
        / NULLIF(COUNT(d.driver_id), 0),
        1
    ) AS pct_left_within_90d,
    (
        SELECT COUNT(*)
        FROM drivers AS h
        WHERE
            h.hire_date <= q.quarter_end
            AND (h.termination_date IS NULL OR h.termination_date > q.quarter_end)
    ) AS headcount_at_quarter_end
FROM quarters AS q
LEFT JOIN drivers AS d
    ON d.hire_date BETWEEN q.quarter_start AND q.quarter_end
GROUP BY q.quarter_start, q.quarter_end
ORDER BY q.quarter_start;
