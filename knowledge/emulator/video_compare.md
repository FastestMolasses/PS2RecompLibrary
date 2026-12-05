# Videos: side-by-side comparison and the commentary run video

Use this when you need to *show* fidelity (original and port side by side, driven by
the same inputs) or publish a recorded run with captions and chapters. Two pipelines,
one set of rules: exact pixels, exact sound, one lossless master, nothing invented.

Related: [determinism_and_replay.md](determinism_and_replay.md), [capture_recipes.md](capture_recipes.md)
sections 9 and 10, [../ps2/display_and_fields.md](../ps2/display_and_fields.md),
[../ps2/spu2_audio.md](../ps2/spu2_audio.md). Tools: `../../tools/video/`
(`video_compare/` and `youtube_video/`; README there lists status per file).

## 1. Output rules (project convention; apply to both pipelines)

- **One master**: mathematically lossless video (H.264 lossless RGB, or FFV1) with
  uncompressed PCM audio in an `.mkv`. **No compressed copies**; the owner encodes for
  sharing themselves.
- Sound: the original's (comparison video), or the run's own tap (run video).
- **No added subtitle line.** Keep the title, side labels, speed badge, load tags,
  sound note and end card; the game's own subtitles are already on both sides.
- Nearest-neighbour scaling only; never blend frames; no CRT effect.
- After writing, **decode the master again and compare its raw frames (and PCM) by
  hash** with what was composed. A mismatch fails the stage.
- The comparison tool's defaults in the source (MP4, no audio, speed 2, a subtitle
  option) predate these rules: the rule overrides the defaults (`--lossless --audio
  original|both`).
- Everything produced is disc-derived: ignored folders only.

## 2. Side-by-side comparison (original vs port)

### 2.1 Shape

1. **Record a session** once: a per-tick playback log (pad, phase, area, position).
2. **Original pass**: the emulator plays the log; captures fields and sound.
3. **Port pass**: the port plays the same log headless; captures its fields and sound.
4. **Compose**: pair frames by (segment, offset), lay out left/right, write the master
   and a drift report.

### 2.2 The shared record

One text format for both sides, one row per main-loop step: step, main-loop counter,
movie flag, phase, buttons, sticks, area bytes, load/cutscene/task state bytes,
position and heading, then the segment and offset played, capture index and audio
sample index. A row whose counter does not advance is a movie step. Phase comes from
the state at the tick's start: title, load, cutscene/menu, play. A segment is a run of
one phase.

### 2.3 The original pass (what made it repeatable)

- **Start**: a cold boot with a fixed RTC, then a title driver that presses on a
  schedule while the fade is idle. (No dependence on an old save state.)
- **Ticks**: one stop per main-loop top.
- **Same-tick input**: a persistent stop probe at the main loop's return from its
  input step, where the processed pad block the port would compute is written. The raw
  pad is also set for raw readers.
- **Movie skip at an emulated point**: a stop probe at the movie driver's entry sets
  the button there. A host-polled skip committed New Game 3 vsyncs apart between runs
  and changed the field phase of everything after.
- **Fields, not frames**: read the displayed field from GS memory at the loop top
  where the buffer is complete and untouched (capture_recipes section 9); software
  renderer only. Record each field's half-line draw offset.
- **Sound**: the emulated-time tap; each row stores the tap's sample position; the
  WAV is cut to the logged span.
- Speed (**measured**): a whole first level in about 6 min on the fork (44.7 min on
  the legacy emulator with a save state per captured frame).

### 2.4 The port pass

- Headless, uncapped, input-replay switch; writes its own playback log.
- Captures the exact field its tick built, plus a small text with the field's
  placement, through one ordered stream (a FIFO) so there are no races.
- Where a GPU overlay pass drew over the field (text, fades), the presented frame is
  box-averaged over each field pixel's footprint; sampling once per pixel dropped thin
  glyph strokes.
- Sound rendered offline on the game thread, a fixed number of samples per tick.

### 2.5 Alignment (never by wall time, never by counter)

- Inside a segment, offset k on one side pairs with offset k on the other.
- At a phase change each side takes the next recorded segment on its own first tick of
  that phase, so each side waits for its own load or cutscene.
