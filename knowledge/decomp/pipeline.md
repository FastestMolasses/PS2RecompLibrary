# The matching-decomp build pipeline, end to end

Use this when you stand up the build for a new PS2 game, when a number from the build
surprises you, or when you must change one stage and need to know what depends on it.
It describes the loop that kept one blind decomp (no symbols, no DWARF) byte-identical
for its boot ELF and 19 overlays; every stage names the tool in `tools/decomp/`.

Related: [linker_and_layout.md](linker_and_layout.md) (the link half in detail),
[splat_and_symbols.md](splat_and_symbols.md), [metrics_and_gates.md](metrics_and_gates.md),
[nearmiss_mechanism.md](nearmiss_mechanism.md), [tu_boundaries.md](tu_boundaries.md),
[overlays.md](overlays.md), [playbook.md](playbook.md) (the narrative lessons),
[matching_waves.md](matching_waves.md) (how candidates are produced and integrated).

## 1. The loop in one picture

```
user's disc ──► boot ELF (git-ignored)
                  │  splat split  (config yaml + symbol_addrs.txt)          [host]
                  ▼
        build/asm/.../<func>.s   one file per function slot, bytes in comments
                  │  asm_fixup.py (VU0 lines -> .word, trailing lines cut)   [host]
     ┌────────────┴─────────────────────────────┐
     ▼ expected side                            ▼ compiled side
 normalize_asm() -> build/.asmnorm/<f>.s      src/<f>.c  (+ leading // directives)
 assemble        -> build/expected/<f>.o      compile  -> build/obj/<f>.o     [container]
     │                                          │ tu_static.py (optional)
     │◄── reloc_normalize + rel_order ──────────┤ inject_relocs.py
     ▼                                          ▼
              objdiff (unit = one function; objdiff.json is generated)
                                │
            fill_unmatched.py: per slot, compiled object OR original .s      [container]
                                │  strip_sections.py on every object
                                ▼
            link.py: generated linker script, period linker, byte compare    [container]
                                ▼
            verify_all.py: boot ELF, overlays, match floor, project stages
```

Two independent proofs come out of it, and they are not interchangeable:
- **objdiff** compares one compiled object with one expected object (instructions and
  relocations). It is the per-function metric.
- **The linked image** compared byte for byte with the original is the only proof the
  whole thing is the game. A unit can be 100% in objdiff and still break the image
  ([metrics_and_gates.md](metrics_and_gates.md), "What 100% does not prove").

## 2. Layout convention the tools assume (project convention)

| Path | Content | Committed? |
|---|---|---|
| `ps2project.toml` | game identity for every tool (`templates/config/ps2project.toml`) | yes |
| `config/<elf>.yaml`, `config/symbol_addrs.txt`, `config/asm_prelude.inc` | splat config, names, assembler prelude | yes |
| `config/<boot ELF>` (or wherever `[paths] original_elf` points) | the user's own ELF | **never** |
| `src/<name>.c` | one file per function slot; first line may be a stub marker | yes |
| `build/asm/` | splat output | never (disc-derived) |
| `build/.asmnorm/`, `build/expected/`, `build/obj/`, `build/filler/`, `build/jtblrodata/` | normalized asm, target objects, compiled objects, link objects, per-function jump tables | never |
| `build/.unitcache.json` | incremental-build cache | never |
| `elf/` | the relinked ELF and its map | never |
| `objdiff.json` | generated unit list for the interactive objdiff | generated; may be committed, never trusted as the unit list |

One function = one `src/<name>.c` = one objdiff unit = one link object. That is not how
the original was built (see [tu_boundaries.md](tu_boundaries.md)), but it makes every
function a claimable unit and keeps the link order trivially equal to address order.

## 3. Stage by stage

### 3.1 Disc to boot ELF
Extract the boot ELF named in `SYSTEM.CNF` from the user's own disc and pin its serial,
size and SHA-1 in the project docs and in `ps2project.toml` (`[target]`). Everything
below assumes exactly one build. Read `.comment` for the compiler before choosing a
toolchain (see `../compilers/`). *Project convention; evidence: the pinned-identity block
every Extermination tool relied on.*

### 3.2 splat
- Config: `templates/config/splat.yaml`. The options that mattered: `platform: ps2`,
  the right `compiler`, `gp_value`, `disassemble_all: True`, `create_c_files: False`
  (splat must never write into `src/`), all output paths under `build/`, `subalign: 2`.
