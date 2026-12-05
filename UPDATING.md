# Updating the library from a source project

Use this when a project the library was distilled from (or a new game project) has new
commits and you are asked to bring what they taught into the library. The usual prompt
is a list of commit hashes or "everything since the last sync".

The library tracks, per source repository, the last commit it absorbed
(`sync_state.toml`). Every copied file names its origin (`Origin: <repo>/<path> @
<commit>`) and every doc ends with a "Sources" list, so a commit range can be turned
into a work list mechanically. Deciding what is worth keeping is not mechanical.

## Procedure

1. **See what is new.**
   ```bash
   python3 tools/sync_sources.py status
   ```
   ```bash
   python3 tools/sync_sources.py report --source port --to <commit> --out sync_report.md
   ```
   Give `--to <commit>` whenever the source repository is still being worked in: the
   report's commit is the one to `mark` at the end, and HEAD may have moved by then.
   Use `--all` for every source up to its HEAD (without `--out` the report is printed). Where each source checkout lives is per
   machine: `sync_local.toml` (not committed; copy `sync_local.example.toml`), or
   `--path <dir>`, or `PS2LIB_SOURCE_DECOMP` / `PS2LIB_SOURCE_PORT` / `PS2LIB_SOURCE_FORK`.
   `sync_state.toml` (committed) records only what was absorbed. The tool only runs
   `git log` / `git diff` in the source repos.

   What the report looks like: one block per source, headed
   `## <source>: <last synced>..<commit> (N commits, M files changed)`; a source with
   no new commit says `Nothing new.` (and still lists its open inbox lines). Each block
   has five numbered sections and ends with the `mark` command to run when the transfer
   is done. After the last source comes one more list, only when it is not empty:
   `Origin` lines that name no known source.

