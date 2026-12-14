"""Measure the report page's colors where the page draws them.

    uv run python scripts/audit_page_colors.py PAGE.html OUTDIR [--degenerate PAGE]

``make colors:audit`` renders the sample and runs this on it. Every visible
run of text and every data mark is measured against the pixels actually
behind it, with translucent colors and faded ancestors blended in first:

- Text needs 4.5:1. Glyphs are hidden (``-webkit-text-fill-color``), the
  page is screenshotted in viewport tiles, and each run's color is compared
  with every background pixel under its boxes; the median must reach the
  floor. A quoted ``::before``/``::after`` with no letter or digit (a list
  marker) is decoration that should still be seen, at 3:1.
- Data marks (dots, bars, swatches, ticks, Q-chart points) need 3:1 against
  the surface just above and below them; the Q chart's drawn lines
  (``NOT_SURFACES``) are left out of that surface. Tracks, axes and control
  borders recede, so they are not held to a floor.
- In print, every mark and track must print without "background graphics",
  and the hero's glow must not cover the title.
- In forced colors (Windows high contrast), every mark must still stand out
  from the system background, the Q chart's text must read, and the
  selected round and scenario must look selected. These are read from
  computed styles: the system also forces the glyph-hiding color, so text
  pixels can't be measured there.

The browser decodes the screenshots and does the pixel arithmetic, so this
needs nothing beyond Playwright. Web requests are refused: the web fonts fall
back, which changes glyph shapes, not colors. Full pages are stitched from
viewport tiles because Playwright's own full-page screenshot resets the
device-metrics override, which silently drops forced-colors emulation.

Writes OUTDIR/audit.json, a full-page screenshot of each view and the print
PDFs with and without background graphics, prints every shortfall, and exits
1 if there is one. tests/test_page_colors.py makes the same checks on the
sample in CI, in fewer views.
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import sys
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, Page, Playwright, Route, sync_playwright
from playwright.sync_api import Error as PlaywrightError

from predictioneers_game.generate_presentation import contrast_ratio

TEXT_FLOOR = 4.5
MARK_FLOOR = 3.0

DESKTOP = {"width": 1280, "height": 900}
PHONE = {"width": 390, "height": 844}
# A Letter page's printable width at the template's 0.7in margins, in CSS px.
PRINT = {"width": 682, "height": 1000}

DATA_MARKS = (
    ".actor-dot",
    ".acb-fill",
    ".wm-bar-fill",
    ".scenario-bar-fill",
    ".confidence-fill",
    ".band-fill",
    ".band-swatch",
    ".prediction-axis-median",
    ".prediction-axis-spread",
    ".key-median",
    ".key-spread",
    ".q-chart-dot",
    ".q-chart-dot-baseline",
)
# Lines drawn on the Q chart. A mark beside one sits on the surface around
# it, not on the line: a dot 3 px above a range edge would otherwise be
# measured against the edge whenever sub-pixel layout put the line in
# the rows sampled around the dot.
NOT_SURFACES = (
    ".q-chart-range-edge",
    ".q-chart-axis",
    ".q-chart-axis-gridline",
    ".q-chart-baseline-leader",
)
TRACKS = (
    ".actor-track",
    ".spectrum-track",
    ".acb-track",
    ".wm-bar-track",
    ".scenario-bar-track",
    ".confidence-track",
    ".band-track",
    ".prediction-axis-track",
)
# Drawn as CSS backgrounds, so a printout drops them unless they set
# print-color-adjust. The Q chart's SVG fills print either way.
PRINTED_BACKGROUNDS = (
    *(mark for mark in DATA_MARKS if not mark.startswith(".q-chart")),
    *TRACKS,
    ".scenario-bar-band",
    ".prediction-axis-band",
    ".key-band",
)
Q_CHART_TEXT = (".q-chart-tick-label", ".q-chart-axis-title", ".q-chart-baseline-label")
SELECTED_CONTROLS = (".round-btn.active", ".scenario-tab.active")

WEB = re.compile(r"^https?://")

HIDE_GLYPHS = """
*, *::before, *::after {
  -webkit-text-fill-color: transparent !important;
  text-shadow: none !important;
  text-decoration-color: transparent !important;
}
svg text, svg tspan { fill: transparent !important; }
"""

# Every visible run of text (and quoted pseudo-element content) and every
# data mark, with its drawn color, its opacity and its boxes in page
# coordinates, and the boxes of the lines that are never a surface.
COLLECT_JS = r"""
({roots, marks, lines}) => {
  const opacity = (el) => {
    let o = 1;
    for (let e = el; e && e.nodeType === 1; e = e.parentElement) {
      o *= parseFloat(getComputedStyle(e).opacity);
    }
    return o;
  };
  const name = (e) => {
    const c = e.getAttribute('class');
    return e.tagName.toLowerCase() + (e.id ? '#' + e.id : '')
      + (c ? '.' + c.trim().split(/\s+/).join('.') : '');
  };
  const where = (el) => {
    const p = el.parentElement;
    return name(el) + (p && p !== document.body ? ' < ' + name(p) : '');
  };
  const box = (r) => [r.left + scrollX, r.top + scrollY, r.width, r.height];
  const shown = (el) =>
    el.checkVisibility() && getComputedStyle(el).visibility === 'visible';
  const runs = [];
  const scopes = roots
    ? roots.flatMap((r) => [...document.querySelectorAll(r)])
    : [document.body];
  for (const scope of scopes) {
    const walker = document.createTreeWalker(scope, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const text = node.textContent.replace(/\s+/g, ' ').trim();
      const el = node.parentElement;
      if (!text || !el || el.closest('script,style,title,.sr-only')) continue;
      if (!shown(el)) continue;
      const range = document.createRange();
      range.selectNodeContents(node);
      const rects = [...range.getClientRects()]
        .filter((r) => r.width >= 1 && r.height >= 1);
      if (!rects.length) continue;
      const cs = getComputedStyle(el);
      const svg = el instanceof SVGElement;
      runs.push({
        text: text.slice(0, 60), where: where(el), marker: false,
        color: svg ? cs.fill : cs.color,
        alpha: opacity(el) * (svg ? parseFloat(cs.fillOpacity) : 1),
        disabled: !!el.closest(':disabled'), ownBg: null, rects: rects.map(box),
      });
    }
    for (const el of [scope, ...scope.querySelectorAll('*')]) {
      if (!shown(el)) continue;
      for (const pseudo of ['::before', '::after']) {
        const cs = getComputedStyle(el, pseudo);
        if (!/^".+"$/.test(cs.content) || cs.display === 'none') continue;
        const r = el.getBoundingClientRect();
        const text = cs.content.slice(1, -1);
        runs.push({
          text, where: where(el) + pseudo, marker: !/[\p{L}\p{N}]/u.test(text),
          color: cs.color, alpha: opacity(el), disabled: false,
          ownBg: cs.backgroundColor,
          rects: [[r.left + scrollX, r.top + scrollY, Math.min(r.width, 40),
                   r.height]],
        });
      }
    }
  }
  const found = [];
  for (const sel of marks) {
    for (const el of document.querySelectorAll(sel)) {
      if (!shown(el)) continue;
      const r = el.getBoundingClientRect();
      if (r.width < 1 || r.height < 1) continue;
      const cs = getComputedStyle(el);
      const svg = el instanceof SVGElement;
      let colors = [svg ? cs.fill : cs.backgroundColor];
      if (!svg && cs.backgroundImage !== 'none') {
        colors = cs.backgroundImage.match(/rgba?\([^)]*\)/g) || colors;
      }
      found.push({
        sel, where: where(el), colors, rect: box(r),
        alpha: opacity(el) * (svg ? parseFloat(cs.fillOpacity) : 1),
      });
    }
  }
  const skip = [];
  for (const sel of lines) {
    for (const el of document.querySelectorAll(sel)) {
      if (!shown(el)) continue;
      // One pixel either side for antialiasing; a line can be 0 wide.
      const r = el.getBoundingClientRect();
      skip.push([r.left + scrollX - 1, r.top + scrollY - 1,
                 r.width + 2, r.height + 2]);
    }
  }
  return {runs, marks: found, skip};
}
"""

# Draws the screenshot tiles on a canvas and measures each run against the
# pixels under it and each mark against the rows just above and below it.
MEASURE_JS = r"""
async ({tiles, width, height, runs, marks, skip}) => {
  const canvas = new OffscreenCanvas(width, height);
  const ctx = canvas.getContext('2d', {willReadFrequently: true});
  for (const tile of tiles) {
    const bytes = Uint8Array.from(atob(tile.b64), (c) => c.charCodeAt(0));
    const image = await createImageBitmap(new Blob([bytes], {type: 'image/png'}));
    ctx.drawImage(image, 0, tile.y);
  }
  const parse = (css) => {
    const n = (css.match(/[\d.]+/g) || []).map(Number);
    return {rgb: n.slice(0, 3), a: n.length > 3 ? n[3] : 1};
  };
  const lin = (c) => {
    const s = c / 255;
    return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  };
  const lum = (c) => 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2]);
  const ratio = (x, y) => {
    const [hi, lo] = [lum(x), lum(y)].sort((p, q) => q - p);
    return (hi + 0.05) / (lo + 0.05);
  };
  const blend = (fg, a, bg) => fg.map((v, i) => a * v + (1 - a) * bg[i]);
  const hex = (c) =>
    '#' + c.map((v) => Math.round(v).toString(16).padStart(2, '0')).join('');
  const rgbOf = (key) => [(key >> 16) & 255, (key >> 8) & 255, key & 255];
  const count = (x0, y0, x1, y1, into) => {
    x0 = Math.max(0, x0); y0 = Math.max(0, y0);
    x1 = Math.min(width, x1); y1 = Math.min(height, y1);
    if (x1 <= x0 || y1 <= y0) return;
    const data = ctx.getImageData(x0, y0, x1 - x0, y1 - y0).data;
    for (let i = 0; i < data.length; i += 4) {
      const key = (data[i] << 16) | (data[i + 1] << 8) | data[i + 2];
      into.set(key, (into.get(key) || 0) + 1);
    }
  };
  const text = [];
  for (const run of runs) {
    const fg = parse(run.color);
    const alpha = fg.a * run.alpha;
    const own = run.ownBg && parse(run.ownBg);
    const bgs = new Map();
    if (own && own.a >= 0.999) {
      bgs.set((own.rgb[0] << 16) | (own.rgb[1] << 8) | own.rgb[2], 1);
    } else {
      for (const [x, y, w, h] of run.rects) {
        const inset = w > 4 && h > 4 ? 1 : 0;
        count(Math.floor(x) + inset, Math.floor(y) + inset,
              Math.ceil(x + w) - inset, Math.ceil(y + h) - inset, bgs);
      }
    }
    if (!bgs.size) continue;
    const scored = [...bgs].map(([key, n]) => {
      const bg = rgbOf(key);
      return [ratio(blend(fg.rgb, alpha, bg), bg), n];
    }).sort((p, q) => p[0] - q[0]);
    const total = scored.reduce((s, p) => s + p[1], 0);
    let seen = 0, p05 = null, median = null;
    for (const [r, n] of scored) {
      seen += n;
      if (p05 === null && seen >= 0.05 * total) p05 = r;
      if (median === null && seen >= 0.5 * total) median = r;
    }
    const common = [...bgs].sort((p, q) => q[1] - p[1])[0][0];
    text.push({
      text: run.text, where: run.where, marker: run.marker,
      disabled: run.disabled, color: hex(fg.rgb), alpha,
      bg: hex(rgbOf(common)), median, p05,
    });
  }
  const clusters = (counts) => {
    const groups = new Map();
    for (const [key, n] of counts) {
      const c = rgbOf(key);
      const id = c.map((v) => Math.round(v / 12)).join(',');
      const s = groups.get(id) || [0, 0, 0, 0];
      s[0] += c[0] * n; s[1] += c[1] * n; s[2] += c[2] * n; s[3] += n;
      groups.set(id, s);
    }
    return [...groups.values()]
      .map((s) => [[s[0] / s[3], s[1] / s[3], s[2] / s[3]], s[3]]);
  };
  // count(), leaving out the pixels inside a line that is never a surface.
  const countSurface = (x0, y0, x1, y1, into) => {
    const lines = skip.filter(([sx, sy, sw, sh]) =>
      sx < x1 && sx + sw > x0 && sy < y1 && sy + sh > y0);
    if (!lines.length) return count(x0, y0, x1, y1, into);
    for (let py = Math.max(0, y0); py < Math.min(height, y1); py++) {
      for (let px = Math.max(0, x0); px < Math.min(width, x1); px++) {
        const inLine = lines.some(([sx, sy, sw, sh]) =>
          px + 1 > sx && px < sx + sw && py + 1 > sy && py < sy + sh);
        if (!inLine) count(px, py, px + 1, py + 1, into);
      }
    }
  };
  const measured = [];
  for (const mark of marks) {
    const [x, y, w, h] = mark.rect;
    const around = new Map();
    const x0 = Math.floor(x), x1 = Math.ceil(x + w);
    countSurface(x0, Math.floor(y) - 3, x1, Math.floor(y) - 1, around);
    countSurface(x0, Math.ceil(y + h) + 1, x1, Math.ceil(y + h) + 3, around);
    const groups = clusters(around);
    const total = groups.reduce((s, g) => s + g[1], 0);
    const pairs = [];
    for (const css of mark.colors) {
      const fg = parse(css);
      const alpha = fg.a * mark.alpha;
      for (const [bg, n] of groups) {
        if (n < 0.1 * total) continue;
        pairs.push({
          mark: hex(fg.rgb), alpha, surface: hex(bg), share: n / total,
          ratio: ratio(blend(fg.rgb, alpha, bg), bg),
        });
      }
    }
    if (!pairs.length) continue;
    const worst = Math.min(...pairs.map((p) => p.ratio));
    measured.push({sel: mark.sel, where: mark.where, worst, pairs});
  }
  return {text, marks: measured};
}
"""

COMPOSE_JS = r"""
async ({tiles, width, height}) => {
  const canvas = new OffscreenCanvas(width, height);
  const ctx = canvas.getContext('2d');
  for (const tile of tiles) {
    const bytes = Uint8Array.from(atob(tile.b64), (c) => c.charCodeAt(0));
    ctx.drawImage(await createImageBitmap(new Blob([bytes])), 0, tile.y);
  }
  const blob = await canvas.convertToBlob({type: 'image/png'});
  const bytes = new Uint8Array(await blob.arrayBuffer());
  let out = '';
  for (let i = 0; i < bytes.length; i += 0x8000) {
    out += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  }
  return btoa(out);
}
"""

FORCED_JS = r"""
({marks, text, selected}) => {
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    return el.checkVisibility() && r.width >= 1 && r.height >= 1;
  };
  const pick = (sels, describe) => sels.flatMap((sel) =>
    [...document.querySelectorAll(sel)].filter(visible).slice(0, 4)
      .map((el) => ({sel, ...describe(el, getComputedStyle(el))})));
  return {
    canvas: getComputedStyle(document.body).backgroundColor,
    marks: pick(marks, (el, cs) => ({
      color: el instanceof SVGElement ? cs.fill : cs.backgroundColor,
      outline: cs.outlineStyle === 'solid' && parseFloat(cs.outlineWidth) >= 1
        ? cs.outlineColor : null,
    })),
    text: pick(text, (el, cs) => ({color: cs.fill})),
    selected: pick(selected, (el, cs) => ({
      background: cs.backgroundColor, color: cs.color,
    })),
  };
}
"""

PRINT_JS = r"""
({backgrounds}) => {
  const missing = [];
  for (const sel of backgrounds) {
    const el = [...document.querySelectorAll(sel)].find((e) => e.checkVisibility());
    if (!el) continue;
    const cs = getComputedStyle(el);
    const adjust = cs.getPropertyValue('print-color-adjust')
      || cs.getPropertyValue('-webkit-print-color-adjust');
    if (adjust !== 'exact') missing.push(sel);
  }
  const hero = document.querySelector('.hero');
  const glow = hero ? getComputedStyle(hero, '::before').display : 'none';
  return {missing, glow};
}
"""


def _refuse(route: Route) -> None:
    route.abort()


def launch(playwright: Playwright) -> Browser:
    """Chrome if it is installed, else Playwright's own Chromium."""
    try:
        return playwright.chromium.launch(channel="chrome")
    except PlaywrightError:
        return playwright.chromium.launch()


