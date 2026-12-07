#!/usr/bin/env python3
"""record_guided_run.py - an AI agent's own scripted run of the ORIGINAL game, recorded.

Origin: <decomp>/tools/record_guided_run.py @ 59061b1e
Status: reference (the framework is game-agnostic: GuidedSession, the take chain, tries,
        the exact-replay check, show, fork, scout, the path guard; the checkpoint reader
        player() and everything under guided_run_reference/ are Extermination's).
        Adapted to the general fork's client 23474dc19 (version 0.8.0: the write root
        comes from the client, the keep root from [emulator] keep_root, a take's files
        are moved out of the root, start.json records the timing model and every replay
        launches under the take's, a transport failure says busy or gone; start.json
        and verify.json also record the configuration fingerprint of fork 0.10.0,
        pcsx2_session.fork_config); from the origin's move to another emulator base
        (2026-12-06): the configuration is the session's `emu_config` (a `config`
        attribute hid GuidedSession.config(): "NoneType is not callable" at the first
        launch), the session's launch goes through ForkSession._after_hello, a state
        this build cannot load is refused before the launch, start.json and end.json
        carry the instance's identity (pcsx2_session.fork_identity), a recorded
        start state is found through pcsx2_session.recorded_path, end states are moved
        out of the write root; not run against an emulator
Adapt:  write your own guided_run_reference/segments.py (SEGMENTS, PLAN, OBJECTIVES; a
        segment has name, stretch, src, run(route, info), done(route, session), floor
        (checkpoint)), replace player() with your game's checkpoint fields, and set
        [tool.record_guided_run] (out, forbidden, ...; README.md "Config keys").  The
        modules segments / threats / scouts / timeline are imported from the sibling
        folder guided_run_reference/ (written separately; see its README) on first use,
        and they import route_capture from this folder.

One continuous play from the title (New Game) to the ending, as a chain of takes
in <out> (Extermination: build/guided_play; the plan lived in its
docs/FULL_RUN_PLAN.md).  A take is exactly a human take of
record_original_play.py (input.log, rows.tbl, movie.tbl, start.json, end.json,
end.p2s, the cards, verify.json, take.rec), so the same port-side player plays
the chain; plus timeline.json (when each beat ran, what it was for, and the
events: places, pickups, scenes, fights; guided_run_reference/timeline.py) and
ev.tbl (the per-tick items and vitals it is built from).

The difference from a human take: the pad comes only from this script.  The fork
window's own keyboard and controller inputs are off; a segment steps the game
one main-loop tick at a time, reads emulated memory and sets the pad (the fork's
pad_set), so every decision depends on emulated state only and a take plays the
same hidden or visible.  The fork's input log records the pad applied at every
vsync; the hidden, uncapped replay of that log from the take's start must
reproduce the machine exactly at the take's last vsync, or the take is not kept.

Project rule kept from the origin: gameplay is 100% from this script; nothing is
read from the person's own recordings.  One path helper (guard) resolves every
file this tool reads or writes and refuses those trees ([tool.record_guided_run]
forbidden plus record_original_play's out folder, which this file never names
literally: `selftest` greps for it); segment waypoints carry a src (a route beat,
a route doc section, a code read, or "new").

Usage (project .venv python, from the project root; the fork app is x86_64):

  python tools/emulator/record_guided_run.py take g01_title_newgame --segment s01_title_newgame
  python tools/emulator/record_guided_run.py take g02_first_area --segment s02_first_area   # after the last kept take
  python tools/emulator/record_guided_run.py take g02_first_area --segment s02_first_area --hidden
  python tools/emulator/record_guided_run.py resume            # the next segment in chain.json's plan
  python tools/emulator/record_guided_run.py verify g01_title_newgame
  python tools/emulator/record_guided_run.py show g01_title_newgame   # watch a take (read-only)
  python tools/emulator/record_guided_run.py show g47_some_take --through   # ... and on to the end
  python tools/emulator/record_guided_run.py show --at 2:41:00 --through    # from a chapters time
  python tools/emulator/record_guided_run.py list
  python tools/emulator/record_guided_run.py timeline g02_first_area  # its beats and events, mm:ss
  python tools/emulator/record_guided_run.py chapters                 # the chain's chapter timestamps
  python tools/emulator/record_guided_run.py backfill [take ...]      # timeline.json for kept takes
  python tools/emulator/record_guided_run.py probe --seconds 120 [--hidden]
  python tools/emulator/record_guided_run.py selftest

Visible takes are an exception to the hidden-only launch rule and need the
person's explicit grant: a fork window at the game's vsync rate with sound, shown
once per take, its input sources off.  --hidden plays the same gameplay with no
window, uncapped and muted (the origin recorded most of its chain hidden).

Pause: create <out>/PAUSE (or Ctrl+C).  Mid-take, the try ends as a failed try
(closed into _tries/ and deleted later), the emulator is shut down and the lock
released; chain.json says "paused".  `resume` continues from the last kept take's
end state.  --pause-after-take finishes the take in progress first (the flag is
also read between takes).

Failed tries: <out>/_tries/<take>/tryNN, each a whole take folder, deleted
(checked remover: absolute literal paths inside _tries, never wildcards) once the
take's kept try is verified; chain.json keeps their text record.

Output is derived from the user's disc: keep <out> git-ignored, never committed.
Kept takes are recordings: cleanup never deletes them.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import importlib
import json
import math
import os
import pickle
import re
import shutil
import struct
import subprocess
import sys
import time
from functools import cached_property
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pcsx2_session as session  # noqa: E402
import record_original_play as rop  # noqa: E402  (arm, disarm, machine, records, write_rec, first_difference)
import ps2_card  # noqa: E402

CFG = session.CFG
HERE = Path(__file__).resolve().parent


def tool_cfg():
    """The [tool.record_guided_run] table of ps2project.toml (read on first use)."""
    return CFG.project.tool('record_guided_run')


def guided_dir() -> Path:
    """The folder of segments.py / threats.py / scouts.py / timeline.py:
    [tool.record_guided_run] segments_dir, else the sibling guided_run_reference/."""
    v = tool_cfg().get('segments_dir')
    return CFG._path(v) if v else HERE / 'guided_run_reference'


def _use_guided_dir() -> None:
    if str(guided_dir()) not in sys.path:
        sys.path.insert(0, str(guided_dir()))


# Imported on first use (so this file imports without the fork or the reference modules):
launcher = session.fork_import('pcsx2dbg.launcher')
LaunchConfig = session.fork_import('pcsx2dbg.launcher', 'LaunchConfig')
Session = session.fork_import('pcsx2dbg.launcher', 'Session')
tl = session.LazyImport('timeline', path=guided_dir)   # timeline.json: beats and events


class _Paths:
    """The run's folders, from [tool.record_guided_run] on first use."""

    @cached_property
    def ROOT(self) -> Path:
        return CFG.ROOT

    @cached_property
    def GP(self) -> Path:                   # out: the kept chain (Extermination: build/guided_play)
        return CFG._path(tool_cfg().get('out', CFG.BUILD / 'guided_play'))

    @cached_property
    def TRIES_DIR(self) -> Path:
        return self.GP / '_tries'

    @cached_property
    def CHAIN(self) -> Path:
        return self.GP / 'chain.json'

    @cached_property
    def PAUSE(self) -> Path:
        return self.GP / 'PAUSE'

    @cached_property
    def TITLE(self) -> Path:                # title_state: where the first take starts (default: the human recorder's)
        v = tool_cfg().get('title_state')
        return CFG._path(v) if v else rop.title_state()

    @cached_property
    def TIMELINE_SCRATCH(self) -> Path:     # timeline_scratch: backfill re-runs (deleted per take once written)
        return CFG._path(tool_cfg().get('timeline_scratch', CFG.BUILD / 'guided_timeline'))

    @cached_property
    def SCOUT(self) -> Path:                # scout: scouting scratch (deleted once its findings are written)
        return CFG._path(tool_cfg().get('scout', CFG.BUILD / 'guided_scout'))


