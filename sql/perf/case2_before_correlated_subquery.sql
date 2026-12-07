-- Performance case 2, BEFORE: average hours between a driver's consecutive
-- pickups in 2025, written with a correlated subquery that re-reads the
-- driver's whole load history for every load.
SELECT
    l.driver_id,
    COUNT(*) AS loads_with_previous,
    ROUND(AVG(EXTRACT(EPOCH FROM (s.appointment_at - (
        SELECT MAX(s2.appointment_at)
        FROM loads AS l2
        INNER JOIN stops AS s2
            ON l2.load_id = s2.load_id AND s2.stop_sequence = 1
        WHERE
            l2.driver_id = l.driver_id
            AND l2.status = 'delivered'
            AND s2.appointment_at < s.appointment_at
    ))) / 3600.0)::numeric, 2) AS avg_hours_between_pickups
FROM loads AS l
INNER JOIN stops AS s
    ON l.load_id = s.load_id AND s.stop_sequence = 1
WHERE
    l.status = 'delivered'
    AND s.appointment_at >= date '2025-01-01'
    AND s.appointment_at < date '2026-01-01'
    AND EXISTS (
        SELECT 1
        FROM loads AS l3
        INNER JOIN stops AS s3
            ON l3.load_id = s3.load_id AND s3.stop_sequence = 1
        WHERE
            l3.driver_id = l.driver_id
            AND l3.status = 'delivered'
            AND s3.appointment_at < s.appointment_at
    )
GROUP BY l.driver_id
ORDER BY l.driver_id;
