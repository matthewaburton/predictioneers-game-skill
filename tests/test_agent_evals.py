"""Tests for the agent-eval suite in evals/ and scripts/run_agent_evals.py.

The suite itself runs only on demand (``make evals``), because every case is a
paid model run. These tests check, for free, what ``claude plugin eval`` would
otherwise reject only when it starts: the case and grader files, and the
plugin the script assembles from the built archive.
"""

from __future__ import annotations

import importlib.util
import json
import re
import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import yaml

from predictioneers_game.run_model import build_model

REPO_ROOT = Path(__file__).resolve().parent.parent
EVALS = REPO_ROOT / "evals"

# The frontmatter keys `claude plugin eval` accepts (it rejects unknown keys).
PROMPT_KEYS = {
    "name",
    "description",
    "tags",
    "plugins",
    "runs",
    "expected_outcome",
    "model",
    "max_turns",
    "timeout_seconds",
    "allowed_tools",
    "disallowed_tools",
    "append_system_prompt",
    "env",
    "schema_version",
}
GRADER_KEYS = {
    "regex": {"pattern", "flags", "match", "target"},
    "tool_used": {"tool", "input_match", "min", "max"},
    "tool_order": {"before", "after"},
    "file_exists": {"path", "exists"},
    "llm": {"criteria", "focus"},
    "baseline": {"baseline_file", "criteria"},
}
COMMON_GRADER_KEYS = {"type", "weight", "arm"}
# Tools a run gets only when the operator grants them with --allow-tools.
GATED_TOOLS = {"Bash", "Write", "Edit", "WebFetch", "WebSearch"}


