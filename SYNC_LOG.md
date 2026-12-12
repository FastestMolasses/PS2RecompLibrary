# Sync log

One entry per transfer from a source project into the library, newest first.
Procedure: [UPDATING.md](UPDATING.md). State: `sync_state.toml`.

## 2026-12-12 — the finish-line comparison lanes, exact sound, SIMD/GPU performance, the macOS app

- **Ranges:** decomp `544da74c..9877818c` (78 commits, 115 inbox lines), port `bf0e9d25..61ae64aa`
  (382 commits), fork `a05039b29` (nothing new).
- **Transferred, knowledge:** `spu2_audio.md` (new 7b: ADPCM prediction rounds, Gaussian window,
  envelope step order and rate counter, reverb rounding / EVOL / all-pass saturation, movie PCM
  and exchange ownership, stream-start staleness, oracles; section 7 marked superseded; 0, 2,
  15, 16 corrected), `gs_exact.md` (11b binary32 setup, Z, STQ affine, probe design; 12b exact
  SIMD span loops), `gs_conformance_method.md` (9b), `gs_on_gpu.md` (11: live path, measured
  energy), `performance.md` (7b round 2: re-baseline, mapped packs, tail on workers, worker count
  by host class, energy proxy, texture-level dedup, `open()` log needs a rendered run; section 8
  SIMD/GPU decisions updated), `iop_and_disc_streams.md` (7b drive head latency),
  `determinism_and_replay.md` (16 comparison alignment, rand locator, constructed states, fork
  exactness), `fidelity_method.md` (3b translation defect classes), `tests_and_sweeps.md` (8b),
  `disc_only_assets.md` (7b native exporters proven against the Python oracle),
  `platforms.md` (7b macOS app), `memory_card_and_saves.md` (11b), `capture_recipes.md` (20),
  `pitfalls.md` (11).
- **Transferred, runtime/tools:** every section-1 row refreshed to the new HEADs (audio core
  stage restored in `runtime/core/spu2` and `tools/audio/spu2_stage_bridge.c`; rasterizer
  binary32 setup, SIMD, GPU live pipeline; quit gate, focus-loss input, card host failures,
  module loader mapping, drive-timing hooks; `asset_freshness.py` reach-based hashing;
  `Makefile.reference`). New: `runtime/gs/em_gs_simd.h`, `runtime/core/spu2/em_spu2_gauss.h`,
  `runtime/platform/em_data_root.c`, `mac/em_mac_shell.h`, `mac/em_app_mac.m` (reference),
  `tools/macos/` (Info.plist template, Python sign-and-notarize), `tools/audio/spu2_adpcm.py`,
  `spu2_stage_route.py`, `tools/assets/pipeline/{recipe_steps,check_exporter_pins,trace_step,
  gen_data,compare_native}.py`, `tools/oracle/fetch_trace/`, `tools/eefloat/sdk_math_host.py`.
  The library's own ADPCM decoders (`decode_sound.py`, `repack/audio.py`) now round.
- **Contradictions resolved:** `spu2_audio.md` said the core stage was removed and the rounding
  unverified: both overturned (rebuilt and measured); `performance.md` listed SIMD as declined:
  approved 2026-12-10 and done; `gs_exact.md` residue table is mostly closed (11b). The movie
  sound producer copies are kept as a worked example marked RETIRED (the port deleted them).
- **Read and left out (game-specific):** per-area/level docs and tests, route and take contents,
  `check_foundations.py`, `scan_model_kinds.py`, capture drivers tied to game addresses
  (`pad_pull_capture`, `card_missing_capture`, `boot_card_capture`, `capture_spu2_*`), the
  port's `find_compare.py` / `fine_load_frames.py` / `finb_chain_rands.py`, `test_macos_app.py`,
  `gs_replay_residue.py` (pins per-take counts), measured drive constants (replaced by
  never-matching placeholders), many per-area `test_*_reference.py` rows.
- **Not carried:** `em_file_map`, `em_spu2_core/live/voice` (named in Adapt lines as not copied).
  One-line lessons about a specific game's actors/rooms in the inbox stayed in the project.

## 2026-12-07 — every asset from the player's disc alone

- **Ranges:** decomp `59061b1e..544da74c` (9 commits: the repositories' renames, the
  base move's "one copy" done, the public README and the tracked build-image
  Containerfile, ten inbox lines), port `6f123884..bf0e9d25` (37 commits: ten disc-only
  lanes and the one-command setup), fork `a05039b29` (nothing new).
- **Transferred, knowledge:**
  - new `knowledge/assets/disc_only_assets.md`: the release gate (the whole generated
    recipe on empty checkouts, the required list from an open() log, measured result),
    the four capture classes (placed disc bytes, run-time numbers, GS memory,
    verification only) and the "needs a capture often only verifies" tell, the
    capture-shaped stand-in with one recorded-only split, growing load cursors pinned
    per profile, numbers-only tables, a rule over recorded data, the census with a
    digest guard, upload-chain replay, original builders run over the disc-built image
    for run-time GS state, the one command, pitfalls.
  - `iop_and_disc_streams.md` new section "IOP modules from the disc" (relocation with
    the HI16 carry, linking by slot, base independence, footprint, the uninitialised
    stack read); `spu2_audio.md` (presets now from the disc's IRX files; the pinned
    stack residue is unverified on a console).
  - `re_method.md` section 6, `textures_clut_gs.md` section 5, `modding_pipeline.md`
    section 7 (the one command; a step table is not a recipe),
    `census_and_completion.md` section 7 (the release gate as a finish-line source),
    `next_project_plan.md` phase 5 gate, `knowledge/agents/pitfalls.md` (five rows:
    lane proofs on clones, the wrapper grep, capture triage, SIP stripping `DYLD_*`, a
    harness filtering its own prefix), `emulator_base_move.md` step 9 (the adoption's
    outcome), `toolchain_setup.md` (track both image definitions in your own repo).
  - templates: `CLAUDE.port.md` (Assets: the one command; a capture may verify, never
    feed bytes), `docs/FINISH_LINE.md`, `ps2project.toml` key list; the example config
    carries the first project's setup as `[tool.setup_assets]`; `PLATFORMS.md` rows.
- **Transferred, tools:**
  - new `tools/assets/pipeline/setup_assets.py` (needs-config, `[tool.setup_assets]`;
    reuses `pin_target.py`'s ISO9660 reader) and `build_asset_recipe.py` (needs-config;
    the Python constants became a rules file, `asset_recipe_rules.example.json`).
  - new `tools/iop/iop_disc_image.py` (generic: the game's module names and capture
    bases removed, `build_image` replaces the sound-image helper, `Footprint.attach`
    takes any interpreter with load/save).
  - new `tools/testing/openlog/` (library-born: the first project's logger was never
    committed): an open()/openat()/fopen() logger and the log-to-list step.
  - `tools/audio/export_spu2_effects.py` @ bf0e9d25 (reference): the disc path, base
    independence and footprint checks; the stack residue and the reference digest are
    blank placeholders here (capture-derived values).
  - `guided_chain.py` @ 2098e8a0 (the recorded source state resolved through
    `recorded_path`); `Containerfile.permuter` origin now the tracked
    `docker/permuter.Containerfile` @ f9b74057; `Dockerfile` and
    `test_pcsx2_session_fork.py` origin bumps (comment change; a live check the library
    copy does not have).
  - tests: `test_iop_disc_image.py`, `test_asset_setup.py`, `test_openlog.py` (80 unit
    tests and the scaffold smoke pass on macOS).
