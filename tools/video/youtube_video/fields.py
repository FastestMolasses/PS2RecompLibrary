"""Origin: <decomp>/tools/youtube_video/fields.py @ bfc66380
Status: needs-config
Adapt: [tool.youtube_video].field_size (else [tool.video_compare].field_size) and
[tool.video_compare].tick_hz. The half-line rule (a draw environment's XYOFFSET OFY ending in
.0 or .5, matched to the displayed buffer by FBP) is a PS2 GS fact for interlaced field
rendering; the `vitals` columns of the draw table are whatever capture.py sampled. The sizes
quoted below (512x224 fields, a 512x448 picture) are the Extermination example. Reads the
fork's frame store with its `pcsx2dbg` client. Untested on a second game.
Docs: `docs/FULL_RUN_PLAN.md 8.9` and the take names (gNN_...) below are the source project's;
the distilled version is knowledge/emulator/video_compare.md in this library.

fields.py - a capture's displayed fields as the Original profile shows them.

    .venv/bin/python tools/youtube_video/fields.py frames CAPTURE_DIR --from V --count N > raw
    .venv/bin/python tools/youtube_video/fields.py meta CAPTURE_DIR

`frames` writes N raw 512x448 RGB24 pictures to stdout, one per vsync from take
vsync V: each 512x224 field line-doubled at its own interlaced height (the field
drawn on the half line one line lower, so the half-line offset cancels and the
picture does not bob; row 0 is then the display's black background). Nearest
neighbour, nothing blended (the port's Original profile, docs/PORT_PROFILES.md
and FIDELITY_FEATURES.md "Each field shown at its interlaced height").

The half line of a field comes from the draw environment that drew it: the
capture's loop-top table `draw` holds the frame lists' two context-1 environments
(FRAME_1 FBP, XYOFFSET_1); the field's DISPFB2 FBP names the slot that drew into
that buffer, and its OFY (1/16 px) ends in .0 or .5. A field no slot names (a
movie, a load) is shown on the whole line.

`meta` prints JSON: the take vsync base, per frame [take vsync, half line, health,
infection], and the audio marks' sample index per take vsync. Run with the decomp
.venv python (zstandard).

    .venv/bin/python tools/youtube_video/fields.py pack CAPTURE_DIR --out NATIVE_DIR

`pack` turns a capture into the small exact archive of the same window (FULL_RUN_PLAN
8.9 "Sizes"): NATIVE_DIR/fields.mkv, the raw 512x224 fields, one per vsync, as
lossless H.264 RGB (libx264rgb -qp 0, veryslow), next to native.json (the `meta`
JSON plus the stream's SHA-256) and the audio tap (audio.wav, copied). The packed
stream is decoded again and must hash equal to the fields it was made from. `frames`
and `meta` accept a NATIVE_DIR wherever they accept a CAPTURE_DIR (ffmpeg only, no
zstandard), so compose.py renders from either; the capture's store can then go.

    .venv/bin/python tools/youtube_video/fields.py join A B

A port archive (port_run.py: the run recorded from the native port; native.json format
"yt-port-native/1") is read the same way: `frames` and `meta` take it, and a frame whose
half line is "full" comes from its full.mkv (a 512x448 picture the port's GPU drew: movies,
the title, pages not yet in the GS model) instead of a field from fields.mkv.

`join` checks a take boundary for a clip over several takes: A is a whole take captured
with a tail past its end (capture.py), B the next take. B's field 1 is black (its start
state was just loaded) and its sound starts a vsync late, so the clip shows A's tail
field n + 1 there; that is proved by A's field n + 2 and its sound equalling B's field 2.
"""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import shutil
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))               # tools/video: videocfg
import videocfg  # noqa: E402
videocfg.add_pcsx2dbg()                            # the fork's own Python client package (Store, Table)

ROOT = videocfg.root()
W, H = videocfg.field_size('youtube_video')        # one displayed field (Extermination example: 512x224)
FFMPEG = shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg'
FPS = '%d/%d' % videocfg.tick_fraction()           # one field per vsync (NTSC: 60000/1001)


