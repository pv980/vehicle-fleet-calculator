"""
Manufacturer emblems, resolved per brand rather than by image search.

Emblems used to come from a free-text image search for "<make> logo". That
cannot tell brands apart from everything else sharing the name, and it showed
the Atari Jaguar console for Jaguar, Apple's iPad Mini for Mini, an Italian
writing school for Holden and a German sports club for HSV.

Each make is instead pinned to one Wikipedia article, and the emblem is read
from that article's Wikidata "logo image" property. Two things make this
correct rather than merely likely: an article is unambiguous by construction,
so "Jaguar Cars" cannot return a games console, and the property means
specifically "the logo of this organisation". An article's lead image was
tried first and rejected, because for many brands it is a photograph of the
head office rather than a mark.

Where a make has no entry here, or its entity carries no logo, no image is
guessed — the UI draws a typographic monogram instead, because a confidently
wrong logo is worse than no logo.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from urllib.parse import quote

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

WIKIDATA_API = "https://www.wikidata.org/w/api.php"
# Resolves a Commons filename to the file itself, scaled on the server.
FILEPATH_URL = "https://commons.wikimedia.org/wiki/Special:FilePath/{filename}"
WIKIPEDIA_PAGE = "https://en.wikipedia.org/wiki/{title}"

# Wikidata property for "logo image".
LOGO_PROPERTY = "P154"

HEADERS = {"User-Agent": "AussieFleetIntel/1.0 (local vehicle research)"}
TIMEOUT = (5, 12)
# The mark is drawn small; asking Commons to scale keeps a 4 MB press SVG from
# being downloaded to render at 28 pixels.
EMBLEM_WIDTH = 240

# Filenames on Wikimedia Commons that *are* the current manufacturer mark.
# Used when Wikidata's P154 claim is a photograph, a parent-group wordmark,
# a historic badge, or a different division (Volvo Trucks for Volvo Cars).
# A pin is preferred over a Wikidata claim whenever both exist.
PINNED_FILES: dict[str, str] = {
    "toyota": "Toyota carlogo.svg",
    "mazda": "Mazda logo.svg",
    "ford": "Ford logo flat.svg",
    "holden": "Holden text logo.png",
    "hyundai": "Hyundai Motor Company logo.svg",
    "kia": "KIA logo3.svg",
    "mitsubishi": "Mitsubishi motors new logo.svg",
    "nissan": "Nissan 2020 logo.svg",
    "subaru": "Subaru logo (transparent).svg",
    "volkswagen": "Volkswagen logo 2019.svg",
    "honda": "Honda logo.svg",
    "isuzu": "Isuzu.svg",
    "isuzu ute": "Isuzu.svg",
    "suzuki": "Suzuki logo 2.svg",
    "jeep": "Jeep logo.svg",
    "renault": "Renault 2021.svg",
    "bmw": "BMW logo (gray).svg",
    "mercedes-benz": "Mercedes-Benz Logo 2010.svg",
    "mercedes": "Mercedes-Benz Logo 2010.svg",
    "audi": "Audi-Logo 2016.svg",
    "lexus": "Lexus.svg",
    "jaguar": "Jaguar 2024.svg",
    "mini": "MINI logo.svg",
    "tesla": "Tesla Motors.svg",
    "lamborghini": "Lamborghini logo.svg",
    "maserati": "Maserati logo 2.svg",
    "chevrolet": "Chevrolet simple logo.svg",
    "mg": "Mg logo.svg",
    "haval": "Haval 2023 logo.svg",
    "byd": "BYD Auto 2022 logo.svg",
    "geely": "Geely Logo 2022.svg",
    "chery": "Chery logo.svg",
    "gwm": "GWM 2025 logo.svg",
    "great wall": "GWM 2025 logo.svg",
    "volvo": "Volvo-Iron-Mark-Black.svg",
}

# A Commons filename that must never be shown as a manufacturer emblem, even
# if Wikidata points at it. Parent groups, other products sharing the name,
# photographs of cars, and badges from another century are listed here.
REJECT_IN_FILENAME = re.compile(
    r"("
    r"atari|ipad|scuola|barmbek|hewlett|packard|bluetooth|hydac|"
    r"flying.?lotus|ncaa|del.?rey|schaap|dplus|"
    r"fiat.?chrysler|saic|trucks|group.?logo|electronics|"
    r"laurin|klement|eletre|g90|on.a.car|cropped|sign\.|"
    r"registered.?trademark|wordmark|schriftzug|payoff|"
    r"1919|1862|1907|1909|1921|1923|1931|1943|1957|1964|1967"
    r")",
    re.IGNORECASE,
)

# Make as shown in the app, mapped to its Wikipedia article. Titles are given
# even when they equal the make, so that adding a brand is a deliberate act and
# a typo cannot silently fall through to a search.
BRAND_ARTICLES: dict[str, str | tuple[str, ...]] = {
    # Volume brands in Australia
    "toyota": "Toyota",
    "mazda": "Mazda",
    "ford": "Ford Motor Company",
    "holden": "Holden",
    "hyundai": "Hyundai Motor Company",
    "kia": "Kia",
    "mitsubishi": "Mitsubishi Motors",
    "nissan": "Nissan",
    "subaru": "Subaru",
    "volkswagen": "Volkswagen",
    "honda": "Honda",
    "isuzu": "Isuzu",
    "isuzu ute": "Isuzu",
    "suzuki": "Suzuki",
    "jeep": "Jeep",
    "renault": "Renault",
    "peugeot": "Peugeot",
    "citroen": "Citroën",
    "skoda": "Škoda Auto",
    "volvo": "Volvo Cars",
    "seat": "SEAT",
    "cupra": ("Cupra", "Cupra (marque)", "SEAT"),
    "opel": "Opel",
    "proton": "Proton Holdings",
    "ssangyong": "SsangYong Motor",
    # Premium and performance
    "bmw": "BMW",
    "mercedes-benz": "Mercedes-Benz",
    "mercedes": "Mercedes-Benz",
    "audi": "Audi",
    "lexus": "Lexus",
    "genesis": ("Genesis Motor", "Genesis (automobile)"),
    "infiniti": "Infiniti",
    "land rover": "Land Rover",
    "jaguar": ("Jaguar (marque)", "Jaguar Cars", "Jaguar Land Rover"),
    "mini": ("Mini (marque)", "Mini"),
    "porsche": "Porsche",
    "tesla": "Tesla, Inc.",
    "polestar": "Polestar",
    "alfa romeo": ("Alfa Romeo", "Alfa Romeo Automobiles"),
    "fiat": "Fiat",
    "abarth": "Abarth",
    "lotus": ("Lotus Cars", "Lotus Technology", "Team Lotus"),
    "alpine": "Alpine (car manufacturer)",
    "smart": "Smart (marque)",
    "saab": "Saab Automobile",
    "rover": "Rover Company",
    # Exotica
    "ferrari": "Ferrari",
    "lamborghini": "Lamborghini",
    "maserati": "Maserati",
    "bentley": ("Bentley Motors", "Bentley"),
    "rolls-royce": "Rolls-Royce Motor Cars",
    "aston martin": "Aston Martin",
    "mclaren": "McLaren Automotive",
    "bugatti": "Bugatti",
    "morgan": "Morgan Motor Company",
    "tvr": "TVR",
    "caterham": ("Caterham Cars", "Caterham"),
    "ineos": ("Ineos Automotive", "Ineos"),
    # American
    "chevrolet": "Chevrolet",
    "chrysler": "Chrysler",
    "dodge": "Dodge",
    "cadillac": "Cadillac",
    "gmc": "GMC (automobile)",
    "ram": "Ram Trucks",
    "hummer": "Hummer",
    "international": "International Harvester",
    # Chinese and Indian
    "mg": "MG Motor",
    "ldv": ("Maxus (marque)", "LDV Group"),
    "gwm": "Great Wall Motor",
    "great wall": "Great Wall Motor",
    "haval": ("Haval", "Haval (marque)", "Great Wall Motor"),
    "chery": "Chery",
    "byd": "BYD Auto",
    "geely": "Geely",
    "foton": "Foton Motor",
    "mahindra": "Mahindra & Mahindra",
    "tata": "Tata Motors",
    # Japanese and Korean secondary
    "daihatsu": "Daihatsu",
    "datsun": "Datsun",
    "daewoo": ("Daewoo Motors", "GM Korea"),
    "hino": "Hino Motors",
    "iveco": "Iveco",
    # Australian specials
    "hsv": "Holden Special Vehicles",
    "fpv": "Ford Performance Vehicles",
}


@dataclass(frozen=True)
class BrandMark:
    """How to draw a make: an emblem if one is known, else a monogram."""

    make: str
    image_url: str = ""
    article_url: str = ""

    @property
    def has_image(self) -> bool:
        return bool(self.image_url)

    @property
    def monogram(self) -> str:
        """
        Letters standing in for the emblem.

        Short all-caps marques (BMW, HSV, MG, LDV) are shown in full: a
        single letter would be anyone. Multi-word makes use initials.
        A longer single word uses its first letter only.
        """
        compact = re.sub(r"[^A-Za-z0-9]", "", self.make)
        if 2 <= len(compact) <= 4 and compact.isalpha():
            return compact.upper()
        words = [word for word in re.split(r"[\s\-]+", self.make) if word]
        if len(words) >= 2:
            return (words[0][:1] + words[1][:1]).upper()
        return self.make[:1].upper()


def _articles_for(make: str) -> tuple[str, ...]:
    """
    Candidate articles for a make, in preference order.

    Several brands split across pages — the marque, the company and the parent
    group — and only one of them carries a usable logo, so more than one may be
    listed and the first with artwork wins.
    """
    key = " ".join(str(make).split()).casefold()
    entry = BRAND_ARTICLES.get(key)
    if not entry:
        return ()
    return (entry,) if isinstance(entry, str) else tuple(entry)


def _build_session() -> requests.Session:
    session = requests.Session()
    retries = Retry(
        total=2,
        backoff_factor=0.4,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    session.mount("https://", HTTPAdapter(max_retries=retries, pool_maxsize=8))
    session.headers.update(HEADERS)
    return session


_SESSION = _build_session()


def _commons_url(filename: str) -> str:
    target = quote(filename.replace(" ", "_"), safe="")
    return f"{FILEPATH_URL.format(filename=target)}?width={EMBLEM_WIDTH}"


def _is_graphic(filename: str) -> bool:
    """
    True for current manufacturer artwork, false for everything else.

    Wikidata's logo property has pointed at press photos (a Genesis G90, a
    Lotus Eletre), parent-group wordmarks (Fiat Chrysler, SAIC, Volvo Trucks)
    and badges from another century (Citroën 1919, Škoda's Laurin & Klement).
    Photographs are JPEGs; those other misses are caught by name.
    """
    name = filename.strip()
    if not name.casefold().endswith((".svg", ".png")):
        return False
    return REJECT_IN_FILENAME.search(name) is None


@lru_cache(maxsize=256)
def _logo_for_article(article: str) -> str:
    """The Commons URL of the brand's logo, from Wikidata's logo property."""
    try:
        response = _SESSION.get(
            WIKIDATA_API,
            params={
                "action": "wbgetentities",
                "sites": "enwiki",
                "titles": article,
                "props": "claims",
                "format": "json",
            },
            timeout=TIMEOUT,
        )
    except Exception:
        return ""
    if response.status_code != 200:
        return ""
    try:
        payload = response.json() or {}
    except ValueError:
        return ""

    for entity in (payload.get("entities") or {}).values():
        claims = (entity.get("claims") or {}).get(LOGO_PROPERTY) or []
        for claim in claims:
            filename = (
                ((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value")
            )
            if isinstance(filename, str) and _is_graphic(filename):
                return _commons_url(filename)
    return ""


def _pinned_logo(make: str) -> str:
    key = " ".join(str(make).split()).casefold()
    filename = PINNED_FILES.get(key)
    return _commons_url(filename) if filename else ""


@lru_cache(maxsize=256)
def brand_mark(make: str) -> BrandMark:
    """
    The emblem for a make, or a monogram-only mark when none is pinned.

    Never falls back to a search: an unrecognised make yields a monogram so
    the interface stays correct rather than plausible. A pinned Commons file
    wins over Wikidata, because the property is often a parent mark or a photo.
    """
    if not make:
        return BrandMark("")

    articles = _articles_for(make)
    page = ""
    if articles:
        page = WIKIPEDIA_PAGE.format(
            title=quote(articles[0].replace(" ", "_"), safe="")
        )

    pinned = _pinned_logo(make)
    if pinned:
        return BrandMark(make, pinned, page)

    # Performance and import badges must not inherit the parent company's
    # mark. HSV previously drew Holden's lion; LDV drew SAIC Motor.
    key = " ".join(str(make).split()).casefold()
    if key in {"hsv", "fpv", "ldv"}:
        return BrandMark(make, "", page)

    for article in articles:
        logo = _logo_for_article(article)
        if logo:
            return BrandMark(make, logo, page)
    return BrandMark(make, "", page)


def known_makes() -> tuple[str, ...]:
    return tuple(sorted(BRAND_ARTICLES))
