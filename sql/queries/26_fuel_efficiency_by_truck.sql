-- Section: Fleet
-- Question: What fuel economy (miles per gallon) and fuel cost per mile did
--   each truck achieve in 2025, and where does it rank in the fleet?
-- Why it matters: Fuel is the largest cost after the driver. A truck far below
--   its peers points at idling, a mechanical problem or fuel going somewhere
--   other than the truck.
-- Technique: Separate CTEs for miles (from loads) and fuel (de-duplicated with
--   ROW_NUMBER, impossible gallons removed) so neither side fans out the
--   other, then PERCENT_RANK() for the fleet position.
-- Skills: ROW_NUMBER dedup, PERCENT_RANK, CTE, NULLIF
-- Assumptions: Miles = loaded + empty miles of loads picked up in 2025. Fuel =
--   2025 purchases after removing duplicate postings and rows with more
--   gallons than the tanks hold. Trucks with under 20,000 miles are excluded
--   because a partial month of fuel distorts the ratio.
WITH miles AS (
    SELECT
        l.truck_id,
        SUM(l.loaded_miles + l.empty_miles) AS miles
    FROM loads AS l
    INNER JOIN stops AS s
        ON l.load_id = s.load_id AND s.stop_sequence = 1
    WHERE
        l.status = 'delivered'
        AND s.appointment_at >= date '2025-01-01'
        AND s.appointment_at < date '2026-01-01'
    GROUP BY l.truck_id
),

fuel_ranked AS (
    SELECT
        f.truck_id,
        f.gallons,
        f.total_amount,
        ROW_NUMBER() OVER (
            PARTITION BY f.truck_id, f.purchased_at, f.gallons, f.total_amount
            ORDER BY f.fuel_purchase_id
        ) AS rn
    FROM fuel_purchases AS f
    INNER JOIN trucks AS t ON f.truck_id = t.truck_id
    WHERE
        f.purchased_at >= date '2025-01-01'
        AND f.purchased_at < date '2026-01-01'
        AND f.gallons <= t.fuel_capacity_gallons
),

fuel AS (
    SELECT
        truck_id,
        SUM(gallons) AS gallons,
        SUM(total_amount) AS fuel_spend
    FROM fuel_ranked
    WHERE rn = 1
    GROUP BY truck_id
),

per_truck AS (
    SELECT
        t.truck_id,
        t.unit_number,
        t.make,
        t.model_year,
        m.miles,
        f.gallons,
        f.fuel_spend,
        m.miles / NULLIF(f.gallons, 0) AS mpg
    FROM miles AS m
    INNER JOIN fuel AS f ON m.truck_id = f.truck_id
    INNER JOIN trucks AS t ON m.truck_id = t.truck_id
    WHERE m.miles >= 20000
)

SELECT
    truck_id,
    unit_number,
    make,
    model_year,
    miles,
    ROUND(gallons, 1) AS gallons,
    ROUND(mpg, 2) AS mpg,
    ROUND(fuel_spend / miles, 3) AS fuel_cost_per_mile,
    ROUND((100 * PERCENT_RANK() OVER (ORDER BY mpg))::numeric, 1) AS mpg_percentile
FROM per_truck
ORDER BY mpg DESC, truck_id ASC;
