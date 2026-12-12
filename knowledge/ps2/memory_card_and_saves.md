# Memory card and saves in a native port

Use this when a native port has to save and load games: you need a host stand-in for the
PS2 memory card, the game's own save/load screens running on it, saves that are
byte-identical to the original's, and a way to start a test run "at area N" without
replaying the game. It also covers how recordings carry their card so replays stay exact.

Related: the oracle used for every translation here is
[../recomp/original_instruction_oracle.md](../recomp/original_instruction_oracle.md); the
"views of EE memory at original addresses" binding style is
[../recomp/architecture.md](../recomp/architecture.md); how evidence is graded is
[../recomp/fidelity_method.md](../recomp/fidelity_method.md); emulator-side card recipes
(card files per session, re-seat) are in `../emulator/`; boot order and load timing are
[frame_timing_and_boot.md](frame_timing_and_boot.md).

Claim labels: **HW** = PS2 hardware/SDK fact that is public; **HW (measured)** = what the
card server answered in an emulator session of ours (how is named); **GAME** = what
Extermination's code does (read from byte-matched C or run in the instruction oracle), an
example of the pattern; **TOOL** = tool/emulator behaviour; **CONV** = project convention;
**unverified** = nobody checked.

Code: `runtime/core/memcard/` (host card, card screen, save writer/reader, all
`reference`), `runtime/core/replay/em_start_at.{c,h}` (start-at switch), tools in
`tools/services/` (`ps2_card.py`, `compare_card_image.py`, `build_start_saves.py`).

---

## 1. What to do, in order

1. **Find the game's card code by its SDK calls.** Locate the libmc entry points in the
   boot ELF (GetInfo, Sync, Open, Close, Read, Write, Mkdir, GetDir, Format, and whatever
   else the game links), then every caller. That gives you: the boot card check, the
   save writer, the load enumeration, the card screens. Byte-match or at least
   instruction-read them before writing port code.
2. **Make the card a platform boundary at the SDK-call level, not at the SIF/IOP level.**
   The card server lives on the IOP; it is not EE code, so its answers are *inputs*, never
   something the instruction oracle can prove. Answer each libmc call by its original
   address from one small module (`em_memcard_call(target, registers, memory)`).
3. **Represent a card as a host folder** holding the card's files in the original's data
   layout, byte for byte (section 2). Do not invent a save format.
4. **Translate the game's own save writer, load enumeration and card screen** and run them
   over your memory model. The port then writes what the original writes, by
   construction, and you check it with section 9.
5. **Record what the real card server answers** in one emulator session per situation
   (empty formatted card, card with a save, unformatted card, no card) and make the host
   card answer exactly those. Everything no recording shows must **fail-stop**, not guess.
6. **Get one byte-identical save**: the same pad on the original (formatted card image)
   and on the port (scratch host folder), then `compare_card_image.py`.
7. Only then build conveniences: start-point saves and the start-at switch (section 7).

Why this order: step 4 before 5 means the code under test is the original's logic; step
5 before 6 keeps you from "fixing" the port to match an emulator artifact (section 4).

---

## 2. The host card

- **CONV. One host folder per card port.** `data/memcard/slot1` is port 0, `slot2` port 1,
  relative to the working directory (macOS: the app's directory; iOS: the app's
  Documents). A card file `DIR/FILE` is the host file `slotN/DIR/FILE`, byte for byte.
  No card image, no FAT, no ECC at run time. Players can copy saves as plain files.
- **CONV. The host card is always present, formatted and roomy.** GetInfo type "PS2
  card", format word "formatted", a fixed free count (the number an empty formatted
  8 MB card gave: **HW (measured)** 8000 on a card made by our card tool, read in a
  hidden emulator replay). Consequence: the game's no-card, unformatted and card-full
  screens are unreachable in normal play. Keep them translated and oracle-tested, and
  reachable only through a test-only "fresh card" mode (section 4).
- **CONV. Host speed.** The server finishes inside the call: bytes handed to Write are
  read from game memory when the command is issued, bytes Read/GetDir store reach game
  memory then too. **GAME:** nothing reads them before the Sync that completes the
  command (checked by the oracle runs), so this is unobservable. Card *time* is hardware
  time and is not reproduced (Extermination example: a save took 179 frames in the
  emulator, about 50 in the port).
