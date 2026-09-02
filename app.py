import os
import re
from datetime import datetime

import pandas as pd
import streamlit as st

import au_fleet
from analytics import NATIONAL_ELECTRICITY_AUD_PER_KWH, calculate_tco
from dashboard_ui import (
    render_hero,
    render_intel_panel,
    render_spec_panels,
    render_vehicle_description,
)
from download_car_db import COMMUNITY_CACHE, GOV_REGISTRY_DB, build_vehicle_database
import brand_marks
import theme
from image_search import fetch_car_image, google_status
from scrapers.common import mentions_vehicle
from search import search_makes, search_models, verify_against_government_data
from spec_resolver import list_model_years, resolve_specs, supported_catalogue
from wikipedia_lookup import fetch_wikipedia_page

# ==========================================
# 0. PAGE CONFIGURATION (Must be first)
# ==========================================
st.set_page_config(
    page_title="Aussie Fleet Intelligence",
    page_icon=":material/directions_car:",
    layout="wide",
)

LISTINGS_CSV = "live_scraped_cars.csv"
MARKET_SOURCES = ("CarsGuide", "Carsales", "Cars24", "Facebook Marketplace")
TITLE_YEAR_RE = re.compile(r"\b((?:19|20)\d{2})\b")

# Used to estimate an original MSRP from the observed second-hand average.
MSRP_MARKET_MULTIPLIER = 1.4

# Shown on the opening plate so the empty state already feels like a marque
# hall rather than a form waiting to be filled.
FEATURED_MAKES = (
    "Toyota",
    "Mazda",
    "Ford",
    "Holden",
    "Hyundai",
    "Kia",
    "Nissan",
    "Volkswagen",
)

# Images come from external APIs, so results are cached for a day to keep
# reruns (slider/selectbox changes) instant instead of re-querying the network.
IMAGE_CACHE_TTL = 60 * 60 * 24


def _title_year(title: str) -> int | None:
    match = TITLE_YEAR_RE.search(str(title))
    return int(match.group(1)) if match else None


# ==========================================
# 1. CACHED DATA LOADERS
# ==========================================
@st.cache_data(show_spinner=False)
def _read_listings(file_mtime: float) -> pd.DataFrame:
    """Reads the scraped listings CSV. Re-runs only when the file changes."""
    try:
        return pd.read_csv(LISTINGS_CSV)
    except Exception:
        return pd.DataFrame()


def load_live_listings(
    make: str, model: str, year: int | None = None
) -> pd.DataFrame:
    """Returns listings from live_scraped_cars.csv matching the make and model."""
    if not os.path.exists(LISTINGS_CSV):
        return pd.DataFrame()

    df = _read_listings(os.path.getmtime(LISTINGS_CSV))
    if df.empty or "Title" not in df.columns:
        return pd.DataFrame()

    mask = df["Title"].astype(str).map(lambda title: mentions_vehicle(title, make, model))
    matched = df[mask]
    if year is None or matched.empty:
        return matched
    years = matched["Title"].astype(str).map(_title_year)
    return matched[years == year]


def parse_prices(prices: pd.Series) -> pd.Series:
    """Converts '$32,500' style strings into a numeric series, dropping bad rows."""
    cleaned = (
        prices.astype(str)
        .str.replace("$", "", regex=False)
        .str.replace(",", "", regex=False)
    )
    return pd.to_numeric(cleaned, errors="coerce").dropna()


@st.cache_data(ttl=IMAGE_CACHE_TTL, show_spinner=False)
def get_brand_mark(make: str, revision: int = 3):
    """
    The emblem for a make, or a monogram when none is verified.

    Replaces an image search that returned whatever shared the brand's name:
    Jaguar drew the Atari console logo, Mini drew Apple's iPad Mini.
    """
    return brand_marks.brand_mark(make)


@st.cache_data(ttl=IMAGE_CACHE_TTL, show_spinner=False)
def get_car_image_url(make: str, model: str, year: int | None = None) -> str:
    return fetch_car_image(make, model, year=year)


@st.cache_data(ttl=IMAGE_CACHE_TTL, show_spinner=False)
def get_short_description(
    make: str, model: str, year: int | None = None
) -> str:
    from web_intel import compose_description

    sheet = resolve_specs(make, model, year=year)
    wiki = fetch_wikipedia_page(make, model)
    return compose_description(make, model, sheet, wiki)


