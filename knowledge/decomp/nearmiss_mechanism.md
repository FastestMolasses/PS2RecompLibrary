# Stub markers: `// INCLUDE_ASM`, `// NEARMISS`, and the asm-body caveat

Use this when you set up the source tree of a new decomp, when a function is
body-correct but not byte-identical, when you promote or demote a unit, or when
someone proposes committing assembly bodies to get a function "matched".

Related: [pipeline.md](pipeline.md) (how the build treats the markers),
[metrics_and_gates.md](metrics_and_gates.md) (the promotion gate),
[matching_waves.md](matching_waves.md) (the integrator that writes near-miss files),
`../agents/legal_and_safety_rules.md`, [playbook.md](playbook.md) section 5.

## 1. Three kinds of source file

| First non-empty line | Compiled? | objdiff unit? | Links from | Counts as |
|---|---|---|---|---|
| (ordinary C) | yes | yes | the compiled object, if every guard passes; else the original assembly | matched only at 100% **and** linked from C |
| `// INCLUDE_ASM <name> (vram, size)` | no | no | the user's local disassembly | undecompiled placeholder |
| `// NEARMISS <name> (...)` | no (matching tools may compile it to measure) | no | the user's local disassembly | readable, not byte-identical |

All three keep the image byte-identical. The markers exist so that **every function is
a committed, claimable file** without committing any disassembly: the stub holds only
a name, an address and a size; the bytes come from the `.s` each user generates from
their own disc. `gen_asm_stubs.py` creates the `INCLUDE_ASM` stubs for every function
slot that has a real function label and no source yet.

*Project convention; evidence: `is_asm_stub()` in build.py, the same first-line test in
`fill_unmatched.py` and `audit_link_provenance.py`.*

## 2. The first-line rule (markers are syntax, not comments)

**Nothing may precede the marker.** The build decides by the first non-empty line
only. A "comment-only" commit put a note above `// INCLUDE_ASM` in eight data stubs;
the build compiled them as C, the link shifted, and the boot-ELF stage failed on
misplaced pinned tables.

- Notes go below the marker.
- Run the gate for **any** change under `src/`, comments included.
- Tools that classify sources must use the same first-non-empty-line test. Four
  copies of that test exist in the pipeline (build, fill twice, the provenance audit,
  the overlay compile) and they must agree; the overlay copy read the literal first
  line until the source's audit of 2026-12-05 found the difference. The authoring
  rule stays "marker on line 1". (A new project should keep one function and import
  it.)
- Other directives (`// COMPILER:`, `// CFLAGS:`, `// TU_STATIC:`, `// SPAD:`) may sit
  anywhere in the leading comment block, and parsers must scan the whole block: one
  that stopped at the first non-directive comment silently dropped the flags of every
  NEARMISS file (628), because those open with the NEARMISS banner.

## 3. `// NEARMISS`: readable C that is not byte-identical

**Problem.** A strict matching decomp commits only C that compiles byte-identical;
everything else stays an opaque stub. That is useless as ground truth for a port, for
documentation and for the next attempt.

**Mechanism.** Commit the body-correct C anyway, marked. The build treats it exactly
like a stub: not compiled, not a unit, outside `matched_code`; the slot links from the
original assembly, and a stale compiled object for it is **never** used. The image
stays byte-identical by construction.

**Discipline that makes it trustworthy:**

| Rule | Why |
|---|---|
| The header states the **re-measured** objdiff %, the compiler build and flags, and the divergence | agents' reported percentages were wrong repeatedly; the integrator measures itself and ignores the claim |
| The percentage is reproducible from the file's own `// COMPILER:` / `// CFLAGS:` | flags are part of the measurement |
| A floor (50% here): below it the file reverts to the `INCLUDE_ASM` stub | a decode nobody can vouch for is worse than none |
| One registry file, one row per function (name, address, size, %, compiler, residual) | lets a later pass see whole residual *classes* |
| The divergence is written as a **working diagnosis**, never as proof | see below |
| The header describes the divergence in words | no instruction text in committed files (section 6) |
| The integrator restores the exact previous source bytes on any failure and verifies its own post-condition | a silent revert failure left non-compiling C on disk, invisible because near-misses are never compiled |
| Measure against a **fresh** expected object | the build only rebuilds targets of compiled units; after a symbol relabel, rebuilding all near-miss targets moved 48 scores by up to 0.5 points |

**Promotion path.** Make it byte-exact, delete the marker, pass the full promotion
gate ([metrics_and_gates.md](metrics_and_gates.md) section 2): canonical 100%, fits
the slot, image identical with the unit linked from C, provenance audit agrees.
Deleting the marker is a unit-set change: regenerate the unit list.

**Demotion path.** A compiled unit that turns out not to match becomes a NEARMISS
file (marker on line 1, header with the measured %), and its compiled object must
disappear from the unit list and from any report (`test_objdiff_config.py` covers
exactly this).

## 4. What the registry taught: residual headers are hypotheses

The registry's value was not the list; it was that recorded "walls" could be re-read
as a class and overturned. Recurring causes behind headers that blamed the compiler:

