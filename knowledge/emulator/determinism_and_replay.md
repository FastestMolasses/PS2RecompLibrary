# Determinism and replay: recordings that play back tick for tick

Use this when you record play on the original (a person's or an agent's) and need it
to (a) replay exactly in the emulator, (b) chain into one continuous run, and (c)
drive the port so every tick can be compared. It lists what a replay depends on, how
exactness is proven, and every way it broke.

Related: [debug_fork.md](debug_fork.md) (the features), [capture_recipes.md](capture_recipes.md),
[human_takes.md](human_takes.md), [ai_guided_play.md](ai_guided_play.md). Tools:
`../../tools/emulator/record_original_play.py`, `record_guided_run.py`,
`port_side_reference/`.

Claim kinds: **tool** = emulator behaviour (PCSX2 v2.9.x fork, x86 recompilers),
**measured** = from the source project's receipts, **convention** = our rule.

## 1. The model in one paragraph (tool)

The emulator runs EE and IOP code in compiled blocks and takes events (interrupts,
timers, DMA completion, vsync, IOP slices) only at block ends, rounding cycles per
block. Anything that changes where blocks end changes when events are taken, and a few
cycles later the game's state. So exactness needs: the same start machine, the same
inputs at the same vsyncs, the same block shapes, and nothing reading the host clock.
Stops are exact at vsync boundaries and at PCs that are block starts (loop tops,
function entries).

## 2. What a take is

A take is a folder holding one stretch of play and the proof that it replays:

| File | Content |
|---|---|
| `start.json` | start machine: vsync, tick, EE cycle, PC, region hashes; the previous take (`after`); card name; block mode; server version; renderer |
| `input.log` | the pad **applied at every vsync** (fixed-size records: vsync, tick, buttons, four stick bytes, source; a flag marks a card re-seat) |
| `rows.tbl` | one row of game words per game tick (in-emulator watch table) |
| `movie.tbl` | per-vsync flag for movies that run inside one tick |
| `end.json`, `end.p2s` | end machine and an exact state at the end |
| `card_start.ps2`, `card_end.ps2` | the take's own memory card before and after |
| `verify.json` | the hidden replay's result: exact or not, the shift used, both machines on a mismatch |
| a port-side recording (`take.rec`) | the same play in the port's replay format, derived from the tables without a replay |

**Machine identity** = region hashes over EE RAM, scratchpad, VU0/VU1 data and IOP RAM,
plus vsync, tick, EE cycle and PC. Do not compare the debug server's own vsync counter
across a state load (a load does not restore it).

## 3. Checklist: what a tick-exact replay depends on

| Dependency | Rule | What happened without it |
|---|---|---|
| **Start machine** | Start from the recorded state; compare the machine before the first tick; a mismatch is a hard failure | A printed-only warning let wrong replays through |
| **Inputs at vsyncs** | Replay the logged pad as a timeline indexed by vsync, entries only on change | |
| **The shift** | The log's record of a pad and the vsync the game read it at differ by a fixed offset that depends on the input source. Measure it (section 4) and store it in `verify.json` | Every stick reached the port one tick early; heading ran one turn step ahead |
| **Only one controller writer** | Replays (and scripted takes) launch with all host input sources off and every pad binding empty | A held key read as released for one tick, at a different place each replay |
| **Block mode** | Record the block-shape mode with the take; replay in the same | Takes recorded before a timing change replay only in the compatibility mode |
| **Same stop probes** | The tick PC and any stop probe armed in the take are armed in the replay | Different block shapes -> cycle drift |
| **Renderer and VU1 thread** | Record them; replay with the take's renderer when a software replay differs; MTVU off | A late area replayed exact only under the take's renderer (EE RAM buffer order, IOP timestamps; nothing visible) |
| **Memory card** | Replay from a scratch copy of `card_start.ps2`; re-schedule logged re-seats | Saves that fail or succeed differently |
| **Fixed RTC** | Every cold boot uses one fixed clock | Boots that differ by the host's time |
| **The base ini** | One base `PCSX2.ini` per project (`[emulator] ini`); record it with the take. Settings that change emulation (EE/VU rounding and clamping, the VU1 thread, cycle rate) come from it and are part of "the same machine" (**tool**, the fork's `SETUP.md`). The minimal ini the fork generates when none is given has not been run with a game | Two captures taken on different inis are captures of two machines |
| **One pad port in the log** | The input log records one port (the timeline's, else port 0) (**tool**, the fork's `ROADMAP.md`). A take that needs two controllers must record the second port itself | A replay that silently drops the second player |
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
- Port-side inputs derived from per-tick rows: a pad seen in the game's pad block at
  tick k was an input at frame k - (pad latency). Keep that constant in the config.
- A take's first pad changes can fall in the previous take's last rows. Stitching must
  carry them over.

## 5. Verify-exact: the acceptance test of every take

1. Record (visible or hidden): input log and tables armed **before** the first tick.
2. End: release the pad, run to the next vsync, record the end machine, save an exact
   state, copy the card.
3. Replay hidden and uncapped from the start state with the logged pad as a timeline.
4. **Exact** = end region hashes and EE cycle equal the recording's.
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
  recording made before it replays only in a compatibility mode. **Record the mode and
  the server version in each take's `start.json`; every launch states the mode
  explicitly; the session refuses to run if the emulator's mode differs from the one
  asked.** A new take may start from an old-mode take's end state (states load and
  continue on either timing).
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
  in place when block mode and card bytes match, else relaunch; check every take's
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
- [ ] Exact states carry pad and card seat; block shapes canonical.
- [ ] Probe: 2 minutes of scripted pad from the title replays exact; shift recorded.
- [ ] Hidden vs visible: byte-equal input logs and end hashes for one segment.
- [ ] Row layout includes RNG state and clocks; movie flag per vsync.
- [ ] Formatted card per chain; re-seat available.
- [ ] Host input sources off and pad binds empty in scripted and replay sessions.
- [ ] Take folders, never-delete list and the tries folder written into the project
      instructions.
- [ ] The port's playback reads the shift and block mode from the take, not constants.

## Sources

- fork (general fork, branch `agent-debug`; documentation only; first distilled from the same docs in the fork's earlier game-named layout, where the entry doc's sections 9, 12 and 14 held this): `agent/docs/DETERMINISM.md`, `agent/docs/SETUP.md`, `agent/docs/ROADMAP.md`
- `<decomp>/docs/PCSX2_FORK.md` (step_ticks, card re-seat, restore-then-run, a person's play), `docs/FULL_RUN_PLAN.md` sections 0, 7, 8, 9, 10, 38, `docs/PIPELINE_PERF.md` section 8, `.claude/skills/orchestrator/SKILL.md` section 8
- `<port>/docs/IOP_STREAM.md` ("Guided takes"), `docs/RAND_ORDER.md`, `CLAUDE.md`
- `<decomp>/tools/record_original_play.py`, `tools/record_guided_run.py`; `<port>/tools/watch_takes.py`, `tools/guided_chain.py`
- project memory: `continuous-runs`, `human-play-recording`, `keep-all-recordings`
