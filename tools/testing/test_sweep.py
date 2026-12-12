#!/usr/bin/env python3
# Origin: extermination-port/tools/test_sweep.py @ 61ae64aa
# Status: needs-config (untested on a second game)
# Adapt: put the per-project tables in [tool.test_sweep] (pattern, baseline, args, fixtures, commands, skip, timeouts, env, after); see tools/testing/README.md.
"""Run every reference oracle (tools/test_*_reference.py) in quick mode and report rot.

    python3 tools/test_sweep.py                 # all oracles, 4 jobs, 120 s each
    python3 tools/test_sweep.py -k area01 -j 2  # name filter (substring, repeatable)
    python3 tools/test_sweep.py --make          # also run the cheap `make test-*` C targets
    python3 tools/test_sweep.py --update-baseline   # rewrite tests/sweep_baseline.json
                                                    # (keeps existing reasons/owners)

Per test: PASS, FAIL (non-zero exit), TIMEOUT, or BUILD (the bridge/C compile or link
failed, so no assertion ran). Results go to build/test_sweep/<timestamp>/results.json
(plus one log per test). tests/sweep_baseline.json lists the tests known to fail
({name: {status, reason, owner}}). The exit code is 1 only for NEW failures: a test
that fails and is not in the baseline, or whose status got worse (e.g. FAIL -> BUILD).
A baselined test that passes is reported as FIXED (remove it from the baseline).
Tests that fail outside the baseline are re-run once serially, so a shared-build race
between parallel jobs is not reported as rot. COMMANDS runs an oracle the way its make
target does (a fresh log from the binary, or an expected-failure wrapper).

EM_TEST_FULL / PS2_TEST_FULL are never set here: this is the quick mode
(knowledge/recomp/tests_and_sweeps.md). Nothing
opens a window.
"""
import argparse, concurrent.futures as cf, glob, json, os, re, subprocess, sys, threading, time

import os as _os, sys as _sys
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), 'common'))
from ps2project import load as _load_project  # noqa: E402

_CFG = _load_project()
ROOT = str(_CFG.root)
SWEEP = _CFG.tool('test_sweep')
BASELINE = os.path.join(ROOT, SWEEP.get('baseline', 'tests/sweep_baseline.json'))
PATTERN = SWEEP.get('pattern', 'tools/test_*_reference.py')   # the oracle tests, repo-relative glob

# Per-project tables, all optional, from [tool.test_sweep] (README.md has an example):
#   args      name -> [[job suffix, [extra args...]], ...]   oracles that need arguments
#   fixtures  name -> repo-relative script                    capture fixtures run the same way
#   commands  name -> [argv...]                               run through a make target / wrapper
#   skip      name -> reason                                  needs local data the repo cannot ship
#   timeouts  name -> seconds                                 quick runs that exceed the default cap
#   env       NAME -> value                                   extra environment for every test
#   serial_prefixes [prefix, ...]                             jobs whose name starts with one of these never run at
#                                                             the same time (they share a build directory or a
#                                                             port; two at once clobber each other)
#   after     [argv...]                                       a warning-only command run at the end
ARGS = {name: [(suffix, list(extra)) for suffix, extra in jobs] for name, jobs in SWEEP.get('args', {}).items()}
FIXTURES = dict(SWEEP.get('fixtures', {}))
COMMANDS = {name: list(argv) for name, argv in SWEEP.get('commands', {}).items()}
SKIP = dict(SWEEP.get('skip', {}))
TIMEOUTS = dict(SWEEP.get('timeouts', {}))
ENV = {str(k): str(v) for k, v in SWEEP.get('env', {}).items()}
AFTER = list(SWEEP.get('after', []))
SERIAL_PREFIXES = tuple(SWEEP.get('serial_prefixes', ()))
SEVERITY = {'PASS': 0, 'SKIP': 0, 'FAIL': 1, 'TIMEOUT': 2, 'BUILD': 3}

