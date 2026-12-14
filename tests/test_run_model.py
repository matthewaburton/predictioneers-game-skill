"""Tests for run_model.py, the spec-driven model runner."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from predictioneers_game.generate_presentation import (
    range_warnings,
    share_in_range,
    validate_model,
)
from predictioneers_game.run_model import (
    DEFAULT_COLORS,
    EXIT_INPUT_VALIDATION,
    EXIT_MISSING_DEPENDENCY,
    EXIT_MISSING_SPEC,
    EXIT_OK,
    EXIT_OUTPUT_ERROR,
    SpecError,
    build_model,
    main,
    range_check,
    validate_spec,
)

BANDS = [
    {"low": 0, "high": 40, "label": "Low", "description": "Beta's side wins."},
    {"low": 40, "high": 65, "label": "Middle", "description": "A split."},
    {"low": 65, "high": 100, "label": "High", "description": "Alpha's side wins."},
]


def _spec(**overrides: Any) -> dict[str, Any]:
    spec: dict[str, Any] = {
        "resolution_date": "2027-06-30",
        "bands": BANDS,
        "status_quo_probability": 0.6,
        "q_rationale": "Moderate status-quo bias for the runner tests.",
        "q_range": [0.5, 0.7],
        "num_rounds": 2,
        "ensemble": {"draws": 20},
        "actors": [
            {
                "name": "Alpha",
                "position": 80,
                "position_range": [75, 85],
                "capability": 60,
                "capability_range": [50, 70],
                "salience": 80,
                "salience_range": [70, 90],
                "color": "#4a7fb5",
                "rationale": "Alpha leads the high side.",
            },
            {
                "name": "Beta",
                "position": 20,
                "position_range": [15, 30],
                "capability": 50,
                "capability_range": [45, 55],
                "salience": 70,
                "salience_range": [70, 70],
                "color": "#2d6060",
                "rationale": "Beta anchors the low side.",
            },
            {
                "name": "Gamma",
                "position": 50,
                "position_range": [45, 55],
                "capability": 55,
                "capability_range": [45, 65],
                "salience": 60,
                "salience_range": [50, 70],
                "color": "#a87232",
                "rationale": "Gamma brokers the middle.",
            },
        ],
        "scenarios": [
            {
                "name": "Beta Moderates",
                "description": "Beta moves toward the middle.",
                "changes": {"Beta": {"position": 40}},
            }
        ],
    }
    spec.update(overrides)
    return spec


def _write(path: Path, spec: object) -> Path:
    path.write_text(json.dumps(spec), encoding="utf-8")
    return path


def test_runner_writes_a_renderable_model_and_a_summary(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec_path = _write(tmp_path / "spec.json", _spec())
    output = tmp_path / "out" / "model.json"

    code = main([str(spec_path), "-o", str(output), "--pair", "Alpha", "Beta"])

    assert code == EXIT_OK
    model = json.loads(output.read_text(encoding="utf-8"))
    validate_model(model)
    assert set(model["scenarios"]) == {"baseline", "Beta Moderates"}
    assert [row["q"] for row in model["q_sensitivity"]] == [0.4, 0.8]
    assert model["actors"][0]["rationale"] == "Alpha leads the high side."

    summary = json.loads(capsys.readouterr().out)
    assert summary["model_json"] == str(output.resolve())
    baseline = summary["runs"]["baseline"]
    assert baseline["prediction"] == model["scenarios"]["baseline"]["prediction"]
    assert baseline["median_positions"] == model["median_positions"]
    assert baseline["distinct_final_positions"] >= 1
    assert set(baseline["final_positions"]) == {"Alpha", "Beta", "Gamma"}
    assert len(baseline["max_shift_by_round"]) == 2
    assert summary["orientation_check"]["prediction"] == baseline["prediction"]
    # The two benchmarks come from round 0: the starting median and the
    # weighted mean of the starting positions, not the final one.
    assert baseline["benchmarks"] == {
        "starting_median": model["median_positions"][0],
        "weighted_mean": model["weighted_means"][0],
    }
    assert baseline["final_weighted_mean"] == model["weighted_means"][-1]
    assert "weighted_mean" not in baseline
    assert "naive_weighted_mean" not in baseline
    # Step 7's range inputs, gathered in one place with their span.
    inputs = summary["range_inputs"]
    assert inputs["baseline"] == baseline["prediction"]
    assert inputs["orientation"] == summary["orientation_check"]["mirrored_prediction"]
    assert set(inputs["scenarios"]) | set(inputs["left_out"]) >= {"Beta Moderates"}
    counted = [
        inputs["baseline"],
        *inputs["median_stability"],
        inputs["orientation"],
        *inputs["q_sensitivity"].values(),
        *inputs["scenarios"].values(),
        *(inputs["tie_rule"] or []),
    ]
    assert inputs["envelope"] == [round(min(counted), 3), round(max(counted), 3)]
    # Who sits at the median, and each Q neighbor's own diagnostics.
    assert baseline["median_pivot"]["position"] == model["median_pivot"]["position"]
    assert baseline["median_pivot"]["actors"] == model["median_pivot"]["actors"]
    for row, exported in zip(
        summary["q_sensitivity"], model["q_sensitivity"], strict=True
    ):
        assert row["degeneracy_warnings"] == exported["degeneracy_warnings"]
        assert row["cautions"] == exported["cautions"]
        assert row["median_stability"] == exported["median_stability"]
        assert "polarization_index" in row
    assert "mirrored_prediction" in summary["orientation_check"]
    # Each run reports its median under the other tie reading too.
    assert baseline["tie_rule_check"] == model["tie_rule_check"]
    assert set(baseline["tie_rule_check"]) == {
        "applies",
        "strict_final_median",
        "strict_median_positions",
        "strict_min",
        "strict_max",
        "strict_stable",
        "max_difference",
        "sensitive",
    }
    (pair,) = summary["alliance_round1"]
    assert pair["pair"] == ["Alpha", "Beta"]
    assert 0.0 <= pair["share_for_a"] <= 1.0
    assert summary["notes"] == []
    # The ensemble: each band's share of the draws under each reading.
    assert summary["resolution_date"] == "2027-06-30"
    ensemble = summary["ensemble"]
    assert ensemble["draws"] == 20
    assert ensemble["seed"] == 1
    assert ensemble["q_range"] == [0.5, 0.7]
    assert [row["band"] for row in ensemble["band_shares"]] == [
        "0-40 Low",
        "40-65 Middle",
        "65-100 High",
    ]
    for reading in ("engine", "strict"):
        total = sum(row[reading] for row in ensemble["band_shares"])
        assert total + ensemble["between_bands"][reading] == pytest.approx(1, abs=1e-3)
        assert [row[reading] for row in ensemble["band_shares"]] == (
            model["ensemble"]["band_shares"][reading]
        )
    assert ensemble["baseline_band"] in {row["band"] for row in ensemble["band_shares"]}
    # The benchmarks' shares sit beside the model's in each band row, and
    # the baseline's own benchmarks are named by band.
    for key in ("starting_median", "weighted_mean"):
        assert [row[key] for row in ensemble["band_shares"]] == (
            model["ensemble"]["benchmark_shares"][key]
        )
        assert sum(row[key] for row in ensemble["band_shares"]) == pytest.approx(
            1, abs=1e-3
        )
    names = {row["band"] for row in ensemble["band_shares"]}
    assert ensemble["benchmark_bands"]["starting_median"] in names
    assert ensemble["benchmark_bands"]["weighted_mean"] in names
    assert model["forecast"]["bands"][0]["label"] == "Low"
    assert model["ensemble"]["ranges"]["Beta"]["salience"] == [70.0, 70.0]
    assert len(model["input_fingerprint"]) == 64


def test_runner_requires_the_forecast_and_every_range() -> None:
    spec = _spec()
    for key in ("resolution_date", "bands", "q_range"):
        del spec[key]
    del spec["actors"][0]["position_range"]
    del spec["actors"][2]["salience_range"]

    problems = validate_spec(spec)

    expected = [
        "resolution_date must be the date the question resolves",
        "bands must list the 2-7 stretches",
        "q_range must be [low, high] around status_quo_probability",
        "actors[0] (Alpha) is missing position_range",
        "actors[2] (Gamma) is missing salience_range",
    ]
    for text in expected:
        assert any(text in problem for problem in problems), (text, problems)
    assert len(problems) == len(expected)


def test_runner_reports_the_engines_forecast_and_range_checks() -> None:
    spec = _spec(
        resolution_date="2027-13-01",
        bands=[BANDS[0], {**BANDS[1], "low": 45}, BANDS[2]],
        q_range=[0.65, 0.7],
    )
    spec["actors"][0]["position_range"] = [82, 90]
    spec["actors"][1]["capability_range"] = [45]
    with pytest.raises(SpecError) as excinfo:
        build_model(spec)
    problems = excinfo.value.problems
    expected = [
        "resolution_date '2027-13-01' is not a date",
        "Band 'Middle' must start where 'Low' ends, at 40, not 45",
        "q_range [0.65, 0.7] must hold the point estimate 0.6",
        "Alpha: position range [82, 90] must hold the point estimate 80",
        r"Beta: capability range must be [low, high]",
    ]
    for text in expected:
        assert any(text in problem for problem in problems), (text, problems)
    assert len(problems) == len(expected)


@pytest.mark.parametrize(
    ("ensemble", "message"),
    [
        ({"draws": 10}, "ensemble.draws must be a whole number from 20 to 5000"),
        ({"seed": -3}, "ensemble.seed must be a whole number of at least 0"),
        ({"drawz": 50}, "unknown key 'drawz'. Did you mean 'draws'?"),
        ([200], "ensemble must be a mapping"),
    ],
)
def test_runner_checks_the_ensemble_settings(ensemble: object, message: str) -> None:
    problems = validate_spec(_spec(ensemble=ensemble))
    assert any(message in problem for problem in problems), problems


def test_runner_notes_an_actor_on_a_band_edge(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec = _spec(bands=[{**BANDS[0], "high": 50}, {**BANDS[1], "low": 50}, BANDS[2]])
    assert (
        main([str(_write(tmp_path / "s.json", spec)), "-o", str(tmp_path / "m.json")])
        == 0
    )
    notes = json.loads(capsys.readouterr().out)["notes"]
    assert any(
        "Gamma sits on the edge between bands 'Low' and 'Middle' (50)" in note
        and "counts in 'Middle'" in note
        for note in notes
    ), notes


def test_runner_lists_every_structural_problem_at_once() -> None:
    spec = _spec(
        status_quo_probability=1.5,
        q_rationale="  ",
        num_rounds=True,
        q_sensitivity_deltas=[],
        sceanrios=[],
    )
    del spec["actors"][0]["rationale"]
    spec["actors"][1]["capabilty"] = 10
    spec["actors"][2]["position"] = "middle"

    problems = validate_spec(spec)

    expected = [
        "status_quo_probability must be a number from 0 to 1",
        "q_rationale must be non-empty text",
        "num_rounds must be a whole number",
        "q_sensitivity_deltas must be a non-empty list",
        "unknown key 'sceanrios'. Did you mean 'scenarios'?",
        "actors[0] (Alpha) is missing rationale",
        "actors[1] (Beta): unknown key 'capabilty'. Did you mean 'capability'?",
        "actors[2] (Gamma): position must be a number",
    ]
    for text in expected:
        assert any(text in problem for problem in problems), (text, problems)
    assert len(problems) == len(expected)


def test_runner_reports_the_engines_range_and_scenario_checks() -> None:
    spec = _spec()
    spec["actors"][0]["position"] = 150
    spec["actors"][1]["color"] = "teal"
    with pytest.raises(SpecError) as excinfo:
        build_model(spec)
    problems = excinfo.value.problems
    assert len(problems) == 2
    assert problems[0].startswith("actors[0] (Alpha): Position")
    assert problems[1].startswith("actors[1] (Beta):")
    assert "6-digit hex" in problems[1]

    spec = _spec(scenarios=[{"name": "Ghost", "changes": {"Ghost": {"position": 10}}}])
    with pytest.raises(SpecError, match=r"scenarios\[0\] \(Ghost\): .*'Ghost'"):
        build_model(spec)


def test_runner_rejects_duplicate_actor_names() -> None:
    spec = _spec()
    spec["actors"][2]["name"] = "Alpha"
    with pytest.raises(SpecError, match=r"actors\[2\] \(Alpha\): .*already exists"):
        build_model(spec)


def test_runner_colors_uncolored_actors_distinctly() -> None:
    spec = _spec(scenarios=[])
    del spec["actors"][1]["color"]
    del spec["actors"][2]["color"]
    spec["actors"][0]["color"] = DEFAULT_COLORS[0]

    model = build_model(spec)

    colors = [actor["color"] for actor in model.actors.values()]
    assert colors == [DEFAULT_COLORS[0], DEFAULT_COLORS[1], DEFAULT_COLORS[2]]


def test_runner_ignores_underscore_keys() -> None:
    spec = _spec(_comment="Notes for the analyst.")
    spec["actors"][0]["_source"] = "Interview, 2026-11"
    assert validate_spec(spec) == []


def test_runner_reports_endpoint_q_as_a_note(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec_path = _write(
        tmp_path / "spec.json", _spec(status_quo_probability=1.0, q_range=[0.9, 1.0])
    )
    assert main([str(spec_path), "-o", str(tmp_path / "model.json")]) == EXIT_OK
    summary = json.loads(capsys.readouterr().out)
    assert any("Endpoint status_quo_probability" in note for note in summary["notes"])


def test_runner_reads_a_yaml_spec(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import yaml

    spec_path = tmp_path / "spec.yaml"
    spec_path.write_text(yaml.safe_dump(_spec()), encoding="utf-8")
    assert main([str(spec_path), "-o", str(tmp_path / "model.json")]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["runs"]["baseline"]


def test_runner_needs_pyyaml_only_for_a_yaml_spec(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setitem(sys.modules, "yaml", None)
    yaml_spec = tmp_path / "spec.yaml"
    yaml_spec.write_text("status_quo_probability: 0.6\n", encoding="utf-8")
    assert main([str(yaml_spec)]) == EXIT_MISSING_DEPENDENCY
    assert "as JSON" in capsys.readouterr().err

    json_spec = _write(tmp_path / "spec.json", _spec())
    assert main([str(json_spec), "-o", str(tmp_path / "model.json")]) == EXIT_OK


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("{not json", "is not valid JSON"),
        ("[1, 2]", "must be a mapping, got list"),
    ],
)
def test_runner_exits_20_on_an_unusable_spec(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], content: str, expected: str
) -> None:
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(content, encoding="utf-8")
    output = tmp_path / "model.json"
    assert main([str(spec_path), "-o", str(output)]) == EXIT_INPUT_VALIDATION
    assert expected in capsys.readouterr().err
    assert not output.exists()


def test_runner_exits_20_for_an_unknown_pair_actor(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec_path = _write(tmp_path / "spec.json", _spec())
    code = main(
        [str(spec_path), "-o", str(tmp_path / "m.json"), "--pair", "Alpha", "Zeta"]
    )
    assert code == EXIT_INPUT_VALIDATION
    assert "unknown actors: Zeta" in capsys.readouterr().err


def test_runner_exit_codes_for_missing_spec_and_unwritable_output(
    tmp_path: Path,
) -> None:
    assert main([str(tmp_path / "absent.json")]) == EXIT_MISSING_SPEC
    spec_path = _write(tmp_path / "spec.json", _spec())
    a_directory = tmp_path / "taken"
    a_directory.mkdir()
    assert main([str(spec_path), "-o", str(a_directory)]) == EXIT_OUTPUT_ERROR


def test_runner_help_lists_the_spec_keys(capsys: pytest.CaptureFixture[str]) -> None:
    """SKILL.md sends agents to --help for the spec format."""
    with pytest.raises(SystemExit) as excinfo:
        main(["--help"])
    assert excinfo.value.code == 0
    out = capsys.readouterr().out
    for key in (
        "resolution_date",
        "bands",
        "status_quo_probability",
        "q_range",
        "q_sensitivity_deltas",
        "ensemble",
        "position_range",
        "capability_range",
        "salience_range",
        "rationale",
        "--pair",
        "--check-range",
    ):
        assert key in out


def _run_to_model(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    spec_path = _write(tmp_path / "spec.json", _spec(ensemble={"draws": 40}))
    output = tmp_path / "model.json"
    assert main([str(spec_path), "-o", str(output)]) == EXIT_OK
    capsys.readouterr()
    return output


def test_range_check_counts_every_run_the_way_the_page_does(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Step 7's range check and the page's share inside the range must agree."""
    model = json.loads(_run_to_model(tmp_path, capsys).read_text(encoding="utf-8"))
    for low, high in ((0, 100), (20, 80), (40, 65), (65, 100), (50, 50)):
        check = range_check(model, low, high)
        assert check["range"] == [low, high]
        assert check["inside"] == share_in_range(model, low, high)
        for reading in ("engine", "strict"):
            total = sum(
                check[key][reading] for key in ("inside", "below", "above", "crossing")
            )
            assert total == pytest.approx(1.0, abs=1e-3)
        midpoint = (check["inside"]["engine"] + check["inside"]["strict"]) / 2
        assert check["anchor"] == pytest.approx(midpoint, abs=1e-4)
        flagged = [
            reading
            for reading in ("engine", "strict")
            if check["below"][reading] + check["above"][reading] >= 0.2 - 1e-9
        ]
        assert check["outside_fifth"] == flagged
    whole = range_check(model, 0, 100)
    assert whole["below"] == whole["above"] == {"engine": 0.0, "strict": 0.0}
    assert whole["outside_fifth"] == []


