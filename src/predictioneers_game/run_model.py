# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml>=6.0"]
# ///
"""Run a BDM model from a spec file, write model.json, and print diagnostics.

The spec holds the analyst's inputs: the resolution date and the bands the
forecast is scored on, Q with its rationale and range, the actors with
their positions, capabilities, saliences and the range around each, colors
and rationales, and the scenarios. This script builds the model, runs the
Q sensitivity sweep, the ensemble (every input drawn from its range), the
baseline and every scenario, writes ``model.json`` with
``BDMModel.export_model()``, and prints a JSON summary of the diagnostics
to stdout. It needs only the standard library; a YAML spec also needs
pyyaml. ``assets/example-spec.json`` in the skill archive is a complete
example.

Usage (skill archive; run from the working directory, not the skill's):
    python3 <skill-dir>/scripts/run_model.py spec.json -o model.json
    python3 <skill-dir>/scripts/run_model.py spec.json -o model.json --pair "A" "B"
        (adds round-1 alliance probabilities for the A-B contest; repeatable.
        It re-runs everything, so give it the same -o: the results match)
    python3 <skill-dir>/scripts/run_model.py model.json --check-range 45 65
        (reads model.json and runs nothing: the share of the runs, per tie
        reading (they should agree), inside, below and above 45-65, placed
        by the median a run settles at or, if it never settles, by its whole
        swing, and the share that swings across an end; the confidence
        anchor; and the readings with a fifth or more of their runs outside.
        SKILL.md Step 7. The summary's range_inputs.envelope_check gives the
        same for the envelope)

Usage (installed package):
    predictioneers-run spec.json -o model.json

Spec keys (keys starting with an underscore are ignored):
    resolution_date         required, YYYY-MM-DD: when the question resolves
    bands                   required list of 2-7 {low, high, label,
                            description} covering 0-100 in order, each
                            starting where the one before ends; a value on
                            an edge counts in the upper band
    status_quo_probability  required, 0-1
    q_rationale             required, non-empty text
    q_range                 required, [low, high] around Q (within 0-1)
    num_rounds              optional, default 8
    q_sensitivity_deltas    optional, default [-0.2, 0.2]: offsets added to
                            Q, each result clamped to [0, 1]; one equal to
                            Q is skipped
    ensemble                optional {draws (20-5000, default 200), seed
                            (whole number, default 1)}
    actors                  required list of {name, position, capability,
                            salience, position_range, capability_range,
                            salience_range, rationale, color (optional
                            #rrggbb)}; each range is [low, high] around the
                            value, [v, v] when you are sure of it
    scenarios               optional list of {name, description (optional),
                            changes: {actor: {position|capability|salience:
                            value}}}

CLI exit codes:
    0   model.json written and the summary on stdout (with --check-range,
        the range check on stdout)
    2   Command-line usage error from argparse
    10  Spec file (with --check-range, model.json) not found
    20  The spec is not valid, or with --check-range the model.json has no
        ensemble outcomes or LOW > HIGH; every problem is listed on stderr
    40  model.json could not be written
    60  A YAML spec without pyyaml installed (use JSON, or install it)
"""

from __future__ import annotations

import argparse
import difflib
import itertools
import json
import math
import sys
import warnings
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypeGuard, cast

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

if TYPE_CHECKING or __package__:
    from .bdm_engine import (
        BASELINE_KEY,
        DEFAULT_ENSEMBLE_DRAWS,
        DEFAULT_ENSEMBLE_SEED,
        Band,
        BDMModel,
        EnsembleResult,
        RunResults,
        band_index,
    )
else:  # Run as a script: the engine is the sibling scripts/bdm_engine.py.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from bdm_engine import (
        BASELINE_KEY,
        DEFAULT_ENSEMBLE_DRAWS,
        DEFAULT_ENSEMBLE_SEED,
        Band,
        BDMModel,
        EnsembleResult,
        RunResults,
        band_index,
    )

EXIT_OK = 0
EXIT_MISSING_SPEC = 10
EXIT_INPUT_VALIDATION = 20
EXIT_OUTPUT_ERROR = 40
EXIT_MISSING_DEPENDENCY = 60

