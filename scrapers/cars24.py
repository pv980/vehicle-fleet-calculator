"""Cars24 used-car listings (Australia)."""

from __future__ import annotations

from urllib.parse import quote_plus

from .common import fetch_html, listings_from_page, slug


def scrape_cars24(brand: str, model: str) -> list:
    make_slug = slug(brand)
    model_slug = slug(model)
    query = quote_plus(f"{brand} {model}")
    urls = (
        f"https://www.cars24.com/au/buy-used-{make_slug}-{model_slug}-cars/",
        f"https://www.cars24.com/au/buy-used-cars/{make_slug}/{model_slug}/",
        f"https://www.cars24.com/au/buy-used-{make_slug}-cars/?q={query}",
    )

    listings: list[dict] = []
    last_status = 0
    try:
        for url in urls:
            status, html = fetch_html(url)
            last_status = status
            if status != 200:
                continue
            listings = listings_from_page(html, brand, model, "Cars24")
            if listings:
                break
    except Exception as exc:
        print(f"[Cars24 Module Error]: {exc}")
        return []

    if last_status and last_status != 200 and not listings:
        print(
            f"[Cars24 Module]: HTTP {last_status} — the site blocked this "
            "network. Listings from other marketplaces are unchanged."
        )
    else:
        print(f"[Cars24 Module]: Extracted {len(listings)} listings.")
    return listings