P = _Paths()
LOCK_WAIT = 1800
REPLAY_TRIES = 3
# The replay's timeline offset: input.log record v applies at timeline offset
# (v - start vsync + SHIFT). Measured by the `probe` command (run it once per game
# and fork version; Extermination measured -1).
SHIFT = int(os.environ.get('GUIDED_SHIFT', '-1'))
# Every [Pad1] binding key of the launcher's source ini: unbound in guided sessions
# (GuidedSession.config).
PAD1_BINDS = ('Up', 'Right', 'Down', 'Left', 'Triangle', 'Circle', 'Cross', 'Square', 'Select', 'Start', 'L1', 'L2',
              'R1', 'R2', 'L3', 'R3', 'LUp', 'LRight', 'LDown', 'LLeft', 'RUp', 'RRight', 'RDown', 'RLeft')

# REFERENCE (Extermination example): the fields of the checkpoint a take ends on, read by
# player() below.  The player actor's +0x220 health and +0x228 infection (floats), a charge
# counter in half units, the item-count bytes at C64 (the run's collectables: 15 tags and
# one knife).  Replace these and player() with your game's "is the run still healthy and
# complete" fields; segments' floor() rules read the same dict.
PLAYER = 0x8102B0
C64 = 0x810C64
TAGS = range(0x2D, 0x3C)          # 15 collectables, item bytes 0x2D..0x3B
KNIFE = 0x2C


# -- the path guard (FULL_RUN_PLAN 8.6) -----------------------------------------

def _forbidden() -> list[Path]:
    # The only place these trees are named: the refusal helper.  Always the human
    # recorder's out folder; [tool.record_guided_run] forbidden adds more (Extermination:
    # the port checkouts' build/takes, the port-side copies of the same recordings).
    extra = [CFG._path(v) for v in tool_cfg().get('forbidden', [])]
    return [p.resolve() for p in (rop.out_dir(), *extra)]


def guard(path: Path | str) -> Path:
    """Every path this tool reads or writes: refuse the user's recordings."""
    p = Path(path).resolve()
    for bad in _forbidden():
        if p == bad or bad in p.parents:
            raise PermissionError(f'{p}: the guided run never reads or writes the user\'s recordings')
    return p


def take_dir(name: str) -> Path:
    if not name or '/' in name or name.startswith(('.', '_')):
        raise ValueError(f'bad take name {name!r}')
    return guard(P.GP / name)


def remove_try(path: Path) -> None:
    """The checked remover: one absolute folder strictly inside <out>/_tries
    (or a scouting scratch folder under <scout>, or a backfill re-run under
    <timeline_scratch>), no symlink, no wildcard."""
    p = Path(path)
    if not p.is_absolute():
        raise ValueError(f'{p}: absolute paths only')
    real = Path(os.path.realpath(p))
    allowed = [Path(os.path.realpath(P.TRIES_DIR)), Path(os.path.realpath(P.SCOUT)),
               Path(os.path.realpath(P.TIMELINE_SCRATCH))]
    if p.is_symlink() or not any(a in real.parents for a in allowed) or any('*' in part or '?' in part
                                                                         for part in p.parts):
        raise PermissionError(f'{p}: not a try or scouting folder')
    if real.exists():
        shutil.rmtree(real)


# -- chain.json -------------------------------------------------------------------

def load_chain() -> dict:
    if P.CHAIN.exists():
        return json.loads(guard(P.CHAIN).read_text())
    return dict(plan=tool_cfg().get('plan', ''), state='recording', shift=SHIFT, takes=[], tries=[])


def save_chain(doc: dict) -> None:
    P.GP.mkdir(parents=True, exist_ok=True)
    tmp = guard(P.GP / 'chain.json.tmp')
    tmp.write_text(json.dumps(doc, indent=1) + '\n')
    tmp.replace(P.CHAIN)


def last_kept(doc: dict) -> str | None:
    return doc['takes'][-1]['name'] if doc['takes'] else None


# -- the session ---------------------------------------------------------------------

class Paused(Exception):
    pass


