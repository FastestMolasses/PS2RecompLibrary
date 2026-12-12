# PS2 SPU2 audio for a native port: model, driver boundary, comparison method

Use this when you plan or audit the sound side of a PS2 native port: what the SPU2 does,
where the game's sound driver ends and the hardware begins, how to compare your output with
the original, and what the Extermination port actually proved (commands: exact; waveform:
measured, never certified).

Claim labels used below: **HW-public** (public hardware documentation), **HW-measured**
(measured by the project, method given), **tool** (emulator or tool behaviour), **convention**
(project decision), **unverified**. "Extermination example" marks game-specific facts.

Related: disc streams and the IOP module → [iop_and_disc_streams.md](iop_and_disc_streams.md);
movie sound → [movie_playback.md](movie_playback.md); field clock →
[frame_timing_and_boot.md](frame_timing_and_boot.md); oracle →
[../recomp/original_instruction_oracle.md](../recomp/original_instruction_oracle.md); fidelity
rules → [../recomp/fidelity_method.md](../recomp/fidelity_method.md); emulator recipes →
[../emulator/](../emulator/). Code: `runtime/core/spu2/`, `runtime/audio/`, `tools/audio/`.

## 0. Read this first: what "exact" turned out to mean

| Boundary | Result in Extermination | Evidence kind |
|---|---|---|
| Which sound the game requests, on which tick, with which request words | Exact, tick by tick | original entry-point probes; per-tick EE sound-state tables from the emulator |
| Every command the EE sound driver sends to the IOP driver (key-on/off masks, pitch, volume words, ADSR words, sample address, effect/noise masks, stream commands) | Exact per field after stated normalisations; a handful of open one-tick differences | watch tables at every loop top and at the sound RPC call, paired by the game's own tick counter |
| Command → SPU2 register write | Exact for the commands exercised | the original IOP driver module + resident sound library executed in an interpreter |
| Sample data | ADPCM bytes equal to the SPU RAM the original loaded; loop flags equal | captured SPU RAM vs exported bank |
| Offline reconstruction of the port's own mix from observer records | PCM16 bit-exact over 1,916,315 stereo frames | validates the measuring instrument only |
| The port's PCM against the original's SPU2 output | **Not exact, not certified.** Whole-mix RMS about 6,300 PCM16 units on the aligned prefix; adding Gaussian, ADSR and integer volume stages moved it by less than 1% | emulated-time tap vs offline native WAV |
| Core mixing, master volumes, reverb in the shipped output | **Modelled and measured since 2026-12 (section 7b)**; the row text below is the state before: **Not modelled yet: open work** (dry output, linear interpolation, documented-semantics ADSR). An audible fidelity gap: the default profile plays without reverb and without the cores' master volumes | section 7: a first core stage was written from Sony's SPU2 manual and removed a day later under a source rule the owner has since withdrawn |

Do not write "sample-exact audio" in a feature list unless the last two rows are closed. The
sample-exact parts were the *tap*, the *alignment* and the *reconstruction*; the lesson is the
ladder of boundaries, climbed from the top.

## 1. The SPU2 in one page

- **Two cores, 24 voices each, 48 voices total.** HW-public (PS2SDK register layout, ps2tek).
  Voice index = `core * 24 + voice`. Extermination's driver addressed core 0 with one mask
  word (voices 0..23) and core 1 with the next (HW-measured: original driver executed).
- **Output rate 48,000 Hz; pitch word 0x1000 = 48,000 Hz.** HW-public; confirmed twice:
  the game's stream driver computes `pitch = (rate << 12) / 48000`, and a decoded music clip
  matched an official soundtrack rip at ~48 kHz.
- **One sample per 768 IOP cycles** (tool: the emulator fork's tap; consistent with the
  public IOP clock). **800.8 samples per NTSC field** = 48000 / 59.94. Use the exact rational
  **572/375 samples per half-line, 525 half-lines per field**; "60 Hz, 800 per field" fails
  long captures (HW-measured: mutation control against stream cursors).
- **Registers a port's voice model needs** (HW-public names): per voice VOLL, VOLR, PITCH,
  ADSR1, ADSR2, ENVX (read), SSA (start address), LSA (loop address), NAX (next address,
  read); per core KON, KOFF, PMON, NON, VMIXL/R (dry), VMIXEL/ER (effect send, "EON"), MMIX,
  ATTR, EVOLL/R (effect return), ESA/EEA (effect area), MVOLL/R, ENDX.
- **Sound RAM is 2 MB** shared by both cores; sample data and each core's effect area live in
  it (HW-public). The emulator's save state holds it; find its offset inside the state by
  searching for a known bank's bytes (tool; Extermination: offset 0x10004 in the state's
  SPU2 blob, derived from captures, version-specific).
- **Emulator register readback is not evidence.** The stock debug server's IOP read of the
  SPU2 register page returned zeros (tool). Read registers from the save state, or observe
  the driver's writes.

## 2. ADPCM ("VAG") block decode

- 16-byte blocks: byte 0 = `filter << 4 | shift`, byte 1 = flags, then 28 four-bit samples
  (low nibble first). HW-public.
- `sample = (sign_extended_nibble << (12 - shift)) + ((s1 * c0 + s2 * c1) >> 6)`, clamp to
  s16, with the five public coefficient pairs (0,0), (60,0), (115,-52), (98,-55), (122,-60).
  HW-public formula. **The prediction term ROUNDS: `(s1*c0 + s2*c1 + 32) >> 6`** (measured 2026-12
  against the emulator's audio tap on an isolated voice: a truncating decoder drifts a few LSB
  through the filter, 374 of 1,900 samples differed; port `SPU2_OUTPUT.md` "Voice path", library
  `tools/audio/spu2_adpcm.py`). A "reference" test whose independent decode reuses the
  implementation's own formula proves the buffer path, not the rule: every check in the port shared
  the truncating rule until a tap measured it.
