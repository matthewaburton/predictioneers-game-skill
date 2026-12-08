"""Render a Predictioneer's Game data journalism piece.

Combines BDM engine output (JSON) with a content file (YAML or JSON) and
produces a single-file interactive HTML presentation following the
five-act structure.

Two-file contract:

* ``model.json`` is produced by ``BDMModel.export_model()`` and holds only
  the numbers (actors, position history, median positions, diagnostic
  weighted means, scenarios).
* The content file (YAML or JSON) holds only the prose. Its schema is
  documented in ``references/content-schema.md`` and enforced by
  ``validate_content()`` below.

The Jinja environment uses ``StrictUndefined`` and ``autoescape=False``:
missing context keys must raise (rather than silently render as empty
strings), and HTML inside the content YAML is rendered verbatim because
that prose is hand-authored and trusted.

Usage (installed package):
    predictioneers-render model.json content.yaml -o presentation.html

Usage (skill archive):
    python3 scripts/generate_presentation.py model.json content.yaml \\
        -o presentation.html

CLI exit codes:
    0   Render succeeded
    2   Command-line usage error from argparse
    10  Model file not found
    11  Content file not found
    12  Template file not found
    20  Input parsing or schema validation failed
    30  Template rendering failed
    40  Output file could not be written
    50  Degenerate model output (override with --allow-degenerate)
    60  Missing renderer dependency (pyyaml or jinja2)
"""

from __future__ import annotations

import argparse
import base64
import difflib
import importlib.util
import json
import math
import re
import sys
from datetime import datetime
from importlib.resources import files as resource_files
from pathlib import Path
from typing import Any, TypeGuard, cast

METHODOLOGY_LABEL = "Scholz, Calbert & Smith (2011) BDM reconstruction"

try:
    import yaml
    from jinja2 import Environment, FileSystemLoader, StrictUndefined, TemplateError
except ImportError as exc:
    print(
        f"ERROR: Missing renderer dependency ({exc.name}). "
        "Install with: pip install pyyaml jinja2",
        file=sys.stderr,
    )
    raise SystemExit(60) from exc

DEFAULT_TEMPLATE_NAME = "presentation.html.j2"
# Mirrors bdm_engine.HEX_COLOR_PATTERN; the renderer must not import the
# engine, so the pattern is repeated here.
HEX_COLOR_PATTERN = re.compile(r"#[0-9a-fA-F]{6}")

EXIT_OK = 0
EXIT_MISSING_MODEL = 10
EXIT_MISSING_CONTENT = 11
EXIT_MISSING_TEMPLATE = 12
EXIT_INPUT_VALIDATION = 20
EXIT_RENDER_ERROR = 30
EXIT_OUTPUT_ERROR = 40
EXIT_DEGENERATE = 50
EXIT_MISSING_DEPENDENCY = 60

# Content schema, mirroring references/content-schema.md. Each required
# section maps its required fields to a kind:
#   "text"        a string (HTML allowed where the schema says so)
#   "text_list"   a list of strings
#   "number"      a finite int or float
#   "percent"     an int from 0 to 100
#   "fact_cards"  a list of {number, label, description} mappings
CONTENT_REQUIRED_FIELDS: dict[str, dict[str, str]] = {
    "metadata": {
        "title": "text",
        "title_html": "text",
        "subtitle": "text",
        "eyebrow": "text",
        "meta_line": "text",
        "attribution": "text",
    },
    "spectrum": {
        "low_label": "text",
        "high_label": "text",
        "low_short": "text",
        "high_short": "text",
    },
    "situation": {
        "heading": "text",
        "paragraphs": "text_list",
        "fact_cards": "fact_cards",
    },
    "framework": {
        "paragraphs": "text_list",
        "master_question": "text",
        "spectrum_explanation": "text",
        "disclaimer": "text",
    },
    "actors_section": {"intro": "text"},
    "dynamics_section": {
        "intro": "text",
        "key_finding": "text",
        "closing_paragraphs": "text_list",
    },
    "scenarios_section": {"intro": "text"},
    "prediction": {
        "range": "text",
        "range_low": "number",
        "range_high": "number",
        "range_label": "text",
        "items": "text_list",
        "confidence_pct": "percent",
        "confidence_note": "text",
        "bottom_line": "text",
        "caveats": "text_list",
    },
}
# Optional fields; a null value counts as absent.
CONTENT_OPTIONAL_FIELDS: dict[str, dict[str, str]] = {
    "metadata": {"date": "text", "footer_note": "text"},
    "dynamics_section": {"key_finding_caveat": "text", "round_narratives": "text_list"},
}
# Optional scenarios_section maps whose keys must be model scenario keys.
SCENARIO_TEXT_MAPS = ("tab_labels", "descriptions", "scenario_caveats")


def _type_label(value: Any) -> str:
    """Name a value's type the way a YAML or JSON author would."""
    if value is None:
        return "null"
    return {
        "str": "string",
        "int": "integer",
        "float": "number",
        "bool": "boolean",
        "list": "list",
        "dict": "mapping",
    }.get(type(value).__name__, type(value).__name__)


def _is_number(value: Any) -> TypeGuard[float]:
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _is_number_list(value: Any) -> bool:
    return isinstance(value, list) and all(_is_number(item) for item in value)