@pytest.mark.parametrize(
    ("below", "above", "flagged"),
    [
        # 400 of 2001 is 19.99%: each side rounds to 10.00%, and the rounded
        # shares used to add up to the limit while the counts don't.
        pytest.param(200, 200, False, id="just-under-a-fifth"),
        pytest.param(201, 200, True, id="just-over-a-fifth"),
    ],
)
def test_range_check_and_the_page_test_the_fifth_the_same_way(
    below: int, above: int, flagged: bool
) -> None:
    draws = 2001
    inside = draws - below - above
    strict = [5.0] * below + [95.0] * above + [50.0] * inside
    outcomes = {
        "median": [50.0] * draws,
        "settled": [True] * draws,
        "median_min": [50.0] * draws,
        "median_max": [50.0] * draws,
        "strict_median": strict,
        "strict_settled": [True] * draws,
        "strict_min": strict,
        "strict_max": strict,
    }
    model = {"ensemble": {"outcomes": outcomes}}
    check = range_check(model, 40, 60)
    assert check["outside_fifth"] == (["strict"] if flagged else [])
    content = {"prediction": {"range_low": 40, "range_high": 60, "confidence_pct": 0}}
    warned = [w for w in range_warnings(model, content) if "land outside" in w]
    assert bool(warned) is flagged


