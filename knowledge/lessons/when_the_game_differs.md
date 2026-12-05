# When the next game is not like the first one

Use this on day one of a new game, right after `tools/common/pin_target.py` has printed
its report, to see which parts of this library apply unchanged, which apply as a method
only, and what you must build yourself. Everything in the library was proven on **one**
game: a stripped ELF, Metrowerks CodeWarrior 2.x game code plus ee-gcc 2.9 SDK code,
CodeWarrior run-time overlay modules, one big archive. Each section below is one way
the next game can differ.

Status of this doc: sections 1 to 5 are **reasoned from the first project's method, not
measured on a second game** unless a line says otherwise. Correct them from experience
and record what you found in [second_project_log.md](second_project_log.md).

## Index

| The report says | Read |
|---|---|
| `.comment` names a compiler other than CodeWarrior 2.x / ee-gcc 2.9, or nothing | section 1 |
| a symbol table or debug sections exist | section 2 |
| no other executable on the disc; no `[overlays]` needed | section 3 |
| several `.IRX` modules, some not Sony's | section 4 |
| no single big archive, or several container kinds | section 5 |
| PAL, a demo, a second disc, a later revision | section 6 |

## 1. Another compiler

**What transfers unchanged** (*project convention and tool behaviour*): the pipeline
shape (one normalized builder for expected objects, compile, objdiff, assembly fill,
link, byte-identical gate: [../decomp/pipeline.md](../decomp/pipeline.md)); the metrics
and audits ([../decomp/metrics_and_gates.md](../decomp/metrics_and_gates.md)); the
near-miss mechanism; the wave process and integrator guards; "a wall is a mechanism with
preconditions" ([../compilers/walls_and_overturned_walls.md](../compilers/walls_and_overturned_walls.md));
the triage *order* (pipeline first, then flags, then source shape:
[../compilers/matching_triage.md](../compilers/matching_triage.md) step 0); the
permuter and m2c workflows; per-file compiler routing through a leading comment.

**What transfers as a lead only:** the idiom catalogues. `mwccps2_idioms*.md` and
`mwccps2_scheduler_model.md` describe CodeWarrior for PS2 2.3 to 3.0; `eegcc.md`
describes ee-gcc 2.9-991111 (and the 2.96 assembler). A later CodeWarrior (3.x) shares
the front end and many habits but schedules differently in places the first project
already saw between 2.3 and 2.4; a later ee-gcc (2.95.x, 2.96, 3.x) is a different
optimizer generation: expect the *kinds* of lever to recur (declaration order, operand
order, temporaries, statement shape, prototypes) and the specific rules not to. An
SN Systems (ProDG) compiler is GCC-derived with its own assembler and linker.

**What you must build** (in this order):

1. **Obtain every candidate build** of the compiler family the report names, plus the
   SDK compiler. The SDK idents the report prints (four digits = SDK version) date the
   toolchain. This needs the **user**: where compilers come from is their decision
   ([../compilers/toolchain_setup.md](../compilers/toolchain_setup.md)).
2. **A wrapper per compiler** in the toolchain image, and a `[tool.build.compiler_exes]`
   entry plus a `// COMPILER:` key for each. `tools/decomp/build.py` assumes the
   CodeWarrior driver's command shape for the default compiler and an `ee-compile.sh`
   wrapper for ee-gcc; another family goes through the wrapper route. **Untested:** the
   first project never drove a third family, so read `build.py`'s compile-command
   builder before relying on it.
3. **The linker.** `tools/decomp/link.py` generates a CodeWarrior linker command file.
   An ELF linked by GNU `ld` or an SN linker needs a linker script instead; the layout
   rules ([../decomp/linker_and_layout.md](../decomp/linker_and_layout.md): partial
   link per unit, section order, pinning local read-only data at original addresses,
   slot sizing) still describe what the script must achieve. **Untested.**
4. **A flag sweep before any source edit.** Compile twenty small leaf functions,
   unchanged from m2c, under every build and optimization level and small-data
   threshold; the build with the most first-try matches is the default. The first
   project found its second point release this way, late.
5. **A catalogue for the new compiler**, grown from the first week: one doc per
   compiler family, `knowledge/compilers/<family>_idioms.md`, in the shape of
   `mwccps2_idioms.md` (an index table on top, stable numbered entries, each with the
   symptom in the residual, the lever, the compiler and point release, and how many
   functions confirmed it); a `<family>_versions.md` when point releases differ. Add
   both to `INDEX.md` and to the table in `matching_triage.md`. Keep IDs stable and
   append: briefs cite them.
6. **m2c target.** m2c has separate targets for CodeWarrior and GCC output on this CPU
   (`[tool.match] m2c_target`); pick the one matching the family.

**How to tell which family a region is**, when `.comment` is missing or mixed:
[../compilers/identify_compiler.md](../compilers/identify_compiler.md) sections 2 and 6.

## 2. The ELF has symbols or debug data

The first project had neither, so nothing here was exercised. What changes:

- **A symbol table** (function and object names, sometimes `FILE` entries): feed it to
  the splitter's symbol file on day one (`config/symbol_addrs.txt`; the format note is
  in the template) instead of inventing `func_<address>` names. Names identify library
  code at once ([../compilers/identify_compiler.md](../compilers/identify_compiler.md)
  section 4), `FILE` entries and the order of symbols give translation-unit boundaries
  ([../decomp/tu_boundaries.md](../decomp/tu_boundaries.md) had to infer them), and
  static functions show up as local symbols. The tools assume `func_` / `D_` prefixes in
  a few places (`[tool.match] func_prefix`, the status table, the naming tools): grep
  for the prefix before the first wave.
