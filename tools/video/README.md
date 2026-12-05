# tools/video — comparison and playthrough videos

Use this when you want to **show** what the per-tick comparisons already prove: a
side-by-side video of the original (in the debugging PCSX2 fork) and the native port
driven by the same inputs, or a captioned "the agent plays the game" video made from the
kept takes. Both pipelines produce one lossless master and never re-record gameplay.

Method, pitfalls and the measurements behind the rules:
[`../../knowledge/emulator/video_compare.md`](../../knowledge/emulator/video_compare.md).

Everything these tools write (frames, audio, archives, videos) is derived from the user's
own disc: it goes under the project's ignored `build/` and is never committed. Posting a
finished clip is the user's call.

## Files

Status meanings: AUTHORING_RULES.md section 4. **None of the needs-config tools was run on a
second game.** What was run here: `python3 -m py_compile` on every file, an import of every
module with and without a `ps2project.toml` (config values picked up, defaults otherwise),
and `video_compare.py synth` + `info` on the built-in demo script (no disc data needed).
No emulator, port or ffmpeg run was made from this library.

### Shared

| File | Purpose | Status | Inputs | Adapt |
|---|---|---|---|---|
| `videocfg.py` | Lazy, tolerant access to `ps2project.toml` for both pipelines (project root, `[tool.*]` values, address tables, fork / port / emulator-tool paths) | generic | `ps2project.toml` (optional at import) | nothing |

### `video_compare/` — original vs port, side by side

| File | Purpose | Status | Inputs | Adapt |
|---|---|---|---|---|
| `video_compare.py` | Dispatcher: `all`, `native`, `ps2`, `compose`, `drift`, `synth`, `info`, `clean`; picks a python that has each stage's modules | needs-config | a recording (`.rec`), `[tool.video_compare]` | `out_dir`, `port_dir`; replace the `DEMO` input script |
| `emrec.py` | The input-recording format (`EMREC 1`: one text row per main-loop step), the sync phases, the segment scheduler, the processed-pad model, a PNG writer | reference | — | `phase_of`, `ADDR` (`[tool.video_compare.addr]`), `PadBlock` are per game; format + scheduler carry over |
| `native.py` | Port side: plays a recording headless and uncapped, receives frames through a FIFO, has the port render its mixer offline, writes `native.rec` + `frames/` + `audio.wav` + `frames.json` | reference | recording, the built port | speaks one port's env switches and capture stream; rewrite `run()` / `FifoReader` for your port |
| `ps2_fork.py` | Original side on the debugging fork: cold boot, title driven, one stop per main-loop top, processed pad written after the input step, GS fields read from GS memory, emulated-time audio tap; writes `ps2.rec` + `frames/` + `audio.wav` + `ps2_extra.json` | reference | recording, the user's ISO, the fork + its `pcsx2dbg` client | title driver, movie handling, draw-environment layout, every address |
| `ps2.py` | Helpers `ps2_fork.py` reuses (`post_input_pc`, `word_map` de-swizzle) + the **retired** driver for a stock PCSX2 v2.6.3 (save state per frame, ini switching) kept as a record | reference | title save state, stock emulator data | use the fork path; keep the helpers |
| `compose.py` | Aligns the two frame streams by (segment, offset), labels them, builds the audio, encodes MP4 or the lossless MKV, verifies the lossless file by decoding it again, writes the drift and field-phase reports | needs-config | the two run folders | labels, fonts, `field_size`, `tick_hz`; the drift columns come from `emrec.py` |

### `youtube_video/` — captioned playthrough from the kept takes

