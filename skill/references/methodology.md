# BDM Expected Utility Model — Methodology Reference

## 1. Overview

This skill implements the open-literature reconstruction of Bruce Bueno de Mesquita's expected utility model described by Scholz, Calbert & Smith, "Unravelling Bueno De Mesquita's group decision model" (2011). The implementation reproduces Scholz Table 2's EEC-9 medium-auto emissions trajectory within abs=0.4 across all 8 rounds. That benchmark runs on the paper's native 4-10 scale, where the actors span the whole issue range, and in the paper's orientation; mirrored onto the same scale it loses the round-6 collapse (Section 5, "Range normalization" and "Offer selection").

The paper's text and its published Table 2 results are internally inconsistent in a few places: the literal eq. (31) denominator yields P > 1 for the EEC-9 inputs, and the eq. (25a/25b) pairwise-risk reading cannot reproduce the published trajectory. Where the paper text and Table 2 disagree, the implementation matches Table 2 — calibrated against jmckib's reference implementation (https://github.com/jmckib/bdm-scholz-expected-utility-model), which is the only known reproduction of the published trajectory. Section 5's ambiguity ledger records the interpretive choices, including where the engine departs from jmckib, and Section 9 summarizes what the evidence does and does not show.

The model is a structured thinking tool for multi-actor bargaining. It does not predict by averaging preferences alone. It first identifies the median-voter/Condorcet outcome on the issue spectrum, then estimates which actors have incentives to challenge, compromise with, or capitulate to others. Actor positions update over rounds, and the median/Condorcet position is the model's primary predicted outcome.

## 2. Inputs

Every analysis uses a single 0-100 issue spectrum with concrete endpoints. The implementation keeps the issue scale fixed: distance terms are divided by the issue range (`issue_max - issue_min`, defaulting to 100), not by the observed spread between the most extreme actors in a particular run. The renderer requires the default 0-100 scale (see `generate_presentation.validate_model`); custom ranges are engine-only and intended for benchmark reproductions such as the Scholz EEC-9 4-10 emissions scale. Section 5's "Range normalization" row explains the choice and what it means for the benchmark.

Each actor has three parameters:

- **Position (`x_i`)**: the actor's preferred outcome on the 0-100 spectrum.
- **Capability (`c_i`)**: issue-specific leverage, entered as 0-100.
- **Salience (`s_i`)**: how much the actor cares about the issue, entered as 0-100 and normalized to 0-1 in expected-utility formulas.

Effective influence is `capability * normalized_salience`. The weighted mean is still exported as a diagnostic baseline, but it is not the BdM forecast.

## 3. Formula Ledger

The engine maps the Scholz appendix to code as follows. The numbering follows the 13-step algorithm in the appendix of the ICAART 2011 version of the paper.

1. **Actors and rounds**: `BDMModel.run()` copies actor state, validates inputs, and records position history.
2. **Neutral risk start**: the first expected-utility pass uses `r_i = 1` for every actor.
3. **Pairwise votes and median**: `pairwise_vote()` compares candidate positions using capability, salience, and distance utility; `median_position()` selects the Condorcet/median-voter position with deterministic tie handling.
4. **Base utilities**: `_base_utilities()` computes `U_s`, `U_f`, `U_b`, `U_w`, and `U_sq`.
5. **Alliance probability**: `alliance_probability()` computes `P_i_i` using a global-triple-sum denominator (jmckib's normalization, which his code comments describe as faithful to Scholz's code): the numerator is the per-contest sum of positive pairwise votes, using the paper's linear, risk-free votes; the denominator is `sum over (actor k, alt a1, alt a2) of |c_k s_k (|x_k - x_{a2}| - |x_k - x_{a1}|) / issue_range|`. If the denominator is zero or the two positions match, the probability is recorded as neutral `0.5`. This deviates from the paper's literal eq. (31), which yields P > 1 (uninterpretable) for the EEC-9 benchmark; see Section 5 ambiguity ledger.
6. **Status quo probability**: `Q` is required and analyst-chosen. BDM 1985 uses `Q=1.0`; BDM/Lalman 1986 and BDM 2009 use `Q=0.5`; other papers may omit an explicit value; Scholz 2011 treats `Q` as arbitrary and consequential.
7. **Expected utility**: `_expected_utility()` calculates challenge utility minus no-challenge utility, including target salience, status quo utility, and the `T` better/worse indicator. The first pass uses `r_i = 1` for every actor, so the risk propensities derived from it are the same under any risk reading.
8. **Security scores**: `_risk_propensities()` computes each actor's security score `R_i` from the neutral-pass EUs.
9. **Risk propensity**: the same method derives `r_i = (1 - R_i/3) / (1 + R_i/3)`. If every actor has the same security score, the engine uses neutral `r_i = 1` and records the degeneracy.
10. **Second EU pass** (the paper's "go to step 4"): expected utilities are recomputed with actor-specific risk. Each row of this matrix uses that actor's own `r_i`; it supplies the target's side of classification and is exported as `rounds[*].expected_utilities`.
11. **Offers and movement**: `_offers_for_round()` classifies conflict, compromise, capitulation, and stalemate; `_select_moves()` applies each actor's accepted offer simultaneously. For classification, `_offer_for_pair` recomputes the challenger's whole EU, challenge and no-challenge branches, with the target's (receiver's) risk, so both sides of every classification use receiver risk. That is jmckib's risk assignment and a deviation from the paper's eq. (25a/25b) text that is required to reproduce Table 2 (Section 5, "EU classification risk").
12-13. **Round advancement**: the model records median positions, weighted means, actor positions, risk, expected utilities, offers, accepted moves, and convergence status each round, then stops after the requested number of rounds.

## 4. Core Mechanics

### Median/Condorcet Outcome

For two candidate positions `x_j` and `x_k`, each actor casts a comparative vote proportional to the actor's effective influence and relative distance:

```text
v_jk = sum_i c_i s_i (|x_i - x_k| - |x_i - x_j|) / issue_range
```

Positive votes mean `x_j` defeats `x_k`. The Condorcet winner is the position that defeats the alternatives. In a one-dimensional issue space this corresponds to the median-voter position.

### Utilities

The base utility functions follow Scholz's transformed scale so risk exponents below 1 remain real-valued:

```text
U_s  = 2 - 4(0.5 - 0.5 |x_i - x_j| / issue_range)^r_i
U_f  = 2 - 4(0.5 + 0.5 |x_i - x_j| / issue_range)^r_i
U_b  = 2 - 4(0.5 - 0.25(|x_i - mu| + |x_i - x_j|) / issue_range)^r_i
U_w  = 2 - 4(0.5 + 0.25(|x_i - mu| + |x_i - x_j|) / issue_range)^r_i
U_sq = 2 - 4(0.5)^r_i
```

`T = 1` when an uncoerced move by the target toward the median improves actor `i`'s distance utility; otherwise `T = 0`.

### Expected Utility

For actor `i` challenging actor `j`:

```text
EU_challenge =
  s_j [P_i_i U_s + (1 - P_i_i) U_f] + (1 - s_j) U_s

EU_no_challenge =
  Q U_sq + (1 - Q)[T U_b + (1 - T) U_w]

EU_ij = EU_challenge - EU_no_challenge
```

A positive value means actor `i` has an incentive to challenge actor `j`.

### Offers

The paired signs and magnitudes of `EU_ij` and `EU_ji` determine the offer category. Both EUs are computed using the **target's (receiver's) risk** for classification purposes — see Section 5 ambiguity ledger "EU classification risk" for the rationale.

