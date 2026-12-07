"""Deterministic synthetic data for a small truckload carrier.

`generate(GeneratorConfig(seed=..., scale=...))` returns a `Dataset`: one
`Table` (column names + row tuples) per database table, plus a `truth` dict that
records every piece of messiness the generator injected on purpose (stale
billing rates, duplicate fuel transactions, impossible timestamps, ...). Tests
use `truth` to prove the data-quality queries find exactly what was planted.

Nothing here touches the database or the file system, so it is cheap to test.

How the simulation works, in short:
* Customers are onboarded over time and some churn; each has shipper sites,
  a preferred trailer type, payment terms and a payment habit.
* Drivers are hired and terminated over time; each gets a truck from a pool
  (new trucks are bought when the pool is empty). Trainers are senior drivers.
* Every driver is simulated hour by hour through the window: wait for freight
  (shorter waits in peak season), deadhead to a nearby shipper, load, drive at
  realistic speeds with mandatory breaks, unload, fuel up every 850-1,400
  miles, and go home every couple of weeks.
* Billing, payments and driver pay are derived from the delivered loads.
"""

from __future__ import annotations

import math
import random
from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from casebook import reference as ref

# Tables in foreign-key dependency order (parents first).
TABLE_ORDER: tuple[str, ...] = (
    "customers",
    "facilities",
    "drivers",
    "trucks",
    "trailers",
    "customer_rate_history",
    "loads",
    "stops",
    "invoices",
    "invoice_lines",
    "payments",
    "fuel_purchases",
    "maintenance_events",
    "driver_pay",
)


@dataclass(frozen=True)
class GeneratorConfig:
    seed: int = 42
    scale: float = 1.0
    start: date = date(2024, 1, 1)
    end: date = date(2025, 12, 31)

    def __post_init__(self) -> None:
        if not 0.05 <= self.scale <= 10:
            raise ValueError("scale must be between 0.05 and 10")
        if self.end <= self.start:
            raise ValueError("end must be after start")


@dataclass
class Table:
    columns: tuple[str, ...]
    rows: list[tuple[Any, ...]] = field(default_factory=list)


@dataclass
class Dataset:
    config: GeneratorConfig
    tables: dict[str, Table]
    truth: dict[str, Any]

    def row_counts(self) -> dict[str, int]:
        return {name: len(self.tables[name].rows) for name in TABLE_ORDER}

    def total_rows(self) -> int:
        return sum(self.row_counts().values())


# --------------------------------------------------------------------------- helpers


def _rand_date(rng: random.Random, lo: date, hi: date) -> date:
    return lo + timedelta(days=rng.randint(0, (hi - lo).days))


def _hours(h: float) -> timedelta:
    # whole minutes keep timestamps tidy and comparisons exact
    return timedelta(minutes=round(h * 60))


def _quarter_hours(h: float) -> float:
    return math.floor(h * 4) / 4


def _weighted_pick(rng: random.Random, items: list[Any], cum_weights: list[float]) -> Any:
    x = rng.random() * cum_weights[-1]
    return items[bisect_right(cum_weights, x)]


# --------------------------------------------------------------------------- generator


