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
    shutil.copytree(ROOT / "migrations", repo / "migrations")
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


WORKFLOW = ".github/workflows/publish-web.yml"


def change_base(dst: Path, **changes: object) -> None:
    answers = dst / ".copier-answers.base.yml"
    answers.write_text(yaml.safe_dump({**yaml.safe_load(answers.read_text()), **changes}))
    commit(dst, "change the base answers")


def status(dst: Path) -> str:
    return subprocess.run(["git", "status", "--porcelain"], cwd=dst, check=True,
                          capture_output=True, text=True).stdout


@pytest.mark.parametrize("images", [(False, True), (True, False)])
def test_an_update_follows_a_change_in_the_base_answers(made, images):
    before, after = images
    dst = made(container_images=before)
    change_base(dst, container_images=after)

    answers = update(dst)

    # Gone, not left calling a publish-image.yml the base no longer has.
    assert (dst / WORKFLOW).exists() is after
    assert (WORKFLOW in (dst / ".github/template-owned/nextjs.txt").read_text()) is after
    assert answers["base_container_images"] is after


@pytest.mark.parametrize("after", [True, False])
def test_a_second_update_changes_nothing(made, after):
    dst = made(container_images=True)
    if not after:
        change_base(dst, container_images=False)
    update(dst)
    commit(dst, "update")

    update(dst)

    assert status(dst) == ""


def test_an_update_keeps_an_edit_to_the_publish_workflow(made):
    dst = made(container_images=True)
    workflow = dst / WORKFLOW
    workflow.write_text("# ours\n" + workflow.read_text())
    commit(dst, "our edit")

    update(dst)

    text = workflow.read_text()
    assert text.startswith("# ours\n") and text.endswith("# from v1.1.0\n")


@pytest.mark.filterwarnings("ignore:File not found:UserWarning")
def test_a_first_copy_without_the_base_is_still_refused(template, tmp_path):
    with pytest.raises(Exception, match="Apply house-template-base first: "
                                        ".copier-answers.base.yml is missing"):
        copy(template, tmp_path / "empty")


SHOT = "frontend/e2e/screenshots/pages.spec.ts/home-light.png"


def test_an_update_keeps_the_projects_own_screenshots(made):
    dst = made()
    ours = b"\x89PNG\r\n\x1a\n\x00 the project's own page"
    (dst / SHOT).write_bytes(ours)
    commit(dst, "our screenshot")

    update(dst)

    assert (dst / SHOT).read_bytes() == ours
    assert SHOT not in status(dst)


def test_a_screenshot_the_project_deleted_comes_back_untracked(made):
    dst = made()
    git(dst, "rm", "-q", SHOT)
    git(dst, "commit", "-q", "-m", "drop a page's screenshot")

    update(dst)

    assert f"?? {SHOT}" in status(dst).splitlines()


def test_an_update_stops_when_the_stored_backend_lost_its_stack(made):
    dst = made()  # backend fastapi, from the base's stacks
    change_base(dst, stacks=["nextjs"])

    with pytest.raises(Exception, match="The fastapi backend\\s+needs the fastapi stack"):
        update(dst)

    assert status(dst) == ""
    assert (dst / "frontend/src/lib/auth.ts").is_file()


def test_the_backend_can_be_dropped_on_purpose(made):
    dst = made()
    change_base(dst, stacks=["nextjs"])

    copier.run_update(dst, answers_file=ANSWERS, data={"backend": "none"}, defaults=True,
                      overwrite=True, unsafe=True, quiet=True, vcs_ref="v1.1.0")

    assert yaml.safe_load((dst / ANSWERS).read_text())["backend"] == "none"
    assert not (dst / "frontend/src/lib/auth.ts").exists()
