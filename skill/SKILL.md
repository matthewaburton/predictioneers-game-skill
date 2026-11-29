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

**Ask the user:** "What is the core decision or outcome we're trying to predict?" Then collaborate to define the spectrum. Do not proceed until both you and the user agree the spectrum is well-defined.

**Common mistake:** Defining the spectrum too narrowly (a single issue) or too broadly (everything at once). The right scope captures the central strategic tension while allowing subordinate dynamics to be expressed as actor positions along the spectrum.

### Step 1.5: Choose Q

Choose the status quo probability `Q` before estimating actors. `Q` is not a hidden engine default; it is an explicit analytical judgment about how likely the current state is to hold if actors do not challenge each other.

**Operational bands:**
- `0.3-0.5` — active crisis, collapsing equilibrium, or rapidly changing facts on the ground
- `0.6-0.8` — moderate status-quo bias, institutional drag, or slow drift
- `0.9-1.0` — strong status-quo bias, entrenched inertia, or very costly disruption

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
- **Aim for 8-10 actors.** Fewer than 8 probably means you're missing important players. More than 10 increases the risk of `TOTAL_CONVERGENCE` when one bloc dominates pairwise contests (see Common Gotchas). Consolidate low-leverage actors into blocs, and fold operational lieutenants into the principal whose preferences they execute. Candidates for consolidation: subordinate industry lobbies the principal already represents; actors whose leverage runs entirely through another modeled actor.
- **Bimodal preference distributions need fewer actors than unimodal ones.** Within the 8-10 cap, distributions that cluster sharply at low and high ends with little center push toward 8. A dominant high-end bloc can sweep the low-end positions to its side in a single round, producing total convergence. If `degeneracy_warnings` fire even at 8 actors, consolidate further.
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
- **Check `result["degeneracy_warnings"]` first.** If the list is non-empty, the run is mathematically degenerate and the numerical output is not a valid prediction regardless of what `converged` or `final_median_position` say. Address the warning (consolidate actors per Step 2) and re-run before proceeding. The engine also emits each warning as a Python `UserWarning` at run time, so you should already have seen them in stderr.
- Check `ever_moved`; if it is `False`, the model may be reporting immediate stalemate rather than meaningful convergence.
- Inspect round-1 alliance probabilities for important dyads. Healthy probabilities for non-trivial contests sit in the 0.2-0.8 range; values near 0 or 1 indicate one bloc fully dominates the contest and likely collapses positions.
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
    print(f"  {a} <-> {b}: P(a->b)={p_ab:.3f}  P(b->a)={p_ba:.3f}")
