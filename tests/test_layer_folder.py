"""The folder the website goes in: frontend_dir in the base answers (default frontend).

The code stays in template/frontend. A link beside it, whose name renders to the chosen folder (or to
nothing for the default), makes Copier write the same files there, and _exclude drops the default one.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import copier
import pytest
import yaml

from conftest import ROOT, TEMPLATE
from test_update import commit, copy, git, template, update  # noqa: F401 (template is a fixture)
from test_website_changed import CLEAN, SKIP, repo, write  # noqa: F401 (repo is a fixture)

WEB, API = "apps/web", "apps/orders"
FOLDERS = {"frontend_dir": WEB, "backend_dir": API}
ANSWERS = ".copier-answers.nextjs.yml"


def files(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
            if p.is_file() and not p.name.startswith(".copier-answers")}


@pytest.mark.parametrize("backend", ["fastapi", "openapi", "none"])
def test_a_chosen_folder_gets_the_same_files_as_the_default(project, tmp_path, backend):
    made = {}
    for name, base in (("default", {}), ("chosen", FOLDERS)):
        dst = project(**base)
        copier.run_copy(str(ROOT), dst, data={"backend": backend}, defaults=True, unsafe=True,
                        quiet=True, vcs_ref="HEAD")
        made[name] = files(dst)
        dst.rename(tmp_path / name)

    def moved(path: str) -> str:
        return re.sub(r"^frontend/", f"{WEB}/", path)

    assert set(made["chosen"]) == {moved(path) for path in made["default"]}
    for path, content in made["default"].items():
        if path.startswith("frontend/") and not path.endswith("compose.yaml"):
            assert made["chosen"][moved(path)] == content, path


@pytest.mark.parametrize("backend", ["fastapi", "openapi", "none"])
def test_no_command_or_path_names_the_default_folders(render, project, backend):
    dst = render(project(**FOLDERS), backend=backend)
    left = [path for path, content in files(dst).items() if not path.startswith(f"{WEB}/src/")
            and re.search(rb"(?<![\w./-])(front|back)end/|--dir frontend\b|--directory backend\b|context: frontend\b",
                          content)]
    assert left == []


def test_the_api_types_come_from_the_chosen_backend(render, project):
    makefile = (render(project(**FOLDERS), backend="fastapi") / "mk/nextjs.mk").read_text()
    assert f"uv --directory {API} run" in makefile
    assert f"FRONTEND := pnpm --dir {WEB}\n" in makefile


def test_the_link_is_the_only_one_and_points_at_the_frontend():
    links = [p for p in TEMPLATE.iterdir() if p.is_symlink()]
    assert [p.name for p in links] == [
        "{% if base_frontend_dir != 'frontend' %}{{ base_frontend_dir }}{% endif %}"]
    assert links[0].resolve() == (TEMPLATE / "frontend").resolve()


def test_base_answers_without_the_questions_mean_the_defaults(render):
    dst = render()
    answers = yaml.safe_load((dst / ANSWERS).read_text())
    assert (answers["base_frontend_dir"], answers["base_backend_dir"]) == ("frontend", "backend")
    assert (dst / "frontend/package.json").is_file()


def test_a_folder_that_disagrees_with_the_base_is_refused(render, project):
    with pytest.raises(ValueError, match="base_frontend_dir"):
        render(project(**FOLDERS), base_frontend_dir="apps/other")


def test_an_update_keeps_to_the_folder_and_to_the_projects_own_files(template, project):  # noqa: F811
    config = template / "template/frontend/vitest.config.ts"
    config.write_text(config.read_text() + "// from v1.1.0\n")
    commit(template, "three")
    git(template, "tag", "-f", "v1.1.0")
    dst = project(**FOLDERS)
    git(dst, "init", "-q", "-b", "main")
    commit(dst, "base")
    copy(template, dst)
    lock, page = dst / WEB / "pnpm-lock.yaml", dst / WEB / "AGENTS.md"
    lock.write_text("the project's own lock\n")
    page.write_text(page.read_text() + "Ours.\n")
    commit(dst, "layer")

    assert update(dst)["_commit"] == "v1.1.0"

    assert (dst / WEB / "vitest.config.ts").read_text().endswith("// from v1.1.0\n")
    assert lock.read_text() == "the project's own lock\n"
    assert page.read_text().endswith("Ours.\n")
    assert not (dst / "frontend").exists()


@pytest.mark.parametrize(("changed", "code"), [
    ("apps/web/page.tsx", 0), ("apps/web-admin/page.tsx", SKIP), ("apps/orders/app.py", SKIP),
    ("frontend/page.tsx", SKIP), ("mk/nextjs.mk", 0),
])
def test_the_browser_tests_follow_the_chosen_folder(repo, changed, code):  # noqa: F811
    write(repo, changed)
    done = subprocess.run([sys.executable, "-B", "tools/website_changed.py", WEB], cwd=repo, env=CLEAN,
                          capture_output=True, check=False)
    assert done.returncode == code
