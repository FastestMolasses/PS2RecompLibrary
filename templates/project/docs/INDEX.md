<!--
SKELETON: docs/INDEX.md.
Rules of use
- One screen. One line per doc: the question it answers. Give the SIZE of every big doc
  in tokens (bytes / 4) and say "grep, never read whole".
- For the biggest doc, list its sections by line range so a brief can name a range.
- Refresh it in the docs-upkeep lane and whenever a doc is added, renamed or deleted.
- Briefs point here instead of naming big docs. (A brief that named three big docs put
  ~115k tokens into a lane before it started.)
Delete this comment in the project copy.
-->

# Docs index (open only what you need)

**Orchestrating?** Load the project skill `orchestrator` (`.claude/skills/orchestrator/SKILL.md`).

Start: HANDOFF.md (current state, ~<N>k tokens). Sizes: FINDINGS ~<N>k tokens,
PROGRESS ~<N>k: grep, never read whole.

## Decomp repo docs/
- HANDOFF.md: goal, current state, open user decisions, toolkit pointers.
- PROGRESS.md: dated history and roadmap, newest first; grep by function or date.
- PIPELINE_PERF.md: measured build/emulator/token costs and the plan to cut them.
- FINDINGS.md: reverse-engineered formats and engine behavior (sections below).
- CURIOSITIES.md: cut/hidden/unused content and engine quirks.
- FUNCTIONS.csv: every function (address, size, status, callers); status is generated.
- NEARMISS.md: registry of readable near-miss C (not byte-identical).
- <MATCHING GUIDE / REFERENCE>: compiler idioms, the build loop, process lessons.
- <OVERLAY / LINKER DOCS>; <AREA>_OVERLAY.md: per-module decompilation status.
- <EMULATOR FORK DOC>: start here for any emulator work.
- <CAPTURE DOCS>: what each original capture holds.
- <REPACK / MODDING DOCS>.

## FINDINGS.md sections (by line; grep the heading)
- <FROM>-<TO>: <topics>.
- <FROM>-<TO>: <topics>.

## Port repo ../<PORT REPO>/docs
- <AUDIT / ROADMAP DOC>; <CENSUS DOCS>.
- *_ROUTE.md: original route, captures, phases per level.
- <AREA>_PORT.md: per-area port notes and asset exports.
- PORT_PROFILES.md, FIDELITY_FEATURES.md, LAUNCHER_OPTIONS.md: profiles, public fidelity
  list, options/decisions.
- FINISH_LINE.md: remaining-work list (near the end).
- Port CLAUDE.md: tests, cleanup, port rules.
- LIBRARY_INBOX.md: one-line lessons queued for the PS2 recomp library (a queue; normally empty).
