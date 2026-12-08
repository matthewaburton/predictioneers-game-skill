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
import importlib.util
import json
import re
import sys
from datetime import datetime
from importlib.resources import files as resource_files
from pathlib import Path
from typing import Any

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

    Called by ``render()`` before rendering so schema drift fails fast
    with a readable error rather than as an opaque ``StrictUndefined``
    Jinja traceback later on. Also enforces ``issue_min=0.0`` /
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
    if not model["actors"]:
        raise ValueError("Model JSON contains no actors.")
    for actor in model["actors"]:
        color = actor.get("color")
        if not isinstance(color, str) or not HEX_COLOR_PATTERN.fullmatch(color):
            raise ValueError(
                f"Actor {actor.get('name')!r} color must be a 6-digit hex "
                f"string such as '#4a7fb5', got {color!r}."
            )
    if not model["weighted_means"]:
        raise ValueError("Model JSON contains no weighted_means.")
    if not model["median_positions"]:
        raise ValueError("Model JSON contains no median_positions.")
    if model["methodology"] != "scholz_2011_bdm_reconstruction":
        raise ValueError("Model JSON was not produced by the Scholz BdM engine.")
    run_config = model["run_config"]
    if "q_rationale" not in run_config:
        raise ValueError("Model JSON run_config missing required key: q_rationale.")
    issue_min = run_config.get("issue_min")
    issue_max = run_config.get("issue_max")
    if issue_min != 0.0 or issue_max != 100.0:
        raise ValueError(
            f"Renderer requires issue_min=0.0 and issue_max=100.0, "
            f"got issue_min={issue_min}, issue_max={issue_max}. "
            "The presentation template hardcodes a 0-100 spectrum "
            "(axis labels, actor dot positioning). Rebuild the model "
            "with default issue bounds to render."
        )
    if "generated_at" in model:
        generated_at = model["generated_at"]
        if not isinstance(generated_at, str):
            raise ValueError(
                f"Model JSON generated_at must be a string, "
                f"got {type(generated_at).__name__}."
            )
        try:
            datetime.fromisoformat(generated_at)
        except ValueError as exc:
            raise ValueError(
                f"Model JSON generated_at is not a valid ISO 8601 string: "
                f"{generated_at!r}"
            ) from exc


def validate_content(content: dict[str, Any]) -> None:
    """Verify ``content`` matches the schema in ``references/content-schema.md``.

    Called by ``render()`` before rendering for the same fail-fast reason
    as ``validate_model()``. When adding a required section to the
    content schema, update this function and the schema doc together.
    """
    required_top = {
        "metadata",
        "spectrum",
        "situation",
        "framework",
        "actors_section",
        "dynamics_section",
        "scenarios_section",
        "prediction",
    }
    missing = required_top - set(content.keys())
    if missing:
        raise ValueError(
            f"Content file missing required top-level keys: {sorted(missing)}"
        )

    md_required = {
        "title",
        "title_html",
        "subtitle",
        "eyebrow",
        "meta_line",
        "attribution",
    }
    md_missing = md_required - set(content["metadata"].keys())
    if md_missing:
        raise ValueError(f"metadata missing keys: {sorted(md_missing)}")

    pred_required = {
        "range",
        "range_low",
        "range_high",
        "range_label",
        "items",
        "confidence_pct",
        "confidence_note",
        "bottom_line",
        "caveats",
    }
    prediction = content["prediction"]
    pred_missing = pred_required - set(prediction.keys())
    if pred_missing:
        raise ValueError(f"prediction missing keys: {sorted(pred_missing)}")

    for key in ("range_low", "range_high"):
        value = prediction[key]
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise ValueError(
                f"prediction.{key} must be numeric (0-100), got {type(value).__name__}."
            )
        if not 0.0 <= float(value) <= 100.0:
            raise ValueError(
                f"prediction.{key}={value} is outside the [0, 100] spectrum."
            )
    if float(prediction["range_low"]) > float(prediction["range_high"]):
        raise ValueError(
            f"prediction.range_low ({prediction['range_low']}) must be "
            f"<= prediction.range_high ({prediction['range_high']})."
        )

    dynamics = content["dynamics_section"]
    key_finding_caveat = dynamics.get("key_finding_caveat")
    if key_finding_caveat is not None and not isinstance(key_finding_caveat, str):
        raise ValueError(
            f"dynamics_section.key_finding_caveat must be a string, "
            f"got {type(key_finding_caveat).__name__}."
        )

    scenario_caveats = content["scenarios_section"].get("scenario_caveats")
    if scenario_caveats is not None:
        if not isinstance(scenario_caveats, dict):
            raise ValueError(
                f"scenarios_section.scenario_caveats must be a dict, "
                f"got {type(scenario_caveats).__name__}."
            )
        for key, value in scenario_caveats.items():
            if not isinstance(key, str) or not isinstance(value, str):
                raise ValueError(
                    "scenarios_section.scenario_caveats must map string "
                    "scenario names to string caveat text."
                )


def build_scenarios_for_template(
    model: dict[str, Any], content: dict[str, Any]
) -> dict[str, dict[str, Any]]:
    """Merge scenario data from model with prose overrides from content.

    Scenario caveats are keyed by the full scenario name (matching the
    ``model["scenarios"]`` dict key), not the abbreviated ``tab_label``.
    Unknown caveat keys are silently dropped so a stale content YAML
    referencing a removed scenario does not break rendering.
    """
    scenarios: dict[str, dict[str, Any]] = {}
    tab_labels = content["scenarios_section"].get("tab_labels", {})
    description_overrides = content["scenarios_section"].get("descriptions", {})
    scenario_caveats = content["scenarios_section"].get("scenario_caveats", {}) or {}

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
    """Load inputs, validate, render the template, return the HTML string.

    The Jinja environment is configured with ``StrictUndefined`` and
    ``autoescape=False`` -- see the module docstring for the rationale.
    Content may either supply its own ``dynamics_section.round_narratives``
    list, or omit it and accept the generic fallback generated below; in
    either case the list must have exactly ``num_rounds`` entries
    (including the initial state at index 0), otherwise a ``ValueError``
    is raised.
    """
    model = load_yaml_or_json(model_path)
    content = load_yaml_or_json(content_path)

    validate_model(model)
    validate_content(content)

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

    if not args.model.exists():
        print(f"ERROR: Model file not found: {args.model}", file=sys.stderr)
        return EXIT_MISSING_MODEL
    if not args.content.exists():
        print(f"ERROR: Content file not found: {args.content}", file=sys.stderr)
        return EXIT_MISSING_CONTENT
    if not (tdir / args.template_name).exists():
        print(
            f"ERROR: Template not found: {tdir / args.template_name}",
            file=sys.stderr,
        )
        return EXIT_MISSING_TEMPLATE

    try:
        model_data = load_yaml_or_json(args.model)
    except (json.JSONDecodeError, yaml.YAMLError, ValueError) as e:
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
                "Re-run the model with consolidation guidance from "
                "SKILL.md Step 2.\n"
                "To override (not recommended), pass --allow-degenerate.\n",
                file=sys.stderr,
            )
            return EXIT_DEGENERATE

    try:
        html = render(
            args.model,
            args.content,
            template_dir=tdir,
            template_name=args.template_name,
        )
    except (ValueError, KeyError, json.JSONDecodeError, yaml.YAMLError) as e:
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
