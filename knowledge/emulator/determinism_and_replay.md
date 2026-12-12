# Determinism and replay: recordings that play back tick for tick

Use this when you record play on the original (a person's or an agent's) and need it
to (a) replay exactly in the emulator, (b) chain into one continuous run, and (c)
drive the port so every tick can be compared. It lists what a replay depends on, how
exactness is proven, and every way it broke.

Related: [debug_fork.md](debug_fork.md) (the features), [exactness.md](exactness.md)
(what a comparison can see, observer effects, the configuration), [capture_recipes.md](capture_recipes.md),
[human_takes.md](human_takes.md), [ai_guided_play.md](ai_guided_play.md). Tools: the
fork's `pcsx2dbg.recording` (new projects); `../../tools/emulator/record_original_play.py`,
`record_guided_run.py`, `port_side_reference/` (the first project's state-rooted path).

Claim kinds: **tool** = emulator behaviour (PCSX2 v2.9.x fork, x86 recompilers; the
fork's docs at version 0.11.0), **measured** = from the source project's receipts or,
where it says so, from the fork's own tests, **convention** = our rule.

## 0. A new project records from power-on (read this first)

**Convention, from the first day.** A new project records with the fork's own
**boot-rooted recording** (module `pcsx2dbg.recording`; MCP `pcsx2_launch
{boot_recording: true}` and the `record_*` actions of `pcsx2_capture`; the fork's
`RECIPES.md` section 15 is the procedure, `FORMATS.md` section 9 the format), not with
this library's recorders:

- **One chain from power-on.** The first take starts at power-on (fixed clock, the
  instance created paused, memory cards given at launch); each later take starts where
  the one before ended. Every kept take is then reachable from boot by recorded inputs
  alone, and states along the chain are accelerators, never roots.
- **The reference configuration, its fingerprint recorded** (the recording stores it at
  power-on and at the end: [exactness.md](exactness.md) section 4), the profile's tick
  PC armed from power-on, no memory written from outside.
- **The words the port will compare go in the profile's `memory`** (position, RNG state,
  clocks, area bytes): the recording's per-tick table holds exactly the profile's words.
- **Regenerate the chain after every emulator update**, with the old build as the
  control, before anything is cited from the new build (section 14).

Why: a recording rooted at a save state dies with the emulator version that saved the
state; chains rooted at power-on were measured identical across an upstream update
(section 14).

The cost, stated plainly: **a chain from boot is long to replay.** Regenerating or
proving it replays everything before the stretch you care about (free running reaches
about 4.6 times real time on light scenes, **measured**: a three-hour chain is most of
an hour), and a difference early in the chain puts everything after it in question.
Daily work does not pay that: probes, searches and the next take start from the nearest
state on the build that saved it. Only an emulator update, or proof for a new build,
pays the whole replay.

**Sections 2 to 11 describe the first project's state-rooted takes** (this library's
recorders): the legacy path, kept for reference and for a project that already has such
takes. Their lessons hold for any recording (what a replay depends on, the shift,
verify-exact, take boundaries, cards, one continuous chain, how a port consumes a
recording); their file layout and tools are not what a new project starts with.

## 1. The model in one paragraph (tool)

The emulator runs EE and IOP code in compiled blocks and takes events (interrupts,
timers, DMA completion, vsync, IOP slices) only at block ends, rounding cycles per
block. Anything that changes where blocks end changes when events are taken, and a few
cycles later the game's state. So exactness needs: the same start machine, the same
inputs at the same vsyncs, the same block shapes (the **timing model**, section 13), and
nothing reading the host clock. Stops are exact at vsync boundaries and at block starts;
a stop probe makes its PC a block start, which at a branch target (a loop top, a
function entry) changes nothing else since fork 0.8.0.

## 2. What a take is (the first project's state-rooted format)

A take is a folder holding one stretch of play and the proof that it replays. A
boot-rooted recording's take holds the same kinds of evidence under other names (the
fork's `FORMATS.md` section 9: inputs of every slot, a per-tick table, per-vsync cycle
counts and hashes, states as accelerators); this is the layout of the library's recorders:

| File | Content |
|---|---|
| `start.json` | start machine: vsync, tick, EE cycle, PC, region hashes; the previous take (`after`); card name; block mode; `timing` (timing model, probe-block shape, engine version: section 13); `config` (the configuration fingerprint, fork 0.10.0+: [exactness.md](exactness.md) section 4); renderer |
| `input.log`, `input.log.ports` | the pad **applied at every vsync**. The first file holds fixed-size records of one port (vsync, tick, buttons, four stick bytes, source; a flag marks a card re-seat); the `.ports` sidecar (fork 0.6.0+) holds every pad slot, and its header names the timing model. Keep both |
| `rows.tbl` | one row of game words per game tick (in-emulator watch table) |
| `movie.tbl` | per-vsync flag for movies that run inside one tick |
| `end.json`, `end.p2s` | end machine and an exact state at the end |
| `card_start.ps2`, `card_end.ps2` | the take's own memory card before and after |
| `verify.json` | the hidden replay's result: exact or not, the shift used, both machines on a mismatch |
| a port-side recording (`take.rec`) | the same play in the port's replay format, derived from the tables without a replay |

