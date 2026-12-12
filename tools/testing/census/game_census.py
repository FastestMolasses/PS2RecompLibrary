#!/usr/bin/env python3
# Origin: Extermination/tools/game_census.py @ 9877818c
# Fork: the dynamic part reaches the emulator through record_original_play / record_guided_run (general fork's client 23474dc19, version 0.8.0); not run against an emulator
# Status: reference (boot layout constants, the overlay list, ledger file names and the boundary ranges are Extermination's; the four-part method is generic)
# Adapt: static: point it at your ELF, function list and overlays; dynamic: your emulator probes and kept recordings; port: your naming rule for translated functions; report: your ledgers.
"""game_census.py - the whole-game census (lane CENSUS-ALL, 2026-11-18).

Question it answers: which original functions can the game reach that the native
port does not translate and bind yet?  Four parts, each re-runnable on its own:

  static   Static reachability of every function in the boot ELF and all 19
           overlays (runtime addresses; an overlay's runtime address = its link
           vram + 0x40).  Edges: direct calls and tail jumps; address constants
           built in code (a %hi/%lo pair whose value is a function entry); data
           words equal to a function entry (behaviour, script-op, effect, task,
           owner and spawn tables; the overlay header and data sections, the
           boot data).  Roots: the entry point, every data reference, every
           code reference.  A function is `reachable` when a root reaches it
           through calls, else `unreachable`.
  dynamic  Replays every kept recording hidden in the fork (guided takes and the
           user's takes, read only) with inline count probes on every function
           entry, in chunks with the resident overlay id read at each chunk end,
           so overlay hits are attributed to the overlay that was loaded.  Each
           take's end hashes are compared with its end.json (probes must not
           change the replay).  Resumable: one JSON per take.
  port     Which addresses the port translates or binds (a mechanical scan of
           ../extermination-port/src: function identifiers that carry an address,
           address constants in code, comment-only citations), with the overlay
           ones attributed to areas from the file name and the dispatch guards.
  report   Joins the three into build/census_all/census.json and the tables the
           port's docs/WHOLE_GAME_CENSUS.md is written from.

Outputs (ignored, disc-derived numbers only, never commit): build/census_all/.
Usage (decomp root, native arm64 macOS; `dynamic` takes the run lock per take):
    .venv/bin/python tools/game_census.py static
    .venv/bin/python tools/game_census.py validate
    .venv/bin/python tools/game_census.py dynamic [--takes g01,g02|all|human] [--chunk 600]
    .venv/bin/python tools/game_census.py port [--port ../extermination-port]
    .venv/bin/python tools/game_census.py report
"""
from __future__ import annotations

import argparse
import bisect
import csv
import json
import os
import re
import struct
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools" / "overlay"))
OUT = ROOT / "build" / "census_all"
ELF = ROOT / "config" / "SCUS_971.12"
BOOT_LO, BOOT_FILESZ, BOOT_OFF = 0x100000, 0x175B00, 0x300
ENTRY = 0x100008
ARENA = 0x823500
AREAS = (0, 1, 2, 3, 4, 6, 7, 8, 11, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22)
# known positives (lane brief): AREA21 functions reached only through spawn data
KNOWN_SPAWN_POSITIVES = {21: (0x824CF0, 0x824FE0, 0x825B00)}


# ---------------------------------------------------------------------------
# modules and functions

def boot_functions() -> list[dict]:
    rows = []
    with (ROOT / "docs/FUNCTIONS.csv").open() as f:
        for r in csv.DictReader(f):
            rows.append(dict(addr=int(r["vram"], 16), size=int(r["size_bytes"]), name=r["name"],
                             subsystem=r["subsystem"], status=r["status"]))
    return sorted(rows, key=lambda r: r["addr"])


def overlay_functions(area: int) -> tuple[list[dict], bytes, dict]:
    import overlay_match as om
    name = f"AREA{area:02d}"
    ov = (ROOT / f"extract/OVERLAY/{name}.BIN").read_bytes()
    ov_id, tsz, dsz, bsz = struct.unpack_from("<I4xIII", ov, 4)
    funcs = [dict(addr=f["runtime"], size=f["size"], name=f["name"]) for f in om.true_functions(name)]
    hdr = dict(ov_id=ov_id, text=(ARENA + 0x40, ARENA + 0x40 + tsz),
               data=(ARENA + 0x40 + tsz, ARENA + 0x40 + tsz + dsz), bss=bsz)
    return funcs, ov, hdr


def _scan_code(words_at, lo: int, hi: int, starts: set[int]):
    """Calls, tail jumps and code-built address constants of [lo, hi)."""
    calls, jumps, consts = set(), set(), set()
    hi16: dict[int, int] = {}
    for pc in range(lo, hi, 4):
        w = words_at(pc)
        op, rs, rt, imm = w >> 26, (w >> 21) & 31, (w >> 16) & 31, w & 0xFFFF
        if op in (2, 3):
            t = ((w & 0x3FFFFFF) << 2) | (pc & 0xF0000000)
            (calls if op == 3 else jumps).add(t)
        elif op in (4, 5, 6, 7, 0x14, 0x15, 0x16, 0x17) or (op == 1 and rt in (0, 1, 2, 3, 0x10, 0x11, 0x12, 0x13)):
            t = (pc + 4 + ((imm - 0x10000 if imm & 0x8000 else imm) << 2)) & 0xFFFFFFFF
            if not lo <= t < hi and t in starts:
                jumps.add(t)                     # a branch into another function (a tail branch)
        elif op == 0x0F:
            hi16[rt] = imm << 16
        elif op in (0x09, 0x19, 0x0D) and rs in hi16:
            v = (hi16[rs] | imm) if op == 0x0D else (hi16[rs] + (imm - 0x10000 if imm & 0x8000 else imm)) & 0xFFFFFFFF
            if v in starts:
                consts.add(v)
            if rt != rs:
                hi16.pop(rt, None)
        elif op in (0x20, 0x21, 0x23, 0x24, 0x25, 0x27, 0x37) or (op == 0 and (w & 0x3F) in (0x21, 0x25, 0x2D)):
            dest = rt if op else (w >> 11) & 31
            hi16.pop(dest, None)
    return calls, jumps, consts


