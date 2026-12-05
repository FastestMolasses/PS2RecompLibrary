<!-- Origin: <decomp>/docs/PS2_DECOMP_PLAYBOOK.md @ edcd99d9
     Copied whole: it was written to be portable.
     References to "this repo" / fanout/MATCHING_IDIOMS.md / fanout/MATCHING_GUIDE.md mean the Extermination
     decomp; the generalized successors live in knowledge/compilers/ and knowledge/decomp/ of this library. -->

> **Corrections since this was written** (the text below is the project's own; several
> points were overturned or refined later, which is itself the lesson of section 0).
> The project's end-of-project doc audit (2026-12-05) corrected four of them **in place**,
> each marked "corrected 2026-12-05" where it stands, and this copy carries those edits:
> the three-twin ee-gcc "reorg deadlock" (matched 2026-10-27 with the other assembler
> version and unchanged C), tail-call trampolines (they match), VU0 macro code (more than
> 50 functions match with inline VU0 statements), and the message-like `sub_*` names (the
> project's own string pass, not splat). Its toolchain line now says the image is arm64
> with the x86 tools under qemu user mode. Still to read with the library's version:
> - Section 4 calls the pinned default "the" compiler. By the end most files built with a
>   later point release selected per file, and the exact shipped release was never
>   obtained ([../compilers/mwccps2_versions.md](../compilers/mwccps2_versions.md)).
> - The toolchain image is built for the host architecture with x86 tools under qemu
>   user mode, not an x86_64 image ([../compilers/toolchain_setup.md](../compilers/toolchain_setup.md)).

# PS2 Matching-Decomp Playbook (portable)

Hard-won, **project-agnostic** lessons from the Extermination (SCUS-97112) matching
decompilation. Written to be lifted wholesale into the next PS2 decomp. Nothing here is
specific to one game except where an example is labelled as such.

Companion docs in this repo (Extermination-specific): `PROGRESS.md` (state),
`FINDINGS.md` (file formats), `fanout/MATCHING_IDIOMS.md` (the full compiler-idiom
catalogue, restored from history; `fanout/MATCHING_GUIDE.md` holds the later wave and lane
levers), `NEARMISS.md` (the near-miss registry).

---

## 0. The single most important lesson

> **One failed source shape is not a proof of impossibility.**

We twice recorded a codegen behaviour as a "confirmed uncrackable wall", told every agent
to stop trying, and were **wrong both times**. Each time the real story was "the compiler
needs a specific precondition, and the one experiment we ran didn't supply it."

- *mwcc branch-likely* (`beql`/`bnel`): declared impossible from C. Actually emitted
  whenever the delay slot can be filled with a speculatable pure-ALU op from the taken path.
  73 already-matched functions contained it — the evidence was sitting in our own tree.
- *ee-gcc forward branch-likely* (`bgezl` on a non-loop conditional): declared a
  "build-version reorg wall", estimated at "10%+ of all SDK stubs", fast-park mandated.
  Actually emitted when the branch-target path's first instruction is a cheap speculatable
  load. Retesting the 7 functions named as walled: all 7 improved, one went straight to 100%.

**Process rules that follow:**
1. Before recording a wall, **grep your own matched corpus** for the instruction/pattern you
   are about to call impossible. If a matched function contains it, it is possible.
2. Write walls as *mechanisms with preconditions* ("annul requires a speculatable op in the
   slot; a `lui` rematerialization is not speculatable"), never as *capability denials*
   ("the compiler cannot emit annulled branches").
3. Re-test parked classes periodically. Park lists rot; they are the cheapest place to find
   free matches.
4. A wall description that cannot explain *why the original compiler did it* is not finished.

---

## 1. Trust nothing about your metric until you have audited it

Matching decomps live on one number. Ours was quietly wrong in three separate ways.

### 1a. objdiff ignores extra trailing instructions
objdiff scores the *expected* symbol's instructions. A compiled function that is **oversized**
can therefore read **100%** while emitting garbage past the end — which shifts every
subsequent function and breaks the link.
**Fix:** gate every "match" on `objdiff == 100.0` **AND** compiled `.text` size == expected
`.text` size. Read the size straight out of the ELF section header; do not trust the tool.

### 1b. Renames leave phantom units behind
When you rename symbols and re-run splat, it emits `real_name.s` — but the old
`func_ADDR.s` **stays on disk** (the asm dir is normally git-ignored, so nothing cleans it).
Any `src/func_ADDR.c` next to it still looks like a valid unit. We accumulated **47** of
these; **9 pairs were compiled on both sides**, so the same function was counted twice.
**Fix:** after any rename pass, reconcile `src/*.c` against the symbol table and delete
orphans. Watch for the case where the *phantom* holds the better work (real decompiled C)
and the canonical name is still a stub — migrate, don't delete. Verify each migration keeps
its 100% before removing the original.

### 1c. Percentages vs counts measure different things
`matched_code%` is byte-weighted; `matched/total functions` is a count. They will not agree
and dividing one into the other is meaningless. Report both, label both.

---

## 2. splat invents symbols that do not exist

This is the highest-yield bug class we found, and it is **generic to splat**, not to one
game. splat symbolizes `lui`/`addiu` pairs into `%hi`/`%lo` references. When it guesses
wrong, the assembled *target* object carries a **relocation** where the real code has a
**plain immediate**. No C source can ever reproduce a relocation that isn't real, so the
function is permanently unmatchable for a reason that has nothing to do with the compiler.

> **Frequency check:** in one session we found **four** independent tooling artifacts —
> assembler syntax, two invented-symbol variants, and a dropped flag — *every one of which
> was presenting as a compiler wall*. If a function resists and the residual looks like a
> relocation, an addressing form, or an entire category of constant, suspect your pipeline
> before you suspect the compiler.

Three variants we hit:

| Variant | What splat did | Tell |
|---|---|---|
| **Bogus address** | Paired a delay loop's counter init `rX = 0x10 << 16` with the loop-*body* `rX -= 1` (a decrement executed 0x100000 times, past a branch label) because the values combine to `0xFFFFF` | The "symbol" is **below the load address** — it cannot be real |
| **Offset constant** | Rendered a small `base + 0x10` add as `%lo(D_20000010)` | The "symbol" is an offset in the uncached mirror (`0x20000000 |` addr), not a global |
| **Split data label** | Minted `D_00279448` for what the compiler addresses as `D_00279440 + 8` | Both are legitimate addresses — see the caution below |

**How to detect:** list every symbol referenced via `%hi`/`%lo` in your disassembly and
sanity-check each against the memory map. Anything below the load address, inside a
hardware/mirror region, or suspiciously equal to `<round number> - 1` is a fabrication.

**How to fix (without re-running splat):** normalize at assemble time. Substituting the
literal immediate produces **byte-identical output** — only the spurious relocation
disappears. `%hi(0xFFFFF)` is `0x10`, `%lo(0xFFFFF)` is `-1`, and so on. Anchor every
substitution narrowly; addresses and labels routinely contain the same character sequences.

**Caution — know when to stop.** The third variant is *not* clearly a bug: both addresses
are legitimate, so whether `0x279448` is a separate object or a struct field is a genuine
reverse-engineering question. We deliberately left it unfixed. **Rewriting a symbolization
you cannot justify is gaming the metric, not decompiling.** The test: can you state, from
evidence, why the original compiler saw it your way?

**Yield, reported honestly:** the bogus-address fix removed a real false-mismatch class but
promoted **no** function to 100% by itself (three near-misses moved <0.2%). The
offset-constant fix promoted exactly one function 99.72 → 100.0. Fix these because they
make the target *correct*, not because they are a match faucet.

---

## 2a-bis. splat also FAILS to symbolize — the hoisted %hi

The sibling of "splat invents symbols": sometimes it declines to emit one it should.

splat pairs a `%hi`/`%lo` couple by PROXIMITY. When the compiler **hoists** the `%hi` far
from its `%lo` — out of a loop, above a branch, into a callee-saved register at function
entry — splat gives up and writes the raw immediate (`(0x280000 >> 16)` as the upper-half operand) instead of
`%hi(SYMBOL)`. Your expected object then holds a bare constant where your compiled object
correctly holds an `R_MIPS_HI16` relocation.

**Both forms assemble to the identical word.** The linked binary is unaffected. Only
objdiff's relocation comparison differs — so the function sits at 99.9x% forever on one
instruction, and every source-level attempt to "fix" it fails, because there is nothing
wrong with the source.

What makes this genuinely deceptive: the *other* `%hi` references to the same symbol, the
ones near their `%lo`, ARE symbolized correctly. So the diff shows one lonely relocation
mismatch surrounded by correct ones, which reads exactly like a register-allocation or
scheduling artifact.

**Fix it in the expected object, never in the source.** Rewriting the C to emit a bare
literal would de-relocate *every* reference to that symbol — fixing the one site splat got
wrong and breaking the ones it got right. §2a's rule again: build the expected object the way
the original object was built.

Detection worth copying (`_symbolize_hoisted_hi` in `tools/decomp/build.py`): rewrite a bare
upper-half immediate load of IMM to `%hi(SYM)` only when a LATER instruction uses `%lo(SYM)` **through the same
register** and `%hi(SYM) == IMM` (remembering the sign-extension carry: `hi = (addr >> 16) +
(1 if addr & 0x8000 else 0)`). Note `%lo` appears in two shapes — as the immediate of an add
(`rd = rs + %lo(SYM)`) and as the offset of a load/store (`%lo(SYM)` from base `rs`) — and a detector that handles only the load form finds nothing.

**Two process lessons, both learned the hard way here:**

1. **Validate the detector against a known-positive case BEFORE generalizing.** Mine returned
   zero twice on the very function it was written for. First it missed splat's `(0xNNNNNN >>
   16)` shift form; then it anchored the mnemonic at line start, forgetting that splat
   prefixes every line with a `/* vram encoding */` comment. A detector that silently finds
   nothing looks exactly like a clean codebase.
2. **Do not size the class by the raw pattern count.** There were 20,019 bare `lui`s in this
   corpus — most legitimately load hardware bases or constants. The precise signature matched
   **11 sites across 10 functions**. Reporting the big number would have been a lie dressed
   as a finding.

**Yield, honestly:** of the 10 affected functions only ONE reached 100.0. The other nine had
real residuals that the artifact was merely stacked on top of. The fix's value is not the
single match — it is that those nine now measure *actual* divergence instead of a phantom,
so the next attempt on them is not chasing a ghost.

---

## 2b. A 100% object can still produce the wrong binary

This is the most dangerous failure mode in the whole pipeline, because **every metric
says you are fine.** objdiff reports 100%, your function count goes up, and the linked
binary is wrong at an address hundreds of kilobytes away from the function you touched.

The cause: a compiled object that carries **initialized data of its own**. A `switch`
compiles to a jump table in the object's `.rodata`. A `static const` array or a string
literal does the same. In the original binary that data lives at a fixed address inside
the data region. In your object it is anonymous `.rodata` that the linker places wherever
the section flows — so the function's `lui`/`addiu` pair encodes a completely different
base address.

**Why objdiff cannot see it.** If you build the expected object by appending the
function's own jump table to its `.s` (which you must, or the table is an undefined
external and every jr-table function shows a permanent bogus residual), then *both* sides
carry a local copy of the table and compare equal. The reference is correct relative to
each object. The divergence exists **only after linking**, where the real `.s` instead
references the address-pinned `jtbl_XXXXXXXX` symbol defined by the data-region object.
Per-object comparison is structurally incapable of catching this.

**The rule:** a compiled object may supply `.text` and nothing else. If
`.rodata`/`.data`/`.sdata` is non-empty, link that function from its address-pinned `.s`.
This costs nothing — the match metric is computed from objects, not from the link — and it
is byte-exact by construction. Assert it in the fill/link step rather than maintaining a
list of known offenders; a hand-maintained list cannot cover a unit that only just became
compilable, which is exactly when this bites.

Two symptoms that should send you straight here:

- The first differing byte is the **low byte of an `addiu` immediate** following a `lui`.
  That pair is an address being materialized, so the byte difference is telling you a
  symbol resolved somewhere unexpected — not that an instruction was mis-encoded.
- The first difference is in a function you **did not touch**. Sequential linkers place
  objects cumulatively, so one object of the wrong size shifts everything after it. Resolve
  the *symbol* in the linked output (`objdump -t`) before you start reading the function:
  if the symbol is at its correct address, the object referencing it is the problem, not
  the object defining it.

**Related: pin every object's `.text` to its original slot size.** Compute
`next_vram - this_vram` and resize each object's `.text` to exactly that, padding as well as
truncating. Assemblers round `.text` up to an alignment boundary, and originals often carry
larger inter-function gaps than that rounding produces. Without the resize, sizes drift and
the whole layout slides.

---

## 3. Build fragility that hides for weeks

**`as` deletes its output file on error.** Combine that with a build step that
re-assembles *every* unit unconditionally (no `[ -f x.o ] ||` guard) and you get a silent,
delayed catastrophe: any file that fails to assemble loses its expected object on the next
full build, and the match gate then skips with a vague "expected stale" message.

Ours was masked for weeks because the incremental commands (`objdiff`, `verify_all`) never
re-assemble — stale-but-valid objects survived from an old build, so everything looked
green. It only surfaced when a full build ran.

**Rules:**
- Run a **clean** build periodically, not just incremental ones. Green incremental runs
  prove very little.
- Treat "gate skipped" as a **failure**, never as a pass. A skip is an untested claim.
  (In this repo since 2026-12-05: `tools/verify_all.py --strict` does exactly that. It is
  opt-in, the default behaviour is unchanged: every stage that would be skipped fails, and
  the match stage first requires both the expected and the compiled object of every unit.
  Use it for any run quoted as "the gate passed". `tools/decomp/link.py` now also fails a
  link whose loadable part is shorter than the original's, or longer with extra bytes that
  are not zero; the usual zero padding at the end still passes.)
- Check expected-object coverage explicitly (`count(units) == count(expected/*.o)`).

### Flags must reach *every* stage of the pipeline

Our ee-gcc wrapper passed `-G0` to `cc1` but **not to `as`**. cc1 emits
the single-precision load-immediate pseudo-instruction (`li.s`) for float constants; without `-G0` the assembler expands that
through a **gp-relative `.lit4` pool** (`lwc1`) instead of building the value with
upper and lower immediates in `$at` and then moving it to the FPU — which is what the original does. Every ee-gcc function
containing a float constant was therefore unmatchable for a reason that had nothing to do
with the compiler or the source. One word fixed it; a math routine went 83% → 100%.

**Generalize this:** a multi-stage pipeline (preprocess → compile → assemble → link) can
drop a flag at any stage, and the symptom shows up as a *codegen* difference. When a whole
category of functions (all float users, all small-data users, …) resists, audit the flags
each stage actually receives before blaming the compiler.

**How to validate a build-wide flag change safely:** rebuild every already-matched object
both ways and compare hashes. Ours: 255 units, 0 differences — so the flag could only affect
the unmatched ones. Do this *before* trusting the change, not after.

### 2a. Build each expected object the way the ORIGINAL object was built

The most expensive mistake we made was assembling each expected object from its function's
disassembly **alone**. Real objects contain more than `.text`.

A `switch` jump table is `.rodata` of the **same** object as its function. Because the linker
gathers every object's `.text` into one output region and every object's `.rodata` into
another, the tables end up far away in address space — which we misread as "the original put
all jump tables in one external unit". Assembling the function without its table left the
table symbol undefined-external in our target, so the dispatch relocation could never match
the local table the compiler necessarily emits. We recorded that as a **proven unmatchable
class** and parked ~140 functions behind it for two sessions.

**How to detect the same error anywhere:** check whether per-object auxiliary data (jump
tables, string literals, float constant pools, vtables) is being split away from its function
in your expected objects. The giveaway is a residual that is *only* a relocation-target-name
difference on an otherwise byte-identical instruction.

**Cheap, decisive test that the data belongs to the function's object:** sort every
function→data reference by function address and count order inversions in the data addresses.
Ours: **0 inversions across 159 pairs.** Per-object data preserves link order in both
sections; genuinely shared/external data does not.

**Result of fixing it:** 21 of 23 already-decoded dispatchers improved and 10 jumped straight
to 100.0 — from a class documented as impossible.

### Symbolization is a global decision — a local win can be a net loss

A tempting variant of §2a: if the disassembler renders an address as a bare literal, symbolize it
so the target carries a relocation. We had a specific, well-evidenced reason to want this —
measured over 564 byte-matched objects, the compiler speculates a *literal* `lui` from a branch
target into an empty delay slot (45 times on `beq`, 83 on `bne`) but never a *relocated* one (all
54 nop-preserving cases carry a `%hi`). Symbolizing therefore removes a whole class of false
residuals, and it did: the target function went 99.24% → **100.0**.

**It was still a net loss and we reverted it.** Seven already-matched functions referenced the same
addresses *as literals in their C*, so giving the target a relocation their objects didn't have
broke all seven (matched_code 98.65% → 97.54%). One gained, seven lost.

**The lesson:** symbolizing an address changes every target object that mentions it, while the
matching C files still spell it the old way. Before doing it, enumerate every file referencing the
address and budget for updating all of them together — including any hand-written assembly, where
the literal lives in the asm text and is riskiest to touch. A change that is correct for one
function and wrong for the tree is not an improvement.

**And restore green before exploring further.** We left the tree regressed while investigating,
which is the wrong order: revert to the verified state first, then pursue the lead as its own
scoped change with its own verification.

### Stale objects lie to you — check provenance before believing a number

Intermediate object directories accumulate objects from *different sources*. In a project
that links unmatched functions by assembling the disassembly, `build/obj/<f>.o` may hold an
object **assembled from the .s** rather than **compiled from the C** — and it survives when
you later promote that function to a real compiled unit.

We hit exactly this: a function measured 99.94% immediately after being promoted and
reported as 100.0. The expected object was correct; the *compiled* object was a leftover
assembled one. Recompiling gave a true 100.0 — the claim was right, but only verifiable
after checking provenance.

**Rules:** a promotion must invalidate the old object. When a percentage surprises you in
either direction, confirm *which tool produced each object* before believing or dismissing
it. And periodically delete the whole object tree and rebuild — a from-scratch build is the
only result that proves the pipeline, and it costs one coffee.

### Keep ONE definition of "the expected object" — divergent measurements hide matches

A mature project grows several places that build the target object: the main build, the
integrator that commits results, and whatever the agents/workers do themselves. **They drift,
and the drift silently under-reports matches.**

We fixed the expected-object construction in the build, and the very next batch still scored
~99.9 instead of 100 — because the *integrator* had its own copy of the assemble command,
reading the raw disassembly and skipping every fixup. It filed six genuine byte-matches as
near-misses.

**Rules:**
- Exactly one function builds the normalized target. Every other path calls it. Never
  hand-copy an assemble command into a second tool.
- Drop `[ -f out.o ] || build` guards on target objects. A stale object from before a fixup
  is exactly the failure you are trying to prevent.
- **When two independent measurements of the same thing disagree, the disagreement is the
  finding.** Do not average them, do not take the pessimistic one, and do not assume the
  worker is wrong because it is "just an agent". Chase it — ours was worth six matches, and
  the same disagreement had already exposed a stale-object bug earlier the same day.

### Assembler *version* changes delay-slot behaviour

Different `as` builds differ in whether they will move a preceding instruction into an
unfilled delay slot. If your residual is consistently "target has X in the delay slot, we
emit X then an unfilled slot", try another assembler from the same era before concluding the
compiler is at fault. Validate the same way as any pipeline change: rebuild every
already-matched object with both and compare hashes.

### PS2 assembler syntax gotchas
splat emits VU0 macro-mode operands that binutils rejects:
- accumulator: emitted `ACC`, binutils wants **`$ACC`**
- divide register: emitted `Q`, binutils wants **`$Q`**

Broadcast operands (`$vf8x`) *are* accepted. Normalize the special registers at assemble
time, anchored to the `v<op>` mnemonic — plenty of unrelated labels contain the letters
`ACC` (`.L0015ACC0`, `0xC26ACCCD`, `func_001CACC0`).

---

## 4. Compiler identification comes first

Read `.comment` in the boot ELF before choosing a toolchain. Two families dominate PS2:

**Metrowerks CodeWarrior (`mwccps2`)** — a 32-bit Windows program, run under `wibo` on Linux.
(Corrected 2026-12-05: this said "on x86_64 Linux". In this project the Linux image is
arm64, and the x86 tools run inside it under qemu user mode: qemu-i386, then wibo, then the
compiler; see fanout/MATCHING_REFERENCE.md section 2. A native x86_64 Linux host works too.)
**ee-gcc** (Sony SDK builds) — commonly 2.9-991111-01.

A single game usually contains **both**: game code from the licensee's compiler, and SDK /
libc / libgcc objects from Sony's. Tell-tales for the ee-gcc regions:
64-bit (`sd`/`ld`) saves of the return address, register copies done as a 64-bit add of zero,
unfilled call delay slots, and frame pointers kept in s8.

**Route per-file, not per-project.** We carry a `// COMPILER:` directive in each source
file. Several functions sat parked for a long time only because they were being attacked
with the wrong compiler — a batch of libgcc routines (`__divdi3`, `__udivdi3`, `__mulsf3`)
matched immediately once routed to ee-gcc.

**Recognize stock library code.** Large parts of the SDK region are unmodified newlib /
libgcc2.c / fp-bit.c. Reconstructing the canonical upstream implementation is usually an
exact match, not an approximation — far faster than decompiling instruction by instruction.

**Compiler *point releases* matter.** A later mwcc build (2.3.3 vs 2.3-991202) byte-matched
an entire family of functions the pinned build could not, differing only in one delay-slot
fill decision. Keep multiple point releases available and record which one each file needs.
But never switch the *project-wide* default to chase a few functions — it regresses
everything already matched.

---

## 5. The `// NEARMISS` mechanism (recommended, portable)

The biggest process win of the project.

**Problem:** a strict matching decomp only commits C that compiles byte-identical. Everything
else stays an opaque `INCLUDE_ASM` stub — byte-correct via the linker, but **useless as
ground truth** for a future native port, for documentation, or for the next agent.

**Mechanism:** commit body-correct near-miss C anyway, marked so byte-identity is untouched.
(Marker rule, 2026-12-05: authors put the marker on line 1 with nothing above it. The four
tools that test it, build, fill, the provenance audit and the overlay compile, all read the
first non-empty line since that date; before, they disagreed.)
A file whose **first line** is `// NEARMISS <name> (...)` is treated exactly like a stub by
the build: not compiled, not an objdiff unit, excluded from `matched_code`. The linker fills
the function from the already-byte-matched disassembly, so **the ELF stays byte-identical**.

**Discipline that makes it trustworthy:**
- The header must state the **re-measured** percentage (never the agent's claim — inflated
  numbers are common), the compiler, and the precise divergence mechanism.
- Enforce a floor (we use 50%); below it, revert to the stub. Faithful-but-imperfect is
  valuable; a decode you can't vouch for is worse than nothing.
- Keep a single registry file, one row per function.
- Promotion path: reproduce byte-exact output, drop the marker, it becomes a normal unit.

**Why it matters:** it converts "unmatchable" from a dead end into documentation, and it
captures the *reason* each function resists — which is exactly what lets a later session
notice that a whole class of "walls" was misdiagnosed.

**Known-unmatchable classes worth harvesting this way:**
- ~~**Jump-table dispatchers.**~~ **We wrote this entry, believed it for two sessions, and it
  was wrong — see §2a. Jump-table dispatchers ARE matchable.** Left here deliberately as a
  worked example of how a confident wall entry gets written from a false premise.
- **VU0/COP2 and MMI 128-bit SIMD** — often has no faithful C form at all. (Qualified
  2026-12-05: VU0 macro code does byte-match when the project allows the original's VU0
  instructions as inline asm statements, one per statement, inside otherwise ordinary C; here
  more than 50 functions match that way since the user approved it on 2026-10-28. MMI
  arithmetic and privileged instructions stay without a C form.)
- ~~**Tail-call trampolines** (a plain jump instead of `jal`) — gcc 2.9 has no
  `-fno-optimize-sibling-calls`; the C is trivially correct but can never match.~~
  **Overturned (corrected 2026-12-05): they match.** Under ee-gcc 2.9 a `void` call
  statement in tail position (no `return`) becomes a sibling jump, while `return f(...)` of a
  value-returning callee keeps the call and the frame. So: the target has a jump, end the
  path with the bare call; the target has a call, give the callee a return type and return
  it (fanout/MATCHING_GUIDE.md, wave of 2026-10-27, eleventh batch:
  sub_The_size_of_work_area_is_too_sma). mwcc emits the sibling-call shape too (PROGRESS.md
  idiom #19, "Tail calls ARE matchable").

---

## 6. Codegen idioms worth knowing on any PS2 project

Full catalogue in `fanout/MATCHING_IDIOMS.md` (later levers: `fanout/MATCHING_GUIDE.md`). The transferable ones:

**Delay-slot / branch-likely (both compilers).** A likely branch appears when the delay slot
can be filled with a *speculatable* op from the taken path. Determine which op the target put
in the slot, then reshape the C so that op is the first statement of that path.
- *mwcc:* a pure-ALU op (`li`/`addiu`/`sll`). For switch state machines: switch on a **local**
  copy of the state byte, ascending case labels, and write the advance using that local
  (`st + 1`), not a re-read.
- *ee-gcc:* a cheap **load** of a global through an **already-live** base register. A `lui`
  rematerialization is *not* speculatable — this exact distinction is what produced a bogus
  "wall" for us.

**Float compound assignment picks operand order (mwcc).** `x = x + y` loads the LHS first
(into `$f2`, which is the float add's first source); `x += y` loads the RHS first (into `$f1`,
the add's second source) and the add takes the LHS/accumulator in `$f0` as its first source —
the CodeWarrior shape.
Nine sites converted took one function from 99.87 to 100.0.

**Scratchpad memory behaves as `volatile`.** PS2 scratchpad (`0x70000000`) accesses in the
original are never reordered or CSE'd across each other. When a residual is scratchpad
access *order*, declare them `volatile`.

**`volatile` is double-edged.** It can be *required* (to force an annul, or to reproduce a
dead-then-live double load) and simultaneously *fatal* (a volatile MEM can never be moved
into a delay slot, because the conflict check rejects it unconditionally). We hit a genuine
deadlock where the qualifier needed for one behaviour forbade the other. When you see this,
you have found a real wall — describe it at that level of precision.
(Overturned, corrected 2026-12-05: the deadlock described here, three twin ee-gcc functions
func_00112AD0 / func_00112B90 / func_00112C58, was not a wall. All three byte-matched on
2026-10-27 with the C unchanged, by assembling the file with the other assembler version
(`// EEGCC_AS: 2.96`; fanout/MATCHING_GUIDE.md "2.96-gas sweep"). The missing delay-slot
instruction was the assembler's doing, not the compiler's. Precision of description did not
make it real: check the assembler version before the compiler pass.)

**Switch lowering direction.** mwcc lowers `switch` to a **descending** compare chain. If the
target tests ascending, write `if`/`else if`, not a `switch`.

**Inverse-CSE.** If the target recomputes a subexpression while your build hoists it into a
callee-saved register (tell: the frame grows), inline the expression at every use site
*including inside the guarding condition* so it gets recomputed per path.

**128-bit moves are not hand-written SIMD.** Quadword loads/stores (and moves from the VU0
registers) alone come from ordinary mwcc code: 128-bit stack spills and struct copies in
plain C. Only *arithmetic* MMI (packed add/extend/max and similar) marks hand-written vector
work, and a function with one to three such ops in hundreds of instructions is usually
ordinary C worth attempting. Related triage trap: `sub_*` names that look like messages
(e.g. an MPEG "macroblock type" string) come from this project's own string pass
(`tools/decomp/name_functions.py` names a function `sub_<slug>` after a string it references;
corrected 2026-12-05, this said they were splat labels);
they identify Sony library code (sceMpeg, libpad, libkernel) in the low-memory region, so
they route to the ee-gcc lane, not mwcc. (From the s86 stub inventory, deleted 2026-09-27;
the current stub list is fanout/MATCHING_REFERENCE.md §9(d).)

---

## 6a. Translation-unit boundaries are a real lever (and a real trade-off)

One-function-per-file is convenient but **not how the original was built**. When the original
compiler could see two functions in the same TU, it optimizes across them — most visibly by
keeping a value in a **caller-saved** register across a call it knows is local, where a
standalone file must spill to a callee-saved register and grow the frame.

**Tell:** your version has an extra `sN` save and a larger frame than the target, and the
residual concentrates around call sites.

**How to confirm cheaply:** paste `static` copies of the neighbouring functions into a scratch
file and re-measure. We took a dispatcher from 88.2% → 99.6% this way, which *proved* four
contiguous functions were one original TU.

**The trade-off:** actually merging them means one file emitting several symbols. If your
build is one-unit-per-function, a merged file may stop being scored — and can *remove*
functions that already matched. Treat TU discovery as information first; only restructure if
your build system can score multi-symbol units. Record the discovered boundary either way, as
it explains a whole neighbourhood of near-misses.

**What this project does (2026-10-20).** mwcc 2.3.3 applies the register knowledge only to a
`static` callee defined earlier in the same file, and it emits every function in its own `.text`
section. So a caller keeps its one-function unit: it `#include`s the callee's own source behind a
`static` prototype and names it in a `// TU_STATIC:` line, and `tools/decomp/tu_static.py` removes
the static copy from the compiled object after checking it equals the original callee. The call
then links to the callee's own unit. See MATCHING_IDIOMS "Decomp lane round 7".
Caller and callee then share one set of declarations, so conflicting prototypes or globals
must be reconciled first; such a conflict often marks a wrong call in the caller (an argument
the original never sets, round 8). The callee must also compile to its original bytes under the
caller's flags (the same small-data threshold).

## 7. Orchestration notes (parallel agents)

- **One wave at a time.** The container daemon can wedge under concurrent `container run`
  storms. Batch all compiles for a wave into a single container invocation per image; never
  call it in a tight loop.
- **Agents inflate their scores.** Always re-measure server-side before committing. Our
  integrator recomputes every percentage and ignores the agent's number entirely.
- **Agents drop out.** When a slot dies (API error, rate limit), its functions are silently
  missing from the results. Diff the input list against the returned list and **requeue the
  gap** — do not record them as attempted, or they become permanently parked without ever
  having been tried.
- **Resumable runs pay for themselves.** Rate limits and 5xx errors are routine on long runs;
  make completed agents replay from cache so a retry costs nothing.
- **Give agents the escape hatch.** Ours are explicitly told to report a *structural* problem
  (e.g. "objdiff caps below 100 because the symbol has two entry points") rather than grinding
  against it. One agent diagnosing a splat symbol-table issue was worth more than the match
  it failed to get.

---

## 8. Legal hygiene (non-negotiable)

- The repo contains **only original code, tooling, and build scripts**.
- Everything disc-derived — ISO, boot ELF, disassembly, extracted assets — is generated
  **locally by each user from their own legal copy**, and is git-ignored. Never commit it,
  never paste it into an external service.
- Keep `.gitignore` ahead of the artifacts: `iso/`, `*.iso`, boot ELF patterns
  (`SLUS_*`/`SLES_*`/`SCUS_*`/`*.elf`), the asm output dir, extracted assets, scratch dumps.
- Sanity-check every commit for disc-derived content before it lands. Generated `src/*.c`
  written by you is fine; raw disassembly is not.
- The supported workflow is always "the user supplies their own disc." Do not help
  circumvent copy protection.

---

## 9. Suggested order of attack for a new project

1. **Characterize the boot ELF** — serial, SHA1, size; pin them and never silently change.
2. **Check for DWARF** (`readelf -S`, `--debug-dump=info`). Symbols present is a completely
   different (far easier) project than fully blind matching.
3. **Read `.comment`** to identify the compiler; expect a second compiler for the SDK region.
4. **Stand up the pipeline before the grind:** splat → assemble expected → compile → objdiff,
   and get *one trivial leaf function* to 100%. Prove the oracle end-to-end first.
5. **Audit the pipeline** with the checks in §1 and §3 — size guard, orphan reconciliation,
   clean-build check, expected-object coverage — *before* trusting any progress number.
6. **Sweep for invented symbols** (§2) early; every one is a permanently unmatchable function
   that will otherwise be misfiled as a compiler wall.
7. Then grind, harvesting near-misses (§5) as you go, and re-test parked classes periodically.
