#!/usr/bin/env python3
"""Origin: <port>/tools/gsstrip_capture.py @ aaa50ba1
Status: reference (tied to Extermination; kept as a worked example)
Fork:   adapted to the general fork's client 23474dc19 (version 0.8.0): files are taken from ForkSession.root (the client's write root); not run against an emulator
Adapt:  needs the source project's save-card and LOAD GAME drivers; keep the technique: start the original from a constructed save, play a pad script with the measured input latency, keep GS memory at three loop tops per wanted frame.

Lane GSSTRIP: the ORIGINAL's GS frames on a constructed FIN-C card (docs/FINISH_LINE.md C12).

The card x_<variant>_<base> (tools/finc_arsenal.py cards: a start save written by the original
writer over a guided arrival state, with the bytes its start.json lists) goes into a card image in
slot 1 (decomp tools/ps2_card.py); the fork boots the title state, plays LOAD GAME with FIN-A2's
closed-loop policy (tools/fina2_capture.py Run.boot_load: the same card presses as the port's
fixture) to control, then plays FIN-C's pad script (tools/finc_arsenal.py pad_rows) up to the last
wanted frame: each change row f is pressed so the game reads it in the iteration where the port
reads it (PORT_READ below; a pad set before step N shows after step N + 2: fina2_capture's
LATENCY). The software renderer (13: only it keeps the drawn pixels in
GS memory), hidden, the run lock (decomp pcsx2_session), no memory write.

At each wanted script frame F it keeps the GS local memory at the loop tops F + 1 + k (k = 1, 2,
3: the port's frame F is the original's row control + 1 + F, whose field is whole at loop top
R + 2: tools/capture_gs_original.py) in tools/compare_gs_frame.py's layout:
  ../Extermination/build/gspics/orig/<lane>/<card>/r<F>/s<k>.vram, s<k>.json, s<k>.png
and the run's log, the per-tick table (counter, frame index, field, rand, pad, position) and the
loaded block in ../Extermination/build/fork_refs/<lane>/<card>/ (kept forever; disc-derived,
never committed). The port's side: EM_GS_DUMP_AT=<F,...> with the same card and pad
(build/gsstrip/... scratch), compared with compare_gs_frame.py.

Usage (port root; native arm64 macOS, the fork x86_64 under Rosetta; the decomp's venv):
  ../Extermination/.venv/bin/python tools/gsstrip_capture.py x_flame_g76 100-118
  GSSTRIP_LANE=aimview ...   (another lane's folder: a capture is never overwritten)
"""
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PORT = Path(__file__).resolve().parents[1]
DECOMP = PORT.parent / 'Extermination'
sys.path.insert(0, str(PORT / 'tools'))
sys.path.insert(0, str(DECOMP / 'tools'))
os.environ.setdefault('GUIDED_REPLAY_RENDERER', '13')
import fina2_capture as f2  # noqa: E402
import finc_arsenal as fa  # noqa: E402

LANE = os.environ.get('GSSTRIP_LANE', 'gsstrip')   # the capture's folder (lane AIMVIEW: aimview)
PICS = DECOMP / 'build/gspics/orig' / LANE
REFS = DECOMP / 'build/fork_refs' / LANE
BUTTONS = {0x800: 'R1', 0x2000: 'CIRCLE', 0x8000: 'SQUARE', 0x4000: 'CROSS', 0x200: 'R2', 0x400: 'L1',
           0x100: 'L2', 0x2: 'L3'}
# Lane AIMVIEW (2026-11-20): the port reads EM_START_AT_PAD's row f in its iteration f + 4 (D_00810E70
# holds it after that step, measured), and the port's
# iteration t is the original's from loop top control + 2 + t (the rand() words). The first capture
# (gsstrip/x_flame_g76) pressed every row 5 frames early against the port: its R1 stance at the port's
# iteration 99 where the port's is at 104 (docs/FINISH_LINE.md section 23).
PORT_READ = 5
TBL = f2.FA + [dict(name='rand', src='ee', addr='0x002426C8', len=4),
               dict(name='pos', src='ee', addr='0x00810350', len=12),
               dict(name='cam', src='ee', addr='0x008101E0', len=8),      # the camera block's action, state
               dict(name='code', src='ee', addr='0x008104E0', len=8)]     # the player's +0x230 / +0x234..7


def frames_of(arg):
    out = set()
    for part in arg.split(','):
        a, _, b = part.partition('-')
        out.update(range(int(a), int(b or a) + 1))
    return sorted(out)


