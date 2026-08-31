"""
Measures how much real data the dashboard can find, across many vehicles.

Run this after changing a data source to see which vehicles gained or lost
coverage. It prints one row per vehicle so a fix that only helps one car is
obvious.

    python coverage_report.py            # default Australian top-sellers
    python coverage_report.py nhtsa      # safety register only (fast)
    python coverage_report.py reviews    # review discovery only
    python coverage_report.py emblems    # manufacturer badge files vs monograms
"""

from __future__ import annotations

import sys
import time

import au_fleet
import nhtsa
import web_search
from spec_resolver import list_model_years, resolve_specs

# A spread of Australian top-sellers, deliberately including nameplates that
# were never sold in the United States (HiLux, Commodore, i30, Triton, D-Max)
# because those are where a US-only source is expected to fail.
FLEET = [
    ("Toyota", "Corolla"),
    ("Toyota", "HiLux"),
    ("Toyota", "RAV4"),
    ("Toyota", "Camry"),
    ("Mazda", "CX-5"),
    ("Mazda", "3"),
    ("Ford", "Ranger"),
    ("Ford", "Falcon"),
    ("Holden", "Commodore"),
    ("Hyundai", "i30"),
    ("Hyundai", "Tucson"),
    ("Mitsubishi", "Triton"),
    ("Mitsubishi", "Outlander"),
    ("Nissan", "Navara"),
    ("Nissan", "X-Trail"),
    ("Kia", "Cerato"),
    ("Kia", "Sportage"),
    ("Subaru", "Forester"),
    ("Volkswagen", "Golf"),
    ("Isuzu", "D-Max"),
    ("Tesla", "Model 3"),
    ("Honda", "Civic"),
]


def check_nhtsa() -> None:
    header = (
        f"{'vehicle':26s} {'queried as':13s} {'years':11s} {'recl':>4s} "
        f"{'cmpl':>4s} {'crash':>5s} {'fleet':>10s}"
    )
    print(header)
    print("-" * len(header))
    gaps, explained = [], []
    for make, model in FLEET:
        sheet = resolve_specs(make, model)
        low, high = sheet.get("year_min"), sheet.get("year_max")
        years = (
            nhtsa.sample_years(list(range(int(low), int(high) + 1)), None)
            if low and high
            else []
        )
        span = f"{years[0]}-{years[-1]}" if years else "none"
        record = au_fleet.fleet_record(make, model)
        match = nhtsa.us_market_name(make, model)

        if not match.available:
            explained.append(f"{make} {model}")
            print(
                f"{make + ' ' + model:26s} {'not sold in US':13s} {span:11s} "
                f"{'-':>4s} {'-':>4s} {'-':>5s} "
                f"{record.registered if record else 0:>10,d}"
            )
            continue

        recalls = nhtsa.fetch_recalls(make, match.name, years) if years else []
        complaints = nhtsa.fetch_complaints(make, match.name, years) if years else []
        crash = (
            nhtsa.fetch_safety_rating_for_years(make, match.name, years)
            if years
            else None
        )

        label = match.name if match.aliased else ""
        print(
            f"{make + ' ' + model:26s} {label:13s} {span:11s} {len(recalls):>4d} "
            f"{len(complaints):>4d} {(crash.overall + '*') if crash else '-':>5s} "
            f"{record.registered if record else 0:>10,d}"
        )
        if not recalls and not complaints:
            gaps.append(f"{make} {model}")

    print()
    print(f"explained as not-sold-in-US ({len(explained)}): {', '.join(explained) or 'none'}")
    print(f"unexplained gaps ({len(gaps)}): {', '.join(gaps) or 'none'}")


def check_reviews() -> None:
    print(f"{'vehicle':26s} {'secs':>5s} {'pages':>5s}  sources", flush=True)
    print("-" * 78, flush=True)
    gaps = []
    for make, model in FLEET:
        years = list_model_years(make, model)
        year = years[-1] if years else None
        started = time.monotonic()
        pages = web_search.find_review_pages(make, model, year)
        elapsed = time.monotonic() - started
        labels = ", ".join(label for label, _ in pages) or "NONE (fallback used)"
        print(
            f"{make + ' ' + model:26s} {elapsed:>5.1f} {len(pages):>5d}  {labels[:52]}",
            flush=True,
        )
        if not pages:
            gaps.append(f"{make} {model}")
    print()
    print(f"no review pages for {len(gaps)}/{len(FLEET)}: {', '.join(gaps) or 'none'}")


