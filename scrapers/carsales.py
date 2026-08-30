"""Carsales used-car listings."""

from __future__ import annotations

from urllib.parse import quote

from .common import fetch_html, listings_from_page, slug


def scrape_carsales(brand: str, model: str) -> list:
    make_slug = slug(brand)
    model_slug = slug(model)
    query = quote(f"(And.Make.{brand}._.Model.{model}._.Condition.Used.)", safe="().+_")
    urls = (
        f"https://www.carsales.com.au/cars/{make_slug}/{model_slug}/",
        f"https://www.carsales.com.au/cars/used/{make_slug}/{model_slug}/",
        f"https://www.carsales.com.au/cars/?q={query}",
    )

    listings: list[dict] = []
    last_status = 0
    try:
        for url in urls:
            status, html = fetch_html(url)
            last_status = status
            if status != 200:
                continue
            listings = listings_from_page(html, brand, model, "Carsales")
            if listings:
                break
    except Exception as exc:
        print(f"[Carsales Module Blocked/Error]: {exc}")
        return []

    if last_status and last_status != 200 and not listings:
        print(
            f"[Carsales Module]: HTTP {last_status} — DataDome is blocking this "
            "network. Try again from an Australian connection."
        )
    else:
        print(f"[Carsales Module]: Extracted {len(listings)} listings.")
    return listings
