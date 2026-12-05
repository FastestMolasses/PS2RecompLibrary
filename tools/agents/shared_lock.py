#!/usr/bin/env python3
"""Run a command under a machine-wide lock that every worktree of a repo shares.

Origin: the lock section of <port>/tools/test_sweep.py @ aaa50ba1, lifted into a
        standalone wrapper for this library
Status: generic
Adapt:  nothing. Pick a lock name per resource ("sweep", "decomp-build").

Why: lanes work in separate git worktrees, each with its own build/ folder, so a
lock file under build/ is invisible to the other lanes. Two lanes' test sweeps
plus replay chains once pushed a 10-core machine to load ~50; tests timed out
and lanes handed back incomplete sweeps. The fix was one lock in the SHARED git
directory (`git rev-parse --git-common-dir`), which is the same path from every
worktree: one sweep at a time on the machine.

    python3 tools/shared_lock.py --name sweep -- python3 tools/test_sweep.py
    python3 tools/shared_lock.py --name sweep --nowait -- make test-all

The lock is an exclusive flock on <git-common-dir>/<name>.lock (outside a git
repository: build/<name>.lock under the current directory). It is released when
the command exits, however it exits, because the lock belongs to this process.
--nowait exits 75 at once when the lock is held instead of waiting.

In Python code, the same four lines can be used directly:

    common = subprocess.run(['git', 'rev-parse', '--git-common-dir'], ...).stdout.strip()
    lock = open(os.path.join(common, 'sweep.lock'), 'w')
    fcntl.flock(lock, fcntl.LOCK_EX)     # blocks until free; keep `lock` alive

Portable: fcntl.flock on macOS and Linux, msvcrt.locking on Windows (the Windows
branch was written for this library and has NOT been run on Windows). Do not use it
for the emulator run lock: that one needs ownership records (who holds it, which
session) and belongs to the emulator driver.
"""
import argparse
import os
import re
import subprocess
import sys
import time

try:
    import fcntl
except ImportError:          # Windows
    fcntl = None
    import msvcrt

BUSY = 75   # EX_TEMPFAIL


def _try_lock(handle):
    """Take the exclusive lock without waiting; False when another process holds it."""
    try:
        if fcntl is not None:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        return True
    except OSError:
        return False


def _wait_lock(handle):
    if fcntl is not None:
        fcntl.flock(handle, fcntl.LOCK_EX)
        return
    while not _try_lock(handle):     # msvcrt's own blocking mode gives up after 10 s
        time.sleep(0.5)


def _unlock(handle):
    if fcntl is not None:
        fcntl.flock(handle, fcntl.LOCK_UN)
    else:
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass


def lock_path(name):
    try:
        common = subprocess.run(['git', 'rev-parse', '--git-common-dir'], check=True,
                                capture_output=True, text=True).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        common = ''
    if common:
        return os.path.join(os.path.abspath(common), name + '.lock')
    os.makedirs('build', exist_ok=True)
    return os.path.join(os.path.abspath('build'), name + '.lock')


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--name', required=True, help='lock name (letters, digits, - and _)')
    ap.add_argument('--nowait', action='store_true', help='exit 75 if the lock is held')
    ap.add_argument('command', nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    cmd = a.command[1:] if a.command[:1] == ['--'] else a.command
    if not cmd or not re.match(r'[A-Za-z0-9_-]+\Z', a.name):
        ap.print_usage(sys.stderr)
        return 2
    path = lock_path(a.name)
    lock = open(path, 'a+')
    if not _try_lock(lock):
        if a.nowait:
            print('shared_lock: %s is held by another run' % path, file=sys.stderr)
            return BUSY
        print('shared_lock: another run holds %s; waiting for it' % path, flush=True)
        _wait_lock(lock)
    try:
        return subprocess.run(cmd).returncode
    finally:
        _unlock(lock)
        lock.close()


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
