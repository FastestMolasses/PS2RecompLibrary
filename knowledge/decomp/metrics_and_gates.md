# Metrics and gates: what each number means and what proves it

Use this before you quote a progress number, promote a function, design the
verification gate for a new game, or when two tools disagree about how much is
matched. Every rule here exists because a number was wrong for weeks.

Related: [pipeline.md](pipeline.md), [linker_and_layout.md](linker_and_layout.md),
[nearmiss_mechanism.md](nearmiss_mechanism.md), [splat_and_symbols.md](splat_and_symbols.md),
[playbook.md](playbook.md) sections 1 and 3.

## 1. The numbers

| Number | Definition | Trap |
|---|---|---|
| `matched_code %` (objdiff report) | matched bytes / bytes of **compiled units** | near-misses and stubs are outside the denominator. Demoting a 99% unit to NEARMISS *raises* it; adding a compiled unit that is not yet 100% lowers it. It is a regression floor, not progress |
| matched functions / total (objdiff report) | function symbols at 100% / function symbols in compiled units | a count, not byte-weighted; do not divide one into the other |
| units perfect / units (`verify.py`) | units whose whole `.text` is 100% | differs from the report when a unit has unresolved externs; a disagreement is a finding (it exposed stale renamed callers) |
| whole-game matched | units at 100% **that link from their compiled object** / all function slots | the honest progress number. Extermination example: 98.60% matched_code at the same moment as 72.8% whole-game |
| readable C | slots with body-correct C (matched + near-miss) / all slots | needs the derived status table ([splat_and_symbols.md](splat_and_symbols.md) section 6) |
| link routes | per slot: compiled object, or which fallback (`audit_link_provenance.py`) | the only number that says whether C is *in the binary* |
| image identity | loadable bytes equal to the original over the full load size | necessary for everything, sufficient for nothing about any single unit |

Report byte-weighted and count numbers separately and label both.

## 2. What 100% does not prove

A unit at objdiff 100% is not yet a match. Four independent ways it lied
(tool behaviour: objdiff; evidence in each row):

| Lie | Mechanism | Guard |
|---|---|---|
| **Oversized function** | objdiff scores the expected symbol's instructions and ignores extra trailing compiled instructions | promotion requires compiled `.text` ≤ slot; read sizes from the ELF section header. (Exact equality is wrong: GNU as pads the reference section, so a correct compiled section may be *smaller*; four real matches were rejected by an equality test) |
| **Local data** | both objects carry their own jump table / constants and compare equal; only the link places them wrong | local-data guard + `rodata_pin` ([linker_and_layout.md](linker_and_layout.md) section 6) |
| **Scratch harness vs canonical pipeline** | a sweep's harness skipped a step the build applies; 5 units read 100%, 1 was real | re-measure through the one canonical builder, then link |
| **Stale object** | `build/obj/<f>.o` was assembled from the `.s` earlier, or compiled before an edit | a promotion deletes the old object first; check which tool produced each object when a number surprises |

And three ways a number below 100% lied (each a tooling artifact, not the compiler):
relocation spelling, relocation order, an unresolved extern
([pipeline.md](pipeline.md) 3.3; [splat_and_symbols.md](splat_and_symbols.md)).

**The promotion gate** (use all of it, in this order):
1. objdiff 100% measured by the canonical pipeline, never an agent's reported number;
2. compiled `.text` fits the slot, no unpinned data sections;
3. the image links byte-identical with the unit **not** on any force list;
4. `audit_link_provenance.py` shows `compiled_object_*` for the unit and the filler's
   text and relocations equal the prepared object.
When a batch fails step 3, bisect; do not guess.

## 3. The audits (run them before trusting any number)

| Audit | What it catches | How |
|---|---|---|
| **Size guard** | oversized 100% units | in the integrator and in `fill_unmatched.py` (automatic) |
| **Link provenance** | C that is "matched" but never linked; force-list rot; copy errors | `audit_link_provenance.py` (read-only; refuses a stale objdiff report; exits non-zero on copied-text/relocation mismatches, missing fillers, order disagreement) |
| **Clean build** | green results that exist only on stale incremental objects | delete the object trees, `build.py build --force`, gate. Extermination: "byte-identical" held only on stale objects for most of a session; a clean build exposed 22 emptied source files and one oversized function |
| **Expected-object coverage** | units whose target object silently disappeared (`as` deletes output on error) | `count(units) == count(expected objects)`; in `verify_all.py`'s match stage |
| **Gate skipped = failure** | "skipped (expected stale)" read as a pass | `verify_all.py --strict` (or `strict = true`) |
| **Stale objects** | objects of units that left the unit list; objects predating the report | the incremental build drops them; the provenance audit compares mtimes |
| **Fresh unit list** | a demoted unit still counted because an old `objdiff.json` lists it | every report regenerates the list (`test_objdiff_config.py`) |
| **Phantom units / stale callers** | double counting after renames; fictitious residuals | [splat_and_symbols.md](splat_and_symbols.md) section 3 |
| **Flag reach** | a flag that reaches the compiler but not the assembler | rebuild every matched unit both ways and compare hashes before trusting a build-wide change (255 units, 0 differences in the recorded case) |
| **Derived status table** | hand-edited status drift; unmarked unverified C | `reconcile_functions_csv.py` |

