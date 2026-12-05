# Port architecture: how a native PS2 port is put together

Use this when you start the native port ("recomp") of a decompiled PS2 game, or when
an existing port has grown a monolithic game file and you need a structure in which
every piece of behaviour is either a checked translation of an original function or
a named platform boundary. It describes the structure the Extermination port ended
with, what it started with, and what the start cost.

Claim labels: **[Conv]** project convention (a choice that worked), **[Meas]** measured
in the source project (method given), **[Hist]** what happened in the source project,
**[Ex]** Extermination example (addresses and names are that game's). **unverified**
marks what was not checked.

Related: the oracle that proves a translation,
[original_instruction_oracle.md](original_instruction_oracle.md); what counts as
evidence, [fidelity_method.md](fidelity_method.md); completion measures,
[census_and_completion.md](census_and_completion.md); tests,
[tests_and_sweeps.md](tests_and_sweeps.md); the render side,
[render_architecture.md](render_architecture.md) and [platforms.md](platforms.md);
the main loop and boot, [../ps2/frame_timing_and_boot.md](../ps2/frame_timing_and_boot.md);
overlays and the address-keyed dispatcher,
[../ps2/overlays_and_module_loading.md](../ps2/overlays_and_module_loading.md);
copied code, [../../runtime/README_SERVICES.md](../../runtime/README_SERVICES.md).

---

## 1. The rules in one screen

1. **The port is the original's code, translated function by function, plus named
   boundaries.** Nothing else is allowed on the live path: no invented behaviour,
   constants, UI or content. [Conv]
2. **A label is not evidence.** A comment saying "decoded" or "verified" is a claim.
   Behaviour counts as original only when an oracle that executes the original
   instructions, or an original capture, exercises it. [Conv; Hist: section 9]
3. **Each original byte has one native owner.** No module keeps a private copy of a
   byte another module owns. [Conv]
4. **Every callee is an explicit worker; a missing worker faults.** A translated
   function never simulates its callee and never skips it silently (fail-stop). [Conv]
5. **Game code talks only to four contracts** (platform, graphics, audio, input); the
   platform layer never touches a GPU API and no OS header appears in game code. [Conv]
6. **The main loop runs the original's steps in the original's order**, one emulated
   vblank per step; host pacing is outside the step. [Conv; Meas: frame order traces]
7. **One codebase, two profiles.** Original is the default and the only thing measured;
   every enhancement is a switch whose Original value reproduces Original. [Conv]
8. **Unfinished original modules stay built and tested but unwired** until all their
   workers are bound. A live path never gets worse to make room for a new one. [Conv]

Symptom that sends you here: a `game.c` of several thousand lines whose frame function
calls things in an order nobody measured; a test suite that passes while the live game
does something the original never did.

---

## 2. Layering

```
main                     bring-up only: contracts, services, the boot task, the loop
contracts (headers)      platform (window, events, headless), gfx, audio, input,
                         movie, settings
frame loop               the original main loop's steps as installable hooks
task table               the original scheduler (slots, states, replace-current)
coordinator cores        the original frame machine: state, classifier, frame, task
                         chain, pool; pure C, stdint only
bindings                 the ONLY module that knows both the cores and the port:
                         owns the canonical state, fills the worker tables
owner translations       one module per original owner/behaviour (`*_original`),
                         standalone, each with its own oracle
services                 SPU2/sound driver model, IOP stream + disc, memory card,
                         movie field model, module loader, pad
per-OS backends          platform/<os>, gfx/<api>, audio/<os>
```

- **[Conv] main() is the original's crt0 + start-up, nothing more.** It checks the
  developer switches before any file opens, chooses the settings once, creates the
  window and the graphics device, boots each service (a missing export is a refusal to
  start, never silence), installs the per-step hooks into the frame loop, registers
  the boot task, runs the loop, tears down, and returns an exit code that ORs every
  latched fault. Reference: `runtime/core/main_reference/main.c`.
- **[Conv] Contracts are small C headers with no platform types.** Audio is a pull
  model (the backend owns the device and calls a real-time-safe callback); movies
  have no clock of their own (the game's field clock asks for the next picture and
  PCM); input is a canonical pad struct plus the raw pad-library buffer. See
  `runtime/include/`.
- **[Conv] "Headless" is a property of the platform contract**, turned on automatically
  by any test/capture/trace variable, so an automated run can never put a window in
  front of the user.
- **[Conv] Each native stage names the original address it stands in for.** A hook
  called `step_k` documents "main-loop step K, call site X, callee Y". A function
  with no original address is host code and says so.
- **[Conv] Keep game logic compilable without the platform.** The cores and owner
  translations include only `stdint`/`stddef` (and each other). Two pay-offs: every
  core builds alone into a shared library for the ctypes oracle harness; and the game
  code stays separable for a future PS2 compile target (compile the port's game code
  back for the console and run it in the emulator as a test). The second was a stated
  goal in the source project and was **not built** (unverified that the separation is
  sufficient).

---

## 3. The frame loop: the original's steps, in order

Do this first, before any gameplay: measure the original main loop's call order and
give every step a letter, a call site and a callee. How to measure it is in
[../ps2/frame_timing_and_boot.md](../ps2/frame_timing_and_boot.md).

- **[Conv] One function per frame step, one hook per original step.** The loop owns
  only the steps' order and the bytes the loop itself owns (frame counter, buffer
  index, field bit, vblank flag). Everything else is installed:
  `set_step_b`, `set_sound_service` (the field hook and step H), `set_message_service`
  (step F), `set_step_i`, `set_step_k`, `set_step_ru`, `set_step_vw`, `set_task_check`.
  A hook returning -1 stops the loop. [Ex] `runtime/core/frame/em_frame.{h,c}`.
