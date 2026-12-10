"""Tests for the Scholz/Calbert/Smith BdM reconstruction."""

from __future__ import annotations

import itertools
import json
import math
import warnings
from collections.abc import Callable
from typing import Any, cast

import pytest

from predictioneers_game import BDMModel
from predictioneers_game.bdm_engine import (
    ActorData,
    MedianPivot,
    MedianStability,
    Offer,
    TieRuleCheck,
    UtilityBundle,
)


def _two_actor_model() -> BDMModel:
    model = BDMModel(status_quo_probability=0.7, q_rationale="Unit-test baseline")
    model.add_actor("Alpha", position=80, capability=70, salience=90, color="#4a7fb5")
    model.add_actor("Beta", position=20, capability=60, salience=80, color="#2d6060")
    return model


def _emissions_model(*, q: float = 1.0) -> BDMModel:
    """BDM 1994 medium-auto emissions benchmark from Scholz Table 1.

    Uses the paper's native position scale (delay in years, 4..10) so distance
    normalization matches Scholz et al. (2011). The engine's default
    issue_min=0, issue_max=100 would divide distances by 100 instead of 6 and
    silently desynchronize the test fixture from the published benchmark.
    """
    if q in {0.0, 1.0}:
        with pytest.warns(UserWarning, match="Endpoint status_quo_probability"):
            model = BDMModel(
                status_quo_probability=q,
                q_rationale="BDM 1994 emissions benchmark reproduction",
                issue_min=4.0,
                issue_max=10.0,
            )
    else:
        model = BDMModel(
            status_quo_probability=q,
            q_rationale="BDM 1994 emissions benchmark reproduction",
            issue_min=4.0,
            issue_max=10.0,
        )
    for name, capability, position, salience in [
        ("Netherlands", 8, 4, 80),
        ("Belgium", 8, 7, 40),
        ("Luxembourg", 3, 4, 20),
        ("Germany", 16, 4, 80),
        ("France", 16, 10, 60),
        ("Italy", 16, 10, 60),
        ("UK", 16, 10, 90),
        ("Ireland", 5, 7, 10),
        ("Denmark", 5, 4, 100),
        ("Greece", 8, 7, 70),
    ]:
        model.add_actor(
            name,
            position=position,
            capability=capability,
            salience=salience,
        )
    return model


def _active_crisis_model(q: float = 0.5) -> BDMModel:
    model = BDMModel(status_quo_probability=q, q_rationale="Active crisis fixture")
    for name, position, capability, salience in [
        ("Incumbent", 10, 80, 95),
        ("Challenger", 85, 75, 95),
        ("CabinetModerate", 45, 60, 80),
        ("InstitutionalArbiter", 50, 55, 70),
        ("HardLoyalists", 5, 45, 85),
        ("SoftLoyalists", 25, 40, 75),
        ("SoftRebels", 60, 50, 90),
        ("HardRebels", 95, 45, 85),
        ("UnionBloc", 70, 55, 80),
        ("ExternalSpoiler", 100, 35, 65),
    ]:
        model.add_actor(
            name,
            position=position,
            capability=capability,
            salience=salience,
        )
    return model


def _uniform_degenerate_model(q: float = 0.5) -> BDMModel:
    model = BDMModel(status_quo_probability=q, q_rationale="Degenerate fixture")
    for name in ["Alpha", "Beta", "Gamma"]:
        model.add_actor(name, position=50, capability=40, salience=60)
    return model


def _offer(
    challenger: str,
    *,
    offer_type: str,
    challenger_eu: float,
    proposed_pos: float,
    old_pos: float = 50.0,
) -> Offer:
    return cast(
        Offer,
        {
            "challenger": challenger,
            "target": "Target",
            "offer_type": offer_type,
            "challenger_eu": challenger_eu,
            "target_eu": -1.0,
            "old_pos": old_pos,
            "proposed_pos": proposed_pos,
            "shift": proposed_pos - old_pos,
        },
    )


def test_empty_model_raises() -> None:
    model = BDMModel(status_quo_probability=0.7)
    with pytest.raises(ValueError, match="No actors defined"):
        model.run()


def test_input_validation_rejects_out_of_range_values() -> None:
    model = BDMModel(status_quo_probability=0.7)
    with pytest.raises(ValueError, match="Position"):
        model.add_actor("Bad", position=101, capability=50, salience=50)
    with pytest.raises(ValueError, match="Capability"):
        model.add_actor("Bad", position=50, capability=-1, salience=50)
    with pytest.raises(ValueError, match="Salience"):
        model.add_actor("Bad", position=50, capability=50, salience=101)


@pytest.mark.parametrize("color", ["red", "#abc", "#4a7fb5aa", "4a7fb5", ""])
def test_add_actor_rejects_non_hex_color(color: str) -> None:
    model = BDMModel(status_quo_probability=0.7)
    with pytest.raises(ValueError, match="6-digit hex"):
        model.add_actor("Alpha", position=50, capability=50, salience=50, color=color)


def test_status_quo_probability_is_required_validated_and_exported() -> None:
    with pytest.raises(TypeError, match="status_quo_probability is required"):
        BDMModel()

    with pytest.raises(ValueError, match="status_quo_probability"):
        BDMModel(status_quo_probability=-0.1)
    with pytest.raises(ValueError, match="status_quo_probability"):
        BDMModel(status_quo_probability=1.1)

    with pytest.warns(UserWarning, match="Endpoint status_quo_probability"):
        BDMModel(status_quo_probability=0.0)
    with pytest.warns(UserWarning, match="Endpoint status_quo_probability"):
        BDMModel(status_quo_probability=1.0)

    model = BDMModel(status_quo_probability=0.6, q_rationale="Moderate inertia")
    model.add_actor("Alpha", position=80, capability=70, salience=90)
    model.add_actor("Beta", position=20, capability=60, salience=80)
    exported = json.loads(model.export_model(model.run_all_scenarios(num_rounds=0)))
    assert exported["run_config"]["status_quo_probability"] == 0.6
    assert exported["run_config"]["q_rationale"] == "Moderate inertia"
    assert "q_rationale" not in exported


def test_weighted_mean_is_diagnostic_not_primary_prediction() -> None:
    model = _two_actor_model()
    mean = model.weighted_mean(model.actors)
    assert mean == pytest.approx(54.054, abs=0.001)
    results = model.run(num_rounds=0)
    assert results["initial_median_position"] in {20.0, 80.0}
    assert results["initial_weighted_mean"] != results["initial_median_position"]


def test_influence_shares_sum_to_100() -> None:
    model = _two_actor_model()
    shares = model.influence_shares()
    assert abs(sum(shares.values()) - 100.0) < 0.2


def test_pairwise_votes_select_emissions_condorcet_winner() -> None:
    model = _emissions_model()
    actors = model.actors
    assert model.pairwise_vote(actors, 7, 4) > 0
    assert model.pairwise_vote(actors, 7, 10) > 0
    assert model.median_position(actors) == 7


def test_condorcet_equal_margin_tie_chooses_lower_position() -> None:
    model = BDMModel(status_quo_probability=0.7)
    model.add_actor("Low", position=0, capability=50, salience=100)
    model.add_actor("High", position=100, capability=50, salience=100)
    assert model.pairwise_vote(model.actors, 0, 100) == pytest.approx(0.0)
    assert model.median_position(model.actors) == 0


def test_alliance_probability_is_bounded_and_neutral_when_positions_match() -> None:
    model = _two_actor_model()
    probability = model.alliance_probability(model.actors, "Alpha", "Beta")
    assert 0 <= probability <= 1
    model.add_actor("Gamma", position=80, capability=10, salience=10)
    assert model.alliance_probability(model.actors, "Alpha", "Gamma") == 0.5


def test_alliance_probability_zero_denominator_is_neutral() -> None:
    model = BDMModel(status_quo_probability=0.7)
    model.add_actor("Alpha", position=0, capability=0, salience=100)
    model.add_actor("Beta", position=100, capability=0, salience=100)
    assert model.alliance_probability(model.actors, "Alpha", "Beta") == 0.5
    assert model.run(num_rounds=1)["median_positions"]


def test_alliance_matrix_matches_the_pairwise_probability_exactly() -> None:
    model = BDMModel(status_quo_probability=0.5)
    for index, (pos, cap, sal) in enumerate(
        [(0, 80, 60), (25, 40, 90), (25, 70, 30), (60, 55, 75), (100, 20, 95)]
    ):
        model.add_actor(f"A{index}", position=pos, capability=cap, salience=sal)
    matrix = model._alliance_matrix(model.actors)
    assert len(matrix) == 5 * 4
    for (challenger, target), probability in matrix.items():
        assert probability == model.alliance_probability(
            model.actors, challenger, target
        )


def test_each_round_computes_the_alliance_denominator_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The denominator depends only on the round's positions. Computing it per
    # pair made a round O(n^5): a 20-actor run took about 48 s, not 0.2 s.
    model = BDMModel(status_quo_probability=0.5)
    for index in range(12):
        model.add_actor(
            f"A{index}",
            position=(index * 37) % 101,
            capability=10 + (index * 13) % 80,
            salience=20 + (index * 29) % 75,
        )
    calls = {"rounds": 0, "denominators": 0}
    run_round = model._run_round
    denominator = model._alliance_denominator

    def counting_round(*args: Any, **kwargs: Any) -> Any:
        calls["rounds"] += 1
        return run_round(*args, **kwargs)

    def counting_denominator(*args: Any, **kwargs: Any) -> Any:
        calls["denominators"] += 1
        return denominator(*args, **kwargs)

    monkeypatch.setattr(model, "_run_round", counting_round)
    monkeypatch.setattr(model, "_alliance_denominator", counting_denominator)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        model.run(num_rounds=8)
    assert calls["rounds"] >= 16
    assert calls["denominators"] == calls["rounds"]


def test_base_utilities_have_expected_ordering() -> None:
    model = _two_actor_model()
    utilities = model._base_utilities(
        model.actors,
        perspective="Alpha",
        target="Beta",
        median=model.median_position(model.actors),
        risk=1.0,
    )
    assert utilities["success"] > utilities["status_quo"]
    assert utilities["failure"] < utilities["status_quo"]
    assert utilities["t_better"] in {0, 1}


def _dyad_utilities(
    i_pos: float, j_pos: float, median: float, *, risk: float = 1.0
) -> UtilityBundle:
    """``_base_utilities`` for challenger I against target J at ``median``."""
    model = BDMModel(status_quo_probability=0.5)
    model.add_actor("I", position=i_pos, capability=50, salience=50)
    model.add_actor("J", position=j_pos, capability=50, salience=50)
    return model._base_utilities(
        model.actors, perspective="I", target="J", median=median, risk=risk
    )