def env(blob: bytes) -> tuple[int, int | None]:
    """A context-1 (FRAME_1, XYOFFSET_1) A+D block -> (FBP, half line 0 / 1, or None)."""
    q = struct.unpack('<6Q', blob)
    if q[1] != 0x4C or q[5] != 0x18:
        return -1, None
    return q[0] & 0x1FF, {0: 0, 8: 1}.get((q[4] >> 32) & 0xF)


class Capture:
    def __init__(self, folder: Path):
        from pcsx2dbg.pxfs import Store
        from pcsx2dbg.tables import Table
        self.dir = Path(folder)
        self.info = json.loads((self.dir / 'capture.json').read_text())
        self.base = self.info['end']['vsync'] - self.info['take_vsyncs']    # agent vsync - take vsync
        self.store = Store(self.dir / 'store')
        self.fields = [f for f in self.store.fields() if f['circuit'] == 2] or self.store.fields()
        self.by_vsync = {f['vsync'] - self.base: f for f in self.fields}
        rows = Table(self.dir / 'draw.tbl').rows()
        self.draw_v = [r['vsync'] - self.base for r in rows]
        self.draw = [(env(r['env0']), env(r['env1']), struct.unpack('<3f', r['vitals'])) for r in rows]
        m = (self.dir / 'audio.wav.marks').read_bytes()
        self.marks = {struct.unpack_from('<I', m, o)[0] - self.base: struct.unpack_from('<Q', m, o + 24)[0]
                      for o in range(32, len(m) - 31, 32)}
        self._chunks: dict = {}

    def span(self) -> tuple[int, int]:
        vs = sorted(self.by_vsync)
        return vs[0], vs[-1] + 1

    def row_for(self, v: int):
        i = bisect.bisect_right(self.draw_v, v) - 1
        return self.draw[i] if i >= 0 else None

    def line(self, v: int) -> int | None:
        f, row = self.by_vsync[v], self.row_for(v)
        if row is None:
            return None
        fbp = f['regs'][5] & 0x1FF                      # DISPFB2 as the EE wrote it
        hits = [ln for (b, ln) in row[:2] if b == fbp]
        return hits[0] if len(hits) == 1 else None

    def vitals(self, v: int) -> tuple[float, float]:
        row = self.row_for(v)
        return (row[2][0], row[2][2]) if row else (0.0, 0.0)

    def rgb(self, v: int):
        import numpy as np
        import zstandard
        f = self.by_vsync[v]
        path = self.dir / 'store/fields' / f"{f['chunk']:06d}.dat"
        mm = self._chunks.get(path)
        if mm is None:
            mm = self._chunks[path] = path.read_bytes()
        raw = zstandard.ZstdDecompressor().decompress(mm[f['off']:f['off'] + f['len']], max_output_size=f['raw_len'])
        return np.frombuffer(raw, np.uint8).reshape(f['h'], f['w'], 4)[..., :3]

    def picture(self, v: int):
        """The 512x448 Original-profile picture of take vsync v."""
        return doubled(self.rgb(v), self.line(v))

    def meta(self) -> dict:
        lo, hi = self.span()
        frames = [[v, self.line(v), *[round(x, 2) for x in self.vitals(v)]] for v in range(lo, hi)]
        return dict(base=self.base, span=[lo, hi], frames=frames,
                    marks={str(k): s for k, s in sorted(self.marks.items())})


def doubled(fld, line):
    """A field line-doubled at its interlaced height (half line 1: one line lower)."""
    import numpy as np
    out = np.zeros((2 * fld.shape[0], fld.shape[1], 3), np.uint8)
    if line == 1:
        out[1::2] = fld
        out[2::2] = fld[:-1]
    else:
        out[0::2] = fld
        out[1::2] = fld
    return out


def is_native(folder: Path) -> bool:
    return (Path(folder) / 'native.json').exists()


def _decoder(path: Path, first: int, count: int, w: int, h: int):
    return subprocess.Popen([FFMPEG, '-v', 'error', '-i', str(path), '-vf',
                             f'trim=start_frame={first}:end_frame={first + count}', '-f', 'rawvideo',
                             '-pix_fmt', 'rgb24', '-'], stdout=subprocess.PIPE)


