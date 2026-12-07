#!/usr/bin/env python3
"""Emit the next N fan-out candidates as JSON, and append them to attempted.txt.

Origin: <decomp>/tools/match/next_wave.py @ 694f77d1
Status: needs-config (paths from ps2project.toml; the pool list files are yours to build)
Adapt:  produce the pool lists below from your own inventory; the "still needs work"
        test knows this project family's stub / asm-body markers.

Priority: (1) fresh hybrid-asm funcs (readability upgrades, smallest first),
then (2) stub funcs by m2c baseline desc, then (3) any remaining stubs.
Excludes anything in attempted.txt and anything whose src is already clean-readable
(not INCLUDE_ASM and not an asm body).

Inputs under <scratch>/ (one name per line unless noted):
  hybrids_all.txt   functions whose src is an asm body (byte-matched but opaque)
  stubs_all.txt     functions whose src is an INCLUDE_ASM stub
  *_results.txt     baseline.py output ("<pct>  <func>" lines); every such file is read
  attempted.txt     appended by this script

RULE: only add a function to attempted.txt when an agent really tried it. When an
agent slot dies, diff the wave's input list against the returned rows and REMOVE the
gap from attempted.txt (requeue), or those functions are parked without a try.

Usage: next_wave.py [N]  (default 96)
"""
import glob, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matchlib as ML

A = ML.ASM
S = ML.SCRATCH
N = int(sys.argv[1]) if len(sys.argv) > 1 else 96

def lines(fn):
    try: return [x.strip() for x in open(fn) if x.strip()]
    except FileNotFoundError: return []

attempted = set(lines(f"{S}/attempted.txt"))

def baselines():
    bl = {}
    for fn in glob.glob(f"{S}/*_results.txt"):
        for l in lines(fn):
            a = l.split()
            if len(a) == 2 and a[0][0].isdigit():
                try: bl[a[1]] = max(bl.get(a[1], 0), float(a[0]))
                except ValueError: pass
    return bl

def size(f):
    p = f"{A}/{f}.s"
    if not os.path.exists(p): return 10**9
    m = re.search(r'nonmatching[^\n]*0x([0-9A-Fa-f]+)', open(p).read(4000))
    return int(m.group(1), 16) if m else 10**9

def still_needs_work(f):
    fp = f"{ML.SRC}/{f}.c"
    if not os.path.exists(fp): return False
    h = open(fp, errors="ignore").read(400)
    return ("INCLUDE_ASM" in h) or ("Hybrid asm" in h) or ("asm void" in h) or ("__asm" in h) or ("asm " in h[:160]) or ("asm(" in h[:400])

hybrids = [f for f in lines(f"{S}/hybrids_all.txt") if f not in attempted and os.path.exists(f"{A}/{f}.s")]
hybrids.sort(key=size)
bl = baselines()
stubs = [f for f in lines(f"{S}/stubs_all.txt") if f not in attempted and os.path.exists(f"{A}/{f}.s")]
stubs.sort(key=lambda f: -bl.get(f, 0))

pick, seen = [], set()
for f in hybrids + stubs:
    if len(pick) >= N: break
    if f in seen or f in attempted: continue
    if not still_needs_work(f): continue
    seen.add(f); pick.append(f)

os.makedirs(S, exist_ok=True)
with open(f"{S}/attempted.txt", "a") as fh:
    for f in pick: fh.write(f + "\n")
sys.stderr.write(f"next wave: {len(pick)} candidates ({sum(1 for f in pick if f in set(hybrids))} hybrids); "
                 f"remaining unattempted hybrids={len([f for f in hybrids if f not in seen])}, stubs={len([f for f in stubs if f not in seen])}\n")
print(json.dumps(pick))