DEFAULT_NUM_ROUNDS = 8
DEFAULT_Q_DELTAS = (-0.2, 0.2)
# Colors for actors the spec leaves uncolored: the shipped sample's palette.
# Each stands out at 3:1 or better from the report's dark background and
# from white paper, the check the renderer's actor-color notes make.
DEFAULT_COLORS = (
    "#b54a4a",
    "#4a7fb5",
    "#9b8a3d",
    "#5d8a5d",
    "#aa7733",
    "#6090a0",
    "#a86060",
    "#3d6c8d",
    "#a44c4a",
    "#7a7a7a",
)

TOP_LEVEL_KEYS = {
    "resolution_date",
    "bands",
    "status_quo_probability",
    "q_rationale",
    "q_range",
    "num_rounds",
    "q_sensitivity_deltas",
    "ensemble",
    "actors",
    "scenarios",
}
ACTOR_REQUIRED_KEYS = (
    "name",
    "position",
    "capability",
    "salience",
    "position_range",
    "capability_range",
    "salience_range",
    "rationale",
)
ACTOR_KEYS = {*ACTOR_REQUIRED_KEYS, "color"}
SCENARIO_KEYS = {"name", "description", "changes"}
ENSEMBLE_KEYS = {"draws", "seed"}
# Fewer draws make every share too rough to read (about 20 points either way
# at 20 draws); more take minutes on a large cast.
MIN_ENSEMBLE_DRAWS = 20
MAX_ENSEMBLE_DRAWS = 5000


