Server: PostgreSQL 16.15 (Ubuntu 16.15-0ubuntu0.24.04.1)

| Case | Change | Before (median ms) | After (median ms) | Speed-up | Same result |
|---|---|---:|---:|---:|---|
| Query 21 (rate change impact): index on loads(customer_id) | CREATE INDEX loads_customer_id_idx ON loads (customer_id) | 354.5 | 41.1 | 8.6x | yes |
| Hours between a driver's pickups: correlated subquery rewritten with LAG() | Replace the per-row correlated subqueries with one LAG() window pass | 35,479.1 | 29.8 | 1,191.3x | yes |

Individual runs (ms):
- case1_fk_index_for_lateral: before [361.4, 354.5, 352.0], after [41.1, 40.1, 44.5]
- case2_correlated_subquery_to_lag: before [33,193.9, 35,479.1, 40,683.8], after [28.2, 29.8, 31.1]
