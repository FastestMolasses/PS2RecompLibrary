# The original-instruction oracle

Use this when you need ground truth for a native translation without trusting anyone's
reading of the code: a Python EE interpreter executes the ORIGINAL instructions from the
user's own ELF, overlays and captured RAM, and a test compares every written field and
every callee call with the native module. Read it before writing the first translation
of a new port, and before writing or reviewing any `test_*_reference.py`.

Code: [tools/oracle](../../tools/oracle/README.md) (interpreter, project glue, examples),
[tools/eefloat](../../tools/eefloat/README.md) (the float model it computes with),
[tools/testing/reference_mode.py](../../tools/testing/reference_mode.py) (case selection).
Rules it serves: [fidelity_method.md](fidelity_method.md).

## 1. What it is, and why it was the primary evidence

- **Project convention**: every translated function gets a reference test that runs the
  original function as instructions and the native function over the same inputs, and
  compares outputs bit for bit. The source project ended with about 400 such tests.
- **Why an interpreter and not the emulator**: the test needs no emulator, no window and
  no disc at test time (only the ELF and RAM captures already on disk); it is
  deterministic; a quick run takes seconds; inputs can be synthetic (states no
  recording contains); callees can be cut at any boundary; and it can run inside forked
  worker processes.
- **Why not "read the decomp C and compare by eye"**: near-miss C can be wrong, externs
  can be wrong, and readers agree with each other's mistakes. The instructions cannot.
- **What it is not**: an emulator. It models the EE core and the float units, nothing
  else (section 9).

## 2. Architecture

| Piece | Role | Where |
|---|---|---|
| Pinned boot ELF | Source of instructions and tables; refused unless its hash is the pinned one | `oracle_project.read_elf` |
| Captured RAM + scratchpad | The live world at a known moment (emulator dump: 32 MB RAM, 16 KB scratchpad). It already contains the boot image, the resident overlay and every loaded table | `oracle_project.Capture` |
| Interpreter | Executes from an entry until the return sentinel; hooks; closed world; write recording | `ee_core.EE` |
| Float model | Every COP1 and VU0-macro result, on bit patterns | `tools/eefloat` |
| Native side | The translation compiled to a shared library, driven through `ctypes` with a worker table of Python callbacks | `oracle_project.build_shared` |
| Script | Scripted results of the boundary callees, consumed in call order by both sides | the test |
| Comparison | Fields, return values, scratchpad words and the two call logs, bit for bit | the test |

Overlays: when the test runs over a capture, the overlay is already resident in RAM
(assert its identity: the header magic and overlay id at the arena address). Without a
capture, copy the module's loaded image to its runtime address (`ee.load_blob`); note
that a runtime address can differ from the link address by the module header size
(*Extermination*: +0x40).

## 3. Interpreter design (what `ee_core.EE` does)

- **Memory**: RAM below 0x40000000 mirrored on its size; the scratchpad at 0x70000000;
  a private stack region at 0x7F000000 that aliases nothing (harness convention). Any
  other address raises. *(RAM size and scratchpad address/size are PS2 hardware facts.)*
- **Registers**: 32 GPRs as 64-bit values with a second array for the upper halves
  (128-bit loads, stores and the packed-integer ops); HI/LO; 32 FPRs, the FPU
  accumulator and the compare bit; 32 VU0 float registers, the VU accumulator and Q.
  Floats are stored as **raw bit patterns** everywhere.
- **Control flow**: delay slots; branch-likely annuls the slot when not taken; calls
  set the link register before the slot runs. A top-level call returns when the pc
  reaches a sentinel address. A step limit stops a runaway case (a fail, not a hang).
- **Calls into the original**: `call(entry, args, floats)`; `invoke(entry, ints, fbits)`
  with raw bits and all registers restored afterwards; `nested(...)` to call an
  original routine from inside a hook.
- **Hooks**: `ee.hooks[address] = fn(ee)`. When the pc reaches a hooked address, the
  hook runs and execution continues at the link register. A hook reads arguments
  (`ee.arg(n)`, `ee.f[12 + n]`), appends to the log, sets the scripted result
  (`ee.ret_int`, `ee.ret_float`) and applies scripted side effects to memory.
