"""Build dist/sample/{model.json, presentation.html} from committed inputs.

Mirrors the workflow that SKILL.md prescribes: construct a BDMModel,
add actors with explicit positions/capabilities/saliencies, define
alternative scenarios, run Q sensitivity, export model JSON, then
invoke the renderer to produce a presentation HTML.

The actor configuration mirrors
``tests/test_bdm_engine.py::_active_crisis_model`` -- a 10-actor
factional-crisis archetype -- with analyst-authored colors and
rationale strings appropriate for a teaching artifact.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from predictioneers_game import BDMModel

REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLES_DIR = REPO_ROOT / "examples" / "sample"
DIST_DIR = REPO_ROOT / "dist" / "sample"
CONTENT_PATH = EXAMPLES_DIR / "content.yaml"
MODEL_PATH = DIST_DIR / "model.json"
HTML_PATH = DIST_DIR / "presentation.html"


# (name, position, capability, salience, color, rationale)
ACTORS: list[tuple[str, int, int, int, str, str]] = [
    (
        "Incumbent",
        10,
        80,
        95,
        "#b54a4a",
        (
            "Sitting head of the executive. Prefers near-total retention of "
            "authority. Capability draws on direct control of security "
            "services, the treasury, and judicial appointments; salience is "
            "existential -- a transfer would end the political career and "
            "expose the office holder to prosecution."
        ),
    ),
    (
        "Challenger",
        85,
        75,
        95,
        "#4a7fb5",
        (
            "Principal opposition figure with a broad coalition behind a "
            "transfer demand. Position sits near the top of the spectrum "
            "because the coalition formed around full handover rather than "
            "a negotiated split. Capability is high through a mobilized "
            "base, donor network, and tacit foreign backing; salience is "
            "maximum."
        ),
    ),
    (
        "CabinetModerate",
        45,
        60,
        80,
        "#9b8a3d",
        (
            "Senior minister hedging between camps. Held in by loyalty and "
            "patronage but pulled toward concession by polling, capital "
            "flight, and quiet signals from peers. Capability is "
            "administrative -- budget authority and gatekeeping over which "
            "files reach the executive. Mid-spectrum position reflects a "
            "preference for a negotiated transition rather than collapse."
        ),
    ),
    (
        "InstitutionalArbiter",
        50,
        55,
        70,
        "#7a7a7a",
        (
            "Constitutional court chair (or analogous referee) signaling a "
            "preference for procedural outcomes. Centrist by mandate. "
            "Capability derives from legitimacy and rule-of-law conventions "
            "rather than coercion -- potent at moments of crisis but "
            "fragile if openly defied. Salience is high but tempered by "
            "institutional remove from the contestants."
        ),
    ),
    (
        "HardLoyalists",
        5,
        45,
        85,
        "#883333",
        (
            "Hardline faction of the governing party that rejects any "
            "concession. Position is maximalist: extra-institutional "
            "measures are acceptable to retain the status quo. Capability "
            "comes from party apparatus and informal paramilitary ties; "
            "salience is high because patronage and protection collapse if "
            "the loyalist bloc folds."
        ),
    ),
    (
        "SoftLoyalists",
        25,
        40,
        75,
        "#a86060",
        (
            "Soft-loyalist faction open to limited concessions in exchange "
            "for guarantees on prosecution and asset retention. Moderate "
            "capability through the party caucus and several regional "
            "governorships. Salience high but not existential -- they "
            "expect to survive a negotiated outcome with reduced influence."
        ),
    ),
    (
        "SoftRebels",
        60,
        50,
        90,
        "#6090a0",
        (
            "Mainstream opposition: parliamentary bloc, civil-society "
            "coalition, sympathetic media. Wants visible structural change "
            "but is wary of street violence and capital flight. Moderate "
            "capability and very high salience -- this is the bloc whose "
            "judgments most shape the negotiated zone."
        ),
    ),
    (
        "HardRebels",
        95,
        45,
        85,
        "#205070",
        (
            "Maximalist opposition faction demanding immediate transfer. "
            "Capability flows from street mobilization and a willingness "
            "to escalate where the mainstream opposition will not. Reach "
            "is narrower than the soft rebels' but veto power within the "
            "opposition coalition is significant."
        ),
    ),
    (
        "UnionBloc",
        70,
        55,
        80,
        "#5d8a5d",
        (
            "Confederated labor unions and worker organizations. Position "
            "sits center-right of the opposition spectrum: prefers reform "
            "plus protected union privileges over either status quo or "
            "winner-take-all transfer. Capability is mobilization capacity "
            "and credible threat of general strike."
        ),
    ),
    (
        "ExternalSpoiler",
        100,
        35,
        65,
        "#aa7733",
        (
            "Foreign actor explicitly backing transfer and willing to apply "
            "diplomatic and economic pressure. Position sits at the "
            "spectrum endpoint because the foreign commitment is "
            "conditional on a clean handover. Capability is leverage rather "
            "than local presence; salience is meaningful but lower than "
            "for principals -- this file is one of many on their desk."
        ),
    ),
]


Q_RATIONALE = (
    "Active crisis. The current arrangement is openly contested: loyalist "
    "and rebel blocs are mobilized, institutional actors are hedging, and "
    "an external spoiler is testing the boundary. A high Q would assume "
    "the equilibrium is sticky -- it is not, given the visible bargaining "
    "in progress. A very low Q would assume collapse is imminent, which "
    "overweights the maximalist factions on both ends. Q=0.5 places the "
    "model in the 'active crisis' band described in SKILL.md, where "
    "structural pressures are real but the next several rounds of "
    "bargaining can still produce a settled outcome rather than an "
    "uncontrolled escalation."
)


def build_model() -> BDMModel:
    """Construct the 10-actor crisis model with two alt scenarios."""
    model = BDMModel(
        status_quo_probability=0.5,
        q_rationale=Q_RATIONALE,
    )
    for name, position, capability, salience, color, rationale in ACTORS:
        model.add_actor(
            name,
            position=position,
            capability=capability,
            salience=salience,
            color=color,
            rationale=rationale,
        )
    model.create_scenario(
        "Loyalist Defection",
        changes={"SoftLoyalists": {"position": 40}},
        description=(
            "Soft loyalists break ranks and shift from cautious defense of "
            "the incumbent toward the negotiated middle. Captures the "
            "swing-faction drift that historically softens regime contests "
            "without forcing immediate collapse."
        ),
    )
    model.create_scenario(
        "External Intervention",
        changes={"ExternalSpoiler": {"capability": 50}},
        description=(
            "Foreign-government pressure escalates from diplomatic to "
            "economic tools, raising effective capability from 35 to 50. "
            "Tests how a moderate escalation of external leverage shifts "
            "the outcome without overwhelming the institutional center."
        ),
    )
    return model


def main() -> int:
    DIST_DIR.mkdir(parents=True, exist_ok=True)

    model = build_model()
    model.run_q_sensitivity(num_rounds=8, deltas=(-0.2, 0.2))
    all_results = model.run_all_scenarios(num_rounds=8)
    MODEL_PATH.write_text(model.export_model(all_results), encoding="utf-8")
    print(f"Wrote {MODEL_PATH}", flush=True)

    # The renderer subprocess prints its own "Rendered ..." line; do not
    # duplicate it here. Flush stdout first so the parent's "Wrote ..."
    # appears before the child's output even when both share a buffered
    # fd (uv run pipes parent stdout through a buffer).
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "predictioneers_game.generate_presentation",
            str(MODEL_PATH),
            str(CONTENT_PATH),
            "-o",
            str(HTML_PATH),
        ],
        check=False,
    )
    if result.returncode != 0:
        return result.returncode

    print(f"\nOpen {HTML_PATH} in a browser to view the sample.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
