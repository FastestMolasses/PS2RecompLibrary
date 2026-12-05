#!/bin/bash
# permuter compile wrapper for ee-gcc units: invoked as `compile.sh <in.c> -o <out.o>`
#
# Origin: <decomp>/tools/match/permuter/ee_compile_wrapper.sh @ 61be81f3
# Status: needs-config (PS2_EECC = your ee-gcc wrapper script; flags)
# Adapt:  copy it to <permuter>/work/<name>/compile.sh, with settings.toml holding
#         func_name = "<func>" and compiler_type = "gcc".
#
# Measured (ee-gcc 2.9-991111-01, five cleanest register-colouring near-misses): the
# permuter never reached score 0. Use it on ee-gcc only for a short, bounded try.
cd /work
"${PS2_EECC:-tools/eegcc/ee-compile.sh}" "$1" "$3" ${PS2_EECC_FLAGS:--O2} 2>/dev/null
