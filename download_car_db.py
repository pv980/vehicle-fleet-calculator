"""
Builds the local vehicle make/model catalogue from an open-source dataset.

Run directly (`python download_car_db.py`) to refresh the files, or call
`build_vehicle_database()` from the app to self-heal a missing database.
"""

import json

import requests

GITHUB_RAW_URL = "https://raw.githubusercontent.com/arthurkao/vehicle-make-model-data/master/json_data.json"

COMMUNITY_CACHE = "aussie_vehicles.json"
GOV_REGISTRY_DB = "aussie_gov_registry.json"


def build_vehicle_database() -> int:
    """
    Downloads the dataset and writes both catalogue files.
    Returns the number of brands written. Raises on network/parse failure.
    """
    response = requests.get(GITHUB_RAW_URL, timeout=30)
    response.raise_for_status()
    raw_data = response.json()

    formatted_db: dict[str, list[str]] = {}
    for item in raw_data:
        make, model = item.get("make"), item.get("model")
        if not make or not model:
            continue

        make = make.strip().title()
        model = model.strip().title()
        models = formatted_db.setdefault(make, [])
        if model not in models:
            models.append(model)

    for models in formatted_db.values():
        models.sort()

    for path in (COMMUNITY_CACHE, GOV_REGISTRY_DB):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(formatted_db, f, indent=4)
    # Both files are the same open catalogue. The app must not present
    # GOV_REGISTRY_DB as an Australian government API.

    return len(formatted_db)


if __name__ == "__main__":
    print("Fetching real vehicle database from GitHub...")
    try:
        brand_count = build_vehicle_database()
        print(f"Success! Downloaded {brand_count} vehicle brands.")
        print("Both JSON files are ready. You can now run or refresh your Streamlit app!")
    except requests.exceptions.RequestException as e:
        print(f"Failed to download database: {e}")
        print("Install dependencies first with: pip install -r requirements.txt")
