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
compatibility: >
  Needs Python 3.11 or later. The model runner uses only the standard library; the report
  renderer also needs jinja2 (and pyyaml for YAML files), which `uv run` installs from the
  script's inline metadata.
---

# The Predictioneer's Game — Expected Utility Analysis Skill

This skill implements Bruce Bueno de Mesquita's expected utility model as a collaborative analytical workflow. The model predicts outcomes by treating a strategic situation as a game between rational actors with identifiable preferences, capabilities, and priorities. Use it for any situation where identifiable actors want different outcomes, hold different amounts of influence, and the result depends on their interaction: wars, trade disputes, corporate negotiations, legislative battles, standards fights, treaty talks, power struggles.

This is an unofficial, open reconstruction of the model from published work. It is not affiliated with or endorsed by Bruce Bueno de Mesquita, his firms, or the publisher of *The Predictioneer's Game*; say so if the user asks, and don't present results as his.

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
- **Let the cast span the scale.** Choose endpoints that some actor in the cast actually seeks, so positions reach close to 0 and 100. Distances are divided by the whole 0-100 range, and the only published trajectory the engine reproduces covers a cast spanning its full scale; a cast squeezed into 40-70 is outside anything validated (`references/methodology.md`, "Range normalization").
- **Fix the orientation and record it.** Keep the same outcome at 0 in every scenario. The engine is not mirror-symmetric, so relabelling the ends can change the forecast (Common Gotchas).
- Scope it to the central strategic tension: not a single narrow issue, not everything at once. Subordinate dynamics show up as actor positions.
- **Set a resolution date and map bands to events.** Agree on a calendar date by which the question resolves, and map 3-5 bands of the spectrum to events an observer could check on that date. Rounds are bargaining steps, not time: round 8 is not a date. Without a date and bands the forecast can never be scored, and the model reports its answer as the share of runs in each band. Both go in the spec (Step 4) as `resolution_date` and `bands`: each band has `low`, `high`, a short `label` and a `description` of what an observer would see, and together they cover 0-100 without gaps. A value on an edge counts in the upper band, so set edges between actors' positions where you can. Put the date in the master question too ("Where will X stand on the 0-100 scale on 2027-06-30?").

Ask the user what core decision or outcome to predict, define the spectrum together, and agree on it before going on.

### Step 1.5: Choose Q

