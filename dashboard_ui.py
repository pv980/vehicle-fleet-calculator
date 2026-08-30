"""
Gran Turismo styled specification dashboard.

The layout mirrors a racing game's car detail screen: a dark hero plate with
the manufacturer emblem and model name, a column of large monospaced readouts,
and horizontal gauges that place the car on an absolute scale.

Gauge scales are fixed rather than relative to the current selection, so the
same car always fills the same amount of bar and two cars can be compared
across separate page views. Every readout is tagged with the source it came
from; a metric with no data is drawn as an empty track rather than a guess.
"""

from __future__ import annotations

import html
from dataclasses import dataclass
from typing import Callable

import pandas as pd
import streamlit as st

from spec_resolver import SOURCE_MARKET, SOURCE_SPEC, SpecSheet

CATEGORY_ICONS: dict[str, str] = {
    "Economy": "savings",
    "Sedan": "directions_car",
    "SUV": "airport_shuttle",
    "Pickup": "local_shipping",
    "Sports": "sports_score",
    "Luxury": "diamond",
    "Luxury SUV": "landscape",
    "Premium": "star",
    "Electric": "bolt",
    "Other": "directions_car",
}

FUEL_TYPE_ICONS: dict[str, str] = {
    "Petrol": "local_gas_station",
    "Diesel": "oil_barrel",
    "Electric": "bolt",
    "Hybrid": "battery_charging_full",
    "LPG": "propane_tank",
}

SOURCE_LABELS = {
    SOURCE_SPEC: "Published figures for a representative variant of this model",
    SOURCE_MARKET: "Median across classified listings for this model",
}


@dataclass(frozen=True)
class Gauge:
    """One horizontal bar: a field, the scale it sits on, and its accent."""

    label: str
    field: str
    unit: str
    low: float
    high: float
    accent: str
    invert: bool = False
    transform: Callable[[float], float] | None = None
    precision: int = 0

    def reading(self, sheet: SpecSheet) -> tuple[float | None, float]:
        """Returns the display value and how full the bar should be (0-1)."""
        raw = sheet.get(self.field)
        if raw is None:
            return None, 0.0

        value = self.transform(raw) if self.transform else float(raw)
        span = self.high - self.low
        fraction = (value - self.low) / span if span else 0.0
        fraction = min(max(fraction, 0.0), 1.0)
        return value, (1.0 - fraction) if self.invert else fraction


# Scales are chosen to cover the Australian market: a hot hatch sits low on the
# power bar, a V8 ute near the top, and almost nothing clips either end.
PERFORMANCE_GAUGES = (
    Gauge("Power", "power_kw", "kW", 0, 400, "#FF7A29"),
    Gauge("Torque", "torque_nm", "Nm", 0, 700, "#FBBF24"),
    Gauge("Power to weight", "power_to_weight", "kW/t", 0, 220, "#FB7185"),
    Gauge("0-100 km/h", "acceleration_0_100_kmh", "s", 3, 15, "#A78BFA",
          invert=True, precision=1),
    Gauge("Top speed", "top_speed_kmh", "km/h", 120, 320, "#F472B6"),
)

EFFICIENCY_GAUGES = (
    Gauge("Fuel economy", "fuel_efficiency_l_per_100km", "L/100km", 3, 16,
          "#34D399", invert=True, precision=1),
    Gauge("Displacement", "engine_displacement_cc", "L", 0, 5.0, "#22D3EE",
          transform=lambda cc: cc / 1000, precision=1),
    Gauge("Kerb weight", "curb_weight_kg", "kg", 900, 2600, "#4F8CFF", invert=True),
)

EV_ENERGY_GAUGE = Gauge(
    "Energy use",
    "fuel_efficiency_kwh_per_100km",
    "kWh/100km",
    10,
    28,
    "#34D399",
    invert=True,
    precision=1,
)


def _efficiency_gauges(sheet: SpecSheet) -> tuple[Gauge, ...]:
    if sheet.get("fuel_efficiency_kwh_per_100km") and not sheet.get(
        "fuel_efficiency_l_per_100km"
    ):
        return (EV_ENERGY_GAUGE,) + EFFICIENCY_GAUGES[1:]
    return EFFICIENCY_GAUGES


