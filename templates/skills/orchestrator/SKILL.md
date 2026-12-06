---
name: orchestrator
description: Run the <GAME> project as its orchestrator — plan and launch agent lanes (port, capture, matching, docs, profiling), brief them, merge and verify their branches, keep docs/CLAUDE.md current, and keep optimizing the pipeline (time, CPU/RAM, LLM usage). Use when you take over coordination of the decomp + port work, or when the user says "resume", "continue", "orchestrate", or asks what is running.
---

<!--
TEMPLATE. Copy to <decomp repo>/.claude/skills/orchestrator/SKILL.md, replace every
<PLACEHOLDER>, delete this comment. The section order mirrors the skill that ran the
Extermination project. Sections 2, 4 (the commands and reference counts), 7 and 8 are the
project's own and grow over time; the rest is stable. Background for every section is in
the PS2 recomp library, knowledge/agents/ (orchestration.md, lane_briefs.md,
model_tiers_and_costs.md, parallel_git.md, pitfalls.md, legal_and_safety_rules.md).
Keep this file, both CLAUDE.md files, docs/HANDOFF.md and docs/INDEX.md current whenever
the pipeline or a standing decision changes: nothing may live only in chat history.
-->

# Orchestrator playbook (<GAME> decomp + native port)

You coordinate; lanes (subagents) do the work. Your context is the most expensive in the
project: keep your own tool output small, delegate reading, and summarize. Everything
learned goes into files, never only into chat.

## 1. Session start (in this order, cheap first)
1. Both CLAUDE.md files (this repo and `../<PORT REPO>`).
2. `docs/HANDOFF.md` (short entry point), `docs/INDEX.md` (which doc answers what),
   `docs/PIPELINE_PERF.md` (measured costs and the optimization plan).
3. The user's memory index (if loaded) for standing decisions; section 7 below repeats
   the ones that matter so nothing depends on chat history.
4. State: `git -C ../<PORT REPO> worktree list`, `git status --short` in both repos,
   `ls <EMULATOR RUN LOCK>`, `uptime` (load).
Do not reread big docs (FINDINGS.md, route docs) yourself; brief lanes to grep them.

## 2. Current goals (keep in sync with HANDOFF.md)
- **<GOAL NAME> (user <DATE>):** "<THE USER'S WORDS>". Definition of done: <MEASURABLE>.
  The remaining-work list is <DOC>.
- <SECOND GOAL / STANDING TRACK, with its doc and its state>
- Continuously optimize the pipeline (section 6).

## 3. Lanes
**Types and model tier** (cheapest that does the job; A/B on a fixed set before switching
a class; record trials in docs/PIPELINE_PERF.md):

| Lane | Model tier |
|---|---|
| run a gate and report, cleanup, conflict-free merge, log triage, waiting on a long job | small |
| docs/index upkeep, exporters, reconciliation, integrating matches + running the gate, reviews of another agent's branch | mid |
| fidelity decisions, oracle design, new reverse engineering, capture/route design | strong |
| byte matching (near-misses) | strongest; integrate + gate on mid |
| performance research, design and the important optimization decisions | <AS THE USER DECIDED>; policy questions go to the user |
| <PROJECT-SPECIFIC LANE> | <TIER, with the trial that justified it> |

