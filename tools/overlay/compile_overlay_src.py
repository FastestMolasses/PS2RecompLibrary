#!/usr/bin/env python3
# Origin: <decomp>/tools/overlay/compile_overlay_src.py @ edcd99d9
# Status: needs-config
# Adapt: compiler table from [tool.build], default flags from [overlays] default_cflags.
#        Run it before the overlay stage of the gate: the gate does not compile overlay C.
"""tools/overlay/compile_overlay_src.py

Compile every .c under src/overlays/AREAXX/ into
build/overlays/AREAXX/obj/<stem>.o via mwccmips (run under qemu-i386 wibo32).

Per-file CFLAGS may be supplied as a "// CFLAGS: ..." comment on the first
non-blank line of the .c file (same convention as tools/decomp/build.py).
Default is "-O4,p -sdatathreshold 4". A "// COMPILER: mwcc233" (or mwcc24,
mwcc30, mwcc301) line selects a CodeWarrior point release the same way
tools/decomp/build.py does (Extermination never installed the last two; see
build.py's compile_cmd). A file whose first non-empty line is "// NEARMISS"
(write it as line 1) is readable reference C that is not byte-identical yet: it is
not compiled, and
any stale object for it is removed so the overlay links that function from
its splat .s.

Usage (inside the toolchain container):
    python3 tools/overlay/compile_overlay_src.py AREA18
    python3 tools/overlay/compile_overlay_src.py --all
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / "decomp"))
from _project import P  # noqa: E402  (ps2project.toml access)
import _ovl  # noqa: E402  (overlay settings from [overlays])

ROOT = P.root
_HERE = Path(__file__).resolve().parent
DEFAULT_CFLAGS = _ovl.DEFAULT_CFLAGS
DEFAULT_EXE = _ovl.DEFAULT_EXE
# Same point-release table as tools/decomp/build.py compile_cmd().
MWCC = _ovl.COMPILER_EXES


def file_cflags(src: Path) -> str:
    """Return the CFLAGS for a .c file. Scans the file's leading comment block
    (any consecutive // comment lines at the top) for `// CFLAGS:` and returns
    its value. Falls back to DEFAULT_CFLAGS if not found."""
    try:
        with src.open() as f:
            for line in f:
                s = line.strip()
                if not s:
                    continue
                if not s.startswith("//"):
                    break  # comment block ended
                if s.startswith("// CFLAGS:"):
                    return s[len("// CFLAGS:"):].strip()
    except OSError:
        pass
    return DEFAULT_CFLAGS


def file_compiler(src: Path) -> str:
    """'// COMPILER: ...' from the leading comment block ('' if absent)."""
    try:
        with src.open() as f:
            for line in f:
                s = line.strip()
                if not s:
                    continue
                if not s.startswith("//"):
                    break
                if s.startswith("// COMPILER:"):
                    return s[len("// COMPILER:"):].strip()
    except OSError:
        pass
    return ""


def is_nearmiss(src: Path) -> bool:
    """`// NEARMISS` on the first non-empty line: the same test as
    tools/decomp/build.py is_asm_stub(), fill_unmatched.py and
    audit_link_provenance.py (this copy read the literal first line until the
    source's 0183ab84; no overlay source differed between the two readings)."""
    try:
        with src.open() as f:
            for line in f:
                line = line.strip()
                if line:
                    return line.startswith("// NEARMISS")
    except OSError:
        pass
    return False


def compile_one(c_src: Path, out_obj: Path) -> int:
    out_obj.parent.mkdir(parents=True, exist_ok=True)
    flags = file_cflags(c_src)
    exe = MWCC.get(file_compiler(c_src), DEFAULT_EXE)
    cmd = _ovl.RUNNER.split() + [exe,
           "-c"] + flags.split() + ["-o", str(out_obj.relative_to(ROOT)),
                                    str(c_src.relative_to(ROOT))]
    r = subprocess.run(cmd, cwd=ROOT)
    return r.returncode


def process_area(area: str) -> int:
    src_dir = ROOT / "src" / "overlays" / area
    obj_dir = ROOT / "build" / "overlays" / area / "obj"
    if not src_dir.exists():
        print(f"[compile_overlay_src] no src for {area}, skipping")
        return 0
    sources = sorted(src_dir.glob("*.c"))
    if not sources:
        print(f"[compile_overlay_src] {area}: no .c files in {src_dir.relative_to(ROOT)}")
        return 0
    errors = 0
    # obj/ mirrors src/: drop objects whose source was removed (for example
    # splat pieces now covered by a merged C function), since fill_overlay.py
    # prefers any object it finds there over the splat .s.
    if obj_dir.exists():
        stems = {c.stem for c in sources}
        for o in obj_dir.glob("*.o"):
            if o.stem not in stems:
                o.unlink()
                print(f"[compile_overlay_src] {area}: removed stale obj/{o.name}")
    for c in sources:
        out_o = obj_dir / f"{c.stem}.o"
        if is_nearmiss(c):
            if out_o.exists():
                out_o.unlink()
            print(f"[compile_overlay_src] {area}/{c.name}  NEARMISS (not compiled)")
            continue
        rc = compile_one(c, out_o)
        status = "OK" if rc == 0 else f"FAIL rc={rc}"
        print(f"[compile_overlay_src] {area}/{c.name} -> {out_o.name}  {status}")
        if rc != 0:
            errors += 1
    return errors


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("area", nargs="?", help="Overlay name, e.g. AREA18")
    g.add_argument("--all", action="store_true",
                   help="Compile all src/overlays/AREA*/")
    args = ap.parse_args()

    if args.all:
        areas = sorted(p.name for p in (ROOT / "src" / "overlays").iterdir()
                       if p.is_dir())
    else:
        areas = [args.area.upper()]

    total_errors = 0
    for a in areas:
        total_errors += process_area(a)
    return 1 if total_errors else 0


if __name__ == "__main__":
    sys.exit(main())
