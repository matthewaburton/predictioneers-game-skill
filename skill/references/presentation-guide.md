# Presentation Guide — Interactive BDM Analysis Output

## Table of Contents
1. Design Philosophy
2. Structure (Five Acts)
3. Interactive Elements
4. Styling and Theme
5. Data Integration
6. Customization Notes
7. Trust Layer
8. Checking a Render

## 1. Design Philosophy

The presentation is a **data journalism piece** — not a dashboard, not an academic paper, not a slide deck. It guides the reader through a complex analysis with a clear narrative thread, using interactivity to make abstract concepts concrete rather than to impress.

**Core principles:**
- Narrative first, data second. Every visualization exists to support a point in the story.
- Interactivity should aid discovery, not distract from it. The right amount of interactivity helps the viewer interpret information; too much becomes a toy.
- Trust the reader. Don't dumb down the analysis, but do provide context for technical concepts.
- Intellectual honesty is part of the design. Caveats, sourcing, and uncertainty indicators are first-class design elements, not afterthoughts.

**Reference points for tone:** The Pudding, Reuters Graphics, NYT Upshot, FiveThirtyEight. Authoritative without being academic. Visual without being flashy.

## 2. Structure (Five Acts)

### The hero — the model's answer first
Under the title, the page leads with where the model lands on the resolution date: the share of the ensemble's runs (`model.json` `ensemble`) that land in each band (`forecast.bands`): settled there, or kept moving inside it, with the two benchmarks and then the analyst's range and confidence directly beneath, and a link to the prediction box. The point forecast is not the headline, because it can sit in a band that holds a minority of runs. When more than half the runs move between bands under every reading shown (`UNSETTLED_LEAD_SHARE` in `generate_presentation.py`), the bargaining rounds give no answer, and a block above the shares (`#heroLead`) leads with the starting median instead: a "Without the bargaining rounds" headline naming its band, the share of runs that never settle, the starting median's point and its share of the draws, and the evidence sentence. SKILL.md Step 7 has the agent lead the same way.

**Elements:**
- One row per band: its range and label, a tag on the band of the forecast the page leads with (the point forecast, or the starting median when `#heroLead` shows), and one bar per reading of the open tie rule, each with its share printed beside it (`<1%` and `>99%` at the ends, so a sliver never reads as zero or a near-certainty as certain)
- One bar per band when the two readings put every run in the same band (always at Q = 1, and at every Q since engine 0.10.0, whose utilities make the readings agree); two, with a legend, when they don't, which only a `model.json` from an earlier engine can show
- A "Moves between bands" row when any run's median keeps crossing a band edge after the last round (`ensemble.between_bands`)
- A sentence under the title saying how many runs there were, that each draws every estimate on its own, and that an error shared across a whole camp is not in the shares
- A line under the bars (`#heroBenchmarks`) giving the two benchmarks, what the inputs say without the bargaining rounds: the starting median and the weighted mean of the starting positions, each with its band (only the weighted mean when `#heroLead` already gives the starting median)

**Design notes:**
- The bars are meters on a fixed 0-100% track, not a stacked bar: each share reads against the same scale, and the readings are compared band by band
- Bars are 10px, square at the baseline with a 4px rounded data end; the figure beside each bar is in a text color, never the series color
- Screen readers get each bar's reading as visually hidden text, so the legend isn't the only key

### Act I — The Situation
Context-setting. What happened, where things stand, why it matters. Keep it tight — the reader is here for the analysis, not a comprehensive history.

**Elements:**
- Brief narrative paragraphs (3-4 max)
- Key facts grid (exactly 6 cards, 3 x 2, with big numbers and sourcing)
- No interactivity needed — this is the setup

**Important:** Source your numbers. If a figure comes from an NGO estimate vs. an official count, say so. If figures are disputed, note the dispute.

### Act II — The Framework
Explain the BDM model in accessible terms. This earns the reader's trust that the analysis is structured, not speculative.

