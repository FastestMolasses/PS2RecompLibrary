#!/usr/bin/env python3
"""guided_take_probe.py - replay a kept take hidden in the fork (exactly as
`record_guided_run.py verify` does, from its own start state, pad and card events) for
N vsyncs, with log probes on given PCs and an optional per-tick (or per-PC) table, and
copy the outputs (calls.bin, x.tbl, x.tbl.json) to <out_dir>.

Origin: <decomp>/tools/guided_take_probe.py @ 61be81f3
Status: needs-config (no game constants inside; everything comes from record_guided_run's
        config and the take's own files; untested on a second game)
Fork:   the fork is reached only through record_guided_run.py / pcsx2_session.py, which were
        adapted to the general fork's client 23474dc19 (version 0.8.0: the replay launches under the
        take's timing model; outputs are moved from the client's write root); not run against an emulator
Adapt:  nothing here; the PCs and table spans are command-line arguments.  The body was
        moved into main() so the module imports without running.

This is the "tabulate every input the original reads" step of a port divergence hunt:
the original's per-tick values to compare with the port's.  The origin project found the
cause of a late-game row difference with it (which caller wrote a value, at which tick).

Usage (project root; takes the run lock):
  python tools/emulator/guided_take_probe.py <take> <vsyncs> build/<task>/probe \\
      --pcs 0x122bb8[,...] [--table 0x28A750:96:slots,...] [--trigger tick|vsync|<pc hex>]
(the addresses above are Extermination examples: a function entry and its task-slot table)
Outputs are disc-derived: keep them under ignored build/<task>/, never commit them."""
import argparse
import json
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import record_guided_run as rgr  # noqa: E402
rop = rgr.rop


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('take')
    ap.add_argument('vsyncs', type=int)
    ap.add_argument('out')
    ap.add_argument('--pcs', default='', help='comma list of hex PCs: a log probe on each (calls.bin)')
    ap.add_argument('--table', default='', help='comma list of addr:len:name spans (x.tbl)')
    ap.add_argument('--trigger', default='tick', help="the table's trigger: tick, vsync or a hex PC")
    a = ap.parse_args()
    take = rgr.take_dir(a.take)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    start = json.loads((take / 'start.json').read_text())
    rows = rop.records(take)
    card = take / 'card_start.ps2'
    scratch = out / 'session'
    scratch.mkdir(exist_ok=True)
    with rgr.GuidedSession(Path(start['state_abs']), scratch, card if card.exists() else None, 'replay',
                           blocks=rgr.blocks_of(start),
                           probe_blocks=rgr.session.probe_blocks_for(start)) as s:   # the take's timing model
        c = s._client
        got0 = s.start_machine
        assert got0['hashes'] == start['hashes'], 'start machine differs'
        c.call('input_timeline', entries=rgr.timeline(rows, start['vsync'], rgr.SHIFT), index='vsync', mode='replace')
        rop.schedule_card_events(c, take, s.server_version)
        if a.pcs:
            r = c.call('probe_add', pcs=[int(x, 16) for x in a.pcs.split(',')], action='log', path='calls.bin')
            print('probe', {k: r.get(k) for k in ('ids', 'warning', 'delay_slot_pcs')})
        if a.table:
            spans = []
            for item in a.table.split(','):
                addr, ln, name = item.split(':')
                spans.append(dict(name=name, src='ee', addr=addr, len=int(ln)))
            trig = a.trigger
            r = c.call('table_add', name='x', path='x.tbl',
                       trigger=trig if trig in ('tick', 'vsync') else {'pc': int(trig, 16)}, spans=spans)
            print('table', r.get('warning'))
        t0 = time.time()
        c.call('run', timeout=86400 + 60, until={'vsyncs': a.vsyncs}, timeout_s=86400)
        print('ran', round(time.time() - t0, 1), 's')
        if a.pcs:
            c.call('probe_remove', all=True)
        if a.table:
            c.call('table_remove', name='x')
        rop.disarm(c, s.root, scratch, 'p_')
        for name in ('calls.bin', 'x.tbl', 'x.tbl.json'):
            if (s.root / name).exists():
                shutil.copyfile(s.root / name, out / name)
    print('done', out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
