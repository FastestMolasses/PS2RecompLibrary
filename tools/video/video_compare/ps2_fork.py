"""Origin: <decomp>/tools/video_compare/ps2_fork.py @ bfc66380
Status: reference; the launch was adapted to the general fork's client 23474dc19 (version
0.8.0: BIOS folder, base ini, run lock and keep root from the project config; scratch under a
pcsx2-agent* name and removed by the launcher itself; the emulator's log and the tap files
taken from the paths the client reports); not run against an emulator
Adapt: the original-side driver on the debugging PCSX2 fork. The method carries over (cold
boot with a fixed RTC, one stop per main-loop top, a stop probe after the input step where
the processed pad block is written, fields read from GS local memory two / three loop tops
later, the emulated-time audio tap with a sample index per tick). The title driver, the
movie handling, the draw-environment layout (DRAW_CTX, SLOT_BYTES, ENV_OFFS) and every
address are Extermination's: addresses come from emrec.ADDR ([tool.video_compare.addr]);
the ISO, the run lock and the fork checkout from [tool.video_compare].iso / [emulator].iso / [paths].iso,
[emulator].run_lock and [emulator].fork_repo (env PS2_PCSX2_FORK_REPO); the BIOS folder and
the base ini from [emulator].bios_dir / ini. Uses the fork's own MIT Python client
`pcsx2dbg` (not part of this library).
Docs: `docs/...` paths below name the source repo's documents; the distilled version is
knowledge/emulator/video_compare.md in this library.

ps2_fork.py - the PCSX2 pass of the video comparison on the project's
agent-debug PCSX2 fork (`ps2.py --emulator fork`).  docs/VIDEO_COMPARE.md,
"The fork path"; the fork itself: the source project's docs/PCSX2_FORK.md and
the fork's own AGENTS.md and agent/docs/ (behaviour only; this tool uses the fork's
DebugServer commands and its MIT Python package `pcsx2dbg`, nothing else).

Same rules for the game as ps2.py (the same recording scheduler, pad block
model, phases and movie handling), different machinery:

  * Start: a COLD BOOT of the user's disc image (fixed RTC, so the boot is
    repeatable), the intro movie played, then the title driven to NEW GAME
    with ps2.py's title driver (Cross on NEW GAME while the fade is idle; the
    New Game movie skipped with START when the recording skipped it).  No
    title save state: the fork does not load v2.6.x states.  This is the
    compat stage's start (build/pcsx2-fork/acceptance/scripts/t2_fresh.py).
  * Ticks: `run {until: {ticks: 1}}` with the tick PC at the main-loop top
    0x001AAF28 and a persistent stop probe on the return from the input step
    (ps2.post_input_pc()), where the processed pad block is written with
    `mem_write`; the raw pad goes through v1 `pad_set` as in ps2.py.  A
    second stop probe at the movie driver's entry (func_00203350) is where a
    movie is skipped (START), so the skip lands on the same vsync in every
    run: the whole pass is repeatable.
  * Frames: ps2.py's capture point without save states.  At the main-loop
    top of tick t + 2 the buffer DISPFB2 names (as the EE wrote it) holds
    the field built from tick t; at the loop top of t + 3 that buffer is
    the drawing context's FRAME buffer, its late writes have landed and
    nothing has drawn into it yet (docs/CAPTURES_C7.md 5b), and the tool
    reads it from GS local memory (`mem_read` space gs, 56 pages, PSMCT32
    de-swizzled with ps2.word_map), software renderer.  --fork-field-k K
    reads the displayed field with `gs_field` at loop top t + K instead
    (diagnostics; --fork-extra-k adds such reads to frames_k<K>/).
  * Audio: the fork's emulated-time SPU2 tap (`audio_tap`, 48 kHz s16
    stereo exactly as the SPU2 mixed it).  It is started at the title; at
    every logged loop top the tool reads the tap's sample count (`audio_tap
    status`) and stores it, relative to the first recorded tick, in the
    row's `af` column (as the port does).  ps2/audio.wav is cut from the tap
    to exactly the logged span: sample 0 = the first recorded tick's loop
    top, the end = the last logged loop top.  compose.py places the PS2
    audio by `af` when a run has it.
  * Lock and safety: pcsx2dbg's Session takes build/.pcsx2.lock (mkdir,
    always rmdir), launches hidden on scratch data outside ~/Documents
    (BIOS and ini copies; the ISO APFS-cloned), never touches the user's
    portable-data, memory cards or slots, and shuts every instance down.

Everything written is derived from the user's own disc and stays under
build/video_compare/ (ignored).  Run with the decomp .venv python (numpy).
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import os
import shutil
import struct
import sys
import time
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))               # tools/video: videocfg
sys.path.insert(0, str(HERE))
import videocfg  # noqa: E402
import emrec  # noqa: E402

ROOT = videocfg.root()
FORK = videocfg.fork_dir()                         # env PS2_PCSX2_FORK_REPO, [emulator].fork_repo
# the user's disc image: [tool.video_compare].iso, else [emulator].iso, else [paths].iso (the source
# project booted its rebuilt image, byte-identical to the original)
ISO = videocfg.pick_path("video_compare", "iso", ("emulator.iso", "paths.iso"), "iso/game.iso")
LOCK = videocfg.run_lock()                         # [emulator].run_lock
FIELD_W, FIELD_H = videocfg.field_size()           # one displayed field (Extermination example: 512x224)
# Every address below is an Extermination example, read from emrec.ADDR ([tool.video_compare.addr]).
LOOP_TOP = emrec.ADDR["loop_top"]
DISPFB2 = 0x12000090            # GS privileged register as the EE wrote it (fork region gs_priv); PS2 fact
FRAME_IDX = emrec.ADDR["frame_idx"]     # the game's frame index (docs/CAPTURES_C7.md 5b)
FIELD_ADDR = emrec.ADDR["field"]        # the field the vsync handler sampled (docs/PCSX2_FORK_GS_DIFF.md 5)
PAD = emrec.ADDR["pad_struct"]          # +0x17 gait, +0x24..27 sticks, +0x30 the processed block
# The frame list's draw environments (step V, func_001D2300, NEARMISS C; it links from the asm):
# D_00275674 + slot * 0x190 + 0x40 / + 0xC0 are the two contexts' sceGsDrawEnv blocks of slot
# D_00275670->+0x9C, whose XYOFFSET (+0x20) func_001015A8 / func_00101810 set with the half pixel
# when 1 - D_00810E88 is set.  Each block is (value, A+D register address) pairs: +0x00 FRAME_n
# (0x4C / 0x4D), +0x20 XYOFFSET_n (0x18 / 0x19); the addresses are checked on every read.
DRAW_CTX = emrec.ADDR["draw_ctx"]       # D_00275674: the slot array of the frame lists' packets
DRAW_STATE = emrec.ADDR["draw_state"]   # D_00275670: the render state, +0x9C the slot built last
SLOT_BYTES = 0x190
ENV_OFFS = ((0x40, 0x4C, 0x18), (0xC0, 0x4D, 0x19))      # (offset in the slot, FRAME_n, XYOFFSET_n)
FIELD_K = 0                     # 0 = "frame" mode (below); K > 0 = gs_field at loop top t + K
RTC = "2026-01-01 00:00:00"     # the fork launcher's default fixed RTC (repeatable cold boots)
FADE = emrec.ADDR["fade"]
MOVIE_DRIVER = emrec.ADDR["movie_driver"]   # func_00203350, the blocking movie driver the main loop calls

# (address, length) reads per loop-top sample; all taken while the VM is paused
READS = {"scratch": (emrec.ADDR["counter"], 0x30), "area": (emrec.ADDR["area"], 4), "bd8": (emrec.ADDR["bd8"], 4),
         "task0": (emrec.ADDR["task0"], 0x20), "pos": (emrec.ADDR["pos"], 0x28),
         "movie": (emrec.ADDR["movie"], 4), "pad": (emrec.ADDR["pad_struct"], 0x54), "fade": (FADE, 4)}


def log(*a) -> None:
    print("ps2-fork:", *a, flush=True)


class PhaseMismatch(RuntimeError):
    """--fork-title-delay auto: the New Game movie was entered on the other
    frame index than the port's; the session is closed and the next delay tried."""