- **Closed world**: with `ee.allowed` set, a call (direct or through a register) to a
  target that is neither hooked nor listed raises. Pure leaves and SDK math are listed
  and run as original code.
- **Float arithmetic**: one function per instruction from the measured model; an op or
  VU form nobody measured raises (`UnmeasuredCop1`, `UnmeasuredCase`).
  See [../ps2/ee_float_model.md](../ps2/ee_float_model.md).
- **Everything unimplemented raises** with the opcode and pc. Add the instruction to
  the core; never guess its result in a test.
- Not modelled: section 9.

## 4. Anatomy of a reference test

A made-up skeleton (addresses and names are invented):

```python
ENTRY, SIZE = 0x00140000, 0x1A0            # the routine under test
SOUND, MOVE, SINE = 0x001F0000, 0x00190000, 0x0011E000
RECORD, RECORD_SIZE = 0x00680000, 0x200    # a synthetic actor record in zeroed RAM
FIELDS = [('state', 0x05, 1), ('speed', 0x38, 4), ('timer', 0x1F0, 2)]
COMPARED = {off + i for _, off, size in FIELDS for i in range(size)}

def run_case(seed):
    rng = random.Random(seed)
    script = Script(rng)                       # scripted results of MOVE, SOUND
    ee = P.new_ee()                            # pinned ELF, measured floats
    ee.allowed = {SINE}                        # runs as original code
    log = []
    ee.hooks[SOUND] = lambda e: (log.append(('sound', e.arg(1), e.f[12])), e.ret_int(script.handle()))
    ee.hooks[MOVE] = lambda e: (log.append(('move', e.vector(e.arg(1)))), e.ret_int(script.move(e)))
    seed_record(ee, rng)                       # every field the routine reads
    written = record_writes(ee, RECORD, RECORD_SIZE)
    ee.call(ENTRY, (RECORD,))
    assert_covered(written, COMPARED, seed)    # no unseen write

    native = Native(script.copy())             # ctypes worker table popping the same script
    actor = native_record(rng_state_of(seed))  # the same inputs as a C struct
    status = LIB.my_routine_tick(byref(actor), byref(native.workers))
    assert status == 0
    assert native.log == log                   # same calls, same order, same argument bits
    for name, off, size in FIELDS:
        assert ee.load(RECORD + off, size) == raw(actor, name), (seed, name)
```

Then `main()`: `check_callee_set`, `reference_mode.parallel_map(run_case, cases)`, the
missing-worker checks, a branch-coverage assert, one `banner`, one PASS line.

The smallest real shapes are in `tools/oracle/examples/` (pure leaf; pointer-taking
routine with a guarded window; routine over captured RAM with hooked boundaries).

## 5. Choosing cases

- **From captures**: run over every recorded beat's RAM (each beat is a different
  world state) and overwrite only the fields under test. Keep every captured-state
  comparison in the quick run.
- **Synthetic**: fixed-seed random records for breadth; a record in RAM that is zero
  in every capture (check that it is) so nothing real is disturbed.
- **Boundaries always**: every case class, every state value, every table index,
  thresholds from both sides, special floats (zeros, denormals, max, infinities, NaN)
  in every lane at least once, every aliasing the callers use (dst = a, dst = b).
- **Exhaustive when small**: all 256 values of a byte under several high-bit patterns.
- **Quick versus full**: the default run keeps every class and boundary plus a
  fixed-seed sample (`reference_mode.select(items, count, seed, axes, keep)` keeps a
  covering set of every value on each axis); the full switch runs everything. Both
  modes compare the same fields; quick only runs fewer inputs.
- **Non-vacuity**: assert that every outcome class was reached (every ring, both
  results of a predicate, hits and misses both nonzero).
- **Never hard-code frame counters** of a capture: derive them from the trace (captures
  get re-recorded).

## 6. Driving the native module

- **Same inputs, two encodings**: the oracle writes fields at original offsets; the
  native side gets a `ctypes.Structure` (or the raw bytes through a byte view). One
  table `(name, offset, size, kind)` drives both, so they cannot drift.
