# Walls: what was declared unmatchable under mwccps2, and what became of it

Use this when you are about to write "compiler wall" in a file header, when you inherit
a park list, or when a residual class keeps coming back and you need to know whether it
was ever beaten and how. The levers named here (A.., B.., R.., F.., C.., P.., M.., T..)
are in [mwccps2_idioms.md](mwccps2_idioms.md); the version walls are detailed in
[mwccps2_versions.md](mwccps2_versions.md); ee-gcc walls are in [eegcc.md](eegcc.md).

**The headline (measured, Extermination):** 28 functions were named in the notes as
examples of "confirmed genuine" walls between the first idiom list and the scheduler
experiments. At the end of the project all 28 are byte-matched compiled C (status
`readable` in the project's derived status table, all routed to the 2.3.3 build). Of
2,957 functions, 2,731 ended byte-matched from C (including C with one-instruction VU0
asm statements), 127 as documented near-misses, 82 as whole-function assembly bodies, 9
as undecompiled stubs, 8 merged or blocked on local data. A wall is a mechanism with
preconditions, not a capability denial; most recorded walls were our own inputs.

## 1. Process rules (each one paid for)

1. **Grep the matched corpus before recording a wall.** Four times the counterexample
   was already in the tree (73 matched functions contained the "impossible"
   branch-likely). *Cost: about 515 stubs parked for a session.*
2. **Write the mechanism and its preconditions**, including why the original compiler
   did it. "The compiler cannot X" is not a finding. A description that cannot explain
   the original's behaviour is unfinished.
3. **One failed source shape is not a proof.** The obvious variant often fails for a
   known reason (a `float z = 0.0f;` is folded; an array extern with a cast is worse
   than the literal) while a sibling spelling works.
4. **Suspect the inputs before the compiler**: prototypes and arity, the expected
   object (missing jump table, invented or missing relocations, stale object), flags
   that did not reach a stage, the function boundary, the compiler label on the file.
   Seven input defects in one session each looked like a compiler wall.
5. **Measure the control through the same harness.** One conversion read "4 of 47
   reached 100" (a failure) until the baseline showed 3 of those 4 already matched and
   12 others had improved.
6. **Validate a detector on a known positive; never size a class by raw pattern count**
   (20,019 bare upper-half loads in the corpus; 11 real sites).
7. **An old header is not evidence.** Re-measure; diff the opcode sequence before
   calling a residual "colouring only" (one "1:1 instruction stream" header was 73
   instructions against 70 and read the wrong field).
8. **Permuter iteration counts are not proof either**: two functions with about 25,000
   and 31,500 iterations behind them, named "real walls with evidence", fell to a
   relational respell and to a same-file static callee.
9. **Re-test park lists after every new lever.** Park lists rot; they are the cheapest
   place to find matches (re-decoding parked near-misses matched about 28%).
10. **A "100%" that needs dishonest C is not a match**: permuter-made comma
    expressions, write-only locals, self-assignments and unit-order accidents were
    rejected (*project convention*).

Cost of the largest mis-parks: branch-likely, about 515 stubs for one session; the
jump-table class, about 140 functions for two sessions (plus a written "proof" and a
stand-alone test case); the float-argument-order class, 14 functions whose headers said
"no source change fixes this"; one function held at 99.99% for two sessions by a
relocation the disassembler failed to emit.

## 2. Overturned walls

| Wall as recorded | Why it looked real | What overturned it | Lever |
|---|---|---|---|
| "mwcc cannot emit branch-likely from C" | Producer agents parked every function with a likely branch | It is emitted whenever the slot can take a pure-ALU op from the taken path | B20, F14, F15 |
| Dense-switch jump-table dispatch "proven unmatchable" (about 146 functions; a five-hypothesis study, a stand-alone test case, reference projects with no trick) | The premise "tables live in one external rodata unit" was never questioned | (1) The table is `.rodata` of the function's own object: 159 function-to-table pairs sorted by address showed zero inversions. The expected object had been assembled *without* its table. (2) The link then needed the compiled table pinned at the original address. Both were pipeline defects | Build-side: [../decomp/pipeline.md](../decomp/pipeline.md) and [../decomp/linker_and_layout.md](../decomp/linker_and_layout.md); then ordinary switch levers (A14, B33) |
| Conditional delay-slot fill ("no C structure forbids the fill") | 991202 fills from the fall-through whenever a safe candidate exists | Another point release (2.3.3) per file; a store of a live value; RMW; literal vs relocated address; `break` vs `return`; switch vs if/else | versions doc, B13, B14, B32, B27, B33 |
| "Globals through an address pair are never matchable; volatile does not help" | The address upper half hoists independently of the load | A *relocated* upper half is not speculated; the offending ones were literals of our own making | B32, M1 |
| "Literal upper-half delay-slot duplication is a 2.3.1-only behaviour" | 215 sites in 112 functions, none in a matched file | Same cause: the addresses were unsymbolized, so our C used literals where the original used externs | B32 |
| Second float argument in the wrong register | Looked like an ABI wall | Prototype: K&R / `double` / wrong arity | P6 |
| "Zero in the 2nd float slot before the 1st: no source change fixes" (written in many headers) | `float z = 0.0f;` was tried and is folded | Stage the constant through an int cast in a float local | B24, B31 |
| Float constant argument materialised first / "constant-order class" (about 30 functions; thought to be a version difference) | Casts, prototypes, temporaries, literals did nothing | Int-staged constants in float locals, reciprocal forms, and the function compiled immediately before | B31, K10, T2 |
| Float operand order of compares and adds | Literal operand order ignores the source | Constant in a float local; compound assignment; truthiness; zero assigned in the condition | F1, B21, B23, B25, B26 |
| Float odd/even register colouring | Producer alone colours even | Chain the producer into a binop; operand position | F3, F4, F5, F6 |
| Two-exit epilogue / "branch lowering, no C lever" | Early-return forms merge exits | Work as the if-true arm with duplicated returns; float analogue | C1, F16 |
| Dead unconditional branch + duplicated instruction ("always coalesced") | if/else, goto and ternary all merged in early tests | Tail call or stores written in each arm; else-if chains and ternaries keep dead join-head copies; `case K: default:` | A4, C4, C6, C10 |
| Saved-register argument copy in the call's delay slot | Compiler hoisted it | Preconditions on what the call forwards and whether its result is kept | B17 |
| Saved-register allocation order | Declaration tricks failed under register pressure | Parameters vs local copies; first-web rule; split locals; mechanical sweeps with the right variable set | R1..R13 |
| Compare result always in the assembler temporary | Peephole folds compare into branch | Stored boolean; assign back into the compared variable; condition assignment; strict respell | R16, B28 |
| Same-file callee register knowledge ("IPA wall"); "leaf-call a0 quirk" | A one-function file cannot know the callee; a non-static copy in the file changed nothing | The knowledge applies to `static` callees defined earlier | T1 |
| "Scheduling is strictly per function (multi-function TU falsified)" | One experiment with non-static functions | Static callees (T1) and unit-order effects on constants (T2) both cross function boundaries | T1, T2 |
| Branch-target alignment no-op ("mwcc never aligns") | True of the experiments on 991202 | 2.3.3 pads join labels in loops; a `do { } while (0)` wrapper counts as a loop. The *rule* still differs from the original for real loops (version wall) | C14, scheduler model §5 |
| Multiply-accumulate chains ("FMA wall") | Separate multiply/add emitted | 2.3.3 emits the pair; the parks were hoisting / colouring residuals | F22 |
| EE byte-add moves ("SIMD, hand-written") | A classifier read the move idiom as vector code | It is the compiler's register move; stripping it cut "genuine SIMD" from 30 functions to 1, and 33 of 33 re-tried functions gave readable C (10 byte-matched) | identify_compiler.md |
| "Handwritten function" labels from the disassembler | A trapping add-immediate with a small constant | The compiler emits it for switch-index normalisation | identify_compiler.md |
| "Boolean lowering at a function's end" | Select vs branch | Early return with the `>=` spelling | F17 |
| "Branch-likely selection wall" in two functions | Plain vs likely branch | A dropped argument | P1, P2 |
| "Original never fills delay slots here" (five sites, "no compiler/flag reproduces it") | | Cases end in `break`, a field clear moved after an if/else, `p[6]++` | B27, C19, M20 |
| Unit-wide "needs 991202 slot fill with 2.3.3 code" (one function) | | A block-local unsigned gate | versions doc §2 |
| Splat split functions "cannot match standalone" | Head with no return, tail with no prologue | Fix the symbol boundary; decompile as one function | T10 |
| Busy-wait loops "need inline no-op statements" | The loop body shows padding no-ops | They were never in the source: the assembler pads short loops, and the extra asm statements changed register allocation (ee-gcc SDK code) | [eegcc.md](eegcc.md) |
| sd-frame functions "toolchain wall" under mwcc | mwcc always saves 128-bit | They are ee-gcc code: wrong compiler label | identify_compiler.md |

Residual-on-the-expected-side "walls" (nothing to fix in the C; see
[../decomp/pipeline.md](../decomp/pipeline.md)): a hoisted upper half the disassembler failed to symbolize
(a permanent 99.9x% on one instruction); invented symbols below the load address or in a
mirror region; relocation *names* (`sym+off` against a neighbouring symbol); relocation
*entry order* in the object; a stale expected object predating a relabel; objdiff
ignoring trailing extra instructions (an oversized function reads 100%); a compiled
object whose own `.rodata` is not address-pinned (100% object, wrong binary).

## 3. Walls recorded on 991202 and never re-examined as such

Their named example functions all match under 2.3.3 today, so each is at least
build-specific. Whether a lever or the build change did it was not recorded
(**unverified**):

- Float-constant (or global address pair) placed right after the stack adjustment,
  before the register saves.
- A float add scheduled between the two halves of an address pair.
- Address-pair "shadow-fill" hoist in back-to-back volatile scratchpad store blocks.
- Scratch-register pool order for four short pre-branch temporaries.
- Load-immediate hoisted above an unrelated store while staying in the immediate
  scratch register.
- Empty-body two-exit float select `(a == b) ? 0 : 1`.
- Two-no-op float latency pad after a divide before a call (a related lever: B30).
- Long gp-relative swap blocks of distinct volatile globals reordered (the function
  later matched with a statement order: each list publishes count then cursor, in
  descending address order).

## 4. What is still open (175 near-misses at the end, by class)

Counts are units; "99+" = how many are at 99% or more. Classes are working diagnoses
read from the differing rows, not proofs.

| Class | Units | 99+ | Mechanism | Tried | Next idea |
|---|---|---|---|---|---|
| Float-helper version wall | 24 (+1 probable) | 17 | Values two argument registers higher / likely branches near float runtime helper calls | Casts, prototypes, extra parameters, other builds | Another compiler build (versions doc §5.1) |
| Compiler mix (slot-fill / padding policy) | 12 | 2 | 991202-style moved fillers or fall-through fills with 2.3.3-style code; label no-ops elsewhere | All builds, struct/array spellings, control-flow forms | Another build; first re-check for spellings |
| Temporary / argument-register colouring | 22 | 8 | Caller-saved temporaries assigned differently, no helper call to explain it | Declaration and statement sweeps, permuter, per-case locals | Read the first differing site by hand; named constants as int locals; a second pointer local kept alive |
| Scheduling slot | 15 | 2 | One or a few instructions one slot away, registers equal | Statement moves (hundreds per unit), volatile, spellings | Full position sweep (C18); int-staged or block-local constants; per-address externs |
| Saved-register colouring | 11 | 1 | s-registers in another order | Declaration climbs, permuter | Split locals per loop by hand (R4) or reuse one local; fix the variable set |
| Float register colouring | 11 | 5 | Float registers assigned differently | Declaration order, volatile-read locals, permuter | Derive declaration order from live ranges (F6); the self-move rule (F11) |
| Early-return / branch layout | 5 | 0 | A branch over a branch, a kept compare result, a shared exit | Control-flow forms (about 55 on one), other builds | Single exit label; otherwise wall under 2.3.3 |
| Aggregate copy | 4 | 1 | Last word of a 12/20-byte copy through an integer register (ours: float register) | 14 spellings, three builds | One fix would close all four |
| Commutative operand order | 3 | 3 | One commutative op with operands in the reverse of evaluation order | About 430 compiles, statement and declaration sweeps | None |
| VU0 needing non-VU0 asm | 2 | 0 | Integer no-ops between VU0 statements | — | A policy decision ([vu0_mmi_inline_asm.md](vu0_mmi_inline_asm.md)) |
| ee-gcc scheduler / colouring | 28 | 5 | See [eegcc.md](eegcc.md) | | |
| Hand-written assembly | 30 | 0 | Interrupt-masked sections, MMI libc, VU0 loops, crt0 | — | No C form; C states the behaviour |
| Not classified / body far | 7 | 0 | Rows never read, or body still wrong | — | Read the rows |

Specific open mechanisms worth recognising on sight:

- A compare constant and a later store of the same constant are one value to 2.3.3; the
  original rematerialises it (K6).
- Prologue copy order of two parameters, the second copy in the dispatch slot.
- A row-pointer copy that should be a plain move ahead of two initialisations
  (idea: a cursor typed as pointer to a non-128-bit type).
- A hoisted store address formed as its own pointer before a compare; a pointer local
  schedules it late.
- A final select that loads the default and conditionally moves the candidate.

## 5. What "real" looks like

A real wall, written properly, names the two things that cannot both hold. Examples:

- "The constant must be hoisted above the store *and* stay in the immediate scratch
  register; a value living across a store gets a distinct register, so the order and
  the colouring are mutually exclusive." (Recorded on 991202; the functions match on
  2.3.3, which shows even a well-argued wall can be build-specific.)
