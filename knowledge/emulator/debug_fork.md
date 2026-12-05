# The debugging emulator fork: what to build (or reuse) and why

Use this when you start a PS2 decomp/port and need the ORIGINAL game as a measuring
instrument: exact frame steps, per-tick tables, probes, pixel and audio ground truth,
replayable recordings. It lists what our PCSX2 fork added over stock PCSX2, why each
feature paid for itself, how a new game sets it up (environment and a per-game profile
file), and what to build first.

Related: [session_safety.md](session_safety.md) (how to run it without hurting anyone),
[capture_recipes.md](capture_recipes.md) (how to use each feature),
[determinism_and_replay.md](determinism_and_replay.md) (what is exact),
`../../tools/emulator/README.md` (our Python driver around it).

Claim kinds used below: **tool** = behaviour of PCSX2 or of the fork, **measured** = a
number from the source project's receipts (Apple M1 Pro, x86_64 build under Rosetta 2),
**convention** = a project rule. The fork is a separate repository; nothing of its
source is in this library (section 9).

Which fork this describes: the **general** fork (branch `agent-debug`: upstream PCSX2 plus
six commits), which holds no game and no machine settings. The source project built and
used an earlier, game-named copy of the same engine (branch `extermination-mcp`); the
measurements and the history in sections 8 and 10 come from that copy. Section 12 says
where the general fork is and what was tested on it.

## 1. What it is

- A fork of upstream PCSX2 with an in-emulator **DebugServer** (TCP on 127.0.0.1, one
  JSON object per line; the server calls itself `pcsx2-agentdebug` in `hello`) and an
  **AgentDebug engine** that runs inside the emulator, so one request can run the game
  to a condition and record on the way, with no network round trip per frame.
- Three ways in (**tool**, the fork's `agent/README.md`): an **MCP server** (stdio, Python
  standard library only, 59 tools, the docs as resources), a **Python package**
  (`pcsx2dbg`: launcher, client, session ownership, per-game profile, symbol lists,
  offline readers of the capture formats), or the socket protocol itself.
- Nothing about any game is built in, and no BIOS or game is included. A project
  supplies its own BIOS folder, its own disc image and a small per-game **profile**
  (section 5).
- **Licences** (as the fork marks them): the emulator, including the engine under its
  `pcsx2/DebugTools/`, is GPL-3.0-or-later like PCSX2. The `agent/` folder (Python
  client, MCP server, tests, docs, the file formats they describe) is MIT, except one
  build script that wraps an upstream script. The fork is never a dependency of the
  decomp or the port: it is used like a logic analyser, over its socket.

Layout of the checkout (**tool**; everything of ours is under `agent/`):

| Path in the fork | What |
|---|---|
| `AGENTS.md` (top section) | the entry point for an agent: rules, five-call quick start, doc table |
| `agent/README.md` | overview, quick start, what is where |
| `agent/docs/` | `SETUP`, `BUILD`, `PROFILES`, `AGENT_GUIDE`, `SAFETY`, `RECIPES`, `MCP_TOOLS`, `API`, `PROTOCOL_V1`, `DETERMINISM`, `FORMATS`, `PERFORMANCE`, `TROUBLESHOOTING`, `TESTS`, `IMPLEMENTATION`, `UPSTREAM_SYNC`, `CONTRIBUTING`, `LEGAL`, `ROADMAP`, `CHANGELOG` |
| `agent/python/pcsx2dbg/` | the Python client (`pip install -e agent/python`, or put the folder on `sys.path`) |
| `agent/mcp-server/pcsx2_agent_mcp.py` | the MCP server |
| `agent/tests/` | tests: two need nothing, three need a build and a BIOS, three need a game and its profile |
| `agent/profiles/example.json`, `agent/mcp.example.json` | a profile and an MCP registration with made-up values |
| `agent/scripts/` | the macOS dependency wrapper and the signing script |

Which doc a port-side agent may read: everything under `agent/` (docs and the MIT
client). `IMPLEMENTATION.md` and `UPSTREAM_SYNC.md` describe the emulator's inside and
are for fork work; the emulator's C++ is behind the firewall (section 9).

Why a fork instead of stock PCSX2 (**measured / tool**):

| Stock PCSX2 (2.6.3 + PINE + a v1 debug server) | The fork |
|---|---|
| One TCP round trip per frame; halts only at breakpoints; about 8.7 closed-loop game ticks per second | Runs to a condition in one request: about 200 closed-loop ticks/s on light scenes, 80 to 95 in gameplay with reads, about 280 free-running vsyncs/s (4.6x real time) |
| A save state per captured frame to get pixels | Displayed field read directly from GS memory; a frame store of every frame at about 66 KB/frame |
| Save states do not continue exactly like the session that saved them | States saved by the fork replay exactly, pad included |
| No audio recording a hidden session can start | Emulated-time SPU2 tap, sample-exact, with per-vsync marks |
| "Log without halting" memchecks did nothing | Logging memwatches with pc, ra, old and new value |
| Arming ~1,200 breakpoints for coverage: 6.7 frames/s and "breakpoint decay" | 1,200 inline count probes: same speed, identical hash log |

## 2. Features, and what each one bought

