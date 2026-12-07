-- Section: Fleet
-- Question: How do maintenance cost per mile, unplanned repair share and
--   downtime change as trucks age?
-- Why it matters: The trade cycle (when to replace a tractor) is one of the
--   biggest capital decisions a carrier makes. Rising cost per mile and more
--   unplanned breakdowns with age are the evidence for it.
-- Technique: Truck-year grain built from two independent aggregates (miles
--   from loads, cost from maintenance) joined with a FULL OUTER JOIN, then
--   grouped into age bands with CASE.
-- Skills: FULL OUTER JOIN, CASE banding, FILTER, COALESCE, CTE
-- Assumptions: Age = calendar year - model year. Miles come from delivered
--   loads by pickup year. Truck-years with under 10,000 miles are excluded
--   (partial years would overstate cost per mile).
WITH truck_year_miles AS (
    SELECT
        l.truck_id,
        EXTRACT(YEAR FROM s.appointment_at)::integer AS yr,
        SUM(l.loaded_miles + l.empty_miles) AS miles
    FROM loads AS l
    INNER JOIN stops AS s
        ON l.load_id = s.load_id AND s.stop_sequence = 1
    WHERE l.status = 'delivered'
    GROUP BY l.truck_id, yr
),

truck_year_maintenance AS (
    SELECT
        truck_id,
        EXTRACT(YEAR FROM event_date)::integer AS yr,
        SUM(cost) AS cost,
        SUM(cost) FILTER (WHERE is_unplanned) AS unplanned_cost,
        COUNT(*) FILTER (WHERE is_unplanned) AS unplanned_events,
        SUM(downtime_hours) AS downtime_hours
    FROM maintenance_events
    GROUP BY truck_id, yr
),

truck_years AS (
    SELECT
        m.miles,
        COALESCE(mx.cost, 0) AS cost,
        COALESCE(mx.unplanned_cost, 0) AS unplanned_cost,
        COALESCE(mx.unplanned_events, 0) AS unplanned_events,
        COALESCE(mx.downtime_hours, 0) AS downtime_hours,
        COALESCE(m.yr, mx.yr) - t.model_year AS age_years
    FROM truck_year_miles AS m
    FULL OUTER JOIN truck_year_maintenance AS mx
        ON m.truck_id = mx.truck_id AND m.yr = mx.yr
    INNER JOIN trucks AS t ON COALESCE(m.truck_id, mx.truck_id) = t.truck_id
    WHERE m.miles >= 10000
)

SELECT
    CASE
        WHEN age_years <= 1 THEN '0-1 years'
        WHEN age_years <= 3 THEN '2-3 years'
        WHEN age_years <= 5 THEN '4-5 years'
        ELSE '6+ years'
    END AS age_band,
    COUNT(*) AS truck_years,
    ROUND(SUM(miles), 0) AS miles,
    ROUND(1000 * SUM(cost) / SUM(miles), 2) AS cost_per_1000_miles,
    ROUND(100 * SUM(unplanned_cost) / NULLIF(SUM(cost), 0), 1) AS unplanned_cost_pct,
    ROUND(SUM(unplanned_events)::numeric / COUNT(*), 2) AS breakdowns_per_truck_year,
    ROUND(SUM(downtime_hours) / COUNT(*), 1) AS downtime_hours_per_truck_year
FROM truck_years
GROUP BY age_band
ORDER BY age_band;
