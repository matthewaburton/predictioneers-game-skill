"""Tests for the forecast definition and parameter ensembles."""

from __future__ import annotations

import json
import warnings
from typing import Any

import pytest

from predictioneers_game import BDMModel
from predictioneers_game.bdm_engine import (
    DEFAULT_ENSEMBLE_DRAWS,
    DEFAULT_ENSEMBLE_SEED,
    _triangular,
    band_index,
    draw_band,
)

BANDS: list[dict[str, Any]] = [
    {"low": 0, "high": 30, "label": "Low", "description": "Mostly the low end."},
    {"low": 30, "high": 60, "label": "Middle", "description": "A compromise."},
    {"low": 60, "high": 100, "label": "High", "description": "Mostly the high end."},
]
# (name, position, capability, salience); a run that moves and settles.
ACTORS = (("Alpha", 80, 60, 80), ("Beta", 20, 50, 70), ("Gamma", 50, 55, 60))


def _model(
    q: float = 0.5, actors: tuple[tuple[str, float, float, float], ...] = ACTORS
) -> BDMModel:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        model = BDMModel(status_quo_probability=q, q_rationale="Ensemble test")
    for name, position, capability, salience in actors:
        model.add_actor(
            name, position=position, capability=capability, salience=salience
        )
    model.define_forecast("2027-06-30", BANDS)
    return model


def _ranges(model: BDMModel, position: float = 5, power: float = 10) -> dict[str, Any]:
    return {
        name: {
            "position": [
                max(0.0, data["pos"] - position),
                min(100.0, data["pos"] + position),
            ],
            "capability": [
                max(0.0, data["cap"] - power),
                min(100.0, data["cap"] + power),
            ],
            "salience": [
                max(0.0, data["sal"] - power),
                min(100.0, data["sal"] + power),
            ],
        }
        for name, data in model.actors.items()
    }


def _point_ranges(model: BDMModel) -> dict[str, Any]:
    return _ranges(model, position=0, power=0)


def _run(model: BDMModel, **kwargs: Any) -> Any:
    kwargs.setdefault("ranges", _ranges(model))
    q = model.status_quo_probability
    kwargs.setdefault("q_range", [max(0.0, q - 0.2), min(1.0, q + 0.2)])
    kwargs.setdefault("draws", 20)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        return model.run_ensemble(3, **kwargs)


# -- the sampler -----------------------------------------------------------


def test_triangular_spans_its_range_and_peaks_at_the_mode() -> None:
    assert _triangular(0.0, 10, 20, 40) == 10
    assert _triangular(1.0, 10, 20, 40) == pytest.approx(40)
    # A third of the mass lies below the mode when it sits a third of the way.
    assert _triangular(1 / 3, 10, 20, 40) == pytest.approx(20)
    values = [_triangular(u / 100, 10, 20, 40) for u in range(101)]
    assert values == sorted(values)


def test_triangular_handles_a_zero_width_range_and_a_mode_at_an_end() -> None:
    assert _triangular(0.7, 50, 50, 50) == 50
    assert _triangular(0.0, 50, 50, 60) == 50
    assert _triangular(0.999999, 40, 50, 50) == pytest.approx(50, abs=1e-2)


def test_a_value_on_a_band_edge_counts_in_the_band_above() -> None:
    model = _model()
    assert model.forecast is not None
    bands = model.forecast["bands"]
    assert band_index(0, bands) == 0
    assert band_index(29.999, bands) == 0
    assert band_index(30, bands) == 1
    assert band_index(60, bands) == 2
    assert band_index(100, bands) == 2


def test_a_draw_lands_where_it_settles_or_where_its_whole_span_stays() -> None:
    model = _model()
    assert model.forecast is not None
    bands = model.forecast["bands"]
    # Settled: the final median decides, even if the span grazes an edge.
    assert draw_band(45, True, 28, 46, bands) == 1
    # Unsettled but kept inside one band: that band.
    assert draw_band(40, False, 31, 58, bands) == 1
    assert draw_band(10, False, 0, 29.9, bands) == 0
    # Unsettled and crossing an edge, including landing on one: no band.
    assert draw_band(40, False, 25, 58, bands) is None
    assert draw_band(40, False, 31, 60, bands) is None