def ofy_line(xyoffset: int) -> int | None:
    """XYOFFSET_n -> the drawn half line: OFY (bits 32..47, 1/16 pixel) on a
    whole pixel 0, on a half pixel 1, else None (native.py parse_present's rule)."""
    return {0: 0, 8: 1}.get((xyoffset >> 32) & 0xF)


def parse_draw_envs(ctx_base: int, slot_9c: int, blob: bytes) -> dict:
    """The two slots' draw environments (DRAW_CTX's 2 * SLOT_BYTES bytes) ->
    per slot its FRAME FBP and XYOFFSET_1 (with context 2's for comparison) and
    whether the register addresses are the ones the layout names."""
    slots = []
    for s in (0, 1):
        ctx = []
        for off, frame_reg, xy_reg in ENV_OFFS:
            q = struct.unpack_from("<6Q", blob, s * SLOT_BYTES + off)
            ctx.append({"fbp": q[0] & 0x1FF, "xyoffset": q[4],
                        "layout_ok": q[1] == frame_reg and q[5] == xy_reg})
        slots.append({"fbp": ctx[0]["fbp"], "xyoffset1": ctx[0]["xyoffset"], "xyoffset2": ctx[1]["xyoffset"],
                      "fbp2": ctx[1]["fbp"], "layout_ok": ctx[0]["layout_ok"] and ctx[1]["layout_ok"]})
    return {"base": ctx_base, "slot_9c": slot_9c, "slots": slots}


def drawn_for(envs: dict | None, fbp: int) -> dict:
    """The draw environment that drew into buffer `fbp` (its FRAME_1 FBP): the
    drawn XYOFFSET_1, its OFY and half line.  At the loop top of t + 2 the two
    slots hold the lists of ticks t and t + 1, which draw into the two buffers,
    so the FBP names tick t's slot (the other slot is +0x9C's, checked)."""
    if envs is None:
        return {"line": None, "why": "no draw environments read"}
    hits = [i for i, s in enumerate(envs["slots"]) if s["fbp"] == fbp and s["layout_ok"]]
    if len(hits) != 1:
        return {"line": None, "why": f"{len(hits)} slots draw into FBP {fbp:#x}",
                "slots": [{k: (hex(v) if k.startswith("xy") else v) for k, v in s.items()} for s in envs["slots"]]}
    s = envs["slots"][hits[0]]
    xy = s["xyoffset1"]
    return {"slot": hits[0], "slot_is_not_9c": hits[0] != envs["slot_9c"], "xyoffset1": hex(xy),
            "ofy": ((xy >> 32) & 0xFFFF) / 16, "line": ofy_line(xy),
            "ctx2_equal": s["xyoffset2"] == xy and s["fbp2"] == s["fbp"]}


