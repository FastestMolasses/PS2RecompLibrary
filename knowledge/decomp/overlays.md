# Runtime overlay modules: the second matching surface

Use this when the game loads code modules at run time (a folder of small binaries on
the disc, zero-size program headers in the boot ELF, calls to addresses outside the
boot image) and you want them rebuilt byte-identical and decompiled like the boot ELF.

Related: [pipeline.md](pipeline.md), [linker_and_layout.md](linker_and_layout.md),
[nearmiss_mechanism.md](nearmiss_mechanism.md), `../ps2/overlays_and_module_loading.md`
(how a native port represents and loads the same modules),
[matching_waves.md](matching_waves.md). Tools: `tools/overlay/`.

## 1. Recognizing overlays (PS2 / toolchain facts, with the Extermination evidence)

- The boot ELF has extra **PT_LOAD entries with file size 0**, all at one address,
  each with a different memory size: one slot per module. *Extermination: 19 slots at
  one address; the address equals the end of the boot image's memory (load address +
  memsz), i.e. the arena starts where the boot BSS ends.*
- A folder on the disc holds one small file per module; a filename table in the boot
  data lists them in slot order.
- The boot code calls **fixed absolute addresses** inside the arena from a dispatcher
  (a compare chain or table on an area/state id). Every module that serves a given
  state must provide its function at exactly that address: the layout inside a module
  is constrained by the interface, and names recovered in one module transfer to the
  same address in the others.
- CodeWarrior games use the **MWo3** container (magic at offset 0). Other toolchains
  use other containers; the method below does not depend on the format.

## 2. Discovering the container (method)

Do this on every module file, not on one:

1. Hex-inspect the first bytes: a magic, then a run of 32-bit fields, then a name.
2. Find the **size fields**: two or three values whose sum plus the header size
   equals the file size for every file (code size, initialized-data size); one more
   value much larger than the file (zero-initialized size, not stored).
3. Find the **load address**: one value identical across all files and equal to the
   address of the boot ELF's zero-size program headers.
4. Cross-check with the boot ELF: `memsz` of slot N must equal header + code + data +
   bss of the module whose id field is N. *This is also how you learn whether the
   header itself is loaded into memory* (Extermination: yes, memsz includes it).
5. Check the id field against the filename order (ids were dense 1..19 in filename
   order although the filenames were gap-numbered: the id, not the name, is the key).
6. Note a static-initializer range if the format has one; confirm in the loader later.

`inspect_mwo3.py` prints and verifies exactly these fields for MWo3 and can dump the
code and data parts for inspection (local only; never committed). The header is
**never stored in the repo**: the packer copies it from the user's own module.

MWo3 fields, in order after the 4-byte magic: module id, load address, code size,
initialized-data size, zero-initialized size, static-init start and end addresses, a
32-byte name; header size 0x40. (The same layout is described by public
CodeWarrior-overlay pattern files; we verified it on 19 files.)

## 3. Get the vram right before anything else

**Rule.** The address you give splat for the module's first payload byte must be the
address that byte **runs** at. If the loader copies the whole file (header included)
to the arena base, the payload runs at `base + header size`, not at `base`.

