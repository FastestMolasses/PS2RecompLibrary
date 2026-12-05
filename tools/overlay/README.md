# tools/overlay: rebuild runtime overlay modules byte-identical

Our own scripts from the Extermination decomp (`tools/overlay/*` @ 61be81f3),
parameterized through the `[overlays]` table of `ps2project.toml`. Method and lessons:
`../../knowledge/decomp/overlays.md`. Port-side view of the same modules:
`../../knowledge/ps2/overlays_and_module_loading.md`.

**Read this first.** These tools are proven on 19 MWo3 (CodeWarrior) modules, but
they embody one project's address convention: the module payload is linked at the
arena base and **runs one header (0x40) higher**. Several mechanisms exist only
because of that bias (piece absorption in `fill_overlay.py`, the regrouping in
`overlay_match.py`, the biased addends in `jt_pin.py`). For a new game, check the run
address before generating splat configs (`overlays.md` section 3); with a correct
address most of that machinery is idle. None of these files has run on a second game.

They import `../decomp/_project.py` and `../decomp/strip_sections.py`,
`../decomp/rodata_pin.py`: copy both folders.

## Files

| File | Purpose | Status | Adapt |
|---|---|---|---|
| `_ovl.py` | shared overlay settings (arena, names, folders, compilers, helper symbols) | generic | fill `[overlays]` |
| `build.py` | driver for one or all modules: extract → splat yaml → splat → fill → link; prints `N/N overlays passed` (the gate parses it) | needs-config | names and ISO from config |
| `extract_overlays.py` | copies the module files out of the user's ISO (`pycdlib`) | needs-config | disc folder / pattern |
| `inspect_mwo3.py` | prints and verifies an MWo3 header; optional split into code and data for local inspection | generic | MWo3 only |
| `pack_mwo3.py` | prepends the user's own header to a raw payload and compares with the original | needs-config | MWo3 only |
| `gen_splat_yaml.py` | per-module splat yaml and symbol file from the header | needs-config | MWo3 only; **sets vram = load address** (see above) |
| `compile_overlay_src.py` | compiles `src/overlays/<NAME>/*.c` with per-file directives; removes stale and NEARMISS objects (marker read from the first non-empty line, like the three boot-ELF copies of that test; write it on line 1) | needs-config | compiler table from `[tool.build]` |
| `fill_overlay.py` | per-piece link objects: pre-assembly fixups (VU0 → raw words, cross-file local labels), ABI-flag normalization and `.text` merging for compiled objects, absorption plan, data objects | needs-config | MWo3 header for the code end |
| `link_overlay.py` | GNU ld link: relocatable merge, PC16 fix, generated script with absolute symbols, table pinning, payload extraction, header prepend, byte comparison | needs-config | helper symbols, arena bounds |
| `jt_pin.py` | proves and places compiled jump tables at their original addresses through the ld script | reference | the bias constant; the method equals `../decomp/rodata_pin.py` |
| `overlay_match.py` | per-function harness: regroups splat pieces into real functions, builds a relocation-free expected object, compiles and scores a candidate (`list`, `prep`, `check`) | needs-config | bias constant; needs `rabbitizer` and objdiff-cli on the host |
| `gen_pure_c.py` | bulk matcher for tiny leaf shapes; verifies text + relocations, then the whole-module link, bisecting failures | reference | hard-codes the default compiler invocation |
| `gen_asm_void.py` | bulk generator of compiler `asm` bodies from the original instructions | reference | **do not use it to commit files** (`../../knowledge/decomp/nearmiss_mechanism.md` section 6) |

## How these fit together

```
extract_overlays.py   user's ISO copy -> extract/<disc dir>/<NAME>.<ext>      [host]
gen_splat_yaml.py     header -> config/overlays/<NAME>.yaml + symbol file     [host]
splat                 -> build/overlays/<NAME>/asm/...                        [host]
compile_overlay_src   src/overlays/<NAME>/*.c -> build/overlays/<NAME>/obj    [container]
fill_overlay.py       pieces -> build/overlays/<NAME>/filler/*.o              [container]
link_overlay.py       jt_pin -> ld -r -> PC16 fix -> ld -> extract -> header
                      -> compare with the user's module                       [container]
build.py --all        all of the above per module; summary line for verify_all
overlay_match.py      per-function scoring while matching                     [host + container]
../decomp/repack_iso.py --overlays   rebuilt modules into an ISO copy
```

Things that bite:
- The gate's overlay stage does not compile overlay C (unless `[tool.verify_all]
  compile_overlays = true`); run `compile_overlay_src.py` first.
- The fill caches assembled objects by mtime; delete a function's cached filler
  object when its candidate is dropped.
- A per-candidate "100%" is not the proof; the whole-module link is.

## Config keys

`[overlays]`: `arena_base` (required), `arena_end`, `header_size`, `disc_dir`,
`file_glob`, `extract_dir`, `default_cflags`, `names`, `extra_abs_symbols`.
Also `[target] gp`, `[paths] rebuilt_iso`, `[container]`, and the compiler keys of
`[tool.build]`. Template: `../../templates/config/ps2project.toml`.

## Tests

No unit tests exist for these tools. In this library: every file passes
`python3 -m py_compile`; every module imports against the example config; the
generated splat yaml and ld script headers were inspected. Nothing was run against a
module, a compiler or a linker.
