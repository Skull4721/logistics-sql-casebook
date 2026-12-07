"""Every query file runs against a real Postgres build and is checked.

Each check either recomputes the metric independently in pandas from the
generator's rows (not from the database) or asserts invariants that must hold
(totals reconcile, percentages in range, counts match planted defects).
`test_every_query_has_a_check` fails if a new .sql file is added without one.
"""

from __future__ import annotations

import itertools
import math
from collections import defaultdict
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from casebook import catalog

CHECKS = {}


def check(name: str):
    def register(fn):
        CHECKS[name] = fn
        return fn

    return register


def approx(a, b, tol=0.051):
    return abs(float(a) - float(b)) <= tol


def pct_in_range(series: pd.Series) -> bool:
    s = series.dropna()
    return bool(((s >= 0) & (s <= 100)).all())


# ----------------------------------------------------------------- operations


@check("01_monthly_load_volume_yoy")
def _01(df, f):
    expected = f.delivered.groupby("month").size()
    assert df.loads.sum() == len(f.delivered)
    assert list(df.loads) == list(expected.values)
    assert df.loads_same_month_last_year.iloc[:12].isna().all()
    assert df.loads_same_month_last_year.iloc[12:].tolist() == df.loads.iloc[:12].tolist()
    df = df.assign(year=pd.to_datetime(df.month).dt.year)
    for _, g in df.groupby("year"):
        assert approx(g.seasonality_index.mean(), 100, 0.1)


@check("02_weekly_loads_moving_average")
def _02(df, f):
    assert df.loads.sum() == len(f.delivered)
    loads = df.loads.tolist()
    for i in range(len(loads)):
        window = loads[max(0, i - 3) : i + 1]
        assert approx(df.moving_avg_4wk.iloc[i], sum(window) / len(window))
    assert df.below_trend.iloc[:4].isna().all()
    flagged = df[df.below_trend == True]  # noqa: E712 - nullable column
    assert (flagged.loads < 0.85 * flagged.trailing_avg_4wk + 0.1).all()


@check("03_loads_pivot_by_trailer_type")
def _03(df, f):
    assert (df.total_loads == df.dry_van_loads + df.reefer_loads + df.flatbed_loads).all()
    assert df.total_loads.sum() == len(f.delivered)
    expected = f.delivered.load_id.map(f.load_revenue).fillna(0).sum()
    assert approx(df.total_revenue.sum(), expected, 1.0)
    parts = df.dry_van_revenue.fillna(0) + df.reefer_revenue.fillna(0) + df.flatbed_revenue.fillna(0)
    assert ((parts - df.total_revenue).abs() < 0.05).all()
    assert pct_in_range(df.reefer_revenue_share_pct)


@check("04_on_time_delivery_by_customer")
def _04(df, f):
    s = f.stops[f.stops.stop_type == "delivery"].merge(f.delivered[["load_id", "customer_id"]], on="load_id")
    s["on_time"] = s.arrived_at <= s.appointment_at + pd.Timedelta(minutes=30)
    g = s.groupby("customer_id").agg(
        stops=("load_id", "size"), measured=("arrived_at", "count"), on_time=("on_time", "sum")
    )
    g = g[g.stops >= 100]
    assert set(df.customer_id) == set(g.index)
    for row in df.itertuples():
        e = g.loc[row.customer_id]
        assert row.delivery_stops == e.stops
        assert approx(row.on_time_pct, 100 * e.on_time / e.measured)
    assert pct_in_range(df.on_time_pct)
    assert list(df.on_time_pct) == sorted(df.on_time_pct)


@check("05_transit_time_percentiles")
def _05(df, f):
    stop_counts = f.stops.groupby("load_id").size()
    single = f.delivered[f.delivered.load_id.map(stop_counts) == 2]
    p = f.stops[f.stops.stop_sequence == 1].set_index("load_id").departed_at
    d = f.stops[f.stops.stop_sequence == 2].set_index("load_id").arrived_at
    x = single.assign(dep=single.load_id.map(p), arr=single.load_id.map(d))
    x = x[x.arr > x.dep]
    x["hours"] = (x.arr - x.dep).dt.total_seconds() / 3600
    x["band"] = pd.cut(
        x.loaded_miles,
        [0, 250, 500, 1000, 1e9],
        right=False,
        labels=["1: under 250 mi", "2: 250-499 mi", "3: 500-999 mi", "4: 1000+ mi"],
    )
    for row in df.itertuples():
        h = x[x.band == row.distance_band].hours
        assert row.loads == len(h)
        assert approx(row.p50_hours, h.quantile(0.5))
        assert approx(row.p90_hours, h.quantile(0.9))
        assert row.p50_hours <= row.p90_hours


