#!/usr/bin/env python3
"""Origin: <port>/tools/mid_route_beats.py @ 61ae64aa
Status: reference
Technique: ANY BEAT FROM A START CARD (discovery runs). A beat far into the game is run alone:
the port loads a start card built from the beat's source state (build_start_saves.py),
places the player at the recorded position, plays the beat's recorded pad and steers along
the recorded path. A loaded game is not the recording's machine (RNG, timers, actors, camera
come from the load), so this is NOT a row-by-row comparison; it checks (1) no fail-stop, (2)
the saved progress block at the end equals the recording's except the bytes a load or the
clock owns, (3) the end position is within a radius. It finds missing code and wrong
progress logic long before the area is row-exact.
Adapt: the beat table, the progress block's address / size and its "owned" bytes, and the fault
patterns of your port's log. The per-beat exception lists (LEAD, PATH_EDIT, RESTORE,
BEAT_MODE, ...) are emptied here: each entry in the source recorded one place where a card
start differs from continuous play, with the reason in its comment.
Paths: in the source port this file lived in <port>/tools/. Here the checkouts come from the
environment: PORT_DIR (the port, default: the current directory) and DECOMP_DIR (the decomp,
default: <PORT_DIR>/../decomp). Emulator drivers (pcsx2_session, route_capture,
record_original_play, record_guided_run) are this library's tools/emulator; the other port
modules it imports are not part of the library (README.md lists them).
Addresses, take / beat names and env switches (EM_*) below are Extermination examples.

Mid-game beats, one by one, from start cards.

The New Game route smoke compares the early route row for row from boot
(tools/test_level_smoke_area01r.py); here any later beat runs alone, from the start-point card built from its fork recording's source state (tools/build_start_saves.py,
EM_START_AT): the boot title's LOAD GAME of that state's progress block,
placed at the recorded player position, then the beat's recorded pad
(EM_START_AT_PAD, the recorder's effective pad: no recorded corrections on
these beats) steered along the recorded path (EM_START_AT_PATH).

A loaded game is not the recording's machine state (the RNG, the timers,
the actors' states and the camera come from the area load, not from the
route), so these runs are not row-by-row comparisons. What each run checks:

  1. no fail-stop: the run reaches the pad script's end without a fault
     line (a worker fault, the loader's, the stream lanes', the GS head's);
  2. the beat's end state: at the script's end the progress block
     D_00810700..D_00810D3F equals the recording's end snapshot, but for
     the bytes a loaded game or the run's clock owns (the frame count
     D_00810750..53, the load pose D_00810710..2F, the loaded flag +0x0F and
     the check byte +0x63F); every other difference is listed by offset;
  3. the end position is within END_RADIUS of the recording's last row
     (the steering keeps the route, not the exact float path).

A run named in CARD_PROOF is checked against the original instead: the original LOADed the same card
on the emulator fork and played the port's effective pad (a card-proof capture module, not in the library),
and the port from the card with that pad must equal it at every beat's end (the progress block but its
owned bytes, the position, the frame counter). EM_MID_ROUTE_RECORDING=1 checks such a run against the
recording as before. Why: a card run that misses the recording's end is no regression when the ORIGINAL
loading the same card misses it the same way; the proof turns "known miss" into "equal to the original".

Usage (native arm64 macOS; build/extermination and make start-saves first):

  python3 tools/mid_route_beats.py --list
  python3 tools/mid_route_beats.py                       # every chain, in route order
  python3 tools/mid_route_beats.py a22 a06               # some chains
  python3 tools/mid_route_beats.py --single a22_02       # one beat from its own card

Output: build/mid_route/<beat>.log (the run; a FAIL's problems beyond the first three, cut to 300
characters, in <log>.<beat>.problems.txt; EM_VERBOSE=1 prints them all), build/mid_route/pads/ (the
pads and paths, disc-derived: never committed).
"""
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reference_root as refs  # noqa: E402

