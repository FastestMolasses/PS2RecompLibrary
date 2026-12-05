#!/bin/bash
# ee-compile.sh <input.c> <output.o> [opt flags e.g. -O2]
#
# Origin: <decomp>/tools/eegcc/ee-compile.sh @ 61be81f3
# Status: template (placeholders: EEGCC_ROOT / EEGCC_VER / EEGCC_AS_ALT)
# Adapt:  the three paths; the -D list if your ee-gcc version's specs differ (take it
#         from `gcc -v` of that toolchain: these are the defines its driver passes).
#
# Runs ONE ee-gcc compile as two explicit stages, cc1 then as, each under qemu-i386.
# The gcc driver is bypassed on purpose: it execs its sub-programs itself, which does
# not work under qemu user-mode emulation.
#
# Extermination: ee-gcc 2.9-991111-01 (the compiler the PS2 SDK objects in that game
# were built with; recognizable by its 16-byte callee-save stride).
set -e
IN="$1"; OUT="$2"; shift 2 || true; EXTRA="$*"; [ -z "$EXTRA" ] && EXTRA="-O2"
export QEMU_LD_PREFIX=/
P="${EEGCC_ROOT:-tools/eegcc/ee-gcc2.9-991111-01}"
V="${EEGCC_VER:-2.9-ee-991111-01}"
CC1="$P/lib/gcc-lib/ee/$V/cc1"
AS="$P/ee/bin/as"
# EE_AS=<tag> (set per file by the build from a `// EEGCC_AS: <tag>` line): assemble
# with a DIFFERENT gas from the same era. Assembler versions differ in delay-slot
# filling: the 2.96 toolchain's gas fills a call's or return's delay slot with a
# neighbouring instruction (an interrupt-enable, a load); the 2.9 gas never fills
# call slots, and the already-matched ee-gcc corpus relies on that. So it is a
# per-file opt-in, never a global switch.
[ "$EE_AS" = "2.96" ] && AS="${EEGCC_AS_ALT:-tools/eegcc/ee-gcc2.96/ee/bin/as}"
TS="${OUT%.o}.s"
# __mips is defined once, as 3 (a bare -D__mips before it only made cc1 warn
# "`__mips' redefined" for every unit; the later definition always won).
qemu-i386 "$CC1" -lang-c -D__GNUC__=2 -Dmips -DMIPSEL -DR5900 -D__mips__ -D__MIPSEL__ -D__R5900__ \
  -D_MIPSEL -D_R5900 -D__MIPSEL -D__R5900 -D__LANGUAGE_C -D_LANGUAGE_C -DLANGUAGE_C \
  "-D__SIZE_TYPE__=unsigned int" "-D__PTRDIFF_TYPE__=int" -D__LONG_MAX__=9223372036854775807L \
  -D__mips=3 -D__mips64 -D__mips_eabi -D__mips_single_float \
  "$IN" -G0 -quiet $EXTRA -o "$TS"
# -G0 must reach the ASSEMBLER too, not just cc1: cc1 emits the single-precision
# load-immediate pseudo-instruction for float constants, and without -G0 this gas
# routes it through a gp-relative .lit4 pool instead of building the value from two
# immediates in the assembler temporary and moving it to the FPU, which is what the
# original does. Every function with a float constant was unmatchable until this one
# word was added. Verified safe at the time: all 255 already-matched ee-gcc units
# rebuilt byte-identical with and without the flag.
qemu-i386 "$AS" -EL -mabi=eabi -G0 -o "$OUT" "$TS"
rm -f "$TS"
