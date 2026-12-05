# The debugging fork: history and what it taught

Use this when you plan a debugging emulator or another agent-driven tool for a new game and
want the order to build things in, when someone proposes driving a stock emulator build
instead of the fork, when a tool is about to grow game-specific names or personal paths, or
before the fork is moved to a newer upstream emulator.
What the fork is and how to set it up: [debug_fork.md](debug_fork.md).

## 1. History lesson: stock PCSX2 2.6.3 + PINE, and why it was retired

What worked (enough to port a first level):

- **Frame boundary by breakpoint**: a persistent breakpoint at the main-loop top;
  one step = resume, poll status until paused, check the counter advanced by exactly 1.
- **PINE** for memory: batched 32-bit reads (one packet per tick), byte writes, save and
  load by slot. On macOS it is a Unix socket in `$TMPDIR`, not TCP: check which one a
  tool expects before deciding PINE is down.
- **Pixels from a save state**: save to a free slot, parse the GS section, de-swizzle
  the frame buffer with public tables. Needs the software renderer.
- **Same-tick pad**: stop at the main loop's return from its input step and write the
  processed pad block.
- Pokes for live testing: keep one doc of verified addresses (vitals, inventory,
  position, transition request) with gotchas: pause before multi-byte pokes; restore
  RAM regions only while paused at a neutral PC, never inside the chain under test.

Its limits (each one cost time):

- About 8.7 ticks/s; a full-level comparison pass took 44.7 min (about 6 min on the fork).
- PINE reads run unsynchronised with the EE: re-read the counter to reject torn samples.
  Saves and loads report no completion: poll for a size-stable file.
- A session that loads a state **runs free until the socket answers**, so each capture
  started 1 to 25 frames after its source state, differently every time. Tools pinned a
  counter value to compensate; those pins are meaningless anywhere else.
- States saved by hand (hotkey) sit **inside an iteration** (at the vsync wait), not at
  the loop top. A tool that treated them as loop-top states ran one game update ahead:
  invisible in 13 compared player fields, visible in the RNG state and every random
  effect. Cost: a full re-record of the reference chain.
- Host-timed actions (a START press to skip a movie) landed on different vsyncs per
  run, so the frame/field phase of everything after differed: re-running a reference
  set reproduced only 26 of ~1,170 frames, while fork runs were stable.
- Breakpoint churn pauses the VM and resets the recompilers on every add/remove; with
  ~1,200 armed the VM could stop while reporting "running". Tools needed kick/retry.
- No headless audio recording at all; the built-in capture needs a menu click and an
  FFmpeg of the emulator's own architecture.
- Hardware-register reads returned zeros through the debug path.

Why it was retired: speed, exactness and audio, as above; and the build could not be
kept in step with upstream without invalidating every state (the save-state version
changed four times in a year: 293 states became unloadable).

What the migration taught:

- **A new emulator build is a new reference.** Before any capture from it is used,
  re-record the conformance sets and compare; equal sets = drop-in, any difference = a
  change of the reference (record which build each number is relative to), never a port
  regression. In the source project the software renderers agreed on 906 conformance
  tests; one upstream change (half-pixel scissor culling) moved 5 to 6 pixels per field.
- **Most frame differences between builds were the game's frame/field phase**, set by
  host-timed inputs and load lengths, not the renderer. Pair captures by tick *and*
  field ([../ps2/display_and_fields.md](../ps2/display_and_fields.md)).
- Cache every fact tools read from old states (stored phase, save PC, compared spans,
  lead-in frames) in one JSON before retiring the old build, so no tool needs the old
  files again. Keep the old captured data; retire only the app.
- Regenerate named states by **matching game state, not counters** (counters differ
  between builds): score = differing bytes over named spans, RNG state and clocks
  included.
- Retiring anything that belongs to the user (their app, their save slots) is the
  user's decision and goes to the Trash, never `rm`.

## 2. What we would build first next time (in order)

1. **Launcher with safety rails**: hidden, scratch data, write root, lease, run lock
   with owner record, per-instance ports, fixed RTC. Everything else assumes it.
2. **Tick PC + run-to-predicate + `step_ticks`** with reads and hashes in the reply,
   and transport failures reported as a distinct stop reason.