**Brief template** (every brief is the lane's only context; keep it < ~1.5k words):
goal in one line + the user's instruction quoted; state with exact commits/paths;
"read first" as a SHORT list (INDEX.md, the 1-3 docs that matter, by section); scope in
order; where to work (worktree/branch); checks before each commit; the hard-rules block
(section 5, copy it); report format; "hand back at a clean boundary before ~250k context;
check your context after every kept unit of work and stop at ~180k". Tell the lane what
other lanes are running and which files to avoid. Ready-to-fill briefs: the library's
`templates/briefs/`.

**Worktrees (port):** `git -C ../<PORT REPO> worktree add -b <lane> ../<PORT>-<lane> main`
then `python3 tools/agents/worktree_link.py` inside it (links <THE IGNORED INPUT FOLDERS> to
main's). A lane that re-exports must first replace the affected symlinks with real files,
so nothing writes through to main. Decomp lanes mostly work on decomp main with
`git commit -- <paths>` (never `git add -A`).

**Concurrency:** about <N> heavy jobs at once; one emulator user at a time (the lock);
one test sweep at a time (`tools/agents/shared_lock.py`); one container compile wave at a time;
lower when the user says the CPU is busy. Port build: `<FAST BUILD COMMAND>`.

## 3b. Matching loop (decomp)
Strongest-tier wave (scratch only, brief `<PATH>`, list `<PATH>`, hands back near 250k
context) -> mid-tier integration lane (re-measure, integrate, reconcile, provenance
audit, full gate, commit; adds new levers to the matching guide) -> next wave from the
functions not reached. Rank candidates from a FRESH build. Matching waves run when no
porting work is waiting.

## 4. Merge and verify (port branch)
```
git -C ../<PORT REPO> merge --no-ff <lane>      # message ends with the attribution line
# run the export commands the lane listed, in its order (assets are ignored, regenerated in main)
<BUILD>                                         # zero warnings
<QUICK CONTROL TEST>                            # expected: <NUMBER>
python3 tools/testing/test_sweep.py                     # exits 1 only on NEW failures vs the baseline
<FIXED REGRESSION TARGETS>
<REPLAY CHECKS FOR THE BEATS THE LANE BOUND>    # plus <ONE REGRESSION BEAT>
# move the lane's build/<lane>/ scratch to main's build/ FIRST, check it, then:
git worktree remove --force <ABSOLUTE PATH> && git branch -d <lane>
```
- Table-doc conflicts (each lane edits its own rows):
  `python3 tools/agents/resolve_table_conflict.py docs/<DOC>.md`.
- State-only checks may skip drawing (`<NO-RENDER SWITCH>`); after a change to render or
  frame code also run `<EQUALITY TEST>` and one chain with drawing on.
- Decomp gate when src/ changed (comment-only changes included): `<BUILD>` then `<GATE>`.
- Long sweeps / the full level smoke only at milestones. After every batch of src/
  merges run the continuous chain from the title in the background (`<COMMAND>`, ~<N> min).
- Main-asset re-exports while lanes run: export to `build/<task>/...`, then `mv` over the
  asset (atomic). Then `<ASSET FRESHNESS CHECK>`.
- After merging, update HANDOFF.md "Latest" (short, replaced) and the area doc.

**Reference counts for lane gates** (port main <HASH>, <DATE>):
`<CHECK COMMAND>` -> `<EXPECTED LINE>`; ...
(Keep these exact, so a lane can tell "at reference" from "regressed".)

## 5. Hard rules block (paste into every brief)
- Never commit, print in full, or paste disc-derived material (ISO, ELF, disassembly,
  extracted assets, RAM dumps, captures, original code/data); no disassembly in
  comments/docs; `python3 tools/agents/check_no_disassembly.py --staged` before every commit;
  commit with `git commit -- <paths>`; messages end with `<ATTRIBUTION LINE>`; never push
  (pushes need the user).
- The original runs only through `<EMULATOR DRIVER>` under `<EMULATOR RUN LOCK>` (the
  same path for every tool that starts the fork: `PCSX2_AGENT_LOCK`, also in the MCP
  server's registration); never while someone else holds it (the user may be recording);
  never stop an emulator you did not start; shut yours down. The emulator writes
  recordings under the keep root (`[emulator] keep_root`), which no tool deletes: never
  `rm` under its scratch or keep folders by hand (the fork's `sessions clean`), take an
  instance's write root from the client, and read a *busy* or *gone* emulator as a host
  condition, never as the game's answer. Recordings are boot-rooted (one chain from
  power-on with the fork's own recording, regenerated after every emulator update);
  every take records its timing model and is replayed under it. Firewall: an agent that
  reads the emulator fork's source never writes port code or decomp src/ (its `agent/`
  folder, docs and client, is MIT and may be read).
- Never delete recordings: <RECORDING FOLDERS, BOTH REPOS>. Deletions: absolute literal
  paths only, never wildcards or unguarded variables (use `tools/agents/safe_remove.py`).
  Scratch in build/<task>/.
- Leave untracked user files alone (<LIST, BOTH REPOS>).
- Console SDK manuals are a permitted source of hardware and library facts (cite manual
  and section); never <FORBIDDEN DEPENDENCIES>; project isolated from the
  user's other repos; public guides are leads only (cite, paraphrase).
- No background wait loops left running (a `pgrep -f` loop matches its own command line
  and never ends); no windows unless the user asked.
- A lesson that would help a *different* game (a compiler, tool or emulator behaviour, a
  PS2 rule, a pipeline bug and how it hid, a process pitfall): one line in
  `docs/LIBRARY_INBOX.md` (what, where the evidence is). Do not read the library for it.

## 6. Pipeline optimization (standing duty)
At each checkpoint ask: what is slowest, most CPU/RAM-hungry, most token-hungry or most
failure-prone? Act. Measured costs and the ranked plan live in docs/PIPELINE_PERF.md —
update it when you measure or change something. Rules of thumb:
- Tokens: short briefs; lanes read INDEX.md, not big docs; quiet tool output (summaries,
  not logs; `tools/testing/quiet.py`); hand back near 250k; avoid idle gaps longer than the
  prompt-cache lifetime in a lane.
- CPU/RAM: cap -j and worker counts (oracles gain nothing past ~2-4 workers); one
  emulator; one sweep.
- Emulator-fork improvements go to a separate fork lane under the firewall, in the
  fork's own repository and under its rules (no game names, addresses or personal paths
  there: game knowledge stays in this project's profile file).
- Accept a speedup only with an equality proof of its output.

## 7. Standing user decisions (also in the user's memory; keep both)
<One bullet per decision: the rule, the user's words, the date. Start from the day-one
questions in the library's knowledge/agents/memory_lessons.md, section 6.>
- Fidelity: <e.g. the original code is the oracle; nothing counts as original without an
  original-instruction oracle or an original capture ("a label is not evidence")>.
- Port profiles: <Original default and measured; Enhanced as switches>; open decisions
  are listed in the port's docs/LAUNCHER_OPTIONS.md "Decisions for the user to review".
- Authority: <what the orchestrator decides alone; what needs the user (pushes, policy)>.
- Recordings: <keep them all; exceptions; continuous runs or per-beat>.
- Tests: <headless, short by default; long runs only at milestones>.
- Pause on request: when the user says the CPU is busy, finish running lanes at a clean
  boundary and launch nothing new until they say resume.
- <Dependency / license decisions; emulator rules; media format decisions; ...>

- PS2 recomp library: brief every lane on the inbox rule (it is in the hard-rules block). At
  checkpoints, or when the user gives commit hashes, run the library's sync
  (`<PATH TO LIBRARY>/UPDATING.md`, skill `ps2-library-sync`), transfer what generalizes,
  mark the commits, then clear the absorbed lines of `docs/LIBRARY_INBOX.md`. When a lane
  needs library knowledge, give it the *path* of the one doc, never the contents.
  Keep the library's `knowledge/lessons/second_project_log.md` current as lanes report:
  which library rule held or broke here, and which library tool ran first time.

## 8. Pitfalls already paid for
<Project-specific pitfalls go here as they are paid for: symptom, cause, rule, date.
The general list from the previous project is the library's
knowledge/agents/pitfalls.md — grep it by symptom before adding a duplicate, and write
back any new pitfall that would help a different game.>
- <DATE>: <symptom> -> <cause> -> <rule>.
