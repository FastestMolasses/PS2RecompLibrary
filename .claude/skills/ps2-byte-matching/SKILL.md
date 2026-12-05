---
name: ps2-byte-matching
description: Byte-match a PlayStation 2 function against the original with objdiff (Metrowerks mwccps2 or ee-gcc; the method also applies to other PS2 compilers): the loop, residual triage, the idiom catalogue, and the guards that stop false matches. Use when decompiling or matching a function in a PS2 matching decomp, when a function is stuck below 100%, when deciding whether to permute, park as NEARMISS or blame the compiler, or when briefing a matching agent. Not for port (native) code.
---

# Byte-matching a PS2 function

Library root: `~/Developer/PS2RecompLibrary` (or `$PS2LIB`). Paths below are relative
to it.

## Before the first attempt

- Know which compiler built the function: `knowledge/compilers/identify_compiler.md`.
  The catalogues cover CodeWarrior for PS2 2.3 to 3.0 and ee-gcc 2.9; for another
  compiler the loop below holds and the levers are leads
  (`knowledge/lessons/when_the_game_differs.md` section 1).
  SDK / libc / libgcc code in the low-memory region is usually ee-gcc and often stock
  newlib/libgcc source; game code is the licensee's compiler. Route per file.
- Make sure the measurement is honest: the expected object is built by the project's
  one normalized builder, and a match means objdiff 100% **and** equal `.text` size
  **and** the linked ELF stays byte-identical (`knowledge/decomp/metrics_and_gates.md`).

## The loop

1. Decode: m2c first pass, then clean (`knowledge/compilers/m2c.md`); jump-table
   dispatchers through the jump-table prep step.
2. Compile and diff. Read the residual, classify it, and look the class up in
   `knowledge/compilers/matching_triage.md`. That table sends you to the lever.
3. Apply levers from the catalogue (`knowledge/compilers/mwccps2_idioms.md`,
   `eegcc.md`), cheapest first. Try idioms before the permuter; the permuter's score
   misleads on delay-slot residuals (`knowledge/compilers/permuter.md`).
4. If a second compiler point release is available, try it per file
   (`knowledge/compilers/mwccps2_versions.md`). Never change the project default.
5. Stuck: suspect the pipeline before the compiler. A residual that is only a
   relocation, an address form or a whole category of constant is usually a splat or
   flag artifact (`knowledge/decomp/splat_and_symbols.md`,
   `knowledge/decomp/playbook.md`).
6. Still stuck: commit the body-correct C as a NEARMISS with the re-measured percentage
   and the precise divergence mechanism (`knowledge/decomp/nearmiss_mechanism.md`).

## Before you write "wall"

Read `knowledge/compilers/walls_and_overturned_walls.md`. Grep the project's matched
corpus for the instruction pattern you are about to call impossible. Write the wall as a
mechanism with preconditions. Report a structural problem (two entry points, a symbol
splat invented, a shared TU) instead of grinding against it.

## Integrating

Matches go through the integrator, which re-measures everything and ignores the
reported score, then the provenance audit and the full gate
(`knowledge/decomp/matching_waves.md`). Stub and NEARMISS markers must be line 1 of the
file; gate every source change, even comment-only ones.