def build_static() -> dict:
    elf = ELF.read_bytes()
    boot = boot_functions()
    bstarts = {f["addr"] for f in boot}
    # boot data: every word outside a code body (FUNCTIONS.csv's `data` rows are scanned both ways)
    code = sorted((f["addr"], f["addr"] + f["size"]) for f in boot if f["subsystem"] != "data")
    bdata, at = [], BOOT_LO
    for lo, hi in code:
        if lo > at:
            bdata += [at, lo]
        at = max(at, hi)
    bdata += [at, BOOT_LO + BOOT_FILESZ]

    def bword(a: int) -> int:
        return struct.unpack_from("<I", elf, BOOT_OFF + a - BOOT_LO)[0]

    mods = {"boot": dict(funcs=boot, starts=bstarts, word=bword, data=tuple(bdata))}
    for area in AREAS:
        funcs, ov, hdr = overlay_functions(area)
        mods[f"AREA{area:02d}"] = dict(funcs=funcs, starts={f["addr"] for f in funcs}, ov=ov, hdr=hdr,
                                       word=(lambda a, ov=ov: struct.unpack_from("<I", ov, a - ARENA)[0]),
                                       data=(ARENA, ARENA + 0x40, ) + hdr["data"])
    nodes: dict[str, dict] = {}       # key "MOD:ADDR" -> node

    def key(mod: str, a: int) -> str:
        return f"{mod}:{a:08X}"

    def resolve(mod: str, a: int) -> str | None:
        if a in bstarts and a < ARENA:
            return key("boot", a)
        if mod != "boot" and a in mods[mod]["starts"]:
            return key(mod, a)
        return None

    for mod, m in mods.items():
        for f in m["funcs"]:
            k = key(mod, f["addr"])
            nodes[k] = dict(mod=mod, addr=f["addr"], size=f["size"], name=f["name"],
                            subsystem=f.get("subsystem", ""), calls=[], refs=[], called_by=[],
                            data_refs=[], code_refs=[])
    # code edges
    for mod, m in mods.items():
        for f in m["funcs"]:
            if f["size"] <= 0:
                continue
            calls, jumps, consts = _scan_code(m["word"], f["addr"], f["addr"] + f["size"],
                                              m["starts"] | bstarts)
            me = nodes[key(mod, f["addr"])]
            for t in sorted(calls | jumps):
                r = resolve(mod, t)
                if r and r != key(mod, f["addr"]):
                    me["calls"].append(r)
                    nodes[r]["called_by"].append(key(mod, f["addr"]))
            for t in sorted(consts):
                r = resolve(mod, t)
                if r:
                    me["refs"].append(r)
                    nodes[r]["code_refs"].append(key(mod, f["addr"]))
    # data words equal to a function entry
    for mod, m in mods.items():
        spans = [m["data"][i:i + 2] for i in range(0, len(m["data"]), 2)]
        for lo, hi in spans:
            for a in range(lo, hi, 4):
                v = m["word"](a)
                if mod == "boot" and ARENA <= v < ARENA + 0x80000:
                    # a boot data word into the overlay arena: every overlay with an entry there
                    for om_, m2 in mods.items():
                        if om_ != "boot" and v in m2["starts"]:
                            nodes[key(om_, v)]["data_refs"].append(f"boot:{a:08X}")
                    continue
                r = resolve(mod, v)
                if r:
                    nodes[r]["data_refs"].append(f"{mod}:{a:08X}")
    # reachability
    roots = {}
    roots[resolve("boot", ENTRY) or key("boot", max(s for s in bstarts if s <= ENTRY))] = "entry"
    for k, n in nodes.items():
        if n["data_refs"]:
            roots.setdefault(k, "data")
    reach: dict[str, str] = {}
    via: dict[str, str] = {}
    stack = list(roots)
    for k in stack:
        reach[k] = roots[k]
    while stack:
        k = stack.pop()
        for t in nodes[k]["calls"] + nodes[k]["refs"]:
            if t not in reach:
                reach[t] = "call" if t in nodes[k]["calls"] else "code-ref"
                via[t] = k
                stack.append(t)
    for k, n in nodes.items():
        n["reach"] = reach.get(k, "unreachable")
        n["via"] = via.get(k)
        # the owner: the first root that reaches this function
        o, seen = k, set()
        while o in via and o not in seen:
            seen.add(o)
            o = via[o]
        n["root"] = o if k in reach else None
    doc = dict(entry=f"{ENTRY:08X}", modules={m: dict(funcs=len(v["funcs"]),
                                                       data_bytes=sum(v["data"][i + 1] - v["data"][i]
                                                                      for i in range(0, len(v["data"]), 2)))
                                               for m, v in mods.items()},
               nodes=nodes)
    return doc


def cmd_static(a) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    doc = build_static()
    (OUT / "static.json").write_text(json.dumps(doc))
    nodes = doc["nodes"]
    by = {}
    for n in nodes.values():
        by.setdefault(n["mod"], {}).setdefault(n["reach"], 0)
        by[n["mod"]][n["reach"]] += 1
    for m, c in by.items():
        print(m, c)
    print("total", len(nodes), "->", OUT / "static.json")


def load_static() -> dict:
    return json.loads((OUT / "static.json").read_text())["nodes"]


def cmd_validate(a) -> None:
    nodes = load_static()
    ok = True
    for area, addrs in KNOWN_SPAWN_POSITIVES.items():
        for x in addrs:
            n = nodes.get(f"AREA{area:02d}:{x:08X}")
            got = n and n["reach"] != "unreachable"
            print(f"AREA{area:02d} {x:08X}: {'reachable' if got else 'MISSED'}"
                  f" data_refs={n and n['data_refs'][:4]} reach={n and n['reach']}")
            ok &= bool(got)
    # every function the old per-level censuses saw executing must be reachable
    seen = old_census_hits()
    miss = [k for k in sorted(seen) if k in nodes and nodes[k]["reach"] == "unreachable"]
    unknown = [k for k in sorted(seen) if k not in nodes]
    print(f"old census hits: {len(seen)}; statically unreachable among them: {len(miss)}; "
          f"not a function entry: {len(unknown)}")
    for k in miss[:40]:
        print("  unreachable but executed:", k, nodes[k]["name"])
    dyn = dynamic_hits()
    if dyn:
        miss2 = [k for k in sorted(dyn) if k in nodes and nodes[k]["reach"] == "unreachable"]
        print(f"dynamic hits: {len(dyn)}; statically unreachable among them: {len(miss2)}")
        for k in miss2[:40]:
            print("  unreachable but executed:", k, nodes[k]["name"])
    print("VALID" if ok else "INVALID")


def old_census_hits() -> set[str]:
    """Boot functions the per-level route censuses (route_census.py) saw executing."""
    out = set()
    for base in (ROOT / "build/s87/census/runs", ROOT / "build/fork_refs/s87/census/runs"):
        for p in base.rglob("*.json") if base.exists() else ():
            try:
                d = json.loads(p.read_text())
            except Exception:
                continue
            for h in d.get("hits", []) if isinstance(d, dict) else []:
                a = h.get("pc")
                a = int(a, 16) if isinstance(a, str) else a
                if a is not None and a < ARENA:
                    out.add(f"boot:{a:08X}")
    return out


def overlay_ids() -> dict[int, str]:
    ids = {}
    for area in AREAS:
        ov = (ROOT / f"extract/OVERLAY/AREA{area:02d}.BIN").read_bytes()
        ids[struct.unpack_from("<I", ov, 4)[0]] = f"AREA{area:02d}"
    return ids


