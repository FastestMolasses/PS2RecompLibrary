# Translation patterns: turning original functions into native C

Use this when you write, review or bind a native translation of an original PS2
function: how to name it, where its state lives, how its callees are expressed, how a
32-bit game's pointers work on a 64-bit host, and which hidden inputs (scratchpad,
`rand()`, frame order) decide whether it will ever match a recording.

These are **project conventions** of the Extermination port (C11, no third-party
dependencies). Each was adopted after the alternative cost time. Proof method:
[original_instruction_oracle.md](original_instruction_oracle.md); rules:
[fidelity_method.md](fidelity_method.md); overall layering: [architecture.md](architecture.md).

## 1. The shape of one translation

A translation is a plain C function that does what one original function does, in the
original order, over explicit state, with every callee an explicit worker.

A made-up example of the shape (not a game function):

```c
/* 0012ABC0: a timer owner. Reads +0x10 (u16 timer), +0x14 (state); calls
 * 0012AD00 (sound) when the timer runs out. Returns 0, or -1 with *fault set. */
typedef struct {
    void *ctx;
    int (*w_0012AD00)(void *ctx, uint32_t actor, int32_t id, int32_t *handle);
} TimerWorkers;

int game_0012ABC0(TimerRecord *r, const TimerWorkers *w, uint32_t *fault)
{
    if (r->timer == 0) return 0;                 /* 0x12ABD4: nothing to do */
    r->timer = (uint16_t)(r->timer - 1);         /* 16-bit store, as the original */
    if (r->timer != 0) return 0;
    if (!w || !w->w_0012AD00) { *fault = 0x0012AD00u; return -1; }   /* fail-stop */
    int32_t handle = 0;
    if (w->w_0012AD00(w->ctx, r->self, 0x21, &handle) != 0) { *fault = 0x0012AD00u; return -1; }
    r->state = 2;                                /* after the call, as the original */
    return 0;
}
```

Rules visible in it:

- **Named by original address** (`<prefix>_<address>`). Workers are `w_<address>`.
  Readers and census tools find everything by address; a descriptive name is a label,
  and labels were wrong often enough to stop using them as identifiers.
- **Comments cite addresses and describe behaviour** in words or C-like expressions.
  They never reproduce the instruction stream.
- **Explicit state**: no hidden globals. The record, the scratch words and the globals
  the function touches are parameters or members of a context.
- **Explicit callees**: every call the original makes is a worker slot (or a direct
  call to the one translation of that callee). Results come back through out
  parameters; the return value is the status.
- **Status convention**: 0 (or >= 0) ok; -1 a fault. A fault records the original
  address (and a code: NULL worker, worker failed, bad address) and latches: the first
  fault stops later observable accesses.
- **Original order of effects**: stores happen where the original stores, before or
  after each call exactly as the original; aliasing behaves as the original's (dst may
  be a source).
- **Original widths**: a field is the width the original loads and stores it with
  (signed vs unsigned byte loads, 16-bit stores, 64-bit registers in soft-float code).

## 2. State: one storage for original bytes

- **Do**: every original byte a subsystem owns exists exactly once in the port. Two
  workable forms, both used:
  1. a **canonical struct** with native integers named by original address
     (`EM_SCENE_REQ_B8 = 0x08  /* D_008106B8 */`), reached through one accessor, with
     a table saying which original code writes each byte. "Nothing here is a binary
     overlay of PS2 memory."
  2. a **byte view**: the original record's bytes verbatim (an actor record, a progress
     block), with accessors by offset. Needed when save/load copies the whole block or
     when many translations address the same record by offset.
- **Why**: the first port had several modules each keeping "their" copy of a flag;
  they drifted. A unit test now greps that no module but the bindings declares shadow
  storage for these bytes.
- **Unnamed bytes still exist**: when the original clears a whole block, the port
  clears the same span, named or not, so the clear stays exact.
- **Stack frames are state too** when a callee reads the caller's frame: pass the
  original entry stack pointer and model the frame locals the callee reads.
- **Unwritten fields**: some original code writes only the fields a case needs and a
  later reader loads the whole record (stale stack words). Prove that the reader masks
  the stale bits (the oracle varies the stack fill); zero the native record only so C
  never reads an indeterminate value, and say so.

## 3. Pointers: a 32-bit game on a 64-bit host

- **Game addresses stay `uint32_t`.** Fields that hold pointers in the original hold
  the original *address* in the port's canonical bytes; nothing stores a host pointer
  into original state.
- **A resolver maps an address to host bytes**: `uint8_t *bytes(ctx, address, size)`
  returns the host location of `[address, address+size)` or NULL. An unmapped address
  is a fault (`BAD_ADDRESS`), not a crash and not a silent zero.