- Out-of-range fields: the port decodes filter > 4 as filter 0 and shift > 12 as 12 in the
  stream path, and *refuses* them in the bank exporter. Convention; no bank used them.
- **Flags** (HW-public semantics): bit 2 = loop start (sets LSA at block start), bit 0 = end
  (jump to LSA), bit 1 = repeat; end without repeat stops the voice with ENVX 0.
  Extermination example: a bank body is concatenated sounds, a block with the end bit closes
  a sound, and one-block sounds are terminators.
- **Key-on** resets: NAX = SSA, ADPCM history 0, envelope to attack from 0. HW-public.
- **Loops carry history.** The decoder history at the loop end feeds the first loop block, so
  the replayed body differs from the first pass. The exporter stores "first pass" then "loop
  body decoded with carried history" and requires pass 3 = pass 2 before trusting it.
- **No sample rate is stored** in a bank or a stream (HW-measured: header scan). Rate is the
  pitch register the driver computes at trigger time. An exporter default (22,050 Hz) is an
  audition convenience, never a fact.
- **Streams**: raw ADPCM, mono or fixed-size L/R interleave. Find the interleave empirically:
  deinterleave at each candidate size, decode, compare the mean sample step across block
  boundaries with the step inside blocks; only the right size gives a ratio near 1
  (Extermination: 64 blocks = 1024 bytes). Tool: `tools/assets/audio_export.py`.

## 3. Pitch and interpolation

- The source cursor advances `pitch / 0x1000` source samples per output sample; the hardware
  caps the pitch (the port clamps at 0x3FFF in its renderer, 0x4000 in the public-model
  bus). HW-public.
- **The SPU2 interpolates with a 4-tap Gaussian table** (512 public coefficients; index from
  bits 4..11 of the 12-bit fraction; each product rounded down). HW-public for the PS1 SPU;
  **the PS1→SPU2 correspondence, the history at key-on and the startup phase are
  unverified**. `runtime/core/spu2/em_spu2_dsp.c` implements it with hand-evaluated tests.
- The port's shipped renderer uses **linear interpolation** (convention, a known boundary).
  Swapping in Gaussian over the port's own phase and history reduced whole-mix RMS from
  6,318 to 6,283 PCM16 units: real but small, and not bit-exact (HW-measured).
- **Game pitch math sits above the register.** Extermination example: a note→pitch ladder of
  2^(x/192) steps (16 per semitone), indexed by `(note - center) * 16 + fine + bend term`,
  then `* 44100 / 48000` because the sequencer's convention is 0x1000 = 44,100 Hz. Getting
  the ladder anchor wrong made every effect 7.4 semitones sharp (section 14).
- Pitch can be re-sent every tick (portamento), also after key-off. Compare the pitch word
  per tick, not only at key-on.

## 4. ADSR envelopes

- ADSR1/ADSR2 fields (HW-public): attack rate and mode, decay shift, sustain level
  `(n + 1) * 0x800`, sustain rate, direction and mode, release shift and mode. Level range
  0..0x7FFF; ENVX reads it.
- Two models exist in the port; know which one you are reading:
  - **Legacy model** (`em_sfx_envelope_*` in `em_sfx_bank.c`, shipped): step every
    `1 << max(0, shift - 11)` samples, ×4 wait above 0x6000 on an exponential rise,
    level-scaled steps on an exponential fall, **wait capped at 0x8000 samples**. The cap is
    HW-measured against the emulator only: one captured sustain setting fell by 5 every
    0x8000 samples where the uncapped formula predicts no change at all (a second setting,
    7 every 256 samples, fits both).
  - **Public counter model** (`em_spu2_dsp.c`): the current public description's counter
    accumulator, including the all-ones-rate freeze and the minimum increment above shift
    26. It differs from the legacy model (exponential-attack shift ranges, the rate freeze,
    a known sustain-step difference) and is not wired into the shipped output.
- **The envelope is game-visible.** A driver that reads ENVX to free voices makes ADSR
  timing change voice allocation. Extermination: the IOP driver snapshots `ENVX & 0x7FFF`
  per voice each tick; the EE reaper resets a released voice whose reply is below 2. An envelope
  model that reaches zero one tick early changes which voice the next sound gets.
- The envelope registers are live: a hard stop that zeroes ADSR words takes effect at once.
- Unverified: whether a sample reads the level before or after the step; the key-on startup
  delay; phase-negative sweep cases.

## 5. Volumes and volume sweeps

- Voice volume word, fixed mode (bit 15 clear): 15-bit two's complement,
  `gain = value / 0x4000`, so bit 14 is the sign and **a negative volume inverts phase**.
  HW-public; HW-measured that the driver's words reach the registers unscaled (336 register
  stores over 48 voice selections through the original driver and library).
- Games use the sign. Extermination example: a sound behind the camera plays its far channel
  at full amplitude, phase-inverted. Keep signed gains through the whole mixer.
- Sweep mode (bit 15 set): a rate field drives the same envelope clock as ADSR, linear or
  exponential, up or down, either phase. HW-public; implemented in `em_spu2_volume_*`,
  **unverified** against output. Sweeps keep running on an unkeyed voice.
- A mono option, where one exists, is in the game's volume math, not in the SPU2
  (Extermination: both channels take the larger magnitude).
- Effect return (EVOLL/R) is signed Q15, not the voices' Q14 (HW-public). Master volume and
  external-input volumes: see section 7.

## 6. Reverb and effect areas

- Each core has an effect area (ESA..EEA) in sound RAM and a set of tap addresses and
  coefficients; voices are sent to it by the VMIXEL/ER masks; the wet signal returns through
  EVOLL/R. The algorithm (same-side and cross-side reflections, four combs, two all-pass
  stages, 39-tap half-rate resampling, alternating channel per 48 kHz sample) is HW-public
  for the PS1. `em_spu2_reverb.c` implements it with caller-owned RAM and parameters.
