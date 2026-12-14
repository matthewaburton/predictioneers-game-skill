"""Scholz/Calbert/Smith reconstruction of BdM's expected utility model.

This module implements the mature open-literature reconstruction in Scholz,
Calbert & Smith, "Unravelling Bueno De Mesquita's group decision model"
(2011). The engine is calibrated against jmckib's reference implementation
(https://github.com/jmckib/bdm-scholz-expected-utility-model), which
reproduces Scholz Table 2's EEC-9 emissions trajectory to within
abs=0.4 across all 8 rounds. The paper text and the published Table 2
results diverge in a few places; where they conflict, the engine matches
the Table 2 results and documents the deviation in
``skill/references/methodology.md``.

"Scholz appendix step N" below refers to step N of the algorithm
enumerated in the appendix of Scholz, Calbert & Smith (2011), not to a
section of the paper labeled "Appendix N". Step numbers follow the
13-step appendix of the ICAART 2011 version of the paper; the steps are
also listed in plain English in ``skill/references/methodology.md``
Section 3.

* Scholz appendix steps 1-2 -> ``__init__`` and ``add_actor`` seed the
  issue scale and actor parameters; ``_risk_neutral_map`` initializes the
  first EU pass at ``r_i = 1``.
* Scholz appendix step 3 -> ``pairwise_vote()`` and ``median_position()``
  calculate comparative votes and the Condorcet/median-voter outcome
  ``mu``.
* Scholz appendix step 4 -> ``_base_utilities()`` calculates ``U_s``,
  ``U_f``, ``U_b``, ``U_w``, and ``U_sq`` on the fixed issue scale.
* Scholz appendix step 5 -> ``alliance_probability()`` calculates
  ``P_i_i`` using a global-triple-sum denominator (jmckib's
  normalization, which his comments describe as faithful to Scholz's
  code) over linear, risk-free votes. The paper's literal
  eq. (31) yields P > 1 for the EEC-9 benchmark and so cannot be the
  formula Scholz actually ran.
* Scholz appendix steps 6-9 -> ``_expected_utility_matrix()`` runs the
  neutral EU pass (``r_i = 1``) and ``_risk_propensities()`` transforms
  security scores into endogenous ``r_i``.
* Scholz appendix step 10 -> the second ``_expected_utility_matrix()``
  pass recomputes EUs with each actor's own ``r_i``.
* Scholz appendix step 11 -> ``_offers_for_round()`` and
  ``_select_moves()`` classify conflict/compromise/capitulation/stalemate
  offers (both EUs with the receiver's risk) and apply simultaneous
  accepted moves with deterministic tie handling.
* Scholz appendix steps 12-13 -> ``_run_round()`` advances the round,
  recording the median, weighted mean, position history, risk
  propensities, security scores, EU matrix, offers, accepted moves, and
  convergence status.

Each step above is anchored in the class body by ``# Section N -- ...``
banner comments; grep for ``# Section`` to navigate.

Named ambiguity decisions:

* ``Q`` is configurable and must be chosen explicitly.
* All distances use the fixed issue denominator ``issue_max - issue_min``
  rather than observed actor spread.
* The no-challenge utilities ``U_b`` and ``U_w`` follow Bueno de
  Mesquita (1985), the change in ``i``'s distance to ``j`` when ``j``
  moves to the median, not Scholz's eqs. (18)-(23), which sum the two
  distances. BDM's printed sign makes a move toward ``i`` a loss; the
  engine reads it as a gain.
* ``T`` is 1 when the median ``mu`` is at least as close to actor ``i``
  as the target is (``abs(x_i - mu) <= abs(x_i - x_j)``), so an exact
  tie gives ``T = 1``. Scholz et al. leave the tie open, but under BDM's
  utilities a tie is no change and scores ``U_sq`` either way;
  ``_tie_rule_check()`` re-runs every run under ``T = 0`` as a guard.
* Equal Condorcet margins choose the lower position.
* Ties are ties on every scale. Distances and positions are compared as
  shares of the issue range, and those within ``SHARE_TIE_TOLERANCE``
  count as equal, as do margins; EUs within ``EU_TIE_TOLERANCE`` count as
  equal. Comparing the raw floats let rounding noise settle ties that the
  rules below settle, on scales that can't store the positions exactly.
* CONFLICT movement is deterministic-full: the target moves to the
  challenger's position. The paper's "uncertain outcome" lottery language
  collapses to its more-probable branch, as in jmckib's Table 2
  reproduction.
* Offer **classification** uses the target's (receiver's) risk for both
  challenger_eu and target_eu. The paper's eq. (25a/25b) describe pairwise
  risk; the published Table 2 trajectory can only be reproduced under the
  receiver-risk reading. The challenger's whole EU, including the
  no-challenge branch, is recomputed with the target's risk; the neutral
  pass that derives risk propensities uses ``r_i = 1`` for everyone.
* Offer **selection** is category-first (CONFLICT > COMPROMISE >
  CAPITULATION > STALEMATE). Within CONFLICT/CAPITULATION, ties break to
  least movement. Within COMPROMISE, the smallest Scholz
  weighted-center key wins
  ``(|target_eu|*x_target + |challenger_eu|*x_challenger) /
   (|target_eu| + |challenger_eu|)``,
  which jmckib calls "bizarre" but which is what reproduces the round-6
  collapse in Scholz Table 2.
"""

from __future__ import annotations

import hashlib
import importlib.util
import itertools
import json
import math
import random
import re
import warnings
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, date, datetime
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _package_version
from pathlib import Path
from typing import Any, Literal, NotRequired, TypedDict, cast

OfferType = Literal["conflict", "compromise", "capitulation", "stalemate"]


class ActorData(TypedDict):
    """One actor's BdM parameters as stored on ``BDMModel.actors``."""

    pos: float
    cap: float
    sal: float
    color: str
    rationale: str


class ScenarioDict(TypedDict):
    """A sensitivity scenario with sparse per-actor parameter overrides."""

    name: str
    description: str
    changes: dict[str, dict[str, Any]]


class RunConfig(TypedDict):
    """Numerical configuration used for a model run."""

    issue_min: float
    issue_max: float
    status_quo_probability: float
    q_rationale: str
    convergence_epsilon: float


class UtilityBundle(TypedDict):
    """BdM base utilities for one ordered actor pair."""

    success: float
    failure: float
    better: float
    worse: float
    status_quo: float
    t_better: int


class ExpectedUtilityEntry(TypedDict):
    """Diagnostics for ``i`` challenging ``j``."""

    challenger: str
    target: str
    probability: float
    expected_utility: float
    utilities: UtilityBundle


class Offer(TypedDict):
    """A classified proposal made by ``challenger`` to ``target``."""

    challenger: str
    target: str
    offer_type: OfferType
    challenger_eu: float
    target_eu: float
    old_pos: float
    proposed_pos: float
    shift: float


class RoundDiagnostics(TypedDict):
    """One round's complete diagnostic output.

    ``median_position`` is the median at the start of the round, before its
    moves; ``weighted_mean`` is taken after them. ``expected_utilities`` is
    the final-pass EU matrix with each challenger's own risk. Classification
    used the target's risk for both EUs instead; those values are stored as
    ``challenger_eu`` and ``target_eu`` on each offer (methodology ledger,
    'EU classification risk').
    """

    round: int
    median_position: float
    weighted_mean: float
    risk_propensities: dict[str, float]
    security_scores: dict[str, float]
    risk_degenerate: bool
    expected_utilities: dict[str, dict[str, ExpectedUtilityEntry]]
    offers: list[Offer]
    accepted_offers: list[Offer]
    max_shift: float
    converged: bool
    events: list[dict[str, Any]]


class RunResults(TypedDict):
    """The return shape of ``BDMModel.run()``."""

    initial_weighted_mean: float
    final_weighted_mean: float
    initial_median_position: float
    final_median_position: float
    weighted_means: list[float]
    median_positions: list[float]
    position_history: dict[str, list[float]]
    rounds: list[RoundDiagnostics]
    final_actors: dict[str, ActorData]
    influence_shares: dict[str, float]
    run_config: RunConfig
    methodology: str
    converged: bool
    ever_moved: bool
    convergence_round: int | None
    polarization_index: float
    degeneracy_warnings: list[str]
    median_stability: MedianStability
    median_pivot: MedianPivot
    tie_rule_check: TieRuleCheck
    cautions: list[str]


class ScenarioRunResults(RunResults):
    """A ``RunResults`` plus the scenario metadata that produced it."""

    scenario_name: str
    scenario_description: str
    scenario_changes: dict[str, dict[str, Any]]


class MedianStability(TypedDict):
    """How far the median moves if the run continues past ``num_rounds``.

    ``min``/``max``/``range`` cover the reported final median plus the
    medians of ``extra_rounds`` further rounds simulated on a copy. Those
    rounds are diagnostic only and never appear in ``median_positions``.
    """

    extra_rounds: int
    min: float
    max: float
    range: float
    stable: bool


class MedianFlip(TypedDict):
    """A one-actor parameter change that moves the median.

    ``value`` is the changed parameter's new value, ready to use in
    ``create_scenario()``. ``start_median`` is the median of the starting
    positions with the change: exactly the round-0 median a scenario with
    that change would have. ``end_median`` is the median of this run's
    final positions with the change, without re-running the dynamics.
    Neither says where a re-run would settle; only a scenario shows that.
    """

    actor: str
    parameter: Literal["capability", "salience"]
    value: float
    start_median: float
    end_median: float


class MedianPivot(TypedDict):
    """How close the median is to moving.

    ``slack_share`` is the share of total effective power that would have
    to cross the final median position to move it. ``flips`` lists every
    one-actor capability or salience change of ``step`` points
    (``KNIFE_EDGE_PARAMETER_STEP``) that moves the median at the starting
    positions or at the final positions. Both are static checks: re-running
    the dynamics for every candidate would multiply the cost of a run.
    """

    position: float
    actors: list[str]
    slack_share: float
    step: float
    flips: list[MedianFlip]


class TieRuleCheck(TypedDict):
    """The run's median under the other reading of the no-challenge tie.

    Scholz's no-challenge cases leave the tie ``|x_i - mu| == |x_i - x_j|``
    open, and every challenge against an actor at the median is one. The
    engine reads it as ``T = 1``; this check re-runs the same starting
    positions with ``T = 0`` for the same rounds, then as many again on a
    copy, as ``MedianStability`` does, so that a strict run still moving at
    the last exported round shows its whole span. ``strict_min`` and
    ``strict_max`` cover its median from the last exported round on, and
    ``strict_stable`` applies the ``median_stability`` test to that span.
    ``max_difference`` is how far that span reaches beyond the run's own
    ``median_stability`` span (the larger gap between their lows or their
    highs), and ``sensitive`` is true when it exceeds ``TIE_RULE_TOLERANCE``
    of the issue range. ``applies`` is false at ``Q = 1``, where ``T`` has
    no effect; the strict values are then the run's own. Since 0.10.0 the
    engine's no-challenge utilities follow BDM (1985), under which a tie
    scores ``U_sq`` whatever ``T`` is, so the strict run matches the run
    and ``sensitive`` stays false; the check is kept as a guard.
    """

    applies: bool
    strict_final_median: float
    strict_median_positions: list[float]
    strict_min: float
    strict_max: float
    strict_stable: bool
    max_difference: float
    sensitive: bool


class QSensitivityResult(TypedDict):
    """Compact comparison row for a neighboring Q run.

    A neighbor feeds the forecast range, so it carries the run's own
    warnings, cautions, polarization and median stability: a degenerate or
    unsettled neighbor says little about how robust the forecast is to Q.
    A neighbor's warnings never block rendering; the sweep is not the
    forecast.
    """

    q: float
    final_median_position: float
    final_weighted_mean: float
    median_positions: list[float]
    ever_moved: bool
    converged: bool
    convergence_round: int | None
    polarization_index: float
    degeneracy_warnings: list[str]
    cautions: list[str]
    median_stability: MedianStability


class ActorExport(TypedDict):
    """One actor's inputs as ``export_model()`` writes them."""

    name: str
    pos: float
    cap: float
    sal: float
    color: str
    rationale: str


class ScenarioExport(TypedDict):
    """One run under ``scenarios`` in ``model.json``; the baseline is one too.

    ``prediction`` and ``median`` are the same final median; ``mean`` is
    the final weighted mean, a diagnostic; ``actors`` maps each actor
    to its final position; ``changes`` is empty for the baseline.
    """

    title: str
    description: str
    changes: dict[str, dict[str, float]]
    prediction: float
    median: float
    median_positions: list[float]
    mean: float
    actors: dict[str, float]
    converged: bool
    ever_moved: bool
    convergence_round: int | None
    polarization_index: float
    degeneracy_warnings: list[str]
    median_stability: MedianStability
    median_pivot: MedianPivot
    tie_rule_check: TieRuleCheck
    cautions: list[str]


class Band(TypedDict):
    """A stretch of the issue scale that the forecast is scored on.

    ``low`` is inside the band and ``high`` is not, except in the last
    band, which ends at ``issue_max`` and includes it. ``label`` names the
    band in a few words; ``description`` says what an observer would see
    on the resolution date if the outcome lies in it.
    """

    low: float
    high: float
    label: str
    description: str


class ForecastDefinition(TypedDict):
    """What the forecast is about: when it resolves and how it is scored.

    Set with ``define_forecast()`` before the model runs. The bands tile
    the issue scale without gaps or overlaps.
    """

    resolution_date: str
    bands: list[Band]


class InputRanges(TypedDict):
    """One actor's plausible range for each parameter, as ``[low, high]``.

    Each range holds the actor's point estimate; a zero-width range says
    the analyst is sure of the value.
    """

    position: list[float]
    capability: list[float]
    salience: list[float]


