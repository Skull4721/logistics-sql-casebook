-- Section: Revenue
-- Question: How does year-to-date invoiced revenue at each month end compare
--   with the same point last year?
-- Why it matters: Finance reports YTD against prior year every month. Building
--   it from a running total (not a re-sum per month) is how a dashboard tile is
--   usually backed.
-- Technique: Daily totals, SUM() OVER (PARTITION BY year ORDER BY day ROWS
--   UNBOUNDED PRECEDING) for the running total, ROW_NUMBER to pick the last
--   invoicing day of each month, LAG(…, 12) for the prior-year comparison.
-- Skills: running total, window frame, ROW_NUMBER, LAG
-- Assumptions: Revenue is recognised on the invoice date (a simplification of
--   revenue-recognition rules). Every month has invoices, so LAG(…, 12) lines
--   up with the same month last year.
WITH daily AS (
    SELECT
        i.invoice_date AS day,
        SUM(il.amount) AS revenue
    FROM invoices AS i
    INNER JOIN invoice_lines AS il ON i.invoice_id = il.invoice_id
    GROUP BY i.invoice_date
),

running AS (
    SELECT
        day,
        revenue,
        SUM(revenue) OVER (
            PARTITION BY EXTRACT(YEAR FROM day)
            ORDER BY day ROWS UNBOUNDED PRECEDING
        ) AS ytd_revenue,
        ROW_NUMBER() OVER (
            PARTITION BY DATE_TRUNC('month', day) ORDER BY day DESC
        ) AS rn_from_month_end
    FROM daily
),

month_end AS (
    SELECT
        day AS last_invoice_day,
        ytd_revenue,
        DATE_TRUNC('month', day)::date AS month
    FROM running
    WHERE rn_from_month_end = 1
)

SELECT
    month,
    last_invoice_day,
    ROUND(ytd_revenue, 2) AS ytd_revenue,
    ROUND(LAG(ytd_revenue, 12) OVER (ORDER BY month), 2) AS prior_year_ytd_revenue,
    ROUND(
        100.0 * (ytd_revenue - LAG(ytd_revenue, 12) OVER (ORDER BY month))
        / NULLIF(LAG(ytd_revenue, 12) OVER (ORDER BY month), 0),
        1
    ) AS ytd_growth_pct
FROM month_end
ORDER BY month;
