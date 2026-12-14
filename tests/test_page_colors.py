"""The report page's colors, measured where the page draws them.

These are scripts/audit_page_colors.py's checks, made on the sample in a real
browser: text at 4.5:1 and data marks at 3:1 on screen and in print, every
mark and track printing without background graphics, and in forced colors
(dark and light system themes) every mark, the Q chart's text and the
selected round and scenario still showing. ``make colors:audit`` runs the
full audit, with phone width, tooltips and screenshots. Without a browser the
tests skip, unless ``PREDICTIONEERS_REQUIRE_BROWSER`` is set, as CI sets it.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from playwright.sync_api import Browser, sync_playwright
from playwright.sync_api import Error as PlaywrightError

from predictioneers_game.generate_presentation import render

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE = REPO_ROOT / "examples" / "sample"
RUNNER = REPO_ROOT / "src" / "predictioneers_game" / "run_model.py"
AUDIT = REPO_ROOT / "scripts" / "audit_page_colors.py"


@pytest.fixture(scope="module")
def audit() -> ModuleType:
    """Import scripts/audit_page_colors.py, which is not part of the package."""
    spec = importlib.util.spec_from_file_location("audit_page_colors", AUDIT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def sample_model(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("colors")
    model_path = out / "model.json"
    subprocess.run(
        [sys.executable, str(RUNNER), str(SAMPLE / "spec.json"), "-o", str(model_path)],
        check=True,
        capture_output=True,
    )
    return model_path


@pytest.fixture(scope="module")
def sample_url(sample_model: Path) -> str:
    html = sample_model.with_name("presentation.html")
    html.write_text(render(sample_model, SAMPLE / "content.yaml"), encoding="utf-8")
    return html.as_uri()


@pytest.fixture(scope="module")
def split_url(sample_model: Path) -> str:
    """The sample with its two tie readings apart.

    Since engine 0.10.0 the readings agree, so the sample draws one bar per
    band and no legend. A ``model.json`` from an earlier engine can still
    split them; this page, with the strict reading's band shares set as the
    0.9 sample had them, keeps the strict reading's blue bars and the
    legend's swatches measured.
    """
    model = json.loads(sample_model.read_text(encoding="utf-8"))
    ensemble = model["ensemble"]
    ensemble["band_shares"]["strict"] = [0.0, 0.0, 0.66, 0.095, 0.005]
    ensemble["between_bands"]["strict"] = 0.24
    ensemble["readings_agree"] = False
    split = sample_model.with_name("model-split.json")
    split.write_text(json.dumps(model), encoding="utf-8")
    html = sample_model.with_name("presentation-split.html")
    html.write_text(render(split, SAMPLE / "content.yaml"), encoding="utf-8")
    return html.as_uri()


@pytest.fixture(scope="module")
def unsettled_url(sample_model: Path) -> str:
    """The sample as if most of its runs never settled.

    The page then leads with the starting median and links its rounds note to
    the evidence, text the sample page itself never shows.
    """
    model = json.loads(sample_model.read_text(encoding="utf-8"))
    ensemble = model["ensemble"]
    for reading in ("engine", "strict"):
        ensemble["band_shares"][reading] = [0.0, 0.02, 0.06, 0.04, 0.0]
        ensemble["between_bands"][reading] = 0.88
    unsettled = sample_model.with_name("model-unsettled.json")
    unsettled.write_text(json.dumps(model), encoding="utf-8")
    html = sample_model.with_name("presentation-unsettled.html")
    html.write_text(render(unsettled, SAMPLE / "content.yaml"), encoding="utf-8")
    return html.as_uri()


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    with sync_playwright() as playwright:
        problems: list[str] = []
        for channel in ("chrome", None):
            try:
                launched = playwright.chromium.launch(channel=channel)
            except PlaywrightError as error:
                problems.append(str(error).strip().splitlines()[0])
                continue
            yield launched
            launched.close()
            return
        reason = "no browser to open the page in: " + "; ".join(problems)
        if os.environ.get("PREDICTIONEERS_REQUIRE_BROWSER"):
            pytest.fail(reason)
        pytest.skip(reason)


def test_text_and_marks_on_screen(
    audit: ModuleType, browser: Browser, sample_url: str
) -> None:
    page = audit.open_page(browser, sample_url, viewport=audit.DESKTOP)
    audit.open_details(page)
    measured = audit.measure(page)
    page.context.close()

    # Every act's text and every kind of mark was found and measured.
    assert len(measured["text"]) > 300
    assert {mark["sel"] for mark in measured["marks"]} >= {
        ".actor-dot",
        ".acb-fill",
        ".wm-bar-fill",
        ".band-fill",
        ".q-chart-dot",
    }
    assert audit.shortfalls("screen", measured) == []


def test_text_and_marks_in_print(
    audit: ModuleType, browser: Browser, sample_url: str
) -> None:
    page = audit.open_page(browser, sample_url, viewport=audit.PRINT)
    audit.emulate_print(page)
    measured = audit.measure(page)
    gaps = audit.print_gaps(page)
    page.context.close()

    assert len(measured["text"]) > 300
    assert audit.shortfalls("print", measured) == []
    assert gaps == []


@pytest.mark.parametrize("scheme", ["dark", "light"])
def test_marks_text_and_selection_in_forced_colors(
    audit: ModuleType, browser: Browser, sample_url: str, scheme: str
) -> None:
    page = audit.open_page(
        browser,
        sample_url,
        viewport=audit.DESKTOP,
        forced_colors="active",
        color_scheme=scheme,
    )
    gaps = audit.forced_color_gaps(page)
    page.context.close()

    assert gaps == []


def test_text_when_the_page_leads_with_the_starting_median(
    audit: ModuleType, browser: Browser, unsettled_url: str
) -> None:
    for viewport, settle in ((audit.DESKTOP, None), (audit.PRINT, audit.emulate_print)):
        page = audit.open_page(browser, unsettled_url, viewport=viewport)
        if settle is not None:
            settle(page)
        measured = audit.measure(page)
        page.context.close()
        texts = " ".join(entry["text"] for entry in measured["text"])
        # The lead and the rounds note's link were found and measured.
        assert "can't settle this" in texts
        assert "How this was produced" in texts
        assert audit.shortfalls("print" if settle else "screen", measured) == []


def test_strict_reading_marks_when_the_readings_differ(
    audit: ModuleType, browser: Browser, sample_url: str, split_url: str
) -> None:
    page = audit.open_page(browser, sample_url, viewport=audit.DESKTOP)
    agreeing = audit.measure(page)
    page.context.close()
    page = audit.open_page(browser, split_url, viewport=audit.DESKTOP)
    screen = audit.measure(page)
    page.context.close()

    def count(measured: dict[str, Any], sel: str) -> int:
        return sum(1 for mark in measured["marks"] if mark["sel"] == sel)

    # A second bar in every band row, and the legend's two swatches.
    assert count(screen, ".band-fill") > count(agreeing, ".band-fill")
    assert count(agreeing, ".band-swatch") == 0
    assert count(screen, ".band-swatch") >= 2
    assert audit.shortfalls("screen", screen) == []

    page = audit.open_page(browser, split_url, viewport=audit.PRINT)
    audit.emulate_print(page)
    printed = audit.measure(page)
    gaps = audit.print_gaps(page)
    page.context.close()
    assert audit.shortfalls("print", printed) == []
    assert gaps == []

    page = audit.open_page(
        browser, split_url, viewport=audit.DESKTOP, forced_colors="active"
    )
    forced = audit.forced_color_gaps(page)
    page.context.close()
    assert forced == []