- **[Conv] One emulated vblank per step.** The step toggles the field and counts the
  vblank at its top, where the original's interrupt handler would have run, and calls
  the per-field service there (sound driver tick, stream field, loader drive clock).
  The original's "wait for vblank" is therefore not a sleep: the next step *is* the
  vblank. Sleeping to 59.94 Hz happens outside the step, so tests call the step
  directly and take the same steps paced, uncapped or headless.
- **[Conv] A blocking original call becomes a continuation, not a blocked thread.**
  [Ex] The original plays a movie inside one main-loop iteration. The port's loop
  enters a "suspended" phase: on each later step only input, the movie pump and
  presentation run; tasks, fades, sound service, the frame counter and the buffer
  index do not advance; when the pump reports the end, the pending iteration's
  remaining steps run once. The OS event loop is never blocked and the iteration
  count matches the original's.
- **[Conv] Classify every original step** as *game-visible* (translate and bind),
  *hardware boundary that needs no native work* (cache flush, DMA watchdog, timer
  store, VIF/GIF resets after a timeout) or *renderer boundary* (the DMA kick is where
  the port presents). Write the classification down; an unclassified step is a gap.
- **[Hist] Audit the live loop against the translation.** The source project wrote a
  literal translation of the main loop with a worker per callee
  (`runtime/core/frame/em_main_loop_and_gap.{h,c}`), proved it with the oracle, and
  ran a report that maps the live loop's calls onto its steps. The first report found
  the live loop had the right order but lacked 13 steps (among them the per-frame
  rumble countdown, the read-back queue drain, the display-environment step and the
  frame's kick). The literal translation was never bound live; the live loop was
  brought to it step by step. **unverified** whether binding the literal translation
  directly would have been cheaper.

Symptom: a frame index that is off by one against the original after a load or a
movie; sound that starts a field early; a per-frame countdown that never runs.

---

## 4. The task table

- **[Conv] Translate the original scheduler structurally.** Slots, state byte values,
  "register", "replace the running task", "dispatch in slot order", and which
  task-private bytes a registration clears versus preserves. Keep the task-private
  bytes in the native record at their original offsets: the frame machine's state
  bytes live there, and the cores take a pointer to them.
- **[Ex]** A 3-slot table; state 1 or 4 is promoted to 2 at the next dispatch; a
  registration clears 16 of the 24 private bytes and preserves the last 8; a running
  task can replace itself and the replacement first runs when dispatch next reaches
  that slot. The boot task replaces itself with the title task, which hands off to
  the game task; a slot-2 task is the module loader. `runtime/core/frame/em_task.*`.
- **Check with the oracle, not by reading:** which bytes a registration clears and
  which it keeps is exactly the kind of detail a readable summary drops ([Ex] the
  preserved tail holds state that survives a task replacement).

---

## 5. The scene coordinator

The coordinator is the original's in-game frame machine, translated as pure cores and
bound to the port in exactly one file. It replaced a hand-written "gameplay frame".

### 5.1 Parts

| Part | Content | Rule |
|---|---|---|
| **Canonical state** (`em_scene_state.h`) | One POD struct holding every original byte the frame machine owns: the request block, area bytes, counters, scratchpad bytes, input words in the original layout, and the whole game-progress block the save code reads and writes | Each byte exists once; members are named by original address; widths follow the original loads and stores; not a binary overlay, except where a block must be read/written whole (then members sit in a union with the block at their original offsets, pinned by static assertions) |
| **Worker table** (`em_scene_workers.h`) | One typed function pointer per original callee the cores reach, named `w_<address>` with the callee's own parameter list; readers `r_<address>` for data the coordinator does not own; store workers `s_<address>` for data it writes but another module owns; an optional `trace` hook | A reached NULL worker latches a fault; `trace` never changes behaviour |
| **Classifier** (`em_scene_classify.*`) | The function that decides what kind of frame this is | Pure function of the canonical state; proved over its full input product (55,296 cases [Ex]) |
| **Frame machine** (`em_scene_frame.*`) | The state machine and its world-frame variants | Reads and writes only the canonical state and the task bytes; every callee through the worker table |
| **Task chain** (`em_scene_task.*`, not copied) | New game, load, area change, game over | Same conventions |
| **Actor pool** (`em_actor_pool.*`) | Alloc, link, unlink, free, walk | Native structs that keep the original offsets of the fields the pool functions touch; `record_image()` writes them back for comparison with original RAM |
| **Roster** (not copied) | The area's static actor list, exported locally from the user's own executable/overlay (callback, class, model, parameters, position per record), spawned exactly as the original spawns it | Reproduce the spawn function's quirks ([Ex] an allocation failure skips the record and the index still advances; one class is skipped); a record that later disappears must disappear through its own behaviour, never by leaving it out of the roster |
| **Bindings** (`em_scene_bindings.*`, not copied) | Owns the static state and pool, fills the worker table, exports the task function for slot 0 | The only file that includes both the cores and port subsystems |
| **Frame trace** (`em_frame_trace.*`) | One JSONL line per task tick in the emulator tracer's vocabulary | A comparator aligns frames by machine state, never by counter; allowed differences live in a list where each entry names its reason and the work item that removes it, and the list may only shrink |

### 5.2 Conventions that carried the weight

- **[Conv] Return convention.** Every core and worker returns an int; a negative value
  is a fault. A fault latches `{address, code}` in the state and from then on the
  task does nothing. Workers of void callees return 0; workers whose result the
  coordinator tests return the original value.
- **[Conv] Writers match the original writer set.** For each canonical byte, list the
  original functions that write it; the port writes it only in the translations of
  those functions. A unit test greps the source and fails if any module other than
  the bindings declares storage for a canonical byte ("no shadow" test).
- **[Conv] The trace wins on order, counts and addresses; its role labels are not
  evidence.** [Hist] The measured trace overturned the design's assumed order in
  several places and the design's own role labels in three (an "equipment
  controller" was the area-title card; a "key item" was the opening controller; a
  "turret AI" was a head sprite effect).
