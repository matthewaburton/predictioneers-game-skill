"""Smoke test of the report page's JavaScript, in a real browser.

Nothing else runs the template's script: the renderer tests check the HTML
it writes, not what the page does. This renders the sample, opens it in
headless Chrome (or Playwright's Chromium) and works every control: the round
stepper and Play, the scenario tabs, pinning the tooltip from an actor row and
a Q-chart dot, Escape, the citation copy button and print, and checks the
band shares that lead the page and the two downloads. Any uncaught
exception or console error fails the test, which is how the review's
click-to-pin ReferenceError would have shown up.

The page is opened offline: requests to the web (the fonts) are refused, and
the failed font loads are the only console errors ignored. Without a browser
the tests skip, unless ``PREDICTIONEERS_REQUIRE_BROWSER`` is set, as CI sets it.
"""

from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from playwright.sync_api import Browser, ConsoleMessage, Page, Route, sync_playwright
from playwright.sync_api import Error as PlaywrightError

from predictioneers_game.generate_presentation import _percent, render

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE = REPO_ROOT / "examples" / "sample"
RUNNER = REPO_ROOT / "src" / "predictioneers_game" / "run_model.py"
WEB = re.compile(r"^https?://")


class SamplePage:
    """The rendered sample and the model it was rendered from."""

    def __init__(self, html: Path, model: dict) -> None:
        self.html = html
        self.model = model


@pytest.fixture(scope="module")
def sample(tmp_path_factory: pytest.TempPathFactory) -> SamplePage:
    out = tmp_path_factory.mktemp("page")
    model_path = out / "model.json"
    subprocess.run(
        [sys.executable, str(RUNNER), str(SAMPLE / "spec.json"), "-o", str(model_path)],
        check=True,
        capture_output=True,
    )
    html = out / "presentation.html"
    html.write_text(render(model_path, SAMPLE / "content.yaml"), encoding="utf-8")
    return SamplePage(html, json.loads(model_path.read_text(encoding="utf-8")))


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


class Session:
    """An open page and every script error it has reported."""

    def __init__(self, page: Page) -> None:
        self.page = page
        self.errors: list[str] = []
        page.on("pageerror", lambda error: self.errors.append(f"uncaught: {error}"))
        page.on("console", self._console)

    def _console(self, message: ConsoleMessage) -> None:
        if message.type == "error" and "Failed to load resource" not in message.text:
            self.errors.append(f"console: {message.text}")

    def pinned(self) -> bool:
        classes = self.page.locator("#tooltip").get_attribute("class") or ""
        return {"visible", "pinned"} <= set(classes.split())


def _refuse(route: Route) -> None:
    route.abort()


@pytest.fixture
def session(browser: Browser, sample: SamplePage) -> Iterator[Session]:
    context = browser.new_context(
        reduced_motion="reduce", viewport={"width": 1280, "height": 900}
    )
    context.grant_permissions(["clipboard-read", "clipboard-write"])
    page = context.new_page()
    page.route(WEB, _refuse)
    # A fake clock, so Play's 750 ms steps run without waiting for them.
    page.clock.install()
    opened = Session(page)
    page.goto(sample.html.as_uri())
    yield opened
    context.close()
    assert opened.errors == []


def test_page_builds_every_control(session: Session, sample: SamplePage) -> None:
    page = session.page
    rounds = len(sample.model["median_positions"])
    assert page.locator(".round-btn:not(.play-btn)").count() == rounds
    assert page.locator(".play-btn").count() == 1
    assert page.locator(".scenario-tab").count() == len(sample.model["scenarios"])
    actors = len(sample.model["actors"])
    assert page.locator("#actorRows .actor-row").count() == actors
    assert page.locator("#dynamicsRows .actor-row").count() == actors
    # One dot per Q-sweep row, plus the baseline Q.
    dots = page.locator(".q-chart-dot, .q-chart-dot-baseline")
    assert dots.count() == len(sample.model["q_sensitivity"]) + 1


