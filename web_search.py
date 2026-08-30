"""
Finds the review pages that actually exist for a vehicle.

The previous approach guessed slugs such as
``redbook.com.au/cars/toyota/corolla`` and mostly collected 404s and 403s.
Real URLs vary per publisher and per model year
(``carexpert.com.au/toyota/corolla/2019``), so they are discovered with a
keyless search engine instead of assumed.

DuckDuckGo's HTML endpoint is used because it answers a plain POST without a
key or cookie. It replies HTTP 202 with an empty result list when it dislikes
a client's TLS fingerprint, so several Chrome impersonation profiles are tried
before giving up. Results are filtered to motoring publishers and owner
forums; anything else is dropped rather than fetched.
"""

from __future__ import annotations

import json
import re
import time
from functools import lru_cache
from urllib.parse import parse_qs, unquote, urlparse

DDG_HTML = "https://html.duckduckgo.com/html/"

# Successful searches are kept on disk. The engine throttles repeated
# querying, and a review URL does not change from day to day, so a cached
# answer is both kinder to the engine and more reliable than re-asking.
CACHE_FILE = "search_cache.json"
CACHE_TTL_SECONDS = 14 * 24 * 3600

# Engines are tried in order and the first with usable results wins. Relying
# on one was the weakness: DuckDuckGo began refusing this client outright,
# which silently reduced every vehicle to publisher spec pages.
ENGINES: tuple[tuple[str, str, str], ...] = (
    ("Brave", "GET", "https://search.brave.com/search"),
    ("Yahoo", "GET", "https://search.yahoo.com/search"),
    ("DuckDuckGo", "POST", DDG_HTML),
    ("Mojeek", "GET", "https://www.mojeek.com/search"),
)

# Every link on the results page is read, then filtered against the publisher
# whitelist. Matching each engine's own result markup broke whenever a layout
# changed, and the whitelist already discards anything that is not a review.
HREF_RE = re.compile(r'href="(https?://[^"\s]+)"')
# Yahoo wraps destinations in a redirect: .../RU=<encoded>/RK=...
YAHOO_RU_RE = re.compile(r"/RU=([^/]+)/R[KO]=")

# Rotated on an empty 202 reply; a fingerprint being throttled now is often
# fine on the next profile. Kept short: every extra profile is another request
# the user waits on, and if two are refusing, the engine is throttling us.
IMPERSONATIONS = ("chrome120", "chrome124")

HEADERS = {
    "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-AU,en;q=0.9",
}
TIMEOUT = 8

# Whole-vehicle budget for discovery. Without a ceiling, a throttled engine
# turned selecting a new car into a multi-minute stall: three queries, each
# retrying every fingerprint, each waiting out its own timeout.
SEARCH_BUDGET_SECONDS = 25
# Enough publishers to score sentiment without querying further.
ENOUGH_PAGES = 4
# The review query and the reliability query are both always asked; they
# surface different pages and the second is the only one that reliably finds
# long-term ownership commentary.
ALWAYS_RUN_QUERIES = 2

# Once the engine starts refusing, it refuses everything for a while. Retrying
# per vehicle cost 48 seconds each and returned nothing, so a refusal parks
# search for a cooldown and callers go straight to the URL-pattern fallback.
THROTTLE_COOLDOWN_SECONDS = 10 * 60
_throttled_until = 0.0


def throttled() -> bool:
    """True while the engine is known to be refusing requests."""
    return time.monotonic() < _throttled_until


def _mark_throttled() -> None:
    global _throttled_until
    _throttled_until = time.monotonic() + THROTTLE_COOLDOWN_SECONDS

# Publishers worth reading, with the label shown next to a quote.
# Australian outlets first: local reviews describe local variants and pricing.
PUBLISHERS: tuple[tuple[str, str], ...] = (
    ("carexpert.com.au", "CarExpert"),
    ("drive.com.au", "Drive"),
    ("whichcar.com.au", "WhichCar"),
    ("racv.com.au", "RACV"),
    ("caradvice.com.au", "CarAdvice"),
    ("practicalmotoring.com.au", "Practical Motoring"),
    ("carsales.com.au", "Carsales"),
    ("motoring.com.au", "Motoring"),
    ("redbook.com.au", "Redbook"),
    ("wheelsmag.com.au", "Wheels"),
    ("chasingcars.com.au", "Chasing Cars"),
    ("carsguide.com.au", "CarsGuide"),
    ("productreview.com.au", "ProductReview"),
    ("edmunds.com", "Edmunds"),
    ("caranddriver.com", "Car and Driver"),
    ("motortrend.com", "MotorTrend"),
    ("kbb.com", "Kelley Blue Book"),
    ("consumerreports.org", "Consumer Reports"),
    ("cars.com", "Cars.com"),
    ("thecarconnection.com", "The Car Connection"),
    ("carcomplaints.com", "CarComplaints"),
)