# The hero plate stays dark in both themes: a racing-game car card reads as a
# lit instrument panel, which a pale background loses entirely.
PLATE_COLOURS = {
    "from": "#151D2B",
    "to": "#090D14",
    "border": "#28323F",
    "text": "#F4F7FB",
    "muted": "#93A1B5",
}


def _palette() -> dict[str, str]:
    """Colours for the gauge clusters, matched to the active Streamlit theme."""
    if st.context.theme.type == "light":
        return {
            "border": "#DAE2EC",
            "text": "#0F172A",
            "muted": "#5A6779",
            "track": "#DFE6EF",
        }
    return {
        "border": "#232C3C",
        "text": "#F2F5FA",
        "muted": "#8D9AAF",
        "track": "#1E2634",
    }


def _inject_style() -> None:
    """
    Writes the dashboard stylesheet.

    Called on every run: Streamlit rebuilds the page from scratch each time, so
    a once-per-session guard would leave later runs unstyled.
    """
    colours = _palette()
    st.html(
        f"""
        <style>
        .gt {{
            --gt-text: {colours['text']};
            --gt-muted: {colours['muted']};
            --gt-border: {colours['border']};
            --gt-track: {colours['track']};
            font-feature-settings: "tnum" 1;
        }}
        .gt-plate {{
            display: flex;
            gap: 1.5rem;
            align-items: center;
            justify-content: space-between;
            padding: 1.35rem 1.6rem;
            border: 1px solid {PLATE_COLOURS['border']};
            border-radius: 14px;
            background:
                radial-gradient(120% 140% at 88% 12%, rgba(79, 140, 255, .16) 0%, transparent 55%),
                linear-gradient(135deg, {PLATE_COLOURS['from']} 0%, {PLATE_COLOURS['to']} 100%);
            color: {PLATE_COLOURS['text']};
            overflow: hidden;
        }}
        .gt-identity {{ display: flex; flex-direction: column; gap: .35rem; min-width: 0; }}
        .gt-make {{
            display: flex; align-items: center; gap: .6rem;
            font-size: .78rem; font-weight: 600;
            letter-spacing: .22em; text-transform: uppercase;
            color: {PLATE_COLOURS['muted']};
        }}
        /* Emblems are often dark artwork on transparency, so they sit on a
           light chip rather than directly on the plate. */
        .gt-emblem {{
            display: inline-flex; align-items: center; justify-content: center;
            height: 34px; width: 34px; border-radius: 8px;
            background: rgba(255, 255, 255, .92);
            flex: 0 0 auto;
        }}
        .gt-emblem img {{ max-height: 24px; max-width: 26px; width: auto; }}
        .gt-model {{
            font-size: 2.1rem; font-weight: 700; line-height: 1.1;
            letter-spacing: -.02em;
        }}
        .gt-tags {{ display: flex; flex-wrap: wrap; gap: .4rem; margin-top: .3rem; }}
        .gt-tag {{
            font-size: .72rem; font-weight: 500; letter-spacing: .04em;
            text-transform: uppercase;
            padding: .2rem .55rem; border-radius: 999px;
            border: 1px solid {PLATE_COLOURS['border']};
            color: {PLATE_COLOURS['muted']};
        }}
        .gt-headline {{ display: flex; align-items: center; gap: 1.75rem; }}
        .gt-figure {{ text-align: right; white-space: nowrap; }}
        .gt-figure-value {{
            font-family: 'JetBrains Mono', ui-monospace, monospace;
            font-size: 2.4rem; font-weight: 600; line-height: 1;
            letter-spacing: -.03em;
        }}
        .gt-figure-unit {{
            font-size: .95rem; font-weight: 500;
            color: {PLATE_COLOURS['muted']}; margin-left: .2rem;
        }}
        .gt-figure-label {{
            font-size: .7rem; letter-spacing: .16em; text-transform: uppercase;
            color: {PLATE_COLOURS['muted']}; margin-top: .3rem;
        }}
        .gt-photo {{
            height: 108px; width: 190px;
            object-fit: cover; border-radius: 10px;
            border: 1px solid {PLATE_COLOURS['border']};
            box-shadow: 0 10px 20px rgba(0, 0, 0, .35);
        }}
        .gt-photo-missing {{
            height: 108px; width: 190px;
            border-radius: 10px;
            border: 1px dashed {PLATE_COLOURS['border']};
            background: rgba(0, 0, 0, .25);
            color: {PLATE_COLOURS['muted']};
            display: flex; align-items: center; justify-content: center;
            text-align: center;
            font-size: .72rem; font-weight: 500; letter-spacing: .04em;
            text-transform: uppercase;
            padding: .6rem;
            line-height: 1.35;
        }}
        .gt-gauges {{ display: flex; flex-direction: column; gap: .85rem; }}
        .gt-gauge-head {{
            display: flex; justify-content: space-between; align-items: baseline;
            margin-bottom: .3rem;
        }}
        .gt-gauge-label {{
            font-size: .78rem; font-weight: 500; letter-spacing: .06em;
            text-transform: uppercase; color: var(--gt-muted);
        }}
        .gt-gauge-value {{
            font-family: 'JetBrains Mono', ui-monospace, monospace;
            font-size: 1rem; font-weight: 600; color: var(--gt-text);
        }}
        .gt-gauge-value.is-missing {{ color: var(--gt-muted); font-weight: 400; }}
        .gt-gauge-unit {{ font-size: .78rem; color: var(--gt-muted); margin-left: .15rem; }}
        .gt-track {{
            position: relative; height: 9px; border-radius: 999px;
            background: var(--gt-track); overflow: hidden;
        }}
        .gt-fill {{
            height: 100%; border-radius: 999px;
            background: var(--gt-accent);
            box-shadow: 0 0 10px var(--gt-accent);
        }}
        .gt-scale {{
            display: flex; justify-content: space-between;
            font-size: .66rem; color: var(--gt-muted); margin-top: .22rem;
            font-family: 'JetBrains Mono', ui-monospace, monospace;
        }}
        </style>
        """
    )


