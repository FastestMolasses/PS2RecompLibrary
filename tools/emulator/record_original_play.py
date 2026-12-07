#!/usr/bin/env python3
"""record_original_play.py - record a person playing the ORIGINAL game.

Origin: <decomp>/tools/record_original_play.py @ c27c1cd5
Status: needs-config (untested on a second game) for play / verify / list;
        write_rec() and `trace` (the take as an EMREC recording for the port) are a
        reference part, tied to Extermination's row fields, off unless
        [tool.record_original_play] emrec = true.  Adapted to the general fork's
        client 23474dc19 (version 0.8.0: the instance root comes from the client, the
        keep root from [emulator] keep_root, every pad slot's input log is kept and
        replayed, a take records its timing model and is replayed under it, busy is
        told apart from gone); from the origin's move to another emulator base
        (2026-12-06): a take starts from the state this build can load (its identical
        regenerated twin: pcsx2_session.state_for_build), a state the build cannot load
        is refused before the launch, start.json / end.json / verify.json carry the
        instance's identity (pcsx2_session.fork_identity), a take's recorded start state
        is found through pcsx2_session.recorded_path; not run against an emulator
Adapt:  [tool.record_original_play] title_state (where a first take starts), spans (what
        to tabulate per game tick), out; see README.md "Config keys".  Needs the fork's
        `pcsx2dbg` package ([emulator] fork_python) and, for the reference part, numpy
        and the port-side `emrec` module (looked for in ../video/video_compare, ../video,
        ./video_compare, or [tool.record_original_play] emrec_dir).

A take is played in a visible debugging-fork window, keyboard or controller, at
normal speed with sound. The fork logs the pad it applied at every vsync. When
the take ends, the same pad is replayed hidden from the same state and the
machine is compared at the take's last vsync: if EE RAM, scratchpad, VU data and
IOP RAM hash equal, the input file alone reproduces the take, so it can be
re-driven for traces, states and comparisons.

Takes chain: a take can start from the state an earlier take ended on, so a
long playthrough can be played over several sittings. Every take starts from a
true state, so one that fails its check costs that take, not the takes after it.
A take can also start where a recorded route beat ended (--beat; the states
matched by [tool.record_original_play] beat_glob), to play on from a place the
route recordings reached. Such a take starts from that beat's machine, not from
the title, so a port-side stitcher that plays takes back to back does not chain it.

Usage (the fork app runs x86_64; on Apple Silicon under Rosetta; use the
project's .venv python, from the project root):

  python tools/emulator/record_original_play.py play run1
  python tools/emulator/record_original_play.py play run2 --after run1
  python tools/emulator/record_original_play.py play hall1 --beat <beat name>
  python tools/emulator/record_original_play.py verify run1
  python tools/emulator/record_original_play.py trace run1
  python tools/emulator/record_original_play.py list

Press Enter in the terminal to end a take; do not close the game window, as
that loses the end state. The take is verified straight after (the origin
measured about 3.5 times normal speed); Ctrl+C skips that, and verify runs it
later.

The window is the one exception to the hidden-only launch rule: only when the
person at the machine asked for it. Everything else stays on the launcher's
scratch data: the person's own slots, memory cards and settings are never
touched. A take plays with its own formatted card (ps2_card.py), continued from
the take before it, so a save inside a take is really written.

Where the files are while a take runs (fork 0.7.0+): the emulator writes the input
log, the tables and the end state into the instance's write root, which the fork's
client names (`Instance.root`: a folder under the keep root, [emulator] keep_root /
$PCSX2_AGENT_KEEP, that no cleaning command deletes), so a take whose session died
is still there.  When a take ends, its files are MOVED from that root into
<out>/<take>/; the fork removes its own scratch (BIOS copies, emulator data) at
shutdown, and this tool deletes nothing of a session.  The take's memory card lives
in a temp folder this tool makes and removes itself (card_folder / drop_card).

Timing model (fork 0.8.0): start.json records `timing` (the engine's timing model
and probe-block shape, pcsx2_session.fork_timing).  A replay launches with the
shape the take was recorded under (pcsx2_session.probe_blocks_for: a take without
the field was recorded before 0.8.0, so with split probe blocks).

Configuration (fork 0.10.0): start.json records `config` (the fingerprint of the
emulation settings in force and whether they are the fork's reference
configuration, pcsx2_session.fork_config); verify.json records the replay's and
the take's, and `config_differs` (None when either side does not say; True by
design for a take played with a hardware renderer and replayed with the software
one, since the renderer is one of the fingerprinted keys).

Output: <out>/<take>/ (derived from the user's disc: never committed):
input.log (the fork's 32-byte input records of one port) with input.log.ports
(every pad slot, engine 0.6.0+; keep both), rows.tbl (the configured spans
per game tick, for finding a first difference), start.json, end.json, end.p2s,
card_start.ps2, card_end.ps2, verify.json, and with emrec on take.rec (an EMREC
recording of the take for the port). Recordings are never deleted by cleanup.
"""
import argparse
import atexit
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pcsx2_session as session  # noqa: E402
import ps2_card  # noqa: E402

