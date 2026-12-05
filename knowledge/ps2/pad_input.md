# Pad input (DualShock 2) in a native port

Use this when you wire controller and keyboard input into a native port, translate the
game's pad block, drive the original with scripted or recorded pads, or replay
recordings in the port. The single most expensive fact here is the **input latency of
the emulator's pad path (two frames)**, which decides whether a recorded pad lines up
with the port by one tick or not at all.

Related: the per-OS gamepad code and the window/key event layer are in
[../recomp/platforms.md](../recomp/platforms.md); the main loop's steps (pad read, rumble
countdown) are in [frame_timing_and_boot.md](frame_timing_and_boot.md); the instruction
oracle is [../recomp/original_instruction_oracle.md](../recomp/original_instruction_oracle.md);
recording/replay method and evidence grades are in
[../recomp/fidelity_method.md](../recomp/fidelity_method.md); driving the emulator's pad
is in `../emulator/`; movie skip input is in [movie_playback.md](movie_playback.md);
card screens driven by pad are in [memory_card_and_saves.md](memory_card_and_saves.md).

Claim labels: **HW** = public PS2/DualShock fact; **HW (measured)** = measured on the
original in our emulator (how is named); **GAME** = what Extermination's code does
(byte-matched C or instruction oracle), an example; **TOOL** = emulator/tool behaviour;
**CONV** = project convention; **unverified**.

Code: `runtime/include/em_input.h` + `runtime/core/pad/em_input.c` (pad model, keyboard
map, unpack translation; `needs-config`), `runtime/core/pad/em_pad_actuator.{c,h}`
(rumble binding; `reference`), `runtime/core/replay/em_replay.{c,h}` (record/playback;
`reference`), `tools/services/export_pad_tables.py`.

---

## 1. What to do, in order

1. **Find the pad read in the main loop** and the block it fills. Read the unpack
   routine and translate it; do not re-derive buttons and sticks in port code.
2. **Make the platform boundary the pad library's read buffer.** Convert the host pad to
   the raw 8-byte buffer the pad library would return and run the *translated* unpack on
   it. Everything above that buffer is then the game's own logic.
3. **Give the port one outer input layer** with: keyboard map, gamepad overlay, test
   buttons, and one *filter* hook where recording/playback and scripted pads replace the
   pad. Game code never knows which source it was.
4. **Measure the emulator's pad latency once** (section 4) and write it into the project
   config; every capture driver, exported pad script and comparison depends on it.
5. **Prove the unpack against the original** over thousands of real frames (section 3),
   then make every consumer read the block (gait, held, pressed, repeat), never its own
   copy.
6. Rumble: translate the game's request/countdown/stop routines, bind them over the pad
   block, and stop at the pad library's actuator write (section 5).
7. Recording/replay: section 7.

---

## 2. The pad model

### 2.1 What the hardware/library reports

- **HW.** The pad library's read returns a small buffer per port: a status byte (0 =
  ok), a mode byte (0x73 = DualShock analog mode in every capture of ours; other values
  mean digital or pressure mode), two button bytes **active-low**, then four stick bytes:
  right x, right y, left x, left y, centred at 0x80, 0x00 = left/up, 0xFF = right/down.
- **HW.** Button bit order in the two bytes, low byte first: SELECT, L3, R3, START, UP,
  RIGHT, DOWN, LEFT; then L2, R2, L1, R1, TRIANGLE, CIRCLE, CROSS, SQUARE.
