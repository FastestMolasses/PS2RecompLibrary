# mwccps2 code-generation model (2.3.x for PS2)

Use this when you need to predict what Metrowerks CodeWarrior for PS2 does with a piece
of C: which instruction lands in a delay slot, when a branch becomes branch-likely, which
register a value gets, how a `switch` is lowered, what `volatile`, small data and the
translation unit change. The levers built on this model are catalogued in
[mwccps2_idioms.md](mwccps2_idioms.md) (IDs like B14, R3, F5 refer to it).

Everything here is *compiler behaviour* inferred from emitted code (controlled
compile-and-diff experiments plus about 2,700 byte-matched functions of one game), not
from compiler source. Build tags: `91` = 2.3 build 991202, `233` = 2.3.3 build 000906.
Where the two differ it is said; differences are collected in
[mwccps2_versions.md](mwccps2_versions.md). Statements marked **unverified** were recorded
once and not re-measured.

## 1. Order of the passes (as observed)

1. Front end and optimiser: constant folding, copy propagation, CSE, strength reduction,
   loop-invariant hoisting. Independent scalar statements keep their source order (A12).
2. Register colouring: saved registers, scratch registers, float registers, each with its
   own ordering rule (§6).
3. A post-colouring list scheduler that moves instructions (loads up, stores and
   constants toward delay slots) and fills delay slots.
4. Late store-to-load forwarding (the float "self-move" is a forwarded re-read emitted
   after colouring, F11).
5. Label padding, decided on (nearly) final offsets (§5).

