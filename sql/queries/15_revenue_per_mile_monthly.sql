-- Section: Revenue
-- Question: What is revenue per total mile and per loaded mile each month?
-- Why it matters: Revenue per mile is the core pricing KPI in truckload.
--   Comparing it per total mile (what the truck drove) and per loaded mile
--   (what the customer paid for) shows how much deadhead dilutes pricing.
-- Technique: CTE that rolls invoice lines up to one row per load before joining
--   (avoids fan-out double counting), then monthly ratios.
-- Skills: CTE, pre-aggregation to avoid join fan-out, FILTER, NULLIF
-- Assumptions: Only invoiced loads are included, on both sides of the ratio,
--   so unbilled loads do not depress the number (they are reported in query
--   31). Month = pickup appointment month. Revenue includes fuel surcharge and
--   accessorials; linehaul_rate isolates the contracted linehaul.
WITH load_revenue AS (
    SELECT
        i.load_id,
        SUM(il.amount) AS revenue,
        SUM(il.amount) FILTER (WHERE il.line_type = 'linehaul') AS linehaul_revenue
    FROM invoices AS i
    INNER JOIN invoice_lines AS il ON i.invoice_id = il.invoice_id
    GROUP BY i.load_id
),

by_month AS (
    SELECT
        DATE_TRUNC('month', s.appointment_at)::date AS month,
        COUNT(*) AS loads,
        SUM(r.revenue) AS revenue,
        SUM(r.linehaul_revenue) AS linehaul_revenue,
        SUM(l.loaded_miles) AS loaded_miles,
        SUM(l.loaded_miles + l.empty_miles) AS total_miles
    FROM load_revenue AS r
    INNER JOIN loads AS l ON r.load_id = l.load_id
    INNER JOIN stops AS s
        ON l.load_id = s.load_id AND s.stop_sequence = 1
    GROUP BY month
)

SELECT
    month,
    loads,
    total_miles,
    ROUND(revenue, 2) AS revenue,
    ROUND(revenue / NULLIF(total_miles, 0), 3) AS revenue_per_total_mile,
    ROUND(revenue / NULLIF(loaded_miles, 0), 3) AS revenue_per_loaded_mile,
    ROUND(linehaul_revenue / NULLIF(loaded_miles, 0), 3) AS linehaul_rate_per_loaded_mile
FROM by_month
ORDER BY month;
