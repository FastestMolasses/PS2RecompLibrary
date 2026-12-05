# tools/agents: process helpers for agent-run projects

Use this when you set up a new project's `tools/` folder for agent work: the leak
guard every commit runs, the worktree, lock, cleanup and merge helpers lanes need, and
the three audit/triage workflow prompts. (The quiet-output wrapper `quiet.py` and the
claim extractor `audit_claims.py` live in [tools/testing/](../testing/README.md).) Copy the files into the project's `tools/` (decomp, port, or both) and adapt
as the table says. The rules they enforce are in
[knowledge/agents/](../../knowledge/agents/legal_and_safety_rules.md).

Origins: decomp `61be81f3`, port `aaa50ba1`. Statuses follow `AUTHORING_RULES.md`
section 4. "Ran here" says what was actually executed while preparing this folder; no
tool was run on a second game.

## Files

| File | Purpose | Status | Inputs | What to adapt | Ran here |
|---|---|---|---|---|---|
| `check_no_disassembly.py` | Pre-commit leak guard: no instruction listings, mnemonic-operand comments, listing blocks or hex dumps in code, comments or docs | generic | the git index (`--staged`), tracked files (`--all`), a folder (`--tree DIR`), or named files | optional `ps2project.toml` keys: pinned target hashes, `asm_body_dirs`, `skip_dirs` | `--self-test` 164/164; `--tree` on this library: clean; a synthetic config test |
| `safe_remove.py` | The checked remover: deletes named scratch files or one scratch tree, refusing wildcards, relative paths, anything outside the named folder, protected folders, and following links | generic (new for the library) | `--under <abs scratch dir>` + files, `--tree`, or `--list` | `[tool.safe_remove] protected`, `root_names` | on a synthetic tree: refusals and removals as designed |
| `shared_lock.py` | Run a command under an exclusive lock in the shared git dir, so one heavy job runs at a time across all worktrees | generic (lifted from the port's sweep tool) | `--name <lock> -- <command>` | nothing | one run outside a repo |
| `worktree_link.py` | Link a lane worktree to the main checkout's ignored inputs: directory links for read-only inputs, per-file links for assets | needs-config | run inside a worktree | `[tool.worktree_link] dir_links`, `file_link_dirs` (or flags) | compiled only |
| `resolve_table_conflict.py` | Resolve a merge conflict in a Markdown table doc row by row (each lane owns its rows); refuses rows changed on both sides | generic | the conflicted file, during a merge | nothing (path is now required) | compiled only |
| `xref_decomp.py` | Find port code flagged placeholder/approximate whose original function the decomp has since recovered; its `--json` feeds `port_fidelity_wave.js` | needs-config | port `src/`, decomp `src/` + `config/symbol_addrs.txt` | repo roots (flags, env, or the `[tool.audit_claims]` keys), code address range, `STUBMARK` words | on a synthetic two-file tree: statuses and the priority list as expected |
| `claim_audit_wave.js` | Workflow prompt: one agent per subsystem verifies or refutes each claim and fixes the code | needs-config (template) | [`tools/testing/audit_claims.py`](../testing/README.md) `--json`, grouped into disjoint file sets | GAME / PORT / DECOMP, the hard-rules block | not run |
| `gap_triage_wave.js` | Workflow prompt: classify byte-matched functions the port never mentions (gameplay / visual / audio / plumbing); triage only | needs-config (template) | a call-graph-derived list | GAME / PORT / DECOMP / port prefix | not run |
| `port_fidelity_wave.js` | Workflow prompt: one agent per port file replaces guessed behaviour with the decomp's recovered C | needs-config (template) | `xref_decomp.py --json` | GAME / PORT / DECOMP | not run |

The three `.js` files are Claude Code Workflow scripts (globals `args`, `agent`,
`parallel`, `log`). Another agent runner cannot execute them; read them as the
specification of a prompt, a result schema and a fan-out. Their prompt text is kept as
it ran, with the game name and paths replaced by placeholders. Lines added for the
library are marked in comments: the hard-rules slot, "follow a branch to its targets",
"grep, do not read whole", and the requeue log line.

## The leak guard in detail

**What it flags** (each finding prints `path:line: [check] reason`):

| Check | Catches |
|---|---|
| a | an instruction: a mnemonic with operands where one is a register or an offset(base) form; addressed listing lines; table rows with a mnemonic cell and an operand cell |
| b | comments that are mostly instruction text; a quoted or backticked mnemonic plus operand; chains of three or more mnemonic names written in order |
| c | three or more consecutive instruction-looking lines; an inline-asm statement holding three or more instructions; misuse of the escape marker on nearby lines; compiler-asm function bodies |
| d | hex blobs (64+ digits), long runs of hex bytes / words / doublewords / quadwords |
| e | very long lines that are mostly hex and numbers |

**What it allows:** original addresses, behaviour in words, C-like expressions over
named values, one mnemonic named in prose, a pair of names, digests named as hashes and
the pinned target hashes, integer instruction words in oracle code (a mnemonic comment
next to them is still a finding).

**Escape marker:** `no-disasm-ok` on a line suppresses (a) and (b) on that line only,
for one isolated, deliberate mention. A marked line with two instructions is still
reported, marked lines still count toward listing blocks, and the marker never hides an
asm function body or a hex dump.

**What it is hardened against.** Its self-test (88 positive, 58 negative and 18 mode
cases) covers the evasions a plain regex misses: upper- and mixed-case listings, a
decompiler's delay-slot prefix, instructions rewritten as assignments, instructions
inside quotes or backticks, chains separated by slashes or semicolons, table cells,
staged file names with spaces, tabs, quotes or non-ASCII characters, and the false
positives of ordinary C and prose (variables named like registers, English words that
are also mnemonics). How those cases were collected is not recorded (the file arrived
in one commit together with the rewording of every offending comment; **unverified**).
Keep the habit the structure implies: when the guard misses something, add the sample
to the self-test (written with `~` for spaces so the file never flags itself). All
samples are synthetic; none comes from a game. When the guard was introduced, the same
commit reworded the instruction-quoting comments across source, docs and tools, and a
fresh build confirmed the comment-only change left the binary identical.

**Decomp copy vs port copy.** In the source project the two repos carried the same file
byte for byte; the only difference in behaviour was by location: in the decomp it
skipped the compiler-asm function bodies kept under `src/` (a user decision), in the
port it skipped nothing. The library version makes that an explicit setting
(`asm_body_dirs`), off by default. A new project should leave it off.

**Run it:**

```bash
python3 tools/check_no_disassembly.py --staged        # before every commit
python3 tools/check_no_disassembly.py --all           # every tracked file
python3 tools/check_no_disassembly.py --self-test     # after editing the guard
```

**Run it on this library** (the library is not a git repository, so use the tree mode;
`tools/selfcheck.py` does the same in its `asm` check):

```bash
python3 tools/agents/check_no_disassembly.py --tree .
```

Vocabulary: MIPS R5900 (EE), its FPU, and VU0/VU1. A different CPU needs new mnemonic
and register tables; the structure of the checks carries over.

## How these fit together

1. **Every commit, both repos:** `check_no_disassembly.py --staged`, then
   `git commit -- <paths>` ([parallel_git.md](../../knowledge/agents/parallel_git.md)).
   The hard-rules block in every brief names both.
2. **A lane starts:** `git worktree add`, then `worktree_link.py` inside it.
3. **A lane tests:** its test targets print through `tools/testing/quiet.py`; heavy
   jobs that have no lock of their own run under `shared_lock.py` (the sweep in
   `tools/testing/test_sweep.py` already takes the same kind of lock itself).
4. **A lane cleans up:** `safe_remove.py` for scratch; never a wildcard `rm`.
5. **The orchestrator merges:** table-doc conflicts go through
   `resolve_table_conflict.py`; scratch is moved out before the worktree is removed.
6. **A port that predates its decomp** is cleaned in three passes: `xref_decomp.py` →
   `port_fidelity_wave.js` (replace guesses), `tools/testing/audit_claims.py` → `claim_audit_wave.js`
   (verify the confident comments, at least two rounds), then `gap_triage_wave.js`
   (what is missing). After that, the evidence bar is the original-instruction oracle
   and captures ([fidelity method](../../knowledge/recomp/fidelity_method.md)), not
   comments.

## Process helpers that were looked at and not copied here

| Tool in the source repos | Why not here |
|---|---|
| decomp `tools/route_lanes.py` (parallel emulator lanes under one run lock, yielding the lock at intervals) | tied to the project's route-capture module and emulator driver; the technique is described in [orchestration.md](../../knowledge/agents/orchestration.md) section 4; emulator tools belong to `tools/emulator/` |
| port `tools/quiet.py`, `quiet_shell`, `audit_claims.py`, `test_sweep.py`, `reference_mode.py`, `asset_freshness.py` | test infrastructure; the first five are in [tools/testing/](../testing/README.md) (one copy only), see [tests_and_sweeps](../../knowledge/recomp/tests_and_sweeps.md) |
| decomp `tools/match/*_wave.js`, `integrate_nearmiss.py`, `verify_batch.py` | matching pipeline; see `tools/match/` and [matching_waves](../../knowledge/decomp/matching_waves.md) |
| decomp `tools/decomp/reconcile_functions_csv.py`, `audit_link_provenance.py` | decomp gates; see `tools/decomp/` |
| the lane brief files in the decomp's ignored scratch | not copied (scratch); their shape is rewritten as [templates/briefs/](../../templates/briefs/) |
