# The plan for the next PS2 game: order of work, gates, decisions, effort

Use this when you start a new PS2 matching decomp + native port and need the order of
work, what to copy from this library first, which decisions to get from the user on day
one, what can run in parallel, and an honest effort estimate. It is derived from
[retrospective.md](retrospective.md), [time_sinks.md](time_sinks.md) and
[what_paid_off.md](what_paid_off.md); it is a **project convention**, proven on one game
and **untested on a second**.

The one-sentence version: build the things that execute the original (the byte-identical
link, the oracle, the debugging emulator, continuous recordings) *before* the things that
imitate it (the port), and measure progress against the whole game from the first week.

## 1. What transfers and what does not

| Area | Transfers | Where | Caveat |
|---|---|---|---|
| Build/link pipeline, gates, guards, derived status | fully for CodeWarrior + ee-gcc targets | `../decomp/`, `../../tools/decomp` | splitter config, linker script and symbol list are per game |
| Compiler idioms and wall triage | per compiler **and point release** | `../compilers/` | a different compiler family starts its own catalogue; the method (controlled experiments, corpus grep) transfers |
| NEARMISS mechanism, integrator, wave scripts | fully | `../decomp/`, `../../tools/match` | third-party tools (m2c, permuter, objdiff) are fetched, not copied |
| Overlay / run-time module build | method; the container format is per game | `../../tools/overlay` | Extermination's overlay header is one studio's format |
| Original-instruction oracle, EE interpreter, float model | fully | `../../tools/oracle`, `../../tools/eefloat`, `../ps2/` | hooks and captured-RAM layout are per game |
| Debugging emulator fork, session tools, recording and replay | fully | `../emulator/`, `../../tools/emulator` | needs the game's profile file (main-loop top, loop counter, pad word and latency, RNG state: the fork's `profile discover` drafts it, then check every value by hand), the user's BIOS folder, one emulator configuration (the fork's reference configuration unless the game needs otherwise; its fingerprint stored with every capture) and a durable keep root for recordings; prove the install first with the fork's own tests on its generated test program (no game needed); record from power-on with the fork's own boot-rooted recording from the first day and regenerate the chain after every emulator update (a replay from boot is long; states along it are accelerators). Our session driver follows the fork's client at 0.8.0 (plus the 0.10.0 configuration fingerprint) and ran against the 0.11.0 emulator on a BIOS boot only; our recorders make state-rooted takes (the first project's legacy path) and were not run since that adaptation |
| Exact GS rasterizer, conformance harness, backends, audio output | fully | `../../runtime`, `../../tools/gs` | exact speed work was only started on one machine class |
| VU1 / VIF / GIF / SPU2 / IOP / card / pad behaviour notes | as hardware/SDK facts | `../ps2/` | which microcode programs and drivers a game ships is per game |
| Port method (frame machine first, canonical storage, fail-stop, profiles) | fully | `../recomp/` | the code that binds a game's owners is per game |
| Agent process (orchestrator, briefs, tiers, hard rules, pitfalls) | fully | `../agents/`, `../../templates`, `../../.claude/skills` | model tiers must be re-measured when models change |
| Asset format RE **method**, disc/ISO rebuild, repack pattern | method | `../assets/`, `../../tools/repack`, `../../tools/assets` | **formats do not transfer** unless the engine is shared |
| Engine reverse engineering (subsystems, structs, scripts, AI) | **does not transfer** | - | this is the irreducible game-specific work |
| Route knowledge, recordings, scripted play | **does not transfer** | - | the driver and the method do (`../emulator/`) |

## 2. Day-one decisions to get from the user