# ---------------------------------------------------------------------------
# dynamic coverage

DYN = OUT / "dynamic"


def take_list(which: str) -> list[Path]:
    g = sorted(p for p in (ROOT / "build/guided_play").glob("g[0-9][0-9]_*") if (p / "end.json").exists())
    h = sorted(p for p in (ROOT / "build/human_play").iterdir() if (p / "end.json").exists())
    if which == "all":
        return g + h
    if which == "guided":
        return g
    if which == "human":
        return h
    names = which.split(",")
    return [p for p in g + h if any(p.name == n or p.name.startswith(n + "_") for n in names)]


def probe_pcs() -> list[int]:
    nodes = load_static()
    return sorted({n["addr"] for n in nodes.values()})


def run_guided_take(take: Path, chunk: int) -> dict:
    import record_guided_run as rgr
    rop = rgr.rop
    start = json.loads((take / "start.json").read_text())
    end = json.loads((take / "end.json").read_text())
    rows = rop.records(take)
    card = take / "card_start.ps2"
    out = DYN / take.name
    scratch = out / "session"
    scratch.mkdir(parents=True, exist_ok=True)
    pcs = probe_pcs()
    ids = overlay_ids()
    chunks = []
    t0 = time.time()
    with rgr.GuidedSession(Path(start["state_abs"]), scratch, card if card.exists() else None, "replay",
                           blocks=rgr.blocks_of(start),
                           probe_blocks=rgr.session.probe_blocks_for(start)) as s:   # the take's timing model
        c = s._client
        if s.start_machine["hashes"] != start["hashes"]:
            raise RuntimeError("start machine differs")
        c.call("input_timeline", entries=rgr.timeline(rows, start["vsync"], rgr.SHIFT), index="vsync",
               mode="replace")
        rop.schedule_card_events(c, take, s.server_version)
        r = c.call("probe_add", pcs=pcs, action="count", label="census")
        delay = r.get("delay_slot_pcs") or []
        total = end["vsync"] - start["vsync"]
        done = 0
        prev_ov = s.u32(ARENA + 4)
        while done < total:
            n = min(chunk, total - done)
            c.call("run", timeout=86400 + 60, until={"vsyncs": n}, timeout_s=86400)
            done += n
            lst = c.call("probe_list", hit_only=True, symbols=False)
            ov = s.u32(ARENA + 4)
            hits = sorted({p["pc"] if isinstance(p["pc"], int) else int(p["pc"], 16) for p in lst["probes"]})
            chunks.append(dict(vsync=start["vsync"] + done, ov_before=prev_ov, ov_after=ov, hits=hits))
            c.call("probe_reset")
            prev_ov = ov
        c.call("probe_remove", all=True)
        got = rop.machine(c)
        rop.disarm(c, s.root, scratch, "p_")
    exact = got["hashes"] == end["hashes"] and got["ee_cycle"] == end["ee_cycle"]
    doc = dict(take=take.name, kind="guided", exact=exact, seconds=round(time.time() - t0, 1),
               vsyncs=total, delay_slot_pcs=len(delay), chunks=chunks,
               ids={str(k): v for k, v in ids.items()})
    return doc


def run_human_take(take: Path, chunk: int) -> dict:
    """The user's take (record_original_play.replay's path) with the same chunked count probes;
    nothing is written into the take folder."""
    import record_original_play as rop
    start, end = (json.loads((take / f).read_text()) for f in ("start.json", "end.json"))
    rows = rop.records(take)
    pcs = probe_pcs()
    ids = overlay_ids()
    chunks = []
    t0 = time.time()

    def ov_id(c) -> int:
        return struct.unpack("<I", bytes.fromhex(c.call("mem_read", space="ee", addr=ARENA + 4, len=4,
                                                        **{"as": "hex"})["hex"]))[0]
    with rop.open_session() as s:   # the project's run lock and keep root
        cfg = rop.replay_config_for(start)   # the take's block mode and probe-block shape (fork 0.8.0)
        rop.use_card(s, take, cfg)
        inst = s.launch("replay", cfg)
        c = inst.client()
        c.wait_vm(120)
        c.call("halt")
        c.call("set_tick_pc", pc=rop.session.LOOP_TOP)
        got0 = rop.machine(c)
        if {k: got0[k] for k in ("vsync", "hashes")} != {k: start[k] for k in ("vsync", "hashes")}:
            raise RuntimeError("start machine differs")
        c.call("input_timeline", **rop.timeline_args(take))   # every pad slot the take used
        r = c.call("probe_add", pcs=pcs, action="count", label="census")
        delay = r.get("delay_slot_pcs") or []
        total = end["vsync"] - start["vsync"]
        done, prev_ov = 0, ov_id(c)
        while done < total:
            n = min(chunk, total - done)
            c.call("run", timeout=86400 + 60, until={"vsyncs": n}, timeout_s=86400)
            done += n
            lst = c.call("probe_list", hit_only=True, symbols=False)
            ov = ov_id(c)
            hits = sorted({p["pc"] if isinstance(p["pc"], int) else int(p["pc"], 16) for p in lst["probes"]})
            chunks.append(dict(vsync=start["vsync"] + done, ov_before=prev_ov, ov_after=ov, hits=hits))
            c.call("probe_reset")
            prev_ov = ov
        c.call("probe_remove", all=True)
        got = rop.machine(c)
    exact = got["hashes"] == end["hashes"] and got["ee_cycle"] == end["ee_cycle"]
    return dict(take=take.name, kind="human", exact=exact, seconds=round(time.time() - t0, 1), vsyncs=total,
                delay_slot_pcs=len(delay), chunks=chunks, ids={str(k): v for k, v in ids.items()})


def attribute(doc: dict, nodes: dict) -> dict[str, int]:
    """{node key: first vsync} from a take's chunks."""
    ids = {int(k): v for k, v in doc["ids"].items()}
    first = {}
    for ch in doc["chunks"]:
        mods = {ids.get(ch["ov_before"]), ids.get(ch["ov_after"])} - {None}
        for a in ch["hits"]:
            if a < ARENA:
                k = f"boot:{a:08X}"
                if k in nodes:
                    first.setdefault(k, ch["vsync"])
            else:
                for m in mods:
                    k = f"{m}:{a:08X}"
                    if k in nodes:
                        first.setdefault(k, ch["vsync"])
    return first


def dynamic_hits() -> dict[str, list]:
    if not DYN.exists():
        return {}
    nodes = load_static()
    out: dict[str, list] = {}
    for p in sorted(DYN.glob("*/coverage.json")):
        doc = json.loads(p.read_text())
        for k, v in attribute(doc, nodes).items():
            out.setdefault(k, []).append([doc["take"], v])
    return out


