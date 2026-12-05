#!/usr/bin/env python3
"""Unified wave integrator with NEARMISS support (THE integrator).

Origin: <decomp>/tools/match/integrate_nearmiss.py @ edcd99d9
Status: needs-config (untested on a second game; test_integrate_nearmiss.py covers the
        guards with synthetic objects and was run against this copy)
Adapt:  [tool.match] compilers, nearmiss_registry, inject_relocs, build_module_dir.
        It needs the project's build module to expose normalize_asm(name) and
        renormalize_expected(names) (tools/decomp/build.py in this library's layout).
Changed from the origin: paths/compilers come from the config; report files go to
        <scratch>/ instead of /tmp. prepare_scoring() runs inside the rollback block
        (fixed here first; the origin took the same fix in 0183ab84, before which a
        failure there left candidate sources in src/).

For a wave output JSON, integrate every result that carries c_source:
  * compiles == 100% and not oversize  -> KEEP as a true byte-match (normal unit).
  * NEARMISS_MIN <= compiled% < 100    -> commit as a // NEARMISS file (documented
    header: re-measured %, compiler, divergence reason from the agent's `wall`), and
    drop the compiled object so the linker fills the bytes from the original's
    disassembly (the linked executable stays byte-identical).
  * otherwise -> restore the prior stub / asm body.

The agent's own percentage is never read. Agents overclaim; every number is
re-measured here, through the same target construction the build uses.

Object similarity alone cannot establish correct logic or classify a compiler
artifact: agents should return audited readable candidates, not just 100% matches.

Usage: integrate_nearmiss.py <workflow_output.json> [NEARMISS_MIN(default 50)]
       integrate_nearmiss.py <workflow_output.json> --score-only
           measure only: restore every source, touch no registry
A failure at any step (compile, scoring preparation, measurement) restores every
candidate's prior source.
"""
import os, re, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matchlib as ML

A = ML.ASM
INJECT = str(ML._M.get("inject_relocs", "tools/decomp/inject_relocs.py"))
SCORE_ONLY = "--score-only" in sys.argv
_pos = [a for a in sys.argv[1:] if not a.startswith("--")]
if not _pos:        # no wave file: say how to call it instead of an IndexError
    sys.exit(__doc__[__doc__.index("Usage:"):])
NEARMISS_MIN = float(_pos[1]) if len(_pos) > 1 else float(ML._M.get("nearmiss_floor", 50.0))

rows = ML.load_wave(_pos[0])
cand = [r for r in rows if (r.get("c_source") or "").strip()]
print(f"workflow: {len(rows)} funcs, {len(cand)} with c_source")
if not cand:
    sys.exit(0)

# One candidate per function: repeated entries would overwrite the original
# backup and measure the last source while reporting an earlier candidate.
names = [r["func"] for r in cand]
if len(set(names)) != len(names):
    sys.exit("duplicate function candidates; no files changed")

def directives(text):
    return ML.directives(text)

bak = {}
for r in cand:
    f = r["func"]; p = f"{ML.SRC}/{f}.c"
    with open(p, "rb") as fp:
        bak[f] = fp.read()

def restore_source(f):
    """Restore the exact prior source, including an existing NEARMISS header."""
    p = f"{ML.SRC}/{f}.c"
    with open(p, "wb") as fp:
        fp.write(bak[f])
    with open(p, "rb") as fp:
        if fp.read() != bak[f]:
            raise RuntimeError(f"{f}: source backup restoration failed")
    for directory in (ML.OBJ, ML.EXPECTED):
        path = f"{directory}/{f}.o"
        if os.path.exists(path):
            os.remove(path)

# The expected object MUST be built from the normalized .s, exactly as the build
# does it: that applies the assembler-syntax and invented-symbol fixups AND appends
# the function's own jump-table rodata. Assembling the raw splat .s here instead left
# the table symbol undefined-external, so a dispatcher that genuinely byte-matches
# measured ~99.9 and was filed as a NEARMISS. Always REBUILD it (no "only if missing"
# guard): a stale object from an earlier, un-normalized run is the exact trap this
# is fixing.
_b = ML.build_module()

