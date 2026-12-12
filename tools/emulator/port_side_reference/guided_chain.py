#!/usr/bin/env python3
"""Origin: <port>/tools/guided_chain.py @ 61ae64aa
Status: reference
Technique: A CHAIN OF TAKES FROM ONE START CARD, FRAME BY FRAME. Loading a save is not the
continuous play a take recorded (scripts rerun, unsaved objects respawn), so a mid-game
stretch is checked by loading ONE card at a quiet point before an area change and then
playing several takes' recorded pads in order with no reload. The run is driven by a "pad
script" indexed by script frame, with comparison aids listed in the docstring: the
recording's rand() word and world clock per row, load segments re-synchronised at their end
(the port's loads are shorter), recorded drive / loader / sound-bank timing, and a restart
when row 0 lands in the other frame bank. The port's per-frame trace is compared with the
takes' rows: position (0.01), heading, area bytes, rand() word, vitals; load rows are
skipped; per take the first frame of each kind of difference is reported.
Adapt: the chain table (card, route set, takes) and your port's start-at switches. Rules to
keep: a pad change read at tick k is an input at f = k - 2 (PAD_LAG, the emulator's pad
latency for this game); the rand() word compared is the one at the frame's START; comparison
aids are never game behaviour and stay behind developer switches.
Paths: in the source port this file lived in <port>/tools/. Here the checkouts come from the
environment: PORT_DIR (the port, default: the current directory) and DECOMP_DIR (the decomp,
default: <PORT_DIR>/../decomp). Emulator drivers (pcsx2_session, route_capture,
record_original_play, record_guided_run) are this library's tools/emulator; the other port
modules it imports are not part of the library (README.md lists them).
Addresses, take / beat names and env switches (EM_*) below are Extermination examples.

Claude's guided takes played as one continuous run from one start card.

tools/mid_route_beats.py runs a guided take from its own card: a LOAD GAME of
the take's source state. A LOAD GAME is not the continuous play the take
recorded, and the differences are the original's own (docs/SECOND_HALF_AREAS.md
section 5): an arrival script reruns, objects whose kill bits are never saved
respawn, an arrival script waits fewer frames from a card. So here a chain of kept takes is
played the way the user's takes are (tools/watch_takes.py): one card at a
quiet point, before an area change, then every take's recorded pad in order
with no reload, so the area change into the checked area is a real one.

What runs (EM_START_AT, docs/STARTUP.md; comparison aids as the g4x beats'):
  - the card (tools/build_start_saves.py: the first take's source state);
  - EM_START_AT_PAD: the takes' recorded pads, stitched on the takes' counters
    (a pad change read at tick k is an input at f = k - 2, route_capture's
    rule), with no path steering: the pad alone;
  - EM_START_AT_RANDS: each row's rand() word (take.rec's 'rand'; script
    frame r takes row r's word) and EM_START_AT_CLOCKS each row's world clock
    0x70003B68 where the take has the column (route_g17's; route_g16's traces
    predate it): a difference then comes from the logic, not from the stream;
  - EM_START_AT_PHASES: when a load segment ends (phase L: em_replay.c's and
    take.rec's rule) the script's frame becomes the recording's first row after
    its load (the port's disc answers at host speed, so its load is shorter);
  - EM_START_AT_FRAMES: the script's clock follows the engine's frames across a
    status page's open and close (frames no hook steps), and a step at a frame's
    end sets the pad the next frame reads (docs/STARTUP.md);
  - EM_START_AT_STATUS_BG: the pages' background D_002655A0 from the card's
    source state (never reset by the original, so a card from boot differs);
  - EM_START_AT_TRACE: the port's position, heading, area bytes, vitals,
    rand() word, frame-machine state, D_00275BD8 and the frame index
    D_00810E80 per script frame;
  - the original's recorded per-read drive timing (EM_PS2_DRIVE_REPLAY with
    EM_START_AT_COUNTER0) and the takes' recorded screen-module loader reads
    (the table's "L" lines) and sound-bank transfers ("B" lines: each area
    load's 001FB370 status and acknowledgement answers), by default as in
    tools/watch_takes.py (--no-drive-replay, --no-loader-replay,
    --no-bank-replay);
  - row 0 in the recording's bank: a run whose row 0 has the other frame
    index starts again with EM_START_AT_DWELL=1 (--any-bank keeps it).

Every frame is then compared with the takes' rows (route set trace.json, read
only): position (within 0.01), heading, the area bytes, the rand() word (the
port's word at the frame's start, before its reseed: equal when the frame before
drew as many times as the original's; the trace samples each row at the frame's
start, as the recording does: em_start_at_frame_end), and the vitals where the take has them (its hits, from
threats.json: the frame and the health after each). Load rows (phase L) are not
compared. Per take: the first frame of each kind of difference and where the
run stopped (a fault line, the script's end).

Usage (native arm64 macOS; build/extermination and the cards g45 / g49 / g59 first):

  python3 tools/guided_chain.py --list
  python3 tools/guided_chain.py g17            # the takes of chain g17 from its card
  python3 tools/guided_chain.py g16 --until g60   # stop the chain after g60
  python3 tools/guided_chain.py g17 --steer    # steer where the player falls behind the path

Output: build/guided_chain/<chain>/ (run.log, trace.jsonl, the pad and anchor
files, report.txt; disc-derived: never committed).
"""
import argparse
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
import mid_route_beats as mrb  # noqa: E402

