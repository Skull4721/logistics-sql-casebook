-- Section: Revenue
-- Question: Which origin-to-destination city lanes earned the most revenue, and
--   what share of total revenue do the top 15 lanes carry?
-- Why it matters: Lanes are how freight is priced and bid. The top lanes are
--   where to seek dedicated contracts and where a lost bid would hurt most.
-- Technique: Pre-aggregate revenue per load, join facilities twice (origin and
--   destination), RANK() for ordering and SUM() OVER () for share of total
--   and a running cumulative share.
-- Skills: RANK, window aggregate, running total, self-join on a dimension
-- Assumptions: A lane is origin city to final destination city (multi-stop
--   loads count under their last drop). Revenue is all invoice lines. Ties in
--   revenue share a rank.
WITH load_revenue AS (
    SELECT
        i.load_id,
        SUM(il.amount) AS revenue
    FROM invoices AS i
    INNER JOIN invoice_lines AS il ON i.invoice_id = il.invoice_id
    GROUP BY i.load_id
),

lanes AS (
    SELECT
        o.city || ', ' || o.state AS origin,
        de.city || ', ' || de.state AS destination,
        COUNT(*) AS loads,
        SUM(r.revenue) AS revenue,
        SUM(l.loaded_miles) AS loaded_miles
    FROM loads AS l
    INNER JOIN load_revenue AS r ON l.load_id = r.load_id
    INNER JOIN facilities AS o ON l.origin_facility_id = o.facility_id
    INNER JOIN facilities AS de ON l.destination_facility_id = de.facility_id
    GROUP BY origin, destination
),

ranked AS (
    SELECT
        origin,
        destination,
        loads,
        revenue,
        loaded_miles,
        RANK() OVER (ORDER BY revenue DESC) AS revenue_rank,
        100.0 * revenue / SUM(revenue) OVER () AS share_pct,
        100.0
        * SUM(revenue) OVER (ORDER BY revenue DESC, origin ASC, destination ASC ROWS UNBOUNDED PRECEDING)
        / SUM(revenue) OVER () AS cumulative_share_pct
    FROM lanes
)

SELECT
    revenue_rank,
    origin,
    destination,
    loads,
    ROUND(revenue, 2) AS revenue,
    ROUND(revenue / loaded_miles, 3) AS revenue_per_loaded_mile,
    ROUND(share_pct, 2) AS share_of_revenue_pct,
    ROUND(cumulative_share_pct, 2) AS cumulative_share_pct
FROM ranked
WHERE revenue_rank <= 15
ORDER BY revenue_rank, origin, destination;
