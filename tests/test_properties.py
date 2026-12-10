"""Property tests for engine invariants that example tests cannot pin down.

Positions are drawn from a coarse grid on purpose: analysts enter round
numbers, so co-located actors are common, and continuous floats would almost
never exercise the co-location and vote-tie paths. Runs are derandomized so
CI cannot flake.
"""

from __future__ import annotations

import itertools
import warnings

from hypothesis import given, settings
from hypothesis import strategies as st

from predictioneers_game import BDMModel

PROPERTY_SETTINGS = settings(max_examples=50, derandomize=True, deadline=None)

GRID_POSITIONS = [0.0, 25.0, 50.0, 75.0, 100.0]
GRID_WEIGHTS = [10.0, 20.0, 30.0, 40.0, 50.0, 60.0, 70.0, 80.0, 90.0, 100.0]

ActorSpec = tuple[str, float, float, float]

actor_specs = st.integers(min_value=3, max_value=6).flatmap(
    lambda n: st.tuples(
        *[
            st.tuples(
                st.just(f"A{index}"),
                st.sampled_from(GRID_POSITIONS),
                st.sampled_from(GRID_WEIGHTS),
                st.sampled_from(GRID_WEIGHTS),
            )
            for index in range(n)
        ]
    )
)
q_values = st.sampled_from([0.5, 0.7, 0.9])


def _model(specs: list[ActorSpec], q: float) -> BDMModel:
    model = BDMModel(status_quo_probability=q, q_rationale="Property test")
    for name, position, capability, salience in specs:
        model.add_actor(name, position, capability, salience)
    return model


@PROPERTY_SETTINGS
@given(specs=actor_specs, q=q_values, data=st.data())
def test_run_is_invariant_to_actor_insertion_order(
    specs: tuple[ActorSpec, ...], q: float, data: st.DataObject
) -> None:
    shuffled = data.draw(st.permutations(list(specs)))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        original = _model(list(specs), q).run(num_rounds=6)
        permuted = _model(shuffled, q).run(num_rounds=6)
    assert permuted["median_positions"] == original["median_positions"]
    assert permuted["position_history"] == original["position_history"]


@PROPERTY_SETTINGS
@given(specs=actor_specs, q=q_values)
def test_accepted_offers_always_move_the_target(
    specs: tuple[ActorSpec, ...], q: float
) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        result = _model(list(specs), q).run(num_rounds=6)
    for round_result in result["rounds"]:
        for offer in round_result["accepted_offers"]:
            assert offer["shift"] != 0.0


@PROPERTY_SETTINGS
@given(
    positions=st.lists(
        st.integers(min_value=0, max_value=100), min_size=2, max_size=7, unique=True
    ),
    data=st.data(),
)
def test_alliance_probabilities_for_a_pair_sum_to_at_most_half(
    positions: list[int], data: st.DataObject
) -> None:
    # Global-triple-sum denominator: the denominator counts both ordered
    # pairs (a, b) and (b, a), each contributing sum_k |vote_k(a, b)|, which
    # is exactly the sum of the two numerators. So P(a->b) + P(b->a) <= 0.5.
    specs: list[ActorSpec] = [
        (
            f"A{index}",
            float(position),
            data.draw(st.sampled_from(GRID_WEIGHTS)),
            data.draw(st.sampled_from(GRID_WEIGHTS)),
        )
        for index, position in enumerate(positions)
    ]
    model = _model(specs, q=0.7)
    for a, b in itertools.combinations(model.actors, 2):
        forward = model.alliance_probability(model.actors, a, b)
        backward = model.alliance_probability(model.actors, b, a)
        assert forward + backward <= 0.5 + 1e-12


