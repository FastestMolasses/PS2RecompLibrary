#!/usr/bin/env python3
"""pcsx2_session.py - drive the ORIGINAL game in a debugging PCSX2 build, frame by frame.

Origin: <decomp>/tools/pcsx2_session.py @ 59061b1e
Status: needs-config (untested on a second game); adapted to the general fork's client
        23474dc19 (version 0.8.0: keep root, instance root from the client, profile
        check, timing model, busy/gone) and, for the configuration fingerprint only,
        to 86b653378 (version 0.10.0).  Run against the emulator at 484716df6 (0.11.0)
        BIOS-only (test_pcsx2_session_fork.py --bios: launch, run lock, keep root,
        hello, fingerprint, vsync runs, PINE, an input log and its replay, close); not
        run with a game since the adaptation (step(), snapshot(), the profile check
        against a disc).  Ported by hand from the origin's move to another emulator
        base (2026-12-06; not run here): the configuration is `emu_config` (it was
        `config`, which hid GuidedSession.config()), fork_identity, the save-version
        check before and after the launch, recorded_path, regenerated twins
        ([emulator] regenerated_trees), emulator_running() by process name, snapshot
        moves its files and the state's side file out of the write root
Adapt:  fill [emulator] in ps2project.toml (the fork paths, bios_dir, profile; see
        README.md "Config keys") and write the game's profile file (the fork's
        agent/docs/PROFILES.md).  The debugging fork's own Python package `pcsx2dbg`
        (MIT, shipped inside the fork repo, never copied into this library) must be
        reachable at [emulator] fork_python: this file only wraps it.

Lockstep evidence for a native port: load a save state, advance exactly one
main-loop frame at a time with a chosen pad state, read EE memory between
frames, and snapshot the full machine (eeMemory, GS, scratchpad and the
displayed field) at chosen frames.

Two backends share one API (step, pad, read, write, snapshot, frames_stepped):

  * ForkSession (the default) - the agent-debug PCSX2 fork, launched through
    the fork's `pcsx2dbg` launcher: hidden, on scratch data, under the run
    lock, with a lease.  A frame step is one `run {until: {ticks: 1}}` (or one
    `step_ticks` transaction) with the fork's "tick PC" at the main-loop top.
    `ForkSession(None, bios_only=True)` boots the BIOS alone (no game, ISO or
    profile needed; run_vsyncs() instead of step()): the smallest live check.
    Files (fork 0.7.0+): the emulator's data folder with the BIOS copies is
    disposable scratch, removed by the fork's launcher at shutdown; what the
    emulator writes on request lands in the instance's write root under the
    KEEP ROOT ([emulator] keep_root / $PCSX2_AGENT_KEEP), which no tool
    deletes.  The write root is always taken from the client
    (ForkSession.root), never built from the scratch folder.
  * OriginalSession - a stock PCSX2 build that has PINE plus a v1 DebugServer
    (JSON lines on TCP 21512).  Kept because ForkSession subclasses it and
    because it shows the no-rebuild mechanism; `--emulator legacy` (or env
    PS2_PCSX2_BACKEND=legacy) selects it.

Mechanism of the legacy backend (no emulator rebuild needed):
  * frame boundary = a breakpoint at the main-loop top (the profile's tick.pc).
    One resume -> the next hit = one frame; the game's main-loop counter
    (the profile's memory.loop_counter) advances by exactly one.
  * input = DebugServer pad_set (libpad mask order, applied at vsync above
    SIO2).  Measure the latency on your game: a pad state set before step N
    first appears in the game's processed pad block after step N+k
    (Extermination example: block 0x810E70, k = 2; the profile's memory.pad
    names the block, and pad.latency_ticks records the same fact counted the
    fork's way, including the step that set the pad: 3).  No tool here computes
    with the number.

Where the game's addresses come from: the project's emulator profile (JSON,
schema pcsx2-agent-profile/1, named by [emulator] profile or
$PCSX2_AGENT_PROFILE), the same file the fork's MCP server and tests read.
The profile is authoritative.  The older [emulator] keys (loop_top,
frame_counter, vsync_counter, pad_block, pad_latency, frame_index, field) are
still read as a fallback for a project that has no profile yet; a key that
is in both places with different values stops the tool (README.md "Config
keys" has the mapping).
  * memory = PINE IPC reads; snapshots = PINE save to a FREE slot, then the
    zstd entries are extracted and the slot file is moved into the output
    directory so existing save-state slots are never overwritten.

The emulator runs HIDDEN by default (macOS: launched with `open -g -j`, then
kept hidden through System Events while it boots) so automated captures never
put a window in front of the person at the machine; pass visible=True (or
--visible) to watch.

Everything read or written here is derived from the user's own disc and must
stay in git-ignored build/ output.  The source save state is hashed before and
after to prove it was not modified.

Environment variables of this driver (renamed from the origin project's
EXTERMINATION_* names, which are still read as aliases): PS2_PCSX2_BACKEND,
PS2_PCSX2_FORK_REPO, PS2_PCSX2_FORK_LANE, PS2_PCSX2_FORK_LOCK_HELD,
PS2_PCSX2_FORK_RENDERER, PS2_PCSX2_FORK_MTVU, PS2_PCSX2_READ_CHECK,
PS2_PCSX2_PREFETCH, PS2_PCSX2_PREFETCH_GAP, PS2_PCSX2_BLOCKS,
PS2_PCSX2_STEP_TICKS.  The fork client's own variables win over the config
where both name the same thing: PCSX2_AGENT_APP, PCSX2_AGENT_BIOS_DIR,
PCSX2_AGENT_INI, PCSX2_AGENT_PROFILE, PCSX2_AGENT_KEEP, PCSX2_AGENT_OWNER_LABEL.
The run lock
is the exception: [emulator] run_lock is the project's one lock, and this
driver EXPORTS it as PCSX2_AGENT_LOCK (fork_environment below), because the
client's own default is a per-user lock in the temp folder and tools with
different lock paths do not exclude each other.

Comments below cite the origin project's docs (docs/PCSX2_FORK.md,
docs/PIPELINE_PERF.md, docs/FULL_RUN_PLAN.md "GUIDED-nn"); their distilled
versions are ../../knowledge/emulator/*.md.

Errors: three kinds, never to be confused.  A game condition (a beat not
reached) is an ordinary exception of the caller's own.  A host condition is a
TransportError (a BaseException, so no `except Exception` reads it as the
game's answer), with two named subclasses since fork 0.7.0: EmulatorBusyError
(no reply in time, the emulator is alive: after a run command the run goes on
inside it, so wait with `run_wait {run_seq}` or end it with `halt`; never
repeat a command blindly) and EmulatorGoneError (the emulator exited: this
session is over; relaunch, never retry on it).

Timing model (fork 0.8.0): `ForkSession.timing` says which model the instance
runs (fork_timing); a recording replays exactly only under the model that
made it, so every take's own metadata records it and probe_blocks_for() says
what to launch a replay with.

Configuration (fork 0.10.0): `ForkSession.emu_config` is the emulation-affecting
configuration's fingerprint and whether it is the fork's reference configuration
(fork_config); speed hacks, clamp and round modes, game fixes and the BIOS are
part of "the same machine", so everything recorded on the instance stores it and
config_differs() says whether a replay runs under another one
(../../knowledge/emulator/exactness.md section 4).

Example:
    from pcsx2_session import open_original
    with open_original('slot04_first_control') as s:   # a fork-states manifest key
        s.step(30, ly=0x00)                      # hold left stick up 30 frames
        pos = s.read_f32(0x810350, 3)            # Extermination example address
        s.snapshot('build/<task>/walk30')
"""
from __future__ import annotations