class EnsembleOutcomes(TypedDict):
    """Per-draw results of ``run_ensemble()``, one list entry per draw.

    ``median`` is the draw's final median under the engine's reading of the
    no-challenge tie, ``settled`` whether it holds with more rounds
    (``median_stability``), and ``median_min``-``median_max`` the span the
    median covers from the final round through the extra rounds;
    ``strict_median``, ``strict_settled`` and ``strict_min``-``strict_max``
    are the same under the strict reading (``tie_rule_check``). At ``Q = 1``
    the two readings are one. ``start_median`` and ``weighted_mean`` are the
    draw's two benchmarks, taken from its drawn inputs before any round: the
    round-0 median and the round-0 capability-times-salience weighted mean
    (the compromise model).
    """

    q: list[float]
    median: list[float]
    settled: list[bool]
    median_min: list[float]
    median_max: list[float]
    strict_median: list[float]
    strict_settled: list[bool]
    strict_min: list[float]
    strict_max: list[float]
    start_median: list[float]
    weighted_mean: list[float]


#: One ensemble draw under one reading: final median, settled, span low, span high.
DrawRun = tuple[float, bool, float, float]


class BandShares(TypedDict):
    """The share of draws that land in each band, in band order.

    A draw lands in a band when its median settles there, or when it never
    settles but its whole span stays inside the band (``draw_band()``).
    """

    engine: list[float]
    strict: list[float]


class BenchmarkShares(TypedDict):
    """Each benchmark's share of the draws in each band, in band order.

    The benchmarks forecast without the bargaining rounds, from the same
    drawn inputs as the model: ``starting_median`` is the round-0 median and
    ``weighted_mean`` the round-0 capability-times-salience weighted mean
    (the compromise model). A benchmark is one value per draw, so every draw
    lands in a band and each benchmark's shares add up to 1.
    """

    starting_median: list[float]
    weighted_mean: list[float]


class BetweenBandsShares(TypedDict):
    """The share of draws whose median doesn't settle in one band, per reading.

    Such a draw's median keeps moving across a band edge through the extra
    rounds, so the model can't place it in a band.
    """

    engine: float
    strict: float


class EnsembleResult(TypedDict):
    """Where the forecast lands when the inputs are drawn from their ranges.

    Each draw takes every actor's position, capability and salience, and
    Q, from a triangular distribution over its range peaked at the point
    estimate, and runs the model under both readings of the no-challenge
    tie. A draw lands in a band when its median settles there or, if it
    never settles, when its span through the extra rounds stays inside the
    band; a draw whose median keeps crossing a band edge counts in
    ``between_bands``, so each reading's band shares and between-bands share
    add up to 1 (up to rounding). ``readings_agree`` is true when every
    draw lands in the same band, or in none, under both readings.
    ``benchmark_shares`` places each draw's starting median and weighted
    mean in the bands, so the model's shares can be read against forecasts
    made without the bargaining rounds from the same inputs.
    ``warning_counts`` counts the draws whose engine-reading run raised each
    degeneracy warning code; such draws still count in their band. The
    strict reading's runs aren't checked: the codes that depend on the
    starting positions are the same under both readings, and checking the
    strict reading's rounds too would take a second strict run per draw.
    """

    draws: int
    seed: int
    distribution: Literal["triangular"]
    q_range: list[float]
    ranges: dict[str, InputRanges]
    outcomes: EnsembleOutcomes
    band_shares: BandShares
    between_bands: BetweenBandsShares
    readings_agree: bool
    benchmark_shares: BenchmarkShares
    warning_counts: dict[str, int]


class ModelExport(TypedDict):
    """The ``model.json`` document: what ``export_model_dict()`` returns.

    The top level repeats the baseline run's trajectory and diagnostics;
    ``scenarios`` holds the baseline again under ``BASELINE_KEY`` and every
    scenario. ``q_sensitivity`` is present when ``run_q_sensitivity()`` ran
    for this state, ``forecast`` when ``define_forecast()`` was called, and
    ``ensemble`` when ``run_ensemble()`` ran for this state.
    ``input_fingerprint`` is a SHA-256 of the inputs that decide the
    numbers (see ``input_fingerprint()``), so a record of the forecast can
    name the run it came from.
    """

    methodology: str
    generated_at: str
    engine_version: str
    run_config: RunConfig
    actors: list[ActorExport]
    position_history: dict[str, list[float]]
    median_positions: list[float]
    weighted_means: list[float]
    rounds: list[RoundDiagnostics]
    converged: bool
    ever_moved: bool
    convergence_round: int | None
    polarization_index: float
    degeneracy_warnings: list[str]
    median_stability: MedianStability
    median_pivot: MedianPivot
    tie_rule_check: TieRuleCheck
    cautions: list[str]
    scenarios: dict[str, ScenarioExport]
    input_fingerprint: str
    q_sensitivity: NotRequired[list[QSensitivityResult]]
    forecast: NotRequired[ForecastDefinition]
    ensemble: NotRequired[EnsembleResult]


@dataclass(frozen=True)
class _CondorcetResult:
    position: float
    wins: int
    margin: float
    tied: bool


class _MissingStatusQuoProbability:
    """Sentinel allowing a custom missing-Q TypeError."""


_MISSING_Q = _MissingStatusQuoProbability()

# The report template appends a two-digit alpha suffix to actor colors
# (e.g. '#4a7fb5' -> '#4a7fb555'), so only the #rrggbb form is valid.
HEX_COLOR_PATTERN = re.compile(r"#[0-9a-fA-F]{6}")

# Key under which run_all_scenarios() stores the baseline run. It is also
# the baseline's key in the exported ``scenarios`` map, so no scenario may
# use it.
BASELINE_KEY = "baseline"

# Detection thresholds. Tolerances are fractions of the issue range, so they
# mean the same thing on any scale. The first two apply to the starting
# positions (NO_DISAGREEMENT, which blocks rendering) and to the final ones
# (TOTAL_CONVERGENCE and LOW_POLARIZATION, cautions that do not block).
#: All positions within this share of the range count as one position.
TOTAL_CONVERGENCE_TOLERANCE = 0.001
#: polarization_index below this is LOW_POLARIZATION.
LOW_POLARIZATION_THRESHOLD = 0.05
#: A median that moves more than this share of the range during the extra
#: diagnostic rounds is UNSTABLE_MEDIAN.
UNSTABLE_MEDIAN_TOLERANCE = 0.05
#: Size, in points, of the one-actor capability or salience change tested
#: for KNIFE_EDGE_MEDIAN.
KNIFE_EDGE_PARAMETER_STEP = 5.0
#: When the strict reading of the no-challenge tie reaches more than this
#: share of the range beyond the run's own median span (the last exported
#: round and the extra rounds after it), the run is TIE_RULE_SENSITIVE.
TIE_RULE_TOLERANCE = 0.05

# Tie tolerances. Equal in exact arithmetic is not equal in floating point:
# on a scale that can't store the positions exactly (0-1 in steps of 0.05),
# two equal distances can differ in the last bits, so comparing raw floats
# lets rounding noise, not the documented rule, settle a tie, and the same
# analysis can come out differently on another scale.
#: Shares of the issue range (positions, distances, the compromise key) and
#: Condorcet margins within this of each other, relative or absolute, are
#: equal.
SHARE_TIE_TOLERANCE = 1e-9
#: Expected utilities within this of each other are equal. Each is a
#: difference of utilities between -2 and 2, so its noise is about 1e-16,
#: while the smallest real EUs, between actors about to share a position,
#: are still about 1e-10.
EU_TIE_TOLERANCE = 1e-12

# Ensembles (run_ensemble). With 200 draws a band's share is good to about
# 7 points either way, 95% of the time.
#: Draws when the caller doesn't choose.
DEFAULT_ENSEMBLE_DRAWS = 200
#: Seed when the caller doesn't choose. A fixed seed makes the same inputs
#: give the same ensemble; and since each actor's draws come from their own
#: stream (``_draw_stream``), changing one input leaves every other actor's
#: draws where they were, so a difference between two runs comes from the
#: change and not from new luck.
DEFAULT_ENSEMBLE_SEED = 1
#: How many bands a forecast may define.
MIN_BANDS = 2
MAX_BANDS = 7
RESOLUTION_DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")
INPUT_RANGE_KEYS = ("position", "capability", "salience")


def _triangular(u: float, low: float, mode: float, high: float) -> float:
    """The value at quantile ``u`` of a triangular distribution.

    Written out rather than using ``random.triangular``, so the draws depend
    only on ``random.random()``, which Python keeps the same across versions
    for a given seed.
    """
    if high <= low:
        return low
    width = high - low
    if u < (mode - low) / width:
        return low + math.sqrt(u * width * (mode - low))
    return high - math.sqrt((1.0 - u) * width * (high - mode))


def _draw_stream(seed: int, draw: int, name: str) -> random.Random:
    """The random stream for one actor (or ``Q``) in one draw.

    String seeds are hashed with SHA-512, the same on every platform and
    Python version.
    """
    return random.Random(f"{seed}:{draw}:{name}")


def band_index(value: float, bands: list[Band]) -> int:
    """The band holding ``value``: low edge inside, high edge in the next."""
    for index, band in enumerate(bands[:-1]):
        if value < band["high"]:
            return index
    return len(bands) - 1


def _is_finite_number(value: object) -> bool:
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _range_problem(
    bounds: object, value: float, floor: float, ceiling: float
) -> str | None:
    """What is wrong with ``bounds`` as a ``[low, high]`` range for ``value``."""
    if (
        not isinstance(bounds, list | tuple)
        or len(cast("list[Any]", bounds)) != 2
        or not all(_is_finite_number(bound) for bound in cast("list[Any]", bounds))
    ):
        return f"must be [low, high], two numbers; got {bounds!r}."
    low, high = float(bounds[0]), float(bounds[1])
    if not low <= value <= high:
        return (
            f"[{low:g}, {high:g}] must hold the point estimate {value:g}; "
            f"write [{value:g}, {value:g}] if you are sure of it."
        )
    if low < floor or high > ceiling:
        return f"[{low:g}, {high:g}] must lie within {floor:g}-{ceiling:g}."
    return None


def _band_problems(band: object, path: str) -> list[str]:
    """What is wrong with one band, taken on its own."""
    if not isinstance(band, dict):
        return [f"{path} must be a mapping with low, high, label and description."]
    data = cast("dict[str, Any]", band)
    problems = []
    for key in ("low", "high"):
        if not _is_finite_number(data.get(key)):
            problems.append(f"{path}.{key} must be a number.")
    for key in ("label", "description"):
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            problems.append(f"{path}.{key} must be non-empty text.")
    extra = sorted(set(data) - {"low", "high", "label", "description"})
    if extra:
        problems.append(f"{path} has unknown keys {extra}.")
    if not problems and data["low"] >= data["high"]:
        problems.append(f"{path}: low must be below high.")
    return problems


def draw_band(
    median: float, settled: bool, low: float, high: float, bands: list[Band]
) -> int | None:
    """The band an ensemble draw lands in, or ``None`` if it can't be placed.

    A settled draw lands where its median settled. A draw that doesn't
    settle lands in a band only when its whole span, ``low``-``high`` from
    the final round through the extra rounds, stays inside that band; one
    that keeps crossing a band edge lands in none. A value on an edge
    counts in the upper band, as in ``band_index()``.
    """
    if settled:
        return band_index(median, bands)
    first = band_index(low, bands)
    return first if band_index(high, bands) == first else None


def _reading_bands(
    medians: list[float],
    settled: list[bool],
    lows: list[float],
    highs: list[float],
    bands: list[Band],
) -> list[int | None]:
    return [
        draw_band(median, is_settled, low, high, bands)
        for median, is_settled, low, high in zip(
            medians, settled, lows, highs, strict=True
        )
    ]


def _reading_shares(
    placed: list[int | None], bands: list[Band]
) -> tuple[list[float], float]:
    """Each band's share of the draws, and the share placed in no band."""
    counts = [0] * len(bands)
    unsettled = 0
    for index in placed:
        if index is None:
            unsettled += 1
        else:
            counts[index] += 1
    total = len(placed)
    return [round(count / total, 4) for count in counts], round(unsettled / total, 4)


def _ties(value: float, other: float) -> bool:
    """Whether two shares of the range, or two margins, are equal (see above)."""
    return math.isclose(
        value, other, rel_tol=SHARE_TIE_TOLERANCE, abs_tol=SHARE_TIE_TOLERANCE
    )


def _eu_ties(value: float, other: float) -> bool:
    """Whether two expected utilities are equal up to rounding noise."""
    return math.isclose(value, other, rel_tol=0.0, abs_tol=EU_TIE_TOLERANCE)


def _eu_exceeds(value: float, other: float) -> bool:
    """Whether expected utility ``value`` exceeds ``other`` by more than noise."""
    return value > other and not _eu_ties(value, other)


def _with_parameter(
    data: ActorData, key: Literal["cap", "sal"], value: float
) -> ActorData:
    """Return a copy of ``data`` with one capability or salience value changed."""
    changed = data.copy()
    changed[key] = value
    return changed


def _check_name(name: str, kind: str) -> None:
    """Reject empty names and names with leading or trailing whitespace.

    Content files refer to actors and scenarios by exact name, so a stray
    space would make a key that silently matches nothing.
    """
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"{kind} name must not be empty.")
    if name != name.strip():
        raise ValueError(
            f"{kind} name {name!r} has leading or trailing whitespace. "
            "Remove it so the name matches content-file keys exactly."
        )


def _check_not_baseline_key(name: str) -> None:
    """Reject scenario names that would collide with the baseline run."""
    if name.strip().casefold() == BASELINE_KEY:
        raise ValueError(
            f"Scenario name {name!r} is reserved: {BASELINE_KEY!r} is the key "
            "for the baseline run, so a scenario with that name would replace "
            "the baseline forecast. Choose another name."
        )


