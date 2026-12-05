#!/usr/bin/env python3
"""Trim the inlined m2c prelude in a matched src file down to the symbols actually used.

Origin: <decomp>/tools/match/trim_prelude.py @ 61be81f3
Status: needs-config ([tool.match] m2c_prelude, prelude_guard)
Adapt:  nothing if you use m2c_support/prelude.h. Changed from the origin: the origin
        carried its own copy of every typedef / macro line; this version reads the
        definitions out of the prelude block that is inlined in the file being
        trimmed, so it follows whatever prelude the project generated and holds no
        text taken from m2c.

A file produced by the m2c flow is: [// CFLAGS line] + [the prelude block, ending at
its `#endif /* <guard> */`] + [body]. Removing UNUSED typedefs/#defines cannot change
codegen, so the objdiff match is preserved (the caller re-verifies anyway). Produces a
lean file. Committed sources should not carry the prelude at all in the long run:
later waves wrote plain C (int / char / float, explicit casts) directly.

Usage: trim_prelude.py FILE [FILE ...]      (also imported: trim(text))
"""
import os, re, sys

try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import matchlib as ML
    GUARD = ML.PRELUDE_GUARD
except Exception:  # noqa: BLE001  (usable as a plain filter with no project config)
    GUARD = "PS2_M2C_PRELUDE_H"

_DEF = re.compile(r"^\s*#\s*define\s+([A-Za-z_]\w*)")
_TYPEDEF = re.compile(r"^\s*typedef\b.*?\b([A-Za-z_]\w*)\s*(?:__attribute__\s*\(\(.*?\)\))?\s*;\s*$")
_EXTERN = re.compile(r"^\s*extern\b.*?\b([A-Za-z_]\w*)\s*\(")


def _definitions(prelude_lines):
    """[(symbol, line)] for every single-line typedef / #define / extern prototype of
    the non-PERMUTER branch of the prelude, in order."""
    out, skip = [], 0
    for l in prelude_lines:
        s = l.strip()
        if s.startswith("#ifdef PERMUTER"):
            skip = 1; continue
        if skip and s.startswith("#else"):
            skip = 0; continue
        if s.startswith("#endif"):
            skip = 0; continue
        if skip or s.startswith(("#ifndef", "#ifdef", "#if ")):
            continue
        if s.startswith("#define") and s.split()[1:2] == [GUARD]:
            continue
        for rx in (_DEF, _TYPEDEF, _EXTERN):
            m = rx.match(l)
            if m:
                out.append((m.group(1), s)); break
    return out


def trim(text):
    lines = text.splitlines()
    cflags = lines[0] if lines and lines[0].startswith("// CFLAGS:") else None
    # body = everything after the prelude's closing #endif
    end = None
    for i, l in enumerate(lines):
        if GUARD in l and l.strip().startswith("#endif"):
            end = i; break
    if end is None:
        return text  # not our prelude shape; leave as-is
    start = 1 if cflags else 0
    defs = _definitions(lines[start:end])
    body = "\n".join(lines[end + 1:]).strip("\n")
    used = lambda sym, where: re.search(r"\b" + re.escape(sym) + r"\b", where) is not None
    # keep a definition when the body uses it, or when a kept definition uses it
    keep = [d for d in defs if used(d[0], body)]
    changed = True
    while changed:
        changed = False
        for d in defs:
            if d not in keep and used(d[0], "\n".join(line for _, line in keep)):
                keep.append(d); changed = True
    pre = [line for d in defs for line in [d[1]] if d in keep]   # original order
    out = []
    if cflags: out.append(cflags)
    if pre: out += pre + [""]
    out.append(body)
    return "\n".join(out) + "\n"

if __name__ == "__main__":
    for path in sys.argv[1:]:
        t = open(path).read()
        open(path, "w").write(trim(t))
    print(f"trimmed {len(sys.argv)-1} file(s)")
