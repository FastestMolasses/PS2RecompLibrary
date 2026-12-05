# m2c as the first-pass decoder

Use this when you have hundreds of undecompiled functions and want a machine-made C
draft of each one to rank them and to give agents a starting point. It covers the
pinned version, the prelude that makes the draft compile under the game's compiler,
the clean-up pass, jump-table decoding, what a draft still needs before it is a
matching candidate, and the measured yield of the m2c -> idiom fan-out -> permuter
pipeline.

m2c is third-party (`matt-kempster/m2c`, GPL-3.0). It is run as a separate program
from its own checkout and is not part of this library. Our glue is in
`tools/match/m2c_support/` and `tools/match/` (`m2c_clean.py`, `baseline.py`,
`jtbl_prep.py`, `trim_prelude.py`).

## 1. Setup

- Clone m2c into the project (ignored) and pin it. Every number in this document was
  produced with commit `749b75bc218d969526524d968d2ba134bcf05130`
  (`tools/match/m2c_support/PINNED_COMMIT.txt`).
- It runs natively on the host (Python); no container.
- Command, per function:
  `m2c.py --target mipsee-mwcc-c --valid-syntax <function.s> | m2c_clean.py`
  *tool behaviour (m2c)*: the `mipsee` targets understand the EE's ABI and 64-bit
  registers; `--valid-syntax` emits unknown types and unhandled instructions as macros
  so the output is compilable without a human.
- Feed it the build's **normalized** `.s` when one exists (the same file the target
  object is assembled from); for a jump-table function feed the pair from section 4.

## 2. The prelude: make the draft compile with no project headers

*Project convention.* Matched sources in the source project include no shared header,
so the draft has to compile standing alone. A prelude is inlined ahead of the m2c
output:

- the fixed-width typedefs m2c uses (`s8` ... `u64`, `f32`, `f64`), with EE widths;
- 128-bit integer types, with a struct stand-in under `-DPERMUTER` so the same file
  parses in decomp-permuter's pycparser;
- `NULL`, `memcpy`;
- m2c's own fallback macro block from its `m2c_macros.h` (unknown types as `int`,
  unknown field access as a byte-pointer offset cast, unhandled instructions as `0`).

`m2c_support/make_prelude.py` generates it from our half plus your m2c checkout's
macro block. Put **nothing game-specific** in it: a struct or extern in the prelude
makes drafts compile for the wrong reason and then has to be carried into every
committed file. After a prelude-based match, `trim_prelude.py` reduces the inlined
block to the symbols the body uses (removing unused declarations cannot change
codegen; the integrator re-verifies anyway). Later waves stopped committing the
prelude at all: agents rewrote the draft in the committed convention (plain `int` /
`char` / `float`, explicit casts, `*(type *)(p + off)` or real structs).

## 3. The clean-up pass (`m2c_clean.py`)

*compiler behaviour (mwcc for PS2)*: its front end rejects two GCC-isms m2c emits.

| m2c output | mwcc error | Rewrite | Why it is safe |
|---|---|---|---|
| arithmetic on `void *` | "illegal type" | `void *` -> `s8 *` | GCC treats `void *` arithmetic as byte-sized |
| `*(void *)ADDR = v` (width unknown) | "cannot convert" | cast to `s32 *` | these are word accesses in practice; a wrong width simply fails to match and is triaged out |

Measured: without the pass about 40% of drafts failed to compile; with it about 75%
compiled.

**Do not pass `--context` under mwcc.** A context file gives m2c more specific
argument types, and stricter types produce *more* "cannot convert" failures: compiled
drafts fell from 53 to 22 on one sample. Run with no context and every unknown as
`int`.

## 4. Jump tables (`jtbl_prep.py`, `gen_jtbl_rodata.py`)

*tool behaviour (splat 0.40.1)*: PS2 jump tables it does not recognise are emitted as
raw address words, so m2c stops with "jump table is not provided" and every switch
dispatcher looks undecodable. Extermination example: about 146 functions sat at 0%.

