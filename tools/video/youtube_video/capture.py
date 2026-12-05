"""Origin: <decomp>/tools/youtube_video/capture.py @ 61be81f3
Status: needs-config
Adapt: [tool.youtube_video] out_dir / takes_dir and [tool.youtube_video.addr] (counter, draw_ctx,
vitals) plus draw_slot_bytes / draw_env1_offset: where YOUR game keeps the draw environments
its frame lists are built with, and the few "vitals" floats the captions want per tick. Needs
this library's tools/emulator (record_guided_run, record_original_play, guided_run_reference/timeline)
and the fork's `pcsx2dbg` client. Untested on a second game. Adapted to the general fork's client
23474dc19 (version 0.8.0: the replay launches under the take's timing model, and its outputs are
moved out of the client's write root); not run against an emulator.
Docs: `docs/FULL_RUN_PLAN.md 8.9` and the take names (gNN_...) below are the source project's;
the distilled version is knowledge/emulator/video_compare.md in this library.

capture.py - one window of a kept guided take, captured exactly from the fork:
every displayed GS field (one per vsync) and the emulated-time SPU2 audio.

    .venv/bin/python tools/youtube_video/capture.py g09_storage_boss --from 13300 --to 20620

How (docs/FULL_RUN_PLAN.md 8.9):
  * The take's own pad (input.log as an input_timeline, as `record_guided_run.py show`
    and `replay` play it) from its start.json state, in its own block mode and on a
    scratch copy of its start card, hidden and uncapped, software renderer 13 (only
    it keeps the rendered pixels in GS memory, so the displayed field is exact).
  * At take vsync FROM: the frame store (`capture_start`, fields on, hash-only of
    gs_priv, no state keyframes: identical to a capture-free run, the fork's
    DETERMINISM.md), the audio tap (48 kHz s16, with a per-vsync marks file) and a
    loop-top watch table `draw` (the frame lists' two draw environments, for the
    half line each field was drawn on, and the player's health / infection).
  * At take vsync TO everything stops; the run then goes on to the take's last vsync
    and the machine (region hashes + EE cycle) is compared with end.json: an equal
    end proves the captured stretch is the kept take's, exactly.
  * The replay's own input log and rows / movie tables (armed from the first tick, as
    every replay is) are kept beside the capture and checked against the take's, so a
    capture whose end machine differs can still be proved the kept play (g75..g80:
    under renderer 13 the AREA21 transition reorders a buffer list in EE RAM and moves
    IOP timestamps, nothing shown; FULL_RUN_PLAN 54.3): every pad record equal; every
    game field of the rows (pad, position, area, rand, clock, the task slot, ...) equal
    on every tick (the EE cycle a tick stop lands on is emulator timing, reported apart:
    it moves by up to ~1,400 cycles there); and the locations, movies and scenes worked out from the replay's rows land on
    the take's timeline.json ticks (a boss phase ends with its scene). `verified_by`
    in capture.json says which proof held.

The kept take is only read. Output: build/youtube_video/capture/<take>_<from>_<to>/
(store/, audio.wav + .marks, draw.tbl + .json, capture.json). Everything there is
derived from the user's disc: build/ is ignored, never committed.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))               # tools/video: videocfg
import videocfg  # noqa: E402
videocfg.add_emulator_tools()                      # tools/emulator: record_guided_run, record_original_play
os.environ.setdefault('GUIDED_REPLAY_RENDERER', '13')      # read by GuidedSession.take_renderer (replay mode)
import record_guided_run as rgr  # noqa: E402
import record_original_play as rop  # noqa: E402

_CFG = videocfg.tool('youtube_video')
ROOT = videocfg.root()
OUT = videocfg.tool_path('youtube_video', 'out_dir', 'build/youtube_video') / 'capture'
TAKES = videocfg.takes_dir()                       # the kept chain (chain.json): the recorder's own folder
# The frame lists' draw environments (video_compare/ps2_fork.py: DRAW_CTX, SLOT_BYTES, ENV_OFFS).
# Extermination example: *0x00275674 + slot * 0x190 + 0x40 holds context 1's (FRAME_1, XYOFFSET_1)
# A+D pairs; 0x008104D0 is the player's +0x220 health, +0x228 infection (three floats are sampled).
# Override in [tool.youtube_video.addr] (counter and draw_ctx fall back to [tool.video_compare.addr]).
_VC = videocfg.addr('video_compare', {'counter': 0x70003B64, 'draw_ctx': 0x00275674})
ADDR = videocfg.addr('youtube_video', {'counter': _VC['counter'], 'draw_ctx': _VC['draw_ctx'],
                                       'vitals': 0x008104D0})
DRAW_CTX = ADDR['draw_ctx']
SLOT_BYTES = int(_CFG.get('draw_slot_bytes', 0x190))
ENV1 = int(_CFG.get('draw_env1_offset', 0x40))
VITALS = ADDR['vitals']


def draw_spans(base: int) -> list:
    return [dict(name='counter', src='ee', addr=f"{ADDR['counter']:#010x}", len=4),
            dict(name='ctx', src='ee', addr=f'{DRAW_CTX:#010x}', len=4),
            dict(name='env0', src='ee', addr=f'{base + ENV1:#010x}', len=0x30),
            dict(name='env1', src='ee', addr=f'{base + SLOT_BYTES + ENV1:#010x}', len=0x30),
            dict(name='vitals', src='ee', addr=f'{VITALS:#010x}', len=12)]


def capture(take_name: str, v0: int, v1: int, renderer: int, tail: int = 3) -> Path:
    videocfg.require('youtube_video capture')
    os.environ['GUIDED_REPLAY_RENDERER'] = str(renderer)
    t = rgr.take_dir(take_name)
    start, end = (json.loads((t / f).read_text()) for f in ('start.json', 'end.json'))
    n = end['vsync'] - start['vsync']
    if not 0 <= v0 < v1 <= n:
        sys.exit(f'{take_name}: window {v0}..{v1} outside the take (0..{n})')
    out = OUT / f'{take_name}_{v0}_{v1}'
    if out.exists():
        sys.exit(f'{out} exists: remove it (absolute path) or pick another window')
    out.mkdir(parents=True)
    session_dir = out / 'session'
    session_dir.mkdir()
    card = t / 'card_start.ps2'
    rep = dict(take=take_name, window=[v0, v1], take_vsyncs=n, renderer=renderer, blocks=rgr.blocks_of(start))
    t0 = time.monotonic()
    rep['timing'] = start.get('timing')        # the take's timing model (None: recorded before fork 0.8.0)
    with rgr.GuidedSession(Path(start['state_abs']), session_dir, card if card.exists() else None, 'replay',
                           blocks=rgr.blocks_of(start),
                           probe_blocks=rgr.session.probe_blocks_for(start)) as s:   # replay under the take's model
        c = s._client
        got0 = s.start_machine
        if not rgr._same_machine(got0, start):
            sys.exit(f'{take_name}: the session is not on the take\'s start machine')
        base = got0['vsync']
        entries = rgr.timeline(rop.records(t), start['vsync'])
        nxt = next_take(take_name) if v1 == n and tail else None
        if nxt:
            # the tail plays the next take's first pad entries at their chain vsyncs (its vsync 0 = this take's n)
            ns = json.loads((rgr.take_dir(nxt) / 'start.json').read_text())
            head = [[e[0] + n, *e[1:]] for e in rgr.timeline(rop.records(rgr.take_dir(nxt)), ns['vsync']) if e[0] <= tail]
            entries = [e for e in entries if e[0] < n] + head
            rep['tail_pad_from'] = dict(take=nxt, entries=len(head))
        c.call('input_timeline', entries=entries, index='vsync', mode='replace')
        events = rop.card_events(t)
        for e in events:
            c.call('card_reseat', **dict(e, at_vsync=e['at_vsync'] - start['vsync'] + base))
        rep['card_reseats'] = len(events)
        if v0:
            c.call('run', timeout=86400 + 60, until={'vsyncs': v0}, timeout_s=86400)
        ctx = struct.unpack('<I', s.read(DRAW_CTX, 4))[0]
        rep['draw_ctx'] = hex(ctx)
        c.call('table_add', name='draw', path='draw.tbl', trigger='tick', spans=draw_spans(ctx))
        rep['audio_start'] = c.call('audio_tap', action='start', path='audio.wav')
        rep['capture_start'] = c.call('capture_start', dir='store', fields=True, contents=False, state_every=0,
                                      keyframe_every=600, regions=['gs_priv'])
        t1 = time.monotonic()
        c.call('run', timeout=86400 + 60, until={'vsyncs': v1 - v0}, timeout_s=86400)
        if v1 < n:
            rep['capture_stop'] = c.call('capture_stop')
            c.call('table_remove', name='draw')
            rep['audio_stop'] = c.call('audio_tap', action='stop')
            rep['capture_seconds'] = round(time.monotonic() - t1, 1)
            c.call('run', timeout=86400 + 60, until={'vsyncs': n - v1}, timeout_s=86400)
        got = rop.machine(c)
        rop.disarm(c, s.root, out, 'replay_')          # the replay's input log, rows and movie tables
        rep['end_machine_exact'] = rgr._same_machine(got, end)
        rep['end'] = got
        if v1 == n:
            # The tail. A capture from a take's vsync 0 (its start state just loaded) shows a black field 1, and
            # the tap's sample 0 is the vsync after it starts: so the chain's first vsync after a take boundary
            # has no true picture or sound in the next take's capture. Fields, sound and the draw table run on
            # TAIL vsyncs past this take's end, with the next take's first pad entries at their chain vsyncs;
            # field n + 1 then stands in for the next take's field 1, and fields.py `join` checks that field
            # n + 2 and its sound equal the next take's field 2 (FULL_RUN_PLAN 8.9).
            if tail:
                c.call('run', timeout=600, until={'vsyncs': tail}, timeout_s=540)
            rep['capture_stop'] = c.call('capture_stop')
            c.call('table_remove', name='draw')
            rep['audio_stop'] = c.call('audio_tap', action='stop')
            rep['capture_seconds'] = round(time.monotonic() - t1, 1)
            rep['tail_vsyncs'] = tail
        # moved, not copied: s.root is the instance's write root under the keep root (fork 0.7.0+), which no
        # tool empties, so a copy would hold the tap, the table and the store twice on disk for good
        for name in ('audio.wav', 'audio.wav.marks', 'draw.tbl', 'draw.tbl.json'):
            shutil.move(str(s.root / name), str(out / name))
        shutil.move(str(s.root / 'store'), str(out / 'store'))
    rep['seconds'] = round(time.monotonic() - t0, 1)
    rep['play'] = check_play(t, out)
    rep['verified_by'] = ('end machine' if rep['end_machine_exact'] else
                          'input log + rows + scenes' if rep['play']['same_play'] else None)
    (out / 'capture.json').write_text(json.dumps(rep, indent=1, default=str) + '\n')
    print(f'{take_name} {v0}..{v1}: {"EXACT" if rep["end_machine_exact"] else "END DIFFERS"}; '
          f'play {"SAME" if rep["play"]["same_play"] else "DIFFERS"} {json.dumps(rep["play"]["summary"])} '
          f'(capture {rep["capture_seconds"]} s, all {rep["seconds"]} s) -> {out}', flush=True)
    return out


def next_take(name: str) -> str | None:
    names = [x['name'] for x in json.loads((TAKES / 'chain.json').read_text())['takes']]
    i = names.index(name)
    return names[i + 1] if i + 1 < len(names) else None


def _records(path: Path) -> list:
    data = path.read_bytes()
    return [struct.unpack_from('<IIH4B', data, i) for i in range(0, len(data) - 31, 32)]


def check_play(take: Path, out: Path) -> dict:
    """The replay's play against the kept take's: pad records, every game field of the rows on every tick, and the
    take-table events (locations, movies, scenes) worked out from the replay's own rows."""
    videocfg.add_pcsx2dbg()                          # the fork's own Python client package
    import timeline as tl                            # tools/emulator/guided_run_reference/timeline.py
    from pcsx2dbg.tables import Table
    ra, rb = _records(take / 'input.log'), _records(out / 'replay_input.log')
    a, b = Table(take / 'rows.tbl').numpy(), Table(out / 'replay_rows.tbl').numpy()
    # the game's fields must be equal on every tick; ee_cycle (the cycle the tick stop was taken at) is
    # emulator timing: under renderer 13 the AREA21 transition moves it by a few hundred cycles (54.3)
    timing = ('seq', 'flags', 'ee_cycle')
    fields = [f for f in a.dtype.names if f != 'vsync' and f not in timing]
    first = None
    for i in range(min(len(a), len(b))):
        for f in fields:
            if a[f][i].tobytes() != b[f][i].tobytes():
                first = dict(row=i, field=f, take=a[f][i].tobytes().hex(), replay=b[f][i].tobytes().hex())
                break
        if first:
            break
    cyc = {}
    if len(a) == len(b) and len(a):
        d = b['ee_cycle'].astype('int64') - a['ee_cycle'].astype('int64')
        nz = d.nonzero()[0]
        cyc = dict(rows_differing=int(len(nz)), first_row=int(nz[0]) if len(nz) else None,
                   max_abs=int(abs(d).max()), last_row_equal=bool(d[-1] == 0))
    va = (a['vsync'] - a['vsync'][0]).tolist() if len(a) else []
    vb = (b['vsync'] - b['vsync'][0]).tolist() if len(b) else []
    ma, mb = Table(take / 'movie.tbl').numpy(), Table(out / 'replay_movie.tbl').numpy()
    movie_same = len(ma) == len(mb) and ma['movie'].tobytes() == mb['movie'].tobytes()
    # the take-table events from the replay's rows (a scratch take folder: rows, movie, start / end)
    fake = out / 'replay_take'
    fake.mkdir(exist_ok=True)
    for src, dst in (('replay_rows.tbl', 'rows.tbl'), ('replay_rows.tbl.json', 'rows.tbl.json'),
                     ('replay_movie.tbl', 'movie.tbl'), ('replay_movie.tbl.json', 'movie.tbl.json')):
        shutil.copyfile(out / src, fake / dst)
    for name in ('start.json', 'end.json'):
        shutil.copyfile(take / name, fake / name)
    doc = json.loads((take / 'timeline.json').read_text())
    kinds = ('location', 'movie', 'scene')

    def key(e):
        return (e['tick'], e['vsync'], e['kind'], e['label'])
    want = [key(e) for e in doc['events'] if e['kind'] in kinds]
    got = [key(e) for e in tl.take_events(fake, tl.take_ticks(fake), None, '', doc['beats'], name=take.name)
           if e['kind'] in kinds]
    scenes = [dict(zip(('tick', 'vsync', 'kind', 'label'), k)) for k in want if k[2] == 'scene']
    res = dict(pad_records=len(ra), pad_records_equal=ra == rb, rows=[len(a), len(b)], rows_fields=fields,
               rows_first_difference=first, rows_vsyncs_equal=va == vb, ee_cycle=cyc, movie_rows_equal=movie_same,
               take_events=len(want), take_events_equal=want == got, scenes=scenes)
    res['same_play'] = bool(res['pad_records_equal'] and len(a) == len(b) and first is None and va == vb
                            and movie_same and want == got)
    res['summary'] = dict(pad=f"{len(ra)} {'=' if ra == rb else '!='}", rows=f"{len(a)}x{len(fields)} "
                          f"{'=' if first is None and len(a) == len(b) and va == vb else '!='}",
                          events=f"{len(want)} {'=' if want == got else '!='}")
    return res


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('take')
    ap.add_argument('--from', dest='v0', type=int, required=True, help='first take vsync captured')
    ap.add_argument('--to', dest='v1', type=int, required=True, help='take vsync where the capture stops')
    ap.add_argument('--renderer', type=int, default=13, help='13 software (exact GS memory pixels, default)')
    ap.add_argument('--tail', type=int, default=3, help='a window to the take\'s end: vsyncs captured past it')
    a = ap.parse_args()
    out = capture(a.take, a.v0, a.v1, a.renderer, a.tail)
    return 0 if json.loads((out / 'capture.json').read_text())['verified_by'] else 1


if __name__ == '__main__':
    sys.exit(main())
