#!/usr/bin/env python3
"""ForkSession frame steps: a tick stop that executed nothing is not a frame.

Origin: <decomp>/tools/test_pcsx2_session_fork.py @ 544da74c
Status: generic (the unit checks: no emulator, no config, < 1 s; --bios: a BIOS-only
        live check that needs no game); --live is needs-config
Adapt:  --live needs ps2project.toml and a fork state saved at the main-loop top; name
        it with --state (a fork-states manifest key or alias).  --bios needs the fork's
        checkout with a built emulator (--fork or $PS2_PCSX2_FORK_REPO) and the user's
        BIOS folder ($PCSX2_AGENT_BIOS_DIR); it prints SKIPPED with the reason otherwise.
Fork:   the driver under test was adapted to the general fork's client 23474dc19
        (version 0.8.0) and, for the configuration fingerprint, to 86b653378 (0.10.0).
        The unit checks pass with and without the fork's client on the path (28/28
        before the migration checks; 40/40 with them, 2026-12-06, without the client).
        --bios was RUN against the fork's emulator at 484716df6 (engine and client
        0.11.0, macOS, x86_64 under Rosetta 2): 50/50 with the unit checks (22 live).
        --live (a game state) was not run from this library.
        The checks added for 0.8.0 and 0.10.0 (timing model, busy/gone mapping, keep root,
        the configuration fingerprint) are this library's own; they use a stand-in for the fork's client module, so they need
        neither the fork nor a config.
        migration_checks() (2026-12-06, this library's own, after the origin's move to
        another emulator base): the save-version rule, recorded paths after a
        repository move, regenerated twins, emulator detection by process name, and
        that ForkSession has no `config` attribute to hide a subclass's config().
History: the origin's unit checks had gone stale against the driver (the fake session
        lacked `step_ticks`, and a non-tick stop is now a TransportError, not a
        TimeoutError). Both were fixed here first and ported back to the origin in
        0183ab84, so the two copies agree again; the unit checks were run in this
        library (4/4).

A fork state saved at the main-loop top loads with the PC on the tick PC, and
the fork counts that tick at once: the first `run {until: {ticks: 1}}` after
the load stops where it started.  With align=False, step() used to take that
stop for a frame and raise "frame step skipped".

    # the unit checks need no emulator (< 1 s)
    python3 test_pcsx2_session_fork.py
    # plus a hidden BIOS-only session through the driver: no game, no profile (about
    # 10 s; takes the run lock $PCSX2_AGENT_LOCK, or one of its own; leaves nothing
    # running; skipped with a reason without the fork, a build or a BIOS folder)
    python3 test_pcsx2_session_fork.py --bios --fork <the fork's checkout>
    # plus a live check on the agent-debug fork (about 15 s; takes the run
    # lock, runs hidden, leaves nothing running)
    python3 test_pcsx2_session_fork.py --live --state 04
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pcsx2_session as ps  # noqa: E402


class FakeClient:
    """Replies to `run` with the queued stops, in order."""

    def __init__(self, stops: list[dict]):
        self.stops = list(stops)
        self.runs = 0

    def call(self, cmd: str, **_kw) -> dict:
        assert cmd == "run", cmd
        self.runs += 1
        return {"stop": self.stops.pop(0)}


def fake_session(start_cycle: int, stops: list[dict]) -> tuple[ps.ForkSession, FakeClient]:
    s = object.__new__(ps.ForkSession)   # no launch: only the stepping logic is under test
    s._client = FakeClient(stops)
    s._ee_cycle = start_cycle
    s.boundary_timeout = 30.0
    s.step_ticks = False                 # the `run {ticks: 1}` path (FakeClient has no step_ticks)
    return s, s._client


def tick(cycle: int) -> dict:
    return {"reason": "tick", "pc": "0x00100000", "ee_cycle": cycle}   # the pc is not read


def unit() -> list[tuple[str, bool]]:
    out = []
    # loaded at the loop top: the first stop executed nothing, the second is the frame
    s, c = fake_session(1000, [tick(1000), tick(5000)])
    s._resume_to_boundary()
    out.append(("zero-advance stop after a load is repeated", c.runs == 2 and s._ee_cycle == 5000))
    # an ordinary step: one run
    s, c = fake_session(5000, [tick(9000)])
    s._resume_to_boundary()
    out.append(("ordinary step is one run", c.runs == 1 and s._ee_cycle == 9000))
    # two stops without execution: an error, not a silent frame
    s, c = fake_session(5000, [tick(5000), tick(5000)])
    try:
        s._resume_to_boundary()
        out.append(("two zero-advance stops raise", False))
    except RuntimeError:
        out.append(("two zero-advance stops raise", c.runs == 2))
    # a stop that is not the tick (the host's timeout) is a transport failure, not a frame
    s, c = fake_session(5000, [{"reason": "timeout", "ee_cycle": 7000}])
    try:
        s._resume_to_boundary()
        out.append(("non-tick stop raises TransportError", False))
    except ps.TransportError:
        out.append(("non-tick stop raises TransportError", True))
    return out


def timing_checks() -> list[tuple[str, bool]]:
    """fork_timing / probe_blocks_for: which timing model an instance runs, and what a
    recording's own metadata asks a replay to launch with."""
    out = []
    new = {"server_version": "0.8.0", "emulator": {"canonical_blocks": True, "probe_blocks": "whole",
                                                   "timing_model": 3}}
    out.append(("fork_timing: an 0.8.0 engine reports whole blocks, model 3",
                ps.fork_timing(new) == {"timing_model": 3, "probe_blocks": "whole", "engine": "0.8.0"}))
    split = {"server_version": "0.8.0", "emulator": {"canonical_blocks": True, "probe_blocks": "split",
                                                     "timing_model": 2}}
    out.append(("fork_timing: split blocks selected at launch are model 2",
                ps.fork_timing(split)["timing_model"] == 2 and ps.fork_timing(split)["probe_blocks"] == "split"))
    old = {"server_version": "0.7.0", "emulator": {"canonical_blocks": True}}
    out.append(("fork_timing: an engine before 0.8.0 is model 2 / split",
                ps.fork_timing(old) == {"timing_model": 2, "probe_blocks": "split", "engine": "0.7.0"}))
    upstream = {"server_version": "0.7.0", "emulator": {"canonical_blocks": False}}
    out.append(("fork_timing: upstream blocks before 0.8.0 are model 1",
                ps.fork_timing(upstream)["timing_model"] == 1))
    out.append(("probe_blocks_for: a recording that says whole replays with whole",
                ps.probe_blocks_for({"timing": ps.fork_timing(new)}) == "whole"))
    out.append(("probe_blocks_for: a recording that does not say was made before 0.8.0 (split)",
                ps.probe_blocks_for({}) == "split" and ps.probe_blocks_for(None) == "split"
                and ps.probe_blocks_for({"timing": {"timing_model": 2}}) == "split"
                and ps.probe_blocks_for({"timing": {"timing_model": 3}}) == "whole"))
    return out