- **CONV. Read-only mode** for developer start cards: the boot check creates nothing, any
  Open but read mode and any Mkdir fault. A run started from a start card can never
  damage it.
- **CONV. Root override for tests** (`em_memcard_set_root`): every test and every replay
  runs on its own scratch card folder; a viewer's or player's saves are never touched.
- **Name hygiene.** Accept only relative card paths of card-legal components (letters,
  digits, `.`, `_`, `-`, at most 31 bytes, never `.`/`..`); skip host names that begin
  with `.` when listing (the OS drops its own files into folders). Refuse everything else.
- **Fail-stop list** (each is "no recording shows the server's answer"): a port other
  than 0/1 or a slot other than 0, a missing slot folder, an unknown Open mode, opening a
  missing file without the create bit, a file in a missing directory, a directory opened
  as a file, Mkdir of an existing name, one descriptor more than the server's table, a
  closed descriptor, Write on a read-only or Read on a write-only descriptor, a size
  outside the card's capacity, a continued GetDir, a wildcard at the card root, memory
  outside the caller's. A latched fault text says which.

### Card images (for the emulator side only)

- **HW (public format; provenance of our knowledge not recorded, validated by use).** A
  raw 8 MB card file is 16,384 pages of 512 data bytes + 16 spare bytes (three ECC bytes
  per 128 data bytes), 2 pages per cluster, 16 pages per erase block. Page 0 is a
  superblock starting with the format magic and holding the geometry, the allocatable
  area's offset and end, the root directory cluster and the indirect-FAT cluster list. A
  FAT entry is `0x80000000 | next`, `0xFFFFFFFF` at a chain's end, `0x7FFFFFFF` free.
  Directory entries are 512 bytes: mode word (bit 0x8000 in use, 0x20 directory), length
  (a directory's entry count), first cluster at +0x10, name at +0x40. `tools/services/
  ps2_card.py` writes an empty formatted card, a card holding one save directory built
  from a host folder, and lists/reads a card; `compare_card_image.py` reads files out of
  one. Validation: the game's own card check accepted these images and wrote a save on
  them that the game then loaded (**HW (measured)**).
- The port never needs the image format. You need it to (a) give the emulator a
  *formatted* card, (b) pull the original's save out of the emulator's card file, (c) put
  a port-built save into the emulator (section 7, "constructed starts").

---

## 3. The libmc behaviour the game depends on

**GAME (EE side, from the decomp's C of the SDK functions) + HW (measured) for answers.**
Extermination example; expect the same shape wherever the 2000-2001 SDK's libmc is linked,
but read your own (**unverified** for other SDK versions).

- **One pending command.** Every call first tests a "pending command" word. If one is
  pending the call returns its number and **issues nothing**. Otherwise it issues the
  command and returns 0. The result arrives later.
- **Sync is the poll.** `Sync(mode, &cmd, &result)` returns -1 (nothing pending), 0
  (busy) or 1 (done; `*cmd` = the command number, `*result` = the server's result). The
  game polls it once per frame and runs **one card command per frame** behind it. So a
  save is a frame-by-frame state machine, and your stand-in must keep "issued now,
  result at the next Sync", never "result from the call".
- **GetInfo(port, slot, &type, &free, &format)** stores three words through the pointers
  it was given (null pointers are skipped) and its Sync result says whether the card
  changed:

  | Situation | result | type | free | format | Source |
  |---|---|---|---|---|---|
  | Same card as last asked, formatted | 0 | 2 | 8000 when empty | 1 | recordings of the options' load row (both ports 0 after the boot check asked them); hidden replay on a card from our card tool |
  | Formatted card, changed since last asked | -1 | 2 | | 1 | the first card check of a session that started on another card |
  | Fresh emulator card (unformatted) | 0 | 2 | 0 | 0 | hidden replay with the card record in a watch table |
  | Port whose Format has failed | 0 | 3 | | | same replay; the other port still answered 2 |
  | Port with no card (slot disabled) | -11 | | | | emulator sessions with slot 2 off |

  The open-source SDK's headers use the same numbers as far as we recall (type 2 = PS2
  card, -1 = changed and formatted, -2 = unformatted, -10 or below = no card): written
  from memory, **unverified** here, re-check a public header before relying on names.
  The type 3 after a failed Format is a measurement in one emulator, **unverified** on
  hardware.
- **File commands** (command numbers are this SDK's, read from the code): Open (mode 1
  read, 2 write, 3 both, `0x200` create; result = a descriptor, the lowest free of a
  small table), Mkdir (Open with a directory mode, its own command number, result 0),
  Close (0), Write/Read (result = the byte count; a short count is the game's error),
  GetDir (result = entries stored), Format.
- **GetDir.** With a plain name it stores that one entry if it exists (result 1) or
  nothing (0). With `DIR/*` it stores `.` and `..` and then the entries. An entry is
  0x40 bytes with the name at +0x20. The port leaves the first 0x20 bytes (dates, size,
  attributes) zero because the only reader compares names; **if your game shows save
  dates or sizes from GetDir you must fill them**, and you then need a recording of what
  the server stores. Entry *order* for a multi-file listing was never recorded
  (**unverified**; the port lists in byte order of names, and the game's name check is
  order-independent).
- **Descriptors.** Each file is closed before the next opens in every recorded save, so
  only descriptor 0 was ever observed. The "lowest free of 0..2" rule is what the EE code
  accepts, not a recording (**unverified**).
- **Card-change detection is the game's safety net.** The card screens re-ask GetInfo
  while idle; a type other than "PS2 card" throws the screen back to its card poll, and
  a card that stops answering mid-save ends in the failure message. On the host card
  these arms never run; the oracle tests run them.

---

## 4. Unformatted cards, Format, and the emulator's card cache (measured pitfalls)

- **TOOL. An emulator session's fresh card files are unformatted.** The game then shows
  its format prompt. **HW (measured):** on those cards the game's Format stayed busy for
  133 Syncs (one per frame) and ended with result -2 on both cards; afterwards that port
  answered type 3. Whether -2 is the emulator's card or the real server's answer was
  **not root-caused**. Do not teach the port that "Format fails".
  **Cost:** both of the user's first recorded takes (about 55 minutes of play) contain
  save attempts that failed on the original too; it was noticed only when the port had
  to replay those screens.
  **Fix:** give every recording session a *formatted* card image (`ps2_card.py`) and
  record that in the take's metadata. On a formatted card the format prompt is never
  reached and the question disappears.
- **CONV. Keep a test-only "fresh card" mode** so old recordings still replay: the host
  card answers exactly as the unformatted card did (type 2 or 3, free 0, format 0,
  Format busy N Syncs then -2, any file command faults) until a chosen main-loop
  counter, then as the normal card. It is refused outside test/replay runs so a player
  cannot reach it. A chain that goes from fresh-card takes into formatted-card takes
  switches at their join (the port's counter runs behind the original's after loads, so
  the switch comes that much later in playback than in the original's own counter).
- **TOOL. The emulator re-reads a card on a state load only if the card file's checksum
  changed**, and the IOP's card manager caches "unformatted" from whatever card the
  state was saved with. A chain of sessions that each load a state then sees "same
  card, unformatted" forever, whatever is in the card file. Symptom: GetInfo result 0
  with format 0 on a card image you know is formatted; neither waiting nor editing card
  bytes helps. **Fix:** an emulator feature that pulls the card and reinserts it N
  vsyncs later (what a player does by hand); the game then reads "changed, formatted".
  The re-seat is an *outside event*: it must be written into the take's input log and
  re-scheduled by every replay (see `../emulator/`).
  **Cost:** one lane of seven scouts with no take recorded, then a fork feature and a
  new save-state version, to get the final save of a full-game run written.
- **TOOL. A disabled second slot changes the card screen's first state** (the card
  choice opens with a different state byte in its record than in a port where both
  ports hold a card). Leave that byte out of comparisons or give the session two cards.

---

## 5. The save record (pattern)

**GAME, Extermination example, confirmed by the original's own files** (a save made by
pad on a formatted card in the emulator holds exactly these, and the port's save of the
same route equals them byte for byte):

- **One directory per game** named from the product code, opened with create+read/write.
- **A fixed set of files**, written in a fixed order when the directory is new: a small
  header file (a title string and one float word in a `.bss` buffer), the save icon
  (bytes taken from an icon container that is resident in memory), `icon.sys` (a
  `.data` image), then **all N slot files** (here 5). Over an existing directory only
  the chosen slot's file is written.
- **A slot is a copy of the live "progress block"** (one contiguous region of game RAM,
  here 0x640 bytes) with a "used" flag byte set and a **check byte** chosen so that all
  bytes sum to zero mod 256. The checksum routine runs on every frame of the slot's
  Open/Write/Close.
- **The other slots of a new directory are filled with the block New Game would make**
  (the writer parks the live block in scratchpad RAM, runs the New Game reset, copies the
  result, and restores the live block). They carry flag 0 and no check byte. So a save
  **overwrites scratchpad RAM**; give those bytes one owner in the port.
- **Load enumeration**: list the directory, require every expected file name (order and
  extra entries do not matter), read each slot into a staging block, accept a flagged
  slot only if its bytes sum to zero, record a small per-slot header (area bytes, play
  time) for the slot list. **The load itself does not re-test the check byte**; the
  enumeration's test is the only one.
- **LOAD reads the slot file straight into the live progress block.**
- **The boot card check's space rule**: free clusters >= a constant + the icon size in
  KiB (rounded up).

Rules for the port:

- **CONV. Never embed the icon, `icon.sys`, file names, titles or format strings.** They
  are `.data`/resident bytes: export them from the user's own ELF/disc into the local
  asset pack and let the translated writer read them at their original addresses. A
  missing export must fail with the exporter's name.
- **CONV. The progress block must be ONE storage.** LOAD stores every byte of it and a
  save reads every byte, so every byte needs exactly one owner in the port. Census every
  address of the block named anywhere in the port and move private copies (health,
  ammo, settings, "opening seen" flags) onto it. Symptom when one byte is still owned
  elsewhere: the card Read faults as "into bytes outside the caller's memory" (a one-byte
  hole was caught exactly that way), or worse, a load that silently keeps stale state.
  **Cost:** one whole work round of migrating owners, plus an all-bytes test of the
  New Game reset.
- **CONV. The card code's `.bss` buffers are one storage per process**, zero at start and
  kept across entries of the card screen, because the original has one copy of each and
  nothing clears them. Per-binding copies that restart at zero are a difference waiting
  for a test.

---

## 6. The card screens and the loaded-game handoff

**The state machine (GAME, Extermination example; yours will rhyme):** card choice ->
card check (GetInfo with the format word, retried a bounded number of times; the game's
directory by GetDir; in save mode the free count) -> load enumeration -> slot list
(cursor, confirmation Yes/No, the save or load itself, a "done" message held a fixed
number of frames, a failure message) with error screens for: never formatted (save mode:
format prompt -> Format -> straight to slot 0), card full, no card (polls both ports in
turn until one answers), card refused by the enumeration. Results: back / out / done.

How it was reproduced:

- **Translate every routine and prove it per routine and per whole flow** in the
  instruction oracle: the original routines over recorded RAM with every non-lane callee
  run as original code, the libmc SDK replaced by a scripted card model that answers both
  sides identically ("its answers are inputs, not claims"). Cover each command routine on
  every phase and result, then whole saves/loads frame by frame with busy Syncs, a
  failing result or a refused command at *each* command of the sequence, short
  reads/writes, each file missing, both ports, every slot. Extermination: 110 whole
  saves, 82 whole enumerations, 76 whole card screens; unreachable branch outcomes are
  listed by name in the test, and mutants (wrong Open mode, checksum range, retry bound,
  message hold length) must fail the quick run.
- **Then replace the scripted model by the real host card on both sides** (original
  writer and translation each on its own folder): equal RAM/arguments at every callee
  entry, byte-identical folders, then the *original* load code must read the card back,
  and must reject it with one slot byte flipped or one file missing.
- **Bind the screen live** by dispatching callees by original address: libmc ->
  `em_memcard_call` over the binding's memory views, the few libc leaves the code uses
  (`sprintf` for exactly the conversions it passes, `strcmp`, block copy), text and 2D
  draws to the port's page/text layer, cues to the sound host, the screen's texture
  module to the loader. A missing view, an unknown conversion or a refused draw latches a
  fault and stops.
- **One screen, several entries.** The same card screen is reached from the options, the
  title's LOAD GAME after a death, the title's LOAD GAME at boot (no game world yet), a
  save point, and the end-of-game save. Each entry needs the screen's texture module
  uploaded into *that* context's GS memory. At boot the GS holds only the title's
  uploads: clear the screen's GS model and apply only the module's own upload, so a draw
  that needs a block nobody uploaded is refused instead of drawn from a guess.
- **Save cost in game terms is part of the screen** (here a save spends battery charge at
  the confirmation, gives it back on failure, and the written block already has the
  reduced value). Translate it with the screen, not as a port rule.

**After LOAD returns "done" (GAME):** the title/options code copies the settings back out
of the block (section 6.1), sets a "loaded game" flag, and installs the game task. The
game task then skips the New Game reset and the intro, reads the area named in the
block, and places the player from the **load pose** stored in the block (position and
rotation the save point copied there just before saving), standing, with vitals from the
block; the first placement clears the flag.

Port rules that each fixed a real fault:

- The loaded install must **not** run New Game fixtures (demo vitals, weapon defaults):
  a mutant that stored only the demo infection value differed from the slot in two
  bytes the health check alone had passed. Compare the *whole block* with the slot file
  after the read, after the handoff and at placement; at control allow only the listed
  per-frame counters.
- Bindings that the normal route creates as a side effect (here: the collision world's
  list words bound by an NPC's first tick in the first area) are missing when an area is
  entered by a load. A start-at run finds these; fix them at the area's own load.
- Views that a state refreshes "when it runs" may never have run since a load (a death
  on a slide right after a load faulted on a stale view). Refresh before use.
- A load of the end-of-game clear save can re-enter the opening's script: its data was
  only loaded on New Game's request.
- `rand()` is reseeded by a boot-time load but not by a load from the title after a
  death or after Quit (**GAME**, measured in tick-by-tick captures of the original).

### 6.1 Options persistence

**GAME.** The options (vibration, stereo/mono, button configuration, screen offset) are
not a file of their own: closing the options copies them **into the progress block**,
and a load copies them back out and rebuilds the button masks. So settings persist only
through saves, and a load changes the player's settings. Keep the settings, the masks
and the screen offset canonical in one place and let the two original copy routines
move them; do not add a port-side settings file to the Original profile.

---

## 7. Start-point saves and the start-at switch

Goal (user decision): `START_AT=<name>` starts a run in a chosen area instantly, by
feeding a save to the **original LOAD path**, not by a port-side state snapshot and not
by replaying earlier levels. It exercises the real load code on every use and gives
players real saving for free.

- **Build each start save with the original writer, not by hand**
  (`tools/services/build_start_saves.py`, `reference`): take the RAM a route recording
  starts an area from (checked against the snapshot's own hash and the route's first
  row), run the original save writer over it in the instruction oracle with the host
  card answering, require the port's translation to produce a byte-identical card on a
  second folder, then read it back with the original load code over a *different*
  recording's RAM. Refuse and write nothing on any mismatch. Output: a host card root
  plus `start.json` (source state, its hash, block head, load pose, each file's hash).
- **Run the save point's own pre-save step first.** Arrival states were never at a save
  point, so their load pose was zero and the original code placed the player at the
  origin. The builder now runs the save point's two copies (player position/rotation
  into the block) as original code and refuses if they touch anything else or if the
  player is not placed. **Cost:** one round of cards that loaded the player at the origin.
- **Say what it is.** A start save is "what the original's writer makes of the block at a
  frame the tool chose". The original never saves there. Transient state (RNG position,
  timers) differs from a played route, so start-at runs are **discovery aids and test
  starts, never row-exact evidence**.
- **The switch** (`runtime/core/replay/em_start_at.c`): the whole boot runs as on any
  run, a fixture presses through the title and the card screen (replacing the pad on the
  outer input layer from the card screen's idle to the handoff), the card is the start
  card served read-only, the frames up to control run unpaced (same frames, no sleeps),
  then the pad is the player's. Verify the card before starting: `start.json` present
  and this name's, every file's SHA-256, no extra file, no symlink, the slot one checked
  block of the expected area with the recorded load pose.
- **Refuse combinations**, with the reason, before any window: an unknown name, New Game
  switches, any fixture that drives the pad or picks another card/route, record/play
  variables. A start switch that silently loses to another switch costs a debugging
  session each time.
- **Stale cards fail the test.** The start-saves test rebuilds into a temp folder and
  requires an existing built card to equal the fresh one.
- **Constructed starts** (a real end state plus a *listed* delta, each patched byte
  justified by the definition that would have written it) reach places no recording
  owns. They are test aids, named as such in `start.json`, never in an evidence chain.
- **The same save can start the original.** `ps2_card.py <card.ps2> <save dir>` writes
  the host save into a card image; the emulator then loads it through the game's own
  load screen. Both sides start from one state without sharing a save-state format.
- **Area-entry state is not all in the save.** Owners whose state a played route carried
  across (timers, a spinning prop) are rebuilt by a load; a comparison run from a card
  needs explicit, comparison-only restores of those bytes, clearly marked.

---

## 8. Saves inside recordings

- **CONV. A take carries its card.** Each recorded take folder holds `card_start` and
  `card_end` images; a take that continues another starts from the previous take's end
  state *and* end card; the take's metadata names the card (no key = recorded on a fresh
  unformatted card). A replay starts from the same start card on a scratch copy.
- **CONV. Card events are inputs.** A re-seat is marked in the input log (port, slot,
  frames out) and re-scheduled at the same vsync by verify/replay/show.
- **Port playback uses its own scratch card folder** and reproduces the *card situation*
  (fresh vs formatted, section 4), not the card image. When a take ends, compare the
  take's `card_end` with the port's folder (section 9). For a save made mid-chain in a
  comparison run, a comparison-only switch can swap the host card folder at a script
  frame (the emulator's re-seat put the take's own card in the slot there).
- **Never delete recordings or their cards**; the final take's end card is also the
  user's New Game+ test save.

---

## 9. Comparing card contents with the original

- `tools/services/compare_card_image.py <card image> <host slot folder>` walks the card
  image's FAT and directories, compares every file with the host folder and lists
  differing bytes of a save block by their game-memory address.
- **What "equal" proved (Extermination):** all files byte-identical for the first save
  point's save and for saves at three later save points, including play time, the world frame
  counter, the spent charge, the load pose and the check byte; the loaded games then
  stayed equal for 1802 ticks.
- **Expected, listed differences** are the only ones allowed: a world-frame counter that
  a comparison aid offset, per-frame clocks between load and control. Name each; never
  mask a range.
- **Compare through the save, not only the save.** Positions equal on every row up to
  the save, then the card, then the loaded game tick by tick.

---

## 10. Tests (all headless; quick mode seconds, exhaustive behind a FULL switch)

| Test | Proves | Boundary |
|---|---|---|
| save/load reference | each translated writer/reader routine == original instructions, whole saves/enumerations frame by frame | scripted card model on both sides |
| card-screen reference | every card-screen routine and 76 whole screens == original, pad script made from the original's state alone | same, plus text leaves memoized |
| memcard host | original writer vs translation with the *host card* on both sides; original load code reads it back; rejection controls; direct calls for every answer and refusal | the host card itself |
| options-card live | the live binding == original screen frame by frame: record, block, helper globals, card buffers, draw/cue calls in order, host folders at the end | draw/cue leaves recorded |
| title load game / start-at | boot -> LOAD -> control; block == slot at four points; empty card hands off no game | end to end |
| start saves | builder output re-derived from recording files alone; negative controls; stale card fails | |
| save finder | walk to every save point, save, quit, reload; no fault; then captures of the same walk on the original -> identical card files | end to end, then original |

Mutation controls belong to each test (drop a store, shift an argument, shorten a copy by
one byte); record the equivalent mutants that survive and why.

---

## 11. Pitfalls

- **The emulator's default card is unformatted; saves in early recordings fail.** See
  section 4. **Cost:** ~55 minutes of user play recorded with failed saves.
- **"Same card" after a state load.** Section 4. **Cost:** one lane with no take, plus
  an emulator feature.
- **A label on a buffer is not its size.** The slot row's play-time text is formatted
  into a 4-byte variable and always runs on into the next variable (another subsystem's
  clock); the decomp's one-byte extern type hid it. Model the bytes as one buffer of the
  real extent and write down the open question (do the two ever interleave?).
  **Cost:** not recorded; found while binding the screen.
- **Readable-but-unmatched C lied twice** in this area: a prompt's Circle/Triangle
  results were swapped and a poll returned the wrong value. Translate from the
  instructions (through the oracle) whenever the C is not byte-matched. A comment that
  called a `sprintf` of a file path "a blit" and the file read "an upload" was also
  wrong. **Cost:** not recorded; caught by the oracle before reaching play.
- **Per-call views lose a write.** A page core kept per-call copies of a busy byte; the
  card screen's module load set it and the copy-back erased it. Store before, load
  after, or give the byte one owner.
- **Loaded placement one frame early.** The area build showed the player record
  "active" a frame before the original's first stage sets it; found only by tick-by-tick
  captures of LOAD on the original. **Cost:** survived until the finish-line captures.
- **Fixtures leaking into loads.** Demo vitals / New Game weapon defaults on a loaded
  install; see section 6.
- **A start switch that is not read-only** lets a test save over the start card and
  every later run starts from a different game.
- **GetDir's first 0x20 bytes are zero in the port.** Fine only while the game compares
  names. **unverified** for games that display them.
- **The boot card check is a native stand-in here** (the host card always passes; the
  original's check leaves its last state in the card record, the stand-in leaves zeros).
  Harmless only because the record is cleared before its next reader; leave it out of
  comparisons explicitly, and translate the check if your game's boot screens depend on
  it.
- **Format on the host card faults** by design. If your game formats as part of a normal
  first save on real hardware you need a recording of a successful Format first.

## 11b. Host-failure and quit behaviour (2026-12)

- A host disk or permission failure should run the GAME'S OWN failure path, not a fail-stop; a
  card taken out answers as an empty slot; free space reports the host volume's when smaller.
- A host quit must wait (capped) for the card to be quiet; track card changes with a counter.
- A re-inserted card answers -1 on its first GetInfo: a harness that skips the game's own card
  check must issue that GetInfo itself. Measure a game's no-card answers with the fork's card
  re-seat.
- A save-card start misses what a save does not carry (hazard phase counters in RAM, creatures,
  drain timers): compare against the ORIGINAL loading the same card, not against the recording.
- Original SDK card code run from the ELF alone needs a boot RAM snapshot; a boot card check's
  no-card and cards-full screens are translated like any other screen.

## 12. Overturned or corrected claims

- "The card answered type 3 on some calls and 2 on others" -> the screen polls the two
  ports in turn; one had a failed Format.
- "A start-point save places the player at the arrival" -> only after the save point's
  pose step was added to the builder.
- A NEARMISS comment read the New Game block routine's last copy in the wrong direction;
  the instructions (and the oracle) show the live block is restored.

## 13. Checklist for the next game

- [ ] libmc entry points and every caller listed; card code byte-matched or oracle-read.
- [ ] Host card module answering by original address; fail-stop list written.
- [ ] Recordings of the server's answers: formatted empty, with a save, unformatted,
      no card; the measured table in the doc.
- [ ] Formatted card images for every emulator session; card named in take metadata.
- [ ] Save writer, load enumeration, card screens translated; per-routine and whole-flow
      oracle tests with failure injection at every command.
- [ ] Icon / `icon.sys` / names / format strings exported locally, never embedded.
- [ ] Progress block: one storage, all-bytes test of the New Game reset.
- [ ] One byte-identical save vs the original (`compare_card_image.py`), then the loaded
      game compared tick by tick.
- [ ] LOAD from every entry (boot title, title after death, options, end-of-game save).
- [ ] Start saves built by the original writer + start-at switch, read-only, with
      refusals; stale-card test.
- [ ] Recordings carry cards; card events in the input log.

## Sources

- extermination-port `docs/SAVE_GAME.md`, `docs/OPTIONS.md`, `docs/STARTUP.md`
  ("Developer switches", "EM_START_AT"), `docs/FIDELITY_FEATURES.md` (options / card
  entries), `docs/IOS.md` ("Files")
- extermination-port `src/game/em_memcard.{c,h}`, `em_card_original.{c,h}`,
  `em_save_original.{c,h}`, `em_start_at.{c,h}`, `em_options_live.c` (as described by the
  docs)
- extermination-port `tools/compare_card_image.py`, `build_start_saves.py`,
  `test_memcard_host.py`, `test_card_screen_reference.py`, `test_save_reference.py`,
  `test_start_saves.py`, `test_options_card_live.py`, `watch_takes.py` (docstrings)
- decomp `tools/ps2_card.py`, `docs/STARTUP.md` (boot card check), `docs/FULL_RUN_PLAN.md`
  sections 8.1, 8.7, 69-71, `docs/PCSX2_FORK.md` ("Takes and memory cards", "Memory-card
  re-seat")
- project memory: `area-start-switch.md`, `human-play-recording.md`,
  `keep-all-recordings.md`, `sony-manuals-allowed.md` (it replaced `no-leaked-docs.md`)
- Decomp inbox 2026-12-07 `macos-complete-4/5`, `fin-caps3`, `beats`.
