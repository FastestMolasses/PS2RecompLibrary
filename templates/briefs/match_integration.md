<!--
BRIEF TEMPLATE: match integration (re-measure a wave, integrate, reconcile, gate, commit)
Use when: a matching wave handed back final.c / best.c files.
Model tier: mid.
Fill every <PLACEHOLDER>, delete this comment, keep the whole brief under ~1,500 words.
This lane is the only one that edits decomp src/ during a matching loop.
How to write briefs and why each part exists: knowledge/agents/lane_briefs.md.
-->

# Brief: <LANE NAME> — match integration

**Goal:** integrate wave `<WAVE>`'s results into decomp main with every number
re-measured, the registries reconciled and the full gate green; commit.
**The user's instruction:** "<QUOTE>"

## State
- Decomp `<hash>`, port `<hash>` (main). Last verified: <reference counts / gate result>.
- Other lanes running now: <NAME: what, which files>. Do not touch their files.
- Wave output: `build/<wave>/` (per function `final.c` or `best.c`), the wave's report:
  <PASTE ITS PER-FUNCTION LINES>.

## Read first
- `docs/INDEX.md`; `<MATCHING REFERENCE>` sections "the build loop" and "integration
  safeguards"; the integrator's own `--help`.

## Scope (in order)
1. **Re-measure everything.** Ignore the wave's percentages. Score each candidate through
   the canonical pipeline (`<INTEGRATOR> --score-only <json>`), from a fresh build.
2. Integrate with the integrator (`<INTEGRATOR> <json>`): it keeps a candidate only at
   100% with compiled `.text` not larger than the slot, writes near-miss files for the
   improved ones with the re-measured %, and restores the exact original source on any
   failure.
3. **Check link provenance for every promotion:** grep the filler tool's force-assembly
   lists for the function; run `<PROVENANCE AUDIT>`. A promoted function that still links
   from assembly proves nothing.
4. Units the integrator does not handle (<e.g. SDK-compiler units with an assembler
   directive>): re-check with `<SINGLE-FILE BUILD>`.
5. Regenerate the unit list if a file changed class, then the full gate:
   `<BUILD>` then `<GATE>`. All stages must pass with the boot ELF byte-identical. If a
   batch fails the ELF compare, bisect; revert the offender to its previous source.
6. Reconcile the registries with their tools (function status table, near-miss registry);
   never hand-edit generated columns.
7. Add each new lever the wave found to the matching guide (in words; no instruction
   text). Add a dated PROGRESS entry that ends with the gate result. Update HANDOFF's
   state line (replace it).
8. List the functions the wave did NOT reach, and any that returned nothing (a dropped
   slot is requeued, never recorded as attempted).

## Where to work
- Decomp main. You own `src/` for the wave's functions, the registries and the matching
  docs. Nothing else.
- A marker line (`// NEARMISS`, the include-asm marker, `// COMPILER:`) is syntax: it
  stays on the first line; nothing goes above it.

## Checks before each commit
- `<BUILD>` + `<GATE>`: every stage PASS, boot ELF byte-identical, overlays <N>/<N>.
- `<PROVENANCE AUDIT>`: clean. `<REGISTRY RECONCILE> --check`: not stale.
- `python3 tools/agents/check_no_disassembly.py --staged`: clean.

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
  every integrated batch and stop at ~180k: write the report, list what is left.
- Keep tool output small (`tail`, `grep -c`, `wc -l`; never `cat` a big file or a log).
  Read big docs by section (`grep -n '^## ' <doc>`, then that range).
- Do not wait idle on a long job in this context; start it, and check back with short
  commands.

## If it looks structurally impossible
Stop and report the structure; do not grind against it. Examples: "the gate fails in a function nobody touched" (suspect un-pinned local data shifting the link), "a 100% candidate changes the linked ELF". If the fix needs a
change in a file another lane owns, do not make it; describe it in the report.

## Report (keep it short; this is what the orchestrator merges from)
```text
RESULT: <DONE | PARTIAL | BLOCKED> <LANE NAME>
Commits: <hash> <one line> ...            (or "none; scratch at build/<lane>/")
Changed: files, one line per group
Evidence: each check run, its exact verdict line, and the reference it compares to
Kept at 100% (linked from C, provenance clean): <funcs>
Near-miss updated: <func old% -> new% (re-measured)>
Reverted: <func, why (first differing address, in words)>
Gate: <the stage lines>
Not reached by the wave / to requeue: <funcs>
Docs updated: ...
Not done / open: ...
Not verified: every claim you could not check
Structural problems found: ...
Did you run every tool you wrote? On what input?
Scratch to keep / to delete: absolute paths
```