import hashlib
import importlib
import json
import os
import shutil
import signal
import socket
import struct
import subprocess
import sys
import time
import zipfile
from functools import cached_property
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _p in (HERE, HERE.parent / "common"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
from parse_pcsx2_state import extract_zstd_entry  # noqa: E402


def _env(name: str, default: str | None = None) -> str | None:
    """$PS2_PCSX2_<name>; the origin project's $EXTERMINATION_<name> is read as an alias."""
    for key in ("PS2_PCSX2_" + name, "EXTERMINATION_" + name):
        v = os.environ.get(key)
        if v is not None:
            return v
    return default


class _Config:
    """The project's emulator settings, read from ps2project.toml on FIRST USE
    (tools/common/ps2project.py), so importing this module needs no config.

    Every attribute is one config key (README.md "Config keys"); a missing
    required key fails with a message naming it.  The old module constants
    (pcsx2_session.LOOP_TOP, .ROOT, .FORK_STATES, ...) still resolve through
    the module's __getattr__ below.  A test may preset a value:
    `pcsx2_session.CFG.LOOP_TOP = 0x1000`."""

    @cached_property
    def project(self):
        from ps2project import load
        return load()

    def _path(self, value) -> Path:
        p = Path(os.path.expanduser(str(value)))
        return p if p.is_absolute() else self.project.root / p

    def _emu(self, key: str, default=None):
        return self.project.emulator.get(key, default)

    def _profile_value(self, key: str):
        """What the emulator profile says for an old [emulator] address key."""
        prof = self.PROFILE
        if prof is None:
            return None
        if key == "loop_top":
            return prof.tick_pc
        if key == "frame_counter":
            return prof.addr("loop_counter")
        if key == "pad_block":
            return prof.addr(prof.pad.get("memory") or "pad")
        if key == "pad_latency":
            return prof.pad.get("latency_ticks")
        if key in ("vsync_counter", "frame_index", "field"):
            return prof.addr(key)        # frame_index / field: the project's own memory names
        return None

    def _addr(self, key: str, required: bool = False) -> int | None:
        """A game address: the profile first (authoritative), else [emulator] <key>."""
        from ps2project import ConfigError
        in_profile, in_toml = self._profile_value(key), self._emu(key)
        if in_profile is not None and in_toml is not None and int(in_profile) != int(in_toml):
            raise ConfigError(f"[emulator] {key} = {int(in_toml):#x} but the emulator profile "
                              f"({self.PROFILE.path}) says {int(in_profile):#x}: the profile is "
                              "authoritative; remove the [emulator] key or correct one of them")
        v = in_profile if in_profile is not None else in_toml
        if v is None and required:
            raise ConfigError(f"no '{key}': name the game's profile in [emulator] profile "
                              "(tools/emulator/README.md \"Config keys\") or set [emulator] " + key)
        return None if v is None else int(v)

    # -- folders ------------------------------------------------------------
    @cached_property
    def ROOT(self) -> Path:                 # the project root (where ps2project.toml lives)
        return self.project.root

    @cached_property
    def BUILD(self) -> Path:                # [paths] build
        return self._path(self.project.paths.get("build", "build"))

    @cached_property
    def REFERENCE(self) -> Path:            # [paths] references: original captures, BIOS/ini copies
        return self._path(self.project.paths.get("references", self.BUILD / "startup-reference"))

    @cached_property
    def SESSION_LOGS(self) -> Path:         # [emulator] session_logs
        return self._path(self._emu("session_logs", self.BUILD / "pcsx2_session"))

    @cached_property
    def RUN_LOCK(self) -> Path:             # [emulator] run_lock
        return self._path(self._emu("run_lock", self.BUILD / ".pcsx2.lock"))

    # -- the disc and its boot ELF ---------------------------------------------
    @cached_property
    def DEFAULT_ISO(self) -> Path:          # [emulator] iso, else [paths] iso
        v = self._emu("iso") or self.project.paths.get("iso")
        if v is None:
            self.project.require("paths.iso")
        return self._path(v)

    @cached_property
    def ELF(self) -> Path:                  # [emulator] elf, else [paths] boot_elf (passed as -elf)
        v = (self._emu("elf") or self.project.paths.get("boot_elf")
             or self.project.paths.get("original_elf"))
        if not v:           # absent, or left blank in the template
            self.project.require("paths.original_elf")
            raise RuntimeError("ps2project.toml: [paths] original_elf is blank")
        return self._path(v)

    @cached_property
    def SERIAL(self) -> str:                # PCSX2 names states "<serial> (<crc>).NN.p2s"
        # [emulator] state_prefix, else the profile's extra.state_prefix, else [target] serial
        prof = self.PROFILE
        return str(self._emu("state_prefix") or (prof.extra.get("state_prefix") if prof else None)
                   or self.project.require("target.serial"))

    # -- game addresses: the emulator profile, else the older [emulator] keys ---------
    @cached_property
    def PROFILE(self):                      # [emulator] profile / $PCSX2_AGENT_PROFILE (None: no profile)
        return self.project.emulator_profile()

    @cached_property
    def LOOP_TOP(self) -> int:              # tick.pc: the main-loop top = the frame boundary / tick PC
        return self._addr("loop_top", required=True)

    @cached_property
    def FRAME_COUNTER(self) -> int:         # memory.loop_counter: +1 per main-loop iteration
        return self._addr("frame_counter", required=True)

    @cached_property
    def VSYNC_COUNTER(self) -> int | None:  # memory.vsync_counter (optional): the game's vsync count
        return self._addr("vsync_counter")

    @cached_property
    def FRAME_INDEX(self) -> int | None:    # memory.frame_index (optional, project's name): drawing-buffer selector byte
        return self._addr("frame_index")

    @cached_property
    def FIELD(self) -> int | None:          # memory.field (optional, project's name): the field byte the game samples
        return self._addr("field")

    @cached_property
    def PAD_BLOCK(self) -> int | None:      # memory.<pad.memory> (optional): the game's processed pad state
        return self._addr("pad_block")

    @cached_property
    def PAD_LATENCY(self) -> int | None:    # pad.latency_ticks (optional, informational): ticks from the pad set, counting that one, until PAD_BLOCK shows it
        return self._addr("pad_latency")

    @cached_property
    def VSYNC_HZ(self) -> float:            # [emulator] vsync_hz: 59.94 NTSC, 50 PAL
        return float(self._emu("vsync_hz", 59.94))

    # -- the agent-debug fork (a separate GPL tool; only its MIT Python client is imported) ---
    @cached_property
    def FORK_REPO(self) -> Path:            # $PS2_PCSX2_FORK_REPO, else [emulator] fork_repo
        return self._path(_env("FORK_REPO") or self._emu("fork_repo", "../pcsx2-agent"))

    @cached_property
    def FORK_APP(self) -> Path:             # $PCSX2_AGENT_APP, else [emulator] fork_app
        # The default is where the fork's build notes put the macOS app bundle.
        return self._path(os.environ.get("PCSX2_AGENT_APP")
                          or self._emu("fork_app") or self.FORK_REPO / "build-x64/pcsx2-qt/PCSX2.app")

    @cached_property
    def FORK_PY(self) -> Path:              # [emulator] fork_python: the folder holding the fork's `pcsx2dbg`
        return self._path(self._emu("fork_python") or self.FORK_REPO / "agent/python")

    @cached_property
    def BIOS_DIR(self) -> Path | None:      # $PCSX2_AGENT_BIOS_DIR, else [emulator] bios_dir
        # The user's own BIOS dump, only ever read (the launcher copies it into scratch).
        # The general fork has no default: a launch without one is refused by its launcher.
        v = os.environ.get("PCSX2_AGENT_BIOS_DIR") or self._emu("bios_dir")
        return self._path(v) if v else None

    @cached_property
    def FORK_INI(self) -> Path | None:      # $PCSX2_AGENT_INI, else [emulator] ini (optional)
        # The base PCSX2.ini (read-only).  None = the launcher generates a minimal one; the
        # settings that change emulation come from this file, so a project that compares
        # runs keeps ONE base ini and records it with its captures.
        v = os.environ.get("PCSX2_AGENT_INI") or self._emu("ini")
        return self._path(v) if v else None

    @cached_property
    def KEEP_ROOT(self) -> Path | None:     # $PCSX2_AGENT_KEEP, else [emulator] keep_root (None: the fork's default)
        # The fork's keep root (0.7.0+): every instance's write root and log live under
        # <keep root>/<session id>/, and no cleaning command deletes them.  The fork's
        # default is <scratch base>/keep, in the temp directory, which the operating
        # system clears by itself: a project names a durable folder for what it keeps.
        return self.project.emulator_keep_root()

    @cached_property
    def BLOCKS(self) -> str:                # $PS2_PCSX2_BLOCKS, else [emulator] blocks; "canonical" by default
        # "canonical" (the fork's default since engine 0.4.0: restore-then-run equals the
        # straight run) or "upstream" (timing model 1: only for a project whose recordings
        # were made before 0.4.0 or on upstream block shapes).
        v = (_env("BLOCKS") or self._emu("blocks") or "canonical").strip().lower()
        if v not in ("canonical", "upstream"):
            from ps2project import ConfigError
            raise ConfigError(f'[emulator] blocks / PS2_PCSX2_BLOCKS: "canonical" or "upstream", not {v!r}')
        return v

    @cached_property
    def PROBE_BLOCKS(self) -> str | None:   # the profile's timing.probe_blocks ("split" | "whole" | None)
        # None = the engine's default (whole probe blocks since fork 0.8.0).  A project that
        # keeps recordings made by engines 0.4.0-0.7.x with the tick armed pins "split".
        prof = self.PROFILE
        return getattr(prof, "probe_blocks", None) if prof is not None else None

    @cached_property
    def FORK_STATES(self) -> Path:          # [emulator] fork_states: states the fork saved + manifest.json
        return self._path(self._emu("fork_states", self.REFERENCE / "fork-states"))

    @cached_property
    def FORK_MANIFEST(self) -> Path:
        return self.FORK_STATES / "manifest.json"

    @cached_property
    def PROCESS_NAME(self) -> str:          # [emulator] process_name: the emulator's process name (pgrep -x)
        return str(self._emu("process_name", "PCSX2"))

    @cached_property
    def REGENERATED_TREES(self) -> list:    # [emulator] regenerated_trees: [[old, twin], ...] (optional)
        # After a move to another emulator base: each recorded tree whose save states were
        # regenerated into a twin tree beside it (paths relative to the project root).
        # recorded_state() / state_for_build() read a state's identical twin through it.
        out = []
        for pair in self._emu("regenerated_trees", []) or []:
            if not (isinstance(pair, (list, tuple)) and len(pair) == 2):
                from ps2project import ConfigError
                raise ConfigError("[emulator] regenerated_trees: a list of [old, twin] path pairs")
            out.append((self._path(pair[0]), self._path(pair[1])))
        return out

    # -- the legacy backend (a stock PCSX2 with PINE + a v1 DebugServer) -------------
    @cached_property
    def DEFAULT_EMULATOR(self) -> Path:     # [emulator] legacy_app
        return self._path(self._emu("legacy_app", self.REFERENCE / "PCSX2.app/Contents/MacOS/PCSX2"))

    @cached_property
    def SSTATES(self) -> Path:              # [emulator] legacy_sstates (its portable-data/sstates)
        return self._path(self._emu("legacy_sstates", self.REFERENCE / "portable-data/sstates"))


CFG = _Config()
_CONFIG_NAMES = frozenset(n for n in vars(_Config) if n.isupper())


def __getattr__(name: str):
    """The origin's module constants (LOOP_TOP, ROOT, FORK_STATES, FRAME_COUNTER, ...):
    resolved from the project config on first use.  `from pcsx2_session import LOOP_TOP`
    therefore needs a reachable ps2project.toml; `import pcsx2_session` does not."""
    if name in _CONFIG_NAMES:
        return getattr(CFG, name)
    if name == "COUNTER_BODY":
        return counter_body()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


class LazyImport:
    """A module (or one attribute of it) imported on first use, so tools that need
    the fork's `pcsx2dbg` package, numpy or a sibling reference module still
    import (and py_compile) on a machine that has none of them.  `path`: a
    folder, or a callable returning one, put on sys.path first.  Attribute
    reads, attribute writes and calls go to the real object."""

    def __init__(self, module: str, attr: str | None = None, path=None):
        object.__setattr__(self, "_spec", (module, attr, path))
        object.__setattr__(self, "_obj", None)

    def _get(self):
        obj = object.__getattribute__(self, "_obj")
        if obj is None:
            module, attr, path = object.__getattribute__(self, "_spec")
            if path is not None:
                folder = str(path() if callable(path) else path)
                if folder not in sys.path:
                    sys.path.insert(0, folder)
            obj = importlib.import_module(module)
            if attr:
                obj = getattr(obj, attr)
            object.__setattr__(self, "_obj", obj)
        return obj

    def __getattr__(self, name):
        return getattr(self._get(), name)

    def __setattr__(self, name, value):
        setattr(self._get(), name, value)

    def __call__(self, *a, **k):
        return self._get()(*a, **k)


FORK_SERVER_NAME = "pcsx2-agentdebug"    # `hello.server` of the general fork's DebugServer
_lock_warned = False


def fork_environment() -> dict[str, str]:
    """Export the project's settings under the names the fork's client reads, and
    return what was exported.

    The client takes its defaults from the environment when it is IMPORTED (run lock,
    emulator, BIOS folder, base ini, keep root) and its command-line helpers
    (`python3 -m pcsx2dbg.sessions lock`) read the same names, so this runs before
    every import of `pcsx2dbg` (fork_python).  PCSX2_AGENT_LOCK is set to the
    project's [emulator] run_lock even when the variable already holds something
    else: one project, one lock (a warning names the value it replaced).  The other
    names already won over the config when CFG resolved them."""
    global _lock_warned
    lock = str(CFG.RUN_LOCK)
    was = os.environ.get("PCSX2_AGENT_LOCK")
    if was and Path(was).expanduser() != Path(lock) and not _lock_warned:
        _lock_warned = True
        print(f"pcsx2_session: PCSX2_AGENT_LOCK was {was}; using the project's run lock {lock} "
              "([emulator] run_lock)", file=sys.stderr)
    out = {"PCSX2_AGENT_LOCK": lock}
    if CFG.FORK_APP.exists():
        out["PCSX2_AGENT_APP"] = str(CFG.FORK_APP)
    if CFG.BIOS_DIR is not None:
        out["PCSX2_AGENT_BIOS_DIR"] = str(CFG.BIOS_DIR)
    if CFG.FORK_INI is not None:
        out["PCSX2_AGENT_INI"] = str(CFG.FORK_INI)
    profile = CFG.project.emulator_profile_path()
    if profile is not None:
        out["PCSX2_AGENT_PROFILE"] = str(profile)
    if CFG.KEEP_ROOT is not None:
        out["PCSX2_AGENT_KEEP"] = str(_checked_keep_root(CFG.KEEP_ROOT))
    os.environ.update(out)
    return out


def _checked_keep_root(keep: Path) -> Path:
    """The keep root, refused where the fork's launcher refuses it on macOS: under
    ~/Documents (macOS asks before an app may open files there, and a hidden emulator
    blocks on that question).  The fork's own guards (protected folders, the home
    folder, the file-system root) still apply at launch."""
    keep = Path(keep).expanduser()
    if sys.platform == "darwin":
        documents = (Path.home() / "Documents").resolve()
        real = keep.resolve()
        if real == documents or documents in real.parents:
            raise ValueError(f"the keep root must be outside ~/Documents on macOS: {keep} "
                             "([emulator] keep_root / PCSX2_AGENT_KEEP)")
    return keep


def fork_python() -> Path:
    """Put the fork's Python folder ([emulator] fork_python) on sys.path and export the
    project's settings for its client (fork_environment); returns the folder."""
    p = CFG.FORK_PY
    fork_environment()
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
    return p


def fork_import(module: str, attr: str | None = None) -> LazyImport:
    """A lazy name from the fork's `pcsx2dbg` package: fork_import('pcsx2dbg.launcher', 'Session')."""
    return LazyImport(module, attr, path=fork_python)


def fork_launch_defaults() -> dict:
    """The LaunchConfig fields every launch of this project passes: the emulator, the
    BIOS folder and the base ini, plus `split_probe_blocks=True` when the project's
    profile pins `timing.probe_blocks: "split"` (recordings made by engines 0.4.0 to
    0.7.x).  The general fork has no built-in BIOS folder or ini, so a tool that
    builds its own LaunchConfig starts from these:
    `LaunchConfig(**fork_launch_defaults(), iso=..., ...)`.  A tool that replays one
    recording overrides the key from that recording's own metadata
    (`split_probe_blocks=probe_blocks_for(meta) == "split"`)."""
    out = {"app": CFG.FORK_APP, "bios_dir": CFG.BIOS_DIR, "ini": CFG.FORK_INI}
    if CFG.PROBE_BLOCKS == "split":
        out["split_probe_blocks"] = True
    return out


def check_fork_server(hello: dict) -> dict | None:
    """Refuse a DebugServer that is not the general fork's (`hello.server`), or one the
    client at [emulator] fork_python cannot drive (the client's own `compatibility()`
    rule, fork 0.6.0+: another MAJOR, or an engine older than the client's MIN_ENGINE).
    Returns the compatibility dict {client, engine, same, compatible, note}, or None
    with a client that predates the rule.  A reply without `server` is let through: a
    build that predates the field is caught by its version instead."""
    name = hello.get("server")
    if name is not None and name != FORK_SERVER_NAME:
        raise RuntimeError(f"the DebugServer calls itself {name!r}, not {FORK_SERVER_NAME!r}: "
                           "[emulator] fork_app / PCSX2_AGENT_APP names another build than the "
                           "client at [emulator] fork_python was written for")
    try:
        from pcsx2dbg.client import compatibility   # the fork's MIT client, 0.6.0+
    except ImportError:
        return None
    vers = compatibility(hello.get("server_version"))
    if not vers.get("compatible", True):
        raise RuntimeError(f"the client at [emulator] fork_python cannot drive the emulator build at "
                           f"[emulator] fork_app: {vers.get('note')}")
    return vers


# Timing models (fork 0.8.0; ../../knowledge/emulator/determinism_and_replay.md): how the
# engine shapes compiled blocks, which decides emulated timing to the cycle.
#   1  upstream blocks (cache-history dependent)
#   2  canonical blocks, an armed stop probe (the tick PC) SPLITS its block: engines 0.4.0-0.7.x
#   3  canonical blocks, WHOLE probe blocks: 0.8.0+, arming the tick PC changes no timing
# A recording replays exactly only under the model that made it.
LEGACY_TIMING_MODEL = 2
PROBE_BLOCKS_OF_MODEL = {2: "split", 3: "whole"}


def fork_timing(hello: dict) -> dict:
    """The timing model an instance runs, from its `hello`:
    {"timing_model": 1|2|3, "probe_blocks": "whole"|"split", "engine": <server_version>}.
    An engine that reports no `probe_blocks` predates 0.8.0 and has split probe blocks
    only: model 2, or model 1 when it runs upstream blocks (`canonical_blocks` false).
    Write this dict into the metadata of everything recorded on the instance, under the
    key "timing"; probe_blocks_for() reads it back."""
    emu = hello.get("emulator") or {}
    canonical = bool(emu.get("canonical_blocks", True))
    blocks = emu.get("probe_blocks")
    if blocks not in ("whole", "split"):
        blocks = "split"                                    # before 0.8.0
    model = emu.get("timing_model")
    if not isinstance(model, int) or isinstance(model, bool):
        model = 1 if not canonical else (3 if blocks == "whole" else 2)
    return {"timing_model": model, "probe_blocks": blocks, "engine": hello.get("server_version")}


def probe_blocks_for(meta: dict | None) -> str:
    """The probe block shape to launch with to replay a recording whose own metadata is
    `meta` (a take.json, a snapshot.json, a launch.log): `meta["timing"]["probe_blocks"]`
    when the recording says, else "split".  A recording that does not say was made
    before fork 0.8.0, when an armed tick PC always split its block (the fork's own
    rule for input logs and frame stores).  Pass the result as
    `ForkSession(..., probe_blocks=...)` or
    `LaunchConfig(split_probe_blocks=probe_blocks_for(meta) == "split")`."""
    timing = (meta or {}).get("timing")
    if isinstance(timing, dict):
        blocks = timing.get("probe_blocks")
        if blocks in ("whole", "split"):
            return blocks
        model = timing.get("timing_model")
        if model in PROBE_BLOCKS_OF_MODEL:
            return PROBE_BLOCKS_OF_MODEL[model]
    return "split"


def fork_config(hello: dict) -> dict | None:
    """The configuration an instance runs under, from its `hello` (fork 0.10.0+):
    {"fingerprint": "0x...", "reference": True|False|None}, or None for an engine that
    reports none (before 0.10.0: the configuration of such a recording is unknown).
    The fingerprint covers the effective emulation settings after the game database was
    applied (speed hacks, clamp and round modes, game fixes, patches, renderer, timing
    model, BIOS identity); `reference` says whether they are the fork's reference
    configuration for ground-truth captures.  Write this dict into the metadata of
    everything recorded on the instance, under the key "config"; the full key list is
    the engine's `config` command and the side files the fork writes beside its own
    recordings."""
    emu = hello.get("emulator") or {}
    fingerprint = emu.get("config_fingerprint")
    if not fingerprint:
        return None
    reference = emu.get("reference_config")
    return {"fingerprint": str(fingerprint), "reference": reference if isinstance(reference, bool) else None}


def config_differs(meta: dict | None, now: dict | None) -> bool | None:
    """Whether a replay runs under another configuration than the recording whose
    metadata is `meta` (a start.json, a snapshot.json, a launch.log): True or False
    when both name a fingerprint, None when either does not say (a recording made
    before fork 0.10.0, or an older engine).  True is a warning, not a verdict: the
    end machine decides whether the replay is exact, and this says where to look
    first when it is not."""
    then = (meta or {}).get("config")
    if not isinstance(then, dict) or not isinstance(now, dict):
        return None
    a, b = then.get("fingerprint"), now.get("fingerprint")
    if not a or not b:
        return None
    return str(a).lower() != str(b).lower()


def fork_identity(hello: dict, app: Path | None = None) -> dict:
    """What everything recorded on an instance stores about it: {"timing", "config",
    "engine", "build_save_version", "app"} (fork_timing, fork_config, the engine version,
    the build's save-state version, the emulator build).  A replay selects its timing
    model, renderer, MTVU and card from the recording's own metadata, never from a
    default (../../knowledge/emulator/emulator_base_move.md), and the save
    version says which builds can continue from the recording's states."""
    emu = hello.get("emulator") or {}
    return {"timing": fork_timing(hello), "config": fork_config(hello),
            "engine": hello.get("server_version"), "build_save_version": emu.get("save_version"),
            "app": str(app or CFG.FORK_APP)}


def emulator_running(name: str | None = None) -> bool:
    """Whether any emulator process exists, by process NAME ([emulator] process_name,
    default "PCSX2"; `pgrep -x`).  Not by command line: a shell whose command text merely
    mentions the emulator's path (another lane waiting for the lock, a pgrep in a script)
    matched `pgrep -f` and read as a running emulator.  POSIX only: without pgrep (Windows)
    this answers False and the run lock is the only guard."""
    try:
        r = subprocess.run(["pgrep", "-x", name or CFG.PROCESS_NAME], capture_output=True)
    except FileNotFoundError:
        return False
    return r.returncode == 0


# -- save versions: a state loads only in a build of the emulator base that saved it -------
# The save version each emulator build reported when this project last launched it, so a
# state that cannot load is refused BEFORE a launch:
# {"<binary>|<size>|<mtime_ns>": "0x9a5d0000"}, in <[paths] build>/pcsx2_build_save_versions.json.

def _build_versions_file() -> Path:
    return CFG.BUILD / "pcsx2_build_save_versions.json"


def _build_key(app: Path) -> str | None:
    app = Path(app)
    binary = app / "Contents/MacOS/PCSX2" if app.suffix == ".app" else app
    try:
        st = binary.stat()
    except OSError:
        return None
    return f"{binary.resolve()}|{st.st_size}|{st.st_mtime_ns}"


def build_save_version(app: Path) -> str | None:
    """The save version the build `app` reported when this project last launched it, or None."""
    key = _build_key(app)
    try:
        return json.loads(_build_versions_file().read_text(encoding="utf-8")).get(key) if key else None
    except (OSError, ValueError):
        return None


def remember_build_save_version(app: Path, version: str | None) -> None:
    key = _build_key(app)
    if not key or not isinstance(version, str):
        return
    path = _build_versions_file()
    try:
        known = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    if known.get(key) != version:
        known[key] = version
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(known, indent=1) + "\n", encoding="utf-8")


