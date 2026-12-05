#!/usr/bin/env python3
"""Reconcile the NEARMISS registry against src/.

Origin: <decomp>/tools/match/clean_registry.py @ 61be81f3
Status: needs-config ([tool.match] nearmiss_registry; [paths] src)
Adapt:  the registry is a markdown table whose first column is the function name.

A row belongs in the registry only if src/<func>.c is CURRENTLY a // NEARMISS
file. Rows go stale whenever a function is promoted to a real byte-match (or
reverted to a stub), so without this the registry silently overstates the near-miss
count and lists functions that actually match. Also drops duplicate rows, keeping
the first.

Usage: clean_registry.py [--check]   (--check = report only, non-zero if dirty)
"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matchlib as ML

REG = ML.REGISTRY

def is_nearmiss(func):
    return ML.status(f"{ML.SRC}/{func}.c") == "nearmiss"

seen, out, dropped, dupes = set(), [], [], 0
for line in open(REG):
    if line.startswith("| ") and line.count("|") > 4:
        func = line.split("|")[1].strip()
        if func and func != "func" and not func.startswith("-") and not func.startswith("Function"):
            if func in seen:
                dupes += 1
                continue
            seen.add(func)
            if not is_nearmiss(func):
                dropped.append(func)
                continue
    out.append(line)

if "--check" in sys.argv:
    print(f"registry: {len(seen)} unique rows, {len(dropped)} stale, {dupes} duplicate")
    sys.exit(1 if (dropped or dupes) else 0)

open(REG, "w").writelines(out)
print(f"registry cleaned: kept {len(seen)-len(dropped)}, dropped {len(dropped)} stale, {dupes} duplicate")
if dropped:
    print("  stale (now matched or stubbed):", " ".join(dropped[:20]))