def config_checks() -> list[tuple[str, bool]]:
    """fork_config / config_differs (fork 0.10.0): which configuration an instance runs
    under, and whether a replay runs under the recording's."""
    out = []
    now = {"server_version": "0.10.0", "emulator": {"config_fingerprint": "0x00AB", "reference_config": True}}
    out.append(("fork_config: an 0.10.0 engine reports a fingerprint and the reference bit",
                ps.fork_config(now) == {"fingerprint": "0x00AB", "reference": True}))
    out.append(("fork_config: an engine before 0.10.0 reports none",
                ps.fork_config({"server_version": "0.8.0", "emulator": {"timing_model": 3}}) is None
                and ps.fork_config({}) is None))
    same = {"config": {"fingerprint": "0x00ab", "reference": True}}
    other = {"config": {"fingerprint": "0x00AC", "reference": False}}
    out.append(("config_differs: equal fingerprints (any case) do not differ",
                ps.config_differs(same, ps.fork_config(now)) is False))
    out.append(("config_differs: another fingerprint differs",
                ps.config_differs(other, ps.fork_config(now)) is True))
    out.append(("config_differs: a recording or an engine that does not say gives None, not a verdict",
                ps.config_differs({}, ps.fork_config(now)) is None and ps.config_differs(None, None) is None
                and ps.config_differs(same, None) is None))
    return out