def _format_number(value: float, precision: int) -> str:
    return f"{value:,.{precision}f}"


def _headline_figure(sheet: SpecSheet) -> tuple[str, str, str]:
    """
    The large number on the hero plate.

    Power to weight is the single figure that best captures how a car drives,
    so it leads when both inputs are known. Otherwise the plate falls back to
    whatever the market data does know.
    """
    power_to_weight = sheet.power_to_weight
    if power_to_weight:
        return f"{power_to_weight:.0f}", "kW/t", "Power to weight"

    if sheet.get("power_kw"):
        return f"{sheet.get('power_kw')}", "kW", "Power"

    displacement = sheet.get("engine_displacement_cc")
    if displacement:
        cylinders = sheet.get("cylinders")
        label = f"{cylinders} cylinder" if cylinders else "Displacement"
        return f"{displacement / 1000:.1f}", "L", label

    economy = sheet.get("fuel_efficiency_l_per_100km")
    if economy:
        return f"{economy:.1f}", "L/100km", "Fuel economy"

    return "—", "", "No figures on file"


def _render_hero(sheet: SpecSheet, image_url: str | None, emblem_url: str | None) -> None:
    """The dark plate: emblem, model name, defining tags and headline figure."""
    value, unit, label = _headline_figure(sheet)

    tags = [
        sheet.year_range,
        sheet.get("body_type") or sheet.get("category"),
        sheet.get("drivetrain"),
        sheet.get("fuel_type"),
        sheet.get("transmission"),
    ]
    tag_html = "".join(
        f'<span class="gt-tag">{html.escape(str(tag))}</span>' for tag in tags if tag
    )

    emblem_html = (
        f'<span class="gt-emblem"><img src="{html.escape(emblem_url)}" alt=""></span>'
        if emblem_url
        else ""
    )
    photo_html = (
        f'<img class="gt-photo" src="{html.escape(image_url)}" alt="">'
        if image_url
        else '<div class="gt-photo-missing">No verified photo<br>for this model</div>'
    )

    st.html(
        f"""
        <div class="gt">
          <div class="gt-plate">
            <div class="gt-identity">
              <div class="gt-make">{emblem_html}{html.escape(sheet.make)}</div>
              <div class="gt-model">{html.escape(sheet.model)}</div>
              <div class="gt-tags">{tag_html}</div>
            </div>
            <div class="gt-headline">
              <div class="gt-figure">
                <div class="gt-figure-value">{value}<span class="gt-figure-unit">{unit}</span></div>
                <div class="gt-figure-label">{html.escape(label)}</div>
              </div>
              {photo_html}
            </div>
          </div>
        </div>
        """
    )