def port_frames(folder: Path, meta: dict, v0: int, count: int, out) -> None:
    """The pictures of frames v0 .. v0 + count of a port archive (port_run.py): a frame with half line 0 / 1 is
    fields.mkv's next field line-doubled, a "full" frame full.mkv's next 512x448 picture."""
    import numpy as np
    frames = meta['frames']
    i0 = v0 - meta['span'][0]
    if i0 < 0 or i0 + count > len(frames):
        sys.exit(f'{folder}: frames {v0}..{v0 + count} outside {meta["span"]}')
    before = frames[:i0]
    nf = sum(1 for f in before if f[1] != 'full')
    want = frames[i0:i0 + count]
    cf = sum(1 for f in want if f[1] != 'full')
    dec_f = _decoder(Path(folder) / 'fields.mkv', nf, cf, W, H) if cf else None
    dec_p = _decoder(Path(folder) / 'full.mkv', i0 - nf, count - cf, W, 2 * H) if count - cf else None
    for f in want:
        if f[1] == 'full':
            raw = dec_p.stdout.read(W * H * 6)
            if len(raw) != W * H * 6:
                sys.exit(f'{folder}/full.mkv ended at frame {f[0]}')
            out.write(raw)
        else:
            raw = dec_f.stdout.read(W * H * 3)
            if len(raw) != W * H * 3:
                sys.exit(f'{folder}/fields.mkv ended at frame {f[0]}')
            out.write(doubled(np.frombuffer(raw, np.uint8).reshape(H, W, 3), f[1]).tobytes())
    for dec in (dec_f, dec_p):
        if dec:
            dec.stdout.close()
            dec.wait()


def native_frames(folder: Path, v0: int, count: int, out) -> None:
    """The pictures of take vsyncs v0 .. v0 + count from a packed archive (or a port archive's frames)."""
    import numpy as np
    meta = json.loads((Path(folder) / 'native.json').read_text())
    if meta.get('format') == 'yt-port-native/1':
        return port_frames(folder, meta, v0, count, out)
    first = v0 - meta['span'][0]
    lines = {f[0]: f[1] for f in meta['frames']}
    dec = subprocess.Popen([FFMPEG, '-v', 'error', '-i', str(Path(folder) / 'fields.mkv'), '-vf',
                            f'trim=start_frame={first}:end_frame={first + count}', '-f', 'rawvideo',
                            '-pix_fmt', 'rgb24', '-'], stdout=subprocess.PIPE)
    for v in range(v0, v0 + count):
        raw = dec.stdout.read(W * H * 3)
        if len(raw) != W * H * 3:
            sys.exit(f'{folder}/fields.mkv ended at take vsync {v}')
        out.write(doubled(np.frombuffer(raw, np.uint8).reshape(H, W, 3), lines[v]).tobytes())
    dec.stdout.close()
    dec.wait()


