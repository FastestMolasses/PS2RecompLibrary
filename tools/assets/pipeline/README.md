# tools/assets/pipeline — keeping exported assets honest

Use this when a native port (or any consumer) loads assets that many exporter scripts
generate locally from the user's disc, and you need to know which installed files were
made by an older exporter, to run export + verify pairs with a receipt, or to make
every asset from the disc alone in one command (the release gate:
[knowledge/assets/disc_only_assets.md](../../../knowledge/assets/disc_only_assets.md)).

Method: [knowledge/assets/modding_pipeline.md](../../../knowledge/assets/modding_pipeline.md)
("Exporter chains and freshness").

| File | Status | Purpose | Inputs | What to adapt |
|---|---|---|---|---|
| `asset_freshness.py` | needs-config | `check` (default, ~4 s): flags an installed asset whose step's code hash or inputs changed, or that an earlier step of its chain made last, and counts UNTRACKED files no step writes; `record <step>` runs a step (in its own repository, paths aimed at this checkout) and stamps every file whose size, mtime, ctime or inode moved; `stamp [--fresh]` confirms hand-made exports / moves old-rule stamps; `orphans [--move dir]` moves untracked files aside; `map` rebuilds the step map from a run's reports. Tracks the generated recipe (`recipe`) when there is one, else the step map. The code hash covers only the code a step REACHES (AST reach analysis, tokens not layout, worktree-independent names), not its whole import closure | the step map + the local stamp file | `[tool.asset_freshness]` in `ps2project.toml` (keys in the file's docstring). Exercised here on a made-up one-step project (record → clean; edit an imported helper → STALE "code changed"; change a hashed input → STALE "input changed"). **Untested on a second real project** |
| `asset_exporters.example.json` | generic (schema) | made-up example of the committed step map: `steps.<name>.cmd` (argv run from the repo root) and `steps.<name>.outputs` (asset paths it writes, in run order across steps) | — | generate the real one with `asset_freshness.py map <dir of step reports>`; it holds paths only, never data |
| `setup_assets.py` | needs-config | **Every asset from the player's disc alone, in one command**: checks the image (ISO9660 read without mounting, through `../../common/pin_target.py`; the pinned boot ELF hash), prepares once (boot ELF in place, a link to the image, disc folders copied out, unpack commands over disc files, a Python environment), runs the recipe in order with a log per step (`--list`, `--from`, `--only`, `--skip-setup`, `--keep-going`), then checks the required-file list and stamps freshness | your disc image, the recipe, the required list | `[tool.setup_assets]` (keys in the docstring). `tests/test_asset_setup.py` runs it on a synthetic ISO and a made-up recipe on every CI system. **Untested on a second real project** |
| `build_asset_recipe.py` | needs-config | Composes the recipe `setup_assets.py` runs (never hand-edited): a base recipe proven on an empty checkout first, then the step map in its order changed by a committed rules file (producers before the step that copies their output, extra hand-run steps, moves before/after, extra outputs, `final` steps with `collect_outputs`: a last step whose outputs list every earlier output of a suffix); refuses one file with two writers and a name used twice; `--check` for CI | base recipe, `asset_exporters.json`, rules file | `[tool.build_asset_recipe]`; tested in `tests/test_asset_setup.py` |
| `asset_recipe_rules.example.json` | generic (schema) | made-up example of the rules file in the shape the first project needed | — | your own step names |
| `recipe_steps.py` | needs-config | shared reading of the generated recipe and the steps' folders (`step_cwds`, `retarget`) for the three native-proof tools below | the recipe, `[tool.asset_freshness]` | as the file header |
| `check_exporter_pins.py` | needs-config | fails when a Python exporter script changed after its native re-implementation was last proven: per recipe step, a digest of each script the step runs, kept in a committed pins file; `--update steps` after re-proving | recipe + pins file | `[tool.check_exporter_pins] pins`. Run on a made-up project here (unpinned -> pinned -> PASS -> edited -> STALE) |
| `compare_native.py` | needs-config | differential proof of a native asset builder against the Python recipe: runs the builder per step into a scratch tree and compares every written file byte for byte (JSON: also "json-meta", naming the differing keys); `--python` re-runs the Python step here first; `--check-table` compares the builder's step table with the recipe and runs the pins check | native builder with the CLI in the file's docstring | `[tool.compare_native]` keys in the header. **Not run here** (needs a builder and a disc) |
| `trace_step.py` | needs-config | runs one recipe step under a line tracer and prints the executed line count per file: what a native re-implementation of the step must actually cover | recipe | `[tool.trace_step] python, trace_dirs`. Run on a made-up step here |
| `gen_data.py` | needs-config | embeds committed, non-disc data tables into a generated C source (a string literal per source line; a byte array past 60,000 bytes for MSVC) with a lookup function; `--check` for CI | the listed files | `[tool.gen_data] files, out, include`. Compile-checked on a made-up file here |
| `level_asset_audit.py` | reference | runs each profile's exporter scripts then its reference check, refuses symlinked asset trees, writes a receipt with script hashes, exit codes and timings (no asset bytes) | the port's `tools/export_area*_*.py` naming | the profile list and script naming are Extermination's; keep the receipt shape and the symlink refusal |

Origins: `<port>/tools/asset_freshness.py` @ 61ae64aa, `<port>/tools/assetbuild/{check_exporter_pins,compare_native,trace_step,gen_data}.py` @ 61ae64aa, `<port>/tools/level_asset_audit.py`,
schema of `<port>/tools/asset_exporters.json` @ 61ae64aa; `<port>/tools/setup_assets.py`,
`<port>/tools/build_asset_recipe.py` @ 61ae64aa (generalized).

## How these fit together

1. Every exporter is one **step**: a command and the files it writes. The step map is
   measured (run each step on a real copy of the assets and diff the tree), not written
   from memory.
2. `record` stamps each written file with the step's **code hash** (the script plus every
   tools module it imports, transitively), the last commit touching that code, and the
   input identities.
3. `check` runs at the end of the test sweep as a warning. A file with no stamp is
   "unstamped", never "stale": file age says nothing (in the first project a date rule
   flagged 1,224 files where a full re-export changed 4).
4. When two steps write the same file, the later one must have made it last; the check
   reports the file when an earlier step re-ran alone.
5. **The one command.** `build_asset_recipe.py` composes the step map, a base recipe
   and the rules file into one ordered recipe; `setup_assets.py --disc <image>` runs
   it from the player's disc alone and checks the required-file list (made with
   `../../testing/openlog/openlog.py` from a whole playthrough). Prove it once per
   release on empty checkouts of every repository involved (no captures, no assets
   tree): per-step proofs on a clone of the installed assets miss ordering bugs and
   files no step lists.
6. **A native re-implementation of the exporters** (so a player's machine needs no
   Python): prove it per step with `compare_native.py` against the Python output, pin the
   Python scripts as proven with `check_exporter_pins.py` (an edited exporter turns the
   proof stale), count what each step really executes with `trace_step.py`, and embed the
   committed tables the Python steps read with `gen_data.py`. The Extermination port's
   native builder covered all 244 recipe steps this way (its `docs/NATIVE_ASSETS.md`);
   the builder's C sources are not part of this library. Left out because tied to the
   game: `tools/assetbuild/check_foundations.py` (proves the builder's shared models, a
   resource table, a first world frame on its EE interpreter, against the Python ones).
