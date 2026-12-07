"""Origin: <decomp>/tools/video_compare/native.py @ 59061b1e
Status: reference
Adapt: this is the port-side half and it speaks one port's protocol: the EM_* environment
switches (input play / record, capture FIFO, offline audio), the BMP + .gsfield + .present
capture stream and the port's log lines. Keep the method (headless, uncapped, frames through
a FIFO, the mixer rendered offline per tick, the playback log as the aligned record) and
rewrite run() and FifoReader against your port. Paths and sizes come from
[tool.video_compare] (port_dir, port_binary, field_size).
Docs: `docs/...` paths below name the source repo's documents; the distilled version is
knowledge/emulator/video_compare.md in this library.

native.py - play an EMREC recording on the native port (headless) and keep
its frames and audio for the video comparison.  docs/VIDEO_COMPARE.md.

The port (../extermination-port, src/game/em_replay.c) replays the recording
with EM_INPUT_PLAY, writes its playback log with EM_INPUT_RECORD, requests a
frame capture at every captured tick (EM_REPLAY_CAPTURE, a FIFO here: the
24-bit BMP of the headless Metal target streams through it, nothing large
touches the disk) and renders its mixer offline into a WAV
(EM_REPLAY_AUDIO).

A capture of a frame that shows a GS field (every world frame of the
Original profile since the port's chain step GSFRAME) also writes the field
itself to <capture path>.gsfield (512x224x4 bytes, R G B A) and then, since
the port's presentation step (field choice (a) and the screen-position option (a), port
5836a37), <capture path>.present: a short text file with the field's
XYOFFSET_1 and the constants the port's f_gsfield shader placed it with
(the game rectangle's origin, 512 / width and 448 / height, the shift in
pixels and lines with the field's line added, since port 0eea8b5
the overlay pass's viewport, which moves with the field's line, then
BGCOLOR; port em_gfx_metal.m
gsw_complete / gsw_write_field: the BMP is written and closed first, then
the field, then the .present, on the same thread).  Here both paths are
symlinks to the same FIFO, so each capture arrives as BMP [field .present]
in one ordered stream: no file is overwritten, nothing can race.  A BMP is
recognised by its 54-byte header (identical for every capture of a run);
the item after a BMP is its field, the item after a field its .present
(which must start "xyoffset ").  After the run the parsed sequence is
checked against the port's "capture: wrote ..." log lines, and every
.present's XYOFFSET_1 against the one logged with its field.

The presented frame (the port's em_gs_display.h mapping, the same float32
expression as f_gsfield and the port's tools/check_present_capture.py): the
frame pixel (i, j) inside the game rectangle shows display position
x = (i + 0.5 - origin_x) * scale_x - shift_x, y = (j + 0.5 - origin_y) *
scale_y - shift_y, i.e. field pixel (floor(x), floor(y) >> 1) when
0 <= x < 512 and 0 <= y < 448, else BGCOLOR.  Each field row covers two of
the 448 lines; a field drawn with the half-line draw offset sits one line
lower (its .present shift includes that line).  The frame pixels that show
field pixel (fx, fy) are its footprint.

Each capture is reduced to the comparison frame:
  gs    (default) a 512x224 field, like with like with the PS2 side's GS
        field.  Where the port wrote the field, the frame is that exact
        field; field pixels whose footprint the port's overlay pass drew
        over (letterbox bands, subtitles, fades, HUD: GPU-drawn after the
        field, not in it) are the presented frame averaged over the
        footprint (a box filter, so thin glyph strokes keep their weight).
        A footprint pixel within 1e-3 of a texel edge may show either
        neighbour (GPU rounding, as check_present_capture.py accepts); that
        alone is not counted as overlay.  Frames without a field (the
        status-screen pages, loads) are the presented frame
        box-averaged over the footprints of the default placement (shift 0,
        line 0): no .present exists for them, so a run whose .present files
        show another placement (a non-default screen position) is reported.
        The screen-position shift moves the picture in the window, not the
        field: the comparison frame stays the field (the PS2 side's is its
        GS field, which DISPLAY does not move either); field pixels cropped
        out of the window keep the exact field.
        (Until 2026-10-09 overlay pixels and field-less frames took one
        presented pixel at each field pixel's centre, which dropped thin
        glyph strokes; before that, the left/top edge, which duplicated
        about half the rows and columns.)
  area  the 4:3 game rect box-averaged to 640x480 (smoother; the presented
        frame at a higher resolution than the GS field; fields not used).
frames.json lists, per capture, whether it had a field, its line and
placement, and the fraction of its field pixels the overlay covered.

Runs with any python3 that has numpy.  Output is local and ignored
(build/video_compare/...).
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import shutil
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))               # tools/video: videocfg
sys.path.insert(0, str(HERE))
import videocfg  # noqa: E402
import emrec  # noqa: E402

ROOT = videocfg.root()
DEFAULT_PORT = videocfg.port_dir()                 # [tool.video_compare].port_dir
# the port's executable inside its checkout (Extermination example: build/extermination)
PORT_BINARY = videocfg.value("video_compare", "port_binary", "build/extermination")
GS_W, GS_H = videocfg.field_size()                 # one GS field (Extermination example: 512x224)


def game_rect(w: int, h: int):
    """The port's 4:3 viewport inside its target (em_gfx_metal.m)."""
    vw, vh, vx, vy = float(w), float(h), 0.0, 0.0
    if w * 3.0 >= h * 4.0:
        vw = h * 4.0 / 3.0
        vx = (w - vw) * 0.5
    else:
        vh = w * 3.0 / 4.0
        vy = (h - vh) * 0.5
    return vx, vy, vw, vh


