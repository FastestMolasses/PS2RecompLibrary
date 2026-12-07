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
| `asset_freshness.py` | needs-config | `check` (default, ~2 s): flags an installed asset whose step's code hash or inputs changed, or that an earlier step of its chain made last; `record <step>` runs a step and stamps what it wrote; `stamp` confirms hand-made exports; `map` rebuilds the step map from a run's reports | the step map + the local stamp file | `[tool.asset_freshness]` in `ps2project.toml` (keys in the file's docstring). Exercised here on a made-up one-step project (record → clean; edit an imported helper → STALE "code changed"; change a hashed input → STALE "input changed"). **Untested on a second real project** |
| `asset_exporters.example.json` | generic (schema) | made-up example of the committed step map: `steps.<name>.cmd` (argv run from the repo root) and `steps.<name>.outputs` (asset paths it writes, in run order across steps) | — | generate the real one with `asset_freshness.py map <dir of step reports>`; it holds paths only, never data |
| `setup_assets.py` | needs-config | **Every asset from the player's disc alone, in one command**: checks the image (ISO9660 read without mounting, through `../../common/pin_target.py`; the pinned boot ELF hash), prepares once (boot ELF in place, a link to the image, disc folders copied out, unpack commands over disc files, a Python environment), runs the recipe in order with a log per step (`--list`, `--from`, `--only`, `--skip-setup`, `--keep-going`), then checks the required-file list and stamps freshness | your disc image, the recipe, the required list | `[tool.setup_assets]` (keys in the docstring). `tests/test_asset_setup.py` runs it on a synthetic ISO and a made-up recipe on every CI system. **Untested on a second real project** |
| `build_asset_recipe.py` | needs-config | Composes the recipe `setup_assets.py` runs (never hand-edited): a base recipe proven on an empty checkout first, then the step map in its order changed by a committed rules file (producers before the step that copies their output, extra hand-run steps, moves before/after, extra outputs); refuses one file with two writers and a name used twice; `--check` for CI | base recipe, `asset_exporters.json`, rules file | `[tool.build_asset_recipe]`; tested in `tests/test_asset_setup.py` |
| `asset_recipe_rules.example.json` | generic (schema) | made-up example of the rules file in the shape the first project needed | — | your own step names |
| `level_asset_audit.py` | reference | runs each profile's exporter scripts then its reference check, refuses symlinked asset trees, writes a receipt with script hashes, exit codes and timings (no asset bytes) | the port's `tools/export_area*_*.py` naming | the profile list and script naming are Extermination's; keep the receipt shape and the symlink refusal |

Origins: `<port>/tools/asset_freshness.py`, `<port>/tools/level_asset_audit.py`,
schema of `<port>/tools/asset_exporters.json` @ aaa50ba1; `<port>/tools/setup_assets.py`,
`<port>/tools/build_asset_recipe.py` @ bf0e9d25 (generalized).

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
