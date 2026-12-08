"""Point the Claude Code plugin marketplace at a published release.

Usage: ``python scripts/update_marketplace.py vX.Y.Z [--sha256 HEX]``
(``make marketplace TAG=vX.Y.Z``).

``.claude-plugin/marketplace.json`` lets Claude Code install the skill as a
plugin, straight from a GitHub release archive pinned by its SHA-256. The
archive records the commit it was built from, so a release commit can't
carry its own archive's digest: once the release workflow has published,
this script downloads the archive and its ``.sha256`` file, checks that they
agree and that the archive is the version named, and rewrites the entry's
version, URL and digest. ``--sha256`` uses the given digest instead of
downloading anything. ``AGENTS.md`` ("Releases") gives the release steps.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
MARKETPLACE = REPO_ROOT / ".claude-plugin" / "marketplace.json"
REPOSITORY = "matthewaburton/predictioneers-game-skill"
PLUGIN = "predictioneers-game"
SEMVER = re.compile(r"\d+\.\d+\.\d+")
DIGEST = re.compile(r"[0-9a-f]{64}")


class MarketplaceError(Exception):
    """The release or the marketplace file is not what the update expects."""


def parse_tag(tag: str) -> str:
    """Return the version a ``vX.Y.Z`` (or bare ``X.Y.Z``) tag names."""
    version = tag.removeprefix("v")
    if not SEMVER.fullmatch(version):
        msg = f"{tag!r} is not a release tag (vX.Y.Z)"
        raise MarketplaceError(msg)
    return version


def archive_name(version: str) -> str:
    """Return the file name the release workflow gives the version's archive."""
    return f"{PLUGIN}-v{version}.skill"


def archive_url(version: str) -> str:
    """Return the download URL of the version's archive on GitHub."""
    return (
        f"https://github.com/{REPOSITORY}/releases/download/"
        f"v{version}/{archive_name(version)}"
    )


def fetch(url: str) -> bytes:
    """Download ``url``, following GitHub's redirect to its file storage."""
    with urllib.request.urlopen(url, timeout=60) as response:
        return response.read()


def published_digest(version: str, get: Callable[[str], bytes] = fetch) -> str:
    """Return the SHA-256 of the version's published archive, after checks.

    The archive must hash to the digest in its ``.sha256`` file, and its
    ``VERSION`` file must name ``version`` (``X.Y.Z+<commit>``).
    """
    url = archive_url(version)
    archive = get(url)
    digest = hashlib.sha256(archive).hexdigest()
    sidecar = get(url + ".sha256").decode("utf-8").split()
    if not sidecar or sidecar[0] != digest:
        published = sidecar[0] if sidecar else "nothing"
        msg = f"the archive hashes to {digest}, but its .sha256 file says {published}"
        raise MarketplaceError(msg)
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            built = bundle.read("VERSION").decode("utf-8").strip()
    except (zipfile.BadZipFile, KeyError) as error:
        msg = f"{archive_name(version)} is not a skill archive: {error}"
        raise MarketplaceError(msg) from error
    if built.split("+")[0] != version:
        msg = f"{archive_name(version)} says it is version {built}, not {version}"
        raise MarketplaceError(msg)
    return digest


def point_at(marketplace: dict[str, Any], version: str, digest: str) -> None:
    """Point the plugin's entry at the version's archive, in place."""
    if not DIGEST.fullmatch(digest):
        msg = f"{digest!r} is not a SHA-256 digest (64 lowercase hex digits)"
        raise MarketplaceError(msg)
    entries = [
        entry
        for entry in marketplace.get("plugins", [])
        if isinstance(entry, dict) and entry.get("name") == PLUGIN
    ]
    if len(entries) != 1:
        msg = f"the marketplace has {len(entries)} entries named {PLUGIN!r}, not 1"
        raise MarketplaceError(msg)
    entries[0]["version"] = version
    entries[0]["source"] = {
        "source": "archive",
        "url": archive_url(version),
        "sha256": digest,
    }


def dump(marketplace: dict[str, Any]) -> str:
    """Return the marketplace file's text, in the one committed format."""
    return json.dumps(marketplace, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Point the plugin marketplace at a published release."
    )
    parser.add_argument("tag", help="the published release, vX.Y.Z")
    parser.add_argument(
        "--sha256", help="use this archive digest instead of downloading"
    )
    parser.add_argument(
        "--file", type=Path, default=MARKETPLACE, help=argparse.SUPPRESS
    )
    args = parser.parse_args(argv)
    try:
        version = parse_tag(args.tag)
        marketplace = json.loads(args.file.read_text(encoding="utf-8"))
        digest = args.sha256 or published_digest(version)
        point_at(marketplace, version, digest)
    except (MarketplaceError, OSError, json.JSONDecodeError) as error:
        print(f"update_marketplace: {error}", file=sys.stderr)
        return 1
    args.file.write_text(dump(marketplace), encoding="utf-8")
    print(f"{args.file.name} now installs {archive_name(version)} ({digest})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
