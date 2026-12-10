# Changelog

Every release of the predictioneers-game skill, newest first. The version policy is in `AGENTS.md` ("Releases"): while the version is 0.x, anything that can make a spec, content file or `model.json` that worked fail, that renames or removes part of the engine API, a command-line option or a content field, or that can change the forecast for the same inputs, is a minor release.

## [Unreleased]

### Fixed

- **methodology.md no longer says the EEC-9 benchmark is mirror-symmetric.** Since 0.7.1 its "Offer selection" row said that EEC-9, run mirrored onto its own scale, retraces Table 2, collapse included, at Q = 1. It doesn't, and didn't in 0.7.1: in round 4 the compromise sort, which favors the low end, gives Belgium France's offer instead of Germany's, so the median holds at 10 through round 7 instead of collapsing in round 6. The row now says so, and a test pins it. At Q = 0.5 the mirrored run is identical, as the row said. The engine is unchanged.

## [0.9.0] - 2026-12-09

The report's charts now show in Windows high contrast and in a printout made with the browser's default settings, where every bar and dot used to vanish, and the page's colors were measured as a whole: text at 4.5:1 and data marks at 3:1, on screen, in print and in forced colors. The engine's tie reading is magenta rather than an amber that looked like the page's emphasis, the degenerate-run banner looks like a warning, and the renderer notes actor colors a reader may not see. The same inputs give the same forecasts as 0.8.0, and every spec, content file and `model.json` that worked still renders.

### Added

- **The renderer notes actor colors a reader may not see.** Each actor's color is drawn as a dot and a bar on the page's dark background and, in print, on white paper, and a color must stand out at 3:1 from both to be seen (relative luminance between about 0.11 and 0.30). For each that doesn't, `scripts/generate_presentation.py` prints a `NOTE:` naming the actor, where its color falls short and a color of the same hue that passes (`#205070` becomes `#3d6c8d`), aiming at 3.5:1 so it still stands out from the glow each dot wears on the page. Notes never block and never appear on the page, and colors are not part of the model's fingerprint, so changing one in the spec or in `model.json` changes no number. `references/presentation-guide.md` ("Actor colors") gives the rule.

### Changed

- **The engine's reading of the tie rule is magenta, not amber.** The amber band-share bars were nearly the page's gold accent (6.4 apart in OKLab, under the 15 that tells two colors apart), and gold marks the page's emphasis, so the engine's reading looked like the answer. Magenta `#e24d8b` sits well clear of the gold, has the same lightness as the strict reading's blue, so neither bar looks heavier, and passes a palette validator's color-vision and 3:1 checks on the card and on paper with the same values; amber was 2.8:1 on paper.
- **The degenerate-run banner looks like a warning.** It stays gold, since the palette has no alarm colors, but gains a warning sign before its label and a frame heavier than any callout's (a 6px left edge), which show in print, in forced colors and to every kind of color vision. Before, it looked like the page's callout boxes.
- **Print gold is darker.** Gold text on paper is `#806527`, 5.5:1 on white rather than 4.8:1, and the print styles use the print tokens instead of repeating the color.
- **Tooltip values are in the text color.** The capability, salience, median and weighted-mean figures in the actor and Q tooltips were cyan or green, colors that meant one thing in one tooltip and another in the other, and appeared nowhere else on the page.

### Fixed

- **Charts vanished in forced colors (Windows high contrast).** Every bar and dot is a CSS background, which the system paints in its page color, so the actor positions, every bar, the band shares and the prediction marker disappeared, leaving only their figures, and the selected round and scenario looked like the others. Single-series marks now take the system text color; actor and band-share marks keep their colors with a text-color outline; bar tracks become gray frames, so an empty track can't pass for a full bar; the selected round and scenario take the system's selection colors; and the Q chart's text, axes and dots, which the system leaves alone, get system colors (its labels were 2.3:1 on a light system background).
- **Printing without background graphics, the browser's default, dropped the charts and cut off the title.** The actor dots, every bar but the band shares, the prediction marker and the tracks are CSS backgrounds, which a printout leaves out unless the reader turns on background graphics, so the spectrum printed as a list of names; they now print either way. The hero's decorative glow, which is positioned and so paints over the title, printed as a white block that cut off the subtitle and the end of the title; it is hidden in print.
- **Two actor colors were too dark to see on the page.** The sample's HardLoyalists `#883333` and HardRebels `#205070`, which `scripts/run_model.py` also gives the eighth and ninth actors a spec leaves uncolored, were 2.4:1 and 2.3:1 on the dark background; they are now `#a44c4a` and `#3d6c8d`, 3.5:1 on the page and 5.6:1 on paper, which leaves room for the glow each dot wears on the page.
- **Smaller fixes on the page.** The PREDICTION label's backing no longer shows as a lighter patch against the page; the prediction axis's tick labels no longer overlap the analyst's range band; and a band share of 0 draws no bar, as intended, rather than a zero-width one that showed as a tick in forced colors.