def pack(cap: 'Capture', dest: Path, preset: str) -> dict:
    """The capture's fields as one lossless 512x224 stream, verified by decoding it again."""
    dest.mkdir(parents=True, exist_ok=True)
    lo, hi = cap.span()
    mkv = dest / 'fields.mkv'
    enc = subprocess.Popen([FFMPEG, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}',
                            '-framerate', FPS, '-i', '-', '-c:v', 'libx264rgb', '-qp', '0', '-preset', preset,
                            str(mkv)], stdin=subprocess.PIPE)
    want = hashlib.sha256()
    for v in range(lo, hi):
        fld = cap.rgb(v)
        if fld.shape != (H, W, 3):
            sys.exit(f'take vsync {v}: a {fld.shape[1]}x{fld.shape[0]} field; pack needs {W}x{H} throughout')
        raw = fld.tobytes()
        want.update(raw)
        enc.stdin.write(raw)
    enc.stdin.close()
    if enc.wait() != 0:
        sys.exit('ffmpeg failed')
    got = hashlib.sha256()
    dec = subprocess.Popen([FFMPEG, '-v', 'error', '-i', str(mkv), '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                           stdout=subprocess.PIPE)
    for block in iter(lambda: dec.stdout.read(1 << 22), b''):
        got.update(block)
    dec.wait()
    if got.hexdigest() != want.hexdigest():
        sys.exit('the packed stream does not decode to the captured fields')
    meta = cap.meta()
    meta.update(take=cap.info['take'], window=cap.info['window'], fields=hi - lo, fields_sha256=want.hexdigest(),
                codec=f'libx264rgb -qp 0 -preset {preset}')
    (dest / 'native.json').write_text(json.dumps(meta) + '\n')
    for name in ('audio.wav', 'audio.wav.marks', 'capture.json'):
        shutil.copyfile(cap.dir / name, dest / name)
    return dict(fields=hi - lo, video_bytes=mkv.stat().st_size, sha256=want.hexdigest())


def _field(folder: Path, v: int) -> bytes:
    """One raw 512x224 RGB field of take vsync v, from a capture or an archive."""
    if not is_native(folder):
        return Capture(folder).rgb(v).tobytes()
    meta = json.loads((Path(folder) / 'native.json').read_text())
    i = v - meta['span'][0]
    return subprocess.run([FFMPEG, '-v', 'error', '-i', str(Path(folder) / 'fields.mkv'), '-vf',
                           f'trim=start_frame={i}:end_frame={i + 1}', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
                          capture_output=True, check=True).stdout


def _meta(folder: Path) -> dict:
    return json.loads((Path(folder) / 'native.json').read_text()) if is_native(folder) else Capture(folder).meta()


def _sound(folder: Path, marks: dict, v: int) -> bytes:
    """The tap's samples of take vsync v .. v + 1."""
    import wave
    with wave.open(str(Path(folder) / 'audio.wav'), 'rb') as w:
        w.setpos(marks[str(v)])
        return w.readframes(marks[str(v + 1)] - marks[str(v)])


def join(a: Path, b: Path) -> dict:
    """The boundary between take A (captured with a tail past its end) and the next take B: A's tail field and sound
    at A's vsync n + 2 must equal B's field and sound at its vsync 2. Then A's field n + 1 (and its sound) is the
    chain's picture for B's vsync 1, whose own field is the black first field after B's start state is loaded."""
    ma, mb = _meta(a), _meta(b)
    n = json.loads((Path(a) / 'capture.json').read_text())['take_vsyncs']
    if ma['span'][1] < n + 3:
        return dict(ok=False, reason=f'{a} has no tail past its vsync {n}')
    la, lb = {f[0]: f[1] for f in ma['frames']}, {f[0]: f[1] for f in mb['frames']}
    fa, fb = _field(a, n + 2), _field(b, 2)
    sa, sb = _sound(a, ma['marks'], n + 2), _sound(b, mb['marks'], 2)
    res = dict(a_vsync=n + 2, b_vsync=2, field_equal=fa == fb, half_line=[la[n + 2], lb[2]],
               sound_equal=sa == sb, sound_samples=[len(sa) // 4, len(sb) // 4],
               b_field1_black=not any(_field(b, 1)))
    res['ok'] = res['field_equal'] and res['sound_equal'] and la[n + 2] == lb[2]
    return res


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=('frames', 'meta', 'pack', 'join'))
    ap.add_argument('capture', type=Path)
    ap.add_argument('next', type=Path, nargs='?', help='join: the next take\'s capture or archive')
    ap.add_argument('--from', dest='v0', type=int)
    ap.add_argument('--count', type=int)
    ap.add_argument('--out', type=Path, help='pack: the archive folder')
    ap.add_argument('--preset', default='veryslow', help='pack: x264 preset (lossless either way)')
    a = ap.parse_args()
    out = sys.stdout.buffer
    if a.cmd == 'join':
        res = join(a.capture, a.next)
        print(json.dumps(res))
        return 0 if res['ok'] else 1
    if is_native(a.capture):
        if a.cmd == 'meta':
            sys.stdout.write((a.capture / 'native.json').read_text())
        elif a.cmd == 'frames':
            native_frames(a.capture, a.v0, a.count, out)
            out.flush()
        else:
            sys.exit('already packed')
        return 0
    cap = Capture(a.capture)
    if a.cmd == 'pack':
        print(json.dumps(pack(cap, a.out, a.preset)))
        return 0
    if a.cmd == 'meta':
        json.dump(cap.meta(), sys.stdout)
        return 0
    for v in range(a.v0, a.v0 + a.count):
        out.write(cap.picture(v).tobytes())
    out.flush()
    return 0


if __name__ == '__main__':
    sys.exit(main())