- **[Conv] Deliberate fail-stops are listed.** Where the original would walk into
  freed memory or dereference garbage, the native code faults with the owner's
  address, and a test asserts the fault. The list of such differences is in the
  module header.
- **[Conv] Unported arms fault.** A branch of the frame machine whose callee is not
  translated yet has a NULL worker. If a single button press would then end the
  session, withholding that input (and logging one "unported" line) is an explicit,
  dated lead decision that names the step which removes it; never an invented
  behaviour.
- **[Conv] Delegated views are published before a call and refreshed after it.**
  When a core hands part of its state to an older module through a view struct, it
  writes the view into canonical storage before every worker call and re-reads it
  after, so a worker sees exactly the bytes the original would have stored by then.

### 5.3 Migrating a live legacy game onto the coordinator

[Hist] The order that worked, each step with its own lane build and trace comparison:

1. **New files and pure moves first.** State, classifier, frame core, task chain,
   pool, trace tooling, roster exporter, each with its oracle; and a *pure move* split
   of the monolithic game file into stage functions named by original address
   (a mechanical splitter tool; before/after capture hashes identical).
2. **Legacy-mode wiring.** The task chain and frame machine run through the cores,
   but the world frame is ONE worker that calls the old gameplay frame unchanged. The
   classifier is computed and traced, not acted on ("shadow mode").
3. **Remove one non-original behaviour per step**, re-baselining against the original
   trace, never against the old port. [Ex] The old port fell through from the
   area-load state into a world frame in the same tick; the original does not. Fixing
   it moved every frame index by one, in a step that changed nothing else.
