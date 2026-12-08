"""Tests for scripts/release_check.py, the release guard."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

READY = """# Changelog

Intro.

## [Unreleased]

## [1.2.0] - 2026-12-08

Summary.

### Added

- A thing.

## [1.1.0] - 2026-11-01

Older.
"""


@pytest.fixture(scope="module")
def release_check() -> ModuleType:
    path = REPO_ROOT / "scripts" / "release_check.py"
    spec = importlib.util.spec_from_file_location("release_check", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_ready_release_has_no_problems(release_check: ModuleType) -> None:
    assert release_check.release_problems("1.2.0", READY, "", "v1.2.0") == []


def test_release_notes_are_the_versions_section_only(release_check: ModuleType) -> None:
    notes = release_check.release_notes(READY, "1.2.0")
    assert notes == "Summary.\n\n### Added\n\n- A thing.\n"
    assert release_check.release_notes(READY, "9.9.9") is None


@pytest.mark.parametrize(
    ("version", "changelog", "status", "tag", "expected"),
    [
        ("1.2.0", READY, " M README.md\n", None, "uncommitted changes"),
        ("1.2", READY.replace("[1.2.0]", "[1.2]"), "", None, "not a version such as"),
        ("1.3.0", READY, "", None, "no section for 1.3.0"),
        (
            "1.2.0",
            READY.replace("## [1.2.0] - 2026-12-08", "## [1.2.0]"),
            "",
            None,
            "is not dated",
        ),
        (
            "1.2.0",
            READY.replace("## [Unreleased]\n", "## [Unreleased]\n\n- Pending.\n"),
            "",
            None,
            "entries under ## [Unreleased]",
        ),
        (
            "1.2.0",
            READY.replace("## [Unreleased]\n", ""),
            "",
            None,
            "no ## [Unreleased] section",
        ),
        ("1.2.0", READY, "", "v1.1.0", "does not match"),
    ],
)
def test_each_problem_is_reported(
    release_check: ModuleType,
    version: str,
    changelog: str,
    status: str,
    tag: str | None,
    expected: str,
) -> None:
    (problem,) = release_check.release_problems(version, changelog, status, tag)
    assert expected in problem


def test_the_changelog_covers_the_current_version(release_check: ModuleType) -> None:
    # The version in pyproject.toml is set when a release is cut, so the
    # changelog always has a dated section for it.
    version = release_check.project_version(REPO_ROOT / "pyproject.toml")
    changelog = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    problems = release_check.release_problems(version, changelog, "")
    assert not [p for p in problems if "Unreleased" not in p]
    assert release_check.release_notes(changelog, version)


@pytest.mark.parametrize("installed", ["1.2.0", "1.1.0"])
def test_the_marketplace_may_lag_one_release(
    release_check: ModuleType, installed: str
) -> None:
    # READY releases 1.2.0; the marketplace can't point at it until after the
    # release, so 1.1.0 is still fine.
    assert release_check.marketplace_problems(READY, installed) == []


def test_the_marketplace_may_not_lag_two_releases(release_check: ModuleType) -> None:
    older = READY + "\n## [1.0.0] - 2026-10-01\n\nFirst.\n"
    (problem,) = release_check.marketplace_problems(older, "1.0.0")
    assert "still installs 1.0.0, but 1.1.0 has been released since" in problem
    assert "make marketplace TAG=v1.1.0" in problem


@pytest.mark.parametrize(
    ("installed", "expected"),
    [
        ("9.9.9", "does not list as a release"),
        (None, "no 'predictioneers-game' entry"),
    ],
)
def test_the_marketplace_must_name_a_release(
    release_check: ModuleType, installed: str | None, expected: str
) -> None:
    (problem,) = release_check.marketplace_problems(READY, installed)
    assert expected in problem


def test_marketplace_version_reads_the_plugin_entry(
    release_check: ModuleType, tmp_path: Path
) -> None:
    path = tmp_path / "marketplace.json"
    path.write_text(
        '{"plugins": [{"name": "other", "version": "1.0.0"},'
        ' {"name": "predictioneers-game", "version": "1.1.0"}]}',
        encoding="utf-8",
    )
    assert release_check.marketplace_version(path) == "1.1.0"
    path.write_text('{"plugins": [{"name": "predictioneers-game"}]}', encoding="utf-8")
    assert release_check.marketplace_version(path) is None
    path.write_text("not json", encoding="utf-8")
    assert release_check.marketplace_version(path) is None
    assert release_check.marketplace_version(tmp_path / "missing.json") is None


def test_the_committed_marketplace_is_not_too_far_behind(
    release_check: ModuleType,
) -> None:
    changelog = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    installed = release_check.marketplace_version(release_check.MARKETPLACE)
    assert release_check.marketplace_problems(changelog, installed) == []
