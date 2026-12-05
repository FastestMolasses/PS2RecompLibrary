<!--
BRIEF TEMPLATE: port translation lane (translate original functions, prove them, wire them)
Use when: an area, subsystem or finish-line row needs original behaviour in the port.
Model tier: strong (fidelity decisions and new reverse engineering); mid for mechanical follow-ups of a decided plan.
Fill every <PLACEHOLDER>, delete this comment, keep the whole brief under ~1,500 words.
One lane = one worktree = one disjoint set of files.
How to write briefs and why each part exists: knowledge/agents/lane_briefs.md.
-->

# Brief: <LANE NAME> — port translation

**Goal:** <ONE LINE: e.g. make <AREA / SUBSYSTEM / rows C03, L07> behave exactly like the
original, proven against <RECORDING / ORACLE>>.
**The user's instruction:** "<QUOTE>"

## State
- Decomp `<hash>`, port `<hash>` (main). Last verified: <reference counts / gate result>.
- Other lanes running now: <NAME: what, which files>. Do not touch their files.
- Where it stands: <chain / beat / test> reaches <row N of M> and stops at <symptom>.
- Already ruled out (with evidence): <...>.

## Read first
- `docs/INDEX.md` (decomp), then port `docs/<AREA>_PORT.md` and <1-2 SUBSYSTEM DOCS>, by
  section.
- **Read the original code before you probe:** decomp `src/<func>.c` for <FUNCTIONS>.
  Byte-matched C is ground truth; near-miss C is authoritative for logic only; an
  undecompiled stub cannot support a "decoded" claim.

## Fidelity rules for this lane
- Nothing is invented: no behaviour, constant, UI or content. If the code does not settle
  a question, leave it and list it. A wrong fix is worse than an honest unknown.
- Missing original workers fault (fail-stop); never a silent success or a stand-in.
- Each translated routine names the original address it stands in for and says what the
  code does, in words or C. No instruction text.
- Behaviour counts as original only when an original-instruction oracle or an original
  capture exercises it. Write the oracle test with the translation: it records every byte
  the original writes and fails if one is outside the compared set.
- A drift that looks like wrong data is usually a missing input. Before suspecting an
  exporter or a clip, tabulate every word the original reads at the divergence
  (`<PER-TICK PROBE TOOL>`: a hidden replay of the kept recording with a table).
- Hook port-side requests to the original's action (the worker call), never to a state
  test that can stay true.
- Enhancements and fixes of original bugs are not part of this lane; record candidates in
  `docs/LAUNCHER_OPTIONS.md`.

## Scope (in order)
1. <first: the fail-stop / divergence on the main path>
2. <then: the remaining owners / rows>
3. <stop rule: e.g. stop when the chain is on the row to <POINT>, or at the budget>

## Where to work
- Worktree `../<PORT>-<lane>`, branch `<lane>` (from port main `<hash>`); run
  `python3 tools/agents/worktree_link.py` in it first.
- You own: <FILES / PREFIXES>. Do not touch: <FILES OTHER LANES OWN, shared Makefile
  sections, docs a chain maintains>.
- If you must re-export an asset: replace its symlink with a real copy first, export in
  the worktree, and list the export command (and its order) in the report. Never write
  through a link into main.
- Decomp-side corrections (a near-miss body that is wrong): commit them on decomp
  `<branch or main>` with the gate, and say so.

## Checks before each commit
- `<FAST BUILD>`: zero warnings.
- The module's quick reference test(s): `<make targets>`.
- `<QUICK CONTROL TEST>`: expected `<NUMBER>`.
- The beats/chains you bound: `<COMMANDS>`; reference lines: `<EXPECTED>`. One unrelated
  regression beat: `<COMMAND>`.
- After render or frame-code changes: `<NO-RENDER EQUALITY TEST>` and one chain with
  drawing on.
- No long smoke and no full sweep unless this brief says so (milestones only). The sweep
  takes the shared lock; do not start it while another lane's sweep runs.
- `python3 tools/agents/check_no_disassembly.py --staged`.

## Docs (same session)
- The area doc: your results section, the exports to run at merge, open items.
- `docs/FIDELITY_FEATURES.md` when a player-facing behaviour became provably original
  (evidence + status; never overclaim); `docs/FINISH_LINE.md`: only your own rows.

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
  every committed step and stop at ~180k: write the report, list what is left.
- Keep tool output small (`tail`, `grep -c`, `wc -l`; never `cat` a big file or a log).
  Read big docs by section (`grep -n '^## ' <doc>`, then that range).
- Do not wait idle on a long job in this context; start it, and check back with short
  commands.

## If it looks structurally impossible
Stop and report the structure; do not grind against it. Examples: "the original reads state another unported module writes", "the recording itself is ambiguous here (a comparison-aid artefact)", "this needs an original capture nobody has". If the fix needs a
change in a file another lane owns, do not make it; describe it in the report.

## Report (keep it short; this is what the orchestrator merges from)
```text
RESULT: <DONE | PARTIAL | BLOCKED> <LANE NAME>
Commits: <hash> <one line> ...            (or "none; scratch at build/<lane>/")
Changed: files, one line per group
Evidence: each check run, its exact verdict line, and the reference it compares to
Reference lines on your branch: <check -> line>
Exports to run at merge, in order: ...
Captures still needed on the original: ...
Decomp corrections made: ...
Docs updated: ...
Not done / open: ...
Not verified: every claim you could not check
Structural problems found: ...
Did you run every tool you wrote? On what input?
Scratch to keep / to delete: absolute paths
```
