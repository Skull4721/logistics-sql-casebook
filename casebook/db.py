"""Database I/O: build the schema, bulk-load with COPY, run queries."""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg

from casebook.generator import TABLE_ORDER, Dataset, GeneratorConfig, generate

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"
DEFAULT_DSN = "postgresql://casebook:casebook@localhost:5432/logistics_casebook"
SCHEMA = "logistics"


def dsn_from_env() -> str:
    return os.environ.get("DATABASE_URL", DEFAULT_DSN)


@contextmanager
def connect(dsn: str | None = None) -> Iterator[psycopg.Connection]:
    """Connection with search_path pointing at the casebook schema."""
    # autocommit: every unit of work opens its own explicit transaction block
    conn = psycopg.connect(dsn or dsn_from_env(), options=f"-c search_path={SCHEMA},public", autocommit=True)
    try:
        yield conn
    finally:
        conn.close()


@dataclass
class BuildReport:
    row_counts: dict[str, int]
    generate_seconds: float
    load_seconds: float

    @property
    def total_rows(self) -> int:
        return sum(self.row_counts.values())


def load_dataset(conn: psycopg.Connection, dataset: Dataset, *, with_indexes: bool = True) -> None:
    """Drop and recreate the schema, COPY every table, then index and analyze."""
    with conn.transaction():
        conn.execute((SQL_DIR / "schema.sql").read_text(encoding="utf-8"))
        with conn.cursor() as cur:
            for name in TABLE_ORDER:
                table = dataset.tables[name]
                cols = ", ".join(table.columns)
                with cur.copy(f"COPY {name} ({cols}) FROM STDIN") as copy:
                    for row in table.rows:
                        copy.write_row(row)
                # rows were loaded with explicit ids; move the identity sequence past them
                id_col = table.columns[0]
                cur.execute(
                    f"SELECT setval(pg_get_serial_sequence('{SCHEMA}.{name}', '{id_col}'), "
                    f"(SELECT coalesce(max({id_col}), 0) + 1 FROM {name}), false)"
                )
        if with_indexes:
            conn.execute((SQL_DIR / "indexes.sql").read_text(encoding="utf-8"))
    conn.execute("ANALYZE")  # fresh planner statistics after the bulk load


def build(dsn: str | None = None, config: GeneratorConfig | None = None) -> BuildReport:
    t0 = time.perf_counter()
    dataset = generate(config or GeneratorConfig())
    t1 = time.perf_counter()
    with connect(dsn) as conn:
        load_dataset(conn, dataset)
    t2 = time.perf_counter()
    return BuildReport(dataset.row_counts(), round(t1 - t0, 2), round(t2 - t1, 2))


def run_sql(conn: psycopg.Connection, sql: str) -> tuple[list[str], list[tuple[Any, ...]]]:
    """Run one read-only query; returns (column names, rows)."""
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("SET TRANSACTION READ ONLY")
        cur.execute(sql)
        columns = [d.name for d in cur.description or []]
        return columns, cur.fetchall()