**Machine identity** = region hashes over EE RAM, scratchpad, VU0/VU1 data and IOP RAM,
plus vsync, tick, EE cycle and PC. The hashes alone are not identity: the cycle counters
are in no hashed region, so a replay can reach the recorded memory at another emulated
instant ([exactness.md](exactness.md) section 2); the library's takes compare the EE
cycle, and a new recorder should store and compare the IOP cycle as well. Do not compare
the debug server's own vsync counter across a state load (a load does not restore it).

## 3. Checklist: what a tick-exact replay depends on

| Dependency | Rule | What happened without it |
|---|---|---|
| **Start machine** | Start from the recorded state; compare the machine before the first tick; a mismatch is a hard failure | A printed-only warning let wrong replays through |
| **Inputs at vsyncs** | Replay the logged pad as a timeline indexed by vsync, entries only on change | |
| **The shift** | The log's record of a pad and the vsync the game read it at differ by a fixed offset that depends on the input source. Measure it (section 4) and store it in `verify.json` | Every stick reached the port one tick early; heading ran one turn step ahead |
| **Only one controller writer** | Replays (and scripted takes) launch with all host input sources off and every pad binding empty | A held key read as released for one tick, at a different place each replay |
| **Timing model** | Record the model with the take (block mode and probe-block shape) and replay under it; the fork writes it into its own recordings and selects it on replay, the library's recorders do the same from `start.json` (section 13) | Takes recorded before a timing change replay only under the model that made them: one cycle off at the first tick, whole ticks later |
| **Stop probes** | At branch targets (the tick PC, function entries) an armed stop probe costs nothing under timing model 3, so runs need not arm the same ones. A stop probe at a PC a path runs through, a v1 breakpoint and a memwatch still change block shapes: arm the same ones, at the same point, in runs you compare. Under models 1 and 2 **every** armed stop probe counts | Different block shapes -> cycle drift |
| **Renderer and VU1 thread** | Record them; replay with the take's renderer when a software replay differs; MTVU off | A late area replayed exact only under the take's renderer (EE RAM buffer order, IOP timestamps; nothing visible) |
| **Memory card** | Replay from a scratch copy of `card_start.ps2`; re-schedule logged re-seats | Saves that fail or succeed differently |
| **Fixed RTC** | Every cold boot uses one fixed clock | Boots that differ by the host's time |
| **The configuration** | One configuration per project: the fork's reference configuration unless the game needs otherwise (the generated minimal ini writes it out since 0.10.0; with a base ini of your own, `[emulator] ini`, nothing is forced). Settings that change emulation (speed hacks, EE/VU rounding and clamping, the VU1 thread, cycle rate, the game database's fixes, the BIOS) are part of "the same machine": the engine fingerprints them, the fork's recordings carry them, and the library's takes store the fingerprint as `config` (**tool**, [exactness.md](exactness.md) section 4) | Two captures taken under different settings are captures of two machines, and before 0.10.0 nothing said so |
| **Every pad slot** | Since fork 0.6.0 the input log records all eight pad slots in the `.ports` sidecar and a replay applies every recorded slot; a slot takes input only when it holds a controller (launch with `pads: 2` for a second one). Read logs through the client (`pcsx2dbg.inputs.read_log`; the library's `read_input_log`), not by hand. Logs made by older engines hold one port and still replay (**tool**, the fork's `FORMATS.md`) | A replay that silently drops the second player |
| **No memory writes** | A recording session refuses memory writes (pad only) | A "recording" nobody could have played |
| **Transport failures are not outcomes** | [capture_recipes.md](capture_recipes.md) section 14 | Replays "differ" under load |
| **Host load** | Should not matter (section 9); still give verify 2 to 3 tries and keep sweeps off the machine | |

## 4. The shift rule: measure it, never assume it

- Every input source applies at a vsync start; the game reads the pad during the
  frame. The input log records the pad per vsync. Whether "the record at vsync v" is
  what the game read during v or during v+1 depends on the source (a person's host
  pad vs. a pad hold set through the debug server).
- **Probe** (`record_guided_run.py probe`): play a short scripted pad, then try
  timeline shifts -1, 0, -2, 1 until the replay ends on the same machine. Store the
  shift in the recorder and in each take's `verify.json`.
- **Extermination example**: both recorders replayed exact with timeline offset
  "record vsync - start vsync - 1". The port's playback then needed *different*
  tick-to-record rules for the two kinds of take (a person's take: the record two
  vsyncs before the tick; an agent's take: adjusted by its `shift`), because the two
  sources are logged one vsync apart. The pitfall cost a day of "port drift" that was
  the playback tool feeding the pad one tick early.
- **The fork's rule for which instant a log record belongs to** (**tool**, the fork's
  `RECIPES.md` section 6 and `FORMATS.md` "Input records"; checked on a BIOS boot, 48
  vsyncs with five presses): record k (from 0) is the pad the controller held from the
  (k+1)-th vsync start after the log began, that is the vsync the input was **applied**
  at, not the tick a client sent it on and not the tick the game read it. A pad set
  while paused reaches the controller at the first vsync start of the next run.
  `pcsx2dbg.inputs.replay()` puts record k back at the (k+1)-th vsync start after the
  install, so from the same paused start there is nothing to add or subtract; it also
  replays every recorded pad slot and re-schedules card re-seats. A recorder with
  another time base (the tick it sent on, the tick the game saw) converts with this
  rule, not with an offset found by trial.