def test_round_stepper_and_play(session: Session) -> None:
    page = session.page
    buttons = page.locator(".round-btn:not(.play-btn)")
    for index in range(buttons.count()):
        buttons.nth(index).click()
        assert buttons.nth(index).get_attribute("aria-pressed") == "true"
        assert page.locator('.round-btn[aria-pressed="true"]').count() == 1
    buttons.first.click()
    page.locator(".play-btn").click()
    assert page.locator(".play-btn").is_disabled()
    page.clock.run_for(750 * (buttons.count() + 1))
    assert page.locator(".play-btn").is_enabled()
    assert buttons.last.get_attribute("aria-pressed") == "true"


def test_scenario_tabs(session: Session, sample: SamplePage) -> None:
    page = session.page
    tabs = page.locator(".scenario-tab")
    for index in range(tabs.count()):
        tabs.nth(index).click()
        assert tabs.nth(index).get_attribute("aria-pressed") == "true"
        assert page.locator('.scenario-tab[aria-pressed="true"]').count() == 1
        assert page.locator("#scenarioTitle").inner_text().strip()
    assert page.locator("#scenarioMean").inner_text().strip()


@pytest.mark.parametrize("rows", ["#actorRows", "#dynamicsRows"])
def test_actor_row_pins_the_tooltip(session: Session, rows: str) -> None:
    page = session.page
    page.locator(f"{rows} .actor-row").first.click()
    assert session.pinned()
    # The pin survives stepping rounds (presentation-guide.md promises it)...
    page.locator(".round-btn:not(.play-btn)").last.click()
    assert session.pinned()
    # ...and a click elsewhere, Escape or the close button unpins it.
    page.locator("#provenance").click()
    assert not session.pinned()
    page.locator(f"{rows} .actor-row").first.click()
    page.keyboard.press("Escape")
    assert not session.pinned()
    page.locator(f"{rows} .actor-row").first.click()
    page.locator("#tooltipClose").click()
    assert not session.pinned()


def test_act_iv_rows_work_by_keyboard(session: Session) -> None:
    page = session.page
    page.locator(".round-btn:not(.play-btn)").last.click()
    rows = page.locator("#dynamicsRows .actor-row")
    for index in range(rows.count()):
        row = rows.nth(index)
        assert row.get_attribute("role") == "button"
        assert row.get_attribute("tabindex") == "0"
        name = row.locator(".actor-name").inner_text()
        value = row.locator(".actor-influence").inner_text()
        # The label reads out the selected round's position.
        assert row.get_attribute("aria-label") == (
            f"{name}, position {value}. Show the analyst's reasoning"
        )
    rows.first.focus()
    page.keyboard.press("Enter")
    assert session.pinned()
    page.keyboard.press("Escape")
    assert not session.pinned()
    page.keyboard.press(" ")
    assert session.pinned()
    page.keyboard.press(" ")
    assert not session.pinned()
    # Act III's rows stay out of the tab order: their container is hidden from
    # screen readers, and the actor table holds the same facts.
    assert page.locator("#actorRows").get_attribute("aria-hidden") == "true"
    assert page.locator("#actorRows [tabindex]").count() == 0


def test_q_chart_dot_pins_and_unpins(session: Session) -> None:
    page = session.page
    dot = page.locator(".q-chart-dot, .q-chart-dot-baseline").first
    dot.click()
    assert session.pinned()
    assert page.locator("#tooltip").get_attribute("data-mode") == "q"
    dot.click()
    assert not session.pinned()


def test_copy_citation(session: Session) -> None:
    page = session.page
    button = page.locator("#copyCitationBtn")
    button.click()
    page.wait_for_function(
        "document.getElementById('copyCitationBtn').textContent === 'Copied'"
    )
    copied = page.evaluate("navigator.clipboard.readText()")
    assert copied == page.locator("#citationBlock").text_content()


def test_print_reveals_everything(session: Session) -> None:
    page = session.page
    page.evaluate("window.dispatchEvent(new Event('beforeprint'))")
    page.emulate_media(media="print")
    assert page.locator(".fade-in:not(.visible)").count() == 0
    assert page.locator("details.actor-table-wrap:not([open])").count() == 0
    assert page.locator(".hero h1").is_visible()


