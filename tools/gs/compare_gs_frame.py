#!/usr/bin/env python3
"""Origin: <port>/tools/compare_gs_frame.py @ 61ae64aa
Status: needs-config (untested on a second game)
Adapt:  [tool.compare_gs_frame] (folders, field size, the game's field buffers, which stop holds the frame); PSMCT32 frames only.

Pixel-for-pixel: the port's exact GS field against the original's at the same game row.

The port's side is a dump the port writes on request (Extermination: an environment
switch naming the frames to dump): <port_dumps>/<run>/port/f<frame>.gsfield (W x H x 4,
R G B A as the GS model's memory holds them), f<frame>.json (its FRAME_1 and the game's
frame counter) and points.json ("<take>:<row>" -> frame).  The original's side is the
GS local memory read from the emulator's software renderer at main-loop tops after the
same row (capture_gs_original.py: <orig>/<take>/r<R>/s<k>.vram, 4 MiB each, plus
s<k>.json).

Which stop holds the frame is a property of the game's frame pipeline, so the tool
does not assume it: it reads the expected stop and buffer (Extermination: the field
of row R is whole at loop top R + 2 in the buffer FRAME_1 names) and, beside it, the
other stops and the other field buffers, and reports the alignment that is exact.  A
"best alignment" that is not the expected one means a phase or timing difference
between the two runs, not a renderer difference (knowledge/ps2/gs_conformance_method.md
"Pairing captures").

Reported per point: pixels whose R, G, B are equal, the same with A, the largest
channel difference, the bounding box of the differing pixels, and a diff picture
<port_dumps>/<run>/diff_<take>_r<R>.png (left the original, middle the port, right the
differing pixels in white over a dimmed original).  Disc-derived pictures: never commit.

Configuration ([tool.compare_gs_frame] in ps2project.toml, all optional):
  port_dumps   folder of the port's dumps      (default build/gspics)
  orig         folder of the original's stops  (default build/gspics/orig)
  field        [width, height] of one field    (default [512, 224])
  field_fbps   the frame-buffer pages the game alternates between (default [0, 0x38])
  expect_stop  the stop k that should hold the frame (default 2)

Usage (project root; needs numpy):
  python3 compare_gs_frame.py <run> <take>:<row> [...]
  python3 compare_gs_frame.py <run> --all
"""
import argparse
import json
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'common'))


def _cfg():
    try:
        from ps2project import ConfigError, load
        project = load()
    except Exception:           # no config: the defaults, relative to the current folder
        return Path.cwd(), {}
    return project.root, project.tool('compare_gs_frame')


ROOT, _TOOL = _cfg()


def _path(key, default):
    p = Path(str(_TOOL.get(key, default)))
    return p if p.is_absolute() else ROOT / p


PORT_DUMPS = _path('port_dumps', 'build/gspics')
ORIG = _path('orig', 'build/gspics/orig')
W, H = _TOOL.get('field', [512, 224])
FIELD_FBPS = [int(v, 0) if isinstance(v, str) else v for v in _TOOL.get('field_fbps', [0, 0x38])]
EXPECT_STOP = int(_TOOL.get('expect_stop', 2))

BLOCK32 = np.array([[0, 1, 4, 5, 16, 17, 20, 21], [2, 3, 6, 7, 18, 19, 22, 23],
                    [8, 9, 12, 13, 24, 25, 28, 29], [10, 11, 14, 15, 26, 27, 30, 31]])
COLUMN32 = np.array([[0, 1, 4, 5, 8, 9, 12, 13], [2, 3, 6, 7, 10, 11, 14, 15],
                     [16, 17, 20, 21, 24, 25, 28, 29], [18, 19, 22, 23, 26, 27, 30, 31],
                     [32, 33, 36, 37, 40, 41, 44, 45], [34, 35, 38, 39, 42, 43, 46, 47],
                     [48, 49, 52, 53, 56, 57, 60, 61], [50, 51, 54, 55, 58, 59, 62, 63]])


def ct32_words(fbp, fbw, w=W, h=H):
    """Word addresses of a PSMCT32 buffer's pixels (GS local memory layout)."""
    y, x = np.mgrid[0:h, 0:w]
    page = (y // 32) * fbw + x // 64
    block = BLOCK32[(y % 32) // 8, (x % 64) // 8]
    return (fbp + page) * 2048 + block * 64 + COLUMN32[y % 8, x % 8]


def vram_field(vram, frame_1):
    fbp, fbw, psm = frame_1 & 0x1FF, (frame_1 >> 16) & 0x3F, (frame_1 >> 24) & 0x3F
    if psm != 0:
        raise ValueError(f'FRAME_1 {frame_1:#x}: PSM {psm} is not PSMCT32')
    words = np.frombuffer(vram, dtype='<u4')
    return words[ct32_words(fbp, fbw)].view(np.uint8).reshape(H, W, 4)


def write_png(path, rgb):
    h, w, _ = rgb.shape
    raw = b''.join(b'\x00' + rgb[y].tobytes() for y in range(h))

    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xFFFFFFFF)
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) +
                     chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b''))


