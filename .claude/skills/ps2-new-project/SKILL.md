---
name: ps2-new-project
description: Bootstrap a new PlayStation 2 matching decompilation and/or native port (recomp) from the PS2 recomp library: check the machine, day-one user decisions, scaffold both repositories, pin the target from the user's disc, get the debugging emulator, and run the first-week lanes with their exit gates. Use when the user wants to start decompiling, recompiling or porting a PS2 game that has no project yet, asks how to begin or in what order to work, or when a PS2 project folder has no CLAUDE.md or ps2project.toml. Not for work inside an established project.
---

# Starting a new PS2 decomp / recomp

Library root: `~/Developer/PS2RecompLibrary` (or `$PS2LIB`). Read `START_HERE.md` there
first; this skill is its operating procedure. The full plan with gates and the effort
estimate is `knowledge/lessons/next_project_plan.md`.

## Order (do not skip ahead)

0. **Check the machine** (installs nothing; each gap names its doc):
   ```bash
   python3 ~/Developer/PS2RecompLibrary/tools/doctor.py
   ```
1. **Decisions before code.** Ask the user the day-one questions
   (`knowledge/lessons/next_project_plan.md` section 2; the longer catalogue is
   `knowledge/agents/memory_lessons.md`). Batch them; do not guess the answers. Record
   them, quoted and dated, in the new project's `CLAUDE.md`.
2. **Scaffold.**
   ```bash
   python3 ~/Developer/PS2RecompLibrary/tools/new_project.py --name "<Game>" --serial <SERIAL> --dest <decomp folder> --library-access
   python3 ~/Developer/PS2RecompLibrary/tools/new_project.py --kind port --name "<Game>" --serial <SERIAL> --dest <port folder> --library-access
   ```
   The folders are created wherever `--dest` says (never inside the library). It copies
   templates, tools and (for the port) the runtime code; the knowledge docs stay in the
   library and are read on demand. `--library-access` links the library skills into the
   project and grants its sessions the library folder (`USING.md` explains the options
   and the token cost). The new repos never reference another game's repository.
   The emulator side of the scaffold: `config/pcsx2-agent-profile.json` (the debugging
   fork's per-game profile, with placeholder addresses to measure) and the `[emulator]`
   block of `ps2project.toml` (the fork's checkout, the user's own BIOS folder, one base
   ini, the profile, the project's run lock, and `keep_root`: a durable folder outside
   every repository where recordings are written and never deleted by a tool). The fork
   itself is a separate repository
   to clone and build (https://github.com/FastestMolasses/pcsx2-agent, branch
   `agent-debug`); the step table with exact pointers into the fork's own docs is in
   `START_HERE.md` ("The emulator"), the detail in `knowledge/emulator/debug_fork.md`
   sections 5 and 12 (build pitfalls: `fork_history_lessons.md` section 5). The BIOS
   dump and agreeing to a long build are the user's.
   After the build, the first thing to run is the fork's own test suite with no game:
   its game tests run on a test program the fork generates (a BIOS is still required)
   and prove exact stepping, save/load and replay on this machine; then the library's
   driver on a BIOS boot (`tools/emulator/test_pcsx2_session_fork.py --bios`). Draft the
   profile with the fork's `profile discover`, run its `profile verify`, and **check by
   hand what verify cannot decide** (which of several true counters the project means:
   the fork's `agent/docs/PROFILES.md`). Fill the profile's `serial` and `crc` from the first launch
   reply (the fork refuses a profile for another disc) and leave `timing` and
   `[emulator] blocks` out (a new project has no older recordings to stay compatible
   with). **Record from power-on from the first day** with the fork's boot-rooted
   recording (one chain, the reference configuration, every kept take reachable from
   boot, regenerated after every emulator update); the library's own recorders make
   state-rooted takes and are the first project's legacy path
   (`knowledge/emulator/determinism_and_replay.md` section 0).
3. **Pin the target** from the user's own disc (the user puts their image at
   `iso/game.iso`; you cannot do that step). In the decomp repository:
   ```bash
   python3 tools/common/pin_target.py --iso iso/game.iso --extract config
   ```
   It prints serial, boot ELF name, hashes, size, load segments, entry, `gp`, sections,
   the `.comment` compiler strings with counts, symbols or debug data present or not,
   IOP modules and other executables on the disc, and paste-ready blocks for
   `ps2project.toml` and `CLAUDE.md`. Then read what the report means:
   `knowledge/compilers/identify_compiler.md`, and, **when the game differs from the
   first project** (a compiler with no catalogue here, an ELF with symbols or debug
   data, no run-time modules, custom IOP modules, another archive scheme),
   `knowledge/lessons/when_the_game_differs.md`.
4. **Legal hygiene before the first commit:** strict `.gitignore`, the leak guard in the
   pre-commit scan, nothing disc-derived tracked. `knowledge/agents/legal_and_safety_rules.md`.
5. **Week one, four lanes in parallel** (table in `START_HERE.md` section 2): the
   pipeline to a byte-identical clean build plus its audit; the original as a scriptable
   reference with a first continuous recording rooted at power-on; the oracle; the first asset container
   with its inverse. The port's platform shell and exact GS model may start; game
   behaviour in the port waits for the first three gates.
6. **Then** matching in executed order with near-misses from the first wave, the port
   foundation, areas in route order on continuous recordings, whole-game closure by
   census.

## What is different from the first project (the point of the library)

- The oracle, the debugging emulator and continuous recordings exist **before** port
  behaviour is written. No oracle or capture, no live behaviour.
- The pipeline is audited before the first matching wave, and progress is counted
  against the whole function population, never as a percentage of compiled units.
- Compilers are routed per file with every obtainable point release from day one.
- Costs (build seconds, test seconds, tokens per lane) are logged from day one.

## Honesty about the copied material

Every copied tool has a status in its folder README. `needs-config` means parameterized
but never run on a second game: prove each on first use and fix the library copy when it
breaks (skill `ps2-library-contribute`). Compiler idioms are specific to compiler and
point release; if the new game was built with something else, the method transfers and
the catalogue does not (`knowledge/lessons/when_the_game_differs.md` section 1).

## Keep the second-project log

The library was proven on one game. From the first day, write one dated line in
`knowledge/lessons/second_project_log.md` each time a library rule holds or breaks on
this game and each time a library tool is first run (unchanged / config change / code
change). That file is how "untested on a second game" becomes evidence.