"""Candidate US-market names to test for vehicles NHTSA did not recognise."""
ALIAS_CANDIDATES = {
    ("Mazda", "3"): ["Mazda3", "MAZDA3", "3"],
    ("Hyundai", "i30"): ["Elantra GT", "Elantra", "i30"],
    ("Nissan", "X-Trail"): ["Rogue", "X-Trail", "XTrail"],
    ("Kia", "Cerato"): ["Forte", "Cerato"],
    ("Toyota", "HiLux"): ["HiLux", "Hilux", "Tacoma"],
    ("Holden", "Commodore"): ["Commodore", "SS", "Caprice"],
    ("Mitsubishi", "Triton"): ["Triton", "L200", "Raider"],
    ("Isuzu", "D-Max"): ["D-Max", "DMax"],
    ("Nissan", "Navara"): ["Navara", "Frontier"],
    ("Ford", "Falcon"): ["Falcon"],
    ("Mazda", "CX-5"): ["CX-5", "CX5"],
    ("Ford", "Ranger"): ["Ranger"],
    ("Volkswagen", "Golf"): ["Golf", "Golf GTI"],
    ("Honda", "Civic"): ["Civic"],
}


def check_aliases() -> None:
    """Tries candidate US names so the alias map is evidence-based."""
    years = [2019, 2020, 2021]
    for (make, model), candidates in ALIAS_CANDIDATES.items():
        print(f"{make} {model}:")
        for candidate in candidates:
            recalls = nhtsa.fetch_recalls(make, candidate, years)
            complaints = nhtsa.fetch_complaints(make, candidate, years)
            crash = nhtsa.fetch_safety_rating(make, candidate, 2020)
            verdict = (
                f"recalls={len(recalls):<3} complaints={len(complaints):<3} "
                f"crash={(crash.overall + '*') if crash else '-'}"
            )
            marker = "  HIT " if (recalls or complaints or crash) else "  --- "
            print(f"{marker}{candidate:<14s} {verdict}")


def check_fallback() -> None:
    """Do the URL-pattern fallbacks actually resolve when search is refused?"""
    from web_intel import _article_extract

    print(f"{'vehicle':26s} {'ok':>3s}  detail", flush=True)
    print("-" * 78, flush=True)
    gaps = []
    for make, model in FLEET:
        years = list_model_years(make, model)
        year = years[-1] if years else None
        targets = web_search.fallback_review_pages(make, model, year)
        working = []
        for label, url in targets:
            text, hit, _ = _article_extract(label, url, make, model)
            if hit.ok and text:
                working.append(f"{label} ({len(text):,}c)")
        print(
            f"{make + ' ' + model:26s} {len(working):>3d}  {', '.join(working)[:50] or 'none resolved'}",
            flush=True,
        )
        if not working:
            gaps.append(f"{make} {model}")
    print()
    print(f"fallback found nothing for {len(gaps)}/{len(FLEET)}: {', '.join(gaps) or 'none'}")


def check_intel(subset: list[tuple[str, str]] | None = None) -> None:
    """Full pipeline per vehicle: sentiment, issues and safety together."""
    from web_intel import build_vehicle_intel

    # year=None reproduces the default "All years" view, which is what a user
    # sees before touching the year selector.
    for make, model in subset or FLEET:
        started = time.monotonic()
        sheet = resolve_specs(make, model)
        intel = build_vehicle_intel(make, model, sheet, year=None)
        elapsed = time.monotonic() - started
        report = intel.sentiment

        scored = [
            f"{name}={report.aspects[name].score}"
            for name in report.aspects
            if report.aspects[name].score is not None
        ]
        used = sum(1 for hit in intel.sources if hit.ok)
        market = intel.us_market
        safety_note = (
            "not sold in US"
            if market is not None and not market.available
            else f"{len(intel.recalls)} recalls / {intel.complaint_count} complaints"
        )

        print(f"--- {make} {model} (all years, {elapsed:.0f}s) ---", flush=True)
        print(f"    sources used   : {used}/{len(intel.sources)}", flush=True)
        print(
            f"    overall        : {report.overall.score} "
            f"(conf {report.overall.confidence:.0%}, "
            f"{report.aspects_scored}/{len(report.aspects)} aspects)",
            flush=True,
        )
        print(f"    aspects scored : {', '.join(scored) or 'none'}", flush=True)
        print(f"    issues         : {len(intel.issues)}", flush=True)
        print(f"    safety         : {safety_note}", flush=True)
        print(f"    photos         : {len(intel.photos)}", flush=True)