def cmd_dynamic(a) -> None:
    takes = take_list(a.takes)
    for t in takes:
        dst = DYN / t.name / "coverage.json"
        if dst.exists() and not a.force:
            print(t.name, "done")
            continue
        try:
            human = t.parent.name == "human_play"
            doc = (run_human_take if human else run_guided_take)(t, a.chunk)
        except Exception as exc:  # noqa: BLE001  (one take's failure is recorded, the rest go on)
            print(t.name, "FAILED", type(exc).__name__, exc, flush=True)
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(json.dumps(doc))
        nhit = len({h for ch in doc["chunks"] for h in ch["hits"]})
        print(f"{t.name}: {'EXACT' if doc['exact'] else 'DIFFERS'} {doc['vsyncs']} vsyncs "
              f"{doc['seconds']} s, {nhit} entries hit", flush=True)


# ---------------------------------------------------------------------------
# port coverage

HEX8 = re.compile(r"(?<![0-9A-Fa-fx])(?:(?:0x)?(00[0-9A-Fa-f]{6})|0x([1-8][0-9A-Fa-f]{5}))(?![0-9A-Fa-f])")
AREA_IN_NAME = re.compile(r"area(\d\d)", re.I)
DEFINITION = re.compile(r"\b([A-Za-z_]\w*)\s*\([^;{}]*\)\s*\{", re.S)
PROTO_NOTE = re.compile(r"^[A-Za-z_][\w\s\*]*?\b([A-Za-z_]\w*)\s*\([^;{}]*\)\s*[;{]?\s*"
                        r"/[*/]\s*(?:0x)?(00[0-9A-Fa-f]{6})\s*(?:\*/)?\s*$")
# the port's level_readiness.py ALIASES: translations whose names carry no address
ALIASES = {
    # the second half's and AREA07's area inits: em_area01_state's mid_init (the four stores; lane FIN-H)
    "AREA07:00823970": ("src/game/em_area01_state.c", "mid_init"),
    "AREA14:00823740": ("src/game/em_area01_state.c", "mid_init"),
    "AREA16:00824420": ("src/game/em_area01_state.c", "mid_init"),
    "AREA17:00823B80": ("src/game/em_area01_state.c", "mid_init"),
    "boot:001FC520": ("src/game/em_sfx_bank.c", "em_sfx_service_release"),
    "boot:0017A800": ("src/game/em_aim_fire_control.c", "pitch_to_target"),
    "boot:0017AF70": ("src/game/em_aim_fire_control.c", "track_target"),
    "boot:001A56A0": ("src/game/em_actor_collision.c", "column_round"),
    "AREA19:008298D0": ("src/game/em_area01_overlay.c", "em_area01_ovl_00828850"),
    "boot:00185420": ("src/game/em_item_device.c", "em_item_device_find"),
    "boot:00184D20": ("src/game/em_item_device.c", "em_item_device_find"),
}
AREA_GUARD = re.compile(r"(?:area|d810700)\s*==\s*(0x[0-9A-Fa-f]+|\d+)u?")


SHIM_NAME = re.compile(r"([0-9A-Fa-f]{8})$")


def _strip_shims(code: str) -> tuple[str, set]:
    """Blank the call shims out of comment-stripped code: a function named after an address whose body
    forwards a call TO that address (a hook wrapper `l15f_c_001C1500` calling `o->h->w_001C1500(...)`,
    a bridge adapter `m15f_w_001C1500` building `.function = 0x001C1500u` for the runtime). A shim is a
    call site, not a translation, and its address constant is not a binding: counting them made the
    census list 001C1500 / 001C1570 as ported while no live table served them (lane FIN-H). Returns the
    code with each shim's text replaced by its newlines, and the shim names."""
    out, last, names = [], 0, set()
    for m in DEFINITION.finditer(code):
        if m.start() < last:
            continue
        t = SHIM_NAME.search(m.group(1))
        if not t:
            continue
        depth, j = 0, m.end() - 1
        while j < len(code):
            if code[j] == "{":
                depth += 1
            elif code[j] == "}":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        body = code[m.end():j]
        a = t.group(1)
        if re.search(rf"->\s*w_{a}\s*\(|\{{\s*\.function\s*=\s*0x{a}u?\b", body, re.I):
            names.add(m.group(1))
            out.append(code[last:m.start()])
            out.append("\n" * code.count("\n", m.start(), j + 1))
            last = j + 1
    out.append(code[last:])
    return "".join(out), names


def _slots_no_host_fills(port: Path) -> set:
    """Addresses whose worker slots `w_<address>` the port reads but no host fills, in any struct (the
    port's tools/unfilled_slots.py: clang's AST of every built source, positional and designated
    initializers and stores). Empty when the port has no such tool."""
    tool = port / "tools" / "unfilled_slots.py"
    if not tool.exists():
        return set()
    import importlib.util
    spec = importlib.util.spec_from_file_location("port_unfilled_slots", tool)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    s = mod.scan(os.cpu_count() or 8)
    # the scan also reports slots other than w_<address> (since the port's 31191fda); keep those only
    fills = {k for k in s["fills"] if "|w_" in k}
    reads = {k for k in s["reads"] if "|w_" in k}
    filled = {k.split("|w_")[1].upper() for k in fills}
    return {k.split("|w_")[1].upper() for k in reads if k not in fills} - filled


def _strip_slot_calls(code: str, unfilled: set) -> str:
    """Blank the address constant on every line that names a worker slot `w_<address>` no host fills
    (a fail-stop `NEED(w_00200360, 0x00200360u)`, a call `SF_CALL(.., 0x1FEFE0u, w_001FEFE0, ..)`).
    Such a line is the call site of an empty slot, not a binding: counting it made the census list
    001F6E80 as bound while nothing filled its slot (lane FIN-E; lane SLOTS)."""
    if not unfilled:
        return code
    out = []
    for ln in code.split("\n"):
        for a in {m.upper() for m in re.findall(r"\bw_([0-9A-Fa-f]{8})\b", ln)} & unfilled:
            ln = re.sub(rf"\b0x0*{a.lstrip('0')}u?\b", lambda m: " " * len(m.group(0)), ln, flags=re.I)
        out.append(ln)
    return "\n".join(out)


def _strip_comments(text: str) -> tuple[str, str]:
    code, com = [], []
    i, n = 0, len(text)
    while i < n:
        if text.startswith("/*", i):
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            com.append(text[i:j])
            code.append("\n" * text.count("\n", i, j))
            i = j
        elif text.startswith("//", i):
            j = text.find("\n", i)
            j = n if j < 0 else j
            com.append(text[i:j])
            i = j
        elif text[i] == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            code.append(" " * (j + 1 - i))   # string literals (messages) are not bindings
            com.append(text[i:j + 1])
            i = j + 1
        else:
            code.append(text[i])
            i += 1
    return "".join(code), "\n".join(com)