**Elements:**
- 2-3 paragraphs explaining the approach
- Three-card grid explaining Position, Capability, Salience
- The master question in a callout box
- The bands, listed under `framework.spectrum_explanation` from `model.json` `forecast.bands`: each band's range, label and the description of what an observer would see on the resolution date, with a note that a value on an edge counts in the upper band. The content file doesn't repeat them
- A paragraph noting that parameters are estimates, not measurements

### Act III — The Actors
The first major interactive element. All actors on the spectrum.

**Elements:**
- Spectrum track with labeled endpoints (0 and 100)
- Actor rows: name, position dot on track, dot sized by effective influence
- Tap/hover tooltip showing all three parameters plus rationale text
- Weighted mean display below the spectrum, labeled as the benchmark before bargaining
- An "Actor estimates and rationales" table in a `<details>` below it: every actor's position, capability, salience, share of effective power and rationale, rendered server-side. It is the text alternative to the tooltips for keyboard and screen-reader users, it works without JavaScript, and it opens automatically for printing, so the rationales reach the PDF. The dot rows above it are marked `aria-hidden` because the table carries the same data.

**Design notes:**
- Sort actors by position (lowest to highest) for visual clarity
- Give each actor a distinct color that stands out at 3:1 from both the dark page and white paper (see the palette section); hue can group actors into camps, because every dot and bar is labelled with its actor's name
- Dot size should range from ~8px (lowest influence) to ~20px (highest)
- The tooltip and the table must contain the rationale — this is where analytical credibility lives
- Dots are positioned with `position: absolute; top: 50%; transform: translate(-50%, -50%)`. **Critical:** hover states that add `scale()` must preserve the centering translate or the dot will visually drop below the line. Always combine them: `transform: translate(-50%, -50%) scale(1.4)` — never `transform: scale(1.4)` alone.

### Act IV — The Dynamics
The "aha moment." Animated convergence across rounds.

**Elements:**
- Round control buttons (Initial, R1-R8, Play)
- The same spectrum visualization from Act III, but positions update per round. These rows are the only place each round's positions appear, so each is a focusable button labelled with the actor's name and that round's position; Enter or Space pins its tooltip. (Act III's rows stay hidden from screen readers, because its actor table holds the same facts.)
- Median/Condorcet outcome display that updates with each round
- Callout box with the key finding
- Explanatory text about why positions moved the way they did
- A note about model precision (the number is directional, not exact)

**Design notes:**
- Play animation should step through rounds at ~750ms intervals
- Position transitions should use cubic-bezier easing for smooth movement
- The Play button should disable during playback and re-enable after

### Act V — The Scenarios and Prediction
Sensitivity analysis as "what if" questions, followed by the synthesis.

