# templates/config/toolchain: container and compiler-wrapper templates

Use this on day one of a new project, to stand up the compilers before anything else.
Follow the checklist in
[knowledge/compilers/toolchain_setup.md](../../../knowledge/compilers/toolchain_setup.md);
these files are its inputs.

No binaries are here and none belong in a project's tracked tree either: compilers,
wibo, objdiff, m2c and the permuter are obtained separately by each user.

| File | Purpose | Origin | Adapt |
|---|---|---|---|
| `Dockerfile` | base image: Debian + qemu user mode + MIPS cross binutils + python3 | `<decomp>/docker/Dockerfile` | image tag |
| `Containerfile.permuter` | full image: base + i386 libc (ee-gcc) + decomp-permuter dependencies + objdump symlink | `<decomp>/docker/permuter.Containerfile` (until f9b74057 untracked inside the permuter checkout) | tags |
| `build-wibo.sh` | cross-builds the 32-bit wibo (`tools/bin/wibo32`) in a throwaway container | `<decomp>/docker/build-wibo.sh` | image, runtime, wibo version |
| `ee-compile.sh` | one ee-gcc compile as explicit cc1 + as stages under qemu-i386; `-G0` on both; `EE_AS` selects an alternate assembler | `<decomp>/tools/eegcc/ee-compile.sh` | toolchain paths, `-D` list |
| `ee-compile-29.sh.reference` | a stale variant kept only to show two traps (wrong `-D` identity, `-G0` missing on the assembler) | `<decomp>/tools/eegcc/ee-compile-29.sh` | do not use |

Changed from the origin: the base image no longer downloads a prebuilt 64-bit wibo
into `/usr/bin` (the source project's Dockerfile still did, although nothing used it
after the 32-bit build existed); tags and paths are placeholders or environment
variables. None of these templates was built or run for this library.

Unverified: building the same two image definitions on an x86_64 Linux host (the
source project only ever built them on Apple Silicon, where the image is arm64 and
every x86 program runs under qemu user mode).
