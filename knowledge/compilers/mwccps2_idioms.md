# mwccps2 matching idioms — catalogue, part 1 (index + numbered idioms)

Use this when a function compiled with Metrowerks CodeWarrior for PS2 (`mwccps2` /
`mwccmips`, 2.3.x family) is body-correct but not byte-identical and you need the C
spelling that reproduces the original's code. Start from the residual in
[matching_triage.md](matching_triage.md); come here for the lever itself.

- Part 1 (this file): index of everything, then the numbered idioms (series A and B).
- Part 2: [mwccps2_idioms_2.md](mwccps2_idioms_2.md) — unnumbered levers: registers (R),
  floats (F), constants and call arguments (K).
- Part 3: [mwccps2_idioms_3.md](mwccps2_idioms_3.md) — control flow (C), prototypes and
  calls (P), memory / globals / scratchpad (M), translation-unit and process levers (T).

**Conventions.** Every entry is *compiler behaviour* measured by compile-and-objdiff
against one game (Extermination, SCUS-97112) unless it says *project convention* or
*tool behaviour*. `Ver`: `91` = mwcc 2.3 build 991202 (`mwccmips.exe`), `233` = mwcc
2.3.3 build 000906, `both` = seen on both. A lever measured on one build usually holds on
the other, but re-measure: the builds differ exactly in delay-slot policy
([mwccps2_versions.md](mwccps2_versions.md)). "Ext." = Extermination example. Snippets are
made-up illustrations, not game code. Scores are objdiff percentages before -> after.

**Numbering.** The source project numbered its idioms twice: a first list `#1`..`#20`
(here **A1..A20**) and a later "idiom-12".."idiom-35" list (here **B12..B35**). Numbers
12..20 exist in both with different meanings ("idiom #20" = array over-declaration,
"idiom-20" = branch-likely). The IDs below are stable; the "was" column gives the project's
own name so old notes can be decoded.

## Index

