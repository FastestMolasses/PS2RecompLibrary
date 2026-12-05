---
name: ps2-recomp-library
description: Router into the PS2 recomp library (~/Developer/PS2RecompLibrary) — lessons, tools, runtime code and templates distilled from a finished PS2 matching decomp + native port. Use at the start of any work on a PlayStation 2 decompilation, byte matching, overlay, asset format, emulator capture, native port or recomp task, or whenever you are about to investigate a compiler "wall", a build mismatch, a port divergence or set up agents for such a project, so you check what is already known before spending time.
---

# PS2 recomp library: look here before you investigate

The library lives at `~/Developer/PS2RecompLibrary` (override: `$PS2LIB`). It holds what
a previous PS2 decomp + native port already paid to learn. **Check it before you
investigate anything from scratch**, and write back what you learn that would help a
different game (skill `ps2-library-contribute`).

## How to use it cheaply

1. Read `INDEX.md` (one screen: which doc answers what, with sizes).
2. Read `knowledge/00_principles.md` once per session (short).
3. Open only the doc for your problem; grep the big catalogues rather than reading
   them whole (`grep -n -i "<symptom>" knowledge -r`).

## Where things are

| You are about to... | Read |
|---|---|
| start a new game project | skill `ps2-new-project`, `START_HERE.md`, `knowledge/lessons/next_project_plan.md` |
| identify the compiler / set up the toolchain | `knowledge/compilers/identify_compiler.md`, `toolchain_setup.md` |
| byte-match a function | skill `ps2-byte-matching`, `knowledge/compilers/matching_triage.md` |
| call something a compiler wall | `knowledge/compilers/walls_and_overturned_walls.md` first |
| debug a non-identical ELF or a strange objdiff number | `knowledge/decomp/metrics_and_gates.md`, `linker_and_layout.md`, `splat_and_symbols.md` |
| handle runtime overlays / modules | `knowledge/decomp/overlays.md`, `knowledge/ps2/overlays_and_module_loading.md` |
| reverse an asset format or build a repacker | `knowledge/assets/re_method.md` and its siblings |
| capture ground truth from the original | skill `ps2-capture-original`, `knowledge/emulator/` |
| translate original code into the native port | skill `ps2-port-fidelity`, `knowledge/recomp/` |
| match the PS2's floats, GS, SPU2, pad, card, timing | `knowledge/ps2/` |
| run lanes of agents | `knowledge/agents/orchestration.md`, `templates/skills/orchestrator/`, `templates/briefs/` |
| estimate or plan | `knowledge/lessons/` |
| absorb new commits from a source project | skill `ps2-library-sync`, `UPDATING.md` |
| work on Linux or Windows | `PLATFORMS.md` |
| wire a project to the library, or leave a lesson for it | `USING.md` (lanes: one line in the project's `docs/LIBRARY_INBOX.md`) |

Tools are in `tools/<group>/` (each folder's README lists every tool with a status:
`generic`, `needs-config`, `reference`). Reusable port code is in `runtime/`. Templates
for a new project are in `templates/`.

## Rules that travel with the library

- Nothing disc-derived, no disassembly, no third-party code enters the library or a
  project repository (`knowledge/agents/legal_and_safety_rules.md`).
- A new project **copies** what it needs into its own repo and adapts it. It never
  imports from or links against another game's repository.
- Library content is evidence-labelled. Treat an "Extermination example" as an example,
  and a rule marked **unverified** or "untested on a second game" as a lead to confirm.
