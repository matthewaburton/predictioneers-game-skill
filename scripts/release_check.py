"""Check that the checked-out commit is ready to release, and write its notes.

Usage: ``python scripts/release_check.py [--tag vX.Y.Z] [--notes-to PATH]``
(``make release:check [TAG=vX.Y.Z]``).

A release needs a clean working tree, a semantic version in
``pyproject.toml`` (``[project].version``), a dated ``CHANGELOG.md``
section for that version (``## [x.y.z] - YYYY-MM-DD``), nothing left under
``## [Unreleased]``, and, with ``--tag``, a tag that names that version.
The plugin marketplace (``.claude-plugin/marketplace.json``) may lag one
release, because a release can't point it at its own archive, but not two:
the follow-up pull request the release workflow opens for the previous
release must be merged first.
Every problem is listed, and the exit code is 1 if there is any.

``--notes-to`` writes the version's changelog section, without its
heading, once the checks pass: the release workflow publishes it as the
release notes. ``AGENTS.md`` ("Releases") gives the steps to cut a release.
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
MARKETPLACE = REPO_ROOT / ".claude-plugin" / "marketplace.json"
PLUGIN = "predictioneers-game"
SEMVER = re.compile(r"\d+\.\d+\.\d+")
HEADING = re.compile(r"^## \[(?P<name>[^\]]+)\](?: - (?P<date>\S+))?\s*$", re.MULTILINE)


def project_version(pyproject: Path) -> str:
    """Return ``[project].version`` from ``pyproject.toml``."""
    with pyproject.open("rb") as handle:
        return str(tomllib.load(handle)["project"]["version"])


def changelog_sections(text: str) -> list[tuple[str, str | None, str]]:
    """Split a changelog into ``(name, date, body)`` per ``## [name]`` heading."""
    matches = list(HEADING.finditer(text))
    sections: list[tuple[str, str | None, str]] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[match.end() : end].strip("\n")
        sections.append((match["name"], match["date"], body))
    return sections


def release_notes(text: str, version: str) -> str | None:
    """Return the body of the version's section, or None if it has none."""
    for name, _date, body in changelog_sections(text):
        if name == version:
            return body.strip() + "\n"
    return None


def release_problems(
    version: str, changelog: str, tree_status: str, tag: str | None = None
) -> list[str]:
    """List why this commit can't be released as ``version``; empty if it can."""
    problems: list[str] = []
    if tree_status.strip():
        problems.append("the working tree has uncommitted changes")
    if not SEMVER.fullmatch(version):
        problems.append(
            f"pyproject.toml's version is {version!r}, not a version such as 0.7.0"
        )
    sections = {
        name: (date, body) for name, date, body in changelog_sections(changelog)
    }
    if version not in sections:
        problems.append(
            f"CHANGELOG.md has no section for {version} (## [{version}] - YYYY-MM-DD)"
        )
    else:
        date, body = sections[version]
        try:
            datetime.date.fromisoformat(date or "")
        except ValueError:
            problems.append(
                f"CHANGELOG.md's section for {version} is not dated "
                f"(## [{version}] - YYYY-MM-DD)"
            )
        if not body.strip():
            problems.append(f"CHANGELOG.md's section for {version} is empty")
    if "Unreleased" not in sections:
        problems.append(
            "CHANGELOG.md has no ## [Unreleased] section; keep an empty one on top"
        )
    elif sections["Unreleased"][1].strip():
        problems.append(
            "CHANGELOG.md has entries under ## [Unreleased]; move them into the "
            "release's section"
        )
    if tag is not None and tag != f"v{version}":
        problems.append(f"tag {tag} does not match pyproject.toml's version {version}")
    return problems


def marketplace_version(marketplace: Path) -> str | None:
    """Return the release the marketplace installs, or None if it names none."""
    try:
        data = json.loads(marketplace.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    plugins = data.get("plugins") if isinstance(data, dict) else None
    for entry in plugins if isinstance(plugins, list) else []:
        if isinstance(entry, dict) and entry.get("name") == PLUGIN:
            version = entry.get("version")
            return version if isinstance(version, str) else None
    return None


def marketplace_problems(changelog: str, installed: str | None) -> list[str]:
    """List why the marketplace is too far behind; empty if it is not.

    It may install the newest dated release or the one before it: a
    release commit can't point the marketplace at its own archive.
    """
    if installed is None:
        return [
            f".claude-plugin/marketplace.json has no {PLUGIN!r} entry with a version"
        ]
    releases = [
        name
        for name, date, _body in changelog_sections(changelog)
        if name != "Unreleased" and date
    ]
    if installed in releases[:2]:
        return []
    if installed not in releases:
        return [
            f"the plugin marketplace installs {installed}, which CHANGELOG.md "
            "does not list as a release"
        ]
    behind = releases[1]
    return [
        f"the plugin marketplace still installs {installed}, but {behind} has "
        f"been released since: merge the pull request that points it at "
        f"v{behind}, or run make marketplace TAG=v{behind} and commit, first"
    ]


def _tree_status() -> str:
    result = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check that the checked-out commit is ready to release."
    )
    parser.add_argument("--tag", help="the release tag, e.g. v0.7.0")
    parser.add_argument(
        "--notes-to", type=Path, help="write the version's changelog section here"
    )
    args = parser.parse_args(argv)

    version = project_version(REPO_ROOT / "pyproject.toml")
    changelog = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    problems = release_problems(version, changelog, _tree_status(), args.tag)
    problems += marketplace_problems(changelog, marketplace_version(MARKETPLACE))
    for problem in problems:
        print(f"release:check: {problem}", file=sys.stderr)
    if problems:
        return 1
    if args.notes_to is not None:
        notes = release_notes(changelog, version)
        assert notes is not None  # release_problems checked the section
        args.notes_to.write_text(notes, encoding="utf-8")
    print(f"release:check: {version} is ready")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
