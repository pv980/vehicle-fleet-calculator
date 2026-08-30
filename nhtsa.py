"""
Vehicle safety records from the US NHTSA public APIs.

These endpoints need no API key and answer for a specific make, model and
model year:

* recalls      — https://api.nhtsa.gov/recalls/recallsByVehicle
* complaints   — https://api.nhtsa.gov/complaints/complaintsByVehicle
* crash stars  — https://api.nhtsa.gov/SafetyRatings/...

NHTSA is a United States regulator. Most platform-level faults (airbags,
fuel pumps, transmissions) are shared with the Australian delivery of the
same generation, but a campaign number is *not* proof of an Australian
recall. Everything surfaced from here must be labelled as US NHTSA data so
the dashboard never implies an Australian government record.

Recalls and complaints describe faults only, so they feed the frequent-issue
panel. They are deliberately kept out of the sentiment corpus: a body of
complaint reports carries no positive opinions and would drag every owner
rating down.
"""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from functools import lru_cache

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

def _key(make: str, model: str) -> tuple[str, str]:
    return (
        re.sub(r"[^a-z0-9]", "", str(make).casefold()),
        re.sub(r"[^a-z0-9]", "", str(model).casefold()),
    )


# Australian nameplates that NHTSA lists under a different model name. Each
# entry is the same vehicle on the same platform, verified by querying the
# register for both names. Spelling-only differences are included because the
# API matches the model string literally.
#
# Deliberately absent: HiLux is not mapped to Tacoma. The register answers for
# Tacoma, but it is a different North American model on a different chassis,
# so using its recalls would attribute faults this car never had.
US_MODEL_ALIASES: dict[tuple[str, str], tuple[str, str]] = {
    ("mazda", "3"): ("Mazda3", "NHTSA lists this model as Mazda3"),
    ("mazda", "2"): ("Mazda2", "NHTSA lists this model as Mazda2"),
    ("mazda", "6"): ("Mazda6", "NHTSA lists this model as Mazda6"),
    ("toyota", "landcruiser"): ("Land Cruiser", "NHTSA spells this Land Cruiser"),
    ("hyundai", "i30"): (
        "Elantra GT",
        "the i30 hatch was sold in the United States as the Elantra GT",
    ),
    ("nissan", "xtrail"): (
        "Rogue",
        "the X-Trail is sold in the United States as the Rogue",
    ),
    ("kia", "cerato"): ("Forte", "the Cerato is sold in the United States as the Forte"),
    ("nissan", "navara"): (
        "Frontier",
        "the Navara is sold in the United States as the Frontier",
    ),
    ("toyota", "kluger"): (
        "Highlander",
        "the Kluger is sold in the United States as the Highlander",
    ),
    ("subaru", "liberty"): (
        "Legacy",
        "the Liberty is sold in the United States as the Legacy",
    ),
    ("honda", "jazz"): ("Fit", "the Jazz is sold in the United States as the Fit"),
    ("kia", "carnival"): (
        "Sedona",
        "the Carnival was sold in the United States as the Sedona",
    ),
}

# Brands with no United States passenger presence, so the register holds
# nothing for any of their models.
NOT_SOLD_MAKES: dict[str, str] = {
    "holden": "Holden was a General Motors brand sold only in Australia and New Zealand",
    "isuzu": "Isuzu withdrew its ute and passenger range from the United States in 2009",
    "ssangyong": "SsangYong has never sold passenger vehicles in the United States",
    "greatwall": "Great Wall does not sell vehicles in the United States",
    "haval": "Haval does not sell vehicles in the United States",
    "ldv": "LDV does not sell vehicles in the United States",
}

# Models never sold in the United States under any name. Listing them means
# the dashboard can say why there is no record instead of showing a blank.
NOT_SOLD_MODELS: dict[tuple[str, str], str] = {
    ("toyota", "hilux"): (
        "the HiLux has never been sold in the United States. The Tacoma is a "
        "different model on a different chassis, so its records are not borrowed"
    ),
    ("toyota", "prado"): "the LandCruiser Prado was not sold in the United States",
    ("ford", "falcon"): "the Falcon was built for Australia and never sold in the United States",
    ("ford", "territory"): "the Territory was an Australian-only model",
    ("mitsubishi", "triton"): "the Triton was not sold in the United States",
    ("mitsubishi", "pajero"): "the Pajero left the United States market in 2006 as the Montero",
    ("mazda", "bt50"): "the BT-50 was not sold in the United States",
    ("volkswagen", "amarok"): "the Amarok was not sold in the United States",
    ("nissan", "patrol"): "the Patrol is not sold in the United States under that name",
    ("suzuki", "swift"): "Suzuki withdrew from the United States market in 2013",
}


@dataclass(frozen=True)
class MarketMatch:
    """Which model name to query, and why."""

    name: str | None
    note: str = ""
    aliased: bool = False

    @property
    def available(self) -> bool:
        return self.name is not None