@check("06_facility_dwell_detention")
def _06(df, f):
    assert 0 < len(df) <= 20
    assert (df.p50_dwell_hours <= df.p90_dwell_hours).all()
    assert pct_in_range(df.pct_visits_over_2h)
    assert list(df.p90_rank) == sorted(df.p90_rank)
    s = f.stops.merge(f.delivered[["load_id"]], on="load_id")
    s = s[s.arrived_at.notna() & (s.departed_at >= s.arrived_at)]
    top = df.iloc[0]
    dwell = (
        s[s.facility_id == top.facility_id].departed_at - s[s.facility_id == top.facility_id].arrived_at
    ).dt.total_seconds() / 3600
    assert len(dwell) == top.visits
    assert approx(top.p90_dwell_hours, round(dwell.quantile(0.9), 2), 0.006)


@check("07_deadhead_by_driver")
def _07(df, f):
    x = f.delivered[(f.delivered.pickup_at >= "2025-01-01") & (f.delivered.pickup_at < "2026-01-01")]
    g = x.groupby("driver_id").agg(
        n=("load_id", "size"), empty=("empty_miles", "sum"), loaded=("loaded_miles", "sum")
    )
    g = g[g.n >= 20]
    assert set(df.driver_id) == set(g.index)
    for row in df.itertuples():
        e = g.loc[row.driver_id]
        assert approx(row.deadhead_pct, 100 * e["empty"] / (e["empty"] + e["loaded"]))
    fleet = 100 * g["empty"].sum() / (g["empty"].sum() + g["loaded"].sum())
    assert approx(df.fleet_deadhead_pct.iloc[0], fleet)
    assert set(df.deadhead_quartile) == {1, 2, 3, 4}


@check("08_driver_utilization")
def _08(df, f):
    wd = f.working_days()
    assert (df.working_days <= df.available_days).all()
    assert pct_in_range(df.utilization_pct)
    for row in df.itertuples():
        days = wd[(wd.driver_id == row.driver_id) & (wd.day >= row.from_day) & (wd.day <= row.to_day)]
        assert row.working_days == len(days)


@check("09_consecutive_driving_days")
def _09(df, f):
    wd = f.working_days()
    expected = {}
    for driver_id, g in wd.groupby("driver_id"):
        days = sorted(g.day)
        best, run = 1, 1
        for a, b in itertools.pairwise(days):
            run = run + 1 if b - a == timedelta(days=1) else 1
            best = max(best, run)
        expected[driver_id] = best
    got = dict(zip(df.driver_id, df.longest_streak_days, strict=True))
    assert got == expected
    assert (
        (pd.to_datetime(df.streak_end) - pd.to_datetime(df.streak_start)).dt.days + 1
        == df.longest_streak_days
    ).all()


@check("10_driver_idle_time_between_loads")
def _10(df, f):
    spans = f.load_spans().sort_values(["driver_id", "start", "load_id"])
    spans["next_start"] = spans.groupby("driver_id").start.shift(-1)
    spans = spans.dropna(subset=["next_start"])
    spans["idle"] = ((spans.next_start - spans.finish).dt.total_seconds() / 3600).clip(lower=0)
    for row in df.itertuples():
        idle = spans[spans.driver_id == row.driver_id].idle
        assert row.gaps == len(idle)
        assert approx(row.median_idle_hours, float(np.percentile(idle, 50)))
        assert approx(row.p90_idle_hours, float(np.percentile(idle, 90)))
        assert row.gaps_34h_or_more == (idle >= 34).sum()


@check("11_driver_revenue_rank_by_terminal")
def _11(df, f):
    assert df.terminal.nunique() == 5
    assert (df.terminal_rank <= 3).all()
    assert pct_in_range(df.share_of_terminal_pct)
    x = f.loads[(f.loads.pickup_at >= "2025-01-01") & (f.loads.pickup_at < "2026-01-01")]
    x = x[x.load_id.isin(f.load_revenue.index)]
    rev = x.assign(r=x.load_id.map(f.load_revenue)).groupby("driver_id").r.sum()
    for row in df.itertuples():
        assert approx(row.revenue, round(rev[row.driver_id], 2), 0.02)