def explain_sentiment(make: str, model: str) -> None:
    """Why did an aspect not score? Prints per-document and per-aspect detail."""
    import sentiment
    from web_intel import _review_targets, _article_extract, collect_documents
    from wikipedia_lookup import fetch_wikipedia_page

    years = list_model_years(make, model)
    year = years[-1] if years else None
    print(f"=== {year} {make} {model} ===", flush=True)

    targets, fallback = _review_targets(make, model, year)
    print(f"targets ({'fallback' if fallback else 'search'}): {len(targets)}", flush=True)
    for label, url in targets:
        print(f"    {label:12s} {url}", flush=True)

    wiki = fetch_wikipedia_page(make, model)
    documents, sources, _ = collect_documents(make, model, wiki, year=year)
    print(f"\ndocuments: {len(documents)}", flush=True)
    for doc in documents:
        print(
            f"    {doc.source:14s} scoreable={doc.scoreable!s:5s} chars={len(doc.text):>7,}",
            flush=True,
        )

    report = sentiment.analyse_documents(documents)
    print(
        f"\nscored docs={report.n_documents} sentences={report.n_sentences} "
        f"used={report.n_scored}",
        flush=True,
    )
    for name, aspect in report.aspects.items():
        print(
            f"    {name:15s} hits={aspect.hits:<3} pos={aspect.positive_mass:<6} "
            f"neg={aspect.negative_mass:<6} score={aspect.score}",
            flush=True,
        )

    print(f"\nMIN_HITS={sentiment.MIN_HITS} MIN_ABS_MASS={sentiment.MIN_ABS_MASS}", flush=True)
    blob = " ".join(doc.text for doc in documents if doc.scoreable).casefold()
    print(f"scoreable corpus chars={len(blob):,}", flush=True)
    for name, pairs in sentiment.ASPECT_LEXICONS.items():
        present = [phrase for phrase, _ in pairs if phrase.casefold() in blob]
        print(f"    {name:15s} phrases present: {present[:10]}", flush=True)


def show_vocabulary() -> None:
    """
    Prints how real pages phrase reliability and running costs.

    Lexicon entries should come from observed wording rather than guesses: a
    phrase list written from imagination scored nothing on these corpora.
    """
    import re as _re

    import sentiment
    from web_intel import collect_documents
    from wikipedia_lookup import fetch_wikipedia_page

    topics = {
        "reliability": ("reliab", "durabl", "build quality", "breakdown", "fault", "problem"),
        "serviceability": ("servic", "warrant", "fuel", "econom", "running cost", "cheap to"),
    }
    picks = [
        ("Nissan", "X-Trail"),
        ("Ford", "Ranger"),
        ("Mazda", "3"),
        ("Toyota", "HiLux"),
    ]

    for topic, needles in topics.items():
        print(f"\n########## {topic.upper()} ##########", flush=True)
        for make, model in picks:
            years = list_model_years(make, model)
            year = years[-1] if years else None
            wiki = fetch_wikipedia_page(make, model)
            documents, _, _ = collect_documents(make, model, wiki, year=year)
            corpus = " ".join(doc.text for doc in documents if doc.scoreable)
            found = []
            for sentence in _re.split(r"(?<=[.!?])\s+", corpus):
                low = sentence.casefold()
                if any(needle in low for needle in needles) and 40 < len(sentence) < 240:
                    found.append(sentence.strip())
            print(f"\n-- {make} {model}: {len(found)} candidate sentences", flush=True)
            for sentence in found[:8]:
                print(f"   * {sentence}", flush=True)

    print("\n########## CURRENT LEXICON SIZES ##########", flush=True)
    for name, pairs in sentiment.ASPECT_LEXICONS.items():
        print(f"    {name:15s} {len(pairs)} phrases", flush=True)