def open_page(browser: Browser, url: str, **context: Any) -> Page:
    """Open ``url`` offline in a fresh context, as a reader who has scrolled
    the whole page sees it: motion reduced and every fade-in shown."""
    page = browser.new_context(
        device_scale_factor=1, reduced_motion="reduce", **context
    ).new_page()
    page.route(WEB, _refuse)
    page.goto(url)
    page.evaluate(
        "document.querySelectorAll('.fade-in').forEach(e => e.classList.add('visible'))"
    )
    return page


def open_details(page: Page) -> None:
    """Open the actor table, which starts closed, so its text is measured."""
    page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")


def emulate_print(page: Page) -> None:
    """Switch to the print styles and run the page's own print preparation."""
    page.emulate_media(media="print")
    page.evaluate("window.dispatchEvent(new Event('beforeprint'))")


def capture(
    page: Page, *, glyphs: bool = False, viewport_only: bool = False
) -> dict[str, Any]:
    """Screenshot the page in viewport tiles, with glyphs hidden unless
    ``glyphs``; ``viewport_only`` takes just the tile in view."""
    style = None if glyphs else page.add_style_tag(content=HIDE_GLYPHS)
    viewport = page.viewport_size
    assert viewport is not None
    view_height = viewport["height"]
    height = int(page.evaluate("document.documentElement.scrollHeight"))
    start = page.evaluate("scrollY")
    tiles: list[dict[str, Any]] = []
    y = start if viewport_only else 0
    while True:
        page.evaluate(f"window.scrollTo(0, {y})")
        top = round(page.evaluate("scrollY"))
        if tiles and top <= tiles[-1]["y"]:
            break  # the page can't scroll further
        shot = page.screenshot(animations="disabled")
        tiles.append({"y": top, "b64": base64.b64encode(shot).decode("ascii")})
        if viewport_only or top + view_height >= height:
            break
        y = top + view_height
    page.evaluate(f"window.scrollTo(0, {start})")
    if style is not None:
        style.evaluate("e => e.remove()")
    return {"tiles": tiles, "width": viewport["width"], "height": height}


