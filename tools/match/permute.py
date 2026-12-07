#!/usr/bin/env python3
"""Permute driver: m2c base.c -> decomp-permuter, one function at a time.

Origin: <decomp>/tools/match/permute.py @ 694f77d1
Status: needs-config ([tool.match] permuter_dir, m2c, m2c_prelude; container image)
Adapt:  permuter_wrappers/run_func.sh must be installed in your permuter checkout
        (see permuter_wrappers/README.md).

For each func: regenerate m2c C, inline the prelude, write
<permuter>/work/<func>/base.c, then run run_func.sh inside the container
(auto-randomize unless base.c already has PERM_* macros). A true 100% lands in
<permuter>/work/<func>/output-0-*/source.c.

This seeds the permuter with RAW m2c output, which is the weakest way to use it: the
permuter only closes register-order / arrangement residuals of an already-correct
body. Prefer a hand-finished near-miss as base.c (permuter_wrappers/run_func233.sh)
and re-score every result with objdiff: the permuter's score is not objdiff's.

Usage: permute.py [--sdt N] [--tmo SECONDS] [--jobs J] FUNC [FUNC ...]
"""
import os, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matchlib as ML
from m2c_clean import clean

A = ML.ASM
PERM = ML.PERMUTER

def m2c(func):
    r = subprocess.run([ML.PYTHON, ML.M2C, "--target", ML.M2C_TARGET, "--valid-syntax", f"{A}/{func}.s"],
                       capture_output=True, text=True, timeout=90)
    if not (r.returncode == 0 and r.stdout.strip()):
        return None
    return clean(r.stdout)

def write_base(func):
    body = m2c(func)
    if not body:
        return False
    d = f"{PERM}/work/{func}"
    os.makedirs(d, exist_ok=True)
    prelude = open(ML.M2C_PRELUDE).read()
    with open(f"{d}/base.c", "w") as f:
        f.write(prelude + "\n" + body)
    return True

def run_one(func, sdt, tmo, jobs):
    log = f"{PERM}/work/{func}/run.log"
    cmd = f"{PERM}/run_func.sh {func} {sdt} {tmo} {jobs} > {log} 2>&1; cat {log}"
    r = ML.container(cmd)
    out = r.stdout + r.stderr
    # surface the meaningful lines
    keep = [l for l in out.splitlines()
            if any(k in l for k in ("score", "found", "output-", "ERROR", "base ", "perm", "Traceback", "Error"))]
    print(f"\n===== {func} (sdt={sdt}) =====")
    print("\n".join(keep[-25:]) if keep else out[-1500:])
    found = os.path.exists(f"{PERM}/work/{func}") and any(
        n.startswith("output-0-") for n in os.listdir(f"{PERM}/work/{func}"))
    print(f"RESULT {func}: {'MATCH(0)' if found else 'no-zero'}")
    return found

def main():
    args = sys.argv[1:]
    sdt, tmo, jobs = "0", "600", "4"
    funcs = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--sdt": sdt = args[i+1]; i += 2
        elif a == "--tmo": tmo = args[i+1]; i += 2
        elif a == "--jobs": jobs = args[i+1]; i += 2
        elif not a.startswith("-"): funcs.append(a); i += 1
        else: i += 1
    matched = []
    for fn in funcs:
        if not write_base(fn):
            print(f"{fn}: m2c failed, skip"); continue
        if run_one(fn, sdt, tmo, jobs):
            matched.append(fn)
    print(f"\n==== permute summary: {len(matched)}/{len(funcs)} reached score 0 ====")
    for m in matched:
        print(" MATCH:", m)

if __name__ == "__main__":
    main()
