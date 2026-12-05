# VU0 macro mode, MMI and other code with no C form (mwccps2)

Use this when a function contains COP2 / VU0 macro instructions, 128-bit MMI
instructions, interrupt masking or other privileged instructions, and you must decide
whether it is ordinary compiled C, C with inline asm statements, or hand-written assembly
that stays assembly. Also when a classifier claims "SIMD" or "hand-written" and you want
to check the claim.

Claim kinds are marked: *PS2 fact*, *compiler behaviour (mwcc 2.3.3 unless noted)*,
*tool behaviour*, *project convention* (rules decided by the Extermination project owner;
adopt or change them for your project, but decide them explicitly).

## 1. First: is it really vector or hand-written code?

| Seen in the function | What it usually is | Claim |
|---|---|---|
| The EE byte-add of a register with zero | mwcc's **register move** and zeroing idiom (argument set-up, saves across calls, `return 0`) | *compiler behaviour*; about 1,150 functions of one game contain it. A classifier that read it as SIMD invented a "structural ceiling": stripping moves first cut "genuine SIMD" from 30 functions to 1 |
| 128-bit loads / stores only | Ordinary C: 128-bit spills of saved registers and the return address, struct copies, quadword clears | *compiler behaviour* |
| 128-bit load/store with offsets on a pointer, in sequence | A block copy written in C (per-quadword or aggregate) | idioms A5, M21 |
| One to three MMI *arithmetic* ops in hundreds of instructions | Often still ordinary C worth attempting | *project experience* |
| MMI arithmetic throughout (packed add / extend / max, parallel logic) | Hand-written or library vector code (image loops, the SDK's MMI string routines) | no C form |
| COP2 loads/stores, VU0 macro arithmetic, control-register moves, micro-subroutine calls | VU0 macro code: either inline asm inside C (game code, SDK vector helpers) or a hand-written routine | §2, §4 |
| Interrupt disable/enable, `sync`, cache ops, coprocessor-0 moves, syscalls | Kernel/SDK glue | stays assembly (§4) |
| A trapping add-immediate with a small constant | **Not** proof of hand-written code: mwcc emits it for switch-index normalisation. The disassembler's "handwritten" tag is a label, not evidence | *compiler behaviour* |
| Return address kept in a non-standard register, a second entry label mid-function, VU0 ops in branch delay slots, branches on a caller's register | Hand-written | no C form |

Pre-filter candidate lists by searching the disassembly for COP2 operations; route those
functions to this document instead of an ordinary matching wave.

## 2. VU0 macro code inside compiled functions: one instruction per asm statement

*Project convention (owner decision), with compiler behaviour noted.*

Before the decision, C that imitated the VU0 work with scalar float arithmetic scored
30..60% and stayed a documented near-miss. With the decision, more than 50 functions
byte-matched: a count of the source tree on 2026-12-05 gives 51 byte-matched files
that carry VU0 asm statements (25 game functions and 26 ee-gcc SDK vector helpers),
and 15 more that are near-misses on register colouring, not on the VU0 code. (An
earlier figure here, "30 + about 30", was a wave-time estimate.)

Rules adopted:

1. Only the VU0 macro-mode instructions the original contains may be asm statements:
   COP2 loads and stores, the 128-bit moves to and from VU0 registers, control-register
   moves, the VU0 macro arithmetic ops, micro-subroutine calls. **Every other
   instruction stays C.**
2. **One instruction per statement**, GCC-style, operands bound with `%N`:
```c
asm __volatile__("<vu0 op> <vu regs / %0 / displacement(%1)>" : "=r"(out) : "r"(ptr));
```
   The project's no-disassembly check rejects three or more instructions in one
   statement (*tool behaviour of that project's guard*).
3. No raw instruction words, no asm for non-VU0 instructions, no general no-op padding.
   Comments describe the vector work in prose.
4. Extension (second decision): where the original moves a float into a general
   register and pads with a no-op immediately before the VU0 transfer that consumes it,
   that move may be its own asm statement:
```c
asm("<move-from-fpu> $<gpr>, %0" : : "f"(x));   /* then the one-instruction VU0 transfer */
```
5. SDK vector helpers (libvu0-style) follow the SDK's own shape: C functions whose
   bodies are inline VU0 asm; those are ee-gcc code ([eegcc.md](eegcc.md)).
6. Not approved in that project, each needing its own decision: integer no-op padding
   between VU0 statements (two functions need it after clip-flag reads), one
   multi-instruction asm statement (a 14-instruction projection block), interrupt
   masking / `sync`, MMI, the 64x64 multiply helper's assembler macro.

### Compiler behaviour around asm statements (mwcc 2.3.3)

- Constraint letters that work: `"r"` inputs, `"=r"` outputs, `"f"` for a float input
  to the move-from-FPU instruction. Operand counts seen: up to three inputs.
- The `"f"` form is accepted, the compiler **inserts the hazard no-op itself** (an
  explicit asm no-op doubles it), and it turns the move into a direct integer load of
  the float's memory when the float is still in memory, which is exactly what the
  original does. Pass the float as a `float` parameter or local. Do not pun it through
  an int or a stack union: 2.3.3 silently drops other float asm operands, and the union
  form grows the frame and moves registers.
- asm strings may not contain a newline; `;` separates instructions.
- A `"=r"` output warns about an uninitialised variable; harmless.
- With split statements, **the order in which pointer locals are assigned decides
  their registers**, and each pointer's register depends on where its last use is: the
  source pointer, used first, takes the first register.
- Three scratch pointers in the original's register order: list all three as inputs on
  the **last** VU0 statement, in the order of the original's registers (lowest first),
  even though that statement uses only one of them. Listing them on the first statement
  or adding an empty asm statement does nothing. Still one instruction per statement.
- Inline VU0 helper functions: **parameter order is evaluation order**. Copy each
  parameter to a local in the order in which the target builds the helper's inputs
  (destination address, constant, source address, scale word, matrix pointer); a float
  constant placed last was materialised inside the VU0 block.
- With asm statements in a loop the compiler stops strength-reducing that loop (this
  fixed one grid loop).
- A per-node inline helper that must expand a nested helper needed
  `#pragma inline_depth(8)`; per-point work fits a `static inline` helper.
- VU0 register contents persist across statements and calls you do not make: the
  original keeps a matrix in VU0 registers across several vertices and reuses a row
  loaded earlier. Write exactly the loads the original has.
- Clip flags and other control-register values come out through a `"=r"` output into an
  int; sine / cosine values pass through scratchpad words.
- 128-bit row copies stay C (128-bit typed locals); under ee-gcc they can be register
  variables.

### Typical residuals after conversion

Right registers are now the problem, not the VU0 code: argument set-up order of the
helper inputs, the float-helper version wall when the function also converts floats to
integers ([mwccps2_versions.md](mwccps2_versions.md)), an OR's operand order in colour
repacking, a no-op at a clamp join that turned out to be a `do { } while (0)` macro
wrapper (idiom C14).

## 3. 128-bit values from plain C

*Compiler behaviour (mwcc 91 and 233).*

- `typedef int u128 __attribute__((mode(TI)));` gives a 128-bit integer type (guard it
  for tools that parse the file with a standard C parser).
- Per-quadword copies interleave load and store; one aggregate assignment batches loads
  then stores (idiom A5). A 16-byte struct copy is not the same code as a u128-cast
  copy (M21): try both.
- A member of 128-bit type or `((u128 *)p)[1] = 0;` folds the offset into the store;
  `*(u128 *)(p + 16) = 0;` adds the offset first (A9).
- Records are cleared with quadword stores when the source clears a 16-byte-aligned
  struct; 128-byte templates copy as one struct assignment.
- 64-bit and 128-bit FIFO / hardware stores in ee-gcc code use mode(TI) / `long` types
  ([eegcc.md](eegcc.md)).

## 4. What stays assembly

*Project convention plus PS2 facts.* These have no C spelling under either compiler; a
scalar C "equivalent" would misstate them. Keep each as an assembly body (or linked
from the disassembly) and, if readable ground truth is wanted, a companion C file that
states the behaviour and is never compiled or linked.

| Class | Examples of where it appears |
|---|---|
| Program start-up (crt0), padding stubs, syscall stubs (load the call number, trap) | boot code |
| Interrupt-masked sections (disable ... enable), `sync`, cache ops, coprocessor-0 wrappers | kernel glue, IPU / DMA save-restore, register setters that end in a `sync` |
| MMI libc: memcpy / memset / memcmp / strlen / strcpy / strcat / strncpy / memchr variants | newlib's EE-specific assembly |
| MMI image / pixel loops | SDK image conversion |
| Hand-written VU0 routines: loops, series evaluation with the return address in an argument register and mid-function entry labels, routines branching on a caller's register | SDK vector library internals, a few game routines |
| The 64x64 multiply helper built from an assembler macro | libgcc |
| VU1 microcode blobs and data tables the disassembler split as "functions" | not code for the EE at all: keep as data |

Scores of companion C against such functions are near 0 by construction; that is not a
matching target.

## 5. CodeWarrior `asm` function bodies

*Compiler behaviour (mwcc 2.3) and project convention.*

- Form: a whole function declared with the `asm` keyword before the return type; the
  body is assembler text. It can also hold raw data words.
- Limits found: no binding of C variables to operands and no register pinning in asm
  *blocks*; float variables are rejected; a load-address pseudo always builds both
  halves in one register, so an address pair split across two registers cannot be
  written that way; raw words cannot carry relocations (the build must inject them into
  the object afterwards); an asm block's opaque indirect jump makes the compiler delete
  "unreachable" C case bodies; a single inline no-op block inside a C loop forced the
  loop compare into the assembler temporary.
- Use: as a byte-exact placeholder for functions with no C form, never as a way to
  "match" compiled code. A project should decide early whether such bodies may be
  committed at all: they reproduce the original's instruction stream (the Extermination
  owner chose to keep the existing ones and forbid new non-VU0 asm).
- When readable C later reaches 100% the asm body is replaced by it; functions whose
  companion C matched "except for a same-file callee" were finished by the same-file
  static mechanism (idiom T1).

## 6. Assembler and tooling gotchas (expected objects)

*Tool behaviour (splat, GNU as, objdiff), measured.*

- The disassembler writes the VU0 accumulator and divide registers bare; GNU as accepts
  only the `$`-prefixed names. The units fail to assemble, and because **the assembler
  deletes its output on error**, a full build silently destroyed 23 expected objects and
  the match gate skipped them. Normalise at assemble time, anchored to VU mnemonics
  (labels and constants contain the same letters). *Cost: weeks of a silently skipped
  gate.*
- Assemble expected objects with the R5900 architecture flag: objdiff picks its
  disassembler from the ELF flags, and without it COP2 loads/stores display as generic
  coprocessor-2 doubleword ops and confuse the per-instruction comparison.
- objdiff names float registers differently on its two sides in some views; decode the
  register fields from the words when a float diff looks odd.
- GNU as and the compiler's assembler order relocation entries differently; identical
  code can score below 100 until the comparison normalises relocation order
  ([../decomp/pipeline.md](../decomp/pipeline.md)).

## Sources

- `docs/fanout/MATCHING_GUIDE.md` ("Tooling batch: open decisions" item 4; queue
  batches 45..48, 51, 52; lanes MATCH-4, MATCH-5, MATCH-8).
- `docs/fanout/MATCHING_REFERENCE.md` §10; `docs/PS2_DECOMP_PLAYBOOK.md` §3 (assembler
  syntax), §6 (128-bit moves).
- `docs/fanout/NEARMISS_CENSUS.md` (hand-written class); `docs/NEARMISS.md` (companions).
- `docs/PROGRESS.md` ("NOT A WALL — paddub register moves"; jump-table study notes on
  asm blocks); `tools/decomp/build.py` (`_ASM_FIXUPS`, `assemble_cmd`);
  `tools/check_no_disassembly.py` (rule on asm statements).
- Statement and constraint forms counted over `src/*.c` at the source commit (no bodies
  copied).
- Project memory: `vu0-inline-asm-approved.md`, `label-is-not-evidence.md`,
  `walls-are-usually-our-bugs.md`.
