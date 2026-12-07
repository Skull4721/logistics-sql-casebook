"""Static reference data and small pure helpers used by the generator.

All names are invented. Cities are real places so that lanes and distances
look plausible, but no facility or company here corresponds to a real one.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta

# (city, state, latitude, longitude)
CITIES: tuple[tuple[str, str, float, float], ...] = (
    ("Dallas", "TX", 32.7767, -96.7970),
    ("Houston", "TX", 29.7604, -95.3698),
    ("San Antonio", "TX", 29.4241, -98.4936),
    ("El Paso", "TX", 31.7619, -106.4850),
    ("Laredo", "TX", 27.5306, -99.4803),
    ("Atlanta", "GA", 33.7490, -84.3880),
    ("Savannah", "GA", 32.0809, -81.0912),
    ("Chicago", "IL", 41.8781, -87.6298),
    ("Joliet", "IL", 41.5250, -88.0817),
    ("Kansas City", "MO", 39.0997, -94.5786),
    ("St. Louis", "MO", 38.6270, -90.1994),
    ("Columbus", "OH", 39.9612, -82.9988),
    ("Cincinnati", "OH", 39.1031, -84.5120),
    ("Indianapolis", "IN", 39.7684, -86.1581),
    ("Memphis", "TN", 35.1495, -90.0490),
    ("Nashville", "TN", 36.1627, -86.7816),
    ("Louisville", "KY", 38.2527, -85.7585),
    ("Charlotte", "NC", 35.2271, -80.8431),
    ("Raleigh", "NC", 35.7796, -78.6382),
    ("Jacksonville", "FL", 30.3322, -81.6557),
    ("Orlando", "FL", 28.5383, -81.3792),
    ("Miami", "FL", 25.7617, -80.1918),
    ("Birmingham", "AL", 33.5186, -86.8104),
    ("New Orleans", "LA", 29.9511, -90.0715),
    ("Oklahoma City", "OK", 35.4676, -97.5164),
    ("Little Rock", "AR", 34.7465, -92.2896),
    ("Denver", "CO", 39.7392, -104.9903),
    ("Phoenix", "AZ", 33.4484, -112.0740),
    ("Albuquerque", "NM", 35.0844, -106.6504),
    ("Salt Lake City", "UT", 40.7608, -111.8910),
    ("Las Vegas", "NV", 36.1699, -115.1398),
    ("Los Angeles", "CA", 34.0522, -118.2437),
    ("Ontario", "CA", 34.0633, -117.6509),
    ("Fresno", "CA", 36.7378, -119.7871),
    ("Sacramento", "CA", 38.5816, -121.4944),
    ("Portland", "OR", 45.5152, -122.6784),
    ("Seattle", "WA", 47.6062, -122.3321),
    ("Boise", "ID", 43.6150, -116.2023),
    ("Omaha", "NE", 41.2565, -95.9345),
    ("Des Moines", "IA", 41.5868, -93.6250),
    ("Minneapolis", "MN", 44.9778, -93.2650),
    ("Milwaukee", "WI", 43.0389, -87.9065),
    ("Detroit", "MI", 42.3314, -83.0458),
    ("Grand Rapids", "MI", 42.9634, -85.6681),
    ("Pittsburgh", "PA", 40.4406, -79.9959),
    ("Harrisburg", "PA", 40.2732, -76.8867),
    ("Allentown", "PA", 40.6084, -75.4902),
    ("Newark", "NJ", 40.7357, -74.1724),
    ("Baltimore", "MD", 39.2904, -76.6122),
    ("Richmond", "VA", 37.5407, -77.4360),
    ("Albany", "NY", 42.6526, -73.7562),
    ("Buffalo", "NY", 42.8864, -78.8784),
    ("Hartford", "CT", 41.7658, -72.6734),
    ("Wichita", "KS", 37.6872, -97.3301),
    ("Sioux Falls", "SD", 43.5446, -96.7311),
    ("Fargo", "ND", 46.8772, -96.7898),
)

# The carrier's own terminals (city names must exist in CITIES).
TERMINAL_CITIES: tuple[str, ...] = ("Dallas", "Atlanta", "Joliet", "Kansas City", "Columbus")

# Diesel price offsets by state, in dollars per gallon, relative to the national base.
STATE_FUEL_OFFSET: dict[str, float] = {
    "CA": 1.25,
    "WA": 0.65,
    "OR": 0.45,
    "NV": 0.40,
    "PA": 0.35,
    "NY": 0.40,
    "CT": 0.35,
    "NJ": 0.20,
    "IL": 0.25,
    "MI": 0.15,
    "AZ": 0.20,
    "UT": 0.10,
    "ID": 0.10,
    "MD": 0.15,
    "CO": 0.05,
    "TX": -0.30,
    "OK": -0.25,
    "LA": -0.20,
    "MO": -0.20,
    "AR": -0.15,
    "MS": -0.20,
    "AL": -0.15,
    "GA": -0.10,
    "TN": -0.15,
    "KS": -0.15,
    "NE": -0.10,
    "IA": -0.10,
}

# Relative freight demand by month (Q4 peak, January trough).
SEASONALITY: dict[int, float] = {
    1: 0.80,
    2: 0.86,
    3: 0.95,
    4: 1.00,
    5: 1.05,
    6: 1.04,
    7: 0.96,
    8: 0.98,
    9: 1.00,
    10: 1.08,
    11: 1.17,
    12: 1.10,
}

INDUSTRIES = (
    "food_and_beverage",
    "retail",
    "building_materials",
    "paper_and_packaging",
    "automotive_parts",
    "consumer_goods",
    "chemicals",
    "agriculture",
)

COMMODITIES: dict[str, tuple[str, ...]] = {
    "dry_van": (
        "packaged foods",
        "paper goods",
        "consumer electronics",
        "auto parts",
        "household goods",
        "beverages",
        "plastics",
    ),
    "reefer": ("frozen foods", "fresh produce", "dairy", "meat", "pharmaceuticals"),
    "flatbed": ("lumber", "steel coils", "machinery", "roofing", "pipe"),
}

NAME_PREFIX = (
    "Bluestem",
    "Ironwood",
    "Prairie",
    "Summit",
    "Harbor",
    "Cedar",
    "Redline",
    "Northgate",
    "Silverleaf",
    "Granite",
    "Kestrel",
    "Juniper",
    "Oakmont",
    "Riverbend",
    "Copperline",
    "Westfield",
    "Brightwater",
    "Stonebridge",
    "Maple",
    "Falcon",
    "Driftwood",
    "Lakeshore",
    "Thistle",
    "Highplains",
    "Tallgrass",
    "Sagebrush",
    "Pinecrest",
    "Clearview",
    "Ember",
    "Willow",
)
NAME_NOUN = (
    "Foods",
    "Supply",
    "Packaging",
    "Distribution",
    "Brands",
    "Materials",
    "Provisions",
    "Industries",
    "Goods",
    "Products",
    "Logistics Partners",
    "Manufacturing",
    "Farms",
    "Paper",
    "Plastics",
    "Beverage",
)
NAME_SUFFIX = ("Co.", "Inc.", "LLC", "Group", "Corp.")

CONSIGNEE_PREFIX = (
    "Northgate Grocery",
    "ValueMart",
    "Hometown Hardware",
    "FreshWay",
    "Pantry Plus",
    "BuildRight",
    "Corner Market",
    "MegaSave",
    "Greenleaf Foods",
    "Trailhead Outfitters",
    "Daily Basket",
    "Summit Home",
    "Parkside Pharmacy",
    "Rally Auto",
    "Bayview Wholesale",
)

FIRST_NAMES = (
    "James",
    "Maria",
    "Robert",
    "Linda",
    "Michael",
    "Patricia",
    "David",
    "Jennifer",
    "William",
    "Elizabeth",
    "Carlos",
    "Angela",
    "Daniel",
    "Tanya",
    "Marcus",
    "Rosa",
    "Kevin",
    "Sandra",
    "Brian",
    "Denise",
    "Jose",
    "Keisha",
    "Tyler",
    "Amanda",
    "Luis",
    "Crystal",
    "Derek",
    "Monique",
    "Wayne",
    "Heather",
    "Andre",
    "Shawna",
    "Travis",
    "Lori",
    "Victor",
    "Gloria",
    "Dustin",
    "Yolanda",
    "Ray",
    "Brenda",
)
LAST_NAMES = (
    "Smith",
    "Johnson",
    "Williams",
    "Brown",
    "Jones",
    "Garcia",
    "Miller",
    "Davis",
    "Rodriguez",
    "Martinez",
    "Hernandez",
    "Lopez",
    "Wilson",
    "Anderson",
    "Thomas",
    "Taylor",
    "Moore",
    "Jackson",
    "Martin",
    "Lee",
    "Perez",
    "Thompson",
    "White",
    "Harris",
    "Sanchez",
    "Clark",
    "Ramirez",
    "Lewis",
    "Robinson",
    "Walker",
    "Young",
    "Allen",
    "King",
    "Wright",
    "Scott",
    "Torres",
    "Nguyen",
    "Hill",
    "Flores",
    "Green",
)

TRUCK_MAKES = ("Freightliner", "Kenworth", "Peterbilt", "Volvo", "International", "Mack")


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in statute miles."""
    r = 3958.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(min(1.0, a)))


