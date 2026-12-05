"""Shared helpers for the library's own tests. Status: generic (library-internal)."""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent


def load_tool(rel: str, name: str | None = None):
    """Import a script under the library by path, as a fresh module object."""
    path = LIB / rel
    spec = importlib.util.spec_from_file_location(name or f"_t_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def run_tool(rel: str, *args: str, cwd: Path | None = None, env: dict | None = None):
    """Run a library script the way a user does: no PYTHONUTF8, output captured as UTF-8."""
    base = dict(os.environ)
    base.pop("PYTHONUTF8", None)
    base.pop("PS2PROJECT", None)
    base["PYTHONDONTWRITEBYTECODE"] = "1"
    base.update(env or {})
    return subprocess.run([sys.executable, str(LIB / rel), *args], cwd=str(cwd or LIB), env=base,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def git(repo: Path, *args: str) -> str:
    """git in a throwaway repository, with a fixed identity so no machine config is needed."""
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    proc = subprocess.run(["git", "-C", str(repo), "-c", "core.autocrlf=false",
                           "-c", "commit.gpgsign=false", *args],
                          env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {proc.stderr}")
    return proc.stdout.strip()


def commit_all(repo: Path, message: str) -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "--short", "HEAD")