@pytest.mark.parametrize(
    ("i_pos", "j_pos", "median", "t_better"),
    [
        pytest.param(20, 60, 40, 1, id="case1-median-between-i-and-j"),
        pytest.param(20, 40, 60, 0, id="case2-j-between-i-and-median"),
        pytest.param(50, 20, 60, 1, id="case3A-i-between-median-nearer"),
        pytest.param(50, 40, 80, 0, id="case3B-i-between-median-farther"),
        pytest.param(40, 70, 40, 1, id="challenger-at-median"),
    ],
)
def test_no_challenge_indicator_follows_scholz_cases(
    i_pos: float, j_pos: float, median: float, t_better: int
) -> None:
    """T for the four geometric cases of Scholz et al. (2011) section 3.1.

    Cases 1 and 3A put the median nearer the challenger than the target is,
    so T = 1; cases 2 and 3B put it farther, so T = 0.
    """
    assert _dyad_utilities(i_pos, j_pos, median)["t_better"] == t_better


@pytest.mark.parametrize(
    ("i_pos", "j_pos", "median"),
    [
        pytest.param(20, 60, 60, id="target-at-median"),
        pytest.param(50, 30, 70, id="target-mirrors-median"),
    ],
)
def test_no_challenge_tie_scores_the_status_quo_either_way(
    i_pos: float, j_pos: float, median: float
) -> None:
    """The tie |x_i - mu| == |x_i - x_j| gives T = 1 (the engine's `<=`), to no effect.

    Scholz's figures are all strict, so T at a tie is an interpretive choice
    (methodology.md, 'No-challenge T at ties'). Under BDM's (1985) utilities
    the target's move to the median leaves its distance from the challenger
    unchanged, so U_b and U_w both equal U_sq exactly and either T gives the
    same no-challenge utility. Under Scholz's eqs. (18)-(23), which engines
    before 0.10.0 used, U_b equaled U_s and U_w equaled U_f here, and the
    strict reading moved the sample's forecast from 50 to 60.
    """
    utilities = _dyad_utilities(i_pos, j_pos, median)
    assert utilities["t_better"] == 1
    assert utilities["better"] == utilities["status_quo"]
    assert utilities["worse"] == utilities["status_quo"]


@pytest.mark.parametrize(
    ("i_pos", "j_pos", "median", "t_better"),
    [
        pytest.param(20, 60, 60, 0, id="target-at-median"),
        pytest.param(50, 30, 70, 0, id="target-mirrors-median"),
        pytest.param(20, 60, 40, 1, id="case1-unchanged"),
        pytest.param(20, 40, 60, 0, id="case2-unchanged"),
    ],
)
def test_strict_tie_reading_flips_only_ties(
    i_pos: float, j_pos: float, median: float, t_better: int
) -> None:
    """The diagnostic re-run's reading: T = 0 at a tie, Scholz's cases as before."""
    model = BDMModel(status_quo_probability=0.5)
    model.add_actor("I", position=i_pos, capability=50, salience=50)
    model.add_actor("J", position=j_pos, capability=50, salience=50)
    model._strict_no_challenge_tie = True
    utilities = model._base_utilities(
        model.actors, perspective="I", target="J", median=median, risk=1.0
    )
    assert utilities["t_better"] == t_better


@pytest.mark.parametrize(
    ("i_pos", "j_pos", "median"),
    [
        # 0.4 - 0.3 is 0.10000000000000003 but 0.3 - 0.2 is 0.09999999999999998.
        pytest.param(0.3, 0.2, 0.4, id="noise-puts-the-median-farther"),
        # 0.3 - 0.2 is 0.09999999999999998 but 0.2 - 0.1 is 0.1.
        pytest.param(0.2, 0.1, 0.3, id="noise-puts-the-median-nearer"),
    ],
)
@pytest.mark.parametrize(("strict", "t_better"), [(False, 1), (True, 0)])
def test_no_challenge_tie_is_a_tie_on_an_inexact_scale(
    i_pos: float, j_pos: float, median: float, strict: bool, t_better: int
) -> None:
    """A tie that rounding noise splits still follows the tie rule.

    On 0-1 these target-mirrors-median geometries are off by an ulp, in one
    direction or the other, so comparing the raw distances let noise pick T.
    """
    model = BDMModel(status_quo_probability=0.5, issue_min=0.0, issue_max=1.0)
    model.add_actor("I", position=i_pos, capability=50, salience=50)
    model.add_actor("J", position=j_pos, capability=50, salience=50)
    model._strict_no_challenge_tie = strict
    utilities = model._base_utilities(
        model.actors, perspective="I", target="J", median=median, risk=1.0
    )
    assert utilities["t_better"] == t_better
    # The noise doesn't leak into the utilities either: a tie is no change.
    assert utilities["better"] == utilities["worse"] == utilities["status_quo"]


def test_tie_rule_check_finds_the_readings_agree_on_the_sample() -> None:
    """The sample holds at 50 under both readings of the no-challenge tie.

    Under Scholz's sum form, which engines before 0.10.0 used, the strict
    reading went 50, 45, 60, 45, 60 and held at 60; under BDM's utilities a
    tie scores U_sq either way, so the strict run is the run itself.
    """
    model = _active_crisis_model(q=0.5)
    results = model.run(num_rounds=8)

    check = results["tie_rule_check"]
    assert results["final_median_position"] == 50.0
    assert check == {
        "applies": True,
        "strict_final_median": 50.0,
        "strict_median_positions": [50.0] * 9,
        "strict_min": 50.0,
        "strict_max": 50.0,
        "strict_stable": True,
        "max_difference": 0.0,
        "sensitive": False,
    }
    assert not any(c.startswith("TIE_RULE_SENSITIVE") for c in results["cautions"])
    # The strict reading is only ever a diagnostic.
    assert model._strict_no_challenge_tie is False
    assert results["degeneracy_warnings"] == []


def test_tie_rule_check_does_not_flag_a_cycle_both_readings_share() -> None:
    """EEC-9 at Q = 0.5 cycles between 7 and 9.532 under both readings.

    Measured from the final median, as through 0.9.1, the strict run's span
    would sit 2.532 from it, 42% of the range, and the run would be
    TIE_RULE_SENSITIVE though the readings are one. Measured against the
    run's own span it differs by nothing, and UNSTABLE_MEDIAN reports the
    cycle.
    """
    results = _emissions_model(q=0.5).run(num_rounds=8)
    check = results["tie_rule_check"]
    assert results["median_stability"]["stable"] is False
    assert (results["median_stability"]["min"], results["median_stability"]["max"]) == (
        7.0,
        9.532,
    )
    assert check["strict_median_positions"] == results["median_positions"]
    assert (check["strict_min"], check["strict_max"]) == (7.0, 9.532)
    assert check["max_difference"] == 0.0
    assert check["sensitive"] is False
    assert any(c.startswith("UNSTABLE_MEDIAN") for c in results["cautions"])
    assert not any(c.startswith("TIE_RULE_SENSITIVE") for c in results["cautions"])


def _stability(low: float, high: float) -> MedianStability:
    return {
        "extra_rounds": 2,
        "min": low,
        "max": high,
        "range": high - low,
        "stable": high - low <= 5,
    }


def test_tie_caution_quotes_the_span_when_the_strict_run_does_not_settle() -> None:
    """An unsettled strict run has no single answer, so the caution gives its span."""
    model = _two_actor_model()
    pivot: MedianPivot = {
        "position": 50.0,
        "actors": ["Alpha"],
        "slack_share": 0.3,
        "step": 5.0,
        "flips": [],
    }
    check: TieRuleCheck = {
        "applies": True,
        "strict_final_median": 52.0,
        "strict_median_positions": [50.0, 70.0, 52.0],
        "strict_min": 52.0,
        "strict_max": 70.0,
        "strict_stable": False,
        "max_difference": 20.0,
        "sensitive": True,
    }

    (caution,) = model._cautions(50.0, 50.0, _stability(50.0, 50.0), pivot, check)

    assert "it is 52 (medians by round: 50, 70, 52)" in caution
    assert "doesn't settle: 2 more rounds move it between 52 and 70" in caution


