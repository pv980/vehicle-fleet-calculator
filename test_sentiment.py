"""Offline checks for the aspect sentiment engine and description fallbacks."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sentiment import SourceDocument, analyse_documents
from spec_resolver import resolve_specs
from web_intel import _mentions_vehicle, compose_description
from wikipedia_lookup import page_matches_vehicle, summary_looks_like_vehicle


def _aspect(docs, name: str):
    return analyse_documents(docs).aspects[name]


def main() -> None:
    positive = _aspect(
        [
            "The Corolla is remarkably reliable and trouble free after 200000 km. "
            "Owners say it is dependable and durable in Australian conditions."
        ],
        "reliability",
    )
    assert positive.score is not None and positive.score > 6.5, positive
    assert positive.evidence_positive
    assert positive.evidence_positive[0].matched
    assert positive.evidence_positive[0].source == "Test corpus"

    negated = _aspect(
        [
            "The gearbox is not reliable. Owners report engine failure, "
            "transmission failure and rust issues after a few years."
        ],
        "reliability",
    )
    assert negated.score is not None and negated.score < 5, negated
    assert negated.score < positive.score

    thin = _aspect(["Nice colour."], "reliability")
    assert thin.score is None
    assert thin.hits < 3

    contrast = _aspect(
        [
            "Drivers say the car is slow in a straight line but it handles well "
            "and the steering is really responsive. "
            "We found it fun to drive once underway and performance feels punchy."
        ],
        "performance",
    )
    assert contrast.score is not None and contrast.score > 5.5, contrast
    assert contrast.hits >= 3, contrast

    # Search-index TOC chrome must not inflate performance via "handling"/"verdict".
    chrome = _aspect(
        [
            "Isaac Bober 0 09 Aug 2018 Car Reviews 2018 Toyota Corolla Review "
            "8 years ago with pricing, specs, performance, ride and handling, "
            "safety, verdict and score."
        ],
        "performance",
    )
    assert chrome.hits == 0, chrome
    assert chrome.score is None

    # Encyclopedic Wikipedia-style prose must not inflate performance.
    wiki_noise = _aspect(
        [
            SourceDocument(
                text=(
                    "The E70 series used the KE70 chassis designation code. "
                    "The first generation was introduced in 1966 and produced until "
                    "1970. The AE86 platform code and 4A-GE engine code are widely "
                    "known. Power output rose across generations."
                ),
                source="Wikipedia",
                url="https://en.wikipedia.org/wiki/Toyota_Corolla",
                scoreable=True,
            )
        ],
        "performance",
    )
    assert wiki_noise.score is None, wiki_noise
    assert wiki_noise.hits == 0, wiki_noise

    # Non-scoreable docs (Wikipedia description) never contribute hits.
    skipped = analyse_documents(
        [
            SourceDocument(
                text="Owners love the reliable and durable Corolla. It is trouble free.",
                source="Wikipedia",
                url="https://en.wikipedia.org/wiki/Toyota_Corolla",
                scoreable=False,
            )
        ]
    )
    assert skipped.n_documents == 0
    assert skipped.overall.score is None

    # Sourced review docs keep URL on evidence.
    sourced = _aspect(
        [
            SourceDocument(
                text=(
                    "We found the Corolla remarkably reliable and trouble free. "
                    "Owners say it is dependable and durable in Australian conditions."
                ),
                source="WhichCar",
                url="https://www.whichcar.com.au/reviews/toyota-corolla",
            )
        ],
        "reliability",
    )
    assert sourced.evidence_positive
    assert sourced.evidence_positive[0].source == "WhichCar"
    assert "whichcar" in sourced.evidence_positive[0].url

    assert page_matches_vehicle("Toyota Camry", "Toyota", "Camry")
    assert page_matches_vehicle("Ford Crown Victoria", "Ford", "Crown Victoria")
    assert not page_matches_vehicle("Ford F-150", "Toyota", "Camry")
    assert not page_matches_vehicle("Toyota", "Toyota", "Camry")
    assert summary_looks_like_vehicle(
        {"description": "Motor vehicle", "extract": "A compact sedan.", "title": "Toyota Camry"}
    )
    assert not summary_looks_like_vehicle(
        {"description": "City in Japan", "extract": "A prefecture capital.", "title": "Toyota"}
    )

    assert _mentions_vehicle("The Toyota Camry is cheap to service.", "Toyota", "Camry")
    assert not _mentions_vehicle("The Toyota HiLux tows well.", "Toyota", "Camry")
    assert not _mentions_vehicle(
        "The Mazda CX-30 is a small crossover with more space.", "Mazda", "CX-3"
    )

    sheet = resolve_specs("Zzqx Motors", "NotACar99")
    text = compose_description("Zzqx Motors", "NotACar99", sheet, None)
    assert "withheld rather than filled with a generic car" in text

    _check_partial_coverage_confidence()

    print("Sentiment and matching checks passed.")


def _check_partial_coverage_confidence() -> None:
    """
    A blend built from one aspect must not claim full confidence.

    The composite previously passed its hit count in as its own mass, which
    saturated confidence at ~100% while three of four aspects had no evidence.
    """
    report = analyse_documents(
        [
            SourceDocument(
                text=(
                    "We found it fun to drive and genuinely engaging to drive on a "
                    "back road. The reviewer said it handles well and feels planted "
                    "through corners, with plenty of power on tap."
                ),
                source="Drive",
                url="https://www.drive.com.au/reviews/x",
            )
        ]
    )

    assert report.aspects["performance"].score is not None
    assert report.aspects["reliability"].score is None
    assert report.aspects["serviceability"].score is None

    assert 0 < report.aspect_coverage < 1, report.aspect_coverage
    assert report.aspects_scored < len(report.aspects)
    assert report.overall.score is not None
    assert report.overall.confidence < 0.5, report.overall.confidence
    assert report.overall.confidence <= report.aspects["performance"].confidence


if __name__ == "__main__":
    main()