def _render_gauges(sheet: SpecSheet, gauges: tuple[Gauge, ...]) -> None:
    """Draws a cluster of bars, including empty tracks for unknown figures."""
    rows: list[str] = []

    for gauge in gauges:
        value, fraction = gauge.reading(sheet)

        if value is None:
            reading = '<span class="gt-gauge-value is-missing">no data</span>'
        else:
            reading = (
                f'<span class="gt-gauge-value">{_format_number(value, gauge.precision)}'
                f'<span class="gt-gauge-unit">{html.escape(gauge.unit)}</span></span>'
            )

        low = _format_number(gauge.low, gauge.precision)
        high = _format_number(gauge.high, gauge.precision)
        direction = " (lower is better)" if gauge.invert else ""

        rows.append(
            f"""
            <div class="gt-gauge" style="--gt-accent: {gauge.accent};">
              <div class="gt-gauge-head">
                <span class="gt-gauge-label">{html.escape(gauge.label)}</span>
                {reading}
              </div>
              <div class="gt-track">
                <div class="gt-fill" style="width: {fraction * 100:.1f}%;"></div>
              </div>
              <div class="gt-scale"><span>{low}</span><span>{high}{html.escape(direction)}</span></div>
            </div>
            """
        )

    st.html(f'<div class="gt"><div class="gt-gauges">{"".join(rows)}</div></div>')


def _render_readout(sheet: SpecSheet) -> None:
    """Engine, drivetrain and body figures as native metrics."""
    displacement = sheet.get("engine_displacement_cc")

    with st.container(horizontal=True):
        if displacement:
            st.metric("Displacement", f"{displacement / 1000:.1f} L", border=True)
        if sheet.get("cylinders"):
            st.metric("Cylinders", sheet.get("cylinders"), border=True)
        if sheet.get("transmission"):
            st.metric("Transmission", sheet.get("transmission"), border=True)
        if sheet.get("drivetrain"):
            st.metric("Drivetrain", sheet.get("drivetrain"), border=True)
        if sheet.get("fuel_type"):
            st.metric("Fuel", sheet.get("fuel_type"), border=True)

    dimensions = [
        ("length_mm", "Length"),
        ("width_mm", "Width"),
        ("height_mm", "Height"),
        ("wheelbase_mm", "Wheelbase"),
    ]
    has_dimensions = any(sheet.get(key) for key, _ in dimensions)

    if has_dimensions or sheet.get("seating") or sheet.get("doors"):
        with st.container(horizontal=True):
            for key, label in dimensions:
                if sheet.get(key):
                    st.metric(label, f"{sheet.get(key) / 1000:.2f} m", border=True)
            if sheet.get("seating"):
                st.metric("Seats", sheet.get("seating"), border=True)
            if sheet.get("doors"):
                st.metric("Doors", sheet.get("doors"), border=True)
            if sheet.get("fuel_tank_l"):
                st.metric("Fuel tank", f"{sheet.get('fuel_tank_l')} L", border=True)
            if sheet.get("battery_capacity_kwh"):
                st.metric(
                    "Battery", f"{sheet.get('battery_capacity_kwh')} kWh", border=True
                )


def _render_market_position(sheet: SpecSheet) -> None:
    """Where the model sits on price, straight from the classified listings."""
    median = sheet.get("price_median")
    if not median:
        return

    low, high = sheet.get("price_low"), sheet.get("price_high")
    count = sheet.get("listing_count") or 0

    with st.container(border=True):
        st.markdown("**:material/sell: Asking prices in the dataset**")
        with st.container(horizontal=True):
            if low:
                st.metric("Lower decile", low, format="$%,.0f", border=True)
            st.metric("Median", median, format="$%,.0f", border=True)
            if high:
                st.metric("Upper decile", high, format="$%,.0f", border=True)
            st.metric(
                "Sample size",
                count,
                delta_description="listings",
                border=True,
            )


