# BDM Expected Utility Model — Methodology Reference

## 1. Overview

This skill implements the open-literature reconstruction of Bruce Bueno de Mesquita's expected utility model described by Scholz, Calbert & Smith, "Unravelling Bueno De Mesquita's group decision model" (2011). The implementation reproduces Scholz Table 2's EEC-9 medium-auto emissions trajectory within abs=0.4 across all 8 rounds.

The paper's text and its published Table 2 results are internally inconsistent in a few places: the literal eq. (31) denominator yields P > 1 for the EEC-9 inputs, and the eq. (25a/25b) pairwise-risk reading cannot reproduce the published trajectory. Where the paper text and Table 2 disagree, the implementation matches Table 2 — calibrated against jmckib's reference implementation (https://github.com/jmckib/bdm-scholz-expected-utility-model), which is the only known reproduction of the published trajectory. Each interpretive choice is documented in Section 5's ambiguity ledger.

The model is a structured thinking tool for multi-actor bargaining. It does not predict by averaging preferences alone. It first identifies the median-voter/Condorcet outcome on the issue spectrum, then estimates which actors have incentives to challenge, compromise with, or capitulate to others. Actor positions update over rounds, and the median/Condorcet position is the model's primary predicted outcome.

## 2. Inputs

Every analysis uses a single 0-100 issue spectrum with concrete endpoints. The implementation keeps the issue scale fixed: distance terms are divided by the issue range (`issue_max - issue_min`, defaulting to 100), not by the observed spread between the most extreme actors in a particular run. The renderer requires the default 0-100 scale (see `generate_presentation.validate_model`); custom ranges are engine-only and intended for benchmark reproductions such as the Scholz EEC-9 4-10 emissions scale.

Each actor has three parameters:

- **Position (`x_i`)**: the actor's preferred outcome on the 0-100 spectrum.
- **Capability (`c_i`)**: issue-specific leverage, entered as 0-100.
- **Salience (`s_i`)**: how much the actor cares about the issue, entered as 0-100 and normalized to 0-1 in expected-utility formulas.

Effective influence is `capability * normalized_salience`. The weighted mean is still exported as a diagnostic baseline, but it is not the BdM forecast.

## 3. Formula Ledger

The engine maps the Scholz appendix to code as follows:

1. **Actors and rounds**: `BDMModel.run()` copies actor state, validates inputs, and records position history.
2. **Neutral risk start**: the first expected-utility pass uses `r_i = 1` for every actor.
3. **Pairwise votes and median**: `pairwise_vote()` compares candidate positions using capability, salience, and distance utility; `median_position()` selects the Condorcet/median-voter position with deterministic tie handling.
4. **Base utilities**: `_base_utilities()` computes `U_s`, `U_f`, `U_b`, `U_w`, and `U_sq`.
5. **Alliance probability**: `alliance_probability()` computes `P_i_i` using a global-triple-sum denominator (per jmckib's reverse engineering of Scholz's original code): the numerator is the per-contest sum of positive pairwise votes; the denominator is `sum over (actor k, alt a1, alt a2) of |c_k s_k (|x_k - x_{a2}| - |x_k - x_{a1}|) / issue_range|`. If the denominator is zero or the two positions match, the probability is recorded as neutral `0.5`. This deviates from the paper's literal eq. (31), which yields P > 1 (uninterpretable) for the EEC-9 benchmark; see Section 5 ambiguity ledger.
6. **Status quo probability**: `Q` is required and analyst-chosen. BDM 1985 uses `Q=1.0`; BDM/Lalman 1986 and BDM 2009 use `Q=0.5`; other papers may omit an explicit value; Scholz 2011 treats `Q` as arbitrary and consequential.
7. **Expected utility**: `_expected_utility()` calculates challenge utility minus no-challenge utility, including target salience, status quo utility, and the `T` better/worse indicator. For risk propensity and no-challenge utility computations, EUs use pairwise risk (each actor's own `r_i`). For offer **classification** (inside `_offer_for_pair`), both EUs are recomputed using the target/receiver's risk — a Scholz deviation from the paper's eq. (25a/25b) text that is required to reproduce Table 2.
8. **Risk propensity**: `_risk_propensities()` derives actor-specific `r_i = (1 - R_i/3) / (1 + R_i/3)` from neutral-pass security scores. If every actor has the same security score, the engine uses neutral `r_i = 1` and records the degeneracy.
9. **Second EU pass**: expected utilities are recomputed with actor-specific risk.
10. **Offers and movement**: `_offers_for_round()` classifies conflict, compromise, capitulation, and stalemate; `_select_moves()` applies each actor's accepted offer simultaneously.
11. **Round advancement**: the model records median positions, weighted means, actor positions, risk, expected utilities, offers, accepted moves, and convergence status each round.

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

- **Conflict**: both actors have positive expected utility and the challenger's is strictly greater; the target adopts the challenger's position (deterministic full move). Scholz Section 6.1 describes the outcome as a lottery, but every known reproduction of Table 2 uses the deterministic-full reading.
- **Compromise**: the challenger has positive expected utility, the target has negative expected utility, and the challenger's enforceability exceeds the target's resistance magnitude; the target moves partway toward the challenger by `|EU_target| / EU_challenger` (Scholz eq. 35).
- **Capitulation**: the challenger has positive expected utility and the target has negative expected utility but compromise is not favored; the target adopts the challenger's position.
- **Stalemate**: neither side produces an enforceable move. A pair at the same position is always a stalemate, whatever its EUs (Section 5 ambiguity ledger "Co-located pairs").

Offer selection is per-target and category-first: CONFLICT > COMPROMISE > CAPITULATION > STALEMATE.

- Within CONFLICT and CAPITULATION: ties break by least movement, then by descending challenger EU, then alphabetical actor name.
- Within COMPROMISE: Scholz uses a "weighted-center" sort key — `(|EU_target| * x_target + |EU_challenger| * x_challenger) / (|EU_target| + |EU_challenger|)`. The compromise offer with the smallest weighted center wins. jmckib's comments call this "bizarre" and identify it as the source of the round-4 Belgium-Netherlands collapse in the EEC-9 reproduction; it is nonetheless required to reproduce the published Table 2 trajectory.

## 5. Ambiguity Ledger

The Scholz reconstruction is the public target specification, but several operational details remain interpretive. This implementation fixes those choices as part of the model contract:

| Ambiguity | Implementation choice | Rationale | Edge-case behavior | Test coverage | Residual risk |
|---|---|---|---|---|---|
| Status quo probability `Q` | `Q` is required and exported as `run_config.status_quo_probability` plus `run_config.q_rationale`. | Public BdM sources use different Q values; Scholz 2011 treats it as arbitrary and consequential, so the analyst must make the assumption visible. | Constructor rejects values outside `[0, 1]`; endpoint values `0.0` and `1.0` succeed with warnings because they can create degenerate dynamics. | Unit tests cover missing-Q guidance, bounds, endpoint warnings, export, and Q sensitivity. | Public sources do not prove a single universal `Q` for all applications. |
| Zero-denominator probabilities | Undefined alliance probabilities resolve to neutral `0.5`. | A contest with no directional support signal should not favor either actor. | Matching challenger/target positions and zero pairwise-vote denominators both return `0.5` without crashing. | Unit tests cover same-position and no-effective-power fixtures. | A proprietary implementation might use a different fallback or skip the contest. |
| Condorcet/median ties | Equal wins and margins choose the lower issue position. Margins within `1e-9` of the best margin (relative or absolute, via `math.isclose`) count as equal. | The paper does not specify every deterministic tie case; choosing the lower position keeps runs reproducible and conservative on the fixed spectrum. A head-to-head vote tie makes two candidates' margins equal in exact arithmetic, so comparing the raw floats would let summation-order noise, and therefore actor insertion order, override the lower-position rule. | Pairwise ties count as non-losses; final sort uses wins, margin (with the tolerance above), then lower position. | Unit tests construct equal-margin ties and assert the lower-position result. A 4-actor fixture whose later rounds hit margin ties asserts that all 24 insertion orders give the same trajectory, and a property test checks insertion-order invariance on grid inputs. | Different deterministic tie policies can change exact round trajectories in knife-edge cases. Through v0.6.1 margins were compared exactly, so a forecast from those versions could depend on actor order. |
| Alliance-probability denominator | `alliance_probability()` uses jmckib's global-triple-sum denominator (per his reverse-engineering of Scholz's original Fortran). Numerator is the per-contest positive-vote sum; denominator is `sum over (k, a1, a2) of |c_k s_k (|x_k - x_{a2}| - |x_k - x_{a1}|) / issue_range|`. | The paper's literal eq. (31) denominator is a NET sum that yields P > 1 (e.g., 68 for Belgium vs France in the EEC-9 case) — uninterpretable as a probability. The paper's text describes the formula as "who is with me / who is with me + who is against me, normalising," which permits a normalisation. jmckib's global triple-sum is the normalisation Scholz's published code actually computed, per jmckib's reverse engineering. | Zero-denominator and same-position contests return neutral `0.5`. | EEC-9 paper-oracle test pins the resulting trajectory to within abs=0.4 of Scholz Table 2 medians. | The triple-sum formula contradicts BDM's stated intent (per BDM and Lalman 1986). Alternative normalisations (per-contest sum of absolute values) would not reproduce Table 2. |
| Compromise and capitulation movement | Compromise moves the target by `abs(EU_ji) / EU_ij` of the distance toward the challenger (Scholz et al. 2011 eq. 35); capitulation moves the target to the challenger position. | The branch guard `EU_ij > abs(EU_ji)` keeps the compromise ratio in `(0, 1)`. | Proposed positions are clamped to the fixed issue range. | Unit tests cover synthetic compromise/capitulation cases. | None known. |
| Conflict movement | Conflict moves the target to the challenger's position (deterministic full move). | Scholz Section 6.1 describes the outcome as a lottery ("j or with some chance i acquiesces"), but every known reproduction of Scholz Table 2 — jmckib, dmasad, decisionmechanics — uses the deterministic-full reading. The probabilistic-expectation reading (preserved earlier as PR2) reproduces Belgium's round-1 individual position better but does not reproduce the round-6 collapse or the round 2-5 plateau in Table 2. | Proposed positions are clamped to the fixed issue range. | EEC-9 paper-oracle test verifies the round-6 collapse and round 7-8 recovery. | The deterministic-full reading is one of several valid representations of the underlying lottery; sampling the lottery directly would produce non-deterministic runs. |
| EU classification risk | For offer classification (inside `_offer_for_pair`), BOTH challenger and target EUs are computed using the target's (receiver's) risk. Risk propensity calculation and no-challenge utility branches keep pairwise risk (each actor's own `r`). | The paper's eq. (25a/25b) describe pairwise risk for ALL EU computations. The published Table 2 trajectory can only be reproduced under the single-receiver-risk reading. jmckib uses this for all EUs and admits it contradicts BDM's stated intent. We adopt it for classification only — risk propensity itself still uses pairwise — to preserve as much paper-fidelity as possible while reproducing Table 2. | If `risks[target]` is missing (an internal invariant violation), `_offer_for_pair` raises `KeyError`. | EEC-9 paper-oracle test verifies round-1 Belgium position and round-4 Belgium-Netherlands collapse. | The hybrid (pairwise for risk propensity, receiver-risk for classification) is not what Scholz's published code does; it is the minimum deviation required to match Table 2 while preserving paper-fidelity in the no-challenge utility branch. |
| Co-located pairs | `_classify_offer` returns a stalemate whenever challenger and target positions are equal (`math.isclose`, `abs_tol=1e-12`, the same test `alliance_probability` uses), before any EU comparison. | With equal positions `P = 0.5` and `U_s = U_f`, so `EU_ij` and `EU_ji` are equal in exact arithmetic and the pair can be neither a conflict, a compromise nor a capitulation. Comparing the floats let about one ulp of summation-order noise create a zero-shift "conflict"; as a top-category offer with the least movement, it beat every real offer to that target. | Actors become co-located during a run even when every starting position is distinct, because conflict and capitulation copy the challenger's position exactly. | Unit tests cover equal and ulp-different EUs at one position. A 4-actor fixture asserts identical trajectories across all 24 insertion orders; property tests check insertion-order invariance and that every accepted offer moves its target. | None known. Through v0.6.1 the engine compared the raw EUs, so phantom conflicts could pin actors and forecasts from those versions can differ. |
| Offer selection | Each target accepts one offer per round. Category-first: CONFLICT > COMPROMISE > CAPITULATION > STALEMATE. Within CONFLICT and CAPITULATION, ties break by least movement, then descending challenger EU, then alphabetical actor name. Within COMPROMISE, the sort key is Scholz's weighted-center `(|EU_target| * x_target + |EU_challenger| * x_challenger) / (|EU_target| + |EU_challenger|)`, smallest wins, with actor name as a tie-breaker. | Scholz Section 6.2 reads as enforceability-first ("Those better able to enforce their wishes than others can make their proposals stick. Given equally enforceable proposals, players move the least that they can"). The published Table 2 can only be reproduced with category-first plus the special compromise sort. jmckib's comments identify the compromise sort as "bizarre" and the source of the round-4 Belgium-Netherlands collapse in the EEC-9 case. | Stalemates are not emitted as offers; the category list applies only to conflict, compromise, and capitulation. Co-located pairs are always stalemates (see 'Co-located pairs'), so a zero-shift offer can never win the least-movement tie-break. | Unit tests cover competing offers, each tie-break level, and the special weighted-center compromise sort. | The weighted-center compromise sort is a known anomaly per jmckib's annotation; an alternative "least-movement compromise sort" reads more naturally from the paper text but does not reproduce the round-6 collapse. |

## 6. Output Contract

`BDMModel.export_model()` emits:

- `methodology: "scholz_2011_bdm_reconstruction"`
- `generated_at`: ISO 8601 UTC timestamp (seconds precision) captured at export time. The model itself is deterministic; this field makes the JSON non-deterministic across runs, which is intentional -- it stamps when the analysis was finalized for citation and provenance.
- `run_config`, including `status_quo_probability`, `q_rationale`, and `convergence_epsilon`
- `actors`
- `position_history`
- `median_positions` as the primary model trajectory
- `weighted_means` as a diagnostic baseline
- `rounds` with expected-utility, risk, offer, and convergence diagnostics
- `ever_moved`, `convergence_round`, and `polarization_index`
- optional `q_sensitivity` rows when `run_q_sensitivity()` has been called
- `scenarios`, where each scenario's `prediction` is the final median/Condorcet outcome

Presentations should describe the final median/Condorcet result as the model prediction. Weighted mean should be labeled as a naive or diagnostic baseline only.

## 7. Empirical Failure Modes

This table is the canonical list of known failure modes. The engine detects two of them automatically: it adds `TOTAL_CONVERGENCE` or `POST_CONVERGENCE_OSCILLATION` to `degeneracy_warnings` and emits the same text as a `UserWarning`. The other three are analyst checks. The engine exports the diagnostics they need, but nothing warns about them or blocks on them.

| Failure mode | Symptom | Detected by | Diagnostic | Remediation |
|---|---|---|---|---|
| Total convergence | Every actor ends at the same position and polarization falls to ~0. Common when one bloc has overwhelming weighted power and sweeps every contest within a few rounds. | Engine: `TOTAL_CONVERGENCE` warning. | `degeneracy_warnings` includes `TOTAL_CONVERGENCE`; all final positions are equal at one decimal place. | Treat the run as not a valid prediction. Consolidate actors so the model has meaningful counter-coalitions (SKILL.md Step 2). |
| Post-convergence oscillation | Positions appear to settle for several rounds, then a later round re-explodes. Common in Q-near-1 setups where a dominant bloc collapses an early contest and a downstream offer flips later. | Engine: `POST_CONVERGENCE_OSCILLATION` warning. | `degeneracy_warnings` includes `POST_CONVERGENCE_OSCILLATION`. `convergence_round` is `None` despite some intermediate rounds reporting `converged=True`. | Treat the run as not a valid prediction. Consolidate actors, lower Q, or rerun with explicit Q sensitivity to find a stable regime. |
| Q-near-1 stalemate | The run reports convergence but actors barely move. | Analyst check. The constructor warns only for the endpoint values `0.0` and `1.0`, not for high interior Q. | `ever_moved=False`, very small `max_shift`, and high `run_config.status_quo_probability`. | Revisit the Q rationale, run neighboring Q sensitivity, and justify any endpoint value. |
| Clustered-position median rigidity | The median/Condorcet outcome stays fixed while the weighted mean drifts. | Analyst check. | `median_positions` is flat but `weighted_means` or actor histories move. | Explain that the median is the BdM forecast, inspect clustered actors, and test plausible actor-position scenarios. |
| Uniform risk degeneracy | Risk propensities remain neutral because all security scores are equal. | Analyst check. The engine records the flag but does not warn. | `rounds[*].risk_degenerate=True`. | Check whether actor parameters are too uniform, split actors with distinct leverage, or treat the run as a degenerate diagnostic case. |

**What blocks rendering.** `generate_presentation.py` exits with code 50 (override with `--allow-degenerate`) for any section, baseline or scenario, where:

- `degeneracy_warnings` is non-empty (`TOTAL_CONVERGENCE` or `POST_CONVERGENCE_OSCILLATION`);
- all final actor positions are equal, which re-derives `TOTAL_CONVERGENCE` for `model.json` files written before the engine emitted warnings; or
- `polarization_index` is below `0.05` while actors still hold more than one distinct final position (`LOW_POLARIZATION`). This near-collapse check exists only in the renderer.

The three analyst checks never block rendering. Run them by hand using the Step 5 diagnostics in SKILL.md.

## 8. Limitations

The model is only as good as the actor list and parameter estimates. It assumes a single issue dimension, fixed capabilities and salience during a run, unitary rational actors, smooth positional movement, and no hard escalation thresholds. The open-literature reconstruction also contains ambiguities, especially around `Q`, offer selection, and compromise quantification. This implementation makes those choices explicit and tests them against the Scholz/BDM emissions benchmark.
