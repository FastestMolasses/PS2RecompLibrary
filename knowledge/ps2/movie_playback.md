# Movie playback (PSS / MPEG-2 / IPU) in a native port

Use this when the game plays full-motion video: PSS files decoded through the SDK's MPEG
library and the IPU, shown field by field, with a PCM sound track through the SPU2. It
covers what the original's movie driver does per field, how the port reproduces its
*timing* exactly without reproducing the hardware, the exporter and the per-OS decoders,
and what was and was not compared against the original.

Related: fields, the frame index and "frames that draw nothing" are in
[display_and_fields.md](display_and_fields.md); the main loop, its steps and the boot
are in [frame_timing_and_boot.md](frame_timing_and_boot.md); the shared mixer and the
field-length clock are in [spu2_audio.md](spu2_audio.md); disc reads and stream timing
are in [iop_and_disc_streams.md](iop_and_disc_streams.md); per-OS code is in
[../recomp/platforms.md](../recomp/platforms.md); emulator probes are in `../emulator/`.

Claim labels: **HW** = public PS2 hardware/SDK or MPEG fact; **HW (measured)** = measured
in our emulator fork by inline probes (count/log probes, no memory written); **GAME** =
what Extermination's movie driver does (byte-matched C unless a function is marked
NEARMISS), an example of the pattern; **TOOL**; **CONV** = project convention;
**unverified**.

Code: `runtime/include/em_movie.h` (decoder contract, `generic`),
`runtime/core/movie/em_movie_field.{c,h}` (the field model, `reference`),
`em_movie_sound.{c,h}` and `em_replay_audio.h` (PCM on the field clock, `needs-config`),
`tools/services/export_movie.py` (the exporter). Platform decoders live under
`runtime/platform/` (another doc owns them): `mac/em_movie_mac.m`,
`linux/em_movie_cache.c`, `em_movie_unavailable.c`.

---

## 1. The rule

**Nothing plays on its own clock.** The OS decodes pictures; the *game's field clock*
asks for the next picture when the original's code would have shown it and for the next
PCM frames when the original's field would have sounded. A movie then takes exactly the
same number of game steps paced, uncapped or headless, and replays, offline audio and
tests stay deterministic.

