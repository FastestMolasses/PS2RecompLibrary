#!/usr/bin/env python3
"""Origin: <port>/tools/take_clock.py @ aaa50ba1
Status: reference
Technique: BACK-FILL A COLUMN BY REPLAY. A take recorded before the recorder sampled some
value (here the game's world clock, which enemy timers read) is replayed exactly on the
emulator with one more per-tick watch table, giving "counter clock" per tick. Because a take
replays bit-exactly from its start state and pad timeline, any per-tick value can be added
to an old recording this way without playing it again.
Adapt: the span list (which addresses to sample per tick). Use this pattern whenever a
comparison needs a column the takes do not have.
Paths: in the source port this file lived in <port>/tools/. Here the checkouts come from the
environment: PORT_DIR (the port, default: the current directory) and DECOMP_DIR (the decomp,
default: <PORT_DIR>/../decomp). Emulator drivers (pcsx2_session, route_capture,
record_original_play, record_guided_run) are this library's tools/emulator; the other port
modules it imports are not part of the library (README.md lists them).
Addresses, take / beat names and env switches (EM_*) below are Extermination examples.

The world clock of a recorded take, for tools/watch_takes.py.

A take played since the clock column holds it; this is for an older take. Its take.rec
holds rand()'s state per tick but not the world clock 0x70003B68, which the bugs' timers
read. A replay of the take on the original, hidden, reads it per tick (the
decomp's record_original_play.py rows do not hold it). A cutscene that ends a tick
early in the port leaves the clock one behind for good, so the playback follows it as
it follows rand().

Usage (native arm64 macOS; the fork app runs x86_64 under Rosetta, hidden, through the
run lock; use the decomp's .venv python; about a third of the take's length):

  <decomp>/.venv/bin/python tools/take_clock.py run1

Output: build/takes/<take>/clock.txt, "counter clock" per tick, derived from the disc:
never committed.
"""
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(os.environ.get('PORT_DIR', Path.cwd())).resolve()      # the port checkout (reference copy)
DECOMP = Path(os.environ.get('DECOMP_DIR', ROOT.parent / 'decomp'))      # the decomp checkout
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))     # tools/emulator
import record_original_play as play  # noqa: E402

import numpy as np  # noqa: E402

# Extermination example: the main-loop counter and the world clock (both in the scratchpad)
SPANS = [dict(name='counter', src='ee', addr='0x70003B64', len=4), dict(name='clock', src='ee', addr='0x70003B68', len=4)]


def main():
    name = sys.argv[1]
    take = play.OUT / name
    start, end = (json.loads((take / f).read_text()) for f in ('start.json', 'end.json'))
    out = ROOT / 'build/takes' / name
    out.mkdir(parents=True, exist_ok=True)
    rows = play.records(take)
    with play.open_session() as s:   # the project's run lock and keep root
        cfg = play.replay_config_for(start)   # the take's block mode and probe-block shape (fork 0.8.0)
        play.use_card(s, take, cfg)
        inst = s.launch('clock', cfg)
        c = inst.client()
        c.wait_vm(120)
        c.call('halt')
        c.call('set_tick_pc', pc=play.session.LOOP_TOP)
        c.call('table_add', name='clock', path='clock.tbl', trigger='tick', spans=SPANS)
        c.call('input_timeline', **play.timeline_args(take))   # every pad slot the take used
        c.call('run', timeout=86400 + 60, until={'vsyncs': end['vsync'] - start['vsync']}, timeout_s=86400)
        c.call('table_remove', name='clock')
        root = play.instance_root(inst)       # the client's Instance.root (the keep root since fork 0.7.0)
        play.collect(root, 'clock.tbl', out / 'clock.tbl')            # moved: no second copy stays in the keep root
        play.collect(root, 'clock.tbl.json', out / 'clock.tbl.json')
    table = play.Table(out / 'clock.tbl').numpy()
    counter = np.frombuffer(table['counter'].tobytes(), '<u4')
    clock = np.frombuffer(table['clock'].tobytes(), '<u4')
    (out / 'clock.txt').write_text(''.join(f'{a} {b}\n' for a, b in zip(counter.tolist(), clock.tolist())))
    print(f'{name}: {len(counter)} ticks, build/takes/{name}/clock.txt')


if __name__ == '__main__':
    sys.exit(main())
