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
from typing import Any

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

# The same three actors as ENGINE_DRIVER, as a spec for scripts/run_model.py.
SPEC = {
    "resolution_date": "2027-06-30",
    "bands": [
        {"low": 0, "high": 40, "label": "Low", "description": "Beta's side."},
        {"low": 40, "high": 65, "label": "Middle", "description": "A split."},
        {"low": 65, "high": 100, "label": "High", "description": "Alpha's side."},
    ],
    "status_quo_probability": 0.6,
    "q_rationale": "Smoke test",
    "q_range": [0.5, 0.7],
    "num_rounds": 1,
    "ensemble": {"draws": 20},
    "actors": [
        {
            "name": name,
            "position": position,
            "position_range": [position - 5, position + 5],
            "capability": capability,
            "capability_range": [capability - 5, capability + 5],
            "salience": salience,
            "salience_range": [salience - 5, salience + 5],
            "color": color,
            "rationale": f"{name} smoke-test actor.",
        }
        for name, position, capability, salience, color in (
            ("Alpha", 80, 60, 80, "#4a7fb5"),
            ("Beta", 20, 50, 70, "#2d6060"),
            ("Gamma", 50, 55, 60, "#a87232"),
        )
    ],
}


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
def runner_output(
    skill_dir: Path, tmp_path_factory: pytest.TempPathFactory
) -> tuple[Path, dict[str, Any]]:
    """The archive's run_model.py, run with the standard library only."""
    work = tmp_path_factory.mktemp("archive-model")
    spec = work / "spec.json"
    spec.write_text(json.dumps(SPEC), encoding="utf-8")
    model_path = work / "model.json"
    result = _run_isolated(
        skill_dir / "scripts" / "run_model.py",
        spec,
        "-o",
        model_path,
        with_dependencies=False,
    )
    assert result.returncode == 0, result.stderr
    return model_path, json.loads(result.stdout)


@pytest.fixture(scope="session")
def archive_model(runner_output: tuple[Path, dict[str, Any]]) -> Path:
    """A model.json written by the archive's own runner and engine."""
    return runner_output[0]


def test_isolated_interpreter_cannot_import_the_package(tmp_path: Path) -> None:
    probe = tmp_path / "probe.py"
    probe.write_text("import predictioneers_game\n", encoding="utf-8")
    result = _run_isolated(probe)
    assert result.returncode != 0
    assert "No module named 'predictioneers_game'" in result.stderr


def test_archive_runner_needs_only_the_standard_library(
    skill_dir: Path, runner_output: tuple[Path, dict[str, Any]]
) -> None:
    model_path, summary = runner_output
    version = (skill_dir / "VERSION").read_text(encoding="utf-8").strip()
    exported = json.loads(model_path.read_text(encoding="utf-8"))
    assert exported["engine_version"] == version
    assert exported["methodology"] == "scholz_2011_bdm_reconstruction"
    assert exported["q_sensitivity"], "the runner always runs the Q sweep"
    assert summary["model_json"] == str(model_path.resolve())
    assert summary["engine_version"] == version
    assert set(summary["runs"]) == {"baseline"}


def test_archive_engine_imports_from_the_scripts_directory(
    skill_dir: Path, tmp_path: Path
) -> None:
    """The inline-Python route SKILL.md documents for custom analyses."""
    driver = tmp_path / "driver.py"
    driver.write_text(ENGINE_DRIVER, encoding="utf-8")
    model_path = tmp_path / "model.json"
    result = _run_isolated(
        driver, skill_dir / "scripts", model_path, with_dependencies=False
    )
    assert result.returncode == 0, result.stderr
    version = (skill_dir / "VERSION").read_text(encoding="utf-8").strip()
    assert json.loads(model_path.read_text(encoding="utf-8"))["engine_version"] == (
        version
    )


def test_archive_runner_exits_60_for_yaml_without_pyyaml(
    skill_dir: Path, tmp_path: Path
) -> None:
    spec = tmp_path / "spec.yaml"
    spec.write_text("status_quo_probability: 0.6\n", encoding="utf-8")
    result = _run_isolated(
        skill_dir / "scripts" / "run_model.py",
        spec,
        "-o",
        tmp_path / "model.json",
        with_dependencies=False,
    )
    assert result.returncode == 60, result.stderr
    assert "as JSON" in result.stderr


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
    assert "Missing renderer dependency: jinja2" in result.stderr
    assert "uv run" in result.stderr
    # pip --user fails on PEP 668 systems, so the message never suggests it.
    assert "--user" not in result.stderr


def test_skill_md_frontmatter_fits_the_skill_limits() -> None:
    text = (REPO_ROOT / "skill" / "SKILL.md").read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert match is not None, "SKILL.md must start with YAML frontmatter"
    frontmatter = yaml.safe_load(match.group(1))
    assert re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", frontmatter["name"])
    assert len(frontmatter["name"]) <= 64
    assert isinstance(frontmatter["description"], str)
    assert 0 < len(frontmatter["description"]) <= 1024
    # The archive scripts' floor, in the field skill validators allow for it.
    assert isinstance(frontmatter["compatibility"], str)
    assert len(frontmatter["compatibility"]) <= 500
    assert "Python 3.11" in frontmatter["compatibility"]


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
            r"\b(?:assets|scripts|references|templates)/[A-Za-z0-9_.-]*[A-Za-z0-9_]",
            doc.read_text(encoding="utf-8"),
        )
    }
    assert cited, "expected the docs to cite archive paths"
    missing = sorted(item for item in cited if item[1] not in manifest)
    assert missing == []


@pytest.mark.parametrize("script", ["run_model.py", "generate_presentation.py"])
def test_archive_scripts_exit_60_below_python_3_11(
    skill_dir: Path, script: str
) -> None:
    """An old python3 gets a one-line reason, not an ImportError traceback."""
    path = skill_dir / "scripts" / script
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            "import runpy, sys\n"
            "sys.version_info = (3, 10, 12)\n"
            f"sys.argv = [{str(path)!r}, '--help']\n"
            f"runpy.run_path({str(path)!r}, run_name='__main__')\n",
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 60, result.stderr
    assert "needs Python 3.11 or later" in result.stderr
    assert "Traceback" not in result.stderr