- A one- or two-tick phase flicker the recording lacks continues the current segment;
  very short recorded segments may be skipped to find a match; a long overrun is a
  desync.
- Frames are captured at offsets that are multiples of a stride in every segment.
- **Loads**: `trim` drops the longer side's middle load frames (keeping first and
  last, so fades line up) and tags it; `hold` holds the shorter side's last frame.
- Speed-up drops frames; sound goes through a tempo filter with pitch kept.
- A side that stops (the port fail-stops in an unported area) holds its last frame,
  tagged "held", while the other goes on.

### 2.6 The field phase (the lesson that cost a re-run)

Pairing by tick alone is not enough for interlaced output. Each field is drawn on a
whole or a half line; if the two sides are on opposite half lines the pictures differ
by half a row everywhere. In an early demo about 29% of frame pairs were half a line
apart and the tick pairing could not see it.

- Record each side's half line per captured frame and report "pairs on the same line"
  per segment.
- Move the original's phase with a deterministic lever (hold the title driver back N
  ticks; `auto` scans for the delay that enters the first movie on the port's frame
  index).
- When they still differ, find out which side's *code* decides the field; emulated
  drive/IOP timing that delays a teardown is not something a host-speed port copies.

### 2.7 What the video and report surface

- **Drift report**: for every play/cutscene tick both sides played at the same
  (segment, offset), position and heading compared bit for bit: count of bit-exact
  ticks, first tick past tolerance, largest difference.
- **Segment lengths per side**: where loads, cutscenes or behaviour differ.
- **Field phase per segment**; frames with no field or a single colour.
- Known limit: random effects differ unless the RNG stream is also aligned
  (determinism_and_replay section 11).
- It found real port bugs: an overlay pass that ignored the field's half line (bands
  and text half a row off on a third of the frames).

## 3. The run video (captions and chapters from the timeline)

### 3.1 Principles

- **No re-recording.** A window of a kept take is replayed exactly (its own pad log,
  start state, block mode, card) with the frame store's fields and the audio tap on.
- **Prove the capture is the take**: the replay runs on to the take's last vsync and
  its machine is compared with the take's end record. Where a renderer difference
  makes the end machine differ with nothing shown differing, fall back to comparing
  the replay's own input log, every game field of every row, and the recomputed
  timeline events; record which proof was used.
- **Nothing without a recorded source**: every caption entry names its source
  (timeline beat, monitor event, plan section).
- Be honest in the text about what the "AI plays" means
  ([ai_guided_play.md](ai_guided_play.md) section 1).

### 3.2 Take boundaries

A capture that starts at a state load shows one black field first, and the tap's
sample 0 is one vsync late. So a whole-take capture runs a **tail of 3 vsyncs** into
the next take (playing its first pad entries), and a `join` check proves the boundary:
take A's tail field and sound must equal take B's corresponding field and sound byte
for byte, on the same half line. A multi-take clip shows each take's fields 2..n+1
with sound cut at each part's own marks. Measured sound-vs-picture drift over a 941 s
clip: under 1 ms.

### 3.3 Field presentation

Each field is line-doubled at its own interlaced position: a field drawn on the half
line is placed one output line lower, so the half-line offset cancels and the picture
does not bob. Nearest neighbour, nothing blended. The half line comes from the draw
environment whose frame buffer is the displayed one; fields nobody's draw environment
names (movies, loads) go on the whole line.

### 3.4 Archive first, compose later

- Pack each capture into a **native archive**: the raw fields as lossless video, a
  small JSON (per frame: vsync, half line, the vitals sampled; per vsync: audio mark),
  the tap WAV and the capture record. Decode and hash before deleting the store.
- Sizes (**measured**): frame store about 150 KB per field; packed native about 49 KB
  per field plus PCM; a 1440p lossless master about 2.35 GB per 2 minutes. Whole run
  (3 h 14 min, about 700 k fields), estimated: archive about 36 GB, master about
  226 GB. Low-resolution sources still make huge lossless masters once upscaled: keep
  the native archive as the durable artefact.
- The whole-run loop: per take capture -> verify -> pack (beside the next capture) ->
  join with neighbours; at most one store waiting for its packer; a free-disk floor
  checked before each capture; a manifest listing every take's fields, hashes, proof
  kind and join result. A take that diverged in replay is skipped and listed, the run
  goes on; any other failure stops it.