@check("12_trainer_lineage")
def _12(df, f):
    parent = dict(zip(f.drivers.driver_id, f.drivers.trained_by_driver_id, strict=True))
    total, direct, deepest = defaultdict(int), defaultdict(int), defaultdict(int)
    for first_trainer in parent.values():
        node, gen = first_trainer, 1
        while node is not None and not (isinstance(node, float) and math.isnan(node)):
            node = int(node)
            total[node] += 1
            direct[node] += gen == 1
            deepest[node] = max(deepest[node], gen)
            node, gen = parent[node], gen + 1
    assert set(df.trainer_id) == set(total)
    for row in df.itertuples():
        assert row.total_descendants == total[row.trainer_id]
        assert row.direct_trainees == direct[row.trainer_id]
        assert row.deepest_generation == deepest[row.trainer_id]
    assert df.deepest_generation.max() >= 2  # the recursion actually recursed


@check("13_driver_weekly_pay_percentiles")
def _13(df, f):
    pay = f.t["driver_pay"]
    assert df.driver_weeks.sum() == len(pay.groupby(["driver_id", "pay_period_end"]))
    for row in df.itertuples():
        assert row.p10 <= row.p25 <= row.p50 <= row.p75 <= row.p90
    assert len(df) == 4


@check("14_driver_retention_by_hire_quarter")
def _14(df, f):
    d = f.drivers
    hired = d[(d.hire_date >= date(2024, 1, 1)) & (d.hire_date <= date(2025, 12, 31))]
    assert df.hires.sum() == len(hired)
    assert len(df) == 8
    for row in df.itertuples():
        q_end = (pd.Timestamp(row.quarter_start) + pd.DateOffset(months=3) - pd.Timedelta(days=1)).date()
        active = d[
            (d.hire_date <= q_end)
            & (d.termination_date.isna() | d.termination_date.map(lambda t, q=q_end: t is not None and t > q))
        ]
        assert row.headcount_at_quarter_end == len(active)
        assert row.left_within_90d <= row.hires
    assert pd.isna(df.left_within_180d.iloc[-1])  # recent cohort not observable yet


# ----------------------------------------------------------------- revenue


@check("15_revenue_per_mile_monthly")
def _15(df, f):
    x = f.loads[f.loads.load_id.isin(f.load_revenue.index)].copy()
    x["revenue"] = x.load_id.map(f.load_revenue)
    x["total_miles"] = x.loaded_miles + x.empty_miles
    g = x.groupby("month").agg(revenue=("revenue", "sum"), miles=("total_miles", "sum"))
    assert len(df) == len(g)
    for row, (_, e) in zip(df.itertuples(), g.iterrows(), strict=True):
        assert approx(row.revenue_per_total_mile, round(e.revenue / e.miles, 3), 0.0011)
    assert (df.revenue_per_loaded_mile > df.revenue_per_total_mile).all()


@check("16_running_revenue_ytd")
def _16(df, f):
    inv = f.invoices.assign(year=pd.to_datetime(f.invoices.invoice_date).dt.year)
    by_year = inv.groupby("year").total.sum()
    df = df.assign(year=pd.to_datetime(df.month).dt.year)
    for year, g in df.groupby("year"):
        assert g.ytd_revenue.is_monotonic_increasing
        assert approx(g.ytd_revenue.iloc[-1], by_year[year], 0.05)
    assert df.prior_year_ytd_revenue.iloc[:12].isna().all()
    assert approx(df.prior_year_ytd_revenue.iloc[23], df.ytd_revenue.iloc[11])


@check("17_top_lanes")
def _17(df, f):
    assert len(df) >= 15
    assert df.revenue.is_monotonic_decreasing
    assert df.cumulative_share_pct.is_monotonic_increasing
    fac = f.t["facilities"].set_index("facility_id")
    x = f.loads[f.loads.load_id.isin(f.load_revenue.index)].copy()
    x["revenue"] = x.load_id.map(f.load_revenue)
    x["origin"] = x.origin_facility_id.map(fac.city + ", " + fac.state)
    x["destination"] = x.destination_facility_id.map(fac.city + ", " + fac.state)
    lanes = x.groupby(["origin", "destination"]).revenue.sum().sort_values(ascending=False)
    top = df.iloc[0]
    assert (top.origin, top.destination) == lanes.index[0]
    assert approx(top.revenue, lanes.iloc[0], 0.05)
    assert approx(top.share_of_revenue_pct, round(100 * lanes.iloc[0] / lanes.sum(), 2), 0.006)


