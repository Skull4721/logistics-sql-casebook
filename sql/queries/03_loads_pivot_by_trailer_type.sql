-- Section: Operations
-- Question: How do monthly loads and revenue split across dry van, reefer and
--   flatbed equipment?
-- Why it matters: Equipment mix drives trailer purchasing and pricing. Reefer
--   freight is seasonal (produce) and pays more per mile, so the mix moves
--   margin.
-- Technique: Pivot with aggregate FILTER clauses instead of CASE inside SUM,
--   one row per month and one column per trailer type.
-- Skills: pivot with FILTER, conditional aggregation, CTE
-- Assumptions: Revenue is the invoiced total of the load (all invoice lines).
--   Loads that were never invoiced count as loads but add no revenue.
WITH load_revenue AS (
    SELECT
        i.load_id,
        SUM(il.amount) AS revenue
    FROM invoices AS i
    INNER JOIN invoice_lines AS il ON i.invoice_id = il.invoice_id
    GROUP BY i.load_id
),

monthly AS (
    SELECT
        t.trailer_type,
        COALESCE(r.revenue, 0) AS revenue,
        DATE_TRUNC('month', s.appointment_at)::date AS month
    FROM loads AS l
    INNER JOIN stops AS s
        ON l.load_id = s.load_id AND s.stop_sequence = 1
    INNER JOIN trailers AS t ON l.trailer_id = t.trailer_id
    LEFT JOIN load_revenue AS r ON l.load_id = r.load_id
    WHERE l.status = 'delivered'
)

SELECT
    month,
    COUNT(*) AS total_loads,
    COUNT(*) FILTER (WHERE trailer_type = 'dry_van') AS dry_van_loads,
    COUNT(*) FILTER (WHERE trailer_type = 'reefer') AS reefer_loads,
    COUNT(*) FILTER (WHERE trailer_type = 'flatbed') AS flatbed_loads,
    ROUND(SUM(revenue), 2) AS total_revenue,
    ROUND(SUM(revenue) FILTER (WHERE trailer_type = 'dry_van'), 2) AS dry_van_revenue,
    ROUND(SUM(revenue) FILTER (WHERE trailer_type = 'reefer'), 2) AS reefer_revenue,
    ROUND(SUM(revenue) FILTER (WHERE trailer_type = 'flatbed'), 2) AS flatbed_revenue,
    ROUND(
        100.0 * SUM(revenue) FILTER (WHERE trailer_type = 'reefer') / NULLIF(SUM(revenue), 0), 1
    ) AS reefer_revenue_share_pct
FROM monthly
GROUP BY month
ORDER BY month;
