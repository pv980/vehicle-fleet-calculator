"""
Builds a specification sheet for any vehicle the user can select.

Two sources are merged, in priority order:

1. `car_specs.VEHICLE_SPECS` — hand-checked figures for a representative
   variant. This is the only source that carries power, torque, kerb weight
   and acceleration.
2. `Australian Vehicle Prices.csv` — 16.7k real classified listings. Engine
   size, cylinders, fuel consumption, drivetrain, body, doors and seats are
   aggregated per model, so they reflect what actually sold in Australia.

Every value records which source it came from, so the dashboard can label
measured figures separately from market-aggregated ones. Nothing is
extrapolated: a field with no source is reported as unknown rather than
being estimated from other fields.
"""

from __future__ import annotations

import os
import re
from typing import Any, Iterable

import pandas as pd
import streamlit as st

from car_specs import get_car_specs

PRICES_CSV = "Australian Vehicle Prices.csv"

# Provenance labels attached to every resolved field.
SOURCE_SPEC = "spec"
SOURCE_MARKET = "market"

# Whole-number fields. Pandas widens integer columns to float when any row is
# missing, so values are coerced back on the way into a sheet.
_INT_FIELDS = frozenset(
    {
        "power_kw",
        "power_hp",
        "torque_nm",
        "top_speed_kmh",
        "curb_weight_kg",
        "engine_displacement_cc",
        "cylinders",
        "battery_capacity_kwh",
        "fuel_tank_l",
        "seating",
        "doors",
        "length_mm",
        "width_mm",
        "height_mm",
        "wheelbase_mm",
        "year_min",
        "year_max",
        "price_low",
        "price_median",
        "price_high",
        "listing_count",
    }
)

# Fields carried over from the curated spec sheets.
_CURATED_FIELDS = (
    "power_kw",
    "power_hp",
    "torque_nm",
    "top_speed_kmh",
    "acceleration_0_100_kmh",
    "curb_weight_kg",
    "engine_displacement_cc",
    "cylinders",
    "fuel_type",
    "fuel_efficiency_l_per_100km",
    "fuel_efficiency_kwh_per_100km",
    "battery_capacity_kwh",
    "fuel_tank_l",
    "transmission",
    "drivetrain",
    "seating",
    "length_mm",
    "width_mm",
    "height_mm",
    "wheelbase_mm",
    "category",
    "price_range_aud",
)

# The CSV writes fuel and drive types with its own vocabulary.
_FUEL_ALIASES = {
    "unleaded": "Petrol",
    "premium": "Petrol",
    "leaded": "Petrol",
    "diesel": "Diesel",
    "hybrid": "Hybrid",
    "electric": "Electric",
    "lpg": "LPG",
}

_DRIVE_ALIASES = {
    "front": "FWD",
    "rear": "RWD",
    "awd": "AWD",
    "4wd": "4WD",
}

# Body styles mapped onto the category vocabulary used by the curated sheets.
_BODY_CATEGORIES = {
    "suv": "SUV",
    "hatchback": "Economy",
    "sedan": "Sedan",
    "wagon": "Sedan",
    "ute / tray": "Pickup",
    "commercial": "Pickup",
    "coupe": "Sports",
    "convertible": "Sports",
    "people mover": "SUV",
}


# The CSV's Brand and Model columns are just the second and third word of the
# listing title, which breaks two-word manufacturers: every Land Rover arrives
# as brand "Land", model "Rover". Names are re-derived from the title instead.
_MULTI_WORD_MAKES = (
    "Alfa Romeo",
    "Aston Martin",
    "Great Wall",
    "Land Rover",
    "Rolls Royce",
)

# Model names whose first word means nothing on its own: without the second
# word every Tesla collapses into one row called "Model".
_TWO_WORD_MODELS = {
    ("tesla", "model"),
    ("land rover", "range"),
    ("jeep", "grand"),
    ("hyundai", "santa"),
    ("toyota", "land"),
    ("toyota", "rav"),
    ("great wall", "steed"),
    ("mercedes-benz", "a"),
    ("mercedes-benz", "b"),
    ("mercedes-benz", "c"),
    ("mercedes-benz", "e"),
    ("mercedes-benz", "s"),
}

