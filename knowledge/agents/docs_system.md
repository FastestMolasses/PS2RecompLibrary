# The documentation system that carries state across sessions

Use this when you set up a new project's docs, when a session starts cold and you need
to know which file holds what, or when a doc has started to bloat. Agents have no
memory between sessions: the docs **are** the project's memory, and their shape decides
how many tokens every later turn costs. Skeletons for the files named here are in
[templates/project/](../../templates/project/) (the two `CLAUDE.md` templates) and
[templates/project/docs/](../../templates/project/docs/).

All of this is **project convention**; the evidence is how Extermination's docs
behaved over months and the token measurements in its `docs/PIPELINE_PERF.md`.

## 1. The rule

**Nothing may live only in chat history.** State, decisions, findings and lessons go
into files in the same session as the work. "Keeping the docs current" is part of
finishing any task, not a follow-up.

## 2. The files and what each is for

| File | Purpose | Shape rule | Who writes |
|---|---|---|---|
| `CLAUDE.md` (one per repo) | persistent instructions loaded every session: what the project is, hard rules, environment, toolchain, **pinned target identity**, scope, how to work with the user, verification toolkit, test policy, cleanup policy | stable; edited only when a rule or standing decision changes; always loaded, so keep it lean (both files plus the memory index were ~11k tokens on every turn) | orchestrator, with the user's decisions quoted and dated |
| Orchestrator skill (`.claude/skills/orchestrator/SKILL.md`) | the coordinator's playbook: session start, lanes and tiers, worktrees, merge/verify, the hard-rules block for briefs, standing decisions, pitfalls | loaded on demand; updated whenever the pipeline or a standing decision changes | orchestrator |
| `docs/HANDOFF.md` | the short, current cross-repo entry point: goal, state, open user decisions, toolkit pointers | **replaced, never appended**; cap ~3k tokens; history moves out | every lane at its end; orchestrator at session end |
| `docs/INDEX.md` | which doc answers what, one line per doc, **with token sizes** and "grep, never read whole" for the big ones; line ranges of the big file's sections | one screen | docs-upkeep lane |
| `docs/PROGRESS.md` | dated history and roadmap, **newest first**; each entry ends with the gate result | append at the top; grep by function or date | integration lanes |
| `docs/FINDINGS.md` | technical reference: reverse-engineered formats and engine behaviour | sectioned by topic; large; grep it; the index lists its sections by line | any lane that learns a format or behaviour |
| `docs/CURIOSITIES.md` | cut, hidden, unused content and engine quirks; the source for cut-content switches | stable entry numbers; a status per entry (decoded / partial / unverified / withdrawn); withdrawn entries keep their number | any lane that finds or disproves one, same session |
| Per-overlay docs (`docs/<AREA>_OVERLAY.md`) | decomp status of one loadable module: what it is, split handling, status, behaviour from the matched C, matching notes, verification, known gaps | one per module | decomp lanes |
| Per-area port docs (`docs/<AREA>_PORT.md`) | port state of one area: beats, what is bound, exports to run after a merge, checks, open items, one results section per lane | one per area | port lanes |
| Per-subsystem port docs | one subsystem's original behaviour, the translation, its oracle and numbers | one per subsystem | port lanes |
| Route docs (`*_ROUTE.md`) | the original route through a level: beats, captures, phases | one per level | capture lanes |
| `docs/NEARMISS.md` | registry of readable C that is not byte-identical: function, address, size, %, compiler, reason | rows appended by the integrator tool; % re-measured, never an agent's claim | integrator |
| `docs/FUNCTIONS.csv` | every function: address, size, status, callers, subsystem | **status column generated** by a reconcile tool from the build; never hand-edited | tool |
| Census docs | every original function a route/the game can reach and whether the port translates or binds it | generated; reviewed ledgers beside it | tool + review lane |
| Port `docs/LAUNCHER_OPTIONS.md` | registry of every option with its Original value, **and the decisions the user still has to review** | status tags; updated in the commit that adds, decides or builds an option | any lane |
| Port `docs/FIDELITY_FEATURES.md` | the public, evidence-backed list of what the port reproduces | entry = claim + how + evidence + status; never overclaim | lanes, in the commit that proves a behaviour |
| Port `docs/PORT_PROFILES.md` | the rules of the Original and Enhanced profiles | stable | orchestrator with the user |
| Port `docs/FINISH_LINE.md` | the remaining-work list near the end: what no recording proved or still fail-stops, prioritized | rows struck as lanes land; one results section per lane | finish lanes |
| `docs/PIPELINE_PERF.md` | measured build/emulator/test/token costs and the optimization plan | every figure measured unless marked estimate | orchestrator and perf lanes |
| Matching guide / reference (`docs/fanout/`) | compiler idioms, the build loop, wave batches, process lessons | idioms numbered; batch sections dated | integration lanes |
| Memory (outside the repo) | the user's standing decisions and durable lessons, one short file each plus an index | index lines must stay true: agents read them as user intent | orchestrator |