- **Unverified for the SPU2:** address units and scaling, internal saturation and rounding
  order, filter phase, RAM/cursor history after a mode change, whether the effect area is
  cleared at init.
- **Get presets by executing the game's own code, not from a table.** Extermination example:
  an exporter runs the original driver's dispatcher and the resident sound library's
  setters for both cores and every effect mode inside the IOP interpreter, with SPU2 MMIO in
  separate storage, and writes the resulting tap words to a local ignored file. Nothing is
  embedded (`tools/audio/export_spu2_effects.py`, `em_spu2_effects.c`). Since port
  bf0e9d25 the driver and the sound library are loaded from the disc's IRX files, not
  from a capture's IOP RAM, with identical records
  ([iop_and_disc_streams.md](iop_and_disc_streams.md) "IOP modules from the disc"); the
  echo and delay modes read two words of uninitialised stack, pinned from the capture
  (their console value is **unverified**).
- Which sounds are sent to reverb is game data. Extermination example: only tones with one
  flag bit set (97 of 99 exported key-ons); the "every SFX track sets the send" claim was
  wrong (section 15).
- The shipped Extermination output is **dry**. The effect-return command is kept and
  recorded but inaudible.

## 7. Core mixing order, master volumes, output

> **Status 2026-12 (supersedes the "open work" and "history" bullets below, kept for the
> story): the core stage was rebuilt from Sony's SPU2 manual, measured against the emulator
> and shipped (port commits 51fdbc17, a5c94ce1). Its rules are in section 7b.**

- **Open work, now permitted.** The SPU2 mixer order, the MMIX and ATTR bit meanings, the
  external-input volumes, the routing between the cores and the effect return are
  documented in Sony's SPU2 manual. Console SDK manuals are a permitted source (owner's
  decision, 2026-12-05): build the stage from the manual, cite manual and section per
  rule, then measure it. Nothing about this stage is verified here yet; do not fill it
  from memory.
- **Why it is missing (history).** A first version existed in the source project for one
  day (2026-10-20, a side branch): a small core-output function with its unit test, a
  stage bridge (a core stage, a VMIX router, a two-core MMIX chain), a stage-routing
  tool, a "cores" experiment in the compare tool and register decodes in the
  stage-state tool. It was written from Sony's SPU2 manual and removed the next day,
  before the branch merged, under a source rule an agent had inferred and the owner
  never gave ([../agents/legal_and_safety_rules.md](../agents/legal_and_safety_rules.md)
  section 4). It was comparison tooling plus the small core function, never part of the
  shipped sound path; its two stage results were withdrawn with it. The commits are kept
  in the port repository on two local branches: `archive/codex2-spu2-core-stage` (the
  code) and `archive/codex2-spu2-removal` (the removal; its diff is exactly what was
  taken out). The port's finish-line list carries the work as an open row.
- **What the gap means today.** The port's Original profile plays without the core
  stage: reverb and the cores' master volumes are not enabled. `em_spu2_output.c` sums
  each core's dry and wet voice buses separately and stops there.
- The emulator tap exposes only the post-master mix, so the manual gives the structure
  and measurement must confirm it. What to measure, against the emulator's tap or on hardware:
  isolated single voices (dry and with send), master volume steps, one core at a time, the
  effect tail after key-off. This needs voice mute/solo in the emulator or a controlled
  driver fixture; plan the emulator feature early.
- Initial register state can still be recorded without interpreting it: executing the
  driver's init in the interpreter gave 1,018 stable written bytes including master, MMIX
  and effect registers; they are stored raw by public register name
  (`tools/audio/spu2_stage_state.py`).
- **A zero master is not a baseline.** The first init probe left both masters at zero (the
  movie tail mutes; a wrapper restores). Comparing a muted model against an audible reference
  lowers RMS for the wrong reason. Follow the game's lifecycle to the state at the first
  compared sample.

## 7b. Measured voice, envelope, reverb and mix rules (second pass, 2026-12)

Compiler-independent hardware rules, each measured against the emulator's SPU2 (PCSX2 software
mixer, tap and SPU RAM) unless marked; the first project's core stage passes all of them
(`runtime/core/spu2/`, `tools/audio/`). Where the emulator and the console could differ, the
emulator is the oracle named in [../emulator/exactness.md](../emulator/exactness.md).

- **Voice path.** Gaussian output n uses decoded samples i..i+3 at counter i (not i-3..i; the
  two cannot be traded with a later key-on unless the pitch divides 3 x 4096). Each product is
  floored; ENVX and the voice volume are floored Q15 products (a positive sample loses 1 per
  stage). Voices 0..23 are core 0, 24..47 core 1. A non-looping voice ends (ENVX 0) when its
  source index reaches the data length minus 16.
- **Envelope.** The rate counter accumulates `0x8000/cycles` per sample and is emptied only by a
  key-on or an envelope step, **not by a phase change**; the decay phase counts its sample before
  comparing with the sustain level. The envelope steps BEFORE the sample it scales (output frame
  n uses the envelope after floor((n+1)*48000/rate) steps). Prove envelope timing on a fast
  attack: an attack inside silent ADPCM hides step-order errors. Sony's SPU2 Overview rate tables
  count at 44.1 kHz. A KON+KOFF in one exchange resolves by sub-sample IOP timing: pick a
  deterministic rule and record it as hardware timing; it only widens a key-on count gap for
  looping sounds (re-key ~20 ticks later), one-shots leave no trace.