class _Builder:
    """Holds intermediate state while the dataset is generated."""

    def __init__(self, config: GeneratorConfig) -> None:
        self.cfg = config
        self.seed = config.seed
        self.start_dt = datetime.combine(config.start, datetime.min.time())
        self.end_dt = datetime.combine(config.end, datetime.max.time()).replace(microsecond=0)
        self.truth: dict[str, Any] = {}

    def rng(self, name: str) -> random.Random:
        # independent, reproducible sub-streams so one change does not reshuffle everything
        return random.Random(f"{self.seed}:{name}")

    def n(self, base: int) -> int:
        return max(1, round(base * self.cfg.scale))

    # ------------------------------------------------------------ customers & sites

    def build_customers_and_facilities(self) -> None:
        rng = self.rng("customers")
        cfg = self.cfg
        self.facilities: list[dict[str, Any]] = []

        def add_facility(customer_id: int | None, name: str, ftype: str, city_row: tuple) -> dict:
            city, state, lat, lon = city_row
            jitter = 0.0 if ftype == "terminal" else 0.12
            fac = {
                "facility_id": len(self.facilities) + 1,
                "customer_id": customer_id,
                "facility_name": name,
                "facility_type": ftype,
                "city": city,
                "state": state,
                "latitude": round(lat + rng.uniform(-jitter, jitter), 5),
                "longitude": round(lon + rng.uniform(-jitter, jitter), 5),
                # some docks are notoriously slow to load/unload
                "dwell_factor": 1.9 if rng.random() < 0.15 else 1.0,
            }
            self.facilities.append(fac)
            return fac

        city_by_name = {c[0]: c for c in ref.CITIES}
        self.terminals = [
            add_facility(None, f"Terminal - {c}", "terminal", city_by_name[c]) for c in ref.TERMINAL_CITIES
        ]

        n_legacy, n_new = self.n(110), self.n(170)
        used_names: set[str] = set()
        self.customers: list[dict[str, Any]] = []
        for i in range(n_legacy + n_new):
            while True:
                name = (
                    f"{rng.choice(ref.NAME_PREFIX)} {rng.choice(ref.NAME_NOUN)} {rng.choice(ref.NAME_SUFFIX)}"
                )
                if name not in used_names:
                    used_names.add(name)
                    break
            if i < n_legacy:
                onboarded = _rand_date(rng, date(2018, 1, 1), cfg.start - timedelta(days=30))
                churn = (
                    _rand_date(rng, cfg.start + timedelta(days=60), cfg.end) if rng.random() < 0.14 else None
                )
            else:
                onboarded = _rand_date(rng, cfg.start, cfg.end - timedelta(days=45))
                lifetime = rng.expovariate(1 / 520)
                churn_d = onboarded + timedelta(days=int(30 + lifetime))
                churn = churn_d if churn_d < cfg.end else None
            weight = rng.lognormvariate(0, 1.0)
            segment = "enterprise" if weight > 2.2 else ("mid_market" if weight > 0.7 else "small")
            habit = rng.random()
            if habit < 0.50:
                pay_mu, pay_sd = 1.0, 4.0
            elif habit < 0.85:
                pay_mu, pay_sd = 12.0, 8.0
            elif habit < 0.97:
                pay_mu, pay_sd = 38.0, 15.0
            else:
                pay_mu, pay_sd = 75.0, 25.0
            r = rng.random()
            trailer_type = "dry_van" if r < 0.64 else ("reefer" if r < 0.89 else "flatbed")
            home = rng.choice(ref.CITIES)
            self.customers.append(
                {
                    "customer_id": i + 1,
                    "customer_name": name,
                    "industry": rng.choice(ref.INDUSTRIES),
                    "segment": segment,
                    "billing_state": home[1],
                    "payment_terms_days": rng.choice((15, 30, 30, 30, 45, 60)),
                    "onboarded_date": onboarded,
                    "churn_date": churn,
                    "weight": weight,
                    "trailer_type": trailer_type,
                    "pay_mu": pay_mu,
                    "pay_sd": pay_sd,
                    "deadbeat": habit >= 0.97,
                    "payment_method": rng.choices(("ach", "check", "wire"), (70, 25, 5))[0],
                    "facilities": [],
                }
            )
            n_sites = rng.choices((1, 2, 3, 4), (40, 30, 20, 10))[0]
            sites = [home, *rng.sample(ref.CITIES, n_sites - 1)]
            for k, city_row in enumerate(sites):
                site_name = f"{name.split(' ', maxsplit=1)[0]} Plant {k + 1} - {city_row[0]}"
                fac = add_facility(i + 1, site_name, "shipper", city_row)
                self.customers[-1]["facilities"].append(fac)

        self.consignees = []
        for k in range(self.n(340)):
            city_row = rng.choice(ref.CITIES)
            self.consignees.append(
                add_facility(
                    None,
                    f"{rng.choice(ref.CONSIGNEE_PREFIX)} DC {k + 1:03d} - {city_row[0]}",
                    "consignee",
                    city_row,
                )
            )

        # destination candidates per shipper (120-1,600 road miles away)
        self.dest_options: dict[int, list[tuple[dict, float]]] = {}
        for cust in self.customers:
            for fac in cust["facilities"]:
                opts = []
                for con in self.consignees:
                    d = ref.road_miles(fac["latitude"], fac["longitude"], con["latitude"], con["longitude"])
                    if 120 <= d <= 1600:
                        opts.append((con, d))
                self.dest_options[fac["facility_id"]] = opts
        # second-drop candidates: consignees 30-250 miles from the first drop
        self.second_drop: dict[int, list[tuple[dict, float]]] = {}
        for con in self.consignees:
            opts = []
            for other in self.consignees:
                if other is con:
                    continue
                d = ref.road_miles(con["latitude"], con["longitude"], other["latitude"], other["longitude"])
                if 30 <= d <= 250:
                    opts.append((other, d))
            self.second_drop[con["facility_id"]] = opts

        self._active_cache: dict[date, tuple[list[dict], list[float]]] = {}

    def active_customers(self, d: date) -> tuple[list[dict], list[float]]:
        if d not in self._active_cache:
            active = [
                c
                for c in self.customers
                if c["onboarded_date"] <= d and (c["churn_date"] is None or c["churn_date"] > d)
            ]
            cum, total = [], 0.0
            for c in active:
                # price elasticity: a customer tenders less freight after a rate increase
                period, _ = self.rate_as_of(c, d)
                relative = period["rate_per_mile"] / c["rate_periods"][0]["rate_per_mile"]
                total += c["weight"] * relative**-2.5
                cum.append(total)
            self._active_cache[d] = (active, cum)
        return self._active_cache[d]

    # ------------------------------------------------------------ rate history (SCD2)

    def build_rate_history(self) -> None:
        rng = self.rng("rates")
        base_by_type = {"dry_van": 2.35, "reefer": 2.75, "flatbed": 2.95}
        seg_factor = {"enterprise": 0.92, "mid_market": 1.0, "small": 1.10}
        self.rates: list[dict[str, Any]] = []
        mid_year = date(self.cfg.start.year + 1, 7, 1)
        for c in self.customers:
            rate = base_by_type[c["trailer_type"]] * seg_factor[c["segment"]] * rng.uniform(0.9, 1.12)
            fsc = round(rng.uniform(18, 28), 2)
            starts = [c["onboarded_date"]]
            spring = date(self.cfg.start.year, 4, 1)
            if c["onboarded_date"] < spring and rng.random() < 0.3:
                starts.append(spring)
            if c["onboarded_date"] < mid_year and rng.random() < 0.6:
                starts.append(mid_year)  # the big mid-year contract renewal
            renegotiate_lo = max(c["onboarded_date"] + timedelta(days=30), self.cfg.start)
            renegotiate_hi = self.cfg.end - timedelta(days=30)
            if rng.random() < 0.1 and renegotiate_lo < renegotiate_hi:
                starts.append(_rand_date(rng, renegotiate_lo, renegotiate_hi))
            starts = sorted(set(starts))
            periods = []
            for k, vf in enumerate(starts):
                if k > 0:
                    rate *= rng.uniform(0.94, 1.09)
                    fsc = round(max(10.0, fsc + rng.uniform(-3, 3)), 2)
                vt = starts[k + 1] if k + 1 < len(starts) else None
                row = {
                    "rate_id": len(self.rates) + 1,
                    "customer_id": c["customer_id"],
                    "rate_per_mile": round(rate, 3),
                    "fuel_surcharge_pct": fsc,
                    "valid_from": vf,
                    "valid_to": vt,
                }
                self.rates.append(row)
                periods.append(row)
            c["rate_periods"] = periods

    @staticmethod
    def rate_as_of(customer: dict, d: date) -> tuple[dict, dict | None]:
        """Return (period in effect on d, the period before it or None)."""
        periods = customer["rate_periods"]
        for k in range(len(periods) - 1, -1, -1):
            if periods[k]["valid_from"] <= d:
                return periods[k], (periods[k - 1] if k > 0 else None)
        return periods[0], None  # load before onboarding cannot happen; defensive

    # ------------------------------------------------------------ drivers, trucks, trailers

    def build_drivers(self) -> None:
        rng = self.rng("drivers")
        cfg = self.cfg
        raw = []
        for _ in range(self.n(54)):
            # tenure skewed towards recent hires
            days_back = int(rng.triangular(30, 13 * 365, 400))
            hire = cfg.start - timedelta(days=days_back)
            term = _rand_date(rng, cfg.start + timedelta(days=20), cfg.end) if rng.random() < 0.2 else None
            raw.append((hire, term))
        span = (cfg.end - timedelta(days=30) - cfg.start).days
        for _ in range(self.n(36)):
            hire = cfg.start + timedelta(days=int(rng.triangular(0, span, span * 0.8)))
            r = rng.random()
            if r < 0.28:
                term = hire + timedelta(days=rng.randint(20, 150))  # early attrition
            elif r < 0.36:
                term = hire + timedelta(days=rng.randint(151, 420))
            else:
                term = None
            if term is not None and term > cfg.end:
                term = None
            raw.append((hire, term))
        raw.sort(key=lambda x: x[0])

        self.drivers: list[dict[str, Any]] = []
        for i, (hire, term) in enumerate(raw):
            tenure_years = max(0.0, (cfg.start - hire).days / 365.0)
            trainer = None
            candidates = [
                d
                for d in self.drivers
                if d["is_trainer"]
                and (hire - d["hire_date"]).days >= 730
                and (d["termination_date"] is None or d["termination_date"] > hire)
            ]
            if candidates and rng.random() < 0.9:
                trainer = rng.choice(candidates)["driver_id"]
            self.drivers.append(
                {
                    "driver_id": i + 1,
                    "employee_number": f"E{10000 + i + 1}",
                    "first_name": rng.choice(ref.FIRST_NAMES),
                    "last_name": rng.choice(ref.LAST_NAMES),
                    "home_terminal": rng.choice(self.terminals),
                    "trained_by_driver_id": trainer,
                    "hire_date": hire,
                    "termination_date": term,
                    "pay_rate_per_mile": round(min(0.68, 0.52 + 0.012 * tenure_years), 3),
                    "is_trainer": rng.random() < 0.3,
                }
            )

    def build_trucks(self) -> None:
        rng = self.rng("trucks")
        cfg = self.cfg
        self.trucks: list[dict[str, Any]] = []

        def new_truck(in_service: date, model_year: int) -> dict:
            t = {
                "truck_id": len(self.trucks) + 1,
                "unit_number": f"T{4100 + len(self.trucks) + 1}",
                "make": rng.choice(ref.TRUCK_MAKES),
                "model_year": model_year,
                "in_service_date": in_service,
                "fuel_capacity_gallons": rng.choice((240, 300, 300)),
                "mpg": 5.9 + 0.12 * (model_year - 2017) + rng.gauss(0, 0.2),
                "windows": [],
            }
            self.trucks.append(t)
            return t

        active_at_start = sum(
            1
            for d in self.drivers
            if d["hire_date"] <= cfg.start
            and (d["termination_date"] is None or d["termination_date"] > cfg.start)
        )
        pool: list[tuple[date, int]] = []  # (free_from, truck index)
        for _ in range(active_at_start + self.n(6)):
            my = rng.randint(2017, cfg.start.year - 1)
            t = new_truck(date(my, 1, 1) + timedelta(days=rng.randint(0, 300)), my)
            pool.append((cfg.start, t["truck_id"] - 1))

        windows = []
        for d in self.drivers:
            ws = max(d["hire_date"], cfg.start)
            we = min(d["termination_date"] or cfg.end, cfg.end)
            if we > ws:
                windows.append((ws, we, d))
        windows.sort(key=lambda w: (w[0], w[2]["driver_id"]))
        for ws, we, d in windows:
            pool.sort()
            if pool and pool[0][0] <= ws:
                _, idx = pool.pop(0)
                truck = self.trucks[idx]
            else:
                truck = new_truck(ws - timedelta(days=rng.randint(1, 10)), ws.year)
            truck["windows"].append((ws, we))
            d["truck"] = truck
            d["window"] = (ws, we)
            pool.append((we + timedelta(days=3), truck["truck_id"] - 1))

    def build_trailers(self) -> None:
        rng = self.rng("trailers")
        self.trailers: list[dict[str, Any]] = []
        self.trailers_by_type: dict[str, list[dict]] = {"dry_van": [], "reefer": [], "flatbed": []}
        for i in range(self.n(260)):
            r = rng.random()
            ttype = "dry_van" if r < 0.62 else ("reefer" if r < 0.88 else "flatbed")
            t = {
                "trailer_id": i + 1,
                "trailer_number": f"TR{20000 + i + 1}",
                "trailer_type": ttype,
                "length_ft": 53 if ttype != "flatbed" and rng.random() < 0.92 else 48,
            }
            self.trailers.append(t)
            self.trailers_by_type[ttype].append(t)

    # ------------------------------------------------------------ the simulation

    def simulate(self) -> None:
        self.loads: list[dict[str, Any]] = []
        self.fuel: list[dict[str, Any]] = []
        for d in self.drivers:
            if "window" in d:
                self._simulate_driver(d)
        # load ids follow tender time, like a TMS sequence
        self.loads.sort(key=lambda ld: (ld["tendered_at"], ld["driver_id"] or 0, ld["seq"]))
        for i, ld in enumerate(self.loads):
            ld["load_id"] = i + 1
            ld["load_number"] = f"L{2400000 + i + 1}"

    def _simulate_driver(self, drv: dict) -> None:
        rng = self.rng(f"driver:{drv['driver_id']}")
        ws, we = drv["window"]
        truck = drv["truck"]
        t = datetime.combine(ws, datetime.min.time()) + timedelta(hours=rng.randint(6, 14))
        window_end = datetime.combine(we, datetime.min.time()) + timedelta(hours=18)
        home = drv["home_terminal"]
        lat, lon = home["latitude"], home["longitude"]
        next_home = t + timedelta(days=rng.uniform(9, 16))
        miles_since_fuel = rng.uniform(0, 800)
        next_fuel_at = rng.uniform(850, 1400)
        seq = 0

        while True:
            season = ref.SEASONALITY[t.month] * (1.0 if t.year == self.cfg.start.year else 1.05)
            t += _hours(rng.expovariate(season**2 / 15.0))
            if t >= next_home:
                t += _hours(rng.uniform(34, 80))
                lat, lon = home["latitude"], home["longitude"]
                next_home = t + timedelta(days=rng.uniform(9, 16))
            if t >= window_end:
                break

            active, cum = self.active_customers(t.date())
            # dispatch looks at a few available loads and takes the closest pickup
            best = None
            for _ in range(12):
                cust = _weighted_pick(rng, active, cum)
                fac = min(
                    cust["facilities"],
                    key=lambda f: ref.road_miles(lat, lon, f["latitude"], f["longitude"]),
                )
                dead = ref.road_miles(lat, lon, fac["latitude"], fac["longitude"])
                if best is None or dead < best[2]:
                    best = (cust, fac, dead)
            cust, origin, deadhead = best
            opts = self.dest_options[origin["facility_id"]]
            if not opts:
                continue
            c1, c2 = rng.choice(opts), rng.choice(opts)
            dest1, miles1 = c1 if c1[1] <= c2[1] else c2
            legs = [(dest1, miles1)]
            if rng.random() < 0.18 and self.second_drop[dest1["facility_id"]]:
                legs.append(rng.choice(self.second_drop[dest1["facility_id"]]))
            loaded_miles = round(sum(m for _, m in legs), 1)
            seq += 1
            ttype = cust["trailer_type"]
            weight = {
                "dry_van": rng.randint(18000, 44000),
                "reefer": rng.randint(25000, 43500),
                "flatbed": rng.randint(30000, 47000),
            }[ttype]
            base = {
                "seq": seq,
                "customer": cust,
                "origin": origin,
                "destination": legs[-1][0],
                "loaded_miles": loaded_miles,
                "weight_lbs": weight,
                "commodity": rng.choice(ref.COMMODITIES[ttype]),
            }

            if rng.random() < 0.02:  # shipper cancels: no driver, no movement
                appt = ref.business_hours(ref.round_up_to_hour(t + _hours(rng.uniform(8, 48))))
                stops = [{"facility": origin, "stop_type": "pickup", "appointment_at": appt}]
                cursor = appt
                for dest, miles in legs:
                    cursor = ref.round_up_to_hour(cursor + _hours(ref.planned_transit_hours(miles) + 3))
                    stops.append({"facility": dest, "stop_type": "delivery", "appointment_at": cursor})
                self.loads.append(
                    base
                    | {
                        "status": "cancelled",
                        "driver_id": None,
                        "truck_id": None,
                        "trailer_id": None,
                        "empty_miles": 0.0,
                        "tendered_at": appt - _hours(rng.uniform(12, 96)),
                        "stops": stops,
                        "driver": None,
                    }
                )
                continue

            pickup_appt = ref.business_hours(ref.round_up_to_hour(t + _hours(deadhead / 48.0 + 1.0)))
            earliest = t + _hours(deadhead / 55.0)
            arrive = max(earliest, pickup_appt + _hours(rng.gauss(-0.4, 0.7)))
            dwell = rng.lognormvariate(math.log(1.3), 0.6) * origin["dwell_factor"]
            depart = arrive + _hours(dwell)
            stops = [
                {
                    "facility": origin,
                    "stop_type": "pickup",
                    "appointment_at": pickup_appt,
                    "arrived_at": arrive,
                    "departed_at": depart,
                    "dwell": dwell,
                }
            ]
            prev_appt = pickup_appt
            for dest, miles in legs:
                appt = ref.round_up_to_hour(prev_appt + _hours(1.5 + ref.planned_transit_hours(miles) + 2.0))
                transit = miles / rng.uniform(46, 54) + (miles // 560) * 10
                if rng.random() < 0.06:  # weather, traffic, breakdowns
                    transit += rng.expovariate(1 / 5.0)
                arrive = depart + _hours(transit)
                if arrive < appt - _hours(3):
                    arrive = appt - _hours(rng.uniform(0.5, 2.5))
                dwell = rng.lognormvariate(math.log(1.6), 0.7) * dest["dwell_factor"]
                depart = arrive + _hours(dwell)
                stops.append(
                    {
                        "facility": dest,
                        "stop_type": "delivery",
                        "appointment_at": appt,
                        "arrived_at": arrive,
                        "departed_at": depart,
                        "dwell": dwell,
                    }
                )
                prev_appt = appt
            if depart > window_end:
                break  # would still be in transit at the end of the window

            # fuel stops along the way
            total_miles = deadhead + loaded_miles
            miles_since_fuel += total_miles
            while miles_since_fuel >= next_fuel_at:
                frac = rng.random()
                when = t + (depart - t) * frac
                place = origin if frac < 0.5 else legs[-1][0]
                gallons = min(
                    truck["fuel_capacity_gallons"] * 0.95,
                    next_fuel_at / truck["mpg"] * rng.uniform(0.96, 1.04),
                )
                price = (
                    ref.diesel_base_price(when.date())
                    + ref.STATE_FUEL_OFFSET.get(place["state"], 0.0)
                    + rng.gauss(0, 0.05)
                )
                gallons, price = round(gallons, 3), round(price, 3)
                self.fuel.append(
                    {
                        "truck_id": truck["truck_id"],
                        "driver_id": drv["driver_id"],
                        "purchased_at": when.replace(second=0, microsecond=0),
                        "city": place["city"],
                        "state": place["state"],
                        "gallons": gallons,
                        "price_per_gallon": price,
                        "total_amount": round(gallons * price, 2),
                        "flag": None,
                    }
                )
                miles_since_fuel -= next_fuel_at
                next_fuel_at = rng.uniform(850, 1400)

            self.loads.append(
                base
                | {
                    "status": "delivered",
                    "driver_id": drv["driver_id"],
                    "truck_id": truck["truck_id"],
                    "trailer_id": rng.choice(self.trailers_by_type[ttype])["trailer_id"],
                    "empty_miles": round(deadhead, 1),
                    "tendered_at": pickup_appt - _hours(rng.uniform(6, 72)),
                    "stops": stops,
                    "driver": drv,
                }
            )
            t = depart
            lat, lon = legs[-1][0]["latitude"], legs[-1][0]["longitude"]

    # ------------------------------------------------------------ maintenance

    def build_maintenance(self) -> None:
        rng = self.rng("maintenance")
        self.maintenance: list[dict[str, Any]] = []
        unplanned_types = (
            ("tires", 30, 450, 4),
            ("brakes", 20, 900, 6),
            ("electrical", 20, 650, 8),
            ("engine", 12, 4200, 30),
            ("aftertreatment", 18, 2600, 20),
        )
        for truck in self.trucks:
            for ws, we in truck["windows"]:
                day = ws + timedelta(days=rng.randint(0, 40))
                while day <= we:
                    self.maintenance.append(
                        {
                            "truck_id": truck["truck_id"],
                            "event_date": day,
                            "event_type": "preventive",
                            "is_unplanned": False,
                            "downtime_hours": round(rng.uniform(3, 7), 1),
                            "cost": round(rng.uniform(380, 720), 2),
                        }
                    )
                    day += timedelta(days=rng.randint(35, 55))
                day = ws
                while day <= we:
                    age = max(0, day.year - truck["model_year"])
                    if rng.random() < 0.0022 + 0.0009 * age:
                        etype, _, cost_mid, down_mid = rng.choices(
                            unplanned_types, [u[1] for u in unplanned_types]
                        )[0]
                        self.maintenance.append(
                            {
                                "truck_id": truck["truck_id"],
                                "event_date": day,
                                "event_type": etype,
                                "is_unplanned": True,
                                "downtime_hours": round(down_mid * rng.lognormvariate(0, 0.5), 1),
                                "cost": round(cost_mid * rng.lognormvariate(0, 0.45), 2),
                            }
                        )
                    day += timedelta(days=1)
        self.maintenance.sort(key=lambda m: (m["event_date"], m["truck_id"], m["event_type"]))

    # ------------------------------------------------------------ billing & payments

    def build_billing(self) -> None:
        rng = self.rng("billing")
        cfg = self.cfg
        self.invoices: list[dict[str, Any]] = []
        self.invoice_lines: list[tuple] = []
        self.payments: list[dict[str, Any]] = []
        unbilled, stale = [], []

        for ld in self.loads:
            if ld["status"] != "delivered":
                continue
            if rng.random() < 0.006:
                unbilled.append(ld["load_id"])  # revenue leakage: delivered, never invoiced
                continue
            cust = ld["customer"]
            pickup_date = ld["stops"][0]["appointment_at"].date()
            delivered = ld["stops"][-1]["departed_at"].date()
            inv_date = min(delivered + timedelta(days=rng.choice((0, 1, 1, 2, 3))), cfg.end)
            period, previous = self.rate_as_of(cust, pickup_date)
            billed = period
            if (
                previous is not None
                and (pickup_date - period["valid_from"]).days < 75
                and rng.random() < 0.08
            ):
                billed = previous  # billing clerk used the old contract rate
                stale.append(ld["load_id"])
            inv_id = len(self.invoices) + 1
            lines = [("linehaul", ld["loaded_miles"], billed["rate_per_mile"])]
            linehaul_amt = round(ld["loaded_miles"] * billed["rate_per_mile"], 2)
            lines.append(("fuel_surcharge", 1, round(linehaul_amt * billed["fuel_surcharge_pct"] / 100, 2)))
            det_hours = sum(_quarter_hours(max(0.0, s["dwell"] - 2.0)) for s in ld["stops"])
            ld["detention_hours"] = det_hours
            if det_hours > 0:
                lines.append(("detention", det_hours, 75.0))
            if rng.random() < 0.09:
                lines.append(("lumper", 1, round(rng.uniform(125, 450), 2)))
            total = 0.0
            for line_type, qty, price in lines:
                self.invoice_lines.append((inv_id, line_type, qty, price))
                total += round(qty * price, 2)
            total = round(total, 2)
            due = inv_date + timedelta(days=cust["payment_terms_days"])
            self.invoices.append(
                {
                    "invoice_id": inv_id,
                    "invoice_number": f"INV-{inv_id + 500000}",
                    "customer_id": cust["customer_id"],
                    "load_id": ld["load_id"],
                    "invoice_date": inv_date,
                    "due_date": due,
                    "total": total,
                }
            )

            if cust["deadbeat"] and rng.random() < 0.45:
                continue
            late = round(rng.gauss(cust["pay_mu"], cust["pay_sd"]))
            pay_date = max(inv_date + timedelta(days=2), due + timedelta(days=late))
            if pay_date > cfg.end:
                continue  # still open at the snapshot date
            method = cust["payment_method"] if rng.random() < 0.9 else "check"
            if rng.random() < 0.04:  # short pay, e.g. a disputed accessorial
                first = round(total * rng.uniform(0.85, 0.97), 2)
                self.payments.append(
                    {
                        "invoice_id": inv_id,
                        "payment_date": pay_date,
                        "amount": first,
                        "payment_method": method,
                    }
                )
                rest_date = pay_date + timedelta(days=rng.randint(20, 60))
                if rng.random() < 0.5 and rest_date <= cfg.end:
                    self.payments.append(
                        {
                            "invoice_id": inv_id,
                            "payment_date": rest_date,
                            "amount": round(total - first, 2),
                            "payment_method": method,
                        }
                    )
            else:
                self.payments.append(
                    {
                        "invoice_id": inv_id,
                        "payment_date": pay_date,
                        "amount": total,
                        "payment_method": method,
                    }
                )

        # a handful of invoices paid twice (customer AP ran the batch again)
        paid_once = sorted({p["invoice_id"] for p in self.payments})
        dup_inv = sorted(rng.sample(paid_once, k=min(6, len(paid_once))))
        by_inv = {p["invoice_id"]: p for p in self.payments}
        for inv_id in dup_inv:
            self.payments.append(dict(by_inv[inv_id]))
        self.payments.sort(key=lambda p: (p["payment_date"], p["invoice_id"]))
        self.truth["unbilled_load_ids"] = unbilled
        self.truth["stale_rate_load_ids"] = stale
        self.truth["double_paid_invoice_ids"] = dup_inv

    # ------------------------------------------------------------ driver pay

    def build_driver_pay(self) -> None:
        rng = self.rng("driver_pay")
        cfg = self.cfg
        self.driver_pay: list[dict[str, Any]] = []
        for ld in self.loads:
            if ld["status"] != "delivered":
                continue
            drv = ld["driver"]
            period = ref.next_saturday(ld["stops"][-1]["departed_at"].date())
            miles = round(ld["loaded_miles"] + ld["empty_miles"], 1)
            rate = drv["pay_rate_per_mile"]
            self.driver_pay.append(
                {
                    "driver_id": drv["driver_id"],
                    "load_id": ld["load_id"],
                    "pay_period_end": period,
                    "pay_type": "mileage",
                    "miles": miles,
                    "rate": rate,
                    "amount": round(miles * rate, 2),
                }
            )
            if ld.get("detention_hours", 0) >= 1:
                self.driver_pay.append(
                    {
                        "driver_id": drv["driver_id"],
                        "load_id": ld["load_id"],
                        "pay_period_end": period,
                        "pay_type": "detention",
                        "miles": None,
                        "rate": 18.0,
                        "amount": round(ld["detention_hours"] * 18.0, 2),
                    }
                )
        for drv in self.drivers:
            if "window" not in drv:
                continue
            ws, we = drv["window"]
            m = date(ws.year, ws.month, 1)
            while m <= we:
                nxt = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
                month_end = nxt - timedelta(days=1)
                period = ref.next_saturday(month_end)
                if ws <= m and we >= month_end and period <= cfg.end and rng.random() < 0.65:
                    self.driver_pay.append(
                        {
                            "driver_id": drv["driver_id"],
                            "load_id": None,
                            "pay_period_end": period,
                            "pay_type": "safety_bonus",
                            "miles": None,
                            "rate": 0.0,
                            "amount": 150.0,
                        }
                    )
                m = nxt
        # payroll error: mileage paid on loads that were cancelled
        cancelled = [ld for ld in self.loads if ld["status"] == "cancelled"]
        bad = sorted(rng.sample(cancelled, k=min(8, len(cancelled))), key=lambda ld: ld["load_id"])
        for ld in bad:
            d0 = ld["stops"][0]["appointment_at"].date()
            candidates = [d for d in self.drivers if "window" in d and d["window"][0] <= d0 <= d["window"][1]]
            drv = rng.choice(candidates)
            miles = ld["loaded_miles"]
            self.driver_pay.append(
                {
                    "driver_id": drv["driver_id"],
                    "load_id": ld["load_id"],
                    "pay_period_end": ref.next_saturday(d0),
                    "pay_type": "mileage",
                    "miles": miles,
                    "rate": drv["pay_rate_per_mile"],
                    "amount": round(miles * drv["pay_rate_per_mile"], 2),
                }
            )
        self.truth["pay_on_cancelled_load_ids"] = [ld["load_id"] for ld in bad]
        self.driver_pay.sort(key=lambda p: (p["pay_period_end"], p["driver_id"], p["load_id"] or 0))

    # ------------------------------------------------------------ messiness

    def inject_stop_issues(self) -> None:
        rng = self.rng("stop_issues")
        self.stops: list[dict[str, Any]] = []
        for ld in self.loads:
            for k, s in enumerate(ld["stops"]):
                self.stops.append(
                    {
                        "load_id": ld["load_id"],
                        "stop_sequence": k + 1,
                        "facility_id": s["facility"]["facility_id"],
                        "stop_type": s["stop_type"],
                        "appointment_at": s["appointment_at"],
                        "arrived_at": s.get("arrived_at"),
                        "departed_at": s.get("departed_at"),
                        "load_status": ld["status"],
                    }
                )
        for i, s in enumerate(self.stops):
            s["stop_id"] = i + 1
        deliveries = [
            s for s in self.stops if s["load_status"] == "delivered" and s["stop_type"] == "delivery"
        ]
        missing = rng.sample(deliveries, k=round(len(deliveries) * 0.03))
        for s in missing:
            s["arrived_at"] = None  # driver never checked in through the app
            s["departed_at"] = None
        missing_ids = {s["stop_id"] for s in missing}
        swappable = [s for s in deliveries if s["stop_id"] not in missing_ids]
        swapped = rng.sample(swappable, k=min(12, len(swappable)))
        for s in swapped:
            s["arrived_at"], s["departed_at"] = s["departed_at"], s["arrived_at"]
        self.truth["missing_delivery_time_stop_ids"] = sorted(missing_ids)
        self.truth["departed_before_arrived_stop_ids"] = sorted(s["stop_id"] for s in swapped)

    def inject_fuel_issues(self) -> None:
        rng = self.rng("fuel_issues")
        cap = {t["truck_id"]: t["fuel_capacity_gallons"] for t in self.trucks}
        base = list(self.fuel)
        # decimal-point slips: gallons keyed 10x too high, charged amount unchanged
        for p in rng.sample(base, k=6):
            p["gallons"] = round(p["gallons"] * 10, 3)
            p["flag"] = "gallons_typo"
        # suspicious fills: extra 75-110 gallons that still fit the tanks (possible card misuse)
        clean = [p for p in base if p["flag"] is None]
        suspicious = []
        for p in rng.sample(clean, k=min(len(clean), 400)):
            extra = rng.uniform(75, 110)
            if p["gallons"] + extra <= cap[p["truck_id"]] and len(suspicious) < 20:
                p["gallons"] = round(p["gallons"] + extra, 3)
                p["total_amount"] = round(p["gallons"] * p["price_per_gallon"], 2)
                p["flag"] = "suspicious"
                suspicious.append(p)
        # card network double-posts about 1.2% of transactions
        dups = []
        for p in rng.sample(base, k=round(len(base) * 0.012)):
            d = dict(p)
            d["flag"] = "duplicate"
            dups.append(d)
        self.fuel = base + dups
        self.fuel.sort(key=lambda p: (p["purchased_at"], p["truck_id"], p["flag"] == "duplicate"))
        for i, p in enumerate(self.fuel):
            p["fuel_purchase_id"] = i + 1
            p["transaction_ref"] = f"FC{rng.randint(10**9, 10**10 - 1)}-{i + 1:06d}"
        self.truth["duplicate_fuel_ids"] = [
            p["fuel_purchase_id"] for p in self.fuel if p["flag"] == "duplicate"
        ]
        self.truth["gallons_typo_fuel_ids"] = sorted(
            p["fuel_purchase_id"] for p in self.fuel if p["flag"] == "gallons_typo"
        )
        self.truth["suspicious_fuel_ids"] = sorted(
            p["fuel_purchase_id"] for p in self.fuel if p["flag"] == "suspicious"
        )

    # ------------------------------------------------------------ output

    def to_tables(self) -> dict[str, Table]:
        t: dict[str, Table] = {}
        t["customers"] = Table(
            (
                "customer_id",
                "customer_name",
                "industry",
                "segment",
                "billing_state",
                "payment_terms_days",
                "onboarded_date",
            ),
            [
                (
                    c["customer_id"],
                    c["customer_name"],
                    c["industry"],
                    c["segment"],
                    c["billing_state"],
                    c["payment_terms_days"],
                    c["onboarded_date"],
                )
                for c in self.customers
            ],
        )
        t["facilities"] = Table(
            (
                "facility_id",
                "customer_id",
                "facility_name",
                "facility_type",
                "city",
                "state",
                "latitude",
                "longitude",
            ),
            [
                (
                    f["facility_id"],
                    f["customer_id"],
                    f["facility_name"],
                    f["facility_type"],
                    f["city"],
                    f["state"],
                    f["latitude"],
                    f["longitude"],
                )
                for f in self.facilities
            ],
        )
        t["drivers"] = Table(
            (
                "driver_id",
                "employee_number",
                "first_name",
                "last_name",
                "home_terminal_id",
                "trained_by_driver_id",
                "hire_date",
                "termination_date",
                "pay_rate_per_mile",
            ),
            [
                (
                    d["driver_id"],
                    d["employee_number"],
                    d["first_name"],
                    d["last_name"],
                    d["home_terminal"]["facility_id"],
                    d["trained_by_driver_id"],
                    d["hire_date"],
                    d["termination_date"],
                    d["pay_rate_per_mile"],
                )
                for d in self.drivers
            ],
        )
        t["trucks"] = Table(
            ("truck_id", "unit_number", "make", "model_year", "in_service_date", "fuel_capacity_gallons"),
            [
                (
                    k["truck_id"],
                    k["unit_number"],
                    k["make"],
                    k["model_year"],
                    k["in_service_date"],
                    k["fuel_capacity_gallons"],
                )
                for k in self.trucks
            ],
        )
        t["trailers"] = Table(
            ("trailer_id", "trailer_number", "trailer_type", "length_ft"),
            [
                (r["trailer_id"], r["trailer_number"], r["trailer_type"], r["length_ft"])
                for r in self.trailers
            ],
        )
        t["customer_rate_history"] = Table(
            ("rate_id", "customer_id", "rate_per_mile", "fuel_surcharge_pct", "valid_from", "valid_to"),
            [
                (
                    r["rate_id"],
                    r["customer_id"],
                    r["rate_per_mile"],
                    r["fuel_surcharge_pct"],
                    r["valid_from"],
                    r["valid_to"],
                )
                for r in self.rates
            ],
        )
        t["loads"] = Table(
            (
                "load_id",
                "load_number",
                "customer_id",
                "driver_id",
                "truck_id",
                "trailer_id",
                "origin_facility_id",
                "destination_facility_id",
                "tendered_at",
                "status",
                "loaded_miles",
                "empty_miles",
                "weight_lbs",
                "commodity",
            ),
            [
                (
                    ld["load_id"],
                    ld["load_number"],
                    ld["customer"]["customer_id"],
                    ld["driver_id"],
                    ld["truck_id"],
                    ld["trailer_id"],
                    ld["origin"]["facility_id"],
                    ld["destination"]["facility_id"],
                    ld["tendered_at"].replace(second=0),
                    ld["status"],
                    ld["loaded_miles"],
                    ld["empty_miles"],
                    ld["weight_lbs"],
                    ld["commodity"],
                )
                for ld in self.loads
            ],
        )
        t["stops"] = Table(
            (
                "stop_id",
                "load_id",
                "stop_sequence",
                "facility_id",
                "stop_type",
                "appointment_at",
                "arrived_at",
                "departed_at",
            ),
            [
                (
                    s["stop_id"],
                    s["load_id"],
                    s["stop_sequence"],
                    s["facility_id"],
                    s["stop_type"],
                    s["appointment_at"],
                    s["arrived_at"],
                    s["departed_at"],
                )
                for s in self.stops
            ],
        )
        t["invoices"] = Table(
            ("invoice_id", "invoice_number", "customer_id", "load_id", "invoice_date", "due_date"),
            [
                (
                    i["invoice_id"],
                    i["invoice_number"],
                    i["customer_id"],
                    i["load_id"],
                    i["invoice_date"],
                    i["due_date"],
                )
                for i in self.invoices
            ],
        )
        t["invoice_lines"] = Table(
            ("invoice_line_id", "invoice_id", "line_type", "quantity", "unit_price"),
            [(k + 1, *line) for k, line in enumerate(self.invoice_lines)],
        )
        t["payments"] = Table(
            ("payment_id", "invoice_id", "payment_date", "amount", "payment_method"),
            [
                (k + 1, p["invoice_id"], p["payment_date"], p["amount"], p["payment_method"])
                for k, p in enumerate(self.payments)
            ],
        )
        t["fuel_purchases"] = Table(
            (
                "fuel_purchase_id",
                "truck_id",
                "driver_id",
                "purchased_at",
                "city",
                "state",
                "gallons",
                "price_per_gallon",
                "total_amount",
                "transaction_ref",
            ),
            [
                (
                    p["fuel_purchase_id"],
                    p["truck_id"],
                    p["driver_id"],
                    p["purchased_at"],
                    p["city"],
                    p["state"],
                    p["gallons"],
                    p["price_per_gallon"],
                    p["total_amount"],
                    p["transaction_ref"],
                )
                for p in self.fuel
            ],
        )
        t["maintenance_events"] = Table(
            (
                "maintenance_event_id",
                "truck_id",
                "event_date",
                "event_type",
                "is_unplanned",
                "downtime_hours",
                "cost",
            ),
            [
                (
                    k + 1,
                    m["truck_id"],
                    m["event_date"],
                    m["event_type"],
                    m["is_unplanned"],
                    m["downtime_hours"],
                    m["cost"],
                )
                for k, m in enumerate(self.maintenance)
            ],
        )
        t["driver_pay"] = Table(
            (
                "driver_pay_id",
                "driver_id",
                "load_id",
                "pay_period_end",
                "pay_type",
                "miles",
                "rate",
                "amount",
            ),
            [
                (
                    k + 1,
                    p["driver_id"],
                    p["load_id"],
                    p["pay_period_end"],
                    p["pay_type"],
                    p["miles"],
                    p["rate"],
                    p["amount"],
                )
                for k, p in enumerate(self.driver_pay)
            ],
        )
        return t


def generate(config: GeneratorConfig | None = None) -> Dataset:
    """Build the full dataset. Same config in, byte-identical rows out."""
    cfg = config or GeneratorConfig()
    b = _Builder(cfg)
    b.build_customers_and_facilities()
    b.build_rate_history()
    b.build_drivers()
    b.build_trucks()
    b.build_trailers()
    b.simulate()
    b.build_maintenance()
    b.build_billing()
    b.build_driver_pay()
    b.inject_stop_issues()
    b.inject_fuel_issues()
    return Dataset(config=cfg, tables=b.to_tables(), truth=b.truth)