class GuidedSession(session.ForkSession):
    """A ForkSession (route_capture's Route works on it unchanged) launched with the
    guided run's config: visible (59.94 Hz, sound, window shown once) or hidden
    (uncapped, muted), the input sources off, the take's own card in slot 1, and the
    input log and tables armed before the first tick. Memory writes are refused:
    the run is pad input only."""

    def __init__(self, state: Path, take: Path, card: Path | None, mode: str = 'hidden', limiter: bool = False,
                 events: bool = False, blocks: str = 'canonical', **kw):
        assert mode in ('visible', 'hidden', 'replay')
        assert blocks in ('canonical', 'upstream'), blocks
        self.blocks = blocks                   # the timing mode (DebugServer 0.4.0); see blocks_of()
        self.server_version = None
        self.mode, self.take, self.card, self.limiter = mode, take, card, limiter
        self.events = events                   # arm the timeline's ev table (timeline.EV_SPANS)
        self.tick_times: list[float] = []
        self._pace0 = None
        self.status = None                     # a callable printing the status line
        super().__init__(guard(state), log_dir=guard(take) / 'logs', lock_wait=LOCK_WAIT, lease_s=86400,
                         boundary_timeout=900.0, label='record_guided_run', **kw)
        self.pad_strict = mode != 'replay'     # the hold tripwire ends a live try (pcsx2_session._run_tick)

    def config(self) -> LaunchConfig:
        visible = self.mode == 'visible'
        # Pad1 bound to nothing (GUIDED-38, FULL_RUN_PLAN 40): the base ini ([emulator] ini; PCSX2's own
        # defaults when the launcher generates a minimal one) binds every pad input to a
        # keyboard key; the guided run's pad is the DebugServer hold alone, so no host-side bind (or the
        # clearing of one on a host event) can write the controller between the hold's vsync and the game's read.
        over = {'UI': {'StartPaused': 'true'},
                'InputSources': {'Keyboard': 'false', 'SDL': 'false', 'Mouse': 'false'},
                'Pad1': {k: '' for k in PAD1_BINDS},
                'SPU2/Output': {'OutputMuted': 'false' if visible else 'true'}}
        if self.card is not None:
            # the tool's own temp folder, not the fork's session scratch (rop.card_folder says why)
            self._cards = cards = rop.card_folder()
            shutil.copyfile(guard(self.card), cards / 'Mcd001.ps2')
            over.update({'Folders': {'MemoryCards': str(cards)}, 'MemoryCards': {'Slot2_Enable': 'false'}})
        # the probe-block shape (fork 0.8.0): the caller's (a replay passes its take's,
        # probe_blocks=session.probe_blocks_for(start)), else the profile's pin, else the engine's
        cfg = LaunchConfig(app=self.app, bios_dir=CFG.BIOS_DIR, ini=CFG.FORK_INI,
                           iso=self.iso, statefile=self.state, rtc=rop.RTC,
                           renderer=self.take_renderer(), present=visible, unlimited=not self.limiter,
                           audio_backend='Cubeb' if visible else 'Null', lease_s=self.lease_s,
                           mtvu=False, ini_overrides=over, upstream_blocks=self.blocks == 'upstream')
        if getattr(self, 'probe_blocks', None) == 'split':     # ForkSession resolved it (the profile's pin
            cfg.split_probe_blocks = True                      # when the caller gave none); 0.8.0+ clients
        return cfg

    def take_renderer(self) -> int:
        """Metal (17) for every live take, hidden or visible; the software renderer (13)
        only for the continuous replay. A hidden take stepped tick by tick under the
        software renderer did not replay exact (GUIDED-2, 2026-11-16: the first moving
        tick differs in the low bits of the position, the pads equal), under Metal it does."""
        if self.mode == 'replay':
            # Default Metal too (2026-11-17): from the AREA21 transition (g75) a software-renderer
            # replay differs in EE RAM (a buffer list's order) and IOP timestamps, nothing shown;
            # the replay under the take's own renderer is exact. 13 stays selectable for captures.
            return int(os.environ.get('GUIDED_REPLAY_RENDERER', '17'))
        env = 'GUIDED_VISIBLE_RENDERER' if self.mode == 'visible' else 'GUIDED_HIDDEN_RENDERER'
        return int(os.environ.get(env, '17'))

    def card_path(self) -> Path:
        return self._cards / 'Mcd001.ps2'

    def close(self) -> None:
        """ForkSession's close (the launcher shuts the instance down and removes its own
        scratch; keepers stay in the keep root), then this session's card folder."""
        try:
            super().close()
        finally:
            rop.drop_card(getattr(self, '_cards', None))
            self._cards = None

    def _start(self):
        self._check_state_version()        # a state this build cannot load: refused before the launch
        self._take_lock()
        self._wait_no_emulator()
        self.scratch_base.mkdir(parents=True, exist_ok=True)
        # keep_base: ForkSession resolved it ([emulator] keep_root / $PCSX2_AGENT_KEEP); given only when
        # the project names one, so a client before 0.7.0 (no such argument) still starts
        keep = {'keep_base': self.keep_base} if getattr(self, 'keep_base', None) is not None else {}
        self._fs = Session(scratch_base=self.scratch_base, lock=None, label=self.label, token=self.token,
                           held_lock=self.lock if self._locked else None, **keep)
        self._fs.open()
        cfg = self.config()
        hide = launcher._hide
        if self.mode == 'visible':
            launcher._hide = lambda pid: None
        try:
            self._inst = self._fs.launch('guided', cfg)
        finally:
            launcher._hide = hide
        self.pid = self._inst.pid
        self._client = c = self.make_client()
        # before anything can raise (close() clears the pad through self.debug), as ForkSession._start does
        self.debug = session.ForkV1Debug(self._inst.port, c, on_mutate=self._vm_mutated)
        self._wait_vm(c)
        h = c.call('hello')
        # as ForkSession._start: server check, timing model, emu_config, identity, the build's save
        # version against the state's, the probe-block shape, the profile against the running game
        self._after_hello(h)
        self.server_version = h.get('server_version')
        if 'canonical_blocks' in self.hello and bool(self.hello['canonical_blocks']) != (self.blocks == 'canonical'):
            raise RuntimeError(f'asked for {self.blocks} blocks, the server reports '
                               f'canonical_blocks={self.hello["canonical_blocks"]}')
        c.call('halt')
        deadline = time.monotonic() + self.ready_timeout
        while True:
            try:
                self.pine = self.make_pine()
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.1)
        # the write root is ForkSession.root: the client's Instance.root, never built by hand
        rop.arm(c)                         # halt, tick PC, input log, rows / movie tables
        if self.events:                    # read inside the emulator per tick: no effect on the game
            c.call('table_add', name='ev', path='ev.tbl', trigger='tick', spans=tl.EV_SPANS)
        self._ee_cycle = c.call('state').get('ee_cycle')
        self.start_machine = rop.machine(c)
        if self.mode == 'visible':
            rop.show(self.pid)             # once; no later focus stealing
        return self

    def collect_events(self, folder: Path) -> None:
        """The ev table into `folder` (after rop.disarm)."""
        if not self.events:
            return
        self._client.call('table_remove', name='ev')
        for name in ('ev.tbl', 'ev.tbl.json'):
            rop.collect(self.root, name, folder / name)

    def write(self, address: int, data: bytes) -> None:
        raise PermissionError(f'the guided run writes no memory (attempted {address:#x})')

    def _resume_to_boundary(self, timeout: float | None = None) -> None:
        """One tick (ForkSession's), then, visible, a sleep that keeps emulated
        time at or behind 59.94 vsyncs per wall second. The emulator runs uncapped
        (its own limiter, stopped and restarted every tick, ran at 13 ticks/s);
        the sleep only spaces the steps, so nothing emulated depends on it."""
        if P.PAUSE.exists():
            raise Paused('pause flag')
        stop = self._run_tick(timeout)
        if not stop['executed']:
            stop = self._run_tick(timeout)
            if not stop['executed']:
                raise RuntimeError('frame step: two tick stops without executing')
        now = time.monotonic()
        if self.mode == 'visible' and stop.get('vsync') is not None:
            if self._pace0 is None:
                self._pace0 = (now, stop['vsync'])
            due = self._pace0[0] + (stop['vsync'] - self._pace0[1]) / CFG.VSYNC_HZ
            if due > now:
                time.sleep(due - now)
            elif now - due > 0.5:            # far behind (a load, a slow host): restart the clock
                self._pace0 = (now, stop['vsync'])
            now = time.monotonic()
        self.tick_times.append(now)
        if self.status and len(self.tick_times) % 30 == 0:
            self.status()

    def to_vsync(self) -> None:
        """The take ends on a vsync boundary (as a user take's halt does)."""
        self._client.call('run', until={'vsyncs': 1}, timeout_s=120, timeout=180)


# -- a take ---------------------------------------------------------------------------

def player(s) -> dict:
    """REFERENCE (Extermination example): the checkpoint dict stored with every try and kept
    take (health, infection, charge, area, collectables, the item bytes, ammo pools, position)."""
    p = s.read(PLAYER + 0x220, 12)
    hp, _x, inf = struct.unpack('<3f', p)
    inv = s.read(C64, 0x60)
    area = s.read(0x810700, 4)
    return dict(hp=round(hp, 2), inf=round(inf, 2), charge=struct.unpack('<H', s.read(0x810CB0, 4)[2:4])[0],
                area=area[:3].hex(), tags=sum(1 for t in TAGS if inv[t]), knife=bool(inv[KNIFE]),
                items=inv[:0x40].hex(), pools=dict(zip(('shells', 'grenades', 'napalm', '_', 'missiles'),
                                                     struct.unpack('<5H', s.read(0x810CA8, 12)[:10]))),
                pos=[round(v, 2) for v in struct.unpack('<3f', s.read(0x810350, 12))])


def timeline(rows, base_vsync: int, shift: int = SHIFT) -> list:
    """input.log as a replay timeline indexed by vsync from the take's start."""
    entries, last = [], None
    for row in rows:
        if row[2:] != last:
            entries.append([max(row[0] - base_vsync + shift, 0), *row[2:]])
            last = row[2:]
    return entries


def blocks_of(start: dict) -> str:
    """The block mode a take was recorded in (DebugServer 0.4.0, docs/PCSX2_FORK.md): the take's
    start.json `blocks` field; a take without it (g01..g46, recorded on 0.3.0) is 'upstream'.
    Its replay, backfill and show use the same mode."""
    return start.get('blocks', 'upstream')


