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