def _fake_fork_client() -> types.ModuleType:
    """A stand-in for the fork's `pcsx2dbg.client` (0.7.0+): the two error classes with the
    base classes the real ones have, and a Client whose request raises what the test queued."""
    mod = types.ModuleType("pcsx2dbg.client")

    class EmulatorBusy(TimeoutError):
        def __init__(self, info):
            super().__init__(info.get("message", "busy"))
            self.info = info

    class EmulatorGone(ConnectionError):
        def __init__(self, info):
            super().__init__(info.get("message", "gone"))
            self.info = info

    class Client:
        raises: BaseException | None = None

        def __init__(self, port, process_report=None):
            self.port, self.process_report, self.closed = port, process_report, 0

        def request(self, obj, timeout=None):
            if Client.raises is not None:
                raise Client.raises
            return {"ok": True}, None

        def close(self):
            self.closed += 1

    mod.EmulatorBusy, mod.EmulatorGone, mod.Client = EmulatorBusy, EmulatorGone, Client
    return mod


def error_checks() -> list[tuple[str, bool]]:
    """Busy and gone stay apart, and both stay TransportErrors (never a game condition)."""
    out = []
    saved = {k: sys.modules.get(k) for k in ("pcsx2dbg", "pcsx2dbg.client")}
    saved_cfg = {k: ps.CFG.__dict__.get(k) for k in ("FORK_PY", "RUN_LOCK", "FORK_APP", "BIOS_DIR", "FORK_INI",
                                                     "KEEP_ROOT", "project")}
    saved_env = dict(os.environ)
    fake = _fake_fork_client()
    try:
        pkg = types.ModuleType("pcsx2dbg")
        pkg.client = fake
        sys.modules["pcsx2dbg"], sys.modules["pcsx2dbg.client"] = pkg, fake
        busy = ps.transport_error("run", fake.EmulatorBusy({"error": "busy", "run_seq": 7, "next": ["run_wait"]}))
        gone = ps.transport_error("run", fake.EmulatorGone({"error": "gone", "process": {"alive": False}}))
        other = ps.transport_error("run", TimeoutError("socket timed out"))
        reset = ps.transport_error("run", ConnectionResetError("reset"))
        out.append(("EmulatorBusy maps to EmulatorBusyError with its info",
                    type(busy) is ps.EmulatorBusyError and busy.info.get("run_seq") == 7))
        out.append(("EmulatorGone maps to EmulatorGoneError with its info",
                    type(gone) is ps.EmulatorGoneError and gone.info["process"] == {"alive": False}))
        out.append(("any other timeout or socket error is a plain TransportError",
                    type(other) is ps.TransportError and type(reset) is ps.TransportError))
        out.append(("busy and gone are TransportErrors and not Exceptions",
                    isinstance(busy, ps.TransportError) and isinstance(gone, ps.TransportError)
                    and not isinstance(busy, Exception) and not isinstance(gone, Exception)))
        # the same mapping through the guarded client (the session's own connection)
        with tempfile.TemporaryDirectory(prefix="fork-session-test-") as tmp:
            tmp = Path(tmp).resolve()
            ps.CFG.FORK_PY, ps.CFG.RUN_LOCK, ps.CFG.FORK_APP = tmp / "py", tmp / "lock", tmp / "no-app"
            ps.CFG.BIOS_DIR, ps.CFG.FORK_INI, ps.CFG.KEEP_ROOT = None, None, tmp / "keep"
            ps.CFG.project = types.SimpleNamespace(emulator_profile_path=lambda: None)
            os.environ.pop("PCSX2_AGENT_KEEP", None)
            os.environ.pop("PCSX2_AGENT_LOCK", None)     # the caller's lock is not this check's subject
            exported = ps.fork_environment()
            out.append(("fork_environment exports the keep root as PCSX2_AGENT_KEEP",
                        exported.get("PCSX2_AGENT_KEEP") == str(tmp / "keep")
                        and os.environ.get("PCSX2_AGENT_KEEP") == str(tmp / "keep")
                        and exported.get("PCSX2_AGENT_LOCK") == str(tmp / "lock")))
            ps.CFG.KEEP_ROOT = None
            os.environ.pop("PCSX2_AGENT_KEEP", None)
            out.append(("no keep root configured: PCSX2_AGENT_KEEP is left alone",
                        "PCSX2_AGENT_KEEP" not in ps.fork_environment()))
            ps._GUARDED_CLIENT = None
            seen = []
            c = ps.GuardedClient(21512, before=seen.append, process_report=lambda: {"alive": True})
            results = []
            for exc, want in ((fake.EmulatorBusy({"error": "busy"}), ps.EmulatorBusyError),
                              (fake.EmulatorGone({"error": "gone"}), ps.EmulatorGoneError),
                              (EOFError("closed"), ps.TransportError)):
                fake.Client.raises = exc
                try:
                    c.request({"cmd": "run"})
                    results.append(False)
                except ps.TransportError as e:
                    results.append(type(e) is want)
            out.append(("the guarded client raises busy / gone / transport and closes its connection",
                        all(results) and c.closed == 3 and seen == ["run"] * 3 and c.process_report is not None))
        # a client before 0.7.0 has neither class: everything is a TransportError, as before
        sys.modules["pcsx2dbg.client"] = None
        out.append(("without the fork's error classes a timeout is still a TransportError",
                    type(ps.transport_error("run", TimeoutError("t"))) is ps.TransportError))
    finally:
        ps._GUARDED_CLIENT = None
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
        for k, v in saved_cfg.items():
            if v is None:
                ps.CFG.__dict__.pop(k, None)
            else:
                ps.CFG.__dict__[k] = v
        os.environ.clear()
        os.environ.update(saved_env)
    return out


