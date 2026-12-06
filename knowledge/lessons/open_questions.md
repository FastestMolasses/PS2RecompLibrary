# Open questions: what the first project never resolved, never measured, or recorded inconsistently

Use this when you set up a new PS2 decomp + port and want to settle early the things the
first project left open, or when you are about to quote a number from the first project's
docs and need to know which ones contradict each other. Each item says what is open, the
evidence, and what a new project should do about it in its first weeks.

Everything here is a **project observation** about Extermination's record. Evidence tags
are defined in [retrospective.md](retrospective.md#how-to-read-the-evidence-tags). Items
marked *settle early* are worth an explicit decision or measurement in
[next_project_plan.md](next_project_plan.md) phases 0-2.

## 1. Never resolved

### 1.1 The exact shipped compiler release was never obtained (settle early)

- The boot ELF's compiler signature names CodeWarrior release 2.3.1.01. The installed
  builds were an earlier 2.3 build (the day-1 default), 2.3.3 (which ended up on 2,132
  files) and 2.4; two further releases are known to the build script but were never
  installed [MATCHING_REFERENCE §2.4; directive grep at 61be81f3].
- Residue attributed to it at the end: 24 near-miss units behind a float-helper
  argument-register pattern (17 of them at 99% or more) and 12 "compiler mix" units
  whose slot-fill and padding policy no installed build reproduces
  [decomp `docs/fanout/NEARMISS_CENSUS.md` "Totals by class"]. The hand-off states the open
  decision as "look for the original compiler MW 2.3.1? About 17 (up to ~37) NEARMISS
  units sit behind its float-helper register wall" [HANDOFF "Open user decisions"].
- Two functions were recorded as real walls on this basis after about 25,000 and 31,500
  permuter iterations [mem:walls-are-usually-our-bugs].
- **For a new project.** On day 1 list every point release of the game compiler that can
  be obtained and try each on a sample before choosing a default. Record which release
  each file needs. Do not treat "the signature string matches" as proof that the binary
  is the shipped one (see 3.3).

### 1.2 Committed assembly bodies (settle early)

- The leak guard, added on day 125, found 556 source files with compiler-syntax assembly
  function bodies (about 26k original instruction lines) and about 150 near-miss headers
  quoting instructions, in a repository that had been pushed publicly. The user chose to
  leave them for now; local generation at build time and a history purge were offered
  [mem:asm-bodies-decision; decomp `CLAUDE.md` "Hard rules"].
- At the end, 149 files under `src/` still define a function as an assembly body (grep
  at 61be81f3 for a line that starts `asm <type> name(`; a looser pattern, any line
  starting with `asm `, gives 291). Another 72 files use one-instruction `asm(...)`
  statements inside C, the form the user approved for coprocessor macro code.
- 30 units are hand-written assembly with no C form (interrupt-masked sections,
  multimedia-instruction library routines, coprocessor macro code, start-up code)
  [NEARMISS_CENSUS].
- **For a new project.** Decide before the first commit: functions with no C form are
  stubs filled from the locally split assembly, never committed bodies. This library
  holds none of them by rule.

### 1.3 Asm-rule decisions that still block matches

Open at the end [HANDOFF "Open user decisions"; mem:matching-wave-end-2026-10-28]:
integer no-op padding after coprocessor flag reads (2 functions); multi-instruction
coprocessor assembly statements (2 functions; the leak guard rejects them); a 64-bit
multiply helper that needs an assembly macro; one SDK function that byte-matches only
with a read-then-overwrite spelling (parked under the honesty rule); whether C written
in the shape of a stock math library needs that library's notice.

### 1.4 Exact GS on the GPU

- A GPU model of the rasterizer reproduced 82 of 82 frames byte-identically and one
  recorded take stayed exact with it on. CPU time per frame fell 5-7x, but wall time per
  frame (13-17 ms) was slower than six CPU workers on the development machine, and energy
  was not measured; the gate is recorded as open [HANDOFF "Progress 2026-11-20"].
- The Enhanced (GPU) renderer still skipped some draw lists at the end [HANDOFF "Open bugs"].
- SIMD in the CPU rasterizer loops was declined by the user on 2026-10-15 and not
  revisited [mem:performance-energy-principle].
- **For a new project.** Decide which of CPU-exact, GPU-exact and GPU-approximate
  pictures are products and which are experiments before optimizing any of them.

### 1.5 Performance was never done as a phase

The user ordered: finish, then both runs through the port, then performance
[mem:finish-line-goal]. Only a first pass on the CPU rasterizer and two exact logic
speed-ups exist. On a phone-class proxy with three drawing threads the second area ran at
65-79% speed after the first medium optimisation [port `docs/PERFORMANCE.md` §1]. Memory,
load time, disk and latency were never profiled.

### 1.6 The finish line's own open items

At the last recorded state [HANDOFF "Progress 2026-11-20"; port `docs/FINISH_LINE.md`]:
the user's thorough run was not yet recorded; 11 short captures of rare states were left
for it; 78 rooms were unproven by any recording; sound and picture residuals (two rows)
were deferred until after the runs; one draw fault seen once was never reproduced; other
platforms and the launcher were out of scope. The library's claim "plays the whole game
exactly" therefore means: every tick of the scripted run and of two user takes.

### 1.7 A user decision parked on a non-original choice

Two VU1 programs given a zero-length operand drop one primitive in the port. The docs
record this as the orchestrator's choice, not original behaviour, awaiting the user's
review [HANDOFF "Open user decisions"; mem:streak-decision-open]. A new project should
have a rule for "the original's behaviour here is undefined or faults".

### 1.8 The reference tool has a host dependency with an end date

The debugging emulator is an x86_64 build run under translation on an arm64 host; there
is no native arm64 build because the upstream recompilers and the fork's probes are
x86-only, and the doc notes the translation layer is available "through macOS 27"
[decomp `docs/PCSX2_FORK.md` status table]. Merging newer upstream was declined because
it changes the save-state version (every stored state would be invalid) and could shift
replays [PERF §8]. **Unresolved:** how the reference keeps running on future hosts.
**Answered since, in the fork (0.10.0), for new recordings:** a recording rooted at
power-on (launch settings, card images, every pad slot's input from the first vsync,
per-tick words, per-vsync hashes) replays on another build and re-saves its states
there; measured identical across the fork's two upstream bases for the BIOS, its test
program and 146 s of one game
([../emulator/determinism_and_replay.md](../emulator/determinism_and_replay.md) section
14). **Still open for the source project:** its takes are state-rooted with pads sent
per tick by its own scripts, so they need one new boot-rooted take that reaches the
first take's start (and a converter the fork has not built) before they can be
regenerated; the owner decided (2026-12-05) to regenerate the recordings on the general
fork and not to chase small timing differences until then. *Settle early*: record
boot-rooted from the first day (one chain from power-on, regenerated after every
emulator update); keep states only as accelerators. The source project's own route was
since measured identical across the two bases too (decomp `docs/PCSX2_FORK.md`), and the
fork repeated its full cross-base test on engines 0.10.0 and 0.11.0.

### 1.9 Whether the emulator's closed loop is fully repeatable

- Pad-read dropouts occurred in both emulator versions on different frames and "the
  fork's are not repeatable" [HH "2026-10-10"].
- A later determinism review passed on one segment under load (12 identical runs) and
  named suspects it could not reproduce [PERF §8].
- One cause was found only in the last week: the host input layer cleared a pad binding
  about once per run [SKILL §8; git-d 11-20].
- A renderer choice changed emulator memory and timestamps from one area onward (nothing
  displayed), so verification was pinned to the renderer each take used [SKILL §8].
- **For a new project.** Run the repeatability test (same take, three times idle and
  three times under load, both renderers) in week 1, and the fork's `test_exactness.py`
  on the game (every observation against the run without it, in cycles and whole-machine
  state). What the fork's audit settled and what it left untested, input-log replay on a
  game that reads the pad among the untested rows:
  [../emulator/exactness.md](../emulator/exactness.md).

### 1.10 Original translation-unit boundaries

The decomp keeps one function per file. Same-file static callees and function order
turned out to be real matching levers (33 files use a same-unit directive at the end)
[PLAYBOOK §6a; directive grep], but the original file layout was never reconstructed.
With symbols or debug data this is given; without them, decide early whether to recover
boundaries from data-section order.

### 1.11 Parked verdicts that were never re-tested

The memory index itself notes that the other SDK-compiler walls recorded in the same
note as an overturned one are "untested since" [memory index, eegcc entry]; the permuter
was recorded as dead on that compiler after five functions [PROGRESS "s84 continuation"].
Given how many verdicts of that period were overturned ([time_sinks.md](time_sinks.md) §2),
treat them as open.

## 2. Never measured

| Question | What exists | Why it matters next time |
|---|---|---|
| Total effort (hours, tokens, cost) | one 14-day token window (20.9 B input-side tokens, 48.9 M output) [PERF §5]; 71 dates with commits | no cost per matched function or per ported area can be computed; start a ledger on day 1 |
| What the last percent of byte-matching was worth to the port | none; near-miss bodies were wrong at least 17 times, byte-matched C cannot be | decides how far to push matching before and during the port |
| How many port defects each check caught (oracle vs replay vs pixel vs audit) | counts for audits only (203 claims) | decides where to spend verification effort |
| Mid-tier models on port translation lanes | A/B exists only for matching (0 / 1 / 5 of 7) and for recording a scouted segment [PERF §7; SKILL §3] | most port work ran on the largest model |
| Energy and thermal cost of each renderer path | not measured [HANDOFF] | the user's stated performance goal includes energy |
| Port performance on machines other than the development laptop | one phone-class proxy [port PERFORMANCE §1] | "runs on my machine" was explicitly rejected as a bar |
| Audio at the output-sample level over the whole game | the second half was compared "at the EE command boundary" [git-p 11-19]; residual rows open | **unverified** here whether output samples were compared anywhere beyond the first level |
| Yield per method across the whole matching effort | scattered figures: about 9% for the first decompiler fan-out [memory index], 25% early producer, 50-67% seeded permuter on one class, 79k tokens per match for the top tier | plan lane sizes from a consistent table next time |
| How long the uncommitted work between commits took | nothing; two gaps of 26 and 50 days have no account | the calendar length of the first project cannot be turned into effort |
| Emulator memory use; exporter time for the largest asset pack | "not measured here" [PERF §4] | capacity planning for parallel lanes |

## 3. Contradictions and stale statements found in the sources

Use the right-hand column when quoting. The table is the state at the first
distillation (decomp `61be81f3`, port `aaa50ba1`). The source project then ran an
end-of-project doc audit (2026-12-05: decomp `29210a4b`, `eb7bbba8`; port `35acef60`,
`c0bbc187`) that corrected most rows where they stand; each row says what happened
to it. Memory files are outside the repositories and were not re-read.

| # | Statement A | Statement B | Reading |
|---:|---|---|---|
| 3.1 | decomp `CLAUDE.md`: "fresh baseline 2026-09-23: 2149/2210 units, 98.60%"; memory index: "latest s87 fresh 2121/2182 = 98.51%" | `HANDOFF.md`: 2762/2764 units, 99.97% (2026-10-28); `PIPELINE_PERF.md`: 2775/2777 (2026-11-16); memory note of 10-28: 2773/2775 | the instruction file and index were not updated after the October wave; all are compiled-unit ratios and none is a share of the game. **Corrected in the source 2026-12-05.** The instruction file now gives the last recorded fresh count, 2816/2818 units (2026-11-17, commit `55fd86fa`), and says it is a ratio over compiled units |
| 3.2 | "matched_code" 95-99% in most status lines | "The honest byte-match figure is 2032/2953 = 68.8%" [PROGRESS "s86 update"] | different denominators; the whole-population figure was last stated on 2026-09-22 (69.5%) and never restated after several hundred further matches. **Restated 2026-12-05:** the derived function table reads 2731 `readable` of 2,957 rows (127 nearmiss, 82 word, 9 undecompiled, 6 merged, 2 local data) |
| 3.3 | PROGRESS "Compiler confirmed EXACT (s82)": the installed compiler emits the same signature string as the boot ELF, so walls "are NOT a version mismatch" | MATCHING_REFERENCE §2.4: the default is an earlier 2.3 build; s85/s86/census: several walls "come down to" the shipped release, "not reachable without that binary" | the s82 claim is superseded; a matching signature string did not establish the build. **Corrected in the source 2026-12-05.** (a banner on the s82 entry; the instruction file says the shipped build was never obtained) |
| 3.4 | decomp `CLAUDE.md`: point releases "2.3.3/2.4/3.0 selected per file" | MATCHING_REFERENCE §2.4: the 3.0 builds "are NOT installed"; no file names them | 3.0 was never used. **Corrected in the source 2026-12-05.** |
| 3.5 | function population 2,953 [PROGRESS] | 2,957 rows in the function index with "58 link slots have no row" [mem:functions-csv-unreliable]; "~3014 functions" auto-detected [decomp `CLAUDE.md`]; whole-game census classes sum to 3,401 including run-time modules [HANDOFF] | no single definition of "a function"; nine detected "functions" were data [git-d 10-28]; the tree at 61be81f3 has 2,955 top-level source units and 465 overlay units. **Defined in the source 2026-12-05:** 2,953 = boot `src/` units at the time of writing; 2,957 = rows of the derived table (it also carries merged split tails and data stubs); ~3,014 = per-function objects the splitter auto-detects (false positives included); 3,401 = the port's whole-game census, boot ELF plus the 19 overlays |
| 3.6 | audit corrections: 207 across five rounds [mem:label-is-not-evidence] | commit subjects: 53 + 57 + 45 + 30 + 18 = 203; 110 after two rounds agrees | use 203, or say "about 200" |
| 3.7 | port `README.md` layout: the renderer is "working: clear + present", other backends "skeleton"; the shell "clears to an animated colour" | the same file's later sections and the port's instruction file describe the whole game playing | the top of the README is the June text and was never rewritten; later sections were appended. **Corrected in the source 2026-12-05.** |
| 3.8 | `HANDOFF.md` "Current state (2026-11-17)"; `PCSX2_FORK.md` "Status (2026-10-10)" | both sections contain facts dated up to 2026-11-20 | section dates in headings are creation dates, not the state's date. **Corrected in the source 2026-12-05.** (headings now say when the block was started and when it was last updated; the handoff was cut to 11 KB and its long state moved to the history file) |
| 3.9 | decomp `CLAUDE.md` "Tests": tests exist to prove the first level; do not add tests outside it | the goal moved to the whole game on 2026-11-02 and tests for every area were added | stale section. **Corrected in the source 2026-12-05.** (both instruction files) |
| 3.10 | `FULL_RUN_PLAN.md` rule 4: visible play | later rules and the skill: headless allowed since 2026-11-16 | the plan keeps superseded rules beside status notes. **Still open** at decomp `edcd99d9` (the file was owned by another live session during the audit; its lead paragraph is stale too) |
| 3.11 | PROGRESS "Current status (2026-06-10)" | the block contains results of a session dated 2026-06-18 and later archive notes dated 2026-09-27 | the heading date is not the content date; the file's title is at line 1,436 under newer entries. **Corrected in the source 2026-12-05.** (the heading now reads "started ... NOT current") |
| 3.12 | "the 19-minute figure quoted" for one oracle test | measured 3.5-4.6 s [PERF §1 notes] | the long time belonged to the exhaustive mode |
| 3.13 | "79 takes g01..g80" [HANDOFF] | take labels run to g80 | 80 labels, 79 kept takes (one number unused); the record does not say which in the text read here |
| 3.14 | s84: jump-table class "the ONE proven-dead avenue" [mem:matching-is-the-priority] | overturned twice (07-30, 09-23) | the memory file is kept as superseded; do not quote it |
| 3.15 | the task framing of the first project as "~98.6% matched" | see 3.1 and 3.2 | 98.6% is the September compiled-unit ratio; the end state is 99.97% of compiled units and, by this library's arithmetic, about 94% of boot functions byte-matched from C (**unverified estimate**; the source's own table, row 3.2, gives 2731 of 2,957 rows = 92.4% on 2026-12-05) |