@check("18_customer_revenue_pareto")
def _18(df, f):
    d = pd.to_datetime(f.invoices.invoice_date)
    expected = f.invoices[(d >= "2025-01-01") & (d < "2026-01-01")].total.sum()
    assert approx(df.revenue.sum(), expected, 1.0)
    assert approx(df.cumulative_share_pct.iloc[-1], 100, 0.01)
    assert df.cumulative_share_pct.is_monotonic_increasing
    classes = "".join(df.abc_class)
    assert classes == "".join(sorted(classes))  # A..., B..., C...
    assert set(classes) == {"A", "B", "C"}


@check("19_load_margin_by_customer")
def _19(df, f):
    assert (df.loads >= 30).all()
    recon = df.revenue - df.driver_pay - df.fuel_cost - df.contribution
    assert (recon.abs() < 0.05).all()
    assert (df.contribution_margin_pct < 100).all()
    assert list(df.margin_rank) == sorted(df.margin_rank)
    x = f.delivered[(f.delivered.pickup_at >= "2025-01-01") & (f.delivered.pickup_at < "2026-01-01")]
    x = x[x.load_id.isin(f.load_revenue.index)]
    rev = x.assign(r=x.load_id.map(f.load_revenue)).groupby("customer_id").r.sum()
    pay = f.t["driver_pay"].dropna(subset=["load_id"]).groupby("load_id").amount.sum()
    paid = x.assign(p=x.load_id.map(pay).fillna(0)).groupby("customer_id").p.sum()
    for row in df.itertuples():
        assert approx(row.revenue, rev[row.customer_id], 0.05)
        assert approx(row.driver_pay, paid[row.customer_id], 0.05)


@check("20_contract_rate_audit")
def _20(df, f):
    truth = set(f.ds.truth["stale_rate_load_ids"])
    assert truth, "generator should plant stale-rate invoices"
    assert set(df.load_id) == truth
    assert df.billed_at_previous_rate.all()
    assert ((df.revenue_difference > 0) == (df.contract_rate > df.billed_rate)).all()


@check("21_rate_change_impact")
def _21(df, f):
    assert list(df.direction) == ["decrease", "increase", "all changes"]
    parts, total = df.iloc[:2], df.iloc[2]
    assert parts.rate_changes.sum() == total.rate_changes
    assert parts.loads_before.sum() == total.loads_before
    assert parts.loads_after.sum() == total.loads_after
    inc, dec = df.set_index("direction").loc["increase"], df.set_index("direction").loc["decrease"]
    assert inc.avg_rate_change_pct > 0 > dec.avg_rate_change_pct
    # the generator models price elasticity, so increases must lose volume relative to cuts
    assert inc.volume_change_pct < dec.volume_change_pct


@check("22_customer_cohort_retention")
def _22(df, f):
    cust = f.t["customers"]
    new = set(cust[cust.onboarded_date >= date(2024, 1, 1)].customer_id)
    shipped = set(f.delivered.customer_id)
    assert df.cohort_size.sum() == len(new & shipped)
    for col in ("month_1_pct", "month_2_pct", "month_3_pct", "month_6_pct", "month_12_pct"):
        assert pct_in_range(df[col])
    last = df.iloc[-1]
    assert pd.isna(last.month_1_pct)  # December 2025 cohort has no month 1 yet
    assert df.month_12_pct.notna().sum() == 12  # cohorts Jan-Dec 2024


@check("23_customer_churn_risk")
def _23(df, f):
    as_of = pd.Timestamp("2025-12-31")
    x = f.delivered.assign(day=f.delivered.pickup_at.dt.normalize()).sort_values(["customer_id", "day"])
    x["gap"] = x.groupby("customer_id").day.diff().dt.days
    expected = set()
    for cid, g in x.groupby("customer_id"):
        if len(g) < 10:
            continue
        silence = (as_of - g.day.max()).days
        p90 = g.gap.dropna().quantile(0.9)
        if silence > 2 * p90 and silence > 14:
            expected.add(cid)
    assert set(df.customer_id) == expected
    assert (df.days_since_last_pickup > 14).all()


# ----------------------------------------------------------------- finance


