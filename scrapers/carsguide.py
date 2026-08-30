"""CarsGuide used-car listings."""

from __future__ import annotations

from .common import fetch_html, listings_from_page, slug


def scrape_carsguide(brand: str, model: str) -> list:
    make_slug = slug(brand)
    model_slug = slug(model)
    urls = (
        f"https://www.carsguide.com.au/buy-a-car/{make_slug}/{model_slug}",
        f"https://www.carsguide.com.au/buy-a-car/used/{make_slug}/{model_slug}",
    )

    listings: list[dict] = []
    last_status = 0
    try:
        for url in urls:
            status, html = fetch_html(url)
            last_status = status
            if status != 200:
                continue
            listings = listings_from_page(html, brand, model, "CarsGuide")
            if listings:
                break
    except Exception as exc:
        print(f"[CarsGuide Module Error]: {exc}")
        return []

    if last_status and last_status != 200 and not listings:
        print(
            f"[CarsGuide Module]: HTTP {last_status} — the site is blocking this "
            "network (Peakhour). Try again from an Australian connection."
        )
    else:
        print(f"[CarsGuide Module]: Successfully extracted {len(listings)} listings.")
    return listings