2. **Work the report, section by section.**
   - *1. Copies to refresh (the origin file changed)*: a table of origin file, lines
     added / removed, and each library copy with the commit its `Origin:` line records.
     A copy reads **`done`** once that commit contains the file's last change in the
     range, so the report can be re-run as a checklist, and `mark` refuses while a row
     is not done (`--force` overrides; say why in the log). First diff the source change
     against the library copy: a fix may have been ported *from* the library, and then
     only the `Origin:` commit needs the bump. Read the diff
     (`git -C <repo> diff <old>..<new> -- <path>`). Port a bug fix or a new capability
     into the library copy **by hand, keeping the library's generalization** (config
     lookups, stripped tables, header). Do not overwrite the copy with the new source
     file. Update the commit in the `Origin:` line. A change that is only game-specific
     needs nothing but the new commit in the header.
   - *2. Docs to revisit (a library doc's Sources list cites a doc that changed)*: a
     table of source doc, lines added / removed, and the library docs citing it (eight
     shown, then a count). Read the changed source doc's diff and ask the three
     questions below. Edit the owning library doc; update its Sources if a new file is
     cited. A note under the table counts mentions that could not be matched because
     several sources have a file of that name and the bullet names no repository:
     write the repository word in the bullet (`decomp`, `port`, `fork`) and spell each
     path out (a brace list such as `docs/{A,B}.md` is not matched).
   - *3. Changed, with no copy and no citing Sources list*: new or uncited docs, tools
     and runtime files, each with the library files that mention it ("named in": for
     example a README row saying it was not copied). Most per-area and per-level
     files are game-specific and need nothing. A new tool, a new generic module (a
     platform backend, a launcher, a performance technique) or a new process doc is a
     candidate: copy or distill it under `AUTHORING_RULES.md`. A source with an `only`
     list in `sync_state.toml` (the fork: its docs) is watched through that list alone.
   - *4. Commits (oldest first)*: read the subjects for lessons that live nowhere else:
     a reverted approach, a wall overturned, a regression and how it was found, a
     measured speed-up, a user decision. Commit messages in these projects carry the
     "why".
   - *5. Inbox*: the open one-line lessons lanes queued in the project's
     `docs/LIBRARY_INBOX.md` (`Empty.` when there are none; `status` prints their count
     too). Each is a pointer: read its evidence, transfer what generalizes, and
     afterwards remove the absorbed lines in the project (a normal project commit under
     that project's rules).
   - *Origin lines that name no known source* (after the last source, when any
     exist): a copy whose `Origin:` line the tool cannot read is invisible in section 1.
     Write one `Origin: <repo>/<path> @ <commit>` line per source file, each on its own
     line.

3. **The three questions for every change.**
   1. Would this help a *different* game? If not, leave it in the game's repo.
   2. Does it confirm, refine or **overturn** something the library already says? Then
      edit that entry (say what overturned it); do not add a second, contradicting one.
   3. What is the evidence, and on which compiler / tool / emulator version? Label it.

4. **Check and record.**
   ```bash
   python3 tools/selfcheck.py
   ```
   ```bash
   python3 tools/sync_sources.py mark port <commit>
   ```
   Delete the report file(s). Add an entry to `SYNC_LOG.md` (date, range, what was
   transferred, what was read and deliberately left out). Update `INDEX.md` for new docs and the folder README for new
   or changed tools. Commit only when the user asks.

## Adding a later game as a source

A new game's repositories become sync sources the day they have their first commit, so
its lessons arrive the same way the first project's do:

1. In `sync_state.toml` add one table per repository, named for the game (the names
   `decomp`, `port` and `fork` stay the first project's):
   ```toml
   [sources.<game>-decomp]
   last_synced = "<the repository's first commit>"
   aliases     = ["<game>-decomp"]        # the repository's folder name
   inbox       = "docs/LIBRARY_INBOX.md"
   ```
2. In the git-ignored `sync_local.toml` give each its `path` on this machine
   (or `PS2LIB_SOURCE_<NAME>` with the name upper-cased).
3. A file copied from that game into the library writes its header as
   `Origin: <game>-decomp/<path> @ <commit>`, and a Sources bullet names the repository
   (for example: <game>-decomp `docs/X.md`), because bare `decomp` means the first project.
4. `python3 tools/sync_sources.py status` then lists it; `report --source <game>-decomp`
   works as for any other source.

What that game confirms or overturns goes to
`knowledge/lessons/second_project_log.md` first (one dated line), then into the owning
doc during the sync.

## Where the expected next topics land

| Topic arriving from the source project | Goes to |
|---|---|
| Launcher (options UI, profiles, settings storage) | a new launcher doc under `knowledge/recomp/`; registry pattern already in `knowledge/recomp/architecture.md` and `templates/project/docs/LAUNCHER_OPTIONS.md`; generic code under `runtime/` |
| Windows / Linux platform layers (window, presenter, audio, gamepad, movie) | `knowledge/recomp/platforms.md` (it currently records that only macOS and iOS are real), `runtime/platform`, `runtime/gfx`, `runtime/audio`; flip statuses in `runtime/README_GRAPHICS.md` and `PLATFORMS.md` |
| Performance work (CPU, energy, GPU, memory, load time) | `knowledge/recomp/performance.md`, `knowledge/recomp/render_architecture.md`, `knowledge/recomp/gs_on_gpu.md`; open items in `knowledge/lessons/open_questions.md` |
| Fixes found by the user's thorough run | the doc that owns the mechanism, plus `knowledge/agents/pitfalls.md` or `knowledge/lessons/time_sinks.md` when the *way it hid* is the lesson |
| New matching levers or overturned walls | `knowledge/compilers/` (keep idiom IDs stable; append) |
| Pipeline or tool fixes | the library copy (section 1 of the report) and its README |
| Orchestration lessons, new standing decisions | `knowledge/agents/` and the templates |
| Emulator fork features, setup, known gaps (its `AGENTS.md`, `agent/README.md` and `agent/docs/` only; no emulator source is read) | `knowledge/emulator/debug_fork.md`, `capture_recipes.md`, `session_safety.md`; a changed client interface also means `tools/emulator/pcsx2_session.py`, `tools/video/videocfg.py` and their READMEs |
| A second game's results | wherever the rule lives: change "untested on a second game" to what was observed |

## Rules that still apply

`AUTHORING_RULES.md` in full: nothing disc-derived, no disassembly, no third-party code,
no fork source, read-only on the source repos, and do not run builds or the emulator in
a source repo that another session is using.
