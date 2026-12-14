"""Tests for presentation generator."""

from __future__ import annotations

import base64
import json
import math
import re
import sys
import warnings
import zipfile
from pathlib import Path
from typing import Any

import pytest
from markupsafe import escape

from predictioneers_game import BDMModel
from predictioneers_game.bdm_engine import ModelExport, ScenarioExport
from predictioneers_game.generate_presentation import (
    ACTOR_COLOR_MIN_CONTRAST,
    ACTOR_COLOR_SUGGESTED_CONTRAST,
    ACTOR_COLOR_SURFACES,
    CONTENT_REQUIRED_FIELDS,
    EXIT_DEGENERATE,
    EXIT_INPUT_VALIDATION,
    EXIT_MISSING_CONTENT,
    EXIT_MISSING_DEPENDENCY,
    EXIT_MISSING_MODEL,
    EXIT_MISSING_TEMPLATE,
    EXIT_OK,
    EXIT_OUTPUT_ERROR,
    MODEL_REQUIRED_KEYS,
    READINGS,
    SCENARIO_REQUIRED_KEYS,
    _oklab,
    _percent,
    _resolve_skill_version,
    _script_json,
    actor_color_notes,
    build_band_view,
    build_forecast_record,
    check_degeneracy,
    collect_cautions,
    content_warnings,
    contrast_ratio,
    default_template_dir,
    load_yaml_or_json,
    main,
    range_warnings,
    reader_cautions,
    render,
    render_validated,
    rounds_unsettled,
    share_in_range,
    suggest_actor_color,
    validate_content,
    validate_model,
)
from predictioneers_game.run_model import DEFAULT_COLORS

FIXTURES = Path(__file__).parent / "fixtures"
REPO_ROOT = Path(__file__).resolve().parent.parent


MINIMAL_ACTORS = (
    ("Alpha", 80, 60, 80),
    ("Beta", 20, 50, 70),
    ("Gamma", 50, 55, 60),
)
# Inputs for which the engine itself raises each warning (one round, to
# match the round_narratives in minimal_content.yaml).
COLOCATED_ACTORS = (("Alpha", 50, 60, 70), ("Beta", 50, 40, 80), ("Gamma", 50, 50, 50))
NEAR_AGREEMENT_ACTORS = (
    ("Alpha", 48, 60, 70),
    ("Beta", 50, 40, 80),
    ("Gamma", 52, 50, 50),
)
KNIFE_EDGE_ACTORS = (("Alpha", 0, 50, 100), ("Beta", 100, 50, 100), ("Gamma", 50, 1, 1))
# Both readings of the no-challenge tie give the same median, and nothing
# else fires: a run with no caution at all.
CLEAN_ACTORS = (("Alpha", 30, 60, 80), ("Beta", 20, 50, 70), ("Gamma", 45, 55, 60))
# Actors who start apart and all end at 30 in one round: a consensus around
# a dominant actor, which cautions but does not block.
CONVERGING_ACTORS = (
    ("Alpha", 30, 90, 100),
    ("Beta", 60, 20, 30),
    ("Gamma", 60, 20, 30),
)


TEST_BANDS = [
    {"low": 0, "high": 40, "label": "Beta's way", "description": "Close to Beta."},
    {"low": 40, "high": 65, "label": "Split", "description": "Between the two."},
    {"low": 65, "high": 100, "label": "Alpha's way", "description": "Close to Alpha."},
]


def _define_and_run_ensemble(model: BDMModel, num_rounds: int) -> None:
    model.define_forecast("2027-06-30", TEST_BANDS)
    ranges = {
        name: {
            "position": [max(0.0, data["pos"] - 5), min(100.0, data["pos"] + 5)],
            "capability": [max(0.0, data["cap"] - 5), min(100.0, data["cap"] + 5)],
            "salience": [max(0.0, data["sal"] - 5), min(100.0, data["sal"] + 5)],
        }
        for name, data in model.actors.items()
    }
    q = model.status_quo_probability
    model.run_ensemble(
        num_rounds, ranges=ranges, q_range=[max(0.0, q - 0.1), q], draws=20
    )


def _minimal_model_json(
    tmp_path: Path,
    *,
    include_q_sensitivity: bool = False,
    include_ensemble: bool = True,
    actors: tuple[tuple[str, float, float, float], ...] = MINIMAL_ACTORS,
) -> Path:
    model = BDMModel(
        status_quo_probability=0.6,
        q_rationale="Moderate status-quo bias for presentation smoke test",
    )
    colors = ("#4a7fb5", "#2d6060", "#a87232")
    for (name, position, capability, salience), color in zip(
        actors, colors, strict=True
    ):
        model.add_actor(
            name,
            position=position,
            capability=capability,
            salience=salience,
            color=color,
        )
    # Tests that build a degenerate or knife-edge model check the renderer's
    # output, not the engine's UserWarnings.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        if include_q_sensitivity:
            model.run_q_sensitivity(num_rounds=1)
        if include_ensemble:
            _define_and_run_ensemble(model, num_rounds=1)
        results = model.run(num_rounds=1)
    all_results = {"baseline": results}
    path = tmp_path / "model.json"
    path.write_text(model.export_model(all_results), encoding="utf-8")
    return path


def _run_main(monkeypatch: pytest.MonkeyPatch, args: list[object]) -> int:
    monkeypatch.setattr(
        "sys.argv",
        ["predictioneers-render", *(str(arg) for arg in args)],
    )
    return main()


def test_validate_model_rejects_incomplete() -> None:
    with pytest.raises(ValueError, match="missing required keys"):
        validate_model({"actors": []})


def _declared_keys(typed_dict: Any) -> set[str]:
    return set(typed_dict.__required_keys__ | typed_dict.__optional_keys__)


def test_export_types_match_the_export_and_the_validator(tmp_path: Path) -> None:
    """export_model() writes exactly the keys its TypedDicts declare, and
    the renderer requires none that they don't."""
    model = json.loads(
        _minimal_model_json(
            tmp_path, include_q_sensitivity=True, include_ensemble=True
        ).read_text()
    )
    assert set(model) == _declared_keys(ModelExport)
    for scenario in model["scenarios"].values():
        assert set(scenario) == _declared_keys(ScenarioExport)
    assert _declared_keys(ModelExport) >= MODEL_REQUIRED_KEYS
    assert _declared_keys(ScenarioExport) >= SCENARIO_REQUIRED_KEYS


def test_validate_model_rejects_old_weighted_mean_only_shape() -> None:
    with pytest.raises(ValueError, match="missing required keys"):
        validate_model(
            {
                "actors": [{"name": "A"}],
                "position_history": {"A": [1]},
                "weighted_means": [1],
                "scenarios": {},
            }
        )


def test_validate_model_requires_q_rationale(tmp_path: Path) -> None:
    model_path = _minimal_model_json(tmp_path)
    model = json.loads(model_path.read_text(encoding="utf-8"))
    del model["run_config"]["q_rationale"]

    with pytest.raises(ValueError, match="q_rationale"):
        validate_model(model)


def test_validate_model_rejects_non_default_issue_bounds(tmp_path: Path) -> None:
    model_path = _minimal_model_json(tmp_path)
    model = json.loads(model_path.read_text(encoding="utf-8"))
    model["run_config"]["issue_min"] = 4.0
    model["run_config"]["issue_max"] = 10.0

    with pytest.raises(ValueError, match=r"issue_min=0\.0 and issue_max=100\.0"):
        validate_model(model)


@pytest.mark.parametrize(
    "color", ["red", "#abc", "#4a7fb5aa", "#4a7fb5;background:url(x)", None]
)
def test_validate_model_rejects_non_hex_actor_color(
    tmp_path: Path, color: object
) -> None:
    model = json.loads(_minimal_model_json(tmp_path).read_text(encoding="utf-8"))
    model["actors"][0]["color"] = color
    with pytest.raises(ValueError, match="6-digit hex"):
        validate_model(model)


@pytest.mark.parametrize(
    ("field", "value", "expected"),
    [
        ("actors", [], "contains no actors"),
        ("generated_at", 123, "generated_at must be a string"),
    ],
)
def test_validate_model_rejects_bad_top_level_values(
    tmp_path: Path, field: str, value: object, expected: str
) -> None:
    model = json.loads(_minimal_model_json(tmp_path).read_text(encoding="utf-8"))
    model[field] = value
    with pytest.raises(ValueError, match=expected):
        validate_model(model)


