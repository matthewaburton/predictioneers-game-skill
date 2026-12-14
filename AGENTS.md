# AGENTS.md

This file provides guidance to AI agents when working with code in this repository.

## Common commands

This project uses `uv` and a Makefile. `make help` lists targets.

- `make setup` — `uv sync` to create `.venv` and install dev deps
- `make test` — run pytest
- `uv run pytest tests/test_bdm_engine.py::test_name` — single test
- `make fmt` / `make fmt:check` — ruff format
- `make lint` — ruff check
- `make typecheck` — runs **both** `basedpyright` and `ty` (both must pass)
- `make check` — full gate: fmt:check, lint, typecheck, test, build
- `make build` — produce `dist/predictioneers-game.skill`
- `make sample` — produce `dist/sample/{model.json, presentation.html}` from the committed factional-crisis fixture (`scripts/build_sample.py`)
- `make colors:audit` — measure the sample page's colors on screen, at phone width, in print and in forced colors, with tooltips, screenshots and both print PDFs in `dist/colors-audit/` (`scripts/audit_page_colors.py`; not part of `make check`, which runs the same checks in fewer views through `tests/test_page_colors.py`)
- `make versions` — print versions of `uv`, `python`, `ruff`, `basedpyright`, `ty`, and `pytest`
- `make release:check` — check a commit is ready to release: a clean tree, a dated `CHANGELOG.md` section for the `pyproject.toml` version, nothing under Unreleased, and a plugin marketplace no more than one release behind; `TAG=vX.Y.Z` also checks the tag (see Releases)
- `make marketplace TAG=vX.Y.Z` — after a release publishes, point `.claude-plugin/marketplace.json` at it (the release workflow does this in a pull request; this is the manual way): downloads the archive, checks it against its `.sha256` and its `VERSION`, and rewrites the plugin entry (`SHA256=...` skips the download; see Releases)
- `make evals MODEL=... [JUDGE_MODEL=...] [EVAL_ARGS="..."]` — run the agent evaluations in `evals/` with `claude plugin eval` (paid model runs on your own Claude login; not part of `make check`; the `llm` graders use Sonnet unless `JUDGE_MODEL` says otherwise; see `evals/README.md`)
- `make clean` — remove `dist/` (the built `.skill` archive, the generated sample and eval results, if any)

`uv sync` also installs two console scripts (declared in `pyproject.toml`): `predictioneers-run`, the same entry point as the archive's `scripts/run_model.py`, and `predictioneers-render`, the same as `scripts/generate_presentation.py`:

```bash
uv run predictioneers-run examples/sample/spec.json -o model.json
uv run predictioneers-render model.json content.yaml -o out.html
```

## Architecture

This repo ships an **Agent Skill** that implements Bruce Bueno de Mesquita's expected utility (BDM) model. The same Python code is consumed in two layouts, and the dual layout is the load-bearing detail to understand:

| Layout | Where | Who reads it |
|---|---|---|
| Source tree | `src/predictioneers_game/` | Developers, tests, `uv` |
| `.skill` archive | flat: `scripts/`, `templates/`, `references/`, `assets/`, `SKILL.md` | Agent, when the skill is invoked |

`scripts/build_skill.py` is the bridge. It assembles the archive from `src/`, the `skill/` source, and version-stamping output. `EXPECTED_MANIFEST` (the frozenset near the top of `build_skill.py`) is the source of truth for archive contents; `validate_archive()` fails the build if the produced zip drifts by even one path. Current manifest:

```
LICENSE
SKILL.md
VERSION
assets/example-spec.json
scripts/bdm_engine.py
scripts/generate_presentation.py
scripts/run_model.py
scripts/_version.py
templates/presentation.html.j2
references/content-schema.md
references/methodology.md
references/presentation-guide.md
```

Adding a runtime file requires updating both the copy logic in `build_staging()` and `EXPECTED_MANIFEST` (and the literal `EXPECTED` set in `tests/test_build_skill.py`, a deliberate change detector). `SKILL.md` references archive paths (`scripts/run_model.py`, `references/...`), **not** `src/...` — keep those references in sync with what the build emits; `tests/test_archive_smoke.py` fails on a cited path the archive lacks. `assets/example-spec.json` is a copy of `examples/sample/spec.json`.

`run_model.py` (source `src/predictioneers_game/run_model.py`) is the agent's entry point to the engine: it validates a spec file (JSON with the standard library, YAML only if pyyaml is installed), builds the `BDMModel`, always runs `run_q_sensitivity()` before `run_all_scenarios()`, writes `export_model()` output, and prints a JSON diagnostics summary (per-run diagnostics, influence shares, the Q sweep, an orientation re-run on the mirrored axis, the SKILL.md Step 7 range inputs with their envelope and how the ensemble's runs sit against it, and `--pair` alliance probabilities). With `--check-range LOW HIGH` it reads a `model.json` instead, runs nothing, and reports where the ensemble's runs land against that range and the confidence anchor; the renderer's `range_warnings()` counts the same way. It imports the engine relatively when imported as part of the package and as the sibling `bdm_engine.py` when run as a script, so the archive copy needs nothing beyond the standard library. Don't break either side of that import.

