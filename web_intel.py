"""
Public-web intelligence for a selected vehicle.

Review pages are discovered with a search engine rather than guessed from
slug patterns, because publisher URLs differ per site and per model year.
Pages are fetched through the same Chrome-impersonating transport the
marketplace scrapers use, which is what gets past Cloudflare on several
Australian motoring sites.

Two kinds of evidence are kept apart on purpose:

* Review prose scores owner sentiment.
* NHTSA recalls and owner complaints feed the frequent-issue panel only.
  They describe faults exclusively, so scoring them would push every
  vehicle's sentiment down regardless of how good the car is.

Sources that 403 or time out are recorded as failures so a thin sample is
never presented as a market-wide survey.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from html import unescape
from typing import Any
from urllib.parse import parse_qs, urljoin, urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

import nhtsa
import web_search
from image_search import fetch_issue_image
from issues import (
    FrequentIssue,
    extract_frequent_issues,
    issues_from_safety_records,
    merge_issues,
)
from scrapers.common import fetch_html as impersonating_fetch
from scrapers.common import mentions_vehicle
from sentiment import (
    AspectScore,
    SentimentReport,
    SourceDocument,
    analyse_documents,
)
from spec_resolver import SpecSheet
from wikipedia_lookup import WikiPage, fetch_wikipedia_page

HEADERS = {"User-Agent": "AussieFleetIntel/1.0 (local vehicle research)"}
TIMEOUT = (4, 8)
ARTICLE_TIMEOUT = 18
MAX_DOC_CHARS = 14000
REVIEW_WORKERS = 8
MAX_PHOTOS = 12
MAX_REVIEW_PAGES = 8


@dataclass
class SourceHit:
    name: str
    url: str
    ok: bool
    note: str = ""


@dataclass
class IssuePhoto:
    url: str
    caption: str
    source: str
    issue: str = ""


@dataclass
class VehicleIntel:
    make: str
    model: str
    description: str
    wiki: WikiPage | None
    sentiment: SentimentReport
    sources: list[SourceHit] = field(default_factory=list)
    image_url: str = ""
    issues: list[FrequentIssue] = field(default_factory=list)
    photos: list[IssuePhoto] = field(default_factory=list)
    recalls: list = field(default_factory=list)
    complaint_count: int = 0
    safety: object | None = None
    years_checked: tuple[int, ...] = ()
    us_market: object | None = None


def _session() -> requests.Session:
    session = requests.Session()
    retries = Retry(
        total=1,
        backoff_factor=0.3,
        status_forcelist=(500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    adapter = HTTPAdapter(max_retries=retries, pool_connections=4, pool_maxsize=8)
    session.mount("https://", adapter)
    session.headers.update(HEADERS)
    return session


_SESSION = _session()


def _paragraph_text(node) -> str:
    parts = [
        paragraph.get_text(" ", strip=True)
        for paragraph in node.find_all(["p", "h2", "h3", "li"])
    ]
    return " ".join(part for part in parts if len(part) > 40)


def _html_soup(html: str):
    """Parse HTML. Returns None if BeautifulSoup is not installed."""
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        return None
    return BeautifulSoup(html, "html.parser")


def _clean_text(html: str) -> str:
    """
    The prose of an article, not the whole page.

    Reading a review page top to bottom yields menus, model line-ups and
    related-article teasers first, so a character cap over the raw page text
    captured almost no opinion. Paragraph text inside the article container is
    extracted instead, which is what the sentiment lexicons are written for.
    """
    soup = _html_soup(html)
    if soup is None:
        return unescape(re.sub(r"<[^>]+>", " ", html))[:MAX_DOC_CHARS]
    for tag in soup(
        ["script", "style", "nav", "footer", "noscript", "aside", "header", "form"]
    ):
        tag.decompose()

    best = ""
    for container in soup.find_all(["article", "main"]):
        text = _paragraph_text(container)
        if len(text) > len(best):
            best = text
    if len(best) < 400:
        body = _paragraph_text(soup)
        if len(body) > len(best):
            best = body
    if len(best) < 200:
        best = soup.get_text(" ", strip=True)

    text = re.sub(r"\s+", " ", unescape(best))
    return text[:MAX_DOC_CHARS]


def _fetch_html(url: str) -> tuple[int, str]:
    """
    Fetches an article page.

    Chrome TLS impersonation is tried first: drive.com.au and several other
    publishers answer 403 to a plain requests handshake and 200 to this one.
    """
    try:
        status, html = impersonating_fetch(url, timeout=ARTICLE_TIMEOUT)
        if status == 200 and html:
            return status, html
    except Exception:
        status = 0
    try:
        response = _SESSION.get(url, timeout=TIMEOUT)
        return response.status_code, response.text or ""
    except Exception:
        return status, ""


def _mentions_vehicle(text: str, make: str, model: str) -> bool:
    """Drops brand-hub pages and unrelated threads that never name this model."""
    return mentions_vehicle(text[:4000], make, model)


def _is_search_index(url: str) -> bool:
    """Search/index URLs yield TOC chrome, not scoreable review prose."""
    if not url:
        return False
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    if any(key in query for key in ("s", "q", "query", "search")):
        return True
    path = parsed.path.lower().rstrip("/")
    return path.endswith("/search") or "/search/" in path


def _keep_document(text: str, hit: SourceHit, make: str, model: str) -> tuple[str, SourceHit]:
    if not text:
        return "", hit
    if _mentions_vehicle(text, make, model):
        return text, hit
    return "", SourceHit(
        hit.name,
        hit.url,
        False,
        "Text did not name this make and model",
    )


_BLOCKED_IMG = ("logo", "sprite", "icon", "pixel", "1x1", "placeholder", "avatar", "spinner", "badge")


def _usable_img(src: str) -> bool:
    if not src or src.startswith("data:"):
        return False
    path = src.split("?")[0].lower()
    if any(bit in path for bit in _BLOCKED_IMG):
        return False
    return path.endswith((".jpg", ".jpeg", ".png", ".webp"))


def _article_images(html: str, page_url: str, source: str, make: str, model: str) -> list[IssuePhoto]:
    soup = _html_soup(html)
    if soup is None:
        return []
    photos: list[IssuePhoto] = []
    seen: set[str] = set()
    model_slug = model.lower().replace(" ", "-")
    make_slug = make.lower().replace(" ", "-")

    def add(url: str, caption: str) -> None:
        absolute = urljoin(page_url, url.strip())
        if not absolute.startswith("http") or absolute in seen or not _usable_img(absolute):
            return
        seen.add(absolute)
        photos.append(
            IssuePhoto(
                url=absolute,
                caption=caption or f"{make} {model} — {source}",
                source=source,
            )
        )

    og = soup.find("meta", property="og:image") or soup.find(
        "meta", attrs={"name": "og:image"}
    )
    if og and og.get("content"):
        add(og["content"], f"{make} {model} — {source}")

    for img in soup.find_all("img"):
        if len(photos) >= 4:
            break
        src = img.get("src") or img.get("data-src") or ""
        alt = " ".join(str(img.get(attr) or "") for attr in ("alt", "title")).strip()
        blob = f"{alt} {src}".lower()
        if mentions_vehicle(alt, make, model) or model_slug in blob or make_slug in blob:
            add(src, alt or f"{make} {model} — {source}")
    return photos[:4]


def _article_extract(name: str, url: str, make: str, model: str) -> tuple[str, SourceHit, list[IssuePhoto]]:
    status, html = _fetch_html(url)
    if status != 200 or len(html) < 800:
        return "", SourceHit(name, url, False, f"HTTP {status or 'failed'}"), []
    text = _clean_text(html)
    if len(text) < 200:
        return "", SourceHit(name, url, False, "Page had no readable article text"), []
    photos = _article_images(html, url, name, make, model)
    return text, SourceHit(name, url, True, f"{len(text):,} characters"), photos


def _review_targets(
    make: str, model: str, year: int | None = None
) -> tuple[list[tuple[str, str]], bool]:
    """
    Review pages that exist, found by searching for this exact vehicle.

    Slug guessing as the primary path was removed: patterns such as
    redbook.com.au/cars/{make}/{model} returned 404 for almost every vehicle,
    and publishers place model years at different points in the path.

    Returns the targets and whether they came from the throttled fallback.
    """
    found = web_search.find_review_pages(make, model, year, limit=MAX_REVIEW_PAGES)
    fallback = not found
    if fallback:
        found = web_search.fallback_review_pages(make, model, year)

    # Launch reviews cover driving and features but rarely long-term
    # reliability or running costs, which left those aspects unscored on most
    # vehicles. An owner-complaint archive discusses exactly that.
    owner_page = _owner_complaints_target(make, model, year)
    if owner_page and all(url != owner_page[1] for _, url in found):
        found = list(found) + [owner_page]

    return found, fallback


def _owner_complaints_target(
    make: str, model: str, year: int | None
) -> tuple[str, str] | None:
    """
    The CarComplaints archive for this vehicle, keyed by its US model name.

    Australian-only nameplates have no entry there, so they are skipped rather
    than requested under a name the site does not carry.
    """
    if not year:
        return None
    match = nhtsa.us_market_name(make, model)
    if not match.available or not match.name:
        return None
    make_part = str(make).strip().replace(" ", "_")
    model_part = str(match.name).strip().replace(" ", "_")
    if not make_part or not model_part:
        return None
    return (
        "CarComplaints",
        f"https://www.carcomplaints.com/{make_part}/{model_part}/{year}/",
    )


def collect_documents(
    make: str, model: str, wiki: WikiPage | None, year: int | None = None
) -> tuple[list[SourceDocument], list[SourceHit], list[IssuePhoto]]:
    documents: list[SourceDocument] = []
    sources: list[SourceHit] = []
    photos: list[IssuePhoto] = []

    if wiki and wiki.extract:
        # Wikipedia is used for the description and hero photo only.
        # Its historical encyclopedic prose must not score owner sentiment.
        sources.append(SourceHit("Wikipedia", wiki.url, True, f"{wiki.title} (description only)"))
        if wiki.image_url:
            photos.append(
                IssuePhoto(
                    url=wiki.image_url,
                    caption=wiki.title,
                    source="Wikipedia",
                )
            )
    else:
        sources.append(SourceHit("Wikipedia", "", False, "No matching encyclopedic page"))

    review_urls, used_fallback = _review_targets(make, model, year)
    if used_fallback:
        sources.append(
            SourceHit(
                "Review search",
                "",
                False,
                "Search engine throttled this request; trying known publisher "
                "URL patterns instead"
                if review_urls
                else "Search engine throttled this request; no review pages resolved",
            )
        )
    source_order = {name: index for index, (name, _) in enumerate(review_urls)}
    extra_hits: list[SourceHit] = []

    with ThreadPoolExecutor(max_workers=REVIEW_WORKERS) as pool:
        futures = [
            pool.submit(_article_extract, name, url, make, model)
            for name, url in review_urls
        ]
        for future in as_completed(futures):
            text, hit, article_photos = future.result()
            text, hit = _keep_document(text, hit, make, model)
            extra_hits.append(hit)
            if text:
                search_index = _is_search_index(hit.url)
                if search_index:
                    # Keep the hit for transparency; do not score TOC/search chrome.
                    extra_hits[-1] = SourceHit(
                        hit.name,
                        hit.url,
                        True,
                        f"{hit.note}; search index (photos only, not scored)"
                        if hit.note
                        else "Search index (photos only, not scored)",
                    )
                documents.append(
                    SourceDocument(
                        text=text,
                        source=hit.name,
                        url=hit.url,
                        scoreable=hit.ok and not search_index,
                    )
                )
            if hit.ok:
                photos.extend(article_photos)

    extra_hits.sort(key=lambda hit: source_order.get(hit.name, 99))
    sources.extend(extra_hits)

    deduped: list[IssuePhoto] = []
    seen_urls: set[str] = set()
    for photo in photos:
        if photo.url in seen_urls:
            continue
        seen_urls.add(photo.url)
        deduped.append(photo)
        if len(deduped) >= MAX_PHOTOS:
            break
    return documents, sources, deduped


def _spec_blurb(sheet: SpecSheet) -> str:
    bits: list[str] = []
    years = sheet.year_range
    if years:
        if sheet.year is not None:
            bits.append(f"figures focus on the {years} model year")
        else:
            bits.append(f"Australian classified listings span {years}")
    body = sheet.get("body_type") or sheet.get("category")
    fuel = sheet.get("fuel_type")
    drive = sheet.get("drivetrain")
    trans = sheet.get("transmission")
    identity = ", ".join(str(part) for part in (body, fuel, drive, trans) if part)
    if identity:
        bits.append(f"typical market examples are {identity}")
    power = sheet.get("power_kw")
    if power:
        ptw = sheet.power_to_weight
        if ptw:
            bits.append(f"a representative variant is rated at {power} kW ({ptw:.0f} kW/t)")
        else:
            bits.append(f"a representative variant is rated at {power} kW")
    econ = sheet.get("fuel_efficiency_l_per_100km")
    if econ:
        bits.append(f"combined consumption around {econ} L/100 km")
    elif sheet.get("fuel_efficiency_kwh_per_100km"):
        bits.append(
            f"rated {sheet.get('fuel_efficiency_kwh_per_100km')} kWh/100 km"
        )
    if not bits:
        return ""
    sentence = "; ".join(bits) + "."
    return sentence[0].upper() + sentence[1:]


def _wiki_lede(extract: str, max_sentences: int = 2) -> str:
    parts = re.split(r"(?<=[.!?])\s+", extract.strip())
    chosen = [part for part in parts if part][:max_sentences]
    return " ".join(chosen)


def compose_description(make: str, model: str, sheet: SpecSheet, wiki: WikiPage | None) -> str:
    """A short owner-facing description. Wikipedia first, specs second. No guesses."""
    paragraphs: list[str] = []
    if wiki and wiki.description:
        paragraphs.append(_wiki_lede(wiki.description))
    spec_line = _spec_blurb(sheet)
    if spec_line:
        paragraphs.append(spec_line)
    if sheet.is_empty:
        paragraphs.append(
            f"This {make} {model} is not in the Australian classified dataset, "
            "so local asking prices, ownership costs and specification gauges "
            "are withheld rather than filled with a generic car."
        )
    elif not paragraphs:
        paragraphs.append(
            f"The {make} {model} is present in the Australian listings dataset, "
            "but no encyclopedic summary was found to describe it."
        )
    return " ".join(paragraphs)


def _vehicle_query(make: str, model: str, year: int | None = None) -> str:
    return f"{year} {make} {model}" if year else f"{make} {model}"


def _newest_year(sheet: SpecSheet) -> int | None:
    """The latest model year on the spec sheet, if it carries one."""
    high = sheet.get("year_max")
    try:
        return int(high) if high else None
    except (TypeError, ValueError):
        return None


def _safety_years(sheet: SpecSheet, year: int | None) -> list[int]:
    """Model years to ask the safety register about."""
    if year is not None:
        return [year]
    low, high = sheet.get("year_min"), sheet.get("year_max")
    if not low or not high:
        return []
    return nhtsa.sample_years(list(range(int(low), int(high) + 1)), None)


def _collect_safety_records(
    make: str, model: str, years: list[int]
) -> tuple[list, list, list[SourceHit], nhtsa.MarketMatch]:
    """Recalls and complaints from NHTSA, with a source row for each call."""
    match = nhtsa.us_market_name(make, model)

    if not match.available:
        # Not a failure: this vehicle was never sold in the United States, so
        # saying so is more useful than an empty panel or a retry.
        return [], [], [
            SourceHit(
                "NHTSA safety register (US)",
                "https://www.nhtsa.gov/recalls",
                False,
                f"Not applicable — {match.note}",
            )
        ], match

    if not years:
        return [], [], [
            SourceHit(
                "NHTSA safety register (US)",
                "https://www.nhtsa.gov/recalls",
                False,
                "No model year available to query",
            )
        ], match

    us_model = match.name
    span = f"{years[0]}" if len(years) == 1 else f"{years[0]}–{years[-1]}"
    queried = f" (queried as {make} {us_model})" if match.aliased else ""

    recalls, recalls_answered = nhtsa.fetch_recalls_with_status(make, us_model, years)
    complaints, complaints_answered = nhtsa.fetch_complaints_with_status(
        make, us_model, years
    )
    reference = nhtsa.vehicle_page_url(make, us_model, years[-1])

    def note(count: int, answered: bool, noun: str) -> str:
        if not answered:
            # A refused request must never be reported as a clean record.
            return "Register did not respond; recall history unknown"
        if count:
            return f"{count} {noun} for {span}{queried}"
        return f"No {noun} recorded for {span}{queried}"

    hits = [
        SourceHit(
            "NHTSA recalls (US)",
            reference,
            bool(recalls),
            note(len(recalls), recalls_answered, "campaigns"),
        ),
        SourceHit(
            "NHTSA owner complaints (US)",
            reference,
            bool(complaints),
            note(len(complaints), complaints_answered, "reports"),
        ),
    ]
    return recalls, complaints, hits, match


def build_vehicle_intel(
    make: str, model: str, sheet: SpecSheet, year: int | None = None
) -> VehicleIntel:
    wiki = fetch_wikipedia_page(make, model)
    # Reviews are written per model year, so "all years" still needs one to
    # search with. Without this the default view fell back to model hub pages
    # and collected far less prose than a year-specific selection did.
    review_year = year or _newest_year(sheet)
    documents, sources, photos = collect_documents(make, model, wiki, year=review_year)
    sentiment = analyse_documents(documents)

    safety_years = _safety_years(sheet, year)
    recalls, complaints, safety_hits, market = _collect_safety_records(
        make, model, safety_years
    )
    sources.extend(safety_hits)

    safety = None
    if safety_years and market.available:
        # Crash stars are published per model year and not every year is
        # tested, so the newest tested year in the range is used rather than
        # insisting on the newest year.
        safety = nhtsa.fetch_safety_rating_for_years(make, market.name, safety_years)
        sources.append(
            SourceHit(
                "NHTSA crash ratings (US)",
                safety.url
                if safety
                else nhtsa.vehicle_page_url(make, market.name, safety_years[-1]),
                bool(safety),
                f"{safety.overall}-star overall, {safety.description}"
                if safety
                else "No crash test published for these model years",
            )
        )

    issues = merge_issues(
        issues_from_safety_records(recalls, complaints),
        extract_frequent_issues(documents),
    )
    label = _vehicle_query(make, model, year)
    for issue in issues[:6]:
        photo_url = fetch_issue_image(make, model, issue.search_terms)
        if photo_url:
            issue.photo_url = photo_url
            photos.append(
                IssuePhoto(
                    url=photo_url,
                    caption=f"{issue.name} — {label}",
                    source="Wikimedia Commons",
                    issue=issue.name,
                )
            )
    return VehicleIntel(
        make=make,
        model=model,
        description=compose_description(make, model, sheet, wiki),
        wiki=wiki,
        sentiment=sentiment,
        sources=sources,
        image_url=(wiki.image_url if wiki else ""),
        issues=issues,
        photos=photos[:MAX_PHOTOS],
        recalls=recalls,
        complaint_count=len(complaints),
        safety=safety,
        years_checked=tuple(safety_years),
        us_market=market,
    )


def rating_rows(report: SentimentReport) -> list[dict[str, Any]]:
    labels = {
        "reliability": "Long-term reliability",
        "serviceability": "Serviceability",
        "performance": "Performance",
        "overall": "Owner sentiment",
    }
    rows = []
    for key, label in labels.items():
        aspect: AspectScore = report.aspects[key]
        rows.append(
            {
                "Aspect": label,
                "Rating": aspect.score,
                "Confidence": aspect.confidence,
                "Evidence hits": aspect.hits,
                "Call": aspect.label,
            }
        )
    return rows