@st.cache_data(ttl=60 * 60 * 12, show_spinner=False)
def get_vehicle_intel(
    make: str, model: str, year: int | None = None, revision: int = 6
):
    from web_intel import build_vehicle_intel

    sheet = resolve_specs(make, model, year=year)
    return build_vehicle_intel(make, model, sheet, year=year)


@st.cache_data(show_spinner=False)
def get_fleet_record(make: str, model: str):
    """How many of this model are registered in Australia, per BITRE."""
    try:
        return au_fleet.fleet_record(make, model)
    except Exception:
        return None


@st.cache_data(show_spinner=False)
def get_spec_catalogue() -> dict[str, list[str]]:
    """Makes and models that resolve to a specification sheet."""
    community = {make: search_models("", make) for make in search_makes("")}
    return supported_catalogue(community)



def run_garage() -> None:
    """The vehicle dossier — the main product surface."""
    theme.inject()

    # ==========================================
    # 2. SELF-HEALING DATABASE CHECK
    # ==========================================
    if not (os.path.exists(COMMUNITY_CACHE) and os.path.exists(GOV_REGISTRY_DB)):
        st.warning(
            "Vehicle database missing. Downloading the open-source dataset.",
            icon=":material/cloud_download:",
        )
        try:
            with st.spinner("Building vehicle database..."):
                brand_count = build_vehicle_database()
            st.success(
                f"Database built with {brand_count} brands. Reloading.",
                icon=":material/check_circle:",
            )
            st.rerun()
        except Exception as e:
            st.error(f"Could not download the database: {e}", icon=":material/error:")
            st.stop()

    if not os.path.exists(au_fleet.CACHE_CSV):
        try:
            with st.spinner("Fetching Australian vehicle registration data..."):
                au_fleet.download_fleet_data()
        except Exception as exc:
            # Registration counts are supplementary; the dashboard still works
            # without them, so this must not stop the app.
            st.caption(f":material/info: BITRE registration data unavailable ({exc}).")


    # A landing-page pill cannot write brand_select after the selectbox exists.
    # Staging the choice here means the widget reads it on the next run.
    if "pending_brand" in st.session_state:
        st.session_state.brand_select = st.session_state.pop("pending_brand")

    # ==========================================
    # 3. SIDEBAR — GLOBAL FILTERS
    # ==========================================
    with st.sidebar:
        st.subheader("The garage")
        st.caption("Choose a marque, then a model. Years follow the classified record.")

        # The community catalogue is sourced from a US registry, so most of its
        # entries were never sold here and have no specifications behind them.
        # Default to the vehicles the dashboard can actually describe.
        spec_catalogue = get_spec_catalogue()
        show_all = st.toggle(
            "Include models with no spec data",
            value=False,
            help="Adds every entry in the community catalogue, including vehicles "
            "never sold in Australia. Their dashboards will be empty.",
        )

        if show_all or not spec_catalogue:
            make_options = search_makes("")
        else:
            make_options = sorted(spec_catalogue)

        selected_make = st.selectbox(
            "Brand",
            options=[""] + make_options,
            placeholder="Choose a brand",
            key="brand_select",
        )

        selected_model = ""
        selected_year: int | None = None
        if selected_make:
            if show_all or selected_make not in spec_catalogue:
                model_options = search_models("", selected_make)
            else:
                model_options = spec_catalogue[selected_make]

            selected_model = st.selectbox(
                "Model",
                options=[""] + model_options,
                index=0,
                placeholder="Choose a model",
            )

            if selected_model:
                year_options = list_model_years(selected_make, selected_model)
                if year_options:
                    year_labels = ["All years"] + [str(year) for year in year_options]
                    year_choice = st.selectbox(
                        "Year",
                        options=year_labels,
                        index=0,
                        help="Model years seen in Australian classified listings for "
                        "this make and model. Market prices and ownership defaults "
                        "follow the year you pick.",
                    )
                    if year_choice != "All years":
                        selected_year = int(year_choice)
                else:
                    st.caption("No model-year breakdown in the classified dataset.")

        if selected_make and selected_model:
            if st.button(
                "Run live scrape",
                icon=":material/travel_explore:",
                type="primary",
                width="stretch",
            ):
                with st.spinner("Querying Australian marketplaces..."):
                    from scrapers import scrape_all_sources

                    results_count = scrape_all_sources(
                        selected_make, selected_model, year=selected_year
                    )

                if results_count > 0:
                    st.toast(f"Pulled {results_count} live listings", icon=":material/check:")
                    st.rerun()
                else:
                    st.warning("No listings found.", icon=":material/search_off:")

        image_source_note = google_status()
        if image_source_note:
            st.caption(":material/image: Images from Wikimedia Commons")
            with st.expander("Why not Google?", icon=":material/help:"):
                st.caption(image_source_note)


    # ==========================================
    # 4. HEADER
    # ==========================================
    theme.masthead(
        "Aussie Fleet ",
        "Intelligence",
        "Australian market · verified sources",
    )

    if not (selected_make and selected_model):
        theme.landing(
            "A dossier for every car that matters here",
            "Pick a brand and model in the garage. The page then gathers review "
            "sentiment, recall records, Australian registrations and asking prices "
            "for that exact vehicle — nothing invented to fill a gap.",
            [get_brand_mark(make) for make in FEATURED_MAKES],
        )
        familiar = st.pills(
            "A familiar nameplate",
            options=list(FEATURED_MAKES),
            label_visibility="collapsed",
        )
        if familiar and st.session_state.get("brand_select") != familiar:
            st.session_state.pending_brand = familiar
            st.rerun()
        st.stop()


    # ==========================================
    # 5. DATA FOR THE SELECTED VEHICLE
    # ==========================================
    listings_df = load_live_listings(selected_make, selected_model, selected_year)
    specs = resolve_specs(selected_make, selected_model, year=selected_year)
    is_verified, verification_msg = verify_against_government_data(
        selected_make, selected_model
    )

    market_avg = 0.0
    total_listings = 0
    if not listings_df.empty and "Price" in listings_df.columns:
        clean_prices = parse_prices(listings_df["Price"])
        if not clean_prices.empty:
            market_avg = float(clean_prices.mean())
            total_listings = len(clean_prices)

    has_live_data = total_listings > 0
    has_spec_data = not specs.is_empty
    dataset_median = specs.get("price_median")
    dataset_high = specs.get("price_high")
    has_price_basis = has_live_data or bool(dataset_median)

    if has_live_data:
        baseline_price = float(market_avg)
    elif dataset_median:
        baseline_price = float(dataset_median)
    else:
        baseline_price = None

    reference_price = market_avg if has_live_data else (baseline_price or 0.0)
    if dataset_high:
        high_ask = float(dataset_high)
        high_ask_help = (
            "Upper decile of classified asking prices for this model — not a factory MSRP."
        )
    elif baseline_price:
        high_ask = float(baseline_price) * MSRP_MARKET_MULTIPLIER
        high_ask_help = (
            f"Rough stand-in for a new-car price: observed ask × {MSRP_MARKET_MULTIPLIER}. "
            "Not a factory MSRP."
        )
    else:
        high_ask = None
        high_ask_help = "No local asking price to estimate from."

    value_lost = (high_ask - reference_price) if high_ask and reference_price else None
    depreciation_pct = (value_lost / high_ask * 100) if high_ask and value_lost else 0


    # ==========================================
    # 6. VEHICLE HERO PLATE
    # ==========================================
    render_hero(
        specs,
        image_url=get_car_image_url(selected_make, selected_model, selected_year) or None,
        mark=get_brand_mark(selected_make),
    )

    fleet_record = get_fleet_record(selected_make, selected_model)

    chips: list[tuple[str, bool]] = []
    if selected_year:
        chips.append((str(selected_year), False))
    if is_verified:
        chips.append(("AU factory support", True))
    else:
        chips.append(("Limited AU support", False))
    if not has_spec_data:
        chips.append(("No Australian spec data", False))
    if fleet_record:
        chips.append((f"{fleet_record.registered:,} registered", True))
    theme.identity_strip(chips)

    if not is_verified and verification_msg:
        st.caption(verification_msg)
    elif is_verified and verification_msg:
        st.caption(verification_msg)

    if fleet_record:
        powers = ", ".join(fleet_record.motive_powers) or "not stated"
        share = (
            f" — {fleet_record.share_of_make:.0%} of registered {fleet_record.make}s"
            if fleet_record.share_of_make is not None
            else ""
        )
        with st.expander("Australian registration record", icon=":material/fact_check:"):
            st.caption(
                f"{fleet_record.registered:,} {fleet_record.make} {fleet_record.model} "
                f"were registered nationally at 31 January 2025{share}. "
                f"Motive power recorded: {powers}. Source: "
                f"[{au_fleet.DATASET_TITLE}]({au_fleet.DATASET_PAGE})."
            )

    render_vehicle_description(
        get_short_description(selected_make, selected_model, selected_year)
    )


    # ==========================================
    # 7. DETAIL TABS
    # ==========================================
    overview_tab, reviews_tab, market_tab, ownership_tab = st.tabs(
        [
            "Overview",
            "Intelligence",
            "Market",
            "Ownership",
        ],
        on_change="rerun",
    )

    with overview_tab:
        if overview_tab.open:
            theme.section(
                "01",
                "Valuation at a glance",
                "Asking prices observed in Australian classifieds. No factory MSRP is implied.",
            )
            with st.container(horizontal=True):
                st.metric(
                    "High asking price",
                    high_ask,
                    format="$%,.0f",
                    border=True,
                    help=high_ask_help,
                )
                st.metric(
                    "Market average",
                    market_avg if has_live_data else None,
                    format="$%,.0f",
                    border=True,
                    help="Mean price across all scraped marketplace listings.",
                )
                st.metric(
                    "Gap to high ask",
                    value_lost,
                    delta=None if value_lost is None else f"-{depreciation_pct:.1f}%",
                    delta_color="inverse",
                    format="$%,.0f",
                    border=True,
                    help="Difference between the high asking price and the live or dataset average.",
                )
                st.metric(
                    "Listings found",
                    total_listings,
                    delta_description="across 4 marketplaces",
                    border=True,
                )

            if not has_spec_data:
                st.warning(
                    f"The {selected_make} {selected_model} is not in the Australian classified "
                    "dataset. Market prices and ownership costs are not estimated from a "
                    "generic vehicle.",
                    icon=":material/info:",
                )
            elif not has_live_data:
                vehicle_label = f"{selected_make} {selected_model}"
                if selected_year:
                    vehicle_label = f"{selected_year} {vehicle_label}"
                if dataset_median:
                    st.caption(
                        f":material/info: No live listings yet. Figures use the "
                        f"{vehicle_label} median asking price of "
                        f"${dataset_median:,.0f} from "
                        f"{specs.get('listing_count', 0):,} classified listings. Run a live "
                        "scrape from the sidebar for current pricing."
                    )
                else:
                    st.caption(
                        ":material/info: No live listings for this vehicle yet. Run a live "
                        "scrape from the sidebar for real market data."
                    )

            theme.section(
                "02",
                "Specification portrait",
                "Fixed scales, so the same car always fills the same amount of bar.",
            )
            render_spec_panels(specs)

    with reviews_tab:
        if reviews_tab.open:
            st.caption(
                "Review pages are found by searching for this exact make, model and "
                "year, then read for owner sentiment and fault mentions. Recalls, "
                "owner complaints and crash ratings come from the US NHTSA safety "
                "register. Sources that block this network are listed as unavailable "
                "— nothing is invented to fill gaps."
            )
            with st.spinner(
                f"Collecting reviews, issues and photos for the "
                f"{selected_make} {selected_model}..."
            ):
                intel = get_vehicle_intel(
                    selected_make, selected_model, selected_year
                )
            render_intel_panel(intel)

    with market_tab:
        if market_tab.open:
            theme.section(
                "09",
                "Market prices",
                "Live marketplace rows plus the classified dataset when a scrape is empty.",
            )
            breakdown_data = []
            for src in MARKET_SOURCES:
                if listings_df.empty or "Source" not in listings_df.columns:
                    src_prices = pd.Series(dtype=float)
                else:
                    src_df = listings_df[
                        listings_df["Source"].astype(str).str.contains(
                            src, case=False, na=False
                        )
                    ]
                    src_prices = (
                        parse_prices(src_df["Price"])
                        if not src_df.empty
                        else pd.Series(dtype=float)
                    )

                count = len(src_prices)
                status = "Live verified" if count > 0 else "No data"

                breakdown_data.append(
                    {
                        "Platform": src,
                        "Average price": (
                            f"${src_prices.mean():,.0f}" if count > 0 else "—"
                        ),
                        "Listings": count,
                        "Status": status,
                        "_avg": float(src_prices.mean()) if count > 0 else None,
                    }
                )

            # The four marketplaces sit behind bot protection and often return
            # nothing, which left this tab empty. The classified dataset is real
            # Australian asking-price data for the same vehicle, so it is shown as
            # its own row rather than leaving four "No data" lines and a blank chart.
            dataset_count = int(specs.get("listing_count") or 0)
            if dataset_count:
                breakdown_data.append(
                    {
                        "Platform": "Classified dataset",
                        "Average price": f"${dataset_median:,.0f}" if dataset_median else "—",
                        "Listings": dataset_count,
                        "Status": "Dataset median",
                        "_avg": float(dataset_median) if dataset_median else None,
                    }
                )

            df_breakdown = pd.DataFrame(breakdown_data)
            table_col, chart_col = st.columns(2)

            with table_col:
                with st.container(border=True, height="stretch"):
                    st.markdown("**Platform breakdown**")
                    st.dataframe(
                        df_breakdown.drop(columns=["_avg"]),
                        width="stretch",
                        hide_index=True,
                        column_config={
                            "Platform": st.column_config.TextColumn(width="medium"),
                            "Average price": st.column_config.TextColumn(
                                help="Mean listing price on this platform."
                            ),
                            "Listings": st.column_config.NumberColumn(format="%d"),
                            "Status": st.column_config.TextColumn(width="small"),
                        },
                    )
                    st.caption(
                        "Marketplace rows only fill after a live scrape. CarsGuide, "
                        "Carsales and Cars24 sit behind bot protection that commonly "
                        "refuses this network, and Facebook Marketplace needs a login, "
                        "so an empty row means the site was unreachable — not that the "
                        "car is unlisted."
                    )

            with chart_col:
                with st.container(border=True, height="stretch"):
                    st.markdown("**Price variance by marketplace**")
                    chart_df = df_breakdown.dropna(subset=["_avg"])[["Platform", "_avg"]]
                    if chart_df.empty:
                        st.caption(
                            "No live listings and no classified dataset rows for this "
                            "vehicle. Run a live scrape from the sidebar."
                        )
                    else:
                        theme.rank_bars(
                            [
                                (
                                    str(row["Platform"]),
                                    float(row["_avg"]),
                                    f"${row['_avg']:,.0f}",
                                )
                                for row in df_breakdown.dropna(subset=["_avg"]).to_dict("records")
                            ]
                        )

    with ownership_tab:
        if ownership_tab.open:
            theme.section(
                "10",
                "Cost of keeping it",
                "A modelled four-year horizon unless you change the assumptions.",
            )
            if not has_price_basis:
                st.info(
                    "Ownership costs are not modelled without a local asking price for "
                    f"the {selected_make} {selected_model}.",
                    icon=":material/calculate:",
                )
            else:
                calc_price = baseline_price

                with st.container(border=True):
                    st.markdown("**Ownership assumptions**")
                    with st.container(horizontal=True):
                        years_owned = st.slider(
                            "Ownership horizon (years)", 1, 10, value=4
                        )
                        annual_km = st.select_slider(
                            "Annual driving (km)",
                            options=[10000, 15000, 20000, 25000],
                            value=15000,
                        )
                        default_age = 5
                        if selected_year is not None:
                            default_age = max(
                                0, min(30, datetime.now().year - selected_year)
                            )
                        vehicle_age = st.number_input(
                            "Current vehicle age (years)",
                            min_value=0,
                            max_value=30,
                            value=default_age,
                        )

                tco_kwargs = {}
                energy_kwh = specs.get("fuel_efficiency_kwh_per_100km")
                litres = specs.get("fuel_efficiency_l_per_100km")
                if energy_kwh:
                    tco_kwargs["energy_kwh_per_100km"] = energy_kwh
                elif litres:
                    tco_kwargs["fuel_efficiency"] = litres

                tco_data = calculate_tco(
                    calc_price,
                    years_owned=years_owned,
                    annual_km=annual_km,
                    vehicle_age=vehicle_age,
                    **tco_kwargs,
                )

                breakdown = tco_data["breakdown"]
                combined_insurance_rego = (
                    breakdown["Insurance"] + breakdown["Rego & CTP"]
                )

                with st.container(horizontal=True):
                    st.metric(
                        "Total cost of ownership",
                        tco_data["total_cost_of_ownership"],
                        format="$%,.0f",
                        delta_description=f"over {years_owned} years",
                        border=True,
                    )
                    st.metric(
                        "Energy"
                        if tco_kwargs.get("energy_kwh_per_100km")
                        else "Fuel",
                        breakdown["Fuel"],
                        format="$%,.0f",
                        border=True,
                    )
                    st.metric(
                        "Insurance and rego",
                        combined_insurance_rego,
                        format="$%,.0f",
                        border=True,
                    )
                    st.metric(
                        "Depreciation",
                        tco_data["total_depreciation"],
                        format="$%,.0f",
                        border=True,
                    )

                if tco_kwargs.get("energy_kwh_per_100km"):
                    fuel_note = (
                        f"rated {tco_kwargs['energy_kwh_per_100km']} kWh/100km at "
                        f"${NATIONAL_ELECTRICITY_AUD_PER_KWH:.2f}/kWh"
                    )
                elif tco_kwargs.get("fuel_efficiency"):
                    fuel_note = f"rated {tco_kwargs['fuel_efficiency']} L/100km"
                else:
                    fuel_note = "a default 9.5 L/100km"
                st.caption(
                    f":material/local_gas_station: Baseline purchase price "
                    f"${calc_price:,.0f}, fuel modelled at {fuel_note}."
                )

                cost_col, schedule_col = st.columns([1, 1])

                with cost_col:
                    with st.container(border=True, height="stretch"):
                        st.markdown("**Cost composition**")
                        theme.rank_bars(
                            [
                                ("Depreciation", tco_data["total_depreciation"], f"${tco_data['total_depreciation']:,.0f}"),
                                ("Fuel", breakdown["Fuel"], f"${breakdown['Fuel']:,.0f}"),
                                (
                                    "Insurance and rego",
                                    combined_insurance_rego,
                                    f"${combined_insurance_rego:,.0f}",
                                ),
                                (
                                    "Maintenance",
                                    breakdown["Maintenance"],
                                    f"${breakdown['Maintenance']:,.0f}",
                                ),
                            ]
                        )

                with schedule_col:
                    with st.container(border=True, height="stretch"):
                        st.markdown("**Residual value by year**")
                        schedule_df = pd.DataFrame(tco_data["depreciation_schedule"])
                        st.line_chart(
                            schedule_df, x="year", y="residual_value", height=280
                        )

                with st.expander(
                    "Year-by-year depreciation", icon=":material/table_chart:"
                ):
                    display_schedule = schedule_df.rename(
                        columns={
                            "year": "Year",
                            "vehicle_age": "Vehicle age",
                            "depreciation_rate": "Rate",
                            "depreciation_amount": "Depreciation",
                            "residual_value": "Residual value",
                        }
                    )
                    st.dataframe(
                        display_schedule,
                        width="stretch",
                        hide_index=True,
                        column_config={
                            "Rate": st.column_config.NumberColumn(format="%.1f%%"),
                            "Depreciation": st.column_config.NumberColumn(
                                format="$%,.0f"
                            ),
                            "Residual value": st.column_config.ProgressColumn(
                                format="$%,.0f",
                                min_value=0,
                                max_value=float(calc_price),
                            ),
                        },
                    )



def run_guide() -> None:
    import how_it_works
    theme.inject()
    how_it_works.render()


page = st.navigation(
    [
        st.Page(run_garage, title="The garage", icon=":material/directions_car:", default=True),
        st.Page(run_guide, title="How it works", icon=":material/menu_book:"),
    ],
    position="top",
)
page.run()