def _resolve_engine_version() -> str:
    """Return the skill version, for recording in exported model JSON.

    Mirrors ``generate_presentation._resolve_skill_version()``. The engine
    does not import the renderer, so the lookup is repeated here:

    1. Skill archive layout: ``SKILL_VERSION`` from the sibling
       ``scripts/_version.py`` that the build writes.
    2. Installed package metadata for ``predictioneers-game``.
    3. ``predictioneers_game.__version__``.
    4. ``"unknown"``.
    """
    module_path = Path(__file__).resolve()
    if module_path.parent.name == "scripts":
        version_path = module_path.parent / "_version.py"
        if version_path.is_file():
            spec = importlib.util.spec_from_file_location(
                "_predictioneers_engine_version", version_path
            )
            if spec is not None and spec.loader is not None:
                module = importlib.util.module_from_spec(spec)
                try:
                    spec.loader.exec_module(module)
                    version = getattr(module, "SKILL_VERSION", None)
                    if isinstance(version, str):
                        return version
                except (OSError, SyntaxError):
                    pass
    try:
        return _package_version("predictioneers-game")
    except PackageNotFoundError:
        pass
    try:
        import predictioneers_game

        version = getattr(predictioneers_game, "__version__", None)
        if isinstance(version, str):
            return version
    except ImportError:
        pass
    return "unknown"


