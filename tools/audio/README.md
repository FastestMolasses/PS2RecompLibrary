# tools/audio: SPU2 capture, alignment and comparison tools

Use this when you set up audio comparison for a PS2 port: recording the original's SPU2
output in emulated time, comparing the game's sound commands tick by tick, and measuring an
SPU2 model stage by stage without fooling yourself. The method and what it proved are in
[`knowledge/ps2/spu2_audio.md`](../../knowledge/ps2/spu2_audio.md), section 13.

All files come from the Extermination port (`extermination-port/tools/`; each file's `Origin:` line names its commit, `61ae64aa` for those refreshed 2026-12-12) except
`sfx_request_probe.py` (decomp `tools/` @ `61be81f3`) and `spu2_stage_bridge.c` (port
`tests/`). Each has an `Origin / Status / Adapt` header.

**What was run here.** Every Python file passes `py_compile`.
`test_spu2_output_compare_unit.py` was run from this folder (9 tests, OK, about half a
second, no assets). The two C unit tests under `runtime/core/spu2/tests/` were compiled and
run in a scratch folder (360 DSP checks and the reverb suite pass, after the 2026-12-12 refresh; the three
`EM_SPU2_MUTATE_*` builds fail as they must). **Nothing else was run**: every other tool
needs the emulator fork, a disc image, captured RAM or the Extermination port tree.

**Status summary.** Three files are `generic`. Everything else is `reference`: it names
Extermination's addresses, file layouts and sibling-repository paths (the header's `Adapt`
line says which). None reads `ps2project.toml`; parameterizing them without being able to run
them was judged riskier than leaving a marked worked example. A new game rewrites the
address tables and paths, and keeps the method.

## Files

### Generic