**Elements:**
- Scenario tab bar (Baseline + 3-5 scenarios)
- Description card that updates per scenario (title + premise)
- Predicted outcome display (number + fill bar)
- Actor comparison bars showing final positions per scenario
- Q-sensitivity microchart (when `q_sensitivity` is populated)
- Prediction box (`id="forecast"`, the hero's link target), opening with the band shares again, the sentence on how the runs were drawn, and notes: the point forecast and its band's share (or, when most runs never settle, `#pointUnsettledNote`: that the page leads with the starting median, and where the baseline run stopped and how far it swings), why the readings differ (when they do), what a run that moves between bands means, any degeneracy warnings by count, what the shares leave out (an error shared across a camp), and that they are not calibrated probabilities
- Under the heading "Without the bargaining rounds" (`#benchmarks`), a table of each band's share for the model and for the two benchmarks from the same runs, the benchmarks' points and bands, and a note (`#roundsMovedNote`) on whether the rounds carry the point forecast out of the starting median's band; when they do, it calls that move the least-tested part of the result and links to the provenance, and when most runs never settle it says the starting median is the answer the page leads with. Links in these notes use the gold of the hero's links. The table is text only, so it adds no data marks to the palette; a `model.json` from before 0.10.0 has no benchmark shares, and the page then gives the points without it
- Range, plain-language outcomes, and caveats
- Model cautions (total convergence, near agreement, an unstable or knife-edge median, dependence on the tie rule) in the prediction box and on the scenario card, when the engine raised them
- Analyst Confidence meter: the analyst's subjective probability that the outcome falls in the range, never labeled as the model's, with the share of runs that land inside the range printed beneath it (settled inside, or kept moving inside it), one share per reading only when the two differ. The readings can agree on every band and still differ on a range narrower than a band, so this compares the range shares, not the bands
- Bottom line callout

**Design notes:**
- Scenario tabs should use flexbox with vertical centering
- The prediction range number should use `white-space: nowrap` and `flex-shrink: 0`
- Confidence meter: simple horizontal bar with percentage label

**Q-sensitivity microchart.** When the engine's `run_q_sensitivity()` produced rows, the page renders a hand-rolled inline SVG scatter plotting final median position (y, 0-100) against status-quo probability (x, 0-1). Sweep points render as small `--accent-gold-dim` dots; the baseline Q (the one used for the main forecast) renders as a larger `--accent-gold` dot with a "BASELINE Q = X.XX" leader label above. The analyst's predicted range (`prediction.range_low` / `prediction.range_high`) overlays as a faint horizontal band -- same visual idiom as `.prediction-axis-band` and `.scenario-bar-band` elsewhere on the page -- so a reader sees at a glance whether alternate Q values would have landed inside or outside the predicted range. Dots reuse the page's single `.tooltip` div: hover shows Q / median / weighted mean; click pins. Tooltip mode is toggled via a `data-mode` attribute on the tooltip div, with CSS hiding the actor-specific slots in Q mode and vice versa. Convergence info (round number, ever-moved) appears in the tooltip's rationale slot, not as separate chart annotations -- the chart stays visually clean. The SVG's viewBox is set to its rendered width (and redrawn on resize), so one SVG unit is one CSS pixel and the labels stay legible on a phone. A visually hidden table of the same values (`#qChartTable`), linked with `aria-describedby`, is the chart's text alternative. When a neighbor's run is degenerate or its median doesn't settle, a visible caption under the chart (`#qChartFlags`) names that Q and why, and the table's last column repeats it; the neighbor's other cautions apply to the baseline too and are shown there.

## 3. Interactive Elements

Four interactive elements; more would distract.

1. **Actor tooltips** (Acts III and IV) — hover reveals detail; **click pins** the tooltip (in Act IV, so does Enter or Space on a focused row) so it stays open while the reader inspects rationale text. Click outside, press Escape, or use the X to dismiss. A hidden tooltip has `visibility: hidden`, so its close button is never an invisible tab stop. The pin survives round-stepper clicks (the tooltip persists while positions update underneath).
2. **Round stepper** (Act IV) — manual stepping + auto-play.
3. **Scenario tabs** (Act V) — toggle between scenarios. Tab switch also swaps the inline scenario caveat block (if the analyst authored one for that scenario).
4. **Citation copy** (Provenance footer) — copies the citation block; uses the async clipboard API with a `document.execCommand('copy')` fallback for `file://` origins where the clipboard API is rejected.

**Accessibility.** The acts sit inside a `<main>` landmark. Round buttons carry an `aria-label` ("Round 3") and `aria-pressed`; scenario tabs carry `aria-pressed`. One visually hidden `aria-live="polite"` line per control announces the new state after a reader's own action ("Round 3: median 54.2"; the scenario and its predicted outcome); auto-play announces only where it stops. Every text token passes WCAG AA (4.5:1) on every background, which `tests/test_generate_presentation.py` checks, and `prefers-reduced-motion` turns off the fade-ups, transitions, smooth scrolling and the pulsing scroll arrow.

JavaScript is required to render the interactive sections (actor rows, dynamics stepper, scenario comparison, Q-sensitivity chart). When JS is unavailable, the template shows a `<noscript>` notice instead of leaving the panels blank. All server-rendered prose stays readable without JS: the fade-in animation is opt-in through a `js` class that a `<head>` script adds, and that script removes the class again if any later script error fires, so a broken script cannot leave the text at opacity 0. The provenance footer and citation block also render server-side — only the Copy button is JS-dependent.

## 4. Styling and Theme

**Dark theme** is the default. It feels serious, it makes data visualizations pop, and it matches the tone of geopolitical/strategic analysis.

**Fonts:**
- Display/headlines: Playfair Display (serif) — authoritative, editorial
- Body text: Source Sans 3 (sans-serif) — clean, readable at length
- Monospace (labels, data): JetBrains Mono — crisp, technical

**Color palette:**
```css
--bg-deep: #08090d;         /* Page background */
--bg-section: #0d0f15;      /* Section background */
--bg-card: #13161f;          /* Card/panel background */
--text-primary: #e8e5de;    /* Headlines, key text */
--text-secondary: #9a9690;  /* Body text */
--text-muted: #8a877f;      /* Labels; prose uses --text-secondary */
--accent-gold: #c9a84c;     /* Key data, callout borders, active states */
--accent-gold-dim: #8a6f32; /* Dimmer accent: rules, borders, list markers, Q-sweep dots */
--accent-gold-glow: rgba(201,168,76,0.15);  /* Hover/active fills */
--accent-gold-band: rgba(201,168,76,0.20);  /* Prediction-band overlay */
--border-subtle: #1c2030;   /* Dividers */
--border-medium: #252a3a;   /* Card borders, track bases */
```

The palette is deliberately monochromatic — gold on near-black with neutral mid-tones. There is no `--safe` (green) or `--danger` (red); the page must not editorialize about outcome direction through CSS. The model doesn't say which end of the spectrum is "safer."

**Contrast.** Two minimums apply everywhere, measured where a color is drawn, with translucent colors blended onto each surface first: 4.5:1 for all text, and 3:1 for what must be seen without being read (data marks, legend swatches, focus rings, the selected-state indicator, list markers). Tracks, axes, gridlines and control borders recede and are exempt, as is pure decoration. The tightest text on screen is `--text-muted` on a card, at about 5:1.

**Band-share colors.** The two readings of the open tie rule get the page's only two series colors: magenta `#e24d8b` for the engine's reading and blue `#338ced` for the strict one. Since engine 0.10.0 the readings agree, so pages show the magenta bars alone; the blue appears only for a `model.json` from an earlier engine. They name a modeling choice, not an outcome direction, so they don't break the rule above. They have the same lightness, so neither bar looks heavier, and magenta sits well clear of the gold accent (an amber engine bar would read as the page's emphasis, and so as the answer). A palette validator (lightness band, chroma floor, separation under the common color-vision deficiencies, 3:1 against the surface) passes them on the card `#13161f` and on white paper, with the same values, and every bar prints its share beside it.