def state_info_version(state: Path) -> str | None:
    """The save version of exactly this file ("0x9a590000"), read with the fork's client
    (`pcsx2dbg.states.state_info`, the fork's API.md "Versions"); None when the client
    cannot say.  No twin lookup."""
    fork_python()
    try:
        from pcsx2dbg.states import state_info   # the fork's MIT client
        return state_info(Path(state)).get("save_version")
    except (ImportError, OSError, ValueError, KeyError):
        return None


def state_save_version(state: Path) -> str | None:
    """The save version of the file a recorded state path stands for (recorded_state)."""
    return state_info_version(recorded_state(state))


def state_version_error(state: Path, state_ver: str | None, build_ver: str | None, app: Path) -> str | None:
    """None when `state` loads in the build (or either version is unknown), else the message."""
    if not state_ver or not build_ver or int(state_ver, 16) == int(build_ver, 16):
        return None
    return (f"{state} has save version {state_ver}; the emulator {app} loads only {build_ver}. "
            "A save state loads only in a build of the emulator base that saved it: run a build "
            "of that base ([emulator] fork_app / PCSX2_AGENT_APP), or regenerate the state on this "
            "build by replay (knowledge/emulator/emulator_base_move.md of the library)")


def check_state_loads(state: Path, app: Path | None = None, hello: dict | None = None) -> str | None:
    """Raise RuntimeError when `state` cannot load in the build `app` ([emulator] fork_app):
    judged by the build's own `hello` when given (and remembered), else by the version this
    project saw the same build report before (unknown: let it launch; the session checks
    again after `hello`).  Returns the state's save version."""
    app = Path(app or CFG.FORK_APP)
    ver = state_save_version(Path(state))
    if hello is not None:
        build = (hello.get("emulator") or {}).get("save_version")
        remember_build_save_version(app, build)
    else:
        build = build_save_version(app)
    why = state_version_error(Path(state), ver, build if isinstance(build, str) else None, app)
    if why:
        raise RuntimeError(why)
    return ver


# -- recorded paths and regenerated twins (an emulator move, a repository move) ------------

def recorded_path(value: str | Path) -> Path:
    """A path a recording stored (a take's start state, a trace's source state): relative =
    under the project root; absolute = as it is when it exists, else the same path under
    this project's build folder ([paths] build), found by that folder's name in the stored
    path.  Recordings made before the repository moved name the old location and are never
    rewritten.  A path inside a twin tree that was folded back into its old tree
    ([emulator] regenerated_trees, adopt_regenerated.py) resolves to the old tree."""
    p = Path(value)
    if not p.is_absolute():
        return CFG.ROOT / p
    if p.exists():
        return p
    build = CFG.BUILD
    if build.name not in p.parts:
        return p
    here = build.joinpath(*p.parts[p.parts.index(build.name) + 1:])
    if here.exists():
        return here
    for old, twin in CFG.REGENERATED_TREES:
        try:
            rel = here.relative_to(twin)
        except ValueError:
            continue
        if (old / rel).exists():
            return old / rel
    return p


def regenerated_twin(state: Path) -> Path | None:
    """The state another emulator base regenerated for `state` (the same relative path under
    the twin tree of [emulator] regenerated_trees), when it exists and the `regen.json`
    beside it says the regenerated machine is identical; else None."""
    state = Path(state).resolve()
    for old, twin_tree in CFG.REGENERATED_TREES:
        old = old.resolve()
        if old in state.parents:
            twin = twin_tree / state.relative_to(old)
            try:
                ok = json.loads((twin.parent / "regen.json").read_text(encoding="utf-8")).get("identical") is True
            except (OSError, ValueError):
                ok = False
            return twin if ok and twin.exists() else None
    return None


def prefer_regenerated() -> bool:
    """$PS2_PREFER_REGENERATED=1: read the regenerated twin wherever one exists (the proof
    run made before any old copy is removed)."""
    return os.environ.get("PS2_PREFER_REGENERATED") == "1"


def recorded_state(state: str | Path) -> Path:
    """The file to READ for a recorded state path (memory extracted from it, its version,
    its digest): the path itself while it exists; its identical regenerated twin once the
    old file is gone, or always with PS2_PREFER_REGENERATED=1.  A path with neither comes
    back unchanged, for the caller's own error."""
    p = recorded_path(state)
    if p.exists() and not prefer_regenerated():
        return p
    twin = regenerated_twin(p)
    return twin if twin is not None else p


def state_for_build(state: Path, app: Path | None = None) -> Path:
    """The state to LOAD in the build `app`: `state` itself, or its identical regenerated
    twin when `state` was saved by another emulator base and the twin by this build's.
    Without a known build version or without a twin, `state` (check_state_loads then says
    why it cannot load)."""
    app = Path(app or CFG.FORK_APP)
    if not Path(state).exists():
        return recorded_state(state)
    build = build_save_version(app)
    if not isinstance(build, str):
        return Path(state)
    ver = state_info_version(state)
    if not ver or int(ver, 16) == int(build, 16):
        return Path(state)
    twin = regenerated_twin(state)
    if twin is not None and (state_info_version(twin) or "").lower() == build.lower():
        print(f"pcsx2_session: {state} is another base's state; loading its identical "
              f"regenerated twin {twin}", file=sys.stderr, flush=True)
        return twin
    return Path(state)


def read_input_log(path):
    """An input log the fork wrote (`input_log {on, path}`), as the fork's
    `pcsx2dbg.inputs.InputLog`: every pad slot when the log has its `.ports` file
    (format 2, engine 0.6.0+), one port otherwise (format 1); `.timing_model` is the
    model it was recorded under (2 when the log does not say).  Give the log's own
    path, not the `.ports` file; keep both files together."""
    fork_python()
    from pcsx2dbg.inputs import read_log   # the fork's MIT client, 0.6.0+
    return read_log(path)


def replay_input_log(client, path, timing: str = "recording") -> dict:
    """Install an input log on a PAUSED instance that stands at the recording's start
    state (every recorded pad slot and the marked memory-card re-seats), through the
    fork's `pcsx2dbg.inputs.replay`.  timing "recording" first puts the instance on the
    log's probe block shape (a log made before 0.8.0 gets split blocks); "keep" leaves
    it.  Returns the fork's result ({vsyncs, ports, ..., timing}): run `vsyncs` vsyncs
    next, and read `timing.warning` when present."""
    fork_python()
    from pcsx2dbg.inputs import replay   # the fork's MIT client, 0.6.0+
    return replay(client, read_input_log(path), timing=timing)


# Parallel lanes (the origin's tools/route_lanes.py).  The fork guide allows several
# instances under one run lock: a parent process holds the lock and starts
# workers with PS2_PCSX2_FORK_LANE=k (1..40) and
# PS2_PCSX2_FORK_LOCK_HELD=<the lock path>.  A lane's ForkSessions then
# neither take the lock nor wait for other emulators to exit (the other lanes
# are the parent's own), and launch on their own DebugServer port and PINE
# slot, so lanes never share a socket.
_lane_env = _env("FORK_LANE")
FORK_LANE = int(_lane_env) if _lane_env else None
LANE_PORT_BASE, LANE_PINE_BASE = 21612, 28200
# Diagnostics only: PS2_PCSX2_FORK_RENDERER=<n> changes ForkSession's
# default renderer (13 Software; 11 Null).  Captures keep 13: only it keeps
# rendered pixels in GS memory, and states saved under Null lack them.
# ForkSession's default for VU1-on-its-own-thread: None = the base ini's value
# ([emulator] ini; on in the origin's capture ini, PCSX2's own default when the launcher
# generates a minimal ini); env PS2_PCSX2_FORK_MTVU=0/1 or route_capture --fork-mtvu
# overrides it.
_mtvu_env = _env("FORK_MTVU")
FORK_MTVU = None if _mtvu_env in (None, "", "ini") else _mtvu_env.lower() in ("1", "true", "on")
FROM_CONFIG = object()      # "this argument's default is the project config's value"


def fork_sessions():
    """The fork's ownership module (pcsx2dbg.sessions, MIT): owner records, the
    owned run lock, list / stop / reap.  Never stop what you did not start."""
    fork_python()
    from pcsx2dbg import sessions
    return sessions


def owner_label(default: str = "pcsx2_session") -> str:
    """The caller label recorded with every session and lock this process takes:
    $PCSX2_AGENT_OWNER_LABEL, else the running script's name."""
    v = os.environ.get("PCSX2_AGENT_OWNER_LABEL")
    if v:
        return v
    return Path(sys.argv[0]).name if sys.argv and sys.argv[0] else default


def take_run_lock(lock: Path | None = None, wait_s: float = 3600.0, label: str | None = None, poll: float = 2.0):
    """The run lock with an owner (mkdir + owner.json); returns the RunLock,
    whose release() refuses to remove a lock this process does not hold."""
    return fork_sessions().RunLock(Path(lock or CFG.RUN_LOCK), label or owner_label()).acquire(wait_s, poll)


def fork_manifest() -> dict:
    if not CFG.FORK_MANIFEST.exists():
        raise FileNotFoundError(f"no fork-state manifest at {CFG.FORK_MANIFEST} "
                                "(regenerate with fork_states.py)")
    return json.loads(CFG.FORK_MANIFEST.read_text())


# Which emulator the tools use when none is named: "fork" (the agent-debug fork,
# the default) or "legacy" (a stock PCSX2 app with PINE + a v1 DebugServer,
# [emulator] legacy_app; the origin project ran PCSX2 v2.6.3 that way and retired it).
# Env PS2_PCSX2_BACKEND (the origin's EXTERMINATION_PCSX2 is still read).
DEFAULT_BACKEND = _env("BACKEND") or os.environ.get("EXTERMINATION_PCSX2", "fork")

# Fork-state generations (docs/PCSX2_FORK.md "Phase-locked states"):
#   "base"  - the first regeneration: same game points as the legacy
#             emulator's states, but the frame index / field phase is whatever
#             the fork's boot happened to give;
#   "phase" - the phase-locked chain: the same game points AND the same frame
#             index ([emulator] frame_index) and field ([emulator] field) as the
#             legacy states, so a capture lands on the same drawing buffer and
#             half line.
# Keys of the phase generation are "phase/<base key>" in the same manifest.
GENERATIONS = ("base", "phase")


