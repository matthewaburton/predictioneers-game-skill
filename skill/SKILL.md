---
name: predictioneers-game
description: >
  Apply Bruce Bueno de Mesquita's expected utility model to predict geopolitical, business, or
  strategic outcomes through structured game-theoretic analysis. Use when the user asks to predict
  how a conflict, negotiation, policy dispute, trade war, corporate power struggle, legislative
  battle, or any multi-actor strategic situation will end. Also trigger when the user mentions
  "Predictioneer's Game", "BDM model", "expected utility model", "game theory prediction", "game
  theory analysis", or asks questions like "how does this end", "who wins this", "what's the most
  likely outcome" in the context of a strategic situation with multiple stakeholders. This skill
  walks the user through a rigorous, step-by-step analytical process and produces both a
  quantitative model and an interactive data journalism piece presenting the findings.
---

# The Predictioneer's Game — Expected Utility Analysis Skill

This skill implements Bruce Bueno de Mesquita's expected utility model as a collaborative analytical workflow. The model predicts outcomes by treating strategic situations as games between rational actors with identifiable preferences, capabilities, and priorities.

## When to Use

Any multi-actor strategic situation where:
- There are identifiable actors with different preferred outcomes
- Actors have varying levels of influence/capability
- The outcome depends on strategic interaction, not just one actor's decision
- The user wants a structured prediction, not just speculation

Examples: wars, trade disputes, corporate negotiations, legislative battles, technology standards conflicts, treaty negotiations, organizational power struggles, election dynamics.

## Core Methodology

The model requires four components, built in strict order. **Do not skip steps or rush to numbers.** The quality of the analysis depends on the rigor of each step.

### Step 1: Define the Master Question

Frame the situation as a single policy dimension — a 0-to-100 spectrum with concrete anchors at each end. This is the most important step. A poorly defined question produces meaningless output.

**Requirements:**
- Position 0 and Position 100 must be concrete, observable outcomes — not abstractions
- The spectrum must be continuous (intermediate positions must be meaningful)
- Define 3-5 waypoint positions (e.g., 25, 50, 75) with concrete descriptions of what each would look like in practice
- **Space waypoints by distance, not rank.** The model treats positions as interval-scaled: utilities and compromise moves come from numeric distance, so a 10-point gap should mean roughly the same stakes anywhere on the axis. Place each waypoint by how far its outcome really is from its neighbors; equal 25/50/75 spacing is a judgment to make deliberately, not a default.
- **Fix the orientation and record it.** Decide which outcome is 0 and which is 100, and keep that the same in every scenario. The engine is not mirror-symmetric: its compromise rule favors moves toward 0, so relabelling the ends can change the forecast (see Common Gotchas).

**Ask the user:** "What is the core decision or outcome we're trying to predict?" Then collaborate to define the spectrum. Do not proceed until both you and the user agree the spectrum is well-defined.

**Common mistake:** Defining the spectrum too narrowly (a single issue) or too broadly (everything at once). The right scope captures the central strategic tension while allowing subordinate dynamics to be expressed as actor positions along the spectrum.

### Step 1.5: Choose Q

Choose the status quo probability `Q` before estimating actors. `Q` is not a hidden engine default; it is an explicit analytical judgment about how likely the current state is to hold if actors do not challenge each other.

