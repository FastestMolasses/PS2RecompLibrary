# CLAUDE.md — PS2 Recomp Library

Instructions for any agent that reads from or writes to this folder.

## What this is

A reusable library for PlayStation 2 **matching decompilations**, **native ports
(recomps)** and the **LLM agents** that run them. It was distilled from one finished
project (Extermination, SCUS-97112: a blind matching decomp built with Metrowerks
`mwccps2` + `ee-gcc`, and a clean-room native port verified against the original tick
by tick). Its job is to make the next game go faster by never rediscovering what is
already written here.

It is a library, not a project: it holds no game, and it is never a dependency that a
game repo imports. A game project **copies** templates, tools and runtime code out of it
and adapts them.

## Layout

```
INDEX.md            which doc answers what (start here; sizes included)
START_HERE.md       day-one checklist for a new game
knowledge/          the lessons, by topic
  00_principles.md    the short list; read once per session
  compilers/          mwccps2 + ee-gcc idioms, walls, triage, toolchain, permuter, m2c
  decomp/             build/link pipeline, splat, metrics and gates, NEARMISS, overlays
  ps2/                hardware/SDK behaviour: EE floats, GS, VU1, SPU2, IOP, card, pad, timing
  recomp/             port architecture, fidelity method, oracle, tests, completion, performance
  emulator/           the debugging PCSX2 fork, capture recipes, replay, AI play, videos
  assets/             format reverse-engineering method, disc/ISO, textures, audio, repack, mods
  agents/             orchestration, briefs, model tiers, pitfalls, docs system, hard rules
  lessons/            retrospective, time sinks, what paid off, the plan for the next project
tools/              our own scripts, grouped; every folder has a README with per-tool status
runtime/            reusable clean-room port code (exact GS rasterizer, backends, audio, floats)
templates/          project CLAUDE.md files, docs skeletons, config, skills, lane briefs
.claude/skills/     Claude Code skills that route into this library
examples/           a filled-in ps2project.toml
UPDATING.md         how to absorb new commits from a source project (sync_state.toml, SYNC_LOG.md)
PLATFORMS.md        what runs where: used on macOS; what CI proves on Linux and Windows
AGENTS.md           the short entry for agents that do not read this file
tests/              the library's own unit tests and the scaffold smoke (CI runs them)
```

## Reading rules

- Start with `INDEX.md`; open only what the task needs. Grep the catalogues
  (`mwccps2_idioms*.md`, `pitfalls.md`) instead of reading them whole.
- Statuses matter. A tool marked `needs-config` was parameterized but **has not run on a
  second game**; `reference` is a worked example tied to Extermination. A rule marked
  **unverified** is a lead. "Extermination example" marks one game's facts.
- Compiler knowledge is version-specific. Check which compiler and point release a rule
  names before applying it to another build.

## Hard rules (the same ones that protect every project using this)

- **Nothing disc-derived** enters this folder: no ISO/ELF/overlay bytes, assets, RAM or
  save dumps, captures, original data tables, or disassembly (listings, per-line
  mnemonic comments, `asm` function bodies). Describe behaviour in words or C.
- **No third-party code or binaries** (m2c, decomp-permuter, objdiff, wibo, compilers,
  anything from PCSX2 or its fork). Record where to get them and our own wrappers only.
- **Sources.** Console SDK manuals (Sony's GS, VU, SPU2, library references and the like)
  may be used as sources of hardware and library facts. Cite the manual and section where
  a table or rule comes from it, exactly like any other source (owner's decision,
  2026-12-05; an earlier "no leaked/NDA documentation" rule is withdrawn).
- **No personal data**, and no references to any other repository of the user's.
- The emulator fork is a separate GPL program: an agent that reads its source does not
  write port or decomp code in the same task.

`AUTHORING_RULES.md` is the full version, and `PROVENANCE.md` says where everything
came from.

## Contributing back

Use the skill `ps2-library-contribute`. In short: add only what helps a different game;
put it in the doc that owns the topic (find it in `INDEX.md`); give the evidence and the
compiler/tool version; when a finding overturns an entry, fix the entry; when a second
game confirms a rule, say so; keep `INDEX.md` and folder READMEs current; run

```bash
python3 tools/selfcheck.py
```
```bash
python3 -m unittest discover -s tests -p "test_*.py"
```

before any commit (`python3 tools/build_index.py --fix` rewrites `INDEX.md`'s line
counts when the index check fails; a new doc needs its own row). On a second game, also
add the dated line to `knowledge/lessons/second_project_log.md`. Commit or push only
when the user asks.

## Updating from the source projects

The projects this library came from keep changing. When the user gives commit hashes or
says there is new work, use the skill `ps2-library-sync` (procedure: `UPDATING.md`):
`python3 tools/sync_sources.py report ...` lists the library copies and docs a commit
range touches; transfer what generalizes; `mark` the new commit; log it in
`SYNC_LOG.md`. Keep every `Origin:` line accurate, because the sync depends on them.

## Portability

The library is used from macOS, Linux and Windows. Helpers are Python with `pathlib`
paths; no shell-only helpers, no hard-coded home directories. Real work was done on
macOS only; CI (`.github/workflows/ci.yml`) runs the helpers, a scaffolded project and
the bundled synthetic-data tests on all three. `PLATFORMS.md` says what that proves,
what is untested (everything needing a compiler, a disc or the emulator) and what still
needs porting, and is where the first Linux or Windows run of a tool gets recorded.

## Using it from a game project

`USING.md`: where things live, how a project's sessions get the skills and file access,
the token budget (about 1,350 tokens standing; one skill body plus one or two docs per
question), and the three ways lessons come back (the project's `docs/LIBRARY_INBOX.md`,
direct contribution, sync from commits).

## Skills

`.claude/skills/` holds the Claude Code skills (`ps2-recomp-library`, `ps2-new-project`,
`ps2-byte-matching`, `ps2-port-fidelity`, `ps2-capture-original`,
`ps2-library-contribute`, `ps2-library-sync`). Install them for every project with
`python3 tools/install_skills.py --user`, or into one project with
`python3 tools/install_skills.py <project-dir>`. The orchestrator skill is a per-project
template: `templates/skills/orchestrator/SKILL.md`.
