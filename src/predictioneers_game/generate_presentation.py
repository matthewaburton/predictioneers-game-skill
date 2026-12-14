# /// script
# requires-python = ">=3.11"
# dependencies = ["jinja2>=3.1", "pyyaml>=6.0"]
# ///
"""Render a Predictioneer's Game data journalism piece.

Combines BDM engine output (JSON) with a content file (YAML or JSON) and
produces a single-file interactive HTML presentation following the
five-act structure, plus ``forecast_record.json`` next to it: the
question, resolution date, bands, the model's share for each band beside
the two benchmarks' (the starting median and the weighted mean, which skip
the bargaining rounds), and the analyst's range and confidence, to keep and
score on the resolution date (``--record`` writes it elsewhere).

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

Usage (skill archive; run from the working directory, not the skill's):
    python3 <skill-dir>/scripts/generate_presentation.py model.json \\
        content.yaml -o presentation.html

The renderer needs jinja2, and pyyaml for YAML content (JSON content needs
only jinja2). Where they are not installed, ``uv run <skill-dir>/scripts/
generate_presentation.py ...`` installs both from the inline metadata at
the top of this file.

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
    60  Missing renderer dependency (jinja2, or pyyaml for YAML content)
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
from datetime import UTC, date, datetime
from importlib.resources import files as resource_files
from pathlib import Path
from typing import Any, TypeGuard, cast

# The archive's scripts run on whatever python3 the host has. Below the
# declared floor, say so instead of failing on an import.
if sys.version_info < (3, 11):  # noqa: UP036
    print(
        "ERROR: this script needs Python 3.11 or later, not "
        f"{sys.version.split()[0]}. Run it with `uv run --python 3.11 <script> ...` "
        "or a newer python3.",
        file=sys.stderr,
    )
    raise SystemExit(60)

METHODOLOGY_LABEL = (
    "Scholz, Calbert & Smith (2011) BDM reconstruction, with Bueno de Mesquita's "
    "1985 no-challenge utilities"
)


def missing_dependency_message(package: str) -> str:
    """Name the missing package and the ways to run without installing it."""
    script = Path(__file__).resolve()
    lines = [
        f"ERROR: Missing renderer dependency: {package}. Any of these works:",
        f"  uv run {script} <model.json> <content> -o <presentation.html>",
        f"  uv run --with jinja2 --with pyyaml python {script} ...",
        "  python3 -m venv /tmp/pg-venv && /tmp/pg-venv/bin/pip install "
        f"jinja2 pyyaml, then /tmp/pg-venv/bin/python {script} ...",
    ]
    if package == "pyyaml":
        lines.append("Or write the content as JSON, which needs only jinja2.")
    return "\n".join(lines)


class MissingDependencyError(RuntimeError):
    """A package the input needs is not installed."""

    def __init__(self, package: str) -> None:
        super().__init__(package)
        self.package = package


try:
    from jinja2 import Environment, FileSystemLoader, StrictUndefined, TemplateError
except ImportError as exc:
    print(missing_dependency_message("jinja2"), file=sys.stderr)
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

# Mirrors bdm_engine.BASELINE_KEY. export_model() writes the baseline run at
# the top level of model.json and again under this key in ``scenarios``.
BASELINE_KEY = "baseline"
# Per-run diagnostics the engine writes for the baseline and every scenario.
# The engine is the only degeneracy detector, so the renderer requires them
# rather than re-deriving any check.
RUN_DIAGNOSTIC_KEYS = (
    "degeneracy_warnings",
    "cautions",
    "median_stability",
    "median_pivot",
    "tie_rule_check",
)
# What 0.8.0 added: the page leads with the ensemble's band shares, so a
# model.json without them can't be rendered.
FORECAST_KEYS = ("forecast", "ensemble", "input_fingerprint")
# Keys validate_model() requires at the top level and in every scenario.
# tests/test_generate_presentation.py checks both against the engine's
# ModelExport and ScenarioExport, so the two sides can't drift apart.
MODEL_REQUIRED_KEYS = frozenset(
    {
        *FORECAST_KEYS,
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
        *RUN_DIAGNOSTIC_KEYS,
        "scenarios",
    }
)
SCENARIO_REQUIRED_KEYS = frozenset(
    {
        "prediction",
        "mean",
        "actors",
        "converged",
        "ever_moved",
        "convergence_round",
        "polarization_index",
        *RUN_DIAGNOSTIC_KEYS,
    }
)
DEGENERATE_CITATION_LINE = (
    "DEGENERATE RUN: rendered despite degeneracy warnings; not a valid forecast"
)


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
       (e.g. ``0.7.0``) rather than the committed placeholder in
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
    """Load either YAML or JSON based on file extension.

    pyyaml is imported only for a YAML file, so JSON input works without
    it; a YAML file without it raises ``MissingDependencyError``.
    """
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in {".yaml", ".yml"}:
        try:
            import yaml
        except ImportError as exc:
            raise MissingDependencyError("pyyaml") from exc
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise ValueError(f"{path} is not valid YAML: {exc}") from exc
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
    missing = MODEL_REQUIRED_KEYS - set(model.keys())
    if (
        missing
        and missing & set(RUN_DIAGNOSTIC_KEYS)
        and (missing <= {*RUN_DIAGNOSTIC_KEYS, *FORECAST_KEYS})
    ):
        raise ValueError(
            f"Model JSON has no {', '.join(sorted(missing))}. It was exported "
            "by an engine older than 0.7.0, which did not run every "
            "degeneracy check. Re-run the model with this skill's "
            "bdm_engine.py and export it again."
        )
    if missing and missing <= set(FORECAST_KEYS):
        raise ValueError(
            f"Model JSON has no {', '.join(sorted(missing))}. The report "
            "leads with the share of model runs in each band, which engines "
            "before 0.8.0 didn't compute. Add resolution_date, bands, "
            "q_range and every actor's position_range, capability_range and "
            "salience_range to the spec and re-run scripts/run_model.py (or "
            "call define_forecast() and run_ensemble() before export_model())."
        )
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
    bands = _check_forecast(model["forecast"], problems)
    _check_ensemble(
        model["ensemble"],
        None if bands is None else len(bands),
        None if actors is None else [actor["name"] for actor in actors],
        problems,
    )
    fingerprint = model["input_fingerprint"]
    if not isinstance(fingerprint, str) or not re.fullmatch(
        r"[0-9a-f]{64}", fingerprint
    ):
        problems.append("input_fingerprint must be a SHA-256 hex digest.")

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
    for field in ("degeneracy_warnings", "cautions"):
        if not _is_text_list(section.get(field)):
            problems.append(
                f"{prefix}{field} must be a list of strings, "
                f"got {_type_label(section.get(field))}."
            )
    _check_median_stability(section.get("median_stability"), prefix, problems)
    _check_median_pivot(section.get("median_pivot"), prefix, problems)
    _check_tie_rule_check(section.get("tie_rule_check"), prefix, problems)


def _check_median_stability(value: Any, prefix: str, problems: list[str]) -> None:
    path = f"{prefix}median_stability"
    if not isinstance(value, dict):
        problems.append(f"{path} must be a mapping, got {_type_label(value)}.")
        return
    extra_rounds = value.get("extra_rounds")
    if extra_rounds is None or not _is_round_or_none(extra_rounds):
        problems.append(f"{path}.extra_rounds must be an integer.")
    for field in ("min", "max", "range"):
        if not _is_number(value.get(field)):
            problems.append(f"{path}.{field} must be a number.")
    if not isinstance(value.get("stable"), bool):
        problems.append(f"{path}.stable must be true or false.")


def _check_median_pivot(value: Any, prefix: str, problems: list[str]) -> None:
    path = f"{prefix}median_pivot"
    if not isinstance(value, dict):
        problems.append(f"{path} must be a mapping, got {_type_label(value)}.")
        return
    for field in ("position", "slack_share", "step"):
        if not _is_number(value.get(field)):
            problems.append(f"{path}.{field} must be a number.")
    if not _is_text_list(value.get("actors")):
        problems.append(f"{path}.actors must be a list of strings.")
    flips = value.get("flips")
    if not isinstance(flips, list):
        problems.append(f"{path}.flips must be a list, got {_type_label(flips)}.")
        return
    for index, flip in enumerate(cast("list[Any]", flips)):
        if (
            not isinstance(flip, dict)
            or not isinstance(flip.get("actor"), str)
            or flip.get("parameter") not in ("capability", "salience")
            or not all(
                _is_number(flip.get(field))
                for field in ("value", "start_median", "end_median")
            )
        ):
            problems.append(
                f"{path}.flips[{index}] must have a string actor, a parameter "
                "of 'capability' or 'salience', and number value, "
                "start_median and end_median."
            )


def _check_tie_rule_check(value: Any, prefix: str, problems: list[str]) -> None:
    path = f"{prefix}tie_rule_check"
    if not isinstance(value, dict):
        problems.append(f"{path} must be a mapping, got {_type_label(value)}.")
        return
    for field in ("applies", "strict_stable", "sensitive"):
        if not isinstance(value.get(field), bool):
            problems.append(f"{path}.{field} must be true or false.")
    for field in ("strict_final_median", "strict_min", "strict_max", "max_difference"):
        if not _is_number(value.get(field)):
            problems.append(f"{path}.{field} must be a number.")
    medians = value.get("strict_median_positions")
    if not isinstance(medians, list) or not all(
        _is_number(m) for m in cast("list[Any]", medians)
    ):
        problems.append(f"{path}.strict_median_positions must be a list of numbers.")


def _check_scenarios(
    scenarios: Any, actor_names: list[str] | None, problems: list[str]
) -> None:
    if not isinstance(scenarios, dict) or not scenarios:
        problems.append(
            "scenarios must be a non-empty mapping; export_model() always "
            "writes the baseline entry."
        )
        return
    for key, scenario in scenarios.items():
        path = f"scenarios[{key!r}]"
        if not isinstance(scenario, dict):
            problems.append(f"{path} must be a mapping, got {_type_label(scenario)}.")
            continue
        missing = SCENARIO_REQUIRED_KEYS - set(scenario)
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
        for field in ("q", "final_median_position", "polarization_index"):
            if not _is_number(row.get(field)):
                problems.append(f"{path}.{field} must be a number.")
        if not isinstance(row.get("ever_moved"), bool):
            problems.append(f"{path}.ever_moved must be true or false.")
        if not _is_round_or_none(row.get("convergence_round")):
            problems.append(f"{path}.convergence_round must be an integer or null.")
        for field in ("degeneracy_warnings", "cautions"):
            if not _is_text_list(row.get(field)):
                problems.append(
                    f"{path}.{field} must be a list of strings, "
                    f"got {_type_label(row.get(field))}."
                )
        _check_median_stability(row.get("median_stability"), f"{path}.", problems)


def _check_forecast(forecast: Any, problems: list[str]) -> list[dict[str, Any]] | None:
    """Check ``forecast``; return its bands when they are usable."""
    if not isinstance(forecast, dict):
        problems.append(f"forecast must be a mapping, got {_type_label(forecast)}.")
        return None
    data = cast("dict[str, Any]", forecast)
    resolution_date = data.get("resolution_date")
    if not isinstance(resolution_date, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}", resolution_date
    ):
        problems.append("forecast.resolution_date must be a date, YYYY-MM-DD.")
    else:
        try:
            date.fromisoformat(resolution_date)
        except ValueError:
            problems.append(
                f"forecast.resolution_date {resolution_date!r} is not a date."
            )
    bands = data.get("bands")
    if not isinstance(bands, list) or len(cast("list[Any]", bands)) < 2:
        problems.append("forecast.bands must list at least two bands.")
        return None
    checked: list[dict[str, Any]] = []
    for index, band in enumerate(cast("list[Any]", bands)):
        path = f"forecast.bands[{index}]"
        if not isinstance(band, dict):
            problems.append(f"{path} must be a mapping.")
            continue
        band_data = cast("dict[str, Any]", band)
        fine = True
        for key in ("low", "high"):
            if not _is_number(band_data.get(key)):
                problems.append(f"{path}.{key} must be a number.")
                fine = False
        for key in ("label", "description"):
            if not isinstance(band_data.get(key), str) or not band_data[key].strip():
                problems.append(f"{path}.{key} must be non-empty text.")
                fine = False
        if fine:
            checked.append(band_data)
    if len(checked) != len(cast("list[Any]", bands)):
        return None
    edges_ok = (
        checked[0]["low"] == 0
        and checked[-1]["high"] == 100
        and all(
            before["high"] == after["low"] and before["low"] < before["high"]
            for before, after in zip(checked, [*checked[1:], {"low": 100}], strict=True)
        )
    )
    if not edges_ok:
        problems.append(
            "forecast.bands must cover 0-100 in order, each starting where the "
            "one before ends."
        )
        return None
    return checked


def _check_ensemble(
    ensemble: Any,
    n_bands: int | None,
    actor_names: list[str] | None,
    problems: list[str],
) -> None:
    if not isinstance(ensemble, dict):
        problems.append(f"ensemble must be a mapping, got {_type_label(ensemble)}.")
        return
    data = cast("dict[str, Any]", ensemble)
    draws = data.get("draws")
    if not isinstance(draws, int) or isinstance(draws, bool) or draws < 1:
        problems.append("ensemble.draws must be a whole number of at least 1.")
        draws = None
    seed = data.get("seed")
    if not isinstance(seed, int) or isinstance(seed, bool) or seed < 0:
        problems.append("ensemble.seed must be a whole number of at least 0.")
    q_range = data.get("q_range")
    if not _is_number_list(q_range) or len(cast("list[Any]", q_range)) != 2:
        problems.append("ensemble.q_range must be [low, high].")
    ranges = data.get("ranges")
    if not isinstance(ranges, dict):
        problems.append("ensemble.ranges must map each actor to its ranges.")
    else:
        range_map = cast("dict[str, Any]", ranges)
        if actor_names is not None and set(range_map) != set(actor_names):
            problems.append("ensemble.ranges must have one entry per actor.")
        for name, actor_ranges in range_map.items():
            if not isinstance(actor_ranges, dict) or not all(
                _is_number_list(cast("dict[str, Any]", actor_ranges).get(field))
                and len(cast("dict[str, Any]", actor_ranges)[field]) == 2
                for field in ("position", "capability", "salience")
            ):
                problems.append(
                    f"ensemble.ranges[{name!r}] must give position, capability "
                    "and salience as [low, high]."
                )
    outcomes = data.get("outcomes")
    if not isinstance(outcomes, dict):
        problems.append("ensemble.outcomes must be a mapping.")
    else:
        outcome_map = cast("dict[str, Any]", outcomes)
        for field in (
            "q",
            "median",
            "median_min",
            "median_max",
            "strict_median",
            "strict_min",
            "strict_max",
        ):
            values = outcome_map.get(field)
            if not _is_number_list(values) or (
                draws is not None and len(cast("list[Any]", values)) != draws
            ):
                problems.append(
                    f"ensemble.outcomes.{field} must list one number per draw."
                )
        for field in ("settled", "strict_settled"):
            values = outcome_map.get(field)
            if (
                not isinstance(values, list)
                or not all(
                    isinstance(value, bool) for value in cast("list[Any]", values)
                )
                or (draws is not None and len(cast("list[Any]", values)) != draws)
            ):
                problems.append(
                    f"ensemble.outcomes.{field} must list true or false per draw."
                )
        # The benchmarks' per-draw values arrived in 0.10.0; older files
        # leave them out and still render.
        for field in ("start_median", "weighted_mean"):
            values = outcome_map.get(field)
            if values is not None and (
                not _is_number_list(values)
                or (draws is not None and len(cast("list[Any]", values)) != draws)
            ):
                problems.append(
                    f"ensemble.outcomes.{field} must list one number per draw."
                )
    benchmark_shares = data.get("benchmark_shares")
    if benchmark_shares is not None:
        if not isinstance(benchmark_shares, dict):
            problems.append(
                "ensemble.benchmark_shares must map starting_median and "
                "weighted_mean to their shares."
            )
        else:
            for key, _ in BENCHMARKS:
                item = cast("dict[str, Any]", benchmark_shares).get(key)
                if not _is_number_list(item) or (
                    n_bands is not None and len(cast("list[Any]", item)) != n_bands
                ):
                    problems.append(
                        f"ensemble.benchmark_shares.{key} must be one share per band."
                    )
    for field, kind in (("band_shares", "list"), ("between_bands", "number")):
        value = data.get(field)
        if not isinstance(value, dict):
            problems.append(f"ensemble.{field} must map engine and strict to values.")
            continue
        for reading in ("engine", "strict"):
            item = cast("dict[str, Any]", value).get(reading)
            ok = (
                _is_number_list(item)
                and (n_bands is None or len(cast("list[Any]", item)) == n_bands)
                if kind == "list"
                else _is_number(item)
            )
            if not ok:
                detail = "one share per band" if kind == "list" else "a share"
                problems.append(f"ensemble.{field}.{reading} must be {detail}.")
    if not isinstance(data.get("readings_agree"), bool):
        problems.append("ensemble.readings_agree must be true or false.")
    counts = data.get("warning_counts")
    if not isinstance(counts, dict) or not all(
        isinstance(count, int) for count in cast("dict[str, Any]", counts).values()
    ):
        problems.append("ensemble.warning_counts must map warning codes to counts.")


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


def unknown_content_keys(content: dict[str, Any]) -> list[str]:
    """Name content keys the renderer ignores, with the likely intended key.

    Validation catches a misspelled required key because the real one is
    then missing. A misspelled optional key is otherwise dropped in
    silence: ``scenario_caveat`` for ``scenario_caveats`` removes every
    scenario caveat from the page and still exits 0.
    """
    sections = list(CONTENT_REQUIRED_FIELDS)
    found = [
        f"unknown top-level key {key!r} is ignored{_close_match_hint(key, sections)}."
        for key in content
        if key not in CONTENT_REQUIRED_FIELDS
    ]
    for name in sections:
        section = content.get(name)
        if not isinstance(section, dict):
            continue
        known = [
            *CONTENT_REQUIRED_FIELDS[name],
            *CONTENT_OPTIONAL_FIELDS.get(name, {}),
            *(SCENARIO_TEXT_MAPS if name == "scenarios_section" else ()),
        ]
        found.extend(
            f"unknown key {key!r} in {name} is ignored"
            f"{_close_match_hint(str(key), known)}."
            for key in cast("dict[Any, Any]", section)
            if key not in known
        )
    return found


def content_warnings(model: dict[str, Any], content: dict[str, Any]) -> list[str]:
    """Return non-fatal problems in validated content.

    Unknown keys come first (see ``unknown_content_keys``). Prose is
    written by hand, so it also goes stale if the model is re-run after it
    was drafted. Only the machine-readable band can be checked: a stated
    range that excludes the model's own final median is almost always
    stale or mistyped. Scenario medians outside the band are expected, so
    they are not flagged.
    """
    found = unknown_content_keys(content)
    prediction = content["prediction"]
    low = float(prediction["range_low"])
    high = float(prediction["range_high"])
    final_median = float(model["median_positions"][-1])
    if not low - 1e-9 <= final_median <= high + 1e-9:
        found.append(
            f"prediction range {low:g}-{high:g} excludes the model's final "
            f"median ({final_median:g}). If the model was re-run after the prose "
            "was written, re-check every number the prose quotes."
        )
    return found


#: SKILL.md Step 7: a range leaves out too much when this share of either
#: reading's runs land outside it ...
RANGE_OUTSIDE_LIMIT = 0.2
#: ... and a confidence this many points above the anchor needs a reason.
CONFIDENCE_ABOVE_ANCHOR_LIMIT = 10


def range_warnings(model: dict[str, Any], content: dict[str, Any]) -> list[str]:
    """Return SKILL.md Step 7's checks of the range and confidence that fail.

    The range is checked against the ensemble: a fifth or more of either
    reading's runs landing outside it (settling there, or never settling but
    staying there) must be explained in ``range_label``.
    The confidence is checked against its anchor, the midpoint of the two
    readings' shares of runs inside the range (the page prints both shares):
    more than 10 points above it must be explained in ``confidence_note``.
    The prose can't be read here, so these never block. The counts match
    ``run_model.py --check-range``.
    """
    prediction = content["prediction"]
    low = float(prediction["range_low"])
    high = float(prediction["range_high"])
    found = []
    places_by_reading = _draw_places(model, low, high)
    for reading, places in places_by_reading.items():
        outside = (places.count("below") + places.count("above")) / len(places)
        if outside >= RANGE_OUTSIDE_LIMIT - 1e-9:
            found.append(
                f"{_percent(outside)} of the {reading} reading's runs land outside "
                f"the range {low:g}-{high:g}: widen it, or say in "
                "prediction.range_label why they are left out (SKILL.md Step 7)."
            )
    # From the counts, as run_model.range_check() computes it, not from two
    # shares already rounded.
    inside = sum(places.count("inside") for places in places_by_reading.values())
    runs = sum(len(places) for places in places_by_reading.values())
    anchor = round(inside / runs, 4) * 100
    confidence = float(prediction["confidence_pct"])
    if confidence > anchor + CONFIDENCE_ABOVE_ANCHOR_LIMIT + 1e-9:
        found.append(
            f"confidence_pct {confidence:g} is {confidence - anchor:.0f} points above "
            f"the model's anchor ({anchor:.1f}%, the midpoint of the two readings' "
            f"shares of runs inside {low:g}-{high:g}): prediction.confidence_note "
            "must name what the model can't see that makes the range likelier "
            "(SKILL.md Step 7)."
        )
    return found


#: Where actor colors are drawn: the page's dark background (the template's
#: --bg-deep) and, in print, white paper. A dot or bar must stand out from
#: both at 3:1 (WCAG 1.4.11, non-text contrast).
ACTOR_COLOR_SURFACES = (("the page", "#08090d"), ("paper", "#ffffff"))
ACTOR_COLOR_MIN_CONTRAST = 3.0
#: A suggested color aims higher. Each dot wears a glow of its own color,
#: which lightens the page just around it: measured in the browser, a dot
#: at 3.2:1 on the bare page stands out about 3.1:1 from its glow, and the
#: noise texture and hex rounding take a little more.
ACTOR_COLOR_SUGGESTED_CONTRAST = 3.5


def _to_linear(channel: float) -> float:
    return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4


def _to_srgb(value: float) -> float:
    return 12.92 * value if value <= 0.0031308 else 1.055 * value ** (1 / 2.4) - 0.055


def _hex_linear(color: str) -> tuple[float, float, float]:
    red, green, blue = (_to_linear(int(color[i : i + 2], 16) / 255) for i in (1, 3, 5))
    return red, green, blue


def contrast_ratio(first: str, second: str) -> float:
    """The WCAG contrast ratio of two ``#rrggbb`` colors."""

    def luminance(color: str) -> float:
        red, green, blue = _hex_linear(color)
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    lighter, darker = sorted((luminance(first), luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def _oklab(color: str) -> tuple[float, float, float]:
    red, green, blue = _hex_linear(color)
    long_ = (0.4122214708 * red + 0.5363325363 * green + 0.0514459929 * blue) ** (1 / 3)
    mid = (0.2119034982 * red + 0.6806995451 * green + 0.1073969566 * blue) ** (1 / 3)
    short = (0.0883024619 * red + 0.2817188376 * green + 0.6299787005 * blue) ** (1 / 3)
    return (
        0.2104542553 * long_ + 0.7936177850 * mid - 0.0040720468 * short,
        1.9779984951 * long_ - 2.4285922050 * mid + 0.4505937099 * short,
        0.0259040371 * long_ + 0.7827717662 * mid - 0.8086757660 * short,
    )


def _from_oklab(lightness: float, a: float, b: float) -> str | None:
    """The ``#rrggbb`` color at an OKLab point, or None outside sRGB."""
    long_ = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
    mid = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
    short = (lightness - 0.0894841775 * a - 1.2914855480 * b) ** 3
    linear = (
        4.0767416621 * long_ - 3.3077115913 * mid + 0.2309699292 * short,
        -1.2684380046 * long_ + 2.6097574011 * mid - 0.3413193965 * short,
        -0.0041960863 * long_ - 0.7034186147 * mid + 1.7076147010 * short,
    )
    if any(not -1e-6 <= value <= 1 + 1e-6 for value in linear):
        return None
    channels = (round(255 * _to_srgb(min(max(value, 0.0), 1.0))) for value in linear)
    return "#" + "".join(f"{channel:02x}" for channel in channels)


def _reads_everywhere(color: str, minimum: float) -> bool:
    return all(
        contrast_ratio(color, surface) >= minimum for _, surface in ACTOR_COLOR_SURFACES
    )


def suggest_actor_color(color: str) -> str | None:
    """Return a color of the same hue that reads on the page and on paper.

    None if ``color`` already reaches ``ACTOR_COLOR_MIN_CONTRAST`` on both.
    Otherwise the OKLab lightness moves toward the passing range (up for a
    color too dark for the page, down for one too light for paper) until the
    color reaches ``ACTOR_COLOR_SUGGESTED_CONTRAST`` on both, giving up
    chroma only where the hue has no such color inside sRGB.
    """
    if _reads_everywhere(color, ACTOR_COLOR_MIN_CONTRAST):
        return None
    lightness, a, b = _oklab(color)
    page = ACTOR_COLOR_SURFACES[0][1]
    step = 0.002 if contrast_ratio(color, page) < ACTOR_COLOR_MIN_CONTRAST else -0.002
    for chroma in (1.0, 0.8, 0.6, 0.4, 0.2, 0.0):
        candidate_lightness = lightness
        while 0.0 <= candidate_lightness + step <= 1.0:
            candidate_lightness += step
            candidate = _from_oklab(candidate_lightness, a * chroma, b * chroma)
            if candidate and _reads_everywhere(
                candidate, ACTOR_COLOR_SUGGESTED_CONTRAST
            ):
                return candidate
    # Unreachable: at zero chroma the lightness walk always crosses a gray
    # that passes on both surfaces.
    return "#7a7a7a"


def actor_color_notes(model: dict[str, Any]) -> list[str]:
    """Return a note for each actor color that a reader may not see.

    Actor colors are the analyst's to choose, and each one is drawn as a dot
    and a bar on the dark page and on white paper. A note names the actor,
    where its color falls short, and a same-hue color that doesn't. Colors
    are left out of the model's fingerprint, so changing one changes no
    number. Notes never block and never appear on the page.
    """
    found = []
    for actor in model["actors"]:
        color = str(actor["color"])
        suggestion = suggest_actor_color(color)
        if suggestion is None:
            continue
        short = ", ".join(
            f"{contrast_ratio(color, surface):.1f}:1 on {where}"
            for where, surface in ACTOR_COLOR_SURFACES
            if contrast_ratio(color, surface) < ACTOR_COLOR_MIN_CONTRAST
        )
        found.append(
            f"actor {actor['name']!r} has the color {color}, {short}, under the "
            f"{ACTOR_COLOR_MIN_CONTRAST:g}:1 a dot or bar needs to be seen. "
            f"{suggestion} keeps its hue and reads on the page and on paper: set it "
            "as the actor's "
            "color in the spec and re-run, or change it in model.json (colors are not "
            "part of the model's fingerprint)."
        )
    return found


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
            "cautions": reader_cautions(sdata),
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


def build_actor_table(model: dict[str, Any]) -> list[dict[str, Any]]:
    """Actors by starting position, with their share of effective power.

    The page's actor table: the text alternative to the hover tooltips,
    readable by keyboard, screen reader, without JavaScript and in print.
    """
    actors = build_actors_for_template(model)
    total = sum(a["cap"] * a["sal"] for a in actors)
    rows = [
        {**a, "share": a["cap"] * a["sal"] / total * 100.0 if total else 0.0}
        for a in actors
    ]
    return sorted(rows, key=lambda a: a["pos"])


# Reader labels for a Q neighbor whose median says little about robustness.
Q_FLAG_LABELS = {
    "NO_DISAGREEMENT": "no disagreement",
    "POST_CONVERGENCE_OSCILLATION": "positions oscillate after settling",
}


#: The Q-row caution codes the page flags, and so the only ones
#: ``collect_cautions()`` prints for a Q neighbor.
Q_ROW_PRINTED_CAUTIONS = frozenset({"UNSTABLE_MEDIAN"})


def q_row_flags(row: dict[str, Any]) -> list[str]:
    """Why a Q neighbor's median is not a usable robustness check, if it isn't.

    A neighbor is flagged when its run is degenerate or its median does not
    settle. Its other cautions (a knife edge, the tie rule) apply to the
    baseline as well and are shown there, so they are not repeated here.
    """
    codes: list[str] = [
        str(warning).split(":", 1)[0] for warning in row["degeneracy_warnings"]
    ]
    flags = [Q_FLAG_LABELS.get(code, code) for code in codes]
    if not row["median_stability"]["stable"]:
        flags.append("the median doesn't settle")
    return flags


def build_q_table(model: dict[str, Any]) -> list[dict[str, Any]]:
    """The Q sweep plus the baseline, by Q: the Q chart's data table."""
    rows: list[dict[str, Any]] = [
        {
            "q": row["q"],
            "median": row["final_median_position"],
            "mean": row.get("final_weighted_mean"),
            "convergence_round": row.get("convergence_round"),
            "baseline": False,
            "flags": q_row_flags(row),
        }
        for row in model.get("q_sensitivity") or []
    ]
    rows.append(
        {
            "q": float(model["run_config"]["status_quo_probability"]),
            "median": model["median_positions"][-1],
            "mean": model["weighted_means"][-1],
            "convergence_round": model["convergence_round"],
            "baseline": True,
            "flags": [],
        }
    )
    return sorted(rows, key=lambda row: row["q"])


def _labeled_run_messages(model_data: dict[str, Any], field: str) -> list[str]:
    """Collect one per-run message list, each line labeled with its run.

    The baseline is read once, from the top level, and labeled
    ``[baseline]``; its copy under ``scenarios["baseline"]`` is skipped.
    Each other scenario is labeled by its key.
    """
    found = [f"[{BASELINE_KEY}] {message}" for message in model_data[field]]
    for key, scenario in model_data["scenarios"].items():
        if key != BASELINE_KEY:
            found.extend(f"[{key}] {message}" for message in scenario[field])
    return found


def check_degeneracy(model_data: dict[str, Any]) -> list[str]:
    """Return the engine's degeneracy warnings for every run, labeled.

    The engine is the only detector. ``export_model()`` writes each run's
    NO_DISAGREEMENT and POST_CONVERGENCE_OSCILLATION warnings to
    ``degeneracy_warnings``, and ``validate_model()`` requires
    the field, so this only gathers them; it never re-derives a check.
    Call it on a model that passed ``validate_model()``.
    """
    return _labeled_run_messages(model_data, "degeneracy_warnings")


def collect_cautions(model_data: dict[str, Any]) -> list[str]:
    """Return the engine's non-blocking cautions for every run, labeled.

    TOTAL_CONVERGENCE, LOW_POLARIZATION, UNSTABLE_MEDIAN,
    KNIFE_EDGE_MEDIAN and TIE_RULE_SENSITIVE say how far to trust a median;
    they never stop a render. Q-sweep rows follow, labeled ``[Q=0.30]``,
    with exactly what the page flags for them (``q_row_flags()``): a
    degeneracy warning or an unsettled median, either of which means that
    neighbor doesn't test robustness and should not set an end of the
    range. The sweep is not the forecast, so even a degenerate neighbor is
    only a caution. A neighbor's knife-edge and tie-rule cautions are left
    out, as on the page: the baseline's own checks cover them, and every
    printed line is one the prose has to address. They stay in
    ``model.json``. Call it on a model that passed ``validate_model()``.
    """
    found = _labeled_run_messages(model_data, "cautions")
    for row in model_data.get("q_sensitivity") or []:
        label = f"[Q={row['q']:.2f}]"
        unsettled = [
            caution
            for caution in row["cautions"]
            if caution.split(":", 1)[0] in Q_ROW_PRINTED_CAUTIONS
        ]
        found.extend(
            f"{label} {message}"
            for message in [*row["degeneracy_warnings"], *unsettled]
        )
    return found


def reader_cautions(run: dict[str, Any]) -> list[dict[str, str]]:
    """Describe one run's cautions for readers of the page.

    The engine's caution strings are addressed to the analyst ("report the
    range"). These notes say the same thing to a reader, built from the
    structured fields the engine tested, so the page shows a caution
    exactly when the engine raised one. The two convergence cautions have
    no structured field of their own, so they are read from the engine's
    caution codes.
    """
    notes: list[dict[str, str]] = []
    codes = {caution.split(":", 1)[0] for caution in run["cautions"]}
    position = run["median_pivot"]["position"]
    if "TOTAL_CONVERGENCE" in codes:
        notes.append(
            {
                "label": "Total convergence",
                "text": (
                    f"Every actor ends at {position:.1f}. That can be a real "
                    "consensus, or a bloc that met no opposition in the model "
                    "because an actor who would resist is missing; the model "
                    "can't tell which, so the analysis has to."
                ),
            }
        )
    if "LOW_POLARIZATION" in codes:
        notes.append(
            {
                "label": "Near agreement",
                "text": (
                    "The actors end close to agreement (polarization "
                    f"{run['polarization_index']:.3f}). That can be a real "
                    "convergence, or a sign that an actor with leverage on "
                    "another side is missing; the model can't tell which, so "
                    "the analysis has to."
                ),
            }
        )
    stability = run["median_stability"]
    if not stability["stable"]:
        extra = stability["extra_rounds"]
        notes.append(
            {
                "label": "Unstable median",
                "text": (
                    f"Running the model {extra} more round"
                    f"{'' if extra == 1 else 's'} "
                    f"moves the median between {stability['min']:.1f} and "
                    f"{stability['max']:.1f}. The result depends on when the "
                    "simulation stops, so read it as that range rather than a "
                    "single point."
                ),
            }
        )
    pivot = run["median_pivot"]
    flips = pivot["flips"]
    if flips:
        # Flips are static checks, so the note names the changes that tip
        # the median but never claims where a re-run would settle. It says
        # which median they move: a change that moves only the starting
        # median doesn't tip the final one (end_median is rounded to 3
        # places, hence the tolerance).
        final_flips = [
            flip
            for flip in flips
            if not math.isclose(flip["end_median"], pivot["position"], abs_tol=1e-3)
        ]
        shown = final_flips or flips
        examples = [
            f"{flip['actor']}'s {flip['parameter']} at {flip['value']:g}"
            + ("" if final_flips else f" (to {flip['start_median']:g})")
            for flip in shown[:3]
        ]
        more = len(shown) - len(examples)
        listed = "; ".join(examples) + (f"; and {more} more" if more else "")
        actor_count = len({flip["actor"] for flip in shown})
        whose = "one actor" if actor_count == 1 else f"one of {actor_count} actors"
        settles = (
            "Where the outcome then settles takes a new run of the model, so "
            "read the result as a threshold, not a stable point."
        )
        if final_flips:
            text = (
                f"The median of {pivot['position']:.1f} is "
                f"{pivot['slack_share']:.2%} of total effective power away "
                f"from moving, and a {pivot['step']:g}-point change to the "
                f"capability or salience of {whose} tips it ({listed}). "
                f"{settles}"
            )
        else:
            text = (
                f"No {pivot['step']:g}-point change to one actor's capability "
                f"or salience moves the median of the final positions, "
                f"{pivot['position']:.1f}, but a change to {whose} moves the "
                f"median of the starting positions ({listed}), so the "
                f"bargaining would start from a different place. {settles}"
            )
        notes.append({"label": "Knife-edge median", "text": text})
    tie = run["tie_rule_check"]
    if tie["sensitive"]:
        # An unsettled strict run has no single answer to quote.
        if tie["strict_stable"]:
            other = f"the other gives {tie['strict_final_median']:.1f}"
        else:
            other = (
                "under the other the median doesn't settle, moving between "
                f"{tie['strict_min']:.1f} and {tie['strict_max']:.1f}"
            )
        notes.append(
            {
                "label": "Depends on a modeling choice",
                "text": (
                    "The paper this model follows leaves one case open: how an "
                    "actor values leaving alone a rival who already holds the "
                    "median position. This page uses one reading, which gives "
                    f"{position:.1f}; {other}. Nothing published settles which "
                    "is right, so read the outcome as spanning both readings."
                ),
            }
        )
    return notes


READINGS = ("engine", "strict")
# The two forecasts that skip the bargaining rounds, by their key in
# ``ensemble.benchmark_shares`` and their name on the page.
BENCHMARKS = (
    ("starting_median", "Starting median"),
    ("weighted_mean", "Weighted mean"),
)
# The record's own format version, separate from the skill's: bump it when a
# field changes meaning, so a scoring script can tell records apart. Format 2
# added the benchmarks.
RECORD_FORMAT = 2
# When more than this share of runs moves between bands under every reading
# the page shows, the bargaining rounds give no answer, and the page leads
# with the starting median instead (SKILL.md Step 7 uses the same rule).
UNSETTLED_LEAD_SHARE = 0.5


def _band_index(value: float, bands: list[dict[str, Any]]) -> int:
    """The band holding ``value``; mirrors ``bdm_engine.band_index``.

    A band's low edge is inside it and its high edge in the next band; the
    last band includes its high edge.
    """
    for index, band in enumerate(bands[:-1]):
        if value < band["high"]:
            return index
    return len(bands) - 1


def _percent(share: float) -> str:
    """A share as a whole percentage that never rounds to 0% or 100% wrongly."""
    # Six places first, so a share such as 0.575 (57.49999... in binary)
    # rounds half up as written.
    percent = round(share * 100, 6)
    if 0 < percent < 1:
        return "<1%"
    if 99 < percent < 100:
        return ">99%"
    return f"{math.floor(percent + 0.5)}%"


def _date_text(iso_date: str) -> str:
    day = date.fromisoformat(iso_date)
    return f"{day.day} {day.strftime('%B')} {day.year}"


def _draw_places(
    model: dict[str, Any], low: float, high: float
) -> dict[str, list[str]]:
    """Where each draw lands against ``[low, high]``, per reading.

    ``inside``, ``below`` or ``above``: a settled draw by its final median,
    one that doesn't settle by its whole span through the extra rounds.
    ``crossing``: a draw that doesn't settle and whose span crosses an end
    of the range, so the model can't place it. ``run_model.py
    --check-range`` counts the same way.
    """
    outcomes = model["ensemble"]["outcomes"]
    places: dict[str, list[str]] = {}
    for reading, prefix, span in (
        ("engine", "", "median"),
        ("strict", "strict_", "strict"),
    ):
        found = []
        for median, settled, span_low, span_high in zip(
            outcomes[f"{prefix}median"],
            outcomes[f"{prefix}settled"],
            outcomes[f"{span}_min"],
            outcomes[f"{span}_max"],
            strict=True,
        ):
            lowest, highest = (median, median) if settled else (span_low, span_high)
            if highest < low:
                found.append("below")
            elif lowest > high:
                found.append("above")
            elif low <= lowest and highest <= high:
                found.append("inside")
            else:
                found.append("crossing")
        places[reading] = found
    return places


def share_in_range(model: dict[str, Any], low: float, high: float) -> dict[str, float]:
    """Each reading's share of draws that land within ``[low, high]``.

    A draw lands there when its median settles inside the range, or when it
    doesn't settle but its whole span through the extra rounds stays inside.
    """
    return {
        reading: round(found.count("inside") / len(found), 4)
        for reading, found in _draw_places(model, low, high).items()
    }


def _point_shown(point: float, bands: list[dict[str, Any]]) -> float:
    """The point forecast rounded for display, without leaving its band.

    One decimal is enough unless rounding would carry the value onto or
    past a band edge (34.96 shows as 35, which is in the next band); then
    as many decimals as keep it where it is, up to three.
    """
    index = _band_index(point, bands)
    for places in (1, 2, 3):
        shown = round(point, places)
        if _band_index(shown, bands) == index:
            return shown
    return point


def _benchmark_points(model: dict[str, Any]) -> dict[str, float]:
    """The baseline's two benchmarks: its round-0 median and weighted mean."""
    return {
        "starting_median": model["median_positions"][0],
        "weighted_mean": model["weighted_means"][0],
    }


def rounds_unsettled(ensemble: dict[str, Any]) -> bool:
    """Whether most runs move between bands under every reading shown.

    Then the bargaining rounds give no answer, and the page and the record
    lead with the starting median. The page shows the strict reading only
    when the readings differ.
    """
    shown = ("engine",) if ensemble["readings_agree"] else READINGS
    return all(
        ensemble["between_bands"][reading] > UNSETTLED_LEAD_SHARE for reading in shown
    )


def build_band_view(model: dict[str, Any], content: dict[str, Any]) -> dict[str, Any]:
    """What the page's band chart, hero and forecast box show."""
    forecast = model["forecast"]
    ensemble = model["ensemble"]
    bands = forecast["bands"]
    shares = ensemble["band_shares"]
    # Files from before 0.10.0 have no benchmark shares; the page then
    # gives the benchmarks' points without the table.
    benchmark_shares = ensemble.get("benchmark_shares")
    point = model["median_positions"][-1]
    point_index = _band_index(point, bands)
    benchmark_points = _benchmark_points(model)
    start = benchmark_points["starting_median"]
    start_index = _band_index(start, bands)
    unsettled_lead = rounds_unsettled(ensemble)
    # The chart marks the forecast the page leads with: the point forecast,
    # or the starting median when most runs never settle.
    badge_index, badge = (
        (start_index, f"Starting median {_point_shown(start, bands):g}")
        if unsettled_lead
        else (point_index, f"Point forecast {_point_shown(point, bands):g}")
    )
    rows = [
        {
            "low": band["low"],
            "high": band["high"],
            "label": band["label"],
            "description": band["description"],
            "is_point": index == point_index,
            "badge": badge if index == badge_index else None,
            "shares": {
                reading: {
                    "text": _percent(shares[reading][index]),
                    "width": round(shares[reading][index] * 100, 2),
                }
                for reading in READINGS
            },
            "benchmark_shares": (
                {key: _percent(benchmark_shares[key][index]) for key, _ in BENCHMARKS}
                if benchmark_shares is not None
                else None
            ),
        }
        for index, band in enumerate(bands)
    ]
    benchmarks = [
        {
            "key": key,
            "name": name,
            "point": _point_shown(benchmark_points[key], bands),
            "label": bands[_band_index(benchmark_points[key], bands)]["label"],
        }
        for key, name in BENCHMARKS
    ]
    unsettled = ensemble["between_bands"]
    prediction = content["prediction"]
    in_range = share_in_range(model, prediction["range_low"], prediction["range_high"])
    return {
        "rows": rows,
        "readings_agree": ensemble["readings_agree"],
        "unsettled": {
            reading: {
                "text": _percent(unsettled[reading]),
                "width": round(unsettled[reading] * 100, 2),
            }
            for reading in READINGS
        },
        "any_unsettled": any(unsettled[reading] > 0 for reading in READINGS),
        "point": _point_shown(point, bands),
        "point_label": bands[point_index]["label"],
        "point_share": {
            reading: _percent(shares[reading][point_index]) for reading in READINGS
        },
        "in_range": {reading: _percent(in_range[reading]) for reading in READINGS},
        # The readings can agree on every band and still differ on a range
        # narrower than a band (both settle in 35-65, at 50 and at 60), so
        # the range line asks about the range, not the bands.
        "in_range_agree": in_range["engine"] == in_range["strict"],
        "benchmarks": benchmarks,
        "has_benchmark_shares": benchmark_shares is not None,
        # The rounds carry the point forecast out of the band the starting
        # median lies in: the part of the result the one backtest so far
        # found least reliable.
        "rounds_left_start_band": point_index != start_index,
        # Most runs never settle: the page leads with the starting median,
        # with its share of the runs when the file has benchmark shares.
        "rounds_unsettled": unsettled_lead,
        "start_share": (
            _percent(benchmark_shares["starting_median"][start_index])
            if benchmark_shares is not None
            else None
        ),
        "draws": ensemble["draws"],
        "seed": ensemble["seed"],
        "q_range": ensemble["q_range"],
        "warning_counts": ensemble["warning_counts"],
        "resolution_date": forecast["resolution_date"],
        "resolution_date_text": _date_text(forecast["resolution_date"]),
        "fingerprint": model["input_fingerprint"],
    }


def build_forecast_record(
    model: dict[str, Any], content: dict[str, Any], skill_version: str
) -> dict[str, Any]:
    """The forecast as a record to keep and score on the resolution date.

    It holds what scoring needs and nothing else: the question, the date,
    the bands and what each looks like, the model's share for each band
    under each tie reading and each benchmark's share beside it, the
    benchmarks' own points, which forecast the report led with, the
    analyst's range and confidence, and what identifies the run.
    ``outcome`` is left for the user to fill in. A model file from before
    0.10.0 has no benchmark shares, so each band's ``benchmark_share`` is
    then null.
    """
    forecast = model["forecast"]
    ensemble = model["ensemble"]
    bands = forecast["bands"]
    shares = ensemble["band_shares"]
    benchmark_shares = ensemble.get("benchmark_shares")
    prediction = content["prediction"]
    point = model["median_positions"][-1]
    benchmark_points = _benchmark_points(model)
    unsettled = rounds_unsettled(ensemble)
    return {
        "record_format": RECORD_FORMAT,
        "title": content["metadata"]["title"],
        "question": content["framework"]["master_question"],
        "resolution_date": forecast["resolution_date"],
        "report_leads_with": "starting_median" if unsettled else "model",
        "bands": [
            {
                "low": band["low"],
                "high": band["high"],
                "label": band["label"],
                "description": band["description"],
                "model_share": {
                    reading: shares[reading][index] for reading in READINGS
                },
                "benchmark_share": (
                    {key: benchmark_shares[key][index] for key, _ in BENCHMARKS}
                    if benchmark_shares is not None
                    else None
                ),
            }
            for index, band in enumerate(bands)
        ],
        "benchmarks": {
            key: {
                "point": benchmark_points[key],
                "band": bands[_band_index(benchmark_points[key], bands)]["label"],
            }
            for key, _ in BENCHMARKS
        },
        "model": {
            "between_bands": dict(ensemble["between_bands"]),
            "readings_agree": ensemble["readings_agree"],
            "point_forecast": point,
            "point_forecast_band": bands[_band_index(point, bands)]["label"],
            "status_quo_probability": model["run_config"]["status_quo_probability"],
            "q_range": ensemble["q_range"],
            "draws": ensemble["draws"],
            "seed": ensemble["seed"],
        },
        "analyst": {
            "range": prediction["range"],
            "range_low": prediction["range_low"],
            "range_high": prediction["range_high"],
            "confidence_pct": prediction["confidence_pct"],
            "model_share_in_range": share_in_range(
                model, prediction["range_low"], prediction["range_high"]
            ),
        },
        "provenance": {
            "skill_version": skill_version,
            "engine_version": model.get("engine_version", "unknown"),
            "model_generated_at": model.get("generated_at"),
            "input_fingerprint": model["input_fingerprint"],
            "rendered_at": datetime.now(UTC).isoformat(timespec="seconds"),
        },
        "outcome": {"observed_on": None, "band": None, "position": None, "notes": ""},
        "how_to_score": (
            "On the resolution date, set outcome.band to the label of the band "
            "that describes what happened (and outcome.position if you can "
            "place it). The analyst's call is right if the outcome lies in "
            "range_low-range_high. For the model, a reading's Brier score is "
            "the sum over bands of (model_share - 1)^2 for the band that "
            "happened and model_share^2 for the others, plus between_bands^2: "
            "0 is perfect, 2 is the worst. Score each benchmark the same way "
            "from its benchmark_share (a benchmark always lands in a band, so "
            "it has no between_bands). The benchmarks forecast from the same "
            "inputs without the bargaining rounds: the starting median and "
            "the capability-and-salience weighted mean of the starting "
            "positions (benchmarks gives each one's point and band). Compare "
            "the model with them and with a forecast that gives every band "
            "the same share; where the model scores worse than the starting "
            "median, the rounds didn't help on this question. "
            "report_leads_with says which the report put first: the starting "
            "median when more than half the model's runs moved between bands, "
            "otherwise the model. With outcome.position, compare how far each "
            "point forecast was from it too."
        ),
    }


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
    record: dict[str, Any] | None = None,
) -> str:
    """Render inputs that already passed ``validate_model()`` and
    ``validate_content(content, model)``; return the HTML string.

    The page offers ``record`` (``build_forecast_record()`` by default) as
    a download, so ``main()`` passes the record it also writes to disk.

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
    # Non-empty only when main() was told --allow-degenerate, or when a
    # caller renders without the gate; the page then says so in a banner.
    degeneracy_warnings = check_degeneracy(model)

    citation_lines = [
        content["metadata"]["title"],
        content["metadata"]["attribution"],
        f"predictioneers-game v{skill_version} | {METHODOLOGY_LABEL}",
        (
            f"Q = {q_value:.2f} | {n_actors} actors | "
            f"{n_rounds} rounds | {n_scenarios} scenarios"
        ),
        (
            f"Ensemble: {model['ensemble']['draws']} runs, seed "
            f"{model['ensemble']['seed']} | inputs {model['input_fingerprint'][:12]}"
        ),
        f"Run: {generated_at}",
    ]
    if degeneracy_warnings:
        citation_lines.append(DEGENERATE_CITATION_LINE)
    citation_text = "\n".join(citation_lines)

    model_b64 = base64.b64encode(
        json.dumps(model, separators=(",", ":")).encode("utf-8")
    ).decode("ascii")
    if record is None:
        record = build_forecast_record(model, content, skill_version)
    record_b64 = base64.b64encode(json.dumps(record, indent=2).encode("utf-8")).decode(
        "ascii"
    )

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
        "degeneracy_warnings": degeneracy_warnings,
        "model_cautions": reader_cautions(model),
        "median_stability": model["median_stability"],
        "band_view": build_band_view(model, content),
        "q_sensitivity": model.get("q_sensitivity") or [],
        "q_table": build_q_table(model),
        "actor_table": build_actor_table(model),
        "initial_mean": model["weighted_means"][0],
        "initial_median": model["median_positions"][0],
        "final_median": model["median_positions"][-1],
        "actors_json": _script_json(build_actors_for_template(model)),
        "position_history_json": _script_json(model["position_history"]),
        "median_positions_json": _script_json(model["median_positions"]),
        "scenarios_json": _script_json(build_scenarios_for_template(model, content)),
        "q_sensitivity_json": _script_json(model.get("q_sensitivity") or []),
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
            "record_b64": record_b64,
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
        "--record",
        type=Path,
        default=None,
        help=(
            "Where to write the forecast record, the JSON to keep and score "
            "on the resolution date (default: forecast_record.json next to "
            "the output HTML). The page offers the same file as a download."
        ),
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
            "degeneracy warnings (NO_DISAGREEMENT, "
            "POST_CONVERGENCE_OSCILLATION). The page and "
            "its citation then say the run is degenerate. Not recommended; "
            "see the Common Gotchas in SKILL.md for what each warning means."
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
    except MissingDependencyError as e:
        print(missing_dependency_message(e.package), file=sys.stderr)
        return EXIT_MISSING_DEPENDENCY
    except (ValueError, OSError) as e:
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
                "strategic predictions; a banner on the page and a line in "
                "its citation say so.\n",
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

    # Cautions never block: they say how far to trust a median, and the
    # page shows them next to it.
    for caution_text in collect_cautions(model_data):
        print(f"CAUTION: {caution_text}", file=sys.stderr)
    for warning_text in [
        *content_warnings(model_data, content_data),
        *range_warnings(model_data, content_data),
    ]:
        print(f"WARNING: {warning_text}", file=sys.stderr)
    # Notes are about how the page looks, not the model or the prose: they
    # never block and never appear on the page.
    for note_text in actor_color_notes(model_data):
        print(f"NOTE: {note_text}", file=sys.stderr)

    try:
        record = build_forecast_record(
            model_data, content_data, _resolve_skill_version()
        )
        html = render_validated(
            model_data,
            content_data,
            template_dir=tdir,
            template_name=args.template_name,
            record=record,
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

    record_path = args.record or args.output.parent / "forecast_record.json"
    try:
        record_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    except OSError as e:
        print(
            f"ERROR: Could not write the forecast record {record_path}: {e}",
            file=sys.stderr,
        )
        return EXIT_OUTPUT_ERROR
    print(f"Wrote the forecast record {record_path}: keep it to score the forecast.")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