ROOT = Path(os.environ.get('PORT_DIR', Path.cwd())).resolve()      # the port checkout (reference copy)
OUT = ROOT / 'build/guided_chain'
SAME = 0.01
PAD_LAG = 2     # capture_from_take / route_capture: a pad read at row k is an input at f = k - 2
TURNED = 0.001

# Takes whose route set is not the chain's own (tools/capture_from_take.py --set ...).
# Extermination example: the source listed three such groups by take name; one empty group is
# kept to show the lookup.
G49_ROUTE = 'guided-20261117/s87/route_g49'
G49_TAKES = ()


def take_route(route, take):
    if take in G49_TAKES:
        return G49_ROUTE
    return route


# chain: (start card, route set, takes in order). The card is the first take's source state.
# Extermination example: two of the source's six chains are kept to show the shape (a chain
# starts from a card at a quiet point BEFORE an area change, so the change into the checked
# area is a real one); the other chains and their per-chain notes were removed.
CHAINS = {
    'g17': ('g45', mrb.G17_ROUTE, ('g45_area14_area17', 'g46_area17_ramp')),
    'g16': ('g59', mrb.G16_ROUTE, ('g59_area01_area06', 'g60_area06_area16')),
}


# The behaviours the trace lists per frame (EM_START_AT_TRACE_KINDS): the creatures that roam
# (behaviour functions by original address).
KINDS = {'g17': '141d20,133e30', 'g16': '12a5d0,1c1030'}
# Chains whose card rebuilds records the recording had mid-cycle: at frame 0 they take the source
# state's bytes (EM_START_AT_RESTORE, comparison only).
RESTORE_AT_START = set()
# Chains whose card's LOAD GAME runs a scene the card's source state had already played: the
# script's row 0 waits for the cutscene selector to return to 0 (EM_START_AT_SCENE_WAIT,
# comparison only).
SCENE_WAIT_AT_START = set()
# Takes at whose row 0 the chain takes the vitals and the restore kinds again from the previous
# take's end image (EM_START_AT_RESTORE's later entries, comparison only): used where an earlier,
# steered stretch took a hit the original did not, so the original's vitals keep the walk (health
# changes the gait) on the row.
RESTORE_AT_TAKES = {}


def load(route, takes, branch=None):
    """The takes' traces stitched on their counters: (rows, inputs, starts).
    rows[f] is the chain's frame f (each row tagged with its take and local
    frame); starts[k] the chain frame of take k's row 0. branch: a trace.json
    that replaces the last take's (lane HEAVY: tools/heavy_capture.py, the take
    replayed on the original to a tick, then another pad)."""
    rows, inputs, starts = [], [], []
    base = None
    for k, take in enumerate(takes):
        path = refs.capture(take_route(route, take)) / take / 'trace.json'
        if branch is not None and k == len(takes) - 1:
            path = branch
        t = json.loads(path.read_text())
        assert not t.get('teleports') and len(t['rows']) == t['frames'] + 1, take
        if base is None:
            base = t['first_counter']
        off = t['first_counter'] - base
        assert off == len(rows), (take, 'the takes are not consecutive', off, len(rows))
        starts.append(off)
        for r in t['rows']:
            rows.append(dict(r, take=k, local=r['f'], f=r['f'] + off))
        for i in t['inputs']:
            # A take's first pad changes are read at its rows 0 and 1, so their inputs lie in the
            # previous take's last rows (f = k - 2: capture_from_take clamps them to 0 for a lone
            # beat; 'k' keeps the row): g48's first stick at row 1 is the chain's frame before g48.
            # The first take's too: f = -1 / -2 are set before the script's first frame (the card's
            # row 1 reads g59's first stick in the original; EM_START_AT_PAD takes f >= -2).
            f = i['k'] - PAD_LAG if 'k' in i else i['f']
            inputs.append(dict(i, f=f + off))
        inputs.sort(key=lambda i: i['f'])
        hits = (t.get('vitals') or {}).get('hits', [])
        for h in hits:
            rows[off + h['f']]['hit'] = h['hp']
    return rows, inputs, starts