- **Status**: the whole-run loop ran only on a sample of takes in the source project
  (the owner then chose to record the run video from the port instead, section 3.7).
  Treat the emulator-side loop as **unverified at full length**.

### 3.5 Caption script and chapters

One JSON per take, all times in take vsyncs:

- `objectives` (one per timeline beat), `locations`, `events` (ticker lines from
  timeline events and the threat monitor; a vital only when it crosses a mark; many
  item events on one tick folded into one line), `notes` (the plan, written by hand or
  by an agent). Every entry has a `source`.
- A re-draft keeps existing hand-written entries.
- Chapters are the recorder's `chapters` view over the kept chain (minimum spacing,
  merged labels).
- Text must fit the font's glyph set and the bar width, or the composer stops.
- Do not copy game dialogue into scripts; describe.

Example script: `../../tools/video/youtube_video/scripts/example_take.json` (invented
captions).

### 3.6 Layout that the owner settled on

- Standard 1440p canvas; the picture fills the height at 4:3 with nearest-neighbour
  scaling in whole multiples per row/column, so the original field can be read back
  bit for bit. (The field height divided none of the video site's standard heights,
  hence a canvas chosen for it.)
- **Nothing over the picture.** Information only in the side bars: left = location,
  objective, events (newest first, limited count); right = the plan notes. No title,
  clock or footer.
- The bars are drawn in the game's own look (its font and menu art read at render time
  from the project's locally exported assets, never committed or shipped).
- Make the **base video first** (picture and sound only), compose bars afterwards.

### 3.7 The run video recorded from the port

The owner's decision in the source project: the published run is recorded **from the
native port**, not the emulator, because the video shows off the port. The takes and
the captions stay the original's; only the pixels and the sound come from the port.
Tool: `tools/video/youtube_video/port_run.py` (reference), `port_compare.py`.

- **One process, the whole chain.** The port plays the stitched recording of every
  kept take from the boot, headless and unpaced, exactly as its replay check does
  (same stitched recording, drive-replay table, empty card folder). One process
  means no take-boundary tails, no black first field and no joins to prove: the
  master's frame f is the run's frame f. The lead-in (boot to the first take's
  start state) is played and not kept.
- **Two port switches** make it possible (project convention; add their equivalents
  to your port): one capture per main-loop step for *every* step (title, movie,
  load and game steps alike), and a render target that is the display itself at
  its native size, so a capture is the picture before any window scaling. They are
  recording aids, never profile or launcher options; the capture target makes the run
  headless, and the start-at-an-area switch refuses it. The library's copies carry
  both (`runtime/core/replay/em_replay.{c,h}`: `EM_REPLAY_CAPTURE_ALL`;
  `runtime/gfx/metal/em_gfx_metal.m`: `EM_CAPTURE_DISPLAY`; both `reference`).
- **Nothing raw on disk.** Captures stream through a FIFO; the offline mix streams
  through a second FIFO into one-minute spool chunks that are deleted once every
  finished take is past them.
- **Store a frame as a field when it is one.** A picture that is exactly a field
  line-doubled at its half line is stored as the field (`fields.mkv`); every other
  frame (movies, the title, pages the GPU draws) as a full picture (`full.mkv`).
  `native.json` lists per frame: index, half line or `"full"`, the **caption
  vsync** (the original take's vsync of the tick that step played) and the step.
  The caption vsync is what lets caption scripts timed on the original apply
  unchanged. Each stream is decoded again and hashed before the take is accepted.
- **Sound aligned by construction.** The offline mixer renders a fixed number of
  samples per step, so step n's samples are a closed formula of n (NTSC at 48 kHz:
  800.8 a step, sample `n * 4004 // 5`); a take's sound is cut at step boundaries.
- **Check while recording.** Every played tick is compared with the recording
  (position, heading, area) as it is captured. The run stops, killing only the
  port it started, on a fault or fail-stop line, a tick off the recording, a take
  whose decode check fails, the port's error exit, or low disk: cleanly at a take
  boundary (it names the take to resume from; a fast-forward to that take's first
  tick, then record), or inside a take (kept as partial).
