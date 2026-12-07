-- Section: Drivers
-- Question: In 2025, on what share of the days each driver was employed did
--   they actually work a load?
-- Why it matters: An idle seated truck still costs its payment, insurance and
--   the recruiting spend behind the driver. Low utilization points at freight
--   shortages, dispatch gaps or drivers taking extra home time.
-- Technique: Expand each load into the calendar days it touched with
--   GENERATE_SERIES in a LATERAL join, DISTINCT to count each day once, then a
--   LEFT JOIN against each driver's employed window clipped to the year.
-- Skills: GENERATE_SERIES, LATERAL, date arithmetic, LEFT JOIN, COALESCE
-- Assumptions: A working day is any calendar day between the first pickup
--   arrival and the last delivery departure of a load. Missing actual times
--   fall back to the appointment. Home time counts as not utilized, so 100% is
--   not the goal; 65-80% is typical for over-the-road fleets. Drivers employed
--   for fewer than 30 days of 2025 are excluded.
WITH params AS (
    SELECT
        date '2025-01-01' AS period_start,
        date '2025-12-31' AS period_end
),

load_spans AS (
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

available AS (
    SELECT
        d.driver_id,
        GREATEST(d.hire_date, p.period_start) AS from_day,
        LEAST(COALESCE(d.termination_date, p.period_end), p.period_end) AS to_day
    FROM drivers AS d
    CROSS JOIN params AS p
    WHERE
        d.hire_date <= p.period_end
        AND (d.termination_date IS NULL OR d.termination_date >= p.period_start)
)

SELECT
    a.driver_id,
    a.from_day,
    a.to_day,
    d.first_name || ' ' || d.last_name AS driver_name,
    a.to_day - a.from_day + 1 AS available_days,
    COUNT(w.work_day) AS working_days,
    ROUND(100.0 * COUNT(w.work_day) / (a.to_day - a.from_day + 1), 1) AS utilization_pct
FROM available AS a
INNER JOIN drivers AS d ON a.driver_id = d.driver_id
LEFT JOIN working_days AS w
    ON
        a.driver_id = w.driver_id
        AND w.work_day BETWEEN a.from_day AND a.to_day
GROUP BY a.driver_id, a.from_day, a.to_day, d.first_name, d.last_name
HAVING a.to_day - a.from_day + 1 >= 30
ORDER BY utilization_pct DESC, a.driver_id ASC;
