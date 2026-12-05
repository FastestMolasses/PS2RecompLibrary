# Lane briefs: how to write the only context a subagent gets

Use this when you are about to launch a subagent (a lane, a wave slot, a reviewer) or
write a workflow prompt. A brief is the lane's whole world: what it does not say, the
lane does not know, and every token in it is paid again on every later turn of that
lane. Ready-to-fill briefs are in [templates/briefs/](../../templates/briefs/).

Claims here are **project convention**, measured on Extermination (decomp
`docs/PIPELINE_PERF.md`, the orchestrator skill, the matching reference).

## 1. The template

Keep a brief under about 1,500 words. In this order:

1. **Goal in one line**, and the user's instruction quoted verbatim (lanes weigh the
   user's words far above the lead's paraphrase).
2. **State**: exact commits, branch, paths, the last verified reference counts.
3. **Read first**: a SHORT list. The docs index, then the one to three docs that matter,
   by section (`grep -n '^## ' doc`, then read that range). Never "read the handoff, the
   emulator doc and the performance doc".
4. **Scope, in order**: numbered work items, the most valuable first, with a stopping
   rule ("stop after item 3 or at the context budget").
5. **Where to work**: worktree and branch, or the scratch folder; which files it owns;
   which other lanes are running and which files to leave alone.
6. **Checks before each commit**: the exact commands and the expected reference lines.
7. **The hard-rules block** (section 3; paste it, do not paraphrase).
8. **Report format** (section 5).
9. **Budget**: "hand back at a clean boundary before ~250k tokens of context; check your
   context after every kept unit of work and stop at ~180k"; per-item attempt caps.
10. **Escape hatch** (section 6).

## 2. "Read first" discipline

- A brief that names three big docs can put ~115k tokens into a lane before it starts
  (measured doc sizes: a findings file 262k tokens, a progress log 132k, a handoff that
  had grown to 31k, an emulator guide 27k). Every one is re-read on each later turn.