def write_inputs(out, rows, inputs, starts):
    pad = out / 'chain.pad'
    lines, sent = [], None
    for r in inputs:
        value = (r['buttons'], r['lx'], r['ly'])
        if value != sent:
            lines.append(f'{r["f"]} {value[0]:x} {value[1]} {value[2]}')
            sent = value
    last = len(rows) - 1
    assert len(lines) <= 65536, 'more pad rows than EM_START_AT_PAD holds (PAD_MAX, em_start_at.c)'
    pad.write_text('\n'.join([f'EMA1 1 {last} 1'] + lines) + '\n')
    rands = out / 'chain.rands'
    rands.write_text(''.join(f'{r["f"]} {r["rand"]}\n' for r in rows))
    clocks = None
    if all('clock' in r for r in rows):
        clocks = out / 'chain.clocks'
        clocks.write_text(''.join(f'{r["f"]} {r["clock"]:x}\n' for r in rows))
    # Load anchors: the first row after each load segment (phase L), em_replay.c's segment rule
    # (the port's loads are shorter: its disc answers at host speed).
    # The original places the player inside the first tick after its load (001B07C0); the port's
    # unstepped load frames place it before its first step: that step is the placement row (the
    # first row within three whose position leaves the one before).
    anchors = []
    for i in range(1, len(rows)):
        if rows[i - 1]['ph'] == 'L' and rows[i]['ph'] != 'L':
            moved = [k for k in range(i, min(i + 4, len(rows))) if rows[k]['pos'] != rows[k - 1]['pos']]
            anchors.append(moved[0] if moved else i)
    loads = None
    if anchors:
        loads = out / 'chain.phases'
        loads.write_text(''.join(f'{f}\n' for f in anchors))
    marks = ','.join(str(s - 1) for s in starts[1:])
    return pad, rands, clocks, loads, marks, anchors


def row0_fade(row):
    fade = bytes.fromhex(row['fade'])
    return fade[4] if fade[0] else 0


def run(name, card, rows, files, timeout, kinds, extra=(), steer=False, source_ram=None, restore=False,
        scene_wait=False, restore_more=(), bank=True):
    pad, rands, clocks, loads, marks, _ = files
    out = OUT / name
    trace = out / 'trace.jsonl'
    log_path = out / 'run.log'
    env = {k: v for k, v in os.environ.items() if not k.startswith('EM_')}
    env.update(mrb.HOST)
    # The recorded disc-drive timing (as tools/watch_takes.py): the takes were played on the PS2's
    # drive, and AREA17's arrival script waits 17 frames on it (its op07 sub 0xC fade).
    env['EM_PS2_DISC_DRIVE_TIMING'] = '1'
    env.update(EM_START_AT=card, EM_START_AT_PAD=str(pad), EM_START_AT_RAND=rows[0]['rand'],
               EM_START_AT_RANDS=str(rands), EM_START_AT_FADE=str(row0_fade(rows[0])),
               EM_START_AT_TRACE=str(trace), EM_START_AT_FRAMES='1')
    if kinds:
        env['EM_START_AT_TRACE_KINDS'] = kinds
    if scene_wait:
        env['EM_START_AT_SCENE_WAIT'] = '1'
    if restore and source_ram and source_ram.exists():
        env['EM_START_AT_RESTORE'] = ','.join([f"{source_ram}:0:{rows[0].get('clock', 0):x}"] +
                                              [f"{ram}:{f}:{rows[f].get('clock', 0):x}" for ram, f in restore_more])
    if source_ram and source_ram.exists():
        # The status pages' background D_002655A0 as the card's source state holds it (its pulse
        # timers draw rand(); a card started from boot holds the ELF's .data image instead).
        env['EM_START_AT_STATUS_BG'] = str(source_ram)
    env.update(v.split('=', 1) for v in extra)
    if steer:
        path = out / 'chain.path'
        upto = len(rows) if steer is True else steer
        path.write_text(''.join(f'{r["f"]} {r["pos"][0]!r} {r["pos"][2]!r} {r["yaw"]!r}\n' for r in rows[:upto]))
        env['EM_START_AT_PATH'] = str(path)
    if clocks:
        env['EM_START_AT_CLOCKS'] = str(clocks)
    elif 'clock' in rows[0]:
        env['EM_START_AT_CLOCK'] = f"0:{rows[0]['clock']:x}"
    if loads:
        env['EM_START_AT_PHASES'] = str(loads)
    if marks:
        env['EM_START_AT_MARKS'] = marks
    start = time.time()
    # The bank at row 0 (comparison only): the recording's frame index D_00810E80 at row 0 is
    # its counter & 1 (compare()); the port's follows the frames it spent from the boot. When
    # the trace's first row is in the other bank, the run starts again with the title holding
    # one more idle tick before LOAD GAME (EM_START_AT_DWELL=1, as a player's later press):
    # everything after it comes a frame later, in the recording's bank.
    want_bank = rows[0]['counter'] & 1 if bank and 'EM_START_AT_DWELL' not in env else None
    for attempt in (0, 1):
        log_path.write_text('')
        if attempt:
            env['EM_START_AT_DWELL'] = '1'
            print('row 0 was in the other bank: again with the title\'s dwell one tick longer '
                  '(EM_START_AT_DWELL=1)', flush=True)
        retry = run_once(env, log_path, trace, timeout, start, want_bank if attempt == 0 else None)
        if not retry:
            break
    text = log_path.read_text(errors='replace')
    faults = [ln for ln in text.splitlines() if (mrb.FAULT.search(ln) and 'block ' not in ln) or
              '001AC070 again' in ln]
    return time.time() - start, faults, trace, log_path


