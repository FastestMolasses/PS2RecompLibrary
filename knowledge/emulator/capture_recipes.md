# Capture recipes: getting ground truth out of the original

Use this when you need a specific fact from the running original: a value per tick,
who calls or writes something, the picture or sound of a tick, the exact frame an
input lands on, where two runs part. Each recipe says what to do, why it is exact (or
not), and the symptom that tells you that you got it wrong.

Read first: [session_safety.md](session_safety.md), and [exactness.md](exactness.md)
before a capture is cited as ground truth. Tools: `../../tools/emulator/`
(our Python) around the fork ([debug_fork.md](debug_fork.md)). Command names below are
the fork's protocol commands / our driver's methods (**tool** behaviour); addresses are
**Extermination examples**. A project keeps its own in the game's emulator profile
(`[emulator] profile` in the project config; [debug_fork.md](debug_fork.md) section 5).
The fork's own worked examples, with placeholder addresses, are its
`agent/docs/RECIPES.md`.

## 0. Ground rules for every capture

- **A recording a new project keeps is boot-rooted** (section 19;
  [determinism_and_replay.md](determinism_and_replay.md) section 0): one chain from
  power-on made with the fork's own recording, regenerated after every emulator update.
  The captures below (tables, probes, pictures, sound) start from a state on that chain.
  The recorders under `../../tools/emulator/` make state-rooted takes: the first
  project's legacy path.
- Start from a state **saved by the fork**, given at launch (`statefile`), or from a
  cold boot with a **fixed RTC**. Symptom of a state loaded into a VM that never booted
  the game: divergence about 180 frames later; the load reply carries a warning.
- Set the tick PC to the main-loop top (load the profile, or `set_tick_pc`), then count
  in ticks. Give the profile its `serial` (and `crc`): the fork compares them with the
  running disc and refuses a profile for another game (since 0.6.0; a profile that
  names neither is applied unchecked).
- Arm what you need **while paused**. Stop probes at branch targets (the tick PC,
  function entries) cost no timing since 0.8.0; a stop probe at a PC a path runs
  through (flagged in the arming reply since 0.10.0), a v1 breakpoint and a memwatch
  still do, so arm the same ones in runs you compare, and no memwatch at all
  ([determinism_and_replay.md](determinism_and_replay.md) section 13,
  [exactness.md](exactness.md) section 3).
- **Ground truth is captured under the reference configuration with the software
  renderer** (**tool**, 0.10.0): `hello.emulator.reference_config` says whether the
  instance runs it, `config` lists every deviation. Speed hacks, clamp and round modes,
  game fixes and the BIOS are part of the machine ([exactness.md](exactness.md)
  section 4).
