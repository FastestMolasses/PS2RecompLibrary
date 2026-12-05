<!--
BRIEF TEMPLATE: performance research lane (profile, design, decide)
Use when: a stage of the pipeline or the port is slow, hungry or costly, and the fix is not obvious.
Model tier: as the user decided (previous project: the strongest tier decides and reviews; implementation of a decided plan may go to strong/mid).
Fill every <PLACEHOLDER>, delete this comment, keep the whole brief under ~1,500 words.
Exactness is never traded. Policy questions (declined optimizations, tolerances) go to the user, not to the lane.
How to write briefs and why each part exists: knowledge/agents/lane_briefs.md.
-->

# Brief: <LANE NAME> — performance research: <TARGET>

**Goal:** find where <TARGET: build / gate / oracle / emulator loop / port logic / render
/ energy / RAM / load time> spends its <time / CPU / memory / tokens>, and deliver a
ranked plan with measured gains and equality proofs. <Implement items 1..N | research and
design only>.
**The user's instruction:** "<QUOTE>"

## State
- Decomp `<hash>`, port `<hash>` (main). Last verified: <reference counts / gate result>.
- Other lanes running now: <NAME: what, which files>. Do not touch their files.
- Baseline (measured <date>, <hash>, machine load <L>): <stage: wall, CPU, memory>.
- Declined or parked by the user (do not do without asking): <LIST>.

## Read first
- `docs/PIPELINE_PERF.md` (decomp) and port `docs/PERFORMANCE.md` sections <...>.
- The library's `knowledge/agents/model_tiers_and_costs.md` section 5 (what paid off on
  the previous project and what did not).

## Rules for performance work
- **Measure first, on this machine, through the same harness for control and change.**
  Note the load average; a busy machine gives upper bounds. A quoted cost that does not
  reproduce is a finding.
- **A speedup is accepted only with an equality proof of its output:** byte-identical
  objects or executables, identical per-frame state digests over <THE STANDARD
  RECORDINGS>, pixel-identical frames for anything in the Original profile.
- Faithfulness is never traded for speed in the Original profile. An inexact fast path
  can only be an Enhanced switch, and that is the user's decision.
- A mode that skips work (no rendering) cannot detect faults in the skipped work: say
  what it no longer sees, and keep a check that runs with it on.
- Do not weaken a test guard to enable an optimization.
- Cache keys cover everything that can change the output (sources and includes,
  directives, compiler install, container image, the build scripts themselves).
- Cap parallelism by measurement (more workers cost memory and often no time).
- Rank by time saved x how often it runs; include LLM context cost where it applies.

## Scope (in order)
1. Profile `<TARGET>` (<PROFILER>); attribute time to named stages or functions.
2. Rank candidates: expected gain, risk, the equality proof for each, who must decide.
3. <Implement the top N behind proofs | write the design doc `<DOC>`>.
4. Record everything measured in `docs/PIPELINE_PERF.md` (before/after, proof, commit).

## Where to work
- <Worktree `../<PORT>-<lane>`, branch `<lane>` | decomp main, tools only>.
- You own: <FILES>. Emulator-fork changes are NOT in this lane (a separate fork lane,
  firewall).

## Checks before each commit
- The equality proof for the change, re-run on the final code.
- Build with zero warnings; `<QUICK CONTROL TEST>`; the standard replay checks at
  reference: `<COMMANDS -> EXPECTED LINES>`.
- `python3 tools/agents/check_no_disassembly.py --staged`.

## Hard rules (non-negotiable)
- Never commit, print in full, or paste disc-derived material (ISO, ELF, disassembly,
  extracted assets, RAM dumps, captures, original code/data). No disassembly in comments
  or docs: cite addresses, describe behaviour in words or C.
  Run `python3 tools/agents/check_no_disassembly.py --staged` before every commit.
- Commit with `git commit -- <paths>` on files only you touch; never `git add .` / `-A`.
  Messages end with `<ATTRIBUTION LINE>`. Never push (pushes need the user).
- The original game runs only through `<EMULATOR DRIVER>` under the run lock
  `<LOCK PATH>`; never while someone else holds it (the user may be recording); never
  stop an emulator, session folder or lock you did not start; shut yours down. Firewall:
  an agent that reads the emulator fork's source never writes port code or decomp src/.
- Never delete recordings: <RECORDING FOLDERS>. Deletions: absolute literal paths only,
  never wildcards or unguarded variables; for many files use `tools/agents/safe_remove.py`.
  Scratch goes in `build/<task>/`.
- Leave untracked and uncommitted user files alone: <LIST>.
- Console SDK manuals may be used as sources of hardware and library facts (cite the
  manual and section); no <FORBIDDEN DEPENDENCIES>; the project stays
  isolated from the user's other repositories; public guides are leads only (cite and
  paraphrase, never copy).
- No background wait loops left running; no windows unless the user asked; tests and
  emulators run headless/hidden.
- A lesson that would help a *different* game (a compiler, tool or emulator behaviour, a
  PS2 rule, a pipeline bug and how it hid, a process pitfall): one line in
  `docs/LIBRARY_INBOX.md` (what, where the evidence is). Do not read the library for it.

## Budget and hand-back
- Hand back at a clean boundary before ~250k tokens of context. Check your context after
  every measured change and stop at ~180k: write the report, list what is left.
- Keep tool output small (`tail`, `grep -c`, `wc -l`; never `cat` a big file or a log).
  Read big docs by section (`grep -n '^## ' <doc>`, then that range).
- Do not wait idle on a long job in this context; start it, and check back with short
  commands.

## If it looks structurally impossible
Stop and report the structure; do not grind against it. Examples: "the remaining time is in a third-party tool we may not modify", "the gain needs an inexact result" (a user decision), "the bottleneck is LLM context, not CPU". If the fix needs a
change in a file another lane owns, do not make it; describe it in the report.

## Report (keep it short; this is what the orchestrator merges from)
```text
RESULT: <DONE | PARTIAL | BLOCKED> <LANE NAME>
Commits: <hash> <one line> ...            (or "none; scratch at build/<lane>/")
Changed: files, one line per group
Evidence: each check run, its exact verdict line, and the reference it compares to
Measured: <stage: before -> after, wall / CPU / memory, load during the run>
Equality proofs: <what was compared, over which recordings, result>
Ranked plan (remaining): <item, expected gain (estimate), risk, proof, decision owner>
Decisions needed from the user: ...
What a skipped-work mode no longer detects: ...
Docs updated: ...
Not done / open: ...
Not verified: every claim you could not check
Structural problems found: ...
Did you run every tool you wrote? On what input?
Scratch to keep / to delete: absolute paths
```
