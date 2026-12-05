# Model tiers and measured costs (LLM, CPU, memory, wall time)

Use this when you choose which model runs a lane, when a session feels slow or
expensive, or when you plan pipeline work. Every number is **measured on Extermination**
unless marked *estimate*; the machine was an Apple M1 Pro (8 performance + 2 efficiency
cores, 32 GB) and was busy during most measurements, so wall times are upper bounds.
Re-measure on the next project and keep the results in its `docs/PIPELINE_PERF.md`
([template](../../templates/project/docs/PIPELINE_PERF.md)).

## 1. Tiers

Tier names used in this library: **strongest**, **strong**, **mid**, **small**.
Historical names once, for reading the source docs: strongest = "Fable", strong =
"Opus", mid = "Sonnet", small = "Haiku" (as of late 2026). Model line-ups change; keep
the method (section 2), not the names.

| Lane type | Tier that did it well | Evidence |
|---|---|---|
| Byte matching (all near-misses) | **strongest** | trial below: 5 of the 7 hardest vs mid 1, small 0 |
| Integrating matches, reconciling registries, running the gate | **mid** | the split decided with the trial; the source docs record no failure of it (**unverified** beyond that) |
| Performance research, design and the important optimization decisions | **strongest** (user's instruction); implementing a decided plan may go to strong/mid, the decision and its review stay | project convention |
| Fidelity decisions, oracle design, new reverse engineering, capture and route design, scouting new gameplay beats, orchestration | **strong** | default through the project (99.6% of turns before tiering) |
| Recording a scripted gameplay segment that is already scouted and registered (dry run, take, verify, labels) | **mid** | done on the first try at ~110k tokens vs 270k+ for the strong-tier lanes |
| Docs/index upkeep, exporter runs, census and registry reconciliation, doc edits from given findings | **mid** | project convention |
| Reviews of another agent's branch before merge | **mid** | chosen to save the user's usage; produced usable merge verdicts |
| Run a gate and report the verdict lines, worktree setup and cleanup, conflict-free merges, log triage, waiting on a long job | **small** | project convention |

Rules:

- Pick the cheapest tier that does the job, and **A/B before switching a whole lane
  class** (section 2).
- Policy questions do not go to any model tier: they go to the user.
- The lane tool takes tier aliases; name the tier explicitly in every launch.

## 2. The model-tier trial for byte matching (the method to repeat)

Same brief for every arm, 25 compile attempts per function, scratch only, a stratified
random set of 15 near-miss functions (fixed seed, list kept).

| Arm | Functions | Byte-identical | Tokens (subagent total) | Tokens per match |
|---|---|---|---|---|
| small | 15 | 0 | 146k | - |
| mid | 15 | 1 (plus one 96.6 → 99.93) | 185k | 185k |
| strongest | the 7 hardest (< 95%) | 5 | 393k | 79k |

On the same 7 functions: small 0, mid 1, strongest 5. **Decision:** matching waves go to
the strongest tier (scratch only, one compile per probe, multi-variant probe files);
integration and the gate go to a mid-tier lane; the small tier is not used for matching.

Waves after the trial (strongest tier, scratch only, ~250k context each): wave 1 (the 9
highest remaining near-misses, 98-99.6%) gave 6 byte-identical + 2 improved for 339k
tokens; wave 2 (the next 7) gave 1 + 3 improved for ~330k. Yield falls as the easy
residuals are used up; what remains is register colouring and unit-order effects.

Lessons from the arms (**tool behaviour**, project harness): build objects are often
stale (rebuild before ranking); a file using symbolized scratchpad externs must be
scored against the equally symbolized expected object; the objdiff CLI can under-report
mismatched rows, so confirm a 100% with a relocation-masked word compare and a size
check.

Earlier fan-out yields, for planning (compiler: mwccps2 2.3 builds; ee-gcc 2.9):

| Technique | Yield | Note |
|---|---|---|
| m2c base + idiom hand-finish, candidates at ≥85% baseline | ~9% to true 100% | low baseline is not "unmatchable"; agents fix signature/type bugs worth 55% → 96% |
| Re-attack after an overturned "wall" with the trigger stated in the prompt | 58% (7 of 12) | the prompt named matched exemplars |
| Per-file alternate compiler point release on one residual family | 70-100% per wave at first, then mined out | historical per-region yield overestimates fresh yield |
| Re-decoding parked near-misses from scratch | ~28% (4 of 14) | "regalloc walls" were often imperfect decodes |
| Permuter on the crackable class only (GPR naming/order, save order) | 50-67%; ~8 matches per million agent tokens vs ~1.4 for producer waves | it runs in the container and burns almost no agent tokens; useless on FP colouring and delay-slot residuals |
| Permuter unfiltered | ~6% (2 of 31) | filter first |
| ee-gcc SDK lane | ~20% sustainable, declining 44 → 25 → 19 → 0% | a wall-aware ranking predicted matchability |

Details and the idioms: [../compilers/matching_triage.md](../compilers/matching_triage.md),
[../compilers/permuter.md](../compilers/permuter.md).

## 3. Where the LLM cost goes

Measured from 14 days of local transcripts (356 transcripts, 59,666 assistant turns):

| Measure | Value |
|---|---|
| Input-side tokens | 20.9 B (97% cache reads, 605 M cache writes, 0.1 M uncached) |
| Output tokens | 48.9 M |
| Weighted cost share (cache read 0.1x, cache write 1.25x, output 5x input) | cache reads 67%, cache writes 25%, output 8% |
| Context per turn | median 271k, p90 753k, p99 940k; main sessions median 444k, subagents 224k |
| Turns above 200k context | 61% of turns, 86% of input-side tokens |
| Cache rewrites | 1,010 turns wrote >50k tokens each (a cache that expired during a long wait, or a resumed session): 77% of cache writes, ~19% of total cost |
| Tool output into context | shell 69 M characters (stream-editor prints 25 M, grep 14 M, cat 13 M, python 6 M); three capture/smoke tools ~1 M each |
| Always-loaded context | the two project instruction files + the memory index: ~11k tokens on every turn |

**The largest cost is context, not CPU.** What to change, by expected saving:

1. **Short lanes, fresh context.** A lane that hands off at ~250k with a 2-3k-token
   digest and continues fresh pays roughly 40% less than one that runs on to 600k+
   (*estimate* from the distribution). The orchestrator delegates reading.
2. **No waits longer than the prompt-cache lifetime (5 minutes here) on a large
   context.** A wait on a 10-minute build rewrites the whole context afterwards. Make
   builds fast (section 5), or give the wait to a small-tier subagent that reports one
   line.
3. **Quiet tools.** Tools print a verdict and the path of the full log. Lanes use
   `tail -n 20`, `grep -c`, `wc -l`, not `cat`. The wrapper is
   [tools/testing/quiet.py](../../tools/testing/quiet.py).
4. **Digests instead of whole docs.** One `INDEX.md` per repo; a HANDOFF capped at ~3k
   tokens; a trimmed memory index; briefs that name a section
   ([docs_system.md](docs_system.md), [lane_briefs.md](lane_briefs.md)).
5. **Model tiers** (section 1).

Token cost per lane type (order of magnitude, one lane to its hand-back):

| Lane | Tokens |
|---|---|
| Matching wave, strongest tier, ~9 functions | ~330-390k subagent total |
| Scripted gameplay segment, already scouted, mid tier | ~110k |
| Gameplay scouting / new beats, strong tier | 270k+ (lanes that ignored the budget reached 345-440k of context) |
| One unbounded mutation-sweep round across lanes | ~13M (and it did not converge: bound such loops) |

## 4. Quiet-output rules

- Every test target prints a compact summary: one PASS/FAIL line per check (cut to 130
  characters), compiler warnings, a footer with the log path; on failure the first
  failing detail and the last 12 lines. Checks and exit codes unchanged; a variable
  restores full output.
- Measured before → after: a level smoke 18,028 → 4,252 bytes; a start test 2,261 → 373;
  a control test 5,650 → 277. The decomp build log went 6,894 → 1,146 lines (297 → 47 KB).
- A replay tool shows a failed beat's first three problems and writes the rest to a file.
- Reading more of the same output is not free: fetching a few hundred thousand characters
  of logs into context costs more than the build that produced them.

## 5. Measured pipeline costs and the optimizations that paid

| Stage | Before | After | What changed | Equality proof |
|---|---|---|---|---|
| Decomp build, ~2,770 units | 625 s (one core in the container VM) | 140-184 s cold; then **incremental: 1.5 s no-op, 4.6 s one unit touched, ~119 s cold** | 8 units at a time in one container; then a per-unit content-hash cache | `diff -r` of the object trees against the serial build: identical; gate passes |
| Decomp gate | 155 s | 91 s, later ~63 s | filler assembly with 8 jobs | filler objects identical; all stages pass |
| Port build | 73 s on one core (one compiler command for ~450 files) | 14-23 s clean, **0.3-0.5 s after one `.c` edit**, 3.7 s after a header | per-object incremental build with `-j8` | `cmp` of the executables: identical |
| Take check, 17,212 ticks | 102-108 s (159 ticks/s) | 55 s (1.86x) | a headless switch that skips picture-only work | per-frame state digests identical with and without it, over ~19k frames |
| Port game logic | 172 ticks/s over 120k ticks | 210 ticks/s | profile-led exact changes (a hot vector path inlined, bounded scans) | every replay check identical between old and new binary |
| Lane worktree setup | by hand | 0.2 s for ~1,280 links | `worktree_link.py` | same links as the hand-made mirror |
| Emulator closed loop | ~91 ticks/s hidden (4-6 round trips per tick) | 94.6 ticks/s with one request per tick | a pad + step + reads command in the fork | 8 identical runs idle and under load |

Other measured facts worth planning around:

- **Emulator speed:** ~91 ticks/s hidden as a closed loop, ~26 visible, 12.9 with the
  frame limiter; the fork's ceiling is ~200 ticks/s stepping and 279 vsyncs/s free run.
  Emulation dominates (~12 ms per tick), so batching requests gave ~4%, not the hoped
  2x; folding ~1000 scattered reads into the step request was **slower** (the server
  pays per read run). One instance uses about one core hidden; a visible run costs ~3.5x.
- **Oracle quick runs are seconds** (2-10 s wall each). Long oracle times are the full
  sweeps and mutation sweeps. A quoted "19 minutes" for one quick test did not
  reproduce: re-measure before optimizing.
- **Oracle workers over-parallelize.** 8 forked workers by default: one test took 2 jobs
  9.4 s / 2.3 GB vs 8 jobs 10.2 s / 6.1 GB; another 12.8 / 10.6 / 7.2 s and 1.9 / 3.2 /
  5.3 GB at 2 / 4 / 8 jobs. Lanes running beside others set 4 jobs; short-case tests cap
  their own. Results do not depend on the job count.
- **Python oracle profile:** 44% of self time in the float model, 44% in the interpreter
  loop. *Estimates, not built:* a C float model behind the same functions ~1.7x overall,
  a decode cache ~1.5-2x on the other half; PyPy not recommended (ctypes callbacks).
- **Link step:** the period linker under emulation is single threaded (~22 s) with no
  safe speedup; dropping the gate's clean re-assembly would save ~26 s but trades the
  clean-fill proof for an mtime test, so it is only for a local quick check.
- **Full-game checks:** the continuous replay from the title (675k ticks) took ~50 min;
  a full reference test with 13 picture points ~17 min; the full level smoke ~40 min.
  These are milestone checks.
- **Disk:** scratch grew to 46 GB once; a lossless 2-minute composed video was ~2.4 GB
  against a 383 MB native-resolution archive. Clean at checkpoints
  ([legal_and_safety_rules.md](legal_and_safety_rules.md), section 7).

## 6. Rules for speeding the pipeline up

- A speedup is accepted only with an **equality proof** of its output (byte-identical
  objects, identical executables, identical per-frame digests). Record the proof next to
  the number.
- Measure the control through the same harness before attributing a gain.
- An incremental build's cache key must cover everything that can change the output:
  the source and every file it includes, the per-file directives, the compiler install,
  the container image digest, the build scripts themselves, and the expected side's
  inputs. A unit is also rebuilt when its outputs no longer hash to what the cache
  recorded. (**Project convention**; the first cold build with the cache dropped 128
  stale compiled objects and 178 stale expected objects that had been lying around.)
- A skip-rendering mode cannot see picture-path faults: run each chain once with drawing
  on.
- Determinism under load is a driver property: transport timeouts must be their own
  exception class that no "condition not reached" handler can catch, the pad state is
  recorded only after the send returned, and a replay whose start machine differs is a
  hard failure. See [../emulator/determinism_and_replay.md](../emulator/determinism_and_replay.md).

## Sources

- decomp `docs/PIPELINE_PERF.md` (all sections)
- decomp `.claude/skills/orchestrator/SKILL.md` (sections 3, 6)
- port `CLAUDE.md` ("Tests", "Quiet output")
- project memory: efficiency-and-model-tiers, performance-energy-principle,
  m2c-permuter-pipeline, branch-likely-unlock, mwcc233-idiom13-unlock,
  producer-vein-mined-out, readable-c-frontier-exhausted, mutation-sweeps-bounded,
  youtube-commentary-video, finish-to-drawbridge