def test_tie_rule_check_counts_a_strict_run_that_only_stops_near_the_forecast(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A strict run that ends 2 points away but swings 20 away is still sensitive."""
    model = _active_crisis_model(q=0.5)
    monkeypatch.setattr(
        model, "_median_stability", lambda *_args: _stability(52.0, 70.0)
    )

    check = model._tie_rule_check(
        dict(model.actors), 2, [50.0, 50.0, 50.0], _stability(50.0, 50.0)
    )

    assert check["strict_stable"] is False
    assert check["max_difference"] == 20.0
    assert check["sensitive"] is True


def test_tie_rule_check_is_skipped_at_q_one() -> None:
    """T is multiplied by 1 - Q = 0, so the reading cannot matter at Q = 1."""
    model = _emissions_model(q=1.0)
    results = model.run(num_rounds=4)
    check = results["tie_rule_check"]
    assert check["applies"] is False
    assert check["sensitive"] is False
    assert check["strict_median_positions"] == results["median_positions"]
    assert not any(c.startswith("TIE_RULE_SENSITIVE") for c in results["cautions"])


def test_tie_rule_check_at_q_one_reports_the_runs_own_span() -> None:
    """At Q = 1 the strict reading is the run itself, so its span and whether
    it settles are the run's, even when the run doesn't settle (EEC-9 over
    eight rounds keeps moving between 7.0 and 9.9)."""
    model = _emissions_model(q=1.0)
    results = model.run(num_rounds=8)
    stability = results["median_stability"]
    check = results["tie_rule_check"]
    assert stability["stable"] is False
    assert check["strict_min"] == stability["min"]
    assert check["strict_max"] == stability["max"]
    assert check["strict_stable"] is False
    assert check["strict_final_median"] == results["final_median_position"]


def test_tie_rule_check_resets_the_switch_after_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model = _active_crisis_model(q=0.5)

    def fail(*_args: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(model, "_simulate", fail)
    with pytest.raises(RuntimeError, match="boom"):
        model._tie_rule_check(
            dict(model.actors), 2, [50.0, 50.0, 50.0], _stability(50.0, 50.0)
        )
    assert model._strict_no_challenge_tie is False


@pytest.mark.parametrize(
    ("risk", "expected"),
    [
        # Range 0-100, i=20, j=60, mu=40: d = 0.4, and j's move to the median
        # brings it to d_mu = 0.2, a change of 0.2. So U_s = 2-4(0.3)^r,
        # U_f = 2-4(0.7)^r, U_b = 2-4(0.4)^r, U_w = 2-4(0.6)^r and
        # U_sq = 2-4(0.5)^r. (Scholz's sum form gave U_b = 2-4(0.35)^r and
        # U_w = 2-4(0.65)^r, from d + d_mu = 0.6.)
        (1.0, (0.8, -0.8, 0.4, -0.4, 0.0)),
        (0.5, (-0.1908902, -1.3466401, -0.5298221, -1.0983867, -0.8284271)),
    ],
)
def test_base_utilities_match_hand_computation(
    risk: float, expected: tuple[float, ...]
) -> None:
    utilities = _dyad_utilities(20, 60, 40, risk=risk)
    actual = (
        utilities["success"],
        utilities["failure"],
        utilities["better"],
        utilities["worse"],
        utilities["status_quo"],
    )
    assert actual == pytest.approx(expected, abs=1e-6)


@pytest.mark.parametrize(("target", "t_better"), [("Dove", 1), ("Broker", 0)])
def test_expected_utility_weights_no_challenge_branch_by_one_minus_q(
    target: str, t_better: int
) -> None:
    """EU_ij at Q = 0.5, rebuilt by hand from the engine's own utilities.

    Hawk (10) challenges with the median at 70. Dove (80) is farther from
    Hawk than the median is, so T = 1; Broker (30) is nearer, so T = 0. The
    base-utility tests cannot see a U_b/U_w swap or a dropped (1 - Q) inside
    _expected_utility, and the EEC-9 paper oracle runs at Q = 1, where that
    term is multiplied by zero.
    """
    q = 0.5
    model = BDMModel(status_quo_probability=q)
    model.add_actor("Hawk", position=10, capability=60, salience=80)
    model.add_actor("Broker", position=30, capability=40, salience=60)
    model.add_actor("Dove", position=80, capability=50, salience=70)
    entry = model._expected_utility(
        model.actors, challenger="Hawk", target=target, median=70.0, risk=0.7
    )
    utilities = entry["utilities"]
    assert utilities["t_better"] == t_better
    assert utilities["better"] != pytest.approx(utilities["worse"])
    probability = entry["probability"]
    assert 0.0 < probability < 0.5

    salience = model.actors[target]["sal"] / 100.0
    challenge = (
        salience
        * (
            probability * utilities["success"]
            + (1.0 - probability) * utilities["failure"]
        )
        + (1.0 - salience) * utilities["success"]
    )
    moved = utilities["better"] if t_better else utilities["worse"]
    no_challenge = q * utilities["status_quo"] + (1.0 - q) * moved
    assert entry["expected_utility"] == pytest.approx(challenge - no_challenge)


def test_expected_utility_quadrant_for_emissions_benchmark() -> None:
    """Belgium-France is a COMPROMISE contest in the Scholz Table 2 reproduction.

    With jmckib's global-triple-sum probability denominator, Belgium's
    perspective on a challenge with France is "I would lose this, my EU is
    negative" while France's perspective is positive. This puts the contest
    in the COMPROMISE octant of Scholz Figure 6 (i has upper hand,
    EU_i > 0 > EU_j with |EU_i| > |EU_j|) -- which is what causes Belgium
    to move partway to France in round 1 and produces the paper's published
    round-1 median of 8.4.

    Scholz's Figure 7 (page 26, "view from Belgium") plots both EUs as
    positive, suggesting CONFLICT. The published Table 2 trajectory can
    only be reproduced under the COMPROMISE classification, so we treat
    the figure as an annotation rather than a hard constraint.
    """
    model = _emissions_model()
    results = model.run(num_rounds=1)
    round_one = results["rounds"][0]["expected_utilities"]
    # matrix[France][Belgium] uses France's risk (pairwise). The sign of
    # this entry depends on France's risk propensity, which Scholz's
    # algorithm derives endogenously; we only constrain the probability.
    assert 0.0 < round_one["France"]["Belgium"]["probability"] < 1.0
    # matrix[Belgium][France] uses Belgium's risk (pairwise). Belgium's
    # EU of challenging France is negative in the Scholz Table 2
    # reproduction (compromise classification).
    assert round_one["Belgium"]["France"]["expected_utility"] < 0


def test_risk_propensity_pass_records_scores_and_bounds() -> None:
    model = _emissions_model()
    results = model.run(num_rounds=1)
    risks = results["rounds"][0]["risk_propensities"]
    assert set(risks) == set(model.actors)
    assert all(0.5 <= risk <= 2.0 for risk in risks.values())
    assert not results["rounds"][0]["risk_degenerate"]


def test_active_crisis_fixture_moves_in_first_three_rounds() -> None:
    model = _active_crisis_model(q=0.5)
    results = model.run(num_rounds=3)
    assert results["ever_moved"] is True
    assert any(
        round_result["max_shift"] > model.convergence_epsilon
        for round_result in results["rounds"]
    )


def test_uniform_fixture_records_risk_degeneracy() -> None:
    model = _uniform_degenerate_model(q=0.5)
    with pytest.warns(UserWarning, match="NO_DISAGREEMENT"):
        results = model.run(num_rounds=1)
    assert results["rounds"][0]["risk_degenerate"] is True


def _actor(pos: float, cap: float = 50.0, sal: float = 50.0) -> ActorData:
    return {
        "pos": pos,
        "cap": cap,
        "sal": sal,
        "color": "#000000",
        "rationale": "",
    }


def test_uniform_fixture_emits_no_disagreement_warning() -> None:
    model = _uniform_degenerate_model(q=0.5)
    with pytest.warns(UserWarning, match="NO_DISAGREEMENT"):
        results = model.run(num_rounds=4)
    assert any("NO_DISAGREEMENT" in w for w in results["degeneracy_warnings"])
    # A start without disagreement blocks; it is not also a caution.
    assert not any("TOTAL_CONVERGENCE" in c for c in results["cautions"])


def test_active_crisis_run_has_no_degeneracy_warnings() -> None:
    model = _active_crisis_model(q=0.5)
    results = model.run(num_rounds=3)
    assert results["degeneracy_warnings"] == []


def test_detect_degeneracy_returns_empty_for_spread_actors() -> None:
    model = _two_actor_model()
    actors = {"Alpha": _actor(80.0), "Beta": _actor(20.0)}
    assert model._detect_degeneracy(actors) == []


def test_detect_degeneracy_flags_a_start_without_disagreement() -> None:
    model = _two_actor_model()
    actors = {"Alpha": _actor(50.0), "Beta": _actor(50.0), "Gamma": _actor(50.0)}
    warnings_out = model._detect_degeneracy(actors)
    assert any("NO_DISAGREEMENT" in w for w in warnings_out)


def test_detect_degeneracy_skips_a_single_actor() -> None:
    model = _two_actor_model()
    actors = {"Alpha": _actor(50.0)}
    assert model._detect_degeneracy(actors) == []


@pytest.mark.parametrize(
    "positions",
    [
        pytest.param((49.96, 50.04), id="across-a-rounding-edge"),
        pytest.param((49.94, 49.96), id="inside-one-old-bucket-edge"),
    ],
)
def test_total_convergence_uses_a_spread_tolerance(
    positions: tuple[float, float],
) -> None:
    """Rounding to 0.1 used to catch 49.96/50.04 but miss 49.94/49.96."""
    model = _two_actor_model()
    actors = {"Alpha": _actor(positions[0]), "Beta": _actor(positions[1])}
    agreement = model._agreement(actors)
    assert agreement is not None
    assert agreement[0] == "total"


def test_total_convergence_tolerance_scales_with_the_issue_range() -> None:
    """On a 0-1 scale, 0.26 and 0.34 are 8% of the range apart, not one position."""
    model = BDMModel(status_quo_probability=0.7, issue_min=0.0, issue_max=1.0)
    actors = {"Alpha": _actor(0.26), "Beta": _actor(0.34)}
    assert model._detect_degeneracy(actors) == []


def test_no_disagreement_says_when_actors_start_together() -> None:
    model = BDMModel(status_quo_probability=0.7)
    for name in ("A", "B", "C"):
        model.add_actor(name, position=50, capability=50, salience=50)
    with pytest.warns(UserWarning, match="NO_DISAGREEMENT"):
        results = model.run(num_rounds=2)
    (warning,) = results["degeneracy_warnings"]
    assert "start at position 50.0" in warning
    assert "no disagreement" in warning


def test_a_start_near_agreement_is_no_disagreement() -> None:
    """Agents check degeneracy_warnings before writing prose, so it must be there."""
    model = BDMModel(status_quo_probability=0.7)
    for name, pos in (("A", 48), ("B", 50), ("C", 52)):
        model.add_actor(name, position=pos, capability=50, salience=50)
    with pytest.warns(UserWarning, match="NO_DISAGREEMENT"):
        results = model.run(num_rounds=0)
    (warning,) = results["degeneracy_warnings"]
    assert "little disagreement" in warning
    assert results["polarization_index"] < 0.05


def test_convergence_from_disagreement_is_a_caution() -> None:
    """A consensus can be a forecast, so the analyst judges it; nothing blocks."""
    model = _two_actor_model()
    start = {"A": _actor(20.0), "B": _actor(50.0), "C": _actor(80.0)}
    together = {"A": _actor(50.0), "B": _actor(50.0), "C": _actor(50.0)}
    close = {"A": _actor(48.0), "B": _actor(50.0), "C": _actor(52.0)}

    (total,) = model._convergence_cautions(together, start)
    assert total.startswith("TOTAL_CONVERGENCE: all 3 actors, who started apart,")
    (low,) = model._convergence_cautions(close, start)
    assert low.startswith("LOW_POLARIZATION:")
    assert model._convergence_cautions(start, start) == []
    # A start without disagreement is NO_DISAGREEMENT, never also a caution.
    assert model._convergence_cautions(together, close) == []
    assert model._detect_degeneracy(together, initial_actors=start) == []


def test_a_run_that_converges_from_disagreement_cautions_but_does_not_block() -> None:
    model = BDMModel(status_quo_probability=0.6, q_rationale="Dominant actor")
    model.add_actor("Alpha", position=30, capability=90, salience=100)
    model.add_actor("Beta", position=60, capability=20, salience=30)
    model.add_actor("Gamma", position=60, capability=20, salience=30)
    with pytest.warns(UserWarning, match="TOTAL_CONVERGENCE"):
        results = model.run(num_rounds=1)
    assert results["degeneracy_warnings"] == []
    assert [c.split(":")[0] for c in results["cautions"]] == ["TOTAL_CONVERGENCE"]


def test_low_polarization_skips_zero_power_models() -> None:
    """polarization_index() returns 0.0 as a sentinel when nobody has power."""
    model = _two_actor_model()
    actors = {"A": _actor(0.0, cap=0.0), "B": _actor(100.0, cap=0.0)}
    assert model._detect_degeneracy(actors) == []


def test_median_stability_runs_extra_rounds_without_exporting_them() -> None:
    model = _emissions_model(q=1.0)
    results = model.run(num_rounds=8)
    stability = results["median_stability"]
    assert len(results["median_positions"]) == 9
    assert all(len(h) == 9 for h in results["position_history"].values())
    assert stability["extra_rounds"] == 8
    assert stability["min"] <= results["final_median_position"] <= stability["max"]


def test_eec9_at_q1_is_flagged_unstable_as_scholz_observed() -> None:
    """Scholz et al.: "In general the results do not stabilise."

    The Table 2 trajectory climbs to 9.96, collapses to 7.5 in round 6 and
    climbs again, so the round-8 value is one point in a cycle.
    """
    model = _emissions_model(q=1.0)
    results = model.run(num_rounds=8)
    assert results["median_stability"]["stable"] is False
    assert results["median_stability"]["range"] > 0.05 * model.issue_range
    assert any(c.startswith("UNSTABLE_MEDIAN") for c in results["cautions"])
    assert not any("UNSTABLE_MEDIAN" in w for w in results["degeneracy_warnings"])


def test_stable_median_raises_no_stability_caution() -> None:
    model = _active_crisis_model(q=0.5)
    results = model.run(num_rounds=8)
    assert results["median_stability"]["stable"] is True
    assert not any(c.startswith("UNSTABLE_MEDIAN") for c in results["cautions"])


def test_median_pivot_slack_is_the_margin_to_half_the_power() -> None:
    model = _two_actor_model()
    actors = {
        "Low": _actor(0.0, cap=40.0, sal=100.0),
        "Mid": _actor(50.0, cap=20.0, sal=100.0),
        "High": _actor(100.0, cap=40.0, sal=100.0),
    }
    pivot = model._median_pivot(actors, actors)
    assert pivot["position"] == 50.0
    assert pivot["actors"] == ["Mid"]
    assert pivot["slack_share"] == pytest.approx(0.1)
    assert pivot["step"] == 5.0
    assert pivot["flips"] == []


def test_median_pivot_lists_the_changes_that_flip_a_knife_edge() -> None:
    model = _two_actor_model()
    actors = {
        "Low": _actor(0.0, cap=49.0, sal=100.0),
        "Mid": _actor(50.0, cap=2.0, sal=100.0),
        "High": _actor(100.0, cap=49.0, sal=100.0),
    }
    pivot = model._median_pivot(actors, actors)
    assert pivot["slack_share"] == pytest.approx(0.01)
    assert {
        "actor": "Low",
        "parameter": "capability",
        "value": 54.0,
        "start_median": 0.0,
        "end_median": 0.0,
    } in pivot["flips"]
    # Each listed change really does move the engine's own median.
    for flip in pivot["flips"]:
        key = "cap" if flip["parameter"] == "capability" else "sal"
        changed = {
            **actors,
            flip["actor"]: {**actors[flip["actor"]], key: flip["value"]},
        }
        assert model.median_position(cast(Any, changed)) == flip["end_median"]


def test_median_pivot_checks_the_starting_positions_too() -> None:
    # The final positions have slack, but the starting median sits on a
    # knife edge: the change that tips it is a flip, with each median
    # reported where it was measured.
    model = _two_actor_model()
    start = {
        "Low": _actor(0.0, cap=49.0, sal=100.0),
        "Mid": _actor(50.0, cap=2.0, sal=100.0),
        "High": _actor(100.0, cap=49.0, sal=100.0),
    }
    end = {
        "Low": _actor(50.0, cap=49.0, sal=100.0),
        "Mid": _actor(50.0, cap=2.0, sal=100.0),
        "High": _actor(50.0, cap=49.0, sal=100.0),
    }
    pivot = model._median_pivot(start, end)
    assert pivot["position"] == 50.0
    assert pivot["slack_share"] == pytest.approx(0.5)
    assert {
        "actor": "High",
        "parameter": "capability",
        "value": 54.0,
        "start_median": 100.0,
        "end_median": 50.0,
    } in pivot["flips"]


def test_knife_edge_median_is_a_caution_not_degeneracy() -> None:
    model = BDMModel(status_quo_probability=0.7)
    model.add_actor("Low", position=0, capability=49, salience=100)
    model.add_actor("Mid", position=50, capability=2, salience=100)
    model.add_actor("High", position=100, capability=49, salience=100)
    with pytest.warns(UserWarning, match="KNIFE_EDGE_MEDIAN"):
        results = model.run(num_rounds=0)
    (caution,) = [c for c in results["cautions"] if c.startswith("KNIFE_EDGE")]
    assert "Low capability to 54" in caution
    assert "moves it at the final positions" in caution
    assert "Run a scenario at that value" in caution
    assert " gives " not in caution  # flips are static; no settled outcome
    assert results["degeneracy_warnings"] == []


def test_knife_edge_caution_says_when_only_the_starting_median_moves() -> None:
    # The final positions have slack, so no flip moves the final median;
    # the caution must not claim the forecast is the one on the edge.
    model = _two_actor_model()
    start = {
        "Low": _actor(0.0, cap=49.0, sal=100.0),
        "Mid": _actor(50.0, cap=2.0, sal=100.0),
        "High": _actor(100.0, cap=49.0, sal=100.0),
    }
    end = {name: {**actor, "pos": 50.0} for name, actor in start.items()}
    pivot = model._median_pivot(start, cast(Any, end))
    assert pivot["flips"]
    assert all(flip["end_median"] == 50.0 for flip in pivot["flips"])
    stable = cast(Any, {"stable": True})
    (caution,) = model._cautions(
        50.0, 50.0, stable, pivot, cast(Any, {"sensitive": False})
    )
    assert caution.startswith("KNIFE_EDGE_MEDIAN: no 5-point change")
    assert "final median 50" in caution
    assert "move the starting median 50" in caution
    assert "Low capability to 54 (to 0)" in caution
    assert "Run a scenario at that value" in caution


def test_export_carries_stability_pivot_and_cautions_per_scenario() -> None:
    model = _active_crisis_model(q=0.5)
    model.create_scenario("Shift", changes={next(iter(model.actors)): {"salience": 90}})
    exported = json.loads(model.export_model(model.run_all_scenarios(num_rounds=3)))
    for section in [exported, *exported["scenarios"].values()]:
        assert section["median_stability"]["extra_rounds"] == 3
        assert isinstance(section["median_pivot"]["slack_share"], float)
        assert isinstance(section["cautions"], list)


def _oscillation_model() -> BDMModel:
    """7-actor Q=1 configuration that converges in round 5 then moves again.

    Reproducer captured from a random search probe; see
    the post-convergence oscillation row of the methodology.md section 7
    failure-mode table. At Q = 1 the no-challenge utilities are multiplied
    by zero, so changes to them can't retire the fixture (the Q = 0.7 one
    used through 0.9.1 stopped oscillating when they followed BDM).
    """
    with pytest.warns(UserWarning, match="Endpoint status_quo_probability"):
        model = BDMModel(status_quo_probability=1.0, convergence_epsilon=1e-3)
    for name, pos, cap, sal in [
        ("A0", 25.0, 27.0, 7.0),
        ("A1", 16.0, 23.0, 68.0),
        ("A2", 34.0, 17.0, 68.0),
        ("A3", 14.0, 46.0, 11.0),
        ("A4", 60.0, 12.0, 69.0),
        ("A5", 11.0, 85.0, 88.0),
        ("A6", 26.0, 48.0, 76.0),
    ]:
        model.add_actor(name, position=pos, capability=cap, salience=sal)
    return model


def test_post_convergence_oscillation_emits_warning() -> None:
    model = _oscillation_model()
    with pytest.warns(UserWarning, match="POST_CONVERGENCE_OSCILLATION"):
        results = model.run(num_rounds=15)
    assert any(
        "POST_CONVERGENCE_OSCILLATION" in w for w in results["degeneracy_warnings"]
    )


def test_convergence_round_is_none_when_run_oscillates() -> None:
    """convergence_round requires a contiguous tail of converged rounds.

    The fixture run converges by round 5 but a later round re-moves, so
    no contiguous tail exists and convergence_round must be None.
    """
    model = _oscillation_model()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        results = model.run(num_rounds=15)
    assert results["convergence_round"] is None
    assert results["converged"] is False
    assert results["ever_moved"] is True


def test_offer_classification_boundaries() -> None:
    model = _two_actor_model()
    alpha_pos = model.actors["Alpha"]["pos"]
    beta_pos = model.actors["Beta"]["pos"]

    conflict = model._classify_offer(
        alpha_pos, beta_pos, "Alpha", "Beta", challenger_eu=5.0, target_eu=3.0
    )
    assert conflict["offer_type"] == "conflict"
    # Deterministic full move: target adopts challenger's position.
    assert conflict["proposed_pos"] == pytest.approx(alpha_pos)

    compromise = model._classify_offer(
        alpha_pos, beta_pos, "Alpha", "Beta", challenger_eu=6.0, target_eu=-2.0
    )
    assert compromise["offer_type"] == "compromise"

    capitulation = model._classify_offer(
        alpha_pos, beta_pos, "Alpha", "Beta", challenger_eu=2.0, target_eu=-6.0
    )
    assert capitulation["offer_type"] == "capitulation"

    stalemate = model._classify_offer(
        alpha_pos, beta_pos, "Alpha", "Beta", challenger_eu=-1.0, target_eu=-2.0
    )
    assert stalemate["offer_type"] == "stalemate"
    assert stalemate["proposed_pos"] == beta_pos


def test_co_located_pairs_classify_as_stalemate() -> None:
    # EU_ij and EU_ji are equal in exact arithmetic when positions match, so
    # ulp-level noise in either direction must not manufacture an offer.
    model = _two_actor_model()
    pos = 42.0
    eu = 0.0718713246600181
    for challenger_eu, target_eu in [
        (eu, eu),
        (math.nextafter(eu, 1.0), eu),
        (eu, math.nextafter(eu, 1.0)),
        (6.0, -2.0),
        (2.0, -6.0),
    ]:
        offer = model._classify_offer(
            pos, pos, "Alpha", "Beta", challenger_eu, target_eu
        )
        assert offer["offer_type"] == "stalemate"
        assert offer["shift"] == 0.0


def test_equal_eus_at_distinct_positions_is_stalemate() -> None:
    # Conflict requires challenger_eu strictly greater than target_eu.
    model = _two_actor_model()
    offer = model._classify_offer(80.0, 20.0, "Alpha", "Beta", 0.5, 0.5)
    assert offer["offer_type"] == "stalemate"


def test_positions_a_billionth_of_the_range_apart_are_co_located() -> None:
    # Compromise arithmetic can leave a target a few billionths of a point
    # from its challenger. Through 0.7.1 co-location was an absolute 1e-12,
    # so this pair made a 3e-9 "conflict" that, as the least movement in the
    # top category, beat every real offer to the target.
    model = _two_actor_model()
    offer = model._classify_offer(
        0.0, 3.4185889879545864e-09, "Alpha", "Beta", 6.454e-06, 2.003e-06
    )
    assert offer["offer_type"] == "stalemate"


def test_eus_equal_up_to_noise_classify_as_equal() -> None:
    # Mirror-image pairs have EU_ij == EU_ji in exact arithmetic; noise of an
    # ulp must not turn the stalemate into a conflict, or the capitulation
    # (challenger EU equal to the target's loss) into a compromise.
    model = _two_actor_model()
    eu = 0.1015166878546182
    above = math.nextafter(eu, 1.0)
    assert (
        model._classify_offer(80.0, 20.0, "Alpha", "Beta", above, eu)["offer_type"]
        == "stalemate"
    )
    assert (
        model._classify_offer(80.0, 20.0, "Alpha", "Beta", above, -eu)["offer_type"]
        == "capitulation"
    )


def test_small_real_eus_still_classify() -> None:
    # EUs shrink with distance, so actors about to converge have EUs near
    # 1e-9. Those are real, not noise, and must classify as usual.
    model = _two_actor_model()
    conflict = model._classify_offer(50.0, 50.000001, "Alpha", "Beta", 1.3e-9, 7.4e-10)
    assert conflict["offer_type"] == "conflict"
    compromise = model._classify_offer(
        50.0, 50.000001, "Alpha", "Beta", 1.03e-9, -9.57e-10
    )
    assert compromise["offer_type"] == "compromise"


def _orders_model(
    spec: list[tuple[str, float, float, float]], order: tuple[int, ...], q: float
) -> BDMModel:
    model = BDMModel(status_quo_probability=q, q_rationale="Order-invariance fixture")
    for index in order:
        name, position, capability, salience = spec[index]
        model.add_actor(name, position, capability, salience)
    return model


def test_co_located_actors_cannot_create_phantom_conflicts() -> None:
    # Two pairs share positions. Before the co-location guard, ulp noise
    # produced accepted 75 -> 75 "conflicts" that pinned A1 and blocked real
    # moves; the forecast was 0.0 or 19.359 depending on insertion order.
    # The EU tie tolerance now stops them too, so either guard alone
    # suffices: with both off, 48 zero-shift conflicts get through across
    # the 24 orders and the forecast is 33.778.
    spec = [
        ("A0", 0.0, 22.0, 54.0),
        ("A1", 75.0, 35.0, 29.0),
        ("A2", 0.0, 46.0, 11.0),
        ("A3", 75.0, 59.0, 6.0),
    ]
    runs = [
        _orders_model(spec, order, q=0.9).run(num_rounds=6)
        for order in itertools.permutations(range(len(spec)))
    ]
    for result in runs:
        assert result["median_positions"] == runs[0]["median_positions"]
        assert result["position_history"] == runs[0]["position_history"]
        for round_result in result["rounds"]:
            for offer in round_result["accepted_offers"]:
                assert offer["shift"] != 0.0
    assert runs[0]["final_median_position"] == pytest.approx(43.95, abs=1e-3)


def test_condorcet_margin_noise_cannot_override_lower_position_tiebreak() -> None:
    # No co-location at the start; later rounds hit head-to-head vote ties
    # whose margins are equal in exact arithmetic. Compared exactly
    # (SHARE_TIE_TOLERANCE = 0), insertion order gives five different median
    # paths here, ending at 59.632 or 60.0. At Q = 1, so the no-challenge
    # utilities can't retire the fixture: the Q = 0.5 one used through 0.9.1
    # stopped meeting such ties when they followed BDM.
    spec = [
        ("A0", 10.0, 20.0, 20.0),
        ("A1", 40.0, 70.0, 60.0),
        ("A2", 60.0, 80.0, 80.0),
        ("A3", 70.0, 90.0, 20.0),
    ]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        medians = {
            tuple(
                _orders_model(spec, order, q=1.0).run(num_rounds=8)["median_positions"]
            )
            for order in itertools.permutations(range(len(spec)))
        }
    assert len(medians) == 1
    assert next(iter(medians))[-1] == pytest.approx(59.632)


def test_compromise_and_capitulation_movement_formulas() -> None:
    model = _two_actor_model()
    alpha_pos = model.actors["Alpha"]["pos"]
    beta_pos = model.actors["Beta"]["pos"]

    compromise = model._classify_offer(
        alpha_pos, beta_pos, "Alpha", "Beta", challenger_eu=6.0, target_eu=-2.0
    )
    # Scholz et al. (2011) eq. (35): concession = abs(target_eu) / challenger_eu
    concession = 2.0 / 6.0
    expected = beta_pos + (alpha_pos - beta_pos) * concession
    assert compromise["offer_type"] == "compromise"
    assert compromise["proposed_pos"] == pytest.approx(expected)

    capitulation = model._classify_offer(
        alpha_pos, beta_pos, "Alpha", "Beta", challenger_eu=2.0, target_eu=-6.0
    )
    assert capitulation["offer_type"] == "capitulation"
    assert capitulation["proposed_pos"] == alpha_pos
    assert model.issue_min <= capitulation["proposed_pos"] <= model.issue_max


def test_offer_selection_tie_breakers() -> None:
    model = BDMModel(status_quo_probability=0.7)
    model.add_actor("Alpha", position=0, capability=10, salience=100)
    model.add_actor("Beta", position=100, capability=10, salience=100)
    model.add_actor("Gamma", position=25, capability=10, salience=100)
    model.add_actor("Target", position=50, capability=10, salience=100)

    # Category priority dominates EU: a conflict offer with EU=1 beats a
    # compromise offer with EU=100 regardless of magnitude.
    _, accepted, _ = model._select_moves(
        model.actors,
        [
            _offer(
                "Alpha", offer_type="compromise", challenger_eu=100, proposed_pos=10
            ),
            _offer("Beta", offer_type="conflict", challenger_eu=1, proposed_pos=100),
        ],
    )
    assert accepted[0]["challenger"] == "Beta"

    # Within the CONFLICT category, least target movement wins.
    _, accepted, _ = model._select_moves(
        model.actors,
        [
            _offer("Alpha", offer_type="conflict", challenger_eu=10, proposed_pos=0),
            _offer("Beta", offer_type="conflict", challenger_eu=10, proposed_pos=60),
        ],
    )
    # Target at 50: |50-60|=10 < |50-0|=50, so Beta wins.
    assert accepted[0]["challenger"] == "Beta"

    # Within the COMPROMISE category, Scholz's weighted-center sort decides:
    # min over offers of (|target_eu|*x_target + |challenger_eu|*x_challenger)
    # / (|target_eu| + |challenger_eu|). Alpha at pos=0 with EU=4 and
    # target_eu=-1: center = (1*50 + 4*0)/5 = 10. Beta at pos=100 with EU=5
    # and target_eu=-1: center = (1*50 + 5*100)/6 = 91.7. Alpha's center is
    # smaller, so Alpha wins -- even though its EU is lower and the move
    # (50 -> 45) is smaller for Beta. This is Scholz's "bizarre"
    # compromise rule per jmckib's comments.
    _, accepted, _ = model._select_moves(
        model.actors,
        [
            _offer("Alpha", offer_type="compromise", challenger_eu=4, proposed_pos=45),
            _offer("Beta", offer_type="compromise", challenger_eu=5, proposed_pos=40),
        ],
    )
    assert accepted[0]["challenger"] == "Alpha"

    # COMPROMISE tie-break by actor name when the weighted-center is
    # numerically equal. Construct two challengers at the same position so
    # the weighted-center matches identically.
    model_b = BDMModel(status_quo_probability=0.7)
    model_b.add_actor("Alpha", position=0, capability=10, salience=100)
    model_b.add_actor("Beta", position=0, capability=10, salience=100)
    model_b.add_actor("Target", position=50, capability=10, salience=100)
    _, accepted, _ = model_b._select_moves(
        model_b.actors,
        [
            _offer("Alpha", offer_type="compromise", challenger_eu=5, proposed_pos=10),
            _offer("Beta", offer_type="compromise", challenger_eu=5, proposed_pos=10),
        ],
    )
    assert accepted[0]["challenger"] == "Alpha"


def _tie_break_model() -> BDMModel:
    model = BDMModel(status_quo_probability=0.7)
    for name, position in (("Alpha", 30), ("Beta", 70), ("Gamma", 45), ("Target", 50)):
        model.add_actor(name, position=position, capability=10, salience=100)
    return model


@pytest.mark.parametrize("offer_type", ["conflict", "capitulation"])
def test_conflict_and_capitulation_tie_breaks(offer_type: str) -> None:
    """Least movement, then the higher challenger EU, then the actor name.

    Target sits at 50. Alpha (30) and Beta (70) are equally far from it, so
    their offers tie on movement; Gamma (45) is nearer than either.
    """
    model = _tie_break_model()

    def winner(*offers: Offer) -> Offer:
        new_actors, accepted, _ = model._select_moves(model.actors, list(offers))
        (selected,) = accepted
        assert new_actors["Target"]["pos"] == selected["proposed_pos"]
        return selected

    alpha_low = _offer("Alpha", offer_type=offer_type, challenger_eu=1, proposed_pos=30)
    beta_high = _offer("Beta", offer_type=offer_type, challenger_eu=9, proposed_pos=70)
    beta_low = _offer("Beta", offer_type=offer_type, challenger_eu=1, proposed_pos=70)
    gamma_low = _offer("Gamma", offer_type=offer_type, challenger_eu=1, proposed_pos=45)

    assert winner(gamma_low, beta_high)["challenger"] == "Gamma"
    assert winner(alpha_low, beta_high)["challenger"] == "Beta"
    assert winner(beta_low, alpha_low)["challenger"] == "Alpha"


def test_compromise_outranks_capitulation() -> None:
    model = _tie_break_model()
    _, accepted, _ = model._select_moves(
        model.actors,
        [
            _offer(
                "Gamma", offer_type="capitulation", challenger_eu=9, proposed_pos=45
            ),
            _offer("Beta", offer_type="compromise", challenger_eu=1, proposed_pos=60),
        ],
    )
    assert [(offer["challenger"], offer["offer_type"]) for offer in accepted] == [
        ("Beta", "compromise")
    ]


def test_stationary_run_with_zero_epsilon_converges_in_round_one() -> None:
    """Epsilon 0 reaches the boundary: a zero shift converges and is no move."""
    model = BDMModel(status_quo_probability=0.5, convergence_epsilon=0.0)
    for name in ("A", "B", "C"):
        model.add_actor(name, position=50, capability=40, salience=60)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        results = model.run(num_rounds=3)
    assert [r["max_shift"] for r in results["rounds"]] == [0.0, 0.0, 0.0]
    assert results["converged"] is True
    assert results["ever_moved"] is False
    assert results["convergence_round"] == 1


def test_ever_moved_agrees_with_converged_below_recorded_precision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A shift that rounds to 0.0 in the record still counts as a move."""
    model = BDMModel(status_quo_probability=0.5, convergence_epsilon=0.0)
    for name in ("A", "B", "C"):
        model.add_actor(name, position=50, capability=40, salience=60)
    select_moves = model._select_moves

    def tiny_shift(
        actors: dict[str, ActorData], offers: list[Offer]
    ) -> tuple[dict[str, ActorData], list[Offer], float]:
        new_actors, accepted, _ = select_moves(actors, offers)
        return new_actors, accepted, 1e-7

    monkeypatch.setattr(model, "_select_moves", tiny_shift)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        results = model.run(num_rounds=1)
    assert results["rounds"][0]["max_shift"] == 0.0
    assert results["converged"] is False
    assert results["ever_moved"] is True


