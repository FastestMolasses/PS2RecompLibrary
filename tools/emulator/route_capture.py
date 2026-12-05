#!/usr/bin/env python3
"""route_capture.py - drive the ORIGINAL game one main-loop tick per step and record a row per tick.

Origin: <decomp>/tools/route_capture.py @ edcd99d9
Status: reference
Fork:   the fork is reached only through pcsx2_session.py, which was adapted to the general
        fork's client 23474dc19 (version 0.8.0).  Here: a start that finds the emulator gone
        is retried with a new launch, a busy one is not (it ends the run with the session
        closed), and neither is read as a game condition; a profile for another game is a
        configuration error and is not retried.  Not run against an emulator
Adapt: replace every address and offset (PLAYER, SPANS, the decoders, in_control, the action
       codes, the Use points) with your game's; keep the Sampler / Route / run_beat method.

Stripped reference copy: the framework is here verbatim, the game route is not. It was not
run after stripping (py_compile and a name check only), and it needs `pcsx2_session.py`,
`fork_states.py` and `parse_pcsx2_state.py` beside it (the emulator session wrapper, the
save-state manifest, the offline save-state reader). ROOT and the sibling import path were
adjusted to the library layout tools/emulator/ (marked).

What it does (the method):
  - A session (pcsx2_session.ForkSession, hidden emulator) is stopped at the game's main-loop
    top. `Route.step()` runs exactly one main-loop iteration ("tick"), then reads a row.
  - A row is one request to the emulator for a list of (name, address, length) SPANS: the
    main-loop counter first and last (read twice: a row is kept only when both agree), the
    player record, camera, fade and message machines, the UI object, story flags, inventory,
    the area bytes, the frame/field phase, and a few "owner" actor records per area.
  - Pad input is set, not typed: `set_pad(buttons, lx, ly)` is logged with the tick it was set
    on; `press(name, frames)` holds a button for N ticks; `until(pred, limit)` steps until a
    predicate over the newest row holds and raises TimeoutError past the tick limit.
  - Movement is closed loop: `stick_toward(x, z)` aims the left stick at a world point from the
    live position and the live camera forward vector every tick; `goto` / `walk_path` repeat it
    to a tolerance and detect "stuck" from the last 30..45 positions.
  - A beat is a function `fn(r) -> meta` that plays one small stretch (walk to a Use point,
    face, press, wait for the script, wait for control). `run_beat` opens the session from the
    beat's source state, runs the beat, writes trace.json (meta, inputs, teleports, every row)
    and a save state, and checks that the save state resumes; if it does not, it records the
    beat again with more idle ticks before the snapshot.
  - `events(doc)` prints a compact change log of a trace (only the fields that changed).

Usage (as in the source project; the stripped registry has four example beats):
    python tools/emulator/route_capture.py run --beats all      # the BEATS list, in order
    python tools/emulator/route_capture.py run --beats 01,02    # some beats (each from its source)
    python tools/emulator/route_capture.py events --beats 03    # change log of a trace
    python tools/emulator/route_capture.py probe --frames 60    # ms per tick from a slot
    python tools/emulator/route_capture.py verify               # do the beat snapshots resume?

What was removed (source: 12,898 lines, 566 functions, 18 classes):
  - about 280 beat functions with their coordinates, 95 beat registries / side-beat sets and 28
    group selectors (first level, 17 later level groups, and the capture groups for aiming,
    damage and death, optional branches, the options screen, the level exit): four first-level
    beats stay as labelled examples, plus a keypad driver, a running jump and a counter pin;
  - 48 waypoint lists and most of the 24 owner-node tables (one or two entries kept each);
  - the per-group samplers and decoders that the kept code does not need (aim, exit, damage,
    branch, options: whole-pool and pad-block samplers), and their event keys;
  - the command line's 28 opt-in group runs; `_legacy_beat_dir`, `events` and the command line
    are trimmed to the kept registry, and each says so.
Kept beyond the core, because fork_states.py and load_wait_probe.py beside this file use it: the
"phase lock" that re-records an older emulator's captures on the debugging fork tick for tick
(lead-in and tail replay, the slot phase rules, the per-row phase report, the set manifests).
It is specific to moving a capture set from one emulator build to another; skip it otherwise.
Everything written by this tool is derived from the user's own disc and belongs in an ignored
build tree. No original code or data is embedded here; it names addresses only.
"""
from __future__ import annotations

import argparse
import json
import math
import shutil
import struct
import sys
import time
from pathlib import Path

# [reference copy: paths adjusted to the library layout tools/emulator/.  The source file sat in
# tools/: ROOT = parents[1], and it inserted ROOT / "tools" for the sibling imports.]
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pcsx2_session import (OriginalSession, ForkSession, PAD, SSTATES, FORK_STATES, fork_state,  # noqa: E402
                           DEFAULT_BACKEND, FRAME_INDEX)


# ---------------------------------------------------------------------------
# Extermination example addresses - replace for your game.
# Everything below that is a number is this one game's RAM layout (SCUS-97112): PLAYER and the
# offsets the decoders read, the SPANS table, the owner-node tables, the per-area span tables,
# the action codes (m1F0 values), the UI bytes. A new game needs its own: the player record
# (position, yaw, action state, health), the main-loop counter, the area / room bytes, the
# script-running selector, the UI / menu object, fade and load flags, the camera forward
# vector, and the actor pool (record size, behaviour pointer, position, hit points).
# ---------------------------------------------------------------------------


SERIAL = "SCUS-97112 (0AE679AF)"
OUT = ROOT / "build/s87/route"
PLAYER = 0x8102B0

# Owner nodes (AREA11 placement records, list order; see the port's
# docs/ORIGINAL_FRAME_ORDER.md section 4).  Stable across every state
# captured from the same New Game load.
OWNERS = {
    "battery_g0_0": 0x7A5640,   # deferred g0.0, 00219550, item type 0x1B
    "panel_r18": 0x7AA590,      # 00159210
    "elevator_r19": 0x7AA880,   # overlay 0x827B10
    # [reference copy: 11 more owner nodes removed (crates, the NPC, the truck, doors, managers)]
}

# (name, address, byte length) read once per frame in ONE Pine request.
SPANS = [
    ("counter", 0x70003B64, 4),
    ("spad", 0x70003B8C, 8),            # 3B8C..3B93
    ("player", PLAYER, 0x300),
    ("cam", 0x8101E0, 0x30),            # +4 top/cinematic byte, +10 eye, +20 target
    ("cam_actual", 0x8105D0, 0x40),     # actual eye/target, up, forward
    ("req", 0x8106B0, 0x10),            # D_008106B0..BF
    ("fade", 0x28A9A0, 0x10),           # transition/fade machine
    ("screen", 0x28A8D0, 0x20),         # 001AEBE0 screen-fade/letterbox block
    ("msg", 0x2821B0, 0x10),            # message machine mode/active/token
    ("ui", 0x810130, 0x10),             # status UI object
    ("prog", 0x810840, 0x10),           # 0x81084C area power bits
    ("story", 0x810790, 0x4),           # D_00810790..93 (792 truck, 793 Roger alternate)
    ("d2", 0x8107D8, 0x40),             # 8107D8 Roger progress .. 810813 Roger auxiliary
    ("inv", 0x810C64, 0x20),            # item counts (0x810C7F = battery 0x1B)
    ("charge", 0x810CB0, 0x8),          # 0x810CB2 charge (half units), CB7 max
    ("area", 0x810700, 0x4),
    ("phase", FRAME_INDEX, 0x14),       # D_00810E80 frame index, +8 field D_00810E88, +0x10 game vsync
    ("counter2", 0x70003B64, 4),
]
for _name, _base in OWNERS.items():
    SPANS += [(_name + ":h", _base, 0x10), (_name + ":p", _base + 0xB0, 0x10),
              (_name + ":s", _base + 0x1F0, 0x10), (_name + ":t", _base + 0x2DC, 0x14)]


class Sampler:
    def __init__(self, session: OriginalSession):
        self.s = session
        self.body = b"".join(struct.pack("<BI", 2, a + i)
                             for _n, a, n in SPANS for i in range(0, n, 4))

    def raw(self) -> dict[str, bytes]:
        for _ in range(5):
            data = self.s.pine.request(self.body)
            out, off = {}, 0
            for name, _a, n in SPANS:
                out[name] = data[off:off + n]
                off += n
            if out["counter"] == out["counter2"]:
                return out
        raise RuntimeError("inconsistent sample")


def f32(b: bytes, o: int) -> float:
    return struct.unpack_from("<f", b, o)[0]


def vec(b: bytes, o: int, n: int = 3) -> list[float]:
    return [round(v, 5) for v in struct.unpack_from(f"<{n}f", b, o)]


def decode(r: dict[str, bytes], owners=None) -> dict:
    """One trace row.  `owners` (name -> node) defaults to the AREA11 OWNERS;
    the AREA01 beats pass their own table (A01_OWNERS)."""
    owners = OWNERS if owners is None else owners
    p = r["player"]
    row = {
        "counter": struct.unpack("<I", r["counter"])[0],
        "pos": vec(p, 0xA0), "hip": vec(p, 0xB0), "yaw": round(f32(p, 0xC4), 5),
        "p5": p[5], "m1F0": p[0x1F0], "m1F1": p[0x1F1], "req1F2": struct.unpack_from("<h", p, 0x1F2)[0],
        "b2F3": p[0x2F3], "clip": struct.unpack_from("<h", p, 0x20C)[0],
        "clock": round(f32(p, 0x3C), 3), "ground": hex(struct.unpack_from("<I", p, 0x214)[0]),
        "spad": r["spad"].hex(),      # 3B8C..3B93; [1]=3B8D selector, [5]=3B91, [6]=3B92
        "cam_mode": r["cam"][4:8].hex(), "cam_eye": vec(r["cam"], 0x10), "cam_tgt": vec(r["cam"], 0x20),
        "eye": vec(r["cam_actual"], 0), "tgt": vec(r["cam_actual"], 0x10),
        "fwd": vec(r["cam_actual"], 0x30),
        "req": r["req"][:10].hex(), "fade": r["fade"].hex(), "screen": r["screen"].hex(),
        "msg": r["msg"].hex(), "ui": r["ui"][:8].hex(),
        "power": r["prog"][0xC], "story792": r["story"][2], "story790": r["story"].hex(),
        "d2": r["d2"].hex(),
        "battery_item": r["inv"][0x1B], "charge": struct.unpack_from("<H", r["charge"], 2)[0],
        "area": r["area"][:2].hex(),
        # the frame and field phase (docs/PCSX2_FORK_GS_DIFF.md 5): the drawing buffer and
        # the half-line offset this tick's field gets; "vs" is the game's vsync counter
        "fi": r["phase"][0], "fld": r["phase"][8], "vs": struct.unpack_from("<I", r["phase"], 0x10)[0],
    }
    for name in owners:
        h, pos, s, t = (r[name + k] for k in (":h", ":p", ":s", ":t"))
        row[name] = {"h": h.hex(), "pos": vec(pos, 0), "s1F0": s.hex(), "t2DC": t.hex()}
    return row


class Route:
    """One beat at a time: step frames with pad input and record every frame."""

    def __init__(self, session: OriginalSession):
        self.s = session
        self.sampler = Sampler(session)
        self.rows: list[dict] = []
        self.inputs: list[dict] = []
        self.teleports: list[dict] = []
        self.pad_state = (0, 0x7F, 0x7F)
        self.frame_index = 0
        # v2.6.3 input corrections of this beat (V263_PAD_CORRECTIONS; run_beat sets
        # them in fork phase mode).  None: every input goes to the emulator as set.
        self.pad_fix: list[dict] | None = None
        self._pad_sent: tuple[int, int, int] | None = None

    # -- state ------------------------------------------------------------
    def now(self) -> dict:
        return decode(self.sampler.raw())

    def begin(self) -> None:
        self.rows, self.inputs, self.teleports = [], [], []
        self.frame_index = 0
        self.rows.append(dict(self.now(), f=0))

    def set_pad(self, buttons: int = 0, lx: int = 0x7F, ly: int = 0x7F) -> None:
        state = (buttons, lx, ly)
        if state != self.pad_state:
            if self.pad_fix is None:
                # send first: a send that fails (TransportError) leaves the recorded pad as it was
                self.s.pad(buttons, lx=lx, ly=ly)
                self.pad_state = state
                self.inputs.append({"f": self.frame_index, "buttons": buttons, "lx": lx, "ly": ly})
            else:
                self.pad_state = state
                self.inputs.append({"f": self.frame_index, "buttons": buttons, "lx": lx, "ly": ly})
                self._send_corrected_pad()

    def _send_corrected_pad(self) -> None:
        """Send the pad the v2.6.3 game read on this frame (V263_PAD_CORRECTIONS):
        the policy's inputs are recorded as set; only what reaches the emulator
        changes.  'drop': neutral for the window; 'late': the input set at frame
        f is held back for the window (the state before it stays, or the
        session's own pad when it is the beat's first input)."""
        f = self.frame_index
        eff: tuple[int, int, int] | None = self.pad_state if self.inputs else None
        for c in self.pad_fix or []:
            if not c["f"] <= f < c["f"] + c["frames"]:
                continue
            if c["kind"] == "drop":
                eff = NEUTRAL_PAD
                c["applied"] = True
            elif c["kind"] == "late":
                at = [i for i, x in enumerate(self.inputs) if x["f"] == c["f"]]
                if not at:
                    continue                    # the policy set nothing at f: nothing to delay
                if any(x["f"] > c["f"] for x in self.inputs):
                    c["newer_input_in_window"] = True       # the newer input goes through
                    continue
                j = at[0]
                prev = self.inputs[j - 1] if j else None
                eff = (prev["buttons"], prev["lx"], prev["ly"]) if prev else None
                c["applied"] = True
        if eff is not None and eff != self._pad_sent:
            self.s.pad(eff[0], lx=eff[1], ly=eff[2])
            self._pad_sent = eff

    def step(self, n: int = 1) -> dict:
        row = None
        for _ in range(n):
            if self.pad_fix is not None:
                self._send_corrected_pad()
            self.s.step(1)
            self.frame_index += 1
            row = dict(self.now(), f=self.frame_index)
            self.rows.append(row)
        return row

    def teleport(self, x: float, y: float, z: float, reason: str) -> None:
        before = self.s.read(0x810350, 32).hex()
        value = struct.pack("<4f", x, y, z, 1.0)
        self.s.write(0x810350, value)
        self.s.write(0x810360, value)
        self.teleports.append({"f": self.frame_index, "position": [x, y, z],
                               "before": before, "reason": reason})

    # -- input helpers -------------------------------------------------------
    def press(self, name: str, frames: int = 2, after: int = 0) -> None:
        self.set_pad(PAD[name])
        self.step(frames)
        self.set_pad(0)
        if after:
            self.step(after)

    def idle(self, frames: int) -> dict:
        self.set_pad(0)
        return self.step(frames)

    def until(self, pred, limit: int, buttons: int = 0, lx: int = 0x7F, ly: int = 0x7F) -> dict:
        self.set_pad(buttons, lx, ly)
        row = self.rows[-1]
        for _ in range(limit):
            if pred(row):
                return row
            row = self.step(1)
        if pred(row):
            return row
        raise TimeoutError(f"condition not reached in {limit} frames; last {summary(row)}")

    def stick_toward(self, x: float, z: float, magnitude: float = 1.0) -> float:
        """Point the left stick at world (x, z) relative to the current camera.
        Stick up follows the camera forward (x, z) (docs/FIRST_CONTROL.md)."""
        row = self.rows[-1]
        px, _py, pz = row["pos"]
        fx, _fy, fz = row["fwd"]
        dx, dz = x - px, z - pz
        dist = math.hypot(dx, dz)
        norm = math.hypot(fx, fz) or 1.0
        fx, fz = fx / norm, fz / norm
        up = (dx * fx + dz * fz) / (dist or 1.0)
        right = (dx * RIGHT_SIGN * fz - dz * RIGHT_SIGN * fx) / (dist or 1.0)
        lx = int(round(0x80 + 0x7F * magnitude * right))
        ly = int(round(0x80 - 0x7F * magnitude * up))
        self.set_pad(0, max(0, min(255, lx)), max(0, min(255, ly)))
        return dist

    def goto(self, x: float, z: float, tol: float = 1.0, limit: int = 900,
             magnitude: float = 1.0, stop: bool = True, stuck_ok: bool = False) -> dict:
        history: list[tuple[float, float]] = []
        for _ in range(limit):
            if self.stick_toward(x, z, magnitude) <= tol:
                break
            self.step(1)
            px, _py, pz = self.rows[-1]["pos"]
            history.append((px, pz))
            if len(history) > 30 and math.hypot(px - history[-30][0], pz - history[-30][1]) < 0.05:
                if stuck_ok:
                    break
                raise TimeoutError(f"goto({x},{z}) stuck; last {summary(self.rows[-1])}")
        else:
            raise TimeoutError(f"goto({x},{z}) not reached; last {summary(self.rows[-1])}")
        if stop:
            self.set_pad(0)
        return self.rows[-1]

    # -- output --------------------------------------------------------------
    def save(self, name: str, meta: dict, snapshot: bool = True) -> Path:
        out = beat_dir(name)
        out.mkdir(parents=True, exist_ok=True)
        self.set_pad(0)
        info = self.s.snapshot(out) if snapshot else None
        doc = dict(meta, beat=name, frames=self.frame_index,
                   first_counter=self.rows[0]["counter"], last_counter=self.rows[-1]["counter"],
                   inputs=self.inputs, teleports=self.teleports, snapshot=info, rows=self.rows)
        (out / "trace.json").write_text(json.dumps(doc, separators=(",", ":")) + "\n")
        return out