| Header said | Real cause, found later |
|---|---|
| register colouring / delay-slot fill near a call | a **wrong prototype or argument** (a constant argument the callee never reads, the wrong parameter slot, a void result used) |
| colouring / branch-likely around calls to a nearby lower function | the callee was a `static` function of the **same translation unit** ([tu_boundaries.md](tu_boundaries.md)) |
| FP scheduling, a delay slot "no source change fixes" | scratchpad accesses spelled as literals where the original used relocated externs |
| "FP register wall" | a **byte-matched twin** existed; written like the twin it matched |
| 99.9x% on one relocation | an expected-object artifact ([splat_and_symbols.md](splat_and_symbols.md)) |
| dead constants, inverted test | the body was simply **wrong** (logic errors survived because nothing compiled the file) |

Rules that follow:
- Before recording a wall: check prototypes per call (argument registers by class),
  look for a matched twin, check the same-TU callee, check the target's relocations.
- A near-miss body is *unverified logic* until an oracle or a match says otherwise;
  port work that reads near-miss C must treat it as a lead.
- Re-test parked classes periodically; the registry is the cheapest place to find
  free matches.

## 5. Unmarked non-matching C (the class to prevent)

Ordinary C without a marker that is not 100% still keeps the image identical when a
force list or a guard routes its slot to the original assembly. Nothing then compiles
*against* it in the link, and nobody looks. Extermination found 52 such files; most
bodies were wrong. Prevent the class:
- every C file is either a compiled unit at 100% linked from C, or carries a marker;
- the derived status table reports the exceptions (`c_asm_fallback`, `c_partial`);
- force lists stay near empty ([linker_and_layout.md](linker_and_layout.md) section 5).

## 6. Assembly bodies in `src/`: the caveat

Extermination also has several hundred `src/` files whose "C" is a compiler `asm`
function body: the original instructions, written as mnemonics or raw words, so that
the file compiles to the exact bytes and counts as a matched unit (bulk generators
such as `tools/overlay/gen_asm_void.py` produced many). A later no-disassembly guard
found that this committed tens of thousands of original instruction lines to a public
repository; the owner chose to leave them for the time being. **Do not repeat this in
a new project.**

Why it was done: (a) functions with no faithful C form (VU0 macro code, 128-bit MMI,
interrupt enable/disable sequences, tail-call trampolines); (b) to raise the unit
count early.

What to do instead:
- **Leave such functions as `INCLUDE_ASM` stubs.** They link byte-identically from
  each user's local disassembly; nothing original is committed. The honest metric
  already distinguishes them ("undecompiled / not expressible in C").
- If you want them as objdiff units or need an object that goes through the compiler,
  **generate the asm-bodied file locally** at build time into a git-ignored folder
  from the user's own disassembly, the way stubs are filled.
- Put the *readable* version (C that expresses what the VU0 or SIMD code computes)
  in a `// NEARMISS` file or a companion folder that the build never compiles
  (Extermination used `src/readable/<name>.c` beside asm-bodied units, because turning
  those units into NEARMISS files would have dropped them from the matched count).
- Near-miss headers and comments describe a divergence in words ("the +0xF byte test
  keeps its value in the third argument register where the original uses the first"),
  never as instruction lines. Run a no-disassembly check before every commit
  (`tools/agents/check_no_disassembly.py`).
- Inline `asm` *statements* inside otherwise ordinary C (an optimization barrier, a
  single coprocessor operation C cannot express) are a decision for the project owner;
  Extermination allowed VU0 macro statements in VU0-class functions only. Record the
  decision in the project's rules before the first such file.

A counting consequence: asm-bodied units inflate "matched" (they are byte-exact by
construction and say nothing about recovered logic). Report them as their own class
(`word` in the derived status table).

## 7. Checklist for a new project

1. `gen_asm_stubs.py` after the first splat run: one stub per function slot.
2. One shared `is_stub(path)` used by build, fill, audit and integrators.
3. A registry file and an integrator that re-measures, enforces the floor, restores on
   failure ([matching_waves.md](matching_waves.md)).
4. The gate runs on every `src/` change.
5. A written rule on asm bodies and inline asm statements, and the no-disassembly
   check in the pre-commit routine.

## Sources

- `tools/decomp/build.py` (`is_asm_stub`, `file_cflags`), `fill_unmatched.py`,
  `gen_asm_stubs.py`, `audit_link_provenance.py`, `reconcile_functions_csv.py`,
  `test_objdiff_config.py`; `tools/overlay/compile_overlay_src.py`,
  `gen_asm_void.py` (Extermination decomp @ 61be81f3)
- `docs/NEARMISS.md` (mechanism sections), `docs/PS2_DECOMP_PLAYBOOK.md` (5),
  `docs/fanout/MATCHING_REFERENCE.md` (4, 5, 11, 13)
- project memory: include-asm-first-line, asm-bodies-decision, nearmiss-readable-c,
  functions-csv-unreliable, vu0-inline-asm-approved
