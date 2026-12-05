# splat, symbols and names: failure modes and the tools around them

Use this when a function sits at 99.9x% on a relocation or an address form, after any
rename or re-split, when you name functions in a stripped binary, or when a status
table disagrees with the build. Most "compiler walls" in a blind decomp turned out to
be input defects of the kinds listed here.

Related: [pipeline.md](pipeline.md) (where each repair is applied),
[metrics_and_gates.md](metrics_and_gates.md), [tu_boundaries.md](tu_boundaries.md)
(split and merged functions), [playbook.md](playbook.md) sections 1b, 2, 2a-bis,
`../compilers/walls_and_overturned_walls.md`.

## 1. First rule

When a function resists and the residual is a **relocation, an addressing form, a
whole category of constant, or a symbol name**, suspect the pipeline before the
compiler. Extermination counted seven input defects in one session, each presenting as
a compiler limitation, and three "proven impossible" verdicts that were false.

Repair the **expected object**, not the source, and only when you can state from
evidence how the original compiler saw the address. Rewriting a symbolization you
cannot justify is gaming the metric.

## 2. splat failure modes (tool behaviour; splat 0.40 era, spimdisasm output)

| # | What splat does | Tell | Repair | Yield (honest) |
|---|---|---|---|---|
| 1 | **Invents a symbol** by pairing an upper-half load with an unrelated later add (a delay loop's counter with the loop body's decrement) | the "symbol" is below the load address, or equals a round number minus one | literal replacement in the normalized asm (`[tool.build] asm_literal_fixups`); output bytes are identical, only the relocation goes | removed a false-mismatch class; promoted no function by itself |
| 2 | **Turns a small offset into a symbol** in a hardware/mirror region (base + 0x10 rendered as the low half of an address in the uncached mirror) | the "symbol" lies in a mirror or I/O region and is used as an immediate | same | one function 99.72 → 100 |
| 3 | **Splits a data label**: mints a symbol for `base + 8` that the compiler addressed as a member of `base` | both addresses are legitimate | do **not** rewrite globally; `reloc_normalize.py` respells per site when the compiled side resolves to the same address | removes name-only residuals |
| 4 | **Fails to symbolize a hoisted `%hi`** (far from its `%lo`: out of a loop, above a branch) and writes the bare constant | one lonely relocation mismatch among correctly paired references to the same symbol; 99.99x% | `_symbolize_hoisted_hi`: rewrite only when a **later** instruction uses the low half of a symbol **through the same register** and the symbol's high half equals the immediate (with the sign carry). The low half has two shapes (an add-immediate and a load/store offset); a detector for one finds nothing | 11 sites in 10 functions; one reached 100, nine now measure real residuals |
| 5 | **Leaves scratchpad (0x7000xxxx) accesses as literals** in store pairs even where it symbolizes the same address in an address-of pair | a function carries both spellings of one address | per file: the C names the extern and the target is symbolized for that file only (`// SPAD:`); never global | per-address; measure each ([pipeline.md](pipeline.md) 3.3 #4) |
| 6 | **Prints VU0 special registers without their prefix**; emits VU0 operand syntax GNU as rejects | assembler error; the unit's expected object vanishes (as deletes its output) | `asm_fixup.py` (unassemblable VU lines become raw words from the line's own byte comment) and the builder's register-prefix patterns, anchored to a VU mnemonic | restored 23 target objects |
| 7 | **Adds a trailing context instruction after the function's end label** | expected `.text` larger than the function; section-level mismatch | `asm_fixup.py` drops instruction lines after the end label | n/a |
| 8 | **Splits one function in two** where no call targets the second half | head has no return, tail has no prologue, tail has zero call references | explicit `size:` in `symbol_addrs.txt` ([tu_boundaries.md](tu_boundaries.md)) | structural |
| 9 | **Splits at every call target** when the segment's vram is wrong by a constant | every intra-module call lands a fixed distance into the callee | fix the vram ([overlays.md](overlays.md), "Get the vram right") | whole module |
| 10 | **Emits two files for one address** (a named symbol and its `func_<addr>` alias) | two `.s` with the same first address | de-duplicate by address, prefer the named one | n/a |
| 11 | **Leaves old `.s` files behind after a rename** | see section 3 | reconcile after every rename pass | 47 phantoms, 9 double-counted |
| 12 | **Marks compiler output "handwritten"** in its comments/labels | a label, not evidence | read the function | n/a |