# Require fresh outputs and successful commands. A failed compiler can leave an
# old or partial .o behind; existence alone must never authorize promotion.
try:
    for r in cand:
        f = r["func"]
        for directory in (ML.OBJ, ML.EXPECTED):
            os.makedirs(directory, exist_ok=True)
            path = f"{directory}/{f}.o"
            if os.path.exists(path):
                os.remove(path)
        with open(f"{ML.SRC}/{f}.c", "w") as fp:
            fp.write(r["c_source"])

    # One batch, serially. Fail the batch if any command fails.
    parts = []
    for r in cand:
        f = r["func"]; comp, fl = directives(r["c_source"])
        _b.normalize_asm(f)
        parts.append(ML.assemble_cmd(f"{ML.ASMNORM}/{f}.s", f"{ML.EXPECTED}/{f}.o") + " 2>/dev/null")
        cmd = ML.compile_cmd(comp, fl, f"{ML.SRC}/{f}.c", f"{ML.OBJ}/{f}.o", r["c_source"]) + " >/dev/null 2>&1"
        # `// TU_STATIC:` sources carry static copies of same-TU callees; the
        # project's tu_static tool removes them after its original-callee guard
        # (a failed guard deletes the object and fails this batch).
        statics = ML.tu_statics(r["c_source"])
        if statics and not ML.is_gcc(comp):
            tu = str(ML._M.get("tu_static", "tools/decomp/tu_static.py"))
            cmd += f' && python3 {tu} {ML.OBJ}/{f}.o {f} {" ".join(statics)}'
        parts.append(cmd)
    print("compiling...")
    ML.container("set -e; " + "; ".join(parts), timeout=1200, check=True)
    for f in names:
        for directory in (ML.OBJ, ML.EXPECTED):
            path = f"{directory}/{f}.o"
            if not os.path.isfile(path) or os.path.getsize(path) == 0:
                raise RuntimeError(f"{f}: missing fresh {os.path.basename(directory)} output")
except (Exception, KeyboardInterrupt):
    for f in names:
        restore_source(f)
    print(f"build failed; restored {len(names)} candidate source(s)")
    raise

def prepare_scoring(names_, comps):
    """Score exactly as the build does: inject the compiled object's relocations
    (CodeWarrior objects only), respell the expected object's address references to
    the compiled spelling where both resolve to one address, and give the target the
    compiled relocation order. Without this, units that address an aggregate by
    name scored ~99.85 although the build gave 100."""
    if INJECT:
        from pathlib import Path
        import inject_relocs
        for n in names_:
            if not ML.is_gcc(comps[n]) and os.path.exists(f"{ML.OBJ}/{n}.o"):
                inject_relocs.inject(Path(f"{ML.OBJ}/{n}.o"))
    _b.renormalize_expected(names_)

def pct(f):
    return ML.objdiff_pct(f"{ML.EXPECTED}/{f}.o", f"{ML.OBJ}/{f}.o", f)

def nearmiss_file(f, c_source, p, comp, fl, wall):
    sz = ML.func_size(f)
    # Body = everything AFTER the last // COMPILER / // CFLAGS directive line. This
    # drops any agent-supplied // NEARMISS header (which precedes // COMPILER) so we
    # never double-wrap, while KEEPING a // SEMANTICS comment block that follows the
    # directives (valuable function documentation).
    lines = c_source.splitlines()
    start = 0
    for i, l in enumerate(lines):
        s = l.strip()
        if s.startswith("// COMPILER:") or s.startswith("// CFLAGS:"):
            start = i + 1
    body = "\n".join(lines[start:]).lstrip("\n")
    reason = re.sub(r'\s+', ' ', (wall or "Residual differences have not been classified.").strip())
    if len(reason) > 300: reason = reason[:297] + "..."
    cc = ML.compiler_long(comp)
    hdr = (f"// NEARMISS {f}  (vram 0x{ML.vram_of(f)}, {sz}) — readable decompilation, NOT byte-identical.\n//\n"
           f"// objdiff {p:.2f}% via {cc} ({fl}). Object similarity does not prove semantic equivalence.\n"
           f"// Remaining differences in this candidate:\n// {reason}\n//\n"
           f"// The linked executable stays byte-identical: the linker fills this function from the\n"
           f"// original's disassembly, NOT from this C (// NEARMISS is treated like a stub). Not\n"
           f"// compiled / not an objdiff unit / excluded from matched_code. Registry: {ML.REGISTRY}.\n//\n"
           f"// COMPILER: {comp}\n// CFLAGS: {fl}\n\n")
    return hdr + body + ("\n" if not body.endswith("\n") else ""), sz, reason, cc

