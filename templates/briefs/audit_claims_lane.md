<!--
BRIEF TEMPLATE: claim audit lane (verify or refute the port's DECODED / VERIFIED comments)
Use when: port code predates the decomp of the functions it cites, or an audit round is due.
Model tier: strong for the audit; run AT LEAST TWO rounds (a single CORRECTED verdict can be a regression).
Fill every <PLACEHOLDER>, delete this comment, keep the whole brief under ~1,500 words.
For a fan-out over many subsystems use tools/agents/claim_audit_wave.js; this brief is the single-lane form.
How to write briefs and why each part exists: knowledge/agents/lane_briefs.md.
-->

# Brief: <LANE NAME> — claim audit of <SUBSYSTEM>

**Goal:** for every confidence claim in your files, decide CONFIRMED / CORRECTED /
DOWNGRADED / UNRESOLVED against the decomp's recovered C, and fix the code where the
claim is wrong.
**The user's instruction:** "<QUOTE>"

## State
- Decomp `<hash>`, port `<hash>` (main). Last verified: <reference counts / gate result>.
- Other lanes running now: <NAME: what, which files>. Do not touch their files.
- Your files: <LIST> (<N> claims: `python3 tools/testing/audit_claims.py --file <name>`).
- Round: <1 | 2 (round 1's verdicts: <PATH>; re-check its CORRECTED ones first)>.

## Read first
- The claim list for each file (the tool prints location, claim word, bucket and the
  cited functions with their decomp status). Work the CHECKABLE ones first.
- Ground truth: decomp `src/<func>.c`. First line not a near-miss marker = byte-matched =
  authoritative. Near-miss = logic authoritative, scheduling not. An undecompiled stub
  cannot support a "decoded" claim. Follow callees; grep `docs/FINDINGS.md`.

## Verdicts
- **CONFIRMED:** the recovered C says exactly what the comment says. Tighten the citation
  to name the byte-matched function.
- **CORRECTED:** the recovered C says something different. Fix the CODE, then the
  comment. A wrong constant, threshold, frame count, ordering or state transition is a
  behaviour bug.
- **DOWNGRADED:** the claim cites a stub or nothing. Reword it honestly ("observed",
  "port stand-in"). Leave behaviour alone unless you have real evidence.
- **UNRESOLVED:** you could not settle it. Say why. This is a fine answer.

## Rules of the audit
- Assume no comment is true until checked. Read the definition, not the description.
- Never invent; never claim the decomp says something it does not. Quote the concrete
  constant or branch (in C terms) and name the file.
- Follow a branch to its targets before deciding what a compare means.
- Mark port-side choices as port-side choices; do not dress them as decoded.
- Keep the port's idioms; do not restructure or move functions (another pass owns layout).
- ONLY touch your files. The build must compile: `<BUILD> 2>&1 | tail -20`.
- A changed behaviour needs its quick reference test updated or added, and the area doc
  told; a CORRECTED that changes play is listed for an oracle or capture check.

## Where to work
- <Worktree `../<PORT>-<lane>`, branch `<lane>` | port main with pathspec commits on your
  files only>.

## Checks before each commit
- Build with zero warnings; the files' quick tests; `<QUICK CONTROL TEST>`.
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
  every file and stop at ~180k: write the report, list what is left.
- Keep tool output small (`tail`, `grep -c`, `wc -l`; never `cat` a big file or a log).
  Read big docs by section (`grep -n '^## ' <doc>`, then that range).
- Do not wait idle on a long job in this context; start it, and check back with short
  commands.

## If it looks structurally impossible
Stop and report the structure; do not grind against it. Examples: "half of these claims cite functions the decomp has only as stubs" (report the list; that is a decomp priority), "the claim is about data, not code". If the fix needs a
change in a file another lane owns, do not make it; describe it in the report.

## Report (keep it short; this is what the orchestrator merges from)
```text
RESULT: <DONE | PARTIAL | BLOCKED> <LANE NAME>
Commits: <hash> <one line> ...            (or "none; scratch at build/<lane>/")
Changed: files, one line per group
Evidence: each check run, its exact verdict line, and the reference it compares to
Claims: seen <N> of <N>; CONFIRMED <n>, CORRECTED <n>, DOWNGRADED <n>, UNRESOLVED <n>
Per CORRECTED: where, what the claim was, what the C says (function + constant/branch), the change
Corrections that change play and need an oracle/capture check: ...
Round-1 verdicts you reversed (round 2 only): ...
Docs updated: ...
Not done / open: ...
Not verified: every claim you could not check
Structural problems found: ...
Did you run every tool you wrote? On what input?
Scratch to keep / to delete: absolute paths
```