| ID | was | One line |
|---|---|---|
| A1 | #1 | Float op as compound assignment (`x += K`) fixes operand order and temp register |
| A2 | #2 | In a chained float multiply put the call result first |
| A3 | #3 | Saved registers follow declaration / first-use order |
| A4 | #4 | Write the common tail call in both branches to keep the duplicated call |
| A5 | #5 | Block copy as explicit per-quadword assignments (load-store interleaved) |
| A6 | #6 | Constant in the 2nd float slot = the callee has a pass-through float parameter |
| A7 | #7 | Volatile source + fake trailing parameters pin block-copy temporaries (device) |
| A8 | #8 | `*(volatile T *)0xADDR` = bare-constant addressing; `&D_x` extern = relocated pair |
| A9 | #9 | A 128-bit union member folds the quadword store offset |
| A10 | #10 | Member access (not a cast pointer) keeps per-use field reloads |
| A11 | #11 | Goto-shaped loop keeps a non-rotated while layout |
| A12 | #12 | Independent scalar statements are emitted in source order (12a/b/c) |
| A13 | #13 | Conditional delay-slot fill rule; when the empty slot is reproducible |
| A14 | #14 | `switch` gives the branch-likely compare chain, tested in reverse label order |
| A15 | #15 | Put a late load first in the source to win the first saved register |
| A16 | #16 | Redundant sign-extension, compare result in a GPR, dead-parameter pinning, sunk constant |
| A17 | #17 | `switch` also gives the plain (non-likely) chain with constant reuse |
| A18 | #18 | `volatile` function-pointer field keeps a branch slot empty |
| A19 | #19 | Tail calls are matchable (indirect and direct) |
| A20 | #20 | Over-declare a global as an array to force absolute addressing |
| B12 | idiom-12 | Float parameters live across a call are saved top-down (positional) |
| B13 | idiom-13 | Refined slot rule: first speculatable op of either successor; RMW subset |
| B13b | idiom-13b | Slot-speculated constant is re-emitted dead at the label |
| B14 | idiom-14 | A store of an already-live value leaves the slot empty |
| B15 | idiom-15 | A call is a CSE barrier: read after = reload, read before = kept value |
| B16 | idiom-16 | Constant store / last argument written last before a call sinks into the call slot |
| B17 | idiom-17 | Exactly one saved-parameter copy fills the next branch / call slot |
| B18 | idiom-18 | 64-bit-stored parameter declared `long long` (no extension pair) |
| B19 | idiom-19 | Inverse CSE: inline the repeated expression at every use |
| B20 | idiom-20 | Branch-likely is matchable: make the slot op the first op of the taken path |
| B21 | idiom-21 | `x += y` vs `x = x + y` selects the float add operand order |
| B22 | idiom-22 | Scratchpad accesses as `volatile` keep source order |
| B23 | idiom-23 | Zero assigned inside the condition steers a float compare with zero |
| B24 | idiom-24 | Zero float argument staged through an int cast (second float slot first) |
| B25 | idiom-25 | Float truthiness (`if (x)`) puts the value first in the equality compare |
| B26 | idiom-26 | Compound assignment through a pointer steers the add operand order |
| B27 | idiom-27 | `break` (or one shared exit), not `return`, in a trailing switch |
| B28 | idiom-28 | Strict relational respell (`x > K-1`) moves the compare temp |
| B29 | idiom-29 | Multiply then shift as compound assignments on one variable (fresh shift register) |
| B30 | idiom-30 | Hoist a call out of a float argument expression |
| B31 | idiom-31 | Non-zero int-staged float constants (incl. the reciprocal "eps" form) |
| B32 | idiom-32 | Scratchpad / unsymbolized globals as relocated externs, per address |
| B33 | idiom-33 | Switch vs if/else decides the join slot, compare order and dead copies |
| B34 | idiom-34 | Small levers of the same round (index shift, guard load, stack sizes, bitfields, arity) |
| B35 | idiom-35 | Dispatcher-lane levers (argument weight, bit test, array shapes, chained assignment) |
| R1..R24 | — | Integer register colouring levers (part 2) |
| F1..F24 | — | Float colouring, operand order, store/reload levers (part 2) |
| K1..K10 | — | Constant materialisation and argument set-up order (part 2) |
| C1..C22 | — | Control-flow shapes (part 3) |
| P1..P17 | — | Prototypes and calls (part 3) |
| M1..M27 | — | Memory, globals, scratchpad, data shapes (part 3) |
| T1..T10 | — | Translation unit, library shapes, process levers (part 3) |

## Series A — the first list (measured on build 991202, `-O4,p`)

All 20 were found against the default build. Their proving files still build with it
(spot check of 25 example files at the source commit), so `Ver` = 91 unless noted.

### A1. Compound assignment for float ops
- Symptom: a float add has the constant as first source and the value second, with a
  spare temporary; the target has value first, constant second.
- Shape: `a[i] += K;` not `a[i] = a[i] + K;`.
- Evidence: two functions to 100. Generalised by B21 / B26 (operand order rule) and F1.

### A2. Call result first in a chained multiply
- Symptom: the last float multiply has its two sources swapped.
- Shape: for `acc += A * (B * C)` the final multiply follows source order, so write
  `f(x) * (b * c)`, not `(b * c) * f(x)`.

### A3. Saved registers follow declaration / first-use order
- Symptom: the same instructions with s0/s1/... permuted.
- Shape: declare first the local that must land in s0. Declaration order only decides
  when the first writes happen in the same order (see the web-start note below).
- Later refinements: R1 (parameters), R3 (first-web rule), R13 (mechanical sweep).
- Web-start note (91): the allocator keys on where a variable's live range *starts*, so
  a variable declared early but first written late loses its register. Copying a
  parameter into an explicit local moves its range start (R1).

### A4. Duplicate the common tail call in both branches
- Symptom: target has an unconditional branch to the epilogue followed by a duplicated
  call; ours merges the two paths into one call.
- Shape: write the call inside each arm instead of once after the `if`.
```c
if (kind == 1) { v = pick_a(obj); start_clip(obj, v); }
else           { v = pick_b(obj); start_clip(obj, v); }
```

### A5. Struct copy as explicit per-quadword copies
- Symptom: target copies a block as load, store, load, store per 16 bytes; ours loads
  everything then stores everything.