- **Host input is the uncovered case** (**unverified**; the fork's ledger, REPLAY-08):
  by the fork's own reading a record is written before that vsync's host poll, so a
  take played on a real keyboard or controller may replay one vsync late through the
  plain rule. That agrees with what the source project measured (its two kinds of take
  were logged one vsync apart, below), and is why the library's recorders keep their
  own measured offset; whichever you use, the end machine decides, not the documentation.
- Port-side inputs derived from per-tick rows: a pad seen in the game's pad block at
  tick k was an input at frame k - (pad latency). Keep that constant in the config.
- A take's first pad changes can fall in the previous take's last rows. Stitching must
  carry them over.

## 5. Verify-exact: the acceptance test of every take

1. Record (visible or hidden): input log and tables armed **before** the first tick.
2. End: release the pad, run to the next vsync, record the end machine, save an exact
   state, copy the card.
3. Replay hidden and uncapped from the start state with the logged pad as a timeline,
   under the take's timing model (section 13).
4. **Exact** = end region hashes and EE cycle equal the recording's (the hashes alone
   would pass a replay that stands at another emulated instant).
5. Up to 3 tries. A try that died of a transport error proves nothing and is retried.
6. Not exact after the tries -> the take is not kept. Re-record; do not explain it away.

Measured: 6,000 vsyncs played paced with a window, Metal and sound replayed exact
uncapped on the software renderer (100.6 s vs 28.3 s). A 50-minute take (181,372
vsyncs) replayed exact. A 3-hour chain of 79 takes: every take verify-exact.

**Hidden equals visible** when every decision reads emulated state only (positions,
flags, tick counts) and never wall time: proven by playing one segment both ways from
one state and comparing `input.log` byte for byte plus end hashes. Pacing a visible
run only adds sleeps between steps.

Residual nondeterminism observed (**measured**, cause partly open):

- About once per replay of a person's take the game read a held key as released for
  one tick, with the applied pad unchanged, at a place that differed between replays.
  Usually harmless; once it moved the player for 587 ticks. The fix that removed the
  known cause: replay with host input sources off and every pad bind empty (the source
  ini bound the pad to keyboard keys and the host layer cleared binds on a host event).
  Keep the 3 tries anyway.
- "Equal input logs, different pad block row" in a replay = an outside write to the
  controller, not the route: re-run, do not rewrite the script. Live scripted takes
  run `pad_strict`: any `pad.now` different from the session's hold ends the try.

## 6. Take boundaries vs exact mid-segment states

Two different ways to save, and mixing them up breaks searches:

| Save | Procedure | Use for | Property |
|---|---|---|---|
| **Take boundary** (`--save`) | release the pad, run to the next vsync, save | the end of a segment; the start of the next take; straight scouts | A script continued from it gets its first input **one vsync later** than if it had run straight on (the run-to-vsync used up the vsync where the next pad would have landed) |
| **Exact / beat boundary** (`--save-exact`) | save at the tick stop; carry the pad hold and the client's controller state (monitor tick, cooldowns) in a sidecar | a state *inside* a segment to search or scout from | Continuing from it equals the straight run tick by tick (counter, EE cycle, position) |

Measured proof of the distinction: straight P1+P2 vs P1, save, P2: counters and EE
cycles agreed on all ticks, but the position differed from P2's second tick. The save
and restore were exact; the *procedure* before the save was the difference. Also carry
client-side state: a threat monitor's Python state that is not restored changes a
guarded beat on its own.

In-memory checkpoints inside one session:

- `checkpoint_restore` restores the tick counter and (since the canonical-blocks
  build) the pad hold in force at the save. `state_load` restores neither the
  session's tick counter nor the hold. Input timelines are not rewound by any restore.
- Release the pad before saving a checkpoint and resend the pad after each restore
  (harmless when the hold is restored, required when it is not).
- Restore before **every** candidate of a search, the first included; uneven restores
  made a found wait "only a hint".

## 7. Canonical blocks: search then take

- With upstream block shapes, dropping compiled code (any state load, checkpoint or
  JIT reset) changed later timing: EE cycle off by 1 within 5 ticks, game events moved
  by whole ticks. A searched shot (hit at tick 686) fired at 688 in the straight take
  and missed.
- With canonical shapes a restore followed by the same pad per tick equals the run
  that never restored (proved with checkpoint, state-file and JIT-reset detours, under
  load, on two renderers).
- Cost of the change: the new build times differently from the first block, so every
  recording made before it replays only in a compatibility mode. **Record the mode,
  the probe-block shape and the server version in each take's `start.json`; every
  launch states them explicitly; the session refuses to run if the emulator's differ
  from what was asked.** A new take may start from an old-mode take's end state (a
  state file carries no block shapes and continues under whichever model the instance
  has). The same happened again at fork 0.8.0 (section 13).
- Searches made under the old timing are not reused: re-search.
- Lesson for a new project: get canonical blocks (or the equivalent) **before** the
  first recording you intend to keep.

## 8. Memory cards across a chain

- **Symptom**: a chain of takes that each start from a saved state cannot save; the
  game reports no usable card or Format fails.