def first_bank(trace):
    """The port's D_00810E80 on the trace's row 0, or None while it is not written."""
    try:
        with open(trace) as f:
            for line in f:
                d = json.loads(line)
                if d.get('t') == 0:
                    return d.get('e80')
    except (OSError, ValueError):
        return None
    return None


def run_once(env, log_path, trace, timeout, start, want_bank):
    """One run of the chain; True when it was stopped at row 0 in the other bank."""
    if trace.exists():
        trace.unlink()      # the port writes it from its first hook on: no earlier run's row 0
    with open(log_path, 'w') as log:
        proc = subprocess.Popen([str(mrb.BIN)], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            while proc.poll() is None:
                time.sleep(0.5)
                if want_bank is not None:
                    got = first_bank(trace)
                    if got is not None:
                        if got != want_bank:
                            return True
                        want_bank = None
                text = log_path.read_text(errors='replace')
                if 'pad end at' in text and 'block at the pad end' in text:
                    break
                if mrb.FAULT.search(text) or time.time() - start > timeout:
                    break
                if '001AC070 again' in text and not env.get('EM_START_AT_RELOAD'):
                    break     # back at the title (the player died): nothing more to compare
                    # (EM_START_AT_RELOAD, the death-and-reload finder, plays on and quits itself)
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
    return False


def compare(rows, takes, trace, anchors=()):
    """Per take: frames compared, the first frame of each kind of difference.
    The rand() word of a load anchor's row is not compared: the port's word
    there follows its own (shorter) load, not the recording's last load row."""
    port = {}
    if trace.exists():
        for line in trace.read_text(errors='replace').splitlines():
            try:
                d = json.loads(line)
            except ValueError:
                continue
            port[d['t']] = d        # the last line of a frame (an anchor may revisit one)
    report = []
    reached = max(port) if port else -1
    for k, take in enumerate(takes):
        mine = [r for r in rows if r['take'] == k]
        first = dict(pos=None, yaw=None, area=None, rand=None, held=None)
        compared = exact = 0
        # The frame index D_00810E80 (the trace's e80; traces before it have none): the
        # recording's is counter & 1 at a row (a take's source state is the previous take's
        # end, stopped in its last row's vsync wait, before that iteration's flip and count:
        # it holds D_00810E80 = 1 - (row 0's counter & 1), the bank of counter row0 - 1; the
        # far light's recorded bank ctx +0x9C agrees on g75). A frame in the other bank draws with the
        # other half-line XYOFFSET, and step K's Z read-back reads the other field's Z
        # (AREA21_PORT.md "Step K's Z read-back"): a comparison alignment, not a row.
        bank = [0, 0, None]
        hits_o = [(r['local'], r['hit']) for r in mine if 'hit' in r]
        hits_p = []
        prev_hp = None
        for r in mine:
            p = port.get(r['f'])
            if p is None:
                continue
            if prev_hp is not None and p['hp'] < prev_hp - 1e-3:
                hits_p.append((r['local'], p['hp']))
            prev_hp = p['hp']
            if r['ph'] == 'L':
                continue
            compared += 1
            away = math.dist(p['pos'], r['pos'])
            same = away <= SAME
            if not same and first['pos'] is None:
                first['pos'] = (r['local'], away, p['pos'], r['pos'])
            if 'yaw' in p:
                turned = abs(math.remainder(p['yaw'] - r['yaw'], math.tau))
                if turned > TURNED and first['yaw'] is None:
                    first['yaw'] = (r['local'], turned)
                same = same and turned <= TURNED
            if p.get('area') and p['area'] != r['area4'][:6] and first['area'] is None:
                first['area'] = (r['local'], p['area'], r['area4'][:6])
            # The script selector 0x70003B8D: the row's phase 'C' (em_replay.c's rule) against the
            # port's s8d (traces before it have none).
            if 's8d' in p and (p['s8d'] != 0) != (r['ph'] == 'C') and first['held'] is None:
                first['held'] = (r['local'], p['s8d'], r['ph'])
            if r['f'] not in anchors and p['rand'] != int(r['rand'], 16) and first['rand'] is None:
                first['rand'] = (r['local'], f'{p["rand"]:08x}', r['rand'])
            exact += same
            if 'e80' in p:
                bank[0] += 1
                if p['e80'] != r['counter'] & 1:
                    bank[1] += 1
                    if bank[2] is None:
                        bank[2] = r['local']
        last = max((r['local'] for r in mine if r['f'] in port), default=None)
        lines = [f'{take}: {len(mine)} rows, {compared} compared, {exact} on the row'
                 + (f', the port reached row {last}' if last is not None else ', not reached')]
        if first['pos']:
            f, d, pp, rp = first['pos']
            lines.append(f'  position leaves at row {f}: {d:.3f} away (port {[round(v, 3) for v in pp]}, '
                         f'row {[round(v, 3) for v in rp]})')
        if first['yaw']:
            lines.append(f'  heading leaves at row {first["yaw"][0]}: {first["yaw"][1]:.4f} off')
        if first['area']:
            lines.append(f'  area bytes differ at row {first["area"][0]}: port {first["area"][1]}, '
                         f'row {first["area"][2]}')
        if first['held']:
            lines.append(f'  script selector differs at row {first["held"][0]}: port 3B8D {first["held"][1]}, '
                         f'row phase {first["held"][2]}')
        if first['rand']:
            lines.append(f'  rand() word differs at row {first["rand"][0]}: port {first["rand"][1]}, '
                         f'row {first["rand"][2]} (the frame before drew differently)')
        if bank[1]:
            lines.append(f'  frame index D_00810E80: {bank[1]} of {bank[0]} compared rows in the other bank '
                         f'(from row {bank[2]})')
        if hits_o or hits_p:
            lines.append(f'  hits (row, health after): original {hits_o}, port {hits_p}')
        report += lines
    return report, reached


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('chain', nargs='?')
    parser.add_argument('--list', action='store_true')
    parser.add_argument('--until', help='the chain\'s last take (a prefix of its name)')
    parser.add_argument('--kinds', help='behaviours whose records the trace lists (hex, comma separated; '
                        'default the chain\'s KINDS)')
    parser.add_argument('--set', action='append', default=[], metavar='EM_X=V',
                        help='an extra variable for the run (instrumentation such as EM_RAND_TRACE)')
    parser.add_argument('--steer', nargs='?', const='*', metavar='TAKE',
                        help='steer along the recorded path (EM_START_AT_PATH, mid_route_beats\' rule) where the '
                        'player falls behind, through TAKE (a prefix; default the whole chain); without it the '
                        'pad alone plays')
    parser.add_argument('--name', help='the output folder under build/guided_chain (default: the chain\'s name; '
                        'a test\'s own run, e.g. tools/test_far_light_readback_reference.py)')
    parser.add_argument('--compare-only', action='store_true', help='compare the last run\'s trace again')
    parser.add_argument('--branch', metavar='JOB',
                        help='lane HEAVY: the last take (--until) is replaced by tools/heavy_capture.py JOB\'s '
                        'original capture (the take replayed to a tick, then the job\'s pad); output '
                        'build/guided_chain/heavy_JOB/ and the trace lists the job\'s kinds')
    parser.add_argument('--poke-shift', type=int, default=0,
                        help='with --branch: move the job\'s constructed writes by this many chain frames')
    parser.add_argument('--no-drive-replay', dest='drive_replay', action='store_false',
                        help='play with the drive model instead of the original\'s recorded per-read drive timing '
                        '(tools/record_drive_replay_guided.py tables, EM_PS2_DRIVE_REPLAY with EM_START_AT_COUNTER0; '
                        'docs/IOP_STREAM.md "Guided takes"; a comparison aid, on by default as in '
                        'tools/watch_takes.py: without it g16\'s g67 / g68 and g17\'s g56 leave the rows on the '
                        'stream timing)')
    parser.add_argument('--drive-replay', dest='drive_replay', action='store_true', default=True,
                        help='(the default) the recorded drive timing')
    parser.add_argument('--any-bank', action='store_true',
                        help='keep the bank the boot gives row 0 (by default a run whose row 0 is in the other '
                        'frame index D_00810E80 than the recording\'s starts again with EM_START_AT_DWELL=1)')
    parser.add_argument('--no-loader-replay', dest='loader_replay', action='store_false',
                        help='without the takes\' recorded screen-module loader reads (record_drive_replay_guided.py '
                        '--loader: the area and bank loads\' busy polls, served as the drive replay\'s "L" lines); '
                        'by default a take that has them takes them, so its loads pass the original\'s read time '
                        '(the area load\'s sound-bank transfer: --no-bank-replay)')
    parser.add_argument('--loader-replay', dest='loader_replay', action='store_true', default=True,
                        help='(the default) the recorded loader reads')
    parser.add_argument('--no-bank-replay', dest='bank_replay', action='store_false',
                        help='without the takes\' recorded sound-bank transfers (record_drive_replay_guided.py '
                        '--bank: each area load\'s 001FB370 status and acknowledgement answers, served as the drive '
                        'replay\'s "B" lines); by default a take that has them takes them, so its area loads pass '
                        'the original\'s frames (IOP_STREAM.md "The sound-bank transfer\'s recorded answers")')
    parser.add_argument('--bank-replay', dest='bank_replay', action='store_true', default=True,
                        help='(the default) the recorded sound-bank transfers')
    parser.add_argument('--gs-dump', metavar='TAKE:ROW[,TAKE:ROW...]',
                        help='write the Original profile\'s exact GS field of these rows (a take prefix and its '
                        'trace row; EM_GS_DUMP_AT, comparison only) into build/gspics/<name>/port/f<chain frame>'
                        '.gsfield; the run draws every frame and quits after the last one '
                        '(tools/compare_gs_frame.py, DRAW_LIST_AUDIT.md section 4); an item c<n> dumps the frame of '
                        'engine counter n as c<n> (a status screen\'s frames, which have no trace row)')
    parser.add_argument('--snd-dump', metavar='TAKE:R0-R1[,TAKE:R0-R1...]',
                        help='write the EE sound state and the RPC 0x64 exchanges of these trace-row ranges (a take '
                        'prefix and its rows; EM_SOUND_DUMP keyed by the recording\'s counter, comparison only; it '
                        'needs the drive replay\'s EM_START_AT_COUNTER0) into build/sndpics/<name>/port/sound.jsonl; '
                        'the run quits after the last one (tools/compare_sound_ticks.py, docs/SOUND_SECOND_HALF.md)')
    parser.add_argument('--iop-align', action='store_true',
                        help='with --snd-dump: move the IOP driver\'s tick grid, in each window, to where the '
                        'original\'s capture measured it (EM_IOP_TICK_ALIGN from tools/iop_tick_align.py and the '
                        'windows\' capture_sound_original.py --iop-ticks captures; comparison only)')
    args = parser.parse_args(argv)
    if args.list or not args.chain:
        for n, (card, route, takes) in CHAINS.items():
            print(f'{n}: EM_START_AT={card} {route}: {" -> ".join(takes)}')
        return 0
    card, route, takes = CHAINS[args.chain]
    if args.until:
        cut = [i for i, t in enumerate(takes) if t.startswith(args.until)]
        if not cut:
            sys.exit(f'guided_chain: no take {args.until!r} in {args.chain}')
        takes = takes[:cut[0] + 1]
    if not mrb.BIN.exists():
        sys.exit(f'{mrb.BIN} is missing (make all)')
    branch = None
    if args.branch:
        heavy = refs.DECOMP / 'build/fork_refs/heavy' / args.branch     # tools/heavy_capture.py's capture
        job = json.loads((heavy / 'capture.json').read_text())['spec']
        if takes[-1] != job['take']:
            sys.exit(f'guided_chain: --branch {args.branch} replaces {job["take"]}: give --until {job["take"]}')
        branch = heavy / 'trace.json'
        args.name = args.name or f'heavy_{args.branch}'
        args.kinds = args.kinds or ','.join(filter(None, [KINDS.get(args.chain), job['kinds']]))
        if job.get('span'):
            args.set.append(f"EM_START_AT_TRACE_SPAN={job['span'][0]:x}:{job['span'][1]:x}")
    name = args.name or args.chain
    out = OUT / name
    out.mkdir(parents=True, exist_ok=True)
    rows, inputs, starts = load(route, takes, branch)
    steer = None
    if args.steer == '*':
        steer = True
    elif args.steer:
        k = [i for i, t in enumerate(takes) if t.startswith(args.steer)]
        if not k:
            sys.exit(f'guided_chain: no take {args.steer!r} in the chain')
        steer = starts[k[0] + 1] if k[0] + 1 < len(starts) else True
    files = write_inputs(out, rows, inputs, starts)
    if branch is not None:
        # after the branch the port draws its own rand() (no feed): its stream is compared, not given
        cut = starts[-1] + job['at']
        files[1].write_text(''.join(f'{r["f"]} {r["rand"]}\n' for r in rows if r['f'] <= cut))
        (out / 'branch.json').write_text(json.dumps(dict(job=args.branch, take=takes[-1], start=starts[-1], cut=cut)) + '\n')
        print(f'branch {args.branch}: chain frame {cut} on ({takes[-1]} row {cut - starts[-1]}); no rand feed after it',
              flush=True)
        # the job's constructed writes (the capture job's 'arm' steps, capture.json's `writes`, each before the
        # take's row `row`), as FINB_POKES keyed on the chain frame: the port writes the field at the frame end
        # before script frame n (a developer-only patch of the port's main loop; run the poke build)
        writes = json.loads((heavy / 'capture.json').read_text()).get('writes') or []
        if writes:
            pokes = ','.join(f"t{starts[-1] + w['row'] + args.poke_shift}:{w['field']}:{w['value']}" for w in writes)
            args.set.append(f'FINB_POKES={pokes}')
            print(f'branch {args.branch}: {len(writes)} constructed write(s): FINB_POKES={pokes}', flush=True)
    print(f'{args.chain}: card {card}, {" -> ".join(takes)}: {len(rows)} frames; load anchors '
          f'{files[5]}', flush=True)
    if not args.compare_only:
        timeout = float(os.environ.get('EM_GUIDED_CHAIN_TIMEOUT', '1800'))
        source = json.loads((refs.capture(route) / takes[0] / 'trace.json').read_text()).get('source_state')
        # a recorded absolute path names the decomp's location when it was recorded
        source_ram = refs.recorded_path(source).parent / 'eeMemory.bin' if source else None
        if source_ram and not source_ram.exists():
            # A guided take's folder keeps its end state but no RAM image; a route tree that recorded the
            # source take holds it as that take's end snapshot (its snapshot.json derived_from names the same
            # end state). Without the image the status background came from the ELF's .data and a rand() word
            # left the recording inside the status page (a chain started from a card whose source take lies in
            # another route tree).
            src = refs.recorded_path(source)
            for snap in sorted(refs.capture(Path(route).parent).glob(f'route_*/{src.parent.name}/snapshot.json')):
                try:
                    derived = json.loads(snap.read_text()).get('derived_from', '')
                except ValueError:
                    continue
                if derived.endswith(f'{src.parent.name}/{src.name}') and (snap.parent / 'eeMemory.bin').exists():
                    source_ram = snap.parent / 'eeMemory.bin'
                    break
        more = []
        for take in RESTORE_AT_TAKES.get(args.chain, ()):
            if take in takes:
                k = takes.index(take)
                state = json.loads((refs.capture(take_route(route, take)) / take / 'trace.json').read_text())
                more.append((Path(state['source_state']).parent / 'eeMemory.bin', starts[k]))
        extra = list(args.set)
        if args.gs_dump:
            frames, counters = [], []
            for item in args.gs_dump.split(','):
                if item[:1] == 'c' and item[1:].isdigit():
                    counters.append(item)   # an engine counter (EM_GS_DUMP_AT's c<n>: the dump c<n>)
                    continue
                prefix, _, row = item.partition(':')
                k = [i for i, t in enumerate(takes) if t.startswith(prefix)]
                if not k or not row.isdigit():
                    sys.exit(f'guided_chain: --gs-dump {item!r}: want TAKE:ROW with a take of the chain')
                frames.append(starts[k[0]] + int(row))
            dump_dir = ROOT / 'build/gspics' / name / 'port'
            dump_dir.mkdir(parents=True, exist_ok=True)
            extra += [f'EM_GS_DUMP_AT={",".join([*map(str, sorted(frames)), *counters])}', f'EM_GS_DUMP_DIR={dump_dir}']
            if source_ram and source_ram.exists() and not any(x.startswith('EM_START_AT_FIELD=') for x in args.set):
                # the field's half line follows D_00810E88: the recording's relation to the frame index
                # D_00810E80 at a loop top (EM_START_AT_FIELD; the card's source state holds both)
                ram = source_ram.read_bytes()
                extra.append(f'EM_START_AT_FIELD={(ram[0x810E80] ^ ram[0x810E88]) & 1}')
            (dump_dir / 'points.json').write_text(json.dumps(
                {f'{takes[[i for i, t in enumerate(takes) if t.startswith(it.partition(":")[0])][0]]}:'
                 f'{it.partition(":")[2]}': f'f{f}' for it, f in zip([i for i in args.gs_dump.split(',')
                                                                       if i not in counters], frames)}, indent=1) + '\n')
        if args.snd_dump:
            ranges = []
            for item in args.snd_dump.split(','):
                prefix, _, span = item.partition(':')
                k = [i for i, t in enumerate(takes) if t.startswith(prefix)]
                lo, _, hi = span.partition('-')
                if not k or not lo.isdigit() or not (hi or lo).isdigit():
                    sys.exit(f'guided_chain: --snd-dump {item!r}: want TAKE:R0-R1 with a take of the chain')
                ranges.append((rows[starts[k[0]] + int(lo)]['counter'], rows[starts[k[0]] + int(hi or lo)]['counter']))
            if not args.drive_replay:
                sys.exit('guided_chain: --snd-dump keys on EM_START_AT_COUNTER0 (the drive replay)')
            dump_dir = ROOT / 'build/sndpics' / name / 'port'
            dump_dir.mkdir(parents=True, exist_ok=True)
            extra += [f'EM_SOUND_DUMP={dump_dir / "sound.jsonl"}',
                      f'EM_SOUND_DUMP_AT={",".join(f"{a}-{b}" for a, b in sorted(ranges))}']
            if args.iop_align:
                import iop_tick_align
                windows = []
                for item in args.snd_dump.split(','):
                    prefix, _, span = item.partition(':')
                    lo, _, hi = span.partition('-')
                    windows.append(([t for t in takes if t.startswith(prefix)][0], int(lo), int(hi or lo)))
                value, missing = iop_tick_align.for_windows(windows)
                if missing:
                    print(f'iop align: no --iop-ticks capture for {", ".join(missing)}', flush=True)
                if value:
                    extra.append(f'EM_IOP_TICK_ALIGN={value}')
                    print(f'iop align: EM_IOP_TICK_ALIGN={value}', flush=True)
        if args.drive_replay:
            import drive_replay
            info = drive_replay.guided_table(takes, out / 'drive_replay.txt', loader=args.loader_replay,
                                             bank=args.bank_replay)
            gaps = f'; {len(info["missing"])} with no table take the drive model ({", ".join(info["missing"][:4])}' \
        f'{", ..." if len(info["missing"]) > 4 else ""})' if info['missing'] else ''
            print(f'drive replay: {info["entries"]} recorded reads from {len(info["takes"])} of {len(takes)} '
                  f'takes{gaps}', flush=True)
            if args.loader_replay:
                print(f'loader replay: {info["loader_entries"]} recorded loader reads; '
                      f'{len(info["loader_missing"])} takes without them', flush=True)
            if args.bank_replay:
                print(f'bank replay: {info["bank_entries"]} recorded sound-bank loads; '
                      f'{len(info["bank_missing"])} takes without them', flush=True)
            if info['entries']:
                extra += [f'EM_PS2_DRIVE_REPLAY={info["table"]}', f'EM_START_AT_COUNTER0={rows[0]["counter"]}']
        seconds, faults, trace, log_path = run(name, card, rows, files, timeout,
                                               args.kinds or KINDS.get(args.chain), extra, steer, source_ram,
                                               args.chain in RESTORE_AT_START, args.chain in SCENE_WAIT_AT_START, more,
                                               bank=not args.any_bank)
        print(f'run: {seconds:.0f} s, {log_path.relative_to(ROOT)}')
        for f in faults[:3]:
            print(f'  stopped: {f[:240]}')
    trace = out / 'trace.jsonl'
    report, reached = compare(rows, takes, trace, set(files[5]))
    if reached >= 0:
        r = rows[min(reached, len(rows) - 1)]
        report.insert(0, f'the port\'s script reached chain frame {reached} of {len(rows) - 1} '
                         f'({takes[r["take"]]} row {r["local"]})')
    (out / 'report.txt').write_text('\n'.join(report) + '\n')
    print('\n'.join(report))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
