"""Tests for skill archive build.

Every test builds into a temporary directory through ``--out-dir``, so a
test run never touches ``dist/`` or the source tree.
"""

from __future__ import annotations

import hashlib
import re
import zipfile
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
ARCHIVE_NAME = "predictioneers-game.skill"

# A literal copy of build_skill.EXPECTED_MANIFEST, kept separate on purpose:
# a change to the manifest has to be made here too, so it cannot slip in.
EXPECTED = {
    "LICENSE",
    "SKILL.md",
    "VERSION",
    "assets/example-spec.json",
    "scripts/bdm_engine.py",
    "scripts/generate_presentation.py",
    "scripts/run_model.py",
    "scripts/_version.py",
    "templates/presentation.html.j2",
    "references/content-schema.md",
    "references/methodology.md",
    "references/presentation-guide.md",
}

VERSION_RE = re.compile(r"^\d+\.\d+\.\d+\+(?:nogit|[0-9a-f]+(?:\.dirty)?)$")


def _tree_digest(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    }


def test_build_skill_script(built_archive: Path) -> None:
    with zipfile.ZipFile(built_archive, "r") as zf:
        names = set(zf.namelist())
    assert names == EXPECTED
    # Nothing but the archive is left behind: staging lives in a temp dir.
    assert [p.name for p in built_archive.parent.iterdir()] == [ARCHIVE_NAME]


def test_build_skill_is_reproducible(
    built_archive: Path, tmp_path: Path, build_into: Callable[[Path], Path]
) -> None:
    assert build_into(tmp_path).read_bytes() == built_archive.read_bytes()


def test_build_skill_writes_version(built_archive: Path) -> None:
    with zipfile.ZipFile(built_archive, "r") as zf:
        version_text = zf.read("VERSION").decode("utf-8").strip()
        version_module = zf.read("scripts/_version.py").decode("utf-8")

    assert VERSION_RE.match(version_text), f"Unexpected version string: {version_text}"
    assert f'SKILL_VERSION = "{version_text}"' in version_module
    assert "__version__ = SKILL_VERSION" in version_module


def test_build_skill_leaves_the_source_tree_alone(
    tmp_path: Path, build_into: Callable[[Path], Path]
) -> None:
    src = REPO_ROOT / "src"
    before = _tree_digest(src)
    build_into(tmp_path)
    assert _tree_digest(src) == before


def test_failed_build_keeps_the_previous_archive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, build_skill_module: ModuleType
) -> None:
    previous = tmp_path / ARCHIVE_NAME
    previous.write_bytes(b"previous build")

    def broken_zip(staging: Path, output: Path) -> None:
        output.write_bytes(b"half a zip")
        raise OSError("disk full")

    monkeypatch.setattr(build_skill_module, "_write_zip", broken_zip)
    with pytest.raises(OSError, match="disk full"):
        build_skill_module.build(tmp_path)

    assert previous.read_bytes() == b"previous build"
    assert [p.name for p in tmp_path.iterdir()] == [ARCHIVE_NAME]
