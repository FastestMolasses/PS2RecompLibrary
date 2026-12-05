"""Origin: <decomp>/tools/youtube_video/port_compare.py @ edcd99d9
Status: needs-config
Adapt: [tool.youtube_video].field_size / audio_rate / python. No game knowledge inside: it reads
two archives of the same take (a port archive from port_run.py and an original archive from
fields.py pack) through fields.py. The search windows (display delay -10..10 fields, sound lag
within 1 s, per-second lag within 0.1 s) suit a port that plays a recording tick for tick.
Untested on a second game; not run from this library.
Docs: `FULL_RUN_PLAN 8.9` is the source project's; the distilled version is
knowledge/emulator/video_compare.md section 3.7 in this library.

port_compare.py - the port's recording of a take against the original's (PCSX2) archive of
the same take: how far the pictures and the sound differ (FULL_RUN_PLAN 8.9 "The base video
from the port"). A measure of the residuals, not a check that must pass.

    python3 tools/youtube_video/port_compare.py PORT_TAKE_DIR PCSX2_TAKE_DIR [--frames N]

Pictures: each port frame v (native.json frames[v] = [v, line, caption vsync c, step]) is set
against the original's 512x448 picture at take vsync c + d, with one display delay d (-3..3)
chosen for the whole window (-10..10) as the one with the most identical pictures. Per frame: the share
of pixels that differ, the mean absolute difference over the channels, and the largest.
Sound: the two takes' sound over the window, the port's shifted by the lag (in samples, within
+-1 s of the caption alignment) that best correlates over the window, then the correlation and the
RMS of the difference relative to the original's RMS, over the window and per 1-second block
(each block also with its own best lag within +-0.1 s).

Runs with the system python3 (numpy); pictures are decoded with fields.py (the .venv when present).
Output: JSON on stdout. Derived from the user's disc: nothing here is committed.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))               # tools/video: videocfg
import videocfg  # noqa: E402

_CFG = videocfg.tool('youtube_video')
ROOT = videocfg.root()
VENV_PY = (videocfg.tool_path('youtube_video', 'python', '') if _CFG.get('python') else
           ROOT / '.venv/bin/python' if (ROOT / '.venv/bin/python').exists() else Path(sys.executable))
_FW, _FH = videocfg.field_size('youtube_video')    # one field (Extermination example: 512x224)
PW, PH = _FW, 2 * _FH                              # the displayed picture
RATE = int(_CFG.get('audio_rate', 48000))


def pictures(folder: Path, v0: int, n: int) -> np.ndarray:
    raw = subprocess.run([str(VENV_PY), str(HERE / 'fields.py'), 'frames', str(folder), '--from', str(v0),
                          '--count', str(n)], check=True, capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(n, PH, PW, 3)


def pcm(folder: Path, s0: int, s1: int) -> np.ndarray:
    with wave.open(str(folder / 'audio.wav'), 'rb') as w:
        w.setpos(s0)
        data = w.readframes(s1 - s0)
    return np.frombuffer(data, np.int16).reshape(-1, 2).astype(np.float64)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('port', type=Path)
    ap.add_argument('orig', type=Path)
    ap.add_argument('--frames', type=int, help='compare only the first N port frames')
    a = ap.parse_args()
    pm = json.loads((a.port / 'native.json').read_text())
    om = json.loads((a.orig / 'native.json').read_text())
    frames = pm['frames'][:a.frames] if a.frames else pm['frames']
    lo, hi = om['span']
    caps = [f[2] for f in frames]
    c0, c1 = max(lo, min(caps) - 10), min(hi - 1, max(caps) + 10)
    port = pictures(a.port, frames[0][0], len(frames))
    orig = pictures(a.orig, c0, c1 - c0 + 1)
    best = None
    for d in range(-10, 11):
        same = sum(1 for i, c in enumerate(caps) if c0 <= c + d <= c1 and np.array_equal(port[i], orig[c + d - c0]))
        if best is None or same > best[1]:
            best = (d, same)
    d = best[0]
    rows = []
    for i, c in enumerate(caps):
        if not c0 <= c + d <= c1:
            continue
        diff = np.abs(port[i].astype(np.int16) - orig[c + d - c0].astype(np.int16))
        rows.append(dict(v=frames[i][0], vsync=c + d, line=frames[i][1], differ=float((diff.max(axis=2) > 0).mean()),
                         mad=float(diff.mean()), max=int(diff.max())))
    differ = np.array([r['differ'] for r in rows])
    pics = dict(frames=len(rows), delay=d, identical=int((differ == 0).sum()),
                differ_share_mean=round(float(differ.mean()), 5), differ_share_median=round(float(np.median(differ)), 5),
                mad_mean=round(float(np.mean([r['mad'] for r in rows])), 3),
                worst=sorted(rows, key=lambda r: -r['differ'])[:5],
                by_kind={k: dict(frames=len(rs), identical=sum(r['differ'] == 0 for r in rs),
                                 differ_share_mean=round(float(np.mean([r['differ'] for r in rs])), 5),
                                 differ_share_median=round(float(np.median([r['differ'] for r in rs])), 5),
                                 differ_share_p90=round(float(np.percentile([r['differ'] for r in rs], 90)), 5),
                                 mad_mean=round(float(np.mean([r['mad'] for r in rs])), 3))
                         for k, rs in (('field', [r for r in rows if r['line'] != 'full']),
                                       ('full', [r for r in rows if r['line'] == 'full'])) if rs},
                lines=dict(port_full=sum(1 for f in frames if f[1] == 'full'),
                           port_field=sum(1 for f in frames if f[1] != 'full')))
    # sound: the port's samples of the window, and the original's from the first frame's caption vsync on
    ps0, ps1 = pm['marks'][str(frames[0][0])], pm['marks'][str(frames[-1][0] + 1)]
    os0 = om['marks'][str(caps[0] + d)]
    p = pcm(a.port, ps0, ps1)
    pad = RATE
    o = pcm(a.orig, max(0, os0 - pad), os0 + len(p) + pad)
    base = os0 - max(0, os0 - pad)

    def best_lag(x, y):
        """The offset k of x inside y (len(y) >= len(x)) with the highest normalised correlation."""
        n = 1 << (len(y) + len(x)).bit_length()
        c = np.fft.irfft(np.fft.rfft(y, n) * np.conj(np.fft.rfft(x, n)), n)[:len(y) - len(x) + 1]
        e = np.sqrt(np.convolve(y ** 2, np.ones(len(x)), 'valid')) * np.linalg.norm(x) + 1e-9
        k = int(np.argmax(c / e))
        return k, float(c[k] / e[k])
    lag, corr = best_lag(p.mean(axis=1), o.mean(axis=1))
    seg = o[lag:lag + len(p)]
    blocks = []
    for s0 in range(0, len(p) - RATE + 1, RATE):
        x = p[s0:s0 + RATE]
        lo_ = max(0, lag + s0 - RATE // 10)
        y = o[lo_:lag + s0 + RATE + RATE // 10]
        k, c = best_lag(x.mean(axis=1), y.mean(axis=1))
        yy = y[k:k + RATE]
        ry = float(np.sqrt((yy ** 2).mean())) + 1e-9
        blocks.append(dict(second=s0 // RATE, lag_samples=lo_ + k - base - s0, correlation=round(c, 4),
                           rel_rms_diff=round(float(np.sqrt(((x - yy) ** 2).mean())) / ry, 4),
                           orig_rms=round(ry, 1), port_rms=round(float(np.sqrt((x ** 2).mean())), 1)))
    ry = float(np.sqrt((seg ** 2).mean())) + 1e-9
    sound = dict(samples=len(p), lag_samples=lag - base, correlation=round(corr, 4),
                 rel_rms_diff=round(float(np.sqrt(((p - seg) ** 2).mean())) / ry, 4),
                 orig_rms=round(ry, 1), port_rms=round(float(np.sqrt((p ** 2).mean())), 1),
                 identical_samples=int((p == seg).all(axis=1).sum()), blocks=blocks)
    print(json.dumps(dict(port=str(a.port), orig=str(a.orig), pictures=pics, sound=sound), indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
