<!--
BRIEF TEMPLATE: guided play lane (scripted play of the original as one continuous chain)
Use when: the agent's own run of the game is being recorded, stretch by stretch.
Model tier: strong for scouting and new beats; mid for recording a stretch that is already scouted and registered (measured ~110k tokens vs 270k+).
Fill every <PLACEHOLDER>, delete this comment, keep the whole brief under ~1,500 words.
Get the user's run rules first (independence from their takes, completion goals, story scenes, where it ends, what is kept).
A new project keeps the run as a boot-rooted recording (one chain from power-on, the fork's own recorder: knowledge/emulator/ai_guided_play.md, top); `<TAKE COMMAND>` and `<VERIFY>` stand for the project's recorder, and a state-rooted chain (the first project's) is named as such in "State".
How to write briefs and why each part exists: knowledge/agents/lane_briefs.md.
-->

# Brief: <LANE NAME> — guided run, stretch <FROM> to <TO>

**Goal:** extend the kept chain from take `<gNN>` through <WHERE>, every new take
verified exact, with its timeline entries.
**The user's instruction:** "<QUOTE>"
**The run's rules (user):** <100% agent gameplay, nothing from the user's takes; collect
<ITEMS>; story scenes play out, never skipped; headless; ends at <POINT>; ...>

## State
- Decomp `<hash>`, port `<hash>` (main). Last verified: <reference counts / gate result>.
- Other lanes running now: <NAME: what, which files>. Do not touch their files.
- Kept chain: `<CHAIN FOLDER>` (<boot-rooted | state-rooted>) through `<gNN>` (vitals at
  its end: <health, resources, inventory>). The run lock is <free / held by ...>.
- Scouted already: <beats registered in the segments file; waits found; open blockers>.

## Read first
- `<RUN PLAN DOC>` sections <the stretch's plan, the threat policy, the last lane's notes>.
- **Read the code before you scout.** For every blocker (a jump, a lock, a use target, a
  boss phase): decomp `src/<func>.c` and the area doc. One lane spent ~20 scouts on a
  rule it had misread; the next read the function and passed on the first try.

## Scope (in order)
1. Scout the next beat from the kept take's end (`<SCOUT COMMAND>`); bake what works into
   the segment as a controller (no per-frame scripts where a condition will do).
2. Dry run straight through (`<TAKE --dry --tries 1>`): one try, no silent retries.
3. Take (`<TAKE COMMAND>`), verify exact (`<VERIFY>`), on the renderer the take used.
4. Timeline: every new beat has a one-line plain objective; a new fight has its fight
   entry; a new area its name. Check `<TIMELINE COMMAND>`.
5. Repeat to <TO>, or stop at the budget.

## Rules for scripted play
- Inputs are gated on the game's own state: the code's handshake flag for a dialogue
  press, the object's LIVE position just before a use, the exact control state a loop
  waits for. Never a remembered spot or a proxy.
- Timing-sensitive actions: search the delay with checkpoints in a scout (restore before
  EVERY candidate), then bake the found plan into the segment. A found wait holds only
  for that timeline: after a fork-back, search again. Search results are leads until a
  straight dry run confirms them.
- A saved state for searching inside a segment must be an exact save (pad hold and stop
  tick carried); a take-boundary save shifts later inputs by one frame.
- Plan consumables ahead of hard areas; when a stretch keeps failing, fork back to an
  earlier kept take rather than forcing it.
- A replay that differs in the pad row with an identical input log is outside
  interference, not the route: re-run, do not rewrite beats.
- Find actors in the live pool at run time; never by a fixed address.
- Shared controller code: edit ONE function at a time and re-run a kept take that uses
  it; a syntax check is not enough.
- Failed tries live in `_tries/` and are removed (checked remover) once the stretch's
  kept take is verified. Kept takes, their cards and their tables are never deleted.

## Hard rules (non-negotiable)
- Never commit, print in full, or paste disc-derived material (ISO, ELF, disassembly,
  extracted assets, RAM dumps, captures, original code/data). No disassembly in comments
  or docs: cite addresses, describe behaviour in words or C.
  Run `python3 tools/agents/check_no_disassembly.py --staged` before every commit.
- Commit with `git commit -- <paths>` on files only you touch; never `git add .` / `-A`.
  Messages end with `<ATTRIBUTION LINE>`. Never push (pushes need the user).
- The original game runs only through `<EMULATOR DRIVER>` under the run lock
  `<LOCK PATH>` (the same path in every tool: `PCSX2_AGENT_LOCK`); never while someone
  else holds it (the user may be recording); never stop an emulator, session folder or
  lock you did not start; shut yours down. A kept take's files live in the takes folder;
  what the emulator wrote is under the keep root (`[emulator] keep_root`; no tool deletes
  it; never `rm` there or under scratch by hand). A take records its timing model and is
  replayed under it. An emulator that is *busy* or *gone* is a host condition that ends
  the try, never the game's answer. Firewall:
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
  every kept take (or ~10 scouts) and stop at ~180k: write the report, list what is left.
- Keep tool output small (`tail`, `grep -c`, `wc -l`; never `cat` a big file or a log).
  Read big docs by section (`grep -n '^## ' <doc>`, then that range).
- Do not wait idle on a long job in this context; start it, and check back with short
  commands.
- Cap scouts per blocker (<~10>), then read the code again or report.

## If it looks structurally impossible
Stop and report the structure; do not grind against it. Examples: "the game cannot save in a chained session" (needs an emulator feature), "the monitor cannot see this threat" (trace the whole pool), "the route needs an item from an earlier area" (propose the fork-back point). If the fix needs a
change in a file another lane owns, do not make it; describe it in the report.

## Report (keep it short; this is what the orchestrator merges from)
```text
RESULT: <DONE | PARTIAL | BLOCKED> <LANE NAME>
Commits: <hash> <one line> ...            (or "none; scratch at build/<lane>/")
Changed: files, one line per group
Evidence: each check run, its exact verdict line, and the reference it compares to
Kept takes: <gNN name, ticks, verify exact yes/no, vitals at end>
Chain position: <where the run stands; the next beat>
Fork-backs made: <from which take, why>
Tries removed: <count>; kept recordings untouched: yes
New controller helpers / segments registered: ...
Blockers with what the code says: ...
Docs updated: ...
Not done / open: ...
Not verified: every claim you could not check
Structural problems found: ...
Did you run every tool you wrote? On what input?
Scratch to keep / to delete: absolute paths
```