# Stick-right world direction relative to the camera forward (fx, fz):
# right = RIGHT_SIGN * (fz, -fx).  A measured value: the `calibrate` routine this
# comment used to point at was never committed (no such function exists here), so
# re-measure on the original (hold the stick right, read the position change against
# the camera forward) before changing the sign.
RIGHT_SIGN = -1.0


def summary(row: dict) -> str:
    return (f"c={row['counter']} pos={row['pos']} yaw={row['yaw']} m={row['m1F0']}/{row['m1F1']} "
            f"clip={row['clip']} spad={row['spad']} ui={row['ui']} req={row['req']}")


# Fork mode (the command line's default since 2026-10-09; `--emulator legacy`
# keeps the v2.6.3 app until it is retired; from Python: use_fork() /
# use_legacy()).  Every session is then a pcsx2_session.ForkSession on the
# agent-debug fork, a 2-digit source slot resolves through
# build/startup-reference/fork-states/manifest.json (fork_state), and beat
# folders never mix with the v2.6.3 captures in build/<path>:
#   generation "phase" (the command line's default): the phase-locked chain.
#       Sources are the phase/... states, each beat first runs the v2.6.3
#       capture's lead-in (the frames its legacy session ran between the load
#       and row 0, the pad as the session left it) and its tail, so every row
#       lands on the same game tick, frame index and field as the v2.6.3 row.
#       Beat folders go
#       to build/fork_refs/<path>, each set gets a manifest.json there, and
#       each beat's state is hard-linked into fork-states/phase/beats/<path>
#       and registered in the fork-states manifest (fork_states.py manifest).
#   generation "base": the first regeneration (decomp 640fac0), beat folders
#       in fork-states/beats/<path>, no lead-in (use_fork("base"); only
#       fork_states.py's manifest and diagnostics use it).
# The module default follows pcsx2_session.DEFAULT_BACKEND: the fork with the
# phase generation (the canonical chain build/fork_refs/s87/route), as on the
# command line.  The v2.6.3 app is used only when chosen explicitly
# (use_legacy(), `--emulator legacy` or EXTERMINATION_PCSX2=legacy).
FORK = DEFAULT_BACKEND == "fork"
GENERATION = "phase"
PHASE_LOCK = True                 # phase generation: replay the v2.6.3 lead-in and tail
FORK_REFS = ROOT / "build/fork_refs"
FORK_PHASE_BEATS = FORK_STATES / "phase/beats"


def use_fork(generation: str = "phase", phase_lock: bool = True) -> None:
    global FORK, GENERATION, PHASE_LOCK
    FORK, GENERATION, PHASE_LOCK = True, generation, phase_lock


def use_legacy() -> None:
    global FORK
    FORK = False


def add_emulator_args(ap: argparse.ArgumentParser) -> None:
    """--emulator / --generation / --no-phase-lock, shared by the capture tools."""
    ap.add_argument("--emulator", choices=["fork", "legacy"], default=DEFAULT_BACKEND,
                    help="fork (default; env EXTERMINATION_PCSX2) = the agent-debug fork with the "
                         "fork-states manifest's states; legacy = the v2.6.3 app (until it is retired)")
    ap.add_argument("--generation", choices=["phase", "base"], default="phase",
                    help="fork: phase (default) = the phase-locked states, outputs in build/fork_refs/ "
                         "with a manifest per set; base = the first regeneration (fork-states/beats/)")
    ap.add_argument("--no-phase-lock", action="store_true",
                    help="fork, phase generation: start on the saved frame instead of replaying the "
                         "v2.6.3 capture's lead-in and tail")
    ap.add_argument("--phase-correction", action="store_true",
                    help="fork, phase generation: step one more frame when row 0's frame index and field "
                         "both differ from the v2.6.3 row (off by default: after a load of odd extra "
                         "length the phase flips with the game tick unchanged)")
    ap.add_argument("--no-pad-corrections", action="store_true",
                    help="fork, phase generation: do not apply V263_PAD_CORRECTIONS (the v2.6.3 "
                         "recordings' dropped or late pad reads)")
    ap.add_argument("--fork-mtvu", choices=["off", "on", "ini"], default="off",
                    help="fork: VU1 on its own thread.  off (default) = VU1 on the EE thread: GS memory "
                         "at a loop top is then the same in every run (with it on, two runs with "
                         "identical EE state differed in GS memory; EE state is the same either way)")


def apply_emulator_args(a) -> None:
    import pcsx2_session
    global PAD_CORRECTIONS, PHASE_CORRECTION
    if a.emulator == "fork":
        use_fork(a.generation, not a.no_phase_lock)
        PAD_CORRECTIONS = not getattr(a, "no_pad_corrections", False)
        PHASE_CORRECTION = bool(getattr(a, "phase_correction", False))
        mt = getattr(a, "fork_mtvu", "off")
        pcsx2_session.FORK_MTVU = None if mt == "ini" else (mt == "on")
    else:
        use_legacy()


def resumable(state: Path) -> Path:
    """pcsx2_session.snapshot() derives the slot file name from the source
    state's name, so a beat's state.p2s is resumed through a correctly named
    copy next to it (never inside the sstates directory).  Fork snapshots are
    saved by path, so fork mode resumes the state itself."""
    if FORK or state.name.startswith(SERIAL):
        return state
    folder = OUT / "_resume" / state.parent.name
    folder.mkdir(parents=True, exist_ok=True)
    copy = folder / f"{SERIAL}.resume.p2s"
    shutil.copyfile(state, copy)
    return copy


def pcsx2_session_lane() -> int | None:
    """The parallel lane this process runs in (tools/route_lanes.py), or None."""
    import pcsx2_session
    return pcsx2_session.FORK_LANE


def wait_for_free_emulator(timeout: float = 600.0) -> None:
    """The Pine socket and DebugServer port are global: never start a second
    emulator while another session (any lane) is running one."""
    import subprocess
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        # Anchored to the start of the command line: a shell whose command
        # text merely mentions the emulator path (another lane waiting for the
        # lock, a pgrep in a script) is not an emulator.
        if subprocess.run(["pgrep", "-f", "^[^ ]*PCSX2.app/Contents/MacOS/PCSX2"],
                          capture_output=True).returncode != 0:
            return
        time.sleep(2)
    raise RuntimeError("another PCSX2 session is still running")


class RouteSession(ForkSession):
    """The session the capture tools subclass, on either emulator (FORK).

    Legacy (v2.6.3): pcsx2_session.OriginalSession with a longer
    frame-boundary timeout.  Right after -statefile some states take longer
    than the default 5 s to reach the main-loop top the first time (observed
    on several beat snapshots); the per-frame timeout is only a fault
    detector.

    Fork: pcsx2_session.ForkSession.  The tools' own subclasses (route_census,
    c7cap_*, load_wait_probe, sfx_request_probe, gs_conformance) keep their
    v1 stepping loops (resume, poll status, service their breakpoints): on
    the fork, self.debug is pcsx2_session.ForkV1Debug, which turns resume into
    a run to the next loop top (stopping earlier at their v1 breakpoints) and
    answers status from the fork's state.

    The class derives from ForkSession so one subclass serves both; the
    emulator is chosen when the instance is made (route_capture.FORK)."""

    boundary_timeout = 30.0     # beat 15 raises it: Roger's departure plays an FMV inside one frame

    def __init__(self, state, log_dir=None, **kw):
        self._fork = FORK
        if self._fork:
            ForkSession.__init__(self, state, log_dir=log_dir, **kw)
        else:
            OriginalSession.__init__(self, state, log_dir=log_dir, **kw)

    def _start(self):
        return ForkSession._start(self) if self._fork else OriginalSession._start(self)

    def _paused(self) -> bool:
        return ForkSession._paused(self) if self._fork else OriginalSession._paused(self)

    def write(self, address: int, data: bytes) -> None:
        return ForkSession.write(self, address, data) if self._fork else OriginalSession.write(self, address, data)

    def snapshot(self, out_dir, slot=None) -> dict:
        return (ForkSession.snapshot(self, out_dir, slot) if self._fork
                else OriginalSession.snapshot(self, out_dir, slot))

    def close(self) -> None:
        return ForkSession.close(self) if self._fork else OriginalSession.close(self)

    def _resume_to_boundary(self, timeout: float | None = None) -> None:
        if self._fork:
            ForkSession._resume_to_boundary(self, timeout)
        else:
            OriginalSession._resume_to_boundary(self, timeout=timeout or self.boundary_timeout)


# Extra ForkSession keywords for every session a run opens (e.g. the memory-card folder of a
# constructed start: record_level_routes.py --card).  Empty by default.
SESSION_KW: dict = {}


class RetrySession:
    """Context manager: start the hidden emulator, retrying start-up races
    (DebugServer not yet listening, first boundary missed)."""

    def __init__(self, state: Path, log_dir: Path | None = None, attempts: int = 6):
        self.state, self.log_dir, self.attempts = state, log_dir or OUT / "logs", attempts
        self.session: OriginalSession | None = None

    def __enter__(self) -> OriginalSession:
        for attempt in range(self.attempts):
            if not (FORK and pcsx2_session_lane() is not None):   # a route_lanes.py lane: the parent's
                wait_for_free_emulator(3600.0 if FORK else 600.0)  # other lanes are running emulators
            session = RouteSession(self.state, log_dir=self.log_dir, **SESSION_KW)
            import pcsx2_session
            try:
                self.session = session.__enter__()
                return self.session
            except pcsx2_session.EmulatorGoneError as exc:
                # the emulator ended during start-up (fork 0.7.0: the client says so, with the cause):
                # that session is over and was closed by __enter__; the next attempt launches a new one.
                # EmulatorBusyError (alive, no reply in time) is NOT retried: it propagates, so a
                # loaded host is seen instead of six emulators being started on top of it.
                print(f"start attempt {attempt + 1}: the emulator is gone: {exc}", flush=True)
                time.sleep(2)
            except (RuntimeError, TimeoutError, OSError, EOFError) as exc:
                print(f"start attempt {attempt + 1} failed: {exc}", flush=True)
                time.sleep(2)
        raise RuntimeError(f"emulator did not start from {self.state}")

    def __exit__(self, *exc) -> None:
        if self.session is not None:
            self.session.close()


def open_session(state: Path, log_dir: Path | None = None, attempts: int = 6) -> RetrySession:
    return RetrySession(state, log_dir, attempts)


def slot_path(slot: str) -> Path:
    """The state a session from user slot `slot` loads.  Fork, phase
    generation: slot_start's state, the v2.6.3 session's first loop top after
    loading the slot (a re-driver of a recorded beat then steps the beat's
    recorded lead-in, which already drops the finishing iteration)."""
    if FORK:
        if GENERATION == "phase":
            return slot_start(slot)[0]
        return fork_state(slot, GENERATION)
    return SSTATES / f"{SERIAL}.{slot}.p2s"


# ---------------------------------------------------------------------------
# Beats.  Each beat starts from its source (a user slot or an earlier beat's
# snapshot), drives the route with pad input and ends idle with control back.


def in_control(row: dict) -> bool:
    """Ordinary gameplay: selector 3B8D == 0, player action mode 0, no status."""
    return row["spad"][2:4] == "00" and row["m1F0"] == 0 and row["ui"][2:4] == "00"


def settle(r: Route, frames: int = 30) -> None:
    r.idle(frames)
    r.until(lambda row: in_control(row) and row["clip"] == 0, 600)


