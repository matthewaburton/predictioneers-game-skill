# predictioneers-game-skill

<p align="center">
  <img alt="The Predictioneer's Game Skill" src="docs/img/hero/hero-1824x768.png">
</p>

> **Unofficial.** This project is an independent, open reconstruction of a
> published model. It is not affiliated with or endorsed by Bruce Bueno de
> Mesquita, his firms, or the publisher of *The Predictioneer's Game*.

## Introduction

### "How does this end?"

The `predictioneers-game` skill is an [Agent Skill](https://agentskills.io/)
(and Python toolkit) for taking that question seriously when it's asked about
a real-world multi-actor strategic situation such as a war, trade negotiation,
corporate power struggle, or legislative battle.

Most public talk about complex strategic situations (wars, negotiations,
regulatory fights, succession battles) is based on vibes: it's anchored on the
loudest voice or the most recent headline, projected through whoever the analyst
sympathizes with. This skill offers a way of thinking about the same things, but
with structure and diligence. Every actor is named. Every capability and
salience estimate is visible on the page. Every prediction is run through
sensitivity analysis that you can audit. You don't have to trust the output; you
can argue with it, parameter by parameter.

In *The Predictioneer's Game* (2009), Bruce Bueno de Mesquita describes
applying versions of this model for government and corporate clients; his own
implementation isn't public. This repo ships the open-literature
reconstruction: the same shape of math, with its interpretation choices
documented and its failure modes named.

The `predictioneers-game` skill walks you through the analysis end-to-end and
hands back a single-file, interactive piece of data journalism, readable by
a lay audience, and auditable by a peer. Read the engine, audit the assumptions,
then point it at a situation you care about. The skill takes care of the rest.

See the [screenshots page](docs/screenshots.md) for examples of the rendered
HTML output.

### Intended Audience

**Strategy analysts and consultants** working on multi-stakeholder situations
(*e.g.*, M&A, regulatory negotiations, partnership disputes, organizational
power struggles).

**Journalists and policy writers** who want a publishable analytical piece
backed by an auditable model, not just argument by anecdote.

**Researchers, students, and instructors** looking for a working
open-literature implementation of BDM that can be read, taught, or extended.

**Agent and skill builders** interested in a worked example of a non-trivial
Claude Skill that performs end-to-end structured analysis.

### Background

The original predictive model is described in Bueno de Mesquita's 2009 book
[*The Predictioneer's Game: Using the Logic of Brazen Self-Interest to See and Shape the Future*](https://www.goodreads.com/book/show/6637965-the-predictioneer-s-game).
The predictive engine within the `predictioneers-game` skill implements the
mature open-literature reconstruction described by Scholz, Calbert & Smith in
their 2011 paper [*Unravelling Bueno De Mesquita's Group Decision Model*](https://www.scitepress.org/papers/2011/31215/31215.pdf).
In one place it follows Bueno de Mesquita over the paper: the utility an actor
expects from leaving a rival alone uses his own 1985 formula, which the paper
quotes and then replaces for a reason that doesn't hold.
The skill's [methodology documentation](skill/references/methodology.md)
provides details on interpretation choices for Q (status-quo probability),
zero-denominator probabilities, tie handling, and offer selection. It also
lists the known failure modes (no disagreement, total convergence,
post-convergence oscillation, low polarization, an unstable median, a
knife-edge median, tie-rule sensitivity, non-settling actors, Q-near-1
stalemate, clustered-position median rigidity, uniform-risk degeneracy, and
orientation sensitivity) so analysts know when a numerical result needs a closer look
before it is treated as a prediction. The engine detects the first seven.
Two are degeneracy warnings (`NO_DISAGREEMENT`,
`POST_CONVERGENCE_OSCILLATION`): the renderer refuses to build a report from
a flagged run unless overridden. Five are cautions (`TOTAL_CONVERGENCE`,
`LOW_POLARIZATION`, `UNSTABLE_MEDIAN`, `KNIFE_EDGE_MEDIAN`,
`TIE_RULE_SENSITIVE`): the report shows them next to the forecast, which
should then be read as a judgment call, a range or a threshold. Below Q = 1
the paper leaves open how a tie is read; under Bueno de Mesquita's formula
both readings give the same run, and every run re-checks that. The report
leads with the share of model runs, each drawing every input from the range
the analyst gave it, that land in each of the question's bands (settled
there, or still moving but never leaving the band), beside two benchmarks
that forecast from the same inputs without the bargaining rounds: the
starting median and the weighted mean of the starting positions. On one
unpublished test, 353 issues in EU legislation, the rounds didn't improve
on the starting median, so the report says whether they move the answer out
of the starting median's band, and when most runs never settle in a band it
leads with the starting median instead. Each run draws every
estimate on its own, so an error shared across a whole camp isn't in those
shares; a scenario that moves the camp together tests it. Together with the
Q sweep, the scenarios and the mirrored-axis check, that can leave a range
too wide to name one outcome; the skill then says the model can't call it
and leads with what the runs agree on. The other
five are diagnostics the analyst checks by hand.

### Agent Skill Packaging

Packaging the model as an Agent Skill rather than only a library is deliberate.
`SKILL.md` walks the agent and user through an eight-step collaborative
analysis: defining a policy spectrum, choosing the status-quo probability value
Q, identifying 8-10 leveraged actors, estimating position/capability/salience,
running eight rounds of pairwise confrontation, exercising sensitivity
scenarios, and producing an interactive five-act HTML presentation. The
discipline of the workflow matters as much as the math.

The repository ships in two layouts: a Python source tree under
`src/predictioneers_game/` for development and testing, and a flat `.skill`
archive (built via `scripts/build_skill.py`) that an agent imports to gain the
workflow. The archive is reproducible (pinned ZIP timestamps and modes) and
version-stamped from Git at build time. A committed worked example under
`examples/sample/` exercises the full pipeline; `make sample` regenerates a
10-actor factional-crisis demonstration with alternative scenarios and a Q
sweep.

Rendering separates model-owned output (`model.json`, from
`BDMModel.export_model`) from analyst prose (`content.yaml`, validated
against `references/content-schema.md`). The Jinja2 template renders
both into a single HTML file with an interactive round stepper, scenario
tabs, actor tooltips backed by an actor table, a print stylesheet, and a provenance footer
carrying skill version, run timestamp, Q value, citation block, and an
inline `model.json` download. All data, styles, and scripts are embedded
in that file; the one external request is for Google Fonts. The font
stylesheet doesn't block rendering, so the page appears straight away with
system fonts if Google's servers are unreachable or slow.

**Skill name:** `predictioneers-game`  
**Python package:** `predictioneers-game` (`predictioneers_game`)  
**Python:** 3.12 or later for the package (`requires-python = ">=3.12"`); development and type checks target 3.12, and CI also runs the tests on 3.13 and 3.14. The skill archive's scripts need 3.11 or later (declared in SKILL.md's `compatibility` field); below that they exit with code 60 and say so, and CI runs them on 3.11.  
**Dependencies at run time:** the engine and `run_model.py` use only the standard library. The renderer needs jinja2, plus pyyaml for YAML content; each script declares its dependencies inline (PEP 723), so `uv run scripts/generate_presentation.py ...` works without installing anything first.

## Repository Layout

This repo has two layouts:

| Layout                      | Purpose                                                         |
|-----------------------------|-----------------------------------------------------------------|
| **Source tree** (this repo) | Development, tests, packaging                                   |
| **`.skill` archive**        | Import into Claude.ai or Claude Code (see Installing the Skill) |

```
predictioneers-game-skill/
├── src/predictioneers_game/   # Python package
├── skill/                     # Skill source (SKILL.md + references)
├── scripts/build_skill.py     # Builds dist/predictioneers-game.skill
├── scripts/build_sample.py    # Builds dist/sample/ by running run_model.py and the renderer
├── .claude-plugin/            # Claude Code plugin marketplace (installs the release archive)
├── examples/sample/           # Committed inputs for `make sample` (spec.json, content.yaml)
├── tests/
├── dist/                      # Built archive + generated sample (gitignored)
├── Makefile                   # Dev targets (see `make help`)
├── pyproject.toml             # Package metadata + `predictioneers-run` / `predictioneers-render` entrypoints
├── AGENTS.md                  # Contributor / agent guidance (CLAUDE.md is a symlink)
└── LICENSE
```

After import, the skill exposes paths like `scripts/bdm_engine.py` and
`references/content-schema.md`, **not** `src/...`.

## Quick Start (Development)

```bash
# Install uv: https://docs.astral.sh/uv/
make setup
make test
make build
```

The build outputs `dist/predictioneers-game.skill`. See [Installing the
Skill](#installing-the-skill) below for how to load it into Claude.ai or
Claude Code.

Run `make` or `make help` to see all available development targets.

## Installing the Skill

After `make build`, you have a portable archive at
`dist/predictioneers-game.skill`. Load it into whichever surface you use.

### Claude.ai (web app or desktop chat app)

The web app at [claude.ai](https://claude.ai) and the Claude desktop chat app
(macOS/Windows) share the same Plugins page.

1. **Enable code execution.** On Free, Pro, Max, and Ultra plans:
   **Settings → Capabilities → Code execution and file creation** (called
   **Create and edit files** in the newer Settings layout). On Team and
   Enterprise plans, an owner checks that code execution and Skills are both
   enabled under **Organization settings → Plugins & skills → Policy** (on by
   default for Team).
2. Open **Plugins** in the sidebar (or go to claude.ai/plugins), click
   **Add**, then **Upload plugin**.
3. Select `dist/predictioneers-game.skill`, or the `.skill` file you
   downloaded from a [GitHub release](https://github.com/matthewaburton/predictioneers-game-skill/releases).
   It uploads as it is: no need to unzip it or rename it to `.zip`. The
   preview shows the skill's name and the start of its description; click
   **Upload**.
4. Make sure the skill is turned on. It's now available in any new chat.

If your account shows **Customize** rather than **Plugins**, use **Customize
→ Skills**, then **+**, **Create skill** and **Upload a skill**.

To update to a new release, delete the old copy first, since claude.ai has no
in-place update and two skills can't share a name: turn it off, click **…**
next to the toggle, then **Delete**. Then upload the new file.

What changed in each release, and what to check when updating, is in
[CHANGELOG.md](CHANGELOG.md).

Each release also lists a `.sha256` checksum and carries a build-provenance
attestation. To check that a downloaded archive was built from this repository
by its release workflow, run (with the file name you downloaded):

```bash
gh attestation verify predictioneers-game-v0.7.0.skill \
  --repo matthewaburton/predictioneers-game-skill
```

These steps follow Anthropic's [Use skills in
Claude](https://support.claude.com/en/articles/12512180-use-skills-in-claude)
help article and the upload page as of December 2026. Menu names change; if
these don't match what you see, follow the article.

Trigger it by asking a question that fits the skill's description. For example,
*"How does a contested merger between two regional hospital systems play out?
Use the Predictioneer's Game skill."*

Skills you turn on in Claude.ai can also load in Claude Code when you sign in
to it with the same Claude account; the help article lists the version and
sign-in requirements. Otherwise, install separately on each surface you use.

### Claude Code (CLI or IDE extensions)

**As a plugin.** This repository is a Claude Code plugin marketplace. Its one
plugin is the published release archive, checked against the SHA-256 the
marketplace records. In a Claude Code session:

```
/plugin marketplace add matthewaburton/predictioneers-game-skill
/plugin install predictioneers-game@predictioneers-game-skill
```

From a shell, run `claude plugin marketplace add` and `claude plugin install`
with the same arguments (add `--scope project` to install for the current
project only). Restart Claude Code to load the skill.

Adding or updating the marketplace may report that some files "were checked
out as Git LFS pointer files". Those are this README's screenshots, which the
repository keeps in Git LFS. The plugin comes from the release archive, so the
notice is harmless and you don't need `git lfs pull`. To avoid it, add the
marketplace from a shell with only its own folder checked out:

```bash
claude plugin marketplace add matthewaburton/predictioneers-game-skill --sparse .claude-plugin
```

Claude Code updates plugins from third-party marketplaces only if you turn on
auto-update for the marketplace (**/plugin**, then **Marketplaces**). To update
by hand:

```bash
claude plugin marketplace update predictioneers-game-skill
claude plugin update predictioneers-game@predictioneers-game-skill
```

**From the archive.** Claude Code reads skills from a folder, not from a
`.skill` archive, so unzip first:

```bash
# User-scoped (available across all your projects)
unzip dist/predictioneers-game.skill -d ~/.claude/skills/predictioneers-game/

# Or project-scoped (available only in the current working directory)
unzip dist/predictioneers-game.skill -d .claude/skills/predictioneers-game/
```

Restart Claude Code (or reload the IDE extension) so the skill is picked up at
startup. Then trigger it the same way as on Claude.ai: by asking a question that
fits the skill's description.

## Example

To see what the skill produces, generate the bundled sample: a 10-actor
factional-crisis model with four alternative scenarios (two of them errors
shared across a camp), an ensemble of 200 runs and a Q-sensitivity sweep:

```bash
make sample
# open dist/sample/presentation.html
```

The rendered HTML opens with the model's band shares, the two benchmarks
and the analyst's call (or, when most of the model's runs never settle, with
the starting median, ahead of the shares), and ends with a provenance footer that surfaces the skill version, run
timestamp, status-quo Q, a copy-pasteable citation block, and single-file
`Download model.json` and `Download forecast_record.json` links (base64 data
URIs). The forecast record holds the question, the resolution date, the
model's and the benchmarks' shares and the analyst's range and confidence,
with an empty outcome to fill in after the date, when the model and the
benchmarks are scored alike. The page also has a
print stylesheet, so `Cmd-P` / `Ctrl-P` archives a clean snapshot.

The inputs, the analyst's `spec.json` and the hand-authored `content.yaml`,
are checked in under `examples/sample/`. The outputs (`model.json`, the
runner's `summary.json`, `presentation.html` and `forecast_record.json`) are not, since `make sample`
regenerates them deterministically (modulo the new `generated_at` timestamp).
The skill archive ships the same spec as `assets/example-spec.json`.

## Using the Python Package

```bash
uv run python -c "
from predictioneers_game import BDMModel
m = BDMModel(
    status_quo_probability=0.7,
    q_rationale='Moderate status-quo bias while actors still have room to bargain',
)
m.add_actor('A', position=70, capability=80, salience=90)
m.add_actor('B', position=30, capability=60, salience=70)
r = m.run(num_rounds=8)
print(r['final_median_position'])  # primary BdM prediction
print(r['initial_weighted_mean'])  # weighted-mean benchmark (round 0)
print(r['ever_moved'], r['convergence_round'], r['polarization_index'])
"

# Or run a spec file (the format of examples/sample/spec.json): writes
# model.json and prints the diagnostics as JSON
uv run predictioneers-run examples/sample/spec.json -o model.json

# Render HTML from model JSON + content YAML
uv run predictioneers-render model.json content.yaml -o presentation.html
```

## Skill Workflow (Archive Paths)

Inside the imported skill, run from your working directory (`<skill-dir>` is
where the skill is installed):

1. Write the analyst's inputs to `spec.json` (`assets/example-spec.json` is a
   complete example), then run
   `python3 <skill-dir>/scripts/run_model.py spec.json -o model.json`. It
   validates the spec, runs the Q sweep, the ensemble (every input drawn from
   the range the analyst gave it, counting the share of runs that land in
   each of the question's bands), the baseline and every scenario, writes
   `model.json`, and prints the diagnostics. The point forecast is
   `median_positions` / each scenario's `prediction`. `median_positions[0]`
   and `weighted_means[0]` are the two benchmarks the report sets beside it;
   the later `weighted_means` are diagnostics. For custom analyses, import `scripts/bdm_engine.py`
   directly.
2. Write prose in `content.yaml` per `references/content-schema.md`.
3. Render: `python3 <skill-dir>/scripts/generate_presentation.py model.json content.yaml -o presentation.html`.
   It also writes `forecast_record.json` beside the page: keep it to score the
   forecast after the resolution date.

See `skill/SKILL.md` for the full agent workflow.

## Quality Checks

```bash
make check
```

Granular targets are available for focused checks: `make fmt:check`,
`make lint`, `make typecheck`, `make test`, and `make build`.

Run `make help` for the full list of targets (includes `make clean` to remove
generated artifacts under `dist/`, which covers both the built `.skill` archive
and any generated sample output).

## License

MIT. See [LICENSE](LICENSE).