- **Reverb.** The input downsampler and the output upsampler round EACH tap's product half up
  (`(x*f + 16384) >> 15`) and sum; flooring the sum is off by -2..+4. The upsampler's doubled
  taps are 16-bit (2*16384 saturates to 32767). The all-pass passes the UNSATURATED difference
  (the memory word saturates). EVOL scales the reverb return when it is mixed, one sample after
  the return is made; baking EVOL into the effect step lands every EVOL write one sample early.
  Prove both cores (a model right on core 0 can be wrong on core 1; core 1's DIFF source pair
  reads back exchanged). Sony's manual documents only ESA/EEA/EVOL of the effect registers:
  check it before treating an emulator quirk as hardware.
- **How these were found.** Score candidate roundings against exact per-step input bounds (two
  reflection writes per step) over several louder intervals; a least-squares fit gives the right
  taps but only rounding candidates separate the rule. Pick windows where the core under test
  starts silent so every summed voice is keyed inside it; prove effect memory per interval with a
  reset to the original at each read (separates filter warm-up from model errors); recover the
  input terms of the first differing word. Before trusting a proof, check that the window
  exercises every path (a quiet title voice left the pass-through, the centre-tap saturation and
  core 1's DIFF pair untested) and the data's dynamic range (a decayed +-1 tail proves addresses
  and rounding, not coefficients or saturation).
- **Cheap oracles.** A menu sound on a silent title screen is an isolated voice (record the RPC
  command queue, the driver's status block per wake, the tap and SPU RAM). The emulator's SPU2
  RAM effect work area is an exact per-stage reverb oracle (zero input, search only the cursor).
  The emulator's event log with register reads (the driver's ENVX polls at exact samples) is the
  cheapest envelope oracle; place events on the tap by anchoring IOP cycles once and mapping with
  `ceil(cycles / 768)` (a per-call 2^32 lift or int() truncation shifts events by a sample).
  A lazily mixing emulator makes ENVX snapshots and per-vsync marks bounds, not sample times, and
  reads of effect memory land between a step's two channels on odd frames (compare n-1..n+2).
- **Movies.** The movie's PCM is core 1's sound-data input through the IOP stream backend, not a
  separate mixer producer. A blocking movie player re-initialises the sound driver at both ends
  (streams stopped and voices freed before; masters, effect mode and stream voices re-taken
  after): read what the original calls around a movie. If the frame step runs the vblank's sound
  exchange at its top (standing for the previous iteration), a blocking call that consumes
  vblanks flips the ownership: the arming step needs one extra exchange, the step after the call
  none. Check by counting the original's exchanges between loop tops at EVERY movie end.
- **Stream start.** A stream player's RPC status reply can be one exchange stale at the start:
  the EE's first copy pass places data by an offset the reply still held (0) and overwrites the
  first 6,144 PCM frames before they play. Model which exchange a status read sees before
  calling a missing intro a decoder bug.
- **Pitfalls found on the way.** Dropping unknown sound ids silently hid missing global sounds:
  export whole id ranges and report unknown ids. An exporter wrapper keyed only by slot leaked
  "attached" state across scopes and a facts table generated from it inherited the leak. A new
  live audio stage needs host-state registration or switch/restore paths drift. The per-vsync
  SPU2 RAM tables rebuild DMA'd stream data: decode stream voices from buffer dumps or the
  port's own render. A sound window must start after the area's bank DMAs. To find where a
  continuous run diverges between sparse windows compare an absolute counter (a key-on serial)
  at one-row captures of each take start. A host that ticks an owner on a copy of its record and
  stores it afterwards makes mid-tick re-readers see the previous frame. A dry-mix comparison
  switch is useful. Range checks written `at - base <= LIMIT - n` underflow for n > LIMIT.
- **Emulator-side register state.** PCSX2's `spu2regs[]` array reads zero (writes go through a
  table into core structs); take register values from an IOP oracle of the driver's init, or
  from the fork's shadow (fork 0.12: states saved before it seed the record from reads, not
  writes: cold boot with `audio_tap {events:["write"]}` to know what the game wrote). KON/KOFF
  are plain 16-bit stores latched to the next sample, not ORed. A fork that changes what a
  hashed debug region means must version-gate every comparator.

## 8. Where the sound driver lives: EE library, IOP module, the exchange

Find this boundary before writing any audio code; it decides what you translate.

- **Pattern (Extermination example).** The sequencer, track table, voice records and voice
  allocator are **EE code** in a statically linked sound library, ticked by a sound thread
  that the vblank handler wakes once per field. It queues 16-byte commands
  `{command, voice, a, b}` (255 per exchange; a full queue drops the command). At the end of
  the tick one **SIF RPC** carries the queue to an **IOP driver module**, which appends it to
  a ring and returns a status block. The IOP module's single driver thread wakes on a hard
  timer every 64 H-lines (128 half-lines), runs every ring command through the resident
  low-level sound library (register writes), then snapshots per-voice ENVX and stream
  cursors into the status block.