```

Interpretation: alliance probabilities for non-trivial contests typically sit in the 0.2-0.8 range under the engine's global-triple-sum denominator (see `references/methodology.md` ambiguity ledger, "Alliance-probability denominator"). Values pinned near 0 or 1 for most pairs indicate a single bloc has the power to sweep contests and likely produces `TOTAL_CONVERGENCE`. Note: `P(A,B)` and `P(B,A)` do not sum to 1 under this normalization — they are absolute strength signals for each direction, not complementary probabilities of a single coin flip.

### Step 6: Sensitivity Analysis

**This step is mandatory.** A prediction without sensitivity testing is incomplete.

Design 3-5 scenarios that test the most important uncertainties. Each scenario should:
- Change 1-3 parameters (not more — isolate the variable)
- Represent a plausible "what if" that could actually happen
- Have a clear one-sentence premise

First run Q sensitivity at one neighboring value by default, then run actor-parameter scenarios. Use `model.run_q_sensitivity()` and compare the median trajectory, final weighted mean, `ever_moved`, and `convergence_round`. The key insight is usually about which variables matter most — and which don't.

**Standard scenario types to consider:**
- Escalation (a major actor increases capability or salience)
- Collapse (a major actor's capability drops dramatically)
- Intervention (a secondary actor becomes a primary one)
- Alliance shift (an actor changes position)

## Common Gotchas

- **Q is not a default.** The engine requires an explicit `status_quo_probability`; endpoint values `0.0` and `1.0` are allowed but usually deserve extra justification.
- **Actor count and bloc structure can flatten the model.** When one bloc has overwhelming weighted power, the strongest coalition can sweep every other actor onto a single position within 2-4 rounds, with polarization falling to ~0.000. The engine surfaces this as `TOTAL_CONVERGENCE` in `result["degeneracy_warnings"]` and via a `UserWarning`. This is mathematical collapse, not strategic equilibrium; the numerical output is not a valid prediction. Inspect `result["degeneracy_warnings"]` before trusting the run; if `TOTAL_CONVERGENCE` fires, **consolidate actors** (see Step 2) to give the model meaningful counter-coalitions.
- **Apparent convergence can be transient.** If positions settle and a later round moves them again, the engine adds `POST_CONVERGENCE_OSCILLATION` to `result["degeneracy_warnings"]`. As with `TOTAL_CONVERGENCE`, the run is not a valid prediction; consolidate actors or lower Q. These two are the only warnings the engine emits. The other failure modes (Q-near-1 stalemate, clustered-median rigidity, uniform-risk degeneracy) need the manual diagnostics in Step 5; `references/methodology.md` section 7 lists all five and says who detects each.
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
- State confidence level and what it's based on
- Clearly distinguish between what the model shows and editorial judgment
- Note the model's limitations: static capability, no escalation thresholds, no domestic politics, smooth concession mechanics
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

3. **Run the generator.** Prerequisites: the renderer needs `pyyaml` and `jinja2`. If running directly from the skill archive in a fresh Python environment, install with `pip install pyyaml jinja2`. The generator exits with code 60 if a dependency is missing, and with code 50 if the model is degenerate: any `degeneracy_warnings`, or a `polarization_index` below 0.05 (`LOW_POLARIZATION`, a renderer-only check). Fix the model rather than passing `--allow-degenerate`.
   ```bash
   python3 scripts/generate_presentation.py model.json content.yaml -o presentation.html
   ```

4. **Verify the output.** Open the HTML and check that all five acts populate correctly, the round stepper animates, scenario tabs switch, and actor tooltips fire on hover (click to pin). Confirm the provenance footer at the bottom of the page shows skill version, timestamp, Q value, citation block, and a working `model.json` download. Use the browser's Print Preview to confirm the print stylesheet produces a clean white-background snapshot of the current view.

**Voice and tone for the content YAML:**
- Authoritative without being academic. Match long-form data journalism (Reuters Graphics, The Pudding, NYT Upshot).
- Concrete over abstract. Name names, cite numbers, identify specific events.
- Lead paragraphs (the first in each section) get a `.lead` class automatically — make them count.
- HTML is not auto-escaped — you can use `<strong>`, `<em>`, `<br>` inline. Use sparingly.

**Do not:**
- Hand-write the HTML. The template handles all styling, interactivity, and responsive layout.
- Skip the content YAML and pass the entire piece to the generator as one blob. The schema separation is intentional.
- Add fact cards beyond 6 or scenarios beyond 5 without explicit user request. The design accommodates these counts cleanly; exceeding them breaks grid layouts.
- Modify `templates/presentation.html.j2` for one-off changes. If the template needs changes, that's a separate conversation about evolving the skill itself.

**Example content YAML:** see `references/content-schema.md` for the full schema.

## Success Criteria / Output Contract

The analysis is complete only when all of the following are true:

- The master question, spectrum anchors, Q value and rationale, actor list, and final point estimates have been confirmed with the user or explicitly committed when the user defers.
- Baseline and sensitivity runs are complete, including Q sensitivity and 3-5 actor-parameter scenarios.
- `model.json` was written from `BDMModel.export_model(all_results)`, not hand-authored.
- `content.yaml` follows `references/content-schema.md` and includes all required caveats.
- `presentation.html` was generated by `scripts/generate_presentation.py` without errors.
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