- **HW.** The library also reports a connection *state* per port (stable, executing a
  command, disconnected, error...) and a *mode id* (digital pad, DualShock). The game
  runs a small negotiation at connect: read the mode id, ask for analog mode and lock
  it, align the actuators, then read every frame. Names of the state values are in the
  open-source SDK headers (written from memory here: 6 stable, 2 a transient
  "found" state, 0 disconnected, 5 busy, 7 error; mode id 4 digital, 7 DualShock;
  **unverified** against a header at writing; the *values* 6, 2, 0, 5, 7 and 4, 7 are
  what the game's code tests).
- **HW.** A DualShock 2 can also report an 8-bit **pressure** per button, but only after
  the game switches the pad into pressure mode. **GAME:** the captured mode byte is 0x73
  throughout, i.e. this game never enters pressure mode on the recorded route. The
  port's header comments said the engine "reads pressure for the aim-stance bands" until
  its doc audit of 2026-12-05 marked that claim **unverified** in every header (no
  backend reads pressure; mode 0x73 carries no pressure bytes). Check your own
  game's mode negotiation before building pressure support.

### 2.2 The port's pad state (CONV)

`EmPadState { uint16 buttons; float lx, ly, rx, ry; }`:
- `buttons` uses the canonical DualShock bit order above, **active-high** (1 = pressed).
  One function (`em_pad_raw`) turns it into the library's active-low raw buffer.
- Sticks are floats in [-1, 1], -1 = left/up; the raw byte is `0x80 + (int)(v * 128)`
  clamped to 0..255. Recordings store the raw bytes and convert back with
  `(b - 128) / 128`, which round-trips to the same byte.
- A module-level singleton: the game reads one pad. Plain C, no OS calls, unit-testable.

---

## 3. The game's pad block and its translation

**GAME (Extermination example).** One routine, called from the main loop's pad step,
fills a block of game RAM from the raw buffer. Expect the same *kinds* of fields in any
game; the details below are this game's and each one bit somebody.

- **Held / pressed words, byte-swapped.** The block's halfwords are the raw button
  halfword with its two bytes swapped and inverted (so START = 0x0800, UP = 0x1000,
  CROSS = 0x0040). Fields: held, previous held, pressed (`held & ~prev`), previous
  pressed, and a "repeat" word. There is no released word in this game.
  A port that keeps canonical bits must convert at exactly one place.
- **Button configuration masks.** Actions are tested as `pressed & mask`, with the masks
  in a small table that an options routine rewrites for each of three control types. One
  action tests a raw bit directly, bypassing the table (it does not follow the button
  config). Keep the masks canonical in one storage and let the original routine write
  them.
- **Analog path and dead zone.** The left stick's radius `sqrt(dx^2 + dy^2)` (raw units
  around 0x80) is classed into rings at 48 / 88 / 122: ring 0 is the **dead zone**, 1-3
  are walk / jog / run. The ring ("gait") byte is stored in the block; movement code
  latches *that byte*.
- **Stick quantization.** Outside ring 0 the stick bytes are quantized
  (`(v + 2) & 0xFC`, saturating). **Recomputing the ring from the quantized bytes is
  wrong**: a radius just past a ring boundary quantizes into the lower ring.
- **D-pad <-> stick exchange (port 0 only).** In ring 0 a held D-pad is turned into
  full-deflection stick bytes with gait 3. Outside ring 0 the stick is turned into D-pad
  bits (thresholds near the ends of the byte range) that **replace** the real D-pad
  bits. A digital-only pad always takes the D-pad-to-stick path. Menus therefore work
  from the stick and movement from the D-pad without any menu code knowing.
- **Auto-repeat.** The repeat word equals `pressed`, except that a D-pad direction held
  unchanged re-fires after 32 frames and then every 10. It resets whenever the D-pad
  state changes or is empty. Menus read the repeat word.
- **Right stick**: stored raw.
- **Failure path.** If the library's status is not ok the block is left untouched; a
  wrapper clears the six halfwords and re-centres the sticks when the read reports no
  pad.

How it was proven: the original unpack and its callees executed from the user's ELF in
the instruction oracle, with only the pad library's read as a supplied buffer, every
block field compared with the translation over **9,047 real frames** of recorded play;
plus a wiring test for the frame step. "The comparison covers those inputs, not every
possible state": say so.