CFG = session.CFG
HERE = Path(__file__).resolve().parent


def tool_cfg():
    """The [tool.record_original_play] table of ps2project.toml (read on first use)."""
    return CFG.project.tool('record_original_play')


def _emrec_dir():
    """The folder holding the port-side `emrec` module (the reference part only)."""
    wanted = tool_cfg().get('emrec_dir')
    for folder in ([CFG._path(wanted)] if wanted else []) + [HERE.parent / 'video/video_compare', HERE.parent / 'video',
                                                             HERE / 'video_compare']:
        if (folder / 'emrec.py').exists():
            return folder
    raise FileNotFoundError('emrec.py not found: set [tool.record_original_play] emrec_dir')


# Imported on first use: numpy and emrec (write_rec only), and the fork's own launcher and
# table reader (`pcsx2dbg`, MIT, in the fork repo at [emulator] fork_python).
np = session.LazyImport('numpy')
emrec = session.LazyImport('emrec', path=_emrec_dir)
launcher = session.fork_import('pcsx2dbg.launcher')
LaunchConfig = session.fork_import('pcsx2dbg.launcher', 'LaunchConfig')
Session = session.fork_import('pcsx2dbg.launcher', 'Session')
Table = session.fork_import('pcsx2dbg.tables', 'Table')


def out_dir():
    """[tool.record_original_play] out: the takes' folder (Extermination: build/human_play)."""
    return CFG._path(tool_cfg().get('out', CFG.BUILD / 'human_play'))


def title_state():
    """[tool.record_original_play] title_state: the state a first take starts from
    (Extermination: <fork_states>/slot01_title/state.p2s, the title fading in)."""
    return CFG._path(CFG.project.require('tool.record_original_play.title_state'))


RTC = '2026-01-01 00:00:00'      # a fixed emulated clock, so sessions repeat
REGIONS = ['ee_ram', 'ee_scratch', 'vu0_data', 'vu1_data', 'iop_ram']
# Lock_wait: a take started while another job holds the emulator waits its turn.
LOCK_WAIT = 1800
# A replay's held key could read as released for one tick, once a run, at a place
# that differed between runs (the origin saw it at ticks 3090, 4611 and 9438): the source
# ini binds every [Pad1] input to a keyboard key, and the emulator's host input layer clears
# those binds on a host event, writing the controller between the timeline's vsync and the
# game's read. The replay therefore runs with [Pad1] bound to nothing and no input source
# (REPLAY_INPUT_OFF), so the timeline is the controller's only writer. The tries stay for
# host failures.
TRIES = 3
PAD1_BINDS = ('Up', 'Right', 'Down', 'Left', 'Triangle', 'Circle', 'Cross', 'Square', 'Select', 'Start', 'L1', 'L2',
              'R1', 'R2', 'L3', 'R3', 'LUp', 'LRight', 'LDown', 'LLeft', 'RUp', 'RRight', 'RDown', 'RLeft')
REPLAY_INPUT_OFF = {'InputSources': {'Keyboard': 'false', 'SDL': 'false', 'Mouse': 'false'},
                    'Pad1': {k: '' for k in PAD1_BINDS}}


def _span(entry):
    """A config span {name, addr, len} as the fork's table_add wants it."""
    addr = entry['addr']
    return dict(name=entry['name'], src=entry.get('src', 'ee'),
                addr=addr if isinstance(addr, str) else f'0x{int(addr):08X}', len=int(entry['len']))


def spans():
    """The per-tick table's columns: [tool.record_original_play] spans, else the main-loop
    counter and, when [emulator] pad_block is set, the game's processed pad block.
    Extermination example (README.md): pad 0x00810E70/32, pos 0x00810350/12, counter
    0x70003B64/4, area 0x00810700/4, a load gate, a scratchpad selector word, the first task
    record, yaw, rand()'s state word and the world clock: what its EMREC rows and its
    first-difference search need."""
    conf = tool_cfg().get('spans')
    if conf:
        return [_span(e) for e in conf]
    out = [dict(name='counter', src='ee', addr=f'0x{CFG.FRAME_COUNTER:08X}', len=4)]
    if CFG.PAD_BLOCK is not None:
        out.insert(0, dict(name='pad', src='ee', addr=f'0x{CFG.PAD_BLOCK:08X}', len=int(tool_cfg().get('pad_len', 32))))
    return out