**Actor colors.** Each actor's color is drawn as a dot and a bar on the dark page and, in print, on white paper, so it must stand out at 3:1 from both `#08090d` and `#ffffff`: a relative luminance between about 0.11 and 0.30. Most mid-tone colors pass; very dark ones (navy, maroon) vanish on screen and very light ones (pastels, pale yellow) vanish on paper. The renderer prints a `NOTE:` for each color outside that range, with a same-hue color that passes; notes never block and never appear on the page, and colors are not part of the model's fingerprint, so changing one in the spec or in `model.json` changes no number. Hue may group actors into camps (shades of one hue for one side): every dot and bar carries its actor's name, so color never identifies an actor alone. Give each color as a 6-digit hex string (`#rrggbb`): the dot glow appends a two-digit alpha suffix, so `add_actor()` and the renderer reject shorthand, 8-digit and named colors.

**Typography scale:**
- Hero title: clamp(38px, 6vw, 64px)
- Section headers (h2): 34px
- Subheaders (h3): 22px
- Lead paragraphs: 19px
- Body: 17px
- Monospace labels: 10-12px

**Layout:**
- Max content width: 840px, centered
- Section padding: 96px vertical
- Scroll-triggered fade-in animations (IntersectionObserver, threshold 0.1), scoped to `.js .fade-in` so the text is visible by default
- Subtle noise texture overlay on body (SVG filter, opacity 0.025)