Detection sweep worth running once early: list every symbol referenced through
`%hi/%lo` in the disassembly and check each against the memory map (below the load
address, inside a hardware or mirror region, round number minus one).

Two process rules for any detector you write:
- **Validate it on a known positive before generalizing.** One returned zero twice on
  the very function it was written for: first it missed splat's shifted-constant
  spelling, then it anchored the mnemonic at line start although every splat line
  begins with an address/bytes comment. A detector that finds nothing looks exactly
  like a clean codebase.
- **Never size a class by the raw pattern count.** 20,019 bare upper-half loads in the
  corpus; the precise signature matched 11.

**Symbolization is a global decision.** Giving an address a symbol changes every
target object that mentions it while matched C files still spell it the old way. One
such change fixed one function and broke seven. Enumerate every file that references
the address first; make it per-file if they disagree; restore green before exploring.

## 3. Renames: phantom units and stale callers

**Phantom units.** After renaming symbols and re-running splat, `real_name.s` appears
and the old `func_<addr>.s` **stays on disk** (the asm folder is ignored by git, so
nothing cleans it). A `src/func_<addr>.c` next to it still looks like a unit.
Extermination accumulated 47; nine pairs were compiled on both sides and double
counted 1,392 bytes.
- After any rename pass: reconcile `src/*.c` against the symbol table and delete
  orphans. The phantom sometimes holds the better work (real C while the canonical
  name is a stub): migrate, verify it keeps 100%, then delete.
- When a pair is merged or a symbol removed, delete the orphaned `.s` too: the filler
  globs every `.s` and would place the region twice.

**Stale callers.** Renaming `func_<addr>` to a semantic name leaves every caller that
still declares the old name. Only compiled callers fail at link; parked callers
(stubs, near-misses) are time bombs that fire when they become compilable. An extern
that resolves to nothing also leaves an unresolved relocation that objdiff scores as a
sub-1% residual, which reads like a register-colouring artifact and invites a doomed
attempt. Extermination: 24 live references, 5 surfaced as link errors; fixing them
pushed five units to 100% and made two counters agree.
- Sweep after every rename pass: collect every `func_<8 hex>` referenced in `src/`,
  subtract names that have a source or a `.s`, map the rest through `symbol_addrs.txt`
  **by address** (the address is in the old name, so the mapping is exact). Renaming
  an extern never changes code, only the relocation symbol.
- A few pseudo-functions (merged tails, cross-label regions) legitimately have no
  entry; leave them.

**Renaming functions has a cost.** `name_fptr_tables.py` deliberately names only the
*table*, not its entries: renaming target functions breaks every source that refers to
them by address-name and makes splat emit different file names. Prefer a names table
(a CSV column) over renaming files until a name is certain.

## 4. `symbol_addrs.txt`

Format note: `templates/config/symbol_addrs.txt`. Gotchas (tool behaviour, splat 0.40):
- Exactly one `;` per symbol line: a trailing comment must not contain a semicolon.
- Attributes after `//`: `type:func`, `type:label`, `size:0x..`, `ignore:true`.
  Free-text comments belong on their own line (splat parses `attr:value` tokens after
  `//`).
- A per-module symbol file must contain at least one real symbol, and (0.40) no `#`
  comment lines.
- It is project annotation (addresses and our names), so it is committed. Generated
  comments that quote strings from the binary are not our text: strip them before
  committing (`name_functions.py` writes such "strref" comments).
