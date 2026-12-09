"""Run the agent evaluations in ``evals/`` against a fresh build of the skill.

Usage: ``python scripts/run_agent_evals.py [--model MODEL] [--judge-model MODEL]
[--publish] [-- ARGS...]`` (``make evals [MODEL=...] [JUDGE_MODEL=...]
[EVAL_ARGS="..."]``), or
``python scripts/run_agent_evals.py --summary RESULT.json`` to print the
table for an earlier run.

Each case in ``evals/`` is a prompt for a non-interactive Claude Code
session and the graders that score what it did. ``claude plugin eval`` runs
every case with the skill loaded and again without it, and reports both
scores and their difference. It takes a plugin directory, not an archive, so
this script builds the archive, unpacks it into ``dist/evals/plugin/`` with a
``.claude-plugin/plugin.json`` manifest and a copy of ``evals/``, and runs
the suite there: the skill under test is byte for byte the one the release
publishes. Results go to ``dist/evals/results/<UTC time>/``
(``aggregate-result.json``, ``result.json`` and ``report.html``), and the
script prints a table of scores per case and grader.

The runs use your own Claude Code login and cost model usage. Arguments
after ``--`` go to ``claude plugin eval`` unchanged, for example
``--case 'trigger-*'``, ``--runs 1``, ``--ablation none``, ``-j 4``,
``--max-cost-usd 20`` or ``--keep-temp``. ``evals/README.md`` describes the
cases and how to read the results.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
EVALS_DIR = REPO_ROOT / "evals"
BUILD_SCRIPT = REPO_ROOT / "scripts" / "build_skill.py"
WORK_DIR = REPO_ROOT / "dist" / "evals"
PLUGIN = "predictioneers-game"
ARCHIVE_NAME = f"{PLUGIN}.skill"
# Tools the cases may use that `claude plugin eval` withholds until granted.
GRANTED_TOOLS = ("Bash", "Write", "Edit")
# Written by `claude plugin eval` inside the eval directory; never copied.
SKIPPED_NAMES = ("results",)
# Temp directories an eval run's sandbox denies writes to (Claude Code 2.1.340).
DENIED_TEMP_ROOTS = ("/tmp", "/var/tmp", "/dev/shm")
# Model for the llm graders. `claude plugin eval` defaults to Haiku, whose
# one-word verdicts failed replies that plainly met their criteria in the
# 0.8.0 runs, most often the longer ones (evals/README.md, "Judges").
DEFAULT_JUDGE_MODEL = "sonnet"


class EvalSetupError(Exception):
    """The suite can't be run: a missing tool or a failed build."""