FIELD_BYTES = GS_W * GS_H * 4
BMP_HEADER = 54
DISPLAY_LINES = 2 * GS_H     # the port's EM_GS_DISPLAY_LINES (DH + 1); 448 for a 224-line field
EDGE = 1e-3                  # check_present_capture.py: GPU rounding at a texel edge


def bmp_rgb(data: bytes):
    """The port's 24-bit bottom-up BMP as a top-down RGB array (a view)."""
    import numpy as np
    if data[:2] != b"BM":
        raise ValueError("not a BMP")
    off, = struct.unpack_from("<I", data, 10)
    w, h = struct.unpack_from("<ii", data, 18)
    stride = (w * 3 + 3) & ~3
    img = np.frombuffer(data, dtype=np.uint8, count=stride * h, offset=off).reshape(h, stride)
    return img[::-1, :w * 3].reshape(h, w, 3)[:, :, ::-1]


def parse_present(data: bytes) -> dict:
    """<capture>.present (port em_gfx_metal.m gsw_write_field) -> its values,
    float32 as the shader holds them, plus the field's line from XYOFFSET_1
    (OFY whole: 0, half: 1; em_gs_field_line)."""
    import numpy as np
    v: dict = {}
    for line in data.decode("ascii").splitlines():
        k, *rest = line.split()
        v[k] = rest
    keys = ["bg", "origin", "scale", "shift", "xyoffset"]
    if sorted(v) not in (keys, sorted(keys + ["overlay"])):
        raise ValueError(f"unexpected .present keys {sorted(v)}")
    xy = int(v["xyoffset"][0], 16)
    line = {0: 0, 8: 1}.get((xy >> 32) & 0xF)
    if line is None:
        raise ValueError(f"XYOFFSET_1 {xy:016x}: OFY neither a whole nor a half line")
    f32 = lambda key: tuple(np.float32(float(t)) for t in v[key])   # noqa: E731
    return {"xyoffset": xy, "line": line, "origin": f32("origin"), "scale": f32("scale"),
            "shift": f32("shift"), "bg": tuple(round(float(t) * 255) for t in v["bg"])}


