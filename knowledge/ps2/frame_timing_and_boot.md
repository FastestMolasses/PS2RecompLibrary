# Frame timing and boot: the tick, the main loop, and the path from power-on to control

Use this when you reproduce a PS2 game's main loop natively: which clock the game's
logic counts, what the vblank handler does, how to measure the per-frame call order
of the original, how to pace the port, and how the cold boot, the startup screens,
the title, New Game and the load screens are driven by the game's own code. It also
says which timing comes from code (reproduce it) and which from hardware (do not, by
default).

Claim labels: **[HW]** PS2 hardware/SDK fact (public, or measured as stated),
**[PCSX2]** emulator behaviour, **[Conv]** project convention, **[Meas]** measured in
the source project, **[Ex]** Extermination example. **unverified** marks open items.

Related: fields, the buffer index and presentation,
[display_and_fields.md](display_and_fields.md); movies,
[movie_playback.md](movie_playback.md); the IOP's clock and disc timing,
[iop_and_disc_streams.md](iop_and_disc_streams.md); the pad read and input latency,
[pad_input.md](pad_input.md); the card check in the boot,
[memory_card_and_saves.md](memory_card_and_saves.md); the loader task,
[overlays_and_module_loading.md](overlays_and_module_loading.md); the port's loop
structure, [../recomp/architecture.md](../recomp/architecture.md).

---

## 1. The rule