- `jtbl_prep.py <func>` finds each table the function references, reads its entries
  from wherever splat put them (often another function's file), inserts labels at the
  targets, and writes a function `.s` + table `.s` pair for m2c. m2c then produces a
  real `switch`. Nothing canonical is modified.
- `baseline.py` detects dispatcher functions and feeds the pair automatically.
- If m2c still leaves an indexed-table expression, recover the switch by hand: the
  dispatch loads the index, bounds-checks it against N, loads the entry and jumps;
  case k is the k-th table entry, including empty and fall-through cases.
- **Decoding is not the same as matching, and the first verdict here was wrong.** The
  first dispatcher wave decoded 21 functions to 89-98% and matched none; a five-agent
  research workflow then "proved" the class unmatchable. The defect was in the
  pipeline: the target object was assembled without the function's own table. See
  [matching_waves.md](../decomp/matching_waves.md) section 9 and
  `gen_jtbl_rodata.py`'s header for the fix (including the multi-table case). After
  it, 10 of the first 23 dispatchers matched at once.

## 5. What a draft needs before it is a candidate

A draft is a reading aid. Expect to fix, in this order:

1. **Signatures and prototypes.** m2c guesses argument counts and types from one
   function. Check every callee against its *definition* (or against byte-matched
   callers). Floats in the wrong position move integer arguments between registers.
   This single class produced jumps like 55% -> 96%, so a low baseline does not mean a
   hard function.
2. **Field widths and strides.** Unknown accesses default to words. Read the load
   width and signedness off the target; fix array strides.
3. **Control-flow form.** m2c writes `goto` and if-chains. The compiler cares whether
   the source was a `switch`, whether cases end in `break` or `return`, whether a loop
   is `for` / `while` / `do`, and in which order arms were written.
4. **Values the macros hid.** `M2C_ERROR(...)` and friends compile to `0`: every one
   marks an instruction m2c could not express (multiply-high, unaligned access,
   coprocessor operations). Decode those by hand or the function is silently wrong.
5. **128-bit and vector operations.** A 128-bit move is often an ordinary struct copy
   or a register save; arithmetic 128-bit or vector-unit instructions are hand-written
   code. Pre-filter those functions out of decode waves by grepping the `.s`.
6. **The committed convention.** Strip the prelude types, name things, write the
   semantics comment. Then start on compiler idioms (`knowledge/compilers/mwccps2_idioms.md`).

Pre-filters that saved waves (classes that are not standalone C functions): vector
coprocessor macro code; functions splat split at a false boundary (a head with a
prologue and no return, a tail with no prologue that consumes live saved registers:
merge the pair first); data that splat disassembled as code.

## 6. Measured yield

*Extermination, mwcc 2.3 build 991202 as the only compiler at the time.*

| Stage | Number |
|---|---|
| m2c draft compiles after clean-up | about 75% |
| m2c draft is a 100% match by itself | about 1 in the 1,043-function backlog |
| fan-out waves on candidates with baseline >= 85% | 9 of 95, then 4 of 44: about 9% to true 100% |
| low-baseline tail | about 0 from breadth waves |
| permuter on the wave's near-misses (unseeded) | about 6% (2 of 31) |
| whole first campaign (about 600 candidates, 7 breadth + 2 permuter waves) | about 26 functions to clean readable C |

How to read that table:

- The pipeline **industrializes reaching the residuals; it does not remove them.** The
  91% that parked did so on compiler behaviours nobody had modelled yet. The campaign
  was declared "frontier exhausted" at that point, which was wrong: the next step
  changes came from (a) a later compiler point release selected per file, (b)
  systematic controlled experiments per residual class that produced new idioms, (c)
  fixing our own pipeline (target normalization, prototypes), and (d) committing
  body-correct near-misses instead of discarding them.
- Baseline percentage is a *ranking* signal, useful while the pool is rich. Once the
  easy vein is gone, per-region historical yield overestimates fresh-stub yield:
  earlier waves already took the easy ones.
- A decode wave late in the project is mostly a **near-miss generator**: per 16 fresh
  stubs, roughly one clean match, about nine body-identical near-misses, and the rest
  classes that needed pipeline work. Plan the integrator for near-misses from day one
  ([matching_waves.md](../decomp/matching_waves.md) section 6).

## Sources

- `tools/match/PIPELINE.txt`, `tools/match/baseline.py`, `tools/match/m2c_clean.py`,
  `tools/match/jtbl_prep.py`, `tools/match/gen_jtbl_rodata.py`, `tools/match/trim_prelude.py`
- `tools/m2c/exterm_prelude.h`, `tools/m2c/PINNED_COMMIT.txt` (our files in the
  untracked m2c checkout)
- `tools/match/general_wave.js`, `tools/match/jtbl_wave.js`, `tools/match/jtbl_research.js`
- `docs/PROGRESS.md` (session 83 campaign entry), `docs/PS2_DECOMP_PLAYBOOK.md` section 2a
- project memory: `m2c-permuter-pipeline.md`, `producer-vein-mined-out.md`
