---
name: ps2-library-sync
description: Bring new commits from a source project (the Extermination decomp, its native port, the emulator fork's docs, or a later game) into the PS2 recomp library: find which library copies and docs a commit range touches, transfer what generalizes, clear the project's inbox, record the sync. Use when the user gives commit hashes or a range and asks to update, sync or transfer knowledge to the PS2RecompLibrary, says a decomp/recomp has new work the library should learn from, or asks to absorb a project's docs/LIBRARY_INBOX.md.
---

# Syncing the library from new commits

Library root: `~/Developer/PS2RecompLibrary` (or `$PS2LIB`). The full procedure is
`UPDATING.md` there; read it first. This skill is the short form.

## Steps

1. From the library root, see what is unabsorbed and build the work list:
   ```bash
   python3 tools/sync_sources.py status
   ```
   ```bash
   python3 tools/sync_sources.py report --source <decomp|port|fork> --to <commit> --out sync_report.md
   ```
   (`--all` reports every source up to its HEAD; without `--out` the report is
   printed.) If the user gave specific hashes rather than a range, report up to the
   newest one and use the commit list (section 4 of the report) to stay within what
   they named. If a hash is older than the recorded `last_synced`, it was already
   absorbed: say so.
2. Read the report. It has one block per source
   (`## <source>: <old>..<new> (N commits, M files changed)`, or `Nothing new.`), each
   with five sections and, at its end, the `mark` command to run afterwards:
   1. *Copies to refresh*: origin file, lines changed, the library copy and the commit
      its `Origin:` line records; a copy reads `done` once that commit contains the
      change, and `mark` refuses while one is not done.
   2. *Docs to revisit*: changed source docs and the library docs whose Sources cite
      them, plus a count of mentions it could not attribute to one repository.
   3. *Changed, with no copy and no citing Sources list*: everything else, with the
      library files that name each file.
   4. *Commits*, oldest first.
   5. *Inbox*: the open lines of the project's `docs/LIBRARY_INBOX.md`.
   After the last source, when any exist: `Origin` lines that name no known source
   (fix them; such copies are invisible in section 1).
   For each row read the actual diff in the source repo
   (`git -C <repo> show <hash> -- <path>` or `git diff <old>..<new> -- <path>`). The
   source repos are **read-only**: no edits, no builds, no emulator there.
3. Transfer:
   - **Copies to refresh**: port fixes and new capabilities into the library copy by
     hand, keeping its generalization; bump the commit in its `Origin:` line; re-run
     the report until every row reads `done`.
   - **Docs to revisit / commits**: for each change ask whether it helps a different
     game, whether it confirms, refines or overturns an existing entry (edit that
     entry), and what the evidence and tool versions are.
   - **New files**: copy or distill only what is generic, under `AUTHORING_RULES.md`
     (nothing disc-derived, no disassembly, no third-party code, no fork source).
   - **Inbox**: transfer what generalizes; the absorbed lines are then removed in the
     project, under that project's rules.
   - **The fork**: only its `AGENTS.md`, `agent/README.md` and `agent/docs/` are read.
     When its client interface changed (variable names, launch arguments, the profile
     schema), the library's drivers need the same change: `tools/emulator`,
     `tools/video/videocfg.py`.
   `UPDATING.md` has a table of where launcher, platform, performance and fix topics
   belong.
4. Update `INDEX.md` and the folder READMEs for anything added
   (`python3 tools/build_index.py --fix` rewrites the line counts). Flip statuses that the
   new work changes (a platform that became real, a tool that ran on a second game).
5. Verify and record:
   ```bash
   python3 tools/selfcheck.py
   ```
   ```bash
   python3 tools/sync_sources.py mark <source> <commit>
   ```
   Add the entry to `SYNC_LOG.md`: range, what was transferred, what was read and left
   out. Delete `sync_report.md`. Commit only when the user asks.

## Report back to the user

Say what was transferred (by doc/tool), what the commits contained that was
game-specific and left out, anything in the new work that contradicts the library (and
how you resolved it), and what could not be verified.