@check("24_ar_aging_buckets")
def _24(df, f):
    assert df.customer.iloc[0] == "ALL CUSTOMERS"
    total_row, rows = df.iloc[0], df.iloc[1:]
    buckets = ["current_amt", "past_due_1_30", "past_due_31_60", "past_due_61_90", "past_due_over_90"]
    for col in [*buckets, "total_open", "open_invoices"]:
        assert approx(rows[col].sum(), total_row[col], 0.05)
    assert ((df[buckets].sum(axis=1) - df.total_open).abs() < 0.05).all()
    paid = f.t["payments"].groupby("invoice_id").amount.sum()
    inv = f.invoices.assign(paid=f.invoices.invoice_id.map(paid).fillna(0))
    inv["balance"] = (inv.total - inv.paid).round(2)
    open_ = inv[inv.balance > 0]
    assert approx(total_row.total_open, open_.balance.sum(), 0.05)
    assert total_row.open_invoices == len(open_)


@check("25_customer_payment_behavior")
def _25(df, f):
    assert pct_in_range(df.pct_paid_late)
    assert (df.settled_invoices >= 25).all()
    pays = f.t["payments"].sort_values(["invoice_id", "payment_date", "payment_id"]).copy()
    pays["cum"] = pays.groupby("invoice_id").amount.cumsum()
    pays = pays.merge(f.invoices[["invoice_id", "total", "invoice_date", "customer_id"]], on="invoice_id")
    settled = (
        pays[pays.cum >= pays.total - 1e-9]
        .groupby("invoice_id")
        .agg(
            settled=("payment_date", "min"),
            invoice_date=("invoice_date", "first"),
            customer_id=("customer_id", "first"),
        )
    )
    settled["days"] = [(s - i).days for s, i in zip(settled.settled, settled.invoice_date, strict=True)]
    g = settled.groupby("customer_id").days.agg(["size", "mean"])
    for row in df.itertuples():
        assert row.settled_invoices == g.loc[row.customer_id, "size"]
        assert approx(row.avg_days_to_pay, g.loc[row.customer_id, "mean"])


# ----------------------------------------------------------------- fleet


@check("26_fuel_efficiency_by_truck")
def _26(df, f):
    assert df.mpg.between(4, 10).all()
    assert pct_in_range(df.mpg_percentile)
    x = f.delivered[(f.delivered.pickup_at >= "2025-01-01") & (f.delivered.pickup_at < "2026-01-01")]
    miles = x.assign(m=x.loaded_miles + x.empty_miles).groupby("truck_id").m.sum()
    fuel = f.dedup_fuel().merge(f.trucks[["truck_id", "fuel_capacity_gallons"]], on="truck_id")
    fuel = fuel[
        (fuel.purchased_at >= "2025-01-01")
        & (fuel.purchased_at < "2026-01-01")
        & (fuel.gallons <= fuel.fuel_capacity_gallons)
    ]
    gallons = fuel.groupby("truck_id").gallons.sum()
    for row in df.itertuples():
        assert approx(row.mpg, round(miles[row.truck_id] / gallons[row.truck_id], 2), 0.006)


@check("27_fuel_anomaly_zscores")
def _27(df, f):
    fuel = f.dedup_fuel().merge(f.trucks[["truck_id", "fuel_capacity_gallons"]], on="truck_id")
    fuel = fuel[fuel.gallons <= fuel.fuel_capacity_gallons]
    flagged = set()
    for _, g in fuel.groupby("truck_id"):
        if len(g) < 20:
            continue
        vals = g.gallons.to_numpy()
        for pos, (idx, x) in enumerate(zip(g.fuel_purchase_id, vals, strict=True)):
            others = np.delete(vals, pos)  # leave-one-out, as in the SQL
            z = (x - others.mean()) / others.std(ddof=1)
            if abs(z) >= 3:
                flagged.add(idx)
    assert set(df.fuel_purchase_id) == flagged
    suspicious = set(f.ds.truth["suspicious_fuel_ids"])
    assert flagged <= suspicious, "every flag should be a planted suspicious fill"
    assert len(flagged) >= len(suspicious) * 0.3
    assert (df.z_score.abs() >= 3).all()


@check("28_maintenance_cost_by_truck_age")
def _28(df, f):
    assert list(df.age_band) == sorted(df.age_band)
    assert (df.cost_per_1000_miles > 0).all()
    assert pct_in_range(df.unplanned_cost_pct)
    x = f.delivered.assign(
        yr=f.delivered.pickup_at.dt.year, m=f.delivered.loaded_miles + f.delivered.empty_miles
    )
    ty = x.groupby(["truck_id", "yr"]).m.sum()
    assert df.truck_years.sum() == (ty >= 10000).sum()