`scripts/build_sample.py` is the second build script: it runs `run_model.py` on `examples/sample/spec.json` (saving the summary as `dist/sample/summary.json`) and then the renderer, both as subprocesses, which is exactly the workflow `SKILL.md` prescribes and what `make sample` runs. Its `build_model()` builds the same model in-process for `tests/test_golden.py`.

`.claude-plugin/marketplace.json` makes the repository a Claude Code plugin marketplace. Its one plugin entry has an `archive` source, the published release archive's URL and SHA-256; the flat archive, with `SKILL.md` at its root, loads as a single skill, so the plugin is byte for byte the download. After each release, the release workflow runs `scripts/update_marketplace.py` and opens a pull request that points the entry at the new archive (`make marketplace` does the same by hand), and `make release:check` refuses a release while the entry is more than one release behind. `tests/test_marketplace.py` checks the file; `claude plugin validate .` also validates the file when the Claude Code CLI is installed.

`generate_presentation.py:default_template_dir()` auto-detects whether it's running from the source tree (`predictioneers_game/templates/` via `importlib.resources`) or the archive (`../templates/` relative to the script). Don't break this dual-mode resolution.

### Version stamping

`make build` reads the base version from `pyproject.toml`, appends the short git SHA (plus `.dirty` if the worktree has uncommitted changes, or `+nogit` if git is unavailable), and writes it to `VERSION` and `scripts/_version.py` inside the archive (both listed in `EXPECTED_MANIFEST`). The build never writes to the source tree: it stages in a temporary directory and moves the finished zip into place in one step. `python scripts/build_skill.py --out-dir DIR` builds somewhere other than `dist/`; the tests use it so they never touch `dist/`. `src/predictioneers_game/__init__.py` keeps a committed placeholder (`__version__ = "0.0.0+placeholder"`) as the last fallback.

`generate_presentation.py:_resolve_skill_version()` mirrors the same dual-mode resolution as `default_template_dir()`: it loads `scripts/_version.py` from a sibling directory in the archive layout, or falls back to the installed package's metadata version (then the placeholder) for the source layout. The result is piped into the Jinja context as `skill_version` and rendered into the HTML `<head>` as `<meta name="generator">`. Don't break either side of this resolution.

### Two-file rendering contract

The presentation generator deliberately separates **model-owned output** from **prose**:

1. `model.json` — produced only by `BDMModel.export_model(all_results)`. Actor parameters, position history, scenario outcomes, model provenance, run configuration, and diagnostics. `run_config.q_rationale` is analyst-authored provenance, but it lives here because it explains the selected `status_quo_probability`.
2. `content.yaml` (or `content.json` — `load_yaml_or_json()` accepts either) — hand-authored prose. Schema spec: `skill/references/content-schema.md`. Every required section and field, with its type, is listed in `CONTENT_REQUIRED_FIELDS` / `CONTENT_OPTIONAL_FIELDS` at the top of `generate_presentation.py`, and `validate_content()` checks them all (plus scenario-key and round-count cross-checks against the model) — adding or changing a content field means updating those tables and the schema doc together. `validate_model()` type-checks every model field the degeneracy gate and the template read. `main()` runs both validators before the degeneracy gate, so exit 50 always means valid inputs and a degenerate model.

Beside the page, `main()` writes `forecast_record.json` (`build_forecast_record()`): the question, the resolution date, the bands with the model's and the two benchmarks' shares, the benchmarks' points, which forecast the page led with (`report_leads_with`: the starting median when more than half the runs move between bands, `UNSETTLED_LEAD_SHARE`), the analyst's range and confidence, provenance and an empty `outcome`, with `how_to_score`. It is what a user keeps to score the forecast later, so its `record_format` (`RECORD_FORMAT`, now 2) changes whenever a field changes meaning; `tests/test_generate_presentation.py` and `tests/test_page_smoke.py` check it.

