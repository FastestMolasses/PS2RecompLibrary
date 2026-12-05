<!--
SKELETON: docs/HANDOFF.md (decomp repo; it is the cross-repo entry point).
Rules of use
- SHORT and CURRENT. Cap: about 3k tokens (~12 KB). It is read at every session start.
- Every state paragraph is REPLACED when it changes, never appended. History goes to
  docs/PROGRESS.md (or a HANDOFF_HISTORY.md). The source project's handoff grew to 31k
  tokens when lanes appended; one paragraph alone reached 18 KB.
- Every lane updates its own line at its end; the orchestrator updates the rest at
  session end. Cite commits as "<repo> <short hash>".
- No disassembly, no game text, no disc data.
Delete this comment in the project copy.
-->

# HANDOFF — <GAME> (PS2) decomp + native port

**Orchestrating?** Load the project skill `orchestrator` (`.claude/skills/orchestrator/SKILL.md`).

Short, current entry point. Which doc answers what: `docs/INDEX.md`. Older status:
`docs/PROGRESS.md`. Measured pipeline costs: `docs/PIPELINE_PERF.md`.

Working directory: `<THE ONE CANONICAL CHECKOUT>` (port: `../<PORT REPO>`).
<NAME ANY STALE COPY THAT MUST NOT BE USED>

## Goal and rules
1. Read both `CLAUDE.md` files first (hard rules, fidelity rules, test policy, cleanup).
2. Goal: <ONE PARAGRAPH: the user's current goal, quoted and dated, and its measurable
   definition of done>.
3. <THE NEXT GOAL AFTER IT, IF STATED>

## Current state (<DATE>)
<REPLACE, never append. At most ~15 lines:>
- Decomp gate (last FRESH build, <DATE>, <hash>): <units matched / total>, boot ELF
  byte-identical, <N/N> overlays, provenance clean.
- Port main <hash>: <what plays, against which recordings, the reference counts>.
- Running lanes: <NAME: branch/worktree, what, since when> | none.
- Paused? <yes: since when, at whose request, what resumes first | no>.

## Latest (<DATE>)
<REPLACE. What merged since the last session, one line per lane with its hash and its
evidence line. Older entries move to PROGRESS.md.>

## Open bugs
- <symptom; where seen; what was ruled out; lane or "unowned">

## Open user decisions
- <decision, options, what is built today>. Full registry: port `docs/LAUNCHER_OPTIONS.md`
  "Decisions for the user to review".

## How to start (toolkit pointers)
- Decomp gate: `<BUILD COMMAND>` then `<GATE COMMAND>` (<times>).
- Original runtime: `<EMULATOR DRIVER>` under the run lock `<LOCK>`; start only your own,
  stop only your own. Reference states: `<FOLDER>`.
- Oracles: port `tools/test_*_reference.py`.
- Port fast build: `<COMMAND>`. New worktrees: `python3 tools/agents/worktree_link.py`.
- Lanes own disjoint files; commit with `git commit -- <paths>` after
  `python3 tools/agents/check_no_disassembly.py --staged`; never stage while another lane commits
  in the same checkout.
- At session end: clean scratch, stop your emulator, update this file.
