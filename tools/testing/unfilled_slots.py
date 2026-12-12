#!/usr/bin/env python3
# Origin: extermination-port/tools/unfilled_slots.py @ 61ae64aa
# Status: needs-config (untested on a second game; assumes the `w_<address>` worker-slot naming of knowledge/recomp/translation_patterns.md and a Makefile that lists the built sources in one variable)
# Adapt: [tool.unfilled_slots] port_root, make_variable, include_dirs (add the generated-source folder, e.g. build/gen, when a source includes a generated file: port 31191fda), ledger, pointer_ledger.
"""Worker slots no code fills (FINISH_LINE L14, lane SLOTS).

The port's translations call the original's callees through worker structs: a field
`w_<address>` (a function pointer) that a host fills with the translation or binding of
that address, and a call site `w->w_<address>(...)` (often after `NEED(w->w_<address>, ...)`,
the fail-stop when the slot is empty). A slot that is called but that no code fills faults
the moment its caller's arm runs (001F6E80, lane FIN-E, FINISH_LINE section 18).

A name scan (`->w_X =` / `.w_X =`) misses positional initializers (`{NULL, w_001002E0}`) and
token-pasting macros, so this tool asks the compiler: it dumps clang's AST of every source the
Makefile builds and, for each struct with `w_<address>` fields, finds

  * the fields some code reads (a member access that is not the left side of an assignment), and
  * the fields some code fills: a non-null value in an initializer of that struct (positional,
    designated, nested, array element or compound literal: clang's semantic form maps each to its
    field), or an assignment to the field.

A slot is UNFILLED when it is read and never filled. Each unfilled slot must be listed in
tools/unfilled_slots.json ("<struct>|w_<address>": "<verdict>: <evidence>"; lane SLOTS triage):

  dead      -- every caller of the slot is on no live path (no host builds the struct with that
               caller reachable); the evidence names why
  boundary  -- the host deliberately leaves it empty and the caller fail-stops by design

A reachable unfilled slot is never ledgered: bind or translate it. The check is per struct type:
a host that fills only part of a struct (designated initializers, piecemeal stores) is by design
and is not reported (`--hosts` lists, per struct, the hosts that leave a slot another host fills).
Validated on the known case: with em_effects_live.c's 001F6E80 store removed, the tool reports
EmEffectManagerWorkers|w_001F6E80 (FINISH_LINE section 18).

`python3 tools/unfilled_slots.py` prints the unfilled slots and exits 1 when one is not in the
ledger (a NEW unfilled slot), or a ledger entry is now filled (stale: remove it). `--all` lists
every slot. It reads the sources only (clang -fsyntax-only, native arm64 macOS); ~20 s.

The same scan covers every other function-pointer field (a hook such as a door runtime's
`kickoff`, not named `w_<address>`; FINISH_LINE R13, lanes SLOTS / ENDING): read and never
filled, each must be in tools/unfilled_pointers.json with the same verdict kinds (most are
NULL-guarded optional hooks: `boundary:`). `--pointers` prints only that half.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
from ps2project import load as _load_project  # noqa: E402

_CFG = _load_project()
_T = _CFG.tool("unfilled_slots")
ROOT = (_CFG.root / _T.get("port_root", ".")).resolve()      # the port tree with the Makefile
LEDGER = ROOT / _T.get("ledger", "tools/unfilled_slots.json")
POINTER_LEDGER = ROOT / _T.get("pointer_ledger", "tools/unfilled_pointers.json")
MAKE_VARIABLE = _T.get("make_variable", "SRC")              # the Makefile variable listing built sources
INCLUDES = ["-I" + d for d in _T.get("include_dirs", ["src"])]
SLOT = re.compile(r"^w_([0-9A-Fa-f]{8})$")
LINE = re.compile(r"^([| `-]*)(\S+)(.*)$")
QUOTED = re.compile(r"'([^']*)'")
PTR = re.compile(r"\b(0x[0-9a-f]+)\b")
NULLISH = {"ImplicitCastExpr", "ParenExpr", "CStyleCastExpr", "IntegerLiteral", "ImplicitValueInitExpr"}


def built_sources() -> list[str]:
    mk = ROOT / "build" / "slots" / "print_src.mk"
    mk.parent.mkdir(parents=True, exist_ok=True)
    mk.write_text("print-src-for-slots:\n\t@echo $(" + MAKE_VARIABLE + ")\n")
    out = subprocess.run(["make", "-s", "-f", "Makefile", "-f", str(mk), "print-src-for-slots"],
                         cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [s for s in out.split() if s.endswith((".c", ".m"))]


class Node:
    __slots__ = ("kind", "rest", "kids")

    def __init__(self, kind: str, rest: str):
        self.kind, self.rest, self.kids = kind, rest, []


def parse(dump: str) -> Node:
    root = Node("Root", "")
    stack = [root]
    for ln in dump.splitlines():
        m = LINE.match(ln)
        if not m:
            continue
        depth = len(m.group(1)) // 2
        n = Node(m.group(2), m.group(3))
        del stack[depth + 1:]
        if depth >= len(stack):   # malformed indentation: attach to the deepest node
            depth = len(stack) - 1
        stack[depth].kids.append(n)
        stack.append(n)
    return root


def walk(n: Node):
    todo = [n]
    while todo:
        x = todo.pop()
        yield x
        todo.extend(reversed(x.kids))


def is_null(n: Node) -> bool:
    return all(x.kind in NULLISH for x in walk(n)) and not any(
        x.kind == "IntegerLiteral" and not x.rest.rstrip().endswith(" 0") for x in walk(n))


def type_key(t: str) -> str:
    t = re.sub(r"\b(const|volatile)\s+", "", t).strip()
    return t


def scan_tu(src: str) -> dict:
    p = subprocess.run(["clang", *INCLUDES, "-fsyntax-only", "-Wno-everything", "-Xclang", "-ast-dump", src],
                       cwd=ROOT, capture_output=True, text=True)
    if p.returncode != 0:
        raise SystemExit(f"clang failed on {src}:\n{p.stderr[:2000]}")
    root = parse(p.stdout)
    records: dict[str, tuple[str, list[str]]] = {}   # ptr -> (key, fields)
    fnptr: dict[str, set[str]] = {}                  # ptr -> function-pointer fields not named w_<address>
    alias: dict[str, str] = {}                      # type spelling -> record ptr
    for n in walk(root):
        if n.kind == "RecordDecl" and n.rest.rstrip().endswith("definition"):
            ptr = PTR.search(n.rest).group(1)
            fields = []
            fnptr[ptr] = set()
            for k in n.kids:
                if k.kind == "FieldDecl":
                    pre = k.rest.split("'")[0].split()
                    fields.append(pre[-1] if pre else "")
                    if fields[-1] and not SLOT.match(fields[-1]) and any(
                            "(*)(" in t for t in QUOTED.findall(k.rest)[:2]):
                        fnptr[ptr].add(fields[-1])
            m = re.search(r"\b(struct|union) (\w+) definition", n.rest)
            key = f"{m.group(1)} {m.group(2)}" if m else ptr
            records[ptr] = (key, fields)
            if m:
                alias[key] = ptr
        elif n.kind == "TypedefDecl":
            name = n.rest.split("'")[0].split()[-1] if "'" in n.rest else ""
            for x in walk(n):
                if x.kind == "Record":
                    rp = PTR.search(x.rest)
                    if rp and name:
                        alias.setdefault(name, rp.group(1))
                    break
    # unnamed records take their typedef's name as key
    named = {}
    for name, ptr in alias.items():
        if ptr in records and records[ptr][0] == ptr and not name.startswith(("struct ", "union ")):
            named.setdefault(ptr, name)
    for ptr, name in named.items():
        records[ptr] = (name, records[ptr][1])

    def resolve(rest: str):
        for t in QUOTED.findall(rest)[:2]:
            ptr = alias.get(type_key(t))
            if ptr:
                return records[ptr]
        return None

    reads, fills = defaultdict(set), defaultdict(set)
    slot_fields: dict[str, list[str]] = {}
    pointer_fields: dict[str, set[str]] = {}
    for ptr, (key, fields) in records.items():
        if any(SLOT.match(f) for f in fields):
            slot_fields[key] = fields
        if fnptr.get(ptr):
            pointer_fields[key] = fnptr[ptr]
            slot_fields.setdefault(key, fields)

    def is_slot(key: str, f: str) -> bool:
        return bool(SLOT.match(f)) or f in pointer_fields.get(key, ())

    def base_record(member: Node):
        if not member.kids:
            return None
        b = member.kids[0]
        for t in QUOTED.findall(b.rest)[:2]:
            t = type_key(t).rstrip("*").strip()
            t = type_key(t)
            ptr = alias.get(t)
            if ptr:
                return records[ptr][0]
        return None

    tops = root.kids[0].kids if root.kids and root.kids[0].kind == "TranslationUnitDecl" else root.kids
    for top in tops:
        name = top.rest.split("'")[0].split()[-1] if "'" in top.rest and top.rest.split("'")[0].split() else "?"
        host = f"{src}:{name}"
        for n in walk(top):
            if n.kind == "InitListExpr":
                r = resolve(n.rest)
                if not r or r[0] not in slot_fields:
                    continue
                key, fields = r
                for f, init in zip(fields, n.kids):
                    if is_slot(key, f) and not is_null(init):
                        fills[(key, f)].add(host)
            elif n.kind == "BinaryOperator" and n.rest.rstrip().endswith("'='") and n.kids:
                lhs = n.kids[0]
                m = re.search(r"(?:->|\.)(\w+) 0x", lhs.rest) if lhs.kind == "MemberExpr" else None
                if m and not is_null(n.kids[1] if len(n.kids) > 1 else n):
                    key = base_record(lhs) or "?"
                    if is_slot(key, m.group(1)):
                        fills[(key, m.group(1))].add(host)
    # reads: every member access minus the assignment left sides
    lhs_ids = set()
    for n in walk(root):
        if n.kind == "BinaryOperator" and n.rest.rstrip().endswith("'='") and n.kids and n.kids[0].kind == "MemberExpr":
            lhs_ids.add(id(n.kids[0]))
    for n in walk(root):
        if n.kind == "MemberExpr" and id(n) not in lhs_ids:
            m = re.search(r"(?:->|\.)(\w+) 0x", n.rest)
            if m:
                key = base_record(n) or "?"
                if is_slot(key, m.group(1)):
                    reads[(key, m.group(1))].add(src)
    return dict(reads={f"{k}|{f}": sorted(v) for (k, f), v in reads.items()},
                fills={f"{k}|{f}": sorted(v) for (k, f), v in fills.items()},
                slots={k: [f for f in v if SLOT.match(f)] for k, v in slot_fields.items()})


def scan(jobs: int) -> dict:
    srcs = built_sources()
    reads, fills, slots = defaultdict(set), defaultdict(set), {}
    with ThreadPoolExecutor(jobs) as ex:
        for r in ex.map(scan_tu, srcs):
            for k, v in r["reads"].items():
                reads[k].update(v)
            for k, v in r["fills"].items():
                fills[k].update(v)
            slots.update(r["slots"])
    return dict(reads=reads, fills=fills, slots=slots, tus=len(srcs))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--all", action="store_true", help="list every read slot with its fillers")
    ap.add_argument("--json", help="write the scan to this file")
    ap.add_argument("--hosts", action="store_true", help="per struct: the hosts that leave a read slot "
                    "another host fills (by design in most cases; a lead, not a verdict)")
    ap.add_argument("--pointers", action="store_true", help="only the function-pointer fields not named "
                    "w_<address> (ledger tools/unfilled_pointers.json)")
    ap.add_argument("-j", type=int, default=os.cpu_count() or 8)
    a = ap.parse_args()
    s = scan(a.j)
    rc = 0
    for name, path, want in (("w_<address> slots", LEDGER, False), ("other function pointers", POINTER_LEDGER, True)):
        if a.pointers and not want:
            continue
        print(f"== {name} ({path.name})")
        part = dict(reads={k: v for k, v in s["reads"].items() if bool(SLOT.match(k.split("|")[1])) != want},
                    fills={k: v for k, v in s["fills"].items() if bool(SLOT.match(k.split("|")[1])) != want},
                    tus=s["tus"])
        rc |= report(a, part, json.loads(path.read_text()) if path.exists() else {}, want)
    return rc


def report(a, s: dict, ledger: dict, pointers: bool) -> int:
    unfilled = sorted(k for k in s["reads"] if k not in s["fills"])
    if a.json:
        Path(a.json + (".pointers" if pointers else "")).write_text(json.dumps(dict(
            unfilled={k: sorted(s["reads"][k]) for k in unfilled},
            filled={k: sorted(v) for k, v in s["fills"].items()}), indent=1))
    if a.all:
        for k in sorted(s["reads"]):
            print(("UNFILLED " if k in unfilled else "filled   ") + k, "<-", ", ".join(sorted(s["fills"].get(k, []))))
    if a.hosts:
        rec_hosts, rec_slots = defaultdict(set), defaultdict(set)
        for k, hs in s["fills"].items():
            r, f = k.split("|")
            rec_hosts[r].update(hs)
            rec_slots[r].add(f)
        for r in sorted(rec_hosts):
            for h in sorted(rec_hosts[r]):
                miss = sorted(f for f in rec_slots[r] if h not in s["fills"][f"{r}|{f}"] and f"{r}|{f}" in s["reads"])
                if miss and len(rec_hosts[r]) > 1:
                    print(f"{r} host {h} leaves {len(miss)}: {' '.join(m[2:] for m in miss)}")
    bad = [k for k, v in ledger.items() if not str(v).startswith(("dead:", "boundary:"))]
    for k in bad:
        print("BAD ledger verdict (must start with dead: or boundary:)", k)
    new = [k for k in unfilled if k not in ledger]
    stale = [k for k in ledger if k not in unfilled]
    print(f"{s['tus']} sources; {len(s['reads'])} slots read; {len(unfilled)} unfilled "
          f"({len(unfilled) - len(new)} in the ledger, {len(new)} new); {len(stale)} stale ledger entries")
    for k in new:
        print("NEW unfilled", k, "read in", ", ".join(sorted(s["reads"][k])))
    for k in stale:
        print("STALE ledger entry (now filled or no longer read)", k)
    return 1 if new or stale or bad else 0


if __name__ == "__main__":
    sys.exit(main())
