"""Origin: <decomp>/tools/youtube_video/port_run.py @ 59061b1e
Status: reference
Adapt: the METHOD carries over (one port process plays the whole kept chain; every displayed
frame streams through a FIFO; frames that are exactly a line-doubled field are stored as the
field, the rest as full pictures; the offline mix is cut at step boundaries; every tick is
checked against the recording while it records; stop rules; resume at a take boundary). What
is one port's: the EM_* environment switches, the playback-log columns (seg off ph cap af mv
step ...), the port's tools/watch_takes.py (chain, stitch, compare rule, card and drive-replay
setup), the fault-line patterns in pump(), and the audio rule "step n starts at sample
n * 4004 // 5" (800.8 samples a step at 48 kHz, NTSC). Paths, the field size, the tick rate and
the port binary come from ps2project.toml ([tool.youtube_video], tools/video/README.md). Uses
POSIX FIFOs, os.killpg and `nice`: macOS / Linux only. Not run from this library.
Docs: `FULL_RUN_PLAN 8.9` and the take names (gNN_...) below are the source project's; the
distilled version is knowledge/emulator/video_compare.md section 3.7 in this library.

port_run.py - the run video recorded from the NATIVE PORT: the whole kept chain of takes
played in the port (one process, one continuous run from the title, tick for tick on the
recording) and every displayed field kept, as per-take lossless archives that compose.py
renders (FULL_RUN_PLAN 8.9 "The base video from the port").

    python3 tools/youtube_video/port_run.py run [--port ../port-video] [--codec x264rgb]
    python3 tools/youtube_video/port_run.py run --fast-until SEG:OFF --steps 600 --out DIR   # a window
    python3 tools/youtube_video/port_run.py manifest [--out DIR]

How (no new game path: the port's own playback, tools/watch_takes.py's chain and switches):
  * the chain is stitched by the port's watch_takes.py (the same stitched.rec, drive-replay
    table, card folder and EM_TEST_CARD_FRESH as `watch_takes.py --check --root
    build/guided_play g01_title_newgame`), played with EM_INPUT_PLAY, headless, unpaced;
  * EM_REPLAY_CAPTURE_ALL=1 asks for one capture per main-loop step (title, movie, load and
    game steps: one per displayed field) and EM_CAPTURE_DISPLAY=1 makes the render target the
    512x448 display itself, so a capture is the Original profile's picture before any window
    scaling (a field frame: its 512x224 GS field line-doubled at its interlaced height, as the
    port's f_gsfield shows it; a frame the GPU draws, such as a movie or a page not yet in the
    GS model: as drawn into the display). The captures stream through a FIFO (24-bit BMPs;
    the field side files go to /dev/null), nothing raw touches the disk;
  * EM_REPLAY_AUDIO renders the port's mixer offline, 800.8 samples a step at 48 kHz, so
    step n's sound is samples af(n) .. af(n + 1) (the playback log's "af" column): sample
    aligned with the picture by construction.

Per take, build/youtube_video/port_native/<take>/:
  fields.mkv   every frame that is a line-doubled field, as its 512x224 field (lossless)
  full.mkv     every other frame (movies, the title, GPU pages), as its 512x448 picture
  native.json  frames [v, line, caption vsync, step]: v from 1, line 0 / 1 (the half line;
               the frame is fields.mkv's next picture) or "full" (full.mkv's next picture);
               caption vsync = the original take's vsync of the tick the step played (the
               captions are timed on the original); marks {v: first sample in audio.wav};
               the SHA-256 of the decoded fields / full streams and of the 512x448 pictures
  audio.wav    the take's port sound (48 kHz s16 stereo)
  port.json    the run's checks for the take: ticks compared / on the recording, steps,
               movie steps, faults
A frame is stored as a field only when the field line-doubled gives back its 512x448 picture
exactly (row 0 black for half line 1); fields.py decodes both streams back into the pictures
(their hash is checked after encoding). The lead-in (the boot to the title state the first take
starts from) is played but not kept.

The run stops (and kills only the port it started) on: a FAULT / fail-stop line, a tick off the
recording (position, heading, area: watch_takes.py's compare rule), the port's exit with an
error, or the disk below --min-free-gb. Log: build/youtube_video/port_log/<stamp>/.

Derived from the user's disc: build/ only, never committed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))               # tools/video: videocfg
import videocfg  # noqa: E402

_CFG = videocfg.tool('youtube_video')
ROOT = videocfg.root()
YT = videocfg.tool_path('youtube_video', 'out_dir', 'build/youtube_video')
GP = videocfg.takes_dir()                          # the kept chain (chain.json)
FFMPEG = shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg'
FPS = '%d/%d' % videocfg.tick_fraction()           # one frame per main-loop step (NTSC: 60000/1001)
TICK_HZ = videocfg.tick_hz_nominal()
RATE = int(_CFG.get('audio_rate', 48000))
_FW, _FH = videocfg.field_size('youtube_video')    # one field (Extermination example: 512x224)
W, H = _FW, 2 * _FH                                # the displayed picture: a field line-doubled
BMP = 54 + W * H * 3
PORT_BINARY = str(_CFG.get('port_binary', videocfg.value('video_compare', 'port_binary', 'build/extermination')))


def first_take() -> str:
    """The chain's first take (the source project named it in a constant)."""
    return json.loads((GP / 'chain.json').read_text())['takes'][0]['name']


