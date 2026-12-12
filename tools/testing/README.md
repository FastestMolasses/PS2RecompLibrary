# tools/testing: test infrastructure, claim audits and censuses

Use this when you set up the test loop of a port (quick/full selection, quiet output,
a sweep with a baseline), when you need to audit what the code *claims* against what
was proven, or when you need a measurable definition of "done" (a census).
Policy: [knowledge/recomp/tests_and_sweeps.md](../../knowledge/recomp/tests_and_sweeps.md),
[knowledge/recomp/census_and_completion.md](../../knowledge/recomp/census_and_completion.md),
[knowledge/recomp/fidelity_method.md](../../knowledge/recomp/fidelity_method.md).

## Files

| File | Purpose | Status | Inputs | What to adapt |
|---|---|---|---|---|
| `reference_mode.py` | Quick/full case selection (`select`, `pick`, `cover`), forked `parallel_map` (default worker count `default_jobs()`: min(8, cores-2) lowered to the cores the last minute's load leaves idle, never below 2; results never depend on it), the one-line `banner` | generic | env `PS2_TEST_FULL` / `EM_TEST_FULL`, `PS2_TEST_JOBS` / `EM_TEST_JOBS` | Delete or rewrite `in_scope_beat` (an Extermination scope filter) |
| `quiet.py`, `quiet_shell` | Run a command, print one line per PASS/FAIL check, warnings, a footer with the log path; on failure the first failing detail and the last 12 lines. Exit code unchanged | generic | none (`V=1` prints all) | Makefile: `test-%: SHELL = $(CURDIR)/tools/quiet_shell` |
| `test_sweep.py` | Run every reference test in quick mode in parallel, classify PASS / FAIL / TIMEOUT / BUILD, compare with a baseline of known failures (each with reason + owner), exit 1 only for new failures, re-run failures once serially, one sweep at a time across worktrees (lock in the git common dir), optional `serial_prefixes`: job-name prefixes whose jobs share a build directory and never run at once | needs-config (untested on a second game) | `[tool.test_sweep]` | See "Config" |
| `audit_claims.py` | Extract every confidence claim (DECODED / VERIFIED / ...) from the port's comments and bucket it: CHECKABLE (cites a function whose C exists), UNGROUNDED (cites a stub or nothing), DATA | needs-config | `[tool.audit_claims]`, the decomp's `src/` and symbol list | `decomp_status()` markers, regexes |
| `level_oracle_audit.py` | Run a fixed inventory of oracle suites serially in a clean environment and write a *receipt* per suite: mode, exit code, time, and a SHA-256 over the suite's whole local dependency closure (Python imports, named C sources, transitive headers). A changed dependency invalidates the receipt | needs-config | `[tool.level_oracle_audit]` | Suite list, source regex/dirs, env |
| `unfilled_slots.py` | Static finder for hidden fail-stops: asks clang for the AST of every built source and lists worker slots (`w_<address>` fields, and optionally every function-pointer field) that some code reads and no initializer or store fills; each must be in a ledger with a verdict (`dead:` / `boundary:` + evidence) | needs-config (untested on a second game; not run for this library: it invokes `make` and clang over a whole port) | `[tool.unfilled_slots]`, the port's Makefile, clang | Makefile variable, include dirs, ledgers |
| `level_readiness.py` | Join route censuses, ledgers, source definitions and current receipts into a per-level status map (live / verified / unverified / missing / boundary) | reference | Extermination docs + census JSONs | Tables and file names; keep the evidence rules |
| `reference_root.py` | One switch (`EM_REFERENCE`) choosing which recording set every test compares with | reference | Extermination layout | Keep the idea, replace the paths |
| `examples/test_norender_equal.py` | Proof that a speed switch (skip the picture-only work) changes no game state: same input twice, per-frame state digests and logs compared | reference | Extermination port | Your binary and switches |
| `examples/mutate_bounded_example.py` | A fixed 40-mutant sweep with a time bound per mutant and JSON results | reference | one Extermination module | Your mutant list |
| `openlog/openlog.py`, `openlog/openlog.c` | Which files a whole run of the port really opens: builds a small open()/openat()/fopen() logger (DYLD interposition on macOS, LD_PRELOAD on Linux), runs a command under it (variables `OPENLOG_FILE` / `OPENLOG_PREFIX`, no project prefix; refuses a macOS system program, which strips DYLD_*), and turns the log into a sorted required-file list (successful opens only) for `../assets/pipeline/setup_assets.py` | generic (new for the library; `tests/test_openlog.py`: the list step everywhere, a live interposed run on macOS arm64; Linux untested; no Windows) | a command that plays the game (a whole recorded playthrough), a host C compiler | nothing |
| `census/route_census.py` | Dynamic census of a route: a one-shot breakpoint on every function entry, re-armed per route label; two-pass determinism check; per-label and union reports; per-level deltas | reference (needs the project's route capture and emulator session modules) | emulator, route captures | Reuse the core; rewrite the route |
| `census/game_census.py` | Whole-game census: static reachability (calls, tail jumps, code-built address constants, data words equal to entries) + dynamic coverage of every kept recording (count probes) + port coverage (naming rule, binding constants, ledgers) + report with classes P / A / B / C / D | reference | ELF, overlays, recordings, port tree | Constants, overlay list, ledgers, boundary ranges |
| `census/cut_content_census.py`, `census/test_cut_content_census.py` | Static census of content the code never reaches (records paired with the only code paths that request them); a small constant-argument tracer with synthetic unit tests | reference | Extermination data layouts | The pairing rules |

Checked for this library: every Python file parses (`python3 -m py_compile`);
`openlog` has its own tests (above).
`python3 -m unittest test_cut_content_census` (from `census/`, synthetic fixtures, no
game data) was run: 8 tests, OK. Nothing else was run (all need a project).

## How these fit together

- Every `tools/test_*_reference.py` uses `reference_mode` for its case selection and
  banner, so a default run is quick and says what ran.
- Make targets run through `quiet_shell`, so an agent (or a person) reads a dozen
  lines instead of a megabyte; the full log is always on disk.
- `test_sweep.py` runs them all at merges and reports only *new* rot against
  `tests/sweep_baseline.json`.
- `level_oracle_audit.py` turns "the suite passed once" into a receipt that expires
  when any dependency changes; `level_readiness.py` and the censuses consume receipts
  and ledgers, never labels.
- `audit_claims.py` is the inverse view: it starts from what the code *says* is
  verified and checks whether that could even be true.
- The censuses define the denominator: which original functions a route (or the whole
  game) can reach. The ledgers written from them (one row per function, one status
  word) are what "done" is measured by.

## Config

```toml
[tool.test_sweep]
pattern  = "tools/test_*_reference.py"
baseline = "tests/sweep_baseline.json"
after    = ["python3", "tools/asset_freshness.py"]          # optional, warning only
serial_prefixes = ["make:smoke"]                            # optional: job-name prefixes that never run at once (shared build dir)
[tool.test_sweep.env]
EM_HEADLESS = "1"                                           # your project's "no window" switch
[tool.test_sweep.args]
level14_shared_player = [[":closure", ["--suite", "closure"]], [":ladder", ["--suite", "ladder"]]]
[tool.test_sweep.fixtures]
unfilled_slots = "tools/unfilled_slots.py"
[tool.test_sweep.commands]
player_pose_live = ["make", "-s", "-j8", "INC=1", "test-first-control-reference"]
[tool.test_sweep.skip]
camera = "needs a local capture the repo cannot ship"
[tool.test_sweep.timeouts]
area11_sfx = 900

[tool.audit_claims]
port_root   = "../my-port"        # scanned: <port_root>/src/**/*.c|h
decomp_root = "."                 # <decomp_root>/src/<symbol>.c and config/symbol_addrs.txt
# stamp     = "2026-07-31"        # optional: the marker THIS round writes into audited comments.
                                  # Default: today's date. A stale value here counts an old
                                  # round as "already audited" for ever; prefer --stamp.

[tool.unfilled_slots]
port_root      = "../my-port"
make_variable  = "SRC"            # the Makefile variable that lists the built sources
include_dirs   = ["src"]
ledger         = "tools/unfilled_slots.json"
pointer_ledger = "tools/unfilled_pointers.json"

[tool.level_oracle_audit]
suites       = ["area01_overlay", "area01_math"]
evidence     = "docs/LEVEL_ORACLE_EVIDENCE.json"
source_regex = '\bem_\w+\.c\b'
source_dirs  = ["src/game", "src"]
env_prefix   = "EM_"
```

(The values shown are Extermination's, as an example.)

## Emulator fork client (2026-12-05)

`census/game_census.py`'s dynamic part follows the general fork's client 23474dc19 (fork version 0.8.0). Not run against an emulator.
It replays kept takes through `record_original_play` / `record_guided_run`: under each
take's recorded timing model, with every pad slot, and with the project's keep root.
`census/route_census.py` reaches the fork only through `route_capture.py`.