def metrics(port, orig):
    d = np.abs(port.astype(np.int16) - orig.astype(np.int16))
    rgb_eq = (d[..., :3].max(axis=2) == 0)
    rgba_eq = (d.max(axis=2) == 0)
    ys, xs = np.nonzero(~rgb_eq)
    box = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())] if len(xs) else None
    return dict(rgb_equal=int(rgb_eq.sum()), rgba_equal=int(rgba_eq.sum()), pixels=W * H,
                max_diff=int(d[..., :3].max()), box=box), rgb_eq


def diff_picture(path, orig, port, eq):
    dim = (orig[..., :3] // 3).copy()
    dim[~eq] = 255
    write_png(path, np.concatenate([orig[..., :3], port[..., :3], dim], axis=1))


def compare_point(run, take, row, write=True, orig_take=None):
    pdir = PORT_DUMPS / run / 'port'
    points = json.loads((pdir / 'points.json').read_text())
    key = f'{take}:{row}'
    if key not in points:
        raise KeyError(f'{key} was not dumped in {run} (points.json: {", ".join(points)})')
    f = points[key]
    name = f if isinstance(f, str) else f'f{f}'
    pj = json.loads((pdir / f'{name}.json').read_text())
    port = np.frombuffer((pdir / f'{name}.gsfield').read_bytes(), np.uint8).reshape(H, W, 4)
    frame_1 = int(pj['frame_1'], 16)
    odir = ORIG / (orig_take or take) / f'r{row}'
    res = dict(point=key, chain_frame=name, port_frame_1=hex(frame_1), port_counter=pj['counter'])
    tries = []
    best = None
    for k in [EXPECT_STOP] + [k for k in (1, 2, 3) if k != EXPECT_STOP]:
        vp = odir / f's{k}.vram'
        if not vp.exists():
            continue
        vram = vp.read_bytes()
        for fbp in [frame_1 & 0x1FF] + [p for p in FIELD_FBPS if p != frame_1 & 0x1FF]:
            fr = (frame_1 & ~0x1FF) | fbp
            orig = vram_field(vram, fr)
            m, eq = metrics(port, orig)
            tries.append(dict(stop=k, fbp=hex(fbp), rgb_equal=m['rgb_equal']))
            if k == EXPECT_STOP and fbp == frame_1 & 0x1FF:
                res.update(m)
                res['orig'] = json.loads((odir / f's{EXPECT_STOP}.json').read_text()).get('on_take')
                if write:
                    diff_picture(PORT_DUMPS / run / f'diff_{take.replace("/", "_")}_r{row}.png', orig, port, eq)
            if best is None or m['rgb_equal'] > best['rgb_equal']:
                best = dict(stop=k, fbp=hex(fbp), rgb_equal=m['rgb_equal'])
    res['alignments'] = tries
    res['best'] = best
    return res


def line(r):
    if 'rgb_equal' not in r:
        return f'{r["point"]}: no original at the expected stop'
    pct = 100.0 * r['rgb_equal'] / r['pixels']
    s = (f'{r["point"]} (chain frame {r["chain_frame"]}, FRAME_1 {r["port_frame_1"]}): RGB exact '
         f'{r["rgb_equal"]}/{r["pixels"]} ({pct:.2f} %), RGBA {r["rgba_equal"]}, max diff {r["max_diff"]}, '
         f'box {r["box"]}')
    b = r['best']
    if b and (b['stop'] != EXPECT_STOP or b['rgb_equal'] > r['rgb_equal']):
        s += f'; best alignment stop {b["stop"]} FBP {b["fbp"]}: {b["rgb_equal"]}'
    return s


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('run')
    ap.add_argument('points', nargs='*', metavar='TAKE:ROW')
    ap.add_argument('--all', action='store_true', help='every dumped point that has an original')
    ap.add_argument('--orig-take', metavar='NAME', help='the original\'s folder under the orig dir '
                    '(default: the point\'s take; e.g. a constructed capture\'s --out name)')
    a = ap.parse_args(argv)
    pdir = PORT_DUMPS / a.run / 'port'
    points = a.points
    if a.all:
        dumped = json.loads((pdir / 'points.json').read_text())
        points = [k for k, v in dumped.items()
                  if (ORIG / k.split(':')[0] / f'r{k.split(":")[1]}' / f's{EXPECT_STOP}.vram').exists() and
                  (pdir / f'{v if isinstance(v, str) else f"f{v}"}.json').exists()]
    results = []
    for p in points:
        take, _, row = p.rpartition(':')
        r = compare_point(a.run, take, int(row), orig_take=a.orig_take)
        results.append(r)
        print(line(r), flush=True)
    (PORT_DUMPS / a.run / 'compare.json').write_text(json.dumps(results, indent=1) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
