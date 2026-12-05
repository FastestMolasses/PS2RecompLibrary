#!/usr/bin/env python3
"""Hardened wave integrator (matches only): integrate claimed matches, verify each at
canonical objdiff 100% AND .text size, keep only true matches.

Origin: <decomp>/tools/match/integrate_wave.py @ edcd99d9
Status: needs-config; SUPERSEDED by integrate_nearmiss.py (which also keeps near-misses
        and builds the target through the build's normalization). Kept because it is
        the smallest complete example of the two guards every integrator needs.
        Known gaps (use integrate_nearmiss.py for new work): it still assembles the raw
        splat .s for a missing expected object and trusts an existing one, so a function
        with its own jump table or a normalization fixup can score below its true
        match; and it has no rollback when a step fails.
Adapt:  [tool.match] compilers / inject_relocs (set to "" when your objects need no
        relocation injection).

ONE container call for all compiles (rapid-fire container starts wedged the service).
Relocation injection + objdiff run host-side in this single process.

Usage: integrate_wave.py <workflow_output.json>
Prints per-func result; writes the kept (100%) func list to <scratch>/wave_pass.txt.
Restores src for any func that does not reach 100% (keeps the prior stub / asm body).
"""
import os, shutil, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matchlib as ML

A = ML.ASM
INJECT = str(ML._M.get("inject_relocs", "tools/decomp/inject_relocs.py"))
os.makedirs(ML.SCRATCH, exist_ok=True)
PASS = f"{ML.SCRATCH}/wave_pass.txt"

rows = ML.load_wave(sys.argv[1])
matched = [r for r in rows if r.get("matched") and (r.get("c_source") or "").strip()]
print(f"workflow: {len(rows)} funcs, {len(matched)} claimed matched")
if not matched:
    open(PASS, "w").write("")
    sys.exit(0)

# 1. back up + write candidate src
bakdir = f"{ML.SCRATCH}/bakwave"
os.makedirs(bakdir, exist_ok=True)
bak = {}
for r in matched:
    f = r["func"]; p = f"{ML.SRC}/{f}.c"
    if os.path.exists(p):
        bak[f] = f"{bakdir}/{f}.c"; shutil.copy(p, bak[f])
    open(p, "w").write(r["c_source"])

# 2. one container call: assemble missing expected + compile each
parts = []
for r in matched:
    f = r["func"]; text = r["c_source"]; comp, fl = ML.directives(text)
    parts.append(f'[ -f {ML.EXPECTED}/{f}.o ] || ' + ML.assemble_cmd(f"{A}/{f}.s", f"{ML.EXPECTED}/{f}.o") + " 2>/dev/null")
    parts.append(ML.compile_cmd(comp, fl, f"{ML.SRC}/{f}.c", f"{ML.OBJ}/{f}.o", text) + " >/dev/null 2>&1")
print("compiling (one container call)...")
ML.container("; ".join(parts) + "; echo BATCH_DONE", timeout=900)

# 3. inject relocs (host) + objdiff (host)
kept = []
for r in matched:
    f = r["func"]; comp, _ = ML.directives(r["c_source"])
    if INJECT and not ML.is_gcc(comp):
        subprocess.run([sys.executable, INJECT, f], capture_output=True)
    p = ML.objdiff_pct(f"{ML.EXPECTED}/{f}.o", f"{ML.OBJ}/{f}.o", f)
    # Reject only OVERSIZE: objdiff scores the expected instructions and ignores EXTRA
    # trailing compiled ones, so compiled > expected can read 100% and then shift the
    # link (Extermination example: one function 0x6c vs 0x34 broke clean-build
    # byte-identity for weeks). Undersize is alignment/gap padding that the link fill
    # pads back, and objdiff already reports missing real instructions as < 100%.
    ts_o, ts_e = ML.text_size(f"{ML.OBJ}/{f}.o"), ML.text_size(f"{ML.EXPECTED}/{f}.o")
    oversize = (ts_o is not None and ts_e is not None and ts_o > ts_e)
    ok = p == 100.0 and not oversize
    note = f" OVERSIZE text={ts_o:#x} vs expected={ts_e:#x}" if oversize else ""
    print(f"  {f} -> {p} {'KEEP' if ok else 'REVERT'}{note}")
    if ok:
        kept.append(f)
    elif f in bak:
        shutil.copy(bak[f], f"{ML.SRC}/{f}.c")  # restore prior stub / asm body
open(PASS, "w").write("\n".join(kept) + ("\n" if kept else ""))
print(f"KEPT {len(kept)}/{len(matched)} at canonical 100%")