ROOT = Path(os.environ.get('PORT_DIR', Path.cwd())).resolve()      # the port checkout (reference copy)
BIN = Path(os.environ.get('EM_MID_ROUTE_BIN', str(ROOT / 'build/extermination')))
OUT = ROOT / 'build/mid_route'
# The host switches of a run: headless, unpaced, silent; tools/watch_recording.py
# replaces them to show the same run in a window.
HOST = dict(EM_HEADLESS='1', EM_UNCAPPED='1', EM_MUTE='1')
# A beat's checks read no picture: skip the draws (EM_NO_RENDER, docs/LAUNCHER_OPTIONS.md; proof:
# tools/test_norender_equal.py). EM_MID_ROUTE_RENDER=1 draws as before.
if os.environ.get('EM_MID_ROUTE_RENDER') != '1':
    HOST['EM_NO_RENDER'] = '1'
# Seconds without a new pad frame line before a run gives up (None: the timeout
# alone). A player who died stops the script's clock.
STALL = None
END_RADIUS = 4.0
PAD_MAX = 65536
BLOCK, SIZE = 0x810700, 0x640      # Extermination example: the saved progress block
# The block bytes a loaded game or the run's clock owns (see the docstring).
OWNED = set(range(0x10, 0x30)) | set(range(0x50, 0x54)) | {0x0F, 0x63F}

# The route sets (folders of recorded beats under the decomp's build/fork_refs/).
# Extermination example: the source named thirty sets here; the three that
# tools/guided_chain.py reads are kept (kept takes turned into route sets by
# tools/capture_from_take.py).
G17_ROUTE = 'guided-20261117/s87/route_g17'
G16_ROUTE = 'guided-20261117/s87/route_g16'
G20_ROUTE = 'guided-20261117/s87/route_g20'
# beat: (start card, route recording, beat folder). A group's first beat
# starts from the group's arrival card.
# Extermination example: five of the source's 168 beats are kept to show the shape.
BEATS = {
    'a22_00': ('area22', 's87/route_a22', 'a22_00_door7'),
    'a22_01': ('a22_01', 's87/route_a22', 'a22_01_corridor'),
    'a22_02': ('a22_02', 's87/route_a22', 'a22_02_progression_exit'),
    'g45': ('g45', G17_ROUTE, 'g45_area14_area17'),
    'g46': ('g46', G17_ROUTE, 'g46_area17_ramp'),
}
GROUPS = {'a22': ('a22_',)}
# Legacy-mode notes that are not faults: 001D1EF0 / 00200830 (every load), and
# AREA11's two (em_scene_bindings UM_00199C50 / UM_001CB590: the first level has
# no reader of the collision scratch metadata, and its walk's current-actor store
# has no bone-palette tail), which an AREA11 load from a card reports (chain g11).
FAULT = re.compile(r'FAULT|faulted|fault:|the game task is stopped|refused|Assertion|'
                   r'(?<!Mkdir, )fail-stop|reached without port code: (?!001D1EF0|00200830|00199C50|001CB590)')


def beat_dir(beat):
    _card, route, folder = BEATS[beat]
    return refs.capture(route) / folder


# Beats whose card is the LOAD GAME of an area request (lane PORT-LIVE-A17): the source state
# holds the next area's bytes with its load still ahead (g46: g45's end, AREA17 entry 0), so the
# card's own load has run before control. The recording's rows up to the original's placement
# (001B07C0: the first row whose position leaves row 0's) and the two frames after it are dropped:
# the port places the player at the frame before control and starts the script two frames after
# its placement. Row k of the trimmed beat is the recording's row k + skip.
REQUEST_CARDS = {'g46'}


def request_skip(rows):
    """The rows a request card's load and placement take: the placement row + 2."""
    placed = next(i for i in range(1, len(rows)) if rows[i]['pos'] != rows[0]['pos'])
    assert all(r['ph'] in ('L', 'P') for r in rows[:placed + 1]), 'a request card\'s load holds play'
    return placed + 2


def trace(beat):
    t = json.loads((beat_dir(beat) / 'trace.json').read_text())
    assert not t.get('teleports'), (beat, 'reference contains teleports')
    assert not t.get('v263_pad_corrections'), (beat, 'a recorded pad correction: not modelled here')
    assert len(t['rows']) == t['frames'] + 1, (beat, 'truncated reference')
    if beat in REQUEST_CARDS:
        skip = request_skip(t['rows'])
        held = [r for r in t['inputs'] if r['f'] <= skip]
        assert all(r['buttons'] == 0 and (r['lx'], r['ly']) == (127, 127) for r in held), (beat, 'input in the load')
        rows = [dict(r, f=r['f'] - skip) for r in t['rows'][skip:]]
        inputs = [dict(held[-1], f=0)] + [dict(r, f=r['f'] - skip) for r in t['inputs'] if r['f'] > skip]
        # the rand() word of the first kept row (TRACE_RANDS' convention: script frame 0 takes it)
        t = dict(t, rows=rows, inputs=inputs, frames=t['frames'] - skip, first_counter=t['first_counter'] + skip,
                 skip=skip, skip_rand=t['rows'][skip]['rand'])
    return t


