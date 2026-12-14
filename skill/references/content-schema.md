# Content Schema Reference

This document describes the YAML/JSON schema expected by `scripts/generate_presentation.py`.

The generator consumes two files:

1. **Model JSON** — produced by `BDMModel.export_model(all_results)`. Contains the numerical results (actors, parameters, position history, median/Condorcet trajectory, scenarios, the weighted mean by round, Q rationale, convergence diagnostics, polarization index, and optional Q sensitivity rows, each with its own warnings, cautions and median stability). Each scenario entry also records its parameter `changes` and its `median_positions` trajectory, and `engine_version` records the skill version at export, so the file holds everything needed to re-run the baseline and every scenario. The baseline and every scenario also carry five run diagnostics, all required: `degeneracy_warnings` (block rendering), `cautions` (shown on the page, never block), and the `median_stability`, `median_pivot` and `tie_rule_check` measurements behind the cautions (`references/methodology.md` section 7). It also carries `forecast` (the resolution date and the bands from the spec), `ensemble` (the share of model runs, each drawing every input from its range, that settle in each band, under both readings of the open tie rule, and where the same draws' two benchmarks land: the starting median and the starting weighted mean, which skip the bargaining rounds) and `input_fingerprint`; the page leads with the ensemble's band shares and sets the benchmarks beside them. A file exported before 0.10.0 has no benchmark shares; the page then gives the benchmarks' points without their table. A file exported before 0.8.0 lacks the forecast and the ensemble and must be re-exported from a spec that has them (SKILL.md Steps 1 to 4).
2. **Content YAML** — written by Claude after the analysis is complete. Contains all human-written prose, fact cards, and narrative framing.

The renderer also writes `forecast_record.json` next to the page (`--record PATH` puts it elsewhere): the question, the date, the bands with the model's and the two benchmarks' shares, the benchmarks' points, which forecast the page led with, the analyst's range and confidence, the provenance, and an empty `outcome` to fill in after the resolution date and score the model and the benchmarks alike (record format 2). The page offers the same file as a download. Nothing in the content file sets it beyond `metadata.title`, `framework.master_question` and the `prediction` range and confidence.

The split is intentional. The model is mechanical and deterministic; the content is editorial. Keeping them separate keeps prose out of the math, but it does not keep prose current: the prediction range, items and bottom line, round narratives, key finding, and scenario descriptions and caveats usually quote model numbers. **After every re-run, re-check every number the prose quotes.** The renderer warns, without failing, when `prediction.range_low`–`range_high` excludes the model's final median; it cannot check numbers inside prose.

## Validation

The renderer validates both files before anything else, including the degeneracy check, and exits with code 20 if either fails. It lists every problem at once, with a dotted path such as `prediction.caveats` or `situation.fact_cards[2]`, so one pass fixes them all.

- Every section and field below is **required** unless it is marked *Optional*. An optional field left empty in YAML (for example `tab_labels:` with nothing under it) loads as null and counts as absent.
- Text fields must be strings. Quote values that YAML would read as a number, date or boolean (`range: "50"`, `date: "2026-04-30"`).
- List fields (`paragraphs`, `items`, `caveats`, `closing_paragraphs`, `round_narratives`) must be YAML lists of strings, one `- ` item per entry. A block of text (`caveats: |`) is rejected.
- Keys in `scenarios_section.tab_labels`, `descriptions` and `scenario_caveats` must be scenario keys from the model JSON. A key that matches none is rejected, with a suggestion when it looks like a typo or a tab label, because a stale key usually means stale prose.
- A key the schema doesn't define is ignored, so the renderer prints a warning naming it, with the likely intended key, and still renders. Read the warnings: a misspelled optional key (`scenario_caveat` for `scenario_caveats`) otherwise drops that content from the page without an error.

`model.json` is checked the same way, against the shape `export_model()` writes. Re-export it rather than editing it by hand.

---

## Top-level structure

```yaml
metadata:           # Title, attribution, eyebrow text
spectrum:           # Endpoint labels for the 0-100 axis
situation:          # Act I: context-setting prose + fact cards
framework:          # Act II: BDM explanation + master question
actors_section:     # Act III: intro paragraph for the actor spectrum
dynamics_section:   # Act IV: round narratives + key finding
scenarios_section:  # Act V: intro + scenario tab labels
prediction:         # Act V: prediction box, confidence, bottom line, caveats
```

---

## `metadata` (required)

```yaml
metadata:
  title: "The Predictioneer's Election"
  title_html: "The <em>Predictioneer's</em><br>Election"  # Allows inline HTML for italics, line breaks
  subtitle: "One- or two-sentence description of what this piece does."
  eyebrow: "Game Theory Analysis"           # Small text above the title
  date: "April 30, 2026"                    # Optional — appended to eyebrow if present
  meta_line: "12 Actors · 8 Rounds · 5 Scenarios · As of April 30, 2026"
  attribution: "Analysis by [Name] with Claude (Anthropic) · April 30, 2026"
  footer_note: |                            # Optional — empty by default
    Editorial closing remark (acknowledgments, dedication, source quote).
```

**Notes:**
- `title_html` is the rendered title. Use `<em>` for italicized words (renders in gold) and `<br>` for line breaks. The plain-text `title` is used for the HTML `<title>` tag.
- `meta_line` appears below the subtitle in monospace. Use ` · ` (space-dot-space) as separator.
- `footer_note` is optional and now has no default. The provenance footer (version, methodology constant, timestamp, citation block, model.json download) carries the trust-signal work that used to live in `footer_note`. Use the field only for editorial closing remarks (signoff, dedication, etc.).

---

## `spectrum` (required)

```yaml
spectrum:
  low_label: "Elections held &amp;<br>results seated normally"  # Above the spectrum, left side
  high_label: "Federal interference<br>alters results"          # Above the spectrum, right side
  low_short: "full democratic integrity"                        # Used in scenario bar caption
  high_short: "full federal control"                            # Used in scenario bar caption
```

**Notes:**
- Use `&amp;` for ampersands; the template does not auto-escape.
- `low_short` and `high_short` are short phrases plugged into "0 = X, 100 = Y" in Act V.

---

## `situation` (required)

```yaml
situation:
  heading: "The Situation"   # Section heading; required, with no default (usually "The Situation")
  paragraphs:
    - "First paragraph (rendered as .lead — larger and lighter)."
    - "Second paragraph."
    - "Third paragraph."
  fact_cards:                # Exactly 6 cards renders cleanly in 3x2 grid (or 2x3 on mobile)
    - number: "30"
      label: "States Sued by DOJ"
      description: "Full sentence explaining the figure."
    # ... (5 more)
```

**Notes:**
- The first paragraph is automatically styled as a `.lead` (larger, brighter).
- `fact_cards`: aim for exactly 6 cards. Fewer is fine but looks sparse; more breaks the grid.
- `number` can be a digit, fraction (`"⅓"`), or short phrase (`"17pp"`, `"9,000+"`). A bare YAML number (`number: 30`) also works. Every card needs `number`, `label` and `description`.

---

## `framework` (required)

```yaml
framework:
  paragraphs:
    - "What BDM is and why use it."
    - "Why it's appropriate for this question."
  master_question: "Where will X stand on the 0-100 scale on 2027-06-30?"   # Gold callout box; positional and dated (SKILL.md Step 1)
  spectrum_explanation: |
    The spectrum runs from <strong style="color:var(--text-primary)">0</strong> — ...
    to <strong style="color:var(--text-primary)">100</strong> — ...
  disclaimer: |
    All parameter estimates are informed analytical judgments, not measurements...
```

**Notes:**
- The three framework cards (Position, Capability, Salience) are hardcoded in the template — they're always the same.
- `spectrum_explanation` should describe both endpoints concretely, what the middle ground looks like, and how to read the outcome on the resolution date. Don't list the bands: the page lists them under this paragraph, with each band's label and description from the spec (`model.json` `forecast.bands`), so a list here would repeat them and drift from them when the spec changes. The field renders inside a paragraph, so use `<br>` rather than block elements.
- `disclaimer` appears in muted italic text after the spectrum explanation. Always include it.

---

## `actors_section` (required)

```yaml
actors_section:
  intro: "One paragraph introducing the cast of actors and how to read the spectrum."
```

**Notes:**
- The actor rows themselves are populated from the model JSON.
- Actor colors must be 6-digit hex strings (`#rrggbb`). `add_actor()` rejects other forms, and the renderer exits with code 20 if a hand-edited `model.json` carries one, because the template appends an alpha suffix to build each dot's glow. A color that doesn't stand out at 3:1 from both the dark page and white paper gets a `NOTE:` from the renderer with a same-hue color that does (`presentation-guide.md`, "Actor colors"); notes never block.
- Mention that dot size reflects effective influence and that hover/tap reveals detail; the page adds a table of every actor's estimates and rationale below the rows, so readers who can't hover still see them.
- Do not duplicate Q, convergence, or polarization numbers here; those are read from the model JSON.

---

## `dynamics_section` (required)

```yaml
dynamics_section:
  intro: "One paragraph explaining what the round stepper shows."
  round_narratives:                       # Optional — defaults to generic text per round
    - "Round 0 narrative (initial positions)."
    - "Round 1 narrative."
    # ... must have exactly one entry per round (including initial)
  key_finding: "Prose explanation of what the convergence reveals. Rendered in a callout box."
  key_finding_caveat: |                   # Optional analyst voice. Rendered inline below the key finding.
    What would have to change for the finding to break.
  closing_paragraphs:
    - "Paragraph explaining the dynamics narrative."
    - "Final paragraph (rendered in muted italic) noting model limitations."
```

**Notes:**
- `round_narratives` is a list of strings whose length must equal the number of median-position entries (typically 9: initial + 8 rounds).
- If omitted, generic text is generated automatically. Hand-written narratives are strongly preferred — they're where the storytelling happens.
- The last paragraph in `closing_paragraphs` is automatically styled as muted italic. Use it for caveats about the convergence number's precision.
- Q value/rationale, `ever_moved`, `convergence_round`, and `polarization_index` are displayed from model JSON in Act IV. Do not add parallel content YAML fields for them.
- `key_finding_caveat` is optional editorial commentary. When present it renders immediately below the key-finding callout. Keep it focused on conditions that would invalidate the finding (legitimacy collapse, capability shocks the model does not represent, etc.), not on generic disclaimers.
- `intro` accepts substantive long-form context, not just a one-sentence framing. The field is rendered without auto-escaping, so HTML is permitted — use `<br><br>` for paragraph breaks. Good uses include: a brief explanation of pairwise-offer mechanics (1-2 sentences), and methodology notes that do not fit elsewhere, such as actor-count rationale or normalization choices.

### Q rationale length

The `q_rationale` string (set on `BDMModel` and persisted to `run_config.q_rationale` in model JSON) renders as a dedicated full-width callout in Act IV, immediately below the run-diagnostics row — not inside the Status Quo Probability card. Length is unconstrained — typically 50-200 words. Cover: what the status quo actually is, what evidence supports stickiness, what evidence supports fragility, and why this specific Q value rather than higher or lower. If `q_rationale` is empty or null, the callout block is omitted entirely.

---

## `scenarios_section` (required)

```yaml
scenarios_section:
  intro: "One paragraph introducing the sensitivity scenarios."
  tab_labels:                            # Optional — defaults to scenario titles from model
    baseline: "Baseline"
    "Emergency Declaration": "Emergency EO"
    "MAGA SoS Sweep": "MAGA SoS Sweep"
  descriptions:                          # Optional — overrides descriptions in model JSON
    baseline: "Override text for baseline tab..."
  scenario_caveats:                      # Optional — analyst voice, rendered inline per scenario tab
    "Emergency Declaration": "What about this scenario should the reader be skeptical of?"
```

**Notes:**
- Scenario data (numbers) comes from the model JSON.
- Scenario convergence diagnostics and optional Q sensitivity also come from model JSON.
- `tab_labels` lets you use shorter button labels than full scenario names.
- `descriptions` overrides are rarely needed — usually it's cleaner to write the scenario description into `BDMModel.create_scenario(description=...)`.
- Keys in all three maps must match the **full scenario name** as it appears in `model["scenarios"]` (i.e. the `name=` argument to `BDMModel.create_scenario`), not the abbreviated `tab_labels` value. The renderer exits with code 20 on a key that matches no scenario. When present, a caveat renders below the active scenario's description card.
- The `baseline` key always means the built-in baseline run. `create_scenario()` rejects `"baseline"` in any letter case, so a scenario can never replace the baseline forecast. Scenario and actor names must also be unique and have no leading or trailing whitespace.

---

## `prediction` (required)

```yaml
prediction:
  range: "28–38"                                  # Display string. Use en-dash, not hyphen.
  range_low: 28.0                                 # Required. Numeric lower bound, 0-100.
  range_high: 38.0                                # Required. Numeric upper bound, low <= high.
  range_label: "Which model outputs set each end: baseline median, Q sweep, scenarios, median_stability, tie_rule_check; and, if a fifth or more of the runs land outside the range, why (SKILL.md Step 7)."
  items:                                          # 3-6 bullet points
    - "First key prediction."
    - "Second key prediction."
  confidence_pct: 62                              # Integer 0-100 (not 0.62 or "62%")
  confidence_note: "The model's share of runs in the range (the anchor), and each step away from it with its direction, rough size and reason (SKILL.md Step 7)."
  bottom_line: |
    The single most important takeaway. Rendered in a gold-bordered callout.
    Can include <em>inline HTML</em>.
  caveats:                                        # 4-7 caveats (a guide, not a limit)
    - "First caveat."
    - "Second caveat."
```

**Notes:**
- `range` is the human-readable label; use whatever notation reads best (`"28–38"`, `"45-55"`, `"~30"`).
- `range_low` and `range_high` are the machine-readable band rendered as a translucent overlay on the prediction bar. Both must be floats in `[0, 100]` and `range_low <= range_high`. For a single point estimate, set them equal — the band collapses to a thin marker. The prediction axis also marks the model's final median, and, when the engine raised `UNSTABLE_MEDIAN`, the span that more rounds move it across. If the band leaves out either, the prose should say why. The range includes both its ends, while a forecast band includes its low edge and not its high one (a value on an edge counts in the upper band), so a run settling at 65 is inside a range that ends at 65 but in the band above 35-65, not in it.
- `items` should be parallel in structure (e.g. all start with verbs, or all are noun phrases).
- `confidence_pct` is the analyst's subjective probability, in percent, that the outcome falls inside `range_low`–`range_high` by the resolution date in `master_question`. The model doesn't produce it, and the page labels it "Analyst Confidence". It drives both the bar fill and the displayed percentage. Under the bar the page prints the share of model runs that land inside the range (`analyst.model_share_in_range` in the forecast record; one share per reading of the open tie rule, should the two differ). `confidence_note` starts from that share, the anchor (`run_model.py model.json --check-range LOW HIGH` prints it without running the model; should the readings differ, the anchor is the midpoint of their shares), and the note names each step the analyst takes away from it, with its direction, rough size and reason. The runs know only the ranges and this model, so the steps are for what they can't see, such as an error shared across a whole camp or events the model doesn't represent; most lower confidence. A confidence more than 10 points above the anchor needs a specific reason the model can't see, and the renderer warns about it (SKILL.md Step 7).
- The page opens with the model's band shares (the hero, under the title), then the two benchmarks' points and bands, then the analyst's range and confidence. When more than half the runs move between bands, a "Without the bargaining rounds" block naming the starting median's band and point comes first, and `bottom_line` should lead the same way (SKILL.md Step 7). The prediction box repeats the shares above `range`, with notes on the point forecast, runs that move between bands, what the shares leave out and the two readings (only when they differ, which since engine 0.10.0 they shouldn't), and then a table of each band's share for the model and each benchmark, with a note on whether the bargaining rounds carry the point forecast out of the starting median's band. All of it comes from `model.json`. The prose shouldn't contradict it: if most runs land outside the analyst's range, or the rounds move the answer away from where the starting median puts it, `range_label`, `items` and `bottom_line` say so.
- The prediction box also lists the engine's cautions for the baseline (total convergence, near agreement, unstable or knife-edge median, dependence on the tie rule), and each scenario card lists that scenario's. Their text comes from `model.json`, so the prose needn't repeat it, but it shouldn't contradict it: a knife-edge result reads as a threshold, not a point, a tie-rule-sensitive result reads as spanning both readings, and a convergence needs the analyst's judgment of whether it is a real consensus.
- `caveats` is critical for intellectual honesty. Always include at minimum: parameter uncertainty, static-capability assumption, missing escalation thresholds, perishability. If you made any of the analytical calls yourself because the user deferred or no one was available (SKILL.md Step 0), add a caveat saying the spectrum, actor list and estimates were not reviewed by the user or a domain expert. The terminal `caveats` list is the consolidated reference; per-claim caveats live inline via `dynamics_section.key_finding_caveat` and `scenarios_section.scenario_caveats`.

---

## Writing tips

**Voice.** Authoritative without being academic. Match the tone of long-form data journalism — Reuters Graphics, The Pudding, NYT Upshot. Trust the reader.

**Concrete over abstract.** Name names, cite numbers, identify specific events. Avoid "experts say" or "many observers note" — say who, when, and from where.

**Sentence rhythm.** Vary length. Lead paragraphs in particular benefit from a long-short-long cadence that gives the reader breathing room.

**HTML inline.** The template does NOT auto-escape — you can use `<strong>`, `<em>`, `<br>`, and inline styles directly in any prose field. Use this sparingly; default to plain text.

**Numbers.** Spell out small numbers in prose ("twelve actors"), use digits for everything else ("30 states"). In fact cards and prediction items, digits are always preferred.

**Caveats are not optional.** The model's value depends entirely on honest framing of its limitations. Never trim the caveats section to make the analysis look stronger than it is.
