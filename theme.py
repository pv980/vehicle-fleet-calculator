"""
The visual system: one stylesheet and the layout pieces built on it.

Kept in a single module so spacing, type scale and colour are decided once
rather than being re-invented per section. The palette itself lives in
.streamlit/config.toml; this file reads those values back through CSS
variables so light and dark modes stay in step automatically.

Design intent — an editorial, unhurried page rather than a control panel.
Vehicle photography and brand emblems supply the colour, so the surfaces are
neutral: hairline borders instead of heavy cards, a serif display face for
titles, generous vertical rhythm, and numerals in a monospaced face so figures
line up in columns. Nothing animates except on hover.
"""

from __future__ import annotations

import html

import streamlit as st

# Loaded once per run. Any additional families cost a round trip before first
# paint, so the display face is the only addition to the configured Inter.
FONT_IMPORT = (
    "https://fonts.googleapis.com/css2?"
    "family=Fraunces:opsz,wght@9..144,400;9..144,500;9..144,600&display=swap"
)

DISPLAY_STACK = "'Fraunces', 'Iowan Old Style', Georgia, serif"
MONO_STACK = "'JetBrains Mono', ui-monospace, SFMono-Regular, monospace"


def inject() -> None:
    """
    Writes the stylesheet. Safe to call on every run.

    Streamlit rebuilds the DOM on each rerun, so a once-per-session guard
    would leave later runs unstyled.
    """
    st.html(
        f"""
        <style>
        @import url('{FONT_IMPORT}');

        :root {{
            --lux-display: {DISPLAY_STACK};
            --lux-mono: {MONO_STACK};
            --lux-gold: var(--primary-color, #C6A15B);
            --lux-rule: color-mix(in srgb, var(--text-color) 12%, transparent);
            --lux-veil: color-mix(in srgb, var(--text-color) 4%, transparent);
            --lux-muted: color-mix(in srgb, var(--text-color) 58%, transparent);
            --lux-faint: color-mix(in srgb, var(--text-color) 40%, transparent);
        }}

        /* ---------- page shell ---------- */

        /* A narrower measure than Streamlit's default. Long metric rows are
           readable across a wide screen; paragraphs of review prose are not. */
        .block-container {{
            max-width: 1240px;
            padding-top: 2.4rem;
            padding-bottom: 5rem;
        }}

        h1, h2, h3 {{ letter-spacing: -.015em; }}

        /* ---------- eyebrow + section titles ---------- */

        .lux-section {{
            display: flex;
            align-items: baseline;
            gap: .9rem;
            margin: 2.6rem 0 1.1rem;
            padding-bottom: .7rem;
            border-bottom: 1px solid var(--lux-rule);
        }}
        .lux-section-index {{
            font-family: var(--lux-mono);
            font-size: .72rem;
            color: var(--lux-gold);
            letter-spacing: .1em;
            padding-top: .3rem;
        }}
        .lux-section-title {{
            font-family: var(--lux-display);
            font-size: 1.5rem;
            font-weight: 500;
            line-height: 1.15;
            letter-spacing: -.01em;
        }}
        .lux-section-note {{
            margin-left: auto;
            font-size: .82rem;
            color: var(--lux-muted);
            text-align: right;
            max-width: 44ch;
            line-height: 1.45;
        }}

        /* ---------- hero ---------- */

        .lux-hero {{
            position: relative;
            overflow: hidden;
            border-radius: 20px;
            border: 1px solid var(--lux-rule);
            background: #0A0C11;
            color: #F3F4F7;
            min-height: 310px;
            display: flex;
            align-items: flex-end;
        }}
        /* The photograph is a backdrop, not a thumbnail. It is dimmed and
           scrimmed so type stays legible over any image. */
        .lux-hero-art {{
            position: absolute;
            inset: 0;
            background-size: cover;
            background-position: center 42%;
            opacity: .5;
            transform: scale(1.03);
        }}
        .lux-hero-scrim {{
            position: absolute;
            inset: 0;
            background:
                linear-gradient(to top, rgba(6,8,12,.96) 8%, rgba(6,8,12,.62) 46%, rgba(6,8,12,.28) 100%),
                linear-gradient(to right, rgba(6,8,12,.9) 0%, rgba(6,8,12,.15) 62%);
        }}
        .lux-hero-body {{
            position: relative;
            width: 100%;
            display: flex;
            align-items: flex-end;
            justify-content: space-between;
            gap: 2rem;
            padding: 2.1rem 2.2rem 1.9rem;
            flex-wrap: wrap;
        }}
        .lux-hero-left {{ min-width: 0; }}

        .lux-brandline {{
            display: flex;
            align-items: center;
            gap: .7rem;
            margin-bottom: .85rem;
        }}
        .lux-brand-name {{
            font-size: .74rem;
            font-weight: 500;
            letter-spacing: .26em;
            text-transform: uppercase;
            color: rgba(243,244,247,.72);
        }}
        /* Emblems are dark artwork on transparency as often as light, so they
           sit on a near-white chip that works for either. */
        .lux-emblem {{
            display: inline-flex;
            align-items: center;
            justify-content: center;
            height: 52px;
            width: 52px;
            border-radius: 14px;
            background: rgba(255,255,255,.96);
            flex: 0 0 auto;
            box-shadow: 0 2px 14px rgba(0,0,0,.35);
        }}
        .lux-emblem img {{ max-height: 34px; max-width: 38px; width: auto; }}
        /* Shown when no emblem is verified for the make. A deliberate
           typographic mark reads better than a broken image or a wrong logo. */
        .lux-monogram {{
            display: inline-flex;
            align-items: center;
            justify-content: center;
            height: 52px;
            width: 52px;
            border-radius: 14px;
            border: 1px solid rgba(198,161,91,.55);
            background: rgba(198,161,91,.12);
            color: #E4CB94;
            font-family: var(--lux-display);
            font-size: 1rem;
            font-weight: 600;
            letter-spacing: .02em;
            flex: 0 0 auto;
        }}

        .lux-model {{
            font-family: var(--lux-display);
            font-size: clamp(2.3rem, 4.4vw, 3.5rem);
            font-weight: 500;
            line-height: 1.02;
            letter-spacing: -.022em;
            margin: 0;
        }}
        .lux-tags {{
            display: flex;
            flex-wrap: wrap;
            gap: .4rem;
            margin-top: 1.05rem;
        }}
        .lux-tag {{
            font-size: .7rem;
            font-weight: 500;
            letter-spacing: .1em;
            text-transform: uppercase;
            padding: .3rem .7rem;
            border-radius: 999px;
            border: 1px solid rgba(243,244,247,.22);
            color: rgba(243,244,247,.82);
            backdrop-filter: blur(3px);
        }}

        .lux-hero-figure {{ text-align: right; white-space: nowrap; }}
        .lux-figure-value {{
            font-family: var(--lux-mono);
            font-size: 3rem;
            font-weight: 500;
            line-height: 1;
            letter-spacing: -.04em;
        }}
        .lux-figure-unit {{
            font-size: 1rem;
            color: rgba(243,244,247,.62);
            margin-left: .25rem;
        }}
        .lux-figure-label {{
            margin-top: .55rem;
            font-size: .68rem;
            letter-spacing: .2em;
            text-transform: uppercase;
            color: var(--lux-gold);
        }}

        /* ---------- surfaces ---------- */

        /* Bordered containers and metrics become quiet panels: hairline edge,
           no fill, and a gold rule that appears on hover. */
        div[data-testid="stVerticalBlockBorderWrapper"] {{
            border-radius: 16px;
            border-color: var(--lux-rule) !important;
        }}
        div[data-testid="stMetric"] {{
            border-radius: 16px;
            border-color: var(--lux-rule) !important;
            background: var(--lux-veil);
            padding: 1.05rem 1.15rem .95rem;
            position: relative;
            overflow: hidden;
            transition: border-color .18s ease, transform .18s ease;
        }}
        div[data-testid="stMetric"]::before {{
            content: "";
            position: absolute;
            left: 0; top: 0; bottom: 0;
            width: 2px;
            background: var(--lux-gold);
            opacity: 0;
            transition: opacity .18s ease;
        }}
        div[data-testid="stMetric"]:hover {{ transform: translateY(-2px); }}
        div[data-testid="stMetric"]:hover::before {{ opacity: .85; }}
        div[data-testid="stMetricLabel"] p {{
            font-size: .72rem !important;
            font-weight: 500 !important;
            letter-spacing: .13em;
            text-transform: uppercase;
            color: var(--lux-muted) !important;
        }}
        div[data-testid="stMetricValue"] {{
            font-family: var(--lux-mono);
            font-weight: 500;
            letter-spacing: -.03em;
        }}

        /* ---------- tabs ---------- */

        button[data-baseweb="tab"] {{
            font-size: .84rem !important;
            font-weight: 500 !important;
            letter-spacing: .06em;
            text-transform: uppercase;
            padding: .55rem .1rem !important;
        }}
        div[data-baseweb="tab-list"] {{
            gap: 2rem;
            border-bottom: 1px solid var(--lux-rule);
            margin-bottom: 1.4rem;
        }}

        /* ---------- sidebar ---------- */

        section[data-testid="stSidebar"] h3,
        section[data-testid="stSidebar"] h2 {{
            font-family: var(--lux-display);
            font-weight: 500;
            letter-spacing: -.005em;
        }}

        /* ---------- masthead ---------- */

        .lux-masthead {{
            display: flex;
            align-items: baseline;
            justify-content: space-between;
            gap: 1.5rem;
            padding-bottom: 1.1rem;
            margin-bottom: 1.6rem;
            border-bottom: 1px solid var(--lux-rule);
            flex-wrap: wrap;
        }}
        .lux-wordmark {{
            font-family: var(--lux-display);
            font-size: 1.32rem;
            font-weight: 600;
            letter-spacing: -.01em;
        }}
        .lux-wordmark span {{ color: var(--lux-gold); }}
        .lux-masthead-note {{
            font-size: .76rem;
            letter-spacing: .12em;
            text-transform: uppercase;
            color: var(--lux-faint);
        }}

        /* ---------- misc ---------- */

        .lux-lede {{
            font-size: 1.02rem;
            line-height: 1.72;
            color: var(--lux-muted);
            max-width: 78ch;
            margin: 1.2rem 0 .4rem;
        }}
        .lux-quiet {{
            font-size: .8rem;
            color: var(--lux-faint);
            letter-spacing: .01em;
        }}

        /* ---------- identity strip ---------- */

        .lux-identity {{
            display: flex;
            flex-wrap: wrap;
            gap: .55rem;
            align-items: center;
            margin: 1.15rem 0 .4rem;
        }}
        .lux-chip {{
            display: inline-flex;
            align-items: center;
            gap: .4rem;
            font-size: .72rem;
            font-weight: 500;
            letter-spacing: .08em;
            text-transform: uppercase;
            padding: .38rem .75rem;
            border-radius: 999px;
            border: 1px solid var(--lux-rule);
            color: var(--lux-muted);
            background: var(--lux-veil);
        }}
        .lux-chip.is-gold {{
            border-color: color-mix(in srgb, var(--lux-gold) 45%, transparent);
            color: var(--lux-gold);
        }}

        /* ---------- aspect scores ---------- */

        .lux-aspect-grid {{
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 1rem;
        }}
        @media (max-width: 900px) {{
            .lux-aspect-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
        }}
        .lux-aspect {{
            border: 1px solid var(--lux-rule);
            border-radius: 16px;
            padding: 1.15rem 1.2rem 1.05rem;
            min-height: 168px;
            display: flex;
            flex-direction: column;
            gap: .55rem;
        }}
        .lux-aspect-label {{
            font-size: .7rem;
            font-weight: 500;
            letter-spacing: .14em;
            text-transform: uppercase;
            color: var(--lux-muted);
        }}
        .lux-aspect-score {{
            font-family: var(--lux-mono);
            font-size: 2.15rem;
            font-weight: 500;
            letter-spacing: -.04em;
            line-height: 1;
        }}
        .lux-aspect-label-word {{
            font-family: var(--lux-display);
            font-size: 1.05rem;
            color: var(--lux-gold);
        }}
        .lux-aspect-note {{
            font-size: .8rem;
            color: var(--lux-faint);
            line-height: 1.45;
            margin-top: auto;
        }}
        .lux-aspect-track {{
            height: 3px;
            border-radius: 999px;
            background: var(--lux-rule);
            overflow: hidden;
            margin-top: .2rem;
        }}
        .lux-aspect-fill {{
            height: 100%;
            background: var(--lux-gold);
        }}

        /* ---------- landing ---------- */

        .lux-landing {{
            padding: 4.2rem 0 2.4rem;
            text-align: center;
        }}
        .lux-landing-kicker {{
            font-size: .72rem;
            letter-spacing: .22em;
            text-transform: uppercase;
            color: var(--lux-gold);
            margin-bottom: .9rem;
        }}
        .lux-landing-title {{
            font-family: var(--lux-display);
            font-size: clamp(2.4rem, 5vw, 3.8rem);
            font-weight: 500;
            line-height: 1.05;
            letter-spacing: -.02em;
            max-width: 16ch;
            margin: 0 auto .9rem;
        }}
        .lux-landing-copy {{
            max-width: 46ch;
            margin: 0 auto 2.2rem;
            color: var(--lux-muted);
            line-height: 1.7;
        }}
        .lux-marque-row {{
            display: flex;
            flex-wrap: wrap;
            justify-content: center;
            gap: .7rem;
        }}
        .lux-marque {{
            display: flex;
            flex-direction: column;
            align-items: center;
            gap: .45rem;
            width: 88px;
        }}
        .lux-marque-name {{
            font-size: .68rem;
            letter-spacing: .1em;
            text-transform: uppercase;
            color: var(--lux-faint);
        }}

        /* ---------- quotes ---------- */

        .lux-quote {{
            margin: .55rem 0 .15rem;
            padding: .15rem 0 .15rem 1rem;
            border-left: 2px solid var(--lux-gold);
            color: var(--lux-muted);
            line-height: 1.6;
        }}
        .lux-quote-meta {{
            font-size: .78rem;
            color: var(--lux-faint);
            margin-bottom: .7rem;
        }}
        .lux-quote-meta a {{ color: var(--lux-gold); }}

        /* ---------- rank bars ---------- */

        .lux-ranks {{ display: flex; flex-direction: column; gap: .72rem; }}
        .lux-rank {{
            display: grid;
            grid-template-columns: minmax(6.5rem, 32%) 1fr auto;
            gap: .7rem;
            align-items: center;
        }}
        .lux-rank-name {{ font-size: .84rem; }}
        .lux-rank-track {{
            height: 3px;
            border-radius: 99px;
            background: var(--lux-rule);
            overflow: hidden;
        }}
        .lux-rank-fill {{
            height: 100%;
            background: var(--lux-gold);
            border-radius: 99px;
        }}
        .lux-rank-n {{
            font-family: var(--lux-mono);
            font-size: .76rem;
            color: var(--lux-muted);
            min-width: 2.4ch;
            text-align: right;
        }}

        /* ---------- specification gauges ---------- */

        .lux-gauges {{ display: flex; flex-direction: column; gap: 1.05rem; }}
        .lux-gauge-head {{
            display: flex;
            justify-content: space-between;
            align-items: baseline;
            margin-bottom: .35rem;
        }}
        .lux-gauge-label {{
            font-size: .7rem;
            font-weight: 500;
            letter-spacing: .1em;
            text-transform: uppercase;
            color: var(--lux-muted);
        }}
        .lux-gauge-value {{
            font-family: var(--lux-mono);
            font-size: 1.02rem;
            font-weight: 500;
        }}
        .lux-gauge-value.is-missing {{ color: var(--lux-faint); font-weight: 400; }}
        .lux-gauge-unit {{ font-size: .76rem; color: var(--lux-faint); margin-left: .12rem; }}
        .lux-gauge-track {{
            height: 3px;
            border-radius: 99px;
            background: var(--lux-rule);
            overflow: hidden;
        }}
        .lux-gauge-fill {{
            height: 100%;
            border-radius: 99px;
            background: var(--lux-gold);
        }}
        .lux-gauge-scale {{
            display: flex;
            justify-content: space-between;
            font-family: var(--lux-mono);
            font-size: .64rem;
            color: var(--lux-faint);
            margin-top: .28rem;
        }}

        footer {{ visibility: hidden; }}
        </style>
        """
    )


