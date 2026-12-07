-- Performance case 2, AFTER: the same metric with LAG(). One pass sorts each
-- driver's pickups once; the previous pickup is the prior row.
WITH pickups AS (
    SELECT
        l.driver_id,
        s.appointment_at,
        LAG(s.appointment_at) OVER (
            PARTITION BY l.driver_id ORDER BY s.appointment_at
        ) AS previous_pickup
    FROM loads AS l
    INNER JOIN stops AS s
        ON l.load_id = s.load_id AND s.stop_sequence = 1
    WHERE l.status = 'delivered'
)

SELECT
    driver_id,
    COUNT(*) AS loads_with_previous,
    ROUND(AVG(EXTRACT(EPOCH FROM (appointment_at - previous_pickup)) / 3600.0)::numeric, 2)
        AS avg_hours_between_pickups
FROM pickups
WHERE
    previous_pickup IS NOT NULL
    AND appointment_at >= date '2025-01-01'
    AND appointment_at < date '2026-01-01'
GROUP BY driver_id
ORDER BY driver_id;
