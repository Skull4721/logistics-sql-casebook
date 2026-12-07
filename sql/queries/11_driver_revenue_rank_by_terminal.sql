-- Section: Drivers
-- Question: Who are the top three revenue-producing drivers at each terminal in
--   2025, and what share of their terminal's revenue did each produce?
-- Why it matters: Terminal managers recognise top performers and pair them with
--   new drivers as trainers. Share of terminal revenue shows how dependent a
--   terminal is on a few people.
-- Technique: DENSE_RANK() partitioned by terminal, SUM() OVER (PARTITION BY)
--   for the terminal total, filter on the rank in an outer query.
-- Skills: DENSE_RANK, PARTITION BY, window aggregate, CTE
-- Assumptions: Revenue is the invoiced amount of loads picked up in 2025 and
--   credited to the driver who hauled them. DENSE_RANK keeps ties, so a
--   terminal can show more than three rows.
WITH load_revenue AS (
    SELECT
        i.load_id,
        SUM(il.amount) AS revenue
    FROM invoices AS i
    INNER JOIN invoice_lines AS il ON i.invoice_id = il.invoice_id
    GROUP BY i.load_id
),

driver_revenue AS (
    SELECT
        l.driver_id,
        COUNT(*) AS loads,
        SUM(r.revenue) AS revenue
    FROM loads AS l
    INNER JOIN load_revenue AS r ON l.load_id = r.load_id
    INNER JOIN stops AS s
        ON l.load_id = s.load_id AND s.stop_sequence = 1
    WHERE s.appointment_at >= date '2025-01-01' AND s.appointment_at < date '2026-01-01'
    GROUP BY l.driver_id
),

ranked AS (
    SELECT
        t.city AS terminal,
        d.driver_id,
        dr.loads,
        dr.revenue,
        d.first_name || ' ' || d.last_name AS driver_name,
        DENSE_RANK() OVER (PARTITION BY t.facility_id ORDER BY dr.revenue DESC) AS terminal_rank,
        100.0 * dr.revenue / SUM(dr.revenue) OVER (PARTITION BY t.facility_id) AS share_pct
    FROM driver_revenue AS dr
    INNER JOIN drivers AS d ON dr.driver_id = d.driver_id
    INNER JOIN facilities AS t ON d.home_terminal_id = t.facility_id
)

SELECT
    terminal,
    terminal_rank,
    driver_id,
    driver_name,
    loads,
    ROUND(revenue, 2) AS revenue,
    ROUND(share_pct, 1) AS share_of_terminal_pct
FROM ranked
WHERE terminal_rank <= 3
ORDER BY terminal, terminal_rank, driver_id;