def stamp() -> str:
    return time.strftime('%Y%m%d-%H%M%S')


class Log:
    def __init__(self, folder: Path):
        self.dir = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.f = open(folder / 'run.log', 'a')

    def __call__(self, msg: str) -> None:
        line = f'{time.strftime("%Y-%m-%d %H:%M:%S")} {msg}'
        print(line, flush=True)
        self.f.write(line + '\n')
        self.f.flush()


def free_gb(path: Path) -> float:
    return shutil.disk_usage(path).free / 1e9


class Encoder:
    """One lossless ffmpeg stream of raw RGB24 pictures, hashed as written (nice'd)."""

    def __init__(self, path: Path, w: int, h: int, codec: str, preset: str, threads: int):
        vc = (['-c:v', 'libx264rgb', '-qp', '0', '-preset', preset] if codec == 'x264rgb' else
              ['-c:v', 'ffv1', '-level', '3', '-g', '1', '-slices', '4', '-slicecrc', '1'])
        self.path, self.w, self.h, self.n = path, w, h, 0
        self.sha = hashlib.sha256()
        self.p = subprocess.Popen(['nice', '-n', '10', FFMPEG, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt',
                                   'rgb24', '-s', f'{w}x{h}', '-framerate', FPS, '-i', '-', *vc, '-threads',
                                   str(threads), str(path)], stdin=subprocess.PIPE)

    def write(self, raw: bytes) -> None:
        self.sha.update(raw)
        self.p.stdin.write(raw)
        self.n += 1

    def close(self) -> None:
        self.p.stdin.close()
        if self.p.wait() != 0:
            raise RuntimeError(f'ffmpeg failed on {self.path}')


def decoded_sha(path: Path) -> tuple[str, int]:
    h, n = hashlib.sha256(), 0
    dec = subprocess.Popen(['nice', '-n', '10', FFMPEG, '-v', 'error', '-i', str(path), '-f', 'rawvideo',
                            '-pix_fmt', 'rgb24', '-'], stdout=subprocess.PIPE)
    for block in iter(lambda: dec.stdout.read(1 << 22), b''):
        h.update(block)
        n += len(block)
    dec.wait()
    return h.hexdigest(), n


def split(pic: np.ndarray):
    """(line, 512x224 field) when the picture is a field line-doubled at its half line, else (None, None)."""
    if np.array_equal(pic[0::2], pic[1::2]):
        return 0, pic[0::2]
    if not pic[0].any() and np.array_equal(pic[1:H - 1:2], pic[2::2]):
        return 1, pic[1::2]
    return None, None


