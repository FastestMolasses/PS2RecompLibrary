# Orchestration: running a decomp + port with agent lanes

Use this when you take over coordination of a PS2 matching decomp and its native port,
when the user says "resume" / "continue" / "what is running", or when you are about to
launch, merge or stop a subagent. It is the generalized orchestrator playbook; the
per-project copy lives in the project skill
([templates/skills/orchestrator/SKILL.md](../../templates/skills/orchestrator/SKILL.md)).

All rules here are **project convention** unless a line says otherwise; the evidence is
the Extermination orchestrator skill, its `docs/PIPELINE_PERF.md` and the project memory.
Briefs are in [lane_briefs.md](lane_briefs.md), costs in
[model_tiers_and_costs.md](model_tiers_and_costs.md), the paid-for mistakes in
[pitfalls.md](pitfalls.md).

## 1. The role

- You coordinate; **lanes** (subagents, each with one goal, one branch or scratch folder
  and one report) do the work.
- Your context is the most expensive in the project. Measured (14 days of transcripts):
  the orchestrator's median context was 444k tokens per turn, a lane's 224k, and every
  turn re-reads its whole context. So: keep your own tool output small, delegate reading
  to lanes, keep only conclusions.
- Everything learned goes into files in the same session (skill, CLAUDE.md, HANDOFF,
  INDEX, the area doc). Nothing may live only in chat history; see
  [docs_system.md](docs_system.md).
- You have a **standing duty to optimize the pipeline** (section 11): nobody will ask.

## 2. Session start (in this order, cheap first)

1. Both `CLAUDE.md` files (decomp repo and port repo).
2. `docs/HANDOFF.md` (short entry point), `docs/INDEX.md` (which doc answers what),
   `docs/PIPELINE_PERF.md` (measured costs and the optimization plan).
3. The memory index / the skill's "standing user decisions" section. The skill repeats
   the decisions that matter so nothing depends on chat history.
4. State, with four cheap commands: the port's `git worktree list`, `git status --short`
   in both repos, whether the emulator run lock exists, and `uptime` (machine load).

Do not reread the big docs yourself (findings, route docs, progress log). Brief lanes to
grep them.

## 3. Lanes

A lane has: a short upper-case name (`PORT-FINISH`, `MATCH-4`, `GUIDED-71`) used for its
branch, worktree, scratch folder, commit messages and its results section in the docs;
one goal; a file scope that no other running lane touches; a gate it runs before each
commit; a report format.

| Lane type | What it does | Where it works | Brief template |
|---|---|---|---|
| Matching wave | byte-match a list of near-miss functions, scratch only | decomp `build/<wave>/` | [matching_wave.md](../../templates/briefs/matching_wave.md) |
| Match integration | re-measure, integrate, reconcile registries, run the gate, commit | decomp main | [match_integration.md](../../templates/briefs/match_integration.md) |
| Port translation | translate original functions, prove them with oracles, wire them | port worktree | [port_translation_lane.md](../../templates/briefs/port_translation_lane.md) |
| Capture | record the original (routes, pixels, sound, per-tick tables) | decomp `build/<task>/`, holds the emulator lock | [capture_lane.md](../../templates/briefs/capture_lane.md) |
| Claim audit | verify or refute the port's own DECODED/VERIFIED comments | disjoint port files | [audit_claims_lane.md](../../templates/briefs/audit_claims_lane.md) |
| Docs upkeep | index refresh, registry reconciliation, hygiene | docs only | [docs_upkeep_lane.md](../../templates/briefs/docs_upkeep_lane.md) |
| Guided play | scripted play of the original as one continuous chain | decomp `build/guided_play/`, holds the emulator lock | [guided_play_lane.md](../../templates/briefs/guided_play_lane.md) |
| Performance research | profile, design, decide; implementation may go to a cheaper lane | port worktree | [perf_research_lane.md](../../templates/briefs/perf_research_lane.md) |
| Emulator-fork lane | add a debugging feature to the emulator fork | the fork repo only (firewall, [legal_and_safety_rules.md](legal_and_safety_rules.md)) | write per task |
| Gate runner | run a long check and report one line | read-only | inline, smallest model |

Pick the model tier per lane type from [model_tiers_and_costs.md](model_tiers_and_costs.md).

**Tell every lane what else is running and which files to avoid.** A lane only knows its
brief.