def movie_spans():
    """[tool.record_original_play] movie_spans (optional): a per-VSYNC table, for state
    that changes inside one main-loop iteration. Extermination example: the flag of its
    blocking movie player (0x00821058/4), which runs a whole movie inside one tick."""
    return [_span(e) for e in tool_cfg().get('movie_spans', [])]


def compare_fields():
    """The rows.tbl columns first_difference() compares, in order: [tool.record_original_play]
    compare_fields, else every span (Extermination: pad, pos)."""
    return list(tool_cfg().get('compare_fields') or [s['name'] for s in spans()])


SDL = {'Up': 'DPadUp', 'Right': 'DPadRight', 'Down': 'DPadDown', 'Left': 'DPadLeft', 'Triangle': 'FaceNorth',
       'Circle': 'FaceEast', 'Cross': 'FaceSouth', 'Square': 'FaceWest', 'Select': 'Back', 'Start': 'Start',
       'L1': 'LeftShoulder', 'R1': 'RightShoulder', 'L2': '+LeftTrigger', 'R2': '+RightTrigger', 'L3': 'LeftStick',
       'R3': 'RightStick', 'LUp': '-LeftY', 'LDown': '+LeftY', 'LLeft': '-LeftX', 'LRight': '+LeftX',
       'RUp': '-RightY', 'RDown': '+RightY', 'RLeft': '-RightX', 'RRight': '+RightX'}


def play_ini(take):
    """The project's base ini ([emulator] ini) with the first controller bound beside
    the keyboard (a key may repeat in the section; the launcher's dict can't).  A
    played take needs a full base ini: the minimal ini the launcher generates
    without one has no [Pad1] section to extend."""
    if CFG.FORK_INI is None:
        sys.exit('a played take needs a base PCSX2.ini with a [Pad1] section: set [emulator] ini '
                 '(the fork\'s agent/docs/SETUP.md, "The base ini", says how to make one)')
    text = CFG.FORK_INI.read_text()
    lines = ''.join(f'{pad} = SDL-0/{name}\n' for pad, name in SDL.items())
    assert '[Pad1]\n' in text, 'no [Pad1] section in the source ini'
    path = take / 'PCSX2.ini'
    path.write_text(text.replace('[Pad1]\n', '[Pad1]\n' + lines, 1))
    return path


def show(pid):
    subprocess.run(['osascript', '-e', 'tell application "System Events" to tell (first process whose unix id is '
                    f'{pid}) to set {{visible, frontmost}} to {{true, true}}'], capture_output=True, timeout=20)


def open_session():
    """The fork's launcher Session for a take: the project's run lock, and the keep root the
    project names ([emulator] keep_root / $PCSX2_AGENT_KEEP; None = the fork's default,
    <scratch base>/keep, which is in the temp directory and is cleared by the operating
    system after some days)."""
    # keep_base only when the project names one: a client before 0.7.0 has no such argument
    keep = {'keep_base': CFG.KEEP_ROOT} if CFG.KEEP_ROOT is not None else {}
    return Session(lock=CFG.RUN_LOCK, lock_wait=LOCK_WAIT, **keep)


def instance_root(inst):
    """The write root of a launched instance, as the fork's client names it (`Instance.root`;
    since 0.7.0 <keep root>/<session id>/<instance>).  Never built by hand."""
    return Path(inst.root)


_CARD_FOLDERS = []


def card_folder():
    """A new, empty folder for one session's memory card: this tool's own, in the temp
    directory (outside ~/Documents, where a hidden emulator would block on the system's
    access prompt), not inside the fork's session scratch.  A card with a save in the
    fork's scratch would count as a keeper there and keep the session's record open; here
    the tool that made the folder removes it (drop_card; also at exit)."""
    cards = Path(os.path.realpath(tempfile.mkdtemp(prefix='ps2lib-cards-')))
    _CARD_FOLDERS.append(cards)
    return cards


def drop_card(cards):
    """Remove a card_folder() once its card was copied into the take: the files directly in
    it, then the folder.  Only a folder card_folder() made; nothing is followed."""
    if cards is None or cards not in _CARD_FOLDERS:
        return
    _CARD_FOLDERS.remove(cards)
    if cards.is_symlink() or not cards.is_dir():
        return
    for entry in cards.iterdir():
        if entry.is_file() or entry.is_symlink():
            entry.unlink()
    try:
        cards.rmdir()
    except OSError:
        pass                    # something else put a folder there: leave it