def fork_state(name: str | Path, generation: str | None = None) -> Path:
    """A fork-saved state by name.  `name` is a manifest key (Extermination
    examples: "slot04_first_control", "route/02_elevator_refusal"), an alias
    ("04", "slot04", "02_elevator_refusal") or the path of a legacy-emulator
    state the manifest records as replaced (its entry's "old").  An existing
    path the manifest does not know is returned unchanged.

    generation: "base", "phase" or None = the manifest's "default_generation"
    (absent = "base").  "phase" resolves "phase/<key>" and raises if the
    phase-locked chain has no such state (a silent fallback would give a
    capture the wrong buffer); keys the manifest lists in "phase_free" (the
    title, which no capture pairs by phase) fall back to the base state."""
    m = fork_manifest()
    states, aliases = m["states"], m.get("aliases", {})
    generation = generation or m.get("default_generation", "base")
    if generation not in GENERATIONS:
        raise ValueError(f"generation {generation!r} not in {GENERATIONS}")
    key = str(name)
    p = Path(key)
    if p.suffix == ".p2s":
        rp = recorded_path(p).resolve()
        for k, v in states.items():
            old = v.get("old")
            if old and (CFG.ROOT / old).resolve() == rp and not k.startswith("phase/"):
                key = k
                break
        else:
            if rp.exists() or regenerated_twin(rp) is not None:
                return recorded_state(rp)
            raise KeyError(f"{name}: not a state the fork manifest replaces")
    if key.startswith("phase/"):
        generation, key = "phase", key[len("phase/"):]
    key = aliases.get(key, key)
    if generation == "phase":
        if "phase/" + key in states:
            key = "phase/" + key
        elif key not in m.get("phase_free", []):
            raise KeyError(f"{name}: no phase-locked state 'phase/{key}' in {CFG.FORK_MANIFEST} "
                           "(fork_states.py boot --phase-lock, or generation='base')")
    if key not in states:
        raise KeyError(f"{name}: not in {CFG.FORK_MANIFEST} (keys: {', '.join(sorted(states))})")
    path = recorded_state((CFG.FORK_STATES / states[key]["file"]).resolve())
    if not path.exists():
        raise FileNotFoundError(path)
    return path


def resolve_state(state: str | Path, backend: str | None = None, generation: str | None = None) -> Path:
    """A state argument for either backend: on the fork, a manifest key, alias
    or old path through fork_state(); on the legacy app, a 2-digit user slot
    ("04") or a path."""
    backend = backend or DEFAULT_BACKEND
    if backend == "fork":
        return fork_state(state, generation)
    s = str(state)
    if len(s) == 2 and s.isdigit():
        return CFG.SSTATES / f"{CFG.SERIAL}.{s}.p2s"
    return Path(s)


def open_original(state: str | Path | None, backend: str | None = None, generation: str | None = None,
                  **kw) -> "OriginalSession":
    """An un-entered session on the default backend (`with open_original("04") as s:`).
    backend "fork" -> ForkSession (state resolved through the fork manifest;
    None = a cold boot), "legacy" -> OriginalSession on the stock app."""
    backend = backend or DEFAULT_BACKEND
    if backend == "fork":
        return ForkSession(resolve_state(state, "fork", generation) if state is not None else None, **kw)
    if backend != "legacy":
        raise ValueError(f"backend {backend!r}: 'fork' or 'legacy'")
    return OriginalSession(resolve_state(state, "legacy"), **kw)


# The game's frame and field phase.  An interlaced game that draws into two
# buffers has (a) a byte that flips once per main-loop iteration and picks the
# drawing buffer and (b) a byte holding the GS CSR field bit its vsync handler
# sampled, which picks the half-line draw offset.  Two runs show the same pixels
# only when both agree.  Extermination example: frame index byte 0x00810E80
# (equal to the main-loop counter's parity in every capture), field byte
# 0x00810E88, game vsync counter 0x00810E90, main-loop counter 0x70003B64
# (scratchpad).  All four come from [emulator]; the first three are optional.


def _byte(s: "OriginalSession", addr: int | None) -> int | None:
    """One byte through an aligned 32-bit read (PINE reads are word aligned)."""
    return None if addr is None else s.read(addr & ~3, 4)[addr & 3]


def read_phase(s: "OriginalSession") -> dict:
    """The frame index, field, game vsync counter and main-loop counter now
    (None for an address the project config does not give).  The origin read the
    three phase values in one request; here each configured address is its own
    aligned read, so the layout need not be Extermination's."""
    return {"frame_index": _byte(s, CFG.FRAME_INDEX), "field": _byte(s, CFG.FIELD),
            "vsync": s.u32(CFG.VSYNC_COUNTER) if CFG.VSYNC_COUNTER is not None else None,
            "counter": s.u32(CFG.FRAME_COUNTER)}


# libpad mask bits (DebugServer.cpp)
PAD = {
    "SELECT": 0x0001, "L3": 0x0002, "R3": 0x0004, "START": 0x0008,
    "UP": 0x0010, "RIGHT": 0x0020, "DOWN": 0x0040, "LEFT": 0x0080,
    "L2": 0x0100, "R2": 0x0200, "L1": 0x0400, "R1": 0x0800,
    "TRIANGLE": 0x1000, "CIRCLE": 0x2000, "CROSS": 0x4000, "SQUARE": 0x8000,
}


def _pad_equal(now: dict, hold: dict) -> bool:
    """step_ticks' `pad.now` against a hold (buttons may come back as a hex string)."""
    def num(v):
        return int(v, 0) if isinstance(v, str) else v
    return all(num(now.get(k)) == num(hold.get(k)) for k in ("buttons", "lx", "ly", "rx", "ry") if k in now)


class TransportError(BaseException):
    """A host or socket failure (timeout, reset, a reply that never came), never a game
    condition.  A BaseException on purpose: a beat's `except TimeoutError`, `except
    RuntimeError` or `except Exception` ("not reached", "try the next candidate") never
    swallows it, so it ends the try (record_guided_run.record_try records it) instead of
    being read as the game's answer.  GUIDED-19 saw replays differ at load average 22-30;
    docs/PIPELINE_PERF.md section 8.

    Two subclasses say WHICH host condition, when the fork's client knows (0.7.0+):
    EmulatorBusyError and EmulatorGoneError.  A plain TransportError is any other
    failure of the connection (the client closed it: a late reply is never read as the
    next answer)."""


class EmulatorBusyError(TransportError):
    """No reply within the timeout, and the emulator is ALIVE (the fork client's
    `EmulatorBusy`): a long run, a big save, a loaded host, or a stuck VM.  `info` is the
    client's dict {error: "busy", message, cmd, waited_s, responding, advancing?, state?,
    run_in_progress?, run_seq?, process?, next: [...]}.

    What a caller does: after a run command (run, step_ticks, restore_frame) the run GOES
    ON inside the emulator: wait for it with `run_wait {run_seq, timeout_s}` or end it at
    the next vsync boundary with `halt`.  After any other command, check its effect
    before sending it again.  Never repeat a command blindly, and never read the try as
    the game's answer."""

    def __init__(self, message: str, info: dict | None = None):
        super().__init__(message)
        self.info = dict(info or {})


class EmulatorGoneError(TransportError):
    """Nothing answers on the DebugServer's port and the process is not alive (the fork
    client's `EmulatorGone`): it exited, crashed, was killed, or its lease ran out.
    `info` is the client's dict {error: "gone", message, cmd, process? {pid, alive, exit,
    cause, crash_reports, log, log_tail}, next: [...]}.

    What a caller does: this session is OVER.  Close it (close() releases the run lock
    and lets the launcher remove the scratch), read `info["process"]` for the cause, and
    relaunch from the last kept state.  Never retry a request on it."""

    def __init__(self, message: str, info: dict | None = None):
        super().__init__(message)
        self.info = dict(info or {})


def transport_error(cmd, exc: BaseException) -> TransportError:
    """The driver's error for a failed request: the fork client's `EmulatorBusy` /
    `EmulatorGone` (0.7.0+) keep their meaning and their `info`; any other timeout,
    socket error or closed connection is a plain TransportError.  The fork's two classes
    subclass TimeoutError and ConnectionError, so they are tested FIRST.  An older client
    has neither class: everything is then a TransportError, as before."""
    what = f"DebugServer {cmd}: {type(exc).__name__}: {exc}"
    try:
        from pcsx2dbg.client import EmulatorBusy, EmulatorGone   # the fork's MIT client, 0.7.0+
    except ImportError:
        EmulatorBusy = EmulatorGone = None
    info = getattr(exc, "info", None)
    if EmulatorBusy is not None and isinstance(exc, EmulatorBusy):
        return EmulatorBusyError(what, info)
    if EmulatorGone is not None and isinstance(exc, EmulatorGone):
        return EmulatorGoneError(what, info)
    return TransportError(what)


class DebugServer:
    def __init__(self, port: int = 21512):
        self.port = port

    def call(self, cmd: dict) -> dict:
        try:
            with socket.create_connection(("127.0.0.1", self.port), timeout=5) as s:
                s.sendall((json.dumps(cmd) + "\n").encode())
                data = b""
                while b"\n" not in data:
                    chunk = s.recv(65536)
                    if not chunk:
                        raise EOFError("DebugServer closed the connection")
                    data += chunk
        except (TimeoutError, OSError, EOFError) as e:
            raise TransportError(f"DebugServer {cmd.get('cmd')}: {type(e).__name__}: {e}") from None
        response = json.loads(data.split(b"\n")[0])
        if not response.get("ok"):
            raise RuntimeError(response)
        return response


# Commands that leave emulated memory as it is (everything else drops the prefetch cache).
NO_MEMORY_EFFECT = frozenset({
    "state", "hello", "hash_regions", "mem_read", "input_status", "gs_field", "state_save",
    "checkpoint_save", "checkpoint_list", "probe_list", "read_registers", "pad_set", "pad_press",
    "input_log", "table_add", "table_remove", "table_list", "set_tick_pc", "status"})


_GUARDED_CLIENT = None


def guarded_client_class():
    """The class behind GuardedClient().  It subclasses the fork's own
    `pcsx2dbg.client.Client` (MIT, in the fork repo), so it is built on first use:
    importing this module does not need the fork."""
    global _GUARDED_CLIENT
    if _GUARDED_CLIENT is None:
        fork_python()
        from pcsx2dbg.client import Client   # the fork's MIT client

        class _GuardedClient(Client):
            """The DebugServer client with the driver's rules: a timeout or a dropped connection is
            a TransportError (the late reply of a timed-out request is never read as the next
            answer: the socket is closed, the next call reconnects), and `before(cmd)` runs first
            (the session flushes a pending pad and drops its prefetch cache there).  Since fork
            0.7.0 the client says whether the emulator is busy or gone: EmulatorBusyError /
            EmulatorGoneError (transport_error), each with the client's `info`.
            `process_report`: the launcher instance's `process_report`, so a gone emulator's
            error carries the exit cause and the last log lines."""

            def __init__(self, port: int, before=None, process_report=None):
                try:
                    super().__init__(port, process_report=process_report)
                except TypeError:                      # a client before 0.7.0
                    super().__init__(port)
                self.before = before

            def request(self, obj, timeout=None):
                if self.before is not None:
                    self.before(obj.get("cmd") if isinstance(obj, dict) else None)
                try:
                    return super().request(obj, timeout)
                except (TimeoutError, OSError, EOFError) as e:
                    self.close()
                    raise transport_error(obj.get("cmd") if isinstance(obj, dict) else None, e) from None

        _GUARDED_CLIENT = _GuardedClient
    return _GUARDED_CLIENT


def GuardedClient(port: int, before=None, process_report=None):
    """A DebugServer client with the driver's transport rules (guarded_client_class)."""
    return guarded_client_class()(port, before, process_report)


class Pine:
    def __init__(self, path: str | Path | None = None, timeout: float = 5.0):
        self.path = str(path or Path(os.environ["TMPDIR"]) / "pcsx2.sock")
        self.timeout = timeout
        self.s = None
        self._open()

    def _open(self) -> None:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        s.connect(self.path)
        self.s = s

    def _recv(self, n: int) -> bytes:
        b = b""
        while len(b) < n:
            v = self.s.recv(n - len(b))
            if not v:
                raise EOFError("Pine closed")
            b += v
        return b

    def request(self, body: bytes) -> bytes:
        try:
            self.s.sendall(struct.pack("<I", len(body) + 4) + body)
            n = struct.unpack("<I", self._recv(4))[0]
            data = self._recv(n - 4)
        except (TimeoutError, OSError, EOFError) as e:
            # The reply may still arrive: it must never be read as the next request's answer.
            # A fresh socket (the late reply goes to the old one); this request fails.
            try:
                self.s.close()
            except OSError:
                pass
            try:
                self._open()
            except OSError:
                pass
            raise TransportError(f"Pine {body[:5].hex()}: {type(e).__name__}: {e}") from None
        if data[0]:
            raise RuntimeError(f"Pine rejected {body[:5].hex()}")
        return data[1:]

    def read(self, address: int, size: int) -> bytes:
        if size % 4 or address % 4:
            raise ValueError("Pine reads are 32-bit aligned")
        out = bytearray()
        for base in range(0, size, 0x4000):  # keep individual requests small
            n = min(0x4000, size - base)
            out += self.request(b"".join(struct.pack("<BI", 2, address + base + i)
                                         for i in range(0, n, 4)))
        return bytes(out)

    def save(self, slot: int) -> None:
        self.request(bytes((9, slot)))


def counter_body() -> bytes:
    """The PINE request body that reads the main-loop counter (read at every stop)."""
    return struct.pack("<BI", 2, CFG.FRAME_COUNTER)