## [0.8.0] - 2026-12-09

The report now leads with where the forecast lands when every input is drawn from its range: 200 model runs, counted by band under both readings of the tie rule the method leaves open, with a forecast record to score them against, a check of the analyst's range against the runs, and a confidence that starts from the runs' share inside that range. A spec now needs a resolution date, bands and a range around every estimate, a `model.json` from 0.7.x must be re-made before it renders, and some forecasts change, mostly on scales whose positions aren't whole numbers on 0-100.

### Updating

- **A spec needs a resolution date, bands, a Q range and a range around every actor's value.** The runner now runs an ensemble (see Added), so it refuses a spec without `resolution_date`, `bands`, `q_range`, or any actor's `position_range`, `capability_range` or `salience_range`, and lists everything missing (exit 20). There are no default widths: the shares the ensemble reports depend on how wide the ranges are, so every range must be someone's estimate. To update a spec, copy the date and the bands from the content file (its master question and `spectrum_explanation`) into `resolution_date` and `bands`, and the low and high ends from your Step 3 table into the ranges; write `[v, v]` for a value you are sure of. The baseline, Q sweep and scenarios are unchanged by the new keys.
- **The same inputs can give a different forecast, mostly when positions aren't whole numbers on 0-100.** Ties the engine settles by rule (two offers that move a target equally far, two equal expected utilities, the no-challenge `T` when the median and the target are equally far from the challenger, and two actors at one position) were compared as raw floating-point numbers. On a scale that can't store the positions exactly, such as 0-1 in steps of 0.05, rounding noise settled them instead, so the same analysis could come out differently on another scale. In 400 random casts on 5-point steps, 37 runs on 0-1 differed from the same runs on 0-100, 8 of them in the final median; now none do, on 0-1, 0-10, 20-30 or -50-150. On 0-100 with whole-number positions, one run in 400 took a different path and none changed its forecast, and 8 of 432 mirror-image casts took a different path, one of them changing its forecast by less than half a point. The EEC-9 benchmark and the sample are unchanged. To check an analysis, re-run its spec with the new `scripts/run_model.py` and compare the summary with the old one.
- **The renderer needs a `model.json` with the forecast and the ensemble, and lists the bands itself.** The report now opens with the ensemble's band shares (see Changed), so `scripts/generate_presentation.py` refuses a `model.json` without `forecast`, `ensemble` and `input_fingerprint` (exit 20) and says how to make one: add the new spec keys (above) and re-run `scripts/run_model.py`. It also lists the bands in Act II from the spec, so take the band list out of the content file's `framework.spectrum_explanation`, or the page shows it twice. Rendering also writes `forecast_record.json` next to the page; `--record PATH` puts it elsewhere. The point forecast, scenarios and cautions are unchanged; to check an analysis, re-run the spec, render it, and compare the band shares with your range and confidence: the page prints the share of runs inside your range under each reading, and `prediction.confidence_note` should start from their midpoint, the anchor, and name each step away from it (`scripts/run_model.py model.json --check-range LOW HIGH` prints both shares and the anchor). The renderer warns, without stopping, when your range leaves out a fifth or more of either reading's runs or your confidence is more than 10 points above the anchor.

### Added