- **Contradiction resolved:** `modding_pipeline.md` said to delete the capture path once
  the disc path is byte-identical; the first project instead kept it as a check that
  runs only over recorded captures, so every machine with captures re-proves the disc
  path (the run with captures is also how one broken wrapper surfaced). The
  row now says so.
- **Read and left out (game-specific):** `disc_capture.py`, `area_disc.py`,
  `disc_cursors.py`, `texture_census.py`, `sfx_disc_rule.py`, `export_disc_state.py`
  (their patterns are in the new doc; their code is tied to one game's loader, pools and
  formats), the recipes, the required list, the facts and census JSON files, the ~90
  per-area exporter edits, `docs/STARTUP.md` row commands, the decomp's public README,
  the repository renames and locations. The projects' new uncommitted LICENSE files were
  not read (the library does not track project licences).
- **Open / unverified:** `openlog` on Linux (written, never compiled); `setup_assets.py`
  and `build_asset_recipe.py` on a real second project; the console value of the two
  stack words the sound library reads uninitialised.
- **Inbox:** the ten 2026-12-07 lines of the decomp's `docs/LIBRARY_INBOX.md` absorbed
  and removed there.
- **Marked:** decomp `544da74c`, port `bf0e9d25`.

## 2026-12-06 — the move onto pcsx2-agent: regenerated states, one copy under the old names, the hub's settings

- **Ranges:** decomp `9fb9c76d..59061b1e` (24 commits: the move of both repositories'
  tools onto the general fork, the regeneration of the title state, take chains and route
  sets on the new base, the one-copy step, 18 inbox lines; `59061b1e` path-only), port
  `8817249c..6f123884` (7 commits: tools reach the fork through the decomp's hub, recorded
  paths and twin trees through `reference_root`, drive tables of regenerated takes;
  `6f123884` path-only), fork docs `96a0c4fbd..a05039b29` (2 commits: `UPSTREAM_SYNC.md`
  "a whole game across v2.9.114 to v2.9.217", the bounded `pcsx2_sessions` list).
- **Read in the fork:** `AGENTS.md`, `agent/README.md`, the diff of `agent/docs/`
  (`UPSTREAM_SYNC.md`, `CHANGELOG.md`, `MCP_TOOLS.md`); `agent/docs/API.md` for the
  `pcsx2dbg.states.state_info` signature. No emulator source, no client source.
- **Transferred, knowledge:**
  - new `knowledge/emulator/emulator_base_move.md`: what carries across a base and what
    does not (measured results), the ten-step procedure (remake the root from power-on,
    replay take by take in fresh processes, the old-base build of the same layer as the
    control, count tick stops, re-run a differing host-timed item, regenerate closed-loop
    routes open loop from what reached the emulator, judge every memory image, end with one
    copy under the old names), and the tools' side of a move (one hub module exporting the
    settings, derived paths, recorded paths, the save-version check, the process name,
    optional imports, keep-root moves with the side file, an inventory first).
  - `determinism_and_replay.md`: section 8 (the card Format is base-specific), section 13
    (split and whole probe blocks are one machine at a loop-top tick PC), section 14 (a
    state-rooted chain regenerates when its root is reproducible from power-on), section 15
    (pointer to the new doc).
  - `session_safety.md` (polled lock starvation, process-name detection, move-not-copy with
    the side file), `debug_fork.md` (the bounded session list; the whole-game row of the
    proven table), `knowledge/agents/pitfalls.md` (eight rows: SPU2 host pointers, tick
    stops, IOP memory, digest and `regen.json`, polled lock, an attribute hiding a
    subclass method, optional imports, `pgrep -f` matching a shell), `INDEX.md`.
- **Transferred, tools:**
  - `tools/emulator/pcsx2_session.py` @ 59061b1e: `fork_identity`, `emulator_running`
    (`[emulator] process_name`), the build's save-version memo and `check_state_loads`,
    `recorded_path`, `regenerated_twin` / `recorded_state` / `state_for_build`
    (`[emulator] regenerated_trees`, `PS2_PREFER_REGENERATED`); `ForkSession.config`
    renamed `emu_config` (it hid `GuidedSession.config()` in the library copy too: a live
    bug, fixed); identity in `launch.log` and `snapshot.json`; snapshots move the
    screenshot and the state's side file.
  - new `tools/emulator/adopt_regenerated.py` (needs-config, `[tool.adopt_regenerated]`)
    and `tests/test_adopt_regenerated.py` (synthetic states).
  - `record_guided_run.py`, `record_original_play.py`, `test_pcsx2_session_fork.py`
    (40/40), `parse_pcsx2_state.py` (twin lookup; stored and deflated entries),
    `tools/gs/gs_conformance.py`, `tools/gs/fork_pixel_refs.py`,
    `tools/emulator/route_capture.py`, `tools/testing/reference_root.py`,
    `tools/iop/drive_replay.py`, `port_side_reference/watch_takes.py`,
    `tools/iop/record_drive_replay_guided.py` (note on what is not ported);
    `templates/config/ps2project.toml`; `tools/emulator/README.md`, `tests/README.md`.
  - Origin lines bumped on 102 copies after checking the diffs: path-only (`59061b1e`,
    `6f123884`), the derived repo path (`694f77d1`, already config-driven here), the
    hub's settings (`bfc66380`), recorded paths (`a7f535e9`, `036a5fb9`).
- **Contradictions resolved:** `determinism_and_replay.md` section 14 said a state-rooted
  chain cannot be carried to a new base (record a new boot-rooted take): overturned for a
  chain whose root is reproducible from power-on, and the boot-rooted advice for a new
  project kept. Section 8's card Format failure is now stated as one base's (v2.9.114),
  not the fork's. The library's `ForkSession.config` collided with a subclass method: renamed.
- **Not transferred (game-specific or project-bound):** `regen_chain.py`, `regen_routes.py`,
  `register_pcsx2_agent_mcp.sh` and the port's `compare_drive_tables.py` (bound to the
  project's trees; technique distilled into the new doc); per-area and route docs; the
  result counts of named sets; which takes and runs were retired; the decision about the
  old fork checkout.
- **Inbox:** the 19 open lines of the decomp's `docs/LIBRARY_INBOX.md` removed (18
  EMU-MIGRATE lines absorbed here; the PORT-VIDEO line was absorbed by an earlier sync).
  The removal is uncommitted in the decomp for the owner to commit.