- **Debug sections.** Compilers of this era for this console wrote old formats: STABS in
  `.mdebug` (ECOFF) from ee-gcc, and the first DWARF version (`.debug` and `.line`
  sections, not `.debug_info`) from CodeWarrior and some GCC builds. Current
  `readelf`/`objdump` builds read them partly or not at all; plan a small reader for the
  format you actually have, and check what other decompilation projects for consoles of
  the same generation use before writing one (**unverified** which tools handle PS2
  output). What they give: source file names and line tables (exact translation units,
  statement order), often struct layouts, local variable names and their registers
  (which settles most register-allocation residuals before they are met), and the
  compiler producer string **per translation unit** (which replaces the per-file sweep).
- **Budget.** The first project's effort table
  ([next_project_plan.md](next_project_plan.md) section 5) assumes the blind tier. With
  names and types the decoding and naming share of each function shrinks; the
  compiler-idiom share does not.
- **Rules that do not relax:** symbol names and type names taken from the user's own
  binary are facts about the build and may be used as identifiers; pasted debug dumps
  are disc-derived text and stay out of the repository like any listing
  ([../agents/legal_and_safety_rules.md](../agents/legal_and_safety_rules.md)).

## 3. No run-time code modules

Many games are one executable. Then:

- Delete the `[overlays]` block from `ps2project.toml`. The gate (`tools/decomp/verify_all.py`)
  drops its overlays stage when the table is absent, so `strict = true` still passes
  (*tool behaviour, tested in `tools/decomp/test_objdiff_config.py`*).
- Skip `tools/overlay`, [../decomp/overlays.md](../decomp/overlays.md) and
  [../ps2/overlays_and_module_loading.md](../ps2/overlays_and_module_loading.md); in the
  port, dispatch is keyed by address alone, not by (area, address).
- **Before deleting, prove it.** `pin_target.py` finds further executables only by magic
  number at the start of a disc file. Code can also sit inside an archive, be
  decompressed at load, or be a second ELF the boot file chains to. Evidence that there
  is none: the memory size of the load segment covers every address the game executes
  (a coverage probe over the first recording), and no loader routine writes into a
  region that is later executed.
- A boot ELF that only loads a second, larger executable makes that second file the
  target: pin both.

## 4. IOP modules

Every game loads modules onto the I/O processor: Sony's stock ones (pad, memory card,
disc, sound) and often a game-specific sound or streaming driver.

- **For the port** the boundary is the EE-side call, not the module:
  [../ps2/iop_and_disc_streams.md](../ps2/iop_and_disc_streams.md),
  [../ps2/spu2_audio.md](../ps2/spu2_audio.md),
  [../ps2/pad_input.md](../ps2/pad_input.md),
  [../ps2/memory_card_and_saves.md](../ps2/memory_card_and_saves.md). Stock modules are
  replaced by host services at that boundary. A custom driver must be understood: read
  its command protocol from the EE client code first.
- **For the decomp** a custom module is a separate matching target with a different CPU
  (32-bit MIPS, no EE extensions), a different compiler (Sony's IOP GCC), a relocatable
  module format and its own import and export tables. **The library has no pipeline for
  it**: the first project translated its sound driver's behaviour for the port and did
  not byte-match the module. If byte-matching it is in scope, treat it as a second small
  project that reuses the pipeline *shape* and record what you build.
- **The emulator** can observe the IOP side (the fork's docs: `agent/docs/API.md`); the
  first project's captures are all EE-side plus the SPU2 output.

## 5. Other archive and asset schemes

[../assets/re_method.md](../assets/re_method.md) is a method, not a format: read the
loader first, repack early, name three levels of "byte-identical". The tools under
`tools/repack` and `tools/assets` are `reference` (one game's containers) except the
ISO/UDF layer and the delta tools. For a new scheme keep the manifest-plus-loose-files
shape and the round-trip test, and replace the container code. Disc layouts that differ
from the first game's (files addressed by sector from a table in the executable rather
than by name; dummy padding files; streams interleaved by sector) are covered in
[../assets/disc_iso_udf.md](../assets/disc_iso_udf.md) and
[../assets/archives_and_tables.md](../assets/archives_and_tables.md) as cases to check
for, not as solved formats.

## 6. Another region, revision or disc

Pin exactly one build and never mix. A PAL build runs its loop at 50 fields a second
(`[emulator] vsync_hz`, every per-field constant, movie pacing); a later revision moves
addresses; a demo is a different program. Captures, save states and recordings belong
to one build and one emulator base ([../emulator/debug_fork.md](../emulator/debug_fork.md)
section 12).

## Sources

- This library's own docs, as linked above; the first project's retrospective
  ([retrospective.md](retrospective.md), [open_questions.md](open_questions.md)) for
  what was never exercised.
- `tools/common/pin_target.py`, `tools/decomp/verify_all.py` (the overlays stage),
  `templates/config/ps2project.toml`.
- General knowledge of period toolchains and debug formats, marked **unverified** where
  it was not checked against a PS2 build.
