-- Section: Revenue
-- Question: Which invoices billed a linehaul rate different from the contract
--   rate in effect on the pickup date, and how much revenue did that cost?
-- Why it matters: After a contract renewal, billing often keeps using the old
--   rate for weeks. Every mismatch is money left on the table (or a credit
--   the customer will claim). This is a standard revenue-assurance check.
-- Technique: As-of join against a type 2 slowly changing dimension: match the
--   rate row whose [valid_from, valid_to) range contains the pickup date, with
--   an open-ended valid_to for the current row. LAG over the rate history
--   shows the previous rate so the cause is obvious.
-- Skills: SCD type 2, as-of join, range predicate, LAG, half-open intervals
-- Assumptions: The contract rate applies by pickup date (not invoice date).
--   valid_to is exclusive and NULL means "still in effect". Positive
--   revenue_difference = we under-billed.
WITH rate_history AS (
    SELECT
        customer_id,
        rate_per_mile,
        valid_from,
        valid_to,
        LAG(rate_per_mile) OVER (PARTITION BY customer_id ORDER BY valid_from) AS previous_rate
    FROM customer_rate_history
),

billed AS (
    SELECT
        i.invoice_id,
        i.invoice_number,
        i.load_id,
        i.customer_id,
        il.quantity AS billed_miles,
        il.unit_price AS billed_rate,
        s.appointment_at::date AS pickup_date
    FROM invoices AS i
    INNER JOIN invoice_lines AS il
        ON i.invoice_id = il.invoice_id AND il.line_type = 'linehaul'
    INNER JOIN stops AS s
        ON i.load_id = s.load_id AND s.stop_sequence = 1
)

SELECT
    b.invoice_number,
    b.load_id,
    c.customer_name,
    b.pickup_date,
    b.billed_rate,
    r.rate_per_mile AS contract_rate,
    r.previous_rate,
    r.valid_from AS contract_valid_from,
    ROUND(b.billed_miles * (r.rate_per_mile - b.billed_rate), 2) AS revenue_difference,
    b.billed_rate = r.previous_rate AS billed_at_previous_rate
FROM billed AS b
INNER JOIN rate_history AS r
    ON
        b.customer_id = r.customer_id
        AND b.pickup_date >= r.valid_from
        AND (r.valid_to IS NULL OR b.pickup_date < r.valid_to)
INNER JOIN customers AS c ON b.customer_id = c.customer_id
WHERE b.billed_rate <> r.rate_per_mile
ORDER BY revenue_difference DESC, b.load_id ASC;
