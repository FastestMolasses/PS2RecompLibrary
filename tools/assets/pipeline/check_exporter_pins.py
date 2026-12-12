#!/usr/bin/env python3
# Origin: <port>/tools/assetbuild/check_exporter_pins.py @ 61ae64aa
# Status: needs-config (untested on a second game)
# Adapt: [tool.check_exporter_pins] pins = "tools/assetbuild/exporter_pins.json"; the recipe and the step folders come from recipe_steps.py
"""check_exporter_pins.py - fail when a Python exporter changed after its native step was proven.

Method: a project that re-implements its Python asset exporters natively (so a player's machine
needs no Python) proves each native step against the Python step's output (compare_native.py).
That proof goes stale the moment the Python exporter is edited. So the proof records, per recipe
step, a digest of each Python script the step runs (the `*.py` words of its command) as it was
when the native step was last proven, and this check fails when one differs:

    python3 check_exporter_pins.py            # check (a make target, test-asset-parity)
    python3 check_exporter_pins.py --update status_pages[,b,...]
                                              # after proving those steps again
    python3 check_exporter_pins.py --update-all   # only after a whole-build proof

The digest is the first 16 hex digits of the script's SHA-256. Only the scripts a step runs
are pinned, not the modules they import (their closure is large and shared by most steps): an
edit to a shared module is caught by the next proof against a fresh Python run. A script of a
repository that is not checked out is skipped and said so. Runs in well under a second.
Pure Python.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import recipe_steps as R  # noqa: E402

PINS = R.under(R.CFG.tool('check_exporter_pins').get('pins', 'tools/assetbuild/exporter_pins.json'))


def scripts(step: dict) -> list[tuple[str, Path]]:
    """(name as recorded, file) for each script the step's command runs. A script of another
    repository is recorded as '<repo name>:<path inside it>'."""
    base = R.cwd_of(step)
    out = []
    for word in step['cmd']:
        if not word.endswith('.py'):
            continue
        path = (base / word).resolve()
        if path.is_relative_to(R.ROOT):
            name = path.relative_to(R.ROOT).as_posix()
        else:
            repo = next((n for n, d in R.STEP_CWDS.items() if path.is_relative_to(d)), None)
            name = f'{repo}:{path.relative_to(R.STEP_CWDS[repo]).as_posix()}' if repo else word
        out.append((name, path))
    return out


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def current(step: dict) -> dict[str, str | None]:
    return {name: (digest(p) if p.is_file() else None) for name, p in scripts(step)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--update', help='comma-separated steps proven again: record their scripts as they are now')
    ap.add_argument('--update-all', action='store_true', help='record every step (only after a whole-build proof)')
    a = ap.parse_args(argv)
    steps = R.steps()
    pins = json.loads(PINS.read_text(encoding='utf-8')) if PINS.is_file() else {}

    if a.update or a.update_all:
        names = list(steps) if a.update_all else [n for n in a.update.split(',') if n]
        for n in names:
            if n not in steps:
                print(f'unknown step {n}')
                return 2
            now = current(steps[n])
            if None in now.values():
                print(f'{n}: a script is missing ({", ".join(k for k, v in now.items() if v is None)})')
                return 2
            pins[n] = now
        pins = {n: pins[n] for n in steps if n in pins}       # recipe order, retired steps dropped
        PINS.parent.mkdir(parents=True, exist_ok=True)
        PINS.write_text(json.dumps(pins, indent=1) + '\n', encoding='utf-8')
        print(f'pinned {len(names)} step(s); {len(pins)} in {PINS}')
        return 0

    stale, unpinned, skipped = [], [], set()
    for n, st in steps.items():
        if n not in pins:
            unpinned.append(n)
            continue
        for name, path in scripts(st):
            if not path.is_file():
                if ':' in name and not R.cwd_of(st).is_dir():
                    skipped.add(name)
                    continue
                stale.append(f'{n}: {name} is missing')
            elif pins[n].get(name) != digest(path):
                stale.append(f'{n}: {name} changed since the native step was proven')
    for line in stale:
        print('STALE', line)
    for n in unpinned[:20]:
        print('UNPINNED', n)
    if len(unpinned) > 20:
        print(f'... and {len(unpinned) - 20} more unpinned steps')
    if skipped:
        print(f'skipped {len(skipped)} script(s) of a repository that is not checked out')
    if stale or unpinned:
        print('FAIL: re-prove these steps (compare_native.py --steps ... --python), then record them with --update')
        return 1
    print(f'PASS exporter pins: {len(steps)} steps, every script as proven')
    return 0


if __name__ == '__main__':
    sys.exit(main())