def _run_on_scale(
    actors: tuple[ActorSpec, ...] | list[ActorSpec],
    q: float,
    issue_min: float,
    issue_max: float,
    num_rounds: int = 6,
) -> tuple[list[float], dict[str, list[float]]]:
    """Run actors given on 0-100 on another scale; map the results back."""
    span = issue_max - issue_min
    model = BDMModel(
        status_quo_probability=q,
        q_rationale="Scale property",
        issue_min=issue_min,
        issue_max=issue_max,
    )
    for name, position, capability, salience in actors:
        model.add_actor(
            name,
            position=issue_min + position * span / 100,
            capability=capability,
            salience=salience,
        )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        result = model.run(num_rounds=num_rounds)

    def back(value: float) -> float:
        return (value - issue_min) * 100 / span

    medians = [back(value) for value in result["median_positions"]]
    history = {
        name: [back(value) for value in values]
        for name, values in result["position_history"].items()
    }
    return medians, history


def _agree(
    first: tuple[list[float], dict[str, list[float]]],
    second: tuple[list[float], dict[str, list[float]]],
    tolerance: float,
) -> bool:
    pairs = list(zip(first[0], second[0], strict=True))
    for name, values in first[1].items():
        pairs += list(zip(values, second[1][name], strict=True))
    return all(abs(a - b) <= tolerance for a, b in pairs)


SCALES = [(-50.0, 150.0), (20.0, 30.0), (0.0, 1.0)]


@PROPERTY_SETTINGS
@given(actors=actor_specs, q=q_values, scale=st.sampled_from(SCALES))
def test_rescaling_the_axis_rescales_the_run(
    actors: tuple[ActorSpec, ...], q: float, scale: tuple[float, float]
) -> None:
    # Distances are divided by the issue range, so stretching the positions
    # and the bounds together must give the same run, stretched (fidelity-5).
    # The quarter-point grid stays exactly representable on every scale; the
    # engine reports values rounded to 3 places in the scale's own units,
    # hence the tolerance.
    issue_min, issue_max = scale
    tolerance = 0.0005 * 100 / (issue_max - issue_min) + 0.0005 + 1e-9
    assert _agree(
        _run_on_scale(actors, q, 0.0, 100.0),
        _run_on_scale(actors, q, issue_min, issue_max),
        tolerance,
    )


# A target at 90 between challengers at 85 and 95: both moves are 5 points.
# On 0-100 the distances are exactly equal; on 0-1 they are
# 0.05000000000000004 and 0.04999999999999993. The engine compares them as
# shares of the range with a tolerance, so the documented tie-break
# (challenger EU) decides on both, not rounding noise.
EQUIDISTANT_CAST: list[ActorSpec] = [
    ("A0", 90.0, 13.0, 2.0),
    ("A1", 0.0, 86.0, 26.0),
    ("A2", 75.0, 23.0, 99.0),
    ("A3", 90.0, 71.0, 35.0),
    ("A4", 85.0, 83.0, 66.0),
    ("A5", 90.0, 19.0, 26.0),
    ("A6", 95.0, 53.0, 16.0),
    ("A7", 25.0, 19.0, 67.0),
    ("A8", 80.0, 98.0, 14.0),
    ("A9", 15.0, 4.0, 10.0),
]


def test_equal_moves_are_not_decided_by_rounding_noise() -> None:
    tolerance = 0.0005 * 100 + 0.0005 + 1e-9
    assert _agree(
        _run_on_scale(EQUIDISTANT_CAST, 0.8, 0.0, 100.0, num_rounds=1),
        _run_on_scale(EQUIDISTANT_CAST, 0.8, 0.0, 1.0, num_rounds=1),
        tolerance,
    )


# Positions on 5-point steps, which binary floating point can't store
# exactly on these scales (0.05 is not a binary fraction). A run on 0-100
# and its copy on one of them meet ties that are exact on one side and an
# ulp off on the other: equal moves, the no-challenge T, co-located actors
# and mirror-image EUs. Ties are compared with a tolerance, so both must
# take the same branch. Through 0.7.1 about one cast in ten split on 0-1.
# Casts need five or more actors for these examples to hit such ties.
FIVE_POINT_POSITIONS = [float(position) for position in range(0, 101, 5)]
INEXACT_SCALES = [(0.0, 1.0), (20.0, 30.0), (0.0, 10.0)]