## 5. Data Integration

The presentation is a single HTML file. All data is embedded as JavaScript objects — no external API calls, no dependencies beyond Google Fonts CDN. The font stylesheet loads without blocking first paint (`media="print"` swapped to `all` on load, with a `<noscript>` fallback), so the page renders immediately whether the font host is unreachable or hangs; text uses the generic `serif`, `sans-serif`, or `monospace` family that ends each `font-family` stack until the fonts arrive, or for good if they never do. Embedded data is serialized with `<`, `>` and `&` escaped as `\u003c`, `\u003e` and `\u0026`, so no string in `model.json` can close the `<script>` element, and the page builds actor rows with DOM text nodes rather than `innerHTML`.

**Required data objects:**

```javascript
// Actor definitions
const actors = [
  { name: "...", pos: 75, cap: 87, sal: 80,
    color: "#4a7fb5", rationale: "..." },
  // ...
];

// Position histories from iterative model (rounds 0-8)
const positionHistory = {
  "Actor Name": [75.0, 73.2, 68.7, ...],  // 9 values (initial + 8 rounds)
  // ...
};

// Median/Condorcet outcomes per round (the BdM forecast)
const medianPositions = [44.8, 42.5, 40.0, ...];  // 9 values


// Scenario data
const scenarioData = {
  baseline: {
    title: "Baseline Model",
    desc: "...",
    prediction: 52.0,  // Median/Condorcet outcome — the forecast
    median: 52.0,
    mean: 29.6,        // Final weighted mean — a diagnostic
    actors: { "Actor Name": 52.6, ... }  // Final positions
  },
  scenario_key: { ... },
  // ...
};
```

The band shares in the hero and the prediction box, the benchmark line and table, the Act II band list and the forecast record are rendered on the server from `model.json` `forecast` and `ensemble`, not built by script, so they show without JavaScript and in print.

## 6. Customization Notes

**Adapting for different topics:**

The template is designed to be topic-agnostic. When generating for a new analysis:

- Update the hero title and subtitle
- Update the eyebrow text and date
- Rewrite Act I (Situation) entirely for the new topic
- The master question in Act II changes
- Actor data, colors, and rationales change
- Scenario names, descriptions, and data change
- Prediction text changes entirely
- Attribution line updates

**What stays constant:**
- The five-act structure
- The visual design system (colors, fonts, layout)
- The interactive mechanics (tooltips, round stepper, scenario tabs)
- The callout box and fact-card components
- The weighted mean display component
- The footer structure

**Responsive considerations:**
- Actor name labels compress on mobile (100px vs 160px)
- Influence percentage column hides on mobile
- Scenario tabs stack vertically on mobile
- Prediction range stacks vertically on mobile
- The actor table and the benchmark table tighten their cells and wrap names on mobile, so neither pushes the page wider than the screen; `tests/test_page_smoke.py` checks the page fits 375px
- Test on 375px viewport width minimum

## 7. Trust Layer

Trust-layer features compensate for the absence of an institutional byline. They are first-class design elements, not afterthoughts. Each has a specific job:

**Inline caveats** (`.inline-caveat`) — short italic blocks with a gold left rule, rendered next to the claim they qualify. Two slots:

- `dynamics_section.key_finding_caveat` — below the Key Finding callout in Act IV. Describes what would have to change for the finding to break (legitimacy collapse, capability shock, etc.).
- `scenarios_section.scenario_caveats` (per scenario) — below each scenario card in Act V. Swaps with the active tab.

The terminal `prediction.caveats` list remains as the consolidated reference index, not the primary surface.