@pytest.mark.parametrize(
    ("pos", "cap", "sal", "message"),
    [
        (101.0, 50.0, 50.0, "Position for 'Alpha'"),
        (-1.0, 50.0, 50.0, "Position for 'Alpha'"),
        (math.nan, 50.0, 50.0, "Position for 'Alpha'"),
        (50.0, 150.0, 50.0, "Capability for 'Alpha'"),
        (50.0, -0.5, 50.0, "Capability for 'Alpha'"),
        (50.0, 50.0, 100.5, "Salience for 'Alpha'"),
        (50.0, 50.0, -1.0, "Salience for 'Alpha'"),
    ],
)
def test_run_rejects_out_of_range_actors_override(
    pos: float, cap: float, sal: float, message: str
) -> None:
    """run(actors_override=...) bypasses add_actor, so run checks the ranges."""
    model = _two_actor_model()
    override = {"Alpha": _actor(pos, cap, sal), "Beta": _actor(20.0)}
    with pytest.raises(ValueError, match=message):
        model.run(num_rounds=1, actors_override=override)


def test_scholz_2011_emissions_trajectory() -> None:
    """Paper-oracle test against Scholz, Calbert & Smith (2011) Table 2.

    The published Q=1.0 trajectory for the EEC-9 medium-auto emissions case:
        median: 8.4, 9.9, 9.9, 9.9, 9.9, 7.4, 8.8, 9.6   (rounds 1-8)
        mean:   7.4, 7.5, 7.6, 7.3, 7.3, 7.4, 7.5, 7.6

    Engine produces (after porting jmckib's interpretation):
        median: 8.43, 9.62, 9.96, 9.96, 9.96, 7.52, 8.87, 9.70
        mean:   7.46, 7.55, 7.59, 7.36, 7.35, 7.42, 7.51, 7.58

    All 8 medians match within abs=0.4 and all 8 means within abs=0.2. This
    reproduces both the early ascent to ~9.9 and the round-6 collapse to
    ~7.4, including the recovery in rounds 7-8. The worst miss is round 2
    (9.62 against 9.9): the engine reaches the 9.9 plateau one round late.

    Belgium's round-1 position lands at 8.43 (paper round-1 median: 8.4).
    Belgium accepts France's compromise in every round but round 4, where
    Germany's compromise sends it to 4.82. jmckib's comments call that move
    Belgium-Netherlands; the Netherlands and Germany both sit at 4.0, and
    the engine's challenger is Germany. The median follows in round 6, the
    dynamic Scholz documents as "in general the results do not stabilise"
    (paper section 8).

    The reproduction relies on four interpretive choices documented in
    skill/references/methodology.md Section 5 (Ambiguity Ledger):
      * Alliance probability uses jmckib's global-triple-sum denominator
        (not the paper's literal eq. 31 net-sum, which yields P > 1).
      * CONFLICT movement is deterministic-full (target adopts challenger's
        position) rather than the lottery expected value.
      * Offer selection is category-first with Scholz's "bizarre"
        weighted-center compromise sort key.
      * Offer classification uses the receiver's (target's) risk for both
        EUs (deviates from the paper's eq. 25a/25b pairwise risk).
    """
    model = _emissions_model()
    results = model.run(num_rounds=8)
    medians = results["median_positions"][1:]  # drop initial (round 0)
    means = results["weighted_means"][1:]

    # Scholz Table 2 published trajectory.
    paper_medians = [8.4, 9.9, 9.9, 9.9, 9.9, 7.4, 8.8, 9.6]
    paper_means = [7.4, 7.5, 7.6, 7.3, 7.3, 7.4, 7.5, 7.6]

    for r in range(8):
        assert medians[r] == pytest.approx(paper_medians[r], abs=0.4), (
            f"median diverges at round {r + 1}: engine={medians[r]:.3f}, "
            f"paper={paper_medians[r]}"
        )
        assert means[r] == pytest.approx(paper_means[r], abs=0.2), (
            f"mean diverges at round {r + 1}: engine={means[r]:.3f}, "
            f"paper={paper_means[r]}"
        )

    # Belgium's individual round-1 position should land near the paper's
    # round-1 median of 8.4 (Belgium is the moving piece in round 1).
    belgium_round1 = results["position_history"]["Belgium"][1]
    assert belgium_round1 == pytest.approx(8.4, abs=0.1)

    # Who moves Belgium each round: France's compromise, except Germany's in
    # round 4, which drops Belgium to 4.82 two rounds before the median falls.
    belgium_offers = [
        [
            (offer["challenger"], offer["offer_type"])
            for offer in round_result["accepted_offers"]
            if offer["target"] == "Belgium"
        ]
        for round_result in results["rounds"]
    ]
    challengers = ["France"] * 3 + ["Germany"] + ["France"] * 4
    assert belgium_offers == [[(name, "compromise")] for name in challengers]
    assert results["position_history"]["Belgium"][4] == pytest.approx(4.82, abs=0.01)

    # Round-6 collapse: median drops sharply from the high-9s plateau.
    # Verify the collapse happens at round 6 and recovery follows.
    assert medians[5] < 8.0, "Round-6 collapse missing"
    assert medians[6] > medians[5], "Round-7 recovery missing"
    assert medians[7] > medians[6], "Round-8 continued recovery missing"


