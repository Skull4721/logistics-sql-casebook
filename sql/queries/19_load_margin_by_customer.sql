-- Section: Revenue
-- Question: After driver pay and fuel, which customers are the most and least
--   profitable per load in 2025?
-- Why it matters: Revenue per mile alone can hide a customer whose freight
--   needs long deadhead or causes detention. Contribution margin per customer
--   tells sales which accounts to grow and which to re-price.
-- Technique: Several independent CTEs (revenue, driver pay, fuel cost per mile
--   per truck-month from de-duplicated fuel) joined at the load grain, then
--   rolled up per customer and ranked with window functions.
-- Skills: multi-step CTE pipeline, ROW_NUMBER dedup, cost allocation, RANK
-- Assumptions: Contribution margin = revenue - driver pay on the load - fuel.
--   Fuel per load = (loaded + empty miles) x the truck's fuel cost per mile in
--   the pickup month, from de-duplicated purchases with gallons not above tank
--   capacity. Overhead (insurance, truck payments, maintenance) is not
--   allocated. Customers with fewer than 30 loads are excluded.
WITH load_revenue AS (
    SELECT
        i.load_id,
        SUM(il.amount) AS revenue
    FROM invoices AS i
    INNER JOIN invoice_lines AS il ON i.invoice_id = il.invoice_id
    GROUP BY i.load_id
),

load_pay AS (
    SELECT
        load_id,
        SUM(amount) AS driver_pay
    FROM driver_pay
    WHERE load_id IS NOT NULL
    GROUP BY load_id
),

loads_2025 AS (
    SELECT
        l.load_id,
        l.customer_id,
        l.truck_id,
        l.loaded_miles + l.empty_miles AS total_miles,
        DATE_TRUNC('month', s.appointment_at)::date AS month
    FROM loads AS l
    INNER JOIN stops AS s
        ON l.load_id = s.load_id AND s.stop_sequence = 1
    WHERE
        l.status = 'delivered'
        AND s.appointment_at >= date '2025-01-01'
        AND s.appointment_at < date '2026-01-01'
),

fuel_dedup AS (
    SELECT
        f.truck_id,
        f.purchased_at,
        f.total_amount,
        ROW_NUMBER() OVER (
            PARTITION BY f.truck_id, f.purchased_at, f.gallons, f.total_amount
            ORDER BY f.fuel_purchase_id
        ) AS rn
    FROM fuel_purchases AS f
    INNER JOIN trucks AS t ON f.truck_id = t.truck_id
    WHERE f.gallons <= t.fuel_capacity_gallons
),

truck_month_fuel AS (
    SELECT
        truck_id,
        DATE_TRUNC('month', purchased_at)::date AS month,
        SUM(total_amount) AS fuel_spend
    FROM fuel_dedup
    WHERE rn = 1
    GROUP BY truck_id, month
),

truck_month_miles AS (
    SELECT
        truck_id,
        month,
        SUM(total_miles) AS miles
    FROM loads_2025
    GROUP BY truck_id, month
),

fuel_cost_per_mile AS (
    SELECT
        m.truck_id,
        m.month,
        f.fuel_spend / NULLIF(m.miles, 0) AS cost_per_mile
    FROM truck_month_miles AS m
    INNER JOIN truck_month_fuel AS f
        ON m.truck_id = f.truck_id AND m.month = f.month
),

load_margin AS (
    SELECT
        l.customer_id,
        l.load_id,
        r.revenue,
        COALESCE(p.driver_pay, 0) AS driver_pay,
        l.total_miles * COALESCE(fc.cost_per_mile, 0) AS fuel_cost
    FROM loads_2025 AS l
    INNER JOIN load_revenue AS r ON l.load_id = r.load_id
    LEFT JOIN load_pay AS p ON l.load_id = p.load_id
    LEFT JOIN fuel_cost_per_mile AS fc
        ON l.truck_id = fc.truck_id AND l.month = fc.month
),

by_customer AS (
    SELECT
        customer_id,
        COUNT(*) AS loads,
        SUM(revenue) AS revenue,
        SUM(driver_pay) AS driver_pay,
        SUM(fuel_cost) AS fuel_cost,
        SUM(revenue - driver_pay - fuel_cost) AS contribution
    FROM load_margin
    GROUP BY customer_id
    HAVING COUNT(*) >= 30
)

SELECT
    c.customer_id,
    c.customer_name,
    b.loads,
    ROUND(b.revenue, 2) AS revenue,
    ROUND(b.driver_pay, 2) AS driver_pay,
    ROUND(b.fuel_cost, 2) AS fuel_cost,
    ROUND(b.contribution, 2) AS contribution,
    ROUND(b.contribution / b.loads, 2) AS contribution_per_load,
    ROUND(100 * b.contribution / b.revenue, 1) AS contribution_margin_pct,
    RANK() OVER (ORDER BY b.contribution / b.revenue DESC) AS margin_rank
FROM by_customer AS b
INNER JOIN customers AS c ON b.customer_id = c.customer_id
ORDER BY margin_rank, c.customer_id;