class PrefetchPine(Pine):
    """Pine whose repeated word-read requests are answered from the reads of the last
    `step_ticks`.  The bodies requested between two steps (the sampler's, the monitor's:
    the same bytes every tick) are read inside the next step at its stop, in the same
    request; while the VM stays parked a request with an identical body is served from
    that data.  Any other command drops the cache (GuardedClient `before`), so a hit is
    always what a live read would return.  PS2_PCSX2_READ_CHECK=1 reads live too and
    raises on any difference (the proof of equivalence)."""

    MAX_WORDS = 20000
    GAP = int(_env("PREFETCH_GAP", "256"))

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.cache: dict[bytes, bytes] = {}
        self.seen: dict[bytes, None] = {}
        self._plans: dict[tuple, tuple] = {}
        self._key: tuple = ()
        self.check = _env("READ_CHECK") == "1"
        # the counter always; the sampler's and monitor's bodies only with PS2_PCSX2_PREFETCH=all
        # (measured 2026-11-16: reading ~1000 scattered words in the step costs more than the 4 PINE
        # round trips it saves; docs/PIPELINE_PERF.md section 8)
        self.prefetch_all = _env("PREFETCH", "counter") == "all"
        self.counter_body = counter_body()
        self.hits = self.misses = 0

    @staticmethod
    def addrs(body: bytes) -> list[int] | None:
        if len(body) % 5:
            return None
        out = []
        for i in range(0, len(body), 5):
            if body[i] != 2:
                return None
            out.append(struct.unpack_from("<I", body, i + 1)[0])
        return out

    def invalidate(self) -> None:
        self.cache = {}

    def request(self, body: bytes) -> bytes:
        hit = self.cache.get(body)
        if hit is not None:
            self.hits += 1
            if self.check:
                live = super().request(body)
                if live != hit:
                    raise RuntimeError("prefetch cache differs from a live Pine read")
        else:
            self.misses += 1
            hit = super().request(body)
        if body == self.counter_body or (self.prefetch_all and len(body) >= 40):
            self.seen[body] = None
            if len(self.seen) > 8:
                self.seen.pop(next(iter(self.seen)))
        return hit

    def _compile(self, bodies: tuple):
        """(runs, assembly) for a set of bodies, built once: runs = the (addr, len) reads, assembly
        = per body the (run index, offset, length) slices that rebuild its answer."""
        words: set[int] = set()
        parsed = {}
        for body in bodies:
            a = self.addrs(body)
            if a is not None:
                parsed[body] = a
                words.update(a)
        if len(words) > self.MAX_WORDS:
            return [], {}
        runs: list[list[int]] = []
        for a in sorted(words):
            if runs and a - (runs[-1][0] + runs[-1][1]) <= self.GAP:     # read a small gap too: fewer, longer runs
                runs[-1][1] = a + 4 - runs[-1][0]
            else:
                runs.append([a, 4])
        starts = [r[0] for r in runs]
        import bisect
        assembly = {}
        for body, a in parsed.items():
            parts: list[list[int]] = []
            for x in a:
                ri = bisect.bisect_right(starts, x) - 1
                off = x - runs[ri][0]
                if parts and parts[-1][0] == ri and parts[-1][1] + parts[-1][2] == off:
                    parts[-1][2] += 4
                else:
                    parts.append([ri, off, 4])
            assembly[body] = [(ri, off, n) for ri, off, n in parts]
        return [(a, n) for a, n in runs], assembly

    def plan(self) -> list[tuple[int, int]]:
        """The (addr, len) runs to read at the next stop: the bodies seen since the last step."""
        key = tuple(self.seen) + (self.counter_body,)
        got = self._plans.get(key)
        if got is None:
            if len(self._plans) > 64:
                self._plans.clear()
            got = self._plans[key] = self._compile(key)
        self._key = key
        return got[0]

    def fill(self, runs, data, all_mapped: bool) -> None:
        """Make the stop's reads the cache for the bodies seen (then forget them)."""
        key = self._key
        self.seen = {}
        self.cache = {}
        if not all_mapped or not runs or len(data) != len(runs):
            return
        for body, parts in self._plans[key][1].items():
            self.cache[body] = b"".join(data[ri][off:off + n] for ri, off, n in parts)


class OriginalSession:
    def __init__(self, state: str | Path, emulator: Path | None = None,
                 iso: Path | None = None, log_dir: Path | None = None,
                 ready_timeout: float = 45.0, visible: bool = False,
                 env: dict[str, str] | None = None,
                 data_dir: str | Path | None = None, renderer: int = 13):
        """env: extra environment variables for the emulator process ONLY
        (opt-in; empty = the unchanged launch). The origin's video_compare/ps2.py passes
        DYLD_FALLBACK_LIBRARY_PATH to a folder of FFmpeg libraries for
        PCSX2's Media Capture; they must be built for the emulator's
        architecture (this PCSX2 is x86_64). Nothing in the emulator install
        changes.

        emulator + data_dir (opt-in; data_dir None = the unchanged -portable
        launch of the legacy app, which reads and writes its own portable
        data): run another PCSX2 build, e.g. the local agent-debug fork
        (<fork repo>/build-x64/pcsx2-qt/PCSX2.app/Contents/MacOS/PCSX2), on
        a SCRATCH data folder.  data_dir must lie outside ~/Documents (each
        rebuilt, ad-hoc-signed app needs macOS permission for Documents files
        and, hidden, blocks on that prompt).  The session fills it from
        read-only copies of portable-data/bios and inis/PCSX2.ini (every
        [Folders] entry pointed inside it, PINE on slot 28011, no hotkeys,
        [EmuCore/GS] Renderer = `renderer`, 13 = software, the default here. The
        fork build does have a Metal renderer (17): the recorders launch it with
        Metal), copies the state and the ELF into it, APFS-clones
        the ISO into it (removed again on close) and launches with -datapath.
        Snapshots then go through <data_dir>/PCSX2/sstates; the emulator's
        log is <data_dir>/emulator.log (launch.log stays in log_dir).  The folder keeps
        BIOS copies: delete it after the session.  States of another PCSX2
        save version do not load (Extermination example: v2.6.3 wrote 0x9A55,
        the fork 0x9A59); give each build states it saved."""
        self.state = Path(state).resolve()
        if not self.state.exists():
            raise FileNotFoundError(self.state)
        self.data_dir = Path(data_dir).resolve() if data_dir else None
        if self.data_dir is not None:
            documents = (Path.home() / "Documents").resolve()
            if self.data_dir == documents or documents in self.data_dir.parents:
                raise ValueError(f"data_dir must be outside ~/Documents: {self.data_dir}")
            if self.data_dir == CFG.REFERENCE.resolve() or CFG.REFERENCE.resolve() in self.data_dir.parents:
                raise ValueError(f"data_dir must not be inside {CFG.REFERENCE} (user data)")
        self.renderer = renderer
        self.sstates = self.data_dir / "PCSX2/sstates" if self.data_dir else CFG.SSTATES
        self._iso_clone: Path | None = None
        self.emulator, self.iso = Path(emulator or CFG.DEFAULT_EMULATOR), Path(iso or CFG.DEFAULT_ISO)
        self.log_dir = Path(log_dir) if log_dir else CFG.SESSION_LOGS
        self.ready_timeout = ready_timeout
        self.proc: subprocess.Popen | None = None
        self.pid: int | None = None
        self.visible = visible
        self.env = dict(env or {})
        self.pine: Pine | None = None
        self.debug = DebugServer()
        self.frames_stepped = 0
        self._digest = hashlib.sha256(self.state.read_bytes()).hexdigest()
        self._record = None          # owner record (pcsx2dbg.sessions), see _register_owner
        self._pid_start = None

    # -- lifecycle -------------------------------------------------------
    def __enter__(self) -> "OriginalSession":
        try:
            return self._start()
        except BaseException:
            self.close()
            raise

    def _start(self) -> "OriginalSession":
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._log = open(self.log_dir / "launch.log", "w")
        if self.data_dir is None:
            args = ["-portable", "-fastboot", "-statefile", str(self.state), "-elf", str(CFG.ELF),
                    "-logfile", str(self.log_dir / "emulator.log"), str(self.iso)]
        else:
            state, elf, iso = self._prepare_data_dir()
            # the emulator's own log goes into data_dir too (a Documents path would block it)
            args = ["-datapath", str(self.data_dir), "-fastboot", "-statefile", str(state),
                    "-elf", str(elf), "-logfile", str(self.data_dir / "emulator.log"), str(iso)]
        if self.env:
            self._log.write(f"emulator environment additions: {self.env}\n")
            self._log.flush()
        if self.visible:
            self.proc = subprocess.Popen([str(self.emulator), *args],
                                         stdout=self._log, stderr=subprocess.STDOUT,
                                         env={**os.environ, **self.env} if self.env else None)
            self.pid = self.proc.pid
        else:
            bundle = self.emulator.parents[2]          # .../PCSX2.app
            before = set(self._emulator_pids())
            envargs = [a for k, v in self.env.items() for a in ("--env", f"{k}={v}")]
            subprocess.run(["open", "-g", "-j", "-n", *envargs, "-a", str(bundle), "--args", *args],
                           check=True, stdout=self._log, stderr=subprocess.STDOUT)
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline and self.pid is None:
                fresh = [p for p in self._emulator_pids() if p not in before]
                self.pid = max(fresh) if fresh else None
                time.sleep(0.05)
            if self.pid is None:
                raise RuntimeError("hidden emulator launch: process not found")
        self._register_owner()
        deadline = time.monotonic() + self.ready_timeout
        while time.monotonic() < deadline:
            if not self._alive():
                raise RuntimeError("emulator exited early")
            if not self.visible:
                self._hide()
            try:
                self.pine = Pine()
                if self.u32(CFG.FRAME_COUNTER) > 0:
                    break
            except (OSError, EOFError, RuntimeError):
                self.pine = None
            time.sleep(0.1)
        else:
            raise RuntimeError("original state did not become ready")
        if not self.visible:
            self._hide()
        self.debug.call({"cmd": "pause"})
        self.debug.call({"cmd": "pad_set", "clear": True})
        self.debug.call({"cmd": "set_breakpoint", "address": CFG.LOOP_TOP,
                         "description": "pcsx2_session frame boundary"})
        # Align to a frame boundary so every later step() is exactly one frame.
        self._resume_to_boundary()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _register_owner(self) -> None:
        """Owner record for the legacy app's emulator (pcsx2dbg.sessions; shown by
        `pcsx2_session.py --sessions`), so nobody mistakes it for an orphan.
        The PID's start time guards every later signal against PID reuse."""
        try:
            ss = fork_sessions()
            self._pid_start = ss.proc_start(self.pid)
            token = ss.new_token()
            sid = time.strftime("%Y%m%d-%H%M%S-") + f"{os.getpid()}-legacy-{os.urandom(2).hex()}"
            # a "pcsx2-agent*" folder in the temp dir: `pcsx2dbg.sessions list` scans those
            base = Path(os.environ.get("TMPDIR", "/tmp")) / "pcsx2-agent-session"
            self._record = ss.SessionRecord.create(base, sid, None, ss.owner_identity(owner_label()),
                                                   ss.token_sha(token), None, kind="legacy")
            self._record.add_emulator("legacy", self.pid, self._pid_start, 21512, 28011)
        except Exception as e:  # noqa: BLE001  (the record is bookkeeping; the run goes on)
            self._record = None
            print(f"pcsx2_session: no owner record: {e}", file=sys.stderr)

    def _prepare_data_dir(self) -> tuple[Path, Path, Path]:
        """Scratch -datapath folder (opt-in, see __init__): read-only copies in,
        nothing written back.  Returns the local (state, elf, iso)."""
        root = self.data_dir / "PCSX2"
        folders = {"Bios": "bios", "Snapshots": "snaps", "Savestates": "sstates",
                   "MemoryCards": "memcards", "Logs": "logs", "Cheats": "cheats",
                   "Patches": "patches", "UserResources": "resources", "Cache": "cache",
                   "Textures": "textures", "InputProfiles": "inputprofiles", "Videos": "videos",
                   "DebuggerLayouts": "debuggerlayouts", "DebuggerSettings": "debuggersettings"}
        for sub in ("inis", *folders.values()):
            (root / sub).mkdir(parents=True, exist_ok=True)
        for f in sorted((CFG.SSTATES.parent / "bios").iterdir()):
            if f.is_file():          # copies: the BIOS writes its .nvm/.mec next to the image
                shutil.copyfile(f, root / "bios" / f.name)
        sets = {"Folders": {k: str(root / v) for k, v in folders.items()},
                "EmuCore": {"EnablePINE": "true", "PINESlot": "28011", "SaveStateOnShutdown": "false",
                            "EnableDiscordPresence": "false"},
                "EmuCore/GS": {"Renderer": str(self.renderer)},
                "UI": {"StartPaused": "false", "ConfirmShutdown": "false",
                       "SetupWizardIncomplete": "false", "PauseOnFocusLoss": "false"},
                "AutoUpdater": {"CheckAtStartup": "false"}}
        out, section, seen = [], "", set()
        for line in (CFG.REFERENCE / "inis/PCSX2.ini").read_text().splitlines():
            if line.startswith("[") and line.rstrip().endswith("]"):
                for k, v in sets.get(section, {}).items():
                    if (section, k) not in seen:
                        out.append(f"{k} = {v}")
                section = line.strip()[1:-1]
                out.append(line)
                continue
            key = line.split("=", 1)[0].strip()
            if section == "Hotkeys" and "=" in line:
                continue                 # no host hotkeys in an automated session
            if "=" in line and key in sets.get(section, {}):
                out.append(f"{key} = {sets[section][key]}")
                seen.add((section, key))
                continue
            out.append(line)
        for k, v in sets.get(section, {}).items():
            if (section, k) not in seen:
                out.append(f"{k} = {v}")
        (root / "inis/PCSX2.ini").write_text("\n".join(out) + "\n")
        state = self.data_dir / self.state.name
        shutil.copyfile(self.state, state)
        elf = self.data_dir / CFG.ELF.name
        shutil.copyfile(CFG.ELF, elf)
        iso = self.data_dir / self.iso.name
        if not iso.exists():
            subprocess.run(["cp", "-c", str(self.iso), str(iso)], check=True)   # APFS clone
            self._iso_clone = iso
        return state, elf, iso

    def close(self) -> None:
        if self._iso_clone is not None and self.pid is None:
            self._remove_iso_clone()
        if self.pid is None:
            return
        try:
            self.debug.call({"cmd": "remove_breakpoint", "address": CFG.LOOP_TOP})
            self.debug.call({"cmd": "pad_set", "clear": True})
            self.debug.call({"cmd": "pause"})
        except Exception:
            pass
        self._terminate()
        self.proc = None
        self.pid = None
        if getattr(self, "_record", None) is not None:
            self._record.delete()
            self._record = None
        self._remove_iso_clone()
        if hashlib.sha256(self.state.read_bytes()).hexdigest() != self._digest:
            raise RuntimeError(f"source save state changed: {self.state}")

    def _remove_iso_clone(self) -> None:
        clone, self._iso_clone = self._iso_clone, None
        if clone is not None and clone.is_file() and not clone.is_symlink():
            clone.unlink()

    # -- process helpers -------------------------------------------------------
    def _emulator_pids(self) -> list[int]:
        # anchored: only processes whose command starts with the emulator binary
        out = subprocess.run(["pgrep", "-f", "^" + str(self.emulator)], capture_output=True,
                             text=True).stdout.split()
        return [int(x) for x in out]

    def _alive(self) -> bool:
        if self.proc is not None:
            return self.proc.poll() is None
        try:
            os.kill(self.pid, 0)
            return True
        except OSError:
            return False

    def _hide(self) -> None:
        subprocess.run(["osascript", "-e", 'tell application "System Events" to set visible of '
                        f"(first process whose unix id is {self.pid}) to false"],
                       capture_output=True)

    def _terminate(self) -> None:
        if self.proc is not None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
            return
        start = getattr(self, "_pid_start", None)
        if start is not None and not fork_sessions().proc_alive(self.pid, start):
            return                        # our emulator is gone; the PID may be someone else's now
        try:
            os.kill(self.pid, signal.SIGTERM)
        except OSError:
            return
        for _ in range(50):
            if not self._alive():
                return
            time.sleep(0.1)
        if start is not None and not fork_sessions().proc_alive(self.pid, start):
            return
        try:
            os.kill(self.pid, signal.SIGKILL)
        except OSError:
            pass

    # -- stepping ----------------------------------------------------------
    def _paused(self) -> bool:
        status = self.debug.call({"cmd": "status"})
        return bool(status.get("data", status).get("paused"))

    def _resume_to_boundary(self, timeout: float = 5.0) -> None:
        self.debug.call({"cmd": "resume"})
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._paused():
                return
            time.sleep(0.003)   # tighter polling exhausts local TCP ports
        raise TimeoutError("frame boundary breakpoint did not hit")

    def pad(self, buttons: int | list[str] = 0, lx: int = 0x7F, ly: int = 0x7F,
            rx: int = 0x7F, ry: int = 0x7F) -> None:
        """Hold a full pad state until changed. Sticks: 0x00 = up/left, 0xFF = down/right."""
        if isinstance(buttons, (list, tuple)):
            buttons = sum(PAD[name] for name in buttons)
        self.debug.call({"cmd": "pad_set", "buttons": buttons, "lx": lx, "ly": ly,
                         "rx": rx, "ry": ry})

    def step(self, frames: int = 1, **pad) -> list[int]:
        """Advance whole main-loop frames; optional pad(...) keywords apply first.
        Returns the main-loop counter after each frame."""
        if pad:
            self.pad(**pad)
        counters = []
        for _ in range(frames):
            before = self.u32(CFG.FRAME_COUNTER)
            self._resume_to_boundary()
            after = self.u32(CFG.FRAME_COUNTER)
            if after != before + 1:
                raise RuntimeError(f"frame step skipped: {before} -> {after}")
            counters.append(after)
            self.frames_stepped += 1
        return counters

    # -- memory ------------------------------------------------------------
    def read(self, address: int, size: int) -> bytes:
        assert self.pine
        return self.pine.read(address, size)

    def u32(self, address: int) -> int:
        return struct.unpack("<I", self.read(address, 4))[0]

    def read_f32(self, address: int, count: int = 1) -> tuple[float, ...]:
        return struct.unpack(f"<{count}f", self.read(address, 4 * count))

    def write(self, address: int, data: bytes) -> None:
        self.debug.call({"cmd": "write_memory", "cpu": "ee", "address": hex(address),
                         "data": data.hex()})

    # -- snapshots -----------------------------------------------------------
    def snapshot(self, out_dir: str | Path, slot: int | None = None) -> dict:
        """Save the paused machine to a free slot, extract EE/GS/scratchpad and the
        embedded screenshot into out_dir, and move the slot file there too."""
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        serial = self.state.name.split(".")[0]
        if slot is None:
            used = {int(p.name.split(".")[-2]) for p in self.sstates.glob(f"{serial}.*.p2s")}
            slot = next(s for s in range(16, 64) if s not in used)
        target = self.sstates / f"{serial}.{slot:02d}.p2s"
        if target.exists():
            raise FileExistsError(target)
        assert self.pine
        self.pine.save(slot)
        deadline = time.monotonic() + 10
        size = -1
        while time.monotonic() < deadline:  # wait for the file to be complete
            if target.exists() and target.stat().st_size == size and size > 0:
                break
            size = target.stat().st_size if target.exists() else -1
            time.sleep(0.2)
        else:
            raise RuntimeError("save state was not written")
        for name, dst in (("eeMemory.bin", "eeMemory.bin"), ("GS.bin", "gs.bin"),
                          ("Scratchpad.bin", "scratchpad.bin")):
            (out / dst).write_bytes(extract_zstd_entry(target, name))
        with zipfile.ZipFile(target) as z:
            if "Screenshot.png" in z.namelist():
                (out / "original.png").write_bytes(z.read("Screenshot.png"))
        shutil.move(str(target), out / "state.p2s")
        phase = read_phase(self)
        info = {"source_state": str(self.state), "source_sha256": self._digest,
                "frames_stepped": self.frames_stepped,
                "main_loop_counter": phase["counter"], "vsync_counter": phase["vsync"],
                "frame_index": phase["frame_index"], "field": phase["field"],
                "ee_sha256": hashlib.sha256((out / "eeMemory.bin").read_bytes()).hexdigest()}
        (out / "snapshot.json").write_text(json.dumps(info, indent=2) + "\n")
        return info