- **Latency is part of the game.** A voice keyed at tick K shows a nonzero envelope in the
  EE's copy of the reply from K + 2; a hard-stopped voice is reaped two ticks after the stop
  (HW-measured: per-frame EE tables). Model the exchange (reply = the status as of the
  driver's last tick before the RPC), not "read the voice model now": the latter reaped one
  tick early.
- **What the port translated:** the EE sequencer and allocator (from decomp C, checked in
  lockstep against the original instructions), the EE library's bank-handle and transfer
  functions, the stream part of the IOP module (owned by
  [iop_and_disc_streams.md](iop_and_disc_streams.md)).
- **What the port modelled:** the IOP side of the SFX commands (ring, tick grid, status
  snapshot), the SPU2 voices, SIF DMA and the IOP heap as host-speed services.
- **What it did not run:** the IOP processor. The IOP module is executed only inside test
  oracles, to prove command → register mappings.
- **One timer, one grid.** All command kinds (effects and streams) ride the same RPC and the
  same driver tick. The port once ran two grids (one per producer, started at different
  moments); that is a port inconsistency, not a model choice.
- **The driver tick's phase against the field is hardware timing.** 525 mod 128 = 13: the
  tick drifts 13 half-lines per field, so whether a sample's end is seen before or after a
  given exchange depends on when the timer was armed. The Original profile fixes phase 0 at
  the driver's boot and does not claim the console's phase (convention; see
  [../recomp/fidelity_method.md](../recomp/fidelity_method.md)).
- **Run the driver on the game thread, on the field clock.** Never tick the sequencer from
  the audio device callback: host timing then decides which track and voice a sound gets
  (section 14).
- Fail-stop applies: an untranslated command, an unsupported register or a full ring latches
  a fault instead of being ignored.

## 9. The writes a sound driver makes (worked example)

Extermination's driver commands, as a checklist of what to look for in another game's driver.
Mapping to registers is HW-measured (original driver executed).

| Command | Meaning | Register effect |
|---|---|---|
| 1 | voice volume pair | VOLL, VOLR, unscaled |
| 3 | ADSR pair | ADSR1, ADSR2 |
| 5 | sample start | SSA (split address) |
| 6 | pitch | PITCH |
| 0xA / 0xB | key-on / key-off masks (word a = core 0, word b = core 1) | KON / KOFF, two halves per core, KON before KOFF within one flush |
| 0xC / 0xD | effect-send / noise masks, sent only when changed | VMIXEL/ER; NON |
| 0x14 / 0x15 | effect area end / effect mode | effect registers (the port records the request; it applies nothing) |
| 0x16 | effect return volume per core | EVOLL, EVOLR |
| 0x17 / 0x18 | queued by wrappers; observed to write effect registers, no master or MMIX | not fully established |
| 0x1E | arm the driver timer, register the transfer callback | timer, callback |
| 0x28 | master volume pair of one core (the movie tail mutes both cores; a wrapper restores them afterwards) | MVOLL, MVOLR; six cases executed, including an asymmetric one |
| 0x20 | upload a registered bank from IOP RAM to sound RAM | voice transfer on channel 0; acknowledgement count in the status block |
| 0x3C..0x43 | stream voice setup, volume, rate, key-on, key-off | see the streams doc |

- Per key-on the sequencer sends pitch, volume, start address, ADSR (order matters when you
  map voices between two runs), then the KON mask at the tick's flush.
- **A key-off that reaches a voice in the same flush as its key-on is lost** (the voice had
  not played a sample). HW-measured on the *emulator's* SPU2 state: such a voice sustained
  for 4,515 ticks. Thirteen ambient-loop scripts depended on it. Hardware behaviour is
  **unverified**; the port follows the measurement.
- The driver may never write a loop address: loop points then come only from block flags.
- Banks can carry a pending bank volume that re-sends every owned voice's volume on the next
  tick after an area load. Missing that produced missing commands at every area arrival.

## 10. Sound banks, registries and sequencers as a pattern

- **Resolve ids through the original path, per scope.** id → record table (global or per
  area) → bank handle → script → tone → sample. Export one registry entry per
  (id, area, sub-area) with a state: *audible*, *absent* (the original itself returns "no
  sound"), *unsupported* (needs a driver feature you have not translated, with a reason
  code). Absent and unsupported are first-class: silent, counted, reported once, never
  guessed from another area.
- **Decode trigger scripts into timed operations** (key-on, key-off, portamento, volume
  slide, pan slide, jump, end) with their tick, and run them natively in the translated
  sequencer. Carry enough of the original's intermediate products for slides to recompute
  volumes exactly.
- **Loader is transactional and paranoid**: reject pitch not equal to the ladder result,
  decreasing ticks, missing END, bad loop start, duplicate scopes, trailing bytes; keep the
  old registry on failure. 31 malformed fixtures in the test.
- **Census by reachability, not by what a run happened to play.** Three evidence kinds:
  ROUTE (breakpoints on the sound-request entry points along recorded play:
  `tools/audio/sfx_request_probe.py`), CONST (a closure over calls, installed callbacks and
  function tables of every reached function, collecting constant ids at sound calls), and
  data rules for computed ids (footstep tables, ambient fields). A test fails when a
  reachable id is not exported.
- **Voice allocation is translated, not designed.** Extermination example: the allocator
  never steals an effect voice; with all 44 non-stream voices busy a key-on is dropped; a
  49th concurrent track is refused. A "steal the oldest" policy had no original basis.
- **Bank binding is capture-checked**: every bank header in captured RAM equals the bound
  container apart from bytes the driver writes at run time; samples equal captured sound RAM.
- **Stream voices are reserved** in the voice table (Extermination: voices 0..3, a distinct
  kind the allocator never hands out).
- Verification passes worth copying: lockstep (original sequencer functions executed tick by
  tick beside the native driver, only the hardware command sink replaced; compare every
  command, track field, voice field, cursor and serial), an exhaustion scenario, seeded
  random scenarios, direct oracles on the allocator with random voice tables, and an
  independent second SPU2 model (different language) driven by the original command stream.

## 11. Streamed audio at the SPU2 level

Disc reads, buffering and drive timing are in [iop_and_disc_streams.md](iop_and_disc_streams.md).
At the SPU2 the pattern is:

- Each stream voice owns a small buffer in sound RAM, split in two halves. The driver writes
  block flags into the staged copies so the voice loops over the buffer forever: loop-start
  on the first block of half A, end+repeat on the last block of half B.
- The driver reads NAX each tick; when playback crosses into a half, it transfers the next
  chunk into the *other* half. Stereo = two voices, hard-panned, fed from de-interleaved
  channel data.
- Key-on is "transfer the first chunk, then KON"; so a stream key-on is delayed relative to
  its command. Observe KON where it is applied, not where it is requested.
- ADSR for stream voices is fixed by the driver (full level); ENVX stays 0x7FFF.
- Transfer completion timing (same tick or next) for the streaming channel was **not pinned
  by any capture**; both pass every check.
- The stream voices and the effect voices must end up in **one** output owner if you ever add
  interpolation, reverb or a core stage: summing two finished float mixes loses per-voice and
  wet-send information.

## 12. Host output and headless audio

- **Pull model, one device** (`runtime/include/em_audio.h`): the OS audio thread calls a
  render callback that only sums lock-free rings; no locks, allocation or I/O. One owner
  module holds the device and the producer list (`em_bgm.c`).
- **Producers render on the game thread, per field**, exactly the field's 800 or 801 samples
  at 48 kHz, into single-producer/single-consumer rings. The device must run at 48 kHz (the
  OS converter resamples); any other producer rate is counted, not resampled silently.
- **Headless**: keep the device and its real pull cadence but zero what the callback wrote
  (macOS/iOS backends), or run a timer thread that pulls with no device (Linux sink). Tests
  never make sound and timing does not change.
- **Offline WAV for comparisons** (`EM_REPLAY_AUDIO` in Extermination): no device; the replay
  pulls the same mixer on the game thread once per step into a WAV tied to the game tick.
  Pull **through** field n (`floor((n + 1) * 800.8)` frames) so every producer's ring is
  empty after each pull and one field's samples land at one WAV position whichever producer
  rendered them (`em_replay_audio.h`).
- **Digest instead of audio in tests**: an FNV-1a over every rendered frame lets a test prove
  "this change did not alter the PCM" without storing audio.
- Agents cannot listen. Use per-vsync RMS, peak, onset and silence reports (the fork's
  `analyze`) to sanity-check a capture.

## 13. The comparison method

### 13.1 Record the original in emulated time

- Tool: the debugging fork's **audio tap** writes exactly what the SPU2 mixed: PCM s16
  stereo, 48 kHz, after master volume, before the host's filters and time stretching, with
  no host audio device. A marks file gives, per vsync, the EE cycle, IOP cycle and sample
  index. Sample 0 is the next vsync. Recipes: [../emulator/](../emulator/).
- The tap follows the SPU2 clock, not the vsync: over 19,010 vsyncs it was 14 samples ahead
  of 800.8 per vsync; over 1,800 ticks the count stayed within -1.07..+0.76 samples of the
  measured clock. Always cut by the marks, never by `vsync * 800.8`.
- **A stock emulator could not do this headlessly** (tool, measured over a week): its SPU2
  debug WAV log wrote nothing, its media capture starts only from a menu or hotkey on a
  visible window and needed a matching-architecture FFmpeg, and host-clocked output
  stretches under frame stepping. Budget the emulator feature instead.

### 13.2 Align by the game's own time

- Never align by wall clock or by waveform. Drive both sides from one recorded input file
  and pair rows by **the game's tick counter** (and, across loads, by recording
  segment + offset). Each row carries the audio frame position at that tick on its side.