- After editing it, re-run splat **and** rebuild the expected objects of every unit
  whose callee names changed; stale expected objects moved 48 near-miss scores by up
  to half a point.

## 5. Naming tools (all write leads, not evidence)

| Tool | Method | Trust |
|---|---|---|
| `name_functions.py` | (1) stdlib leaves by mnemonic-count fingerprint, SDK region only; (2) SDK library banner strings → the library's banner helper; (3) most distinctive referenced string → `sub_<slug>` | names are hints. A `sub_<message-like>` name comes from a nearby **string**, which usually means SDK code (route it to the SDK compiler), not that the function prints that message |
| `name_fptr_tables.py` | runs of ≥4 aligned words that are known function entries (≥50 to 75% hit rate, one-word gaps allowed, not all the same target) → table labels, with referencing functions listed | tables are real; meanings are not implied |
| `name_vtables_overlays.py` | (reference) parses one game's overlay dispatcher into entry-point names; finds vtable-init clusters (3+ consecutive stores of function addresses at increasing offsets) | worked example |
| `callgraph.py` | call edges and data references per function from the `.s` tree; `strings` resolves data refs to strings in the ELF; `verify` checks a callers column | exact for direct calls; no indirect calls |

Rules for names:
- Name syscall stubs from the syscall number each stub loads, not from table order
  (Extermination's labels were two entries late until relabelled that way).
- "A label is not evidence": read the definition before believing a name, a comment
  or a splat annotation. Twelve callers declared a no-argument function with arguments.
- Auto-name blocks are idempotent: each tool strips its previous block before writing
  and never overwrites an existing name.

## 6. The function table is a derived artifact

A hand-edited status column drifted badly twice (1,881 of 2,957 rows wrong at one
point, e.g. 771 byte-matched functions still marked undecompiled).
`reconcile_functions_csv.py` derives it from three facts: the source marker, the route
the linker really takes (`audit_link_provenance.py`), and a fresh objdiff report.

| Status | Meaning |
|---|---|
| `readable` | C whose compiled object links, objdiff 100% |
| `nearmiss` | `// NEARMISS` source; links from the original assembly |
| `word` | whole-function `asm` body; C not recovered |
| `undecompiled` | `// INCLUDE_ASM` stub |
| `c_partial` | compiled C links (image identical) but objdiff < 100% (an expected-object artifact) |
| `c_asm_fallback` | unmarked C that links from the original assembly and is not 100%: **body never verified** |
| `c_local_data` | C at 100% whose local `.rodata` could not be pinned |
| `merged` | tail row of a merged split pair |

Order: `build.py build` → `verify_all.py --only match` → reconcile (check mode exits 1
when stale; `--write` updates only the status column). Never hand-edit it. The
`c_asm_fallback` class is the valuable output: it lists C nobody has checked.

## Sources

- `tools/decomp/build.py` (`_ASM_FIXUPS`, `_symbolize_hoisted_hi`,
  `_symbolize_scratchpad`), `asm_fixup.py`, `reloc_normalize.py`, `name_functions.py`,
  `name_fptr_tables.py`, `name_vtables_overlays.py`, `reconcile_functions_csv.py`,
  `fill_unmatched.py`; `tools/callgraph.py`; `tools/overlay/gen_splat_yaml.py`
  (Extermination decomp @ 61be81f3)
- `docs/PS2_DECOMP_PLAYBOOK.md` (1b, 2, 2a-bis, "Symbolization is a global decision"),
  `docs/PROGRESS.md` (s85 final: seven defects; 47 phantom units),
  `docs/fanout/MATCHING_REFERENCE.md` (section 11), `docs/NEARMISS.md`
- `config/symbol_addrs.txt` (format and comments only)
- project memory: stale-renamed-symbols, hoisted-hi-symbolization,
  functions-csv-unreliable, readable-c-frontier-exhausted, label-is-not-evidence