- For a stripped ELF with one PROGBITS blob there are no file boundaries: one `code`
  segment with one `c` subsegment; splat auto-detects functions and also emits the
  data region as units (first label `dlabel`). Those data units are what later keeps
  data byte-identical: they are assembled and linked in address order like functions.
- Run it as a module of the venv interpreter (`python -m splat split <yaml>`), with
  stdin closed. *Tool behaviour: a venv's `splat` launcher keeps the shebang of the
  place the venv was created; a moved checkout ran another tree's Python (Extermination,
  recorded in build.py).*
- splat rewrites every `.s` on each run, so `build.py setup` re-applies `asm_fixup.py`
  afterwards. It does **not** delete `.s` files of names that no longer exist:
  see "phantom units" in [splat_and_symbols.md](splat_and_symbols.md).

### 3.3 The expected object — one builder, used by everyone
`build.py normalize_asm(name)` is the single definition of "the target". Every other
path (integrators, permuter wrappers, agents' scratch harnesses) must call it or read
`build/.asmnorm/<name>.s`; a hand-copied assemble command in a second tool drifted and
filed six real matches as near-misses (playbook, "Keep ONE definition").

What it does, in order, and why (each is a fixup found the hard way):

| # | Fixup | Reason | Kind / evidence |
|---|---|---|---|
| 1 | VU0 accumulator and divide registers get their `$` prefix | splat prints them bare; binutils rejects them; **`as` deletes its output on error**, so the unit silently loses its target object | tool behaviour (splat + binutils); 23 units lost objects on every full build |
| 2 | Invented-symbol repairs (`[tool.build] asm_literal_fixups`) | splat turned a plain immediate into `%hi/%lo(D_x)`; the target then carries a relocation no C can produce | tool behaviour (splat); see [splat_and_symbols.md](splat_and_symbols.md) |
| 3 | Hoisted `%hi` re-symbolized (`_symbolize_hoisted_hi`) | splat pairs `%hi`/`%lo` by proximity and leaves a far `%hi` as a bare constant; objdiff then shows one relocation mismatch forever | tool behaviour; fired on 11 sites in 10 functions |
| 4 | Scratchpad literals symbolized **per file** (`_symbolize_scratchpad`, `// SPAD:` / `// NOSPAD:`) | the original relocated accesses to named scratchpad words; splat renders them as literals. Only applied where the file's C names `D_<addr>` in code, because matched files that spell literals need literal targets | project convention; a global switch broke ~20 to 35 matched files |
| 5 | ee-gcc soft-float calls spelled by libcall name (`_symbolize_softfloat`) | ee-gcc emits calls to its double runtime by name; the symbol map knows them by address | compiler behaviour (ee-gcc 2.9-991111); only for `// COMPILER: eegcc` units that use `double` and do not name the address |
| 6 | The function's own jump tables appended (`build/jtblrodata/<name>.s`) | a switch table is `.rodata` of the function's own object; without it the table is an undefined external and the dispatch relocation can never match | compiler behaviour; unlocked a class recorded as impossible for two sessions |
| 7 | After compiling: address spellings respelled to the compiled form when both resolve to the same address (`reloc_normalize.py`) | objdiff compares relocation symbol names; `D_base+0x10` vs `D_base10`, literal vs symbol, split gp-relative bytes are the same bytes after linking | tool behaviour (objdiff); never touches an instruction whose upper 16 bits differ |
| 8 | After compiling: relocation **order** aligned with the compiled object when text bytes and the relocation multiset are equal (`rel_order.py`) | objdiff pairs each HI16 with the next LO16; two assemblers emit the same set in different order | tool behaviour (objdiff + REL relocations) |

Assembler invocation: `mipsel-linux-gnu-as -march=r5900 config/asm_prelude.inc
build/macro.inc <normalized .s>`. `-march=r5900` also sets the ELF flag objdiff uses
to pick its EE disassembler; without it COP2 loads and stores show under generic names
and confuse the per-instruction diff even when bytes match. The prelude sets
`noreorder`, `noat`, `nomacro` (splat writes delay slots literally; a reordering
assembler would re-fill them).

Jump tables: `tools/match/gen_jtbl_rodata.py` writes `build/jtblrodata/<name>.s`. A
function with N tables needs N **separate sections all literally named `.rodata`**
(GNU as `unique,<id>` form), each starting at offset 0: one concatenated section caps
near 99.96% (objdiff resolves local data by section and offset), and uniquely *named*
sections score worse. *Compiler behaviour (mwcc emits one local object per table);
measured on two functions.*

Never guard target objects with "build only if missing". A stale target from before a
fixup is exactly the failure the single builder exists to prevent.

### 3.4 Compile
Directives live in the file's **leading comment block** (scan the whole block; an early
`break` on the first non-directive comment silently dropped flags from 628 files):