def live(state: str = "04") -> list[tuple[str, bool]]:
    out = []
    with tempfile.TemporaryDirectory(prefix="fork-session-test-") as tmp:
        for align in (False, True):
            with ps.ForkSession(ps.fork_state(state), log_dir=Path(tmp) / f"align{int(align)}", align=align) as s:
                loaded = s.load_state_info
                c0 = s.u32(ps.CFG.FRAME_COUNTER)
                counters = s.step(3)
                out.append((f"align={align}: state {state} loaded at the loop top",
                            int(str(loaded.get("pc")), 16) == ps.CFG.LOOP_TOP))
                out.append((f"align={align}: step(3) advances the loop counter by 1, 1, 1 ({c0} -> {counters})",
                            counters == [c0 + 1, c0 + 2, c0 + 3] and s.frames_stepped == 3))
    return out


def bios_skip_reason(fork: Path | None) -> str | None:
    """Why the BIOS-only live check cannot run on this machine (None: it can).  Every
    reason is a missing input of the user's or of the machine, never a failure."""
    if sys.platform == "win32":
        return "the driver's wait for other emulator processes is POSIX-only (PLATFORMS.md)"
    if fork is None:
        return "no fork checkout: pass --fork <dir> or set PS2_PCSX2_FORK_REPO"
    if not (fork / "agent/python/pcsx2dbg/__init__.py").is_file():
        return f"no pcsx2dbg client under {fork.name}/agent/python (is the checkout on branch agent-debug?)"
    app = os.environ.get("PCSX2_AGENT_APP")
    app = Path(app).expanduser() if app else fork / "build-x64/pcsx2-qt/PCSX2.app"
    if not app.exists():
        return "no built emulator: build the fork, or set PCSX2_AGENT_APP"
    bios = os.environ.get("PCSX2_AGENT_BIOS_DIR")
    if not bios or not Path(bios).expanduser().is_dir():
        return "PCSX2_AGENT_BIOS_DIR does not name a folder (the user's own BIOS dump)"
    return None


