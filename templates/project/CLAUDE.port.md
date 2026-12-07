<!--
TEMPLATE: project instructions for the NATIVE PORT repository of a new PS2 game.
Derived from the Extermination port's CLAUDE.md (as rewritten after its first version's
feature claims turned out largely unverified).

How to use
1. Copy to <port repo>/CLAUDE.md. Replace every <PLACEHOLDER>. Delete these comments.
2. Get the user's answers to the day-one questions first
   (knowledge/agents/memory_lessons.md, section 6). Lines marked DECIDE depend on them.
3. Rules and pointers only. Feature claims belong in docs/FIDELITY_FEATURES.md with their
   evidence, never here: the previous project's first port CLAUDE.md grew to ~500 lines of
   claims and had to be thrown away.
-->

# CLAUDE.md — <GAME> native port

Persistent project instructions. Load every session.

## What this is

The **native source-port** companion to the <GAME> (PS2, <SERIAL>) matching
decompilation (sibling repo `../<DECOMP REPO>/`). The decomp recovers the game's logic as
C; this repo turns it into a real native executable for **<PLATFORMS>** — no PS2
emulation, no ISO at run time. The PS2 GPU path (VU1 microcode + GS rasterizer) is
**reimplemented**.

**Current goal (user, <DATE>):** <THE FIRST PROVABLE GOAL, e.g. the first level, from New
Game to its exit, must behave and look exactly like the original>. Work outside that scope
waits until the user moves the goal.

## Two profiles (user, <DATE>)

<!-- DECIDE with the user before any rendering work: the two-profile rule, how the
     Original profile presents fields, which hardware timings become switches. -->

The finished port ships an **Original** profile and an **Enhanced** profile, built from
one codebase (full rules: `docs/PORT_PROFILES.md`).

- **Original** is the default and the only thing fidelity work measures: the exact GS
  framebuffer, shown at <ASPECT> with no smoothing and no CRT simulation; GS-exact
  colours; the original's logic and controls.
- **The original code is the oracle; hardware timing is not reproduced.** Reproduce
  exactly what the game's code does, including the <FIELD RATE> tick its logic counts.
  Timing that comes from PS2 hardware rather than the code is not reproduced by default:
  the disc drive answers at host speed, the PS2's slowdowns are not emulated, and there
  is no CRT/scanline/interlace simulation. Measured hardware timings may become optional
  switches, off by default.
- **Launcher options:** `docs/LAUNCHER_OPTIONS.md` is the registry of every option (with
  its Original value) and of the decisions the user still has to review; add to it
  whenever an option is decided, built or found.
- **Fidelity features list:** `docs/FIDELITY_FEATURES.md` is the public, evidence-backed
  list of what the port reproduces. When a step makes a player-facing behaviour provably
  original (oracle or capture), add or update its entry with the evidence and status in
  the same commit; never overclaim.
- **Enhanced** is the user's improvements (resolution, filtering, widescreen, frame rate,
  QoL, controls, restored cut content from the decomp's `docs/CURIOSITIES.md`, disc-sourced
  only). Every item is a switch whose Original value reproduces the Original profile.
  Gameplay changes are patches applied on top of the verified translation, never rewrites
  of it.
- Enhancement work waits until fidelity work is done, unless the user asks for a specific
  item.
- <FUTURE TARGETS THAT CONSTRAIN ARCHITECTURE NOW, e.g. keep game logic separable from
  platform code so it could be compiled for the console>

## The PS2 recomp library

`<PATH TO LIBRARY>` holds what earlier PS2 ports taught (port architecture, fidelity
method, the exact GS model, EE floats, SPU2, platform layers): look there before
investigating from scratch (start at its `INDEX.md`; open only the doc you need). This
repo's `runtime/` and several `tools/` folders were copied from it and are now ours to
adapt. A lesson from port work that would help a *different* game gets one line in the
decomp's `docs/LIBRARY_INBOX.md`; the decomp's CLAUDE.md has the rules. What this game
confirms or overturns in the library, and which library tools ran first time here, goes
in the library's `knowledge/lessons/second_project_log.md` as it happens.

## Hard rules (non-negotiable)