4. **Stages in original order**, with the rest of the old world update as one "legacy
   block" at the pool-walk position.
5. **The pool goes live**: the roster is spawned as the original spawns it; each node
   gets a per-callback binding. Nodes spawned by owners are spawned by those owners'
   translations, never by the roster. An untranslated node is an explicit UNBOUND
   entry in the census, not a silent omission.
6. **Single storage for each migrated byte**, deleting the old copy in the same step
   that moves it.
7. **The classifier acts.** Status screen, game over and load now happen because the
   original bytes say so.

Rules during the migration [Conv]: the monolith has exactly one owner at a time; the
lead alone edits the build file; legacy code is deleted only in the step that makes
its replacement live; scenes outside the migrated area keep one `legacy_world` node
that holds the old call order, so their outputs do not change.

Risks that materialised [Hist]: the one-tick shift; shadow copies of a byte (two
storages for one byte was the highest-risk bug class); aggregate adapters that
approximate an interleave (one adapter ticking six pickups at the first pickup's
position); contention on the monolith between lanes; input latency of the emulator
recordings showing up around menu opens ([../ps2/pad_input.md](../ps2/pad_input.md)).

---

## 6. Owner translations and the two binding styles

An *owner* is an original behaviour function attached to an actor record (a door, a
fan, a crate, an enemy, a controller), or a stage worker of the frame.

### 6.1 Standalone `*_original` modules

- **[Conv] One module per owner, named after it, with no knowledge of the port.** It
  takes its record, its world services and its workers as parameters. It has its own
  oracle test that executes the original function over captured RAM and compares
  every written field and every worker call. Then, separately, a binding makes it a
  pool node.
- **[Conv] Three statuses, tracked per original function:** *verified-unbound*
  (translated, oracle passes, nothing calls it), *bound* (reached from main with no
  developer variable set), *exercised* (a recording or the level smoke runs it and
  matches). Only the third is "done". [Hist] At the first audit most oracle-verified
  replacements existed while nothing in the live tree called them.
- **[Conv] Gameplay enhancements are patches on top of a verified translation**,
  behind a switch; never a rewrite of the function.

### 6.2 Style A: native structs + typed worker tables

Used for the first level. The core operates on native structs whose fields carry the
original offsets; workers are typed C function pointers.

- For: fast, type-checked, easy to read and debug.
- Against: every new owner needs a hand-written struct mapping and binding; fields
  the struct does not represent silently do not exist; scaling to 19 overlays by hand
  was not feasible. [Hist]

### 6.3 Style B: views of original memory + an address-keyed dispatcher

Used from the second level on. The translation performs every load and store through
`view(ctx, original_address, size, write)` and every call through a dispatcher keyed
by original address; details in
[../ps2/overlays_and_module_loading.md](../ps2/overlays_and_module_loading.md).

- **[Conv] There is still no RAM arena.** The resolver returns the bytes of the one
  native owner of that address or refuses; a refusal faults at the accessed address.
- **[Conv] Views of typed native owners are transactions.** A record view keeps one
  original-layout image per pool slot. The bytes the native struct represents are
  projections, refreshed on first access in each execution segment (*begin*) and
  written back before a native worker sees the actor (*commit*); the bytes it does
  not represent (owner-private words, timers, handles) are the view's own canonical
  storage. Pool links are readable but not writable through the view; a callback
  word may change only through a registered re-bind hook. Floats move as bytes.
- For: a translated overlay function binds with no hand-written struct; generated
  glue; unknown fields keep their bytes.
- Against: slower (a region chain walked per guest access was 42 % of the main thread
  in one level [Meas: see [performance.md](performance.md)]); bugs become "a span
  crossed two owners" faults that need the ownership map to read.
- **Next time [recommendation]:** start with style B's contract (view + dispatcher +
  generated adapters) for everything that lives in an actor record or an overlay,
  and keep style A for the handful of engine cores (frame machine, pool, task table)
  where a native struct is the natural owner. Mixing them late cost a bridging layer
  (the record views above).

### 6.4 Replacing a legacy stand-in

[Conv] When a fabricated feature is removed and its original replacement is not
ready, leave the thing inert and static (not a new invention), and name the original
function and the roadmap item that will replace it. [Hist] examples of what the
audits removed: an invented prop wobble, a door that walked the player at an invented
speed, an invented "Found: <name>" line, a hand-written director that played the
wrong sounds, a pickup that existed only in the port.

