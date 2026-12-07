#!/usr/bin/env python3
"""Origin: <port>/tools/record_rand_replay.py @ 6f123884
Status: reference
Technique: RAND REPLAY anchors. The game has one rand() and one state word, so the ORDER of
calls decides every random value; a port whose loads are shorter (or whose own driver walked
a stretch) reaches a point with the stream at another position. A beat is re-driven on the
emulator with an inline log probe on rand()'s return (caller's return address + result), the
state word is stepped forward from the first row with the LCG, and the state just before a
named anchor call (here: the draw every area entry makes) is written as "<key> <state hex>".
The port's test harness sets its state word to that value at the same anchor, so everything
after it draws the recording's values.
Adapt: find rand() (usually the SDK's, an LCG: verify by stepping the state against the logged
results, as the assert here does), pick an anchor call that every run makes at a known point
(an area entry, a scene start), and record the state before it. A beat with teleports cannot
be re-driven.
Paths: in the source port this file lived in <port>/tools/. Here the checkouts come from the
environment: PORT_DIR (the port, default: the current directory) and DECOMP_DIR (the decomp,
default: <PORT_DIR>/../decomp). Emulator drivers (pcsx2_session, route_capture,
record_original_play, record_guided_run) are this library's tools/emulator; the other port
modules it imports are not part of the library (README.md lists them).
Addresses, take / beat names and env switches (EM_*) below are Extermination examples.

Record the comparison-only rand() replay table on the PCSX2 fork.

The first level's level-smoke phases are navigated by the port's own
driver, not replayed from the route's pads, so the rand() stream reaches
the AREA01 arrival at another position than the recording's (every
caller after that draws other values: the AREA00 creatures' choices first;
LEVEL3_BINDING.md iteration 19). The AREA01 / AREA00 phases replay the
recording's pads, so one anchor at the AREA01 area entry puts the
recording's stream in place for everything that follows.

For each requested beat (default: route 15, the AREA11 exit and the AREA01
arrival) this re-drives the beat on the fork from its source state with its
recorded inputs (the decomp's tools/route_capture.py, hidden, under the run
lock), logs every return of 00122BB8 (an inline log probe on its return:
the caller's return address and the result, the new state's low 31 bits)
and steps the state word *(D_0024295C) + 0x58 forward from the row-0
sample. The area entry is the beat's draw from 0x1AE040 state 0's
001FAE70(1) (return address 0x1FAF28) that follows the area change; its
state before the call is recorded as "entry<area>".

Output (one NEW folder; data derived from the user's disc, never committed):
  <out>/table.txt      lines "<key> <state hex>" (entry01: the first entry
                       into AREA01; entry01.2: the revisit's)
  <out>/receipt.json   per beat: rows, draws, the entry's draw index and the
                       replay's row differences
The AREA00 harness passes the table as EM_RAND_REPLAY (comparison only;
em_level_smoke_test.c rand_replay_anchor).

Usage (native arm64 macOS; the decomp's .venv supplies zstandard):
  <decomp>/.venv/bin/python tools/record_rand_replay.py --out build/rand_replay/<new>
"""
import argparse
import json
import os
import struct
import sys
import time
from pathlib import Path

DECOMP = Path(os.environ.get('DECOMP_DIR', Path.cwd().parent / 'decomp'))      # the decomp checkout
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))                 # tools/emulator

A, C, M = 1103515245, 12345, 0xFFFFFFFF      # the SDK rand()'s LCG (the classic ANSI C constants)
# Extermination examples: rand()'s return site, the area-entry draw's return address, the state block
RAND_RETURN = 0x122BE0       # 00122BB8's return (the result is in v0 there)
ENTRY_RA = 0x1FAF28          # 001FAE70's draw from 0x1AE040 state 0 (the area entry)
STATE_BLOCK = 0x24295C       # D_0024295C; the state word is at +0x58
# beat -> (route set path, the entered area, the table key). The key counts the run's entries
# into that area ("entry01.2" = the second entry into area 1).
# Extermination example: three of the source's thirteen beats are kept to show the shape; the
# rest of the table (one line per area-changing beat of the recorded route) was removed.
BEATS = {'15_level_exit': ('route/15_level_exit', 1, 'entry01'),
         'a00_10_progression_exit': ('route_a00/a00_10_progression_exit', 1, 'entry01.2'),
         'a02_00_duct': ('route_a02/a02_00_duct', 2, 'entry02.2')}
