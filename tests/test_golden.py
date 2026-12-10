"""Regression pins on the engine's own trajectories.

These goldens are the engine's output, not external validation: the paper
oracle is ``test_scholz_2011_emissions_trajectory`` in test_bdm_engine.py.
They exist so that any change to the dynamics shows up as a diff, including
drift too small for the paper's tolerances and the branches the Q=1.0 oracle
never runs: the no-challenge term, which Q=1.0 multiplies by zero, and
capitulation, which the sample accepts in round 1 and the EEC-9 runs never do.

Each golden records, for every run, each actor's position after every round
and the offers accepted in each round as (target, challenger, offer_type).

After an intended change to the engine math, regenerate them and review the
diff of tests/fixtures/golden/ in the same commit:

    uv run pytest tests/test_golden.py --update-golden
"""

from __future__ import annotations

import importlib.util
import json
import warnings
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from predictioneers_game import BDMModel
from predictioneers_game.bdm_engine import RunResults

REPO_ROOT = Path(__file__).resolve().parent.parent
GOLDEN_DIR = Path(__file__).parent / "fixtures" / "golden"
SAMPLE_SCRIPT = REPO_ROOT / "scripts" / "build_sample.py"
NUM_ROUNDS = 8
# The engine records positions to three decimals. Allow one unit in the last
# place, plus float slack, so a value that rounds the other way on another
# platform does not fail; real drift is larger.
POSITION_TOLERANCE = 1.5e-3

# Scholz, Calbert & Smith (2011) Table 1, the same data as
# test_bdm_engine._emissions_model: (name, capability, position, salience).
EEC9 = [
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
]


def _eec9(q: float) -> BDMModel:
    model = BDMModel(
        status_quo_probability=q,
        q_rationale="EEC-9 regression pin",
        issue_min=4.0,
        issue_max=10.0,
    )
    for name, capability, position, salience in EEC9:
        model.add_actor(
            name, position=position, capability=capability, salience=salience
        )
    return model


def _sample() -> BDMModel:
    """The shipped sample, built by scripts/build_sample.py itself."""
    spec = importlib.util.spec_from_file_location("build_sample", SAMPLE_SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    model = module.build_model()
    assert isinstance(model, BDMModel)
    return model


CASES: dict[str, Callable[[], BDMModel]] = {
    "eec9_q1.0": lambda: _eec9(1.0),
    "eec9_q0.5": lambda: _eec9(0.5),
    "sample": _sample,
}


def _pin(result: RunResults) -> dict[str, Any]:
    return {
        "position_history": result["position_history"],
        "accepted_offers": [
            [
                [offer["target"], offer["challenger"], offer["offer_type"]]
                for offer in round_result["accepted_offers"]
            ]
            for round_result in result["rounds"]
        ],
    }


def _snapshot(build: Callable[[], BDMModel]) -> dict[str, Any]:
    with warnings.catch_warnings():
        # Endpoint Q and the runs' own cautions warn; this test pins the
        # trajectories, and the warnings are tested elsewhere.
        warnings.simplefilter("ignore", UserWarning)
        model = build()
        results = model.run_all_scenarios(num_rounds=NUM_ROUNDS)
    return {
        "status_quo_probability": model.status_quo_probability,
        "num_rounds": NUM_ROUNDS,
        "runs": {key: _pin(result) for key, result in results.items()},
    }


@pytest.mark.parametrize("name", list(CASES))
def test_trajectory_matches_golden(name: str, *, update_golden: bool) -> None:
    path = GOLDEN_DIR / f"{name}.json"
    actual = _snapshot(CASES[name])
    if update_golden:
        GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(actual, indent=2) + "\n", encoding="utf-8")
        pytest.skip(f"Rewrote {path.relative_to(REPO_ROOT)}")
    assert path.is_file(), (
        f"{path} is missing; run `uv run pytest tests/test_golden.py "
        "--update-golden` to create it"
    )
    expected = json.loads(path.read_text(encoding="utf-8"))

    assert actual["status_quo_probability"] == expected["status_quo_probability"]
    assert actual["num_rounds"] == expected["num_rounds"]
    assert list(actual["runs"]) == list(expected["runs"])
    for key, expected_run in expected["runs"].items():
        actual_run = actual["runs"][key]
        expected_history = expected_run["position_history"]
        assert list(actual_run["position_history"]) == list(expected_history), key
        for actor, positions in expected_history.items():
            assert actual_run["position_history"][actor] == pytest.approx(
                positions, abs=POSITION_TOLERANCE
            ), f"{name} {key}: {actor}'s positions drifted"
        assert actual_run["accepted_offers"] == expected_run["accepted_offers"], (
            f"{name} {key}: the accepted offers changed"
        )
