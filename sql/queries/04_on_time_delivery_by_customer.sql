-- Section: Operations
-- Question: What is our on-time delivery percentage for each customer, and how
--   many deliveries are missing an arrival time?
-- Why it matters: On-time % is the service metric shippers score carriers on;
--   falling below a customer's target loses freight. Missing check-ins hide
--   performance and must be reported, not silently dropped.
-- Technique: Conditional aggregation with FILTER, NULL-aware denominators
--   (COUNT(column) skips NULLs), NULLIF to avoid division by zero, HAVING for a
--   minimum sample size.
-- Skills: FILTER, NULL handling, HAVING, CTE
-- Assumptions: On time = arrived no later than 30 minutes after the delivery
--   appointment (early counts as on time). Deliveries with no arrival time are
--   excluded from the percentage but counted in missing_arrival. Customers
--   with fewer than 100 delivery stops are left out.
WITH delivery_stops AS (
    SELECT
        l.customer_id,
        s.arrived_at,
        s.appointment_at
    FROM stops AS s
    INNER JOIN loads AS l ON s.load_id = l.load_id
    WHERE l.status = 'delivered' AND s.stop_type = 'delivery'
)

SELECT
    c.customer_id,
    c.customer_name,
    COUNT(*) AS delivery_stops,
    COUNT(*) FILTER (WHERE d.arrived_at IS NULL) AS missing_arrival,
    COUNT(*) FILTER (
        WHERE d.arrived_at <= d.appointment_at + interval '30 minutes'
    ) AS on_time_stops,
    ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE d.arrived_at <= d.appointment_at + interval '30 minutes'
        ) / NULLIF(COUNT(d.arrived_at), 0),
        1
    ) AS on_time_pct
FROM delivery_stops AS d
INNER JOIN customers AS c ON d.customer_id = c.customer_id
GROUP BY c.customer_id, c.customer_name
HAVING COUNT(*) >= 100
ORDER BY on_time_pct, c.customer_name;
