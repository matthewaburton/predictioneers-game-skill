"""Run the built .skill archive the way an agent does.

The other tests import the source package. These extract the archive and
run its own scripts in an interpreter that can import jinja2 and pyyaml
but not ``predictioneers_game``, so the archive-only code paths (sibling
``templates/`` and ``scripts/_version.py``) and the CLI exit codes that
SKILL.md names are exercised as shipped.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import sysconfig
import zipfile
from pathlib import Path
from types import ModuleType

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).parent / "fixtures"
CONTENT = FIXTURES / "minimal_content.yaml"
SITE_PACKAGES = sysconfig.get_paths()["purelib"]

# ``-I -S`` skips site processing, so .pth files (the editable install of
# predictioneers_game) are never read. The bootstrap then adds the plain
# site-packages directory, when asked, for jinja2 and pyyaml only.
BOOTSTRAP = """
import runpy, sys
site_packages, script, *args = sys.argv[1:]
if site_packages:
    sys.path.append(site_packages)
sys.argv = [script, *args]
runpy.run_path(script, run_name="__main__")
"""

ENGINE_DRIVER = """
import sys
scripts_dir, out_path = sys.argv[1:]
sys.path.insert(0, scripts_dir)
import bdm_engine

model = bdm_engine.BDMModel(status_quo_probability=0.6, q_rationale="Smoke test")
model.add_actor("Alpha", position=80, capability=60, salience=80, color="#4a7fb5")
model.add_actor("Beta", position=20, capability=50, salience=70, color="#2d6060")
model.add_actor("Gamma", position=50, capability=55, salience=60, color="#a87232")
results = model.run_all_scenarios(num_rounds=1)
with open(out_path, "w", encoding="utf-8") as f:
    f.write(model.export_model(results))
"""


def _run_isolated(
    script: Path, *args: object, with_dependencies: bool = True
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            "-c",
            BOOTSTRAP,
            SITE_PACKAGES if with_dependencies else "",
            str(script),
            *(str(arg) for arg in args),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


@pytest.fixture(scope="session")
def skill_dir(built_archive: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    target = tmp_path_factory.mktemp("skill")
    with zipfile.ZipFile(built_archive) as zf:
        zf.extractall(target)
    return target


@pytest.fixture(scope="session")
def archive_model(skill_dir: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A model.json written by the archive's own engine."""
    work = tmp_path_factory.mktemp("archive-model")
    driver = work / "driver.py"
    driver.write_text(ENGINE_DRIVER, encoding="utf-8")
    model_path = work / "model.json"
    result = _run_isolated(driver, skill_dir / "scripts", model_path)
    assert result.returncode == 0, result.stderr
    return model_path


def test_isolated_interpreter_cannot_import_the_package(tmp_path: Path) -> None:
    probe = tmp_path / "probe.py"
    probe.write_text("import predictioneers_game\n", encoding="utf-8")
    result = _run_isolated(probe)
    assert result.returncode != 0
    assert "No module named 'predictioneers_game'" in result.stderr


def test_archive_engine_stamps_the_archive_version(
    skill_dir: Path, archive_model: Path
) -> None:
    version = (skill_dir / "VERSION").read_text(encoding="utf-8").strip()
    exported = json.loads(archive_model.read_text(encoding="utf-8"))
    assert exported["engine_version"] == version
    assert exported["methodology"] == "scholz_2011_bdm_reconstruction"


def test_archive_renderer_renders_from_its_own_layout(
    skill_dir: Path, archive_model: Path, tmp_path: Path
) -> None:
    output = tmp_path / "presentation.html"
    result = _run_isolated(
        skill_dir / "scripts" / "generate_presentation.py",
        archive_model,
        CONTENT,
        "-o",
        output,
    )
    assert result.returncode == 0, result.stderr
    version = (skill_dir / "VERSION").read_text(encoding="utf-8").strip()
    html = output.read_text(encoding="utf-8")
    # The version comes from the archive's scripts/_version.py, and the
    # page from its templates/ directory.
    assert f'<meta name="generator" content="predictioneers-game v{version}">' in html
    assert "Analyst Confidence" in html


def test_archive_renderer_exits_20_on_unreadable_json(
    skill_dir: Path, tmp_path: Path
) -> None:
    broken = tmp_path / "model.json"
    broken.write_text("{not json", encoding="utf-8")
    result = _run_isolated(
        skill_dir / "scripts" / "generate_presentation.py",
        broken,
        CONTENT,
        "-o",
        tmp_path / "out.html",
    )
    assert result.returncode == 20, result.stderr
    assert result.stderr.startswith("ERROR:")


def test_archive_renderer_exits_30_on_a_broken_template(
    skill_dir: Path, archive_model: Path, tmp_path: Path
) -> None:
    templates = tmp_path / "templates"
    templates.mkdir()
    (templates / "presentation.html.j2").write_text(
        "<p>{{ not_in_the_context }}</p>", encoding="utf-8"
    )
    result = _run_isolated(
        skill_dir / "scripts" / "generate_presentation.py",
        archive_model,
        CONTENT,
        "-o",
        tmp_path / "out.html",
        "--template-dir",
        templates,
    )
    assert result.returncode == 30, result.stderr
    assert "Template render failed" in result.stderr


def test_archive_renderer_exits_60_without_its_dependencies(
    skill_dir: Path, archive_model: Path, tmp_path: Path
) -> None:
    result = _run_isolated(
        skill_dir / "scripts" / "generate_presentation.py",
        archive_model,
        CONTENT,
        "-o",
        tmp_path / "out.html",
        with_dependencies=False,
    )
    assert result.returncode == 60, result.stderr
    assert "Missing renderer dependency" in result.stderr
    assert "pip install pyyaml jinja2" in result.stderr


def test_skill_md_frontmatter_fits_the_skill_limits() -> None:
    text = (REPO_ROOT / "skill" / "SKILL.md").read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert match is not None, "SKILL.md must start with YAML frontmatter"
    frontmatter = yaml.safe_load(match.group(1))
    assert re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", frontmatter["name"])
    assert len(frontmatter["name"]) <= 64
    assert isinstance(frontmatter["description"], str)
    assert 0 < len(frontmatter["description"]) <= 1024


def test_paths_the_skill_docs_cite_are_in_the_archive(
    build_skill_module: ModuleType,
) -> None:
    manifest = build_skill_module.EXPECTED_MANIFEST
    docs = [REPO_ROOT / "skill" / "SKILL.md"]
    docs += sorted((REPO_ROOT / "skill" / "references").glob("*.md"))
    cited = {
        (doc.name, path)
        for doc in docs
        for path in re.findall(
            r"\b(?:scripts|references|templates)/[A-Za-z0-9_.-]*[A-Za-z0-9_]",
            doc.read_text(encoding="utf-8"),
        )
    }
    assert cited, "expected the docs to cite archive paths"
    missing = sorted(item for item in cited if item[1] not in manifest)
    assert missing == []