- **Cause** (**tool**): the emulator re-reads a card after a state load only when a
  checksum of the card differs, and that checksum cannot tell most unwritten cards
  apart; states did not carry the card's "changed" terminator. The game's card check
  keeps answering "same card" with the format it cached at the title. Changing the
  card's bytes does not help.
- **Fix**: pull and reinsert the card at an exact vsync (`card_reseat {port, frames}`)
  before the save; the re-seat is marked in the input log and re-scheduled by every
  replay; states carry terminator and eject countdown from then on.
- A take with a re-seat needs a server that supports it; rebase the re-seat's vsync on
  the take's start when several takes play in one session.
- Fresh emulator cards looked unformatted and the game's Format failed on them: give
  every chain a formatted card from the start (`ps2_card.py`). Takes recorded on
  unformatted cards make a port answer "fresh card" until the first formatted take.
  **Refined (measured, 2026-12-06):** the failing Format was the older upstream base's
  (PCSX2 v2.9.114: pending 133 game ticks, result -2); v2.9.217 completes it (72 ticks,
  result 0). A take that formats a fresh card therefore belongs to one emulator base:
  its inputs meet another game state on the other ([emulator_base_move.md](emulator_base_move.md)). Record on a
  pre-formatted card, and treat any card-format path as base-specific.

Game side: [../ps2/memory_card_and_saves.md](../ps2/memory_card_and_saves.md).

## 9. Host load

- A pad sent while the VM is **confirmed paused** lands exactly, at any load: 8 runs
  of a 600-tick pad script (idle and under 10 busy processes, load average up to 38)
  were identical in every per-tick stop, cycle and hash. `step_ticks` makes "paused" a
  checked precondition.
- What load *did* break was the client: timeouts read as game conditions, late replies
  read as the next answer, a pad recorded before it was sent. All fixed in the driver
  (capture_recipes section 14).
- A wait found by a checkpoint search holds only for that timeline: after forking back
  to an earlier take, search again.
- Heavy load still halves ticks/s and can deadlock parallel test workers; cap heavy
  lanes (about 3 on 10 cores) and stagger gates.

## 10. One continuous chain from New Game

- Each take starts from the previous take's `end.p2s` and `card_end.ps2`, so the chain
  is **one machine history** from the title: no save loads, no constructed starts, no
  memory writes. Checkpoints are named places in the run, never loads.
- Why continuous: per-beat start cards hid drift and skipped steps, respawned objects,
  reran arrival scripts, and looked disjointed to watch.
- `chain.json` (written atomically): the kept order, each take's checkpoint (tick,
  area, vitals, items), tries and what each varied, state (`recording|paused|done`).
- Takes of 10 to 30 minutes keep a failure cheap.
- **Fork-back**: when a stretch keeps failing or arrives too weak, go back to an
  earlier kept take; the later takes move to the tries folder (deleted once the new
  branch passes them); numbering continues; `after` links never branch.
- **Pause only at take boundaries**: a flag file checked every tick ends the current
  try as failed, closes the session and releases the lock; `resume` continues from the
  last kept take any day later.
- Playing takes back to back in one session: at a boundary load the next start state
  in place when the timing model and card bytes match, else relaunch; check every take's
  start and end machine and end card (0.14 s in place, 2.2 s relaunch).
- Do not add takes after the one that holds a save you promised to keep.

## 11. How the port consumes takes (compare every frame)

The port runs headless with an input-replay switch and is compared with the
recording tick by tick (`port_side_reference/watch_takes.py`, `guided_chain.py`).

- **Stitching**: takes become one recording: a lead-in for the port's boot, each
  take's rows, dropping the tick a take ended inside (the earlier take has it), movie
  rows kept, RNG and clock columns appended. A chain never mixes take folders.
- **Alignment is by phase segments, not by counter or wall time.** Each tick has a
  phase from the state at its start (title, load, cutscene/menu, play); a segment is a
  run of one phase. Inside a segment the pad recorded at offset k is applied at offset
  k. At a phase change each side takes the next recorded segment on its own first tick
  of that phase, so each side waits out its own load. Past a segment's end the last
  pad is held; a long overrun (1,800 ticks) is a desync.
- **Compare** each played tick with the recording at the same (segment, offset):
  position (0.01 units), heading (0.001 rad), area and sub-area. The first segment
  that leaves is the **frontier**; report the first offset per segment.
- **Follow, do not fight, the original's nondeterministic inputs**: the port takes the
  recording's RNG state at each tick's loop top and the world clock per tick. Without
  that, one voice line ending a tick early shifted every later random timer and enemy
  decisions differed 14,000 ticks later. The RNG column is checked on every tick
  before it is trusted.
- **Disc timing**: served from per-read tables for comparison runs only
  (capture_recipes section 11); the shipped default answers at host speed.
- **Read the fault before naming it.** A position difference right after a port
  fail-stop is the fail-stop. A divergence can be the comparison aid's own frame
  labelling. When the chain leaves the recording, read the take's rows just before
  (buttons, task bytes, a frozen position) before bisecting.
- A port drift that looks like wrong data is usually a **missing input**: tabulate
  every word the original reads at that point (hidden replay with a per-tick table)
  before suspecting assets.