def _mirrored_emissions_medians(q: float) -> list[float]:
    """EEC-9 run mirrored onto its own 4-10 scale, mapped back (x -> 14 - x)."""
    base = _emissions_model(q=q)
    if q in {0.0, 1.0}:
        with pytest.warns(UserWarning, match="Endpoint status_quo_probability"):
            mirrored = BDMModel(
                status_quo_probability=q,
                q_rationale="EEC-9 mirrored",
                issue_min=4.0,
                issue_max=10.0,
            )
    else:
        mirrored = BDMModel(
            status_quo_probability=q,
            q_rationale="EEC-9 mirrored",
            issue_min=4.0,
            issue_max=10.0,
        )
    for name, data in base.actors.items():
        mirrored.add_actor(
            name,
            position=14.0 - data["pos"],
            capability=data["cap"],
            salience=data["sal"],
        )
    return [14.0 - m for m in mirrored.run(num_rounds=8)["median_positions"]]


def test_eec9_mirrored_misses_the_round_6_collapse() -> None:
    """The weighted-center compromise sort is not mirror-symmetric (methodology
    Section 5, "Offer selection"), and EEC-9 shows it at Q = 1: mirrored, the
    run matches through round 3, but Belgium takes France's compromise in
    round 4 instead of Germany's, so the median holds at 10 through round 7
    and ends at about 8.2 against the paper's 9.6. At Q = 0.5 the two part
    from round 1: the original cycles between 7 and 9.532, while the mirrored
    run reaches 10 in round 2 and holds there from round 4. (Under Scholz's
    sum form, which engines before 0.10.0 used, the Q = 0.5 runs matched.)"""
    original = _emissions_model().run(num_rounds=8)["median_positions"]
    mirrored = _mirrored_emissions_medians(1.0)
    assert mirrored[:4] == pytest.approx(original[:4], abs=1e-9)
    assert original[6] < 8.0
    assert mirrored[4:8] == pytest.approx([10.0] * 4, abs=1e-9)
    assert mirrored[8] == pytest.approx(8.21, abs=0.01)

    at_half = _emissions_model(q=0.5).run(num_rounds=8)["median_positions"]
    assert at_half == pytest.approx([7.0, 9.532] * 4 + [7.0], abs=1e-9)
    assert _mirrored_emissions_medians(0.5) == pytest.approx(
        [7.0, 7.0, 10.0, 7.0, 10.0, 10.0, 10.0, 10.0, 10.0], abs=1e-9
    )


