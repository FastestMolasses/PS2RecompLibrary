# ee-gcc byte-matching (SDK, libc, libgcc regions)

Use this when part of a PS2 executable was not built by the game's own compiler: the
Sony SDK libraries, crt0, newlib and libgcc objects that every game links. It covers
how to recognize that code, which ee-gcc reproduces it, how to invoke it so the bytes
come out right, the source idioms found, and the "walls" that were recorded and later
overturned.

Everything here was measured on one game (Extermination, SCUS-97112, SDK objects from
1999-2000) with **ee-gcc 2.9-991111-01** unless a line names another version. Rules are
*compiler behaviour (ee-gcc 2.9-991111-01)* unless tagged otherwise. CodeWarrior idioms
are in `knowledge/compilers/mwccps2_idioms.md` and its siblings; the cross-compiler
triage is in `knowledge/compilers/matching_triage.md`.

## 1. Recognize ee-gcc code before you attack it

Do this first. Functions attacked with the wrong compiler sit parked for weeks.

- **Tell-tales in the disassembly** (*compiler behaviour, gcc 2.x for EE*): the return
  address and callee-saved registers are saved and reloaded as 64-bit doublewords;
  register copies are spelled as a 64-bit add of zero; call delay slots are left empty
  far more often than filled; a frame pointer is kept in `s8` (fp), copied from
  the stack pointer. CodeWarrior for PS2 saves 128-bit quadwords and copies
  registers with a packed-byte add of zero, so the two are easy to tell apart.
- **Stride of the save area** identifies the *version*: 2.9-991111-01 spaces saved
  registers 16 bytes apart; ee-gcc 2.96 spaces them 8 bytes apart. Evidence: 2.96
  matched only single-saved-register functions; 2.9 matched multi-save ones at once.
- **Where it lives**: the lowest addresses of the executable (crt0, libkernel, the
  device libraries, then libc / libm / libgcc). Extermination example: about 710
  functions from 0x00100000; by the per-file `// COMPILER:` routing of the matched
  units the ee-gcc code ends at 0x00128350 and CodeWarrior code starts at 0x00128390
  (older notes of that project gave 0x120000 and 0x128000: round numbers, not the
  boundary).
- **Names are a tell** (*project convention*): a string-based naming pass names an
  unnamed function after a string it references (in the source project its own
  `name_functions.py`, `sub_<slug>`; an earlier note here and in the project's playbook
  credited splat). A function whose auto-name reads like a library error message is
  vendor library code, so it routes here, not to the game compiler. Extermination
  example: several video-decoder library functions scored 0% under CodeWarrior and
  matched under ee-gcc once relabelled.
- **`.comment` will not tell you**: it names the game's compiler only.
- **Route per file, not per project** (*project convention*): a `// COMPILER: eegcc`
  line in the file's leading comment block. A batch of libgcc arithmetic routines
  matched immediately once routed. Hand-written assembly (crt0's entry, interrupt
  stubs) lives in the same region: label it as such instead of grinding it.

Symptom that sends you here: a low-address function at 40-80% under the game compiler
whose prologue shape is wrong from the first instruction.

## 2. Which ee-gcc, and where to get it

Obtain compilers yourself; never commit them. The source project used the rebuilt
toolchains published in the `decompme/compilers` repository (GPL toolchain builds).

| Build | Use | Evidence |
|---|---|---|
| ee-gcc 2.9-991111-01 | the matching compiler for the SDK region | 255+ units byte-identical |
| ee-gcc 2.96 | **assembler only**, per file (section 4) | cc1 has the wrong save stride; its gas fills call/return delay slots |
| ee-gcc 2.95.3-136 | newlib's EE `memcpy` / `memmove` were built by it | **unverified**: no build mode was added; those two stayed at 87% / 81% |
| ee-gcc 2.9-990721 | not used | reported to annul delay slots more eagerly at `-O2` (**unverified**, one probe) |

- A raw vendor binary of the same compiler produced byte-identical output to the
  rebuild, and was dropped: murky provenance, and redundant. Prefer the source rebuild.
- The whole SDK region did **not** need the SDK itself: only the compiler. Stock library
  source shapes come from public newlib / libgcc / fdlibm.
- One game can contain objects from more than one ee-gcc release (libraries are
  prebuilt). When a library's functions all resist in the same way, test another
  release on that library only.

## 3. Invocation: every flag at every stage

Template: `templates/config/toolchain/ee-compile.sh`. What it does and why:

- **Run cc1 and as as two explicit stages under `qemu-i386`**; do not call the gcc
  driver. The driver execs its sub-programs, which fails under qemu user mode. The
  binaries are 32-bit Linux programs, so the image needs the i386 libc and
  `QEMU_LD_PREFIX=/`.