- **Views**: the binding layer registers which original ranges exist (records, pools,
  tables exported from the user's disc, scratchpad words) and where they live. A
  translation never knows the layout of host memory.
- **Function pointers in data are original addresses.** A callback stored in an actor
  record is dispatched through a binding table keyed by that address (`case
  0x001B5DC0u:`). A callback with no binding row is a fault naming the address: the
  hidden-gap list comes from exactly these sites.
- **The same address can be different functions**: overlay code is loaded at one arena
  address, so every key that involves overlay code includes the resident overlay
  (area) id. Runtime addresses may differ from link addresses by the module header
  (in the example game +0x40): say which one a name uses.
- **Tables stay on the user's disc.** Data the original reads from its ELF is exported
  locally to an ignored asset file with a checked header (magic, version, base address,
  size) and loaded at run time. Constants that are instruction immediates are written
  in the code with the address of the instruction that builds them.

## 4. Workers and bindings

- **Worker tables** make a translation testable (the oracle scripts them) and make gaps
  visible (NULL slot = fault).
- **One binding file per scope** is the only place that knows both the cores and the
  rest of the port: it owns the static state, fills the worker tables, and exports the
  task entry. Per-area binding tables map callbacks to adapters.
- **Bind to the original's action, never to a state test.** *Cost*: a port-side
  request hooked to "controller is in state X" re-fired forever after a scene, held a
  busy flag, and broke input 139 segments later; it went unnoticed for a day because
  per-segment checks start from cards. Hook the worker call the original makes.
- **Unfinished arms fault.** A state-machine arm that is not translated returns a fault
  when reached; the input side may pin a value so it cannot fire every frame, and the
  doc says so.
- **Stand-ins are named and counted** while they exist (interim binding column in the
  binding table, with the package that retires them), and each retirement deletes the
  legacy code.
- **Static check for unfilled slots**: ask the compiler for the AST and list worker
  fields that some code reads and no initializer or store fills
  ([tools/testing/unfilled_slots.py](../../tools/testing/unfilled_slots.py);
  [census_and_completion.md](census_and_completion.md) section 7).

## 5. Migration without breaking the game

- **Split first, rewire second**: move legacy code into stage functions named after
  the original stage they stand in for as *pure moves* (a splitting tool, no edits),
  build, compare, and only then replace stages one binding row at a time.
- Each step: translate standalone (unwired) with its oracle, then bind, then delete the
  legacy path, then extend the live comparison. A step that cannot bind faithfully
  reports BLOCKED and changes nothing live.
- Keep game logic separable from platform code (a future goal there was compiling the
  port's game code back for the console).

## 6. Hidden inputs that decide whether a run matches

### Scratchpad words

- The scratchpad (16 KB at 0x70000000) is used by PS2 games as fast globals and
  inter-function scratch. A function's real inputs include every scratchpad word it
  reads, often written frames earlier by an unrelated routine.
- **Do**: tabulate every word the original reads (a per-tick table from a hidden
  emulator replay), model them as explicit scratch state, compare them in the oracle
  (seed them with random values per case), and give them one owner.
- **Symptom**: "a drift that looks like wrong data is usually a missing input".
  *Example*: a 0.8 % per-step drift on a hang move was one scratchpad word never stored
  to the port's copy, so a different clip played. Clips and exporters were suspected
  first. *Cost*: a lane's worth of misdirected investigation.
- A temporary used by two subsystems (a radar and a sight sharing one scratch block)
  needs an owner on every path that reaches either.

### `rand()` order

- One generator means the *order* of calls decides every value: sway, blink, waits,
  weather, fade lengths.
- **Do**: translate each caller so it draws exactly where the original does; never add,
  drop or reorder a draw; never call the generator from port-only code. Record the
  original per call and compare (caller, state) call for call
  ([tests_and_sweeps.md](tests_and_sweeps.md) section 7).
- **Symptom**: everything matches until the first frame where a caller draws early or
  late; from there all value-driven timers differ.
- Calls made "without their effect" count: a music-select routine that draws a fade
  length must be called (and draw) at the area entry even when the port has no music
  yet.

### Frame order

- Measure the original's per-frame call order (a tracer on every call site of the main
  loop, the task dispatcher and the per-actor walk) in several situations; write it
  down as steps (A..W in the example).
- The port's main loop runs those steps in that order; each native stage names the
  original address it stands in for. A frame-order checker compares the live call
  sequence with the trace through an allow list that should be empty.
- The per-actor walk order (list insertion, free-list reuse: LIFO in the example) is
  part of the order; pool allocation must reproduce it.

### Timing inputs

- Loads and stream reads complete at host speed by default; the original's waits are
  code and still run. Anything that counts frames across a load will differ from a
  recording unless the recorded drive timing is replayed for the comparison.

## 7. Float arithmetic

- One model call per original float instruction, in the original order and operand
  order: `em_ee_add`, `em_ee_mul`, `em_ee_madd(acc, fs, ft)`, the VU lane/vector
  functions. Never write `a * b + c` for a multiply-add, never use host `sinf` where the
  original calls its own library.
- A translation and its oracle twin change in one commit.
- Details and the header: [../ps2/ee_float_model.md](../ps2/ee_float_model.md),
  [runtime/eefloat](../../runtime/eefloat/README.md).

## 8. One translation per original function

- Shared leaves (SDK vector and math routines, wrap/approach helpers) get exactly one
  translation that every caller uses; make it header-only when linking it would drag a
  caller's dependencies into another module's tests.
- **Symptom of copies**: two modules agreeing with their own oracles and disagreeing
  with each other by one ULP. *Example*: ten private copies of a dot product and
  several host-float variants were reduced to one leaf; a duplicated SDK math subset
  remained as recorded debt.

## 9. Generated code

- When many overlay functions share one contract (memory through `bytes`, callees as
  hooks by address, a fault latch), **generate** the hook block and the call wrappers
  from one table: `address -> (argument kinds, result kind)` (`u` word, `i` signed
  word, `f` float, `q` 64-bit). Word arguments travel in the integer argument registers
  and floats in the float argument registers, in order of each kind.
- The oracle test reads the same table for its register maps, so the generated
  wrappers and the test cannot disagree about a callee's signature (a hook-contract
  check runs every call site).