def default_present(w: int, h: int) -> dict:
    """The placement of a frame without a field: the frame's game rect, the
    default position (shift 0), line 0 (see the module docstring)."""
    import numpy as np
    vx, vy, vw, vh = game_rect(w, h)
    return {"xyoffset": None, "line": 0, "origin": (np.float32(vx), np.float32(vy)),
            "scale": (np.float32(GS_W / vw), np.float32(DISPLAY_LINES / vh)),
            "shift": (np.float32(0.0), np.float32(0.0)), "bg": None}


def footprint_axis(n: int, origin, scale, shift, size: int, halve: bool):
    """Per frame column (or row): the field column (row) it shows, -1 for
    none, at the sample position and at +-EDGE (the shader's float32
    expression; rows: the display line >> 1)."""
    import numpy as np
    i = np.arange(n, dtype=np.float32)
    rect_len = float(size) / float(scale)
    inside = (i + 0.5 >= float(origin)) & (i + 0.5 < float(origin) + rect_len)
    pos = ((i + np.float32(0.5) - origin) * scale - shift).astype(np.float32)
    out = []
    for d in (0.0, -EDGE, EDGE):
        q = pos + np.float32(d)
        ok = inside & (q >= 0) & (q < size)
        idx = np.floor(np.where(ok, q, 0)).astype(np.int64)
        if halve:
            idx >>= 1
        out.append(np.where(ok, idx, -1))
    return out


def group_sum(a, idx, n: int, axis: int):
    """Sum a over the frame positions mapped to each of n field positions
    (idx: per position along axis, -1 for none; the mapped positions are
    contiguous and non-decreasing, as a placement gives).  -> (sums with
    axis of length n, counts)."""
    import numpy as np
    pos = np.nonzero(idx >= 0)[0]
    shape = list(a.shape)
    shape[axis] = n
    out = np.zeros(shape, dtype=np.float64)
    cnt = np.zeros(n, dtype=np.int64)
    if not len(pos):
        return out, cnt
    lo, hi = int(pos[0]), int(pos[-1]) + 1
    vals = idx[lo:hi]
    if hi - lo != len(pos) or np.any(np.diff(vals) < 0):
        raise ValueError("a footprint is not contiguous")
    uniq, starts = np.unique(vals, return_index=True)
    part = np.take(a, np.arange(lo, hi), axis=axis)
    sums = np.add.reduceat(part, starts, axis=axis)
    sl = [slice(None)] * a.ndim
    sl[axis] = uniq
    out[tuple(sl)] = sums
    cnt[uniq] = np.diff(np.append(starts, hi - lo))
    return out, cnt


def box_field(img, cols, rows):
    """The presented frame averaged over each field pixel's footprint ->
    (512x224x3 float means, 224x512 pixel counts)."""
    import numpy as np
    s, rc = group_sum(img.astype(np.float64), rows, GS_H, 0)
    s, cc = group_sum(s, cols, GS_W, 1)
    n = rc[:, None] * cc[None, :]
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = s / np.maximum(n, 1)[:, :, None]
    return mean, n


