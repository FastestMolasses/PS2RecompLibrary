# Matching waves: the pipeline from candidate list to committed C

Use this when you want to convert stubs and near-misses to byte-identical C at scale
with parallel agents: how to pick candidates, what each wave type is for, what goes in
a brief, how to integrate results without trusting anyone's number, and what to do
between waves. It is the long form of `tools/match/PIPELINE.txt`.

Tools: [tools/match/](../../tools/match/README.md). Compiler knowledge:
[eegcc.md](../compilers/eegcc.md), `knowledge/compilers/mwccps2_idioms.md`,
[permuter.md](../compilers/permuter.md), [m2c.md](../compilers/m2c.md). Build, link and
gate: `knowledge/decomp/pipeline.md`, `knowledge/decomp/metrics_and_gates.md`.
Orchestration of agents in general: `knowledge/agents/`.

All numbers are from one project (Extermination; about 2,950 functions; CodeWarrior
2.3 / 2.3.3 / 2.4 for game code, ee-gcc 2.9 for SDK code; no symbols).

## 1. Before the first wave

- The oracle works end to end on one function (compile, objdiff 100%, link,
  byte-identical executable) and a **clean** build reproduces the gate.
- The metric is audited: `.text` size guard, target-object coverage, no phantom units
  (`knowledge/decomp/playbook.md` section 1).