- **Pass the driver's `-D` list by hand** (`-D__mips=3 -D__mips64 -D__mips_eabi
  -D__mips_single_float`, the `R5900` / `MIPSEL` family, `__SIZE_TYPE__=unsigned int`,
  `__PTRDIFF_TYPE__=int`, `__LONG_MAX__` as a 64-bit value). `long` is 64-bit.
- **`-G0` must reach the assembler as well as cc1.** cc1 emits a single-precision
  load-immediate pseudo-instruction for float constants; without `-G0` this gas expands
  it through a gp-relative literal pool instead of building the value from two
  immediates and moving it to the FPU. Symptom: every function containing a float
  constant mismatches, whatever the C. Cost: the lane's fourth tooling bug presenting
  as a compiler wall; one word fixed it (one math routine 83% -> 100%).
  Validation that the change was safe: all 255 already-matched units rebuilt
  byte-identical with and without the flag. Do that check for any pipeline-wide flag.
- **`-O2` is the default**; a few objects want `-O1` or `-O0` (try them in the per-file
  `// CFLAGS:` line before parking).
- **Flags that do not exist in this lineage** (cc1 rejects them): `-mbranch-likely`,
  `-fno-optimize-sibling-calls`, `-mabi=o32` / `-mabi=32`, `-march=r5900`. EABI is the
  default and only ABI. `-mips2/3/4` and `-mcpu=r5900` change nothing.
- **Register names in diffs**: EABI passes eight integer arguments. A diff tool that
  prints the fifth to eighth argument registers under their o32 temporary names is
  showing the same physical registers. "o32 versus eabi" as a residual is always a
  misdiagnosis.

## 4. What the build route does for an ee-gcc file

*Project convention* (`tools/decomp/build.py` in the source project; the build itself is
documented in `knowledge/decomp/pipeline.md`):

- `// COMPILER: eegcc` routes the file through the wrapper; `// CFLAGS:` defaults to
  `-O2`. Both are read from the leading comment block only.
- `// EEGCC_AS: 2.96` assembles that one file with the 2.96 toolchain's gas.
  *tool behaviour*: assembler versions differ in delay-slot filling. The 2.96 gas moves
  a neighbouring instruction (an interrupt-enable, a load) into a call's or a return's
  empty delay slot; the 2.9 gas never fills call slots, and the matched corpus relies
  on that, so it is per-file opt-in. Evidence: a sweep that re-measured every ee-gcc
  near-miss with this line and no other change byte-matched three functions and
  improved seven (one 92.19 -> 98.75). Symptom: the target has an instruction in a call
  or return delay slot, your object has it before the branch and an empty slot.
- ee-gcc objects carry ordinary ELF relocations; the relocation injection that
  CodeWarrior objects need is skipped for them.
- **Relocation order**: GNU as and the ee-gcc gas emit the same upper-half relocations
  in a different order, so an object with identical code and an identical relocation
  set can score 99.98%. The build reorders the target's relocation table to the
  compiled order when, and only when, both sets are equal.
- **Soft-float runtime calls**: native `double` arithmetic compiles to calls to the
  runtime **by libcall name** (add, subtract, multiply, divide, compare, and the
  integer conversions). The symbol map knows those functions by address. The build maps
  name -> address for the link, and respells the target's calls by the same names for
  any ee-gcc unit that uses `double` and does not call the helper by its address-name.
  Evidence: newlib's `dtoa` linked from C with no source change once this existed.
- **Local constants**: a library file's `static const float` table becomes `.rodata` of
  the object, which must be pinned at the original address to link from C (see
  `knowledge/decomp/pipeline.md`). Where the original clearly folded the constants,
  spell them as `#define` literals so the object carries code only.
- **Jump tables**: the per-function table for the target object works the same way as
  for CodeWarrior (`tools/match/gen_jtbl_rodata.py`).

## 5. Idioms

Numbers are the source project's labels, kept so its notes stay searchable.

### 5.1 Delay slots and branch-likely

| # | Rule | Evidence |
|---|---|---|
| 1 | A **forward** (non-loop) likely branch is emitted when the branch-*target* path's first instruction is a cheap speculatable op: in practice a load of a global through a base register that is **already live**. Read which instruction sits in the target's annulled slot, then make it the first statement of that path (usually: hoist the next global-flag test to right after the guard). A path that starts by re-forming an address is **not** speculatable. | one function with exactly this shape at 100%; retest of 7 parked functions: all improved, one to 100% |
| | Loop back-edges get a likely branch reliably (one per loop). | 29 matched functions contained one before anyone looked |
| 31 | Reading a struct field into a local **before** a dependent global store lets the delay-slot pass fill the following plain branch with that store, instead of emitting an annulled likely branch. | one function |
| | The order of an `if`/`else` test decides which way the likely branch is inverted; an early `return` instead of a ternary produces the likely form a header had called impossible. | two functions |
| | `volatile` is double-edged: it pins store order (RPC state words, channel-register clears stay in source order), and it **blocks** the final delay-slot fill. Do not mark hardware-register accesses volatile unless the diff demands it (cost on one function: the last 2%). | several |
| | A missing instruction in a call/return slot is usually the assembler, not the source: try `// EEGCC_AS: 2.96` (section 4). | 3 matched, 7 improved |
| | Do not write explicit no-op statements in busy-wait loops: the assembler pads short loops itself, and the extra statements change register allocation. | RPC family |