`model.json` must expose `methodology: "scholz_2011_bdm_reconstruction"`, `run_config.status_quo_probability`, `run_config.q_rationale`, `median_positions`, `weighted_means`, `rounds`, `ever_moved`, `convergence_round`, `polarization_index`, the five run diagnostics `degeneracy_warnings`, `cautions`, `median_stability`, `median_pivot` and `tie_rule_check` (at the top level and in every scenario; the renderer rejects files without them, because engines before 0.7.0 skipped some of these checks), and `scenarios`; it may also expose `q_sensitivity` after `run_q_sensitivity()` is called; each row carries its run's `polarization_index`, `degeneracy_warnings`, `cautions` and `median_stability`, which the renderer requires; it prints a row's degeneracy warnings and unsettled median as cautions (what the page flags), never blocks. `export_model()` also writes `engine_version` and, per scenario, `changes` and `median_positions`, so the export can re-run every scenario; the renderer accepts files without them. Treat `median_positions` / each scenario's `prediction` as the BdM forecast. `median_positions[0]` and `weighted_means[0]` are the two benchmarks the page and the forecast record set beside it (the ensemble's `benchmark_shares` places each draw's pair in the bands; the renderer accepts files without them), and later `weighted_means` are a diagnostic. If `run_config`, diagnostics, `q_sensitivity`, or scenario exports change, update `generate_presentation.py`, `presentation.html.j2`, `tests/test_generate_presentation.py`, `tests/test_bdm_engine.py`, and `skill/references/content-schema.md` together.

The Jinja template (`presentation.html.j2`) uses `StrictUndefined` and `autoescape=False`. Missing context keys raise; HTML in content YAML renders as-is.

### Reference documentation

`skill/references/` ships three docs into the archive, each with a distinct job:

- `content-schema.md` — schema spec for the `content.yaml` prose layer. Updating `validate_content()` requires touching this doc too.
- `methodology.md` — Scholz, Calbert & Smith (2011) reconstruction notes, ambiguity ledger, and the canonical failure-mode table in section 7 (no disagreement, total convergence, post-convergence oscillation, low polarization, unstable median, knife-edge median, tie-rule sensitivity, non-settling actors, Q-near-1 stalemate, clustered-position median rigidity, uniform-risk degeneracy, orientation sensitivity), which records who detects each mode and what makes the renderer exit 50. The engine is the only detector: `check_degeneracy()` gathers the engine's `degeneracy_warnings` (which block) and `collect_cautions()` its `cautions` (which don't), and neither re-derives a check. Consult before changing engine math. If `_detect_degeneracy()`, `_convergence_cautions()`, `_cautions()` or `_tie_rule_check()` (engine) or `check_degeneracy()` (renderer) changes, update that table, the Common Gotchas in `skill/SKILL.md`, and the README's Background paragraph together.
- `presentation-guide.md` — design rationale for the five-act interactive HTML template (interactive elements, responsive layout constraints, palette, data-integration shape).

`skill/SKILL.md` is the agent-facing workflow guide for skill *consumers*; `AGENTS.md` (this file) is the contributor view of the same project.

### BDM engine shape