| Feature | What it does (tool behaviour) | Why it mattered |
|---|---|---|
| Protocol v1 kept byte-compatible | The old debug server's flat commands (`status`, `read_memory`, breakpoints, `pad_set` ...) answer with the same bytes | Every existing capture tool kept working on day one; migration was one adapter class (a v1 `resume` became an async "run one tick") |
| Protocol v2 | Full JSON, nested arguments, per-connection threads, binary blobs on request, replies `{"ok":true,...}` / `{"ok":false,"error":...}` | Batched and long-running commands; a long `run` blocks only its own connection |
| **Tick PC** (`set_tick_pc`) | Names one PC (the game's main-loop top) as "one tick per game frame"; `run {until:{ticks:N}}` stops there exactly | The whole project counts in game ticks, not vsyncs; a movie or a load can run thousands of vsyncs inside one tick |
| **Run to a predicate** (`run {until}`) | Until N vsyncs, N ticks, or the Nth hit of a PC, with `timeout_s`; reply carries `stop {reason, pc, vsync, tick, ee_cycle, iop_cycle, exact}` | Replaced polling loops; a stop reason other than the requested one is a host failure, never a game answer |
| **Batched step per tick** (`step_ticks`) | One request: refuse unless paused, set the pad hold, run N ticks, return the stop, memory reads and region hashes taken at the stop, and `pad.now` (what the controller holds) | Closed-loop play in one round trip; "paused" becomes a checked precondition so a pad can never land a vsync early or late; client overhead per tick 1.5 ms -> 0.14 ms |
| **Frame store** (`capture_start/stop`, format `pxfs/1`) | Every vsync: page hashes, dirty pages XOR+zstd, optional displayed field, optional state keyframes, recorded inputs. Stops cleanly at a byte cap or a free-disk floor | "Record everything, ask later": offline `read`, `diff`, `history` (every change of a value), `first_where`, `field_png` with no emulator running |
| **Rewind** (`restore_frame`) | Loads the nearest keyframe, replays recorded input, verifies every replayed frame by hash | Branch-and-compare without re-running from the start (about 0.2 s) |
| **Divergence finder** (`store diverge`) | Two stores -> first frame whose root hash or EE cycle differs, then regions, pages, up to 64 bytes; `align: vsync|tick` | Answers "did two runs diverge, where" in one call; the basis of every determinism claim |
| **Region hashes** (`hash_regions`) | XXH3 over named machine regions (EE RAM, scratchpad, VU data, IOP RAM ...) plus a root hash | "Machine identity" of a take's start and end; cheap exactness proof |
| **Watch tables** (`table_add`) | Named memory spans sampled into fixed-size rows inside the emulator; trigger = tick, vsync or a PC | Per-tick tables of game words with no per-tick round trip and no observer effect; numpy-mappable |
| **Count / log probes** (`probe_add kind: count|log`) | Compiled inline into the recompiled code; log records are 64 bytes (pc, ra, args, vsync, tick) | Function coverage and call traces **without observer effect** (1,200 armed: identical hash log, same speed). The original-side twin of a port census |
| **Stop probes** | A PC where a run stops; persistent | Deterministic mid-tick actions (movie skip, same-tick pad write). They change block shapes, so arm the same ones in runs you compare |
| **Logging memwatch** (`memwatch_add`) | Who reads/writes a range, without halting: pc, ra, old, new, vsync, tick. EE only, at most 16, slows the run while armed | "Who writes this variable" in one run. A change with no record was a DMA write |
| **Input timeline / input log / status** | Upload a whole pad sequence indexed by vsync or tick; log the pad applied at every vsync (with its source); report the pad the game reads now | Open-loop replays; recording a person's play; proving which pad the game actually saw |
| **Exact states** (`state_save/load` by path, `checkpoint_save/restore` in memory) | States carry extra state upstream drops (section 4); checkpoints cost about 60 ms each | Searching a timing-sensitive action from one point; chains of takes with one machine history |
| **Canonical block shapes** | A compiled block's extent depends only on its start PC, the code and the armed stop probes, never on the code cache's history | Restore-then-run equals the straight run, so a searched input sequence replays in the real take (before: a searched shot fired two ticks late and missed) |
| **Emulated-time SPU2 tap** (`audio_tap`) | WAV at exactly 48 kHz of emulated time plus a marks file with the sample index at every vsync; `analyze` gives per-vsync RMS, onsets, silence | The only way a hidden session records the original's sound; sound aligned to ticks |
| **Exact GS reads** (`gs_field`, `gs_vram`, `gs_dump`) | The displayed CRTC rectangle's pixels from GS local memory with the display registers; raw VRAM; GS dumps by frame range. Exact only with the software renderer | Pixel references; no save state per frame |
| **Memory-card re-seat** (`card_reseat`, `card_status`) | Pull and reinsert a card at an exact vsync; recorded in the input log; fork states carry each card's terminator and eject countdown | A chain of takes that starts from states could never save: the game kept seeing "same card" (see [determinism_and_replay.md](determinism_and_replay.md) section 8) |
| **Side-effect-free memory** (`mem_read/write/search/hash`) | Reads any space without running handlers; blobs for big reads | 32 MiB in about 50 ms; hardware register arrays readable when PINE refuses MMIO |
| **Symbols** | Load names from the project's own symbol lists (nocash `.sym`, CSV, `name = 0xADDR;` lists; conditional sets for code loaded at run time); resolve addresses; names accepted as addresses | Readable logs (`pc_symbol`) |
| **Launcher** | Hidden launch, fresh scratch data, lease, write root, per-instance ports, parallel instances, fixed RTC, owner records | See [session_safety.md](session_safety.md) |
| **Per-game profile** | One JSON file with the tick PC, named memory ranges, the pad and symbol sets; `reads: "profile"` and `spans: "profile"` use its names | Game knowledge in one file instead of in every tool (section 5) |
| **Presentation off** | Frames are not copied to the hidden window | Removes the display-rate speed cap |

## 3. The MCP bridge and its tools

The bridge holds the run lock while any instance it launched runs, shuts everything
down when its stdin closes, refuses slot-based saves, returns paths plus short summaries
(inline payloads capped at 8 KiB), and serves the docs as resources
(`pcsx2://docs/<topic>`, also `pcsx2_help {topic}`). **59 tools** at DebugServer 0.5.0
(**tool**: the fork's generated `agent/docs/MCP_TOOLS.md`, which its offline test checks
against the server; the source project's game-named copy had 58). All are prefixed
`pcsx2_`:

| Group | Tools |
|---|---|
| Instances, help, profile | `launch`, `attach`, `instances`, `use`, `shutdown`, `sessions`, `help`, `profile` |
| Run control | `run`, `step_ticks`, `run_wait`, `halt`, `state_info`, `tick`, `probe`, `jit_reset` |
| States, input, rewind | `state` (save/load by path, checkpoints), `input` (timeline, log, status), `card`, `restore_frame` |
| Recording, analysis | `capture`, `store` (info, frame, inputs, verify, read, diff, history, first_where, diverge, field_png), `hash_regions`, `table`, `memwatch`, `audio`, `gs`, `display`, `mem`, `symbols`, `raw` |
| v1 names kept | `status`, `read_memory`, `write_memory`, `read_string`, `read_registers`, `write_register`, `set_pc`, `evaluate`, `disassemble`, breakpoint and watchpoint tools, `pause`, `continue`, `step`, `step_over`, `get_threads`, `get_modules`, `get_backtrace`, `pad_set`, `pad_press`, `watch_change/list/clear` |

What a project passes (**tool**):

- `pcsx2_launch {iso | bios_only, statefile?, profile?, bios_dir?, ini?, app?, lock?,
  visible?, ...}`: every per-machine input can be given per launch; without the
  argument the bridge reads the matching `PCSX2_AGENT_*` variable (section 5).
- `pcsx2_profile {action: "load" | "show" | "apply" | "read" | "unload"}`: the per-game
  profile; `load` validates it and, on a running instance, sets the tick PC and loads
  its symbol sets.
- `pcsx2_symbols {action: "build", sources: [...]}` merges the project's own symbol
  lists into one file and loads it (lowest priority first).

Rules that came with the bridge (**convention**): a disassemble tool exists for live
debugging only and its output never goes into docs, comments or commits; big data never
comes back inline; every tool takes an `instance`.

In practice the long-running work (recorders, capture tools) used the Python client
directly; the MCP tools served interactive investigation by an agent.

## 4. What makes a state replay exactly (four upstream gaps the fork closed)

Stock PCSX2 save states do not continue like the session that saved them (**tool**,
each measured before its fix):

1. **SPU2 ADPCM decode cache** is not saved and is wiped on load: a voice mid-block
   plays zeros. Seen as different SPU2 and IOP RAM in the first frame after a load.
2. **Event scheduling is recomputed on load** (counter and vsync timing re-derived).
3. **Code caches**: a load clears them, so blocks are recompiled from different entry
   points than in the saving session (residual: IOP timer samples one cycle off after
   5 frames). First fix: clear the saving session's caches too. Final fix: canonical
   block shapes, which make any cache clear timing-neutral.
4. **The controller's input is not in a save state.** After a load the game reads the
   pad that was held before the load until the next vsync applies new input. Fork
   states carry the pad of every controller slot.

Later additions: the memory cards' terminator and eject countdown.

Consequences for any project: states from another emulator build are not exact oracles;
regenerate your states in the build you measure with, and record the build
(`hello.server_version`) with every capture.

## 5. Setting it up for a project: environment, and the per-game profile

The engine and the client know nothing about any game or machine (**tool**: the fork
ships one example profile with made-up values, and its tests skip without the user's
own inputs). A project supplies two things: per-machine settings through the
environment (or the matching launch argument), and one profile file for the game.

### 5.1 Environment (client side)

| Variable | Meaning | Default |
|---|---|---|
| `PCSX2_AGENT_BIOS_DIR` | folder with the user's own BIOS dump; only read, copied into scratch per launch | **none: required**, a launch without it is refused |
| `PCSX2_AGENT_APP` | the built emulator: a `.app` bundle (macOS) or the executable | the first usual build output found in the fork's checkout |
| `PCSX2_AGENT_INI` | a base `PCSX2.ini`, only read | a minimal generated ini (one settings-version line; every other key PCSX2's default) |
| `PCSX2_AGENT_PROFILE` | the per-game profile | none |
| `PCSX2_AGENT_LOCK` | the run lock (a directory) | `<temp dir>/pcsx2-agent.lock`: one per user and machine |
| `PCSX2_AGENT_SCRATCH` | scratch base: every instance's data, logs and outputs | `<temp dir>/pcsx2-agent` |
| `PCSX2_AGENT_SCRATCH_BASES` | more scratch bases for the session list to scan | none (every `<temp dir>/pcsx2-agent*` folder is scanned anyway) |
| `PCSX2_AGENT_OWNER_LABEL` | the name recorded as a session's owner | the script's name |
| `PCSX2_AGENT_PROTECTED` | more folders that must never be used as scratch | PCSX2's own data folders are always protected |
| `PCSX2_AGENT_ISO` | disc image for the fork's game tests | none |
| `PCSX2_AGENT_DISPLAY` | Linux: the X display of a virtual server for hidden runs | none (unverified path, [`../../PLATFORMS.md`](../../PLATFORMS.md)) |
| `PCSX2_AGENT_SIGN_IDENTITY` | macOS build: code-signing identity | ad-hoc |

The emulator-side names are set by the launcher per instance and are not a project's
concern: `PCSX2_MCP_PORT`, `PCSX2_AGENTDBG_ROOT`, `PCSX2_AGENTDBG_LEASE`,
`PCSX2_AGENTDBG_NOPRESENT`, `PCSX2_AGENTDBG_UPSTREAM_BLOCKS`, `PCSX2_NO_MCP`,
`PCSX2_SESSIONS_REGISTRY`.

Three things a project must get right (**tool** + **convention**):

- **One run lock for the whole project.** The client's default lock is per user, in the
  temp folder; tools with different lock paths do not exclude each other. Pick one path
  (`[emulator] run_lock` in `ps2project.toml`) and give it as `PCSX2_AGENT_LOCK` to
  *everything* that starts the fork: the MCP server's registration, every script. The
  library's drivers export it themselves (`tools/emulator/pcsx2_session.py`,
  `tools/video/videocfg.py`).
- **The client reads its defaults when it is imported.** Set the variables before the
  first `import pcsx2dbg`, or pass the values explicitly (`LaunchConfig(app=, bios_dir=,
  ini=)`, `Session(lock=)`). The library's drivers do both.
- **One base ini per project.** Settings that change emulation (EE/VU rounding and
  clamping, the VU1 thread, cycle rate) come from the base ini and are part of what
  "the same machine" means for exact replays. The generated minimal ini passed the
  fork's BIOS-only and MCP suites but **has not been run with a game** (fork `SETUP.md`);
  the path with the longer record is a full ini written by the built emulator's own
  first-run wizard on a throw-away data folder. Record which ini a capture used.

In a library project these live in `ps2project.toml`, table `[emulator]`: `fork_repo`,
`fork_python` (`<fork>/agent/python`), `fork_app`, `bios_dir`, `ini`, `profile`,
`run_lock` (template: `../../templates/config/ps2project.toml`; worked values:
`../../examples/extermination.ps2project.toml`).

### 5.2 The profile (schema `pcsx2-agent-profile/1`)

One JSON file the project writes and keeps in its own repository (it holds addresses
and names only). The fork documents it in `agent/docs/PROFILES.md`; a template with
placeholder addresses is `../../templates/config/pcsx2-agent-profile.json`.

| Key | Required | Meaning |
|---|---|---|
| `schema` | yes | exactly `"pcsx2-agent-profile/1"` |
| `tick {pc, cpu}` | **`pc` yes** | the game's main-loop top: executed once per pass and a branch target, so a stop there is exact. Defines "a tick". `cpu` is `ee` (default) or `iop` |
| `name`, `serial` | no | for humans. **The serial is not checked against the running disc** (section 7) |
| `memory {name: {addr, len, space, note}}` | no | named ranges; `space` is `ee`, `iop`, `spu2` or `gs`. Any names; four have a documented meaning: `loop_counter` (+1 per main-loop pass), `vsync_counter`, `pad` (the button word the game stores), `rng` |
| `pad {port, latency_ticks, memory}` | no | the controller port, how many ticks after a pad hold the game's own pad memory shows it (informational; measure it), and which `memory` entry holds the pad word |
| `symbols [{path, tag, base?, cpu?, when?}]` | no | symbol sets to load; `when {addr, value, size}` makes a set active only while a memory word holds a value (overlays, modules) |
| `extra {}` | no | the project's own keys; the fork's tools ignore them |

How it reaches the tools: `pcsx2_launch {profile}`, `pcsx2_profile {action: "load"}`,
`PCSX2_AGENT_PROFILE`, or in Python `pcsx2dbg.profile.Profile.load(path)` followed by
`prof.apply(client, inst.root)`. A BIOS-only launch skips it.

How the library's tools use it (**convention**): `[emulator] profile` names the file and
`tools/common/ps2project.py` reads it without the fork. The profile is authoritative for
the tick PC, the loop counter, the vsync counter, the pad block and its latency; the
project's own `memory.frame_index` and `memory.field` carry the two words pixel work
needs ([../ps2/display_and_fields.md](../ps2/display_and_fields.md)). The older
`[emulator] loop_top / frame_counter / pad_block / ...` keys are read only when a
project has no profile, and a value present in both places must agree.

### 5.3 Finding each value for a new game

The fork's `PROFILES.md` has the procedure with tool calls (it says of itself that the
sequences were written from the tool interfaces and one game's experience and were not
re-run for the release: adapt them). In short:

1. **Tick PC.** Launch with no profile, run to a steady state, pause at a vsync. The
   outermost frames of the backtrace are in the main loop; its closing backward branch
   jumps to the candidate. Arm inline count probes on a few candidates and run 600
   vsyncs: the right one has about one hit per displayed frame (thousands = an inner
   loop, a handful = outside). Then set it and run one tick at a time: every stop must
   be exact. Check it in every mode: a movie or loader with its own loop stops the ticks.
2. **Loop counter.** Dump EE RAM (and the scratchpad) at three consecutive ticks and
   keep the words that went up by one each time. The same over vsync steps finds the
   vsync counter.
3. **Pad word and latency.** Hold one button, step a tick at a time and search memory
   for its mask in both polarities; release and keep what returned to neutral. The
   latency is the number of steps until the word shows the button; measure it in
   gameplay and after a state load, not only in a menu
   ([capture_recipes.md](capture_recipes.md) section 3).
4. **RNG state.** No generic search: symbols, a logging memwatch on a suspect word, or a
   frame-store value history of words that change irregularly every tick.
5. **Symbols.** Any name/address list the project owns; one conditional set per
   run-time module.
6. **Verify**: load the profile, step with `reads: "profile"` (the loop counter must
   advance by 1 per tick), run a per-tick table, then the fork's game tests with it.

What the profile does not hold, and where it goes instead: the disc image and boot ELF
(`[emulator] iso / elf`), a named start state (the fork-states manifest: a cold boot
with a fixed RTC to the first stable point, saved by the fork), struct layouts and
"ignore" masks for comparisons (the project's tools, or `extra`).

## 6. Build notes (macOS on Apple Silicon)

The fork's `agent/docs/BUILD.md` is the procedure for a fresh machine (prerequisites,
clone, dependencies, the configure line, signing, a platform table that lists only what
somebody built and ran). What follows is what cost us time, with the current names.

- **x86_64 only, under Rosetta 2** (**tool**): upstream has no arm64 EE/IOP/VU
  recompilers and its interpreters check breakpoints only in debug builds; the fork's
  probes, ticks and memwatches live in the x86 recompilers. An arm64 build would lose
  them. Apple keeps Rosetta 2 fully through macOS 27; plan for its end (an interpreter
  with hooks, or hooks in an arm64 JIT). ARM forks of PCSX2 were evaluated and rejected
  for this use (no breakpoint support in their JIT; float/VU/software-GS differences).
- Everything builds natively on the arm64 host, cross-compiling x86_64 objects.
  Dependencies through upstream's own CI script, wrapped by the fork's
  `agent/scripts/build_deps_macos_x64.sh`: about 21 min, 166 MiB of source downloads
  (**measured**, source project). The emulator: about 3.5 min for a clean build with 4
  jobs (fork `BUILD.md`, the release tree); the source project measured 2.2 min clean
  and about 50 s after a server change. Build output: `build-x64/pcsx2-qt/PCSX2.app`,
  which the launcher finds by itself; anywhere else, set `PCSX2_AGENT_APP`.
- **Metal Toolchain pitfall**: recent Xcode ships the Metal shader compiler as a
  separate download (`xcodebuild -downloadComponent MetalToolchain`, about 840 MB).
  Without it every `.metal` file fails ("missing Metal Toolchain"). An Xcode update can
  uninstall it; check with `xcodebuild -showComponent MetalToolchain`. The fork has a
  configure switch to skip Metal shaders (`-DPCSX2_AGENT_SKIP_METAL_SHADERS=ON`:
  presentation then goes through Vulkan/MoltenVK, the Metal renderer cannot start); the
  software renderer's output does not depend on the presentation device.
- **Dependency script pitfalls**: a broken tool earlier in `PATH` failed a dependency's
  fetch step (use a clean PATH); a newer Xcode refused an old deployment target that
  one dependency sets in its own project (override on that dependency's command line
  only). Each cost a failed 4-minute attempt. The fork's wrapper script now applies
  both workarounds and prints its diff against upstream's script.
- **After an Xcode update** every precompiled-header user can fail ("PCH file built
  from a different branch"): delete the `.pch` files under the build folder and build
  again (fork `BUILD.md`).
- **Signing**: the build signs the bundle ad hoc unless `PCSX2_AGENT_SIGN_IDENTITY`
  names a certificate. An ad-hoc app gets a new identity on every rebuild, so macOS asks
  again before it may open files under `~/Documents`, and a hidden app blocks on that
  prompt. Fixes: keep scratch and inputs outside `~/Documents` (the launcher refuses
  scratch there and clones a disc image, state file or ELF that lives there), and sign
  with one stable self-signed local identity so one permission grant survives rebuilds.
  Never re-sign or relink while an emulator from that bundle runs. Source-project
  observation: the deploy step could leave the app unsigned when the repository sat in a
  cloud-synced folder (extended attributes were re-added within seconds).
- **Unknown command-line flags make the Qt host show a modal error box** (a hidden app
  then hangs). Instance options travel as environment variables: an older binary
  ignores an unknown variable.
- The app's version string is fixed at configure time; identify a build by the
  server's own version reply (`hello.server_version`, and `hello.server` =
  `pcsx2-agentdebug`).
- A registered bridge loads its tools in *new* agent sessions only.
- **Linux and Windows**: the launcher has code paths for both and nobody has run them;
  the build there is upstream's, also unverified with this layer
  ([`../../PLATFORMS.md`](../../PLATFORMS.md)).

## 7. Known limits (tool behaviour; the fork's `ROADMAP.md` and `TROUBLESHOOTING.md`)

- Halts are exact only at block starts; choose loop tops and function entries.
- Count/log probes never fire on a branch delay slot (the add command reports such PCs).
- Memwatches: EE only, at most 16, slow; DMA writes are not CPU accesses.
- Hardware renderers do not keep rendered pixels in GS memory.
- PINE on newer upstream refuses MMIO pages (hardware registers read as 0); use the
  side-effect-free memory read of the hardware-register region.
- The v1 `status.cycles` is the low 32 bits of the EE cycle counter (wraps about every
  14.56 s); use the 64-bit value.
- Ticks stop during movies and long loads that run inside one main-loop iteration: run
  through them by vsyncs.
- Presentation on caps speed at the display refresh rate.
- Save states load only in the PCSX2 version that saved them.
- Not built: pokes at a PC inside the one-request tick; event logs (CDVD, SIF, DMA,
  syscalls, interrupts); IOP memwatch; block coverage; pushed events; ring captures.

Four that a client must work around (details and the workarounds:
[session_safety.md](session_safety.md) sections 2, 5 and 9,
[capture_recipes.md](capture_recipes.md) section 17):

- **`sessions reap` and `sessions stop --rm-scratch` delete whole session scratch
  folders, captures included.** Move every recording worth keeping out of scratch
  before a session can be reaped.
- **Cleanly closed sessions leave their scratch folders behind**, each with a copy of
  the BIOS and disc-derived data, and no tool removes them.
- **`hello` reports no disc serial**, so a profile is not checked against the running
  game: a profile for another game applies without complaint.
- **The input log records one pad port only** (the timeline's, else port 0).

## 8. Performance (measured)

| Operation | Result |
|---|---|
| Free run, presentation off | about 279 vsyncs/s |
| `run {ticks:1}` + one read, light scene | about 197 ticks/s |
| `step_ticks` with pad + 3 reads, gameplay, loaded host | 83 ticks/s (emulation, about 12 ms/tick, dominates) |
| The source project's closed loop with its per-tick sampler | about 91 ticks/s hidden; about 26 visible with Metal and a window |
| Capture with contents and fields, no keyframes | 233 vsyncs/s (identical run) |
| 1,200 inline count probes | no measurable cost |
| Store size | about 4.8 KB per delta frame, 3.2 MB per keyframe, about 8 KB per field |
| `state_save` / `state_load` | about 150 / 76 ms |
| `checkpoint_save` / `restore` | about 60 to 67 ms |
| Shutdown | about 0.5 s |

Folding about 1,000 scattered word reads into the step request was *slower* than
separate reads (the server pays per read run); fold only the counter.

## 9. The firewall (convention, non-negotiable)

- The emulator is GPL-3 and stays a separate repository. Nothing from it (code,
  headers, file-format code) is copied into the decomp or the port.
- **An agent that reads emulator source never writes port code or decomp `src/` in the
  same task.** Port-side agents use the fork only through its behaviour: the MCP
  server, the socket, the `pcsx2dbg` client and the docs under `agent/` (that folder is
  MIT). The fork keeps its implementation doc apart from its behaviour docs for this
  reason; its own `LEGAL.md` gives the same advisory.
- A project's tools *call* the client; they do not copy it. (This library's drivers
  import `pcsx2dbg` from the fork's checkout.)
- Fork work runs as its own lane; requests to it are written as behaviour ("one request
  that sets the pad, runs N ticks and returns reads").
- Everything the emulator writes from the disc stays in scratch or ignored folders.
- Publishing the fork and anything said to upstream is the owner's act: agents never
  push it, and never open issues, pull requests or comments on upstream from it
  (upstream's own agent rules, kept in the fork's `AGENTS.md`, forbid automated posting).
- Emulator release notes and blog posts are **leads, not evidence**; read prose only,
  never the linked source diffs, from the port side.
- Measurements taken from a running game (memory values, timings, hashes) are facts
  about the game, not about the emulator's code.

See [../agents/legal_and_safety_rules.md](../agents/legal_and_safety_rules.md).

## 10. History lesson: stock PCSX2 2.6.3 + PINE, and why it was retired

What worked (enough to port a first level):

- **Frame boundary by breakpoint**: a persistent breakpoint at the main-loop top;
  one step = resume, poll status until paused, check the counter advanced by exactly 1.
- **PINE** for memory: batched 32-bit reads (one packet per tick), byte writes, save and
  load by slot. On macOS it is a Unix socket in `$TMPDIR`, not TCP: check which one a
  tool expects before deciding PINE is down.
- **Pixels from a save state**: save to a free slot, parse the GS section, de-swizzle
  the frame buffer with public tables. Needs the software renderer.
- **Same-tick pad**: stop at the main loop's return from its input step and write the
  processed pad block.
- Pokes for live testing: keep one doc of verified addresses (vitals, inventory,
  position, transition request) with gotchas: pause before multi-byte pokes; restore
  RAM regions only while paused at a neutral PC, never inside the chain under test.

Its limits (each one cost time):

- About 8.7 ticks/s; a full-level comparison pass took 44.7 min (about 6 min on the fork).
- PINE reads run unsynchronised with the EE: re-read the counter to reject torn samples.
  Saves and loads report no completion: poll for a size-stable file.
- A session that loads a state **runs free until the socket answers**, so each capture
  started 1 to 25 frames after its source state, differently every time. Tools pinned a
  counter value to compensate; those pins are meaningless anywhere else.
- States saved by hand (hotkey) sit **inside an iteration** (at the vsync wait), not at
  the loop top. A tool that treated them as loop-top states ran one game update ahead:
  invisible in 13 compared player fields, visible in the RNG state and every random
  effect. Cost: a full re-record of the reference chain.
- Host-timed actions (a START press to skip a movie) landed on different vsyncs per
  run, so the frame/field phase of everything after differed: re-running a reference
  set reproduced only 26 of ~1,170 frames, while fork runs were stable.
- Breakpoint churn pauses the VM and resets the recompilers on every add/remove; with
  ~1,200 armed the VM could stop while reporting "running". Tools needed kick/retry.
- No headless audio recording at all; the built-in capture needs a menu click and an
  FFmpeg of the emulator's own architecture.
- Hardware-register reads returned zeros through the debug path.

Why it was retired: speed, exactness and audio, as above; and the build could not be
kept in step with upstream without invalidating every state (the save-state version
changed four times in a year: 293 states became unloadable).

What the migration taught:

- **A new emulator build is a new reference.** Before any capture from it is used,
  re-record the conformance sets and compare; equal sets = drop-in, any difference = a
  change of the reference (record which build each number is relative to), never a port
  regression. In the source project the software renderers agreed on 906 conformance
  tests; one upstream change (half-pixel scissor culling) moved 5 to 6 pixels per field.
- **Most frame differences between builds were the game's frame/field phase**, set by
  host-timed inputs and load lengths, not the renderer. Pair captures by tick *and*
  field ([../ps2/display_and_fields.md](../ps2/display_and_fields.md)).
- Cache every fact tools read from old states (stored phase, save PC, compared spans,
  lead-in frames) in one JSON before retiring the old build, so no tool needs the old
  files again. Keep the old captured data; retire only the app.
- Regenerate named states by **matching game state, not counters** (counters differ
  between builds): score = differing bytes over named spans, RNG state and clocks
  included.
- Retiring anything that belongs to the user (their app, their save slots) is the
  user's decision and goes to the Trash, never `rm`.

## 11. What we would build first next time (in order)

1. **Launcher with safety rails**: hidden, scratch data, write root, lease, run lock
   with owner record, per-instance ports, fixed RTC. Everything else assumes it.
2. **Tick PC + run-to-predicate + `step_ticks`** with reads and hashes in the reply,
   and transport failures reported as a distinct stop reason.
3. **Exact states with the pad and card seat inside, and canonical block shapes** from
   the start, so no recording ever depends on a compatibility mode.
4. **Input log + input timeline + region hashes**: the verify-exact take (record,
   replay, compare machines) is the unit of every later recording.
5. **Watch tables and inline count/log probes** (per-tick tables, coverage, call logs).
6. **Displayed-field read and the emulated-time audio tap** (pixel and sound oracles).
7. **Frame store + divergence finder + rewind**.
8. **Card re-seat**, before the first take that must save.
9. **A game profile file** and a per-project `[emulator]` config, before the second tool
   (the general fork now has the profile, section 5; the source project wrote one only
   when the fork was generalized, after repeating addresses across its tools).
10. Event logs for disc/SIF/DMA traffic (never built; disc timing was measured the hard
    way, see [capture_recipes.md](capture_recipes.md) section 11).

Also decide early: which emulator build is *the* reference, and never upgrade it
mid-project without the re-record plan of section 10.

## 12. Where the fork lives, and getting it for a new project

*Project convention.* The fork is a separate program with its own repository. The
library and every game project use **one** published copy of it:

- The repository URL is recorded once, in the library's `sync_state.toml`
  (`[sources.fork] url`, with the branch that carries the debugging additions). Docs,
  briefs and templates say "the fork's repository" and mean that entry.
- **Status 2026-12-05: prepared locally, not published; the URL entry is empty.** The
  general fork is a local checkout (its location is in `sync_local.toml`) with no game
  and no personal data in it. Branches: `agent-debug` = upstream PCSX2 **v2.9.217** plus
  twelve commits (tip `b19e85225`); `base/v2.9.114` = the same layer on the earlier
  upstream base (tip `049384aa2`), kept for states made there; `master` = upstream. The
  owner publishes it; no agent pushes it. Decided by the owner: the name `pcsx2-agent`,
  commits under the configured identity, the licence split (emulator and engine GPL-3,
  `agent/` MIT). Still open: published as a GitHub fork of upstream or standalone, and
  what to do with upstream's CI workflows.
- A project gets it by cloning that URL next to its repositories and building it
  (section 6), then pointing `[emulator] fork_repo`, `fork_app` and `fork_python` in its
  `ps2project.toml` at the checkout and naming its `bios_dir`, `ini`, `profile` and
  `run_lock` (section 5). Nothing from the fork is copied into a project or into this
  library; projects drive it over its socket.
- Game-specific configuration belongs in the project's profile and `ps2project.toml`,
  never in the fork (its `CONTRIBUTING.md`: no game titles, serials, addresses or
  game-named files; no home paths or machine settings).
- The library follows the fork's **docs** as a sync source (`UPDATING.md`): new
  features are restated in sections 2 and 3 here and in
  [capture_recipes.md](capture_recipes.md). Its emulator source is never read for this.

What was tested on the general fork (2026-12-05, one machine: Apple Silicon, x86_64
build under Rosetta 2), on both bases:

| Check | On v2.9.114 (`049384aa2`) | On v2.9.217 (`b19e85225`) |
|---|---|---|
| Build from scratch with the documented commands | built; dependency prefix reused | built (1,055 steps, 4.3 min at 4 jobs); **dependencies rebuilt** with the fork's script (27 min at 4 jobs) |
| BIOS-only suite, on the generated minimal ini | 97/97 | 97/97, twice |
| MCP suite, same | 22/22 | 22/22, twice |
| Offline tests (no emulator) | 28/28 and 35/35 | 28/28 and 35/35 |
| A fresh clone installs and the MCP handshake lists the tools | 59 tools | 59 tools (documented virtualenv install run for real) |
| **Any game run** (the three game tests, the v1 smoke test) | **not done** after the generalization | **not done**: the determinism properties (canonical block shapes, exact replay) are unproved on this base, and upstream changed recompiler and VU code in between |
| Linux; Windows; a native arm64 host; identity signing | **not done** | **not done** |

**What the upstream update taught** (*tool behaviour*, 206 upstream commits):
- The rebase had **zero conflicts** and the tree still did not compile: upstream had
  replaced a register array the engine read. A conflict-free rebase proves nothing about
  hooks or API use; the fork's procedure now says so, and checks every hook in place.
- Upstream raised the **save-state version four times** (a pad-type enum value changed
  meaning; a field carved from a reserved tail; a field narrowed; an array replaced by
  one word). All four are mechanical and lose nothing, but the main state entry is one
  unstructured stream of raw structs, so any size change moves everything after it, and
  the version check refuses every older state. Old states load only with a build of
  `base/v2.9.114`. Cross-version loading (per-bump migrations with a lockstep proof, or
  regeneration by replay) is on the fork's roadmap, not built; the owner deferred it.
- Upstream also changed emulation code in that range, so even a converted state or a
  cold-boot input recording is not guaranteed to replay tick for tick on the new base.
- Upstream's dependency script changed too (newer Qt and SDL, a different MoltenVK
  build); a wrapper that patches upstream's script loses its edits silently when the
  patched lines are rewritten. Diff old base against new base for the script first.
- Keep the old build folder and a branch at the old base **before** updating; fetch tags
  separately (`git fetch origin --tags`).

The library's `sync_state.toml` records the fork commit it has absorbed; file headers
that say "the general fork's client 049384aa2" mean the client as it is on both
branches (the client did not change in the update). After the first push, record the
published commit with `tools/sync_sources.py mark fork`.

**Pin the fork commit a project records on** (**tool** + **convention**). A save state
loads only in a build of the PCSX2 version family that saved it (the fork's
`TROUBLESHOOTING.md`), and the fork follows upstream: a newer base can raise the
save-state version, and then every state and every recording that starts from one stops
loading. A project that already has states and takes stays on a build of the base that
made them (keep that build folder; do not let a rebuild replace it) until it has
re-recorded on the new one and compared (section 10). A new project records the fork
commit and `hello.server_version` with its first state and treats a fork update like
any other change of the reference.

The source project still ran on the fork's earlier, game-named checkout at this date;
moving its tools onto the general fork was on that project's roadmap. This library's
drivers were adapted to the general fork's client and have **not been run against an
emulator** since (`../../tools/emulator/README.md`).

**Before the fork is published.** The cleanup the earlier version of this table asked
for is done in the general fork; what is left is the owner's to decide:

| Item | State |
|---|---|
| Disc-derived or large binary files among the added files | none (the fork states it ships no BIOS, game, captures, states or real profiles) |
| Personal home-directory paths, machine settings, signing identities in tracked files | removed: per-machine values come from `PCSX2_AGENT_*` variables |
| One game's names, addresses and defaults | removed: folder `agent/`, branch `agent-debug`, server name `pcsx2-agentdebug`, game knowledge in a profile; no aliases for the old names |
| Licence notices | in place as marked: emulator and engine GPL-3.0-or-later, `agent/` MIT with SPDX headers, one wrapped upstream script GPL. **Owner: confirm the split** |
| Upstream-sync procedure | documented (`agent/docs/UPSTREAM_SYNC.md`) |
| **Repository name** | owner's decision |
| **GitHub fork of upstream, or a standalone repository** | owner's decision. The local copy is a partial clone of upstream, so pushing to a GitHub fork of upstream needs only the six commits; a standalone repository would need the full history fetched first |
| **Commit identity** (author name and e-mail on the six commits) | owner's decision; changing it rewrites the commits |
| **Copyright-holder line** in the MIT headers and licence text | owner's decision (the files currently name the fork's contributors collectively) |
| **Upstream's CI workflows** (they come along with the tree) | owner's decision: disable or keep on the published repository |

After publishing: put the URL in `sync_state.toml`, run
`python3 tools/sync_sources.py status` (an unavailable source then prints where to clone
it from), `mark` the published commit, and replace the status line above.

## 13. Lesson: keep game knowledge and personal paths out from the first commit

Generalizing the fork after the fact took one agent lane **under an hour of wall time
plus a build**. It was that cheap for one reason: the engine was already game-agnostic.
Only names, defaults, the client's assumptions and the docs had leaked one game and one
machine: a folder and a branch named after the game, a server name, a built-in BIOS
folder and ini, a default lock inside one project's build folder, a symbol builder that
read one repository's layout, a test profile for one serial, home paths in nine files.

The same leaks cost more on the consumer side: every tool that drove the fork (this
library's drivers, the source project's own) had to be adapted to new variable names,
a new client location and explicit BIOS, ini and lock arguments, and none of that
adaptation could be verified without an emulator run.

For the next tool, from the first commit (**convention**):

- game knowledge lives in a **profile file** the project owns, never in the tool;
- per-machine and personal paths come from **environment variables** with neutral
  names, never from defaults in the code;
- names (folders, branches, server strings, variable prefixes) describe the tool, not
  its first user;
- the tool's tests skip, with a message, when the user's inputs are missing.

## Sources

- `<decomp>/docs/PCSX2_FORK.md`, `docs/PCSX2_FORK_GS_DIFF.md` (summary), `docs/PCSX2_TESTING.md`,
  `docs/CAPTURES_AUDIO.md`, `docs/CAPTURES_C7.md`, `docs/PIPELINE_PERF.md` (sections 1 to 3, 8), `CLAUDE.md`
- fork (general fork, branch `agent-debug`; documentation only): `AGENTS.md` (the fork's own top section), `agent/README.md`, `agent/docs/SETUP.md`, `agent/docs/BUILD.md`, `agent/docs/PROFILES.md`, `agent/docs/SAFETY.md`, `agent/docs/TROUBLESHOOTING.md`, `agent/docs/ROADMAP.md`, `agent/docs/LEGAL.md`, `agent/docs/TESTS.md`, `agent/docs/CHANGELOG.md`, `agent/docs/CONTRIBUTING.md`, `agent/docs/MCP_TOOLS.md`, `agent/profiles/example.json`, `agent/mcp.example.json`
- fork, earlier game-named copy (documentation only): its entry and build docs and its agent guide, determinism, safety, recipes, roadmap and troubleshooting docs, for the measurements and history above. In the general fork they are `agent/docs/AGENT_GUIDE.md`, `agent/docs/DETERMINISM.md`, `agent/docs/RECIPES.md`, `agent/docs/PERFORMANCE.md`
- `<legacy bridge>/ADVANCED_DEBUG_DESIGN.md`, `README.md`, `TESTING.md` (documentation only; the earlier design)
- `<port>/docs/PCSX2_2_8_LEARNINGS.md`
- project memory: `pcsx2-fork-debug-tool`, `pcsx2-original-capture`
- the coordinator's brief for the generalization (2026-12-05): the test results in section 12 and the cost in section 13