# -- define_forecast -------------------------------------------------------


def test_define_forecast_stores_floats_and_trimmed_text() -> None:
    model = BDMModel(status_quo_probability=0.5, q_rationale="x")
    forecast = model.define_forecast(
        "2027-06-30",
        [
            {"low": 0, "high": 50, "label": " Low ", "description": " Below half. "},
            {"low": 50, "high": 100, "label": "High", "description": "Above half."},
        ],
    )
    assert forecast == model.forecast
    assert forecast["bands"][0] == {
        "low": 0.0,
        "high": 50.0,
        "label": "Low",
        "description": "Below half.",
    }


@pytest.mark.parametrize(
    ("date", "bands", "message"),
    [
        ("30 June 2027", BANDS, "YYYY-MM-DD"),
        ("2027-02-30", BANDS, "is not a date"),
        ("2027-06-30", BANDS[:1], "list of 2 to 7 bands"),
        ("2027-06-30", BANDS * 3, "list of 2 to 7 bands"),
        ("2027-06-30", [BANDS[0], {**BANDS[1], "low": 35}, BANDS[2]], "start where"),
        (
            "2027-06-30",
            [{**BANDS[0], "low": 5}, *BANDS[1:]],
            "first band must start at 0",
        ),
        (
            "2027-06-30",
            [*BANDS[:2], {**BANDS[2], "high": 90}],
            "last band must end at 100",
        ),
        ("2027-06-30", [BANDS[0], {**BANDS[1], "label": "Low"}, BANDS[2]], "unique"),
        (
            "2027-06-30",
            [BANDS[0], {**BANDS[1], "description": " "}, BANDS[2]],
            "description",
        ),
        (
            "2027-06-30",
            [BANDS[0], {**BANDS[1], "low": 60, "high": 30}, BANDS[2]],
            "below high",
        ),
        (
            "2027-06-30",
            [BANDS[0], {**BANDS[1], "colour": "red"}, BANDS[2]],
            "unknown keys",
        ),
    ],
)
def test_define_forecast_rejects_bad_definitions(
    date: str, bands: list[dict[str, Any]], message: str
) -> None:
    model = BDMModel(status_quo_probability=0.5, q_rationale="x")
    with pytest.raises(ValueError, match=message):
        model.define_forecast(date, bands)
    assert model.forecast is None


# -- run_ensemble: inputs ---------------------------------------------------


def test_run_ensemble_needs_a_forecast_first() -> None:
    model = BDMModel(status_quo_probability=0.5, q_rationale="x")
    for name, position, capability, salience in ACTORS:
        model.add_actor(
            name, position=position, capability=capability, salience=salience
        )
    with pytest.raises(ValueError, match="define_forecast"):
        model.run_ensemble(3, ranges=_ranges(model), q_range=[0.3, 0.7])


def test_run_ensemble_lists_every_missing_and_unknown_actor() -> None:
    model = _model()
    ranges = _ranges(model)
    del ranges["Alpha"], ranges["Beta"]
    ranges["Delta"] = ranges["Gamma"]
    with pytest.raises(
        ValueError, match=r"No input ranges for Alpha, Beta\..*unknown actors: Delta"
    ):
        _run(model, ranges=ranges)


@pytest.mark.parametrize(
    ("field", "bounds", "message"),
    [
        ("position", [85, 90], "must hold the point estimate 80"),
        ("position", [70, 110], "must lie within 0-100"),
        ("capability", [50], r"must be \[low, high\]"),
        ("salience", [70, "90"], r"must be \[low, high\]"),
    ],
)
def test_run_ensemble_rejects_bad_ranges(
    field: str, bounds: list[Any], message: str
) -> None:
    model = _model()
    ranges = _ranges(model)
    ranges["Alpha"][field] = bounds
    with pytest.raises(ValueError, match=message):
        _run(model, ranges=ranges)