def replay(take: Path, shift: int = SHIFT) -> dict:
    """The take's pad from its start state, hidden and uncapped; its last vsync's
    machine against the take's."""
    start, end = (json.loads((take / f).read_text()) for f in ('start.json', 'end.json'))
    rows = rop.records(take)
    card = take / 'card_start.ps2'
    # GUIDED_REPLAY_EVENTS=1 arms the ev table as a take does (an experiment: docs/PIPELINE_PERF.md section 8)
    with GuidedSession(session.recorded_path(start['state_abs']), take, card if card.exists() else None, 'replay',
                       events=os.environ.get('GUIDED_REPLAY_EVENTS') == '1', blocks=blocks_of(start),
                       probe_blocks=session.probe_blocks_for(start)) as s:
        c = s._client
        # timing: what the replay ran under; take_timing: what the take recorded (None = before 0.8.0)
        mode_used = dict(blocks=s.blocks, server_version=s.server_version, timing=s.timing,
                         take_timing=start.get('timing'), config=s.emu_config, take_config=start.get('config'),
                         config_differs=session.config_differs(start, s.emu_config))
        got0 = s.start_machine
        if {k: got0[k] for k in ('vsync', 'hashes')} != {k: start[k] for k in ('vsync', 'hashes')}:
            # a replay that does not start from the take's machine proves nothing: a hard failure
            report = dict(exact=False, shift=shift, **mode_used, reason='start machine mismatch',
                          take_start={k: start[k] for k in ('vsync', 'hashes')},
                          replay_start={k: got0[k] for k in ('vsync', 'hashes')})
            (take / 'verify.json').write_text(json.dumps(report, indent=1) + '\n')
            print(f'{take.name}: replay FAILS: it does not start from the take\'s machine', flush=True)
            return report
        c.call('input_timeline', entries=timeline(rows, start['vsync'], shift), index='vsync', mode='replace')
        reseats = rop.schedule_card_events(c, take, s.server_version)   # the card re-seats the take made (0.5.0)
        if reseats:
            mode_used['card_reseats'] = [r.get('scheduled') for r in reseats]
        t0 = time.time()
        c.call('run', timeout=86400 + 60, until={'vsyncs': end['vsync'] - start['vsync']}, timeout_s=86400)
        seconds = time.time() - t0
        got = rop.machine(c)
        rop.disarm(c, s.root, take, 'replay_')
    same = got['hashes'] == end['hashes'] and got['ee_cycle'] == end['ee_cycle']
    first = rop.first_difference(take)
    report = dict(exact=same, shift=shift, **mode_used, seconds=round(seconds, 1), take=end, replay=got,
                  first_difference=first)
    (take / 'verify.json').write_text(json.dumps(report, indent=1) + '\n')
    print(f'{take.name}: replay {"EXACT" if same else "DIFFERS"} at vsync {got["vsync"]} '
          f'({mode_used["blocks"]} blocks, shift {shift}, {seconds:.0f} s)' + (f'; first difference {first}' if first else ''), flush=True)
    return report


def verify(take: Path, shift: int = SHIFT) -> bool:
    for attempt in range(REPLAY_TRIES):
        try:
            if replay(take, shift)['exact']:
                return True
        except session.TransportError as exc:      # a host failure: that attempt proves nothing, try again
            # busy (alive, no reply in time) or gone (the process ended): either way the session was closed
            # by the `with`, and the next try launches a new one; neither says anything about the take
            print(f'{take.name}: replay transport failure ({transport_kind(exc)}): {exc}', flush=True)
        print(f'{take.name}: replay try {attempt + 2} of {REPLAY_TRIES}', flush=True)
    return False


def transport_kind(exc) -> str:
    """'busy' | 'gone' | 'transport' for a pcsx2_session.TransportError (the fork client's
    EmulatorBusy / EmulatorGone since 0.7.0, else a plain socket failure)."""
    if isinstance(exc, session.EmulatorGoneError):
        return 'gone'
    if isinstance(exc, session.EmulatorBusyError):
        return 'busy'
    return 'transport'


def segment_module():
    _use_guided_dir()
    return importlib.import_module('segments')


class Diverged(BaseException):
    """A backfill re-run left the kept take's line (BaseException: no beat's own
    `except Exception` swallows it)."""


def checked_route(threats, s, expected: dict):
    """threats.GuidedRoute that compares every tick's position with the kept take's
    (by main-loop counter) and stops at the first difference."""
    class CheckedRoute(threats.GuidedRoute):
        def raw_step(self):
            row = super().raw_step()
            want = expected.get(row['counter'])
            if want is not None and any(abs(a - b) > 0.01 for a, b in zip(row['pos'], want)):
                raise Diverged(f'counter {row["counter"]} (tick {row["counter"] - min(expected)}): '
                               f'pos {[round(v, 2) for v in row["pos"]]} != kept {[round(v, 2) for v in want]}')
            return row
    return CheckedRoute(s)


def write_timeline(folder: Path, marks: list, source: str, name: str | None = None) -> None:
    """timeline.json from the try's marks and ev table; a failure here never fails a take."""
    try:
        doc = tl.build(folder, marks, source, folder / 'ev.tbl', source, segment_module().OBJECTIVES, name=name)
        print(f'[{folder.name}] timeline.json: {len(doc["beats"])} beats, {len(doc["events"])} events', flush=True)
    except Exception as exc:  # noqa: BLE001
        print(f'[{folder.name}] timeline.json not written: {type(exc).__name__}: {exc}', flush=True)


def record_try(name: str, seg, after: str | None, mode: str, folder: Path, chain: dict, tri: int,
               expected: dict | None = None, blocks: str = 'canonical') -> dict:
    """One try of a segment into `folder`. Returns its result record. `expected`
    (counter -> kept position): a backfill re-run, stopped where it leaves the kept take."""
    if not getattr(seg, 'src', None):
        raise ValueError(f'segment {seg.name} has no src: refused (FULL_RUN_PLAN 8.6)')
    state = take_dir(after) / 'end.p2s' if after else P.TITLE
    folder.mkdir(parents=True)
    before = take_dir(after) / 'card_end.ps2' if after else None
    if before is not None:
        shutil.copyfile(guard(before), folder / 'card_start.ps2')
    else:
        ps2_card.write(folder / 'card_start.ps2')
    rc = segment_module().rc
    result = dict(take=name, segment=seg.name, try_=tri, mode=mode, ok=False, reason=None)
    if mode == 'visible':
        print(f'\n*** {name}: the PCSX2 window is about to appear (visible take, real time, sound on) ***\n',
              flush=True)
    t_launch = time.time()
    with GuidedSession(state, folder, folder / 'card_start.ps2', mode, events=True, blocks=blocks) as s:
        start = dict(s.start_machine, blocks=s.blocks, server_version=s.server_version,
                     **s.identity,          # timing model, configuration, engine, save version, build
                     state=os.path.relpath(state, P.ROOT), state_abs=str(state), after=after,
                     card='card_start.ps2', segment=seg.name, stretch=seg.stretch, src=seg.src, mode=mode,
                     guided=True)
        (folder / 'start.json').write_text(json.dumps(start, indent=1) + '\n')
        _use_guided_dir()
        threats = importlib.import_module('threats')
        r = threats.GuidedRoute(s) if expected is None else checked_route(threats, s, expected)
        r.begin()                                  # the threat monitor watches every tick
        info = {'target': '', 'marks': []}         # marks: (beat, counter) where each beat began
        t0 = time.monotonic()

        def status():
            row = r.rows[-1]
            hp = row.get('hp')
            p = player(s) if hp is None else None
            hp = hp if hp is not None else p['hp']
            tick = len(s.tick_times)
            rate = (tick / (s.tick_times[-1] - t0)) if tick > 1 else 0
            print(f'\r[{name} {seg.stretch} try {tri}] tick {tick} ({rate:.1f}/s) counter {row["counter"]} '
                  f'hp {hp:.0f} pos {[round(v) for v in row["pos"]]} {info["target"]}'.ljust(150)[:150],
                  end='', flush=True)
        s.status = status
        print(f'[{name}] {seg.stretch}: try {tri}, from {after or "the title state"}', flush=True)
        try:
            seg.run(r, info)
            ok, why = seg.done(r, s)
            result.update(ok=ok, reason=why)
        except Paused:
            result.update(reason='paused')
        except KeyboardInterrupt:
            result.update(reason='interrupted')
        except Diverged as exc:
            result.update(reason=f'diverged at {getattr(seg, "at", "?")}: {exc}'[:400], diverged=True)
        except session.TransportError as exc:   # the host failed (timeout, a dropped socket), not the game
            result.update(reason=f'at {getattr(seg, "at", "?")}: transport failure ({transport_kind(exc)}): {exc}'[:400],
                          transport=True, transport_kind=transport_kind(exc))
        except Exception as exc:  # noqa: BLE001  a failed try is a record, not a crash
            result.update(reason=f'at {getattr(seg, "at", "?")}: {type(exc).__name__}: {exc}'[:400])
        print('', flush=True)
        m = r.monitor
        (folder / 'threats.json').write_text(json.dumps(dict(stats=m.stats, min_hp=m.min_hp, events=m.events),
                                                         indent=0) + '\n')
        result['marks'] = info['marks']
        if result['reason'] in ('paused', 'interrupted'):
            rop.disarm(s._client, s.root, folder)
            return result
        if result.get('transport_kind') == 'gone':
            # no emulator is left to ask: what it wrote stays in its write root (the keep root)
            result['left_in'] = str(s.root)
            return result
        r.set_pad(0)
        s.to_vsync()
        end = rop.machine(s._client)
        rop.disarm(s._client, s.root, folder)
        s.collect_events(folder)
        s._client.call('state_save', path='end.p2s', exact=True, timeout=300)
        rop.collect(s.root, 'end.p2s', folder / 'end.p2s')
        shutil.copyfile(s.card_path(), folder / 'card_end.ps2')
        p = player(s)
        times = s.tick_times
        xport = dict(step_ticks=s.step_ticks, pad_unconfirmed=s.pad_unconfirmed, pad_interference=s.pad_interference[:20],
                     pine_hits=getattr(s.pine, 'hits', None), pine_misses=getattr(s.pine, 'misses', None))
    end.update(seconds=round(time.time() - t_launch, 1), checkpoint=p, ok=result['ok'], reason=result['reason'],
               **s.identity)
    ticks = len(times)
    end['transport'] = xport
    if ticks > 2:
        span = times[-1] - times[0]
        end['pacing'] = dict(ticks=ticks, ticks_per_s=round((ticks - 1) / span, 2) if span else None,
                             vsyncs=end['vsync'] - start['vsync'],
                             vsyncs_per_s=round((end['vsync'] - start['vsync']) / span, 2) if span else None)
    (folder / 'end.json').write_text(json.dumps(end, indent=1) + '\n')
    result['checkpoint'] = p
    result['pacing'] = end.get('pacing')
    print(f'[{name}] try {tri}: {"reached" if result["ok"] else "failed"} ({result["reason"]}); '
          f'hp {p["hp"]} inf {p["inf"]} charge {p["charge"]} area {p["area"]} tags {p["tags"]}', flush=True)
    if result['ok']:
        rop.write_rec(folder, '')
    write_timeline(folder, info['marks'], 'live', name)
    result['end'] = end
    return result


