# Toolchain container for a PS2 matching decompilation (base image).
#
# Origin: <decomp>/docker/Dockerfile @ edcd99d9
# Status: template (placeholders: <<IMAGE_BASE>> in the commands below)
# Adapt:  the image tag; the Debian release if a package disappears.
#
# What runs where:
#   - The period compilers are 32-bit x86 programs: Metrowerks CodeWarrior
#     (`mwccps2.exe` / `mwccmips.exe`) is a 32-bit Windows PE, and the ee-gcc builds
#     are 32-bit Linux ELF. Neither is baked in: each user supplies their own copies
#     under tools/ in the project, and the project is bind-mounted at run time.
#   - This image is the HOST architecture (arm64 on Apple Silicon, amd64 on a PC).
#     The 32-bit x86 programs run through QEMU user-mode emulation (`qemu-i386`),
#     so the same image definition works on both.
#   - The MIPS assembler / linker / objdump are native cross-binutils, so only the
#     compiler itself pays the emulation cost.
#
# IMPORTANT (Apple Silicon): Rosetta 2 translates only 64-bit x86. It cannot run
# 32-bit x86 code (it faults with "invalid gdt selector"), and the prebuilt 64-bit
# wibo releases run a 32-bit PE through a CPU mode switch that neither Rosetta nor
# qemu-x86_64 user mode can emulate. So the Windows compiler is started by a genuine
# 32-bit wibo (built by build-wibo.sh) under qemu-i386. Do not bake a prebuilt
# 64-bit wibo into the image: it is dead weight on this path.
#
# Build and smoke-test (Apple `container` CLI shown; `docker` takes the same arguments):
#   container build -t <<IMAGE_BASE>> -f Dockerfile .
#   container run --rm -v "$PWD:/work" -w /work <<IMAGE_BASE>> \
#       qemu-i386 tools/bin/wibo32 tools/<your mwcc dir>/mwccps2.exe -help
FROM debian:13-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      python3 \
      binutils-mips-linux-gnu binutils-mipsel-linux-gnu \
      qemu-user \
      wget ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /work
