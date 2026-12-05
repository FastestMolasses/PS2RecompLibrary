#!/usr/bin/env python3
"""Integrate fan-out matches into the canonical build, verifying each at true objdiff 100%.

Origin: <decomp>/tools/match/integrate.py @ edcd99d9
Status: reference; RETIRED (running it exits with a pointer to integrate_nearmiss.py;
        the source project retired it in 0183ab84). Kept because it shows the minimal
        accept/restore loop and its two defects, listed below.
Adapt:  [tool.match] build_driver (the project's build script with a --single-file mode).

Input: a JSON file [{"func": "<name>", "c_source": "..."}, ...] (matched candidates).
For each: write src/<func>.c, compile via the build driver's --single-file, objdiff vs
the expected object. ACCEPT only at exactly 100.0 (leave real C in src/). REJECT
otherwise -> `git checkout` restores the committed stub. Run the gate + commit afterwards.

What this version lacks, and why integrate_nearmiss.py replaced it:
  - no .text size guard (objdiff reads 100% on an oversized compile);
  - ensure_expected() assembles the RAW splat .s behind an "only if missing" test, so
    it both skips the build's normalization and trusts stale objects;
  - a reject is thrown away instead of being kept as a documented near-miss.
"""
import json, os, subprocess, sys

RETIRED = ("tools/match/integrate.py is retired: its expected objects are assembled from "
           "the raw disassembly behind an only-if-missing guard (false near-misses) and it "
           "has no .text size guard.\n"
           "Use tools/match/integrate_nearmiss.py <workflow_output.json> "
           "(--score-only to measure only); tools/match/verify_batch.py <listfile> "
           "re-checks a list.")

if __name__ == "__main__":
    sys.exit(RETIRED)   # before the project imports: no config needed to see this

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matchlib as ML

A = ML.ASM
BUILD_DRIVER = str(ML._M.get("build_driver", "tools/decomp/build.py"))

def objdiff_pct(func):
    return ML.objdiff_pct(f"{ML.EXPECTED}/{func}.o", f"{ML.OBJ}/{func}.o", func)

def ensure_expected(funcs):
    """Assemble the expected object for any that is missing (one container call)."""
    need = [f for f in funcs if not os.path.exists(f"{ML.EXPECTED}/{f}.o")]
    if not need:
        return
    cmds = " ".join(ML.assemble_cmd(f"{A}/{f}.s", f"{ML.EXPECTED}/{f}.o") + " 2>/dev/null;" for f in need)
    ML.container(f"mkdir -p {ML.EXPECTED}; " + cmds, "mwcc")

def integrate(func, c_source):
    src = f"{ML.SRC}/{func}.c"
    # write candidate C
    with open(src, "w") as f:
        f.write(c_source if c_source.endswith("\n") else c_source + "\n")
    # compile one unit into the canonical obj dir (+ whatever post-processing the build does)
    subprocess.run([ML.PYTHON, BUILD_DRIVER, "--single-file", f"{ML.OBJ}/{func}.o"],
                   capture_output=True, text=True)
    pct = objdiff_pct(func)
    if pct is not None and abs(pct - 100.0) < 1e-6:
        return ("ACCEPT", pct)
    # restore committed original (stub)
    subprocess.run(["git", "checkout", "--", src], capture_output=True, text=True)
    return ("REJECT", pct)

def main():
    data = json.load(open(sys.argv[1]))
    ensure_expected([item["func"] for item in data])
    accepted, rejected = [], []
    for item in data:
        func, c = item["func"], item.get("c_source", "")
        if not c.strip():
            rejected.append((func, "no source")); continue
        st, pct = integrate(func, c)
        print(f"  {st:7s} {func}  pct={pct}")
        (accepted if st == "ACCEPT" else rejected).append((func, pct))
    print(f"\n==== integrate: {len(accepted)} ACCEPTED / {len(data)} ====")
    for f, p in accepted:
        print("  ACCEPT", f)
    # write accepted list for the commit step
    os.makedirs(ML.SCRATCH, exist_ok=True)
    with open(f"{ML.SCRATCH}/accepted.txt", "w") as fh:
        fh.write("\n".join(f for f, _ in accepted) + ("\n" if accepted else ""))

if __name__ == "__main__":   # unreachable (see RETIRED above); kept as history
    main()
