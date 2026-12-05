# Legal and safety rules (the hard rules, generalized)

Use this when you write a project's `CLAUDE.md`, a lane brief's hard-rules block, a
`.gitignore`, or when a planned action touches disc-derived material, a third-party
source, a deletion, the emulator or the user's screen. These rules are **absolute**: an
agent does not relax them because the user seems to ask in a moment of convenience; it
stops and asks.

They are **project convention** adopted from the user's instructions. The reason behind
all of them: the project stays legal to publish and useful to others (shareable,
moddable) only while the repository contains nothing but original code and tooling.
This is not legal advice; it records what the project did and why.

The paste-ready block for briefs is in [lane_briefs.md](lane_briefs.md), section 3.

## 1. Nothing disc-derived, ever, in a repository or an external service

- **Never commit, upload, paste, print in full, or redistribute**: the ISO, the boot
  ELF, overlay/module binaries, disassembly of the original, extracted assets, RAM or
  save-state dumps, captured frames or audio, original data tables or strings.
- The repository holds **only original code, build scripts and tooling**. Everything
  disc-derived is generated locally on each user's machine from their own legal copy and
  lives in ignored folders.
- **Before every `git add` / commit, verify nothing disc-derived is included.** Scan the
  staged diff for data blobs. If a planned commit might contain disc-derived material,
  stop and warn the user.
- The supported workflow is always "the user supplies their own legally dumped disc".
  Do not help circumvent copy protection or facilitate piracy.
- **Only the user's own dump is a source.** Findings from any other build (a downloaded
  prototype, for example) stay in one ignored local folder: never in docs, commits or
  registries. When a retail finding is corroborated by such a build, cite only the
  retail evidence.
- Game state is disc-derived too: save files, start cards built from recordings and
  per-area state snapshots stay in ignored local folders.
- App bundles built with the user's data (a phone build, for example) contain the disc
  data: never shared, never committed.
- Do not paste disc-derived bytes into external services, issue trackers, chat tools or
  web requests. Reports from lanes carry function names, addresses and percentages only.

## 2. No disassembly in comments or docs

- Code and docs **cite original addresses and describe behaviour** in words or C-like
  expressions over named fields. They never reproduce the instruction stream: no
  per-line "mnemonic operands" comments, no pasted objdump/splitter blocks, no hex dumps.
- A single mnemonic named in running prose to explain a rule is fine.
- **The checker:** [tools/agents/check_no_disassembly.py](../../tools/agents/check_no_disassembly.py)
  runs in every pre-commit leak scan (`--staged`), on whole trees (`--all`, `--tree`),
  and has a self-test. It flags instruction-looking lines, listing blocks, instruction
  chains in prose, and hex blobs; pinned target hashes are allowed. The same file lives
  in both repos. An escape marker covers one isolated, deliberate prose mention and
  nothing more. What it checks and how it was hardened:
  [tools/agents/README.md](../../tools/agents/README.md).
- Port translations follow the same rule strictly: every translated routine names the
  original address it stands in for and says what the code does.
- **Assembler function bodies.** Extermination's decomp had committed several hundred
  compiler-`asm` function bodies (instructions with no C form) before the rule existed;
  the user's decision was "leave as is for now", and the checker skips those bodies in
  that repo's source folder only. **On a new project do not start this debt**: keep such
  functions as locally generated includes and commit no instruction text. If the debt
  exists, the offered remedies were local generation at build time and, optionally, a
  history purge; both need the user.
- Inline statements for instructions with no C spelling (vector-unit macro
  instructions) were a separately approved, itemised exception: one instruction per
  statement, only instructions the original contains.

## 3. Third-party code: isolation and dependency policy

- **Keep the project isolated from the user's other code.** Never reference, import
  from, link against or copy from any other repository of the user's. The only permitted
  cross-repo relationship is decomp ↔ port.
- **The port is clean-room with zero third-party dependencies** (Extermination's
  choice): windowing, rendering and audio are written directly on each OS's native
  APIs; no windowing/rendering libraries; **no code copied from emulators**. Their
  licenses and IP would entangle the project.
- **Dependency decisions are the user's, made once and recorded.** Worked example: a
  GPL-3.0 PS2 static recompiler was evaluated read-only and rejected, because linking or
  copying it would make the distributed port GPL (the user wanted a permissive release)
  and because it missed the fidelity bar (host IEEE floats, no run-time code loading for
  overlays, an inexact GS rasterizer, disc-derived output with per-instruction
  comments). The standing rule that followed: never link, vendor, copy, build or run it
  for the project, and do not read its runtime sources while writing port hardware code.
  Sharing the project's own generic findings upstream is allowed only with the user's
  explicit go-ahead.
- Tools used at arm's length (splitter, object differ, decompiler, permuter, compiler
  binaries, the Windows-binary runner) are obtained separately, git-ignored, and never
  redistributed. Only the project's own wrapper scripts are tracked; say so in
  `.gitignore` comments, because those wrappers encode load-bearing flags.
