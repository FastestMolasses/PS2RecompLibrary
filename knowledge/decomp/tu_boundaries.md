# Translation-unit boundaries: discovery, `TU_STATIC`, split and merged functions

Use this when a residual concentrates around calls to nearby functions (an extra saved
register, a larger frame, a value the original keeps in an argument register across a
call), when you need to know which data belongs to which function's object, or when
splat split one function in two (or one module's functions at every call target).

Related: [pipeline.md](pipeline.md), [linker_and_layout.md](linker_and_layout.md)
(pinning the data once you know whose it is), [splat_and_symbols.md](splat_and_symbols.md),
[overlays.md](overlays.md), `../compilers/mwccps2_idioms_3.md` (the same-file static
callee idiom and its tells), [playbook.md](playbook.md) section 6a.

## 1. One function per file is a convenience, not the truth

The build treats every function as its own file, unit and link object
([pipeline.md](pipeline.md) section 2). The original compiler saw several functions per
translation unit and used that:

- *Compiler behaviour (mwccps2 2.3.3; evidence: five near-misses matched at once when
  it was supplied):* for a call to a `static` function defined **earlier in the same
  file**, the compiler knows which registers the callee uses and keeps values in
  caller-saved registers across the call. A one-function file must reload or spill;
  the residual then looks like register colouring, a missing argument move, or a
  branch-likely after the call.
- *Compiler behaviour (any):* an object's `.text` and its `.rodata` (jump tables,
  constants, strings) are gathered into different output regions by the linker, in
  object order. Data that looks far away and "external" is usually the function's own.

Treat TU discovery as information first. Record a discovered boundary even when you
do not restructure: it explains a neighbourhood of near-misses.

## 2. Discovering boundaries

| Signal | What it shows | Cost |
|---|---|---|
| **Static-data ordering test** (below) | which data is per-object, and therefore that function→data pairs follow object order | minutes, whole binary |
| A caller has an extra callee-saved register save and a larger frame than the target, residual at call sites | the callee was visible to the original compiler | per function |
| Residual at a call to a **nearby lower-address** function that is itself byte-matched | candidate same-file static callee | per function |
| Pasting `static` copies of neighbours into a scratch file moves the score a lot | those functions shared a TU (one dispatcher went 88.2% → 99.6%, proving four contiguous functions were one TU) | one compile |
| A TU-static variant fails to **compile** because caller and callee disagree on a call | one of the two declarations is wrong: read the callee's argument registers at that call | free finding |
| Compiler/flag clusters (a run of addresses that all need the same point release or small-data threshold) | file-level build settings, hence likely file boundaries | from the directives you already wrote |
| Alignment gaps between functions (zero words before an aligned start) | a possible object boundary (objects start aligned) | **unverified** as a boundary detector here; the gaps exist and are preserved by slot sizing |

### The static-data ordering test

Sort every function→data reference (jump tables first: they are unambiguous) by
function address and count **order inversions** in the data addresses.

- Zero inversions means the data is per-object and preserved link order in both
  regions. *Extermination: 0 inversions across 159 function→table pairs.*
- Genuinely shared or external data does not keep order.

