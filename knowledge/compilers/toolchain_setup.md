# Toolchain setup: period compilers on a modern machine

Use this on the first days of a new PS2 matching decomp, to stand up the compilers,
the container, the measuring tools and their wrappers, and to avoid the environment
failures that each cost the source project hours. It is written as a checklist. The
build and link pipeline that sits on top of it is `knowledge/decomp/pipeline.md`; the
templates it refers to are in `templates/config/toolchain/`.

Measured on: Apple Silicon (M1 Pro, macOS), Apple's `container` CLI 0.12.3, Debian 13
image, wibo 1.1.0, splat 0.40.1, objdiff 3.7.1. A step marked **unverified** was not
exercised on other hosts.

## 1. Which tool runs where

| Tool | Runs | How | Notes |
|---|---|---|---|
| Metrowerks CodeWarrior `mwccps2.exe` / `mwccmips.exe` (compiler), `mwldps2.exe` (linker) | container | `qemu-i386` -> 32-bit wibo -> the PE | 32-bit Windows programs; user-supplied |
| ee-gcc `cc1`, `as` | container | `qemu-i386` directly, `QEMU_LD_PREFIX=/` | 32-bit Linux programs; needs i386 libc in the image |
| MIPS cross binutils (`mipsel-linux-gnu-as`, `-ld`, `-objdump`, `-size`) | container | native in the image | only the compilers are emulated |
| decomp-permuter | container | python3 in the image | it calls the compiler thousands of times; keep it in one container |
| objdiff GUI + `objdiff-cli` | host | native arm64 macOS build | never in the container |
| splat | host | Python virtualenv | run as `python -m splat`, stdin closed (section 6) |
| m2c | host | Python virtualenv | separate checkout, pinned |
| Ghidra | host | arm64 JDK | |
| the build driver, integrators, gate | host | Python; they *start* container batches | |
| emulator for captures | host | see `knowledge/emulator/` | not part of this doc |

There is no host MIPS binutils in this setup: anything that assembles or dumps runs
through a container call. A wrapper that needs binutils must say so and be run inside
the image.

Architecture, stated once because the source documents disagree: the image is built
for the **host** architecture (arm64 on Apple Silicon) and every x86 program runs under
QEMU user-mode emulation inside it. It is not an x86_64 image, and Rosetta is not
involved. (The source project's top-level instructions called it "x86_64 Linux" until
its doc audit of 2026-12-05 corrected them; its Dockerfile and progress notes always
said arm64 with qemu user mode, and the commands agree with the Dockerfile.)

## 2. Checklist

1. **Identify the compilers before choosing tools.** Read `.comment` of the boot ELF
   for the game's compiler. Expect a second one for the SDK region
   ([eegcc.md](eegcc.md) section 1). Write both, with exact build strings, into
   `ps2project.toml`.
2. **Obtain the compilers yourself; never commit them.** Period CodeWarrior builds for
   PS2 and the ee-gcc rebuilds were taken from the `decompme/compilers` repository.
   Get **every point release you can** of the game's compiler family, not just the one
   `.comment` names (section 7). Put each in its own folder (`tools/mwccps2-<tag>/`,
   `tools/eegcc/<name>/`); keep the files that sit next to the executable (the
   CodeWarrior folders hold a licence-manager DLL beside the compiler). Add ignore
   rules first: `*.exe`, `tools/mwcc*/`, `tools/wibo*/`, `tools/bin/`, the ee-gcc
   folders and archives.
3. **Install a container runtime and start it.** Apple `container`:
   `container system start`. Known wart (0.12.3): `container images list` fails with a
   missing-plugin error while `container run` works; verify with a one-line
   `container run --rm <image> sh -c 'echo OK'` instead. Docker takes the same
   arguments for everything used here (**unverified** end to end).
4. **Build the base image** from `templates/config/toolchain/Dockerfile`.
5. **Build the 32-bit wibo** with `build-wibo.sh` (output `tools/bin/wibo32`).
   Why: the CodeWarrior compiler is a 32-bit PE; the prebuilt wibo releases are 64-bit
   programs that enter 32-bit mode through a CPU mode switch, which neither Rosetta
   (it faults with an invalid-selector error) nor `qemu-x86_64` user mode can emulate.
   A genuinely 32-bit wibo runs cleanly under `qemu-i386`.
6. **Build the full image** from `Containerfile.permuter` (base + i386 libc for ee-gcc
   + decomp-permuter dependencies). **Use this one image for everything**: build,
   gate, waves. Two images invite "works in one, missing library in the other"; the
   source project started with two and converged on the superset.
   Keep both image definitions tracked in your own repository (`docker/`), never only
   inside an ignored third-party checkout: the first project's full-image file lived in
   the untracked permuter clone until it published the decomp, so a fresh clone could
   not build the image the gate needs (decomp f9b74057 moved it to `docker/`).