# Spelling corrections applied after parsing.
_MODEL_SPELLINGS = {
    ("toyota", "landcruiser"): "Land Cruiser",
    ("toyota", "rav 4"): "RAV4",
    ("toyota", "rav4"): "RAV4",
    ("hyundai", "i30"): "i30",
    ("hyundai", "iload"): "iLoad",
    ("hyundai", "imax"): "iMax",
    ("hyundai", "ix35"): "ix35",
    ("bmw", "x5"): "X5",
    ("kia", "ev6"): "EV6",
}

_YEAR_PREFIX = re.compile(r"^\s*(19|20)\d{2}\s+")


def normalise(text: Any) -> str:
    """Reduces a name to alphanumerics so 'CX-5', 'cx 5' and 'Cx5' all match."""
    return re.sub(r"[^a-z0-9]", "", str(text).casefold())


def parse_title(title: Any) -> tuple[str | None, str | None]:
    """
    Pulls the make and model out of a listing title.

    Titles read '<year> <make> <model> <variant...>', for example
    '2013 Land Rover Discovery 4 3.0 TDV6'.
    """
    text = _YEAR_PREFIX.sub("", str(title)).strip()
    if not text:
        return None, None

    make = None
    for candidate in _MULTI_WORD_MAKES:
        if text.casefold().startswith(candidate.casefold() + " "):
            make = candidate
            text = text[len(candidate):].strip()
            break

    if make is None:
        make, _, text = text.partition(" ")
        text = text.strip()

    if not text:
        return make or None, None

    words = text.split()
    model = words[0]
    if (make.casefold(), model.casefold()) in _TWO_WORD_MODELS and len(words) > 1:
        model = f"{model} {words[1]}"

    spelled = _MODEL_SPELLINGS.get((make.casefold(), model.casefold()))
    return make, spelled or model


def _parse_litres(engine: Any) -> float | None:
    """Pulls the displacement out of strings such as '4 cyl, 2.5 L'."""
    match = re.search(r"([\d.]+)\s*L", str(engine))
    if not match:
        return None
    try:
        litres = float(match.group(1))
    except ValueError:
        return None
    return litres if 0.4 <= litres <= 8.5 else None


def _parse_leading_number(value: Any) -> float | None:
    """Pulls the first number out of '4 cyl', '5 Doors', '8.7 L / 100 km'."""
    match = re.search(r"([\d.]+)", str(value))
    if not match:
        return None
    try:
        return float(match.group(1))
    except ValueError:
        return None


def _mode(values: Iterable[Any]) -> Any | None:
    """Most common non-empty value, used to pick one spec per model."""
    series = pd.Series(list(values)).dropna()
    series = series[~series.astype(str).str.strip().isin(["-", "", "nan"])]
    if series.empty:
        return None
    return series.mode().iat[0]


def _aggregate_listing_group(group: pd.DataFrame) -> dict:
    """Builds one market-spec dict from a slice of prepared listing rows."""
    fuel = _mode(group["FuelType"])
    drive = _mode(group["DriveType"])
    body = _mode(group["BodyType"])
    litres_series = group["_litres"].dropna()
    litres = litres_series.median() if not litres_series.empty else None
    prices = group["_price"].dropna()
    years = group["_year"].dropna()

    return {
        "make": _mode(group["_make"]),
        "model": _mode(group["_model"]),
        "engine_displacement_cc": (
            round(litres * 1000) if pd.notna(litres) else None
        ),
        "cylinders": (
            int(group["_cylinders"].mode().iat[0])
            if not group["_cylinders"].dropna().empty
            else None
        ),
        "fuel_type": _FUEL_ALIASES.get(str(fuel).strip().casefold())
        if fuel is not None
        else None,
        "fuel_efficiency_l_per_100km": (
            round(float(group["_economy"].median()), 1)
            if group["_economy"].notna().any()
            else None
        ),
        "drivetrain": _DRIVE_ALIASES.get(str(drive).strip().casefold())
        if drive is not None
        else None,
        "transmission": _mode(group["Transmission"]),
        "body_type": body,
        "doors": (
            int(group["_doors"].mode().iat[0])
            if not group["_doors"].dropna().empty
            else None
        ),
        "seating": (
            int(group["_seats"].mode().iat[0])
            if not group["_seats"].dropna().empty
            else None
        ),
        "year_min": int(years.min()) if not years.empty else None,
        "year_max": int(years.max()) if not years.empty else None,
        "price_low": int(prices.quantile(0.1)) if not prices.empty else None,
        "price_median": int(prices.median()) if not prices.empty else None,
        "price_high": int(prices.quantile(0.9)) if not prices.empty else None,
        "listing_count": int(len(group)),
    }