- **Where output lands** (**tool**, since 0.7.0): the emulator writes only under the
  instance's write root, which lives under the **keep root**
  (`<keep root>/<session id>/<instance>/`) and is never deleted by a tool. Give paths
  relative to the root; take the root from the client (`Instance.root`, the launch
  reply; our driver's `ForkSession.root`) and never build it by hand. Name a durable
  keep root once per project (`[emulator] keep_root`, exported as `PCSX2_AGENT_KEEP`):
  the default one is in the temp folder, which the system clears. Tools then move
  finished files into the project's `build/<task>/` (ignored).
- Record with every capture: emulator build (`server_version`), the timing model
  (`hello.emulator.timing_model`: block mode and probe-block shape), the configuration
  fingerprint (`hello.emulator.config_fingerprint`, 0.10.0+), renderer, MTVU, source
  state + its hash, the tick and vsync, **both cycle counts**, the game's frame index
  and field. The fork's own recordings carry the configuration by themselves (a frame
  store's `run.json`, a `.json` beside a saved state or an input log).
- Before a long capture ask `capture_start {dry_run: true}`: it reports free space, the
  estimate for `max_frames` and how many frames fit, and starts nothing
  ([session_safety.md](session_safety.md) section 9).
- A capture is evidence for *that* tick and phase only. Say which.

## 1. Step exactly one game frame

Do: one `step_ticks {ticks:1, pad, reads}` per frame (driver: `ForkSession.step(n,
buttons=, lx=, ly=)`); after each step check the game's main-loop counter advanced by
exactly 1.

Why: stops at a block-start PC (a loop top) are exact; the counter check catches a
wrong tick PC and skipped frames.

Gotchas:

- **A state saved at the loop top loads with the PC on the tick PC**, and the first
  "run one tick" stops at once without executing (its `ee_cycle` equals the previous
  stop). That stop is not a frame: run again once; twice is an error. (Our driver and
  `test_pcsx2_session_fork.py` encode this.)
- **Movies and some loads run inside one main-loop iteration** (the tick stops
  advancing for 80 to 260 s of host time on the legacy emulator). Run through them by
  vsyncs, raise step/socket timeouts, and do not treat it as a hang.
- A cold boot must not get an ELF override (it left the EE in the kernel); a state
  load does get it.
- Symptom "frame step skipped": the counter moved by 0 or 2. Stop; never paper over.

## 2. Per-tick tables of game words

Two ways:

1. **Watch table** (inside the emulator, no round trips): `table_add {name, path,
   trigger: "tick" | "vsync" | a PC, spans: [{name, src, addr, len}]}`. Rows are
   fixed-size; map them with numpy. Use trigger `tick` for game state, `vsync` for
   things that change inside a tick (a movie flag), a PC for "value at this point of
   the frame". No observer effect.
2. **Sampler** (client side, closed loop): one batched read of named spans per tick
   (`route_capture.Sampler`), counter span first and last; a row is kept only if both
   agree (retry up to 5 times).

Choose (1) for recording, (2) when a controller must react to the values.

Design the row once and reuse it everywhere (**Extermination example** of a per-tick
row: pad block, player position, main-loop counter, area/sub/entry bytes, load gate,
script selectors, first task record, heading, RNG state, world clock; plus a per-vsync
movie flag). Include the **RNG state and every clock** from the start: comparisons
without them missed a one-update offset for a day.

Keep wall-clock data out of rows (slow ticks go in the meta).

## 3. Measure pad input latency (do this first on a new game)

Do: from a state with free control, set a button before step N and watch the game's
*processed* pad block per tick; note the first row that shows it. Repeat for a stick.
Record the result in the profile (`memory.pad`, `pad.latency_ticks`). The fork's
`profile discover` runs this experiment itself (two buttons held and released from a
checkpoint) and proposes the word, its role and the latency
([debug_fork.md](debug_fork.md) section 5.3); check its answer in gameplay and after a
state load. The profile's number is counted the fork's way: ticks, counting the one
that set the pad, until the named word shows the button.

- **Extermination example**: a pad set before step N first appears in the processed
  block after step N+2 (libpad latency of two iterations). Counted in rows where row f
  is the state after f steps, an input set at row f shows at row f+3. The project's
  docs also said "two frames later". All three are one fact: the processed block
  shows a new pad state **after the third main-loop step that follows the set**
  (the driver calls the first step after the set N, so the third is N+2; "two
  frames" counts the delay past the first step that runs with the new state). Write
  down which convention each tool uses, and say which is meant when exporting a script.
  The fork's discovery measured **3** ticks for the processed word by its counting and 2
  for an earlier raw controller word: the same fact again, and a fourth reason to name
  the word a latency belongs to.
- Every input source applies at a **vsync start** (**tool**). With `step_ticks` the
  pad rides the step request and reaches the controller at that step's first vsync.
- The reply's `pad.now` is what the controller holds at the stop. If it differs from
  what you sent, something else wrote the controller: fail the try (section 14).
- **Same-tick input** (needed to compare with a port tick for tick): add a persistent
  stop probe at the main loop's return from its input step (find the call in the
  user's ELF) and write the processed pad block there. Raw-pad readers (a movie skip)
  still see the raw latency.
- **Pad read dropouts** (measured on both emulators): on rare frames the game's pad
  read returns nothing for one tick (held 0, sticks neutral), then reads again with a
  fresh press edge. On the fork they were not repeatable between runs. When
  re-recording an older capture that contains one, send a neutral pad on that frame;
  count an unexpected one as "left the path" and re-run.
- A session's first input after a state load could land 1 to 5 frames late on the
  legacy emulator. The fork starts paused on the saved tick, so this does not occur.

More on the game side: [../ps2/pad_input.md](../ps2/pad_input.md).

## 4. Log probes: who calls what, with what

- **Coverage**: `probe_add {pcs|names, kind:"count"}`, run, `probe_list {hit_only}`.
  Hits, first vsync, first tick per function. Inline: no observer effect at 1,200
  probes. This is the original-side twin of a port's function census.
- **Call log**: `kind:"log", path` writes 64-byte records (pc, ra, argument registers,
  vsync, tick). Use for call order, callers of an RNG, arguments of a loader.
- **Return values**: probe the return site (the caller's `ra`), not the callee's last
  instruction. Probes never fire on a branch delay slot: the add reply lists such PCs;
  probe the branch or its target.
- On a recorded take: `guided_take_probe.py <take> <vsyncs> <out> --pcs ... --table ...`
  replays a kept take hidden, exactly as its verify does, with log probes and a table.
  First tool to reach for when a port diverges on a known tick: "tabulate every word
  the original reads there".

## 5. Who writes a variable

`memwatch_add {start, len, access:"w"}`, run a **short** window, read the log (pc,
symbol, ra, old, new, vsync, tick), remove.

- Slows the run and changes its timing while armed, even log-only on bytes that are
  never written (**measured**, 0.10.0: 2 to 5 EE cycles at the first vsync, then another
  path): never armed during a recording you will compare.
- A change in memory with no memwatch record was written by DMA.
- EE only. For IOP-side writers, compare frame-store contents.
- Watch the game's own words. Addresses below the game's load address are the BIOS
  kernel's RAM (before 0.8.0 a log-only watch there stopped the run with reason
  `breakpoint` and logged nothing).

## 6. Snapshot with the displayed field

Driver: `ForkSession.snapshot(dir)` writes an exact state, EE RAM, GS memory,
scratchpad, the displayed field as PNG, and a JSON with the main-loop counter, the
game's vsync counter, frame index, field, the field's size / PSM / hash / renderer and
an EE RAM hash.

- Software renderer or the picture is absent (section 9).
- **Check that a snapshot resumes**: open a new session on it and step 2 frames. The
  legacy flow needed up to 4 re-captures with 23 more idle ticks each; with fork
  states saved at the tick stop it resumes first time, but keep the check.
- The driver re-hashes the source state on close; a changed source is an error.

## 7. Named save states and their manifest

Do: keep every state tools start from in one folder with a `manifest.json`: key and
aliases, file, how it was reached, source, emulator build and state version, counter,
SHA-256, a game-state fingerprint, the frame-index/field phase, and (if it replaces an
older state) the byte score against it. Resolve states by key through one function;
asking for a generation that does not exist raises instead of falling back (a silent
fallback captures the wrong buffer).

Regenerating a state in a new emulator build (`fork_states.py`, reference):

- Cold boot, fixed RTC; every input lands on a fixed tick, so the boot is repeatable.
- **Match the game point by state, never by counter**: score = number of differing
  bytes over named spans (task slots, fade, selectors, player, camera, UI, area bytes,
  story/inventory bytes, the actors that matter). Mask clocks; score the RNG state and
  the player clock **separately** so a state one update away cannot score 0.
- Two passes: pass 1 records the score per tick, pass 2 replays and saves at the best
  ticks.
- Title driver: press only when the fade word is clear, at fixed ticks, release on a
  fixed phase.
- `verify`: load each state, live spans equal the file, counter equal, two steps
  advance the counter by one each.
- Output files written atomically (tmp + replace).

Hand-saved states (hotkey) sit mid-iteration, at the vsync wait: the iteration's
logic has run, the counter increment and frame-index toggle have not. A session that
loads one first finishes that iteration. Know which kind you have (read the saved PC).

What the machine is in the middle of at a stop (a disc read in flight, the IPU, a card
access, voices): `activity` (**tool**, 0.11.0), read-only. A state saved there restores
exactly ([exactness.md](exactness.md) section 3); record it in the manifest anyway, so a
reader knows a state sits inside a load or a movie.

## 8. Find where two runs diverge

- Capture both the same way, hash-only (`capture_start {contents:false,
  state_every:0}`), then `store diverge {other, align}`: first frame, regions, pages,
  bytes. Since 0.10.0 it compares the IOP cycle too and reports `same_length`: only the
  common prefix is compared, so a store that ended early is not "no divergence".
- **Equal hashes are not equal machines**: compare `ee_cycle` and `iop_cycle` beside
  every hash. Compare a store with a store and a stop with a stop (a store's record is
  taken before the vsync's interrupt bits are raised), and never two state files byte
  for byte ([exactness.md](exactness.md) section 2).
- For A/B of a change: `checkpoint_save`, run variant A with a hash log,
  `checkpoint_restore`, run variant B, diverge.
- For "which value, when": `store history {addr, size}` (every change with its frame)
  and `first_where {addr, op, value}`.
- Between a recording and a re-run of its code: compare **row by row by main-loop
  counter**, stop at the first tick whose position differs (`backfill`).
- Between emulator builds or between original and port: align **by game state**, not
  by counter or row index. The source tool compared at equal row index first, then
  aligned with a sequence matcher over row fingerprints where extra rows repeating the
  previous row count as a "hold" (a wait or load), and reported the end RNG state and
  how many calls apart it was.
- Exclude time keys from equality (counters, vsync, frame index, field, counters
  inside the pad block); compare them separately as phase.

## 9. Capture the picture of a tick

What to capture: the **field** the game displayed, at native size (**Extermination
example**: 512x224 interlaced fields shown as 448 lines), not the host presentation.

- `gs_field` reads the displayed CRTC rectangle from GS memory with the display
  registers; `capture_start {fields:true}` stores one per vsync (about 8 KB each).
- **Which tick shows what** (**Extermination example**; derive it for your game): the
  field built by tick t is drawn during iteration t+1. At loop top t+2 the display
  register names the buffer that holds it; at loop top t+3 that buffer is the drawing
  context's frame buffer again, its late writes (letterbox bands) have landed and
  nothing has drawn into it yet: read it there.
- Record with every captured field: the game's frame index (which buffer), the field
  (which half line), the draw offset it was drawn with. Two runs show the same pixels
  only on the same tick **and** the same phase.
- Software renderer, MTVU off, read at loop tops ([session_safety.md](session_safety.md)
  section 6). With a hardware renderer a field or VRAM read is approximate **and changes
  the GS's state** for what follows (**measured**, 0.10.0, one game); since 0.11.0 such
  a reply carries `renderer_warning`: treat one in a capture's log as a failed capture.
- A hitch on the host (one iteration spanning 17 to 22 vsyncs) flips the field phase
  of everything after it; that was the cause of every "renderer difference" between
  two emulator builds except a handful of real pixels.
- To land a capture on a wanted phase: shift a deterministic input (the title press
  delay) by d ticks and scan; do not use host-timed inputs.

Rules and formats: [../ps2/display_and_fields.md](../ps2/display_and_fields.md),
[../ps2/gs_conformance_method.md](../ps2/gs_conformance_method.md), tools in
`../../tools/gs/`.

## 10. Record sound aligned to emulated time

`audio_tap {path}` -> WAV at exactly 48 kHz of emulated time (800.8 samples per NTSC
field) plus a marks file with the sample index at every vsync.

- At every logged tick, store the tap's sample count in the row; cut the WAV to the
  logged span. Frame F's audio starts at `marks[F]`.
- A capture that starts at a state load: the tap's sample 0 is one vsync late and the
  first field is black. For multi-part captures run a 3-vsync tail into the next part
  and prove the join byte for byte ([video_compare.md](video_compare.md)).
- Silent WAV? Check with `audio analyze` over a longer window before suspecting the tap.

Details: [../ps2/spu2_audio.md](../ps2/spu2_audio.md).

## 11. Disc-drive timing per read ("drive replay")

Why: a port that answers the disc at host speed plays loads and streamed voices on
other ticks than the original. A model with one seek time per distance class was not
enough (the original gave 6 or 7 busy polls with no pattern; one beat diverged at row
957 from that alone). For tick-exact *comparison* (not for the shipped game) record
the original's busy time per read and serve it in the port behind a developer switch.

Do (`port_side_reference/record_drive_replay_guided.py`):

1. Replay a kept take exactly (its own start state, pad log, card events).
2. One extra watch table with the take's own trigger samples the main-loop counter,
   the stream sequencer's state block and its lane records.
3. A read is *issued* where the sequencer's phase steps into "reading"; its duration
   is the following samples still reading on that lane, ending at the lane's done
   mark. Omit breaks and reads still in flight; sample 40 ticks past the take's end.
4. Table lines: `counter sector count fields`. **Key on the counter of the tick that
   issued the read** (keyed one tick later, 2,115 of 2,321 reads were served off their
   tick; keyed on the issuing tick, 238).
5. The replay must end on the take's recorded machine, else the table is written with
   a `.diverged` suffix that no tool reads.
6. Optional inline log probes on the loader's read entry and poll return give
   per-file busy polls; probes on sound-bank transfers give their answer order.

Keep raw tables so the rule can be re-derived without the emulator. Mid-frame
breakpoints shift emulated disc timing: unperturbed frame counts come from boundary
reads or inline probes only (`load_wait_probe.py` has both modes for comparison).

Disc timing also differs **between emulator builds** (streaming reads 26 frames later,
module loads 8 to 9 frames longer in the source project): timing only, same code on
same data. Rows whose only difference is a read gate or a loader fade are this effect.

Game side: [../ps2/iop_and_disc_streams.md](../ps2/iop_and_disc_streams.md).

## 12. RNG order and state ("rand replay")

Why: one generator feeds everything; one extra or missing call shifts every later
random decision. The original's own call order can be run-dependent (two New Game runs
agreed call for call for about 689 calls, then differed in caller order), so compare
in windows aligned on markers, not one long open-loop sequence.

- **Every call**: an inline log probe on the generator's return logs caller `ra` and
  result. Step the generator's recurrence from a known state and assert each logged
  result is the next state (catches a missed call).
- **Anchors** (`record_rand_replay.py`): the state word just before a named anchor
  call (the first draw after each area entry), as `key statehex` lines; a test harness
  sets the port's state at the same anchor.
- **Per tick** (`record_beat_rands.py`, and the `rand` column of every take): the
  state at each tick's loop top. The state after row r belongs to script frame r+1.
  A port playback that follows the column keeps enemy decisions on the recording even
  where one of its cutscenes ends a tick early.
- Do the same for any **world clock** timers read (`take_clock.py` back-fills it).

## 13. Start points without a continuous run (start cards, mid-route beats)

Prefer a continuous chain from New Game. When a test must start mid-game:

- Go through the game's **real load path**: run the original save writer over a
  recording's RAM (in the instruction oracle, with a host card layer), prove the port's
  writer produces the same bytes, read the card back with both loaders
  (`port_side_reference/build_start_saves.py`).
- A "constructed" start (a real end state plus a listed byte delta) must be labelled
  as constructed with every changed byte traced to a definition.
- A loaded game is **not** the recording's machine: arrival scripts rerun, objects
  whose kill bits are not saved respawn. So a beat run from a card is checked by
  outcome (no fail-stop, end progress block equal except clock/load-owned bytes, end
  position within a radius), not row by row (`mid_route_beats.py`). To compare rows,
  start one card at a quiet point and play several consecutive takes without reload
  (`guided_chain.py`).
- A take's end state unpacked offline is a ready capture folder
  (`capture_from_take.py`); it may be mid-load, so consumers must check.

## 14. Transport errors are not game answers

- A host timeout, a dropped socket or a stop reason other than the one requested is a
  **transport error**: its own exception type deriving from `BaseException`, so no
  beat's `except Exception` / `except TimeoutError` can read it as "condition not
  reached". Cost before this rule: replays that differed only under host load, and
  wait searches whose answers changed.
- **Busy is not gone** (**tool**, fork 0.7.0; [session_safety.md](session_safety.md)
  section 11). Busy (`EmulatorBusy`; our `EmulatorBusyError`): the emulator is alive and
  a run command goes on inside it; wait for it with `run_wait {run_seq}` or end it with
  `halt`, and never send the command again blindly. Gone (`EmulatorGone`; our
  `EmulatorGoneError`): the session is over; read the cause in the error, relaunch, and
  never retry on the dead session. A retry wrapper relaunches only on gone.
- After a timeout, close and reopen the socket: a late reply must never be read as the
  next answer (the fork's client does this itself since 0.7.0).
- Record the pad as "sent" only after the send returned.
- A replay whose **start machine** differs from the recording is a hard failure, not a
  printed warning.
- Under heavy host load a read once took over 5 s; socket timeouts of 60 s are not
  excessive. A tick inside a movie needs hundreds of seconds.
- Keep at most one emulator per core you can spare; stagger heavy test sweeps.

## 15. PINE read alignment (if you still use PINE)

- Reads must start **32-bit aligned** with a length that is a multiple of 4: read the
  word and slice the byte. Tools written but never run fail on this first.
- At most 0x4000 bytes per request in the source driver.
- PINE reads are not synchronised with the EE while it runs: sample only while paused,
  or read the counter before and after.
- Newer upstream PINE refuses MMIO pages (hardware registers read 0): use the fork's
  side-effect-free read of the hardware-register region.
- Prefer reads inside the step request; they are taken at the stop.

## 16. Re-recording an older emulator's captures tick for tick

Only when references recorded on an old build must be reproduced on a new one:

- Replay each beat's **lead-in** (the frames the old session ran free between load and
  row 0) and its retry tail; correct by one frame for sources saved at the vsync wait.
- Record frame index, field and game vsync counter in every row, and report the phase
  against the old rows.
- A pinned counter value from the old chain must be re-expressed as a distance from a
  known event, or it times out.
- Re-run a beat that leaves the old path, up to N attempts; an identical rerun means
  the difference is the new build's own; keep the closest and list all attempts.
- Open-loop replay of recorded pad values did not reproduce a route beat on the legacy
  emulator: re-run the beat's own closed-loop function and align on an event anchor.
- Compare a re-recorded set with the old trace before relying on it; a run that shared
  the host with a parallel build once left the path at frame 16 for no found cause.

## 17. The fork's open gaps (client side)

**Tool** behaviour the fork lists as open in its `ROADMAP.md` at version 0.11.0. Each
needs a habit on the client side until it is fixed.

| Gap | What goes wrong | Do |
|---|---|---|
| `pad_set` and `pad_press` drive one pad slot at a time | a hold on a second controller needs another command | `step_ticks {pads: {"0": {...}, "1": {...}}}` (0.11.0) holds several slots in one step; `input_timeline {ports}` for scripted input; launch with `pads: 2` (PCSX2's default is one controller, in port 1) |
| Analog button pressure is not in input records | a replay presses fully; a host controller's partial pressure is not reproduced | record takes with digital presses, or prove the game ignores pressure |
| Controllers on multitap slots | slots 2..7 are recorded and replayed but the launcher only sets one or two controllers | give the multitap slots through `ini_overrides` |
| A memory write at a PC inside the one-request tick | `step_ticks` does pad + run + reads + hashes only | `run {until: {pc}}`, `mem_write`, `run` (three requests) |
| IOP memwatch | memwatches are EE only | compare frame-store contents, or an IOP stop probe at the writer (exact since 0.8.0) |
| A stop probe at a PC a path runs through | that path's block ends there while the probe is armed (**measured** 0 to 1 EE cycle of drift, the same in every run with the probe; the arming reply flags it: `path_may_run_through`, `run_through_pcs`). An exact stop inside a block is designed in the fork's `ROADMAP.md`, not built | choose branch targets; otherwise arm the same probes in every run you compare |
| v1 breakpoints and memwatches | compiled as upstream compiles them: they split blocks while armed | use probes; arm memwatches for short windows; remove both before a run you compare |
| Save states across PCSX2 versions | refused; `pcsx2_state {action: "info"}` tells before loading | root recordings at power-on and regenerate their states on the new build (section 19); a state with no inputs leading to it loads only in the build that saved it |
| A state of another game | `pcsx2_state {action: "info"}` names the file's game and the MCP `load` action refuses another game's state; the engine's own `state_load` and a launch with a state file do not check | ask `info` first when a state comes from elsewhere |
| A project's own per-tick pad scripts | they are not a boot-rooted recording: no input log from power-on, no regeneration | record one boot-rooted take that reaches the first take's start ([determinism_and_replay.md](determinism_and_replay.md) section 14) |
| A single output file written to an existing path | overwritten without a question (only a capture folder is refused when not empty) | new names per run |
| `profile discover` on a second game | right in three states of the one commercial game it is scored on (tick PC, both counters, the game's pad word and latency); untested on a second game, a 30 fps game, a threaded game, a loop per mode (the fork's `PROFILES.md` has the current state) | a draft, then `profile verify`, then by hand what verify cannot decide: [debug_fork.md](debug_fork.md) section 5.3 |
| A state load within 300 vsyncs after the game wrote a memory card | upstream refuses it ("The memory card is busy"; the fork's reading of the code, **not measured**); a state does not carry the card image | `activity` shows `memcard.busy`: run on until it clears; keep the card file with the state |
| The Null renderer | aborts on this base at the first primitive with coverage alpha | the software renderer, presentation off |
| A second Python thread on `Instance.client()` | it shares one connection and waits for the other thread's `run` | `Instance.new_client()`, or an `async` run and `run_wait` |

Closed, so stop working around them: cleaning commands deleting captures and scratch
folders piling up (0.7.0: [session_safety.md](session_safety.md) section 5); no check of
the profile against the running disc (0.6.0); a one-port input log (0.6.0); relative
paths on an attached instance (0.6.0: they resolve against the root the instance
reports); a 20 GiB free-disk floor for every capture (0.7.0: 2 GiB and an estimate);
finding a profile's values by hand only (0.9.0: `profile discover`); recordings that
did not say which configuration made them (0.10.0); one pad slot per `step_ticks`,
state files that differed between processes (0.11.0).

## 18. Replay a recorded input log

Do (**tool**, the fork's `RECIPES.md`): record with `input_log {on, path}` and keep
**both** files it writes, `path` (32-byte records of one port) and `path.ports` (every
pad slot; fork 0.6.0+). Replay from the recording's start state:

- Python: `log = pcsx2dbg.inputs.read_log(path)`, `r = pcsx2dbg.inputs.replay(client, log)`,
  then `run {until: {vsyncs: r["vsyncs"]}}` and compare `hash_regions` with the take's
  end hash. Our driver: `read_input_log(path)` and `replay_input_log(client, path)`.
- MCP: `pcsx2_input {action: "replay", path}` (the reply has `vsyncs`), `pcsx2_run`,
  `pcsx2_hash_regions`. `pcsx2_input {action: "log_info", path}` summarises a log.
- `replay` uploads one timeline track per recorded pad slot, schedules a `card_reseat`
  for every marked record, and **selects the recording's timing model first** (a log
  that does not name one was made before 0.8.0 and gets split probe blocks;
  `timing: "keep"` leaves the instance alone). The reply's `timing` says what was chosen.
- A log made by an engine before 0.6.0 (one file, one port) replays unchanged.
- Same machine otherwise: the configuration (since 0.10.0 `replay` returns `config`,
  the recorded-against-live comparison naming the keys that differ), the card the take
  started with. Confirm every replay by its end hash **and cycle counts**: the log holds
  no end hash of its own.
- Record k is the pad applied at the (k+1)-th vsync start after the log began, and
  `replay` puts it back there: from the same paused start nothing is added or
  subtracted. Host controller input is the untested case
  ([determinism_and_replay.md](determinism_and_replay.md) section 4).
- Do not parse the records by hand in a new tool: the reader handles both formats and
  the header's sizes.

## 19. A recording that outlives the emulator version (the default for a new project)

Do (**tool**, 0.10.0; the fork's `RECIPES.md` section 15): launch paused at power-on
(`pcsx2_launch {boot_recording: true}`, or `recording.boot_config(...)` in Python),
`record_start`, play (timelines, `step_ticks`, runs), `record_state {name}` for
accelerators, `record_take` to start the next take, `record_stop`; move the folder to
where the project keeps recordings. After an emulator update, or to check a build:
`regenerate {recording, out, app, alignment}` replays it there from power-on, saves every
state again and writes a report with a verdict (`identical`, `timing-only`,
`game-visible`).

A later take in another process starts from the last take's end state with
`Recorder.resume` (same recipe); the chain still regenerates from power-on in one pass.
Regenerate once on the recording build as the first proof, and again after every
emulator update. The cost: a replay from boot is as long as the chain (free running,
about 4.6 times real time at best); states along it serve everything else.

Why and what each alignment proves, the measured result across two upstream bases, and
what a project with state-rooted takes must do:
[determinism_and_replay.md](determinism_and_replay.md) sections 0 and 14. Symptom that
you needed it: an emulator update after which no state loads and no take replays.

## 20. Small capture facts from the 2026-12 comparison lanes

- Pad: a pad set before tick n is read by the game in tick n+2; a constructed memory write shows
  on the original's row f+3.
- A capture's own writes must go through a table with no silent size limit; unaligned reads are
  refused by pcsx2-agent (read the word, take the byte); PINE reads must be 4-byte aligned.
- A PC-triggered table (argument registers plus fixed spans) on the game's rand() or on a core
  function is an exact per-call trace with no observer effect; log at the function every path
  reaches, not an adapter.
- A GS dump taken from loop top R+1 replays to the port's frame R+2; check FRAME and buffer parity
  before trusting a split; force the software renderer whenever a job reads GS memory.
- For sound, record the RPC command queue, the driver's status block per wake, the tap and SPU
  RAM; for "which sounds are missing" capture whole id ranges.
- A watch file has a size cap and the first watch's path holds every watch's records.
- Never let a scouting run write into a kept capture's folder.
- Capture designs that keep products exact and leave a sub-ulp residue per pixel let each row's
  reading name a GS value to an ulp ([../ps2/gs_exact.md](../ps2/gs_exact.md) section 11b).

## Sources

- `<decomp>/docs/PCSX2_FORK.md` (step_ticks, fork states, phase lock, correction, pixel references, lanes, pad dropouts, disc timing), `docs/PCSX2_TESTING.md`, `docs/CAPTURES_C7.md` (reproducibility, conclusions), `docs/CAPTURES_AUDIO.md`, `docs/VIDEO_COMPARE.md` (fork path, limits), `docs/PIPELINE_PERF.md` section 8, `.claude/skills/orchestrator/SKILL.md` section 8
- fork (general fork, branch `agent-debug`, at version 0.11.0; documentation only; first distilled from the same docs in the fork's earlier game-named layout, where the entry doc's sections 8 to 15 held the recipes): fork `agent/docs/RECIPES.md`, fork `agent/docs/DETERMINISM.md`, fork `agent/docs/AGENT_GUIDE.md`, fork `agent/docs/TROUBLESHOOTING.md`, fork `agent/docs/ROADMAP.md`, fork `agent/docs/SAFETY.md`, fork `agent/docs/PROFILES.md`, fork `agent/docs/API.md`, fork `agent/docs/FORMATS.md`, fork `agent/docs/EXACTNESS.md`
- decomp `config/pcsx2-agent-profile.json` (the pad latency counted the fork's way)
- `<port>/docs/IOP_STREAM.md` ("Guided takes"), `docs/RAND_ORDER.md`
- `<decomp>/tools/{pcsx2_session,fork_states,route_capture,guided_take_probe,load_wait_probe}.py`; `<port>/tools/{record_drive_replay,record_drive_replay_guided,record_rand_replay,record_beat_rands,take_clock,build_start_saves,mid_route_beats,guided_chain,capture_from_take}.py`