---

## 7. Profiles, settings and the options registry

- **[Conv] Two profiles, one codebase.** *Original*: the exact framebuffer the GS
  draws, shown at 4:3 with no smoothing and no CRT simulation; the translated logic;
  the original controls. *Enhanced*: the same code with switches (resolution,
  filtering, widescreen, frame rate, controls, restored cut content).
- **[Conv] Enhanced never forks the logic.** With every switch at its Original value,
  Enhanced *is* Original. Rendering-only switches are kept apart from switches that
  change gameplay. Enhancement work waits until fidelity work is done unless the
  owner asks for a specific item.
- **[Conv] One settings struct.** A const instance holds every Original value; the
  choice is made once at launch, before the engine boots (a launcher later, the
  environment until then); game code reads it through one accessor and never changes
  it while a game runs. `runtime/include/em_settings.h`,
  `runtime/core/settings/em_settings.c`.
- **[Conv] Keep an options registry document** from the first day an option is
  mentioned: one row per option with its Original value, other values, status
  (REVIEW = the owner must decide; DECIDED; BUILT; CANDIDATE) and where it is built.
  Sections that proved necessary: decisions waiting for the owner; timing and
  authenticity; graphics and display; controls and quality of life; **bug fixes**
  (original bugs found while translating, where the Original value reproduces the
  bug); cut and hidden content (only entries decoded from the disc); and **"not
  launcher options"** (developer switches and comparison-only switches, recorded so
  nobody mistakes them for player options).
- **[Conv] "The code is the oracle; hardware timing is not reproduced."** The tick the
  logic counts (59.94 Hz) is reproduced. Timing that comes from PS2 hardware and not
  from the code (disc seek time, slowdown, CRT) is not, by default. A measured
  hardware timing may become one optional switch, off by default
  ([../ps2/iop_and_disc_streams.md](../ps2/iop_and_disc_streams.md)); per-read replay
  of a recording's timing is a comparison aid, never a player option.
- **[Conv] Keep a public fidelity-features list** with evidence and status per
  player-facing behaviour, updated in the same commit as the step that proves it;
  claims are relative to the emulator the captures came from, never to hardware
  nobody measured. **Pitfall [Hist]:** that list went stale in places (audio rows
  contradicted later documents); a registry needs the same audits as code comments.
- **Pitfall [Hist].** A registry row that grows into a multi-thousand-word cell and a
  "last updated" line that becomes a changelog stop working as a registry. Keep rows
  short and link to the subsystem doc.

---

## 8. Developer starts: New Game switch, start-at-area, fast-forward

