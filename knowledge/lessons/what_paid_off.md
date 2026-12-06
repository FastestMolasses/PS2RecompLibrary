# What paid off: the highest-leverage investments, ranked, with their yield

Use this when you decide what to build or copy first on a new PS2 decomp + port. Each
entry says what the investment was, the yield the record shows, the day it arrived in the
first project, and the earliest day it could arrive now that this library exists. The
mirror image is [time_sinks.md](time_sinks.md); the order of work that follows from both
is [next_project_plan.md](next_project_plan.md).

All entries are **project lessons** from one game (Extermination). Evidence tags are
defined in [retrospective.md](retrospective.md#how-to-read-the-evidence-tags). "Day" counts
calendar days from the first commit (day 1 = 2026-05-22; the last finish-line merge is
day 183). "Could be" is a judgment, not a measurement. Entry 18 is the exception: it comes
from the emulator fork and from this library, after the project.

## Summary table

| # | Investment | Arrived | Could be | Transfers |
|---:|---|---:|---:|---|
| 1 | Byte-identical link gate with assembly fill | day 2-3 | day 2-3 | fully (`../../tools/decomp`) |
| 2 | Original-instruction oracle + EE float model | day 124 | week 2 | fully (`../../tools/oracle`, `../../tools/eefloat`) |
| 3 | Debugging emulator: deterministic, scriptable, hidden | day 141 | week 1 | fully (`../emulator/`) |
| 4 | Continuous recordings, tick-by-tick replay, whole-game census | day 164 / 181 | first playable area | method fully; tools need config |
| 5 | "A label is not evidence": claim audits, fail-stop, finders | day 71 / 124 | day 1 | fully (rules, templates) |
| 6 | Pipeline-audit tools (fix inputs before blaming the compiler) | day 67-125 | day 1-5 | fully for the same toolchain |
| 7 | Per-file compiler routing, several point releases, SDK compiler | day ~28-31 | day 1 | method fully; idioms per compiler |
| 8 | NEARMISS: readable near-miss C that never enters the link | day 40 | day 5 | fully |
| 9 | Agent waves with a server-side integrator; one agent per function | day 29 / 159 | day 5 | fully (`../agents/`, `../../tools/match`) |
| 10 | Route and function census as the definition of "done" | day 125 | with item 3 | method fully |
| 11 | Exact CPU GS model + conformance harness + pixel harness | day 130-140 | port start | fully (`../../runtime`, `../../tools/gs`) |
| 12 | Port structure taken from the original frame machine | day 124-125 | port start | method; code partly |
| 13 | Measured pipeline, orchestrator skill, worktree lanes, model tiers | day 179 | week 1 | fully (`../agents/`, `../../templates`) |
| 14 | Asset extractors early; lossless repacker; source-built disc | day 1 / 140 | day 1 / month 1 | method; formats do not |
| 15 | Start-point saves through the original load path | day 151-160 | first save RE | method; code partly |
| 16 | Leak guard and hard rules in every brief | day 125 | day 1 | fully |
| 17 | Writing lessons down in the same session (playbook, memory) | day 70 | day 1 | fully |
| 18 | A generated test program for the emulator tooling; CI on three systems for tool and library | after the project | with the tool's first test | fully (the fork ships it; `../../PLATFORMS.md`) |
| 19 | An exactness audit of the measuring instrument: a claim inventory, a reference no stop touches, whole end states, controls that must fail | after the project | before the first capture is cited | method fully (a port audit too) |

---

## 1. Byte-identical link gate with assembly fill (day 2-3)

**What.** Every function is a source unit: compiled C when it matches, otherwise the
locally split assembly fills its slot. The linked boot ELF and every overlay must equal
the original byte for byte; one command checks it.

**Yield.**
- Boot ELF identical on day 2, 19/19 overlays on day 3 [git-d]. It stayed identical
  "on every one of 46 commits" of the heaviest audit session [PROGRESS "s85 FINAL"].
- It is the only check that caught the false positives: 4 of 5 objdiff-100% candidates
  broke the ELF [MATCHING_REFERENCE §5]; an oversized function that objdiff scored 100%
  [mem:cleanbuild-byteid-broken].
- It made NEARMISS (item 8) and the source-built disc (item 14) possible.

**Keep doing.** Add from day 1 what took months here: the size guard, "a compiled object
may supply `.text` and nothing else" unless its data is pinned, a provenance audit of
which object the linker used, and a scheduled clean build. Detail: `../decomp/`.

## 2. Original-instruction oracle and the EE float model (day 124; could be week 2)

**What.** A bounded interpreter for the console CPU, written by us, that runs the
*original* function over a captured RAM image and compares every byte it writes with the
native translation; plus a measured model of the console's non-IEEE float behaviour that
both sides share.

**Yield.**
- 87 oracle test files on the first date, 401 by the end [git-p file-add dates; file count].
- The first-level census went from 187 live functions of 706 (09-23) to 640 (09-26) and
  708 = 96.9% (09-29) [mem:first-level-census].
- It corrected the decomp as well as the port: at least 17 NEARMISS bodies in two weeks
  [git-d 09-26, 09-27].
- A whole-world variant ran the original player stage unmodified at about 0.35 s per
  frame and produced findings that no reading had (an authored surface byte the export
  dropped; a wrong argument in a NEARMISS body) [mem:whole-world-ee-harness].
- Quick runs take seconds (3.5-10 s) [PERF §1], so every lane can run them per change.

**Prerequisite.** One RAM snapshot and the boot ELF. Nothing about the port. It could
have existed before the first port was written (sink 1 in [time_sinks.md](time_sinks.md)).

**Guard that mattered.** Each oracle records every byte the original writes and fails if
one lies outside the compared set [mem:whole-world-ee-harness]. Detail: `../recomp/`.

## 3. The debugging emulator (day 141; could be week 1)

**What.** A current emulator build with an agent interface: hidden runs, run to N ticks /
N vsyncs / the Nth hit of a PC in one request, exact save states, a per-frame store with
verified rewind, a divergence finder, write logging, coverage probes with no observer
effect, an emulated-time audio tap, exact GS field reads, session ownership and a run
lock. It is a separate GPL tool behind a firewall: agents that read its source never
write port or decomp code.

**Yield.**
- About 200 closed-loop ticks/s and 280 free vsyncs/s; a comparison-video pass in about
  6 minutes against 44.7 [HH "2026-10-09"].
- With its field phase matched, 1,152 of 1,173 older reference captures reproduced bit
  for bit, and 906 of 906 GS conformance tests [HH "2026-10-09", "2026-10-10"].
- It made everything in items 4 and 10 possible: route capture, function coverage, human
  takes, the scripted full run (79 takes, each replay-exact), per-read drive timing
  tables, checkpoint searches for timing-critical actions [HANDOFF; SKILL §8].

**Now.** The fork and its docs exist, generalized so that it holds no game and no
machine settings; a new game needs a profile file with its addresses (main-loop top,
loop counter, pad word), the user's BIOS folder and one base ini, not a new emulator.
Detail: `../emulator/` ([debug_fork.md](../emulator/debug_fork.md) sections 5 and 12).

**What the generalization cost, and the lesson.** Making the fork fit for other games
after the fact took one agent lane under an hour of wall time plus a build, because the
engine was already game-agnostic: only names, defaults, the client's assumptions and the
docs had leaked the game and the machine. Every tool that drove it then had to be
adapted, unverified until an emulator run. On the next tool, keep game knowledge in a
profile file and personal paths in environment variables from the first commit
([fork_history_lessons.md](../emulator/fork_history_lessons.md) section 3).

## 4. Continuous recordings, tick-by-tick replay, whole-game census (day 164 / 181)

**What.** A person's play and a scripted run recorded on the original as continuous takes
from New Game (inputs, `rand()` state, world clock, card, drive timing); the port replays
a chain of takes from the title and compares state every tick; a census classifies every
reachable original function as ported / replaced on purpose / unreachable and records
which recordings executed it.

**Yield.**
- The first two takes exposed the gaps of seven areas; a fix loop of two dates brought a
  50-minute take to 170,833 of 170,833 ticks [HH "Latest (2026-11-02)"].
- Final: the chain from the title exact on 1,464 segments, 674,917 ticks [HANDOFF].
- The census's first run found 18 + 49 unported reachable functions; four dates later
  both lists were empty (P 2486, C 549, D 366) [git-d 11-18; HANDOFF].
- It produced the finish-line list mechanically: 191 ported functions no recording had
  executed [port `docs/FINISH_LINE.md` §1].
- With all of it in place the six second-half areas took four dates
  [retrospective.md §10].

**Earliest.** As soon as the emulator (item 3) runs the game and the port reaches first
control. Record the human run early: it is the cheapest QA the project had.

## 5. "A label is not evidence" (day 71 as an audit, day 124 as a rule; could be day 1)

**What.** A claim (comment, doc line, parked note, agent report, percentage) counts only
when something executed the original. In the port: missing workers fail-stop; removed
fabrications are left inert, not replaced by new inventions; choices are marked as
choices.

**Yield.**
- 203 corrected port claims in five rounds [git-p 07-31].
- A classifier that called a register-move idiom "hand-written SIMD" was fixed: the
  "genuinely impossible" set fell from 30 to 1, and 33 of 33 candidates produced readable
  C, 10 byte-matched [mem:label-is-not-evidence].
- Fail-stop finders swept the finished port: 201 start cards, 176 door destinations, all
  12 save terminals, 87 skippable scene chains, the arsenal [HANDOFF "Progress 2026-11-20"].

**Corollaries the record paid for:** validate a detector on a known positive first; never
size a class by the raw pattern count; run an audit at least twice; a wrong "fix" is worse
than an honest unknown [MATCHING_REFERENCE §11]. Detail: `../00_principles.md`.

## 6. Pipeline-audit tools: fix the inputs before blaming the compiler (days 67-125)

**What.** Small checks and normalisers around the splitter, assembler and linker:
invented-symbol and missed-symbol repair in the expected object, a prototype vote across
byte-matched files, jump-table data generated with each expected object, local `.rodata`
pinned at original addresses, relocation normalisers, same-translation-unit static
callees, a size guard, a provenance audit, a derived status table.

**Yield.**
- 242 byte-matches in five dates from input fixes [mem:walls-are-usually-our-bugs].
- Local data pinning: 88 more units linked from C in one commit, then the jump-table
  dispatchers [git-d 09-23].
- The 50 units whose C was silently replaced by assembly were found by the provenance
  audit and rewritten: 46 byte-matched [git-d 10-20].
- 82 + 46 callee signatures reconciled with how the original calls them
  [git-d batches 44, 53].

**Earliest.** Day 1 to 5 for the same toolchain: the tools are in `../../tools/decomp`
and `../../tools/match` (check each tool's status in its folder README).

## 7. Per-file compiler routing and several point releases (day ~28-31; could be day 1)

**What.** A first-line directive selects the compiler and flags per file; the SDK region
is recognized by its codegen and built with the SDK's compiler; several point releases of
the game compiler are installed.

**Yield.**
- The SDK compiler matched about 131 functions as soon as it was integrated, and stock
  library code (libc, libgcc, soft-float) matched by reconstructing the upstream source
  [PROGRESS "Current status"; PLAYBOOK §4].
- A second point release of the game compiler matched the family the default mis-filled;
  it ended up on 2,132 files [mem:mwcc233-idiom13-unlock; directive grep].
- Routing by codegen tell-tales rather than address fixed functions parked in the wrong
  lane [PROGRESS "s86 (continued)"].

**Earliest.** Day 1: identify both compilers and collect every available point release
before the first wave. Detail: `../compilers/`.

## 8. NEARMISS: readable near-miss C outside the link (day 40; could be day 5)

**What.** A file whose first line carries a marker is treated like a stub by the build
(the original bytes still fill its slot) but holds body-correct readable C with a header
that states the residual.

**Yield.**
- 47 harvest waves in two dates [git-d 06-30, 07-01]; readable C rose to 90.9% by day 69
  and 99.5% by day 72 while the ELF stayed identical [PROGRESS "Update — s85", "s86 update"].
- It gave port agents ground truth for functions that were still "blocked", which was the
  user's reason for matching at all [mem:nearmiss-readable-c].
- It became the queue of the later wave (item 9): 498 of them were byte-matched in two
  dates.

**Caveat with evidence.** NEARMISS C can be wrong; at least 17 bodies were corrected once
an oracle existed. A NEARMISS body used by the port should pass an oracle (item 2).
The marker must be the file's first line: a comment above it once broke the link
[mem:include-asm-first-line]. Detail: `../decomp/`.

## 9. Agent waves with a server-side integrator (day 29; one agent per function day 159)

**What.** Many agents work in scratch on one function each; an integrator re-measures
every result itself, applies the guards, links, bisects a failing batch, restores source
on failure, and requeues what was not reached.

**Yield.**
- About 502 functions to readable matched C in one session of five dates
  [PROGRESS "s84 update"].
- 10-27/28: 498 NEARMISS byte-matched and 51 assembly bodies replaced in 44 batches, then
  174 functions decompiled from assembly-word bodies [mem:matching-wave-end-2026-10-28;
  git-d].
- Measured yields to plan with: fresh-stub producer about 4 matches per 12 minutes at
  ~25% yield early; seeded permuter 50-67% on the crackable class, about 8 matches per
  million tokens; top-tier model 5 of 7 hard functions at 79k tokens per match
  [mem:permuter-campaign-ready; PROGRESS "s84 update"; PERF §7].

**Rules that made it safe:** never trust an agent's score; diff the input list against
the results and requeue the gap; resumable runs; an escape hatch for structural problems
[PLAYBOOK §7]. Detail: `../agents/`, `../../tools/match`.

## 10. A census as the definition of "done" (day 125)

**What.** Count-probe coverage of the original over a recorded route gives the list of
functions that route executes; each is classified live / verified-unbound / unverified /
stand-in / missing; gap lanes work the list.

**Yield.** The first level became a number: 1,184 functions executed, 706 of them game
functions, 41 gap lanes; 26% live to 97% in seven days [mem:first-level-census]. The
same idea at whole-game scale is item 4.

## 11. Exact CPU GS model, conformance harness, pixel harness (days 130-140)

**What.** A clean-room software model of the console's rasterizer measured against the
emulator's software renderer with designed packets, then against whole displayed fields.

**Yield.**
- 906 of 906 conformance tests bit-exact on the reference [HH "2026-10-10"].
- "A number for looks like": displayed fields compared bit for bit (16 of 19 points
  exact on 10-10; the rest were reference hitches) [git-p 09-29; HH "2026-10-10"].
- Exact-preserving optimisation brought the first two areas to full speed on the
  development machine [port `docs/PERFORMANCE.md` §1].
- A GPU version reproduced 82 of 82 frames byte-identically (demo; slower in wall time
  than six CPU workers on that machine; energy not measured) [HANDOFF].

**Transfers.** The rasterizer and harness do not depend on the game. `../../runtime`,
`../../tools/gs`, `../ps2/`.

## 12. Port structure taken from the original frame machine (days 124-125)

**What.** The original per-frame call order was measured in the emulator first; the port's
scene coordinator, actor pool and owner model were then built as translations of that
machine, with one canonical storage per original global block and "no second copy".

**Yield.** Thirteen coordinator steps landed in two dates and replaced hand-written glue;
later areas plugged into the same hosts [port `docs/SCENE_COORDINATOR_DESIGN.md` §10].
The measured trace overturned a standing note ("one live actor" was 49-52 owners per
frame) [PROGRESS "s87"]. Detail: `../recomp/`.

## 13. Measured pipeline, orchestrator skill, worktree lanes, model tiers (day 179)

**Yield.** Decomp build 625 s to 140-184 s and 4.6 s incremental; gate 155 s to about
63 s; port build 73 s to 0.3-0.5 s; take checks 1.86x faster without picture-only work;
tool output cut 4-20x; tiers chosen by A/B (0 / 1 / 5 of 7) [PERF §1, §3, §6, §7]. The
skill's "pitfalls already paid for" list is the cheapest thing in this library to reuse
[SKILL §8]. Detail: `../agents/orchestration.md`, `../../templates`.

**Could be week 1.** None of it depends on the game.

## 14. Asset extractors on day 1; lossless repacker; source-built disc (day 1 / 140)

**Yield.** Archive, audio, texture and model extractors on day 1 fed all later RE and the
port's asset exports [git-d 05-22]. The repacker, editable assets, mod packs and a
source-built disc landed in one date and the disc was re-proven SHA-256-equal on day 183
[git-d 10-08; HANDOFF]. Taking texels from disc-rebuilt GS memory removed the dependence
on captured save states [git-d 09-28]. The method transfers; the formats do not
(`../assets/`).

## 15. Start-point saves through the original load path (days 151-160)

**Yield.** Any area could be entered instantly as a loaded game; it also forced real
save/load to exist (the port's save equals the original's byte for byte) and fed the
fail-stop finders with 201 cards [git-p 10-20 .. 11-01; HANDOFF].

## 16. Leak guard and hard rules in every brief (day 125; could be day 1)

**Yield.** A staged-diff scan that rejects instruction text; a hard-rules block pasted
into every lane brief [SKILL §5]. It arrived after 556 files with assembly bodies were
already in a public repository [mem:asm-bodies-decision]. On day 1 it costs nothing.

## 17. Writing lessons down in the same session (day 70 onward)

**Yield.** The portable playbook written at the end of the audit phase, the dated memory
notes of decisions and reversals, and the orchestrator skill are the direct sources of
this library. The cost of *not* pruning them is sink 7 in [time_sinks.md](time_sinks.md):
keep a short replaced hand-off, an index, and move history out.

---

## 18. A generated test program and CI on three systems (after the project; could be the tool's first week)

**Yield.** Two cheap additions each found defects on their first run that months of use
had not.

- *A self-contained test program* (*tool*: the emulator fork's `agent/tests/testprog`, a
  Python script that writes a tiny PS2 program with a loop top, counters, a generator
  and a timer read; no SDK, no game data). The fork's determinism tests had needed a
  commercial disc, so nobody else could run them. On the test program they run for
  anyone with a build and a BIOS, and its first run exposed an exactness defect the
  commercial game had hidden by luck: arming the tick PC moved emulated timing by a few
  cycles, and that game's tick block happened to round the same either way (the fork's
  `agent/docs/DETERMINISM.md`, "Whole probe blocks"; fixed in fork 0.8.0,
  [../emulator/determinism_and_replay.md](../emulator/determinism_and_replay.md)).
- *CI on Linux, macOS and Windows, with no emulator, disc or compiler.* The fork's first
  runs found two errors that only Apple's compiler had accepted (a missing header and a
  container type one standard library cannot instantiate), an include-order error under
  MSVC, and path and process differences in its tests on Windows (the fork's
  `agent/docs/TESTS.md`, "Reference results"). The library's first runs found a
  Python 3.12-only construct in a tool that claimed 3.11, host path separators inside
  manifests and digests, POSIX-only code that failed on a missing constant, a test that
  failed in every scaffolded project, and text read without a named encoding
  ([../../PLATFORMS.md](../../PLATFORMS.md)).

