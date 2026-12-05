#!/usr/bin/env python3
"""m2c -> compile -> objdiff baseline harness: how close is raw m2c output?

Origin: <decomp>/tools/match/baseline.py @ 61be81f3
Status: needs-config (paths, container image and compiler come from ps2project.toml)
Adapt:  [tool.match] m2c, m2c_target, m2c_prelude, default_compiler, baseline_flags.

For each function: run m2c (host) on the splat .s, prepend the prelude, compile with
the default CodeWarrior build (container), assemble the splat target (container),
objdiff (host). Prints the m2c-only match% per function, best first. Use it to rank
a candidate pool before spending agents on it; it does NOT say a low-baseline
function is hard (agents routinely fix an m2c signature/type/stride bug and jump
55% -> 96%).

Scratch only: writes <scratch>/{src,obj,exp}. Never touches the canonical obj/expected.
The target here is assembled from the RAW splat .s (no build normalization), which is
fine for ranking and wrong for deciding a match: integrate_nearmiss.py decides.

Usage: baseline.py FUNC [FUNC ...]
"""
import os, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matchlib as ML
from m2c_clean import clean

A = ML.ASM
PROTO = ML.SCRATCH
DEFAULT_FLAGS = str(ML._M.get("baseline_flags", ML.DEFAULT_FLAGS + " -sdatathreshold 0"))

for d in ("src", "obj", "exp"):
    os.makedirs(f"{PROTO}/{d}", exist_ok=True)

def jtbl_inputs(func):
    """If `func` is a jump-table dispatcher, resymbolize its tables and return the
    (func.s, jtbl.s) pair m2c needs; otherwise None. (Only <scratch>/jtbl/ is written;
    the canonical splat .s is never modified.)"""
    try:
        r = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "jtbl_prep.py"), func],
                           capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return None
    out = r.stdout.strip()
    if not out or out == "NOJTBL" or out.startswith("ERROR"):
        return None
    parts = out.split()
    if len(parts) == 2 and all(os.path.exists(p) for p in parts):
        return parts
    return None

def m2c(func):
    sp = f"{A}/{func}.s"
    if not os.path.exists(sp):
        return None
    inputs = jtbl_inputs(func) or [sp]
    cmd = [ML.PYTHON, ML.M2C, "--target", ML.M2C_TARGET, "--valid-syntax"]
    # A context file is honoured when present, but measured to HURT under mwcc: more
    # specific argument types -> more "cannot convert" compile failures (53 -> 22
    # compiled on one sample). Default is no context, every unknown an int.
    if os.path.exists(f"{PROTO}/context.c"):
        cmd += ["--context", f"{PROTO}/context.c"]
    cmd += inputs
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return None
    if r.returncode != 0 or not r.stdout.strip():
        return None
    return clean(r.stdout)

def write_src(func, body, flags):
    prelude = open(ML.M2C_PRELUDE).read()
    with open(f"{PROTO}/src/{func}.c", "w") as f:
        f.write(f"// CFLAGS: {flags}\n")
        f.write(prelude)
        f.write("\n")
        f.write(body)

def container_build(funcs, flags):
    # write a batch script to disk and run it in ONE container (robust vs huge -c args)
    with open(f"{PROTO}/funcs.lst", "w") as f:
        f.write("\n".join(funcs) + "\n")
    asm = ML.assemble_cmd('"$A/$fn.s"', '"$P/exp/$fn.o"')
    cc = ML.compile_cmd(ML.DEFAULT_COMPILER, "$FLAGS", '"$P/src/$fn.c"', '"$P/obj/$fn.o"')
    batch = f"""#!/bin/sh
A={A}; P={PROTO}; FLAGS="{flags}"
while read fn; do
  [ -z "$fn" ] && continue
  timeout 60 {asm} 2>/dev/null
  timeout 60 {cc} >/dev/null 2>>"$P/cc_err.txt" \\
      || echo "CCFAIL:$fn" >>"$P/cc_err.txt"
done < "$P/funcs.lst"
echo BATCH_DONE
"""
    with open(f"{PROTO}/batch.sh", "w") as f:
        f.write(batch)
    r = ML.container(f"sh {PROTO}/batch.sh", "mwcc")
    with open(f"{PROTO}/baseline_log.txt", "w") as f:
        f.write("STDOUT:\n" + r.stdout + "\nSTDERR:\n" + r.stderr)

def main():
    funcs = [x for x in sys.argv[1:] if os.path.exists(f"{A}/{x}.s")]
    flags = DEFAULT_FLAGS
    open(f"{PROTO}/cc_err.txt", "w").close()
    ok, m2c_fail = [], []
    for fn in funcs:
        body = m2c(fn)
        if body is None:
            m2c_fail.append(fn); continue
        write_src(fn, body, flags)
        ok.append(fn)
    if ok:
        container_build(ok, flags)
    results = []
    cc_err = open(f"{PROTO}/cc_err.txt").read()
    ccfail = set(l.split(":")[1] for l in cc_err.splitlines() if l.startswith("CCFAIL:"))
    for fn in ok:
        if fn in ccfail or not os.path.exists(f"{PROTO}/obj/{fn}.o"):
            results.append((fn, "CCFAIL")); continue
        pct = ML.objdiff_pct(f"{PROTO}/exp/{fn}.o", f"{PROTO}/obj/{fn}.o", fn)
        results.append((fn, pct if pct is not None else "NODIFF"))
    for fn in m2c_fail:
        results.append((fn, "M2CFAIL"))
    # sort: numeric desc, then failures
    def key(r):
        return r[1] if isinstance(r[1], float) else -1
    results.sort(key=key, reverse=True)
    for fn, pct in results:
        print(f"{pct if not isinstance(pct,float) else f'{pct:6.2f}'}  {fn}")

if __name__ == "__main__":
    main()