def _is_text_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _is_round_or_none(value: Any) -> bool:
    return value is None or (isinstance(value, int) and not isinstance(value, bool))


def _close_match_hint(key: str, candidates: list[str]) -> str:
    matches = difflib.get_close_matches(key, candidates, n=1)
    return f" (did you mean {matches[0]!r}?)" if matches else ""


def _resolve_skill_version() -> str:
    """Resolve the skill version for embedding in rendered presentations.

    Resolution order:

    1. Skill archive layout: load ``_version.py`` from the sibling
       ``scripts/`` directory via ``importlib.util.spec_from_file_location``
       (avoids leaking the archive's ``scripts/`` onto ``sys.path``).
    2. Installed package metadata via ``importlib.metadata.version()``.
       This is the path for wheels and editable installs registered via
       ``uv sync``; it reports the ``pyproject.toml`` ``[project].version``
       (e.g. ``0.4.0``) rather than the committed placeholder in
       ``__init__.py``.
    3. Module attribute: ``predictioneers_game.__version__``. Fallback
       for unusual setups where the package is importable but not
       registered with the installer.
    4. ``"unknown"`` so the Jinja context key is always populated and
       ``StrictUndefined`` never fires on it.
    """
    script_path = Path(__file__).resolve()
    if script_path.parent.name == "scripts":
        version_path = script_path.parent / "_version.py"
        if version_path.is_file():
            spec = importlib.util.spec_from_file_location(
                "_predictioneers_skill_version", version_path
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
    from importlib.metadata import PackageNotFoundError
    from importlib.metadata import version as _pkg_version

    try:
        return _pkg_version("predictioneers-game")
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


def default_template_dir() -> Path:
    """Resolve the templates directory for either deployment layout.

    Resolution order:
    1. Skill archive layout: ``<archive_root>/templates/`` when this file
       lives under a ``scripts/`` directory.
    2. Installed-package layout: ``predictioneers_game/templates/`` via
       ``importlib.resources``.
    3. Fallback: a sibling ``templates/`` directory next to this file.
    """
    script_path = Path(__file__).resolve()
    # Skill archive: scripts/generate_presentation.py with templates/ at skill root
    if script_path.parent.name == "scripts":
        archive_templates = script_path.parent.parent / "templates"
        if archive_templates.is_dir():
            return archive_templates
    # Installed package: predictioneers_game/templates/
    try:
        pkg_templates = resource_files("predictioneers_game").joinpath("templates")
        return Path(str(pkg_templates))
    except (TypeError, FileNotFoundError, ModuleNotFoundError):
        pass
    return script_path.parent / "templates"


def load_yaml_or_json(path: Path) -> dict[str, Any]:
    """Load either YAML or JSON based on file extension."""
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in {".yaml", ".yml"}:
        data = yaml.safe_load(text)
        if not isinstance(data, dict):
            raise ValueError(f"Expected mapping in {path}, got {type(data).__name__}")
        return data
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError(f"Expected object in {path}, got {type(data).__name__}")
    return data


def validate_model(model: dict[str, Any]) -> None:
    """Verify ``model`` has the structure produced by ``BDMModel.export_model()``.

    ``main()`` calls this before the degeneracy gate, and ``render()``
    before rendering, so a malformed file fails with exit 20 and a readable
    list of problems instead of a traceback, a misleading exit 50, or an
    opaque ``StrictUndefined`` error. Every field the gate or the template
    reads is type-checked. Also enforces ``issue_min=0.0`` /
    ``issue_max=100.0``: the template hardcodes a 0-100 spectrum, so
    custom-bound engine outputs (e.g. Scholz EEC-9 reproductions on
    a 4..10 emissions scale) cannot be rendered.
    """
    required = {
        "methodology",
        "run_config",
        "actors",
        "position_history",
        "median_positions",
        "weighted_means",
        "rounds",
        "ever_moved",
        "convergence_round",
        "polarization_index",
        "scenarios",
    }
    missing = required - set(model.keys())
    if missing:
        raise ValueError(
            f"Model JSON missing required keys: {sorted(missing)}. "
            "Was this produced by BDMModel.export_model()?"
        )
    if model["methodology"] != "scholz_2011_bdm_reconstruction":
        raise ValueError("Model JSON was not produced by the Scholz BdM engine.")

    problems: list[str] = []
    _check_run_config(model["run_config"], problems)
    actors = _check_actors(model["actors"], problems)

    medians = model["median_positions"]
    means = model["weighted_means"]
    if not _is_number_list(medians) or not medians:
        problems.append("Model JSON contains no median_positions, or a non-number.")
        medians = None
    if not _is_number_list(means) or not means:
        problems.append("Model JSON contains no weighted_means, or a non-number.")
    elif medians is not None and len(means) != len(medians):
        problems.append(
            f"weighted_means has {len(means)} entries but median_positions "
            f"has {len(medians)}."
        )
    rounds = model["rounds"]
    if not isinstance(rounds, list):
        problems.append(f"rounds must be a list, got {_type_label(rounds)}.")
    elif medians is not None and len(rounds) != len(medians) - 1:
        problems.append(
            f"rounds has {len(rounds)} entries; expected {len(medians) - 1} "
            "(one fewer than median_positions)."
        )
    if actors is not None:
        _check_position_history(model["position_history"], actors, medians, problems)
    _check_run_diagnostics(model, "", problems)
    _check_scenarios(
        model["scenarios"],
        None if actors is None else [actor["name"] for actor in actors],
        problems,
    )
    _check_q_sensitivity(model.get("q_sensitivity"), problems)

    engine_version = model.get("engine_version")
    if engine_version is not None and not isinstance(engine_version, str):
        problems.append(
            f"engine_version must be a string, got {_type_label(engine_version)}."
        )
    if "generated_at" in model:
        generated_at = model["generated_at"]
        if not isinstance(generated_at, str):
            problems.append(
                f"Model JSON generated_at must be a string, "
                f"got {_type_label(generated_at)}."
            )
        else:
            try:
                datetime.fromisoformat(generated_at)
            except ValueError:
                problems.append(
                    f"Model JSON generated_at is not a valid ISO 8601 string: "
                    f"{generated_at!r}"
                )

    if problems:
        raise ValueError(
            "Model JSON failed validation. Re-export it with "
            "BDMModel.export_model() rather than editing it by hand:\n  - "
            + "\n  - ".join(problems)
        )


def _check_run_config(run_config: Any, problems: list[str]) -> None:
    if not isinstance(run_config, dict):
        problems.append(f"run_config must be a mapping, got {_type_label(run_config)}.")
        return
    if "q_rationale" not in run_config:
        problems.append("Model JSON run_config missing required key: q_rationale.")
    else:
        rationale = run_config["q_rationale"]
        if rationale is not None and not isinstance(rationale, str):
            problems.append(
                "run_config.q_rationale must be a string, "
                f"got {_type_label(rationale)}."
            )
    q_value = run_config.get("status_quo_probability")
    if not _is_number(q_value) or not 0.0 <= q_value <= 1.0:
        problems.append(
            "run_config.status_quo_probability must be a number from 0 to 1, "
            f"got {q_value!r}."
        )
    issue_min = run_config.get("issue_min")
    issue_max = run_config.get("issue_max")
    if issue_min != 0.0 or issue_max != 100.0:
        problems.append(
            f"Renderer requires issue_min=0.0 and issue_max=100.0, "
            f"got issue_min={issue_min}, issue_max={issue_max}. "
            "The presentation template hardcodes a 0-100 spectrum "
            "(axis labels, actor dot positioning). Rebuild the model "
            "with default issue bounds to render."
        )


def _check_actors(actors: Any, problems: list[str]) -> list[dict[str, Any]] | None:
    """Check the actors list; return it, or None if its names are unusable."""
    if not isinstance(actors, list) or not actors:
        problems.append("Model JSON contains no actors.")
        return None
    names: list[str] = []
    for index, actor in enumerate(cast("list[Any]", actors)):
        path = f"actors[{index}]"
        if not isinstance(actor, dict):
            problems.append(f"{path} must be a mapping, got {_type_label(actor)}.")
            return None
        name = actor.get("name")
        if not isinstance(name, str) or not name:
            problems.append(f"{path}.name must be a non-empty string.")
            return None
        if name in names:
            problems.append(f"Actor name {name!r} appears more than once.")
        names.append(name)
        for key in ("pos", "cap", "sal"):
            if not _is_number(actor.get(key)):
                problems.append(
                    f"{path}.{key} ({name}) must be a number, "
                    f"got {_type_label(actor.get(key))}."
                )
        color = actor.get("color")
        if not isinstance(color, str) or not HEX_COLOR_PATTERN.fullmatch(color):
            problems.append(
                f"Actor {name!r} color must be a 6-digit hex "
                f"string such as '#4a7fb5', got {color!r}."
            )
        rationale = actor.get("rationale")
        if not isinstance(rationale, str):
            problems.append(
                f"{path}.rationale ({name}) must be a string, "
                f"got {_type_label(rationale)}."
            )
    return actors


def _check_position_history(
    history: Any,
    actors: list[dict[str, Any]],
    medians: list[float] | None,
    problems: list[str],
) -> None:
    if not isinstance(history, dict):
        problems.append(
            f"position_history must be a mapping, got {_type_label(history)}."
        )
        return
    names = {actor["name"] for actor in actors}
    if set(history) != names:
        problems.append(
            "position_history must have exactly one entry per actor; "
            f"missing {sorted(names - set(history))}, "
            f"unexpected {sorted(set(history) - names)}."
        )
        return
    for actor in actors:
        name = actor["name"]
        trajectory = history[name]
        path = f"position_history[{name!r}]"
        if not _is_number_list(trajectory) or not trajectory:
            problems.append(f"{path} must be a non-empty list of numbers.")
            continue
        if medians is not None and len(trajectory) != len(medians):
            problems.append(
                f"{path} has {len(trajectory)} entries but median_positions "
                f"has {len(medians)}."
            )
        # run() records round 0 rounded to 3 decimals, so a larger gap means
        # the history and the actors list come from different runs.
        pos = actor.get("pos")
        if _is_number(pos) and abs(trajectory[0] - pos) > 6e-4:
            problems.append(
                f"{path} starts at {trajectory[0]}, but the actor's pos is "
                f"{pos}. The history and the actors list come from different "
                "runs."
            )


def _check_run_diagnostics(
    section: dict[str, Any], path: str, problems: list[str]
) -> None:
    """Check the convergence diagnostics shared by the baseline and scenarios."""
    prefix = f"{path}." if path else ""
    if not isinstance(section.get("ever_moved"), bool):
        problems.append(
            f"{prefix}ever_moved must be true or false, "
            f"got {_type_label(section.get('ever_moved'))}."
        )
    if not _is_round_or_none(section.get("convergence_round")):
        problems.append(
            f"{prefix}convergence_round must be an integer or null, "
            f"got {_type_label(section.get('convergence_round'))}."
        )
    if not _is_number(section.get("polarization_index")):
        problems.append(
            f"{prefix}polarization_index must be a number, "
            f"got {_type_label(section.get('polarization_index'))}."
        )
    warnings_value = section.get("degeneracy_warnings")
    if warnings_value is not None and not _is_text_list(warnings_value):
        problems.append(
            f"{prefix}degeneracy_warnings must be a list of strings, "
            f"got {_type_label(warnings_value)}."
        )


def _check_scenarios(
    scenarios: Any, actor_names: list[str] | None, problems: list[str]
) -> None:
    if not isinstance(scenarios, dict) or not scenarios:
        problems.append(
            "scenarios must be a non-empty mapping; export_model() always "
            "writes the baseline entry."
        )
        return
    required = {
        "prediction",
        "mean",
        "actors",
        "converged",
        "ever_moved",
        "convergence_round",
        "polarization_index",
    }
    for key, scenario in scenarios.items():
        path = f"scenarios[{key!r}]"
        if not isinstance(scenario, dict):
            problems.append(f"{path} must be a mapping, got {_type_label(scenario)}.")
            continue
        missing = required - set(scenario)
        if missing:
            problems.append(f"{path} missing keys: {sorted(missing)}")
            continue
        for field in ("prediction", "mean"):
            if not _is_number(scenario[field]):
                problems.append(f"{path}.{field} must be a number.")
        if "median" in scenario and not _is_number(scenario["median"]):
            problems.append(f"{path}.median must be a number.")
        if not isinstance(scenario["converged"], bool):
            problems.append(f"{path}.converged must be true or false.")
        _check_run_diagnostics(scenario, path, problems)
        final_positions = scenario["actors"]
        if not isinstance(final_positions, dict) or not all(
            _is_number(value) for value in final_positions.values()
        ):
            problems.append(f"{path}.actors must map actor names to numbers.")
        elif actor_names is not None and set(final_positions) != set(actor_names):
            problems.append(
                f"{path}.actors must have one entry per actor; missing "
                f"{sorted(set(actor_names) - set(final_positions))}, unexpected "
                f"{sorted(set(final_positions) - set(actor_names))}."
            )
        for field in ("title", "description"):
            if field in scenario and not isinstance(scenario[field], str):
                problems.append(f"{path}.{field} must be a string.")
        if "changes" in scenario and not isinstance(scenario["changes"], dict):
            problems.append(f"{path}.changes must be a mapping.")
        if "median_positions" in scenario and not _is_number_list(
            scenario["median_positions"]
        ):
            problems.append(f"{path}.median_positions must be a list of numbers.")


def _check_q_sensitivity(rows: Any, problems: list[str]) -> None:
    if rows is None:
        return
    if not isinstance(rows, list):
        problems.append(f"q_sensitivity must be a list, got {_type_label(rows)}.")
        return
    for index, row in enumerate(cast("list[Any]", rows)):
        path = f"q_sensitivity[{index}]"
        if not isinstance(row, dict):
            problems.append(f"{path} must be a mapping, got {_type_label(row)}.")
            continue
        for field in ("q", "final_median_position"):
            if not _is_number(row.get(field)):
                problems.append(f"{path}.{field} must be a number.")
        if not isinstance(row.get("ever_moved"), bool):
            problems.append(f"{path}.ever_moved must be true or false.")
        if not _is_round_or_none(row.get("convergence_round")):
            problems.append(f"{path}.convergence_round must be an integer or null.")


def validate_content(
    content: dict[str, Any], model: dict[str, Any] | None = None
) -> None:
    """Verify ``content`` matches the schema in ``references/content-schema.md``.

    Every required section must be a mapping, and every field in
    ``CONTENT_REQUIRED_FIELDS`` must be present with the right type.
    Optional fields are type-checked when present and not null. All
    problems are reported together, with dotted paths, so one pass fixes
    them.

    When ``model`` is given (``render()`` and ``main()`` always pass it),
    the content is also checked against it: keys in ``tab_labels``,
    ``descriptions`` and ``scenario_caveats`` must be model scenario keys,
    and ``round_narratives`` must have one entry per median position.

    When adding a section or field to the content schema, update the
    tables at the top of this module and the schema doc together.
    """
    missing_top = set(CONTENT_REQUIRED_FIELDS) - set(content.keys())
    if missing_top:
        raise ValueError(
            f"Content file missing required top-level keys: {sorted(missing_top)}"
        )

    problems: list[str] = []
    for section_name, fields in CONTENT_REQUIRED_FIELDS.items():
        section = content[section_name]
        if not isinstance(section, dict):
            problems.append(
                f"{section_name} must be a mapping, got {_type_label(section)}."
            )
            continue
        optional = CONTENT_OPTIONAL_FIELDS.get(section_name, {})
        missing = sorted(set(fields) - set(section))
        if missing:
            unknown = [
                key
                for key in section
                if isinstance(key, str) and key not in fields and key not in optional
            ]
            message = f"{section_name} missing keys: {missing}"
            for field in missing:
                found = difflib.get_close_matches(field, unknown, n=1)
                if found:
                    message += f" ({found[0]!r} looks like a misspelling of {field!r})"
            problems.append(message)
        for field, kind in fields.items():
            if field in section:
                _check_content_field(
                    section[field], kind, f"{section_name}.{field}", problems
                )
        for field, kind in optional.items():
            if section.get(field) is not None:
                _check_content_field(
                    section[field], kind, f"{section_name}.{field}", problems
                )

    _check_prediction_range(content["prediction"], problems)
    _check_scenario_maps(content["scenarios_section"], model, problems)

    dynamics = content["dynamics_section"]
    if model is not None and isinstance(dynamics, dict):
        narratives = dynamics.get("round_narratives")
        num_rounds = len(model["median_positions"])
        if _is_text_list(narratives) and narratives and len(narratives) != num_rounds:
            problems.append(
                f"Number of round_narratives ({len(narratives)}) does not "
                f"match number of rounds in model ({num_rounds}): one for the "
                "initial positions plus one per round."
            )

    if problems:
        raise ValueError(
            "Content file failed validation:\n  - " + "\n  - ".join(problems)
        )


def _check_content_field(value: Any, kind: str, path: str, problems: list[str]) -> None:
    """Append a problem if ``value`` is not of the schema ``kind``."""
    if kind == "text":
        if not isinstance(value, str):
            hint = (
                " Quote it in YAML."
                if value is not None and not isinstance(value, list | dict)
                else ""
            )
            problems.append(f"{path} must be a string, got {_type_label(value)}.{hint}")
    elif kind == "text_list":
        if not isinstance(value, list):
            hint = (
                " Write each entry as a YAML list item starting with '- '."
                if isinstance(value, str)
                else ""
            )
            problems.append(
                f"{path} must be a list of strings, got {_type_label(value)}.{hint}"
            )
        else:
            for index, item in enumerate(value):
                if not isinstance(item, str):
                    problems.append(
                        f"{path}[{index}] must be a string, got {_type_label(item)}."
                    )
    elif kind == "number":
        if not _is_number(value):
            problems.append(
                f"{path} must be numeric (0-100), got {_type_label(value)}."
            )
    elif kind == "percent":
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or not 0 <= value <= 100
        ):
            problems.append(
                f"{path} must be an integer from 0 to 100 (for example 65, "
                f"not 0.65 or '65%'), got {value!r}."
            )
    elif kind == "fact_cards":
        if not isinstance(value, list):
            problems.append(
                f"{path} must be a list of cards, got {_type_label(value)}."
            )
            return
        for index, card in enumerate(cast("list[Any]", value)):
            card_path = f"{path}[{index}]"
            if not isinstance(card, dict):
                problems.append(
                    f"{card_path} must be a mapping with number, label and "
                    f"description, got {_type_label(card)}."
                )
                continue
            missing = sorted({"number", "label", "description"} - set(card))
            if missing:
                problems.append(f"{card_path} missing keys: {missing}")
            if "number" in card and not (
                isinstance(card["number"], str) or _is_number(card["number"])
            ):
                problems.append(
                    f"{card_path}.number must be a string or number, "
                    f"got {_type_label(card['number'])}."
                )
            for field in ("label", "description"):
                if field in card:
                    _check_content_field(
                        card[field], "text", f"{card_path}.{field}", problems
                    )
    else:  # pragma: no cover - guards the tables above
        raise AssertionError(f"Unknown content field kind {kind!r} for {path}.")