def skip_checks() -> list[tuple[str, bool]]:
    """The BIOS-only live check must skip with a reason, never fail, on a machine without
    the fork, a build or a BIOS folder (CI has none of them)."""
    out = []
    saved_env = dict(os.environ)
    try:
        os.environ.pop("PCSX2_AGENT_APP", None)
        os.environ.pop("PCSX2_AGENT_BIOS_DIR", None)
        out.append(("--bios without a fork checkout is skipped with a reason", bool(bios_skip_reason(None))))
        with tempfile.TemporaryDirectory(prefix="fork-session-test-") as tmp:
            fork = Path(tmp).resolve()
            out.append(("--bios with a checkout that has no client is skipped with a reason",
                        bool(bios_skip_reason(fork))))
            (fork / "agent/python/pcsx2dbg").mkdir(parents=True)
            (fork / "agent/python/pcsx2dbg/__init__.py").write_text("", encoding="utf-8")
            why = bios_skip_reason(fork)
            out.append(("--bios without a built emulator is skipped with a reason",
                        bool(why) and (sys.platform == "win32" or "PCSX2_AGENT_APP" in why)))
            (fork / "build-x64/pcsx2-qt/PCSX2.app").mkdir(parents=True)
            why = bios_skip_reason(fork)
            out.append(("--bios without the user's BIOS folder is skipped with a reason",
                        bool(why) and (sys.platform == "win32" or "PCSX2_AGENT_BIOS_DIR" in why)))
            os.environ["PCSX2_AGENT_BIOS_DIR"] = str(fork)
            out.append(("--bios with a checkout, a build and a BIOS folder would run (POSIX)",
                        (bios_skip_reason(fork) is None) == (sys.platform != "win32")))
    finally:
        os.environ.clear()
        os.environ.update(saved_env)
    return out


def _toml_str(value) -> str:
    return json.dumps(str(value))        # a JSON string is a valid TOML basic string