What it bought: the "all jump tables live in one external unit, so dispatchers cannot
match" verdict was wrong. Each table belongs to its function's object, so the expected
object must carry it ([pipeline.md](pipeline.md) 3.3 #6) and the compiled one may
link if its table is pinned ([linker_and_layout.md](linker_and_layout.md) section 6).
21 of 23 already-decoded dispatchers improved and 10 went straight to 100% the day the
expected objects got their tables. *Cost of the wrong verdict: ~140 functions parked
for two sessions.*

Run the same test for other per-object data (string literals, float constants, local
constant arrays) before deciding where they "live".

## 3. `// TU_STATIC:` — same-TU callees without giving up one-unit-per-function

**What to write** (in the caller's file):

```c
// COMPILER: mwcc233
// TU_STATIC: helper_fn
...
static void helper_fn(unsigned char *p);   /* gives the included definition internal linkage */
#include "src/helper_fn.c"                  /* the callee's own unit, unchanged */

void caller_fn(...) { ... helper_fn(q); ... }
```

The callee keeps its own file, unit and link object. The caller's object is compiled
with the static copy in front and then `tu_static.py` removes the copy.

**Why it can work** (compiler behaviour, mwccps2 2.3.3): every function is emitted
into its own `.text` section, so the copy is separable. Check this for your compiler
before relying on the mechanism.

**What `tu_static.py` checks before it removes anything** (every failed check deletes
the object and exits non-zero, so the slot falls back to the original assembly and
the unit is not counted):

| Guard | Reason |
|---|---|
| the caller is a global function in the object | sanity |
| each named callee is a **local** function symbol, **alone** in its own `.text` section, starting at 0 and filling it | otherwise the copy is not separable |
| the copy's bytes and relocation (offset, type) list equal the callee in `build/expected/<callee>.o` | proves the static copy compiled to exactly the original callee, so the register knowledge the compiler applied is the original's |
| before that comparison, address pairs against undefined `D_<addr>` externs that the expected object spells as bare constants are resolved into the immediates | a callee that names scratchpad externs compiles relocations where splat's target has literals |
| the copy may reference local data only if it is its **own `.rodata`** (a switch table), referenced by nobody else, whose resolved bytes equal the original table at the address the original instruction pair builds | the table goes away with the copy; the callee's own unit links its table in place |
| no kept section references a dropped section | the result must be a self-contained one-function object |
| an already-stripped object is accepted unchanged | idempotence |

Afterwards the callee symbol is an undefined global, so the caller's calls are
ordinary external relocations resolved to the callee's own unit at link time. Nothing
is added or substituted; only a duplicate is removed.

**Preconditions and traps:**
- The callee must itself be a byte-matched compiled unit (its expected object is the
  reference).
- Caller and callee now share one set of declarations: reconcile conflicting
  prototypes and globals first. Such a conflict often marks a **wrong call** in the
  caller (an argument the original never sets).
- The callee must compile to its original bytes under the **caller's** flags (same
  small-data threshold, same compiler build).
- The include path is relative to the compiler's working directory (the repo root).
- The incremental build must know: the caller's key covers the included file, the
  callee's expected-side inputs, `tu_static.py`, `rodata_pin.py` and the original ELF;
  the callee's expected object is rebuilt before the caller compiles
  ([pipeline.md](pipeline.md) section 5).
- Only a callee defined **earlier** helps (that is what the compiler has seen).

**When to try it:** the diff sits at a call to a nearby lower-address callee: a
missing argument move, a value kept in an argument register across the call, a
branch-likely right after it. `test_tu_static.py` exercises the stripper on synthetic
objects.

## 4. Real multi-function units

Merging functions into one file that emits several symbols is the faithful structure,
and a trap for a one-unit-per-function build: the merged file may stop being scored
and can remove functions that already matched.

- Boot ELF pipeline here: not supported; `TU_STATIC` covers the register-knowledge
  case.
- Overlay pipeline here: a C file may hold several functions. The compiled object
  (one `.text` per function) is merged into one `.text` by a relocatable link of the
  object alone, with an assertion that the merged size equals the laid-out size, and
  it then covers the pieces it spans ([overlays.md](overlays.md) section 5).
- If you design a new build and want multi-function units from the start: score by
  function symbol (objdiff does), make the link list per object rather than per
  function, and size the slot as the span of the object's functions. **Unverified**
  here (we never ran the boot ELF that way).

## 5. Split functions: detect and merge

**Symptom.** splat cuts one function in two at a mid-computation boundary: a HEAD
(prologue, no return, falls through) and a TAIL (no prologue, the real epilogue).

**Detection sweep** (every function pair in address order):
1. HEAD's last instruction is ordinary code: **no return and no jump**. A HEAD that
   ends with a tail-call jump is a complete function (three such false positives here).
2. TAIL has no prologue.
3. TAIL has **zero call references** anywhere (it is fall-through, not a callee).

*Extermination: six pairs. Four of the six tails sat exactly 4 bytes past a multiple
of 0x40000, which points at a splat/disassembler heuristic rather than at the code;
look at such addresses first. The cause is **unverified**.*

**Merge recipe** (each step exists because skipping it broke something):
1. Add to `symbol_addrs.txt`: `HEAD = 0x<head>; // type:func size:0x<gap to tail + tail size>`.
   No semicolon inside the comment.
2. Re-run splat.
3. **Delete the orphaned TAIL `.s`** from the asm tree: the filler globs every `.s`
   and would place the region twice.
4. Remove the TAIL's placeholder source file; update the HEAD's stub header (size).
5. If the pair were stubs, the objdiff unit list needs no edit; otherwise regenerate it.
6. Keep the TAIL's row in any function table as "merged into HEAD"
   (`[tool.reconcile_functions_csv.merged_tails]`), and drop the TAIL from the
   cross-label list once nothing branches into it by label.
7. Full gate. Expect the first re-split after a long time to rewrite many `.s` files
   (names in operands only): here 1,954 files changed text with identical bytes,
   because the asm tree had been stale against ~165 accumulated names.

What merging buys: one coherent function for anyone reading or porting it, and the
possibility of a single-unit decompilation later. It does not by itself make the
function matchable (four of five merged functions here were jump-table state machines
that needed the table work first).

Related cases:
- **Splits at every call target of a module** are not this: they come from a wrong
  segment address ([overlays.md](overlays.md) section 3). Fix the address.
- **Two functions in one slot** (the opposite error): scan each slot for code after a
  return's delay slot that is not padding. One module here was checked that way and
  had none.
- **Switch cases split off as functions:** splat can cut a jump-table dispatcher's
  cases into separate "functions"; merge them with their dispatcher the same way.

## Sources

- `tools/decomp/tu_static.py`, `test_tu_static.py`, `build.py` (`file_tu_statics`,
  `unit_key`), `rodata_pin.py`, `reconcile_functions_csv.py`, `fill_unmatched.py`;
  `tools/overlay/fill_overlay.py` (`_merge_text_sections`, `plan_absorption`);
  `tools/match/gen_jtbl_rodata.py` (Extermination decomp @ 61be81f3)
- `docs/PS2_DECOMP_PLAYBOOK.md` (2a, 6a), `docs/NEARMISS.md` (rounds 7 and 8 notes),
  `docs/AREA13_OVERLAY.md`, `docs/OVERLAYS.md` (section 6)
- `config/symbol_addrs.txt` (the merged-pair comments)
- project memory: readable-c-frontier-exhausted (the merge recipe and the sweep),
  functions-csv-unreliable