The decisions registry deserves emphasis: every question that only the user can answer
(a policy choice, a tolerance, an orchestrator's non-original stopgap) goes into
"Decisions for the user to review" with its options, what is built today, and a status
(REVIEW / DECIDED / BUILT / CANDIDATE). The user reviews that list at pauses; nothing
waits in chat.

## 3. Session start reads

Cheap first: both `CLAUDE.md` → `HANDOFF.md` → `INDEX.md` → `PIPELINE_PERF.md` (the
orchestrator) or the one to three docs the brief names (a lane). Big docs are grepped by
heading and read by range.

## 4. Evidence and status vocabulary

Use the same small set of words everywhere, defined once at the top of each registry:

- For behaviour claims: **VERIFIED** (an original-instruction oracle or an original
  capture exercises it, and it is live), **PARTIAL** (says exactly what is and is not
  covered), **PLANNED** (not a feature yet).
- For curiosities: **decoded / partial / unverified / withdrawn**. Only decoded entries
  may become player switches.
- For options: **REVIEW / DECIDED / BUILT / CANDIDATE**.
- For functions: generated statuses (readable, nearmiss, asm body, undecompiled, compiled
  C that is partial, C that links from assembly, merged).

"A label is not evidence": an entry built on a name or a description is `unverified`.
Entries move up only on evidence, and each cites the doc section, test name, commit and
numbers. State what the claims are relative to (Extermination: "all accuracy claims are
relative to emulator recordings; the project has no real console to measure").

## 5. Hygiene

- **Delete obsolete and superseded docs** (`git rm`, then fix every reference; git
  history keeps them). Outdated docs mislead later agents; the triggering example was an
  inventory "written by an older model" that kept being trusted.
- Untracked docs are never hard-deleted: move them to an ignored archive folder.
- No stale labels, duplicates or unsupported claims in registries. When work proves an
  entry wrong, fix the entry in the same session and keep the old claim as "withdrawn"
  so it is not reintroduced.
- Do not edit a doc a running chain maintains; apply hygiene after it finishes.
- No disassembly, no game text (describe, do not quote), no disc data in any doc; the
  leak guard scans docs too ([legal_and_safety_rules.md](legal_and_safety_rules.md)).
- A rewritten instruction file says so at its top ("the previous version's feature
  claims were largely unverified; treat history as unreliable") instead of silently
  replacing claims.
- Numbers are re-checked against their source before any public quote; decomp counts
  need a fresh build and gate.

## 6. What bloated, and the fix

| What bloated | Size reached | Fix |
|---|---|---|
| HANDOFF: lanes appended their status paragraph each session | 18 KB in one paragraph; the file 31k tokens | each paragraph is REPLACED; a hard cap (~3k tokens); older status moved to a history file / the progress log |
| FINDINGS | 262k tokens (17k lines) | never read whole; the index lists its sections by line range; briefs name a section |
| PROGRESS | 132k tokens | newest first, grep by date or function |
| Census and readiness docs in the port | 158k / 91k / 67k tokens | generated; read by section |
| The memory index | 13.8 KB loaded every turn | one line per memory, trimmed; superseded lines marked as such |
| Port `CLAUDE.md` | ~500 lines of largely unverified feature claims | rewritten to rules + pointers; claims moved to evidence-backed docs |
| The finish-line doc | 1,646 lines: the list plus 20+ lane result sections | acceptable as a closing ledger, but each lane edits only its own rows/section so merges stay mechanical ([tools/agents/resolve_table_conflict.py](../../tools/agents/resolve_table_conflict.py)); on the next project, put lane results in per-lane files and keep the list short (*suggestion, not tried*) |
| Fidelity-features doc | 3,346 lines | grep by entry title; keep the "what faithful means" header and the maintenance rules short and first |
| Tool output pasted into docs | n/a | docs cite a log path or a receipt folder; receipts a committed doc cites are never deleted |

A brief that said "read HANDOFF, the emulator doc and the performance doc" put ~115k
tokens into a lane before it started. The index exists to prevent that.

## 7. Registries generated by tools

Anything that can drift is generated:

- The function status table is derived from the source marker, the link-provenance audit
  and a fresh objdiff report; a check mode exits non-zero when stale. Hand-editing had
  left 1,881 of 2,957 rows wrong.
- The near-miss registry rows come from the integrator with the re-measured %.
- The census is regenerated by its tool; reviewed ledgers sit beside it.
- The asset freshness stamp file is written by the freshness tool.
- The test sweep baseline lists each known failure with a reason and an owner.

Order matters: build → gate (writes the report) → reconcile.

## 8. Per-lane records

- Each lane's results get their own dated section in the doc of the area it worked on
  ("Lane X results: ..."), with the evidence lines and the commit.
- Scratch receipts live in ignored `build/<lane>/`; a doc that cites a receipt keeps it
  alive (cleanup never deletes cited receipts).
- At session end: clean scratch, stop your emulator, update HANDOFF.

## 9. The end-of-project doc audit

*Project convention, measured once (Extermination, 2026-12-05).*

Do one before a project is handed on, published or used as a reference. In the source
project the hygiene rules of section 5 were in force for months and the docs still
carried about 80 stale, contradictory or wrong statements across two repositories.
The docs were kept current where lanes worked; they rotted where nobody had a reason
to look.

**What goes stale (the categories to look for):**

- **Headline numbers**: a match percentage, unit count or function population quoted
  in the instruction file or an index long after the build that produced it; several
  values for "the number of functions" with no stated definition.
- **Goal paragraphs and scope rules**: "current goal", test scope and never-delete
  lists that describe the goal of three phases ago.
- **Heading dates**: "Current status (date)" over content edited for months after it.
  A heading date is a creation date unless the section says otherwise.
- **Wall verdicts**: "never matchable", "proven dead", "skip these" entries that were
  overturned later, in guides, playbooks, wave prompts and test-case folders. The
  correction existed, somewhere else.
- **Tool docstrings and comments**: a compiler version, an image architecture, a
  command line or a helper the tool no longer has; a retired tool that still runs; a
  test whose fixture went stale and fails silently because nobody runs it.
- **Findings superseded elsewhere without a banner**: a format or behaviour finding
  corrected in a later section or another doc while the first statement stands
  unmarked; registry rows for items already resolved; a decision called "pending" in
  four places after it was made.
- **Lost material**: a guide cut down to its latest batch, the catalogue surviving only
  in history. (Restored from history as its own file, with a header saying which of its
  verdicts were overturned.)

**How it was run:**

- **Input: a list of stale statements**, one row per statement with the file and what
  is true instead. Here the list came for free from an outside reading: ten passes
  distilling the project into this library reported everything that contradicted
  something else. Without such a reading, generate the list first (one read-only pass
  per doc family, each told to report contradictions, undated numbers and verdicts,
  not to fix anything).
- **Three fixers in parallel**, split so no two touch one file: tools; instruction
  files and skills; docs. About half an hour of wall time each. Tool fixes went
  through the gate; doc fixes through the leak guard.
- **Correct in place, visibly.** Each fix says "corrected <date>" where the old
  statement stood and keeps what the old text claimed, so a reader who remembers the
  old claim finds its overturning. A superseded section gets a banner at its top, not
  only a correction elsewhere.
- **Leave what another session owns.** A plan file a live lane was editing kept its
  stale rule; the audit recorded it as open instead of colliding.
- **Questions of policy go to the owner**, not to a fixer. The audit set aside three
  citations of console SDK manuals as "provenance items" under a source rule the
  owner then withdrew the same day: the rule had been an agent's inference
  ([legal_and_safety_rules.md](legal_and_safety_rules.md) section 4). Asking was the
  right move; the six weeks before anyone asked were the cost.
- **Check the result against the list**, row by row, and keep the rows that were not
  fixed as open items with a reason.

What the audit could not fix and a new project can avoid: numbers quoted without their
denominator and build date (section 4), and verdicts written as facts instead of as
hypotheses with preconditions ([../compilers/walls_and_overturned_walls.md](../compilers/walls_and_overturned_walls.md)).

## Sources

- decomp commits `0183ab84` (tools), `29210a4b` (instruction file, skill, library inbox),
  `eb7bbba8` (docs); port commits `35acef60`, `c0bbc187` (the end-of-project audit)
- decomp `CLAUDE.md` ("Project state & documentation"), `docs/INDEX.md`, `docs/HANDOFF.md`,
  `docs/HANDOFF_HISTORY.md` (structure), `docs/PROGRESS.md`, `docs/FINDINGS.md`,
  `docs/NEARMISS.md`, `docs/CURIOSITIES.md` (headers and rules only)
- decomp `docs/PIPELINE_PERF.md` (section 5), `.claude/skills/orchestrator/SKILL.md`
- port `CLAUDE.md`, `docs/LAUNCHER_OPTIONS.md`, `docs/FIDELITY_FEATURES.md`,
  `docs/PORT_PROFILES.md`, `docs/FINISH_LINE.md` (structure)
- project memory: docs-hygiene, functions-csv-unreliable, orchestrator-optimize-pipeline,
  streak-decision-open, faithful-experience-not-hardware, subagents-follow-latest-user-message