def test_status_quo_probability_sensitivity_changes_results() -> None:
    # Q affects EU magnitudes regardless of whether the median trajectory
    # itself changes. EEC-9 collapses both Q values to the same final
    # median, but the weighted-mean trajectories and EU magnitudes diverge.
    q1 = _emissions_model(q=1.0).run(num_rounds=3)
    q05 = _emissions_model(q=0.5).run(num_rounds=3)
    assert q1["weighted_means"] != q05["weighted_means"]
    eu_q1 = q1["rounds"][0]["expected_utilities"]["France"]["Belgium"]
    eu_q05 = q05["rounds"][0]["expected_utilities"]["France"]["Belgium"]
    assert eu_q1["expected_utility"] != pytest.approx(eu_q05["expected_utility"])


def test_run_q_sensitivity_is_ordered_and_exported() -> None:
    model = _active_crisis_model(q=0.5)
    sensitivity = model.run_q_sensitivity(num_rounds=2, deltas=(0.2, -0.2, 0.0))
    assert [row["q"] for row in sensitivity] == [0.3, 0.7]
    assert all("median_positions" in row for row in sensitivity)
    assert model.status_quo_probability == 0.5

    exported = json.loads(model.export_model(model.run_all_scenarios(num_rounds=2)))
    assert exported["q_sensitivity"] == sensitivity