# Neutral frames before a beat's first row in a run from a card: an arrival
# script replays at a loaded game's arrival (the recording's row 0 is past it,
# the player locked), so the recorded walk waits for it.
# beat -> frames. Extermination example: five beats in the source (195 or 210 frames).
LEAD = {}


# Steering only (no pad byte changes): a recorded press made at the very edge of
# a Use's reach misses when a card's player stands a fraction short of the row, so
# the rows of a frame range aim at a point further in:
# beat -> ((first frame, last frame, x, z), ...). Extermination example: two beats in the source.
PATH_EDIT = {}


def prepare(name, beats):
    """The chain's EMA1 pad (each beat's recorded commands, placed at its
    first counter relative to the chain's first beat), its path (the
    recorded x, z per row; a counter gap between beats holds the last
    position) and the marks (each beat's last row but the last beat's)."""
    traces = [trace(b) for b in beats]
    base = traces[0]['first_counter']
    pads = OUT / 'pads'
    pads.mkdir(parents=True, exist_ok=True)
    rows, sent, path, marks = [], None, [], []
    lead = LEAD.get(beats[0], 0)
    if lead:
        r0 = traces[0]['rows'][0]
        path = [(r0['pos'][0], r0['pos'][2], r0['yaw'])] * lead
        rows.append((0, 0, 127, 127))
        sent = (0, 127, 127)
    for b, t in zip(beats, traces):
        off = t['first_counter'] - base + lead
        # a beat may start on the previous beat's last counter (row 0 = that
        # row: the sixteenth level's recordings)
        assert off >= len(path) - 1, (b, 'beats overlap', off, len(path))
        del path[off:]
        while len(path) < off:
            path.append(path[-1])
        for r in t['inputs']:
            value = (r['buttons'], r['lx'], r['ly'])
            if value != sent or (rows and rows[-1][0] == r['f'] + off):
                rows.append((r['f'] + off, *value))
                sent = value
        rows_path = [(r['pos'][0], r['pos'][2], r['yaw']) for r in t['rows']]
        for lo, hi, x, z in PATH_EDIT.get(b, ()):
            rows_path[lo:hi + 1] = [(x, z, yaw) for _x, _z, yaw in rows_path[lo:hi + 1]]
        path += rows_path
        marks.append(off + t['frames'])
    last = marks.pop()
    # PAD_MAX: the port's pad-script row limit (raised from 4096 when a long chain sent thousands of changes)
    assert rows and len(rows) <= PAD_MAX and all(0 <= f <= last for f, *_ in rows), name
    pad = pads / f'{name}.pad'
    pad.write_text('\n'.join([f'EMA1 1 {last} 1'] + [f'{f} {b:x} {lx} {ly}' for f, b, lx, ly in rows]) + '\n')
    path_file = pads / f'{name}.path'
    path_file.write_text('\n'.join(f'{i} {x!r} {z!r} {y!r}' for i, (x, z, y) in enumerate(path)) + '\n')
    return pad, path_file, marks, traces


def source_rand(beat):
    """The recording's rand() state word (*D_0024295C + 0x58) in the beat's
    source state: the creatures draw the recording's stream from control
    (EM_START_AT_RAND, comparison only)."""
    t = json.loads((beat_dir(beat) / 'trace.json').read_text())
    if beat in REQUEST_CARDS:
        return int(trace(beat)['skip_rand'], 16)
    ram = (Path(t['source_state']).resolve().parent / 'eeMemory.bin').read_bytes()
    block = int.from_bytes(ram[0x24295C:0x242960], 'little')
    return int.from_bytes(ram[block + 0x58:block + 0x5C], 'little')


# The beats whose source state holds the bugs where the route left them, not
# at a load's placements (0012A5D0 nodes chase the player): the comparison
# anchor EM_START_AT_RESTORE gives them the source state's records and clock
# at script frame 0 (docs/STARTUP.md; comparison only).
RESTORE = set()             # Extermination example: fifteen beat names in the source