| Directive | Meaning |
|---|---|
| `// INCLUDE_ASM ...` / `// NEARMISS ...` on the **first non-empty line** | not compiled, not an objdiff unit; the slot links from the original `.s` ([nearmiss_mechanism.md](nearmiss_mechanism.md)) |
| `// COMPILER: <key>` | which compiler build (`[tool.build.compiler_exes]`; `eegcc` routes to the ee-gcc wrapper) |
| `// CFLAGS: ...` | replaces the default flags for this file |
| `// EEGCC_AS: 2.96` | alternative assembler for an ee-gcc file |
| `// TU_STATIC: callee ...` | same-TU static callees ([tu_boundaries.md](tu_boundaries.md)) |
| `// SPAD: 0x7000....` / `// NOSPAD: ...` | widen or narrow scratchpad symbolization for this file's target |

Rules:
- Route per file, never switch the project default to chase a few functions.
- Compile failures must not kill the batch (`;` not `&&`): a missing object simply
  falls back to the `.s` at link. But delete the old object before compiling, so a
  failed compile cannot leave a stale one behind.
- After compiling, `inject_relocs.py` attaches `%gp_rel/%hi/%lo` relocations to
  objects whose code was written as raw words (inline-asm bodies cannot carry them),
  only where the object's word equals the original word, and zeroes the immediate
  (the linker and `strip_sections` treat it as a REL addend).
- An empty `MWCIncludes` directory silences CodeWarrior's per-unit warning (4,300 of
  6,700 log lines) without changing objects.

### 3.5 objdiff
- `objdiff.json` is **generated** from the current sources (`build.py objdiff`), and
  every report tool regenerates the unit list instead of reading the file: a unit that
  became a stub must drop out even while its old objects exist
  (`test_objdiff_config.py`).
- Unit model: `target_path = build/expected/<n>.o`, `base_path = build/obj/<n>.o`,
  `custom_make` = `build.py --single-file` (one compile in the container).
- objdiff-cli runs natively on the host (a macOS binary there); it cannot run inside
  the Linux toolchain container, so in-container generators compare text bytes and
  relocation lists themselves.

### 3.6 Fill the unmatched (`fill_unmatched.py`)
Per function slot, in this precedence (it is also what `audit_link_provenance.py`
reports as the "route"):

1. on an explicit force list (`gprel_force_asm`, `size_drift_force_asm`) → original `.s`
2. source is `INCLUDE_ASM` or `NEARMISS` → original `.s`, **never** an old `build/obj` object
3. compiled object carries `.rodata/.data/.sdata` and `rodata_pin` could not prove one
   original address for it → original `.s` (local-data guard)
4. compiled `.text` larger than the slot → original `.s` (automatic size guard)
5. compiled object exists → copy it
6. otherwise → original `.s`

Then every object goes through `strip_sections.py` with the slot size
([linker_and_layout.md](linker_and_layout.md)). Guards 3 and 4 are measured, not
listed: a hand list cannot cover a unit that only just became compilable, which is
when these bite.

### 3.7 Link and compare (`link.py`)
Generates the linker script (function order = address order; absolute definitions for
every address-named symbol), runs the period linker, compares the loadable bytes, and
checks the map for every pinned table. Details in
[linker_and_layout.md](linker_and_layout.md).

### 3.8 The gate (`verify_all.py`)
Stage table and rules in [metrics_and_gates.md](metrics_and_gates.md). Commit only when
the boot-ELF stage says byte-identical, including for comment-only edits in `src/`.

## 4. Commands

```bash
# host (native): splat + fixups + objdiff.json; needed when the set of units changes
.venv/bin/python tools/decomp/build.py setup
# host drives the container: incremental build of changed units
.venv/bin/python tools/decomp/build.py build            # --force rebuilds everything
# the gate
.venv/bin/python tools/decomp/verify_all.py --strict
# where are we (per-unit list)
.venv/bin/python tools/decomp/verify.py --threshold 100
# which object does each slot really link
python3 tools/decomp/audit_link_provenance.py --match-report scratch/verify_report.json
```