- License hygiene applies to anything forked.

## 4. Documentation sources (a withdrawn rule, and what replaced it)

- **Current policy (owner's decision, 2026-12-05).** Console SDK manuals (Sony's GS,
  VU, SPU2, library references and the like) may be used as sources of hardware and
  library facts. Cite the manual and section where a table or rule comes from it,
  exactly like any other source. In the owner's words, a reference to such a manual
  means the work is based on hard facts.
- Other sources, unchanged: the decomp's own C, original captures from the user's
  disc, black-box measurements on the project's emulator, public documentation.
  Third-party *code* is a separate matter and stays excluded (sections 2 and 3).
- **Reviewers still check sources**: every hardware table or rule names where it came
  from, so a later reader can tell a manual's statement from a measurement.
- **History, kept as the lesson.** From 2026-10-21 to 2026-12-05 the source project
  worked under the opposite rule ("no leaked or NDA console documentation"). An agent
  had inferred it from a project goal while reviewing a branch that cited a sound
  hardware manual; it was never put to the owner. Under it a first version of the
  sound output's core stage was removed from that branch the day after it was written,
  one tool was left out of this library and another's comments were reworded. The
  owner, on learning of it six weeks later, withdrew the rule. **A rule that removes
  work or blocks a subsystem must be confirmed with the user and recorded as theirs,
  with its cost stated** ([pitfalls.md](pitfalls.md), [../lessons/time_sinks.md](../lessons/time_sinks.md)).

## 5. Public guides are leads only

- Public walkthroughs and wikis may aim code reads and captures (route order, place
  names). Nothing from them is evidence: every step is proven by the code and by play
  on the original.
- Cite and paraphrase; never copy their text.

## 6. The emulator: a separate GPL tool behind a firewall, with ownership

- The debugging emulator is a **fork kept as a separate program**, driven over a
  socket. It exists to observe the original, not to supply code. Its emulator and
  in-emulator engine are GPL-3; its `agent/` folder (docs, Python client, MCP server,
  tests) is MIT, as the fork marks it.
- **Firewall:** an agent that reads the emulator's source never writes port code or
  decomp `src/` in the same task; port agents open only the fork's `agent/` folder
  (behaviour docs and the client they call), never its C++. Emulator-feature
  work runs in its own lanes. A slip is reported to the user, who decides what happens
  to the commits.
- Game knowledge and personal paths never go into the fork's repository (it is meant
  for other games and other people): the game's addresses live in the project's profile
  file, machine paths in environment variables. Publishing the fork is the owner's act.
- Port hardware models (rasterizer, sound, floats) are derived from public hardware
  documentation plus conformance measurements made by running designed tests in the
  emulator, never from its source.
- **Run lock and ownership:** the original runs only through the project's driver under
  the run lock; never while someone else holds it (the user may be recording). Never
  stop, kill or clean an emulator, session folder or lock you did not create in this
  task; identify your own by the session id / PID your own command printed. Shut yours
  down; never leave one running.
- Never move, mount, restore or "recover" the emulator install or its backups; never
  touch the user's own emulator folders, save slots or memory cards (use dedicated
  files). Retiring an old build is the user's decision and is done by moving to the
  Trash.
- Emulator setting changes (renderer, audio capture, input bindings) are scoped to a
  capture job and restored byte for byte.
- Do not change the registered tool servers or signing identities without the user.
- Detail: [../emulator/session_safety.md](../emulator/session_safety.md),
  [../emulator/debug_fork.md](../emulator/debug_fork.md).

## 7. Deletion rules

Adopted after a near-miss (a relative recursive delete that resolved to a real repo), a
user-rejected wildcard delete that aborted a whole chain, and a flagged unguarded
variable.

- **Absolute literal paths only.** Never `rm` with wildcards or globs; never a
  recursive delete on a relative path.
- Every variable in a delete path is guarded (`"${F:?}"` form), or better, write the
  literal path. Never delete in a shell loop over variables: for many files use a
  checked remover that verifies each path is a regular file (not a symlink) under one
  named scratch folder and prints what it removed
  ([tools/agents/safe_remove.py](../../tools/agents/safe_remove.py)).
- For a clean output folder, create a **new uniquely named folder** instead of clearing
  an old one.
- Remove symlinks with a plain unlink after checking they are links. Never name scratch
  symlinks after real repo directories.
- **Never delete** (list them by path in both `CLAUDE.md` files and in every brief):
  - original captures and save states that oracles read (the reference folder);
  - **every recording**, agent-made or the user's (the user wants to watch them again);
    the only exception the user granted was the failed tries of an agent-played run,
    once the stretch's kept take is verified;
  - the user's ISO, ELF, config, extracted disc tree;
  - receipts that a committed doc cites, until the doc stops citing them;
  - another step's saved patches, receipts or captures (a revert saves the diff first);
  - untracked or uncommitted user files (list them by name).