def test_main_rejects_a_non_string_generated_at(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model_path = _minimal_model_json(tmp_path)
    model = json.loads(model_path.read_text(encoding="utf-8"))
    model["generated_at"] = 123
    model_path.write_text(json.dumps(model), encoding="utf-8")
    output = tmp_path / "out.html"

    exit_code = _run_main(
        monkeypatch, [model_path, FIXTURES / "minimal_content.yaml", "-o", output]
    )

    assert exit_code == EXIT_INPUT_VALIDATION
    assert not output.exists()


def test_main_renders_json_content_without_pyyaml(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    content_path = tmp_path / "content.json"
    content_path.write_text(json.dumps(_load_minimal_content()), encoding="utf-8")
    model_path = _minimal_model_json(tmp_path)
    output = tmp_path / "out.html"
    monkeypatch.setitem(sys.modules, "yaml", None)

    exit_code = _run_main(monkeypatch, [model_path, content_path, "-o", output])

    assert exit_code == EXIT_OK
    assert output.is_file()


def test_main_names_pyyaml_when_yaml_content_needs_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    model_path = _minimal_model_json(tmp_path)
    monkeypatch.setitem(sys.modules, "yaml", None)

    exit_code = _run_main(
        monkeypatch,
        [model_path, FIXTURES / "minimal_content.yaml", "-o", tmp_path / "o.html"],
    )

    assert exit_code == EXIT_MISSING_DEPENDENCY
    err = capsys.readouterr().err
    assert "Missing renderer dependency: pyyaml" in err
    assert "as JSON" in err
    assert "--user" not in err


def test_main_rejects_content_that_is_not_valid_yaml(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    content_path = tmp_path / "content.yaml"
    content_path.write_text("metadata: [unclosed\n", encoding="utf-8")

    exit_code = _run_main(
        monkeypatch,
        [_minimal_model_json(tmp_path), content_path, "-o", tmp_path / "o.html"],
    )

    assert exit_code == EXIT_INPUT_VALIDATION
    assert "is not valid YAML" in capsys.readouterr().err


def test_main_rejects_content_that_is_not_a_mapping(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    content_path = tmp_path / "content.yaml"
    content_path.write_text("- a list\n- not a mapping\n", encoding="utf-8")
    output = tmp_path / "out.html"

    exit_code = _run_main(
        monkeypatch, [_minimal_model_json(tmp_path), content_path, "-o", output]
    )

    assert exit_code == EXIT_INPUT_VALIDATION
    assert not output.exists()
    with pytest.raises(ValueError, match="Expected mapping"):
        load_yaml_or_json(content_path)


def test_validate_content_rejects_incomplete() -> None:
    with pytest.raises(ValueError, match="missing required top-level keys"):
        validate_content({"metadata": {}})


def _load_minimal_content() -> dict[str, Any]:
    import yaml

    return yaml.safe_load(
        (FIXTURES / "minimal_content.yaml").read_text(encoding="utf-8")
    )


def test_validate_content_requires_prediction_range_low_and_high() -> None:
    content = _load_minimal_content()
    del content["prediction"]["range_low"]
    with pytest.raises(ValueError, match=r"prediction missing keys.*range_low"):
        validate_content(content)


@pytest.mark.parametrize(
    "value",
    [
        "fifty",
        # YAML reads `yes` as True, and bool is an int subclass in Python.
        True,
    ],
)
def test_validate_content_rejects_non_numeric_range(value: object) -> None:
    content = _load_minimal_content()
    content["prediction"]["range_low"] = value
    with pytest.raises(ValueError, match="range_low must be numeric"):
        validate_content(content)


def test_validate_content_rejects_out_of_bounds_range() -> None:
    content = _load_minimal_content()
    content["prediction"]["range_high"] = 150
    with pytest.raises(
        ValueError, match=r"range_high=150.*outside the .0, 100. spectrum"
    ):
        validate_content(content)


def test_validate_content_rejects_inverted_range() -> None:
    content = _load_minimal_content()
    content["prediction"]["range_low"] = 60.0
    content["prediction"]["range_high"] = 40.0
    with pytest.raises(
        ValueError, match=r"range_low.*must be <= prediction.range_high"
    ):
        validate_content(content)


def test_validate_content_accepts_optional_key_finding_caveat() -> None:
    content = _load_minimal_content()
    content["dynamics_section"]["key_finding_caveat"] = (
        "Conditional on a credible center."
    )
    validate_content(content)


def test_validate_content_rejects_non_string_key_finding_caveat() -> None:
    content = _load_minimal_content()
    content["dynamics_section"]["key_finding_caveat"] = 42
    with pytest.raises(ValueError, match="key_finding_caveat must be a string"):
        validate_content(content)


def test_validate_content_accepts_optional_scenario_caveats() -> None:
    content = _load_minimal_content()
    content["scenarios_section"]["scenario_caveats"] = {
        "baseline": "Holds only while the arbiter is credible.",
    }
    validate_content(content)


def test_validate_content_rejects_non_dict_scenario_caveats() -> None:
    content = _load_minimal_content()
    content["scenarios_section"]["scenario_caveats"] = ["not a dict"]
    with pytest.raises(ValueError, match="scenario_caveats must be a dict"):
        validate_content(content)


@pytest.mark.parametrize(
    "caveats",
    [{"baseline": 123}, {1: "A YAML key written as a bare number."}],
    ids=["non-string-value", "non-string-key"],
)
def test_validate_content_rejects_non_string_scenario_caveats(
    caveats: dict[object, object],
) -> None:
    content = _load_minimal_content()
    content["scenarios_section"]["scenario_caveats"] = caveats
    with pytest.raises(ValueError, match="scenario_caveats must map string"):
        validate_content(content)


def test_default_template_dir_exists() -> None:
    tdir = default_template_dir()
    assert (tdir / "presentation.html.j2").is_file()


def test_resolve_skill_version_returns_installed_metadata_version() -> None:
    """In dev (uv sync) the package metadata is registered, so the resolver
    must return that version rather than the placeholder in __init__.py."""
    import re

    version = _resolve_skill_version()
    assert version != "0.0.0+placeholder"
    assert version != "unknown"
    assert re.match(r"^\d+\.\d+\.\d+", version), (
        f"Unexpected version format: {version!r}"
    )


def test_render_smoke(tmp_path: Path) -> None:
    model_path = _minimal_model_json(tmp_path)
    content_path = FIXTURES / "minimal_content.yaml"
    html = render(model_path, content_path)
    assert "<!DOCTYPE html>" in html
    assert "<noscript>" in html
    assert "Minimal BDM Analysis" in html
    assert "const actors =" in html
    assert "const medianPositions =" in html
    assert "Median/Condorcet Outcome" in html
    assert "Status Quo Probability" in html
    assert "Polarization Index" in html
    assert "Act I" in html or "The Situation" in html


def test_script_json_escapes_markup_and_preserves_key_order() -> None:
    value = {"zeta": "</script><b>&amp;", "alpha": [1, 2]}
    encoded = _script_json(value)
    assert not any(char in encoded for char in "<>&")
    assert json.loads(encoded) == value
    # Unlike Jinja's |tojson, key order survives (scenario tab order).
    assert list(json.loads(encoded)) == ["zeta", "alpha"]


def test_render_cannot_be_broken_out_of_by_actor_names(tmp_path: Path) -> None:
    hostile = '</script><img src=x onerror="alert(1)">'
    model = BDMModel(status_quo_probability=0.6, q_rationale="Hostile-name fixture")
    model.add_actor(hostile, position=80, capability=60, salience=80)
    model.add_actor("A & B <Corp>", position=20, capability=50, salience=70)
    model.add_actor("Gamma", position=50, capability=55, salience=60)
    _define_and_run_ensemble(model, num_rounds=1)
    model.define_forecast(
        "2027-06-30",
        [
            {**TEST_BANDS[0], "label": hostile, "description": "A & B <Corp>"},
            *TEST_BANDS[1:],
        ],
    )
    model_path = tmp_path / "model.json"
    model_path.write_text(
        model.export_model({"baseline": model.run(num_rounds=1)}), encoding="utf-8"
    )
    html = render(model_path, FIXTURES / "minimal_content.yaml")
    assert hostile not in html
    assert "<img src=x" not in html
    assert "A & B <Corp>" not in html
    assert "A \\u0026 B \\u003cCorp\\u003e" in html
    # Band labels and descriptions are text too.
    assert "&lt;/script&gt;&lt;img src=x" in html
    assert "A &amp; B &lt;Corp&gt;" in html


def test_render_font_stylesheet_does_not_block_rendering(tmp_path: Path) -> None:
    html = render(_minimal_model_json(tmp_path), FIXTURES / "minimal_content.yaml")
    head = html.split("</head>", 1)[0]
    outside_noscript = re.sub(r"<noscript>.*?</noscript>", "", head, flags=re.S)
    stylesheets = re.findall(r'<link[^>]*rel="stylesheet"[^>]*>', outside_noscript)
    assert stylesheets
    for link in stylesheets:
        assert 'media="print"' in link
        assert "onload=" in link
    assert re.search(r'<noscript><link rel="stylesheet" href="https://fonts', head)


def test_render_fade_in_hides_text_only_when_js_runs(tmp_path: Path) -> None:
    html = render(_minimal_model_json(tmp_path), FIXTURES / "minimal_content.yaml")
    head = html.split("</head>", 1)[0]
    assert "document.documentElement.classList.add('js')" in head
    assert "classList.remove('js')" in head
    assert ".js .fade-in { opacity: 0;" in html
    assert not re.search(r"(?<!\.js )\.fade-in \{ opacity: 0", html)


def test_template_builds_actor_rows_without_markup_interpolation() -> None:
    template = (default_template_dir() / "presentation.html.j2").read_text(
        encoding="utf-8"
    )
    assert "pinnedActorName" not in template
    assert "function toggleActorPin(actor, row)" in template
    assert "${actor.name}" not in template
    assert "${actor.color}" not in template
    assert "|| actor.pos" not in template


def test_render_includes_generator_meta(tmp_path: Path) -> None:
    model_path = _minimal_model_json(tmp_path)
    content_path = FIXTURES / "minimal_content.yaml"
    html = render(model_path, content_path)
    assert '<meta name="generator" content="predictioneers-game v' in html


def test_render_includes_q_sensitivity_panel(tmp_path: Path) -> None:
    model_path = _minimal_model_json(tmp_path, include_q_sensitivity=True)
    content_path = FIXTURES / "minimal_content.yaml"
    html = render(model_path, content_path)

    assert "Q Sensitivity" in html
    assert 'id="qChart"' in html
    assert "q-chart-range-band" in html
    assert "q-chart-dot-baseline" in html
    assert "const qSensitivity =" in html
    assert "const qSensitivityBaseline =" in html
    assert '"q": 0.4' in html
    assert '"q": 0.8' in html


def test_render_q_chart_omitted_when_no_sensitivity(tmp_path: Path) -> None:
    """No q_sensitivity rows in model.json -> the `{% if q_sensitivity %}`
    guard suppresses the chart element. CSS for the chart still lives in
    the style block; only the chart body is conditional."""
    model_path = _minimal_model_json(tmp_path, include_q_sensitivity=False)
    content_path = FIXTURES / "minimal_content.yaml"
    html = render(model_path, content_path)

    assert 'id="qChart"' not in html
    assert "How robust is the forecast" not in html


def test_render_q_chart_tooltip_mode_attribute(tmp_path: Path) -> None:
    """The shared tooltip div defaults to actor mode; the Q-mode slots
    exist so JS can toggle data-mode on hover/click without injecting HTML."""
    model_path = _minimal_model_json(tmp_path, include_q_sensitivity=True)
    content_path = FIXTURES / "minimal_content.yaml"
    html = render(model_path, content_path)

    assert 'data-mode="actor"' in html
    assert "tooltip-param-actor" in html
    assert "tooltip-param-q" in html
    assert 'id="ttQ"' in html
    assert 'id="ttMedian"' in html
    assert 'id="ttWm"' in html


def test_render_emits_trust_layer_components(tmp_path: Path) -> None:
    """The trust-layer refactor adds: provenance footer with citation
    block, base64 model.json download, prediction band, inline caveat
    slots, tap-pin tooltip JS, and a print stylesheet. Smoke-check that
    every one of them ended up in the rendered HTML."""
    model_path = _minimal_model_json(tmp_path)
    content_path = FIXTURES / "minimal_content.yaml"
    html = render(model_path, content_path)

    assert 'id="provenance"' in html
    assert "Provenance &amp; Citation" in html
    assert "predictioneers-game v" in html
    assert (
        "Scholz, Calbert & Smith (2011) BDM reconstruction, with Bueno de Mesquita's "
        "1985 no-challenge utilities"
    ) in html
    assert 'class="citation-block"' in html
    assert "data:application/json;base64," in html
    assert 'id="copyCitationBtn"' in html
    assert "prediction-axis-band" in html
    assert "scenario-bar-band" in html
    assert 'id="scenarioCaveat"' in html
    assert "pinTooltip" in html
    assert 'id="tooltipClose"' in html
    assert "@media print" in html
    assert 'class="print-note"' in html


def test_render_drops_safe_danger_colors(tmp_path: Path) -> None:
    """getMeanColor and its --safe / --danger palette encoded a value
    judgment the model never made. Make sure they didn't sneak back in."""
    model_path = _minimal_model_json(tmp_path)
    content_path = FIXTURES / "minimal_content.yaml"
    html = render(model_path, content_path)

    assert "getMeanColor" not in html
    assert "var(--safe)" not in html
    assert "var(--danger)" not in html


def test_render_prediction_band_dimensions(tmp_path: Path) -> None:
    """The prediction-band overlay derives its width/left from
    prediction.range_low / range_high in the content YAML."""
    model_path = _minimal_model_json(tmp_path)
    content_path = FIXTURES / "minimal_content.yaml"
    # Minimal fixture has range_low=45, range_high=55 (width 10)
    html = render(model_path, content_path)

    assert "left:45.00%; width:10.00%" in html


def test_render_inline_caveats_present_when_authored(tmp_path: Path) -> None:
    import yaml

    model_path = _minimal_model_json(tmp_path)
    content = _load_minimal_content()
    content["dynamics_section"]["key_finding_caveat"] = (
        "If X breaks, the finding does not hold."
    )
    content["scenarios_section"]["scenario_caveats"] = {
        "baseline": "Baseline assumes Y."
    }
    content_path = tmp_path / "content.yaml"
    content_path.write_text(yaml.dump(content), encoding="utf-8")

    html = render(model_path, content_path)

    assert "If X breaks, the finding does not hold." in html
    assert '"caveat": "Baseline assumes Y."' in html


def test_render_provenance_includes_generated_at_when_present(tmp_path: Path) -> None:
    model_path = _minimal_model_json(tmp_path)
    model = json.loads(model_path.read_text(encoding="utf-8"))
    assert "generated_at" in model  # engine wrote it

    html = render(model_path, FIXTURES / "minimal_content.yaml")
    assert model["generated_at"] in html


def test_render_provenance_falls_back_when_generated_at_missing(
    tmp_path: Path,
) -> None:
    model_path = _minimal_model_json(tmp_path)
    model = json.loads(model_path.read_text(encoding="utf-8"))
    del model["generated_at"]
    model_path.write_text(json.dumps(model), encoding="utf-8")

    html = render(model_path, FIXTURES / "minimal_content.yaml")
    assert "not recorded" in html


def test_render_round_narrative_count_mismatch(tmp_path: Path) -> None:
    import yaml

    model_path = _minimal_model_json(tmp_path)
    content = yaml.safe_load(
        (FIXTURES / "minimal_content.yaml").read_text(encoding="utf-8")
    )
    content["dynamics_section"]["round_narratives"] = ["only one"]
    broken_path = tmp_path / "broken.yaml"
    broken_path.write_text(yaml.dump(content), encoding="utf-8")
    with pytest.raises(ValueError, match="round_narratives"):
        render(model_path, broken_path)


def test_main_returns_success_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model_path = _minimal_model_json(tmp_path)
    output_path = tmp_path / "presentation.html"

    exit_code = _run_main(
        monkeypatch,
        [model_path, FIXTURES / "minimal_content.yaml", "-o", output_path],
    )

    assert exit_code == EXIT_OK
    assert output_path.is_file()


def test_main_returns_missing_model_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    content_path = tmp_path / "content.yaml"
    content_path.write_text("{}", encoding="utf-8")

    exit_code = _run_main(monkeypatch, [tmp_path / "missing.json", content_path])

    assert exit_code == EXIT_MISSING_MODEL


def test_main_returns_missing_content_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model_path = tmp_path / "model.json"
    model_path.write_text("{}", encoding="utf-8")

    exit_code = _run_main(monkeypatch, [model_path, tmp_path / "missing.yaml"])

    assert exit_code == EXIT_MISSING_CONTENT


def test_main_returns_missing_template_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model_path = tmp_path / "model.json"
    content_path = tmp_path / "content.yaml"
    model_path.write_text("{}", encoding="utf-8")
    content_path.write_text("{}", encoding="utf-8")

    exit_code = _run_main(
        monkeypatch,
        [model_path, content_path, "--template-dir", tmp_path / "missing-templates"],
    )

    assert exit_code == EXIT_MISSING_TEMPLATE


def test_main_returns_validation_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model_path = tmp_path / "model.json"
    model_path.write_text("{}", encoding="utf-8")

    exit_code = _run_main(monkeypatch, [model_path, FIXTURES / "minimal_content.yaml"])

    assert exit_code == EXIT_INPUT_VALIDATION


def test_main_returns_output_error_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model_path = _minimal_model_json(tmp_path)

    exit_code = _run_main(
        monkeypatch,
        [model_path, FIXTURES / "minimal_content.yaml", "-o", tmp_path],
    )

    assert exit_code == EXIT_OUTPUT_ERROR


def test_check_degeneracy_returns_empty_when_clean() -> None:
    data = {
        "degeneracy_warnings": [],
        "position_history": {"A": [60.0, 70.0], "B": [40.0, 30.0]},
        "polarization_index": 0.4,
        "scenarios": {
            "baseline": {
                "actors": {"A": 70.0, "B": 30.0},
                "degeneracy_warnings": [],
                "polarization_index": 0.4,
            },
        },
    }
    assert check_degeneracy(data) == []


def test_check_degeneracy_labels_each_run_once() -> None:
    # export_model() writes the baseline twice: at the top level and under
    # scenarios["baseline"]. Its warnings must be reported once.
    data = {
        "degeneracy_warnings": ["TOTAL_CONVERGENCE: all at 50.0."],
        "scenarios": {
            "baseline": {"degeneracy_warnings": ["TOTAL_CONVERGENCE: all at 50.0."]},
            "alt": {"degeneracy_warnings": ["LOW_POLARIZATION: span 0.03."]},
        },
    }
    assert check_degeneracy(data) == [
        "[baseline] TOTAL_CONVERGENCE: all at 50.0.",
        "[alt] LOW_POLARIZATION: span 0.03.",
    ]


def test_check_degeneracy_does_not_rederive_engine_checks() -> None:
    # The engine is the only detector: identical final positions and a low
    # polarization index are not flagged unless the engine flagged them.
    data = {
        "degeneracy_warnings": [],
        "position_history": {"A": [40.0, 50.0], "B": [60.0, 50.0]},
        "polarization_index": 0.0,
        "scenarios": {
            "alt": {
                "actors": {"A": 50.0, "B": 50.0},
                "degeneracy_warnings": [],
                "polarization_index": 0.01,
            },
        },
    }
    assert check_degeneracy(data) == []


def test_collect_cautions_labels_each_run_once() -> None:
    data = {
        "cautions": ["UNSTABLE_MEDIAN: moves."],
        "scenarios": {
            "baseline": {"cautions": ["UNSTABLE_MEDIAN: moves."]},
            "alt": {"cautions": ["KNIFE_EDGE_MEDIAN: tips."]},
            "calm": {"cautions": []},
        },
    }
    assert collect_cautions(data) == [
        "[baseline] UNSTABLE_MEDIAN: moves.",
        "[alt] KNIFE_EDGE_MEDIAN: tips.",
    ]


def test_collect_cautions_reports_q_sweep_rows_without_blocking() -> None:
    # A degenerate neighbor is a caution, not a block: the sweep isn't the
    # forecast, but the analyst must not use that Q to set the range.
    data = {
        "cautions": [],
        "scenarios": {"baseline": {"cautions": []}},
        "q_sensitivity": [
            {
                "q": 0.3,
                "degeneracy_warnings": ["POST_CONVERGENCE_OSCILLATION: again."],
                "cautions": ["UNSTABLE_MEDIAN: moves.", "TIE_RULE_SENSITIVE: 5."],
            },
            {
                "q": 0.7,
                "degeneracy_warnings": [],
                "cautions": ["KNIFE_EDGE_MEDIAN: tips.", "TIE_RULE_SENSITIVE: 4."],
            },
        ],
    }
    # Only what the page flags for a neighbor is printed: its knife-edge
    # and tie-rule cautions are the baseline's to report.
    assert collect_cautions(data) == [
        "[Q=0.30] POST_CONVERGENCE_OSCILLATION: again.",
        "[Q=0.30] UNSTABLE_MEDIAN: moves.",
    ]
    assert check_degeneracy({**data, "degeneracy_warnings": []}) == []


def test_validate_model_requires_q_row_diagnostics(tmp_path: Path) -> None:
    model_path = _minimal_model_json(tmp_path, include_q_sensitivity=True)
    model = json.loads(model_path.read_text(encoding="utf-8"))
    del model["q_sensitivity"][0]["degeneracy_warnings"]
    del model["q_sensitivity"][0]["median_stability"]

    with pytest.raises(ValueError, match=r"q_sensitivity\[0\]\.degeneracy_warnings"):
        validate_model(model)


def test_render_names_a_flagged_q_neighbor(tmp_path: Path) -> None:
    model_path = _minimal_model_json(tmp_path, include_q_sensitivity=True)
    model = json.loads(model_path.read_text(encoding="utf-8"))
    for row in model["q_sensitivity"]:
        row["degeneracy_warnings"] = []
        row["median_stability"]["stable"] = True
    model_path.write_text(json.dumps(model), encoding="utf-8")
    clean = render(model_path, FIXTURES / "minimal_content.yaml")
    assert 'id="qChartFlags"' not in clean

    first = model["q_sensitivity"][0]
    first["degeneracy_warnings"] = ["POST_CONVERGENCE_OSCILLATION: settles, moves."]
    first["median_stability"]["stable"] = False
    model_path.write_text(json.dumps(model), encoding="utf-8")
    html = render(model_path, FIXTURES / "minimal_content.yaml")

    caption = html[html.index('id="qChartFlags"') :]
    caption = caption[: caption.index("</p>")]
    assert f"Q = {first['q']:.2f}" in caption
    assert "positions oscillate after settling; the median doesn't settle" in caption


def test_main_refuses_to_render_degenerate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    model_path = _minimal_model_json(tmp_path)
    model = json.loads(model_path.read_text(encoding="utf-8"))
    model["degeneracy_warnings"] = ["TOTAL_CONVERGENCE: all actors at 50.0."]
    model_path.write_text(json.dumps(model), encoding="utf-8")

    output_path = tmp_path / "presentation.html"
    exit_code = _run_main(
        monkeypatch,
        [model_path, FIXTURES / "minimal_content.yaml", "-o", output_path],
    )

    assert exit_code == EXIT_DEGENERATE
    assert not output_path.exists()
    err = capsys.readouterr().err
    assert "WARNING: Degenerate model output detected" in err
    assert "TOTAL_CONVERGENCE" in err
    assert "[baseline]" in err
    assert "Refusing to render" in err


def test_main_allow_degenerate_flag_permits_render(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    model_path = _minimal_model_json(tmp_path)
    model = json.loads(model_path.read_text(encoding="utf-8"))
    model["degeneracy_warnings"] = ["TOTAL_CONVERGENCE: all actors at 50.0."]
    model_path.write_text(json.dumps(model), encoding="utf-8")

    output_path = tmp_path / "presentation.html"
    exit_code = _run_main(
        monkeypatch,
        [
            model_path,
            FIXTURES / "minimal_content.yaml",
            "-o",
            output_path,
            "--allow-degenerate",
        ],
    )

    assert exit_code == EXIT_OK
    assert output_path.is_file()
    err = capsys.readouterr().err
    assert "WARNING: Degenerate model output detected" in err
    assert "--allow-degenerate was passed" in err


def test_main_detects_per_scenario_degeneracy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    model_path = _minimal_model_json(tmp_path)
    model = json.loads(model_path.read_text(encoding="utf-8"))
    model["scenarios"]["alt_scenario"] = {
        **model["scenarios"]["baseline"],
        "title": "Alt",
        "description": "Synthetic test scenario",
        "degeneracy_warnings": ["TOTAL_CONVERGENCE: all 3 actors share position."],
    }
    model_path.write_text(json.dumps(model), encoding="utf-8")

    exit_code = _run_main(
        monkeypatch,
        [
            model_path,
            FIXTURES / "minimal_content.yaml",
            "-o",
            tmp_path / "presentation.html",
        ],
    )

    assert exit_code == EXIT_DEGENERATE
    err = capsys.readouterr().err
    assert "[alt_scenario] TOTAL_CONVERGENCE" in err


@pytest.mark.parametrize(
    ("actors", "code"),
    [
        pytest.param(COLOCATED_ACTORS, "NO_DISAGREEMENT", id="start-together"),
        pytest.param(NEAR_AGREEMENT_ACTORS, "NO_DISAGREEMENT", id="start-close"),
    ],
)
def test_main_refuses_what_the_engine_flags(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    actors: tuple[tuple[str, float, float, float], ...],
    code: str,
) -> None:
    # End to end: the engine detects, export_model() records, main() refuses.
    model_path = _minimal_model_json(tmp_path, actors=actors)
    output_path = tmp_path / "presentation.html"

    exit_code = _run_main(
        monkeypatch,
        [model_path, FIXTURES / "minimal_content.yaml", "-o", output_path],
    )

    assert exit_code == EXIT_DEGENERATE
    assert not output_path.exists()
    err = capsys.readouterr().err
    assert f"[baseline] {code}" in err
    assert err.count(f"] {code}") == 1  # the baseline's copy is not repeated


def test_main_renders_a_convergence_from_disagreement_with_a_caution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model_path = _minimal_model_json(tmp_path, actors=CONVERGING_ACTORS)
    model = json.loads(model_path.read_text(encoding="utf-8"))
    assert model["degeneracy_warnings"] == []
    assert [c.split(":")[0] for c in model["cautions"]] == ["TOTAL_CONVERGENCE"]
    output_path = tmp_path / "presentation.html"

    exit_code = _run_main(
        monkeypatch,
        [model_path, FIXTURES / "minimal_content.yaml", "-o", output_path],
    )

    assert exit_code == EXIT_OK
    html = output_path.read_text(encoding="utf-8")
    assert "<strong>Total convergence.</strong> Every actor ends at 30.0." in html
    assert 'aria-label="Degenerate run warning"' not in html


def test_main_rejects_a_model_from_an_older_engine(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Engines before 0.7.0 did not check LOW_POLARIZATION, so their files
    # cannot be trusted to have passed every degeneracy check.
    model_path = _minimal_model_json(tmp_path)
    model = json.loads(model_path.read_text(encoding="utf-8"))
    for section in (model, *model["scenarios"].values()):
        for key in ("cautions", "median_stability", "median_pivot"):
            section.pop(key)
    _write_json(model_path, model)

    exit_code = _run_main(
        monkeypatch,
        [
            model_path,
            FIXTURES / "minimal_content.yaml",
            "-o",
            tmp_path / "presentation.html",
        ],
    )

    assert exit_code == EXIT_INPUT_VALIDATION
    err = capsys.readouterr().err
    assert "older than 0.7.0" in err
    assert "cautions, median_pivot, median_stability" in err


def test_main_prints_cautions_and_still_renders(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    model_path = _minimal_model_json(tmp_path, actors=KNIFE_EDGE_ACTORS)
    model = json.loads(model_path.read_text(encoding="utf-8"))
    assert model["cautions"]  # the fixture must exercise the caution path
    output_path = tmp_path / "presentation.html"

    exit_code = _run_main(
        monkeypatch,
        [model_path, FIXTURES / "minimal_content.yaml", "-o", output_path],
    )

    assert exit_code == EXIT_OK
    err = capsys.readouterr().err
    for caution in model["cautions"]:
        assert f"CAUTION: [baseline] {caution}" in err
    assert "Degenerate" not in err
    html = output_path.read_text(encoding="utf-8")
    assert '<span class="model-cautions-label">Model cautions</span>' in html


def test_render_shows_degenerate_banner_and_citation_line(tmp_path: Path) -> None:
    model_path = _minimal_model_json(tmp_path)
    model = json.loads(model_path.read_text(encoding="utf-8"))
    model["degeneracy_warnings"] = ["TOTAL_CONVERGENCE: <b>Alpha</b> & co agree."]
    _write_json(model_path, model)

    html = render(model_path, FIXTURES / "minimal_content.yaml")

    # Once in the hero, once in the prediction box.
    assert html.count('aria-label="Degenerate run warning"') == 2
    assert "Degenerate run · not a valid forecast" in html
    assert (
        "[baseline] TOTAL_CONVERGENCE: &lt;b&gt;Alpha&lt;/b&gt; &amp; co agree." in html
    )
    assert "<b>Alpha</b>" not in html
    citation = re.search(r'id="citationBlock">(.*?)</pre>', html, re.S)
    assert citation is not None
    assert (
        citation.group(1)
        .rstrip()
        .endswith(
            "DEGENERATE RUN: rendered despite degeneracy warnings; not a valid forecast"
        )
    )


def test_render_clean_run_has_no_banner_or_cautions(tmp_path: Path) -> None:
    model_path = _minimal_model_json(tmp_path, actors=CLEAN_ACTORS)
    model = json.loads(model_path.read_text(encoding="utf-8"))
    assert model["degeneracy_warnings"] == []
    assert model["cautions"] == []

    html = render(model_path, FIXTURES / "minimal_content.yaml")

    assert 'aria-label="Degenerate run warning"' not in html
    assert "DEGENERATE RUN" not in html
    assert '<span class="model-cautions-label">Model cautions</span>' not in html
    assert 'class="prediction-axis-spread"' not in html


def _flip(
    actor: str, parameter: str, value: float, start: float, end: float
) -> dict[str, Any]:
    return {
        "actor": actor,
        "parameter": parameter,
        "value": value,
        "start_median": start,
        "end_median": end,
    }


def _tie_check(
    *, sensitive: bool, strict: float = 9.699, span: tuple[float, float] | None = None
) -> dict[str, Any]:
    low, high = span or (strict, strict)
    return {
        "applies": True,
        "strict_final_median": strict,
        "strict_median_positions": [7.0, strict],
        "strict_min": low,
        "strict_max": high,
        "strict_stable": span is None,
        "max_difference": max(abs(low - 9.699), abs(high - 9.699)),
        "sensitive": sensitive,
    }


def test_knife_edge_note_says_when_only_the_starting_median_moves() -> None:
    run = {
        "cautions": [],
        "polarization_index": 0.4,
        "tie_rule_check": _tie_check(sensitive=False),
        "median_stability": {
            "extra_rounds": 8,
            "min": 100.0,
            "max": 100.0,
            "range": 0.0,
            "stable": True,
        },
        "median_pivot": {
            "position": 100.0,
            "actors": ["Mayor"],
            "slack_share": 0.0385,
            "step": 5.0,
            "flips": [
                _flip("Mayor", "capability", 70.0, 75.0, 100.0),
                _flip("Union", "salience", 85.0, 75.0, 100.0),
            ],
        },
    }

    (note,) = reader_cautions(run)

    assert note["label"] == "Knife-edge median"
    assert "No 5-point change" in note["text"]
    assert "median of the final positions, 100.0" in note["text"]
    assert "tips it" not in note["text"]
    assert (
        "(Mayor's capability at 70 (to 75); Union's salience at 85 (to 75))"
        in (note["text"])
    )
    assert "takes a new run of the model" in note["text"]


def test_reader_cautions_follow_the_engine_fields() -> None:
    run = {
        "cautions": [],
        "polarization_index": 0.4,
        "tie_rule_check": _tie_check(sensitive=False),
        "median_stability": {
            "extra_rounds": 8,
            "min": 7.0,
            "max": 9.899,
            "range": 2.899,
            "stable": False,
        },
        "median_pivot": {
            "position": 9.699,
            "actors": ["France"],
            "slack_share": 0.0037,
            "step": 5.0,
            "flips": [
                _flip("A", "capability", 45.0, 4.0, 4.0),
                _flip("A", "salience", 95.0, 10.0, 9.699),
                _flip("C", "capability", 0.0, 9.699, 10.0),
                _flip("D", "salience", 5.0, 4.0, 4.0),
            ],
        },
    }

    notes = reader_cautions(run)

    assert [note["label"] for note in notes] == ["Unstable median", "Knife-edge median"]
    assert "8 more rounds moves the median between 7.0 and 9.9" in notes[0]["text"]
    assert "0.37% of total effective power" in notes[1]["text"]
    assert "a 5-point change" in notes[1]["text"]
    assert "one of 3 actors tips it" in notes[1]["text"]
    # A's salience moves only the starting median, so it isn't listed as
    # a change that tips the final one.
    assert (
        "(A's capability at 45; C's capability at 0; D's salience at 5)"
        in notes[1]["text"]
    )
    # Flips are static checks: the note never claims a settled outcome.
    assert "gives" not in notes[1]["text"]
    assert "takes a new run of the model" in notes[1]["text"]

    run["median_stability"]["stable"] = True
    run["median_pivot"]["flips"] = []
    assert reader_cautions(run) == []


def test_reader_cautions_cover_convergence_and_the_tie_rule() -> None:
    run = {
        "cautions": [
            "TOTAL_CONVERGENCE: all 3 actors, who started apart, end at 9.7.",
            "TIE_RULE_SENSITIVE: the final median is 9.699, but 4.",
        ],
        "polarization_index": 0.0,
        "tie_rule_check": _tie_check(sensitive=True, strict=4.0),
        "median_stability": {
            "extra_rounds": 8,
            "min": 9.699,
            "max": 9.699,
            "range": 0.0,
            "stable": True,
        },
        "median_pivot": {
            "position": 9.699,
            "actors": ["France"],
            "slack_share": 0.2,
            "step": 5.0,
            "flips": [],
        },
    }

    notes = reader_cautions(run)

    assert [note["label"] for note in notes] == [
        "Total convergence",
        "Depends on a modeling choice",
    ]
    assert notes[0]["text"].startswith("Every actor ends at 9.7.")
    assert "the analysis has to" in notes[0]["text"]
    assert "one reading, which gives 9.7; the other gives 4.0" in notes[1]["text"]
    assert "spanning both readings" in notes[1]["text"]

    # An unsettled strict run: the page quotes its span, never one value.
    run["tie_rule_check"] = _tie_check(sensitive=True, strict=4.0, span=(2.5, 8.0))
    (_, tie_note) = reader_cautions(run)
    assert (
        "under the other the median doesn't settle, moving between 2.5 and 8.0"
        in (tie_note["text"])
    )
    assert "the other gives" not in tie_note["text"]

    run["cautions"] = ["LOW_POLARIZATION: final positions span only 0.031."]
    run["polarization_index"] = 0.031
    run["tie_rule_check"] = _tie_check(sensitive=False)
    (note,) = reader_cautions(run)
    assert note["label"] == "Near agreement"
    assert "(polarization 0.031)" in note["text"]


def test_render_shows_model_cautions_escaped(tmp_path: Path) -> None:
    actors = (("<Alpha>", 0, 50, 100), *KNIFE_EDGE_ACTORS[1:])
    model_path = _minimal_model_json(tmp_path, actors=actors)
    model = json.loads(model_path.read_text(encoding="utf-8"))
    assert not model["median_stability"]["stable"]
    assert model["median_pivot"]["flips"]

    html = render(model_path, FIXTURES / "minimal_content.yaml")

    box = html[html.index('<div class="prediction-box') :]
    box = box[: box.index('<ul class="prediction-items">')]
    assert "<strong>Unstable median.</strong>" in box
    assert "<strong>Knife-edge median.</strong>" in box
    assert "<Alpha>" not in box
    assert 'class="prediction-axis-spread"' in box
    # Every scenario carries its own reader notes for the scenario card.
    match = re.search(r"const scenarioData = (\{.*?\});\n", html, re.S)
    assert match is not None
    scenarios = json.loads(match.group(1))
    # No tie-rule note: the two readings of the no-challenge tie agree under
    # the engine's utilities (test_reader_cautions_cover_convergence_and_the_tie_rule
    # covers its label).
    assert [note["label"] for note in scenarios["baseline"]["cautions"]] == [
        "Unstable median",
        "Knife-edge median",
    ]


def test_render_marks_the_model_median_on_the_prediction_axis(tmp_path: Path) -> None:
    model_path = _minimal_model_json(tmp_path)
    model = json.loads(model_path.read_text(encoding="utf-8"))
    final_median = model["median_positions"][-1]

    html = render(model_path, FIXTURES / "minimal_content.yaml")

    assert (
        f'<div class="prediction-axis-median" style="left:{final_median:.2f}%;"></div>'
        in html
    )
    assert f"Model median {final_median:.1f}" in html
    assert "Analyst's range 45\u201355" in html  # en dash


@pytest.mark.parametrize(
    ("stability", "expected"),
    [
        (
            {"extra_rounds": 1, "min": 50.0, "max": 50.0, "range": 0.0, "stable": True},
            "1 more round leave the median at 50.0.",
        ),
        (
            {"extra_rounds": 1, "min": 49.0, "max": 51.0, "range": 2.0, "stable": True},
            "1 more round keep the median between 49.0 and 51.0.",
        ),
        (
            {
                "extra_rounds": 1,
                "min": 40.0,
                "max": 60.0,
                "range": 20.0,
                "stable": False,
            },
            "1 more round move the median between 40.0 and 60.0; see the cautions",
        ),
    ],
)
def test_render_convergence_card_reports_median_stability(
    tmp_path: Path, stability: dict[str, Any], expected: str
) -> None:
    model_path = _minimal_model_json(tmp_path)
    model = json.loads(model_path.read_text(encoding="utf-8"))
    model["median_stability"] = stability
    _write_json(model_path, model)

    html = render(model_path, FIXTURES / "minimal_content.yaml")

    # The positions sentence ends with a full stop and a space, not a
    # round number run into the next sentence ("round 4.8 more rounds").
    assert re.search(r"(round \d+|final round)\. " + re.escape(expected), html)
    assert "Did not converge" not in html


def test_render_labels_confidence_as_the_analysts(tmp_path: Path) -> None:
    html = render(_minimal_model_json(tmp_path), FIXTURES / "minimal_content.yaml")

    assert "Analyst Confidence" in html
    assert "Model Confidence" not in html
    assert "no published out-of-sample validation" in html


def _set_path(data: dict[str, Any], dotted: str, value: Any) -> None:
    *parents, leaf = dotted.split(".")
    for key in parents:
        data = data[key]
    data[leaf] = value


def _write_json(path: Path, data: dict[str, Any]) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("section", "field"),
    [
        (section, field)
        for section, fields in CONTENT_REQUIRED_FIELDS.items()
        for field in fields
    ],
)
def test_validate_content_reports_each_missing_required_field(
    section: str, field: str
) -> None:
    """Every field the template reads fails validation (exit 20), not rendering."""
    content = _load_minimal_content()
    del content[section][field]
    with pytest.raises(ValueError, match=rf"{section} missing keys: .*'{field}'"):
        validate_content(content)


def test_validate_content_reports_every_problem_at_once() -> None:
    content = _load_minimal_content()
    del content["spectrum"]["low_short"]
    del content["actors_section"]["intro"]
    content["prediction"]["caveats"] = "one block of text"
    with pytest.raises(ValueError) as excinfo:
        validate_content(content)
    message = str(excinfo.value)
    assert "spectrum missing keys: ['low_short']" in message
    assert "actors_section missing keys: ['intro']" in message
    assert "prediction.caveats must be a list of strings" in message


def test_validate_content_points_out_a_misspelled_key() -> None:
    content = _load_minimal_content()
    content["prediction"]["caveat"] = content["prediction"].pop("caveats")
    with pytest.raises(ValueError, match="'caveat' looks like a misspelling of"):
        validate_content(content)


@pytest.mark.parametrize(
    ("path", "value", "expected"),
    [
        ("prediction.caveats", "a block\nof text", r"caveats must be a list of str"),
        ("prediction.items", "one item", r"items must be a list of strings"),
        ("situation.paragraphs", {"a": "b"}, r"got mapping"),
        ("framework.paragraphs", ["ok", 3], r"framework\.paragraphs\[1\] must be"),
        ("dynamics_section.closing_paragraphs", "x", r"closing_paragraphs must be"),
        ("dynamics_section.round_narratives", "ab", r"round_narratives must be a"),
        ("situation.heading", None, r"situation\.heading must be a string, got null"),
        ("metadata.title", 2026, r"title must be a string, got integer\. Quote it"),
        ("prediction.confidence_pct", 0.55, r"integer from 0 to 100"),
        ("prediction.confidence_pct", "65%", r"integer from 0 to 100"),
        ("prediction.confidence_pct", True, r"integer from 0 to 100"),
        ("prediction.confidence_pct", 140, r"integer from 0 to 100"),
        ("situation.fact_cards", "six cards", r"fact_cards must be a list of cards"),
        (
            "situation.fact_cards",
            [{"number": "1", "label": "Only a label"}],
            r"fact_cards\[0\] missing keys: \['description'\]",
        ),
        ("spectrum", "left to right", r"spectrum must be a mapping"),
        ("scenarios_section.tab_labels", ["Base"], r"tab_labels must be a dict"),
        ("scenarios_section.descriptions", {"baseline": 1}, r"descriptions must map"),
        ("metadata.footer_note", ["a", "b"], r"footer_note must be a string"),
    ],
)
def test_validate_content_rejects_wrong_types(
    path: str, value: Any, expected: str
) -> None:
    """Strings in list fields used to render one item per character, exit 0."""
    content = _load_minimal_content()
    _set_path(content, path, value)
    with pytest.raises(ValueError, match=expected):
        validate_content(content)


def test_validate_content_accepts_unquoted_fact_card_numbers() -> None:
    content = _load_minimal_content()
    content["situation"]["fact_cards"][0]["number"] = 30
    content["situation"]["fact_cards"][1]["number"] = 2.5
    validate_content(content)


def test_render_treats_empty_optional_yaml_keys_as_absent(tmp_path: Path) -> None:
    """``tab_labels:`` with nothing under it loads as null and used to crash."""
    model_path = _minimal_model_json(tmp_path)
    text = (FIXTURES / "minimal_content.yaml").read_text(encoding="utf-8")
    text = text.replace(
        'scenarios_section:\n  intro: "Only the baseline scenario is included."\n',
        'scenarios_section:\n  intro: "Only the baseline scenario is included."\n'
        "  tab_labels:\n  descriptions:\n  scenario_caveats:\n",
    )
    text = text.replace("metadata:\n", "metadata:\n  footer_note:\n  date:\n", 1)
    assert "  tab_labels:\n" in text
    content_path = tmp_path / "content.yaml"
    content_path.write_text(text, encoding="utf-8")

    html = render(model_path, content_path)

    assert "Minimal <em>BDM</em> Analysis" in html


@pytest.mark.parametrize(
    ("map_name", "mapping", "expected"),
    [
        ("scenario_caveats", {"basline": "x"}, r"did you mean 'baseline'"),
        ("descriptions", {"Ghost": "x"}, r"'Ghost', which is not a scenario"),
        ("tab_labels", {"Old Scenario": "Old"}, r"Model scenarios: \['baseline'\]"),
    ],
)
def test_validate_content_rejects_scenario_keys_missing_from_model(
    tmp_path: Path, map_name: str, mapping: dict[str, str], expected: str
) -> None:
    """A key that matches no scenario is stale prose; it used to vanish silently."""
    model = json.loads(_minimal_model_json(tmp_path).read_text(encoding="utf-8"))
    content = _load_minimal_content()
    content["scenarios_section"][map_name] = mapping
    validate_content(content)  # Without the model, only types are checked.
    with pytest.raises(ValueError, match=expected):
        validate_content(content, model)


def test_validate_content_explains_a_tab_label_used_as_a_key(tmp_path: Path) -> None:
    model = json.loads(_minimal_model_json(tmp_path).read_text(encoding="utf-8"))
    content = _load_minimal_content()
    content["scenarios_section"]["tab_labels"] = {"baseline": "Status Quo"}
    content["scenarios_section"]["scenario_caveats"] = {"Status Quo": "x"}
    with pytest.raises(ValueError, match="that is the tab label for 'baseline'"):
        validate_content(content, model)


def _drop_round_zero(model: dict[str, Any]) -> None:
    model["position_history"]["Alpha"][0] = 10.0


def _drop_scenario_actor(model: dict[str, Any]) -> None:
    del model["scenarios"]["baseline"]["actors"]["Gamma"]


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        pytest.param(
            lambda m: m.update(
                methodology="other_engine",
                degeneracy_warnings=["TOTAL_CONVERGENCE: all at 50."],
            ),
            "not produced by the Scholz BdM engine",
            id="foreign-methodology-with-warnings",
        ),
        pytest.param(
            lambda m: m.update(degeneracy_warnings="TOTAL_CONVERGENCE"),
            "degeneracy_warnings must be a list of strings",
            id="string-warnings",
        ),
        pytest.param(
            lambda m: m.update(position_history=[]),
            "position_history must be a mapping",
            id="history-as-list",
        ),
        pytest.param(
            lambda m: m["scenarios"].update(baseline="final"),
            r"scenarios\['baseline'\] must be a mapping",
            id="scenario-not-mapping",
        ),
        pytest.param(
            lambda m: m.update(polarization_index="high"),
            "polarization_index must be a number",
            id="polarization-text",
        ),
        pytest.param(
            _drop_round_zero, "come from different runs", id="history-from-other-run"
        ),
        pytest.param(
            _drop_scenario_actor, r"missing \['Gamma'\]", id="scenario-missing-actor"
        ),
        pytest.param(
            lambda m: m["actors"].append(dict(m["actors"][0])),
            "'Alpha' appears more than once",
            id="duplicate-actor",
        ),
        pytest.param(
            lambda m: m["scenarios"]["baseline"].pop("degeneracy_warnings"),
            r"scenarios\['baseline'\] missing keys: \['degeneracy_warnings'\]",
            id="scenario-without-warnings",
        ),
        pytest.param(
            lambda m: m.update(cautions=None),
            "cautions must be a list of strings, got null",
            id="cautions-null",
        ),
        pytest.param(
            lambda m: m["median_stability"].update(stable="yes"),
            r"median_stability\.stable must be true or false",
            id="stability-flag-text",
        ),
        pytest.param(
            lambda m: m["median_stability"].update(extra_rounds=None),
            r"median_stability\.extra_rounds must be an integer",
            id="stability-rounds-null",
        ),
        pytest.param(
            lambda m: m["scenarios"]["baseline"].update(median_pivot=[]),
            r"scenarios\['baseline'\]\.median_pivot must be a mapping",
            id="scenario-pivot-list",
        ),
        pytest.param(
            lambda m: m["tie_rule_check"].update(sensitive="yes"),
            r"tie_rule_check\.sensitive must be true or false",
            id="tie-flag-text",
        ),
        pytest.param(
            lambda m: m["scenarios"]["baseline"]["tie_rule_check"].update(
                strict_median_positions=[50, "60"]
            ),
            r"scenarios\['baseline'\]\.tie_rule_check\.strict_median_positions "
            "must be a list of numbers",
            id="scenario-tie-path-text",
        ),
        pytest.param(
            lambda m: m["median_pivot"].update(
                flips=[_flip("Alpha", "position", 1, 2, 2)]
            ),
            r"median_pivot\.flips\[0\] must have",
            id="pivot-flip-bad-parameter",
        ),
        pytest.param(
            lambda m: m["median_pivot"].pop("step"),
            r"median_pivot\.step must be a number",
            id="pivot-without-step",
        ),
    ],
)
def test_main_validates_model_before_degeneracy_gate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mutate: Any,
    expected: str,
) -> None:
    """Malformed models exit 20 with a reason, never 50 or a traceback."""
    model = json.loads(_minimal_model_json(tmp_path).read_text(encoding="utf-8"))
    mutate(model)
    model_path = _write_json(tmp_path / "model.json", model)

    exit_code = _run_main(
        monkeypatch,
        [model_path, FIXTURES / "minimal_content.yaml", "-o", tmp_path / "out.html"],
    )

    assert exit_code == EXIT_INPUT_VALIDATION
    err = capsys.readouterr().err
    assert re.search(expected, err), err
    assert "Degenerate" not in err


def test_main_validates_content_before_degeneracy_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import yaml

    model = json.loads(_minimal_model_json(tmp_path).read_text(encoding="utf-8"))
    model["degeneracy_warnings"] = ["TOTAL_CONVERGENCE: all actors at 50.0."]
    model_path = _write_json(tmp_path / "model.json", model)
    content = _load_minimal_content()
    del content["framework"]["disclaimer"]
    content_path = tmp_path / "content.yaml"
    content_path.write_text(yaml.dump(content), encoding="utf-8")

    exit_code = _run_main(monkeypatch, [model_path, content_path])

    assert exit_code == EXIT_INPUT_VALIDATION


def test_main_reports_a_directory_as_a_missing_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    model_path = _minimal_model_json(tmp_path)
    content_path = FIXTURES / "minimal_content.yaml"

    assert _run_main(monkeypatch, [tmp_path, content_path]) == EXIT_MISSING_MODEL
    assert _run_main(monkeypatch, [model_path, tmp_path]) == EXIT_MISSING_CONTENT


def test_content_warnings_flag_a_range_that_excludes_the_final_median(
    tmp_path: Path,
) -> None:
    model = json.loads(_minimal_model_json(tmp_path).read_text(encoding="utf-8"))
    content = _load_minimal_content()
    final_median = model["median_positions"][-1]
    content["prediction"]["range_low"] = final_median
    content["prediction"]["range_high"] = final_median
    assert content_warnings(model, content) == []

    content["prediction"]["range_low"] = final_median + 1
    content["prediction"]["range_high"] = min(final_median + 10, 100)
    (warning,) = content_warnings(model, content)
    assert "excludes the model's final median" in warning


def test_content_warnings_name_unknown_keys_with_the_likely_one(
    tmp_path: Path,
) -> None:
    # A misspelled optional key used to drop its content without a word.
    model = json.loads(_minimal_model_json(tmp_path).read_text(encoding="utf-8"))
    content = _load_minimal_content()
    final_median = model["median_positions"][-1]
    content["prediction"]["range_low"] = final_median
    content["prediction"]["range_high"] = final_median
    content["scenarios_section"]["scenario_caveat"] = {"baseline": "Lost."}
    content["dynamics_section"]["key_finding_cavaet"] = "Lost too."
    content["footnotes"] = ["Nowhere."]

    assert content_warnings(model, content) == [
        "unknown top-level key 'footnotes' is ignored.",
        "unknown key 'key_finding_cavaet' in dynamics_section is ignored "
        "(did you mean 'key_finding_caveat'?).",
        "unknown key 'scenario_caveat' in scenarios_section is ignored "
        "(did you mean 'scenario_caveats'?).",
    ]


def test_main_warns_but_renders_when_the_range_excludes_the_median(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import yaml

    model_path = _minimal_model_json(tmp_path)
    final_median = json.loads(model_path.read_text(encoding="utf-8"))[
        "median_positions"
    ][-1]
    content = _load_minimal_content()
    content["prediction"]["range_low"] = 0.0 if final_median > 5 else 90.0
    content["prediction"]["range_high"] = 1.0 if final_median > 5 else 100.0
    content_path = tmp_path / "content.yaml"
    content_path.write_text(yaml.dump(content), encoding="utf-8")
    output_path = tmp_path / "presentation.html"

    exit_code = _run_main(monkeypatch, [model_path, content_path, "-o", output_path])

    assert exit_code == EXIT_OK
    assert output_path.is_file()
    assert "excludes the model's final median" in capsys.readouterr().err


def test_main_success_prints_no_range_warning(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    model_path = _minimal_model_json(tmp_path)
    model = json.loads(model_path.read_text(encoding="utf-8"))
    assert 45.0 <= model["median_positions"][-1] <= 55.0  # fixture's stated range

    exit_code = _run_main(
        monkeypatch,
        [model_path, FIXTURES / "minimal_content.yaml", "-o", tmp_path / "out.html"],
    )

    assert exit_code == EXIT_OK
    assert "WARNING" not in capsys.readouterr().err


def test_validate_model_accepts_engine_export_with_new_scenario_fields() -> None:
    model = BDMModel(status_quo_probability=0.6, q_rationale="Export fields")
    model.add_actor("Alpha", position=80, capability=60, salience=80, color="#4a7fb5")
    model.add_actor("Beta", position=20, capability=50, salience=70, color="#2d6060")
    model.add_actor("Gamma", position=50, capability=55, salience=60, color="#a87232")
    model.create_scenario("Beta Moderates", changes={"Beta": {"position": 40}})
    model.run_q_sensitivity(num_rounds=2)
    _define_and_run_ensemble(model, num_rounds=2)
    exported = json.loads(model.export_model(model.run_all_scenarios(num_rounds=2)))

    validate_model(exported)

    assert exported["scenarios"]["Beta Moderates"]["changes"] == {
        "Beta": {"position": 40.0}
    }
    assert isinstance(exported["engine_version"], str)


def test_built_skill_manifest() -> None:
    """Requires dist/predictioneers-game.skill from build_skill.py."""
    archive = (
        Path(__file__).resolve().parent.parent / "dist" / "predictioneers-game.skill"
    )
    if not archive.exists():
        pytest.skip("Run scripts/build_skill.py first")
    with zipfile.ZipFile(archive, "r") as zf:
        names = set(zf.namelist())
    assert "SKILL.md" in names
    assert "scripts/bdm_engine.py" in names
    assert "scripts/generate_presentation.py" in names
    assert "templates/presentation.html.j2" in names


# --- Accessibility ----------------------------------------------------------

TEMPLATE_PATH = default_template_dir() / "presentation.html.j2"


def _tokens(block: str) -> dict[str, str]:
    return dict(re.findall(r"(--[\w-]+):\s*(#[0-9a-fA-F]{6})\s*;", block))


def _contrast(foreground: str, background: str) -> float:
    def luminance(hex_color: str) -> float:
        channels = [int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [
            c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
            for c in channels
        ]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    lighter, darker = sorted(
        (luminance(foreground), luminance(background)), reverse=True
    )
    return (lighter + 0.05) / (darker + 0.05)


TEXT_TOKENS = ("--text-primary", "--text-secondary", "--text-muted", "--accent-gold")


def test_every_text_token_meets_wcag_aa_on_every_background() -> None:
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    root = re.search(r":root \{(.*?)\}", template, re.S)
    assert root is not None
    tokens = _tokens(root.group(1))
    backgrounds = [value for name, value in tokens.items() if name.startswith("--bg-")]
    assert len(backgrounds) == 4
    for name in TEXT_TOKENS:
        for background in backgrounds:
            ratio = _contrast(tokens[name], background)
            assert ratio >= 4.5, f"{name} on {background}: {ratio:.2f}:1"


def test_print_tokens_meet_wcag_aa_on_white() -> None:
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    print_block = template[template.index("@media print") :]
    root = re.search(r":root \{(.*?)\}", print_block, re.S)
    assert root is not None
    tokens = _tokens(root.group(1))
    for name in TEXT_TOKENS:
        assert _contrast(tokens[name], "#ffffff") >= 4.5, name


def test_actor_colors_are_checked_against_the_template_background() -> None:
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    root = re.search(r":root \{(.*?)\}", template, re.S)
    assert root is not None
    surfaces = dict(ACTOR_COLOR_SURFACES)
    assert surfaces["the page"] == _tokens(root.group(1))["--bg-deep"]
    assert surfaces["paper"] == "#ffffff"


@pytest.mark.parametrize(
    "color",
    ["#205070", "#883333", "#2d6060", "#000000", "#f0f0f0", "#0000ff", "#ffff00"],
)
def test_suggested_actor_color_reads_on_the_page_and_on_paper(color: str) -> None:
    suggestion = suggest_actor_color(color)
    assert suggestion is not None
    for where, surface in ACTOR_COLOR_SURFACES:
        ratio = contrast_ratio(suggestion, surface)
        assert ratio >= ACTOR_COLOR_SUGGESTED_CONTRAST, f"{suggestion} on {where}"


@pytest.mark.parametrize("color", ["#205070", "#883333", "#2d6060", "#f0c0c0"])
def test_suggested_actor_color_keeps_the_hue(color: str) -> None:
    def hue(value: str) -> float:
        _, a, b = _oklab(value)
        return math.degrees(math.atan2(b, a)) % 360

    suggestion = suggest_actor_color(color)
    assert suggestion is not None
    gap = abs(hue(suggestion) - hue(color))
    assert min(gap, 360 - gap) < 5


def test_shipped_actor_colors_need_no_suggestion() -> None:
    spec = json.loads((REPO_ROOT / "examples" / "sample" / "spec.json").read_text())
    shipped = {
        *DEFAULT_COLORS,
        "#888888",
        *(actor["color"] for actor in spec["actors"]),
    }
    page = ACTOR_COLOR_SURFACES[0][1]
    for color in sorted(shipped):
        for where, surface in ACTOR_COLOR_SURFACES:
            ratio = contrast_ratio(color, surface)
            assert ratio >= ACTOR_COLOR_MIN_CONTRAST, f"{color} on {where}: {ratio:.2f}"
        # On the page each dot's glow lightens the surface around it, so the
        # shipped colors keep the headroom a suggestion has there.
        ratio = contrast_ratio(color, page)
        assert ratio >= ACTOR_COLOR_SUGGESTED_CONTRAST, f"{color}: {ratio:.2f}"
        assert suggest_actor_color(color) is None


def test_actor_color_notes_name_the_actor_and_a_fix(tmp_path: Path) -> None:
    model = json.loads(_minimal_model_json(tmp_path).read_text(encoding="utf-8"))
    # The minimal model's Beta is the dark teal #2d6060, under 3:1 on the page.
    notes = actor_color_notes(model)
    assert len(notes) == 1
    assert notes[0].startswith("actor 'Beta' has the color #2d6060, 2.8:1 on the page,")
    suggestion = suggest_actor_color("#2d6060")
    assert suggestion is not None
    assert suggestion in notes[0]
    assert "paper" in notes[0]


def test_main_prints_actor_color_notes_but_not_on_the_page(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    output_path = tmp_path / "presentation.html"
    exit_code = _run_main(
        monkeypatch,
        [
            _minimal_model_json(tmp_path),
            FIXTURES / "minimal_content.yaml",
            "-o",
            output_path,
        ],
    )

    assert exit_code == EXIT_OK
    err = capsys.readouterr().err
    assert "NOTE: actor 'Beta' has the color #2d6060" in err
    suggestion = suggest_actor_color("#2d6060")
    assert suggestion is not None
    assert suggestion not in output_path.read_text(encoding="utf-8")


def test_render_has_an_escaped_actor_table_sorted_by_position(tmp_path: Path) -> None:
    actors = (("<Alpha>", 80, 60, 80), ("Beta", 20, 50, 70), ("Gamma", 50, 55, 60))
    model_path = _minimal_model_json(tmp_path, actors=actors)
    model = json.loads(model_path.read_text(encoding="utf-8"))
    model["actors"][1]["rationale"] = "Holds <b>firm</b> & won't move"
    model_path.write_text(json.dumps(model), encoding="utf-8")

    html = render(model_path, FIXTURES / "minimal_content.yaml")

    table = html[html.index('<table class="actor-table">') :]
    table = table[: table.index("</table>")]
    names = re.findall(r'<th scope="row" id="actor-row-\d+">(.*?)</th>', table)
    assert names == ["Beta", "Gamma", "&lt;Alpha&gt;"]
    assert "Holds &lt;b&gt;firm&lt;/b&gt; &amp; won&#39;t move" in table
    assert "<b>firm</b>" not in table
    shares = [float(s) for s in re.findall(r'<td class="num">([\d.]+)%</td>', table)]
    assert sum(shares) == pytest.approx(100.0, abs=0.2)
    # The dot rows repeat the table, so screen readers skip them.
    assert '<div class="actor-rows" id="actorRows" aria-hidden="true">' in html


def test_render_has_a_data_table_for_the_q_chart(tmp_path: Path) -> None:
    model_path = _minimal_model_json(tmp_path, include_q_sensitivity=True)
    model = json.loads(model_path.read_text(encoding="utf-8"))

    html = render(model_path, FIXTURES / "minimal_content.yaml")

    assert 'aria-describedby="qChartTable"' in html
    table = html[html.index('<div class="sr-only">\n      <table id="qChartTable">') :]
    table = table[: table.index("</table>")]
    qs = re.findall(r'<th scope="row">([\d.]+)', table)
    assert len(qs) == len(model["q_sensitivity"]) + 1
    assert qs == sorted(qs)
    baseline = f"{model['run_config']['status_quo_probability']:.2f} (baseline)"
    assert baseline in table


def test_render_has_landmarks_and_state_for_assistive_tech(tmp_path: Path) -> None:
    html = render(_minimal_model_json(tmp_path), FIXTURES / "minimal_content.yaml")

    assert html.count("<main") == 1
    assert html.index("<main") < html.index('<section class="hero">')
    assert html.index("</main>") < html.index("<!-- TOOLTIP -->")
    assert 'id="dynamicsStatus" aria-live="polite"' in html
    assert 'id="scenarioStatus" aria-live="polite"' in html
    assert "setAttribute('aria-pressed'" in html
    assert "e.key !== 'Escape'" in html
    assert "@media (prefers-reduced-motion: reduce)" in html


def test_render_says_the_report_is_unofficial(tmp_path: Path) -> None:
    """The page travels without the README, so it carries the notice itself."""
    html = render(_minimal_model_json(tmp_path), FIXTURES / "minimal_content.yaml")

    note = html[html.index('id="affiliationNote"') :]
    note = note[: note.index("</p>")]
    assert "unofficial" in note
    assert "not affiliated with or endorsed by Bruce Bueno de Mesquita" in note


def test_null_q_sensitivity_renders_without_the_q_chart(tmp_path: Path) -> None:
    """A hand-edited ``q_sensitivity: null`` once crashed with exit 1."""
    model_path = _minimal_model_json(tmp_path)
    model = json.loads(model_path.read_text(encoding="utf-8"))
    model["q_sensitivity"] = None
    model_path.write_text(json.dumps(model), encoding="utf-8")

    html = render(model_path, FIXTURES / "minimal_content.yaml")

    assert 'id="qChartTable"' not in html


def test_print_reveals_the_hero() -> None:
    """The hero fades in by animation; a headless print can catch it at opacity 0."""
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    print_block = template[template.index("@media print") :]
    print_block = print_block[: print_block.index("@media (prefers-reduced-motion")]
    reveal = re.search(r"([^{}]*)\{[^}]*opacity: 1 !important[^}]*\}", print_block)
    assert reveal is not None
    for selector in (".fade-in", ".hero-eyebrow", ".hero h1", ".hero-subtitle"):
        assert selector in reveal.group(1)


# -- 0.8.0: the ensemble's band shares and the forecast record ---------------


def test_validate_model_names_what_a_model_before_0_8_needs(tmp_path: Path) -> None:
    model = json.loads(
        _minimal_model_json(tmp_path, include_ensemble=False).read_text()
    )
    with pytest.raises(ValueError, match=r"no ensemble, forecast\..*0\.8\.0") as info:
        validate_model(model)
    assert "position_range" in str(info.value)


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (
            lambda m: m["forecast"].update(resolution_date="June 2027"),
            "resolution_date must be a date",
        ),
        (
            lambda m: m["forecast"]["bands"][1].update(low=45),
            "must cover 0-100 in order",
        ),
        (
            lambda m: m["forecast"]["bands"][0].update(label=""),
            r"bands\[0\]\.label must be non-empty text",
        ),
        (
            lambda m: m["ensemble"]["outcomes"]["median"].pop(),
            "outcomes.median must list one number per draw",
        ),
        (
            lambda m: m["ensemble"]["outcomes"]["settled"].__setitem__(0, 1),
            "outcomes.settled must list true or false per draw",
        ),
        (
            lambda m: m["ensemble"]["band_shares"]["strict"].pop(),
            "band_shares.strict must be one share per band",
        ),
        (
            lambda m: m["ensemble"]["ranges"].pop("Alpha"),
            "ensemble.ranges must have one entry per actor",
        ),
        (
            lambda m: m["ensemble"].update(readings_agree="yes"),
            "readings_agree must be true or false",
        ),
        (lambda m: m.update(input_fingerprint="abc"), "input_fingerprint must be"),
    ],
)
def test_validate_model_checks_the_forecast_and_the_ensemble(
    tmp_path: Path, mutate: Any, message: str
) -> None:
    model = json.loads(_minimal_model_json(tmp_path).read_text())
    mutate(model)
    with pytest.raises(ValueError, match=message):
        validate_model(model)


def test_percent_never_rounds_to_none_or_all_wrongly() -> None:
    assert _percent(0.0) == "0%"
    assert _percent(0.004) == "<1%"
    assert _percent(0.125) == "13%"
    assert _percent(0.575) == "58%"
    assert _percent(0.996) == ">99%"
    assert _percent(1.0) == "100%"


def _model_dict(tmp_path: Path, **kwargs: Any) -> dict[str, Any]:
    return json.loads(_minimal_model_json(tmp_path, **kwargs).read_text())


def test_share_in_range_counts_settled_medians_and_spans_kept_inside(
    tmp_path: Path,
) -> None:
    model = _model_dict(tmp_path)
    outcomes = model["ensemble"]["outcomes"]
    # Settled at each end of 40-60 (inside); unsettled within 42-58 (inside);
    # unsettled across 60 (can't be placed); unsettled at 65-75 (above).
    outcomes["median"] = [40.0, 60.0, 50.0, 58.0, 70.0] * 4
    outcomes["settled"] = [True, True, False, False, False] * 4
    outcomes["median_min"] = [40.0, 60.0, 42.0, 55.0, 65.0] * 4
    outcomes["median_max"] = [40.0, 60.0, 58.0, 75.0, 75.0] * 4
    # Strict: never settles, but always swings between 5 and 30 (below).
    outcomes["strict_median"] = [10.0] * 20
    outcomes["strict_settled"] = [False] * 20
    outcomes["strict_min"] = [5.0] * 20
    outcomes["strict_max"] = [30.0] * 20
    assert share_in_range(model, 40, 60) == {"engine": 0.6, "strict": 0.0}
    assert share_in_range(model, 0, 30) == {"engine": 0.0, "strict": 1.0}


def test_page_leads_with_the_band_shares(tmp_path: Path) -> None:
    model = _model_dict(tmp_path)
    content = _load_minimal_content()
    view = build_band_view(model, content)
    html = render_validated(model, content)
    hero = html.split('<section id="situation">', 1)[0]
    assert "Where the model lands on 30 June 2027" in hero
    assert f"Share of {view['draws']} model runs" in hero
    for band in TEST_BANDS:
        assert str(band["label"]).replace("'", "&#39;") in hero
    assert "Analyst's call" in hero
    assert 'href="#forecast"' in hero
    assert 'id="forecast"' in html
    # Act II lists every band with what it looks like.
    framework = html.split('<section id="framework">', 1)[1].split("</section>", 1)[0]
    for band in TEST_BANDS:
        assert str(band["description"]).replace("'", "&#39;") in framework
    assert "counts in the upper one" in framework
    # The forecast box compares the analyst's range with the runs.
    assert "Model runs that land inside 45\u201355" in html


def test_range_line_names_both_readings_when_they_share_a_band(
    tmp_path: Path,
) -> None:
    # Every run settles in the Split band (40-65) under both readings, at 50
    # and at 60, so the readings agree on every band; but the analyst's range
    # is 45-55, which holds every engine run and no strict one.
    model = _model_dict(tmp_path)
    ensemble = model["ensemble"]
    outcomes = ensemble["outcomes"]
    draws = len(outcomes["median"])
    for key, value in (("median", 50.0), ("strict_median", 60.0)):
        outcomes[key] = [value] * draws
    for key, value in (("median_min", 50.0), ("median_max", 50.0)):
        outcomes[key] = [value] * draws
    for key, value in (("strict_min", 60.0), ("strict_max", 60.0)):
        outcomes[key] = [value] * draws
    outcomes["settled"] = [True] * draws
    outcomes["strict_settled"] = [True] * draws
    ensemble["readings_agree"] = True
    ensemble["band_shares"] = {reading: [0.0, 1.0, 0.0] for reading in READINGS}
    ensemble["between_bands"] = dict.fromkeys(READINGS, 0.0)
    content = _load_minimal_content()
    assert content["prediction"]["range_low"] == 45
    assert content["prediction"]["range_high"] == 55
    view = build_band_view(model, content)
    assert view["readings_agree"] is True
    assert view["in_range_agree"] is False
    html = render_validated(model, content)
    assert (
        "Model runs that land inside 45\u201355: 100% under the engine's reading, "
        "0% under the strict one."
    ) in html


def test_range_line_gives_one_share_when_the_readings_agree_on_it(
    tmp_path: Path,
) -> None:
    model = _model_dict(tmp_path)
    content = _load_minimal_content()
    in_range = share_in_range(model, 45, 55)
    view = build_band_view(model, content)
    assert view["in_range_agree"] is (in_range["engine"] == in_range["strict"])
    html = render_validated(model, content)
    line = html.split("Model runs that land inside 45\u201355: ", 1)[1].split(
        "</p>", 1
    )[0]
    assert ("under the strict one" in line) is not view["in_range_agree"]


@pytest.mark.parametrize(
    ("point", "shown"),
    [
        pytest.param(39.96, 39.96, id="rounding-would-cross-the-edge"),
        pytest.param(39.9996, 39.9996, id="three-places-not-enough"),
        pytest.param(39.94, 39.9, id="one-place-stays-inside"),
        pytest.param(40.04, 40.0, id="above-the-edge-rounds-onto-it"),
        pytest.param(50.0, 50.0, id="whole-number"),
    ],
)
def test_point_forecast_is_shown_without_leaving_its_band(
    tmp_path: Path, point: float, shown: float
) -> None:
    # A value on an edge counts in the upper band, so 39.96 shown as 40.0
    # would sit on the Beta's way row (0-40) while reading as Split's edge.
    model = _model_dict(tmp_path)
    model["median_positions"][-1] = point
    view = build_band_view(model, _load_minimal_content())
    assert view["point"] == shown
    expected_row = 0 if point < 40 else 1
    assert [row["is_point"] for row in view["rows"]].index(True) == expected_row
    assert view["point_label"] == TEST_BANDS[expected_row]["label"]


def test_page_says_which_reading_raised_the_degeneracy_warnings(
    tmp_path: Path,
) -> None:
    model = _model_dict(tmp_path)
    model["ensemble"]["warning_counts"] = {"POST_CONVERGENCE_OSCILLATION": 2}
    html = render_validated(model, _load_minimal_content())
    assert (
        "Some runs raised degeneracy warnings under the engine's reading: "
        "POST_CONVERGENCE_OSCILLATION in 2. They count in their band."
    ) in html


def test_page_shows_one_reading_when_they_agree(tmp_path: Path) -> None:
    model = _model_dict(tmp_path)
    ensemble = model["ensemble"]
    ensemble["readings_agree"] = True
    ensemble["band_shares"]["strict"] = list(ensemble["band_shares"]["engine"])
    html = render_validated(model, _load_minimal_content())
    assert "band-fill-strict" not in html.split("</style>", 1)[1]
    assert "Strict tie reading" not in html
    assert "band-fill-engine" in html.split("</style>", 1)[1]


def test_page_shows_both_readings_and_the_runs_that_never_settle(
    tmp_path: Path,
) -> None:
    model = _model_dict(tmp_path)
    ensemble = model["ensemble"]
    ensemble["readings_agree"] = False
    ensemble["band_shares"] = {"engine": [0.0, 1.0, 0.0], "strict": [0.2, 0.3, 0.1]}
    ensemble["between_bands"] = {"engine": 0.0, "strict": 0.4}
    html = render_validated(model, _load_minimal_content())
    hero = html.split("</style>", 1)[1].split('<section id="situation">', 1)[0]
    assert "Engine's tie reading" in hero
    assert "Strict tie reading" in hero
    assert "Moves between bands" in hero
    assert 'band-fill-strict" style="width:40.0%"' in hero
    assert "Strict reading: </span>40%" in hero
    assert "Neither is known to be the right one, so both are shown." in html
    # The benchmark table gives the strict reading a column of its own.
    assert '<th scope="col">Model, strict reading</th>' in html


def test_main_writes_the_forecast_record_next_to_the_page(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    model_path = _minimal_model_json(tmp_path)
    output = tmp_path / "out" / "report.html"
    output.parent.mkdir()

    exit_code = _run_main(
        monkeypatch, [model_path, FIXTURES / "minimal_content.yaml", "-o", output]
    )

    assert exit_code == EXIT_OK
    record_path = output.parent / "forecast_record.json"
    assert "forecast_record.json" in capsys.readouterr().out
    record = json.loads(record_path.read_text(encoding="utf-8"))
    model = json.loads(model_path.read_text(encoding="utf-8"))
    assert record["record_format"] == 2
    assert record["question"] == "Where does the outcome settle on the spectrum?"
    assert record["resolution_date"] == "2027-06-30"
    assert [band["label"] for band in record["bands"]] == [
        band["label"] for band in TEST_BANDS
    ]
    assert [band["model_share"]["engine"] for band in record["bands"]] == (
        model["ensemble"]["band_shares"]["engine"]
    )
    # Each band carries the benchmarks' shares beside the model's, and the
    # record names each benchmark's point and band.
    for key in ("starting_median", "weighted_mean"):
        assert [band["benchmark_share"][key] for band in record["bands"]] == (
            model["ensemble"]["benchmark_shares"][key]
        )
    assert (
        record["benchmarks"]["starting_median"]["point"]
        == (model["median_positions"][0])
    )
    assert record["benchmarks"]["weighted_mean"]["point"] == model["weighted_means"][0]
    assert {b["band"] for b in record["benchmarks"].values()} <= {
        band["label"] for band in TEST_BANDS
    }
    assert "benchmark_share" in record["how_to_score"]
    assert record["report_leads_with"] == "model"
    assert record["model"]["draws"] == model["ensemble"]["draws"]
    assert record["model"]["between_bands"] == model["ensemble"]["between_bands"]
    assert record["analyst"]["range_low"] == 45.0
    assert record["analyst"]["confidence_pct"] == 50
    assert set(record["analyst"]["model_share_in_range"]) == {"engine", "strict"}
    assert record["provenance"]["input_fingerprint"] == model["input_fingerprint"]
    assert record["outcome"]["band"] is None
    assert "Brier" in record["how_to_score"]
    # The page offers the same record as a download.
    html = output.read_text(encoding="utf-8")
    match = re.search(
        r'download="forecast_record\.json" href="data:application/json;base64,([^"]+)"',
        html,
    )
    assert match
    assert json.loads(base64.b64decode(match.group(1))) == record


def test_main_writes_the_record_where_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record_path = tmp_path / "records" / "crisis.json"
    record_path.parent.mkdir()
    exit_code = _run_main(
        monkeypatch,
        [
            _minimal_model_json(tmp_path),
            FIXTURES / "minimal_content.yaml",
            "-o",
            tmp_path / "out.html",
            "--record",
            record_path,
        ],
    )
    assert exit_code == EXIT_OK
    assert json.loads(record_path.read_text(encoding="utf-8"))["record_format"] == 2
    assert not (tmp_path / "forecast_record.json").exists()


def test_page_sets_the_benchmarks_beside_the_models_shares(tmp_path: Path) -> None:
    model = _model_dict(tmp_path)
    ensemble = model["ensemble"]
    ensemble["band_shares"]["engine"] = [0.2, 0.5, 0.3]
    ensemble["benchmark_shares"] = {
        "starting_median": [0.0, 0.875, 0.125],
        "weighted_mean": [0.1, 0.9, 0.0],
    }
    html = render_validated(model, _load_minimal_content())
    table = html.split('<table class="benchmark-table">', 1)[1].split("</table>", 1)[0]
    rows = re.findall(r"<tr>\s*<th scope=\"row\">.*?</tr>", table, re.DOTALL)
    cells = [re.findall(r'<td class="num">([^<]*)</td>', row) for row in rows]
    assert cells == [
        ["20%", "0%", "10%"],
        ["50%", "88%", "90%"],
        ["30%", "13%", "0%"],
    ]
    hero = html.split("</style>", 1)[1].split('<section id="situation">', 1)[0]
    start = model["median_positions"][0]
    assert f"starting median <strong>{start:g}</strong>" in hero


def test_page_says_when_the_rounds_leave_the_starting_medians_band(
    tmp_path: Path,
) -> None:
    model = _model_dict(tmp_path)
    bands = model["forecast"]["bands"]
    # Start in the first band and end in the last.
    model["median_positions"][0] = bands[0]["low"]
    model["median_positions"][-1] = bands[-1]["high"]
    page = render_validated(model, _load_minimal_content())
    note = page.split('id="roundsMovedNote">', 1)[1].split("</li>", 1)[0]
    assert "carry the point forecast out of the starting median's band" in note
    # Band labels are analyst text, so the page escapes them.
    first, last = (escape(bands[i]["label"]) for i in (0, -1))
    assert f"from {first} to {last}" in note
    assert "least-tested part of the result" in note


def _mostly_unsettled(model: dict[str, Any]) -> dict[str, Any]:
    """Give the model an ensemble in which 88% of runs move between bands."""
    ensemble = model["ensemble"]
    ensemble["readings_agree"] = True
    ensemble["band_shares"] = {reading: [0.02, 0.06, 0.04] for reading in READINGS}
    ensemble["between_bands"] = dict.fromkeys(READINGS, 0.88)
    ensemble["benchmark_shares"] = {
        "starting_median": [0.0, 1.0, 0.0],
        "weighted_mean": [0.0, 1.0, 0.0],
    }
    return model


def test_page_leads_with_the_starting_median_when_most_runs_never_settle(
    tmp_path: Path,
) -> None:
    model = _mostly_unsettled(_model_dict(tmp_path))
    content = _load_minimal_content()
    html = render_validated(model, content)
    hero = html.split("</style>", 1)[1].split('<section id="situation">', 1)[0]
    lead = hero.split('id="heroLead">', 1)[1].split("</p>", 1)[0]
    bands = model["forecast"]["bands"]
    start = model["median_positions"][0]
    label = escape(bands[1]["label"])
    assert f"Without the bargaining rounds: {label}" in lead
    assert "can't settle this: in 88% of" in lead
    assert f"starting median is <strong>{start:g}</strong>" in lead
    assert "in that band in 100% of the runs" in lead
    # The band chart marks the starting median, not the point forecast.
    assert f'<span class="band-point">Starting median {start:g}</span>' in hero
    assert "Point forecast" not in hero
    view = build_band_view(model, content)
    assert [row["badge"] is not None for row in view["rows"]] == [False, True, False]
    # The lead comes before the model's shares, and the benchmark line under
    # them names only the other benchmark.
    assert hero.index('id="heroLead"') < hero.index(
        '<div class="band-shares-title">Where the model lands on'
    )
    benchmarks_line = hero.split('id="heroBenchmarks">', 1)[1].split("</p>", 1)[0]
    assert "weighted mean" in benchmarks_line
    assert "starting median" not in benchmarks_line
    point_note = html.split('id="pointUnsettledNote">', 1)[1].split("</li>", 1)[0]
    assert "the page leads with the starting median" in point_note
    rounds_note = html.split('id="roundsMovedNote">', 1)[1].split("</li>", 1)[0]
    assert "is the answer this page leads with" in rounds_note
    record = build_forecast_record(model, content, "test")
    assert record["report_leads_with"] == "starting_median"


def test_page_gives_the_unsettled_baselines_swing(tmp_path: Path) -> None:
    model = _mostly_unsettled(_model_dict(tmp_path))
    model["median_stability"] = {
        "extra_rounds": 8,
        "min": 12.0,
        "max": 100.0,
        "range": 88.0,
        "stable": False,
    }
    html = render_validated(model, _load_minimal_content())
    point_note = html.split('id="pointUnsettledNote">', 1)[1].split("</li>", 1)[0]
    assert (
        "doesn't settle either: with more rounds it swings from 12.0 to 100.0"
        in point_note
    )


@pytest.mark.parametrize(
    ("between", "agree", "expected"),
    [
        ({"engine": 0.88, "strict": 0.88}, True, True),
        # Exactly half is not most.
        ({"engine": 0.5, "strict": 0.5}, True, False),
        # When the readings differ the page shows both, so both must be
        # mostly unsettled.
        ({"engine": 0.6, "strict": 0.4}, False, False),
        ({"engine": 0.6, "strict": 0.7}, False, True),
        # The strict reading counts only when the page shows it.
        ({"engine": 0.6, "strict": 0.4}, True, True),
    ],
)
def test_rounds_unsettled_needs_most_runs_between_bands_in_every_reading_shown(
    between: dict[str, float], agree: bool, expected: bool
) -> None:
    assert (
        rounds_unsettled({"between_bands": between, "readings_agree": agree})
        is expected
    )


def test_page_from_an_older_model_gives_the_benchmarks_without_the_table(
    tmp_path: Path,
) -> None:
    model = _model_dict(tmp_path)
    ensemble = model["ensemble"]
    del ensemble["benchmark_shares"]
    del ensemble["outcomes"]["start_median"]
    del ensemble["outcomes"]["weighted_mean"]
    html = render_validated(model, _load_minimal_content())
    assert '<table class="benchmark-table">' not in html
    assert 'id="heroBenchmarks"' in html
    record = build_forecast_record(model, _load_minimal_content(), "test")
    assert all(band["benchmark_share"] is None for band in record["bands"])
    assert record["benchmarks"]["weighted_mean"]["point"] == model["weighted_means"][0]


@pytest.mark.parametrize(
    ("mutate", "problem"),
    [
        (
            lambda e: e["benchmark_shares"]["weighted_mean"].pop(),
            "ensemble.benchmark_shares.weighted_mean must be one share per band.",
        ),
        (
            lambda e: e.update(benchmark_shares=[0.1]),
            "ensemble.benchmark_shares must map starting_median and weighted_mean",
        ),
        (
            lambda e: e["outcomes"]["start_median"].pop(),
            "ensemble.outcomes.start_median must list one number per draw.",
        ),
    ],
)
def test_validate_model_checks_the_benchmarks(
    tmp_path: Path, mutate: Any, problem: str
) -> None:
    model = _model_dict(tmp_path)
    mutate(model["ensemble"])
    with pytest.raises(ValueError, match=re.escape(problem)):
        validate_model(model)


def test_main_exits_40_when_the_record_cannot_be_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    taken = tmp_path / "taken"
    taken.mkdir()
    exit_code = _run_main(
        monkeypatch,
        [
            _minimal_model_json(tmp_path),
            FIXTURES / "minimal_content.yaml",
            "-o",
            tmp_path / "out.html",
            "--record",
            taken,
        ],
    )
    assert exit_code == EXIT_OUTPUT_ERROR


def test_citation_names_the_ensemble_and_the_inputs(tmp_path: Path) -> None:
    model = _model_dict(tmp_path)
    html = render_validated(model, _load_minimal_content())
    citation = html.split('id="citationBlock">', 1)[1].split("</pre>", 1)[0]
    assert (
        f"Ensemble: {model['ensemble']['draws']} runs, seed {model['ensemble']['seed']}"
        f" | inputs {model['input_fingerprint'][:12]}"
    ) in citation


def _range_model(
    strict_median: list[float],
    strict_settled: list[bool],
    strict_spans: list[tuple[float, float]] | None = None,
) -> dict[str, Any]:
    """Engine: every draw settles at 50. Strict: as given; an unsettled draw
    swings across the whole scale unless ``strict_spans`` says otherwise."""
    draws = len(strict_median)
    spans = strict_spans or [
        (median, median) if settled else (0.0, 100.0)
        for median, settled in zip(strict_median, strict_settled, strict=True)
    ]
    return {
        "ensemble": {
            "outcomes": {
                "median": [50.0] * draws,
                "settled": [True] * draws,
                "median_min": [50.0] * draws,
                "median_max": [50.0] * draws,
                "strict_median": strict_median,
                "strict_settled": strict_settled,
                "strict_min": [low for low, _ in spans],
                "strict_max": [high for _, high in spans],
            }
        }
    }


def _range_content(low: float, high: float, confidence: float) -> dict[str, Any]:
    return {
        "prediction": {
            "range_low": low,
            "range_high": high,
            "confidence_pct": confidence,
        }
    }


def test_range_warnings_flag_runs_settling_outside_the_range() -> None:
    # Strict: 3 of 10 settle below 10, 5 inside, 2 don't settle.
    model = _range_model([5.0] * 3 + [50.0] * 7, [True] * 8 + [False] * 2)
    # Anchor: (100% + 50%) / 2 = 75%; 80% is within 10 points of it.
    (warning,) = range_warnings(model, _range_content(10, 60, 80))
    assert warning.startswith("30% of the strict reading's runs land outside")
    assert "range_label" in warning
    assert range_warnings(model, _range_content(0, 60, 80)) == []


def test_range_warnings_flag_a_confidence_far_above_the_anchor() -> None:
    # Strict: 6 of 10 inside 0-60, 1 above (10%, under a fifth), 3 unsettled.
    # Anchor: (100% + 60%) / 2 = 80%.
    model = _range_model([50.0] * 6 + [90.0] * 4, [True] * 7 + [False] * 3)
    (warning,) = range_warnings(model, _range_content(0, 60, 91))
    assert warning.startswith(
        "confidence_pct 91 is 11 points above the model's anchor (80.0%"
    )
    assert "confidence_note" in warning
    # Up to 10 points above the anchor, or anywhere below it, is the
    # analyst's call, to explain in confidence_note without a warning.
    for confidence in (90, 80, 50, 20):
        assert range_warnings(model, _range_content(0, 60, confidence)) == []


def test_range_warnings_report_both_checks_together() -> None:
    model = _range_model([50.0] * 6 + [90.0] * 4, [True] * 10)
    warnings_found = range_warnings(model, _range_content(0, 60, 95))
    assert len(warnings_found) == 2
    assert warnings_found[0].startswith("40% of the strict reading's runs")
    assert "is 15 points above the model's anchor (80.0%" in warnings_found[1]


def test_range_warnings_place_a_run_that_never_settles_by_its_span() -> None:
    # Strict: 5 settle at 50; 3 never settle but stay within 40-58; 2 never
    # settle and stay within 70-90. Engine: all settle at 50.
    spans = [(50.0, 50.0)] * 5 + [(40.0, 58.0)] * 3 + [(70.0, 90.0)] * 2
    model = _range_model(
        [50.0] * 5 + [45.0] * 3 + [80.0] * 2, [True] * 5 + [False] * 5, spans
    )
    # 0-60: strict inside 80%, above 20% (a fifth); anchor (100 + 80) / 2 = 90.
    (warning,) = range_warnings(model, _range_content(0, 60, 90))
    assert warning.startswith("20% of the strict reading's runs land outside")
    assert range_warnings(model, _range_content(0, 100, 100)) == []
    # 0-55: the 40-58 swings cross 55, so they are placed nowhere: strict
    # inside 50%, outside 20%; anchor 75, so 86 is 11 points above it.
    found = range_warnings(model, _range_content(0, 55, 86))
    assert len(found) == 2
    assert "is 11 points above the model's anchor (75.0%" in found[1]


def test_the_sample_passes_the_range_checks() -> None:
    from predictioneers_game.run_model import load_spec, run_spec

    root = Path(__file__).resolve().parent.parent
    model_json, _summary = run_spec(
        load_spec(root / "examples" / "sample" / "spec.json")
    )
    content = load_yaml_or_json(root / "examples" / "sample" / "content.yaml")
    assert range_warnings(json.loads(model_json), content) == []