Where each runs: splat, objdiff-cli, the Python drivers and all pure-Python ELF tools
run natively (arm64 macOS or Linux). The compilers (32-bit Windows PEs under
wibo/qemu), the MIPS binutils and the period linker run in the Linux toolchain
container (built for the host architecture; the x86 programs run under qemu user mode
inside it, [../compilers/toolchain_setup.md](../compilers/toolchain_setup.md)); the
drivers start it (`[container]` in `ps2project.toml`).

## 5. The incremental build cache

*Design (tools/decomp/build.py, "incremental build"); evidence: equal trees by
`diff -rq` against a cold build after each kind of edit.*

- A unit's three outputs (`build/obj/<n>.o` after reloc injection, `build/expected/<n>.o`
  after respelling and reordering, `build/.asmnorm/<n>.s`) are a pure function of a
  **key** (sha256) over: cache version; container image digest; compiler key, flags and
  directives; the code of `build.py`, `inject_relocs.py`, `reloc_normalize.py`,
  `rel_order.py`; the source file **and every file it includes, transitively**; the
  compiler's install tree and the PE runner; the expected-side inputs (the splat `.s`,
  the jump-table file, `macro.inc`, the prelude). For a `TU_STATIC` unit also
  `tu_static.py`, `rodata_pin.py`, the original ELF and each callee's inputs.
- A unit is rebuilt when its key changed **or** when its outputs no longer hash to what
  the cache recorded (something else rewrote or deleted them).
- A dirty unit runs the full pipeline. A `TU_STATIC` unit's callees get their expected
  object rebuilt from scratch too, because the guard reads it before respelling.
- An unknown image digest never cache-hits (a random value is used).
- Units that left the unit list are dropped from the cache; the first cold run removed
  128 stale compiled and 178 stale expected objects.
- `compile` and `expected` subcommands stay full runs; `build --force` ignores the cache.

Timings (Extermination, M1 Pro, 2,777 units, other work running on the machine):

| Run | Wall |
|---|---|
| Full build before parallel jobs (one unit at a time in the container) | 625 s |
| Full build, 8 jobs in one container (`xargs -P`) | 119 to 184 s |
| No-op incremental build | 1.5 s |
| One unit touched | 4.6 s |
| One shared include touched (4 units) | 4 s |
| Gate, fill with 1 job / 8 jobs | 155 s / 63 to 91 s |
| of which: clean fill (3,011 objects, 8 jobs) | 26 to 32 s |
| of which: link (period linker under qemu, single-threaded ~22 s; Python ~7 s) | ~29 s |

Things that made it fast without changing a byte: one container invocation per build
with the command list in a file (no argument-length limit, no per-unit container
start), 8 parallel jobs, parallel assembly in the fill. Things deliberately **not**
done: dropping `--clean` from the gate's fill (it would trade the clean proof for an
mtime test that does not see edits to the force lists).

## 6. Order of work for a new game

1. Pin the target; write `ps2project.toml`.
2. splat config; `build.py setup`; fix what the assembler rejects in `asm_fixup.py`.
3. `gen_asm_stubs.py`: a committed `INCLUDE_ASM` stub per function slot.
4. `fill_unmatched.py` + `link.py` with **zero** C: the image must already be
   byte-identical from the original assembly alone. Every later failure is then a
   property of a compiled object, not of the pipeline. (This is also the cheapest
   place to find linker quirks; see [linker_and_layout.md](linker_and_layout.md).)
5. One trivial leaf to objdiff 100% and linked from C (check the route with
   `audit_link_provenance.py`).
6. Run the audits in [metrics_and_gates.md](metrics_and_gates.md) before trusting any
   progress number; sweep for invented symbols ([splat_and_symbols.md](splat_and_symbols.md)).
7. Then the matching waves.

## Sources

- `tools/decomp/build.py`, `fill_unmatched.py`, `link.py`, `strip_sections.py`,
  `inject_relocs.py`, `reloc_normalize.py`, `rel_order.py`, `asm_fixup.py`,
  `gen_asm_stubs.py`, `verify.py`, `test_objdiff_config.py`; `tools/verify_all.py`;
  `tools/match/gen_jtbl_rodata.py` (Extermination decomp @ 61be81f3)
- `docs/PS2_DECOMP_PLAYBOOK.md`, `docs/PIPELINE_PERF.md` (sections 1, 3 P4, 6),
  `docs/fanout/MATCHING_REFERENCE.md` (sections 3 to 5), `docs/LINKER.md`
- `config/SCUS_971.12.yaml`, `config/asm_prelude.inc` (structure only)
- project memory: cleanbuild-byteid-broken, verify-all-match-stage-stale,
  include-asm-first-line
