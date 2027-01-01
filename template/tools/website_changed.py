#!/usr/bin/env python3
"""Can this branch affect the website's build or browser tests? Used by `make check-fast`.

Exit code 0 means "changed" (run them). SKIP (10) means "not changed" (skip them). Any other code,
such as 1 from a crash, also runs them: running the tests is the safe side.

It compares with the merge base with origin/main, and also counts uncommitted and untracked
files, with renames counted at both their old and new paths. When origin/main is missing or git
fails, or the project is a subfolder of a larger repository, it says "changed". For a run by hand, FAST_ALL=1 or FAST_E2E=1 forces "changed" and
FAST_E2E=0 forces "not changed" (FAST_ALL wins).

The one argument is the website's folder (default: frontend).

A change outside that folder and PATHS, to the backend for example, can still break a browser journey: CI's
`make check` always runs the browser tests.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

SKIP = 10
# What the build and the browser tests read, besides the website's own folder. A name ending in "/"
# is a folder; others are files.
PATHS = ("schemas/", "mk/", "Makefile", ".node-version")


def git(root: Path, *args: str) -> str | None:
    """The output of a git command, or None when it fails, times out or git is missing."""
    try:
        run = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True,
                             timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return run.stdout if run.returncode == 0 else None


def touches(names: list[str], website: str) -> bool:
    return any(name == path or (path.endswith("/") and name.startswith(path))
               for name in names for path in (f"{website}/", *PATHS))


def skip_reason(root: Path, env: Mapping[str, str], website: str = "frontend") -> str | None:
    """Why the browser tests can be skipped, or None to run them."""
    if env.get("FAST_ALL") == "1":
        return None
    forced = env.get("FAST_E2E")
    if forced in ("0", "1"):
        return None if forced == "1" else "FAST_E2E=0"
    # git names files from the top of the repository, so PATHS match only when the project is the
    # top. Looked for on disk: a hook's GIT_DIR makes git call the current folder the top.
    if not (root / ".git").exists():
        return None
    base = git(root, "merge-base", "HEAD", "origin/main")
    if base is None:
        return None
    # -z gives raw paths (no quoting of unusual names); --no-renames lists a rename as a delete
    # and an add, so both its old and new paths are seen.
    committed = git(root, "diff", "--name-only", "--no-renames", "-z", base.strip(), "HEAD")
    # --porcelain=v1 -z entries are "XY path", NUL-separated; --untracked-files=all lists each
    # file in a new folder.
    status = git(root, "status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all")
    if committed is None or status is None:
        return None
    names = committed.split("\0") + [e[3:] for e in status.split("\0") if e]
    if touches(names, website):
        return None
    return "nothing they read changed compared with origin/main; FAST_E2E=1 forces them"


def main() -> int:
    # The project's own folder: this file is in its tools/.
    root = Path(__file__).resolve().parents[1]
    reason = skip_reason(root, os.environ, *sys.argv[1:2])
    if reason is None:
        return 0
    print(f"browser tests skipped: {reason} (CI runs them)")
    return SKIP


if __name__ == "__main__":
    sys.exit(main())