def take(args) -> int:
    chain = load_chain()
    after = last_kept(chain)
    if args.after and args.after != after:
        if not args.dry or args.after not in [t['name'] for t in chain['takes']]:
            sys.exit(f'--after {args.after}: the chain stays one line; fork with `fork` first '
                     '(a --dry rehearsal may start from any kept take)')
        after = args.after
    name = args.take
    if take_dir(name).exists() and not args.dry:
        sys.exit(f'{take_dir(name)} exists: kept takes are never overwritten')
    seg = segment_module().SEGMENTS[args.segment]
    mode = 'hidden' if args.hidden or args.dry else 'visible'
    tries_root = guard(P.TRIES_DIR / name)
    for tri in range(1, args.tries + 1):
        if P.PAUSE.exists():
            chain['state'] = 'paused'
            save_chain(chain)
            print(f'paused ({P.PAUSE})')
            return 2
        n = 1 + max([int(p.name[3:]) for p in tries_root.glob('try[0-9][0-9]')] + [0]) if tries_root.exists() else 1
        folder = guard(tries_root / f'try{n:02d}')
        seg.attempt = tri - 1
        res = record_try(name, seg, after, mode, folder, chain, n)
        rec = dict(take=name, try_=n, ok=res['ok'], reason=res['reason'], varied=getattr(seg, 'varied', ''),
                   checkpoint=res.get('checkpoint'), when=_dt.datetime.now().isoformat(timespec='seconds'))
        tj = folder / 'threats.json'
        if tj.exists():                    # the monitor's record survives the try's deletion
            t = json.loads(tj.read_text())
            rec['threats'] = dict(stats=t['stats'], min_hp=t['min_hp'],
                                  hits=[(e['t'], e.get('at'), e['hp'], e['inf'], e['near'][:2])
                                        for e in t['events'] if e['kind'] == 'hit'][:40],
                                  infected=[(e['t'], e.get('at'), e['inf'], e['near'][:2])
                                            for e in t['events'] if e['kind'] == 'infected'][:20])
        if res['reason'] in ('paused', 'interrupted'):
            rec['reason'] = 'paused mid-take'
            chain['tries'].append(rec)
            chain['state'] = 'paused'
            save_chain(chain)
            remove_try(folder)
            if not any(tries_root.iterdir()):
                tries_root.rmdir()
            print('paused: the try is deleted; `resume` continues from the last kept take')
            return 2
        floor_ok, floor_why = seg.floor(res.get('checkpoint') or {}) if res['ok'] else (False, '')
        if res['ok'] and not floor_ok:
            res['ok'], rec['ok'], rec['reason'] = False, False, f'below the floor: {floor_why}'
        exact = verify(folder) if res['ok'] and not args.dry else False
        rec['exact'] = exact
        if not args.dry:                   # a dry run leaves chain.json exactly as it was
            chain['tries'].append(rec)
            save_chain(chain)
        if args.dry:
            if (folder / 'timeline.json').exists():
                for b in json.loads((folder / 'timeline.json').read_text())['beats']:
                    print(f'  {tl.clock(b["start_vsync"] / CFG.VSYNC_HZ):>7}  {b["objective"]} ({b["beat"]})')
            if args.compare_with and (folder / 'input.log').exists():
                print(f'{name}: inputs against {args.compare_with}: '
                      f'{json.dumps(same_inputs(take_dir(args.compare_with), folder))}', flush=True)
            print(f'{name}: pacing {json.dumps(res.get("pacing"))} transport {json.dumps((res.get("end") or {}).get("transport"))}', flush=True)
            remove_try(folder)
            if not any(tries_root.iterdir()):
                tries_root.rmdir()
            print(f'{name}: dry run {"reached" if res["ok"] else "failed"}: {rec["reason"]}', flush=True)
            if res['ok']:
                return 0
            continue
        if res['ok'] and exact:
            folder.rename(take_dir(name))
            rop.write_rec(take_dir(name), '')      # its header names the kept take
            for other in sorted(tries_root.glob('try[0-9][0-9]')):
                remove_try(tries_root / other.name)
            if tries_root.exists() and not any(tries_root.iterdir()):
                tries_root.rmdir()
            chain['takes'].append(dict(name=name, segment=seg.name, stretch=seg.stretch, src=seg.src,
                                       after=after, mode=mode, tries=n, checkpoint=res['checkpoint'],
                                       pacing=res.get('pacing')))
            chain['state'] = 'recording'
            save_chain(chain)
            print(f'{name}: kept (try {n}), chain now {len(chain["takes"])} takes', flush=True)
            if args.pause_after_take:
                chain['state'] = 'paused'
                save_chain(chain)
            return 0
        print(f'{name}: try {n} not kept ({rec["reason"]}{"" if exact or not res["ok"] else ", replay differs"})',
              flush=True)
    return 1


def same_inputs(kept: Path, other: Path) -> dict:
    """The pad logs of two takes: every record (vsync, tick, pad) and every byte."""
    a, b = (t / 'input.log' for t in (kept, other))
    ra, rb = rop.records(kept), rop.records(other)
    return dict(records=len(ra), records_equal=ra == rb, bytes_equal=a.read_bytes() == b.read_bytes())


def kept_variant(chain: dict, name: str) -> int:
    """The beats() variant the kept try played (its chain.json try record)."""
    recs = [t for t in chain['tries'] if t['take'] == name and t.get('exact')
            and not str(t.get('reason', '')).startswith('dry')]
    m = re.match(r'variant (\d+)', recs[-1].get('varied', '')) if recs else None
    return int(m.group(1)) if m else 0


