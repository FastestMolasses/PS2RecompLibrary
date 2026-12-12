# The IOP on the host: sound-driver boundary, disc reads, streams and drive timing

Use this when a native port has to reproduce what the PS2's I/O processor did for the
game: the sound driver's replies, the EE-to-IOP command and DMA paths, disc reads,
streamed music and voice, and the question "how long does the disc take". It tells you
where to cut the boundary, what to translate, what to model, what to measure, and
which timings must never leak into the default build.

Claim labels used below: **[HW]** PS2 hardware/SDK fact (public, or measured as stated),
**[PCSX2]** emulator behaviour, **[Conv]** project convention, **[Ex]** Extermination
example. **unverified** marks what no measurement settled.

Related: [spu2_audio.md](spu2_audio.md) (voices, ADSR, mixing),
[movie_playback.md](movie_playback.md), [memory_card_and_saves.md](memory_card_and_saves.md),
[frame_timing_and_boot.md](frame_timing_and_boot.md),
[overlays_and_module_loading.md](overlays_and_module_loading.md) (the loader that shares
the drive), [../recomp/architecture.md](../recomp/architecture.md),
[../recomp/fidelity_method.md](../recomp/fidelity_method.md),
[../recomp/original_instruction_oracle.md](../recomp/original_instruction_oracle.md),
emulator recipes in [../emulator/](../emulator/). Code:
[../../runtime/core/iop_stream/](../../runtime/core/iop_stream/); tools:
[../../tools/iop/README.md](../../tools/iop/README.md); the audio-side capture tools
(sound-state capture, tick alignment) are in [../../tools/audio/](../../tools/audio/).

## 1. The principle: the code is the oracle, hardware timing is not reproduced by default

- **[Conv]** Reproduce exactly what the game's code does, including the field rate its
  logic counts (59.94 Hz NTSC). Do not reproduce time that comes from PS2 hardware and
  not from code: seek and read time of the drive, SIF DMA transfer time, the IOP's
  answer latency, slowdowns. In the default ("Original") profile the disc answers at
  host speed for loads, module loads and streamed audio alike.
- What that meant in practice **[Ex]**:
  - Every *step the code takes* around a read still runs, one per frame, in the
    original order: the "is the drive ready" query, the read call, the poll in the next
    field, the hold before a key-on, the loader's state machine. Only the drive's wait
    between "issued" and "done" disappears.
  - The measured drive time is one optional switch, off by default
    (`ps2_disc_drive_timing`), for players who want dialogue and loads on the PS2's
    frames. It is built from measurements and counts every read it had no
    measurement for.
  - Per-read timing that even the model cannot explain is served only by a
    **comparison-only replay** (section 7): a developer switch, never a player option,
    used so frame-exact comparisons against emulator recordings do not break on drive
    noise.
