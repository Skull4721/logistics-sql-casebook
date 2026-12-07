"""Performance case study: EXPLAIN (ANALYZE, BUFFERS) before and after a fix.

Each case names a "before" and an "after" SQL file plus optional setup
statements for the "before" run (for example dropping an index). Every
measured run happens inside a transaction that is always rolled back, so the
database is left exactly as it was. Before timing, the two variants are run
for real and their results compared: a rewrite that changes the answer is not
an optimisation.
"""

from __future__ import annotations

import re
import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

import psycopg

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"
_EXEC_RE = re.compile(r"Execution Time: ([0-9.]+) ms")


@dataclass(frozen=True)
class PerfCase:
    key: str
    title: str
    change: str
    before_file: str
    after_file: str
    before_setup: tuple[str, ...] = ()

    def before_sql(self) -> str:
        return strip_sql((SQL_DIR / self.before_file).read_text(encoding="utf-8"))

    def after_sql(self) -> str:
        return strip_sql((SQL_DIR / self.after_file).read_text(encoding="utf-8"))


CASES: tuple[PerfCase, ...] = (
    PerfCase(
        key="case1_fk_index_for_lateral",
        title="Query 21 (rate change impact): index on loads(customer_id)",
        change="CREATE INDEX loads_customer_id_idx ON loads (customer_id)",
        before_file="queries/21_rate_change_impact.sql",
        after_file="queries/21_rate_change_impact.sql",
        before_setup=("DROP INDEX loads_customer_id_idx",),
    ),
    PerfCase(
        key="case2_correlated_subquery_to_lag",
        title="Hours between a driver's pickups: correlated subquery rewritten with LAG()",
        change="Replace the per-row correlated subqueries with one LAG() window pass",
        before_file="perf/case2_before_correlated_subquery.sql",
        after_file="perf/case2_after_window_function.sql",
    ),
)


@dataclass
class Measurement:
    case: PerfCase
    before_ms: list[float]
    after_ms: list[float]
    before_plan: str
    after_plan: str
    results_match: bool

    @property
    def before_median(self) -> float:
        return statistics.median(self.before_ms)

    @property
    def after_median(self) -> float:
        return statistics.median(self.after_ms)

    @property
    def speedup(self) -> float:
        return self.before_median / self.after_median if self.after_median else float("inf")


def strip_sql(sql: str) -> str:
    """Drop full-line comments and the trailing semicolon so EXPLAIN can wrap it."""
    body = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    return body.strip().rstrip(";").strip()


def parse_execution_ms(plan: str) -> float:
    match = _EXEC_RE.search(plan)
    if not match:
        raise ValueError("no 'Execution Time' in plan output (was ANALYZE used?)")
    return float(match.group(1))


def explain(conn: psycopg.Connection, sql: str, setup: Iterable[str] = ()) -> tuple[str, float]:
    """EXPLAIN (ANALYZE, BUFFERS) inside a transaction that is always rolled back."""
    with conn.transaction(force_rollback=True), conn.cursor() as cur:
        for statement in setup:
            cur.execute(statement)
        cur.execute(f"EXPLAIN (ANALYZE, BUFFERS) {sql}")
        plan = "\n".join(row[0] for row in cur.fetchall())
    return plan, parse_execution_ms(plan)


def fetch(conn: psycopg.Connection, sql: str, setup: Iterable[str] = ()) -> list[tuple]:
    with conn.transaction(force_rollback=True), conn.cursor() as cur:
        for statement in setup:
            cur.execute(statement)
        cur.execute(sql)
        return cur.fetchall()


def measure(conn: psycopg.Connection, case: PerfCase, runs: int = 3, warmup: int = 1) -> Measurement:
    if runs < 1:
        raise ValueError("runs must be at least 1")
    before_sql, after_sql = case.before_sql(), case.after_sql()
    same = fetch(conn, before_sql, case.before_setup) == fetch(conn, after_sql)
    for _ in range(warmup):  # warm the buffer cache so both variants start equal
        explain(conn, before_sql, case.before_setup)
        explain(conn, after_sql)
    before_ms, after_ms = [], []
    before_plan = after_plan = ""
    for _ in range(runs):
        before_plan, ms = explain(conn, before_sql, case.before_setup)
        before_ms.append(ms)
        after_plan, ms = explain(conn, after_sql)
        after_ms.append(ms)
    return Measurement(case, before_ms, after_ms, before_plan, after_plan, same)


def summary_markdown(measurements: Sequence[Measurement], server_version: str) -> str:
    lines = [
        f"Server: {server_version}",
        "",
        "| Case | Change | Before (median ms) | After (median ms) | Speed-up | Same result |",
        "|---|---|---:|---:|---:|---|",
    ]
    for m in measurements:
        lines.append(
            f"| {m.case.title} | {m.case.change} | {m.before_median:,.1f} | "
            f"{m.after_median:,.1f} | {m.speedup:,.1f}x | {'yes' if m.results_match else 'NO'} |"
        )
    lines.append("")
    lines.append("Individual runs (ms):")
    for m in measurements:
        before = ", ".join(f"{x:,.1f}" for x in m.before_ms)
        after = ", ".join(f"{x:,.1f}" for x in m.after_ms)
        lines.append(f"- {m.case.key}: before [{before}], after [{after}]")
    return "\n".join(lines)


def run_case_study(
    conn: psycopg.Connection,
    runs: int = 3,
    out_dir: str | Path = "docs/performance",
    cases: Sequence[str] | None = None,
    warmup: int = 1,
) -> str:
    selected = [c for c in CASES if cases is None or c.key in cases]
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    measurements = []
    for case in selected:
        m = measure(conn, case, runs=runs, warmup=warmup)
        (out / f"{case.key}_before.txt").write_text(m.before_plan + "\n", encoding="utf-8")
        (out / f"{case.key}_after.txt").write_text(m.after_plan + "\n", encoding="utf-8")
        measurements.append(m)
    version = conn.execute("SHOW server_version").fetchone()[0]
    summary = summary_markdown(measurements, f"PostgreSQL {version}")
    (out / "summary.md").write_text(summary + "\n", encoding="utf-8")
    return summary
