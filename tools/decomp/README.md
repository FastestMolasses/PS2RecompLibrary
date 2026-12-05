# tools/decomp: build, link and verify a byte-identical PS2 matching decomp

Our own scripts from the Extermination decomp (`tools/decomp/*`, `tools/verify_all.py`,
`tools/build_audit.py`, `tools/callgraph.py` @ 61be81f3), parameterized through
`ps2project.toml`. The method is documented in `../../knowledge/decomp/pipeline.md`,
`linker_and_layout.md`, `metrics_and_gates.md`, `splat_and_symbols.md`,
`nearmiss_mechanism.md`, `tu_boundaries.md`.

**Status meanings:** `generic` = no game knowledge inside; `needs-config` = the game's
constants moved to `ps2project.toml`, **untested on a second game**; `reference` = a
worked example tied to Extermination. No file here was run against a real game tree
in this library; what was run is listed under "Tests".

Copy the folder (with `../common/ps2project.py`, and `../overlay/` if the game has
overlays) into the game repository as `tools/decomp/`. The tools assume the layout in
`pipeline.md` section 2 (`src/`, `build/...`, `config/`), with paths relative to the
folder that holds `ps2project.toml`.

## Files

| File | Purpose | Status | Reads | Adapt |
|---|---|---|---|---|
| `_project.py` | shared settings object `P` (paths, $gp, load segment, container argv) | generic | `ps2project.toml` | nothing |
| `build.py` | driver: `setup` (splat + fixups + objdiff.json), `expected`, `compile`, incremental `build`, `--single-file`; **the one builder of the expected object** | needs-config | splat `.s`, `src/*.c`, `[tool.build]`, `[container]` | compiler table, default flags, invented-symbol fixups, scratchpad extern list, libcalls |
| `asm_fixup.py` | VU0 lines the assembler rejects → raw words; drops lines after the end label | generic | splat `.s` | extend the mnemonic patterns if the assembler rejects more |
| `inject_relocs.py` | attaches `%gp_rel/%hi/%lo` relocations to compiled objects whose code was written as raw words | generic | splat `.s`, `build/obj` | nothing |
| `reloc_normalize.py` | respells the expected object's address references the way the compiled object does when both resolve to one address | generic | compiled object, normalized `.s` | nothing |
| `rel_order.py` | aligns the expected object's relocation order with the compiled one (only when text and relocation sets are equal) | generic | two objects | nothing |
| `tu_static.py` | removes same-TU static callee copies from a compiled object after proving each equals the original callee | needs-config | compiled + expected objects, original ELF | needs a compiler that emits one `.text` per function |
| `rodata_pin.py` | proves and plans the original address of a compiled object's local `.rodata`; splits data-region objects around pinned spans | needs-config | compiled objects, original ELF, `[tool.rodata_pin]` | explicit pins for unreferenced tables |
| `fill_unmatched.py` | one link object per function slot: compiled object or assembled original; size guard, local-data guard, pins | needs-config | `build/obj`, splat `.s`, `[tool.fill_unmatched]` | keep the hand lists empty |
| `strip_sections.py` | makes GNU-as and compiler objects linkable by the period linker: section removal, `.text` alignment, slot resize, GPREL16 pre-application, PC16 addend | needs-config | one object, `[target] gp` | the PC16 rule is linker-specific |
| `link.py` | generates the linker command file, runs the period linker, compares loadable bytes (a short link fails; a longer one passes only when every byte past the original's size is zero), checks pinned tables in the map | needs-config | `build/filler`, `[tool.link]`, `[paths]` | mwldmips `.lcf` only |
| `diff_link.py` | first differing byte, overall identity, per-unit size drift | needs-config | both ELFs, objects | nothing |
| `audit_link_provenance.py` | read-only: which object each slot really links (route), copy checks, optional objdiff cross-tab | needs-config | everything above | nothing |
| `verify.py` | per-unit objdiff percentages over a fresh unit list | generic | objects, objdiff-cli | nothing |
| `verify_all.py` | the gate: boot-elf, overlays, match + project stages from config; `--strict` | needs-config | `[tool.verify_all]` | add project stages |
| `reconcile_functions_csv.py` | derives the status column of the function table from markers, link routes and a fresh report | needs-config | `docs/FUNCTIONS.csv`, audit, report | merged tails; CSV needs `name` and `status` columns |
| `gen_asm_stubs.py` | writes an `// INCLUDE_ASM` stub for every function slot without a source | generic | splat `.s` | `--min-vram` / `[target] game_code_start` |
| `name_functions.py` | heuristic names: stdlib leaves, SDK banner helpers, string references | needs-config | original ELF, splat `.s`, `symbol_addrs.txt` | strip the string-quoting comments before committing |
| `name_fptr_tables.py` | finds function-pointer tables in the data and labels them | needs-config | original ELF, splat `.s` | nothing |
| `name_vtables_overlays.py` | overlay-dispatcher entry names and vtable-init clusters | reference | one game's dispatcher shape | rewrite pass 1 for your dispatcher |
| `callgraph.py` | call graph and data references from the `.s` tree; string resolution; callers check | generic | splat `.s`, an ELF | nothing |
| `repack_iso.py` | writes the relinked ELF (and rebuilt overlays) into a COPY of the user's ISO | needs-config | `pycdlib`, `[paths]`, `[overlays]` | sections to keep |
| `build_audit.py` | read-only audit of the ignored build trees: protected / in use / cited / candidate, duplicates, dangling citations | needs-config | `[tool.build_audit]`, Git | roots and protected paths |
| `test_reloc_normalize.py`, `test_tu_static.py`, `test_objdiff_config.py`, `test_build_audit.py` | unit tests on synthetic objects and trees (no disc data) | generic | nothing | nothing |

Not copied: `test_door_callback_reference.py` (needs the port's instruction oracle and
the original ELF; the technique belongs to the port's oracle tools).

## How these fit together

```
build.py setup      splat -> asm_fixup -> objdiff.json                       [host]
build.py build      per changed unit: normalize_asm -> assemble expected
                    -> compile (tu_static) -> inject_relocs
                    -> reloc_normalize -> rel_order -> cache                 [host + container]
verify.py           per-unit % (fresh unit list)                             [host]
fill_unmatched.py   rodata_pin plan -> per slot object -> strip_sections     [container]
link.py             linker script -> linker -> byte compare -> map check     [container]
verify_all.py       boot-elf (clean fill + link) | overlays | match | project stages
audit_link_provenance.py   which slots really link from C
reconcile_functions_csv.py status table = markers + routes + report
```

Needs, outside this folder: `build/jtblrodata/<name>.s` from
`../match/gen_jtbl_rodata.py` (per-function jump tables for the expected objects);
the toolchain container (`../../templates/config/toolchain/`,
`../../knowledge/compilers/toolchain_setup.md`); `objdiff-cli` at `tools/bin/`.
The matching-wave tools in `../match/` import `build.py` for `normalize_asm`,
`renormalize_expected` and the directive readers: keep those names.

## Config keys (see `../../templates/config/ps2project.toml`)

| Table | Keys | Used by |
|---|---|---|
| `[target]` | `gp` (required), `load_offset`, `load_vaddr`, `load_filesz`, `boot_elf_name`, `game_code_start`, `name` | strip_sections, link, rodata_pin, audit, naming tools, repack |
| `[paths]` | `original_elf`, `rebuilt_elf`, `splat_yaml`, `linker_script`, `rebuilt_iso`, `asm_code`, `symbol_addrs`, `functions_csv`, `objdiff_cli` | all |
| `[container]` | `runtime`, `image` | build, verify_all, repack |
| `[tool.build]` | `default_cflags`, `runner`, `default_compiler_exe`, `compiler_exes`, `eegcc_script`, `eegcc_tree`, `eegcc_alt_as_tree`, `asm_literal_fixups`, `literal_extern_addrs`, `libcalls` | build, link (libcalls) |
| `[tool.link]` | `linker`, `linker_flags`, `title`, `stack`, `stack_size`, `heap_size`, `align_segment`, `memory_regions`, `extra_abs_symbols` | link |
| `[tool.fill_unmatched]` | `cross_label_funcs`, `gprel_force_asm`, `size_drift_force_asm`, `weaken_symbols` | fill_unmatched, audit |
| `[tool.rodata_pin]` | `explicit_symbol_pins.<unit>` | rodata_pin |
| `[tool.reconcile_functions_csv]` | `merged_tails` | reconcile |
| `[tool.repack_iso]` | `keep_sections` | repack_iso |
| `[tool.build_audit]` | `roots`, `protected` | build_audit |
| `[tool.verify_all]` | `match_floor`, `strict`, `fill_jobs`, `overlay_build`, `compile_overlays`, `stage` (array) | verify_all |
| `[tool.name_vtables_overlays]` | `dispatcher` | name_vtables_overlays |

Environment: `PS2PROJECT` (config location), `PS2_BUILD_JOBS` (build parallelism;
`1` = serial), `VERIFY_FILL_JOBS`.

## Changes from the originals (behaviour kept unless listed)

- Every hard-coded ELF name, address, image name, compiler path and function list
  moved to `ps2project.toml`; the long removal histories in the force lists were
  replaced by a short note.
- `verify_all.py`: the three asset stages became config-defined stages; new
  `--strict`; the match stage pre-checks expected-object coverage; the boot-elf stage
  compares against the original's load size instead of a literal.
- `build.py`: the image digest lookup accepts docker's inspect output as well as
  Apple `container`'s; compiler install folders are derived from the exe paths.
- `callgraph.py strings`: reads the load segment from the ELF it is given.
- `repack_iso.py`: the overlay path passed to the extent lookup no longer starts with
  a doubled slash. That was tidiness, not a fix: the source project checked on
  pycdlib 1.16.0 that a doubled leading slash resolves to the same record.
- `link.py`: the byte compare fails a short link and a longer link with non-zero
  bytes past the original's size (ported from the source's 0183ab84; before it only
  the gate's boot-elf stage checked the size).
- `build_audit.py`: default roots and protected paths come from config (the original
  hard-coded two checkouts and four folder names).
- `gen_asm_stubs.py`: `--min-vram` replaces a literal SDK boundary.

## Tests (run in this library on 2026-12-05, Python 3.13, no disc data)

| Test | Result |
|---|---|
| `python3 test_reloc_normalize.py` | 7 tests OK |
| `python3 test_tu_static.py` | 9 tests OK |
| `python3 test_objdiff_config.py` | 5 tests OK |
| `python3 -B test_build_audit.py` | 21 tests OK (~19 s; creates temporary Git repositories) |
| `python3 -m py_compile` on every file | OK |
| import of every module against the example config; `link.generate_lcf()` output inspected | OK |

Not run: anything that needs a compiler, an assembler, a linker, splat output or a
game ELF.
