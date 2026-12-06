# Using the library from a game project

Use this when you set up a new game project, or wire an existing one (such as the
project this library came from) to the library, and want to know what an agent session
actually loads, what it costs in tokens, and how lessons get back in.

## 1. Where things live

The library stays in one place (`~/Developer/PS2RecompLibrary`). A game project is a
separate folder anywhere else: usually two sibling repositories, `<game>-decomp` and
`<game>-port`. `tools/new_project.py` never writes inside the library (it refuses to).

```
~/Developer/PS2RecompLibrary/        the library: knowledge, tools, runtime, templates, skills
~/Developer/<game>-decomp/           created by new_project.py (default kind)
~/Developer/<game>-port/             created by new_project.py --kind port
```

Two different things move between them:

| What | How it gets into a project | Why |
|---|---|---|
| Templates, tools, runtime code | **copied** by `new_project.py`, then owned and edited by the project | they must be adapted to the game; a project never imports from the library at run time |
| Knowledge (the 75 docs) | **not copied**: read in place, on demand | one copy to keep current; copies would go stale in every project |
| Skills | **linked** into the project (or loaded from the library folder) | one copy; they are how an agent finds the knowledge |

## 2. Setting up a new game

1. Ask the user the day-one questions ([START_HERE.md](START_HERE.md) section 0).
2. Scaffold both repositories:
   ```bash
   python3 ~/Developer/PS2RecompLibrary/tools/new_project.py --name "<Game>" --serial <SERIAL> --dest ~/Developer/<game>-decomp --library-access
   ```
   ```bash
   python3 ~/Developer/PS2RecompLibrary/tools/new_project.py --kind port --name "<Game>" --serial <SERIAL> --dest ~/Developer/<game>-port --library-access
   ```
   Each run creates the folder and writes about 300 files: `CLAUDE.md` (game name and
   serial filled in, the remaining `<PLACEHOLDERS>` for you), a strict `.gitignore`,
   `ps2project.toml`, docs skeletons including the hand-off, index and
   `docs/LIBRARY_INBOX.md`, lane briefs, the orchestrator skill, and the tool folders
   (the port also gets `runtime/`). `--dry-run` lists without writing; an existing file
   is never overwritten.
3. `git init` in each, put the user's own disc image where `ps2project.toml` says, pin
   the target, and work the first-week lanes ([START_HERE.md](START_HERE.md)).

`--library-access` does the two things section 3 describes. Without it, do them by hand
or use a launch flag.

The debugging emulator is a fourth folder, never copied and never imported: its own
checkout next to the project (repository and branch: `sync_state.toml` `[sources.fork]`;
[knowledge/emulator/debug_fork.md](knowledge/emulator/debug_fork.md) section 12). What a
project sets for it, all in `ps2project.toml` `[emulator]` and the profile file it names:

