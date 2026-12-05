#!/usr/bin/env python3
"""Make the library's skills available to Claude Code.

Status: generic (library-internal). Runs on macOS, Linux and Windows.

    python3 tools/install_skills.py --user            into ~/.claude/skills (every project)
    python3 tools/install_skills.py <project-dir>     into <project-dir>/.claude/skills
    python3 tools/install_skills.py --copy <dir>      copy instead of linking
    python3 tools/install_skills.py --remove --user   remove the links this script made

Linking keeps one source of truth: editing a skill here updates it everywhere. On
Windows a symbolic link needs Developer Mode or an elevated shell; when linking is
refused the script copies instead and says so (re-run after a library update to
refresh copies with --copy --force).

An existing entry with the same name is left alone and reported, never overwritten,
unless --force is given (and then only if it is a link or a previous copy of the same
skill).
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent
MARK = ".from-ps2-recomp-library"


def is_ours(target: Path) -> bool:
    if target.is_symlink():
        try:
            return LIB in target.resolve().parents
        except OSError:
            return True  # dangling link
    return (target / MARK).is_file()


def remove(target: Path) -> None:
    if target.is_symlink():
        target.unlink()
    else:
        shutil.rmtree(target)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("dest", nargs="?", help="project folder (omit with --user)")
    ap.add_argument("--user", action="store_true", help="install for every project")
    ap.add_argument("--copy", action="store_true", help="copy instead of linking")
    ap.add_argument("--force", action="store_true", help="replace our own earlier link/copy")
    ap.add_argument("--remove", action="store_true", help="remove what this script installed")
    args = ap.parse_args()
    if args.user == bool(args.dest):
        ap.error("give either --user or a project folder")

    base = Path.home() if args.user else Path(args.dest).expanduser().resolve()
    dest = base / ".claude" / "skills"
    dest.mkdir(parents=True, exist_ok=True)

    for skill in sorted(p for p in (LIB / ".claude" / "skills").iterdir() if (p / "SKILL.md").is_file()):
        target = dest / skill.name
        exists = target.exists() or target.is_symlink()
        if args.remove:
            if exists and is_ours(target):
                remove(target)
                print(f"removed {target}")
            elif exists:
                print(f"kept    {target} (not installed by this script)")
            continue
        if exists:
            if args.force and is_ours(target):
                remove(target)
            else:
                print(f"skip    {skill.name} (already present at {target})")
                continue
        if not args.copy:
            try:
                target.symlink_to(skill, target_is_directory=True)
                print(f"link    {skill.name} -> {target}")
                continue
            except OSError as exc:  # Windows without the symlink privilege
                print(f"        cannot link ({exc.__class__.__name__}); copying instead")
        shutil.copytree(skill, target)
        (target / MARK).write_text(f"copied from {skill}\n", encoding="utf-8")
        print(f"copy    {skill.name} -> {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
