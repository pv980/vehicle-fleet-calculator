"""Offline checks for listing filters, TCO energy, issues, and model equivalence."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import au_fleet
import brand_marks
import web_search
from analytics import calculate_tco
from issues import extract_frequent_issues, issues_from_safety_records, merge_issues
from nhtsa import Complaint, Recall, us_market_name
from scrapers.common import mentions_vehicle
from search import verify_against_government_data
from spec_resolver import _equivalent, _model_key, list_model_years, resolve_specs


def main() -> None:
    assert mentions_vehicle("2018 Mazda CX-5 Touring", "Mazda", "CX-5")
    assert not mentions_vehicle("2018 Mazda CX-30 Touring", "Mazda", "CX-3")
    assert mentions_vehicle("2019 Tesla Model 3 Standard Range", "Tesla", "Model 3")
    assert not mentions_vehicle(
        "Am General Hummer (Certified)", "Toyota", "Corolla"
    )
    assert mentions_vehicle("2018 Mercedes-Benz C200", "Mercedes-Benz", "C200")

    assert _equivalent(_model_key("mazda", "mx-5"), _model_key("mazda", "mx-5 miata"))
    assert not _equivalent(_model_key("ford", "ranger"), _model_key("ford", "ranger raptor"))
    assert not _equivalent(_model_key("honda", "civic"), _model_key("honda", "civic type r"))
    assert not _equivalent(_model_key("mazda", "cx3"), _model_key("mazda", "cx30"))

    petrol = calculate_tco(40000, years_owned=1, annual_km=15000, fuel_efficiency=9.5)
    ev = calculate_tco(
        40000, years_owned=1, annual_km=15000, energy_kwh_per_100km=14.5
    )
    assert ev["breakdown"]["Fuel"] < petrol["breakdown"]["Fuel"]
    assert ev["breakdown"]["Fuel"] < 1200

    rust_docs = [
        "Owners report rust issues along the rear chassis after ten years near the coast. "
        "The same rust comes back after repair if the underbody is not treated.",
        "There is no rust on well-kept examples stored in a dry garage. "
        "Oil consumption is a separate complaint on high-kilometre engines after 200000 km. "
        "Several workshops also mentioned oil leaks from the valve cover gasket.",
    ]
    issues = extract_frequent_issues(rust_docs)
    names = {item.name for item in issues}
    assert "Rust and corrosion" in names, issues
    assert "Oil leaks or consumption" in names, issues
    rust = next(item for item in issues if item.name == "Rust and corrosion")
    assert rust.mentions >= 2
    assert rust.evidence
    assert rust.evidence[0].matched
    assert rust.evidence[0].source == "Test corpus"

    # Chassis-code history must not become a rust/issue evidence quote.
    wiki_only = extract_frequent_issues(
        [
            "The KE55 chassis designation code was introduced in 1974. "
            "The first generation was produced until 1979."
        ]
    )
    assert wiki_only == []

    years = list_model_years("Toyota", "Corolla")
    assert 2018 in years and 2022 in years, years
    assert years == sorted(years)
    assert years[0] <= 1998 and years[-1] >= 2022

    all_years = resolve_specs("Toyota", "Corolla")
    one_year = resolve_specs("Toyota", "Corolla", year=2018)
    assert one_year.year == 2018
    assert one_year.year_range == "2018"
    assert one_year.get("year_min") == 2018
    assert one_year.get("year_max") == 2018
    assert one_year.get("listing_count", 0) < all_years.get("listing_count", 0)
    assert one_year.get("price_median") is not None

    ok, message = verify_against_government_data("Toyota", "Corolla")
    assert ok
    assert "government" not in message.casefold()
    assert "factory support" in message.casefold()

    grey, grey_msg = verify_against_government_data("Pontiac", "Firebird")
    assert not grey
    assert "grey import" in grey_msg.casefold() or "limited" in grey_msg.casefold()

    _check_safety_records()
    _check_us_market_names()
    _check_brand_marks()
    _check_short_model_names()
    _check_search_filters()
    _check_fleet_data()

    print("Fix regression checks passed.")


def _check_safety_records() -> None:
    """Regulator records become issue categories that keep their reference."""
    recalls = [
        Recall(
            campaign="18V901000",
            component="POWER TRAIN:AUTOMATIC TRANSMISSION:TORQUE CONVERTER",
            summary="Toyota is recalling certain vehicles for a torque converter fault.",
            consequence="Loss of motive power.",
            remedy="Dealers will inspect and replace the converter.",
            reported="21/12/2018",
            year=2019,
            url="https://www.nhtsa.gov/recalls?nhtsaId=18V901000",
        ),
    ]
    complaints = [
        Complaint(
            odi="11724036",
            component="ELECTRICAL SYSTEM",
            summary="THE CONTACT STATED THAT THE DASH WARNING LIGHTS FAILED.",
            filed="08/04/2026",
            year=2019,
            crash=False,
            fire=False,
            url="https://www.nhtsa.gov/vehicle/2019/TOYOTA/COROLLA",
        ),
    ]

    safety_issues = issues_from_safety_records(recalls, complaints)
    by_name = {issue.name: issue for issue in safety_issues}
    assert "Gearbox and transmission" in by_name, by_name
    assert "Electrical faults" in by_name, by_name

    gearbox = by_name["Gearbox and transmission"]
    assert gearbox.severity.startswith("Recall"), gearbox.severity
    assert "18V901000" in gearbox.source_note
    assert gearbox.evidence[0].url.endswith("18V901000")

    # Shouty complaint text is made readable without being reworded.
    electrical = by_name["Electrical faults"]
    quote = electrical.evidence[0].text
    assert quote != quote.upper(), quote
    assert "dash warning lights failed" in quote.casefold(), quote

    # A recall outranks a text mention when both land in one category.
    text_issues = extract_frequent_issues(
        [
            "Owners report transmission issues after the first service. "
            "A second owner said the gearbox issues returned within a year."
        ]
    )
    merged = {issue.name: issue for issue in merge_issues(safety_issues, text_issues)}
    combined = merged["Gearbox and transmission"]
    assert combined.severity.startswith("Recall"), combined.severity
    assert combined.mentions > gearbox.mentions


def _check_short_model_names() -> None:
    """A one-character model name must not borrow another model's fleet count."""
    if not os.path.exists(au_fleet.CACHE_CSV):
        return

    mazda3 = au_fleet.fleet_record("Mazda", "3")
    if mazda3 is not None:
        # '323' and '626' start with '3' and '6'; neither is the modern car.
        assert mazda3.model.casefold() in ("3", "mazda3"), mazda3.model

    mazda6 = au_fleet.fleet_record("Mazda", "6")
    if mazda6 is not None:
        assert mazda6.model.casefold() in ("6", "mazda6"), mazda6.model

    # Longer names still prefix-match, so a trim suffix keeps resolving.
    corolla = au_fleet.fleet_record("Toyota", "Corolla Ascent")
    assert corolla is not None
    assert corolla.model.casefold().startswith("corolla"), corolla.model