7. **Smoke-test each compiler** in one container call: print the CodeWarrior help,
   compile a one-line C file with each point release, compile one with the ee-gcc
   wrapper, assemble a trivial `.s`.
8. **Install host tools**: objdiff + objdiff-cli (native build) into the ignored
   `tools/bin/`; a virtualenv with splat; clone m2c and decomp-permuter into ignored
   folders at pinned commits ([m2c.md](m2c.md), [permuter.md](permuter.md)).
9. **Settle the assemble command** for target objects and use it everywhere:
   `mipsel-linux-gnu-as -march=r5900 <register-alias prelude> <splat macro.inc> <file.s>`.
   `-march=r5900` sets the EE flag in the ELF header; objdiff picks its disassembler
   from that flag, and without it vector-coprocessor loads and stores display as
   generic coprocessor instructions and confuse the per-instruction comparison even
   when the bytes match.
10. **Prove the oracle on one trivial leaf**: splat -> assemble target -> compile ->
    objdiff 100% -> link -> byte-identical. Do not write a second function before this
    works end to end.
11. **Run the audit list** of `knowledge/decomp/playbook.md` (size guard, clean-build
    check, target-object coverage) before trusting any percentage.

## 3. The compile commands

Inside the image, with the project mounted at `/work`:

```
# CodeWarrior (one point release per folder)
qemu-i386 tools/bin/wibo32 tools/<mwcc folder>/mwccps2.exe -c <flags> -o <out.o> <in.c>

# ee-gcc (explicit cc1 + as; see the template for the -D list and why -G0 appears twice)
tools/eegcc/ee-compile.sh <in.c> <out.o> -O2
```

From the host, always as one batch:

```
<runtime> run --rm -v "$PWD:/work" -w /work <image> sh -c '<cmd1>; <cmd2>; ...'
```

Per-file routing (*project convention*): directives in the file's **leading comment
block**, `// COMPILER: <tag>` and `// CFLAGS: <flags>`; ee-gcc files may add
`// EEGCC_AS: <tag>`. Parser trap that cost real numbers: a directive parser that
stopped at the first non-directive comment line silently discarded the declared flags
of every near-miss file (their first line is a banner). When you touch that parser,
re-measure.

Flags are part of the measurement: the CodeWarrior small-data threshold
(`-sdatathreshold 0 / 4 / 8`; the default is 8) moved one function between 99.44,
99.96 and 99.57. Record it per file.

## 4. Wrapper scripts

| Script | Where | What it wraps |
|---|---|---|
| `ee-compile.sh` | `templates/config/toolchain/` | cc1 + as under qemu, the `-D` list, `-G0` twice, alternate assembler |
| `build-wibo.sh` | same | cross-build of the 32-bit wibo |
| `run_func.sh`, `run_func_tuned.sh`, `sweep.sh`, `ee_compile_wrapper.sh` | `tools/match/permuter_wrappers/` | decomp-permuter runs |
| `matchlib.container()` | `tools/match/matchlib.py` | one batch in the image, from Python |
| the build driver's container call | `tools/decomp/build.py` | the same, with `--cpus` / `--memory` and a quiet environment |

## 5. Container pitfalls (each one happened)

- **The container service wedges under concurrent or rapid-fire runs.** Symptom: every
  build hangs or fails at once, with no compiler error. Cost: 7.5 hours once.
  Rules: put all compiles of a job into ONE invocation; run ONE container workflow at
  a time (a wave or a permuter pass, never both); never call the runtime in a tight
  loop; parallelize *inside* the container (`xargs -P`), not by starting containers.
- **A stopped service looks like a broken build.** The gate fails in seconds with a
  link error while host-only stages pass. Start the service and re-run before
  investigating.
- **Argument length**: a batch passed as one `sh -c` string hits the exec limit near
  1 MB (about 200 commands). Write the command list to a file in the tree and feed it
  to `xargs -0 -n 1 -P <jobs> sh -c` inside the container.
- **CPU and memory**: the CLI's default is 4 CPUs. Ask for more only for the length of
  the build (`--cpus 8 --memory 2g` was enough for 2,765 units).
- **Cloud-synced folders break bind mounts.** With the repository inside an
  iCloud-synced folder and the disk nearly full, the OS evicted ignored build files to
  dataless placeholders; the container's bind mount cannot materialize them and file
  reads fail with a deadlock error (errno 35). Symptom: fill / link steps crash, or a
  parallel copy fails intermittently. Fix: keep the repository outside any synced
  folder (a `.nosync` suffix on macOS). A copy made while files were dataless silently
  dropped them; verify checksums after moving.
- **The host virtualenv does not exist in the container.** A script that runs in both
  places and calls the venv interpreter under `set -e` aborts before doing its work
  (exit 127) and looks like a no-op. Try the venv, then any `python3`, then degrade.