ROAD_CIRCUITY = 1.18  # road miles are longer than straight-line miles


def road_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Approximate highway miles between two points (rounded to 0.1)."""
    return round(haversine_miles(lat1, lon1, lat2, lon2) * ROAD_CIRCUITY, 1)


def planned_transit_hours(miles: float) -> float:
    """Dispatch planning rule: 47 mph average plus a 10-hour break per 520 miles."""
    return miles / 47.0 + (miles // 520) * 10.0


def next_saturday(d: date) -> date:
    """The Saturday on or after `d` (pay periods end on Saturday)."""
    return d + timedelta(days=(5 - d.weekday()) % 7)


def round_up_to_hour(ts: datetime) -> datetime:
    """Round a timestamp up to the next whole hour (appointments are on the hour)."""
    base = ts.replace(minute=0, second=0, microsecond=0)
    return base if base == ts else base + timedelta(hours=1)


def business_hours(ts: datetime) -> datetime:
    """Move an appointment that falls overnight to 06:00 (most docks close at night)."""
    if ts.hour < 5:
        return ts.replace(hour=6)
    if ts.hour > 21:
        return (ts + timedelta(days=1)).replace(hour=6)
    return ts


def diesel_base_price(d: date) -> float:
    """National average diesel price model: seasonal swing plus a slow drift."""
    day_of_year = d.timetuple().tm_yday
    seasonal = 0.22 * math.sin(2 * math.pi * (day_of_year - 100) / 365.0)
    drift = -0.12 * ((d.year - 2024) + day_of_year / 365.0)
    return 3.95 + seasonal + drift
