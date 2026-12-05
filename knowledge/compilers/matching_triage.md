# Matching triage for mwccps2: from a residual to the lever, in order

Use this when a CodeWarrior-compiled function is below 100% and you must decide what to
try, in which order, when to run a sweep or the permuter, when to stop and park, and
when the fault is in the pipeline rather than in the C. Lever IDs (A.., B.., R.., F..,
K.., C.., P.., M.., T..) refer to [mwccps2_idioms.md](mwccps2_idioms.md) and its parts 2
and 3; the model behind them is [mwccps2_scheduler_model.md](mwccps2_scheduler_model.md).

Claims are *project experience* from one game (Extermination, about 2,700 functions
matched) unless marked; yields are given so you can budget.

## Step 0 — Is the measurement itself right? (minutes; do it first)

Suspect the pipeline, not the compiler, when any of these holds:

| Sign | Likely cause | Where |
|---|---|---|
| Score 0% or tiny on a correct-looking small function | Wrong compiler label; wrong small-data threshold (first instruction's addressing mode, M27); wrong function boundary (T10) | [identify_compiler.md](identify_compiler.md) |
| Residual is *only* a relocation target name on identical instructions | Expected object built without the function's own jump table; symbol + offset vs a neighbouring symbol; relocation entry order | [../decomp/pipeline.md](../decomp/pipeline.md) |
| One lonely relocation mismatch on an upper-half load, others to the same symbol fine | Disassembler did not symbolize a hoisted upper half | [../decomp/pipeline.md](../decomp/pipeline.md) |
| A "symbol" below the load address, in a mirror region, or `round number - 1` | Disassembler invented it from two unrelated immediates | [../decomp/pipeline.md](../decomp/pipeline.md) |
| A whole category resists (all float users, all dispatchers, all users of one global) | A flag not reaching a stage; expected objects built wrongly; an address symbolized globally while matched files spell it as a literal | playbook |
| Score changed without a source change, or disagrees between two tools | Stale object (assembled vs compiled), stale expected object after a rename, two different "expected" builders | re-build both sides fresh |
| 100% but the linked image differs | Oversized function (objdiff ignores trailing instructions), unpinned local `.rodata`, linker silently using the assembly for this unit | gate below |
| A batch gate fails on functions you did not change | Sources were copied in while the gate was building: the link mixed old and new objects. Never change inputs under a running build | queue results until the gate ends |
| Sub-1% residual on a call | The callee was renamed; the extern still names the old symbol | sweep externs against the symbol table |
| Every later scratchpad access shows a spelling mismatch | A normaliser respells by offset: after the first size difference everything shifts. Count rows before that point | |
| Score table says "1512 vs 1520 bytes" | Unpadded `.text` vs the target's 16-byte-aligned size: an equal-size function. Triage by symbol size | |

**Promotion gate** (*project convention*, each clause paid for): objdiff 100.0 **and**
compiled `.text` not larger than the slot **and** the linked image byte-identical **and**
proof that the linker really took the compiled object (not an assembly fallback). In one
canonical re-measure of 792 near-misses five scored 100; four of the five failed the
linked-image test. An agent's reported percentage is never evidence: re-measure.

## Step 1 — Is the body right? (the highest-yield step)

Most "near-misses" were wrong, not near. In order:

1. **Callee prototypes and arity** (P1..P6): check every extern against the callee's
   definition and byte-matched callers; compare, per call site, which argument registers
   the target sets (T9). Most frequent single lever of the 2026-10 wave (134 matches in
   eleven batches); an automated extern-vs-definition scan was about half real hits.
2. **Twin** (T5): if a byte-matched structural twin or family exists, copy its spelling
   and change only constants.
3. **Re-decode from the target** (T8) when the old body has never been diffed
   instruction by instruction: wrong callee, inverted test, swapped arms, missing early
   return, missing scratchpad store (M9), wrong exits (C22). Diff the *opcode sequence*
   (ignoring registers) first: if it differs, the residual is not "colouring".
4. **Disguised switch** (C5, C6): if/goto chains and `!=` chains over one value.

## Step 2 — Compiler and flags (one batch)

Compile the unchanged C under every build and thresholds 0 / 4 / 8 (T7,
[mwccps2_versions.md](mwccps2_versions.md)). Check the version-wall signature *now*: a
value two argument registers higher than ours, or a missing loop-bottom likely branch,
in a function that calls a float-to-integer runtime helper — park it with that label
and do not spend attempts.

## Step 3 — Classify the residual and pull the levers in this order

### 3a. Delay slots and branches

| Residual | Try, in order |
|---|---|
| Target slot empty, ours holds the upper half of an address | Declare the address `extern` (B32; array form under a non-zero threshold); sweep addresses singly and in combination (M2) |
| Target slot empty, ours holds a constant | Other build (2.3.3); store of a live value first (B14); RMW (B13); `break` instead of `return` (B27); switch instead of if/else at the join (B33) |
| Target slot empty in a branch on a hook pointer / global | `volatile` on that field (A18, M3) |
| Target has branch-likely, ours plain (+ empty slot) | Make the slot's op the first op of the taken path (B20); ternary min/max spellings (F14, F15); check for the version wall |
| Ours has branch-likely / filled chain slots, target plain | `break` not `return` (B27) |
| Dead instruction after an unconditional branch in the target | else-if chain or ternary (C4); `case K: default:` (C6); one-case switch (C7); `a == K1 \|\| a == K2` (B33); stores / tail call in each arm (A4, C10) |
| Target lacks a dead copy that ours has (or moved the filler) | Compiler-mix class: re-check spellings once (extern vs literal can flip it), then park |
| Wrong branch sense / block order / extra jump | Work as the if-true arm (C1, F16); arm order (C15); `\|\|` / `&&` forms (C2, C3); final-return form (C16, F17) |
| A no-op at a join label | `do { } while (0)` wrapper (C14); in a real loop it is the padding rule (versions doc): park |
| Compare chain in the wrong order | Label order = reverse of the target's chain (A14, C6); switch operand type (C8) |
| A store that should be in a call's slot | Write it last before the call (B16); argument weight (P8) |

### 3b. Registers

| Residual | Try, in order |
|---|---|
| Saved registers permuted | Read the target per loop (R3, R8); parameters vs copies (R1, R2); split or share loop locals (R4, R5); then a mechanical declaration sweep (R13); when it stalls, look for a missing variable (R9) |
| Prologue copies of two parameters swapped | Arity / pass-through argument (P1..P3) before anything else; same-file callee (T1) |
| Extra saved register and larger frame | Shared subexpression (B19); pointer alias (M14); float constant in a local (F2); same-file callee keeps the value in a caller-saved register (T1) |
| Frame smaller than the target | Undersized stack object (M22) |
| One scratch register different | Quick list: reverse two declarations (R11); pointer in two statements (R6, R7); chained assignment (R19); `(p + K)[j]` (R23); bit-test spelling (R24); compare with the switch value (R18); a named constant local (K7) |
| Compare result register (assembler temporary vs general) | Strict respell (B28); stored boolean / assign-back (R16) |
| Value kept in an argument register across a call; no argument set-up before a call | Same-file static callee (T1); then check the arity again (P2) |
| Value two argument registers too low near a float helper call | Version wall: park |

### 3c. Floats and constants

| Residual | Try, in order |
|---|---|
| A float constant set up too early / late relative to a load or another constant | Int-staged constant **in a float local** (B31; first thing to try, even if an old note says it was tried); per-site enumeration; reciprocal form for 1e-6 / 0.1; then the real preceding function (T2) |
| Zero in the second float slot before the first | B24 |
| Add / compare operands swapped | `+=` vs `= +` (B21, B26); constant in a float local or int-staged (F1, K5); truthiness (B25); zero assigned in the condition (B23) |
| Float registers off, instructions right | Declaration order (F7); volatile-read locals placed by the colouring rule (F5, F8); whole expression as variables (F6); operand position (F3, F4) |
| A register-to-itself float move in the target after a store | Store read back by its own expression through one extern (F11) |
| Target reloads a word it just stored; ours forwards | Spell store and load differently (F12) |
| Two operand loads in the other order | Locals in load order (F9); assignment read back (K2); assignment in the argument list (K3) |
| Commutative op with operands in reverse of evaluation order | Open class: park |

### 3d. Memory order and addressing

| Residual | Try, in order |
|---|---|
| Stores to globals in another order | `volatile` on those globals (M3); literal stores (M8); statement order |
| A load hoisted above a branch or store where the target keeps it late | Pin between two volatile accesses (M5); literal address for the store it must follow (M8) |
| Loads not hoisted where the target hoists them | Relocated externs instead of literals (M1) |
| Scratchpad block order | Mixed spelling sweep (M2); `volatile` only on re-read words (M4) |
| Address add operands swapped | M16 |
| Reload vs cached field | B15, A10, M18 |
| gp-relative vs absolute | Threshold, array over-declaration (A20, M11) |
| One instruction one slot early / late, registers equal | Statement position sweep over the whole block (C18); statement order next to its use (C19) |
| 12/20-byte aggregate copy's last word | Open class: park |

Quick levers for a one-to-four-row residual, in the order that paid: two argument
constants in the wrong order (B31; `0.0f / (float)n` for a zero pair); an add with the
scaled index first (M16); two loads in the wrong order (stage in a local, or K3); a
saved-register swap (fresh or reused counter, a pointer that is really a variable).
Four such rows were one-compile matches in one lane.

## Step 4 — Mechanical sweeps (cheap once the harness batches compiles)

Run many variants in **one** container invocation and rank by objdiff, with each
variant scored against an expected object normalised to its own relocation spelling.

| Sweep | Size | When | Result seen |
|---|---|---|---|
| Compiler x threshold | 3 x 3 | always first | 29 of 85 old units |
| Scratchpad / unsymbolized address subsets (extern, volatile extern, literal) | all subsets up to 8 addresses, else singles + all-but-one + greedy | any residual near such accesses | 10 matches from 129 files; 7 had been recorded as walls |
| Declaration order | all permutations up to 6..7 locals, else hill-climb | register-only residual with the right variable set | 18 of 720 orders matched one function; climbs 97.8 -> 99.9 |
| Statement / declaration single moves | every line up or down within its block | scheduling-slot residuals | one blind round over 37 units: 1 match, 3 gains |
| Per-site lever subsets (for example int-staged constant at each of 8 calls) | 2^n | one lever, many sites | found the single right assignment in two minutes |
| Marked-site alternatives (product or one-at-a-time) | tens to hundreds | interacting small choices | 192-variant batch matched one function |
| Same-file static callee candidates (every lower-address matched callee nearby) | per file | tells of T1 | no blind wins beyond the hand-diagnosed ones; needs reconciled declarations first |

Rules: a sweep cannot fix a wrong variable set or a wrong body; confirm any win in a
single-function compile (unit-order effects, T3); read what moved when a score rises
(a move can raise the score by putting stores in a wrong order).

## Step 5 — The permuter: when, and when not

Setup and scripts: [permuter.md](permuter.md). Findings specific to mwcc:

- It **can** crack pure, source-reorderable register permutations on a 95%+ base:
  general-register naming / order swaps, saved-register colouring order, call-argument
  and store delay-slot scheduling order. On that filtered class: 50..67% per wave,
  roughly 8 matches per million agent tokens (the search runs in the container).
  Unfiltered near-misses: about 6% (2 of 31).
- It **cannot** add an instruction the original has, change a compiler-internal
  temporary choice, or fix: float register colouring, constant set-up order, commutative
  operand canonicalisation, loop-invariant hoists, induction-variable priority, 3-way
  cyclic colourings, genuine slot-fill differences, multi-residual branch-likely cases.
  Do not feed those.
- **Its score is not objdiff.** Re-measure candidates with objdiff. A non-zero permuter
  score can already be a match (one was found at score 10), and on delay-slot-fill
  residuals the score is **anti-correlated** with objdiff (a 99.235% base scored 590
  while a worse 97.53% source scored 65). Use idioms B24 / B27 / B28 there instead.
- Run it with the file's own compiler and flags against the *normalised* target (table
  appended, addresses symbolized); the stock script compiled with the wrong build and
  raw target and could not score such files. Dispatchers start at 30 or more because of
  the anonymous local data symbol.
