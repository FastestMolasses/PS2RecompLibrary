# runtime/ — non-graphics services (core/, audio/, include/)

Use this when you start the native port of another PS2 game and need the parts that
are not the renderer: the frame loop and task table, the scene-coordinator pattern,
sound (SPU2 pieces, the sound-driver exchange, the mixer), the IOP stream and disc
backend, the module loader, the memory card, movie timing, pad input, replay and
start-at-area, settings, and the per-OS audio output. The graphics and platform
layers are in [README_GRAPHICS.md](README_GRAPHICS.md); the EE/VU float model in
[eefloat/README.md](eefloat/README.md).

Everything here is copied from the Extermination port (`extermination-port @
aaa50ba1`). Each file's first comment gives its origin, status and what to adapt.

- **Nothing here was built as a whole in this library.** Exceptions, stated by the
  agents who copied them: the two SPU2 unit tests were compiled and run from the
  library copies (they pass), and `tools/audio/test_spu2_output_compare_unit.py` ran.
- Status words: **generic** = no game knowledge in the code; **needs-config** = a few
  marked constants or names to change, **untested on a second game**; **reference** =
  tied to Extermination (its original addresses, record layouts, driver commands);
  kept as a worked example, usually not buildable alone because it includes game-side
  headers that were not copied.
- Include paths are the port's (`"game/..."`, `"em_*.h"` with one `-Isrc`). Map
  `game/<file>` to `runtime/core/<service>/<file>` and the contracts to
  `runtime/include/`.
- **Most `reference` files are hand translations of one game's functions** (the port's
  own source, named by original address, no instruction listings). They are here to
  show the technique. Before sharing the library outside the project, decide whether
  those translations should travel with it (list in "Translations of game code").
- Three initializers that held captured or measured game data were removed by the
  copying agents (see "Stripped"); no asset or data table is included.

## How the pieces fit

```
main (core/main_reference/main.c)
  settings chosen once  ->  window + gfx  ->  service boots (fail-stop)  ->
  hooks installed into the frame loop  ->  boot task  ->  run  ->  teardown

frame loop (core/frame/em_frame)            one emulated vblank per step
  top of step:  field toggle, vblank count,
                movie vblank work (core/movie/em_movie_field),
                sound service field  ->  core/iop_stream/em_stream_live field:
                    IOP clock, sound driver tick (core/spu2/em_sfx),
                    stream reads (core/iop_stream/em_iop_stream),
                    loader drive clock (core/module_loader)
  pad read      core/pad/em_input (raw pad buffer -> the game's pad block)
  tasks         core/frame/em_task  ->  slot 0: front end / game task
                    (core/scene: state, classifier, frame machine, pool)
                slot 2: the module loader's task
  services      message service, fade, stream lanes (em_stream_lanes_original),
                rumble countdown (core/pad/em_pad_actuator)
  kick          renderer boundary (README_GRAPHICS.md)

audio thread (audio/<os>, contract include/em_audio.h)
  pulls core/spu2/em_bgm: sums lock-free rings filled on the game thread by
  the SFX voices and the stream backend (the movie sound rides the stream backend)

memory card  core/memcard/em_memcard answers the card library's calls from host
             folders; em_card_original / em_save_original are the game's screens
replay       core/replay/em_replay (input record/playback as an input filter),
             em_start_at (start-at-area through the game's own LOAD screen)
```

Knowledge docs per service: [architecture](../knowledge/recomp/architecture.md),
[frame timing and boot](../knowledge/ps2/frame_timing_and_boot.md),
[SPU2 audio](../knowledge/ps2/spu2_audio.md),
[IOP and disc streams](../knowledge/ps2/iop_and_disc_streams.md),
[overlays and module loading](../knowledge/ps2/overlays_and_module_loading.md),
[memory card and saves](../knowledge/ps2/memory_card_and_saves.md),
[movie playback](../knowledge/ps2/movie_playback.md),
[pad input](../knowledge/ps2/pad_input.md),
[performance](../knowledge/recomp/performance.md).