def backfill_one(chain: dict, name: str) -> dict:
    """A kept take's segment played again from its start state, hidden, into
    build/guided_timeline/<take> (the take's own code path, record_try), stopped at the
    first tick whose position leaves the kept take. Its pad log identical to the kept
    input.log: the beat marks are the kept take's (source 'rerun'). Else the marks
    before the divergence stand and the rest are derived offline (timeline.py), and
    the events come from a replay of the kept pad log. Only timeline.json is added
    to the kept take."""
    t = take_dir(name)
    start = json.loads((t / 'start.json').read_text())
    seg = segment_module().SEGMENTS[start['segment']]
    seg.attempt = kept_variant(chain, name)
    rows = tl._table(t / 'rows.tbl')
    expected = {struct.unpack('<I', r['counter'].tobytes())[0]: struct.unpack('<3f', r['pos'].tobytes())
                for r in rows}
    folder = guard(P.TIMELINE_SCRATCH / name)
    if folder.exists():
        remove_try(folder)
    P.TIMELINE_SCRATCH.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    res = record_try(name, seg, start.get('after'), 'hidden', folder, chain, 0, expected=expected,
                     blocks=blocks_of(start))
    proof = dict(variant=seg.attempt, seconds=round(time.time() - t0, 1), reason=res['reason'])
    if (folder / 'input.log').exists():
        proof.update(same_inputs(t, folder))
    end = json.loads((t / 'end.json').read_text())
    got = res.get('end') or {}
    proof['end_machine_equal'] = got.get('hashes') == end['hashes'] and got.get('ee_cycle') == end['ee_cycle']
    marks = res.get('marks') or []
    objectives = segment_module().OBJECTIVES
    if proof.get('records_equal') and proof['end_machine_equal'] and not res.get('diverged'):
        tl.build(t, marks, 'rerun', folder / 'ev.tbl', 'rerun', objectives, extra=dict(proof=proof))
        proof['result'] = 'rerun'
    else:
        # every recorded mark began before the divergence (the re-run stops there): those
        # starts are the kept take's; the beats after the last mark are derived offline
        ev = replay_events(t)
        planned = segment_beats(seg)
        last = marks[-1][0] if marks else None
        rest = planned[planned.index(last) + 1:] if last in planned else planned[len(marks):]
        tk = tl.take_ticks(t)
        beats = tl.beats_from_marks(tk, marks, objectives, 'rerun') if marks else []
        beats = tl.derive_rest(tk, beats, rest, objectives, tl.pickups(tk, ev))
        tl.build(t, None, 'rerun+derived' if marks else 'derived', ev, 'replay', objectives,
                 extra=dict(proof=proof), beats=beats)
        proof['result'] = 'derived'
    remove_try(folder)
    print(f'[{name}] timeline.json: {proof["result"]} ({json.dumps(proof)})', flush=True)
    return proof


def segment_beats(seg) -> list:
    """The beat names a beats() segment plays (its variant), else []."""
    import inspect
    cv = inspect.getclosurevars(seg._run).nonlocals if seg._run.__name__ == 'run' else {}
    variants = cv.get('variants') or ()
    return list(variants[min(seg.attempt, len(variants) - 1)]) if variants else []


def replay_events(take: Path) -> Path:
    """The kept pad log replayed (hidden, exact) with the ev table; the table's path."""
    out = guard(P.TIMELINE_SCRATCH / f'{take.name}_replay')
    if out.exists():
        remove_try(out)
    out.mkdir(parents=True)
    start, end = (json.loads((take / f).read_text()) for f in ('start.json', 'end.json'))
    card = take / 'card_start.ps2'
    with GuidedSession(session.recorded_path(start['state_abs']), out, card if card.exists() else None, 'replay', events=True,
                       blocks=blocks_of(start), probe_blocks=session.probe_blocks_for(start)) as s:
        c = s._client
        c.call('input_timeline', entries=timeline(rop.records(take), start['vsync']), index='vsync', mode='replace')
        rop.schedule_card_events(c, take, s.server_version)
        c.call('run', timeout=86400 + 60, until={'vsyncs': end['vsync'] - start['vsync']}, timeout_s=86400)
        got = rop.machine(c)
        rop.disarm(c, s.root, out)
        s.collect_events(out)
    if got['hashes'] != end['hashes']:
        print(f'[{take.name}] the events replay does not end on the kept machine', flush=True)
    keep = guard(P.TIMELINE_SCRATCH / f'{take.name}_ev.tbl')
    shutil.copyfile(out / 'ev.tbl', keep)
    shutil.copyfile(out / 'ev.tbl.json', keep.with_name(keep.name + '.json'))
    remove_try(out)
    return keep


def backfill(args) -> int:
    """timeline.json for kept takes that have none (FULL_RUN_PLAN 8.8), one at a time, hidden."""
    chain = load_chain()
    names = args.takes or [t['name'] for t in chain['takes']]
    log = P.TIMELINE_SCRATCH / 'backfill.jsonl'
    for name in names:
        if P.PAUSE.exists():
            print(f'paused ({P.PAUSE})')
            return 2
        if (take_dir(name) / 'timeline.json').exists() and not args.force:
            print(f'[{name}] has a timeline.json: skipped')
            continue
        proof = backfill_one(chain, name)
        P.TIMELINE_SCRATCH.mkdir(parents=True, exist_ok=True)
        with log.open('a') as f:
            f.write(json.dumps(dict(take=name, **proof)) + '\n')
    return 0


def timeline_cmd(args) -> int:
    return tl.show(args.take, not args.beats_only)


def chapters_cmd(args) -> int:
    return tl.print_chapters(args.all)


def resume(args) -> int:
    chain = load_chain()
    plan = segment_module().PLAN
    done = {t['segment'] for t in chain['takes']}
    nxt = next((p for p in plan if p[1] not in done), None)
    if nxt is None:
        print('every planned segment is kept')
        return 0
    if P.PAUSE.exists():
        P.PAUSE.unlink()
    args.take, args.segment = nxt
    return take(args)


def verify_cmd(args) -> int:
    return 0 if verify(take_dir(args.take), args.shift) else 1


def _same_machine(got: dict, want: dict) -> bool:
    """The machine a take starts or ends on: every hashed region and the EE cycle (the agent vsync counts
    from the session's start and is not restored by a load, so it is not compared)."""
    return got['hashes'] == want['hashes'] and got['ee_cycle'] == want['ee_cycle']


def show_plan(args) -> list:
    """The kept takes `show` plays, in chain order: the take (or the one holding --at's chain time), then,
    with --through, every next kept take up to LAST (default the chain's last)."""
    names = [t['name'] for t in load_chain()['takes']]
    first = args.take
    if args.at:
        parts = [float(x) for x in args.at.split(':')]
        secs = sum(v * 60 ** i for i, v in enumerate(reversed(parts)))
        off = tl.chain_offsets()
        want = secs * CFG.VSYNC_HZ
        first = next((n for n in reversed(names) if off[n] <= want), names[0])
        if want >= off['_total']:
            sys.exit(f'--at {args.at}: the chain is {tl.clock(off["_total"] / CFG.VSYNC_HZ)} long')
        print(f'--at {args.at}: {first} holds it (the take starts at chain time {tl.clock(off[first] / CFG.VSYNC_HZ)},'
              f' {tl.clock(want / CFG.VSYNC_HZ - off[first] / CFG.VSYNC_HZ)} before the asked point)', flush=True)
    if not first:
        sys.exit('show: name a take or give --at MM:SS')
    if first not in names:
        sys.exit(f'{first} is not a kept take')
    if args.through is None:
        return [first]
    last = args.through or names[-1]
    if last not in names or names.index(last) < names.index(first):
        sys.exit(f'--through {last}: not a kept take at or after {first}')
    return names[names.index(first):names.index(last) + 1]


