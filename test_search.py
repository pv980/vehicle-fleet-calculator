"""
Smoke test for vehicle image and emblem lookups.

Run with: python test_search.py

Known cars should resolve to a Wikipedia or Commons URL that names the
vehicle. Unknown names must return an empty photo URL — never a generic
stock image of a different car.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from brand_marks import brand_mark
from image_search import (
    _commons_title_matches,
    fetch_car_image,
    google_status,
)

KNOWN = [
    ("Toyota", "Camry"),
    ("Mazda", "CX-5"),
]
UNKNOWN = [
    ("Toyota", "Camryyyyyx"),
    ("Zzqx Motors", "NotACar99"),
]


def main() -> int:
    failures = 0

    assert _commons_title_matches("file:2018 toyota camry.jpg", "Toyota", "Camry")
    assert not _commons_title_matches("file:ford f-150 lariat.jpg", "Toyota", "Camry")
    assert not _commons_title_matches("file:toyota logo.svg", "Toyota", "Camry")
    print("[ok] Commons filename matching rejects other vehicles and logos")

    for make, model in KNOWN:
        url = fetch_car_image(make, model)
        mark = brand_mark(make)
        if not url or "unsplash" in url.lower():
            failures += 1
            print(f"[FAIL] {make} {model} photo\n              {url!r}")
        else:
            print(f"[ok] {make} {model} photo\n              {url}")
        if not mark.has_image:
            failures += 1
            print(f"[FAIL] {make} emblem missing")
        elif make.casefold() not in mark.image_url.casefold():
            failures += 1
            print(f"[FAIL] {make} emblem does not name the brand\n              {mark.image_url}")
        else:
            print(f"[ok] {make} emblem\n              {mark.image_url}")

    for make, model in UNKNOWN:
        url = fetch_car_image(make, model)
        if url:
            failures += 1
            print(f"[FAIL] expected no photo for {make} {model}\n              {url}")
        else:
            print(f"[ok] {make} {model} correctly has no verified photo")

    print(f"Google search: {google_status() or 'available'}")
    print(f"{failures} failure(s).")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
