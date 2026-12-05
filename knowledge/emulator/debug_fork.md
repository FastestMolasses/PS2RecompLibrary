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

Which fork this describes: the **general** fork (branch `agent-debug`: upstream PCSX2
v2.9.217 plus the fork's commits), which holds no game and no machine settings, at
**version 0.8.0** (commit `23474dc19`, 2026-12-05). The source project built and used an
earlier, game-named copy of the same engine (branch `extermination-mcp`); the
measurements and the history in sections 8 and 10 come from that copy. Section 12 says
where the general fork is, what was tested on it and on which platforms. The fork is still
moving (profile discovery, a Windows build fix): its `agent/docs/CHANGELOG.md` is the map
of what changed since the version named here.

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
| `agent/tests/` | tests: six need nothing (CI runs them on Linux, macOS and Windows), three need a build and a BIOS, four "game" tests run on the fork's own test program (`agent/tests/testprog/`, section 12) or on your game and profile |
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
| **Frame store** (`capture_start/stop`, format `pxfs/1`) | Every vsync: page hashes, dirty pages XOR+zstd, optional displayed field, optional state keyframes, recorded inputs of every pad slot. Stops cleanly at a byte cap or a free-disk floor; a capture that names `max_frames` is estimated and refused up front if it does not fit (`dry_run: true` only reports; [session_safety.md](session_safety.md) section 9) | "Record everything, ask later": offline `read`, `diff`, `history` (every change of a value), `first_where`, `field_png` with no emulator running |
| **Rewind** (`restore_frame`) | Loads the nearest keyframe, replays recorded input, verifies every replayed frame by hash | Branch-and-compare without re-running from the start (about 0.2 s) |
| **Divergence finder** (`store diverge`) | Two stores -> first frame whose root hash or EE cycle differs, then regions, pages, up to 64 bytes; `align: vsync|tick` | Answers "did two runs diverge, where" in one call; the basis of every determinism claim |
| **Region hashes** (`hash_regions`) | XXH3 over named machine regions (EE RAM, scratchpad, VU data, IOP RAM ...) plus a root hash | "Machine identity" of a take's start and end; cheap exactness proof |
| **Watch tables** (`table_add`) | Named memory spans sampled into fixed-size rows inside the emulator; trigger = tick, vsync or a PC | Per-tick tables of game words with no per-tick round trip and no observer effect; numpy-mappable |
| **Count / log probes** (`probe_add kind: count|log`) | Compiled inline into the recompiled code; log records are 64 bytes (pc, ra, args, vsync, tick) | Function coverage and call traces **without observer effect** (1,200 armed: identical hash log, same speed). The original-side twin of a port census |
| **Stop probes** | A PC where a run stops; persistent. Since 0.8.0 ("whole probe blocks") a stop probe at a PC every path reaches by a branch changes no timing, armed or not, halting or not; at a PC a path runs through, that path's block ends there | Deterministic mid-tick actions (movie skip, same-tick pad write). Choose branch targets; elsewhere arm the same ones in runs you compare ([determinism_and_replay.md](determinism_and_replay.md) section 13) |
| **Timing model** (`hello.emulator.timing_model`, `probe_blocks`) | 1 = upstream blocks, 2 = canonical blocks with split probe blocks (engines 0.4.0 to 0.7.x), 3 = canonical with whole probe blocks (0.8.0). Selectable at launch, at run time (`jit_reset {probe_blocks}`) or per game in the profile; written into `run.json` and input-log headers and selected automatically by `restore_frame` and the client's `replay` | A recording replays exactly only under the model that made it; older recordings keep working without anyone remembering how they were made |
| **Logging memwatch** (`memwatch_add`) | Who reads/writes a range, without halting: pc, ra, old, new, vsync, tick. EE only, at most 16, slows the run while armed | "Who writes this variable" in one run. A change with no record was a DMA write |
| **Input timeline / input log / status** | Upload a whole pad sequence indexed by vsync or tick, one track per pad slot (`ports`); log the pad applied at every vsync (with its source); report the pad the game reads now. Since 0.6.0 a log is two files: the 32-byte one-port records (unchanged: logs made by older engines still replay) and a `.ports` sidecar with all eight pad slots. `pcsx2dbg.inputs.read_log` / `replay` read and replay both | Open-loop replays; recording a person's play, two controllers included; proving which pad the game actually saw |
| **Exact states** (`state_save/load` by path, `checkpoint_save/restore` in memory) | States carry extra state upstream drops (section 4); checkpoints cost about 60 ms each | Searching a timing-sensitive action from one point; chains of takes with one machine history |
| **Canonical block shapes** | A compiled block's extent depends only on its start PC, the code and the armed stop probes, never on the code cache's history | Restore-then-run equals the straight run, so a searched input sequence replays in the real take (before: a searched shot fired two ticks late and missed) |
| **Emulated-time SPU2 tap** (`audio_tap`) | WAV at exactly 48 kHz of emulated time plus a marks file with the sample index at every vsync; `analyze` gives per-vsync RMS, onsets, silence | The only way a hidden session records the original's sound; sound aligned to ticks |
| **Exact GS reads** (`gs_field`, `gs_vram`, `gs_dump`) | The displayed CRTC rectangle's pixels from GS local memory with the display registers; raw VRAM; GS dumps by frame range. Exact only with the software renderer | Pixel references; no save state per frame |
| **Memory-card re-seat** (`card_reseat`, `card_status`) | Pull and reinsert a card at an exact vsync; recorded in the input log; fork states carry each card's terminator and eject countdown | A chain of takes that starts from states could never save: the game kept seeing "same card" (see [determinism_and_replay.md](determinism_and_replay.md) section 8) |
| **Side-effect-free memory** (`mem_read/write/search/hash`) | Reads any space without running handlers; blobs for big reads | 32 MiB in about 50 ms; hardware register arrays readable when PINE refuses MMIO |
| **Symbols** | Load names from the project's own symbol lists (nocash `.sym`, CSV, `name = 0xADDR;` lists; conditional sets for code loaded at run time); resolve addresses; names accepted as addresses | Readable logs (`pc_symbol`) |
| **Launcher** | Hidden launch, fresh scratch data, lease, write root, per-instance ports, parallel instances, fixed RTC, owner records. Since 0.7.0 two trees: disposable scratch (removed at shutdown) and a **keep root** that no tool deletes; `sessions clean` removes leftovers safely. A launch refuses an engine the client cannot drive | See [session_safety.md](session_safety.md) |
| **Per-game profile** | One JSON file with the tick PC, named memory ranges, the pad and symbol sets; `reads: "profile"` and `spans: "profile"` use its names. Since 0.6.0 its `serial` / `crc` are **compared with the running game** and a profile for another game is refused | Game knowledge in one file instead of in every tool; a wrong profile can no longer apply silently (section 5) |
| **`hello` says what runs** (0.6.0) | `game` {kind, serial, crc, title ...}, the build's real save-state version, the PCSX2 version and upstream base, one version number shared by engine, client and MCP server | A client can tell before applying a profile or loading a state whether they belong to this program and build |
| **`state_info`** (0.7.0) | Reads a `.p2s` file's save-state version without an emulator and says whether a build loads it (`pcsx2dbg.states.state_info`, `pcsx2_state {action:"info"}`). The game's serial is not read | Ask before loading a state from elsewhere |
| **Busy or gone** (0.7.0) | A request without a reply raises `EmulatorBusy` (alive: how to wait or interrupt) or `EmulatorGone` (exit status, cause, last log lines); MCP returns `{error: "busy" \| "gone", next: [...]}`. The client closes a connection with an outstanding reply | A host condition is never read as the game's answer, and a late reply is never read as the next one ([session_safety.md](session_safety.md) section 11) |
| **Presentation off** | Frames are not copied to the hidden window | Removes the display-rate speed cap |

## 3. The MCP bridge and its tools

The bridge holds the run lock while any instance it launched runs, shuts everything
down when its stdin closes, refuses slot-based saves, returns paths plus short summaries
(inline payloads capped at 8 KiB), and serves the docs as resources
(`pcsx2://docs/<topic>`, also `pcsx2_help {topic}`). **59 tools** at version 0.8.0
(**tool**: the fork's generated `agent/docs/MCP_TOOLS.md`, which its offline test checks
against the server; each description says what the tool does, returns, needs and what
usually follows, and the served list is bounded at 33,000 characters because it sits in
every agent's context). All are prefixed `pcsx2_`:

| Group | Tools |
|---|---|
| Instances, help, profile | `launch`, `attach`, `instances`, `use`, `shutdown`, `sessions`, `help`, `profile` |
| Run control | `run`, `step_ticks`, `run_wait`, `halt`, `state_info`, `tick`, `probe`, `jit_reset` |
| States, input, rewind | `state` (save/load by path, checkpoints, `info` on a file), `input` (timeline, log, status, `log_info`, `replay`), `card`, `restore_frame` |
| Recording, analysis | `capture`, `store` (info, frame, inputs, verify, read, diff, history, first_where, diverge, field_png), `hash_regions`, `table`, `memwatch`, `audio`, `gs`, `display`, `mem`, `symbols`, `raw` |
| v1 names kept | `status`, `read_memory`, `write_memory`, `read_string`, `read_registers`, `write_register`, `set_pc`, `evaluate`, `disassemble`, breakpoint and watchpoint tools, `pause`, `continue`, `step`, `step_over`, `get_threads`, `get_modules`, `get_backtrace`, `pad_set`, `pad_press`, `watch_change/list/clear` |

What a project passes (**tool**):

- `pcsx2_launch {iso | bios_only, statefile?, profile?, bios_dir?, ini?, app?, lock?,
  scratch?, keep?, pads?, split_probe_blocks?, visible?, ...}`: every per-machine input
  can be given per launch; without the argument the bridge reads the matching
  `PCSX2_AGENT_*` variable (section 5). The reply names the instance's write root, its
  log, the running game (`game.serial`, `game.crc`) and `versions`.
- `pcsx2_profile {action: "load" | "show" | "apply" | "read" | "check" | "unload"}`: the
  per-game profile; `load` validates it, compares it with the running game and, on a
  running instance, sets the tick PC and loads its symbol sets; `check` only compares.
- `pcsx2_sessions {}` lists every session on the machine; `{reap: true}` and
  `{clean: true}` (each with `dry_run`) remove only what is disposable. No MCP tool
  deletes a recording or stops another agent's session.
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
| `PCSX2_AGENT_SCRATCH` | scratch base: every instance's **disposable** data folder (generated ini, BIOS copies), removed when the instance shuts down | `<temp dir>/pcsx2-agent` |
| `PCSX2_AGENT_KEEP` | **keep root** (0.7.0): what the emulator writes on request (captures, states, input logs, tables, pictures, audio) and its logs, under `<keep root>/<session id>/<instance>/`; never deleted by a tool. **Name a durable folder** (macOS: not under `~/Documents`; outside any repository that must stay free of game data) | `<scratch base>/keep`: in the temp folder, which the operating system clears by itself |
| `PCSX2_AGENT_RETAIN_SCRATCH` | `1`: keep each instance's data folder after shutdown (minus the BIOS copies), for debugging; `sessions clean` removes it later | off |
| `PCSX2_AGENT_MIN_FREE_GB` | this machine's free-disk floor for captures, in GiB: the client and the MCP bridge add it to a `capture_start` that names none | the engine's default, 2 (it was 20 before 0.7.0) |
| `PCSX2_AGENT_REPLY_SLACK_S` | MCP bridge: how long past a tool's `timeout_s` it waits before it reports the emulator as busy | 30 |
| `PCSX2_AGENT_SCRATCH_BASES` | more scratch bases for the session list to scan | none (every `<temp dir>/pcsx2-agent*` folder is scanned anyway) |
| `PCSX2_AGENT_OWNER_LABEL` | the name recorded as a session's owner | the script's name |
| `PCSX2_AGENT_PROTECTED` | more folders that must never be used as scratch or keep root and never deleted from | PCSX2's own data folders, the home folder and the file-system root are always protected |
| `PCSX2_AGENT_ISO` | disc image for the fork's game tests | none |
| `PCSX2_AGENT_DISPLAY` | Linux: the X display of a virtual server for hidden runs | none (unverified path, [`../../PLATFORMS.md`](../../PLATFORMS.md)) |
| `PCSX2_AGENT_SIGN_IDENTITY` | macOS build: code-signing identity | ad-hoc |

The emulator-side names are set by the launcher per instance and are not a project's
concern: `PCSX2_MCP_PORT`, `PCSX2_AGENTDBG_ROOT`, `PCSX2_AGENTDBG_LEASE`,
`PCSX2_AGENTDBG_NOPRESENT`, `PCSX2_AGENTDBG_UPSTREAM_BLOCKS`,
`PCSX2_AGENTDBG_SPLIT_PROBE_BLOCKS` (`1` = the 0.4.0 to 0.7.x timing, for replaying
recordings made by those versions; the launcher sets it from
`LaunchConfig.split_probe_blocks`), `PCSX2_NO_MCP`, `PCSX2_SESSIONS_REGISTRY`.

Four things a project must get right (**tool** + **convention**):

- **A durable keep root.** Everything worth keeping is written under the keep root from
  the start, and the default one sits in the temp folder (macOS clears it after about
  three days without access; many Linux systems at every boot). Set
  `[emulator] keep_root` in `ps2project.toml` (the library's drivers export it as
  `PCSX2_AGENT_KEEP`; give the same value to the MCP server's registration). Take an
  instance's write root from the client (`Instance.root`, the launch reply,
  `hello.instance.root`; in the library's driver `ForkSession.root`) and never build the
  path by hand: it moved in 0.7.0 from `<scratch>/<session>/<instance>/root` to
  `<keep root>/<session>/<instance>`.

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
  "the same machine" means for exact replays. The generated minimal ini passes the
  fork's BIOS-only and MCP suites and the game tests with one commercial game (fork
  `SETUP.md`); if a game misbehaves on it, use a full ini written by the built emulator's
  own first-run wizard on a throw-away data folder. Record which ini a capture used.

In a library project these live in `ps2project.toml`, table `[emulator]`: `fork_repo`,
`fork_python` (`<fork>/agent/python`), `fork_app`, `bios_dir`, `ini`, `profile`,
`keep_root`, `run_lock`, and `blocks` (leave it out: `"canonical"` is the default;
`"upstream"` only for recordings made on upstream block shapes) (template:
`../../templates/config/ps2project.toml`; worked values:
`../../examples/extermination.ps2project.toml`).

### 5.2 The profile (schema `pcsx2-agent-profile/1`)

One JSON file the project writes and keeps in its own repository (it holds addresses
and names only). The fork documents it in `agent/docs/PROFILES.md`; a template with
placeholder addresses is `../../templates/config/pcsx2-agent-profile.json`.

| Key | Required | Meaning |
|---|---|---|
| `schema` | yes | exactly `"pcsx2-agent-profile/1"` |
| `tick {pc, cpu}` | **`pc` yes** | the game's main-loop top: executed once per pass and a branch target (every path reaches it by a branch or jump), so arming it changes no timing and a stop there is exact. Defines "a tick". `cpu` is `ee` (default) or `iop` |
| `name` | no | free text for humans |
| `serial` | no, **set it** | the disc's serial as `hello.game.serial` reports it (the `pcsx2_launch` reply shows it); punctuation and case are ignored. Compared with the running disc before the profile is applied |
| `crc` | no | the disc's CRC as `hello.game.crc` reports it (a number or a `"0x..."` string). Set it when discs share a serial (revisions, patched images) or when an ELF is booted directly (then only the CRC is compared) |
| `timing {probe_blocks}` | no | `"split"` or `"whole"`. **Leave it out in a new project** (the engine's default, whole, has no observer effect at a branch target). Set `"split"` only when the project keeps recordings made by engines 0.4.0 to 0.7.x with the tick armed: applying the profile then selects that shape |
| `memory {name: {addr, len, space, note}}` | no | named ranges; `space` is `ee`, `iop`, `spu2` or `gs`. Any names; four have a documented meaning: `loop_counter` (+1 per main-loop pass), `vsync_counter`, `pad` (the button word the game stores), `rng` |
| `pad {port, latency_ticks, memory}` | no | the controller port, how many ticks after a pad hold the game's own pad memory shows it (informational; measure it), and which `memory` entry holds the pad word |
| `symbols [{path, tag, base?, cpu?, when?}]` | no | symbol sets to load; `when {addr, value, size}` makes a set active only while a memory word holds a value (overlays, modules) |
| `extra {}` | no | the project's own keys; the fork's tools ignore them |

How it reaches the tools: `pcsx2_launch {profile}`, `pcsx2_profile {action: "load"}`,
`PCSX2_AGENT_PROFILE`, or in Python `pcsx2dbg.profile.Profile.load(path)` followed by
`prof.apply(client, inst.root)`. A BIOS-only launch skips it.

**The profile is checked against the running game** (**tool**, 0.6.0). Equal serial (and
CRC, when given): applied. Another serial or CRC: an error, nothing is applied, and a
launch shuts its instance down again (`ProfileMismatch`). A profile that names neither,
a BIOS boot, and an engine older than 0.6.0 are "not checked", not errors. Override only
for another pressing of the same program whose addresses you know to be equal:
`allow_profile_mismatch: true` (Python `allow_mismatch=True`; the library's
`ForkSession(allow_profile_mismatch=True)`). To fill the two keys, launch the game
without a profile and copy `game.serial` and `game.crc` from the launch reply; they
identify the disc and are not game content.

How the library's tools use it (**convention**): `[emulator] profile` names the file and
`tools/common/ps2project.py` reads it without the fork. The profile is authoritative for
the tick PC, the loop counter, the vsync counter, the pad block and its latency; the
project's own `memory.frame_index` and `memory.field` carry the two words pixel work
needs ([../ps2/display_and_fields.md](../ps2/display_and_fields.md)). The older
`[emulator] loop_top / frame_counter / pad_block / ...` keys are read only when a
project has no profile, and a value present in both places must agree.

### 5.3 Finding each value for a new game

The fork's `PROFILES.md` has the procedure with tool calls, and a **worked example on
the fork's own test program** that anyone with a build and a BIOS can repeat (steps 1,
2, 4 and 6 were run end to end through the MCP server; the test program ignores the pad,
so step 3 is written from one commercial game and was not re-run). A helper that
automates these steps is being worked on in the fork; until a later sync says otherwise
they are manual. In short:

1. **Tick PC.** Launch with no profile, run to a steady state, pause at a vsync. The
   outermost frames of the backtrace are in the main loop; its closing backward branch
   jumps to the candidate. Arm inline count probes on a few candidates and run 600
   vsyncs: the right one has about one hit per displayed frame (thousands = an inner
   loop, a handful = outside). Then set it and run one tick at a time: every stop must
   be exact. Check it in every mode: a movie or loader with its own loop stops the ticks.
2. **Loop counter.** Dump EE RAM (and the scratchpad) at three consecutive ticks and
   keep the words that went up by one each time. The same over vsync steps finds the
   vsync counter. Words below the game's load address belong to the BIOS kernel (it has
   counters of its own and saves the interrupted program's registers): take the game's.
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
- **Linux and Windows**: nobody has *run* the emulator with this layer on either. CI
  builds the whole emulator with the engine on Linux (clang; the engine is also parsed
  by GCC) and passes the emulator-free tests on Linux, macOS and Windows; the Windows
  build job (MSVC through CMake, the only Windows build that compiles the engine) had no
  green run at 0.8.0. Section 12 has the table; [`../../PLATFORMS.md`](../../PLATFORMS.md).

## 7. Known limits (tool behaviour; the fork's `ROADMAP.md` and `TROUBLESHOOTING.md`)

- Halts are exact only at block starts, and a stop probe makes its PC one. At a branch
  target that costs nothing (0.8.0); at a PC a path runs through, that path's block ends
  there while the probe is armed. v1 breakpoints and memwatches are still compiled as
  upstream compiles them and split blocks while armed.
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
- Save states load only in a build with the same save-state version
  (`hello.emulator.save_version`; `state_info` reads a file's without loading it).
- The v1 pad hold (`pad_set`, `pad_press`, `step_ticks {pad}`) drives one pad slot at a
  time; two controllers in closed loop go through `input_timeline {ports}`. Analog button
  pressure is not recorded (a replay presses fully). The launcher's `pads` sets one or
  two controllers; multitap slots need ini overrides.
- Not built: pokes at a PC inside the one-request tick; event logs (CDVD, SIF, DMA,
  syscalls, interrupts); IOP memwatch; block coverage; pushed events; ring captures;
  loading states across PCSX2 versions; a profile-discovery helper (in progress).

Closed since the library first described the fork (**tool**; do not work around them any
more): cleaning commands no longer delete recordings and scratch no longer piles up
(0.7.0, [session_safety.md](session_safety.md) section 5); a profile is checked against
the running game (0.6.0, section 5.2); input logs record every pad slot (0.6.0); a short
capture no longer needs 20 GiB free (0.7.0); arming the tick PC no longer moves timing
(0.8.0); a log-only memwatch on kernel RAM no longer stops the run (0.8.0).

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

## 10. and 11. History, and what to build first next time

Moved to [fork_history_lessons.md](fork_history_lessons.md): how the first level was ported on
stock PCSX2 2.6.3 with PINE and why that was retired (its section 1), and the order in which
a debugging emulator's features should be built next time (its section 2).

## 12. Where the fork lives, and getting it for a new project

*Project convention.* The fork is a separate program with its own repository. The
library and every game project use **one** published copy of it:
<https://github.com/FastestMolasses/pcsx2-agent>, a GitHub fork of `PCSX2/pcsx2` with no
game and no personal data in it (the URL is recorded once, in the library's
`sync_state.toml`, `[sources.fork]`). Branches: `agent-debug` = the main line, upstream
PCSX2 **v2.9.217** plus the fork's commits; `base/v2.9.114` = the same layer on the
earlier upstream base, kept for states made there; `master` = an untouched mirror of
upstream (a plain clone may land there: it has no `agent/` folder). Only the owner
pushes to it. Licence split decided by the owner: emulator and engine GPL-3, `agent/` MIT.

**Short path for a new project** (each step's detail is in the fork's own docs, which
are the authority; nothing here needs its source):
1. Clone it next to the project's repositories and `git switch agent-debug`
   (`agent/docs/BUILD.md`, "Clone").
2. Build it (`BUILD.md`, "Prerequisites" through "Check the build"; section 6 here for
   what went wrong on the first machine). About half an hour of dependencies once.
3. **The user** puts their own BIOS dump in a folder outside every repository
   (`agent/docs/SETUP.md` section 1) and the game image where the project says.
4. Client, environment, MCP server: `SETUP.md` sections 3-6.
5. **Prove the install before any game is involved** (*tool*): with
   `PCSX2_AGENT_BIOS_DIR` set, run `agent/tests/test_offline.py`, then
   `test_bios.py --scratch <a new folder>`, then the game tests with no `--iso` and no
   profile: `test_game.py`, `test_step.py`, `test_restore.py`, `test_observer.py` (each
   with its own new `--scratch`). They build and run **the fork's test program**
   (below): one to three minutes each on the first machine, and a pass means tick
   stepping, exact save/load, replay and probes without observer effect work on this
   machine and build.
6. Fill `[emulator]` in the project's `ps2project.toml` (keep root and run lock
   included) and measure the profile (section 5; `agent/docs/PROFILES.md`). Copy
   `game.serial` and `game.crc` from the first launch reply into it.
7. Run the same four game tests with your own disc, profile and a state
   (`PCSX2_AGENT_ISO`, `PCSX2_AGENT_PROFILE`, `--state`): a commercial game exercises
   what the test program cannot.
8. Record the fork commit and `hello.server_version` with the first state ("Pin the
   fork commit" below).
`python3 tools/doctor.py --project <repo>` (library root) reports which of these are done.

**The test program** (*tool*, fork `agent/docs/TESTS.md`): `agent/tests/testprog/build.py`
writes a tiny PS2 ELF, its profile and its symbols from the fork's own code (no SDK, no
compiler, no game data). A BIOS is still required; a disc is not. It has a main loop
whose top is only reached by a jump, a loop counter, a vsync counter driven by an
interrupt handler, a random generator, a checksum that samples an EE timer (so emulated
timing shows in RAM) and a changing picture. **What it does not prove:** it never reads
the pad (pad latency and "input reaches the game on the expected tick" need a real
game), and it has no sound, no disc access, no IOP work of its own, no VU or FPU code
and only about ten compiled blocks.

**One version number** (*tool*, fork `agent/docs/API.md` "Versions"): the engine
(`hello.server_version`), the Python package (`pcsx2dbg.__version__`) and the MCP server
share one MAJOR.MINOR.PATCH, written in one file that the emulator build reads too.
Same MAJOR.MINOR = the tested pair. A newer engine with the same MAJOR works (the
engine only adds). An older engine works reduced, down to 0.5. Anything else is refused
at launch and at attach unless `allow_incompatible_engine` is given: rebuild the
emulator from the tree the client comes from. State files follow
`hello.emulator.save_version`, not this number.

What is proven at 0.8.0 (*measured*, fork `agent/docs/TESTS.md`; one machine: Apple
Silicon, x86_64 build under Rosetta 2, base v2.9.217, generated minimal ini):

| Check | Result |
|---|---|
| Emulator-free tests (`test_offline`, `test_sessions`, `test_cleanup`, `test_client`, the MCP handshake, the docs' links) | pass (74/74, 35/35, 66/66, 40/40) |
| BIOS suite, MCP suite, v1 smoke | 144/144, 31/31, 70/70 |
| The four game tests on the test program | 43/43, 8/8, 11/11, 27/27 |
| The four game tests with one commercial game (1,200 inline probes; a gameplay state) | 41/41, 8/8, 11/11, 25/25: tick stepping, exact save/load, replay and probes without observer effect hold on this base |
| Recordings made by 0.7.0 with the tick armed (300-tick hash logs) | replay to identical cycle counts and hashes on 0.8.0 **with split probe blocks** (test program and one game; checked by hand, not a repository test) |
| Logs, states and frame stores recorded by 0.5.0 | replay on 0.6.0 to the recorded end hash and cycle counts (BIOS and one game) |

Limits of that evidence: one game, one machine, the software renderer, MTVU off. Run
the game tests with your own game before relying on exact replay.

Platforms and CI (*tool*; GitHub Actions on the fork; **no emulator is ever started in
CI and no BIOS or game is used there**):

| | Status at 0.8.0 |
|---|---|
| macOS on Apple Silicon (x86_64 under Rosetta 2) | built and run by hand: everything above |
| Emulator-free tests | green in CI on Linux, macOS and Windows, Python 3.10 and 3.15 |
| Linux x86_64 build | green in CI (clang 17; the engine is also parsed by GCC 12). **Never run**: the hidden launch needs a virtual display (`PCSX2_AGENT_DISPLAY`) |
| Windows x86_64 build | **no green run yet** (MSVC through CMake; the Visual Studio projects do not list the engine's sources). **Never run** |
| Intel Mac; a native arm64 host | never built or run; no arm64 recompilers exist upstream |

Still open in the fork (its `ROADMAP.md`): running the emulator on Linux, Windows and
Intel hosts; an engine path without the x86-64 recompilers; loading states across PCSX2
versions; a test program that reads the pad; a profile-discovery helper (in progress).

**What an upstream update taught** (*tool behaviour*; v2.9.114 to v2.9.217, 206 commits):
- The rebase had **zero conflicts** and the tree still did not compile: upstream had
  replaced a register array the engine read. A conflict-free rebase proves nothing about
  hooks or API use; check every hook in place.
- Upstream raised the **save-state version four times**; the version check refuses every
  older state, so old states load only in a build of `base/v2.9.114`. Emulation code
  changed too, so even a converted state or a cold-boot input recording is not
  guaranteed to replay tick for tick on the new base.
- A wrapper that patches upstream's dependency script loses its edits silently when the
  patched lines are rewritten: diff old base against new base for the script first.
- Keep the old build folder and a branch at the old base **before** updating.

**Pin the fork commit a project records on** (**tool** + **convention**). A state loads
only in a build with the save-state version that saved it, and the fork follows
upstream: a newer base can raise it, and then every state and every recording that
starts from one stops loading. Within one base, a fork version can change the timing
model (0.8.0 did); the engine keeps the older model and recordings name theirs, but a
script of your own carries no metadata ([determinism_and_replay.md](determinism_and_replay.md)
section 13). So: a project with states and takes stays on the base that made them until
it has re-recorded and compared ([fork_history_lessons.md](fork_history_lessons.md) section 1), and records the fork commit,
`hello.server_version` and the timing model with every state and take. Treat a fork
update like any other change of the reference.

The library absorbed the fork's docs at `23474dc19` (version 0.8.0; `sync_state.toml`);
a later sync follows the fork's ongoing work. The library's drivers were adapted to
that client and have **not been run against an emulator** (`../../tools/emulator/README.md`).
The source project still ran on the fork's earlier, game-named checkout; its states load
only in a `base/v2.9.114` build.

## 13. Lesson: keep game knowledge and personal paths out from the first commit

Moved to [fork_history_lessons.md](fork_history_lessons.md) section 3.

## Sources

- `<decomp>/docs/PCSX2_FORK.md`, `docs/PCSX2_FORK_GS_DIFF.md` (summary), `docs/PCSX2_TESTING.md`,
  `docs/CAPTURES_AUDIO.md`, `docs/CAPTURES_C7.md`, `docs/PIPELINE_PERF.md` (sections 1 to 3, 8), `CLAUDE.md`
- fork (general fork, branch `agent-debug`, at `23474dc19`, version 0.8.0; documentation only): fork `AGENTS.md` (the fork's own top section), fork `README.md`, fork `agent/README.md`, fork `agent/docs/SETUP.md`, fork `agent/docs/BUILD.md`, fork `agent/docs/PROFILES.md`, fork `agent/docs/SAFETY.md`, fork `agent/docs/API.md` (versions, busy or gone, the capture disk budget), fork `agent/docs/DETERMINISM.md`, fork `agent/docs/FORMATS.md`, fork `agent/docs/TROUBLESHOOTING.md`, fork `agent/docs/ROADMAP.md`, fork `agent/docs/LEGAL.md`, fork `agent/docs/TESTS.md`, fork `agent/docs/CHANGELOG.md`, fork `agent/docs/CONTRIBUTING.md`, fork `agent/docs/MCP_TOOLS.md`, fork `agent/profiles/example.json`, fork `agent/mcp.example.json`
- fork, earlier game-named copy (documentation only): its entry and build docs and its agent guide, determinism, safety, recipes, roadmap and troubleshooting docs, for the measurements and history above. In the general fork they are `agent/docs/AGENT_GUIDE.md`, `agent/docs/DETERMINISM.md`, `agent/docs/RECIPES.md`, `agent/docs/PERFORMANCE.md`
- `<legacy bridge>/ADVANCED_DEBUG_DESIGN.md`, `README.md`, `TESTING.md` (documentation only; the earlier design)
- `<port>/docs/PCSX2_2_8_LEARNINGS.md`
- project memory: `pcsx2-fork-debug-tool`, `pcsx2-original-capture`
