#!/bin/bash
# run_func_tuned.sh <func> <sdatathreshold> [timeout_s] [jobs] [compiler]
#
# Origin: <decomp>/tools/match/permuter/run_func233.sh @ 61be81f3
# Status: needs-config (permuter_env.sh)
# Adapt:  permuter_env.sh (PS2_CC_TUNED = the point release most of your near-misses
#         are closest on; Extermination: mwcc 2.3.3). Re-derive the weights only if
#         your residual classes differ.
#
# Like run_func.sh but: (a) compiles with the "tuned" compiler by default, and (b)
# writes a TUNED settings.toml that maxes the randomizers which actually move
# register-allocation order / scheduling state and zeroes the cosmetic ones.
# Pass a 5th arg to override the compiler exe.
# Assumes $PS2_PERMUTER/work/<func>/base.c exists (PLAIN, pycparser-parseable C).
set -e
. "$(dirname "$0")/permuter_env.sh"
FN="$1"; SDT="${2:-0}"; TMO="${3:-1200}"; JOBS="${4:-3}"; CCEXE="${5:-$PS2_CC_TUNED}"
D="$PS2_PERMUTER/work/$FN"
[ -f "$D/base.c" ] || { echo "ERROR: $D/base.c missing"; exit 1; }
cat > "$D/settings.toml" <<TOML
func_name = "$FN"
compiler_type = "mwcc"
[weight_overrides]
# state-changing randomizers (the regalloc/schedule levers): maxed
perm_temp_for_expr = 120
perm_reorder_decls = 90
perm_reorder_stmts = 60
perm_split_assignment = 40
perm_add_self_assignment = 40
perm_commutative = 30
perm_add_sub = 20
perm_expand_expr = 30
perm_ins_block = 20
perm_condition = 15
# cosmetic randomizers (waste cycles for register permutations): zeroed
perm_sameline = 0
perm_struct_ref = 0
perm_cast_simple = 0
perm_dummy_comma_expr = 0
perm_inequalities = 0
perm_empty_stmt = 0
perm_refer_to_var = 0
TOML
cat > "$D/compile.sh" <<SH
#!/bin/bash
cd /work
$PS2_PE_RUNNER $CCEXE -c $PS2_CC_FLAGS -sdatathreshold $SDT -o "\$3" "\$1" 2>/dev/null
SH
chmod +x "$D/compile.sh"
# Assemble the target from the NORMALIZED source ($PS2_ASMNORM/<F>.s), not the raw
# splat .s. The normalized file carries the assembler-syntax and invented-symbol
# fixups AND the function's own jump-table rodata. Using the raw .s leaves the table
# symbol undefined-external, so for every jump-table function the dispatch relocation
# is a permanent residual the permuter can never fix: it would burn a full budget
# chasing an artifact of its own setup. Regenerate the normalized file if it is
# missing or stale.
# MUST NOT be fatal. This script runs both on the host and INSIDE the container; the
# host venv does not exist in the container, so its interpreter exits 127 there. Under
# `set -e` that aborted the whole script BEFORE assembling target.o and before
# clearing output-*, so the run became a silent no-op that still exited non-zero (an
# agent burned most of a budget working around it). Try the venv, then any python3,
# and fall through to the raw .s if neither is usable.
_norm='import sys;sys.path.insert(0,"'"$PS2_BUILD_MODULE_DIR"'");import build;build.normalize_asm("'"$FN"'")'
"$PS2_HOST_PYTHON" -c "$_norm" 2>/dev/null \
  || python3 -c "$_norm" 2>/dev/null \
  || echo "[run_func_tuned] note: could not regenerate $PS2_ASMNORM/$FN.s; using whatever exists" >&2
SRC_S="$PS2_ASMNORM/$FN.s"
[ -f "$SRC_S" ] || SRC_S="$PS2_ASM_DIR/$FN.s"
$PS2_AS $PS2_ASM_PRELUDES "$SRC_S" -o "$D/target.o" 2>/dev/null
for o in "${D:?}"/output-*; do [ -d "$o" ] && rm -rf "$o"; done
cd "$PS2_PERMUTER"
echo "[run_func_tuned] permuting $FN (cc=$CCEXE sdt=$SDT ${TMO}s -j$JOBS, tuned weights) ..."
timeout "$TMO" python3 permuter.py "work/$FN" --stop-on-zero --best-only -j "$JOBS" 2>&1 | grep -vE "Usage Warning|MWCIncludes" | tail -25
echo "[run_func_tuned] outputs:"; ls -d "work/$FN"/output-0-* 2>/dev/null || echo "  (no score-0)"