def _render_provenance(sheet: SpecSheet) -> None:
    """Says plainly where the numbers came from."""
    used = sheet.sources_used
    with st.expander("Where these figures come from", icon=":material/info:"):
        for source in (SOURCE_SPEC, SOURCE_MARKET):
            if source in used:
                st.caption(f":material/check_small: {SOURCE_LABELS[source]}")

        if SOURCE_SPEC not in used:
            st.caption(
                "Power, torque, kerb weight and acceleration are only held for a "
                "shortlist of models, so those gauges are empty for this vehicle. "
                "Nothing is estimated to fill them."
            )
        st.caption(
            "Market figures are the median across listings for this model, which "
            "spans several generations and trim levels."
        )


def render_hero(
    sheet: SpecSheet,
    image_url: str | None = None,
    emblem_url: str | None = None,
) -> None:
    """Draws the hero plate that identifies the selected vehicle."""
    _inject_style()
    _render_hero(sheet, image_url, emblem_url)


def render_spec_panels(sheet: SpecSheet) -> None:
    """Draws the gauge clusters and supporting figures."""
    if sheet.is_empty:
        st.caption(
            f":material/info: No specification data on file for the {sheet.make} "
            f"{sheet.model}."
        )
        return

    _inject_style()

    category = sheet.get("category")
    fuel = sheet.get("fuel_type")
    if category or fuel:
        with st.container(horizontal=True, vertical_alignment="center"):
            if category:
                st.badge(
                    category,
                    icon=f":material/{CATEGORY_ICONS.get(category, 'directions_car')}:",
                )
            if fuel:
                st.badge(
                    fuel,
                    icon=f":material/{FUEL_TYPE_ICONS.get(fuel, 'local_gas_station')}:",
                    color="gray",
                )
            if sheet.year_range:
                st.caption(f"Listings from {sheet.year_range}")

    performance, efficiency = st.columns(2)
    with performance:
        with st.container(border=True, height="stretch"):
            st.markdown("**:material/speed: Performance**")
            _render_gauges(sheet, PERFORMANCE_GAUGES)
    with efficiency:
        with st.container(border=True, height="stretch"):
            st.markdown("**:material/eco: Efficiency and mass**")
            _render_gauges(sheet, _efficiency_gauges(sheet))

    _render_readout(sheet)
    _render_market_position(sheet)
    _render_provenance(sheet)


def render_vehicle_description(text: str) -> None:
    """Encyclopedic + spec description shown under the hero plate."""
    if not text:
        return
    with st.container(border=True):
        st.markdown("**:material/menu_book: Description**")
        st.write(text)


def _evidence_text(snippet) -> str:
    return snippet.text if hasattr(snippet, "text") else str(snippet)


def _render_evidence_snippet(snippet) -> None:
    """Quote plus matched phrase and a clickable source when a URL exists."""
    text = html.escape(_evidence_text(snippet))
    matched = html.escape(getattr(snippet, "matched", "") or "")
    source = html.escape(getattr(snippet, "source", "") or "Source")
    url = getattr(snippet, "url", "") or ""
    match_bit = (
        f'<span style="opacity:0.75">Matched “{matched}”</span> · '
        if matched
        else ""
    )
    if url:
        link = (
            f'<a href="{html.escape(url)}" target="_blank" rel="noopener noreferrer">'
            f"{source}</a>"
        )
    else:
        link = source
    st.markdown(
        f'<blockquote style="margin:0.4rem 0 0.15rem;padding-left:0.75rem;'
        f'border-left:3px solid rgba(255,255,255,0.25)">{text}</blockquote>'
        f'<div style="font-size:0.85rem;opacity:0.9;margin-bottom:0.65rem">'
        f"{match_bit}{link}</div>",
        unsafe_allow_html=True,
    )