- <DEPENDENCY POLICY. Extermination's: "Clean-room, zero third-party dependencies.
  Windowing and rendering are written by us, directly on each OS's native APIs. Do NOT add
  windowing/rendering libraries, and do not copy code from emulators — their licenses and
  IP would entangle the project. Every line here is our own original code.">
  <!-- DECIDE: the policy and the intended release license. -->
- **Never commit, upload, or redistribute disc-derived material** — no ISO, boot ELF,
  extracted assets, original code/data, disassembly. Assets are generated locally from the
  user's own disc into ignored `assets/` / `data/` / `build/`. Scan every staged diff for
  data blobs before committing.
- **No disassembly in code comments or docs.** A translation cites original addresses and
  says what the code does (in words or C-like expressions over named fields); it never
  reproduces the instruction stream. Run `python3 tools/agents/check_no_disassembly.py --staged`
  in the leak scan before every commit.
- **Stay isolated from the user's other code/repos.** The only permitted cross-repo
  relationship is the sibling decomp.
- **Hardware models** come from documentation (console SDK manuals included: cite the
  manual and section) plus conformance measurements made in the emulator, never from emulator
  source (the debugging fork is a separate tool: its emulator is GPL-3, and an agent that
  reads that source writes no port code; its `agent/` folder, docs and Python client, is
  MIT and may be read and called).
- Never edit or commit the user's own uncommitted files (currently: <LIST>).
- Never push without the user.

## Fidelity rules

- **A label is not evidence.** Comments/docs saying DECODED/VERIFIED/original are claims.
  Behavior counts as original only when an original-instruction oracle or an original
  capture exercises it. Read the original function (decomp C, and the split original for
  near-misses, locally) before trusting or writing anything.
- Never invent behavior, constants, UI, or content. Missing original workers **fault**
  (fail-stop) rather than silently succeed or substitute a stand-in.
- When removing a fabrication whose original replacement is not ready, leave the thing
  inert/static (not a new invention) and name the original function + the roadmap item
  that will replace it.
- Unfinished original modules stay built-and-tested but unwired (or gated off) until all
  their original workers are bound; never ship a live path that degrades play relative to
  what it replaces.
- Each native stage names the original address it stands in for.

## Where the state lives (read at session start)

- <THE AUDIT / ROADMAP DOC FOR THE CURRENT GOAL>
- <THE ORIGINAL'S FRAME ORDER DOC> — the original's per-frame call order, measured.
- Per-subsystem docs in `docs/`; per-area docs `docs/<AREA>_PORT.md`.
- `docs/WHOLE_GAME_CENSUS.md` (or the per-level census) — every original function the
  game can reach, whether a kept recording ran it, and whether the port translates or
  binds it. Regenerate with its tool.
- `docs/FINISH_LINE.md` — near the end: everything a player can reach that no kept
  recording proved or that still fail-stops, prioritized.
- The decomp's `docs/HANDOFF.md` is the cross-repo entry point; its `docs/INDEX.md` says
  which doc answers what. Coordination: the decomp's project skill `orchestrator`.

Keep these current in the same session as the work.

## Architecture

```
src/
  <platform contract headers>     windowing + input, graphics, audio contracts
  game/                           translations of original owners and the frame machine
  platform/<os>/                  native windowing per OS
  gfx/<api>/                      native renderer per API
  audio/<os>/                     native audio output per OS
```
Layering: game code talks only to the contracts; the platform layer never touches a GPU
API directly from game code. <FILL IN AS THE STRUCTURE EMERGES; KEEP IT SHORT>

## Verification

- **Original-instruction reference tests** (`tools/test_*_reference.py`, run via
  `make test-*`): an interpreter executes the ORIGINAL code over captured original RAM
  and compares every written field and worker call with the native module. This is the
  primary evidence.
- **Sanitizer fixtures** with real exported assets.
- **Original runtime:** the decomp's emulator driver (exact one-frame stepping, pad input,
  memory reads, snapshots), under the decomp's run lock (`[emulator] run_lock` there;
  port-side tools that start the emulator use that same path, and the same keep root,
  `[emulator] keep_root`: recordings are written there and never deleted by a tool). A
  recording is replayed under the timing model its metadata names.
