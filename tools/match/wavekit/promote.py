#!/usr/bin/env python3
"""Turn a NEARMISS file that now scores 100% UNCHANGED into a matched file: drop the
banner (everything before the first directive line) and add a note.

Origin: <decomp>/build/agentkit/promote.py @ 61be81f3 working tree (untracked scratch
        tool of the final matching waves; our own code)
Status: needs-config ([paths] src)
Adapt:  the note wording.

Use it after a TOOLING fix (a target-normalization change, a new assembler option, a
linker capability) makes parked files match with no source change: re-measure them
with `integrate_nearmiss.py --score-only`, then promote the ones it marks PROMOTABLE.
The build must then really compile and link them: run the gate and the link-provenance
audit before committing.

Usage: promote.py FUNC="what changed|second note line" [FUNC=... ...] [--wave LABEL]
"""
import re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import matchlib as ML

args = sys.argv[1:]
label = ""
if "--wave" in args:
    i = args.index("--wave"); label = f", {args[i + 1]}"; del args[i:i + 2]
for name, note in [a.split("=", 1) for a in args]:
    p = Path(ML.SRC) / f"{name}.c"; s = p.read_text()
    lines = s.split("\n")
    first = next(i for i, l in enumerate(lines) if re.match(r"^// (COMPILER|CFLAGS):", l))
    old = re.search(r"objdiff ([0-9.]+)%", s)
    rest = lines[first:]
    k = 0
    while k < len(rest) and re.match(r"^// [A-Z_]+:", rest[k]):
        k += 1
    pct = old.group(1) if old else "?"
    msg = ["", "//", f"// Byte-matched (objdiff 100%){label} (was a {pct}% NEARMISS).",
           *[f"// {t}" for t in note.split("|")], "//"]
    p.write_text("\n".join(rest[:k] + msg + rest[k:]))
    print("promoted", name)