def masthead(title: str, accent: str, note: str = "") -> None:
    """The page wordmark and a right-aligned status line."""
    st.html(
        f"""
        <div class="lux-masthead">
          <div class="lux-wordmark">{html.escape(title)}<span>{html.escape(accent)}</span></div>
          <div class="lux-masthead-note">{html.escape(note)}</div>
        </div>
        """
    )


def section(index: str, title: str, note: str = "") -> None:
    """
    A numbered section heading.

    The index gives the page a running order, so a reader scrolling into the
    middle can tell where they are and how much remains.
    """
    note_html = (
        f'<div class="lux-section-note">{html.escape(note)}</div>' if note else ""
    )
    st.html(
        f"""
        <div class="lux-section">
          <div class="lux-section-index">{html.escape(index)}</div>
          <div class="lux-section-title">{html.escape(title)}</div>
          {note_html}
        </div>
        """
    )


def lede(text: str) -> None:
    """A single introductory paragraph, set wider and quieter than body text."""
    if text:
        st.html(f'<p class="lux-lede">{html.escape(text)}</p>')


def identity_strip(chips: list[tuple[str, bool]]) -> None:
    """Compact status chips under the hero, instead of a stack of captions."""
    if not chips:
        return
    parts = []
    for label, gold in chips:
        kind = " is-gold" if gold else ""
        parts.append(f'<span class="lux-chip{kind}">{html.escape(label)}</span>')
    st.html(f'<div class="lux-identity">{"".join(parts)}</div>')