def show(args) -> int:
    """Watch kept takes, read-only: each take's own pad from its own start state, in its own block mode, in a
    visible window at 59.94 Hz with sound (the emulator's own limiter: no per-tick halts). With --through the
    next takes follow in the same window: at each boundary the next take's start state is loaded in place
    (state_load) when its block mode and memory card equal the session's, else the session is relaunched
    (the g46 -> g47 upstream -> canonical boundary). Every take's start and end machine is checked against
    its start.json / end.json (hashes + EE cycle) and its end card against card_end.ps2, so the playback is
    the kept chain's, exactly; a mismatch stops the show."""
    plan = show_plan(args)
    mode, limiter = ('hidden', False) if args.hidden else ('visible', True)
    scratch = guard(P.SCOUT / f'show_{plan[0]}')
    if scratch.exists():
        remove_try(scratch)
    scratch.mkdir(parents=True)
    s, rows, ok, t_end = None, [], True, None
    try:
        for name in plan:
            t = take_dir(name)
            start, end = (json.loads((t / f).read_text()) for f in ('start.json', 'end.json'))
            blocks, card = blocks_of(start), t / 'card_start.ps2'
            shape = session.probe_blocks_for(start)     # the take's probe-block shape (fork 0.8.0)
            t0 = time.monotonic()
            how = 'launch'
            if s is not None:
                same_card = s.card_path().read_bytes() == card.read_bytes()
                same_timing = s.blocks == blocks and s.timing.get('probe_blocks') == shape
                if same_timing and same_card:
                    how = 'load'
                else:
                    # a state file carries no block shapes: a take recorded under another timing model
                    # gets a new instance launched under its own
                    how = 'relaunch (' + ('blocks ' + s.blocks + ' -> ' + blocks if s.blocks != blocks
                                          else 'probe blocks -> ' + shape if not same_timing
                                          else 'card differs') + ')'
                    s.close()
                    s = None
            if s is None:
                # the session folder is scratch (its logs land there); the kept take is only read
                s = GuidedSession(session.recorded_path(start['state_abs']), scratch, card, mode, limiter=limiter, blocks=blocks,
                                  probe_blocks=shape)
                s.__enter__()
                got0 = s.start_machine
            else:
                s._client.call('state_load', path=str(session.recorded_path(start['state_abs'])))
                got0 = rop.machine(s._client)
            c = s._client
            if not _same_machine(got0, start):
                print(f'{name}: the session is not on the take\'s start machine: stopped', flush=True)
                ok = False
                break
            base = got0['vsync']            # agent vsyncs run on from the session's start
            c.call('input_timeline', entries=timeline(rop.records(t), start['vsync']), index='vsync',
                   mode='replace')
            events = rop.card_events(t)     # the take's card re-seats, at its vsyncs counted from this start
            if events and rop.version_tuple(s.server_version) < (0, 5, 0):
                raise RuntimeError(f'{name}: card re-seats need DebugServer 0.5.0, the server is {s.server_version}')
            for e in events:
                c.call('card_reseat', **dict(e, at_vsync=e['at_vsync'] - start['vsync'] + base))
            hitch = time.monotonic() - (t_end if t_end is not None else t0)
            print(f'{name}: {how}, {blocks} blocks, {end["vsync"] - start["vsync"]} vsyncs '
                  f'({tl.clock((end["vsync"] - start["vsync"]) / CFG.VSYNC_HZ)})'
                  + (f'; {len(events)} card re-seat(s)' if events else '')
                  + (f'; boundary {hitch:.2f} s' if t_end is not None else ''), flush=True)
            t1 = time.monotonic()
            c.call('run', timeout=86400 + 60, until={'vsyncs': end['vsync'] - start['vsync']}, timeout_s=86400)
            t_end = time.monotonic()
            got = rop.machine(c)
            exact = _same_machine(got, end)
            card_end = t / 'card_end.ps2'     # the card as the take left it (g80: the clear save)
            card_ok = not card_end.exists() or s.card_path().read_bytes() == card_end.read_bytes()
            rows.append(dict(take=name, how=how, boundary_s=round(hitch, 2) if len(rows) else None,
                             run_s=round(t_end - t1, 1), exact=exact, card=card_ok))
            print(f'{name}: end machine {"EXACT" if exact else "DIFFERS"}, card {"equal" if card_ok else "DIFFERS"} '
                  f'to the take\'s ({t_end - t1:.1f} s)', flush=True)
            exact = exact and card_ok
            if not exact:
                ok = False
                break
    finally:
        if s is not None:
            s.close()
        remove_try(scratch)
    if len(plan) > 1:
        print(json.dumps(rows))
    return 0 if ok else 1


def fork(args) -> int:
    """Fork the chain back to an earlier kept take: the later kept takes move into
    _tries/ (deleted once the new branch passes them)."""
    chain = load_chain()
    names = [t['name'] for t in chain['takes']]
    if args.take not in names:
        sys.exit(f'{args.take} is not a kept take')
    keep = names.index(args.take) + 1
    for t in chain['takes'][keep:]:
        dst = guard(P.TRIES_DIR / t['name'] / 'abandoned')
        dst.parent.mkdir(parents=True, exist_ok=True)
        take_dir(t['name']).rename(dst)
        chain['tries'].append(dict(take=t['name'], ok=False, reason=f'abandoned by a fork to {args.take}'))
    chain['takes'] = chain['takes'][:keep]
    save_chain(chain)
    print(f'chain forked back to {args.take}')
    return 0


def listing(_args) -> int:
    chain = load_chain()
    print(f'state: {chain["state"]}; {len(chain["takes"])} kept takes, {len(chain["tries"])} tries recorded')
    for t in chain['takes']:
        c = t['checkpoint']
        print(f'  {t["name"]}: {t["stretch"]} ({t["mode"]}, try {t["tries"]}) hp {c["hp"]} inf {c["inf"]} '
              f'charge {c["charge"]} area {c["area"]} tags {c["tags"]}')
    return 0


def probe(args) -> int:
    """FULL_RUN_PLAN section 9: a scripted pad for `seconds` from the title state
    into a throwaway take under _tries/_probe; replay shifts; pacing."""
    mode = 'hidden' if args.hidden else 'visible'
    folder = guard(P.TRIES_DIR / '_probe' / mode)
    if folder.exists():
        remove_try(folder)
    seg = segment_module().SEGMENTS['probe']
    seg.seconds = args.seconds
    after = last_kept(load_chain()) if args.from_chain else None
    res = record_try('_probe', seg, after, mode, folder, {}, 1)
    print(json.dumps({k: res.get(k) for k in ('ok', 'reason', 'pacing', 'checkpoint')}, indent=1))
    recs = rop.records(folder)
    sources = sorted({struct.unpack_from('<B', (folder / "input.log").read_bytes(), i + 15)[0]
                      for i in range(0, len(recs) * 32, 32)})
    print(f'input.log: {len(recs)} records, sources {sources}, '
          f'{len({r[2:] for r in recs})} distinct pads', flush=True)
    for shift in [int(x) for x in args.shifts.split(',') if x.strip()]:
        if replay(folder, shift)['exact']:
            print(f'shift {shift}: exact')
            break
    if args.from_chain:                  # a pacing measurement: throwaway
        remove_try(folder)
    return 0


