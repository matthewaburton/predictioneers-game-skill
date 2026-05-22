"""Build dist/predictioneers-game.skill from source tree.

The archive layout matches what Claude Desktop / Claude.ai expect after
import:

  SKILL.md
  VERSION
  scripts/bdm_engine.py
  scripts/generate_presentation.py
  scripts/_version.py
  templates/presentation.html.j2
  references/*.md

``EXPECTED_MANIFEST`` is the source of truth for archive contents:
``validate_archive()`` fails the build if the produced zip drifts even
by one path. Adding a new runtime file therefore requires updating both
the copy logic in ``build_staging()`` and ``EXPECTED_MANIFEST``.

Version stamping:
  ``src/predictioneers_game/__init__.py`` ships a committed placeholder
  (``__version__ = "0.0.0+placeholder"``). At build time this script
  reads the base version from ``pyproject.toml``, appends the short git
  SHA and an optional ``.dirty`` marker, temporarily rewrites
  ``__init__.py`` so installed-package consumers see the same version,
  and writes ``VERSION`` and ``scripts/_version.py`` into the archive.
  The original ``__init__.py`` contents are restored in a ``finally``
  block so a clean source tree is never left mutated.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_SRC = REPO_ROOT / "skill"
PKG_SRC = REPO_ROOT / "src" / "predictioneers_game"
PKG_INIT = PKG_SRC / "__init__.py"
PYPROJECT = REPO_ROOT / "pyproject.toml"
DIST_DIR = REPO_ROOT / "dist"
OUTPUT_ARCHIVE = DIST_DIR / "predictioneers-game.skill"
ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)
ZIP_FILE_MODE = 0o644

VERSION_LINE_RE = re.compile(r'^__version__ = ".*"$', re.MULTILINE)

# Paths inside the .skill archive (must match SKILL.md references)
EXPECTED_MANIFEST = frozenset(
    {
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


def rewrite_init_version(new_version: str) -> str:
    """Replace the __version__ line in __init__.py; return the original bytes."""
    original = PKG_INIT.read_text(encoding="utf-8")
    replaced, n = VERSION_LINE_RE.subn(
        f'__version__ = "{new_version}"', original, count=1
    )
    if n != 1:
        raise RuntimeError(f"Could not find __version__ line in {PKG_INIT} to rewrite")
    PKG_INIT.write_text(replaced, encoding="utf-8")
    return original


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
    ``test_build_skill_is_reproducible`` guards.
    """
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.exists():
        output.unlink()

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

    missing = EXPECTED_MANIFEST - names
    if missing:
        raise RuntimeError(f"Archive missing paths: {sorted(missing)}")

    extra = names - EXPECTED_MANIFEST
    if extra:
        raise RuntimeError(f"Archive has unexpected paths: {sorted(extra)}")


def main() -> int:
    """Stage, archive, and validate; write the .skill to ``OUTPUT_ARCHIVE``."""
    base_version = read_base_version()
    sha, dirty = resolve_git_state()
    version = compose_version(base_version, sha, dirty)

    staging = DIST_DIR / ".skill-staging"
    original_init = rewrite_init_version(version)
    try:
        try:
            build_staging(staging, version)
            create_archive(staging, OUTPUT_ARCHIVE)
            validate_archive(OUTPUT_ARCHIVE)
        finally:
            if staging.exists():
                shutil.rmtree(staging)
    finally:
        PKG_INIT.write_text(original_init, encoding="utf-8")

    size_kb = OUTPUT_ARCHIVE.stat().st_size / 1024
    print(f"Built {OUTPUT_ARCHIVE} ({size_kb:.1f} KB)")
    print(f"Version: {version}")
    print(f"Manifest: {len(EXPECTED_MANIFEST)} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