- **Prove that capturing changes nothing** before trusting a long run. Measured in
  the source project over the first 40,000 ticks: the per-step state digests of
  the capture run and of the no-render replay check were identical, the playback
  logs identical in every column but the two capture columns; a part recorded
  after a fast-forward equalled the continuous run on all 900 frames and all
  720,720 samples across a take boundary; two separate runs hashed equal.
- **A resume by fast-forward starts with a cold screen** (**measured**; this refines
  the line above, which held for the take it was tried on). The fast-forward draws
  nothing, so at the resume point the screen holds no earlier frame. When the resume
  point is a segment's first tick, the first two fields differ from the continuous run
  (effects that read the previous frame). **Resume one take earlier and keep only the
  later take.** The same applies to a take re-recorded after a fix and swapped into a
  finished run: prove the swap picture by picture (per-frame hashes) against the run's
  own copy; in the source project only the movie frames differed, every other frame and
  the whole sound file were byte-identical.
- **A window that stops exactly on a take's last frame loses that frame's last sound
  samples** (the finish check fails with "the sound ends at sample ..."). Give the
  window two frames more; the stop then overruns into the next take, whose folder is
  written without a partial mark, so delete that folder before resuming there.
- **Done once, end to end** (**measured**, the source project): 79 takes, 698,138
  frames, 3 h 14 min, 38.6 GB, every join proven and every tick on the recording, in
  two parts (the first stopped cleanly for disk space after 74 takes; plan the disk for
  the whole run, the rate projection of 0.20 GB a minute held).
- **Measured** (Extermination, 512x448 pictures, one M1): 50-75 frames a second
  with the encoders niced, about 3 h for a 3 h 14 min run; 0.16-0.24 GB a minute,
  about 38 GB for the run. Lossless codecs on 1,500 fields, relative size: x264rgb
  `-qp 0` veryslow 1.00, slower 1.02, lossless x265 1.12-1.41, FFV1 3.2.
- **Compare with the original's archive of the same take** (`port_compare.py`; a
  measure of residuals, not a gate): choose one constant display delay for the
  window (the two sides key a tick to vsyncs a constant number of fields apart;
  3 in the source project), then report per frame the share of differing pixels
  and per second the best-lag sound correlation and level. Extermination example:
  field frames differed in 0.026% of their pixels (median), GPU-drawn pages in
  92% (the port drew that page with the GPU, the original through its GS page);
  SFX seconds correlated 0.61-0.93, streamed music and voice 0.9993-0.9998.
- **One offset per take is wrong inside a stretch that has its own lag** (*tool
  behaviour of our comparison scripts; measured*). A take's constant display delay and
  a narrow sound search (a tenth of a second around the caption alignment) fit play,
  not a movie: there the picture aligned at 24 vsyncs where the take's offset was 3,
  and the sound sat at a constant 14.6 vsyncs. The tools then compared different
  instants (movie picture numbers far too high) and reported correlation about 0.19
  for sound that was the same PCM (1.0000 at its own lag). **Search the lag per
  stretch** (per movie, per stream, per load) with a window wide enough to contain it,
  report the lag found beside the correlation, and call sound different only when no
  lag in the window brings the correlation up. A low correlation with a healthy level
  on both sides is the signature of a missed lag, not of different sound.
- **An open residual worth knowing about** (**unverified** which side owns it):
  measured against the capture, the port's sound trailed its own picture by about 9
  vsyncs in a movie and about 4 in play; the finished run measured the movies as the
  same pictures shown early (22 vsyncs in one take, 11 in another) with the picture
  about 5 vsyncs further ahead of its sound than in the original. Either the emulator's
  audio tap has its own latency, or the port starts a stream early, or the emulator's
  disc set-up before a movie is timing the port does not reproduce. Measure the tap's
  latency on a known click before attributing an audio/video offset to the port. The
  source project's owner parked these (2026-12-05): the reference recordings are to be
  regenerated on a newer emulator fork first, and small timing differences against the
  old ones are not chased until then. A residual measured against a reference that is
  about to change is provisional; say so beside the number.

### 3.8 A difference map in video time

