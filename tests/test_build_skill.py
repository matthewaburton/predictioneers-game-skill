"""Tests for skill archive build."""

from __future__ import annotations

import re
import subprocess
import sys
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BUILD_SCRIPT = REPO_ROOT / "scripts" / "build_skill.py"
ARCHIVE = REPO_ROOT / "dist" / "predictioneers-game.skill"
PKG_INIT = REPO_ROOT / "src" / "predictioneers_game" / "__init__.py"

EXPECTED = {
    "LICENSE",
    "SKILL.md",
    "VERSION",
    "scripts/bdm_engine.py",
    "scripts/generate_presentation.py",
    "scripts/_version.py",
    "templates/presentation.html.j2",
    "references/content-schema.md",
    "references/methodology.md",
    "references/presentation-guide.md",
}

VERSION_RE = re.compile(r"^\d+\.\d+\.\d+\+(?:nogit|[0-9a-f]+(?:\.dirty)?)$")


def _run_build() -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(BUILD_SCRIPT)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def test_build_skill_script() -> None:
    result = _run_build()
    assert result.returncode == 0, result.stderr
    assert ARCHIVE.is_file()

    with zipfile.ZipFile(ARCHIVE, "r") as zf:
        names = set(zf.namelist())
    assert names == EXPECTED


def test_build_skill_is_reproducible() -> None:
    result = _run_build()
    assert result.returncode == 0, result.stderr
    assert ARCHIVE.is_file()
    first_build = ARCHIVE.read_bytes()

    result = _run_build()
    assert result.returncode == 0, result.stderr
    assert ARCHIVE.read_bytes() == first_build


def test_build_skill_writes_version() -> None:
    result = _run_build()
    assert result.returncode == 0, result.stderr

    with zipfile.ZipFile(ARCHIVE, "r") as zf:
        version_text = zf.read("VERSION").decode("utf-8").strip()
        version_module = zf.read("scripts/_version.py").decode("utf-8")

    assert VERSION_RE.match(version_text), f"Unexpected version string: {version_text}"
    assert f'SKILL_VERSION = "{version_text}"' in version_module
    assert "__version__ = SKILL_VERSION" in version_module


def test_build_skill_restores_placeholder() -> None:
    before = PKG_INIT.read_bytes()
    result = _run_build()
    assert result.returncode == 0, result.stderr
    after = PKG_INIT.read_bytes()
    assert before == after, (
        "build_skill.py did not restore __init__.py to its original contents"
    )
