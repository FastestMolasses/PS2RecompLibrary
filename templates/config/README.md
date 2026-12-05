# templates/config: starting files for a new decomp's configuration

Copy what you need into the game repository and replace the `<PLACEHOLDERS>`. Nothing
here contains game data; addresses and names appear only in the filled-in example
(`../../examples/extermination.ps2project.toml`).

| File | Copy to | What it is |
|---|---|---|
| `ps2project.toml` | `<repo>/ps2project.toml` | the one config every generalized tool reads (`tools/common/ps2project.py`); every key the decomp and overlay tools use, with defaults and REQUIRED marks |
| `splat.yaml` | `<repo>/config/<boot ELF name>.yaml` | splat config for a stripped single-blob boot ELF: the options that mattered, placeholders for the segment list |
| `symbol_addrs.txt` | `<repo>/config/symbol_addrs.txt` | format note and starter symbol list |
| `asm_prelude.inc` | `<repo>/config/asm_prelude.inc` | assembler prelude (EE arch, no reordering, no macros) used for every expected and filler object |
| `linker_script.lcf` | reference only | skeleton of the CodeWarrior linker command file that `tools/decomp/link.py` generates; structure, not a file to edit |
| `objdiff.json` | reference only | shape of the generated objdiff project; `tools/decomp/build.py objdiff` writes the real one from the current sources (never hand-maintain the unit list) |
| `pcsx2-agent-profile.json` | `<repo>/config/pcsx2-agent-profile.json` | the debugging emulator fork's per-game profile (schema `pcsx2-agent-profile/1`): the tick PC, the loop counter, the pad word and its latency, with placeholder addresses. `[emulator] profile` in `ps2project.toml` names it; the library's emulator tools and the fork's own tools (MCP server, tests) read the same file. Addresses and names only, so it may be committed. The fork compares `serial` (and `crc`, when set) with the running disc and refuses a profile for another game, so write the serial as the fork reports it; leave `crc` null unless discs share the serial (revisions, a patched or rebuilt image); leave `timing` null for a new project and set `{"probe_blocks": "split"}` only when the project keeps recordings made by fork engines 0.4.0 to 0.7.x (the `extra.note_*` keys in the file say the same). How to find each value: the fork's `agent/docs/PROFILES.md`; summary in `../../knowledge/emulator/debug_fork.md` section 5 |
| `gitignore.template` | `<repo>/.gitignore` | strict ignore rules: disc-derived material, disassembly, objects, toolchain binaries, build trees |
| `toolchain/` | see its README | container definitions and compiler wrappers |

Order of use on day one: `ps2project.toml` → `gitignore.template` → `splat.yaml` +
`symbol_addrs.txt` + `asm_prelude.inc` → `tools/decomp/build.py setup` → the zero-C
byte-identical link (`../../knowledge/decomp/pipeline.md`, section 6).

The generated linker scripts (`config/*.lcf`, `config/overlays/*.lds`) and
`objdiff.json` are our own text and may be committed, but they are outputs: the tools
rewrite them, and nothing should read them as the source of truth.