### 5.2 Registers, temporaries, frames

| # | Rule | Evidence |
|---|---|---|
| 29 | **Pointer-local for a global's address.** `D = f(1);` forms the store's upper half *after* the call in a caller-saved register. `int *p = &D; *p = f(1);` forces it *before* the call into a callee-saved register. Globals whose upper half the target forms at the very top of the function need their own dedicated pointer locals declared at entry. | one function 38.6% -> 100% with idioms 29-31 together; overturned a "no lever" note |
| 30 | **One temporary per call result.** A single reused `int t` for several call results becomes one long-lived pseudo that cannot coalesce with the return register, so spurious 64-bit copies into argument registers appear. Use `t1..tN`. | +17% on the same function |
| | An **unreferenced local array** can be load-bearing: its stack slot is kept, which is what produces the larger frame and keeps every save offset in place. | one function whose residual was the frame size |
| | Declaring a parameter `long` (64-bit) recolours every temporary; an `int` parameter widened only at its shift matched. A `long` / `unsigned long` parameter forces a 32->64 extension at call sites. | bit-reader functions |
| | An int-returning callee declared `void` (or the reverse) swaps the two return registers in the caller. A callee declared with a parameter its definition does not have fakes a "register-colouring wall". Diff every extern against the callee's definition. | at least four functions |
| | Table access as `T[i].f` at each use, not through a cached element pointer; a record pointer stepped with `+=`; a slot index re-read at each use. | several |
| | Hoist `&tbl[i * stride]` above the bounds check when the target computes the address unconditionally. | first SDK pass |

### 5.3 Control flow and calls

| Rule | Evidence |
|---|---|
| **Tail calls.** A `void` call statement in tail position (no `return`) becomes a sibling jump; `return f(...)` of a value-returning callee keeps the call and the frame. So the lever works both ways: target has a jump -> end the path with the bare call; target has a call -> give the callee a return type and `return` it. | trampolines that "could never match" matched; `vfprintf`'s formatter returns `int`, so its tail call is a call |
| `int ret = -1; if (...) ret = 0; return ret;` reproduces a merged two-exit shape. | first SDK pass |
| Identical tails written separately are cross-jumped into one by the compiler; write them out (not a shared `goto`) when the target has one merged tail reached from several places. | five register-dump tails -> one |
| An extra, empty `case` label can make the compiler build the original's decision tree. | one RPC callback |
| A short-circuit `&&` result, a ternary absolute value, one nested expression instead of temporaries: the expression *shape* matters more than with CodeWarrior; try the most "written by a library author" form first. | several |
| Signed compare with `-1` uses a small immediate; unsigned compare with `0xFFFFFFFF` materializes the constant. Pick the type that matches. | first SDK pass |
| Varargs without `<stdarg.h>`: the pointer to the first anonymous argument is `__builtin_next_arg(last) - (8 - __builtin_args_info(2)) * 8` (the EABI register-save area). A fixed offset is right only for one count of named arguments. | printf family |
| Strict aliasing is on: the *types* of two accesses decide whether a load may move above a store. Typing a field as an enum, a buffer as `unsigned char *`, a length as unsigned changed store/load order to the target's. Clearing a word "as a pointer" stopped it aliasing an int store. | demux and RPC functions |

### 5.4 Stock library code: reconstruct, do not decompile

Large parts of the region are unmodified newlib, libgcc2 and fp-bit. Identify the
routine and write the **canonical upstream implementation in its own shape**; that is
usually an exact match and far faster than decoding. What "its own shape" meant:

- fdlibm / newlib libm: the float-bits access as a `do { union ... } while (0)` block
  (the compiler aligns the label after it, which shows as a lone no-op after an
  unconditional branch); `ix &= 0x7fffffff;` as its own statement; the library's
  if / else-if chains and switch order, even its misleading indentation; constants as
  `#define` literals. One kernel function went 66.98% -> 100% on shape alone.
- newlib stdio: the real `FILE` structure, the reentrancy record as the init argument,
  the `CHECK_INIT`-style `do { } while (0)` block; `short` flag fields; functions that
  return `long` (64-bit here).
- newlib malloc (dlmalloc 2.6 era): its mixed 32/64-bit and signed types.
- libgcc2: static helpers inline into their callers (the 64-bit divide-and-modulo
  helper into the signed divide). fp-bit: the bit-field union and its
  no-denormals dead branch.
