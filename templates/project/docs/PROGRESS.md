<!--
SKELETON: docs/PROGRESS.md.
Rules of use
- Dated entries, NEWEST FIRST. One heading per work package: "## <date> — <what>".
- Each entry ends with the gate result from a FRESH build (never a number from stale
  objects): units matched/total, boot ELF byte-identical, overlays N/N, provenance clean.
- Say what a metric counts. "matched_code" counts matched over COMPILED units, so
  near-misses are excluded by construction; also give matched over ALL functions.
- No disassembly: name functions by address and describe the fix in words.
- This file gets large. Nobody reads it whole: grep by function or date.
Delete this comment in the project copy.
-->

## <DATE> — <work package: what changed>

<Three to ten lines: what was done, the lever or finding that made it work (link to the
matching guide / findings section), anything reverted and why.>
Gate: fresh build + gate, all stages pass, boot ELF byte-identical, <N>/<N> overlays,
<matched>/<total> units; provenance clean. Commit <hash>.

## Roadmap (keep at the bottom; revise in place)

1. <next>
2. <after>