def bmp_to_frame(data: bytes, sampling: str, field: bytes | None = None, present: bytes | None = None):
    """-> (frame, info dict).  See the module docstring."""
    import numpy as np
    img = bmp_rgb(data)
    h, w, _ = img.shape
    if sampling == "gs":
        pl = parse_present(present) if field is not None else default_present(w, h)
        vx, vy, vw, vh = game_rect(w, h)
        if field is not None:
            ref = default_present(w, h)
            if (pl["origin"] != ref["origin"]) or (pl["scale"] != ref["scale"]):
                raise ValueError(f".present origin {pl['origin']} / scale {pl['scale']} is not the "
                                 f"{w}x{h} frame's game rect {ref['origin']} / {ref['scale']}")
        cols = footprint_axis(w, pl["origin"][0], pl["scale"][0], pl["shift"][0], GS_W, False)
        rows = footprint_axis(h, pl["origin"][1], pl["scale"][1], pl["shift"][1], DISPLAY_LINES, True)
        mean, count = box_field(img, cols[0], rows[0])
        boxed = np.clip(np.floor(mean + 0.5), 0, 255).astype(np.uint8)
        info = {"line": pl["line"], "shift": [float(pl["shift"][0]), float(pl["shift"][1]) - pl["line"]],
                "xyoffset": pl["xyoffset"]}
        if field is None:
            return boxed, info
        exact = np.frombuffer(field, dtype=np.uint8).reshape(GS_H, GS_W, 4)[:, :, :3]
        # a frame pixel is the field's when it equals the field pixel it
        # shows (or, within EDGE of a texel edge, its neighbour's)
        ok = np.zeros((h, w), dtype=bool)
        for c, r in ((0, 0), (1, 0), (2, 0), (0, 1), (0, 2)):
            ci, ri = cols[c], rows[r]
            valid = (ri[:, None] >= 0) & (ci[None, :] >= 0)
            want = exact[np.maximum(ri, 0)][:, np.maximum(ci, 0)]
            ok |= valid & (img == want).all(axis=2)
        bad, _ = box_field((~ok).astype(np.float64)[:, :, None], cols[0], rows[0])
        over = (bad[:, :, 0] > 0) & (count > 0)
        out = exact.copy()
        out[over] = boxed[over]
        info["overlay"] = float(over.mean())
        return out, info
    vx, vy, vw, vh = game_rect(w, h)
    x0, y0, rw, rh = int(round(vx)), int(round(vy)), int(round(vw)), int(round(vh))
    rect = img[y0:y0 + rh, x0:x0 + rw].astype(np.float32)
    fy, fx = rh // 480, rw // 640
    if fy >= 1 and fx >= 1 and rh % 480 == 0 and rw % 640 == 0:
        out = rect.reshape(480, fy, 640, fx, 3).mean(axis=(1, 3))
    else:
        ys = (np.arange(480) * rh // 480)
        xs = (np.arange(640) * rw // 640)
        out = rect[ys][:, xs]
    return np.clip(out + 0.5, 0, 255).astype(np.uint8), {}


class FifoReader(threading.Thread):
    """Reads the port's captures from the FIFO as one stream: each BMP, then
    (for a field frame) its 512x224 field and its .present, which the port
    writes through the <fifo>.gsfield and <fifo>.present symlinks after
    closing the BMP.  The reader keeps its end open and holds a dummy write
    end, so the port's open/write/close per file never meets a closed reader
    (nothing is lost between two writes).  A BMP is cut from the stream by
    its own size field; an item whose first 54 bytes equal the run's BMP
    header is the next BMP, else it is the pending BMP's field
    (FIELD_BYTES) or, after the field, its .present (text up to its "bg"
    line)."""

    def __init__(self, fifo: Path, frames: Path, sampling: str):
        super().__init__(daemon=True)
        self.fifo, self.frames, self.sampling = fifo, frames, sampling
        self.count = 0
        self.has_field: list[bool] = []
        self.xyoffset: list[int | None] = []
        self.info: dict[int, dict] = {}
        self.errors: list[str] = []
        self.pool = cf.ThreadPoolExecutor(max_workers=4)
        self.futures: list = []
        self.rfd = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
        self.wfd = os.open(fifo, os.O_WRONLY)
        os.set_blocking(self.rfd, True)
        self.stream = os.fdopen(self.rfd, "rb", buffering=1 << 20, closefd=False)

    def _read(self, n: int) -> bytes:
        return self.stream.read(n) or b""      # blocks until n bytes or the end

    def _emit(self, item: dict) -> None:
        idx = self.count
        self.count += 1
        field, present = item.get("field"), item.get("present")
        self.has_field.append(field is not None)
        xy = None
        if present is not None:
            first = present.split(b"\n", 1)[0].split()
            xy = int(first[1], 16) if len(first) == 2 and first[0] == b"xyoffset" else None
        self.xyoffset.append(xy)
        if field is not None and present is None:
            self.errors.append(f"frame {idx}: a field without its .present")
        self.futures.append(self.pool.submit(self._convert, idx, item["bmp"], field, present))
        while sum(1 for x in self.futures[-16:] if not x.done()) >= 12:
            time.sleep(0.002)          # back-pressure: keep memory bounded

    def run(self) -> None:
        header = pending = None
        while True:
            head = self._read(BMP_HEADER)
            if len(head) < BMP_HEADER:
                if head:
                    self.errors.append(f"stream ended inside an item after frame {self.count}")
                break
            if header is None or head == header:
                if head[:2] != b"BM":
                    self.errors.append(f"stream lost sync after frame {self.count}")
                    break
                header = head
                if pending is not None:
                    self._emit(pending)
                size, = struct.unpack_from("<I", head, 2)
                data = head + self._read(size - BMP_HEADER)
                if len(data) < size:
                    self.errors.append(f"frame {self.count} truncated")
                    pending = None
                    break
                pending = {"bmp": data}
            elif pending is None:
                self.errors.append(f"an item without its BMP after frame {self.count}")
                break
            elif "field" not in pending:
                rest = self._read(FIELD_BYTES - BMP_HEADER)
                if len(rest) < FIELD_BYTES - BMP_HEADER:
                    self.errors.append(f"field of frame {self.count} truncated")
                    break
                pending["field"] = head + rest
            elif "present" not in pending and head.startswith(b"xyoffset "):
                buf = head
                while not (buf.endswith(b"\n") and any(ln.startswith(b"bg ") for ln in buf.split(b"\n"))):
                    ln = self.stream.readline()
                    if not ln:
                        break
                    buf += ln
                if not buf.endswith(b"\n") or not buf.split(b"\n")[-2].startswith(b"bg "):
                    self.errors.append(f".present of frame {self.count} truncated or not ending at its bg line")
                    break
                pending["present"] = buf
            else:
                self.errors.append(f"an unexpected item after frame {self.count}'s field and .present")
                break
        if pending is not None:
            self._emit(pending)

    def _convert(self, idx: int, data: bytes, field: bytes | None, present: bytes | None) -> None:
        try:
            frame, info = bmp_to_frame(data, self.sampling, field, present)
            info["uniform"] = emrec.uniform_rgb(frame)
            emrec.write_png(self.frames / f"{idx:06d}.png", frame)
            self.info[idx] = info
        except Exception as exc:          # noqa: BLE001
            self.errors.append(f"frame {idx}: {exc}")

    def finish(self) -> None:
        """After the port has exited: drop the dummy writer, drain, join."""
        os.close(self.wfd)
        self.join(timeout=60)
        self.stream.close()
        os.close(self.rfd)
        for fut in self.futures:
            fut.result()
        self.pool.shutdown()


def logged_captures(log: Path, fifo: Path) -> tuple[list[bool], list[int | None], list[str]]:
    """The port's own record of what it wrote into the FIFO, in order:
    per BMP, whether a field followed and the XYOFFSET_1 logged with it
    (port log 'capture: wrote ...'; the .present is not logged)."""
    seq: list[bool] = []
    xys: list[int | None] = []
    errs: list[str] = []
    bmp, fld = f"capture: wrote {fifo} (", f"capture: wrote {fifo}.gsfield ("
    for line in log.read_text(errors="replace").splitlines():
        if line.startswith(bmp):
            seq.append(False)
            xys.append(None)
        elif line.startswith(fld):
            if not seq or seq[-1]:
                errs.append("a logged field without its BMP")
            elif not line[len(fld):].startswith(f"{GS_W}x{GS_H} "):
                errs.append(f"a field that is not {GS_W}x{GS_H}: {line.strip()}")
            else:
                seq[-1] = True
                tail = line.split("XYOFFSET_1 ", 1)
                xys[-1] = int(tail[1].rstrip(")").strip(), 16) if len(tail) == 2 else None
        elif line.startswith("capture: cannot write") or line.startswith("capture: no GS field written"):
            errs.append(line.strip())
    return seq, xys, errs


def port_phase_check(by_cap: dict, reader, movies=()) -> dict:
    """The port's drawn half line against its frame index.  On the port the
    frame index D_00810E80 during an iteration is its counter's low bit
    (emrec.new_game_movie), step P sets the field D_00810E88 and step V
    draws with the half pixel when 1 - field is set (em_frame_kick.c, as
    001D2300).  The field follows the code's rule (the port's
    tools/field_rule.py, GS_EXACT.md 10.4): from the start-up rule (first
    loop top (0, 1)) the field is 1 - (counter & 1), so a tick's field sits
    on line 1 - (counter & 1); a movie (00203350, one iteration whose step P
    then reads field 1) sets the relation by its iteration's D_00810E80 =
    its counter's low bit: entered on 1 it keeps line = 1 - (counter & 1),
    entered on 0 it gives line = counter & 1.  The movie iteration's own
    step V draws with that P's field, so its own capture and every later one
    follow the new relation.  movies: the counters of the recording's movie
    iterations (its mv rows).  This is the mapping --fork-title-delay auto
    relies on; each field capture's XYOFFSET_1 checks it."""
    movies = sorted(set(movies))
    checked, agree, bad = 0, 0, []
    for i, has in enumerate(reader.has_field):
        r = by_cap.get(i)
        line = reader.info.get(i, {}).get("line")
        xy = reader.xyoffset[i]
        if not has or r is None or xy is None:
            continue
        line = {0: 0, 8: 1}.get((xy >> 32) & 0xF, line)
        c = r["counter"]
        rel = 1                                     # the start-up rule: (0, 1)
        for m in movies:
            if m > c:
                break
            rel = m & 1
        want = 1 - (c & 1) if rel else c & 1
        checked += 1
        if line == want:
            agree += 1
        else:
            bad.append({"cap": i, "counter": c, "seg": r["seg"], "off": r["off"], "line": line,
                        "relation": rel})
    entries = [{"counter": m, "entry": m & 1} for m in movies]
    return {"rule": "line == 1 - (counter & 1) while the last movie at or before the counter entered on 1 "
                    "(or none did), line == counter & 1 after one entered on 0",
            "movies": entries, "checked": checked, "agree": agree, "mismatches": bad[:50],
            "mismatch_count": len(bad)}


def run(args) -> int:
    rec_path = Path(args.recording).resolve()
    out = Path(args.out).resolve()
    port = Path(args.port).resolve()
    binary = Path(args.binary).resolve() if args.binary else port / PORT_BINARY
    if not binary.exists():
        sys.exit(f"native: {binary} not found; build the port first (make -C {port} all)")
    if out.exists():
        shutil.rmtree(out)
    frames = out / "frames"
    frames.mkdir(parents=True)
    fifo = out / "frames.fifo"
    os.mkfifo(fifo)
    links = [out / "frames.fifo.gsfield", out / "frames.fifo.present"]   # the port's sidecars: the same stream
    for link in links:
        os.symlink(fifo.name, link)
    env = {k: v for k, v in os.environ.items() if not k.startswith("EM_")}
    env.update(EM_HEADLESS="1", EM_UNCAPPED="1", EM_INPUT_PLAY=str(rec_path),
               EM_INPUT_RECORD=str(out / "native.rec"), EM_REPLAY_CAPTURE=str(fifo),
               EM_REPLAY_CAPTURE_EVERY=str(args.stride), EM_REPLAY_MAX_OVERRUN=str(args.max_overrun))
    rec = emrec.read(rec_path)
    timing = args.disc_timing
    if timing == "recorded":
        timing = rec.header.get("ps2_disc_drive_timing", "0")
    env["EM_PS2_DISC_DRIVE_TIMING"] = "1" if str(timing) == "1" else "0"
    # The port's comparison-only IOP sound-driver tick phase (port docs/STARTUP.md "Developer switches",
    # EM_IOP_TICK_PHASE; not a launcher option): unset unless asked for, so the port runs its default.
    if args.iop_tick_phase is not None:
        env["EM_IOP_TICK_PHASE"] = str(args.iop_tick_phase)
    for item in rec.header.get("env", []):                   # launch switches the recording used
        var, _, val = item.partition("=")
        if var in ("EM_NEW_GAME", "EM_SKIP_STARTUP"):
            env[var] = val
    if args.audio:
        env["EM_REPLAY_AUDIO"] = str(out / "audio.wav")
    reader = FifoReader(fifo, frames, args.sampling)
    reader.start()
    t0 = time.monotonic()
    with open(out / "port.log", "w") as logf:
        proc = subprocess.Popen([str(binary)], cwd=port, env=env, stdout=logf, stderr=subprocess.STDOUT)
        try:
            rc = proc.wait(timeout=args.timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            rc = -9
    reader.finish()
    fifo.unlink()
    for link in links:
        if link.is_symlink():
            link.unlink()
    seconds = time.monotonic() - t0
    log_rec = emrec.read(out / "native.rec")
    caps = [r for r in log_rec.rows if r["cap"] >= 0]
    print(f"native: exit {rc} in {seconds:.1f} s; {len(log_rec.ticks())} ticks, {len(caps)} captures requested, "
          f"{reader.count} frames received, drive timing {env['EM_PS2_DISC_DRIVE_TIMING']}, IOP tick phase "
          f"{env.get('EM_IOP_TICK_PHASE', 'unset')}"
          + (f"; errors: {reader.errors[:3]}" if reader.errors else ""), flush=True)
    tail = (out / "port.log").read_text(errors="replace").splitlines()
    for line in tail:
        if line.startswith("replay:") or "EM_IOP_TICK_PHASE" in line:
            print("  " + line)
    phase_confirmed = args.iop_tick_phase is None or any(
        f"IOP tick phase {args.iop_tick_phase} half-lines" in line for line in tail)
    if not phase_confirmed:
        print(f"native: ERROR: the port did not confirm EM_IOP_TICK_PHASE={args.iop_tick_phase} (a port build "
              "without the switch?)", flush=True)
    ok = not reader.errors and phase_confirmed
    if reader.count != len(caps):
        print(f"native: WARNING: {len(caps)} captures requested but {reader.count} frames arrived", flush=True)
        ok = False
    logged, logged_xy, log_errs = logged_captures(out / "port.log", fifo)
    if log_errs or logged != reader.has_field:
        print(f"native: ERROR: the stream does not match the port's capture log ({len(logged)} logged, "
              f"{sum(logged)} with a field; parsed {reader.count}, {sum(reader.has_field)} with a field)"
              + (f"; {log_errs[:3]}" if log_errs else ""), flush=True)
        ok = False
    elif logged_xy != reader.xyoffset:
        bad = [i for i, (a, b) in enumerate(zip(logged_xy, reader.xyoffset)) if a != b]
        print(f"native: ERROR: {len(bad)} .present XYOFFSET_1 values differ from the port's log "
              f"(first at frame {bad[0] if bad else '?'})", flush=True)
        ok = False
    info = reader.info
    n_field = sum(reader.has_field)
    if args.sampling == "gs":
        covered = sum(1 for v in info.values() if v.get("overlay", 0) > 0)
        lines = {}
        places = {}
        for i, v in info.items():
            if reader.has_field[i]:
                lines[v["line"]] = lines.get(v["line"], 0) + 1
                key = tuple(v["shift"])
                places[key] = places.get(key, 0) + 1
        print(f"native: {n_field} of {reader.count} frames carry the exact GS field (overlay pass drawn over "
              f"{covered} of them); field lines {dict(sorted(lines.items()))}; placements (pixels, lines) "
              f"{ {f'{k[0]:g},{k[1]:g}': n for k, n in places.items()} }", flush=True)
        if any(k != (0.0, 0.0) for k in places):
            print("native: WARNING: a field was placed off the default position (the screen-position option); frames "
                  "without a field are mapped at the default position", flush=True)
    else:
        print(f"native: {n_field} of {reader.count} frames carry the exact GS field (unused: area)", flush=True)
    by_cap = {r["cap"]: r for r in caps}
    movies = sorted({r["counter"] for r in log_rec.rows if r["mv"]})
    phase = port_phase_check(by_cap, reader, movies)
    print(f"native: field phase: {phase['agree']} of {phase['checked']} field captures drawn on the half line "
          f"the counter parity and the movies give (line = 1 - (counter & 1), or counter & 1 after a movie "
          f"entered on 0; movies at {[(m['counter'], m['entry']) for m in phase['movies']]})"
          + (f"; {len(phase['mismatches'])} others, first {phase['mismatches'][:3]}" if phase["mismatches"] else ""),
          flush=True)
    frames_out = []
    for i in range(reader.count):
        v, r, xy = info.get(i, {}), by_cap.get(i), reader.xyoffset[i]
        frames_out.append({
            "cap": i, "field": reader.has_field[i],
            "overlay": (round(v["overlay"], 6) if "overlay" in v else None),
            "line": v.get("line") if reader.has_field[i] else None, "shift": v.get("shift"),
            "xyoffset": hex(xy) if xy is not None else None,
            "ofy": ((xy >> 32) & 0xFFFF) / 16 if xy is not None else None,
            "uniform": v.get("uniform"),
            "counter": r["counter"] if r else None, "seg": r["seg"] if r else None, "off": r["off"] if r else None})
    (out / "frames.json").write_text(json.dumps(
        {"sampling": args.sampling, "drive_timing": int(env["EM_PS2_DISC_DRIVE_TIMING"]),
         "iop_tick_phase": args.iop_tick_phase, "port_phase": phase, "frames": frames_out}, indent=0) + "\n")
    return 0 if rc == 0 and ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[1].split("\n")[0])
    ap.add_argument("recording")
    ap.add_argument("--out", required=True)
    ap.add_argument("--port", default=str(DEFAULT_PORT), help="the port checkout (its binary [tool.video_compare].port_binary, assets/)")
    ap.add_argument("--stride", type=int, default=4)
    ap.add_argument("--sampling", choices=["gs", "area"], default="gs",
                    help="gs (default): the port's exact 512x224 GS field per capture (its .gsfield and "
                         ".present, streamed after its BMP), with the presented frame box-averaged over each "
                         "field pixel's footprint where the overlay pass drew (letterbox, subtitles, fades) and "
                         "for frames without a field (status pages, loads); area: the presented 4:3 frame "
                         "box-averaged to 640x480")
    ap.add_argument("--audio", action="store_true", help="render the port's mixer offline into audio.wav")
    ap.add_argument("--disc-timing", choices=["recorded", "0", "1"], default="recorded",
                    help="EM_PS2_DISC_DRIVE_TIMING for the playback (default: as recorded)")
    ap.add_argument("--iop-tick-phase", type=int, default=None, choices=range(128), metavar="N",
                    help="EM_IOP_TICK_PHASE for the playback: the port's IOP sound-driver tick grid starts N "
                         "half-lines (0..127) into its period, a comparison-only alignment with one PS2 run "
                         "(port docs/STARTUP.md \"Developer switches\"; default: unset, the port's default "
                         "phase); recorded in frames.json and the summary line")
    ap.add_argument("--binary", default=None,
                    help="the port executable to run (default <port>/<port_binary>; e.g. a private lane "
                         "build); it runs with the port checkout as its working directory")
    ap.add_argument("--max-overrun", type=int, default=1800)
    ap.add_argument("--timeout", type=float, default=1800.0)
    return run(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