- Load segments differ in length (disc timing). Either replay the original's measured disc
  reads on the native side (a comparison-only switch; all 57 reads served, zero misses in
  the span) or pair only the play segments and **report** the unmatched tails (5,609
  original frames, 1,114,716 native frames in the example) instead of dropping them.
- An EE-side "voice age is zero" observation localizes a key-on to a tick; it is **not** the
  hardware key-on sample (uncertainty one field, 801 samples). Label such windows
  mixed-event windows, never per-voice evidence.

### 13.3 Compare commands before PCM

- Sample, inline at every main-loop top, the EE sound tables (track table, voice records,
  allocator cursor and serial, the reply block, stream lanes and cues) and, at the RPC call
  site, the whole command queue. The fork's watch tables do this with no stops and no
  observer effect; 600 ticks cost seconds. The port dumps the same view per tick.
  (`tools/audio/capture_sound_original.py`, `compare_sound_ticks.py`.)
- **Normalise history, state it, and keep it minimal.** Voice numbers, the global key-on
  serial and the allocator cursor depend on everything played since boot; map voices through
  each exchange's per-voice commands and compare serials and cursors as differences. Map
  sample addresses one-to-one. Compare the reply's envelope words as the reaper reads them
  (below the threshold or not), not as values.
- **Start from New Game, not from a save card.** A card-start run lacks the history's held
  tracks and voices, so its windows differ from the first row (one window: 418 voice
  differences, all history).
- A PCM comparison is only meaningful where the commands are already equal.
- Three real defects fell out of this boundary on its first use, each present in every area
  including the "finished" first level (section 14).

### 13.4 The emulator's driver timer is not the code's

- The fork's IOP driver tick measured **127.998 half-lines, not 128**, with wakes spread over
  about 14 half-lines and the RPC 7.7 half-lines after the vsync (tool, eleven windows). Its
  phase drifts through a whole period every ~14,500 fields, so no single phase reproduces a
  long capture.
- Therefore: a comparison-only alignment (`EM_IOP_TICK_ALIGN` in Extermination, fed by
  `tools/audio/iop_tick_align.py`) moves the port's one grid at recorded counters to where
  the capture's fitted tick fell. It is off by default, never a player option, and it makes
  the comparison measure game code instead of the capture's timer.