def landing(title: str, copy: str, marks: list) -> None:
    """Opening plate when no vehicle is selected."""
    marques = []
    for mark in marks:
        name = html.escape(getattr(mark, "make", "") or "")
        marques.append(
            f'<div class="lux-marque">{emblem_html(mark)}'
            f'<div class="lux-marque-name">{name}</div></div>'
        )
    st.html(
        f"""
        <div class="lux-landing">
          <div class="lux-landing-kicker">Australian market intelligence</div>
          <h2 class="lux-landing-title">{html.escape(title)}</h2>
          <p class="lux-landing-copy">{html.escape(copy)}</p>
          <div class="lux-marque-row">{"".join(marques)}</div>
        </div>
        """
    )


def aspect_grid(cards: list[dict]) -> None:
    """
    Four editorial score cards.

    Each card is {label, score, word, note, fraction}. A missing score keeps
    the slot so the grid does not collapse and imply the aspect was omitted.
    """
    cells = []
    for card in cards:
        score = card.get("score")
        if score is None:
            reading = "—"
            word = ""
            fill = 0.0
        else:
            reading = f"{float(score):.1f}"
            word = html.escape(str(card.get("word") or ""))
            fill = min(max(float(card.get("fraction") or 0), 0.0), 1.0)
        cells.append(
            f"""
            <div class="lux-aspect">
              <div class="lux-aspect-label">{html.escape(card.get("label", ""))}</div>
              <div class="lux-aspect-score">{reading}</div>
              <div class="lux-aspect-label-word">{word}</div>
              <div class="lux-aspect-track"><div class="lux-aspect-fill" style="width:{fill*100:.0f}%"></div></div>
              <div class="lux-aspect-note">{html.escape(card.get("note", ""))}</div>
            </div>
            """
        )
    st.html(f'<div class="lux-aspect-grid">{"".join(cells)}</div>')