def cmd_port(a) -> None:
    port = Path(a.port).resolve()
    nodes = load_static()
    boot = {n["addr"] for n in nodes.values() if n["mod"] == "boot"}
    ov_at: dict[int, set] = {}
    for n in nodes.values():
        if n["mod"] != "boot":
            ov_at.setdefault(n["addr"], set()).add(n["mod"])
    # also map interior addresses (translations cite internal addresses) to their function
    spans = sorted((n["addr"], n["addr"] + max(n["size"], 4), k) for k, n in nodes.items() if n["mod"] == "boot")
    starts = [s[0] for s in spans]
    rec: dict[str, dict] = {}

    def mark(k: str, kind: str, f: str) -> None:
        r = rec.setdefault(k, dict(code=set(), ident=set(), comment=set(), defined=set()))
        r[kind].add(f)

    files = [p for p in (port / "src").rglob("*") if p.suffix in (".c", ".h", ".inc", ".m", ".cpp")]
    # only the sources the port builds: a translation unit the Makefile never compiles (a dead module such as
    # em_level5_state.c) binds nothing (lane FIN-H); headers and .inc files count where included
    mk = (port / "Makefile").read_text(errors="replace") if (port / "Makefile").exists() else None
    if mk is not None:
        files = [p for p in files if p.suffix in (".h", ".inc") or str(p.relative_to(port)) in mk]
    unfilled = _slots_no_host_fills(port)
    if unfilled:
        print("worker slots no host fills (their call sites are not bindings):", " ".join(sorted(unfilled)))
    for p in files:
        rel = str(p.relative_to(port))
        text = p.read_text(errors="replace")
        code, com = _strip_comments(text)
        code, _ = _strip_shims(code)
        code = _strip_slot_calls(code, unfilled)
        areas = {int(x) for x in AREA_IN_NAME.findall(p.name)}
        guards = {int(x, 0) for x in AREA_GUARD.findall(code)}
        for kind, body in (("code", code), ("comment", com)):
            for m in HEX8.finditer(body):
                v = int(m.group(1) or m.group(2), 16)
                ident = kind == "code" and (m.start() > 0 and (body[m.start() - 1] == "_" or body[m.start() - 1].isalpha()))
                # a bare 00xxxxxx token in code is no number (C reads it as octal): it is a name pasted by a
                # call macro (`C(001C1500, ...)` -> l15f_c_001C1500), a call site, not a binding (FIN-H)
                ident = ident or (kind == "code" and m.group(1) is not None and
                                  body[m.start():m.start() + 2].lower() != "0x")
                kk = "ident" if ident else kind
                if v < ARENA:
                    if v in boot:
                        mark(f"boot:{v:08X}", kk, rel)
                    elif kind != "comment":
                        i = bisect.bisect_right(starts, v) - 1
                        if i >= 0 and v < spans[i][1]:
                            mark(spans[i][2], "comment", rel)   # an interior address: a citation
                elif v in ov_at:
                    cand = ov_at[v]
                    named = {f"AREA{x:02d}" for x in areas | guards} & cand
                    if ident:   # an identifier that names its area (em_area06_port_00826BA0) decides alone
                        own = AREA_IN_NAME.findall(body[max(0, m.start() - 40):m.start()].split()[-1]
                                                   if body[max(0, m.start() - 40):m.start()].split() else "")
                        if own:
                            named = {f"AREA{int(own[-1]):02d}"} & cand
                    for mod in (named or cand):
                        mark(f"{mod}:{v:08X}", kk if named or len(cand) == 1 else "comment", rel)
    # definitions (the port's tools/level_readiness.py rule): a function DEFINED in src/ whose name
    # ends in the address; an overlay one takes its area from the file name (or the symbol)
    for p in files:
        code, _ = _strip_shims(_strip_comments(p.read_text(errors="replace"))[0])
        rel = str(p.relative_to(port))
        for m in DEFINITION.finditer(code):
            sym = m.group(1)
            t = re.search(r"(?:_|^e|[a-z])([0-9A-Fa-f]{6,8})$", sym)
            if not t:
                continue
            v = int(t.group(1), 16)
            if v < ARENA and v in boot:
                mark(f"boot:{v:08X}", "defined", rel)
            elif v in ov_at:
                own = AREA_IN_NAME.findall(sym) or AREA_IN_NAME.findall(p.name)
                if own:
                    mod = f"AREA{int(own[-1]):02d}"
                    if mod in ov_at[v]:
                        mark(f"{mod}:{v:08X}", "defined", rel)
    for k, (f, sym) in ALIASES.items():
        mark(k, "defined", f + ":" + sym)
    # a prototype or definition annotated with exactly one address on its line
    # (`int em_player_closure_state0E(...);   /* 00168050 */`)
    for p in files:
        rel = str(p.relative_to(port))
        own = AREA_IN_NAME.findall(p.name)
        for ln in p.read_text(errors="replace").splitlines():
            m = PROTO_NOTE.match(ln)
            if not m:
                continue
            v = int(m.group(2), 16)
            if v < ARENA and v in boot:
                mark(f"boot:{v:08X}", "defined", rel)
            elif v in ov_at and own and f"AREA{int(own[-1]):02d}" in ov_at[v]:
                mark(f"AREA{int(own[-1]):02d}:{v:08X}", "defined", rel)
    # the reviewed census ledgers (level_readiness.py census_ledgers rule): the latest status per key
    ledger = {}
    # WHOLE_GAME_LEDGER: the hidden-gap lanes' rows (functions outside the per-level routes), same
    # columns as the level 2/3 ledgers (address, region, ..., status in the fifth cell)
    for level, name in enumerate(("FIRST_LEVEL_CENSUS", "SECOND_LEVEL_CENSUS", "THIRD_LEVEL_CENSUS",
                                  "WHOLE_GAME_LEDGER"), 1):
        if not (port / "docs" / f"{name}.md").exists():
            continue
        for ln in (port / "docs" / f"{name}.md").read_text().splitlines():
            cells = [x.strip() for x in ln.strip().strip("|").split("|")]
            if not ln.startswith("|") or len(cells) < 6:
                continue
            m = re.fullmatch(r"(?:0x)?(00[0-9A-Fa-f]{6})", cells[0].strip("`"))
            if not m:
                continue
            v = int(m.group(1), 16)
            if level == 1:
                mod, status = ("AREA11" if v >= ARENA else "boot"), cells[3]
            else:
                mod, status = ("boot" if cells[1] == "boot" else cells[1]), cells[4]
            if status in ("live", "verified-unbound", "unverified", "missing", "boundary", "stand-in",
                          "unreachable"):
                ledger[f"{mod}:{v:08X}"] = f"{status} ({name})"
    out = {k: {kk: sorted(vv) for kk, vv in r.items()} for k, r in rec.items()}
    (OUT / "port.json").write_text(json.dumps(dict(port=str(port), head=_git_head(port), rows=out,
                                                   ledger=ledger)))
    c = dict(defined=0, code=0, ident=0, comment=0)
    for r in out.values():
        c["defined" if r["defined"] else "code" if r["code"] else "ident" if r["ident"] else "comment"] += 1
    print("port evidence:", c, "->", OUT / "port.json")


