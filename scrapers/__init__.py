import os

import pandas as pd

from .cars24 import scrape_cars24
from .carsales import scrape_carsales
from .carsguide import scrape_carsguide
from .common import mentions_vehicle, unique_listings
from .facebook import scrape_facebook

COMBINED_LIMIT = 48
# Resolved against this package so a scrape writes to the same file the app
# reads regardless of the directory Streamlit was launched from.
LISTINGS_CSV = os.path.join(os.path.dirname(os.path.dirname(__file__)), "live_scraped_cars.csv")


def scrape_all_sources(brand: str, model: str, year: int | None = None) -> int:
    all_listings = []
    for scraper in (scrape_carsguide, scrape_cars24, scrape_carsales, scrape_facebook):
        all_listings.extend(scraper(brand, model))

    all_listings = [
        row
        for row in all_listings
        if mentions_vehicle(str(row.get("Title", "")), brand, model)
    ]
    if year is not None:
        year_token = str(year)
        all_listings = [
            row
            for row in all_listings
            if year_token in str(row.get("Title", ""))
        ]
    all_listings = unique_listings(all_listings, limit=COMBINED_LIMIT)

    if not all_listings:
        return 0

    _append_listings(pd.DataFrame(all_listings))
    return len(all_listings)


def _append_listings(fresh: pd.DataFrame) -> None:
    """
    Adds this scrape to the stored listings instead of replacing them.

    Overwriting meant scraping a second vehicle erased the first, so the
    market-price tab showed "No data" for every car except the most recent
    scrape. Rows for the vehicles in this scrape are refreshed; everything
    else is left alone.
    """
    combined = fresh
    if os.path.exists(LISTINGS_CSV):
        try:
            existing = pd.read_csv(LISTINGS_CSV)
        except Exception:
            existing = pd.DataFrame()
        if not existing.empty:
            combined = pd.concat([existing, fresh], ignore_index=True)

    subset = [column for column in ("Title", "Price", "Source") if column in combined.columns]
    if subset:
        combined = combined.drop_duplicates(subset=subset, keep="last")
    combined.to_csv(LISTINGS_CSV, index=False)