BUILD_RE = re.compile(r"Undefined symbols|ld: |linker command failed|error: |"
                      r"CalledProcessError: Command '\[?'(cc|clang|gcc|make)'")


def classify(rc, out):
    if rc == 0:
        return 'PASS'
    if BUILD_RE.search(out) and 'Traceback' in out and "died with" not in out:
        return 'BUILD'
    return 'FAIL'


# Jobs that share build directories (a family of make targets that rebuild the same
# binary: the source project's level-smoke family) run one at a time.
SERIAL_LOCK = threading.Lock()


def run_one(name, cmd, cap, logdir):
    if SERIAL_PREFIXES and name.startswith(SERIAL_PREFIXES):
        with SERIAL_LOCK:
            return run_one_locked(name, cmd, cap, logdir)
    return run_one_locked(name, cmd, cap, logdir)


def run_one_locked(name, cmd, cap, logdir):
    env = dict(os.environ)
    for key in ('EM_TEST_FULL', 'PS2_TEST_FULL'):
        env.pop(key, None)
    env.setdefault('PS2_TEST_JOBS', '2')
    env.setdefault('EM_TEST_JOBS', '2')
    for key, value in ENV.items():
        env.setdefault(key, value)
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, errors='replace', timeout=cap)
        status, out, rc = classify(p.returncode, p.stdout), p.stdout, p.returncode
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode('utf8', 'replace') if isinstance(e.stdout, bytes) else (e.stdout or '')
        status, rc = 'TIMEOUT', None
    secs = round(time.time() - t0, 1)
    with open(os.path.join(logdir, name + '.log'), 'w') as f:
        f.write(out)
    tail = [l for l in out.strip().splitlines() if l.strip()][-1:] or ['']
    return {'name': name, 'status': status, 'rc': rc, 'secs': secs, 'last': tail[0][:160]}


