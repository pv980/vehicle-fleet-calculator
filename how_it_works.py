"""
The public guide: how Aussie Fleet Intelligence works, and how it was built.

Written for a reader using the site, not for a developer picking up the repo.
Every claim on this page is something the garage actually does — sources,
scoring rules, and the things it will refuse to invent.
"""

from __future__ import annotations

import streamlit as st

import theme


def render() -> None:
    theme.masthead(
        "Aussie Fleet ",
        "Intelligence",
        "How this site works",
    )
    theme.lede(
        "This page is the owner's manual. It explains what you are looking at, "
        "where every figure comes from, what the site will not invent, and how "
        "the product was built from a classifieds spreadsheet into the garage "
        "you just used. You do not need to know how to code to read it."
    )

    theme.section("01", "What this is", "An Australian used-car brief, assembled on demand.")
    theme.lede(
        "The site has two pages in the bar at the top. The garage is the product: "
        "pick a brand, a model and optionally a year, and a brief is assembled for "
        "that exact vehicle. This page is the manual: sources, scoring rules, and "
        "the story of how it was built. A gap is shown as a gap. Nothing is filled "
        "in to look complete."
    )

    col_a, col_b = st.columns(2)
    with col_a, st.container(border=True, height="stretch"):
        st.markdown("**It is for**")
        st.caption(
            "Someone comparing cars they might actually buy in Australia — "
            "a Corolla against a Mazda 3, a Ranger against a HiLux — and who "
            "wants the brief in one place rather than ten browser tabs."
        )
    with col_b, st.container(border=True, height="stretch"):
        st.markdown("**It is not**")
        st.caption(
            "A classifieds site, a finance calculator, or a substitute for a "
            "pre-purchase inspection. A US recall campaign is not proof of an "
            "Australian recall. A sentiment score is not a mechanical survey."
        )

    theme.section("02", "A typical visit", "From the opening plate to a number you can argue with.")
    st.markdown(
        """
1. **Land in the garage.** The opening plate is a hall of familiar Australian
   marques. Tap one, or choose a make in the sidebar.
2. **Choose a model**, then a year if you care about one generation. *All years*
   still uses the newest year on file to find reviews.
3. **Read Overview first.** Asking prices, specification gauges, and a line
   naming where each figure came from. If a gauge is empty, that model has no
   hand-checked spec sheet — it is not broken.
4. **Open Intelligence when you want the long read.** Owner sentiment, the US
   safety register, frequent issues, photos taken from the pages that were
   actually read, and every quote with a link. The first visit for a vehicle
   can take half a minute to a minute and a half; that wait is live fetching,
   not a hang. The result is cached for twelve hours.
5. **Check Market** if you care which marketplace the asking prices came from.
   A live scrape of CarsGuide, Carsales, Cars24 and Facebook Marketplace is
   attempted. If it comes back empty, the classified dataset stays on screen.
6. **Open Ownership** to model fuel or energy, insurance, registration and
   depreciation over the horizon you set. Move the sliders; the totals follow.
7. **Come back here** whenever a panel looks thin or a score looks too confident.
   The Sources checked list on Intelligence, and the rules on this page, are
   the two places that explain a blank.
        """
    )

    theme.section("03", "How to read the four tabs", "One vehicle, no hidden numbers.")
    t1, t2 = st.columns(2)
    with t1, st.container(border=True, height="stretch"):
        st.markdown("**Overview**")
        st.caption(
            "The portrait. High and typical asking price, year span, body and "
            "fuel, Australian registration count, and the specification gauges "
            "(power, torque, 0–100, weight). Each cluster names its source."
        )
    with t2, st.container(border=True, height="stretch"):
        st.markdown("**Intelligence**")
        st.caption(
            "The long read. Four-aspect owner sentiment, US recalls and "
            "complaints, issue buckets, review photography, and every scored "
            "sentence with its publisher and URL."
        )
    t3, t4 = st.columns(2)
    with t3, st.container(border=True, height="stretch"):
        st.markdown("**Market**")
        st.caption(
            "Asking prices split by marketplace after a live scrape, always "
            "backed by the classified dataset so the tab is never a blank page."
        )
    with t4, st.container(border=True, height="stretch"):
        st.markdown("**Ownership**")
        st.caption(
            "A running-cost model: fuel or electricity, insurance, registration, "
            "servicing and a depreciation curve. It is a model, not a quote from "
            "a broker or a dealer."
        )

    theme.section("04", "Where every number comes from", "Named sources, or an empty slot.")
    st.markdown(
        """
| What you see | Where it comes from | What a blank means |
| --- | --- | --- |
| Asking prices | Australian classified listings (about 16,800 rows) plus any live scrape | No local asking price is on file for that model |
| Power, torque, 0–100 | Hand-checked figures for a representative variant | The model is not on the shortlist; nothing is estimated from engine size |
| Fuel, body, drivetrain, years | The same classified dataset, aggregated per model | The field was not recorded in the listings |
| Registered in Australia | BITRE *Road vehicles Australia, January 2025* | BITRE has no row under that name |
| Recalls, complaints, crash stars | US NHTSA public APIs | The car was never sold in the US, or the register did not answer |
| Sentiment scores | Review articles found for this make, model and year | The pages were read and did not discuss that aspect enough to score |
| Photos | Wikipedia / Wikimedia, then the review pages themselves | No verified photo named this car; stock images are not substituted |
| Manufacturer emblem | A pinned Wikimedia Commons file for that marque | A monogram is drawn rather than another organisation's logo |
        """
    )

    theme.section(
        "05",
        "The rules that keep it honest",
        "These were decided on purpose. They are why some panels stay empty.",
    )
    st.markdown(
        """
- **Nothing is extrapolated.** Power is never guessed from displacement. A car
  without a curated spec sheet shows empty gauges reading “no data”.
- **A refused source is not a clean record.** If the safety register rate-limits
  us, the page says the history is unknown — it does not print “no recalls”.
- **Australian-only nameplates are explained.** The HiLux, Falcon, Commodore,
  Triton and D-Max were never sold in the United States. Their US register is
  marked not applicable. The HiLux is *not* mapped to the Tacoma; that is a
  different chassis, and borrowing its recalls would attribute faults this car
  never had.
- **Same car, different badge, is mapped.** The X-Trail is queried as the Rogue,
  the Cerato as the Forte, the i30 as the Elantra GT, the Mazda 3 as Mazda3 —
  each confirmed against the live register, not assumed.
- **Sentiment needs enough evidence.** An aspect needs at least three evaluative
  hits. Launch reviews often never discuss long-term reliability; that card then
  says so, rather than inventing a 9.0.
- **Wikipedia does not score opinion.** Encyclopedic prose is used for the
  description and the hero photograph only.
- **Short model names match exactly.** BITRE lists Mazda as `3` and `6`. The
  garage will not treat a Mazda 323 registration as a Mazda 3.
        """
    )

    theme.section("06", "How sentiment is scored", "Opinion in, facts out.")
    theme.lede(
        "Review pages are discovered with a keyless search (Brave first, then "
        "Yahoo, DuckDuckGo, Mojeek). Only motoring publishers are kept. The "
        "article body is extracted, split into sentences, and scored only when "
        "the sentence is evaluative — not a chassis code or a fuel-type FAQ."
    )
    st.markdown(
        """
Four aspects are weighted into the headline rating:

| Aspect | Weight | What it is listening for |
| --- | --- | --- |
| Long-term reliability | 34% | Durability, build, known faults |
| Serviceability | 24% | Servicing, running costs, warranty |
| Performance | 24% | How it drives |
| General owner valence | 18% | Would you recommend it |

Neutral sits at **5.5 / 10**. Confidence is the mean confidence of the aspects
that actually scored, scaled by how much of that weighting they cover. A rating
built from one aspect cannot reach full confidence — the figure on the card
says “2 of 4 aspects scored” when that is the case.

Every quote on the Intelligence tab keeps its publisher and a link. If you
disagree with a score, you can read the sentence it came from.
        """
    )

    theme.section(
        "07",
        "What happens when you pick a car",
        "A pipeline, not a single database lookup.",
    )
    st.markdown(
        """
Selecting a vehicle does not load one record. It starts several independent
lookups, then shows whatever answered.

1. **Catalogue.** The make/model list is the NHTSA-derived community catalogue,
   filtered to cars that actually resolve to Australian asking prices or a
   curated spec sheet. A US-only nameplate stays hidden unless you turn on
   *Include models with no spec data*.
2. **Asking prices.** The classified file is filtered to that make and model
   (and year, if you set one). Median, high ask and year span come from here.
3. **Factory figures.** A hand-checked sheet is merged with classified
   aggregates. Performance numbers only come from the sheet.
4. **Australian fleet.** BITRE is searched for how many of that model are
   registered here. Short names (`3`, `6`) require an exact match.
5. **Photographs and the emblem.** The hero uses Wikipedia / Wikimedia first.
   Review pages contribute extra photos only when the article actually names
   this car. The emblem is a pinned Commons file, not a free-text image search.
6. **Intelligence (on first open).** Search finds review URLs. Those pages are
   fetched, stripped to prose, and scored. In parallel, NHTSA is queried under
   the US name for this car (or marked not applicable). Issue buckets are
   counted from the same prose. Everything is cached for twelve hours.

If any step fails, the others still render. A quiet panel is a missing source,
not a missing car.
        """
    )

    theme.section(
        "08",
        "How it was built from scratch",
        "The product grew in layers. Each layer is still there.",
    )
    theme.lede(
        "There was no existing product to fork. The garage started as a table of "
        "asking prices and grew only when a blank on the page could not be filled "
        "honestly from what was already on disk."
    )
    st.markdown(
        """
**1. A classifieds file.** The first useful object was a table of Australian
asking prices: make, model, year, body, fuel, transmission. That is still the
spine of Overview — median, high ask, year span, and most of the specification
fields. Without this file the site has nothing local to say.

**2. A shortlist of real specs.** Averaging “horsepower” from classified ads
produces nonsense: sellers skip the field, mix metric and imperial, and copy
the wrong variant. Power, torque, kerb weight and acceleration were therefore
entered by hand for a representative variant of common models. Those figures
are the only source of the performance gauges. A car not on the shortlist
shows empty gauges on purpose.

**3. A live scrape, treated as optional.** CarsGuide, Carsales, Cars24 and
Facebook Marketplace sit behind bot protection. A scrape that returns nothing
is labelled unreachable. The classified dataset stays on screen so the Market
tab is never a blank page.

**4. Public registers.** BITRE supplies how many of a model are actually
registered in Australia — a government snapshot, not dealer stock. NHTSA
supplies US recalls, owner complaints and crash stars, clearly labelled as US
data. An Australian-only nameplate gets an explanation instead of a blank
safety panel.

**5. Reviews that actually exist.** The first version guessed publisher URLs
(`redbook.com.au/cars/toyota/corolla`). Most resolved to spec sheets or 404s,
so sentiment scored nothing except for the Corolla, whose review links happened
to be cached. The garage now searches for the pages publishers really wrote,
then reads them. When search is throttled it falls back to URL patterns that
have been confirmed to resolve. Toyota Corolla is no longer a special case.

**6. Emblems that belong to the car.** A free-text image search for “Jaguar logo”
drew the Atari console; “Mini” drew an iPad; Wikidata’s logo property handed
Toyota a registered-trademark PNG and HSV the Holden lion. Each volume marque
is now pinned to one Wikimedia Commons file that is the automotive badge. A
make without a pin gets a monogram, not a guessed image.

**7. The page you are on.** The garage was rebuilt as an editorial site —
serif titles, a full-bleed hero, identity chips, four tabs — so the brief
reads like a marque page rather than a form. This manual was added so a visitor
can see the rules without opening the repository.
        """
    )

    theme.section("09", "What lives where", "For anyone who wants to look behind the page.")
    st.markdown(
        """
| Layer | Files | Job |
| --- | --- | --- |
| The garage | `app.py`, `dashboard_ui.py`, `theme.py` | Layout, caching, the four tabs |
| This manual | `how_it_works.py` | The page you are reading |
| Specs | `spec_resolver.py`, `car_specs.py` | Merge curated figures with classified aggregates |
| Market | `scrapers/` | Live listings, merged rather than overwritten |
| Fleet | `au_fleet.py` | BITRE registrations |
| Safety | `nhtsa.py`, `issues.py` | Recalls, complaints, issue buckets |
| Reviews | `web_search.py`, `web_intel.py`, `sentiment.py` | Find pages, extract prose, score aspects |
| Pictures | `brand_marks.py`, `image_search.py`, `wikipedia_lookup.py` | Emblems and vehicle photographs |
| Running costs | `analytics.py` | Fuel, insurance, registration, depreciation |
        """
    )
    st.caption(
        "Run locally with `streamlit run app.py`. The first launch downloads the "
        "make/model catalogue and, if needed, the BITRE registration table. "
        "No API key is required for the public registers or for review search. "
        "Google image search is optional and the garage works without it."
    )

    theme.section("10", "A note on trust", "Use this as a brief. Confirm before you buy.")
    theme.lede(
        "A campaign number from NHTSA is a United States recall. Check the "
        "manufacturer or recalls.gov.au before treating it as an Australian "
        "notice. A strong sentiment score means the pages we read were positive "
        "on the aspects they discussed — not that every owner agrees. The "
        "registration count is a government snapshot at 31 January 2025, not "
        "today's stock on a dealer's yard. Ownership totals are a model driven "
        "by your sliders, not a quote."
    )
    st.caption(
        "If a panel looks thin, open Sources checked on the Intelligence tab. "
        "Unavailable rows are listed there on purpose."
    )