def test_q_sensitivity_rows_carry_each_runs_diagnostics() -> None:
    # A neighbor feeds the forecast range, so it must say when its own run is
    # degenerate or unsettled; the row's fields are that run's own.
    model = _active_crisis_model(q=0.5)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        sensitivity = model.run_q_sensitivity(num_rounds=3)
        for row in sensitivity:
            direct = _active_crisis_model(q=row["q"]).run(num_rounds=3)
            assert row["degeneracy_warnings"] == direct["degeneracy_warnings"]
            assert row["cautions"] == direct["cautions"]
            assert row["median_stability"] == direct["median_stability"]
            assert row["polarization_index"] == direct["polarization_index"]


def test_run_q_sensitivity_clamps_dedupes_and_restores_q() -> None:
    model = _active_crisis_model(q=0.95)
    sensitivity = model.run_q_sensitivity(
        num_rounds=1,
        deltas=(0.2, 0.05, -0.2),
    )

    assert [row["q"] for row in sensitivity] == [0.75, 1.0]
    assert model.status_quo_probability == 0.95


def test_print_trajectory_outputs_round_table(
    capsys: pytest.CaptureFixture[str],
) -> None:
    model = _two_actor_model()
    result = model.run(num_rounds=1)
    model.print_trajectory(result)
    output = capsys.readouterr().out
    assert "Round" in output
    assert "Alpha" in output
    assert "Beta" in output


def test_polarization_index_is_continuous_final_spread() -> None:
    model = _two_actor_model()
    result = model.run(num_rounds=0)
    assert 0.0 <= result["polarization_index"] <= 1.0
    assert result["polarization_index"] == pytest.approx(0.594, abs=0.001)


def test_run_is_deterministic_and_non_mutating() -> None:
    model = _two_actor_model()
    original_alpha_pos = model.actors["Alpha"]["pos"]
    r1 = model.run(num_rounds=2)
    r2 = model.run(num_rounds=2)
    assert r1["final_median_position"] == r2["final_median_position"]
    assert r1["position_history"] == r2["position_history"]
    assert model.actors["Alpha"]["pos"] == original_alpha_pos


def test_scenario_does_not_mutate_baseline_actors() -> None:
    model = _two_actor_model()
    model.create_scenario(
        "Shift Beta",
        changes={"Beta": {"position": 40}},
        description="Beta moderates",
    )
    scenario = model.run_scenario(model.scenarios["Shift Beta"], num_rounds=2)
    assert model.actors["Beta"]["pos"] == 20
    assert scenario["scenario_changes"]["Beta"]["position"] == 40


def test_export_model_schema() -> None:
    model = _two_actor_model()
    all_results = model.run_all_scenarios(num_rounds=2)
    exported = json.loads(model.export_model(all_results))
    assert set(exported.keys()) == {
        "methodology",
        "generated_at",
        "engine_version",
        "run_config",
        "actors",
        "position_history",
        "median_positions",
        "weighted_means",
        "rounds",
        "converged",
        "ever_moved",
        "convergence_round",
        "polarization_index",
        "degeneracy_warnings",
        "median_stability",
        "median_pivot",
        "tie_rule_check",
        "cautions",
        "scenarios",
        "input_fingerprint",
    }
    assert exported["methodology"] == "scholz_2011_bdm_reconstruction"
    assert exported["run_config"]["status_quo_probability"] == 0.7
    assert exported["run_config"]["q_rationale"] == "Unit-test baseline"
    assert len(exported["actors"]) == 2
    assert isinstance(exported["ever_moved"], bool)
    assert "convergence_round" in exported
    assert "polarization_index" in exported
    assert "baseline" in exported["scenarios"]
    assert "prediction" in exported["scenarios"]["baseline"]
    assert "ever_moved" in exported["scenarios"]["baseline"]
    assert "convergence_round" in exported["scenarios"]["baseline"]
    assert exported["scenarios"]["baseline"]["changes"] == {}
    assert (
        exported["scenarios"]["baseline"]["median_positions"]
        == exported["median_positions"]
    )


def test_export_model_generated_at_is_iso8601_utc() -> None:
    from datetime import UTC, datetime, timedelta

    model = _two_actor_model()
    exported = json.loads(model.export_model(model.run_all_scenarios(num_rounds=2)))

    generated_at = exported["generated_at"]
    assert isinstance(generated_at, str)
    parsed = datetime.fromisoformat(generated_at)
    assert parsed.tzinfo is not None, "generated_at must include tz offset"
    assert parsed.utcoffset() == timedelta(0), (
        f"generated_at must be UTC, got offset {parsed.utcoffset()}"
    )
    assert parsed.microsecond == 0, "generated_at must use seconds precision"
    # Sanity: timestamp should be within seconds of "now".
    now = datetime.now(UTC).replace(microsecond=0)
    assert abs((now - parsed).total_seconds()) < 5


def test_export_model_includes_non_baseline_scenario_diagnostics() -> None:
    model = _two_actor_model()
    model.create_scenario(
        "Beta Moderates",
        changes={"Beta": {"position": 40}},
        description="Beta moves closer to the center",
    )
    exported = json.loads(model.export_model(model.run_all_scenarios(num_rounds=2)))
    scenario = exported["scenarios"]["Beta Moderates"]

    assert scenario["title"] == "Beta Moderates"
    assert scenario["description"] == "Beta moves closer to the center"
    assert isinstance(scenario["converged"], bool)
    assert isinstance(scenario["ever_moved"], bool)
    assert "convergence_round" in scenario
    assert 0.0 <= scenario["polarization_index"] <= 1.0
    assert isinstance(scenario["degeneracy_warnings"], list)
    assert scenario["changes"] == {"Beta": {"position": 40.0}}
    assert len(scenario["median_positions"]) == 3
    assert scenario["median_positions"][-1] == scenario["median"]


def _two_actor_with_scenario() -> BDMModel:
    model = _two_actor_model()
    model.create_scenario("Beta Moderates", changes={"Beta": {"position": 40}})
    return model


def _emissions_with_scenario() -> BDMModel:
    model = _emissions_model(q=0.5)
    model.create_scenario("UK Disengages", changes={"UK": {"salience": 30}})
    return model


RUN_DIAGNOSTIC_FIELDS = (
    "converged",
    "ever_moved",
    "convergence_round",
    "polarization_index",
    "degeneracy_warnings",
    "median_stability",
    "median_pivot",
    "cautions",
)


@pytest.mark.parametrize(
    ("build", "moves"),
    [(_two_actor_with_scenario, False), (_emissions_with_scenario, True)],
    ids=["two-actor-static", "eec9-q0.5-moving"],
)
def test_export_values_match_the_run(
    build: Callable[[], BDMModel], *, moves: bool
) -> None:
    """Every exported value is the run's own, not just a key that exists.

    The fixtures differ on every flag: the two-actor model never moves and
    converges at once, while EEC-9 at Q=0.5 is still moving after three
    rounds with its median (9.532) far from its mean (about 7.3) and from
    where it started (7). So hardcoding a flag, exporting the starting
    positions, or exporting the weighted mean as the prediction fails at
    least one of them.
    """
    model = build()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        results = model.run_all_scenarios(num_rounds=3)
    exported = json.loads(model.export_model(results))

    def round_trip(value: object) -> object:
        return json.loads(json.dumps(value))

    baseline = cast("dict[str, Any]", results["baseline"])
    assert baseline["ever_moved"] is moves
    assert baseline["converged"] is not moves
    if moves:
        assert baseline["final_median_position"] != pytest.approx(
            baseline["final_weighted_mean"], abs=1.0
        )

    for field in (
        "run_config",
        "position_history",
        "median_positions",
        "weighted_means",
        "rounds",
        *RUN_DIAGNOSTIC_FIELDS,
    ):
        assert exported[field] == round_trip(baseline[field]), field
    assert exported["actors"] == [
        {
            "name": name,
            "pos": data["pos"],
            "cap": data["cap"],
            "sal": data["sal"],
            "color": data["color"],
            "rationale": data["rationale"],
        }
        for name, data in model.actors.items()
    ]

    assert set(exported["scenarios"]) == set(results)
    for key, run in results.items():
        result = cast("dict[str, Any]", run)
        scenario = exported["scenarios"][key]
        final = result["final_median_position"]
        assert scenario["prediction"] == final, key
        assert scenario["median"] == final, key
        assert scenario["median_positions"] == result["median_positions"], key
        assert scenario["mean"] == result["final_weighted_mean"], key
        assert scenario["actors"] == {
            name: round(data["pos"], 3) for name, data in result["final_actors"].items()
        }, key
        for field in RUN_DIAGNOSTIC_FIELDS:
            assert scenario[field] == round_trip(result[field]), (key, field)
    if moves:
        start = {actor["name"]: actor["pos"] for actor in exported["actors"]}
        assert exported["scenarios"]["baseline"]["actors"] != start


def test_create_scenario_accepts_valid_changes() -> None:
    model = _two_actor_model()
    scenario = model.create_scenario(
        "Shift Beta",
        changes={"Beta": {"position": 40}},
        description="Beta moderates",
    )
    assert scenario["name"] == "Shift Beta"
    assert model.scenarios["Shift Beta"]["changes"] == {"Beta": {"position": 40}}


def test_create_scenario_rejects_unknown_actor() -> None:
    model = _two_actor_model()
    with pytest.raises(ValueError, match="unknown actor 'Ghost'"):
        model.create_scenario("Ghost shifts", changes={"Ghost": {"position": 50}})


def test_create_scenario_rejects_unknown_param() -> None:
    model = _two_actor_model()
    with pytest.raises(ValueError, match="Unknown scenario parameter 'capabilty'"):
        model.create_scenario("Typo", changes={"Beta": {"capabilty": 10}})