- Why: all drive and IOP timing was measured in emulators, and two PCSX2 versions
  disagreed with each other (section 9). Emulator I/O timing is not evidence of the
  console's, so baking it into the default would trade real fidelity (the code) for
  fake fidelity (one emulator's drive).
- Tell-tale that you crossed the line: a default-build test only passes if a read
  takes N fields, or a constant in game-logic code has no original instruction behind
  it.
- Corollary: host speed changes *when* things happen, so anything keyed on elapsed
  frames shifts (random-number draws during a wait, music refill phase, fan-blade
  phase counted from area entry). Compare such runs by aligned windows and by callers,
  not by absolute frame or by random values (section 10).

## 2. What the IOP does for a game (inventory pattern)

Do this census first: list the disc's IOP modules, mark stock SDK versus game-specific,
and decide per module whether the port translates, models or replaces it.

| Role | What the EE sees | Port treatment |
|---|---|---|
| IOP reboot image + stock I/O (`IOPRP*.IMG`, `SIO2MAN`) | nothing game-visible after boot | none: the boot's module loads become "the service exists" |
| Pad (`PADMAN`) | a pad state block the game copies each frame | host pad service writing the same block; see [frame_timing_and_boot.md](frame_timing_and_boot.md) for input latency |
| Memory card (`MCMAN`, `MCSERV`) | async card calls with result polling | host card service; see [memory_card_and_saves.md](memory_card_and_saves.md) |
| SPU2 access (`LIBSD`) | not called by the EE directly; the sound driver calls it | an SPU2 model behind the driver's libsd calls ([spu2_audio.md](spu2_audio.md)) |
| Sound driver (game or middleware `.IRX`) | a command queue in, a status block out, once per field | **translate** the parts the game's logic depends on; model the rest |
| CD/DVD (`CDVDMAN`/`CDVDFSV` in the reboot image) | "ready?", "read N sectors at LSN", "busy?", "break", "search file" | a sector reader over locally exported sectors, with two timings |

- **[Ex]** Extermination's disc carries `IOPRP20.IMG`, `LIBSD.IRX`, `MCMAN.IRX`,
  `MCSERV.IRX`, `PADMAN.IRX`, `SIO2MAN.IRX` and `SNDN2DRV.IRX` (the sound driver,
  0x3330 bytes of unoptimised code). Only the sound driver was read and translated.
  That the others are unmodified stock SDK modules was assumed, not checked
  (**unverified**: the module census was a roadmap item that was never run).
- **[Conv]** A translated IOP module is treated like game code: its instructions are
  read locally from the user's disc, never reproduced in the repository, and the
  translation is proved by an original-instruction oracle (section 10).
- Rule: translate IOP code only where EE-visible state depends on it. For streams that
  was the driver's command copy, the per-tick command drain and status snapshot, the
  stream commands, the play-address scan, the transfer queue and its consumer, and the
  bank upload with its completion callback. The SFX voice commands went to a separate
  native SFX path.

## 3. The EE-to-IOP boundary as the EE sees it

Model these five contracts; everything else is behind them.

1. **Command queue (EE side).** The game queues fixed-size commands into an EE array;
   one RPC per field ships them. **[Ex]** 4 words per command, at most 255 per
   exchange; a full queue returns -1 and the command is dropped (the port keeps the
   drop). One queue is shared by SFX, streams and bank uploads.
2. **The per-field exchange.** **[Ex]** once per field RPC function 0x64 sends the
   queued commands and returns a 0x200-byte status block (modelled at the field's
   start; the fork measured it about 7.7 half-lines after the vsync).
   The reply holds the driver's **last tick's snapshot**, not the result of the
   commands just sent. Consequences the port must keep:
   - A command takes effect at the next driver tick after the exchange; its visible
     result (an envelope word, a stream cursor, a completion count) reaches the EE at a
     later exchange. Measured: envelope words lag two driver ticks; a transfer's
     acknowledgement count reached the EE at the exchange two fields after the call
     that queued it (v2.6.3).
   - The EE's copy of a stream cursor is "the IOP's value or one transfer behind it".
3. **Driver tick.** The driver thread sleeps on a hardware timer. **[Ex]** it arms a
   repeating compare of 64 H-lines, so it wakes every 128 half-lines, about 4.1 times
   per field. Each wake drains the command ring, snapshots status, scans voices'
   play addresses and runs one transfer-queue entry. The phase of this grid against
   the field is **unverified** on hardware (section 9).
4. **SIF DMA (EE memory to IOP memory).** The EE starts a transfer of a descriptor
   (source, destination, size) and polls a status call. **[PCSX2]** measured on the
   fork: the status query made *in the same call that started the transfer* answers
   "pending", the next call's query answers "done". That single extra call was the
   whole difference between an 8-call and a 9-call sound-bank load. Default: done at
   the first query (host speed). With the drive switch: pending once, only for the
   one transfer size that was measured; every other size stays host speed and is
   counted as unmeasured.
5. **IOP heap RPC.** The EE asks the IOP kernel for blocks and passes their addresses
   to the driver. **[Ex]** captures show first fit in 0x100-byte units above a first
   free address that depends on what the loaded modules left (a measured constant,
   not derivable). The model must be first fit *with free*: bank uploads allocate,
   upload and free, and always got the same address.

Rules:
- **[Conv]** Keep the EE functions that pack commands as translations (they are game
  code); put the model boundary at the queue, the status block, the heap calls, the
  DMA calls and the disc calls.
- **[Ex]** Only SIF RPC (the sound exchange, the IOP heap calls, the drive server) and
  SIF DMA (the bank upload) were on the paths that were read. Whether the game also
  registers SIF command handlers of its own was not examined (**unverified**).
- **[Conv]** State a model as a model. Keep a table "model, value, evidence, status"
  next to the code, and say for each row which capture pins it and which mutation
  survives (a row that no check can refute is a stated model, not a finding).
- Tell-tale that the exchange order is wrong: status-dependent game logic is off by
  exactly one field in every test (the status was copied after the field's ticks
  instead of before).

## 4. One clock for the IOP side

- **[HW, public]** NTSC field = 262.5 lines; SPU2 output is 48000 Hz.
- **[Conv]** Count IOP time in half-lines: field = 525 half-lines, driver tick = 128
  half-lines, samples = 572/375 per half-line (800.8 per field). Derive fields, ticks
  and samples from one counter so they cannot drift.
- **[Ex, measured]** 800 samples per field (a 60 Hz assumption) fails long captures;
  800.8 holds 140 s into a stream. One driver tick per field fails too.
- **One timer, one grid.** The driver has one thread and one timer; SFX commands and
  stream commands ride the same ticks. The port first ran two grids (the stream
  backend's from boot, the SFX side's from the first level load) and later had to
  unify them. Symptom: a voice's end reaches the EE's status block one exchange apart
  from the recording.
- **Clock domains [Conv].** The game thread renders exactly one field's samples per
  field into a ring; the audio device drains at its own 48 kHz. So the frame pacing
  must run at the original field rate, or the ring over/underruns (count both). Tests
  that run uncapped must count and drop, not block.
- The tick grid's phase is a *comparison knob only*: a developer switch that shifts
  the grid by N half-lines (and a second one that re-aligns it at recorded counters
  from a capture). Unset, logs must be byte-identical to the build without the switch.

## 5. Disc reads and streams

### 5.1 Addressing and what to export

- **[Ex]** The game addresses stream data by absolute disc sector: at boot it looks up
  each stream file's start sector in the disc directory, and per-clip tables in the
  boot ELF give sector offset, byte size and loop row. Keep that addressing: the
  native reader takes the same (sector, count, destination) arguments.
- **[Conv]** Export only the sectors the game can ask for, with their original sector
  numbers, into one local container (ours: header, the file start sectors, the clip
  rows verbatim, the two search names, extents {lsn, sectors, offset, file}, data).
  A read of a sector that was not exported **faults**; nothing is substituted and no
  silence is played. A missing export stops the boot.
- Derive the cue list from the code's own tables (per-area stream table, spawn
  records' music word, message records' voice word, cues named by overlay code
  paths), and keep the provenance of every cue in the export's JSON receipt.