# The actions whose motion the stick or a script drives directly, where steering
# only harms: hangs 32, 34, 40; the crawl 44, 45, 46 (a junction turns on the
# stick); the slide 48. A beat may add its own: a13c_04's cure (62, 65), whose hit
# the steering drags back. Not generally: elsewhere 62 is a bite's recoil, which
# the steering keeps on the recording's path.
RAW_ACTIONS = (32, 34, 40, 44, 45, 46, 48)
RAW_BEAT = {'a13c_04': (62, 65)}


def raw_rows(beats, traces, lead):
    """The script frames of RAW_ACTIONS: the stick is the recorded one there."""
    out, base = [], traces[0]['first_counter']
    for beat, t in zip(beats, traces):
        off = t['first_counter'] - base + lead
        at = None
        actions = RAW_ACTIONS + RAW_BEAT.get(beat, ())
        for r in t['rows']:
            if r.get('m1F0') in actions:     # a guided take's rows carry it at row 0 only
                at = r['f'] if at is None else at
                end = r['f']
            elif at is not None:
                out.append((at + off, end + off + 2))
                at = None
        if at is not None:
            out.append((at + off, end + off + 2))
    return ','.join(f'{a}-{b}' for a, b in out[:16])


# per-beat steering mode ('steer' | 'both'); Extermination example: eight beats in the source
BEAT_MODE = {}

# Lane N1's beats (AREA03 subs 1 and 2, AREA04 sub 1): the per-row rand() table,
# the load anchors, and on RESTORE_STEERED the source's creatures; the steering
# stays (a card's camera is not the recording's).
N1_BEATS = ('a03b_', 'a03c_', 'a03d_', 'a04c_', 'a04d_')
# Beats that cross a load with only its anchor (EM_START_AT_LOADS): the
# constructed start k01's AREA00 sub 2 -> AREA14 load (k01_02), whose end
# block holds the infection drain's phase (0015D100 counts the player's
# +0x2FC only in play; the host drive's shorter load ran it ~300 frames longer).
LOAD_BEATS = ('k01_',)
RESTORE_STEERED = set()     # Extermination example: eleven beat names in the source


def restore_anchor(beat):
    t = json.loads((beat_dir(beat) / 'trace.json').read_text())
    folder = Path(t['source_state']).resolve().parent
    clock = int.from_bytes((folder / 'scratchpad.bin').read_bytes()[0x3B68:0x3B6C], 'little')
    return f'{folder / "eeMemory.bin"}:1:{clock:x}'


def rand_anchors(name, beats, traces):
    """The recording's rand() state word per script frame over the chain
    (tools/record_beat_rands.py), when every beat has its table: a card's
    draws of a frame need not fall in the original's order across owners, so
    the creatures' choices keep the recording's only with the word put back
    each frame (EM_START_AT_RANDS, comparison only). None without tables."""
    tables = [ROOT / 'build/beat_rands' / f'{b}.txt' for b in beats]
    if not all(t.exists() for t in tables):
        return None
    base = traces[0]['first_counter'] + LEAD.get(beats[0], 0) * -1
    rows = {}
    for table, t in zip(tables, traces):
        off = t['first_counter'] - base
        for line in table.read_text().splitlines():
            f, word = line.split()
            rows[int(f) + off] = word
    out = OUT / 'pads' / f'{name}.rands'
    out.write_text(''.join(f'{f} {w}\n' for f, w in sorted(rows.items())))
    return out


# The guided run's takes record the rand() state word every row (take.rec's 'rand', the
# word *(D_0024295C) + 0x58 that record_beat_rands.py reads on the fork): their per-frame table
# comes from the trace itself: script frame r takes row r's word (rows.tbl samples it at the main
# loop's 001AAF28, before the frame's owners; with this the port's draws and positions line up with
# the rows: g46's skip frame, its walk), comparison only.
TRACE_RANDS = ('g4',)


def trace_rands(name, beats, traces):
    base = traces[0]['first_counter'] - LEAD.get(beats[0], 0)
    out = OUT / 'pads' / f'{name}.rands'
    lines = []
    for t in traces:
        off = t['first_counter'] - base
        lines += [f'{off + r} {row["rand"]}\n' for r, row in enumerate(t['rows'])]
    out.write_text(''.join(lines))
    return out


