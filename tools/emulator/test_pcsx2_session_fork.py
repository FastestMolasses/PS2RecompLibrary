#!/usr/bin/env python3
"""ForkSession frame steps: a tick stop that executed nothing is not a frame.

Origin: <decomp>/tools/test_pcsx2_session_fork.py @ edcd99d9
Status: generic (the unit checks: no emulator, no config, < 1 s); --live is needs-config
Adapt:  --live needs ps2project.toml and a fork state saved at the main-loop top; name
        it with --state (a fork-states manifest key or alias).
Fork:   the driver under test was adapted to the general fork's client 23474dc19
        (version 0.8.0) and, for the configuration fingerprint, to 86b653378 (0.10.0); the
        unit checks were re-run after that (23/23, with and without the fork's client on
        the path), --live was not (no emulator was started).
        The checks added for 0.8.0 and 0.10.0 (timing model, busy/gone mapping, keep root,
        the configuration fingerprint) are this library's own; they use a stand-in for the fork's client module, so they need
        neither the fork nor a config.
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
    # plus a live check on the agent-debug fork (about 15 s; takes the run
    # lock, runs hidden, leaves nothing running)
    python3 test_pcsx2_session_fork.py --live --state 04
"""
from __future__ import annotations

import argparse
import os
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


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--live", action="store_true", help="also step the original on the agent-debug fork")
    ap.add_argument("--state", default="04", help="--live: a fork state saved at the main-loop top "
                                                  "(manifest key or alias; Extermination example: 04)")
    a = ap.parse_args()
    results = unit() + timing_checks() + config_checks() + error_checks() + (live(a.state) if a.live else [])
    for name, ok in results:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}")
    passed = sum(ok for _, ok in results)
    print(f"{passed}/{len(results)} checks passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