def test_range_check_places_each_run_by_its_median_or_its_swing() -> None:
    # Strict: 3 settle at 5 (below 10-60), 4 settle at 50 (inside), 1 never
    # settles but stays within 20-55 (inside), 1 swings 50-90 (crossing),
    # 1 swings 70-95 (above).
    outcomes = {
        "median": [50.0] * 10,
        "settled": [True] * 10,
        "median_min": [50.0] * 10,
        "median_max": [50.0] * 10,
        "strict_median": [5.0] * 3 + [50.0] * 4 + [40.0, 60.0, 80.0],
        "strict_settled": [True] * 7 + [False] * 3,
        "strict_min": [5.0] * 3 + [50.0] * 4 + [20.0, 50.0, 70.0],
        "strict_max": [5.0] * 3 + [50.0] * 4 + [55.0, 90.0, 95.0],
    }
    check = range_check({"ensemble": {"outcomes": outcomes}}, 10, 60)
    assert check["inside"] == {"engine": 1.0, "strict": 0.5}
    assert check["below"] == {"engine": 0.0, "strict": 0.3}
    assert check["above"] == {"engine": 0.0, "strict": 0.1}
    assert check["crossing"] == {"engine": 0.0, "strict": 0.1}
    assert check["anchor"] == 0.75
    assert check["outside_fifth"] == ["strict"]