_PUBLISHER_LOOKUP = {domain: label for domain, label in PUBLISHERS}

# Never fetch these: paid listings, aggregators and social pages carry no
# review prose and often block automated requests outright.
BLOCKED_HOSTS = (
    "facebook.com",
    "instagram.com",
    "youtube.com",
    "pinterest.",
    "gumtree.com",
    "ebay.",
    "amazon.",
    "wikipedia.org",
    "reddit.com",
)

# These answer 403 to every impersonation profile tried, including a real
# Chrome TLS handshake. They stay in PUBLISHERS so a label still resolves,
# but they are not offered as fetch targets.
HARD_BLOCKED_HOSTS = (
    "carsguide.com.au",
    "productreview.com.au",
)


def publisher_label(url: str) -> str:
    """A readable source name for a result URL."""
    host = (urlparse(url).hostname or "").lower().removeprefix("www.")
    for domain, label in PUBLISHERS:
        if host == domain or host.endswith("." + domain):
            return label
    return host or "Unknown source"


def is_review_publisher(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    if not host or any(blocked in host for blocked in BLOCKED_HOSTS):
        return False
    stripped = host.removeprefix("www.")
    # Staging and preview hosts serve the same article behind an auth wall.
    if stripped.startswith(("staging", "preview", "dev.", "test.")):
        return False
    if any(
        stripped == domain or stripped.endswith("." + domain)
        for domain in HARD_BLOCKED_HOSTS
    ):
        return False
    return any(
        stripped == domain or stripped.endswith("." + domain)
        for domain in _PUBLISHER_LOOKUP
    )


def _result_url(raw: str) -> str:
    """A result href, unwrapped from DuckDuckGo's redirect when present."""
    raw = raw.replace("&amp;", "&")

    # Yahoo hides the destination in a path segment, so it is unwrapped before
    # the URL is decoded as a whole.
    yahoo = YAHOO_RU_RE.search(raw)
    if yahoo:
        return unquote(unquote(yahoo.group(1)))

    href = unquote(raw)
    if href.startswith("//"):
        href = "https:" + href
    parsed = urlparse(href)
    if parsed.hostname and parsed.hostname.endswith("duckduckgo.com"):
        return parse_qs(parsed.query).get("uddg", [""])[0]
    return href


def _read_cache() -> dict:
    try:
        with open(CACHE_FILE, encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _cache_get(query: str) -> tuple[str, ...] | None:
    entry = _read_cache().get(query)
    if not isinstance(entry, dict):
        return None
    if time.time() - float(entry.get("fetched_at", 0)) > CACHE_TTL_SECONDS:
        return None
    urls = entry.get("urls")
    return tuple(urls) if isinstance(urls, list) and urls else None


def _cache_put(query: str, urls: tuple[str, ...]) -> None:
    if not urls:
        return
    cache = _read_cache()
    cache[query] = {"fetched_at": time.time(), "urls": list(urls)}
    try:
        with open(CACHE_FILE, "w", encoding="utf-8") as handle:
            json.dump(cache, handle, indent=1)
    except OSError:
        pass


@lru_cache(maxsize=256)
def search(query: str, limit: int = 12) -> tuple[str, ...]:
    """
    Result URLs for a query, in the order the engine ranked them.

    An empty answer means every impersonation profile was throttled, not that
    the vehicle has no coverage; callers must treat it as "unknown", not "none".
    """
    cached = _cache_get(query)
    if cached is not None:
        return cached

    if throttled():
        return ()

    try:
        from curl_cffi import requests as impersonating
    except Exception:
        return ()

    for engine, method, endpoint in ENGINES:
        for profile in IMPERSONATIONS:
            try:
                if method == "POST":
                    response = impersonating.post(
                        endpoint,
                        data={"q": query},
                        headers=HEADERS,
                        impersonate=profile,
                        timeout=TIMEOUT,
                    )
                else:
                    response = impersonating.get(
                        endpoint,
                        params={"q": query},
                        headers=HEADERS,
                        impersonate=profile,
                        timeout=TIMEOUT,
                    )
            except Exception:
                continue
            if response.status_code != 200:
                continue

            urls = _publisher_urls(response.text or "", limit)
            if urls:
                _cache_put(query, urls)
                return urls

    # No engine returned a usable result. That is every engine refusing this
    # client, not a vehicle without coverage.
    _mark_throttled()
    return ()


def _publisher_urls(html: str, limit: int) -> tuple[str, ...]:
    """Review-publisher URLs from a results page, in ranked order."""
    urls: list[str] = []
    for raw in HREF_RE.findall(html):
        url = _result_url(raw)
        if not url.startswith("http") or url in urls:
            continue
        if not is_review_publisher(url):
            continue
        urls.append(url)
        if len(urls) >= limit:
            break
    return tuple(urls)


def _queries(make: str, model: str, year: int | None) -> list[str]:
    label = f"{year} {make} {model}" if year else f"{make} {model}"
    return [
        f"{label} review australia",
        # Deliberately without the year: long-term reliability is discussed in
        # used-car retrospectives that cover a generation, not one model year.
        f"{make} {model} used car review reliability problems australia",
        f"{make} {model} owner reviews common problems",
    ]


def find_review_pages(
    make: str, model: str, year: int | None = None, limit: int = 8
) -> list[tuple[str, str]]:
    """
    Real review URLs for this vehicle as (source label, url).

    Australian publishers are ranked ahead of overseas ones, and only one
    page per publisher is kept so a single site cannot dominate the corpus.
    """
    ranked: list[tuple[int, str, str]] = []
    seen_urls: set[str] = set()
    seen_labels: set[str] = set()
    deadline = time.monotonic() + SEARCH_BUDGET_SECONDS

    for index, query in enumerate(_queries(make, model, year)):
        # The first two queries always run. Stopping after the first left the
        # reliability-focused query unused, so a car whose generic search
        # returned four showroom pages never got asked about its problems.
        if index >= ALWAYS_RUN_QUERIES and (
            len(ranked) >= ENOUGH_PAGES or time.monotonic() > deadline
        ):
            break
        if time.monotonic() > deadline:
            break
        results = search(query)
        if not results:
            # A query that yields nothing means the engine refused us, so the
            # remaining queries would only repeat the wait.
            break
        for url in results:
            if url in seen_urls or not is_review_publisher(url):
                continue
            label = publisher_label(url)
            if label in seen_labels:
                continue
            host = (urlparse(url).hostname or "").lower()
            priority = 0 if host.endswith(".com.au") else 1
            seen_urls.add(url)
            seen_labels.add(label)
            ranked.append((priority, label, url))

    ranked.sort(key=lambda item: item[0])
    return [(label, url) for _, label, url in ranked[:limit]]


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text).casefold()).strip("-")


