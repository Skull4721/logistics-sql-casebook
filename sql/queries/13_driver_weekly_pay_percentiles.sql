-- Section: Drivers
-- Question: What does weekly gross pay look like at the 10th, 25th, 50th, 75th
--   and 90th percentile, by driver tenure?
-- Why it matters: Recruiting ads quote "up to" numbers; drivers compare real
--   weekly checks. Percentiles by tenure show whether pay rewards experience
--   and give recruiting an honest range to advertise.
-- Technique: Aggregate pay lines to driver-weeks, band tenure with CASE and
--   AGE(), then several PERCENTILE_CONT calls in one pass.
-- Skills: PERCENTILE_CONT, AGE, CASE banding, CTE
-- Assumptions: A week is a pay period (ending Saturday). Weeks with no pay rows
--   (home time, before hire) are not counted as zero, so this is pay in
--   weeks worked. Tenure is measured at the end of each pay period.
WITH driver_weeks AS (
    SELECT
        p.driver_id,
        p.pay_period_end,
        SUM(p.amount) AS gross_pay
    FROM driver_pay AS p
    GROUP BY p.driver_id, p.pay_period_end
),

banded AS (
    SELECT
        w.gross_pay,
        CASE
            WHEN AGE(w.pay_period_end, d.hire_date) < interval '1 year' THEN '1: under 1 year'
            WHEN AGE(w.pay_period_end, d.hire_date) < interval '3 years' THEN '2: 1-3 years'
            WHEN AGE(w.pay_period_end, d.hire_date) < interval '5 years' THEN '3: 3-5 years'
            ELSE '4: 5+ years'
        END AS tenure_band
    FROM driver_weeks AS w
    INNER JOIN drivers AS d ON w.driver_id = d.driver_id
)

SELECT
    tenure_band,
    COUNT(*) AS driver_weeks,
    ROUND(PERCENTILE_CONT(0.10) WITHIN GROUP (ORDER BY gross_pay)::numeric, 2) AS p10,
    ROUND(PERCENTILE_CONT(0.25) WITHIN GROUP (ORDER BY gross_pay)::numeric, 2) AS p25,
    ROUND(PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY gross_pay)::numeric, 2) AS p50,
    ROUND(PERCENTILE_CONT(0.75) WITHIN GROUP (ORDER BY gross_pay)::numeric, 2) AS p75,
    ROUND(PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY gross_pay)::numeric, 2) AS p90
FROM banded
GROUP BY tenure_band
ORDER BY tenure_band;
