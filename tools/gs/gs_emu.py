"""gs_emu.py - the one seam between the GS conformance tools and the emulator session.

Origin: new for this library. It replaces the calls the conformance tools made into
        <decomp>/tools/route_capture.py @ 61be81f3 (open_session, slot_path, FORK,
        add_emulator_args, apply_emulator_args), a 12,000-line game-specific driver that
        was not copied.
Status: needs-config (untested on a second game; written for the library, never run).
        The session class it opens (pcsx2_session.ForkSession) was adapted to the general
        fork's client 23474dc19 (version 0.8.0); nothing here names the fork's paths or variables:
        files a tool wants come from the session's `root` (the client's write root), and the
        session's failures are pcsx2_session.TransportError (EmulatorBusyError: wait or halt;
        EmulatorGoneError: open a new session), never a game condition.  Not run against an emulator.
Adapt:  [tool.gs_conformance] source_state in ps2project.toml, and open_session() below if
        your emulator session class is not tools/emulator/pcsx2_session.ForkSession.

What the conformance harness needs from a session object `s` (all of it used in
gs_conformance.py):
  s.debug.call({...})        DebugServer-style commands: evaluate "pc", set_breakpoint,
                             remove_breakpoint, set_pc, read_registers, write_register
  s._resume_to_boundary()    resume until the next stop (a breakpoint or a frame boundary)
  s.read(addr, n) / s.u32(addr) / s.write(addr, data)     EE memory
  s.snapshot(folder, slot=None) -> dict                   a save state whose GS freeze
                             lands in <folder>/gs.bin (4 MiB local memory inside)
The session must run the emulator's SOFTWARE renderer (only it leaves the drawn pixels in
GS local memory) with VU1 on the EE thread (multi-threaded VU1 made GS memory at a loop
top differ between runs of identical EE state: knowledge/ps2/gs_conformance_method.md).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _p in (HERE.parent / "common", HERE.parent / "emulator"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

# True: the session launches its own scratch configuration with the software renderer
# (the debugging fork's ForkSession does).  False: a stock emulator whose live ini must be
# switched by hand; gs_conformance.require_software_renderer() then checks that ini.
FORK = True
MTVU = False
STATE_OVERRIDE: Path | None = None


def config():
    """The [tool.gs_conformance] table and the project (see tools/common/ps2project.py)."""
    from ps2project import load
    project = load()
    return project, project.tool("gs_conformance")


def source_state() -> Path:
    """The save state every capture session starts from: any state in which the game
    runs its normal main loop (the tests' packets do not depend on the game frame)."""
    if STATE_OVERRIDE is not None:
        return STATE_OVERRIDE
    project, tool = config()
    if "source_state" not in tool:
        raise SystemExit("ps2project.toml: [tool.gs_conformance] source_state is missing "
                         "(a save state with the game in its main loop)")
    p = Path(tool["source_state"])
    return p if p.is_absolute() else project.root / p


def add_emulator_args(ap: argparse.ArgumentParser) -> None:
    """Options shared by the capture tools (they go before the subcommand)."""
    ap.add_argument("--state", type=Path, default=None,
                    help="save state to start from (default: [tool.gs_conformance] source_state)")
    ap.add_argument("--stock", action="store_true",
                    help="a stock emulator whose ini was switched to the software renderer by hand "
                         "([tool.gs_conformance] live_ini is then checked before a capture)")
    ap.add_argument("--mtvu", choices=["off", "on"], default="off",
                    help="VU1 on its own thread (default off: GS memory at a stop is then reproducible)")


def apply_emulator_args(a) -> None:
    global FORK, MTVU, STATE_OVERRIDE
    FORK = not getattr(a, "stock", False)
    MTVU = getattr(a, "mtvu", "off") == "on"
    STATE_OVERRIDE = getattr(a, "state", None)


def open_session(log_dir: Path):
    """A context manager yielding the session.  Assumes the session module that
    tools/emulator provides (pcsx2_session.ForkSession: hidden, scratch data that the
    launcher removes at shutdown, the write root under the project's keep root, the run
    lock, software renderer); change this function for another driver."""
    import pcsx2_session  # tools/emulator (owned by the emulator tooling, not this folder)
    if hasattr(pcsx2_session, "FORK_MTVU"):
        pcsx2_session.FORK_MTVU = MTVU
    return pcsx2_session.ForkSession(source_state(), log_dir=log_dir)
