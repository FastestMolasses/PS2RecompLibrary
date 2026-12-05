# Authoring rules for this library (read before writing anything here)

This library distills what the Extermination (PS2, SCUS-97112) matching decompilation
and its native port taught us, so the next PS2 decomp/recomp starts from it instead of
from zero. Everything in it must be safe to keep, share and reuse on a different game.

Sources (read-only). Where each checkout lives on a machine is in `sync_local.toml`
(not committed; `sync_local.example.toml` shows the shape); which commit of each the
library has absorbed is in `sync_state.toml`:
- the Extermination decomp repository (first distilled at commit 61be81f3)
- the Extermination native-port repository (first distilled at commit aaa50ba1)
- emulator fork docs (documentation only). First distilled from the fork's earlier,
  game-named checkout (its top-level docs and its docs folders). Since 2026-12-05 the source is
  the **general fork** named in `sync_state.toml` (`[sources.fork]`, branch
  `agent-debug`): its `AGENTS.md`, `agent/README.md` and `agent/docs/*.md`. Its
  MIT-licensed Python client (`agent/python/pcsx2dbg`) may be opened only to confirm a
  call signature that a library tool uses. Nothing under its `pcsx2/`, `pcsx2-qt/`,
  `common/`, `3rdparty/`, and no C/C++ file, is ever opened (rule 3 below).
- the source project's agent memory notes (standing decisions; kept outside any repository)

## 1. What may never enter the library

1. **Nothing disc-derived.** No ISO/ELF/overlay bytes, no extracted assets, no RAM or
   save-state dumps, no captured frames/audio, no original data tables or strings copied
   out of the game, no content of the repos' `asm/`, `build/`, `extract/`, `elf/`,
   `assets/`, `data/`, `iso/` folders.
2. **No disassembly.** No instruction listings, no "mnemonic operands" lines, no pasted
   objdump/splat output, no CodeWarrior `asm` function bodies from `src/`. Describe
   behaviour in words or C. Naming a single mnemonic in prose to explain a rule is fine.
   A C snippet you write to illustrate a compiler idiom is fine; a decompiled game
   function reproduced in full is not (use a short, made-up example with the same shape).
   The one exception is **port source kept as `reference`** under `runtime/`: the
   port's own C translations of original routines, copied as worked examples of the
   translation and binding patterns. Each such file is marked `reference`, carries no
   listing and no disc bytes, and is named in `PROVENANCE.md` ("Translated original
   routines") so the whole set can be found, reviewed or removed in one step. Do not add
   to that set without the user's say-so.
3. **No third-party code or binaries.** Not m2c (GPL-3), not decomp-permuter, not
   objdiff/wibo binaries, not compiler binaries (mwccps2, ee-gcc), nothing from the
   PCSX2 fork's source tree (GPL-3; do not even open its C/C++ files), nothing from
   `PCSX2-MCP/`. Record instead: where to get it, the pinned version/commit, and a prose
   description of our local changes or wrapper scripts (our own wrappers may be copied).
4. **Nothing from pre-release or prototype builds of a game**, or from any other material
   a project's owner has said stays local to their machine. Console SDK manuals (Sony's GS,
   VU, SPU2, library references and the like) may be used as sources of hardware and
   library facts: cite the manual and section where a table or rule comes from it,
   exactly like any other source.
5. **No personal data** (names, e-mail addresses, home paths other than as `<repo>`
   placeholders in examples).
6. Do not look at or reference any other repository under `~/Developer` or elsewhere.
   (The source repositories listed in `sync_state.toml` are the only exceptions, each
   within the limits stated above.)

## 2. How to treat the source repos while reading them

Another agent session is using the emulator and the CPU right now. So:
- Read-only: no edits, no `git add/commit/checkout/stash`, no file moves or deletions
  in the source repos. `git log`/`git show`/`git grep` are fine.
- No builds, no container runs, no emulator, no long tests, nothing that writes into the
  source repos' `build/`. Cheap commands only (grep, wc, sed -n, python one-liners).
- Big docs (FINDINGS.md 17k lines, PROGRESS.md 8k, FULL_RUN_PLAN.md 6k, PCSX2_FORK.md)
  are grepped and read in sections, never dumped whole.

## 3. How to write

- Write for **the next PS2 game**, not for Extermination. A game-specific fact appears
  only as a labelled example ("Extermination example: ...") when it makes a rule concrete.
  Addresses and function names from Extermination are allowed inside such examples.
