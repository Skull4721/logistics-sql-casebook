-- Section: Data quality
-- Question: By month, how much did raw fuel spend differ from cleaned fuel
--   spend after removing duplicate postings and impossible rows?
-- Why it matters: Finance books fuel from the card feed. Showing raw against
--   cleaned spend per month quantifies the data problem in dollars, which is
--   how a data-quality fix gets prioritised.
-- Technique: One pass over the raw table with ROW_NUMBER for duplicates and a
--   join to trucks for capacity, then conditional SUM with FILTER for each
--   category and a running total of the overstatement.
-- Skills: ROW_NUMBER dedup, FILTER, running total, data reconciliation
-- Assumptions: Same duplicate rule as query 30. Rows with gallons above tank
--   capacity are excluded from cleaned gallons but their charged amount is
--   kept in cleaned spend (the card was charged; the gallons were mis-keyed).
WITH flagged AS (
    SELECT
        f.total_amount,
        f.gallons,
        f.gallons > t.fuel_capacity_gallons AS impossible_gallons,
        DATE_TRUNC('month', f.purchased_at)::date AS month,
        ROW_NUMBER() OVER (
            PARTITION BY f.truck_id, f.purchased_at, f.gallons, f.total_amount
            ORDER BY f.fuel_purchase_id
        ) > 1 AS is_duplicate
    FROM fuel_purchases AS f
    INNER JOIN trucks AS t ON f.truck_id = t.truck_id
),

monthly AS (
    SELECT
        month,
        COUNT(*) AS raw_transactions,
        COUNT(*) FILTER (WHERE is_duplicate) AS duplicate_transactions,
        SUM(total_amount) AS raw_spend,
        SUM(total_amount) FILTER (WHERE NOT is_duplicate) AS clean_spend,
        SUM(gallons) AS raw_gallons,
        SUM(gallons) FILTER (WHERE NOT is_duplicate AND NOT impossible_gallons) AS clean_gallons
    FROM flagged
    GROUP BY month
)

SELECT
    month,
    raw_transactions,
    duplicate_transactions,
    raw_spend,
    clean_spend,
    raw_spend - clean_spend AS overstated_spend,
    SUM(raw_spend - clean_spend) OVER (ORDER BY month) AS cumulative_overstated_spend,
    ROUND(100 * (raw_spend - clean_spend) / raw_spend, 2) AS overstated_pct,
    ROUND(raw_gallons - clean_gallons, 1) AS overstated_gallons
FROM monthly
ORDER BY month;