def face(r: Route, yaw: float, tol: float = 0.12, limit: int = 40) -> None:
    """Turn the player toward body yaw `yaw` (X = sin, Z = cos, FIRST_CONTROL.md)
    with a short stick tap; the original turns in place before the walk blend
    ends, so this translates the player very little."""
    for _ in range(limit):
        row = r.rows[-1]
        diff = (yaw - row["yaw"] + math.pi) % (2 * math.pi) - math.pi
        if abs(diff) <= tol:
            break
        px, _py, pz = row["pos"]
        r.stick_toward(px + 100 * math.sin(yaw), pz + 100 * math.cos(yaw), 0.6)
        r.step(1)
    settle(r, 10)


# Extermination example (a Use that the game refuses): the same walk, face and press as below,
# with the item missing; the beat records the refusal script.
def beat_panel_no_battery(r: Route) -> dict:
    # Panel owner r18 at (240,245,232.8), yaw -pi; 001B6F00 aligns the player
    # to about (239.7, y, 223.8) facing +z.  Approach from the south.
    r.goto(239.7, 216.0, tol=1.0)
    r.goto(239.7, 222.0, tol=0.8, magnitude=0.5, stuck_ok=True)
    settle(r, 20)
    r.press("CROSS", 2)
    r.until(lambda row: not in_control(row), 60)
    r.until(in_control, 1500)
    settle(r)
    return {"what": "Cross at the power panel with no battery item (0x810C7F == 0)"}


# Extermination example (walk and interact): walk to a pickup, Use, wait for the item page,
# close it, wait for control.
def beat_battery(r: Route) -> dict:
    # Battery pickup g0.0 (00219550, item 0x1B) at (211.6, 229.9, 227.2).
    r.goto(211.6, 227.2, tol=5.0, stuck_ok=True)
    settle(r, 20)
    r.press("CROSS", 2)
    r.until(lambda row: row["battery_item"] == 1 and row["ui"][2:4] == "03", 600)
    # ITEM page message runs out, then the page browses (ui[4..5] == 05 01).
    r.until(lambda row: row["ui"][8:12] == "0501", 900)
    r.idle(20)
    r.press("TRIANGLE", 2)
    r.until(in_control, 300)
    settle(r)
    return {"what": "Cross at battery pickup g0.0 (take clip, status ITEM auto-open, Triangle exit)"}


# Extermination example (a Use point with a facing gate): approach along the axis the
# object's script aligns the player to, settle, face, press, check the press was taken.
def use_elevator_terminal(r: Route) -> None:
    # Elevator owner r19 (overlay 0x827B10) at (224,230,250.7); its script
    # aligns the player to (222, y, 250) facing yaw -1.3037 (-x).  Approach
    # along -x so the use scan's facing gate passes.
    r.goto(229.0, 250.4, tol=1.0, stuck_ok=True)
    r.goto(223.5, 250.4, tol=0.6, magnitude=0.5, stuck_ok=True)
    settle(r, 20)
    face(r, -1.3037)
    r.press("CROSS", 2)
    r.until(lambda row: not in_control(row), 60)


def beat_elevator_refusal(r: Route) -> dict:
    use_elevator_terminal(r)
    r.until(in_control, 1500)
    settle(r)
    return {"what": "Cross at the elevator terminal with area power bit 0x81084C&0x80 clear (refusal)"}


# Extermination example (a menu prompt): Use opens a status page on a yes/no prompt; the beat
# waits on the UI bytes, moves the cursor, confirms, and waits for the flag the script sets.
def use_panel(r: Route) -> None:
    r.goto(239.7, 216.0, tol=1.0, stuck_ok=True)
    r.goto(239.7, 222.0, tol=0.8, magnitude=0.5, stuck_ok=True)
    settle(r, 20)
    face(r, 0.0)
    r.press("CROSS", 2)
    r.until(lambda row: not in_control(row), 60)


def beat_panel_power(r: Route) -> dict:
    use_panel(r)
    # Script 2477A0 -> 00157F60 posts B0=1/B1=0x82: status BATTERY page, which
    # opens on its "consume 2 units ... Proceed?" prompt with No selected.
    r.until(lambda row: row["ui"][2:4] == "03" and row["ui"][8:10] == "05"
            and row["ui"][10:12] == "04", 900)
    settle_frames = 30
    r.idle(settle_frames)
    r.press("LEFT", 2, after=10)      # cursor to Yes
    r.press("CROSS", 2)
    r.until(lambda row: row["power"] & 0x80, 900)
    r.until(in_control, 900)
    settle(r)
    return {"what": "Cross at the power panel with the battery: BATTERY prompt, LEFT to Yes, Cross; power bit set"}


def climb(r: Route, yaw: float) -> None:
    """Use (Cross) against a ledge: no interaction candidate wins, so the
    player's ledge fallback runs (action +0x1F0 = 8, clips 0x70/0x78/0x8C)."""
    settle(r, 10)
    face(r, yaw)
    r.press("CROSS", 2)
    r.until(lambda row: row["m1F0"] == 8, 30)
    r.until(in_control, 300)
    settle(r, 10)


def walk_path(r: Route, points, tol: float = 2.0, until=None, limit: int = 600) -> bool:
    """Follow waypoints with the stick; stop early (stick released) when
    `until(row)` holds.  Returns True when `until` fired."""
    for x, z in points:
        history: list[tuple[float, float]] = []
        for _ in range(limit):
            if until is not None and until(r.rows[-1]):
                r.set_pad(0)
                return True
            if r.stick_toward(x, z) <= tol:
                break
            row = r.step(1)
            history.append((row["pos"][0], row["pos"][2]))
            if len(history) > 45 and math.hypot(history[-1][0] - history[-45][0],
                                                history[-1][1] - history[-45][1]) < 0.3:
                break      # blocked: continue with the next waypoint
    return until is not None and until(r.rows[-1])


# [reference copy: the other first-level beats (elevator ride, crates, the hill slide, the truck
# trigger, the fence door, ladders, the cage roof, the crevice jump, the towers, the NPC
# encounter, the level exit with its movie inside one tick) were removed.]


def cutscene(row: dict) -> bool:
    return row["spad"][2:4] != "00"


# -- beat 15: the level exit ---------------------------------------------------
# Beat 15 samples extra fields on top of SPANS (so the traces of beats 00..14
# keep their exact row format): the fan pair, the flag bytes D_00810758.., the
# full area/sub/entry bytes, the three task-slot records, the loader flags and
# the resident overlay header.
FAN_R1, FAN_R2 = 0x7A73A0, 0x7A7690     # overlay 0x827630, records [1] and [2]
EXIT_SPANS = [
    ("fan_r1:a", FAN_R1, 0x10), ("fan_r1:b", FAN_R1 + 0x20, 0x20), ("fan_r1:c", FAN_R1 + 0xC0, 0x10),
    ("fan_r2:a", FAN_R2, 0x10), ("fan_r2:b", FAN_R2 + 0x20, 0x20), ("fan_r2:c", FAN_R2 + 0xC0, 0x10),
    ("flags758", 0x810758, 0x8),        # D_00810758[0] (0xFF = Roger's departure done)
    ("area4", 0x810700, 0x4),           # 700 area, 701 sub, 702 entry
    ("slots", 0x28A750, 0x60),          # task slots 0..2 (slot 2 = module loader 001FF0D0)
    ("bd8", 0x275BD8, 0x4),             # D_00275BD8 (module load pending)
    ("cd157", 0x282154, 0x4),           # byte 3 = D_00282157 (loader read gate)
    ("ovl", 0x823500, 0x8),             # overlay magic + id (9 = AREA11)
    ("movie", 0x275C78, 0x4),           # D_00275C78 movie select
    ("movie_req", 0x821058, 0x4),       # D_00821058 movie request
]


class ExitSampler(Sampler):
    def __init__(self, session: OriginalSession):
        self.s = session
        self.spans = SPANS + EXIT_SPANS
        self.body = b"".join(struct.pack("<BI", 2, a + i)
                             for _n, a, n in self.spans for i in range(0, n, 4))

    def raw(self) -> dict[str, bytes]:
        for _ in range(5):
            data = self.s.pine.request(self.body)
            out, off = {}, 0
            for name, _a, n in self.spans:
                out[name] = data[off:off + n]
                off += n
            if out["counter"] == out["counter2"]:
                return out
        raise RuntimeError("inconsistent sample")


# [reference copy: decode_exit and use_exit_sampler removed.  use_exit_sampler also wrapped the
# session's step to time every tick and listed ticks longer than 2 s of host time (a movie that
# plays inside one emulated tick) in the beat's meta, never in the rows: rows must stay
# reproducible, wall-clock time is not.]


BEATS = [
    ("00_panel_no_battery", "04", beat_panel_no_battery),
    ("01_battery", "04", beat_battery),
    ("02_elevator_refusal", "01_battery", beat_elevator_refusal),
    ("03_panel_power", "02_elevator_refusal", beat_panel_power),
    # [reference copy: 12 more (name, source state or beat, function) entries removed]
]


# Beats that `--beats all` leaves out: they run only when named explicitly (a beat that costs
# minutes of host time, e.g. a movie that plays inside one emulated tick).
OPT_IN_BEATS: set[str] = set()     # [reference copy: the level-exit beat was named here]


# ---------------------------------------------------------------------------
# Per-area samplers (Extermination example).  Every later level group added its own spans (story
# flags, lock bytes, inventory words), its own owner-node table (the actor records that matter
# in that load: doors, switches, creatures; pool addresses are stable for one load of an area)
# and a decoder layered on the previous group's.  By the end one general sampler
# (use_sixteenth_sampler, below) took the owners as a parameter; start a new project from that
# form.  The chain is kept because the general sampler is built on it; the owner tables are
# cut to one or two entries each.
# ---------------------------------------------------------------------------


OUT_A01 = ROOT / "build/s87/route_a01"


A01_OWNERS = {
    "npc_r36": 0x7B0390,          # overlay 0x825350 (class 10): the control-room NPC
    "door_r15": 0x7AC5E0,         # 001BC350 room-move door id 2 (control room)
    # [reference copy: 9 more owner nodes removed]
}
A01_BASE_SPANS = [sp for sp in SPANS if ":" not in sp[0]]
A01_SPANS = A01_BASE_SPANS + [
    ("story758", 0x810758, 0x8),        # D_00810758..5F (759 = 0xFF after the NPC's second talk)
    ("area4", 0x810700, 0x4),           # area, sub, entry, previous area
    ("slots", 0x28A750, 0x60),          # task slots 0..2
    ("bd8", 0x275BD8, 0x4),
    ("ovl", 0x823500, 0x8),             # overlay magic + id (2 = AREA01, 1 = AREA00)
    ("taken", 0x810860, 0x40),          # taken-bit bytes
    ("docs", 0x810D00, 0x20),
    ("msgrec", 0x282210, 0x14),         # message service record index / countdown
]
for _name, _base in A01_OWNERS.items():
    A01_SPANS += [(_name + ":h", _base, 0x10), (_name + ":p", _base + 0xB0, 0x10),
                  (_name + ":s", _base + 0x1F0, 0x10), (_name + ":t", _base + 0x2DC, 0x14),
                  (_name + ":c", _base + 0x10, 0x4)]
A01_EVENT_KEYS = ("hp", "d9", "f759", "area4", "ovl", "taken", "docs")


class A01Sampler(ExitSampler):
    def __init__(self, session: OriginalSession):
        self.s = session
        self.spans = A01_SPANS
        self.body = b"".join(struct.pack("<BI", 2, a + i)
                             for _n, a, n in self.spans for i in range(0, n, 4))


def decode_a01(r: dict[str, bytes]) -> dict:
    row = decode(r, owners=A01_OWNERS)
    row["hp"] = round(f32(r["player"], 0x220), 3)       # player +0x220 health
    row["d9"] = r["d2"][1:2].hex()                     # D_008107D9 (shaft-door / NPC stage)
    row["f759"] = r["story758"][1:2].hex()
    row["story758"] = r["story758"].hex()
    row["area4"] = r["area4"].hex()
    row["slots"] = r["slots"].hex()
    row["bd8"] = r["bd8"][0]
    row["ovl"] = r["ovl"].hex()
    row["taken"] = r["taken"].hex()
    row["docs"] = r["docs"].hex()
    row["msgrec"] = r["msgrec"].hex()
    for name in A01_OWNERS:
        row[name]["cb"] = hex(struct.unpack("<I", r[name + ":c"])[0])
    return row


def use_a01_sampler(r: Route) -> None:
    """Switch a Route to the AREA01 sampler (row 0 re-read, same frame)."""
    sampler = A01Sampler(r.s)
    r.sampler = sampler
    r.now = lambda: decode_a01(sampler.raw())
    r.rows[0] = dict(r.now(), f=0)


def use_press(r: Route, pred, tries: int = 4, wait: int = 40, button: str = "CROSS") -> dict:
    """Press Use until `pred` holds.  The original does not take every press
    (a press right after the player settles can be missed); each retry is
    recorded in the inputs like any other press."""
    for _ in range(tries):
        r.press(button, 2)
        try:
            return r.until(pred, wait)
        except TimeoutError:
            settle(r, 10)
    raise TimeoutError(f"{button} not taken; last {summary(r.rows[-1])}")


def approach(r: Route, x: float, z: float, tol: float = 0.6, magnitude: float = 0.5,
             limit: int = 200) -> dict:
    """Half-stick walk to (x, z); stops when within tol, when blocked, or at limit."""
    for _ in range(limit):
        if r.stick_toward(x, z, magnitude) <= tol:
            break
        r.step(1)
    r.set_pad(0)
    settle(r, 10)
    return r.rows[-1]


A00_OWNERS = {
    "shaft_door_r52": 0x7B7C00,   # overlay 0x823580 (class 5): door id 0|0x80 back to AREA01
    # [reference copy: 9 more owner nodes removed]
}
A00_SPANS = A01_BASE_SPANS + [
    ("story758", 0x810758, 0x8),        # D_00810758..5F (75A arrival, 75B door [51], 75C terminal, 75D, 75E)
    ("area4", 0x810700, 0x4),
    ("slots", 0x28A750, 0x60),
    ("bd8", 0x275BD8, 0x4),
    ("ovl", 0x823500, 0x8),             # overlay magic + id (1 = AREA00, 2 = AREA01)
    ("taken", 0x810860, 0x40),
    ("docs", 0x810D00, 0x20),
    ("msgrec", 0x282210, 0x14),
    ("locks", 0x810840, 0x8),           # D_00810841[area] door-lock bits (+1 = AREA00)
    ("wpn", 0x810C60, 0x8),             # D_00810C60.. (C62 = rounds in the weapon)
]
for _name, _base in A00_OWNERS.items():
    A00_SPANS += [(_name + ":h", _base, 0x10), (_name + ":p", _base + 0xB0, 0x10),
                  (_name + ":s", _base + 0x1F0, 0x10), (_name + ":t", _base + 0x2DC, 0x14),
                  (_name + ":c", _base + 0x10, 0x4)]