atexit.register(lambda: [drop_card(c) for c in list(_CARD_FOLDERS)])


def use_card(s, take, cfg):
    """The take's card in slot 1 of the session: a formatted one, so a save in
    a take is written (the fresh cards a session gets by default are not), and
    no second card. A take's card continues the take it follows. The folder is
    this tool's own (card_folder): returns it; drop_card() it after the session
    closed. Takes from before this have no card."""
    if not (take / 'card_start.ps2').exists():
        return None
    cards = card_folder()
    shutil.copyfile(take / 'card_start.ps2', cards / 'Mcd001.ps2')
    cfg.ini_overrides.update({'Folders': {'MemoryCards': str(cards)}, 'MemoryCards': {'Slot2_Enable': 'false'}})
    return cards


def blocks_of(start):
    """The block mode a take was recorded in (DebugServer 0.4.0, docs/PCSX2_FORK.md): start.json
    `blocks`; a take without the field (every take of the user's so far) is 'upstream'."""
    return start.get('blocks', 'upstream')


def live_config(take, state, hidden):
    # a new play is recorded on canonical blocks (the server's default since 0.4.0)
    # renderer 17 = Metal (macOS), audio through Cubeb: the person watches and hears this one
    return LaunchConfig(**{**session.fork_launch_defaults(), 'ini': play_ini(take)},
                        iso=CFG.DEFAULT_ISO, statefile=state, rtc=RTC, renderer=17, present=True, unlimited=False,
                        audio_backend='Cubeb', lease_s=86400,
                        ini_overrides={'InputSources': {'Keyboard': 'true', 'SDL': 'true'},
                                       'SPU2/Output': {'OutputMuted': 'true' if hidden else 'false'}})


def replay_config(state, blocks='upstream', probe_blocks=None):
    """probe_blocks: 'split' | 'whole' | None (None = the project's default: the profile's
    timing.probe_blocks, else the engine's).  A replay passes the shape its take was recorded
    under (replay_config_for), because a recording replays exactly only under the timing
    model that made it (fork 0.8.0, agent/docs/DETERMINISM.md)."""
    kw = dict(session.fork_launch_defaults())
    if probe_blocks == 'split':
        kw['split_probe_blocks'] = True
    elif probe_blocks == 'whole':
        kw.pop('split_probe_blocks', None)       # a take recorded with whole blocks overrides the profile's pin
    kw.update(iso=CFG.DEFAULT_ISO, statefile=state, rtc=RTC, renderer=13, unlimited=True, lease_s=86400,
              upstream_blocks=blocks == 'upstream',
              ini_overrides={k: dict(v) for k, v in REPLAY_INPUT_OFF.items()})
    return LaunchConfig(**kw)


def replay_config_for(start):
    """The replay launch for a take's start.json: its state, its block mode and the
    probe-block shape it was recorded under (no `timing` in it = before 0.8.0 = split)."""
    return replay_config(start_state(start), blocks_of(start), session.probe_blocks_for(start))


def start_state(start):
    """The state file a take's replay loads: its start.json `state` (found after the repository
    moved: recorded_path), or that state's identical regenerated twin when this build cannot
    load the original (state_for_build)."""
    return session.state_for_build(session.recorded_path(start['state']))


def records(take):
    """The input log's 32-byte records (one port: the timeline's first slot, else port 0)
    as (vsync, tick, buttons, lx, ly, rx, ry).  Every pad slot: pad_tracks()."""
    data = (take / 'input.log').read_bytes()
    return [struct.unpack_from('<IIH4B', data, i) for i in range(0, len(data) - 31, 32)]


def card_events(take):
    """The input log's memory-card re-seats (DebugServer 0.5.0, docs/PCSX2_FORK.md): one dict per record with
    byte 16 bit 0 set: at_vsync (the record's vsync), port (byte 17), slot (byte 18), frames (u16 at 20)."""
    data = (take / 'input.log').read_bytes()
    return [dict(at_vsync=struct.unpack_from('<I', data, i)[0], port=data[i + 17], slot=data[i + 18],
                 frames=struct.unpack_from('<H', data, i + 20)[0])
            for i in range(0, len(data) - 31, 32) if data[i + 16] & 1]


def version_tuple(v):
    return tuple(int(x) for x in str(v or '0').split('.')[:3] if x.isdigit())


