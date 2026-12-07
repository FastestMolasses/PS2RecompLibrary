# Running the library on macOS, Linux and Windows

Use this when you develop on a machine other than the one the library was made on, or
before you trust a tool on a new host. Three levels of evidence appear below, and they
are not interchangeable:

- **used**: run for real work on macOS (Apple Silicon), where the first project lived;
- **CI**: run on every push by `.github/workflows/ci.yml` on `ubuntu-latest`,
  `macos-latest` and `windows-latest`, each with Python 3.11 and the current stable.
  CI has no period compiler, no disc and no emulator, so it proves the library's own
  helpers, the scaffold, and the bundled unit tests that work on synthetic data;
- **untested**: never run there. Everything that needs a compiler toolchain, a disc
  image or the emulator is untested on Linux and Windows, whatever "expected" suggests.

Fix the library copy when one fails (skill `ps2-library-contribute`), and change the
row.

## What CI proves on all three systems (first green run 2026-12-05)

| Step | What runs | Linux | Windows | macOS |
|---|---|---|---|---|
| `tools/selfcheck.py` | links, syntax of every Python file **under Python 3.11**, headers, READMEs, forbidden types, personal data, listings, index, paths | pass | pass | pass |
| `python -m unittest discover -s tests` | `new_project`, `install_skills`, `sync_sources` (against throwaway git repositories), `selfcheck`, the `ps2project` loader, `pin_target` (synthetic ELF and ISO), `doctor`, `build_index` | pass | pass | pass |
| `tests/scaffold_smoke.py`: scaffold | a decomp (with `--library-access`) and a port project created, names filled, config parses, refusal and `--force` behave | pass | pass | pass |
| same: bundled tests in the decomp project | `tools/agents/check_no_disassembly.py --self-test`; `tools/decomp` `test_reloc_normalize`, `test_tu_static`, `test_objdiff_config`; `tools/match/test_integrate_nearmiss.py`; `tools/assets/test_clut_layout.py`; the `tools/repack` suite (142 tests, the disc-gated ones skipped); `tools/testing/census/test_cut_content_census.py`; `tools/emulator/test_pcsx2_session_fork.py` (its offline part) | pass | pass, with two exceptions below | pass |
| same: `tools/decomp/test_build_audit.py` | the build-folder audit | pass | **skipped: POSIX-only** (below) | pass |
| same: bundled tests in the port project | `tools/oracle/selftest_ee_core.py`; `tools/audio/test_spu2_output_compare_unit.py`; `tools/eefloat/test_vu_host_lanes.py` (compiles `runtime/eefloat` with the runner's C compiler and compares 587,909 lane operations) | pass | pass | pass |
| same: `tools/install_skills.py` | link, remove, copy, refresh, remove | pass (links) | pass (the runner may create links; a machine without that right copies) | pass (links) |
| `tools/sync_sources.py status` with no source configured | explains where to configure, exit 0 | pass | pass | pass |

What the first CI runs found and fixed (each is now a regression test or a CI step):

- **Python 3.11:** one tool used a backslash inside an f-string expression, which only
  Python 3.12+ accepts (`tools/iop/record_drive_replay_guided.py`). The library says
  3.11; CI now compiles every file under 3.11.
- **Windows, file names:** the leak guard's self-test created files whose names hold a
  tab, a quote and a colon. Those cases are skipped on Windows.
- **Windows, path separators:** three `tools/repack` modules compared or hashed
  tree-relative names built with the host separator (the loose-tree check, the
  source-build digest and manifest). They now use `/` on every host, so manifests and
  digests are the same on all three systems.
- **Windows, POSIX-only code:** `tools/decomp/build_audit.py` needs `O_DIRECTORY`,
  `O_NOFOLLOW` and directory file descriptors; it now says so and exits instead of
  failing on a missing constant. One `tools/repack` test runs compile command strings
  through a POSIX shell and is skipped on Windows (those commands run in the Linux
  container).
- **Every host:** `tools/decomp/test_objdiff_config.py` failed in every *scaffolded*
  project because it inherited the project's `strict = true`; a `.gitattributes` keeps
  line endings LF on a Windows checkout.
- **Windows, text encoding:** the smoke starts bundled tools with `PYTHONUTF8=1`. Many
  copied tools open and print UTF-8 text without naming the encoding; on a Windows
  console with a legacy code page that fails. **Set `PYTHONUTF8=1` on Windows** (Python
  3.15 makes it the default). The library's own helpers are tested without it.

## The emulator fork: prove the install before a game (fork 0.11.0)

*Tool behaviour (the fork's `agent/docs/TESTS.md`, `SETUP.md`).* After building the fork
and pointing it at your own BIOS, run its tests before any game work, in this order;
each prints `[PASS]` lines and exits 0:

1. the emulator-free tests (`agent/tests/test_offline.py`, `test_sessions.py`,
   `test_cleanup.py`, `test_client.py`): the Python side works on this host (these are
   what the fork's CI runs on Linux, macOS and Windows);
2. `agent/tests/test_bios.py` and `test_mcp.py`: the build boots your BIOS hidden and
   every debugging feature answers;
3. `agent/tests/test_game.py`, `test_step.py`, `test_restore.py`, `test_observer.py`,
   `test_discover.py`, `test_exactness.py`, `test_regen.py` with **no** `--iso` and no
   profile, and `test_moments.py` (the BIOS from power-on): they run on the fork's own
   generated test program (no game needed, a BIOS still is) and prove tick stepping,
   exact save/load (also at awkward moments and in a fresh process), replay, observation
   without observer effect, profile discovery and boot-rooted recordings on *your*
   machine. What that program cannot show (it never reads the
   pad, makes no sound, has no disc or IOP work) the same tests show with your game and
   profile afterwards.

4. the library's own driver on a BIOS boot, from the project:
   `python3 tools/emulator/test_pcsx2_session_fork.py --bios --fork <the fork's checkout>`
   (with `PCSX2_AGENT_BIOS_DIR`, and the project's run lock as `PCSX2_AGENT_LOCK`). It
   needs no game and prints `SKIPPED` with the reason when the fork, a build or the BIOS
   folder is missing. Passed on macOS against fork 0.11.0; POSIX only.

On Linux or Windows steps 2 to 4 would be the first run of the emulator with this layer
on that system: record the result in the table below and tell the fork (its docs ask for
an issue on the fork's repository).

## Requirements on every host

- Python 3.11 or newer (`tomllib`), `git` on PATH. No third-party Python package is
  needed by the library's own helpers (`tools/common`, `selfcheck.py`,
  `new_project.py`, `install_skills.py`, `sync_sources.py`, `doctor.py`,
  `build_index.py`). `python3 tools/doctor.py` reports what a machine has.
- On Windows set `PYTHONUTF8=1` for the copied tools (see above).
- Tool folders have their own needs, listed in each README: splat and its
  dependencies for the decomp pipeline, `pycdlib` for one ISO test, `zstandard` for
  emulator save states, `ffmpeg` for the video tools, a C compiler for native tests.

## What depends on the host

| Area | macOS (used) | Linux | Windows |
|---|---|---|---|
| Docs, templates, skills | yes | yes (CI: selfcheck) | yes (CI: selfcheck) |
| `tools/common` (loader, `pin_target.py`), `selfcheck.py`, `new_project.py`, `sync_sources.py`, `doctor.py`, `build_index.py` | yes | **CI: pass** (unit tests and the scaffold smoke, Python 3.11 and current) | **CI: pass**, same |
| `install_skills.py` | links | **CI: pass**, links | **CI: pass** on a runner allowed to create links; without Developer Mode or an elevated shell it copies and says so (that branch is not exercised by CI) |
| Period compilers (`tools/decomp`, `tools/match`, `tools/overlay`): **untested off macOS** | in a Linux container: arm64 image, x86 tools under qemu user mode + wibo | natively on x86-64 Linux with wibo, or the same container; an x86-64 image needs no qemu for the 32-bit tools **(never built that way)** | through WSL2 or Docker Desktop with the Linux setup; CodeWarrior is a Windows program and could run natively without wibo **(never tried; the build scripts assume the wibo runner)** |
| Container runtime | Apple `container` or Docker | Docker / Podman | Docker Desktop (WSL2) |
| objdiff | native arm64 build | native build | native build |
| `tools/agents/shared_lock.py` | `fcntl` | `fcntl` (untested: no CI test takes the lock) | `msvcrt` branch, written but never run |
| `tools/testing/test_sweep.py` | yes | untested | no: takes its lock with `fcntl` directly; route it through `shared_lock.py` |
| `tools/testing/reference_mode.py` parallel map | fork workers | fork workers (untested) | no `fork`: set `EM_TEST_JOBS=1` (serial) until a spawn-safe path is written |
| `tools/agents/worktree_link.py` and tests that create symlinks | yes | untested | needs the symlink privilege (untested) |
| `tools/decomp/build_audit.py` | yes | **CI: pass** (its 21 tests) | **no: POSIX-only** (directory file descriptors, `O_NOFOLLOW`); it exits with a message. Use WSL |
| Bundled unit tests on synthetic data (`tools/decomp`, `tools/match`, `tools/assets`, `tools/repack`, `tools/testing/census`, `tools/oracle`, `tools/audio`, `tools/emulator` offline part, the leak guard's self-test) | yes | **CI: pass** | **CI: pass** with `PYTHONUTF8=1`; one shell-command test and three file-name cases skipped |
| Disc-only asset setup (`tools/assets/pipeline/setup_assets.py`, `build_asset_recipe.py`), IRX loader (`tools/iop/iop_disc_image.py`) | the first project's originals ran on macOS arm64 (a whole 244-step recipe on empty checkouts); the library copies run in the library's tests | expected to pass in CI (`tests/test_asset_setup.py`, `tests/test_iop_disc_image.py`: synthetic ISO, recipe and IRX modules); first CI result to be recorded here | same; a link to the disc image falls back to a hard link (same volume) or asks for a copy |
| `tools/testing/openlog` (open() logger) | **run**: DYLD interposition, arm64 (`tests/test_openlog.py` live case) | LD_PRELOAD path written, **never compiled or run** (the live test is skipped off macOS; the list step runs in CI) | **no**: no interposer; the list step runs |
| `runtime/eefloat` headers with a host C compiler (`tools/eefloat/test_vu_host_lanes.py`) | yes (clang, arm64) | **CI: pass** (the runner's `cc`, x86-64) | **CI: pass** (the runner's GNU-style C compiler, x86-64); MSVC untested |
| Shell wrappers (`tools/match/permuter_wrappers/*.sh`, `templates/config/toolchain/*.sh`, `tools/testing/quiet_shell`) | yes | yes | run inside the container or WSL; they are POSIX shell |
| Workflow templates (`*.js` under `tools/match/workflows`, `tools/agents`) | yes | yes | yes (they are agent workflow scripts, not Node programs) |
| Emulator driver (`tools/emulator/pcsx2_session.py` and the recorders) | yes: the fork is an x86-64 build run under Rosetta, launched hidden. The drivers are adapted to the fork's client at 0.8.0 (commit 23474dc19: keep root, instance root from the client, profile check, timing model, busy/gone), record the 0.10.0 configuration fingerprint. **Run on macOS against the fork at 0.11.0, BIOS only**: the session driver's `test_pcsx2_session_fork.py --bios` passes (launch, run lock, keep root, fingerprint, vsync runs, an input log and its replay, a clean stop); nothing has run with a game since the adaptation, and the recorders not at all. The emulator-free checks pass in CI | **needs porting, less than before**: the hidden launch and the disc-image clone are the fork launcher's job, and it has a Linux path (never run, next row). Still macOS-only in our driver: the wait for other emulator processes matches the macOS app-bundle path, the legacy backend's launch, the recorders' show-the-window step (System Events) and their Metal renderer id | **needs porting**: the same points, plus memory reads over PINE (a Unix socket in our driver; the fork's docs say PINE listens on TCP on Windows) |
| The debugging emulator fork itself (what its own docs say at 0.11.0: `agent/docs/BUILD.md`, `SETUP.md`, `TESTS.md` "Continuous integration") | the only platform the emulator with the debugging layer has ever **run** on: an x86_64 build under Rosetta 2 on Apple Silicon (BIOS suites, the game tests on the fork's own test program and on one commercial game all pass there). Intel macOS: expected to work, never run. Native arm64: not available for the debugging layer (its hooks live in the x86-64 recompilers) | **builds in the fork's CI, never run**: the whole emulator with the engine compiles and links (clang 17) and upstream's unit tests pass; the fork's emulator-free tests (client, sessions, cleanup, MCP handshake) pass on every push. No CI job starts an emulator, so the launcher's path (it starts the executable directly; a hidden run needs a virtual X display named in `PCSX2_AGENT_DISPLAY`) is unverified | **builds in the fork's CI since 2026-12-05, never run**: the whole emulator with the engine compiles and links with MSVC 19.52 through CMake and upstream's unit tests pass (the first run had found an include-order error, since fixed); the fork's emulator-free tests pass in CI (`pip install -e agent/python` brings `psutil`). Only the CMake build compiles the engine. The launcher's hidden start-up window is unverified; PINE listens on TCP |
| Capture tools that pick a renderer (`tools/gs`, `tools/audio`, `tools/video`) | Metal or software | choose the host's hardware renderer id, or software for exact captures | same |
| `tools/video` | `ffmpeg` on PATH | same | same |
| Native runtime (`runtime/`) | macOS and iOS layers are real | window/presenter/audio layers are skeletons that fail on every call; the exact GS model, float header and services are portable C | same as Linux |
| `runtime/eefloat/em_vu_host_lanes.h` | arm64 and x86-64 with GNU inline asm | same with GCC/Clang | MSVC falls back to the integer path (no GNU inline asm); clang-cl untested |

## Rules for keeping it portable

- Library helpers are Python, not shell. Paths go through `pathlib`; no `/tmp`, no
  `sed -i`, no assumption that `/` separates path parts in filesystem paths (ISO and
  archive member names are a different matter: those are always `/`).
- No hard-coded home directories: per-machine locations live in `ps2project.toml`,
  `sync_state.toml` or an environment variable.
- A tool that needs a POSIX-only facility says so in its header and in its README row.
- Build flags that change arithmetic are pinned for every compiler, not only the one in
  use: `-ffp-contract=off` for GCC/Clang, `/fp:precise` for MSVC
  ([knowledge/ps2/ee_float_model.md](knowledge/ps2/ee_float_model.md)).
- When a tool is first run on Linux or Windows, record the result here: change
  "expected" or "untested" to what happened. A new bundled test that needs no compiler,
  disc or emulator goes into `tests/scaffold_smoke.py`, so CI keeps proving it.
- Name the encoding (`encoding="utf-8"`) on every text read and write; build
  tree-relative names with `as_posix()`; no backslash inside an f-string expression
  (Python 3.11).

## Known host-specific pitfalls already paid for (macOS)

- The Apple container service wedges under concurrent or rapid runs: one invocation per
  batch ([knowledge/compilers/toolchain_setup.md](knowledge/compilers/toolchain_setup.md)).
- BSD `sed` needs `-i ''`; a scratch file named like a standard-library module shadows
  it; an OS toolchain update can remove a shader toolchain the emulator build needs
  ([knowledge/agents/pitfalls.md](knowledge/agents/pitfalls.md)).
- The emulator fork is an x86-64 program under translation on Apple Silicon; how long
  that host path remains available is an open risk
  ([knowledge/lessons/open_questions.md](knowledge/lessons/open_questions.md)).
