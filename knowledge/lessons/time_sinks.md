# Time sinks: what wasted the most time, ranked, with evidence

Use this when you are about to start a phase of a new PS2 decomp or port and want to know
which mistakes cost the first project days or weeks, how each one looked while it was
happening, and what to do instead. Read it together with
[what_paid_off.md](what_paid_off.md); the history behind both is
[retrospective.md](retrospective.md).

Every entry is a **project lesson** from Extermination (one game), ranked by the cost the
record supports. Evidence tags are the ones defined in
[retrospective.md](retrospective.md#how-to-read-the-evidence-tags). "Dates" means distinct
dates with commits; no hours were recorded, so costs are in dates, commits, counts and
tokens. Where the record gives no number, the entry says so.

## Summary table

| # | Sink | Cost the record supports | Fix, in one line |
|---:|---|---|---|
| 1 | Port written before ground truth existed | 97 port commits largely discarded; 203 corrected claims; 22 high-severity problems; legacy code alive until day 140 | no port behaviour without an oracle or a capture |
| 2 | "Compiler walls" that were our own input defects | about 7 weeks of parked classes; 242 matches recovered in 5 dates once inputs were fixed | audit the pipeline first; a wall is a mechanism with preconditions |
| 3 | Metrics that lied | headline 95-99% while 26-70% was true; clean build broken for most of a session | one honest metric, derived, from a clean build, gated on the link |
| 4 | Deterministic emulator tooling arrived on day 141 | every reference re-recorded; 44.7 min per capture pass instead of 6 | build the debugging emulator in week 1 |
| 5 | Per-beat, per-level scope instead of continuous whole-game evidence | 161 beats and constructed starts superseded; hidden gaps found on day 181 | continuous recordings + whole-game census from the start |
| 6 | Hardware and disc timing read as logic divergences | a lane per "mismatch"; 4 video renders | record I/O timing with the recording; replay it in comparisons |
| 7 | LLM context, doc bloat, unmeasured builds | 20.9 B input tokens in 14 days; 625 s builds for 178 days | measure in week 1; index docs; short lanes; incremental builds |
| 8 | Parallel-load and environment failures | 7.5 h + 3.6 h stalls, a repo relocation, lost scratch, killed emulator | ownership, locks, worktrees, caps |
| 9 | Unbounded verification | ~13 M tokens in one sweep round, zero defects found | bounded close-out; long tests at milestones only |
| 10 | Exporter chains and stale generated assets | repeated silent regressions at merges | freshness stamps; re-export in chain order |
| 11 | User decisions made late | rework or a blocked class each time | ask the day-one list |
| 12 | Asset formats guessed from files | days 1-19 for texture colour; 3 reclassifications of one file type | read the engine's load/draw path and live RAM |
| 13 | AI play scouted before reading the code | ~20 scouts on one misread rule; 10 lanes on one boss phase | read the C, then scout; cap scouts |

---

## 1. The port was written before ground truth existed

**Do instead.** Do not write port gameplay code until the function it translates exists as
C (byte-matched, or NEARMISS checked against the original) *and* a test can execute the
original instructions against it. Until then build only platform code and asset viewers.
Mark anything else `placeholder`, never `decoded` or `verified`. Missing workers must
fail-stop, not substitute.

**Why.** Agents working from reverse-engineering notes produce plausible, confident,
wrong behaviour, and their comments then become the next agent's evidence.

**Symptom.** Commit subjects and comments say "engine-true", "decoded", "live-verified";
there is no test that runs original code; features appear faster than functions are
decompiled.

**Evidence.**
- 06-02 .. 06-13: 97 port commits, session numbers up to s80, while the decomp had 779
  readable functions of 2,957 [git-p; PROGRESS "Current status (2026-06-10)"].
- 07-31: five audit rounds corrected 53 + 57 + 45 + 30 + 18 = 203 claims, including an
  invented prop animation, a wrong death clip and a camera pan 50% too fast; round 2
  overturned a regression that round 1 introduced [git-p subjects; mem:port-claims-unreliable;
  mem:label-is-not-evidence].
- 09-22: an adversarial audit of the live first-level path confirmed 22 high-severity
  problems; the level could not be progressed, the first encounter never happened and
  there was no exit [AUDIT §1, §3].
- The user's verdict, recorded 09-22: earlier port code was "absolutely not accurate to
  the original ... fabricated features and game behaviors" [mem:first-level-fidelity-priority].
- Legacy modules ran beside their replacements until the stand-in groups were replaced
  on 10-08; 13 port commit subjects name removing legacy, invented or stand-in code
  [git-p; tally by subject].

**Cost.** Five dates of building, one date of audits, and a share of every date from
09-22 to 10-08 spent proving old code wrong before removing it. The record does not
separate that share. Hidden for about 100 calendar days (06-13 to 09-22).

Detail: `../recomp/` (fidelity method, fail-stop rule), `../agents/` (hard rules).

## 2. "Compiler walls" that were defects in our own inputs

**Do instead.** Before the first matching wave, run the pipeline audit (expected-object
coverage, invented-symbol sweep, flags reaching every stage, clean-build identity,
prototype vote across matched files, one definition of the expected object). When a
function resists, grep the already-matched corpus for the pattern before writing the word
"wall". Write a wall as a mechanism with preconditions and the evidence (iterations,
variants, compilers tried). Re-test parked classes on a schedule. Keep several compiler
point releases installed and select per file.

**Why.** A defect in the expected object, the symbol table or an `extern` produces a
residual that looks exactly like register colouring or delay-slot scheduling.

**Symptom.** A whole *class* is declared impossible after a few tries; the description
cannot say why the original compiler did it; a "fast-park" rule appears in prompts; yield
of fresh waves falls toward zero while the stub count is still large.

**Evidence.**
- Three "frontier exhausted" verdicts: s82 ("remaining ... are genuine backend walls;
  100% needs a toolchain/RE breakthrough"), s84 mid ("mined out"), s84 end ("terminal
  frontier") [PROGRESS "Current status", "s84 update"; mem:readable-c-frontier-exhausted].
  Each was followed by hundreds of matches.
- s85 (5 dates): seven input defects, "242 byte-matches came from fixing inputs, not from
  beating the compiler"; "four separate times the counterexample to a recorded wall was
  already in our matched corpus" [mem:walls-are-usually-our-bugs; PROGRESS "s85 FINAL"].
- Jump-table dispatchers: 146 functions declared unmatchable on 06-21; the cause was the
  expected object being assembled without the function's own table; reopened 07-30
  (60+ matches), finished 09-23 with local `.rodata` pinning (88 more units linked from C)
  [git-d; mem:m2c-permuter-pipeline].
- Branch-likely: about 515 stubs parked on "the compiler cannot emit it"; 73 matched
  functions already contained it [mem:branch-likely-unlock].
- One function sat at 99.99% for two sessions on a `%hi` the splitter failed to
  symbolize; of 20,019 raw pattern hits, 11 were real sites [mem:hoisted-hi-symbolization].
- The day-1 default compiler build was the wrong point release for most of the game:
  at the end 2,132 files name the second release and 2 name the default
  [grep of `// COMPILER:` directives at 61be81f3]. The family it fixed had been recorded
  as a proven wall in s82.
- Two compilers interleave by address; routing by address sent an SDK function to the
  wrong lane [PROGRESS "s86 (continued)"].

**Cost.** From the first "exhausted" verdict (s82, mid June) to the audit (07-28 .. 08-01):
about seven calendar weeks during which whole classes were parked. The jump-table class
alone was parked 39 days.

Detail: `../compilers/` (walls, triage), `../decomp/playbook.md`.

## 3. Metrics that lied

**Do instead.** Report one number against the whole function population, derived by a
script from the build (source marker + which object the linker really used + a fresh
objdiff report), never hand-edited. Count a function as matched only when the linked
binary is byte-identical *with that function's compiled object in the link*. Run a clean
build on a schedule. Treat "gate skipped" as failed.

**Why.** Every measure in this project flattered itself in a different way, and each one
steered work.

**Symptom.** The percentage is high and barely moves; two tools disagree by a handful of
functions; a clean build fails where the incremental one passes; an agent reports 100%.

**Evidence (each cost a session or an audit tool).**
- **Inline assembly counted as matched.** Day 2: "839 matched", mostly `.word`/asm
  bodies; three weeks later the honest split was 779 readable / 654 word / 1,524
  undecompiled [git-d 05-23; PROGRESS "Current status"]. The last 174 word bodies were
  decompiled on 10-28 [git-d batches 49-52].
- **Denominator.** `matched_code` counted matched over *compiled* units and excluded
  NEARMISS by construction: "71% reading as 95%" [mem:label-is-not-evidence;
  PROGRESS "s86 update"].
- **Stale objects.** For most of s84 the byte-identical result passed only on stale
  objects; a clean build exposed 22 source files committed empty and one oversized
  function [mem:cleanbuild-byteid-broken]. Later: a running 98.17% measured 97.78% after
  a full build [mem:verify-all-match-stage-stale].
- **objdiff 100% is not a promotion gate.** It ignores trailing extra instructions; of
  five near-misses that scored 100% through the canonical pipeline, four broke the ELF;
  212 objdiff-100% units were on assembly-fallback lists, so the linker was not using
  their C [MATCHING_REFERENCE §5; PROGRESS "2026-09-22 UTC"].
- **A 100% object, a wrong binary.** Compiled objects with their own unpinned `.rodata`
  (68 functions) [mem:hundred-percent-wrong-binary].
- **Hand-kept status table.** 1,881 of 2,957 rows wrong, 771 matched functions still
  listed undecompiled [mem:functions-csv-unreliable].
- **Port census.** A constant-only "bound" row hid an untranslated projectile; call
  shims and unbuilt files counted as ported until a lane fixed the census
  [HANDOFF; git-d 11-20 "game_census"].
- **Agents' own scores.** "Four agent 100%-claims failed integration across three
  batches" [MATCHING_REFERENCE §5].
- **A stale timing claim.** A test quoted at 19 minutes ran in 3.5-4.6 s when measured
  [PERF §1 notes].

**Cost.** Not separable in dates; the byte-identity break alone went unnoticed for most
of a 9-date session. Detail: `../decomp/` (metrics and gates).

## 4. Deterministic emulator tooling arrived on day 141 of 198

**Do instead.** In week 1, before the port, stand up the debugging emulator from this
library (`../emulator/`): hidden runs, run-to-condition in one request, exact save states
taken at the main loop's top, a frame store, probes with no observer effect, an exact GS
field read, an emulated-time audio tap, session ownership and a run lock. Record the
emulator version in every reference. Decide the field phase and the state point once.

**Why.** Every later proof (oracle inputs, route census, recordings, pixel references)
depends on the original being scriptable and repeatable.

**Symptom.** One save state per frame; frame stepping through a memory breakpoint; a
capture pass that takes most of an hour; references that differ between two runs and
nobody knows whether the game or the emulator changed.

**Evidence.**
- Until 09-22 there was no frame-exact session tool at all; the bridge in use had 33
  tools and no frame advance or screenshot [mem:pcsx2-original-capture; git-d 09-22].
- The fork arrived 10-09: about 200 closed-loop ticks/s; a video pass about 6 min against
  44.7 min before [HH "2026-10-09"].
- The old emulator's states did not load in the new one; 24 tool states were regenerated
  and every reference re-recorded [HH "2026-10-09", "2026-10-10"].
- The old slot states had been saved at the vsync wait, after the iteration's game logic;
  chains started from them ran one update ahead (`rand()` 20 to 56 calls ahead at route
  ends) [HH "2026-10-10" "one-update correction"].
- "Host-timed stops" and "pad latency" recorded as findings were pad-read dropouts of the
  emulators [HH "2026-10-10"].
- Still being fixed in the last week: one-request ticks (11-16), restore-then-run equal to
  a straight run (11-17), a memory-card re-seat without which the run could not save
  (11-17), a host input layer that cleared a pad binding once per run (11-20)
  [git-d; SKILL §8].

**Cost.** Two dedicated dates of migration, at least a week of follow-up, and the
re-recording of everything captured since 09-22 (two and a half weeks of references).

## 5. Per-beat, per-level scope instead of continuous whole-game evidence

**Do instead.** From the first playable area, record *continuous* play of the original
from New Game (a person's takes and a scripted run), replay it in the port tick by tick,
and keep a whole-game function census (reachable / executed by a recording / ported)
as the definition of done. Use start cards only as test fixtures. Design the port's
runtime for all areas at once (one owner per original function, shared hosts), not one
level at a time.

**Why.** Short beats from constructed states hide drift and state carried across areas;
a per-level goal produces per-level code.

**Symptom.** Files and docs named after one area that host others; "translated, not yet
bound" modules piling up; several lanes translating the same function; a route doc per
level; comparisons that pass from cards and fail from New Game.

**Evidence.**
- Routes were captured as beats from save slots and start cards from 09-23 on (161 beats
  by 10-10 [HH "2026-10-10"]); on 11-02 the user asked for one continuous play because the
  per-beat route "looked disjointed ... and drifted in the port" [mem:continuous-runs].
- The first two human takes (11-01) found a list of missing workers and draw methods that
  three lanes fixed in two dates [HH "Latest (2026-11-02)"].
- The title chain regressed unnoticed for a day because "the per-take chains start from
  cards and cannot see state carried from New Game" [SKILL §8].
- The whole-game census existed only on day 181; its first run found 18 + 49 reachable
  functions unported, and 191 ported functions (99,280 bytes) that no recording had ever
  executed [git-p 11-18; port `docs/FINISH_LINE.md` §1].
- Structure debt: 18 port commit subjects say "not yet wired/bound"; 11 are about
  reducing duplicate translations to one owner; later areas were hosted inside first-area
  modules [git-p tallies; subjects such as "AREA02 in the shared runtime"].
- The goal moved six times (first level, drawbridge, first boss, every area, guided run,
  finish line) [retrospective.md §12].

**Cost.** The beat infrastructure and its 161 beats were superseded as the primary
evidence after about five weeks; the duplicate and unbound translations needed merge
work on at least 11 dates. Not separable further.

## 6. Hardware and disc timing read as logic divergences

**Do instead.** Decide on day one what is compared: the game's code, at host I/O speed.
Record the original's I/O timing (per-read drive time, loader reads, sound-bank transfer
answers, pad reads, card events, field phase) *with* each recording and replay it in
comparisons as a comparison-only aid. Label every difference as code, timing or emulator
before a lane touches it.

**Why.** A one-frame difference after a load looks like a game-logic bug and is usually
the disc drive.

**Symptom.** "The voice line ends a frame early"; a mismatch at the same row after every
load; a difference that moves when the emulator version changes.

**Evidence.**
- A row-957 mismatch first read as a voice line ending early was the drive's per-read
  seek time (6 or 7 fields per long seek); the user then chose a comparison-only drive
  replay [HH "2026-10-19"; mem:finish-to-drawbridge].
- After the fork migration "the rest is disc timing (loader read gate, load lengths), the
  pad driver's bytes after a load, the memory-card record ... nothing unexplained"
  [HH "2026-10-10"].
- Field phase: most picture differences between emulator versions were the game's frame
  index and field phase after a longer load, not the renderer [PCSX2_FORK status table].
- The comparison video was rendered four times (10-09, and three on 10-16/17) while frame
  timing was understood [git-d].
- Loader and sound-bank answers had to be recorded for every take before the chain from
  the title was exact (11-19) [git-d; git-p].

**Cost.** At least five lanes named in the log (drive switch, drive replay, field step,
load timing, loader recordings); days each.

Detail: `../ps2/` (timing), `../emulator/` (replay).

## 7. LLM context, doc bloat and builds nobody measured

**Do instead.** Measure the pipeline in week 1 and again monthly (build, gate, port
build, oracle, capture, tokens by context size and model). Keep one short hand-off file
that is *replaced*, an index that says which doc answers what, and move history out.
Lanes hand back near 250k context with a digest. Tools print a verdict and a log path.
Use the cheapest model tier that a measured A/B says does the job. Make builds
incremental before the grind.

**Evidence.**
- 14 days: 20.9 B input-side tokens, 99.6% of turns on the largest model, median context
  271k, 61% of turns above 200k carrying 86% of the tokens, cache rewrites after long
  waits about 19% of cost [PERF §5].
- Doc sizes then: findings 262k tokens, progress 132k, hand-off 31k; "a brief that says
  'read HANDOFF, PCSX2_FORK and PERFORMANCE' can put ~115k tokens into a lane before it
  starts" [PERF §5]. One hand-off paragraph had grown to 18 KB by appending [SKILL §8].
- The progress file's title sits at line 1,436 of 8,343, under five months of newer
  entries, with superseded sections kept [decomp `docs/PROGRESS.md`].
- 83 decomp commits have a subject that starts with the hand-off file's name [git-d].
- The port has 236 docs and about 134k doc lines; one cleanup deleted 15 obsolete docs
  and another updated 45 stale ones [file counts; git-d, git-p 09-27].
- Builds: 625 s decomp build and a 73 s single-command port build on every edit until
  day 179; then 140 s / 4.6 s incremental and 0.5 s [PERF §1, §6].
- Model tiers: on the same seven hard functions the small tier matched 0, the mid tier 1,
  the top tier 5 [PERF §7]. A mid-tier lane recorded an already-scouted run segment for
  about 110k tokens against 270k+ [SKILL §3].

**Cost.** Unknown outside the 14-day window; the build waits alone were paid for 178
calendar days. Detail: `../agents/model_tiers_and_costs.md`, `../agents/docs_system.md`.

## 8. Parallel-load and environment failures

**Do instead.** One container workflow at a time; one emulator user at a time under an
owned lock; never stop a process you did not start; a worktree per lane; never
`git add .`; stage named paths; cap heavy lanes at about three and stagger their gates;
move a lane's scratch before removing its worktree; keep the repo out of cloud-synced
folders; never run exporters that read the linked ELF while a build relinks it.

**Evidence.**
- The container daemon wedged under concurrent runs ("cost 7.5h once"); a wave stalled
  3.6 hours on a permission popup [mem:permuter-campaign-ready; PROGRESS "s84 update"].
- Cloud sync evicted about 19,336 ignored build files; the build failed in 5 seconds; the
  repo was relocated and 65 tool files back-filled; a `--jobs 1` workaround for it stayed
  until day 179 [PROGRESS "PIPELINE VERIFIED"; PERF §6].
- Two shared-index races swept another job's files into a commit [mem:shared-index-commit-race].
- An agent killed another agent's emulator and removed the shared lock
  [mem:stop-only-own-emulator].
- Two test sweeps plus chains drove the load to about 50 on 10 cores; tests timed out
  [SKILL §8].
- `git worktree remove --force` deleted two lanes' scratch, including 152 test cards
  [SKILL §8].
- A chain's agents refused work because the latest user message did not cover it
  [mem:subagents-follow-latest-user-message].
- Usage-limit and CPU pauses: 10-04, 11-04 .. 11-16 [HH; mem:pause-2026-11-04].

## 9. Unbounded verification

**Do instead.** Fix the evidence bar (original-instruction oracle or capture), bound every
sweep, keep default test runs to about 10 seconds with exhaustive variants behind a
switch, and run long smokes only at milestones.

**Evidence.** Mutation sweeps looped until dry for three rounds, the last about 13 M
subagent tokens; default runs had grown to 15-60 s; "not one survivor was a
mistranslation" [mem:mutation-sweeps-bounded]. The full level smoke took about 40 minutes;
the user: "Dont run the long tests because it takes way too much time"
[PERF §6; mem:no-long-tests-by-default]. Test windows stole focus until tests were made
headless (09-23) [mem:tests-headless-short-first-level].

## 10. Exporter chains and stale generated assets

**Do instead.** Treat exported assets as build outputs with a recorded recipe and a
freshness stamp per exporter step; re-export at merges only what the lane listed, in
chain order; check freshness in the test sweep.

**Evidence.** Re-running one exporter at a merge dropped keys a later exporter adds; an
effect-table export had to be guarded against shrinking; "level stopped loading" needed a
scene regeneration script; the freshness tool arrived on day 181 [SKILL §8; git-p 07-31,
11-18]. Detail: `../assets/`.

## 11. User decisions made late

**Do instead.** Put the day-one list in [next_project_plan.md](next_project_plan.md#2-day-one-decisions-to-get-from-the-user)
to the user before any code.

**Evidence (decision, day made, consequence of lateness).**

| Decision | Day | What lateness cost |
|---|---:|---|
| Near-miss C may be committed | 40 | functions sat as opaque stubs; "frontier exhausted" framing |
| Two profiles; the exact GS frame is the measured picture | 125 | a GPU renderer was built first, then a CPU GS model |
| No instruction text in comments/docs; assembly bodies | 125 | 556 committed files with assembly bodies already public |
| Code is the oracle, not hardware timing | 129 | timing differences chased as bugs |
| Tests headless and short | 125 / 160 | focus stealing, hour-long runs |
| Fork a current emulator as a debugging tool | 141 | sink 4 |
| Inline VU0 assembly allowed for VU0-class functions | 160 | the largest blocked class after the wave |
| Continuous runs; keep every recording | 164 / 165 | sink 5 |
| Story scenes play out in the scripted run | 180 | two takes re-recorded |
| Finish line and its scope | 182 | goal moved six times |
| Console SDK manuals are a permitted source | 198 | see below |

**A decision the user was never asked for.** The last row is the inverse of the others:
the rule "no console SDK manuals as sources" was applied on day 153 by an agent that
inferred it from a project goal while reviewing a branch. It was written into memory,
into every brief and into this library as if it were the owner's. Under it a first
version of the sound output's core stage was deleted the day after it was written, and
the subsystem was treated as closed ("no permitted source") for six weeks; the default
sound path still lacks reverb and master volumes because of it. The owner learned of it
on day 198 and withdrew the rule at once. **Do instead:** a rule that removes work or
blocks a subsystem is put to the user before it is applied, recorded as theirs with the
date and their words, and its cost is stated in the same line. A memory note or brief
line that states a rule without saying whose it is, is a lead to check, not a rule.

Sources: the dated memory files and decomp `CLAUDE.md`.

## 12. Asset formats guessed from files

**Do instead.** Decode a format from the code that loads and draws it and from live RAM
of the running original; use file statistics only to find candidates.

**Evidence.** Texture colour: 12 commits between day 1 and day 19 mention palette or
colour, among them a day-1 "no palette" conclusion, a disproved hypothesis, a brute-force
negative result and a "closed door"; it was solved when the draw's own texture state was
read [git-d 05-22 .. 06-09]. Skeleton: one file type was reclassified three times in
three days (rig, then bind pose, then animation clips) and settled from live RAM
[git-d 05-24 .. 05-27]. In the whole decomp log, 54 subjects record an overturned or
negative conclusion [tally by subject]. Detail: `../assets/`.

## 13. AI play scouted before reading the code

**Do instead.** For a scripted run of the original, read the decompiled rule (jump test,
damage table, state machine) before scouting; cap scouts; search timing with emulator
checkpoints and confirm with a straight dry run; plan resources ahead of hard areas.

**Evidence.** One lane spent about 20 scouts on a misread jump rule; the next read the
function and crossed with one jump. A final boss phase took lanes 58 to 68 of 71 and a
fork-back that re-recorded nine earlier takes (g70..g78) for a different weapon. The run could not
save until a card re-seat feature was added to the emulator [SKILL §8; decomp
`docs/FULL_RUN_PLAN.md` headings 15-16, 59-71]. Detail: `../emulator/` (AI play).

---

## What the top five have in common

Each is the same error at a different layer: **a description was trusted in place of the
thing it describes** (a comment in place of the function, a parked note in place of a
compiler experiment, a percentage in place of the linked binary, an emulator's state in
place of a known loop point, a beat in place of the whole game). The project's own name
for the rule is "a label is not evidence" [mem:label-is-not-evidence]. The fixes that
ended each sink were all *mechanical checks that execute the real thing*; they are ranked
in [what_paid_off.md](what_paid_off.md).

## Sources

- decomp repo: `git log` subjects; `docs/PROGRESS.md` ("Current status (2026-06-10)",
  "s84 update", "PIPELINE VERIFIED", "Update — s85", "s85 FINAL", "s86", "s86 (continued)",
  "s86 update", "2026-09-22 UTC"); `docs/HANDOFF.md`; `docs/HANDOFF_HISTORY.md`
  (2026-10-09, 2026-10-10, 2026-10-19, 2026-11-02 sections); `docs/PIPELINE_PERF.md`
  (sections 1, 5, 6, 7, 8); `docs/PS2_DECOMP_PLAYBOOK.md`;
  `docs/fanout/MATCHING_REFERENCE.md` (sections 3, 5, 11); `docs/PCSX2_FORK.md` (status
  table); `docs/FULL_RUN_PLAN.md` (headings); `.claude/skills/orchestrator/SKILL.md`
  (sections 3, 8)
- port repo: `git log` subjects; `CLAUDE.md`; `docs/FIRST_LEVEL_AUDIT.md` (sections 1-3);
  `docs/FINISH_LINE.md` (section 1); `docs/PERFORMANCE.md` (section 1)
- project memory: walls-are-usually-our-bugs, label-is-not-evidence,
  port-claims-unreliable, hundred-percent-wrong-binary, hoisted-hi-symbolization,
  cleanbuild-byteid-broken, verify-all-match-stage-stale, functions-csv-unreliable,
  branch-likely-unlock, m2c-permuter-pipeline, readable-c-frontier-exhausted,
  permuter-campaign-ready, first-level-fidelity-priority, pcsx2-original-capture,
  mutation-sweeps-bounded, shared-index-commit-race, stop-only-own-emulator,
  subagents-follow-latest-user-message, continuous-runs, finish-to-drawbridge,
  no-long-tests-by-default, tests-headless-short-first-level, asm-bodies-decision