def test_check_range_reads_a_model_and_runs_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    model_path = _run_to_model(tmp_path, capsys)
    before = model_path.read_text(encoding="utf-8")

    assert main([str(model_path), "--check-range", "20", "80"]) == EXIT_OK

    printed = json.loads(capsys.readouterr().out)
    assert printed["model_json"] == str(model_path.resolve())
    assert printed["range_check"] == range_check(json.loads(before), 20, 80)
    assert model_path.read_text(encoding="utf-8") == before


def test_the_summary_checks_the_envelope_against_the_ensemble(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    spec_path = _write(tmp_path / "spec.json", _spec())
    output = tmp_path / "model.json"
    assert main([str(spec_path), "-o", str(output)]) == EXIT_OK
    inputs = json.loads(capsys.readouterr().out)["range_inputs"]
    model = json.loads(output.read_text(encoding="utf-8"))
    assert inputs["envelope_check"] == range_check(model, *inputs["envelope"])


def test_check_range_exit_codes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    absent = tmp_path / "absent.json"
    assert main([str(absent), "--check-range", "0", "50"]) == EXIT_MISSING_SPEC
    spec_path = _write(tmp_path / "spec.json", _spec())
    assert main([str(spec_path), "--check-range", "0", "50"]) == EXIT_INPUT_VALIDATION
    assert "no ensemble.outcomes" in capsys.readouterr().err
    model_path = _run_to_model(tmp_path, capsys)
    assert main([str(model_path), "--check-range", "60", "40"]) == EXIT_INPUT_VALIDATION
    assert "LOW <= HIGH" in capsys.readouterr().err
    with pytest.raises(SystemExit) as excinfo:
        main([str(model_path), "--check-range", "0", "50", "--pair", "Alpha", "Beta"])
    assert excinfo.value.code == 2