# A recording branch replays the anchors from one beat on: the same keys on fork_refs/<branch>/s87.
BED_KEYS = ('a02_00_duct',)


def record(beat, path, area, key, out, branch=None):
    import pcsx2_session
    import route_capture as rc
    root = DECOMP / 'build/fork_refs' / (f'{branch}/s87' if branch else 's87')
    t = json.loads((root / path / 'trace.json').read_text())
    pcsx2_session.FORK_MTVU = False
    rc.use_fork('phase', True)
    by_f = {}
    for x in t['inputs']:
        by_f.setdefault(x['f'], []).append(x)
    assert not t.get('teleports'), (beat, 'a beat with teleports cannot be re-driven')
    diffs, states = [], []
    with rc.open_session(Path(t['source_state']), log_dir=out / 'logs' / beat) as s:
        if t['lead_in_frames'] > 0:         # negative: the bed branch's a02_00 (row 0 is the state)
            s.step(t['lead_in_frames'])
        r = rc.Route(s)
        r.pad_fix = rc.v263_pad_corrections(t['beat'])
        r.begin()
        rc.next_long_frames(r)
        rc.use_a00_sampler(r) if beat.startswith('a00') else rc.use_a01_sampler(r)
        block = s.u32(STATE_BLOCK)
        s._client.call('probe_add', pc=RAND_RETURN, action='log', path='rand_calls.bin', label='rand_ret')

        def sample(f):
            states.append(s.u32(block + 0x58))
            row, want = r.rows[-1], t['rows'][f]
            d = sorted(k for k in set(row) & set(want)
                       if k not in {'counter', 'f', 'fi', 'fld', 'vs', 'vsync'} and row[k] != want[k])
            if d:
                diffs.append((f, d))
        sample(0)
        for f in range(t['frames']):
            for x in by_f.get(f, []):
                r.set_pad(x['buttons'], x['lx'], x['ly'])
            r.step(1)
            sample(f + 1)
        s._client.call('probe_remove', all=True)
        calls = (s.root / 'rand_calls.bin').read_bytes()      # ForkSession.root: the client's write root
    records = [struct.unpack_from('<IIIIQIIIIIIIIII', calls, k) for k in range(0, len(calls), 64)]
    state, entry = states[0], None
    for n, rec in enumerate(records):
        after = (state * A + C) & M
        assert after & 0x7FFFFFFF == rec[12], (beat, 'the logged result is not the next state', n)
        if rec[6] == ENTRY_RA and entry is None and n > 0:
            entry = (n, state)
        state = after
    assert entry is not None, (beat, 'no area-entry 001FAE70 draw in the beat')
    return {'beat': beat, 'rows': t['frames'], 'draws': len(records), 'entry_draw': entry[0],
            'key': key, 'area': area, 'state': f'{entry[1]:08x}', 'row_differences': len(diffs),
            'first_differences': diffs[:5]}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--out', type=Path, required=True, help='a new folder')
    ap.add_argument('--branch', help='a recording branch under fork_refs, with BED_KEYS as the default beats')
    ap.add_argument('beats', nargs='*')
    args = ap.parse_args()
    args.beats = args.beats or list(BED_KEYS if args.branch else BEATS)
    out = args.out.absolute()
    if out.exists():
        raise SystemExit(f'{out} exists: record into a new folder')
    out.mkdir(parents=True)
    started, receipt = time.monotonic(), []
    for beat in args.beats:
        path, area, key = BEATS[beat]
        receipt.append(record(beat, path, area, key, out, args.branch))
        print(json.dumps(receipt[-1]), flush=True)
    (out / 'table.txt').write_text(''.join(f"{r['key']} {r['state']}\n" for r in receipt))
    (out / 'receipt.json').write_text(json.dumps({'beats': receipt, 'seconds': round(time.monotonic() - started, 1)},
                                                 indent=1) + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
