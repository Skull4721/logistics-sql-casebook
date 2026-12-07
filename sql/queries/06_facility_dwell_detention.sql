-- Section: Operations
-- Question: Which facilities keep our drivers waiting the longest, and how often
--   does a visit cross the two-hour free time that triggers detention?
-- Why it matters: Dwell time burns driver hours of service and truck capacity.
--   Facilities with a high P90 dwell are where detention should be billed and
--   where account managers should push for appointment discipline.
-- Technique: Per-stop dwell from timestamps, PERCENTILE_CONT for median/P90,
--   FILTER for the share above the threshold, RANK to order the worst sites.
-- Skills: PERCENTILE_CONT, FILTER, RANK, EXTRACT(EPOCH)
-- Assumptions: Dwell = departed - arrived. Stops missing either time, or with
--   departure before arrival (a known data-quality issue, see query 32), are
--   excluded. Facilities need at least 40 measured visits. Top 20 shown.
WITH dwell AS (
    SELECT
        s.facility_id,
        EXTRACT(EPOCH FROM (s.departed_at - s.arrived_at)) / 3600.0 AS dwell_hours
    FROM stops AS s
    INNER JOIN loads AS l ON s.load_id = l.load_id
    WHERE
        l.status = 'delivered'
        AND s.arrived_at IS NOT NULL
        AND s.departed_at >= s.arrived_at
),

by_facility AS (
    SELECT
        facility_id,
        COUNT(*) AS visits,
        PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY dwell_hours) AS p50_dwell,
        PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY dwell_hours) AS p90_dwell,
        COUNT(*) FILTER (WHERE dwell_hours > 2) AS visits_over_2h
    FROM dwell
    GROUP BY facility_id
    HAVING COUNT(*) >= 40
)

SELECT
    f.facility_id,
    f.facility_name,
    f.facility_type,
    f.city,
    f.state,
    b.visits,
    RANK() OVER (ORDER BY b.p90_dwell DESC) AS p90_rank,
    ROUND(b.p50_dwell::numeric, 2) AS p50_dwell_hours,
    ROUND(b.p90_dwell::numeric, 2) AS p90_dwell_hours,
    ROUND(100.0 * b.visits_over_2h / b.visits, 1) AS pct_visits_over_2h
FROM by_facility AS b
INNER JOIN facilities AS f ON b.facility_id = f.facility_id
ORDER BY p90_rank, f.facility_id
LIMIT 20;