def _check_brand_marks() -> None:
    """Emblems must not come from a name search, and known mismatches are rejected."""
    # A make with no article is a monogram, never a guessed image.
    unknown = brand_marks.brand_mark("NotARealMarque")
    assert not unknown.has_image
    assert unknown.monogram == "N"

    # Multi-word makes use initials.
    assert brand_marks.BrandMark("Alfa Romeo").monogram == "AR"
    assert brand_marks.BrandMark("Land Rover").monogram == "LR"

    # Filenames that previously appeared as "the logo" and were wrong.
    assert not brand_marks._is_graphic("Atari_Jaguar_logo.svg")
    assert not brand_marks._is_graphic("IPad_Mini_logo_(2021).svg")
    assert not brand_marks._is_graphic("Scuola_Holden_(Italy,_2019)_-_Logo.svg")
    assert not brand_marks._is_graphic("HSV_Barmbek-Uhlenhorst_Logo.svg")
    assert not brand_marks._is_graphic("Volvo_Trucks_Logo.png")
    assert not brand_marks._is_graphic("Fiat_Chrysler_Automobiles_logo.svg")
    assert not brand_marks._is_graphic("Genesis_G90_3.5T.jpg")
    assert not brand_marks._is_graphic("Registered_trademark_img_06.png")
    assert brand_marks._is_graphic("Toyota carlogo.svg")
    assert brand_marks._is_graphic("Mazda logo.svg")

    # Pins exist for the volume Australian brands the user actually opens.
    for make in ("Toyota", "Mazda", "Ford", "Holden", "Hyundai", "Kia"):
        key = make.casefold()
        assert key in brand_marks.PINNED_FILES, make

    toyota = brand_marks.brand_mark("Toyota")
    assert toyota.has_image
    assert "Toyota" in toyota.image_url
    assert "carlogo" in toyota.image_url
    assert "Registered_trademark" not in toyota.image_url

    nissan = brand_marks.brand_mark("Nissan")
    assert "Nissan" in nissan.image_url
    assert "wordmark" not in nissan.image_url.casefold()

    # HSV and FPV must not inherit the parent company's mark.
    assert brand_marks._articles_for("HSV") == ("Holden Special Vehicles",)
    assert brand_marks._articles_for("FPV") == ("Ford Performance Vehicles",)
    hsv = brand_marks.brand_mark("HSV")
    assert hsv.monogram == "HSV"
    assert not hsv.has_image
    assert brand_marks.BrandMark("BMW").monogram == "BMW"


