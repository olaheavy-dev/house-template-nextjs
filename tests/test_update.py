"""A real `copier update` of a committed project (olaheavy-dev/house-template-nextjs#35).

Copier replays the old version in an empty temporary folder, where the base's answers file does
not exist, so the layer records what it takes from the base in its own answers file.
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import copier
import pytest
import yaml

from conftest import ROOT

ANSWERS = ".copier-answers.nextjs.yml"


def git(cwd: Path, *args: str) -> None:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                "-c", "core.hooksPath=/dev/null"]
    subprocess.run(["git", *identity, *args], cwd=cwd, check=True, capture_output=True)


def commit(repo: Path, message: str) -> None:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)


@pytest.fixture
def template(tmp_path: Path) -> Path:
    """This template as it is now, tagged v1.0.0, with a newer v1.1.0 that changes two files."""
    repo = tmp_path / "template-repo"
    shutil.copytree(ROOT / "template", repo / "template", symlinks=True,
                    ignore=shutil.ignore_patterns("node_modules", ".next", "__pycache__"))
    shutil.copy(ROOT / "copier.yml", repo / "copier.yml")
    git(repo, "init", "-q", "-b", "main")
    commit(repo, "one")
    git(repo, "tag", "v1.0.0")
    for name in ("template/.node-version", "template/mk/nextjs.mk.jinja",
                 "template/.github/workflows/"
                 "{% if base_container_images %}publish-web.yml{% endif %}.jinja"):
        path = repo / name
        if path.is_file():
            path.write_text(path.read_text() + "# from v1.1.0\n")
    commit(repo, "two")
    git(repo, "tag", "v1.1.0")
    return repo


def copy(template: Path, dst: Path) -> None:
    copier.run_copy(str(template), dst, defaults=True, unsafe=True, quiet=True, vcs_ref="v1.0.0")


@pytest.fixture
def made(template: Path, project: Callable[..., Path]) -> Callable[..., Path]:
    """A committed project made from v1.0.0, over base answers (with overrides)."""

    def _made(**base: object) -> Path:
        dst = project(**base)
        git(dst, "init", "-q", "-b", "main")
        commit(dst, "base")
        copy(template, dst)
        commit(dst, "layer")
        return dst

    return _made


def update(dst: Path) -> dict[str, object]:
    copier.run_update(dst, answers_file=ANSWERS, defaults=True, overwrite=True, unsafe=True,
                      quiet=True, vcs_ref="v1.1.0")
    return yaml.safe_load((dst / ANSWERS).read_text())


@pytest.mark.parametrize("container_images", [True, False])
def test_an_update_brings_in_the_new_version_and_keeps_the_projects_edits(made, container_images):
    dst = made(container_images=container_images)
    readme = dst / "frontend/AGENTS.md"
    readme.write_text(readme.read_text() + "Ours.\n")
    commit(dst, "our edit")

    assert update(dst)["_commit"] == "v1.1.0"

    assert (dst / "mk/nextjs.mk").read_text().endswith("# from v1.1.0\n")
    assert readme.read_text().endswith("Ours.\n")
    workflow = dst / ".github/workflows/publish-web.yml"
    assert workflow.exists() == container_images
    if container_images:
        assert workflow.read_text().endswith("# from v1.1.0\n")
    assert not list(dst.rglob("*.rej"))
    assert "<<<<<<<" not in (dst / "mk/nextjs.mk").read_text()


def test_an_update_follows_a_change_in_the_base_answers(made):
    dst = made(container_images=False)
    answers = dst / ".copier-answers.base.yml"
    answers.write_text(yaml.safe_dump({**yaml.safe_load(answers.read_text()),
                                       "container_images": True}))
    commit(dst, "publish images")

    assert update(dst)["base_container_images_seen"] is True
    assert (dst / ".github/workflows/publish-web.yml").is_file()


@pytest.mark.filterwarnings("ignore:File not found:UserWarning")
def test_a_first_copy_without_the_base_is_still_refused(template, tmp_path):
    with pytest.raises(Exception, match="Apply house-template-base first: "
                                        ".copier-answers.base.yml is missing"):
        copy(template, tmp_path / "empty")
