-- Section: Customers
-- Question: Of the customers who first shipped with us in a given month, what
--   share were still shipping 1, 2, 3, 6 and 12 months later?
-- Why it matters: New-logo sales are expensive. Cohort retention separates
--   "we sign customers but lose them" from "we are not signing enough", which
--   lead to very different fixes.
-- Technique: First-activity month per customer with MIN(), month offsets from
--   AGE(), conditional COUNT(DISTINCT) with FILTER for each offset, and CASE to
--   return NULL for offsets the data cannot observe yet.
-- Skills: cohort analysis, AGE, COUNT DISTINCT with FILTER, CASE
-- Assumptions: Only customers onboarded on or after 2024-01-01 are cohorted,
--   because older customers' "first shipment" would just be the start of the
--   data. Active in month N = at least one delivered pickup in that month. A
--   cell is NULL when cohort month + N is after December 2025.
WITH load_months AS (
    SELECT DISTINCT
        l.customer_id,
        DATE_TRUNC('month', s.appointment_at)::date AS month
    FROM loads AS l
    INNER JOIN stops AS s
        ON l.load_id = s.load_id AND s.stop_sequence = 1
    WHERE l.status = 'delivered'
),

first_month AS (
    SELECT
        customer_id,
        MIN(month) AS cohort_month
    FROM load_months
    GROUP BY customer_id
),

activity AS (
    SELECT
        f.customer_id,
        f.cohort_month,
        (
            EXTRACT(YEAR FROM AGE(m.month, f.cohort_month)) * 12
            + EXTRACT(MONTH FROM AGE(m.month, f.cohort_month))
        )::integer AS month_number
    FROM first_month AS f
    INNER JOIN load_months AS m ON f.customer_id = m.customer_id
    INNER JOIN customers AS c ON f.customer_id = c.customer_id
    WHERE c.onboarded_date >= date '2024-01-01'
),

counts AS (
    SELECT
        cohort_month,
        COUNT(DISTINCT customer_id) FILTER (WHERE month_number = 0) AS cohort_size,
        COUNT(DISTINCT customer_id) FILTER (WHERE month_number = 1) AS m1,
        COUNT(DISTINCT customer_id) FILTER (WHERE month_number = 2) AS m2,
        COUNT(DISTINCT customer_id) FILTER (WHERE month_number = 3) AS m3,
        COUNT(DISTINCT customer_id) FILTER (WHERE month_number = 6) AS m6,
        COUNT(DISTINCT customer_id) FILTER (WHERE month_number = 12) AS m12
    FROM activity
    GROUP BY cohort_month
)

SELECT
    cohort_month,
    cohort_size,
    CASE
        WHEN cohort_month + interval '1 month' <= date '2025-12-01'
            THEN ROUND(100.0 * m1 / cohort_size, 1)
    END AS month_1_pct,
    CASE
        WHEN cohort_month + interval '2 months' <= date '2025-12-01'
            THEN ROUND(100.0 * m2 / cohort_size, 1)
    END AS month_2_pct,
    CASE
        WHEN cohort_month + interval '3 months' <= date '2025-12-01'
            THEN ROUND(100.0 * m3 / cohort_size, 1)
    END AS month_3_pct,
    CASE
        WHEN cohort_month + interval '6 months' <= date '2025-12-01'
            THEN ROUND(100.0 * m6 / cohort_size, 1)
    END AS month_6_pct,
    CASE
        WHEN cohort_month + interval '12 months' <= date '2025-12-01'
            THEN ROUND(100.0 * m12 / cohort_size, 1)
    END AS month_12_pct
FROM counts
ORDER BY cohort_month;