class ForkV1Debug(DebugServer):
    """The fork's DebugServer with the legacy tools' stepping protocol.

    Tools written for the legacy backend (the origin's route_census, load_wait_probe,
    gs_conformance, ...) step by `resume` and then poll `status`
    until the VM is paused at the main-loop top or at one of their v1
    breakpoints.  On the fork the frame boundary is the tick PC, not a
    breakpoint, so here:
      resume -> an async `run {until: {ticks: 1}}` (it stops at the next loop
                top, or earlier at a v1 breakpoint / stop probe / memcheck);
      status -> `state` in the v1 shape {alive, paused, pc, cycles};
      pause  -> `halt`.
    Every other command (set_breakpoint, evaluate, read_registers, pad_set,
    write_memory, ...) goes to the fork's v1 parser unchanged."""

    def __init__(self, port: int, client, run_timeout: float = 3600.0, on_mutate=None):
        super().__init__(port)
        self.client = client
        self.on_mutate = on_mutate       # called before a command that may change emulated memory
        self.run_timeout = run_timeout
        self.last_run_seq = None
        self._resume_cycle = None        # EE cycle when the last resume was issued
        self._retried = False

    def _run(self) -> None:
        r = self.client.call("run", until={"ticks": 1}, timeout_s=self.run_timeout, **{"async": True})
        self.last_run_seq = r.get("run_seq")

    def call(self, cmd: dict) -> dict:
        name = cmd.get("cmd")
        if name in ("resume", "continue"):
            st = self.client.call("state")
            if not st.get("paused"):
                return {"ok": True}              # already running (a tool's stall kick)
            self._resume_cycle, self._retried = st.get("ee_cycle"), False
            self._run()
            return {"ok": True}
        if name == "status":
            st = self.client.call("state")
            paused = bool(st.get("paused"))
            if paused and self._resume_cycle is not None and st.get("ee_cycle") == self._resume_cycle \
                    and not self._retried:
                # A state saved at the loop top loads with the PC on the tick PC and the
                # fork counts that tick at once: the run stopped where it started without
                # executing.  That is not a frame (ForkSession._resume_to_boundary): run again.
                self._retried = True
                self._run()
                paused = False
            pc = st.get("pc")
            pc = pc if isinstance(pc, str) else f"0x{int(pc or 0):08x}"
            data = {"alive": True, "paused": paused, "pc": pc,
                    "cycles": int(st.get("ee_cycle") or 0) & 0xFFFFFFFF}
            return {"ok": True, "data": data, **data}
        if name == "pause":
            self.client.call("halt")
            return {"ok": True}
        if self.on_mutate is not None and name not in NO_MEMORY_EFFECT:
            self.on_mutate(name)
        return super().call(cmd)

    def call_many(self, cmds: list[dict], chunk: int = 200) -> None:
        """route_census's PersistentDebug.call_many: many v1 commands (breakpoint
        batches), arm them while paused."""
        with socket.create_connection(("127.0.0.1", self.port), timeout=60) as s:
            buf = b""
            for i in range(0, len(cmds), chunk):
                part = cmds[i:i + chunk]
                s.sendall("".join(json.dumps(c) + "\n" for c in part).encode())
                for _ in part:
                    while b"\n" not in buf:
                        data = s.recv(1 << 16)
                        if not data:
                            raise EOFError("DebugServer closed the connection")
                        buf += data
                    line, buf = buf.split(b"\n", 1)
                    resp = json.loads(line)
                    if not resp.get("ok"):
                        raise RuntimeError(resp)

    def close(self) -> None:
        pass