- **Conflict**: both actors have positive expected utility and the challenger's is strictly greater; the target adopts the challenger's position (deterministic full move). Scholz section 6.2 (item 1) describes the outcome as a lottery, but jmckib's reproduction of Table 2 uses the deterministic-full reading, and so does this engine.
- **Compromise**: the challenger has positive expected utility, the target has negative expected utility, and the challenger's enforceability exceeds the target's resistance magnitude; the target moves partway toward the challenger by `|EU_target| / EU_challenger` (Scholz eq. 35).
- **Capitulation**: the challenger has positive expected utility and the target has negative expected utility but compromise is not favored; the target adopts the challenger's position.
- **Stalemate**: neither side produces an enforceable move. A pair at the same position is always a stalemate, whatever its EUs (Section 5 ambiguity ledger "Co-located pairs").

Offer selection is per-target and category-first: CONFLICT > COMPROMISE > CAPITULATION > STALEMATE.

- Within CONFLICT and CAPITULATION: ties break by least movement, then by descending challenger EU, then alphabetical actor name.
- Within COMPROMISE: Scholz uses a "weighted-center" sort key — `(|EU_target| * x_target + |EU_challenger| * x_challenger) / (|EU_target| + |EU_challenger|)`. The compromise offer with the smallest weighted center wins. Because "smallest" means closest to `issue_min`, the rule favors compromises that pull the target toward the low end, so it is not mirror-symmetric and reversing the axis can change results (Section 7, "Orientation sensitivity"). jmckib's comments call this "bizarre" and identify it as the source of the round-4 Belgium-Netherlands collapse in the EEC-9 reproduction; it is nonetheless required to reproduce the published Table 2 trajectory.