def measure(
    page: Page, *, roots: list[str] | None = None, viewport_only: bool = False
) -> dict[str, Any]:
    """Measure every run of text, and the data marks unless ``roots`` limits
    the run to some elements, against the pixels the page draws."""
    found = page.evaluate(
        COLLECT_JS,
        {
            "roots": roots,
            "marks": [] if roots else list(DATA_MARKS),
            "lines": [] if roots else list(NOT_SURFACES),
        },
    )
    background = capture(page, viewport_only=viewport_only)
    return page.evaluate(MEASURE_JS, {**background, **found})


def shortfalls(view: str, measured: dict[str, Any]) -> list[str]:
    """Each run of text and each mark under its floor, once."""
    found: list[str] = []
    for run in measured["text"]:
        floor = MARK_FLOOR if run["marker"] else TEXT_FLOOR
        if not run["disabled"] and run["median"] < floor:
            found.append(
                f"{view}: text {run['color']} on {run['bg']} is {run['median']:.2f}:1, "
                f"under {floor:g}:1, at {run['where']} ({run['text']!r})"
            )
    for mark in measured["marks"]:
        if mark["worst"] < MARK_FLOOR:
            pair = min(mark["pairs"], key=lambda p: p["ratio"])
            found.append(
                f"{view}: mark {pair['mark']} on {pair['surface']} is "
                f"{pair['ratio']:.2f}:1, under {MARK_FLOOR:g}:1, at {mark['where']}"
            )
    return list(dict.fromkeys(found))


