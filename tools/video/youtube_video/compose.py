"""Origin: <decomp>/tools/youtube_video/compose.py @ edcd99d9
Status: needs-config
Adapt: [tool.youtube_video] takes_dir / scripts_dir / title_prefix / labels / tick_hz_nominal /
audio_rate / field_size / python. The side bars are drawn by gamelook.py (a reference file:
one game's font and menu art, read from the port's exported assets): for another game write
a Look with the same methods (backdrop, panel, text, label, bullet, wrap, width, missing), or
one that draws with a host font. Untested on a second game.
Docs: `docs/FULL_RUN_PLAN.md 8.9` and the take names (gNN_...) below are the source project's;
the distilled version is knowledge/emulator/video_compare.md in this library.

compose.py - "Claude plays Extermination (PS2)": a captured window of a kept take
composed into the YouTube layout, one mathematically lossless .mkv master.

    python3 tools/youtube_video/compose.py g09_storage_boss \
        --capture build/youtube_video/capture/g09_storage_boss_13300_20620 \
        --start 3:43 --seconds 120 --out build/youtube_video/clip_g09_storage_boss.mkv \
        --stills 3:47,4:33,5:03,5:27

A clip over several takes (--clip parts.json, the takes in chain order) is one file: each
part's fields from its own capture or archive, each part's sound cut at its own marks and
joined with no padding at a join (only the clip's end is padded or trimmed to the video's
length); compose.json gives every part's sound offset against the picture. A whole take
captured with a tail (capture.py) is composed from its vsync 2 to n + 1: its tail field
n + 1 stands for the next take's black field 1 (fields.py join proves it).

Layout (2560x1440, 59.94 fps; docs/FULL_RUN_PLAN.md 8.9): the game picture fills the
height at 4:3 (1920x1440) in the middle: the Original profile's 512x448 picture
(fields.py: each field line-doubled at its own interlaced height), nearest
neighbour, no smoothing, no CRT effect, nothing drawn over it. The two 320-pixel
side bars carry the captions, drawn with the game's own font and menu art
(gamelook.py, read from the port's ignored assets/ at render time) on the status
screen's backdrop, one font pixel = 2x2 video pixels:
  left   the location's name, the objective, the events (newest first)
  right  the plan: Claude's notes for the moment (newest first)
Nothing else: no title, no clock, no bars over or under the picture.

--capture is a capture folder (capture.py) or its packed archive (fields.py pack).

The run recorded from the native port (--manifest port_native/MANIFEST.json, written by
port_run.py; the recording the video uses): every take's port archive in chain order, each
shown whole, one encoder pass, the master's frame f is the run's frame f; the captions of a
frame are those of the original take vsync its tick played (native.json frames[v][2]).

The whole run from PCSX2 (--manifest native/MANIFEST.json, written by base_run.py): every take's
archive in chain order, each shown from its vsync 2 to n + 1 (the last take, which has
no tail, to n), one encoder pass, so the master's frame f is chain vsync f + 2 (g01's
field 2); --window H:MM:SS SECONDS cuts a stretch of the master's time out of it (a test
across a join). Only the archives, the caption scripts and the port's
assets are read (no build/guided_play), so it runs on another computer
(FULL_RUN_PLAN 8.9 "Composing on another computer").

Sound: the capture's audio tap (the original's SPU2 output, 48 kHz s16 stereo),
cut at the same vsyncs as the picture with the tap's per-vsync marks, stored as
PCM. Video: FFV1 (or --codec x264rgb, about twice the size at this resolution), RGB, lossless.

Runs with a python that has Pillow and numpy (the system python3); the field
decoding runs in the decomp .venv (fields.py) and streams raw pictures.
Output is derived from the user's disc: build/ only, never committed.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))               # tools/video: videocfg
sys.path.insert(0, str(HERE))
import videocfg  # noqa: E402
import gamelook  # noqa: E402

_CFG = videocfg.tool('youtube_video')
ROOT = videocfg.root()
GP = videocfg.takes_dir()                          # the kept chain (chain.json): the recorder's own folder
# the caption scripts are the project's own text and live in the project, one <take>.json per take
SCRIPTS = videocfg.tool_path('youtube_video', 'scripts_dir', 'tools/youtube_video/scripts')
# the python that runs fields.py (it needs zstandard and the fork's client): [tool.youtube_video].python,
# else the project's .venv, else this interpreter
VENV_PY = (videocfg.tool_path('youtube_video', 'python', '') if _CFG.get('python') else
           ROOT / '.venv/bin/python' if (ROOT / '.venv/bin/python').exists() else Path(sys.executable))
FFMPEG = shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg'
FPS_NUM, FPS_DEN = videocfg.tick_fraction()        # the video's frame rate: one frame per field
# the nominal rate for clock <-> vsync conversions; script.py, base_run.py and the manifest use the
# same value (the source project used 59.94, not 60000/1001: keep one value everywhere)
TICK_HZ = videocfg.tick_hz_nominal()
RATE = int(_CFG.get('audio_rate', 48000))          # the SPU2 tap's sample rate
FW, FH = videocfg.field_size('youtube_video')      # one field (Extermination example: 512x224)
PW, PH = FW, 2 * FH                                # the line-doubled picture fields.py streams (512x448)
# the two small headers of the left bar and the title tag written into the master
LABEL_OBJECTIVE, LABEL_EVENTS = _CFG.get('labels', ['OBJECTIVE', 'EVENTS'])
TITLE_PREFIX = _CFG.get('title_prefix', 'Playthrough')     # Extermination example: "Claude plays Extermination (PS2)"
UNIT = 2                                       # video pixels per font pixel
MARGIN = 6                                     # units between a bar's edge and its boxes
INSET = 7                                      # units between a box's edge and its text
FRESH = 5 * TICK_HZ                            # an event keeps its full brightness this long
OLD = 0.62                                     # brightness of older events and notes
MAX_EVENTS = 6


def clock(seconds: float) -> str:
    s = int(seconds)
    return f'{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}'


def parse_time(text: str) -> float:
    return sum(float(x) * 60 ** i for i, x in enumerate(reversed(text.split(':'))))


def chain_offset(name: str) -> int:
    """vsyncs before the take in the one continuous recording (timeline.chain_offsets)."""
    total = 0
    for t in json.loads((GP / 'chain.json').read_text())['takes']:
        if t['name'] == name:
            return total
        s, e = (json.loads((GP / t['name'] / f).read_text()) for f in ('start.json', 'end.json'))
        total += e['vsync'] - s.get('vsync', 0)
    raise KeyError(name)


class Chrome:
    """The two side bars, drawn in units with the game's font and menu art; cached by visible state."""

    def __init__(self, script: dict, look: gamelook.Look, w: int, h: int, bar: int):
        self.s, self.look = script, look
        self.uw, self.uh, self.bar = w // UNIT, h // UNIT, bar // UNIT
        self.box_w = self.bar - 2 * MARGIN
        self.text_w = self.box_w - 2 * INSET
        self.base = look.backdrop(self.uw, self.uh, self.bar)
        self.cache: dict = {}
        texts = [x['text'] for k in ('objectives', 'locations', 'events', 'notes') for x in script[k]]
        bad = {t: look.missing(t) for t in texts if look.missing(t)}
        if bad:
            sys.exit('the game font has no glyph for: ' + '; '.join(f'{m} in "{t}"' for t, m in bad.items()))
        self.wrapped = {t: look.wrap(t, self.text_w) for t in texts}
        wide = [t for t, lines in self.wrapped.items()
                if any(look.width(' '.join(w for w, _ in ln)) > self.text_w for ln in lines)]
        if wide:
            sys.exit(f'a word is wider than the bar\'s {self.text_w} units in: {wide}')

    @staticmethod
    def _at(items: list, v: int):
        cur = None
        for it in items:
            if it['vsync'] <= v:
                cur = it
        return cur

    def state(self, v: int) -> tuple:
        obj = self._at(self.s['objectives'], v)
        loc = self._at(self.s['locations'], v)
        evs = tuple((i, v - e['vsync'] < FRESH) for i, e in enumerate(self.s['events']) if e['vsync'] <= v)
        notes = tuple(i for i, n in enumerate(self.s['notes']) if n['vsync'] <= v < n['until'])
        return (id(obj), id(loc), evs[-MAX_EVENTS:], notes)

    def _box(self, im, x, y, entries, bottom) -> int:
        """One message box holding `entries` ((text, brightness), newest first), as many as fit whole above
        `bottom`. Returns the y under the box."""
        look, lines = self.look, []
        for i, (text, dim) in enumerate(entries):
            add = [(ln, dim) for ln in self.wrapped[text]]
            gap = 8 if lines else 0
            if y + 2 * INSET + (len(lines) + len(add)) * gamelook.LINE + self._gaps(lines) + gap > bottom:
                break
            if lines:
                lines.append(None)
            lines += add
        if not lines:
            return y
        h = 2 * INSET + sum(8 if ln is None else gamelook.LINE for ln in lines) - 2
        look.panel(im, x, y, self.box_w, h)
        ty = y + INSET
        for ln in lines:
            if ln is None:
                ty += 8
                continue
            look.text(im, x + INSET, ty, ln[0], ln[1])
            ty += gamelook.LINE
        return y + h

    @staticmethod
    def _gaps(lines) -> int:
        return 8 * sum(1 for ln in lines if ln is None)

    def render(self, v: int) -> np.ndarray:
        key = self.state(v)
        hit = self.cache.get(key)
        if hit is not None:
            return hit
        look, im = self.look, self.base.copy()
        bottom = self.uh - 2 * MARGIN
        # left bar: the location's name, the objective, the events
        x, y = MARGIN, 14
        loc = self._at(self.s['locations'], v)
        line = ''
        for word in (loc['text'].upper().split() if loc else []) + [None]:
            if word is None or (line and (len(line) + 1 + len(word)) * 12 > self.box_w):
                look.label(im, x + 1, y, line, gamelook.NAME_BLUE, (12, 16))
                y += 19
                line = ''
            line = f'{line} {word}'.strip() if word else line
        y += 9
        obj = self._at(self.s['objectives'], v)
        if obj:
            look.bullet(im, x + 1, y)
            look.label(im, x + 10, y, LABEL_OBJECTIVE, gamelook.LABEL)
            y = self._box(im, x, y + 16, [(obj['text'], 1.0)], bottom) + 12
        evs = [(e['text'], 1.0 if v - e['vsync'] < FRESH else OLD)
               for e in self.s['events'] if e['vsync'] <= v][-MAX_EVENTS:][::-1]
        if evs:
            look.bullet(im, x + 1, y)
            look.label(im, x + 10, y, LABEL_EVENTS, gamelook.LABEL)
            self._box(im, x, y + 16, evs, bottom)
        # right bar: the plan, newest first, one box per note
        x, y = self.uw - self.bar + MARGIN, 14
        notes = [n for n in self.s['notes'] if n['vsync'] <= v < n['until']][::-1]
        for i, n in enumerate(notes):
            ny = self._box(im, x, y, [(n['text'], 1.0 if i == 0 else OLD)], bottom)
            if ny == y:
                break
            y = ny + 8
        arr = np.repeat(np.repeat(im, UNIT, axis=0), UNIT, axis=1)
        if len(self.cache) > 24:
            self.cache.pop(next(iter(self.cache)))
        self.cache[key] = arr
        return arr


