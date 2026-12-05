# tools/emulator - driving the original game in a debugging PCSX2

Use this when you need the ORIGINAL game as an oracle: step it one main-loop frame at
a time, set the pad, read memory, save exact states, record a person's or an agent's
play and prove the recording replays exactly, or probe what the original does per tick.

Everything here is our own Python. It **wraps** the debugging PCSX2 fork's own Python
package `pcsx2dbg` (MIT, shipped inside the fork repo at `agent/python`); nothing from
the fork is copied into this library. All output of these tools is disc-derived (RAM
images, states, captured fields, pad logs, memory cards): keep it under git-ignored
`build/`.

**Status of the fork side (2026-12-05).** These tools were written against the fork's
earlier, game-named client, adapted to the general fork's client, and adapted again to
the client of **version 0.8.0** (branch `agent-debug`, commit `23474dc19`):

- the instance's write root comes from the client (`ForkSession.root`), never from a
  path built by hand; it lives under the **keep root** (`[emulator] keep_root`,
  exported as `PCSX2_AGENT_KEEP`), which no tool deletes;
- the drivers delete no fork session folder (the launcher removes the disposable
  scratch at shutdown); a take's memory card lives in a temp folder of the tool's own;
- the profile is checked against the running game (`serial`, optional `crc`), and an
  engine the client cannot drive is refused;
- every take records its **timing model** and is replayed under it (`fork_timing`,
  `probe_blocks_for`, `ForkSession(probe_blocks=)`); canonical blocks are the default
  (`[emulator] blocks`);
- "no reply" is told apart: `EmulatorBusyError` (alive) and `EmulatorGoneError`
  (exited), both under `TransportError`;
- input logs are read through the client (every pad slot; the `.ports` sidecar is kept
  with each take).

**The client at 0.10.0** (commit `86b653378`) only adds to that interface, so the
drivers still follow it. One addition was taken up: the **configuration fingerprint**
(`fork_config(hello)`, `ForkSession.config`, `config_differs(meta, now)`). `launch.log`,
`snapshot.json` and every take's `start.json` record `config` (the fingerprint and
whether it is the fork's reference configuration; `None` on an engine before 0.10.0),
and a verify records the replay's against the take's
(`../../knowledge/emulator/exactness.md` section 4). Not taken up, because the fork's
own tools do them: `profile discover` (run it once per game, through the fork), the
`pcsx2dbg.provenance` comparisons, and **boot-rooted recordings**
(`pcsx2dbg.recording`). The recorders here still make **state-rooted** takes with pads
sent per tick: such a chain does not survive an emulator update by itself
(`../../knowledge/emulator/determinism_and_replay.md` section 14 says what to record
first on a new project, and what a project with such takes must do).

Every call was compared with the client's signatures, the modules import with the
client on the path, launch configurations build and the emulator-free checks pass;
**nothing was run against an emulator after either adaptation**. Prove each tool on
first use: first the fork's own tests on its test program
(`../../knowledge/emulator/debug_fork.md` section 12), then
`test_pcsx2_session_fork.py --live`. The riskiest untested changes are the recorders'
card folder, moving files out of the write root instead of copying them, and the
multi-slot replay timeline.

Safety rules these tools encode (details: `../../knowledge/emulator/session_safety.md`):
one run lock with an owner record, hidden launches, scratch data and keep root outside
`~/Documents`, a lease on every instance, "never stop what you did not start",
recordings are never deleted by cleanup.

## Files