- Shape: `d->q[0] = s->q[0]; d->q[1] = s->q[1]; ...` (or four `*(u128 *)` copies), not
  one aggregate assignment. `typedef int u128 __attribute__((mode(TI)));` works in mwcc.
- The opposite also occurs (M21: a 16-byte struct copy, not a u128 cast).

### A6. Constant lands in the second float slot (partial)
- Symptom: the target puts a float constant in the second float argument register and
  never writes the first.
- Shape: the callee has a pass-through float parameter. Declare both floats and forward
  the caller's own float parameter to the first.
- Superseded by the general rules P3 (pass-through arguments) and P6 (float prototypes).

### A7. Volatile source + fake trailing parameters (historical device)
- Symptom: a block copy whose temporaries sit in the next free argument registers and
  whose loads all precede the stores.
- Shape: declare the source pointer `volatile` (pins all loads ahead of the stores) and
  the temporaries as extra never-passed parameters so they take the next argument
  registers.
- Status: a colouring device, not honest C. The function it was found on turned out to
  be SDK code built with ee-gcc and now matches there with register variables (see
  [identify_compiler.md](identify_compiler.md)). Limits of fake-parameter pinning: R15.

### A8. Literal address vs extern
- `-sdatathreshold 0` + `*(volatile int *)0xADDR` gives the bare-constant addressing
  through the assembler temporary with no relocation; `&D_x` externs give the relocated
  upper/lower pair. Both forms occur in one original function: choose per access.
- This choice also changes scheduling and delay-slot filling far from the access; that
  became the largest single lever of the project (B32).

### A9. 128-bit union member folds the store offset
- Symptom: ours has an extra address add before a quadword store.
- Shape: a struct/union member of 128-bit type at the right offset, or
  `((u128 *)p)[1] = 0;`. `*(u128 *)(base + off) = 0` does not fold.

### A10. Member access keeps the per-use reloads
- Symptom: ours hoists `base + off` into a register and reuses it; the target re-forms
  the access from the base each time (or reloads the field each use).
- Shape: `p->field` in every read and write; re-read the same pointer field before each
  use. The cast form `*(float *)(p + 0x54)` and pointer aliases hoist (M14).

### A11. Goto-shaped loops
- Symptom: target loop is not rotated (guards branch forward to a bottom advance block).
- Shape: write it with forward `goto`s; a plain `while` is rotated. Later evidence (C13)
  shows many "goto loops" were plain `for` / nested `for` loops once the body was right:
  try the natural loop first.

### A12. Statement-order emission
Independent scalar statements are emitted in source order. Use it to place instructions:
- 12a: split pointer arithmetic over statements (`p = &G; p += off;`) to pin where the
  address pair and the add land; one expression sinks whole to just before first use.
- 12b: put a constant between two address statements (`p = &G; k = 1; p += off;`) for
  the order pair, constant, add, store.
- 12c: materialise a constant call argument as its own statement before the call
  (`n = 0x20; f(p, 0, n);`): it is emitted first and another argument takes the call's
  delay slot. Fixes "third argument set up before the second".
- Composes with reusing a dead parameter variable for the constant (A16c).

### A13. When an empty conditional delay slot is reproducible
- 91 fills a conditional-branch slot from the fall-through whenever a safe candidate
  exists; the original leaves it empty in many places.
- Reproducible from C only when every candidate is unsafe to speculate (a load, a
  store, a call). Full rule: B13, B14 and
  [mwccps2_scheduler_model.md](mwccps2_scheduler_model.md).
- First try the other build: 2.3.3 reproduces most of this family with no source change
  ([mwccps2_versions.md](mwccps2_versions.md)).
- Counter-datum: a slot survived empty although the fall-through began with a safe
  upper-half load (a large float-heavy block). The rule is strong, not absolute.

### A14. `switch` reproduces the branch-likely compare chain
- Sparse `switch`: one branch-likely compare per case with the case block's first
  instruction in the likely slot; stacked labels give a likely branch plus a plain
  branch to an out-of-line stub; case blocks out of line, each ending in an
  unconditional branch to the common exit.
