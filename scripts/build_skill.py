"""Build predictioneers-game.skill from the source tree.

Usage: ``python scripts/build_skill.py [--out-dir DIR]`` (default ``dist/``).

The archive layout matches what Claude Desktop / Claude.ai expect after
import:

  LICENSE
  SKILL.md
  VERSION
  assets/example-spec.json
  scripts/bdm_engine.py
  scripts/generate_presentation.py
  scripts/run_model.py
  scripts/_version.py
  templates/presentation.html.j2
  references/*.md

``EXPECTED_MANIFEST`` is the source of truth for archive contents:
``validate_archive()`` fails the build if the produced zip drifts even
by one path. Adding a new runtime file therefore requires updating both
the copy logic in ``build_staging()`` and ``EXPECTED_MANIFEST``.

Version stamping:
  The build reads the base version from ``pyproject.toml``, appends the
  short git SHA and an optional ``.dirty`` marker, and writes the result
  to ``VERSION`` and ``scripts/_version.py`` inside the archive. It never
  writes to the source tree: it stages in a temporary directory and
  writes the archive to a temporary file that replaces the output in one
  step, so concurrent builds cannot leave ``src/`` stamped and a failed
  build leaves the previous archive in place.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_SRC = REPO_ROOT / "skill"
PKG_SRC = REPO_ROOT / "src" / "predictioneers_game"
EXAMPLE_SPEC = REPO_ROOT / "examples" / "sample" / "spec.json"
PYPROJECT = REPO_ROOT / "pyproject.toml"
DIST_DIR = REPO_ROOT / "dist"
ARCHIVE_NAME = "predictioneers-game.skill"
ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)
ZIP_FILE_MODE = 0o644

# Paths inside the .skill archive (must match SKILL.md references)
EXPECTED_MANIFEST = frozenset(
    {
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
)


def _copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def read_base_version() -> str:
    """Return the [project] version field from pyproject.toml."""
    with PYPROJECT.open("rb") as f:
        data = tomllib.load(f)
    version = data["project"]["version"]
    if not isinstance(version, str):
        raise RuntimeError("pyproject.toml [project].version must be a string")
    return version


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


def resolve_git_state() -> tuple[str, bool]:
    """Return (short_sha, dirty).

    Falls back to ("nogit", False) when git is unavailable or the source
    tree isn't a repository -- the build must still work in environments
    that only ever see an unpacked tarball.
    """
    try:
        sha_proc = _git("rev-parse", "--short=7", "HEAD")
    except FileNotFoundError:
        return ("nogit", False)
    if sha_proc.returncode != 0:
        return ("nogit", False)
    sha = sha_proc.stdout.strip()
    if not sha:
        return ("nogit", False)

    # `git diff --quiet` exits 1 when the worktree differs from HEAD;
    # `--cached` covers staged-but-not-committed changes. Either makes
    # the tree dirty for our purposes.
    dirty = False
    for diff_args in (("diff", "--quiet"), ("diff", "--cached", "--quiet")):
        proc = _git(*diff_args)
        if proc.returncode == 1:
            dirty = True
            break
        if proc.returncode not in (0, 1):
            # Anything else is an unexpected git failure; treat as
            # nogit rather than guessing.
            return ("nogit", False)
    return (sha, dirty)


def compose_version(base: str, sha: str, dirty: bool) -> str:
    suffix = sha if not dirty else f"{sha}.dirty"
    return f"{base}+{suffix}"


def build_staging(staging: Path, version: str) -> None:
    """Populate staging directory with archive layout."""
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)

    _copy_file(REPO_ROOT / "LICENSE", staging / "LICENSE")
    _copy_file(SKILL_SRC / "SKILL.md", staging / "SKILL.md")

    refs_src = SKILL_SRC / "references"
    for ref in refs_src.glob("*.md"):
        _copy_file(ref, staging / "references" / ref.name)

    _copy_file(PKG_SRC / "bdm_engine.py", staging / "scripts" / "bdm_engine.py")
    _copy_file(
        PKG_SRC / "generate_presentation.py",
        staging / "scripts" / "generate_presentation.py",
    )
    _copy_file(PKG_SRC / "run_model.py", staging / "scripts" / "run_model.py")
    _copy_file(EXAMPLE_SPEC, staging / "assets" / "example-spec.json")

    _copy_file(
        PKG_SRC / "templates" / "presentation.html.j2",
        staging / "templates" / "presentation.html.j2",
    )

    _write_text(staging / "VERSION", f"{version}\n")
    _write_text(
        staging / "scripts" / "_version.py",
        f'SKILL_VERSION = "{version}"\n__version__ = SKILL_VERSION\n',
    )


def create_archive(staging: Path, output: Path) -> None:
    """Zip ``staging`` into ``output`` with byte-for-byte reproducible metadata.

    Uses explicit ``ZipInfo`` entries with a fixed ``ZIP_TIMESTAMP`` and
    explicit Unix mode bits so that two builds of the same source tree
    produce identical archive bytes. This is what
    ``test_build_skill_is_reproducible`` guards. The zip is written to a
    temporary file beside ``output`` and moved into place only once it is
    complete, so a failed build never removes the previous archive.
    """
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, partial_name = tempfile.mkstemp(
        prefix=f".{output.name}.", suffix=".partial", dir=output.parent
    )
    os.close(fd)
    partial = Path(partial_name)
    try:
        _write_zip(staging, partial)
        partial.replace(output)
    finally:
        partial.unlink(missing_ok=True)


def _write_zip(staging: Path, output: Path) -> None:
    with zipfile.ZipFile(
        output,
        "w",
        compression=zipfile.ZIP_DEFLATED,
        compresslevel=9,
    ) as zf:
        for path in sorted(staging.rglob("*")):
            if path.is_file():
                arcname = path.relative_to(staging).as_posix()
                info = zipfile.ZipInfo(arcname, ZIP_TIMESTAMP)
                # create_system = 3 marks the archive as Unix-origin so
                # the external_attr high bits below are interpreted as
                # Unix mode bits by extractors.
                info.create_system = 3
                info.compress_type = zipfile.ZIP_DEFLATED
                # ZIP's external_attr packs Unix mode bits into the high
                # 16 bits (the low 16 bits are MS-DOS attribute flags
                # that we leave as zero). Every entry ships at the same
                # readable-but-not-executable mode -- scripts are always
                # invoked through an explicit interpreter, never run as
                # ./script.py.
                info.external_attr = (ZIP_FILE_MODE & 0xFFFF) << 16
                zf.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)


def validate_archive(archive: Path) -> None:
    """Verify archive contains exactly the expected runtime paths."""
    with zipfile.ZipFile(archive, "r") as zf:
        names = frozenset(zf.namelist())
    _check_manifest(names)


def _check_manifest(names: frozenset[str]) -> None:
    missing = EXPECTED_MANIFEST - names
    if missing:
        raise RuntimeError(f"Archive missing paths: {sorted(missing)}")

    extra = names - EXPECTED_MANIFEST
    if extra:
        raise RuntimeError(f"Archive has unexpected paths: {sorted(extra)}")


def build(out_dir: Path) -> tuple[Path, str]:
    """Build and validate the archive in ``out_dir``; return (path, version)."""
    base_version = read_base_version()
    sha, dirty = resolve_git_state()
    version = compose_version(base_version, sha, dirty)
    output = out_dir / ARCHIVE_NAME

    with tempfile.TemporaryDirectory(prefix="skill-staging-") as tmp:
        staging = Path(tmp) / "skill"
        build_staging(staging, version)
        validate_staging(staging)
        create_archive(staging, output)
    validate_archive(output)
    return output, version


def validate_staging(staging: Path) -> None:
    """Fail before writing anything if the staged layout drifts."""
    names = frozenset(
        path.relative_to(staging).as_posix()
        for path in staging.rglob("*")
        if path.is_file()
    )
    _check_manifest(names)


def main(argv: list[str] | None = None) -> int:
    """Stage, archive, and validate; write the .skill into ``--out-dir``."""
    parser = argparse.ArgumentParser(
        description="Build predictioneers-game.skill from the source tree."
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DIST_DIR,
        help=f"Directory for {ARCHIVE_NAME} (default: dist/)",
    )
    args = parser.parse_args(argv)
    output, version = build(args.out_dir)

    size_kb = output.stat().st_size / 1024
    print(f"Built {output} ({size_kb:.1f} KB)")
    print(f"Version: {version}")
    print(f"Manifest: {len(EXPECTED_MANIFEST)} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
