-- Section: Data quality
-- Question: Which fuel transactions are duplicate postings of the same
--   purchase, and how much spend do they overstate?
-- Why it matters: Fuel card networks occasionally re-send a transaction with a
--   new reference. Left in, duplicates overstate fuel cost, break MPG
--   reporting and can be paid twice.
-- Technique: ROW_NUMBER() partitioned by the natural key of a purchase (truck,
--   timestamp, gallons, amount); every row with rn > 1 is a duplicate of the
--   rn = 1 row, which is kept. FIRST_VALUE shows the id that is kept.
-- Skills: ROW_NUMBER dedup, FIRST_VALUE, natural vs surrogate keys
-- Assumptions: Two real purchases by the same truck at the same minute for the
--   exact same gallons and amount are treated as impossible. The oldest
--   surrogate id is the original.
WITH ranked AS (
    SELECT
        fuel_purchase_id,
        truck_id,
        purchased_at,
        gallons,
        total_amount,
        transaction_ref,
        ROW_NUMBER() OVER natural_key AS rn,
        FIRST_VALUE(fuel_purchase_id) OVER natural_key AS kept_fuel_purchase_id
    FROM fuel_purchases
    WINDOW natural_key AS (
        PARTITION BY truck_id, purchased_at, gallons, total_amount
        ORDER BY fuel_purchase_id
    )
)

SELECT
    r.fuel_purchase_id AS duplicate_fuel_purchase_id,
    r.kept_fuel_purchase_id,
    t.unit_number,
    r.purchased_at,
    r.gallons,
    r.total_amount,
    r.transaction_ref,
    SUM(r.total_amount) OVER () AS total_overstated_spend
FROM ranked AS r
INNER JOIN trucks AS t ON r.truck_id = t.truck_id
WHERE r.rn > 1
ORDER BY r.purchased_at, r.fuel_purchase_id;