def buttons_at(rows, f):
    """FIN-C's pad at script frame f (rows: (frame, buttons, lx, ly) change rows; the stick is not used
    before frame 170)."""
    word = 0
    for fr, b, _lx, _ly in rows:
        if fr <= f:
            word = b
    return [n for bit, n in BUTTONS.items() if word & bit]


def main(argv):
    card, frames = argv[0], frames_of(argv[1])
    rows, _last = fa.pad_rows()
    if any(r[0] <= frames[-1] and (r[2], r[3]) != (128, 128) for r in rows):
        sys.exit('the stick moves before the last frame: not played by this tool')
    out, pics = REFS / card, PICS / card
    if out.exists() or pics.exists():
        sys.exit(f'{out} or {pics} exists (a capture is never overwritten)')
    out.mkdir(parents=True)
    pics.mkdir(parents=True)
    saves = list((PORT / 'build/finc/cards' / card / 'slot1').iterdir())
    assert len(saves) == 1, saves
    tmp = Path(tempfile.mkdtemp(prefix='gsstrip_'))
    img = tmp / 'card.ps2'
    subprocess.run([sys.executable, str(DECOMP / 'tools/ps2_card.py'), str(img), str(saves[0])], check=True)
    shutil.copyfile(PORT / 'build/finc/cards' / card / 'start.json', out / 'card_start.json')
    scratch = out / 'session'
    scratch.mkdir()
    meta = dict(what='GSSTRIP original capture: LOAD GAME on a constructed FIN-C card, FIN-C pad script',
                card=card, frames=frames, renderer=13, writes=[], stops=[])
    t0 = time.time()
    try:
        with f2.rgr.GuidedSession(f2.rgr.TITLE, scratch, img, 'replay', blocks='canonical') as s:
            c = s._client
            c.call('table_add', name='fa', path='fa.tbl', trigger='tick', spans=TBL)
            r = f2.Run(s, out)
            try:
                r.boot_load()
                control = r.n
                meta['control_step'] = control
                # a pad set at step N is read after step N + LATENCY; the port's EM_START_AT_PAD row f
                # reaches D_00810E70 PORT_READ frames later than this rule's step control + 1 + f
                # (lane AIMVIEW: measured on x_flame_g76, the rand() words aligned)
                want = set(frames)
                last_stop = control + 1 + frames[-1] + 3
                while r.n < last_stop:
                    f_read = r.n + 1 + f2.LATENCY - (control + 1) - PORT_READ
                    r.step(buttons_at(rows, f_read))
                    for F in want:
                        k = r.n - (control + 1 + F)
                        if k in (1, 2, 3):
                            d = pics / f'r{F}'
                            d.mkdir(exist_ok=True)
                            rel = f'gsp_{F}_{k}.vram'
                            c.call('gs_vram', path=rel, timeout=120)
                            field = c.call('gs_field', path=f'gsp_{F}_{k}.png', timeout=120)
                            os.replace(s.root / rel, d / f's{k}.vram')
                            os.replace(s.root / f'gsp_{F}_{k}.png', d / f's{k}.png')
                            info = dict(row=F + k, stop=k, step=r.n, counter=s.u32(0x70003B64),
                                        e80=s.u32(0x00810E80), e88=s.u32(0x00810E88),
                                        rand=s.read(0x002426C8, 4).hex(),
                                        pos=struct.unpack('<3f', s.read(0x810350, 12)),
                                        area=list(s.read(0x810700, 4)[:3]), regs=field.get('regs'),
                                        renderer=field.get('renderer'), psm=field.get('psm'))
                            (d / f's{k}.json').write_text(json.dumps(info, indent=1) + '\n')
                            meta['stops'].append(dict(frame=F, stop=k, step=r.n))
                r.note(f'end at step {r.n}')
            except BaseException as e:
                meta['error'] = f'{type(e).__name__}: {e}'
                print('  ERROR', meta['error'], flush=True)
            meta['steps'], meta['log'] = r.n, r.log
            c.call('table_remove', name='fa')
            f2.rop.disarm(c, s.root, out)
            for ext in ('.tbl', '.tbl.json'):
                f2.rop.collect(s.root, f'fa{ext}', out / f'fa{ext}')   # moved out of the write root
    finally:
        shutil.rmtree(tmp, ignore_errors=True)          # this tool's own temp folder (the card image)
        shutil.rmtree(scratch, ignore_errors=True)      # this tool's own log folder under <out>; never a fork session or keep folder
    meta['seconds'] = round(time.time() - t0, 1)
    (out / 'capture.json').write_text(json.dumps(meta, indent=1) + '\n')
    print(card, 'done in', meta['seconds'], 's ->', out, flush=True)
    return 1 if 'error' in meta else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