def test_run_ensemble_requires_every_parameter_range() -> None:
    model = _model()
    ranges = _ranges(model)
    del ranges["Beta"]["salience"]
    with pytest.raises(ValueError, match=r"Beta: salience range must be \[low, high\]"):
        _run(model, ranges=ranges)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"q_range": [0.6, 0.8]}, "must hold the point estimate 0.5"),
        ({"q_range": [0.4, 1.2]}, "must lie within 0-1"),
        ({"draws": 0}, "draws must be"),
        ({"draws": True}, "draws must be"),
        ({"seed": -1}, "seed must be"),
    ],
)
def test_run_ensemble_rejects_bad_settings(
    kwargs: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        _run(_model(), **kwargs)


# -- run_ensemble: results --------------------------------------------------


def test_same_inputs_and_seed_give_the_same_ensemble() -> None:
    model = _model()
    first = _run(model)
    assert _run(model) == first
    assert _run(_model()) == first
    assert _run(model, seed=7)["outcomes"] != first["outcomes"]


def test_defaults_are_recorded() -> None:
    model = _model()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        result = model.run_ensemble(3, ranges=_ranges(model), q_range=[0.3, 0.7])
    assert result["draws"] == DEFAULT_ENSEMBLE_DRAWS
    assert result["seed"] == DEFAULT_ENSEMBLE_SEED
    assert result["distribution"] == "triangular"
    assert result["q_range"] == [0.3, 0.7]
    assert set(result["ranges"]) == {"Alpha", "Beta", "Gamma"}


def test_zero_width_ranges_repeat_the_point_run_in_every_draw() -> None:
    model = _model()
    result = _run(model, ranges=_point_ranges(model), q_range=[0.5, 0.5], draws=5)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        run = model.run(num_rounds=3)
    outcomes = result["outcomes"]
    assert outcomes["q"] == [0.5] * 5
    assert outcomes["median"] == [run["final_median_position"]] * 5
    assert outcomes["settled"] == [run["median_stability"]["stable"]] * 5
    stability = run["median_stability"]
    assert outcomes["median_min"] == [stability["min"]] * 5
    assert outcomes["median_max"] == [stability["max"]] * 5
    tie = run["tie_rule_check"]
    assert outcomes["strict_median"] == [tie["strict_final_median"]] * 5
    assert outcomes["strict_settled"] == [tie["strict_stable"]] * 5
    assert outcomes["strict_min"] == [tie["strict_min"]] * 5
    assert outcomes["strict_max"] == [tie["strict_max"]] * 5
    assert outcomes["start_median"] == [run["median_positions"][0]] * 5
    assert outcomes["weighted_mean"] == [run["weighted_means"][0]] * 5


def test_benchmark_shares_place_each_draws_round_zero_values() -> None:
    model = _model()
    result = _run(model, draws=40)
    outcomes = result["outcomes"]
    assert model.forecast is not None
    bands = model.forecast["bands"]
    for key, field in (
        ("starting_median", "start_median"),
        ("weighted_mean", "weighted_mean"),
    ):
        shares = result["benchmark_shares"][key]
        counts = [0] * len(bands)
        for value in outcomes[field]:
            counts[band_index(value, bands)] += 1
        assert shares == [round(count / 40, 4) for count in counts]
        # A benchmark is one value per draw: every draw lands in a band.
        assert sum(shares) == pytest.approx(1.0, abs=1e-3)
    # The benchmarks come from the drawn inputs, before any round: each
    # starting median is some actor's drawn position.
    assert all(15 <= value <= 85 for value in outcomes["start_median"])


def test_each_readings_shares_and_between_bands_share_add_up_to_one() -> None:
    result = _run(_model(), draws=40)
    for reading in ("engine", "strict"):
        shares = result["band_shares"][reading]
        assert len(shares) == len(BANDS)
        total = sum(shares) + result["between_bands"][reading]
        assert total == pytest.approx(1.0, abs=1e-3)
    assert all(len(values) == 40 for values in result["outcomes"].values())


def test_draws_stay_inside_their_ranges() -> None:
    model = _model(q=0.6)
    result = _run(model, q_range=[0.5, 0.65], draws=30)
    assert all(0.5 <= q <= 0.65 for q in result["outcomes"]["q"])
    # Every median is some actor's drawn position, so it lies within the
    # union of the position ranges.
    assert all(15 <= median <= 85 for median in result["outcomes"]["median"])


def test_at_q_one_the_readings_are_one() -> None:
    model = _model(q=1.0)
    result = _run(model, q_range=[1.0, 1.0])
    outcomes = result["outcomes"]
    assert outcomes["strict_median"] == outcomes["median"]
    assert outcomes["strict_settled"] == outcomes["settled"]
    assert outcomes["strict_min"] == outcomes["median_min"]
    assert outcomes["strict_max"] == outcomes["median_max"]
    assert result["readings_agree"]
    assert result["band_shares"]["strict"] == result["band_shares"]["engine"]


def test_run_ensemble_restores_q() -> None:
    model = _model()
    _run(model)
    assert model.status_quo_probability == 0.5


def test_each_draw_counts_in_the_band_it_lands_in_or_in_none() -> None:
    model = _model()
    assert model.forecast is not None
    bands = model.forecast["bands"]
    result = _run(model, draws=30)
    outcomes = result["outcomes"]
    for reading, prefix, span in (
        ("engine", "", "median"),
        ("strict", "strict_", "strict"),
    ):
        placed = [
            draw_band(median, settled, low, high, bands)
            for median, settled, low, high in zip(
                outcomes[f"{prefix}median"],
                outcomes[f"{prefix}settled"],
                outcomes[f"{span}_min"],
                outcomes[f"{span}_max"],
                strict=True,
            )
        ]
        assert result["between_bands"][reading] == pytest.approx(
            placed.count(None) / 30, abs=1e-4
        )
        for index, share in enumerate(result["band_shares"][reading]):
            assert share == pytest.approx(placed.count(index) / 30, abs=1e-4)
        # Every span holds its final median, and a settled draw's span is narrow.
        for median, settled, low, high in zip(
            outcomes[f"{prefix}median"],
            outcomes[f"{prefix}settled"],
            outcomes[f"{span}_min"],
            outcomes[f"{span}_max"],
            strict=True,
        ):
            assert low <= median <= high
            assert not settled or high - low <= 5 + 1e-9


# -- export ----------------------------------------------------------------


def _export(model: BDMModel) -> dict[str, Any]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        results = model.run_all_scenarios(num_rounds=3)
    return json.loads(model.export_model(results))


def test_export_carries_the_forecast_and_the_ensemble() -> None:
    model = _model()
    result = _run(model)
    exported = _export(model)
    assert exported["forecast"]["resolution_date"] == "2027-06-30"
    assert [band["label"] for band in exported["forecast"]["bands"]] == [
        "Low",
        "Middle",
        "High",
    ]
    assert exported["ensemble"] == result


def test_export_leaves_out_what_was_not_run() -> None:
    model = BDMModel(status_quo_probability=0.5, q_rationale="x")
    for name, position, capability, salience in ACTORS:
        model.add_actor(
            name, position=position, capability=capability, salience=salience
        )
    exported = _export(model)
    assert "forecast" not in exported
    assert "ensemble" not in exported
    assert len(exported["input_fingerprint"]) == 64


@pytest.mark.parametrize(
    "mutate",
    [
        lambda model: model.actors["Alpha"].update(pos=75.0),
        lambda model: setattr(model, "status_quo_probability", 0.6),
        lambda model: model.define_forecast(
            "2027-06-30", [BANDS[0], {**BANDS[1], "high": 70}, {**BANDS[2], "low": 70}]
        ),
    ],
)
def test_export_refuses_an_ensemble_from_an_earlier_state(mutate: Any) -> None:
    model = _model()
    _run(model)
    mutate(model)
    with pytest.raises(ValueError, match="run_ensemble"):
        _export(model)


def test_relabelling_the_bands_keeps_the_ensemble() -> None:
    model = _model()
    _run(model)
    model.define_forecast(
        "2027-12-31", [{**band, "label": band["label"] + "!"} for band in BANDS]
    )
    assert _export(model)["forecast"]["bands"][0]["label"] == "Low!"


def test_input_fingerprint_tracks_numbers_not_prose() -> None:
    model = _model()
    _run(model)
    fingerprint = model.input_fingerprint(3)
    assert model.input_fingerprint(3) == fingerprint
    model.actors["Alpha"]["rationale"] = "Reworded."
    model.actors["Alpha"]["color"] = "#123456"
    assert model.input_fingerprint(3) == fingerprint
    assert model.input_fingerprint(4) != fingerprint
    model.actors["Alpha"]["pos"] = 79.0
    assert model.input_fingerprint(3) != fingerprint
