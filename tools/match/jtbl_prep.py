#!/usr/bin/env python3
"""Re-symbolize jump tables so m2c can decompile jump-table dispatcher functions.

Origin: <decomp>/tools/match/jtbl_prep.py @ 61be81f3
Status: needs-config ([paths] asm_code; code range from [tool.match] code_range or
        [target] load_vaddr/load_filesz; [tool.match] jtbl_prefix)
Adapt:  the three regexes if your splat version formats its per-line address comment
        or its data labels differently.

tool behaviour (splat 0.40.1): PS2 jump tables it does not recognise are stored as raw
`.word 0xADDR` blobs, so m2c stops with "jump table is not provided" and every switch
dispatcher looks undecodable. This tool, for one function:
  - finds every jump-table symbol it references (through its upper-half relocation);
  - reads that table's code-address entries from wherever it is defined (often
    another function's .s, or a data file);
  - emits an m2c-feedable pair: the function .s with `.L<addr>:` labels inserted at
    each table target, plus a .rodata block `glabel <table> / .word .L<addr> ...`.
Output goes to <scratch>/jtbl/<func>.{s,jtbl.s}; nothing canonical is touched (the
real splat output and the build are unchanged: this is m2c input, and the source of
gen_jtbl_rodata.py's per-function tables).

Usage: jtbl_prep.py FUNC   (prints the two m2c input paths, or NOJTBL / ERROR ...)
"""
import glob, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matchlib as ML

A = ML.ASM
OUT = f"{ML.SCRATCH}/jtbl"
os.makedirs(OUT, exist_ok=True)
JT = str(ML._M.get("jtbl_prefix", "jtbl_"))
LO, HI = ML.code_range()

# splat's leading comment on each instruction line: /* file-offset vram encoding */
VADDR = re.compile(r'/\*\s*[0-9A-Fa-f]+\s+([0-9A-Fa-f]{6,8})\s+[0-9A-Fa-f]+\s*\*/')
WORDADDR = re.compile(r'\.word\s+0x([0-9A-Fa-f]{6,8})')

def find_jtbl_data(sym):
    """Return list of target vaddrs (ints) for jump-table symbol `sym`."""
    for fp in glob.glob(f"{A}/*.s"):
        txt = open(fp, errors='ignore').read()
        if re.search(rf'(d|g)label\s+{sym}\b', txt) or f'{sym}:' in txt:
            lines = txt.splitlines()
            # find the label line
            for i, l in enumerate(lines):
                if re.search(rf'(d|g)label\s+{sym}\b', l) or l.strip().startswith(f'{sym}:'):
                    targets = []
                    for l2 in lines[i+1:]:
                        m = WORDADDR.search(l2)
                        if m:
                            v = int(m.group(1), 16)
                            if LO <= v < HI:   # code-address range
                                targets.append(v); continue
                        # stop at terminator (0x0) / next label / non-.word
                        if '.word 0x00000000' in l2 or re.search(r'(d|g)label\s', l2) or (l2.strip().endswith(':') and JT not in l2):
                            break
                        if '.word' not in l2 and l2.strip() and not l2.strip().startswith('/*'):
                            break
                    return targets
    return None

def main():
    func = sys.argv[1]
    sp = f"{A}/{func}.s"
    if not os.path.exists(sp):
        print("ERROR no .s"); return
    lines = open(sp, errors='ignore').read().splitlines()
    syms = sorted(set(re.findall(r'%hi\((' + re.escape(JT) + r'[0-9A-Fa-f]+)\)', "\n".join(lines))))
    if not syms:
        print("NOJTBL"); return
    # collect all target vaddrs across the tables
    jtbls = {}
    all_targets = set()
    for s in syms:
        t = find_jtbl_data(s)
        if not t:
            print(f"ERROR jtbl data not found for {s}"); return
        jtbls[s] = t; all_targets.update(t)
    # insert .L<addr>: labels before the instruction at each target vaddr
    out = []
    for l in lines:
        m = VADDR.search(l)
        if m:
            v = int(m.group(1), 16)
            if v in all_targets and not any(o.strip() == f'.L{v:08X}:' for o in out[-1:]):
                out.append(f'.L{v:08X}:')
        out.append(l)
    func_s = f"{OUT}/{func}.s"
    open(func_s, "w").write("\n".join(out) + "\n")
    # emit the symbolized table(s)
    jt = [".section .rodata"]
    for s, targets in jtbls.items():
        jt.append(f"glabel {s}")
        for v in targets:
            jt.append(f"    .word .L{v:08X}")
    jtbl_s = f"{OUT}/{func}.jtbl.s"
    open(jtbl_s, "w").write("\n".join(jt) + "\n")
    print(f"{func_s} {jtbl_s}")

if __name__ == "__main__":
    main()