- **Ensembles: where the forecast lands when every input is drawn from its range.** `BDMModel.define_forecast()` records the date the forecast resolves and the 2-7 bands it is scored on. `run_ensemble()` then draws every actor's position, capability and salience, and Q, from its range (triangular, peaked at the point estimate; 200 draws, seed 1, unless chosen), runs each draw under both readings of the open tie rule, and counts the share of draws that land in each band, and the share that move between bands, for each reading. A draw lands in a band when its median settles there, or when it never settles but keeps moving inside the band through the extra rounds; one whose median keeps crossing a band edge counts in `between_bands`. `model.json` gains `forecast`, `ensemble` and `input_fingerprint`, a SHA-256 of the inputs that decide the numbers. `scripts/run_model.py` runs the ensemble from the spec's new keys (`ensemble: {draws, seed}` changes the defaults) and its summary gains `ensemble`: each band's share under each reading, the share that moves between bands, and how many draws land in the point forecast's band. It also notes an actor whose position sits on a band edge, where the edge convention decides the band. On the sample, every draw lands in the 35-65 band under the engine's reading; under the strict reading 66% do (8.5 points of them never settle but stay inside the band), 10% land higher, and 24% move between bands. `references/methodology.md` (Section 2) says what the shares are and are not.
- **A forecast record to score the forecast against.** The renderer writes `forecast_record.json` beside the page, and the page offers it as a download: the question, the resolution date, each band with the model's share under both readings, the share that moves between bands, the point forecast, the analyst's range and confidence with the model's share inside that range (counted the same way: settled inside, or still moving but never leaving it), the skill and engine versions, the input fingerprint, and an empty `outcome` to fill in after the date. Its `how_to_score` explains the Brier score over the bands. The citation gains a line with the ensemble's run count, seed and fingerprint.
- **A range check.** `scripts/run_model.py model.json --check-range LOW HIGH` reads a model and runs nothing: it reports the share of each reading's runs inside, below and above the range, or swinging across an end of it, the midpoint of the two readings' shares inside (the anchor SKILL.md Step 7 starts the analyst's confidence from; `references/methodology.md` Section 2 says why the anchor weighs the two readings equally when the shares keep them apart), and the readings with a fifth or more of their runs outside. A normal run's summary checks the `range_inputs` envelope the same way. The renderer prints a `WARNING:`, without blocking, when a fifth or more of either reading's runs land outside the analyst's range or the confidence is more than 10 points above its anchor.
- **The `model.json` format is written down as types.** `BDMModel.export_model_dict()` returns the document `export_model()` serializes, typed as `ModelExport`, with `ScenarioExport` and `ActorExport` for its parts, so a custom analysis can read the export with a type checker's help. A test keeps the renderer's required keys within these types.

### Changed

- **The report leads with the model's band shares.** Under the title, the page shows the share of the ensemble's runs that land in each band, under both readings of the open tie rule when they differ, and how many move between bands, with the analyst's range and confidence beneath. The point forecast is no longer the headline, because it can sit in a band that holds a minority of runs. The prediction box repeats the shares, with notes on the point forecast, the two readings and what the shares leave out, and prints the share of runs inside the analyst's range under the confidence meter. Act II lists the bands from the spec, with what an observer would see in each.
- **The page and `SKILL.md` say what the shares leave out.** Each run draws every estimate on its own, so errors in different estimates partly cancel and an error shared across a camp, such as sources that overrate one side, isn't in the shares: the page says so beside them. `SKILL.md` Step 6 asks for a scenario that moves such a camp together, counted among the 3-5; Step 7 starts the synthesis from the band shares, describes each reading by its shares rather than by the baseline run, has the range widened or explained when a fifth or more of either reading's runs land outside it, and anchors the analyst's confidence on the model's share of runs in the range: it starts from the midpoint of the two readings' shares, and `confidence_note` names each step away from it with its direction, size and reason. In the eval runs, agents given identical inputs stated confidences 8 to 34 points above that midpoint, from 55% to 85%; with the anchor, 25 later runs sat between 15.8 points below it and 5 above, and Step 7 applies it to any other probability the analyst gives, such as a lean. When the model can't call it, Step 7 now says a band that holds runs under either reading isn't ruled out, even when the range leaves it out, and Step 6 has threshold brackets run in the foreground, where a background job can't finish after the reply and replace it. Step 8 hands over the forecast record, with the skill version in the final response.
- **The sample tests shared errors and widens its range.** Two new scenarios move one camp's estimates together. Loyalist Camp Overrated cuts the three loyalist capability estimates by 10: the outcome moves from 50 to 60 under both readings (a cut of 4 is enough) and stays in its band. Rebel Resolve Overrated cuts the five rebel salience estimates by 5, inside their ranges: the engine's reading stays at 50, and the strict reading leaves the band for 79.3. The range is now 45-65 rather than 45-60, because its 60 outcomes are SoftRebels' unmoved position, so the range covers that actor's position range, as Step 7 asks, and the ensemble puts runs up to 64 there. The analyst's confidence is 50% rather than 55%, and its note shows the anchor at work: the two readings put 100% and 61% of runs inside 45-65, an anchor of about 80%, and the note takes about 20 points off for the shared error in rebel resolve, which takes the strict reading outside the range, and about 10 for escalation, which the model leaves out.

### Fixed

- **Rounding noise settled ties on some scales**, so an analysis could depend on the scale it was entered on (see Updating).
- **The README's claude.ai steps follow the current upload flow:** **Plugins**, then **Add** and **Upload plugin**, which takes the release's `.skill` file as it is. The older **Customize → Skills** route is kept for accounts that still show it, and updating to a new release is explained (delete the old copy, then upload).
- **The README explains the Git LFS notice from adding the plugin marketplace.** Claude Code reports that some files "were checked out as Git LFS pointer files" when it adds or updates the marketplace. They are the README's screenshots, which the plugin doesn't use, so the notice is harmless; adding the marketplace with `--sparse .claude-plugin` avoids it.

## [0.7.1] - 2026-12-08

Claude Code can now install the skill as a plugin, and Act IV's actor rows work by keyboard and screen reader. The same inputs give the same forecasts as 0.7.0, and the page changes only in Act IV's keyboard and screen-reader support.

### Added

- **Install in Claude Code as a plugin.** This repository is now a plugin marketplace: `/plugin marketplace add matthewaburton/predictioneers-game-skill`, then `/plugin install predictioneers-game@predictioneers-game-skill`. The plugin is the published release archive, checked against the SHA-256 the marketplace records, so it is the same skill as the download. A release reaches plugin users when the marketplace points at it: after each release, the release workflow opens the pull request that does this.

### Fixed

- **Act IV's actor rows work by keyboard and screen reader.** They are the only place each round's positions appear, but a keyboard couldn't reach them and screen readers met unlabelled text. Each row is now a focusable button labelled with the actor's name and that round's position, and Enter or Space pins the analyst's reasoning, as a click does.
- **methodology.md no longer says the mirrored EEC-9 case fails to reproduce Table 2.** Run mirrored onto its own scale, EEC-9 retraces Table 2 exactly; the model is still not mirror-symmetric in general (about 8% of small random casts at Q = 1 change by more than 5 points), and exact Condorcet ties going to the lower position is now named as a second cause alongside the compromise sort.

## [0.7.0] - 2026-12-08

A correctness and usability overhaul: forecasts no longer depend on floating-point noise or actor order, every run says how far its median can be trusted, and the report works by keyboard, screen reader, phone and print. A `model.json` from 0.6.x must be re-exported, some content files that rendered now fail validation, and some forecasts change.

### Updating

These are what can make an analysis that worked under 0.6.1 fail, or come out differently:

- **A `model.json` from 0.6.x no longer renders.** The renderer requires the run diagnostics 0.7.0 writes for the baseline and every scenario (`degeneracy_warnings`, `cautions`, `median_stability`, `median_pivot`, `tie_rule_check`) and for every Q-sweep row, and exits 20 without them. Re-export it with `scripts/run_model.py` or `export_model()`.
- **The same inputs can give a different forecast.** Two actors at one position, or two Condorcet candidates with tied margins, used to be decided by floating-point noise, so actor order could change the result. In a seeded fuzz of round-number models about 8% of final medians changed. The EEC-9 benchmark and the sample are unchanged.
- **Content that rendered can now fail validation (exit 20).** Every required field is checked, with its type: a list written as a block of text (`caveats: |`), a `confidence_pct` that isn't an integer from 0 to 100, a fact card missing a key, or a scenario-map key that matches no scenario in the model is rejected, with every problem listed at once.
- **Which runs block has changed.** Total convergence and low polarization no longer block when the actors started apart: they render with a caution, because a consensus can be the forecast. Actors that start at one position now block as `NO_DISAGREEMENT`. Post-convergence oscillation still blocks.
- **Reports show new cautions.** An unstable median, a knife-edge median, or a forecast that depends on the open no-challenge tie rule (common below Q = 1) now appears on the page next to the forecast.
- **Ranges get wider.** `SKILL.md` now builds the range from the other tie reading, the mirrored axis, the Q sweep and the scenarios, so below Q = 1 an analysis that gave one number under 0.6.x may report a wide range, or say the model can't call it. In random test casts at Q = 0.5, about a third of ranges were 50 points or wider.
- **Engine API changes.** `export_for_presentation()` and `print_results()` are removed; use `export_model()`. Scenario names may not be `baseline` in any letter case, actor and scenario names must be unique and carry no surrounding whitespace, actor colors must be 6-digit hex (`#rrggbb`), and `export_model()` refuses results or a Q sweep computed before the model changed. `ever_moved` now means that some round did not converge.
- **Python.** The archive's scripts need Python 3.11 or later, and now stop with exit 60 below it.

To try it first, run your spec through 0.7.0's `scripts/run_model.py` into a new `model.json`, compare its summary with your 0.6.x results, and render your existing content against it. Fix what validation lists, and re-check every number the prose quotes, before replacing the old copy.

### Added

- **A model runner, `scripts/run_model.py`** (also `predictioneers-run`). It validates a spec file, runs the Q sweep, the baseline and each scenario, writes `model.json`, and prints a JSON summary of every diagnostic: the naive (starting) and final weighted means, an orientation check on the mirrored axis, the outputs a range is built from with their span (`range_inputs`), and alliance probabilities for `--pair`. It needs only the standard library. `assets/example-spec.json` is a complete example.
- **Run diagnostics and cautions.** `median_stability` (does the median hold if the run continues?), `median_pivot` (how close is it to moving, and which 5-point changes move it?) and `tie_rule_check` (what does the other reading of the open tie rule give?), with the `UNSTABLE_MEDIAN`, `KNIFE_EDGE_MEDIAN` and `TIE_RULE_SENSITIVE` cautions. The knife-edge caution says whether a change moves the final median or only the starting one. Each Q-sweep row carries its run's own warnings, cautions and stability; the page names, and the renderer prints, a neighbor that is degenerate or unsettled, and the baseline's own checks cover the rest.
- **Everything needed to re-run each scenario in the export:** its `changes` and `median_positions`, and the `engine_version` that wrote the file.
- **In the report:** an actor table in Act III that works without JavaScript and prints, a screen-reader table for the Q chart, reader notes for each caution, and a notice that the skill is unofficial and not affiliated with Bruce Bueno de Mesquita.
- **Renderer warnings** for a content key the schema doesn't define (with the likely intended key) and for a stated range that excludes the model's final median.
- **Guidance in `SKILL.md`:** a scope check before Step 1, a resolution date and observable bands for every forecast, a range built from named model outputs, a way to report a range too wide to call, what to do when threshold brackets find no tipping point or the actors end in two camps, a rule for decisions the user defers, and a responsible-use principle.
- **A release process:** this changelog, `make release:check`, CI on every pull request, and a release workflow that publishes the archive with a SHA-256 checksum, a build-provenance attestation and the version's changelog section as its notes.

### Changed

- **The engine is the only degeneracy detector.** The renderer gathers the engine's warnings and cautions and re-derives nothing, and it validates both files before the degeneracy gate, so exit 50 always means valid inputs and a degenerate model.
- **Runs are about 200 times faster, with identical results.** A 20-actor run took 48 s and now takes 0.2 s.
- **The report is accessible.** Muted text meets WCAG AA contrast on screen and in print, controls announce their state, Escape closes the tooltip, the Q chart stays legible on a phone, printing uses dark text on white without splitting cards, and the page respects reduced motion. Fonts load without blocking the page.
- **Dependencies.** The scripts carry inline metadata for `uv run`, load pyyaml only for YAML files, and exit 60 with install instructions when jinja2 is missing. The cap below Python 3.13 is gone.
- **`SKILL.md` is organized around the runner**, with a progress checklist, and the sample analysis has a dated question, mapped bands, and a 45-60 range that covers the open tie rule and the median actor's position range.

### Fixed

- **Floating-point noise decided offers and median ties**, so actor insertion order could change the forecast (see Updating).
- **Report scripts:** pinning a tooltip threw an error; an actor ending at 0 was drawn at its starting position; an actor name containing `</script` broke the page; without JavaScript, or after any script error, most of the text stayed invisible; a headless print could drop the title.
- **Inputs:** a scenario named `baseline` could replace the baseline forecast, duplicate names silently replaced data, a stale Q sweep was exported, and malformed files crashed or exited with the wrong code instead of exiting 20 with a reason.
- **Docs:** the stated bounds for alliance probabilities, advice that more actors cause total convergence, and the methodology record wherever it disagreed with the code or the paper.

### Removed

- `export_for_presentation()` and `print_results()`.
- Advice to merge actors to clear a warning, and to install packages with `pip install --user`.

## [0.6.1] - 2026-11-28

Documentation only.

### Changed

- The report is described as a single file, not as self-contained.
- The failure-mode list is the same across the docs and the command-line help, and `AGENTS.md` points to the failure-mode table.
- Consulting claims are attributed to the book.
- Claude.ai install steps are updated, and wording that would go stale is removed.

## [0.6.0] - 2026-05-22

The first release: the expected-utility engine (a reconstruction of Scholz, Calbert and Smith 2011), the agent workflow in `SKILL.md`, and the single-file interactive report.
