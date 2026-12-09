# Changelog

Every release of the predictioneers-game skill, newest first. The version policy is in `AGENTS.md` ("Releases"): while the version is 0.x, anything that can make a spec, content file or `model.json` that worked fail, that renames or removes part of the engine API, a command-line option or a content field, or that can change the forecast for the same inputs, is a minor release.

## [Unreleased]

### Updating

- **A spec needs a resolution date, bands, a Q range and a range around every actor's value.** The runner now runs an ensemble (see Added), so it refuses a spec without `resolution_date`, `bands`, `q_range`, or any actor's `position_range`, `capability_range` or `salience_range`, and lists everything missing (exit 20). There are no default widths: the shares the ensemble reports depend on how wide the ranges are, so every range must be someone's estimate. To update a spec, copy the date and the bands from the content file (its master question and `spectrum_explanation`) into `resolution_date` and `bands`, and the low and high ends from your Step 3 table into the ranges; write `[v, v]` for a value you are sure of. The baseline, Q sweep and scenarios are unchanged by the new keys.
- **The same inputs can give a different forecast, mostly when positions aren't whole numbers on 0-100.** Ties the engine settles by rule (two offers that move a target equally far, two equal expected utilities, the no-challenge `T` when the median and the target are equally far from the challenger, and two actors at one position) were compared as raw floating-point numbers. On a scale that can't store the positions exactly, such as 0-1 in steps of 0.05, rounding noise settled them instead, so the same analysis could come out differently on another scale. In 400 random casts on 5-point steps, 37 runs on 0-1 differed from the same runs on 0-100, 8 of them in the final median; now none do, on 0-1, 0-10, 20-30 or -50-150. On 0-100 with whole-number positions, one run in 400 took a different path and none changed its forecast, and 8 of 432 mirror-image casts took a different path, one of them changing its forecast by less than half a point. The EEC-9 benchmark and the sample are unchanged. To check an analysis, re-run its spec with the new `scripts/run_model.py` and compare the summary with the old one.

### Added

- **Ensembles: where the forecast lands when every input is drawn from its range.** `BDMModel.define_forecast()` records the date the forecast resolves and the 2-7 bands it is scored on. `run_ensemble()` then draws every actor's position, capability and salience, and Q, from its range (triangular, peaked at the point estimate; 200 draws, seed 1, unless chosen), runs each draw under both readings of the open tie rule, and counts the share of draws that settle in each band, and the share that don't settle, for each reading. `model.json` gains `forecast`, `ensemble` and `input_fingerprint`, a SHA-256 of the inputs that decide the numbers. `scripts/run_model.py` runs the ensemble from the spec's new keys (`ensemble: {draws, seed}` changes the defaults) and its summary gains `ensemble`: each band's share under each reading, the share that doesn't settle, and how many draws land in the point forecast's band. It also notes an actor whose position sits on a band edge, where the edge convention decides the band. On the sample, every draw settles in the 35-65 band under the engine's reading; under the strict reading 57.5% do, 10% land higher, and 32.5% don't settle. `references/methodology.md` (Section 2) says what the shares are and are not.
- **The `model.json` format is written down as types.** `BDMModel.export_model_dict()` returns the document `export_model()` serializes, typed as `ModelExport`, with `ScenarioExport` and `ActorExport` for its parts, so a custom analysis can read the export with a type checker's help. A test keeps the renderer's required keys within these types.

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