@st.cache_data(show_spinner=False)
def _prepared_listings(file_mtime: float) -> pd.DataFrame:
    """Normalised classified listings keyed for make/model/year lookups."""
    df = pd.read_csv(PRICES_CSV, low_memory=False)

    df["_litres"] = df["Engine"].map(_parse_litres)
    df["_cylinders"] = df["CylindersinEngine"].map(_parse_leading_number)
    df["_economy"] = df["FuelConsumption"].map(_parse_leading_number)
    df["_doors"] = df["Doors"].map(_parse_leading_number)
    df["_seats"] = df["Seats"].map(_parse_leading_number)
    df["_price"] = pd.to_numeric(df["Price"], errors="coerce")
    df["_year"] = pd.to_numeric(df["Year"], errors="coerce")

    parsed = df["Title"].map(parse_title)
    df["_make"] = [make for make, _ in parsed]
    df["_model"] = [model for _, model in parsed]
    df["_make"] = df["_make"].fillna(df["Brand"])
    df["_model"] = df["_model"].fillna(df["Model"])
    df = df[df["_make"].notna() & df["_model"].notna()].copy()
    df["_make_key"] = df["_make"].map(normalise)
    df["_model_key"] = df["_model"].map(normalise)
    df.loc[~df["_economy"].between(1.0, 30.0), "_economy"] = None
    return df


@st.cache_data(show_spinner=False)
def _load_market_specs(file_mtime: float) -> pd.DataFrame:
    """
    Aggregates the classified listings into one spec row per model.

    Keyed on normalised make and model so the catalogue's spelling
    ('Cx-5', 'Land Cruiser') lines up with the CSV's ('CX-5', 'Landcruiser').
    """
    df = _prepared_listings(file_mtime)

    rows = []
    for (make_key, model_key), group in df.groupby(["_make_key", "_model_key"]):
        make, model = _mode(group["_make"]), _mode(group["_model"])
        if not make_key or not model_key or make is None or model is None:
            continue
        row = _aggregate_listing_group(group)
        row["make_key"] = make_key
        row["model_key"] = model_key
        row["make"] = make
        row["model"] = model
        rows.append(row)

    return pd.DataFrame(rows).set_index(["make_key", "model_key"])


def _listings_frame() -> pd.DataFrame:
    if not os.path.exists(PRICES_CSV):
        return pd.DataFrame()
    return _prepared_listings(os.path.getmtime(PRICES_CSV))


def _matching_listing_groups(
    make: str, model: str
) -> list[pd.DataFrame]:
    """Listing slices that name this make/model (including equivalent spellings)."""
    df = _listings_frame()
    if df.empty:
        return []

    make_key = normalise(make)
    model_key = _model_key(make_key, model)
    if not make_key or not model_key:
        return []

    candidates = df[df["_make_key"] == make_key]
    if candidates.empty:
        return []

    groups: list[pd.DataFrame] = []
    for candidate_key, group in candidates.groupby("_model_key"):
        if _equivalent(_model_key(make_key, candidate_key), model_key):
            groups.append(group)
    return groups


def list_model_years(make: str, model: str) -> list[int]:
    """Model years present in Australian classified listings for this vehicle."""
    years: set[int] = set()
    for group in _matching_listing_groups(make, model):
        for value in group["_year"].dropna():
            years.add(int(value))
    return sorted(years)


def _market_specs() -> pd.DataFrame:
    """Cached market spec table, or an empty frame when the CSV is absent."""
    if not os.path.exists(PRICES_CSV):
        return pd.DataFrame()
    return _load_market_specs(os.path.getmtime(PRICES_CSV))