class TakeArchive:
    """One take's archive being written."""

    def __init__(self, take: str, out: Path, args):
        self.take, self.args = take, args
        self.tmp = out / f'.{take}.writing'
        if self.tmp.exists():
            shutil.rmtree(self.tmp)
        self.tmp.mkdir(parents=True)
        self.final = out / take
        self.fields = Encoder(self.tmp / 'fields.mkv', W, H // 2, args.codec, args.preset, args.threads)
        self.full = None
        self.frames, self.pics = [], hashlib.sha256()
        self.af0 = None
        self.af_end = None
        self.check = dict(ticks=0, exact=0, movie_steps=0, steps=0, overrun_steps=0, first_off=None)

    def add(self, pic: np.ndarray, cap_v: int, step: int, af: int) -> None:
        if self.af0 is None:
            self.af0 = af
        self.pics.update(pic.tobytes())
        line, fld = split(pic)
        if line is None:
            if self.full is None:
                self.full = Encoder(self.tmp / 'full.mkv', W, H, self.args.codec, self.args.preset, self.args.threads)
            self.full.write(pic.tobytes())
            line = 'full'
        else:
            self.fields.write(np.ascontiguousarray(fld).tobytes())
        self.frames.append([len(self.frames) + 1, line, cap_v, step, af - self.af0])

    def finish(self, wav: 'AudioSpool', partial: bool, log: Log) -> dict:
        self.fields.close()
        if self.full:
            self.full.close()
        streams = {}
        for enc in (self.fields, self.full):
            if enc is None or enc.n == 0:
                continue
            got, nbytes = decoded_sha(enc.path)
            if got != enc.sha.hexdigest() or nbytes != enc.n * enc.w * enc.h * 3:
                raise RuntimeError(f'{enc.path} does not decode to the pictures written')
            streams[enc.path.name] = dict(pictures=enc.n, sha256=got, bytes=enc.path.stat().st_size)
        if self.fields.n == 0:
            self.fields.path.unlink()
        # the take's sound: af(first step) .. af(first step of the next take)
        n = self.af_end - self.af0
        with open(self.tmp / 'audio.wav', 'wb') as dst:
            dst.write(wav_header(n))
            dst.write(wav.read(self.af0, self.af_end))
        frames = [[v, line, cv, st] for v, line, cv, st, _ in self.frames]
        meta = dict(format='yt-port-native/1', source='native port (Original profile, EM_CAPTURE_DISPLAY)',
                    take=self.take, base=0, span=[1, len(frames) + 1], frames=frames,
                    marks={str(v): a for v, _, _, _, a in self.frames} | {str(len(frames) + 1): n},
                    fields=len(frames), field_frames=self.fields.n, full_frames=self.full.n if self.full else 0,
                    streams=streams, pictures_sha256=self.pics.hexdigest(),
                    codec=(f'libx264rgb -qp 0 -preset {self.args.preset}' if self.args.codec == 'x264rgb'
                           else 'ffv1 level 3'), audio_samples=n, partial=partial)
        (self.tmp / 'native.json').write_text(json.dumps(meta) + '\n')
        (self.tmp / 'port.json').write_text(json.dumps(dict(take=self.take, frames=len(frames), **self.check,
                                                            partial=partial), indent=1) + '\n')
        if self.final.exists():
            raise RuntimeError(f'{self.final} exists: not overwritten')
        self.tmp.rename(self.final)
        size = sum(p.stat().st_size for p in self.final.iterdir())
        log(f'{self.take}: {len(frames)} frames ({self.fields.n} field, {meta["full_frames"]} full), '
            f'{len(frames) / TICK_HZ:.1f} s, {size / 1e6:.0f} MB, ticks {self.check["exact"]}/{self.check["ticks"]} '
            f'on the recording{" (PARTIAL)" if partial else ""}; disk free {free_gb(self.final):.1f} GB')
        return dict(take=self.take, frames=len(frames), bytes=size)


class AudioSpool:
    """The port's offline mix (EM_REPLAY_AUDIO, a FIFO here) spooled to one-minute chunk files as it comes,
    so a take's sound can be cut once its last step has played, and the chunks every finished take is past
    are deleted (the whole run's PCM never sits on the disk at once)."""

    CHUNK = RATE * 60                           # samples a chunk file

    def __init__(self, fifo: Path, folder: Path):
        self.fifo, self.dir = fifo, folder
        self.avail, self.eof, self.error = 0, False, None
        self.cv = threading.Condition()
        self.t = threading.Thread(target=self._pump, daemon=True)
        self.t.start()

    def _path(self, k: int) -> Path:
        return self.dir / f'spool_{k:05d}.pcm'

    def _pump(self) -> None:
        try:
            with open(self.fifo, 'rb', buffering=0) as f:
                head = b''
                while len(head) < 44:
                    block = f.read(44 - len(head))
                    if not block:
                        raise RuntimeError('the sound stream ended before its WAV header')
                    head += block
                if head[:4] != b'RIFF' or head[8:16] != b'WAVEfmt ':
                    raise RuntimeError('the sound stream is not a WAV')
                pend = b''
                while True:
                    block = f.read(1 << 16)
                    if not block:
                        break
                    pend += block
                    whole = len(pend) // 4 * 4
                    data, pend = pend[:whole], pend[whole:]
                    at = self.avail
                    while data:
                        k, o = divmod(at, self.CHUNK)
                        take = min(len(data) // 4, self.CHUNK - o)
                        with open(self._path(k), 'ab') as out:
                            out.write(data[:take * 4])
                        data, at = data[take * 4:], at + take
                    with self.cv:
                        self.avail = at
                        self.cv.notify_all()
        except Exception as e:                  # noqa: BLE001 - reported to the run
            self.error = str(e)
        with self.cv:
            self.eof = True
            self.cv.notify_all()

    def read(self, s0: int, s1: int) -> bytes:
        with self.cv:
            while self.avail < s1 and not self.eof:
                self.cv.wait(5)
            if self.avail < s1:
                raise RuntimeError(f'the sound ends at sample {self.avail}, before {s1} ({self.error or "end"})')
        out = []
        at = s0
        while at < s1:
            k, o = divmod(at, self.CHUNK)
            n = min(s1 - at, self.CHUNK - o)
            with open(self._path(k), 'rb') as f:
                f.seek(4 * o)
                out.append(f.read(4 * n))
            at += n
        return b''.join(out)

    def release(self, below: int) -> None:
        """Delete the chunk files wholly below sample `below` (their names are this spool's own)."""
        for p in sorted(self.dir.glob('spool_*.pcm')):
            if (int(p.stem.split('_')[1]) + 1) * self.CHUNK <= below:
                p.unlink()


def wav_header(frames: int) -> bytes:
    import struct
    data = frames * 4
    return (b'RIFF' + struct.pack('<I', 36 + data) + b'WAVEfmt ' + struct.pack('<IHHIIHH', 16, 1, 2, RATE, RATE * 4, 4, 16)
            + b'data' + struct.pack('<I', data))


class Recording:
    """The stitched recording's segments (watch_takes.compare's reference) and the take map."""

    def __init__(self, wt, rec: Path, names: list, marks: dict):
        self.segs = wt.segments(wt.parse(rec))
        self.where = {}
        for name in names:
            vs = wt.take_vsyncs(name)
            for k, idx in enumerate(marks.get(name, [])):
                if idx is not None and idx < len(marks['_pos']):
                    pos = marks['_pos'][idx]
                    if pos is not None:
                        self.where[tuple(pos)] = (name, vs[k] if k < len(vs) else vs[-1])

    def check(self, row: dict):
        """None when the tick is not compared, else (exact, detail) as watch_takes.compare."""
        seg, off = int(row['seg']), int(row['off'])
        if seg < 0 or seg >= len(self.segs) or off >= len(self.segs[seg]) or row['ph'] == 'T':
            return None
        want = self.segs[seg][off]
        away = math.dist([float(row[c]) for c in 'xyz'], [float(want[c]) for c in 'xyz'])
        turned = abs(math.remainder(float(row['yaw']) - float(want['yaw']), math.tau))
        same = away <= 0.01 and turned <= 0.001 and row['area'] == want['area'] and row['sub'] == want['sub']
        return same, f'segment {seg} offset {off}: {away:.3f} away, heading {turned:.4f} off, area {row["area"]}/{want["area"]}'


def read_capture(fd: int, proc) -> bytes:
    """One capture from the FIFO; short only when the port has exited and nothing more comes."""
    import select
    parts, got = [], 0
    while got < BMP:
        ready, _, _ = select.select([fd], [], [], 1.0)
        if not ready:
            if proc.poll() is not None:
                break
            continue
        block = os.read(fd, min(BMP - got, 1 << 20))
        if not block:
            break
        parts.append(block)
        got += len(block)
    return b''.join(parts)


class LogTail:
    """The port's playback log (EM_INPUT_RECORD), read as it is written."""

    def __init__(self, path: Path, cols: list, proc):
        self.path, self.cols, self.proc, self.f, self.buf = path, cols, proc, None, ''

    def next(self) -> dict | None:
        while True:
            if self.f is None and self.path.exists():
                self.f = open(self.path)
            if self.f is not None:
                line = self.f.readline()
                if line.endswith('\n'):
                    line, self.buf = self.buf + line, ''
                    if line.startswith('#'):
                        continue
                    return dict(zip(self.cols, line.split()))
                self.buf += line
            if self.proc.poll() is not None and self.f is not None:
                line = self.f.readline()
                if not line:
                    return None
                self.buf += line
                continue
            time.sleep(0.002)


def run(args) -> int:
    port = Path(args.port).resolve()
    sys.path.insert(0, str(port / 'tools'))
    import watch_takes as wt
    wt.use_root(GP)
    names = wt.chain(first_take())
    wt.refuse_mixing(names)
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    log = Log(Path(args.log_dir).resolve() / stamp())
    work = (YT / 'port_work' / log.dir.name).resolve()
    work.mkdir(parents=True)
    (work / 'card').mkdir()
    rec, played = work / 'stitched.rec', work / 'played.rec'
    marks: dict = {}
    ticks = wt.stitch(names, rec, args.ticks, marks)
    log(f'chain {names[0]} .. {names[-1]} ({len(names)} takes): {ticks} ticks; port {port} '
        f'({subprocess.run(["git", "-C", str(port), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()})')
    ref = Recording(wt, rec, names, marks)
    fifo = work / 'frames.fifo'
    os.mkfifo(fifo)
    for side in ('frames.fifo.gsfield', 'frames.fifo.present'):
        os.symlink('/dev/null', work / side)
    wav = work / 'audio.fifo'
    os.mkfifo(wav)
    (work / 'spool').mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith('EM_')}
    env.update(EM_INPUT_PLAY=str(rec), EM_INPUT_RECORD=str(played), EM_PS2_DISC_DRIVE_TIMING='1',
               EM_REPLAY_MAX_OVERRUN='3600', EM_TEST_MEMCARD_ROOT=str(work / 'card'),
               EM_TEST_CARD_FRESH=str(wt.fresh_until(names)), EM_HEADLESS='1', EM_UNCAPPED='1',
               EM_REPLAY_CAPTURE=str(fifo), EM_REPLAY_CAPTURE_ALL='1', EM_CAPTURE_DISPLAY='1',
               EM_REPLAY_AUDIO=str(wav))
    env.update(wt.drive_replay_env(names, work))
    if args.resume_from:
        # a later part of the run: fast-forward (no picture, same state: EM_FAST_UNTIL, the port's
        # test_fast_from proves it) to the take's first tick, then record from there
        if args.resume_from not in names:
            sys.exit(f'--resume-from {args.resume_from}: not a take of the chain')
        if (out / args.resume_from).exists():
            sys.exit(f'{out / args.resume_from} exists: move it away first')
        first = next(i for i in marks[args.resume_from] if i is not None)
        seg, off = marks['_pos'][first]
        env['EM_FAST_UNTIL'] = f'{seg}:{off}'
        log(f'resume from {args.resume_from}: EM_FAST_UNTIL={seg}:{off}')
    elif args.fast_until:
        env['EM_FAST_UNTIL'] = args.fast_until
    for item in args.env:
        k, v = item.split('=', 1)
        env[k] = v
    (log.dir / 'env.json').write_text(json.dumps({k: v for k, v in env.items() if k.startswith('EM_')}, indent=1))
    # the reader opens the FIFO first (non-blocking) and keeps a writer open, so the port's
    # per-capture open / close never shows the reader an end of file
    rfd = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
    wfd = os.open(fifo, os.O_WRONLY)
    os.set_blocking(rfd, True)
    spool = AudioSpool(wav, work / 'spool')
    portlog = open(log.dir / 'port.log', 'w')
    proc = subprocess.Popen([str(port / PORT_BINARY)], cwd=port, env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, start_new_session=True)
    log(f'port pid {proc.pid}; work {work}')
    (log.dir / 'port.pid').write_text(f'{proc.pid}\n')
    fault = []

    def pump():
        for raw in proc.stdout:
            line = raw.decode(errors='replace')
            if line.startswith('capture: wrote'):
                continue
            portlog.write(line)
            portlog.flush()
            if 'FAULT' in line or 'player stage worker' in line or ' fault code ' in line or \
                    line.startswith('chain page:') or 'fail-stop' in line:
                fault.append(line.strip())
            if line.startswith('replay:'):
                log('port: ' + line.strip()[:200])
    threading.Thread(target=pump, daemon=True).start()

    def stop_port(why: str) -> None:
        if proc.poll() is None:
            log(f'stopping the port ({why})')
            os.killpg(proc.pid, signal.SIGTERM)
            try:
                proc.wait(30)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)

    # A finished take is closed, verified (decoded, hashed) and cut from the sound in a thread while
    # the next take records; one at a time.
    done, fin = [], dict(thread=None, error=None)

    def finish(arch, partial):
        def work_():
            try:
                done.append(arch.finish(spool, partial, log))
                spool.release(arch.af_end)
            except Exception as e:      # noqa: BLE001 - stops the run
                fin['error'] = f'{arch.take}: {e}'
                log(f'FINISH FAILED {fin["error"]}')
        if fin['thread']:
            fin['thread'].join()
        fin['thread'] = threading.Thread(target=work_)
        fin['thread'].start()

    tail = LogTail(played, wt.COLS, proc)
    order = {n: i for i, n in enumerate(names)}
    cur, take, cap_v = None, None, 0
    lead, steps, reason, resume_at = 0, 0, None, None
    totals = dict(ticks=0, exact=0)
    t0 = time.monotonic()
    try:
        while True:
            row = tail.next()
            if row is None:
                break
            res = ref.check(row)
            if res is not None:
                totals['ticks'] += 1
                totals['exact'] += res[0]
                if cur:
                    cur.check['ticks'] += 1
                    cur.check['exact'] += res[0]
                if not res[0]:
                    reason = f'a tick off the recording: {res[1]}'
                    if cur and cur.check['first_off'] is None:
                        cur.check['first_off'] = res[1]
                    break
            if fault:
                reason = f'fault: {fault[0][:200]}'
                break
            if fin['error']:
                reason = f'finishing a take failed: {fin["error"]}'
                break
            if int(row['cap']) < 0:
                if int(row['step']) % 6000 == 0 and int(row['af']) >= 0:
                    spool.release(int(row['af']))   # the fast phase's sound is not kept
                continue                    # no capture asked at this step (the fast phase)
            data = read_capture(rfd, proc)
            if len(data) != BMP:
                if proc.poll() is not None:
                    break                   # the last step's capture: the run quit before writing it
                reason = f'the capture stream ended early ({len(data)} bytes)'
                break
            if data[:2] != b'BM' or int.from_bytes(data[18:22], 'little') != W or \
                    int.from_bytes(data[22:26], 'little') != H:
                reason = f'a capture that is not a {W}x{H} BMP (EM_CAPTURE_DISPLAY not in effect?)'
                break
            pic = np.frombuffer(data, np.uint8, offset=54).reshape(H, W, 3)[::-1, :, ::-1]
            steps += 1
            seg, off = int(row['seg']), int(row['off'])
            hit = ref.where.get((seg, off)) if row['mv'] == '0' else None
            if hit and (take is None or order[hit[0]] > order[take]):
                if cur:
                    cur.af_end = int(row['af'])
                    finish(cur, False)
                    cur = None
                    if free_gb(out) < args.min_free_gb + args.boundary_margin_gb:
                        # stop cleanly at a take boundary: the next part starts here (--resume-from)
                        resume_at = hit[0]
                        reason = (f'disk free {free_gb(out):.1f} GB is below {args.min_free_gb} + '
                                  f'{args.boundary_margin_gb} GB at the start of {hit[0]}: part done')
                        break
                if take is None:
                    spool.release(int(row['af']))   # the lead-in's / fast phase's sound is not kept
                take = hit[0]
                cur = TakeArchive(take, out, args)
            if hit and hit[0] == take:
                cap_v = hit[1]
            elif cur:
                cap_v += 1                  # a movie or overrun step: the captions run on
            if cur is None:
                lead += 1
                continue
            cur.check['steps'] += 1
            cur.check['movie_steps'] += row['mv'] != '0'
            cur.add(np.ascontiguousarray(pic), cap_v, int(row['step']), int(row['af']))
            if args.steps and sum(d['frames'] for d in done) + len(cur.frames) >= args.steps:
                reason = 'window done'
                break
            if steps % 3000 == 0:
                rate = steps / (time.monotonic() - t0)
                log(f'{steps} frames ({take}, {len(cur.frames)} in it), {rate:.0f} fps, ticks '
                    f'{totals["exact"]}/{totals["ticks"]} on the recording, disk free {free_gb(out):.1f} GB')
                if free_gb(out) < args.min_free_gb:
                    reason = f'disk free below {args.min_free_gb} GB inside {take}'
                    resume_at = take
                    break
    finally:
        os.close(wfd)
        if reason:
            stop_port(reason)
        code = proc.wait()
        os.close(rfd)
    if fin['thread']:
        fin['thread'].join()
    if cur and len(cur.frames):
        # the sound to the last kept step's end: step n's samples end at af(n + 1) = (n + 1) * 4004 // 5
        # (em_replay_audio.h), pulled at the next step
        cur.af_end = (cur.frames[-1][3] + 1) * 4004 // 5
        finish(cur, reason not in (None, 'window done'))
        fin['thread'].join()
    ok = reason in (None, 'window done') and (code == 0 or reason == 'window done') and not fin['error']
    summary = dict(ok=ok, reason=reason, resume_from=resume_at, port_exit=code, lead_in_steps=lead,
                   frames=steps - lead, ticks=totals['ticks'], exact=totals['exact'], takes=done,
                   seconds=round(time.monotonic() - t0), work=str(work), fault=fault[:3], finish_error=fin['error'])
    (log.dir / 'summary.json').write_text(json.dumps(summary, indent=1) + '\n')
    log(f'END {"OK" if ok else "STOPPED"}: {reason or "recording used up"}; port exit {code}; ticks '
        f'{totals["exact"]}/{totals["ticks"]} on the recording; {steps - lead} frames kept, {lead} lead-in'
        + (f'; the next part: --resume-from {resume_at}' if resume_at else ''))
    spool.release(1 << 62)                  # the spool's own chunk files
    return 0 if ok else 1