Port faults this caught or explains:
- a 90-degree error in the stick-to-heading helper (held forward moved the wrong way);
- gait recomputed from quantized bytes (raw 0xB1 is ring 1, its quantized 0xB0 ring 0);
- a port-only "D-pad fallback" in the aim code, redundant with the exchange above and
  with a bug of its own (its UP line tested the x byte);
- consumers holding private copies of the button masks.

### 3.1 The attract demo's recorded pad

**GAME.** The idle title plays gameplay demos driven by **pad records stored on the
disc** (5 bytes per frame: button halfword big-endian active-low, stick x, y, the gait
byte), in a module loaded for the demo. A small routine overwrites the pad block from
record n each frame *after* the real pad was read; the real held word is tested first so
any button exits the demo. The demo seeds `rand()` with a constant and resets the
progress block, so it is self-contained and deterministic.

Use it: it is a **free, original, deterministic input recording**. The port played all
three demos to their ends with 3600 of 3600 records equal to a capture of the original
(pad fed, area, position, heading, fade, `rand()` state, action word). Each of the four
places where the records first differed was a real port bug far from input (a stale
view of the held word, an unread byte in a target filter, an unbound effect, a stale
frame stamp). The record tables are disc data: read them from the loaded module, never
embed them.

---

## 4. Input latency (measured) and why it rules recordings

- **TOOL / HW (measured).** In the emulator, a pad state set through the debug interface
  before main-loop step N first appears in the game's processed pad block **after step
  N + 2**. Measured by setting the pad and reading the block every step; every later
  capture driver relied on it and stayed exact. The pad set is applied at vsync above
  the serial-interface emulation; the
  pad library's read then lags it. (How much of the two frames is the real library's
  behaviour and how much the emulator's is **unverified**; no hardware measurement.)
- **CONV.** The port reads the host pad in the main loop's pad step of the same step:
  zero frames. Never "fix" the port to add latency; shift the *script* instead.
- **Closed-loop capture drivers must think two frames ahead**: a press decided from the
  state at step N acts at N + 2, and its effect on the player shows a row later
  ("three rows after the command" in the recordings). A driver that waits for a state
  and then presses is two frames late compared with a human who anticipated.
- **Exporting a capture's pad script for the port**: place row k's command at port frame
  k - 2 (the "two-frame rule"). Where a script starts at a loaded state, the first two
  pad reads belong to frames -2 and -1; a player that refused negative frames read the
  first stick one frame late.
- **The first command after a state load can take longer** than every later one (0 to 4
  extra rows in our beats). That is a property of the recorder (state load, then the
  first pad set), not of the game. We read the delay from each recording and shifted
  only the first command. Limit, stated in the test: that one response's timing is then
  not checked independently.
- **Same-tick comparison trick (video tool):** besides setting the raw pad, stop the
  original at the return from its pad step and write the *processed block* the port
  computes from the same pad. Both sides then act on the same tick. Log the block the
  original computed itself next to it, to keep checking the unpack model.
- **Two recorders, two rules.** A tool that played takes from two recorders fed one
  kind's pad one tick early (that recorder's replay timeline was one vsync off the
  other's). Symptom: every gameplay segment of the playback ran exactly one turn step
  ahead of the recording, in every take. **Cost:** every chain comparison of the guided
  run was off until a dedicated lane found it; after the fix 144,038 of 144,038 compared
  ticks matched up to the next real fault. Write the pad-timing rule into each
  recorder's format doc, and test it with a recording whose first input is a turn.
- **Menus hide latency differently.** A closed-loop comparison of a menu matched state
  order and lengths except states that end on a press (latency) or on a disc load (host
  speed). Compare menus by *sequence of distinct states*, with lengths only where
  neither applies.
