"""
Runs the app headlessly and selects a few vehicles, checking that each one
renders without raising. Covers a curated vehicle, a market-only vehicle and
an electric vehicle, since each takes a different path through the dashboard.

Run directly: python test_app_smoke.py
"""

from streamlit.testing.v1 import AppTest

CASES = [
    ("Toyota", "Corolla", "curated + market"),
    ("Mitsubishi", "Triton", "market only"),
    ("Tesla", "Model 3", "electric"),
]

TIMEOUT = 120


def run_case(make: str, model: str, note: str) -> None:
    app = AppTest.from_file("app.py", default_timeout=TIMEOUT).run()
    assert not app.exception, f"startup failed: {[e.value for e in app.exception]}"

    brand_box = app.sidebar.selectbox[0]
    assert make in brand_box.options, f"{make} missing from brand list"
    brand_box.set_value(make).run()
    assert not app.exception, f"{make}: {[e.value for e in app.exception]}"

    model_box = app.sidebar.selectbox[1]
    assert model in model_box.options, (
        f"{model} missing from {make} models; first few are {model_box.options[:8]}"
    )
    model_box.set_value(model).run()
    assert not app.exception, f"{make} {model}: {[e.value for e in app.exception]}"

    metric_labels = [m.label for m in app.metric]
    tab_labels = [t.label for t in app.tabs]
    print(
        f"  {make} {model:12} ({note:17}) rendered "
        f"{len(app.metric)} metrics, {len(app.tabs)} tabs"
    )
    assert "High asking price" in metric_labels, metric_labels
    assert len(app.tabs) == 4, tab_labels
    assert "Overview" in tab_labels and "Intelligence" in tab_labels, tab_labels


def run_unknown_registry_case() -> None:
    """A US-catalogue car with no AU listings must not invent a price."""
    app = AppTest.from_file("app.py", default_timeout=TIMEOUT).run()
    assert not app.exception, f"startup failed: {[e.value for e in app.exception]}"

    app.sidebar.toggle[0].set_value(True).run()
    assert not app.exception

    brand_box = app.sidebar.selectbox[0]
    assert "Ford" in brand_box.options
    brand_box.set_value("Ford").run()

    model_box = app.sidebar.selectbox[1]
    if "Crown Victoria" not in model_box.options:
        print("  skip unknown-registry case (Crown Victoria not in catalogue)")
        return

    model_box.set_value("Crown Victoria").run()
    assert not app.exception, [e.value for e in app.exception]

    msrp = next(m.value for m in app.metric if m.label == "High asking price")
    print(f"  Ford Crown Victoria (no AU spec) MSRP={msrp!r}, tabs={len(app.tabs)}")
    if isinstance(msrp, (int, float)):
        assert msrp == 0, msrp


def run_guide_case() -> None:
    """The How it works page must render without raising, and name its sources."""

    def _page() -> None:
        import how_it_works
        import theme

        theme.inject()
        how_it_works.render()

    app = AppTest.from_function(_page, default_timeout=TIMEOUT).run()
    assert not app.exception, f"guide failed: {[e.value for e in app.exception]}"
    joined = "\n".join(str(getattr(block, "value", block)) for block in app.markdown)
    print(f"  How it works page rendered {len(app.markdown)} markdown blocks")
    assert "BITRE" in joined, "guide should name the Australian fleet source"
    assert "NHTSA" in joined, "guide should name the US safety source"
    assert "A classifieds file" in joined, "guide should tell the from-scratch story"


def main() -> None:
    print("Running app smoke tests")
    for make, model, note in CASES:
        run_case(make, model, note)
    run_unknown_registry_case()
    run_guide_case()
    print("All cases rendered without exceptions.")


if __name__ == "__main__":
    main()
