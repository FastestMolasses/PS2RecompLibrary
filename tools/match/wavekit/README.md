# wavekit: per-function wave tools and briefs

Use this for the "one subagent per function" wave shape: a queue of near-misses, each
agent measuring its own trials in scratch, an integration lane accepting results.
This is the shape that produced the largest single wave of the Extermination project
(134 byte-matches from near-miss C in eleven batches); see
[knowledge/decomp/matching_waves.md](../../../knowledge/decomp/matching_waves.md).

Source: `<decomp>/build/agentkit/` @ 61be81f3 working tree. That folder was ignored
scratch in the source project, so these tools were never committed there; they are
our own code and text, re-typed against `../matchlib.py`.

| File | Purpose | Status | Inputs | Adapt |
|---|---|---|---|---|
| `trial.py` | compile up to 8 trial files of one function and print objdiff % each; target normalized per trial; scratch only | needs-config | agent id, function, trial files, `--listing` | build-module internals it mirrors |
| `protoscan.py` | near-miss externs whose parameter count differs from the callee's matched definition | needs-config | none | "compiled C" test |
| `promote.py` | drop the NEARMISS banner of a file that now scores 100% unchanged | needs-config | `FUNC="note"`, `--wave` | note wording |
| `BRIEF_one_function.md` | brief for one matching subagent | template | | placeholders, lever list |
| `BRIEF_asm_to_readable.md` | brief for opaque-body -> readable C | template | | placeholders |

Not carried over: the two-line queue helpers (pop the next function from a queue file;
verify an agent's `final.c` at 100% and copy it into `src/`). The integrator does the
second job with rollback; write the first as your runner needs.

## How these fit together

```
protoscan.py > <scratch>/protohits.txt            # once per wave, hints for the brief
agent:   trial.py <agent> <func> try1.c try2.c    # loop, scratch only
         -> final.c (100%) or best.c (improved near-miss)
lane:    build a wave JSON from the deliverables -> ../integrate_nearmiss.py
         after a tooling fix: ../integrate_nearmiss.py --score-only -> promote.py
```
