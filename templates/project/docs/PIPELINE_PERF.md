<!--
SKELETON: docs/PIPELINE_PERF.md.
Rules of use
- Every figure is MEASURED unless it says "estimate". Say the machine, its load during
  the run, and the commit. Wall times on a busy machine are upper bounds.
- A speedup is recorded only with its equality proof (identical objects, identical
  executable, identical per-frame digests).
- The orchestrator updates it whenever something is measured or changed; it is one of the
  three docs read at session start.
- Numbers from the previous project, to compare against, are in the library:
  knowledge/agents/model_tiers_and_costs.md.
Delete this comment in the project copy.
-->

# Pipeline performance: where the time, memory and tokens go

<LANE, DATE>. <MACHINE: cores, RAM>. Load during the runs: <load average>.

## 1. Measured, per stage

| Stage | Representative run | Wall | CPU (user+sys) | Peak memory | Output size |
|---|---|---|---|---|---|
| Decomp build | `<command>`, <N> units, cold / no-op / one unit touched | | | | lines, KB |
| Decomp gate | `<command>` (which stage dominates) | | | | |
| Port build | clean / one `.c` edited / one header | | | | |
| Oracle (quick run) | `<test>` | | | per process; summed over workers | |
| Port checks | the control test; the level smoke; a take check (ticks/s) | | | | |
| Captures | emulator closed loop: hidden / visible ticks per second | | | | |
| Lane setup | worktree + links | | | | |

Notes: <what the profile says about each slow stage>.

## 2. Bottlenecks, ranked by time saved x how often it runs

1. <the biggest; LLM context was first on the previous project>
2. ...

## 3. Plans

**P1. <name> (<owner: which lane type>, <risk>).** <What, expected gain (estimate),
the equality proof that will accept it.> Status: <open / done at <hash>, measured gain>.

## 4. Resources: CPU and memory per job

- Oracle workers: <measured wall and memory at 2 / 4 / 8 jobs>; the cap lanes use.
- Containers: <cpus, memory, started and stopped when>.
- Emulator: <cores per instance, hidden vs visible>.

## 5. LLM compute per unit of work

Measured from the local transcripts of the last <N> days (<N> transcripts, <N> turns):

| Measure | Value |
|---|---|
| Input-side tokens (cache reads / cache writes / uncached) | |
| Output tokens | |
| Context per turn: median, p90; main sessions vs subagents | |
| Turns above 200k context: share of turns, share of tokens | |
| Cache rewrites (turns that wrote >50k tokens): share of cost | |
| Tool output into context, by command | |
| Always-loaded context (instruction files + memory index) | |

Doc sizes (tokens ~ bytes / 4): <the big ones>.

What to change, by expected saving: <short lanes; no waits past the cache lifetime;
quiet tools; digests; model tiers>.

## 6. Done

| Change | Where | Evidence of equal output | Before -> after |
|---|---|---|---|

## 7. Model-tier trials

Same brief, fixed set (seed and list kept in `build/<trial>/`), fixed attempt budget.

| Arm (tier) | Items | Successes | Tokens | Tokens per success |
|---|---|---|---|---|

Decision: <which tier runs which lane type, and since when>.