## Files

### include/ — contracts (non-graphics)

| File | Purpose | Status | A new game must supply |
|---|---|---|---|
| `include/em_audio.h` | Pull-model audio device contract: create/destroy/pause/resume, real-time callback rules | generic | nothing |
| `include/em_input.h` | Pad model (`EmPadState`, canonical DualShock bits), keyboard map, gamepad overlay, input filter hook, the raw 8-byte pad-library buffer, plus one game's pad unpack entry | needs-config | its own pad-unpack translation, dead zones, key map |
| `include/em_movie.h` | Decoder contract: open, info, next picture in display order, read PCM16; no clock of its own | generic | nothing for stereo PCM16 48 kHz movies |
| `include/em_settings.h` | The one settings struct, its Original-profile constant, launch-time selection | needs-config | its own switch list |
| `include/em_math.h` | Column-major 4x4 helpers; one engine's exact world projection | reference | re-derive the projection from its own projection builder; host floats only |

### audio/ — per-OS output (backends of `em_audio.h`)

| File | Purpose | Status | Supply |
|---|---|---|---|
| `audio/mac/em_audio_mac.c` | AudioUnit default output; headless keeps the pull cadence but zeroes the output | generic | `em_headless()`, `em_audio_muted()` from the platform contract; link AudioToolbox |
| `audio/ios/em_audio_ios.{h,m}` | RemoteIO backend, audio session, interruption and suspend handling | generic | same; link AVFoundation |
| `audio/linux/em_audio_linux.c` | Headless sink only (a timer thread pulls the mixer, no device) | generic | a real ALSA/PipeWire output for windowed builds |
| `audio/win/em_audio_win.c` | Skeleton: `create` returns NULL; the WASAPI plan is in its comment | generic | the WASAPI implementation |

### core/frame/ — main loop, task table, tracing

| File | Purpose | Status | Supply |
|---|---|---|---|
| `em_frame.{h,c}` | The frame loop: one vblank per step, the original main loop's steps as installable hooks, the blocking-movie continuation, NTSC pacing with absolute deadlines, a per-step timing probe, a host-quit gate (a card write finishes before any quit path ends the run), a pulled-out/put-back controller answered as libpad would (updated 61ae64aa) | reference | its own measured step list and hooks; the fade and pad-read translations it includes |
| `em_task.{h,c}` | One engine's 3-slot task table (register, replace-current, dispatch, preserved tail bytes) as native records. Compiles alone | reference | its own scheduler's slot count, states and reset rules |
| `em_main_loop_and_gap.{h,c}` | Literal translation of a main loop, its start-up and its vblank handler with one worker per callee and per hardware boundary. Compiles alone; never bound live in the source project | reference | the same for its own main loop, checked by an instruction oracle |
| `em_frame_trace.{h,c}` | JSONL recorder of the native call order per task tick in the emulator tracer's vocabulary; errors latch into the trace. libc only | reference | its own record fields |
| `em_fast.{h,c}` | Fast-forward start of a recorded playback (no picture, sound or pacing up to a point, then normal presentation) | reference | its replay's segment vocabulary; the equal-digest proof |

### core/scene/ — the scene-coordinator pattern

| File | Purpose | Status | Supply |
|---|---|---|---|
| `em_scene_state.h` | Single storage for every original byte the frame machine owns, named by original address, with accessors, a fault latch and the progress block as a union pinned by static assertions | reference | its own memory map |
| `em_scene_workers.h` | Worker table: one typed pointer per original callee, readers, store workers, a trace hook; NULL is a fault | reference | its own callees |
| `em_scene_classify.{h,c}` | The frame classifier: a pure function over the state, the smallest complete core | reference | its own classifier |
| `em_scene_frame.{h,c}` | The in-game frame machine and its two world-frame variants over the state and the worker table | reference | its own frame machine (includes `em_status_frame.h`, not copied) |
| `em_actor_pool.{h,c}` | Actor pool (alloc, link, unlink, free, walk) as native records with original offsets, `record_image()` for RAM comparison, listed fail-stops | reference | its own pool functions and record fields |