- Order rule: the compare chain is emitted in reverse source-case order, the case
  blocks in source order. Read both orders off the target and transcribe: chain
  D,7,4,2,A,1 with blocks 1,2,4,7,D means `case 1: case 0xA: case 2: case 4: case 7:
  case 0xD:`.
- An if/else chain does not produce this (49.6% in the first attempt).

### A15. Hoist a load to the top to win the first saved register
- Symptom: s0/s1 swapped; the target gives s0 to a variable whose load is emitted late.
- Shape: write that load as the first statement. The allocator sees its range start
  first; the scheduler sinks the load back down. Does not work for a loop-carried
  cursor (its range necessarily starts first and a seed copy is propagated away).

### A16. Sign-extension and temporary choices (four composable rules)
- 16a: to get a redundant 64-bit sign-extension shift pair before a signed compare of a
  halfword, cache the value in an `int` local and compare `(short)local`. A `short`
  local does not (the compiler knows the halfword load already extends).
- 16b: assign a comparison back into the compared variable (`low = low < 30; if (!low)`)
  to land the compare result in that variable's register instead of the assembler
  temporary; also fixes polarity and block order. See R16.
- 16c: park a value in a dead parameter variable to pin it to that parameter's argument
  register (`self = RESERVE;`). Device; see R15 for when it fails.
- 16d: declare a constant's variable first but assign it between two guards: it wins
  the register by range order and its load-immediate sinks into the second guard's slot.

### A17. `switch` also gives the plain chain with constant reuse
- A switch on a register-pinned value reproduces a non-likely compare chain whose
  constants are reused by the case bodies (the store of 2 reuses the compare constant 2).
- With it: `*(int *)&f = K` reproduces integer stores of float bit patterns. Use that
  form only for integer stores; for values consumed as floats it allocates a stack slot
  and round-trips through memory. Plain float literals already compile to the
  integer-pattern build moved into a float register.

### A18. `volatile` function-pointer field keeps the slot empty
- Symptom: tail shape "branch if zero, empty slot, load hook pointer, call through it";
  ours puts the hook load in the slot.
- Shape: declare the field `int (* volatile hook)(...)`.
- Counter-datum: `volatile` on a byte field did not stop its *store* sinking into a call
  delay slot: volatility blocks speculation across a branch, not sinking into an
  always-executed slot.

### A19. Tail calls are matchable
- `return ((int (*)(void *, void *, void *))rec[1])(a, b, rec);` with arguments passed
  through unchanged gives the indirect sibling jump. A final plain call in a `void`
  function becomes a direct tail jump. Do not skip functions that end in a jump.

### A20. Array over-declaration forces absolute addressing
- Symptom: one global is addressed by an absolute pair while the rest of the file is
  gp-relative (or objdiff reads 0% because the first instruction's addressing mode
  differs).
- Shape: `extern int D_x[2];` (size above the small-data threshold *in bytes*: a byte
  global needs `extern unsigned char D_x[8];` under threshold 4). An unsized array
  (`extern float D_x[];`) also stays absolute. Details: M11.

## Series B — the scheduler-era list

B12..B20 were measured on 991202 by controlled experiments; B21 onward on 2.3.3 unless
noted.

### B12. Float parameters across a call are saved top-down (91)
- N single-float parameters live across a call go to saved float registers top-down by
  declaration order: parameter k (arriving in f12+k) is kept in f(20 + N-1 - k). For
  N=2: first in f21, second in f20. Write natural code in true parameter order; an
  inline `0.0f` literal in a compare gives operands (f0, f21), a `float zero` local
  reverses them. Not a wall: when it looks wrong, the prototype is wrong (P6).

### B13. Refined conditional-slot rule (91; RMW subset)
- The slot takes the first *emitted* instruction of either successor if it is a
  speculatable pure-ALU op; loads, stores and calls are never speculated.
- RMW subset: a read-modify-write (`p->f |= 1;`) begins with a load, so the branch keeps
  its empty slot at no cost. A clean constant store (`p->f = 1;`) lets the constant fill
  the slot on 91 (2.3.3 reproduces the empty slot). `int one = 1;` hoisted gives the
  empty slot but costs a saved register and frame: use it only if the target pays too.