kept, near, reverted = [], [], []
docrows = []
comps_ = {r["func"]: directives(r["c_source"])[0] for r in cand}
try:
    prepare_scoring(names, comps_)
    for r in cand:
        f = r["func"]; comp, fl = directives(r["c_source"])
        p = pct(f)
        ts_o, ts_e = ML.text_size(f"{ML.OBJ}/{f}.o"), ML.text_size(f"{ML.EXPECTED}/{f}.o")
        oversize = (ts_o is not None and ts_e is not None and ts_o > ts_e)
        if SCORE_ONLY:
            ok = ML.is_true_match(p, ts_o, ts_e)
            print(f"  SCORE {f} {p} text {ts_o} vs {ts_e}{' PROMOTABLE' if ok else ''}")
            continue
        # GNU as pads the reference .text to its section alignment, while the compiler
        # can end it at the function boundary. Require known sizes and reject
        # overflow, but allow the reference's trailing alignment bytes.
        if ML.is_true_match(p, ts_o, ts_e):
            if INJECT and not ML.is_gcc(comp):
                result = subprocess.run([sys.executable, INJECT, f], capture_output=True)
                p = pct(f) if result.returncode == 0 else None
            if p == 100.0:
                kept.append(f); print(f"  {f} -> 100.0 KEEP (match)"); continue
        # NOTE: oversize is IRRELEVANT for NEARMISS — the linker fills bytes from the
        # original's disassembly, never the (oversize) compiled object, so byte-identity
        # holds regardless. The oversize guard only matters for the 100%-match path
        # above (where the compiled object IS linked). objdiff's % may be slightly
        # inflated on an oversize object; that affects the documented %, not correctness.
        if p is not None and NEARMISS_MIN <= p < 100.0:
            content, sz, reason, cc = nearmiss_file(f, r["c_source"], p, comp, fl, r.get("wall", ""))
            with open(f"{ML.SRC}/{f}.c", "w") as fp:
                fp.write(content)
            if os.path.exists(f"{ML.OBJ}/{f}.o"): os.remove(f"{ML.OBJ}/{f}.o")
            near.append(f); docrows.append(f"| {f} | 0x{ML.vram_of(f)} | {sz.replace(' bytes','')} | {p:.2f}% | {cc} | {reason[:90]} |")
            print(f"  {f} -> {p:.2f} NEARMISS")
        else:
            reverted.append(f)
            restore_source(f)
            print(f"  {f} -> {p} REVERT (oversize={oversize})")
except (Exception, KeyboardInterrupt):
    # The whole wave remains provisional until every candidate is validated.
    # Roll back even candidates already reported KEEP/NEARMISS in this loop.
    for f in names:
        restore_source(f)
    print(f"validation failed; restored {len(names)} candidate source(s)")
    raise

if SCORE_ONLY:
    for f in names:
        restore_source(f)
    print("score-only: sources restored, registry untouched")
    sys.exit(0)

if docrows or kept:
    # Re-measuring an existing candidate must replace its row, not leave
    # contradictory old/new scores. Collapse duplicates only for functions
    # in this successful wave; unrelated registry content stays untouched.
    registry = ML.REGISTRY
    old = ""
    if os.path.exists(registry):
        with open(registry) as fp:
            old = fp.read()
    replacements = dict(zip(near, docrows))
    changed = set(near) | set(kept)
    seen = set()
    updated = []
    for line in old.splitlines(keepends=True):
        match = re.match(r"^\|\s*([^|]+?)\s*\|", line)
        name = match.group(1) if match else None
        if name not in changed:
            updated.append(line)
        elif name not in seen:
            if name in replacements:
                updated.append(replacements[name] + "\n")
            seen.add(name)
    missing = [replacements[name] for name in near if name not in seen]
    if missing:
        if updated and not updated[-1].endswith("\n"):
            updated.append("\n")
        updated.append("\n".join(missing) + "\n")
    with open(registry, "w") as fp:
        fp.write("".join(updated))
os.makedirs(ML.SCRATCH, exist_ok=True)
with open(f"{ML.SCRATCH}/wave_pass.txt", "w") as fp:
    fp.write("\n".join(kept) + ("\n" if kept else ""))
with open(f"{ML.SCRATCH}/wave_nearmiss.txt", "w") as fp:
    fp.write("\n".join(near) + ("\n" if near else ""))
print(f"\nKEPT {len(kept)} matches, {len(near)} NEARMISS, {len(reverted)} reverted")
