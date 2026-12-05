# tools/assets/pipeline — keeping exported assets honest

Use this when a native port (or any consumer) loads assets that many exporter scripts
generate locally from the user's disc, and you need to know which installed files were
made by an older exporter, and to run export + verify pairs with a receipt.

Method: [knowledge/assets/modding_pipeline.md](../../../knowledge/assets/modding_pipeline.md)
("Exporter chains and freshness").

| File | Status | Purpose | Inputs | What to adapt |
|---|---|---|---|---|
| `asset_freshness.py` | needs-config | `check` (default, ~2 s): flags an installed asset whose step's code hash or inputs changed, or that an earlier step of its chain made last; `record <step>` runs a step and stamps what it wrote; `stamp` confirms hand-made exports; `map` rebuilds the step map from a run's reports | the step map + the local stamp file | `[tool.asset_freshness]` in `ps2project.toml` (keys in the file's docstring). Exercised here on a made-up one-step project (record → clean; edit an imported helper → STALE "code changed"; change a hashed input → STALE "input changed"). **Untested on a second real project** |
| `asset_exporters.example.json` | generic (schema) | made-up example of the committed step map: `steps.<name>.cmd` (argv run from the repo root) and `steps.<name>.outputs` (asset paths it writes, in run order across steps) | — | generate the real one with `asset_freshness.py map <dir of step reports>`; it holds paths only, never data |
| `level_asset_audit.py` | reference | runs each profile's exporter scripts then its reference check, refuses symlinked asset trees, writes a receipt with script hashes, exit codes and timings (no asset bytes) | the port's `tools/export_area*_*.py` naming | the profile list and script naming are Extermination's; keep the receipt shape and the symlink refusal |

Origins: `<port>/tools/asset_freshness.py`, `<port>/tools/level_asset_audit.py`,
schema of `<port>/tools/asset_exporters.json` @ aaa50ba1.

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
