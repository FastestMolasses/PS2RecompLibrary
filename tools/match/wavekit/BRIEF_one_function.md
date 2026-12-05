# Matching subagent brief (one function): template

Origin: `<decomp>/build/agentkit/BRIEF.md` @ 61be81f3 working tree (the brief of the
final matching waves; our own text, generalized). Status: template. Replace every
`<<PLACEHOLDER>>`; replace the lever list at the end with levers proven on YOUR game.

Use it with one subagent per function. A queue file feeds the agents; the orchestrator
(or an integration lane) re-measures every deliverable. Measured with this brief
(Extermination, one wave of eleven batches): 134 near-misses byte-matched, about 25
near-miss bodies corrected.

---

Goal: make ONE function's readable C compile to a true objdiff 100% byte match against
the original. Project root: `<<REPO>>`.

## Read first (skim, grep as needed)
- `src/<FUNC>.c`: the current NEARMISS C. Its header says the best % so far, the
  compiler, and what was tried. Treat the "compiler artifact / wall" verdict as a
  hypothesis: most past "walls" were our bugs (wrong callee prototype or arity, wrong
  body, a missing same-TU static callee, an address literal that should be a relocated
  extern, declaration or statement order).
- `<<IDIOM_GUIDE>>`: idioms and levers; the most recent sections hold the levers that
  are working now. A byte-matched sibling function can show the right spelling: grep
  `src/` for similar code (twins).
- The target: `<<ASMNORM_DIR>>/<FUNC>.s` (and the callees' files there). Read it
  locally; never copy it anywhere.
- Prototype hints: `python3 tools/match/wavekit/protoscan.py | grep " <FUNC> "` lists
  callees this file declares with a different parameter count than their byte-matched
  definition. Hints only: verify each against the target's argument setup.

## The loop
Write trial files ONLY under `build/agent_<AGENT>/`, starting from a copy of
`src/<FUNC>.c`. Measure (several trials per call is fine, at most 8):

    python3 tools/match/wavekit/trial.py <AGENT> <FUNC> build/agent_<AGENT>/try1.c [try2.c ...]

It prints the objdiff % per trial (add `--listing` for local objdump listings of
target and trial to diff). The trial's `// COMPILER:` / `// CFLAGS:` / `// TU_STATIC:`
/ `// EEGCC_AS:` header lines are honoured. Compilers installed: `<<COMPILER_TAGS>>`
(do not report results for a build that is not installed).

Optional permuter (register-permutation residuals only, after source levers): hard cap
10 minutes wall time and 2 jobs, work dir `<<PERMUTER>>/work/<AGENT>_<FUNC>/` only,
delete that dir when done, leave no process running. Re-score permuter output with
trial.py (its internal score is not objdiff %). Reject output that is not honest C
(comma expressions, write-only locals, self-assignments): translate its idea into
plain C.

Budget: about 25 trials. Breadth over grinding: stop when you have 100% or the levers
are exhausted.

## Hard rules
- Do NOT edit anything in `src/`, `tools/`, `docs/`, `config/` or the objdiff
  configuration. Do NOT run the project build or the gate. Write only under
  `build/agent_<AGENT>/`.
- No disassembly in the C: comments describe behaviour in prose; never paste
  instruction listings or objdump lines into the C or your report.
- Never fake a match: no inline asm, no raw data words, no pragma tricks that emit raw
  bytes. (`<<ASM_EXCEPTIONS>>`: list any class the project owner approved, e.g. one
  vector-coprocessor instruction per statement in functions that are hand-written
  vector code, or write "none".)
- If a match needs a change in ANOTHER file (a callee's prototype or definition), do
  not make it; describe it in the report.
- Leave no background processes. Deletions only inside your own folders, one literal
  absolute path at a time, never a wildcard.

## Deliverable
If you reach 100.0: write `build/agent_<AGENT>/final.c` in the matched-file format:
directive lines first, NO `// NEARMISS` banner, then a short comment block
"Byte-matched (objdiff 100%), <<WAVE_LABEL>> (was a NN.NN% NEARMISS). Fixes read from
the original:" with bullet points of what was wrong, then the existing function
description, then the code. Re-measure final.c and confirm 100.0.

If not: write your best improved candidate (if it beats the header %) to
`build/agent_<AGENT>/best.c`, keeping the NEARMISS banner format with the new % and
an updated "Remaining differences" line.

Final message (under 15 lines):
`RESULT: MATCHED|IMPROVED|PARKED <FUNC> <old%> -> <new%>`, then the fix in one or two
sentences, any change needed in other files, and the residual if parked. If the
residual is STRUCTURAL (the symbol has two entry points, the target carries a
relocation no C can produce, a table is missing from the target), say so: that is a
pipeline finding, worth more than the match.

## Levers that worked (try early)
Replace this list with your project's. The Extermination list, most frequent first
(compilers: mwcc 2.3.3 for game code, ee-gcc 2.9-991111-01 for SDK code):
- Callee prototypes: an extern declared `(void)` whose definition takes arguments, an
  int-returning callee declared void, a float parameter in the wrong position. Diff
  every extern in the file against the callee's definition in `src/`.
- Wrong bodies: a missing condition, swapped arms, a store that runs on every path
  written inside one arm, a duplicated call the original makes once. Count call sites.
- Declaration order and type of locals decide saved-register numbering (first declared
  local gets the lowest saved register; changing a local's type changes its priority).
- Control-flow form: `switch` vs if/else chain; cases ending in `break` vs `return`;
  early return vs ternary; a fall-through case.
- Compound assignment (`x += k`) vs the spelled-out form changes operand order.
- A value in the "wrong" argument register next to a call: the callee may be a
  same-file static in the original (`// TU_STATIC:` mechanism).
- Address literals vs relocated externs for fixed-address memory (scratchpad).
- ee-gcc library code: identify the routine (libc / libm / libgcc) and write it in
  that library's own source shape, macros included; try the alternate assembler
  (`// EEGCC_AS:`) when a call or return delay slot is filled in the target and empty
  in yours.