**The game's clock is the vblank count, and the port delivers exactly one vblank per
loop step.** Everything the logic times (countdowns, fades, animation steps, the
sound driver's field work, streaming) is counted in vblanks or in main-loop
iterations. Reproduce those counts exactly. Do not reproduce how long the hardware
took between them.

- **[HW] NTSC vblank rate is 59.94 Hz** (60/1.001; a field every 16.68335 ms). A
  field at 48 kHz is 800.8 sample frames, so sound producers render 800 or 801 frames
  per field (field n's samples end at floor((n + 1) * 800.8)). PAL: 50 Hz and 960
  frames; the source project was NTSC only (**unverified** on PAL).
- **[Conv] The tick is not an option.** A profile may present at a higher display
  rate, but logic and streamed audio stay at the field rate.
- **[Conv] The port never skips or doubles a logic tick.** If the host is too slow,
  the game runs slower, as the original's loop would; frames are not dropped. A late
  tick resets the deadline instead of bursting to catch up.

Symptom that sends you here: sound drifting against the picture; a cutscene that is
one frame short; a comparison that matches for a while and then is off by one tick
after a load, a movie or a menu.

---

## 2. Anatomy of a PS2 main loop (pattern, with the example)

Typical shape **[Ex]** (one SDK-era engine; yours will differ in the steps, not in
the kind):

| Phase | What happens | What it is for a port |
|---|---|---|
| Loop top | clear the "vblank seen" flag | host no-op; the next step is the vblank |
| Frame set-up | select the frame's display-list buffers by the buffer index | translate (game-visible state) |
| Pad read | read the pad library's buffer, build held/pressed/repeat words | translate; boundary = the raw pad buffer |
| Effects before tasks | letterbox state machine | translate |
| Task dispatch | every task slot runs once; the whole world frame happens here | translate (the frame machine) |
| Services after tasks | message service, full-screen fade, sound bookkeeping, rumble countdown | translate, in this order |
| DMA idle check | wait until VIF1/GIF/VU1 are idle; on timeout, reset them | boundary: nothing to do natively (the port has no such stall) |
| Read-back queue | drain queued GS local-to-host reads | translate; the read itself is a renderer boundary |
| Movie arm | only when a request byte is set: play a whole movie, then one extra fade tick | continuation ([movie_playback.md](movie_playback.md)) |
| Vblank wait | poll the flag the interrupt handler sets | the step boundary |
| Display set-up | display environments with the options' screen offset; half-pixel offsets from the field bit; write the display registers | translate; the registers place the picture ([display_and_fields.md](display_and_fields.md)) |
| Cache flush | kernel syscall | boundary: no-op |
| Kick | close the frame's display list and start the DMA | renderer boundary: the port draws and presents here |
| Loop bottom | read the field bit, flip the buffer index, store the field for the next frame, increment the frame counter | translate; order matters (the field is read before the flip) |

- **[Meas]** In the example every traced frame, in every game state, ran the same 18
  call sites in the same order; the movie block and the DMA-timeout block never ran
  in ordinary frames.
- **[Meas]** "Runs every frame" must be measured per step. A frame-anatomy table
  from an early static reading left it unclear that the second fade tick sits inside
  the movie-only block (it does not run twice per ordinary frame), and a design based
  on it assumed the rumble countdown was gated (it runs every frame); the trace
  settled both.
- **[HW/Meas]** Identify kernel stubs by their syscall number against the public EE
  syscall table, not by the splitter's label. **[Ex]** a stub labelled as a DMA
  handler call was FlushCache (syscall 100).
- **[Meas]** A register the loop writes but nothing reads is not behaviour. **[Ex]**
  the loop resets a hardware timer every frame; a static scan found stores only, no
  loads, so the port models nothing.

---

## 3. The vblank handler

**[Ex/Meas]** The handler installed at boot (through the kernel's "add interrupt
handler" call, vblank-start cause) does four things:

1. increments the flag the main loop's wait polls;
2. increments a lifetime vblank counter;
3. latches the GS status register's FIELD bit into a game variable;
4. wakes a higher-priority thread (the sound thread), whose tick therefore runs
   before the main loop resumes.

For a port:

- **[Conv] Run the handler's work at the top of each loop step**, in the same order:
  toggle the field, count the vblank, run the movie's vblank work if a movie holds
  the iteration, run the sound thread's tick and the IOP side's field work
  ([iop_and_disc_streams.md](iop_and_disc_streams.md) "one clock").
- **[HW/Meas] The field alternates at every vblank.** On the example's whole route
  the field equalled the vblank count's low bit on every one of about 13,000 rows.
- **[Meas] The start-up waits for an odd field**, so the first loop top has a fixed
  (buffer index, field) pair. Start the port's field there.
- **[Meas] The relation between the buffer index and the field is not a constant.**
  Outside movies each iteration takes exactly one vblank, so the relation holds;
  a movie takes its own number of vblanks inside one iteration and can leave either
  relation. Model the field as a per-vblank toggle, never as a function of the
  buffer index. Details and the half-line consequence:
  [display_and_fields.md](display_and_fields.md) section 6.
  **Cost:** the fixed-relation shortcut stayed in the frame loop for months and was
  found only when a side-by-side video showed a half-line difference after one
  particular movie [Hist].
- **[Conv] Threads the original had become ordered calls.** The sound thread, the
  CD/stream service thread and the SDK's internal thread are not host threads: each
  runs at the point of the step where the original scheduler would have run it.
  Host threads exist only for the audio device callback and raster workers, and
  neither may touch game state.

---

## 4. Measuring the original's frame order

Do this before designing the port's frame. It settles arguments that reading
cannot.

Method **[Meas]** (emulator recipes: [../emulator/](../emulator/)):

1. Pick situations, not just one frame: idle, moving, movement locked, each cutscene
   mode, the pause/status screen, a load. Use save states of the original.
2. Put a breakpoint (or an inline logging probe) on **every call site** of the
   functions that make up the frame: the main loop, the task dispatcher, the game
   task, the frame machine and its variants, the actor walk, the render chain. Add
   the entries of the frame machine and the return point of its classifier.
3. At each hit record the PC, the callee (the callback register for indirect calls)
   and the "current actor" variable. Stop when the loop top hits again.
4. Trace two or three consecutive frames per situation and check they are identical.
5. Summarize per situation: the state bytes of the frame machine, the classifier
   result, which variant ran, and the list of actor callbacks in walk order.

Rules:

- **[Conv] Align comparisons by machine state, never by frame counter.** The first
  frame after a state load is not deterministic.
- **[Conv] Match actor nodes by (callback, table record), never by node address**:
  slot reuse makes addresses unstable.
- **[Conv] The trace is ground truth for order, counts and addresses; its role labels
  are guesses.**
- **[PCSX2] Breakpoints that pause the EE while GS/VIF continue can create artefacts.**
  **[Ex]** the DMA-timeout reset routines appeared in several breakpoint-heavy census
  runs but in no traced frame, and the constant vblank offset over the route shows no
  stall happened; the working explanation is the pausing itself (**unverified**).
  Prefer inline probes that do not pause.
- **[Meas] Check "one vblank per iteration" on the recordings.** In the example the
  difference between the vblank counter and the frame counter was the same value in
  all route snapshots: no dropped or doubled frame anywhere on the route in the
  emulator. If your game *can* take two vblanks for one iteration under load, that is
  hardware timing, and the policy in section 8 applies.
- A native recorder that writes the same vocabulary lets one comparator read both
  sides (`runtime/core/frame/em_frame_trace.*`).
- **[Meas] The main loop can be missing from a function census** because its entry
  runs once, before any instrumented label; and the splitter may give the loop and
  its interrupt handler one symbol with two entry points. Add both by hand.
- **[Meas] Explain every unlisted byte range between known functions.** **[Ex]** a
  gap in the listing was one padding word plus an SDK movie-decode helper (saturate
  384 halfwords to bytes) reached only from the decoder: classified as an SDK
  boundary with a checked translation that the port does not need live.

---

## 5. Pacing in the port

- **[Conv] The step function never sleeps.** `frame_step()` runs one tick; `run()`
  calls it in a loop and paces. Tests and harnesses call the step directly or run
  unpaced, and compute exactly what a paced run computes.
- **[Conv] Pace with absolute monotonic deadlines**, period 16,683,350 ns; when behind,
  set the deadline to now (no catch-up burst).
- **[Conv] Headless runs are unpaced by default**; windowed runs are paced. One
  variable forces either. Nothing the game computes may depend on host time: host
  clocks appear only in pacing and in timing probes, and state comparisons skip those
  bytes explicitly.
- **[Meas] Windowed presentation must not block the tick.** On a 120 Hz display each
  frame blocked 2 to 5.5 ms waiting for the window's drawable until the present path
  was changed ([../recomp/performance.md](../recomp/performance.md)).
- **[Conv] Audio follows the field clock, not the device clock.** Producers render a
  field's worth of samples when the field happens and hand them to the device through
  lock-free rings; the device callback only drains. An offline pull "through field n"
  gives a WAV in which every producer lands at one position
  ([spu2_audio.md](spu2_audio.md)).
- **[Conv] A timing probe is opt-in and outside the game state**: per step wall time,
  main-thread CPU time, the renderer's cost and the time blocked on the display,
  written to a file with a summary (median, percentiles) at exit.

---

## 6. Boot: from the entry point to the first loop top

**[Ex]** The original's start-up, in order, as a pattern to look for:

1. IOP reset and module loads (sound driver, pad, memory card, CD); a failure hangs
   the game in a self-branch. Port: the service boots; a missing export refuses to
   start with a message.
2. Sound and stream state initialisation; GS and display initialisation with the
   draw buffers' clear colour; the render context; the pad library; the card library.
3. Install the vblank handler.
4. Reset the task table and register the boot task in slot 0.
5. Wait for an odd field, clear the transition, enter the loop.

Port rules:

- **[Conv] Keep the order and keep each call as a named step**, even where the native
  work is nothing, so the census can mark it "boundary" rather than "missing".
- **[Meas] The SDK random generator is never seeded by the game**; its state starts at
  the executable's initialised value. Do not seed it at start-up. Everything that
  draws from it must run in the original order from the first frame, or every later
  random draw shifts ([../recomp/fidelity_method.md](../recomp/fidelity_method.md)).
- **[Conv] Boot before the title is not covered by gameplay captures.** Give it its
  own captures (cold boot to title), and its own row in the census.

---

## 7. Startup screens, title, New Game

The front end is a task-level state machine. Translate it; do not replace it with a
menu of your own.

### 7.1 Startup screens

- **[Ex]** The boot task loads a screen module through the loader task, waits for the
  loader's busy byte, fades in, runs the memory-card check, then shows three fixed
  screens (a warning, the publisher card, the developer logo), each: set a timer, fade
  in while it counts, start the fade-out when it expires, wait for black.
- **[Meas] Count ticks from the code's own comparison.** **[Ex]** the timer is set to
  300 and tested with a post-decrement against zero: 301 drawing ticks, not 300. The
  idle timeout on the title (1200) is 1201 by the same idiom.
- **[Meas] No startup screen reads the pad.** A skip key is a port convenience and
  must be a switch, off in the Original profile.
- **[Meas] Fades are integer state machines.** **[Ex]** level 0..255 stepped by the
  speed argument, four states (clear, revealing, black, covering), completion tested
  after crossing below zero; a speed-4 transition takes 64 updates; normalisation is
  level/255. Two separate machines exist (letterbox bars before the tasks, full-screen
  fade after them); a task's fade request takes effect in the same frame because the
  fade ticks after the dispatch.
- **Pitfall [Hist].** Direction labels in the decompiled fade function's comments were
  reversed relative to what is seen; trust the state writes and arithmetic.
- **Pitfall [Hist].** The first fixed screen was assumed to be a logo; decoding the
  module showed it is the warning screen. Identify screens from the exported art.
- **[Meas] The card check is a real gate.** Without a usable card it prompts; with a
  formatted card and enough free space (or an existing save) it proceeds. Mapping a
  writable host save folder to "formatted card with space" is an explicit native
  storage adaptation; say so ([memory_card_and_saves.md](memory_card_and_saves.md)).

### 7.2 Intro movie and title

- **[Ex/Meas]** The title task requests the intro movie by setting a request byte and
  a selector; the main loop plays it later in the same iteration. The same request is
  made again after choosing New Game. An early finding that "New Game has no movie"
  was wrong: the trace missed the shared request flag. **Cost:** a wrong port start
  until the startup checkpoint was redone.
- **[Meas] Movie skip is gated by the game's own counter**, on held (not pressed)
  buttons, with a different button mask in the title context
  ([movie_playback.md](movie_playback.md)).
- **[Meas] Title menu rules come from the code:** input only when the fade is idle;
  confirm has priority over movement; the cursor clamps (no wrap); any held button
  resets the idle counter; a held button during the idle fade-out cancels it unless
  black was already reached (that check comes first).
- **[Meas]** On timeout the title alternates between the intro movie and an attract
  demo. The attract demo plays recorded pad data shipped on the disc through the
  normal game: a free deterministic recording of the original
  ([pad_input.md](pad_input.md)).
- **Pitfall [Hist].** The title was first drawn as one stretched atlas; the original
  draws a background of four tiles and three option sprites whose texture state
  depends on the cursor. Tie image composition to the original's draw calls.

### 7.3 New Game to first control

- **[Ex]** Title confirm on "New Game" replaces the title task with the game task and
  a flag meaning "new, not loaded"; the game task runs the progress-block reset, then
  a short step machine that requests the New Game movie, commits the first area, and
  hands to the area loader; the next tick is the area build (no world frame); then
  the opening cutscene runs under the frame machine's cutscene variant until the
  opening controller clears the selector: first control.
- **[Meas] Which tick the player presses the button on decides field parity for the
  rest of the level** (the movie is entered on one buffer index or the other). Both
  outcomes are original; test fixtures must press on the tick that reproduces the
  reference recording's parity. **[Ex]** the fixtures press at title tick 15.
- **[Conv] The acceptance test for this path** is one headless run from boot with a
  pad script: New Game, movie skipped by the original skip, the opening, then N ticks
  of held input, comparing the travelled distance and the per-tick log with the
  original's recording. It must finish in seconds and is the gate for every change.
- **[Meas] After a death the original has no separate "continue" screen in the
  example**: it reinstalls the title flow with a "from death" flag (cursor on the
  second entry). A port-invented Continue with its own values was removed.

---

## 8. Loads and load veils: what the code times, what the hardware times

- **[Ex]** An area change is a task-level step machine: at the end of a fade the game
  copies the requested area bytes, starts the loader task, and each tick calls the
  load screen's state machine (the "veil") until the loader's busy byte clears; then
  it ramps the veil down and falls into the area build tick.
- **[Conv] Run the loader task's own steps; remove only the drive's waiting.** The
  number of veil frames is then "as many ticks as the loader's own state steps take"
  at host speed. **[Ex]** the New Game load draws 55 veil frames at host speed; with
  the optional PS2 disc-drive timing switch it takes the recorded number.
- **[Conv] Hardware timing policy** (decided by the project owner; identical in every
  service doc): the original code is the oracle. Reproduce every step the code takes,
  including the field tick. Do not reproduce, by default: disc seek and read time,
  slowdown or hitches, CRT behaviour. A measured hardware timing becomes one optional
  switch, off by default; per-read replay of a recording is comparison-only.
- **[Meas] Loads never change the buffer-index/field relation.** A load of another
  length shifts which tick gets which buffer and half line, both together.
- **[Meas] Iterations that kick no world list still take one vblank and still show a
  picture** (what the display circuit scans, i.e. the last buffer), not black
  ([display_and_fields.md](display_and_fields.md) section 5.2).
- **[PCSX2] Two emulator versions disagreed on load lengths by several frames with
  identical game state** ([iop_and_disc_streams.md](iop_and_disc_streams.md)).
  Neither is the console. When comparing against a recording, either compare by
  events/segments, or replay that recording's per-read timing.
- **[Meas] A one-query difference is a one-tick difference.** **[Ex]** the sound-bank
  upload during the New Game load took 9 calls on the PS2 path and 8 at host speed
  because a status query made in the same call that starts a transfer answers "not
  done yet" on hardware. The decision: answer "not done" at that first query only
  under the drive-timing switch.

---

## 9. Code versus hardware: a checklist of where each timing comes from

| Timing | Source | Port default |
|---|---|---|
| Logic tick, fades, countdowns, animation steps | code counting vblanks/iterations | exact |
| Sound driver tick, stream field work | code on the vblank and on an IOP timer | exact on the field; the timer's phase is a stated model ([spu2_audio.md](spu2_audio.md)) |
| Movie picture cadence, movie start/end fields | code waiting for vblanks of a given field | exact ([movie_playback.md](movie_playback.md)) |
| How many ticks a load takes | loader's own steps + drive time | own steps only; drive time behind a switch |
| When a voiced line starts | request tick + read time + sequencer order | host-speed read; switch for measured drive ([iop_and_disc_streams.md](iop_and_disc_streams.md)) |
| Pad reaching the game | pad library + emulator path | the port reads in the same step; recordings carry the shift ([pad_input.md](pad_input.md)) |
| Frame taking two vblanks under load | hardware speed | not reproduced |
| Interlace flicker, CRT | display hardware | not reproduced (presentation rules in [display_and_fields.md](display_and_fields.md)) |

---

## 10. Pitfalls

- **Deriving the field from the buffer index.** Section 3. Cost: months, found only by
  a video comparison.
- **Fall-through into a world frame on the load tick.** The original's area-build
  state returns without a world frame; a port that draws one is a tick ahead forever.
  Fix it in a step that changes nothing else and re-baseline every frame index
  against the original trace.
- **Running sound on the audio callback.** The sound driver's tick belongs on the
  game thread at the field ([spu2_audio.md](spu2_audio.md)).
- **A movie on its own clock.** One movie took 728,724 loop steps uncapped and stalled
  a batch run for 17 minutes until movies were moved onto the field clock
  ([movie_playback.md](movie_playback.md)).
- **Comparing by frame counter across a state load, a movie or a load.** Use machine
  state, segments or events.
- **Believing a frame-anatomy table written from static reading.** Measure.
- **Seeding the random generator, or drawing from it in a different order during
  boot.** Every later draw differs.
- **A debug start that skips the front end's state.** The game then starts from a
  state the original never has ([../recomp/architecture.md](../recomp/architecture.md)
  section 8).

## 11. Checklist for a new game

- [ ] Find the main loop, the vblank handler and the scheduler; letter the steps.
- [ ] Trace the call order in at least five situations; write the per-step table with
      call site, callee and "every frame / gated by X".
- [ ] Classify each step: translate / hardware no-op / renderer boundary.
- [ ] Record what the handler latches and wakes; list the original threads and where
      each runs in a step.
- [ ] Read the start-up: the first loop top's buffer index and field; whether the
      RNG is seeded.
- [ ] Build the step function with hooks, the field toggle and the per-field hook;
      pacing outside; headless unpaced.
- [ ] Translate the task table and the front-end tasks; export the startup art; check
      timers by their own comparison idiom.
- [ ] Capture cold boot to title and New Game to first control from the original;
      make the headless New Game run the gate.
- [ ] Write the code-versus-hardware table (section 9) for your game before anyone
      "fixes" a timing difference.

## Sources

- Port `docs/MAIN_LOOP_AND_GAP.md`, `docs/ORIGINAL_FRAME_ORDER.md`,
  `docs/SCENE_COORDINATOR_DESIGN.md` (sections 2, 5, 7), `docs/STARTUP.md`
  ("Behavior and verification", "New Game, Continue and music", developer switches),
  `docs/LOAD_VEIL_PARTICLES.md` (intro), `docs/PORT_PROFILES.md`,
  `docs/PERFORMANCE.md` (P2, P18), `CLAUDE.md`; code `src/main.c`,
  `src/game/em_frame.{h,c}`, `em_task.{h,c}`, `em_main_loop_and_gap.{h,c}`.
- Decomp `docs/STARTUP.md`, `docs/FINDINGS.md` ("ENGINE FRAME ANATOMY": the vsync
  handler and "The field D_00810E88 across the main loop, movies and empty lists";
  "AREA TRANSITION LIFECYCLE").
- Project memory `frame-timing-before-video`, `faithful-experience-not-hardware`.