## 5. Ambiguity Ledger

The Scholz reconstruction is the public target specification, but several operational details remain interpretive. This implementation fixes those choices as part of the model contract:

| Ambiguity | Implementation choice | Rationale | Edge-case behavior | Test coverage | Residual risk |
|---|---|---|---|---|---|
| Status quo probability `Q` | `Q` is required and exported as `run_config.status_quo_probability` plus `run_config.q_rationale`. | Public BdM sources use different Q values; Scholz 2011 treats it as arbitrary and consequential, so the analyst must make the assumption visible. | Constructor rejects values outside `[0, 1]`; endpoint values `0.0` and `1.0` succeed with warnings because they can create degenerate dynamics. | Unit tests cover missing-Q guidance, bounds, endpoint warnings, export, and Q sensitivity. | Public sources do not prove a single universal `Q` for all applications. |
| Zero-denominator probabilities | Undefined alliance probabilities resolve to neutral `0.5`. | A contest with no directional support signal should not favor either actor. | Matching challenger/target positions and zero pairwise-vote denominators both return `0.5` without crashing. | Unit tests cover same-position and no-effective-power fixtures. | A proprietary implementation might use a different fallback or skip the contest. |
| Condorcet/median ties | Equal wins and margins choose the lower issue position. Margins within `1e-9` of the best margin (relative or absolute, via `math.isclose`) count as equal. | The paper does not specify every deterministic tie case; choosing the lower position keeps runs reproducible and conservative on the fixed spectrum. A head-to-head vote tie makes two candidates' margins equal in exact arithmetic, so comparing the raw floats would let summation-order noise, and therefore actor insertion order, override the lower-position rule. jmckib instead finds the median with a sequential champion over the set of positions, so its ties depend on iteration order; this engine runs a full round-robin. | Pairwise ties count as non-losses; final sort uses wins, margin (with the tolerance above), then lower position. | Unit tests construct equal-margin ties and assert the lower-position result. A 4-actor fixture whose later rounds hit margin ties asserts that all 24 insertion orders give the same trajectory, and a property test checks insertion-order invariance on grid inputs. | Different deterministic tie policies can change exact round trajectories in knife-edge cases. Through v0.6.1 margins were compared exactly, so a forecast from those versions could depend on actor order. |
| Alliance-probability denominator | `alliance_probability()` uses jmckib's global-triple-sum denominator. Numerator is the per-contest positive-vote sum; denominator is `sum over (k, a1, a2) of abs(c_k s_k (abs(x_k - x_{a2}) - abs(x_k - x_{a1})) / issue_range)`. | The paper's literal eq. (31) denominator is a NET sum that yields P > 1 (e.g., 68 for Belgium vs France in the EEC-9 case) — uninterpretable as a probability. The paper's text describes the formula as "who is with me / who is with me + who is against me, normalising," which permits a normalisation. jmckib's code comments describe the triple sum as "faithful to Scholz' code, but I think it is quite contrary to BDM's intent"; the paper itself published no code. | Zero-denominator and same-position contests return neutral `0.5`. Because the denominator counts both ordered pairs `(a, b)` and `(b, a)`, `P(a->b) + P(b->a) <= 0.5`; with every actor at a distinct position the values average exactly `1/(2n(n-1))` over the ordered pairs (about 0.006 at 10 actors). Every dyad in a round shares the denominator, so P values compare directly across dyads, and `p_ab / (p_ab + p_ba)` equals the contest's share of positive votes. | EEC-9 paper-oracle test pins the resulting trajectory to within abs=0.4 of Scholz Table 2 medians. | The triple-sum formula contradicts BDM's stated intent (per BDM and Lalman 1986). P is so small that the coalition term `s_j P (U_s - U_f)` is only a perturbation: forcing P to 0 moves the EEC-9 medians by at most 0.1 and leaves the sample forecast unchanged, so coalition support has little effect on forecasts, and P depends on how many actors are listed. The per-contest alternative (positive votes over absolute votes for that contest alone) freezes EEC-9 at 7.0 for all eight rounds and pushes the 10-actor sample into `TOTAL_CONVERGENCE`, so it is not offered as an option. |
| Linear votes in alliance probability | `alliance_probability()` uses linear, risk-free votes `c_k s_k (abs(x_k - x_j) - abs(x_k - x_i)) / issue_range`. | The paper's eq. (14), (28) and (31) are risk-free. jmckib's code computes P with each voter's vote curved by that voter's current risk exponent, apparently as a side effect of a default argument rather than a documented choice. | None beyond the denominator row. | EEC-9 paper-oracle test. | Adopting curved votes would shift every forecast slightly; it was not adopted because the paper's equations are linear. |
| Compromise and capitulation movement | Compromise moves the target by `abs(EU_ji) / EU_ij` of the distance toward the challenger (Scholz et al. 2011 eq. 35); capitulation moves the target to the challenger position. | The branch guard `EU_ij > abs(EU_ji)` keeps the compromise ratio in `(0, 1)`. | Proposed positions are clamped to the fixed issue range. | Unit tests cover synthetic compromise/capitulation cases. | None known. |
| Conflict movement | Conflict moves the target to the challenger's position (deterministic full move). | Scholz section 6.1 quotes BDM (1997) that conflict "has an uncertain outcome", and section 6.2 (item 1) describes it as "actor j (or with some chance actor i) acquiesces". jmckib's reproduction of Table 2 uses the deterministic-full reading. dmasad's and decisionmechanics' implementations state that they do not fully reproduce the paper's results. The probabilistic-expectation reading (preserved earlier as PR2) reproduces Belgium's round-1 individual position better but does not reproduce the round-6 collapse or the round 2-5 plateau in Table 2. | Proposed positions are clamped to the fixed issue range. | EEC-9 paper-oracle test verifies the round-6 collapse and round 7-8 recovery. | The deterministic-full reading is one of several valid representations of the underlying lottery; sampling the lottery directly would produce non-deterministic runs. |
| EU classification risk | Both EUs in every classification use the target's (receiver's) risk. `_offer_for_pair` recomputes the challenger's whole EU, challenge and no-challenge branches, with `risks[target]`; the target's own EU already uses that risk. The neutral pass that derives risk propensities uses `r_i = 1` for everyone, so it is unaffected by the choice. | The paper's eq. (25a/25b) describe pairwise risk for all EU computations, but the published Table 2 trajectory can only be reproduced under the receiver-risk reading. That is jmckib's risk assignment, which he notes contradicts BDM's stated intent. | If `risks[target]` is missing (an internal invariant violation), `_offer_for_pair` raises `KeyError`. The exported `rounds[*].expected_utilities` matrix uses each actor's own risk, so its challenger rows are not the values that drove classification; those are stored as `challenger_eu` and `target_eu` on each offer. | EEC-9 paper-oracle test verifies round-1 Belgium position and round-4 Belgium-Netherlands collapse. | The EU values match jmckib's only at `Q = 1`: jmckib's challenge EU omits the paper's `(1 - Q)[T U_b + (1 - T) U_w]` no-challenge term, which this engine keeps (Section 4). |
| Co-located pairs | `_classify_offer` returns a stalemate whenever challenger and target positions are equal (`math.isclose`, `abs_tol=1e-12`, the same test `alliance_probability` uses), before any EU comparison. | With equal positions `P = 0.5` and `U_s = U_f`, so `EU_ij` and `EU_ji` are equal in exact arithmetic and the pair can be neither a conflict, a compromise nor a capitulation. Comparing the floats let about one ulp of summation-order noise create a zero-shift "conflict"; as a top-category offer with the least movement, it beat every real offer to that target. | Actors become co-located during a run even when every starting position is distinct, because conflict and capitulation copy the challenger's position exactly. | Unit tests cover equal and ulp-different EUs at one position. A 4-actor fixture asserts identical trajectories across all 24 insertion orders; property tests check insertion-order invariance and that every accepted offer moves its target. | None known. Through v0.6.1 the engine compared the raw EUs, so phantom conflicts could pin actors and forecasts from those versions can differ. |
| Capitulation branch | When the challenger's EU is positive, the target's is negative, and `EU_ij <= abs(EU_ji)`, the target capitulates and moves to the challenger's position, following the paper's Figure 6. | jmckib's capitulation test compares the target's EU with its own absolute value, so it can never be true and jmckib never capitulates; this engine follows the paper. | Proposed positions are clamped to the fixed issue range. | Unit tests cover synthetic capitulation classification and movement. | No capitulation is accepted in the EEC-9 benchmark's eight rounds, so the oracle does not exercise this branch. |
| Range normalization | All distances are divided by the fixed `issue_max - issue_min`, not by the spread of the actors' initial positions. | Scholz eq. (14) divides by "the range of positions", which can mean the scale or the actors' spread; jmckib and dmasad use the spread. A fixed scale keeps utilities comparable across scenarios: spread normalization would rescale every actor's utilities whenever a scenario moved an extreme actor, and would divide by zero when all positions coincide. | The renderer requires the default 0-100 scale. | The EEC-9 oracle runs with `issue_min=4`, `issue_max=10`, which equals the actors' spread, so it validates only the case where the actors span the whole issue range. | When actors span less than the full scale, trajectories differ from spread-normalized implementations, and the benchmark says nothing about which is closer to BdM's. |
| Offer selection | Each target accepts one offer per round. Category-first: CONFLICT > COMPROMISE > CAPITULATION > STALEMATE. Within CONFLICT and CAPITULATION, ties break by least movement, then descending challenger EU, then alphabetical actor name. Within COMPROMISE, the sort key is Scholz's weighted-center `(abs(EU_target) * x_target + abs(EU_challenger) * x_challenger) / (abs(EU_target) + abs(EU_challenger))`, smallest wins, with actor name as a tie-breaker. | Scholz section 6.2 quotes BDM (1997): "Those better able to enforce their wishes than others can make their proposals stick. Given equally enforceable proposals, players move the least that they can." It then proposes the order conflict, compromise, acquiesce, stalemate "if all offers are equally enforceable", and conceding to the highest expected utility when they are not. This engine applies the category order unconditionally; the published Table 2 can only be reproduced with category-first plus the special compromise sort, which is the real departure. jmckib's comments identify the compromise sort as "bizarre" and the source of the round-4 Belgium-Netherlands collapse in the EEC-9 case. | Stalemates are not emitted as offers; the category list applies only to conflict, compromise, and capitulation. Co-located pairs are always stalemates (see 'Co-located pairs'), so a zero-shift offer can never win the least-movement tie-break. | Unit tests cover category priority (conflict over compromise), conflict least-movement, the weighted-center compromise sort, and its name tie-break. The descending-EU and alphabetical tie-breaks for conflict and capitulation, capitulation selection, and compromise outranking capitulation have no direct unit test. | The weighted-center compromise sort is a known anomaly per jmckib's annotation; an alternative "least-movement compromise sort" reads more naturally from the paper text but does not reproduce the round-6 collapse. "Smallest center" means closest to `issue_min`, so the rule favors compromises toward the low end and is not mirror-symmetric: reversing the axis can change forecasts, and EEC-9 mirrored onto its own scale matches Table 2 for three rounds and then never collapses. |

