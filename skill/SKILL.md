---
name: predictioneers-game
description: >
  Apply Bruce Bueno de Mesquita's expected utility model to forecast how a multi-actor strategic
  situation will end: a conflict, negotiation, policy dispute, trade war, corporate power
  struggle, or legislative battle. Use when the user wants a structured or modeled prediction of
  such a situation, or mentions "Predictioneer's Game", "BDM model", "expected utility model",
  "game theory prediction", or "game theory analysis". Questions like "how does this end", "who
  wins this", or "what's the most likely outcome" about a situation with several stakeholders
  qualify when the user wants a worked analysis; for a casual question, answer briefly and offer
  this analysis. The skill walks the user through a step-by-step analysis and produces both a
  quantitative model and an interactive data journalism piece presenting the findings.
---

# The Predictioneer's Game — Expected Utility Analysis Skill

This skill implements Bruce Bueno de Mesquita's expected utility model as a collaborative analytical workflow. The model predicts outcomes by treating a strategic situation as a game between rational actors with identifiable preferences, capabilities, and priorities. Use it for any situation where identifiable actors want different outcomes, hold different amounts of influence, and the result depends on their interaction: wars, trade disputes, corporate negotiations, legislative battles, standards fights, treaty talks, power struggles.

## Paths and Outputs

Paths such as `scripts/run_model.py` and `references/methodology.md` are relative to this skill's directory: the base directory shown when the skill loads (`${CLAUDE_SKILL_DIR}` in Claude Code). Commands below write it as `<skill-dir>`. Run them from the user's working directory and write `spec.json`, `model.json`, `content.yaml` and `presentation.html` there, never inside the skill directory, which may be read-only and is replaced when the skill updates.

## Workflow

```text
- [ ] Step 0: Confirm the user wants the full analysis
- [ ] Step 1: Master question and 0-100 spectrum (confirmed)
- [ ] Step 1.5: Q and its rationale (confirmed)
- [ ] Step 2: Actor list (confirmed)
- [ ] Step 3: Position, capability, salience per actor, from sources (confirmed)
- [ ] Step 4: spec.json written, run_model.py run, baseline checked
- [ ] Step 5: Diagnostics read
- [ ] Step 6: Q sensitivity and 3-5 scenarios run, thresholds found
- [ ] Step 7: Synthesis (confirmed)
- [ ] Step 8: Content written, presentation rendered, checked, handed over
```

### Step 0: Confirm the Scope

If the user asked for a modeled or structured forecast, or named the Predictioneer's Game, BDM, or the expected utility model, go to Step 1. Otherwise answer briefly (a quick search is fine), then offer the full analysis in one line: a 0-100 spectrum, a status-quo probability, 8-10 sourced actors, sensitivity scenarios and an interactive HTML report, with several check-ins over a long session. Start Step 1 only if the user opts in.

**When the user can't or won't confirm.** If the user defers ("you decide", "just run it") at any check-in below, or no one is there to answer, make the call yourself, write down why, and keep going. Only the check-in is optional; never skip the rigor (search, per-actor reasoning, diagnostics, sensitivity runs). Add one caveat saying the spectrum, actors and estimates were not reviewed by the user or a domain expert, and list those calls in the final response.

### Step 1: Define the Master Question

Frame the situation as a single policy dimension: a 0-to-100 spectrum with concrete anchors at each end. This is the most important step; a poorly defined question produces meaningless output.

- Positions 0 and 100 must be concrete, observable outcomes, and intermediate positions must be meaningful.
- Define 3-5 waypoints (e.g. 25, 50, 75) describing what each looks like in practice.
- **Space waypoints by distance, not rank.** Utilities and compromise moves come from numeric distance, so a 10-point gap should mean roughly the same stakes anywhere on the axis. Equal spacing is a judgment to make deliberately, not a default.
- **Fix the orientation and record it.** Keep the same outcome at 0 in every scenario. The engine is not mirror-symmetric, so relabelling the ends can change the forecast (Common Gotchas).
- Scope it to the central strategic tension: not a single narrow issue, not everything at once. Subordinate dynamics show up as actor positions.

Ask the user what core decision or outcome to predict, define the spectrum together, and agree on it before going on.

### Step 1.5: Choose Q

