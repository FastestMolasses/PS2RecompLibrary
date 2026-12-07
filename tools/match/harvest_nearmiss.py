#!/usr/bin/env python3
"""Harvest body-correct near-miss C from agent scratch folders into // NEARMISS files.

Origin: <decomp>/tools/match/harvest_nearmiss.py @ 694f77d1
Status: needs-config (paths, container, compilers; the scratch layout is a parameter)
Adapt:  [tool.match] harvest_glob (where your agents left their variants) and
        harvest_compiler (the lane's compiler directive; the origin harvested an
        ee-gcc lane). Prefer returning c_source in the wave result and using
        integrate_nearmiss.py; this tool is for RECOVERING work from scratch when a
        wave's output was lost or its agents only reported percentages.

Stage 1 (--probe CANDS.json): for each candidate func, compile every surviving scratch
variant with the lane compiler, objdiff vs expected, record the BEST real %. Writes
<scratch>/nearmiss_best.json. (Agent-claimed % can be permuter-inflated; the real
plain-C % is what gets committed.)

Stage 2 (--write MINPCT [--max MAXPCT]): for each func whose best real % >= MINPCT,
write src/<func>.c as a // NEARMISS file (documented header: real %, compiler,
divergence reason from the wave's `wall`) using the best variant's body. Appends rows
to the registry.

CANDS.json = [{"func": ..., "wall": ...}, ...] (a wave result works as is).

NEARMISS files are NOT compiled / NOT objdiff units (the build treats the marker like
a stub), so the linked executable stays byte-identical.
"""
import glob, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matchlib as ML

A = ML.ASM
GLOB = str(ML._M.get("harvest_glob", f"{ML.BUILD}/agent_*/src/{{func}}*.c"))
LANE = str(ML._M.get("harvest_compiler", ML.DEFAULT_COMPILER))
BEST = f"{ML.SCRATCH}/nearmiss_best.json"
PROBE = f"{ML.BUILD}/nm_probe"

def load_cands(path):
    return ML.load_wave(path)

def variants(fn):
    out = []
    for p in glob.glob(GLOB.format(func=fn)):
        b = os.path.basename(p)[:-2]
        if re.match(rf'{re.escape(fn)}(_|$)', b):
            out.append(p)
    return sorted(set(out))

def probe(cands):
    # build a container batch: assemble expected + compile each variant
    parts = []
    jobs = []  # (fn, variant_path, our_obj)
    for c in cands:
        fn = c["func"]
        parts.append(f'[ -f {ML.EXPECTED}/{fn}.o ] || ' + ML.assemble_cmd(f"{A}/{fn}.s", f"{ML.EXPECTED}/{fn}.o") + " 2>/dev/null")
        for i, v in enumerate(variants(fn)):
            text = open(v, errors="ignore").read()
            comp, fl = ML.directives(text, comp=LANE)
            parts.append(ML.compile_cmd(comp, fl, v, f"{PROBE}/{fn}_{i}.o", text) + " >/dev/null 2>&1")
            jobs.append((fn, v, f"{PROBE}/{fn}_{i}.o"))
    os.makedirs(PROBE, exist_ok=True)
    print(f"compiling {len(jobs)} variants for {len(cands)} funcs (one container call)...")
    ML.container("; ".join(parts) + "; echo DONE", timeout=1800)
    best = {}
    for fn, v, oo in jobs:
        p = ML.objdiff_pct(f"{ML.EXPECTED}/{fn}.o", oo, fn)
        if p is None:
            continue
        if fn not in best or p > best[fn][0]:
            best[fn] = (p, v)
    os.makedirs(ML.SCRATCH, exist_ok=True)
    json.dump({"cands": cands, "best": {fn: {"pct": p, "variant": v} for fn, (p, v) in best.items()}},
              open(BEST, "w"))
    rows = sorted(best.items(), key=lambda kv: -kv[1][0])
    print(f"\n{'real%':>6}  func        variant")
    for fn, (p, v) in rows:
        print(f"{p:6.2f}  {fn}  {os.path.basename(v)}")
    print(f"\n{len(best)} funcs compiled & scored. (agent-claimed vs real may differ.)")

def write(minpct):
    saved = json.load(open(BEST))
    best, cands = saved["best"], saved["cands"]
    def reason_for(fn):
        for c in cands:
            if c["func"] == fn:
                return re.sub(r'\s+', ' ', (c.get("wall") or "").strip())
        return ""
    rows = []
    written = 0
    maxpct = float(sys.argv[sys.argv.index("--max")+1]) if "--max" in sys.argv else 100.0
    for fn, d in sorted(best.items(), key=lambda kv: -kv[1]["pct"]):
        pct, vpath = d["pct"], d["variant"]
        if pct < minpct or pct >= maxpct:
            continue
        # idempotency: only a function that is still a stub is overwritten
        if ML.status(f"{ML.SRC}/{fn}.c") != "stub":
            continue
        body = open(vpath).read()
        comp, fl = ML.directives(body, comp=LANE)
        keep = [l for l in body.splitlines()
                if not l.strip().startswith(("// COMPILER:", "// CFLAGS:"))]
        body = "\n".join(keep).lstrip("\n")
        sz = ML.func_size(fn)
        va = ML.vram_of(fn)
        reason = reason_for(fn) or "Residual differences have not been classified."
        if len(reason) > 320: reason = reason[:317] + "..."
        cc = ML.compiler_long(comp)
        hdr = (f"// NEARMISS {fn}  (vram 0x{va}, {sz}) — readable decompilation, NOT byte-identical.\n"
               f"//\n"
               f"// objdiff {pct:.2f}% via {cc} ({fl}). Object similarity does not prove semantic\n"
               f"// equivalence. Remaining differences in this candidate:\n"
               f"// {reason}\n"
               f"//\n"
               f"// The linked executable stays byte-identical: the linker fills this function from\n"
               f"// the original's disassembly, NOT from this C (// NEARMISS is treated like a stub).\n"
               f"// Not compiled / not an objdiff unit / excluded from matched_code. Registry: {ML.REGISTRY}.\n"
               f"//\n"
               f"// COMPILER: {comp}\n"
               f"// CFLAGS: {fl}\n\n")
        open(f"{ML.SRC}/{fn}.c", "w").write(hdr + body + ("\n" if not body.endswith("\n") else ""))
        rows.append(f"| {fn} | 0x{va} | {sz.replace(' bytes','')} | {pct:.2f}% | {cc} | {reason[:90]} |")
        written += 1
    with open(ML.REGISTRY, "a") as f:
        f.write("\n".join(rows) + "\n")
    print(f"wrote {written} NEARMISS files (>= {minpct}%); appended {len(rows)} rows to {ML.REGISTRY}")

if __name__ == "__main__":
    if "--probe" in sys.argv:
        probe(load_cands(sys.argv[sys.argv.index("--probe")+1]))
    elif "--write" in sys.argv:
        write(float(sys.argv[sys.argv.index("--write")+1]))
    else:
        print("usage: harvest_nearmiss.py --probe CANDS.json | --write MINPCT [--max MAXPCT]")