def schedule_card_events(c, take, server_version):
    """Before an input_timeline replay's `run`: re-schedule every re-seat the take's input log marks (an
    input_timeline replay does not repeat them by itself). A take with a mark needs DebugServer >= 0.5.0.
    Returns the replies."""
    events = card_events(take)
    if events and version_tuple(server_version) < (0, 5, 0):
        raise RuntimeError(f'{take.name}: its input log marks {len(events)} card re-seat(s); the server is '
                           f'{server_version}, card_reseat needs 0.5.0')
    return [c.call('card_reseat', **e) for e in events]


def timeline(rows):
    """The log as a replay's entries. The game reads a host pad one vsync
    before the log's record of it (a timeline's in that record's vsync): hence
    the -1 (tool behaviour of the fork's input log, measured with
    record_guided_run.py `probe`; re-measure it on a new game or fork version)."""
    entries, last = [], None
    for row in rows:
        if row[2:] != last:
            entries.append([max(row[0] - rows[0][0] - 1, 0), *row[2:]])
            last = row[2:]
    return entries


def pad_tracks(take):
    """Every recorded pad slot of the take's input log, through the fork's own reader
    (pcsx2_session.read_input_log: input.log plus input.log.ports when the engine wrote it):
    {slot: [(vsync, tick, buttons, lx, ly, rx, ry), ...]}.  A one-port log (before 0.6.0)
    gives its one slot."""
    log = session.read_input_log(take / 'input.log')
    tracks = {}
    for r in log.records:
        for slot, p in r['pads'].items():
            tracks.setdefault(int(slot), []).append(
                (r['vsync'], r['tick'], p['buttons'], p['lx'], p['ly'], p['rx'], p['ry']))
    return tracks


def timeline_args(take):
    """The `input_timeline` parameters that replay a take: the 32-byte records' port alone
    when no other slot ever left neutral (the call every engine understands, unchanged), else
    one track per slot that did (`ports`, engine 0.6.0+).  Each track follows timeline()'s
    rule."""
    rows = records(take)
    one = dict(entries=timeline(rows), index='vsync', mode='replace')
    if not (take / 'input.log.ports').exists():
        return one
    neutral = (0, 0x7F, 0x7F, 0x7F, 0x7F)
    tracks = {slot: rws for slot, rws in pad_tracks(take).items() if any(r[2:] != neutral for r in rws)}
    data = (take / 'input.log').read_bytes()
    main_port = data[14] if len(data) >= 32 else 0      # byte 14 of a record: the port it names
    if set(tracks) <= {main_port}:
        return dict(one, port=main_port) if main_port else one
    return dict(ports={str(slot): timeline(rws) for slot, rws in sorted(tracks.items())},
                index='vsync', mode='replace')


def arm(c):
    c.call('halt')
    c.call('set_tick_pc', pc=CFG.LOOP_TOP)
    c.call('input_log', on=True, path='input.log')
    c.call('table_add', name='rows', path='rows.tbl', trigger='tick', spans=spans())
    if movie_spans():
        c.call('table_add', name='movie', path='movie.tbl', trigger='vsync', spans=movie_spans())


def collect(root, name, dest):
    """Move one finished file from the instance root to its place in the take.  Moved, not
    copied: the root is in the keep root, which no tool ever empties, so a copy would leave
    a second one there for good.  Only a file the emulator has closed."""
    shutil.move(str(root / name), str(dest))


def disarm(c, root, take, prefix=''):
    """Collect the run's logs from the instance root (the client's `Instance.root`) into
    the take: the input log with its every-slot file (input.log.ports, engine 0.6.0+) and
    the tables."""
    c.call('input_log', on=False)
    c.call('table_remove', name='rows')
    names = ['input.log', 'rows.tbl', 'rows.tbl.json']
    if (root / 'input.log.ports').exists():
        names.insert(1, 'input.log.ports')
    if movie_spans():
        c.call('table_remove', name='movie')
        names += ['movie.tbl', 'movie.tbl.json']
    for name in names:
        collect(root, name, take / f'{prefix}{name}')


def machine(c):
    state = c.call('state')
    hashes = c.call('hash_regions', regions=REGIONS)
    return dict(vsync=state['vsync'], tick=state['tick'], ee_cycle=state['ee_cycle'], pc=state['pc'],
                hashes=hashes['regions'])