- Per-take chains that start from cards cannot see state carried from New Game. Run
  the full chain from the title after every batch of merges (background, tens of
  minutes); a regression there hid for a day.
- What full recordings found that scripted routes never reached (examples): a menu
  page whose binding had been replaced, an on-demand table load, effects gated to the
  wrong areas, a loader limit. Recordings are QA as much as references.

Port-side method: [../recomp/fidelity_method.md](../recomp/fidelity_method.md),
[../recomp/tests_and_sweeps.md](../recomp/tests_and_sweeps.md).

## 12. Before the first kept recording on a new game

- [ ] Tick PC, counter, pad block and latency measured and in the game's profile
      ([debug_fork.md](debug_fork.md) section 5); one base ini chosen; the project's run
      lock given to every tool.
- [ ] Exact states carry pad and card seat; timing model 3 (canonical blocks, whole
      probe blocks): `[emulator] blocks` left out, no `timing` key in the profile.
- [ ] The reference configuration (`hello.emulator.reference_config` true), software
      renderer; the fingerprint stored with every take ([exactness.md](exactness.md)
      section 4).
- [ ] The fork's game tests pass on its test program, then on this game with this
      profile and a gameplay state, `test_exactness.py` among them
      ([debug_fork.md](debug_fork.md) section 12).
- [ ] Recording is **boot-rooted from the first take** (section 0): one chain from
      power-on through the fork's `pcsx2dbg.recording`, every kept take reachable from
      boot, regenerated once on the same build as the first proof (`identical`).
- [ ] A durable keep root named (`[emulator] keep_root`).
- [ ] State-rooted recorders only: a probe (2 minutes of scripted pad from the title)
      replays exact; shift recorded.
- [ ] Hidden vs visible: byte-equal input logs and end hashes for one segment.
- [ ] Row layout includes RNG state and clocks; movie flag per vsync.
- [ ] Formatted card per chain; re-seat available.
- [ ] Host input sources off and pad binds empty in scripted and replay sessions.
- [ ] Take folders, never-delete list and the tries folder written into the project
      instructions.
- [ ] The port's playback reads the shift and the timing model from the take, not
      constants.

## 13. Timing models, and what an armed probe really cost

**A recording replays exactly only under the timing model that made it** (**tool**, the
fork's `DETERMINISM.md`). The model is how the engine shapes compiled blocks:

| Model | Block shapes | Engines | Use |
|---|---|---|---|
| 1 | upstream blocks: a block's extent depends on the code cache's history | before 0.4.0; later only on request (`upstream_blocks`) | only to replay recordings made that way |
| 2 | canonical blocks; an armed stop probe (the tick PC) **splits** the block at its PC | 0.4.0 to 0.7.x | only to replay recordings made by those engines with a stop probe armed (every tick-stepped recording) |
| 3 | canonical blocks; an armed stop probe keeps its block **whole** | 0.8.0, the default | everything new |

What an instance runs: `hello.emulator.timing_model` and `probe_blocks` (`whole` |
`split`). How it is chosen and carried:

- **At launch**: `LaunchConfig.split_probe_blocks` / `pcsx2_launch {split_probe_blocks}`;
  **at run time**: `jit_reset {probe_blocks}` (drops the compiled code, which is
  timing-neutral by itself); **per game**: the profile's `timing.probe_blocks`, applied
  with the profile.
- **The fork's own recordings name their model**: a frame store's `run.json`
  (`emulator.timing_model`, `probe_blocks`, `stop_probes`) and the header of an input
  log's `.ports` file. `restore_frame` switches the instance to the store's model before
  it replays; `pcsx2dbg.inputs.replay()` and `pcsx2_input {action: "replay"}` select the
  log's model first. **A recording that does not say was made before 0.8.0: model 2.**
- **A state file carries no block shapes**; it runs under whichever model the instance
  has. **A script of your own** (pads sent by `step_ticks`, a route file) carries no
  metadata at all: if it was recorded before 0.8.0, launch with split probe blocks or
  pin `"timing": {"probe_blocks": "split"}` in the profile.
- **The library's drivers** do the same for their takes (**convention**; not run against
  an emulator since the adaptation): `fork_timing(hello)` gives
  `{timing_model, probe_blocks, engine}`, the recorders write it as `timing` into
  `start.json`, `snapshot.json` and `launch.log`, and a replay launches with
  `ForkSession(probe_blocks=probe_blocks_for(meta))`: a take without `timing` gets split
  blocks. Upstream blocks (model 1) are `[emulator] blocks = "upstream"`; the default is
  canonical. A session refuses to run when the instance's shape differs from the one
  asked.
- A new project needs none of this: leave `blocks` and `timing` out and every recording
  is model 3. The switches exist so that a fork update never strands recordings.
- **Moving a recording to another model, measured on a whole game** (source project,
  2026-12-06, engine 0.11.0 on v2.9.217): 34 takes recorded under model 2 replayed
  **identically, cycle counts included, under model 3** (the game's tick PC is a loop
  top every path reaches by a branch, the first row of the contract below); model-1
  takes did not move (one timing-only from its second tick, one game-visible after
  14,271 ticks). The project still replays every recording under its own model: it
  costs nothing. Other stop probes at run-through PCs were not measured.