| File | Purpose | Inputs | Adapt |
|---|---|---|---|
| `test_spu2_output_compare.py` | The strict comparator. Integer max/RMS per channel and per event between two WAVs; no gain fit, no resampling, no offset search; uncovered frames and nonzero alignment uncertainty make the gate fail. Imported by `compare_spu2_alignment.py`, `spu2_stage_compare.py`, `spu2_stage_measure.py` | a JSON manifest (`reference`, `native`, optional `mix_spans`, `events`, each with `alignment_evidence`); 48 kHz stereo PCM16 WAVs | nothing (rate and channel count are constants at the top) |
| `test_spu2_output_compare_unit.py` | Synthetic controls for the comparator (one-LSB change, malformed formats, missing coverage, uncertain alignment) | none (temp files) | nothing |
| `split_module.py` | Moves named C functions, with their leading comment blocks, out of a large `.c` into a new module and writes the header; the compiler, not grep, finds the couplings. Not audio-specific (it was written to split the port's 11.8k-line gameplay file by subsystem) | `--src`, `--module`, `--export`, `--internal` | nothing |
| `spu2_adpcm.py` | SPU2 ADPCM decoder for Python exporters; the predictor ROUNDS, `(s1*f0 + s2*f1 + 32) >> 6` (measured against the emulator's audio tap over an isolated original voice; a truncating decoder is off by a few LSB per sample, and `tools/assets/decode_sound.py` / `audio_export.py` still truncate) | bytes of ADPCM frames | nothing |

### Recording the original (emulator fork)

| File | Purpose | Status | Inputs | Adapt |
|---|---|---|---|---|
| `capture_spu2_output.py` | Replays a recorded input file on the fork and taps the mixed SPU2 output in emulated time; logs "voice age is zero" observations per tick to locate sounds | reference | an input recording (`emrec`), the decomp checkout for `emrec`, `ps2_fork`, `pcsx2_session` | the voice-record address and layout; the session and player modules (`tools/emulator/pcsx2_session.py`, `tools/video/video_compare/`) |
| `capture_spu2_aligned.py` | The same capture, plus per-tick EE sound observations (voices, the IOP reply, sequencer and stream lanes) and the original's measured disc reads, for an input-aligned original/native pair | reference | as above | the four table addresses and the field map |
| `capture_sound_original.py` | No audio: inline watch tables of the EE sound state at every main-loop top and of the command queue at the sound RPC call, each row checked against the take; `--iop-ticks` adds tables of every IOP driver wake, RPC and vsync with EE cycles; `--watch-pc` adds a table sampled each time the EE reaches a PC (chosen spans and registers: one call's inputs); `--spu` (with `--iop-ticks`) adds the driver's status block, SPU2 RAM and registers at the first row and the fork's audio tap, with `--events`, `--stages`, `--fx` and `--spu-ram` for the event log, per-core stage taps, effect work areas and stream buffers | reference | a kept guided take (state + pad log), the fork's Python package, `tools/gs/capture_gs_original.py` helpers | every address and span, the RPC call PC, the IOP module base and offsets, the output folder |
| `sfx_request_probe.py` | Which sound ids the original requests along a recorded route (breakpoints on the request entry points, with caller and result), plus a reachability scan that finds constant ids at sound calls in code the route can reach | reference | the route census sessions (`tools/testing/census/route_census.py`), a RAM image for the scan, `tools/assets/gen_sfx_registry.py` | entry-point addresses, the argument registers, the per-function data rules, the census file paths |

### Recording the port

| File | Purpose | Status | Inputs | Adapt |
|---|---|---|---|---|
| `capture_spu2_native.py` | Headless native replay of the same input file to a WAV on the game's field clock, with a receipt (hashes, environment, replay coverage) and PASS only when every measured disc read was served | reference | the input recording, the original's reference recording, a drive-replay file (`tools/iop/drive_replay.py`), a private binary | the `EM_*` switches of your port; platform check |
| `prepare_spu2_drive_replay.py` | Anchors the original's measured disc reads to the replay's segments so load timing is equal on both sides | reference | the aligned capture's `drive_reads.json`, the recording | the drive-replay format |
| `prepare_spu2_observer.py` | Builds a private observer copy of the port (never edits tracked sources): applies the documented observation patch and extra hooks in an ignored folder, records before/after hashes; `--finalize` hashes the capture | reference | the port tree | every patch anchor is a line of the Extermination port |
| `spu2_observer_capture.c/.h` | The observer itself: events (commands and register writes with the sample before which they apply), one 64-byte row per active voice per output sample, source and DMA blobs, ring-drain ranges | reference | compiled into the private build | hook points; keep the record layouts |

### Comparing

| File | Purpose | Status | Inputs | Adapt |
|---|---|---|---|---|
| `compare_sound_ticks.py` | Port vs original EE sound state and every sound RPC exchange, paired by the game's tick counter, after normalising history (voice numbers, serials, sample addresses; a movie's tick compares the first and last exchanges that carried commands) | reference | the port's per-tick sound dump (JSONL), the original's watch tables | the table spans, voice fields, key list and the command classes |
| `iop_tick_align.py` | Fits the emulator's IOP driver-tick line from an `--iop-ticks` capture and prints per-counter phase entries for the port's comparison-only alignment switch | reference | an `--iop-ticks` capture folder | 128 half-lines per driver tick and 525 per field are this driver's and NTSC's; paths |
| `compare_spu2_alignment.py` | Pairs WAV spans by recording segment and offset, reports uncovered frames, matches sound onsets between the two timelines; a lag search bounded to one field is a diagnostic only | reference | both captures (+ `--observer`), `numpy` | voice field names, recording format |
| `check_spu2_observer_reconstruction.py` | Proves that the offline reconstruction from observer records equals the native WAV bit for bit per segment, using a counter-derived clock origin | reference | native capture folder, reconstruction WAV, the clock receipt | recording format |
| `spu2_observer_controls.py` | Normalises effect-send and effect-return changes from the observer; maps each producer clock to WAV time through recorded ring drains; executes the original driver for the command → setter mapping | reference | observer capture, IOP oracle, disc image, captured IOP RAM | driver commands; oracle module |

### Stage experiments and original-driver probes

| File | Purpose | Status | Inputs | Adapt |
|---|---|---|---|---|
| `spu2_stage_compare.py` + `spu2_stage_bridge.c` | Re-renders observer rows offline, adding one stage at a time (native voice sum, Gaussian, ADSR, integer voice volume) with native phase and lifetime kept; a manifest `cores` entry runs the configured single-core stage (`spu2_stage_core`: dry + effect return, then main volume) over established dry/wet bus WAVs, 12-byte/frame controls and an exported effects asset, only with explicit zero-history evidence | reference | a `spu2-stage-input-v1` manifest; compiles the bridge with `em_spu2_dsp.c`, `em_spu2_reverb.c`, `em_spu2_effects.c` | source paths in `compile_bridge` (here: this folder's bridge and `runtime/core/spu2/em_spu2_{dsp,reverb,effects}.c`); the private output root |
| `spu2_stage_measure.py` | Measures every stage WAV over exactly the same paired samples; baseline reconstruction is checked first; `--cores` adds the routed core stage's outputs and the reverb increment; never reports a fidelity pass | reference | the alignment report, the clock receipt, stage WAVs, optionally `spu2_stage_route.py`'s report | report layout |
| `spu2_stage_state.py` | Initial SPU2 register words written by the original driver's init, by public register name, with MMIX, ATTR, AVOL/BVOL and EEA decoded per Sony's SPU2 Overview manual | reference | IOP oracle, disc image, captured IOP RAM | the oracle module and defaults |
| `spu2_stage_route.py` | Conditional offline core routing and reverb over a completed voice-stage report: VMIX routing of each voice into per-core dry/wet buses, then the two-core MMIX chain (core 0 feeds core 1) through `spu2_stage_bridge.c`; writes master-only and with-reverb WAVs and the reverb increment; zero-history experiment, never a fidelity pass | needs-config | a stage report, an observer-controls report (`spu2_observer_controls.py`), the exported effects asset | the effects asset check (size, magic, mode words) is the port's own format; untested on a second game, not run here |
| `probe_spu2_initialization.py` | Executes the original driver module's entry, RPC thread, init command and the game's effect commands in the IOP interpreter (only named OS imports scripted, MMIO in separate storage) and records the stable register bytes | reference | as above, plus the decomp C of the game's sound init | the init function file names, the import ordinals this driver reaches |
| `probe_spu2_master_restore.py` | Reads the master-volume callers and arguments from pure decomp C (movie mute, restore) and executes the driver to confirm the register writes | reference | as above | function names, command number |
| `export_spu2_effects.py` | Exports reverb presets for every core and mode by executing the original driver and library setters; writes a local ignored file the runtime loads (`em_spu2_effects.c`). The IOP image is built from the disc's IRX files (`../iop/iop_disc_image.py`), proven base-independent by a second build at other bases and checked by a read-before-write footprint; a capture, when present, is compared word for word and on every footprint byte | reference | disc image, decomp C of the game's sound init; optionally a captured IOP RAM | file format, mode count, module names and bases, the pinned driver digest; pin `STACK_RESIDUE` and `REFERENCE_IOP_SHA256` from your own capture (blank here) |

## Dependencies that live elsewhere

The reference tools import modules by their Extermination names. Their library homes:
`emrec`, `ps2_fork` → `tools/video/video_compare/`; `pcsx2_session`, `record_guided_run` →
`tools/emulator/`; `capture_gs_original` → `tools/gs/`; `drive_replay` → `tools/iop/`;
`route_census` → `tools/testing/census/`; `gen_sfx_registry` → `tools/assets/`. The IOP
instruction oracle they call (`test_iop_stream_reference`: `DriverOracle`, `iso_file`) and
the fork's table reader (`pcsx2dbg.tables`, part of the fork's own Python package) were not
copied into this folder; see `knowledge/ps2/iop_and_disc_streams.md` and
`knowledge/emulator/`.

## How these fit together

```
 1. what does the game ask for?      sfx_request_probe.py  (ids, callers, reachability)
 2. are the commands the original's? capture_sound_original.py ─┐
                                     port per-tick sound dump  ─┼─> compare_sound_ticks.py
                                     iop_tick_align.py (phase) ─┘
 3. record both mixes                capture_spu2_aligned.py  (original, emulated time)
                                     prepare_spu2_drive_replay.py -> capture_spu2_native.py
 4. align and locate                 compare_spu2_alignment.py   (segment/offset, coverage)
 5. instrument the port              prepare_spu2_observer.py + spu2_observer_capture.c
                                     check_spu2_observer_reconstruction.py  (bit-exact or stop)
 6. state the original starts from   probe_spu2_initialization.py, probe_spu2_master_restore.py,
                                     spu2_stage_state.py, spu2_observer_controls.py,
                                     export_spu2_effects.py
 7. measure stages                   spu2_stage_compare.py -> spu2_stage_measure.py
 everywhere                          test_spu2_output_compare.py  (the only judge of "equal")
```

Do the steps in this order. Step 2 is cheap (seconds per 600 ticks on the fork) and found
three real defects; steps 3 to 7 cost days and, in Extermination, ended with a measured but
uncertified waveform because the SPU2 core stage was missing (removed under a source rule
since withdrawn; it is open work, knowledge/ps2/spu2_audio.md section 7). Decide how far down
to go before building steps 5 to 7.

Rules every tool here follows, worth keeping when you rewrite them: a fresh output folder
under an ignored `build/` (never overwrite), symlinked roots refused, hashes of every input
in a receipt, no payload printed, the emulator started and stopped only through the owned
session and its run lock, and exit code 0 meaning "the diagnostic completed", never "the
audio is faithful".

## Emulator fork client (2026-12-05)

`capture_sound_original.py` and `capture_spu2_aligned.py` follow the general fork's client 23474dc19 (fork version 0.8.0). Not run against an emulator.
Files the emulator wrote (tables, the tap's marks) are taken from the session's `root` (the
write root the fork's client reports, under the project's keep root), and a take is
replayed under the timing model its `start.json` records
(`pcsx2_session.probe_blocks_for`). `capture_spu2_output.py`, `compare_sound_ticks.py`,
`iop_tick_align.py` and `sfx_request_probe.py` needed no change beyond the client's commit
in their comments (they reach the fork only through the driver or its offline table
reader).