class SpecError(ValueError):
    """The spec cannot be run; ``problems`` lists every reason."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


class MissingDependencyError(RuntimeError):
    """A YAML spec was given but pyyaml is not installed."""


def _is_number(value: object) -> TypeGuard[float]:
    return (
        isinstance(value, int | float)
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _is_text(value: object) -> TypeGuard[str]:
    return isinstance(value, str) and bool(value.strip())


def _unknown_keys(data: dict[str, Any], allowed: set[str], path: str) -> list[str]:
    problems = []
    for key in data:
        if key in allowed or (isinstance(key, str) and key.startswith("_")):
            continue
        hint = difflib.get_close_matches(str(key), sorted(allowed), n=1)
        suggestion = f" Did you mean {hint[0]!r}?" if hint else ""
        problems.append(f"{path}: unknown key {key!r}.{suggestion}")
    return problems


def load_spec(path: Path) -> Any:
    """Read a JSON spec, or a YAML one when pyyaml is installed."""
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in {".yaml", ".yml"}:
        try:
            import yaml
        except ImportError as exc:
            raise MissingDependencyError(
                "A YAML spec needs pyyaml. Write the spec as JSON instead, or "
                "run with: uv run --with pyyaml python <skill-dir>/scripts/"
                "run_model.py ..."
            ) from exc
        try:
            return yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise SpecError([f"{path} is not valid YAML: {exc}"]) from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise SpecError([f"{path} is not valid JSON: {exc}"]) from exc


def validate_spec(spec: object) -> list[str]:
    """Return every structural problem with ``spec``; empty means usable.

    Value ranges, input ranges, bands, hex colors and scenario changes are
    checked by the engine when the model is built (see ``build_model``),
    which reports them the same way.
    """
    if not isinstance(spec, dict):
        return [f"The spec must be a mapping, got {type(spec).__name__}."]
    data = cast("dict[str, Any]", spec)
    problems = _unknown_keys(data, TOP_LEVEL_KEYS, "spec")

    if not _is_text(data.get("resolution_date")):
        problems.append(
            "resolution_date must be the date the question resolves, "
            'written YYYY-MM-DD, such as "2027-06-30".'
        )
    if not isinstance(data.get("bands"), list) or not data["bands"]:
        problems.append(
            "bands must list the 2-7 stretches of the 0-100 scale the forecast "
            "is scored on, each {low, high, label, description}."
        )
    if "q_range" not in data:
        problems.append(
            "q_range must be [low, high] around status_quo_probability: the "
            "values of Q you find plausible ([Q, Q] if you are sure of it)."
        )
    ensemble = data.get("ensemble", {})
    if not isinstance(ensemble, dict):
        problems.append("ensemble must be a mapping such as {draws: 200, seed: 1}.")
    else:
        settings = cast("dict[str, Any]", ensemble)
        problems.extend(_unknown_keys(settings, ENSEMBLE_KEYS, "ensemble"))
        draws = settings.get("draws", DEFAULT_ENSEMBLE_DRAWS)
        if (
            not isinstance(draws, int)
            or isinstance(draws, bool)
            or not MIN_ENSEMBLE_DRAWS <= draws <= MAX_ENSEMBLE_DRAWS
        ):
            problems.append(
                f"ensemble.draws must be a whole number from {MIN_ENSEMBLE_DRAWS} "
                f"to {MAX_ENSEMBLE_DRAWS}."
            )
        seed = settings.get("seed", DEFAULT_ENSEMBLE_SEED)
        if not isinstance(seed, int) or isinstance(seed, bool) or seed < 0:
            problems.append("ensemble.seed must be a whole number of at least 0.")

    q = data.get("status_quo_probability")
    if not _is_number(q) or not 0.0 <= q <= 1.0:
        problems.append("status_quo_probability must be a number from 0 to 1.")
    if not _is_text(data.get("q_rationale")):
        problems.append(
            "q_rationale must be non-empty text explaining the choice of Q."
        )
    rounds = data.get("num_rounds", DEFAULT_NUM_ROUNDS)
    if not isinstance(rounds, int) or isinstance(rounds, bool) or rounds < 1:
        problems.append("num_rounds must be a whole number of at least 1.")
    deltas = data.get("q_sensitivity_deltas", list(DEFAULT_Q_DELTAS))
    if (
        not isinstance(deltas, list)
        or not deltas
        or not all(_is_number(d) for d in cast("list[Any]", deltas))
    ):
        problems.append(
            "q_sensitivity_deltas must be a non-empty list of numbers, "
            "such as [-0.2, 0.2]."
        )

    actors = data.get("actors")
    if not isinstance(actors, list) or not actors:
        problems.append("actors must be a non-empty list.")
    else:
        for index, actor in enumerate(cast("list[Any]", actors)):
            problems.extend(_actor_problems(index, actor))

    scenarios = data.get("scenarios", [])
    if not isinstance(scenarios, list):
        problems.append("scenarios must be a list.")
    else:
        for index, scenario in enumerate(cast("list[Any]", scenarios)):
            problems.extend(_scenario_problems(index, scenario))
    return problems


def _actor_problems(index: int, actor: object) -> list[str]:
    path = f"actors[{index}]"
    if not isinstance(actor, dict):
        return [f"{path} must be a mapping."]
    data = cast("dict[str, Any]", actor)
    if _is_text(data.get("name")):
        path = f"{path} ({data['name']})"
    problems = _unknown_keys(data, ACTOR_KEYS, path)
    missing = [key for key in ACTOR_REQUIRED_KEYS if key not in data]
    if missing:
        problems.append(f"{path} is missing {', '.join(missing)}.")
    if "name" in data and not _is_text(data["name"]):
        problems.append(f"{path}: name must be non-empty text.")
    for key in ("position", "capability", "salience"):
        if key in data and not _is_number(data[key]):
            problems.append(f"{path}: {key} must be a number.")
    if "rationale" in data and not _is_text(data["rationale"]):
        problems.append(
            f"{path}: rationale must be non-empty text; the report shows it "
            "when a reader hovers over the actor."
        )
    if "color" in data and not isinstance(data["color"], str):
        problems.append(f"{path}: color must be a #rrggbb string.")
    return problems


def _scenario_problems(index: int, scenario: object) -> list[str]:
    path = f"scenarios[{index}]"
    if not isinstance(scenario, dict):
        return [f"{path} must be a mapping."]
    data = cast("dict[str, Any]", scenario)
    if _is_text(data.get("name")):
        path = f"{path} ({data['name']})"
    problems = _unknown_keys(data, SCENARIO_KEYS, path)
    if not _is_text(data.get("name")):
        problems.append(f"{path}: name must be non-empty text.")
    if "description" in data and not isinstance(data["description"], str):
        problems.append(f"{path}: description must be text.")
    if not isinstance(data.get("changes"), dict) or not data["changes"]:
        problems.append(
            f"{path}: changes must map actor names to parameter changes, "
            'such as {"Actor": {"capability": 50}}.'
        )
    return problems


def build_model(spec: object) -> BDMModel:
    """Validate ``spec`` and build the model it describes.

    Raises ``SpecError`` listing every problem, including the engine's own
    range, color and scenario checks.
    """
    problems = validate_spec(spec)
    if problems:
        raise SpecError(problems)
    data = cast("dict[str, Any]", spec)
    try:
        model = BDMModel(
            status_quo_probability=data["status_quo_probability"],
            q_rationale=data["q_rationale"].strip(),
        )
    except ValueError as exc:
        raise SpecError([f"status_quo_probability: {exc}"]) from exc

    actors = cast("list[dict[str, Any]]", data["actors"])
    used = {actor["color"].lower() for actor in actors if "color" in actor}
    spare = iter([color for color in DEFAULT_COLORS if color not in used])
    for index, actor in enumerate(actors):
        color = actor.get("color") or next(spare, "#888888")
        try:
            model.add_actor(
                actor["name"],
                position=actor["position"],
                capability=actor["capability"],
                salience=actor["salience"],
                color=color,
                rationale=actor["rationale"].strip(),
            )
        except ValueError as exc:
            problems.append(f"actors[{index}] ({actor['name']}): {exc}")
    actors_ok = not problems

    forecast_problems = model.forecast_problems(data["resolution_date"], data["bands"])
    problems.extend(forecast_problems)
    if not forecast_problems:
        model.define_forecast(data["resolution_date"], data["bands"])
    if actors_ok:
        ranges, q_range, _, _ = ensemble_inputs(data)
        problems.extend(model.input_range_problems(ranges, q_range))

    for index, scenario in enumerate(
        cast("list[dict[str, Any]]", data.get("scenarios", []))
    ):
        if not actors_ok:
            # Scenario checks need every actor to exist.
            break
        try:
            model.create_scenario(
                scenario["name"],
                changes=scenario["changes"],
                description=scenario.get("description", ""),
            )
        except ValueError as exc:
            problems.append(f"scenarios[{index}] ({scenario['name']}): {exc}")
    if problems:
        raise SpecError(problems)
    return model


def ensemble_inputs(spec: object) -> tuple[dict[str, dict[str, Any]], Any, int, int]:
    """The ranges, Q range, draws and seed a valid spec gives the ensemble."""
    data = cast("dict[str, Any]", spec)
    ranges = {
        actor["name"]: {
            "position": actor["position_range"],
            "capability": actor["capability_range"],
            "salience": actor["salience_range"],
        }
        for actor in cast("list[dict[str, Any]]", data["actors"])
    }
    settings = cast("dict[str, Any]", data.get("ensemble", {}))
    return (
        ranges,
        data["q_range"],
        settings.get("draws", DEFAULT_ENSEMBLE_DRAWS),
        settings.get("seed", DEFAULT_ENSEMBLE_SEED),
    )


def _band_name(band: Band) -> str:
    return f"{band['low']:g}-{band['high']:g} {band['label']}"


def _ensemble_summary(
    ensemble: EnsembleResult, bands: list[Band], run: RunResults
) -> dict[str, Any]:
    """The ensemble as Step 7 reads it: each band's share of the model's runs
    under each reading, and of the two benchmarks, which skip the rounds."""
    shares = ensemble["band_shares"]
    benchmark_shares = ensemble["benchmark_shares"]
    baseline = band_index(run["final_median_position"], bands)
    return {
        "draws": ensemble["draws"],
        "seed": ensemble["seed"],
        "q_range": ensemble["q_range"],
        "band_shares": [
            {
                "band": _band_name(band),
                "engine": shares["engine"][index],
                "strict": shares["strict"][index],
                "starting_median": benchmark_shares["starting_median"][index],
                "weighted_mean": benchmark_shares["weighted_mean"][index],
            }
            for index, band in enumerate(bands)
        ],
        "between_bands": dict(ensemble["between_bands"]),
        "readings_agree": ensemble["readings_agree"],
        "baseline_band": _band_name(bands[baseline]),
        "baseline_band_share": {
            "engine": shares["engine"][baseline],
            "strict": shares["strict"][baseline],
        },
        # Where the baseline's own benchmarks lie: its round-0 median and
        # weighted mean, the forecasts without any bargaining.
        "benchmark_bands": {
            "starting_median": _band_name(
                bands[band_index(run["median_positions"][0], bands)]
            ),
            "weighted_mean": _band_name(
                bands[band_index(run["initial_weighted_mean"], bands)]
            ),
        },
        "warning_counts": ensemble["warning_counts"],
    }


def _edge_notes(model: BDMModel, bands: list[Band]) -> list[str]:
    """Actors sitting on a band edge, where the convention decides the band."""
    notes = []
    for below, above in itertools.pairwise(bands):
        on_edge = [
            name for name, data in model.actors.items() if data["pos"] == above["low"]
        ]
        if on_edge:
            verb = "sits" if len(on_edge) == 1 else "sit"
            notes.append(
                f"{', '.join(on_edge)} {verb} on the edge between bands "
                f"{below['label']!r} and {above['label']!r} ({above['low']:g}): "
                f"a median there counts in {above['label']!r}, the upper band."
            )
    return notes


def _round_trip(value: object) -> Any:
    return json.loads(json.dumps(value))


def _run_summary(result: RunResults) -> dict[str, Any]:
    final_positions = {
        name: round(actor["pos"], 3) for name, actor in result["final_actors"].items()
    }
    pivot = result["median_pivot"]
    return {
        "prediction": result["final_median_position"],
        "median_positions": result["median_positions"],
        # The two benchmarks, forecasts without any bargaining: the round-0
        # median and the round-0 capability-times-salience weighted mean
        # (the compromise model).
        "benchmarks": {
            "starting_median": result["median_positions"][0],
            "weighted_mean": result["initial_weighted_mean"],
        },
        "final_weighted_mean": result["final_weighted_mean"],
        "ever_moved": result["ever_moved"],
        "converged": result["converged"],
        "convergence_round": result["convergence_round"],
        "max_shift_by_round": [r["max_shift"] for r in result["rounds"]],
        "polarization_index": round(result["polarization_index"], 4),
        "final_positions": final_positions,
        "distinct_final_positions": len(
            {round(position, 1) for position in final_positions.values()}
        ),
        "risk_degenerate_rounds": [
            r["round"] for r in result["rounds"] if r["risk_degenerate"]
        ],
        "degeneracy_warnings": result["degeneracy_warnings"],
        "cautions": result["cautions"],
        "median_stability": _round_trip(result["median_stability"]),
        "tie_rule_check": _round_trip(result["tie_rule_check"]),
        "median_pivot": {
            "position": pivot["position"],
            "actors": pivot["actors"],
            "slack_share": pivot["slack_share"],
            "flips": [
                f"{flip['actor']} {flip['parameter']} to {flip['value']:g}: "
                f"median {flip['start_median']:g} at the start, "
                f"{flip['end_median']:g} at the final positions"
                for flip in pivot["flips"]
            ],
        },
    }


def _orientation_check(model: BDMModel, num_rounds: int) -> dict[str, float]:
    """Re-run the baseline on the mirrored axis and map the median back."""
    mirror = BDMModel(
        status_quo_probability=model.status_quo_probability,
        q_rationale=model.q_rationale,
        issue_min=model.issue_min,
        issue_max=model.issue_max,
        convergence_epsilon=model.convergence_epsilon,
    )
    span = model.issue_min + model.issue_max
    for name, actor in model.actors.items():
        mirror.add_actor(
            name,
            position=span - actor["pos"],
            capability=actor["cap"],
            salience=actor["sal"],
        )
    mirrored = mirror.run(num_rounds=num_rounds)
    return {"mirrored_prediction": round(span - mirrored["final_median_position"], 3)}


def _range_inputs(
    results: dict[str, RunResults],
    sweep: list[Any],
    mirrored_prediction: float,
) -> dict[str, Any]:
    """The model outputs SKILL.md Step 7 builds the range from, and their span.

    A Q neighbor with a degeneracy warning or an unsettled median, and a
    scenario with a degeneracy warning, don't test robustness: they are
    listed under ``left_out`` and not counted. The analyst adds what the
    runner can't know, such as an unmoved actor's elicited position range.
    """
    baseline = results[BASELINE_KEY]
    stability = baseline["median_stability"]
    tie = baseline["tie_rule_check"]
    left_out: list[str] = []
    q_rows: dict[str, float] = {}
    for row in sweep:
        if row["degeneracy_warnings"] or not row["median_stability"]["stable"]:
            left_out.append(f"Q={row['q']:g}")
        else:
            q_rows[f"{row['q']:g}"] = row["final_median_position"]
    scenarios: dict[str, float] = {}
    for key, result in results.items():
        if key == BASELINE_KEY:
            continue
        if result["degeneracy_warnings"]:
            left_out.append(key)
        else:
            scenarios[key] = result["final_median_position"]
    values = [
        baseline["final_median_position"],
        stability["min"],
        stability["max"],
        mirrored_prediction,
        *q_rows.values(),
        *scenarios.values(),
    ]
    if tie["applies"]:
        values += [tie["strict_min"], tie["strict_max"]]
    return {
        "baseline": baseline["final_median_position"],
        "median_stability": [stability["min"], stability["max"]],
        "tie_rule": [tie["strict_min"], tie["strict_max"]] if tie["applies"] else None,
        "orientation": mirrored_prediction,
        "q_sensitivity": q_rows,
        "scenarios": scenarios,
        "left_out": left_out,
        "envelope": [round(min(values), 3), round(max(values), 3)],
    }


#: The tie-rule readings an ensemble reports, in the order the page shows them.
READINGS = ("engine", "strict")
#: A range leaves out too much when this share of either reading's runs land
#: outside it (SKILL.md Step 7).
RANGE_OUTSIDE_LIMIT = 0.2


def range_check(export: Mapping[str, Any], low: float, high: float) -> dict[str, Any]:
    """Where the ensemble's runs land against the range ``[low, high]``.

    Per reading, every draw is ``inside``, ``below`` or ``above`` the range,
    by its final median if it settles and by its whole span through the
    extra rounds if it doesn't; or ``crossing``, when it doesn't settle and
    its span crosses an end of the range, so the model can't place it.
    Every share is of all draws, so the four add up to 1, and ``inside`` is
    the share the page prints under the analyst's confidence. ``anchor`` is
    the midpoint of the two readings' shares inside, where SKILL.md Step 7
    starts the analyst's confidence (neither reading is known to be right,
    so they count equally; when they agree it is their common share);
    ``outside_fifth`` lists the readings with a fifth or more of their runs
    below or above the range.
    """
    outcomes = export["ensemble"]["outcomes"]
    draws = len(outcomes["median"])
    keys = ("inside", "below", "above", "crossing")
    shares: dict[str, dict[str, float]] = {key: {} for key in keys}
    inside_counts: list[int] = []
    # From the counts, not the rounded shares, so the limit is tested the
    # same way the renderer's range_warnings() tests it at any draw count.
    outside: dict[str, float] = {}
    for reading, prefix, span in (
        (READINGS[0], "", "median"),
        (READINGS[1], "strict_", "strict"),
    ):
        counts = dict.fromkeys(keys, 0)
        for median, settled, span_low, span_high in zip(
            outcomes[f"{prefix}median"],
            outcomes[f"{prefix}settled"],
            outcomes[f"{span}_min"],
            outcomes[f"{span}_max"],
            strict=True,
        ):
            lowest, highest = (median, median) if settled else (span_low, span_high)
            if highest < low:
                counts["below"] += 1
            elif lowest > high:
                counts["above"] += 1
            elif low <= lowest and highest <= high:
                counts["inside"] += 1
            else:
                counts["crossing"] += 1
        for key, count in counts.items():
            shares[key][reading] = round(count / draws, 4)
        inside_counts.append(counts["inside"])
        outside[reading] = (counts["below"] + counts["above"]) / draws
    return {
        "range": [low, high],
        **shares,
        "anchor": round(sum(inside_counts) / (2 * draws), 4),
        "outside_fifth": [
            reading
            for reading in READINGS
            if outside[reading] >= RANGE_OUTSIDE_LIMIT - 1e-9
        ],
    }


def _alliance_pairs(
    model: BDMModel, pairs: list[tuple[str, str]]
) -> list[dict[str, Any]]:
    rows = []
    for a, b in pairs:
        p_ab = model.alliance_probability(model.actors, a, b)
        p_ba = model.alliance_probability(model.actors, b, a)
        share = p_ab / (p_ab + p_ba) if p_ab + p_ba else 0.5
        rows.append(
            {
                "pair": [a, b],
                "p_ab": round(p_ab, 5),
                "p_ba": round(p_ba, 5),
                "share_for_a": round(share, 3),
            }
        )
    return rows


def run_spec(
    spec: object, pairs: list[tuple[str, str]] | None = None
) -> tuple[str, dict[str, Any]]:
    """Build and run the spec's model; return (model.json text, summary)."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        model = build_model(spec)
    notes = list(dict.fromkeys(str(w.message) for w in caught))
    data = cast("dict[str, Any]", spec)
    num_rounds = int(data.get("num_rounds", DEFAULT_NUM_ROUNDS))
    deltas = tuple(data.get("q_sensitivity_deltas", DEFAULT_Q_DELTAS))
    pairs = pairs or []
    unknown = sorted({name for pair in pairs for name in pair} - set(model.actors))
    if unknown:
        raise SpecError([f"--pair names unknown actors: {', '.join(unknown)}."])

    forecast = model.forecast
    if forecast is None:  # build_model() defines it for every valid spec
        raise SpecError(["The spec defines no forecast (resolution_date, bands)."])
    ranges, q_range, draws, seed = ensemble_inputs(spec)

    with warnings.catch_warnings():
        # Each run's warnings are in its summary; don't repeat them on stderr.
        warnings.simplefilter("ignore", UserWarning)
        sweep = model.run_q_sensitivity(num_rounds=num_rounds, deltas=deltas)
        ensemble = model.run_ensemble(
            num_rounds, ranges=ranges, q_range=q_range, draws=draws, seed=seed
        )
        results = model.run_all_scenarios(num_rounds=num_rounds)
        orientation = _orientation_check(model, num_rounds)
    export = model.export_model_dict(results)
    model_json = json.dumps(export, indent=2)

    baseline = results[BASELINE_KEY]
    orientation["prediction"] = baseline["final_median_position"]
    range_inputs = _range_inputs(results, sweep, orientation["mirrored_prediction"])
    # The envelope comes from single runs; say how the ensemble's runs sit
    # against it, so a range taken from it can be checked (Step 7).
    range_inputs["envelope_check"] = range_check(export, *range_inputs["envelope"])
    summary: dict[str, Any] = {
        "engine_version": export["engine_version"],
        "status_quo_probability": model.status_quo_probability,
        "num_rounds": num_rounds,
        "notes": [*notes, *_edge_notes(model, forecast["bands"])],
        "resolution_date": forecast["resolution_date"],
        "ensemble": _ensemble_summary(ensemble, forecast["bands"], baseline),
        "influence_shares": {
            name: round(share, 4)
            for name, share in baseline["influence_shares"].items()
        },
        "runs": {key: _run_summary(result) for key, result in results.items()},
        "q_sensitivity": [
            {
                "q": row["q"],
                "prediction": row["final_median_position"],
                "median_positions": row["median_positions"],
                "ever_moved": row["ever_moved"],
                "convergence_round": row["convergence_round"],
                "polarization_index": round(row["polarization_index"], 4),
                "degeneracy_warnings": row["degeneracy_warnings"],
                "cautions": row["cautions"],
                "median_stability": _round_trip(row["median_stability"]),
            }
            for row in sweep
        ],
        "orientation_check": orientation,
        "range_inputs": range_inputs,
    }
    if pairs:
        summary["alliance_round1"] = _alliance_pairs(model, pairs)
    return model_json, summary


