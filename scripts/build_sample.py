"""Build dist/sample/{model.json, presentation.html} from committed inputs.

Runs the workflow SKILL.md prescribes, with the same two commands an agent
runs: ``run_model.py`` turns the analyst's spec (examples/sample/spec.json)
into model.json and prints its diagnostics, which this script saves as
summary.json, and ``generate_presentation.py`` renders model.json with the
prose in examples/sample/content.yaml.

The spec is the 10-actor factional-crisis archetype of
``tests/test_bdm_engine.py::_active_crisis_model``, with analyst-authored
colors and rationales. The build also ships it in the skill archive as
``assets/example-spec.json``.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from predictioneers_game import BDMModel
from predictioneers_game.run_model import build_model as build_spec_model
from predictioneers_game.run_model import load_spec

REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLES_DIR = REPO_ROOT / "examples" / "sample"
DIST_DIR = REPO_ROOT / "dist" / "sample"
SPEC_PATH = EXAMPLES_DIR / "spec.json"
CONTENT_PATH = EXAMPLES_DIR / "content.yaml"
MODEL_PATH = DIST_DIR / "model.json"
SUMMARY_PATH = DIST_DIR / "summary.json"
HTML_PATH = DIST_DIR / "presentation.html"


def build_model() -> BDMModel:
    """The sample model, built from the committed spec as run_model.py does."""
    return build_spec_model(load_spec(SPEC_PATH))


def main() -> int:
    DIST_DIR.mkdir(parents=True, exist_ok=True)

    with SUMMARY_PATH.open("w", encoding="utf-8") as summary:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "predictioneers_game.run_model",
                str(SPEC_PATH),
                "-o",
                str(MODEL_PATH),
            ],
            stdout=summary,
            check=False,
        )
    if result.returncode != 0:
        return result.returncode
    print(f"Wrote {MODEL_PATH}\nWrote {SUMMARY_PATH}", flush=True)

    # The renderer prints its own "Rendered ..." line. Flush first so this
    # script's lines come before the child's output.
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