def _render_safety_records(intel) -> None:
    """Recalls, complaint volume and crash stars from the NHTSA register."""
    recalls = getattr(intel, "recalls", None) or []
    complaints = getattr(intel, "complaint_count", 0) or 0
    safety = getattr(intel, "safety", None)
    years = getattr(intel, "years_checked", ()) or ()
    market = getattr(intel, "us_market", None)
    unavailable = market is not None and not getattr(market, "available", True)

    if not recalls and not complaints and safety is None and not unavailable:
        return

    span = ""
    if years:
        span = str(years[0]) if len(years) == 1 else f"{years[0]}–{years[-1]}"

    with st.container(border=True):
        st.markdown("### :material/gpp_maybe: Safety register")

        if unavailable:
            # An Australian-only nameplate has no US record. Saying why is more
            # useful than an empty panel, and stops the reader assuming the car
            # has a clean history.
            st.info(
                f"No US safety records apply to this vehicle — {market.note}. "
                "Recalls and complaints below, if any, come from review pages "
                "instead. Check the manufacturer or recalls.gov.au for "
                "Australian recall notices.",
                icon=":material/info:",
            )
            return

        alias_note = ""
        if getattr(market, "aliased", False):
            alias_note = (
                f" Queried as the **{market.name}**, because {market.note}."
            )

        st.caption(
            "Published by the US National Highway Traffic Safety Administration"
            + (f" for model years {span}." if span else ".")
            + alias_note
            + " Platform faults are usually shared with the Australian version of "
            "the same generation, but a US campaign is not proof of an "
            "Australian recall — check with the manufacturer before relying on it."
        )

        with st.container(horizontal=True):
            st.metric(
                "Recall campaigns",
                len(recalls),
                delta_description="official campaigns",
                border=True,
            )
            st.metric(
                "Owner complaints",
                complaints,
                delta_description="reports sampled",
                border=True,
            )
            st.metric(
                "Crash rating",
                None if safety is None else f"{safety.overall}★",
                delta_description=(
                    safety.description if safety is not None else "not crash tested"
                ),
                border=True,
            )

        if safety is not None:
            st.caption(
                f"Frontal {safety.frontal or '—'}★ · Side {safety.side or '—'}★ · "
                f"Rollover {safety.rollover or '—'}★"
            )

        if recalls:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Campaign": recall.campaign,
                            "Year": recall.year,
                            "Component": recall.component.title(),
                            "Reported": recall.reported,
                            "Remedy": recall.remedy or "See campaign notice",
                            "Reference": recall.url,
                        }
                        for recall in recalls
                    ]
                ),
                width="stretch",
                hide_index=True,
                column_config={
                    "Reference": st.column_config.LinkColumn("Reference"),
                    "Remedy": st.column_config.TextColumn(width="medium"),
                    "Year": st.column_config.NumberColumn(format="%d", width="small"),
                },
            )


def _render_frequent_issues(intel) -> None:
    issues = getattr(intel, "issues", None) or []
    with st.container(border=True):
        st.markdown("### :material/report: Frequent issues")
        st.caption(
            "Counts combine recall campaigns and owner complaints filed with the "
            "US NHTSA, which classifies every record by component, with fault "
            "mentions found in review pages. Every quote links to its source."
        )
        if not issues:
            st.caption(
                "No recall campaigns, complaints or fault mentions were found for "
                "this vehicle. Unavailable sources are listed below rather than "
                "guessed."
            )
            return

        chart_col, cards_col = st.columns([1.1, 1])
        with chart_col:
            chart_df = pd.DataFrame(
                {
                    "Issue": [item.name for item in issues],
                    "Mentions": [item.mentions for item in issues],
                }
            )
            st.bar_chart(
                chart_df, x="Issue", y="Mentions", color="Issue", height=320
            )

        with cards_col:
            for item in issues[:4]:
                with st.container(border=True):
                    st.markdown(f"**{item.name}**")
                    st.caption(
                        f"{item.severity} · {item.mentions} record"
                        f"{'s' if item.mentions != 1 else ''}"
                        + (f" · {item.source_note}" if item.source_note else "")
                    )
                    if item.photo_url:
                        try:
                            st.image(item.photo_url, width="stretch")
                        except Exception:
                            st.caption("Issue photo unavailable.")
                    if item.evidence:
                        _render_evidence_snippet(item.evidence[0])

        max_mentions = max(item.mentions for item in issues)
        table = pd.DataFrame(
            [
                {
                    "Issue": item.name,
                    "Mentions": item.mentions,
                    "How often": item.severity,
                    "Register": item.source_note or "Review pages",
                    "Photo": item.photo_url or "",
                    "Evidence": _evidence_text(item.evidence[0]) if item.evidence else "",
                    "Source": (
                        item.evidence[0].source if item.evidence else ""
                    ),
                    "Reference": (
                        item.evidence[0].url if item.evidence else ""
                    ),
                }
                for item in issues
            ]
        )
        st.dataframe(
            table,
            width="stretch",
            hide_index=True,
            column_config={
                "Mentions": st.column_config.ProgressColumn(
                    format="%d",
                    min_value=0,
                    max_value=int(max_mentions),
                ),
                "Photo": st.column_config.ImageColumn("Issue photo"),
                "Evidence": st.column_config.TextColumn(width="large"),
                "Reference": st.column_config.LinkColumn("Reference"),
            },
        )


