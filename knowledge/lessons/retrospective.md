# Retrospective: how the first project actually went (phases, dates, measures)

Use this when you plan a new PS2 decomp + native port and want to know what order things
really happened in, what each phase cost, and when each capability arrived compared with
when it was needed. It is the evidence base for [time_sinks.md](time_sinks.md),
[what_paid_off.md](what_paid_off.md) and [next_project_plan.md](next_project_plan.md).

All facts are about one project (Extermination, PS2, a blind matching decomp with
Metrowerks `mwccps2` game code and `ee-gcc` SDK code, plus a clean-room native port).
They are a history, not rules; the rules drawn from them are in the three docs above.

## How to read the evidence tags

| Tag | Source |
|---|---|
| [git-d] | decomp repo, `git log --reverse --date=short --pretty='%ad %h %s'` (1,149 commits, 2026-05-22 .. 2026-12-05) |
| [git-p] | port repo, same command (1,230 commits, 2026-06-02 .. 2026-11-20) |
| [PROGRESS §x] | decomp `docs/PROGRESS.md`, section heading x |
| [HH §x] | decomp `docs/HANDOFF_HISTORY.md`, section x |
| [HANDOFF] | decomp `docs/HANDOFF.md` |
| [PERF §n] | decomp `docs/PIPELINE_PERF.md`, section n |
| [SKILL §n] | decomp `.claude/skills/orchestrator/SKILL.md`, section n |
| [PLAYBOOK §n] | decomp `docs/PS2_DECOMP_PLAYBOOK.md` |
| [AUDIT §n] | port `docs/FIRST_LEVEL_AUDIT.md` |
| [mem:name] | project memory file `name.md` |

Limits of the record (read before quoting any number):

- **Dates are commit dates.** A day in the log is not one person-day: from September on,
  several agent lanes ran in parallel and merged on the same date. The log has 71 distinct
  dates with a commit in either repo over 198 calendar days [git-d, git-p].
- **No time sheet exists.** Hours, and LLM cost outside one 14-day window, were never
  measured (see [open_questions.md](open_questions.md)).
- **"Session" is not a unit.** Sessions s1..s80 fall between 2026-05-22 and 2026-06-13;
  s81..s87 cover 2026-06-18 to late September [git-d subjects; PROGRESS headings]. After
  s87 the docs name chains (C3..C11), then lanes (GUIDED-n, PORT-x, FIN-x, MATCH-n).
- Two gaps have no commits in either repo and no account in the docs:
  2026-07-02 .. 07-27 and 2026-08-02 .. 09-20.

## 1. The shape of the whole project

| Phase | Dates | Dates with commits | Commits (decomp / port) | Main output |
|---|---|---:|---:|---|
| A. Bootstrap, asset tools, bulk "matches" | 05-22 .. 06-03 | 8 | 141 / 2 | byte-identical boot ELF (day 2), 19/19 overlays (day 3), extractors, glTF |
| B. Engine RE + first port | 06-09 .. 06-13 | 5 | 137 / 95 | a playable but largely invented port; format docs |
| C. Matching at scale | 06-19 .. 07-01 | 9 | 178 / 0 | per-file compilers, m2c + permuter pipeline, NEARMISS |
| D. Pipeline audit | 07-28 .. 08-01 | 5 | 83 / 34 | 7 input defects fixed, 242 matches, playbook, port claim audit |
| E. Fidelity restart (first level) | 09-21 .. 10-04 | 14 | 112 / 282 | oracles, scene coordinator, census, exact GS model |
| F. Tools and reference rebuild | 10-07 .. 10-21 | 15 | 101 / 147 | emulator fork, repacker, GS frame live, performance, save/load |
| G. Matching wave + route to the mid game | 10-27 .. 11-04 | 8 | 127 / 385 | 99.97% of compiled units, first boss, human takes |
| H. Orchestrated finish | 11-16 .. 11-21 | 6 | 268 / 285 | guided full run, all areas, whole-game census, finish-line lanes |
| I. Video tooling | 12-05 | 1 | 2 / 0 | run-video tools |