General rule drawn from the table: in the first project's docs, a number without its
denominator and build date is a lead. `../decomp/` (metrics) says how to produce one that
is not.

## 4. Questions a new project should answer in its first two weeks

1. Which compilers and point releases built the game, per region, and which can be had?
2. Are symbols, debug sections or leftover strings present? Is the file layout recoverable?
3. What is "a function" for the metric (the population), and which script derives it?
4. How does the game load code at run time, and can those modules be rebuilt identically?
5. Where are the main-loop top, the frame counter, the pad block and the RNG state?
6. Is a recorded take replay-exact on this emulator build, idle and under load, and
   under which emulator configuration (its fingerprint) are captures taken?
7. What will be compared in the port (state per tick, picture at which points, audio at
   which boundary), and what is recorded with each take to make that possible?
8. Which functions have no C form, and how are they built without committing their text?
9. What is the finish line, and which census defines it?
10. What does one full build, one gate, one oracle run and one lane cost on this machine?

## Sources

- decomp repo: `CLAUDE.md`; `docs/HANDOFF.md` ("Goal and rules", "Standing facts", "Open
  bugs", "Open user decisions"); `docs/HANDOFF_HISTORY.md` (2026-10-10);
  `docs/PROGRESS.md` ("Current status (2026-06-10)", "s84 update", "s85 FINAL", "s86 update",
  "2026-09-22 UTC"); `docs/PIPELINE_PERF.md` (sections 1, 4, 5, 7, 8);
  `docs/PS2_DECOMP_PLAYBOOK.md` (section 6a); `docs/fanout/MATCHING_REFERENCE.md` (section
  2.4); `docs/fanout/NEARMISS_CENSUS.md`; `docs/PCSX2_FORK.md` (status table);
  `docs/FULL_RUN_PLAN.md` (section 0; 8.9 for the regeneration decision); `.claude/skills/orchestrator/SKILL.md` (sections 3, 8);
  `git log`; first-line directive counts under `src/`
- fork (documentation only, at 0.11.0): fork `agent/docs/DETERMINISM.md` ("Recordings across emulator versions"), fork `agent/docs/EXACTNESS.md`, fork `agent/docs/ROADMAP.md` (section 3)
- port repo: `README.md`; `CLAUDE.md`; `docs/FINISH_LINE.md` (sections 2-7);
  `docs/PERFORMANCE.md` (section 1); `git log`
- project memory: the index; walls-are-usually-our-bugs, asm-bodies-decision,
  matching-wave-end-2026-10-28, performance-energy-principle, finish-line-goal,
  streak-decision-open, functions-csv-unreliable, label-is-not-evidence,
  matching-is-the-priority
