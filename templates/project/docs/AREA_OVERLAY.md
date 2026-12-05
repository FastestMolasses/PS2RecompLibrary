<!--
SKELETON: decomp docs/<AREA>_OVERLAY.md, one per runtime overlay / loadable module.
Rules of use
- One doc per module: its identity, how the splitter handles it, matching status,
  behaviour read from the byte-matched C, and known gaps.
- Counts come from a fresh build. Behaviour sections cite function addresses.
- No disassembly; matching notes describe a residual in words (which value, which
  register class, which ordering), never as instruction text.
Delete this comment in the project copy.
-->

# <AREA> overlay

## What <AREA> is

<module file on the disc, id, load address, size; which game area it serves; how it is
loaded and entered>

## Split handling

<segments, entry table, anything the generic overlay pipeline needed told>

## Status

| Function (address) | Size | Status | Note |
|---|---|---|---|
| 0x<ADDR> | | matched / NEARMISS <NN.NN>% / asm body / data | |

Totals: <N> of <N> from C; module rebuilt byte-identical: <yes/no>.

## Behaviour (from the byte-matched C)

<per owner: what it does, in words, with the fields it reads and writes>

## Matching notes (<compiler>)

### NEARMISS 0x<ADDR> (<NN.NN>%)

<the residual in words; levers tried; next idea>

## Verification

<the gate stage that covers this module and its last result>

## Binding

<which port doc covers the port side>

## Known gaps

- <gap>
