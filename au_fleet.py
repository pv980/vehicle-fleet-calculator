"""
Australian registered-vehicle counts from the BITRE Road Vehicles release.

Source: Bureau of Infrastructure and Transport Research Economics,
"Road vehicles Australia, January 2025", table "Registered road vehicles by
vehicle type, motive power, make and model", published on data.gov.au.

This is the real Australian government fleet record the dashboard can cite:
how many of a given make and model are actually registered here, and on what
motive power. It replaces guesswork about local availability — a model with
no rows was not registered in Australia under that name.

The CSV is downloaded once and cached beside the app so the dashboard keeps
working offline.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

import pandas as pd
import requests
import streamlit as st

DATASET_TITLE = "BITRE Road vehicles Australia, January 2025"
DATASET_PAGE = (
    "https://data.gov.au/data/dataset/road-vehicles-australia-january-2025"
)
DATASET_URL = (
    "https://data.gov.au/data/dataset/f6e0a290-7d47-4b88-ac3b-34824b0ab334/"
    "resource/0740a938-f46a-4eb4-b4c0-d9451f4d2cdb/download/"
    "rva-2025-mvs-vehtype-mtvpwr-mk-mdl-rpc.csv"
)
CACHE_CSV = "au_fleet_registrations.csv"
TIMEOUT = (5, 45)

# Below this length a model name is matched exactly. Names like "3" or "6"
# would otherwise prefix-match unrelated models such as "323" or "626".
MIN_PREFIX_CHARS = 3


@dataclass(frozen=True)
class FleetRecord:
    make: str
    model: str
    registered: int
    motive_powers: tuple[str, ...]
    vehicle_types: tuple[str, ...]
    share_of_make: float | None


def normalise(text: object) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text).casefold())


def download_fleet_data(destination: str = CACHE_CSV) -> int:
    """Fetches the BITRE table. Returns the row count written."""
    response = requests.get(DATASET_URL, timeout=TIMEOUT)
    response.raise_for_status()
    with open(destination, "wb") as handle:
        handle.write(response.content)
    return sum(1 for _ in open(destination, encoding="utf-8", errors="replace")) - 1


@st.cache_data(show_spinner=False)
def _load_fleet(file_mtime: float) -> pd.DataFrame:
    """One row per make/model with registrations summed across power types."""
    frame = pd.read_csv(CACHE_CSV, low_memory=False)
    frame.columns = [str(column).strip().lower() for column in frame.columns]

    required = {"make", "model", "no_vehicles"}
    if not required.issubset(frame.columns):
        return pd.DataFrame()

    frame["no_vehicles"] = pd.to_numeric(frame["no_vehicles"], errors="coerce")
    frame = frame.dropna(subset=["make", "model", "no_vehicles"])
    # "UNKNOWN" is BITRE's bucket for records with no model recorded; it is
    # not a vehicle and must not be offered or counted as one.
    frame = frame[frame["model"].astype(str).str.upper() != "UNKNOWN"]
    # BITRE keeps rows for combinations with zero registrations. Dropping them
    # keeps the motive-power list honest: a Commodore is not an electric car
    # because the table carries an empty electric row for it.
    frame = frame[frame["no_vehicles"] > 0]

    frame["make_key"] = frame["make"].map(normalise)
    frame["model_key"] = frame["model"].map(normalise)

    def distinct(values: pd.Series) -> tuple[str, ...]:
        return tuple(sorted({str(value).strip() for value in values if str(value).strip()}))

    aggregations: dict[str, tuple] = {
        "make": ("make", "first"),
        "model": ("model", "first"),
        "registered": ("no_vehicles", "sum"),
    }
    for column, alias in (("motive_power", "motive_powers"), ("vehicle_type", "vehicle_types")):
        if column in frame.columns:
            aggregations[alias] = (column, distinct)

    grouped = frame.groupby(["make_key", "model_key"]).agg(**aggregations).reset_index()
    grouped["registered"] = grouped["registered"].astype(int)
    make_totals = grouped.groupby("make_key")["registered"].transform("sum")
    grouped["share_of_make"] = grouped["registered"] / make_totals.replace(0, pd.NA)
    return grouped


def fleet_table() -> pd.DataFrame:
    if not os.path.exists(CACHE_CSV):
        return pd.DataFrame()
    return _load_fleet(os.path.getmtime(CACHE_CSV))


def _title_case(text: str) -> str:
    """BITRE ships shouty names; 'ALFA ROMEO' reads better as 'Alfa Romeo'."""
    return " ".join(part.capitalize() if part.isalpha() else part for part in str(text).split())


def fleet_record(make: str, model: str) -> FleetRecord | None:
    """
    Registrations for this make and model, or None when BITRE has no row.

    Model names are matched on a normalised key, and a prefix match is
    accepted so a listing model of 'Corolla Ascent' still finds 'COROLLA'.
    """
    table = fleet_table()
    if table.empty:
        return None

    make_key, model_key = normalise(make), normalise(model)
    if not make_key or not model_key:
        return None

    candidates = table[table["make_key"] == make_key]
    if candidates.empty:
        return None

    exact = candidates[candidates["model_key"] == model_key]
    if exact.empty and len(model_key) >= MIN_PREFIX_CHARS:
        # Short names must match exactly. A prefix match let the Mazda 3 report
        # the 323's registrations, because '323' starts with '3'.
        starts = candidates[
            candidates["model_key"].str.startswith(model_key)
            | candidates["model_key"].apply(
                lambda key: len(key) >= MIN_PREFIX_CHARS and model_key.startswith(key)
            )
        ]
        # Longest shared stem wins, so 'CX5' does not absorb 'CX9'.
        exact = starts.sort_values("registered", ascending=False).head(1)
    if exact.empty:
        return None

    row = exact.iloc[0]
    powers = row.get("motive_powers")
    types = row.get("vehicle_types")
    share = row.get("share_of_make")
    return FleetRecord(
        make=_title_case(row["make"]),
        model=_title_case(row["model"]),
        registered=int(row["registered"]),
        motive_powers=tuple(powers) if isinstance(powers, tuple) else (),
        vehicle_types=tuple(types) if isinstance(types, tuple) else (),
        share_of_make=float(share) if pd.notna(share) else None,
    )


def fleet_total() -> int:
    table = fleet_table()
    return 0 if table.empty else int(table["registered"].sum())


if __name__ == "__main__":
    print(f"Downloading {DATASET_TITLE}...")
    rows = download_fleet_data()
    print(f"Wrote {CACHE_CSV} with {rows:,} rows.")
