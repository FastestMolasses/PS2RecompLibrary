# Running the library on macOS, Linux and Windows

Use this when you develop on a machine other than the one the library was made on, or
before you trust a tool on a new host. **Everything here was run on macOS (Apple
Silicon) only.** The intent is that the library works from any of the three desktop
systems during development; the table says what is expected to, what is known not to
yet, and why. Nothing below has been run on Linux or Windows: treat every
"expected" as unverified, and fix the library copy when one fails (skill
`ps2-library-contribute`).

## Requirements on every host

- Python 3.11 or newer (`tomllib`), `git` on PATH. No third-party Python package is
  needed by the library's own helpers (`tools/common`, `selfcheck.py`,
  `new_project.py`, `install_skills.py`, `sync_sources.py`).
- Tool folders have their own needs, listed in each README: splat and its
  dependencies for the decomp pipeline, `pycdlib` for one ISO test, `zstandard` for
  emulator save states, `ffmpeg` for the video tools, a C compiler for native tests.

## What depends on the host

| Area | macOS (tested) | Linux (expected) | Windows (expected) |
|---|---|---|---|
| Docs, templates, skills | yes | yes | yes |
| `tools/common`, `selfcheck.py`, `new_project.py`, `sync_sources.py` | yes | yes: pure Python, `pathlib` paths | yes: same |
| `install_skills.py` | links | links | links need Developer Mode or an elevated shell; otherwise it copies and says so |
| Period compilers (`tools/decomp`, `tools/match`, `tools/overlay`) | in a Linux container: arm64 image, x86 tools under qemu user mode + wibo | natively on x86-64 Linux with wibo, or the same container; an x86-64 image needs no qemu for the 32-bit tools **(never built that way)** | through WSL2 or Docker Desktop with the Linux setup; CodeWarrior is a Windows program and could run natively without wibo **(never tried; the build scripts assume the wibo runner)** |
| Container runtime | Apple `container` or Docker | Docker / Podman | Docker Desktop (WSL2) |
| objdiff | native arm64 build | native build | native build |
| `tools/agents/shared_lock.py` | `fcntl` | `fcntl` | `msvcrt` branch, written but never run |
| `tools/testing/test_sweep.py` | yes | yes | no: takes its lock with `fcntl` directly; route it through `shared_lock.py` |
| `tools/testing/reference_mode.py` parallel map | fork workers | fork workers | no `fork`: set `EM_TEST_JOBS=1` (serial) until a spawn-safe path is written |
| `tools/agents/worktree_link.py` and tests that create symlinks | yes | yes | needs the symlink privilege |
| Shell wrappers (`tools/match/permuter_wrappers/*.sh`, `templates/config/toolchain/*.sh`, `tools/testing/quiet_shell`) | yes | yes | run inside the container or WSL; they are POSIX shell |
| Workflow templates (`*.js` under `tools/match/workflows`, `tools/agents`) | yes | yes | yes (they are agent workflow scripts, not Node programs) |
| Emulator driver (`tools/emulator/pcsx2_session.py` and the recorders) | yes: the fork is an x86-64 build run under Rosetta, launched hidden. The drivers were adapted to the general fork's client and **not run against an emulator since** | **needs porting, less than before**: the hidden launch and the disc-image clone are the fork launcher's job, and it now has a Linux path (unverified, next row). Still macOS-only in our driver: the wait for other emulator processes matches the macOS app-bundle path, the legacy backend's launch, the recorders' show-the-window step (System Events) and their Metal renderer id | **needs porting**: the same points, plus memory reads over PINE (a Unix socket in our driver; the fork's docs say PINE listens on TCP on Windows) |
| The debugging emulator fork itself (what its own docs say: `agent/docs/BUILD.md`, `SETUP.md`) | the only verified platform: built and run as an x86_64 build under Rosetta 2 on Apple Silicon. Intel macOS: expected to work, unverified. Native arm64: not attempted, and not available for the debugging layer (its hooks live in the x86-64 recompilers) | **unverified**: nobody has built or run it. The build is upstream's; the launcher has a code path that starts the executable directly, and a hidden run needs a virtual X display you start yourself and name in `PCSX2_AGENT_DISPLAY` (refused without one) | **unverified**: nobody has built or run it. The launcher has a code path with a hidden start-up window; the client needs the `psutil` package; PINE listens on TCP |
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
  "expected" to what happened.

## Known host-specific pitfalls already paid for (macOS)

- The Apple container service wedges under concurrent or rapid runs: one invocation per
  batch ([knowledge/compilers/toolchain_setup.md](knowledge/compilers/toolchain_setup.md)).
- BSD `sed` needs `-i ''`; a scratch file named like a standard-library module shadows
  it; an OS toolchain update can remove a shader toolchain the emulator build needs
  ([knowledge/agents/pitfalls.md](knowledge/agents/pitfalls.md)).
- The emulator fork is an x86-64 program under translation on Apple Silicon; how long
  that host path remains available is an open risk
  ([knowledge/lessons/open_questions.md](knowledge/lessons/open_questions.md)).
