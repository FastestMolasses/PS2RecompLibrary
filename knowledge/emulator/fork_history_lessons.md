# The debugging fork: history and what it taught

Use this when you plan a debugging emulator or another agent-driven tool for a new game and
want the order to build things in, when someone proposes driving a stock emulator build
instead of the fork, when a tool is about to grow game-specific names or personal paths,
before the fork is moved to a newer upstream emulator, or when its build fails on a new
machine.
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

## 5. Build notes (macOS on Apple Silicon)

The fork's `agent/docs/BUILD.md` is the procedure for a fresh machine (prerequisites,
clone, dependencies, the configure line, signing, a platform table that lists only what
somebody built and ran). What follows is what cost us time, with the current names.

- **x86_64 only, under Rosetta 2** (**tool**): upstream has no arm64 EE/IOP/VU
  recompilers and its interpreters check breakpoints only in debug builds; the fork's
  probes, ticks and memwatches live in the x86 recompilers. An arm64 build would lose
  them. Apple keeps Rosetta 2 fully through macOS 27; plan for its end (an interpreter
  with hooks, or hooks in an arm64 JIT). ARM forks of PCSX2 were evaluated and rejected
  for this use (no breakpoint support in their JIT; float/VU/software-GS differences).
- Everything builds natively on the arm64 host, cross-compiling x86_64 objects.
  Dependencies through upstream's own CI script, wrapped by the fork's
  `agent/scripts/build_deps_macos_x64.sh`: about 21 min, 166 MiB of source downloads
  (**measured**, source project). The emulator: about 3.5 min for a clean build with 4
  jobs (fork `BUILD.md`, the release tree); the source project measured 2.2 min clean
  and about 50 s after a server change. Build output: `build-x64/pcsx2-qt/PCSX2.app`,
  which the launcher finds by itself; anywhere else, set `PCSX2_AGENT_APP`.
- **Metal Toolchain pitfall**: recent Xcode ships the Metal shader compiler as a
  separate download (`xcodebuild -downloadComponent MetalToolchain`, about 840 MB).
  Without it every `.metal` file fails ("missing Metal Toolchain"). An Xcode update can
  uninstall it; check with `xcodebuild -showComponent MetalToolchain`. The fork has a
  configure switch to skip Metal shaders (`-DPCSX2_AGENT_SKIP_METAL_SHADERS=ON`:
  presentation then goes through Vulkan/MoltenVK, the Metal renderer cannot start); the
  software renderer's output does not depend on the presentation device.
- **Dependency script pitfalls**: a broken tool earlier in `PATH` failed a dependency's
  fetch step (use a clean PATH); a newer Xcode refused an old deployment target that
  one dependency sets in its own project (override on that dependency's command line
  only). Each cost a failed 4-minute attempt. The fork's wrapper script now applies
  both workarounds and prints its diff against upstream's script.
- **After an Xcode update** every precompiled-header user can fail ("PCH file built
  from a different branch"): delete the `.pch` files under the build folder and build
  again (fork `BUILD.md`).
- **Signing**: the build signs the bundle ad hoc unless `PCSX2_AGENT_SIGN_IDENTITY`
  names a certificate. An ad-hoc app gets a new identity on every rebuild, so macOS asks
  again before it may open files under `~/Documents`, and a hidden app blocks on that
  prompt. Fixes: keep scratch and inputs outside `~/Documents` (the launcher refuses
  scratch there and clones a disc image, state file or ELF that lives there), and sign
  with one stable self-signed local identity so one permission grant survives rebuilds.
  Never re-sign or relink while an emulator from that bundle runs. Source-project
  observation: the deploy step could leave the app unsigned when the repository sat in a
  cloud-synced folder (extended attributes were re-added within seconds).
- **Unknown command-line flags make the Qt host show a modal error box** (a hidden app
  then hangs). Instance options travel as environment variables: an older binary
  ignores an unknown variable.
- The app's version string is fixed at configure time; identify a build by the
  server's own version reply (`hello.server_version`, and `hello.server` =
  `pcsx2-agentdebug`).
- A registered bridge loads its tools in *new* agent sessions only.
- **Linux and Windows**: nobody has *run* the emulator with this layer on either; CI
  builds it on both and passes the emulator-free tests on all three systems ([debug_fork.md](debug_fork.md) section 12
  has the table; [`../../PLATFORMS.md`](../../PLATFORMS.md)).

## Sources

- `<decomp>/docs/PCSX2_FORK.md`, `docs/PCSX2_TESTING.md`, `docs/PIPELINE_PERF.md` (sections 1 to 3, 8)
- `<legacy bridge>/ADVANCED_DEBUG_DESIGN.md`, `README.md`, `TESTING.md` (documentation only; the earlier design)
- `<port>/docs/PCSX2_2_8_LEARNINGS.md`
- project memory: `pcsx2-fork-debug-tool`, `pcsx2-original-capture`
- the coordinator's brief for the generalization (2026-12-05): the cost in section 3
- fork (documentation only, at `484716df6`): fork `agent/docs/UPSTREAM_SYNC.md` ("Bases so far", "What survives an upstream update, measured"), fork `agent/docs/BUILD.md` (section 5)
