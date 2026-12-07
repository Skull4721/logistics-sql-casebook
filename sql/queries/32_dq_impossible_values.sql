-- Section: Data quality
-- Question: Which records contain values that cannot be true: time running
--   backwards, more fuel than the tanks hold, amounts that do not add up, or
--   missing delivery times?
-- Why it matters: The schema enforces structure, but source systems (driver
--   apps, fuel card feeds) still send impossible values. Rejecting them would
--   lose records, so they are loaded and flagged. Every metric built on stop
--   times or fuel depends on this list being short.
-- Technique: UNION ALL of rule checks against a VALUES list of expected checks
--   (so a check with zero failures still shows), with ARRAY_AGG sample ids and
--   a percentage of the population each rule applies to.
-- Skills: data validation rules, UNION ALL, VALUES, ARRAY_AGG, LEFT JOIN
-- Assumptions: "Total does not match" allows a 5 cent rounding tolerance.
--   Missing delivery times are reported as a count against all delivery stops
--   of delivered loads; the other rules are hard failures.
WITH checks AS (
    SELECT
        'stop departed before it arrived' AS check_name,
        s.stop_id AS record_id
    FROM stops AS s
    WHERE s.departed_at < s.arrived_at

    UNION ALL

    SELECT
        'delivery arrival before pickup departure' AS check_name,
        d.stop_id AS record_id
    FROM stops AS d
    INNER JOIN stops AS p
        ON d.load_id = p.load_id AND p.stop_sequence = 1
    WHERE d.stop_type = 'delivery' AND d.arrived_at < p.departed_at

    UNION ALL

    SELECT
        'fuel gallons exceed tank capacity' AS check_name,
        f.fuel_purchase_id AS record_id
    FROM fuel_purchases AS f
    INNER JOIN trucks AS t ON f.truck_id = t.truck_id
    WHERE f.gallons > t.fuel_capacity_gallons

    UNION ALL

    SELECT
        'fuel total differs from gallons x price' AS check_name,
        f.fuel_purchase_id AS record_id
    FROM fuel_purchases AS f
    WHERE ABS(f.total_amount - f.gallons * f.price_per_gallon) > 0.05

    UNION ALL

    SELECT
        'delivered stop missing arrival time' AS check_name,
        s.stop_id AS record_id
    FROM stops AS s
    INNER JOIN loads AS l ON s.load_id = l.load_id
    WHERE
        l.status = 'delivered'
        AND s.stop_type = 'delivery'
        AND s.arrived_at IS NULL

    UNION ALL

    SELECT
        'load hauled by driver not yet hired' AS check_name,
        l.load_id AS record_id
    FROM loads AS l
    INNER JOIN drivers AS d ON l.driver_id = d.driver_id
    WHERE l.tendered_at < d.hire_date - 7
),

check_list (check_name, population) AS (
    VALUES
        ('stop departed before it arrived', 'stops'),
        ('delivery arrival before pickup departure', 'stops'),
        ('fuel gallons exceed tank capacity', 'fuel_purchases'),
        ('fuel total differs from gallons x price', 'fuel_purchases'),
        ('delivered stop missing arrival time', 'stops'),
        ('load hauled by driver not yet hired', 'loads')
),

populations AS (
    SELECT
        'stops' AS population,
        COUNT(*) AS population_rows
    FROM stops
    UNION ALL
    SELECT
        'fuel_purchases' AS population,
        COUNT(*) AS population_rows
    FROM fuel_purchases
    UNION ALL
    SELECT
        'loads' AS population,
        COUNT(*) AS population_rows
    FROM loads
)

SELECT
    cl.check_name,
    cl.population,
    COUNT(c.record_id) AS failing_records,
    ROUND(100.0 * COUNT(c.record_id) / p.population_rows, 3) AS pct_of_population,
    (ARRAY_AGG(c.record_id ORDER BY c.record_id) FILTER (WHERE c.record_id IS NOT NULL))[1:10]
        AS sample_ids
FROM check_list AS cl
INNER JOIN populations AS p ON cl.population = p.population
LEFT JOIN checks AS c ON cl.check_name = c.check_name
GROUP BY cl.check_name, cl.population, p.population_rows
ORDER BY failing_records DESC, cl.check_name ASC;
