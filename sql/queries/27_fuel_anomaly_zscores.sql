-- Section: Fleet
-- Question: Which fuel purchases are statistical outliers for the truck that
--   made them (|z| >= 3 on gallons)?
-- Why it matters: Fuel card misuse (filling a second vehicle) and keying
--   errors both show up as fills far outside a truck's normal pattern.
--   Auditing a short exception list is how fleets catch them.
-- Technique: Leave-one-out z-score with window aggregates: COUNT, SUM and
--   SUM of squares over the truck's partition, minus the row itself, give the
--   mean and standard deviation of the truck's other purchases. This stops a
--   huge outlier from inflating the very deviation used to judge it.
-- Skills: z-score, window aggregates, leave-one-out statistics, ROW_NUMBER dedup
-- Assumptions: Duplicate postings are removed first (query 30). Rows with more
--   gallons than the tanks hold are impossible, not unusual; they are reported
--   by query 32 and left out here so they do not inflate other rows' deviation.
--   Trucks need at least 20 purchases. Uses the sample standard deviation.
WITH dedup AS (
    SELECT
        f.fuel_purchase_id,
        f.truck_id,
        f.purchased_at,
        f.state,
        f.gallons,
        f.price_per_gallon,
        f.total_amount,
        ROW_NUMBER() OVER (
            PARTITION BY f.truck_id, f.purchased_at, f.gallons, f.total_amount
            ORDER BY f.fuel_purchase_id
        ) AS rn
    FROM fuel_purchases AS f
    INNER JOIN trucks AS t ON f.truck_id = t.truck_id
    WHERE f.gallons <= t.fuel_capacity_gallons
),

stats AS (
    SELECT
        fuel_purchase_id,
        truck_id,
        purchased_at,
        state,
        gallons,
        price_per_gallon,
        total_amount,
        COUNT(*) OVER w - 1 AS n_other,
        SUM(gallons) OVER w - gallons AS sum_other,
        SUM(gallons * gallons) OVER w - gallons * gallons AS sumsq_other
    FROM dedup
    WHERE rn = 1
    WINDOW w AS (PARTITION BY truck_id)
),

scored AS (
    SELECT
        fuel_purchase_id,
        truck_id,
        purchased_at,
        state,
        gallons,
        price_per_gallon,
        total_amount,
        n_other,
        sum_other / n_other AS mean_other,
        SQRT(
            GREATEST(sumsq_other - sum_other * sum_other / n_other, 0) / (n_other - 1)
        ) AS sd_other
    FROM stats
    WHERE n_other >= 19
)

SELECT
    s.fuel_purchase_id,
    t.unit_number,
    s.purchased_at,
    s.state,
    s.gallons,
    s.total_amount,
    t.fuel_capacity_gallons,
    ROUND(s.mean_other, 1) AS truck_mean_gallons,
    ROUND(s.sd_other, 1) AS truck_sd_gallons,
    ROUND((s.gallons - s.mean_other) / NULLIF(s.sd_other, 0), 2) AS z_score
FROM scored AS s
INNER JOIN trucks AS t ON s.truck_id = t.truck_id
WHERE ABS((s.gallons - s.mean_other) / NULLIF(s.sd_other, 0)) >= 3
ORDER BY z_score DESC, s.fuel_purchase_id ASC;
