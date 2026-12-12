# Tests and sweeps: policy and tooling for a port's test loop

Use this when you set up testing for a native port, when test runs get slow or noisy,
when deciding whether a test may be deleted, or when a speed switch needs a proof that
it changes nothing. Tools: [tools/testing](../../tools/testing/README.md),
[tools/oracle](../../tools/oracle/README.md).

Everything here is **project convention** from the Extermination port; numbers are
measurements recorded in its docs.

## 1. What each kind of test is for

| Kind | What it compares | Proves fidelity? | Cost (example) |
|---|---|---|---|
| Original-instruction reference test (`tools/test_*_reference.py`) | Native function vs the original instructions: fields, calls, scratchpad, bits | Yes, for the function ([original_instruction_oracle.md](original_instruction_oracle.md)) | 2-10 s quick |
| Sanitizer fixture (`tests/*.c`, ASan/UBSan, `-Werror`) | The module's own contract over real exported assets: memory safety, refusals, fail-stops | No (it counts for nothing in the census) | < 1 s each |
| Live control check | The real binary, headless, from New Game to first control, a fixed number of input ticks, an exact travelled distance | Wiring of the startup path | ~11 s |
| Level smoke | The real binary plays a level headless along the recorded route; each phase checked in process and, by replaying the run's tick log, **row for row against the original captures** | Yes, for the live path that the route takes | 72 s default, minutes full |
| Frame-order comparison | Per-frame call order of the live binary vs the original's traces, with an (empty) allow list | Order, not values | seconds |
| `rand()` order comparison | (caller, generator state) per call vs a per-call capture of the original | Exactness of everything random | seconds |
| Take check | A whole recorded play (inputs) through the port, tick by tick against the recording | The widest live proof | ~160 ticks/s |
| Pixel / GS memory comparison | The drawn field vs the emulator's software-renderer GS memory | The picture | see [gs_conformance_method.md](../ps2/gs_conformance_method.md) |
| Equality guards (section 6) | The same run with a switch off and on | That an optimization changes no state | 2 runs |

## 2. Policy

### Scope

- Tests exist to prove the current goal (in the example: the first level and the path
  into it). Do not add tests for other content or for legacy mechanics.
- **A test that encodes non-original behaviour is deleted, not adjusted to keep
  passing.**

### Speed