def beat_state(name):
    """The end state of a recorded route beat (the newest match of [tool.record_original_play]
    beat_glob, a glob under the project root with a {name} placeholder; Extermination:
    build/fork_refs/levels-recordings-*/s87/route_*/{name}_*/state.p2s)."""
    pattern = tool_cfg().get('beat_glob')
    if not pattern:
        sys.exit('--beat needs [tool.record_original_play] beat_glob')
    found = sorted(CFG.ROOT.glob(pattern.format(name=name)))
    found = [path for path in found if '_failed' not in path.parts]
    if not found:
        sys.exit(f'no recorded route beat named {name}')
    return found[-1]


def play(args):
    take = out_dir() / args.take
    if take.exists():
        sys.exit(f'{take} already exists: choose a new take name')
    if args.after and args.beat:
        sys.exit('--after and --beat are two different starts: choose one')
    state = out_dir() / args.after / 'end.p2s' if args.after else beat_state(args.beat) if args.beat else title_state()
    if not state.exists():
        sys.exit(f'{state} is missing')
    state = session.state_for_build(state)      # another base's state: its identical regenerated twin
    session.check_state_loads(state)            # a state this build cannot load: refused before the launch
    take.mkdir(parents=True)
    before = out_dir() / args.after / 'card_end.ps2' if args.after else None
    if before and before.exists():
        shutil.copyfile(before, take / 'card_start.ps2')
    else:
        ps2_card.write(take / 'card_start.ps2')
    if args.hidden:
        print('hidden check: no window, no input')
    else:
        # the window is shown by show() below, once the take is armed; the launcher's own
        # LaunchConfig.visible would bring the app to the front at launch instead
        launcher._hide = lambda pid: None
    print('Starting the emulator (this waits if a check is using it)...', flush=True)
    with open_session() as s:
        cfg = live_config(take, state, args.hidden)
        cards = use_card(s, take, cfg)
        inst = s.launch('play', cfg)
        c = inst.client()
        c.wait_vm(120)
        arm(c)
        start = machine(c)
        hello = c.call('hello')
        session.check_state_loads(state, hello=hello)
        # timing (the model this take is recorded under; a replay must run under the same one),
        # config, engine, save version and build: session.fork_identity
        identity = session.fork_identity(hello)
        (take / 'start.json').write_text(json.dumps(dict(start, blocks='canonical', server_version=hello.get('server_version'),
                                                         **identity,
                                                         state=str(state), after=args.after,
                                                         beat=args.beat, card='card_start.ps2'), indent=1) + '\n',
                                         encoding='utf-8')
        c.call('run', **{'until': {'vsyncs': 1 << 30}, 'timeout_s': 7 * 86400, 'async': True})
        if not args.hidden:
            show(inst.pid)
            print('Playing. The game window should be in front; click it if keys do nothing.')
            print('Press Enter here to end the take.', flush=True)
        finished = threading.Event()
        if args.seconds:
            threading.Timer(args.seconds, finished.set).start()
        else:
            threading.Thread(target=lambda: (sys.stdin.readline(), finished.set()), daemon=True).start()
        t0 = time.time()
        root = instance_root(inst)
        while not finished.wait(5):
            try:
                c.call('state')         # the lease; also shows an emulator that died
            except TimeoutError:
                # the fork client's EmulatorBusy (0.7.0): alive but slow to answer.  The take goes on.
                continue
            except OSError as exc:
                # EmulatorGone (a ConnectionError): the process is gone; its info names the cause
                cause = (getattr(exc, 'info', None) or {}).get('message') or exc
                sys.exit(f'The emulator closed before Enter ({cause}): the take has no end state. '
                         f'The pad so far is in {take}/input.partial.log; what it wrote is in {root}.')
            shutil.copyfile(root / 'input.log', take / 'input.partial.log')
        c.call('halt')
        end = machine(c)
        disarm(c, root, take)
        c.call('state_save', path='end.p2s', exact=True)
        collect(root, 'end.p2s', take / 'end.p2s')
        shutil.copyfile(cards / 'Mcd001.ps2', take / 'card_end.ps2')
    drop_card(cards)
    end['seconds'] = round(time.time() - t0, 1)
    end.update(identity)
    (take / 'end.json').write_text(json.dumps(end, indent=1) + '\n')
    n = end['vsync'] - start['vsync']
    print(f'Take {args.take}: {n} vsyncs, {n / CFG.VSYNC_HZ / 60:.1f} minutes of game time.', flush=True)
    write_rec(take, '')
    print('Checking that the pad alone reproduces it; Ctrl+C skips this.', flush=True)
    return verify(args)


