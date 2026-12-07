# Logistics SQL Casebook

A PostgreSQL database for a fictional 90-truck carrier, with 33 business questions answered in SQL and tested.

[![CI](https://github.com/Skull4721/logistics-sql-casebook/actions/workflows/ci.yml/badge.svg)](https://github.com/Skull4721/logistics-sql-casebook/actions/workflows/ci.yml)

Data analyst and analytics engineer interviews are mostly SQL. This repo is the "show me" part. It has:

- **A trucking schema** with 14 tables, plus keys, check constraints, an exclusion constraint and indexes.
- **A seeded generator** that makes two years of data (about 195,000 rows; generating and loading took under 15 seconds in the sandbox). The mess is planted on purpose and recorded.
- **33 query files.** Each one opens with a header: the business question, why it matters, the technique and the assumptions.
- **71 pytest tests** that run on a real Postgres. They build the database, run every query and check each result. The check is either an independent pandas calculation or an invariant (totals that reconcile, percentages in range, counts that match the planted defects).
- **A performance case study** with real `EXPLAIN (ANALYZE, BUFFERS)` timings from before and after the fix.

I drove trucks for a living before moving into IT, so the questions are the ones a dispatcher, fleet manager or carrier controller asks: deadhead, detention, on-time %, fuel card fraud, slow-paying shippers, billing at last year's rate.

## Contents

- [Quick start](#quick-start)
- [Question catalog](#question-catalog)
- [Schema](#schema)
- [The data](#the-data)
- [How the queries are tested](#how-the-queries-are-tested)
- [Performance case study](#performance-case-study)
- [Sample results](#sample-results)
- [Running on Windows](#running-on-windows)
- [Design decisions and trade-offs](#design-decisions-and-trade-offs)
- [Limitations](#limitations)
- [Ideas for later](#ideas-for-later)

## Quick start

Mac / Linux, with Docker:

```bash
git clone https://github.com/Skull4721/logistics-sql-casebook.git
cd logistics-sql-casebook
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
docker compose up -d --wait          # Postgres 16 on localhost:5432
cp .env.example .env && export $(grep -v '^#' .env | xargs)

make build                           # generate + COPY + index + ANALYZE
make run Q=24                        # AR aging report
make run Q=20 FORMAT=markdown        # contract rate audit as a markdown table
make test                            # 71 tests against the test database
```

The Docker credentials (`casebook` / `casebook`) are local demo values only.

Without `make`, the CLI looks like this:

```bash
python -m casebook build --seed 42 --scale 1.0
python -m casebook list
python -m casebook run 9 --format csv --limit 0 > streaks.csv
python -m casebook perf --runs 3
```

Any Postgres 14+ works; the scripts don't depend on Docker. You can also open a `.sql` file in psql, DBeaver or pgAdmin and run it after `SET search_path = logistics;`.

## Question catalog

Each file is self-contained. The skills column tells a reviewer where to look. If you only have time for five files, try 09 (gaps-and-islands), 20 (SCD2 as-of join), 22 (cohort retention), 27 (leave-one-out z-scores) and 25 (running totals for partial payments).

| # | Question | SQL skills shown | File |
|---|---|---|---|
| 01 | How many loads did we move each month, how does that compare with the same month last year, and how seasonal is the business? | CTE, LAG, named WINDOW, window aggregate | [`01_monthly_load_volume_yoy.sql`](sql/queries/01_monthly_load_volume_yoy.sql) |
| 02 | What is the 4-week moving average of weekly loads, and which weeks fell more than 15% below the trend of the four weeks before them? | window frame (ROWS BETWEEN), moving average, LAG, CASE | [`02_weekly_loads_moving_average.sql`](sql/queries/02_weekly_loads_moving_average.sql) |
| 03 | How do monthly loads and revenue split across dry van, reefer and flatbed equipment? | pivot with FILTER, conditional aggregation, CTE | [`03_loads_pivot_by_trailer_type.sql`](sql/queries/03_loads_pivot_by_trailer_type.sql) |
| 04 | What is our on-time delivery percentage for each customer, and how many deliveries are missing an arrival time? | FILTER, NULL handling, HAVING, CTE | [`04_on_time_delivery_by_customer.sql`](sql/queries/04_on_time_delivery_by_customer.sql) |
| 05 | How long does the first delivery leg take, by distance band, at the median and at the 90th percentile? | PERCENTILE_CONT, PERCENTILE_DISC, CASE, EXTRACT(EPOCH) | [`05_transit_time_percentiles.sql`](sql/queries/05_transit_time_percentiles.sql) |
| 06 | Which facilities keep our drivers waiting the longest, and how often does a visit cross the two-hour free time that triggers detention? | PERCENTILE_CONT, FILTER, RANK, EXTRACT(EPOCH) | [`06_facility_dwell_detention.sql`](sql/queries/06_facility_dwell_detention.sql) |
| 07 | What share of each driver's miles in 2025 were driven empty (deadhead), and how does each driver compare with the fleet? | window aggregate, NTILE, CTE, HAVING | [`07_deadhead_by_driver.sql`](sql/queries/07_deadhead_by_driver.sql) |
| 08 | In 2025, on what share of the days each driver was employed did they actually work a load? | GENERATE_SERIES, LATERAL, date arithmetic, LEFT JOIN, COALESCE | [`08_driver_utilization.sql`](sql/queries/08_driver_utilization.sql) |
| 09 | What is each driver's longest run of consecutive working days, and who has gone more than 14 days without a day off? | gaps-and-islands, ROW_NUMBER, GENERATE_SERIES, LATERAL, window aggregate | [`09_consecutive_driving_days.sql`](sql/queries/09_consecutive_driving_days.sql) |
| 10 | How long do drivers sit between finishing one load and starting the next (median and P90), and how often is the gap a 34-hour reset or home time? | LEAD, PERCENTILE_CONT, FILTER, GREATEST | [`10_driver_idle_time_between_loads.sql`](sql/queries/10_driver_idle_time_between_loads.sql) |
| 11 | Who are the top three revenue-producing drivers at each terminal in 2025, and what share of their terminal's revenue did each produce? | DENSE_RANK, PARTITION BY, window aggregate, CTE | [`11_driver_revenue_rank_by_terminal.sql`](sql/queries/11_driver_revenue_rank_by_terminal.sql) |
| 12 | For every trainer, how many drivers trace their training back to them (directly and through the trainees they trained), and how many of those drivers quit within 180 days of hire? | recursive CTE, self-referencing table, FILTER, STRING_AGG | [`12_trainer_lineage.sql`](sql/queries/12_trainer_lineage.sql) |
| 13 | What does weekly gross pay look like at the 10th, 25th, 50th, 75th and 90th percentile, by driver tenure? | PERCENTILE_CONT, AGE, CASE banding, CTE | [`13_driver_weekly_pay_percentiles.sql`](sql/queries/13_driver_weekly_pay_percentiles.sql) |
| 14 | For drivers hired in each quarter of the data window, how many left within 90 and 180 days, and what was fleet headcount at each quarter end? | calendar spine with GENERATE_SERIES, LEFT JOIN, scalar subquery, FILTER | [`14_driver_retention_by_hire_quarter.sql`](sql/queries/14_driver_retention_by_hire_quarter.sql) |
| 15 | What is revenue per total mile and per loaded mile each month? | CTE, pre-aggregation to avoid join fan-out, FILTER, NULLIF | [`15_revenue_per_mile_monthly.sql`](sql/queries/15_revenue_per_mile_monthly.sql) |
| 16 | How does year-to-date invoiced revenue at each month end compare with the same point last year? | running total, window frame, ROW_NUMBER, LAG | [`16_running_revenue_ytd.sql`](sql/queries/16_running_revenue_ytd.sql) |
| 17 | Which origin-to-destination city lanes earned the most revenue, and what share of total revenue do the top 15 lanes carry? | RANK, window aggregate, running total, self-join on a dimension | [`17_top_lanes.sql`](sql/queries/17_top_lanes.sql) |
| 18 | Which customers make up 80% of 2025 revenue (an ABC / Pareto classification)? | running total, cumulative share, CASE, ROW_NUMBER | [`18_customer_revenue_pareto.sql`](sql/queries/18_customer_revenue_pareto.sql) |
| 19 | After driver pay and fuel, which customers are the most and least profitable per load in 2025? | multi-step CTE pipeline, ROW_NUMBER dedup, cost allocation, RANK | [`19_load_margin_by_customer.sql`](sql/queries/19_load_margin_by_customer.sql) |
| 20 | Which invoices billed a linehaul rate different from the contract rate in effect on the pickup date, and how much revenue did that cost? | SCD type 2, as-of join, range predicate, LAG, half-open intervals | [`20_contract_rate_audit.sql`](sql/queries/20_contract_rate_audit.sql) |
| 21 | When a customer's contract rate changed, how did their weekly load volume change in the 90 days after versus the 90 days before? | LATERAL join, LAG, FILTER, SCD type 2, GROUPING SETS | [`21_rate_change_impact.sql`](sql/queries/21_rate_change_impact.sql) |
| 22 | Of the customers who first shipped with us in a given month, what share were still shipping 1, 2, 3, 6 and 12 months later? | cohort analysis, AGE, COUNT DISTINCT with FILTER, CASE | [`22_customer_cohort_retention.sql`](sql/queries/22_customer_cohort_retention.sql) |
| 23 | Which active customers have gone quiet: their time since the last load is well beyond their own normal gap between loads? | LAG, PERCENTILE_CONT, date arithmetic, CTE | [`23_customer_churn_risk.sql`](sql/queries/23_customer_churn_risk.sql) |
| 24 | As of 2025-12-31, how much does each customer owe us, split into current, 1-30, 31-60, 61-90 and 90+ days past due, with a grand total? | pivot with FILTER, ROLLUP, GROUPING, as-of date logic, LEFT JOIN | [`24_ar_aging_buckets.sql`](sql/queries/24_ar_aging_buckets.sql) |
| 25 | How many days does each customer take to pay in full, how late is that against their terms, and how often do they pay late? | running total, window PARTITION BY, PERCENTILE_CONT, FILTER, HAVING | [`25_customer_payment_behavior.sql`](sql/queries/25_customer_payment_behavior.sql) |
| 26 | What fuel economy (miles per gallon) and fuel cost per mile did each truck achieve in 2025, and where does it rank in the fleet? | ROW_NUMBER dedup, PERCENT_RANK, CTE, NULLIF | [`26_fuel_efficiency_by_truck.sql`](sql/queries/26_fuel_efficiency_by_truck.sql) |
| 27 | Which fuel purchases are statistical outliers for the truck that made them (\|z\| >= 3 on gallons)? | z-score, window aggregates, leave-one-out statistics, ROW_NUMBER dedup | [`27_fuel_anomaly_zscores.sql`](sql/queries/27_fuel_anomaly_zscores.sql) |
| 28 | How do maintenance cost per mile, unplanned repair share and downtime change as trucks age? | FULL OUTER JOIN, CASE banding, FILTER, COALESCE, CTE | [`28_maintenance_cost_by_truck_age.sql`](sql/queries/28_maintenance_cost_by_truck_age.sql) |
| 29 | What is the mean and median time between unplanned breakdowns, by truck make? | LAG, PERCENTILE_CONT, PARTITION BY, FILTER | [`29_mean_time_between_failures.sql`](sql/queries/29_mean_time_between_failures.sql) |
| 30 | Which fuel transactions are duplicate postings of the same purchase, and how much spend do they overstate? | ROW_NUMBER dedup, FIRST_VALUE, natural vs surrogate keys | [`30_dq_duplicate_fuel_transactions.sql`](sql/queries/30_dq_duplicate_fuel_transactions.sql) |
| 31 | Are there orphaned or unreconciled records across the load, billing, payroll and fuel tables? | anti-join, NOT EXISTS, UNION ALL, ARRAY_AGG, reconciliation | [`31_dq_orphans_and_reconciliation.sql`](sql/queries/31_dq_orphans_and_reconciliation.sql) |
| 32 | Which records contain values that cannot be true: time running backwards, more fuel than the tanks hold, amounts that do not add up, or missing delivery times? | data validation rules, UNION ALL, VALUES, ARRAY_AGG, LEFT JOIN | [`32_dq_impossible_values.sql`](sql/queries/32_dq_impossible_values.sql) |
| 33 | By month, how much did raw fuel spend differ from cleaned fuel spend after removing duplicate postings and impossible rows? | ROW_NUMBER dedup, FILTER, running total, data reconciliation | [`33_dq_fuel_spend_overstatement.sql`](sql/queries/33_dq_fuel_spend_overstatement.sql) |

The table is generated with `python -m casebook catalog`, so it can't drift from the file headers. A test fails if any header is missing a required field.

## Schema

```mermaid
erDiagram
    customers ||--o{ facilities : "owns shipper sites"
    customers ||--o{ customer_rate_history : "contract rates (SCD2)"
    customers ||--o{ loads : tenders
    customers ||--o{ invoices : "is billed"
    facilities ||--o{ loads : "origin / destination"
    facilities ||--o{ stops : "visited at"
    facilities ||--o{ drivers : "home terminal"
    drivers ||--o{ drivers : "trained by"
    drivers ||--o{ loads : hauls
    drivers ||--o{ driver_pay : "is paid"
    drivers ||--o{ fuel_purchases : "buys fuel"
    trucks ||--o{ loads : pulls
    trucks ||--o{ fuel_purchases : fuels
    trucks ||--o{ maintenance_events : "is serviced"
    trailers ||--o{ loads : carries
    loads ||--|{ stops : "pickup + deliveries"
    loads ||--o| invoices : "billed once"
    loads ||--o{ driver_pay : "pays on"
    invoices ||--|{ invoice_lines : contains
    invoices ||--o{ payments : "settled by"

    customer_rate_history {
        int customer_id FK
        numeric rate_per_mile
        date valid_from
        date valid_to "exclusive, NULL = current"
    }
    loads {
        int load_id PK
        text status "delivered | cancelled"
        numeric loaded_miles
        numeric empty_miles "deadhead"
    }
    stops {
        int load_id FK
        smallint stop_sequence
        timestamp appointment_at
        timestamp arrived_at "nullable: app check-in"
        timestamp departed_at
    }
```

How the pieces fit:

```mermaid
flowchart LR
    G["generator.py<br/>seeded simulation<br/>+ truth of planted defects"] -->|rows| L["db.py<br/>schema.sql → COPY → indexes.sql → ANALYZE"]
    L --> PG[(PostgreSQL<br/>schema logistics)]
    Q["sql/queries/NN_*.sql<br/>header + query"] --> C["catalog.py"]
    C --> CLI["python -m casebook run N"]
    CLI --> PG
    G -->|same rows, in memory| T["pytest<br/>pandas re-computation + invariants"]
    PG --> T
    P["perf.py<br/>EXPLAIN (ANALYZE, BUFFERS)<br/>in rolled-back transactions"] --> PG
```

Constraint highlights ([`sql/schema.sql`](sql/schema.sql)):

- `customer_rate_history` has an `EXCLUDE USING gist (customer_id WITH =, daterange(valid_from, valid_to) WITH &&)` constraint, so the database itself rules out overlapping contract periods for a customer.
- A delivered load must have a driver, truck and trailer (`CHECK (status = 'cancelled' OR (...))`).
- `invoice_lines.amount` is a stored generated column, so a line total can't disagree with quantity × unit price.
- Pay periods must end on a Saturday, and a safety bonus is the only pay line allowed without a load.
- Some rules are left out of the constraints on purpose: a driver app sending departure before arrival, or a fuel card double-posting. Rejecting those rows would lose real records, so they're loaded and then caught by the data-quality queries (30–33).

## The data

[`casebook/generator.py`](casebook/generator.py) simulates the business instead of drawing random rows:

- **Customers** onboard and churn over time. Each one has shipper sites, a trailer type, payment terms and a payment habit. Most pay on time, some run 10–40 days late, and a few rarely pay.
- **Drivers** are hired and leave over time, with heavy early attrition. Trainers are senior drivers, and that self-reference is what the recursive CTE walks. Each driver gets a truck from a pool, and new trucks are bought when the pool runs out.
- **Each driver is simulated hour by hour.** They wait for freight (shorter waits in Q4, longer in January), deadhead to the nearest of a few offered pickups, and dwell at docks (some docks are slow). They drive at 46–54 mph with a 10-hour break per ~560 miles, fuel every 850–1,400 miles and go home every 9–16 days.
- **Contract rates** change at an April review, a July 1 renewal and occasional renegotiations. The generator also models price elasticity: after an increase, a customer tenders less freight.
- **Billing, payments and pay** come from the simulated loads: linehaul, fuel surcharge, detention after 2 free hours, lumper fees, short pays, mileage pay and detention pay.

Planted mess, each recorded in `Dataset.truth` so tests can check that the SQL finds exactly these rows:

| Defect | Count (seed 42) | Caught by |
|---|---:|---|
| Delivered loads never invoiced | 101 | 31 |
| Invoices billed at the previous contract rate | 166 | 20 |
| Invoices paid twice | 6 | 31 |
| Mileage paid on cancelled loads | 8 | 31 |
| Delivery stops with no arrival time | 674 | 04, 32 |
| Stops where departure is before arrival | 12 | 32 |
| Duplicate fuel card postings | 164 | 30, 33 |
| Fuel gallons keyed 10x too high | 6 | 32 |
| Extra 75–110 gallon fills (possible card misuse) | 20 | 27 |

The same `--seed` always produces the same rows (a test checks this). `--scale` changes the volume.

## How the queries are tested

[`tests/test_queries.py`](tests/test_queries.py) holds one check per query file, and `test_every_query_has_a_check` fails if a new `.sql` file shows up without one. The session fixture builds the schema in a scratch database from the seed-42 generator. Each check then does one or more of these:

- **Recompute the metric in pandas** from the generator's in-memory rows, not from the database: on-time %, transit percentiles, deadhead %, the longest streak per driver, the descendant counts in the training tree, MTBF, MPG, the leave-one-out z-scores, days to pay with partial payments, and the churn-risk list.
- **Match the planted defects exactly**: the rate audit returns exactly the stale-rate loads, and the duplicate check returns exactly the duplicate ids.
- **Check invariants**: aging buckets add up to each row's total and the per-customer rows add up to the ROLLUP row; pivot columns add up to the total; cumulative Pareto share ends at 100; revenue − pay − fuel = contribution; percentages stay between 0 and 100; NULLs show up where data can't be observed yet (recent cohorts).

Other tests cover the generator's integrity and determinism, the catalog parser, the CLI, constraint enforcement (overlapping rate periods, a delivered load with no driver, and more), read-only query execution, and the perf harness. That last test checks that dropping the index in the "before" run is rolled back.

```text
71 passed — coverage 99% (casebook package), measured locally
```

If Postgres can't be reached, the database tests are skipped, so the pure tests still run anywhere. CI sets `CASEBOOK_REQUIRE_DB=1`, which turns a skip into a failure.

## Performance case study

`python -m casebook perf` runs each case's before and after versions inside transactions that are always rolled back. It first checks that both versions return the same rows. It does one warm-up pass, then 3 timed runs each, and saves the full plans to [`docs/performance/`](docs/performance/).

**Hardware context:** a small shared cloud sandbox with 2 vCPUs (Intel Xeon @ 2.10 GHz), 7 GB RAM and PostgreSQL 16.15 at default settings. Other jobs were running on the same machine, so expect different absolute numbers on your hardware. The ratios are what matter.

| Case | Change | Before (median of 3) | After (median of 3) | Speed-up | Same result |
|---|---|---:|---:|---:|---|
| 1. Query 21, rate change impact | add index `loads (customer_id)` | 354.5 ms | 41.1 ms | 8.6x | yes |
| 2. Hours between a driver's pickups | rewrite correlated subqueries as `LAG()` | 35,479.1 ms | 29.8 ms | about 1,190x | yes |

Individual runs (ms). Case 1 before: 361.4, 354.5, 352.0; after: 41.1, 40.1, 44.5. Case 2 before: 33,193.9, 35,479.1, 40,683.8; after: 28.2, 29.8, 31.1.

**Case 1: a missing foreign-key index under a LATERAL join.** [Query 21](sql/queries/21_rate_change_impact.sql) runs a `LATERAL` subquery once per qualifying rate change (217 times in the plan), and each run needs one customer's loads. Postgres doesn't index foreign keys automatically. Without the index, the plan reads all of `loads` on every iteration:

```text
before: Seq Scan on loads l          (actual time=0.256..1.401 rows=93 loops=217)
        Buffers: shared hit=134910
after:  Bitmap Index Scan on loads_customer_id_idx (actual time=0.004..0.004 rows=94 loops=217)
        Buffers: shared hit=71154
```

Lesson: index the foreign key you join from the parent side, especially under a nested loop or LATERAL join. The index stays in [`sql/indexes.sql`](sql/indexes.sql).

**Case 2: a correlated subquery rewritten as a window function.** The first version ([before](sql/perf/case2_before_correlated_subquery.sql)) finds each load's previous pickup with a `MAX()` subquery, plus an `EXISTS`, for every one of 11,033 rows. The plan shows the subquery running 11,033 times, each with its own hash join over `stops`, for 7.08 million buffer hits. The [after](sql/perf/case2_after_window_function.sql) version sorts each driver's pickups once and reads the previous row with `LAG()`: one `WindowAgg` and 806 buffer hits. No index makes up for the per-row re-scan; the fix is the rewrite. The CTE also moved the 2025 filter outside the window, so a driver's first 2025 load still sees their last 2024 load. That's why both versions give the same answer, and the harness checks it.

## Sample results

Seed 42, `scale=1.0`. Run `python -m casebook run N --format markdown` to reproduce them.

**21 — volume after a rate change** (the generator's price elasticity shows up):

| direction | rate_changes | avg_rate_change_pct | loads_before | loads_after | volume_change_pct |
|---|---|---|---|---|---|
| decrease | 30 | -2.9 | 454 | 510 | 12.3 |
| increase | 69 | 4.5 | 2173 | 1823 | -16.1 |
| all changes | 99 | 2.2 | 2627 | 2333 | -11.2 |

**28 — maintenance by truck age:**

| age_band | truck_years | miles | cost_per_1000_miles | unplanned_cost_pct | breakdowns_per_truck_year | downtime_hours_per_truck_year |
|---|---|---|---|---|---|---|
| 0-1 years | 29 | 2498219 | 40.29 | 16 | 0.62 | 32.3 |
| 2-3 years | 38 | 4277946 | 61.57 | 43.2 | 1.45 | 58 |
| 4-5 years | 31 | 3733934 | 60.80 | 42.4 | 1.71 | 64.1 |
| 6+ years | 39 | 4843960 | 77.15 | 53.6 | 3.18 | 80.9 |

**24 — AR aging as of 2025-12-31** (first rows; the ROLLUP total is first):

| customer | open_invoices | current_amt | past_due_1_30 | past_due_31_60 | past_due_61_90 | past_due_over_90 | total_open |
|---|---|---|---|---|---|---|---|
| ALL CUSTOMERS | 2359 | 2356840.15 | 524611.39 | 68551.80 | 26835.22 | 231699.82 | 3208538.38 |
| Riverbend Plastics Group | 317 | 354416.36 | 97458.73 | 389.35 | 459.87 | 4591.39 | 457315.70 |
| Willow Manufacturing LLC | 61 | 4773 | 7571.55 | 16801.78 | 19000.38 | 111789.20 | 159935.91 |

**31 — reconciliation checks:**

| check_name | failing_records | sample_ids |
|---|---|---|
| delivered load without invoice | 101 | [1, 399, 408, 438, 760, 835, 1551, 1598, 1643, 1820] |
| driver paid on a cancelled load | 8 | [5468, 6278, 14669, 15154, 15835, 17200, 21628, 26043] |
| invoice paid more than its total | 6 | [134, 4165, 4717, 4929, 13928, 18350] |
| fuel bought by a driver outside employment dates | 0 |  |
| invoice customer differs from load customer | 0 |  |
| invoice without lines | 0 |  |
| load without stops | 0 |  |

**20 — contract rate audit:** 166 invoices were billed at the previous contract rate, under-billing $7,431.93 in total. The top three:

| invoice_number | customer_name | pickup_date | billed_rate | contract_rate | contract_valid_from | revenue_difference |
|---|---|---|---|---|---|---|
| INV-503448 | Riverbend Plastics Group | 2024-06-08 | 2.309 | 2.465 | 2024-04-01 | 221.43 |
| INV-519188 | Northgate Plastics LLC | 2025-12-25 | 3.392 | 3.607 | 2025-11-02 | 210.06 |
| INV-502562 | Bluestem Logistics Partners Corp. | 2024-05-01 | 2.447 | 2.656 | 2024-04-01 | 206.66 |

## Running on Windows

You need Python 3.11+ ([python.org](https://www.python.org/downloads/); tick "Add python.exe to PATH") and either Docker Desktop or a local PostgreSQL install.

**Option A: Docker Desktop**

```powershell
git clone https://github.com/Skull4721/logistics-sql-casebook.git
cd logistics-sql-casebook
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
docker compose up -d --wait
.\scripts\casebook.ps1 build
.\scripts\casebook.ps1 run 24
.\scripts\casebook.ps1 run 20 -Format markdown
.\scripts\casebook.ps1 test
```

If PowerShell blocks the script, run `Set-ExecutionPolicy -Scope Process Bypass` in that window first.

**Option B: local PostgreSQL install** (the EDB installer from postgresql.org, version 14 or newer). Open "SQL Shell (psql)" as the `postgres` user and run:

```sql
CREATE ROLE casebook LOGIN PASSWORD 'casebook';
CREATE DATABASE logistics_casebook OWNER casebook;
CREATE DATABASE logistics_casebook_test OWNER casebook;
```

Then use the same commands as option A, minus `docker compose`. If you picked other credentials, set them first:

```powershell
$env:DATABASE_URL = "postgresql://casebook:casebook@localhost:5432/logistics_casebook"
$env:TEST_DATABASE_URL = "postgresql://casebook:casebook@localhost:5432/logistics_casebook_test"
```

The schema uses `btree_gist` for the exclusion constraint. It ships with the standard installers and the Docker image, and the build runs `CREATE EXTENSION IF NOT EXISTS btree_gist`. That needs a role allowed to create extensions, which is the database owner on PostgreSQL 13+, since btree_gist is a trusted extension.

## Tech stack

| Area | Tools |
|---|---|
| Database | PostgreSQL |
| Language | SQL, Python 3.11+ (psycopg 3) |
| Data | Synthetic trucking data generator |
| Performance | EXPLAIN ANALYZE comparisons with and without indexes |
| Tooling | Docker Compose, Makefile, PowerShell helper |
| Quality | pytest (query results checked against the generator's known data), Ruff |
| CI | GitHub Actions with a real PostgreSQL service |

## Project layout

```text
sql/schema.sql              Database schema
sql/queries/                The answered business questions, one SQL file each
sql/indexes.sql, sql/perf/  Indexes and performance experiments
casebook/                   Python tooling: data generator, query runner, performance reports
docs/performance/           Saved query plans and timings
tests/                      pytest suite that checks query results against the generated data
```

## What CI checks

Every push and pull request runs [GitHub Actions](.github/workflows/ci.yml):

- **Lint**: ruff; sqlfluff (postgres dialect)
- **Test**: pytest (builds the database from the seeded generator, runs every query); CLI smoke test

## Design decisions and trade-offs

- **SQL in plain `.sql` files, not Python strings.** A reviewer can open a file and read it, and any client can run it. Python only discovers, runs and tests the files.
- **Pre-aggregate before joining.** Revenue is rolled up to one row per load before it meets loads or stops. This avoids the classic fan-out bug where joining invoice lines and payments together double-counts money.
- **Half-open intervals for the SCD2.** `valid_to` is exclusive, and `NULL` means the period is still current. The as-of join is `pickup >= valid_from AND (valid_to IS NULL OR pickup < valid_to)`, and the exclusion constraint makes "exactly one match" a database guarantee.
- **Report dirty data instead of rejecting it.** Constraints enforce structure. Plausibility rules live in queries 30–33, and the metrics state how they treat bad rows (for example, transit and dwell drop stops where time runs backwards, and on-time % reports missing check-ins as their own column).
- **Leave-one-out z-scores.** A 1,800-gallon typo would inflate its own truck's standard deviation and hide the smaller, real outliers. So each purchase is scored against the truck's other purchases, impossible values go to the data-quality report, and the test checks that every flag is a planted suspicious fill.
- **Fixed as-of dates** (`2025-12-31`) instead of `CURRENT_DATE`, so results are reproducible and tests are stable. Each query states its as-of date in the header.
- **COPY, then indexes, then ANALYZE.** It loads faster than inserting into indexed tables, and the planner has statistics before the first query.
- **Read-only execution.** `casebook run` wraps every query in `SET TRANSACTION READ ONLY`, so a casebook file can't change data by accident (a test checks this).
- **sqlfluff is configured, not silenced.** Rule ST06 (column order in SELECT) is off because it fights readable select lists. `month`, `day` and `cost` are allowed as identifiers because they're non-reserved in PostgreSQL and are the clearest names. Everything else passes, DDL included.

## Limitations

- The data is synthetic. Distances are great-circle × 1.18, not routed miles. Hours-of-service rules are simplified to a 10-hour break every ~560 miles. Fuel prices come from a smooth model, not real index data.
- Contribution margin (query 19) only subtracts driver pay and fuel. Insurance, truck payments, maintenance and overhead aren't allocated, so the margin % is much higher than a carrier's real operating ratio.
- Cohort sizes (query 22) are small, with fewer than 15 new customers per month, so individual cohort percentages are noisy.
- Revenue is recognized on the invoice date. That's a simplification of real revenue-recognition rules.
- The performance numbers come from one small shared sandbox. They show the size of each improvement, not how this would perform on production hardware.

## Ideas for later

- A dbt project that turns the queries into staged and mart models, with dbt tests in place of some of the pandas checks.
- A `--snapshot-date` parameter, so the as-of queries can be re-run for any month end.
- Partitioning `stops` and `fuel_purchases` by month at a larger `--scale`, with a third performance case on partition pruning.
- A small dashboard (Metabase or Superset via Docker Compose) on top of the same database.

## License

MIT — see [LICENSE](LICENSE). All company, facility and person names are invented.
