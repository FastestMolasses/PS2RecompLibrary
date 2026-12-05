#!/usr/bin/env python3
"""The checked remover: delete scratch files without `rm` wildcards or variables.

Origin: written for this library from the project's deletion rules (the source
        project stated the rule "use a checked Python remover" in every brief
        but kept no shared tool for it)
Status: generic
Adapt:  list your never-delete folder names in ps2project.toml:

            [tool.safe_remove]
            protected  = ["startup-reference", "fork_refs", "human_play", "guided_play"]
            root_names = ["build"]        # a removable path must sit under one of these

Why: agents cleaning up with `rm -f dir/*`, `rm "$F/$d"` or a relative `rm -rf`
were rejected by the user, flagged by the safety layer, and once came one
keystroke from deleting a repository. The rules this tool enforces:

  * --under names ONE scratch folder by absolute path; every removed path must
    resolve inside it (after resolving symlinks in its parents)
  * that folder must sit under a folder named like scratch (default: "build")
    and must not be, or be inside, a protected folder (recordings, references)
  * only regular files are removed; a symlink is unlinked as a link and never
    followed; directories are removed only when empty (no recursive delete of
    anything that was not checked file by file)
  * no wildcards: a path holding * ? [ is refused, the shell never expands for it
  * everything removed is printed; --dry-run prints without removing

Usage:
  safe_remove.py --under /abs/repo/build/mytask FILE...        # named files
  safe_remove.py --under /abs/repo/build/mytask --tree         # the whole folder
  safe_remove.py --under /abs/repo/build --tree /abs/repo/build/mytask/tmp
  safe_remove.py --under ... --list paths.txt                  # one path per line
  add --dry-run to see what would go.

Exit status: 0 done, 1 something was refused (nothing else is affected), 2 usage.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

DEFAULT_ROOT_NAMES = ("build",)
DEFAULT_PROTECTED = ("recordings", "references", "startup-reference")
GLOB_CHARS = set("*?[")


def settings() -> dict:
    here = Path(__file__).resolve().parent
    for cand in (here.parent / "common", here / "common", here):
        if (cand / "ps2project.py").is_file():
            sys.path.insert(0, str(cand))
            break
    try:
        import ps2project
        return ps2project.load().tool("safe_remove")
    except Exception:
        return {}


def refuse(msg: str) -> None:
    print(f"safe_remove: REFUSED {msg}", file=sys.stderr)


def check_root(under: str, root_names, protected) -> Path | None:
    if not os.path.isabs(under):
        refuse(f"--under must be an absolute path: {under}")
        return None
    if GLOB_CHARS & set(under):
        refuse(f"--under holds a wildcard character: {under}")
        return None
    p = Path(under)
    if p.is_symlink() or not p.is_dir():
        refuse(f"--under is not a real directory: {under}")
        return None
    real = p.resolve()
    parts = real.parts
    if not any(name in parts for name in root_names):
        refuse(f"{real} is not under a scratch folder named {', '.join(root_names)}")
        return None
    hit = [name for name in protected if name in parts]
    if hit:
        refuse(f"{real} is inside a protected folder ({hit[0]})")
        return None
    return real


def classify(path: str, root: Path, protected) -> tuple[str, Path | None]:
    """Return (kind, resolved path): kind is file, link, dir, missing or a refusal text."""
    if not os.path.isabs(path):
        return f"not an absolute path: {path}", None
    if GLOB_CHARS & set(path):
        return f"holds a wildcard character: {path}", None
    p = Path(path)
    # Resolve the parents only: the last component may itself be a link we unlink.
    real = p.parent.resolve() / p.name
    try:
        real.relative_to(root)
    except ValueError:
        return f"outside {root}: {path}", None
    if real == root:
        return f"is the --under folder itself: {path}", None
    hit = [name for name in protected if name in real.relative_to(root).parts]
    if hit:
        return f"inside a protected folder ({hit[0]}): {path}", None
    if p.is_symlink():
        return "link", real
    if not p.exists():
        return "missing", real
    if p.is_dir():
        return "dir", real
    if p.is_file():
        return "file", real
    return f"not a regular file: {path}", None


def remove_one(path: str, root: Path, protected, dry: bool, counts: dict) -> bool:
    kind, real = classify(path, root, protected)
    if kind == "missing":
        return True
    if kind in ("file", "link"):
        print(f"{'would remove' if dry else 'removed'} {kind} {real}")
        if not dry:
            os.unlink(real)
        counts[kind] += 1
        return True
    if kind == "dir":
        try:
            empty = not any(os.scandir(real))
        except OSError:
            empty = False
        if not empty:
            refuse(f"directory is not empty (use --tree to remove its files first): {path}")
            return False
        print(f"{'would remove' if dry else 'removed'} empty dir {real}")
        if not dry:
            os.rmdir(real)
        counts["dir"] += 1
        return True
    refuse(kind)
    return False


def remove_tree(top: str, root: Path, protected, dry: bool, counts: dict) -> bool:
    if os.path.isabs(top) and Path(top).resolve() == root:
        real = root
    else:
        kind, real = classify(top, root, protected)
        if kind != "dir":
            refuse(f"--tree needs a real directory inside --under: {top}" if real is not None else kind)
            return False
    ok = True
    # Bottom-up, never following links: files and links first, then emptied directories.
    for folder, dirs, files in os.walk(real, topdown=False, followlinks=False):
        for name in sorted(files) + sorted(d for d in dirs if os.path.islink(os.path.join(folder, d))):
            ok = remove_one(os.path.join(folder, name), root, protected, dry, counts) and ok
        if Path(folder) != root and not dry:
            try:
                if not any(os.scandir(folder)):
                    print(f"removed empty dir {folder}")
                    os.rmdir(folder)
                    counts["dir"] += 1
            except OSError:
                ok = False
        elif Path(folder) != root:
            print(f"would remove dir {folder} (once empty)")
    return ok


def main(argv) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--under", required=True, help="the ONE scratch folder, absolute")
    ap.add_argument("--tree", nargs="?", const="", metavar="DIR",
                    help="remove every file under DIR (default: the --under folder), then its emptied folders")
    ap.add_argument("--list", metavar="FILE", help="a file with one absolute path per line")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("paths", nargs="*")
    a = ap.parse_args(argv)

    cfg = settings()
    root_names = tuple(cfg.get("root_names") or DEFAULT_ROOT_NAMES)
    protected = tuple(cfg.get("protected") or DEFAULT_PROTECTED)
    root = check_root(a.under, root_names, protected)
    if root is None:
        return 1
    paths = list(a.paths)
    if a.list:
        paths += [line.strip() for line in open(a.list, encoding="utf-8") if line.strip()]
    if a.tree is None and not paths:
        ap.print_usage(sys.stderr)
        return 2
    counts = {"file": 0, "link": 0, "dir": 0}
    ok = True
    if a.tree is not None:
        ok = remove_tree(a.tree or str(root), root, protected, a.dry_run, counts) and ok
    for path in paths:
        ok = remove_one(path, root, protected, a.dry_run, counts) and ok
    print(f"safe_remove: {'would remove' if a.dry_run else 'removed'} {counts['file']} files, "
          f"{counts['link']} links, {counts['dir']} empty dirs under {root}"
          + ("" if ok else " (some paths refused)"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