Ask these before any code. Each was decided late in the first project and cost rework
(dates in [time_sinks.md](time_sinks.md#11-user-decisions-made-late)).

1. **Scope and finish line.** The whole game from New Game through the credits and the
   clear save, or less? Which platforms and front end are in scope now?
2. **Evidence bar.** "The original code is the oracle": reproduce what the code does,
   including its tick rate; do not reproduce hardware timing (disc, slowdown, CRT) by
   default; recorded I/O timing is a comparison-only aid. Confirm or change.
3. **Profiles.** Is the measured picture the exact GS framebuffer ("Original"), with
   improvements as switches over the same logic ("Enhanced")? How interlaced fields are
   presented can wait, but say that it is open.
4. **Legal posture.** Nothing disc-derived committed; no instruction text in comments or
   docs; what licence the port aims at (this decides whether any GPL code may be linked);
   emulator fork kept separate behind a firewall; which documentation is a permitted
   source (ask the owner; do not infer it: the first project lost six weeks on a
   subsystem to an inferred ban on console SDK manuals, [time_sinks.md](time_sinks.md));
   whether repositories are public.
5. **Assembly bodies.** Functions with no C form (coprocessor macro code, interrupt
   masking, multimedia-instruction library routines, start-up code): generated locally at
   build time from the user's own binary, or committed as inline assembly? The first
   project committed them, found 556 such files in a public repository on day 125, and
   left the question open.
6. **Near-miss C.** May readable C that is body-correct but not byte-identical be
   committed outside the link? (Yes in the first project, from day 40.) Which spellings
   are acceptable only because they match (the "honesty rule")? Is one-instruction inline
   assembly allowed inside otherwise-C functions for coprocessor macro code?
7. **Compilers.** Which point releases of the game compiler can be obtained, and how much
   effort is the exact shipped release worth? (Never obtained in the first project; see
   [open_questions.md](open_questions.md).)
8. **Recordings.** Will the user record their own play on the original, and when? Keep
   every recording? Continuous runs only? For the scripted run: what it must collect,
   where it ends, whether story scenes play out, visible or headless.
9. **Emulator permissions.** Save slots, memory-card files, renderer changes during
   capture jobs, audio capture, windows on screen.
10. **Tests.** Headless always; about 10 seconds by default; long sweeps only at
    milestones.
11. **Compute.** How many heavy jobs at once, how to pause, which model tier for which
    lane type, what the orchestrator may decide alone, that pushes always need the user.
12. **Deletion and artifacts.** What is never deleted (references, recordings, user
    files); absolute paths only.
13. **Docs.** One short hand-off that is replaced, an index, obsolete docs deleted.
14. **Third-party recompilers and other projects' code.** In or out (out in the first
    project, for licence and exactness reasons).

Record the answers in the project's instruction file (`../../templates/project`).

## 3. Phases, with entry and exit gates

Phases 1 to 5 start in the first week and run in parallel. No phase's exit gate is a
percentage of compiled units.

### Phase 0. Target identity and project skeleton (day 1)

- **Do.** Pin serial, hashes, size, load address, entry, `gp`. Read the compiler
  signature; look for debug sections and a symbol table; identify the second compiler in
  the SDK region by its codegen; find how run-time code is loaded (overlays, modules).
  Create both repos from `../../templates/project` with the hard rules, `.gitignore`,
  the leak guard and `ps2project.toml` (`../../examples`).
- **Exit gate.** Target identity written down; the decisions of section 2 recorded; the
  leak guard runs in the pre-commit scan; nothing disc-derived is tracked.
- **Why first.** Symbols present or absent, and which compilers, decide the whole
  matching budget (section 5).

### Phase 1. Pipeline, gate, and the pipeline audit (days 1-5)

- **Do.** Splitter, expected objects, toolchain container, link with assembly fill,
  run-time modules, one-command gate, a source unit for every function (C or stub), a
  status table *derived* from the build. Then, before any wave, the audit the first
  project ran on day 67: expected-object coverage equals the unit count; invented and
  missed symbols; flags reaching every stage; clean-build identity; size guard; "a
  compiled object supplies only `.text` unless its data is pinned"; provenance of every
  linked object; one definition of the expected object; stub markers on line 1.
- **Copy.** `../../tools/decomp`, `../../tools/overlay`, `../decomp/playbook.md`.
- **Exit gate.** Boot ELF and all run-time modules byte-identical from a *clean* build;
  one trivial function at 100% that the linker really takes from compiled C; the metric
  script reports byte-matched, near-miss and stub counts against the whole population;
  incremental build under 10 seconds for one unit.
- **Do not.** Count inline-assembly bodies as matched units, ever.

### Phase 2. The original as a scriptable reference (week 1, parallel)

- **Do.** Configure the debugging emulator for the game: draft the profile with the
  fork's `profile discover`, then its `profile verify`, then by hand what verify cannot
  decide (the main-loop top, the frame counter, the pad block, the RNG state);
  settle the emulator configuration captures run under; start the project's one
  boot-rooted recording at power-on (the fork's recorder; states at the loop top with a
  known field phase are saved along it as accelerators). Get the user to record a
  continuous play of the first hour as soon as a take of that chain regenerates
  identically. Run coverage probes over every
  take: the executed-function list is the matching priority list and the port's first
  census.
- **Copy.** `../emulator/`, `../../tools/emulator`, the capture skill in `../../.claude/skills`.
- **Exit gate.** The boot-rooted chain through the first area regenerates `identical`
  twice (also under host load);
  each take carries inputs, RNG state, clock, card and I/O timing; a RAM snapshot set
  exists for the oracle; the per-frame call order of the main loop is measured.
- **Why now.** Sink 4: this arrived on day 141 and everything before it was re-recorded.

### Phase 3. The oracle (week 1-2, parallel)

- **Do.** Bring up the EE interpreter and the float model on one snapshot; write the
  first oracle for a pure function, then for a function with callbacks (hooks), then a
  whole per-frame stage. Keep the "every written byte is compared" guard.
- **Copy.** `../../tools/oracle`, `../../tools/eefloat`, `../recomp/`.
- **Exit gate.** An oracle runs an original function unmodified over captured RAM in
  seconds and fails when a translation is perturbed.
- **Use it immediately** on NEARMISS bodies of executed functions (phase 4), not only on
  port code.

### Phase 4. Matching at scale (weeks 1-N, parallel)

- **Do.** Per-file compiler routing from day 1 with every obtainable point release; the
  SDK lane by reconstructing stock library source; decompiler-assisted first drafts,
  idiom waves, a server-side integrator, NEARMISS from the first wave. Order the queue by
  the executed-function list: boot, main loop and frame machine, the player stage, then
  by area in route order. Re-test parked classes on a schedule; write walls as mechanisms.
- **Copy.** `../compilers/`, `../../tools/match`, the matching skill in `../../.claude/skills`.
- **Exit gates (two, reported separately).** (a) *Readable*: every executed function has
  C (matched or NEARMISS) and every NEARMISS body on the executed list passes an oracle.
  (b) *Matched*: the byte-matched share of the whole population, with the remaining
  near-misses classified by residual.
- **Not a gate.** 100% matched before the port starts. The first project's port needed
  correct C, not the last percent; what the last percent was worth to the port was never
  measured ([open_questions.md](open_questions.md)).

### Phase 5. Asset formats and the repacker (weeks 1-4, parallel, low priority lanes)

- **Do.** Decode containers from the loader code and live RAM; write each extractor with
  its inverse; prove byte-identical round trips; then the disc image; then a source-built
  disc. Exporters for the port are build steps with recorded recipes and freshness stamps.
- **Copy.** `../assets/`, `../../tools/repack`, `../../tools/assets` (as `reference`).
- **Exit gate.** Loose files to byte-identical containers and disc; every port asset is
  produced from the user's disc alone by a recorded command. Write exporters so from
  the first one: a capture may verify, never feed bytes (the first project converted
  120 capture-dependent steps in one late day of lanes; [../assets/disc_only_assets.md](../assets/disc_only_assets.md)).
  The release gate itself (the whole generated recipe on empty checkouts, the
  required-file list from an open() log) is run before each release.

### Phase 6. Port foundation (entry: phases 1-3 done; frame-machine functions are C)

- **Do.** Platform shell and backends, the exact GS model with its conformance run, the
  float header, the module loader, one canonical storage per original global block, the
  scene coordinator and actor pool as translations of the measured frame machine,
  fail-stop bindings for every worker that is not yet translated, headless test mode,
  a state-only mode that skips picture work. Design every host for all areas.
- **Copy.** `../../runtime`, `../../tools/gs`, `../recomp/`, the fidelity skill.
- **Exit gate.** New Game to first control replays tick-exact against the recording; the
  picture is bit-exact at reference points; no live behaviour without an oracle or a
  capture; the census of the first area lists zero stand-ins.

### Phase 7. Areas in route order, on continuous recordings

- **Do, per area.** Census delta (what this area executes that is not yet live), translate
  with oracles in parallel lanes, bind once ("one owner per original function"), extend
  the chain replay from the title, extend the scripted run on the original. Record I/O
  timing with every take. Run the chain from the title after every merge batch.
- **Exit gate, per area.** The chain from the title is exact through the area with
  drawing off, and runs once with drawing on; executed functions of the area: zero
  missing, zero unverified.
- **Parallelism.** One worktree per lane, disjoint files, about three heavy lanes, one
  emulator user at a time, staggered gates (`../agents/`).

### Phase 8. Whole-game closure

- **Do.** Whole-game census (reachable / executed / ported); the list of ported functions
  that no recording executed; fail-stop finders (every start card, every door, every save
  point, the arsenal, scene skips, death and load); short captures of rare states; the
  user's own thorough run through the port.
- **Exit gate.** Both runs replay exact from the title; census gap lists empty; the test
  sweep green with an empty baseline; the disc rebuilt from source equals the original.

### Phase 9. Performance, platforms, Enhanced (after closure)

Exactness is never traded; measure CPU, energy, memory and load time before choosing
levers (`../recomp/`, [open_questions.md](open_questions.md)).

## 4. What runs in parallel

| Week | Lane A (decomp) | Lane B (reference) | Lane C (assets) | Lane D (port) | User |
|---|---|---|---|---|---|
| 1 | phases 0-1, pipeline audit | emulator addresses, base states, recorder | archive extractor + inverse | platform shell, GS model conformance | decisions; first recorded hour |
| 2-3 | SDK lane; boot / main loop / player stage | coverage census; frame order trace; oracle bring-up | textures, models, audio from the loader side | float header, module loader, storage | review metrics; more takes |
| 4+ | waves in executed order; NEARMISS + oracle | scripted run extends; I/O timing tables | exporters as build steps; repacker | coordinator; first control exact; then areas | takes per area; open decisions |
| closure | near-miss residue by class | rare-state captures | source-built disc | finders, census lists | thorough run |

Rules for parallel work that the first project paid for are in `../agents/pitfalls.md`
and `../agents/parallel_git.md`.

## 5. Effort relative to the first project (estimate, with assumptions)

The first project: 71 dates with commits over 198 calendar days, heavy agent parallelism
from day 124, about 2,950 boot functions plus 19 run-time modules, a 1.5 MB boot ELF, no
symbols, two compilers, 48 VU1 microcode programs, 19 areas, 3 h 15 min of scripted
play [retrospective.md; decomp `CLAUDE.md` "Target identity"; git-d 05-25].

**No second project exists, so every figure below is an estimate.**

| Work | First project (dates) | Next, same compiler family, no symbols, similar size | Why |
|---|---:|---|---|
| Skeleton, pipeline, gate | ~3 | ~3 | already fast; add the audit up front |
| Pipeline audit as a separate phase | 5 | ~1 | the checks are tools now |
| First port from notes | 5 + 1 of audits | 0 | not done |
| Matching, including parked-wall time | ~16 + an uncommitted session | about half | guards from day 1, idioms known, per-file compilers, executed-first order |
| Engine and asset reverse engineering | ~8 | about the same | game-specific |
| Fidelity foundation (oracle, coordinator, GS, floats) | 14 | about half | tools and runtime exist; binding is per game |
| Reference rebuild (emulator, repacker, timing, performance) | 15 | about a third | emulator and timing method exist; formats are per game |
| Areas, recordings, scripted run | ~14 | about the same per area | game-specific; faster only through cadence |
| Closure | ~4 | about the same | game-specific |

Summed, that is roughly **half to two thirds of the first project's dates** for a game of
similar size on the same compiler family. The larger saving is calendar time: essentially
all of the final port was produced in the last 75 calendar days, once the oracle, the
emulator and continuous recordings existed [retrospective.md §1]. A project that starts in
that mode could plausibly finish in about half the calendar time. **Unverified.**

What moves the estimate:

| Factor | Effect |
|---|---|
| Debug symbols or a symbol table present | matching effort drops sharply; function and file boundaries are given (the first project had neither) |
| Same compiler family (CodeWarrior 2.x for game code, ee-gcc for the SDK) | the idiom catalogue applies; otherwise budget a discovery phase like the first project's first two months |
| The exact shipped compiler release obtainable | removes a residue the first project never cleared (about 17-37 near-misses on one helper-call pattern alone) |
| Game size (functions, areas, run-time modules) | area work scales about linearly |
| Shared engine or SDK version with a known game | asset formats and whole subsystems may transfer |
| Custom microcode and drivers (VU1 programs, IOP modules) | each custom program is translation work; stock ones are recognizable |
| User availability | recordings and decisions gated the first project more than once |
| Compute plan and machine | the first project paused for limits on 10-04 and 11-04; concurrency was capped at about three heavy lanes |
| Model generation | tier choices must be re-measured; the first project's A/B is in `../agents/model_tiers_and_costs.md` |

## 6. Standing rules to copy on day 1

1. A label is not evidence (`../00_principles.md`).
2. Walls are mechanisms with preconditions; grep the matched corpus first.
3. Count only what the linker took from compiled C; report against the whole population.
4. Clean builds on a schedule; a skipped gate is a failed gate.
5. Missing port workers fail-stop; no stand-ins; no second copy of original state.
6. One continuous recording beats many cards; cards are fixtures.
7. Record I/O timing with every recording; compare code, not hardware.
8. One emulator user at a time; never stop what you did not start.
9. Short hand-off, index, digest briefs, quiet tools, lanes hand back near 250k context.
10. Lessons go into files in the same session, and stale ones are deleted.

## Sources

- this folder: `retrospective.md`, `time_sinks.md`, `what_paid_off.md` and the sources
  they list
- decomp repo: `docs/PS2_DECOMP_PLAYBOOK.md` (section 9, "Suggested order of attack"),
  `docs/PIPELINE_PERF.md`, `.claude/skills/orchestrator/SKILL.md`, `CLAUDE.md`,
  `docs/HANDOFF.md`
- port repo: `CLAUDE.md`, `docs/FIRST_LEVEL_AUDIT.md`, `docs/SCENE_COORDINATOR_DESIGN.md`
  (section 10), `docs/FINISH_LINE.md`
- project memory: the dated decision files (first-level-fidelity-priority,
  nearmiss-readable-c, asm-bodies-decision, port-two-profiles,
  faithful-experience-not-hardware, continuous-runs, human-play-recording,
  guided-run-rules, no-long-tests-by-default, efficiency-and-model-tiers,
  orchestrator-authority, no-ps2recomp, vu0-inline-asm-approved)
- port `docs/DISC_ONLY.md` ("The one command"); decomp `docs/LIBRARY_INBOX.md` (2026-12-07)