The status quo probability `Q` is an explicit judgment about how likely the current state is to hold if actors do not challenge each other. Bands (this skill's heuristic, not a published calibration): `0.3-0.5` active crisis or collapsing equilibrium; `0.6-0.8` moderate status-quo bias or institutional drag; `0.9-1.0` entrenched inertia or very costly disruption. Published applications differ: BDM (1985) assumes `Q = 1.0`; BDM & Lalman (1986) and BDM (2009) use `Q = 0.5` as a maximally uncertain prior.

Propose a value with a rationale and ask the user to confirm it. The rationale appears in full in the report, so make the case in 50-200 words: what the status quo is, what supports stickiness, what supports fragility, and why this value rather than a higher or lower one.

### Step 2: Identify Actors

Include actors with **actual leverage**, who can impose costs on or provide benefits to others, not just those with opinions.

- Start with the primary stakeholders, then secondary actors with leverage, including mediators, spoilers, and actors with indirect leverage (economic pressure, diplomatic cover, intelligence).
- Split apparent single actors into factions when their parts want different things (executive and military; board and CEO).
- **Aim for 8-10 actors, chosen by leverage.** Fewer usually misses important players; more usually pads the list with observers. Fold lieutenants into the principal whose preferences they execute, and merge actors whose leverage runs entirely through another modeled actor.
- **Justify the list by leverage, never by how the engine behaves.** Merging or splitting actors changes forecasts, so never add, drop, or merge actors to clear a warning. If you change the list after a run, record the substantive reason and mention it in the caveats.

Ask the user for input on the list; they may know factions or hidden stakeholders that open sources miss.

### Step 3: Estimate Parameters

**Use web search** to ground every estimate in current evidence, and give explicit reasoning for each.

- **Position (0-100):** the outcome the actor prefers, from stated positions, revealed preferences and interests. Note what would be "good enough" versus ideal.
- **Capability (0-100):** issue-specific leverage over this outcome, not generic power: the costs it can impose, the benefits it can grant, whether others must bargain with it. Use the full range: 0-20 mostly symbolic; 30-50 meaningful but constrained; 60-80 a central veto or agenda-setting actor; 90-100 can largely force or block outcomes. Count derivative power (through an ally) and cheap, disruptive tools.
- **Salience (0-100):** how much the actor cares about this issue, given competing priorities and constraints. A powerful but distracted actor is effectively weak; 100 means existential.

Work through primary actors first, then secondary ones. Present a table with ranges (e.g. "70-75"), sharpen them into point estimates with the user, and run the numbers once the user confirms the set. These are informed estimates, not measurements; say so, and say that the model's value is in structural dynamics, not decimal precision.

### Step 4: Write the Spec and Check the Baseline

Write the inputs to `spec.json`. `assets/example-spec.json` is a complete example, and `python3 <skill-dir>/scripts/run_model.py --help` lists every key. Each actor needs `name`, `position`, `capability`, `salience` and `rationale`, and may set `color` (`#rrggbb`). The rationale, one to three sentences of evidence, is what readers see when they hover over the actor. Scenarios (Step 6) go in the same file.

```bash
python3 <skill-dir>/scripts/run_model.py spec.json -o model.json
```

The runner needs only the standard library (a YAML spec also needs pyyaml). It lists every problem in the spec and exits 20 if there are any; otherwise it runs the Q sweep, the baseline and each scenario (8 rounds unless `num_rounds` is set), writes `model.json`, and prints a JSON summary. Read the summary: `runs` has an entry for `baseline` and each scenario.

Before the dynamics, present `influence_shares` (each actor's capability × salience as a share of the total: who dominates), the starting median `runs.baseline.median_positions[0]`, and `runs.baseline.weighted_mean`, a naive baseline that is never the prediction. If they feel wildly wrong to the user, revisit the parameters.

### Step 5: Read the Results and Diagnostics

The runner has played out the rounds under the Scholz, Calbert & Smith (2011) reconstruction of the model; `references/methodology.md` explains the mechanics (section 3) and the interpretive choices (section 5). Present the trajectory (`median_positions`, round 0 first), the final median (`prediction`, the forecast), and who moved most and why (`rounds[*].accepted_offers` in `model.json` records who moved toward whom).

Check, for the baseline and each scenario:
- **`degeneracy_warnings`.** If not empty, the final median is not a forecast yet. Common Gotchas says what each warning means and what to do.
- **`cautions`.** These don't invalidate the run; they limit how much the single median can bear. `UNSTABLE_MEDIAN` comes with the `median_stability` `min`-`max` span, `KNIFE_EDGE_MEDIAN` with the `median_pivot.flips` that move it, `TIE_RULE_SENSITIVE` with `tie_rule_check`, and `TOTAL_CONVERGENCE` or `LOW_POLARIZATION` when actors who started apart end (nearly) together. Steps 6 and 7 and Common Gotchas say how to report them.
- **`tie_rule_check`.** Below Q = 1 the forecast can depend on a tie the paper leaves open; the runner re-ran each run under the other reading. If `sensitive` is true, `strict_min`-`strict_max` is where the median sits under that reading from the last round on: one value when `strict_stable` is true, otherwise a span it keeps swinging across, which you report as a span. On random casts most forecasts are flagged, so expect it. Also read `median_pivot.slack_share`, the share of total effective power between the median and moving: a value of a few percent marks a near-threshold result even with no caution, because the caution tests only 5-point changes.
- **`ever_moved`, `max_shift_by_round`, `convergence_round`.** If nobody moved, the run is an immediate stalemate, not a convergence; with a high Q, revisit the rationale. If `converged` is false, actors were still moving in the last round. When the median holds anyway (`median_stability.stable`), report it, but say which actors never settled and that their final positions are a snapshot.
- **`distinct_final_positions`.** A meaningful result usually has at least 3.
- **`risk_degenerate_rounds`.** If not empty, uniform security scores forced neutral risk; check whether the parameters are too uniform.
- **`orientation_check`.** If `mirrored_prediction` differs materially from `prediction`, report both and widen the range.
- **Alliance probabilities** for contests that matter: re-run with `--pair "Actor A" "Actor B"` (repeatable). Read `alliance_round1` comparatively: absolute values are tiny by construction (`p_ab + p_ba <= 0.5`), and `share_for_a` is the share of weighted support in the contest on A's side.

**Custom analyses.** For anything the runner doesn't cover, import the engine:

```python
import sys
sys.path.insert(0, "<skill-dir>/scripts")
from bdm_engine import BDMModel

model = BDMModel(status_quo_probability=0.5, q_rationale="...")
model.add_actor("Incumbent", position=10, capability=80, salience=95,
                color="#b54a4a", rationale="...")
model.create_scenario("Spoiler escalates", changes={"Spoiler": {"capability": 50}})
model.run_q_sensitivity(num_rounds=8)  # before export_model, same num_rounds
results = model.run_all_scenarios(num_rounds=8)
model_json = model.export_model(results)
```

### Step 6: Sensitivity Analysis

**This step is mandatory.** Add 3-5 scenarios to the spec's `scenarios` list and re-run. Each changes 1-3 parameters, represents a plausible "what if", and has a one-sentence premise: escalation (an actor gains capability or salience), collapse (a major actor's capability drops), intervention (a secondary actor becomes primary), alliance shift (an actor changes position). Names must be unique; `baseline` is reserved.

**Q sensitivity.** The runner re-runs the baseline actors at Q ± 0.2 (`q_sensitivity`). Two neighboring values cannot show that a forecast is independent of Q, and the median can move non-monotonically. Before calling a result "not Q-dependent", sweep a grid by setting `q_sensitivity_deltas` (for example, to cover Q = 0.3 through 0.9).

**Report thresholds, not flips.** `median_pivot.flips` lists the one-actor 5-point changes that move a run's median at the starting or the final positions. They are static checks and don't say where a changed run would settle. If a scenario raises `KNIFE_EDGE_MEDIAN` (or has a small `slack_share`), bracket the pivotal parameter with scenarios a few values either side, in a copy of the spec run to a separate output (for example `-o thresholds.json`), so the report keeps its 3-5 scenarios. Report the tipping point: "if X's capability rises above about 50, the outcome moves from 50 to 60" is a finding; "in the intervention scenario the outcome is 60" is not, when a 5-point change undoes it.

### Step 7: Synthesize and Present

Produce a predicted range (not a single number) with a confidence estimate, what the range means concretely, the key structural insight, and what could invalidate it.

- Emphasize direction over precision: "the outcome favors X" is more robust than "the outcome is 34.7".
- If the baseline raised `UNSTABLE_MEDIAN`, the range must cover the `median_stability` span or the prose must say why not. If it raised `KNIFE_EDGE_MEDIAN`, present the outcome as a threshold and name what tips it. If it raised `TIE_RULE_SENSITIVE`, the range must span both the final median and the strict reading's `strict_min`-`strict_max`, or the prose must present the outcome as depending on that modeling choice (and, when `strict_stable` is false, say the other reading doesn't settle). Never pick the reading whose answer you prefer.
- `prediction.confidence_pct` is your subjective probability that the outcome falls in the range. The model doesn't produce it; the page labels it "Analyst Confidence". Say what it rests on.
- Separate what the model shows from editorial judgment, and note the model's limits: static capability, no escalation thresholds, no domestic politics, smooth concessions.
- Don't cite accuracy rates for Bueno de Mesquita's models or base confidence on them: those figures describe his proprietary models with expert-panel inputs, come from non-peer-reviewed accounts, and don't carry over to this reconstruction or to web-researched inputs. This reconstruction has no published out-of-sample validation (`references/methodology.md`, "Evidence base").
- Timestamp the analysis; the findings are perishable.