### B13b. Dead constant re-materialisation
- When the compiler speculates a constant into a conditional slot it also re-emits it,
  dead, at the target label. Shapes that force it: an if / else-if chain whose arms all
  pass the same two-instruction constant to a call; two stores of the same non-zero
  constant on both sides of a branch with no store available for the slot. A store that
  can go in the slot outranks constant speculation.
- Version note: copy-with-dead-duplicate is 2.3.3 / 2.4 behaviour; 991202 *moves* the
  instruction and leaves no copy. The original shows both in different functions
  (the "compiler mix" class, [walls_and_overturned_walls.md](walls_and_overturned_walls.md)).

### B14. A store of an already-live value leaves the slot empty (91, 233)
- `p->f = 0;`, `p->f = param;`, `p->f = precomputed_local;` emit the store first, and a
  store is not speculated. Only a store whose value must be materialised exposes a
  speculatable op. If the success block really begins with a load, store or call, write
  that memory operation as the first statement of the block.
```c
if (hp > 0) {
    obj->flag = 0;        /* store of a live value first: branch slot stays empty */
    obj->timer = 30;      /* constant stores may follow */
}
```

### B15. Reload vs kept value across a call
- A field read written after a call is never merged with one before it. Reload per call:
  keep the base pointer in a saved register and write `base->field` after each call.
  Kept value: read into a local before the call.

### B16. Constant in the call's delay slot
- Write a constant store, or the last constant argument, as the last statement before
  the call: the store / load-immediate sinks into the call slot and the value
  materialisation is hoisted to the earliest free place. For several constant arguments
  the last one fills the slot. The upper half of a global store's address is formed per
  store, not hoisted.

### B17. One saved-parameter copy fills the next slot
- With two or more parameters live across a call, exactly one copy from an argument
  register to a saved register fills the following branch / call slot; the others are
  hoisted before it. Conditions for the copy in a *call* slot: the call forwards the
  original argument register (not the saved copy) and its result is discarded or stored
  (a kept result puts the saved-register spill in the slot instead). The saved register
  number follows first-use-after-call order.
- Symptom "swapped prologue copies" is far more often a wrong call arity (P1).

### B18. 64-bit-stored parameter
- Declare a parameter that is stored as 64 bits `long long`: a direct doubleword store,
  no 32-bit shift pair. An `int` widened later adds the spurious extension.

### B19. Inverse CSE
- Symptom: the frame is one saved register larger (for example 0x90 -> 0xA0) and the
  target recomputes a subexpression at each use.
- Shape: no shared temporary; write the expression literally at every use, including
  inside the condition that guards it.
```c
if ((end - cur) > 4) { emit(buf, end - cur); skip(end - cur); }
```
- Ext.: 99.87 -> 100. Pairs with an unprototyped callee when the arms pass different
  argument counts (P5).

### B20. Branch-likely is matchable
- The compiler emits a likely branch whenever it can fill the slot with a speculatable
  pure-ALU op from the *taken* path. Read which op sits in the target's likely slot and
  make it the first emitted op of that path.
- Switch state machine: switch on a local copy of the state byte, labels ascending, and
  write the advance with the local so no reload precedes it:
```c
st = obj->state;
switch (st) {
case 0: obj->state = st + 1; begin(obj); break;   /* not obj->state++ */
case 1: obj->state = st + 1; run(obj);   break;
}
```
- Early-return guard: `if (n > 0) { body } return 0;` gives a likely branch to the
  epilogue with the return-value set-up in the slot.
- Loop: the `i++` fills the loop-test likely slot.
- Evidence: 73 already-matched functions contained branch-likely when the class (about
  515 stubs) was parked as impossible; first re-attack wave 7 of 12 matched, and the 5
  misses had the likely branch right with a separate colouring residual.
- A likely branch that will not appear near a float-to-integer helper call is the
  version wall, not this idiom ([mwccps2_versions.md](mwccps2_versions.md)).

### B21. Float compound assignment picks the add operand order
- `x = x + y` loads the left side first and adds with it as first source; `x += y`
  loads the right side first and adds (accumulator, loaded value). Flip the spelling
  when the only residual is an add's operand order or its float register numbers.
- Ext.: nine accumulate sites converted, 99.87 -> 100.

