# tools/common

| File | Status | Purpose |
|---|---|---|
| `ps2project.py` | generic | Loads the project's `ps2project.toml` (walks up from the cwd, or `PS2PROJECT=<file or dir>`). Every generalized tool in this library gets the game's identifiers, addresses and paths through it instead of hard-coding them. |

## The config file

One `ps2project.toml` at the project root. Start from
[`templates/config/ps2project.toml`](../../templates/config/ps2project.toml); a filled-in
example is [`examples/extermination.ps2project.toml`](../../examples/extermination.ps2project.toml).

| Section | Holds | Read by |
|---|---|---|
| `[target]` | serial, boot ELF name and hashes, load address, entry, `gp`, code ranges | everything |
| `[paths]` | where the ISO, ELF, sources, splat output, objects, docs and references live | everything |
| `[compilers]` | what `.comment` said and which builds reproduce the bytes | docs, routing |
| `[container]` | runtime (`docker` / `container`) and image for the toolchain | `tools/decomp`, `tools/match` |
| `[emulator]` | the debugging fork's checkout, the user's BIOS folder, the base ini, the run lock, and `profile`: the path of the game's emulator profile (JSON, schema `pcsx2-agent-profile/1`: tick PC, loop counter, pad word and latency), which `Project.emulator_profile()` reads | `tools/emulator`, `tools/gs`, `tools/audio`, `tools/video` |
| `[overlays]` | arena bounds and module container settings | `tools/overlay` |
| `[tool.<name>]` | free-form table per tool | that tool; keys are listed in its folder README |

Rules: one config mechanism only; a tool that needs a key calls `Project.require()` so a
missing key fails with a message naming the key and the tool; game data never goes in
the file (identifiers, addresses, paths and switches only).

```bash
python3 tools/common/ps2project.py            # print the resolved config
python3 tools/common/ps2project.py target.gp  # print one value
```

The per-folder helpers (`tools/decomp/_project.py`, `tools/match/matchlib.py`,
`tools/overlay/_ovl.py`, `tools/repack/_project.py`, `tools/oracle/oracle_project.py`)
are thin layers over this loader that give their folder typed accessors and defaults.