- Put the address of the pad block and the latency in the project config (the example
  config has `[emulator] pad_block` and `pad_latency`; a project with an emulator
  profile keeps them there as `memory.pad` and `pad.latency_ticks`). **Say how the
  number is counted.** The emulator fork's profile counts ticks from the pad set,
  including the tick that set it, until the named word shows the button: the "after
  step N + 2" above is **3** by that counting (measured again by the fork's profile
  discovery, which also found a raw controller word that shows the button at 2). One
  fact, two numbers: an off-by-one waiting to happen whenever a script is exported
  from one tool to another.

---

## 5. Vibration

**GAME (Extermination example).**

- A **rumble record table** in the ELF (here 16 records of {motor a, motor b, default
  duration, pad}) indexed by an effect id; a **dispatch** routine (effect, duration;
  negative duration = stop); a **request** routine (a, b, duration, force) that does
  nothing when the vibration option is off, when the pad is not ready, when a game-mode
  byte has the value the attract demo sets, or when a rumble is already active and
  `force` is 0; otherwise it
  stores the duration, sets the two actuator bytes and calls the pad library's actuator
  write.
- **The countdown is a main-loop step.** One routine, called every frame at a fixed step
  of the main loop, counts the duration down and stops the motors at zero. Rumble
  duration is therefore in **frames**, not wall time; while the movie's blocking call
  holds the main loop it does not count down.
- A **stop** routine clears the actuator bytes (called on disconnect and by scripts).
- The vibration option byte lives with the other settings and is saved in the progress
  block; switching it on in the options gives a short confirmation rumble.

Port rules:

- **CONV. One storage for the pad block's actuator fields** in their original layout,
  started in the state a connected, negotiated pad has in every capture. The original
  routines run on it; the only platform boundary is the actuator write, forwarded as
  `em_gamepad_rumble(motor levels, hold-until-next-write)`.
- **Export the rumble table from the user's ELF** into a local asset
  (`tools/services/export_pad_tables.py`); a missing export fails the first rumble. Do
  not copy the table into the source.
- **Record the request even with no device.** The platform call stores what the game
  last asked for so tests and call sites work before any haptics mapping exists.
- **Host mapping is not done in the reference port.** On macOS/iOS the request is
  recorded and *no* haptics are sent: mapping "two raw motor levels held for a frame
  count" onto a pattern-based haptics API is a design choice to make with a pad in hand.
  Windows/Linux gamepad backends are stubs for rumble. Status: **open**.
- **Which motor is which is unverified.** **HW:** on a DualShock the small motor is
  on/off and the large motor takes a level 0..255, and the actuator *alignment* the game
  sets decides which byte of the write reaches which motor. The game's request sets byte
  0 to 0/1 from its first argument and byte 1 to its second argument's value. The port's
  names call the first "big" and the second "small"; with the usual alignment the on/off
  byte is the small motor. Read the alignment bytes your game passes before naming or
  mapping the motors.

---

## 6. Connection states and "no controller"

- **GAME.** The per-frame pad routine is a small phase machine: on a disconnected state
  it clears its phase bytes and resets the actuator fields; while not in the "reading"
  phase it re-runs the negotiation; the block is cleared and the sticks centred whenever
  no pad was read.
- **GAME.** The frame classifier treats "pad not in the reading phase" exactly like
  SELECT: it opens the options/pause screen. So pulling the controller pauses the game.
  That is game logic you get for free if the phase byte is real.
- **CONV (reference port).** The native pad always reports "stable, DualShock", so only
  the read phase runs and the negotiation calls fail-stop (the block starts in the read
  phase). The keyboard is always available, so "no controller" never reaches the game.
  If your port should pause on controller loss, feed the library's disconnected state
  from the platform layer and delete the fail-stops after translating the negotiation.
- **Mobile.** With no extended gamepad the iOS build draws "Connect a controller" over
  the running game; the game keeps ticking underneath.
- **Headless runs ignore physical controllers** (tests, captures, traces), so a pad
  lying on the desk cannot disturb a scripted run. A visible input-test mode prints
  every pad change.