**Prediction band** — a translucent gold band drawn behind the prediction marker on (a) the scenario outcome bar in Act V and (b) a mini-axis under the prediction range number in the prediction box. Driven by `prediction.range_low` and `prediction.range_high` (both required, numeric, in `[0, 100]`). For a point estimate, set them equal — the band collapses to a thin marker. Honest uncertainty is communicated visually, not just as a confidence percentage. The mini-axis also draws the model's final median as a thin vertical tick and, when the engine raised `UNSTABLE_MEDIAN`, a bar for the span that more rounds move it across, with a key underneath. A reader can then see whether the analyst's band covers what the model says.

**Model cautions** (`.model-cautions`) — a dashed gold box listing the engine's non-blocking cautions in reader language: one in the prediction box for the baseline, and one under the scenario card that swaps with the active tab. The text is built from `median_stability`, `median_pivot` and `tie_rule_check` (and, for the two convergence cautions, which have no structured field, from the engine's caution codes), not from the engine's caution strings, which address the analyst. It is set with `textContent` or `|e`, because it names actors.

**Degenerate-run banner** (`.degenerate-banner`) — shown only when the page was rendered despite degeneracy warnings (`--allow-degenerate`): once in the hero and once at the top of the prediction box, listing each warning. It never fades in, so it shows without JavaScript and in print. It is gold, not red, because the palette has no alarm colors; it says it is a warning by shape instead, with a warning sign drawn in the text color before its label and a frame heavier than any callout's (a 6px left edge), which also show in print, in forced colors and to every kind of color vision. The citation gains a seventh line, `DEGENERATE RUN: …`, so the warning survives a copy and paste.

**Provenance footer** (`<section id="provenance">`) — three short paragraphs, a citation `<pre>`, a Copy button, a paragraph on the band shares and the forecast record, and two downloads: the raw model and the record. It sits after Act V and before the optional `<footer>`. The second paragraph is fixed text: this reconstruction has no published out-of-sample validation, so the result is a structured analysis, not a calibrated probability. It also reports, in one qualified sentence, the unpublished EU backtest in which the bargaining rounds didn't improve on the starting median, and says that is why the two benchmarks sit beside the model's answer. The third, also fixed, says the tool is an unofficial reconstruction, not affiliated with or endorsed by Bueno de Mesquita, his firms or the book's publisher. The citation block is six lines of plain text, suitable for pasting into a document or message:

1. Title
2. Attribution
3. Skill version (resolved from package metadata or stamped at build) and the methodology label (Scholz, Calbert & Smith (2011) BDM reconstruction, with Bueno de Mesquita's 1985 no-challenge utilities)
4. Status-quo Q and scope (N actors / N rounds / N scenarios)
5. The ensemble: its run count, its seed and the first 12 hex digits of `input_fingerprint`, which changes whenever an input, a range, a setting or a band edge does
6. Run timestamp (`model.generated_at`; falls back to "not recorded" for older JSONs)

The `Download model.json` link is encoded as a `data:application/json;base64,…` URI, so the model data travels inside the single HTML file. It holds the actor inputs, Q, issue bounds and each scenario's `changes`, which is everything needed to re-run the baseline and every scenario; the blurb says so, and it also says the prose is the analyst's reading of the run, because prose is written by hand and is not checked against the numbers. The Copy button uses the clipboard API with a `file://`-safe fallback.

**Forecast record** — a second download, `forecast_record.json`, encoded the same way: the same file the renderer writes next to the page. It holds the title, the question, the resolution date, each band with the model's share under both readings and the two benchmarks' shares (`benchmark_share`), the benchmarks' points and bands (`benchmarks`), the share that moves between bands (`between_bands`), the point forecast, which forecast the page led with (`report_leads_with`: `model`, or `starting_median` when most runs never settle), the analyst's range and confidence with the model's share inside that range, the provenance (skill and engine versions, the fingerprint, when the model ran and when the page was rendered), an empty `outcome` (the date observed, the band, the position, notes) and `how_to_score`, which explains the Brier score over the bands for the model and the benchmarks alike. It is record format 2; format 1, before 0.10.0, had no benchmarks. A blurb above the links says the shares reproduce from the seed and asks the reader to keep the record and score the forecast after the resolution date.

**Print stylesheet** — `@media print` switches to white background and a system serif (Georgia) so the analysis archives cleanly to PDF. A `<div class="print-note">` at the top of the body shows skill version + timestamp inline. The `beforeprint` event walks every `.fade-in` element and adds `.visible` so content below the fold (which the IntersectionObserver would otherwise leave hidden) prints correctly. The print view captures whatever round/scenario is currently displayed on screen — the reader selects the view, then prints. The Copy button, round buttons, scenario tabs, tooltip, and noise overlay are all hidden in print. The print block redefines the text and gold tokens (`--text-primary: #111111`, `--text-secondary: #333333`, `--text-muted: #555555`, and `--accent-gold` and `--accent-gold-dim` both `#806527`, 5.5:1 on white, with `--accent-gold-band` its translucent fill) so every token-colored element reads on white, and its rules use those tokens rather than literal colors. It keeps cards and boxes whole (`break-inside: avoid`) while letting long sections flow across pages. Every data mark and track is a CSS background, which browsers drop from a printout unless the reader turns on background graphics, so each sets `print-color-adjust: exact` and prints either way; the hero's glow, which is positioned and so paints over the title, is hidden in print, and the actor dots lose their glow.

**Forced colors** — in Windows high contrast (`@media (forced-colors: active)`) the system swaps in its own few colors and paints every background in its page color, which would erase every bar and dot. Marks that show one series (the mean and median bars, the scenario bar, the confidence bar, the prediction tick and spread) take `CanvasText`; marks whose color tells actors or tie readings apart (actor dots and bars, band shares and their swatches) keep their colors with `forced-color-adjust: none` and a 1px `CanvasText` outline, so they show on any system background; tracks recede in `GrayText`; the selected round and scenario take `Highlight` and `HighlightText`, since their gold border and fill would otherwise be flattened to look like the others. The Q chart is SVG, which the system leaves alone, so its text, axes and dots get system colors in the same block.

## 8. Checking a Render

A headless browser check an agent can run (Playwright with Chromium):

- **Emulate reduced motion** (`reduced_motion="reduce"` on the page or context). The hero and the `.fade-in` blocks animate in, so a screenshot taken straight after load can show them blank; with reduced motion they are visible at once.
- **Block font requests when offline** (`page.route("**/fonts.g*/**", lambda route: route.abort())`). The page falls back to system fonts.
- **Count what the scripts build:** one `.round-btn` per round plus round 0, and the Play button, which is a `.round-btn.play-btn` too (`.round-btn:not(.play-btn)` selects the rounds alone); one `.scenario-tab` per scenario in `model.json`; one row per actor in `#actorRows` and in `#dynamicsRows`. Zero of any of them means the page's script failed.
- **Listen for errors** (`page.on("pageerror", ...)` and console errors) while clicking a round button and a scenario tab. A blocked font request logs `Failed to load resource`; ignore that one.
- **Check print** (`page.emulate_media(media="print")`): the hero title and every section are visible.
- **Check forced colors** (`forced_colors="active"` on the context): the actor dots, the bars and the band shares still show. Take viewport screenshots there: Playwright's `full_page` screenshot drops the forced-colors emulation and shows the normal colors.
- **Find the provenance and the downloads:** the citation footer is `section#provenance`, and the downloads are `a.download-link[download="model.json"]` and `a.download-link[download="forecast_record.json"]`, whose `href`s are base64 `data:` URLs that decode to the `model.json` the page was built from and to the forecast record written beside it.
- **Check the hero:** `.hero-forecast` holds one `.band-row` per band in `forecast.bands` (plus one for runs that move between bands, if any), and each share matches `ensemble.band_shares`. When more than half the runs move between bands, `#heroLead` comes first and names the starting median's band.