- **Worker table**: the native function takes a struct of function pointers named by
  original address. The test fills it with `CFUNCTYPE` callbacks that append to the
  native log and pop the same script the hooks pop. Constants the binder supplies
  (arguments the original passes literally) are asserted equal to the recorded ones.
- **Bridge**: a few lines of C written to the scratch folder. It `#include`s a
  header-only module to export its inline functions, or a whole `.c` file to reach
  static functions and supply the module's globals; every other callee is linked as a
  trap that aborts if reached.
- **Build flags**: the port's own (`-std=c11 -O2 -Wall -Wextra -Werror
  -ffp-contract=off`). Build once before forking workers.
- **Normalize logs minimally**: the oracle logs raw register words (floats as bits);
  the native log packs floats to bits. Do not round.
- **Live mirror check**: when a translation works on a narrow struct while the live
  game stores the whole original record, test the two mapping functions against the
  same offset table (every field round-trips).
- **Missing-worker check**: run the native function with each worker slot NULL in turn
  and expect a fault at that worker's address.

## 7. Evidence guards (keep all of them in new oracles)

| Guard | What it catches | Tool |
|---|---|---|
| Pinned ELF hash | Running against another build | `read_elf` |
| Overlay identity at the arena | An overlay address executed while another overlay is resident | assert in the capture filter |
| Callee set = hooked + translated | One side running a callee the other replaces | `check_callee_set`, `ee.allowed` |
| Write recording | A field the original writes that the native mirror lacks or the test ignores | `record_writes`, `assert_covered` |
| Both outcomes of every conditional branch | A default run that never takes a path | `ee.outcomes` over the routine's range |
| Executed-word coverage | "Reachable non-branch words exercised N/N" | `ee.cover` |
| Hook-contract check | A hook's register map disagreeing with the callee's real signature (generated wrappers and the oracle read one table) | shared `HOOKS` table |
| Negative control | A contested rule passing vacuously | a variant that must fail |
| Result file with scope | Overclaiming later | `result.json` stating exactly what was compared |

## 8. Whole-world runs

Beyond unit cases, the same interpreter runs whole subsystems over a captured world.

- **Stage on a capture**: load one capture's RAM and scratchpad, seed only the player's
  placement and the pad bytes, hook the entries that reach sound and effects (record,
  return 0), and call the original per-frame stage function repeatedly. *Extermination*:
  the player stage with the collision walkers over the real level ran unmodified at
  about 0.35 s per frame (about 220,000 instructions).
- **Route replay**: start from the snapshot a recorded beat resumed from and feed, per
  frame, what the real frame feeds that stage: the recorded pad input through the
  original pad-unpack routine (with the measured input latency), the camera values the
  stage reads from the previous trace row, and the counters the main loop increments.
  Compare each frame with the recording's trace row. State what does *not* run (camera
  stage, other owners, scripts): the replay is valid only while they do not drive the
  subject.
- **Closed loop**: hook ONE original callback with the native translation, whose
  workers call the ORIGINAL routines through `ee.nested`. Run the original stage and
  the stage-with-translation side by side and compare the whole record every frame,
  or the whole RAM and scratchpad byte for byte.
- **What it found** (examples): a collision surface class that is an *authored* byte of
  the node, not derived from the normal (the port's export had dropped it); rank tables
  that are not a pure prune; a near-miss C body with wrong arguments to a callee.
- **Tolerance only where the reference is imprecise**: a trace printed to 5 decimals
  bounds positions to about 1e-3; state, action and clip ids stay exact. Say the
  measured maximum.

## 9. Limits

- **Not modelled**: the IOP and everything behind it (sound driver, disc, pad, memory
  card), the GS and GIF/VIF/DMA, VU1 micro mode, interrupts and threads, timing, COP0
  state. Code that reaches them is hooked at the function that does. (The source
  project built separate small models for VU1 programs and for the GS:
  [../ps2/vu1_and_packets.md](../ps2/vu1_and_packets.md), [../ps2/gs_exact.md](../ps2/gs_exact.md).)
- **The float model is a model of the emulator**, measured on the ops and VU forms one
  game uses. Unmeasured ops raise.
- **A hook is a boundary, not a proof**: the callee behind it needs its own test.
- **Coverage is what ran**: unit cases cover what you generated; captures cover what
  was recorded. The census tells you what was never recorded ([census_and_completion.md](census_and_completion.md)).
- **It proves the function, not the wiring**: liveness and call order need the live
  comparisons ([tests_and_sweeps.md](tests_and_sweeps.md)).

## 10. Performance

- Quick runs: 2-10 s wall, 4-23 s CPU across five measured suites. About half the self
  time is the float model, half the interpreter loop (profile of one suite: 44 % / 44 %).
- Memory: every interpreter copies the 32 MB image; 8 forked workers on large suites
  summed to 4-6 GB (copy-on-write pages counted per process). 2 to 4 workers lose
  little wall time on a loaded host. `PS2_TEST_JOBS=1` forces serial.
- Reuse one interpreter for pure leaves (reset registers per case). Build the native
  library once, before the fork (forked workers inherit loaded libraries).
- Ideas not done in the source project (**unverified** gains): a C float model behind
  the same functions, a decode cache per (pc, word), `mmap` copy-on-write captures.
  PyPy is not an option with ctypes callbacks.

## 11. Standing it up for a new game

1. Fill `ps2project.toml`: `[target] gp, boot_elf_sha256`, `[paths] boot_elf, build,
   references`, `[tool.oracle]`.
2. Run `tools/oracle/selftest_ee_core.py` (no game data).
3. Capture RAM + scratchpad at a few known points with the emulator
   (`knowledge/emulator/`), into the ignored references folder.
4. Pick a pure leaf with one callee; write its test from
   `examples/example_pure_leaf_reference.py`. Expect the interpreter to fail-stop on
   an instruction it lacks: add it to `ee_core.py` with a self-test case.
5. Before any float-heavy routine: measure the float ops your game uses
   (`tools/eefloat/measure`) and confirm the model on your recordings.
6. Establish the worker-table shape for translations ([translation_patterns.md](translation_patterns.md))
   and write one test with hooks and a script.
7. Add the test to the sweep ([tests_and_sweeps.md](tests_and_sweeps.md)).

## 12. Lessons that cost time

- **One interpreter, in one module, from day one.** *Cost*: the source project grew
  interpreter subclasses in 73 test files; harmonizing their float arithmetic touched
  116 classes in one step and found 67 that disagreed with the measured model.
- **Never compute floats with host formulas in an oracle.** A truncated host double is
  wrong for sums in about a quarter of random pairs; errors appear as one-ULP
  differences that get "fixed" in the translation. *Symptom*: a translation that
  matches its oracle and not the capture.
- **Do not hook SDK math with host libm on both sides.** Both sides agree and both are
  wrong. *Example*: a wave computed with host sine matched 5,022 of 5,184 tiles; with
  the original sine routine executed, every tile was exact.
- **A test must name which recording set it reads**, through one switch, and never
  fall back silently from a missing new recording to an old one.
- **Record, do not simulate, at hooks.** A hook that computes a "reasonable" result
  encodes an unverified claim about the callee into both sides.
- **Follow the listing for near-miss functions**; several near-miss C bodies were
  wrong in ways that looked like valid code.

## Sources

- extermination-port: `tools/test_player_slide_reference.py`, `tools/test_player_fall_reference.py`,
  `tools/test_coll_move_reference.py`, `tools/test_player_recovery_reference.py`,
  `tools/test_sdk_vu0_reference.py`, `tools/test_stick_ring_reference.py`,
  `tools/test_player_spawn_contact_reference.py`, `tools/reference_mode.py`,
  `tools/reference_root.py`, `tools/ee_cop1.py`, `CLAUDE.md` ("Verification", "Tests"),
  `docs/EE_FLOAT_MODEL.md` section 5, `docs/LEVEL_ORACLE_AUDIT.md`, `docs/CENSUS_UNVERIFIED.md`,
  `docs/CENSUS_STANDINS.md`.
- Extermination (decomp): `docs/PIPELINE_PERF.md` (oracle timings, P5, section 4).
- Project memory: `whole-world-ee-harness.md`, `label-is-not-evidence.md`.
