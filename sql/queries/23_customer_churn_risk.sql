-- Section: Customers
-- Question: Which active customers have gone quiet: their time since the last
--   load is well beyond their own normal gap between loads?
-- Why it matters: A shipper rarely announces it has moved freight to another
--   carrier; tenders just stop. Comparing silence with each customer's own
--   rhythm catches that weeks before a monthly revenue report would.
-- Technique: LAG to get the gap between consecutive pickups per customer,
--   PERCENTILE_CONT for each customer's P90 gap, then compare the gap since the
--   last pickup to that P90 as of a fixed snapshot date.
-- Skills: LAG, PERCENTILE_CONT, date arithmetic, CTE
-- Assumptions: Snapshot date 2025-12-31. Customers need at least 10 loads (a
--   meaningful rhythm). "At risk" = days since last pickup > 2 x P90 gap and
--   more than 14 days. Shipments are delivered pickups only.
WITH params AS (
    SELECT date '2025-12-31' AS as_of
),

pickups AS (
    SELECT
        l.customer_id,
        s.appointment_at::date AS pickup_date
    FROM loads AS l
    INNER JOIN stops AS s
        ON l.load_id = s.load_id AND s.stop_sequence = 1
    WHERE l.status = 'delivered'
),

gaps AS (
    SELECT
        customer_id,
        pickup_date,
        pickup_date - LAG(pickup_date) OVER (
            PARTITION BY customer_id ORDER BY pickup_date
        ) AS gap_days
    FROM pickups
),

rhythm AS (
    SELECT
        customer_id,
        COUNT(*) AS loads,
        MAX(pickup_date) AS last_pickup,
        PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY gap_days) AS median_gap_days,
        PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY gap_days) AS p90_gap_days
    FROM gaps
    GROUP BY customer_id
    HAVING COUNT(*) >= 10
)

SELECT
    c.customer_id,
    c.customer_name,
    r.loads,
    r.last_pickup,
    p.as_of - r.last_pickup AS days_since_last_pickup,
    ROUND(r.median_gap_days::numeric, 1) AS median_gap_days,
    ROUND(r.p90_gap_days::numeric, 1) AS p90_gap_days,
    ROUND(((p.as_of - r.last_pickup) / NULLIF(r.p90_gap_days, 0))::numeric, 1) AS silence_vs_p90
FROM rhythm AS r
INNER JOIN customers AS c ON r.customer_id = c.customer_id
CROSS JOIN params AS p
WHERE
    p.as_of - r.last_pickup > 2 * r.p90_gap_days
    AND p.as_of - r.last_pickup > 14
ORDER BY silence_vs_p90 DESC, c.customer_id ASC;
