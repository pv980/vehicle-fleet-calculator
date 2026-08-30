"""Facebook Marketplace listings for Australian cities."""

from __future__ import annotations

import json
import re
from urllib.parse import quote

from .common import listing, mentions_vehicle, parse_price, unique_listings

# Public marketplace search pages for the largest Australian metros.
MARKET_CITIES = ("sydney", "melbourne", "brisbane", "perth", "adelaide")

TITLE_RE = re.compile(r'\\?"marketplace_listing_title\\?":\\?"(?P<title>(?:\\.|[^"\\])*)"')
PRICE_NEAR_RE = re.compile(r'\\?"formatted_amount\\?":\\?"(?P<price>AU\\?\$[^"\\]+)"')
AMOUNT_NEAR_RE = re.compile(r'\\?"amount\\?":\\?"(?P<amount>[0-9.]+)"')


def _decode(value: str) -> str:
    try:
        return json.loads(f'"{value}"')
    except Exception:
        return value.replace(r"\/", "/").replace(r"\$", "$")


def _parse_page(html: str, brand: str, model: str) -> list[dict]:
    rows: list[dict] = []
    for match in TITLE_RE.finditer(html):
        title = " ".join(_decode(match.group("title")).split())
        if not mentions_vehicle(title, brand, model):
            continue

        before = html[max(0, match.start() - 1600) : match.start()]
        after = html[match.end() : match.end() + 900]
        price_match = list(PRICE_NEAR_RE.finditer(before))
        amount = parse_price(_decode(price_match[-1].group("price"))) if price_match else None
        if amount is None:
            amount_match = list(AMOUNT_NEAR_RE.finditer(before))
            amount = parse_price(amount_match[-1].group("amount")) if amount_match else None
        if amount is None:
            continue

        subtitle = re.search(
            r'\\?"subtitle\\?":\\?"(?P<sub>(?:\\.|[^"\\])*)"', after
        )
        if subtitle:
            extra = _decode(subtitle.group("sub")).strip()
            if extra and extra.casefold() not in title.casefold():
                title = f"{title} ({extra})"

        rows.append(listing(title, amount, "Facebook Marketplace"))
    return rows


def scrape_facebook(brand: str, model: str) -> list:
    query = quote(f"{brand} {model}")
    rows: list[dict] = []

    try:
        from curl_cffi import requests as cf
    except Exception as exc:
        print(f"[Facebook Module Error]: {exc}")
        return []

    for city in MARKET_CITIES:
        url = (
            f"https://www.facebook.com/marketplace/{city}/search/"
            f"?query={query}&exact=false"
        )
        try:
            response = cf.get(
                url,
                impersonate="chrome",
                timeout=20,
                headers={
                    "Accept-Language": "en-AU,en;q=0.9",
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                },
            )
        except Exception as exc:
            print(f"[Facebook Module]: {city} failed ({type(exc).__name__}: {exc})")
            continue

        if response.status_code != 200:
            print(f"[Facebook Module]: {city} HTTP {response.status_code}")
            continue

        rows.extend(_parse_page(response.text, brand, model))
        if len(unique_listings(rows)) >= 12:
            break

    listings = unique_listings(rows)
    print(f"[Facebook Module]: Extracted {len(listings)} listings.")
    return listings
