<!--
SKELETON: docs/FINDINGS.md.
Rules of use
- The technical reference: reverse-engineered file formats and engine behavior.
- One "##"/"###" section per topic with a stable title (other docs cite section titles).
  docs/INDEX.md lists the sections by line range; keep that list current.
- Every finding says HOW it is known: byte-matched C (name the function by address), an
  original-instruction oracle, an original capture (name the capture), or "inferred"
  (= unverified). A label is not evidence.
- When a finding is corrected, fix it in place and add a dated "Corrected:" line; do not
  leave the wrong text standing.
- Describe layouts as tables (offset, size, type, meaning). No disassembly, no dumped
  bytes, no game text, no data tables copied from the disc.
- It grows to hundreds of thousands of tokens. Grep it; never read it whole.
Delete this comment in the project copy.
-->

# <GAME> — Findings (formats and engine behavior)

## <Topic: e.g. the archive container>

*Evidence:* <byte-matched reader at <address>; round trip byte-identical on <N> files>.

| Offset | Size | Type | Meaning |
|---|---|---|---|
| 0x00 | 4 | u32 | <field> |

<Behaviour in words. Open questions listed as such.>

## <Topic: e.g. the per-frame call order>

*Evidence:* <measured in the emulator, capture <name>>.