### B22. Scratchpad as `volatile`
- Symptom: a block of scratchpad loads/stores (addresses 0x7000xxxx) comes out in a
  different order, or a load sinks past later stores.
- Shape: `*(volatile float *)0x70003xxx` for those accesses. Later work found a finer
  tool (B32, M3..M8): literal vs extern spelling per address, with `volatile` only on
  the words the original really re-reads.

### B23. Zero assigned inside the condition
Measured on a micro-testbed (233, `-O4,p`), compare of a loaded float with zero:
| Spelling | Zero register | Value register | First compare operand |
|---|---|---|---|
| `x != 0.0f`, `0.0f != x`, `!(x == 0.0f)` | f1 | f0 | zero |
| `float z; z = 0.0f; ... x != z` | f0 | f1 | (reversed registers) |
| `x != (z = 0.0f)` | f1 (loaded second) | f0 (loaded first) | value |
- Use when the residual is the order of the zero move and the load, or the compare
  operand swap. The permuter cannot reach it (the temp is folded before scheduling).

### B24. Zero float argument staged through an int
- Symptom: the target moves zero into the second float argument register before it sets
  the first.
- Shape: `int zi = 0; float z = (float)zi; f(obj, clip, 5.0f, z);`. The int-to-float
  conversion survives long enough to be scheduled ahead of the constant. A plain
  `float z = 0.0f;` is folded back into the call and does nothing (the variant that made
  earlier attempts call the class unmatchable). Placement is forgiving.
- Scope: only when the residual really is that argument order. Apply per call site: only
  the sites where the target sets the later register first (staging every call made one
  function worse). Generalised by B31.

### B25. Float truthiness
- `if (x)` / `if (!x)` on a float lvalue compares with the value as first operand and
  zero second, without changing register colouring. Every explicit spelling
  (`x != 0.0f`, `0.0f != x`, `x != 0`, a hoisted copy) compares zero first. Different
  dimension from B23, which also swaps the registers.
- Ext.: found by a 49-cell variant sweep; then used in at least seven more functions.

### B26. Compound assignment through a pointer
- `*p += -0.2f;` adds with the loaded value as first source; `*p = *p + -0.2f;` and
  `*p = -0.2f + *p;` both give (constant, value). A `float c = -0.2f;` local also gives
  the value-first order. `*p = *p - 0.2f;` is a subtract: a different instruction.

### B27. `break`, not `return`
- Symptom: in a switch state machine the target leaves compare-chain and inner
  conditional slots empty; ours fills them with constants (and turns some branches
  likely).
- Shape: when the switch is the last statement, end each case with `break;` (or a
  shared `goto done;`). Pure join change; it stops the speculation.
- Ext.: one edit fixed the dispatch slot and a slot three levels deep (96.84 -> 98.50);
  another function 90.0 -> 100. It also decides an *inner* switch's slots (96.65 at best
  with `return`, 100 with `break` plus volatile externs).
- Not universal: some matched switches need real `return`s. Measure both.

### B28. Strict relational respell
- Symptom: a set-less-than result is in the assembler temporary in the target and in a
  general register in ours, or the reverse.
- Shape: respell against the adjacent constant: `x > 1` for `x >= 2`.
| Spelling of the same guard | Score |
|---|---|
| `x >= 2` | 99.897 |
| `x > 1` | 100.0 |
| `2 <= x`, `!(x < 2)`, hoisted int temp | 99.897 |
| `x >= 2u` | 99.330 |
| `x - 2 >= 0` | 98.763 |
- Operand order follows the source (`a < n - 1`, not `n - 1 > a`). Do not swap the
  if/else arms to get there (reorders the whole case).

### B29. Fresh vs in-place shift destination
- Symptom: for `(v >> 16) * K >> 15` the target puts the final shift in a fresh register
  and adds into the other; every build on hand reuses the dying register in place.
- Shape: compound assignments on one variable, the add as a separate expression:
```c
int x = next_random() >> 16;
x *= K;
x >>= 15;
out = x + base;
```
- `int x = r * K; x >>= 15;` and stages split over several variables do not work. Fold
  composite scales into one multiplier (`* 5 << 4` becomes `*= 0x50`).