Process rules that go with them:
- Run audits at least twice; round two caught regressions round one introduced.
- When two independent measurements of the same thing disagree, the disagreement is
  the finding. Do not average, do not take the pessimistic one.
- Measure the control through the same harness before attributing a change ("4 of 47
  reached 100%" read as a failure until the baseline showed 3 of those 4 already
  matched unconverted and 12 others had improved).
- When judging a build-config change, compare **per-unit** results, not the headline
  percentage.
- Watch for silent no-ops in your own tools (an integrator's revert path failed
  silently and left non-compiling C on disk, invisible because near-misses are never
  compiled). Make tools verify their own post-conditions.

## 4. The gate (`verify_all.py`)

Extermination's gate had six stages; three are generic and three were asset proofs.

| Stage | Where | Proves | Generic? |
|---|---|---|---|
| `boot-elf` | container | clean fill + link; loadable bytes identical over the original's full load size; pinned tables at their addresses | yes |
| `overlays` | container | every overlay module rebuilt byte-identical (N of N) | yes, if the game has overlays |
| `match` | host | objdiff report over a fresh unit list ≥ floor; expected-object coverage | yes |
| `gltf` | host | a sample model exports and a strict parser accepts it | pattern: an asset exporter round-trips |
| `selftest` | host | a decoder's self-test passes | pattern: pure-Python format code still works |
| `gs-offset` | host | two independent derivations of an emulator save-state offset agree | pattern: a fragile constant is cross-checked on a real capture |

Design rules:
- **One command, one exit code, a table.** It is run after every change, including
  comment-only edits in `src/` (a line above a stub marker turned eight stubs into
  compiled C and broke the image).
- **The boot-ELF stage does a clean fill.** Re-assembling every link object is the
  point; an incremental fill does not see edits to force lists. Cost here: ~26 s.
- **The match stage measures existing objects.** Run `build.py build` first. A
  running figure said 98.17% where a fresh build measured 97.78%.
- **The match floor is a tripwire**, set a little below the current value (95.0 here);
  it is not the progress metric.
- **Skips fail under `--strict`.** Use strict for anything you will quote or commit.
  Non-strict exists for a host without the container.
- **The overlay stage does not compile overlay C** unless `compile_overlays = true`:
  compile first, and delete the cached filler object of any function you changed
  ([overlays.md](overlays.md)).
- **Do not commit unless the boot-ELF stage says byte-identical.** Restore green before
  exploring further.
- The boot-ELF stage stays sound even with stale compiled objects (non-fitting ones
  fall back to assembly); that is exactly why it says nothing about any single unit.

Adapting it: keep the three core stages; add one cheap project stage per asset tool
whose silent breakage would cost days (`[[tool.verify_all.stage]]` in
`ps2project.toml`: a command, the paths it needs, an optional pass pattern). Keep the
whole gate near a minute; long sweeps belong behind an explicit flag elsewhere.

Timings (Extermination): whole gate 63 to 91 s, of which boot-ELF 56 to 82 s.

## 5. `build_audit.py` (a different audit: what is safe to delete)

A matching decomp's ignored `build/` tree grows to many gigabytes of captures, scratch
objects and recordings, some of which are irreplaceable oracle inputs. `build_audit.py`
is a read-only metadata audit that classifies every top-level entry of the configured
build roots:

- **PROTECTED** (configured paths: oracle captures, recordings, run locks; anything
  with incomplete metadata), **IN-USE** (modified within 24 h), **CITED** (a committed
  doc, `CLAUDE.md` or tool names the path), **CANDIDATE** (none of those).
- `--duplicates` groups identical large files across roots; `--dangling` classifies
  committed citations of paths that no longer exist (removed and recorded, moved,
  in another checkout, missing); `--checkpoint` lists candidates older than seven
  days, labelled **safe** only for declared scratch patterns.
- It never deletes, never follows symlinks, never prints file contents, and writes
  only a new report file outside the audited roots.

Use it at cleanup checkpoints; a human or lead still decides. Tested by
`test_build_audit.py` (synthetic trees; 21 tests).

## Sources

- `tools/verify_all.py`, `tools/build_audit.py`, `tools/test_build_audit.py`,
  `tools/decomp/audit_link_provenance.py`, `verify.py`, `test_objdiff_config.py`,
  `reconcile_functions_csv.py`, `fill_unmatched.py` (Extermination decomp @ 61be81f3)
- `docs/BUILD_AUDIT.md`, `docs/PS2_DECOMP_PLAYBOOK.md` (1, 2b, 3),
  `docs/fanout/MATCHING_REFERENCE.md` (3, 5, 11, 13), `docs/PIPELINE_PERF.md`,
  `docs/LINKER.md` ("Current status")
- project memory: cleanbuild-byteid-broken, hundred-percent-wrong-binary,
  verify-all-match-stage-stale, include-asm-first-line, functions-csv-unreliable