def _check_us_market_names() -> None:
    """Australian nameplates resolve to the right US model, or to nothing."""
    # Same car, different US badge.
    for (make, model), expected in (
        (("Nissan", "X-Trail"), "Rogue"),
        (("Kia", "Cerato"), "Forte"),
        (("Hyundai", "i30"), "Elantra GT"),
        (("Mazda", "3"), "Mazda3"),
        (("Toyota", "Kluger"), "Highlander"),
    ):
        match = us_market_name(make, model)
        assert match.available, (make, model)
        assert match.name == expected, (model, match.name)
        assert match.aliased
        assert match.note

    # Unchanged where the name is already the US one.
    plain = us_market_name("Toyota", "Corolla")
    assert plain.name == "Corolla"
    assert not plain.aliased

    # The HiLux is not a Tacoma. Borrowing Tacoma recalls would attribute
    # faults to a vehicle that never had them.
    hilux = us_market_name("Toyota", "HiLux")
    assert not hilux.available
    assert "Tacoma" in hilux.note

    # Australian-only nameplates and brands report why, not a bare failure.
    for make, model in (
        ("Holden", "Commodore"),
        ("Ford", "Falcon"),
        ("Mitsubishi", "Triton"),
        ("Isuzu", "D-Max"),
    ):
        match = us_market_name(make, model)
        assert not match.available, (make, model)
        assert match.note, (make, model)
        assert match.name is None

    # Case and punctuation must not change the answer.
    assert us_market_name("nissan", "x trail").name == "Rogue"
    assert us_market_name("KIA", "CERATO").name == "Forte"


def _check_search_filters() -> None:
    """Only real publisher article URLs are offered as fetch targets."""
    assert web_search.is_review_publisher("https://www.drive.com.au/reviews/x-review/")
    assert web_search.is_review_publisher("https://www.carexpert.com.au/toyota/corolla/2019")

    # Staging mirrors sit behind an auth wall and must not be fetched.
    assert not web_search.is_review_publisher(
        "https://staging-www.carsguide.com.au/toyota/corolla/2019"
    )
    # These answer 403 to every fingerprint, so they are not worth a request.
    assert not web_search.is_review_publisher("https://www.carsguide.com.au/toyota/corolla")
    assert not web_search.is_review_publisher("https://www.productreview.com.au/listings/x")
    assert not web_search.is_review_publisher("https://www.facebook.com/marketplace/x")
    assert not web_search.is_review_publisher("https://en.wikipedia.org/wiki/Toyota_Corolla")

    assert web_search.publisher_label("https://www.drive.com.au/a") == "Drive"

    # DuckDuckGo wraps some results in a redirect; the target must be unwrapped.
    wrapped = "//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.drive.com.au%2Fa&amp;rut=abc"
    assert web_search._result_url(wrapped) == "https://www.drive.com.au/a"


def _check_fleet_data() -> None:
    """Australian registration counts load from the BITRE table."""
    if not os.path.exists(au_fleet.CACHE_CSV):
        print("  (skipped BITRE checks: registration CSV not downloaded)")
        return

    corolla = au_fleet.fleet_record("Toyota", "Corolla")
    assert corolla is not None
    assert corolla.registered > 100000, corolla
    assert 0 < corolla.share_of_make <= 1

    # Zero-count rows must not imply a motive power the model never had.
    commodore = au_fleet.fleet_record("Holden", "Commodore")
    assert commodore is not None
    assert "Battery/Fuel-cell electric" not in commodore.motive_powers, commodore

    tesla = au_fleet.fleet_record("Tesla", "Model 3")
    assert tesla is not None
    assert tesla.motive_powers == ("Battery/Fuel-cell electric",), tesla

    assert au_fleet.fleet_record("Toyota", "Notacar") is None
    assert au_fleet.fleet_total() > 10_000_000


if __name__ == "__main__":
    main()