| File | Purpose | Status | Inputs | Adapt |
|---|---|---|---|---|
| `capture.py` | Replays one kept take on the fork and captures a window exactly: every displayed GS field, the audio tap with per-vsync marks, a per-tick table of the draw environments + vitals; proves the capture is the kept play | needs-config | a take folder, `[tool.youtube_video]` + `.addr` | draw-environment location, vitals address |
| `fields.py` | `frames` / `meta` (fields as the picture: line-doubled at their interlaced height; a port archive's `"full"` frames come from its `full.mkv`), `pack` (capture store -> small lossless archive, decode-verified), `join` (prove a take boundary) | needs-config | a capture folder or a packed archive | `field_size`, `tick_hz` |
| `script.py` | Drafts the caption script `<take>.json` (`yt-captions/2`) from the take's timeline and threat monitor; keeps hand-written events and notes across re-drafts | reference | take `timeline.json`, `threats.json`, `rows.tbl` | event kinds and wording are the source project's; format + method carry over |
| `gamelook.py` | Draws the side bars with the game's own font and menu art, read at render time from the port's exported assets | reference | the port's ignored `assets/` | parses one port's asset formats; write your own `Look` |
| `compose.py` | Composes a take window, a multi-take clip or the whole run (`--manifest`: the emulator's archives from `base_run.py` or the port's from `port_run.py`, told apart by the manifest's `format`) into the layout; one encoder pass; FFV1 or x264rgb + PCM | needs-config | captures / archives, caption scripts, `gamelook` | canvas, labels, `title_prefix`, `scripts_dir`; replace the `Look` |
| `base_run.py` | The whole-run loop: capture each take whole (+3-vsync tail), verify, pack beside the next capture, delete the store, join boundaries, write `MANIFEST.json`; disk-floor guard | needs-config | the kept chain (`chain.json`) | sizes per field are one game's measurements |
| `scripts/example_take.json` | A made-up caption script showing the `yt-captions/2` schema | generic (example data) | — | write one per take in your project (`scripts_dir`) |

| `port_run.py` | The run video recorded **from the native port**: one port process plays the whole kept chain; every displayed frame streams through a FIFO into per-take lossless archives (`fields.mkv` + `full.mkv`, `native.json` with a caption vsync per frame, `audio.wav`, `port.json`); every tick checked against the recording while recording; stop and resume rules; `manifest` | reference | the built port, the kept chain, the port's `watch_takes.py` | the port's env switches, playback-log columns, fault patterns and samples-per-step rule are one port's; POSIX only |
| `port_compare.py` | A port archive against the original's archive of the same take: one constant display delay, per-frame share of differing pixels, per-second best-lag sound correlation and level (a measure, not a gate) | needs-config | two take archives | `field_size`, `audio_rate` |

Not copied: the source project's caption scripts (game captions); its `diffmap.py` and
`diffmap_known.json` (where the port's recording differs from the original in video time:
the known list is that game's residuals; the method is in
`knowledge/emulator/video_compare.md` section 3.8, including what the finished run added:
re-measuring a take whose archive is newer than its measurement, and classifying a
stretch where most pixels differ by searching its own field offset and sound lag).
`port_compare.py` here still uses one display delay per take: inside a movie, search the
offset per stretch as that section says before reading its numbers.

## Config keys

All optional unless noted; defaults in brackets. Paths are relative to the project root.

`[paths]` — `iso` (the user's disc image), `original_elf` / `boot_elf` (scanned for one
call site), `references` (legacy emulator data, `ps2.py` only), `port` (fallback for
`port_dir`).

`[emulator]` — the same keys `../emulator/pcsx2_session.py` reads: `run_lock`
[`build/.pcsx2.lock`; exported as `PCSX2_AGENT_LOCK` before the fork's client is
imported], `fork_repo` [`../pcsx2-agent`; env `PS2_PCSX2_FORK_REPO` wins],
`fork_python` [`<fork_repo>/agent/python`: the folder holding the fork's `pcsx2dbg`
client], `fork_app`, `bios_dir` (the user's BIOS folder: required by the fork's
launcher), `ini` (base ini, optional), `profile`, `keep_root` (where the fork puts
every instance's write root: name a durable folder; exported as `PCSX2_AGENT_KEEP`),
`iso` (overrides `[paths].iso`), `vsync_hz` [59.94]. The fork's own variables
(`PCSX2_AGENT_APP`, `_BIOS_DIR`, `_INI`, `_KEEP`) win over the keys. A profile that pins
`timing.probe_blocks: "split"` adds `split_probe_blocks` to every launch
(`videocfg.fork_launch_defaults`). The fork side of `ps2_fork.py`, `videocfg.py` and
`youtube_video/capture.py` follow the general fork's client 23474dc19 (version 0.8.0):
the emulator's log and the files it wrote are taken from the paths the client reports
(never built from the scratch folder), nothing of a session is deleted (the launcher
removes its own scratch; a capture's files are moved out of the write root), and a
take is replayed under the timing model its `start.json` records. Not run against an
emulator.

`[tool.record_guided_run]` — `out` (the kept chain; default of `takes_dir` below),
`segments_dir` (where `timeline.py` lives; default `../emulator/guided_run_reference`).

`[tool.video_compare]`

| Key | Default | Meaning |
|---|---|---|
| `out_dir` | `build/video_compare` | run folders |
| `port_dir` | `[paths].port`, else `../port` | the native port's checkout |
| `port_binary` | `build/extermination` (example) | the port's executable inside `port_dir` |
| `iso` / `elf` | `[emulator].iso` then `[paths].iso` / `[paths].original_elf` then `[paths].boot_elf` | overrides for the booted image and the scanned ELF |
| `state_prefix` | example serial + CRC | PCSX2 save-state name prefix (legacy driver) |
| `left_label`, `right_label` | "Original — PS2 (PCSX2)", "Native port" | the two side labels |
| `summary_title` | "original vs native port" | end card's first line without `--title` |
| `fonts` | host system fonts | label font candidates (never the game's) |
| `field_size` | `[512, 224]` | one displayed GS field, width x height |
| `tick_hz` | `[60000, 1001]` | logic tick rate as a fraction (PAL: `[50, 1]`) |
| `audio_rate` | `48000` | SPU2 output rate |
| `[tool.video_compare.addr]` | Extermination example values | `counter area bd8 spad task0 pos yaw movie vsync pad_struct loop_top main_loop_start main_loop_end input_step fade movie_driver frame_idx field draw_ctx draw_state` |

`[tool.youtube_video]`

| Key | Default | Meaning |
|---|---|---|
| `out_dir` | `build/youtube_video` | `capture/`, `native/` (archives + `MANIFEST.json`), `base_log/`; `port_native/`, `port_log/`, `port_work/` (`port_run.py`) |
| `takes_dir` | `[tool.record_guided_run].out`, else `build/guided_play` | the kept chain (`chain.json`, one folder per take) |
| `scripts_dir` | `tools/youtube_video/scripts` | the project's caption scripts |
| `python` | project `.venv`, else current | interpreter for `fields.py` (zstandard + fork client) |
| `assets` / `port_dir` | `<port_dir>/assets`; `port_dir` falls back to `[tool.video_compare].port_dir` | the port's exported assets for `gamelook.py`; the checkout `port_run.py` runs |
| `port_binary` | `[tool.video_compare].port_binary` | the port executable `port_run.py` starts |
| `look_files` | four example file names | the font / backdrop / box / colour files inside `assets` |
| `field_size` | as `video_compare` | one field |
| `tick_hz_nominal` | `[emulator].vsync_hz`, else `59.94` | clock <-> vsync conversions (one value everywhere) |
| `audio_rate` | `48000` | tap sample rate |
| `labels` | `["OBJECTIVE", "EVENTS"]` | the left bar's two headers |
| `title_prefix` | `"Playthrough"` | the master's title tag |
| `vital_marks` | `[50, 75, 100]` | thresholds at which a rising vital gets a line (`script.py`) |
| `pickup_text`, `use_text` | neutral wording | event wording; put your game's own message wording here |
| `floor_gb` | `12.0` | free disk kept by `base_run.py` |
| `store_bytes_per_field`, `archive_bytes_per_field` | `160000`, `60000` | disk estimates (re-measure) |
| `draw_slot_bytes`, `draw_env1_offset` | `0x190`, `0x40` | layout of the game's draw-environment slots |
| `[tool.youtube_video.addr]` | example values | `counter`, `draw_ctx` (both fall back to `video_compare.addr`), `vitals` |

## External requirements (and where they run)

| Requirement | Used by | Where it runs |
|---|---|---|
| Python 3.11+ (`tomllib`), numpy | everything | native (arm64 macOS / Linux / Windows) |
| Pillow | both `compose.py`, `gamelook.py` | native |
| zstandard | `fields.py`, legacy `ps2.py` | native (the project's `.venv` in the source project) |
| ffmpeg + ffprobe with `libx264rgb` and/or `ffv1`, `libx264` + `aac` for the MP4 | `compose.py` x2, `fields.py pack` | native (Homebrew arm64 on macOS) |
| The debugging PCSX2 fork + its `pcsx2dbg` Python client (MIT, shipped with the fork; not in this library) | `ps2_fork.py`, `capture.py`, `fields.py`, `script.py` | the fork is x86_64: Rosetta on Apple Silicon; hidden window, under the run lock |
| `tools/emulator` of this library (`pcsx2_session`, `parse_pcsx2_state`, `record_guided_run`, `record_original_play`, `guided_run_reference/timeline`) | `ps2.py`, `capture.py` | native |
| The built native port with input replay, frame capture and offline audio | `native.py` | native |
| The user's own disc image and BIOS | original side | local only |

Nothing needs the Linux container. The software GS renderer is required on the original
side (only it keeps the rendered pixels in GS memory).

## How these fit together

### Side-by-side comparison (`video_compare/`)

```
port (windowed, a person plays)  --input record-->  run.rec          (EMREC 1)
run.rec --native.py--> native/  native.rec  frames/NNNNNN.png  audio.wav  frames.json
run.rec --ps2_fork.py--> ps2/   ps2.rec     frames/NNNNNN.png  audio.wav  ps2_extra.json
native/ + ps2/ --compose.py--> <name>.mkv | .mp4, <name>_drift.{txt,json}, <name>_summary.json
```

1. **Record** once on the port (its input-record switch) or write a script with `synth`.
2. **native**: the port replays the recording; its playback log `native.rec` says, per tick,
   which recorded segment and offset it applied and which capture index it wrote.
3. **ps2**: the fork cold-boots the disc, the title is driven to the same start, and the same
   scheduler applies the same pads; `ps2.rec` logs the same columns from the original's RAM.
4. **compose**: frames are paired by (segment, offset); loads are trimmed or held; each side's
   audio follows its own frames; the drift report names the first tick where position or
   heading differs and how many pairs were drawn on the same half line.

`video_compare.py all` runs 2-4; `--skip-native` / `--skip-ps2` reuse a stage.

### Captioned playthrough (`youtube_video/`)

```
kept take (start state, input.log, rows.tbl, timeline.json)
  --capture.py-->  capture/<take>_<v0>_<v1>/  store/ (fields)  audio.wav(+.marks)  draw.tbl  capture.json
  --fields.py pack-->  native/<take>/  fields.mkv  native.json  audio.wav(+.marks)  capture.json  verify/
  --fields.py join A B-->  verify/join_from_<A>.json          (take boundary proved)
timeline.json + threats.json --script.py draft--> <scripts_dir>/<take>.json   (+ hand-written notes)
archives + scripts + gamelook --compose.py--> master.mkv  (+ stills, compose.json)
base_run.py run       = capture -> verify -> pack -> delete store -> join, for every take
base_run.py manifest  = native/MANIFEST.json; compose.py --manifest renders the whole run
port_run.py run       = the same run recorded from the port: port_native/<take>/ (one process, no joins)
port_run.py manifest  = port_native/MANIFEST.json; compose.py --manifest renders it with the same captions
port_compare.py P O   = how far a port take's pictures and sound are from the original's archive
```

The packed archive (`native/<take>/`) is the lossless record of the run; the composed
master is a render of it and can be rebuilt at any time. Composing needs only the archives,
the caption scripts and the look assets, so it can run on another computer.

## Output format rules (project convention; the user's decisions in the source project)

- **One lossless `.mkv` master.** Video: the composed RGB frames exactly (H.264 lossless RGB,
  `libx264rgb -qp 0`, or FFV1 level 3 with every frame a key frame and slice CRCs). Audio:
  uncompressed PCM s16le. The file is decoded again and compared with what was composed by
  SHA-256 (comparison tool: video always, audio at speed 1).
- **The original's sound.** The comparison master carries the original in the left channel
  and the port in the right (`--audio both`), or the original alone; the playthrough master
  carries the emulator's SPU2 tap cut at per-vsync sample marks.
- **No added subtitle line** under the title; title, side labels and tags stay. The game's
  own subtitles are part of the frames. In the playthrough layout nothing is drawn over the
  picture at all: captions live only in the two side bars.
- **No compressed copies.** The MP4 path of `video_compare/compose.py` (H.264 yuv420p + AAC,
  CRF or two-pass to a size) exists for quick inline sharing and is not the deliverable; an
  upload file, if one is ever needed, is made at the upload step and not kept.
- **Frames are never blended or smoothed.** Speed-ups drop frames; scaling is nearest
  neighbour; each field is shown at its own interlaced height (line-doubled, the half-line
  field one line lower).
- **Captions and chapters come from the timeline**, never from memory: every caption entry
  carries the `source` record it was taken from (a timeline beat or event, a monitor event, a
  section of the run plan), and a note without a recorded source does not belong in a script.
  The chapter list for a video description is printed by the take recorder's `chapters`
  command from the same timeline (tools/emulator).
