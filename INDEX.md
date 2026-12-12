# Index (open only what you need)

Sizes are lines (generated: `python3 tools/build_index.py --fix`; `tools/selfcheck.py`
fails when they drift); a doc of 300 lines is roughly 5k tokens. Grep the catalogues, do
not read them whole. Everything here was proven on **one game** (Extermination, PS2,
CodeWarrior `mwccps2` + `ee-gcc`); statuses and evidence labels inside each doc say how
far to trust a rule on another.

Starting a new game? [START_HERE.md](START_HERE.md). Short on time? Read
[knowledge/00_principles.md](knowledge/00_principles.md) (112 lines) and stop.

## By question

| Question | Doc |
|---|---|
| What order do I work in, and what will it cost? | [lessons/next_project_plan.md](knowledge/lessons/next_project_plan.md) |
| What does this machine or project still lack? | `python3 tools/doctor.py [--project <repo>]` |
| What are this disc's boot ELF, hashes, `gp`, compilers, symbols? | `python3 tools/common/pin_target.py --iso <image>` ([tools/common](tools/common/README.md)) |
| The game is unlike the first one (other compiler, symbols or debug data, no overlays, IOP modules, other archives) | [lessons/when_the_game_differs.md](knowledge/lessons/when_the_game_differs.md) |
| Where does a second game record what it confirmed or overturned? | [lessons/second_project_log.md](knowledge/lessons/second_project_log.md) |
| Which compiler built this code? | [compilers/identify_compiler.md](knowledge/compilers/identify_compiler.md) |
| How do I run 25-year-old compilers on this machine? | [compilers/toolchain_setup.md](knowledge/compilers/toolchain_setup.md) |
| This function is stuck at 9x%. What do I try? | [compilers/matching_triage.md](knowledge/compilers/matching_triage.md) |
| Is this a compiler wall? | [compilers/walls_and_overturned_walls.md](knowledge/compilers/walls_and_overturned_walls.md) |
| objdiff says 100% but the ELF differs / a number looks wrong | [decomp/metrics_and_gates.md](knowledge/decomp/metrics_and_gates.md), [decomp/linker_and_layout.md](knowledge/decomp/linker_and_layout.md) |
| A residual is only a relocation or a symbol name | [decomp/splat_and_symbols.md](knowledge/decomp/splat_and_symbols.md) |
| The game loads code at run time | [decomp/overlays.md](knowledge/decomp/overlays.md), [ps2/overlays_and_module_loading.md](knowledge/ps2/overlays_and_module_loading.md) |
| How do I prove port code is the original's behaviour? | [recomp/fidelity_method.md](knowledge/recomp/fidelity_method.md), [recomp/original_instruction_oracle.md](knowledge/recomp/original_instruction_oracle.md) |
| The port drifts from the original | [recomp/translation_patterns.md](knowledge/recomp/translation_patterns.md), [emulator/capture_recipes.md](knowledge/emulator/capture_recipes.md) |
| Floats differ in the last bit | [ps2/ee_float_model.md](knowledge/ps2/ee_float_model.md) |
| Pixels differ | [ps2/gs_exact.md](knowledge/ps2/gs_exact.md) |
| How do I get ground truth out of the original? | [emulator/capture_recipes.md](knowledge/emulator/capture_recipes.md) |
| A replay is not exact | [emulator/determinism_and_replay.md](knowledge/emulator/determinism_and_replay.md) |
| Can I cite this capture as ground truth? Two captures of the same run differ | [emulator/exactness.md](knowledge/emulator/exactness.md) |
| How should a new project record the original? | [emulator/determinism_and_replay.md](knowledge/emulator/determinism_and_replay.md) (section 0: from power-on, with the fork's own recording) |
| An emulator update: will my states and recordings survive? | [emulator/determinism_and_replay.md](knowledge/emulator/determinism_and_replay.md) (sections 0 and 14); a whole game moved across a base: [emulator/emulator_base_move.md](knowledge/emulator/emulator_base_move.md) |
| How do I crack an asset format? | [assets/re_method.md](knowledge/assets/re_method.md) |
| My exporters read emulator captures; how do I ship every asset from the player's disc alone? | [assets/disc_only_assets.md](knowledge/assets/disc_only_assets.md), `tools/assets/pipeline/setup_assets.py` |
| How do I run this with agents? | [agents/orchestration.md](knowledge/agents/orchestration.md), [agents/lane_briefs.md](knowledge/agents/lane_briefs.md) |
| Has someone already paid for this mistake? | [agents/pitfalls.md](knowledge/agents/pitfalls.md), [lessons/time_sinks.md](knowledge/lessons/time_sinks.md) |
| What may never be committed? | [agents/legal_and_safety_rules.md](knowledge/agents/legal_and_safety_rules.md) |
| When is it done? | [recomp/census_and_completion.md](knowledge/recomp/census_and_completion.md) |

## knowledge/compilers — byte matching

| Doc | Lines | Holds |
|---|---:|---|
| [identify_compiler.md](knowledge/compilers/identify_compiler.md) | 152 | `.comment`, codegen tells for mwcc vs ee-gcc, stock library recognition, per-file routing |
| [toolchain_setup.md](knowledge/compilers/toolchain_setup.md) | 233 | container image, qemu + wibo, where compilers come from, which tool runs where, container pitfalls |
| [matching_triage.md](knowledge/compilers/matching_triage.md) | 224 | pipeline checks first, then residual class → lever tables, when to permute or park |
| [mwccps2_idioms.md](knowledge/compilers/mwccps2_idioms.md) | 554 | index of every lever + the numbered idioms (stable IDs A1..A20, B12..B35) |
| [mwccps2_idioms_2.md](knowledge/compilers/mwccps2_idioms_2.md) | 148 | registers, floats, constants |
| [mwccps2_idioms_3.md](knowledge/compilers/mwccps2_idioms_3.md) | 123 | control flow, calls and prototypes, memory and scratchpad, translation units |
| [mwccps2_scheduler_model.md](knowledge/compilers/mwccps2_scheduler_model.md) | 365 | delay slots, branch-likely, register allocation, float order, switch lowering, small data, frames |
| [mwccps2_versions.md](knowledge/compilers/mwccps2_versions.md) | 179 | point releases, what differs, flags, per-file routing, version walls |
| [walls_and_overturned_walls.md](knowledge/compilers/walls_and_overturned_walls.md) | 181 | every recorded wall and what became of it; open residual classes |
| [vu0_mmi_inline_asm.md](knowledge/compilers/vu0_mmi_inline_asm.md) | 200 | code with no C form, the one-instruction-per-statement convention, assembler gotchas |
| [eegcc.md](knowledge/compilers/eegcc.md) | 263 | ee-gcc flags per stage, idioms, overturned walls, reconstructing stock library source |
| [permuter.md](knowledge/compilers/permuter.md) | 182 | setup, where it helps (register permutations), where its score misleads |
| [m2c.md](knowledge/compilers/m2c.md) | 156 | first-pass decoding, prelude approach, measured yield |

## knowledge/decomp — the build that proves it

| Doc | Lines | Holds |
|---|---:|---|
| [playbook.md](knowledge/decomp/playbook.md) | 593 | the project's own portable playbook (with a corrections note on top) |
| [pipeline.md](knowledge/decomp/pipeline.md) | 276 | disc → splat → expected objects → compile → objdiff → fill → link → gate; every fixup |
| [linker_and_layout.md](knowledge/decomp/linker_and_layout.md) | 231 | partial link, section order, rodata pinning, slot sizing, debugging a first differing byte |
| [splat_and_symbols.md](knowledge/decomp/splat_and_symbols.md) | 158 | invented and missed symbols, phantom units, naming tools, derived status table |
| [metrics_and_gates.md](knowledge/decomp/metrics_and_gates.md) | 146 | what each number means, the audits, the gate design |
| [nearmiss_mechanism.md](knowledge/decomp/nearmiss_mechanism.md) | 172 | stub and NEARMISS markers, registry, promotion, the asm-body caveat |
| [matching_waves.md](knowledge/decomp/matching_waves.md) | 300 | candidate list → agent wave → integrator guards → verify; yields per wave type |
| [tu_boundaries.md](knowledge/decomp/tu_boundaries.md) | 194 | finding translation units, `TU_STATIC`, split and merged functions |
| [overlays.md](knowledge/decomp/overlays.md) | 225 | run-time modules: container, addresses (check the header bias first), build, repack |

## knowledge/ps2 — hardware and SDK behaviour (measured on an emulator, not a console)

| Doc | Lines | Holds |
|---|---:|---|
| [ee_float_model.md](knowledge/ps2/ee_float_model.md) | 295 | COP1 and VU0 arithmetic rules, how measured, native implementation, the fused-multiply trap |
| [gs_exact.md](knowledge/ps2/gs_exact.md) | 717 | every rule of a pixel-identical software GS, labelled by evidence |
| [gs_conformance_method.md](knowledge/ps2/gs_conformance_method.md) | 536 | designing tests, capturing the reference, diagnosing differences |
| [vu1_and_packets.md](knowledge/ps2/vu1_and_packets.md) | 598 | VIF/VU1/GIF, microcode translated and proven kick by kick, draw lists |
| [display_and_fields.md](knowledge/ps2/display_and_fields.md) | 360 | read circuits, fields vs frames, presentation choices |
| [spu2_audio.md](knowledge/ps2/spu2_audio.md) | 668 | voice model, driver boundary, command-level vs waveform comparison (and what was never certified) |
| [iop_and_disc_streams.md](knowledge/ps2/iop_and_disc_streams.md) | 628 | sound driver on the host, disc reads, streams, drive timing as a replay table |
| [memory_card_and_saves.md](knowledge/ps2/memory_card_and_saves.md) | 521 | card boundary at SDK-call level, images, formatted-card pitfall |
| [movie_playback.md](knowledge/ps2/movie_playback.md) | 469 | movie path, field pacing, nothing on its own clock |
| [pad_input.md](knowledge/ps2/pad_input.md) | 480 | pad block, latency, replay alignment, host gamepads |
| [overlays_and_module_loading.md](knowledge/ps2/overlays_and_module_loading.md) | 485 | modules in a native port, dispatch keyed by (area, address) |
| [frame_timing_and_boot.md](knowledge/ps2/frame_timing_and_boot.md) | 400 | the tick, vblank and field, main loop, boot to first control |

## knowledge/recomp — the native port

| Doc | Lines | Holds |
|---|---:|---|
| [architecture.md](knowledge/recomp/architecture.md) | 454 | contracts, frame loop, single storage of original bytes, bindings, fail-stop, profiles |
| [fidelity_method.md](knowledge/recomp/fidelity_method.md) | 399 | the rules, what counts as proof, claim audits, bounded mutation |
| [original_instruction_oracle.md](knowledge/recomp/original_instruction_oracle.md) | 272 | the EE interpreter harness and how to write a reference test |
| [translation_patterns.md](knowledge/recomp/translation_patterns.md) | 280 | shape of a translation, pointers, workers, the inputs people forget |
| [tests_and_sweeps.md](knowledge/recomp/tests_and_sweeps.md) | 257 | short headless tests, sweep with baseline, no-render equality |
| [census_and_completion.md](knowledge/recomp/census_and_completion.md) | 258 | route and whole-game census, ledgers, finish-line list |
| [render_architecture.md](knowledge/recomp/render_architecture.md) | 583 | graphics contract, exact GS frame to window, rasterizer performance |
| [gs_on_gpu.md](knowledge/recomp/gs_on_gpu.md) | 471 | the exact GS model on GPU compute: design, status, limits |
| [platforms.md](knowledge/recomp/platforms.md) | 473 | per-OS layers (only macOS and iOS are real), build patterns |
| [performance.md](knowledge/recomp/performance.md) | 408 | measured costs of the port and of the pipeline, what paid, what was declined |

## knowledge/emulator — the original as an instrument

| Doc | Lines | Holds |
|---|---:|---|
| [debug_fork.md](knowledge/emulator/debug_fork.md) | 600 | what the debugging PCSX2 fork adds (exact stepping, probes, timing models, every-slot input logs, busy/gone, keep root, configuration provenance, boot-rooted recordings); setting it up (environment variables, the per-game profile with its disc check, `profile discover` and how to check its draft by hand); what a stop is in the middle of (`activity`); open limits; the firewall; where the fork lives, the test program to run first, versions, what was tested and on which platforms |
| [fork_history_lessons.md](knowledge/emulator/fork_history_lessons.md) | 202 | why a stock emulator with PINE was retired; the order to build a debugging emulator's features in; keep game knowledge and personal paths out of a tool from its first commit; what an upstream emulator update taught; build notes for macOS on Apple Silicon |
| [session_safety.md](knowledge/emulator/session_safety.md) | 379 | lock (one path for every tool), ownership, hidden windows, scratch (disposable) against the keep root (never deleted), safe cleaning commands, busy versus gone, the capture disk budget, renderer and audio rules, never-delete list |
| [capture_recipes.md](knowledge/emulator/capture_recipes.md) | 516 | stepping, per-tick tables, probes, GS and audio captures, drive and random-order recording, replaying an input log, a recording that outlives the emulator version, the fork's open gaps and how to work around them |
| [determinism_and_replay.md](knowledge/emulator/determinism_and_replay.md) | 619 | **a new project records from power-on with the fork's own recording (section 0)**; what makes a take replay exactly, which instant an input-log record belongs to, chains from New Game, the three timing models (a recording replays only under the one that made it) and what an armed probe really cost, recordings rooted at power-on that are regenerated on a newer emulator build; the library's state-rooted takes as the first project's legacy path |
| [emulator_base_move.md](knowledge/emulator/emulator_base_move.md) | 159 | moving a project to another emulator base: a whole game's states regenerated by replay (procedure, controls, the card Format and timing-model findings, every memory image checked, one copy under the old names) and the tool changes that make a move one setting (one hub, save-version check, recorded paths, process-name detection) |
| [exactness.md](knowledge/emulator/exactness.md) | 207 | what a capture of the original proves: what a hash, cycle counts and a whole end state can and cannot see, which observations change the run (memory watches, hardware-renderer GS reads) and which do not, the configuration as part of the machine (the reference configuration, the fingerprint every recording carries), states saved at awkward moments and across processes, statements the fork's audit overturned |
| [ai_guided_play.md](knowledge/emulator/ai_guided_play.md) | 379 | an agent playing the whole game: routes, scouts, checkpoint searches |
| [human_takes.md](knowledge/emulator/human_takes.md) | 143 | the user's own recordings as routes and QA |
| [video_compare.md](knowledge/emulator/video_compare.md) | 369 | side-by-side and commentary videos |

## knowledge/assets — formats, repack, mods

| Doc | Lines | Holds |
|---|---:|---|
| [re_method.md](knowledge/assets/re_method.md) | 226 | read the loader first, repack early, three levels of "byte-identical" |
| [disc_iso_udf.md](knowledge/assets/disc_iso_udf.md) | 233 | ISO9660 + UDF bridge, lossless rebuild, resize rules |
| [archives_and_tables.md](knowledge/assets/archives_and_tables.md) | 177 | containers, index tables, tables that live in code |
| [textures_clut_gs.md](knowledge/assets/textures_clut_gs.md) | 218 | uploads, swizzle, CLUTs, PNG round trip, false trails |
| [audio_formats.md](knowledge/assets/audio_formats.md) | 205 | ADPCM, banks, streams, pitch, lossless re-encode |
| [models_animation.md](knowledge/assets/models_animation.md) | 259 | VIF-packed meshes, skinning, keyframes, glTF, collision |
| [modding_pipeline.md](knowledge/assets/modding_pipeline.md) | 282 | loose files, mod packs, port exporter chains, freshness stamps |
| [disc_only_assets.md](knowledge/assets/disc_only_assets.md) | 292 | the release gate (every asset from the disc alone, on empty checkouts), what a capture supplies (four classes), capture-shaped stand-in, pinned number tables and censuses with a digest guard, original builders for run-time GS state, IRX modules from the disc, the one command |
| [cut_content_method.md](knowledge/assets/cut_content_method.md) | 175 | cataloguing cut and unused content with evidence |

## knowledge/agents — running it with LLM agents

| Doc | Lines | Holds |
|---|---:|---|
| [orchestration.md](knowledge/agents/orchestration.md) | 292 | the orchestrator role, lanes, concurrency, merge and verify, authority |
| [lane_briefs.md](knowledge/agents/lane_briefs.md) | 207 | the brief template, hard-rules block, re-measure and requeue |
| [model_tiers_and_costs.md](knowledge/agents/model_tiers_and_costs.md) | 195 | which tier for which lane (measured), token and build costs |
| [pitfalls.md](knowledge/agents/pitfalls.md) | 264 | ~95 symptom → cause → rule rows |
| [docs_system.md](knowledge/agents/docs_system.md) | 205 | hand-off, index, progress, findings, registries; what bloated |
| [memory_lessons.md](knowledge/agents/memory_lessons.md) | 187 | standing decisions distilled; the day-one question list |
| [legal_and_safety_rules.md](knowledge/agents/legal_and_safety_rules.md) | 249 | the hard rules, generalized |
| [parallel_git.md](knowledge/agents/parallel_git.md) | 147 | shared index race, worktrees, staged-index builds |

## knowledge/lessons — the retrospective

| Doc | Lines | Holds |
|---|---:|---|
| [retrospective.md](knowledge/lessons/retrospective.md) | 346 | phases, dates, measures of the first project |
| [time_sinks.md](knowledge/lessons/time_sinks.md) | 438 | what wasted the most time, ranked, with evidence |
| [what_paid_off.md](knowledge/lessons/what_paid_off.md) | 435 | the highest-leverage investments and how early they could be made, including how an exactness audit found what passing tests had missed (section 19) |
| [next_project_plan.md](knowledge/lessons/next_project_plan.md) | 290 | phases with gates, day-one decisions, effort estimate |
| [open_questions.md](knowledge/lessons/open_questions.md) | 230 | what was never resolved or measured; contradictions in the record |
| [when_the_game_differs.md](knowledge/lessons/when_the_game_differs.md) | 181 | another compiler, symbols or debug data, no run-time modules, IOP modules, other archives, other regions: what transfers and what to build |
| [second_project_log.md](knowledge/lessons/second_project_log.md) | 62 | template: rules confirmed and overturned, first run of each tool, on the second game |

## tools/ — our own scripts (each folder README has a per-file status table)

| Folder | For | README |
|---|---|---|
| `tools/common` | the `ps2project.toml` loader every tool uses; `pin_target.py` (characterize a disc's boot ELF on day one) | [README](tools/common/README.md) |
| `tools/decomp` | build, expected objects, fill, link, pinning, provenance audit, gate, naming | [README](tools/decomp/README.md) |
| `tools/overlay` | run-time module extract, split, compile, fill, link, repack | [README](tools/overlay/README.md) |
| `tools/match` | wave pipeline, integrator, jump-table prep, scratchpad tools, workflow templates, permuter and m2c support | [README](tools/match/README.md) |
| `tools/emulator` | session driver for the fork, states, recorders, guided-run framework | [README](tools/emulator/README.md) |
| `tools/oracle` | the EE interpreter core, self-test, example reference tests | [README](tools/oracle/README.md) |
| `tools/eefloat` | float model, its tests, measurement and fit scripts | [README](tools/eefloat/README.md) |
| `tools/testing` | quick/full mode, quiet output, sweep, claim audit, census tools, the open() logger for required-file lists | [README](tools/testing/README.md) |
| `tools/gs` | GS conformance suite, dump parsers, VRAM layout, VU disassembler, a reference VU1 machine | [README](tools/gs/README.md) |
| `tools/audio` | SPU2 capture, alignment and stage comparison | [README](tools/audio/README.md) |
| `tools/macos` | Info.plist template and a Python sign-and-notarize helper for a macOS app bundle | [README](tools/macos/README.md) |
| `tools/iop` | drive-timing recorders, stream and module exporters, IOP images from the disc's IRX modules | [README](tools/iop/README.md) |
| `tools/services` | memory card images, movie and pad exporters, start saves | [README](tools/services/README.md) |
| `tools/repack` | ISO/UDF, deltas, PNG, archive/table/stream repack, mod packs | [README](tools/repack/README.md) |
| `tools/assets` | CLUT and texture tools, audio export, model/anim/collision exporters, freshness, the one-command disc-only setup and its recipe composer | [README](tools/assets/README.md) |
| `tools/video` | comparison and commentary video pipeline (the run video from the emulator or recorded from the port) | [README](tools/video/README.md) |
| `tools/agents` | leak guard, checked remover, shared lock, worktree linker, conflict resolver, wave templates | [README](tools/agents/README.md) |
| `tools/new_project.py`, `install_skills.py`, `sync_sources.py`, `selfcheck.py` | scaffold a repo, install skills, find what the source projects changed, check the library | docstrings |
| `tools/doctor.py`, `build_index.py` | report what a machine or project lacks for a new game (installs nothing); keep this index's counts and lists equal to the tree | docstrings |
| `tests/` | the library's own unit tests and the scaffold smoke that CI runs on macOS, Linux and Windows | [README](tests/README.md) |

## runtime/ — clean-room port code to copy

| Folder | Holds | README |
|---|---|---|
| `runtime/gs`, `gfx`, `platform`, `include` | exact software GS rasterizer, GPU-GS code, Metal backend, windowing layers, contracts | [README_GRAPHICS](runtime/README_GRAPHICS.md) |
| `runtime/eefloat` | bit-exact EE FPU / VU0 arithmetic header, host-lane fast path | [README](runtime/eefloat/README.md) |
| `runtime/audio`, `core` | audio output backends, SPU2 DSP and reverb, frame loop, scene cores, services | [README_SERVICES](runtime/README_SERVICES.md) |

## templates/ and skills

- `templates/project/` — `CLAUDE.md` for the decomp and the port, `.gitignore`s, docs skeletons.
- `templates/config/` — `ps2project.toml`, the emulator fork's per-game profile (placeholder addresses), splat yaml, linker script skeleton, objdiff config, toolchain image files, the port Makefile as reference ([README](templates/config/README.md)).
- `templates/skills/orchestrator/` — the per-project orchestrator skill.
- `templates/briefs/` — eight lane briefs with the hard-rules block embedded.
- `.claude/skills/` — library skills (`ps2-recomp-library`, `ps2-new-project`, `ps2-byte-matching`, `ps2-port-fidelity`, `ps2-capture-original`, `ps2-library-contribute`, `ps2-library-sync`); install with `tools/install_skills.py`.
- `examples/` — a filled-in [`ps2project.toml`](examples/extermination.ps2project.toml). (What an end-of-project doc audit finds: [knowledge/agents/docs_system.md](knowledge/agents/docs_system.md) section 9.)
- [UPDATING.md](UPDATING.md), [SYNC_LOG.md](SYNC_LOG.md), `sync_state.toml` — absorbing new commits from the source projects.
- [PLATFORMS.md](PLATFORMS.md) — what runs on macOS, Linux and Windows, and what CI proves.
- [AGENTS.md](AGENTS.md) — the short entry for agents that do not read `CLAUDE.md`.
- [USING.md](USING.md) — wiring a game project to the library, what it costs in tokens, how lessons come back.

Rules for writing here: [AUTHORING_RULES.md](AUTHORING_RULES.md). Where everything came
from: [PROVENANCE.md](PROVENANCE.md).
