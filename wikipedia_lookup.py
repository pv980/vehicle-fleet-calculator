"""
Wikipedia lookups used for vehicle photos and encyclopedic descriptions.

A hit is accepted only when the page title actually names this make and model,
so a search for an obscure catalogue entry cannot silently return a different car.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

WIKI_API = "https://en.wikipedia.org/w/api.php"
WIKI_SUMMARY = "https://en.wikipedia.org/api/rest_v1/page/summary/{title}"
HEADERS = {"User-Agent": "AussieFleetIntel/1.0 (local vehicle research)"}
TIMEOUT = (5, 12)


def normalise_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text).casefold())


def vehicle_key(make: str, model: str) -> str:
    make_key, model_key = normalise_key(make), normalise_key(model)
    if model_key.startswith(make_key) and len(model_key) > len(make_key):
        return model_key
    return f"{make_key}{model_key}"


def page_matches_vehicle(title: str, make: str, model: str) -> bool:
    """True when a Wikipedia title is this car, not a city, person, or sibling model."""
    compact = normalise_key(title)
    expected = vehicle_key(make, model)
    if expected and expected in compact:
        return True

    make_key, model_key = normalise_key(make), normalise_key(model)
    if len(model_key) < 3:
        return False
    return make_key in compact and model_key in compact


_VEHICLE_MARKERS = (
    "car",
    "automobile",
    "motor vehicle",
    "suv",
    "pickup",
    "sedan",
    "hatchback",
    "hatch",
    "coupe",
    "crossover",
    "ute",
    "van",
    "wagon",
    "roadster",
    "convertible",
    "mpv",
    "people mover",
    "electric vehicle",
    "truck",
    "supercar",
    "hot hatch",
)


def summary_looks_like_vehicle(summary: dict) -> bool:
    """Rejects city, company, or people pages that happen to share a name."""
    blob = " ".join(
        (
            str(summary.get("description") or ""),
            str(summary.get("extract") or ""),
            str(summary.get("title") or ""),
        )
    ).casefold()
    return any(marker in blob for marker in _VEHICLE_MARKERS)


@dataclass(frozen=True)
class WikiPage:
    title: str
    extract: str
    url: str
    image_url: str
    description: str


def _session() -> requests.Session:
    session = requests.Session()
    retries = Retry(
        total=2,
        backoff_factor=0.4,
        status_forcelist=(500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    adapter = HTTPAdapter(max_retries=retries, pool_connections=4, pool_maxsize=8)
    session.mount("https://", adapter)
    session.headers.update(HEADERS)
    return session


_SESSION = _session()


def _get(url: str, params: dict | None = None) -> dict:
    try:
        response = _SESSION.get(url, params=params, timeout=TIMEOUT)
        if response.status_code != 200:
            return {}
        return response.json()
    except Exception:
        return {}


def _search_titles(make: str, model: str) -> list[str]:
    queries = (
        f"{make} {model}",
        f"{make} {model} car",
        f"{make} {model} automobile",
    )
    titles: list[str] = []
    seen: set[str] = set()
    for query in queries:
        data = _get(
            WIKI_API,
            {
                "action": "query",
                "list": "search",
                "srsearch": query,
                "srlimit": "8",
                "format": "json",
                "utf8": "1",
            },
        )
        for hit in data.get("query", {}).get("search", []):
            title = str(hit.get("title") or "").strip()
            key = title.casefold()
            if title and key not in seen:
                seen.add(key)
                titles.append(title)
        if any(page_matches_vehicle(title, make, model) for title in titles):
            break
    return titles


def _summary(title: str) -> dict:
    from urllib.parse import quote

    return _get(WIKI_SUMMARY.format(title=quote(title, safe="")))


def _full_extract(title: str, limit: int = 8000) -> str:
    data = _get(
        WIKI_API,
        {
            "action": "query",
            "prop": "extracts",
            "explaintext": "1",
            "exsectionformat": "plain",
            "titles": title,
            "format": "json",
            "utf8": "1",
        },
    )
    pages = data.get("query", {}).get("pages", {})
    for page in pages.values():
        extract = str(page.get("extract") or "").strip()
        if extract:
            return extract[:limit]
    return ""


@lru_cache(maxsize=64)
def fetch_wikipedia_page(make: str, model: str) -> WikiPage | None:
    """Returns a Wikipedia page only if the title names this make and model."""
    for title in _search_titles(make, model):
        if not page_matches_vehicle(title, make, model):
            continue

        summary = _summary(title)
        if not summary or summary.get("type") == "disambiguation":
            continue
        if summary.get("title") and not page_matches_vehicle(summary["title"], make, model):
            continue
        if not summary_looks_like_vehicle(summary):
            continue

        extract = str(summary.get("extract") or "").strip()
        long_extract = _full_extract(summary.get("title") or title)
        image = ""
        original = summary.get("originalimage") or {}
        thumb = summary.get("thumbnail") or {}
        image = original.get("source") or thumb.get("source") or ""

        content = (summary.get("content_urls") or {}).get("desktop") or {}
        url = content.get("page") or f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}"

        return WikiPage(
            title=str(summary.get("title") or title),
            extract=long_extract or extract,
            url=url,
            image_url=image,
            description=extract,
        )
    return None