def rank_bars(rows: list[tuple[str, float, str]]) -> None:
    """
    A quiet ranking list: name, gold fill, figure.

    Used for issue frequency and marketplace prices instead of a rainbow
    bar chart, which fought the photography and the emblem.
    """
    if not rows:
        return
    peak = max(value for _, value, _ in rows) or 1
    items = []
    for name, value, figure in rows:
        width = min(max(value / peak, 0.0), 1.0) * 100
        items.append(
            f'<div class="lux-rank">'
            f'<div class="lux-rank-name">{html.escape(name)}</div>'
            f'<div class="lux-rank-track"><div class="lux-rank-fill" style="width:{width:.0f}%"></div></div>'
            f'<div class="lux-rank-n">{html.escape(figure)}</div>'
            f"</div>"
        )
    st.html(f'<div class="lux-ranks">{"".join(items)}</div>')


def gauges(rows: list[dict]) -> None:
    """
    Specification tracks in the same gold-and-hairline language as the rest
    of the page. Neon racing-game bars were dropped because they read as a
    different product sitting on top of the editorial layout.
    """
    items = []
    for row in rows:
        value = row.get("value")
        if value is None:
            reading = '<span class="lux-gauge-value is-missing">no data</span>'
            fill = 0.0
        else:
            reading = (
                f'<span class="lux-gauge-value">{html.escape(str(value))}'
                f'<span class="lux-gauge-unit">{html.escape(str(row.get("unit") or ""))}</span></span>'
            )
            fill = min(max(float(row.get("fraction") or 0), 0.0), 1.0)
        items.append(
            f"""
            <div>
              <div class="lux-gauge-head">
                <span class="lux-gauge-label">{html.escape(str(row.get("label") or ""))}</span>
                {reading}
              </div>
              <div class="lux-gauge-track"><div class="lux-gauge-fill" style="width:{fill*100:.1f}%"></div></div>
              <div class="lux-gauge-scale">
                <span>{html.escape(str(row.get("low") or ""))}</span>
                <span>{html.escape(str(row.get("high") or ""))}</span>
              </div>
            </div>
            """
        )
    st.html(f'<div class="lux-gauges">{"".join(items)}</div>')


def quote(text: str, meta_html: str) -> None:
    """A review extract with a gold rule, used for verified evidence."""
    st.html(
        f'<blockquote class="lux-quote">{html.escape(text)}</blockquote>'
        f'<div class="lux-quote-meta">{meta_html}</div>'
    )


def emblem_html(mark) -> str:
    """
    Markup for a brand mark: the emblem when one is verified, else initials.

    Takes a brand_marks.BrandMark. Never renders a guessed image, so a make
    with no pinned emblem shows a monogram rather than another brand's logo.
    """
    if mark is None:
        return ""
    if getattr(mark, "has_image", False):
        return (
            f'<span class="lux-emblem">'
            f'<img src="{html.escape(mark.image_url)}" alt="" loading="lazy">'
            f"</span>"
        )
    initials = html.escape(getattr(mark, "monogram", "") or "")
    return f'<span class="lux-monogram">{initials}</span>' if initials else ""
