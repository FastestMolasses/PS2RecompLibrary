#!/usr/bin/env python3
# Origin: <decomp>/tools/gen_sfx_registry.py @ 59061b1e
# Status: reference
# Adapt: sound-id -> WAV registry generator; the per-scene id lists were removed (fill your own)
"""gen_sfx_registry.py — emit the native port's SFX registry (sfx.txt).

Resolves engine SOUND IDS to the locally-decoded WAV files through
extract/audio_decoded/soundmap.json (the `audio_export.py soundmap`
output) and writes the port's `assets/sfx/sfx.txt` registry: one
`<id-hex> <abs-wav-path>` line per sound (em_sfx.c parses exactly that;
'#' lines are comments).

Soundmap schema (commit 99cf57d):
  - `sounds` keys are UPPERCASE zero-padded hex: '0x162', '0x3FB',
    '0x7D8' (a naive lowercase/`%x` lookup finds nothing).
  - GLOBAL ids carry the trigger-script decode inline:
        {"record": [g,b,sg,si], "bank": ..., "events": [...]}
  - AREA-TABLED / region-dependent ids instead carry "variants", each
    with the regions ("chunk04.n0") and the area list ("2.1") it is
    loaded for. Resolution order here: a variant listing the requested
    area wins; otherwise fall back to the area's region from
    `area_scene_map` (its best-coverage container bank).
  - Every event lists the WAV (relative to the soundmap's directory)
    and the integer SPU pitch word (audio_export.a0_pitch). The registry
    keeps the FIRST event's WAV.

RETIRED FOR PLAYBACK (2026-09, WP-14/H19): the native port no longer reads
sfx.txt. Its em_sfx loads assets/sfx/sfx_registry.emsr, produced by the
port's tools/export_sfx_registry.py, which carries every A0 event with its
integer pitch, Q14 volume inputs and sequencer tick. The legacy WAV rates
this file used to cite were x1.531 sharp (the retired tone_rate formula).
This tool remains the source of the per-scene id presets (SCENES) and the
door-pair / locked-door census, which the port exporter imports.

DOOR PAIR IDS (FINDINGS.md "DOOR SCRIPTS DECODED" s23): a door's open
sound is NOT a constant — `func_001BBD60` patches the op-0x0B sub-6
script record with `D_0024DB80[link >> 8][side]`, the halfword
[front_id, back_id] pair table indexed by the placement LINK halfword's
high byte (ids 0x3FB..0x40E). `--scene office` recomputes this from the
user's own local data: the AREA02 state-1 placement table (door records,
tools/placements.py) for the link bytes + the boot ELF for the pair
table. It also prints the matching `doorsfx <front> <back>` scene.txt
line the port's em_door consumes.

Usage (macOS arm64, plain python3 — no deps):
  tools/gen_sfx_registry.py --scene office \
      -o ../extermination-port/assets/sfx/sfx.txt
  tools/gen_sfx_registry.py 0x162 0x7D8 --area 2.1   # ad-hoc id list

Everything read here is the user's own locally-extracted material; the
output registry is likewise local-only (the port gitignores assets/).
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOUNDMAP = ROOT / "extract" / "audio_decoded" / "soundmap.json"
BOOT_ELF = ROOT / "elf" / "SCUS_971.12.elf"

# D_0024DB80 — door sound [front_id, back_id] halfword pair table
# (FINDINGS s23), 13 used entries (selectors 0..12).
DOOR_PAIR_VADDR = 0x24DB80
DOOR_PAIR_COUNT = 16

# LOCKED-DOOR "VO" — func_001BBAE0 (the locked script's op-0x09 native,
# decoded 2026-06-11/12 from the .s + local ELF data): the door LINK
# halfword's low 6 bits select through jtbl_0026E1A0 (6 cases) a RADIO
# MESSAGE LINE word 0x8000000X posted to the message machine
# D_002821B0 (mode 2, line D_002821B8, duck B0=2/B4=1). Bit 31 = the
# GLOBAL message table D_00264DD0[0] (per-area tables start at [1],
# func_001FD790); the 8-byte line records are {u16 duration/steps,
# s16 voice_cue, u8, u8 wait_stream}. Every locked-door line's
# voice_cue is -1: the "VO" is a TEXT-ONLY radio message (typewriter
# subtitle, bank slot 0x16 string[line]) — there is NO audio id to
# register. The decode below recomputes this from the user's local
# data per lock-gated door and emits the verdict as comments; if a
# future line ever carries a real cue, a `lockedvo` scene.txt line is
# emitted for the port's em_door (which plays it through em_sfx).
LOCKED_VO_JTBL_VADDR = 0x26E1A0
LOCKED_VO_CASE_LINE = {          # case target vaddr -> line index (REMOVED: read it
}                                # from your own ELF's jump table)
GLOBAL_MSG_PTR_VADDR = 0x264DD0  # D_00264DD0[0] = global message table

# Lock-gated door placements in the EXPORTED scenes (FINDINGS s56 lock
# gate: model 0x15 hinged + flags2-{0x16,0x17,0x3E} sliders): the two
# m15 security doors. (area, sub, overlay, table_vaddr) per scene.
LOCKED_DOOR_TABLES = [
    ("scene_office0 (AREA02 sub 0)", "AREA02.BIN", 0x827830),
    ("scene_drawbridge (AREA01 sub 0)", "AREA01.BIN", 0x82BD50),
]
SLIDER_LOCK_FLAGS2 = {0x16, 0x17, 0x3E}
FN_DOOR_HINGED = 0x001BC350
FN_DOOR_SLIDER = 0x001BB860

# The locked rattle — the locked script's op-0x17 sub-0 positional
# sound at its 60-frame mark (FINDINGS s23 D_0024DEC0 @24DD80).
LOCKED_RATTLE_ID = 0x3F2

# Per-scene id presets. REMOVED in the library copy: the original listed, per
# exported scene, every engine sound id that scene can fire, each with the
# function that requests it. Shape kept (the values below are made up):
SCENES = {
    "example": {
        "area": "2.1",                 # the soundmap's area key
        "overlay": "AREA02.BIN",       # the overlay holding the placement table
        "table_vaddr": 0x828170,       # that table's address (an example)
        "ids": [0x0001, 0x0002],       # ids this scene fires (fill from your census)
    },
}


# ---------------------------------------------------------------------------
# FIRST-LEVEL SOUND CENSUS (WP-14, 2026-09-25; the port's
# docs/SFX_REGISTRY_FIRST_LEVEL.md). Every sound id the first level (New
# Game -> the AREA11 opening -> all of AREA11 -> its exit) can request,
# with the evidence for each group. The port's tools/export_sfx_registry.py
# appends these ids to the AREA11 (11.0) scope after the "snow" preset
# above, so the entries that preset already exported keep their bytes.
#
# Evidence kinds:
#   ROUTE   the original requested the id on the recorded first-level route
#           (tools/sfx_request_probe.py: persistent breakpoints on 001FB9F0,
#           001FBD50 and 001FC580 over the startup segment and route beats
#           00..14 in the hidden PCSX2; build/sfx_probe/report_A.json);
#   CONST   a constant id argument at a sound call or tail jump (001FB9F0
#           a0, 001FBD50 / 001FC580 a1, 001FC3C0 a2) of an original function
#           that runs on the route (the route census, build/s87/census), that
#           a first-level port translation binds, or that those reach
#           (calls, installed behaviors, function tables, forwarding thunks:
#           tools/sfx_request_probe.py scan, which fails on a reachable id
#           missing here);
#   DATA    an id computed by original code from data the first level can
#           present.
#
# REMOVED in the library copy: the surface -> id-block table and the ~40
# evidence-tagged id groups of the first project. Shape kept (made-up values):
FIRST_LEVEL_AREA = "11.0"
FIRST_LEVEL_SURFACE_BLOCKS = {       # surface kind -> (footstep block base, landing ids)
    0x00: (0x0010, (0x001F, 0x0020)),
}


def _run(base: int, count: int = 5) -> tuple[int, ...]:
    return tuple(range(base, base + count))


def _surface_ids() -> tuple[int, ...]:
    out: list[int] = []
    for block, landing in FIRST_LEVEL_SURFACE_BLOCKS.values():
        out += list(_run(block, 15)) + list(landing)
    return tuple(out)


# (label, ids, evidence). Every group names HOW it is known (ROUTE / CONST /
# DATA plus the requesting functions); a reachability scan fails when a
# reachable constant id is missing here.
FIRST_LEVEL_GROUPS = (
    ("surface footsteps and landings", _surface_ids(),
     "DATA: the blocks above; ROUTE: which beats played which surface"),
    ("example one-shot", (0x0001,),
     "CONST: the function that passes the id as a constant argument"),
)


def first_level_ids() -> tuple[int, ...]:
    """Every census id once, in group order (the exporter's order)."""
    out: list[int] = []
    for _name, ids, _evidence in FIRST_LEVEL_GROUPS:
        out += [i for i in ids if i not in out]
    return tuple(out)


def load_soundmap() -> dict:
    with open(SOUNDMAP) as f:
        return json.load(f)


def sound_key(sid: int) -> str:
    """soundmap `sounds` key format: uppercase, >= 3 hex digits."""
    return f"0x{sid:03X}"


def resolve(sm: dict, sid: int, area: str):
    """id -> (wav_rel, spu_pitch, label, n_events, how) or None."""
    entry = sm["sounds"].get(sound_key(sid))
    if entry is None:
        return None
    label = entry.get("label", "")
    if "events" in entry:                       # global (fixed) id
        ev = entry["events"]
        return ev[0]["wav"], ev[0]["pitch"], label, len(ev), "global"
    # area-tabled / region-dependent: prefer an exact area listing
    for var in entry.get("variants", []):
        if area in var.get("areas", []):
            ev = var["events"]
            return (ev[0]["wav"], ev[0]["pitch"], label, len(ev),
                    f"area {area} ({var['regions'][0]})")
    # fall back to the area's best-coverage region bank
    region = sm["area_scene_map"].get(area, {}).get("region")
    if region:
        for var in entry.get("variants", []):
            if region in var.get("regions", []):
                ev = var["events"]
                return (ev[0]["wav"], ev[0]["pitch"], label, len(ev),
                        f"region {region} (area-map fallback)")
    return None


def elf_read(vaddr: int, n: int) -> bytes:
    """`n` bytes at `vaddr` from the user's local boot ELF."""
    data = BOOT_ELF.read_bytes()
    e_phoff, = struct.unpack_from("<I", data, 0x1C)
    e_phnum, = struct.unpack_from("<H", data, 0x2C)
    for i in range(e_phnum):
        (p_type, p_offset, p_vaddr, _pa, p_filesz, _ms, _fl,
         _al) = struct.unpack_from("<8I", data, e_phoff + i * 32)
        if p_type == 1 and p_vaddr <= vaddr and \
                vaddr + n <= p_vaddr + p_filesz:
            off = vaddr - p_vaddr + p_offset
            return data[off:off + n]
    raise RuntimeError(f"vaddr {vaddr:#x} not covered by any LOAD segment")


def read_door_pairs() -> list[tuple[int, int]]:
    """D_0024DB80 [front, back] pairs from the user's local boot ELF."""
    hw = struct.unpack(f"<{DOOR_PAIR_COUNT * 2}H",
                       elf_read(DOOR_PAIR_VADDR, DOOR_PAIR_COUNT * 4))
    return [(hw[2 * k], hw[2 * k + 1]) for k in range(DOOR_PAIR_COUNT)]


def locked_vo_decode(link: int):
    """func_001BBAE0's locked-door VO resolution for one door LINK
    halfword: (selector, line, duration, voice_cue) — voice_cue is -1
    when the radio line is text-only (every shipped locked-door line;
    see the LOCKED-DOOR \"VO\" block above), or None when the selector
    is out of the 6-case jump-table range (no VO at all)."""
    sel = link & 0x3F
    if sel >= 6:
        return sel, None, None, None
    tgt, = struct.unpack("<I", elf_read(LOCKED_VO_JTBL_VADDR + 4 * sel, 4))
    line = LOCKED_VO_CASE_LINE[tgt]
    table, = struct.unpack("<I", elf_read(GLOBAL_MSG_PTR_VADDR, 4))
    dur, cue = struct.unpack("<Hh", elf_read(table + 8 * line, 4))
    return sel, line, dur, cue


def locked_door_census():
    """Comment lines (+ any lockedvo registry ids) for every lock-gated
    door of the exported scenes: the lock-gate decode + the VO verdict."""
    sys.path.insert(0, str(ROOT / "tools"))
    import placements  # noqa: E402

    notes, vo_ids = [], []
    for label, overlay, vaddr in LOCKED_DOOR_TABLES:
        table = placements.parse_table(
            (ROOT / "extract" / "OVERLAY" / overlay).read_bytes(), vaddr)
        for e in table:
            if (e.spawn_class & 0xFF) != 0x85:
                continue
            gated = ((e.behavior == FN_DOOR_HINGED and e.model == 0x15) or
                     (e.behavior == FN_DOOR_SLIDER and
                      e.flags2 in SLIDER_LOCK_FLAGS2))
            if not gated:
                continue
            sel, line, dur, cue = locked_vo_decode(e.link)
            head = (f"LOCKED door {label}: model {e.model:#04x} id "
                    f"{e.flags2 & 0x7F} link {e.link:#06x} -> VO selector "
                    f"{sel}")
            if line is None:
                notes.append(f"{head} -> out of jtbl range, NO VO")
            elif cue == -1:
                notes.append(f"{head} -> radio line {line} ({dur} frames), "
                             f"voice cue -1 = TEXT-ONLY radio message; no "
                             f"audio id -> no lockedvo scene.txt line")
            else:
                notes.append(f"{head} -> radio line {line} ({dur} frames), "
                             f"VOICE cue {cue} — scene.txt line: lockedvo "
                             f"0x{cue:03X}")
                vo_ids.append(cue)
    return notes, vo_ids


def office_door_pairs(scene: dict):
    """Door placements' link bytes -> their D_0024DB80 pairs.

    Returns (pair_ids_in_order, per_door_info, doorsfx_pair)."""
    sys.path.insert(0, str(ROOT / "tools"))
    import placements  # noqa: E402  (repo tool, same conventions)

    overlay = ROOT / "extract" / "OVERLAY" / scene["overlay"]
    table = placements.parse_table(overlay.read_bytes(),
                                   scene["table_vaddr"])
    pairs = read_door_pairs()
    door_ids: list[int] = []
    info: list[str] = []
    selectors: list[int] = []
    for e in table:
        # class-5 door actors (behavior func_001BC350) with a live link
        if (e.spawn_class & 0xFF) != 0x85 or e.link == 0xFFFF:
            continue
        sel = (e.link >> 8) & 0xFF
        front, back = pairs[sel]
        selectors.append(sel)
        info.append(f"door uid {e.uid_byte:#04x} link {e.link:#06x} -> "
                    f"selector {sel} -> pair [front 0x{front:03X}, "
                    f"back 0x{back:03X}]")
        for sid in (front, back):
            if sid and sid not in door_ids:
                door_ids.append(sid)
    if not door_ids:
        raise RuntimeError("no door placements with links found")
    if len(set(selectors)) > 1:
        info.append("WARNING: doors use DIFFERENT sound-set selectors; "
                    "the port's single global doorsfx line carries only "
                    "the first pair")
    doorsfx = pairs[selectors[0]]
    return door_ids, info, doorsfx


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("ids", nargs="*",
                    help="sound ids (hex like 0x162, or decimal)")
    ap.add_argument("--scene", choices=sorted(SCENES),
                    help="scene preset: its id set, area, and the "
                         "door-pair computation")
    ap.add_argument("--area", default=None,
                    help="area key A.S for area-tabled ids "
                         "(default: the scene preset's, e.g. 2.1)")
    ap.add_argument("-o", "--out", default=None,
                    help="write the registry here (default: stdout)")
    ap.add_argument("--merge", default=None, metavar="REGISTRY",
                    help="append this scene's ids to an EXISTING shared "
                         "registry, preserving its current ids (used to "
                         "fold a second area's bank into the port's single "
                         "assets/sfx/sfx.txt without dropping the first). "
                         "An id already present is left untouched.")
    args = ap.parse_args(argv)

    ids = [int(t, 16) if t.lower().startswith("0x") else int(t)
           for t in args.ids]
    door_info: list[str] = []
    doorsfx = None
    area = args.area

    if args.scene:
        scene = SCENES[args.scene]
        area = area or scene["area"]
        ids = scene["ids"] + [i for i in ids if i not in scene["ids"]]
        door_ids, door_info, doorsfx = office_door_pairs(scene)
        ids += [i for i in door_ids if i not in ids]
        # The locked-door VO census is keyed to the m15 security doors of
        # the office/drawbridge scenes (LOCKED_DOOR_TABLES); only run it
        # for the office preset — AREA-11's opening has no lock-gated door.
        if args.scene == "office":
            vo_notes, vo_ids = locked_door_census()
            door_info += vo_notes
            ids += [i for i in vo_ids if i not in ids]
    if not ids:
        ap.error("no ids (pass ids and/or --scene)")
    if not area:
        ap.error("--area required for area-tabled ids (or use --scene)")

    sm = load_soundmap()
    wav_root = SOUNDMAP.parent

    # MERGE: keep every id already in the target registry (e.g. the office
    # bank) and only add the ones this scene introduces. The shared
    # assets/sfx/sfx.txt is a flat id->wav map, so two areas' banks
    # coexist as long as their ids do not collide; em_sfx looks up by id.
    merge_existing: list[str] = []
    have: set[int] = set()
    if args.merge:
        import re as _re
        for ln in Path(args.merge).read_text().splitlines():
            merge_existing.append(ln)
            m = _re.match(r"\s*0x([0-9A-Fa-f]+)\b", ln)
            if m:
                have.add(int(m.group(1), 16))
        # drop ids the target already carries: faithful no-op for those
        ids = [i for i in ids if i not in have]

    lines = [f"# sfx.txt — generated by tools/gen_sfx_registry.py "
             f"(scene {args.scene or '-'}, area {area})",
             "# <id-hex> <wav-path>; WAVs are this user's own local "
             "decodes (extract/audio_decoded/)."]
    if args.merge:
        lines = [f"# === appended by gen_sfx_registry.py --scene "
                 f"{args.scene or '-'} --area {area} "
                 f"--merge (AREA-11 bank folded into the shared "
                 f"registry; {len(have)} pre-existing id(s) kept) ==="]
    for note in door_info:
        lines.append(f"# {note}")
    if doorsfx:
        lines.append(f"# scene.txt line for the port's em_door: "
                     f"doorsfx 0x{doorsfx[0]:03X} 0x{doorsfx[1]:03X}")

    missing = 0
    for sid in ids:
        r = resolve(sm, sid, area)
        if r is None:
            lines.append(f"# 0x{sid:03X} UNRESOLVED for area {area}")
            print(f"UNRESOLVED: 0x{sid:03X} (area {area})",
                  file=sys.stderr)
            missing += 1
            continue
        wav_rel, pitch, label, n_ev, how = r
        wav = (wav_root / wav_rel).resolve()
        if not wav.is_file():
            lines.append(f"# 0x{sid:03X} WAV MISSING: {wav}")
            print(f"WAV MISSING: 0x{sid:03X} -> {wav}", file=sys.stderr)
            missing += 1
            continue
        lines.append(f"# 0x{sid:03X} {label or '(unlabeled)'} — "
                     f"SPU pitch {pitch}, {n_ev} event(s), {how}")
        lines.append(f"0x{sid:03X} {wav}")

    added = sum(1 for ln in lines if _re_id_line(ln))
    if args.merge:
        # the kept existing registry first, then the freshly-resolved block
        out_lines = list(merge_existing)
        if out_lines and out_lines[-1].strip() != "":
            out_lines.append("")
        out_lines += lines
        lines = out_lines

    text = "\n".join(lines) + "\n"
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text)
        scope = (f"{added} new id(s) appended, {len(have)} kept"
                 if args.merge else f"{len(ids)} id(s)")
        print(f"wrote {args.out} ({scope}, {missing} unresolved)",
              file=sys.stderr)
    else:
        sys.stdout.write(text)
    return 1 if missing else 0


def _re_id_line(ln: str) -> bool:
    import re
    return re.match(r"\s*0x[0-9A-Fa-f]+\s", ln) is not None


if __name__ == "__main__":
    raise SystemExit(main())