- Ext.: seven functions shared the pattern, none matched before; one went 64.14 -> 100.
  About 50 respellings and a permuter run had failed: when a pattern has no matched
  exemplar anywhere, it is a spelling problem, not a search problem.

### B30. Call hoisted out of a float argument
- `{ float fr = (float)next_random(); ... 1.0f + 19.0f * (K * fr); }` reproduces an
  empty slot in the conversion / multiply sequence where the inline call fills it.
  The opposite also occurs (one function matched with the conversion written inside the
  argument expression): measure both.

### B31. Non-zero int-staged float constants
- Symptom: a float constant argument (or operand) is set up earlier or later than in
  the target relative to a neighbouring load or another constant.
- Shape: `int amp = 20; float v = (float)amp; f(3, 1.0f, v);`. Rules found over six
  lanes:
  1. The staged value must sit in a **float local**; `f(..., (float)t)` in the argument
     list compiles like the literal.
  2. Scaled forms work when the bits are unchanged:
     `int deg = 4; float rate = (float)deg * 0.0174532925f;`.
  3. Reciprocals ("eps lever"): `int e = 1000000; float eps = 1.0f / (float)e;` sets a
     1e-6 argument up early; `int t = 10; float e = 1.0f / (float)t;` for 0.1;
     `3.0f / (float)t` for 0.3. A plain `1.0f / 1000000.0f`, a double or a float local
     do not.
  4. A (0.0, 0.0) pair: `f(1, 0.0f, 0.0f)` sets the first and copies it to the second;
     `int n = 1; float z = 0.0f / (float)n; f(1, 0.0f, z);` sets the second first.
  5. Apply per constant and per site, in the target's order (for example scale, unit,
     eps). When one constant appears at many call sites, enumerate the subsets (2^8
     variants in one batch found the single right assignment for eight calls).
  6. It can be needed in one arm of an if/else only, and it can change scratch registers
     of an earlier compare chain.
  7. It also fixes (value, constant) operand order in adds and compares (F1, K5).
  8. Retry it even when an old note says "int-to-float tried": four such notes were the
     argument-list form of rule 1.
  9. Combine it with the argument spellings before dropping it: in one function the
     staged float alone or a pointer cast alone moved nothing; together they set the
     second argument register before the first.
- Always keep the exact float bits and confirm with the linked-image gate.

### B32. Scratchpad / unsymbolized globals as relocated externs
- Symptom: the upper half of a 0x7000xxxx (or other unsymbolized) address sits in a
  branch delay slot the target leaves empty, or loads/stores around such accesses are
  scheduled or coloured differently, sometimes far from the access itself.
- Mechanism: an address written as a literal is a constant: its upper half can be
  shared and speculated. The original referenced these as ordinary externs with
  relocations; the tell is that the target re-forms the address before every access.
- Shape: for `*(X *)0xADDR` declare `extern X D_ADDR;` and use it directly (strip
  exactly one star; `volatile` stays where it was). Casting an array symbol is worse
  than the literal (Ext.: literal 98.79, array + cast 94.21, direct extern 100). Under a
  non-zero small-data threshold declare an array (`extern float D_70003A20[];`, use
  `[0]`) so it does not become gp-relative.
- It is a per-file, per-address lever: of 47 files converted wholesale 12 improved, 21
  got worse, 14 unchanged. Sweep each address alone, all, all-but-one, and greedy
  combinations; some addresses match only as externs and others only as literals in the
  same function (M2). The expected object must carry the same relocation: that needs a
  build-side opt-in (the project's `// SPAD:` / `// NOSPAD:` directives; see
  [../decomp/pipeline.md](../decomp/pipeline.md) for the build pipeline).
- Yield: the most frequent "delay-slot wall" cure of the project (12 files in the first
  lane, 10 in a per-address sweep, 9 in one wave).

### B33. Switch vs if/else
- A switch `break` leaves the slot of its branch to the join empty; an if/else join lets
  the compiler retarget the branch past the join's first instruction and copy that
  instruction into the slot. Target "branch to join, empty slot" = write the tail as a
  `switch`.