- A **near-miss mechanism** exists: a file whose first line is `// NEARMISS ...` is
  treated as a stub by the build (not compiled, not a unit, bytes filled from the
  original's disassembly) but carries readable, body-correct C and a header with the
  re-measured percentage, the compiler, the flags and the residual. Without it a wave
  throws away nine of every ten results, and the next wave rediscovers them.
  Cost of adding it late: earlier sessions' near-miss C had not been saved and had to
  be re-derived.
- A registry (one markdown table row per near-miss) and a function table that is
  **derived** from `src/` by a tool, never hand-edited.
- The integrator's regression test passes (`tools/match/test_integrate_nearmiss.py`).

## 2. The loop

```
fresh build + gate
   |
candidates:  baseline.py -> classify.py -> next_wave.py        (or: rank near-miss headers)
   |
ONE workflow: N agents, each: decode -> trial -> report {func, c_source, wall, pct}
   |
requeue the gap (input list minus returned rows)
   |
integrate_nearmiss.py: re-measure -> KEEP / NEARMISS / REVERT  (rolls back on any failure)
   |
project build -> gate (linked executable byte-identical) -> link-provenance audit
   |
reconcile function table, clean registry -> commit named paths
   |
between waves: cluster residuals, audit prototypes, experiments -> new idiom -> re-wave
```

One wave at a time. One container invocation per batch. Rank from fresh objects.

## 3. Picking candidates

- **While stubs remain**: `baseline.py` over a pool gives the m2c-only match
  percentage; `classify.py` buckets the deltas; `next_wave.py` emits the next N
  (asm-bodied functions smallest first, then stubs by baseline) and appends them to an
  attempted list. Pre-filter classes that are not standalone C: vector-coprocessor
  macro code, functions split at a false boundary, data disassembled as code.
- **When only near-misses remain**: rank by the percentage in each header, from a
  **fresh** build (`verify_batch.py` over the list). The model-tier trial
  found the canonical objects stale more than once: rebuild before ranking.
- **Prefer veins over lists.** Measured veins, best first when each was found:
  functions that already link from an opaque asm body (bytes known reproducible; about
  64% of a first batch converted); a residual class a new idiom or a new compiler
  point release just unlocked (70-100% per wave for a while); high-baseline fresh
  stubs (about 9%); the low-baseline tail (about 0 from breadth waves).
- **Historical regional yield overestimates fresh yield**: a region that gave 67% gave
  1 of 16 once its easy functions were gone.
- **Park lists rot.** The cheapest matches in the whole project were in classes parked
  on a wrong reason. Re-wave a parked class whenever its recorded reason is touched by
  a new finding.

## 4. Wave types

Templates: `tools/match/workflows/` (one script each) and `tools/match/wavekit/`
(briefs). Yields are *per wave unless stated*, measured.

| Wave | Use it when | Batch | Measured |
|---|---|---|---|
| breadth (`general_wave`) | fresh stubs, one compiler | 3 per agent | 9 of 95, 4 of 44 on baseline >= 85% |
| dual-compile "producer" (`mwcc233_wave`) | a later point release fixes a residual family the default cannot | 3; 16 functions per wave | 70-100% while the family lasted, then about 25% on fresh stubs, then 0-2 of 16; about 4 matches per 12 minutes at its best; about 400 functions over one long session |
| asm body -> readable (`BRIEF_asm_to_readable`) | byte-exact but opaque units | 3 | 16 of 25 first batch |
| ee-gcc lane (`eegcc_wave`) | SDK / libc / libgcc region | 3 | about 131 on the first pass; 15-20% while false walls stood |
| combined (`combined_wave`) | two lanes, one container user | 3 | same as its lanes |
| near-miss harvest (the clause in every later prompt) | always | | 15-16 of 16 results usable (match or documented near-miss) once near-misses were kept |
| point-release sweep (`multicc_wave`) | body-identical near-misses stuck on a tie-break | 3 | research; also the place levers are written down |
| re-attack a parked class (`brlikely_wave`) | a wall was overturned | 3 | about 515 stubs had been parked on that one false wall |
| last-1% re-decode (`redecode_wave`) | >= 99% parks whose note may be wrong | 3 | lower value than the permuter on true permutations |
| permuter (`permuter_seeded_wave`) | crackable register permutations only | 1 | 3/6, 4/6, 2/6 |
| dispatcher (`jtbl_nearmiss_wave`) | jump-table functions, after the target fix | 3 | 10 of the first 23 at 100% |
| research (`jtbl_research`) | one wall, several hypotheses, adversarial verify | 5 agents | negative, on a false premise (section 9) |
| family crack (`randscale_idiom_wave`) | a cluster shares one residual | 5 lenses + rollout | a 7-function family at once |
| priority list (`player_wave`) | the port needs specific functions first | 2 | |
| readability (`vu0_readable_wave`) | no C can byte-match (vector, SIMD, privileged) | by instruction budget | documented near-miss C, not matches |
| one function per agent, from a queue (`BRIEF_one_function`) | a large near-miss pool, strong model | 1 | 134 matched in eleven batches; the wave it started ended at 498 near-misses matched and 51 asm bodies replaced over 44 batches |

Batching rules that were learned: give each agent a comparable *instruction* budget,
not an equal function count, when sizes vary widely; one function per agent for
permuter work (a second function starved); cap concurrent agents at what the machine
and the plan allow (8 here); about 3 heavy jobs at once.

## 5. What every brief contains

The prompts in `workflows/` differ in strategy and share a skeleton. Keep all of it:

1. **Goal in one line**, with "never fake a match" and whether readability or byte
   identity is the objective.
2. **The functions**, each with its current percentage, flags and, for re-attacks, the
   exact prior residual. (A script once received bare names where it expected records
   and rendered "undefined" into every prompt; normalize the input shape in the
   script.)
3. **Where to work**: `build/agent_<id>/` only. Never the canonical objects, `src/`,
   the objdiff configuration, the registry, the tools; never the project build, the
   gate or git.
4. **The exact measurement command**: one container call that assembles the target
   and compiles the trial, then objdiff on the host, then the `.text` size check. Best:
   a single tool (`wavekit/trial.py`) so the agent's number is the integrator's number.
5. **The recipe**: decode (m2c draft, existing stub comments, twins in `src/`), rewrite
   in the committed convention, iterate with a stated attempt cap (6-12; 25 trials for
   strong models).
6. **The idioms that apply**, inline, each with one matched function to study.
   Evidence beats assertion: "73 matched functions contain this" changed agent
   behaviour where "this is possible" had not.
7. **The current walls, written as mechanisms with preconditions**, and the instruction
   to report best readable C instead of grinding. Never a bare "X is impossible": every
   such sentence in these prompts was later proved wrong and had parked functions in
   the meantime.
8. **The near-miss clause**: when the logic is fully recovered and the residual is a
   compiler artifact, return the readable C with the real percentage and a precise
   residual; return nothing only when no valid C exists or the decode is not trusted.
9. **The escape hatch**: a *structural* problem (two entry points in one symbol, a
   relocation no C can produce, a missing table) is to be reported, not fought. One
   such report was worth more than the match it replaced.
10. **Hard rules**: nothing disc-derived to any outside service; no disassembly in C
    comments or reports; deletions only inside the agent's own folder; no background
    processes left behind.
11. **The report schema** (JSON): `func`, `matched`, measured percentage(s), `compiler`,
    `c_source` (the full committed-ready file), `wall`.

Keep a brief under about 1,500 words and point at a short index instead of large
documents: every token of a brief is paid again on each of the agent's turns.

## 6. Integration: trust nothing

`tools/match/integrate_nearmiss.py`. Each guard exists because its absence shipped a
wrong result once.

| Guard | Failure it prevents |
|---|---|
| The agent's percentage is ignored; everything is re-measured | agents overclaim (four 100% claims failed integration across three consecutive batches) |
| Duplicate candidates for one function abort before any write | the backup would be overwritten and the wrong source measured |
| Exact-byte backup of each prior source; restore verified | a near-miss header was lost on revert |
| Stale compiled and target objects deleted before compiling | a failed compile left an old object that then "matched" |
| The batch fails if any command fails; outputs must exist and be non-empty | a partial object authorized a promotion |
| Target built from the build's **normalized** `.s`, always rebuilt, no "only if missing" | six genuine matches were filed as 99.9% near-misses by an integrator with its own assemble command |
| Relocation injection, relocation respelling, relocation order: the same steps the build runs | units scored 99.85% here and 100% in the build |
| `.text` size: known, non-zero, not larger than the target's (padding allowed) | objdiff ignores extra trailing instructions; one oversized "match" shifted the link and broke clean-build byte identity for weeks |
| Floor (default 50%): below it, restore the stub | a decode nobody can vouch for is worse than none |
| NEARMISS header written by the tool: re-measured %, compiler, flags, the agent's residual text capped, and "object similarity does not prove semantic equivalence" | inflated or missing provenance |
| The compiled object of a near-miss is removed | the link must take the original's bytes |
| Registry rows are replaced, not appended | contradictory old and new scores |
| Any exception or interrupt rolls back **every** candidate of the wave | half-integrated waves |
| `--score-only` | measuring candidates (or re-measuring parks after a tool fix) without touching the tree |

After the integrator, still before committing:

- Run the project build and the full gate. A wave is not integrated until the linked
  executable is byte-identical.
- Run the link-provenance audit: the linked object must really be the compiled C, not
  an assembly fallback. "100% object" and "compiled C is linked" are different facts.
- Reconcile the function table from `src/`; clean the registry (`clean_registry.py`).
- Check the first line of every changed stub: the stub and near-miss markers must be
  line 1, and even a comment-only change to `src/` goes through the gate.
- Commit named paths (`git commit -- <paths>`), never the whole index, when several
  lanes share a checkout.

## 7. Agents: what goes wrong

- **They inflate scores.** Re-measure. Permuter-derived percentages are the worst.
- **They drop out.** A dead slot's functions are simply absent from the results. Diff
  input against output and requeue; do not mark them attempted.
- **Long runs die**: rate limits, server errors, a shutdown. Make completed agents
  replay from cache (the workflow runner resumes), keep each agent's deliverables on
  disk in its scratch folder, and be able to harvest from scratch
  (`harvest_nearmiss.py`).
- **They believe the brief.** A wall stated in a prompt is obeyed. A wrong prior note
  in a near-miss header is believed too; tell re-attack agents the note is a
  hypothesis.
- **They blame the compiler.** In one period seven defects in our own inputs each
  presented as a compiler limitation; 242 matches came from fixing inputs. Rank the
  suspects: prototypes, body, target construction, flags reaching every stage,
  assembler version, translation-unit neighbours, and only then the compiler.
- **Two measurements disagree**: the disagreement is the finding. It exposed a
  stale-object bug and the integrator's divergent target on the same day.

## 8. Model tiers

Same brief, 25 compiles per function, scratch only, a stratified random set of 15
near-misses (*measured once; model names are the tiers available at the time*):

| Tier | Functions | Byte-identical | Tokens | Tokens per match |
|---|---|---|---|---|
| smallest | 15 | 0 | 146k | n/a |
| middle | 15 | 1 | 185k | 185k |
| strongest | the 7 hardest (< 95%) | 5 | 393k | 79k |

On the same 7 functions: 0, 1, 5. Decision taken: matching agents run on the
strongest tier (scratch only, several variants per container call, hand back near
250k context); integration, reconcile, audit, gate and commit run on the middle tier;
the smallest tier is not used for matching. Follow-up waves on the strongest tier:
6 of 9 matched (339k tokens), then 1 of 7 (about 330k): yield falls as the easier
residuals are used up. Re-run the trial on your own set before copying the decision.

## 9. Case study: the jump-table class (two sessions lost)

1. splat stored jump tables as raw words; m2c could not decode about 146 dispatchers.
   `jtbl_prep.py` fixed decoding.
2. The first dispatcher wave took 21 functions to 89-98% and matched none.
3. A five-hypothesis research workflow (pragmas and flags, inline assembly, an external
   table from C, sizing the prize, precedent in other projects) found no lever, and the
   class was recorded as proven unmatchable. Every prompt told agents to park it.
4. Nobody had tested the premise, "the original keeps all tables in one external unit".
   A table is `.rodata` of its function's own object. Across 159 function->table pairs
   the table addresses were monotonic in the function addresses with zero inversions.
5. The defect was ours: the target object was assembled from the function alone, so
   its table reference was undefined-external and could never equal the compiler's
   local table. Appending the table to the target (`gen_jtbl_rodata.py`, one
   same-named unique section per table) made 21 of 23 improve and 10 match at once.
6. A second, separate limitation remained in the *linker* (a compiled object's local
   table must be pinned at the original address to link from C); solving it let
   dispatchers link from compiled C.

Lessons: a research workflow needs a hypothesis that attacks its own premise and the
pipeline; per-object auxiliary data (tables, string literals, constant pools) belongs
in the target object; "decodable" and "matchable" are separate claims.

## 10. Between waves

| Step | Tool | What it finds |
|---|---|---|
| Cluster residuals | `cluster_residuals.py` | families sharing one residual kind; pure single-kind members are the cleanest experiments |
| Audit prototypes | `audit_protos.py`, `wavekit/protoscan.py` | externs that contradict the matched corpus or the callee's definition; float-class mismatches first |
| Fixed-address memory | `spad_sweep.py`, then `spad_symbolize.py` | which scratchpad addresses the original named as externs, per address |
| Point releases, flags, assembler | `multicc_wave`, the per-file directives | tie-breaks that are a build, a small-data threshold or an assembler version |
| Translation-unit neighbours | paste `static` copies of neighbours into a scratch file and re-measure | caller-saved values kept across a same-file call |
| Controlled experiments | tiny compile + diff probes per residual class | a new idiom; add it to the guide, then re-wave the class |
| Tool fixes | `integrate_nearmiss.py --score-only`, then `wavekit/promote.py` | parks that match with no source change after a pipeline fix |
| Hygiene | `clean_registry.py`, `trim_prelude.py` | stale registry rows, leftover prelude |

Keep an **open-decisions list**: classes that need a tool change or an owner decision
before more functions can match (relocation spelling of split symbols, a second
assembler, a symbol boundary, inline vector asm). Extermination example: clearing five
such items produced 14 matches in one batch, several with no source change.

Rules for what counts:

- **Honest C only.** Reject permuter-made comma expressions, write-only locals and
  self-assignments; translate the idea into plain C or keep the near-miss.
- **No unit-order dependence.** With this CodeWarrior family, a function's code could
  depend on an earlier function in the same file (a textually identical later copy
  matched where the first did not; another matched only after an earlier function
  used a certain constant). Confirm every win in a single-function compile; a match
  that depends on a neighbour is not a match.
- **Inline assembly is an owner decision**, per class, recorded with its exact limits.

## 11. Cost, throughput, and when to stop

- Decode waves: about 4 matches per 12 minutes at their best. Permuter waves: 50-130
  minutes per 6. The full build 2-3 minutes, the gate 1.5 minutes after parallelizing.
- Token cost: about 1.4 matches per million tokens for decode waves late in the vein,
  about 8 for seeded permuter waves, 79k tokens per match for strongest-tier
  one-function agents on hard near-misses.
- Yield decays within every vein. Stop a wave type when two consecutive waves give
  0-2 of 16, and go look for the next vein (section 10), not the next list.
- "Frontier exhausted" was declared at least three times and was wrong each time. What
  ended each plateau: a compiler point release, a pipeline fix, a wall overturned by a
  grep of the matched corpus, near-miss commits, a stronger model.
- Byte matching competes with everything else the project wants. The source project
  ran matching waves only when no porting work was waiting, and kept the near-miss C
  as ground truth for the port in the meantime.

## Sources

- `tools/match/PIPELINE.txt`, `tools/match/*.py`, `tools/match/*_wave.js`,
  `tools/match/jtbl_research.js`, `tools/match/test_integrate_nearmiss.py`
- `build/agentkit/BRIEF.md`, `build/agentkit/DECOMP_BRIEF.md`, `build/match_ab/BRIEF.md`
  (wave briefs; untracked scratch in the source project)
- `docs/PS2_DECOMP_PLAYBOOK.md` sections 0, 1, 2a, 2b, 3, 5, 7;
  `docs/fanout/MATCHING_REFERENCE.md` sections 5-9; `docs/fanout/MATCHING_GUIDE.md`
  (wave summary, tooling batch, Fable wave notes); `docs/PIPELINE_PERF.md` sections 5, 7
- `.claude/skills/orchestrator/SKILL.md` sections 3, 3b
- project memory: `m2c-permuter-pipeline.md`, `producer-vein-mined-out.md`,
  `permuter-campaign-ready.md`, `mwcc233-idiom13-unlock.md`, `nearmiss-readable-c.md`,
  `cleanbuild-byteid-broken.md`, `walls-are-usually-our-bugs.md`,
  `matching-wave-end-2026-10-28.md`, `efficiency-and-model-tiers.md`,
  `include-asm-first-line.md`, `shared-index-commit-race.md`