- Iteration counts prove nothing: 25,000 and 31,500 iterations "confirmed" two walls
  that fell to a relational respell and a same-file static callee.
- Reject outputs that are not honest C (comma expressions with dead values, write-only
  locals, self-assignments). A dead store found by the permuter was accepted twice only
  with a comment and after no honest form was found.
- Patterns with **no matched exemplar anywhere** in the corpus are spelling problems:
  mine the corpus for the model and respell (B29) rather than search.

## Step 6 — Park properly

Effort cap for fan-out work: about six focused attempts per function, then park;
breadth beats grinding. For a lane dedicated to hard residuals: stop when the class is
identified and the cheap levers of Step 3 for that class are exhausted.

A parked function is committed as readable near-miss C that is *not compiled into the
image* (the linker uses the original bytes), with a header stating (*project
convention*):

- the re-measured objdiff percentage (never the best permuter variant or an agent's
  claim) and whether the size is equal;
- compiler build and flags;
- the residual as a **mechanism** ("constant 2 shared between the dispatch compare and
  a later store; the original rematerialises it"), with the differing-row count;
- the levers tried, by kind (declaration order, statement order, permuter, other
  builds, volatile, struct / array spellings, control-flow forms, locals, prototypes,
  same-file callee, scratchpad externs), so the next lane does not repeat them;
- the next idea, or "version wall".

Keep one registry and, at the end of a campaign, a census by residual class
([walls_and_overturned_walls.md](walls_and_overturned_walls.md) §4). Below about 50%
keep a stub instead: a decode you cannot vouch for is worse than none. Before working a
registry row, read the first line of the source file: nine rows described functions
that had already been matched.

## Yields for planning (one game, in order of when they applied)

| Lane | Yield |
|---|---|
| Fresh small functions with the first idiom list | 8, 15, 10, 5, 5, 1 per round, then dry |
| Per-file second build on "empty delay slot" parks | 70..100% per wave; about 500 functions |
| Branch-likely re-attack on parked functions | 7 of 12 |
| Decompiler output + idioms on stubs with a baseline >= 85% | about 9% |
| Assembly-bodied units re-done as C | about 64% |
| Jump-table dispatchers after the expected-object fix | 10 of the first 23 at once; 60+ in total |
| One agent per near-miss, prototype-first | 134 matches in eleven batches, then about 300 more over 53 queue batches |
| Hard-residual lanes (99%+ near-misses) | 2..7 matches per lane, each with 1..2 new levers |

## Sources

- `docs/fanout/MATCHING_GUIDE.md` (wave summary and open decisions; lanes MATCH-3 ..
  MATCH-9, especially MATCH-4 "Triage by the scorer's symbol size" and the tool notes)
  and `docs/fanout/MATCHING_IDIOMS.md` (the pre-truncation guide, restored in the source tree on 2026-12-05; until then only `git show 8cb142d0:docs/fanout/MATCHING_GUIDE.md`) (per-function loop, PERMUTER
  section, rounds 4..8).
- `docs/fanout/MATCHING_REFERENCE.md` §4, §5, §8, §11, §13;
  `docs/fanout/NEARMISS_CENSUS.md`; `docs/NEARMISS.md` (header).
- `docs/PS2_DECOMP_PLAYBOOK.md` §0..§3, §5, §7; `docs/PROGRESS.md` (s82..s85).
- Project memory: `permuter-campaign-ready.md`, `producer-vein-mined-out.md`,
  `walls-are-usually-our-bugs.md`, `nearmiss-readable-c.md`,
  `hundred-percent-wrong-binary.md`, `stale-renamed-symbols.md`,
  `cleanbuild-byteid-broken.md`.