def _print_problems(source: str, problems: list[str]) -> None:
    count = len(problems)
    noun = "problem" if count == 1 else "problems"
    print(f"ERROR: {source} has {count} {noun}:", file=sys.stderr)
    for problem in problems:
        print(f"  - {problem}", file=sys.stderr)


def _ensemble_outcome_problems(export: object) -> list[str]:
    """What keeps ``export`` from being a model.json with ensemble outcomes."""
    if not isinstance(export, dict):
        return ["The file is not a JSON object, so it is not a model.json."]
    ensemble = cast("dict[str, Any]", export).get("ensemble")
    outcomes = ensemble.get("outcomes") if isinstance(ensemble, dict) else None
    if not isinstance(outcomes, dict):
        return [
            "The file has no ensemble.outcomes: give the model.json that "
            "run_model.py wrote (0.8.0 or later), not the spec."
        ]
    lengths = set()
    problems = []
    for key in (
        "median",
        "settled",
        "median_min",
        "median_max",
        "strict_median",
        "strict_settled",
        "strict_min",
        "strict_max",
    ):
        values = outcomes.get(key)
        if not isinstance(values, list) or not values:
            problems.append(f"ensemble.outcomes.{key} is missing or empty.")
        else:
            lengths.add(len(values))
    if not problems and len(lengths) > 1:
        problems.append("ensemble.outcomes lists have different lengths.")
    return problems


