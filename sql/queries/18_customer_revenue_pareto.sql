-- Section: Revenue
-- Question: Which customers make up 80% of 2025 revenue (an ABC / Pareto
--   classification)?
-- Why it matters: Account management time should follow revenue. A customer
--   base where a handful of shippers carry most revenue is a concentration
--   risk the owners and lenders will ask about.
-- Technique: Running SUM() OVER (ORDER BY revenue DESC) divided by the grand
--   total, then CASE on the cumulative share to assign A/B/C classes.
-- Skills: running total, cumulative share, CASE, ROW_NUMBER
-- Assumptions: 2025 invoiced revenue by invoice date. Class A = customers whose
--   revenue falls within the first 80% of cumulative revenue, B = next 15%,
--   C = the rest. The class uses the share before adding the customer, so the
--   customer that crosses 80% is still A.
WITH customer_revenue AS (
    SELECT
        i.customer_id,
        SUM(il.amount) AS revenue
    FROM invoices AS i
    INNER JOIN invoice_lines AS il ON i.invoice_id = il.invoice_id
    WHERE i.invoice_date >= date '2025-01-01' AND i.invoice_date < date '2026-01-01'
    GROUP BY i.customer_id
),

cumulative AS (
    SELECT
        customer_id,
        revenue,
        ROW_NUMBER() OVER (ORDER BY revenue DESC, customer_id ASC) AS revenue_rank,
        100.0 * revenue / SUM(revenue) OVER () AS share_pct,
        100.0 * SUM(revenue) OVER (ORDER BY revenue DESC, customer_id ASC ROWS UNBOUNDED PRECEDING)
        / SUM(revenue) OVER () AS cumulative_share_pct
    FROM customer_revenue
)

SELECT
    cu.revenue_rank,
    c.customer_id,
    c.customer_name,
    c.segment,
    ROUND(cu.revenue, 2) AS revenue,
    ROUND(cu.share_pct, 2) AS share_pct,
    ROUND(cu.cumulative_share_pct, 2) AS cumulative_share_pct,
    CASE
        WHEN cu.cumulative_share_pct - cu.share_pct < 80 THEN 'A'
        WHEN cu.cumulative_share_pct - cu.share_pct < 95 THEN 'B'
        ELSE 'C'
    END AS abc_class
FROM cumulative AS cu
INNER JOIN customers AS c ON cu.customer_id = c.customer_id
ORDER BY cu.revenue_rank;
