#!/usr/bin/env python3
"""Audit `extern` declarations in parked files against the byte-matched corpus.

Origin: <decomp>/tools/match/audit_protos.py @ 61be81f3
Status: needs-config ([paths] src; [tool.match] proto_name_regex)
Adapt:  proto_name_regex if your callees are not all C identifiers you want audited
        (the origin listed the project's renamed-function prefixes by hand; the
        default here audits every identifier).

WHY THIS EXISTS. A wrong extern does far more than block a match: it makes the
compiler emit different argument setup, which shows up as a plausible-looking
register-colouring or float-argument-order residual. That fiction then gets written
into the file's // NEARMISS header as the "wall", and every later attempt trusts it.
Extermination example: three such fictitious walls were found and disproved in a
single wave; one file's header blamed a spill / delay-slot artifact that simply did
not exist once the prototype was corrected (97.857 -> 99.905, then a match). Wrong
callee prototypes were the most frequent lever of the whole final matching wave.

The byte-matched corpus is the authority. If N matched files agree that a callee
takes K arguments, a parked file declaring something else is almost certainly
wrong: matched files compile to the original bytes, so their view of the ABI is
confirmed by construction. (Stronger still: compare against the callee's own
DEFINITION when it is matched; wavekit/protoscan.py does that.)

BUT NOT EVERY MISMATCH CHANGES CODEGEN, and the difference is worth ranking on.
CodeWarrior lowers a call by what the CALLER materializes, so if every parameter is
pointer- or integer-sized, a wrong arity is inert (Extermination example: three
flagged externs, all pointer-only; correcting all three produced a byte-identical
object, a true but useless finding that cost an agent most of its budget).

The mismatches that bite are the ones that move a value between register CLASSES:
a float present on one side and not the other, since floats travel in the FPU
argument registers and displace nothing in the integer ones. Declaring
`(float, int, int)` for a real `(char *, int, int, float)` shifts every integer
argument by one register.

So findings are ranked FLOAT-CLASS (likely to change codegen) above INT-ONLY
(likely inert), and the summary reports both counts.

Usage:
  audit_protos.py                 # report every disagreement, worst first
  audit_protos.py --min-votes 5   # only callees with >=5 agreeing matched files
  audit_protos.py --list          # bare list of offending files (for wave input)
"""
import argparse
import glob
import os
import re
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matchlib as ML

NAME = str(ML._M.get("proto_name_regex", r"[A-Za-z_]\w*"))
DECL = re.compile(r'extern\s+[\w \*]+?\s+(' + NAME + r')\s*\(([^)]*)\)\s*;')


def arity(args: str) -> int:
    args = args.strip()
    if args in ("void", ""):
        return 0
    # crude but adequate: top-level commas only (function-pointer params miscount)
    return args.count(",") + 1


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-votes", type=int, default=3)
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()

    # authoritative arity per callee, voted by byte-matched files only
    votes = defaultdict(lambda: defaultdict(int))
    matched_files = [fp for fp in glob.glob(f"{ML.SRC}/*.c") if ML.status(fp) == "matched"]
    texts = {}
    for fp in matched_files:
        with open(fp, errors="ignore") as f:
            texts[fp] = f.read(8000)
        for m in DECL.finditer(texts[fp]):
            votes[m.group(1)][arity(m.group(2))] += 1

    auth = {}
    for name, tally in votes.items():
        k, n = max(tally.items(), key=lambda kv: kv[1])
        # only trust a callee whose matched declarations are consistent
        if n >= a.min_votes and n >= sum(tally.values()) * 0.8:
            auth[name] = (k, n)

    # remember a representative corpus signature per callee, to judge float class
    sig = {}
    for fp in matched_files:
        for m in DECL.finditer(texts[fp]):
            if m.group(1) in auth and arity(m.group(2)) == auth[m.group(1)][0]:
                sig.setdefault(m.group(1), m.group(2))

    findings = defaultdict(list)
    for fp in glob.glob(f"{ML.SRC}/*.c"):
        if ML.status(fp) != "nearmiss":
            continue
        with open(fp, errors="ignore") as f:
            text = f.read(8000)
        for m in DECL.finditer(text):
            name = m.group(1)
            if name not in auth:
                continue
            got, want_args = arity(m.group(2)), sig.get(name, "")
            want, n = auth[name]
            if got == want:
                continue
            # A mismatch only moves a value between register classes when a float
            # is involved on one side and not the other.
            floaty = ("float" in m.group(2)) != ("float" in want_args)
            findings[os.path.basename(fp)[:-2]].append((name, got, want, n, floaty))

    def rank(items):
        return (any(v[4] for v in items), max(v[3] for v in items))

    if a.list:
        for f in sorted(findings, key=lambda k: rank(findings[k]), reverse=True):
            print(f)
        return

    ranked = sorted(findings.items(), key=lambda kv: rank(kv[1]), reverse=True)
    hi = sum(1 for _, v in ranked if any(x[4] for x in v))
    print(f"parked files with an extern contradicting the matched corpus: {len(ranked)}")
    print(f"  FLOAT-CLASS (likely to change codegen): {hi}")
    print(f"  INT-ONLY    (likely inert, deprioritize): {len(ranked) - hi}")
    print(f"(callees trusted only with >={a.min_votes} agreeing matched files and >=80% consensus)\n")
    for f, items in ranked[:30]:
        worst = max(items, key=lambda v: v[3])
        tag = "FLOAT-CLASS" if any(x[4] for x in items) else "int-only   "
        print(f"  {tag} {f:20s} {len(items)} bad decl(s); worst: {worst[0]} "
              f"declared {worst[1]}, corpus says {worst[2]} ({worst[3]} files)")


if __name__ == "__main__":
    main()