3. **Exact states with the pad and card seat inside, and canonical block shapes** from
   the start, so no recording ever depends on a compatibility mode.
4. **Input log + input timeline + region hashes**: the verify-exact take (record,
   replay, compare machines) is the unit of every later recording.
5. **Watch tables and inline count/log probes** (per-tick tables, coverage, call logs).
6. **Displayed-field read and the emulated-time audio tap** (pixel and sound oracles).
7. **Frame store + divergence finder + rewind**.
8. **Card re-seat**, before the first take that must save.
9. **A game profile file** and a per-project `[emulator]` config, before the second tool
   (the general fork now has the profile, [debug_fork.md](debug_fork.md) section 5; the source project wrote one only
   when the fork was generalized, after repeating addresses across its tools).
10. Event logs for disc/SIF/DMA traffic (never built; disc timing was measured the hard
    way, see [capture_recipes.md](capture_recipes.md) section 11).
11. **A self-contained test program and CI from the first week** ([debug_fork.md](debug_fork.md) section 12): the
    determinism tests then run for anyone, on any change, and do not depend on one
    commercial game's luck ([determinism_and_replay.md](determinism_and_replay.md)
    section 13 is what that luck hid).

Also decide early: which emulator build is *the* reference, and never upgrade it
mid-project without the re-record plan of section 1.

## 3. Lesson: keep game knowledge and personal paths out from the first commit

Generalizing the fork after the fact took one agent lane **under an hour of wall time
plus a build**. It was that cheap for one reason: the engine was already game-agnostic.
Only names, defaults, the client's assumptions and the docs had leaked one game and one
machine: a folder and a branch named after the game, a server name, a built-in BIOS
folder and ini, a default lock inside one project's build folder, a symbol builder that
read one repository's layout, a test profile for one serial, home paths in nine files.

The same leaks cost more on the consumer side: every tool that drove the fork (this
library's drivers, the source project's own) had to be adapted to new variable names,
a new client location and explicit BIOS, ini and lock arguments, and none of that
adaptation could be verified without an emulator run.

For the next tool, from the first commit (**convention**):

- game knowledge lives in a **profile file** the project owns, never in the tool;
- per-machine and personal paths come from **environment variables** with neutral
  names, never from defaults in the code;
- names (folders, branches, server strings, variable prefixes) describe the tool, not
  its first user;
- the tool's tests skip, with a message, when the user's inputs are missing.

## 4. What an upstream update taught

*Tool behaviour*; the fork's move from PCSX2 v2.9.114 to v2.9.217 (206 upstream commits).

- The rebase had **zero conflicts** and the tree still did not compile: upstream had
  replaced a register array the engine read. A conflict-free rebase proves nothing about
  hooks or API use; check every hook in place.
- Upstream raised the **save-state version four times**; the version check refuses every
  older state, so old states load only in a build of `base/v2.9.114`. Emulation code
  changed too, so a cold-boot input recording is not guaranteed to replay tick for tick
  on the new base. **Measured afterwards, it did** (BIOS, the test program, 146 s of one
  game: identical), which is why states are now regenerated by replaying a boot-rooted
  recording ([determinism_and_replay.md](determinism_and_replay.md) section 14).
- Record reference recordings on the old base **before** updating and regenerate them
  after, with the old build as the control: that is the test of "did this update change
  what programs compute".
- A wrapper that patches upstream's dependency script loses its edits silently when the
  patched lines are rewritten: diff old base against new base for the script first.
- Keep the old build folder and a branch at the old base **before** updating.

## Sources

- `<decomp>/docs/PCSX2_FORK.md`, `docs/PCSX2_TESTING.md`, `docs/PIPELINE_PERF.md` (sections 1 to 3, 8)
- `<legacy bridge>/ADVANCED_DEBUG_DESIGN.md`, `README.md`, `TESTING.md` (documentation only; the earlier design)
- `<port>/docs/PCSX2_2_8_LEARNINGS.md`
- project memory: `pcsx2-fork-debug-tool`, `pcsx2-original-capture`
- the coordinator's brief for the generalization (2026-12-05): the cost in section 3
- fork (documentation only, at `86b653378`): fork `agent/docs/UPSTREAM_SYNC.md` ("Bases so far", "What survives an upstream update, measured")
