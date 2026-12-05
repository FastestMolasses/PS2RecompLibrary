# Provenance and licensing notes

## Where the content came from

Everything here was distilled on 2026-12-05 from one project and its own tooling
(later syncs are recorded in `SYNC_LOG.md`; the last absorbed commits are in
`sync_state.toml`):

| Source | Revision | What was taken |
|---|---|---|
| Extermination matching decomp | `61be81f3` | lessons from `docs/`, our own `tools/` scripts, build config *structure* |
| Extermination native port | `aaa50ba1` | lessons from `docs/`, our own `tools/` scripts, our own clean-room runtime code (`src/gs`, `src/gfx`, `src/platform`, `src/audio`, generic services) |
| PCSX2 debugging fork (a separate program: emulator and engine GPL-3, its `agent/` folder MIT; published at https://github.com/FastestMolasses/pcsx2-agent, recorded as `[sources.fork] url` in `sync_state.toml`) | general fork, branch `agent-debug` (the absorbed commit is in `sync_state.toml`); first distilled from its earlier game-named copy at `795c93dac` | facts from its markdown docs only, restated; no source. The library's emulator drivers *import* its MIT Python client from the fork's checkout at run time; no file of it is in this library |
| Project memory (standing decisions) | 2026-12-05 | generalized lessons |

Each copied file carries an `Origin:` line with its source path and a `Status:` line
(`generic`, `needs-config`, `reference`); see `AUTHORING_RULES.md` section 4.

## What is deliberately not here

- **Nothing derived from a game disc**: no ISO, ELF or overlay bytes, no extracted
  assets, no RAM or save-state dumps, no captures, no disassembly, no original data
  tables. Game addresses and identifiers appear only as labelled examples.
- **No third-party code or binaries.** The tools below are obtained separately:

| Tool | License | How this library relates to it |
|---|---|---|
| splat (ethteck/splat) | MIT | used as a dependency; config template only |
| objdiff (encounter/objdiff) | MIT/Apache-2.0 | used as a binary; config template only |
| m2c (matt-kempster/m2c) | GPL-3.0 | run as a separate tool; only our own prelude/macro headers are kept here |
| decomp-permuter (simonlindholm) | MIT | run as a separate tool; only our own wrapper scripts are kept here |
| wibo (decompals/wibo) | MIT | runs the Windows compilers on Linux (under qemu user mode on arm64 hosts); not included |
| Metrowerks CodeWarrior `mwccps2`, Sony `ee-gcc` | proprietary / GPL toolchain builds | never included; each project obtains its own copies |
| PCSX2 and the debugging fork | GPL-3.0 (emulator and in-emulator engine); MIT (the fork's `agent/` folder: Python client, MCP server, tests, docs) | a separate program driven over a socket; nothing from its source is here, and agents that read the emulator's source do not write port or decomp code. The MIT client is called from the fork's checkout, never copied |

- **Not excluded: console SDK manuals.** Console SDK manuals (Sony's GS, VU, SPU2,
  library references and the like) may be used as sources of hardware and library
  facts. Cite the manual and section where a table or rule comes from it, exactly like
  any other source. Most PS2 behaviour recorded here nevertheless comes from the
  decompiled code's observable behaviour, emulator captures and black-box measurement,
  because the source project worked under a rule that excluded those manuals from
  2026-10-21 to 2026-12-05 (withdrawn by the owner;
  `knowledge/agents/legal_and_safety_rules.md` section 4).

## Translated original routines (review before sharing the library)

Most of `runtime/` is generic PS2 behaviour (the GS model, float arithmetic, DSP,
backends). The files below are different: they are the port's own C translations of
routines from one game's executable or its linked SDK libraries, kept as `reference`
examples of how a translation and its bindings look. They contain no listings and no
disc bytes, and they are the same kind of code as the port itself; but they are the
closest thing to decompiled code in this library. If the library is ever shared beyond
the project, review or remove this set first.

- `runtime/eefloat/sdk_reference/` (the linked float math library and its soft-float
  helpers) and `runtime/eefloat/em_sdk_vu0.h` (four vector-library leaves)
- `runtime/core/scene/em_scene_classify.c`, `em_scene_frame.c`, `em_actor_pool.c`
- `runtime/core/frame/em_task.c`, `em_main_loop_and_gap.c`
- `runtime/core/spu2/em_sfx.c`, `em_sfx_bank.c`, `em_ee_sound_lib.c`, `em_sound_bank.c`
- `runtime/core/iop_stream/em_iop_stream.c` (driver part), `em_stream_lanes_original.c`
- `runtime/core/memcard/em_save_original.c`, `em_card_original.c`
- `runtime/core/movie/em_movie_field.c`
- `runtime/core/pad/em_input.c` (unpack part), `em_pad_actuator.c`
- `runtime/core/module_loader/em_module_loader.c` (loader hooks)
- `runtime/gs/em_gs_world.{h,c}`, `runtime/gfx/metal/em_shadow_gs.h`,
  `em_background_gs.h` (one game's draw paths and GS register values)

## Provenance notes

1. **`tools/gs/gs_conformance.py`**: its GS register addresses and field positions follow
   Sony's GS User's Manual (the register map), as the source file's comments say. The
   fields the suite's tests vary are also exercised by captures (a wrong position would
   fail its test); the others rest on the manual alone.
2. **`tools/gs/vu1_vm.py`** (a Python VU1 machine, from the port's `tools/vu1_vm.py`): its
   header cites Sony's VU manual for the random-number register rule. It was left out of
   the first distillation under a source rule that has since been withdrawn (see the
   paragraph on SDK manuals above) and was added on 2026-12-05.
3. **`tools/gs/disasm_vu.py`**: by the source file's own comments its opcode tables were
   written from public documentation and then corrected by cross-checking PCSX2's
   tables. No emulator code is in the file; opcode numbering is a hardware fact.
4. **The SPU2 core stage** (mixer order, the mix-routing registers, master volumes,
   effect return) is not modelled anywhere here. That is **open work, now permitted**:
   a first version written from Sony's SPU2 manual existed in the source project for one
   day and was removed under the withdrawn rule (`knowledge/ps2/spu2_audio.md`).
5. **Emulator container facts** (a save-state header offset, the GS dump layout) were
   first learned by reading PCSX2's save-state code in an early session and later
   re-validated by measurement.
6. One port doc (`docs/OPENING_LIGHTING.md`) cites Sony's GS User's Manual by a web link;
   nothing from that doc is copied here.

## Licence

This repository's own content is under MIT No Attribution (`LICENSE`). The tools listed
above are separate works under their own licences and are not included. The emulator fork
is a separate repository (GPL-3 emulator and engine, MIT client and docs).

## Using it in a new project

The new project copies what it needs (templates, tools, runtime code) into its own
repository and adapts it; it does not import from, link against or reference the
Extermination repositories. Game-specific knowledge stays in the game's own repo; only
lessons that would help a *different* game are written back here (see `CLAUDE.md`,
"Contributing back").
