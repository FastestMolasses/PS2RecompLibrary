#!/bin/bash
# run_ee_perm_batch.sh <func> [<func> ...]
#
# Origin: <decomp>/tools/match/permuter/run_ee_perm_batch.sh @ 61be81f3
# Status: needs-config (permuter_env.sh). The origin hard-coded five function names;
#         they are arguments here.
# Adapt:  each $PS2_PERMUTER/work/ee_<func>/ must already hold base.c, compile.sh
#         (ee_compile_wrapper.sh) and settings.toml (compiler_type = "gcc").
#
# Bounded ee-gcc permuter pass over several functions, in one container session.
set -e
. "$(dirname "$0")/permuter_env.sh"
cd /work
for f in "$@"; do
  d="$PS2_PERMUTER/work/ee_$f"
  echo "============================================================"
  echo "=== PERMUTE $f ==="
  $PS2_AS $PS2_ASM_PRELUDES "$PS2_ASM_DIR/$f.s" -o "$d/target.o" 2>/dev/null || { echo "  as FAIL"; continue; }
  for o in "${d:?}"/output-*; do [ -d "$o" ] && rm -rf "$o"; done
  ( cd "$PS2_PERMUTER" && timeout 420 python3 permuter.py "work/ee_$f" --stop-on-zero --best-only -j6 2>&1 | grep -viE "Usage Warning|MWCIncludes|DeprecationWarning|warnings.warn" | tail -25 )
  echo "  outputs: $(ls -d "$d"/output-* 2>/dev/null || echo none)"
done
echo "ALL_DONE"