class BDMModel:
    """Bueno de Mesquita expected utility model, Scholz reconstruction."""

    methodology = "scholz_2011_bdm_reconstruction"

    def __init__(
        self,
        *,
        status_quo_probability: float | _MissingStatusQuoProbability = _MISSING_Q,
        q_rationale: str = "",
        issue_min: float = 0.0,
        issue_max: float = 100.0,
        convergence_epsilon: float = 0.01,
    ) -> None:
        """Construct an empty model with no actors and no scenarios."""
        if not math.isfinite(issue_min):
            raise ValueError("issue_min must be finite.")
        if not math.isfinite(issue_max):
            raise ValueError("issue_max must be finite.")
        if issue_max <= issue_min:
            raise ValueError("issue_max must be greater than issue_min.")
        if isinstance(status_quo_probability, _MissingStatusQuoProbability):
            raise TypeError(
                "status_quo_probability is required.\n"
                "Choose Q as an explicit analytical judgment: lower values "
                "(roughly 0.3-0.5, a heuristic rather than a published calibration) "
                "model active crisis or collapsing equilibrium, "
                "mid values (0.6-0.8) model moderate status-quo bias, and high "
                "values (0.9-1.0) model entrenched inertia.\n"
                "Pass q_rationale with a short explanation of the choice."
            )
        status_quo = float(status_quo_probability)
        if not math.isfinite(status_quo):
            raise ValueError("status_quo_probability must be finite.")
        if not 0.0 <= status_quo <= 1.0:
            raise ValueError("status_quo_probability must be between 0 and 1.")
        if status_quo in {0.0, 1.0}:
            warnings.warn(
                "Endpoint status_quo_probability values (0.0 or 1.0) are usually "
                "parameter errors and can create degenerate dynamics.",
                UserWarning,
                stacklevel=2,
            )
        if not math.isfinite(convergence_epsilon):
            raise ValueError("convergence_epsilon must be finite.")
        if convergence_epsilon < 0:
            raise ValueError("convergence_epsilon must be non-negative.")

        self.actors: dict[str, ActorData] = {}
        self.scenarios: dict[str, ScenarioDict] = {}
        self.status_quo_probability = status_quo
        self.q_rationale = q_rationale
        self.issue_min = float(issue_min)
        self.issue_max = float(issue_max)
        self.convergence_epsilon = float(convergence_epsilon)
        self._q_sensitivity_results: list[QSensitivityResult] | None = None
        self._q_sensitivity_fingerprint: tuple[Any, ...] | None = None
        self.forecast: ForecastDefinition | None = None
        self._ensemble_result: EnsembleResult | None = None
        self._ensemble_fingerprint: tuple[Any, ...] | None = None
        # Only _tie_rule_check() sets this, and only for its own re-run: the
        # strict reading is a diagnostic, never an option for a forecast.
        self._strict_no_challenge_tie = False

    @property
    def issue_range(self) -> float:
        """Return the fixed denominator for all distance utilities."""
        return self.issue_max - self.issue_min

    def _same_position(self, first: float, second: float) -> bool:
        """Whether two positions are one, up to rounding noise.

        They are when they lie within ``SHARE_TIE_TOLERANCE`` of the issue
        range of each other, on any scale.
        """
        return _ties(abs(first - second) / self.issue_range, 0.0)

    def run_config(self) -> RunConfig:
        """Return serializable run configuration."""
        return {
            "issue_min": self.issue_min,
            "issue_max": self.issue_max,
            "status_quo_probability": self.status_quo_probability,
            "q_rationale": self.q_rationale,
            "convergence_epsilon": self.convergence_epsilon,
        }

    def add_actor(
        self,
        name: str,
        position: float,
        capability: float,
        salience: float,
        color: str = "#888888",
        rationale: str = "",
    ) -> None:
        """Add an actor to the model after validating its inputs.

        Names must be unique and have no leading or trailing whitespace.
        Position must lie within the issue bounds, capability and salience
        within 0-100, and color must be a 6-digit hex string (#rrggbb).
        """
        _check_name(name, "Actor")
        if name in self.actors:
            raise ValueError(
                f"An actor named {name!r} already exists. Actor names must be "
                "unique; build a new model to change an actor's parameters."
            )
        if not isinstance(color, str) or not HEX_COLOR_PATTERN.fullmatch(color):
            raise ValueError(
                f"Color for {name!r} must be a 6-digit hex string such as "
                f"'#4a7fb5', got {color!r}."
            )
        pos = float(position)
        cap = float(capability)
        sal = float(salience)
        if not self.issue_min <= pos <= self.issue_max:
            raise ValueError(
                f"Position for {name!r} must be between "
                f"{self.issue_min:g} and {self.issue_max:g}."
            )
        if not 0.0 <= cap <= 100.0:
            raise ValueError(f"Capability for {name!r} must be between 0 and 100.")
        if not 0.0 <= sal <= 100.0:
            raise ValueError(f"Salience for {name!r} must be between 0 and 100.")

        self.actors[name] = {
            "pos": pos,
            "cap": cap,
            "sal": sal,
            "color": color,
            "rationale": rationale,
        }

    # =================================================================
    # Section 0 -- Power and influence (project utilities)
    # =================================================================

    def effective_power(self, actor_data: ActorData) -> float:
        """Calculate effective power as capability times normalized salience.

        Equation: power_i = c_i * (s_i / 100)

        Used by every paper-step calculation; weights every actor's
        contribution wherever capability times salience appears.
        """
        return actor_data["cap"] * (actor_data["sal"] / 100.0)

    def weighted_mean(self, actors: dict[str, ActorData]) -> float:
        """Calculate the capability-times-salience weighted mean position.

        Not the BdM prediction, which is the median/Condorcet outcome from
        `median_position`. At round 0 it is the compromise model, a benchmark
        the ensemble scores beside the model (``benchmark_shares``); after
        later rounds it is a diagnostic of where the actors have moved.
        """
        total_weight = 0.0
        total_wp = 0.0
        for data in actors.values():
            weight = self.effective_power(data)
            total_weight += weight
            total_wp += data["pos"] * weight
        if total_weight == 0:
            return (self.issue_min + self.issue_max) / 2.0
        return total_wp / total_weight

    def influence_shares(
        self, actors: dict[str, ActorData] | None = None
    ) -> dict[str, float]:
        """Calculate each actor's share of total effective influence."""
        actor_map = actors or self.actors
        total = sum(self.effective_power(data) for data in actor_map.values())
        if total == 0:
            return {}
        return {
            name: round(self.effective_power(data) / total * 100, 1)
            for name, data in actor_map.items()
        }

    # =================================================================
    # Section 1-2 -- Actor init and neutral risk seed (Scholz appendix steps 1-2)
    # =================================================================

    def _risk_neutral_map(self, actors: dict[str, ActorData]) -> dict[str, float]:
        """Return r_i = 1.0 for every actor.

        Scholz et al. (2011), appendix step 2.

        Seeds the neutral-risk first EU pass. Endogenous risk propensities
        (appendix steps 8-9, see `_risk_propensities`) are derived from the
        security scores produced by this neutral pass.
        """
        return dict.fromkeys(actors, 1.0)

    # =================================================================
    # Section 3 -- Pairwise vote and Condorcet/median (Scholz appendix step 3)
    # =================================================================

    def pairwise_vote(
        self, actors: dict[str, ActorData], proposal: float, alternative: float
    ) -> float:
        """Return votes for ``proposal`` over ``alternative``.

        Scholz et al. (2011), appendix step 3.
        Equation:
            v_jk = sum_i power_i * (|x_i - x_k| - |x_i - x_j|) / issue_range

        Positive return values mean ``proposal`` defeats ``alternative``.
        """
        total = 0.0
        for data in actors.values():
            proposal_distance = abs(data["pos"] - proposal)
            alternative_distance = abs(data["pos"] - alternative)
            total += (
                self.effective_power(data)
                * (alternative_distance - proposal_distance)
                / self.issue_range
            )
        return total

    def _condorcet_result(self, actors: dict[str, ActorData]) -> _CondorcetResult:
        """Rank candidate positions by Condorcet/median-voter criteria.

        Scholz et al. (2011), appendix step 3 (worker for `median_position`).

        Returns the winning `_CondorcetResult` ranked by
        `(wins, margin, -position)`: most pairwise wins first, then largest
        aggregate margin, then lower issue position as a deterministic
        tie-break.

        Margins that `_ties` the best margin count as equal.
        A head-to-head vote tie makes two candidates' margins equal in
        exact arithmetic, and comparing the raw floats would let
        summation-order noise override the lower-position tie-break.
        """
        candidates = sorted({data["pos"] for data in actors.values()})
        if len(candidates) == 1:
            return _CondorcetResult(candidates[0], wins=0, margin=0.0, tied=False)

        scored: list[_CondorcetResult] = []
        for candidate in candidates:
            wins = 0
            margin = 0.0
            tied = False
            for alternative in candidates:
                if candidate == alternative:
                    continue
                vote = self.pairwise_vote(actors, candidate, alternative)
                margin += vote
                if math.isclose(vote, 0.0, abs_tol=1e-12):
                    tied = True
                    wins += 1
                elif vote > 0:
                    wins += 1
            scored.append(_CondorcetResult(candidate, wins, margin, tied))

        best_wins = max(item.wins for item in scored)
        contenders = [item for item in scored if item.wins == best_wins]
        best_margin = max(item.margin for item in contenders)
        finalists = [item for item in contenders if _ties(item.margin, best_margin)]
        return min(finalists, key=lambda item: item.position)

    def median_position(self, actors: dict[str, ActorData]) -> float:
        """Return the Condorcet/median-voter position for the current round.

        Scholz et al. (2011), appendix step 3.

        Ties are deterministic: equal wins and margins choose the lower
        issue position so repeated runs cannot drift on insertion order.
        See ambiguity ledger row 'Condorcet/median ties'.
        """
        return self._condorcet_result(actors).position

    # =================================================================
    # Section 4 -- Base utilities (Scholz appendix step 4)
    # =================================================================

    def _distance_base(self, value: float) -> float:
        """Clamp utility bases to the real-valued range before exponentiation.

        Scholz et al. (2011), appendix step 4 (helper).

        Utilities are computed as `base ** r_i` for actor-specific `r_i`.
        Floating-point drift near 0 or 1 can push the base outside [0, 1]
        and produce a complex number when `r_i` is non-integer; this clamp
        keeps the base real-valued.
        """
        return max(0.0, min(1.0, value))

    def _base_utilities(
        self,
        actors: dict[str, ActorData],
        perspective: str,
        target: str,
        median: float,
        risk: float,
    ) -> UtilityBundle:
        """Calculate U_s, U_f, U_b, U_w, U_sq and the T indicator.

        Scholz et al. (2011), appendix step 4, except U_b and U_w, which
        follow Bueno de Mesquita (1985) rather than Scholz's eqs. (18)-(23).
        Equations (with d = |x_i - x_j| / issue_range, the target's distance
        now, and d_mu = |x_i - mu| / issue_range, its distance once it has
        moved to the median):

            U_s  = 2 - 4 * clamp(0.5 - 0.5 * d) ** r_i
            U_f  = 2 - 4 * clamp(0.5 + 0.5 * d) ** r_i
            U_b  = 2 - 4 * clamp(0.5 - 0.5 * |d - d_mu|) ** r_i
            U_w  = 2 - 4 * clamp(0.5 + 0.5 * |d - d_mu|) ** r_i
            U_sq = 2 - 4 * (0.5 ** r_i)
            T    = 1 if |x_i - mu| <= |x_i - x_j| else 0

        BDM's utility for the target's uncoerced move measures the change
        in `i`'s distance to `j` that the move brings, so the no-challenge
        term ``T U_b + (1 - T) U_w`` is ``2 - 4 * (0.5 - 0.5 * (d - d_mu))
        ** r_i``: above U_sq when the move brings `j` closer, below it when
        the move takes `j` away. Scholz et al. quote BDM's equation with its
        bracket as their eq. (17), then replace it with a sum of the two
        distances, for a reason that holds only without the bracket; BDM's
        printed sign makes a move toward `i` a loss, which the engine reads
        the other way (methodology ledger, "Better and worse utilities").

        A tie, ``|x_i - mu| == |x_i - x_j|``, is no change, so U_b and U_w
        both equal U_sq there and the open question of how to score it
        (``T`` at the tie, methodology ledger "No-challenge T at ties") has
        no effect: ``_tie_rule_check()`` re-runs the strict reading anyway,
        as a guard. The two distances are compared as shares of the issue
        range with `_ties`, so a tie is a tie on every scale: with raw
        floats, rounding noise settled it on scales that can't store the
        positions exactly.

        U_s/U_f are `i`'s utilities for success/failure of a challenge
        against `j`. U_b/U_w are utilities for being on the better/worse
        side of a no-challenge median update. U_sq is the status-quo
        utility. T selects U_b vs U_w in the no-challenge branch based on
        whether the median move would benefit `i`.
        """
        i_pos = actors[perspective]["pos"]
        j_pos = actors[target]["pos"]
        distance = abs(i_pos - j_pos) / self.issue_range
        median_share = abs(i_pos - median) / self.issue_range
        tied = _ties(median_share, distance)
        if self._strict_no_challenge_tie:
            t_better = 1 if median_share < distance and not tied else 0
        else:
            t_better = 1 if median_share < distance or tied else 0
        # How far the move to the median brings j toward i (or takes it
        # away); a tie is no change, so U_b and U_w meet at U_sq exactly.
        change = 0.0 if tied else abs(distance - median_share)

        success = 2.0 - 4.0 * self._distance_base(0.5 - 0.5 * distance) ** risk
        failure = 2.0 - 4.0 * self._distance_base(0.5 + 0.5 * distance) ** risk
        better = 2.0 - 4.0 * self._distance_base(0.5 - 0.5 * change) ** risk
        worse = 2.0 - 4.0 * self._distance_base(0.5 + 0.5 * change) ** risk
        status_quo = 2.0 - 4.0 * (0.5**risk)
        return {
            "success": success,
            "failure": failure,
            "better": better,
            "worse": worse,
            "status_quo": status_quo,
            "t_better": t_better,
        }

    # =================================================================
    # Section 5 -- Alliance probability (Scholz appendix step 5)
    # =================================================================

    def alliance_probability(
        self, actors: dict[str, ActorData], challenger: str, target: str
    ) -> float:
        """Calculate ``P_i_i`` for challenger ``i`` against target ``j``.

        Scholz et al. (2011), appendix step 5 (modifies eq. (31)).
        Equation (global-triple-sum reading):

            numerator   = sum_k max(0, vote_k(challenger_pos, target_pos))
            denominator = sum over (k, a1, a2) of |vote_k(a1_pos, a2_pos)|
            P_i_i       = clamp(numerator / denominator, 0, 1)

        Notes: Adopts jmckib's normalization, which his comments describe
        as faithful to Scholz's code. The paper's literal eq. (31)
        denominator yields P > 1
        for the EEC-9 benchmark (uninterpretable), so it cannot be the
        formula Scholz actually ran. Same-position pairs and zero-
        denominator contests are recorded as the neutral 0.5. See ambiguity
        ledger row 'Alliance-probability denominator'.

        A round needs P for every ordered pair; ``_run_round`` gets them
        all from ``_alliance_matrix``, which computes the denominator once.
        """
        return self._alliance_probability(
            actors, challenger, target, self._alliance_denominator(actors)
        )

    def _alliance_denominator(self, actors: dict[str, ActorData]) -> float:
        """Return ``sum over (k, a1, a2) of |vote_k(a1_pos, a2_pos)|``.

        Scholz et al. (2011), appendix step 5 (denominator).

        It depends only on the round's positions and powers, not on the
        contest, so a round computes it once instead of once per pair
        (which made each round O(n^5)). Keep the loop order: it is the
        summation order, and changing it changes results in the last bits.
        """
        voters = [(self.effective_power(data), data["pos"]) for data in actors.values()]
        positions = [pos for _, pos in voters]
        issue_range = self.issue_range
        denominator = 0.0
        for power, pos in voters:
            for xi in positions:
                for xj in positions:
                    denominator += abs(
                        power * (abs(pos - xj) - abs(pos - xi)) / issue_range
                    )
        return denominator

    def _alliance_probability(
        self,
        actors: dict[str, ActorData],
        challenger: str,
        target: str,
        denominator: float,
    ) -> float:
        """Return ``P_i_i`` given the round's precomputed denominator."""
        challenger_pos = actors[challenger]["pos"]
        target_pos = actors[target]["pos"]
        if self._same_position(challenger_pos, target_pos):
            return 0.5
        if math.isclose(denominator, 0.0, abs_tol=1e-12):
            return 0.5
        numerator = sum(
            max(
                0.0,
                self.effective_power(data)
                * (abs(data["pos"] - target_pos) - abs(data["pos"] - challenger_pos))
                / self.issue_range,
            )
            for data in actors.values()
        )
        return max(0.0, min(1.0, numerator / denominator))

    def _alliance_matrix(
        self, actors: dict[str, ActorData]
    ) -> dict[tuple[str, str], float]:
        """Return ``P`` for every ordered (challenger, target) pair.

        Scholz et al. (2011), appendix step 5 (matrix form). Positions are
        fixed within a round, so the neutral EU pass, the final EU pass and
        the receiver-risk offer pass all read the same probabilities.
        """
        denominator = self._alliance_denominator(actors)
        return {
            (challenger, target): self._alliance_probability(
                actors, challenger, target, denominator
            )
            for challenger in actors
            for target in actors
            if challenger != target
        }

    # =================================================================
    # Section 6-7 -- Expected utility (Scholz appendix steps 6-7)
    # =================================================================

    def _expected_utility(
        self,
        actors: dict[str, ActorData],
        challenger: str,
        target: str,
        median: float,
        risk: float,
        probability: float | None = None,
    ) -> ExpectedUtilityEntry:
        """Calculate EU_ij for challenger ``i`` against target ``j``.

        Scholz et al. (2011), appendix steps 6-7.
        Equations (P = alliance_probability, s_j = target salience / 100,
        Q = status_quo_probability):

            EU_challenge    = s_j * (P * U_s + (1 - P) * U_f)
                            + (1 - s_j) * U_s
            EU_no_challenge = Q * U_sq
                            + (1 - Q) * (T * U_b + (1 - T) * U_w)
            EU_ij           = EU_challenge - EU_no_challenge

        `risk` is the actor whose risk-propensity exponent is used for the
        underlying base-utility calculation. The neutral pass uses 1.0 for
        every actor; the final pass uses the endogenous r_i derived by
        `_risk_propensities`. ``probability`` is the round's precomputed
        ``P`` for this pair (see `_alliance_matrix`); it is computed here
        when omitted.
        """
        if probability is None:
            probability = self.alliance_probability(actors, challenger, target)
        utilities = self._base_utilities(
            actors, perspective=challenger, target=target, median=median, risk=risk
        )
        target_salience = actors[target]["sal"] / 100.0
        challenge = (
            target_salience
            * (
                probability * utilities["success"]
                + (1.0 - probability) * utilities["failure"]
            )
            + (1.0 - target_salience) * utilities["success"]
        )
        no_challenge = self.status_quo_probability * utilities["status_quo"] + (
            1.0 - self.status_quo_probability
        ) * (
            utilities["t_better"] * utilities["better"]
            + (1 - utilities["t_better"]) * utilities["worse"]
        )
        return {
            "challenger": challenger,
            "target": target,
            "probability": probability,
            "expected_utility": challenge - no_challenge,
            "utilities": utilities,
        }

    def _expected_utility_matrix(
        self,
        actors: dict[str, ActorData],
        median: float,
        risks: dict[str, float],
        probabilities: dict[tuple[str, str], float],
    ) -> dict[str, dict[str, ExpectedUtilityEntry]]:
        """Build the EU matrix for every ordered (challenger, target) pair.

        Scholz et al. (2011), appendix steps 6-7 (matrix form).

        Iterates `_expected_utility` over all ordered pairs, omitting the
        diagonal. Used twice per round: once with neutral risks
        (`_risk_neutral_map`) to seed security scores, and once with the
        endogenous risks derived by `_risk_propensities`. Both passes read
        the round's alliance probabilities from `_alliance_matrix`.
        """
        matrix: dict[str, dict[str, ExpectedUtilityEntry]] = {}
        for challenger in actors:
            matrix[challenger] = {}
            for target in actors:
                if challenger == target:
                    continue
                matrix[challenger][target] = self._expected_utility(
                    actors,
                    challenger=challenger,
                    target=target,
                    median=median,
                    risk=risks[challenger],
                    probability=probabilities[(challenger, target)],
                )
        return matrix

    # =================================================================
    # Section 8-9 -- Endogenous risk propensities (Scholz appendix steps 8-9)
    # =================================================================

    def _risk_propensities(
        self, eu_matrix: dict[str, dict[str, ExpectedUtilityEntry]]
    ) -> tuple[dict[str, float], dict[str, float], bool]:
        """Derive endogenous risk propensities from neutral-pass security scores.

        Scholz et al. (2011), appendix steps 8-9.
        Equations (for each actor i, sec_i = sum_k EU_ki over the neutral
        pass):

            R_i = (2 * sec_i - max(sec) - min(sec)) / (max(sec) - min(sec))
            r_i = (1 - R_i / 3) / (1 + R_i / 3)

        Returns ``(risks, security_scores, risk_degenerate)``. When every
        actor's security score is within epsilon of every other actor's
        (the degenerate case), all risks fall back to 1.0 and
        ``risk_degenerate=True`` so round diagnostics record the condition.
        """
        security_scores: dict[str, float] = {}
        for target in eu_matrix:
            security_scores[target] = sum(
                eu_matrix[challenger][target]["expected_utility"]
                for challenger in eu_matrix
                if challenger != target
            )

        if not security_scores:
            return {}, {}, False
        max_score = max(security_scores.values())
        min_score = min(security_scores.values())
        if math.isclose(max_score, min_score, abs_tol=1e-12):
            return (
                dict.fromkeys(security_scores, 1.0),
                security_scores,
                True,
            )

        risks: dict[str, float] = {}
        for actor, score in security_scores.items():
            security = (2.0 * score - max_score - min_score) / (max_score - min_score)
            risks[actor] = (1.0 - security / 3.0) / (1.0 + security / 3.0)
        return risks, security_scores, False

    # =================================================================
    # Section 11 -- Offer classification and movement (Scholz appendix step 11)
    # =================================================================

    def _classify_offer(
        self,
        challenger_pos: float,
        target_pos: float,
        challenger: str,
        target: str,
        challenger_eu: float,
        target_eu: float,
    ) -> Offer:
        """Classify a challenger-target pair and compute the target move.

        Scholz et al. (2011), appendix step 11 (classifier core).

        Categorizes the pair as conflict, compromise, capitulation, or
        stalemate based on the signs and relative magnitudes of the two
        EUs, and returns the corresponding target position update. Pure
        function; splits the classification logic out of `_offer_for_pair`
        so unit tests can drive it with synthetic EU values without a full
        risk/median/EU-matrix context.

        Notes: CONFLICT movement is deterministic-full -- the target adopts
        the challenger's position. The paper's Section 6.1 lottery language
        collapses to its more-probable branch, as in jmckib's Table 2
        reproduction. COMPROMISE concession follows Scholz eq. (35): the
        target moves by |target_eu| / challenger_eu of the gap to the
        challenger. See ambiguity ledger row 'Conflict movement'.

        Co-located pairs (see `_same_position`) are always a stalemate.
        With equal positions the alliance probability is 0.5 and U_s equals
        U_f, so EU_ij and EU_ji are equal in exact arithmetic; comparing them
        in floating point would let summation-order noise of about one ulp
        manufacture a zero-shift "conflict" that outranks every real offer to
        the target. See ambiguity ledger row 'Co-located pairs'. For the same
        reason the EU comparisons below ignore differences within
        ``EU_TIE_TOLERANCE``: a pair whose EUs are equal in exact arithmetic
        is a stalemate (or, when the challenger's EU equals the target's
        loss, a capitulation) on every scale.
        """
        offer_type: OfferType = "stalemate"
        proposed_pos = target_pos

        co_located = self._same_position(challenger_pos, target_pos)
        if not co_located:
            if _eu_exceeds(challenger_eu, 0.0) and _eu_exceeds(target_eu, 0.0):
                if _eu_exceeds(challenger_eu, target_eu):
                    offer_type = "conflict"
                    # Deterministic full move: target adopts challenger's
                    # position. Scholz Section 6.1 describes the outcome as a
                    # lottery, but the deterministic-full reading is what
                    # every known reproduction of Scholz Table 2 uses.
                    proposed_pos = challenger_pos
            elif _eu_exceeds(challenger_eu, 0.0) and _eu_exceeds(0.0, target_eu):
                if _eu_exceeds(challenger_eu, abs(target_eu)):
                    offer_type = "compromise"
                    # Scholz et al. (2011) eq. (35): target concedes by
                    # |target_eu| / challenger_eu of the gap to the challenger.
                    concession = abs(target_eu) / challenger_eu
                    proposed_pos = (
                        target_pos + (challenger_pos - target_pos) * concession
                    )
                else:
                    offer_type = "capitulation"
                    proposed_pos = challenger_pos
        proposed_pos = max(self.issue_min, min(self.issue_max, proposed_pos))

        return {
            "challenger": challenger,
            "target": target,
            "offer_type": offer_type,
            "challenger_eu": challenger_eu,
            "target_eu": target_eu,
            "old_pos": target_pos,
            "proposed_pos": proposed_pos,
            "shift": proposed_pos - target_pos,
        }

    def _offer_for_pair(
        self,
        actors: dict[str, ActorData],
        eu_matrix: dict[str, dict[str, ExpectedUtilityEntry]],
        risks: dict[str, float],
        median: float,
        challenger: str,
        target: str,
        probability: float,
    ) -> Offer:
        """Build an Offer from challenger to target using receiver-risk EU.

        Scholz et al. (2011), appendix step 11 (per-pair wrapper).

        Recomputes the challenger's EU using the target's risk and reads
        the target's own EU from `eu_matrix` (which was built using each
        row's own-risk EU). Both EUs are then passed to `_classify_offer`.

        Notes: This receiver-risk classification follows jmckib, whose
        comments call it faithful to BDM's original formulation and to
        Scholz's replication. The paper's eq. (25a/25b)
        describe pairwise risk, but the published Table 2 trajectory can
        only be reproduced under this receiver-risk reading. The
        recomputed challenger EU includes the no-challenge branch, so both
        sides of the classification use the target's risk; the exported
        own-risk `eu_matrix` rows are not what drove it. See ambiguity
        ledger row 'EU classification risk'.
        """
        target_risk = risks[target]
        challenger_entry = self._expected_utility(
            actors,
            challenger=challenger,
            target=target,
            median=median,
            risk=target_risk,
            probability=probability,
        )
        return self._classify_offer(
            actors[challenger]["pos"],
            actors[target]["pos"],
            challenger,
            target,
            challenger_entry["expected_utility"],
            eu_matrix[target][challenger]["expected_utility"],
        )

    def _offers_for_round(
        self,
        actors: dict[str, ActorData],
        eu_matrix: dict[str, dict[str, ExpectedUtilityEntry]],
        risks: dict[str, float],
        median: float,
        probabilities: dict[tuple[str, str], float],
    ) -> list[Offer]:
        """Build the round's full Offer list, skipping stalemates.

        Scholz et al. (2011), appendix step 11 (per-round dispatcher).

        Iterates all ordered (challenger, target) pairs, calling
        `_offer_for_pair` for each. Drops the self-pair and any stalemate
        classifications, leaving only the conflict/compromise/capitulation
        offers that `_select_moves` arbitrates.
        """
        offers: list[Offer] = []
        for challenger in actors:
            for target in actors:
                if challenger == target:
                    continue
                offer = self._offer_for_pair(
                    actors,
                    eu_matrix,
                    risks,
                    median,
                    challenger,
                    target,
                    probabilities[(challenger, target)],
                )
                if offer["offer_type"] != "stalemate":
                    offers.append(offer)
        return offers

    def _closest_offer(self, offers: list[Offer], target_pos: float) -> Offer:
        """Pick the offer that moves the target least, then the strongest.

        Ties go to the higher challenger EU, then the challenger's name.
        Distances are compared as shares of the issue range with `_ties`, and
        EUs with `_eu_ties`, so moves that are equal in exact arithmetic tie
        on every scale instead of being decided by rounding noise.
        """

        def distance(offer: Offer) -> float:
            return abs(offer["proposed_pos"] - target_pos) / self.issue_range

        least = min(distance(offer) for offer in offers)
        nearest = [offer for offer in offers if _ties(distance(offer), least)]
        best_eu = max(offer["challenger_eu"] for offer in nearest)
        strongest = [o for o in nearest if _eu_ties(o["challenger_eu"], best_eu)]
        return min(strongest, key=lambda offer: offer["challenger"])

    def _select_moves(
        self, actors: dict[str, ActorData], offers: list[Offer]
    ) -> tuple[dict[str, ActorData], list[Offer], float]:
        """Apply category-first selection and simultaneous movement.

        Scholz et al. (2011), appendix step 11 (selection + movement).

        For each target, picks the single binding incoming offer using
        category priority (CONFLICT > COMPROMISE > CAPITULATION) and
        deterministic tie-breakers within category. All accepted moves are
        applied simultaneously by mutating a deepcopy of `actors`, so
        within-round move ordering cannot affect outcomes.

        Notes: CONFLICT and CAPITULATION use `_closest_offer`. COMPROMISE
        tie-break uses Scholz's weighted-center sort key (see the
        `compromise_key` inline comment), compared as a share of the issue
        range with `_ties`, then the challenger's name. jmckib calls the key
        "bizarre" but it is what reproduces Scholz Table 2's round-6
        collapse on the EEC-9 benchmark. See ambiguity ledger row 'Offer
        selection'.
        """
        new_actors = deepcopy(actors)
        accepted: list[Offer] = []

        for target in actors:
            target_pos = actors[target]["pos"]
            incoming = [offer for offer in offers if offer["target"] == target]
            if not incoming:
                continue

            by_type: dict[OfferType, list[Offer]] = {
                "conflict": [],
                "compromise": [],
                "capitulation": [],
            }
            for offer in incoming:
                offer_type = offer["offer_type"]
                if offer_type in by_type:
                    by_type[offer_type].append(offer)

            selected: Offer | None = None
            if by_type["conflict"]:
                selected = self._closest_offer(by_type["conflict"], target_pos)
            elif by_type["compromise"]:
                # Scholz's weighted-center sort key: select the compromise
                # whose blend of (target's current position, challenger's
                # position) -- weighted by their respective EU magnitudes --
                # is smallest. jmckib's comments call this faithful to Scholz's
                # original code but a mistake against the paper and BDM, under
                # which the target moves the least it can. They note it
                # produces a "bizarre" round-4
                # compromise for Belgium on the EEC-9 case (jmckib names the
                # Netherlands; this engine's challenger is Germany, also at
                # 4.0), but it is what reproduces the paper's Table 2.
                def compromise_key(offer: Offer, tp: float = target_pos) -> float:
                    chal_pos = actors[offer["challenger"]]["pos"]
                    eu_t = abs(offer["target_eu"])
                    eu_c = abs(offer["challenger_eu"])
                    denom = eu_t + eu_c
                    if denom < 1e-12:
                        return (tp - self.issue_min) / self.issue_range
                    center = (eu_t * tp + eu_c * chal_pos) / denom
                    return (center - self.issue_min) / self.issue_range

                lowest = min(compromise_key(o) for o in by_type["compromise"])
                selected = min(
                    (
                        o
                        for o in by_type["compromise"]
                        if _ties(compromise_key(o), lowest)
                    ),
                    key=lambda o: o["challenger"],
                )
            elif by_type["capitulation"]:
                selected = self._closest_offer(by_type["capitulation"], target_pos)

            if selected is not None:
                new_actors[target]["pos"] = selected["proposed_pos"]
                accepted.append(selected)

        max_shift = max((abs(offer["shift"]) for offer in accepted), default=0.0)
        return new_actors, accepted, max_shift

    # =================================================================
    # Section 12-13 -- Round advancement (Scholz appendix steps 12-13)
    # =================================================================

    def _run_round(
        self,
        actors: dict[str, ActorData],
        round_num: int,
    ) -> tuple[dict[str, ActorData], RoundDiagnostics]:
        """Compose one round of the BdM model.

        Pipeline: median (appendix step 3) -> neutral-risk EU matrix
        (appendix steps 6-7) -> derive endogenous risk (appendix steps 8-9)
        -> final-risk EU matrix (appendix step 10) -> classify offers and
        select moves (appendix step 11) -> compute round diagnostics.
        Returns the new actor positions and a `RoundDiagnostics` record.

        This method is the file's reading map: each step calls into one
        section of the engine in appendix order.
        """
        median = self.median_position(actors)
        probabilities = self._alliance_matrix(actors)
        neutral_eu = self._expected_utility_matrix(
            actors, median, self._risk_neutral_map(actors), probabilities
        )
        risks, security_scores, risk_degenerate = self._risk_propensities(neutral_eu)
        final_eu = self._expected_utility_matrix(actors, median, risks, probabilities)
        offers = self._offers_for_round(actors, final_eu, risks, median, probabilities)
        new_actors, accepted, max_shift = self._select_moves(actors, offers)
        events = [
            {
                "round": round_num,
                "challenger": offer["challenger"],
                "target": offer["target"],
                "action": offer["offer_type"],
                "old_pos": round(offer["old_pos"], 3),
                "new_pos": round(offer["proposed_pos"], 3),
                "shift": round(offer["shift"], 3),
                "challenger_eu": round(offer["challenger_eu"], 6),
                "target_eu": round(offer["target_eu"], 6),
            }
            for offer in accepted
        ]
        diagnostics: RoundDiagnostics = {
            "round": round_num,
            "median_position": round(median, 3),
            "weighted_mean": round(self.weighted_mean(new_actors), 3),
            "risk_propensities": {
                name: round(value, 6) for name, value in risks.items()
            },
            "security_scores": {
                name: round(value, 6) for name, value in security_scores.items()
            },
            "risk_degenerate": risk_degenerate,
            "expected_utilities": final_eu,
            "offers": offers,
            "accepted_offers": accepted,
            "max_shift": round(max_shift, 6),
            "converged": max_shift <= self.convergence_epsilon,
            "events": events,
        }
        return new_actors, diagnostics

    # =================================================================
    # Top-level API
    # =================================================================

    def run(
        self,
        num_rounds: int = 8,
        actors_override: dict[str, ActorData] | None = None,
    ) -> RunResults:
        """Run the full BdM model and return per-round results."""
        if num_rounds < 0:
            raise ValueError("num_rounds must be non-negative.")
        actors = deepcopy(actors_override or self.actors)
        self._validate_actor_map(actors)
        initial_actors = deepcopy(actors)
        actors, position_history, weighted_means, median_positions, rounds = (
            self._simulate(actors, num_rounds)
        )

        # A round moved exactly when it did not converge. Comparing the
        # recorded max_shift instead would disagree with `converged` for a
        # shift below its six-decimal rounding.
        ever_moved = any(not round_result["converged"] for round_result in rounds)
        # convergence_round is the first round after which every subsequent
        # round also stayed converged. The earlier "first round whose
        # max_shift fell below epsilon" reading misreports transient dips
        # as stable convergence -- see POST_CONVERGENCE_OSCILLATION below.
        convergence_round = next(
            (
                round_result["round"]
                for i, round_result in enumerate(rounds)
                if all(r["converged"] for r in rounds[i:])
            ),
            None,
        )
        degeneracy_warnings = self._detect_degeneracy(actors, rounds, initial_actors)
        median_stability = self._median_stability(
            actors, num_rounds, median_positions[-1]
        )
        median_pivot = self._median_pivot(initial_actors, actors)
        tie_rule_check = self._tie_rule_check(
            initial_actors, num_rounds, median_positions, median_stability
        )
        cautions = [
            *self._convergence_cautions(actors, initial_actors),
            *self._cautions(
                median_positions[0],
                median_positions[-1],
                median_stability,
                median_pivot,
                tie_rule_check,
            ),
        ]
        for warning_text in [*degeneracy_warnings, *cautions]:
            warnings.warn(warning_text, UserWarning, stacklevel=2)
        return {
            "initial_weighted_mean": weighted_means[0],
            "final_weighted_mean": weighted_means[-1],
            "initial_median_position": median_positions[0],
            "final_median_position": median_positions[-1],
            "weighted_means": weighted_means,
            "median_positions": median_positions,
            "position_history": position_history,
            "rounds": rounds,
            "final_actors": actors,
            "influence_shares": self.influence_shares(actors),
            "run_config": self.run_config(),
            "methodology": self.methodology,
            "converged": rounds[-1]["converged"] if rounds else True,
            "ever_moved": ever_moved,
            "convergence_round": convergence_round,
            "polarization_index": self.polarization_index(actors),
            "degeneracy_warnings": degeneracy_warnings,
            "median_stability": median_stability,
            "median_pivot": median_pivot,
            "tie_rule_check": tie_rule_check,
            "cautions": cautions,
        }

    def _simulate(
        self, actors: dict[str, ActorData], num_rounds: int
    ) -> tuple[
        dict[str, ActorData],
        dict[str, list[float]],
        list[float],
        list[float],
        list[RoundDiagnostics],
    ]:
        """Play ``num_rounds`` rounds from ``actors`` and record the path.

        Returns the final actors, each actor's position history, the
        weighted mean and median by round (round 0 first), and the rounds'
        diagnostics. ``run()`` adds the run-level diagnostics on top.
        """
        names = list(actors)
        position_history = {name: [round(actors[name]["pos"], 3)] for name in names}
        weighted_means = [round(self.weighted_mean(actors), 3)]
        median_positions = [round(self.median_position(actors), 3)]
        rounds: list[RoundDiagnostics] = []
        for round_num in range(1, num_rounds + 1):
            actors, diagnostics = self._run_round(actors, round_num)
            for name in names:
                position_history[name].append(round(actors[name]["pos"], 3))
            weighted_means.append(round(self.weighted_mean(actors), 3))
            median_positions.append(round(self.median_position(actors), 3))
            rounds.append(diagnostics)
        return actors, position_history, weighted_means, median_positions, rounds

    def _tie_rule_check(
        self,
        initial_actors: dict[str, ActorData],
        num_rounds: int,
        median_positions: list[float],
        stability: MedianStability,
    ) -> TieRuleCheck:
        """Re-run the same start with the no-challenge tie read strictly.

        ``stability`` is the run's own ``median_stability``: at ``Q = 1``,
        where the two readings are one, the strict span is the run's span.

        Scholz's cases leave open whether a challenger scores an uncoerced
        move by a target at the median as a better (``T = 1``, the engine's
        reading) or a worse outcome (``T = 0``). Under Scholz's eqs.
        (18)-(23), which engines before 0.10.0 used, the reading moved the
        final median by more than 5 points on about two thirds of random
        casts at ``Q = 0.5``. Under BDM's utilities a tie is no change and
        scores ``U_sq`` either way, so the two runs are the same; the check
        stays as a guard on that.

        ``max_difference`` is how far the strict run's span reaches beyond
        this run's own span, the larger of the gaps between their lows and
        between their highs. Measured from the final median instead, a run
        whose median keeps moving would differ from itself.
        """
        forecast = median_positions[-1]
        if self.status_quo_probability >= 1.0:
            return {
                "applies": False,
                "strict_final_median": forecast,
                "strict_median_positions": list(median_positions),
                "strict_min": stability["min"],
                "strict_max": stability["max"],
                "strict_stable": stability["stable"],
                "max_difference": 0.0,
                "sensitive": False,
            }
        self._strict_no_challenge_tie = True
        try:
            strict_actors, _, _, strict_medians, _ = self._simulate(
                deepcopy(initial_actors), num_rounds
            )
            # A strict run that keeps moving would otherwise be judged by
            # wherever its last exported median happened to stop.
            span = self._median_stability(strict_actors, num_rounds, strict_medians[-1])
        finally:
            self._strict_no_challenge_tie = False
        max_difference = round(
            max(
                abs(span["min"] - stability["min"]), abs(span["max"] - stability["max"])
            ),
            3,
        )
        return {
            "applies": True,
            "strict_final_median": strict_medians[-1],
            "strict_median_positions": strict_medians,
            "strict_min": span["min"],
            "strict_max": span["max"],
            "strict_stable": span["stable"],
            "max_difference": max_difference,
            "sensitive": max_difference > TIE_RULE_TOLERANCE * self.issue_range,
        }

    def _median_stability(
        self, actors: dict[str, ActorData], num_rounds: int, forecast: float
    ) -> MedianStability:
        """Run ``num_rounds`` extra rounds on a copy and measure the median.

        Scholz et al. (2011) note that the algorithm's results "do not
        stabilise", so the round-``num_rounds`` median can be an arbitrary
        snapshot. Doubling the run shows whether stopping later would give
        a different answer. The extra rounds are not exported: content
        files need one narrative per exported round. The median, not the
        full position vector, is tested because off-median actors often
        keep swapping while the median holds.
        """
        medians = [forecast]
        shadow = deepcopy(actors)
        for round_num in range(num_rounds + 1, 2 * num_rounds + 1):
            shadow, _ = self._run_round(shadow, round_num)
            medians.append(round(self.median_position(shadow), 3))
        low = min(medians)
        high = max(medians)
        spread = round(high - low, 3)
        return {
            "extra_rounds": num_rounds,
            "min": low,
            "max": high,
            "range": spread,
            "stable": spread <= UNSTABLE_MEDIAN_TOLERANCE * self.issue_range,
        }

    def _median_pivot(
        self,
        initial_actors: dict[str, ActorData],
        actors: dict[str, ActorData],
    ) -> MedianPivot:
        """Measure how close the median is to moving.

        Votes are linear in distance, so the Condorcet winner is the
        effective-power weighted median: the median holds while neither
        side of it carries half the total power. ``slack_share`` is the
        smaller distance from half, as a share of the total, at the final
        positions. ``flips`` tries every one-actor capability or salience
        change of ``KNIFE_EDGE_PARAMETER_STEP`` points against
        ``median_position()`` itself, so it follows the engine's tie rules
        exactly. Capability and salience do not change during a run, so
        the same change applies to the starting and the final positions.
        The starting check matters because the median often holds from
        round 0: a change that moves it there moves the input the dynamics
        start from.
        """
        median = self.median_position(actors)
        start = self.median_position(initial_actors)
        power = {name: self.effective_power(data) for name, data in actors.items()}
        total = sum(power.values())
        at_median = [name for name, data in actors.items() if data["pos"] == median]
        if total <= 0:
            return {
                "position": median,
                "actors": at_median,
                "slack_share": 0.0,
                "step": KNIFE_EDGE_PARAMETER_STEP,
                "flips": [],
            }
        below = sum(
            power[name] for name, data in actors.items() if data["pos"] < median
        )
        above = sum(
            power[name] for name, data in actors.items() if data["pos"] > median
        )
        slack = max(0.0, min(0.5 - below / total, 0.5 - above / total))

        flips: list[MedianFlip] = []
        parameters: tuple[
            tuple[Literal["capability", "salience"], Literal["cap", "sal"]], ...
        ] = (
            ("capability", "cap"),
            ("salience", "sal"),
        )
        for name, data in initial_actors.items():
            for parameter, key in parameters:
                for step in (-KNIFE_EDGE_PARAMETER_STEP, KNIFE_EDGE_PARAMETER_STEP):
                    value = min(100.0, max(0.0, data[key] + step))
                    if value == data[key]:
                        continue
                    start_median = self.median_position(
                        {**initial_actors, name: _with_parameter(data, key, value)}
                    )
                    end_median = self.median_position(
                        {**actors, name: _with_parameter(actors[name], key, value)}
                    )
                    if not math.isclose(
                        start_median, start, abs_tol=1e-9
                    ) or not math.isclose(end_median, median, abs_tol=1e-9):
                        flips.append(
                            {
                                "actor": name,
                                "parameter": parameter,
                                "value": value,
                                "start_median": round(start_median, 3),
                                "end_median": round(end_median, 3),
                            }
                        )
        return {
            "position": median,
            "actors": at_median,
            "slack_share": round(slack, 6),
            "step": KNIFE_EDGE_PARAMETER_STEP,
            "flips": flips,
        }

    def _cautions(
        self,
        start: float,
        forecast: float,
        stability: MedianStability,
        pivot: MedianPivot,
        tie_check: TieRuleCheck,
    ) -> list[str]:
        """Return non-blocking warnings about how much to trust the median."""
        cautions: list[str] = []
        if not stability["stable"]:
            cautions.append(
                f"UNSTABLE_MEDIAN: the round-{stability['extra_rounds']} median "
                f"is {forecast:g}, but {stability['extra_rounds']} more rounds "
                f"move it between {stability['min']:g} and {stability['max']:g}. "
                "The forecast depends on when the run stops; report that range, "
                "not the single value."
            )
        if pivot["flips"]:
            # Say which median a change moves: one that moves only the
            # starting median leaves the final positions' median alone, and
            # a caution that blurred the two would overstate the knife edge.
            # end_median is rounded to 3 places, hence the tolerance.
            final_flips = [
                flip
                for flip in pivot["flips"]
                if not math.isclose(flip["end_median"], forecast, abs_tol=1e-3)
            ]
            shown = final_flips or pivot["flips"]
            examples = [
                f"{flip['actor']} {flip['parameter']} to {flip['value']:g}"
                + ("" if final_flips else f" (to {flip['start_median']:g})")
                for flip in shown[:3]
            ]
            more = len(shown) - len(examples)
            listed = "; ".join(examples) + (f"; and {more} more" if more else "")
            then = (
                "Run a scenario at that value to see where the outcome settles, "
                "and report the threshold, not a single value."
            )
            if final_flips:
                start_only = len(pivot["flips"]) - len(final_flips)
                also = (
                    f" ({start_only} more move only the starting median)"
                    if start_only
                    else ""
                )
                cautions.append(
                    f"KNIFE_EDGE_MEDIAN: the final median {forecast:g} rests on "
                    f"{pivot['slack_share']:.2%} of total effective power, and a "
                    f"{pivot['step']:g}-point change to one actor moves it at "
                    f"the final positions ({listed}){also}. {then}"
                )
            else:
                cautions.append(
                    f"KNIFE_EDGE_MEDIAN: no {pivot['step']:g}-point change to one "
                    f"actor moves the final median {forecast:g} at the final "
                    f"positions, but some move the starting median {start:g} "
                    f"({listed}), so the bargaining would start from a "
                    f"different place. {then}"
                )
        if tie_check["sensitive"]:
            medians = tie_check["strict_median_positions"]
            path = ", ".join(f"{m:g}" for m in medians)
            if tie_check["strict_stable"]:
                settles = ""
            else:
                extra = len(medians) - 1
                settles = (
                    f", and it doesn't settle: {extra} more round"
                    f"{'' if extra == 1 else 's'} move it between "
                    f"{tie_check['strict_min']:g} and {tie_check['strict_max']:g}"
                )
            cautions.append(
                f"TIE_RULE_SENSITIVE: the final median is {forecast:g}, but "
                "under the other reading of the no-challenge tie, which "
                "Scholz et al. leave open (whether a challenger scores an "
                "uncoerced move by a target at the median as better or "
                f"worse for it), it is {tie_check['strict_final_median']:g} "
                f"(medians by round: {path}){settles}. The engine's "
                "utilities score that tie the same either way, so the two "
                "readings should agree and this difference is unexpected: "
                "report both readings and treat the outcome as depending on "
                "this modeling choice."
            )
        return cautions

    def run_q_sensitivity(
        self,
        num_rounds: int = 8,
        deltas: tuple[float, ...] = (-0.2, 0.2),
    ) -> list[QSensitivityResult]:
        """Re-run the baseline actors at neighboring Q values.

        Each delta is added to the model's Q and clamped to [0, 1]; values
        equal to the baseline Q are skipped. Scenarios are not swept.

        The rows are kept for ``export_model()`` along with a fingerprint
        of the actors, Q, issue bounds, epsilon and ``num_rounds``. Export
        refuses rows whose fingerprint no longer matches, so changing the
        model after the sweep means running the sweep again. Creating
        scenarios afterwards is fine, because the sweep ignores them.
        """
        baseline_q = self.status_quo_probability
        candidates = sorted(
            {
                round(max(0.0, min(1.0, baseline_q + delta)), 10)
                for delta in deltas
                if not math.isclose(
                    max(0.0, min(1.0, baseline_q + delta)),
                    baseline_q,
                    abs_tol=1e-12,
                )
            }
        )
        sensitivity: list[QSensitivityResult] = []
        try:
            for q_value in candidates:
                self.status_quo_probability = q_value
                result = self.run(num_rounds=num_rounds)
                sensitivity.append(
                    {
                        "q": q_value,
                        "final_median_position": result["final_median_position"],
                        "final_weighted_mean": result["final_weighted_mean"],
                        "median_positions": result["median_positions"],
                        "ever_moved": result["ever_moved"],
                        "converged": result["converged"],
                        "convergence_round": result["convergence_round"],
                        "polarization_index": result["polarization_index"],
                        "degeneracy_warnings": result["degeneracy_warnings"],
                        "cautions": result["cautions"],
                        "median_stability": result["median_stability"],
                    }
                )
        finally:
            self.status_quo_probability = baseline_q
        self._q_sensitivity_results = sensitivity
        self._q_sensitivity_fingerprint = self._state_fingerprint(num_rounds)
        return sensitivity

    def _state_fingerprint(self, num_rounds: int) -> tuple[Any, ...]:
        """Return the inputs that determine a baseline run's output."""
        return (
            tuple(
                sorted(
                    (name, data["pos"], data["cap"], data["sal"])
                    for name, data in self.actors.items()
                )
            ),
            self.status_quo_probability,
            self.issue_min,
            self.issue_max,
            self.convergence_epsilon,
            num_rounds,
        )

    # =================================================================
    # Forecast definition and ensembles
    # =================================================================

    def define_forecast(
        self, resolution_date: str, bands: list[dict[str, Any]] | list[Band]
    ) -> ForecastDefinition:
        """Record when the forecast resolves and the bands it is scored on.

        ``resolution_date`` is a calendar date, ``YYYY-MM-DD``. ``bands`` is
        a list of ``MIN_BANDS``-``MAX_BANDS`` mappings with ``low``,
        ``high``, ``label`` and ``description``, in order, that tile the
        issue scale: the first starts at ``issue_min``, each starts where
        the one before ends, and the last ends at ``issue_max``. Raises
        ``ValueError`` listing every problem (``forecast_problems()``).
        """
        problems = self.forecast_problems(resolution_date, bands)
        if problems:
            raise ValueError("Forecast definition: " + " ".join(problems))
        forecast: ForecastDefinition = {
            "resolution_date": resolution_date,
            "bands": [
                {
                    "low": float(band["low"]),
                    "high": float(band["high"]),
                    "label": band["label"].strip(),
                    "description": band["description"].strip(),
                }
                for band in bands
            ],
        }
        self.forecast = forecast
        return deepcopy(forecast)

    def forecast_problems(self, resolution_date: object, bands: object) -> list[str]:
        """Every problem with a forecast definition; empty means usable."""
        problems: list[str] = []
        if not isinstance(resolution_date, str) or not (
            RESOLUTION_DATE_PATTERN.fullmatch(resolution_date)
        ):
            problems.append(
                f"resolution_date must be a date written YYYY-MM-DD, got "
                f"{resolution_date!r}."
            )
        else:
            try:
                date.fromisoformat(resolution_date)
            except ValueError:
                problems.append(f"resolution_date {resolution_date!r} is not a date.")
        checked: list[Band] = []
        if not isinstance(bands, list) or not MIN_BANDS <= len(bands) <= MAX_BANDS:
            problems.append(
                f"bands must be a list of {MIN_BANDS} to {MAX_BANDS} bands that "
                f"cover {self.issue_min:g}-{self.issue_max:g}."
            )
        else:
            for index, band in enumerate(cast("list[Any]", bands)):
                band_problems = _band_problems(band, f"bands[{index}]")
                problems.extend(band_problems)
                if not band_problems:
                    checked.append(
                        {
                            "low": float(band["low"]),
                            "high": float(band["high"]),
                            "label": band["label"].strip(),
                            "description": band["description"].strip(),
                        }
                    )
            if len(checked) == len(bands):
                problems.extend(self._tiling_problems(checked))
        return problems

    def _tiling_problems(self, bands: list[Band]) -> list[str]:
        """Gaps, overlaps and repeated labels in an otherwise valid band list."""
        problems: list[str] = []
        if bands[0]["low"] != self.issue_min:
            problems.append(
                f"The first band must start at {self.issue_min:g}, not "
                f"{bands[0]['low']:g}."
            )
        if bands[-1]["high"] != self.issue_max:
            problems.append(
                f"The last band must end at {self.issue_max:g}, not "
                f"{bands[-1]['high']:g}."
            )
        for before, after in itertools.pairwise(bands):
            if after["low"] != before["high"]:
                problems.append(
                    f"Band {after['label']!r} must start where {before['label']!r} "
                    f"ends, at {before['high']:g}, not {after['low']:g}."
                )
        labels = [band["label"] for band in bands]
        repeated = sorted({label for label in labels if labels.count(label) > 1})
        if repeated:
            problems.append(f"Band labels must be unique; repeated: {repeated}.")
        return problems

    def run_ensemble(
        self,
        num_rounds: int = 8,
        *,
        ranges: dict[str, dict[str, Any]] | dict[str, InputRanges],
        q_range: list[float] | tuple[float, float],
        draws: int = DEFAULT_ENSEMBLE_DRAWS,
        seed: int = DEFAULT_ENSEMBLE_SEED,
    ) -> EnsembleResult:
        """Run the model on inputs drawn from their ranges; count the bands.

        ``ranges`` maps every actor to its ``position``, ``capability`` and
        ``salience`` ranges, each ``[low, high]`` around the point estimate;
        ``q_range`` is ``[low, high]`` around Q. Each of ``draws`` draws
        takes every value from a triangular distribution over its range,
        peaked at the point estimate, and runs the rounds under both
        readings of the no-challenge tie, with the extra rounds that test
        whether the median settles. ``define_forecast()`` must come first:
        the result counts the draws in each band.

        Draws come from ``seed``, one stream per actor and per draw, so the
        same inputs and seed give the same result. The result is kept for
        ``export_model()`` with a fingerprint of the state, the ranges and
        the band edges; export refuses it once any of those changes.
        """
        if self.forecast is None:
            raise ValueError(
                "Call define_forecast() before run_ensemble(): the ensemble "
                "counts how many draws land in each band."
            )
        if num_rounds < 0:
            raise ValueError("num_rounds must be non-negative.")
        if isinstance(draws, bool) or not isinstance(draws, int) or draws < 1:
            raise ValueError("draws must be a whole number of at least 1.")
        if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
            raise ValueError("seed must be a whole number of at least 0.")
        problems = self.input_range_problems(ranges, q_range)
        if problems:
            raise ValueError("Input ranges: " + " ".join(problems))
        checked_ranges: dict[str, InputRanges] = {
            name: {
                "position": [float(value) for value in actor_ranges["position"]],
                "capability": [float(value) for value in actor_ranges["capability"]],
                "salience": [float(value) for value in actor_ranges["salience"]],
            }
            for name, actor_ranges in (
                (name, cast("dict[str, Any]", ranges)[name]) for name in self.actors
            )
        }
        q_low, q_high = float(q_range[0]), float(q_range[1])
        bands = self.forecast["bands"]

        baseline_q = self.status_quo_probability
        outcomes: EnsembleOutcomes = {
            "q": [],
            "median": [],
            "settled": [],
            "median_min": [],
            "median_max": [],
            "strict_median": [],
            "strict_settled": [],
            "strict_min": [],
            "strict_max": [],
            "start_median": [],
            "weighted_mean": [],
        }
        warning_counts: dict[str, int] = {}
        try:
            for draw in range(draws):
                q_value = _triangular(
                    _draw_stream(seed, draw, "Q").random(), q_low, baseline_q, q_high
                )
                actors = deepcopy(self.actors)
                for name, data in actors.items():
                    stream = _draw_stream(seed, draw, f"actor:{name}")
                    actor_ranges = checked_ranges[name]
                    for key, field in (
                        ("pos", "position"),
                        ("cap", "capability"),
                        ("sal", "salience"),
                    ):
                        low, high = actor_ranges[field]
                        data[key] = _triangular(stream.random(), low, data[key], high)
                self.status_quo_probability = q_value
                engine_run, strict_run, benchmarks, codes = self._ensemble_draw(
                    actors, num_rounds
                )
                outcomes["q"].append(round(q_value, 4))
                outcomes["median"].append(engine_run[0])
                outcomes["settled"].append(engine_run[1])
                outcomes["median_min"].append(engine_run[2])
                outcomes["median_max"].append(engine_run[3])
                outcomes["strict_median"].append(strict_run[0])
                outcomes["strict_settled"].append(strict_run[1])
                outcomes["strict_min"].append(strict_run[2])
                outcomes["strict_max"].append(strict_run[3])
                outcomes["start_median"].append(benchmarks[0])
                outcomes["weighted_mean"].append(benchmarks[1])
                for code in codes:
                    warning_counts[code] = warning_counts.get(code, 0) + 1
        finally:
            self.status_quo_probability = baseline_q

        engine_bands = _reading_bands(
            outcomes["median"],
            outcomes["settled"],
            outcomes["median_min"],
            outcomes["median_max"],
            bands,
        )
        strict_bands = _reading_bands(
            outcomes["strict_median"],
            outcomes["strict_settled"],
            outcomes["strict_min"],
            outcomes["strict_max"],
            bands,
        )
        engine_shares, engine_unsettled = _reading_shares(engine_bands, bands)
        strict_shares, strict_unsettled = _reading_shares(strict_bands, bands)
        readings_agree = engine_bands == strict_bands
        # A benchmark is one value per draw, so every draw lands in a band.
        start_bands: list[int | None] = [
            band_index(value, bands) for value in outcomes["start_median"]
        ]
        mean_bands: list[int | None] = [
            band_index(value, bands) for value in outcomes["weighted_mean"]
        ]
        start_shares, _ = _reading_shares(start_bands, bands)
        mean_shares, _ = _reading_shares(mean_bands, bands)
        result: EnsembleResult = {
            "draws": draws,
            "seed": seed,
            "distribution": "triangular",
            "q_range": [q_low, q_high],
            "ranges": checked_ranges,
            "outcomes": outcomes,
            "band_shares": {"engine": engine_shares, "strict": strict_shares},
            "between_bands": {"engine": engine_unsettled, "strict": strict_unsettled},
            "readings_agree": readings_agree,
            "benchmark_shares": {
                "starting_median": start_shares,
                "weighted_mean": mean_shares,
            },
            "warning_counts": dict(sorted(warning_counts.items())),
        }
        self._ensemble_result = result
        self._ensemble_fingerprint = self._ensemble_key(num_rounds, result)
        return deepcopy(result)

    def _ensemble_draw(
        self, actors: dict[str, ActorData], num_rounds: int
    ) -> tuple[DrawRun, DrawRun, tuple[float, float], list[str]]:
        """One draw: for each reading, the final median, whether it settles
        and the span it covers through the extra rounds; the two benchmarks
        (the round-0 median and weighted mean); then the degeneracy warning
        codes. The knife-edge checks and the UserWarnings that ``run()``
        adds are skipped."""
        initial = deepcopy(actors)
        final, _, means, medians, rounds = self._simulate(deepcopy(actors), num_rounds)
        stability = self._median_stability(final, num_rounds, medians[-1])
        tie = self._tie_rule_check(initial, num_rounds, medians, stability)
        codes = [
            warning.split(":", 1)[0]
            for warning in self._detect_degeneracy(final, rounds, initial)
        ]
        engine_run: DrawRun = (
            medians[-1],
            stability["stable"],
            stability["min"],
            stability["max"],
        )
        strict_run: DrawRun = engine_run  # at Q = 1 the readings are one
        if tie["applies"]:
            strict_run = (
                tie["strict_final_median"],
                tie["strict_stable"],
                tie["strict_min"],
                tie["strict_max"],
            )
        return engine_run, strict_run, (medians[0], means[0]), codes

    def input_range_problems(self, ranges: object, q_range: object) -> list[str]:
        """Every problem with ensemble ranges for these actors and Q.

        Empty means ``run_ensemble()`` accepts them. Each problem names the
        actor (or ``q_range``) it is about.
        """
        problems: list[str] = []
        q_problem = _range_problem(q_range, self.status_quo_probability, 0.0, 1.0)
        if q_problem:
            problems.append(f"q_range {q_problem}")
        if not isinstance(ranges, dict):
            problems.append("ranges must map every actor to its input ranges.")
            return problems
        given = cast("dict[str, Any]", ranges)
        missing = [name for name in self.actors if name not in given]
        if missing:
            problems.append(f"No input ranges for {', '.join(missing)}.")
        unknown = sorted(set(given) - set(self.actors))
        if unknown:
            problems.append(f"Input ranges for unknown actors: {', '.join(unknown)}.")
        for name, data in self.actors.items():
            actor_ranges = given.get(name)
            if actor_ranges is None:
                continue
            if not isinstance(actor_ranges, dict):
                problems.append(f"{name}: input ranges must be a mapping.")
                continue
            values = {
                "position": (data["pos"], self.issue_min, self.issue_max),
                "capability": (data["cap"], 0.0, 100.0),
                "salience": (data["sal"], 0.0, 100.0),
            }
            actor_map = cast("dict[str, Any]", actor_ranges)
            for field, (value, floor, ceiling) in values.items():
                problem = _range_problem(actor_map.get(field), value, floor, ceiling)
                if problem:
                    problems.append(f"{name}: {field} range {problem}")
            extra = sorted(set(actor_map) - set(values))
            if extra:
                problems.append(f"{name}: unknown input range keys {extra}.")
        return problems

    def _ensemble_key(self, num_rounds: int, result: EnsembleResult) -> tuple[Any, ...]:
        """What an ensemble depends on: export compares it to the current state."""
        bands = self.forecast["bands"] if self.forecast is not None else []
        return (
            self._state_fingerprint(num_rounds),
            json.dumps(result["ranges"], sort_keys=True),
            tuple(result["q_range"]),
            result["draws"],
            result["seed"],
            tuple((band["low"], band["high"]) for band in bands),
        )

    def input_fingerprint(self, num_rounds: int) -> str:
        """A SHA-256 of the inputs that decide the exported numbers.

        It covers each actor's name, position, capability and salience, Q,
        the issue bounds, the convergence epsilon, ``num_rounds``, the
        scenarios' changes, the Q values of a kept Q sweep, a kept
        ensemble's draws, seed and ranges, and the forecast's resolution
        date and band edges. Prose (rationales, labels, descriptions) and
        colors are left out, so editing them keeps the fingerprint.
        """
        ensemble = self._ensemble_result
        payload = {
            "actors": sorted(
                [name, float(data["pos"]), float(data["cap"]), float(data["sal"])]
                for name, data in self.actors.items()
            ),
            "status_quo_probability": self.status_quo_probability,
            "issue": [self.issue_min, self.issue_max],
            "convergence_epsilon": self.convergence_epsilon,
            "num_rounds": num_rounds,
            "scenarios": {
                name: {
                    actor: {param: float(value) for param, value in params.items()}
                    for actor, params in scenario["changes"].items()
                }
                for name, scenario in self.scenarios.items()
            },
            "q_sensitivity": (
                None
                if self._q_sensitivity_results is None
                else [row["q"] for row in self._q_sensitivity_results]
            ),
            "ensemble": (
                None
                if ensemble is None
                else {
                    "draws": ensemble["draws"],
                    "seed": ensemble["seed"],
                    "q_range": ensemble["q_range"],
                    "ranges": ensemble["ranges"],
                }
            ),
            "forecast": (
                None
                if self.forecast is None
                else {
                    "resolution_date": self.forecast["resolution_date"],
                    "edges": [
                        [band["low"], band["high"]] for band in self.forecast["bands"]
                    ],
                }
            ),
        }
        text = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def _validate_scenario_changes(self, changes: dict[str, dict[str, Any]]) -> None:
        """Reject unknown actors, unknown params, non-finite or out-of-range values.

        Called from both ``create_scenario`` (fail-fast at spec time) and
        ``run_scenario`` (defense-in-depth for callers who construct a
        ``ScenarioDict`` literal). The allowed parameter set mirrors the
        if/elif chain in ``run_scenario``: ``position``, ``capability``,
        ``salience``. Ranges mirror ``add_actor``.
        """
        allowed_params = ("position", "capability", "salience")
        for actor_name, params in changes.items():
            if actor_name not in self.actors:
                raise ValueError(
                    f"Scenario change references unknown actor "
                    f"{actor_name!r}. Known actors: {sorted(self.actors)}."
                )
            if not isinstance(params, dict):
                raise ValueError(
                    f"Scenario changes for {actor_name!r} must be a dict, "
                    f"got {type(params).__name__}."
                )
            for param, value in params.items():
                if param not in allowed_params:
                    raise ValueError(
                        f"Unknown scenario parameter {param!r} for "
                        f"{actor_name!r}. Allowed: 'position', 'capability', "
                        f"'salience'."
                    )
                try:
                    numeric = float(value)
                except (TypeError, ValueError) as exc:
                    raise ValueError(
                        f"Scenario value for {actor_name!r}.{param} must be "
                        f"numeric, got {value!r}."
                    ) from exc
                if not math.isfinite(numeric):
                    raise ValueError(
                        f"Scenario value for {actor_name!r}.{param} must be finite."
                    )
                if param == "position":
                    if not self.issue_min <= numeric <= self.issue_max:
                        raise ValueError(
                            f"Scenario position for {actor_name!r} must be "
                            f"between {self.issue_min:g} and "
                            f"{self.issue_max:g}."
                        )
                elif not 0.0 <= numeric <= 100.0:
                    raise ValueError(
                        f"Scenario {param} for {actor_name!r} must be "
                        f"between 0 and 100."
                    )

    def create_scenario(
        self,
        name: str,
        changes: dict[str, dict[str, Any]],
        description: str = "",
    ) -> ScenarioDict:
        """Create a sensitivity scenario.

        Names must be unique, have no leading or trailing whitespace, and
        must not be ``"baseline"`` in any letter case: that key holds the
        baseline run in ``run_all_scenarios()`` and in the export.
        """
        _check_name(name, "Scenario")
        _check_not_baseline_key(name)
        if name in self.scenarios:
            raise ValueError(
                f"A scenario named {name!r} already exists. Scenario names "
                "must be unique."
            )
        self._validate_scenario_changes(changes)
        scenario: ScenarioDict = {
            "name": name,
            "description": description,
            "changes": changes,
        }
        self.scenarios[name] = scenario
        return scenario

    def run_scenario(
        self, scenario: ScenarioDict, num_rounds: int = 8
    ) -> ScenarioRunResults:
        """Run a sensitivity scenario against a deepcopy of baseline actors."""
        self._validate_scenario_changes(scenario["changes"])
        actors = deepcopy(self.actors)
        for actor_name, changes in scenario["changes"].items():
            for param, value in changes.items():
                if param == "position":
                    actors[actor_name]["pos"] = float(value)
                elif param == "capability":
                    actors[actor_name]["cap"] = float(value)
                elif param == "salience":
                    actors[actor_name]["sal"] = float(value)

        base = self.run(num_rounds=num_rounds, actors_override=actors)
        return {
            **base,
            "scenario_name": scenario["name"],
            "scenario_description": scenario["description"],
            "scenario_changes": scenario["changes"],
        }

    def run_all_scenarios(
        self, num_rounds: int = 8
    ) -> dict[str, RunResults | ScenarioRunResults]:
        """Run baseline and all defined scenarios.

        The baseline run is stored under ``BASELINE_KEY``. Scenario names
        are checked again here because ``self.scenarios`` is a plain dict
        that callers can fill without going through ``create_scenario()``.
        """
        for name in self.scenarios:
            _check_not_baseline_key(name)
        all_results: dict[str, RunResults | ScenarioRunResults] = {
            BASELINE_KEY: self.run(num_rounds=num_rounds)
        }
        for name, scenario in self.scenarios.items():
            all_results[name] = self.run_scenario(scenario, num_rounds=num_rounds)
        return all_results

    # =================================================================
    # Diagnostics and validation (project utilities)
    # =================================================================

    def _validate_actor_map(self, actors: dict[str, ActorData]) -> None:
        if not actors:
            raise ValueError("No actors defined. Use add_actor() first.")
        for name, data in actors.items():
            if not self.issue_min <= data["pos"] <= self.issue_max:
                raise ValueError(f"Position for {name!r} is outside the issue range.")
            if not 0.0 <= data["cap"] <= 100.0:
                raise ValueError(f"Capability for {name!r} must be between 0 and 100.")
            if not 0.0 <= data["sal"] <= 100.0:
                raise ValueError(f"Salience for {name!r} must be between 0 and 100.")

    def polarization_index(self, actors: dict[str, ActorData]) -> float:
        """Return final-position spread as weighted share of maximum possible spread."""
        total_weight = sum(self.effective_power(data) for data in actors.values())
        max_std = self.issue_range / 2.0
        if math.isclose(total_weight, 0.0, abs_tol=1e-12) or math.isclose(
            max_std, 0.0, abs_tol=1e-12
        ):
            return 0.0
        mean = self.weighted_mean(actors)
        variance = (
            sum(
                self.effective_power(data) * (data["pos"] - mean) ** 2
                for data in actors.values()
            )
            / total_weight
        )
        weighted_std = math.sqrt(variance)
        return round(min(1.0, weighted_std / max_std), 3)

    def _agreement(
        self, actors: dict[str, ActorData]
    ) -> tuple[Literal["total", "low"], float] | None:
        """Say whether ``actors`` share one position or barely disagree.

        Returns ``("total", shared_position)`` when every position lies
        within ``TOTAL_CONVERGENCE_TOLERANCE`` of the range of the others,
        ``("low", polarization_index)`` when polarization is below
        ``LOW_POLARIZATION_THRESHOLD``, and ``None`` otherwise. A single
        actor, or a cast with no effective power (``polarization_index()``
        returns 0.0 as a sentinel then), is never low.
        """
        if len(actors) < 2:
            return None
        positions = [data["pos"] for data in actors.values()]
        if max(positions) - min(positions) <= (
            TOTAL_CONVERGENCE_TOLERANCE * self.issue_range
        ):
            return ("total", sum(positions) / len(positions))
        if any(self.effective_power(data) > 0 for data in actors.values()):
            polarization = self.polarization_index(actors)
            if polarization < LOW_POLARIZATION_THRESHOLD:
                return ("low", polarization)
        return None

    def _convergence_cautions(
        self,
        actors: dict[str, ActorData],
        initial_actors: dict[str, ActorData],
    ) -> list[str]:
        """Caution when actors who started apart end (nearly) together.

        Convergence from real disagreement can be a consensus forecast
        around a dominant actor, or an artifact of a bloc that faces no
        modeled opposition. Only the analyst can tell which, so it is a
        caution, not a block. A start without disagreement is
        ``NO_DISAGREEMENT`` in ``_detect_degeneracy()`` instead.
        """
        if self._agreement(initial_actors) is not None:
            return []
        end = self._agreement(actors)
        if end is None:
            return []
        kind, value = end
        if kind == "total":
            return [
                f"TOTAL_CONVERGENCE: all {len(actors)} actors, who started "
                f"apart, end at position {value:.1f}. This may be a real "
                "consensus or an artifact of a bloc that faces no modeled "
                "opposition. Check for an omitted actor with leverage, and say "
                "which it is when reporting the forecast; don't change the "
                "actor list just to clear this caution."
            ]
        return [
            f"LOW_POLARIZATION: final positions span only {value:.3f} of the "
            f"maximum weighted spread (threshold {LOW_POLARIZATION_THRESHOLD:g}), "
            "though the actors started apart. Either they really converge or "
            "an actor with leverage on another side is missing. Check the "
            "actor list and say which it is; don't change it just to clear "
            "this caution."
        ]

    def _detect_degeneracy(
        self,
        actors: dict[str, ActorData],
        rounds: list[RoundDiagnostics] | None = None,
        initial_actors: dict[str, ActorData] | None = None,
    ) -> list[str]:
        """Return human-readable warnings if the run is degenerate.

        Empty list means the run is not flagged. Used by run() to populate
        the degeneracy_warnings field on RunResults and to emit UserWarnings.
        The engine is the only detector: the renderer blocks on exactly
        these warnings. ``initial_actors`` defaults to ``actors``, so a
        caller with one position set asks whether it holds any
        disagreement.
        """
        warnings_out: list[str] = []
        start = self._agreement(actors if initial_actors is None else initial_actors)
        if start is not None:
            kind, value = start
            count = len(actors)
            if kind == "total":
                warnings_out.append(
                    f"NO_DISAGREEMENT: all {count} actors start at position "
                    f"{value:.1f}, so there is no disagreement for the model to "
                    "resolve. Check the positions; if the actors really agree, "
                    "there is nothing to forecast."
                )
            else:
                warnings_out.append(
                    f"NO_DISAGREEMENT: the starting positions span only "
                    f"{value:.3f} of the maximum weighted spread (threshold "
                    f"{LOW_POLARIZATION_THRESHOLD:g}), so there is little "
                    "disagreement for the model to resolve. Check the "
                    "positions; if the actors really nearly agree, there is "
                    "little to forecast."
                )

        if rounds:
            # POST_CONVERGENCE_OSCILLATION: any converged round followed by
            # a non-converged round. This typically arises in the Q-near-1
            # stalemate regime documented in references/methodology.md: a
            # bloc dominates early contests so positions appear to settle,
            # then a downstream offer flips and positions re-explode.
            first_converged_idx = next(
                (i for i, r in enumerate(rounds) if r["converged"]),
                None,
            )
            if first_converged_idx is not None and any(
                not r["converged"] for r in rounds[first_converged_idx + 1 :]
            ):
                first_converged_round = rounds[first_converged_idx]["round"]
                later_shifts = [
                    r["max_shift"] for r in rounds[first_converged_idx + 1 :]
                ]
                max_later_shift = max(later_shifts)
                warnings_out.append(
                    f"POST_CONVERGENCE_OSCILLATION: positions appeared to "
                    f"converge at round {first_converged_round} "
                    f"(max_shift <= {self.convergence_epsilon:g}) but a "
                    f"later round re-moved by up to {max_later_shift:.3f}. "
                    "Apparent convergence was a transient, so the final "
                    "positions are not a stable forecast. Compare neighboring "
                    "Q values and check the actor list for an omitted or "
                    "double-counted actor."
                )

        return warnings_out

    def print_trajectory(self, result: RunResults) -> None:
        """Print actor position history as a fixed-width round table."""
        names = list(self.actors)
        round_count = max(
            (len(history) for history in result["position_history"].values()), default=0
        )
        name_width = max((len(name) for name in names), default=5)
        col_width = max(name_width, 8)
        header = f"{'Round':>5} " + " ".join(f"{name:>{col_width}}" for name in names)
        print(header)
        print("-" * len(header))
        for idx in range(round_count):
            values = [
                f"{result['position_history'][name][idx]:>{col_width}.1f}"
                for name in names
            ]
            print(f"{idx:>5} " + " ".join(values))

    # =================================================================
    # Export
    # =================================================================

    def _check_results_match_state(self, baseline: RunResults) -> None:
        """Raise if ``baseline`` was not produced from the current state.

        A run never changes capability or salience, so ``final_actors``
        still holds the inputs for those; round 0 of ``position_history``
        holds the starting positions, rounded as ``run()`` rounds them.
        """
        final_actors = baseline["final_actors"]
        history = baseline["position_history"]
        stale = (
            baseline["run_config"] != self.run_config()
            or set(final_actors) != set(self.actors)
            or set(history) != set(self.actors)
            or any(
                final_actors[name]["cap"] != data["cap"]
                or final_actors[name]["sal"] != data["sal"]
                or history[name][0] != round(data["pos"], 3)
                for name, data in self.actors.items()
            )
        )
        if stale:
            raise ValueError(
                "all_results does not match this model's current actors or "
                "run configuration, so the export would contradict itself. "
                "Call run_all_scenarios() again before export_model()."
            )

    def export_model(
        self,
        all_results: dict[str, RunResults | ScenarioRunResults],
        indent: int | None = 2,
    ) -> str:
        """Export model results as JSON for the presentation generator.

        The JSON text of ``export_model_dict(all_results)``; see there.
        """
        return json.dumps(self.export_model_dict(all_results), indent=indent)

    def export_model_dict(
        self, all_results: dict[str, RunResults | ScenarioRunResults]
    ) -> ModelExport:
        """Return the ``model.json`` document for ``all_results``.

        ``all_results`` must be what ``run_all_scenarios()`` returned for
        this model in its current state. Export raises ``ValueError`` when
        the actors or run configuration have changed since that run, or
        when a cached ``run_q_sensitivity()`` sweep was computed for a
        different state or round count, because either would write a
        model.json that disagrees with itself.

        Each scenario entry records its parameter ``changes`` and its
        ``median_positions`` trajectory, so the export holds everything
        needed to re-run every scenario. ``engine_version`` records the
        skill version at export time.
        """
        if BASELINE_KEY not in all_results:
            raise ValueError(
                f"all_results has no {BASELINE_KEY!r} entry. Pass the dict "
                "returned by run_all_scenarios()."
            )
        baseline = all_results[BASELINE_KEY]
        self._check_results_match_state(baseline)
        if (
            self._q_sensitivity_results is not None
            and self._q_sensitivity_fingerprint
            != self._state_fingerprint(len(baseline["rounds"]))
        ):
            raise ValueError(
                "The Q-sensitivity sweep was computed for a different model "
                "state: the actors, Q, issue bounds, convergence epsilon or "
                "round count changed after run_q_sensitivity(). Call "
                "run_q_sensitivity() again, with the same num_rounds as "
                "run_all_scenarios(), before export_model()."
            )
        num_rounds = len(baseline["rounds"])
        ensemble = self._ensemble_result
        if ensemble is not None and self._ensemble_fingerprint != self._ensemble_key(
            num_rounds, ensemble
        ):
            raise ValueError(
                "The ensemble was computed for a different model state: the "
                "actors, Q, issue bounds, convergence epsilon, round count or "
                "band edges changed after run_ensemble(). Call run_ensemble() "
                "again, with the same num_rounds as run_all_scenarios(), "
                "before export_model()."
            )
        actors_list: list[ActorExport] = [
            {
                "name": name,
                "pos": data["pos"],
                "cap": data["cap"],
                "sal": data["sal"],
                "color": data["color"],
                "rationale": data["rationale"],
            }
            for name, data in self.actors.items()
        ]

        scenarios_export: dict[str, ScenarioExport] = {}
        for key, result in all_results.items():
            key_actors = {
                aname: round(result["final_actors"][aname]["pos"], 3)
                for aname in self.actors
            }
            changes = {
                aname: {param: float(value) for param, value in params.items()}
                for aname, params in result.get("scenario_changes", {}).items()
            }
            scenarios_export[key] = {
                "title": result.get("scenario_name", "Baseline"),
                "description": result.get("scenario_description", ""),
                "changes": changes,
                "prediction": result["final_median_position"],
                "median": result["final_median_position"],
                "median_positions": result["median_positions"],
                "mean": result["final_weighted_mean"],
                "actors": key_actors,
                "converged": result["converged"],
                "ever_moved": result["ever_moved"],
                "convergence_round": result["convergence_round"],
                "polarization_index": result["polarization_index"],
                "degeneracy_warnings": result.get("degeneracy_warnings", []),
                "median_stability": result["median_stability"],
                "median_pivot": result["median_pivot"],
                "tie_rule_check": result["tie_rule_check"],
                "cautions": result["cautions"],
            }

        export: ModelExport = {
            "methodology": self.methodology,
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "engine_version": _resolve_engine_version(),
            "run_config": baseline["run_config"],
            "actors": actors_list,
            "position_history": baseline["position_history"],
            "median_positions": baseline["median_positions"],
            "weighted_means": baseline["weighted_means"],
            "rounds": baseline["rounds"],
            "converged": baseline["converged"],
            "ever_moved": baseline["ever_moved"],
            "convergence_round": baseline["convergence_round"],
            "polarization_index": baseline["polarization_index"],
            "degeneracy_warnings": baseline.get("degeneracy_warnings", []),
            "median_stability": baseline["median_stability"],
            "median_pivot": baseline["median_pivot"],
            "tie_rule_check": baseline["tie_rule_check"],
            "cautions": baseline["cautions"],
            "scenarios": scenarios_export,
            "input_fingerprint": self.input_fingerprint(num_rounds),
        }
        if self._q_sensitivity_results is not None:
            export["q_sensitivity"] = self._q_sensitivity_results
        if self.forecast is not None:
            export["forecast"] = deepcopy(self.forecast)
        if ensemble is not None:
            export["ensemble"] = deepcopy(ensemble)
        return export
