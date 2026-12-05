# AGENTS.md — PS2 Recomp Library

For any coding agent working in or with this folder. Claude Code reads `CLAUDE.md`
(the same rules, with more detail); this file is the short form for everything else.

## What this is

A reusable library for PlayStation 2 **matching decompilations**, **native ports
(recomps)** and the agents that run them: knowledge docs, tools, clean-room runtime
code, templates and skills, distilled from one finished project. It holds no game and
is never a dependency: a game project **copies** from it and adapts.

## Where to start

| You are | Read |
|---|---|
| starting a new game | `START_HERE.md` (run `python3 tools/doctor.py` first) |
| looking for the doc that answers a question | `INDEX.md` (one table by question, then one per folder, with sizes) |
| in a hurry | `knowledge/00_principles.md` |
| about to write to this library | `AUTHORING_RULES.md`, then `CLAUDE.md` "Contributing back" |
| wiring a game project to it | `USING.md` |
| absorbing a source project's commits | `UPDATING.md` |
| on Linux or Windows | `PLATFORMS.md` |

Open one doc per question. The catalogues (`knowledge/compilers/mwccps2_idioms*.md`,
`knowledge/agents/pitfalls.md`, `knowledge/ps2/gs_exact.md`) start with an index: grep
them, do not read them whole.

## Rules (non-negotiable)

- **Nothing disc-derived** enters this folder or any project repository: no disc image,
  executable, extracted asset, memory or save dump, capture, or original data table.
- **No disassembly**: no instruction listings or per-line mnemonic comments. Describe
  behaviour in words or C; cite original addresses.
- **No third-party code or binaries** (compilers, decompilers, emulator source).
- **No personal data**: no home-directory paths, user or host names, e-mail addresses.
  Per-machine locations live only in the git-ignored `sync_local.toml`.
- Game-specific facts appear only as labelled examples.
- Trust the labels: `needs-config` = parameterized, **not run on a second game**;
  `reference` = one game's worked example; **unverified** = a lead.

## Before every commit here

```bash
python3 tools/selfcheck.py
```
```bash
python3 -m unittest discover -s tests -p "test_*.py"
```

`selfcheck` covers links, Python syntax, provenance headers, READMEs, forbidden file
types, personal data, disassembly, the index (`python3 tools/build_index.py --fix`
rewrites its line counts) and the paths the entry docs name. CI runs both, plus a
scaffolded decomp and port project, on macOS, Linux and Windows (`tests/README.md`).
Commit or push only when the owner asks.