def scout(args) -> int:
    """Hidden scouting (FULL_RUN_PLAN 8.4, 9 step 3): a function of
    guided_run_reference/scouts.py from one of our own states (the chain's takes, our
    fork_refs beats, an earlier scouting state), with the threat monitor; output in
    <scout>/<name>/ (scratch, deleted once its findings are written)."""
    out = guard(P.SCOUT / args.name)
    if out.exists():
        remove_try(out)
    out.mkdir(parents=True)
    state = guard(Path(args.state).resolve())
    # [tool.record_guided_run] scout_sources: more folders of our own states (default build/fork_refs)
    allowed = [*(CFG._path(v) for v in tool_cfg().get('scout_sources', [CFG.BUILD / 'fork_refs'])),
               P.SCOUT, P.GP, CFG.FORK_STATES]
    if not any(Path(os.path.realpath(a)) in state.parents for a in allowed):
        sys.exit(f'{state}: scouting starts only from our own states')
    _use_guided_dir()
    threats = importlib.import_module('threats')
    scouts = importlib.import_module('scouts')
    res: dict = dict(script=args.script, state=str(state), blocks=args.blocks)
    carry = state.with_name(state.stem + '.carry.pkl')   # a --save-exact state's pad hold and monitor
    card = None
    if args.card:
        card = out / 'card_start.ps2'
        shutil.copyfile(guard(Path(args.card).resolve()), card)
    with GuidedSession(state, out, card, 'hidden', blocks=args.blocks) as s:
        r = threats.GuidedRoute(s)
        r.begin()
        if carry.exists():
            pad, mon = pickle.loads(carry.read_bytes())
            r.set_pad(*pad)                    # sent with the first step: reaches the first vsync, as the hold did
            for k, v in mon.items():
                setattr(r.monitor, k, v)
            res['carried'] = dict(pad=list(pad), monitor_tick=mon['tick'])
        try:
            getattr(scouts, args.script)(r, res, args)
        except Exception as exc:  # noqa: BLE001
            res['error'] = f'{type(exc).__name__}: {exc}'[:600]
        pad = r.pad_state
        r.set_pad(0)
        res['player'] = player(s)
        m = r.monitor
        res['monitor'] = dict(stats=m.stats, min_hp=m.min_hp, events=m.events[-300:])
        res['trace'] = [dict(f=row['f'], pos=[round(v, 1) for v in row['pos']], m=row['m1F0'],
                             hp=round(row.get('hp', -1), 1)) for row in r.rows[::15]]
        if args.save_exact:
            # A beat boundary (GUIDED-33, FULL_RUN_PLAN 38): saved at the tick stop, no run to the vsync, and
            # the pad hold and the monitor carried, so a scout from it continues exactly like the straight run.
            s._client.call('state_save', path='end.p2s', exact=True, timeout=300)
            rop.collect(s.root, 'end.p2s', out / 'end.p2s')
            m = r.monitor
            mon = dict(tick=m.tick, last=m.last, near=m.near, cool=m.cool, events=m.events, stats=m.stats,
                       min_hp=m.min_hp)
            (out / 'end.carry.pkl').write_bytes(pickle.dumps((pad, mon)))
        elif args.save:
            # A take boundary: the pad released and the run to the next vsync, exactly as a take ends (take()),
            # so a straight scout from it is what the next take replays. Inputs after it land one vsync later
            # than in a run that goes straight on (GUIDED-33): never use it for a mid-segment state.
            s.to_vsync()
            s._client.call('state_save', path='end.p2s', exact=True, timeout=300)
            rop.collect(s.root, 'end.p2s', out / 'end.p2s')
        if card is not None:
            shutil.copyfile(s.card_path(), out / 'card_end.ps2')
    (out / 'result.json').write_text(json.dumps(res, indent=1) + '\n')
    print(json.dumps({k: v for k, v in res.items() if k not in ('trace', 'monitor')}, indent=1))
    print('monitor:', json.dumps(dict(stats=res['monitor']['stats'], min_hp=res['monitor']['min_hp'])))
    return 0


def selftest(_args) -> int:
    """The path guard and the source rule (FULL_RUN_PLAN 8.6)."""
    bad = _forbidden()[0] / 'x'
    needle = _forbidden()[0].name          # the human takes' folder name: never written in these files
    try:
        guard(bad)
        print('FAIL: guard let a user-recording path through')
        return 1
    except PermissionError:
        pass
    for f in (Path(__file__), *sorted(guided_dir().glob('*.py'))):
        text = f.read_text()
        n = text.count(needle)
        if n:
            print(f'FAIL: {f.name} names the user recordings {n} time(s)')
            return 1
    segs = segment_module().SEGMENTS
    missing = [k for k, v in segs.items() if not getattr(v, 'src', None)]
    if missing:
        print(f'FAIL: segments without src: {missing}')
        return 1
    print(f'selftest ok: guard refuses the user recordings; {len(segs)} segments, all with src')
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='command', required=True)
    p = sub.add_parser('take')
    p.add_argument('take')
    p.add_argument('--segment', required=True)
    p.add_argument('--after', help='must be the last kept take (the chain is one line)')
    p.add_argument('--hidden', action='store_true', help='no window, uncapped, muted; same gameplay')
    p.add_argument('--tries', type=int, default=3)
    p.add_argument('--pause-after-take', action='store_true')
    p.add_argument('--dry', action='store_true', help='a hidden rehearsal: not verified, not kept, deleted')
    p.add_argument('--compare-with', help='with --dry: compare its pad log with this kept take\'s')
    p.set_defaults(run=take)
    p = sub.add_parser('resume')
    p.add_argument('--hidden', action='store_true')
    p.add_argument('--tries', type=int, default=3)
    p.add_argument('--pause-after-take', action='store_true')
    p.set_defaults(run=resume, after=None, dry=False, compare_with=None)
    p = sub.add_parser('verify')
    p.add_argument('take')
    p.add_argument('--shift', type=int, default=SHIFT)
    p.set_defaults(run=verify_cmd)
    p = sub.add_parser('show', help='watch kept takes (visible, real time, sound), read-only')
    p.add_argument('take', nargs='?', help='the first take (or give --at)')
    p.add_argument('--through', nargs='?', const='', default=None, metavar='LAST',
                   help='then every next kept take in chain order up to LAST (default: the chain\'s last take, '
                        'the ending, the credits and the clear save), in one window')
    p.add_argument('--at', metavar='[H:]MM:SS', help='start at the kept take holding this chain time '
                   '(the times `chapters` prints)')
    p.add_argument('--hidden', action='store_true', help='tests only: no window, uncapped, muted')
    p.set_defaults(run=show)
    p = sub.add_parser('fork')
    p.add_argument('take')
    p.set_defaults(run=fork)
    sub.add_parser('list').set_defaults(run=listing)
    p = sub.add_parser('timeline', help="a take's beats and events with times (timeline.json)")
    p.add_argument('take')
    p.add_argument('--beats-only', action='store_true')
    p.set_defaults(run=timeline_cmd)
    p = sub.add_parser('chapters', help='YouTube-style chapter timestamps over the kept chain')
    p.add_argument('--all', action='store_true', help='every event kind')
    p.set_defaults(run=chapters_cmd)
    p = sub.add_parser('backfill', help='timeline.json for kept takes (re-run, hidden)')
    p.add_argument('takes', nargs='*')
    p.add_argument('--force', action='store_true', help='rewrite an existing timeline.json')
    p.set_defaults(run=backfill)
    p = sub.add_parser('probe')
    p.add_argument('--seconds', type=float, default=120)
    p.add_argument('--hidden', action='store_true')
    p.add_argument('--shifts', default='-1,0,-2,1', help="'' skips the replay check")
    p.add_argument('--from-chain', action='store_true',
                   help='start from the last kept take (a pacing measurement in gameplay; deleted after)')
    p.set_defaults(run=probe)
    p = sub.add_parser('scout')
    p.add_argument('name')
    p.add_argument('--state', required=True)
    p.add_argument('--script', required=True)
    p.add_argument('--save', action='store_true',
                   help='keep end.p2s as a TAKE boundary (pad released, run to the vsync): a segment\'s end')
    p.add_argument('--save-exact', action='store_true',
                   help='keep end.p2s as a BEAT boundary (tick stop, pad hold and monitor carried): a scout from '
                        'it continues exactly like the straight run; never a take\'s start')
    p.add_argument('--arg', default='')
    p.add_argument('--blocks', choices=('canonical', 'upstream'), default='canonical',
                   help='the timing mode (default canonical; upstream only to reproduce a pre-0.4.0 take)')
    p.add_argument('--card', default='',
                   help="a memory card image for slot 1 (e.g. a kept take's card_end.ps2; GUIDED-69, the save "
                        "screen); without it the session's own fresh card. The card after the scout is kept as "
                        "card_end.ps2 in the scout folder")
    p.set_defaults(run=scout)
    sub.add_parser('selftest').set_defaults(run=selftest)
    args = ap.parse_args()
    return args.run(args)


if __name__ == '__main__':
    sys.exit(main())