---

## 7. Host mapping

- **Gamepad overlay.** The platform backend (the OS's own game-controller API, no
  third-party library) samples the pad once per frame *before* the frame reads input and
  pushes a finished `EmPadState`. While a pad is attached it **replaces** the keyboard
  for that frame; unplugging falls straight back with no carried state. Buttons are
  mapped by *position* (bottom face button = CROSS, right = CIRCLE, left = SQUARE, top =
  TRIANGLE; the two centre buttons = START / SELECT; stick clicks = L3 / R3). Triggers
  and face buttons are digital.
- **Round gate -> square gate (cost a silent gameplay change).** A modern stick reports
  a round range (a full diagonal is about 0.707 per axis); the DualShock the game was
  tuned for reports a square one (a full diagonal is near full on both axes). Because
  the game grades the *radius*, a round full diagonal landed in the jog ring instead of
  the run ring. Map each direction so its full deflection reaches the edge of the
  square, after a **radial** dead zone rescaled so full deflection still reaches 1
  (`em_input_stick_from_round_gate`). The host dead zone (0.12) is ours, not the
  engine's, and must stay below the engine's first ring (48/127 = 0.378) or it swallows
  the slowest gait.
- **Keyboard.** Digital keys give full deflection. Because the engine has three gait
  rings, two modifier keys cap the stick *vector* to the jog and walk rings; under a cap
  a diagonal is normalized by 1/sqrt(2) (a per-axis cap would quantize sqrt(2) larger
  and jump a ring). Without a cap, per-axis full deflection stands, like an emulator's
  keyboard binding. The default key map mirrors the user's emulator binding so muscle
  memory carries over.
- **Test buttons** are ORed into every snapshot, over keyboard or gamepad, so a fixture
  can hold START while another source drives the pad. A filter that replaces the pad
  must OR them back in.
- **Document the engine's default button configuration** next to the map (which action
  each mask selects, and which actions test raw bits). Players and agents both need it.

---

## 8. Recording and replay

### 8.1 The filter

One hook, called on every snapshot after keyboard / gamepad / test buttons are merged:
`void filter(EmPadState *pad, void *user)`. It may record the pad or replace it. Record
and playback, pad scripts and start-at fixtures all install it. Nothing in it changes
what the game computes from a given pad.

### 8.2 The recording format (CONV)

A text file, one row per main-loop step: step index, main-loop counter, a movie flag,
the **sync phase**, the pad (buttons hex, four raw stick bytes), then anchors (area
bytes, loader busy byte, a "world frame selector", task state bytes, player position
and heading printed round-trip exact), the recorded segment/offset during playback, a
capture index and the offline-audio frame count. Header lines carry the launch switches
that change the game's path so playback re-applies them. Optional trailing columns:
`rand()`'s state and the world clock per tick. With playback and recording both on, the
record file is the playback log in the same format.

### 8.3 Sync by phase segments, not by frame count

- Classify each tick from the state it starts from: **T** title, **L** load, **C**
  cutscene/menu, **P** play (and movie steps apart). A *segment* is a run of ticks with
  one phase. Both the port and the emulator-side tool compute phases from the same
  bytes.
- Inside a segment the recorded pad at offset k is applied at offset k. At a phase
  change each side takes the next recorded segment on **its own** first tick of that
  phase, so loads, cutscenes and menus may have different lengths on the two sides
  (host-speed disc) without desyncing play.
- Tolerances that were needed: a phase change the recording does not have (a one- or
  two-tick flicker) continues the current segment; recorded segments of at most 8 ticks
  may be skipped to reach a matching one; past a segment's end the last pad is held; a
  long overrun stops the run as a desync instead of playing on.
- Movies: playback holds START on a movie's steps if the recording skipped it.
- The run quits when the recording is used up, and a playback that cannot load its file
  must exit, never fall back to live input.