## 6. Output Contract

`BDMModel.export_model()` emits:

- `methodology: "scholz_2011_bdm_reconstruction"`
- `generated_at`: ISO 8601 UTC timestamp (seconds precision) captured at export time. The model itself is deterministic; this field makes the JSON non-deterministic across runs, which is intentional -- it stamps when the analysis was finalized for citation and provenance.
- `run_config`, including `status_quo_probability`, `q_rationale`, and `convergence_epsilon`
- `actors`
- `position_history`
- `median_positions` as the primary model trajectory
- `weighted_means` as a diagnostic baseline
- `rounds` with expected-utility, risk, offer, and convergence diagnostics. Within each `rounds[k]` record, `median_position` is the median at the start of the round (the `mu` used in that round's utilities), while `weighted_mean` is computed after the round's moves. `expected_utilities` use each actor's own risk; the EUs that drove classification are the `challenger_eu` and `target_eu` on each offer.
- `ever_moved`, `convergence_round`, and `polarization_index`
- `degeneracy_warnings` and `cautions`, with the `median_stability` and `median_pivot` diagnostics behind the cautions (Section 7)
- `engine_version`, the skill version that exported the file
- optional `q_sensitivity` rows when `run_q_sensitivity()` has been called
- `scenarios`, where each scenario's `prediction` is the final median/Condorcet outcome; each scenario also carries its `changes`, its `median_positions`, and its own copy of the diagnostics above

Presentations should describe the final median/Condorcet result as the model prediction. Weighted mean should be labeled as a naive or diagnostic baseline only.

## 7. Empirical Failure Modes

This table is the canonical list of known failure modes. The engine is the only detector, and it raises two kinds of message, each also emitted as a `UserWarning`:

- **Degeneracy warnings** (`TOTAL_CONVERGENCE`, `POST_CONVERGENCE_OSCILLATION`, `LOW_POLARIZATION`) go in `degeneracy_warnings`. They mean the run is not a forecast, and they block rendering.
- **Cautions** (`UNSTABLE_MEDIAN`, `KNIFE_EDGE_MEDIAN`) go in `cautions`. They say how far to trust a median that is otherwise valid. They never block; the renderer prints them and the page shows them next to the forecast.

The engine writes both lists, with the `median_stability` and `median_pivot` diagnostics behind the cautions, for the baseline and for every scenario. Tolerances are shares of the issue range, so they mean the same thing on any scale. The remaining four rows are analyst checks: the engine exports the diagnostics they need, but nothing warns about them or blocks on them.

| Failure mode | Symptom | Detected by | Diagnostic | Remediation |
|---|---|---|---|---|
| Total convergence | Every actor ends at the same position and polarization falls to ~0. This happens both with a genuine consensus around a dominant actor and with a bloc that faces no modeled opposition; small casts (under 6 actors) with one dominant actor collapse this way more often. | Engine: `TOTAL_CONVERGENCE` warning (blocks). | `degeneracy_warnings` includes `TOTAL_CONVERGENCE`: every final position lies within 0.001 of the issue range of the others. When the actors also started that close, the message says so instead: there was no disagreement to resolve. | Decide which it is. Check whether an actor with real leverage who would resist was left out; if so, add it and record why. Don't add, drop, or merge actors just to clear the warning. If the consensus looks genuine, the analyst tells the user, because rendering is blocked (below). |
| Post-convergence oscillation | Positions appear to settle for several rounds, then a later round re-explodes. Common in Q-near-1 setups where a dominant bloc collapses an early contest and a downstream offer flips later. | Engine: `POST_CONVERGENCE_OSCILLATION` warning (blocks). | `degeneracy_warnings` includes `POST_CONVERGENCE_OSCILLATION`. `convergence_round` is `None` if the run never settles again, or names the later round from which it stayed settled. | Treat the final positions as unsettled, not as a forecast. Compare neighboring Q values to see whether the instability is local to this Q, and check the actor list for an omitted or double-counted actor; don't remove actors just to stop the oscillation. |
| Low polarization | Actors still hold different final positions, but so close together, relative to their power, that there is little left to forecast. | Engine: `LOW_POLARIZATION` warning (blocks). Not raised alongside `TOTAL_CONVERGENCE`, nor when no actor has effective power. | `polarization_index` below `0.05`. | Same judgment as total convergence: either the actors already nearly agree, or an actor with leverage on another side is missing. Check the actor list; don't change it just to clear the warning. |
| Unstable median | The median keeps moving if the run continues. Scholz et al. found that "in general the results do not stabilise" (their section 8; see Section 9 below), so the median at the last exported round can be an arbitrary snapshot. | Engine: `UNSTABLE_MEDIAN` caution (does not block). | `median_stability`: the engine runs the same number of rounds again on a copy, never exported, and records the median's `min`, `max` and `range` from the forecast round on. `stable` is false when `range` exceeds 0.05 of the issue range. | Report the `min`-`max` range as the forecast, not the single final value, and widen `prediction.range_low`/`range_high` to cover it or say why not. |
| Knife-edge median | A small change to one actor's capability or salience moves the median, often by a long way. Votes are linear in distance, so the median is the effective-power weighted median, and it moves as soon as either side of it reaches half the total power. | Engine: `KNIFE_EDGE_MEDIAN` caution (does not block). | `median_pivot`: `slack_share` is the share of total effective power between the final median and moving. `flips` lists every one-actor change of `step` (5) points to capability or salience that moves `median_position()` at the starting positions or at the final positions, with the new value, the `start_median` (exactly the round-0 median a scenario with that change would have) and the `end_median` (the final positions re-scored, without re-running the dynamics). Both checks are static: re-running the dynamics for all of up to four changes per actor would multiply the cost of every run, so neither median says where the outcome would settle. | Report a threshold, not a point: name the actor and parameter, and find the value at which the outcome changes by running scenarios around it. A re-run can settle somewhere neither median suggests: in the sample's External Intervention scenario every listed change gives an `end_median` of 5, but each one, re-run, settles at 50, its `start_median`. |
| Q-near-1 stalemate | The run reports convergence but actors barely move. | Analyst check. The constructor warns only for the endpoint values `0.0` and `1.0`, not for high interior Q. | `ever_moved=False`, very small `max_shift`, and high `run_config.status_quo_probability`. | Revisit the Q rationale, run neighboring Q sensitivity, and justify any endpoint value. |
| Clustered-position median rigidity | The median/Condorcet outcome stays fixed while the weighted mean drifts. | Analyst check. | `median_positions` is flat but `weighted_means` or actor histories move. | Explain that the median is the BdM forecast, inspect clustered actors, and test plausible actor-position scenarios. |
| Uniform risk degeneracy | Risk propensities remain neutral because all security scores are equal. | Analyst check. The engine records the flag but does not warn. | `rounds[*].risk_degenerate=True`. | Check whether actor parameters are too uniform, split actors with distinct leverage, or treat the run as a degenerate diagnostic case. |
| Orientation sensitivity | Relabelling the ends of the axis (0 as 100) changes the forecast. The weighted-center compromise sort favors compromises toward `issue_min`, so the model is not mirror-symmetric. | Analyst check. | Rebuild the model with every position `p` replaced by `issue_min + issue_max - p` (scenario position changes too), run it, and map the final median back the same way. | Keep the orientation fixed and recorded across scenarios. If the mirrored forecast differs materially, report both and widen the range or lower the confidence. |

**What blocks rendering.** `generate_presentation.py` exits with code 50 (override with `--allow-degenerate`) when `degeneracy_warnings` is non-empty for the baseline or any scenario. It re-derives nothing: the engine's lists are the whole check. It requires all four diagnostic fields, so a `model.json` exported before 0.7.0 (which never checked `LOW_POLARIZATION`) fails validation with exit 20 and must be re-exported. A page rendered with `--allow-degenerate` carries a banner in the hero and in the prediction box, and a `DEGENERATE RUN` line in its citation.

Cautions and the four analyst checks never block rendering. The renderer prints each caution as a `CAUTION:` line; run the analyst checks by hand using the Step 5 diagnostics in SKILL.md.

## 8. Limitations

The model is only as good as the actor list and parameter estimates. It assumes a single issue dimension, interval-level positions (utility falls linearly with distance, so equal gaps mean equal stakes anywhere on the axis), fixed capabilities and salience during a run, unitary rational actors, smooth positional movement, and no hard escalation thresholds. The starting median is a weighted median and so depends only on the actors' order and weights, not on how the waypoints are spaced; the round dynamics do depend on spacing. The open-literature reconstruction also contains ambiguities, especially around `Q`, offer selection, and compromise quantification. This implementation makes those choices explicit and tests them against the Scholz/BDM emissions benchmark.

## 9. Evidence Base

What the open literature supports, and what it does not:

- **One in-sample reproduction.** Table 2 is a single worked example, the BDM (1994) EEC emissions case, and this engine reproduces it within the Section 1 tolerance. That shows the reconstruction matches the published trajectory; it is not a test of forecasting accuracy.
- **Other published examples did not reproduce.** Scholz et al. report that applying the algorithm "(using either Q=0.5 or Q=1.0) to the 1997 'Sultan' problem yielded wildly different results to those published" (section 8).
- **Sensitivity to Q.** "Recalling that Q relates to the probability of a status quo and is an arbitrary parameter, it is not desirable for results to be so sensitive" (section 8); in their example Greece and Belgium "change entire quadrants" between `Q = 1` and `Q = 0.5`. See the Q row in Section 5.
- **Instability.** "In general the results do not stabilise. There is no reason from examining the algorithm to expect that they should" (section 8). Table 2's round-6 collapse is the benchmark's own example. The engine has two detectors for it (Section 7): `POST_CONVERGENCE_OSCILLATION` when positions settle and then move again within the exported rounds, and `UNSTABLE_MEDIAN` when running longer would move the median. On the EEC-9 inputs at `Q = 1`, eight more rounds move the median between 7.0 and 9.9.
- **The authors' conclusion.** "Given these concerns, we conclude that adoption of BDM's model for agent development would be premature at this time" (section 9).
- **Accuracy claims don't transfer.** The accuracy figures that circulate for Bueno de Mesquita's work describe his proprietary models run with expert-panel inputs, and come from his own or other non-peer-reviewed accounts rather than independent out-of-sample tests. They say nothing about this open reconstruction or about inputs gathered by web research.
- **No out-of-sample validation.** This reconstruction has no published out-of-sample validation. Treat its output as a structured way to reason about the actors, not as a calibrated probability.
