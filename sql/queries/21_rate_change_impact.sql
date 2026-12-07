-- Section: Revenue
-- Question: When a customer's contract rate changed, how did their weekly load
--   volume change in the 90 days after versus the 90 days before?
-- Why it matters: Pricing decisions need evidence. If shippers cut tendered
--   volume after increases, the rate gain can be smaller than the volume
--   loss. This is the raw material for a price-elasticity discussion.
-- Technique: LAG over the rate history to pair each change with the prior
--   rate, then a LATERAL subquery per change that counts loads in the before
--   and after windows with FILTER. A final roll-up by direction of change.
-- Skills: LATERAL join, LAG, FILTER, SCD type 2, GROUPING SETS
-- Assumptions: Only changes with a full 90 days of data on both sides, and at
--   least 5 loads before, are kept. Seasonality is not removed, so a change on
--   July 1 compares spring with summer; the roll-up compares increases with
--   decreases made on the same dates, which controls for that.
WITH changes AS (
    SELECT
        customer_id,
        valid_from AS change_date,
        rate_per_mile AS new_rate,
        LAG(rate_per_mile) OVER (PARTITION BY customer_id ORDER BY valid_from) AS old_rate
    FROM customer_rate_history
),

measured AS (
    SELECT
        ch.customer_id,
        ch.change_date,
        ch.old_rate,
        ch.new_rate,
        v.loads_before,
        v.loads_after,
        100.0 * (ch.new_rate - ch.old_rate) / ch.old_rate AS rate_change_pct,
        CASE WHEN ch.new_rate > ch.old_rate THEN 'increase' ELSE 'decrease' END AS direction
    FROM changes AS ch
    CROSS JOIN
        LATERAL (
            SELECT
                COUNT(*) FILTER (
                    WHERE s.appointment_at >= ch.change_date - 90 AND s.appointment_at < ch.change_date
                ) AS loads_before,
                COUNT(*) FILTER (
                    WHERE s.appointment_at >= ch.change_date AND s.appointment_at < ch.change_date + 90
                ) AS loads_after
            FROM loads AS l
            INNER JOIN stops AS s
                ON l.load_id = s.load_id AND s.stop_sequence = 1
            WHERE l.customer_id = ch.customer_id AND l.status = 'delivered'
        ) AS v
    WHERE
        ch.old_rate IS NOT NULL
        AND ch.change_date - 90 >= date '2024-01-01'
        AND ch.change_date + 90 <= date '2025-12-31'
        AND v.loads_before >= 5
)

SELECT
    COALESCE(direction, 'all changes') AS direction,
    COUNT(*) AS rate_changes,
    ROUND(AVG(rate_change_pct), 1) AS avg_rate_change_pct,
    SUM(loads_before) AS loads_before,
    SUM(loads_after) AS loads_after,
    ROUND(100.0 * (SUM(loads_after) - SUM(loads_before)) / SUM(loads_before), 1) AS volume_change_pct
FROM measured
GROUP BY GROUPING SETS ((direction), ())
ORDER BY GROUPING(direction), direction;
