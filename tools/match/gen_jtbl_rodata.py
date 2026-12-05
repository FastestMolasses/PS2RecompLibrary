#!/usr/bin/env python3
"""Generate <jtblrodata>/<func>.s: each function's own switch jump table(s).

Origin: <decomp>/tools/match/gen_jtbl_rodata.py @ 61be81f3
Status: needs-config ([paths] asm_code, jtblrodata; code range; [tool.match] jtbl_prefix)
Adapt:  nothing else. The build's normalize step must append <jtblrodata>/<func>.s to
        the function's target assembly (tools/decomp/build.py normalize_asm does).

compiler behaviour (mwcc for PS2, all builds tried; the same holds for gcc): a switch
jump table is .rodata of the SAME translation unit as its function. Evidence: across
159 adjacent function->table pairs the table addresses were monotonic in the function
addresses with ZERO inversions, which is what a linker that gathers each object's
.text and .rodata into separate output regions produces. Assembling a function without
its table leaves the table symbol undefined-external in the expected object, so the
dispatch relocation can never match the local table the compiler necessarily emits.
Cost: that artifact was recorded for two sessions as a "proven unmatchable" class and
parked ~140 functions.

MULTI-TABLE FUNCTIONS. A function with N switch tables needs N SEPARATE sections, each
ALSO literally named `.rodata`, each starting at offset 0 with align 2**4: that is
what mwcc emits (one local object per table). GNU as produces distinct same-named ELF
sections with the `unique,<id>` form:

    .section .rodata,"a",@progbits,unique,0
    .align 4
    <table label>:

Two wrong turns worth recording, because both look right:

  1. Concatenating every table into ONE .rodata puts the 2nd and later tables at a
     nonzero offset. objdiff resolves a local data reloc by (section, offset), so
     only the first table's dispatch matches. Caps at ~99.96%.
  2. Splitting into UNIQUELY-NAMED sections (.rodata.<table>) also fails, slightly
     worse than (1): renaming stops objdiff pairing the section with the compiler's.
     The name must stay `.rodata`; only the section IDENTITY may differ.

Method note: measure with the CFLAGS from each file's own header. Comparing (1) vs (2)
with the wrong small-data threshold produced a bogus 97% that nearly got written down
as a regression. Compile flags are part of the measurement.

Usage: gen_jtbl_rodata.py [func ...]     (no args = every function that references a table)
"""
import glob
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matchlib as ML

ASM = ML.ASM
OUT = ML.JTBL_RODATA
JT = str(ML._M.get("jtbl_prefix", "jtbl_"))
LO, HI = ML.code_range()
HERE = os.path.dirname(os.path.abspath(__file__))


def targets():
    out = []
    for f in glob.glob(f"{ASM}/*.s"):
        b = os.path.basename(f)[:-2]
        m = re.match(re.escape(ML.FUNC_PREFIX) + r"([0-9A-Fa-f]{8})$", b)
        if m:
            if not (LO <= int(m.group(1), 16) < HI):
                continue   # an auto-named symbol outside the code range is data
        elif not os.path.exists(f"{ML.SRC}/{b}.c"):
            continue       # a renamed function owns tables too, but only if it is a unit
        with open(f, errors="ignore") as fh:
            if JT in fh.read():
                out.append(b)
    return sorted(out)


def convert(raw: str) -> str:
    """Rewrite jtbl_prep's rodata dump: one `unique` .rodata section per table.

    `glabel` becomes a plain label (it expands to .ent, which is illegal outside
    .text), splat's nonmatching/dlabel/endlabel bookkeeping is dropped, and each
    table is placed at offset 0 of its own section; see the module docstring for
    why the section name must remain `.rodata`.
    """
    body = re.sub(r"^\s*glabel\s+(\w+)\s*$", r"\1:", raw, flags=re.M)
    body = re.sub(r"^\s*(nonmatching|dlabel|endlabel).*$", "", body, flags=re.M)
    label = re.compile(r"^\s*(" + re.escape(JT) + r"[0-9A-Fa-f]+):\s*$")

    chunks: list[list[str]] = []
    cur: list[str] = []
    for line in body.splitlines():
        m = label.match(line)
        if m:
            chunks.append(cur)
            cur = [m.group(1)]
        elif cur:
            cur.append(line)
    chunks.append(cur)

    parts, n = [], 0
    for c in chunks:
        if not c or not c[0].startswith(JT):
            continue
        rest = [l for l in c[1:] if l.strip() and not l.strip().startswith(".section")]
        parts.append(f'.section .rodata,"a",@progbits,unique,{n}\n.align 4\n'
                     f'{c[0]}:\n' + "\n".join(rest))
        n += 1
    return "\n".join(parts) + "\n" if parts else body


def main() -> None:
    names = sys.argv[1:] or targets()
    os.makedirs(OUT, exist_ok=True)
    ok = multi = 0
    for b in names:
        subprocess.run([sys.executable, os.path.join(HERE, "jtbl_prep.py"), b],
                       capture_output=True, text=True)
        src = f"{ML.SCRATCH}/jtbl/{b}.jtbl.s"
        if not os.path.exists(src):
            continue
        text = convert(open(src, errors="ignore").read())
        n = text.count(',"a",@progbits,unique,')
        if n > 1:
            multi += 1
        open(f"{OUT}/{b}.s", "w").write(text)
        ok += 1
    print(f"wrote {ok} jtbl rodata files ({multi} with multiple tables)")


if __name__ == "__main__":
    main()