def _check_range(model_path: Path, low: float, high: float) -> int:
    """``--check-range``: print where a model.json's runs land against a range."""
    if not model_path.is_file():
        print(f"ERROR: Model file not found: {model_path}", file=sys.stderr)
        return EXIT_MISSING_SPEC
    try:
        export = json.loads(model_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        print(f"ERROR: Could not read {model_path}: {exc}", file=sys.stderr)
        return EXIT_INPUT_VALIDATION
    problems = _ensemble_outcome_problems(export)
    if not (math.isfinite(low) and math.isfinite(high)) or low > high:
        problems.append(f"--check-range needs LOW <= HIGH, not {low:g} {high:g}.")
    if problems:
        _print_problems(str(model_path), problems)
        return EXIT_INPUT_VALIDATION
    result = {
        "model_json": str(model_path.resolve()),
        "range_check": range_check(export, low, high),
    }
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run a BDM model from a spec file and write model.json.",
        # The module docstring documents the spec keys and exit codes.
        epilog=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "spec",
        type=Path,
        help="Spec file (.json, or .yaml); with --check-range, a model.json",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("model.json"),
        help="Where to write model.json (default: ./model.json)",
    )
    parser.add_argument(
        "--pair",
        nargs=2,
        action="append",
        default=[],
        metavar=("ACTOR_A", "ACTOR_B"),
        help="Report round-1 alliance probabilities for this contest (repeatable)",
    )
    parser.add_argument(
        "--check-range",
        nargs=2,
        type=float,
        metavar=("LOW", "HIGH"),
        help="Read the model.json given in place of the spec, print where its "
        "ensemble's runs land against LOW-HIGH and the confidence anchor, "
        "and exit; it runs nothing",
    )
    args = parser.parse_args(argv)
    spec_path: Path = args.spec
    output: Path = args.output
    pairs = [(a, b) for a, b in args.pair]
    if args.check_range is not None:
        if pairs:
            parser.error("--pair needs a model run; it can't go with --check-range")
        low, high = args.check_range
        return _check_range(spec_path, low, high)

    if not spec_path.is_file():
        print(f"ERROR: Spec file not found: {spec_path}", file=sys.stderr)
        return EXIT_MISSING_SPEC
    try:
        spec = load_spec(spec_path)
        model_json, summary = run_spec(spec, pairs)
    except MissingDependencyError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_MISSING_DEPENDENCY
    except SpecError as exc:
        _print_problems(str(spec_path), exc.problems)
        return EXIT_INPUT_VALIDATION
    except (OSError, UnicodeDecodeError) as exc:
        print(f"ERROR: Could not read {spec_path}: {exc}", file=sys.stderr)
        return EXIT_INPUT_VALIDATION

    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(model_json, encoding="utf-8")
    except OSError as exc:
        print(f"ERROR: Could not write {output}: {exc}", file=sys.stderr)
        return EXIT_OUTPUT_ERROR
    summary = {"model_json": str(output.resolve()), **summary}
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
