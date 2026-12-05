#!/usr/bin/env python3
"""Verify a list of funcs at once: objdiff each obj vs expected, print match%.

Origin: <decomp>/tools/match/verify_batch.py @ 61be81f3
Status: needs-config (paths from ps2project.toml)
Adapt:  nothing else.

One process for the whole list (a per-function python/shell spawn loop stalled).
It measures whatever objects are ON DISK: run the build first, or the ranking is
stale (a wave ranked from stale objects was one of the measured time sinks).
A 100% here also requires the .text size check, which this prints as OVERSIZE.

Usage: verify_batch.py LISTFILE     -> also writes <scratch>/verify_pass.txt
"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matchlib as ML

funcs = [l.strip() for l in open(sys.argv[1]) if l.strip()]
passed = []
for f in funcs:
    e, o = f"{ML.EXPECTED}/{f}.o", f"{ML.OBJ}/{f}.o"
    if not (os.path.exists(e) and os.path.exists(o)):
        print(f"{f} MISSING"); continue
    pct = ML.objdiff_pct(e, o, f)
    ok = ML.is_true_match(pct, ML.text_size(o), ML.text_size(e))
    print(f"{f} {pct if pct is not None else 'ERR'}{' OVERSIZE' if pct == 100.0 and not ok else ''}")
    if ok:
        passed.append(f)
os.makedirs(ML.SCRATCH, exist_ok=True)
open(f"{ML.SCRATCH}/verify_pass.txt", "w").write("\n".join(passed) + ("\n" if passed else ""))
print(f"PASS {len(passed)}/{len(funcs)}")