A00_EVENT_KEYS = ("locks", "d7dc")


class A00Sampler(ExitSampler):
    def __init__(self, session: OriginalSession):
        self.s = session
        self.spans = A00_SPANS
        self.body = b"".join(struct.pack("<BI", 2, a + i)
                             for _n, a, n in self.spans for i in range(0, n, 4))


def decode_a00(r: dict[str, bytes]) -> dict:
    row = decode(r, owners=A00_OWNERS)
    row["hp"] = round(f32(r["player"], 0x220), 3)
    row["d9"] = r["d2"][1:2].hex()
    row["f759"] = r["story758"][1:2].hex()
    row["story758"] = r["story758"].hex()
    row["d7dc"] = r["d2"][4:5].hex()                    # D_008107DC (ferry position bits)
    row["area4"] = r["area4"].hex()
    row["slots"] = r["slots"].hex()
    row["bd8"] = r["bd8"][0]
    row["ovl"] = r["ovl"].hex()
    row["taken"] = r["taken"].hex()
    row["docs"] = r["docs"].hex()
    row["msgrec"] = r["msgrec"].hex()
    row["locks"] = r["locks"].hex()
    row["wpn"] = r["wpn"].hex()
    for name in A00_OWNERS:
        row[name]["cb"] = hex(struct.unpack("<I", r[name + ":c"])[0])
    return row


def use_a00_sampler(r: Route) -> None:
    sampler = A00Sampler(r.s)
    r.sampler = sampler
    r.now = lambda: decode_a00(sampler.raw())
    r.rows[0] = dict(r.now(), f=0)


A01R_OWNERS = {
    "shaft_door_r12": 0x7ADD60,   # overlay 0x823580
    # [reference copy: 15 more owner nodes removed]
}
A01R_SPANS = A00_SPANS[:len(A01_BASE_SPANS) + 10] + [
    ("story760", 0x810760, 0x4),        # D_00810760..63 (760 = the [42] script's flag)
    ("s784", 0x810784, 0x4),            # D_00810784..87
]
for _name, _base in A01R_OWNERS.items():
    A01R_SPANS += [(_name + ":h", _base, 0x10), (_name + ":p", _base + 0xB0, 0x10),
                   (_name + ":s", _base + 0x1F0, 0x10), (_name + ":t", _base + 0x2DC, 0x14),
                   (_name + ":c", _base + 0x10, 0x4), (_name + ":r", _base + 0xC0, 0x10)]


def decode_a01r(r: dict[str, bytes], owners=None) -> dict:
    owners = A01R_OWNERS if owners is None else owners
    row = decode(r, owners=owners)
    row["hp"] = round(f32(r["player"], 0x220), 3)
    row["d9"] = r["d2"][1:2].hex()
    row["f759"] = r["story758"][1:2].hex()
    row["story758"] = r["story758"].hex()
    row["story760"] = r["story760"].hex()
    row["s784"] = r["s784"].hex()
    row["d7dc"] = r["d2"][4:5].hex()
    row["e0"] = r["d2"][8:9].hex()                      # D_008107E0 (the [42] script's counter)
    row["df"] = r["d2"][7:8].hex()                      # D_008107DF (the revisit event stage, 0x825950)
    row["e1"] = r["d2"][9:10].hex()                     # D_008107E1 (AREA02: the switch / car / gate bits)
    if "inv2" in r:
        row["item20"] = r["inv2"][0]                    # D_00810C84 (item 0x20 count)
    row["inf"] = round(f32(r["player"], 0x228), 3)      # player +0x228 infection (FINDINGS: 0x8104D8)
    row["infected"] = r["player"][0x234]                # player +0x234 infected latch
    row["area4"] = r["area4"].hex()
    row["slots"] = r["slots"].hex()
    row["bd8"] = r["bd8"][0]
    row["ovl"] = r["ovl"].hex()
    row["taken"] = r["taken"].hex()
    row["docs"] = r["docs"].hex()
    row["msgrec"] = r["msgrec"].hex()
    row["locks"] = r["locks"].hex()
    row["wpn"] = r["wpn"].hex()
    for name in owners:
        row[name]["cb"] = hex(struct.unpack("<I", r[name + ":c"])[0])
        row[name]["rot"] = vec(r[name + ":r"], 0, 4)
    return row


def next_long_frames(r: Route, budget: float = 1800.0) -> None:
    """a00_long_frames for the revisit and AREA02: some frames play a movie
    inside one emulated frame (minutes of host time on a loaded host), and
    meanwhile the DebugServer may also reset or refuse connections.  Every
    DebugServer call retries for up to `budget` seconds."""
    import socket as _socket
    r.s.boundary_timeout = budget
    pine = getattr(r.s, "pine", None)
    if pine is not None:
        pine.s.settimeout(600)
    if type(r.s.debug).__name__ != "DebugServer":
        return                  # route_census's persistent connection has its own timeout
    port = r.s.debug.port

    def call(cmd: dict) -> dict:
        deadline = time.monotonic() + budget
        while True:
            try:
                with _socket.create_connection(("127.0.0.1", port), timeout=60) as sock:
                    sock.sendall((json.dumps(cmd) + "\n").encode())
                    data = b""
                    while b"\n" not in data:
                        chunk = sock.recv(65536)
                        if not chunk:
                            raise EOFError("DebugServer closed the connection")
                        data += chunk
                response = json.loads(data.split(b"\n")[0])
                if not response.get("ok"):
                    raise RuntimeError(response)
                return response
            except (OSError, EOFError):
                if time.monotonic() > deadline:
                    raise TimeoutError("DebugServer did not answer")
                if not r.s._alive():
                    raise RuntimeError("the emulator process exited")
                time.sleep(2)
    r.s.debug.call = call


def next_prompt_yes(r: Route) -> None:
    """A status-page yes/no prompt (ui byte 5 = 4) with the cursor on No:
    d-pad left moves it to Yes (ui byte 6 = 0), Cross confirms."""
    r.until(lambda row: row["ui"][2:4] == "03" and row["ui"][10:12] == "04", 1500)
    r.idle(30)
    r.press("LEFT", 2, after=20)
    if r.rows[-1]["ui"][12:14] != "00":
        raise RuntimeError("prompt cursor not on Yes: " + summary(r.rows[-1]))
    r.press("CROSS", 2)


A04_OWNERS = {
    "director_r1": 0x7A9FB0,      # overlay 0x823B90 (class 8): D_008107E4, the door-[45] event
    # [reference copy: the other owner nodes removed]
}
A04_SPANS = A01R_SPANS[:len(A00_SPANS[:len(A01_BASE_SPANS) + 10]) + 2] + [
    ("inv2", 0x810C84, 0x4),            # D_00810C84 (item 0x20 count) ..
    ("story764", 0x810764, 0x4),        # D_00810764..67 (764 = 0xFF after the door-[45] event)
    ("s830", 0x810830, 0x10),           # D_00810830..3F (83B = console [69], 834 / 83D / 83E switches)
]
for _name, _base in A04_OWNERS.items():
    A04_SPANS += [(_name + ":h", _base, 0x10), (_name + ":p", _base + 0xB0, 0x10),
                  (_name + ":s", _base + 0x1F0, 0x10), (_name + ":t", _base + 0x2DC, 0x14),
                  (_name + ":c", _base + 0x10, 0x4), (_name + ":r", _base + 0xC0, 0x10)]


A04_GRABS = (0x3B, 0x3E)        # a bug on the player's back / a bite