def _check_prediction_range(prediction: Any, problems: list[str]) -> None:
    if not isinstance(prediction, dict):
        return
    low = prediction.get("range_low")
    high = prediction.get("range_high")
    if not (_is_number(low) and _is_number(high)):
        return
    for key, value in (("range_low", low), ("range_high", high)):
        if not 0.0 <= float(value) <= 100.0:
            problems.append(
                f"prediction.{key}={value} is outside the [0, 100] spectrum."
            )
    if float(low) > float(high):
        problems.append(
            f"prediction.range_low ({low}) must be <= prediction.range_high ({high})."
        )


def _check_scenario_maps(
    scenarios_section: Any, model: dict[str, Any] | None, problems: list[str]
) -> None:
    """Check tab_labels, descriptions and scenario_caveats."""
    if not isinstance(scenarios_section, dict):
        return
    scenario_keys = list(model["scenarios"]) if model is not None else None
    tab_labels = scenarios_section.get("tab_labels")
    for map_name in SCENARIO_TEXT_MAPS:
        value = scenarios_section.get(map_name)
        if value is None:
            continue
        path = f"scenarios_section.{map_name}"
        if not isinstance(value, dict):
            problems.append(f"{path} must be a dict, got {_type_label(value)}.")
            continue
        if not all(isinstance(k, str) and isinstance(v, str) for k, v in value.items()):
            problems.append(f"{path} must map string scenario names to string text.")
            continue
        if scenario_keys is None:
            continue
        for key in value:
            if key in scenario_keys:
                continue
            hint = _close_match_hint(key, scenario_keys)
            if not hint and isinstance(tab_labels, dict):
                owners = [name for name, label in tab_labels.items() if label == key]
                if owners:
                    hint = (
                        f" (that is the tab label for {owners[0]!r}; keys are "
                        "full scenario names)"
                    )
            problems.append(
                f"{path} has key {key!r}, which is not a scenario in the "
                f"model{hint}. Model scenarios: {scenario_keys}."
            )