def us_market_name(make: str, model: str) -> MarketMatch:
    """
    The NHTSA model name for an Australian nameplate.

    Returns an unavailable match for vehicles that were never sold in the
    United States, so the caller can explain the gap rather than reporting a
    lookup failure.
    """
    key = _key(make, model)

    reason = NOT_SOLD_MAKES.get(key[0])
    if reason:
        return MarketMatch(None, reason)

    reason = NOT_SOLD_MODELS.get(key)
    if reason:
        return MarketMatch(None, reason)

    alias = US_MODEL_ALIASES.get(key)
    if alias:
        return MarketMatch(alias[0], alias[1], aliased=True)

    return MarketMatch(model)


RECALLS_URL = "https://api.nhtsa.gov/recalls/recallsByVehicle"
COMPLAINTS_URL = "https://api.nhtsa.gov/complaints/complaintsByVehicle"
RATINGS_URL = "https://api.nhtsa.gov/SafetyRatings"

HEADERS = {"User-Agent": "AussieFleetIntel/1.0 (local vehicle research)"}
TIMEOUT = (5, 15)

# A model year is required by the API, so an "all years" view samples a
# bounded window rather than firing one request per year in the dataset.
MAX_YEARS_SAMPLED = 6
MAX_COMPLAINTS = 60
WORKERS = 6

# Crash ratings cost two requests per model year, but the years are queried
# concurrently, so covering the whole sampled range costs no extra wall time.
# Capping this at three years hid the Ranger's rating, which was published for
# an earlier year in the range.
MAX_RATING_YEARS = MAX_YEARS_SAMPLED