**Rule for the next tool.** A test that needs material only its author owns is not run by
anyone else, and one lucky subject can pass a broken property: build the smallest
synthetic subject that makes the property *visible* (here, a timer read in the loop),
and run everything that needs no private input on every host from the first commit.

---

## 19. An exactness audit: inventory every claim, then try to break each (after the project; could be before the first cited capture)

**Yield.** The emulator fork had passing determinism tests, months of use and a doc that
said "exact" in many places. One audit (the fork's `agent/docs/EXACTNESS.md`) inventoried
93 claims and found 17 false or unprovable as written, among them the tool's strongest
word ("verified") passing replays that stood at another emulated instant, and recordings
that did not say which machine made them ([../emulator/exactness.md](../emulator/exactness.md)).
None of it had failed a test, because no test could see it. The method is not about
emulators: a port's fidelity claims have the same shape.

How it was run (**method**; each step found defects the others could not):

1. **Inventory the claims before measuring anything.** Read every doc, tool description,
   code comment and test label; write each claim down with where it is stated, the check
   that stands behind it, what that check compares (units, horizon, configuration), and
   an experiment that would falsify it. Words like "exact", "read-only", "no effect",
   "verified", "by construction" are claims. The list alone exposed claims with no check
   at all and check labels that said more than the code under them (a "logs the writer"
   check that tested only a count, a "round trip" that wrote back the value it had read,
   a status field named `exact` that was a constant).
2. **Build a reference that the instrument does not touch.** Every existing baseline
   stopped and hashed at each tick or vsync, so "stepping changes nothing" had only ever
   been compared with more stepping. One run with no stop inside, compared at its end,
   is what tied the stepped baseline to the undisturbed machine.
3. **Compare the widest state you can get, entry by entry, not only a digest.** The
   hash everybody compared covered memory and registers, not time (the cycle counters),
   the GS, the event schedule or device internals; equal hashes had been read as equal
   machines. The audit compared every entry of a save state taken at the end, plus GS
   memory. That wide comparison also found its own false alarms (two fields of a state
   that are not machine state), which had to be understood and neutralised with guards,
   not ignored: a comparison nobody has seen differ, and one that differs for reasons
   nobody explained, are both unproven.
4. **Every check gets a control that must fail.** One flipped bit, one cycle count off by
   one, the old timing model, a recording from another configuration: each comparison
   was shown to see a violation before its "equal" was believed.
5. **Vary what was assumed constant.** Settings, host load, the renderer, a second
   client, random stop times. Four settings everybody had left at their defaults turned
   out to define the machine's history, and nothing recorded them.
6. **Give every claim a status and keep the ledger**: proven, proven with limits (which
   limit), disproved and fixed, disproved and documented (the doc now says what holds),
   untested (with the experiment that would decide it). A claim that cannot be made true
   is rewritten until it says exactly what holds. "Untested" is a legitimate row;
   "exact" without a row is not.

**Why existing tests missed all of it.** They compared like with like (armed against
armed, stepped against stepped), compared a digest that could not see the difference,
had no failing control, and ran under one configuration. A green suite proved that runs
agreed with each other, not that they agreed with the unobserved machine.

**The audit had blind spots of its own, and a second pass found them** (the fork's
0.11.0 follow-up; the ledger grew to 111 claims). Its whole-state comparison had only
ever run inside one process, so it never saw that a state file held host addresses and
differed between processes while the machines were equal; and its "second client" was
the first client's connection, so one finding (a blocking run does not answer a second
connection) was the test's own lock, and three rows claimed more than was run. Both fell
to the same two steps applied to the audit itself: vary what the instrument held
constant (the process), and give the instrument a control (the second connection must be
shown to be one: its poll count during a blocking run must be above zero). The pass also
measured the audit's first open items, saves at awkward moments, on a route from
power-on: an "untested" row is a work list, not a caveat to live with.