- **Open / unverified:** no new code ran against an emulator from the library;
  `adopt_regenerated.py` is tested on synthetic states only; the SPU2 allowance is known
  for bases v2.9.114 and v2.9.217 only; whether the fork's lock still lets a polled waiter
  starve after 0.11.0 is not checked.
- **Marked:** decomp `59061b1e`, port `6f123884`, fork `a05039b29`. `sync_state.toml`
  also carries the new aliases `extermination-decomp` and `extermination-recomp`.

## 2026-12-05 — the fork's discovery follow-up: `profile discover` right on a real game, `profile verify`

- **Ranges:** fork docs `484716df6..96a0c4fbd` (branch `agent-debug`, 3 commits, Python
  and docs only, engine still 0.11.0), decomp `f21d5d8f..9fb9c76d` (1 commit, one
  sentence of `docs/PCSX2_FORK.md` already covered by `knowledge/emulator/exactness.md`).
- **Read in the fork:** the lane's hand-back report and the changed parts of
  `agent/docs/PROFILES.md` (command names). No emulator source.
- **Transferred:** `knowledge/emulator/debug_fork.md` section 5.3 (what changed in
  discovery and the general fact behind each change: counters exact on every tick, the
  scratchpad searched, the writer's stack decides the kind, the pad as a chain of links;
  `profile verify` on the edited profile and after every emulator update; what verify
  cannot decide), its feature and test rows and open list; the matching rows in
  `knowledge/agents/pitfalls.md` and `knowledge/emulator/capture_recipes.md`; the
  one-line advice in `START_HERE.md`, `USING.md`, `tools/doctor.py`, `tools/new_project.py`,
  `tools/emulator/README.md`, `knowledge/lessons/next_project_plan.md`, both templates
  under `templates/config/`, and the skills `ps2-new-project` and `ps2-capture-original`:
  "draft, verify, then by hand what verify cannot decide" replaces "check every value by
  hand".