Present the synthesis in chat and get the user's confirmation before Step 8. It becomes `prediction.bottom_line`, `prediction.items`, `prediction.caveats` and `dynamics_section.key_finding`.

### Step 8: Produce the Interactive Presentation

The renderer combines `model.json` with your prose into a single-file HTML data journalism piece. Do not hand-write HTML or edit `templates/presentation.html.j2` for one analysis; the template's design and the consistency across analyses are deliberate.

1. **Write the content file.** Read `references/content-schema.md` first: it specifies every field and the voice. Write `content.yaml`, or `content.json`, which needs one less dependency. Include one round narrative per round plus round 0, and at most 6 fact cards unless the user asks for more (the report also shows one tab per scenario in `model.json`, and its layout fits 5). Include at minimum these caveats: parameter uncertainty, static capability, missing escalation thresholds, perishability, and the Step 0 caveat if it applies.

2. **Run the renderer.**
   ```bash
   python3 <skill-dir>/scripts/generate_presentation.py model.json content.yaml -o presentation.html
   ```
   - **Exit 60:** jinja2 (or pyyaml, for YAML content) is missing. Run `uv run <skill-dir>/scripts/generate_presentation.py ...` (uv installs both from the script's inline metadata), or `uv run --with jinja2 --with pyyaml python ...`, or a virtual environment. Don't use `pip install --user` or `--break-system-packages`.
   - **Exit 20:** fix every listed problem and re-run. Regenerate a `model.json` from an engine older than 0.7.0.
   - **Exit 50:** a run has `degeneracy_warnings`. Don't edit the model to get past the gate; for `NO_DISAGREEMENT`, if the actors really agree, stop and tell the user there is nothing to forecast.
   - Cautions don't block: each prints as `CAUTION:` and appears on the page.

3. **Verify.** If you re-ran the model after drafting, re-check every number the prose quotes against the new `model.json`. If you can run a browser (a browser tool, or headless Chromium via Playwright), check that the actor rows fill in, the round stepper and scenario tabs work, and the footer shows the version, timestamp, Q and a working `model.json` download. If you can't, say plainly that interactivity was not checked and tell the user what to look at. Never report a check you did not run.

4. **Hand over the files.** If you have a tool that presents files to the user (such as `present_files`), save `model.json`, the content file and `presentation.html` where it can serve them (on Claude.ai, `/mnt/user-data/outputs/`) and present them. Otherwise give their absolute paths.

## Common Gotchas

- **Q is not a default.** `status_quo_probability` is required; endpoint values `0.0` and `1.0` need extra justification (the runner lists the engine's warning under `notes`).
- **`NO_DISAGREEMENT`: nothing to forecast.** The actors start at one position, or so close together that polarization is below 0.05. Check the positions; if they're right, tell the user there is nothing to forecast. The renderer refuses it.
- **`TOTAL_CONVERGENCE` needs a judgment, not an actor-list edit.** Actors who started apart all end at one position. That is either a real consensus around a dominant actor or a bloc facing no modeled opposition (common in casts under 6 with one dominant actor). If you left out an actor with real leverage who would resist, add it and record why; never change the list just to clear the caution. If the consensus looks genuine, it is the forecast: say why you judge it genuine.
- **`POST_CONVERGENCE_OSCILLATION`: apparent convergence didn't hold.** Positions settled, then moved again, so the final positions are not a forecast. Compare neighboring Q values and check for an omitted or double-counted actor.
- **`LOW_POLARIZATION`: near-agreement.** Actors who started apart end distinct but with `polarization_index` below 0.05. Handle it like total convergence.
- **`UNSTABLE_MEDIAN`: the final median is a snapshot.** Scholz et al. found the results "do not stabilise"; more rounds move this median by over 5% of the scale. Report the `median_stability` span. Changing the round count to clear it is the same mistake as editing actors.
- **`KNIFE_EDGE_MEDIAN`: a 5-point change to one actor moves the median.** The median is the effective-power weighted median, so it flips when either side reaches half the power. Report the threshold (Step 6).
- **`TIE_RULE_SENSITIVE`: the forecast depends on how a tie is read.** When a challenger weighs leaving alone a target that already sits at the median, Scholz et al. don't say whether the target's move counts as the challenger's success or failure. The engine reads it as success; `tie_rule_check` gives the median under the other reading, as a span when it doesn't settle. Neither has a benchmark, so report both (Step 7). It is common below Q = 1 and isn't a sign of a bad actor list.
- **Warnings block, cautions don't.** The renderer refuses runs with `degeneracy_warnings` (`NO_DISAGREEMENT`, `POST_CONVERGENCE_OSCILLATION`) and shows cautions next to the forecast. The other failure modes (Q-near-1 stalemate, clustered-median rigidity, uniform-risk degeneracy, orientation sensitivity) are analyst checks read from the Step 5 diagnostics; `references/methodology.md` section 7 lists every mode and who detects it.
- **Orientation matters.** The compromise rule favors offers toward 0, so the model is not mirror-symmetric; see `orientation_check`.
- **Clustered medians look rigid.** Many actors at one waypoint can hold the median still while the weighted mean moves. Below Q = 1 a median that never leaves its round-0 value is common, largely because of the engine's tie reading: the actor at the median is rarely challenged. The forecast is then the starting median, and the dynamics moved other actors. Say so rather than presenting the trajectory as movement, and read `tie_rule_check`.
- **Round 0 is the starting state** in every trajectory.

## Success Criteria / Output Contract

The analysis is complete only when:
- The spectrum, Q and rationale, actors and estimates were confirmed with the user, or committed when they deferred (with the Step 0 caveat).
- The baseline, Q sensitivity and 3-5 scenarios were run, and `model.json` came from `scripts/run_model.py` or `BDMModel.export_model()`, not by hand.
- The content follows `references/content-schema.md`, includes the required caveats, and quotes only numbers that match the final `model.json`.
- `presentation.html` was rendered by `scripts/generate_presentation.py` without errors and without `--allow-degenerate`, and every printed caution is reflected in the prose.
- Interactivity was checked in a browser, or the final response says it wasn't.
- The final response gives the range, confidence, key drivers, caveats, any calls made without review, and the files.

## Important Principles

**Take the time each step needs.** The value is in the method: search before estimating, reason about each actor, run every diagnostic and scenario. If the user wants to skip a step, say once what it protects against, then let them choose; if they choose speed, commit sensible values, label the result lower-confidence, and follow Step 0.

**Collaborate.** The user has domain knowledge you lack; ask for it on actors, estimates and gut checks.

**Be honest about uncertainty.** The model is a thinking tool, not an oracle: "the model suggests", not "the model proves".

**Attribution.** Suggest the user credit themselves "with Claude (Anthropic)"; this is a collaborative product.

## File References

- `scripts/run_model.py` — runs a spec, writes `model.json`, prints the diagnostics. Standard library only.
- `assets/example-spec.json` — a complete spec: the 10-actor sample with rationales and two scenarios.
- `scripts/bdm_engine.py` — the engine, for custom analyses. Standard library only.
- `scripts/generate_presentation.py` — renders `model.json` and the content file to HTML.
- `templates/presentation.html.j2` — the report template. Don't modify it per analysis.
- `references/content-schema.md` — content fields and writing guidance. Read before Step 8.
- `references/methodology.md` — the math, the ambiguity ledger and the failure modes.
- `references/presentation-guide.md` — design rationale for the five-act report. Optional.