When a published video is the port's, the honest companion is a list of where it
differs from the original, as video time codes. The source project's tool
(`<decomp>/tools/youtube_video/diffmap.py`, not copied: its input is that project's
residual list) does three things worth repeating:

- **known**: the documented residuals as places (an exact take and vsync range, every
  stretch where a given area is the location, whole takes, the GPU-drawn frame runs),
  resolved through the take timelines and the port archive's caption vsyncs;
- **measured**: per take that has both archives, the per-frame share of differing
  pixels and per-second sound correlation and level, written once to JSON so the
  thresholds can change without decoding again (about 13 minutes for a 3-minute
  take in the source project). Let it read the port archives from, and write its
  results to, folders given on the command line, so a scratch re-record of one take
  is measured without touching the run's own archives or measurements;
- **report**: stretches over a threshold (set from the measured baseline, not
  guessed: there a frame counted at 0.1% of its pixels with a baseline median of
  0.026%), merged when close, mapped to video time as (frames before the take +
  frame index) / rate. A take the port has not finished is placed by the
  original's vsync count and marked estimated.

Three refinements the finished run forced (**measured**, the same tool):

- **Re-measure when an archive is newer than its measurement.** A cached result outlived
  a re-recorded take and kept reporting a difference that had been fixed. Key the cache
  on the archives' modification times, not on the result file's existence.
- **Classify a stretch where most pixels differ instead of only flagging it.** For each
  such stretch take a few sample frames, search the original's field offset over a
  window wide enough for a movie (there -12 to +40 fields, with a one-line shift either
  way for field parity), and the sound's lag over a full second either side. Then the
  report can say which of three things it is: *the same pictures shown N vsyncs earlier
  or later* (a small mean difference once aligned: decoder rounding), *a page the port
  draws another way* (no shift lines it up and the frames are full pictures, not
  fields), or *the pictures themselves differ*. Only the last is a defect to chase.
- **Silence on both sides is not a difference.** A second whose level is under about
  -60 dBFS on both sides has no correlation to report; skip it.

## 4. Requirements and where they run

- ffmpeg with lossless RGB H.264 or FFV1 (native on the host). The legacy emulator's
  own media capture needed an FFmpeg of the emulator's architecture; the fork's tap
  and field reads need none.
- The emulator passes run under the run lock, hidden.
- Disk: check free space before a long capture; see sizes above.

## 5. Pitfalls

- A lossless clip looked "too big" for a low-resolution game: measure native vs
  composed sizes before promising a format.
- An end-of-run timeline can contain events that are not play (a new-game-plus reset
  rewriting the inventory): review captions near the ending.
- Two tick rates coexisted (exact 60000/1001 for encoding, 59.94 for clock
  conversion): harmless over a clip, about 0.01 s over the whole run; use one.
- Never re-encode the master to "fix" something; recompose.
- A side-by-side video is also a test nobody planned: the movie framing error
  ([../ps2/movie_playback.md](../ps2/movie_playback.md) 4.3) was in the port for
  months and was found by looking at the two pictures next to each other. When the
  port's picture looks a different *size*, measure the lit box at several instants
  before suspecting the capture path.
- After a port fix that changes pixels in one kind of stretch (movies), every kept
  take containing such a stretch needs re-recording from the port; keep a per-take
  list of which stretches each recording contains so that set is a lookup.

## Sources

- `<decomp>/docs/VIDEO_COMPARE.md` (sync, fork path, audio, drift report, field phase, limits, lossless master), `docs/FULL_RUN_PLAN.md` sections 8.8, 8.9 (including "The movies' framing", decomp `e5001ef7`, and "The whole run" with the diff-map's align pass, decomp `1452ef8f`), `docs/PCSX2_FORK.md` ("Video comparison on the fork", "Field timing probes"), `docs/LIBRARY_INBOX.md` (the resumed recording's cold screen, 2026-12-05)
- port `docs/STARTUP.md` (the two recording switches), `src/game/em_replay.{c,h}`, `src/gfx/metal/em_gfx_metal.m` (port `8817249c`)
- `<decomp>/tools/video_compare/*.py`, `tools/youtube_video/*.py` (including `port_run.py`, `port_compare.py`, `diffmap.py`)
- project memory: `comparison-video-format`, `youtube-commentary-video`
