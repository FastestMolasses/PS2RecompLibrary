#!/usr/bin/env python3
"""Process one fan-out workflow output: integrate verified matches end-to-end.

Origin: <decomp>/tools/match/process_wave.py @ edcd99d9
Status: reference; RETIRED (running it exits with a pointer to integrate_nearmiss.py;
        the source project retired it in 0183ab84). Its expected objects come from
        integrate.py's ensure_expected() (raw splat .s behind an only-if-missing guard,
        the source of false near-misses). The origin had a second defect this copy had
        already removed: it ran the host interpreter inside the container. For the
        m2c-prelude flow run trim_prelude.py on the files integrate_nearmiss.py kept.
Adapt:  [tool.match] build_driver; the FUNCTIONS.csv column layout in step 4 (and
        prefer a reconcile tool that DERIVES that file from src/ over editing it here).

  process_wave.py <workflow_output.json>

Extract matched {func,c_source} -> write src -> build --single-file (+ensure expected)
-> objdiff must be 100% (else restore stub) -> trim prelude -> recompile -> re-verify 100%
-> classify NEW (stub at HEAD) vs upgrade -> update FUNCTIONS.csv -> regenerate objdiff.json.
Prints the accepted ledger. Caller then runs the gate + git commit.

RETRIES rejects once: transient container failures under load lost valid matches.
"""
import os, subprocess, sys

RETIRED = ("tools/match/process_wave.py is retired: it used integrate.py's un-normalized "
           "expected objects (false near-misses).\n"
           "Use tools/match/integrate_nearmiss.py <workflow_output.json> "
           "(--score-only to measure only); tools/match/verify_batch.py <listfile> "
           "re-checks a list; tools/match/trim_prelude.py trims a kept file's prelude.")

if __name__ == "__main__":
    sys.exit(RETIRED)   # before the project imports: no config needed to see this

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matchlib as ML
from integrate import ensure_expected, objdiff_pct, BUILD_DRIVER
from trim_prelude import trim

def sh(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)

def container_build(funcs):
    """Compile each function with its own directives, all in ONE container call."""
    if not funcs: return
    parts = []
    for f in funcs:
        text = open(f"{ML.SRC}/{f}.c", errors="ignore").read()
        comp, fl = ML.directives(text)
        parts.append(ML.compile_cmd(comp, fl, f"{ML.SRC}/{f}.c", f"{ML.OBJ}/{f}.o", text) + " >/dev/null 2>&1")
    ML.container(f"mkdir -p {ML.OBJ}; " + "; ".join(parts) + "; true")

def was_stub_at_head(func):
    r = sh(["git", "show", f"HEAD:{ML.SRC}/{func}.c"])
    return "INCLUDE_ASM" in (r.stdout.splitlines() or [""])[0] if r.stdout else False

def main():
    res = ML.load_wave(sys.argv[1])
    cand = [(r["func"], r["c_source"]) for r in res if r.get("matched") and (r.get("c_source") or "").strip()]
    print(f"claimed matches: {len(cand)}")
    ensure_expected([f for f, _ in cand])
    # 1) write + compile all
    funcs = []
    for f, c in cand:
        open(f"{ML.SRC}/{f}.c", "w").write(c if c.endswith("\n") else c + "\n")
        funcs.append(f)
    container_build(funcs)
    # 2) verify each; RETRY rejects once (transient container-contention failures lose valid matches)
    rejects = [f for f in funcs if objdiff_pct(f) != 100.0]
    accepted = [f for f in funcs if f not in rejects]
    if rejects:
        container_build(rejects)  # idle retry pass
        for f in rejects:
            if objdiff_pct(f) == 100.0:
                accepted.append(f); print(f"  RECOVERED {f} (transient)")
            else:
                sh(["git", "checkout", "--", f"{ML.SRC}/{f}.c"]); print(f"  REJECT {f}")
    # 3) trim + recompile + re-verify
    for f in accepted:
        open(f"{ML.SRC}/{f}.c", "w").write(trim(open(f"{ML.SRC}/{f}.c").read()))
    container_build(accepted)
    final, news = [], 0
    for f in accepted:
        ok = ML.is_true_match(objdiff_pct(f), ML.text_size(f"{ML.OBJ}/{f}.o"), ML.text_size(f"{ML.EXPECTED}/{f}.o"))
        if ok:
            isnew = was_stub_at_head(f)
            news += isnew
            final.append(f)
            print(f"  ACCEPT {f}  {'NEW(stub)' if isnew else 'upgrade'}")
        else:
            sh(["git", "checkout", "--", f"{ML.SRC}/{f}.c"]); print(f"  REJECT(post-trim or oversize) {f}")
    # 4) FUNCTIONS.csv (columns: addr,name,size,status,...) -- adapt to your layout
    mset = set(final); ch = 0
    if os.path.exists(ML.FUNCTIONS_CSV):
        lines = open(ML.FUNCTIONS_CSV).read().splitlines(); out = []
        for i, l in enumerate(lines):
            if i == 0: out.append(l); continue
            p = l.split(",")
            if len(p) >= 4 and p[1] in mset and p[3] != "readable":
                p[3] = "readable"; ch += 1
            out.append(",".join(p))
        open(ML.FUNCTIONS_CSV, "w").write("\n".join(out) + "\n")
    # 5) regenerate objdiff.json (stubs are not units, so the metric will not move until this runs)
    sh([ML.PYTHON, BUILD_DRIVER, "objdiff"])
    print(f"\n==== accepted {len(final)} ({news} NEW stubs, {len(final)-news} upgrades); CSV {ch} -> readable ====")
    os.makedirs(ML.SCRATCH, exist_ok=True)
    open(f"{ML.SCRATCH}/last_accepted.txt", "w").write("\n".join(final) + ("\n" if final else ""))

if __name__ == "__main__":   # unreachable (see RETIRED above); kept as history
    main()
