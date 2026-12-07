#!/usr/bin/env python3
"""openlog.py - which files does a whole run of the port really open? Build the logger,
run a command under it, turn the log into a required-file list.

Origin: new for the library (technique: decomp docs/LIBRARY_INBOX.md 2026-12-07, port
        docs/DISC_ONLY.md "The one command": the required list of tools/setup_assets.py
        came from such a log of a whole guided playthrough)
Status: generic. macOS (DYLD interposition, tested on arm64) and Linux (LD_PRELOAD,
        untested); not Windows. tests/test_openlog.py.
Adapt:  nothing; pass your own command and folders.

    python3 openlog.py build [--out DIR]                       # cc -> DIR/libopenlog.{dylib,so}
    python3 openlog.py run --log FILE [--prefix S] [--lib L] -- CMD ...
    python3 openlog.py required --log FILE --root DIR [--under assets/] [--out FILE]

`run` appends to the log (several runs, one list) and sets OPENLOG_FILE / OPENLOG_PREFIX
(names with no project prefix, so a harness that strips its own prefix from a child's
environment keeps them). On macOS it refuses a command under /usr/bin, /bin, /sbin or
/System: System Integrity Protection strips DYLD_* from those programs and from all they
start (timeout, env, the system python3), and the log comes out silently empty.
`required` keeps the paths that opened successfully ("ok"), under DIR/--under, as
DIR-relative POSIX paths, sorted and unique; paths a run only probed ("miss") are left
out. The list holds file names only, never data: safe to commit.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIP_DIRS = ("/usr/bin/", "/bin/", "/sbin/", "/usr/sbin/", "/usr/libexec/", "/System/")


def lib_name() -> str:
    return "libopenlog.dylib" if sys.platform == "darwin" else "libopenlog.so"


def build(out: Path) -> Path:
    if sys.platform not in ("darwin",) and not sys.platform.startswith("linux"):
        raise SystemExit("openlog: macOS and Linux only (no Windows interposer)")
    cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
    if not cc:
        raise SystemExit("openlog: no C compiler (cc) on PATH")
    out.mkdir(parents=True, exist_ok=True)
    lib = out / lib_name()
    flags = ["-dynamiclib"] if sys.platform == "darwin" else ["-shared", "-fPIC"]
    tail = [] if sys.platform == "darwin" else ["-ldl"]
    subprocess.run([cc, "-O2", *flags, "-o", str(lib), str(HERE / "openlog.c"), *tail], check=True)
    return lib


def sip_protected(cmd0: str) -> bool:
    path = shutil.which(cmd0) or cmd0
    real = os.path.realpath(path)
    return sys.platform == "darwin" and any(real.startswith(d) or path.startswith(d) for d in SIP_DIRS)


def run(cmd: list[str], log: Path, lib: Path, prefix: str | None) -> int:
    if not cmd:
        raise SystemExit("openlog run: give the command after --")
    if sip_protected(cmd[0]):
        raise SystemExit(f"openlog: {cmd[0]} is a system program; macOS strips DYLD_* from it and its "
                         "children. Start the port (or a non-system python) directly.")
    env = dict(os.environ, OPENLOG_FILE=str(log.resolve()))
    if prefix:
        env["OPENLOG_PREFIX"] = prefix
    key = "DYLD_INSERT_LIBRARIES" if sys.platform == "darwin" else "LD_PRELOAD"
    env[key] = str(lib.resolve()) + (os.pathsep + env[key] if env.get(key) else "")
    log.parent.mkdir(parents=True, exist_ok=True)
    return subprocess.run(cmd, env=env).returncode


def required(log: Path, root: Path, under: str = "") -> list[str]:
    root = root.resolve()
    keep = set()
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        state, _, path = line.partition("\t")
        if state != "ok" or not path:
            continue
        p = Path(path)
        p = (p if p.is_absolute() else root / p).resolve()
        try:
            rel = p.relative_to(root).as_posix()
        except ValueError:
            continue
        if rel.startswith(under) and not p.is_dir():
            keep.add(rel)
    return sorted(keep)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="what", required=True)
    b = sub.add_parser("build")
    b.add_argument("--out", type=Path, default=Path("build/openlog"))
    r = sub.add_parser("run")
    r.add_argument("--log", type=Path, required=True)
    r.add_argument("--prefix")
    r.add_argument("--lib", type=Path)
    r.add_argument("cmd", nargs=argparse.REMAINDER)
    q = sub.add_parser("required")
    q.add_argument("--log", type=Path, required=True)
    q.add_argument("--root", type=Path, required=True)
    q.add_argument("--under", default="")
    q.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    if a.what == "build":
        print(build(a.out))
        return 0
    if a.what == "run":
        cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
        lib = a.lib or build(Path("build/openlog"))
        return run(cmd, a.log, lib, a.prefix)
    rows = required(a.log, a.root, a.under)
    text = "".join(f"{r}\n" for r in rows)
    if a.out:
        a.out.write_text("# files a logged run opened (openlog.py required); names only, no data\n" + text,
                         encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