- Cost: every newly ported area first faulted at the read call with "sector not
  exported" because its cues were not in the list. Make "add the area's cues" a line
  in the per-area checklist.
- Prove the export: the capture checks compare every stream buffer half in IOP RAM
  and every SPU half in the save states with the exported sectors.
- The original retries a failed file lookup forever; the port faults instead
  (**[Conv]**: never hang where the original would spin on missing data).

### 5.2 The stream pipeline (pattern, with the measured shapes)

```
disc sectors --read sequencer--> IOP buffer (per lane, two halves)
   --driver transfer queue--> SPU RAM buffer (per voice, two halves, loop flags)
   --voice playback--> play address crosses a half --> next transfer
   --status snapshot--> EE cursor word --> EE asks for the next disc read
```

- **Lanes [Ex].** Three lanes: lane 0 music (two voices, L/R interleaved in one IOP
  buffer), lanes 1 and 2 voice (mono). A 16-slot ring queues voice cues; a consumer
  hands a slot to the first idle voice lane.
- **Read sizes [Ex].** IOP buffer 0x10000 bytes per lane; a read fills one half:
  16 sectors at most. That bound is also the drive model's read-time assumption.
- **SPU side [Ex].** Each voice has an SPU buffer of two halves of 0x2000 bytes. The
  driver de-interleaves (stride 1 mono, 2 stereo) into a staging buffer, writes the
  ADPCM flag bytes itself (the stream files carry none): four bytes, on the first and
  last block of each half, so that half A starts the loop and the end of half B jumps
  back to it. Without them the voice runs off the buffer; the oracle's mutation
  "first-half flag bytes wrong" is caught against captured SPU RAM.
- **Cursor [Ex].** The driver compares the voice's play address with the half
  boundary each tick; a crossing queues the next transfer and advances a cursor
  (offset of the next chunk in the IOP buffer, wrapping at the buffer size). The EE
  reads the cursor from the status block; a half change requests a disc read.
  Stereo lane: the cursor steps by 0x4000; mono: by 0x2000; 0 after key-off, and the
  EE ignores a 0.
- **Read sequencer [Ex].** One state machine over all lanes, one step per field:
  phase 0 scan lanes round-robin for a pending read; phase 1 query "ready", then
  issue the read; phase 2 poll; done marks the lane, a lane that no longer wants the
  read issues a break. Its arbitration is game code and stays exact: which lane is
  served first decides voice latency (section 8).
- **Holds [Ex].** Game code holds a lane before key-on (a hold byte set by the
  message service, cleared by the frame steps), so a key-on comes a fixed number of
  fields after the read lands. These holds are code: keep them in both timings.
- **Duration and end.** A lane's lifetime timer is computed by game code from the
  clip's byte size with EE float operations; translate it with the project's EE float
  model (integer-only helpers on raw binary32 words), not host floats.
- How the backend feeds SPU2: the driver's libsd calls (set/get param, switch,
  address, voice transfer, transfer status) are applied to the port's SPU2 voice
  model; see [spu2_audio.md](spu2_audio.md) for decode, envelope, pitch and mixing.
  The stream voices are rendered on the game thread field by field into a lock-free
  ring that the audio callback sums with SFX.

### 5.3 The loader shares the drive