Counts: a Python tally of the two logs by date range (this library's authoring pass).

Calendar position of the turning points (day 1 = 2026-05-22):

| Day | Date | Event | Source |
|---:|---|---|---|
| 1 | 05-22 | asset extractors; splat + objdiff + container; first 100% function | [git-d] |
| 2 | 05-23 | rebuilt boot ELF byte-identical; ISO repack of the rebuilt ELF | [git-d] |
| 3 | 05-24 | overlay pipeline, 19/19 byte-identical | [git-d] |
| 11 | 06-01 | one-command gate (`verify_all`) | [git-d] |
| 13 | 06-03 | a source unit (C or stub) for every function | [git-d] |
| 12-23 | 06-02 .. 06-13 | first port: 97 commits | [git-p] |
| 28 | 06-18 | repo moved out of cloud sync after build files were evicted | [PROGRESS "PIPELINE VERIFIED"] |
| 29-30 | 06-19/20 | ee-gcc SDK compiler, permuter, m2c pipeline committed | [git-d; PROGRESS "Current status"] |
| 31 | 06-21 | a second compiler point release selected per file | [git-d] |
| 40 | 06-30 | NEARMISS mechanism | [git-d] |
| 70 | 07-30 | portable playbook written; a "dead" function class reopened | [git-d] |
| 71 | 07-31 | port claim audit, 5 rounds | [git-p] |
| 124 | 09-22 | frame-exact emulator session tool; 87 oracle test files; first-level audit | [git-d; git-p file-add dates] |
| 125 | 09-23 | route capture + function census; EE float model; two profiles; leak guard | [git-d; git-p] |
| 130 | 09-28 | GS conformance harness and clean-room GS rasterizer | [git-d; git-p] |
| 140 | 10-08 | lossless disc repacker and source-built disc; exact GS frame merged | [git-d; git-p] |
| 141 | 10-09 | debugging emulator fork in use; old emulator retired next day | [git-d; HH 2026-10-09/10] |
| 159-160 | 10-27/28 | one-agent-per-function matching wave; first multi-area goal reached | [git-d; HH] |
| 162 | 10-30 | New Game exact through the first boss | [git-d] |
| 164 | 11-01 | a person's play recorded on the original and replayed in the port | [git-d; git-p] |
| 179 | 11-16 | pipeline costs measured; orchestrator skill; incremental builds | [git-d; PERF] |
| 180 | 11-17 | guided full run complete (79 takes, 3:14:33) | [HANDOFF] |
| 181 | 11-18 | whole-game census; all areas live | [git-d; git-p] |
| 182 | 11-19 | whole guided run plays exact in the port from the title | [git-d] |
| 183 | 11-20 | finish-line lanes merged; disc rebuilt from source, SHA-256 equal | [HANDOFF] |

The two capabilities the port's correctness finally rested on, an **oracle that executes
original instructions** and a **deterministic, scriptable emulator**, arrived on days 124
and 141 of 198. Continuous recordings arrived on day 164. Everything in phases E to H was
done in the last 75 calendar days.

## 2. Matched-code measures over time (and what each one counted)

The project used four different measures under similar names. Never compare across rows
without reading the "counts" column. (Rules: `../decomp/` metrics and gates.)

| Date | Figure | Counts | Source |
|---|---|---|---|
| 05-23 | "839 matched"; boot ELF 100% identical | units at objdiff 100%, most of them whole-function inline assembly (`.word`/asm bodies), not C | [git-d subjects 05-23] |
| 05-25 | matched-code 95.71%; 92.53% functions | same object metric | [git-d] |
| 06-10 (block updated s82) | matched_code 96.48%, 1345/1441 units; **779 readable / 654 word / 1524 undecompiled** of 2,957 rows | first honest split: 26% readable C | [PROGRESS "Current status (2026-06-10)"] |
| 06-18 | 96.23%, 1252/1348 | object metric after the relocation | [PROGRESS "PIPELINE VERIFIED"] |
| 06-25 | 97.74%, 1668/1764 units; ~502 functions converted to readable matched C in the session | object metric | [PROGRESS "s84 update"] |
| 07-29 | 98.31%, 1830/1926; readable C 2684/2953 (90.9%), 758 of them NEARMISS; 269 stubs | readable = matched + near-miss | [PROGRESS "Update — s85"] |
| 07-31 | 98.66%; 2042 byte-matched; 783 NEARMISS; 128 stubs | | [PROGRESS "s85 FINAL"] |
| 08-01 | 2048 byte-matched = **69.4% of 2,953**; 792 NEARMISS; 15 stubs; "matched_code 98.79%" | first statement against the whole population | [PROGRESS "s86 update"] |
| 09-22 | 2052/2953 at objdiff 100% (69.5%); 212 of those on assembly-fallback lists | object match is not "linked from C" | [PROGRESS "2026-09-22 UTC"] |
| 09-23 | 2149/2210 units, 98.60% | fresh full build | [decomp CLAUDE.md "Verification toolkit"] |
| 10-21 | 2245/2249 units, 99.32% | | [mem:side-lanes] |
| 10-28 | 2762/2764 units, 99.97%; provenance audit clean; 185 NEARMISS + 53 companions left | compiled units; NEARMISS excluded | [HANDOFF "Standing facts"; mem:matching-wave-end-2026-10-28] |
| 11-16 | 2775/2777 units, 99.97% | | [PERF §3 P4] |
| 11-17 | 2816/2818 units (the last fresh count recorded) | compiled units; commit `55fd86fa` | [decomp CLAUDE.md "Verification toolkit", as corrected 2026-12-05] |
| 12-05 | function table: 2731 readable, 127 nearmiss, 82 word, 9 undecompiled, 6 merged, 2 local data of 2,957 rows | per-function status, derived | [MATCHING_REFERENCE correction note] |
| 11-17 | 175 NEARMISS units left (127 boot, 37 companions of asm-bodied units, 11 overlay) | by residual class | decomp `docs/fanout/NEARMISS_CENSUS.md` |

Reading it honestly: the headline percentage was above 95% from day 4 onward and says
almost nothing. The numbers that moved were *readable C* (26% around day 28, 91% on day 69,
99.5% on day 72) and *byte-matched C against the whole population* (69% on day 72; about
94% at the end by the arithmetic (2953 - 127 - 37) / 2953, an **unverified estimate**: the
docs never restate the whole-population figure after 2026-09-22).

Final compiler routing in the source tree (grep of first-line directives at commit
61be81f3): 2,132 files on the second CodeWarrior point release, 679 on ee-gcc, 2 on a
third CodeWarrior release, 2 naming the default. The "pinned default" compiler chosen on
day 1 ended up compiling almost nothing.

## 3. Phase A (05-22 .. 06-03): bootstrap, asset tools, bulk "matches"

- **Goal.** Characterize the target, extract assets, stand up the matching loop.
- **Done.** Day 1: archive, sound-bank, stream, texture and model extractors (24 commits)
  and the splat + objdiff + container pipeline with one 100% function. Day 2: 137 syscall
  stubs and several hundred leaves "matched", most as inline assembly; a partial-link
  pipeline; byte-identical boot ELF. Day 3: overlay format and 19/19 overlays. Days 3-6:
  skeleton, animation and texture-colour RE; glTF export. Day 11: the gate. Day 13: a
  stub for every function, a function index and a subsystem map. [git-d]
- **Cost.** 8 dates, 141 commits. Texture colour took from day 1 to 06-09 and at least
  eight commits that record a wrong or negative conclusion (for example a day-1 commit
  concluding the textures have no palette); the bind pose took four days and three
  reclassifications of the same file type. Both were settled by reading live emulator RAM
  and the draw path, not by more file analysis. [git-d subjects 05-22 .. 06-09]
- **Learned.** (1) The byte-identical link with assembly fill is cheap and can exist on
  day 2. (2) "Matched via inline assembly" is not decompilation: 654 "word" units still
  had to be decompiled later, and the committed assembly bodies became a legal problem
  (section 12). (3) Asset formats are decoded fastest from the engine side.

## 4. Phase B (06-09 .. 06-13): engine RE and the first port

- **Goal.** A native window that plays real scenes, built from reverse-engineering notes.
- **Done.** 95 port commits in five dates: renderer, audio, input, player, camera, doors,
  enemies, weapons, HUD, each described as engine-true or decoded. On the decomp side 137
  commits, mostly findings (a 132-entry divergence inventory with 24 missing systems was
  written on 06-11). Session numbers reached s80. [git-p; git-d]
- **Cost.** Five dates of very high output. Then: one audit date (07-31) that corrected
  203 claims in five rounds (53, 57, 45, 30, 18 per the commit subjects; the memory note
  says 207); a first-level audit on 09-22 that confirmed 22 high-severity problems and
  found that after first control "almost everything the player can interact with runs on
  legacy stand-ins, and many of them are fabricated" [AUDIT §1, §3]; the port's
  instruction file rewritten because the earlier version's claims "were largely unverified
  or wrong" [port CLAUDE.md]; legacy gameplay tests retired (09-23). Legacy code kept
  running beside the replacements until the last stand-in groups were replaced on 10-08
  [git-p: TAKEOVERS, GLUE, OPTIONS, AUDIO].
- **Learned.** Code written from descriptions before the functions were decompiled, by
  agents that had no way to execute the original, reads as verified and is not. The
  port source tree went from 42 files (06-13) to 991 (11-20) [git ls-tree counts]. The
  audits and the replacement steps indicate that little of the June behaviour code
  survived as live code; nobody measured how much (**unverified**).

## 5. Phase C (06-19 .. 07-01): matching at scale

- **Goal.** Readable byte-matched C for as much as possible (the user's standing decision
  then: keep matching, do not pivot to the port, because port agents need the C as ground
  truth [mem:matching-is-the-priority]).
- **Done.** The SDK region identified as ee-gcc output and its compiler integrated
  (~131 functions at once); decomp-permuter set up; m2c + idiom fan-out pipeline; a second
  CodeWarrior point release selected per file (the session's workhorse); branch-likely
  shown to be emitted (about 515 stubs had been parked on the opposite belief); a size
  guard after a clean build turned out not to be byte-identical; the NEARMISS mechanism
  (06-30) and 47 harvest waves in two dates. [git-d; PROGRESS "s84 update";
  mem:branch-likely-unlock; mem:cleanbuild-byteid-broken]
- **Cost.** 9 dates, 178 commits, about 540 functions to readable matched C plus several
  hundred NEARMISS. Lost time inside it: a container daemon wedge (7.5 hours once) and a
  wave stalled 3.6 hours on a permission popup [mem:permuter-campaign-ready; PROGRESS
  "s84 update"]; three separate "frontier exhausted" verdicts (s82, s84 mid, s84 end) each
  followed by hundreds more matches.
- **Learned.** Compiler point release per file is a first-order lever. Parking lists rot.
  NEARMISS turned "blocked" functions into usable ground truth without touching the
  byte-identical build.

## 6. Phase D (07-28 .. 08-01): the pipeline audit

- **Goal.** Drain the remaining stubs.
- **Done.** Seven defects in the project's own inputs were found, each of which had been
  recorded as a compiler limitation: assembler syntax for two VU0 registers (expected
  objects silently deleted on every full build), two classes of invented splat symbols, a
  flag that never reached the assembler, 47 phantom units from a rename, expected objects
  assembled without their jump tables (the whole "jump-table wall"), and wrong `extern`
  prototypes. Then stale renamed symbols, compiled objects carrying their own unpinned
  data (a 100% object, a wrong binary), a `%hi` that splat failed to symbolize, routing by
  address between two compilers, and prompt scripts that sent agents `[object Object]`.
  [PROGRESS "s85 FINAL", "s86"]
- **Cost / yield.** 5 dates, 83 decomp commits; 242 byte-matches in s85 "from fixing
  inputs, not from beating the compiler" [mem:walls-are-usually-our-bugs]; stubs 330 to
  15; the portable playbook; the metric correction (95% read as 71% against the whole
  population).
- **Learned.** Audit the pipeline before the grind, not after two months of it.
  ([PLAYBOOK §9] already says so; it was written at the end of this phase.)

## 7. Phase E (09-21 .. 10-04): the fidelity restart

- **Goal (user, 09-22).** The port's first level exactly like the original; decomp C stays
  byte-identical; old port code presumed unreliable [mem:first-level-fidelity-priority].
- **Done.** A frame-exact session tool for the original; 87 reference-oracle test files on
  the first date and 155 within two dates [git-p file-add dates]; an adversarial audit;
  the original per-frame call order measured in the emulator; a scene coordinator built
  from the original frame machine (S1..S13); the EE float model; the route capture and a
  function census (the first level executes 1,184 functions: 478 platform boundaries and
  706 game functions; 187 live on 09-23, 640 on 09-26, 708 = 96.9% on 09-29
  [mem:first-level-census]); two profiles decided; the leak guard; local `.rodata` pinning
  (88 more units linked from C); a clean-room GS rasterizer measured against the software
  renderer; a pixel harness. In parallel, "level N phase 2" lanes translated later levels'
  functions as standalone, oracle-tested, unbound modules.
- **Cost.** 14 dates, 394 commits. Side costs: mutation sweeps that never converged
  (three rounds, the last about 13M subagent tokens, no mistranslation found
  [mem:mutation-sweeps-bounded]); two shared-index commit races; a chain that refused to
  run because the newest user message did not cover it; a usage-limit pause on 10-04.
- **Learned.** With an oracle the census moved from 26% to 97% live in a week. The oracle
  also corrected the decomp: at least 17 NEARMISS bodies were fixed in this phase because
  an oracle or a port lane disagreed with them (7 + 2 + 1 + 7 by the commit subjects of
  09-26 and 09-27; more, uncounted, on 10-02) [git-d].

## 8. Phase F (10-07 .. 10-21): tools and reference rebuild

- **Done.** Lossless archive and disc repacking, editable assets and a source-built disc
  in one date (10-08, a second agent family, reviewed and merged); the exact GS frame as
  the default picture; the last legacy stand-in groups replaced; the debugging emulator
  fork (10-09) and the retirement of the old emulator (10-10) with every reference
  re-recorded; GS performance work (10-10 .. 10-16); frame timing and field phase; three
  re-renders of the comparison video; save/load through the original code; start-point
  saves; FUNCTIONS.csv derived from the build instead of hand-edited (1,881 of 2,957 rows
  had been wrong [mem:functions-csv-unreliable]).
- **Cost.** 15 dates, 248 commits. The migration exposed that the old slot states sat at
  a different point of the main loop (chains ran one update ahead), that some "port bugs"
  were pad-read dropouts in the emulator, and that most remaining differences were disc
  timing [HH 2026-10-10].
- **Learned.** The reference itself has to be engineered: a state taken at a known loop
  point, a deterministic field phase, recorded I/O timing. See `../emulator/`.

## 9. Phase G (10-27 .. 11-04): matching wave and the route to the mid game

- **Done (decomp).** One subagent per NEARMISS function with a queue and a server-side
  integrator: 498 NEARMISS byte-matched and 51 assembly bodies replaced in 44 batches,
  then 30 VU0 functions with approved one-instruction inline assembly, then 174 functions
  decompiled from assembly-word bodies (batches 49-52: 12 + 51 + 30 + 81)
  [mem:matching-wave-end-2026-10-28; git-d 10-28]. Compiled units at 100%: 2762/2764.
- **Done (port).** The drawbridge goal (10-28), New Game exact through the first boss
  (10-30) and through the next area (10-31); areas hosted from start cards in parallel
  lanes; 152 port commits on one date from merged lanes. A person's play recorded on the
  original (11-01) and replayed tick by tick: the first two takes exposed a list of gaps
  that a three-lane fix loop closed in two dates, after which the 50-minute take played
  170,833 of 170,833 ticks [HH "Latest (2026-11-02)"].
- **Cost.** 8 dates, 512 commits. The user then asked for continuous runs instead of
  per-beat cards, which "looked disjointed ... and drifted in the port"
  [mem:continuous-runs]. Paused 11-04 (CPU needed elsewhere).

## 10. Phase H (11-16 .. 11-21): the orchestrated finish

- **Done.** Pipeline costs measured for the first time and cut (section 11); an
  orchestrator skill; model tiers by measurement; the guided run of the whole game on the
  original (79 takes, each replay-exact, 3:14:33, 181 chapters) in 71 lanes; the six
  second-half areas translated and bound; the chain from the title exact in the port on
  1,464 segments and 674,917 ticks; the whole-game census (first run: 18 + 49 reachable
  functions unported; final: every reachable function ported, replaced on purpose or
  proven unreachable; 191 ported functions that no recording had executed became the
  finish-line list); the finish-line lanes (22 lane-result sections in that doc); an exact
  GS on the GPU as a demo; the disc rebuilt from source again.
  [HANDOFF; PERF; port `docs/FINISH_LINE.md` §1 and headings]
- **Cost.** 6 dates, 553 commits. Lost time: the title chain regressed unnoticed for a
  day; parallel test sweeps drove the load to about 50 on 10 cores; two lanes' scratch
  was deleted with their worktrees; an exporter re-run undid a later exporter's output
  [SKILL §8].
- **Learned.** With the tools in place, the second half of the game (six areas, their
  bosses, the ending) was translated, bound and playing exact in four dates
  (11-16 .. 11-19) after two dates of preparation (11-02, 11-04). The first level alone had
  taken from 09-22 to the ROUTE step on 10-09, about two and a half weeks [git-p].

## 11. What the pipeline cost when it was finally measured (day 179)

From [PERF §1, §5, §7], M1-class laptop, host busy during the runs:

| Item | Before | After |
|---|---|---|
| Decomp full build, 2,765 units | 625 s (one core in the container) | 140-184 s; incremental 4.6 s for one unit, 1.5 s no-op |
| Decomp gate | 155 s | 91 s, later about 63 s |
| Port build | 73 s on every edit (one compiler command, ~450 files) | 0.3-0.5 s after one edit (per-object, opt-in) |
| Take check, 17,212 ticks | 102 s | 55 s without the picture-only work |
| Closed-loop capture | ~91 ticks/s | ~95 ticks/s (the emulator, not the client, was the limit) |
| LLM, 14 days | 20.9 B input-side tokens (97% cache reads), 48.9 M output; 99.6% of turns on the largest model; median context 271k; 61% of turns above 200k = 86% of tokens; cache rewrites ~19% of cost | lanes hand back near 250k; briefs point at an index; quiet tool output; tiers by A/B test |
| Matching by model tier, same 7 hard functions | small 0, mid 1, top 5 (79k tokens per match) | matching to the top tier; integration to the mid tier |

These were paid for 178 days before anyone measured them.

## 12. Decisions and their reversals (dated)

| Date | Decision or belief | Later |
|---|---|---|
| 05-23 | inline-assembly bodies count as matched units | 06-10: split into readable/word/undecompiled; 10-28: last 174 word bodies decompiled; 09-23: 556 committed files with assembly bodies found by the leak guard, user chose to leave them for now [mem:asm-bodies-decision] |
| 05-22 | textures have no palette | 06-09: colour solved from the draw's own state [git-d] |
| s82 (06-10..18) | "frontier exhausted", walls are genuine backend limits; compiler "confirmed exact" | s83: partly falsified; 06-21: a different point release matches the family; 07-30: seven walls were input defects |
| 06-21 | jump-table dispatchers (146) can never match from C | 07-30: 60+ matched; 09-23: remaining ones link from C with pinned local data [mem:m2c-permuter-pipeline] |
| 06-29 | ee-gcc forward branch-likely is uncrackable; park in two tries | 07-29: matchable; a matched function in the corpus already contained one |
| s84 | keep matching, do not suggest the port | 09-22: the port's first level is the primary lane |
| s84 end | only byte-identical C may be committed | 06-30: NEARMISS accepted by the user |
| 06 | port features are "decoded / verified" | 07-31 and 09-22: audits; rule "a label is not evidence" |
| 09-22 | goal = the first level | 10-19 drawbridge, 10-30 first boss, 11-02 every area, 11-19 finish line |
| 09-23 | route = beats from save slots / start cards | 11-02: one continuous run from New Game |
| 09-26 | every mutant killed or proven equivalent | bounded close-out |
| 09-27 | reproduce the code, not hardware timing; drive timing an optional switch | 10-19: comparison-only replay of recorded drive timing added |
| 10-09 | fork the current emulator as a separate debugging tool; retire the old one | done in two dates |
| 10-15 | no SIMD in the CPU GS loops; explore an exact GPU GS | 11-19: GPU GS approved as an experiment |
| 10-28 | long tests only at milestones | stands |
| 11-02 | guided run visible, scenes skippable | 11-16 headless allowed; 11-17 scenes play out (two takes re-recorded) |

## 13. End state (2026-11-20 / 12-05)

- Decomp: boot ELF and 19 overlays byte-identical; 2775/2777 compiled units at 100%;
  175 NEARMISS units; disc rebuilt from source SHA-256-equal [HANDOFF; PERF §3].
- Port: every reachable original function ported, replaced on purpose or proven
  unreachable (P 2486, C 549, D 366); the guided run and the user's takes replay exact;
  401 reference-oracle test files, 465 test targets, 474 C files and about 381k lines of
  C, header and platform source under `src/`, 236 docs / about 134k lines
  [HANDOFF; file counts at aaa50ba1].
- Not done: the user's own thorough run and the captures it must supply, performance
  work, Windows/Linux front ends and the launcher (out of scope by the user's decision)
  [HANDOFF "Goal and rules" 3].

## Sources

- decomp repo: `git log` (all 1,149 subjects), `docs/PROGRESS.md` (sections named in the
  tags), `docs/HANDOFF.md`, `docs/HANDOFF_HISTORY.md`, `docs/PIPELINE_PERF.md`,
  `docs/PS2_DECOMP_PLAYBOOK.md`, `docs/fanout/MATCHING_REFERENCE.md`,
  `docs/fanout/NEARMISS_CENSUS.md`, `docs/FULL_RUN_PLAN.md` (sections 0-2 and headings),
  `docs/PCSX2_FORK.md` (first 120 lines), `.claude/skills/orchestrator/SKILL.md`, `CLAUDE.md`
- port repo: `git log` (all 1,230 subjects), `CLAUDE.md`, `README.md`,
  `docs/FIRST_LEVEL_AUDIT.md` (sections 1-3), `docs/SCENE_COORDINATOR_DESIGN.md` (section 10),
  `docs/SECOND_HALF_AREAS.md`, `docs/FINISH_LINE.md` (sections 1-2 and headings),
  `docs/LEVEL_READINESS.md`, `docs/PERFORMANCE.md` (section 1)
- project memory: the index and the files named in the tags
