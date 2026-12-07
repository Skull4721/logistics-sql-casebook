-- Section: Data quality
-- Question: Are there orphaned or unreconciled records across the load,
--   billing, payroll and fuel tables?
-- Why it matters: Each check here is money or trust: delivered loads never
--   invoiced are lost revenue, overpaid invoices are customer credits owed,
--   mileage paid on cancelled loads is payroll leakage, and orphans break
--   every report built on top.
-- Technique: One row per check built with UNION ALL of anti-joins (NOT EXISTS,
--   LEFT JOIN … IS NULL) and HAVING-based reconciliations; ARRAY_AGG with
--   ORDER BY returns sample ids to investigate.
-- Skills: anti-join, NOT EXISTS, UNION ALL, ARRAY_AGG, reconciliation
-- Assumptions: Checks guaranteed by foreign keys (stops without a load, lines
--   without an invoice) are kept on purpose: they document that the
--   constraint exists and catch it if someone drops a constraint for a bulk
--   load. Expected count is 0 for every check.
WITH invoice_totals AS (
    SELECT
        invoice_id,
        SUM(amount) AS total
    FROM invoice_lines
    GROUP BY invoice_id
),

checks AS (
    SELECT
        'delivered load without invoice' AS check_name,
        l.load_id AS record_id
    FROM loads AS l
    WHERE
        l.status = 'delivered'
        AND NOT EXISTS (
            SELECT 1 FROM invoices AS i
            WHERE i.load_id = l.load_id
        )

    UNION ALL

    SELECT
        'invoice paid more than its total' AS check_name,
        p.invoice_id AS record_id
    FROM payments AS p
    INNER JOIN invoice_totals AS t ON p.invoice_id = t.invoice_id
    GROUP BY p.invoice_id, t.total
    HAVING SUM(p.amount) > t.total + 0.01

    UNION ALL

    SELECT
        'driver paid on a cancelled load' AS check_name,
        dp.driver_pay_id AS record_id
    FROM driver_pay AS dp
    INNER JOIN loads AS l ON dp.load_id = l.load_id
    WHERE l.status = 'cancelled'

    UNION ALL

    SELECT
        'invoice without lines' AS check_name,
        i.invoice_id AS record_id
    FROM invoices AS i
    LEFT JOIN invoice_totals AS t ON i.invoice_id = t.invoice_id
    WHERE t.invoice_id IS NULL

    UNION ALL

    SELECT
        'load without stops' AS check_name,
        l.load_id AS record_id
    FROM loads AS l
    WHERE
        NOT EXISTS (
            SELECT 1 FROM stops AS s
            WHERE s.load_id = l.load_id
        )

    UNION ALL

    SELECT
        'invoice customer differs from load customer' AS check_name,
        i.invoice_id AS record_id
    FROM invoices AS i
    INNER JOIN loads AS l ON i.load_id = l.load_id
    WHERE i.customer_id <> l.customer_id

    UNION ALL

    SELECT
        'fuel bought by a driver outside employment dates' AS check_name,
        f.fuel_purchase_id AS record_id
    FROM fuel_purchases AS f
    INNER JOIN drivers AS d ON f.driver_id = d.driver_id
    WHERE
        f.purchased_at < d.hire_date
        OR f.purchased_at >= d.termination_date + 1
),

check_list (check_name) AS (
    VALUES
        ('delivered load without invoice'),
        ('invoice paid more than its total'),
        ('driver paid on a cancelled load'),
        ('invoice without lines'),
        ('load without stops'),
        ('invoice customer differs from load customer'),
        ('fuel bought by a driver outside employment dates')
)

SELECT
    cl.check_name,
    COUNT(c.record_id) AS failing_records,
    (ARRAY_AGG(c.record_id ORDER BY c.record_id) FILTER (WHERE c.record_id IS NOT NULL))[1:10]
        AS sample_ids
FROM check_list AS cl
LEFT JOIN checks AS c ON cl.check_name = c.check_name
GROUP BY cl.check_name
ORDER BY failing_records DESC, cl.check_name ASC;