| File | Purpose | Status | Inputs | What to adapt |
|---|---|---|---|---|
| `pcsx2_session.py` | The session driver: `ForkSession` (the fork; run lock + owner record, hidden, scratch data, lease, exact one-frame steps, pad, memory reads/writes, snapshots), `OriginalSession` (a stock PCSX2 with PINE + a v1 DebugServer), the fork-state manifest resolver, `--sessions / --reap / --stop`. Also the lazy project config `CFG`, `LazyImport`, and the fork glue every file here uses: `fork_environment()` (exports the project's lock, emulator, BIOS folder, ini and profile under the client's variable names), `fork_launch_defaults()` (also `split_probe_blocks` when the profile pins split), `check_fork_server()` (server name and the client's compatibility rule), `fork_timing()` / `probe_blocks_for()` (the timing model of an instance / of a recording), `read_input_log()` / `replay_input_log()` (the client's every-slot reader and replay), `GuardedClient`, and the errors `TransportError` > `EmulatorBusyError`, `EmulatorGoneError`. `ForkSession` has `.root`, `.keep_dir`, `.game`, `.timing`, `.versions`, `.profile_check` and the arguments `keep_base`, `probe_blocks`, `allow_profile_mismatch`. | needs-config (untested on a second game; adapted to the fork's client 23474dc19, version 0.8.0; not run against an emulator) | `ps2project.toml`; the game's profile; the fork app + its `pcsx2dbg`; the user's BIOS folder; an ISO; a state the fork saved (or none = cold boot) | `[emulator]` keys below and the profile. Measure pad latency and the frame boundary PC on your game. |
| `test_pcsx2_session_fork.py` | Unit checks of the frame-step rule "a tick stop that executed nothing is not a frame", of the timing model helpers, of the busy / gone error mapping and of the keep-root export; `--live` steps a real state. | generic (unit part); needs-config (`--live`) | none (unit); a fork state (`--live --state KEY`) | nothing |
| `fork_states.py` | Rebuild named save states from a cold boot in the fork (points matched by game-state spans, not by counters), phase-lock them, write `manifest.json`, verify every state loads; the title driver. | reference | config paths; `route_capture.py`; for the legacy targets, old states or their cached spans | `SPANS`, `fingerprint()`, `title_inputs()`, `opening_pass()`, the save-point chains |
| `ps2_card.py` | Write a formatted empty 8 MB memory card image, a card holding one save directory built from loose files, and read a card (`ls`, `read_file`). | generic | none / a folder of save files / a card image | nothing |
| `parse_pcsx2_state.py` | Extract a `.p2s` save state's zstd entries (EE RAM, scratchpad, GS, VU, IOP, SPU2, hardware registers); a heuristic scan of EE RAM for runs of bone matrices. | generic (extraction); reference technique (bone scan) | a `.p2s`; the `zstandard` package | nothing for extraction |
| `record_original_play.py` | Record a person playing in a visible fork window (pad log + per-tick table + start/end machine hashes + card), then prove a hidden replay of the pad log ends on the same machine. Takes chain. | needs-config (untested on a second game); `write_rec`/`trace` = reference part | `[tool.record_original_play]`; a title state; `ps2_card.py` | `title_state`, `spans`; write your own per-tick recording format in place of `write_rec` |
| `record_guided_run.py` | The agent-played run: a chain of takes (segments), each recorded with pad-only input, checkpointed, exact-replay verified, kept or retried; `show`, `fork`, `scout`, `probe`, `backfill`, `selftest`; pause flag; path guard. | reference | `[tool.record_guided_run]`; `guided_run_reference/{segments,threats,scouts,timeline}.py`; `record_original_play.py` | `player()` (the checkpoint), your segments module |
| `guided_take_probe.py` | Replay a kept take hidden with log probes on PCs and a per-tick/per-PC table; copy `calls.bin`, `x.tbl` out. | needs-config (untested on a second game) | a kept take; PCs / spans on the command line | nothing |
| `load_wait_probe.py` | Characterize a streamed module load: per-dispatch breakpoints (request, dispatch, read kick, poll + return value) vs. unperturbed per-frame boundary reads, while a recorded beat is replayed. | reference | `route_capture.py`; two recorded beats | the four PCs, `slot2()`, `gates()`, `beats()` |
| `route_capture.py` | The scripted-route base layer (stripped copy): `Sampler` (one batched read of named spans per tick, counter first and last), `Route` (one tick per step, pad set/press, `until(pred, limit)`, closed-loop steering, trace + snapshot), Use/menu helpers with retries, `run_beat`, the phase lock and pad corrections used to re-record an older emulator's captures. Imported by `fork_states.py`, `load_wait_probe.py` and `guided_run_reference/`. | reference | `pcsx2_session.py`, `fork_states.py`, `parse_pcsx2_state.py`; a reachable `ps2project.toml` (it imports config names at import time) | every address, decoder and beat; see `guided_run_reference/README.md` |

Folders written separately: `guided_run_reference/` (see `guided_run_reference/README.md`),
`port_side_reference/` (see `port_side_reference/README.md`), `../video/` (see
`../video/README.md`).

## How these fit together

```
ps2project.toml -> pcsx2_session.CFG (lazy)          parse_pcsx2_state (zstd entries)
                        |                                    ^
                        v                                    |
   pcsx2_session.ForkSession  --- snapshot() ----------------+
     run lock + owner record, hidden launch, scratch, lease
     step() = one main-loop frame; pad(); read()/write()
        |                    |                         |
        v                    v                         v
   fork_states.py       record_original_play.py    route_capture.py (separate)
   cold boot -> named   a person's takes:          scripted beats, Sampler, Route
   states + manifest    pad log -> exact replay         |
        |                    |  (arm/disarm/machine/     v
        |                    v   records/timeline)  guided_run_reference/ (separate)
        |               record_guided_run.py  <---  segments, threats, scouts, timeline
        +-------------> GuidedSession(ForkSession): takes, tries, chain.json, verify
     (title state)           |
                             v
                 guided_take_probe.py, load_wait_probe.py   (probes over recorded material)
                 ps2_card.py: each take's card_start.ps2 / card_end.ps2
```

1. **Session driver.** `ForkSession` takes the run lock, launches hidden on scratch,
   sets the fork's tick PC to the main-loop top and steps exactly one frame per
   `step()`. Everything else builds on it.
2. **States.** `fork_states.py` produces the named starting states (title, first
   control, ...) from a cold boot with a fixed RTC, and the manifest that
   `pcsx2_session.fork_state()` resolves keys and aliases through.
3. **Recorders.** A take = start state + pad log + end machine hashes (+ card). Human
   takes (`record_original_play.py`) and agent takes (`record_guided_run.py`) have the
   same on-disk shape, so one replayer, one port-side player and one prober serve both.
   A take is kept only if a hidden replay of its pad log reproduces the end machine.
4. **Probes.** With an exact replay available, any question about the original
   ("which values does it read at this PC, per tick?") is a replay with log probes or
   tables armed (`guided_take_probe.py`), not a new recording.

## Config keys

All read lazily through `pcsx2_session.CFG` (so `import` works with no config). Paths
may be relative to the project root. "Example" = the Extermination value.

### `[emulator]` (and the `[paths]` / `[target]` keys used)

| Key | Type | Meaning | Default | Example |
|---|---|---|---|---|
| `emulator.fork_repo` | path | the fork's checkout (env `PS2_PCSX2_FORK_REPO` wins) | `../pcsx2-agent` | `../pcsx2-agent` |
| `emulator.fork_python` | path | folder holding the fork's `pcsx2dbg` package | `<fork_repo>/agent/python` | same |
| `emulator.fork_app` | path | the built emulator: a `.app` bundle (env `PCSX2_AGENT_APP` wins) | `<fork_repo>/build-x64/pcsx2-qt/PCSX2.app` | same |
| `emulator.bios_dir` | path | the user's own BIOS dump, only read (env `PCSX2_AGENT_BIOS_DIR` wins). **Required to launch**: the fork has no default | - | the read-only BIOS copy under the references folder |
| `emulator.ini` | path | the base `PCSX2.ini`, only read (env `PCSX2_AGENT_INI` wins). Optional: without it the fork generates a minimal ini (its game tests pass on it with one commercial game). `record_original_play.py play` needs a full one (it adds controller bindings to its pad section) | none | the capture ini under the references folder |
| `emulator.profile` | path | the game's emulator profile, JSON, schema `pcsx2-agent-profile/1` (env `PCSX2_AGENT_PROFILE` wins). **Authoritative for the game's addresses** (next table). Its `serial` and optional `crc` are compared with the running game at every launch (a mismatch closes the session; `ForkSession(allow_profile_mismatch=True)` overrides); its optional `timing.probe_blocks` (`"split"` \| `"whole"`) pins the probe-block shape: leave it out in a new project | none | `config/pcsx2-agent-profile.json` |
| `emulator.keep_root` | path | the fork's keep root (env `PCSX2_AGENT_KEEP` wins; the drivers export the key under that name): where the emulator writes what it is asked for, `<keep_root>/<session id>/<instance>/`, never deleted by a tool. A durable folder outside any repository that must stay free of game data; on macOS not under `~/Documents` (refused) | none: the fork's default, `<scratch base>/keep` in the temp folder, which the system clears (`doctor.py` warns) | a made-up value, commented out |
| `emulator.blocks` | str | `"canonical"` or `"upstream"` (env `PS2_PCSX2_BLOCKS` wins): how the fork shapes compiled blocks. `"upstream"` (timing model 1) only for a project whose recordings were made that way | `"canonical"` | `"upstream"` (its first recordings predate canonical blocks) |
| `emulator.run_lock` | path | the run lock folder (mkdir + `owner.json`). The drivers export it as `PCSX2_AGENT_LOCK` so the fork's client and its command-line helpers use the same lock | `<build>/.pcsx2.lock` | `build/.pcsx2.lock` |
| `emulator.vsync_hz` | float | vsync rate for times and pacing | `59.94` | `59.94` |
| `emulator.state_prefix` | str | PCSX2's state-file prefix "serial (disc CRC)" | the profile's `extra.state_prefix`, else `target.serial` | `SCUS-97112 (0AE679AF)` |
| `emulator.iso` | path | the image sessions boot | `paths.iso` | `Extermination-rebuilt.iso` |
| `emulator.elf` | path | boot ELF passed as `-elf` on a state load | `paths.boot_elf` | `config/SCUS_971.12` |
| `emulator.fork_states` | path | states the fork saved + `manifest.json` | `<references>/fork-states` | `build/startup-reference/fork-states` |
| `emulator.session_logs` | path | default `log_dir` of a session | `<build>/pcsx2_session` | `build/pcsx2_session` |
| `emulator.legacy_app` | path | the stock PCSX2 binary of the legacy backend | `<references>/PCSX2.app/Contents/MacOS/PCSX2` | same (retired) |
| `emulator.legacy_sstates` | path | its `portable-data/sstates` | `<references>/portable-data/sstates` | same |
| `paths.build` | path | build root | `build` | `build` |
| `paths.references` | path | original captures; the legacy backend's BIOS and ini copies | `<build>/startup-reference` | `build/startup-reference` |

### The game's addresses: the profile, with `[emulator]` as a fallback

The profile (`emulator.profile`; template
`../../templates/config/pcsx2-agent-profile.json`; format in the fork's
`agent/docs/PROFILES.md`) is read by `../common/ps2project.py` and is **authoritative**.
The older `[emulator]` keys are still read, only for a project that has no profile; a
key present in both places with a different value stops the tool with a message naming
both.

| What (`CFG` name) | Profile key | Old `[emulator]` key (fallback) | Example |
|---|---|---|---|
| main-loop top: the frame boundary, the fork's tick PC (`LOOP_TOP`). **Required** | `tick.pc` | `loop_top` | `0x001AAF28` |
| u32 the game adds 1 to per main-loop iteration (`FRAME_COUNTER`). **Required** | `memory.loop_counter` | `frame_counter` | `0x70003B64` |
| the game's own vsync count (`VSYNC_COUNTER`; snapshot info, phase) | `memory.vsync_counter` | `vsync_counter` | `0x00810E90` |
| the game's processed pad state (`PAD_BLOCK`; default recording span) | `memory.<pad.memory>` (default `memory.pad`) | `pad_block` | `0x00810E70` |
| frames from `pad_set` to that block (`PAD_LATENCY`; documentation) | `pad.latency_ticks` | `pad_latency` | `2` |
| byte that picks the drawing buffer, flips per iteration (`FRAME_INDEX`; phase) | `memory.frame_index` (the project's own name) | `frame_index` | `0x00810E80` |
| byte holding the GS field the game sampled (`FIELD`; phase) | `memory.field` (the project's own name) | `field` | `0x00810E88` |

The driver sets the tick PC itself (`set_tick_pc` with `LOOP_TOP`); it does not call
the client's `Profile.apply`, so the profile's `symbols` sets are not loaded by these
tools (load them through the fork's MCP server or `Profile.apply` when you want names).

### `[tool.record_original_play]`

| Key | Type | Meaning | Default | Example |
|---|---|---|---|---|
| `title_state` | path | state a first take starts from. **Required** for `play` without `--after/--beat`. | - | `build/startup-reference/fork-states/slot01_title/state.p2s` |
| `out` | path | the takes' folder (recordings: never deleted) | `<build>/human_play` | `build/human_play` |
| `spans` | list of `{name, addr, len[, src]}` | per-tick table columns (`rows.tbl`) | counter (+ pad block, `pad_len` bytes, default 32) | pad, pos, counter, area, bd8, spad, task0, yaw, rand, clock |
| `movie_spans` | list (same shape) | per-vsync table, for state that changes inside one tick | none | `{name="movie", addr=0x00821058, len=4}` |
| `compare_fields` | list of str | columns `first_difference()` compares | every span | `["pad", "pos"]` |
| `beat_glob` | str | glob (with `{name}`) of recorded route-beat end states, for `--beat` | none | `build/fork_refs/levels-recordings-*/s87/route_*/{name}_*/state.p2s` |
| `emrec` | bool | write `take.rec` (reference part: Extermination's EMREC row layout) | `false` | `true` |
| `emrec_dir` | path | folder of the port-side `emrec.py` | `../video/video_compare`, `../video`, `./video_compare` | - |

### `[tool.record_guided_run]`

| Key | Type | Meaning | Default | Example |
|---|---|---|---|---|
| `out` | path | the kept chain, `_tries/`, `chain.json`, `PAUSE` | `<build>/guided_play` | `build/guided_play` |
| `scout` | path | scouting / `show` scratch | `<build>/guided_scout` | `build/guided_scout` |
| `timeline_scratch` | path | backfill re-runs | `<build>/guided_timeline` | `build/guided_timeline` |
| `title_state` | path | where the first take starts | `record_original_play`'s | - |
| `plan` | str | label stored in a new `chain.json` | `""` | `docs/FULL_RUN_PLAN.md` |
| `forbidden` | list of paths | trees the guard refuses, besides the human takes' folder | `[]` | the port checkouts' `build/takes` |
| `scout_sources` | list of paths | extra folders a scout may start from | `[<build>/fork_refs]` | `["build/fork_refs"]` |
| `segments_dir` | path | folder of `segments.py`, `threats.py`, `scouts.py`, `timeline.py` | `guided_run_reference/` | - |

### `[tool.load_wait_probe]`

| Key | Type | Meaning | Default | Example |
|---|---|---|---|---|
| `out` | path | probe outputs | `<build>/loadwait` | `build/s87/loadwait` |

### Environment variables

| Variable | Effect |
|---|---|
| `PS2PROJECT` | where `ps2project.toml` is (see `../common/ps2project.py`) |
| `PS2_PCSX2_BACKEND` | `fork` (default) or `legacy` |
| `PS2_PCSX2_FORK_LANE`, `PS2_PCSX2_FORK_LOCK_HELD` | a parallel lane: instance k (1..40) under a run lock an ancestor process holds |
| `PS2_PCSX2_FORK_RENDERER` | default renderer of `ForkSession` (13 software; captures keep 13) |
| `PS2_PCSX2_FORK_MTVU` | VU1 on its own thread: `0`/`1`/`ini` |
| `PS2_PCSX2_BLOCKS` | `canonical` (the default) or `upstream` (timing model 1: only to replay recordings made on upstream block shapes, before the fork's engine 0.4.0). Wins over `[emulator] blocks` |
| `PS2_PCSX2_STEP_TICKS` | `0` = the older step path (pad_set + run + PINE reads) |
| `PS2_PCSX2_PREFETCH`, `PS2_PCSX2_PREFETCH_GAP`, `PS2_PCSX2_READ_CHECK` | read prefetch tuning; `READ_CHECK=1` proves cache hits equal live reads |
| `PS2_PCSX2_FORK_REPO` | the fork's checkout (wins over `emulator.fork_repo`) |
| `PCSX2_AGENT_APP`, `PCSX2_AGENT_BIOS_DIR`, `PCSX2_AGENT_INI`, `PCSX2_AGENT_PROFILE`, `PCSX2_AGENT_KEEP` | the fork client's own variables; each wins over its `[emulator]` key (`fork_app`, `bios_dir`, `ini`, `profile`, `keep_root`) |
| `PCSX2_AGENT_MIN_FREE_GB` | the fork client's free-disk floor for captures on this machine, in GiB (the engine's default is 2); read by the client, not by these tools |
| `PCSX2_AGENT_OWNER_LABEL` | the label written in owner records |
| `PCSX2_AGENT_LOCK` | **set by the drivers**, to `emulator.run_lock`, before the client is imported (a different value already in the environment is replaced, with a warning): one project, one lock |
| `GUIDED_SHIFT`, `GUIDED_REPLAY_RENDERER`, `GUIDED_VISIBLE_RENDERER`, `GUIDED_HIDDEN_RENDERER`, `GUIDED_REPLAY_EVENTS` | `record_guided_run.py` knobs (timeline offset, renderers, events table on replays) |

The `PS2_PCSX2_*` names are this library's driver switches. They replace the origin's
`EXTERMINATION_*` names (`EXTERMINATION_PCSX2` -> `PS2_PCSX2_BACKEND`, otherwise the
same suffix); the old names are still read as aliases so a parent process written
against them keeps working. The `PCSX2_AGENT_*` names are the fork client's and have no
aliases: the fork's earlier `PCSX2_FORK_*` names are no longer read by anything.

Scratch and keep root: `ForkSession` uses `<temp dir>/pcsx2-agent-session` as its
scratch base (a `pcsx2-agent*` name, so the fork's session list finds it; it does not
read `PCSX2_AGENT_SCRATCH`) and deletes nothing on close: the launcher removes the
disposable scratch when the instance shuts down. What the emulator wrote is under
`ForkSession.root`, in the keep root. The recorders move a take's files from there into
the take's folder before the session ends; after a crash they are still under
`<keep root>/<session id>/`, and no library tool collects them. Clean leftovers with the
fork's `python3 -m pcsx2dbg.sessions clean` (`--dry-run` first).

How each file follows the 0.8.0 client:

| File | What changed |
|---|---|
| `record_original_play.py` | `open_session()` (run lock + keep root), `instance_root()` (`Instance.root`), `collect()` moves finished files into the take; `input.log.ports` is kept and every used pad slot is replayed (`pad_tracks()`, `timeline_args()`); `start.json` records `timing`, `verify.json` records `timing` and `take_timing`, and a replay launches under the take's model (`replay_config_for()`); the card lives in the tool's own temp folder (`card_folder()`, `drop_card()`); in the play loop busy means "keep waiting" and gone ends the take |
| `record_guided_run.py` | `GuidedSession(..., probe_blocks=)` uses the driver's `root` / `keep_base`; `start.json` records `timing`; `replay`, `replay_events` and `show` launch under the take's model (`show` relaunches when it changes); tries and verify record `transport_kind` (busy or gone); a try whose emulator is gone returns at once |
| `guided_take_probe.py` | replays under the take's timing model; outputs are moved out of the write root |
| `route_capture.py`, `load_wait_probe.py` | a start that finds the emulator gone is retried with a new launch; busy is not retried |
| `fork_states.py` | header only (it goes through `ForkSession`) |

The recorders keep their own measured replay offset and select the timing model at
launch, instead of calling the client's `replay()`. The fork now documents its rule
(record k is the pad applied at the (k+1)-th vsync start after the log began; a replay
from the same paused start adds nothing), with host controller input as the case it
never tested: `../../knowledge/emulator/determinism_and_replay.md` section 4. Which
holds for a person's take on the current engine still needs one emulator run.

A take's exactness check compares the end region hashes and the EE cycle. The hashes
alone would not do (the cycle counters are in no hashed region); a recorder written new
should store and compare the IOP cycle too.

## Tests

- `test_pcsx2_session_fork.py` (unit part): **run** in this library with no config and
  no emulator, 23/23 pass, with and without the fork's client on the path (re-run after
  the configuration-fingerprint helpers were added for the 0.10.0 client; five of the
  checks are theirs). The origin's copy had gone stale against the
  driver (fixed in the copy, see its header). `--live` was **not** run.
- After the adaptation to the 0.8.0 client (2026-12-05), without an emulator: with the
  fork's real client on the path the guarded client subclassed its `Client`, the
  client's `EmulatorBusy` / `EmulatorGone` mapped to the two library errors,
  `LaunchConfig(**fork_launch_defaults())` accepted `split_probe_blocks`, `Session` took
  `keep_base`, an engine 0.3.0 was refused, the profile check matched, raised on another
  game and honoured the override, and the fork's `Profile` accepted the template
  profile. Synthetic one-port and every-slot input logs went through the fork's reader
  into the recorders' timeline helpers. **No launch, no request to a DebugServer;
  `replay_input_log` was not run.**
- After the adaptation to the general fork's client (2026-12-05), without an emulator:
  against a freshly scaffolded project whose `[emulator]` names the fork's checkout, a
  profile and a BIOS folder, the driver resolved every address from the profile,
  exported the lock, BIOS folder and profile, the client's import-time defaults then
  equalled the project's, the fork's own `Profile.load` accepted the template profile,
  `LaunchConfig` objects built from `fork_launch_defaults()` (driver, both recorders,
  the video capture), the guarded client class subclassed the client, and a value that
  differed between the profile and `[emulator]` stopped the tool. **No launch, no
  request to a DebugServer.**
- `ps2_card.py`: self-checked with made-up data (empty image size; write a directory
  with two files, `listing()` and `read_file()` read it back). No real card was read.
- Config resolution (`CFG`, `record_original_play.spans()`, `record_guided_run`'s paths
  and guard) was exercised against a scratch copy of the example config. No tool's
  `main` was run and no emulator was started.
- Every file passes `python3 -m py_compile`; `pcsx2_session`, `parse_pcsx2_state`,
  `ps2_card`, `record_original_play`, `record_guided_run`, `guided_take_probe`,
  `fork_states` and the test import with no `ps2project.toml` reachable.
  `load_wait_probe` needs `route_capture.py` at import (it subclasses `RouteSession`).
- Integration of the three copied sets (this folder, `route_capture.py`,
  `guided_run_reference/`): with `PS2PROJECT` pointing at a scratch copy of
  `../../examples/extermination.ps2project.toml`, all 14 modules import together, and
  `record_guided_run.py selftest` passes (path guard, every kept segment has a `src`).
  Import only: nothing was stepped, and **no tool has run against an emulator from
  this library's copies**. `route_capture.py` (and so `segments`, `scouts`, `threats`,
  `load_wait_probe`) needs a reachable `ps2project.toml` at import.

## Requirements

- The debugging fork (a separate tool: emulator GPL-3, its `agent/` folder MIT; see
  `../../knowledge/emulator/debug_fork.md`) built as an app, and its `pcsx2dbg` Python
  package (used from the checkout; `pip install -e agent/python` there also works). The
  user's own BIOS dump in a folder outside the repository.
- Platform: macOS only as written. The fork's launcher now has Linux and Windows code
  paths (unverified), so the hidden launch and the ISO clone are no longer ours to
  port; still macOS-only here are the wait for other emulator processes (it matches the
  app-bundle path), the legacy backend, the recorders' show-the-window step (System
  Events), PINE over a Unix socket, and Metal renderer 17 for visible takes
  (`../../PLATFORMS.md`).
- Python 3.11+ (`tomllib`), `zstandard` (state extraction), `numpy` (only the EMREC
  part of the recorders and the fork's table reader).

## Knowledge docs

`../../knowledge/emulator/debug_fork.md`, `session_safety.md`, `capture_recipes.md`,
`determinism_and_replay.md`, `exactness.md`, `ai_guided_play.md`, `human_takes.md`,
`video_compare.md`.

## Sources

Decomp repo @ 61be81f3: `tools/pcsx2_session.py`, `tools/test_pcsx2_session_fork.py`,
`tools/fork_states.py`, `tools/ps2_card.py`, `tools/parse_pcsx2_state.py`,
`tools/record_original_play.py`, `tools/record_guided_run.py`,
`tools/guided_take_probe.py`, `tools/load_wait_probe.py`; `docs/PCSX2_FORK.md`
(session ownership paragraphs). The general fork's docs at `86b653378` (fork
`agent/docs/SETUP.md`, fork `agent/docs/PROFILES.md`, fork `agent/docs/SAFETY.md`, fork
`agent/docs/API.md`, fork `agent/docs/DETERMINISM.md`, fork `agent/docs/FORMATS.md`,
fork `agent/docs/CHANGELOG.md`, fork `agent/docs/EXACTNESS.md`, fork
`agent/docs/RECIPES.md`) and, for call signatures only, its MIT client
`agent/python/pcsx2dbg` (not copied).