def verify(args):
    """Replays until one is exact, up to TRIES."""
    take = out_dir() / args.take
    for attempt in range(TRIES):
        if not replay(take, args.take):
            return 0
        if attempt < TRIES - 1:
            print(f'{args.take}: trying again ({attempt + 2} of {TRIES})', flush=True)
    return 1


def replay(take, name):
    """The take's pad from its start state, hidden; its last vsync's machine
    against the take's. Returns 0 when exact."""
    start, end = (json.loads((take / f).read_text()) for f in ('start.json', 'end.json'))
    session.check_state_loads(start_state(start))
    with open_session() as s:
        cfg = replay_config_for(start)        # the take's block mode and probe-block shape
        cards = use_card(s, take, cfg)
        inst = s.launch('replay', cfg)
        c = inst.client()
        c.wait_vm(120)
        arm(c)
        hello = c.call('hello')
        timing, config = session.fork_timing(hello), session.fork_config(hello)
        identity = session.fork_identity(hello)
        got = machine(c)
        if {k: got[k] for k in ('vsync', 'hashes')} != {k: start[k] for k in ('vsync', 'hashes')}:
            print('the replay does not start from the take\'s machine', got, start)
        c.call('input_timeline', **timeline_args(take))      # every pad slot the take used
        t0 = time.time()
        c.call('run', timeout=86400 + 60, until={'vsyncs': end['vsync'] - start['vsync']}, timeout_s=86400)
        seconds = time.time() - t0
        root = instance_root(inst)
        got = machine(c)
        disarm(c, root, take, 'replay_')
        if cards:
            shutil.copyfile(cards / 'Mcd001.ps2', take / 'replay_card_end.ps2')
    drop_card(cards)
    same = got['hashes'] == end['hashes'] and got['ee_cycle'] == end['ee_cycle']
    first = first_difference(take)
    # config: what the replay ran under; take_config: what the take recorded (None = before fork 0.10.0)
    report = dict(exact=same, blocks=blocks_of(start), timing=timing, take_timing=start.get('timing'),
                  config=config, take_config=start.get('config'),
                  config_differs=session.config_differs(start, config),
                  seconds=round(seconds, 1), take=end, replay=got, first_difference=first,
                  engine=identity.get('engine'), build_save_version=identity.get('build_save_version'))
    (take / 'verify.json').write_text(json.dumps(report, indent=1) + '\n')
    print(f'{name}: replay {"EXACT" if same else "DIFFERS"} at vsync {got["vsync"]} ({blocks_of(start)} blocks, replay took {seconds:.0f} s)')
    if first:
        print(f'  {"a passing difference, gone by the end" if same else "first differing row"}: {first}')
    if not same and report['config_differs']:
        # a played take (window, hardware renderer) and its hidden software replay differ in the
        # renderer key by design, so this is said only when the replay is not exact
        print(f'  the replay ran under another emulator configuration than the take '
              f'({config["fingerprint"]} against {start["config"]["fingerprint"]}): compare the two with the '
              "fork's `config` command before reading the game")
    return 0 if same else 1


def trace(args):
    """The take as an EMREC recording (the reference part; see write_rec). A take whose
    table lacks the columns the recording needs is replayed exactly first."""
    take = out_dir() / args.take
    if not tool_cfg().get('emrec', False):
        return write_rec(take, '')
    if 'rand' in Table(take / 'rows.tbl').numpy().dtype.names:
        return write_rec(take, '')
    if (take / 'replay_rows.tbl').exists() and 'rand' in Table(take / 'replay_rows.tbl').numpy().dtype.names and \
            json.loads((take / 'verify.json').read_text())['exact']:
        return write_rec(take, 'replay_')
    code = verify(args)
    if code:
        print(f'{args.take}: no exact replay, so no take.rec')
        return code
    return write_rec(take, 'replay_')


