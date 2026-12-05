#!/usr/bin/env python3
"""Per-function trial compile + objdiff for matching subagents.

Origin: <decomp>/build/agentkit/m1.py @ 61be81f3 working tree (an untracked scratch
        tool of the final matching waves; our own code, re-typed here against matchlib)
Status: needs-config (paths, container, compilers; needs the project's build module:
        normalize_asm internals, reloc_normalize, rel_order)
Adapt:  expected_asm() mirrors tools/decomp/build.py's normalize_asm but reads the
        scratchpad opt-in from the TRIAL text; keep the two in step.

  python3 tools/match/wavekit/trial.py <agent> <func> [trial.c ...]

Each trial.c (default src/<func>.c) must live inside the project. Builds into
<build>/agent_<agent>/ only: per trial, a target object normalized for THAT trial's
text, and the trial compiled with its own // COMPILER: / // CFLAGS: / // TU_STATIC: /
// EEGCC_AS: lines, all in ONE container call. Prints the objdiff match percent per
trial. With --listing it also writes objdump listings next to the objects for the
agent to diff locally (they are disassembly of the original: they stay in the ignored
build tree and never go into a source file, a doc or a report).

Why agents get this instead of raw commands:
  - one definition of "the expected object" (the build's), so an agent's 100% is the
    integrator's 100%;
  - several variants per container start (keep it to <= 8 trials per call; larger
    batches gave false results under load);
  - the trial never touches src/, the canonical objects, or the registry.
"""
import os, re, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import matchlib as ML

B = ML.build_module()
ROOT = ML.ROOT
LISTING = "--listing" in sys.argv
OBJDUMP = str(ML._M.get("objdump", "mipsel-linux-gnu-objdump -dr --no-show-raw-insn"))


def expected_asm(func, ctext, out):
    """The build's normalize_asm, with scratchpad symbolization driven by the TRIAL C."""
    src = (ROOT / B.ASM_DIR / f"{func}.s").read_text(errors="ignore")
    for pat, rep in B._ASM_FIXUPS:
        src = pat.sub(rep, src)
    src = B._symbolize_hoisted_hi(src)
    if hasattr(B, "_spad_directives"):
        add, drop = B._spad_directives(ctext)
        code = re.sub(r"//[^\n]*|/\*.*?\*/", " ", ctext, flags=re.S)
        for lit in sorted((set(getattr(B, "_SPAD_SYMS", ())) | add) - drop):
            sym = "D_" + lit[2:]
            if re.search(r"\b" + sym + r"\b", code):
                src = src.replace(f"({lit} >> 16)", f"%hi({sym})").replace(f"({lit} & 0xFFFF)", f"%lo({sym})")
    j = ROOT / ML.JTBL_RODATA / f"{func}.s"
    if j.exists():
        src += "\n" + j.read_text(errors="ignore")
    (ROOT / out).write_text(src)
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) < 2:
        sys.exit(__doc__)
    agent, func = args[0], args[1]
    trials = args[2:] or [f"{ML.SRC}/{func}.c"]
    if len(trials) > 8:
        sys.exit("at most 8 trials per call")
    S = f"{ML.BUILD}/agent_{agent}"
    (ROOT / S).mkdir(parents=True, exist_ok=True)
    cmds = [f"mkdir -p {S}"]
    outs = []
    for i, t in enumerate(trials):
        rel = Path(t).resolve().relative_to(ROOT)
        text = (ROOT / rel).read_text(errors="replace")
        comp, fl = ML.directives(text)
        statics = ML.tu_statics(text)
        e = f"{S}/{func}.t{i}"
        cmds.append(ML.assemble_cmd(expected_asm(func, text, f"{e}.exp.s"), f"{e}.exp.o"))
        c = ML.compile_cmd(comp, fl, str(rel), f"{e}.o", text) + " 2>&1 | grep -v MWCIncludes"
        if statics and not ML.is_gcc(comp):
            tu = str(ML._M.get("tu_static", "tools/decomp/tu_static.py"))
            c += f"; [ -f {e}.o ] && python3 {tu} {e}.o {func} {' '.join(statics)}"
        cmds.append(f"rm -f {e}.o; {c}")
        if LISTING:
            cmds.append(f"{OBJDUMP} {e}.exp.o > {e}.exp.txt; [ -f {e}.o ] && {OBJDUMP} {e}.o > {e}.obj.txt")
        outs.append((t, e, comp))
    ML.container("; ".join(cmds), cpus=2, capture=False)
    # Respell the target's address references the way each compiled trial does (same
    # resolved address, same instruction word outside the immediate), then reassemble
    # the changed targets, and give the target the compiled relocation order.
    try:
        import reloc_normalize as RN
        import rel_order
    except ImportError:
        RN = rel_order = None
    again = []
    for t, e, comp in outs:
        exp_s = ROOT / f"{e}.exp.s"
        if RN and (ROOT / f"{e}.o").exists() and exp_s.exists():
            new = RN.normalize(ROOT / f"{e}.o", func, exp_s.read_text(errors="ignore"))
            if new is not None:
                exp_s.write_text(new)
                again.append(ML.assemble_cmd(f"{e}.exp.s", f"{e}.exp.o"))
    if again:
        ML.container("; ".join(again), cpus=2)
    for t, e, comp in outs:
        if not (ROOT / f"{e}.o").exists():
            print(f"{t}: COMPILE FAILED ({comp})")
            continue
        if rel_order and (ROOT / f"{e}.exp.o").exists():
            rel_order.align(ROOT / f"{e}.exp.o", ROOT / f"{e}.o")
        pct = ML.objdiff_pct(f"{e}.exp.o", f"{e}.o", func)
        ts_o, ts_e = ML.text_size(f"{e}.o"), ML.text_size(f"{e}.exp.o")
        flag = "" if pct != 100.0 or ML.is_true_match(pct, ts_o, ts_e) else "  OVERSIZE: not a match"
        print(f"{t}: {pct}%  ({comp}){flag}")


if __name__ == "__main__":
    main()
