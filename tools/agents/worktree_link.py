#!/usr/bin/env python3
"""Link a lane's git worktree to the main checkout's ignored, locally generated
inputs, the way lanes used to do it by hand.

Origin: <port>/tools/worktree_link.py @ aaa50ba1
Status: needs-config (untested on a second game; the linking logic is unchanged,
        the folder names moved to the project config)
Adapt:  name your ignored input folders in ps2project.toml:

            [tool.worktree_link]
            dir_links      = ["data", "build/start_saves"]   # one symlink each
            file_link_dirs = ["assets"]                      # one symlink per file

        or pass --dir-link / --file-link-dir (repeatable).  Without either the
        defaults are dir_links = ["data"], file_link_dirs = ["assets"].

    python3 tools/worktree_link.py            # from inside a worktree
    python3 tools/worktree_link.py --check    # report only, change nothing

What it links (everything here is ignored by .gitignore and produced on this
machine from the user's own disc; nothing is copied):
  * dir_links        one directory symlink each: read-only inputs such as the
                     game data tree or recordings that are never rewritten
  * file_link_dirs   real directories, one symlink per file, so an exporter run
                     in the worktree refuses to write through a symlink instead
                     of changing the main checkout's files (give your exporters
                     that check)

Existing entries are left alone: a real file or a different symlink at a path
is reported and kept. Run it again after main gains new assets. A lane that
re-exports an asset first replaces that asset's symlink with a real copy.
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

DEFAULT_DIR_LINKS = ('data',)
DEFAULT_FILE_LINK_DIRS = ('assets',)


def project_settings(here):
    """[tool.worktree_link] from the nearest ps2project.toml, or {}."""
    for cand in (Path(__file__).resolve().parent.parent / 'common',
                 Path(__file__).resolve().parent / 'common',
                 Path(__file__).resolve().parent):
        if (cand / 'ps2project.py').is_file():
            sys.path.insert(0, str(cand))
            break
    try:
        import ps2project
        return ps2project.load(here).tool('worktree_link')
    except Exception:
        return {}


def main_checkout(here):
    """The worktree list's first entry is the main checkout."""
    out = subprocess.run(['git', '-C', str(here), 'worktree', 'list', '--porcelain'],
                         check=True, capture_output=True, text=True).stdout
    first = next(line for line in out.splitlines() if line.startswith('worktree '))
    return Path(first[len('worktree '):]).resolve()


def link(dst, src, check, report):
    if os.path.lexists(dst):
        if dst.is_symlink() and Path(os.readlink(dst)) == src:
            return 0
        report.append('kept existing %s' % dst)
        return 0
    if not check:
        dst.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(src, dst)
    return 1


def run(check=False, dir_links=None, file_link_dirs=None):
    here = Path(subprocess.run(['git', 'rev-parse', '--show-toplevel'], check=True,
                               capture_output=True, text=True).stdout.strip()).resolve()
    main = main_checkout(here)
    if here == main:
        sys.exit('worktree_link: this is the main checkout; run it inside a worktree')
    settings = project_settings(here)
    dir_links = dir_links or settings.get('dir_links') or DEFAULT_DIR_LINKS
    file_link_dirs = file_link_dirs or settings.get('file_link_dirs') or DEFAULT_FILE_LINK_DIRS
    report, made = [], 0
    for rel in dir_links:
        src = main / rel
        if src.exists():
            made += link(here / rel, src, check, report)
    for top in file_link_dirs:
        base = main / top
        for root, dirs, files in os.walk(base):
            dirs.sort()
            rel = Path(root).relative_to(base)
            for name in sorted(files):
                made += link(here / top / rel / name, Path(root) / name, check, report)
    for line in report[:20]:
        print(line)
    if len(report) > 20:
        print('... %d more kept' % (len(report) - 20))
    print('worktree_link: %s %d links from %s (%d kept as they were)'
          % ('would make' if check else 'made', made, main, len(report)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--check', action='store_true', help='report only')
    parser.add_argument('--dir-link', action='append', metavar='DIR',
                        help='a folder linked as one symlink (repeatable)')
    parser.add_argument('--file-link-dir', action='append', metavar='DIR',
                        help='a folder mirrored with one symlink per file (repeatable)')
    args = parser.parse_args()
    run(args.check, args.dir_link, args.file_link_dir)
