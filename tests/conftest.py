"""Shared fixtures.

The database tests build a real Postgres schema from the generator (seed 42),
then compare every query against either an independent pandas computation over
the generator's in-memory rows or a set of invariants.

Connection: TEST_DATABASE_URL, falling back to DATABASE_URL. The build DROPS and
recreates the `logistics` schema in that database, so point it at a scratch
database. If Postgres is unreachable the database tests are skipped, unless
CASEBOOK_REQUIRE_DB=1 (set in CI) turns that into a failure.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal
from functools import cache

import pandas as pd
import psycopg
import pytest

from casebook import catalog, db
from casebook.generator import Dataset, GeneratorConfig, generate


def _dsn() -> str:
    return os.environ.get("TEST_DATABASE_URL") or db.dsn_from_env()


@pytest.fixture(scope="session")
def dataset() -> Dataset:
    return generate(GeneratorConfig(seed=42))


@pytest.fixture(scope="session")
def test_dsn() -> str:
    dsn = _dsn()
    try:
        psycopg.connect(dsn, connect_timeout=5).close()
    except psycopg.OperationalError as exc:
        if os.environ.get("CASEBOOK_REQUIRE_DB") == "1":
            raise
        pytest.skip(f"Postgres not reachable ({exc.__class__.__name__}); set TEST_DATABASE_URL")
    return dsn


@pytest.fixture(scope="session")
def conn(test_dsn: str, dataset: Dataset):
    with db.connect(test_dsn) as connection:
        db.load_dataset(connection, dataset)
        yield connection


def to_frame(columns: list[str], rows: list[tuple]) -> pd.DataFrame:
    """Result rows as a DataFrame with Decimals turned into floats."""
    converted = [tuple(float(v) if isinstance(v, Decimal) else v for v in r) for r in rows]
    return pd.DataFrame(converted, columns=columns)


@pytest.fixture(scope="session")
def run(conn) -> Callable[[str], pd.DataFrame]:
    queries = catalog.load_queries()

    @cache
    def _run(key: str) -> pd.DataFrame:
        query = catalog.find_query(queries, key)
        columns, rows = db.run_sql(conn, query.sql)
        return to_frame(columns, rows)

    return _run


class Facts:
    """Independent pandas versions of the building blocks the SQL uses."""

    def __init__(self, ds: Dataset) -> None:
        self.ds = ds
        self.t = {name: pd.DataFrame(tbl.rows, columns=list(tbl.columns)) for name, tbl in ds.tables.items()}
        stops = self.t["stops"].copy()
        for col in ("appointment_at", "arrived_at", "departed_at"):
            stops[col] = pd.to_datetime(stops[col])
        self.stops = stops
        loads = self.t["loads"].copy()
        pickup = stops[stops.stop_sequence == 1][["load_id", "appointment_at"]]
        loads = loads.merge(pickup.rename(columns={"appointment_at": "pickup_at"}), on="load_id")
        loads["month"] = loads.pickup_at.dt.to_period("M").dt.to_timestamp()
        self.loads = loads
        self.delivered = loads[loads.status == "delivered"].copy()

        lines = self.t["invoice_lines"].copy()
        # exact numeric rounding (half away from zero), like Postgres round(numeric, 2)
        lines["amount"] = [
            float((Decimal(str(q)) * Decimal(str(u))).quantize(Decimal("0.01"), ROUND_HALF_UP))
            for q, u in zip(lines.quantity, lines.unit_price, strict=True)
        ]
        self.lines = lines
        inv = self.t["invoices"].copy()
        totals = lines.groupby("invoice_id").amount.sum().rename("total")
        self.invoices = inv.merge(totals, left_on="invoice_id", right_index=True)
        self.load_revenue = self.invoices.set_index("load_id").total

        fuel = self.t["fuel_purchases"].copy()
        fuel["purchased_at"] = pd.to_datetime(fuel.purchased_at)
        self.fuel = fuel
        self.trucks = self.t["trucks"]
        self.drivers = self.t["drivers"]

    def working_days(self) -> pd.DataFrame:
        """(driver_id, day) pairs a delivered load was in progress, as in queries 08/09."""
        s = self.stops.merge(self.delivered[["load_id", "driver_id"]], on="load_id")
        s["start"] = s.arrived_at.fillna(s.appointment_at)
        s["finish"] = s.departed_at.fillna(s.appointment_at)
        spans = (
            s.groupby(["load_id", "driver_id"])
            .agg(start=("start", "min"), finish=("finish", "max"))
            .reset_index()
        )
        pairs = set()
        for row in spans.itertuples():
            for day in pd.date_range(row.start.normalize(), row.finish.normalize(), freq="D"):
                pairs.add((row.driver_id, day.date()))
        return pd.DataFrame(sorted(pairs), columns=["driver_id", "day"])

    def load_spans(self) -> pd.DataFrame:
        s = self.stops.merge(self.delivered[["load_id", "driver_id"]], on="load_id")
        s["start"] = s.arrived_at.fillna(s.appointment_at)
        s["finish"] = s.departed_at.fillna(s.appointment_at)
        return (
            s.groupby(["load_id", "driver_id"])
            .agg(start=("start", "min"), finish=("finish", "max"))
            .reset_index()
        )

    def dedup_fuel(self) -> pd.DataFrame:
        f = self.fuel.sort_values("fuel_purchase_id")
        return f[~f.duplicated(subset=["truck_id", "purchased_at", "gallons", "total_amount"])]


@pytest.fixture(scope="session")
def facts(dataset: Dataset) -> Facts:
    return Facts(dataset)