**Check, before generating any config:** take the boot ELF's call targets into the
arena and the module's own intra-module call targets. With the right vram they land on
function starts (a prologue, or the instruction after a return's delay slot). If every
target lands a constant distance into a function, the vram is off by that constant.

**Cost of getting it wrong (Extermination).** The per-overlay splat configs mapped the
payload to the arena base while the code runs 0x40 (the header size) higher. The
pipeline stayed byte-identical (assembled bytes do not care), so nothing failed, and
the error was built on for months:
- splat opened a new "function" at every intra-overlay call target, 0x40 into the real
  callee: 63 pieces for 49 real functions in one module;
- every name is 0x40 lower than the address the code uses; status docs carry two
  address columns (runtime and link);
- a per-function harness (`overlay_match.py`) had to regroup pieces into functions;
- the fill step grew "absorption" (a compiled function covers the pieces it spans, and
  the absorbed names become absolute symbols);
- compiled jump tables needed a dedicated pinning tool that adds the bias to exactly
  the right addends (`jt_pin.py`);
- the early format notes described the 0x40 zero words at the start of the code as a
  "nop sled / vector area" and gave function addresses 0x40 low; they stood in the
  source doc next to the later, correct statement until its audit of 2026-12-05 put a
  banner on each (the addresses in those sections are link addresses; run = link + 0x40).

`tools/overlay/` is the pipeline *with* that bias, kept because it is proven
byte-identical on 19 modules. For a new game, set the splat segment's vram to the run
address (**unverified** here: we never rebuilt the Extermination pipeline that way, but
every workaround above exists only because of the bias). With zero bias:
`plan_absorption` has nothing to absorb, `overlay_match.py`'s regrouping is the
identity, and the boot ELF's `rodata_pin.py` method applies to modules unchanged.

## 4. Per-module splat config (`gen_splat_yaml.py`)

Generated from each module's header, one yaml per module:
- segment 1: the header as a binary blob (not code, not linked; the packer prepends
  the user's own header);
- segment 2: `code` at the payload offset with the module's vram and `bss_size`, one
  `c` subsegment for the code and a `.data` subsegment at code-size offset;
- per-module build and asm folders (`build/overlays/<NAME>/...`), own
  `undefined_*_auto` files;
- `symbol_name_format` with a **per-module prefix**: all modules share one address
  range, so unprefixed `func_<addr>` names collide across modules;
- the boot ELF's `gp_value` (modules run with the same `$gp`);
- a per-module `symbol_addrs` file with at least one symbol (splat 0.40 needs one and
  rejects `#` comment lines there);
- no hash of the original in the config.

## 5. Build: fill and link (`fill_overlay.py`, `link_overlay.py`)

Same idea as the boot ELF ([linker_and_layout.md](linker_and_layout.md)): one object
per splat piece, compiled object preferred, original assembly otherwise, whole-module
byte comparison. Differences and the fixups they needed:

| Step | Fixup | Reason (kind) |
|---|---|---|
| before assembly | VU0 lines → raw words from the line's byte comment | GNU as rejects the operand syntax (tool) |
| before assembly | local labels referenced from another piece are renamed non-local and exported | splat splits at function boundaries but branches cross them; local labels do not survive per-object assembly (tool) |
| assemble | keep local labels in the symbol table | the relocatable link must resolve cross-piece branches |
| every object | `strip_sections.py` with the slot size; the **last** piece's slot runs to the end of the code section (from the header) | trailing zero pad after the last function is part of the module |
| compiled objects | rewrite the ELF header's ABI flags to the assembler's | CodeWarrior objects are marked EABI64, GNU-as objects O32; GNU ld refuses to mix them; bytes and relocations are unaffected (tool) |
| compiled objects | merge several `.text` sections into one with a relocatable link of the object alone, and assert the merged size | mwcc 2.3.3 emits one `.text` per function; the later fixups act on one `.text` |
| compiled objects | absorption of following pieces (bias workaround, section 3) | |
| data | splat's data files are renamed `data_section_N` | names starting with a digit or containing a dot are not usable object names |
| link 1 | relocatable (`-r`) link of all code objects into one | resolves cross-piece local-label branches |
| link 1 → 2 | **PC16 fix for GNU ld**: branch fields left 0 by the assembler for cross-object branches are set to -1 | GNU ld computes `(S + A - P) / 4`; the branch needs `(S - P - 4) / 4`. This is the mirror image of the mwldmips fix; derive it per linker |
| link 2 | generated GNU ld script: inputs by absolute path, code then data then bss (not loaded), discard everything else; absolute symbols for every boot-ELF address the module references | |
| absolute symbols | from splat's auto files, from address-named symbols in the `.s`, **and from the undefined symbols of compiled objects**; runtime helpers the compiler calls by name are configured (`[overlays.extra_abs_symbols]`) | C can reference a global that no `.s` mentions; a float-to-unsigned cast emits a call by name |
| after link | extract code and data by **section headers** (not program headers: the linker's load segment may start at an aligned lower address); prepend the user's header; compare payload and whole file | |

Why GNU ld: the period linker crashed on small links under the emulation stack
([linker_and_layout.md](linker_and_layout.md) section 2). GNU ld is byte-identical
here because nothing linker-specific is left in the objects (gp-relative relocations
are pre-applied, absolute symbols are identical, no linker-transformed instructions).

## 6. Compiled jump tables in a module (`jt_pin.py`)

Same proof as the boot ELF's `rodata_pin.py` (prove one original address per local
`.rodata` section from the original instruction pairs, prove the resolved bytes equal
the original, carve the data object, place the compiled section there, check the
map), expressed through a GNU ld script: the pinned section is renamed to a unique
name in a link copy of the object so the script can place it by name between the
pieces of the split data object. With Extermination's link bias the table address
pairs and the table entries (run addresses of case labels) also get the bias added to
their in-place addends. A table that cannot be proven **stops the link** (there is no
correct placement for it), unlike the boot ELF where the function falls back to
assembly.

## 7. Matching workflow for module code

1. C goes to `src/overlays/<NAME>/<piece name>.c` with the usual leading directives
   (default flags here `-O4,p -sdatathreshold 4`; module-local globals are outside the
   gp window, so files that touch them need threshold 0 to get address pairs).
2. `compile_overlay_src.py <NAME>` in the container. **The gate's overlay stage does
   not compile overlay C** (unless configured to): compile first.
3. Delete the function's cached filler object. The fill caches assembled objects by
   mtime; a stale one silently resurrects a dropped candidate. `compile_overlay_src`
   removes objects whose source was removed or became NEARMISS, for the same reason.
4. `link_overlay.py <NAME>`: PASS on the whole module is the match.
5. Per-function scoring before that: `overlay_match.py` (`list`, `prep`, `check`)
   builds a relocation-free expected object per real function from the user's own
   module, compiles the candidate, resolves its relocations to absolute addresses the
   way the link does, and scores with objdiff. A dispatcher reads 99.98 there
   ("rodata needs pin"); the linked module is the proof.

Traps:
- **A per-candidate object check is not enough.** A bulk generator's "100%" was wrong
  because splat had folded a stray basic block into the slot. Always confirm with the
  whole-module link, and bisect-and-drop when a batch fails.
- Shared fragments: a prologue-less epilogue fragment that splat split off as a
  "function" appeared in eight modules. Treat such a piece as part of a neighbour
  until shown otherwise (**unverified** which neighbour in each module).
- The same function often exists in several modules at the same address with the same
  bytes: match once, copy, verify each module's link.

Bulk generators (reference tools):
- `gen_pure_c.py`: recognizes a handful of tiny shapes (empty stub, return constant,
  return a global or its address, store a constant, call-and-return-1 wrappers),
  writes C, compiles, compares text bytes and relocation targets against the
  assembled reference, then runs the whole-module link and bisects. It exhausted the
  small-leaf surface quickly; the rest needed per-function work.
- `gen_asm_void.py`: wraps original instructions in compiler `asm` bodies. It "matched"
  many functions and is the origin of the asm-body problem
  ([nearmiss_mechanism.md](nearmiss_mechanism.md) section 6). Do not use it to commit
  files. One technical finding from it: an address pair built in one register and
  completed in another (across a call's delay slot) cannot be written with the
  compiler's load-address pseudo, so those need real C.

## 8. Per-module status docs

One short doc per module worked well (19 of them here). Contents that earned their
place:
- what the module is in game terms and how it is reached (one paragraph);
- module facts: id, code/data/bss sizes, file size, the address convention in use;
- split handling: how many pieces regroup into how many functions, which pieces are
  fake splits, whether any slot hides a second function;
- a table: run address | source file | status (linked C / NEARMISS with residual
  class / assembly) | objdiff;
- which compiled functions carry pinned tables and where;
- the idioms that closed residuals in this module (links into the idiom catalogue);
- the remaining near-misses with what was tried.
Keep the cross-module facts (container, pipeline, contract table) in one overlays doc
and link to it; do not repeat them 19 times.

## 9. Repack

`link_overlay.py` writes the rebuilt module beside its build tree; it must be exactly
the original size (bss is never stored). `tools/decomp/repack_iso.py --overlays` swaps
rebuilt modules into a **copy** of the user's ISO for an emulator run.

## 10. Checklist for a new game

1. Find the slots in the boot ELF's program headers and the module folder on disc.
2. Decode the container on all files; verify the size invariant and the memsz cross-check.
3. Decide the run address of the first payload byte; run the call-target check
   (section 3); only then generate splat configs.
4. Zero-C build of every module byte-identical (fill + link), wired into the gate.
5. Name interface functions from the boot dispatcher; transfer names across modules.
6. Match per function; whole-module link as the proof; status doc per module.

## Sources

- `tools/overlay/build.py`, `extract_overlays.py`, `inspect_mwo3.py`, `pack_mwo3.py`,
  `gen_splat_yaml.py`, `compile_overlay_src.py`, `fill_overlay.py`, `link_overlay.py`,
  `jt_pin.py`, `overlay_match.py`, `gen_pure_c.py`, `gen_asm_void.py`;
  `tools/decomp/repack_iso.py`, `name_vtables_overlays.py` (Extermination decomp @ 61be81f3)
- `docs/OVERLAYS.md`, `docs/AREA01_OVERLAY_C.md`, `docs/AREA13_OVERLAY.md`
- `config/overlays/` (structure only)