def _git_head(p: Path) -> str:
    import subprocess
    return subprocess.run(["git", "-C", str(p), "rev-parse", "--short", "HEAD"], capture_output=True,
                          text=True).stdout.strip()


# ---------------------------------------------------------------------------
# the port document (addresses, names, counts and reasons only)

# likely player reach of a (B) group, highest first (lane judgement; see the document)
REACH_RANK = ["weapon_equip", "entity_logic", "entity_update", "actor_anim", "hud_objects", "ui_screens",
              "save_memcard", "input_io", "frame_update", "frame_main", "area_state", "area_logic", "overlay",
              "fx_render", "math_vector", "lowmem", "anim_runtime"]


def _effort(nbytes: int) -> str:
    return "S (< 1 KB)" if nbytes < 1024 else "M (1-4 KB)" if nbytes < 4096 else "L (> 4 KB)"


def _addrs(keys: list[str], per_line: int = 10) -> str:
    out = []
    for i in range(0, len(keys), per_line):
        out.append("  " + ", ".join(keys[i:i + per_line]))
    return "\n".join(out)


def cmd_doc(a) -> None:
    import collections
    doc = json.loads((OUT / "census.json").read_text())
    nodes = load_static()
    rows = doc["rows"]
    covered = sorted(p.parent.name for p in DYN.glob("*/coverage.json"))
    cov = [json.loads((DYN / t / "coverage.json").read_text()) for t in covered]
    executed = {k for k, r in rows.items() if r["executed"]}
    L = []
    w = L.append
    c = collections.Counter(r["cls"] for r in rows.values())
    w("# Whole-game census: every reachable original function and its port status\n")
    w(f"Generated by the decomp's `tools/game_census.py doc` (lane CENSUS-ALL, {time.strftime('%Y-%m-%d')}) "
      f"against port HEAD `{doc['port_head']}`. Addresses, names, counts and reasons only: no original code, "
      "data or disassembly. The machine-readable table is the decomp's ignored "
      "`build/census_all/census.json` (re-run below).\n")
    w("## 1. The answer\n")
    w("The port fail-stops at any unbound original function. This census turns the unknown gaps into a "
      "finite list: every function the game can reach (static reachability over the boot ELF and all 19 "
      "overlays), whether a kept recording executed it (count probes over the replays), and whether the "
      "port translates or binds it. Section 5, list **(B)**, is the hidden-gap list: reachable, never "
      "executed by any recording, and not ported. Until (B) is empty (or each entry is ported or shown "
      "unreachable in practice), a path no recording took can still reach a fail-stop.\n")
    w("| Class | Meaning | Functions | Bytes |")
    w("|---|---|---:|---:|")
    names = dict(P="ported (translated and/or bound in the port)",
                 A="(A) executed by a recording, not ported",
                 B="(B) reachable, never executed by a recording, not ported",
                 C="(C) reachable, handled another way (boundary, stand-in)",
                 D="(D) statically unreachable", X="not code (FUNCTIONS.csv word/data rows)")
    for k in "PABCDX":
        w(f"| {k} | {names[k]} | {c.get(k, 0)} | {sum(r['size'] for r in rows.values() if r['cls'] == k):,} |")
    tv = sum(d["vsyncs"] for d in cov)
    w(f"\nDynamic coverage: {len(cov)} recordings replayed ({tv:,} vsyncs, {tv / 59.94 / 3600:.2f} h of game "
      f"time); {len(executed)} function entries executed; replays exact: "
      f"{sum(1 for d in cov if d['exact'])} of {len(cov)}.")
    missing_takes = [t.name for t in take_list("all") if t.name not in covered]
    if missing_takes:
        w(f"**Partial:** {len(missing_takes)} recordings not yet replayed: {', '.join(missing_takes)}. "
          "Their functions count as never executed here, so (A) can only grow and (B) only shrink when "
          "they are added.")
    w("")
    w("## 2. Method\n")
    w("**Static reachability** (`static`). Functions: `docs/FUNCTIONS.csv` (boot) and "
      "`overlay_match.true_functions` per overlay (runtime address = link vram + 0x40). Edges: direct "
      "calls, tail jumps and branches into another function, and address constants built in code (a "
      "high/low pair whose value is a function entry). Roots: the entry point and every data word equal to "
      "a function entry (boot data outside code bodies, each overlay's header and data sections). A boot "
      "data word inside the overlay arena is credited to every overlay with an entry at that address (an "
      "over-approximation: it can only add reachable functions, never hide one).\n")
    w("Validation: (1) the three AREA21 functions an earlier overview called \"no static reference\" "
      "(00824CF0, 00824FE0, 00825B00) are found, through boot spawn data words; the first version of the "
      "detector missed them (it scanned only the overlay's own data), which is why the boot data scan "
      "covers every word outside a code body. (2) All 1,873 boot functions the per-level route censuses "
      "(`route_census.py`, 37 passes) saw executing are statically reachable; the first version missed two "
      "(001C2690, reached by a branch from another function, and 001C2FF0, an interior piece of 001C2770), "
      "which added branch edges. (3) Every function the replays below executed is statically reachable "
      f"({sum(1 for k in executed if nodes[k]['reach'] == 'unreachable')} exceptions).\n")
    w("**Dynamic coverage** (`dynamic`). Each kept recording (Claude's guided takes g01..g80 and the user's "
      "takes, read only) is replayed hidden in the fork from its own start state with inline count probes "
      "on every function entry (one session holds all of them), stopped every 600 vsyncs to read the hit "
      "list and the resident overlay id, so an overlay hit is credited to the overlay that was loaded. The "
      "run lock is released between takes. Each replay's end machine (hashes and EE cycle) is compared with "
      "the take's end.json.\n")
    w("**Port coverage** (`port`). Mechanical, from `src/` and the census ledgers: *translated* = a "
      "function defined in `src/` whose name ends in the address (the rule of the port's "
      "`tools/level_readiness.py`, overlay area from the symbol or file name, plus its aliases); *bound* = "
      "the address as a constant in code (dispatch cases, entry tables, binding tables); *ledger* = the "
      "latest status in FIRST/SECOND/THIRD_LEVEL_CENSUS and WHOLE_GAME_LEDGER (live, verified-unbound, unverified count as "
      "ported; stand-in and boundary as (C); a WHOLE_GAME_LEDGER `missing` row overrides a mechanical *bound* "
      "(a hook's callee address the live host does not serve), and its `unreachable` row (a data word that "
      "is not a pointer) makes the row (D)). An address only cited in comments or strings does not count, "
      "nor does a call shim (a function named after an address that only forwards a call to it: a hook "
      "wrapper or a runtime adapter), a bare 00xxxxxx token (a call macro's pasted name), or a source the "
      "port's Makefile does not build (lane FIN-H: 001C1500 / 001C1570 had read as ported that way), "
      "nor an address constant on a line that names a worker slot `w_<address>` no host fills (the port's "
      "`tools/unfilled_slots.py`, clang's AST of the built sources: such a line is the empty slot's call "
      "site; lane SLOTS, after 001F6E80 had read as bound that way). "
      "Limits: *translated* does not prove the translation is bound in every area (the port's dispatch is "
      "code, not a table, so it cannot print its bound set); a translation named without its address and "
      "absent from the ledgers is missed (the row then shows here as unported).\n")
    w("**(C) rules.** The platform boundaries of FIRST_LEVEL_CENSUS section 4 applied to the whole ELF: "
      + "; ".join(f"{lo:08X}..{hi:08X} {why}" for lo, hi, why in BOUNDARIES) +
      ". The VU0 math leaves (001026A0..00103237) and libm (0011C4C8..0011FD77) are game-visible arithmetic "
      "and stay normal rows.\n")
    w("## 3. Counts per area and subsystem\n")
    per = collections.defaultdict(collections.Counter)
    pb = collections.defaultdict(int)
    for r in rows.values():
        g = r["mod"] if r["mod"] != "boot" else f"boot {r['subsystem']}"
        per[g][r["cls"]] += 1
        if r["cls"] == "B":
            pb[g] += r["size"]
    w("| Module | P | A | B | B bytes | C | D | X |")
    w("|---|---:|---:|---:|---:|---:|---:|---:|")
    for g in sorted(per, key=lambda x: (not x.startswith("AREA"), x)):
        q = per[g]
        w(f"| {g} | {q['P']} | {q['A']} | {q['B']} | {pb[g]:,} | {q['C']} | {q['D']} | {q['X']} |")
    w("\n## 4. (A) executed by a recording, not ported\n")
    A = sorted((k for k, r in rows.items() if r["cls"] == "A"))
    if not A:
        w("None.\n")
    else:
        w("| Function | Name | Bytes | First seen (take, vsync) | Port evidence |")
        w("|---|---|---:|---|---|")
        for k in A:
            r = rows[k]
            w(f"| {k} | {r['name']} | {r['size']} | {r['first'][0]} {r['first'][1]} | {r['port']} |")
        w("")
    w("## 5. (B) reachable, never executed, not ported: the hidden-gap list\n")
    w("Grouped by module, ranked by likely player reach (lane judgement from the subsystem: weapons, "
      "enemies and the player's states first, then HUD and menus, saves, input, frame and area logic, "
      "overlays, effects, arithmetic). *Gate* = the executed functions that call or reference it (where "
      "execution would branch off the recorded path), else the data word that holds it. Effort is sized "
      "by bytes: S < 1 KB, M 1-4 KB, L > 4 KB per group.\n")
    B = [k for k, r in rows.items() if r["cls"] == "B"]
    groups = collections.defaultdict(list)
    for k in B:
        r = rows[k]
        groups["overlay " + r["mod"] if r["mod"] != "boot" else r["subsystem"]].append(k)

    def rank(g: str) -> tuple:
        base = "overlay" if g.startswith("overlay") else g
        return (REACH_RANK.index(base) if base in REACH_RANK else len(REACH_RANK), g)
    w("| Rank | Group | Functions | Bytes | Effort |")
    w("|---:|---|---:|---:|---|")
    order = sorted(groups, key=rank)
    for i, g in enumerate(order, 1):
        nb = sum(rows[k]["size"] for k in groups[g])
        w(f"| {i} | {g} | {len(groups[g])} | {nb:,} | {_effort(nb)} |")
    w("")
    for i, g in enumerate(order, 1):
        w(f"### 5.{i} {g}\n")
        w("| Function | Name | Bytes | Reached by | Gate | Port evidence |")
        w("|---|---|---:|---|---|---|")
        for k in sorted(groups[g]):
            r, n = rows[k], nodes[k]
            gate = sorted({x for x in n["called_by"] + n["code_refs"] if x in executed})
            gate_s = ", ".join(gate[:3]) + (" ..." if len(gate) > 3 else "") if gate else \
                ("data " + ", ".join(n["data_refs"][:2]) if n["data_refs"] else
                 "via " + ", ".join(sorted(set(n["called_by"] + n["code_refs"]))[:2]))
            w(f"| {k} | {r['name']} | {r['size']} | {r['reach']} | {gate_s} | {r['port']} |")
        w("")
    w("### 5.x Translated, reached through a pointer, with no address binding seen\n")
    w("Not in (B): the port defines a translation, but the function is reached through a data word or a "
      "code-built address (a behaviour, callback or table entry) and no address constant for it appears "
      "in the port's code, so a dispatcher may not reach the translation. Not executed by any recording. "
      "Check each binding before relying on it.\n")
    T = sorted(k for k, r in rows.items() if r["cls"] == "P" and r["port"] == "translated" and r["pointer"]
               and not r["executed"])
    w(f"{len(T)} functions, {sum(rows[k]['size'] for k in T):,} bytes:")
    w(_addrs(T, 8))
    w("")
    w("## 6. (C) reachable, handled another way\n")
    cg = collections.defaultdict(list)
    for k, r in rows.items():
        if r["cls"] == "C":
            cg[r["why"] if not r["why"].startswith("ledger") else r["why"].split(" (")[0]].append(k)
    for why in sorted(cg, key=lambda x: -len(cg[x])):
        ks = sorted(cg[why])
        ex = sum(1 for k in ks if k in executed)
        w(f"- **{why}** ({len(ks)}, {sum(rows[k]['size'] for k in ks):,} bytes; {ex} executed by a recording):")
        w(_addrs([k.split(':', 1)[1] if k.startswith('boot') else k for k in ks]))
    w("")
    w("## 7. (D) statically unreachable\n")
    w("No call, branch, code constant or data word reaches these (dead library code, debug leftovers, "
      "functions reached only through a computed address the scan cannot see). A (D) function that a "
      "recording executes is moved to its normal class, so none of these ran in any replay.\n")
    dg = collections.defaultdict(list)
    for k, r in rows.items():
        if r["cls"] == "D":
            dg[r["mod"] if r["mod"] != "boot" else f"boot {r['subsystem']}"].append(k)
    for g in sorted(dg):
        ks = sorted(dg[g])
        w(f"- **{g}** ({len(ks)}, {sum(rows[k]['size'] for k in ks):,} bytes):")
        w(_addrs([k.split(':', 1)[1] for k in ks]))
    w("")
    w("## 8. Re-running\n")
    w("Decomp root, native arm64 macOS (the fork runs x86_64 under Rosetta, hidden):\n")
    w("```\n.venv/bin/python tools/game_census.py static     # ~1 s\n"
      ".venv/bin/python tools/game_census.py validate\n"
      ".venv/bin/python tools/game_census.py dynamic --takes all   # resumable, one JSON per take; ~100 vsyncs/s\n"
      ".venv/bin/python tools/game_census.py port       # reads ../extermination-port\n"
      ".venv/bin/python tools/game_census.py report\n"
      ".venv/bin/python tools/game_census.py doc --out ../extermination-port/docs/WHOLE_GAME_CENSUS.md\n```\n")
    w("After a port change only `port`, `report` and `doc` need re-running; `dynamic` only when a new "
      "recording is kept (`--takes gNN`).\n")
    Path(a.out).write_text("\n".join(L) + "\n")
    print("wrote", a.out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("static")
    sub.add_parser("validate")
    d = sub.add_parser("dynamic")
    d.add_argument("--takes", default="guided")
    d.add_argument("--chunk", type=int, default=600)
    d.add_argument("--force", action="store_true")
    p = sub.add_parser("port")
    p.add_argument("--port", default=str(ROOT.parent / "extermination-port"))
    sub.add_parser("report")
    dd = sub.add_parser("doc")
    dd.add_argument("--out", default=str(OUT / "WHOLE_GAME_CENSUS.md"))
    a = ap.parse_args()
    {"static": cmd_static, "validate": cmd_validate, "dynamic": cmd_dynamic, "port": cmd_port,
     "report": cmd_report, "doc": cmd_doc}[a.cmd](a)


# (C) rules: the platform boundaries of the port's FIRST_LEVEL_CENSUS.md section 4, extended to
# the whole ELF (game-visible arithmetic inside the SDK range stays a normal row)
BOUNDARIES = (
    (0x100000, 0x130000, "SDK / kernel / libc / libpad / libcdvd / libmc / libmpeg / EE sound library: host services"),
    (0x1CB5C0, 0x1DB000, "GS/VIF packet build, texture upload, display-object registry: the native renderer"),
    (0x1E7050, 0x1E7E00, "stream archive reads: host file reads of locally exported assets"),
    (0x1FA0D0, 0x1FE000, "EE sound driver internals and music streams: em_sfx / em_audio"),
    (0x1FE070, 0x1FF000, "CD stream service: host file reads"),
    (0x1FF080, 0x2009E0, "module loader and disc reads: em_module_loader + host reads"),
    (0x1F9820, 0x1F9D00, "stream / voice IOP service tick: em_stream_live and the host audio thread"),
    (0x203350, 0x207000, "IOP services, heap, MPEG glue: host OS / allocator / movie player"),
    (0x207060, 0x208B00, "2D GS draw layer: em_gfx 2D layer"),
    (0x22E630, 0x22FD00, "SDK GS setup: the native renderer"),
)
GAME_MATH = ((0x1026A0, 0x103238), (0x11C4C8, 0x11FD78))


def boundary(n: dict) -> str | None:
    if n["mod"] != "boot":
        return None
    a = n["addr"]
    if any(lo <= a < hi for lo, hi in GAME_MATH):
        return None
    for lo, hi, why in BOUNDARIES:
        if lo <= a < hi:
            return why
    return None


def port_level(r: dict | None) -> str:
    if not r:
        return "none"
    if r["defined"] and r["code"]:
        return "translated+bound"
    if r["defined"]:
        return "translated"
    if r["code"]:
        return "bound"
    if r["ident"]:
        return "referenced"
    return "cited"


def cmd_report(a) -> None:
    nodes = load_static()
    port = json.loads((OUT / "port.json").read_text())
    prow = port["rows"]
    dyn = dynamic_hits()
    takes = sorted({t for v in dyn.values() for t, _ in v})
    for k in old_census_hits():      # the per-level route censuses (boot entries; their beats start at boot)
        dyn.setdefault(k, []).append(["route_census", 0])
    rows = {}
    for k, n in nodes.items():
        lvl = port_level(prow.get(k))
        led = port.get("ledger", {}).get(k, "")
        if lvl in ("referenced", "cited", "none") and led.split(" ")[0] in ("live", "verified-unbound", "unverified"):
            lvl = "ledger: " + led
        # a reviewed WHOLE_GAME_LEDGER row overrides a mechanical "bound": an address constant can be a
        # hook's callee address that the live host never serves (em_camera_aim's sight drawers)
        overrule = lvl == "bound" and led.startswith("missing (WHOLE_GAME_LEDGER")
        if overrule:
            lvl = "ledger: " + led
        ported = not overrule and (lvl in ("translated+bound", "translated", "bound") or lvl.startswith("ledger: "))
        if not ported and led.startswith(("stand-in", "boundary")) and not boundary(n):
            lvl = "ledger: " + led
        run = dyn.get(k)
        if n.get("status") == "word" or n.get("subsystem") == "data" or n["size"] <= 4 and n["mod"] == "boot":
            cls, why = "X", "not code (a FUNCTIONS.csv word/data row)"
        elif n["reach"] == "unreachable" and not run:
            cls, why = "D", "no call, branch, code constant or data word reaches it"
        elif led.startswith("unreachable") and not run and not ported:
            cls, why = "D", "ledger: " + led   # the only static reach was a data word that is not a pointer
        elif ported:
            cls, why = "P", lvl
        elif boundary(n):
            cls, why = "C", boundary(n)
        elif lvl.startswith("ledger: ") and not overrule:
            cls, why = "C", lvl
        elif run:
            cls, why = "A", f"{run[0][0]} vsync {run[0][1]}"
        else:
            cls, why = "B", lvl
        root = n["root"]
        rows[k] = dict(cls=cls, why=why, port=lvl, mod=n["mod"], addr=n["addr"], size=n["size"],
                       name=n["name"], subsystem=n.get("subsystem", ""), reach=n["reach"], root=root,
                       root_data=nodes[root]["data_refs"][:3] if root else [],
                       executed=bool(run), first=run[0] if run else None,
                       pointer=n["reach"] in ("data", "code-ref"))
    doc = dict(port_head=port["head"], takes=takes, rows=rows)
    (OUT / "census.json").write_text(json.dumps(doc, indent=0))
    import collections
    c = collections.Counter(r["cls"] for r in rows.values())
    print("classes", dict(c), "takes with coverage:", len(takes))
    per = collections.defaultdict(collections.Counter)
    for r in rows.values():
        g = r["mod"] if r["mod"] != "boot" else f"boot/{r['subsystem']}"
        per[g][r["cls"]] += 1
    for g in sorted(per):
        print(f"  {g:24s}", dict(per[g]))


if __name__ == "__main__":
    main()