def load_anchors(name, beats, traces):
    """(area, sub, room, script frame) of each room change in the chain: the
    first row after it with the fade-in running (D_0028A9A0's substate 1). The
    host drive ends a load sooner than the recording's, and a script clock left
    behind gives the world frames the recording does not have
    (EM_START_AT_LOADS, comparison only)."""
    base = traces[0]['first_counter'] - LEAD.get(beats[0], 0)
    out = []
    for t in traces:
        off = t['first_counter'] - base
        rows = t['rows']
        for i in range(1, len(rows)):
            if rows[i]['area4'][:6] != rows[i - 1]['area4'][:6]:
                j = next((k for k in range(i, len(rows)) if int(rows[k]['fade'][:4], 16) == 0x0100), None)
                if j is not None:
                    key = bytes.fromhex(rows[j]['area4'][:6])
                    if not out or out[-1][:3] != tuple(key):
                        out.append((*key, off + j))
    if not out:
        return None
    path = OUT / 'pads' / f'{name}.loads'
    path.write_text(''.join(f'{a:x} {b:x} {c:x} {f}\n' for a, b, c, f in out))
    return path


def row0_fade(beat):
    """The transition level at the recording's row 0 (D_0028A9A0 +4; 0 when
    no fade runs there): a loaded game's fade-in refuses the player's input,
    so the script starts at the same level (EM_START_AT_FADE)."""
    t = json.loads((beat_dir(beat) / 'trace.json').read_text())
    fade = bytes.fromhex(t['rows'][0]['fade'])
    return fade[4] if fade[0] else 0


def end_block(beat):
    ram = (beat_dir(beat) / 'eeMemory.bin').read_bytes()
    return ram[BLOCK:BLOCK + SIZE]


def ranges(offsets):
    out = []
    for o in offsets:
        if out and o == out[-1][1] + 1:
            out[-1][1] = o
        else:
            out.append([o, o])
    return out


def check_end(beat, t, pos, block_hex):
    problems = []
    last = t['rows'][-1]
    d = math.dist(pos, last['pos'])
    if d > END_RADIUS:
        problems.append(f'{beat}: end position {pos} is {d:.2f} from the recording\'s {last["pos"]}')
    got, want = bytes.fromhex(block_hex), end_block(beat)
    diff = [i for i in range(SIZE) if got[i] != want[i] and i not in OWNED]
    if diff:
        problems.append(f'{beat}: end block differs at ' + ', '.join(
            f'D_{BLOCK + a:08X}' + (f'..{BLOCK + b:08X}' if b != a else '') +
            f' (port {got[a:b + 1].hex()} original {want[a:b + 1].hex()})' for a, b in ranges(diff)[:12]))
    return problems