### The matching loop (decomp)

Strongest-model **wave** (scratch only, a fixed brief, a list of functions, hands back
near the context budget) → mid-tier **integration lane** (re-measures everything,
integrates, reconciles registries, provenance audit, full gate, commit, adds new levers to
the matching guide) → next wave from the functions the wave did not reach. Rank
candidates from a **fresh build**; scores from stale objects mislead. Matching waves run
only when no porting work is waiting (yield falls as the easy residuals are used up).
Detail: [../decomp/matching_waves.md](../decomp/matching_waves.md).

### The per-level pattern (port)

Proven order for each new area/level: capture + census of the original (emulator lane) →
the area's overlay code into C (decomp lane) → standalone translations and asset exports
as **new files**, oracle-tested but unbound (port lanes, can run ahead of the main line) →
binding into the live game with a smoke against the captures (one lane at a time on the
live files). The first three steps parallelize; binding does not.

### Side tracks beside a main chain

When a long chain owns the port's live files, side lanes may write only **new** port
files, decomp tool/overlay sources they own, and ignored `build/` outputs. Never the
port's live sources, the Makefile, or docs the chain maintains. Merge side branches after
the chain finishes. (Extermination example: the next level was prepared this way while
the first-level chain ran; binding waited.)

## 4. Concurrency limits

| Resource | Limit | Evidence / why |
|---|---|---|
| Heavy lanes at once | about 3 on a 10-core laptop | two lanes' test sweeps plus replay chains pushed load to ~50; tests timed out and lanes handed back incomplete sweeps |
| Emulator | one owner at a time, under the run lock | several agents once ran instances side by side and one killed another's; the user may also be recording |
| Test sweep | one at a time across all worktrees | the sweep takes a lock in the shared git directory (`git rev-parse --git-common-dir`) so every worktree sees it ([tools/agents/shared_lock.py](../../tools/agents/shared_lock.py)) |
| Container compile waves | one container workflow at a time, all compiles of a wave batched into one invocation | the container daemon wedged under rapid sequential runs; one wedge sat 7.5 h in an unwatched background task |
| Build parallelism | cap `-j` (8 here); oracle workers 2 to 4 | oracle tests gain nothing past ~2-4 workers and each worker costs 0.5-1 GB |
| Exports that read the decomp's relinked ELF | not during a decomp gate | the exporter fails while the file is being relinked |

- Stagger lane gates; do not let three lanes reach their sweep at once.
- Lower everything when the user says the machine is busy (section 9).
- Exception to "one emulator": one lane may hold the run lock for a whole session and
  run several emulator instances itself on separate ports (a lane scheduler). It must
  release the lock for a few seconds at intervals so waiting runs get a turn.
- Never passive-wait on a background container or emulator task: poll actively, kill your
  own task if it makes no progress in minutes.

## 5. Worktrees

- Port lanes each get a worktree and branch cut from main:
  `git -C <port> worktree add -b <lane> ../port-<lane> main`.
- Then link the ignored, locally generated inputs (assets, data, recordings) from the
  main checkout: [tools/agents/worktree_link.py](../../tools/agents/worktree_link.py).
  Assets are linked **per file** inside real directories, so an exporter run in the
  worktree refuses to write through a symlink instead of changing main's files.
- A lane that re-exports assets first replaces the affected symlinks with real copies.
  Nothing a lane does may write through to main.
- Do not re-export under a running smoke: freeze the running lane's links first.
- Decomp lanes mostly work on decomp main with disjoint files and pathspec commits
  ([parallel_git.md](parallel_git.md)); scratch goes in `build/<lane>/`.
- Removing a worktree with `--force` deletes its untracked scratch. Move the scratch to
  main's `build/` first, as a separate command, and check the move (section 6).

## 6. Merge and verify (port branch)

The sequence, generalized. Fill in the project's commands in the skill.

1. `git merge --no-ff <lane>` in the main checkout (message ends with the attribution
   line). Table-doc conflicts where each lane edits its own rows:
   [tools/agents/resolve_table_conflict.py](../../tools/agents/resolve_table_conflict.py).