def build_archive(out_dir: Path) -> Path:
    """Build the skill archive into ``out_dir`` the way ``make build`` does."""
    result = subprocess.run(
        [sys.executable, str(BUILD_SCRIPT), "--out-dir", str(out_dir)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        msg = f"the build failed:\n{result.stdout}{result.stderr}"
        raise EvalSetupError(msg)
    return out_dir / ARCHIVE_NAME


def assemble_plugin(archive: Path, evals_dir: Path, plugin_dir: Path) -> str:
    """Make ``plugin_dir`` a plugin holding the archive and the suite.

    The archive's files go at the root, as a marketplace install of the
    archive lays them out (``SKILL.md`` at the root makes a single-skill
    plugin), with a ``plugin.json`` naming the plugin and the archive's
    version, and ``evals/`` beside them. Returns the version.
    """
    if plugin_dir.exists():
        shutil.rmtree(plugin_dir)
    plugin_dir.mkdir(parents=True)
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(plugin_dir)
    version = (plugin_dir / "VERSION").read_text(encoding="utf-8").strip()
    manifest = {
        "name": PLUGIN,
        "version": version,
        "description": "Local build of the predictioneers-game skill for agent evals.",
    }
    manifest_dir = plugin_dir / ".claude-plugin"
    manifest_dir.mkdir()
    (manifest_dir / "plugin.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    shutil.copytree(
        evals_dir, plugin_dir / "evals", ignore=shutil.ignore_patterns(*SKIPPED_NAMES)
    )
    return version


def eval_temp_dir(environ: Mapping[str, str]) -> Path | None:
    """Return the temp directory to give ``claude plugin eval``, or None.

    The eval makes each run's home and working directory under the temp
    directory, but its sandbox also denies writes to /tmp, /var/tmp and
    /dev/shm, and the deny wins: where the temp directory is one of those,
    every write a run's Bash makes fails ("Read-only file system"), so the
    runner can't write model.json. When ``TMPDIR`` is unset or inside one of
    them, use a directory in the user's cache instead, outside any checkout.
    None means the current temp directory is fine.
    """
    current = Path(environ.get("TMPDIR") or "/tmp").resolve()
    denied = [Path(root).resolve() for root in DENIED_TEMP_ROOTS]
    if not any(current == root or root in current.parents for root in denied):
        return None
    cache = environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(cache) / "predictioneers-game-evals" / "tmp"


def eval_command(
    claude: str,
    plugin_dir: Path,
    output_dir: Path,
    *,
    model: str | None = None,
    judge_model: str = DEFAULT_JUDGE_MODEL,
    publish: bool = False,
    extra: list[str] | None = None,
) -> list[str]:
    """Return the ``claude plugin eval`` command line for the assembled plugin.

    ``--threshold 0`` keeps a low score from looking like a failed run: the
    exit code then reports only errors, and the scores are in the results.
    ``--scaffold`` runs the cases' own setup scripts (``context.scaffold_script``
    in a ``case.yaml``), which are part of this repository. ``--judge-model``
    picks the model for the ``llm`` graders.
    """
    command = [
        claude,
        "plugin",
        "eval",
        str(plugin_dir),
        "--allow-tools",
        *GRANTED_TOOLS,
        "--trust-plugin",
        "--scaffold",
        "--threshold",
        "0",
        "--judge-model",
        judge_model,
        "--output-dir",
        str(output_dir),
        "--json",
        str(output_dir / "result.json"),
    ]
    if not publish:
        command.append("--no-publish")
    if model:
        command += ["--model", model]
    return command + list(extra or [])


def _passed(grader: dict[str, Any]) -> bool:
    return bool(grader.get("passed"))


def summarize(result: dict[str, Any]) -> str:
    """Return a plain-text table of a result: scores per case, passes per grader."""
    lines = [
        f"Claude Code {result.get('claudeVersion', '?')}, "
        f"{result.get('durationSeconds', '?')} s, "
        f"about ${float(result.get('costUsd') or 0):.2f}"
        + (" (partial)" if result.get("partial") else ""),
    ]
    for case in result.get("cases", []):
        aggregates = case.get("aggregates", {})
        arms: dict[str, list[dict[str, Any]]] = case.get("arms", {})
        scores = {
            arm: sum(float(run.get("score") or 0) for run in runs) / len(runs)
            for arm, runs in arms.items()
            if runs
        }
        header = f"\n{case.get('name')}: with {scores.get('with', 0):.2f}"
        if "without" in scores:
            header += (
                f", without {scores['without']:.2f}, "
                f"delta {float(aggregates.get('delta') or 0):+.2f}"
            )
        errors = [
            run["error"] for runs in arms.values() for run in runs if run.get("error")
        ]
        if errors:
            header += f" ({len(errors)} run errors: {errors[0]})"
        lines.append(header)
        names: list[str] = []
        for runs in arms.values():
            for run in runs:
                for grader in run.get("graders", []):
                    name = str(grader.get("name"))
                    if name not in names:
                        names.append(name)
        for name in names:
            cells = []
            for arm, runs in arms.items():
                verdicts = [
                    _passed(grader)
                    for run in runs
                    for grader in run.get("graders", [])
                    if str(grader.get("name")) == name
                ]
                cells.append(f"{arm} {sum(verdicts)}/{len(verdicts)}")
            lines.append(f"  {name:<28} " + "  ".join(cells))
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    """Build, assemble, run the suite and print its table; or summarize a result."""
    parser = argparse.ArgumentParser(
        description="Run the agent evaluations in evals/ with claude plugin eval.",
        epilog="Arguments after -- go to claude plugin eval unchanged.",
    )
    parser.add_argument("--model", help="Model for the agent under test (--model)")
    parser.add_argument(
        "--judge-model",
        default=DEFAULT_JUDGE_MODEL,
        help=f"Model for the llm graders (default: {DEFAULT_JUDGE_MODEL})",
    )
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Let claude plugin eval publish its report to claude.ai "
        "(default: keep it local)",
    )
    parser.add_argument(
        "--summary",
        type=Path,
        metavar="RESULT_JSON",
        help="Print the table for an earlier run's result.json and exit",
    )
    parser.add_argument("extra", nargs="*", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.summary:
        print(summarize(json.loads(args.summary.read_text(encoding="utf-8"))), end="")
        return 0

    claude = shutil.which("claude")
    if claude is None:
        print("error: the Claude Code CLI (claude) is not on PATH", file=sys.stderr)
        return 1

    stamp = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")
    output_dir = WORK_DIR / "results" / stamp
    output_dir.mkdir(parents=True)
    try:
        with tempfile.TemporaryDirectory(prefix="evals-build-") as tmp:
            archive = build_archive(Path(tmp))
            version = assemble_plugin(archive, EVALS_DIR, WORK_DIR / "plugin")
    except EvalSetupError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Evaluating {PLUGIN} {version}; results in {output_dir}", flush=True)

    environ = dict(os.environ)
    temp_dir = eval_temp_dir(environ)
    if temp_dir is not None:
        temp_dir.mkdir(parents=True, exist_ok=True)
        environ["TMPDIR"] = str(temp_dir)
        print(f"Run directories go in {temp_dir} (see evals/README.md)", flush=True)
    command = eval_command(
        claude,
        WORK_DIR / "plugin",
        output_dir,
        model=args.model,
        judge_model=args.judge_model,
        publish=args.publish,
        extra=args.extra,
    )
    returncode = subprocess.run(
        command, cwd=REPO_ROOT, env=environ, check=False
    ).returncode
    result_file = output_dir / "result.json"
    if result_file.is_file():
        print(summarize(json.loads(result_file.read_text(encoding="utf-8"))), end="")
    return returncode


if __name__ == "__main__":
    sys.exit(main())