def check_engines() -> None:
    """Which keyless search engines still answer this client?"""
    from curl_cffi import requests as impersonating

    query = "2023 nissan x-trail review australia"
    candidates = {
        "duckduckgo": ("POST", "https://html.duckduckgo.com/html/"),
        "mojeek": ("GET", "https://www.mojeek.com/search"),
        "bing": ("GET", "https://www.bing.com/search"),
        "brave": ("GET", "https://search.brave.com/search"),
        "startpage": ("GET", "https://www.startpage.com/sp/search"),
        "marginalia": ("GET", "https://search.marginalia.nu/search"),
        "ecosia": ("GET", "https://www.ecosia.org/search"),
        "yahoo": ("GET", "https://search.yahoo.com/search"),
    }
    for name, (method, url) in candidates.items():
        try:
            if method == "POST":
                response = impersonating.post(
                    url, data={"q": query}, impersonate="chrome120", timeout=12
                )
            else:
                response = impersonating.get(
                    url, params={"q": query}, impersonate="chrome120", timeout=12
                )
        except Exception as error:
            print(f"    {name:12s} EXCEPTION {type(error).__name__}", flush=True)
            continue

        body = response.text or ""
        # Count links to Australian motoring publishers as the real signal.
        publishers = sum(
            body.lower().count(domain)
            for domain in ("carexpert.com.au", "drive.com.au", "whichcar.com.au",
                           "carsguide.com.au", "carsales.com.au", "chasingcars.com.au")
        )
        print(
            f"    {name:12s} HTTP {response.status_code} bytes={len(body):>7,} "
            f"publisher_mentions={publishers}",
            flush=True,
        )


def check_emblems() -> None:
    """Does each make's emblem actually belong to that make?"""
    import brand_marks
    from search import search_makes, search_models
    from spec_resolver import supported_catalogue

    community = {make: search_models("", make) for make in search_makes("")}
    makes = sorted(supported_catalogue(community))
    print(f"{len(makes)} makes offered by the app\n", flush=True)

    with_image, monogram = [], []
    for make in makes:
        mark = brand_marks.brand_mark(make)
        if not mark.has_image:
            monogram.append(make)
            print(f"    {make:16s} MONOGRAM  [{mark.monogram}]", flush=True)
            continue
        with_image.append(make)
        tail = mark.image_url.rsplit("/", 1)[-1]
        print(f"    {make:16s} emblem    {tail[:62]}", flush=True)

    print(f"\nemblem ({len(with_image)}/{len(makes)})", flush=True)
    print(f"monogram fallback ({len(monogram)}): {', '.join(monogram) or 'none'}", flush=True)


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    if mode == "emblems":
        check_emblems()
        raise SystemExit(0)
    if mode == "engines":
        check_engines()
        raise SystemExit(0)
    if mode == "vocab":
        show_vocabulary()
        raise SystemExit(0)
    if mode == "why":
        explain_sentiment(
            sys.argv[2] if len(sys.argv) > 2 else "Nissan",
            sys.argv[3] if len(sys.argv) > 3 else "X-Trail",
        )
        raise SystemExit(0)
    if mode == "intel":
        picks = [
            ("Toyota", "HiLux"),
            ("Mazda", "3"),
            ("Nissan", "X-Trail"),
            ("Holden", "Commodore"),
            ("Ford", "Ranger"),
        ]
        check_intel(picks)
        raise SystemExit(0)
    if mode == "aliases":
        check_aliases()
        raise SystemExit(0)
    if mode == "fallback":
        check_fallback()
        raise SystemExit(0)
    if mode in ("all", "nhtsa"):
        print("=== SAFETY REGISTER AND FLEET DATA ===")
        check_nhtsa()
    if mode in ("all", "reviews"):
        print("\n=== REVIEW PAGE DISCOVERY ===")
        check_reviews()
