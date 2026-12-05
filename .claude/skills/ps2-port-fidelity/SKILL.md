---
name: ps2-port-fidelity
description: Translate original PlayStation 2 game code into a native port and prove it matches: original-instruction oracle tests, capture comparisons, fail-stop bindings, the EE float model, exact GS, and how to debug a divergence. Use when writing or reviewing native port/recomp code for a PS2 game, when a port run drifts from the original (a row, a pixel, a sound differs), when someone claims a behaviour is "original" or "verified", or when deciding what counts as done. Not for byte matching the decomp.
---

# Translating to the native port, with proof

Library root: `~/Developer/PS2RecompLibrary` (or `$PS2LIB`). Paths are relative to it.

## The contract

- The original code is the oracle. Reproduce what the code does; do not reproduce
  hardware timing by default. Never invent behaviour, constants, UI or content.
- Read the original function (the decomp's C, and the disassembly locally for
  near-miss functions) before writing or trusting anything. A comment saying VERIFIED is
  a claim, not evidence.
- A translation counts as original only when an original-instruction oracle or an
  original capture exercises it. Details: `knowledge/recomp/fidelity_method.md`.
- Missing workers fault. Unfinished modules stay unwired. No stand-ins that succeed.

## Writing a translation

Patterns (state views over the original's bytes, bindings, address modelling, naming by
original address): `knowledge/recomp/translation_patterns.md`. Overall structure:
`knowledge/recomp/architecture.md`. Floats must follow the EE rules, not IEEE:
`knowledge/ps2/ee_float_model.md` and `runtime/eefloat/`. Rendering goes through the
exact GS path: `knowledge/ps2/gs_exact.md`, `runtime/gs/`.

## Proving it

1. Write a reference test: the Python EE interpreter runs the original function over
   captured original RAM and every written field and worker call is compared with the
   native module (`knowledge/recomp/original_instruction_oracle.md`, `tools/oracle/`).
2. Keep the default run short and headless; the exhaustive sweep sits behind a switch
   (`knowledge/recomp/tests_and_sweeps.md`).
3. Wire it, then compare the port against a recording frame by frame
   (`knowledge/emulator/determinism_and_replay.md`). Before a capture is cited as what
   "the original does", check what the observation can prove and under which emulator
   configuration it was taken (`knowledge/emulator/exactness.md`).
4. Update the census and the fidelity list only with evidence
   (`knowledge/recomp/census_and_completion.md`).

## When the port drifts from the original

Work in this order; each step is cheaper than the next:
1. Is the comparison aid itself mislabelling frames (start step, shift, replay tables)?
2. Is an *input* missing? Tabulate every word the original reads at that tick
   (scratchpad, globals, pad block, random order, loader answers) with a per-tick
   emulator table (`knowledge/emulator/capture_recipes.md`).
3. Is state carried from earlier in the game (run the chain from New Game)?
4. Only then suspect the translation or an exporter.