def a04_shake(r: Route, limit: int = 300) -> None:
    """A bug on the player's back (action 0x3B) lets go when the left stick is
    rocked left and right; a bite (0x3E) plays out on its own."""
    for i in range(limit):
        action = r.rows[-1]["m1F0"]
        if action not in A04_GRABS:
            break
        if action == 0x3B:
            r.set_pad(0, 0x00 if (i // 2) % 2 else 0xFF, 0x7F)
        else:
            r.set_pad(0)
        r.step(1)
    r.set_pad(0)


def a04_go(r: Route, points, tol: float = 1.5, limit: int = 500, until=None) -> str:
    """walk_path for AREA04: a bug's grab interrupts the walk (a04_shake) and
    the walk resumes toward the same waypoint.  Returns 'until', 'ok' or
    'blocked@<index>' (the walk is then left where it stopped)."""
    for i, (x, z) in enumerate(points):
        history: list[tuple[float, float]] = []
        for _ in range(limit):
            row = r.rows[-1]
            if until is not None and until(row):
                r.set_pad(0)
                return "until"
            if row["m1F0"] in A04_GRABS:
                a04_shake(r)
                history = []
                continue
            if r.stick_toward(x, z) <= tol:
                break
            row = r.step(1)
            history.append((row["pos"][0], row["pos"][2]))
            if len(history) > 45 and math.hypot(history[-1][0] - history[-45][0],
                                                history[-1][1] - history[-45][1]) < 0.3:
                r.set_pad(0)
                return f"blocked@{i}"
    r.set_pad(0)
    return "ok"


def a04_use(r: Route, x: float, z: float, yaw: float, pred, tries: int = 5) -> None:
    """Approach (x, z), face `yaw`, Cross until `pred`; a bug's grab can take
    the press, so the approach is repeated."""
    for attempt in range(tries):
        a04_shake(r)
        approach(r, x, z)
        face(r, yaw)
        r.press("CROSS", 2)
        try:
            r.until(lambda row: pred(row) and row["m1F0"] not in A04_GRABS, 60)
            return
        except TimeoutError:
            a04_shake(r)
            r.until(lambda row: row["m1F0"] not in A04_GRABS, 600)
            settle(r, 10)
    raise TimeoutError("Use not taken: " + summary(r.rows[-1]))


A22_OWNERS = {
    "pick_g0": 0x7A5640,          # 00219550 g[0] at (132.7, 239.1, 286.6), behind door [10]
    # [reference copy: 17 more owner nodes removed]
}
A22_SPANS = A04_SPANS[:len(A01R_SPANS[:len(A00_SPANS[:len(A01_BASE_SPANS) + 10]) + 2]) + 3] + [
    ("s768", 0x810768, 0x4),            # D_00810768..6B (76A = 00158810's model-0x2F latch)
    ("locks22", 0x810850, 0x8),         # D_00810850..57 (857 = D_00810841[22], AREA22's lock bits)
    ("inv3", 0x810C88, 0x4),            # D_00810C88.. (item 0x24 count ..)
]
for _name, _base in A22_OWNERS.items():
    A22_SPANS += [(_name + ":h", _base, 0x10), (_name + ":p", _base + 0xB0, 0x10),
                  (_name + ":s", _base + 0x1F0, 0x10), (_name + ":t", _base + 0x2DC, 0x14),
                  (_name + ":c", _base + 0x10, 0x4), (_name + ":r", _base + 0xC0, 0x10)]


A01U_OWNERS = {
    "door18_r18": 0x7AFAC0,       # 001BB860 model 0x09, door id 5|0x80: AREA22 entry 5
    # [reference copy: 11 more owner nodes removed]
}
A01U_SPANS = A22_SPANS[:len(A04_SPANS[:len(A01R_SPANS[:len(A00_SPANS[:len(A01_BASE_SPANS) + 10]) + 2]) + 3]) + 3]
for _name, _base in A01U_OWNERS.items():
    A01U_SPANS += [(_name + ":h", _base, 0x10), (_name + ":p", _base + 0xB0, 0x10),
                   (_name + ":s", _base + 0x1F0, 0x10), (_name + ":t", _base + 0x2DC, 0x14),
                   (_name + ":c", _base + 0x10, 0x4), (_name + ":r", _base + 0xC0, 0x10)]


class A01USampler(ExitSampler):
    def __init__(self, session: OriginalSession, owners=None, spans=None):
        self.s = session
        self.spans = A01U_SPANS if spans is None else spans
        self.body = b"".join(struct.pack("<BI", 2, a + i)
                             for _n, a, n in self.spans for i in range(0, n, 4))


def decode_a01u(r: dict[str, bytes], owners=None) -> dict:
    row = decode_a01r(r, owners=A01U_OWNERS if owners is None else owners)
    row["story764"] = r["story764"].hex()
    row["s830"] = r["s830"].hex()
    row["e4"] = r["d2"][0x0C:0x0D].hex()
    row["e5"] = r["d2"][0x0D:0x0E].hex()
    row["e9"] = r["d2"][0x11:0x12].hex()
    row["ea"] = r["d2"][0x12:0x13].hex()
    row["s768"] = r["s768"].hex()
    row["l857"] = r["locks22"][7:8].hex()
    row["c87"] = r["inv2"][3]
    row["c88"] = r["inv3"][0]
    row["s766"] = r["story764"][2:3].hex()              # D_00810766 (001C02E0's 0xFF latch)
    row["l845"] = r["locks"][5:6].hex()                 # D_00810845 (AREA04 lock bits; 001C02E0 tests bit 5)
    row["l847"] = r["locks"][7:8].hex()                 # D_00810847 = D_00810841[6] (AREA06 lock bits)
    return row


# Extermination example (a timing-sensitive input): run along a line and press the jump on the
# tick the live position crosses the edge; the stick stays held through the jump and landing.
def a01u_running_jump(r: Route, x: float, z_edge: float, z_far: float) -> None:
    """Run toward -z along x and press Cross once z <= z_edge: the running
    jump (0015EC50; action 0x0C, state 6, clips 0x69/0x6B), then the landing."""
    for _ in range(200):
        if r.rows[-1]["pos"][2] <= z_edge:
            break
        r.stick_toward(x, z_far)
        r.step(1)
    r.set_pad(PAD["CROSS"], r.pad_state[1], r.pad_state[2])
    r.step(2)
    r.set_pad(0, r.pad_state[1], r.pad_state[2])
    r.until(lambda row: row["m1F0"] == 0x0C, 10, 0, r.pad_state[1], r.pad_state[2])
    r.until(lambda row: row["m1F0"] not in (0x0C, 0x0F), 200, 0, r.pad_state[1], r.pad_state[2])
    r.set_pad(0)


# Extermination example (a menu driver): a keypad page driven closed loop on its cursor and
# character count; the code it must enter is read from emulated memory at run time.
def a06_keypad_entry(r: Route, limit: int = 1500) -> int:
    """Enter, on the keypad page (00207350's 3x4 pad; cell digits from
    D_00265010, the cursor starting on cell 9), the string the page compares
    against (D_00275858[slot], read from RAM at run time; the tool holds no
    game data), then OK (cell 10).  Closed loop on the page object's cursor
    (+0x28) and character count (+0xA).  Returns the number of characters."""
    p = 0x28B020
    for _ in range(limit):
        head = r.s.read(p, 0x14)
        if struct.unpack_from("<I", head, 0x10)[0] == 0x207350 and head[4:7] == b"\x01\x00\x02":
            break
        r.step(1)
    else:
        raise TimeoutError("keypad not live: " + summary(r.rows[-1]))
    slot = r.s.read(p + 8, 4)[3]
    ptr = struct.unpack("<I", r.s.read(0x275858 + 4 * slot, 4))[0]
    raw = r.s.read(ptr, 16)
    code = raw[:raw.index(0)]
    table = list(r.s.read(0x265010, 12))[:11]
    cell_of = {d: c for c, d in enumerate(table[:10])}

    def state() -> tuple[int, int]:
        return struct.unpack("<h", r.s.read(p + 0x28, 4)[:2])[0], r.s.read(p + 8, 4)[2]

    def press_until(btn: str, pred, tries: int = 6) -> None:
        for _ in range(tries):
            r.press(btn, 2)
            for _ in range(8):
                if pred(state()):
                    r.idle(2)
                    return
                r.step(1)
        raise TimeoutError(f"keypad {btn} not taken: " + summary(r.rows[-1]))

    def row_col(c: int) -> tuple[int, int]:
        return (3, c - 9) if c >= 9 else (c // 3, c % 3)

    def go(target: int) -> None:
        cur = state()[0]
        while cur != target:
            (rc_, cc), (rt, ct) = row_col(cur), row_col(target)
            btn = "UP" if rt < rc_ else "DOWN" if rt > rc_ else "RIGHT" if ct > cc else "LEFT"
            before = cur
            press_until(btn, lambda st: st[0] != before)
            cur = state()[0]
    for ch in code:
        go(cell_of[ch - 0x30])
        n0 = state()[1]
        press_until("CROSS", lambda st: st[1] == n0 + 1)
    go(10)
    r.press("CROSS", 2)
    return len(code)


A04B_OWNERS = {
    "npc_r2": 0x7AA2A0,           # overlay 0x824320 (class 0xAA) at (400, 15, 100): gives item 0x23
    # [reference copy: 13 more owner nodes removed]
}
A04B_SPANS = list(A01U_SPANS[:len(A22_SPANS[:len(A04_SPANS[:len(A01R_SPANS[:len(A00_SPANS[:len(A01_BASE_SPANS) + 10]) + 2]) + 3]) + 3])]) + [
    ("s76c", 0x81076C, 0x4),            # D_0081076C (flag 0x14, the lift key) ..
    ("s7ef", 0x8107EC, 0x4),            # D_008107EC..EF (counters 0x14..0x17)
]
for _name, _base in A04B_OWNERS.items():
    A04B_SPANS += [(_name + ":h", _base, 0x10), (_name + ":p", _base + 0xB0, 0x10),
                   (_name + ":s", _base + 0x1F0, 0x10), (_name + ":t", _base + 0x2DC, 0x14),
                   (_name + ":c", _base + 0x10, 0x4), (_name + ":r", _base + 0xC0, 0x10)]


def decode_a04b(r: dict[str, bytes], owners=None) -> dict:
    row = decode_a01u(r, owners=A04B_OWNERS if owners is None else owners)
    row["s76c"] = r["s76c"].hex()                       # D_0081076C..6F
    row["l84c"] = r["locks"][0xC:0xD].hex()             # D_0081084C
    return row


A13_OWNERS = {
    "r3_823700": 0x7AAB70,        # overlay 0x823700 (class 0xAA) at (677.3, 160, 1202): flag 0x19
    # [reference copy: the other owner nodes removed]
}
A13_SPANS = [sp for sp in A04B_SPANS if ":" not in sp[0]] + [
    ("s770", 0x810770, 0x8),            # D_00810770..77 (flags 0x18..0x1F; 774 = flag 0x1C)
    ("s7f0", 0x8107F0, 0x8),            # D_008107F0..F7 (counters 0x18..0x1F; 7F4 = counter 0x1C)
    ("s798", 0x810798, 0x4),            # D_00810798..9B (flag 0x42 = 79A)
    ("s818", 0x810818, 0x4),            # D_00810818..1B (counter 0x42 = 81A)
    ("l848", 0x810848, 0x8),            # D_00810848..4F (84E = AREA13's lock byte)
    ("cc0", 0x810CC0, 0x10),            # D_00810CC0..CF (the CC3 table from +3)
]
for _name, _base in A13_OWNERS.items():
    A13_SPANS += [(_name + ":h", _base, 0x10), (_name + ":p", _base + 0xB0, 0x10),
                  (_name + ":s", _base + 0x1F0, 0x10), (_name + ":t", _base + 0x2DC, 0x14),
                  (_name + ":c", _base + 0x10, 0x4), (_name + ":r", _base + 0xC0, 0x10)]


def decode_a13(r: dict[str, bytes], owners=None) -> dict:
    row = decode_a04b(r, owners=A13_OWNERS if owners is None else owners)
    row["s770"] = r["s770"].hex()                       # flags 0x18..0x1F
    row["s7f0"] = r["s7f0"].hex()                       # counters 0x18..0x1F
    row["s798"] = r["s798"].hex()
    row["s818"] = r["s818"].hex()
    row["l84e"] = r["l848"][6:7].hex()                  # D_0081084E (AREA13 lock bits)
    row["c8b"] = r["inv3"][3]                           # D_00810C8B (item 0x27)
    row["c82"] = r["inv"][0x1E]                         # D_00810C82 (item 0x1E)
    row["c7e"] = r["inv"][0x1A]                         # D_00810C7E (item 0x1A)
    row["c86"] = r["inv2"][2]                           # D_00810C86 (item 0x22)
    row["cc0"] = r["cc0"].hex()
    row["c61"] = r["s830"][9:10].hex()                  # D_00810839 (counter 0x61)
    row["event230"] = struct.unpack_from("<i", r["player"], 0x230)[0]
    return row


def a13_settle(r: Route, frames: int = 10, limit: int = 1500) -> None:
    """a06_settle for AREA13: outdoors the idle player plays the cold clips
    (20 / 349) instead of clip 0, so control is action 0 with 3B8D == 0."""
    r.idle(frames)
    for _ in range(limit):
        row = r.rows[-1]
        if row["m1F0"] in A04_GRABS:
            a04_shake(r)
            continue
        if in_control(row) and row["m1F0"] == 0:
            return
        r.step(1)
    raise TimeoutError("not settled: " + summary(r.rows[-1]))


def a13_face(r: Route, yaw: float, tol: float = 0.12, limit: int = 40) -> None:
    for _ in range(limit):
        row = r.rows[-1]
        if row["m1F0"] in A04_GRABS:
            a04_shake(r)
            continue
        diff = (yaw - row["yaw"] + math.pi) % (2 * math.pi) - math.pi
        if abs(diff) <= tol:
            break
        px, _py, pz = row["pos"]
        r.stick_toward(px + 100 * math.sin(yaw), pz + 100 * math.cos(yaw), 0.6)
        r.step(1)
    r.set_pad(0)
    a13_settle(r, 10)


def a13_control(r: Route, limit: int, need: int = 60) -> None:
    """a04b_control (grabs shaken off, an item page closed with Triangle after
    90 frames) that accepts the outdoor cold clips."""
    for _ in range(limit):
        row = r.rows[-1]
        if row["m1F0"] in A04_GRABS:
            a04_shake(r)
            continue
        if row["ui"][2:4] == "03":
            r.idle(90)
            r.press("TRIANGLE", 2)
            r.until(lambda x: x["ui"][2:4] != "03", 900)
            continue
        row = r.step(1)
        if in_control(row) and len(r.rows) > need and all(in_control(x) for x in r.rows[-need:]):
            return
    raise TimeoutError("control not kept; last " + summary(r.rows[-1]))


A19_OWNERS = {
    "r6_8250F0": 0x7AD490,        # overlay 0x8250F0 at (956, 210, 1006.5): D_008107F5 (flag / counter 0x1D)
    # [reference copy: the other owner nodes removed]
}
A19_SPANS = [sp for sp in A13_SPANS if ":" not in sp[0]] + [
    ("s778", 0x810778, 0x4),            # D_00810778..7B (flags 0x20..0x23)
    ("s7f8", 0x8107F8, 0x4),            # D_008107F8..FB (counters 0x20..0x23)
    ("s79c", 0x81079C, 0x4),            # D_0081079C..9F (flags 0x44..0x47)
    ("s81c", 0x81081C, 0x4),            # D_0081081C..1F (counters 0x44..0x47)
    ("ca8", 0x810CA8, 0x4),             # D_00810CA8 (halfword)
]
for _name, _base in A19_OWNERS.items():
    A19_SPANS += [(_name + ":h", _base, 0x10), (_name + ":p", _base + 0xB0, 0x10),
                  (_name + ":s", _base + 0x1F0, 0x10), (_name + ":t", _base + 0x2DC, 0x14),
                  (_name + ":c", _base + 0x10, 0x4), (_name + ":r", _base + 0xC0, 0x10)]


def decode_a19(r: dict[str, bytes], owners=None) -> dict:
    row = decode_a13(r, owners=A19_OWNERS if owners is None else owners)
    row["s778"] = r["s778"].hex()
    row["s7f8"] = r["s7f8"].hex()
    row["s79c"] = r["s79c"].hex()
    row["s81c"] = r["s81c"].hex()
    row["l854"] = r["locks22"][4:5].hex()               # D_00810854 (AREA19 lock bits)
    row["ca8"] = struct.unpack_from("<H", r["ca8"], 0)[0]
    return row


def a19_press_until(r: Route, pred, tries: int = 4, wait: int = 60) -> None:
    """Cross after 3 idle frames until `pred` (a press right after the player
    settles is not always taken, NINTH_LEVEL_ROUTE.md section 1)."""
    for _ in range(tries):
        r.idle(3)
        r.press("CROSS", 2)
        for _ in range(wait):
            if pred(r.rows[-1]):
                return
            r.step(1)
        if pred(r.rows[-1]):
            return
        a13_settle(r, 5)
    raise TimeoutError("Cross not taken: " + summary(r.rows[-1]))


def a19_page(r: Route, limit: int = 300) -> None:
    """A status page (ui byte 1 = 3): 90 frames, then Triangle."""
    r.until(lambda row: row["ui"][2:4] == "03", limit)
    r.idle(90)
    r.press("TRIANGLE", 2)
    r.until(lambda x: x["ui"][2:4] != "03", 900)


def a19c_until_control(r: Route, limit: int, need: int = 60, pred=None) -> None:
    """Step until `need` frames of control (and `pred` on the last row); no
    input (the scripts of this group play on their own timers)."""
    for _ in range(limit):
        row = r.rows[-1]
        if row["m1F0"] in A04_GRABS:
            a04_shake(r)
            continue
        row = r.step(1)
        if (in_control(row) and len(r.rows) > need and all(in_control(x) for x in r.rows[-need:])
                and (pred is None or pred(row))):
            return
    raise TimeoutError("control not reached: " + summary(r.rows[-1]))


A19D_OWNERS = {                       # the sub-1 load of a19c_07 (sub-0 / tower rows read other nodes)
    "r34_8279E0": 0x7AD780, "r35_827430": 0x7ADA70, "r36_826C10": 0x7ADD60, "r37_826840": 0x7AE050,
    # [reference copy: the other owner nodes removed]
}
A19D_SPANS = [sp for sp in A19_SPANS if ":" not in sp[0]] + [
    ("s77c", 0x81077C, 0x4),            # D_0081077C..7F (flags 0x24..0x27)
    ("s7fc", 0x8107FC, 0x4),            # D_008107FC..FF (counters 0x24..0x27)
    ("lock6e0", 0x8106E0, 0xC),         # the three R1 locks D_008106E0..E8
    ("ammo", 0x810C60, 0x4),            # D_00810C62 rounds in the gun
    ("resv", 0x810CB4, 0x4),            # D_00810CB4 rounds held (gun included)
    ("inv64", 0x810C64, 0x40),          # D_00810C64.. item counts
]
for _name, _base in A19D_OWNERS.items():
    A19D_SPANS += [(_name + ":h", _base, 0x10), (_name + ":p", _base + 0xB0, 0x10),
                   (_name + ":s", _base + 0x1F0, 0x10), (_name + ":t", _base + 0x2DC, 0x14),
                   (_name + ":c", _base + 0x10, 0x4), (_name + ":r", _base + 0xC0, 0x10),
                   (_name + ":k", _base + 0x30, 0x10)]       # +0x34 hit points, +0x36 damage
A19D_GRABS = (0x3B, 0x3C, 0x3D, 0x3E)  # bug on the back, flyer's hold, bite


def decode_a19d(r: dict[str, bytes], owners=None) -> dict:
    owners = A19D_OWNERS if owners is None else owners
    row = decode_a19(r, owners=owners)
    row["s77c"] = r["s77c"].hex()
    row["s7fc"] = r["s7fc"].hex()
    row["lock"] = [hex(v) for v in struct.unpack("<3I", r["lock6e0"])]
    row["mag"] = r["ammo"][2]
    row["rounds"] = struct.unpack("<H", r["resv"][:2])[0]
    row["inv64"] = r["inv64"].hex()
    for name in owners:
        if name + ":k" in r:
            row[name]["k"] = r[name + ":k"].hex()
    return row


def a19d_rock(r: Route, limit: int = 300) -> None:
    """Out of a grab: the stick rocked left and right (a04_shake for every
    grab action of this group)."""
    for i in range(limit):
        if r.rows[-1]["m1F0"] not in A19D_GRABS:
            break
        r.set_pad(0, 0x00 if (i // 2) % 2 else 0xFF, 0x7F)
        r.step(1)
    r.set_pad(0)


def a19d_go_rock(r: Route, x: float, z: float, tol: float = 1.0, limit: int = 400) -> None:
    """a19d_go's twin with a19d_rock(limit 200) (the exploration's `go`)."""
    for _ in range(limit):
        if r.rows[-1]["m1F0"] in A19D_GRABS:
            a19d_rock(r, 200)
            continue
        px, _py, pz = r.rows[-1]["pos"]
        d = math.hypot(x - px, z - pz)
        if d <= tol:
            break
        r.stick_toward(x, z, min(1.0, max(0.4, d / 12.0)))
        r.step(1)
    r.set_pad(0)


A15B_EXTRA_SPANS = [
    ("s838", 0x810838, 0x4),            # D_00810838 (AREA19 sub 1 [46]: the truck's door)
    ("t130", 0x810130, 0x30),           # the status block D_00810130 (page id, hovers, list cursor)
    ("batt", 0x810CB0, 0x8),            # D_00810CB2 charge, D_00810CB7 capacity (half-units)
]


def decode_a15b(r: dict[str, bytes], owners=None) -> dict:
    owners = {} if owners is None else owners
    row = decode_a19d(r, owners=owners)
    row["s838"] = r["s838"].hex()
    row["t130"] = r["t130"].hex()
    row["batt"] = r["batt"].hex()
    row["inf"] = round(f32(r["player"], 0x228), 3)
    for name in owners:
        if name + ":k" in r:
            row[name]["k"] = r[name + ":k"].hex()
    return row


def a15b_status_open(r: Route) -> None:
    """START until the status hub is open (D_00810131 = D_00810132 = 1)."""
    for _ in range(6):
        r.press("START", 2)
        for _ in range(40):
            r.step(1)
            if r.rows[-1]["t130"][2:6] == "0101":
                r.step(20)
                return
        r.idle(10)
    raise TimeoutError("status hub not opened: " + summary(r.rows[-1]))


def a15b_status_pick(r: Route, lx: int, ly: int) -> None:
    """The hub and the ITEM root select by the stick (the hover byte
    D_00810141 follows it while held): stick, Cross with it held."""
    r.set_pad(0, lx, ly)
    r.step(10)
    r.set_pad(PAD["CROSS"], lx, ly)
    r.step(2)
    r.set_pad(0)
    r.step(50)


SIXTEENTH_SPANS = [
    ("fl758", 0x810758, 0x80),          # every story flag D_00810758..D7
    ("ct818", 0x810818, 0x40),          # the counters past D_008107D8..817 (row "d2")
    ("lk840", 0x810840, 0x20),          # the area lock bytes D_00810840..5F
    ("cc0", 0x810CC0, 0x40),            # D_00810CC0.. (documents, CC3 + id)
    ("hud6e0", 0x8106EC, 0x4),          # after the three locks
]


def decode_sixteenth(r: dict[str, bytes], owners=None) -> dict:
    row = decode_a15b(r, owners=owners)
    row["fl"] = r["fl758"].hex()
    row["ct2"] = r["ct818"].hex()
    row["lk"] = r["lk840"].hex()
    row["cc"] = r["cc0"].hex()
    return row


def use_sixteenth_sampler(r: Route, owners=None) -> None:
    spans = [sp for sp in A19D_SPANS if ":" not in sp[0]] + A15B_EXTRA_SPANS + SIXTEENTH_SPANS
    for _name, _base in (owners or {}).items():
        spans += [(_name + ":h", _base, 0x10), (_name + ":p", _base + 0xB0, 0x10),
                  (_name + ":s", _base + 0x1F0, 0x10), (_name + ":t", _base + 0x2DC, 0x14),
                  (_name + ":c", _base + 0x10, 0x4), (_name + ":r", _base + 0xC0, 0x10),
                  (_name + ":k", _base + 0x30, 0x10)]
    sampler = A01USampler(r.s, spans=spans)
    r.sampler = sampler
    r.now = lambda: decode_sixteenth(sampler.raw(), owners=owners or {})
    r.rows[0] = dict(r.now(), f=0)


def sixteenth_run(r: Route, points, tol: float = 1.2, limit: int = 500, soft: bool = False) -> None:
    """The stick at full tilt through each point; a grab is rocked off.  A point
    not reached fails the beat, unless `soft`: then the walk ends there."""
    for x, z in points:
        for _ in range(limit):
            row = r.rows[-1]
            if row["m1F0"] in A19D_GRABS:
                a19d_rock(r, 200)
                continue
            if math.hypot(row["pos"][0] - x, row["pos"][2] - z) <= tol:
                break
            r.stick_toward(x, z, 1.0)
            r.step(1)
        else:
            if soft:
                break
            raise TimeoutError(f"not reached ({x}, {z}): " + summary(r.rows[-1]))
    r.set_pad(0)


def sixteenth_heal_30(r: Route) -> None:
    """The HEALING page with item 0x1E as its only entry: kind 0, +30 (the cap
    is 60 at infection 100: 002160B0)."""
    a15b_status_open(r)
    a15b_status_pick(r, 0x00, 0x7F)            # ITEM
    a15b_status_pick(r, 0x00, 0x7F)            # ITEM hover 5: HEALING
    r.press("CROSS", 2)
    r.until(lambda row: row["ui"][10:12] == "04", 200)
    r.step(30)
    r.press("LEFT", 2)
    r.step(20)
    r.press("CROSS", 2)
    hp0 = r.rows[-1]["hp"]
    r.until(lambda row: row["hp"] > hp0 + 5, 900)
    r.step(120)
    for _ in range(8):                         # the HEALING page, the ITEM root and the hub stay open
        if r.rows[-1]["ui"][2:4] == "00" and r.rows[-1]["t130"][2:4] == "00":
            break
        r.press("TRIANGLE", 2)
        r.step(30)
    r.until(in_control, 900)
    a13_settle(r, 5)


def l18_use(r: Route, x: float, z: float, yaw: float, pred, tol: float = 0.6, wait: int = 30) -> None:
    """Walk to (x, z), face `yaw`, Cross until `pred`."""
    a19d_go_rock(r, x, z, tol=tol)
    r.set_pad(0)
    r.step(3)
    a13_face(r, yaw, tol=0.08)
    a19_press_until(r, pred, tries=4, wait=wait)


def l18_door(r: Route, x: float, z: float, yaw: float, area: str, tol: float = 0.6) -> None:
    """A door or slider: Use, then the area bytes `area` (a prefix of area4), then control."""
    l18_use(r, x, z, yaw, lambda row: row["spad"][2:4] != "00", tol=tol)
    r.until(lambda row: row["area4"].startswith(area), 3000)
    a19c_until_control(r, 3000)
    a13_settle(r, 5)


def l18_owner_hp(row: dict, name: str) -> int:
    """+0x34 of a sampled owner (its `k` span starts at +0x30)."""
    return struct.unpack_from("<h", bytes.fromhex(row[name]["k"]), 4)[0]


def l18_shoot(r: Route, name: str, limit: int = 40) -> int:
    """R1 held (the lock), Circle every 14 frames until the owner's +0x34 is 0 (a19d_00)."""
    hold = PAD["R1"]
    r.set_pad(hold)
    r.step(20)
    shots = 0
    while l18_owner_hp(r.rows[-1], name) > 0 and shots < limit:
        r.set_pad(hold | PAD["CIRCLE"])
        r.step(2)
        r.set_pad(hold)
        r.step(12)
        shots += 1
        if r.rows[-1]["hp"] <= 0:
            break
    r.set_pad(hold)
    r.step(20)
    r.set_pad(0)
    r.step(20)
    if l18_owner_hp(r.rows[-1], name) > 0:
        raise RuntimeError(name + " not down: " + summary(r.rows[-1]))
    return shots


def l19_climb(r: Route, x: float, z: float, yaw: float, tries: int = 5) -> None:
    """Push to (x, z) against a face, face `yaw`, Cross until the ledge climb (+1F0 8 / 0x10)
    starts; then wait for control on top (0015DF10: a ledge 4.01 < dy <= 32 above the feet)."""
    y0 = r.rows[-1]["pos"][1]
    for _ in range(tries):
        a19d_go_rock(r, x, z, tol=1.0, limit=200)
        r.set_pad(0)
        a13_settle(r, 3)
        a13_face(r, yaw, tol=0.08)
        r.idle(3)
        r.press("CROSS", 2)
        for _ in range(40):
            if r.rows[-1]["m1F0"] in (8, 0x10):
                break
            r.step(1)
        if r.rows[-1]["m1F0"] in (8, 0x10):
            break
    else:
        raise TimeoutError("no ledge climb: " + summary(r.rows[-1]))
    # A ledge above 24 is a hang (+1F0 0x10, state 9): stick forward pulls up (0x11).
    ahead = (r.rows[-1]["pos"][0] + 40 * math.sin(yaw), r.rows[-1]["pos"][2] + 40 * math.cos(yaw))
    for _ in range(600):
        row = r.rows[-1]
        if row["m1F0"] not in (8, 0x10, 0x11) and in_control(row):
            break
        if row["m1F0"] == 0x10:
            r.stick_toward(*ahead, 1.0)
        else:
            r.set_pad(0)
        r.step(1)
    else:
        raise TimeoutError("climb not finished: " + summary(r.rows[-1]))
    r.set_pad(0)
    a13_settle(r, 5)
    if r.rows[-1]["pos"][1] < y0 + 3:
        raise RuntimeError("climb did not rise: " + summary(r.rows[-1]))


A14_OWNERS = {"predA": 0x7A96E0, "predB": 0x7A99D0}   # 00141D20 (cls 2 model 6, +0x34 300); k01_04 nodes


# ---------------------------------------------------------------------------
# Counter pins (Extermination example).  A loaded state runs freely until the emulator's socket
# answers, so a beat recorded from a snapshot starts a varying number of ticks after it.  The
# stand-alone capture groups therefore idled to a fixed main-loop counter ("pin") before their
# first input, so a recording and its replay gave that input on the same tick.  In one
# continuous chain (guided_run_reference/segments.py) a pin means nothing: the chain never
# reloads, and segments.py replaces the pins by no-ops.
# ---------------------------------------------------------------------------


OUT_DMG = ROOT / "build/c10/damage"


DMG_PIN_AFTER = 30     # frames after the source snapshot's main-loop counter
DMG_PIN_AFTER_TITLE = 45   # from the title-menu snapshot (dmg_03's end) a replay started 31 frames late


def dmg_pin(r: Route, beat: str) -> None:
    """Pin the beat's first input to a main-loop counter (as exit_00 does):
    pcsx2_session lets a loaded state run freely until Pine answers, so a
    replay starts up to ~25 frames after the snapshot (31 from the title
    menu); every recording and replay idles (neutral pad) up to the source
    snapshot's counter + 30 (+ 45 from dmg_03's title-menu snapshot)."""
    source = next(b[1] for b in DMG_BEATS if b[0] == beat)
    snap = json.loads((beat_dir(source) / "snapshot.json").read_text())
    pin = snap["main_loop_counter"] + (DMG_PIN_AFTER_TITLE if source == "dmg_03_gameover_timeout"
                                       else DMG_PIN_AFTER)
    if r.rows[-1]["counter"] > pin:
        raise RuntimeError(f"start counter {r.rows[-1]['counter']} is past the pin {pin}")
    r.set_pad(0)
    r.until(lambda row: row["counter"] >= pin, 200)


DMG_BEATS: list[tuple] = []     # [reference copy: 9 damage / death / game-over beats removed]


def beat_source(source: str) -> Path:
    if len(source) == 2 and source.isdigit():
        return slot_path(source)
    return resumable(beat_dir(source) / "state.p2s")


def beat_dir(name: str) -> Path:
    """Output folder of a beat (see _legacy_beat_dir); in fork mode the same
    path under build/fork_refs/ (phase generation) or
    build/startup-reference/fork-states/beats/ (base generation)."""
    d = _legacy_beat_dir(name)
    if FORK:
        rel = d.relative_to(ROOT / "build")
        return (FORK_REFS if GENERATION == "phase" else FORK_STATES / "beats") / rel
    return d


# ---------------------------------------------------------------------------
# Phase lock (fork, phase generation): reproduce the v2.6.3 capture's timeline.
#
# A legacy session loaded its state, ran free until PINE answered, then
# paused: row 0 of every v2.6.3 beat lies 1..12 frames after its source state
# (the trace's first_counter against the source's counter).  The phase-locked
# fork states sit on the same game point with the same frame index and field
# as the v2.6.3 states, so replaying that lead-in with a neutral pad puts
# every fork row on the v2.6.3 row's tick, frame index (= the main-loop
# counter's parity) and field.  The v2.6.3 retry tail (tail_idle_frames) is
# replayed too, so the end snapshot, and the next beat's source, stay in step.

def _legacy_counter(path: Path) -> int | None:
    """Main-loop counter of a v2.6.3 state or beat folder (offline)."""
    from parse_pcsx2_state import extract_zstd_entry
    folder = path.parent
    try:
        if path.name == "state.p2s" and (folder / "snapshot.json").exists():
            return json.loads((folder / "snapshot.json").read_text())["main_loop_counter"]
        return struct.unpack_from("<I", extract_zstd_entry(path, "Scratchpad.bin"), 0x3B64)[0]
    except (OSError, KeyError, ValueError):
        return None


def _legacy_phase_at(path: Path) -> dict | None:
    """Frame index / field / counter of a v2.6.3 state or beat snapshot (offline)."""
    from parse_pcsx2_state import extract_zstd_entry
    try:
        if path.name == "state.p2s" and (path.parent / "eeMemory.bin").exists():
            ee = (path.parent / "eeMemory.bin").read_bytes()
            sp = (path.parent / "scratchpad.bin").read_bytes()
        else:
            ee = extract_zstd_entry(path, "eeMemory.bin")
            sp = extract_zstd_entry(path, "Scratchpad.bin")
    except (OSError, KeyError, ValueError):
        return None
    return {"frame_index": ee[FRAME_INDEX], "field": ee[FRAME_INDEX + 8],
            "counter": struct.unpack_from("<I", sp, 0x3B64)[0]}


def legacy_source_state(source: str) -> Path:
    if len(source) == 2 and source.isdigit():
        return SSTATES / f"{SERIAL}.{source}.p2s"
    return _legacy_beat_dir(source) / "state.p2s"


# The v2.6.3 references are cached in build/fork_refs/legacy_refs.json, so the
# phase lock keeps working once the user's v2.6.3 slots go to the Trash with
# the app (`route_capture.py legacy-refs` fills the cache for every group).
LEGACY_REFS = FORK_REFS / "legacy_refs.json"


def _legacy_cache() -> dict:
    try:
        return json.loads(LEGACY_REFS.read_text())
    except (OSError, ValueError):
        return {}


def _legacy_cache_put(section: str, key: str, value: dict) -> None:
    c = _legacy_cache()
    if c.get(section, {}).get(key) == value:
        return
    c.setdefault(section, {})[key] = value
    c["what"] = ("v2.6.3 capture facts the fork's phase lock needs (lead-in, tail, row counters, "
                 "phase at the source and end states), cached before the v2.6.3 slots are retired")
    _write_json_atomic(LEGACY_REFS, c)


def legacy_slot_phase(slot: str) -> dict | None:
    """Frame index / field / counter and save PC of a v2.6.3 user slot, as
    stored in the slot (cached; see legacy_slot_loop_top_phase for the phase
    a session from it starts on)."""
    path = SSTATES / f"{SERIAL}.{slot}.p2s"
    if path.exists():
        ph = _legacy_phase_at(path)
        pc = _legacy_save_pc(path)
        if ph is not None:
            if pc is not None:
                ph["pc"] = hex(pc)
            _legacy_cache_put("slots", slot, ph)
            return ph
    return _legacy_cache().get("slots", {}).get(slot)


def legacy_reference(name: str, source: str) -> dict | None:
    """The v2.6.3 capture of a beat: lead-in, tail and the phase rule of its
    rows (frame index = counter parity; field = frame index ^ the pairing at
    its source state, valid while no iteration takes two vsyncs).  Served
    from build/fork_refs/legacy_refs.json when the v2.6.3 files are gone."""
    ref = _legacy_reference(name, source)
    if ref is not None:
        _legacy_cache_put("beats", name, ref)
        return ref
    return _legacy_cache().get("beats", {}).get(name)


def _legacy_reference(name: str, source: str) -> dict | None:
    trace = _legacy_beat_dir(name) / "trace.json"
    src = legacy_source_state(source)
    if not trace.exists() or not src.exists():
        return None
    doc = json.loads(trace.read_text())
    src_counter = _legacy_counter(src)
    if src_counter is None:
        return None
    ph_src = _legacy_phase_at(src)
    ph_end = _legacy_phase_at(_legacy_beat_dir(name) / "state.p2s")
    ref = {"trace": str(trace.relative_to(ROOT)), "source_state": str(src.relative_to(ROOT)),
           "source_counter": src_counter, "first_counter": doc["first_counter"],
           "last_counter": doc["last_counter"], "frames": doc["frames"],
           "lead_in": doc["first_counter"] - src_counter, "tail": doc.get("tail_idle_frames") or 0,
           "source_phase": ph_src, "end_phase": ph_end,
           "counters": [r["counter"] for r in doc["rows"]]}
    if ph_src is not None:
        ref["pairing_source"] = ph_src["frame_index"] ^ ph_src["field"]
    if ph_end is not None:
        ref["pairing_end"] = ph_end["frame_index"] ^ ph_end["field"]
    return ref


def legacy_row_phase(ref: dict, i: int) -> tuple[int, int | None]:
    """(frame index, field or None) of v2.6.3 row i, derived from its counter."""
    fi = ref["counters"][i] & 1
    pairing = ref.get("pairing_source")
    if pairing is None or pairing != ref.get("pairing_end"):
        return fi, None                 # the pairing changed inside the beat: field unknown per row
    return fi, fi ^ pairing


def phase_report(rows: list[dict], ref: dict | None) -> dict:
    """Per beat: the fork rows' phase against the v2.6.3 rows' (by row index)."""
    out = {"row0": {"fi": rows[0].get("fi"), "fld": rows[0].get("fld"), "vs": rows[0].get("vs"),
                    "counter": rows[0]["counter"]},
           "last": {"fi": rows[-1].get("fi"), "fld": rows[-1].get("fld"), "vs": rows[-1].get("vs"),
                    "counter": rows[-1]["counter"]}}
    if ref is None:
        out["legacy"] = None
        return out
    n = min(len(rows), len(ref["counters"]))
    fi_eq = fld_eq = fld_known = 0
    first_diff = None
    for i in range(n):
        lfi, lfld = legacy_row_phase(ref, i)
        ok = rows[i].get("fi") == lfi
        fi_eq += ok
        if lfld is not None:
            fld_known += 1
            okf = rows[i].get("fld") == lfld
            fld_eq += okf
            ok = ok and okf
        if not ok and first_diff is None:
            first_diff = {"row": i, "fork": [rows[i].get("fi"), rows[i].get("fld")], "legacy": [lfi, lfld]}
    out["legacy"] = {"rows_compared": n, "frame_index_equal": fi_eq, "field_known": fld_known,
                     "field_equal": fld_eq, "first_difference": first_diff,
                     "lead_in": ref["lead_in"], "tail": ref["tail"],
                     "counter_offset": rows[0]["counter"] - ref["counters"][0]}
    return out


# The v2.6.3 user slots were saved with the emulator's save hotkey, inside a
# main-loop iteration: all 12 (01..04, 06, 07, 08, 11..15) hold the EE PC
# 0x1AAFF0, the first instruction of the main loop's vsync wait (cpuRegs.pc,
# read offline by _legacy_save_pc; checked 2026-10-10).  That iteration's
# world update (its rand() calls, fan timers, the player's clock, the actor
# sway) had run, but the frame-index toggle, the vsync ISR and the main-loop
# counter increment had not.  A legacy session's first lead-in "frame" from
# such a slot therefore ran only the rest of that iteration (no world update),
# and its first loop top has the slot's game state with the frame index and
# field flipped.  Route snapshots (v2.6.3 and fork) are saved at the loop top
# 0x1AAF28 and need no correction.
#
# The fork state that matches a user slot is that first loop top: the same
# game state (rand() state and player clock included) with the slot's frame
# index and field flipped (legacy_slot_loop_top_phase), and the lead-in from
# it is one frame shorter (slot_start).  Measured 2026-10-10 on route 01:
# v2.6.3 makes 22 rand() calls between slot 04 and row 0 (2 counter steps), a
# fork loop-top state 44 with the full lead-in.  With slot04_first_control
# (counter 3300, frame index 0, field 1) and a lead-in of 1, route 01 equals
# the v2.6.3 trace in every row field (517 of 517 rows, the owner nodes and
# the player's clock included), in frame index and field on every row, and in
# the rand() state at its end.  The phase generation of 2026-10-09 (counter
# 3299, the slot's stored (1, 0) at a loop top, skip-at-40 boot) with the full
# lead-in matched the frame index and field but ran one world update ahead;
# fork_states.py now locks the phase generation to the loop-top phase.

VSYNC_WAIT_PC = 0x001AAFF0
LOOP_TOP_PC = 0x001AAF28


def _legacy_save_pc(path: Path) -> int | None:
    """EE PC stored in a v2.6.3 save state (offline).  PCSX2's internal
    structures hold the 'cpuRegs' freeze tag (32 bytes), then 32 128-bit
    GPRs, HI, LO, the 32 CP0 words, sa, IsDelaySlot and pc: pc lies 712 bytes
    after the tag (CP0 EPC, 632 after it, holds the vsync interrupt's return
    address, which is the vsync wait in every state).  The tag's position
    depends on the header: states of a session booted with -elf carry the
    ELF path (slots 01..04 and 15), the others do not."""
    from parse_pcsx2_state import extract_zstd_entry
    try:
        blob = extract_zstd_entry(path, "PCSX2 Internal Structures.dat")
    except (OSError, KeyError, ValueError):
        return None
    i = blob.find(b"cpuRegs\0")
    if i < 0 or i + 716 > len(blob):
        return None
    return struct.unpack_from("<I", blob, i + 712)[0]


def legacy_slot_loop_top_phase(slot: str) -> dict:
    """Frame index and field at the first loop top a v2.6.3 session reached
    after loading user slot `slot` (the stored ones flipped when the slot was
    saved at the vsync wait, as all 12 were), with the slot's save point."""
    ph = legacy_slot_phase(slot)
    if ph is None:
        raise RuntimeError(f"no cached v2.6.3 phase for slot {slot} (route_capture.py legacy-refs)")
    pc = ph.get("pc")
    if pc is None:
        raise RuntimeError(f"slot {slot}: no save PC in the cache (route_capture.py legacy-refs while "
                           "the slot file exists)")
    mid = int(pc, 16) == VSYNC_WAIT_PC
    flip = 1 if mid else 0
    return {"frame_index": ph["frame_index"] ^ flip, "field": ph["field"] ^ flip,
            "saved_at": "vsync_wait" if mid else hex(int(pc, 16)), "stored": ph,
            "lead_in_correction": -1 if mid else 0}


def slot_start(slot: str) -> tuple[Path, int]:
    """(fork state, lead-in correction) for a beat or point that starts from
    v2.6.3 user slot `slot`: the fork-states manifest's state (phase
    generation first, then base) whose frame index and field are the slot's
    loop-top phase (legacy_slot_loop_top_phase), and the correction to the
    v2.6.3 lead-in (-1 for a slot saved at the vsync wait)."""
    want = legacy_slot_loop_top_phase(slot)
    target = (want["frame_index"], want["field"])
    tried = []
    for gen in ("phase", "base"):
        try:
            st = fork_state(slot, gen)
        except KeyError:
            continue
        ph = _legacy_phase_at(st)
        tried.append((gen, ph))
        if ph and (ph["frame_index"], ph["field"]) == target:
            return st, want["lead_in_correction"]
    raise RuntimeError(f"slot {slot}: no fork state with the loop-top frame index / field {target}; "
                       f"tried {tried}")


# ---------------------------------------------------------------------------
# v2.6.3 input corrections (fork, phase generation, phase lock; 2026-10-10).
#
# Sometimes the game's pad read returns nothing for one frame: the processed
# pad block 0x810E40 shows held 0, raw sticks 7F 7F 7F 7F and its byte +0x17
# cleared, between rows that read the input normally.  It happens in both
# emulators, on different frames (no rumble, no input change near it).  A
# v2.6.3 recording that has one is reproduced in the fork by sending, on the
# frame the v2.6.3 game read nothing, a neutral pad: the game then reads what
# v2.6.3's read.  The policy's inputs stay as the policy set them (`inputs` in
# trace.json); only what reaches the emulator changes.  Every input of a
# route beat reaches the game's pad block 3 frames after it is set (row f + 3),
# in both emulators.
#
# Only corrections a v2.6.3 recording proves are listed:
#   - a pad reading in the trace (the aim, exit, dmg, br and opt samplers trace
#     held/pressed, the dmg/br/opt ones the whole pad block): a row whose read is
#     neutral while the inputs set 3 frames earlier, and the rows around it, are
#     not.  Of the 47 v2.6.3 traces with a pad reading, one has such a row
#     (br_11 row 1031); every other row of all 47 follows the inputs at
#     latency 3.  (The fork recordings of 2026-10-10 00:24 had 7 such rows in
#     aim_05, 06, 07, 09, dmg_01 and br_09: the fork's own dropouts, which did
#     not recur on a re-run; route_lanes.py retries a beat with one.)
#     docs/PCSX2_FORK.md, "Pad read dropouts".
#   - no pad reading (the main route and level samplers): an open-loop replay
#     of the v2.6.3 inputs, or the closed-loop beat itself, with the correction
#     reproduces the v2.6.3 recording's traced rows and its end rand() state,
#     and without it does not (receipts in build/fork_diverge_a04/ and
#     build/fork_padfix/).  Level beats often have a late first input: the
#     input set at f0 reached the v2.6.3 game 1 to 5 frames late (a v2.6.3
#     latency at session start; the fork reads it on row 3).  Two entries
#     (a01r_01, a02_02) are proven up to a later difference of another cause,
#     named in their evidence.
# kind "drop": neutral pad for `frames` frames from beat frame f (read at row
#   f + 3); kind "late": the input the policy set at beat frame f reaches the
#   game `frames` frames late.
NEUTRAL_PAD = (0, 0x7F, 0x7F)
V263_PAD_CORRECTIONS: dict[str, list[dict]] = {
    "13_east_tower": [
        {"kind": "drop", "f": 130, "frames": 1,
         "evidence": "replaying the older recording's inputs with one neutral frame at f130: every row and "
                     "the end rand() state equal; with no insert, or the insert a frame later, rows differ"}],
    "a01_01_tunnel": [
        {"kind": "late", "f": 0, "frames": 2,
         "evidence": "the beat's first stick input (f0) delayed 2 frames: every row equal; undelayed the "
                     "player's clip differs from row 3"}],
    # [reference copy: 3 more entries removed; the evidence texts are shortened]
}
PAD_CORRECTIONS = True              # --no-pad-corrections turns the table off
PHASE_CORRECTION = False            # --phase-correction: one frame more when row 0's phase is off (run_beat)


def v263_pad_corrections(name: str) -> list[dict] | None:
    """Fresh copies of the beat's corrections (fork phase mode with the phase
    lock only), or None."""
    if not (FORK and GENERATION == "phase" and PHASE_LOCK and PAD_CORRECTIONS):
        return None
    cs = V263_PAD_CORRECTIONS.get(name)
    return [dict(c) for c in cs] if cs else None


def recorded_lead_in(name: str) -> int:
    """Frames the recorded capture of `name` ran between its source state and
    row 0 (fork phase generation: the replayed v2.6.3 lead-in; 0 otherwise).
    Tools that re-drive a recorded beat and compare rows step these first."""
    path = beat_dir(name) / "trace.json"
    if not path.exists():
        return 0
    return int(json.loads(path.read_text()).get("lead_in_frames") or 0)


def _write_json_atomic(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, indent=1) + "\n")
    tmp.replace(path)


def _rel(path: Path) -> str:
    """A path for manifests: repo-relative, or absolute outside the repo (a
    route_lanes.py --out-root repeat in scratch)."""
    try:
        return str(Path(path).resolve().relative_to(ROOT))
    except ValueError:
        return str(Path(path).resolve())


def record_phase_beat(name: str, source: str, out: Path, meta: dict, rows: list[dict],
                      session) -> None:
    """Phase generation: the set manifest in build/fork_refs/<set>/manifest.json
    and the state's hard link in fork-states/phase/beats/<path> (registered by
    fork_states.py manifest)."""
    import hashlib
    rel = out.relative_to(FORK_REFS)
    link_dir = FORK_PHASE_BEATS / rel
    link_dir.mkdir(parents=True, exist_ok=True)
    for f in ("state.p2s", "snapshot.json"):
        dst = link_dir / f
        if dst.exists() or dst.is_symlink():
            dst.unlink()
        if f == "state.p2s":
            dst.hardlink_to(out / f)        # same file, no copy (both under build/)
        else:
            shutil.copyfile(out / f, dst)
    (link_dir / "beat.json").write_text(json.dumps(
        {"beat": name, "source": source, "folder": _rel(out), "what": meta.get("what"),
         "frames": meta.get("frames"), "phase": meta.get("phase")}, indent=1) + "\n")
    set_dir = out.parent
    mpath = set_dir / "manifest.json"
    m = json.loads(mpath.read_text()) if mpath.exists() else {}
    m.setdefault("what", "fork re-recording of a v2.6.3 capture set (route_capture.py --emulator fork "
                         "--generation phase); rows carry fi (D_00810E80), fld (D_00810E88), vs "
                         "(game vsync) and counter; docs/PCSX2_FORK.md")
    m["set"] = _rel(set_dir)
    m["legacy_set"] = str(_legacy_beat_dir(name).parent.relative_to(ROOT))
    hello = getattr(session, "hello", {}) or {}
    m.setdefault("beats", {})[name] = {
        "folder": _rel(out), "source": source,
        "source_state": meta.get("source_state"), "state_link": _rel(link_dir / "state.p2s"),
        "state_sha256": hashlib.sha256((out / "state.p2s").read_bytes()).hexdigest(),
        "frames": meta.get("frames"), "first_counter": rows[0]["counter"], "last_counter": rows[-1]["counter"],
        "lead_in": meta.get("lead_in_frames"), "tail": meta.get("tail_idle_frames"),
        "phase": meta.get("phase"), "fork_rev": hello.get("rev"), "fork_hash": hello.get("hash"),
        "recorded": time.strftime("%Y-%m-%d %H:%M:%S")}
    _write_json_atomic(mpath, m)


def fork_build() -> dict:
    """The fork repository's HEAD (the build the manifests name)."""
    import subprocess
    from pcsx2_session import FORK_REPO
    try:
        head = subprocess.run(["git", "-C", str(FORK_REPO), "rev-parse", "HEAD"], capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        head = None
    return {"repo": str(FORK_REPO), "head": head}


def note_fork_set(set_dir: Path, what: str, item: str, meta: dict) -> None:
    """manifest.json of a fork capture set that is not a beat set (census
    passes, load-wait probes): what ran, from which chain, with which build,
    when.  One entry per item, rewritten when the item is run again."""
    path = Path(set_dir) / "manifest.json"
    m = json.loads(path.read_text()) if path.exists() else {}
    m.update(what=what, set=_rel(set_dir), emulator="fork", generation=GENERATION,
             chain=_rel(beat_dir("00_panel_no_battery").parent), fork=fork_build())
    m.setdefault("items", {})[item] = dict(meta, recorded=time.strftime("%Y-%m-%d %H:%M:%S"))
    _write_json_atomic(path, m)


def _legacy_beat_dir(name: str) -> Path:
    """Output folder of a beat.
    [reference copy: the original mapped about 30 beat-name prefixes (one per level or capture
    group) to their own folders; two stay as the pattern.]"""
    if name.startswith("dmg_"):                 # DAMAGE capture group
        return OUT_DMG / name
    return (OUT_A01 if name.startswith("a01_") else OUT) / name


def resumes(state: Path, log_dir: Path) -> bool:
    """A snapshot is only useful if a later session can load it and reach the
    frame boundary.  Some snapshots cannot (the loaded game never returns to
    the main-loop top within the step timeout)."""
    try:
        with open_session(resumable(state), log_dir=log_dir, attempts=2) as s:
            s.step(2)
        return True
    except (RuntimeError, TimeoutError, OSError, EOFError) as exc:
        print(f"snapshot {state} does not resume: {exc}", flush=True)
        return False
    finally:
        if not FORK:
            shutil.rmtree(OUT / "_resume", ignore_errors=True)


def run_beat(name: str, source: str, fn, tries: int = 4) -> None:
    """Capture one beat.  The snapshot is verified to resume; if it does not,
    the beat is captured again with extra idle frames before the snapshot.
    Fork, phase generation: the v2.6.3 capture's lead-in and tail are replayed
    first (see "Phase lock" above) and the phase of every row is reported
    against the v2.6.3 rows."""
    base = beat_dir(name).parent
    phase_mode = FORK and GENERATION == "phase"
    ref = legacy_reference(name, source) if phase_mode else None
    lead_in = ref["lead_in"] if (ref and PHASE_LOCK) else 0
    tail0 = ref["tail"] if (ref and PHASE_LOCK) else 0
    slot_fix = phase_mode and bool(ref) and PHASE_LOCK and len(source) == 2 and source.isdigit()
    if slot_fix:
        slot_state, slot_delta = slot_start(source)
        lead_in += slot_delta
    for attempt in range(tries):
        tail = tail0 + 23 * attempt
        src = slot_state if slot_fix else beat_source(source)
        try:
            with open_session(src, log_dir=base / "logs" / name) as s:
                if lead_in:
                    # the pad stays as the session left it (cleared), as in the v2.6.3
                    # session's free-running frames: an explicit neutral pad here
                    # (sticks 0x7F) made beat 02 leave the v2.6.3 path at frame 90
                    s.step(lead_in)
                correction = 0
                if phase_mode and ref and PHASE_LOCK:
                    # Phase correction (opt-in since 2026-10-10, --phase-correction): when
                    # the fork chain left the v2.6.3 timeline a whole tick in an earlier beat
                    # (before the pad corrections: route 13), frame index and field both
                    # differ at row 0 and one more neutral frame restores both (the game tick
                    # is then one later).  But a load that takes an odd number of extra frames
                    # on the fork (a01_07's AREA00 load, dmg_03's game-over screen) flips the
                    # frame index and the field for every later beat with the game tick
                    # unchanged, and the extra frame then put a00_03 and a00_04 a tick off
                    # the v2.6.3 game state.  The phase cannot tell the two apart, so the
                    # default keeps the game tick (the rows' fi / fld then differ from the
                    # v2.6.3 rows, and phase_report says so).  Row 0's field follows the
                    # pairing at the source state (legacy_row_phase gives None when the
                    # v2.6.3 beat changes the pairing later).
                    want_fi, want_fld = legacy_row_phase(ref, 0)
                    if want_fld is None and ref.get("pairing_source") is not None:
                        want_fld = want_fi ^ ref["pairing_source"]
                    b = s.read(FRAME_INDEX, 12)
                    if PHASE_CORRECTION and b[0] != want_fi and (want_fld is None or b[8] != want_fld):
                        s.step(1)
                        correction = 1
                r = Route(s)
                r.pad_fix = v263_pad_corrections(name)
                r.begin()
                try:
                    meta = fn(r)
                    if tail:
                        r.idle(tail)
                except Exception as exc:
                    fail = base / "_failed" / name
                    fail.mkdir(parents=True, exist_ok=True)
                    (fail / "trace.json").write_text(json.dumps(
                        {"error": repr(exc), "inputs": r.inputs, "rows": r.rows}, separators=(",", ":")))
                    raise
                meta["source"] = source
                meta["tail_idle_frames"] = tail
                if FORK:
                    meta["emulator"] = "fork"
                    meta["generation"] = GENERATION
                    meta["source_state"] = str(src)
                if phase_mode:
                    meta["lead_in_frames"] = lead_in + correction
                    meta["phase_correction_frames"] = correction
                    if slot_fix:
                        meta["slot_lead_in_correction"] = slot_delta
                    meta["phase_lock"] = bool(ref and PHASE_LOCK)
                    if r.pad_fix is not None:
                        meta["v263_pad_corrections"] = r.pad_fix
                    meta["phase"] = phase_report(r.rows, ref)
                    meta["frames"] = r.frame_index
                out = r.save(name, meta)
                if phase_mode:
                    record_phase_beat(name, source, out, meta, r.rows, s)
        finally:
            if not FORK:
                shutil.rmtree(OUT / "_resume", ignore_errors=True)
        if resumes(out / "state.p2s", base / "logs" / (name + "_check")):
            print(name, "->", out, r.frame_index, "frames;", summary(r.rows[-1]), flush=True)
            return
    raise RuntimeError(f"{name}: no resumable snapshot after {tries} captures")


def script_ptr(owner: dict) -> int:
    return struct.unpack_from("<I", bytes.fromhex(owner["s1F0"]), 8)[0]


def events(doc: dict, owners=None) -> list[str]:
    """Compact change log of one beat trace: one line per tick on which any watched field
    changed, naming only the fields that changed.  `owners` defaults to the first level's OWNERS.
    [reference copy: the event keys of the removed sampler groups are trimmed.]"""
    owners = OWNERS if owners is None else owners
    out: list[str] = []
    prev = None
    for row in doc["rows"]:
        f = row["f"]
        cur = {
            "sel3B8D": row["spad"][2:4], "3B91": row["spad"][10:12], "3B92": row["spad"][12:14],
            "action": row["m1F0"], "state5": row["p5"], "clip": row["clip"], "b2F3": row["b2F3"],
            "cam+4": row["cam_mode"][:2], "msg": row["msg"][:2] + "/" + row["msg"][16:24],
            "bars": row["screen"][:2], "fade": row["fade"][:8], "ui": row["ui"][2:12],
            "req": row["req"], "power": row["power"], "story790": row.get("story790", ""),
            "charge": row["charge"], "item1B": row["battery_item"], "area": row["area"],
        }
        for name in owners:
            o = row.get(name)
            if o:
                cur[name] = (o["h"][8:10], hex(script_ptr(o)))
        if row.get("d2"):
            cur["8107D8"] = row["d2"][:2]
            cur["810813"] = row["d2"][0x3B * 2:0x3B * 2 + 2]
        if "hp" in row:                     # later-level rows only (the first level's rows have no "hp")
            for key in A01_EVENT_KEYS:
                cur[key] = row[key]
            for key in A00_EVENT_KEYS:          # AREA00 rows only
                if key in row:
                    cur[key] = row[key]
            # [reference copy: seven more per-group key tuples and five per-sampler key functions]
        if prev is not None:
            diff = [f"{k}={cur[k]}" for k in cur if cur[k] != prev.get(k)]
            if diff:
                out.append(f"f{f} c{row['counter']}: " + " ".join(diff))
        prev = cur
    return out


def _term_to_interrupt(signum, frame):
    """SIGTERM ends a run like Ctrl-C: the sessions close (emulator shut down,
    scratch removed, run lock released) instead of leaving them behind."""
    raise KeyboardInterrupt(f"signal {signum}")


if __name__ == "__main__":
    # [reference copy: the original also ran 28 opt-in beat groups from here (one `<group>_selected`
    # call per group in `run`, `events`, `verify` and `legacy-refs`); only BEATS is left.]
    import signal
    signal.signal(signal.SIGTERM, _term_to_interrupt)
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["identify", "probe", "run", "events", "verify", "legacy-refs"])
    ap.add_argument("--beats", default="all")
    ap.add_argument("--state", default="04")
    ap.add_argument("--frames", type=int, default=10)
    add_emulator_args(ap)
    a = ap.parse_args()
    apply_emulator_args(a)
    if a.command == "probe":
        with open_session(slot_path(a.state)) as s:
            r = Route(s)
            r.begin()
            t0 = time.monotonic()
            r.idle(a.frames)
            print(summary(r.rows[-1]), f"{(time.monotonic() - t0) / a.frames * 1000:.1f} ms/frame")
    elif a.command == "run":
        wanted = None if a.beats == "all" else set(a.beats.split(","))
        for name, source, fn in BEATS:
            if wanted is None and name in OPT_IN_BEATS:
                continue
            if wanted is None or name in wanted or name[:2] in wanted:
                run_beat(name, source, fn)
        if FORK and GENERATION == "phase":
            import fork_states                          # register the new states (both generations)
            fork_states.cmd_manifest(None)
    elif a.command == "events":
        chosen = [b for b in BEATS if a.beats == "all" or b[0][:2] in a.beats.split(",")]
        for name, _source, _fn in chosen:
            path = beat_dir(name) / "trace.json"
            if not path.exists():
                continue
            doc = json.loads(path.read_text())
            print(f"== {name}: {doc['frames']} frames, counters {doc['first_counter']}..{doc['last_counter']}")
            print("   inputs:", [i for i in doc["inputs"] if i["buttons"]])
            print("   teleports:", doc["teleports"])
            for line in events(doc, OWNERS):
                print("  ", line)
    elif a.command == "legacy-refs":
        # every group, offline: cache the v2.6.3 facts the phase lock needs
        groups = [BEATS]
        allb = {}
        for g in groups:
            for b in g:
                allb[b[0]] = b
        slots = {sl: legacy_slot_phase(sl) for sl in ("01", "02", "03", "04", "06", "07", "08", "11", "12",
                                                       "13", "14", "15")}
        n = sum(1 for name, source, _fn in allb.values() if legacy_reference(name, source) is not None)
        print(f"{n} of {len(allb)} beats and {sum(1 for v in slots.values() if v)} slots cached in {LEGACY_REFS}")
    elif a.command == "identify":
        # Extermination example: what each user save slot holds, read offline from the save state.
        from parse_pcsx2_state import extract_zstd_entry
        for path in sorted(SSTATES.glob(f"{SERIAL}.*.p2s")):
            ee = extract_zstd_entry(path, "eeMemory.bin")
            sp = extract_zstd_entry(path, "Scratchpad.bin")
            p = ee[PLAYER:PLAYER + 0x300]
            roger = ee[0x7A8830:0x7A8830 + 0x200]
            info = {
                "counter": struct.unpack_from("<I", sp, 0x3B64)[0], "spad3B8C": sp[0x3B8C:0x3B94].hex(),
                "area": ee[0x810700:0x810702].hex(),
                "pos": [round(v, 2) for v in struct.unpack_from("<3f", ee, 0x810350)],
                "yaw": round(f32(p, 0xC4), 4), "action": p[0x1F0], "b2F3": p[0x2F3],
                "clip": struct.unpack_from("<h", p, 0x20C)[0], "ui": ee[0x810130:0x810138].hex(),
                "req": ee[0x8106B0:0x8106BA].hex(), "power": hex(ee[0x81084C]),
                "story790": ee[0x810790:0x810794].hex(), "8107D8": hex(ee[0x8107D8]),
                "810813": hex(ee[0x810813]), "item1B": ee[0x810C7F],
                "charge": struct.unpack_from("<H", ee, 0x810CB2)[0],
                "battery_owner_state": ee[0x7A5640 + 4], "panel": ee[0x7AA590:0x7AA590 + 12].hex(),
                "elevator": ee[0x7AA880:0x7AA880 + 12].hex(),
                "roger_script": hex(struct.unpack_from("<I", roger, 0x1F8)[0]),
            }
            print(path.name.split(".")[-2], json.dumps(info))
    elif a.command == "verify":
        chosen = [b for b in BEATS if a.beats == "all" or b[0][:2] in a.beats.split(",")]
        for name, _source, _fn in chosen:
            state = beat_dir(name) / "state.p2s"
            if state.exists():
                ok = resumes(state, beat_dir(name).parent / "logs" / (name + "_check"))
                print(name, "resumes" if ok else "DOES NOT RESUME", flush=True)