**Operational bands** (this skill's heuristic, not taken from the literature):
- `0.3-0.5` — active crisis, collapsing equilibrium, or rapidly changing facts on the ground
- `0.6-0.8` — moderate status-quo bias, institutional drag, or slow drift
- `0.9-1.0` — strong status-quo bias, entrenched inertia, or very costly disruption

Published applications do not follow these bands: BDM (1985) assumes `Q = 1.0`, while BDM & Lalman (1986) and BDM (2009) use `Q = 0.5` as a maximally uncertain prior, which the bands would call an active crisis. Use the bands to structure your rationale, not as calibrated ranges.

Propose a Q value with a one-paragraph rationale, ask the user to confirm it, and commit to a value if the user defers. When constructing the model, always pass both `status_quo_probability` and `q_rationale`:

```python
model = BDMModel(
    status_quo_probability=0.7,
    q_rationale="Moderate institutional inertia, but actors retain room to bargain.",
)
```

The `q_rationale` string renders as a dedicated full-width callout in Act IV (below the run-diagnostics row), distinct from the Status Quo Probability card itself. Length is unconstrained — write the rationale that makes the case, not the rationale that fits in a card. Typical substantive rationales run 50-200 words and cover what the status quo actually is, what evidence supports stickiness, what evidence supports fragility, and why this specific Q value rather than higher or lower.

### Step 2: Identify Actors

Identify actors who have **actual leverage** to influence the outcome — not just preferences. An actor must be able to impose costs on or provide benefits to other actors.

**Discipline required:**
- Start with primary belligerents/stakeholders, then secondary actors with leverage
- Challenge whether each actor belongs: "Can this actor actually move the outcome, or do they just have an opinion?"
- Consider whether apparent single actors should be split into factions (e.g., a government where the executive and military have different interests, or a company where the board and CEO disagree)
- **Aim for 8-10 actors, chosen by leverage.** Fewer than 8 probably means you're missing important players; more usually means low-leverage observers are padding the list. Fold operational lieutenants into the principal whose preferences they execute, and merge actors whose leverage runs entirely through another modeled actor (for example, subordinate industry lobbies the principal already represents).
- **Justify the list by leverage, never by how the engine behaves.** Merging or splitting actors changes forecasts even when the merged actors share a position, so do not add, drop, or merge actors to make a warning go away. If you change the list after a run, record the substantive reason (for example, "added X, who holds a veto") and mention the change in the caveats.
- Consider mediators, spoilers, and actors whose leverage is indirect (e.g., economic pressure, diplomatic cover, information/intelligence)

**Ask the user** for input on the actor list. They may have domain knowledge about factional dynamics or hidden stakeholders that aren't obvious from open sources.

### Step 3: Estimate Parameters

For each actor, estimate three parameters. **Use web search** to ground these in current evidence — do not rely solely on general knowledge. Each estimate must have explicit reasoning.

**Position (0-100):** What outcome does this actor prefer on the spectrum?
- Ground this in the actor's stated positions, revealed preferences, and strategic interests
- Consider what outcome would be "good enough" for the actor vs. their ideal

**Capability (0-100):** How much influence can this actor bring to bear?
- Score issue-specific leverage over this outcome, not generic power. Ask what costs this actor can impose, what benefits it can grant, and whether others must bargain with it.
- Use the full range deliberately: 0-20 means mostly symbolic voice, 30-50 means meaningful but constrained leverage, 60-80 means one of the central veto/agenda-setting actors, and 90-100 means the actor can largely force or block outcomes.
- Count coercive, economic, diplomatic, informational, legal, institutional, or procedural tools only when they can plausibly move this specific decision.
- Consider both direct capability and derivative capability (e.g., an actor whose power depends on an ally)
- Consider asymmetric capabilities — cheap, disruptive tools can be disproportionately effective

**Salience (0-100):** How much does this actor care about this specific issue?
- A powerful actor who's distracted is effectively weak
- Consider competing priorities, bandwidth, and domestic constraints
- Maximum salience (100) means this is existential — the actor's survival depends on the outcome

**Process:**
1. Work through primary actors first, getting user agreement on each
2. Then secondary actors
3. Present as a table with ranges (e.g., "70-75")
4. Discuss and sharpen into point estimates with the user
5. Run the numbers only after the user confirms the parameter set

**Intellectual honesty:** These are informed estimates, not measurements. State this clearly. Reasonable analysts could assign different values. The model's value is in structural dynamics, not decimal precision.

### Step 4: Calculate Baseline

Run the naive weighted mean as a first approximation and diagnostic baseline:

```
Weighted Mean = Σ(Position × Capability × Salience) / Σ(Capability × Salience)
```

Also calculate effective influence shares (Capability × Salience as % of total) to show which actors dominate the model.

Present the baseline to the user and check it against their intuition. If it feels wildly wrong, revisit the parameters before proceeding. Do not call the weighted mean the model prediction; the mature BdM prediction comes from the median/Condorcet result after strategic interaction.

Before proceeding, sanity-check the model shape: the actor count should not be padded with low-leverage observers, the initial median should not be a surprise created by clustered actors, and the weighted mean should be treated as a naive baseline only.

### Step 5: Run Iterative Confrontation Model

Use the BDM engine script (`scripts/bdm_engine.py`) to run 8 rounds of strategic interaction. The engine implements the Scholz/Calbert/Smith mature reconstruction:

1. Calculate pairwise votes across actor positions and identify the median-voter/Condorcet outcome for the round.
2. Calculate BdM base utilities (`U_s`, `U_f`, `U_b`, `U_w`, `U_sq`) and alliance probabilities for every ordered actor pair.
3. Run a neutral expected-utility pass with `r_i = 1`, derive each actor's endogenous risk propensity, then recompute expected utilities with actor-specific risk.
4. Classify each pairwise interaction as conflict, compromise, capitulation, or stalemate.
5. Let each actor accept the enforceable offer selected by the model's deterministic offer-ordering rules.
6. Repeat for 8 rounds, recording the median/Condorcet trajectory, diagnostic weighted mean, actor positions, risk propensities, and accepted moves.

When explaining methodology, state that the implementation follows the public Scholz reconstruction and uses documented interpretation choices for `Q`, zero-denominator probabilities, tie handling, compromise/capitulation movement, and offer selection. The detailed ambiguity ledger is in `references/methodology.md`.

Present results as:
- A round-by-round trajectory showing how positions shift
- The final median/Condorcet position (the model's prediction)
- The final weighted mean as a diagnostic baseline only
- Which actors moved most and why (the narrative)

Run these diagnostics before trusting the output:
- **Check `result["degeneracy_warnings"]` first.** A non-empty list means the run hit a pattern the engine flags, so don't treat `converged` or `final_median_position` as a forecast until you know why. `TOTAL_CONVERGENCE` (every actor ends at one position) can be a real consensus or an artifact of a bloc that faces no modeled opposition; `LOW_POLARIZATION` is the near miss, with positions still distinct but barely apart; `POST_CONVERGENCE_OSCILLATION` means apparent convergence did not hold. Common Gotchas says how to handle each. The engine also emits each warning as a Python `UserWarning` at run time, so you should already have seen them in stderr.
- **Then check `result["cautions"]`.** Cautions don't make the run invalid; they say how much weight the single final median can bear. `UNSTABLE_MEDIAN` means more rounds move the median (`result["median_stability"]` gives the `min` and `max`); `KNIFE_EDGE_MEDIAN` means a 5-point change to one actor's capability or salience moves it (`result["median_pivot"]["flips"]` lists each such change). Steps 6 and 7 say how to report each.
- Check `ever_moved`; if it is `False`, the model may be reporting immediate stalemate rather than meaningful convergence.
- Inspect round-1 alliance probabilities for important dyads (helper below). Their absolute values are tiny by construction, so compare the two directions of a contest rather than reading either against a fixed range.
- Check `rounds[0]["risk_degenerate"]`; if it is `True`, uniform security scores forced neutral risk propensities.
- **Inspect final actor dispersion directly.** Print the final position for each actor. A non-degenerate result shows at least 3 distinct final positions across the actor set; a run where every actor ends at the same position is degenerate even if `converged=True`.
- Interpret `converged` together with `ever_moved` and `convergence_round`, not as a standalone quality stamp.

**Code helper for alliance probability inspection.** To verify which actors are likely to dominate which contests, inspect specific dyads:

```python
# After model.run(), inspect alliance probabilities for important pairs.
# model.actors holds initial positions (run() mutates a deepcopy), so these
# are the round-1 probabilities the dynamics start from.
key_pairs = [
    ("Actor A", "Actor B"),
    ("Actor C", "Actor D"),
]
for a, b in key_pairs:
    p_ab = model.alliance_probability(model.actors, a, b)
    p_ba = model.alliance_probability(model.actors, b, a)
    share = p_ab / (p_ab + p_ba) if p_ab + p_ba else 0.5
    print(f"  {a} <-> {b}: P(a->b)={p_ab:.4f}  P(b->a)={p_ba:.4f}  share for a={share:.2f}")
```

Interpretation: under the engine's global-triple-sum denominator (see `references/methodology.md` ambiguity ledger, "Alliance-probability denominator"), every dyad in a round shares one denominator, so `P(a->b) + P(b->a) <= 0.5` and absolute values fall steeply as actors are added. When every actor holds a distinct position, the values average exactly `1/(2n(n-1))` over the ordered pairs: about 0.006 at 10 actors, and the largest in the 10-actor sample is about 0.012. Read them comparatively. `share = p_ab / (p_ab + p_ba)` is the fraction of the weighted support in that contest that sides with `a`; values near 1 or 0 mean one side holds nearly all of it. Pairs at the same position return a neutral 0.5 sentinel and carry no information.

### Step 6: Sensitivity Analysis

**This step is mandatory.** A prediction without sensitivity testing is incomplete.

Design 3-5 scenarios that test the most important uncertainties. Each scenario should:
- Change 1-3 parameters (not more — isolate the variable)
- Represent a plausible "what if" that could actually happen
- Have a clear one-sentence premise

First run Q sensitivity, then run actor-parameter scenarios. `model.run_q_sensitivity()` re-runs the baseline actors (not the scenarios) at Q - 0.2 and Q + 0.2, clamped to `[0, 1]`; compare the median trajectory, final weighted mean, `ever_moved`, and `convergence_round`. Two neighboring values cannot show that a forecast is independent of Q, and the median can move non-monotonically as Q changes. Before writing that a result is "not Q-dependent" or "structural", sweep a grid, for example `model.run_q_sensitivity(deltas=tuple(q - model.status_quo_probability for q in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)))`. The key insight is usually about which variables matter most — and which don't.

**Report thresholds, not flips.** When a scenario moves the median, find where the outcome changes, not only that it does. Each run's `median_pivot["flips"]` lists the one-actor 5-point changes to capability or salience that move its median at the starting positions or at the final positions. These are static checks: `start_median` is the round-0 median a scenario with that change would start from, and `end_median` re-scores the final positions without re-running the dynamics, so neither tells you where the outcome would settle. If a scenario raises `KNIFE_EDGE_MEDIAN`, its result rests on a tipping point. Find it by running scenarios across the pivotal parameter (a few values either side), then say which actor and parameter tip it and at what value. "If X's capability rises above about 50, the outcome moves from 50 to 60" is a finding; "in the intervention scenario the outcome is 60" is not, when a 5-point change would undo it.

`export_model()` refuses a Q sweep that no longer matches the model: if you change an actor, Q or the round count after the sweep, run the sweep again with the same `num_rounds` as `run_all_scenarios()`. Adding scenarios after the sweep is fine. Scenario names must be unique, and `"baseline"` is reserved for the baseline run.

**Standard scenario types to consider:**
- Escalation (a major actor increases capability or salience)
- Collapse (a major actor's capability drops dramatically)
- Intervention (a secondary actor becomes a primary one)
- Alliance shift (an actor changes position)

## Common Gotchas

- **Q is not a default.** The engine requires an explicit `status_quo_probability`; endpoint values `0.0` and `1.0` are allowed but usually deserve extra justification.
- **Total convergence needs a judgment, not an actor-list edit.** When every actor ends at one position, with polarization near 0, the engine adds `TOTAL_CONVERGENCE` to `result["degeneracy_warnings"]` and emits a `UserWarning`. That can be a real consensus around a dominant actor, or an artifact of a bloc that faces no modeled opposition; small casts (under 6 actors) with one dominant actor collapse this way more often. Check whether you left out an actor with real leverage who would resist. If so, add it and record why. Do not add, drop, or merge actors just to clear the warning: that makes the forecast depend on whichever specification you tried last. If the consensus looks genuine, stop and tell the user, because the renderer refuses to build a report from a flagged run (Step 8).
- **Apparent convergence can be transient.** If positions settle and a later round moves them again, the engine adds `POST_CONVERGENCE_OSCILLATION` to `result["degeneracy_warnings"]`. The final positions are not a stable forecast. Compare neighboring Q values to see whether the instability is local to this Q, and check the actor list for an omitted or double-counted actor; don't remove actors just to stop the oscillation.
- **Near-agreement is flagged too.** If final positions stay distinct but `polarization_index` falls below 0.05, the engine adds `LOW_POLARIZATION` to `result["degeneracy_warnings"]`. Handle it like total convergence: either the actors already nearly agree, so there is little to forecast, or an actor with leverage on another side is missing. Check the actor list; don't change it just to clear the warning.
- **The final median can be a snapshot.** Scholz et al. found that the algorithm's results "do not stabilise". The engine runs the same number of rounds again on a copy and adds `UNSTABLE_MEDIAN` to `result["cautions"]` when the median moves by more than 5% of the scale. Report the `median_stability` `min`-`max` span as the forecast and make the prediction range cover it, or say why it doesn't. Changing the round count until the warning goes away is the same mistake as editing actors to clear one.
- **A median can rest on a knife edge.** The median is the effective-power weighted median, so it moves as soon as either side reaches half the power. When a 5-point change to one actor moves it, the engine adds `KNIFE_EDGE_MEDIAN` to `result["cautions"]`. Report the threshold (Step 6), not the point value.
- **Cautions don't block; degeneracy warnings do.** The renderer refuses any run with `degeneracy_warnings` (`TOTAL_CONVERGENCE`, `POST_CONVERGENCE_OSCILLATION`, `LOW_POLARIZATION`) and renders runs with cautions, showing them next to the forecast. The other failure modes (Q-near-1 stalemate, clustered-median rigidity, uniform-risk degeneracy, orientation sensitivity) need manual checks; `references/methodology.md` section 7 lists them all and says who detects each.
- **Orientation can change the forecast.** The compromise rule prefers the offer whose weighted center is lowest on the scale, so the model is not mirror-symmetric. To check, rebuild the model with every position `p` replaced by `100 - p` (scenario position changes too), run it, and map the final median back as `100 - median`. If the two forecasts differ materially, report both and widen the range or lower the confidence.
- **Clustered medians can look rigid.** If many actors cluster around one waypoint, the median/Condorcet result may not move even when the weighted mean does.
- **`converged` is not enough.** A run can converge because no actor ever moved. Always read it alongside `ever_moved` and `convergence_round`.
- **Round 0 is the initial state.** Position histories and median trajectories include the starting positions before strategic interaction.
- **Median and weighted mean can diverge.** Treat `median_positions` as the BdM forecast and `weighted_means` as a diagnostic baseline.

### Step 7: Synthesize and Present

Produce a clear prediction:
- A predicted outcome range (not a single number) with a confidence estimate
- A plain-language description of what that range means in concrete terms
- The key structural insight (why the dynamics point this direction)
- What could invalidate the prediction (wild cards)

**Intellectual honesty requirements:**
- Emphasize direction over precision — "the outcome favors X's position" is more robust than "the outcome is exactly 34.7"
- If the baseline raised `UNSTABLE_MEDIAN`, the predicted range must cover the `median_stability` `min`-`max` span, or the prose must say why it doesn't. If it raised `KNIFE_EDGE_MEDIAN`, present the outcome as a threshold and name what tips it.
- State confidence level and what it's based on. The confidence estimate (`prediction.confidence_pct`) is your subjective probability that the outcome falls inside the predicted range. The model doesn't produce it, and the page labels it "Analyst Confidence".
- Clearly distinguish between what the model shows and editorial judgment
- Note the model's limitations: static capability, no escalation thresholds, no domestic politics, smooth concession mechanics
- Don't cite accuracy rates for Bueno de Mesquita's models as support for this forecast, and don't base the confidence estimate on them. The figures that circulate describe his proprietary models run with expert-panel inputs and come from his own or other non-peer-reviewed accounts; they don't carry over to this open reconstruction or to inputs gathered by web research. If the user asks, attribute the figure to its source and say so. This reconstruction has no published out-of-sample validation (`references/methodology.md`, "Evidence base").
- Timestamp the analysis — these are perishable findings

Present the synthesis to the user in chat for confirmation before moving to Step 8. The prose you produce here becomes the raw material for the `prediction.bottom_line`, `prediction.items`, `prediction.caveats`, and `dynamics_section.key_finding` fields in the content YAML.

### Step 8: Produce Interactive Presentation

Generate a single-file HTML data journalism piece by running `scripts/generate_presentation.py`. This is a prescriptive workflow — follow it exactly. Do not hand-write HTML; the template captures hard-won design decisions and consistency across analyses is itself a feature.

**Inputs the generator consumes:**

1. **Model JSON** — produced by `BDMModel.export_model(all_results)`. Contains model-owned outputs: actor parameters, run configuration including Q rationale, position history, median positions, diagnostic weighted means, convergence diagnostics, polarization, Q sensitivity, and scenario outcomes.
2. **Content YAML** — written by you, containing narrative prose: hero text, fact cards, framework explanation, round narratives, prediction, caveats. The full schema is in `references/content-schema.md`.

**Required substeps:**

1. **Save the model JSON.** After running `model.run_all_scenarios()`, write:
   ```python
   with open("model.json", "w") as f:
       f.write(model.export_model(all_results))
   ```

2. **Draft the content YAML.** Use `references/content-schema.md` as the authoritative spec. Every required field must be present. Key fields that matter most:
   - `metadata.title_html` — use `<em>` for italicized words (renders in gold accent)
   - `spectrum.low_label` / `high_label` — the endpoint descriptions (these define what the model is even measuring)
   - `situation.fact_cards` — aim for exactly 6 cards
   - `dynamics_section.round_narratives` — one per round (typically 9 entries: initial + 8 rounds), each describing what happens in that round in storytelling voice
   - `prediction.range` (display string) plus `prediction.range_low` and `prediction.range_high` (numeric bounds in `[0, 100]` for the prediction band overlay) — required
   - `prediction.items`, `prediction.confidence_pct`, `prediction.bottom_line`, `prediction.caveats` — the substance of the prediction
   - **Optional but recommended:** `dynamics_section.key_finding_caveat` and `scenarios_section.scenario_caveats` (keyed by full scenario name) carry inline analyst commentary on what would invalidate each claim. These read as first-class trust signals; the terminal `prediction.caveats` list is the consolidated reference.
   - **Do not skip the caveats.** Always include at minimum: parameter uncertainty, static-capability assumption, missing escalation thresholds, perishability of findings.

3. **Run the generator.** Prerequisites: the renderer needs `pyyaml` and `jinja2`. If running directly from the skill archive in a fresh Python environment, install with `pip install pyyaml jinja2`. The generator exits with code 60 if a dependency is missing, with code 20 if either file fails validation (fix every listed problem, then re-run; a `model.json` from an engine older than 0.7.0 must be re-exported), and with code 50 if the baseline or any scenario has `degeneracy_warnings` (`TOTAL_CONVERGENCE`, `POST_CONVERGENCE_OSCILLATION` or `LOW_POLARIZATION`, all detected by the engine). Don't edit the model just to get past this gate. If you believe a flagged run reflects a genuine consensus, stop and tell the user. Cautions don't stop the render: each prints as a `CAUTION:` line, and the page shows them in the prediction box and on the scenario card.
   ```bash
   python3 scripts/generate_presentation.py model.json content.yaml -o presentation.html
   ```

4. **Verify the output.** If you re-ran the model after drafting `content.yaml`, re-check every number the prose quotes (prediction range and items, bottom line, round narratives, key finding, scenario descriptions and caveats) against the new `model.json`. The renderer warns when the prediction range excludes the final median, but it cannot read numbers inside prose. Open the HTML and check that all five acts populate correctly, the round stepper animates, scenario tabs switch, and actor tooltips fire on hover (click to pin). Confirm the provenance footer at the bottom of the page shows skill version, timestamp, Q value, citation block, and a working `model.json` download. Use the browser's Print Preview to confirm the print stylesheet produces a clean white-background snapshot of the current view.

**Voice and tone for the content YAML:**
- Authoritative without being academic. Match long-form data journalism (Reuters Graphics, The Pudding, NYT Upshot).
- Concrete over abstract. Name names, cite numbers, identify specific events.
- The first paragraph of the Situation and Framework sections gets a `.lead` class automatically — make it count.
- HTML is not auto-escaped — you can use `<strong>`, `<em>`, `<br>` inline. Use sparingly.

**Do not:**
- Hand-write the HTML. The template handles all styling, interactivity, and responsive layout.
- Skip the content YAML and pass the entire piece to the generator as one blob. The schema separation is intentional.
- Add fact cards beyond 6 or scenarios beyond 5 without explicit user request. The layout is built around these counts: a seventh or eighth fact card leaves a ragged last row in the three-column grid.
- Modify `templates/presentation.html.j2` for one-off changes. If the template needs changes, that's a separate conversation about evolving the skill itself.

**Example content YAML:** see `references/content-schema.md` for the full schema.

## Success Criteria / Output Contract

The analysis is complete only when all of the following are true:

- The master question, spectrum anchors, Q value and rationale, actor list, and final point estimates have been confirmed with the user or explicitly committed when the user defers.
- Baseline and sensitivity runs are complete, including Q sensitivity and 3-5 actor-parameter scenarios.
- `model.json` was written from `BDMModel.export_model(all_results)`, not hand-authored.
- `content.yaml` follows `references/content-schema.md`, includes all required caveats, and every number its prose quotes matches the final `model.json`.
- `presentation.html` was generated by `scripts/generate_presentation.py` without errors, and without `--allow-degenerate`.
- Every caution the renderer printed is reflected in the prose: the range covers an unstable median's span, and a knife-edge result is stated as a threshold.
- The HTML was checked for all five acts, populated round narratives, working round stepper, working scenario tabs, and actor hover/tap tooltips.
- The final chat response includes the predicted outcome range, confidence, key drivers, caveats, and paths to `model.json`, `content.yaml`, and `presentation.html`.

## Important Principles

**Go slow.** The user may want to rush to a prediction. Resist this. The value is in the methodical process, not the speed. Each step should involve discussion.

**Collaborate.** The user has domain knowledge you may lack. Ask for their input on actor identification, parameter estimation, and gut-check validation. This is a joint analytical exercise.

**Search first.** Before estimating any parameter, search for current information. The quality of inputs determines the quality of outputs.

**Be honest about uncertainty.** The model is a thinking tool, not an oracle. Present it as "the model suggests" not "the model proves." Encourage the user to engage critically with the parameters and findings.

**Attribution.** When producing the final presentation, include honest attribution of who did the analysis and what tools were used. Suggest the user include their name and "with Claude (Anthropic)" — this is a collaborative product and representing it honestly matters.

## File References

- `scripts/bdm_engine.py` — The BDM expected utility model engine. Run this for baseline and sensitivity scenarios. Export model results via `BDMModel.export_model(all_results)`.
- `scripts/generate_presentation.py` — Renders the interactive HTML presentation from a model JSON and a content YAML. CLI: `python3 scripts/generate_presentation.py model.json content.yaml -o output.html`.
- `templates/presentation.html.j2` — The Jinja2 template the generator uses. Do not modify per-analysis; structural changes to the template are skill-evolution decisions, not per-piece customization.
- `references/methodology.md` — Detailed explanation of the BDM framework, the math, and the assumptions. Read this if the user asks about methodology or if you need to explain model mechanics.
- `references/content-schema.md` — Authoritative schema for the content YAML consumed by `generate_presentation.py`. Read before drafting content in Step 8.
- `references/presentation-guide.md` — Design principles and rationale for the five-act structure. Useful background reading; not required for routine generation.