def make_targets():
    text = open(os.path.join(ROOT, 'Makefile')).read()
    return sorted(set(re.findall(r'^(test-[A-Za-z0-9_-]+):', text, re.M)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('-j', '--jobs', type=int, default=4)
    ap.add_argument('-t', '--timeout', type=int, default=120, help='per-test cap in seconds')
    ap.add_argument('-k', '--filter', action='append', default=[], help='run names containing this')
    ap.add_argument('--make', action='store_true', help='also run `make test-*` targets (opt-in; slower)')
    ap.add_argument('--baseline', default=BASELINE)
    ap.add_argument('--update-baseline', action='store_true')
    ap.add_argument('--no-retry', action='store_true')
    a = ap.parse_args()

    jobs, skipped = [], []
    for path in sorted(glob.glob(os.path.join(ROOT, PATTERN))):
        name = re.sub(r'^test_|_reference$', '', os.path.splitext(os.path.basename(path))[0])
        if name in SKIP:
            skipped.append(name)
            continue
        for suffix, extra in ARGS.get(name, [('', [])]):
            cmd = COMMANDS.get(name) or [sys.executable, path] + extra
            jobs.append((name + suffix, cmd, TIMEOUTS.get(name, a.timeout)))
    for name, script in sorted(FIXTURES.items()):
        if name not in SKIP:
            jobs.append((name, [sys.executable, os.path.join(ROOT, script)], TIMEOUTS.get(name, a.timeout)))
    if a.make:
        for t in make_targets():
            jobs.append(('make:' + t[5:], ['make', t], TIMEOUTS.get('make:' + t[5:], a.timeout)))
    if a.filter:
        jobs = [j for j in jobs if any(k in j[0] for k in a.filter)]

    stamp = time.strftime('%Y%m%d-%H%M%S')
    outdir = os.path.join(ROOT, 'build', 'test_sweep', stamp)
    logdir = os.path.join(outdir, 'logs')
    os.makedirs(logdir)
    baseline = json.load(open(a.baseline)) if os.path.exists(a.baseline) else {}

    # One sweep at a time across every worktree of this repository: two
    # parallel sweeps (each oracle runs its own workers) drove the load to ~50
    # on a 10-core machine and turned tests into timeouts (2026-11-20). The
    # lock lives in the shared git directory, so every worktree sees it.
    import fcntl
    common = subprocess.run(['git', 'rev-parse', '--git-common-dir'], cwd=ROOT,
                            capture_output=True, text=True).stdout.strip()
    lock = open(os.path.join(ROOT, common, 'test_sweep.lock') if common else
                os.path.join(ROOT, 'build', 'test_sweep.lock'), 'w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print('test_sweep: another sweep is running (git-common-dir/test_sweep.lock); waiting for it', flush=True)
        fcntl.flock(lock, fcntl.LOCK_EX)

    results = {}
    with cf.ThreadPoolExecutor(max_workers=a.jobs) as ex:
        futs = [ex.submit(run_one, n, c, t, logdir) for n, c, t in jobs]
        for i, f in enumerate(cf.as_completed(futs), 1):
            r = f.result()
            results[r['name']] = r
            if r['status'] != 'PASS':
                print(f"[{i}/{len(jobs)}] {r['status']:7} {r['name']}", flush=True)

    if not a.no_retry:
        for n, c, t in jobs:
            r = results[n]
            b = baseline.get(n)
            if r['status'] != 'PASS' and (not b or SEVERITY[r['status']] > SEVERITY[b['status']]):
                r2 = run_one(n, c, t, logdir)
                if r2['status'] != r['status']:
                    print(f"retry {n}: {r['status']} -> {r2['status']}")
                r2['retried'] = True
                results[n] = r2

    new, fixed = [], []
    for n, r in results.items():
        b = baseline.get(n)
        if r['status'] == 'PASS':
            if b:
                fixed.append(n)
        elif not b or SEVERITY[r['status']] > SEVERITY[b['status']]:
            new.append(n)
        r['baseline'] = b['status'] if b else None
    counts = {s: sum(1 for r in results.values() if r['status'] == s) for s in SEVERITY}
    json.dump({'stamp': stamp, 'counts': counts, 'new_failures': new, 'fixed': fixed,
               'results': results}, open(os.path.join(outdir, 'results.json'), 'w'), indent=1)

    print(f"\n{len(results)} tests (skipped, need local data: {', '.join(skipped) or 'none'}): " + ', '.join(f'{k} {v}' for k, v in counts.items()))
    bad = [r for r in results.values() if r['status'] != 'PASS']
    for r in sorted(bad, key=lambda r: (r['name'] not in new, r['name'])):
        tag = 'NEW   ' if r['name'] in new else 'known '
        print(f"  {tag}{r['status']:7} {r['name']:44} {r['secs']:5}s  {r['last'][:70]}")
    for n in fixed:
        print(f"  FIXED  {n} passes now; remove it from the baseline")
    print(f"results: {os.path.relpath(outdir, ROOT)}/results.json")
    # A warning-only closing command (Extermination: its asset-freshness check).
    if AFTER:
        extra = subprocess.run(AFTER, cwd=ROOT, capture_output=True, text=True)
        lines = (extra.stdout or extra.stderr or 'after: no output').strip().splitlines()
        print('\n'.join(lines[:12]))

    if a.update_baseline:
        nb = {}
        for n, r in sorted(results.items()):
            if r['status'] != 'PASS':
                old = baseline.get(n, {})
                nb[n] = {'status': r['status'], 'reason': old.get('reason', 'TODO'),
                         'owner': old.get('owner', 'TODO')}
        json.dump(nb, open(a.baseline, 'w'), indent=1, sort_keys=True)
        open(a.baseline, 'a').write('\n')
        print(f'baseline rewritten: {len(nb)} entries')
        return 0
    if new:
        print(f"NEW FAILURES: {', '.join(new)}")
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