- SDK device libraries: hardware registers as the SDK's own bit-field structs and
  setter-macro expressions.
- Vector-unit helper libraries: C functions whose bodies are inline vector-coprocessor
  asm, with a float scalar reaching the coprocessor through a register variable and
  128-bit row copies as a 128-bit integer type. (Whether inline asm is acceptable in
  matched sources is a project decision; the source project approved it for this class
  only.)

Version cues matter: a function that will not take the newlib shape may come from a
different newlib release or a different compiler (section 2).

## 6. Walls: recorded, then overturned

Every row was written down as a wall at some point. Read it as the history of one
mistake made many times: a mechanism with preconditions was recorded as a capability
denial. The general catalogue is `knowledge/compilers/walls_and_overturned_walls.md`.

| Recorded as | What it really was | How it fell |
|---|---|---|
| "this build never emits branch-likely" | it does, from the delay-slot pass, on the right shapes | 29 already-matched functions contained one; nobody had grepped the corpus |
| "forward branch-likely: uncrackable, park in 2 tries, 10%+ of SDK stubs" | idiom 1 | one matched counterexample; the failed experiment had led its path with an address re-formation |
| "reorg deadlock: the qualifier needed to force the annul forbids the slot fill" (three twins, described at the level of the pass's internals) | the assembler version | all three byte-matched under `// EEGCC_AS: 2.96` with no other change |
| "o32 versus eabi argument passing" | register naming in the diff tool | cc1 has no o32; 211 matched units were EABI |
| "sibling / tail-call wall" | the tail-call rule in 5.3 | value-returning vs void call in tail position |
| "frame-size stride wall" | at least once a dead local array | one function; whether the functions first filed under this wall share the cause is **unverified** |
| "list-scheduler adjacent-op swap: deterministic, 4 variants + full permuter proved it" | aliasing and statement shape | two of the three named exemplars later matched from source |
| "upper-half caching in a callee-saved register: no lever" | idiom 29 | |
| "pure register colouring, permuter-proven" | at least once a **wrong body** (a bogus address stored on the inverted condition) | found by reading the target again |
| "busy-wait loop with a relocation as its counter" | splat invented a symbol from two unrelated immediates | fixed in target normalization (`knowledge/decomp/splat.md`) |
| "float constants never match" | `-G0` missing at the assembler | section 3 |

Still standing when the project stopped (each needs a decision or a tool, not more
source attempts):

- Interrupt-masking and cache-sync functions: no C form.
- newlib's EE string functions: 128-bit multimedia code that was inline-asm macros in
  the original; two of them built by another ee-gcc release.
- libgcc's 64-bit multiply: matches only with the library's own inline-asm
  multiply macro.
- Hand-written assembly (the entry point, a few vector helpers).
- A handful of one-register-swap residuals (best 99.5%).

## 7. The permuter does not help here

*Measured*: the decomp-permuter with an ee-gcc compile wrapper ran on the five cleanest
register-colouring near-misses and none reached score 0 (best scores 265 to 580). This
compiler's allocation is stable under the source perturbations the permuter makes. Use
a short bounded run at most; spend the time on prototypes, body correctness, idioms 29
and 30, and the assembler option instead. Details: [permuter.md](permuter.md).

## 8. Yield and reporting

- First pass (plain `-O2`, clean leaves, syscall-shaped wrappers, list operations):
  about 131 functions; 196 by the end of that session.
- While the walls above were believed, the lane's sustainable yield was put at 15-20%.
  After they fell the region kept yielding in every later wave; the residue is section
  6's "still standing" list (a final per-region count was not recorded: **unverified**).
- Field convention: vendor SDK code is often carved out of the headline matched-C
  percentage (report link identity and game-code percentage separately). The source
  project adopted that, then matched the SDK anyway because readable SDK C was useful
  to the port. Decide once and label both numbers.

## Sources

- `docs/fanout/EEGCC_GUIDE.md`, `docs/fanout/MATCHING_GUIDE.md` (queue batches and lane
  notes mentioning ee-gcc, newlib, fdlibm), `docs/PS2_DECOMP_PLAYBOOK.md` sections 0, 3, 4
- `docs/PROGRESS.md` (the s82 ee-gcc entry, "The eegcc forward-branch-likely wall was
  wrong"), `docs/HANDOFF_HISTORY.md` (what stayed blocked)
- `tools/eegcc/ee-compile.sh`, `tools/eegcc/ee-compile-29.sh`, `tools/decomp/build.py`
  (compiler routing, `EEGCC_AS`, soft-float names)
- `tools/match/eegcc_wave.js`, `tools/match/combined_wave.js`, `tools/match/multicc_wave.js`
- project memory: `eegcc-sdk-compiler.md`, `eegcc-branch-likely-wall.md`