@pytest.fixture(scope="module")
def evals_script() -> ModuleType:
    path = REPO_ROOT / "scripts" / "run_agent_evals.py"
    spec = importlib.util.spec_from_file_location("run_agent_evals", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _front_matter(path: Path) -> tuple[dict[str, Any], str]:
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n"), f"{path} has no frontmatter"
    head, _, body = text[4:].partition("\n---\n")
    data = yaml.safe_load(head) or {}
    assert isinstance(data, dict), f"{path} frontmatter is not a mapping"
    return data, body


def _cases() -> list[Path]:
    return sorted(path.parent for path in EVALS.glob("*/prompt.md"))


def test_the_suite_has_cases() -> None:
    names = {case.name for case in _cases()}
    assert {"full-analysis-unattended", "cant-call-it", "no-disagreement"} <= names
    assert any(name.startswith("trigger-") for name in names)


@pytest.mark.parametrize("case", _cases(), ids=lambda path: path.name)
def test_case_prompt_is_well_formed(case: Path, evals_script: ModuleType) -> None:
    meta, body = _front_matter(case / "prompt.md")
    assert set(meta) <= PROMPT_KEYS, set(meta) - PROMPT_KEYS
    assert body.strip(), "the prompt body is empty"
    assert 1 <= meta.get("runs", 3) <= 50
    assert meta.get("max_turns", 10) <= 200
    assert meta.get("timeout_seconds", 300) <= 3600
    assert meta.get("tags"), "every case needs a tag, for --tag selection"
    tools = set(meta.get("allowed_tools", []))
    assert "Skill" in tools, "without the Skill tool the skill can't load"
    ungranted = (tools & GATED_TOOLS) - set(evals_script.GRANTED_TOOLS)
    assert not ungranted, f"run_agent_evals.py doesn't grant {sorted(ungranted)}"


def _confirmed_specs() -> list[tuple[str, str]]:
    found = []
    for case in _cases():
        _, body = _front_matter(case / "prompt.md")
        found += [
            (case.name, block)
            for block in re.findall(r"```json\n(.*?)\n```", body, re.S)
        ]
    return found


@pytest.mark.parametrize(
    ("case", "block"), _confirmed_specs(), ids=[name for name, _ in _confirmed_specs()]
)
def test_a_confirmed_spec_passes_the_runners_checks(case: str, block: str) -> None:
    # A case that hands the agent a spec the runner refuses makes it invent
    # "confirmed" inputs, so the case would measure the improvising instead.
    build_model(json.loads(block))


CASE_YAML_KEYS = {
    "schema_version",
    "name",
    "description",
    "tags",
    "plugins",
    "runs",
    "expected_outcome",
    "context",
    "execution",
    "graders",
}
CONTEXT_KEYS = {"scaffold_script", "history_file", "add_dirs"}


@pytest.mark.parametrize(
    "case_yaml", sorted(EVALS.glob("*/case.yaml")), ids=lambda path: path.parent.name
)
def test_case_yaml_is_well_formed(case_yaml: Path) -> None:
    data = yaml.safe_load(case_yaml.read_text(encoding="utf-8"))
    assert set(data) <= CASE_YAML_KEYS, set(data) - CASE_YAML_KEYS
    assert data["schema_version"] == "1.1"
    assert data["name"] == case_yaml.parent.name
    context = data.get("context", {})
    assert set(context) <= CONTEXT_KEYS, set(context) - CONTEXT_KEYS
    if "scaffold_script" in context:
        script = case_yaml.parent / context["scaffold_script"]
        assert script.is_file(), f"missing {script.name}"
        assert script.stat().st_mode & 0o111, f"{script.name} is not executable"


@pytest.mark.parametrize("case", _cases(), ids=lambda path: path.name)
def test_case_graders_are_well_formed(case: Path) -> None:
    graders = sorted((case / "graders").glob("*.md"))
    assert graders, "a case needs at least one grader"
    for grader in graders:
        meta, body = _front_matter(grader)
        kind = meta.get("type")
        assert kind in GRADER_KEYS, f"{grader.name}: unknown type {kind!r}"
        allowed = COMMON_GRADER_KEYS | GRADER_KEYS[kind]
        assert set(meta) <= allowed, f"{grader.name}: {set(meta) - allowed}"
        assert meta.get("arm", "both") in {"both", "with-only"}
        assert float(meta.get("weight", 1)) > 0
        if kind == "llm":
            assert body.strip() or meta.get("criteria"), f"{grader.name}: no criteria"
        if kind == "regex":
            assert meta.get("pattern"), f"{grader.name}: no pattern"
            assert "(?i)" not in meta["pattern"], "use flags: i, not (?i)"


def test_assemble_plugin_lays_out_the_archive_and_suite(
    evals_script: ModuleType, built_archive: Path, tmp_path: Path
) -> None:
    suite = tmp_path / "evals"
    (suite / "a-case" / "graders").mkdir(parents=True)
    (suite / "a-case" / "prompt.md").write_text("---\ntags: [x]\n---\nHi\n")
    (suite / "results" / "old").mkdir(parents=True)
    plugin = tmp_path / "plugin"
    plugin.mkdir()
    (plugin / "stale.txt").write_text("left from an earlier run")

    version = evals_script.assemble_plugin(built_archive, suite, plugin)

    with zipfile.ZipFile(built_archive) as zf:
        assert version == zf.read("VERSION").decode().strip()
        for name in zf.namelist():
            assert (plugin / name).is_file(), name
    manifest = json.loads((plugin / ".claude-plugin" / "plugin.json").read_text())
    assert manifest["name"] == "predictioneers-game"
    assert manifest["version"] == version
    assert (plugin / "evals" / "a-case" / "prompt.md").is_file()
    assert not (plugin / "evals" / "results").exists()
    assert not (plugin / "stale.txt").exists()


def test_eval_command_keeps_the_report_local_by_default(
    evals_script: ModuleType, tmp_path: Path
) -> None:
    command = evals_script.eval_command("claude", tmp_path / "p", tmp_path / "out")
    assert command[:4] == ["claude", "plugin", "eval", str(tmp_path / "p")]
    assert "--no-publish" in command
    assert "--scaffold" in command
    assert command[command.index("--threshold") + 1] == "0"
    start = command.index("--allow-tools") + 1
    assert command[start : start + 3] == ["Bash", "Write", "Edit"]
    assert "--model" not in command
    assert command[command.index("--judge-model") + 1] == "sonnet"

    published = evals_script.eval_command(
        "claude",
        tmp_path / "p",
        tmp_path / "out",
        model="claude-sonnet-5-5",
        judge_model="opus",
        publish=True,
        extra=["--tag", "trigger"],
    )
    assert "--no-publish" not in published
    assert published[published.index("--model") + 1] == "claude-sonnet-5-5"
    assert published[published.index("--judge-model") + 1] == "opus"
    assert published[-2:] == ["--tag", "trigger"]


def test_eval_runs_get_a_temp_dir_their_sandbox_can_write(
    evals_script: ModuleType, tmp_path: Path
) -> None:
    cache = tmp_path / "cache"
    expected = cache / "predictioneers-game-evals" / "tmp"
    for tmpdir in (None, "/tmp", "/tmp/sub", "/var/tmp/x", "/dev/shm"):
        environ = {"XDG_CACHE_HOME": str(cache)}
        if tmpdir is not None:
            environ["TMPDIR"] = tmpdir
        assert evals_script.eval_temp_dir(environ) == expected, tmpdir
    # macOS gives each user a temp directory outside the denied ones.
    assert evals_script.eval_temp_dir({"TMPDIR": "/var/folders/ab/xyz/T"}) is None


def test_summarize_reports_scores_per_arm_and_grader(evals_script: ModuleType) -> None:
    def run(score: float, verdicts: dict[str, bool]) -> dict[str, Any]:
        return {
            "score": score,
            "error": None,
            "graders": [{"name": n, "passed": p} for n, p in verdicts.items()],
        }

    result = {
        "claudeVersion": "2.1.340",
        "durationSeconds": 12,
        "costUsd": 0.5,
        "cases": [
            {
                "name": "trigger-named",
                "aggregates": {"score": 0.75, "delta": 0.5},
                "arms": {
                    "with": [run(1.0, {"fired": True}), run(0.5, {"fired": False})],
                    "without": [run(0.0, {"fired": False}), run(0.5, {"fired": False})],
                },
            }
        ],
    }
    text = evals_script.summarize(result)
    assert "trigger-named: with 0.75, without 0.25, delta +0.50" in text
    assert "with 1/2  without 0/2" in text