- **Live run:** <THE QUICK CONTROL TEST AND ITS EXPECTED NUMBER>; the level smoke; frame
  order compared against the original traces.
- Build with `<FAST INCREMENTAL BUILD COMMAND>` (zero warnings). Parallel agents work in
  their own worktree (`git worktree add -b <lane> ../<port>-<lane> main`, then
  `python3 tools/agents/worktree_link.py` there); a private build in a shared checkout uses its
  own output paths. Before committing, build the staged index in isolation
  (`git checkout-index -a --prefix=<scratch>/` and build there).

## Tests

**Scope.** Tests cover <THE CURRENT GOAL'S SCOPE>. A test that encodes non-original
behavior is deleted, not adjusted to keep passing.

**Speed.** A default `make test-*` run should finish in about 10 seconds or less. Use
representative cases plus the boundary cases in the default run; put exhaustive sweeps
behind `<FULL-MODE VARIABLE>=1` and run them only when the module or its original
function changes. Long smokes and full sweeps run only at milestones.
<!-- DECIDE: confirm "no long tests by default" with the user. -->

**Sweep.** `python3 tools/testing/test_sweep.py` runs every reference test in quick mode, takes
the shared lock (one sweep at a time across worktrees), and exits 1 only for failures not
listed in `tests/sweep_baseline.json` (each known failure carries a reason and an owner).
Run it at merges.

**Asset freshness.** The sweep ends with a warning listing installed assets whose
exporter changed since they were made. Re-export a flagged step in a worktree copy,
check it, then move the files over main's.

**Quiet output.** Every `make test-*` target prints a compact summary through
`tools/testing/quiet.py` (one PASS/FAIL line per check, the log path, the first failing detail).
`PS2_VERBOSE=1` (or `V=1`) prints everything.

**No windows.** Automated runs must never put a window in front of the user. The app is
headless automatically whenever a test/capture/trace variable is set. Launch the emulator
only through the driver (hidden by default); never leave an emulator running.

**Retiring tests.** Delete a test (its file, make target, and doc mentions) when:
1. the user asks to remove it;
2. it covers content outside the current scope, or a mechanism no longer on the live path;
3. it encodes behavior shown to be non-original;
4. a stricter test of the same behavior supersedes it;
5. its module is certified — the translation passed a full original-instruction sweep,
   the underlying decomp function is byte-matched, and it is wired and exercised by the
   level smoke: then shrink the default run to a smoke sample and keep the exhaustive
   sweep only behind the full-mode variable.
Never retire a test to make a change pass. Record every retirement in the commit message
and the relevant doc.

## Temporary artifacts and cleanup

- **Where.** Screenshots, captures, traces, emulator snapshots and scratch builds go under
  ignored `build/<task>/` (or the session scratchpad) — never the repo root, `docs/`, or
  `src/`.
- **Never delete:** the decomp's reference folder (original captures and save states =
  oracle inputs), `assets/` (regenerable but slow), and receipts a committed doc cites.
- **Never delete a recording:** <RECORDING FOLDERS IN BOTH REPOS>.
- Deletions: absolute literal paths, no wildcards; `tools/agents/safe_remove.py` for many files.
- **Checkpoints.** (1) Before a work package's final commit. (2) At session end: remove
  scratch trees, private lane builds, stray files in repo roots, and any running emulator.
  (3) Whenever `build/` exceeds ~<N> GB, or artifacts are older than 7 days and
  unreferenced.
- **Screenshot comparisons** keep only the latest before/after pair per topic.
- Clean only generated artifacts; never user files.

## Build

- <PER-PLATFORM BUILD COMMANDS; no external tools beyond the platform compiler and system
  frameworks, if that is the policy>
- Assets: each subsystem doc names its exporter (they read the user's own disc/ELF and
  write ignored assets). Any app bundle that embeds the user's disc data is never shared
  or committed. One command makes every file the game opens from the disc alone:
  `python3 tools/setup_assets.py --disc <iso>` (the generated recipe of
  `tools/build_asset_recipe.py`; regenerate it when the step map changes). An exporter
  must keep working without captures: a capture may verify (checks run over recorded
  captures only), never feed bytes (library `knowledge/assets/disc_only_assets.md`).