def print_gaps(page: Page) -> list[str]:
    """What a printout without background graphics would lose."""
    found = page.evaluate(PRINT_JS, {"backgrounds": list(PRINTED_BACKGROUNDS)})
    gaps = [
        f"print: {sel} is a background that drops out without background graphics"
        for sel in found["missing"]
    ]
    if found["glow"] != "none":
        gaps.append("print: the hero's ::before glow still prints over the title")
    return gaps


def _solid(css: str, under: str) -> str:
    """A computed CSS color as #rrggbb, blended over ``under`` by its alpha."""
    numbers = [float(n) for n in re.findall(r"[\d.]+", css)]
    alpha = numbers[3] if len(numbers) > 3 else 1.0
    base = [int(under[i : i + 2], 16) for i in (1, 3, 5)]
    channels = (
        round(alpha * value + (1 - alpha) * below)
        for value, below in zip(numbers[:3], base, strict=True)
    )
    return "#" + "".join(f"{channel:02x}" for channel in channels)


def forced_color_gaps(page: Page) -> list[str]:
    """What forced colors would hide: marks that blend into the system
    background, Q-chart text that doesn't read, and a selected control that
    looks like the others."""
    found = page.evaluate(
        FORCED_JS,
        {
            "marks": list(DATA_MARKS),
            "text": list(Q_CHART_TEXT),
            "selected": list(SELECTED_CONTROLS),
        },
    )
    canvas = _solid(found["canvas"], "#ffffff")
    gaps: list[str] = []
    for mark in found["marks"]:
        edges = [mark["color"], *([mark["outline"]] if mark["outline"] else [])]
        best = max(contrast_ratio(_solid(edge, canvas), canvas) for edge in edges)
        if best < MARK_FLOOR:
            gaps.append(
                f"forced colors: {mark['sel']} is {best:.2f}:1 on the system "
                f"background {canvas}"
            )
    for run in found["text"]:
        ratio = contrast_ratio(_solid(run["color"], canvas), canvas)
        if ratio < TEXT_FLOOR:
            gaps.append(
                f"forced colors: {run['sel']} text is {ratio:.2f}:1 on {canvas}"
            )
    for control in found["selected"]:
        fill = _solid(control["background"], canvas)
        if contrast_ratio(fill, canvas) < MARK_FLOOR:
            gaps.append(f"forced colors: {control['sel']} looks like the others")
        elif contrast_ratio(_solid(control["color"], fill), fill) < TEXT_FLOOR:
            gaps.append(f"forced colors: {control['sel']} text doesn't read")
    return list(dict.fromkeys(gaps))