def bios_live(fork: Path, scratch: Path, vsyncs: int = 5) -> list[tuple[str, bool]]:
    """The smallest real run of the driver: a hidden BIOS-only ForkSession (no game, no
    ISO, no profile) in a throwaway project under `scratch`.  Proves the launch path
    (run lock with an owner record, keep root, the client's version rule), what the
    driver reads from `hello` (game, timing model, configuration fingerprint), vsync
    runs, a PINE read, an input log and its replay from a checkpoint, and a clean stop.
    The run lock is $PCSX2_AGENT_LOCK when that is set (a machine where other tools run
    the emulator), else one inside `scratch`; the keep root is $PCSX2_AGENT_KEEP when
    set (the session then leaves one small input log of the BIOS boot there), else a
    folder inside `scratch`."""
    out: list[tuple[str, bool]] = []
    project = scratch / "project"
    project.mkdir(parents=True)
    lock = os.environ.get("PCSX2_AGENT_LOCK") or str(scratch / "run.lock")
    keep = os.environ.get("PCSX2_AGENT_KEEP") or str(scratch / "keep")
    (project / "ps2project.toml").write_text(
        "[project]\nname = \"bios smoke\"\n[paths]\nbuild = \"build\"\n[emulator]\n"
        f"fork_repo = {_toml_str(fork)}\nrun_lock = {_toml_str(lock)}\nkeep_root = {_toml_str(keep)}\n",
        encoding="utf-8")
    saved_env = dict(os.environ)
    saved_cfg = dict(ps.CFG.__dict__)
    os.environ["PS2PROJECT"] = str(project / "ps2project.toml")
    os.environ.pop("PCSX2_AGENT_PROFILE", None)      # a BIOS boot has no game to check one against
    os.environ.pop("PCSX2_AGENT_INI", None)          # the generated ini: the reference configuration
    ps.CFG.__dict__.clear()                          # resolve every key from this project
    pid = None
    keep_real, rel, instance_log = Path(keep).resolve(), Path("never-written"), Path("never-written")
    try:
        with ps.ForkSession(None, log_dir=scratch / "logs", bios_only=True, lock_wait=30.0) as s:
            pid = s.pid
            c = s._client
            out.append(("the client can drive this engine (one MAJOR, engine not older than the client allows)",
                        isinstance(s.versions, dict) and s.versions.get("compatible") is True))
            print(f"    engine {s.timing.get('engine')}, client {(s.versions or {}).get('client')}, "
                  f"base {(s.hello.get('base') or {})}")
            out.append(("hello.game says a BIOS boot", isinstance(s.game, dict) and s.game.get("kind") == "bios"))
            out.append(("the timing model is 3 with whole probe blocks (a new project's default)",
                        s.timing.get("timing_model") == 3 and s.timing.get("probe_blocks") == "whole"))
            out.append(("ForkSession.emu_config holds a fingerprint and the reference bit",
                        isinstance(s.emu_config, dict) and str(s.emu_config.get("fingerprint", "")).startswith("0x")
                        and isinstance(s.emu_config.get("reference"), bool)))
            cfg = c.call("config").get("config") or {}
            ref = cfg.get("reference") or {}
            out.append(("the engine's `config` names the same fingerprint, with its keys",
                        bool(s.emu_config) and str(cfg.get("fingerprint")).lower() == s.emu_config["fingerprint"].lower()
                        and len(cfg.get("keys") or {}) > 10))
            out.append(("the generated ini with the software renderer is the reference configuration",
                        bool(s.emu_config) and s.emu_config.get("reference") is True and ref.get("conforms") is True
                        and not ref.get("deviations")))
            if ref.get("deviations"):
                print(f"    deviations: {[d.get('key') for d in ref['deviations']]}")
            log = json.loads((scratch / "logs" / "launch.log").read_text(encoding="utf-8"))
            instance_log = Path(str((log.get("instance") or {}).get("log") or "never-written"))
            out.append(("launch.log records the configuration, the timing model and the write root",
                        log.get("config") == s.emu_config and log.get("timing") == s.timing
                        and log.get("root") == str(s.root)))
            out.append(("config_differs: the recorded launch against the live instance does not differ",
                        ps.config_differs(log, ps.fork_config(c.call("hello"))) is False))
            out.append(("the write root exists and lies under the keep root",
                        s.root.is_dir() and keep_real in s.root.resolve().parents
                        and keep_real in s.keep_dir.resolve().parents))
            out.append(("the run lock is held with an owner record while the session runs",
                        (Path(lock) / "owner.json").is_file()))
            a0 = c.call("state")
            c.call("checkpoint_save", name="smoke")
            c.call("input_log", on=True, path="smoke/input.log")
            s.pad(buttons=0x4000)                # held back; goes out before the next run, while paused
            a = s.run_vsyncs(vsyncs)
            b = s.run_vsyncs(vsyncs)
            end = c.call("hash_regions")
            logged = c.call("input_log", on=False)
            out.append((f"run_vsyncs({vsyncs}) twice: each stops on its vsync, cycles advance",
                        a.get("reason") == b.get("reason") == "vsync"
                        and a.get("vsync") == a0.get("vsync") + vsyncs and b.get("vsync") == a.get("vsync") + vsyncs
                        and a0.get("ee_cycle") < a.get("ee_cycle") < b.get("ee_cycle")
                        and a.get("iop_cycle") < b.get("iop_cycle")))
            out.append(("the instance is paused at the stop", s._paused()))
            word = s.read(0x00100000, 4)
            out.append(("a PINE read of four aligned bytes answers", isinstance(word, bytes) and len(word) == 4))
            out.append(("the fingerprint is the same after the run",
                        ps.fork_config(c.call("hello")) == s.emu_config))
            written = s.root / "smoke" / "input.log"
            rel = written.resolve().relative_to(keep_real)
            out.append(("a file the emulator is asked for lands under ForkSession.root, with its every-slot sidecar",
                        written.is_file() and Path(str(written) + ".ports").is_file()
                        and logged.get("records") == 2 * vsyncs))
            pads = ps.read_input_log(written)
            out.append(("read_input_log reads it through the fork's reader: every vsync, format 2, timing model 3",
                        len(pads.records) == 2 * vsyncs and pads.format == 2 and pads.timing_model == 3))
            out.append(("the pad set through the driver was applied and logged",
                        bool(pads.records) and pads.records[-1].get("buttons") == 0x4000))
            # the same stretch again from the checkpoint, driven by the log instead of the driver's pad
            c.call("checkpoint_restore", name="smoke")
            r = ps.replay_input_log(c, written)
            again = s.run_vsyncs(r.get("vsyncs") or 0)
            end2 = c.call("hash_regions")
            # (the engine's own vsync counter is not rewound by a restore: compare cycles and hashes)
            same = (r.get("vsyncs") == 2 * vsyncs
                    and again.get("ee_cycle") == b.get("ee_cycle") and again.get("iop_cycle") == b.get("iop_cycle")
                    and end2.get("root_hash") == end.get("root_hash") and bool(end.get("root_hash")))
            out.append(("replay_input_log from the checkpoint ends on the same machine (cycles and region hashes)", same))
            if not same:
                print(f"    replay: vsyncs {r.get('vsyncs')}; ee_cycle {again.get('ee_cycle')} vs {b.get('ee_cycle')}; "
                      f"iop_cycle {again.get('iop_cycle')} vs {b.get('iop_cycle')}; "
                      f"root {end2.get('root_hash')} vs {end.get('root_hash')}; "
                      f"regions differing: {sorted(k for k, v in (end.get('hashes') or {}).items() if (end2.get('hashes') or {}).get(k) != v)}")
            warn = ((r.get("config") or {}).get("warning"), (r.get("timing") or {}).get("warning"))
            out.append(("the replay reports no configuration or timing warning", warn == (None, None)))
            if warn != (None, None):
                print(f"    replay warnings: {warn}")
        alive = False
        if pid is not None:
            try:
                os.kill(pid, 0)
                alive = True
            except OSError:
                alive = False
        out.append(("after close: the emulator process is gone", pid is not None and not alive))
        out.append(("after close: the run lock is released", not Path(lock).exists()))
        out.append(("after close: what the session wrote is still in the keep folder, with its log",
                    (keep_real / rel).is_file() and instance_log.is_file()))
    finally:
        ps.CFG.__dict__.clear()
        ps.CFG.__dict__.update(saved_cfg)
        os.environ.clear()
        os.environ.update(saved_env)
    return out


