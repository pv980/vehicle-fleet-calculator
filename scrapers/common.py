"""Shared listing helpers used by the marketplace scrapers."""

from __future__ import annotations

import json
import re
from typing import Any

MIN_PRICE = 1_500
MAX_PRICE = 250_000
MAX_PER_SOURCE = 12

PRICE_RE = re.compile(r"\$?\s*([0-9]{1,3}(?:,[0-9]{3})+|[0-9]{4,6})")

BROWSER_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-AU,en;q=0.9",
    "Cache-Control": "no-cache",
}


def slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")


def format_price(amount: int | float) -> str:
    return f"${int(round(amount)):,}"


def parse_price(raw: Any) -> int | None:
    """Turns '$32,500', 'AU$6,000' or 32500 into an int, or None if unusable."""
    if raw is None:
        return None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        amount = int(round(raw))
        return amount if MIN_PRICE <= amount <= MAX_PRICE else None

    text = str(raw).replace("AU$", "$").replace("A$", "$")
    match = PRICE_RE.search(text)
    if not match:
        return None
    try:
        amount = int(match.group(1).replace(",", ""))
    except ValueError:
        return None
    return amount if MIN_PRICE <= amount <= MAX_PRICE else None


def listing(title: str, price: int, source: str) -> dict:
    return {"Title": " ".join(title.split()), "Price": format_price(price), "Source": source}


def mentions_vehicle(text: str, brand: str, model: str) -> bool:
    """True when title/body names this make and model, not a sibling (CX-3 vs CX-30)."""
    haystack = re.sub(r"[-/]", " ", text.casefold())
    brand_cf = re.sub(r"[-/]", " ", brand.casefold().strip())
    model_cf = re.sub(r"[-/]", " ", model.casefold().strip())
    if not brand_cf or not model_cf:
        return False
    if re.search(rf"(?<![a-z0-9]){re.escape(brand_cf)}(?![a-z0-9])", haystack) is None:
        return False
    return (
        re.search(rf"(?<![a-z0-9]){re.escape(model_cf)}(?![a-z0-9])", haystack) is not None
    )


def unique_listings(rows: list[dict], limit: int = MAX_PER_SOURCE) -> list[dict]:
    seen: set[tuple[str, str]] = set()
    out: list[dict] = []
    for row in rows:
        key = (row["Title"].casefold(), row["Price"])
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
        if len(out) >= limit:
            break
    return out


def fetch_html(url: str, timeout: int = 20) -> tuple[int, str]:
    """
    Fetches a public HTML page.

    Tries Chrome TLS impersonation first, then cloudscraper. Returns
    (status_code, body); body is empty when the request fails outright.
    """
    try:
        from curl_cffi import requests as cf

        response = cf.get(
            url,
            impersonate="chrome",
            headers=BROWSER_HEADERS,
            timeout=timeout,
            allow_redirects=True,
        )
        if response.status_code == 200 and len(response.text) > 1500:
            return response.status_code, response.text
        if response.status_code != 200:
            fallback_status, fallback_body = _fetch_cloudscraper(url, timeout)
            if fallback_status == 200 and len(fallback_body) > len(response.text):
                return fallback_status, fallback_body
            return response.status_code, response.text
        return response.status_code, response.text
    except Exception:
        return _fetch_cloudscraper(url, timeout)


def _fetch_cloudscraper(url: str, timeout: int) -> tuple[int, str]:
    try:
        import cloudscraper

        scraper = cloudscraper.create_scraper(
            browser={"browser": "chrome", "platform": "windows", "desktop": True}
        )
        response = scraper.get(url, headers=BROWSER_HEADERS, timeout=timeout)
        return response.status_code, response.text or ""
    except Exception as exc:
        print(f"[fetch] {url}: {type(exc).__name__}: {exc}")
        return 0, ""


def _walk_json_listings(obj: Any, brand: str, model: str, source: str, found: list[dict]) -> None:
    if len(found) >= MAX_PER_SOURCE * 3:
        return
    if isinstance(obj, dict):
        title = obj.get("name") or obj.get("title") or obj.get("heading") or obj.get("listingTitle")
        offers = obj.get("offers")
        price = obj.get("price") or obj.get("amount")
        if price is None and isinstance(offers, dict):
            price = offers.get("price")
        if title and price:
            amount = parse_price(price)
            if amount and mentions_vehicle(str(title), brand, model):
                found.append(listing(str(title), amount, source))
        for value in obj.values():
            _walk_json_listings(value, brand, model, source, found)
    elif isinstance(obj, list):
        for item in obj:
            _walk_json_listings(item, brand, model, source, found)


def extract_json_listings(html: str, brand: str, model: str, source: str) -> list[dict]:
    found: list[dict] = []
    for raw in re.findall(
        r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>',
        html,
        flags=re.I | re.S,
    ):
        try:
            _walk_json_listings(json.loads(raw), brand, model, source, found)
        except Exception:
            continue

    next_data = re.search(
        r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, flags=re.I | re.S
    )
    if next_data:
        try:
            _walk_json_listings(json.loads(next_data.group(1)), brand, model, source, found)
        except Exception:
            pass
    return found


def extract_html_listings(html: str, brand: str, model: str, source: str) -> list[dict]:
    """Pulls year/title/price triples out of listing-card HTML."""
    model_pat = re.escape(model)
    if len(model) <= 2:
        model_pat = rf"(?<![A-Za-z0-9]){model_pat}(?![A-Za-z0-9])"
    pattern = re.compile(
        rf"(?P<year>(?:19|20)\d{{2}})\s+(?P<title>[^<$]{{0,80}}{re.escape(brand)}[^<$]{{0,60}}{model_pat}[^<$]{{0,50}})"
        rf".{{0,320}}?\$\s?(?P<price>[0-9]{{1,3}}(?:,[0-9]{{3}})+|[0-9]{{4,6}})",
        flags=re.I | re.S,
    )
    found: list[dict] = []
    for match in pattern.finditer(html):
        amount = parse_price(match.group("price"))
        if not amount:
            continue
        title = f"{match.group('year')} {match.group('title')}"
        title = re.sub(r"<[^>]+>", " ", title)
        title = " ".join(title.split())
        if mentions_vehicle(title, brand, model):
            found.append(listing(title[:120], amount, source))
    return found


def listings_from_page(html: str, brand: str, model: str, source: str) -> list[dict]:
    rows = extract_json_listings(html, brand, model, source)
    rows.extend(extract_html_listings(html, brand, model, source))
    return unique_listings(rows)