five_point_specs = st.integers(min_value=5, max_value=10).flatmap(
    lambda n: st.tuples(
        *[
            st.tuples(
                st.just(f"A{index}"),
                st.sampled_from(FIVE_POINT_POSITIONS),
                st.sampled_from(GRID_WEIGHTS),
                st.sampled_from(GRID_WEIGHTS),
            )
            for index in range(n)
        ]
    )
)


@PROPERTY_SETTINGS
@given(actors=five_point_specs, q=q_values, scale=st.sampled_from(INEXACT_SCALES))
def test_rescaling_to_an_inexact_scale_rescales_the_run(
    actors: tuple[ActorSpec, ...], q: float, scale: tuple[float, float]
) -> None:
    issue_min, issue_max = scale
    tolerance = 0.0005 * 100 / (issue_max - issue_min) + 0.0005 + 1e-9
    assert _agree(
        _run_on_scale(actors, q, 0.0, 100.0),
        _run_on_scale(actors, q, issue_min, issue_max),
        tolerance,
    )


@PROPERTY_SETTINGS
@given(
    actors=five_point_specs,
    q=q_values,
    scale=st.sampled_from([(0.0, 100.0), *INEXACT_SCALES]),
)
def test_the_no_challenge_tie_reading_does_not_change_the_run(
    actors: tuple[ActorSpec, ...], q: float, scale: tuple[float, float]
) -> None:
    # Under BDM's utilities a tie is no change and scores U_sq whatever T is
    # (methodology.md, "Better and worse utilities"), so the strict re-run is
    # the run itself, on scales where the tie is an ulp off too. Under
    # Scholz's sum form, which engines before 0.10.0 used, the strict reading
    # moved the final median by more than 5 points on about two thirds of
    # random casts at Q = 0.5.
    issue_min, issue_max = scale
    model = BDMModel(
        status_quo_probability=q,
        q_rationale="Property test",
        issue_min=issue_min,
        issue_max=issue_max,
    )
    for name, position, capability, salience in actors:
        model.add_actor(
            name,
            issue_min + position / 100.0 * (issue_max - issue_min),
            capability,
            salience,
        )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        result = model.run(num_rounds=6)
    check = result["tie_rule_check"]
    assert check["strict_median_positions"] == result["median_positions"]
    assert check["max_difference"] == 0.0
    assert not check["sensitive"]


# Mirroring this cast changes its forecast: 50 on this axis, 75 when the run
# on the mirrored axis is mapped back. No two sides hold equal power, so the
# lower-position Condorcet tie-break plays no part.
ORIENTED_CAST: list[ActorSpec] = [
    ("A0", 50.0, 50.0, 70.0),
    ("A1", 0.0, 10.0, 100.0),
    ("A2", 75.0, 50.0, 90.0),
]


def test_the_model_is_not_mirror_symmetric() -> None:
    # Pins the documented asymmetry (methodology.md, "Orientation
    # sensitivity"; robustness-4) on 0-100; test_bdm_engine.py's
    # test_eec9_mirrored_misses_the_round_6_collapse shows it on EEC-9's own
    # scale. If this starts failing, the engine has become symmetric and the
    # orientation notes in methodology.md and SKILL.md need revisiting.
    mirrored = [(name, 100.0 - pos, cap, sal) for name, pos, cap, sal in ORIENTED_CAST]
    medians, _history = _run_on_scale(ORIENTED_CAST, 1.0, 0.0, 100.0, num_rounds=8)
    m_medians, _m_history = _run_on_scale(mirrored, 1.0, 0.0, 100.0, num_rounds=8)
    assert medians[-1] == 50.0
    assert 100.0 - m_medians[-1] == 75.0