- **[Conv] Every shortcut goes through an original path.** "Skip the front end" enters
  the original New Game route in the title task's own state; "start at area N" feeds
  a start-point save to the original LOAD GAME code (a read-only card built locally
  from a recording's state by running the original save writer in the oracle), with
  the front end pressed through by a pad script; details in
  [../ps2/memory_card_and_saves.md](../ps2/memory_card_and_saves.md). Rejected
  alternatives [Hist]: a whole-port snapshot format (a second, unverifiable state
  path) and replaying earlier levels (not instant).
- **[Conv] A debug fixture that stages a scene directly is not a start.** [Hist] The
  oldest fixture installed the game task on a staged scene with demo values; fixture
  values leaked into loaded games and comparisons, and the tests were moved onto the
  original routes one by one (the old fixture still exists, marked as such).
- **[Conv] Fast-forward is one process and one state**: the fast phase skips only what
  no later tick reads (picture, pacing, speaker output), proven by equal per-frame
  state digests with and without the skip ([performance.md](performance.md)).
- **[Conv] Developer switches refuse bad values and conflicting combinations** at
  launch, before any file opens, with a message; they are listed under "not launcher
  options".

---

## 9. What went wrong early, and what it cost

| What | How it showed | Cost |
|---|---|---|
| **A ~500-line project instruction file of feature claims written before the functions were decompiled.** Agents trusted it and built on it | An audit of every "DECODED / VERIFIED / CONFIRMED" claim: 457 claims in the first pass, 177 resting on nothing; two rounds produced 110 corrections, five rounds 207, including real gameplay bugs. The file was rewritten to under 300 lines of rules and pointers, with the old one declared unreliable | Months of port work (first commit to the rewrite: about 16 weeks) of which most post-first-control behaviour had to be replaced |
| **Legacy glue**: one game file holding the whole gameplay frame in an unmeasured order, with shadow copies of original bytes | Frame index off by one against the original; status screen opening itself; game over driven by a private latch | The whole coordinator migration (section 5.3): 13 planned steps, the wiring ones serialized and several split in two |
| **Verified but unbound**: oracle-proven translations that nothing called, beside live fabricated stand-ins | The first-level audit's list of "replacements exist but nothing in `src/` calls them" | Each needed a binding step later; meanwhile tests passed and the game was wrong |
| **Tests that encoded non-original behaviour** | A fix made tests fail that should never have passed | Policy: such a test is deleted, not adjusted |
| **One audit round** | A reviewer's "corrected" verdict was itself a regression (a visibility compare read as a shootability gate) | Policy: at least two rounds; follow branch targets, not just the compare |
| **Role labels from traces and splitter output** | "Turret AI", "key item", "one live actor" | Each label cost a wrong design assumption until the function was read |

Lessons as rules:

- Audit the *confidence claims*, not the placeholders: code marked "approximate" is
  honest; code marked "verified" is what everything downstream trusts.
- Make the claim regex case-insensitive (a case-sensitive pass undercounted about
  4.5x [Meas]).
- A wrong "fix" is worse than an honest unknown; mark port-side choices as port-side.
- Completion is measured by a census of original functions reached, translated,
  bound and exercised ([census_and_completion.md](census_and_completion.md)), not by
  a feature list.

---

## 10. The structure to start with next time

Day-one skeleton, before any gameplay exists:

1. `main` + the four contracts + headless mode + one backend (windowing and a blank
   frame), an audio device that pulls silence, the pad model.
2. The measured main loop as lettered steps with hooks; the per-field hook; pacing
   outside the step; the frame trace recorder and its comparator.
3. The task table, translated and oracle-checked.
4. The canonical-state header, the worker-table convention, the fault latch, the
   "no shadow" test, and a bindings file that is empty but is already the only file
   allowed to include both sides.
5. The view/dispatcher contract and the generator for adapters and dispatch cases
   (section 6.3), with fail-stop on an unbound address.
6. The settings struct with zero switches, the options registry and the fidelity list
   as empty documents with their rules.
7. The census tool and the three statuses per function; "verified-unbound" visible as
   a number from the first week.
8. Per-object incremental build, lane build directories, quiet test output, a test
   sweep with a known-failures baseline
   ([performance.md](performance.md), [tests_and_sweeps.md](tests_and_sweeps.md),
   `templates/config/port/Makefile.reference`).
9. Start-at-area through the original load path as soon as save/load is translated;
   until then every test starts from boot with a pad script.

Then, per area: record the original (routes with per-tick rows), export the assets,
translate the owners with oracles, bind, compare tick by tick, strike census rows.

What not to build: a gameplay frame of your own; a scene format of your own for
placing actors; a second copy of any original byte; a debug start that bypasses the
original load path; a test that pins current port behaviour without an original
reference.

---

## Sources

- Port `CLAUDE.md`, `README.md`, `src/main.c`, `src/em_audio.h`, `src/em_movie.h`,
  `src/em_settings.{h,c}`, `src/game/em_frame.{h,c}`, `em_task.{h,c}`,
  `em_scene_state.h`, `em_scene_workers.h`, `em_scene_classify.{h,c}`,
  `em_scene_frame.h`, `em_scene_bindings.h`, `em_actor_pool.h`, `em_frame_trace.h`,
  `em_main_loop_and_gap.{h,c}`, `em_fast.h`.
- Port `docs/SCENE_COORDINATOR_DESIGN.md`, `docs/ORIGINAL_FRAME_ORDER.md`,
  `docs/MAIN_LOOP_AND_GAP.md`, `docs/FIRST_LEVEL_AUDIT.md` (section 1),
  `docs/PORT_PROFILES.md`, `docs/LAUNCHER_OPTIONS.md`, `docs/FIDELITY_FEATURES.md`
  (structure), `docs/LEVEL2_RUNTIME.md` (composition, actor view, memory callbacks),
  `docs/LEVEL2_BINDING.md` (headings), `docs/STARTUP.md` (developer switches).
- Decomp `CLAUDE.md`; project memory `port-claims-unreliable`, `label-is-not-evidence`,
  `first-level-fidelity-priority`, `port-two-profiles`,
  `faithful-experience-not-hardware`, `area-start-switch`, `no-ps2recomp`.