@check("29_mean_time_between_failures")
def _29(df, f):
    m = f.t["maintenance_events"]
    m = m[m.is_unplanned].merge(f.trucks[["truck_id", "make"]], on="truck_id")
    m = m.sort_values(["truck_id", "event_date", "maintenance_event_id"])
    m["gap"] = m.groupby("truck_id").event_date.diff().map(lambda d: d.days if pd.notna(d) else np.nan)
    g = m.groupby("make").agg(failures=("truck_id", "size"), intervals=("gap", "count"), mtbf=("gap", "mean"))
    for row in df.itertuples():
        e = g.loc[row.make]
        assert row.failures == e.failures and row.intervals == e.intervals
        assert approx(row.mtbf_days, e.mtbf)
    assert (df.intervals <= df.failures).all()


# ----------------------------------------------------------------- data quality


@check("30_dq_duplicate_fuel_transactions")
def _30(df, f):
    assert set(df.duplicate_fuel_purchase_id) == set(f.ds.truth["duplicate_fuel_ids"])
    assert (df.kept_fuel_purchase_id < df.duplicate_fuel_purchase_id).all()
    assert approx(df.total_overstated_spend.iloc[0], df.total_amount.sum(), 0.01)


@check("31_dq_orphans_and_reconciliation")
def _31(df, f):
    got = dict(zip(df.check_name, df.failing_records, strict=True))
    truth = f.ds.truth
    assert got["delivered load without invoice"] == len(truth["unbilled_load_ids"])
    assert got["invoice paid more than its total"] == len(truth["double_paid_invoice_ids"])
    assert got["driver paid on a cancelled load"] == len(truth["pay_on_cancelled_load_ids"])
    for name in (
        "invoice without lines",
        "load without stops",
        "invoice customer differs from load customer",
        "fuel bought by a driver outside employment dates",
    ):
        assert got[name] == 0, name
    row = df.set_index("check_name").loc["invoice paid more than its total"]
    assert list(row.sample_ids) == sorted(truth["double_paid_invoice_ids"])


@check("32_dq_impossible_values")
def _32(df, f):
    got = df.set_index("check_name")
    truth = f.ds.truth
    assert got.loc["stop departed before it arrived"].failing_records == len(
        truth["departed_before_arrived_stop_ids"]
    )
    assert (
        list(got.loc["stop departed before it arrived"].sample_ids)
        == sorted(truth["departed_before_arrived_stop_ids"])[:10]
    )
    assert got.loc["fuel gallons exceed tank capacity"].failing_records == len(truth["gallons_typo_fuel_ids"])
    assert got.loc["fuel total differs from gallons x price"].failing_records == len(
        truth["gallons_typo_fuel_ids"]
    )
    assert got.loc["delivered stop missing arrival time"].failing_records == len(
        truth["missing_delivery_time_stop_ids"]
    )
    assert got.loc["delivery arrival before pickup departure"].failing_records == 0
    assert got.loc["load hauled by driver not yet hired"].failing_records == 0
    assert pct_in_range(df.pct_of_population)


@check("33_dq_fuel_spend_overstatement")
def _33(df, f):
    dup_ids = set(f.ds.truth["duplicate_fuel_ids"])
    assert df.duplicate_transactions.sum() == len(dup_ids)
    assert df.raw_transactions.sum() == len(f.fuel)
    dup_spend = f.fuel[f.fuel.fuel_purchase_id.isin(dup_ids)].total_amount.sum()
    assert approx(df.overstated_spend.sum(), dup_spend, 0.05)
    assert approx(df.cumulative_overstated_spend.iloc[-1], dup_spend, 0.05)
    assert (df.overstated_spend >= 0).all()


# ----------------------------------------------------------------- the harness


QUERY_NAMES = [q.name for q in catalog.load_queries()]


def test_every_query_has_a_check():
    assert sorted(CHECKS) == sorted(QUERY_NAMES)
    assert len(QUERY_NAMES) >= 30


@pytest.mark.parametrize("name", QUERY_NAMES)
def test_query(name, run, facts):
    df = run(name)
    assert len(df) > 0, f"{name} returned no rows"
    CHECKS[name](df, facts)
