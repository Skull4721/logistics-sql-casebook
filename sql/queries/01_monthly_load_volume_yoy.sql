-- Section: Operations
-- Question: How many loads did we move each month, how does that compare with
--   the same month last year, and how seasonal is the business?
-- Why it matters: Volume is the first number an operations leader looks at.
--   Year-over-year growth removes seasonality; the seasonality index shows when
--   to add seated trucks or lean on brokers.
-- Technique: CTE to aggregate by month, LAG(…, 12) over a named WINDOW for the
--   same month last year, AVG() OVER (PARTITION BY year) for a seasonality index.
-- Skills: CTE, LAG, named WINDOW, window aggregate
-- Assumptions: A load belongs to the month of its pickup appointment. Only
--   delivered loads count. LAG(…, 12) is safe because every month has loads; a
--   sparse series would need a calendar spine or a self-join on month - 1 year.
WITH monthly AS (
    SELECT
        DATE_TRUNC('month', s.appointment_at)::date AS month,
        COUNT(*) AS loads
    FROM loads AS l
    INNER JOIN stops AS s
        ON l.load_id = s.load_id AND s.stop_sequence = 1
    WHERE l.status = 'delivered'
    GROUP BY month
)

SELECT
    month,
    loads,
    LAG(loads, 12) OVER w AS loads_same_month_last_year,
    ROUND(
        100.0 * (loads - LAG(loads, 12) OVER w) / NULLIF(LAG(loads, 12) OVER w, 0), 1
    ) AS yoy_growth_pct,
    ROUND(
        100.0 * loads / AVG(loads) OVER (PARTITION BY EXTRACT(YEAR FROM month)), 1
    ) AS seasonality_index
FROM monthly
WINDOW w AS (ORDER BY month)
ORDER BY month;
