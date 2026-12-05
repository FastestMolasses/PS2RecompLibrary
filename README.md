# PS2 Recomp Library

A reusable library for PlayStation 2 **matching decompilations**, **native ports
(recomps)** and the **LLM agents** that run them: lessons, compiler knowledge, tools,
clean-room runtime code, templates and skills, distilled from a finished project so the
next game does not pay for the same discoveries twice.

**Where it came from.** Extermination (PS2, 2001): a blind matching decompilation (no
symbols; Metrowerks CodeWarrior `mwccps2` for game code, `ee-gcc` for the SDK; boot ELF
and 19 run-time overlays byte-identical) and a native port verified against the
original tick by tick. Everything here was proven on that one game. Statuses and
evidence labels say how far each piece can be trusted on another.

**What it is not.** It holds no game: nothing disc-derived, no disassembly, no
third-party code or binaries ([PROVENANCE.md](PROVENANCE.md)). And it is not a
dependency: a game project copies what it needs and adapts it.

## Get it

```bash
git clone https://github.com/FastestMolasses/PS2RecompLibrary.git ~/Developer/PS2RecompLibrary
```

The docs assume that location; anywhere else works if you set `PS2LIB` to it.

## Start

| You want to | Go to |
|---|---|
| begin a new game | [START_HERE.md](START_HERE.md) |
| find the doc for a problem | [INDEX.md](INDEX.md) |
| read the lessons that cost the most, in ten minutes | [knowledge/00_principles.md](knowledge/00_principles.md) |
| know where the time went and what to do differently | [knowledge/lessons/](knowledge/lessons/next_project_plan.md) |
| work in this folder as an agent | [CLAUDE.md](CLAUDE.md), [AUTHORING_RULES.md](AUTHORING_RULES.md) |
| use it from a game project (setup, token cost, contributing back) | [USING.md](USING.md) |
| bring in new commits from a source project | [UPDATING.md](UPDATING.md) |
| use it on Linux or Windows | [PLATFORMS.md](PLATFORMS.md) |
| see what a machine or a project still lacks | `python3 tools/doctor.py [--project <repo>]` |

```bash
python3 tools/new_project.py --name "<Game>" --serial <SERIAL> --dest <folder>
```
```bash
python3 tools/install_skills.py --user
```
```bash
python3 tools/selfcheck.py
```

## What is inside

| Folder | Contents |
|---|---|
| `knowledge/` | 75 topic docs: compilers and byte matching, the build that proves it, PS2 hardware and SDK behaviour, the native port, the emulator as an instrument, asset formats and repacking, running the work with agents, and the retrospective |
| `tools/` | our own scripts in 16 groups: decomp build/link/gate, overlays, matching waves, emulator driver and recorders, the original-instruction oracle, the float model, tests and censuses, GS, audio, IOP, services, repack, assets, video, agent helpers |
| `runtime/` | clean-room port code: the exact software GS rasterizer and its GPU variant, the bit-exact EE float header, SPU2 DSP, audio backends, platform layers, frame loop and service patterns |
| `templates/` | project instruction files, docs skeletons, config (splat, linker script, objdiff, toolchain image), the orchestrator skill, eight lane briefs |
| `.claude/skills/` | Claude Code skills that route an agent into the library (seven; loaded automatically when the library is the project or an added directory) |
| `examples/` | a filled-in project config |

Every tool folder has a README with a per-file status:

- **generic**: no game knowledge inside.
- **needs-config**: game constants moved to `ps2project.toml`; **not yet run on a second game**.
- **reference**: tied to Extermination's formats or addresses; a worked example of the technique.

## Honest limits

- **One game, one compiler family.** The idiom catalogue is for CodeWarrior 2.x and
  ee-gcc 2.9; another compiler starts its own catalogue with the same method.
- **Emulator, not console.** The GS rules, the float model and the timing notes are
  exact against PCSX2's behaviour; nothing was measured on PS2 hardware.
- **Parameterized is not proven.** Most `needs-config` tools were checked by
  compiling, unit tests and synthetic runs, not against a real second project. Expect
  to fix the first use of each and write the fix back.
- **macOS only so far.** Linux and Windows are intended and untested
  ([PLATFORMS.md](PLATFORMS.md)). In the runtime, only the macOS and iOS layers are
  real; the others are skeletons.
- **Estimates are estimates.** The effort figures in `knowledge/lessons/` are labelled
  unverified: no second project exists yet.

## Keeping it alive

The source project keeps moving (launcher, more platforms, performance, fixes), and new
games will add their own lessons. `sync_state.toml` records the last commit absorbed
from each source; `tools/sync_sources.py` turns a commit range into a work list;
[UPDATING.md](UPDATING.md) is the procedure and [SYNC_LOG.md](SYNC_LOG.md) the record.
The most valuable contribution is a second game confirming or overturning a rule here.

## Licence

[MIT No Attribution](LICENSE) (MIT-0): use, copy, change and redistribute anything here,
with or without credit. Templates, tools and runtime code are meant to be copied into
your own projects; no notice has to travel with them. The licence covers this
repository's own content; the third-party tools it describes are not included and keep
their own licences ([PROVENANCE.md](PROVENANCE.md)).