The status quo probability `Q` is an explicit judgment about how likely the current state is to hold if actors do not challenge each other. Bands (this skill's heuristic, not a published calibration): `0.3-0.5` active crisis or collapsing equilibrium; `0.6-0.8` moderate status-quo bias or institutional drag; `0.9-1.0` entrenched inertia or very costly disruption. Published applications differ: BDM (1985) assumes `Q = 1.0`; BDM & Lalman (1986) and BDM (2009) use `Q = 0.5` as a maximally uncertain prior. Below `Q = 1` the model also weighs what each actor expects from leaving a rival alone, a part no published trajectory tests (`references/methodology.md`, "Evidence base"); choose Q for the situation, not to avoid it.

Q describes how sticky the bargaining is, not the legal default. If the current arrangement lapses by itself on a date (a sunset clause, an expiring pilot), the model can't represent "deadlock means X": place the lapse outcome on the spectrum, say in the rationale how the deadline bears on stickiness, and add a caveat that a deadlock ends there.

Propose a value with a rationale and ask the user to confirm it. The rationale appears in full in the report, so make the case in 50-200 words: what the status quo is, what supports stickiness, what supports fragility, and why this value rather than a higher or lower one. Agree on a range of values you find plausible too (`q_range`, such as `[0.35, 0.65]`; `[Q, Q]` only if you are sure): the model draws Q from it.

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

Work through primary actors first, then secondary ones. Present a table with a range for every value (e.g. "70-75"), sharpen them into point estimates with the user, and keep both: the spec needs each range, and the model's headline shares depend on how wide the ranges are. Give the range you believe, `[v, v]` only when you are sure; never narrow one to look decisive or widen one to hedge. Run the numbers once the user confirms the set. These are informed estimates, not measurements; say so, and say that the model's value is in structural dynamics, not decimal precision.

### Step 4: Write the Spec and Check the Baseline

Write the inputs to `spec.json`. `assets/example-spec.json` is a complete example, and `python3 <skill-dir>/scripts/run_model.py --help` lists every key. The spec needs `resolution_date` and `bands` (Step 1), `status_quo_probability`, `q_rationale` and `q_range` (Step 1.5), and the actors. Each actor needs `name`, `position`, `capability`, `salience`, a `position_range`, `capability_range` and `salience_range` (`[low, high]` around the value), and `rationale`, and may set `color` (`#rrggbb`). The rationale, one to three sentences of evidence, is what readers see when they hover over the actor. Scenarios (Step 6) go in the same file.

```bash
python3 <skill-dir>/scripts/run_model.py spec.json -o model.json
```

The runner needs only the standard library (a YAML spec also needs pyyaml). It lists every problem in the spec and exits 20 if there are any; otherwise it runs the Q sweep, the ensemble (200 draws of every input from its range: seconds for a small cast, up to a minute for a large one), the baseline and each scenario (8 rounds unless `num_rounds` is set), writes `model.json`, and prints a JSON summary. Read the summary: `runs` has an entry for `baseline` and each scenario.

Before the dynamics, present `influence_shares` (each actor's capability × salience as a share of the total: who dominates) and the two benchmarks in `runs.baseline.benchmarks`: the starting median (round 0, before any bargaining) and the weighted mean of the starting positions (capability × salience weights: the compromise model). They are forecasts that skip the bargaining rounds, and Step 7 sets the model's answer beside them. If they look wrong to the user, write down why and check the parameters against evidence, not against the answer you expect: change a value only for a reason you could put in its rationale, and say in the caveats what changed after a result was seen.

### Step 5: Read the Results and Diagnostics

The runner has played out the rounds under the Scholz, Calbert & Smith (2011) reconstruction of the model, with Bueno de Mesquita's own 1985 formula in the one place the paper departs from it; `references/methodology.md` explains the mechanics (sections 3 and 4) and the interpretive choices (section 5). Present the trajectory (`median_positions`, round 0 first), the final median (`prediction`, the forecast), and who moved most and why (`rounds[*].accepted_offers` in `model.json` records who moved toward whom).

Read `ensemble`, the model's answer across your ranges: `band_shares` gives each band's share of the draws that land there: a draw lands in a band when its median settles there, or when it never settles but keeps moving inside the band through the extra rounds. `between_bands` is the share whose median keeps crossing a band edge, so the model can't place it. `baseline_band_share` is how many draws land in the point forecast's band; under half means the point forecast is a minority outcome, so say so. Each band's row also gives the two benchmarks' shares (`starting_median`, `weighted_mean`): where the same draws land without the bargaining rounds. `benchmark_bands` names the band each of the baseline's benchmarks lies in. Each draw varies every estimate on its own, so errors in different estimates partly cancel: an error shared by several estimates (sources that overrate a whole camp) is not in the shares, and Step 6 tests it. Step 7 starts from these shares.

**One reading, with a guard.** The model's shares come under two readings of a tie rule the paper leaves open, `engine` and `strict`. The engine's utilities score that tie the same either way, so `readings_agree` should be true, the two columns equal, and you quote one set of shares. If `readings_agree` is false, something unexpected happened: tell the user, and wherever you quote the model's shares, give both readings side by side, never one as the model's answer.

Check, for the baseline and each scenario:
- **`degeneracy_warnings`.** If not empty, the final median is not a forecast yet. Common Gotchas says what each warning means and what to do.
- **`cautions`.** These don't invalidate the run; they limit how much the median can bear, or say that only you can judge it. Common Gotchas covers each code; Steps 6 and 7 say how to report them. Also read `median_pivot.slack_share`, the share of total effective power between the median and moving: a few percent marks a near-threshold result even with no caution, because the knife-edge test tries only 5-point changes.
- **`tie_rule_check`.** Each run was re-run under the other reading of the tie rule, as the same guard: `sensitive` should be false. If it is true, treat it as above: `strict_min`-`strict_max` is the median under that reading, one value when `strict_stable` and otherwise a span to report as a span wherever you quote it, never as its last value.
- **`ever_moved`, `max_shift_by_round`, `convergence_round`.** If nobody moved, the run is an immediate stalemate, not a convergence; with a high Q, revisit the rationale. If `converged` is false, actors were still moving in the last round. When the median holds anyway (`median_stability.stable`), report it, but say which actors never settled and that their final positions are a snapshot.
- **`distinct_final_positions`.** A meaningful result usually has at least 3. With fewer, the actors have split into camps: find in `model.json`'s `position_history` the round and the move that decided which camp holds the median, say so in the prose, and treat a late jump by a single actor as fragile.
- **`risk_degenerate_rounds`.** If not empty, uniform security scores forced neutral risk; check whether the parameters are too uniform.
- **`orientation_check`.** `mirrored_prediction` is the forecast with the axis reversed, already mapped back onto your axis. If it differs from `prediction` by more than 5 points, report both, and widen the range or lower the confidence (`range_inputs` counts it).
- **Alliance probabilities** for contests that matter: re-run with `--pair "Actor A" "Actor B"` (repeatable). Read `alliance_round1` comparatively: absolute values are tiny by construction (`p_ab + p_ba <= 0.5` for actors at different positions; two actors at one position, or a cast with no effective power, get the neutral 0.5 each, meaning no contest), and `share_for_a` is the share of weighted support in the contest on A's side.

**Custom analyses.** For anything the runner doesn't cover, import the engine:

```python
import sys
sys.path.insert(0, "<skill-dir>/scripts")
from bdm_engine import BDMModel

model = BDMModel(status_quo_probability=0.5, q_rationale="...")
model.add_actor("Incumbent", position=10, capability=80, salience=95,
                color="#b54a4a", rationale="...")
model.create_scenario("Spoiler escalates", changes={"Spoiler": {"capability": 50}})
model.define_forecast("2027-06-30", bands)  # the spec's bands
model.run_q_sensitivity(num_rounds=8)  # before export_model, same num_rounds
model.run_ensemble(8, ranges={"Incumbent": {"position": [5, 15], ...}}, q_range=[0.4, 0.6])
results = model.run_all_scenarios(num_rounds=8)
model_json = model.export_model(results)
```

### Step 6: Sensitivity Analysis

**This step is mandatory.** Add 3-5 scenarios to the spec's `scenarios` list and re-run. Each changes 1-3 parameters, represents a plausible "what if", and has a one-sentence premise: escalation (an actor gains capability or salience), collapse (a major actor's capability drops), intervention (a secondary actor becomes primary), alliance shift (an actor changes position). Names must be unique; `baseline` is reserved. Before reading a scenario as having no effect, check its trajectory: the bargaining can undo a change in the first round, which is a finding in itself.

**Test a shared error.** If several estimates rest on the same sources or the same judgment (one camp's capabilities all read from the same officials, say), make one scenario move them together: each actor in the camp by the same amount in the same direction, about as far as their ranges reach (this scenario may change more than 3 parameters). The ensemble can't show this error, because it draws every estimate on its own. Test each shared source this way, not only the one you expect to be harmless: in the sample, a shared error in the loyalists' capability moves the outcome from 50 to 60, still inside its band, and one in the rebels' salience leaves it at 50. Report, for each, whether it moves the outcome out of its band. These scenarios count among the 3-5; run any that don't fit in a copy of the spec, as for thresholds below.

**Q sensitivity.** The runner re-runs the baseline actors at Q ± 0.2 (`q_sensitivity`). Two neighboring values cannot show that a forecast is independent of Q, and the median can move non-monotonically. Before calling a result "not Q-dependent", sweep a grid by setting `q_sensitivity_deltas` (for example, to cover Q = 0.3 through 0.9). Each row carries its run's `degeneracy_warnings`, `cautions` and `median_stability`: a neighbor with a degeneracy warning or an unsettled median doesn't test robustness, so don't let it set an end of the range, and say that you left it out (`range_inputs.left_out` lists them; for a neighbor, the renderer prints only these two).

**Report thresholds, not flips.** `median_pivot.flips` lists the one-actor 5-point changes that move a run's median at the starting or the final positions. They are static checks and don't say where a changed run would settle. The caution says which median they move: a change that moves only the starting median leaves the final positions' median alone but starts the bargaining somewhere else, and only a scenario shows where that ends. If a scenario raises `KNIFE_EDGE_MEDIAN` (or has a small `slack_share`), bracket the pivotal parameter with scenarios a few values either side, in a copy of the spec run to a separate output (for example `-o thresholds.json`), so the report keeps its 3-5 scenarios. Put every bracket in that one copy and run it in the foreground: a run takes seconds, and a background job can finish after your reply and replace it where no one is watching the session. Report the tipping point: "if X's capability rises above about 50, the outcome moves from 50 to 60" is a finding; "in the intervention scenario the outcome is 60" is not, when a 5-point change undoes it. If the brackets show no single tipping point (the outcome jumps back and forth as the value rises), say the outcome is sensitive to that actor without a clean threshold, give the values you ran, and let it lower your confidence rather than quoting one bracket.

### Step 7: Synthesize and Present

Produce a predicted range (not a single number) with a confidence estimate, what the range means concretely, the key structural insight, and what could invalidate it.

- **Start from the band shares, beside the benchmarks.** The report opens with them (unless most runs never settle: see below), so the synthesis does too: which band holds most runs (`ensemble.band_shares`), how many move between bands (`between_bands`), and where the two benchmarks put the same draws (each band's `starting_median` and `weighted_mean`). Describe the model by its shares, not by the baseline run, and don't call a band the main alternative when its share is small. If the point forecast's band holds under half the runs, the point forecast is a minority outcome: say so before quoting it. The shares are the model's answers across your ranges, not calibrated probabilities, and with 200 draws a share near 50% is good to about 7 points either way. If `readings_agree` is false, give both readings' shares side by side (Step 5).
- **Say what the bargaining rounds add.** The benchmarks are what the inputs say without the rounds. If the rounds carry the point forecast out of the starting median's band (`benchmark_bands.starting_median`), or the model's leading band differs from the starting median's, say so, and call that move the least-tested part of the result: on one test of EU legislation (353 issues; `references/methodology.md`, "Evidence base"), the rounds didn't improve on the starting median; by average distance the weighted mean came closest, and by landing in the outcome's third of the scale the starting median did best. That is one dataset of one kind of bargaining: report it as context beside the model's answer, not as a reason to replace the answer with a benchmark, except in the case below. If the rounds leave the forecast in the starting median's band, say that too.
- **When most runs never settle, lead with the starting median.** If more than half the runs move between bands (`between_bands` above 0.5, under both readings if they differ), the rounds give no answer, and the report leads with the starting median instead: a "Without the bargaining rounds" headline naming its band and point, then the model's shares. The synthesis leads the same way. Open with the starting median's band and point, labelled as what the estimates say without the rounds, and its share of the draws (`benchmark_shares`). Then give the model's shares and how many runs never settle, then the baseline's `median_stability` swing. This is the one case where a benchmark leads, because the rounds give nothing to set beside it. The range and confidence rules below still hold: build the range from the model's outputs, cover the starting median's band or say why not, and anchor the confidence on the model's share inside the range. With most runs swinging, a band is rarely empty: don't say the runs rule out a band, or that an outcome won't happen, unless `--check-range` on the band itself gives `inside` and `crossing` both under 1%, and give those two shares when you do. A band where no run settles but some swing through is a long shot, not ruled out.
- Build the range from named model outputs: the baseline median, the Q sweep, the scenarios, the `median_stability` span, `tie_rule_check` and `orientation_check`. The summary's `range_inputs` gathers them, sets aside unusable neighbors and degenerate scenarios (`left_out`), and gives their `envelope`: start from it. Those are single runs, so check the range against the ensemble: the summary's `range_inputs.envelope_check` does it for the envelope, and `python3 <skill-dir>/scripts/run_model.py model.json --check-range LOW HIGH` (it reads the model and runs nothing) for any other range. It places each run inside, below or above the range by the median it settles at or, if it never settles, by its whole swing. If `outside_fifth` isn't empty, a fifth or more of the runs land outside the range: widen it to cover them or say in `range_label` why you leave them out. Say in `range_label` which outputs set each end. If the forecast is an actor's own starting position and that actor never moved, the range must at least cover the position range you gave that actor in Step 3.
- Emphasize direction over precision: "the outcome favors X" is more robust than "the outcome is 34.7".
- If the baseline raised `UNSTABLE_MEDIAN`, the range must cover the `median_stability` span or the prose must say why not. If it raised `KNIFE_EDGE_MEDIAN`, present the outcome as a threshold and name what tips it. If it raised `TIE_RULE_SENSITIVE` (which shouldn't happen; Step 5), the range must span both the final median and the strict reading's `strict_min`-`strict_max`, or the prose must present the outcome as depending on that modeling choice; never pick the reading whose answer you prefer.
- **When the model can't call it.** If no band holds most runs, or if the honest range covers three or more of your bands, say so plainly: the bottom line leads with what every run agrees on (a band no run lands in or swings through: `--check-range` on the band itself gives `inside` and `crossing` both under 1%; the direction from the status quo) and says the model can't choose among the rest. When most runs never settle, the starting median comes first (above), and this follows. A band's share counts only the runs placed in it, so a band can hold none while runs that never settle swing through it (`between_bands`): such a band is not ruled out, and neither is a band that holds runs, even when you leave it out of your range: say what share of the runs the range leaves out instead. If no band is empty in that sense, say the runs rule none out. Don't narrow the range or drop an input to look decisive, and set `confidence_pct` for the wide range you report. (Should the readings disagree, apply each test to both, and say so if they put most runs in different bands.) This is common (in random test casts at Q = 0.5, about a third of ranges were 50 points or wider, most of them because the median never settles; at Q = 1, about one in eight). It is a finding about how close the contest is under this model, not a failed analysis.
- `prediction.confidence_pct` is your subjective probability that the outcome falls in the range by the resolution date. The model doesn't produce it; the page labels it "Analyst Confidence" and prints under it the share of runs that land inside your range. **Anchor it on that share.** `--check-range` (above) gives it (`inside`) and the `anchor`, which is that share. (Should the readings disagree, the anchor is the midpoint of their two shares, since neither is known to be right, and holds only if neither reading is likelier; say in `confidence_note` how far apart they are; `references/methodology.md`, Section 2.) Start from the anchor and move only for what the runs can't see, naming each step in `prediction.confidence_note` with its direction and rough size, as the sample does: an error shared across a camp (the Step 6 tests show how far it moves the outcome), escalation, or events the model doesn't represent. Most of these lower confidence. More than 10 points above the anchor needs a specific reason the model can't see that makes the range likelier; the renderer warns when you go that far. The anchor keeps the number reproducible: the same range on the same model starts from the same place. In the synthesis, give the share and the anchor next to your confidence, and do the same for any other probability you give for a range or band, such as your own lean.
- Separate what the model shows from editorial judgment, and note the model's limits: static capability, no escalation thresholds, no domestic politics, smooth concessions.
- Don't cite accuracy rates for Bueno de Mesquita's models or base confidence on them: those figures describe his proprietary models with expert-panel inputs, come from non-peer-reviewed accounts, and don't carry over to this reconstruction or to web-researched inputs. This reconstruction has no published out-of-sample validation; the one unpublished test, on EU legislation, found the bargaining rounds didn't improve on the starting median (`references/methodology.md`, "Evidence base").
- Timestamp the analysis; the findings are perishable.
- **Make it scoreable.** The renderer writes `forecast_record.json` (Step 8): the question, the date, the bands with the model's and the benchmarks' shares, the benchmarks' points, your range and confidence, the provenance, and an empty `outcome` to fill in after the date, with how to score the model and the benchmarks alike. The final response restates the master question with its resolution date, then gives the bands with the model's shares and the benchmarks' beside them, the range, `confidence_pct`, the final median and the skill version, and points to the record. When most runs never settle, it gives the starting median's band and point first, right after the question and before any table of shares, as what the estimates say without the bargaining rounds; the baseline's last value and swing then stand in for the final median.

Present the synthesis in chat and get the user's confirmation before Step 8. It becomes `prediction.bottom_line`, `prediction.items`, `prediction.caveats` and `dynamics_section.key_finding`.

### Step 8: Produce the Interactive Presentation

The renderer combines `model.json` with your prose into a single-file HTML data journalism piece. Do not hand-write HTML or edit `templates/presentation.html.j2` for one analysis; the template's design and the consistency across analyses are deliberate.

1. **Write the content file.** Read `references/content-schema.md` first: it specifies every field and the voice. Write `content.yaml`, or `content.json`, which needs one less dependency. Include one round narrative per round plus round 0, and at most 6 fact cards unless the user asks for more (the report also shows one tab per scenario in `model.json`, and its layout fits 5). Include at minimum these caveats: parameter uncertainty, static capability, missing escalation thresholds, perishability, and the Step 0 caveat if it applies.

2. **Run the renderer.**
   ```bash
   python3 <skill-dir>/scripts/generate_presentation.py model.json content.yaml -o presentation.html
   ```
   - **Exit 60:** jinja2 (or pyyaml, for YAML content) is missing. Run `uv run <skill-dir>/scripts/generate_presentation.py ...` (uv installs both from the script's inline metadata), or `uv run --with jinja2 --with pyyaml python ...`, or a virtual environment. Don't use `pip install --user` or `--break-system-packages`.
   - **Exit 20:** fix every listed problem and re-run. A `model.json` from an engine older than 0.8.0 has no ensemble: add `resolution_date`, `bands`, `q_range` and the actor ranges to the spec (Steps 1 to 4) and re-run `run_model.py`.
   - **Exit 50:** a run has `degeneracy_warnings`. Don't edit the model to get past the gate; for `NO_DISAGREEMENT`, if the actors really agree, stop and tell the user there is nothing to forecast.
   - Cautions don't block: each prints as `CAUTION:` and appears on the page.
   - `WARNING:` lines are about the content and don't block either: an unknown key, a range that excludes the final median, a range with a fifth or more of the runs outside it, or a confidence more than 10 points above its anchor (Step 7). Fix the content, or make sure `range_label` or `confidence_note` says why.
   - The renderer also writes `forecast_record.json` next to the page (`--record PATH` to put it elsewhere; exit 40 if it can't write it), and the page offers the same file as a download.

3. **Verify.** If you re-ran the model after drafting, re-check every number the prose quotes against the new `model.json`. If you can run a browser (a browser tool, or headless Chromium via Playwright; `references/presentation-guide.md`, "Checking a render", has a recipe), check that the band shares under the title match the summary's `ensemble.band_shares` and the line under them gives `runs.baseline.benchmarks`, the actor rows fill in, the round stepper and scenario tabs work, and the footer shows the version, timestamp, Q and working `model.json` and forecast record downloads. If you can't, say plainly that interactivity was not checked and tell the user what to look at. Never report a check you did not run.

4. **Hand over the files.** If you have a tool that presents files to the user (such as `present_files`), save `model.json`, the content file, `presentation.html` and `forecast_record.json` where it can serve them (on Claude.ai, `/mnt/user-data/outputs/`) and present them. Otherwise give their absolute paths. The final response closes with the scoreable summary from Step 7, the skill version included (the record's `provenance.skill_version`). Tell the user to keep the record: after the resolution date, they fill in its `outcome` and score the forecast as its `how_to_score` says.

## Common Gotchas

- **Q is not a default.** `status_quo_probability` is required; endpoint values `0.0` and `1.0` need extra justification (the runner lists the engine's warning under `notes`).
- **`NO_DISAGREEMENT` (blocks): nothing to forecast.** The actors start at one position, or nearly so (polarization below 0.05). Check the positions; if they're right, tell the user.
- **`TOTAL_CONVERGENCE`: judge it, don't edit it away.** Actors who started apart end at one position: a real consensus around a dominant actor, or a bloc facing no modeled opposition (common in casts under 6). If an actor with real leverage who would resist is missing, add it and record why; never change the list just to clear the caution. If the consensus looks genuine, it is the forecast: say why.
- **`POST_CONVERGENCE_OSCILLATION` (blocks): apparent convergence didn't hold.** Positions settled, then moved again, so the final positions are not a forecast. Compare neighboring Q values and check for an omitted or double-counted actor.
- **`LOW_POLARIZATION`: near-agreement.** Actors who started apart end nearly agreed (`polarization_index` below 0.05). Judge it like total convergence.
- **`UNSTABLE_MEDIAN`: the final median is a snapshot.** Scholz et al. found the results "do not stabilise"; more rounds move this median by over 5% of the scale. Report the `median_stability` span. Changing the round count to clear it is the same mistake as editing actors.
- **`KNIFE_EDGE_MEDIAN`: a 5-point change to one actor moves the median.** The median is the effective-power weighted median, so it flips when either side reaches half the power. Report the threshold (Step 6).
- **`TIE_RULE_SENSITIVE`: the forecast depends on an open tie rule.** The engine scores that tie the same either way, so this shouldn't appear; if it does, the difference is unexpected: report both readings (Step 7) and say so.
- **Warnings block, cautions don't.** The renderer refuses runs with `degeneracy_warnings` and shows cautions next to the forecast. The other failure modes (non-settling actors, Q-near-1 stalemate, clustered-median rigidity, uniform-risk degeneracy, orientation sensitivity) are analyst checks read from the Step 5 diagnostics; `references/methodology.md` section 7 lists every mode and who detects it.
- **Orientation matters.** The compromise rule favors offers toward 0, so the model is not mirror-symmetric; see `orientation_check`.
- **A median that never moves.** Many actors at one waypoint can hold the median while the weighted mean moves. The forecast is then the starting median, one of the two benchmarks. Say so rather than presenting the trajectory as movement.
- **Round 0 is the starting state** in every trajectory.

## Success Criteria / Output Contract

The analysis is complete only when:
- The spectrum, Q and rationale, actors and estimates were confirmed with the user, or committed when they deferred (with the Step 0 caveat).
- The baseline, Q sensitivity and 3-5 scenarios were run, and `model.json` came from `scripts/run_model.py` or `BDMModel.export_model()`, not by hand.
- The content follows `references/content-schema.md`, includes the required caveats, and quotes only numbers that match the final `model.json` or, for thresholds, the threshold runs (Step 6).
- `presentation.html` was rendered by `scripts/generate_presentation.py` without errors and without `--allow-degenerate`, and every printed caution is reflected in the prose.
- Interactivity was checked in a browser, or the final response says it wasn't.
- The final response gives the master question with its resolution date and bands, the model's share of runs in each band (both readings if they differ) beside the two benchmarks' shares (led by the starting median when most runs never settle), whether the bargaining rounds move the forecast out of the starting median's band, the range, confidence, key drivers, caveats, any calls made without review, and the files, `forecast_record.json` among them.

## Important Principles

**Take the time each step needs.** The value is in the method: search before estimating, reason about each actor, run every diagnostic and scenario. If the user wants to skip a step, say once what it protects against, then let them choose; if they choose speed, commit sensible values, label the result lower-confidence, and follow Step 0.

**Collaborate.** The user has domain knowledge you lack; ask for it on actors, estimates and gut checks.

**Be honest about uncertainty.** The model is a thinking tool, not an oracle: "the model suggests", not "the model proves".

**Use it responsibly.** Rationales about named individuals stick to their public conduct and statements, with sources; don't speculate about private lives, health or legal exposure. Election and violence forecasts carry a caveat that the result is a structured opinion, not a poll or an intelligence product. Decline to use the model to plan coercion, intimidation or harm, or to target private individuals. The model has no escalation thresholds, so it must not inform operational decisions in an armed conflict.

**Attribution.** Suggest the user credit themselves "with Claude (Anthropic)"; this is a collaborative product.

## File References

- `scripts/run_model.py` — runs a spec, writes `model.json`, prints the diagnostics. Standard library only.
- `assets/example-spec.json` — a complete spec: the 10-actor sample with its date, bands, ranges, rationales and four scenarios, two of them errors shared across a camp.
- `scripts/bdm_engine.py` — the engine, for custom analyses. Standard library only.
- `scripts/generate_presentation.py` — renders `model.json` and the content file to HTML, and writes `forecast_record.json`.
- `templates/presentation.html.j2` — the report template. Don't modify it per analysis.
- `references/content-schema.md` — content fields and writing guidance. Read before Step 8.
- `references/methodology.md` — the math, the ambiguity ledger and the failure modes.
- `references/presentation-guide.md` — design rationale for the five-act report. Optional.