| Setting | Why |
|---|---|
| `fork_repo`, `bios_dir`, `ini`, `run_lock` | where the build, the user's BIOS dump and one base ini are; one run lock for everything that starts an emulator |
| `keep_root` | where recordings are written and kept (exported as `PCSX2_AGENT_KEEP`): a durable folder outside every repository. The emulator's scratch is disposable and removed at shutdown; the default keep root is in the temp folder |
| the profile's values | drafted by the fork's `profile discover` (a draft with evidence: run the fork's `profile verify`, then check by hand what it cannot decide), then kept in the project |
| the profile's `serial` and `crc` | compared with the running disc; a profile for another game is refused |
| the emulator configuration | ground truth is captured under the fork's reference configuration with the software renderer; the configuration fingerprint is stored with every capture ([knowledge/emulator/exactness.md](knowledge/emulator/exactness.md)) |
| the profile's `timing`, `[emulator] blocks` | left out by a new project (whole probe blocks, canonical blocks). Only a project that keeps recordings made by older fork engines pins them ([knowledge/emulator/determinism_and_replay.md](knowledge/emulator/determinism_and_replay.md)) |

| recordings | made with the fork's own boot-rooted recording from the first day: one chain from power-on, regenerated after every emulator update. The library's recorders make state-rooted takes, the first project's legacy path ([knowledge/emulator/determinism_and_replay.md](knowledge/emulator/determinism_and_replay.md) section 0) |

The first thing to run after building the fork is its own test suite on its generated
test program: it proves the install without a game; then the library's driver on a BIOS
boot, `tools/emulator/test_pcsx2_session_fork.py --bios` ([PLATFORMS.md](PLATFORMS.md)).

## 3. Letting a project's sessions reach the library

A session started in a game project needs two things: the **skills** (so it knows the
library exists and where to look) and **file access** to the library folder (to read a
doc, and to write a lesson back). Three ways, pick one:

| Way | Skills | File access | Persists | Notes |
|---|---|---|---|---|
| `new_project.py --library-access`, or by hand: `python3 tools/install_skills.py <project>` plus the settings entry below | linked into `<project>/.claude/skills` | `permissions.additionalDirectories` in `<project>/.claude/settings.local.json` | yes, per project and machine | recommended; nothing to remember at launch |
| Launch with `claude --add-dir ~/Developer/PS2RecompLibrary` (or add the folder to the session in the desktop app) | loaded from the library's own `.claude/skills` | yes | no: per launch | no files written in the project |
| `python3 tools/install_skills.py --user` | linked into `~/.claude/skills`: every project on the machine | not granted: add it per project | yes | the skill descriptions then load in unrelated projects too |

The settings entry (a per-machine file that Claude Code keeps out of git; use an
absolute path):

```json
{ "permissions": { "additionalDirectories": ["/absolute/path/to/PS2RecompLibrary"] } }
```

Two facts about Claude Code that shape this (checked against its documentation,
2026-12): an entry in `additionalDirectories` grants file access only and loads no
skills, which is why the skills are linked separately; and the library's `CLAUDE.md` is
**not** loaded into a project session by either route, which is intended (section 4).
The project's own `CLAUDE.md` carries a short pointer to the library instead; the
templates already contain it.

For an **existing** project (for example the one this library was distilled from): run
`python3 tools/install_skills.py <repo>` for each repository, add the settings entry,
add the pointer paragraph and a `docs/LIBRARY_INBOX.md` to the project, and add the
project to `sync_state.toml` if it is a source the library should follow.

## 4. What it costs in tokens

The library is large on disk and cheap in context, because almost none of it is ever
loaded. Measured on 2026-12-05 (characters / 4; `python3 tools/build_index.py --tokens`
prints the current numbers):

| Layer | When it is in context | Tokens |
|---|---|---:|
| The seven skill descriptions | always, in every session of a wired project | ~980 total |
| The library section in the project's `CLAUDE.md` | always | ~370 in the decomp template, less in the port's |
| One skill body | when its trigger matches (it then stays for the session) | 520 to 1,300 each |
| `INDEX.md` | when an agent needs to find a doc | ~4,900 |
| `knowledge/00_principles.md` | once per session, if at all | ~1,600 |
| One knowledge doc | when the task needs it | median ~4,600; largest ~11,700 |
| One tool-folder README | when using that folder | ~800 to 5,500 |
| **Never loaded whole** | | |
| all 75 knowledge docs together | | ~385,000 |
| all tool and runtime code | (the project has its own copies) | ~1,700,000 |

So the standing cost of having the library wired is about 1,350 tokens per session. A
typical question ("this function is stuck at 97%") costs one skill body, plus one or
two docs: 6,000 to 12,000 tokens, once. Rules that keep it that way:

- **Route, do not read.** Skill → `INDEX.md` → the one doc. Never open a whole folder.
- **Grep the catalogues.** `mwccps2_idioms*.md`, `pitfalls.md`, `gs_exact.md` are
  tables: `grep -n -i "<symptom>"` and read the hits, not the file.
- **Delegate reading.** An orchestrator briefs a lane with the *path* of the doc that
  matters ("read first: `<library>/knowledge/compilers/matching_triage.md`"), not its
  contents. The lane pays for the doc; the orchestrator's context does not.
- **Lanes that do not need the library never open it.** A lane leaving a lesson writes
  one line in the project's inbox (section 5) without reading anything here.
- The library's `CLAUDE.md` and `AUTHORING_RULES.md` are read only by an agent that is
  about to *write* to the library.

## 5. Getting lessons back in

Three paths, cheapest first. All three end in the same place.

1. **The inbox (any lane, about 50 tokens).** The project keeps
   `docs/LIBRARY_INBOX.md`. When work teaches something that would help a different
   game, the lane appends one line: what, and where the evidence is. No library reading,
   no rules to load. The orchestrator's brief template carries the instruction.
2. **Direct contribution (a lane that already has the relevant doc open).** Skill
   `ps2-library-contribute`: edit the doc that owns the topic, with evidence and
   versions, under `AUTHORING_RULES.md`; run `python3 tools/selfcheck.py`. Best for the
   agent that just used a doc and found it wrong or incomplete.
3. **Sync from commits (catches everything else).** When the user gives commit hashes,
   or at a checkpoint: skill `ps2-library-sync` /
   [UPDATING.md](UPDATING.md). `python3 tools/sync_sources.py report --all` lists the
   library copies whose origin file changed, the library docs that cite a changed
   source doc, new files nothing cites, the commit subjects, and the open inbox lines.
   The agent transfers what generalizes, marks the commits, logs the sync, and the
   absorbed inbox lines are removed in the project.

What makes this easy in practice: every copied file records its origin, so "which
library files does this commit affect" is a lookup, not a search; and the inbox means a
lesson is captured at the moment it is learned, by the lane that learned it, even when
that lane knows nothing about the library.

The first source project adopted exactly this on 2026-12-05 (checked against its
decomp at `edcd99d9` and port at `c0bbc187`): a "PS2 recomp library" section in the
decomp's `CLAUDE.md`, a pointer paragraph in the port's, one line in the orchestrator
skill, and `docs/LIBRARY_INBOX.md` with the rules above and an empty `## Open` list.

What still takes judgment: deciding whether a lesson generalizes, finding the entry it
confirms or overturns, and stating the evidence. That is the sync agent's job, not the
lane's.

## Sources

Claude Code documentation on permissions (working directories), skills and memory
(checked 2026-12); measured sizes of this library; the source project's orchestrator
skill for the brief and hand-back rules.