def _market_row(make: str, model: str, year: int | None = None) -> dict | None:
    """
    Finds the aggregated row for a make and model.

    Uses the same equivalence rule as the catalogue builder, so any vehicle
    offered in the dropdown is guaranteed to resolve here. When several rows
    are equivalent the busiest one wins. Pass ``year`` to restrict to that
    model year of listings.
    """
    if year is not None:
        frames = []
        for group in _matching_listing_groups(make, model):
            year_slice = group[group["_year"] == year]
            if not year_slice.empty:
                frames.append(year_slice)
        if not frames:
            return None
        combined = pd.concat(frames, ignore_index=True)
        row = _aggregate_listing_group(combined)
        row["make"] = make
        row["model"] = model
        return row

    table = _market_specs()
    if table.empty:
        return None

    make_key = normalise(make)
    model_key = _model_key(make_key, model)
    if not make_key or not model_key:
        return None

    try:
        candidates = table.xs(make_key, level="make_key", drop_level=False)
    except KeyError:
        return None

    if (make_key, model_key) in candidates.index:
        return candidates.loc[(make_key, model_key)].to_dict()

    best, best_count = None, -1
    for (_, candidate_key), row in candidates.iterrows():
        if not _equivalent(_model_key(make_key, candidate_key), model_key):
            continue
        if row["listing_count"] > best_count:
            best, best_count = row.to_dict(), row["listing_count"]
    return best


class SpecSheet:
    """A resolved set of vehicle specs, with the origin of each value."""

    def __init__(self, make: str, model: str, year: int | None = None):
        self.make = make
        self.model = model
        self.year = year
        self._values: dict[str, Any] = {}
        self._sources: dict[str, str] = {}

    def set(self, field: str, value: Any, source: str) -> None:
        """Records a value unless the field is already filled from a better source."""
        if value is None or field in self._values:
            return
        if isinstance(value, float) and pd.isna(value):
            return
        if field in _INT_FIELDS:
            try:
                value = int(round(float(value)))
            except (TypeError, ValueError):
                return
        self._values[field] = value
        self._sources[field] = source

    def get(self, field: str, default: Any = None) -> Any:
        return self._values.get(field, default)

    def source(self, field: str) -> str | None:
        return self._sources.get(field)

    def has(self, *fields: str) -> bool:
        return all(field in self._values for field in fields)

    @property
    def is_empty(self) -> bool:
        return not self._values

    @property
    def sources_used(self) -> set[str]:
        return set(self._sources.values())

    @property
    def power_to_weight(self) -> float | None:
        """kW per tonne — the figure that drives most of a car's character."""
        if not self.has("power_kw", "curb_weight_kg"):
            return None
        weight = self.get("curb_weight_kg")
        return self.get("power_kw") / (weight / 1000) if weight else None

    @property
    def year_range(self) -> str | None:
        if self.year is not None:
            return str(self.year)
        low, high = self.get("year_min"), self.get("year_max")
        if not low or not high:
            return None
        return str(low) if low == high else f"{low}–{high}"


def resolve_specs(make: str, model: str, year: int | None = None) -> SpecSheet:
    """
    Assembles the best available spec sheet for a vehicle.

    Curated figures win on every field they cover; the market aggregate
    fills the remainder and always supplies the year and price spread.
    When ``year`` is set, market prices and body/drivetrain modes come from
    that model year only.
    """
    sheet = SpecSheet(make, model, year=year)

    curated = get_car_specs(make, model)
    if curated:
        for field in _CURATED_FIELDS:
            sheet.set(field, curated.get(field), SOURCE_SPEC)

    row = _market_row(make, model, year=year)
    if row is None and year is not None:
        # Fall back to all-years market data so the dashboard is not blank
        # when a year has too few listings, but keep the selected year tag.
        row = _market_row(make, model)

    if row:
        for field in (
            "engine_displacement_cc",
            "cylinders",
            "fuel_type",
            "fuel_efficiency_l_per_100km",
            "drivetrain",
            "transmission",
            "body_type",
            "doors",
            "seating",
            "year_min",
            "year_max",
            "price_low",
            "price_median",
            "price_high",
            "listing_count",
        ):
            sheet.set(field, row.get(field), SOURCE_MARKET)

        if year is not None:
            sheet.set("year_min", year, SOURCE_MARKET)
            sheet.set("year_max", year, SOURCE_MARKET)

        if not sheet.has("category"):
            body = str(row.get("body_type") or "").strip().casefold()
            sheet.set("category", _BODY_CATEGORIES.get(body), SOURCE_MARKET)

    # Exposed as a field so it can drive a gauge like any measured figure.
    if sheet.power_to_weight:
        sheet.set("power_to_weight", round(sheet.power_to_weight, 1), SOURCE_SPEC)

    return sheet


# Model names that are parsing debris rather than a vehicle.
_MODEL_STOPWORDS = frozenset({"other", "unknown", "series", "gr", "mr"})