- Point at the index and at sections. Say "grep, never read whole" for the big files.
- For anything that blocks on game behaviour, write **"read the code before you probe"**
  into the brief: the decomp C, the area doc, the findings section. Cost of not saying
  it: one guided-play lane spent ~20 emulator scouts on a misread rule (it assumed a jump
  test measured the landing; the code tests the gap's floor); the next lane read the
  function and crossed with one jump. Cap probes.
- For a port divergence, brief the lane to **tabulate every word the original reads at
  that point** (a hidden emulator replay with a per-tick table) before suspecting data
  or exporters: a drift that looks like wrong data is usually a missing input.
- Tell the lane what a previous lane already ruled out, with the evidence, and mark
  recorded "walls" as hypotheses (most were our own input defects:
  [../compilers/walls_and_overturned_walls.md](../compilers/walls_and_overturned_walls.md)).

## 3. The hard-rules block (generalized; paste into every brief)

Fill the `<...>` once per project and keep the filled block in the orchestrator skill.

```text
HARD RULES (non-negotiable)
- Never commit, print in full, or paste disc-derived material (ISO, ELF, disassembly,
  extracted assets, RAM dumps, captures, original code/data). No disassembly in comments
  or docs: cite addresses, describe behaviour in words or C.
  Run `python3 tools/check_no_disassembly.py --staged` before every commit.
- Commit with `git commit -- <paths>` on files only you touch; never `git add .` / `-A`.
  Messages end with `<ATTRIBUTION LINE>`. Never push (pushes need the user).
- The original game runs only through <EMULATOR DRIVER> under the run lock <LOCK PATH>;
  never while someone else holds it (the user may be recording); never stop an emulator,
  session folder or lock you did not start; shut yours down. Firewall: an agent that
  reads the emulator fork's source never writes port code or decomp src/.
- Never delete recordings: <RECORDING FOLDERS>. Deletions: absolute literal paths only,
  never wildcards or unguarded variables; for many files use the checked remover
  (tools/safe_remove.py). Scratch goes in build/<task>/.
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
```

Why each line exists: [legal_and_safety_rules.md](legal_and_safety_rules.md).

## 4. Scope ordering and budgets

- Order the scope by value and say so. Lanes do the first item thoroughly and run out of
  context on the rest.
- Give a per-item budget for search-like work: 25 compile attempts per function in a
  matching wave; ~10 probes before reading code again in a capture lane; "breadth over
  grinding".
- One compile per probe and multi-variant probe files keep matching waves cheap; cap a
  measuring batch (the Extermination harness gave false results above 8 trials per call:
  **tool behaviour**, project harness).
- Scratch only for anything speculative. A matching wave never edits tracked files; the
  integration lane does.
- Say explicitly what the lane must **not** run (the full build, the gate, the emulator)
  when another lane owns that resource.

## 5. Report format

Ask for a short, fixed shape. It is what you will merge from, and a long report costs
the orchestrator's context.

```text
RESULT: <DONE | PARTIAL | BLOCKED> <lane name>
Commits: <hash> <one line> ... (or "none; scratch at build/<lane>/")
Changed: files, in one line per group
Evidence: each check run, with its exact verdict line and the reference it compares to
Exports to run at merge, in order: ...
Docs updated: ...
Not done / open: ...
Not verified: every claim you could not check
Structural problems found: ...
Scratch to keep / to delete: absolute paths
```

For per-function waves: one line per function,
`MATCHED | IMPROVED | PARKED <func> <old%> -> <new%>`, the fix in one or two sentences,
any change needed in other files, and the residual if parked; under 15 lines per
function.

Ask for honesty in the brief's own words: "a non-match with a good analysis is a valid
result", "partial coverage truthfully reported is more useful than a false all-done",
"UNRESOLVED is a fine answer".

## 6. The escape hatch for structural problems

Tell every lane, explicitly: **if the task looks impossible for a structural reason,
stop and report the structure; do not grind against it.** Examples that paid off:
"objdiff caps below 100 because the symbol has two entry points", "the expected object
is assembled without the function's own jump table", "this needs a change in another
lane's file". One agent diagnosing a symbol-table issue was worth more than the match it
failed to get. Also: "if a match needs a change in ANOTHER file, do not make it;
describe it in the report."

## 7. Never trust a lane's number: re-measure server-side

- **Agents inflate their scores.** Four agent "100%" claims failed integration across
  three batches; an agent-claimed 98.4% was 89.82% when the plain C was recompiled (the
  agent quoted a permuter-mangled variant). The integrator recomputes every percentage
  from the returned source and ignores the agent's number entirely.
- **A 100% object score is not a promotion gate.** Of five near-misses that scored 100%
  through the canonical pipeline, four produced a different linked ELF. Gate every
  promotion on the linked binary plus link provenance
  ([../decomp/metrics_and_gates.md](../decomp/metrics_and_gates.md)).
- A lane's "CORRECTED" verdict can itself be a regression. Run audits at least twice;
  verify a reversal yourself before accepting it (a first-round audit read a distance
  compare as a shootability gate; the second round followed the branch targets and
  found it was a visibility override).
- A lane's "at reference" claim is checked against the reference counts kept in the
  skill, on merged main, not on the lane's branch.
- Tools written by a lane but never run fail on first use. Ask "did you run it?" in the
  report format.

## 8. Requeue dropped agents

In a fan-out wave, a slot that dies (API error, rate limit) returns nothing. Diff the
input list against the returned list and **requeue the gap**. Do not record those items
as attempted, or they become permanently parked without ever having been tried. Make
completed agents replay from cache so a retry costs nothing.

## 9. Prompt-writing rules that changed outcomes

- **State overturned beliefs in the prompt.** A wave that told agents "branch-likely IS
  matchable, here are three matched examples" took 7 of 12 functions previous agents had
  parked as impossible.
- **Give matched exemplars**, not just rules: name two or three byte-matched files with
  the same shape.
- **Name the authority order** for port work: byte-matched C is ground truth; near-miss C
  is authoritative for logic; an undecompiled stub cannot support a "decoded" claim.
- **Forbid invention in so many words**: "if the code does not settle it, leave it and
  list it; a wrong fix is worse than an honest unknown".
- **Fence the file scope**: "ONLY touch: <files>. Another agent owns every other file."
- **Forbid restructuring** in fidelity passes ("another pass owns layout"), or the diff
  becomes unreviewable.
- Make search regexes case-insensitive when extracting claims; a case-sensitive pass
  undercounted by ~4.5x.
- For any emulator lane: "identify your own session by the session id / PID your own
  command printed".
- Ask for a structured result (a JSON schema) in workflow fan-outs; free-text results
  cannot be integrated mechanically. The three workflow templates in
  [tools/agents/](../../tools/agents/README.md) show the shape.

## 10. Measured costs of bad briefs

| Mistake | Measured cost |
|---|---|
| "Read these three big docs" | ~115k tokens before work starts, re-paid every turn |
| No context budget | lanes ran to 345-440k (86% of all input-side tokens were spent in turns above 200k) |
| No "read the code first" | ~20 emulator scouts on a misread rule |
| Trusting the reported score | four false 100% claims; a parked-as-wall registry full of fictions |
| No requeue of dropped slots | functions recorded as attempted that were never tried |
| Unquoted user instruction | chain steps refused work as "not requested" |
| A wildcard `rm` in a lane prompt | the user rejected the call and the whole chain aborted |
| No file fence | a lane's edit swept into another lane's commit ([parallel_git.md](parallel_git.md)) |
| Idle waits on long builds | cache rewrites were ~19% of total cost ([model_tiers_and_costs.md](model_tiers_and_costs.md)) |

## Sources

- decomp `.claude/skills/orchestrator/SKILL.md` (sections 3, 5, 8)
- decomp `docs/PS2_DECOMP_PLAYBOOK.md` (section 7)
- decomp `docs/fanout/MATCHING_REFERENCE.md` (sections 5, 8, 11)
- decomp `docs/PIPELINE_PERF.md` (sections 5, 7)
- port `tools/claim_audit_wave.js`, `tools/gap_triage_wave.js`, `tools/port_fidelity_wave.js`
- the shape of the wave briefs used in the decomp's ignored scratch (not copied)
- project memory: branch-likely-unlock, nearmiss-readable-c, port-claims-unreliable,
  label-is-not-evidence, subagents-follow-latest-user-message, rm-absolute-paths-only,
  stop-only-own-emulator
