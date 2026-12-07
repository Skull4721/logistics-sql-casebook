"""Generator: determinism, structural integrity and the planted messiness."""

from __future__ import annotations

import itertools
from collections import Counter
from datetime import date, datetime

import pytest

from casebook import reference as ref
from casebook.generator import TABLE_ORDER, GeneratorConfig, generate


def rows(ds, name):
    t = ds.tables[name]
    return [dict(zip(t.columns, r, strict=True)) for r in t.rows]


def test_same_seed_same_data(dataset):
    again = generate(GeneratorConfig(seed=42))
    for name in TABLE_ORDER:
        assert again.tables[name].rows == dataset.tables[name].rows, name


def test_different_seed_different_data(dataset):
    other = generate(GeneratorConfig(seed=7, scale=0.2))
    assert other.tables["loads"].rows != dataset.tables["loads"].rows


def test_size_is_in_target_range(dataset):
    assert 150_000 <= dataset.total_rows() <= 250_000
    assert set(dataset.row_counts()) == set(TABLE_ORDER)


def test_scale_changes_volume():
    small = generate(GeneratorConfig(seed=1, scale=0.1))
    assert small.total_rows() < 40_000
    assert small.row_counts()["loads"] > 0


@pytest.mark.parametrize(
    "kwargs",
    [{"scale": 0}, {"scale": 11}, {"start": date(2025, 1, 1), "end": date(2024, 1, 1)}],
)
def test_config_validation(kwargs):
    with pytest.raises(ValueError):
        GeneratorConfig(**kwargs)


def test_primary_keys_unique_and_foreign_keys_resolve(dataset):
    ids = {name: {r[0] for r in dataset.tables[name].rows} for name in TABLE_ORDER}
    for name in TABLE_ORDER:
        assert len(ids[name]) == len(dataset.tables[name].rows), name
    for ld in rows(dataset, "loads"):
        assert ld["customer_id"] in ids["customers"]
        assert ld["origin_facility_id"] in ids["facilities"]
        if ld["status"] == "delivered":
            assert ld["driver_id"] in ids["drivers"] and ld["truck_id"] in ids["trucks"]
    assert {s["load_id"] for s in rows(dataset, "stops")} <= ids["loads"]
    assert {p["invoice_id"] for p in rows(dataset, "payments")} <= ids["invoices"]


def test_rate_history_periods_do_not_overlap(dataset):
    by_customer = {}
    for r in rows(dataset, "customer_rate_history"):
        by_customer.setdefault(r["customer_id"], []).append(r)
    assert len(by_customer) == len(dataset.tables["customers"].rows)
    for periods in by_customer.values():
        periods.sort(key=lambda r: r["valid_from"])
        for a, b in itertools.pairwise(periods):
            assert a["valid_to"] == b["valid_from"]
        assert periods[-1]["valid_to"] is None


def test_seasonality_q4_beats_january(dataset):
    months = Counter(s["appointment_at"].month for s in rows(dataset, "stops") if s["stop_sequence"] == 1)
    assert months[11] > months[1] * 1.2


def test_planted_defects_are_present(dataset):
    truth = dataset.truth
    for key in (
        "unbilled_load_ids",
        "stale_rate_load_ids",
        "double_paid_invoice_ids",
        "pay_on_cancelled_load_ids",
        "missing_delivery_time_stop_ids",
        "departed_before_arrived_stop_ids",
        "duplicate_fuel_ids",
        "gallons_typo_fuel_ids",
        "suspicious_fuel_ids",
    ):
        assert truth[key], key
    stops = {s["stop_id"]: s for s in rows(dataset, "stops")}
    for sid in truth["departed_before_arrived_stop_ids"]:
        assert stops[sid]["departed_at"] < stops[sid]["arrived_at"]
    for sid in truth["missing_delivery_time_stop_ids"]:
        assert stops[sid]["arrived_at"] is None


def test_late_payments_exist(dataset):
    invoices = {i["invoice_id"]: i for i in rows(dataset, "invoices")}
    late = sum(p["payment_date"] > invoices[p["invoice_id"]]["due_date"] for p in rows(dataset, "payments"))
    assert late > 1000


def test_driver_pay_periods_end_saturday(dataset):
    assert all(p["pay_period_end"].isoweekday() == 6 for p in rows(dataset, "driver_pay"))


def test_reference_helpers():
    assert ref.haversine_miles(0, 0, 0, 0) == 0
    dallas_houston = ref.road_miles(32.7767, -96.7970, 29.7604, -95.3698)
    assert 250 < dallas_houston < 300
    assert ref.next_saturday(date(2025, 1, 6)) == date(2025, 1, 11)
    assert ref.next_saturday(date(2025, 1, 11)) == date(2025, 1, 11)
    assert ref.round_up_to_hour(datetime(2025, 1, 1, 8, 0)) == datetime(2025, 1, 1, 8, 0)
    assert ref.round_up_to_hour(datetime(2025, 1, 1, 8, 1)) == datetime(2025, 1, 1, 9, 0)
    assert ref.business_hours(datetime(2025, 1, 1, 3)) == datetime(2025, 1, 1, 6)
    assert ref.business_hours(datetime(2025, 1, 1, 23)) == datetime(2025, 1, 2, 6)
    assert ref.business_hours(datetime(2025, 1, 1, 12)) == datetime(2025, 1, 1, 12)
    assert ref.planned_transit_hours(1040) == pytest.approx(1040 / 47 + 20)
    assert 3.0 < ref.diesel_base_price(date(2025, 6, 1)) < 4.5