def content_warnings(model: dict[str, Any], content: dict[str, Any]) -> list[str]:
    """Return non-fatal mismatches between validated content and model.

    Prose is written by hand, so it goes stale if the model is re-run
    after it was drafted. Only the machine-readable band can be checked:
    a stated range that excludes the model's own final median is almost
    always stale or mistyped. Scenario medians outside the band are
    expected, so they are not flagged.
    """
    prediction = content["prediction"]
    low = float(prediction["range_low"])
    high = float(prediction["range_high"])
    final_median = float(model["median_positions"][-1])
    if low - 1e-9 <= final_median <= high + 1e-9:
        return []
    return [
        f"prediction range {low:g}-{high:g} excludes the model's final "
        f"median ({final_median:g}). If the model was re-run after the prose "
        "was written, re-check every number the prose quotes."
    ]


def build_scenarios_for_template(
    model: dict[str, Any], content: dict[str, Any]
) -> dict[str, dict[str, Any]]:
    """Merge scenario data from model with prose overrides from content.

    Tab labels, descriptions and caveats are keyed by the full scenario
    name (the ``model["scenarios"]`` dict key), not the abbreviated
    ``tab_label``. ``validate_content()`` rejects keys that match no
    scenario, because a stale key means stale prose. An empty mapping in
    YAML loads as null and counts as absent.
    """
    scenarios: dict[str, dict[str, Any]] = {}
    tab_labels = content["scenarios_section"].get("tab_labels") or {}
    description_overrides = content["scenarios_section"].get("descriptions") or {}
    scenario_caveats = content["scenarios_section"].get("scenario_caveats") or {}

    for key, sdata in model["scenarios"].items():
        scenarios[key] = {
            "title": sdata.get("title", key),
            "tab_label": tab_labels.get(key, sdata.get("title", key)),
            "desc": description_overrides.get(key, sdata.get("description", "")),
            "caveat": scenario_caveats.get(key, ""),
            "prediction": sdata["prediction"],
            "median": sdata.get("median", sdata["prediction"]),
            "mean": sdata["mean"],
            "actors": sdata["actors"],
            "converged": sdata["converged"],
            "ever_moved": sdata["ever_moved"],
            "convergence_round": sdata["convergence_round"],
            "polarization_index": sdata["polarization_index"],
        }
    return scenarios