def scratch_base() -> Path:
    # a "pcsx2-agent*" folder in the temp dir: the fork's `sessions list` scans those
    base = Path(os.environ.get("PCSX2_AGENT_SCRATCH") or Path(os.environ.get("TMPDIR", "/tmp")) / "pcsx2-agent-vc")
    if str(base.resolve()).startswith(str((Path.home() / "Documents").resolve())):
        raise SystemExit(f"fork scratch must be outside ~/Documents: {base}")
    return base


class ForkPlayer:
    def __init__(self, rec: emrec.Recording, out: Path, stride: int, audio: bool, field_k: int = FIELD_K,
                 extra_k: tuple = (), max_ticks: int | None = None, tail: int = 4, title_limit: int = 1500,
                 mtvu: bool | None = None, renderer: int = 13, app: str | None = None, present: bool = True,
                 title_delay: int = 0, phase_target: int | None = None, log_name: str = "emulator.log"):
        import ps2
        self.ps2 = ps2
        self.rec, self.out, self.stride, self.audio = rec, out, stride, audio
        self.field_k, self.extra_k = field_k, tuple(k for k in extra_k if k != field_k)
        self.armed: dict[int, dict] = {}              # frame mode: cap -> DISPFB2 read at loop top t + 2
        self.max_ticks, self.tail, self.title_limit = max_ticks, tail, title_limit
        self.mtvu, self.renderer, self.app, self.present = mtvu, renderer, app, present
        self.title_delay = title_delay      # hold the title driver back: moves the New Game commit
        # --fork-title-delay auto: the frame index D_00810E80 wanted at the New Game movie's
        # entry (the port's); checked at the first movie after the title is reached
        self.phase_target, self.ng_pending = phase_target, False
        self.log_name = log_name
        self.rows: list[dict] = []
        self.extra: list[dict] = []
        self.notes: list[str] = []
        self.pending: dict[int, list] = {}            # loop-top counter -> [(k, cap, row)]
        self.captures = 0
        self.pool = cf.ThreadPoolExecutor(max_workers=3)
        self.futures: list = []
        self.raw_pad = None
        self.post_pc = ps2.post_input_pc()
        segs = rec.segments()
        self.first = emrec.first_play_segment(rec)
        title_ticks = sum(len(rows) for _ph, rows in segs[:self.first])
        movies = rec.movies()
        before = [m for m in movies if m[0] <= title_ticks]
        self.title_movie_skip = before[-1][1] if before else True
        self.later_movies = [m[1] for m in movies if m[0] > title_ticks]
        self.movie_count = 0
        self.info: dict = {}
        self.movies: list[dict] = []

    # -- low level ---------------------------------------------------------
    def rd(self, addr: int, n: int) -> bytes:
        return self.c.read(addr, n)

    def sample(self) -> dict:
        raw = {k: self.rd(a, n) for k, (a, n) in READS.items()}
        sc, t0, pad = raw["scratch"], raw["task0"], raw["pad"]
        x, y, z, _w = struct.unpack_from("<4f", raw["pos"], 0)
        return {"counter": struct.unpack_from("<I", sc, 0)[0], "s8d": sc[0x29], "area": raw["area"][0],
                "sub": raw["area"][1], "entry": raw["area"][2], "bd8": raw["bd8"][0], "t9": t0[9],
                "tb": t0[0xB], "x": x, "y": y, "z": z, "yaw": struct.unpack_from("<f", raw["pos"], 0x24)[0],
                "movie": raw["movie"][0], "vsync": struct.unpack_from("<I", pad, 0x50)[0], "fade": raw["fade"],
                "pad": pad[:0x40]}

    def set_raw(self, pad) -> None:
        if pad != self.raw_pad:
            btn, lx, ly, rx, ry = pad
            self.c.call("pad_set", buttons=btn, lx=lx, ly=ly, rx=rx, ry=ry)
            self.raw_pad = pad

    def run_to(self, until: dict, skip: bool | None = None, timeout: float = 1800.0):
        """Run until `until`.  A movie is caught by a stop probe at the entry of the
        blocking movie driver func_00203350 (docs/STARTUP.md): if `skip`, START is set
        as the raw pad right there and the run goes on.  The probe stop is an emulated
        point, so the skip lands on the same vsync in every run (ps2.py's host-polled
        hook does not: on 2026-10-09 two fork runs committed New Game 3 vsyncs apart).
        -> (stop, movie_seen)"""
        seen = False
        while True:
            stop = self.c.call("run", until=until, timeout_s=timeout, timeout=timeout + 60)["stop"]
            if stop.get("reason") == "probe" and int(stop["pc"], 16) == MOVIE_DRIVER:
                seen = True
                self.movie_count += 1
                # the frame index and field at the driver's entry: the movie runs inside this
                # iteration, so they are the iteration's (D_00810E80 flips at its step W)
                fi = struct.unpack("<H", self.rd(FRAME_IDX, 2))[0]
                fld = struct.unpack("<H", self.rd(FIELD_ADDR, 2))[0]
                self.movies.append({"vsync": stop["vsync"], "tick": stop["tick"], "skip": bool(skip),
                                    "frame_idx": fi, "field": fld})
                log(f"movie at vsync {stop['vsync']} (frame index {fi}, field {fld}): "
                    f"{'skipping with START' if skip else 'playing it'}")
                if self.ng_pending:          # the New Game movie: the first movie after the title
                    self.ng_pending = False
                    self.info["ng_movie_entry"] = {"frame_idx": fi, "field": fld, "vsync": stop["vsync"],
                                                   "target": self.phase_target}
                    if self.phase_target is not None and (fi & 1) != self.phase_target:
                        raise PhaseMismatch(f"title delay {self.title_delay}: New Game movie entered on frame "
                                            f"index {fi}, the port's is {self.phase_target}")
                if skip:
                    self.set_raw((emrec.START, 0x80, 0x80, 0x80, 0x80))
                continue
            return stop, seen

    def tick(self, skip: bool | None = None, timeout: float = 1800.0):
        """To the next loop top, passing through post-input probe stops (title, boot)."""
        seen_any = False
        while True:
            stop, seen = self.run_to({"ticks": 1}, skip, timeout)
            seen_any |= seen
            if stop["reason"] == "tick":
                return stop, seen_any
            if stop["reason"] != "probe":
                raise RuntimeError(f"unexpected stop {stop}")

    def audio_samples(self) -> int | None:
        if not self.audio:
            return None
        return int(self.c.call("audio_tap", action="status")["samples"])

    # -- frames ------------------------------------------------------------
    def capture(self, k: int, cap: int, tick_row: int, base: dict | None = None) -> None:
        reply, blob = self.c.call_blob("gs_field", format="blob")
        regs = reply.get("regs", {})
        info = {**(base or {}), "k": k, "source": "gs_field", "circuit": reply.get("circuit"), "width": reply["width"],
                "height": reply["height"], "psm": reply.get("psm"), "dispfb2": regs.get("DISPFB2"),
                "display2": regs.get("DISPLAY2"), "rgba_xxh3": reply.get("rgba_xxh3"),
                "renderer": reply.get("renderer")}
        folder = self.out / ("frames" if k == self.field_k else f"frames_k{k}")
        png = folder / f"{cap:06d}.png"
        self.futures.append((k, cap, tick_row, info, self.pool.submit(self._write, blob, info, png)))

    def arm(self, cap: int) -> None:
        """Frame mode, loop top t + 2: the buffer DISPFB2 names now holds tick t's field."""
        v = int.from_bytes(self.rd(DISPFB2, 8), "little")
        self.armed[cap] = {"dispfb2": v, "fbp": v & 0x1FF, "fbw": ((v >> 9) & 0x3F) * 64,
                           "envs": self.read_draw_envs()}

    def read_draw_envs(self) -> dict | None:
        """Both slots' draw environments of the frame lists (DRAW_CTX), now."""
        base = struct.unpack("<I", self.rd(DRAW_CTX, 4))[0]
        state = struct.unpack("<I", self.rd(DRAW_STATE, 4))[0]
        if not (0x00100000 <= base < 0x02000000 and 0x00100000 <= state < 0x02000000):
            return None
        slot_9c = struct.unpack("<i", self.rd(state + 0x9C, 4))[0]
        return parse_draw_envs(base, slot_9c, self.rd(base, 2 * SLOT_BYTES))

    def capture_buffer(self, cap: int, tick_row: int) -> None:
        """Frame mode, loop top t + 3: read that buffer from GS local memory.  It is the
        drawing context's FRAME buffer now (ps2.py's capture point: its late writes have
        landed and the iteration starting here has not drawn yet; docs/CAPTURES_C7.md 5b)."""
        a = self.armed.pop(cap)
        now = int.from_bytes(self.rd(DISPFB2, 8), "little")
        w, h = FIELD_W, FIELD_H
        info = {"source": "gs_buffer", "fbp": a["fbp"], "fbw": a["fbw"], "dispfb2_t2": hex(a["dispfb2"]),
                "dispfb2_t3": hex(now), "width": w, "height": h,
                # the half line tick t's field was drawn on (read at loop top t + 2)
                "drawn": drawn_for(a["envs"], a["fbp"])}
        pages = (w // 64) * -(-h // 32)             # PSMCT32 pages of one field (56 for 512x224)
        if a["fbw"] != w or a["fbp"] + pages > 512 or (now & 0x1FF) == a["fbp"]:
            # an unexpected display set-up: fall back to the displayed field (gs_field) and say so
            info["fallback"] = "gs_field"
            info["drawn"]["note"] = "the fallback reads the displayed field; this is buffer FBP's environment"
            return self.capture(0, cap, tick_row, info)
        _r, blob = self.c.call_blob("mem_read", space="gs", addr=a["fbp"] * 8192, len=pages * 8192, **{"as": "blob"})
        png = self.out / "frames" / f"{cap:06d}.png"
        self.futures.append((0, cap, tick_row, info, self.pool.submit(self._write_buffer, blob, info, png)))

    @staticmethod
    def _write_buffer(blob: bytes, info: dict, png: Path) -> None:
        import numpy as np
        import ps2
        words = np.frombuffer(blob, dtype="<u4")
        px = words[ps2.word_map(info["width"], info["height"], info["fbw"])]
        rgb = px.astype("<u4").view(np.uint8).reshape(info["height"], info["width"], 4)[..., :3]
        info["uniform"] = emrec.uniform_rgb(rgb)
        emrec.write_png(png, np.ascontiguousarray(rgb))

    @staticmethod
    def _write(blob: bytes, info: dict, png: Path) -> None:
        import numpy as np
        w, h = info["width"], info["height"]
        rgba = np.frombuffer(blob, dtype=np.uint8).reshape(h, w, 4)
        info["uniform"] = emrec.uniform_rgb(rgba[..., :3])
        emrec.write_png(png, np.ascontiguousarray(rgba[..., :3]))

    # -- the session -------------------------------------------------------
    def run(self) -> None:
        videocfg.add_pcsx2dbg()                        # the fork's own Python client package
        from pcsx2dbg.launcher import LaunchConfig, Session, sources_fingerprint
        for k in (self.field_k, *self.extra_k):
            (self.out / ("frames" if k == self.field_k else f"frames_k{k}")).mkdir(parents=True, exist_ok=True)
        kw = videocfg.fork_launch_defaults()           # the project's emulator, BIOS folder and base ini
        if self.app:
            kw["app"] = Path(self.app)
        # the disc boots its own SCUS_971.12, the original boot path (an -elf override also
        # boots since fork commit 1e22fdc0c, which passes the scratch copy's real path)
        # present=True: frames are copied to the (hidden) window; presentation only paces the
        # run (120 Hz cap), not emulation.  It was needed before fork 0.2.2: with presentation
        # off those builds never submitted GPU work and aborted after ~27,000 vsyncs (twice on
        # 2026-10-09: a long free run, and ~10 s into the level-exit movie E001).  0.2.2 fixed
        # it (fork CHANGELOG), so --fork-no-present is safe there.
        cfg = LaunchConfig(iso=ISO, rtc=RTC, unlimited=True, renderer=self.renderer, lease_s=1800,
                           mtvu=self.mtvu, present=self.present,
                           # recordings made before DebugServer 0.4.0 time exactly only with upstream blocks
                           upstream_blocks=os.environ.get("EXTERMINATION_BLOCKS", "upstream") != "canonical", **kw)
        fp = sources_fingerprint(cfg)
        base = scratch_base()
        log(f"waiting for / taking the run lock {LOCK}")
        t_wait = time.monotonic()
        while True:
            try:
                sess = Session(scratch_base=base, lock=LOCK, keep_base=videocfg.keep_root())
                sess.open()
                break
            except Exception as exc:                  # the lock is held by another lane: poll
                if "run lock held" not in str(exc):
                    raise
                time.sleep(3)          # other lanes run short sessions back to back: poll often
        self.info["lock_wait_s"] = round(time.monotonic() - t_wait, 1)
        t0 = time.monotonic()
        emulator_log = None
        try:
            inst = sess.launch("vc", cfg)
            emulator_log = inst.log       # the client's path (fork 0.7.0+: <keep root>/<session id>/<instance>.log)
            self.c = inst.client()
            self.c.wait_vm(120)
            hello = self.c.call("hello")
            self.info["emulator"] = hello.get("emulator")
            self.info["server_version"] = hello.get("server_version")
            self.c.call("set_tick_pc", pc=LOOP_TOP)
            self.c.call("probe_add", pc=self.post_pc, action="stop", label="video_compare pad block")
            self.c.call("probe_add", pc=MOVIE_DRIVER, action="stop", label="video_compare movie")
            self._drive(inst)
            if self.audio:
                self.info["audio_stop"] = self.c.call("audio_tap", action="stop")
                self._collect_audio(inst)
            self.info["emulator_log_tail"] = inst.log.read_text(errors="replace").splitlines()[-10:]
        finally:
            exits = sess.close()
            self.info["shutdown"] = exits
            self.info["session_s"] = round(time.monotonic() - t0, 1)
            for k, cap, row, info, fut in self.futures:
                try:
                    fut.result()
                    if k == self.field_k:
                        self.rows[row]["cap"] = cap
                        self.extra[row]["frame"] = info
                    else:
                        self.extra[row].setdefault("frames_k", {})[str(k)] = info
                except Exception as exc:
                    self.notes.append(f"capture {cap} (k {k}) failed: {exc}")
            self.pool.shutdown()
            logs = self.out / "pcsx2_logs"
            logs.mkdir(exist_ok=True)
            if emulator_log is not None and Path(emulator_log).is_file():
                shutil.copyfile(emulator_log, logs / self.log_name)
            # Nothing is deleted here: since fork 0.7.0 the launcher removes its own scratch
            # (BIOS copies, ini) at shutdown, and what the emulator wrote (the audio tap) is in
            # the instance's write root under the keep root, which only a person empties.
        self.info["sources_unchanged"] = fp == sources_fingerprint(cfg)

    def _drive(self, inst) -> None:
        c = self.c
        self.set_raw(emrec.NEUTRAL)
        # Cold boot: tick until an iteration takes a movie (the intro, played),
        # then until the title is idle (area 0, fade clear).
        t_boot = time.monotonic()
        intro_done, i = False, 0
        while True:
            _stop, seen = self.tick(skip=False, timeout=300.0)      # the intro movie: about 60 s
            row = self.sample()
            intro_done |= seen
            if intro_done and row["area"] == 0 and row["fade"] == b"\0\0\0\0":
                break
            i += 1
            if i > 20000:
                raise TimeoutError("the cold boot did not reach the title")
        self.info["boot"] = {"title_counter": row["counter"], "title_vsync": row["vsync"],
                             "seconds": round(time.monotonic() - t_boot, 1)}
        log(f"title reached: counter {row['counter']} after {self.info['boot']['seconds']} s")
        if self.audio:
            self.info["audio_start"] = c.call("audio_tap", action="start", path="audio_tap.wav")
        self.ng_pending = True
        # Title: ps2.py's title driver.
        n, presses = 0, 0
        self.movie_count = 0
        while True:
            row = self.sample()
            if emrec.phase_of(row["area"], row["bd8"], row["t9"], row["s8d"]) != "T":
                break
            m = n - self.title_delay
            if m in (5, 125, 245, 365) and presses < 4 and row["fade"] == b"\0\0\0\0":
                self.set_raw((0x4000, 0x80, 0x80, 0x80, 0x80))
                presses += 1
            elif m >= 0 and m % 120 == 9:
                self.set_raw(emrec.NEUTRAL)
            _stop, seen = self.tick(skip=self.title_movie_skip)
            if seen:
                self.set_raw(emrec.NEUTRAL)
            n += 1
            if n > self.title_limit:
                raise TimeoutError("the title did not start a New Game")
        self.info["title"] = {"ticks": n, "presses": presses, "commit_counter": row["counter"],
                              "commit_vsync": row["vsync"], "title_delay": self.title_delay,
                              "commit_frame_index": self.rd(FRAME_IDX, 4)[0],
                              "commit_field": self.rd(FIELD_ADDR, 4)[0]}
        log(f"New Game committed after {n} title ticks ({presses} Cross press(es)); counter {row['counter']}")
        sched = emrec.Scheduler(self.rec, first=self.first)
        model = emrec.PadBlock.from_memory(row["pad"])
        self.movie_count = 0
        pad = emrec.NEUTRAL
        tail, t = 0, 0
        s0 = None
        t_play = time.monotonic()
        ks = ((self.field_k,) if self.field_k else ()) + self.extra_k
        while True:
            row = self.sample()
            st = c.call("state")
            samples = self.audio_samples()
            if s0 is None:
                s0 = samples
            for k, cap, tick_row in self.pending.pop(row["counter"], []):
                if k == "arm":
                    self.arm(cap)
                elif k == "buf":
                    self.capture_buffer(cap, tick_row)
                else:
                    self.capture(k, cap, tick_row)
            phase = emrec.phase_of(row["area"], row["bd8"], row["t9"], row["s8d"])
            self.end = {"counter": row["counter"], "vsync": row["vsync"], "agent_vsync": st["vsync"],
                        "iop_cycle": st["iop_cycle"], "samples": samples}
            if sched.done or (self.max_ticks is not None and t >= self.max_ticks):
                if not self.pending or tail >= self.tail:
                    break
                tail += 1
                seg, off = -1, -1
            else:
                pad, seg, off = sched.next(phase)
            model.unpack(pad)
            self.set_raw(pad)
            r = {"step": t, "counter": row["counter"], "mv": 0, "ph": phase, "btn": pad[0], "lx": pad[1],
                 "ly": pad[2], "rx": pad[3], "ry": pad[4], "area": row["area"], "sub": row["sub"],
                 "entry": row["entry"], "bd8": row["bd8"], "s8d": row["s8d"], "t9": row["t9"],
                 "tb": row["tb"], "x": row["x"], "y": row["y"], "z": row["z"], "yaw": row["yaw"],
                 "seg": seg, "off": off, "cap": -1, "af": (samples - s0) if samples is not None else -1}
            self.rows.append(r)
            ex = {"vsync": row["vsync"], "agent_vsync": st["vsync"], "ee_cycle": st["ee_cycle"],
                  "iop_cycle": st["iop_cycle"], "tap_samples": samples,
                  "frame_idx": self.rd(FRAME_IDX, 4)[0], "field": self.rd(FIELD_ADDR, 4)[0]}
            self.extra.append(ex)
            if seg >= 0 and off % self.stride == 0:
                here = len(self.rows) - 1
                for k in ks:
                    self.pending.setdefault(row["counter"] + k, []).append((k, self.captures, here))
                if not self.field_k:
                    self.pending.setdefault(row["counter"] + 2, []).append(("arm", self.captures, here))
                    self.pending.setdefault(row["counter"] + 3, []).append(("buf", self.captures, here))
                self.captures += 1
            # step C runs; then the recorded pad block replaces the original's own unpack
            stop, _seen = self.run_to({"ticks": 1}, timeout=120)
            if stop["reason"] != "probe" or int(stop["pc"], 16) != self.post_pc:
                raise RuntimeError(f"expected the post-input stop, got {stop}")
            own = self.rd(PAD, 0x40)
            ex["own_block"] = own[0x30:0x3C].hex()
            ex["own_sticks_gait"] = own[0x24:0x28].hex() + f"{own[0x17]:02x}"
            ex["model_block"] = model.block_bytes().hex()
            ex["model_sticks_gait"] = bytes([model.lx, model.ly, model.rx, model.ry, model.gait]).hex()
            c.call("mem_write", addr=PAD + 0x17, hex=bytes([model.gait]).hex())
            c.call("mem_write", addr=PAD + 0x24, hex=bytes([model.lx, model.ly, model.rx, model.ry]).hex())
            c.call("mem_write", addr=PAD + 0x30, hex=model.block_bytes().hex())
            later_skip = (self.later_movies[self.movie_count] if self.movie_count < len(self.later_movies)
                          else True)
            before = self.movie_count
            stop, seen = self.run_to({"ticks": 1}, skip=later_skip)
            if stop["reason"] != "tick":
                raise RuntimeError(f"expected the loop top, got {stop}")
            if seen:          # the port's movie steps unpack the movie pad at least twice
                for _ in range(2):
                    model.unpack((emrec.START if later_skip else 0, 0x80, 0x80, 0x80, 0x80))
                ex["movie"] = True
                ex["movie_skipped"] = bool(later_skip)
                assert self.movie_count == before + 1
            t += 1
            if t % 1000 == 0:
                log(f"tick {t}: counter {row['counter']} phase {phase} segment {seg} offset {off}, "
                    f"{self.captures} captures, {t / (time.monotonic() - t_play):.0f} ticks/s")
            if sched.done and tail == 0 and "used_up" not in self.info:
                self.info["used_up"] = t
                log(f"recording used up after {t} ticks (counter {row['counter']})")
        self.info["movies"] = self.movies
        self.info["play"] = {"ticks": t, "seconds": round(time.monotonic() - t_play, 1),
                             "first_samples": s0, "end": self.end}
        self.notes += sched.notes

    # -- audio -------------------------------------------------------------
    def _collect_audio(self, inst) -> None:
        """Cut the tap to the logged span: [first loop top, last loop top)."""
        tap = inst.root / "audio_tap.wav"
        s0, s1 = self.info["play"]["first_samples"], self.end["samples"]
        with wave.open(str(tap)) as w:
            rate, ch, width, n = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
            w.setpos(s0)
            data = w.readframes(s1 - s0)
        if (rate, ch, width) != (emrec.AUDIO_RATE, 2, 2):
            raise RuntimeError(f"unexpected tap format {rate} Hz, {ch} ch, {width * 8} bit")
        with wave.open(str(self.out / "audio.wav"), "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(data)
        marks = (Path(str(tap) + ".marks")).read_bytes()
        c0, = struct.unpack_from("<Q", marks, 16)
        # each logged loop top: its tap count vs the SPU2 clock (one sample per 768 IOP cycles from c0)
        dev = [ex["tap_samples"] - (ex["iop_cycle"] - c0) / 768 for ex in self.extra if ex.get("tap_samples") is not None]
        span_fields = self.end["agent_vsync"] - self.extra[0]["agent_vsync"]
        sync = {"tap_samples_total": n, "rate": rate, "first_loop_top_sample": s0, "last_loop_top_sample": s1,
                "audio_wav_samples": s1 - s0, "audio_wav_seconds": round((s1 - s0) / rate, 3),
                "rows": len(self.rows), "agent_vsync_span": span_fields,
                "expected_by_vsync": round(span_fields * rate / emrec.TICK_HZ, 1),
                "samples_minus_vsync_expectation": round(s1 - s0 - span_fields * rate / emrec.TICK_HZ, 1),
                "iop_cycle_sample0": c0,
                "loop_top_count_minus_spu2_clock": {"min": round(min(dev), 3), "max": round(max(dev), 3)},
                "audio_start": self.info.get("audio_start"), "audio_stop": self.info.get("audio_stop")}
        (self.out / "audio_sync.json").write_text(json.dumps(sync, indent=1, default=str) + "\n")
        self.notes.append(f"audio: fork SPU2 tap, {s1 - s0} samples ({(s1 - s0) / rate:.1f} s) over the logged "
                          f"span; row af = sample index at the row's loop top")


def title_delay_plan(args, rec: emrec.Recording) -> tuple[list[int], int | None, dict]:
    """--fork-title-delay N -> ([N], None); auto -> (0, 1, .., runs - 1) and the
    port's frame index at the New Game movie's entry (emrec.new_game_movie)."""
    v = str(args.fork_title_delay)
    if v != "auto":
        return [int(v)], None, {}
    ng = emrec.new_game_movie(rec)
    if ng is None:
        raise SystemExit("--fork-title-delay auto: the recording has no movie in its title (no New Game movie)")
    if rec.header.get("source") != "native-port":
        log(f"warning: the recording's source is {rec.header.get('source')!r}, not native-port: its counter "
            f"column may not be the port's main-loop counter")
    runs = max(1, int(args.fork_title_delay_runs))
    return list(range(runs)), ng["frame_idx"], {"port_new_game_movie": ng, "runs_allowed": runs}


def run(args, rec: emrec.Recording, out: Path) -> int:
    t0 = time.monotonic()
    extra_k = tuple(int(k) for k in args.fork_extra_k.split(",") if k) if args.fork_extra_k else ()
    delays, target, auto = title_delay_plan(args, rec)
    import signal

    def on_term(signum, frame):          # a killed driver must still close its session (lock, emulator)
        raise KeyboardInterrupt(f"signal {signum}")
    old = signal.signal(signal.SIGTERM, on_term)
    tried = []
    try:
        for n, delay in enumerate(delays):
            last = n + 1 == len(delays)
            player = ForkPlayer(rec, out, args.stride, audio=args.audio, field_k=args.fork_field_k,
                                extra_k=extra_k, max_ticks=args.max_ticks, tail=args.tail,
                                title_limit=args.title_limit, mtvu=args.fork_mtvu, renderer=args.fork_renderer,
                                app=args.fork_app, present=not args.fork_no_present, title_delay=delay,
                                phase_target=target, log_name="emulator.log")
            if target is not None:
                log(f"title delay {delay}: the port entered the New Game movie on frame index {target}")
            t_run = time.monotonic()
            try:
                player.run()
            except PhaseMismatch as exc:
                player.log_name = f"emulator_delay{delay}.log"
                logs = out / "pcsx2_logs"
                if (logs / "emulator.log").exists():
                    (logs / "emulator.log").replace(logs / player.log_name)
                tried.append({"delay": delay, "entry": player.info.get("ng_movie_entry"),
                              "title": player.info.get("title"), "seconds": round(time.monotonic() - t_run, 1),
                              "lock_wait_s": player.info.get("lock_wait_s"), "result": "other frame index"})
                log(f"{exc}; " + ("no delay left" if last else "trying the next delay"))
                if last:
                    (out / "title_delay_scan.json").write_text(json.dumps(
                        {**auto, "target_frame_idx": target, "tried": tried, "chosen": None}, indent=1,
                        default=str) + "\n")
                    raise SystemExit(f"--fork-title-delay auto: no delay in {delays} enters the New Game movie "
                                     f"on the port's frame index {target} (out/title_delay_scan.json)")
                continue
            if target is not None:
                tried.append({"delay": delay, "entry": player.info.get("ng_movie_entry"),
                              "title": player.info.get("title"), "result": "chosen"})
                player.info["title_delay_auto"] = {**auto, "target_frame_idx": target, "tried": tried,
                                                   "chosen": delay}
                (out / "title_delay_scan.json").write_text(json.dumps(player.info["title_delay_auto"], indent=1,
                                                                      default=str) + "\n")
                log(f"title delay {delay} chosen: the New Game movie entered on frame index "
                    f"{player.info['ng_movie_entry']['frame_idx']}, as on the port")
            break
    finally:
        signal.signal(signal.SIGTERM, old)
        log(f"no emulator process left: {not __import__('ps2').emulator_running()}")
    # the run-time cross-check of the draw-environment layout: every captured row must resolve to
    # exactly one slot drawing into the shown buffer (register addresses checked), that slot must not be
    # +0x9C's (the list built last, tick t + 1's), and context 2 must agree with context 1
    drawn = [ex["frame"].get("drawn", {}) for ex in player.extra if "frame" in ex]
    lines = {}
    for d in drawn:
        lines[d.get("line")] = lines.get(d.get("line"), 0) + 1
    resolved = [d for d in drawn if d.get("line") is not None and "slot" in d]
    player.info["drawn_check"] = {
        "captured": len(drawn), "resolved": len(resolved),
        "not_slot_9c": sum(1 for d in resolved if d.get("slot_is_not_9c")),
        "ctx2_equal": sum(1 for d in resolved if d.get("ctx2_equal")),
        "fallback": sum(1 for d in drawn if "note" in d)}
    log("draw-environment cross-check: " + ", ".join(f"{k} {v}" for k, v in player.info["drawn_check"].items()))
    emrec.write(out / "ps2.rec", {"source": "pcsx2-fork", "mode": "playback-log", "state": "cold boot",
                                  "stride": args.stride, "frames": "gs_field", "field_k": args.fork_field_k,
                                  "title_delay": player.title_delay,
                                  "audio": "fork-tap" if args.audio else "none"}, player.rows)
    (out / "ps2_extra.json").write_text(json.dumps({
        "emulator": "fork", "notes": player.notes, "seconds_total": round(time.monotonic() - t0, 1),
        "captures": player.captures, "info": player.info,
        "first_vsync": player.extra[0]["vsync"] if player.extra else None,
        "end_vsync": player.end["vsync"] if hasattr(player, "end") else None,
        "rows": player.extra}, indent=0, default=str) + "\n")
    log(f"{len(player.rows)} ticks, {player.captures} frames (drawn half lines {lines}), title delay "
        f"{player.title_delay}, notes: {player.notes}")
    return 0
