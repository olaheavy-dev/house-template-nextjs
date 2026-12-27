"""tools/website_changed.py, which decides whether `make check-fast` builds and browser-tests."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import TEMPLATE

SCRIPT = TEMPLATE / "tools" / "website_changed.py"
CHANGED, SKIP = 0, 10
# Without GIT_DIR and friends, which git sets while a hook runs and which would point these
# commands at the real repository instead of the throwaway one.
CLEAN = {k: v for k, v in os.environ.items()
         if not k.startswith("GIT_") and k not in {"FAST_ALL", "FAST_E2E"}}


def git(repo: Path, *args: str) -> None:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", *identity, *args], cwd=repo, env=CLEAN, check=True, capture_output=True)


def write(repo: Path, name: str, text: str = "changed\n") -> None:
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, "utf-8")


def commit(repo: Path, name: str) -> None:
    write(repo, name)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "change")


def install(project: Path) -> None:
    (project / "tools").mkdir(parents=True, exist_ok=True)
    shutil.copy(SCRIPT, project / "tools")


def answer(cwd: Path, project: Path | None = None, **env: str) -> int:
    top = project or (cwd if (cwd / "tools").is_dir() else cwd.parent)
    return subprocess.run([sys.executable, "-B", str(top / "tools" / SCRIPT.name)], cwd=cwd,
                          env={**CLEAN, **env}, capture_output=True, check=False).returncode


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A feature branch off a stand-in origin/main."""
    git(tmp_path, "init", "-q", "-b", "main")
    for name in ("backend/app.py", "frontend/page.tsx", "docs/page.md"):
        write(tmp_path, name, "one\n")
    install(tmp_path)
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(tmp_path, "switch", "-q", "-c", "feature")
    return tmp_path


@pytest.mark.parametrize("name", ["frontend/page.tsx", "schemas/a.json", "mk/nextjs.mk",
                                  "Makefile", ".node-version"])
def test_a_commit_to_something_the_website_reads_is_a_change(repo, name):
    commit(repo, name)
    assert answer(repo) == CHANGED


@pytest.mark.parametrize("name", ["backend/app.py", "docs/page.md", "Makefile.notes/a"])
def test_a_commit_elsewhere_is_not(repo, name):
    commit(repo, name)
    assert answer(repo) == SKIP


@pytest.mark.parametrize("name", ["frontend/page.tsx", "frontend/new.tsx", "frontend/café.tsx"])
def test_uncommitted_and_untracked_files_count(repo, name):
    write(repo, name)
    assert answer(repo) == CHANGED


@pytest.mark.parametrize(("old", "new"), [("frontend/page.tsx", "backend/page.tsx"),
                                          ("backend/app.py", "frontend/app.py")])
def test_a_rename_counts_at_both_ends(repo, old, new):
    git(repo, "mv", old, new)
    assert answer(repo) == CHANGED  # staged
    git(repo, "commit", "-q", "-m", "move")
    assert answer(repo) == CHANGED  # committed


def test_it_runs_from_a_subfolder(repo):
    commit(repo, "frontend/page.tsx")
    assert answer(repo / "docs") == CHANGED


@pytest.mark.parametrize("hook", [False, True])
def test_a_project_in_a_subfolder_of_a_repository_counts_as_changed(tmp_path, hook):
    # git names files from the top of the repository, so none would start with "frontend/". A
    # hook's GIT_DIR makes git take the current folder for the top, so that can't be asked either.
    project = tmp_path / "app"
    install(project)
    write(project, "frontend/page.tsx", "one\n")
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    commit(tmp_path, "app/frontend/page.tsx")
    env = {"GIT_DIR": str(tmp_path / ".git")} if hook else {}
    assert answer(project, **env) == CHANGED


def test_without_origin_main_it_counts_as_changed(repo):
    git(repo, "update-ref", "-d", "refs/remotes/origin/main")
    assert answer(repo) == CHANGED


def test_without_git_it_counts_as_changed(repo, tmp_path_factory):
    assert answer(repo, PATH=str(tmp_path_factory.mktemp("empty"))) == CHANGED


def test_the_browser_tests_can_be_forced_on_or_off(repo):
    commit(repo, "backend/app.py")
    assert answer(repo, FAST_E2E="1") == CHANGED
    assert answer(repo, FAST_ALL="1") == CHANGED
    commit(repo, "frontend/page.tsx")
    assert answer(repo, FAST_E2E="0") == SKIP
    assert answer(repo, FAST_E2E="0", FAST_ALL="1") == CHANGED


@pytest.mark.parametrize(("env", "reason"), [
    ({}, "nothing they read changed compared with origin/main"),
    ({"FAST_E2E": "0"}, "FAST_E2E=0"),
])
def test_a_skip_gives_its_real_reason(repo, env, reason):
    commit(repo, "frontend/page.tsx" if env else "backend/app.py")
    run = subprocess.run([sys.executable, "-B", str(repo / "tools" / SCRIPT.name)], cwd=repo,
                         env={**CLEAN, **env}, capture_output=True, text=True, check=False)
    assert run.returncode == SKIP
    assert run.stdout.startswith(f"browser tests skipped: {reason}")


# --- The recipe that uses it, run by make with the frontend's commands replaced by echo ------


def fast_tests(project: Path, **env: str) -> str:
    return subprocess.run(
        ["make", "-s", "-f", "mk/nextjs.mk", "test-fast-nextjs", "SHELL=bash",
         ".SHELLFLAGS=-eu -o pipefail -c", "FRONTEND=echo", "E2E=echo e2e"],
        cwd=project, env={**CLEAN, **env}, capture_output=True, text=True, check=True,
    ).stdout


def test_the_fast_tests_build_and_browser_test_only_a_changed_website(render):
    project = render()
    git(project, "init", "-q", "-b", "main")
    git(project, "add", "-A")
    git(project, "commit", "-q", "-m", "base")
    git(project, "update-ref", "refs/remotes/origin/main", "HEAD")

    lines = fast_tests(project).splitlines()
    assert lines[0] == "test"
    assert lines[1].startswith("browser tests skipped:")
    assert len(lines) == 2

    forced = fast_tests(project, FAST_E2E="0").splitlines()
    assert forced == ["test", "browser tests skipped: FAST_E2E=0 (CI runs them)"]

    write(project, "frontend/src/app/new.tsx")
    assert fast_tests(project).splitlines() == ["test", "build", "e2e"]

    # A script that crashes runs them too: running the tests is the safe side.
    write(project, "tools/website_changed.py", "raise SystemExit(1)\n")
    assert fast_tests(project).splitlines() == ["test", "build", "e2e"]
