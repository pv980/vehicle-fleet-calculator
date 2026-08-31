"""
Checks that the spec resolver returns sane sheets and reports how much of the
selectable catalogue it can actually describe.

Run directly: python test_spec_resolver.py
"""

from search import search_makes, search_models
from spec_resolver import (
    SOURCE_MARKET,
    SOURCE_SPEC,
    coverage_summary,
    parse_title,
    resolve_specs,
)

# Titles that broke the CSV's own Brand and Model columns.
TITLE_CASES = [
    ("2017 Land Rover Range Rover Evoque TD4 180 HSE", ("Land Rover", "Range Rover")),
    ("2013 Land Rover Discovery 4 3.0 TDV6", ("Land Rover", "Discovery")),
    ("2018 Hyundai Santa FE Highlander Crdi (4X4)", ("Hyundai", "Santa FE")),
    ("2012 Jeep Grand Cherokee WK Laredo", ("Jeep", "Grand Cherokee")),
    ("2015 Toyota Landcruiser Workmate (4X4)", ("Toyota", "Land Cruiser")),
    ("2019 Tesla Model 3 Standard Range Plus", ("Tesla", "Model 3")),
    ("2021 Tesla Model S", ("Tesla", "Model S")),
    ("2013 Alfa Romeo Mito", ("Alfa Romeo", "Mito")),
    ("2010 Aston Martin DB9 Volante", ("Aston Martin", "DB9")),
    ("2022 BMW 430I M Sport", ("BMW", "430I")),
    ("2022 Mazda CX-5 Touring", ("Mazda", "CX-5")),
]


def check_title_parsing() -> None:
    print("=" * 78)
    print("TITLE PARSING")
    print("=" * 78)
    for title, expected in TITLE_CASES:
        actual = parse_title(title)
        status = "ok " if actual == expected else "BAD"
        print(f"  {status} {str(actual):34} <- {title}")
        assert actual == expected, f"{title}: got {actual}, wanted {expected}"

SAMPLES = [
    ("Toyota", "Corolla"),
    ("Toyota", "Land Cruiser"),
    ("Hyundai", "Santa Fe"),
    ("Jeep", "Grand Cherokee"),
    ("Mazda", "Cx-5"),
    ("Ford", "Mustang"),
    ("Tesla", "Model 3"),
    ("Mitsubishi", "Triton"),
    ("Ford", "Crown Victoria"),
]


def describe_samples() -> None:
    print("=" * 78)
    print("SAMPLE RESOLUTION")
    print("=" * 78)
    for make, model in SAMPLES:
        sheet = resolve_specs(make, model)
        label = f"{make} {model}"
        if sheet.is_empty:
            print(f"{label:26} no data")
            continue

        power = sheet.get("power_kw")
        ptw = sheet.power_to_weight
        print(
            f"{label:26} sources={','.join(sorted(sheet.sources_used)):13} "
            f"years={sheet.year_range or '-':10} "
            f"power={f'{power} kW' if power else '-':>8} "
            f"p/w={f'{ptw:.0f} kW/t' if ptw else '-':>10} "
            f"disp={sheet.get('engine_displacement_cc') or '-':>5} "
            f"cyl={sheet.get('cylinders') or '-':>2} "
            f"econ={sheet.get('fuel_efficiency_l_per_100km') or '-':>4} "
            f"drive={sheet.get('drivetrain') or '-':>4} "
            f"seats={sheet.get('seating') or '-':>2} "
            f"median={sheet.get('price_median') or 0:>7,} "
            f"n={sheet.get('listing_count') or 0}"
        )


def report_catalogue_coverage() -> None:
    """Walks every selectable make/model and counts how many resolve."""
    print()
    print("=" * 78)
    print("CATALOGUE COVERAGE")
    print("=" * 78)

    total = both = market_only = spec_only = empty = 0
    for make in search_makes(""):
        for model in search_models("", make):
            total += 1
            sheet = resolve_specs(make, model)
            if sheet.is_empty:
                empty += 1
                continue
            sources = sheet.sources_used
            if SOURCE_SPEC in sources and SOURCE_MARKET in sources:
                both += 1
            elif SOURCE_SPEC in sources:
                spec_only += 1
            else:
                market_only += 1

    resolved = total - empty
    print(f"selectable models      {total:6,}")
    print(f"resolved with specs    {resolved:6,}  ({resolved / total * 100:5.1f}%)")
    print(f"  curated + market     {both:6,}")
    print(f"  curated only         {spec_only:6,}")
    print(f"  market only          {market_only:6,}")
    print(f"no data                {empty:6,}  ({empty / total * 100:5.1f}%)")


def main() -> None:
    check_title_parsing()
    print()
    print("market aggregate:", coverage_summary())
    describe_samples()
    report_catalogue_coverage()

    # A curated vehicle must expose the performance figures the dashboard needs.
    corolla = resolve_specs("Toyota", "Corolla")
    assert corolla.get("power_kw") == 103, corolla.get("power_kw")
    assert corolla.source("power_kw") == SOURCE_SPEC
    assert corolla.power_to_weight is not None

    # Market data must never manufacture a power figure. Checked against every
    # model that resolves from listings alone, not one hand-picked example.
    market_only = 0
    for make in search_makes(""):
        for model in search_models("", make):
            sheet = resolve_specs(make, model)
            if sheet.is_empty or sheet.sources_used != {SOURCE_MARKET}:
                continue
            market_only += 1
            assert sheet.get("power_kw") is None, f"{make} {model} invented power"
            assert sheet.get("torque_nm") is None, f"{make} {model} invented torque"
            assert sheet.get("curb_weight_kg") is None, f"{make} {model} invented mass"

    assert market_only > 0, "expected some market-only vehicles to check"
    print(f"Checked {market_only} market-only vehicles for invented figures.")

    print()
    print("All assertions passed.")


if __name__ == "__main__":
    main()