def _save_screenshot(page: Page, path: Path) -> None:
    shot = capture(page, glyphs=True)
    path.write_bytes(base64.b64decode(page.evaluate(COMPOSE_JS, shot)))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Measure the report page's colors where the page draws them."
    )
    parser.add_argument("page", type=Path, help="the rendered presentation.html")
    parser.add_argument("out", type=Path, help="where to write audit.json and images")
    parser.add_argument(
        "--degenerate",
        type=Path,
        help="a page rendered with --allow-degenerate, to measure its banner",
    )
    args = parser.parse_args(argv)
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    url = args.page.resolve().as_uri()
    report: dict[str, Any] = {}
    problems: list[str] = []

    with sync_playwright() as playwright:
        browser = launch(playwright)
        for view, context in (
            ("desktop", {"viewport": DESKTOP}),
            # Not is_mobile: a mobile visual viewport can zoom, and then a
            # screenshot pixel is no longer a CSS pixel.
            ("phone", {"viewport": PHONE}),
            ("print", {"viewport": PRINT}),
        ):
            page = open_page(browser, url, **context)
            if view == "print":
                emulate_print(page)
                problems += print_gaps(page)
                for backgrounds in (False, True):
                    name = "on" if backgrounds else "off"
                    page.pdf(
                        path=str(out / f"print-backgrounds-{name}.pdf"),
                        format="Letter",
                        print_background=backgrounds,
                    )
            else:
                open_details(page)
            report[view] = measure(page)
            problems += shortfalls(view, report[view])
            _save_screenshot(page, out / f"{view}.png")
            if view == "desktop":
                for state, target in (
                    ("actor tooltip", "#actorRows .actor-row"),
                    ("Q tooltip", ".q-chart-dot"),
                ):
                    page.hover(target)
                    report[state] = measure(
                        page, roots=[".tooltip"], viewport_only=True
                    )
                    problems += shortfalls(state, report[state])
                    page.mouse.move(0, 0)
            page.context.close()

        for scheme in ("dark", "light"):
            page = open_page(
                browser,
                url,
                viewport=DESKTOP,
                forced_colors="active",
                color_scheme=scheme,
            )
            problems += forced_color_gaps(page)
            _save_screenshot(page, out / f"forced-{scheme}.png")
            page.context.close()

        if args.degenerate:
            page = open_page(
                browser, args.degenerate.resolve().as_uri(), viewport=DESKTOP
            )
            report["degenerate banner"] = measure(page, roots=[".degenerate-banner"])
            problems += shortfalls("degenerate banner", report["degenerate banner"])
            page.context.close()
        browser.close()

    report["problems"] = problems
    (out / "audit.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    for problem in problems:
        print(problem)
    print(f"{len(problems)} shortfall(s); measurements and screenshots in {out}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
