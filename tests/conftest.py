"""Shared fixtures: the built skill archive and the golden-file switch."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
BUILD_SCRIPT = REPO_ROOT / "scripts" / "build_skill.py"
ARCHIVE_NAME = "predictioneers-game.skill"


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--update-golden",
        action="store_true",
        help="Rewrite tests/fixtures/golden/*.json from the current engine "
        "instead of comparing against them. Use only for intended changes.",
    )


@pytest.fixture(scope="session")
def update_golden(request: pytest.FixtureRequest) -> bool:
    return bool(request.config.getoption("--update-golden"))


def run_build(out_dir: Path) -> Path:
    """Build the archive into ``out_dir`` the way ``make build`` does."""
    result = subprocess.run(
        [sys.executable, str(BUILD_SCRIPT), "--out-dir", str(out_dir)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    archive = out_dir / ARCHIVE_NAME
    assert archive.is_file()
    return archive


@pytest.fixture(scope="session")
def build_into() -> Callable[[Path], Path]:
    """The build itself, for tests that need a fresh archive."""
    return run_build


@pytest.fixture(scope="session")
def built_archive(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return run_build(tmp_path_factory.mktemp("build"))


@pytest.fixture(scope="session")
def build_skill_module() -> ModuleType:
    """Import scripts/build_skill.py, which is not part of the package."""
    spec = importlib.util.spec_from_file_location("build_skill", BUILD_SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