- "The original treats a helper call as reading two argument registers; no prototype or
  cast changes how 2.3.3 models that call" (versions doc §5.1).
- ee-gcc: "the `volatile` needed to force the annulled slot also makes the conflict
  check refuse the instruction for the slot" ([eegcc.md](eegcc.md)).

And three classes have no C form by nature, not by compiler quirk: VU0 macro code, MMI
arithmetic, privileged / synchronising instructions
([vu0_mmi_inline_asm.md](vu0_mmi_inline_asm.md)).

## Sources

- `docs/PS2_DECOMP_PLAYBOOK.md` §0, §2..§2b, §5.
- `docs/PROGRESS.md` (wall data in the idiom section; "GENUINE WALLS — CONFIRMED
  UNBREAKABLE"; s83, s84, s85 summaries).
- `docs/fanout/MATCHING_IDIOMS.md` (the pre-truncation guide, restored in the source tree on 2026-12-05; until then only `git show 8cb142d0:docs/fanout/MATCHING_GUIDE.md`) ("KNOWN WALLS", idiom-35 "Classes
  found and not cracked", decomp lane rounds 5..8) and the current
  `docs/fanout/MATCHING_GUIDE.md`.
- `docs/fanout/NEARMISS_CENSUS.md`; `docs/NEARMISS.md` (header);
  `docs/FIRST_LEVEL_DECOMP.md` §4 "Walls recorded", §9.
- `docs/FUNCTIONS.csv` (derived status of the named example functions, checked at the
  source commit).
- `<repo>/../jrtable-testcase/README.md` (the stand-alone "proof" that was wrong).
- Project memory: `walls-are-usually-our-bugs.md`, `label-is-not-evidence.md`,
  `matching-frontier-wall-bound.md`, `branch-likely-unlock.md`,
  `m2c-permuter-pipeline.md`, `readable-c-frontier-exhausted.md`,
  `hoisted-hi-symbolization.md`, `hundred-percent-wrong-binary.md`.