- A sparse switch compares in reverse label order and ends with an unconditional branch
  to the default with an empty slot; bodies stay in label order. A one-case
  `switch (x) { case 7: ... }` gives branch-if-equal to the case plus a branch past it,
  where `if (x == 7)` gives one branch-if-not-equal.
- A long compare-per-constant chain over a type byte is a sparse switch, not an if/else
  cascade (Ext.: 52 -> 100 and 70.6 -> 100 on the first try). An if/else chain merges
  adjacent constants into range tests. Switching on an `unsigned char` adds a byte mask
  before the chain; switch on `int` when the target compares unmasked.
- `a == K1 || a == K2` with an if/else gives branch-if-equal K1 to THEN and
  branch-if-not-equal K2 to ELSE, both slots filled, and leaves the ELSE block's first
  instruction dead after THEN's branch to the join ("branch, empty slot, unreachable
  instruction"). Compare `(unsigned char)d` on an int to keep two compares where
  adjacent constants would merge.
- `if (v >= K || v == K2) return;` before a tail block gives skip-on-range,
  branch-if-not-equal into the block, branch to the end with an empty slot.
- Bare `case N: break;` labels change the chain: list every value the target compares.
- Ternary min/max `a = (a < b) ? a : b` gives a float branch-likely with a move in the
  slot, a branch to the join, and a dead move; `if (a >= b) a = b` gives the other sense.
- More shapes: C4..C8 in part 3.

### B34. Small levers of the same round
- `idx << 2` instead of `idx * 4` in hand-written address arithmetic reverses the add
  operands (see M16).
- Read a global before an unrelated guard to get its load into the guard's own delay
  slot: the compiler never speculates a load from a successor but moves one from the
  branch's own block (`n = count; q = base; if (n == 0) return;`).
- Size stack objects by what the callee writes: a frame 0x20 too small is usually an
  undersized local.
- Hardware / GS register fields are 64-bit bitfields (`unsigned long long FBP : 9;`);
  declare the globals `volatile` if the target keeps the load after the previous store.
- An argument the callee ignores can still be passed (P4); a call with fewer arguments
  needs an unprototyped extern (P5).
- Mixed volatility per scratchpad counter (M4).

### B35. Dispatcher-lane levers
Try in this order before a declaration-order sweep: scratchpad sweep (B32, including
combinations); float truthiness (B25); then:
- Argument evaluation order follows expression weight and a cast counts as weight (P8).
- Byte-table bit test `T[i] & (1U << n)` (R24).
- Real array shapes instead of colouring devices: a table declared `int T[][6]` and
  indexed `[row][col]` matched with the honest two-argument call where the old C passed
  two extra arguments to force a register.
- `(p + K)[j]` vs `p[K + j]` swap the address temporary and the compared byte (R23).
- `flag = (a == b);` matched where `flag = 1; if (a != b) flag = 0;` left a 15-row
  scheduling cluster (R21).
- Chained assignment keeps an address in a register (R19).
- Do not cache a volatile pointer for one store (R22).
- Separate loop counters, and an index spelled `((h + (int)i) << 3)` to keep a
  per-iteration recompute instead of a strength-reduced register (R5, M24).

## Sources

- `docs/fanout/MATCHING_GUIDE.md` — current file (wave and lane logs) **and its
  pre-truncation revision** `docs/fanout/MATCHING_IDIOMS.md` (the pre-truncation guide, restored in the source tree on 2026-12-05; until then only `git show 8cb142d0:docs/fanout/MATCHING_GUIDE.md`) (the
  idiom catalogue proper; the head of the file was cut to the last batch log in commit
  d5cfbd61; the catalogue was restored as `docs/fanout/MATCHING_IDIOMS.md` on 2026-12-05).
- `docs/PROGRESS.md` — "CodeWarrior 2.3.1 matching idioms — CRACKED" (idioms #1..#20
  and the wall datums), s82..s85 summaries.
- `docs/fanout/MATCHING_REFERENCE.md` §7; `docs/PS2_DECOMP_PLAYBOOK.md` §6.
- Project memory: `mwcc-scheduler-model.md`, `branch-likely-unlock.md`,
  `mwcc233-idiom13-unlock.md`, `walls-are-usually-our-bugs.md`.
