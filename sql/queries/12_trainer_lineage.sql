-- Section: Drivers
-- Question: For every trainer, how many drivers trace their training back to
--   them (directly and through the trainees they trained), and how many of
--   those drivers quit within 180 days of hire?
-- Why it matters: Good trainers produce drivers who stay. Following the full
--   training family tree, not just direct trainees, shows whose methods
--   spread through the fleet and where early attrition clusters.
-- Technique: Recursive CTE that walks drivers.trained_by_driver_id upwards,
--   producing one (ancestor, descendant, generations) row per pair, with a
--   depth guard against accidental cycles.
-- Skills: recursive CTE, self-referencing table, FILTER, STRING_AGG
-- Assumptions: trained_by_driver_id is the trainer on the driver's first
--   on-the-road training. The depth guard (20) is far above any real chain.
--   Early attrition = terminated within 180 days of the hire date.
WITH RECURSIVE chain AS (
    SELECT
        d.trained_by_driver_id AS ancestor_id,
        d.driver_id AS descendant_id,
        1 AS generations
    FROM drivers AS d
    WHERE d.trained_by_driver_id IS NOT NULL

    UNION ALL

    SELECT
        t.trained_by_driver_id AS ancestor_id,
        c.descendant_id,
        c.generations + 1 AS generations
    FROM chain AS c
    INNER JOIN drivers AS t ON c.ancestor_id = t.driver_id
    WHERE t.trained_by_driver_id IS NOT NULL AND c.generations < 20
)

SELECT
    a.driver_id AS trainer_id,
    a.first_name || ' ' || a.last_name AS trainer_name,
    a.hire_date AS trainer_hire_date,
    COUNT(*) FILTER (WHERE c.generations = 1) AS direct_trainees,
    COUNT(*) AS total_descendants,
    MAX(c.generations) AS deepest_generation,
    COUNT(*) FILTER (
        WHERE d.termination_date < d.hire_date + 180
    ) AS descendants_quit_within_180d,
    STRING_AGG(
        d.employee_number, ', ' ORDER BY d.employee_number
    ) FILTER (WHERE c.generations = 1) AS direct_trainee_numbers
FROM chain AS c
INNER JOIN drivers AS a ON c.ancestor_id = a.driver_id
INNER JOIN drivers AS d ON c.descendant_id = d.driver_id
GROUP BY a.driver_id, a.first_name, a.last_name, a.hire_date
ORDER BY total_descendants DESC, a.driver_id ASC;
