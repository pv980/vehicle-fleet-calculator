"""
Vehicle image and emblem lookup.

Wikipedia is tried first because its page thumbnail is almost always the
named car. Google Programmable Search is next when credentials work.
Wikimedia Commons is last, and only if the filename contains both the make
and the model. A generic stock photo is never returned — a miss is an empty
string so the UI can show "no verified photo" instead of a random vehicle.
"""

import os

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from wikipedia_lookup import fetch_wikipedia_page, normalise_key, vehicle_key

# Kept so older tests can import the name. fetch_car_image no longer returns it.
PLACEHOLDER_CAR_IMAGE = ""

GOOGLE_ENDPOINT = "https://www.googleapis.com/customsearch/v1"
WIKIMEDIA_ENDPOINT = "https://commons.wikimedia.org/w/api.php"

# Wikimedia rejects requests without a descriptive User-Agent.
HEADERS = {"User-Agent": "VehicleMarketComparison/1.0 (local dev)"}
TIMEOUT = (5, 10)
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".svg", ".webp")

# Set once Google returns a non-recoverable error (API disabled, bad key, quota
# exhausted) so we stop making calls that cannot succeed this session.
_google_disabled = False
_google_disabled_reason = ""


def _load_env() -> None:
    """Parses the local .env file into environment variables."""
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.exists(env_path):
        return

    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            os.environ[key.strip()] = value


_load_env()

GOOGLE_API_KEY = os.environ.get("GOOGLE_API_KEY", "")
GOOGLE_CSE_ID = os.environ.get("GOOGLE_CSE_ID", "")


