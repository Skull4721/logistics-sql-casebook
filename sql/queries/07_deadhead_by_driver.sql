-- Section: Operations
-- Question: What share of each driver's miles in 2025 were driven empty
--   (deadhead), and how does each driver compare with the fleet?
-- Why it matters: Empty miles cost fuel, wear and driver pay but earn nothing.
--   A one-point drop in fleet deadhead goes straight to margin. Quartiles show
--   which dispatch boards plan loads poorly.
-- Technique: Grouped aggregates, window aggregates over the whole result
--   (SUM() OVER ()) for the fleet baseline, NTILE(4) for quartiles.
-- Skills: window aggregate, NTILE, CTE, HAVING
-- Assumptions: Deadhead % = empty miles / (loaded + empty miles). The year is
--   assigned by pickup appointment. Drivers with fewer than 20 loads in 2025
--   are excluded so a short stint does not top the list.
WITH driver_miles AS (
    SELECT
        l.driver_id,
        COUNT(*) AS loads,
        SUM(l.empty_miles) AS empty_miles,
        SUM(l.loaded_miles + l.empty_miles) AS total_miles
    FROM loads AS l
    INNER JOIN stops AS s
        ON l.load_id = s.load_id AND s.stop_sequence = 1
    WHERE
        l.status = 'delivered'
        AND s.appointment_at >= date '2025-01-01'
        AND s.appointment_at < date '2026-01-01'
    GROUP BY l.driver_id
    HAVING COUNT(*) >= 20
)

SELECT
    d.driver_id,
    dm.loads,
    dm.total_miles,
    dm.empty_miles,
    d.first_name || ' ' || d.last_name AS driver_name,
    ROUND(100 * dm.empty_miles / dm.total_miles, 1) AS deadhead_pct,
    ROUND(100 * SUM(dm.empty_miles) OVER () / SUM(dm.total_miles) OVER (), 1) AS fleet_deadhead_pct,
    NTILE(4) OVER (ORDER BY dm.empty_miles / dm.total_miles) AS deadhead_quartile
FROM driver_miles AS dm
INNER JOIN drivers AS d ON dm.driver_id = d.driver_id
ORDER BY deadhead_pct DESC, d.driver_id ASC;
