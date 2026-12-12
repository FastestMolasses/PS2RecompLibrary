# tools/oracle: the original-instruction oracle

Use this when you need to prove that a native C translation of an original PS2 function
does what the original does: a Python EE interpreter executes the ORIGINAL instructions
(from the user's own ELF / overlay / captured RAM, read at run time) and the test
compares every written field and every callee call with the native module.
Method and rules: [knowledge/recomp/original_instruction_oracle.md](../../knowledge/recomp/original_instruction_oracle.md).

Nothing in this folder contains game code or data. The examples name Extermination
addresses only.

## Files

| File | Purpose | Status | Inputs | What to adapt |
|---|---|---|---|---|
| `ee_core.py` | The bounded EE (R5900) interpreter: integer core, 128-bit loads/stores, an MMI subset, COP1 and VU0 macro on the measured float model, hooks, closed world, write recording, pc and branch-outcome coverage, callee-set check | generic (untested on a second game) | ELF bytes or a RAM image + scratchpad, `gp` | Add an instruction when a fail-stop names one (see "Extending") |
| `oracle_project.py` | Project glue: pinned-ELF reader (hash check), `Capture` / `captures`, `new_ee`, `build_shared` (native side for ctypes, `-ffp-contract=off -Werror`), scratch folders | needs-config | `ps2project.toml`: `[target] gp, boot_elf_sha256`, `[paths] boot_elf, build, references`, `[tool.oracle]` | Fill the config; nothing else |
| `fetch_trace/sitecustomize.py` | Instruction-fetch tracer: put the folder on PYTHONPATH and set `PS2_FETCH_TRACE` / `PS2_FETCH_TARGETS` (hex address list); every `ee_core.EE` (or any class with `run(self, pc)` binding `load` and `hooks`, or `fetch(self, pc)`) records each target address it fetches, once per process. Answers which original functions a whole reference suite actually executed | needs-config | env variables | Run once here: the self-test with two addresses recorded both. A test that inspects the fetch path itself can fail under it |
| `selftest_ee_core.py` | Self-test of the interpreter on made-up code assembled in the test (no game data, < 1 s) | generic | none | Add a case when you add an instruction |
| `examples/example_pure_leaf_reference.py` | Smallest test: one pure leaf, closed world, exhaustive small domain | reference | Extermination ELF + port | Entry, leaf set, native function |
| `examples/example_sdk_vu0_reference.py` | Pointer-taking routines: guarded window, aliasing cases, quick/full sample, special values in every lane; tests `runtime/eefloat/em_sdk_vu0.h` | reference | Extermination ELF | Addresses of the same leaves in your SDK build |
| `examples/example_captured_ram_reference.py` | A routine over captured RAM with hooked boundaries and a bridge that `#include`s a whole module to reach its statics; a deliberately narrow claim | reference | Extermination captures + port | Entry, hooks, capture glob, bridge |

Looked at in the port's sync to 61ae64aa and not copied (each is tied to Extermination's
addresses, captures or fork harness; the method is in the knowledge docs): `scan_model_kinds.py`
(reads the ELF and overlays for the constants a call site passes), `ee_float_fork_replay.py`
(re-measures recorded float vectors on the emulator fork through the decomp's session driver),
`drive_model_fork_check.py` (scores the port's disc-drive model on the fork's per-read tables),
`pad_pull_capture.py`, `card_missing_capture.py`, `boot_card_capture.py` (original captures of a
pulled pad, a missing memory card and the boot's card check, each driven through the fork),
`find_compare.py` (an original capture against the port playing the same job, aligned on a
control row; `--resync` realigns across area doors), `fine_load_frames.py` and
`finb_chain_rands.py` (guided-chain frame counts and rand() feeds).

Verified while building this library: `selftest_ee_core.py` passes; the pure-leaf and
SDK-VU0 examples were run once against the source project's own ELF from a scratch
project config (1,536 and 1,564 cases, PASS). The captured-RAM example was not run.

## How these fit together

```
ps2project.toml --> oracle_project.read_elf()   refuses a wrong build
                    oracle_project.captures()   RAM + scratchpad of a known moment
                          |
                          v
                    ee_core.EE  --(COP1 / VU0 macro)-->  tools/eefloat/ee_cop1.py, ee_float_model.py
                      hooks[addr] = fn(ee)      recorded, scripted boundaries
                      allowed = {...}           closed world
                      record_writes(...)        every byte the original stores
                          |
                          v
        original result + call log   == ?   native result + call log
                                              ^
                                              |
                    oracle_project.build_shared(sources | bridge)   (ctypes)

case selection, banner, workers: tools/testing/reference_mode.py
```

## Writing a new reference test

1. **Read the original function first** (the decomp C; the splat listing for a
   near-miss). List: its entry, its size, every callee, every global and scratchpad
   word it reads or writes, the registers it takes arguments in.
2. **Decide each callee**: *original* (it runs as instructions: pure leaves, SDK math),
   or *boundary* (hooked: it reaches sound, effects, the renderer, another subsystem
   whose translation has its own test). Assert the split with
   `ee_core.check_callee_set(ee, {entry: size, ...}, hooked_addresses)`; set
   `ee.allowed` for calls through registers.
3. **Hooks record, they never simulate.** A hook logs its arguments (raw register
   words; floats as bits), returns the scripted result, and applies the scripted side
   effect to original memory. The native side gets the same script through its worker
   table and appends to its own log. Compare the two logs entry for entry.
4. **Inputs.** Either a captured RAM image (`P.new_ee(cap.ram, cap.spad)`) with only
   the fields under test overwritten, or a synthetic record in zeroed RAM. Seed the
   scratchpad words the routine reads: a "wrong data" drift is usually a missing input.
5. **Record writes.** `written = record_writes(ee, record_base, record_size)` before the
   call, `assert_covered(written, COMPARED_OFFSETS, case)` after. A field the original
   writes and the test does not compare then fails instead of passing silently.
6. **Compare bits, not values**: integers exactly, floats as binary32 patterns, the
   return register(s), the scratchpad words, the log.
7. **Cases.** Every case class and boundary always; a fixed-seed sample of the bulk in
   quick mode; the whole sweep behind `PS2_TEST_FULL=1` (`reference_mode.select / pick`).
   Independent cases go through `reference_mode.parallel_map` (forked workers; build
   the native library before the fork). Assert non-vacuity: every outcome class was
   reached (`ee.outcomes` for branches, or counts per result).
8. **One banner line** (`reference_mode.banner`) naming the mode and the counts, then
   `PASS` with what was executed. Say exactly what the test does not cover.
9. **Fail-stops are part of the contract**: a missing worker must make the native
   function fault; test that too (run with one worker slot NULL and expect the fault
   at the worker's address).

## Extending the interpreter

- The core raises `AssertionError(('opcode' | 'SPECIAL' | 'MMI' | 'COP1' | 'COP2' | 'REGIMM', ...))`
  for anything it does not implement, and the float model raises `UnmeasuredCase` /
  `UnmeasuredCop1` for an op or VU form nobody measured. Add the instruction in
  `ee_core.py` (not in a per-test subclass: the source project ended with 73 files
  defining interpreter subclasses and had to harmonize 116 classes later), add a
  self-test case, and for float ops measure first (`tools/eefloat/measure`).
- Known gaps: unaligned loads/stores, traps, `mfsa`/`mtsa`, most MMI ops (present:
  `mult1`, `paddub`, `por`, `pnor`, `pand`, `pxor`, `pcpyld`, `pcpyud`), VU0 integer
  registers and `cfc2`/`ctc2`, COP0 state, VU1 micro mode.
- Differences from the source file, on purpose: no `gp` constant (constructor
  argument), the RAM size is a parameter. Two fail-stops were made here first and
  taken back by the source in its commit c0bbc187, so they are no longer differences:
  an `mfsa` placeholder that returned HI was removed, and REGIMM encodings other than
  the eight branches raise instead of being decoded as branches. The source's whole
  quick sweep (407 tests) passed with the change: no test had relied on either path.

## Performance notes (measured in the source project)

- A quick run is seconds: roughly half the time is the float model (`vu_lane` and its
  helpers) and half the interpreter loop; ctypes callbacks rule out PyPy.
- A whole frame of a large routine tree (the player stage over the captured world) ran
  at about 0.35 s per frame, about 220,000 instructions.
- `bytearray(ram)` copies 32 MB per interpreter: reuse one interpreter for pure leaves,
  and reset only the fields you seeded. `PS2_TEST_JOBS` caps the workers; 8 workers
  with a 32 MB image each cost several GB and gained little over 4 on a loaded host.