- **[Ex]** Module and area loads read through a different libcdvd call than the
  stream lanes, but it is the same physical drive. Two consequences:
  - The loader is **gated** by the stream sequencer: it does nothing while a stream
    read is in flight (a game-code test on the sequencer's phase byte). Keep the gate.
  - With drive timing on, a loader read moves the head, and the next stream read
    pays for it (section 6.3). Wire a "read hook" from the loader's drive to the
    stream drive.

## 6. Timing: host speed, the drive model, and what each gives

### 6.1 Host speed (default)

- A read is done at the first "busy?"/"ready?" query after the call that issued it,
  whatever the distance. An abandoned read lands at the next ready query; a break
  before any query drops it.
- Keep the head position and classify every read by the model's distance class even
  at host speed, and print the counters with the mode at the end of a run. That makes
  "how much drive time did we remove" a reported number, not a guess.
- **[Ex] what host speed changed** (first level): each voice read 1 field instead of
  7; the opening's stream request reaches key-on in 7 fields instead of 27; first
  player control 21 frames earlier; a status page's module load 10 loader dispatches
  instead of 24; the New Game loads 8 + 20 dispatches instead of 68 + 186 and the
  load veil 55 frames instead of 258.

### 6.2 The drive model (optional switch)

Built from one capture set that sampled, at every main-loop top, the lanes' bytes and,
at every vsync, the drive's status and position registers (209 reads).

| Rule | Evidence | Label |
|---|---|---|
| One read at a time; "ready" only when the read in flight is done, also one the EE abandoned | the opening: the new read waited 16 fields for the abandoned one | [PCSX2] |
| Position = sector after the last read; a read starts with a seek whose length depends on signed distance | 110 idle samples equal the last read's end | [PCSX2] |
| After the seek, a read of up to 16 sectors completes within one field | all lane reads; a 161-sector module read took 7 fields | [PCSX2] |
| Seek 0 fields for contiguous / read-through, 2 for a near seek, 6 for a far seek | 119 + 1, 12, 73 reads; classes measured in both directions | [PCSX2] |
| A distance outside every measured range takes the nearest measured class and is counted | 2 of 419 route reads | [Conv] |
| A read with no known position (first read, or after a break) is a far seek | not captured | [Conv], **unverified** |

- The classes have a one-field spread (18 of 73 far seeks took 7, not 6) that follows
  the sub-field phase of the EE's poll, which no capture records. The model serves
  the majority. 186 of 205 reads match exactly, 19 are one field off.
- **Record the counting convention with the number.** A read with `s` seek fields
  completes at the `(s + 1)`-th poll after its issue frame. An earlier note said "16"
  for a case that is 17 in these terms (it counted only the seek-status fields and
  missed that the read status lasted 2 fields). With 16, first control comes one frame
  early and the opening's random-number order no longer equals the capture's.
- A model fitted on one area does not transfer: in the next area the far seeks
  (beyond the measured range) took 6 on 7 reads and 7 on 9, with no pattern in
  distance, field parity or idle time. The model was left unchanged and the replay
  (section 7) was built instead of adding a rule nobody could justify.

### 6.3 The first stream read after a loader read

- **[PCSX2, measured in three cases]** the first stream read after a module-loader
  read sought 17 fields, far beyond its distance class: the opening's area music
  after the New Game's last load, and the music's resume after each status page's
  module load. A resume with no loader read in between took the near-seek time.
- Rule under the switch: every read the loader's drive accepts moves the stream
  drive's head and arms a 17-field seek for the next stream read; a break forgets it.
  Loads that no capture measured take the same value and are counted separately.
- Whether this is real drive behaviour or an emulator artefact after a non-stream
  read is **unverified** (it is not visible from the game side).
- Effect when it was missing: first control 11 frames early and the music 15 fields
  early after every status page, with the switch on.

### 6.4 Loader reads under the switch

- Count loader time in **dispatches of the loader task** (one per frame), not
  seconds. A load is "the loader's own steps" + "busy polls". **[Ex]** a page module:
  10 steps + 14 busy polls = the captured 24 frames.
- Key a measured read by *file, sector inside the file, sector count*, never by
  absolute LSN, so a rebuilt or re-laid-out image still matches (a mutant keyed by
  absolute LSN was caught by a relocated-pack test).
- Deriving busy counts from a capture that sampled the task record about twice per
  frame is frame-exact only within the sampling; inline probes at the read call and
  at the poll's return (fork) give exact counts: a read issued in tick `i` whose
  first "done" poll runs in tick `j` took `j - i - 1` busy polls.
- Any read without a measurement is answered at host speed and counted. Nothing is
  extrapolated.

### 6.5 What is deliberately not modelled

Sub-field timing of polls; SIF DMA time beyond the one measured transfer; the IOP's
upload acknowledgement latency (the two emulators disagree by 6 calls); the driver
tick's phase; the
boot's and the movies' own reads (the first stream read has "no position"). Not in
this list any more: the sound output's reverb, interpolation and core stage, which are
**open work**, not a decision ([spu2_audio.md](spu2_audio.md) section 7).

## 7. Drive replay: per-read timing recorded from the emulator (comparison only)

Use it when a frame-exact comparison against a long emulator recording breaks only on
drive timing. **[Ex]** a continuous comparison of the whole game stayed exact for
about 403,000 ticks and then broke at three places, all of them the model's one value
per distance class against the emulator's per-read spread. With the replay it is exact
on all 674,917 ticks.

- **What is recorded** (three kinds, one table file):
  - stream reads: `counter sector count fields`
  - loader reads: `L counter file sector sectors busy`
  - sound-bank transfer answers: `B counter end calls answers` (the status and
    acknowledgement answers in call order, as letters)
- **How it is recorded [Ex]** ([../../tools/iop/](../../tools/iop/README.md),
  `record_drive_replay*.py`): replay a kept
  recording on the emulator from its own start state and inputs, and
  - sample, once per main-loop tick, the main-loop counter and the read sequencer's
    bytes (phase, lane, each lane's sector, count and state). A read is issued when
    the phase goes "query" to "poll"; its seek fields are the following samples still
    polling that lane; it ends when the sequencer marks the lane done. A poll phase
    left without the mark is a break and is left out;
  - for the loader, put inline log probes on the read call's entry and on the poll's
    return;
  - for the bank transfer, log probes at the status call's return, the
    acknowledgement test's returns and the transfer function's call sites.
  The fork's inline probes and watch tables are built to have no observer effect; on
  the older emulator the per-frame reads were checked instead (a stretch run with and
  without the extra IOP read: 299 common frames identical).
- **Refuse what did not reproduce.** The replay that records a table must reproduce
  the recording (machine hashes and cycle count at the end). If it does not, the
  table is written under a `.diverged` name that no tool reads. A re-derived table
  that differs from an earlier one keeps the old one beside it (`.superseded-<time>`).
- **Keying.** Key each entry by the recording's main-loop counter *of the tick that
  issued the read*. The first tables keyed one tick later (the first sample that
  showed the poll phase): 2115 of 2321 reads were then served off their counter;
  keyed on the issuing tick, 238.
- **Mapping the run's counter to the recording's.** Two ways:
  - anchors per phase (`@ phase first_counter`) when a harness aligns phases itself;
  - no anchors when the run plays recorded input: the input playback knows which
    recorded tick each played tick is, and maps the counter every tick.
- **Serving.** A read takes the nearest unserved entry with its sector and count
  within 2 counters; each entry serves one read; any other read takes the model.
  Report: entries served, served at another counter, served with fields other than
  the model's, reads with no entry inside the recorded span (first few listed).
- **Scope guard.** Only with the drive switch on; refused at host speed; never a
  launcher option; unset, tick logs must be byte-identical to the build without it.
- Even with every read served, a load can still be short: **[Ex]** one area load was
  17 frames short until the bank transfer's answers were recorded too. Record all
  three kinds before calling a load "the original's length".
- Open in the source project: with the replay, a few reads are still issued some
  fields away from the recording while every compared row is exact (the lanes'
  refill *request* timing follows the driver tick's phase, section 9). Until that is
  explained the lanes' read timing is not counted as original, only the compared rows.

## 7b. Drive latency is a function of where the head is (2026-12)

Evidence: port `docs/FINISH_LINE.md` sections 85-86, `tools/` drive-table replay.

- **Symptom of a drive-timing cause:** every scripted event after some point comes exactly one
  frame early (or late) while rand() and the frame counters stay equal. Look for a wait on an
  I/O-ready byte (a stream or load flag) before hunting code: sample the original's read
  sequencer at each loop top, replay its per-read drive timing into the port and the run goes
  row-exact (a seek-length model's one-field spread was the whole cause in one case).
- **A latency that looks random can be head position, counted over EVERY reader of the drive.**
  Screen-module header reads took 1 or 6 polls with no pattern in idle time or distance from the
  loader's own previous read, yet 247 of 248 follow from the distance to where the last read of
  any kind ended (the music stream's refills included): merge all readers' reads in time order
  before calling a latency noise. The chunk read right after the header depended only on its
  size (254 of 254). (Emulator measurement; the emulator's drive model, not a console.)
- **Do not fit a band to one failing far seek:** the emulator's 6 or 7 polls for a far seek
  followed neither distance, target, head nor idle gap over 868 recorded far reads. Replay the
  recording for that comparison instead (the drive-replay switch stays a comparison aid).
- A module read's drive time depends on the drive's state (the same header 1 or 6 fields), so
  record a capture's own reads with inline probes, not a fixed table.
- **A never-reset UI animation that pauses while its page module loads** turns each load's length
  into a rand() draw thousands of frames later: compare the per-visit busy-flag windows (port vs
  original) before tracing callers; a HUD/status animation driven by a clock that resets when the
  screen opens differs whenever module loads run at host speed (write the clock into the
  constructed original capture instead).
- A load's end is quantized by its disc reads: to move it onto the other frame index sweep the
  idle ticks before it (one extra tick may be absorbed, two moved it three).
- At host disc speed a capture comparison across a door into another area parts at the arrival:
  re-align on each side's own control row after every load (a `--resync`-style option) and give
  every closed-loop walk a stall rule that starts counting after the first movement.
- Music-stream refills follow disc timing too: for a tick-paired sound comparison across a load
  replay the recorded drive timing (a comparison aid, not the default).

## 8. Voice latency: when a voiced line starts, and why

Measured chain from "the message service pushes a voice cue" to the key-on **[Ex]**:

| Stage | Fields | Code or hardware |
|---|---|---|
| ring consumer hands the cue to an idle lane; the lane requests a read | same frame | code |
| sequencer reaches the lane (round-robin from the last served lane) | 0, or +1..2 when lane 0's music refill is served first | code, but *which field the refill request arrives in* is IOP timing |
| "ready" query, then issue | 1 | code |
| read in flight | 1 at host speed; 7 with the drive (6 seek + 1 read) | hardware |
| hold released, key-on command queued | 2 | code |
| key-on takes effect on the IOP | next driver tick after the next exchange | IOP |

- So a voiced line starts 6 fields earlier at host speed than in the recording, and
  ends 6 earlier (its teardown is timed from the key-on).
- The remaining 1 to 2 field spread between two runs is the sequencer serving a music
  refill first. That is the code's own arbitration applied to a refill request whose
  field depends on the driver tick's phase and the reply time against the field. A
  scratch sweep of the tick phase reproduced both outcomes; one phase matched all 13
  voice-lane events of a long window and 227 of 240 music refills, no phase matched
  all 240.
- Game-code waits can hide disc time: a script's "wait for the stream" operation
  took 17 frames in the recording and looked like a difference in the start state; it
  was the drive.
- Rule: compare voiced lines with the drive switch (or the replay) on; at host speed
  assert the *shift* (the removed drive fields plus the allowed arbitration fields),
  not equality.

## 9. How IOP-side state was observed

- **Save states carry IOP RAM and SPU2 RAM [PCSX2].** Extract both per snapshot into
  a regenerable cache. Key the cache by which emulator produced the states: an
  unkeyed cache once paired one emulator's EE RAM with the other's IOP RAM.
- **Find the driver in IOP RAM by content.** The module's load address was the same
  in every capture **[Ex]**; the oracle checks that every non-relocated word of the
  loaded image equals the file on the user's disc before running it.
- **Drive registers at vsync [PCSX2].** Sampling the CDVD status and position in the
  vsync handler gave "seek" and "read" status per field and the head position (the
  position bytes decode as BCD minute/second/frame with the minute byte truncated;
  the decode was validated against 55 idle samples).
- **The game's own bytes as a proxy.** The read sequencer's phase and lane bytes,
  sampled once per field on the EE, give every read's issue and completion without
  touching the IOP.
- **Driver wakes, RPCs and vsyncs with EE cycles [PCSX2 fork].** Watch tables on the
  driver's wake routine, on the RPC handler and on vsync gave: RPC about 7.7
  half-lines after the vsync, wakes spread over about 14 half-lines, and a tick
  period of 127.998 half-lines, not 128, so the fork's tick phase drifts through a
  whole period about every 14,500 fields. No single phase reproduces a long
  recording; the drift is the emulator's (64 H-lines are 128 half-lines).
  [../../tools/audio/iop_tick_align.py](../../tools/audio/iop_tick_align.py) turns
  such a capture into alignment entries.
- **The EE side is steady.** A log probe showed the per-field sound exchange running
  the same number of EE cycles after the vsync handler on every probed field, so the
  spread is on the IOP side.
- **What could not be read [PCSX2 v2.6.3]:** the debug server's IOP read of the SPU2
  register file returned zeros; no automated audio recording existed there. The fork
  added an emulated-time SPU2 audio tap (see [../emulator/](../emulator/)).
- **Two emulators, two answers.** The acknowledgement of a large upload arrived 6
  calls later on the fork than on v2.6.3; streaming reads around a level exit ran 26
  frames later on the fork and a module load took 8 or 9 frames longer. Game state
  was identical; only completion frames differed. Treat every such row as "disc/IOP
  timing", never as a port bug, and never as the console's truth.

### IOP modules from the disc (no IOP capture needed)

*Measured on the first project (2026-12-07); the relocation rules are the MIPS System V
ABI's REL relocations and the import/export layout the public PS2SDK declares.* An
oracle run of original IOP code can take its modules straight from the disc's IRX files
instead of a save state's IOP RAM
([../../tools/iop/iop_disc_image.py](../../tools/iop/iop_disc_image.py)):

- **Load like the module loader.** One loadable segment per IRX (`.text`, `.rodata`,
  `.data`, `.bss`), relocated at a chosen base: R_MIPS_32 adds the base, R_MIPS_26 adds
  base >> 2 to the jump field, R_MIPS_LO16 adds to the low half, and **R_MIPS_HI16
  takes its carry from the next LO16 of the same table** (a relocator without the carry
  failed 119 words of one driver). BSS zeroed. Each import stub (a return word, then a
  word whose low half is the slot) is replaced by a jump to slot N of the exporting
  library's table.
- **Leave everything else zero** (other modules, the kernel) and list unlinked imports;
  assert the run never fetches one. No module init needs to run when the footprint shows
  the path reads nothing init writes.
- **Prove base independence:** build the image again at another pair of bases (other
  order, other low halves, so every HI16 carry differs) and require identical results.
  The bases are the loader's run-time allocations; use a capture's only to compare with
  it.
- **Record a footprint:** every instruction byte fetched and every RAM byte read before
  the same run wrote it, the stack included. Two images equal on the footprint give the
  same run. With a capture, once: every `.text`/`.rodata` word outside the import and
  export tables equals the capture (1298 relocated words in the first project), every
  linked stub equals it, and the disc image equals the capture on every footprint byte.
- **The footprint exposes original code reading uninitialised stack.** First project:
  for two of ten effect modes the sound library read two words of an attribute block the
  driver never wrote on that path, so their value was old stack contents. The exporter
  pins the capture's two words to reproduce its file; what the console's driver-thread
  stack holds there is **unverified**, and four effect rows carry that assumption.

## 10. Verification pattern that worked

1. **Driver oracle.** Run the original module in a MIPS interpreter over captured IOP
   RAM with the libsd and libc imports replaced by recorders giving scripted answers,
   identical on both sides. After every call, every modelled byte and every libsd
   call must be equal; every other original store must hit the stack. Assert
   coverage (which words of the translated ranges executed; pin the rest with
   reasons).
2. **EE oracle.** The EE-side functions over captured EE RAM, workers scripted.
3. **Capture evidence.** Native model against many snapshots: buffer addresses,
   voice configuration, cursor words, IOP buffer halves and SPU halves against the
   exported sectors.
4. **Co-simulation.** Native lanes + backend, field by field from each captured
   stream start, compared with the snapshot taken N fields later (with drive timing
   on, since it compares the emulator's timing). Images captured mid-read are
   compared at their settled state.
5. **Continuity.** Played samples against an independent decode of the exported cue
   across buffer wraps and a full loop.
6. **Mutation controls.** Each plausible mistake applied and reverted: flag bytes, no
   de-interleave, cursor stride, boundary compare, samples per field, ticks per
   field, status copy order, loop end, heap unit, scan order. Record survivors: a
   surviving mutant marks a stated model (**[Ex]** "a transfer completes in the same
   tick" survives everything, so channel-1 completion timing is **unverified**).
7. **Both timings in the smoke test.** One run at host speed with shift-aware checks,
   one with the switch on with row-exact checks.

## 11. Pitfalls

- **Trusting the decompiled C for the IOP-facing functions.** Two near-miss C files
  were wrong where the instructions were right (a command argument left in a register
  by a loop; an inverted min/max in the refill size). The oracle caught both.
  Cost: none, because the translation followed the instructions; it would have been
  a silent stream bug. Rule: for non-matching C, translate from the instructions.
- **Trusting a name.** The disc functions carried libcdvd-style names from the decomp
  (one "init" is really "send a mode to the drive RPC server and return its reply").
  Nothing may depend on the label; bind by address and measured behaviour.
- **Stand-ins with two owners.** Replacing a placeholder music player with the real
  lanes one call site at a time gives a lane two owners. Replace all stand-ins in one
  change set after the backend is live, from a written, ordered list of call sites.
- **A rule wider than its measurement.** A first version answered "pending" for
  every SIF transfer; it changed three unmeasured loads. It was not kept. Rule: a
  timing rule covers exactly the measured case and counts everything else.
- **"Abandoned read lands at the next query, or faults".** Replaced by the measured
  rule (the drive stays not-ready until the abandoned read is done). Symptom: with the
  switch on, the opening's stream request reached its key-on too early (6, then 12,
  then 17 fields after the request as successive rules landed; the original takes 27).
- **Run-to-run phase.** Host-timed movie playback made the frame count before the
  level vary, which moved the tick phase and flipped a one-field arbitration between
  runs. Fix the source of nondeterminism (movies paced by the code's fields) before
  fitting any phase. Cost: a bisect over several commits for a +2 field difference.
- **Fitting a phase and keeping it.** A fitted tick phase holds for one recording and
  one boot path only (it counts from the backend's boot: skipping a movie 204 fields
  earlier moved the relation by 36 half-lines). Never ship a fitted phase.
- **Silence instead of a fault.** A missing export, a sector outside it, a command
  outside the translated set with no forward sink: each must stop with an address.
- **Boot-time state the port does not run.** Bank uploads done by the boot and the
  title were seeded from a capture (addresses and counters, checked by a test). Write
  down every such seed; each is a debt until the boot path runs natively.
- **Comparing absolute frames across a host-speed load.** Frame counters, random
  draws during the wait and refill phase all shift, so every load fails a naive row
  comparison. The smoke test needs an explicit load rule: align on the load's end,
  compare the rows that are not busy polls, check the shift equals the removed polls.

## 12. Claims that were overturned (keep the record)

- "The opening's seek is 16 fields" became 17 once the counting convention was fixed.
- "The 8-call sound-bank load is the original's" was refuted by a capture (9 calls);
  the cause was the SIF DMA's pending first query.
- "The first stream read of the level is a first read (far seek)" was wrong with the
  switch on: it follows the loader's reads (17).
- "The stream side and the SFX side tick separately" was wrong: one timer.
- "60 Hz, 800 samples per field" fails long captures.
- "The fork's longer load veil should be matched" was rejected: the model stays on
  the capture set its other measurements came from, and neither emulator is the PS2.

## 13. Still unverified in the source project

- Everything about real-hardware drive and IOP timing (all numbers are PCSX2's).
- The driver tick's phase against the field; the RPC's phase inside the field.
- Channel-1 transfer completion (next tick or same tick).
- The owner of a measured 0x900-byte IOP heap block between the boot buffers and the
  first upload block (only its end is pinned; hypothesis: a thread stack).
- The drive position after a break; seek classes between the measured ranges.
- Why far seeks vary 6/7 in the second area; why a few refill requests land a field
  away from the recording.
- That the non-driver IOP modules are stock SDK builds.

## 14. First steps on the next game

1. List the disc's IOP modules; identify the sound driver and whether the game or a
   middleware wrote it. Find the EE functions that load them and the RPC ids used.
2. Find the per-field exchange on the EE (one RPC per vblank), the command queue and
   the status block. Dump both per frame from the emulator for a minute of play.
3. Decide the boundary (section 3) and write the "stated models" table before code.
4. Capture a save-state set that includes IOP and SPU RAM at stream starts and mid
   stream; build the driver oracle before translating.
5. Build the half-line clock; verify samples per field against a long capture.
6. Export stream sectors by original sector number; make missing data a fault.
7. Ship host speed first. Print drive counters. Write the shift-aware load and voice
   rules into the smoke test the same day.
8. Only then measure the drive: sample the game's read sequencer per field, the
   drive registers per vsync; write down the counting convention.
9. Add the optional switch; count every unmeasured read.
10. If long comparisons still break on drive noise, add the replay (section 7) with
    refuse-on-divergence from day one, and record loader reads and transfer answers
    as well as stream reads.
11. Record every user decision about timing in one options registry, including the
    things that are deliberately *not* options.

## Sources

- extermination-port `docs/IOP_STREAM.md`, `docs/STREAM_LANES.md`,
  `docs/MODULE_LOADER.md` (sections 1.7, 4.1, 5), `docs/SOUND_SECOND_HALF.md`
  (sections 1, 2, 5), `docs/LAUNCHER_OPTIONS.md` ("PS2 disc-drive timing", "Not
  launcher options"), `docs/PORT_PROFILES.md`, `docs/FIDELITY_FEATURES.md`,
  `docs/STARTUP.md` ("Developer switches"), `CLAUDE.md`, `src/em_settings.h`
- extermination-port `src/game/em_iop_stream.{c,h}`, `em_stream_lanes_original.{c,h}`,
  `em_stream_live.{c,h}`, `em_module_loader.{c,h}`; `tools/export_streams.py`,
  `tools/drive_replay.py`, `tools/record_drive_replay.py`,
  `tools/record_drive_replay_guided.py`, `tools/test_iop_stream_reference.py`,
  `tools/test_stream_lanes_reference.py`
- Extermination (decomp) `docs/FINDINGS.md` ("Disc layout", "The sound-bank SIF DMA's
  first status query"), `docs/CAPTURES_AUDIO.md`, `docs/PCSX2_FORK.md` ("Disc timing at
  loads: fork against v2.6.3"), `docs/REPACK_INVENTORY.md` (IRX file list),
  `docs/SUBSYSTEMS.md` (init_io row)
- extermination-recomp `docs/DISC_ONLY.md` ("disc-spu2"), `tools/iop_disc_image.py`,
  `tools/export_spu2_effects.py` @ bf0e9d25
- project memory: `faithful-experience-not-hardware.md`, `frame-timing-before-video.md`,
  `sony-manuals-allowed.md` (it replaced `no-leaked-docs.md`)
- Decomp inbox 2026-12-10 `fin-k01`, `fin-a04c`; port `docs/FINISH_LINE.md` sections 84-86.
