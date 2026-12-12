#!/usr/bin/env python3
# Origin: <port>/tools/assetbuild/trace_step.py @ 61ae64aa
# Status: needs-config (untested on a second game)
# Adapt: [tool.trace_step] python (the interpreter the recipe uses), trace_dirs (path fragments of the code to count, default "/tools/"); the recipe and step folders come from recipe_steps.py
"""trace_step.py - run one Python recipe step under a line tracer and say which code it really runs.

    python3 trace_step.py STEP [--json out.json]

Method: an exporter script imports a large closure (reference tests, oracles) for a few helpers;
a native re-implementation only needs the lines the step executes. This runs the step the way
setup_assets.py does, from THIS checkout (a port step writes into this checkout's assets/, so give
a worktree its own copy of the assets first; a step of another repository gets its paths that name
this checkout rewritten, recipe_steps.command), records every executed line under the trace dirs,
and prints the executed line count per file. Subprocesses a step starts are not traced (they are
listed). Pure Python (the traced step's own needs aside).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import recipe_steps as R  # noqa: E402

_T = R.CFG.tool('trace_step')
PY = str(R.under(_T['python'])) if _T.get('python') else sys.executable
TRACE_DIRS = list(_T.get('trace_dirs', ['/tools/']))

WRAPPER = r'''
import json, runpy, sys, threading, atexit
out, script, dirs = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
sys.argv = sys.argv[2:]
del sys.argv[1]
hits = {}
def tracer(frame, event, arg):
    f = frame.f_code.co_filename
    if not any(d in f.replace('\\', '/') for d in dirs):
        return None
    s = hits.setdefault(f, set())
    def local(frame, event, arg):
        if event == 'line':
            s.add(frame.f_lineno)
        return local
    s.add(frame.f_lineno)
    return local
def dump():
    json.dump({k: sorted(v) for k, v in hits.items()}, open(out, 'w'))
atexit.register(dump)
import subprocess as _sp
_orig = _sp.Popen.__init__
def _popen(self, args, *a, **k):
    with open(out + '.subprocs', 'a') as f:
        f.write(repr(args) + '\n')
    return _orig(self, args, *a, **k)
_sp.Popen.__init__ = _popen
sys.settrace(tracer)
threading.settrace(tracer)
sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(script)))
runpy.run_path(script, run_name='__main__')
'''


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('step')
    ap.add_argument('--json', type=Path)
    a = ap.parse_args()
    step = R.steps()[a.step]
    cwd = R.cwd_of(step)
    cmd = R.command(step)
    script_i = next(i for i, c in enumerate(cmd) if c.endswith('.py'))
    script = str(cwd / cmd[script_i])
    with tempfile.TemporaryDirectory() as tmp:
        wrapper = Path(tmp) / 'wrap.py'
        wrapper.write_text(WRAPPER, encoding='utf-8')
        hits_path = Path(tmp) / 'hits.json'
        rc = subprocess.run([PY, str(wrapper), str(hits_path), script, json.dumps(TRACE_DIRS), *cmd[script_i + 1:]],
                            cwd=cwd).returncode
        hits = json.loads(hits_path.read_text(encoding='utf-8')) if hits_path.exists() else {}
        subs = Path(str(hits_path) + '.subprocs')
        subprocs = subs.read_text(encoding='utf-8') if subs.exists() else ''
    total = 0
    for f, lines in sorted(hits.items(), key=lambda kv: -len(kv[1])):
        print(f'{len(lines):6d}  {f}')
        total += len(lines)
    print(f'{total} lines executed in {len(hits)} files; rc {rc}')
    if subprocs:
        print('subprocesses:\n' + subprocs)
    if a.json:
        a.json.write_text(json.dumps(hits), encoding='utf-8')
    return rc


if __name__ == '__main__':
    sys.exit(main())
