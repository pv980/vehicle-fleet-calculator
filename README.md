# Aussie Fleet Intelligence

Australian used-car brief: asking prices, factory specifications, registration
counts, review sentiment, recall history and running costs — assembled on
demand in a Streamlit garage.

Open **How it works** in the top bar of the running site for the full owner's
manual (sources, scoring rules, and how the product was built). This file is
the short version for running it locally.

## Quick start

```bash
pip install -r requirements.txt
streamlit run app.py
```

The app opens at http://localhost:8501. On first run it downloads the vehicle
make/model catalogue automatically if the JSON files are missing.

## Configuration

Image lookups work without any setup (Wikimedia Commons). To use Google
Programmable Search for higher-quality images, copy `.env.example` to `.env` and
fill in your credentials:

```bash
cp .env.example .env
```

| Variable | Purpose |
| --- | --- |
| `GOOGLE_API_KEY` | Google Cloud API key |
| `GOOGLE_CSE_ID` | Programmable Search Engine ID |

Google search additionally requires that the **Custom Search API** is enabled for
the key's project in the Google Cloud Console, and that the search engine has
image search enabled. If Google returns an error the app logs it once, disables
Google for that session, and falls back to Wikimedia Commons.

> `.env` is gitignored. Never commit real credentials.

## Project layout

| File | Responsibility |
| --- | --- |
| `app.py` | Streamlit UI, caching, The garage / How it works navigation |
| `how_it_works.py` | In-app owner's manual |
| `.streamlit/config.toml` | Theme: colours, fonts, radius (light and dark) |
| `theme.py` | Editorial layout pieces and stylesheet |
| `brand_marks.py` | Pinned manufacturer emblems |
| `analytics.py` | Depreciation curve and TCO calculations |
| `search.py` | Make/model autocomplete and registry verification |
| `car_specs.py` | Hand-checked specifications for common models |
| `spec_resolver.py` | Merges curated specs with figures aggregated from listings |
| `dashboard_ui.py` | Hero, gauges, intelligence and market panels |
| `image_search.py` | Vehicle photo lookup with fallbacks |
| `download_car_db.py` | Builds the make/model catalogue from an open dataset |
| `scrapers/` | Per-marketplace listing scrapers |
| `test_search.py` | Smoke test for image lookups |
| `test_spec_resolver.py` | Spec resolution, name parsing and coverage report |
| `test_app_smoke.py` | Renders the garage and the guide headlessly |

## Where specifications come from

Every selected vehicle gets a specification dashboard built from two sources,
merged per field with the curated figures taking precedence:

1. **`car_specs.py`** — power, torque, kerb weight, acceleration and dimensions
   for a representative variant of common models. This is the only source
   for performance figures.
2. **`Australian Vehicle Prices.csv`** — engine size, cylinders, fuel type and
   consumption, transmission, drivetrain, body, doors, seats, year span and
   asking prices, aggregated per model across 16.7k real classified listings.

Figures are never extrapolated from one another. A model with no curated entry
shows empty power and torque gauges rather than an estimate, and the
"Where these figures come from" panel names the source for each vehicle.

Because the community catalogue is built from a US registry, most of its 5,062
entries were never sold here and have no specs behind them. The sidebar
therefore offers the ~790 models that do resolve; toggle **Include models with
no spec data** to browse the full catalogue.

Run `python test_spec_resolver.py` for a coverage report.

## Theming

Colours, fonts and corner radius live in `.streamlit/config.toml` using
Streamlit's native theming. Both light and dark palettes are defined, so the
light/dark toggle in the app's menu (top right) works. Edit the
`[theme.light]` / `[theme.dark]` sections to rebrand.

## Data

- `aussie_vehicles.json` / `aussie_gov_registry.json` — make/model catalogue,
  rebuilt with `python download_car_db.py`.
- `live_scraped_cars.csv` — output of the in-app live scrape.
- `Australian Vehicle Prices.csv` — reference dataset, refreshed monthly by the
  GitHub Actions workflow in `.github/workflows/update_data.yml`.

## Tests

```bash
python test_fixes.py
python test_sentiment.py
python test_app_smoke.py
```