`BDMModel` in `bdm_engine.py` holds `actors` and `scenarios` dicts. It requires explicit `status_quo_probability` and should usually receive `q_rationale`. The engine implements the Scholz, Calbert & Smith (2011) reconstruction: pairwise votes, median/Condorcet outcome, endogenous risk, expected utility, offer classification, and round movement. `alliance_probability` follows Scholz eq. (31) / appendix step 5 with a global-triple-sum denominator (the paper's literal per-contest sum yields P > 1 on the EEC-9 benchmark; see `skill/references/methodology.md` ambiguity ledger row 'Alliance-probability denominator').

Typical workflow:

1. `add_actor(...)` — once per actor
2. `create_scenario(...)` — optional, define alternative parameter sets on top of the baseline
3. `define_forecast(resolution_date, bands)` — the date the forecast resolves and the bands it is scored on (the `forecast` export)
4. `run_q_sensitivity()` — optional, sweep Q across a range to produce the `q_sensitivity` export
5. `run_ensemble(ranges=..., q_range=...)` — draw every input from its range and count the draws in each band under both tie readings, and where each draw's two benchmarks land (the `ensemble` export); needs step 3
6. `run_all_scenarios()` — returns the per-scenario results dict
7. `export_model(all_results)` — produces the `model.json` payload (`export_model_dict()` returns it as a `ModelExport` dict)

`run()` mutates a deepcopy of the model state, so the same `BDMModel` instance is safe to reuse. `export_model()` refuses results, or a cached Q sweep or ensemble, computed before the actors, Q, issue bounds, round count or (for the ensemble) band edges changed. The baseline lives under `BASELINE_KEY` (`"baseline"`), which scenario names may not use in any letter case; actor and scenario names must be unique. `polarization_index()` and `print_trajectory()` are analyst diagnostics.

## Conventions

- Python 3.12 for development (`requires-python = ">=3.12"`); the archive scripts support 3.11 and exit 60 below it. Type hints throughout (TypedDicts for engine results).
- Ruff config in `pyproject.toml` selects E,F,I,UP,B,SIM,C4,PIE,RUF,PTH,RET,ARG (with `ARG001` ignored for protocol-style unused args).
- Tests live in `tests/` (shared inputs under `tests/fixtures/`), run from `src/` via `pythonpath = ["src"]` in pytest config.
- `tests/test_page_smoke.py` is the only test that works the template's controls: it renders the sample, opens it in headless Chrome through Playwright (a dev dependency; it falls back to Playwright's own Chromium) and works every control, failing on any uncaught exception or console error. Web requests are refused, so it runs offline. Without a browser it skips, unless `PREDICTIONEERS_REQUIRE_BROWSER` is set, which CI sets. A template change that adds a control should add it there.
- `tests/test_page_colors.py` measures the sample page's colors in the same browser, with the functions in `scripts/audit_page_colors.py`: text at 4.5:1 and data marks at 3:1, against the pixels the page actually draws, on screen and in print; every mark and track printing without background graphics; and every mark, the Q chart's text and the selected round and scenario still showing in forced colors. A template change that adds a data mark should add it to `DATA_MARKS` there, and a color change must keep `skill/references/presentation-guide.md`'s palette and contrast notes in step. `make colors:audit` runs the full audit, with screenshots, when restyling.
- `evals/` holds agent evaluations: each case is a prompt for a non-interactive Claude Code session plus graders that score what it did, run with the skill and without it. `scripts/run_agent_evals.py` (`make evals`) builds the archive, unpacks it into `dist/evals/plugin/` with a `plugin.json` and a copy of `evals/`, and runs `claude plugin eval` there. Run the suite before and after a change to `skill/SKILL.md`, with the same model, and compare; `evals/README.md` lists the cases, the host requirements and what the graders can't check (a hand-read fresh-agent trial covers that). `tests/test_agent_evals.py` checks the case and grader files for free.
- `dist/` is gitignored and recreated by the build. The built `.skill` archive is reproducible (fixed `ZIP_TIMESTAMP`, deterministic modes).
- CI (`.github/workflows/ci.yml`) runs `make check` on Python 3.12 for pushes to `main` and for pull requests, then runs the built archive's scripts on Python 3.11; a second job runs the tests on 3.13 and 3.14. Pushing a `v*` tag runs `.github/workflows/release.yml`, which runs `make release:check` against the tag, runs `make check`, and publishes the archive with a `.sha256` file, a build-provenance attestation and the version's `CHANGELOG.md` section as the release notes; a last job opens the pull request that points the plugin marketplace at the new archive. Workflow actions are pinned to commit SHAs (version in a trailing comment); `.github/dependabot.yml` proposes action and uv updates weekly.

## Releases

Semantic versions. The version is `[project].version` in `pyproject.toml`, and `CHANGELOG.md` has a dated section for each release.

- **Minor**, while the version is 0.x: anything that can make a spec, content file or `model.json` that worked fail (a new required field, a stricter check, a gate that stops where the renderer went on); anything that renames or removes part of the engine API, a command-line option or a content field; and anything that can change the forecast for the same inputs (engine math, a tie rule, a detector that blocks). Additions are minor too. From 1.0, a change that can make a working input fail, or a rename or removal, is major.
- **Patch:** fixes and docs that can do none of those.

Any change a skill user can see gets an entry under `## [Unreleased]` in `CHANGELOG.md`, in the same commit, under Added, Changed, Fixed or Removed. A change that can make a working input fail or change a forecast also goes in the release's **Updating** list, which says what changes and how to check an analysis against the new version before switching. A change only this repository sees, such as a test, a script or CI, needs an entry only when it changes how the skill is released.

To cut a release:

1. Set `[project].version` in `pyproject.toml` and run `uv lock`.
2. Rename `## [Unreleased]` to `## [x.y.z] - YYYY-MM-DD`, with the day of the release, and open a new, empty `## [Unreleased]` above it.
3. Run `make check` and commit.
4. Run `make release:check`, which wants a clean tree, a dated section for the version, nothing left under Unreleased, and the plugin marketplace pointing at the previous release or later.
5. Tag `vx.y.z` on main. Pushing the tag is the user's step. The release workflow then runs `make release:check TAG=vx.y.z` and `make check`, and publishes the archive, its `.sha256`, a build-provenance attestation and the version's `CHANGELOG.md` section as the release notes. If it fails, nothing is published: fix the problem on main, then move the tag, which the user does.
6. Merge the pull request "Point the marketplace at vx.y.z", which the release workflow opens once the release has published. Plugin users get the release when it reaches main. The release commit can't point the marketplace at its own archive, because the archive records the commit it was built from. The workflow token's pull request doesn't trigger CI, so CI runs on main after the merge. If the workflow couldn't open it (the repository setting "Allow GitHub Actions to create and approve pull requests" is off), it has still pushed the branch `marketplace-vx.y.z`: open the pull request from that, or run `make marketplace TAG=vx.y.z` on main and commit the change by itself.
