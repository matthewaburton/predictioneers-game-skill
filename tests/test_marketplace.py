"""Tests for the Claude Code plugin marketplace and scripts/update_marketplace.py."""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import re
import tomllib
import zipfile
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
MARKETPLACE = REPO_ROOT / ".claude-plugin" / "marketplace.json"


@pytest.fixture(scope="module")
def update() -> ModuleType:
    path = REPO_ROOT / "scripts" / "update_marketplace.py"
    spec = importlib.util.spec_from_file_location("update_marketplace", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _version_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _entry(marketplace: dict) -> dict:
    (entry,) = marketplace["plugins"]
    return entry


def _skill_archive(version: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        bundle.writestr("SKILL.md", "---\nname: predictioneers-game\n---\n")
        bundle.writestr("VERSION", f"{version}+abc1234\n")
    return buffer.getvalue()


def _fake_release(version: str, archive: bytes, sidecar: str | None = None):
    digest = hashlib.sha256(archive).hexdigest()
    sidecar = (
        f"{digest}  predictioneers-game-v{version}.skill\n"
        if sidecar is None
        else sidecar
    )
    base = (
        "https://github.com/matthewaburton/predictioneers-game-skill/releases/"
        f"download/v{version}/predictioneers-game-v{version}.skill"
    )
    files = {base: archive, base + ".sha256": sidecar.encode("utf-8")}
    return files.__getitem__, digest


def test_committed_marketplace_installs_a_released_archive(update: ModuleType) -> None:
    marketplace = json.loads(MARKETPLACE.read_text(encoding="utf-8"))
    assert marketplace["name"] == "predictioneers-game-skill"
    assert marketplace["owner"]["name"]
    entry = _entry(marketplace)
    skill_md = (REPO_ROOT / "skill" / "SKILL.md").read_text(encoding="utf-8")
    skill_name = re.search(r"^name:\s*(\S+)\s*$", skill_md, re.MULTILINE)
    assert skill_name is not None
    assert entry["name"] == skill_name[1] == update.PLUGIN
    assert update.SEMVER.fullmatch(entry["version"])
    assert entry["source"] == {
        "source": "archive",
        "url": update.archive_url(entry["version"]),
        "sha256": entry["source"]["sha256"],
    }
    assert update.DIGEST.fullmatch(entry["source"]["sha256"])
    assert "unofficial" in entry["description"].lower()


def test_marketplace_is_not_ahead_of_the_project_version() -> None:
    # The entry names a published release, so it can lag the version being
    # prepared but never lead it.
    marketplace = json.loads(MARKETPLACE.read_text(encoding="utf-8"))
    with (REPO_ROOT / "pyproject.toml").open("rb") as handle:
        project = tomllib.load(handle)["project"]["version"]
    assert _version_tuple(_entry(marketplace)["version"]) <= _version_tuple(project)


def test_committed_marketplace_is_in_the_script_format(update: ModuleType) -> None:
    text = MARKETPLACE.read_text(encoding="utf-8")
    assert text == update.dump(json.loads(text))


@pytest.mark.parametrize("tag", ["v0.7", "0.7.1-rc1", "release-0.7.1", ""])
def test_parse_tag_refuses_non_release_tags(update: ModuleType, tag: str) -> None:
    with pytest.raises(update.MarketplaceError):
        update.parse_tag(tag)


def test_parse_tag_accepts_tags_and_bare_versions(update: ModuleType) -> None:
    assert update.parse_tag("v0.7.1") == update.parse_tag("0.7.1") == "0.7.1"


def test_published_digest_checks_the_sidecar_and_version(update: ModuleType) -> None:
    get, digest = _fake_release("0.7.1", _skill_archive("0.7.1"))
    assert update.published_digest("0.7.1", get) == digest


def test_published_digest_refuses_a_mismatched_sidecar(update: ModuleType) -> None:
    get, _digest = _fake_release("0.7.1", _skill_archive("0.7.1"), "0" * 64 + "  x\n")
    with pytest.raises(update.MarketplaceError, match=r"\.sha256 file says"):
        update.published_digest("0.7.1", get)


def test_published_digest_refuses_another_versions_archive(update: ModuleType) -> None:
    get, _digest = _fake_release("0.7.1", _skill_archive("0.7.0"))
    with pytest.raises(update.MarketplaceError, match=r"version 0\.7\.0"):
        update.published_digest("0.7.1", get)


def test_published_digest_refuses_a_non_archive(update: ModuleType) -> None:
    get, _digest = _fake_release("0.7.1", b"not a zip")
    with pytest.raises(update.MarketplaceError, match="not a skill archive"):
        update.published_digest("0.7.1", get)


def test_point_at_changes_only_the_entry_source_and_version(update: ModuleType) -> None:
    marketplace = json.loads(MARKETPLACE.read_text(encoding="utf-8"))
    before = json.loads(json.dumps(marketplace))
    update.point_at(marketplace, "9.9.9", "a" * 64)
    entry, old = _entry(marketplace), _entry(before)
    assert entry["version"] == "9.9.9"
    assert entry["source"] == {
        "source": "archive",
        "url": update.archive_url("9.9.9"),
        "sha256": "a" * 64,
    }
    assert {k: v for k, v in entry.items() if k not in {"version", "source"}} == {
        k: v for k, v in old.items() if k not in {"version", "source"}
    }
    assert {k: v for k, v in marketplace.items() if k != "plugins"} == {
        k: v for k, v in before.items() if k != "plugins"
    }


@pytest.mark.parametrize("digest", ["A" * 64, "a" * 63, "not-hex" * 9])
def test_point_at_refuses_a_malformed_digest(update: ModuleType, digest: str) -> None:
    marketplace = json.loads(MARKETPLACE.read_text(encoding="utf-8"))
    with pytest.raises(update.MarketplaceError, match="not a SHA-256"):
        update.point_at(marketplace, "0.7.1", digest)


def test_point_at_needs_exactly_one_entry(update: ModuleType) -> None:
    with pytest.raises(update.MarketplaceError, match="0 entries"):
        update.point_at({"plugins": []}, "0.7.1", "a" * 64)


def test_main_with_a_digest_rewrites_the_file(
    update: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "marketplace.json"
    target.write_text(MARKETPLACE.read_text(encoding="utf-8"), encoding="utf-8")
    code = update.main(["v9.9.9", "--sha256", "b" * 64, "--file", str(target)])
    assert code == 0
    written = json.loads(target.read_text(encoding="utf-8"))
    assert _entry(written)["source"]["sha256"] == "b" * 64
    assert target.read_text(encoding="utf-8") == update.dump(written)
    assert "predictioneers-game-v9.9.9.skill" in capsys.readouterr().out


def test_main_reports_a_bad_tag_without_writing(
    update: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "marketplace.json"
    original = MARKETPLACE.read_text(encoding="utf-8")
    target.write_text(original, encoding="utf-8")
    assert update.main(["latest", "--sha256", "b" * 64, "--file", str(target)]) == 1
    assert target.read_text(encoding="utf-8") == original
    assert "not a release tag" in capsys.readouterr().err
