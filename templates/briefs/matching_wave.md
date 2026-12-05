<!--
BRIEF TEMPLATE: matching wave (byte-match a list of near-miss functions, scratch only)
Use when: near-miss functions are queued and no porting work is waiting.
Model tier: strongest (measured: 5 of the 7 hardest vs mid 1, small 0). Never the small tier.
Fill every <PLACEHOLDER>, delete this comment, keep the whole brief under ~1,500 words.
The integration lane (match_integration.md) commits; this lane never edits tracked files.
How to write briefs and why each part exists: knowledge/agents/lane_briefs.md.
-->

# Brief: <WAVE NAME> — matching wave

**Goal:** turn as many of the assigned near-match functions as you can into C that
compiles to a byte-identical object (objdiff 100% **and** equal `.text` size), within
the budget. A non-match with a good analysis is a valid result.
**The user's instruction:** "<QUOTE>"

## State
- Decomp `<hash>`, port `<hash>` (main). Last verified: <reference counts / gate result>.
- Other lanes running now: <NAME: what, which files>. Do not touch their files.
- Your functions: `build/<wave>/list.txt` (ranked from a FRESH build on <date>).

## Read first (only what you need)
- `docs/INDEX.md`.
- `<MATCHING GUIDE>`: grep it for the residual you see (idioms are numbered); read the
  most recent "levers that worked" section.
- For each function: `src/<func>.c` (the current near-miss; its header gives the best %,
  the compiler and what was tried). Treat every recorded "compiler wall" as a
  hypothesis: most past walls were our own bugs (a wrong callee prototype or arity, a
  wrong body, an address literal that should be an extern, declaration order).
- Before calling anything impossible, grep the byte-matched sources for the pattern.
- Matched exemplars with a similar shape: <2-3 FILES>.

## Scope (in order)
1. Work the list top to bottom. Per function: read the target and the current C, diff,
   form ONE hypothesis about the divergence, respell, re-measure.
2. Try the per-file levers: <THE INSTALLED COMPILER POINT RELEASES>, <THE FLAG VALUES>,
   <TU-STATIC CALLEE INCLUDES / OTHER PROJECT LEVERS>.
3. Permuter only for pure register-permutation residuals, after source levers, with a
   hard cap of <N> minutes and <N> jobs; rescore its output with the project's measure
   (its internal score is not objdiff %); never on delay-slot residuals.

## Where to work
- Scratch only: `build/<wave>/<func>/`. Copy the C there; compile with the unit's own
  compiler and flags; write outputs into your folder.
- Measure with `<MEASURE COMMAND>` (at most <N> trials per call). One compile per probe;
  put several variants in one probe file where the harness allows.
- Do NOT edit `src/`, `tools/`, `docs/`, the objdiff config, or `config/`. Do NOT run the
  full build or the gate (the integration lane does). Do not stop the container service.

## The C must be honest
- Readable C a human would accept as the function's logic. No inline asm, no raw words,
  no pragma tricks that emit bytes. <THE USER'S ITEMISED EXCEPTIONS, IF ANY, VERBATIM>
- Comments describe behaviour in prose: no instruction text, no listings.
- Keep true descriptive comments; correct the ones your work proves wrong.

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
  every function (or ~10 probes) and stop at ~180k: write the report, list what is left.
- Keep tool output small (`tail`, `grep -c`, `wc -l`; never `cat` a big file or a log).
  Read big docs by section (`grep -n '^## ' <doc>`, then that range).
- Do not wait idle on a long job in this context; start it, and check back with short
  commands.
- Per function: at most <25> compile attempts; breadth over grinding; move on when stuck.

## If it looks structurally impossible
Stop and report the structure; do not grind against it. Examples: "the score caps below 100 because the symbol has two entry points", "the expected object lacks the function's own jump table", "this is two functions the splitter cut apart". If the fix needs a
change in a file another lane owns, do not make it; describe it in the report.

## Deliverable
- Matched: `build/<wave>/<func>/final.c` in the matched-file format (directive lines
  first, no near-miss banner, a short "what was wrong" block in words, then the code).
  Re-measure `final.c` and confirm 100.0 and equal size.
- Improved but not matched: `build/<wave>/<func>/best.c`, keeping the near-miss banner
  with the NEW re-measured % and an updated "remaining differences" line.

## Report (keep it short; this is what the orchestrator merges from)
```text
RESULT: <DONE | PARTIAL | BLOCKED> <LANE NAME>
Commits: <hash> <one line> ...            (or "none; scratch at build/<lane>/")
Changed: files, one line per group
Evidence: each check run, its exact verdict line, and the reference it compares to
Per function, one line: MATCHED | IMPROVED | PARKED <func> <old%> -> <new%>, attempts
  used, the path of the best C, what made the difference or what blocks it (in words)
New levers for the matching guide: ...
Changes needed in OTHER files (prototypes, definitions): ...
Docs updated: ...
Not done / open: ...
Not verified: every claim you could not check
Structural problems found: ...
Did you run every tool you wrote? On what input?
Scratch to keep / to delete: absolute paths
```