- **Not transferred:** ranks and counts (the fork's `PROFILES.md` carries them).
- **Open:** discovery and verify are measured on one game; the decomp's one inbox line is
  still another session's uncommitted edit (absorbed two entries below, not cleared).

## 2026-12-05 — the fork at 0.11.0 (awkward moments, states across processes); boot-rooted recording as the default; the driver's first live run

- **Ranges:** fork docs `86b653378..484716df6` (branch `agent-debug`, 5 commits: engine
  0.11.0), decomp `1452ef8f..f21d5d8f` (1 commit, one paragraph of `docs/PCSX2_FORK.md`).
- **Read in the fork:** `README.md`, `AGENTS.md`, `agent/README.md`, the diff of every
  changed file under `agent/docs/` (`EXACTNESS.md`: the summary, "Awkward moments,
  measured", the defects table and "Where the next audit continues"), `SETUP.md` and
  `RECIPES.md` section 15 whole, and the MIT client for call signatures (`LaunchConfig`,
  `inputs.replay`, the names in `recording.py`). No emulator source.
- **Transferred, knowledge:**
  - `exactness.md`: states are compared entry by entry and only when saved by 0.11.0 or
    later (until then a state held three host addresses and differed between processes
    with equal machines); rows for a second connection, `activity`, saves at awkward
    moments restored in the same and in a fresh process, input on the vsync of a load;
    what `activity` is for; the untested list as it stands (a card write, a second game,
    two controllers read by a game); the fingerprint changes once when the game's
    executable starts; three more overturned statements (the "second client", states
    that cannot be compared, `exact` as the tick-PC check).
  - `debug_fork.md`: version 0.11.0; `activity`, `step_ticks {pads}`, `renderer_warning`,
    a second connection; section 5.3 says what a discover draft is worth without numbers
    (the tick PC found on a real game, counters and pad word leads: check every value by
    hand, the fork's `PROFILES.md` has the state) and adds the `path_may_run_through`
    check; limits (the Null renderer, a load after a card write); section 12 with
    `test_moments.py` and the proven table as of 0.11.0 (ledger: 111 claims). **Its
    build notes (section 6) moved to `fork_history_lessons.md` section 5** (size rule:
    610 lines before, 587 after).
  - `determinism_and_replay.md` section 14 (the full cross-base test, 18/18 on engines
    0.10.0 and 0.11.0; accelerator states may be saved at awkward moments),
    `capture_recipes.md` (the gaps table: pads on several slots, discover, a load after
    a card write, the Null renderer, a second thread; `renderer_warning`; `activity` for
    named states), `session_safety.md` (the Null renderer row).
  - `knowledge/lessons/what_paid_off.md` section 19: the audit's own blind spots and how
    a second pass found them (vary the process, a control for the instrument);
    `knowledge/agents/pitfalls.md`: the state-file row rewritten, two new rows (a "second
    client" that is the first connection; a discover draft trusted unchecked);
    `knowledge/lessons/open_questions.md` 1.8.
- **Boot-rooted recording is now the first advice for a new project** (owner's brief):
  `determinism_and_replay.md` section 0 (new), and near the top of the skill
  `ps2-capture-original`, `capture_recipes.md`, `human_takes.md`, `ai_guided_play.md`,
  `tools/emulator/README.md`; `START_HERE.md` (its own table row, lane B's gate), the
  skill `ps2-new-project`, `USING.md`, `next_project_plan.md` (phase 2 and its gate),
  `templates/briefs/capture_lane.md` and `guided_play_lane.md`, the scaffolded
  `CLAUDE.md` and `ps2project.toml`, the orchestrator skill template, `new_project.py`'s
  closing steps, `INDEX.md`. Each says: one chain from power-on with the fork's own
  recording, the reference configuration and its fingerprint, every kept take reachable
  from boot, regeneration after every emulator update, the cost (a replay from boot is as
  long as the chain; states are accelerators), and that the library's recorders make
  state-rooted takes: the first project's legacy path. Nothing wraps or copies the fork's
  module. Two workflows are written as **unverified**: tries of a guided run around a
  boot-rooted chain, and a person's host-played take inside one (with the state-rooted
  recorder as the stated fallback).
- **The driver's first live run** (fork `484716df6`, engine and client 0.11.0, macOS,
  x86_64 under Rosetta 2, a BIOS boot, hidden, under the machine's shared run lock):
  `tools/emulator/test_pcsx2_session_fork.py --bios`, 50/50 with the unit checks (22
  live). It found that a BIOS boot could not start through the driver (an ISO, a tick PC
  and the loop counter were demanded): `ForkSession(None, bios_only=True)` and
  `run_vsyncs()` were added. Covered: `fork_environment`, the run lock and its owner
  record, the keep root and `ForkSession.root`, the version rule, `hello` (BIOS, timing
  model 3, the fingerprint and the reference bit equal to the engine's `config`),
  `launch.log`, vsync runs, a PINE read, a pad through the driver, `read_input_log`,
  `replay_input_log` from a checkpoint (equal cycle counts and region hashes), a clean
  stop. Not covered: anything with a game (`step()`, the profile check against a disc,
  `snapshot()`, `fork_states.py`, both recorders). The check is opt-in and prints
  `SKIPPED` with the reason without the fork, a build or a BIOS folder; five unit checks
  of those reasons run in CI.
- **First-hour check, emulator part** (every command, file, tool name, variable and
  profile key a new agent meets from `START_HERE.md` and the skill `ps2-new-project`,
  against the fork at 0.11.0): every MCP tool name (of the fork's 59) and every `PCSX2_*`
  variable the library cites exists in the fork's docs; the fork's 0.11.0 client loads the scaffolded
  profile; the cited doc sections exist. Mismatches fixed: discover advice that read as
  "draft, then trust" in several places; the scaffolded `CLAUDE.md` and `ps2project.toml`
  said nothing about how to record; the draft's folder (`discover/` under the instance
  root); `tools/emulator/README.md` gave the example pad latency as 2 (the example
  config says 3); pointers to the moved build notes (`START_HERE.md`, `doctor.py`, the
  skill).
- **Contradictions resolved:** the library said never to compare state files (now: entry
  by entry, states of 0.11.0 or later); "Null or software" for speed-only runs (the Null
  renderer aborts on the current base); the v1 pad hold drives one slot (`step_ticks
  {pads}` holds several); a draft profile checked "against its evidence" (by hand).
- **Read and left out:** the fork's `IMPLEMENTATION.md` (engine files), the design note
  for an exact stop inside a block (named, not restated), every test count but the
  ledger's and the cross-base totals (the fork's `TESTS.md` "Reference results" is the
  reference), the per-moment table of `EXACTNESS.md`, the discover scores (they will
  change: a lane is improving the search).
- **Decomp `f21d5d8f`:** read; already reflected (`exactness.md` section 4,
  `determinism_and_replay.md` section 14); `exactness.md` now cites the doc.
- **Open after this sync:** no library tool has run with a game since the adaptation;
  the recorders are unrun; the two unverified workflows above; whether a person's take
  needs the one-vsync offset on the current engine; `tools/video/port_compare.py` still
  uses one display delay per take. The decomp's working tree showed one open inbox line
  (uncommitted there, not read in this sync; the last sync absorbed a line it could not
  clear) and one newer commit (`9fb9c76d`), both left for the next sync.
- **`mark`:** fork `484716df6`, decomp `f21d5d8f`.

## 2026-12-05 — the fork at 0.10.0 (exactness audit, profile discover, boot-rooted recordings); the run video recorded from the port

- **Ranges:** fork docs `23474dc19..86b653378` (branch `agent-debug`, 11 commits: engine
  0.9.0 and 0.10.0), port `a5c94ce1..8817249c` (3 commits), decomp `ed99a216..1452ef8f`
  (3 commits) plus the one open line of its `docs/LIBRARY_INBOX.md`.
- **Read in the fork:** `AGENTS.md`, `README.md`, `agent/README.md`, the diffs of every
  changed file under `agent/docs/` and `agent/docs/EXACTNESS.md` whole (its status table
  and instruments; the inventory as found at 0.8.0 was skimmed), `agent/profiles/example.json`,
  and the MIT client for call signatures only (the launcher's new `preset` and `cards`
  fields; the profile loader, run offline on the library's template). No emulator source.
- **New doc:** `knowledge/emulator/exactness.md`: what a hash, the cycle counts and a
  whole end state can and cannot see; what observing costs (memory watches and
  hardware-renderer GS reads are not free; inline probes, tables, captures and reads
  are); the configuration as part of the machine (what changes the machine history, the
  fingerprint every recording carries, the reference configuration, the launcher
  preset); the statements the audit overturned; what is still untested.
- **Transferred, knowledge:**
  - `determinism_and_replay.md`: machine identity needs the cycle counts; the
    configuration row of the checklist; the fork's documented rule for which instant an
    input-log record belongs to, with host input as its untested case; new section 14
    (recordings rooted at power-on, `regenerate`, the two alignments and verdicts, the
    measurement across the fork's two bases, what a project with state-rooted takes
    must do); two checklist items.
  - `debug_fork.md`: version 0.10.0; feature rows for `profile discover`, configuration
    provenance, boot-rooted recordings, a state file that names its game, cycle-verified
    `restore_frame`, the divergence finder's IOP cycle and length; section 5.3 rewritten
    around `profile discover` and how to check a draft; the reference results and
    platform table (Windows build green); the pad latency's counting. The lessons of the
    upstream update moved to `fork_history_lessons.md` section 4 (size rule).
  - `capture_recipes.md`: ground rules (reference configuration, fingerprint, both cycle
    counts), the latency counting, the measured cost of a memory watch, what the
    divergence finder now compares, hardware-renderer reads, the open-gaps table, the
    replay rule, new section 19 (a recording that outlives the emulator version).
  - `session_safety.md` (the renderer rule, from the audit's side), `human_takes.md`
    (a played session is not the reference configuration; host input and the replay rule).
  - `knowledge/lessons/what_paid_off.md` section 19: how the audit found what passing
    tests had missed (a claim inventory with a status per claim, a reference no stop
    touches, whole end states entry by entry, controls that must fail, varying what was
    assumed constant), and how the same audit applies to a port;
    `knowledge/recomp/fidelity_method.md` section 4 and its checklist point to it;
    `knowledge/00_principles.md` principle 13.
  - `knowledge/agents/pitfalls.md`: seven emulator rows (equal hashes that are not equal
    machines, unrecorded configuration, byte-compared state files, a store record
    against a stop, a log-only memory watch, a hardware-renderer GS read, an update
    that strands states) and three video rows (below).
  - `knowledge/lessons/open_questions.md` 1.8 and 1.9: carrying recordings across an
    emulator upgrade is answered for new recordings and still open for the source
    project's state-rooted takes; `next_project_plan.md` (the emulator row and phase 2).
- **Transferred, drivers** (**not run against an emulator**): `tools/emulator/pcsx2_session.py`
  gained `fork_config(hello)`, `config_differs(meta, now)` and `ForkSession.config`;
  `launch.log`, `snapshot.json` and each take's `start.json` record the configuration
  fingerprint, and both recorders' verify reports record the replay's against the
  take's (a difference is said aloud only when the replay is not exact: a played take
  and its software replay differ in the renderer key by design). Five unit checks added
  (`test_pcsx2_session_fork.py`: 23/23, with and without the fork's client on the path).
  The 0.10.0 client only adds to the interface the drivers use, so nothing else changed.
- **Transferred, entry points:** `START_HERE.md` (draft the profile with `profile
  discover`, the reference configuration, a boot-rooted first recording), `USING.md`,
  `PLATFORMS.md` (fork 0.10.0, the Windows build), the skills `ps2-capture-original` and
  `ps2-port-fidelity`, `tools/emulator/README.md`, `templates/config/pcsx2-agent-profile.json`
  (two notes: discovery, how the latency is counted; same keys as the fork's example
  profile, values still neutral), `tools/new_project.py` (its closing steps),
  `tools/doctor.py` (a profile that is still a discovery draft is reported as not done;
  one test).
- **Port, copies refreshed (3):** `runtime/core/replay/em_replay.c`, `em_replay.h`
  (one capture per main-loop step of a playback, whatever its phase) and
  `runtime/gfx/metal/em_gfx_metal.m` (a render target that is the display itself): the
  port's changes applied as they are, `Origin` at `8817249c`. The port's doc changes
  (`FIDELITY_FEATURES.md`, `GS_EXACT.md`: the movie framing; `STARTUP.md`: the two
  switches) were already in `knowledge/ps2/movie_playback.md` 4.3 and
  `knowledge/emulator/video_compare.md` 3.7 from the branch read at the last sync; the
  source notes now name the merged commit and the switches' names.
- **Decomp:** `video_compare.md` 3.7 (a resume by fast-forward starts with a cold
  screen: resume one take earlier and prove a swapped take picture by picture; a window
  that ends on a take's last frame loses its last sound samples; the finished run's
  size; the open audio/video residual marked provisional) and 3.8 (re-measure when an
  archive is newer than its measurement; classify a stretch by searching its own field
  offset and sound lag; silence is not a difference). The pad latency counted the fork's
  way: `pad.latency_ticks` and `[emulator] pad_latency` now say how they count
  (`knowledge/ps2/pad_input.md` section 4, `capture_recipes.md` section 3, the driver's
  comments, both config files; the example config's value went from 2 to 3, the same
  fact; no library tool computes with the number).
- **Inbox line absorbed** (the `PORT-VIDEO` line: a resumed recording's cold screen).
  **It was not removed from the project:** the line is uncommitted work of another
  session there, and this sync wrote nothing outside the library. **The next sync
  clears it.**
- **Contradictions resolved:** the library had said equal region hashes prove machine
  identity (now: with both cycle counts); that a memory watch only "changes block
  shapes" (now: measured timing change, never in a compared run); that a cold-boot
  recording "is not guaranteed" to survive an upstream update (kept, with the
  measurement that it did); that finding a profile's values is manual (now: drafted by
  the fork, checked by hand); that a part recorded after a fast-forward equals the
  continuous run (true for the take it was tried on, false at a segment's first tick);
  and it had recorded the pad latency as 2 where the fork's profile counts 3.
- **Read and left out:** the fork's `IMPLEMENTATION.md` line and its engine file list;
  the per-key list of `config` and the record layouts of the recording format (the
  fork's `FORMATS.md` sections 9 and 10 are the reference); the audit's inventory rows
  with file and line numbers; test counts beyond the current ones; the worked discovery
  session's addresses; decomp `tools/youtube_video/diffmap.py` and `diffmap_known.json`
  (again not copied: one game's residual list; the method is in `video_compare.md` 3.8);
  which takes were re-recorded; `docs/HANDOFF.md` (project state); the port's
  `tools/test_start_at.py` (one name added to a list).
- **Open after this sync:** the library's recorders still make state-rooted takes with
  pads sent per tick (no boot-rooted recording, no regeneration); whether a person's
  take needs the one-vsync offset on the current engine still needs one emulator run;
  `tools/video/port_compare.py` still uses one display delay per take.
- **Appeared during the sync, not marked:** decomp `f21d5d8f` (its `docs/PCSX2_FORK.md`:
  a boot-rooted route of that game replays identically on the newer base; settings are
  part of the machine). Read; it agrees with what is written here, and its one general
  line (record the fingerprint of an old recording's ini once at migration) is in
  `exactness.md` section 4. The next decomp sync starts at `1452ef8f` and will list it.
- **`mark`:** fork `86b653378`, port `8817249c`, decomp `1452ef8f`.

## 2026-12-05 — the fork at 0.8.0: what runs is checked, recordings outlive cleanup, arming the tick is free

- **Range:** fork docs `b8cdddc8e..23474dc19` (branch `agent-debug`, 27 commits: versions
  0.6.0, 0.7.0 and 0.8.0 on the PCSX2 v2.9.217 base). **A further fork sync will follow:**
  another lane was still committing to the fork when this one was pinned (a
  profile-discovery helper, a Windows build fix).
- **Read:** the fork's `AGENTS.md`, `README.md`, `agent/README.md`, `agent/docs/*.md`
  (the changelog as the map), `agent/profiles/example.json`, `agent/mcp.example.json`, and
  the MIT client `agent/python/pcsx2dbg` for call signatures only. No emulator source.
- **Transferred, knowledge:**
  - `knowledge/emulator/debug_fork.md`: features (what `hello` reports, the profile check
    by serial and CRC, every-pad-slot input logs, `state_info`, busy or gone, the capture
    disk budget, keep root against scratch, the three timing models), the profile's `crc`
    and `timing` keys, the environment table, one version number and the compatibility
    rule, 59 tools, the generated test program as the first thing to run, CI and platform
    status, what was proven with a game on the current base; closed gaps removed. Its
    history sections moved to the new `knowledge/emulator/fork_history_lessons.md` (the
    doc had outgrown the size rule).
  - `session_safety.md`: the two trees, the durable keep root, the cleaning commands and
    what each may delete, busy against gone, the disk estimate, launch refusals.
  - `determinism_and_replay.md`: timing models 1 to 3; a recording replays exactly only
    under the model that made it, and the fork now records and selects it; the
    armed-probe finding with its cycle counts, as a lesson on what "no observer effect"
    had and had not been measured against.
  - `capture_recipes.md`: ground rules for paths and the keep root, replaying an input
    log through the client, the open-gaps section rewritten (closed ones listed once).
  - `ai_guided_play.md`, `human_takes.md`: file locations, the two-file input log, the
    timing model in a take's metadata.
  - `knowledge/agents/pitfalls.md`: a cleanup that contradicted the tool's own rule, a
    fixed free-disk floor, a late reply read as the next answer, the broken-pipe signal
    that ended the emulator, "no observer effect" measured only armed against armed;
    three older rows rewritten because the fork fixed their cause.
  - `knowledge/lessons/what_paid_off.md` section 18 (a generated test program; CI on
    three systems), `knowledge/lessons/next_project_plan.md` (the emulator row).
- **Transferred, drivers** (adapted to the client at `23474dc19` by reading its
  signatures; **none was run against an emulator**):
  - `tools/common/ps2project.py`: `[emulator] keep_root` (exported as `PCSX2_AGENT_KEEP`),
    the profile's `crc` and `timing.probe_blocks`.
  - `tools/emulator/pcsx2_session.py`: the instance root and keep folder from the
    client, the keep root passed to the launcher, the profile checked against the running
    game, the engine and client compatibility check, `fork_timing` / `probe_blocks_for`,
    busy and gone as their own errors under `TransportError`, every-slot input-log
    readers, no deletion of a session folder. **Default changed:** canonical block
    shapes unless `[emulator] blocks = "upstream"` (the origin's built-in default was
    upstream, right for the first project's old recordings and wrong for a new game).
  - `record_original_play.py`, `record_guided_run.py`, `guided_take_probe.py`,
    `route_capture.py`, `load_wait_probe.py`, `fork_states.py`, the port-side reference
    scripts, `tools/gs`, `tools/audio`, `tools/iop`, `tools/testing/census`,
    `tools/video` (`videocfg.py`, `video_compare/ps2_fork.py`, `youtube_video/capture.py`):
    root from the client, takes record their timing model and replay under it, every
    used pad slot replayed, busy is not gone, a take's memory card kept in the tool's own
    temporary folder, no removal of a fork session folder.
  - Templates and example: `templates/config/ps2project.toml`,
    `templates/config/pcsx2-agent-profile.json`, `examples/extermination.ps2project.toml`;
    `tools/doctor.py` reports a missing keep root.
  - Checked without an emulator: byte-compilation, `tools/emulator/test_pcsx2_session_fork.py`
    (18 checks, also with the fork's client on the path), imports with the fork's client,
    synthetic one-port and every-slot input logs through the fork's reader, the library's
    unit tests and scaffold smoke, `tools/selfcheck.py`.
- **Transferred, entry points:** `START_HERE.md`, `USING.md`, `PLATFORMS.md`, the skills
  `ps2-capture-original` and `ps2-new-project`, both project instruction templates, the
  capture and guided-play briefs, the orchestrator skill template: test program first,
  the profile check, the keep root, the timing-model line, the fork's CI per platform.
- **Read and left out:** the fork's implementation and upstream-sync notes
  (`agent/docs/IMPLEMENTATION.md`, `agent/docs/UPSTREAM_SYNC.md`: the fork's own
  maintenance), the per-command reply keys of `agent/docs/API.md` and the record layouts
  of `agent/docs/FORMATS.md` beyond what a driver needs (the fork's docs are the
  reference; the library names the reader functions), the worked example's addresses,
  check counts beyond the current ones.
- **Open after this sync:** the library's replay keeps its own measured rule for where a
  host-pad take's first input lands (one vsync before the fork's replay helper places
  it); which holds on the current engine needs one emulator run. `tools/video/video_compare/ps2_fork.py`
  (`reference`) records no timing model. Two `reference` pixel tools still clear their
  own output folder before a re-capture. Installed copies of the skills need
  `python3 tools/install_skills.py` again.
- **Reported to the fork's coordinator, not changed here:** stale or contradictory
  statements in the fork's docs (a test option that still names the old disk floor, the
  count of game tests, the order of the reference-result tables, two roadmap or example
  passages overtaken by 0.7.0 and 0.8.0, an example profile without the two new keys).
- **`mark`:** fork `23474dc19`.

## 2026-12-05 — decomp: movie framing, per-stretch sound lag, where things are published

- **Range:** decomp `da02d6d2..ed99a216` (three commits), plus the two open lines of its
  `docs/LIBRARY_INBOX.md` (in its working tree, not yet committed there) and their
  evidence: port commit `34eeae47` on its `opening-frame` branch (docs only read).
- **Transferred:**
  - `knowledge/ps2/movie_playback.md`: new section 4.3 "The picture inside the field
    (framing)" (a movie picture larger than the display is shown as a central crop
    stretched per field, not fitted whole; the measurement method; the lit-box test that
    separates a framing error from a timing error; the before/after numbers); the
    comparison table's "picture content: not compared" row replaced by what the first
    comparison found; two pitfalls, two overturned claims, two checklist items.
  - `knowledge/emulator/video_compare.md` 3.7, 3.8 and 5: one offset per take is wrong
    inside a stretch with its own lag (search the lag per stretch, report it beside the
    correlation); the open audio/video residual, labelled unverified; the measuring tool
    takes its input and output folders on the command line; a side-by-side video as an
    unplanned test; the per-take list of which stretches a recording contains.
  - `knowledge/agents/pitfalls.md` section 5: two symptom rows for the above.
- **Inbox lines absorbed** (to be removed in the project by its own session):
  the `OPENING-FRAME` line (movie shown as its central crop) and the `DIFFMAP` line
  (a single alignment window reports unrelated-looking sound).
- **Read and left out:** the fork-migration notes (`1fe43436`: only the general fork's
  `base/v2.9.114` branch loads that project's states) and the publication notes
  (`ed99a216`): `knowledge/emulator/debug_fork.md` section 12 already carries the rule
  (pin the fork commit a project records on; states do not cross an upstream base);
  `tools/youtube_video/diffmap.py` (not copied: its input is that project's residual
  list; the new `--port-dir` / `--out-dir` idea is restated in `video_compare.md` 3.8);
  `diffmap_known.json` (one game's residuals); which takes need re-recording.
- **`mark`:** decomp `ed99a216`. Port and fork had nothing new.

## 2026-12-05 — published

- This library: first push to its public repository, under MIT No Attribution. Before the
  push, home-directory paths were removed from `AUTHORING_RULES.md` and the per-machine
  source locations moved from `sync_state.toml` to the git-ignored `sync_local.toml`.
- The general fork: published as a GitHub fork of upstream PCSX2 (URL in `sync_state.toml`),
  branches `agent-debug` and `base/v2.9.114`; one more fork commit absorbed (its build doc
  now names the repository in the clone step).

## 2026-12-05 — the general fork after its first upstream update

- **Range:** fork docs `501169d49..b19e85225` (branch `agent-debug`: the fork's layer
  rebased from PCSX2 v2.9.114 onto v2.9.217, then six more commits: one engine
  adaptation, the dependency script, docs for the new base, the roadmap, the project's
  own README, and thirteen newcomer gaps closed in the docs).
- **Transferred:** `knowledge/emulator/debug_fork.md` section 12: branch layout
  (`agent-debug`, `base/v2.9.114`, `master`), the test table on both bases, the owner's
  decisions (name `pcsx2-agent`, configured commit identity, licence split) and what is
  still open, and "What the upstream update taught" (a conflict-free rebase that still
  did not compile; four save-state version bumps and why every older state is refused;
  emulation changes that no state conversion undoes; the dependency script moving under
  a wrapper; keep the old build and a branch at the old base first). Cross-version state
  loading is on the fork's roadmap; the owner deferred it.
- **Read and left out:** the fork's setup details (virtualenv location, the lock and BIOS
  variables in the MCP registration examples, BIOS folder contents, disk footprint):
  they are the fork's own docs' job, and the library points at them rather than
  repeating them.
- **Also this pass:** `tools/sync_sources.py` matches citations per repository through
  each doc's Sources list, lists changed files that the library only mentions, and
  `mark` refuses while a copy in section 1 is not done.

## 2026-12-05 — fork sync: the general emulator fork replaces the game-named one

- **Ranges:** fork docs: the earlier game-named checkout at `795c93dac` -> the **general
  fork** (a separate local checkout, branch `agent-debug`: upstream PCSX2 plus six
  commits), marked at `501169d49`. The coordinator's brief named `049384aa2`; while this
  sync ran, another session rebased the six commits from upstream v2.9.114 onto
  v2.9.217, which made `501169d49` the branch tip. `AGENTS.md` and the whole `agent/`
  tree are identical in the two (`git diff`), so the mark is the commit that is on the
  branch. The docs that had uncommitted edits in that checkout at the time
  (`DETERMINISM`, `IMPLEMENTATION`, `PROTOCOL_V1`, `UPSTREAM_SYNC`) were not read from
  the working tree; their next commit is a normal next sync.
  Decomp `edcd99d9..da02d6d2` (`feccce04`: sources rule, SPU2 roadmap row; `da02d6d2`:
  the general fork recorded, the migration path) and port `c0bbc187..a5c94ce1` (sources
  rule, the SPU2 core stage as a finish-line row) are **absorbed**: their content was
  already applied in the previous entry from the coordinator's brief, and this entry
  covers the fork migration notes.
- **What changed in the fork, for a client** (no old names kept as aliases): folder
  `extermination/` -> `agent/` (client `agent/python/pcsx2dbg`, MCP server, tests, docs
  `agent/docs/*.md`, entry `AGENTS.md`); client variables `PCSX2_FORK_*` ->
  `PCSX2_AGENT_*` (and new `_PROFILE`, `_ISO`, `_PROTECTED`, `_DISPLAY`,
  `_SIGN_IDENTITY`; the repository-pointing variable removed); no built-in BIOS folder
  (required), base ini optional (a minimal one is generated), run lock and scratch
  default to the temp folder; game knowledge in a per-game **profile** (JSON,
  `pcsx2-agent-profile/1`); server name `pcsx2-agentdebug`; 59 MCP tools (new
  `pcsx2_profile`; `pcsx2_symbols build` takes `sources`; `pcsx2_launch` takes
  `profile`, `bios_dir`, `ini`, `app`, `visible`, `lock`); client:
  `launcher.protected_dirs()`, `symbols.convert()`, `profile.Profile`,
  `LaunchConfig.visible`, `launcher.default_app()`; licences: emulator and engine
  GPL-3, `agent/` MIT.
- **Docs:** `knowledge/emulator/debug_fork.md` brought in line as a whole (layout and
  entry docs, the environment table, the profile and how to find its values, 59 tools,
  build notes pointing at the fork's `BUILD.md`, known gaps, the licence split in the
  firewall section, section 12: prepared locally and tested, not published, the owner's
  open decisions; new section 13, the lesson). `session_safety.md` (one lock path for
  every tool, the reaper deletes scratch with captures, closed sessions leave scratch,
  Linux/Windows launch as the fork describes it), `capture_recipes.md` (new section 17:
  working around the fork's known gaps), `determinism_and_replay.md` (the base ini and
  the one-port input log as replay dependencies), `human_takes.md`, `ai_guided_play.md`,
  `what_paid_off.md` (the cost of generalizing, the lesson), `next_project_plan.md`,
  `legal_and_safety_rules.md`, `pitfalls.md` (four rows), `START_HERE.md`,
  `PLATFORMS.md` (the two emulator rows), `PROVENANCE.md`, `AUTHORING_RULES.md` (where
  the fork docs are read from now), `INDEX.md` (descriptions; every line count
  refreshed, 30 were stale), the skills `ps2-capture-original`, `ps2-new-project`,
  `ps2-library-sync`, the project templates (`CLAUDE.decomp.md`, `CLAUDE.port.md`), the
  capture and guided-play briefs, the orchestrator skill template.
- **Config:** `[emulator]` in `templates/config/ps2project.toml` and in
  `examples/extermination.ps2project.toml` now carries `fork_repo`, `fork_python`,
  `fork_app`, `bios_dir`, `ini`, `profile`, `run_lock`. The game's addresses live in the
  profile, which is authoritative; the old address keys are a fallback and must agree
  when both exist. New `templates/config/pcsx2-agent-profile.json` (placeholder
  addresses), scaffolded into `config/` by `tools/new_project.py`.
  `tools/common/ps2project.py` reads the profile without the fork.
- **Tools adapted to the general fork's client** (each call compared with the client's
  signatures; **none run against an emulator**): `tools/emulator/pcsx2_session.py`
  (client location, variables, the lock exported as `PCSX2_AGENT_LOCK`, BIOS folder and
  ini passed, addresses from the profile, the server-name check, scratch under a
  `pcsx2-agent*` name), `record_original_play.py`, `record_guided_run.py`, three more
  `Session(...)` sites (`tools/iop/record_drive_replay_guided.py`,
  `tools/testing/census/game_census.py`,
  `tools/emulator/port_side_reference/take_clock.py`), `tools/video/videocfg.py`,
  `tools/video/video_compare/ps2_fork.py`, three reference tools' client paths
  (`tools/audio/iop_tick_align.py`, `compare_sound_ticks.py`,
  `tools/gs/fork_pixel_refs.py`); header notes on `fork_states.py`, `route_capture.py`,
  `load_wait_probe.py`, `guided_take_probe.py`, `test_pcsx2_session_fork.py`,
  `tools/gs/gs_emu.py`; the READMEs of `tools/emulator`, `tools/video`, `tools/common`.
  Run without an emulator: `py_compile`; the driver's unit checks (4/4); a scaffold into
  a scratch folder; imports and launch-configuration construction with the fork's
  client on the path; the 14-module import and `record_guided_run.py selftest` against a
  scratch copy of the example config.
- **Copies refreshed:** `tools/audio/spu2_stage_measure.py`, `spu2_stage_state.py`
  (port `a5c94ce1`: one comment line each, naming a source-doc section; the library
  copies point at `knowledge/ps2/spu2_audio.md` section 7 instead).
- **Leftovers from the previous pass:** seven Sources lists and one table row name the
  project memory note `sony-manuals-allowed` (it replaced `no-leaked-docs`); the line
  above about this library's `CLAUDE.md` is corrected; `UPDATING.md` and the
  `ps2-library-sync` skill describe the report as the tool produces it.
- **Tool fix made during this sync:** `tools/sync_sources.py` section 3 watched a source
  only under the usual folders (`docs/`, `tools/`, ...) even when the source has an
  `only` list, so a new doc under the fork's `agent/docs/` would never have been listed.
  A source with an `only` list is now watched through that list. Fork Sources bullets
  were rewritten with one full path per doc (a brace list such as `docs/{A,B}.md` is
  invisible to the matcher).
- **Read and left out:** the fork's `API.md`, `PROTOCOL_V1.md`, `FORMATS.md` (command
  and file-format reference: read there when needed), `IMPLEMENTATION.md` and
  `UPSTREAM_SYNC.md` (the emulator's inside: fork work only), `PERFORMANCE.md` (its
  numbers are the ones already in `debug_fork.md` section 8). The fork's emulator source
  was not opened. The decomp's `config/pcsx2-agent-profile.json` (one game's values;
  the example config names it and keeps the same values as its fallback keys).
- **Not verified:** the adapted drivers against a running emulator; the example
  config's `bios_dir` and `ini` values against the source project's own migration;
  anything on the rebased fork tree (the test results in `debug_fork.md` section 12
  belong to the tree before the rebase).

## 2026-12-05 — first sync: the end-of-project audit, the port-recorded run video, two owner decisions

- **Ranges:** decomp `61be81f3..edcd99d9` (6 commits), port `aaa50ba1..c0bbc187` (2
  commits). The fork was not synced (a new copy of it was being prepared). Two follow-up
  commits that carry the owner decisions below (decomp `feccce04`, port `a5c94ce1`)
  appeared during the sync and are **not** marked; their content was applied from the
  coordinator's brief.
- **Copies refreshed (53 copies' Origin lines bumped).** Most tool fixes of decomp `0183ab84`
  had been ported from this library, so only the commit moved. Ported here by hand:
  `link.py` (a short link fails; a longer one only with zero extra bytes),
  `compile_overlay_src.py` (marker on the first non-empty line), `fork_states.py`
  (relative fork path in the manifest), `timeline.py` (two locals), the retirement of
  `integrate.py` / `process_wave.py` (they exit with a pointer), one integrator test and
  two gate tests, comment corrections in `build.py`, `fill_unmatched.py`,
  `repack_iso.py` and five emulator/overlay tools, the audit-stamp default of
  `audit_claims.py` (today's date), and the corrected wall text in ten workflow prompts.
  The port's nine comment-only header corrections were applied to `runtime/`.
  `knowledge/decomp/playbook.md` (a whole-file copy) was refreshed.
- **New files:** `tools/video/youtube_video/port_run.py` (reference) and
  `port_compare.py` (needs-config): the run video recorded from the native port;
  `compose.py` / `fields.py` read its archives. `tools/gs/vu1_vm.py` (reference; see the
  first decision below).
- **Docs:** stale statements the sources corrected were corrected here where the
  library repeated them (toolchain image architecture, the SDK/game compiler boundary,
  the VU0 inline-statement count, the MCP tool count, pad latency as one fact, the
  string-naming pass, the restored idiom catalogue, the last recorded gate count, the
  stub-marker copies); `knowledge/lessons/open_questions.md` section 3 says per row
  what the audit fixed and what is still open; `knowledge/agents/docs_system.md`
  section 9 records how the audit was run and the categories of what goes stale;
  `knowledge/emulator/video_compare.md` sections 3.7 and 3.8 cover the port recording
  and the difference map.
- **Removed:** `examples/extermination_source_corrections.md` (the stale-statement list;
  the sources fixed it, the owner asked for its removal).
- **Owner decision 1 (2026-12-05): console SDK manuals are a permitted source.** The
  earlier rule against them was an agent's inference, never the owner's; it is
  withdrawn. `AUTHORING_RULES.md`, `PROVENANCE.md` ("Provenance notes"), the legal and
  agent-process docs, every brief template, both project instruction templates and the
  orchestrator skill template carry the new wording; `tools/gs/gs_conformance.py` cites
  the GS manual again; `tools/gs/vu1_vm.py` was added; the SPU2 core stage is recorded
  as open work, with the history of its removal (`knowledge/ps2/spu2_audio.md`
  section 7); the lesson is in `knowledge/lessons/time_sinks.md` section 11 and
  `knowledge/agents/pitfalls.md`.
- **Owner decision 2 (2026-12-05): a former long-term goal of the source project is
  dropped** and is no longer named anywhere in this library (three passages reworded,
  one template placeholder made neutral). The cleanliness rules stay, justified by
  legality and by keeping the work shareable.
- **Left for the owner or the coordinator at the time, fixed since:** the rule line in
  this library's own `CLAUDE.md` still had the old wording when this sync ended (the
  syncing agent does not change an instruction file's rules on a relayed decision). The
  coordinator corrected it afterwards: `CLAUDE.md` now carries the "Sources" rule that
  permits console SDK manuals.
- **Read and left out:** `tools/youtube_video/diffmap.py` and `diffmap_known.json` (the
  known list is one game's residuals; the method is in `video_compare.md` 3.8); the
  restored `docs/fanout/MATCHING_IDIOMS.md` (already distilled into
  `knowledge/compilers/`); `CURIOSITIES.md`, `HANDOFF*.md` and per-area port docs
  (game state); the fork.
- **Still open in the sources at these commits:** the stale lead paragraph and the
  "visible play" rule of `docs/FULL_RUN_PLAN.md`; the "queue-depth" header comment of
  one byte-matched movie function.
- **Tool and procedure fixes made during this sync:** `tools/sync_sources.py` (a report
  written into the library no longer counts as a citing doc; section 1 marks finished
  rows; unreadable `Origin:` lines are listed; three multi-file Origin headers were
  rewritten one per line), `UPDATING.md` (pin `--to`; diff against the copy first).

## 2026-12-05 — initial distillation

- **Ranges:** decomp up to `61be81f3`, port up to `aaa50ba1`, emulator fork docs up to
  `795c93dac`, project memory as of this date.
- **Transferred:** everything in this library (see [PROVENANCE.md](PROVENANCE.md) and
  [INDEX.md](INDEX.md)). Ten domain passes: mwccps2, ee-gcc + toolchain + waves,
  build/link/overlays, emulator, fidelity + oracle + floats, graphics + platforms,
  audio + services + architecture, assets, agent process, retrospective.
- **State of the source project at this point:** the whole game plays in the port
  against recordings; launcher, Windows/Linux platform layers, performance work and
  fixes from the user's thorough run were still ahead. Those are the expected next
  syncs ([UPDATING.md](UPDATING.md) lists where each lands).
- **Read and left out:** per-area and per-level docs (game-specific), route and
  recording contents, asset format field tables, game captions, uncommitted work in the
  decomp tree (`tools/youtube_video` edits in progress in another session), the fork's
  source, `build/` scratch except the agent kit the largest matching wave ran on
  (re-typed into `tools/match/wavekit/`).
- **Not preserved anywhere:** the probe scripts that settled the UV-sprite row/column
  rules lived only in an ignored `build/` folder; their rules and evidence are in
  `knowledge/ps2/gs_exact.md`.
- **Found while distilling:** about 80 stale or contradictory statements in the source
  docs and tools. The list was handed to the source project, which fixed them (next
  entry); the list file was then removed from this library at the owner's request.
  The categories are kept in `knowledge/agents/docs_system.md` section 9.
