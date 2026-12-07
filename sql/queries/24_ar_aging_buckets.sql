-- Section: Finance
-- Question: As of 2025-12-31, how much does each customer owe us, split into
--   current, 1-30, 31-60, 61-90 and 90+ days past due, with a grand total?
-- Why it matters: The AR aging report is the collections team's daily work
--   list and a lender's first ask. Balances over 90 days are likely bad debt.
-- Technique: Open balance per invoice from pre-aggregated lines minus payments
--   up to the as-of date, bucketed with FILTER, and GROUP BY ROLLUP to add the
--   grand-total row in the same query.
-- Skills: pivot with FILTER, ROLLUP, GROUPING, as-of date logic, LEFT JOIN
-- Assumptions: Days past due = as-of date - due date. Payments after the as-of
--   date are ignored (none exist in this snapshot, but the query is written
--   to be re-run for any past date). Overpaid invoices (negative balance) are
--   excluded here and listed by query 31.
WITH params AS (
    SELECT date '2025-12-31' AS as_of
),

invoice_totals AS (
    SELECT
        invoice_id,
        SUM(amount) AS total
    FROM invoice_lines
    GROUP BY invoice_id
),

paid AS (
    SELECT
        p.invoice_id,
        SUM(p.amount) AS paid
    FROM payments AS p
    CROSS JOIN params
    WHERE p.payment_date <= params.as_of
    GROUP BY p.invoice_id
),

open_items AS (
    SELECT
        i.customer_id,
        i.invoice_id,
        t.total - COALESCE(pd.paid, 0) AS balance,
        params.as_of - i.due_date AS days_past_due
    FROM invoices AS i
    INNER JOIN invoice_totals AS t ON i.invoice_id = t.invoice_id
    LEFT JOIN paid AS pd ON i.invoice_id = pd.invoice_id
    CROSS JOIN params
    WHERE
        i.invoice_date <= params.as_of
        AND t.total - COALESCE(pd.paid, 0) > 0
)

SELECT
    CASE WHEN GROUPING(c.customer_id) = 1 THEN 'ALL CUSTOMERS' ELSE c.customer_name END AS customer,
    COUNT(*) AS open_invoices,
    ROUND(COALESCE(SUM(o.balance) FILTER (WHERE o.days_past_due <= 0), 0), 2) AS current_amt,
    ROUND(COALESCE(SUM(o.balance) FILTER (WHERE o.days_past_due BETWEEN 1 AND 30), 0), 2) AS past_due_1_30,
    ROUND(COALESCE(SUM(o.balance) FILTER (WHERE o.days_past_due BETWEEN 31 AND 60), 0), 2) AS past_due_31_60,
    ROUND(COALESCE(SUM(o.balance) FILTER (WHERE o.days_past_due BETWEEN 61 AND 90), 0), 2) AS past_due_61_90,
    ROUND(COALESCE(SUM(o.balance) FILTER (WHERE o.days_past_due > 90), 0), 2) AS past_due_over_90,
    ROUND(SUM(o.balance), 2) AS total_open
FROM open_items AS o
INNER JOIN customers AS c ON o.customer_id = c.customer_id
GROUP BY ROLLUP ((c.customer_id, c.customer_name))
ORDER BY GROUPING(c.customer_id) DESC, total_open DESC, customer ASC;