### 8.4 What must follow the recording besides the pad

Loads have their own length in the port and a voice line can end a tick early; one such
slip changes every later random outcome. For takes that carry the columns, playback
therefore **re-seeds `rand()` at the start of every tick past the first segment** and
moves the **world clock** by the recorded difference, so that a difference in the
comparison comes from logic and not from a stream's length. A cutscene that ended one
tick early once left the world clock one behind for good and every timed creature acted
a tick late. Both are comparison aids: label them, and compare a run without them at
milestones.

The same applies to disc timing: a comparison-only table of the original's measured
time per read lets playback follow the disc read for read
([iop_and_disc_streams.md](iop_and_disc_streams.md)).

### 8.5 Pad scripts and the pad clock

A second player (in `em_start_at.c`) runs a per-frame pad script from a start save, for
chained comparison runs:
- The script has its **own clock**, stepped once per engine frame at the world frame's
  head; on frames with no world frame (status pages) it must step at the frame's end,
  and the pad set at an end-of-frame step belongs to rows one further back (the next
  frame reads it). Without that rule the clock fell two frames behind at a page's open
  and the pad reached the page a frame early.
- Optional path steering: steer the stick toward the recorded position a few frames
  ahead and hold the clock while the player lags, only while the player has control.
  Limits found: a loaded game's placement clip ignores the stick for about a second, so
  a route's pad replayed from control starts early; steering turns a recorded
  turn-in-place into a walk, so an interaction that needs a facing may be missed.
- A handback probe after the scripted stretch (hold one button through the test buttons
  and require it in the held word within a few ticks) proves the fixture released the
  pad.

### 8.6 Recording the original (the other side)

- A take stores the emulator's per-vsync input log, per-tick rows (pad block, position,
  counter, area, rand, clock), the start/end machine hashes, the end save state and the
  card. Every take is verified by a hidden exact replay before it is kept
  (`../emulator/`).
- A human plays with a visible window; an agent drives from memory reads only (frame
  counts, never wall-clock time), so its pad sequence depends only on the start state
  and the plan, hidden or visible; every take's exact-replay verify is the check.
- **Known gap:** the input log holds no button pressures and a real controller was never
  recorded, so a partly pressed analog trigger may not replay (**unverified**).
- **Known flake:** a replay dropped a held key for one tick about once per run at a
  random place; verify retries, cause not established. A position difference right
  after a port fail-stop is the fail-stop, not physics.

---

## 9. Tests

| Test | Proves |
|---|---|
| input unit test | keyboard map, modifiers, diagonal normalization, overlay precedence, filter, round-gate mapping |
| pad block reference | translated unpack == original instructions over thousands of recorded frames |
| frame input wiring | the frame's pad step fills the one block every consumer reads |
| pad record reference | the demo's pad-record routine stores exactly the seven pad words, for every recorded record and random tables |
| attract demo | title idles into a demo, N records equal to the original's capture, a button exits |
| replay audio | offline audio position per step (see [movie_playback.md](movie_playback.md)) |
| start-at handback | the scripted pad is released at the handoff |
| takes playback (`--check`) | every compared tick's position/heading on the recording, per segment |

---

## 10. Pitfalls

- **Assuming zero latency in the emulator.** Section 4. **Cost:** recurring off-by-two
  and off-by-one mismatches across capture drivers, exported scripts and two playback
  tools; the last one hid for the whole first comparison of the guided run.
- **Re-deriving input in port code.** Private gait/aim/D-pad logic drifted from the
  block in three places. Translate the unpack once, read the block everywhere.
- **Round stick on a square-gate game.** Diagonal run became jog; nothing crashes.
  **Cost:** not recorded; found on the first real controller.
- **Dead zone above the first ring.** The slowest gait disappears.
- **Driving a fixture's pad through the game-visible pad after the handoff.** A fixture
  that keeps replacing the pad erases the player's input; a handback probe catches it.