Not copied on purpose: `em_scene_task.*` (the task chain: more of the same, all game
logic) and `em_scene_bindings.*` (7,200 lines binding this game's subsystems).

### core/spu2/ — sound

| File | Purpose | Status | Supply |
|---|---|---|---|
| `em_spu2_dsp.{h,c}` | Gaussian 4-tap interpolation, ADSR counter model, fixed and sweep volume, Q15 gain with floor rounding, from public SPU documentation (the Gaussian table and integer stages live in `em_spu2_gauss.h`) | generic | nothing; the Gaussian/Q15 stages were later measured against SPU2 output, the ADSR/sweep model not |
| `em_spu2_gauss.h` | Header-only integer sample stages shared by every voice renderer: the public 512-entry Gaussian table, floored Q15 products, 4-point interpolation | generic | nothing (include path) |
| `em_spu2_reverb.{h,c}` | Reverb from the public PS1 equations (reflections, combs, all-pass, 39-tap half-rate filter) on caller-owned effect RAM | generic | every effect parameter and the RAM; SPU2 correspondence measured for one effect mode only (both resamplers round each tap product half up; EVOL scales the return at mix time) |
| `tests/spu2_dsp_test.c`, `tests/spu2_reverb_test.c` | Hand-evaluated cases with mutation controls | generic | include-path fix |
| `em_spu2_effects.{h,c}` | Loader for locally exported reverb presets (CRC, coverage, bounds checks) | reference | its own exporter, mode count and driver identity |
| `em_spu2_output.{h,c}` | Per-core dry/wet voice buses on the public DSP, behind a comparison-only switch, plus `em_spu2_output_core` (dry + effect return, then master volume) and the per-core integer bus render; the two-core stage itself is not copied | reference | its driver's command mapping (uses `em_sfx_bank.h` types) |
| `em_sfx_bank.{h,c}` | SFX registry loader, translated sequencer/allocator, the shipped voice model (ADSR with a rate counter that carries across phase changes, signed volumes, loop replay, Gaussian interpolation, per-core integer buses; needs `em_spu2_gauss.h`) | reference | its own registry format and sequencer translation |
| `em_sfx.{h,c}` | Sound service on the field clock: EE queue to IOP ring exchange, driver-tick grid, status reply latency, lock-free ring to the audio thread | reference | its ids, positional solver and services (read `em_sfx_field_at` first) |
| `em_bgm.{h,c}` | Mixer owner: one device, N lock-free producers, offline pull, a zero-dependency WAV reader | reference | its producer list (the stream producer, which also carries the movies' sound in the source port, is in `core/iop_stream/`) |
| `em_ee_sound_lib.{h,c}` | Translations of seven EE sound-library functions (bank handles, upload command, acknowledgement) with a workers struct and a fail-stop latch | reference | its own translations, checked by an instruction oracle |
| `em_sound_bank.{h,c}` | Sound-bank upload bound to the IOP backend, plus comparison-only replay of recorded transfer answers | reference | the seed state (stripped here), its IOP backend |

### core/iop_stream/ — IOP side, disc reads, streams

| File | Purpose | Status | Supply |
|---|---|---|---|
| `em_iop_stream.{h,c}` | The IOP-side backend: half-line clock, EE command queue and per-field status exchange, IOP heap model, SIF DMA, sector reader with host-speed and measured-drive modes and a replay table, voice model hooks, lock-free mixer ring; includes the translated stream part of one sound driver | reference | its driver's record layouts, command numbers and module offsets; every measured constant re-measured |
| `em_stream_lanes_original.{h,c}` | The EE-side music/voice lane state machine (one storage, workers by original address, integer-only EE float) | reference | its own stream sequencer |
| `em_stream_live.{h,c}` | The single owner binding lanes + backend + export; boot order, per-field hook, comparison switches, the drive-replay table parser | reference | its entry list and the bytes owned elsewhere |

### core/module_loader/, core/overlay_pattern/

| File | Purpose | Status | Supply |
|---|---|---|---|
| `module_loader/em_module_loader.{h,c}` | Loader service: pack reader, host drive, memory regions keyed by original address with split-on-overlap, fault latch, measured-read table lookup, replay, the pack mapped read-only (em_file_map.h, not in the library), a screen-module drive-timing rule with a head hook (updated 61ae64aa) | reference | the loader's translated state machine, the task table, its measured-read rows and drive-rule busy values (stripped here: placeholders that never match) |
| `overlay_pattern/overlay_binding_pattern.h` | Trimmed composite showing an overlay module's contract: view accessors, fault latch, per-hook wrappers, the call record, generated adapters and dispatch cases (as comments). Not a buildable unit | reference | everything |

### core/memcard/

| File | Purpose | Status | Supply |
|---|---|---|---|
| `em_memcard.{h,c}` | Host memory card: a card port is a host folder holding the game's files byte for byte; answers the card library's calls by original address with the "one pending command, result at the next sync" shape; read-only mode, test root override, fail-stop on unrecorded cases; since 61ae64aa host disk/permission failures run the game's own failure path (a negative result, not a fail-stop), a card taken out answers as the original's empty slot, free space is the host volume's when smaller, `em_memcard_changing(quiet_ms)` for the quit gate. POSIX file calls | reference | its card-library entry addresses and globals, its measured answers; Win32 file calls |
| `em_save_original.{h,c}` | One game's save writer and load enumeration (one card command per frame behind a sync poll, check byte, slot headers) | reference | its own save code translation and local exports (icon, names) |
| `em_card_original.{h,c}` | One game's card screen state machine past the slot choice, plus (61ae64aa) the boot's card check and its no-card / cards-full screens | reference | its own card screen |

### core/movie/

| File | Purpose | Status | Supply |
|---|---|---|---|
| `em_movie_field.{h,c}` | Pure state model of one blocking movie driver on the vblank clock: opening waits, display gate on a field-0 vblank, two sends per picture, two-slot ring, end stall, skip gate, closing waits, which fields sound. Compiles alone | reference | its driver's rules and per-movie measured configuration |
| `em_movie_sound.{h,c}` | (retired in the source port, kept as an example) Movie PCM as one producer of the shared mixer: lock-free ring, 800/801 frames per NTSC field, no gain, no resampling | needs-config | the PAL field length if PAL; a mixer that sums it |
| `em_replay_audio.h` | Where an offline audio pull stops (through field n, 800.8 frames per step) | needs-config | the PAL constant if PAL |

The per-OS decoders behind `include/em_movie.h` are under `runtime/platform/`
(README_GRAPHICS.md).

### core/pad/, core/replay/, core/settings/, core/main_reference/

| File | Purpose | Status | Supply |
|---|---|---|---|
| `pad/em_input.c` | Implementation of `include/em_input.h`: host pad to raw pad buffer, round-gate to square-gate stick mapping, one game's pad unpack and demo pad-record step; releases every held key on `EM_EVENT_FOCUS_LOST`; `em_input_gamepad_attached` / `em_input_keyboard_active` (61ae64aa) | needs-config | its own unpack and record translations |
| `pad/em_pad_actuator.{h,c}` | One game's pad block actuator fields with the rumble dispatch/request/countdown/stop bound over them; the only platform boundary is the actuator write; the rumble table is read from a local export | reference | its rumble routines and table export; a decision on host haptics |
| `replay/em_replay.{h,c}` | Input record/playback as an input filter: one row per main-loop step, sync by phase segments, movie skip flags, optional rand and clock following, capture requests, offline audio WAV | reference | its phase classifier and anchor columns |
| `replay/em_start_at.{h,c}` | Start-at-area: verifies a locally built start card, serves it read-only, presses through the title and the game's own LOAD screen, then hands the pad back; the per-frame pad-script player | reference | its save directory and slot file names (placeholders here), start-point table, refusal list |
| `settings/em_settings.c` | Implementation of `include/em_settings.h`: environment-variable stand-in for a launcher (61ae64aa: a `sound_dry_mix` comparison switch added) | needs-config | its switches and variable names |
| `main_reference/main.c` | Bring-up skeleton: order of checks, service boots, hook installation, teardown, exit code from latched faults; since 61ae64aa the player's-app start (data root, busy-lock report, log redirect, first-launch data check, stop alert, rebuild relaunch) and the host quit gate | reference | everything it installs |

## What a new game must supply (summary)

1. **The measured main loop** (steps, call sites, what the vblank handler does) and
   the scheduler's semantics: rewrite `core/frame` to that list.
2. **Its own canonical state and worker tables** for the frame machine: `core/scene`
   shows the conventions only.
3. **The sound-driver boundary:** which EE library functions and which IOP driver
   commands exist, the exchange timing, the driver tick; then the registry/bank
   exporters. The DSP pieces (`em_spu2_dsp`, `em_spu2_reverb`) and the audio backends
   carry over unchanged.
4. **Stream and loader exports** in its own container shapes
   (`tools/iop/`), and its own measured drive constants if the optional drive-timing
   switch is wanted.
5. **Card library entry points and save code** translations; `em_memcard`'s host
   folder model and pending-command shape carry over.
6. **Movie driver rules** (ring size, skip gate, per-movie measured numbers); the
   decoder contract and the field-clock idea carry over.
7. **Pad unpack translation**; the pad model, raw-buffer boundary and stick mapping
   carry over.
8. **Switch list and options registry.**

## Translations of game code (decide before sharing)

These `reference` files are the port's hand translations of original game or
game-linked library functions, kept as worked examples:
`core/scene/em_scene_classify.c`, `em_scene_frame.c`, `em_actor_pool.c`;
`core/frame/em_task.c`, `em_main_loop_and_gap.c`;
`core/spu2/em_sfx.c`, `em_sfx_bank.c`, `em_ee_sound_lib.c`, `em_sound_bank.c`;
`core/iop_stream/em_iop_stream.c` (its driver part), `em_stream_lanes_original.c`;
`core/memcard/em_save_original.c`, `em_card_original.c`;
`core/movie/em_movie_field.c`; `core/pad/em_input.c` (unpack part),
`em_pad_actuator.c`; `core/module_loader/em_module_loader.c` (loader hooks).
None contains instruction listings or disc bytes (checked with
`tools/agents/check_no_disassembly.py`), and AUTHORING_RULES section 4 allows port
source as `reference`. If the library is to be published, the owner may prefer to
replace them with shorter made-up examples of the same shape.

## Stripped from the copies

| File | Removed | Why |
|---|---|---|
| `core/spu2/em_sound_bank.c` | the seed-state initializer (zeros and a comment now) and two captured id values in a comment | captured from the original's title-screen RAM |
| `core/module_loader/em_module_loader.c` | the measured per-read rows and the screen-module drive rule's chunk/header busy values (placeholder rows that can never match) | keyed by disc sector and sector count |
| `core/replay/em_start_at.c`, `core/memcard/em_save_original.{h,c}` | the save directory and slot file names (placeholders) | names from the game |

Kept and flagged in the file headers as this game's measurements, not disc bytes:
the seek-distance classes and related constants in `em_iop_stream.c`; a SHA-256 of
the game's sound driver module in `em_spu2_effects.c` (an identifier).