def write_rec(take, prefix):
    """take.rec: one row per game tick with the pad that tick's input step read
    and the anchors the port's playback syncs on, one M row per blocking movie.

    REFERENCE PART (Extermination): the row layout is that project's EMREC format
    (the port-side emrec module) and the columns are its span names (area, spad,
    task0, bd8, pos, yaw, counter, rand, clock, and the movie table). Skipped unless
    [tool.record_original_play] emrec = true. For another game keep the idea (one
    row per game tick: the pad that tick read plus a few anchors the port can sync
    on, and a marker row for anything that blocks inside a tick) and write your own."""
    if not tool_cfg().get('emrec', False):
        print(f'{take.name}: no take.rec ([tool.record_original_play] emrec is off)')
        return 0
    rows = Table(take / f'{prefix}rows.tbl').numpy()
    movie = Table(take / f'{prefix}movie.tbl').numpy()
    pads = {r[0]: r[2:] for r in records(take)}
    flags = [int(v) for v in movie['vsync'][np.frombuffer(movie['movie'].tobytes(), '<u4') == 1]]
    moves, group = [], []
    for v in flags:
        if group and v != group[-1] + 1:
            moves.append(group)
            group = []
        group.append(v)
    if group:
        moves.append(group)
    count, n = len(rows), 0
    clocks = 'clock' in rows.dtype.names        # a take played before the column has none
    lines = ['# EMREC 1', '# source ps2-take', '# mode recording', '# area0 world', f'# take {take.name}',
             f'# tick_hz {CFG.VSYNC_HZ:g}',
             '#cols ' + ' '.join(emrec.COLS) + (' rand clock' if clocks else ' rand')]
    for k in range(count):
        row = rows[k]
        vsync = int(row['vsync'])
        while moves and moves[0][0] < vsync:
            group = moves.pop(0)
            skip = any(pads.get(v, (0,))[0] & emrec.START for v in group)
            lines.append(f'{n} 0 1 M 0x{emrec.START if skip else 0:04x} 128 128 128 128 0 0 0 0 0 0 0 0 0 0 0 -1 -1 -1 -1')
            n += 1
        btn, lx, ly, rx, ry = pads.get(vsync, emrec.NEUTRAL)
        area, spad, task0 = row['area'].tobytes(), row['spad'].tobytes(), row['task0'].tobytes()
        bd8 = row['bd8'].tobytes()[0]
        x, y, z = struct.unpack('<3f', row['pos'].tobytes())
        yaw = struct.unpack('<f', row['yaw'].tobytes())[0]
        counter, rand = (struct.unpack('<I', row[name].tobytes())[0] for name in ('counter', 'rand'))
        # Extermination: area 0 is both the title and a real area; only the game's task tells them apart.
        world = area[0] or task0[9] == 5 or task0[11] or spad[1]
        phase = emrec.phase_of(1 if world else 0, bd8, task0[9], spad[1])
        clock = f' {struct.unpack("<i", row["clock"].tobytes())[0]}' if clocks else ''
        lines.append(f'{n} {counter} 0 {phase} 0x{btn:04x} {lx} {ly} {rx} {ry} {area[0]} {area[1]} {area[2]} {bd8} '
                     f'{spad[1]} {task0[9]} {task0[11]} {x:.9g} {y:.9g} {z:.9g} {yaw:.9g} -1 -1 -1 -1 {rand:08x}{clock}')
        n += 1
    (take / 'take.rec').write_text('\n'.join(lines) + '\n')
    print(f'{take.name}: take.rec, {count} ticks')
    return 0


def first_difference(take):
    """The first game tick whose compared columns (compare_fields(): Extermination's pad
    block and position) differ, or None."""
    a, b = Table(take / 'rows.tbl').numpy(), Table(take / 'replay_rows.tbl').numpy()
    fields = compare_fields()
    for i in range(min(len(a), len(b))):
        for name in fields:
            if a[name][i].tobytes() != b[name][i].tobytes():
                return dict(row=i, tick=int(a['tick'][i]), vsync=int(a['vsync'][i]), field=name,
                            take=a[name][i].tobytes().hex(), replay=b[name][i].tobytes().hex())
    return None if len(a) == len(b) else dict(row=min(len(a), len(b)), field='row count', take=len(a), replay=len(b))


def listing(_args):
    for take in sorted(out_dir().glob('*/end.json')):
        end = json.loads(take.read_text())
        ver = take.with_name('verify.json')
        state = json.loads(ver.read_text())['exact'] if ver.exists() else 'not verified'
        print(f'{take.parent.name}: {end["seconds"] / 60:.1f} min, replay exact: {state}')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('play')
    p.add_argument('take')
    p.add_argument('--after', metavar='TAKE', help='start from the state this take ended on')
    p.add_argument('--beat', metavar='BEAT', help='start where a recorded route beat ended (needs beat_glob)')
    p.add_argument('--hidden', action='store_true', help='a check of the tool: no window, muted')
    p.add_argument('--seconds', type=float, help='end after this long instead of on Enter')
    p.set_defaults(run=play)
    p = sub.add_parser('verify')
    p.add_argument('take')
    p.set_defaults(run=verify)
    p = sub.add_parser('trace')
    p.add_argument('take')
    p.set_defaults(run=trace)
    sub.add_parser('list').set_defaults(run=listing)
    args = parser.parse_args()
    return args.run(args)


if __name__ == '__main__':
    sys.exit(main())