The first implementation used the host media player (its clock, its audio). It worked on
screen and was wrong everywhere else:
- an uncapped headless run took 728,724 steps for one 77-second movie (the player's
  wall clock, not the game's), and a batch job stalled 17 minutes inside the media
  framework;
- the field the game is on after the movie was wrong half the time (section 4);
- the skip was counted from the player's timestamps, not from the decoder's picture
  count;
- the comparison tool's offline audio could not contain the movie's sound.

**Cost:** about a week passed between the first comparison video that showed the timing
differences and the corrected one; the rewrite itself was blocked twice on reference
frames that had been captured under the old field relation.

---

## 2. What the original does

**GAME (Extermination example).** Read your own driver; many games use a similar
vendor-sample-shaped player, but that is **unverified**.

### 2.1 The request and the blocking call

- Game code (title task, New Game path, cutscene script op) sets a *movie request* byte
  and a *selector*. The **main loop** tests the byte at a fixed step and calls the movie
  driver, which **plays the whole movie inside that one main-loop iteration**. The main
  loop counter does not advance; the task loop, the fades and the frame parity are
  suspended; the pad is still read (inside the movie's own feed loop).
- Two more main-loop steps (a render-context restart and a second fade update) exist
  **only in the movie arm**. An early frame-anatomy table listed them as "every frame":
  wrong (overturned, section 9).
- A boot routine fills a table of {disc sector, byte size} pairs from a table of file
  names (here nine `.PSS` files); the selector indexes it.
- The world frame of that iteration already ran before the movie step; its draw list is
  never kicked (the render context is restarted after the movie). The port therefore
  **drops the recorded world draws** of a movie iteration.

### 2.2 The driver, step by step

1. Stop sound; **two vsync waits** (each returns the field of the vblank it woke on).
2. Build the **movie's own display environment**: two 512x224 pages, display offset 0,
   background colour 0. It ignores the game's screen-position setting, so a movie is
   shown at the default position whatever the options say.
3. Start a **decoder thread** and a **frame ring of two slots**; install a **vblank
   handler** and a **DMA-end handler**.
4. **Feed loop** (main thread): read the stream, hand video bytes to the MPEG decoder
   and sound bytes to the IOP's ring, once per pass read the pad and test the skip. When
   the ring is full and the first chunk of sound is on the IOP: **wait for a field-0
   vblank, open the display gate, key the sound on**.
5. **Vblank handler**, while the gate is open: the ring's head picture is sent on a
   **field-0 vblank**, then again on the next **field-1 vblank**, strictly alternating;
   the DMA-end handler then frees the slot. With no picture ready it counts a
   "no picture" vblank and the display stays on the last picture.
6. **Decoder thread**: per picture, stop if the skip state is set, else wait for a free
   slot and decode the next picture into it.
7. At the stream's end the feed loop pushes a few bytes after the stream so the decoder
   releases its last pictures; a drain loop waits until the ring is empty; the gate
   closes; the sound's stop is queued; **two closing vsync waits**; the game's display
   and audio are restored; the request byte is cleared.

**HW (public).** The IPU is the EE's MPEG-2 decoding hardware; games drive it through
the SDK's MPEG library, usually from a decoder thread like the one above. The port does
not model the IPU or the library: to the timing model the decoder is only "pictures come
out in display order when a ring slot is free" plus the completed-picture count.

**HW (measured)** with count probes on the vblank handler: every picture got exactly one
field-0 and one field-1 send, none repeated or dropped (Extermination: 2,305 and 4,761
pairs in two movies; smaller movies likewise).

### 2.3 The end stall: two numbers per movie that the code does not give you

- Near the end no picture is ready for a while (101 to 133 vblanks in the measured
  movies), then the **last 2 pictures** arrive. Reading: the stream's last coded picture
  and the reference before it leave the decoder only after the feed loop has ended and
  pushed its trailing bytes; the feed loop's last bytes are trailing *sound*, which the
  IOP takes only as fast as the SPU2 plays it (48 kHz, the same at any disc speed).
- So the model needs, per movie: `held` (2 in every measured movie) and `feed_end` (the
  vblanks from the gate to the end of the feed loop). **HW (measured)**: two runs with
  different set-up times gave the same `feed_end`, which supports "independent of disc
  and IPU speed". The last link (the IOP side that reports the play position) was not
  translated, so these are **measurements, not derivations**. For movies with no probe,
  `feed_end` was derived from a recording's vblank count across the movie iteration
  minus a constant the probed movies shared; that is weaker evidence and marked so.
- Open item worth doing on the next game: derive both numbers from the stream itself
  (the interleave of video and sound packs and the IOP ring sizes).

### 2.4 The skip

- **GAME.** The feed loop tests the *held* pad word against a mask chosen by a context
  byte: in the title context START or any face button skips; in game context only START.
  The request is honoured only once the stream's **completed-picture index** is at least
  a constant (11 here, about 0.37 s). The decoder, already past its own test, outputs
  one more picture, so pictures 0..11 show.
- **HW (measured)**, START held from the driver's entry: 12 field-0 and 12 field-1
  sends, the play loop's end 25 vblanks after the gate, the return 27 after it on field
  1. The emulator called the skip 3 vblanks later than the port does (its feed loop
  tests the pad between disc reads that take emulated time); the outcome is identical.
- The C comment called that index a "queue depth"; the functions that write it show it
  is the completed-picture index (overturned, section 9). The source project's docs
  were corrected on 2026-12-05; the header comment of that (byte-matched) C file
  still said "queue depth" at its commit edcd99d9.

### 2.5 Sound

- **GAME.** The PCM track goes to an IOP ring the SPU2 plays at 48 kHz. Key-on and stop
  are *queued commands* that leave with the next field's sound RPC, so the sound
  **starts in the field after the gate's vblank** and **stops in the field after the
  play loop's last vblank**.
- **TOOL (measured from the streams).** The PCM track is longer than the pictures
  (authored trailing padding); the game decides how much of it sounds.

---

## 3. The stream format and the exporter

- **HW (public MPEG) + TOOL (what our parser met).** A `.PSS` is an MPEG-2 *program
  stream*: pack headers, video PES packets (stream id 0xE0) carrying an MPEG-2 video
  elementary stream, and *private stream 1* PES packets (0xBD) carrying the sound. In
  the one game we parsed, every private payload, continuations included, starts with a
  4-byte sub-stream prefix; after it comes a small header (a head chunk with codec,
  sample rate, channel count and interleave block size, then a body chunk with the byte
  count) and the samples: little-endian PCM16 in **per-channel blocks** (block bytes of
  left, block bytes of right, ...). ADPCM sound tracks exist in other games and are not
  handled (**unverified**).
- Frame rate comes from the sequence header (30000/1001 here). One picture in one
  stream shared a PES packet without its own timestamp; its presentation time follows
  from the GOP's temporal reference. Verify that relation for every picture that *has*
  a timestamp, and refuse variable timing.
- **CONV. The asset is a lossless remux, made locally by an exporter**
  (`tools/services/export_movie.py`, Python standard library only): MPEG-2 access units
  copied verbatim into a QuickTime file with the original presentation/decode times and
  sync samples; PCM re-interleaved to ordinary stereo with **every sample kept**,
  trailing padding included. It prints SHA-256 of the video elementary stream, the PCM
  and the source so a re-export can be compared. Nothing is embedded in the tool and the
  output is git-ignored. It reads the file straight out of the user's ISO (plain
  ISO9660 lookup) or from an extracted file.
- **Do not re-encode on the reference platform.** A verbatim remux makes "the decoder
  shows the original's pictures" a property of the OS decoder alone, and makes picture
  count and PCM length facts you can assert.
- **Assert the picture count at open.** The port refuses a movie whose picture count is
  not the original's send count. It catches a wrong file, a truncated export and a
  transcode that dropped a picture.

---

## 4. The field model (the port's movie clock)

`runtime/core/movie/em_movie_field.{c,h}`: pure state, no platform, no clock. One call
per vblank plus the "period after the vblank" calls, in the order the original's threads
run at host speed (decoder thread, then the skip test, then the main thread's pass).

- Phases: second opening wait -> play (feed) -> wait for the gate's field-0 vblank ->
  play -> two closing waits -> done. The arming step's own vblank is the first opening
  wait.
- Per vblank it reports `sent` (0, field-0 half, field-1 half), `shown` (which picture
  the display holds), `sound_field` (this field sounds), and the no-picture count.
- At host speed the disc, the IOP, the DMA and the IPU answer within the period, so:
  gate on the first field-0 vblank after the second wait; one vblank with the head
  picture still waiting; then each picture on a field-0 and a field-1 vblank; the stall;
  the play loop's end in the vblank of the last field-1 send; two closing waits.
  Extermination: 4,740 or 4,741 steps for the 2,305-picture movie, depending on the
  field of the first wait.
- **What is not reproduced (CONV, "the code is the oracle, not the hardware"):** the
  emulated disc/IOP set-up before the gate (12 and 21 vblanks in two measured movies)
  and an occasional one-field-late teardown RPC in the emulator. Report them in
  comparisons; do not model them.
- The frontend glue (in the port's `em_frontend.c`, not copied): a per-movie table
  {asset path, name, {pictures, held, feed_end}}; a **vblank hook** that steps the model
  and pushes that field's PCM; a **pump** that asks the decoder for pictures until the
  one the model shows, uploads it as a texture, applies the skip input, runs the main
  pass, and at the end prints one line with steps, gate vblank, end vblank, the field
  read after the movie, no-picture vblanks and sounding fields. That line is what tests
  parse.

### 4.1 Why the field after a movie matters

**GAME + HW (measured).** Outside movies every main-loop iteration takes exactly one
vblank, so the relation between the *frame index* (which of two draw buffers) and the
*field bit* (latched from the GS at each vblank) never changes. A movie takes its own
number of vblanks inside one iteration, and at host speed always returns on a field-1
vblank. Therefore:

- entered on frame index 0 -> afterwards index == field;
- entered on frame index 1 -> afterwards index != field.

Which one a play-through gets depends on the tick the player pressed the button that
started the movie. Both are original. Consequences:

- **Pixel comparisons after a movie need both sides on the same relation.** A fixture
  that presses New Game one tick earlier or later flips the half line of every later
  frame. The port's fixtures press on the tick that reproduces the reference recording's
  entry, and a test plays the movie from both entries.
- **Host-speed loads change the parity of later movies.** The port reached the second
  movie after an even number of iterations where the emulator's run (with emulated load
  times) had an odd number, so the two sides legitimately differ after it. The checker
  applies the *rule* to each run's own entry instead of comparing the bit.
- The comparison-video tool lines the emulator's title timing up with the port's field
  phase and reports per-segment half-line agreement.
- A movie iteration's own row keeps its loop top's relation; the new relation starts at
  the next tick. A checker that applied it one row early reported a false difference.

### 4.2 Frames around the movie

- The movie's pictures are sent to GS memory by the movie driver; the port does not
  model those writes. The frame the movie *returns to* is presented as drawn (a
  documented fallback), because its display buffer was last written by the movie.
- Iterations that kick an empty draw list show **what the display buffer already
  holds**, not black. The port had three port-only black frames before loading screens
  until this was modelled; the rule and its proof are in
  [display_and_fields.md](display_and_fields.md).
- In the load that follows the New Game movie, one sound-bank upload starts a transfer
  and queries it in the same call; whether that first query says "not done" is hardware
  time (it decides hundreds of frames of load veil) and lives behind the optional
  drive-timing switch, off by default ([frame_timing_and_boot.md](frame_timing_and_boot.md)).

### 4.3 The picture inside the field (framing)

**Do:** measure where the decoded picture sits inside a displayed field before drawing
it, and draw exactly that. Do not fit the whole picture to the display. **Why:** the
movie's picture and the display need not have the same size, and what the driver's
display routine does with the difference (crop, scale, per-field offset) is the
original's behaviour like any other. **Symptom:** the port's movie looks slightly
smaller than the original's, with picture edges visible that the original never shows;
every non-movie frame is fine.

- **GAME (measured; Extermination example).** The movies are 640x480 pictures; the
  display is 512 wide with 224-line fields. The original shows each field's half of the
  picture's **central 512x384**: columns 64..575 one to one, and half lines 24..216 of
  the field's half (picture lines 48..431) stretched over the 224 rows with bilinear
  weights (slope 6/7), the field-0 half one row lower than the field-1 half. That is
  about 1.25 times larger than the whole picture fitted to 512x448, with 64 columns and
  48 lines a side off screen. The routine that draws the half is inline assembly in the
  decomp and was not decoded; the rule is a fit against a capture, and the user-set
  screen-position offsets it reads were at their defaults in every capture.
- **How it was measured (TOOL).** Capture the original's displayed fields over the
  movie; decode the same pictures offline; for each vsync search the picture index, then
  fit column offset, first line and slope. Evidence that the fit is the rule: mean
  absolute difference 0.47..0.68 levels a channel (two decoders' rounding), against
  0.71..1.17 for a blend of adjacent lines and 7.7..43 for the whole-picture fit.
- **Measure the lit box at several instants first.** The cheap test that separates a
  framing error from a timing error: the bounding box of the lit picture in the
  capture, at a few instants far apart. A box that is the same at every instant, and
  differs from the port's, rules out a time offset and proves a geometry difference.
- **Result of the fix (measured).** Against the original's capture, the port's movie
  frames went from a median 36 levels of mean absolute difference to 1.3..1.6, and from
  59% to 3..4% of pixels off by more than 8 levels; the rest is the platform decoder's
  rounding against the IPU's. Frames outside movies were byte for byte unchanged.
- **Cost:** the wrong framing shipped in every output of the port from the day movies
  worked until a comparison video put the two side by side; the fidelity list had said
  "picture content: not compared" the whole time (section 7).

---

## 5. Movie sound in the port

`runtime/core/movie/em_movie_sound.{c,h}`.

- One more producer of the shared mixer. Field n's PCM frames are pushed in step n's
  movie vblank hook into a lock-free single-producer/single-consumer ring that the audio
  callback sums.
- **Field length on the audio clock** (NTSC): 48,000 / 59.94 = 800.8 frames per field,
  so fields alternate 800 and 801 frames with `floor((n + 1) * 800.8)` as the running
  end. Every producer uses the same clock or samples from two producers land in
  different places.
- Samples are the movie's PCM16 as they are (`x / 32768`): no gain, no resampling. Past
  the PCM's end push silence. A device rate other than 48 kHz is counted, not resampled.
- Which fields sound is the field model's: from the field after the gate's to the field
  after the play loop's end.
- Push/overrun/wrong-rate counters are printed at the movie's end; a test asserts zero
  overruns.
- A "mute" switch must not change timing: keep the device open and zero the samples
  after the mix.

### 5.1 Movie audio in replays (offline audio)

- The replay tool can render the mixer **offline on the game thread** into a WAV, 800.8
  frames per main-loop step, with no audio device (`runtime/core/replay/em_replay.c`,
  `em_replay_audio.h`).
- **Pull through field n, not up to field n.** Every producer renders field n in step
  n's hook, before the step's pad read where the pull happens. Pulling only n fields
  left the stream backend one field queued for the whole run: its music and voices
  landed one field after SFX of the same field. **HW (measured):** a voice cue keyed on
  at the same row on both sides was heard 0.97 field later in the port, while SFX were
  within 0.2 field. **Cost:** every comparison video before the fix carried a one-field
  music/voice lag.
- Check: the WAV over the movie's sounding fields equals the decoder's PCM16 frames
  exactly, nothing added, dropped or scaled.

---

## 6. Platform decoders (contract: `em_movie.h`)

Contract: `open(path)`, `info` (picture count, PCM frame count), `next_picture`
(blocking; the next picture in **display order** as RGBA8 with its index and timestamp),
`read_audio` (the next N stereo PCM16 frames at 48 kHz), `error`, `close`. All calls on
the game thread. No platform object escapes. No clock, no dropping, no resampling.

| Platform | Backend (port file) | How | Status |
|---|---|---|---|
| macOS | `src/platform/mac/em_movie_mac.m` | the OS media framework's *asset reader* (not its player): decodes MPEG-2 video from the remux, hands out pixel buffers and PCM sample buffers in order | verified: every picture once in display order, original picture counts, PCM to its end in any read size |
| iOS | the same file | **iOS has no MPEG-2 decoder** (the system player plays the sound and shows no picture; **TOOL**, observed). At build time each asset is re-encoded on the Mac to HEVC at 1.5x the source bit rate with every sample's timestamp, the time scale and colour tags kept, PCM copied sample for sample, same file name | measured against the macOS decode: all pictures, identical timestamps, mean error 0.49/255, PSNR 46.8 dB; the copied PCM ends 32/64 frames early, past anything the game plays. Not picture-identical by design |
| Linux (headless) | `src/platform/linux/em_movie_cache.c` | a **decoded cache** made at export time: header, then per picture a timestamp and raw RGBA8, then the PCM. Made either with the Apple decoder (bit-identical to macOS through the API) or with an installed ffmpeg at export time (timestamps and PCM proven identical; **pixels not proven identical**). Roughly 8 GB for two movies; disc-derived, private storage | sufficient for gameplay/timing proofs, not a picture-parity claim |
| Windows | `src/platform/em_movie_unavailable.c` | explicit failure ("not implemented on this platform") | pending at the copied commit |

Rules:
- **Use a reader API, never a player API.** A player owns a clock and an audio route.
- **An explicit-failure backend beats a silent skip.** A missing decoder must fail the
  movie request, so a test cannot pass by not playing.
- **No third-party decoder linked into the port.** Export-time use of an installed
  external tool is allowed for the cache, and its output is labelled by which decoder
  made it.
- When the app is backgrounded (mobile), the game thread parks; because the movie runs
  on the game's field clock it resumes where it stopped with no special code.

---

## 7. How it was compared with the original

| Aspect | Compared against | Result / limit |
|---|---|---|
| Vblank schedule (gate, sends per field, stall, end, return field) | emulator probes on the movie's handlers for three movies; recordings' vblank counts for the rest | equal from the gate on; pre-gate set-up not reproduced |
| Skip | emulator run with START held from the driver's entry | same 12 pictures, same end/return after the gate, next six loop tops equal |
| Field relation after a movie | every loop top checked against the rule, from both entries | old rule (field = frame index) fails the test |
| Picture order and count | decoder self-check + the picture-count assert | every picture once, in order |
| Picture *content* and framing | the original's displayed fields over one whole movie, the picture searched per vsync | first comparison found the framing wrong (section 4.3); after the fix a median 1.3..1.6 levels of difference remains, the two decoders' rounding. Other movies: same driver and size, **not compared** individually |
| Sound | PCM bit for bit between decoder and the offline WAV; which fields sound from the model | **not compared** with a capture of the original's SPU2 output for movies |
| Exporter | synthetic program-stream fixtures (no game assets) for the parser; hashes on real exports | |

Say "not compared" in the fidelity list. A movie is the easiest place to overclaim:
the one row that said "not compared" for the picture was the row that was wrong
(section 4.3). Treat every "not compared" row as a queue entry, not as a caveat.

---

## 8. Pitfalls

- **Playing movies on the host player's clock.** Section 1. **Cost:** about a week of
  timing triage, a 17-minute stall in a batch run, uncapped runs that never ended.
- **Believing a "readable" C file.** The decomp's C for the gate routine had dropped the
  original's wait loop ("repeat the vsync wait while it returns the argument"); it
  compiled to fewer bytes than the original and was still listed as readable. The port's
  model built from it opened the gate on any field. Check the compiled size and the
  match status of every function a timing model rests on. **Cost:** found only by the
  read-only trace that preceded the rewrite.
- **Inferring a rule from four emulator runs.** "The movie's vblank count adapts so
  index == field afterwards, from every entry" fitted four runs; one of them fitted
  only because the emulator's teardown RPC returned a field late. Reading the code gave
  the real rule (section 4.1). **Cost:** reference frames for several comparison points
  had to be re-captured on the other phase and their pixel floors re-approved by the user.
- **Counting the skip from timestamps.** Use the decoder's picture count the code tests.
- **Calling the skip counter a queue depth** because a comment said so.
- **Assuming "New Game has no movie"** because a trace set the area id without one: the
  shared request flag was missed. The same movie is requested before the title and
  after New Game.
- **A logo skip key.** The original's logo screens read no pad. A skip there is a port
  convenience and must be labelled one.
- **Forgetting the movie in "mute" and "fast-forward" paths.** The fast-forward switch
  must flush the movie's PCM ring when it ends (on the device thread), or stale sound
  plays.
- **iOS quietly showing black with sound.** The MPEG-2 remux opens fine and plays audio;
  only the picture is missing. Convert at build time and assert the picture count.
- **Fitting the whole picture to the display.** Section 4.3. The picture is not
  necessarily shown whole; measure the crop and the scale from a capture.
- **Calling movie sound "different" from one alignment window.** A movie's sound can sit
  at its own constant lag (14.6 vsyncs in the measured case) that a search of a tenth of
  a second around the take's alignment never reaches; the reported correlation was 0.19
  for PCM that was identical (1.0000 at its lag). Search the lag per stretch
  ([../emulator/video_compare.md](../emulator/video_compare.md) 3.7).
- **Stale docs after the rewrite.** One switch's description still said the movie player
  "keeps its audio clock, which paces the video" after the player was removed. Grep for
  the old mechanism when you replace one.

## 9. Overturned claims

- "The New Game path plays no movie" -> it requests the same intro movie again.
- "The second fade update and the render restart run every frame" -> only in the movie
  arm of the main loop.
- "Field +8 of the stream handle is a queue depth" -> the completed-picture index.
- "After a movie the frame index always equals the field" -> it follows the entry index;
  the fourth run was emulator timing.
- "Movies need the host player's clock to stay in sync with their sound" -> the game's
  field clock paces both; the sound is one more mixer producer.
- "The movie picture is fitted to the display" (never written down, simply assumed) ->
  the original shows a central crop, stretched per field (section 4.3).
- "The movie's sound differs from the original's" (a comparison tool's reading) -> the
  same PCM at a constant lag outside the tool's search window.

## 10. Checklist for the next game

- [ ] Movie request flag, selector and name table found; the main-loop step that calls
      the driver identified; what else runs only in that arm.
- [ ] Driver read end to end: waits, display environment, ring size, gate condition,
      per-field send rule, skip mask and threshold, end and teardown.
- [ ] Probes on the original: sends per field, gate vblank, end vblank, return field,
      stall length, skip run. Two runs with different set-up for each measured constant.
- [ ] Exporter: lossless remux, hashes, picture count, PCM kept to the end; a synthetic
      parser test with no game data.
- [ ] Decoder contract implemented with a reader API; explicit-failure stub elsewhere.
- [ ] Field model as pure C with a unit test holding the probe numbers.
- [ ] PCM pushed per field on the shared audio clock; offline pull through field n.
- [ ] Fixtures enter the first movie on the reference recording's frame index; a test
      enters on both.
- [ ] World draws of the movie iteration dropped; movie shown at the default position.
- [ ] Framing measured from a capture of the original's fields (lit box at several
      instants, then the fit: column offset, first line, slope, per-field offset).
- [ ] Fidelity list says what was not compared (each movie's picture, SPU2 capture),
      and each such row has an owner or a date.

## Sources

- extermination-port `src/em_movie.h`, `src/game/em_movie_field.{c,h}`,
  `em_movie_sound.{c,h}`, `em_replay_audio.h`, `em_replay.c`, `em_frontend.c` (movie
  table, vblank hook, pump), `src/platform/mac/em_movie_mac.m`,
  `src/platform/linux/em_movie_cache.c`, `src/platform/em_movie_unavailable.c`
- extermination-port `docs/GS_EXACT.md` 10.4 ("The field clock", "The end-of-movie
  stall", "The START skip") and 11 (movie display environment, frames that draw
  nothing; "The movie picture inside the field", port commit `34eeae47`, merged to the
  port's main line at `8817249c`, read for section 4.3), `docs/FIRST_LEVEL_EXIT.md` section 7, `docs/STARTUP.md` ("Local assets",
  "Behavior and verification", EM_MUTE), `docs/IOS.md` ("Movies"), `docs/LINUX.md`
  ("Decoded movie cache"), `docs/FIDELITY_FEATURES.md` ("Movies play on the game's own
  field clock", "Movies framed as the original's display shows them"), `docs/MAIN_LOOP_AND_GAP.md` 2.2
- extermination-port `tools/export_movie.py`, `tests/movie_export_test.py`,
  `tests/movie_test.m`, `tools/test_movie_field_live.py`,
  `tools/test_movie_skip_reference.py`, `tools/test_replay_movie_audio.py`
- decomp `docs/FULL_RUN_PLAN.md` 8.9 ("The movies' framing": the before/after numbers
  and the sound lag), decomp commit `e5001ef7`
- decomp `docs/STARTUP.md` ("Corrections that affect the port", "Intro and title task"),
  `docs/FINDINGS.md` ("The field D_00810E88 across the main loop, movies and empty
  lists", "The level exit's movie table"), `docs/VIDEO_COMPARE.md` ("How the sync
  works")
- project memory: `frame-timing-before-video.md`, `faithful-experience-not-hardware.md`