- Say what kind of claim each rule is: *PS2 hardware/SDK fact*, *compiler behaviour
  (name the compiler + version)*, *tool behaviour (splat/objdiff/binutils/PCSX2)*, or
  *project convention*. Give the evidence in one clause (how it was measured or which
  doc/commit recorded it). Mark anything not verified as **unverified**. If the source
  docs later overturned a claim, record the overturning ("a wall is a mechanism with
  preconditions, not a capability denial").
- Lead with what to do. Then the why in a sentence. Then the tell-tale symptom that
  sends a reader to the rule. Lessons that cost days get a "Cost" line (how long it hid).
- Every doc starts with: a title, a two-to-three-line "Use this when ...", and ends with
  a "Sources" list of the files it was distilled from (repo-relative paths).
- Dense and grep-friendly: stable headings, one rule per bullet or short paragraph,
  tables for catalogues. No filler, no session narrative, no dates unless they matter.
  Keep a doc under ~600 lines; split by topic instead of growing one file.
- Cross-link with relative paths. Do not duplicate another doc's content; link to it.

## 4. How to copy a tool or source file

- Only our own original code (decomp `tools/` minus `tools/m2c`, `tools/permuter`,
  `tools/bin`, `tools/eegcc/ee-gcc*`, `tools/mwccps2*`; port `tools/` and `src/`).
- Each copied file gets a header comment/docstring block:
  `Origin: <repo>/<path> @ <commit>` / `Status: generic | needs-config | reference` /
  one line on what to adapt. A file gathered from several source files carries one
  such `Origin:` line per source file, each complete on its own line (the sync tool
  reads them line by line; a multi-line or prose Origin is invisible to it). Meanings:
  - **generic**: no game knowledge inside; runs on any PS2 project as is.
  - **needs-config**: the game-specific constants were moved to the project config
    (`tools/common/ps2project.py`, section 5) or to clearly marked parameters;
    **untested on a second game** unless you actually ran it.
  - **reference**: tied to Extermination's formats/addresses; kept as a worked example
    of the technique. Strip embedded game data tables that are disc-derived; keep the
    method.
- Prefer small mechanical parameterization over rewrites. Never leave a tool that
  silently points at Extermination paths: either it reads the config or it is
  `reference`.
- A copied Python file must pass `python3 -m py_compile`. Run its unit tests only if
  they need no disc data and finish in seconds; say in the README whether you did.
- Every tool folder has a `README.md`: one row per file (purpose, status, inputs,
  what to adapt), then "how these fit together".
- Check each copied file for embedded disc-derived data (byte tables, strings from the
  game, instruction listings in comments) and remove or do not copy.

## 5. Project config convention for generalized tools

Generalized tools read `ps2project.toml` from the project root through
`tools/common/ps2project.py` (`load()` walks up from the cwd, or takes
`PS2PROJECT=<path>`). See `examples/extermination.ps2project.toml` for the shape:
`[target]` (serial, boot ELF name, hashes, load address, entry, gp), `[paths]`,
`[compilers]`, `[emulator]`, free-form extra tables per tool (`[tool.<name>]`).
Add keys as needed and document them in your tool README; do not invent a second
config mechanism.

## 6. Portability

The library is meant to be used from macOS, Linux and Windows. Library helpers are
Python (no shell-only helpers), paths go through `pathlib`, per-machine locations live in
config or environment variables, and a tool that needs a POSIX-only or macOS-only
facility says so in its header and README row. Real work was done on macOS only. CI
(`.github/workflows/ci.yml`) runs the library's helpers, a scaffolded project and the
bundled synthetic-data tests on macOS, Linux and Windows with Python 3.11 and the
current stable; anything that needs a compiler, a disc or the emulator is untested off
macOS. Record the first Linux or Windows run of anything in `PLATFORMS.md`, and add a
new disc-free test to `tests/scaffold_smoke.py` so CI keeps proving it. Name the text
encoding on every read and write, build tree-relative names with `as_posix()`, and keep
to Python 3.11 syntax.

## 7. Keeping the library current

Source projects keep moving. `sync_state.toml` records the last commit absorbed from
each; `tools/sync_sources.py` turns a commit range into a work list; `UPDATING.md` is
the procedure and `SYNC_LOG.md` the record. Keep `Origin:` lines accurate (repo, path,
commit): the sync tool depends on them.

## 8. Report back

List: files written (path + line count), the most important findings, every claim you
could not verify, what you deliberately skipped and why, and anything in the sources that
looked wrong, contradictory or stale.