- Generators are small scripts (`gen_<area>_<thing>.py`) that rewrite a marked region
  (`BEGIN GENERATED HOOKS`); the output is committed and reviewed like hand code.
- Dispatch tables for later areas, boot stubs and per-area owners were generated the
  same way.

## 10. What the decompilation must provide

- **Byte-matched C is the ground truth** a translation is read from: it compiles to
  the original bytes, so its control flow, widths and call arguments are the
  original's.
- **Near-miss C** (kept, marked, linked from the original code generated locally) is
  readable but unproven. When a translation depends on one, follow the local listing
  wherever the two differ, and record the difference in the decomp ("the C and the
  listing disagree": one text routine kept filling a line where the original ends it).
  Oracle lanes corrected 9 near-miss bodies in one wave.
- **Wrong externs are invisible in the C**: a callee declared `void f(void)` and called
  with arguments looks fine and loses the arguments. Vote each callee's signature
  across byte-matched callers before trusting it.
- **Thunk and file headers are labels.** Read the body.
- Hand-written assembly routines (SDK vector leaves) have no C: translate from the
  instructions and say so in the header.
- The decomp also supplies the function list (address, size, name, subsystem) that the
  census, the oracle's size tables and the scanners all key on. Keep it derived, not
  hand-edited.
- **Let the census direct the decomp.** A decomp lane took every function on the route
  census whose source was still assembly and gave it readable C: byte-matched where
  possible, otherwise companion C beside the still-linked assembly body. Its review
  found 9 bodies "that did not say what the instructions do", mostly calls that dropped
  argument registers the callee reads, and then re-scanned every file for callee arity.
  Two arity rules from it: pass every argument register the callee reads (including a
  value deliberately left untouched in a register for the callee), and a register the
  callee never reads is not an argument.

## 11. Review checklist for one translation

1. Name, addresses cited, no instruction stream in comments.
2. Every read and written field listed with width; scratchpad words listed.
3. Every callee a worker or the one shared translation; NULL worker faults at the
   callee's address.
4. Order of stores and calls equals the original's; aliasing preserved.
5. Float steps one model call each; no host libm.
6. `rand()` drawn exactly where the original draws.
7. Oracle test: callee set, write coverage, both branch outcomes, bits, missing-worker
   checks, a scope statement.
8. Unwired until every worker has a real binding; census row updated in the same
   commit.

## Sources

- extermination-port: `CLAUDE.md` ("Architecture", "Fidelity rules"),
  `docs/SCENE_COORDINATOR_DESIGN.md` (architecture choice, sections 3.2, 4.4, landed-step
  notes), `src/game/em_scene_state.h` and `em_scene_workers.h` (shapes),
  `src/game/em_area14_overlay.h` (byte-view / hook contract), `tools/gen_area14_overlay.py`,
  `docs/RAND_ORDER.md`, `docs/ORIGINAL_FRAME_ORDER.md`, `docs/SDK_VU0.md`,
  `docs/SDK_SOFT_FLOAT.md` ("Unwritten fields"), `docs/SDK_MATH_ORIGINAL.md` ("Data"),
  `docs/CENSUS_STANDINS.md` (finding 1), `docs/FIRST_LEVEL_AUDIT.md`, `docs/FINISH_LINE.md`
  (section 19).
- Extermination (decomp): `.claude/skills/orchestrator/SKILL.md` section 8 (missing
  input, bind-to-action), `docs/FIRST_LEVEL_DECOMP.md`, `docs/LEVELS_DECOMP.md`.
- Project memory: `label-is-not-evidence.md`, `walls-are-usually-our-bugs.md`,
  `whole-world-ee-harness.md`.