def manifest(args) -> int:
    out = Path(args.out).resolve()
    names = [t['name'] for t in json.loads((GP / 'chain.json').read_text())['takes']]
    takes, total_f, total_b, missing = [], 0, 0, []
    at, prev = 0, None
    for name in names:
        d = out / name
        if not (d / 'native.json').exists():
            missing.append(name)
            takes.append(dict(take=name, missing=True))
            prev = takes[-1]
            continue
        meta = json.loads((d / 'native.json').read_text())
        chk = json.loads((d / 'port.json').read_text())
        size = sum(p.stat().st_size for p in d.iterdir())
        takes.append(dict(take=name, folder=name, kind='port', frames=meta['fields'],
                          seconds=round(meta['fields'] / TICK_HZ, 3), chain_frame=at,
                          chain_start=f'{int(at / TICK_HZ) // 3600}:{int(at / TICK_HZ) // 60 % 60:02d}:'
                                      f'{int(at / TICK_HZ) % 60:02d}',
                          field_frames=meta['field_frames'], full_frames=meta['full_frames'], bytes=size,
                          check=f'{chk["exact"]}/{chk["ticks"]} ticks on the recording', partial=meta['partial'],
                          pictures_sha256=meta['pictures_sha256']))
        # the join with the previous take: one process, so its first step must follow the previous take's last
        # step, and its sound must start where that take's ended (step n's first sample is n * 4004 // 5)
        f0, fl = meta['frames'][0], meta['frames'][-1]
        with open(d / 'audio.wav', 'rb') as w:
            w.seek(40)
            wav_samples = int.from_bytes(w.read(4), 'little') // 4
        own = dict(first_step=f0[3], last_step=fl[3], steps_contiguous=fl[3] - f0[3] + 1 == len(meta['frames']),
                   sound=wav_samples == meta['audio_samples'] == (fl[3] + 1) * 4004 // 5 - f0[3] * 4004 // 5)
        join = None
        if prev and not prev.get('missing'):
            join = dict(previous=prev['take'], step_follows=f0[3] == prev['last_step'] + 1,
                        sound_follows=f0[3] * 4004 // 5 == (prev['last_step'] + 1) * 4004 // 5)
            join['ok'] = join['step_follows'] and join['sound_follows']
        takes[-1].update(first_step=f0[3], last_step=fl[3], contiguous=own['steps_contiguous'] and own['sound'],
                         join_previous=join)
        prev = takes[-1]
        at += meta['fields']
        total_f += meta['fields']
        total_b += size
    secs = total_f / TICK_HZ
    doc = dict(format='yt-port-manifest/1', fps=FPS, tick_hz=TICK_HZ,
               note='The guided chain played in the native port (Original profile), one continuous run from the '
                    'title; per take: fields.mkv / full.mkv (lossless), native.json, audio.wav, port.json. Master '
                    'frame f = the run\'s frame f (no take-boundary tails: one process). Derived from the user\'s '
                    'disc: never committed or published.',
               takes=takes, totals=dict(frames=total_f, seconds=round(secs, 3),
                                        duration=f'{int(secs) // 3600}:{int(secs) // 60 % 60:02d}:{int(secs) % 60:02d}',
                                        bytes=total_b, missing=missing,
                                        joins_ok=all(t['join_previous']['ok'] for t in takes if t.get('join_previous')),
                                        takes_contiguous=all(t['contiguous'] for t in takes if not t.get('missing')),
                                        partial=[t['take'] for t in takes if t.get('partial')]))
    (out / 'MANIFEST.json').write_text(json.dumps(doc, indent=1) + '\n')
    print(json.dumps(doc['totals']))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=('run', 'manifest'))
    ap.add_argument('--port', default=str(videocfg.port_dir('youtube_video')), help='the port checkout (built)')
    ap.add_argument('--out', default=str(YT / 'port_native'))
    ap.add_argument('--log-dir', default=str(YT / 'port_log'))
    ap.add_argument('--codec', choices=('x264rgb', 'ffv1'), default='x264rgb')
    ap.add_argument('--preset', default='veryslow', help='x264 preset (lossless either way)')
    ap.add_argument('--threads', type=int, default=3)
    ap.add_argument('--ticks', type=int, help='play only the chain\'s first N game ticks')
    ap.add_argument('--fast-until', help='SEG:OFF: fast-forward there first (EM_FAST_UNTIL; a window test)')
    ap.add_argument('--steps', type=int, help='stop after this many kept frames (a window test)')
    ap.add_argument('--min-free-gb', type=float, default=12.0, help='stop inside a take below this')
    ap.add_argument('--boundary-margin-gb', type=float, default=2.0,
                    help='stop at a take boundary when the disk has less than min + this free')
    ap.add_argument('--resume-from', metavar='TAKE', help='a later part: fast-forward to this take and record '
                    'from it (after a part stopped for disk space)')
    ap.add_argument('--keep-work', action='store_true')
    ap.add_argument('--env', action='append', default=[], metavar='NAME=VALUE')
    a = ap.parse_args()
    videocfg.require('youtube_video port_run')
    return run(a) if a.cmd == 'run' else manifest(a)


if __name__ == '__main__':
    sys.exit(main())