- After alignment the remaining differences were a different class (where a non-looping
  sample's end takes the voice off: the port's voice ends at least 26 output samples later
  than the emulator's). That is a voice-model question, open.

### 13.5 The native observer and the reconstruction

- **Observer** = read-only callbacks in a *private copy* of the build
  (`prepare_spu2_observer.py` patches a disposable tree and records provenance; tracked
  sources are never edited). It records, per producer clock: every applied command and
  register write with the sample *before which* it applies; one 64-byte row per active voice
  per output sample (four-sample source history, fraction, ENVX, volume words, ADSR words,
  the legacy interpolated value, source index and id); source and DMA blobs; and every ring
  drain as a `mix_range` (producer frame → offline output frame).
- **Prove the observer changes nothing**: baseline, observed and sound-logged runs must have
  byte-identical WAVs, input recordings and tick traces.
- **Rebuild the output from the records** and require PCM16 bit-exactness against the
  native WAV, using a clock origin derived from counters, never a fitted shift. The example
  found an 800-sample silent first pull (every one of 7,568 pull records agreed); a stage
  experiment that skipped this check would carry that as a one-field misalignment.
  (`check_spu2_observer_reconstruction.py`, `spu2_observer_controls.py`.)
- These are records of the **port's modelled state**, not of the original's registers. Say
  so in every receipt.

### 13.6 Stage experiments: compare, measure, state

- `spu2_stage_compare.py` re-renders the observer rows offline, adding one stage at a time
  (native voice sum → Gaussian → ADSR → integer voice volume) while keeping native phase,
  history and voice lifetime. `spu2_stage_measure.py` measures every stage over **exactly the
  same paired samples**. `spu2_stage_state.py` supplies initial register words, raw.
- Rules that kept the numbers honest: verify input hashes before comparing (a same-length
  replacement is rejected); one bounded lag chosen from the baseline and reused unchanged
  for every stage; report max and RMS per channel, including worse results; keep
  `fidelity_pass` false unless everything is bit-exact with zero alignment uncertainty.
- Result: the three voice stages together explained almost none of the residual. RMS can
  fall while max error rises. The error budget lay in what was not modelled or not aligned
  (core stage, wet path, key-on sample, source phase), which is why section 0 says what it
  says.

### 13.7 The comparator's refusals

`tools/audio/test_spu2_output_compare.py` (generic): integer PCM max/RMS overall, per channel
and per event; **no gain fit, no resampling, no offset search, no dropped tails, no "prefix
matches" pass**; every span needs alignment evidence with an uncertainty in frames; per-voice
claims need separate isolated captures with stated provenance. Exit 0 only for bit-exact,
fully covered, zero-uncertainty input. Its unit test rejects a one-LSB change.

### 13.8 What was accepted, and why

| Accepted difference | Why |
|---|---|
| A sample's end (or a hard stop) seen one exchange apart | the driver tick's phase against the field is hardware timing; counted and reported per window |
| Voice numbers, track numbers, serials, allocator cursor | history since boot (the original's title screen plays through the driver; the port's driver started later); normalised, never ignored silently |
| Envelope reply values (as opposed to "below the reaper's threshold") | the IOP samples the envelope at its own tick |
| Stream refill read phase a few ticks apart | same timer; partly removed by tick alignment, not settled |
| Interpolation, ADSR stepping, reverb, core stage, master volumes | labelled boundaries of the shipped output; no certification claimed |
| Load-segment audio | disc timing; reported as unmatched coverage |

Not accepted, each fixed when found: a wrong request word, a missing command, a command on
the wrong tick, a sound present or absent against the original.

### 13.9 Test the model before the waveform

DSP primitives get hand-evaluated cases from the public documentation plus **mutation
controls**: deliberately wrong builds (flipped interpolation phase, no exponential scaling,
unsigned volume, wrong crossfeed, wrong wrap, truncating rounding) must compile and fail the
same assertions. Synthetic tests prove the documented arithmetic, never hardware equality.

## 14. Pitfalls and lessons

- **Wrong pitch anchor.** A pitch-ladder anchor read from the wrong table index made all
  5,758 tone references ×1.53 too high. Tell-tale: everything sounds "bright", durations
  short. Fix: execute the original pitch function in the oracle for every exported key-on.
  **Cost:** about 3.5 months (first effects build to the registry rewrite).
- **Sequencer on the audio callback.** Ticks ran on wall-clock time, so track numbers, voice
  records and reaping followed host timing and no per-frame comparison could hold.
  **Cost:** about two weeks, found only when a gameplay comparison disagreed.
- **Two tick grids for one driver timer.** **Cost:** about six weeks, visible only as voices
  reset one tick apart.
- **The listener was a label.** The distance listener address was documented as "the hip"; it
  is a field of the player record, which differs from the pose's hip inside the stage
  update. Every footstep was a few per cent quiet and off-centre. **Cost:** hid through the
  first level's audio certification until request words were compared tick by tick.
- **Host math in a request path.** `sinf`/`atan2f` instead of the game's own math left
  request words one unit off. Bind positional gains to the translated original functions.
- **Offline pull one field short.** Music landed one field after effects in every comparison
  WAV. **Cost:** hid until the first sample-accurate original recording (0.97 field measured).
- **A field misread as a sound id.** Voice records "holding id 0x413" were voices whose age
  counter passed 1043. Check the field's definition before reading a value as evidence.
- **Decompiled C was wrong in three places** in the sound driver (an inverted condition, two
  masks merged, a signed compare read as unsigned); lockstep against the original
  instructions caught each. Near-miss C is not ground truth.
- **A comparison switch changed the code path.** The sound-dump switch's name disabled the
  no-render mode, so the run drew pictures and hit an unrelated fault. Comparison switches
  must not alter which subsystems run; test that.
- **A source rule nobody had given.** A reviewer inferred, from a project goal, that
  console SDK manuals were not a permitted source; code built from Sony's SPU2 manual
  was removed, not re-derived, and its results withdrawn. The owner had never set that
  rule and withdrew it when he learned of it. **Cost:** the core stage, two
  measurements, and six weeks in which the subsystem was treated as closed. Confirm any
  rule that removes work with the owner before applying it (section 7).
- **Receipts in a retired worktree are not evidence.** The lane's numbers survive only as a
  record; re-run before relying on them. Keep receipts where the doc that cites them lives.
- **Do not let a mixed window stand in for a voice.** Stale envelope replies and wet tails
  make "single sound" windows candidates at best.

## 15. Overturned claims (keep the pattern in mind)

| Earlier claim | What overturned it |
|---|---|
| "The original's audio cannot be recorded headlessly" | the fork's emulated-time tap |
| "Every effect track sets the reverb send" | the instructions set it only for one handle class; the decomp C had the test inverted |
| "The oldest voice is stolen when all are busy" | the allocator's trackers never record a candidate; effect voices are never stolen |
| "A looped tone keyed on and off in one tick is silent and restarts" (documented semantics) | emulator state: the key-off is lost, the voice sustains |
| "Effects play at a stored bank rate" / 22,050 Hz default | no rate is stored; pitch is computed per trigger |
| Sustain steps follow the unbounded wait formula | captured envelope words need the 0x8000 cap |
| Stage rows "core routing + master" and "reverb" | withdrawn when the core stage was removed (section 7); re-measured when rebuilt (section 7b) |
| ADPCM prediction truncates (plain `>> 6`) | emulator tap of an isolated voice: it rounds (+32) |
| Reverb taps floor their sum; EVOL baked into the effect step | per-step input bounds: each product rounds half up; EVOL scales the return when mixed |
| "A decayed quiet reverb proof certifies the model" | dynamic-range check: it proves addresses and rounding only |

## 16. Not verified (carry these as open, not as facts)

- PS1→SPU2 correspondence of Gaussian interpolation, ADSR edge cases, sweep volumes, reverb
  equations, the resampling filter and its phase.
- Core stage beyond what section 7b measured: external-input volumes and clipping points outside the exercised windows (the manual is the starting point).
- The hardware key-on sample and startup delay; where a non-looping sample's end stops a voice.
- Noise generator (no bank used it). Pitch modulation (two tones
  needed it; unsupported).
- The lost same-flush key-off and the 0x8000 envelope cap are emulator measurements.
- The console's driver-tick phase; the emulator's 127.998 period is the emulator's.
- Durations in the Cost lines are from commit dates and are approximate.
- Labelled HW-public above from general public knowledge, with no project document or
  measurement behind them in the sources: the 2 MB sound RAM size (the game's effect-area
  end addresses are consistent with it), the register names the project docs do not
  themselves use (ESA/EEA, MVOLL/R, ENDX), the nibble order inside an ADPCM block, and the
  hardware pitch cap. Check them against the public references before relying on them.

## 17. What to do first on the next game

1. Find the sound boundary: which code is EE (sequencer? only a request API?), which IOP
   module, which RPC, how often, what the reply carries. Write section 8 for your game.
2. Get the emulated-time audio tap and per-tick watch tables working before any audio code.
3. Decode containers and write a byte-identical repacker; verify samples against captured
   sound RAM ([../assets/](../assets/)).
4. Translate the request path and the sequencer from the decomp; lockstep them against the
   original instructions with only the command sink replaced.
5. Run the driver on the game thread on the field clock (572/375 samples per half-line for
   NTSC); model the exchange and its reply latency; one tick grid.
6. Start the voice model with ADPCM, loops, pitch, ADSR, signed Q14 volumes; label
   interpolation, reverb and the core stage as open items in the feature list, and build
   the core stage from the SPU2 manual early (section 7) instead of leaving it out.
7. Build the per-tick sound-state dump in the port on day one and compare **commands** from
   New Game continuously; add request words and track volumes to the compared keys.
8. Only then record PCM on both sides, with the strict comparator, and decide per stage
   whether to measure it black-box (plan voice isolation in the emulator) or leave it open.
9. Keep every source public; record raw what you cannot decode.

## Sources

- Port `docs/SPU2_OUTPUT.md`, `docs/SFX_PITCH.md`, `docs/SFX_SEQUENCER.md`,
  `docs/SFX_REGISTRY_FIRST_LEVEL.md`, `docs/SOUND_SECOND_HALF.md`, `docs/LEVEL2_AUDIO.md`,
  `docs/AREA11_PANEL_SFX.md`, `docs/IOP_STREAM.md` (driver table, stated models),
  `docs/LEVEL_SMOKE.md` ("The sound state"), `docs/STARTUP.md` (developer switches),
  `docs/FIDELITY_FEATURES.md`, `docs/PORT_PROFILES.md`, `docs/FINISH_LINE.md` (R04),
  `docs/DISC_ONLY.md` ("disc-spu2", "disc-sfx").
- Port code `src/em_audio.h`, `src/audio/**`, `src/game/em_spu2_*.{c,h}`,
  `em_sfx.{c,h}`, `em_sfx_bank.{c,h}`, `em_bgm.{c,h}`, `em_sound_bank.{c,h}`,
  `em_ee_sound_lib.{c,h}`, `em_movie_sound.{c,h}`, `em_replay_audio.h`; tools
  `tools/*spu2*`, `capture_sound_original.py`, `compare_sound_ticks.py`,
  `iop_tick_align.py` and their tests.
- Decomp `docs/CAPTURES_AUDIO.md`, `docs/FINDINGS.md` ("Audio — VAG ADPCM", "SFX pitch
  system", "SShd bank format"), `docs/VIDEO_COMPARE.md` ("Audio", "The fork path"),
  `docs/PCSX2_FORK.md`; fork docs on the audio tap and its file formats: `agent/docs/RECIPES.md` section 9, `agent/docs/FORMATS.md` (first read in the fork's earlier game-named entry doc, recipe 15.3).
- Project memory: `pcsx2-audio-recording-for-comparisons`, `sony-manuals-allowed` (it replaced `no-leaked-docs`),
  `faithful-experience-not-hardware`.
- Public hardware references the project used: PSX-SPX (SPU), ps2tek (SPU2), the PS2SDK
  register reference.