**For a port.** The same audit applies to "matches the original": inventory the claims
in the fidelity list, name what each test compares and over which ticks, add a control
that must fail (perturb the translation), compare whole state where a per-tick row
compares a few words, and give each claim a status
([../recomp/fidelity_method.md](../recomp/fidelity_method.md)). Extermination example of
the same failure on the port side: a movie's framing was wrong for months under a
fidelity entry that said "picture: not compared".

---

## What did not pay off (as far as the record shows)

| Investment | Evidence |
|---|---|
| Unbounded mutation sweeps | three rounds, ~13 M tokens in the last, no mistranslation found [mem:mutation-sweeps-bounded] |
| The permuter on delay-slot residuals | its score is anti-correlated with objdiff for that class [PROGRESS "s85 FINAL" Next] |
| The permuter on the SDK compiler's colouring | 5 cleanest tested, none reached zero [PROGRESS "s84 continuation"]; the docs do not record a retest |
| The small model tier for matching | 0 of 15 [PERF §7] |
| Global scratchpad symbolization | net -6, reverted; it is a per-file lever (12 improved, 21 worse, 14 unchanged of 47) [PROGRESS "s85 FINAL"; mem:walls-are-usually-our-bugs] |
| Folding many reads into one emulator request | slower (68-84 vs 91 ticks/s) [PERF §8] |
| Per-beat start cards as the primary evidence | superseded by continuous runs [mem:continuous-runs] |
| A third-party static recompiler | evaluated and declined (licence, host floats, no run-time code loading, inexact GS) [mem:no-ps2recomp] |

## Sources

- decomp repo: `git log` subjects; `docs/PROGRESS.md` (sections named in the tags);
  `docs/HANDOFF.md`; `docs/HANDOFF_HISTORY.md`; `docs/PIPELINE_PERF.md`;
  `docs/PS2_DECOMP_PLAYBOOK.md`; `docs/fanout/MATCHING_REFERENCE.md`;
  `.claude/skills/orchestrator/SKILL.md`
- port repo: `git log` subjects and file-add dates; `docs/SCENE_COORDINATOR_DESIGN.md`
  (section 10); `docs/FINISH_LINE.md` (section 1); `docs/PERFORMANCE.md` (section 1)
- fork `agent/docs/TESTS.md` ("The test program", "Reference results"), fork `agent/docs/DETERMINISM.md` ("Whole probe blocks"), fork `agent/docs/CHANGELOG.md` (0.7.0, 0.8.0, 0.10.0, 0.11.0), fork `agent/docs/EXACTNESS.md` (the instruments, the defects of the audit and of the follow-up, the inventory as found and its "Holes noticed"); this library's `PLATFORMS.md`
- project memory: the files named in the tags