def migration_checks() -> list[tuple[str, bool]]:
    """What the move to another emulator base added to the driver (no emulator, no config)."""
    out = []
    saved_cfg = dict(ps.CFG.__dict__)
    saved_env = dict(os.environ)
    try:
        app = Path("/nonexistent/PCSX2.app")
        out.append(("an equal save version loads (any case)",
                    ps.state_version_error(Path("s.p2s"), "0x9A5D0000", "0x9a5d0000", app) is None))
        why = ps.state_version_error(Path("s.p2s"), "0x9a590000", "0x9a5d0000", app) or ""
        out.append(("another save version is refused, naming both versions",
                    "0x9a590000" in why and "0x9a5d0000" in why))
        out.append(("an unknown version on either side is no verdict",
                    ps.state_version_error(Path("s.p2s"), None, "0x9a5d0000", app) is None
                    and ps.state_version_error(Path("s.p2s"), "0x9a590000", None, app) is None))
        hub = Path(ps.__file__).read_text(encoding="utf-8")
        out.append(("ForkSession sets no `config` attribute to hide a subclass's config() (it is emu_config)",
                    "self.config =" not in hub and "self.emu_config =" in hub))
        out.append(("emulator_running: no process has this name",
                    ps.emulator_running("no-such-emulator-process-name") is False))
        with tempfile.TemporaryDirectory(prefix="fork-session-paths-") as tmp:
            tmp = Path(tmp).resolve()
            root = tmp / "project"
            build = root / "build"
            (build / "takes/t01").mkdir(parents=True)
            (build / "takes/t01/end.p2s").write_bytes(b"old")
            ps.CFG.ROOT, ps.CFG.BUILD = root, build
            ps.CFG.REGENERATED_TREES = [(build / "takes", build / "takes_regen")]
            os.environ.pop("PS2_PREFER_REGENERATED", None)
            moved = tmp / "old-home/project/build/takes/t01/end.p2s"     # where a recording said it was
            out.append(("recorded_path: an absolute path from before a move is found under build/",
                        ps.recorded_path(moved) == build / "takes/t01/end.p2s"))
            out.append(("recorded_path: a relative path is under the project root",
                        ps.recorded_path("build/takes/t01/end.p2s") == root / "build/takes/t01/end.p2s"))
            twin = build / "takes_regen/t01/end.p2s"
            twin.parent.mkdir(parents=True)
            twin.write_bytes(b"new")
            out.append(("regenerated_twin: none without a regen.json that says identical",
                        ps.regenerated_twin(build / "takes/t01/end.p2s") is None))
            (twin.parent / "regen.json").write_text('{"identical": true}\n', encoding="utf-8")
            out.append(("regenerated_twin: found when regen.json says identical",
                        ps.regenerated_twin(build / "takes/t01/end.p2s") == twin))
            out.append(("recorded_state: the file itself while it exists",
                        ps.recorded_state(build / "takes/t01/end.p2s") == build / "takes/t01/end.p2s"))
            os.environ["PS2_PREFER_REGENERATED"] = "1"
            out.append(("recorded_state: the twin with PS2_PREFER_REGENERATED=1",
                        ps.recorded_state(build / "takes/t01/end.p2s") == twin))
            os.environ.pop("PS2_PREFER_REGENERATED")
            (build / "takes/t01/end.p2s").unlink()
            out.append(("recorded_state: the twin once the old file is gone",
                        ps.recorded_state(build / "takes/t01/end.p2s") == twin))
    finally:
        ps.CFG.__dict__.clear()
        ps.CFG.__dict__.update(saved_cfg)
        os.environ.clear()
        os.environ.update(saved_env)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--live", action="store_true", help="also step the original on the agent-debug fork")
    ap.add_argument("--state", default="04", help="--live: a fork state saved at the main-loop top "
                                                  "(manifest key or alias; Extermination example: 04)")
    ap.add_argument("--bios", action="store_true",
                    help="also run a hidden BIOS-only session through the driver (no game, no profile; "
                         "needs the fork's checkout with a built emulator and PCSX2_AGENT_BIOS_DIR; "
                         "skipped with a reason when either is missing)")
    ap.add_argument("--fork", type=Path, help="--bios: the fork's checkout (default: $PS2_PCSX2_FORK_REPO)")
    ap.add_argument("--scratch", type=Path,
                    help="--bios: a folder that does not exist yet, for the throwaway project, the logs and "
                         "the keep root; it is left in place (default: a temp folder, removed after a pass)")
    a = ap.parse_args()
    results = (unit() + timing_checks() + config_checks() + error_checks() + migration_checks() + skip_checks()
               + (live(a.state) if a.live else []))
    if a.bios:
        fork = a.fork or (Path(os.environ["PS2_PCSX2_FORK_REPO"]) if os.environ.get("PS2_PCSX2_FORK_REPO") else None)
        fork = fork.expanduser().resolve() if fork else None
        why = bios_skip_reason(fork)
        if why:
            print(f"SKIPPED: the BIOS-only live check: {why}")
        else:
            if a.scratch is not None and a.scratch.exists():
                ap.error(f"--scratch {a.scratch} exists already: name a new folder")
            scratch = (a.scratch or Path(tempfile.mkdtemp(prefix="pcsx2-agent-libsmoke-"))).resolve()
            bios = bios_live(fork, scratch)
            results += bios
            if a.scratch is None and all(ok for _, ok in bios):
                shutil.rmtree(scratch, ignore_errors=True)     # the test's own temp folder
            else:
                print(f"    left in place: {scratch}")
    for name, ok in results:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}")
    passed = sum(ok for _, ok in results)
    print(f"{passed}/{len(results)} checks passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