- **`as` deletes its output file on error.** Combined with unconditional re-assembly,
  one file that fails to assemble loses its target object on the next full build and
  the match gate then skips it. Treat "skipped" as a failure, and count target objects.
- **Transient failures under load lose valid results.** An integrator that rejects on
  a missing object should retry the rejects once when the machine is idle, and must
  never accept a stale object (delete outputs before compiling; require fresh ones).
- **Unattended runs stall on permission prompts.** A "3.6 hour" permuter wave was a
  prompt waiting for an absent user. Pre-approve the container and git command shapes
  an overnight wave will use.
- **CodeWarrior prints a two-line "environment variable not found" warning per unit**
  (4,300 of a build's 6,700 log lines). Point `MWCIncludes` at an empty directory; the
  objects are identical.
- **The gcc driver does not work under qemu user mode**; call cc1 and as yourself.
- **Linkers under emulation**: the period CodeWarrior linker crashed on small inputs
  under qemu + wibo on arm64 while working for the full executable; GNU ld produced
  byte-identical output for those cases. Details in `knowledge/decomp/pipeline.md`.

## 6. Host-tool pitfalls

- **splat's launcher script** kept the interpreter path of a previous copy of the
  repository (a virtualenv is not relocatable); one file read through that stale path
  blocked for two hours. Run splat as `python -m splat` from the current venv with
  stdin closed, and recreate the venv after moving the repository.
- **objdiff-cli is a host binary.** Agents repeatedly tried to run it inside the image.
  Say "measure on the host" in every brief.
- **objdiff's percentage is not the whole verdict**: check the `.text` size as well,
  and for a claimed 100% that matters, compare the words outside relocated fields
  (`knowledge/decomp/metrics_and_gates.md`).

## 7. Several point releases, one default

- Keep every point release of the game's compiler family installed and selectable per
  file. Extermination example: `.comment` named 2.3.1.01; the default became 2.3
  (build 991202), and 2.3.3 byte-matched a whole delay-slot family the default could
  not. 2.4 was installed too; 3.0 and 3.0.1 were configured in the build but never
  obtained.
- Never switch the project-wide default to chase a few functions: it regresses what
  already matches. Matching with a different point release than `.comment` names is
  legitimate, because byte identity of the loadable code is the only criterion.
- A sweep may only claim what it ran. "Invariant across every build" is false when two
  configured builds are not installed; say "across the three installed builds".
- The same holds for assemblers: keep a second assembler of the same era selectable
  per file ([eegcc.md](eegcc.md) section 4).
- Validate any toolchain-wide change the same way every time: rebuild every
  already-matched object both ways and compare hashes, *before* trusting the change.

## 8. Incremental build cache

Summary only; the mechanism belongs to `knowledge/decomp/pipeline.md`.

- A unit's objects are a pure function of: its source and included sources, its
  directives, the compiler folder's content hash, the wibo binary, the ee-gcc wrapper,
  the build tools' own code, the assembly inputs, and the image digest. Hash those
  into a per-unit key; rebuild only units whose key changed or whose recorded output
  hashes no longer match the files on disk.
- Because the build driver hashes **itself** into every key, any edit to it, a comment
  included, rebuilds every unit once (*tool behaviour of `tools/decomp/build.py`*).
  Correct, and a surprise when a docstring fix costs a full rebuild: batch such edits.
- Include the **image digest** and the **compiler folder** in the key, or a toolchain
  change silently keeps stale objects. If the digest cannot be read, never cache-hit.
- Measured: full build 625 s serial -> 140-184 s with 8 jobs in one container ->
  seconds when little changed; the gate 155 s -> 91 s. The parallel build was proven
  equal by a recursive diff of every object against the serial build.
- Keep a `--force` path and run a from-scratch build periodically: stale objects from
  a different source (assembled vs compiled) survive incremental runs and lie about
  percentages.

## Sources

- `docker/Dockerfile`, `docker/build-wibo.sh`, decomp `docker/permuter.Containerfile` (formerly the untracked `tools/permuter/Containerfile`),
  `tools/eegcc/ee-compile.sh`, `tools/decomp/build.py` (container call, job batching,
  unit cache)
- `docs/fanout/MATCHING_REFERENCE.md` sections 2-3, `docs/PS2_DECOMP_PLAYBOOK.md`
  sections 3, 4, 7
- `docs/PROGRESS.md` ("Done — Track A matching-decomp pipeline", "PIPELINE VERIFIED +
  repo relocated out of iCloud", the overlay pipeline's linker note)
- `docs/PIPELINE_PERF.md` sections 1, 4, 6; `docs/fanout/MATCHING_GUIDE.md` (tooling
  batch: splat launcher)
- project memory: `permuter-campaign-ready.md` (service wedge), `producer-vein-mined-out.md`
  (permission prompt stall), `eegcc-sdk-compiler.md`
