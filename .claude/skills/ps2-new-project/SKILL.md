---
name: ps2-new-project
description: Bootstrap a new PlayStation 2 matching decompilation and/or native port (recomp) from the PS2 recomp library — day-one user decisions, scaffolding both repos, pinning the target, and the first-week lanes with their exit gates. Use when the user wants to start decompiling, recompiling or porting a new PS2 game, asks how to begin or what order to work in, or when a new PS2 project folder has no CLAUDE.md or ps2project.toml yet.
---

# Starting a new PS2 decomp / recomp

Library root: `~/Developer/PS2RecompLibrary` (or `$PS2LIB`). Read `START_HERE.md` there
first; this skill is its operating procedure. The full plan with gates and the effort
estimate is `knowledge/lessons/next_project_plan.md`.

## Order (do not skip ahead)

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
   ini, the profile, the project's run lock). The fork itself is a separate repository
   to clone and build; `knowledge/emulator/debug_fork.md` sections 5, 6 and 12.
3. **Pin the target** from the user's own disc: serial, boot ELF name, hashes, size,
   load address, entry, `gp`, section list, symbols/DWARF present or not, the `.comment`
   compiler string, how run-time code is loaded. Write it into `CLAUDE.md` and
   `ps2project.toml`. `knowledge/compilers/identify_compiler.md`.
4. **Legal hygiene before the first commit:** strict `.gitignore`, the leak guard in the
   pre-commit scan, nothing disc-derived tracked. `knowledge/agents/legal_and_safety_rules.md`.
5. **Week one, four lanes in parallel** (table in `START_HERE.md` section 2): the
   pipeline to a byte-identical clean build plus its audit; the original as a scriptable
   reference with a first continuous recording; the oracle; the first asset container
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
the catalogue does not.