class ForkSession(OriginalSession):
    """OriginalSession on the agent-debug fork (the default backend;
    docs/PCSX2_FORK.md).

    Same API (step, pad, read, write, snapshot, frames_stepped), launched
    through the fork's own pcsx2dbg launcher: hidden, software renderer, no
    frame limiter, on two trees (fork 0.7.0+).  SCRATCH (`scratch_base`,
    outside ~/Documents): the emulator's data folder with copies of the BIOS
    folder [emulator] bios_dir and of the base ini [emulator] ini, and the
    ISO clone; disposable, removed by the launcher when the instance shuts
    down.  KEEP (`keep_base`: [emulator] keep_root / $PCSX2_AGENT_KEEP, else
    the fork's default <scratch base>/keep): the instance's write root
    (`self.root`, taken from the client, never built by hand) and its log,
    under `self.keep_dir`; no tool deletes them, and neither does this
    driver.  A frame step
    is one fork `run {until: {ticks: 1}}` with the tick PC at the main-loop top
    (the same boundary as the legacy breakpoint, one request instead of a
    resume-and-poll); memory reads stay on PINE (this instance's socket).
    snapshot() saves with the fork's exact `state_save` into the write root
    and takes original.png from `gs_field` (the displayed field).

    The state must be one this build can load: its save version must equal the
    build's (`hello.emulator.save_version`; a stock build's states, and the states
    of another upstream base of the fork, do not load).  A state known not to load
    is refused before the launch when this project launched the same build before
    (check_state_loads), else right after `hello`; a state with an identical
    regenerated twin for this build loads the twin (state_for_build, [emulator]
    regenerated_trees).  fork_state() resolves names through
    <[emulator] fork_states>/manifest.json.
    The session takes the run lock ([emulator] run_lock) itself (waiting up to
    `lock_wait` seconds for another run to finish) and releases it on close;
    the launcher's close shuts the instance down and removes its scratch (BIOS
    copies, ISO clone); no emulator is left running.  close() deletes nothing
    itself: what the session wrote stays in the keep folder until the caller
    moves it or a human removes it (the fork's `sessions clean`).

    After the launch: `self.game` is what runs (`hello.game`: kind, serial,
    crc), `self.timing` the timing model (fork_timing), `self.emu_config` the
    configuration fingerprint (fork_config; None before fork 0.10.0; not named
    `config`, because a subclass's config() method building its launch would be
    hidden by it), `self.identity` what recordings store (fork_identity),
    `self.versions` the client/engine pair.  The project's profile is checked against the running
    game with the fork's own rule (serial and optional crc): a profile for
    another game shuts the instance down and raises, unless
    `allow_profile_mismatch`."""

    boundary_timeout = 30.0
    # run stops that end a step: the loop top, or a pause the caller armed
    STOP_REASONS = ("tick", "breakpoint", "probe", "memwatch", "pc")

    def __init__(self, state: str | Path | None, log_dir: Path | None = None, *,
                 app: Path | None = None, iso: Path | None = None, renderer: int | None = None,
                 scratch_base: Path | None = None, lock: Path | None | object = FROM_CONFIG,
                 lock_wait: float = 3600.0, ready_timeout: float = 120.0,
                 lease_s: int = 1800, rtc: str = "2026-01-01 00:00:00", align: bool = True,
                 boundary_timeout: float | None = None, ini_overrides: dict | None = None,
                 mtvu: bool | None = None, label: str | None = None, step_ticks: bool | None = None,
                 upstream_blocks: bool | None = None, keep_base: Path | None = None,
                 probe_blocks: str | None = None, allow_profile_mismatch: bool = False,
                 bios_only: bool = False, **_ignored):
        """app / iso / renderer / lock: None (lock: FROM_CONFIG) = the project config's
        value ([emulator] fork_app, iso, run_lock; renderer 13 = software, or env
        PS2_PCSX2_FORK_RENDERER); lock=None = take no run lock (a lane whose parent
        holds it).  The BIOS folder and the base ini are always the project's
        ([emulator] bios_dir, ini).
        keep_base: the keep root this session's write root goes under; None = the
        project's ([emulator] keep_root / $PCSX2_AGENT_KEEP), else the fork's default
        under the scratch base (in the temp directory: fine for a probe, wrong for
        anything the project relies on).
        probe_blocks: "split" | "whole" | None.  None = the profile's
        timing.probe_blocks, else the engine's default (whole since fork 0.8.0).  A tool
        that REPLAYS a recording passes probe_blocks_for(<the recording's metadata>): a
        recording is exact only under the timing model that made it.
        allow_profile_mismatch: keep an instance whose running game is not the profile's
        (another pressing of the same program whose addresses are known to be equal).
        state None = a cold boot of the disc (fixed RTC `rtc`, so boots repeat).
        bios_only: boot the BIOS with no disc (state must be None).  Needs no game, no
        ISO and no profile: no tick PC is set and nothing is aligned, so step() does not
        apply; advance with run_vsyncs().  It is the smallest live check of an install
        (test_pcsx2_session_fork.py --bios) and of the configuration a project runs under.
        A state load starts paused ([UI] StartPaused), so nothing runs between
        the load and the first request.  align False = stay exactly on the loaded
        state (no first step); True = one `run {ticks: 1}` to the main-loop top
        (a state saved at the loop top stays where it is: the fork counts the
        tick at the loaded PC without executing).  Either way step(n) advances
        exactly n frames (see _resume_to_boundary)."""
        self.align = align
        # Block mode (DebugServer 0.4.0): canonical blocks are the engine's default and what makes
        # restore-then-run equal the straight run.  None = the project's [emulator] blocks
        # (PS2_PCSX2_BLOCKS wins), "canonical" unless the project says otherwise.  Only a project
        # whose recordings were made on upstream block shapes (before 0.4.0; timing model 1) sets
        # "upstream", because those replay exactly only that way.
        # (Extermination example: its states and first takes predate 0.4.0, so its config says
        # blocks = "upstream"; the origin's driver had that as its built-in default.)
        self.upstream_blocks = (CFG.BLOCKS == "upstream"
                                if upstream_blocks is None else bool(upstream_blocks))
        # Probe block shape (DebugServer 0.8.0): whole blocks are the engine's default and have no
        # observer effect at a branch target; recordings made by 0.4.0-0.7.x with the tick armed
        # were timed with split blocks and replay exactly only with them.
        if probe_blocks not in (None, "split", "whole"):
            raise ValueError(f'probe_blocks: "split", "whole" or None, not {probe_blocks!r}')
        self.probe_blocks = probe_blocks if probe_blocks is not None else CFG.PROBE_BLOCKS
        self.allow_profile_mismatch = bool(allow_profile_mismatch)
        # step_ticks (DebugServer 0.3.0): the pad, the tick and the repeated reads in ONE request on
        # the session's connection (docs/PIPELINE_PERF.md section 8).  False (or env
        # PS2_PCSX2_STEP_TICKS=0) = the earlier path: pad_set on a second connection,
        # run {ticks: 1}, every read over PINE.
        self.step_ticks = (_env("STEP_TICKS", "1") != "0") if step_ticks is None else step_ticks
        self._pending_pad: dict | None = None
        self.pad_unconfirmed = 0
        # The pad hold tripwire (GUIDED-38, FULL_RUN_PLAN 40): the hold this session last sent, and
        # every step whose stop found the controller holding something else (`pad.now` of the
        # step_ticks reply, free).  Only the session's own requests set the hold, so a difference is
        # something outside the session writing the controller between the hold's vsync and the
        # stop: the game may have read it, and input.log never shows it.  pad_strict (the guided
        # run) ends the try there with a TransportError (a host failure, not a game condition).
        self._hold: dict | None = None
        self.pad_interference: list[dict] = []
        self.pad_strict = False
        self.ini_overrides = dict(ini_overrides or {})   # {section: {key: value}} for the scratch ini
        # VU1 on its own thread (None = the base ini's vuThread; on in the origin's ini).  With it on,
        # VU1 runs on host timing: GS memory at a loop top can differ between two runs whose
        # EE state is identical (measured 2026-10-09, route beat 00), so pixel captures
        # turn it off (route_capture's --fork-mtvu).
        self.mtvu = FORK_MTVU if mtvu is None else mtvu
        if boundary_timeout:
            self.boundary_timeout = boundary_timeout
        self.state = recorded_path(state).resolve() if state is not None else None
        if self.state is not None and not self.state.exists():
            self.state = recorded_state(self.state).resolve()   # removed after an emulator move: its twin
            if not self.state.exists():
                raise FileNotFoundError(self.state)
        self.bios_only = bool(bios_only)
        if self.bios_only and self.state is not None:
            raise ValueError("bios_only: a BIOS boot loads no state (state must be None)")
        self.rtc = rtc
        self.app = Path(app or CFG.FORK_APP)
        self.state_requested = self.state
        if self.state is not None:
            self.state = state_for_build(self.state, self.app).resolve()
        self.state_save_version: str | None = None
        self.iso = None if self.bios_only else Path(iso or CFG.DEFAULT_ISO)
        self.renderer = int(_env("FORK_RENDERER", "13")) if renderer is None else renderer
        lock = CFG.RUN_LOCK if lock is FROM_CONFIG else lock
        self.emulator = self.app / "Contents/MacOS/PCSX2"
        # the default is a "pcsx2-agent*" folder in the temp dir, which `sessions list` scans
        self.scratch_base = Path(scratch_base or Path(os.environ.get("TMPDIR", "/tmp")) / "pcsx2-agent-session")
        documents = (Path.home() / "Documents").resolve()
        if documents in self.scratch_base.resolve().parents:
            raise ValueError(f"scratch must be outside ~/Documents: {self.scratch_base}")
        keep = keep_base if keep_base is not None else CFG.KEEP_ROOT
        self.keep_base = _checked_keep_root(Path(keep)) if keep is not None else None
        self.lock, self.lock_wait = (Path(lock) if lock else None), lock_wait
        self.log_dir = Path(log_dir) if log_dir else CFG.SESSION_LOGS
        self.ready_timeout, self.lease_s = ready_timeout, lease_s
        self.data_dir = None
        self.sstates = None
        self.visible = False
        self.env = {}
        self.proc = None
        self.pid: int | None = None
        self.pine: Pine | None = None
        self.debug = DebugServer()
        self.frames_stepped = 0
        self.hello: dict = {}
        self.game: dict | None = None        # hello.game (fork 0.6.0+): kind, serial, crc, title
        self.timing: dict = {}               # fork_timing(hello): timing_model, probe_blocks, engine
        self.emu_config: dict | None = None  # fork_config(hello): fingerprint, reference (fork 0.10.0+)
        self.identity: dict = {}             # fork_identity(hello): what recordings store
        self.versions: dict | None = None    # the client's compatibility() with this engine
        self.profile_check: dict | None = None
        self._fs = None
        self._inst = None
        self._client = None
        self._locked = False
        self._snaps = 0
        self._iso_clone = None
        self._digest = hashlib.sha256(self.state.read_bytes()).hexdigest() if self.state else None
        self._ee_cycle = None   # EE cycle of the last stop (a tick stop without execution is not a frame)
        # ownership (pcsx2dbg.sessions): one token for the run lock and the launcher session
        self.label = label or owner_label()
        self.token = fork_sessions().new_token()
        self._runlock = None

    def _take_lock(self) -> None:
        """The run lock with this session's owner record (pcsx2dbg.sessions.RunLock:
        mkdir + owner.json; released only by this object)."""
        if self.lock is None:
            return
        rl = fork_sessions().RunLock(self.lock, self.label, self.token)
        try:
            rl.acquire(self.lock_wait, 2.0)
        except TimeoutError as e:
            raise RuntimeError(f"run lock {self.lock} still held after {self.lock_wait:.0f} s: {e}") from None
        self._runlock, self._locked = rl, True

    def _wait_no_emulator(self) -> None:
        """Runs that predate the lock (legacy route_capture) share PINE's socket
        and port 21512: never start while any PCSX2 emulator process exists."""
        deadline = time.monotonic() + self.lock_wait
        while emulator_running():
            if time.monotonic() > deadline:
                raise RuntimeError("another PCSX2 emulator is still running")
            time.sleep(2)

    def _check_state_version(self) -> None:
        """Refuse, before anything is launched, a state this build cannot load (known when
        this project launched the same build before: build_save_version)."""
        if self.state is not None:
            self.state_save_version = check_state_loads(self.state, self.app)

    def _after_hello(self, hello: dict) -> None:
        """Everything a session learns from `hello`: the server and client check, the
        timing model, the configuration and the identity, the build's save version (a state
        this build cannot load ends the session here), the probe block shape asked for, and
        the profile against the running game.  GuidedSession (record_guided_run.py) calls
        it too."""
        self.versions = check_fork_server(hello)
        self.hello = hello.get("emulator", {})
        self.game = hello.get("game")
        self.timing = fork_timing(hello)
        self.emu_config = fork_config(hello)
        self.identity = fork_identity(hello, self.app)
        remember_build_save_version(self.app, self.hello.get("save_version"))
        if self.state is not None:
            why = state_version_error(self.state, self.state_save_version, self.hello.get("save_version"), self.app)
            if why:
                raise RuntimeError(why)
        if getattr(self, "probe_blocks", None) in ("split", "whole") \
                and self.timing["probe_blocks"] != self.probe_blocks:
            # an engine before 0.8.0 knows split blocks only; a client before 0.8.0 ignores the option
            raise RuntimeError(f"asked for {self.probe_blocks} probe blocks, the instance runs "
                               f"{self.timing['probe_blocks']} (engine {self.timing['engine']}): "
                               "rebuild the emulator and use the client from the same tree")
        self.profile_check = self._check_profile(hello)

    def _wait_vm(self, c) -> None:
        """wait_vm, and when the VM never starts, say whether the state's save version is
        why (a state the build cannot load never starts the VM)."""
        try:
            c.wait_vm(self.ready_timeout)
        except BaseException:
            try:
                self._after_hello(c.call("hello"))
            except (Exception, TransportError) as e:
                if "save version" in str(e):
                    raise RuntimeError(str(e)) from None
            raise

    def _start(self) -> "ForkSession":
        fork_python()
        from pcsx2dbg.launcher import Session, LaunchConfig   # the fork's MIT launcher
        self._check_state_version()
        self.log_dir.mkdir(parents=True, exist_ok=True)
        lane = FORK_LANE
        if lane is not None:
            # a lane (the origin's tools/route_lanes.py): the parent holds the run lock
            held = _env("FORK_LOCK_HELD")
            if not (1 <= lane <= 40) or not held or not fork_sessions().lock_held_by_ancestor(Path(held)):
                raise RuntimeError(f"lane {lane}: the run lock {held} is not held by this process's parent")
        else:
            self._take_lock()
            self._wait_no_emulator()
        self.scratch_base.mkdir(parents=True, exist_ok=True)
        session_kw = {}
        if self.keep_base is not None:
            session_kw["keep_base"] = self.keep_base        # fork 0.7.0+: where the write root goes
        self._fs = Session(scratch_base=self.scratch_base, lock=None, label=self.label, token=self.token,
                           held_lock=Path(_env("FORK_LOCK_HELD")) if lane is not None
                           else (self.lock if self._locked else None), **session_kw)
        self._fs.open()
        # A cold boot runs the disc's own boot ELF (an -elf override on a cold boot
        # leaves the EE in the kernel: "Failed to read ELF"); a state load gets
        # -elf and starts paused, so nothing runs before the first request.
        cfg = LaunchConfig(app=self.app, bios_dir=CFG.BIOS_DIR, ini=CFG.FORK_INI,
                           iso=self.iso, bios_only=getattr(self, "bios_only", False),
                           elf=CFG.ELF if self.state else None,
                           mtvu=getattr(self, "mtvu", None), upstream_blocks=self.upstream_blocks,
                           statefile=self.state, renderer=self.renderer, unlimited=True,
                           lease_s=self.lease_s, rtc=None if self.state else self.rtc,
                           ini_overrides={**({"UI": {"StartPaused": "true"}} if self.state else {}),
                                          **getattr(self, "ini_overrides", {})})
        if getattr(self, "probe_blocks", None) == "split":
            cfg.split_probe_blocks = True                   # fork 0.8.0+: the 0.4.0-0.7.x timing
        if lane is not None:
            cfg.port, cfg.pine_slot = LANE_PORT_BASE + lane, LANE_PINE_BASE + lane
        self._inst = self._fs.launch("orig", cfg)
        self.pid = self._inst.pid
        self._client = c = self.make_client()
        # before anything can raise: close() clears the pad through self.debug, and the
        # default one talks to port 21512, which in a lane is another session's emulator
        self.debug = ForkV1Debug(self._inst.port, c, on_mutate=self._vm_mutated)
        self._wait_vm(c)
        self._after_hello(c.call("hello"))
        self.load_state_info = c.call("state")
        c.call("halt")
        self.debug.call({"cmd": "pad_set", "clear": True})
        bios_only = getattr(self, "bios_only", False)
        if not bios_only:                                   # a BIOS boot has no game loop to tick on
            c.call("set_tick_pc", pc=CFG.LOOP_TOP)
        deadline = time.monotonic() + self.ready_timeout
        while True:
            try:
                # 60 s: a fork read under heavy host load (a parallel build) took over 5 s once
                self.pine = self.make_pine()
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.1)
        (self.log_dir / "launch.log").write_text(json.dumps(
            {"instance": self._inst.info(), "hello": self.hello, "state": str(self.state),
             "blocks": "upstream" if self.upstream_blocks else "canonical",
             **self.identity, "state_requested": str(self.state_requested),
             "state_save_version": self.state_save_version,
             "game": self._game_id(), "versions": self.versions, "profile_check": self.profile_check,
             "root": str(self.root), "keep_dir": str(self.keep_dir)}, indent=1) + "\n", encoding="utf-8")
        self._ee_cycle = c.call("state").get("ee_cycle")
        if self.align and not bios_only:
            self._run_tick()
        return self

    # -- where the session's files are (fork 0.7.0+) --------------------------------------
    @property
    def root(self) -> Path:
        """The instance's write root: every path given to the emulator (state_save, gs_field,
        capture_start, input_log, tables) is relative to it.  Always the client's own value
        (`Instance.root`; since fork 0.7.0 a folder under the keep root, before that
        <scratch>/<session>/<instance>/root): never build it from the scratch folder."""
        if self._inst is None:
            raise RuntimeError("no instance: the write root exists only while the session is open")
        return Path(self._inst.root)

    @property
    def keep_dir(self) -> Path:
        """The fork session's keep folder (<keep root>/<session id>): the write root and the
        emulator's logs are inside it, and no tool deletes it.  With a client before 0.7.0
        (no keep folder) this is the write root's parent."""
        if self._fs is None:
            raise RuntimeError("no session: the keep folder exists only while the session is open")
        keep = getattr(self._fs, "keep_dir", None)
        return Path(keep) if keep is not None else self.root.parent

    def _game_id(self) -> dict | None:
        """{kind, serial, crc} of what runs (hello.game), for the session's own metadata."""
        if not isinstance(self.game, dict):
            return None
        return {k: self.game.get(k) for k in ("kind", "serial", "crc")}

    def _check_profile(self, hello: dict) -> dict | None:
        """The project's profile against the running game, by the fork's own rule
        (pcsx2dbg.profile.Profile.require_game, fork 0.6.0+: the serial, and the crc when
        the profile names one).  A profile for another game: the instance is shut down and
        the fork's ProfileMismatch is raised (its addresses would be wrong here), unless
        allow_profile_mismatch.  Returns the check {checked, match, profile, running, why},
        or None when the project names no profile or the client predates the check."""
        path = CFG.project.emulator_profile_path()
        if path is None:
            return None
        try:
            from pcsx2dbg.profile import Profile   # the fork's MIT client
        except ImportError:
            return None
        prof = Profile.load(path)
        if not hasattr(prof, "require_game"):       # a client before 0.6.0
            return None
        try:
            return prof.require_game(hello, allow_mismatch=getattr(self, "allow_profile_mismatch", False))
        except Exception:
            self.close()                            # shuts the instance down, releases the run lock
            raise

    # -- the driver's transport rules (docs/PIPELINE_PERF.md section 8) -------------------
    def make_client(self) -> GuardedClient:
        """The session's own DebugServer connection: a timeout or a drop is a TransportError
        (EmulatorBusyError / EmulatorGoneError when the fork's client says which)."""
        return GuardedClient(self._inst.port, before=self._before_command,
                             process_report=getattr(self._inst, "process_report", None))

    def make_pine(self) -> Pine:
        """PINE for memory reads (60 s: a fork read under heavy host load took over 5 s once);
        with step_ticks the repeated reads are prefetched at each stop."""
        # the prefetch plan is built around the game's loop counter: a BIOS boot has none
        cls = PrefetchPine if self.step_ticks and not getattr(self, "bios_only", False) else Pine
        return cls(self._inst.pine_socket, timeout=60.0)

    def _vm_mutated(self, cmd: str | None = None) -> None:
        if isinstance(self.pine, PrefetchPine):
            self.pine.invalidate()

    def _before_command(self, cmd: str | None) -> None:
        """Before every command on the session's connection: a pad set since the last step goes
        out before anything else runs the VM, and a command that may change memory drops the
        prefetch cache."""
        if cmd == "run":
            self.flush_pad()
        if cmd not in NO_MEMORY_EFFECT:
            self._vm_mutated(cmd)

    def pad(self, buttons: int | list[str] = 0, lx: int = 0x7F, ly: int = 0x7F,
            rx: int = 0x7F, ry: int = 0x7F) -> None:
        """With step_ticks the pad is held back and goes out inside the next step (the same
        transaction: it reaches the controller at the step's first vsync, as a pad_set sent
        while paused would).  Without it, the earlier pad_set."""
        if isinstance(buttons, (list, tuple)):
            buttons = sum(PAD[name] for name in buttons)
        if self.step_ticks:
            self._pending_pad = {"buttons": int(buttons), "lx": lx, "ly": ly, "rx": rx, "ry": ry}
            return
        super().pad(buttons, lx, ly, rx, ry)

    def flush_pad(self) -> None:
        """Send a held-back pad now (before a run that is not a step)."""
        p = self._pending_pad
        if p is not None and self._client is not None:
            self._client.call("pad_set", **p)
            self._pending_pad = None
            self._hold = p

    def _run_tick(self, timeout: float | None = None) -> dict:
        timeout = timeout or self.boundary_timeout
        if self.step_ticks:
            pad = self._pending_pad
            runs = self.pine.plan() if isinstance(self.pine, PrefetchPine) else []
            r = self._client.step_ticks(1, pad=pad, reads=runs or None, timeout_s=timeout, read_format="base64")
            now = (r.get("pad") or {}).get("now") or {}
            if pad is not None:
                self._pending_pad = None          # only a request that came back sent it
                self._hold = pad
                if now and (now.get("lx"), now.get("ly")) != (pad["lx"], pad["ly"]):
                    self.pad_unconfirmed += 1
            elif self._hold is not None and now and r.get("vsyncs_run", 1) and not _pad_equal(now, self._hold):
                stop = r.get("stop", {})
                self.pad_interference.append(dict(tick=stop.get("tick"), vsync=stop.get("vsync"),
                                                  hold=dict(self._hold), now=dict(now)))
                if self.pad_strict:
                    raise TransportError(f"the pad hold changed outside the session at tick {stop.get('tick')} "
                                         f"(vsync {stop.get('vsync')}): held {self._hold}, the controller {now}")
            if isinstance(self.pine, PrefetchPine):
                self.pine.fill(runs, r.get("data") or [], bool(r.get("reads_all_mapped", True)))
        else:
            r = self._client.call("run", until={"ticks": 1}, timeout_s=timeout, timeout=timeout + 60)
        stop = r.get("stop", {})
        if stop.get("reason") not in self.STOP_REASONS:
            # the host's wall clock ran out (or something else paused the VM): not a game condition
            raise TransportError(f"frame boundary not reached: {stop}")
        executed = stop.get("ee_cycle") != self._ee_cycle
        self._ee_cycle = stop.get("ee_cycle")
        stop["executed"] = executed
        return stop

    def run_vsyncs(self, vsyncs: int, timeout: float | None = None) -> dict:
        """Run `vsyncs` vsyncs and return the stop ({reason, vsync, ee_cycle, iop_cycle,
        ...}).  For stretches with no tick (a BIOS boot, a movie or a load that runs
        inside one main-loop pass); frames of the game are step().  A stop for any other
        reason than the vsync count is a host failure, never a game answer."""
        timeout = timeout or max(self.boundary_timeout, 30.0)
        r = self._client.call("run", until={"vsyncs": int(vsyncs)}, timeout_s=timeout, timeout=timeout + 60)
        stop = r.get("stop", {})
        if stop.get("reason") != "vsync":
            raise TransportError(f"run of {vsyncs} vsyncs ended early: {stop}")
        self._ee_cycle = stop.get("ee_cycle")
        return stop

    def _resume_to_boundary(self, timeout: float | None = None) -> None:
        """One whole frame: run to the next main-loop top.  A state saved at the
        loop top loads with the PC on the tick PC, and the fork counts that tick
        at once: the first run {ticks: 1} after such a load stops where it
        started, with no EE cycle executed.  That stop is not a frame, so the
        run is repeated (once: the next one always executes).  As on the legacy
        app, the run also ends at a v1 breakpoint, stop probe or memcheck the
        caller armed (step() then reports the skipped frame)."""
        if not self._run_tick(timeout)["executed"]:
            if not self._run_tick(timeout)["executed"]:
                raise RuntimeError("frame step: two tick stops without executing")

    def _paused(self) -> bool:
        return bool(self._client.call("state").get("paused"))

    def write(self, address: int, data: bytes) -> None:
        self._vm_mutated("write_memory")
        self.debug.call({"cmd": "write_memory", "cpu": "ee", "address": hex(address),
                         "data": data.hex()})

    def snapshot(self, out_dir: str | Path, slot: int | None = None) -> dict:
        """Exact fork save (state_save) of the paused machine into out_dir/state.p2s,
        plus eeMemory.bin, gs.bin, scratchpad.bin and original.png (gs_field)."""
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        self._snaps += 1
        rel = f"snap/{CFG.SERIAL}.snap{self._snaps:03d}.p2s"
        sv = self._client.call("state_save", path=rel, timeout=300)
        src = self.root / rel
        for name, dst in (("eeMemory.bin", "eeMemory.bin"), ("GS.bin", "gs.bin"),
                          ("Scratchpad.bin", "scratchpad.bin")):
            (out / dst).write_bytes(extract_zstd_entry(src, name))
        field = self._client.call("gs_field", path=f"snap/field{self._snaps:03d}.png")
        # moved, not copied: a write root left empty lets the launcher drop the keep folder at close
        shutil.move(str(self.root / f"snap/field{self._snaps:03d}.png"), out / "original.png")
        shutil.move(str(src), out / "state.p2s")
        side = src.with_name(src.name + ".json")      # the fork's provenance side file (0.10.0+)
        if side.exists():
            shutil.move(str(side), out / "state.p2s.json")
        phase = read_phase(self)
        info = {"emulator": "fork", "fork_rev": self.hello.get("rev"), "fork_hash": self.hello.get("hash"),
                "save_version": sv.get("save_version"), "source_state": str(self.state),
                # the instance: timing model (replay under the same one: probe_blocks_for),
                # configuration, engine, save version, build (fork_identity); what was running
                **self.identity, "game": self._game_id(),
                "source_sha256": self._digest, "frames_stepped": self.frames_stepped,
                "main_loop_counter": phase["counter"], "vsync_counter": phase["vsync"],
                "frame_index": phase["frame_index"], "field": phase["field"],
                "fork_vsync": sv.get("vsync"), "fork_tick": sv.get("tick"),
                # the displayed field's facts (gs_field); "field" above is the game's own field byte
                "gs_field": {k: field.get(k) for k in ("width", "height", "psm", "rgba_xxh3", "renderer")},
                "ee_sha256": hashlib.sha256((out / "eeMemory.bin").read_bytes()).hexdigest()}
        (out / "snapshot.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
        return info

    def close(self) -> None:
        """Shut the instance down and release the run lock.  Deletes nothing itself: the
        fork's launcher removes the disposable scratch (BIOS copies, the emulator's data
        folder, the ISO clone) once the emulator is gone, and what the session wrote stays
        in its keep folder (fork 0.7.0+).  A driver that removed "its" session folder was
        the defect the fork's two trees exist to rule out."""
        if self._fs is None and not self._locked:
            return
        try:
            if self._client is not None:
                try:
                    self.debug.call({"cmd": "pad_set", "clear": True})
                except (Exception, TransportError):
                    pass
                self._client.close()
            if self.pine is not None:
                try:
                    self.pine.s.close()
                except OSError:
                    pass
                self.pine = None
            if self._fs is not None:
                self._fs.close()             # shuts the instance down; the launcher removes its scratch
        finally:
            self._fs = self._inst = self._client = None
            self.pid = None
            if self._locked and self._runlock is not None:
                self._locked = False
                try:
                    self._runlock.release()      # refuses a lock this object does not hold
                except Exception as e:  # noqa: BLE001
                    print(f"pcsx2_session: run lock not released: {e}", file=sys.stderr)
        if self.state and hashlib.sha256(self.state.read_bytes()).hexdigest() != self._digest:
            raise RuntimeError(f"source save state changed: {self.state}")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(
        description="Step the original game and snapshot it.  Default emulator: the agent-debug "
                    "fork; a stock PCSX2 with PINE + a v1 DebugServer is --emulator legacy.")
    ap.add_argument("state", nargs="?", help="fork: a fork-states manifest key or alias (e.g. 04, slot01, "
                                  "phase/04) or an old legacy-state path the manifest "
                                  "replaces; legacy: a .p2s path or a 2-digit user slot (never modified)")
    ap.add_argument("--frames", type=int, default=1)
    ap.add_argument("--buttons", default="", help="comma list, e.g. CROSS,R1")
    ap.add_argument("--lx", type=lambda v: int(v, 0), default=0x7F)
    ap.add_argument("--ly", type=lambda v: int(v, 0), default=0x7F)
    ap.add_argument("--snapshot", help="output directory for a final snapshot")
    ap.add_argument("--visible", action="store_true", help="legacy only: show the emulator window")
    ap.add_argument("--emulator", default=DEFAULT_BACKEND,
                    help="'fork' (default; env PS2_PCSX2_BACKEND): ForkSession on the agent-debug "
                         "fork, the state resolved through <fork_states>/manifest.json, run lock and "
                         "scratch automatic; 'legacy': the stock app at [emulator] legacy_app; or a "
                         "PCSX2 binary path launched the legacy way (with --data-dir)")
    ap.add_argument("--generation", choices=["auto", *GENERATIONS], default="auto",
                    help="fork: which fork-state generation (auto = the phase-locked state when the "
                         "manifest has one, else the base state; see docs/PCSX2_FORK.md)")
    ap.add_argument("--data-dir", type=Path,
                    help="with a binary path: scratch -datapath folder outside ~/Documents")
    ap.add_argument("--renderer", type=int, default=13, help="[EmuCore/GS] Renderer (13 = software)")
    own = ap.add_argument_group("session ownership (never stop what you did not start; docs/PCSX2_FORK.md)")
    own.add_argument("--sessions", action="store_true",
                     help="list every recorded emulator session: owner PID/label/alive, age, emulator PIDs, "
                          "alive, and the run lock's holder; starts nothing")
    own.add_argument("--reap", action="store_true",
                     help="remove only sessions whose owner process is dead AND whose emulators are gone")
    own.add_argument("--reap-lock", action="store_true",
                     help="with --reap: also remove the run lock if its holder is dead and no recorded "
                          "emulator is alive")
    own.add_argument("--dry-run", action="store_true", help="with --reap: report only")
    own.add_argument("--stop", metavar="SESSION_ID",
                     help="stop a session you own (this process tree, or --token from its launch)")
    own.add_argument("--token", help="with --stop: the session's token")
    a = ap.parse_args()
    if a.sessions or a.reap or a.stop:
        ss = fork_sessions()
        if a.sessions:
            ss._print_table(ss.list_sessions())
        if a.reap:
            print(json.dumps(ss.reap(dry_run=a.dry_run, locks=a.reap_lock), indent=1))
        if a.stop:
            try:
                print(json.dumps(ss.stop_session(a.stop, a.token), indent=1))
            except (ss.OwnershipError, KeyError) as e:
                sys.exit(f"refused: {e}")
        sys.exit(0)
    if not a.state:
        ap.error("a state is required (or --sessions / --reap / --stop)")
    names = [b for b in a.buttons.split(",") if b]
    if a.emulator == "fork":
        gen = a.generation
        if gen == "auto":
            try:
                path = fork_state(a.state, "phase")
            except KeyError:
                path = fork_state(a.state, "base")
        else:
            path = fork_state(a.state, gen)
        print(json.dumps({"emulator": "fork", "state": str(path)}))
        session = ForkSession(path, renderer=a.renderer)
    else:
        emulator = CFG.DEFAULT_EMULATOR if a.emulator == "legacy" else Path(a.emulator)
        session = OriginalSession(resolve_state(a.state, "legacy"), emulator=emulator,
                                  visible=a.visible, data_dir=a.data_dir, renderer=a.renderer)
    with session as s:
        counters = s.step(a.frames, buttons=names, lx=a.lx, ly=a.ly)
        print(json.dumps({"counters": [counters[0], counters[-1]] if counters else [],
                          "phase": read_phase(s)}))
        if a.snapshot:
            print(json.dumps(s.snapshot(a.snapshot), indent=2))
