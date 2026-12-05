#!/bin/bash
# run_func.sh <func> <sdatathreshold> [timeout_s] [jobs]
#
# Origin: <decomp>/tools/match/permuter/run_func.sh @ 61be81f3
# Status: needs-config (permuter_env.sh)
# Adapt:  permuter_env.sh. Install: copy or symlink this folder's scripts into your
#         decomp-permuter checkout, next to permuter.py.
#
# Assumes $PS2_PERMUTER/work/<func>/base.c already exists (your near-matching C).
# Assembles target.o, writes compile.sh + settings.toml, runs the permuter with the
# project's DEFAULT CodeWarrior build and the permuter's default weights.
# A found 100% lands in $PS2_PERMUTER/work/<func>/output-0-*/source.c
#
# Run it through ONE container invocation so the thousands of compiles share one
# container; one permuter per work dir (two on the same dir collide on output-N).
set -e
. "$(dirname "$0")/permuter_env.sh"
FN="$1"; SDT="${2:-0}"; TMO="${3:-900}"; JOBS="${4:-4}"
D="$PS2_PERMUTER/work/$FN"
[ -f "$D/base.c" ] || { echo "ERROR: $D/base.c missing (write your near-miss C first)"; exit 1; }
cat > "$D/settings.toml" <<TOML
func_name = "$FN"
compiler_type = "mwcc"
TOML
cat > "$D/compile.sh" <<SH
#!/bin/bash
cd /work
$PS2_PE_RUNNER $PS2_CC_DEFAULT -c $PS2_CC_FLAGS -sdatathreshold $SDT -o "\$3" "\$1" 2>/dev/null
SH
chmod +x "$D/compile.sh"
$PS2_AS $PS2_ASM_PRELUDES "$PS2_ASM_DIR/$FN.s" -o "$D/target.o" 2>/dev/null
# Remove earlier results of THIS function only (the path is built from guarded names).
for o in "${D:?}"/output-*; do [ -d "$o" ] && rm -rf "$o"; done
cd "$PS2_PERMUTER"
echo "[run_func] permuting $FN (sdt=$SDT, ${TMO}s, -j$JOBS) ..."
timeout "$TMO" python3 permuter.py "work/$FN" --stop-on-zero --best-only -j "$JOBS" 2>&1 | grep -vE "Usage Warning|MWCIncludes"
echo "[run_func] outputs:"; ls -d "work/$FN"/output-* 2>/dev/null || echo "  (none)"