- **Letting a physical pad into headless runs.**
- **Believing header comments about features nobody measured** (pressure, "gamepad
  backends are future work" in a header that sits next to a working backend). Audit
  comments when you copy code.
- **Haptics guessed without hardware.** The reference port deliberately sends none.
- **Comparing menus by frame counts.** Compare state sequences (section 4).
- **A recording played with live input as fallback.** A playback that cannot run must
  exit.

## 11. Overturned or corrected claims

- "Every gait pairs with the tier below it; full stick is a walk" -> a misread of the
  tier ramp; full deflection is the run ring.
- "The pad block holds current / pressed / released triples, and its second halfword is
  a latched copy of the first" (early findings) -> held, previous held, pressed,
  previous pressed, repeat, repeat timer (the oracle-checked translation).
- "The port's keyboard is the only source; gamepads are future work" (header comment)
  -> a gamepad overlay exists; the comment is stale.
- "The engine reads button pressure" (header comment) -> unsupported; the captured pad
  mode has no pressure data.

## 12. Checklist for the next game

- [ ] Pad step in the main loop found; block address and fields listed; unpack and the
      connection phase machine byte-matched or oracle-read.
- [ ] Raw-buffer boundary (`em_pad_raw`) + translated unpack; reference test over real
      frames; all consumers on the block.
- [ ] Emulator pad latency measured and written to the config; capture drivers, script
      exporters and playback tools use it; the first-command-after-load delay handled.
- [ ] Outer input layer: keyboard map, gamepad overlay, test buttons, filter.
- [ ] Round-gate mapping and a host dead zone below the first ring.
- [ ] Button configuration masks canonical; raw-bit actions listed.
- [ ] Rumble: table exported locally; request/countdown/stop translated; countdown at
      the main-loop step; motor identity checked against the alignment bytes; host
      haptics mapping decided with hardware.
- [ ] Disconnect behaviour decided (pause like the original, or always-connected).
- [ ] Recording format with phase, anchors, rand and clock columns; segment re-sync;
      desync stop; movie skip flags.
- [ ] Attract demo (if pad-record driven) played to its end against a capture.

## Sources

- extermination-port `src/em_input.h`, `src/em_input.c`, `src/em_gamepad.h`,
  `src/platform/mac/em_gamepad_mac.m`, `src/game/em_pad_actuator.{c,h}`,
  `src/game/em_replay.{c,h}`, `src/game/em_start_at.{c,h}`, `src/game/em_frame.c` (the
  pad step), `src/game/em_player_ladder_entry.{c,h}` (the rumble request)
- extermination-port `docs/STARTUP_LOAD_GAPS.md` (pad read, button assignment),
  `docs/MAIN_LOOP_AND_GAP.md` 2.2, `docs/FIRST_CONTROL.md` ("Pad block and pose
  source"), `docs/ATTRACT_DEMO.md`, `docs/OPTIONS.md`, `docs/IOS.md` ("Controller
  mapping"), `docs/STARTUP.md` (EM_START_AT_PAD and its comparison aids),
  `docs/LEVEL_SMOKE.md` ("The first command's latency"), `docs/FIDELITY_FEATURES.md`
  (takes playback, the watch-drift note)
- extermination-port `tools/test_pad_record_reference.py`, `tools/export_pad_tables.py`,
  `tools/watch_takes.py` (docstring)
- decomp `tools/pcsx2_session.py` (docstring: pad latency), `docs/FINDINGS.md` ("Input
  path", "Pad-state map"), `docs/VIDEO_COMPARE.md` ("The recording format", "How the
  sync works"), `docs/FULL_RUN_PLAN.md` section 8, `docs/PCSX2_FORK.md` (takes),
  `config/pcsx2-agent-profile.json` (the latency counted the fork's way, decomp `513d860d`)
- project memory: `human-play-recording.md`, `keep-all-recordings.md`
