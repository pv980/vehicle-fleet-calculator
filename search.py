import json
import os
import re

COMMUNITY_CACHE = "aussie_vehicles.json"
GOV_REGISTRY_DB = "aussie_gov_registry.json"

# Brands with official factory support in Australia (2024+).
CORE_AUS_BRANDS = frozenset(
    brand.casefold()
    for brand in (
        # Japanese
        "Toyota", "Honda", "Nissan", "Mazda", "Subaru", "Mitsubishi", "Suzuki",
        "Lexus", "Infiniti", "Isuzu",
        # German
        "Volkswagen", "Mercedes-Benz", "BMW", "Audi", "Opel", "Porsche",
        # Korean
        "Hyundai", "Kia", "Genesis",
        # American
        "Ford", "Chevrolet", "Chrysler", "Dodge", "Jeep", "Ram", "Tesla",
        # French
        "Peugeot", "Citroen", "Renault", "DS",
        # British
        "Jaguar", "Land Rover", "Mini", "Bentley", "Rolls-Royce", "Aston Martin",
        # Chinese
        "BYD", "MG", "Great Wall", "Geely", "Haval", "Chery", "LDV", "GWM",
        # Italian
        "Ferrari", "Lamborghini", "Maserati", "Fiat", "Alfa Romeo",
        # Swedish / other
        "Volvo", "Polestar", "Skoda", "Cupra", "Acura",
    )
)

# Cache parsed JSON per file, invalidated by modification time.
_json_cache: dict[str, tuple[float, dict]] = {}


def _load_json(filename: str, default_data: dict) -> dict:
    """Loads and caches a JSON catalogue, re-reading only when the file changes."""
    if not os.path.exists(filename):
        return default_data

    try:
        mtime = os.path.getmtime(filename)
        cached = _json_cache.get(filename)
        if cached and cached[0] == mtime:
            return cached[1]

        with open(filename, "r", encoding="utf-8") as f:
            data = json.load(f)

        _json_cache[filename] = (mtime, data)
        return data
    except Exception:
        return default_data


def search_makes(searchterm: str) -> list:
    """Fast local autocomplete for vehicle makes."""
    catalogue = _load_json(COMMUNITY_CACHE, {})
    makes = sorted(catalogue.keys())
    if not searchterm:
        return makes
    return [m for m in makes if searchterm.lower() in m.lower()]


def search_models(searchterm: str, current_make: str) -> list:
    """Fast local autocomplete for models under a specific make."""
    catalogue = _load_json(COMMUNITY_CACHE, {})
    if not current_make or current_make not in catalogue:
        return []
    models = sorted(catalogue[current_make])
    if not searchterm:
        return models
    return [mo for mo in models if searchterm.lower() in mo.lower()]


def _model_in_catalogue(model: str, models: list) -> bool:
    """Whole-token match so '3' does not hit 'X3' or 'CX-30'."""
    needle = model.casefold().strip()
    if not needle:
        return False
    pattern = re.compile(rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])")
    return any(pattern.search(str(entry).casefold()) for entry in models)


def verify_against_government_data(brand: str, model: str) -> tuple:
    """
    Checks factory support in Australia and presence in the local catalogue.

    This is not a government API. Both JSON catalogues are built from the same
    open make/model dataset; the badge must not claim official registry data.
    """
    clean_brand = brand.strip()
    clean_model = model.strip()

    if clean_brand.casefold() not in CORE_AUS_BRANDS:
        return False, (
            f"{clean_brand} has limited official factory support in Australia "
            "or may be a grey import. Parts and insurance may carry a premium."
        )

    catalogue = _load_json(COMMUNITY_CACHE, {})
    catalogue_models = next(
        (
            models
            for make, models in catalogue.items()
            if make.casefold() == clean_brand.casefold()
        ),
        None,
    )

    if catalogue_models is None:
        return True, (
            f"{clean_brand} has official Australian factory support. "
            "The local catalogue does not list this brand separately."
        )

    if _model_in_catalogue(clean_model, catalogue_models):
        return True, (
            f"{clean_brand} has official Australian factory support, and "
            f"{clean_model} is in the local make/model catalogue."
        )

    return True, (
        f"{clean_brand} has official Australian factory support, but "
        f"{clean_model} was not found in the local catalogue."
    )


# Indicative Australian price bands (AUD) used when live listings are unavailable.
PRICE_RANGES_BY_CATEGORY = {
    "Economy": {
        "Toyota Corolla": (20000, 40000),
        "Toyota Yaris": (18000, 35000),
        "Mazda3": (22000, 42000),
        "Hyundai i30": (20000, 38000),
        "Kia Cerato": (19000, 36000),
        "Honda Civic": (25000, 45000),
    },
    "SUV": {
        "Toyota RAV4": (35000, 60000),
        "Mazda CX-5": (38000, 65000),
        "Hyundai Tucson": (32000, 55000),
        "Kia Sportage": (33000, 58000),
        "Nissan X-Trail": (34000, 56000),
        "Honda CR-V": (40000, 68000),
    },
    "Pickup": {
        "Ford Ranger": (40000, 75000),
        "Toyota Hilux": (42000, 80000),
        "Mazda B-Series": (38000, 70000),
        "Isuzu D-Max": (35000, 65000),
    },
    "Luxury": {
        "Mercedes-Benz C-Class": (70000, 120000),
        "BMW 3 Series": (65000, 110000),
        "Audi A4": (68000, 115000),
        "Lexus IS": (72000, 125000),
    },
}

# Flattened once at import time rather than rebuilt on every lookup.
_MARKET_INDEX = {
    f"{name}".casefold(): {"category": category, "price_range": price_range}
    for category, models in PRICE_RANGES_BY_CATEGORY.items()
    for name, price_range in models.items()
}


def check_market_availability(brand: str, model: str) -> dict:
    """Checks market availability and common price ranges for a vehicle."""
    key = f"{brand.strip()} {model.strip()}".casefold()
    match = _MARKET_INDEX.get(key)

    if match:
        low, high = match["price_range"]
        return {
            "available": True,
            "category": match["category"],
            "price_range": match["price_range"],
            "common_price": (low + high) // 2,
            "market_trend": "Stable",
            "recommendation": "Good choice",
        }

    return {
        "available": True,
        "category": "Unknown",
        "price_range": (10000, 200000),
        "common_price": None,
        "market_trend": "Limited data",
        "recommendation": "Verify pricing with local dealers",
    }
