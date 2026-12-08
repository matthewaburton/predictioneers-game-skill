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