def test_create_scenario_rejects_non_dict_changes() -> None:
    model = _two_actor_model()
    bad_changes: Any = {"Beta": 40}
    with pytest.raises(ValueError, match="must be a dict"):
        model.create_scenario("Bad shape", changes=bad_changes)


def test_create_scenario_rejects_non_numeric_value() -> None:
    model = _two_actor_model()
    with pytest.raises(ValueError, match="must be numeric"):
        model.create_scenario("Stringy", changes={"Beta": {"position": "high"}})


def test_create_scenario_rejects_nan_value() -> None:
    model = _two_actor_model()
    with pytest.raises(ValueError, match="must be finite"):
        model.create_scenario("NaN", changes={"Beta": {"position": float("nan")}})
    with pytest.raises(ValueError, match="must be finite"):
        model.create_scenario("Inf", changes={"Beta": {"capability": float("inf")}})


def test_create_scenario_rejects_out_of_range_capability() -> None:
    model = _two_actor_model()
    with pytest.raises(ValueError, match="between 0 and 100"):
        model.create_scenario("Overpower", changes={"Beta": {"capability": 150}})


def test_create_scenario_rejects_out_of_range_position_custom_bounds() -> None:
    model = BDMModel(
        status_quo_probability=0.5,
        q_rationale="custom-bounds test",
        issue_min=-50.0,
        issue_max=50.0,
    )
    model.add_actor("Alpha", position=0, capability=50, salience=50)
    model.add_actor("Beta", position=10, capability=50, salience=50)
    with pytest.raises(ValueError, match="between -50 and 50"):
        model.create_scenario("Off scale", changes={"Beta": {"position": 200}})


def test_create_scenario_rejects_empty_name() -> None:
    model = _two_actor_model()
    with pytest.raises(ValueError, match="name must not be empty"):
        model.create_scenario("   ", changes={"Beta": {"position": 40}})


def test_add_actor_rejects_duplicate_name() -> None:
    model = _two_actor_model()
    with pytest.raises(ValueError, match="'Alpha' already exists"):
        model.add_actor("Alpha", position=10, capability=10, salience=10)
    assert model.actors["Alpha"]["pos"] == 80


@pytest.mark.parametrize("name", [" Gamma", "Gamma ", "Gamma\n"])
def test_actor_and_scenario_names_reject_surrounding_whitespace(name: str) -> None:
    model = _two_actor_model()
    with pytest.raises(ValueError, match="leading or trailing whitespace"):
        model.add_actor(name, position=50, capability=50, salience=50)
    with pytest.raises(ValueError, match="leading or trailing whitespace"):
        model.create_scenario(name, changes={"Beta": {"position": 40}})


@pytest.mark.parametrize("name", ["baseline", "Baseline", "BASELINE"])
def test_create_scenario_rejects_reserved_baseline_name(name: str) -> None:
    model = _two_actor_model()
    with pytest.raises(ValueError, match="reserved"):
        model.create_scenario(name, changes={"Beta": {"position": 40}})
    assert model.scenarios == {}


def test_create_scenario_rejects_duplicate_name() -> None:
    model = _two_actor_model()
    model.create_scenario("Shift Beta", changes={"Beta": {"position": 40}})
    with pytest.raises(ValueError, match="'Shift Beta' already exists"):
        model.create_scenario("Shift Beta", changes={"Beta": {"position": 60}})
    assert model.scenarios["Shift Beta"]["changes"] == {"Beta": {"position": 40}}


def test_run_all_scenarios_rejects_baseline_key_set_directly() -> None:
    """A scenario put straight into the public dict must not replace the baseline."""
    model = _two_actor_model()
    model.scenarios["baseline"] = {
        "name": "baseline",
        "description": "",
        "changes": {"Beta": {"position": 40}},
    }
    with pytest.raises(ValueError, match="reserved"):
        model.run_all_scenarios(num_rounds=2)


@pytest.mark.parametrize(
    "mutate",
    [
        pytest.param(
            lambda m: m.add_actor("Gamma", position=50, capability=50, salience=50),
            id="actor-added",
        ),
        pytest.param(
            lambda m: m.actors["Alpha"].update(cap=10.0), id="capability-edited"
        ),
        pytest.param(lambda m: m.actors["Beta"].update(pos=30.0), id="position-edited"),
        pytest.param(
            lambda m: setattr(m, "status_quo_probability", 0.5), id="q-changed"
        ),
        pytest.param(
            lambda m: setattr(m, "q_rationale", "Rewritten"), id="rationale-changed"
        ),
    ],
)
def test_export_model_rejects_results_from_an_earlier_state(mutate: Any) -> None:
    model = _two_actor_model()
    all_results = model.run_all_scenarios(num_rounds=2)
    mutate(model)
    with pytest.raises(ValueError, match="does not match this model's current"):
        model.export_model(all_results)


def test_export_model_rejects_results_without_baseline() -> None:
    model = _two_actor_model()
    with pytest.raises(ValueError, match="no 'baseline' entry"):
        model.export_model({})


@pytest.mark.parametrize(
    ("mutate", "sweep_rounds"),
    [
        pytest.param(
            lambda m: m.add_actor("Gamma", position=50, capability=50, salience=50),
            2,
            id="actor-added",
        ),
        pytest.param(
            lambda m: setattr(m, "status_quo_probability", 0.5), 2, id="q-changed"
        ),
        pytest.param(lambda _model: None, 3, id="round-count-differs"),
    ],
)
def test_export_model_rejects_stale_q_sensitivity(
    mutate: Any, sweep_rounds: int
) -> None:
    model = _two_actor_model()
    model.run_q_sensitivity(num_rounds=sweep_rounds)
    mutate(model)
    all_results = model.run_all_scenarios(num_rounds=2)
    with pytest.raises(ValueError, match="Q-sensitivity sweep was computed"):
        model.export_model(all_results)


def test_export_model_keeps_q_sensitivity_when_scenarios_follow_the_sweep() -> None:
    """SKILL.md Step 6 runs the sweep first and adds scenarios afterwards."""
    model = _two_actor_model()
    model.run_q_sensitivity(num_rounds=2)
    model.create_scenario("Shift Beta", changes={"Beta": {"position": 40}})
    exported = json.loads(model.export_model(model.run_all_scenarios(num_rounds=2)))
    assert [row["q"] for row in exported["q_sensitivity"]] == [0.5, 0.9]


def test_export_model_records_the_skill_version() -> None:
    from predictioneers_game.generate_presentation import _resolve_skill_version

    model = _two_actor_model()
    exported = json.loads(model.export_model(model.run_all_scenarios(num_rounds=1)))
    assert exported["engine_version"] == _resolve_skill_version()


def _rebuild_from_export(exported: dict[str, Any]) -> BDMModel:
    config = exported["run_config"]
    model = BDMModel(
        status_quo_probability=config["status_quo_probability"],
        q_rationale=config["q_rationale"],
        issue_min=config["issue_min"],
        issue_max=config["issue_max"],
        convergence_epsilon=config["convergence_epsilon"],
    )
    for actor in exported["actors"]:
        model.add_actor(
            actor["name"],
            position=actor["pos"],
            capability=actor["cap"],
            salience=actor["sal"],
            color=actor["color"],
            rationale=actor["rationale"],
        )
    for key, scenario in exported["scenarios"].items():
        if key != "baseline":
            model.create_scenario(
                key, changes=scenario["changes"], description=scenario["description"]
            )
    return model


def test_export_holds_everything_needed_to_rerun_every_scenario() -> None:
    """The report says its model.json download reproduces the run."""
    model = BDMModel(status_quo_probability=0.6, q_rationale="Round-trip test")
    for name, pos, cap, sal in [
        ("A", 10, 80, 60),
        ("B", 35, 40, 90),
        ("C", 55, 60, 50),
        ("D", 75, 50, 70),
        ("E", 95, 70, 40),
    ]:
        model.add_actor(name, position=pos, capability=cap, salience=sal)
    model.create_scenario("B Surges", changes={"B": {"capability": 90}})
    model.create_scenario(
        "E Moderates", changes={"E": {"position": 60, "salience": 80}}
    )
    exported = json.loads(model.export_model(model.run_all_scenarios(num_rounds=8)))

    rebuilt = _rebuild_from_export(exported)
    rerun = json.loads(
        rebuilt.export_model(
            rebuilt.run_all_scenarios(num_rounds=len(exported["rounds"]))
        )
    )

    assert rerun["position_history"] == exported["position_history"]
    assert rerun["scenarios"].keys() == exported["scenarios"].keys()
    for key, scenario in exported["scenarios"].items():
        assert (
            rerun["scenarios"][key]["median_positions"] == scenario["median_positions"]
        )
        assert rerun["scenarios"][key]["actors"] == scenario["actors"]
    assert any(s["ever_moved"] for s in exported["scenarios"].values())


def test_run_scenario_validates_dict_literal() -> None:
    """run_scenario must validate even when given a hand-built ScenarioDict."""
    model = _two_actor_model()
    bad_scenario: dict = {
        "name": "Bypass",
        "description": "",
        "changes": {"Ghost": {"position": 50}},
    }
    with pytest.raises(ValueError, match="unknown actor 'Ghost'"):
        model.run_scenario(cast(Any, bad_scenario), num_rounds=2)


def test_bdmmodel_rejects_nan_q() -> None:
    with pytest.raises(ValueError, match="must be finite"):
        BDMModel(status_quo_probability=float("nan"), q_rationale="nan test")


def test_bdmmodel_rejects_nan_convergence_epsilon() -> None:
    with pytest.raises(ValueError, match="convergence_epsilon must be finite"):
        BDMModel(
            status_quo_probability=0.5,
            q_rationale="eps test",
            convergence_epsilon=float("nan"),
        )


def test_bdmmodel_rejects_inf_convergence_epsilon() -> None:
    with pytest.raises(ValueError, match="convergence_epsilon must be finite"):
        BDMModel(
            status_quo_probability=0.5,
            q_rationale="eps test",
            convergence_epsilon=float("inf"),
        )


def test_bdmmodel_rejects_nan_issue_bounds() -> None:
    with pytest.raises(ValueError, match="issue_min must be finite"):
        BDMModel(
            status_quo_probability=0.5,
            q_rationale="bounds test",
            issue_min=float("nan"),
        )
    with pytest.raises(ValueError, match="issue_max must be finite"):
        BDMModel(
            status_quo_probability=0.5,
            q_rationale="bounds test",
            issue_max=float("nan"),
        )