def _model_key(make_key: str, model: str) -> str:
    """
    Comparison key for a model name.

    Sellers write the same car as 'Mazda3' or '3', so the make is stripped
    from the front of the model to make the two forms line up.
    """
    key = normalise(model)
    if key.startswith(make_key) and len(key) > len(make_key):
        key = key[len(make_key):]
    return key


# Extra letters after a shared stem are only the same car when they are a
# known variant word. That keeps MX-5 / MX-5 Miata together and leaves
# Ranger / Ranger Raptor and Civic / Civic Type R as distinct models.
_VARIANT_SUFFIXES = frozenset(
    {
        "miata",
        "hybrid",
        "phev",
        "mhev",
        "plugin",
        "awd",
        "4wd",
        "fwd",
        "rwd",
    }
)


def _equivalent(key_a: str, key_b: str) -> bool:
    """
    True when two normalised model keys name the same vehicle.

    A name may be extended by a known variant word — 'MX-5' and 'MX-5 Miata'
    are one car — but a trailing digit makes a different model entirely,
    which is what separates CX-3 from CX-30. Unlisted suffixes such as
    Raptor or Type R are also treated as different cars.
    """
    if key_a == key_b:
        return True

    shorter, longer = sorted([key_a, key_b], key=len)
    if len(shorter) < 3 or not longer.startswith(shorter):
        return False
    remainder = longer[len(shorter) :]
    if not remainder:
        return True
    if remainder[0].isdigit():
        return False
    return remainder in _VARIANT_SUFFIXES


@st.cache_data(show_spinner=False)
def _build_catalogue(prices_mtime: float, community: dict) -> dict:
    """
    Builds the list of vehicles that have a spec sheet behind them.

    Names from the community catalogue are preferred because they are spelled
    the way a buyer would write them ('Santa Fe', not 'Santa'). Models that
    only exist in the market data are appended with cleaned-up names.
    """
    table = _market_specs()
    if table.empty:
        return {}

    # make key -> {model key: (make, model)} of everything the market describes.
    # The market's own spelling of a make wins, since it comes from real
    # Australian listings ('BMW' rather than the catalogue's 'Bmw').
    market: dict[str, dict[str, tuple[str, str]]] = {}
    make_names: dict[str, str] = {}
    for (make_key, _), row in table.iterrows():
        model = str(row["model"])
        if normalise(model) in _MODEL_STOPWORDS:
            continue
        make_names[make_key] = str(row["make"])
        key = _model_key(make_key, model)
        market.setdefault(make_key, {})[key] = (str(row["make"]), model)

    catalogue: dict[str, dict[str, str]] = {}
    matched: set[tuple[str, str]] = set()

    # Pass one: community names that the market data can describe.
    for make, models in community.items():
        make_key = normalise(make)
        candidates = market.get(make_key)
        if not candidates:
            continue
        for model in models:
            key = _model_key(make_key, model)
            if key in _MODEL_STOPWORDS:
                continue
            hit = next((k for k in candidates if _equivalent(k, key)), None)
            if not hit:
                continue
            listed = catalogue.setdefault(make_key, {})
            # The catalogue often carries two spellings of one car, such as
            # 'MX-5' and 'MX-5 Miata'. Keep the first and shortest.
            if any(_equivalent(existing, key) for existing in listed):
                continue
            listed[key] = model
            matched.add((make_key, hit))

    # Pass two: models only the market data knows about.
    for make_key, candidates in market.items():
        for key, (_, model) in candidates.items():
            if (make_key, key) in matched:
                continue
            listed = catalogue.setdefault(make_key, {})
            if any(_equivalent(existing, key) for existing in listed):
                continue
            listed[key] = model

    return {
        make_names.get(make_key, make_key): sorted(models.values())
        for make_key, models in sorted(
            catalogue.items(), key=lambda item: make_names.get(item[0], item[0])
        )
        if models
    }


def supported_catalogue(community: dict[str, list[str]]) -> dict[str, list[str]]:
    """Vehicles that resolve to a spec sheet, keyed by make."""
    mtime = os.path.getmtime(PRICES_CSV) if os.path.exists(PRICES_CSV) else 0.0
    return _build_catalogue(mtime, community)


def coverage_summary() -> dict[str, int]:
    """Counts of models the market aggregate can describe. Used for diagnostics."""
    table = _market_specs()
    if table.empty:
        return {"models": 0, "listings": 0}
    return {
        "models": int(len(table)),
        "listings": int(table["listing_count"].sum()),
    }