- Untracked docs are archived to an ignored folder, not deleted.
- **Scratch discipline:** screenshots, captures, traces, snapshots, trial objects and
  lane builds go under ignored `build/<task>/`, one folder per task so it can be removed
  as a unit; never the repo root, `docs/` or `src/`.
- **Cleanup checkpoints:** before a work package's final commit; at session end; and
  whenever `build/` exceeds a size threshold (5 GB was the rule; scratch once reached
  46 GB) or artifacts are older than a week and unreferenced. Keep only the latest
  before/after screenshot pair per comparison topic. Clean only generated artifacts.
- Old installs are retired by moving to the Trash after the user confirms, never `rm`.

## 8. The user's machine

- **No windows from automated runs.** The port is headless whenever a test/capture
  variable is set; the emulator runs hidden through the driver. A visible window is a
  per-case exception the user grants (their own recording sessions, a watched run).
- **No screen takeovers.** Drive apps only with background app control; if a step
  truly needs full-screen control, stop and ask in chat first; subagents never request
  it on their own.
- The orchestrator never edits the user's permission, security or keychain settings;
  the user performs or approves those steps.
- Large downloads and installs are asked first.
- Leave no background processes or wait loops behind.

## 9. Git, pushes and outward actions

- **Never push without the user.** Pushing, posting, publishing and uploading are
  outward-facing: confirm each unless the user said so for that action.
- Commit only original work; messages end with the attribution line; stage named paths
  only ([parallel_git.md](parallel_git.md)).
- Never rewrite history, rename the committed assembler bodies, or delete another
  agent's branch or worktree without the user asking.

## 10. A strict `.gitignore`, kept ahead of the artifacts

Templates: [gitignore.decomp](../../templates/project/gitignore.decomp),
[gitignore.port](../../templates/project/gitignore.port).

Add patterns **proactively**, as soon as a new disc-derived artifact type appears. The
decomp's ignore file covered, in groups:

| Group | Patterns (generalize the names) |
|---|---|
| Disc image and trees | `*.iso`, `iso/`, `disc/`, `extract/`, audio dump folders, scratch dumps |
| Boot executable | every regional serial prefix (`SLUS_*`, `SLES_*`, `SCUS_*`, `SCES_*`, `SCPS_*`, `SLPS_*`, `SLPM_*`), `*.elf`; with an explicit un-ignore for the committed build config named after the serial |
| The disc's own filesystem names | the game's top-level files and folders (system config, data archives, module, movie, overlay, stream folders); with an un-ignore where a tool folder shares a name |
| Raw binaries | `*.bin`, `*.dat`, `*.irx`, movie container extensions, in both cases |
| Disassembly and target objects | the splitter's output folder, `expected/`, object files |
| Toolchain binaries | `*.exe`, the compiler folders, the runner, `tools/bin/` |
| Build output | `build/` (it holds the split original and compiled objects: all disc-derived), the relinked ELF folder |
| Generated assets | `assets/`, `data/`, texture/model folders, the project's own interchange formats |
| Third-party trees with tracked wrappers | ignore the vendored tree (`tools/permuter/*`, `tools/eegcc/*`, the decompiler) and un-ignore each of **our own** wrapper scripts by name, with a comment saying why |
| Local noise | virtualenv, caches, logs, OS files, personal files |

The port's ignore file adds: `assets/`, `data/`, build output, app bundles, IDE user
state, and the runtime-input symlinks that worktrees create.

Trap: a broad ignore (`*.bin`) can hide a file you meant to track, and an un-ignore can
expose one you did not. After editing the file, check `git status --ignored` on a
sample of each group.

## Sources

- decomp `CLAUDE.md` ("Hard rules", "Verification toolkit", "Temporary artifacts and cleanup")
- port `CLAUDE.md` ("Hard rules", "Fidelity rules", "Tests", "Temporary artifacts and cleanup")
- decomp `.claude/skills/orchestrator/SKILL.md` (section 5), decomp and port `.gitignore`
- decomp `docs/PS2_DECOMP_PLAYBOOK.md` (section 8)
- emulator fork (general fork; documentation only): `AGENTS.md` (its own top section: rules and doc table), `agent/docs/LEGAL.md`, `agent/docs/CONTRIBUTING.md`
- project memory: asm-bodies-decision, no-ps2recomp, sony-manuals-allowed (it replaced no-leaked-docs),
  prototype-findings-local-only, public-walkthrough, rm-absolute-paths-only,
  keep-all-recordings, stop-only-own-emulator, no-fullscreen-takeover,
  pcsx2-fork-debug-tool, pcsx2-original-capture, pcsx2-software-renderer-for-captures,
  pcsx2-audio-recording-for-comparisons, orchestrator-authority, vu0-inline-asm-approved,
  guided-run-rules, port-two-profiles, area-start-switch