def fallback_review_pages(
    make: str, model: str, year: int | None = None
) -> list[tuple[str, str]]:
    """
    Publisher URL patterns to try when the search engine is throttling.

    Only patterns confirmed to resolve are used, and they are a fallback
    rather than the primary path because a pattern that holds for one model
    can still 404 for another. A miss is reported as an unavailable source.
    """
    make_slug, model_slug = _slug(make), _slug(model)
    if not make_slug or not model_slug:
        return []

    targets = []
    if year:
        targets.append(
            ("CarExpert", f"https://www.carexpert.com.au/{make_slug}/{model_slug}/{year}")
        )
        targets.append(
            (
                "Carsales",
                f"https://www.carsales.com.au/research/{make_slug}/{model_slug}/{year}/",
            )
        )
        # Both publishers put the year first in a review slug. Observed on real
        # search results, and they carry far more prose than a model hub page.
        targets.append(
            (
                "Drive",
                f"https://www.drive.com.au/reviews/{year}-{make_slug}-{model_slug}-review/",
            )
        )
        targets.append(
            (
                "WhichCar",
                f"https://www.whichcar.com.au/reviews/{year}-{make_slug}-{model_slug}-review",
            )
        )
    targets.append(
        ("CarExpert", f"https://www.carexpert.com.au/{make_slug}/{model_slug}")
    )
    targets.append(
        ("Carsales", f"https://www.carsales.com.au/research/{make_slug}/{model_slug}/")
    )

    seen_labels: set[str] = set()
    unique: list[tuple[str, str]] = []
    for label, url in targets:
        if label in seen_labels:
            continue
        seen_labels.add(label)
        unique.append((label, url))
    return unique