**The lesson: "no observer effect" must be measured in cycles, per kind of probe**
(**measured**, the fork's `test_observer.py`, 0.8.0).

- The claim "probes have no observer effect" had been proven for **inline** probes
  (count, log, table triggers: 1,200 armed, hash log identical to the free run) and was
  then read as covering **stop** probes as well. It did not: until 0.7.x an armed stop
  probe was compiled like an upstream breakpoint, a block of one instruction, so the
  block starting there was split and its cycle rounding moved.
- Measured on the fork's test program, whose tick PC is reached only by jumps: the run
  with the tick armed was **4 EE cycles ahead of the unarmed run at the first vsync**,
  and the hashes differed from there on. "Prefer branch targets" did not avoid it.
- Why nobody saw it: armed runs agreed with each other, and every determinism test
  compared armed with armed. The one test that compared an armed with an unarmed run
  did it on a commercial game whose tick block happens to round the same either way
  (a 0.7.0 recording of that game even replays identically under whole blocks over 300
  ticks): **luck, not a guarantee**. The test program, written so the tests could run
  without a disc, differed by one cycle per pass as soon as the tests ran on it.
- The fix (whole probe blocks): the block at an agent stop probe keeps its extent; only
  the probe's check is emitted in front of it. Contract, the same on EE and IOP:

  | The stop probe's PC | Armed against not armed | Halting against not halting |
  |---|---|---|
  | every path reaches it by a branch or jump (loop top, function entry, exception vector) | identical: every vsync's cycle counts and hashes | identical |
  | some path runs through it | that path's block ends there (cycle rounding; on the EE an event test after more than 6 instructions): bounded, and the same in every run with that probe armed (test program: 1 cycle at the second vsync) | identical |

- **IOP** (0.8.0): an agent stop probe on the IOP now starts a block. Before, a halt in
  the middle of an IOP block dropped the cycles of the block's earlier instructions,
  and on one game the run then left the path of the run that never halted.
- Inline probes were re-measured with cycle counts at 0.8.0 (59 million hits in 60
  vsyncs on the test program; one probe on a game): every vsync's EE cycle, IOP cycle
  and hash equal the unarmed run.
- Still changing block shapes while armed: a stop probe at a run-through PC, v1
  breakpoints (`set_breakpoint`, the Qt debugger) and memwatches. A log-only memwatch on
  kernel RAM used to stop the run with reason `breakpoint`; fixed in 0.8.0.

What to take from it for any tool: a property proven for one mechanism is not proven
for its neighbour; compare the instrumented run with the **uninstrumented** one, in the
smallest unit the system has (cycles, not hashes after a second); and own a test target
whose behaviour you control, because a commercial game can hide a defect by rounding.

## 14. Recordings rooted at power-on outlive the emulator version

**A recording that starts from a save state dies with the emulator version that saved
the state** (**tool**, the fork's `DETERMINISM.md` "Recordings across emulator
versions"). A state is a dump of the emulator's own structures under one version number;
upstream raises the number when a structure changes and keeps no reader for older
layouts. The inputs, hashes and tables stay readable, but there is no machine to apply
them to. The same holds for checkpoints on disk and a frame store's state keyframes.

**A recording that starts at power-on does not.** Power-on is not a file: every build
constructs it from the same BIOS, NVRAM, card images, disc and settings, given a fixed
clock and an instance created paused. From there the inputs alone determine the run, as
far as two builds emulate the same machine. Since 0.10.0 the fork's client has this as a
format (`pcsx2-agent-recording/1`; the fork's `FORMATS.md` section 9, `RECIPES.md`
section 15, module `pcsx2dbg.recording`, MCP `pcsx2_launch {boot_recording}` and the
`record_*` / `regenerate` actions of `pcsx2_capture`):

- It keeps the launch settings, the **identity** (hashes, serial, CRC; never content) of
  the BIOS files and the disc, the card images the instance started with, every pad
  slot's input from the first vsync, the profile's words at every tick, and cycle counts
  and region hashes at every vsync. States inside it are **accelerators**, tagged with
  the save version that wrote them.
- A recording is a **chain of takes**; a later take may be recorded in another process
  from the previous take's end state, and the whole chain still regenerates from the
  first take's power-on in one pass (each take's recorded start is checked against the
  replay's end of the take before it).
- `regenerate` replays it from power-on on another build, saves every state again at its
  recorded instant, and reports per take the first vsync and the first tick that differ.

Two alignments, proving different things (**tool**):

| Alignment | Inputs applied | `identical` proves | Limit |
|---|---|---|---|
| `vsync` | at the recorded vsync index | the build computed the same machine at every vsync (hashes, both cycle counters, every tick's words); regenerated states stand at the recorded instants | one vsync of changed emulated timing and every later input lands elsewhere: the report's first difference is the measurement, the rest is another run |
| `tick` | when the game's tick counter reaches the recorded tick (and as many vsyncs into a long tick as recorded) | with equal words at every tick: the game's logic went through the same values although emulated time passed differently | says nothing about memory the profile does not name; fails for a game whose loop keeps ticking while it waits for the disc |

Verdicts: `identical`; `timing-only` (every tick's words equal, emulated time differs:
run again keyed by tick); `game-visible` (a tick's words differ: under tick alignment
the build computes other values, and the recording must be made again from the last
state that agrees).

**Measured** (the fork's `UPSTREAM_SYNC.md` "What survives an upstream update,
measured"; one machine, software renderer, the minimal ini, a fixed clock): recorded
from power-on on base v2.9.114 under timing model 2 and replayed on base v2.9.217 under
the same model, the BIOS with two controllers (800 vsyncs), the fork's test program
(1,199 vsyncs) and one commercial game's first 146 s (8,749 vsyncs: cold boot, menus,
3D play with stick and button input) were **identical** at every vsync and tick, and
every state was saved again by the new build. Four save-version bumps and 134 upstream
emulator commits lay between the two bases. The full test was repeated on engines 0.10.0
and 0.11.0 (18/18 checks: the control on the old build, the vsync alignment and the tick
alignment each `identical`; the game as two takes, 8,197 ticks; the control that must
differ, another timing model, does). The source project measured the same on its own
route. It is evidence for those three programs in
those windows, not a proof for another game or a later part of that one. This refines
the earlier statement that an input recording from a cold boot "is not guaranteed" to
replay across an upstream update: still not guaranteed, but it can now be measured, and
on this evidence it is likely.

Rules for a project (**convention**; the short form is section 0):

- **Record boot-rooted from the first day** and keep states only as accelerators.
  Give memory cards at launch so their images travel with the recording; record with a
  fixed set of stop probes (the profile's tick PC armed from power-on); write no memory
  from outside during a recording (the take is marked, and inputs alone do not
  reproduce it).
- **A state saved in the middle of a load, a movie or a card access is as good as one
  saved at a quiet stop** (**measured**, 0.11.0, one game and the BIOS:
  [exactness.md](exactness.md) section 3), so accelerator states may be saved wherever
  the route needs them. Not measured: a state within 300 vsyncs after a card **write**.
- **Before an emulator update**, record reference recordings on the current base; after
  it, regenerate them with the old build as the control (the fork's `UPSTREAM_SYNC.md`
  steps 1 and 7). Controls that are not identical mean the set-up is at fault (another
  BIOS or NVRAM file, another ini), not the update.
- **A project whose takes are state-rooted** (the source project's chain: what the
  library's recorders make) can still be carried across an update **when its root
  state is itself reproducible from power-on**: remake the root on the new build, then
  replay each take in a fresh process from the state the new build saved for the take
  before it. This was done on a whole game ([emulator_base_move.md](emulator_base_move.md)) and overturns the earlier
  advice here (record a new boot-rooted take first; a converter as open work), which
  holds only when the root state has no input path from power-on. Old states with no
  inputs leading to them load only in the old build.
- Not carried by a recording: the BIOS and the disc themselves, host-side settings of a
  full base ini (named by hash), the card images at the end of a take recorded in
  another process.

## 15. Carrying recordings to another emulator base

Moved to its own doc: [emulator_base_move.md](emulator_base_move.md) (a whole game's
recordings carried from PCSX2 v2.9.114 to v2.9.217: the procedure, the controls, what
did not come out and why, and the one-copy end state).

## 16. Comparing a port with the original across loads and constructed writes (2026-12 lessons)

Process rules that cost days in the port's finish-line comparison lanes. Evidence: decomp inbox
2026-12-07/08 lines `fin-caps*`, `fin-sweep*`, `chain-fix`, `fin-k01`; port `docs/FINISH_LINE.md`
sections 35-86.

**Alignment**
- Sample a test's rows at the end of the main-loop step (the original's loop top), not inside the
  world frame; compare a canonical state mirror, not an in-stage copy refreshed only at stage
  boundaries; chain after-step hooks (a plain setter silently replaces another test's).
- A constructed capture write shows on the original's row f+3 (measure the lag with a lone write)
  and one row earlier in a port trace than in the emulator's loop-top table, which samples before
  the write lands: expect exactly one differing row per write. A pad set before tick n is read by
  the game in tick n+2 (libpad's buffer): a port test pad must press 2 frames later than the
  capture's offsets.
- A pad replay must advance on EVERY engine frame, including frames where no hook runs (status
  page open/close, death fades), or later inputs land late and look like a port bug. A
  time-indexed pad replay across a load parts as soon as the port loads faster: anchor on each
  load's end (the replay's own clock may stand still through a load) and compare from each side's
  arrival. Replay rows as they were SENT (a capture tool sent stick byte 128 as 0x7F and that
  moved a level on a ring boundary).
- A LOAD GAME holds placement ~35 frames after control (presses inside are lost: wait ~60 ticks);
  a save-card start cannot reproduce a take's camera-relative stick: place the player with a
  recorded write and compare card to card.
- Comparison aids have limits: a fixed 32-entry write table silently dropped later writes; a
  watch file has a size cap and the first watch's path holds every watch's records; a harness's
  own input guard can outlive the engine limit it mirrored (derive limits from the engine's
  constant); a take folder lacking the RAM image silently fell back to the .data value (fail
  instead); a per-frame reset of a comparison input (rand state) can CREATE the difference it
  removes: run without it first.
- Pair frames by a value that steps once per frame (a UI clock), not a remembered offset; a
  frame/field index (which buffer) must match before pixel counts mean anything, and an index
  cannot be flipped mid-run when the kicked list was built a frame earlier.

**rand() as a locator**
- Locate a shifted rand() event without a call log by stepping the LCG between consecutive
  per-tick states on both sides (draws per tick): N extra draws a few ticks before the other's is
  the same event moved. A steady one-call-per-frame gap points to a missing object (a player-init
  call made at every area build); a constant offset of one call means one extra or missing call
  in the tick before; fit a scouted byte of the suspect's state against each candidate value and
  formula. A PC-triggered emulator table on the game's rand() gives an exact per-call trace with
  no observer effect.
- A constructed capture that writes memory draws its own rand stream from the first write: a port
  run making the same write must use the capture's rand words, not the take's.

**Constructed states and starts**
- Before bisecting a "regression" in a test that starts from a constructed state, run it on a
  build from before the window AND from the from-boot replay: two failing card-start beats were
  identical on builds three weeks apart and row-exact from New Game (the difference was object
  state a save does not carry). Print such known limits beside the FAIL instead of changing the
  expectation. To settle "a card start cannot reach the recording's end", log the pad the port's
  game actually read in its steered card run, play exactly that on the original from the same
  card and compare the two card runs at each beat's end (a `CARD_PROOF`-style table).
- A fail-stop reachable only through a persistent bit an earlier visit sets is missed by every
  route that did not do that thing first: for each "taken"/progress bit an object reads on load,
  build a constructed save with the bit set. A fail-stop sweep cannot see a port that does LESS
  (room lights never re-registered); a played comparison with a per-call rand caller probe found
  it. A comparison from a card start must not compare history-dependent quantities (actor counts,
  integrators): play continuously from before the area.
- A constructed write: use a door's own spawn point to reach a room; write a position only while
  standing; read which sub-state tests the byte you write; scout the effect in the port first,
  then spend one emulator run.

**Fork / emulator exactness**
- A fork that clears JIT caches after saves makes the recompilers' scratch "current instruction"
  words (EE `cpuRegs.code`, IOP `psxRegs.code`) differ in later state files: mask both (each
  guarded by the PC word before it) in byte comparisons of state files; single-save audits can
  miss it.
- To re-measure float/VU vectors on a new emulator build, replay the recorded inputs (not the
  seeded generators) and compare only lanes the dest mask writes. The emulator's VU EFU ERLENG is
  not an exact 1/sqrt: each step truncates like the VU's own operations (fixed order, truncated
  root, truncated reciprocal); GS-stream texture coordinates carry every bit and are a good
  witness. Per-read drive tables saved with recordings re-derive a disc-timing model with no new
  run. pcsx2-agent refuses unaligned memory reads (read the word, take the byte).
- Emulator pad pull / card re-seat measurements: with no unplug command, launch a state with the
  port's pad set to none (pulled out) and relaunch that run's last frame with the pad configured
  (re-insertion); a re-inserted card answers -1 on its first GetInfo, so a harness that skips the
  game's own card check must issue it itself; a cold-boot session with memory-card ini overrides
  works for boot captures; a blocking movie call plays inside one main-loop tick, so its request
  flag is never seen at a tick boundary.

## Sources

- fork (general fork, branch `agent-debug`, at version 0.11.0; documentation only; first distilled from the same docs in the fork's earlier game-named layout, where the entry doc's sections 9, 12 and 14 held this): fork `agent/docs/DETERMINISM.md`, fork `agent/docs/FORMATS.md`, fork `agent/docs/TESTS.md`, fork `agent/docs/CHANGELOG.md`, fork `agent/docs/SETUP.md`, fork `agent/docs/ROADMAP.md`, fork `agent/docs/RECIPES.md` (sections 6 and 15), fork `agent/docs/UPSTREAM_SYNC.md` ("What survives an upstream update, measured"; "A whole game, v2.9.114 to v2.9.217"), fork `agent/docs/EXACTNESS.md` ("Awkward moments, measured"), fork `agent/docs/PERFORMANCE.md`
- `<decomp>/docs/PCSX2_FORK.md` (step_ticks, card re-seat, restore-then-run, a person's play; "The move to pcsx2-agent": "What was regenerated", "The card Format", "Timing models", "One copy"), decomp `docs/LIBRARY_INBOX.md` (the 2026-12-06 migration lines), decomp `tools/regen_chain.py`, `tools/regen_routes.py`, `tools/adopt_regenerated.py`, `docs/FULL_RUN_PLAN.md` sections 0, 7, 8, 9, 10, 38, `docs/PIPELINE_PERF.md` section 8, `.claude/skills/orchestrator/SKILL.md` section 8
- `<port>/docs/IOP_STREAM.md` ("Guided takes"), `docs/RAND_ORDER.md`, `CLAUDE.md`
- `<decomp>/tools/record_original_play.py`, `tools/record_guided_run.py`; `<port>/tools/watch_takes.py`, `tools/guided_chain.py`
- project memory: `continuous-runs`, `human-play-recording`, `keep-all-recordings`
- Decomp inbox 2026-12-07..2026-12-10 lines `fin-caps1-18`, `fin-sweep1-13`, `fork-exactness`, `macos-complete-3/6`, `chain-fix`, `beats`; port `docs/FINISH_LINE.md` sections 35-86.