def _session() -> requests.Session:
    session = requests.Session()
    retries = Retry(
        total=1,
        backoff_factor=0.3,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    session.mount("https://", HTTPAdapter(max_retries=retries, pool_maxsize=8))
    session.headers.update(HEADERS)
    return session


_SESSION = _session()

# Successful answers only. Keyed by endpoint, make, model and year.
_MEMO: dict[tuple, tuple] = {}


@dataclass(frozen=True)
class Recall:
    campaign: str
    component: str
    summary: str
    consequence: str
    remedy: str
    reported: str
    year: int
    url: str


@dataclass(frozen=True)
class Complaint:
    odi: str
    component: str
    summary: str
    filed: str
    year: int
    crash: bool
    fire: bool
    url: str


@dataclass(frozen=True)
class SafetyRating:
    overall: str
    frontal: str
    side: str
    rollover: str
    description: str
    url: str


def _get(url: str, params: dict | None = None) -> dict | None:
    """
    The decoded payload, or None when the request itself failed.

    The distinction matters: the register rate-limits bulk querying, and
    treating a refusal as an empty result made the dashboard state that a
    vehicle had no recalls when it simply had not been told.
    """
    try:
        response = _SESSION.get(url, params=params, timeout=TIMEOUT)
    except Exception:
        return None
    if response.status_code != 200:
        return None
    try:
        return response.json() or {}
    except ValueError:
        return None


def vehicle_page_url(make: str, model: str, year: int) -> str:
    """The public NHTSA page a quote can be checked against."""
    return (
        f"https://www.nhtsa.gov/vehicle/{year}/"
        f"{make.strip().upper().replace(' ', '%20')}/"
        f"{model.strip().upper().replace(' ', '%20')}"
    )


def sample_years(years: list[int], selected: int | None) -> list[int]:
    """
    Which model years to query.

    A selected year is used alone. Otherwise the most recent years are
    sampled, because those are the generations still on sale second-hand
    and the ones with populated complaint records.
    """
    if selected is not None:
        return [selected]
    usable = sorted({int(year) for year in years if year})
    return usable[-MAX_YEARS_SAMPLED:]


def _recalls_for_year(make: str, model: str, year: int) -> tuple[Recall, ...] | None:
    key = ("recalls", make.casefold(), model.casefold(), year)
    if key in _MEMO:
        return _MEMO[key]

    payload = _get(RECALLS_URL, {"make": make, "model": model, "modelYear": year})
    if payload is None:
        # Not memoised: a refusal is temporary and must not become a permanent
        # "no recalls" answer for the life of the process.
        return None
    results = payload.get("results") or []
    recalls: list[Recall] = []
    for item in results:
        campaign = str(item.get("NHTSACampaignNumber") or "").strip()
        summary = str(item.get("Summary") or "").strip()
        if not campaign or not summary:
            continue
        recalls.append(
            Recall(
                campaign=campaign,
                component=str(item.get("Component") or "").strip(),
                summary=summary,
                consequence=str(item.get("Consequence") or "").strip(),
                remedy=str(item.get("Remedy") or "").strip(),
                reported=str(item.get("ReportReceivedDate") or "").strip(),
                year=year,
                url=f"https://www.nhtsa.gov/recalls?nhtsaId={campaign}",
            )
        )
    _MEMO[key] = tuple(recalls)
    return _MEMO[key]


def _complaints_for_year(
    make: str, model: str, year: int
) -> tuple[Complaint, ...] | None:
    key = ("complaints", make.casefold(), model.casefold(), year)
    if key in _MEMO:
        return _MEMO[key]

    payload = _get(COMPLAINTS_URL, {"make": make, "model": model, "modelYear": year})
    if payload is None:
        return None
    results = payload.get("results") or []
    complaints: list[Complaint] = []
    for item in results:
        summary = str(item.get("summary") or "").strip()
        if not summary:
            continue
        complaints.append(
            Complaint(
                odi=str(item.get("odiNumber") or "").strip(),
                component=str(item.get("components") or "").strip(),
                summary=summary,
                filed=str(item.get("dateComplaintFiled") or "").strip(),
                year=year,
                crash=bool(item.get("crash")),
                fire=bool(item.get("fire")),
                    url=vehicle_page_url(make, model, year),
                )
            )
    _MEMO[key] = tuple(complaints)
    return _MEMO[key]


def _gather(fetcher, make: str, model: str, years: list[int]) -> tuple[list, bool]:
    """
    Records for every year, and whether the register answered at all.

    The flag is False only when no year produced a reply, which means the
    register refused rather than that the vehicle is clean.
    """
    if not years:
        return [], False
    collected: list = []
    answered = 0
    with ThreadPoolExecutor(max_workers=min(WORKERS, len(years))) as pool:
        futures = [pool.submit(fetcher, make, model, year) for year in years]
        for future in as_completed(futures):
            try:
                result = future.result()
            except Exception:
                result = None
            if result is None:
                continue
            answered += 1
            collected.extend(result)
    return collected, answered > 0


def fetch_recalls_with_status(
    make: str, model: str, years: list[int]
) -> tuple[list[Recall], bool]:
    """Recall campaigns, newest year first, plus whether the register replied."""
    recalls, answered = _gather(_recalls_for_year, make, model, years)
    unique: dict[str, Recall] = {}
    for recall in recalls:
        unique.setdefault(recall.campaign, recall)
    ordered = sorted(unique.values(), key=lambda item: (-item.year, item.campaign))
    return ordered, answered


def fetch_complaints_with_status(
    make: str, model: str, years: list[int]
) -> tuple[list[Complaint], bool]:
    """Owner-filed fault reports, plus whether the register replied."""
    complaints, answered = _gather(_complaints_for_year, make, model, years)
    unique: dict[str, Complaint] = {}
    for complaint in complaints:
        key = complaint.odi or complaint.summary[:80]
        unique.setdefault(key, complaint)
    ordered = sorted(unique.values(), key=lambda item: -item.year)
    return ordered[:MAX_COMPLAINTS], answered


def fetch_recalls(make: str, model: str, years: list[int]) -> list[Recall]:
    """Recall campaigns for the given model years, newest year first."""
    return fetch_recalls_with_status(make, model, years)[0]


def fetch_complaints(make: str, model: str, years: list[int]) -> list[Complaint]:
    """Owner-filed fault reports for the given model years."""
    return fetch_complaints_with_status(make, model, years)[0]


def fetch_safety_rating_for_years(
    make: str, model: str, years: list[int]
) -> SafetyRating | None:
    """
    Crash stars from the newest model year that was actually tested.

    NCAP does not test every year of every model, so asking only about the
    newest year in a range reported "not crash tested" for cars that do have a
    published rating a year or two earlier. Each year costs two requests, so
    only the newest few are tried and they are tried at the same time.
    """
    ordered = sorted({int(year) for year in years if year}, reverse=True)[
        :MAX_RATING_YEARS
    ]
    if not ordered:
        return None

    with ThreadPoolExecutor(max_workers=len(ordered)) as pool:
        ratings = list(pool.map(lambda y: fetch_safety_rating(make, model, y), ordered))

    # Newest first, so the first hit is the most recent published rating.
    for rating in ratings:
        if rating is not None:
            return rating
    return None


@lru_cache(maxsize=256)
def fetch_safety_rating(make: str, model: str, year: int) -> SafetyRating | None:
    """NCAP crash-test stars for a specific model year, or None."""
    index = _get(f"{RATINGS_URL}/modelyear/{year}/make/{make}/model/{model}")
    if index is None:
        return None
    entries = index.get("Results") or []
    for entry in entries:
        vehicle_id = entry.get("VehicleId")
        if not vehicle_id:
            continue
        detail = _get(f"{RATINGS_URL}/VehicleId/{vehicle_id}")
        if detail is None:
            continue
        rows = detail.get("Results") or []
        if not rows:
            continue
        row = rows[0]
        overall = str(row.get("OverallRating") or "").strip()
        if not overall or overall.lower().startswith("not rated"):
            continue
        return SafetyRating(
            overall=overall,
            frontal=str(row.get("OverallFrontCrashRating") or "").strip(),
            side=str(row.get("OverallSideCrashRating") or "").strip(),
            rollover=str(row.get("RolloverRating") or "").strip(),
            description=str(
                row.get("VehicleDescription") or entry.get("VehicleDescription") or ""
            ).strip(),
            url=vehicle_page_url(make, model, year),
        )
    return None
