#!/bin/bash
# sweep.sh: autonomous permuter sweep with reseeding.
#
# Origin: <decomp>/tools/match/permuter/sweep.sh @ 61be81f3
# Status: needs-config (permuter_env.sh)
# Adapt:  pass budgets (700 s x 3 passes, 4 jobs).
#
# For each work/<func>/ that has base.c + settings.toml + compile.sh (as written by
# run_func.sh), run the permuter up to three passes, reseeding base.c from the best
# output between passes; copy any score-0 source into $PS2_PERMUTER/found/.
# Runs inside the toolchain container. A score-0 here is a CLAIM: re-measure every
# found/<func>.c with objdiff and the .text size check before promoting it, and
# rewrite permuter artefacts (comma expressions, write-only locals, self-assignments)
# into honest C that still matches.
. "$(dirname "$0")/permuter_env.sh"
cd /work
mkdir -p "$PS2_PERMUTER/found"
log(){ echo "[sweep $(date -u +%H:%M:%S)] $*"; }
for D in "$PS2_PERMUTER"/work/*/; do
  FN=$(basename "$D")
  [ -f "$D/base.c" ] || continue
  [ -f "$D/settings.toml" ] || continue
  SDT=$(grep -oE 'sdatathreshold [0-9]+' "$D/compile.sh" 2>/dev/null | awk '{print $2}'); [ -z "$SDT" ] && SDT=0
  for pass in 1 2 3; do
    if ls -d "$D"/output-0-* >/dev/null 2>&1; then break; fi
    log "$FN pass $pass (sdt=$SDT)"
    ( cd "$PS2_PERMUTER" && timeout 700 python3 permuter.py "work/$FN" --stop-on-zero --best-only -j 4 >/dev/null 2>&1 )
    if ls -d "$D"/output-0-* >/dev/null 2>&1; then
      cp "$(ls -d "$D"/output-0-* | head -1)/source.c" "$PS2_PERMUTER/found/$FN.c"
      log "$FN *** SCORE 0 -> $PS2_PERMUTER/found/$FN.c ***"; break
    fi
    BEST=$(ls -d "$D"/output-* 2>/dev/null | sed 's#.*/output-##' | cut -d- -f1 | sort -n | head -1)
    log "$FN pass $pass best=$BEST"
    # reseed from best for next pass
    BESTDIR=$(ls -d "$D"/output-* 2>/dev/null | sort -t- -k2 -n | head -1)
    [ -n "$BESTDIR" ] && [ -f "$BESTDIR/source.c" ] && cp "$BESTDIR/source.c" "$D/base.c"
  done
done
log "SWEEP DONE. matches: $(ls "$PS2_PERMUTER/found/" 2>/dev/null | wc -l)"
ls "$PS2_PERMUTER/found/" 2>/dev/null