Consequence: a residual in one place is often decided by a statement elsewhere (which
variable has an earlier live range, a statement three lines up that became "available
early", a literal address anywhere in the function).

## 2. Conditional-branch delay slots

Rule (91, by experiment; holds on 233 except where noted):

- The slot of a conditional branch (equal / not-equal / zero tests, float-condition
  branches, sign tests) is filled with the **first emitted instruction of a successor**
  if that instruction is a *speculatable pure-ALU / immediate* operation: load-immediate,
  upper-half load, add-immediate, register add/subtract, shifts, the integer half of a
  float-constant build, the upper half of a global's or float constant's address.
- **Loads, stores (including a store of zero) and calls are never speculated** from a
  successor. The slot then stays empty.
- The decider is the first *emitted* instruction after value materialisation, not the C
  statement order. The filler may come from either successor; branch polarity does not
  matter.
- A load can still appear in a conditional slot when it is moved from the branch's *own*
  block (C17), and a loop-invariant store was seen speculated into a loop-bottom slot
  (91, one observation).

What follows for matching:

| Target shows | Meaning | Lever |
|---|---|---|
| Empty slot, successor starts with a store of a live value / a load / a call | Natural | B14: write that memory operation first |
| Empty slot, successor starts with a constant store | 91 fills it; 233 leaves it | compile with 233; or RMW / hoisted-constant shapes (B13) |
| Empty slot, successor starts with the upper half of an address | The address was a relocated symbol, not a literal | B32 / M1: declare it `extern` |
| Empty slots throughout a switch state machine | Join shape | B27: `break` instead of `return`; B33: switch vs if/else |
| Slot filled with an op that is also present, dead, at the label | Copy-with-duplicate (233 / 2.4) | B13b, C4, C6 |
| Slot filled, no copy at the label | Move (91) | "compiler mix" class if the rest needs 233 |

Qualifications measured later:

- Literal vs relocated: over 564 matched objects a *literal* upper-half load was
  speculated into a conditional slot 128 times and a *relocated* one never. Exception:
  inside a switch whose outer cases end in `return`, 233 filled inner slots with a
  scratchpad upper half in every spelling; with `break` it did not (B27).
- A slot can stay empty although the successor starts with a safe op (large float-heavy
  fall-through, 91): the rule is not absolute.

## 3. Unconditional branches, jumps and calls

- An unconditional branch or jump slot **can take a store** and an argument
  add-immediate. A store in a conditional slot never happens.
- Call slots: the last-computed argument lands in the slot; argument evaluation order
  follows expression weight, casts included (P8). A constant store or constant argument
  written as the last statement before the call sinks into the slot while its value is
  materialised early (B16). With two or more parameters live across the call, one copy
  of an argument register into a saved register fills the following branch / call slot
  under the conditions in B17.
- A switch `break` leaves its branch-to-join slot empty; an if/else join lets the
  compiler retarget the branch past the join's first instruction and copy that
  instruction into the slot (B33).
- Tail calls: a final call in a `void` function (arguments already in place) is a plain
  jump; an indirect call in return position with pass-through arguments is an indirect
  jump (A19).

## 4. Branch-likely

- A branch becomes *likely* (slot annulled when not taken) when the slot can be filled
  with a speculatable pure-ALU op from the **taken** path. Typical sources: the state
  advance `st + 1` of a switch on a local state byte, the return-value set-up of an
  early-return guard, the loop counter increment, the move of a ternary min/max (B20,
  F14, F15).
- Sparse switches: the first test of the compare chain is a plain branch with a filled
  slot, the others likely branches whose slot holds the case block's first instruction
  (when that instruction is speculatable).
- `return` at the end of switch cases turns some chain branches likely and fills their
  slots; `break` does not (B27).
- The original's build treated calls of the float-to-integer runtime helpers as reading
  the first two argument registers; near such a call it emitted a loop-bottom likely
  branch where 233 emits a plain one (version wall, see the versions doc).

## 5. Dead duplicates and label padding

- **Dead duplicate at the label.** When 233 / 2.4 speculate an instruction into a
  conditional slot they keep a copy at the target label, dead on the taken path (B13b).
  91 moves the instruction instead. Else-if chains, ternaries, `a == K1 || a == K2`
  tests and `case K: default:` labels are the source shapes that leave dead join-head
  copies (C4, C6, B33).
- **Dead unconditional branch + duplicated instruction.** Reproduced by writing the
  shared tail (a call, a store block) inside each arm (A4, C10).
- **Label padding (233).** A forward-branch join label *inside a loop* is padded to an
  8-byte boundary on final offsets: one extra instruction before the loop flips which
  labels get a no-op. No loop, no padding; `for`, `while`, `do` and goto loops all pad;
  a `do { } while (0)` wrapper counts as a loop (C14). Size-optimisation options change
  code generation wholesale and are no lever.
- The original compiler decided the same padding on offsets that did not yet count the
  coprocessor hazard no-ops: with h = hazard no-ops before the label, the label is
  padded when (offset / 4 - h) is even (four labels in two functions fit; delay-slot
  no-ops are counted). So a real loop whose join label has the "wrong" final parity
  cannot match under 233. An early note "mwcc never pads branch targets" (91) is
  superseded for 233.

## 6. Register allocation

### 6.1 Saved (callee-saved) registers

- Locals are coloured in **declaration order** (first declared, lowest free register),
  each taking the lowest register free over its live range; a variable whose range is
  over frees its register for a later declaration.
- **Parameters** that stay live across calls: used raw they are coloured top-down in
  declaration order (three parameters: first -> s2, second -> s1, third -> s0) and after
  the locals; copied into a surviving local (with a cast) they are coloured with the
  locals (R1, R2).
- **Ranges ("webs")**: a variable with several disjoint live ranges is split. The first
  range in the function is coloured early (before the compiler's own loop temporaries),
  later ranges after them and from the top (R3). On 91 the allocator was described as
  keyed on where the range *starts* (A3, A15); both descriptions agree that an earlier
  first use wins a lower register.
- Compiler temporaries (strength-reduced pointers, table offsets) are coloured between
  first ranges and later ranges; a saved-register swap between a counter and such a
  pointer usually means the pointer was a source variable (R8).
- Float parameters live across a call are kept in saved float registers top-down (B12).
- `register` hints are ignored.

### 6.2 Scratch (caller-saved) registers

- Expression temporaries are coloured before variables. Short temporaries prefer free
  **argument registers**; the result register and the first scratch register are used as
  the immediate scratch pair, rewritten per literal. A value that lives across a store
  gets a distinct value register.
- A pointer built over several statements is a variable and keeps its register through
  the chain; the same pointer in one expression is folded into its use (R6, R7).
- Declaration order of leaf temporaries can swap two registers (R11, R12); a chained
  assignment keeps a temporary real (R19).
- The compare feeding a branch is computed into the assembler temporary and folded into
  the branch unless the boolean is stored, assigned back into the compared variable, or
  the relational is respelled (R16, B28).
- No general lever exists for the pool order of short temporaries (largest open class).

### 6.3 Float registers

- F5 rule: temporaries (a load used once, a literal) first; then variables in
  declaration order, lowest free register over the live range; a local filled by a
  plain load and used once is propagated away, a local filled by a `volatile` read is
  kept.
- A single-precision producer (conversion, load, bit reinterpretation) colours to the
  even register in isolation and to the odd companion when it is the first, longer-lived
  operand of a binop whose other operand is also a materialised float; the left operand
  of the emitted binop takes the odd companion (F3, F4).
- In-place accumulation keeps product and sum in the operand's register (F6, F19).

## 7. Float operand order and constants

- A float **literal** compiles to an integer bit-pattern build (upper/lower immediates)
  moved into a float register; there is no literal pool at these options.
- A literal operand is evaluated first and moved to the **first** operand of a
  commutative add or an equality compare; a constant in a float local stays second; an
  int-staged constant (`(float)k` held in a float local) is evaluated in place
  (F1, B31, K5). Otherwise operands are emitted in evaluation order.
- `x += y` vs `x = x + y` and `*p += c` vs `*p = *p + c` choose which operand is loaded
  first and the add's source order (B21, B26). In a chained multiply the final multiply
  follows source order (A2).
- Zero compares: `x != 0.0f` family, a zero in a separately assigned local, a zero
  assigned inside the condition and float truthiness give four distinct
  register/operand combinations (B23, B25).
- `>=` on floats is compiled as the negated `<` (F17). The negation of a ternary
  condition is normalised away (F14).
- Multiply-accumulate pairs are emitted by 233 for sums of products (F22).
- Constant *placement*: literals are materialised just before use; an int-staged
  constant is set up where its statement stands (B24, B31). The set-up order of several
  float constants before a call can depend on the function compiled immediately before
  in the same file (T2).
- Coprocessor hazards: the compiler inserts a no-op after a general-to-float register
  move and between a float compare and its branch.

## 8. Switch lowering

- **Sparse**: a compare chain emitted in the **reverse** of source label order, case
  bodies in source order, a final unconditional branch to the default with an empty
  slot. Chain constants can be reused by case bodies. Stacked labels share a body.
- **Dense**: a bounds check, then an indirect jump through a table of code addresses
  that is `.rodata` of the function's own object (a local anonymous symbol). 91 schedules
  the index shift before or between the two halves of the table address (and may put
  the upper half in the bounds-check slot); the original, and 233 on which the
  dispatchers were matched, keeps the halves adjacent with the shift after them.
  `#pragma schedule off` reproduces the adjacent order on 91 but is function-wide.
- A switch on an `unsigned char` masks first; on an `int` it compares unmasked.
- An if/else chain over the same values is *not* equivalent: it tests in source order
  with the opposite branch sense and merges adjacent constants into range tests.
- A jump-table entry may land mid-block in another case's body (fall-through cases).
- Linking a compiled table needs its `.rodata` pinned at the original address; that is a
  build problem, not a compiler one ([../decomp/linker_and_layout.md](../decomp/linker_and_layout.md)).

## 9. CSE, reloads, strength reduction

- A call is an aliasing barrier: a field read after a call is never merged with one
  before it (B15).
- Member access through the base pointer is recomputed per use; a pointer alias or a
  cast-plus-offset form is hoisted into a register (A10, M14).
- A repeated subexpression is shared into a saved register (frame grows) unless it is
  written out at each use, guard included (B19). An `unsigned` parameter stopped a
  loop-sum from being shared across a call (M18).
- Induction variables: `p + i` with the base in its own local, or an index spelled
  through an int cast, keeps the per-iteration recompute; inline asm statements in the
  loop also stop strength reduction (M24).
- A compare constant and a later store of the same constant are one value (K6).
- Compound assignment re-reads its left side (`x -= c` reloads; `x = x - c` reuses the
  computed value) — measured on overlay code, one note.

## 10. Memory access order, `volatile`, forwarding

- Loads are hoisted as early as the scheduler can; stores sink toward later slots.
- **Literal addresses** (`*(T *)0xADDR`): the address is a constant. Its upper half can
  be shared, hoisted into a preceding branch slot and speculated; but the compiler
  never moves a load above a store to a *different literal address*, so literal stores
  pin order (M8).
- **Relocated externs**: the address is re-formed per access, is not speculated into
  conditional slots (§2), and loads may move past stores to other externs. Zero and
  constant stores to plain externs may be reordered among themselves (M3).
- **`volatile`**: keeps access order *among volatile accesses* only (M5); pins the store
  order of globals (M3); stops propagation of a loaded value (F5); blocks speculation of
  a load across a branch but not the sinking of a store into an always-executed slot
  (A18). For long blocks of distinct gp-relative volatile globals, 91 preserved only
  per-object order and interleaved different objects; short mixed blocks kept program
  order.
- **Forwarding**: between accesses with the same spelling a just-stored value is
  reused; a store through a literal followed by a load through the extern (or the
  reverse) is a real reload; a load from a volatile relocated extern right after a
  store to it was forwarded, while a plain extern or a literal volatile cast was
  re-read (M7, F11, F12; measured in different functions, treat as tendencies).
- Scratchpad RAM (0x70000000 region on the EE) is where these effects concentrate,
  because disassemblers leave those addresses unsymbolized and first-draft C spells them
  as literals (B32).

## 11. Small data (`-sdatathreshold`)

- An object of size <= threshold is addressed gp-relative; larger ones by an absolute
  upper/lower pair. The **default threshold is 8** on 91, 233 and 2.4 (extern char
  arrays of 1/2/4/5/8 bytes gp-relative, 9+ absolute, with no flag given).
- The size is the *declared* size: over-declare (`extern int G[2];`), or declare an
  unsized array, to force absolute addressing of one global in a gp-relative file
  (A20, M11). A scalar extern is absolute only under an explicit threshold 0.
- An 8-byte (64-bit) global needs threshold 8 to be gp-relative.
- A tentative definition (no `extern`) emits a local small-bss object.
- The threshold is a per-file fact of the original build: files of one original
  translation unit share it, and a same-file static callee must be compiled at its own
  unit's threshold or its bytes differ (T1). Values seen in one game: 0, 4, 8 mostly;
  1, 2, 16, 0x20, 128 in a few files.

## 12. Addressing forms

- Literal cast for a *store or load*: bare constant through the assembler temporary, no
  relocation. Literal cast as a *pointer argument*: upper-half load plus OR-immediate
  (never matches a relocated pair: pass a named symbol, P12).
- Relocated pairs may be split across two registers when the destination is a saved
  register or a second live temporary; short temporaries build the pair in one register.
- Offsets above 0x7FFF from a base: declared as a struct member the compiler adds the
  upper half of the offset to the base and uses the lower half as displacement; a raw
  cast gives an add-immediate chain (M13).
- Quadword stores: `*(u128 *)(base + off) = v` does not fold the offset; a member or an
  array index does (A9).
- Address sums: the operand order of the add follows the spelling (M16).
- Relocation *naming* (symbol + offset vs a neighbouring symbol, relocation entry order)
  is not code: normalise it in the comparison, not in the C
  ([../decomp/pipeline.md](../decomp/pipeline.md)).

## 13. Aggregates, 64-bit and 128-bit values

- Saved registers and the return address are saved with **128-bit stores** at a 16-byte
  stride; register moves and zeroing use the EE byte-add-with-zero form (a move, not
  SIMD). 64-bit saves and 64-bit add-with-zero moves mark the *other* compiler
  ([identify_compiler.md](identify_compiler.md)).
- An aggregate assignment copies with batched loads then stores; per-quadword
  assignments interleave (A5). 128-bit types are available as
  `typedef int u128 __attribute__((mode(TI)));`.
- A 16-byte struct copy and a u128-cast copy differ; a 12- or 20-byte aggregate copy
  moves its last word through a float register on every build on hand (original:
  integer register; open residual).
- 64-bit: an `int` widened to 64 bits adds a shift-pair sign extension; a `long long`
  parameter is stored directly (B18); a `(short)` cast on an int-cached halfword forces
  a redundant extension pair (A16a); bit-packers need per-field casts (M23); hardware
  registers are bitfield structs (B34).
- `(unsigned int)floatvalue` and double comparisons call compiler runtime helpers by
  link name (F24).

## 14. Translation-unit effects

- Each function is emitted into its **own `.text` section** (with a `.mwcats` catalog
  section per function), so one file can hold several functions and they stay
  separable.
- **Static callees defined earlier in the file**: the compiler knows which registers
  they use and keeps values in caller-saved registers across the call, skips argument
  re-set-up, and may choose other temporaries. A non-static earlier definition has no
  such effect; `-help all` lists no interprocedural option (T1).
- **Compiler state carried between functions**: the set-up order of float constants can
  depend on the function compiled immediately before (T2, T3). An early finding that
  "scheduling is strictly per function" is therefore superseded in these two respects.
- Inlining: `static inline` helpers and `#pragma inline_depth(n)` are honoured; large
  static helpers were not inlined by keyword or flags (T4).
- Local data (`static const` tables, string literals, jump tables) goes to the object's
  own `.rodata`; an unused or unfoldable constant leaves data that changes how the
  function can be linked (K9).

## 15. Prologue, epilogue, frame

- Frame sizes are multiples of 16; each saved register costs 16 bytes. Tells:
  one extra saved register (frame +0x10) = a shared subexpression (B19), a pointer alias
  (M14), a float constant in a local (F2) or a spilled value the original kept in a
  caller-saved register across a same-file callee (T1); a frame 0x20 too small = an
  undersized stack object (M22).
- Parameter copies into saved registers: order and delay-slot placement follow B17; a
  "swapped prologue copy" is usually a wrong call arity (P1).
- Two-exit epilogues (duplicated register restores) come from early-return shapes
  written as the if-true arm with duplicated returns (C1, F16).
- Recorded on 91 and not re-examined on 233 (**unverified** today): the original placed a
  float constant load or a global address pair right after the stack adjustment, before
  the register saves, where 91 sank it to the use or split the pair around a save. The
  named example functions all match under 233 now.

## 16. Options and pragmas that were probed

| Probe | Result |
|---|---|
| `-O4,p` | The matching level for all game code |
| `-O3,p`, `-O4` | Identical output on the cases tried |
| `-O2,p` | Worse overall; recovers a dead branch but leaves slots unfilled |
| `-O4,s`, `#pragma optimize_for_size` | Different code generation (float constants move to `.rodata`): no lever |
| `-opt nointerleave` | No change |
| `#pragma schedule off` | Disables the scheduler for the whole function: diagnostic only |
| Section / scheduling pragmas other than `schedule`, `optimization_level` | Rejected by 2.3 |
| `-relax_pointers` | Used only to make measurement variants compile |
| `register` | Ignored |
| Inline flag sets (five) | Did not inline large static helpers |

## Sources

- `docs/fanout/MATCHING_IDIOMS.md` (the pre-truncation guide, restored in the source tree on 2026-12-05; until then only `git show 8cb142d0:docs/fanout/MATCHING_GUIDE.md`) ("MWCC POST-RA SCHEDULER MODEL",
  "WALL-CLASS IDIOMS", "KNOWN WALLS", m3-matching round, rounds 6..8) and the current
  `docs/fanout/MATCHING_GUIDE.md` (lanes MATCH-A21 .. MATCH-9).
- `docs/PROGRESS.md` ("CodeWarrior 2.3.1 matching idioms — CRACKED" and its wall data).
- `docs/AREA21_OVERLAY.md` ("Loop label padding"); `docs/AREA14_OVERLAY.md`.
- `docs/PS2_DECOMP_PLAYBOOK.md` §2a, §6, §6a; `tools/decomp/build.py`;
  `tools/decomp/tu_static.py`; `<repo>/../jrtable-testcase/README.md`.
- Project memory: `mwcc-scheduler-model.md`, `matching-frontier-wall-bound.md`.