- A default run of any test finishes in **about 10 seconds or less**. Keep every case
  class, every boundary and every captured-state comparison in it, plus a fixed-seed
  sample of the bulk. Exhaustive sweeps go behind one switch (`PS2_TEST_FULL=1`; the
  source project's name was `EM_TEST_FULL`), run only when the module or its original
  function changes.
- Where the decomp function is byte-matched and the translation passed a full sweep
  once, a small verified sample per run is enough.
- Every test prints one honest banner line: the mode and the counts that ran
  ("mode quick: 900 of 12,000 cases").
- **Per change**: build with zero warnings, the module's quick reference test, the live
  control check. **Not per change**: the level smoke, full sweeps. Those run after
  major milestones (a whole subsystem wired live). *User decision after long tests ate
  the sessions: "prioritize getting more work done".*

### No windows, nothing left running

- Automated runs never put a window in front of the user. The port goes headless
  automatically whenever a test / capture / trace variable is set; an explicit
  variable turns the window back on for watching.
- The emulator is launched only through the session driver (hidden) and never left
  running. Tell subagents this explicitly.
- *Cost*: constantly popping test windows were "super annoying" enough to trigger a
  full rewrite of the test policy.

### Retiring tests

Delete a test (file, make target, doc mentions) when:

1. the user asks;
2. it covers content outside the current scope or a mechanism no longer on the live
   path;
3. it encodes behaviour shown to be non-original;
4. a stricter test of the same behaviour supersedes it (an original-trace comparison,
   the level smoke covering it end to end);
5. its module is **certified**: the translation passed a full original-instruction
   sweep, the decomp function is byte-matched (or the translation matched the original
   through three consecutive sessions unchanged), and it is wired and exercised by the
   level smoke. Then shrink the default run to a smoke sample, keep the exhaustive
   sweep behind the full switch, and drop it entirely once the level smoke plus capture
   comparisons cover the behaviour.

Never retire a test to make a change pass. Record every retirement in the commit
message and the relevant doc.

### Honest test results

- A level-smoke phase whose original owners are not live reports **NOT-LIVE** and names
  the step it waits on. A NOT-LIVE line is not a pass: nothing past it has been
  verified. A NOT-LIVE phase that later phases need is "driven" and reported as such.
- The checker ends with one line naming every route beat and its state.
- Missing reference data is a **hard failure**, never a skip ("a missing recording is a
  hard failure"). A test that needs local data the repo cannot ship is listed as SKIP
  with its reason in the sweep config, visibly.
- A fixture that never activates must not time out into "no verdict": in the legacy
  suite most fixtures silently stopped engaging when the boot path changed and hit a
  70 s watchdog. Such suites are a regression tripwire at best (compare verdicts
  before/after on the same assets), never a fidelity certificate.

## 3. Quiet output

- Checks print up to a megabyte; a reader (an agent especially) pays for every
  character. Run every `make test-*` recipe through a wrapper that changes only what is
  **printed**: one line per PASS/FAIL check (cut to 130 characters, a repeated name
  once), compiler warnings, a footer with the verdict, exit code and log path; on
  failure the first failing detail and the last 12 lines. The command, its checks and
  its exit code are unchanged; the whole output goes to `build/quiet/<name>.log`.
- Makefile: `test-%: SHELL = $(CURDIR)/tools/quiet_shell`. `V=1` prints everything.
- Long drivers show the first three problems of a failed beat and write the rest to a
  file.

## 4. The sweep

`test_sweep.py` runs every reference test in quick mode at merges:

- 4 jobs, 120 s cap each; a table of measured longer caps for the few heavy tests
  (measure them under load, not on an idle machine).
- Classes: PASS, FAIL, TIMEOUT, **BUILD** (the bridge or C compile/link failed, so no
  assertion ran: a different problem from a failed comparison).
- **Baseline of known failures** (`tests/sweep_baseline.json`): `{name: {status,
  reason, owner}}`. Exit 1 only for *new* failures or a status that got worse. A
  baselined test that passes is reported FIXED (remove it). `--update-baseline`
  rewrites it and keeps reasons and owners.
- Failures outside the baseline are **re-run once serially**, so a shared-build race
  between parallel jobs is not reported as rot.
- A test whose make target writes a fresh log from the current binary is run through
  that target (`commands`), never against a stale log.
- **One sweep at a time across every worktree**: an exclusive lock file in the git
  common directory. *Cost*: two parallel sweeps (each test forking its own workers)
  drove the load to about 50 on a 10-core machine and turned passing tests into
  timeouts.
- The sweep ends with a warning-only freshness check of installed assets (which
  exported assets were made by an older exporter); never a failure.

## 5. Receipts

A pass is evidence only for the sources it ran on. `level_oracle_audit.py` writes, per
suite, the mode, exit code, time and a SHA-256 over the suite's dependency closure;
`--check` validates receipts without running anything; a changed dependency makes the
receipt stale ([census_and_completion.md](census_and_completion.md) section 8).

## 6. State-only checks and equality guards

When a check only needs game *state* (positions, vitals, random stream), drawing is
wasted time. A "no render" developer switch skips picture-only work (the vertex
programs' kernels, packet walks, shadow draws) while keeping every consume/reset a draw
performs.

- **It must be proven first** that no game-read state comes from the skipped path.
  The proof is itself a test: run the same input twice, switch off and on, and compare
  line by line (a) per-frame digests of every state block the game logic owns (render
  context storage, scene state, actor pool images, the random state, player, camera)
  and (b) the run's input/position log. Optionally run "off" twice first to show the
  digest is deterministic.
- *Measured*: identical over an 18,875-frame take, a 2,999-frame New Game run and
  three beats; the take check went from 102 s to 55 s wall (1.86x).
- Honour the switch only when headless and when nothing reads the picture.
- **State what it cannot see**: a draw fault is not detected under the switch.
- The same pattern guards a fast-forward start (a plain run and a fast-to-the-switch
  run agree on every state digest and every logged tick).
- Template: [tools/testing/examples/test_norender_equal.py](../../tools/testing/examples/test_norender_equal.py).

## 7. Determinism you must pin before row-for-row comparisons work

- **The random stream**: one generator, so call *order* decides every value. Record
  the original per call (frame, caller return address, state before the call); trace
  the port the same way; map both to (original function, state); compare call for
  call. Separate "deterministic callers" (fixed schedule: their per-frame skeleton must
  match exactly) from value-driven ones (timers drawn from earlier values diverge once
  the streams differ). *Finding*: the original's own order varied between two runs
  after about 689 calls in one scene, so know your reference's own nondeterminism.
- **Hardware timing in the reference**: loads and stream reads take recorded times in
  the reference. Comparisons replay the recorded per-read drive timing (a comparison
  aid) even though the shipped default answers at host speed.
- **Input latency**: an input recorded at frame f reaches the game's pad block some
  frames later; measure it once and apply it everywhere.
- **Which recording set**: one switch selects the reference set for every test; a set
  without a new recording is named with its reason; no silent fallback.
- **Trace precision**: a text trace printed to 5 decimals bounds what can be compared;
  prefer raw bits in traces from the start.

## 8. Sanitizer fixtures

- One small C file per module under `tests/`, built with `-std=c11 -O1 -g -Wall -Wextra
  -Werror -fsanitize=address,undefined` (and `-ffp-contract=off` when it touches
  floats), linked with only the module and its real dependencies, run by its make
  target.
- They check the module's contract: NULL outputs fault at the right address, refused
  calls leave outputs untouched, loaders reject malformed exports, capacity limits.
  They restate values that the oracle measured against the original (the fixture is not
  the evidence for them) and run every entry point over a random sweep so the
  sanitizers see undefined behaviour.
- They use real locally exported assets where the module reads them; they never embed
  original data.
- Bridges (`tests/*_bridge.c`) expose internals of a module to a Python reference
  test; they are part of that test, not fixtures.

## 8b. Test-process lessons (2026-12)

- **Asset reference tests must not need a capture-built tree:** derive the capture facts in the
  test from the captures it loads and pin a digest of them, or it fails on the assets players
  actually get. A freshness code hash must not include the checkout's folder name; hash only the
  code a step reaches (a static import closure that follows lazy imports flagged ~4x too many
  steps). A native builder that only writes leaves orphans over an older tree: install into a
  fresh folder or sweep orphans.
- **Quick-mode case selection can silently drop new cases:** run a mutant. A test that classifies
  every `getenv`'d debug variable needs an entry for each new one. Size instruction-coverage
  checks by symbol sizes, not the object's .text (alignment padding). A dwell/review list goes
  stale whenever lanes add since-boot clocks: check the oldest commit before bisecting.
- **Serialize target families that share a build directory** (config key `serial_prefixes` in the
  library sweep) and lower the default job count to the cores the last minute's load leaves idle.
- **Bisect a sweep failure** with `git bisect run --first-parent` over the merges and a script
  that extracts only the disputed count; a failure filed under the last lane to touch the area
  was another lane's. Bisecting across tool changes: build old commits in a separate worktree with
  current assets and cards symlinked, and confirm the checkout really moved (a plain checkout
  silently aborts when copied tool files are in the way).
- **Before acting on a failure list that has stood for weeks,** check whether it ever passed.
- **A run with a private patched build beside a long regression** needs a second worktree that
  symlinks the assets and start saves; a scouting run must never write into a kept capture's
  folder.

## 9. Build hygiene the tests depend on

- Zero warnings; `-ffp-contract=off` everywhere (no fused multiply-add).
- An incremental per-object build (0.3-0.5 s after an edit) keeps "build + quick test"
  under the 10 s budget.
- Parallel agents work in their own worktrees; a private build in a shared checkout
  uses its own binary and object directories.
- Before committing: build the staged index in isolation (export the index to a
  scratch tree and build there), then run the leak scans.

## 10. Temporary artifacts

- Everything a test writes goes under ignored `build/<task>/`, one folder per task.
- **Never delete oracle inputs** (original captures, save states) or recordings.
- Keep only the latest before/after pair per comparison topic; clean intermediates at
  work-package end and session end. (Full cleanup rules: `knowledge/agents/`.)

## 11. Checklist for a new project

1. Copy `reference_mode.py`, `quiet.py`, `quiet_shell`, `test_sweep.py`; add the
   `[tool.test_sweep]` table and an empty baseline.
2. Write the policy (sections 2-4) into the port's standing instructions.
3. Make the binary headless under every test variable from the first test.
4. Add the live control check as soon as New Game reaches control.
5. Record `rand()` per call and the frame order of the original early; they are the
   cheapest whole-game exactness checks.
6. Build the level smoke around the recorded route; make NOT-LIVE loud.
7. Add equality guards before trusting any speed switch.

## Sources

- extermination-port: `CLAUDE.md` ("Tests", "Verification", "Temporary artifacts"),
  `Makefile` (quiet shell, sanitizer targets, `test-norender-equal`, `test-fast-from`),
  `tools/test_sweep.py`, `tools/quiet.py`, `tools/reference_mode.py`, `tools/reference_root.py`,
  `tools/level_oracle_audit.py`, `tools/test_norender_equal.py`, `docs/LEVEL_SMOKE.md`
  (method, NOT-LIVE), `docs/RAND_ORDER.md`, `docs/ORIGINAL_FRAME_ORDER.md` ("How it was
  measured"), `docs/LEVEL_ORACLE_AUDIT.md`.
- Extermination (decomp): `CLAUDE.md` ("Tests", "Temporary artifacts and cleanup"),
  `docs/PIPELINE_PERF.md` (timings table, P3).
- Project memory: `tests-headless-short-first-level.md`, `no-long-tests-by-default.md`,
  `legacy-suite-needs-skip-startup.md`, `mutation-sweeps-bounded.md`.
- Decomp inbox 2026-12-07/08 `asset-tests`, `fin-caps3`, `fin-caps1`, `gs-model7`, `baseline-zero`.