def test_the_page_leads_with_the_band_shares(
    session: Session, sample: SamplePage
) -> None:
    page = session.page
    hero = page.locator(".hero-forecast")
    assert hero.is_visible()
    ensemble = sample.model["ensemble"]
    readings = ("engine",) if ensemble["readings_agree"] else ("engine", "strict")
    bands = sample.model["forecast"]["bands"]
    rows = hero.locator(".band-row:not(.band-row-unsettled)")
    assert rows.count() == len(bands)
    for index, band in enumerate(bands):
        row = rows.nth(index)
        assert band["label"] in row.locator(".band-name").inner_text()
        values = row.locator(".band-value").all()
        assert len(values) == len(readings)
        for value, reading in zip(values, readings, strict=True):
            share = ensemble["band_shares"][reading][index]
            assert (value.text_content() or "").endswith(_percent(share))
    unsettled = any(ensemble["between_bands"][reading] > 0 for reading in readings)
    assert hero.locator(".band-row-unsettled").count() == (1 if unsettled else 0)
    assert hero.locator(".hero-call a").get_attribute("href") == "#forecast"
    assert (
        page.locator("#forecast .band-row").count() == hero.locator(".band-row").count()
    )


def test_the_downloads_decode_to_the_model_and_the_record(
    session: Session, sample: SamplePage
) -> None:
    page = session.page

    def decoded(name: str) -> dict:
        href = page.locator(f'a.download-link[download="{name}"]').get_attribute("href")
        prefix = "data:application/json;base64,"
        assert href is not None
        assert href.startswith(prefix)
        return json.loads(base64.b64decode(href.removeprefix(prefix)))

    assert decoded("model.json") == sample.model
    record = decoded("forecast_record.json")
    assert (
        record["provenance"]["input_fingerprint"] == sample.model["input_fingerprint"]
    )
    shares = sample.model["ensemble"]["band_shares"]
    benchmark_shares = sample.model["ensemble"]["benchmark_shares"]
    for index, band in enumerate(record["bands"]):
        assert band["model_share"] == {
            "engine": shares["engine"][index],
            "strict": shares["strict"][index],
        }
        assert band["benchmark_share"] == {
            key: values[index] for key, values in benchmark_shares.items()
        }
    assert (
        record["benchmarks"]["starting_median"]["point"]
        == (sample.model["median_positions"][0])
    )
    assert record["outcome"]["band"] is None


def test_the_benchmarks_sit_beside_the_models_shares(
    session: Session, sample: SamplePage
) -> None:
    page = session.page
    ensemble = sample.model["ensemble"]
    table = page.locator("#benchmarks .benchmark-table")
    assert table.is_visible()
    bands = sample.model["forecast"]["bands"]
    body = table.locator("tbody tr:not(.benchmark-row-unsettled)")
    assert body.count() == len(bands)
    for index, band in enumerate(bands):
        cells = [cell.inner_text() for cell in body.nth(index).locator("td").all()]
        assert band["label"] in body.nth(index).locator("th").inner_text()
        assert cells == [
            _percent(ensemble["band_shares"]["engine"][index]),
            _percent(ensemble["benchmark_shares"]["starting_median"][index]),
            _percent(ensemble["benchmark_shares"]["weighted_mean"][index]),
        ]
    hero = page.locator("#heroBenchmarks").inner_text()
    assert f"starting median {sample.model['median_positions'][0]:g}" in hero
    assert page.locator("#roundsMovedNote").count() == 1


def test_the_page_fits_a_phone(browser: Browser, sample: SamplePage) -> None:
    context = browser.new_context(
        reduced_motion="reduce", viewport={"width": 375, "height": 800}
    )
    page = context.new_page()
    page.route(WEB, _refuse)
    page.goto(sample.html.as_uri())
    page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
    # Nothing pushes the page wider than the screen; a wide table scrolls
    # inside its own box instead.
    width = page.evaluate("document.documentElement.scrollWidth")
    context.close()
    assert width <= 375
