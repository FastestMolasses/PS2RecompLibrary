#!/usr/bin/env python3
# Origin: <port>/tools/assetbuild/compare_native.py @ 61ae64aa
# Status: needs-config (untested on a second game; assumes a native asset-builder CLI with the flags below)
# Adapt: [tool.compare_native] native_bin, build_cmd, disc, elf, ref, scratch, python, step_table_file / step_table_marker, bound_file / bound_regex; recipe and step folders from recipe_steps.py
"""compare_native.py - prove native asset steps against the Python recipe's output.

    python3 compare_native.py --steps step_a,step_b
    python3 compare_native.py --all-native
    python3 compare_native.py --check-table

Method (the differential proof of a native re-implementation of the exporters, so that a
player's machine needs no Python): run the native builder for the given steps into a scratch
tree, with --ref pointing at a finished assets tree made by the Python recipe (so a step can read
the files earlier steps made), then compare every file each step wrote with the reference tree:
binaries and text byte for byte; JSON byte for byte or, when only fields the Python run records
about captures / verification differ, as "json-meta" with the differing keys named. Exit 1 on any
other difference.

The native builder's command line (the contract this tool relies on):

    <native_bin> --disc <image> --out <dir> --ref <ref tree> --log <tsv> --only a,b [--elf <boot ELF>]

It writes a tab-separated log, one row per file: step, relative path, size; its exit code is 0 or
4 on success (4: a step reported a check it could not make). `build_cmd` (default `make -s
em-assets`) builds it first.

--python first runs each step's Python command in THIS checkout (its assets/ must be its own copy:
clone the main checkout's with a copy-on-write copy; a step of another repository gets its paths
that name this checkout pointed here) and compares against that fresh output: the proof for steps
whose files a later step edits in place (the reference tree holds only the final edit).

--check-table compares the native step table (the names in `step_table_file` after
`step_table_marker`, up to the closing "};") with the recipe's step names, checks that every
name `bound_file` binds (regex `bound_regex`, one group) is a recipe step, then runs
check_exporter_pins.py. Pure Python.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import recipe_steps as R  # noqa: E402

_T = R.CFG.tool('compare_native')
ROOT = R.ROOT
NATIVE_BIN = R.under(_T.get('native_bin', 'build/em_assets'))
BUILD_CMD = list(_T.get('build_cmd', ['make', '-s', 'em-assets']))
DEFAULT_REF = R.under(_T.get('ref', 'assets'))
DEFAULT_ISO = R.under(_T['disc']) if _T.get('disc') else None
DEFAULT_ELF = R.under(_T['elf']) if _T.get('elf') else None
SCRATCH = R.under(_T.get('scratch', 'build/native_assets'))
PYTHON = _T.get('python')          # interpreter that replaces a recipe command's "python3" with --python


def table_names() -> list[str]:
    src = R.under(_T['step_table_file']).read_text(encoding='utf-8')
    body = src[src.index(_T['step_table_marker']):]
    body = body[:body.index('};')]
    return re.findall(r'"([^"]+)"', body)


def native_names() -> list[str]:
    src = R.under(_T['bound_file']).read_text(encoding='utf-8')
    return [n for n in re.findall(_T['bound_regex'], src) if not n.startswith('check:')]


def check_table() -> int:
    if not all(k in _T for k in ('step_table_file', 'step_table_marker', 'bound_file', 'bound_regex')):
        print('compare_native: --check-table needs step_table_file, step_table_marker, bound_file, bound_regex')
        return 2
    recipe = list(R.steps())
    names = table_names()
    if names != recipe:
        print('the native step table differs from the recipe:')
        for i, (a, b) in enumerate(zip(names, recipe)):
            if a != b:
                print(f'  step {i + 1}: {a} != {b}')
                break
        print(f'  {len(names)} vs {len(recipe)} steps')
        return 1
    unknown = [n for n in native_names() if n not in recipe]
    if unknown:
        print('the native step list binds unknown steps:', unknown)
        return 1
    print(f'step table matches the recipe ({len(recipe)} steps, {len(native_names())} native)', flush=True)
    # every exporter as its native step was proven
    return subprocess.run([sys.executable, str(Path(__file__).resolve().parent / 'check_exporter_pins.py')]).returncode


def json_diff(a, b, path='') -> list[str]:
    """The paths where two parsed JSON values differ (key order counts)."""
    if type(a) != type(b):
        return [path or '/']
    if isinstance(a, dict):
        out = []
        for k in list(a) + [k for k in b if k not in a]:
            if k not in a or k not in b:
                out.append(f'{path}/{k}')
            else:
                out += json_diff(a[k], b[k], f'{path}/{k}')
        if not out and list(a) != list(b):
            out.append(f'{path} (key order)')
        return out
    if isinstance(a, list):
        if len(a) != len(b):
            return [path or '/']
        out = []
        for i, (x, y) in enumerate(zip(a, b)):
            out += json_diff(x, y, f'{path}[{i}]')
        return out
    return [] if a == b else [path or '/']


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--steps', help='comma-separated step names')
    ap.add_argument('--all-native', action='store_true')
    ap.add_argument('--check-table', action='store_true')
    ap.add_argument('--ref', type=Path, default=DEFAULT_REF)
    ap.add_argument('--iso', type=Path, default=DEFAULT_ISO)
    ap.add_argument('--elf', type=Path, default=DEFAULT_ELF)
    ap.add_argument('--out', type=Path, default=SCRATCH / 'out')
    ap.add_argument('--keep', action='store_true', help='keep the scratch tree')
    ap.add_argument('--python', action='store_true', help='compare with a fresh Python run here')
    a = ap.parse_args(argv)
    if a.check_table:
        return check_table()
    steps = native_names() if a.all_native else (a.steps or '').split(',')
    steps = [s for s in steps if s]
    if not steps:
        ap.error('give --steps or --all-native')
    if not a.iso:
        ap.error('give --iso (or [tool.compare_native] disc)')
    if subprocess.run(BUILD_CMD, cwd=ROOT).returncode:
        return 1
    if a.python:
        local = ROOT / 'assets'
        if not local.is_dir() or local.is_symlink():
            ap.error("--python needs this checkout's own assets/ copy (see the docstring)")
        recipe = R.steps()
        for name in steps:
            st = recipe[name]
            cmd = R.command(st)
            if PYTHON and cmd and cmd[0] in ('python3', 'python'):
                cmd[0] = str(R.under(PYTHON))
            r = subprocess.run(cmd, cwd=R.cwd_of(st), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            if r.returncode:
                print(f'python {name} failed:\n{r.stderr[-2000:]}')
                return 1
        a.ref = local
    if a.out.exists():
        shutil.rmtree(a.out)
    a.out.mkdir(parents=True)
    log = a.out.parent / 'log.tsv'
    cmd = [str(NATIVE_BIN), '--disc', str(a.iso), '--out', str(a.out), '--ref', str(a.ref),
           '--log', str(log), '--only', ','.join(steps)]
    if a.elf:
        cmd += ['--elf', str(a.elf)]
    t0 = time.time()
    rc = subprocess.run(cmd, stdout=subprocess.DEVNULL).returncode
    dt = time.time() - t0
    if rc not in (0, 4):
        print(f'the native builder failed (rc {rc})')
        return 1
    rows = [line.split('\t') for line in log.read_text(encoding='utf-8').splitlines() if line]
    bad = 0
    per_step: dict[str, list[str]] = {}
    for step, rel, _size in rows:
        mine, ref = a.out / rel, a.ref / rel
        if not ref.exists():
            verdict = 'no-reference'
            bad += 1
        elif mine.read_bytes() == ref.read_bytes():
            verdict = 'identical'
        elif rel.endswith('.json'):
            try:
                keys = json_diff(json.loads(mine.read_text(encoding='utf-8')), json.loads(ref.read_text(encoding='utf-8')))
            except ValueError:
                keys = ['(not JSON)']
            verdict = 'json-meta ' + ' '.join(keys[:6]) + (' ...' if len(keys) > 6 else '')
            bad += 1
        else:
            verdict = 'DIFFERENT'
            bad += 1
        per_step.setdefault(step, []).append(f'{verdict:12} {rel}')
    for step in steps:
        lines = per_step.get(step, [])
        same = sum(1 for l in lines if l.startswith('identical'))
        print(f'{step}: {same}/{len(lines)} identical')
        for l in lines:
            if not l.startswith('identical'):
                print('   ', l)
    print(f'native run {dt:.1f} s; {len(rows)} files, {bad} not identical')
    if not a.keep:
        shutil.rmtree(a.out)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