def _script_json(value: Any) -> str:
    """Serialize ``value`` for embedding inside an inline ``<script>``.

    ``json.dumps`` leaves ``<``, ``>`` and ``&`` as they are, so a string
    containing ``"</script"`` would end the script element early. The
    ``\\u`` escapes are invisible to JavaScript, so HTML in round
    narratives still renders. Key order is preserved; Jinja's ``|tojson``
    sorts keys, which would reorder the scenario tabs.
    """
    return (
        json.dumps(value)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )


def build_actors_for_template(model: dict[str, Any]) -> list[dict[str, Any]]:
    """Pass actors through with the keys the template expects."""
    return [
        {
            "name": a["name"],
            "pos": a["pos"],
            "cap": a["cap"],
            "sal": a["sal"],
            "color": a["color"],
            "rationale": a["rationale"],
        }
        for a in model["actors"]
    ]


def check_degeneracy(model_data: dict[str, Any]) -> list[str]:
    """Aggregate degeneracy warnings from baseline + all scenarios.

    Returns one labeled warning per detected issue. The baseline section is
    labeled "baseline"; each scenario is labeled by its scenarios-dict key.

    Reads ``degeneracy_warnings`` emitted by the engine directly. Also runs
    a derived backstop check on each section that catches:

    - older model.json files predating the engine's warning emission
      (TOTAL_CONVERGENCE derived from final actor positions)
    - LOW_POLARIZATION (``polarization_index < 0.05``) which the engine
      does not currently emit but is documented as a degeneracy signal

    Top-level (baseline) reads final positions from ``position_history``
    (last value per actor). Each scenario reads them from ``actors``
    (``dict[name, float]``). This matches ``BDMModel.export_model()``.
    """
    warnings_out: list[str] = []

    def _section_warnings(
        section: dict[str, Any],
        label: str,
        final_positions: list[float],
    ) -> None:
        direct = section.get("degeneracy_warnings", []) or []
        for w in direct:
            warnings_out.append(f"[{label}] {w}")

        if not final_positions:
            return

        unique = len({round(p, 1) for p in final_positions})
        already_total = any("TOTAL_CONVERGENCE" in w for w in direct)
        if unique == 1 and not already_total:
            warnings_out.append(
                f"[{label}] TOTAL_CONVERGENCE: all actors share final "
                f"position {final_positions[0]:.1f} (derived)."
            )
        elif unique > 1:
            pol = section.get("polarization_index")
            already_low_pol = any("LOW_POLARIZATION" in w for w in direct)
            if pol is not None and pol < 0.05 and not already_low_pol:
                warnings_out.append(
                    f"[{label}] LOW_POLARIZATION: polarization_index={pol:.3f}."
                )

    baseline_history = model_data.get("position_history") or {}
    baseline_finals = [
        history[-1]
        for history in baseline_history.values()
        if isinstance(history, list) and history
    ]
    _section_warnings(model_data, "baseline", baseline_finals)

    for scen_name, scen in (model_data.get("scenarios") or {}).items():
        if not isinstance(scen, dict):
            continue
        scen_finals = [
            float(v)
            for v in (scen.get("actors") or {}).values()
            if isinstance(v, int | float)
        ]
        _section_warnings(scen, scen_name, scen_finals)

    return warnings_out