def run(name, card, beats, timeout):
    """One run from the card: the beats' pads in one script; each beat's end
    checked at its mark (the last at the script's end). Returns (results,
    seconds, log): results = [(beat, problems or None when not reached)]."""
    pad, path, marks, traces = prepare(name, beats)
    log_path = OUT / f'{name}.log'
    env = {k: v for k, v in os.environ.items() if not k.startswith('EM_')}
    env.update(HOST)
    # EM_MID_ROUTE_FB: GS fields to capture (EM_FB_CAPTURE_TICKS' "tick:path;..."), with
    # EM_MID_ROUTE_RENDER=1, for a pixel comparison with the beat's original capture.
    if os.environ.get('EM_MID_ROUTE_FB'):
        env['EM_FB_CAPTURE_TICKS'] = os.environ['EM_MID_ROUTE_FB']
        env['EM_AREA_CHANGE_LOG'] = str(OUT / f'{name}.area_change.log')    # captures count its ticks
    env.update(EM_START_AT=card, EM_START_AT_PAD=str(pad), EM_START_AT_PATH=str(path),
               EM_START_AT_RAND=f'{source_rand(beats[0]):08x}',
               EM_START_AT_FADE=str(row0_fade(beats[0])))
    # EM_MID_ROUTE_TRACE=<file>: the run's per-script-frame position, health,
    # infection and rand() word (EM_START_AT_TRACE, em_scene_creature_trace).
    if os.environ.get('EM_MID_ROUTE_TRACE'):
        env['EM_START_AT_TRACE'] = str(Path(os.environ['EM_MID_ROUTE_TRACE']).resolve())
    if marks:
        env['EM_START_AT_MARKS'] = ','.join(map(str, marks))
    if beats[0].startswith(('a13b_', 'a13c_', 'a13d_')) or beats[-1].startswith(('a13b_', 'a13c_', 'a13d_')):
        env['EM_START_AT_FINE'] = '2' if beats[0] in ('a13c_04', 'a13c_05') else '1'
    raw = raw_rows(beats, traces, LEAD.get(beats[0], 0))
    if raw:
        env['EM_START_AT_RAW'] = raw
    # EM_MID_ROUTE_MODE: anchor (the source's bugs, the rand() table, the pad
    # alone), both (the anchors and the steering), steer (the steering alone).
    # Default: BEAT_MODE, each beat's furthest run (docs/AREA08_PORT.md).
    mode = os.environ.get('EM_MID_ROUTE_MODE') or BEAT_MODE.get(beats[0], 'anchor')
    rands = ROOT / 'build/beat_rands' / f'{beats[0]}.txt'
    if beats[0] in RESTORE and mode != 'steer':
        if len(beats) == 1 and rands.exists():
            env['EM_START_AT_RANDS'] = str(rands)
        env['EM_START_AT_RESTORE'] = restore_anchor(beats[0])
        if mode == 'anchor':
            del env['EM_START_AT_PATH']    # with the anchors the recorded pad alone keeps the route
    if beats[0].startswith(N1_BEATS):
        table = rand_anchors(name, beats, traces)
        if table:
            env['EM_START_AT_RANDS'] = str(table)
        loads = load_anchors(name, beats, traces)
        if loads:
            env['EM_START_AT_LOADS'] = str(loads)
        if beats[0] in RESTORE_STEERED:
            env['EM_START_AT_RESTORE'] = restore_anchor(beats[0])
    elif beats[0].startswith(TRACE_RANDS):
        env['EM_START_AT_RANDS'] = str(trace_rands(name, beats, traces))
        if 'clock' in traces[0]['rows'][0]:
            env['EM_START_AT_CLOCK'] = f"0:{traces[0]['rows'][0]['clock']:x}"
    elif beats[0].startswith(LOAD_BEATS):
        loads = load_anchors(name, beats, traces)
        if loads:
            env['EM_START_AT_LOADS'] = str(loads)
    start = moved = time.time()
    ended = False
    clock = 0
    with open(log_path, 'w') as log:
        proc = subprocess.Popen([str(BIN)], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            while proc.poll() is None:
                time.sleep(0.5)
                text = log_path.read_text(errors='replace')
                if 'pad end at' in text and 'block at the pad end' in text:
                    ended = True
                    break
                if FAULT.search(text) or time.time() - start > timeout:
                    break
                if STALL:
                    if text.count('pad frame') != clock:
                        clock, moved = text.count('pad frame'), time.time()
                    elif time.time() - moved > STALL:
                        break
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
    text = log_path.read_text(errors='replace')
    seconds = time.time() - start
    faults = [ln for ln in text.splitlines() if FAULT.search(ln) and 'block ' not in ln]
    reports = re.findall(r'pad (?:mark \d+|end) at \(([-\d.]+),([-\d.]+),([-\d.]+)\)[^\n]*\n'
                         r'[^\n]*block at (?:pad mark \d+|the pad end) ([0-9A-F]+)', text)
    results = []
    for k, (b, t) in enumerate(zip(beats, traces)):
        if k < len(reports):
            x, y, z, blk = reports[k]
            results.append((b, check_end(b, t, [float(x), float(y), float(z)], blk)))
        else:
            clock = re.findall(r'pad frame (\d+) at', text)
            why = ('fault: ' + faults[0][:300]) if faults else \
                f'no end report within {timeout:.0f} s (last pad frame {clock[-1] if clock else "-"})'
            results.append((b, [why]))
            break
    if not ended and len(results) == len(beats) and not results[-1][1]:
        results[-1] = (results[-1][0], ['the script did not end'])
    return results, seconds, log_path


# Runs (a chain, or a beat from its own card) whose card LOAD the original was captured playing with the
# port's effective pad: the port from the card equals that capture at every beat's end. Such a run is
# checked against the capture, not the recording. {run: why the recording is not the reference}.
# Extermination example: ~40 entries (each a one-line reason such as "the original from the card dies at the
# same frame too"); the table is game data and was removed.
CARD_PROOF = {}

# Beats whose run from their own card cannot reach the recording's end, with the evidence. They still FAIL;
# the note says why, so that a lane does not chase them as a regression. {beat: reason}
CARD_LIMITS = {}

# A chain: one run from its card through these beats in recorded order
# (the creatures, the RNG from control and the camera evolve as in the
# recording from the group's arrival; the side beats run alone).
# Extermination example: two of the source's 39 chains are kept.
CHAINS = {
    'a22': ('area22', ('a22_00', 'a22_01', 'a22_02')),
    'g17': ('g45', ('g45', 'g46')),
}


def main(argv):
    if argv == ['--list']:
        for b, (card, route, folder) in BEATS.items():
            print(f'{b:8} EM_START_AT={card:8} {route}/{folder}')
        for n, (card, beats) in CHAINS.items():
            print(f'chain {n:8} EM_START_AT={card:8} {" ".join(beats)}')
        return 0
    timeout = float(os.environ.get('EM_MID_ROUTE_TIMEOUT', '900'))
    single = '--single' in argv
    argv = [a for a in argv if a != '--single']
    if argv in ([], ['all']):
        names = list(CHAINS) if not single else list(BEATS)
    else:
        names = argv
    if not BIN.exists():
        print(f'{BIN} is missing (make all)', file=sys.stderr)
        return 2
    runs = []
    for n in names:
        if not single and n in CHAINS:
            runs.append((n, *CHAINS[n]))
        elif n in BEATS:
            runs.append((n, BEATS[n][0], (n,)))
        else:
            print(f'mid_route_beats: unknown chain or beat {n!r}', file=sys.stderr)
            return 2
    bcp = None
    if CARD_PROOF:
        import beat_card_proof as bcp   # the project's card-proof capture module (not in the library)
    passed = total = 0
    for name, card, beats in runs:
        if name in CARD_PROOF and os.environ.get('EM_MID_ROUTE_RECORDING') != '1' and \
                not (bcp.capture_dir(name) / 'capture.json').exists():
            print(f'{name}: no capture {bcp.capture_dir(name)} (disc-derived, never committed): checked against '
                  'the recording')
        elif name in CARD_PROOF and os.environ.get('EM_MID_ROUTE_RECORDING') != '1' and \
                (card, tuple(beats)) == ((CHAINS[name][0], tuple(CHAINS[name][1])) if name in CHAINS
                                         else (BEATS[name][0], (name,))):
            start = time.time()
            results = bcp.against_capture(name, timeout, OUT / 'card_proof' / name)
            print(f'{name} (EM_START_AT={card}, {time.time() - start:.0f} s, against the original\'s card run '
                  f'bp_{name}: {CARD_PROOF[name]}):')
            for b, problems in results:
                total += 1
                passed += not problems
                print(f'  {b}: {"PASS" if not problems else "FAIL"}')
                for p in problems[:3]:
                    print(f'    {p[:300]}')
            for b in beats[len(results):]:
                total += 1
                print(f'  {b}: not reached')
            sys.stdout.flush()
            continue
        results, seconds, log_path = run(name, card, beats, timeout)
        print(f'{name} (EM_START_AT={card}, {seconds:.0f} s, {log_path.relative_to(ROOT)}):')
        for b, problems in results:
            total += 1
            passed += not problems
            print(f'  {b}: {"PASS" if not problems else "FAIL"}')
            if problems and beats == (b,) and card == BEATS[b][0] and b in CARD_LIMITS:
                print(f'    known (its card): {CARD_LIMITS[b]}')
            verbose = os.environ.get('EM_VERBOSE') == '1' or os.environ.get('V') == '1'
            for p in (problems if verbose else problems[:3]):
                print(f'    {p if verbose else p[:300]}')
            if problems and not verbose:
                # The full detail beside the run log; EM_VERBOSE=1 prints it all.
                result = log_path.with_suffix(f'.{b}.problems.txt')
                result.write_text('\n'.join(problems) + '\n')
                if len(problems) > 3 or any(len(p) > 300 for p in problems):
                    print(f'    (all {len(problems)} in {result.relative_to(ROOT)})')
        for b in beats[len(results):]:
            total += 1
            print(f'  {b}: not reached')
        sys.stdout.flush()
    print(f'mid_route_beats: {passed} of {total} beats pass')
    return 0 if passed == total else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