def audio_slice(capture: Path, marks: dict, v0: int, n: int) -> tuple[bytes, dict]:
    """The tap's samples of take vsyncs v0 .. v0 + n, cut at the per-vsync marks (the end of the tap when the
    mark after the window is missing)."""
    with wave.open(str(capture / 'audio.wav'), 'rb') as w:
        assert w.getframerate() == RATE and w.getnchannels() == 2 and w.getsampwidth() == 2
        pcm = w.readframes(w.getnframes())
    s0, s1 = marks[str(v0)], marks.get(str(v0 + n))
    if s1 is None:
        s1 = len(pcm) // 4
    data = pcm[s0 * 4:s1 * 4]
    return data, dict(first_sample=s0, tap_samples=len(data) // 4, mark_after=str(v0 + n) in marks)


def video_samples(frames: int) -> int:
    return round(frames * RATE * FPS_DEN / FPS_NUM)


def manifest_parts(a) -> list:
    """The whole run from MANIFEST.json: every take's archive from its vsync 2 to n + 1 (the last to n), or the parts
    of it inside --window (chain time)."""
    doc = json.loads(a.manifest.read_text())
    if doc['totals']['missing'] or doc['totals'].get('partial'):
        sys.exit(f'the manifest misses takes: {doc["totals"]["missing"]} {doc["totals"].get("partial", [])}')
    port = doc.get('format') == 'yt-port-manifest/1'     # port_run.py: one process, no take-boundary tails
    parts, at = [], 0
    for t in doc['takes']:
        if port:
            n, first = t['frames'], 1
        else:
            n, first = (t['take_vsyncs'] if t.get('tail') else t['take_vsyncs'] - 1), 2
        parts.append(dict(take=t['take'], capture=a.manifest.parent / t['folder'], script=None, start=None,
                          from_vsync=first, seconds=None, frames=n, stills='', chain_frame=at, port=port))
        at += n
    if a.window:
        f0 = int(-(-parse_time(a.window[0]) * TICK_HZ // 1))
        f1 = f0 + int(round(float(a.window[1]) * TICK_HZ))
        cut = []
        for pt in parts:
            lo, hi = max(f0, pt['chain_frame']), min(f1, pt['chain_frame'] + pt['frames'])
            if lo < hi:
                cut.append(dict(pt, from_vsync=pt['from_vsync'] + lo - pt['chain_frame'], frames=hi - lo,
                                chain_frame=lo))
        if not cut:
            sys.exit(f'--window {a.window} is outside the run ({at} frames)')
        parts = cut
    return parts


def parts_of(a) -> list:
    """The clip's parts: one take window (the arguments), or --clip's list (several takes in chain order)."""
    if a.manifest:
        return manifest_parts(a)
    if a.clip:
        spec = json.loads(a.clip.read_text())
        return [dict(take=x['take'], capture=Path(x['capture']), script=Path(x['script']) if x.get('script') else None,
                     start=x.get('start'), from_vsync=x.get('from_vsync'), seconds=x.get('seconds'),
                     frames=x.get('frames'), stills=x.get('stills', '')) for x in spec['parts']]
    if not a.take or not a.capture:
        sys.exit('give a take and --capture, or --clip')
    return [dict(take=a.take, capture=a.capture, script=a.script, start=a.start, from_vsync=a.from_vsync,
                 seconds=a.seconds, frames=a.frames, stills=a.stills)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('take', nargs='?')
    ap.add_argument('--capture', type=Path)
    ap.add_argument('--clip', type=Path, help='a JSON {"parts": [{take, capture, from_vsync | start, frames | seconds, '
                    'stills}]}: several takes in chain order into one file')
    ap.add_argument('--manifest', type=Path, help='native/MANIFEST.json (base_run.py): the whole run, every take '
                    'in chain order')
    ap.add_argument('--window', nargs=2, metavar=('CHAIN_START', 'SECONDS'),
                    help="with --manifest: only this stretch of the master's time (H:MM:SS[.s] and a length)")
    ap.add_argument('--missing-scripts', choices=('stop', 'blank'), default='stop',
                    help='a take without a caption script: stop (default), or draw its bars empty (tests)')
    ap.add_argument('--script', type=Path, help='default <scripts_dir>/<take>.json')
    ap.add_argument('--start', help='take time M:SS (rounded up to a whole vsync), or --from-vsync')
    ap.add_argument('--from-vsync', type=int, help='the first take vsync (a whole take\'s capture starts at 1)')
    ap.add_argument('--seconds', type=float, help='the window\'s length (or --frames)')
    ap.add_argument('--frames', type=int, help='the window\'s length in vsyncs')
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--stills', default='', help='take times M:SS[.s], comma separated: PNGs of the composed frame')
    ap.add_argument('--stills-dir', type=Path, help='default: stills/ beside --out')
    ap.add_argument('--codec', choices=('ffv1', 'x264rgb'), default='ffv1')
    ap.add_argument('--preset', default='veryfast', help='x264 preset (lossless either way; slower = smaller)')
    ap.add_argument('--threads', type=int, default=4)
    ap.add_argument('--height', type=int, default=1440, help='video height; the width is 16:9, the picture 4:3')
    ap.add_argument('--assets', type=Path, default=gamelook.ASSETS, help="the port's exported assets/ (ignored)")
    a = ap.parse_args()

    H = a.height
    W = (H * 16 // 9 + 3) // 4 * 4
    PIC_W = H * 4 // 3 // 4 * 4
    PIC_X = (W - PIC_W) // 2
    look = gamelook.Look(a.assets)
    parts = parts_of(a)
    for pt in parts:
        pt['meta'] = json.loads(subprocess.run([str(VENV_PY), str(HERE / 'fields.py'), 'meta', str(pt['capture'])],
                                               check=True, capture_output=True).stdout)
        frames = {f[0]: f for f in pt['meta']['frames']}
        if (pt['start'] is None) == (pt['from_vsync'] is None):
            sys.exit(f'{pt["take"]}: give a start or a first vsync')
        v0 = pt['from_vsync'] if pt['from_vsync'] is not None else int(-(-parse_time(pt['start']) * TICK_HZ // 1))
        if (pt['seconds'] is None) == (pt['frames'] is None):
            sys.exit(f'{pt["take"]}: give seconds or frames')
        n = pt['frames'] if pt['frames'] is not None else int(round(pt['seconds'] * TICK_HZ))
        if v0 not in frames or v0 + n - 1 not in frames:
            sys.exit(f'{pt["take"]}: window {v0}..{v0 + n} not inside the capture {pt["meta"]["span"]}')
        # a port archive's frame v shows the original's take vsync frames[v][2] in the captions (the
        # captions are timed on the original); a capture's or a PCSX2 archive's frame is that vsync itself
        port = pt['meta'].get('format') == 'yt-port-native/1'
        pt.update(v0=v0, n=n, lines=frames, port=port,
                  caption_v=(lambda v, fr=frames: fr[v][2]) if port else (lambda v: v),
                  still_at={int(round(parse_time(t) * TICK_HZ)): t for t in pt['stills'].split(',') if t},
                  script_path=pt['script'] or SCRIPTS / f'{pt["take"]}.json')
    missing = [pt['take'] for pt in parts if not pt['script_path'].exists()]
    if missing and a.missing_scripts == 'stop':
        sys.exit(f'no caption script ({SCRIPTS}/<take>.json) for: {" ".join(missing)}')
    blank = dict(objectives=[], locations=[], events=[], notes=[])
    for pt in parts:
        # the bars are built one part at a time (each Chrome caches up to 25 whole canvases)
        pt['chrome'] = lambda pt=pt: Chrome(json.loads(pt['script_path'].read_text()) if pt['script_path'].exists()
                                            else blank, look, W, H, PIC_X)
    total = sum(pt['n'] for pt in parts)

    out = a.out.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    work = out.parent / (out.stem + '_work')
    work.mkdir(exist_ok=True)
    # Sound: each part's tap cut at its own marks, joined as they are (no padding at a join); only the end is
    # padded / trimmed so the sound is exactly as long as the video. Written part by part (the whole run's PCM is
    # 2.2 GB).
    ainfo, at, joined = [], 0, 0
    want = video_samples(total)
    wav = work / 'audio.wav'
    with wave.open(str(wav), 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        for pt in parts:
            data, info = audio_slice(pt['capture'], pt['meta']['marks'], pt['v0'], pt['n'])
            info.update(take=pt['take'], clip_sample=joined, video_sample=video_samples(at))
            info['offset_samples'] = info['clip_sample'] - info['video_sample']   # sound minus picture at its start
            keep = max(0, min(len(data) // 4, want - joined))
            w.writeframes(data[:keep * 4])
            joined += len(data) // 4
            at += pt['n']
            ainfo.append(info)
        end_adjust = want - joined
        if end_adjust > 0:
            w.writeframes(b'\0' * (4 * end_adjust))
    title = (a.take or ('the whole run' if a.manifest and not a.window else
                        ' to '.join(dict.fromkeys(pt['take'] for pt in parts))))
    vcodec = (['-c:v', 'libx264rgb', '-qp', '0', '-preset', a.preset] if a.codec == 'x264rgb'
              else ['-c:v', 'ffv1', '-level', '3', '-pix_fmt', 'bgr0', '-g', '1', '-slices', '16', '-slicecrc', '1'])
    enc = subprocess.Popen([FFMPEG, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}',
                            '-framerate', f'{FPS_NUM}/{FPS_DEN}', '-i', '-', '-i', str(wav), '-map', '0:v', '-map', '1:a',
                            *vcodec, '-threads', str(a.threads), '-c:a', 'pcm_s16le',
                            '-metadata', f'title={TITLE_PREFIX}: {title}', str(out)],
                           stdin=subprocess.PIPE)
    cols = ((np.arange(PIC_W) + 0.5) * PW / PIC_W).astype(np.intp)       # nearest neighbour both ways
    rows = ((np.arange(H) + 0.5) * PH / H).astype(np.intp)
    stills_dir = a.stills_dir.resolve() if a.stills_dir else out.parent / 'stills'
    t0 = time.monotonic()
    done = 0
    reps = []
    for pt in parts:
        v0, n, chrome = pt['v0'], pt['n'], pt['chrome']()
        src = subprocess.Popen([str(VENV_PY), str(HERE / 'fields.py'), 'frames', str(pt['capture']), '--from', str(v0),
                                '--count', str(n)], stdout=subprocess.PIPE)
        for i in range(n):
            v = v0 + i
            raw = src.stdout.read(PW * PH * 3)
            if len(raw) != PW * PH * 3:
                sys.exit(f'{pt["take"]}: fields.py ended at frame {i}')
            pic = np.frombuffer(raw, np.uint8).reshape(PH, PW, 3)
            canvas = chrome.render(pt['caption_v'](v)).copy()
            canvas[:, PIC_X:PIC_X + PIC_W] = pic[rows][:, cols]
            enc.stdin.write(canvas.tobytes())
            if v in pt['still_at']:
                stills_dir.mkdir(parents=True, exist_ok=True)
                stem = out.stem + (f'_{pt["take"]}' if a.clip or a.manifest else '')
                Image.fromarray(canvas).save(stills_dir / f'{stem}_{pt["still_at"][v].replace(":", "m")}.png')
            if (done + i) % 600 == 0:
                print(f'{done + i}/{total} frames, {(done + i) / max(time.monotonic() - t0, 1e-6):.1f} fps', flush=True)
        src.wait()
        done += n
        lines = pt['lines']
        # the chain vsync of the part's first frame (in the whole run, the master's frame f is chain vsync f + 2)
        start = (pt['chain_frame'] + (0 if pt['port'] else 2) if 'chain_frame' in pt
                 else chain_offset(pt['take']) + v0)
        reps.append(dict(take=pt['take'], take_vsyncs=[v0, v0 + n], frames=n,
                         chain_start=clock(start / TICK_HZ),
                         half_lines={str(k): sum(1 for i in range(n) if lines[v0 + i][1] == k)
                                     for k in (0, 1, None, 'full')}))
    enc.stdin.close()
    if enc.wait() != 0:
        sys.exit('ffmpeg failed')
    rep = dict(size=[W, H], picture=[PIC_X, 0, PIC_W, H], frames=total, parts=reps, audio=ainfo,
               audio_end_adjust=end_adjust, video_samples=want, codec=a.codec,
               seconds=round(time.monotonic() - t0, 1), bytes=out.stat().st_size)
    if not a.clip and not a.manifest:
        rep.update(take=a.take, take_vsyncs=reps[0]['take_vsyncs'], chain_start=reps[0]['chain_start'],
                   half_lines=reps[0]['half_lines'])
    (work / 'compose.json').write_text(json.dumps(rep, indent=1) + '\n')
    print(json.dumps(rep))
    return 0


if __name__ == '__main__':
    sys.exit(main())