def render(
    model_path: Path,
    content_path: Path,
    template_dir: Path | None = None,
    template_name: str = DEFAULT_TEMPLATE_NAME,
) -> str:
    """Load and validate both inputs, then render; return the HTML string.

    Raises ``ValueError`` when either input fails ``validate_model()`` or
    ``validate_content()``, including a ``round_narratives`` list whose
    length does not match the model's rounds.
    """
    model = load_yaml_or_json(model_path)
    content = load_yaml_or_json(content_path)
    validate_model(model)
    validate_content(content, model)
    return render_validated(
        model, content, template_dir=template_dir, template_name=template_name
    )


def render_validated(
    model: dict[str, Any],
    content: dict[str, Any],
    template_dir: Path | None = None,
    template_name: str = DEFAULT_TEMPLATE_NAME,
) -> str:
    """Render inputs that already passed ``validate_model()`` and
    ``validate_content(content, model)``; return the HTML string.

    The Jinja environment is configured with ``StrictUndefined`` and
    ``autoescape=False`` -- see the module docstring for the rationale.
    Content may supply its own ``dynamics_section.round_narratives`` list
    (validation has checked its length), or omit it and accept the generic
    fallback generated below.
    """
    tdir = template_dir or default_template_dir()

    # ``num_rounds`` here is ``actual_simulated_rounds + 1`` because
    # ``BDMModel.run()`` seeds ``median_positions`` with the initial state
    # at index 0. The fallback narratives mirror that indexing: one
    # "initial positions" string followed by one per real round.
    num_rounds = len(model["median_positions"])
    round_narratives = content["dynamics_section"].get("round_narratives")
    if not round_narratives:
        round_narratives = [
            (
                "Initial positions before any strategic interaction. "
                f"Median/Condorcet outcome: {model['median_positions'][0]:.1f}. "
                f"Diagnostic weighted mean: {model['weighted_means'][0]:.1f}."
            )
        ] + [
            (
                f"Round {i}: actors continue strategic adjustment. "
                f"Median/Condorcet outcome: {model['median_positions'][i]:.1f}."
            )
            for i in range(1, num_rounds)
        ]
    if len(round_narratives) != num_rounds:
        raise ValueError(
            f"Number of round_narratives ({len(round_narratives)}) does not "
            f"match number of rounds in model ({num_rounds})."
        )

    skill_version = _resolve_skill_version()
    generated_at = model.get("generated_at") or "not recorded"
    n_actors = len(model["actors"])
    n_rounds = num_rounds - 1
    n_scenarios = len(model["scenarios"])
    q_value = float(model["run_config"]["status_quo_probability"])

    citation_lines = [
        content["metadata"]["title"],
        content["metadata"]["attribution"],
        f"predictioneers-game v{skill_version} | {METHODOLOGY_LABEL}",
        (
            f"Q = {q_value:.2f} | {n_actors} actors | "
            f"{n_rounds} rounds | {n_scenarios} scenarios"
        ),
        f"Run: {generated_at}",
    ]
    citation_text = "\n".join(citation_lines)

    model_b64 = base64.b64encode(
        json.dumps(model, separators=(",", ":")).encode("utf-8")
    ).decode("ascii")

    ctx: dict[str, Any] = {
        "skill_version": skill_version,
        "metadata": {**content["metadata"]},
        "spectrum": content["spectrum"],
        "situation": content["situation"],
        "framework": content["framework"],
        "actors_section": content["actors_section"],
        "dynamics_section": {
            **content["dynamics_section"],
            "round_narratives": round_narratives,
        },
        "scenarios_section": content["scenarios_section"],
        "prediction": content["prediction"],
        "run_config": model["run_config"],
        "ever_moved": model["ever_moved"],
        "convergence_round": model["convergence_round"],
        "polarization_index": model["polarization_index"],
        "q_sensitivity": model.get("q_sensitivity", []),
        "initial_mean": model["weighted_means"][0],
        "initial_median": model["median_positions"][0],
        "actors_json": _script_json(build_actors_for_template(model)),
        "position_history_json": _script_json(model["position_history"]),
        "median_positions_json": _script_json(model["median_positions"]),
        "weighted_means_json": _script_json(model["weighted_means"]),
        "scenarios_json": _script_json(build_scenarios_for_template(model, content)),
        "q_sensitivity_json": _script_json(model.get("q_sensitivity", [])),
        "q_sensitivity_baseline_json": _script_json(
            {
                "q": q_value,
                "median": model["median_positions"][-1],
            }
        ),
        "round_narratives_json": _script_json(round_narratives),
        "provenance": {
            "skill_version": skill_version,
            "methodology_label": METHODOLOGY_LABEL,
            "generated_at": generated_at,
            "q_value": q_value,
            "n_actors": n_actors,
            "n_rounds": n_rounds,
            "n_scenarios": n_scenarios,
            "citation_text": citation_text,
            "model_b64": model_b64,
        },
    }

    ctx["metadata"].setdefault("date", "")
    ctx["metadata"].setdefault("footer_note", "")
    ctx["dynamics_section"].setdefault("key_finding_caveat", "")

    # StrictUndefined: a missing context key must surface as a render
    # error rather than silently expand to "". autoescape=False: the
    # content YAML is hand-authored and is allowed to inject HTML
    # (e.g. ``title_html`` carries inline markup).
    env = Environment(
        loader=FileSystemLoader(str(tdir)),
        undefined=StrictUndefined,
        autoescape=False,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    template = env.get_template(template_name)
    return template.render(**ctx)


def main() -> int:
    """CLI entry point. See the module docstring for usage."""
    parser = argparse.ArgumentParser(
        description="Render a Predictioneer's Game data journalism HTML piece.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "model", type=Path, help="Path to model JSON (bdm_engine output)"
    )
    parser.add_argument("content", type=Path, help="Path to content YAML/JSON")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("presentation.html"),
        help="Output HTML path (default: presentation.html)",
    )
    parser.add_argument(
        "--template-dir",
        type=Path,
        default=None,
        help="Template directory (default: auto-detect package or skill layout)",
    )
    parser.add_argument(
        "--template-name",
        default=DEFAULT_TEMPLATE_NAME,
        help=f"Template filename (default: {DEFAULT_TEMPLATE_NAME})",
    )
    parser.add_argument(
        "--allow-degenerate",
        action="store_true",
        help=(
            "Render the presentation even if the model JSON contains "
            "degeneracy warnings (TOTAL_CONVERGENCE, "
            "POST_CONVERGENCE_OSCILLATION, LOW_POLARIZATION). "
            "Not recommended; see the Common Gotchas in SKILL.md for what "
            "each warning means."
        ),
    )
    args = parser.parse_args()

    tdir = args.template_dir or default_template_dir()

    if not args.model.is_file():
        print(f"ERROR: Model file not found: {args.model}", file=sys.stderr)
        return EXIT_MISSING_MODEL
    if not args.content.is_file():
        print(f"ERROR: Content file not found: {args.content}", file=sys.stderr)
        return EXIT_MISSING_CONTENT
    if not (tdir / args.template_name).is_file():
        print(
            f"ERROR: Template not found: {tdir / args.template_name}",
            file=sys.stderr,
        )
        return EXIT_MISSING_TEMPLATE

    # Validate both inputs before the degeneracy gate, so exit 50 only
    # ever means "valid inputs, degenerate model" and a malformed file
    # cannot crash the gate or be misreported as degenerate.
    try:
        model_data = load_yaml_or_json(args.model)
        content_data = load_yaml_or_json(args.content)
        validate_model(model_data)
        validate_content(content_data, model_data)
    except (yaml.YAMLError, ValueError, OSError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return EXIT_INPUT_VALIDATION

    degen = check_degeneracy(model_data)
    if degen:
        print("WARNING: Degenerate model output detected:", file=sys.stderr)
        for w in degen:
            print(f"   {w}", file=sys.stderr)
        if args.allow_degenerate:
            print(
                "\nProceeding because --allow-degenerate was passed. The "
                "presentation will publish results that are not valid "
                "strategic predictions.\n",
                file=sys.stderr,
            )
        else:
            print(
                "\nRefusing to render. The presentation would publish "
                "results that are not valid strategic predictions.\n"
                "See the Common Gotchas in SKILL.md for what each warning "
                "means and what to check. Don't edit the model just to "
                "clear a warning.\n"
                "To override (not recommended), pass --allow-degenerate.\n",
                file=sys.stderr,
            )
            return EXIT_DEGENERATE

    for warning_text in content_warnings(model_data, content_data):
        print(f"WARNING: {warning_text}", file=sys.stderr)

    try:
        html = render_validated(
            model_data,
            content_data,
            template_dir=tdir,
            template_name=args.template_name,
        )
    except (ValueError, KeyError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return EXIT_INPUT_VALIDATION
    except TemplateError as e:
        print(f"ERROR: Template render failed: {e}", file=sys.stderr)
        return EXIT_RENDER_ERROR

    try:
        args.output.write_text(html, encoding="utf-8")
        size_kb = args.output.stat().st_size / 1024
    except OSError as e:
        print(f"ERROR: Could not write output file {args.output}: {e}", file=sys.stderr)
        return EXIT_OUTPUT_ERROR
    print(f"Rendered {args.output} ({size_kb:.1f} KB)")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
