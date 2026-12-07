#!/usr/bin/env python3
"""Cross-reference a port's source against the sibling decomp's recovered C.

Origin: <port>/tools/xref_decomp.py @ 6f123884
Status: needs-config (untested on a second game)
Adapt:  where the two repositories are: --port / --decomp, or PS2_PORT_ROOT /
        PS2_DECOMP_ROOT, or the keys tools/testing/audit_claims.py already uses
        in ps2project.toml ([tool.audit_claims] port_root, decomp_root; a
        [tool.xref_decomp] table overrides them). Which addresses are code:
        --code-range LO:HI, or [target] load_vaddr + load_filesz. It assumes one src/<name>.c per function in the decomp,
        splat names func_XXXXXXXX, "// NEARMISS" on line 1, INCLUDE_ASM stubs
        and config/symbol_addrs.txt. Change STUBMARK to the words your port
        uses for honest placeholders.

WHY THIS EXISTS. A port that is written ahead of the decompilation is partly a
structural sketch: the frame/task architecture may be faithful, but individual
behaviours get filled in from observation and marked "placeholder",
"approximate" or "invented". Meanwhile the decomp recovers those same functions
as byte-matched C. This tool finds the overlap: the places where the port is
guessing about a function whose exact behaviour is now KNOWN. Its --json output
is the input of port_fidelity_wave.js.

It reads only:
  * the port's src/ (for func_XXXXXXXX / 0xXXXXXXXX references and stub markers)
  * the decomp's src/ headers and config/symbol_addrs.txt (for status)

It never copies disc-derived material; the decomp's src/*.c is our own C.

Status of a referenced original function in the decomp:
  matched   byte-identical C exists. Port it faithfully; this is ground truth.
  nearmiss  readable C exists, body correct, not byte-identical. Still a good
            port source: the logic is right, only codegen differs.
  stub      still undecompiled. The port cannot be made faithful here yet.
  absent    not a function we have at all (bad reference, or data).

Usage:
  tools/xref_decomp.py                 # summary + priority list
  tools/xref_decomp.py --file F        # detail for one port file
  tools/xref_decomp.py --ready         # only refs whose decomp C is usable now
  tools/xref_decomp.py --json out.json # machine-readable, for wave input
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

REF = re.compile(r'\b(func_[0-9A-Fa-f]{8})\b|\b(0x[0-9A-Fa-f]{8})\b')
STUBMARK = re.compile(r'placeholder|approximat|invented|guess|TODO|FIXME|\bstub\b', re.I)
DEFAULT_CODE_RANGE = (0x00100000, 0x02000000)   # EE user memory


def project():
    """The nearest ps2project.toml as a Project, or None."""
    here = Path(__file__).resolve().parent
    for cand in (here.parent / 'common', here / 'common', here):
        if (cand / 'ps2project.py').is_file():
            sys.path.insert(0, str(cand))
            break
    try:
        import ps2project
        return ps2project.load()
    except Exception:
        return None


def resolve_roots(args) -> tuple[str, str, tuple[int, int]]:
    cfg = project()
    # The same keys tools/testing/audit_claims.py reads; [tool.xref_decomp] overrides.
    keys = {}
    if cfg:
        keys = dict(cfg.tool('audit_claims'))
        keys.update(cfg.tool('xref_decomp'))

    def from_cfg(name):
        return os.path.abspath(os.path.join(str(cfg.root), keys[name])) if cfg and keys.get(name) else None

    port = (args.port or os.environ.get('PS2_PORT_ROOT') or from_cfg('port_root')
            or (str(cfg.root) if cfg else os.getcwd()))
    decomp = args.decomp or os.environ.get('PS2_DECOMP_ROOT') or from_cfg('decomp_root')
    if not decomp:
        sys.exit('xref_decomp: where is the decomp repo? Pass --decomp, set '
                 'PS2_DECOMP_ROOT, or add decomp_root to [tool.audit_claims] in ps2project.toml')
    rng = DEFAULT_CODE_RANGE
    if args.code_range:
        lo, hi = args.code_range.split(':')
        rng = (int(lo, 0), int(hi, 0))
    elif cfg and 'load_vaddr' in cfg.target and 'load_filesz' in cfg.target:
        lo = int(cfg.target['load_vaddr'])
        rng = (lo, lo + int(cfg.target['load_filesz']))
    if not os.path.isdir(os.path.join(decomp, 'src')):
        sys.exit(f'xref_decomp: no src/ in the decomp repo at {decomp}')
    return port, decomp, rng


def decomp_status(decomp: str, name: str) -> str:
    p = os.path.join(decomp, "src", f"{name}.c")
    if not os.path.exists(p):
        return "absent"
    try:
        with open(p, errors="ignore") as f:
            head = f.read(200)
    except OSError:
        return "absent"
    if head.startswith("// NEARMISS"):
        return "nearmiss"
    if "INCLUDE_ASM" in head:
        return "stub"
    return "matched"


def addr_to_name(decomp: str) -> dict[str, str]:
    """Map XXXXXXXX -> current decomp symbol name (a semantic name wins)."""
    out: dict[str, str] = {}
    sa = os.path.join(decomp, "config", "symbol_addrs.txt")
    if os.path.exists(sa):
        for line in open(sa, errors="ignore"):
            m = re.match(r'\s*(\w+)\s*=\s*0x([0-9A-Fa-f]{8})\s*;.*type:func', line)
            if m:
                out[m.group(2).upper()] = m.group(1)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", help="the port repository (default: the project root / cwd)")
    ap.add_argument("--decomp", help="the decomp repository")
    ap.add_argument("--code-range", help="LO:HI of original code addresses")
    ap.add_argument("--file")
    ap.add_argument("--ready", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args()

    port, decomp, (lo_addr, hi_addr) = resolve_roots(a)
    a2n = addr_to_name(decomp)

    # port file -> {original name: {status, count, flagged, lines}}
    per_file: dict[str, dict[str, dict]] = defaultdict(dict)
    for root, _dirs, files in os.walk(os.path.join(port, "src")):
        for fn in files:
            if not fn.endswith((".c", ".h")):
                continue
            path = os.path.join(root, fn)
            rel = os.path.relpath(path, port)
            try:
                lines = open(path, errors="ignore").read().splitlines()
            except OSError:
                continue
            for i, line in enumerate(lines):
                for m in REF.finditer(line):
                    if m.group(1):
                        name = m.group(1)
                    else:
                        if not lo_addr <= int(m.group(2), 16) < hi_addr:
                            continue        # not an original code address
                        addr = m.group(2)[2:].upper()
                        name = a2n.get(addr, f"func_{addr}")
                    st = decomp_status(decomp, name)
                    # is this reference near a stub marker? (same line or +-3)
                    ctx = "\n".join(lines[max(0, i - 3): i + 4])
                    e = per_file[rel].setdefault(
                        name, {"status": st, "count": 0, "flagged": False, "lines": []})
                    e["count"] += 1
                    e["lines"].append(i + 1)
                    if STUBMARK.search(ctx):
                        e["flagged"] = True

    if a.file:
        sel = {k: v for k, v in per_file.items() if a.file in k}
    else:
        sel = per_file

    if a.json:
        json.dump(sel, open(a.json, "w"), indent=1)
        print(f"wrote {a.json}")

    # ---- summary
    tally: dict[str, int] = defaultdict(int)
    uniq: dict[str, str] = {}
    for refs in sel.values():
        for name, e in refs.items():
            uniq[name] = e["status"]
    for st in uniq.values():
        tally[st] += 1
    print(f"port files referencing original functions: {len(sel)}")
    print(f"distinct original functions referenced:    {len(uniq)}")
    for st in ("matched", "nearmiss", "stub", "absent"):
        print(f"    {st:9s} {tally[st]:4d}")

    usable = {n for n, s in uniq.items() if s in ("matched", "nearmiss")}
    print(f"\n  -> {len(usable)} referenced functions have usable decomp C today")

    # ---- priority: port files that GUESS about functions we now know exactly
    print("\n=== priority: port code flagged as placeholder/approximate whose")
    print("=== original counterpart is already recovered in the decomp")
    rows = []
    for rel, refs in sel.items():
        ready = [(n, e) for n, e in refs.items()
                 if e["flagged"] and e["status"] in ("matched", "nearmiss")]
        if ready:
            rows.append((len(ready), rel, ready))
    for cnt, rel, ready in sorted(rows, reverse=True):
        print(f"\n  {rel}  ({cnt} fixable reference(s))")
        for n, e in sorted(ready, key=lambda kv: -kv[1]["count"])[:12]:
            ln = ",".join(str(x) for x in e["lines"][:4])
            print(f"      {n:28s} {e['status']:8s} x{e['count']:<3d} line {ln}")
    if not rows and a.ready:
        print("  (none)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
