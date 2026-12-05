#!/usr/bin/env python3
"""List near-miss files that declare a callee with a different parameter count than
that callee's own byte-matched DEFINITION.

Origin: <decomp>/build/agentkit/protoscan.py @ 61be81f3 working tree (untracked
        scratch tool of the final matching waves; our own code)
Status: needs-config ([paths] src)
Adapt:  the "is this file compiled C" test (first-line markers, inline-asm bodies).

Wrong callee prototypes were the number one cause of fake "compiler walls" in the
final wave: an extern declared `(void)` whose definition takes two arguments changes
the caller's argument setup, and the residual reads as register colouring. This is the
stronger sibling of ../audit_protos.py (which votes among callers' declarations): here
the authority is the definition itself, in a file that compiles to the original bytes.
Hints only: check each against the target's argument-register setup. A mismatch that
moves no float between register classes is usually inert.

Output: one line per finding, highest near-miss percentage first:
    <pct> <near-miss file> <callee> <declared params> <defined params>
"""
import os, pathlib, re, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import matchlib as ML

src = pathlib.Path(ML.SRC)
def strip(t): return re.sub(r"//[^\n]*|/\*.*?\*/", " ", t, flags=re.S)
def nparams(p):
    p = p.strip()
    if p == "": return None          # K&R / unprototyped: says nothing
    if p == "void": return 0
    if "..." in p: return None
    depth = 0; n = 1
    for ch in p:
        if ch == "(": depth += 1
        elif ch == ")": depth -= 1
        elif ch == "," and depth == 0: n += 1
    return n
defs = {}
for f in src.glob("*.c"):
    raw0 = f.read_text(errors="ignore")
    if ML.status(str(f)) != "matched" or re.search(r"^\s*asm\b|__asm__|\basm\s+(void|int|\w+\s*\*?\s*\w+\s*\()", raw0, re.M):
        continue
    t = strip(raw0)
    m = re.search(r"^[A-Za-z_][\w \*]*?\b(" + re.escape(f.stem) + r")\s*\(([^)]*)\)\s*\{", t, re.M)
    if m: defs[f.stem] = nparams(m.group(2))
hits = []
for f in src.glob("*.c"):
    if ML.status(str(f)) != "nearmiss": continue
    raw = f.read_text(errors="ignore")
    t = strip(raw)
    pct = re.search(r"objdiff ([0-9.]+)%", raw)
    for m in re.finditer(r"^\s*(?:extern\s+)?[A-Za-z_][\w \*]*?\b(\w+)\s*\(([^)]*)\)\s*;", t, re.M):
        name, p = m.group(1), m.group(2)
        if name in defs and defs[name] is not None:
            n = nparams(p)
            if n is not None and n != defs[name]:
                hits.append((float(pct.group(1)) if pct else 0, f.stem, name, n, defs[name]))
for h in sorted(set(hits), reverse=True): print(*h)
