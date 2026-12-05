# Parallel git: several agents, two repos, one machine

Use this when more than one agent (or an agent and the user) works in the same
repository at the same time, when you are about to stage or commit, when you set up or
remove a worktree, or when a merge conflicts in a table doc. Each rule below comes from
an incident. Kinds of claim: *git behaviour* (verifiable with git itself) and *project
convention*.

## 1. The model

- **Port lanes:** one worktree and one branch per lane, merged into main by the
  orchestrator with a verify sequence ([orchestration.md](orchestration.md), section 6).
- **Decomp lanes:** mostly on decomp main, each lane owning a disjoint set of files,
  committing with a pathspec. Speculative work stays in ignored `build/<lane>/` scratch.
- **The user** may have uncommitted and untracked files in either repo. They are never
  staged, edited, moved or deleted. List them by name in the project instructions.

## 2. The shared-index commit race

**Symptom.** Your staged files appear in another job's commit, under its message
(content correct, message wrong).

**Cause (git behaviour).** Everyone in one checkout shares one working tree and **one
index**. A `git add` by either party becomes part of the other's next `git commit`.
Incident: the lead staged files while a workflow chain's commit agent was staging its
own step; the chain's commit swept both.

**Rules.**
- Before staging in a checkout where a chain or another lane commits: check which agent
  is active; if a committer is running or imminent, wait.
- Run `git diff --cached --name-only` first and stop if it is not empty: something is
  already staged that is not yours.
- Never "fix" the situation by resetting another job's staged files.
- If it happened anyway: leave history alone; record the correction with `git notes` on
  the commit.

## 3. `git commit -- <paths>`: what it does and where it bites

- **Use it** (project convention): `git commit -- <paths>` commits exactly the named
  files regardless of what else is staged, so a lane cannot sweep someone else's staged
  work. It is the default for files **only you touch**.
- **The trap (git behaviour).** A pathspec commit takes the **working-tree** version of
  each named file, not your staged hunks. If another job has unfinished edits in that
  file (a shared Makefile, a shared doc), your commit includes them. Incident: a
  pathspec commit swept a chain's half-done Makefile edits into the lead's commit.
- **For a file someone else may also be editing:** never `git add` it and never use a
  pathspec commit. Stage only your hunks from a patch built against HEAD
  (`git apply --cached <patch>`, or write the blob with `git hash-object -w` and place
  it with `git update-index --cacheinfo`), then a plain `git commit` with no pathspec,
  after checking the index holds only your entries.
- Drop an optional hunk rather than write into a file another session is editing.

## 4. Never `git add .`

- Never `git add .`, `git add -A` or `git add -N .`, not even "to inspect status": it
  stages the user's untracked files. (A lane did it once and had to reset.)
- Stage named paths only. Use `git status --short` and `git diff` to inspect.

## 5. Check what you are about to commit

- Leak scan: `python3 tools/check_no_disassembly.py --staged`, plus a look at the staged
  diff for data blobs ([legal_and_safety_rules.md](legal_and_safety_rules.md)).
- **Build the staged index in isolation** before committing in a shared checkout:
  export the index to a scratch folder (`git checkout-index -a --prefix=<scratch>/`) and
  build there. It proves the commit builds without your unstaged edits and without
  anyone else's.
- After a commit made under contention, verify HEAD builds from `git archive HEAD`.
- A private build in a shared checkout uses its own output paths
  (`BIN=build/<lane>/... OBJ_DIR=build/<lane>/obj`) so lanes do not overwrite each
  other's objects.
- In the decomp every `src/` change, comment-only included, runs the full gate first.

## 6. Another session's dirty files

When another session has uncommitted edits in files you must change:

1. Work and commit in your own worktree (link the ignored inputs, section 7).
2. Rebase onto main when it moves.
3. `git merge --ff-only` in the main checkout **only once none of its dirty files
   overlap your commit**: compare `git status --porcelain` there with
   `git diff --name-only` of your commit.

If a session's uncommitted work must be preserved across a restart, commit it on a named
branch in a worktree and keep the patch file in scratch; note both in the handoff.

## 7. Worktrees

- Create: `git -C <repo> worktree add -b <lane> ../<repo>-<lane> main`.
- Link the ignored, locally generated inputs from the main checkout
  ([tools/agents/worktree_link.py](../../tools/agents/worktree_link.py)): whole-directory
  links for read-only inputs (data, recordings), **per-file links inside real
  directories for assets**, so an exporter run in the worktree cannot write through a
  link into main. Existing entries are kept and reported; run it again after main gains
  assets. `.gitignore` lists the link names so they never show as untracked.
- A lane that re-exports replaces the affected links with real copies first.
- New asset versions for main are written to a scratch path and moved over the
  installed file (`mv` is an atomic rename on one filesystem; linked lanes never see a
  half-written file).
- **Removal (git behaviour):** `git worktree remove --force` deletes the worktree's
  untracked files. Move the lane's `build/<lane>/` scratch to main's `build/` first, as
  a separate command, and check it arrived. `git -C <repo> worktree remove <path>`
  resolves `<path>` from `<repo>`: pass an absolute path. Then `git branch -d <lane>`.
- Remove merged worktrees and branches promptly; start new lanes from fresh worktrees
  cut from current main.
- Do not touch tool-managed worktree folders you did not create.

## 8. Locks across worktrees

A lock that must hold across every worktree of a repo lives in the **shared git
directory** (`git rev-parse --git-common-dir`), not in a worktree's `build/`. The test
sweep takes an exclusive `flock` there, so one sweep runs at a time on the machine.
Generic helper: [tools/agents/shared_lock.py](../../tools/agents/shared_lock.py).
Decomp builds that can run in parallel hold a build lock the same way.

## 9. Merge conflicts in table docs

Registry docs where each lane edits only its own rows (a finish-line list, a census
ledger) conflict at every merge. Resolve them mechanically:
[tools/agents/resolve_table_conflict.py](../../tools/agents/resolve_table_conflict.py)
takes each conflicting row from the side that changed it against the merge base and
**refuses** rows changed on both sides, hunks that are not row-aligned, and non-table
hunks (those are resolved by hand).

To make this work: give every row a stable first-column id, tell each lane to edit only
its rows and its own results section, and keep prose out of the table region.

## 10. Branch hygiene

- Merge with `--no-ff` so each lane is one visible unit; the message ends with the
  attribution line.
- If a branch's **history** contains material that must not be kept (a doc that cited a
  forbidden source, for example), bring its cleaned content onto main as a squash and
  delete the branch; do not merge the history.
- A chain step can be approved with nothing committed. Check `git log`.
- Never push. Never rewrite published history without the user.
- Two-repo commits (decomp + port) for one change: commit both, cite each other's short
  hash in the handoff, and say which repo a hash belongs to (`port 1a2b3c4d`).

## Sources

- project memory: shared-index-commit-race, side-lanes, finish-to-drawbridge,
  rm-absolute-paths-only
- decomp `.claude/skills/orchestrator/SKILL.md` (sections 3, 4, 8)
- port `CLAUDE.md` ("Verification": worktrees, private builds, building the staged index)
- port `tools/worktree_link.py`, `tools/resolve_table_conflict.py`, `tools/test_sweep.py`
  (its lock), port `.gitignore`
- decomp `docs/HANDOFF.md` ("How to start")