def _render_photo_gallery(intel) -> None:
    photos = getattr(intel, "photos", None) or []
    with st.container(border=True):
        st.markdown("### :material/photo_library: Photos from review sources")
        if not photos:
            st.caption(
                "No verified photos were attached to the pages that named this "
                "model. Generic stock images are not substituted."
            )
            return

        columns = st.columns(min(3, len(photos)))
        for index, photo in enumerate(photos[:9]):
            with columns[index % len(columns)]:
                caption = photo.caption
                if photo.issue:
                    caption = f"{photo.issue}: {caption}"
                try:
                    st.image(photo.url, caption=f"{caption} ({photo.source})")
                except Exception:
                    st.caption(f"Could not load image from {photo.source}.")


def render_intel_panel(intel) -> None:
    """Frequent issues, photos, aspect ratings and source coverage."""
    report = intel.sentiment
    overall = report.overall

    total_aspects = len(report.aspects)
    scored_aspects = getattr(report, "aspects_scored", 0)
    coverage = getattr(report, "aspect_coverage", 0.0)

    st.markdown("### :material/reviews: Owner sentiment")
    with st.container(horizontal=True):
        st.metric(
            "Overall rating",
            None if overall.score is None else overall.score,
            delta=overall.label if overall.score is not None else "Not enough evidence",
            delta_color="off",
            border=True,
            format="%.1f",
            help="Weighted blend of reliability (34%), serviceability (24%), "
            "performance (24%) and general owner valence (18%), using only the "
            "aspects that found enough evidence. Neutral sits at 5.5 / 10.",
        )
        st.metric(
            "Documents scored",
            report.n_documents,
            delta_description=f"{report.n_scored} of {report.n_sentences} sentences",
            border=True,
        )
        st.metric(
            "Confidence",
            None if overall.score is None else round(overall.confidence * 100),
            delta_description=f"{scored_aspects} of {total_aspects} aspects scored",
            border=True,
            help="Mean confidence of the aspects that scored, scaled by how much "
            "of the aspect weighting they cover. A rating built from one aspect "
            "cannot reach full confidence.",
        )
        st.metric(
            "Issue categories",
            len(getattr(intel, "issues", None) or []),
            delta_description="fault themes found",
            border=True,
        )

    if overall.score is not None and coverage < 1.0:
        missing = [
            label
            for key, label in (
                ("reliability", "long-term reliability"),
                ("serviceability", "serviceability"),
                ("performance", "performance"),
                ("overall", "general owner valence"),
            )
            if report.aspects[key].score is None
        ]
        st.caption(
            f":material/info: This rating covers {coverage:.0%} of the aspect "
            f"weighting. No scoreable evidence was found for {', '.join(missing)}, "
            "so the figure reflects the remaining aspects only."
        )

    # "General owner valence" is the aspect; "Overall rating" above is the
    # composite of all four. Naming both "Owner sentiment" made the panel look
    # self-contradictory when the aspect had no evidence but the blend scored.
    aspect_meta = (
        ("reliability", "Long-term reliability", "verified"),
        ("serviceability", "Serviceability", "build"),
        ("performance", "Performance", "speed"),
        ("overall", "General owner valence", "thumbs_up"),
    )

    # Why an aspect did not score, in the reader's terms. "Insufficient
    # evidence" alone read like a broken panel; most of the time the pages
    # were read fine and simply never discussed that subject.
    reasons = {
        "reliability": "None of the pages read discussed long-term reliability. "
        "Launch reviews rarely do.",
        "serviceability": "None of the pages read discussed servicing or "
        "running costs.",
        "performance": "Not enough comment on how it drives.",
        "overall": "No clear recommendation either way.",
    }

    cols = st.columns(4)
    for column, (key, label, icon) in zip(cols, aspect_meta):
        aspect = report.aspects[key]
        with column, st.container(border=True, height="stretch"):
            st.markdown(f"**:material/{icon}: {label}**")
            if aspect.score is None:
                if aspect.hits:
                    st.caption(
                        f"Only {aspect.hits} mention"
                        f"{'s' if aspect.hits != 1 else ''} found — too few to "
                        "score honestly."
                    )
                else:
                    st.caption(reasons.get(key, "Insufficient evidence"))
                st.progress(0, text="no score")
            else:
                st.metric("Score", aspect.score, delta=aspect.label)
                st.progress(
                    min(max(aspect.score / 10, 0.0), 1.0),
                    text=f"{aspect.score:.1f} / 10",
                )
            st.caption(
                f"{aspect.hits} lexicon hits · confidence {aspect.confidence:.0%}"
            )

    chart_rows = [
        {"Aspect": label, "Rating": report.aspects[key].score}
        for key, label, _ in aspect_meta
        if report.aspects[key].score is not None
    ]
    if chart_rows:
        st.bar_chart(
            pd.DataFrame(chart_rows),
            x="Aspect",
            y="Rating",
            color="Aspect",
            height=260,
        )

    # Issues and photos come next so they are above the fold on this tab.
    _render_safety_records(intel)
    _render_frequent_issues(intel)
    _render_photo_gallery(intel)

    st.markdown("**Evidence with verified references**")
    st.caption(
        "Each quote is taken from a scored review page or owner thread. "
        "Wikipedia is used for the description only and does not contribute "
        "aspect scores or evidence sentences."
    )
    for key, label, _ in aspect_meta:
        aspect = report.aspects[key]
        with st.expander(label, icon=":material/format_quote:"):
            if aspect.evidence_positive:
                st.caption("Supportive")
                for snippet in aspect.evidence_positive:
                    _render_evidence_snippet(snippet)
            if aspect.evidence_negative:
                st.caption("Critical")
                for snippet in aspect.evidence_negative:
                    _render_evidence_snippet(snippet)
            if not aspect.evidence_positive and not aspect.evidence_negative:
                st.caption("No aspect-tagged review sentences in the collected corpus.")

    st.markdown("**Sources checked**")
    source_rows = [
        {
            "Source": hit.name,
            "Status": "Used" if hit.ok else "Unavailable",
            "Detail": hit.note,
            "URL": hit.url,
        }
        for hit in intel.sources
    ]
    st.dataframe(
        pd.DataFrame(source_rows),
        width="stretch",
        hide_index=True,
        column_config={
            "URL": st.column_config.LinkColumn("URL"),
            "Status": st.column_config.TextColumn(width="small"),
        },
    )

    with st.expander("How the scores are computed", icon=":material/science:"):
        st.caption(
            "Only evaluative review sentences are scored. Encyclopedic facts "
            "(chassis codes, generation histories) are rejected. Weak single-word "
            "hits also need an opinion marker (owners, feels, recommend, …). "
            "Negation in a three-token window flips polarity; intensifiers and "
            "diminishers scale it; the clause after but/however is weighted up. "
            "Net polarity is squashed with tanh onto a 1–10 scale centred at 5.5. "
            "An aspect needs at least three hits and enough polarity mass or it "
            "stays unscored. Every evidence quote keeps its source name and URL."
        )
