-- Section: Finance
-- Question: How many days does each customer take to pay in full, how late is
--   that against their terms, and how often do they pay late?
-- Why it matters: Slow payers tie up cash a small carrier needs for fuel and
--   payroll. This list sets credit limits, decides who must pay by quick-pay
--   or factoring, and which terms to renegotiate.
-- Technique: Running SUM() OVER (PARTITION BY invoice ORDER BY payment date)
--   finds the date cumulative payments first covered the invoice (handles
--   partial and short payments), then per-customer averages and percentiles.
-- Skills: running total, window PARTITION BY, PERCENTILE_CONT, FILTER, HAVING
-- Assumptions: Only invoices paid in full count. The settled date is the first
--   payment date where cumulative payments >= invoice total. Customers need at
--   least 25 settled invoices. Ordered slowest first.
WITH invoice_totals AS (
    SELECT
        invoice_id,
        SUM(amount) AS total
    FROM invoice_lines
    GROUP BY invoice_id
),

payment_running AS (
    SELECT
        invoice_id,
        payment_date,
        SUM(amount) OVER (
            PARTITION BY invoice_id ORDER BY payment_date, payment_id
            ROWS UNBOUNDED PRECEDING
        ) AS cumulative_paid
    FROM payments
),

settled AS (
    SELECT
        r.invoice_id,
        MIN(r.payment_date) AS settled_date
    FROM payment_running AS r
    INNER JOIN invoice_totals AS t ON r.invoice_id = t.invoice_id
    WHERE r.cumulative_paid >= t.total
    GROUP BY r.invoice_id
)

SELECT
    c.customer_id,
    c.customer_name,
    c.payment_terms_days,
    COUNT(*) AS settled_invoices,
    ROUND(AVG(s.settled_date - i.invoice_date), 1) AS avg_days_to_pay,
    ROUND(AVG(s.settled_date - i.due_date), 1) AS avg_days_late,
    ROUND(
        PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY s.settled_date - i.due_date)::numeric, 1
    ) AS p90_days_late,
    ROUND(100.0 * COUNT(*) FILTER (WHERE s.settled_date > i.due_date) / COUNT(*), 1) AS pct_paid_late
FROM settled AS s
INNER JOIN invoices AS i ON s.invoice_id = i.invoice_id
INNER JOIN customers AS c ON i.customer_id = c.customer_id
GROUP BY c.customer_id, c.customer_name, c.payment_terms_days
HAVING COUNT(*) >= 25
ORDER BY avg_days_late DESC, c.customer_id ASC;