2. Run **only the export commands the lane listed, in its order** (assets are ignored and
   regenerated in main). Exporters form chains; re-running one step alone can undo a later
   one. Export into `build/<task>/...` and `mv` over the installed asset (an atomic
   rename, so other lanes' links never see a half-written file). Then run the asset
   freshness check.
3. Build with zero warnings.
4. The quick control test (seconds).
5. The test sweep in quick mode: it exits non-zero only on failures **not** listed in the
   baseline file, so known failures do not mask new ones.
6. The few fixed regression targets, plus the beats/takes the lane bound and one
   unrelated regression beat.
7. State-only replay checks may skip drawing for speed. After any change to render or
   frame code also run the equality test (per-frame state digests identical with and
   without the skip), and run each chain once with drawing on: a no-render run cannot see
   picture-path faults.
8. Move the lane's scratch out, then `git worktree remove --force` and delete the branch.
9. Update HANDOFF "Latest" (short, replaced) and the area doc.

Decomp gate when `src/` changed: incremental build, then the full gate
([../decomp/metrics_and_gates.md](../decomp/metrics_and_gates.md)). Every `src/` change
needs it, comment-only changes included.

**Milestone checks.** Long sweeps and the full level smoke run only at milestones (the
user's standing decision, [memory_lessons.md](memory_lessons.md)). One long check is not
optional: **after every batch of source merges, run the continuous chain from the title
screen** in the background. Per-take chains that start from save cards cannot see state
carried from New Game. Cost: a regression of that kind went unnoticed for a day.

Keep **reference counts for lane gates** in the skill (for each standard check, the exact
expected line and the commit it was measured at), so a lane can tell "at reference" from
"regressed" without asking.

## 7. Context budget, hand-back, resume, stop

- Every brief says: hand back at a clean boundary before ~250k tokens of context, with a
  2-3k-token digest; continue in a fresh lane. Estimated saving against running on to
  600k+: about 40% per unit of work.
- Lanes overrun the budget (briefed 200k, reached 345-440k). Brief them to **check their
  context after every kept unit of work or every ~10 probes and stop at ~180k**.
- Lanes die on API or usage limits mid-task. **Resume the same lane** (send it a message)
  so its uncommitted work and its context survive; check its worktree's `git status`
  first. Do not start a fresh lane on top of a dirty worktree.
- In fan-out waves a dead slot's items are silently missing from the results. Diff the
  input list against the returned list and requeue the gap; never record them as
  attempted ([lane_briefs.md](lane_briefs.md), section 7).
- A lane that left background work behind keeps re-sending its final report. Once its
  work is merged, stop it by task id instead of answering each repeat.
- No background wait loops left running. A `pgrep -f "<cmd>"` loop matches its own
  command line and never ends; wait on a PID.
- When the user asks to be told when a long lane finishes (an experiment they are
  waiting on), send them a notification at its hand-back; do not wait to be asked.

## 8. Authority: what the orchestrator decides and what needs the user

Extermination's user gave the orchestrator "total control" of the repos and later "you
drive everything, you don't need to ask me". Ask the new project's user for the same
statement explicitly; until then, ask.

| The orchestrator decides (and reports) | Needs the user |
|---|---|
| which lanes run, their order, model tier, worktrees | `git push` and anything outward-facing (posting, publishing, uploading) |
| merging reviewed lane work, removing merged worktrees/branches | policy: what "faithful" means, profile rules, fidelity floors/tolerances |
| scratch cleanup, stale locks that no process holds | any relaxation of a hard rule; anything touching disc-derived material in git |
| next work package, tooling improvements, extending the emulator fork (if granted) | deleting recordings or user files; emptying user save slots |
| re-baselining a test with a recorded reason | enhancements to the Original profile's behaviour; platform-specific optimizations the user declined earlier |
| choosing between equivalent exact implementations | large downloads, installs, signing identities, permission settings |

- A choice the orchestrator makes under a broad instruction ("fix everything") that is
  **not original behaviour** is recorded as such in the decisions registry, open to the
  user's veto, and raised again at the next natural pause.
- Decisions go to the registry doc ("Decisions for the user to review"), not into chat.
- The orchestrator never edits the user's permission or security settings.

## 9. Pause on request

When the user says the machine is busy or asks for a pause: let running lanes finish at
a clean boundary, merge and verify cheaply, report, and launch **nothing** (no lanes,
chains or emulators) until the user says resume. Record the pause and the resume point
in HANDOFF so a new session does not relaunch work.

## 10. Launching long work: coverage, permissions, stalls

- **Subagents follow the latest user message.** A workflow's agents are shown the user
  message that was latest when the workflow was launched and treat the lead's contract
  text as having no authority. Launch a workflow only in a turn whose latest user
  message covers all of its work; if a chain step refuses as "not requested", ask the
  user for one covering message (offer a paste-ready text listing every running track)
  and relaunch from the refused step. Keep memory index lines current: agents read them
  as user intent.
- **Unattended stalls are permission prompts.** A "3.6 hour" wave was a permission
  popup with the user away. Pre-approve the command shapes a long run needs (container,
  git, the build tools) before the user leaves.
- **Safety classifiers stop destructive steps.** An agent-run "retire the old emulator"
  step was blocked; such steps are done by the lead after the user confirms, by moving
  to the Trash, never `rm`.
- A user rejection of one tool call can abort a whole workflow chain. Keep risky
  commands (deletions, wildcards) out of lane prompts entirely
  ([legal_and_safety_rules.md](legal_and_safety_rules.md), section 7).

## 11. Pipeline optimization (standing duty)

At each checkpoint ask: what is slowest, most CPU/RAM-hungry, most token-hungry, or most
failure-prone? Then act: a profiling lane, a tool speedup, a quieter tool, a forked or
extended open-source tool. Record what you measured in `docs/PIPELINE_PERF.md`
([template](../../templates/project/docs/PIPELINE_PERF.md)).

Rules of thumb already paid for (numbers in
[model_tiers_and_costs.md](model_tiers_and_costs.md)):

- Tokens: short briefs; lanes read the index, not big docs; tools print a verdict and a
  log path; hand back near 250k; no idle gap longer than the prompt-cache lifetime on a
  large context.
- CPU/RAM: cap `-j` and worker counts; one emulator; one sweep.
- Emulator-fork improvements (batched step per tick, run-to-predicate) go to a separate
  fork lane under the firewall.
- Validate every speedup by output equality (byte-identical objects, identical per-frame
  digests), never by "tests still pass".

## 12. Working beside another agent system

When the user runs a second coding agent (a different vendor's) on a branch:

- Its claims are leads, not evidence. Review its branch on a mid-tier lane before merge
  (a written verdict: merge / merge with fixes / reject) and check its **sources** (what
  each table or rule rests on: a manual and section, a capture, a measurement). Do not
  invent a source ban while reviewing: one reviewer's inferred rule against console SDK
  manuals removed working code and was withdrawn by the owner six weeks later
  ([legal_and_safety_rules.md](legal_and_safety_rules.md) section 4).
- Read its worktree; do not modify or delete it unless the user asks.
- Put the hard rules into its prompts too.
- Tell it which areas the running lanes own.

## 13. Scripted chains

A chain is a scripted sequence of steps, each with its own implement / review / commit
agents. Useful for a dependency-ordered backlog (bind stage → collision → actors → ...).

- A per-step committer shares the working tree and index with everyone else in that
  checkout: see the commit race in [parallel_git.md](parallel_git.md).
- A "frontier loop" form worked for replay-driven porting: find the first mismatch
  against the recording → fix from the original code → review → commit; bounded (30
  iterations), with blockers written to the handoff.
- Bound every open-ended loop. "Sweep until no survivor" mutation loops never converged
  after three rounds (the last alone ~13M tokens), and found no mistranslation; close out on the
  named survivors and exact claims instead.
- A chain step can be "approved" and still unmerged (its commit agent found nothing to
  stage). Check `git log` for each step, not the chain's summary.

## Sources

- decomp `.claude/skills/orchestrator/SKILL.md` (sections 1-8)
- decomp `docs/PIPELINE_PERF.md` (sections 2, 4, 5)
- decomp `docs/PS2_DECOMP_PLAYBOOK.md` (section 7), `docs/HANDOFF.md`
- decomp and port `CLAUDE.md`
- project memory: orchestrator-authority, orchestrator-optimize-pipeline,
  subagents-follow-latest-user-message, level2-side-track, side-lanes,
  mutation-sweeps-bounded, pause-2026-11-04, pause-2026-11-19, permuter-campaign-ready,
  producer-vein-mined-out, pcsx2-fork-debug-tool, codex-aim-fire-branch, sony-manuals-allowed (it replaced no-leaked-docs),
  stop-only-own-emulator, first-boss-goal, first-level-census