def _build_session() -> requests.Session:
    """Session with connection pooling and backoff on transient failures."""
    session = requests.Session()
    # 429 is deliberately excluded: a rate-limited or disabled API should fail
    # fast and disable itself rather than block the page for several seconds.
    retries = Retry(
        total=2,
        backoff_factor=0.5,
        status_forcelist=(500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    adapter = HTTPAdapter(max_retries=retries, pool_connections=4, pool_maxsize=8)
    session.mount("https://", adapter)
    session.headers.update(HEADERS)
    return session


_session = _build_session()


def _is_image_url(url: str) -> bool:
    """True if the URL path ends in an image extension, ignoring query strings."""
    if not url:
        return False
    path = url.split("?")[0].split("#")[0].lower()
    return path.endswith(IMAGE_EXTENSIONS)


def _redact(message: str) -> str:
    """Strips the API key so it never reaches logs or the Streamlit console."""
    if GOOGLE_API_KEY:
        message = message.replace(GOOGLE_API_KEY, "***")
    return message


def _get_json(url: str, params: dict, label: str) -> dict:
    try:
        response = _session.get(url, params=params, timeout=TIMEOUT)
        return response.json()
    except Exception as e:
        print(f"[{label}] {type(e).__name__}: {_redact(str(e))}")
        return {}


def _disable_google(reason: str) -> None:
    global _google_disabled, _google_disabled_reason
    if not _google_disabled:
        _google_disabled = True
        _google_disabled_reason = reason
        print(f"[Google Custom Search API] {reason} - falling back to Wikimedia Commons.")


def google_status() -> str:
    """Returns why Google search is unavailable, or an empty string if usable."""
    if not GOOGLE_API_KEY or not GOOGLE_CSE_ID:
        return "No Google credentials configured"
    return _google_disabled_reason


def _google_image_search(query: str, *, file_type: str, img_size: str, img_type: str | None) -> str:
    if _google_disabled or not GOOGLE_API_KEY or not GOOGLE_CSE_ID:
        return ""

    params = {
        "key": GOOGLE_API_KEY,
        "cx": GOOGLE_CSE_ID,
        "q": query,
        "searchType": "image",
        "num": 5,
        "fileType": file_type,
        "imgSize": img_size,
    }
    if img_type:
        params["imgType"] = img_type

    data = _get_json(GOOGLE_ENDPOINT, params, "Google Image Search")

    if "error" in data:
        error = data["error"]
        _disable_google(f"{error.get('code')}: {_redact(str(error.get('message')))}")
        return ""

    if not data:
        _disable_google("Request failed")
        return ""

    make_key = normalise_key(query.split()[0]) if query else ""
    for item in data.get("items", []):
        img_url = item.get("link", "")
        if not _is_image_url(img_url):
            continue
        blob = f"{item.get('title', '')} {item.get('snippet', '')} {img_url}".casefold()
        # The query already includes make and model; still reject obvious mismatches.
        if make_key and make_key not in normalise_key(blob):
            continue
        return img_url

    return ""


def _wikimedia_files(query: str, limit: int = 8) -> list[tuple[str, str]]:
    """Returns (title, url) pairs for Wikimedia Commons file search results."""
    data = _get_json(
        WIKIMEDIA_ENDPOINT,
        {
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrsearch": query,
            "gsrnamespace": "6",  # File namespace
            "gsrlimit": str(limit),
            "prop": "imageinfo",
            "iiprop": "url",
            "origin": "*",
        },
        "Wikimedia Image Search",
    )

    results = []
    for page in data.get("query", {}).get("pages", {}).values():
        title = page.get("title", "")
        for info in page.get("imageinfo", []):
            url = info.get("url", "")
            if _is_image_url(url):
                results.append((title.lower(), url))
                break
    return results


def _commons_title_matches(title: str, make: str, model: str) -> bool:
    """Commons filenames must mention this car, not just the manufacturer."""
    compact = normalise_key(title)
    expected = vehicle_key(make, model)
    if expected and expected in compact:
        return True
    make_key, model_key = normalise_key(make), normalise_key(model)
    if len(model_key) < 3:
        return False
    if make_key not in compact or model_key not in compact:
        return False
    # Drop interior/engine shots and unrelated "Ford" badges, city emblems, etc.
    blocked = ("interior", "engine", "chassis", "emblem of", "logo", "badge", "wordmark")
    return not any(term in title for term in blocked)


def fetch_car_image(make: str, model: str, year: int | None = None) -> str:
    """Returns a photo URL for this make/model, or '' if none can be verified."""
    wiki = fetch_wikipedia_page(make, model)
    if wiki and wiki.image_url and year is None:
        return wiki.image_url

    year_bit = f"{year} " if year else ""
    google_queries = (
        f"{year_bit}{make} {model} official vehicle photo",
        f"{year_bit}{make} {model} manufacturer photo",
        f'"{make}" "{model}" car exterior',
    )
    for query in google_queries:
        result = _google_image_search(
            query, file_type="jpg,png,jpeg", img_size="large", img_type="photo"
        )
        if result:
            return result

    for query in (
        f"{year_bit}{make} {model} vehicle",
        f"{year_bit}{make} {model} car",
        f"{make} {model}",
    ):
        for title, url in _wikimedia_files(query):
            if _commons_title_matches(title, make, model):
                return url

    if wiki and wiki.image_url:
        return wiki.image_url
    return ""


def fetch_issue_image(make: str, model: str, terms: tuple[str, ...]) -> str:
    """
    Commons photo for this make/model from an issue-scoped search.

    The filename must still name this car. Generic rust or engine stock
    photos of other vehicles are rejected.
    """
    expected = vehicle_key(make, model)
    make_key, model_key = normalise_key(make), normalise_key(model)
    for term in terms[:2]:
        query = f"{make} {model} {term}".strip()
        for title, url in _wikimedia_files(query, limit=6):
            compact = normalise_key(title)
            if expected and expected in compact:
                return url
            if len(model_key) >= 3 and make_key in compact and model_key in compact:
                return url
    return ""


# Manufacturer emblems deliberately do not live here. Searching for "<make>
# logo" cannot distinguish a car brand from anything else with the same name,
# and it returned the Atari Jaguar console for Jaguar and Apple's iPad Mini for
# Mini. See brand_marks.py, which pins each make to one Wikidata entity.
