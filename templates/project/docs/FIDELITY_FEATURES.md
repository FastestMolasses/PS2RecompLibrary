<!--
SKELETON: port docs/FIDELITY_FEATURES.md (the public, evidence-backed list).
Rules of use
- Written so it can be quoted when the port is finished. Every entry carries its evidence
  and an honest status. Nothing is listed on the strength of a label, a comment or a
  screenshot judged by eye.
- Entries move PLANNED -> PARTIAL -> VERIFIED only on evidence: an original-instruction
  oracle or an original capture comparison, with the behaviour LIVE in the game.
- Each entry names the port doc section, the test, the commit and the numbers. Numbers
  are re-checked against their source before any public quote.
- State what all claims are relative to (the emulator's recordings, unless a real console
  was measured).
- A step that makes a player-facing behaviour provably original updates its entry in the
  same commit. Caveats are removed only when the gap is closed, citing the closing commit.
- No disassembly, game text or game data. It grows large: grep by entry title.
Delete this comment in the project copy.
-->

# Fidelity features

This is the public list of what the native port reproduces from the original game, and
how each claim was proven.

## What "faithful" means here

<One paragraph: the port runs the original game's own code, translated routine by
routine and checked against the original instructions. The aim is the original
experience (the code's behaviour and the timing the player sees and hears), not the
console's hardware limits.>

**All accuracy claims are relative to <emulator + version> recordings.** <Say whether a
real console was measured.> Scope unless an entry says otherwise: <the current goal>.

### Status tags

- **VERIFIED**: proven by an original-instruction oracle or an original capture
  comparison, and live in the game.
- **PARTIAL**: part of the claim is proven and live; the entry says exactly what is and
  is not covered.
- **PLANNED**: work queued, not done. Do not advertise it as a feature yet.

---

## What we reproduce

### <Group: code and verification / movement / rendering / audio / ...>

**<Feature title>** — <STATUS>

<What the player gets, in one or two sentences.>

- How: <the original routines (addresses) and how they were translated>.
- Evidence: <test name, numbers, port doc section, commit>.
- Not covered: <the honest remainder, if PARTIAL>.

---

## What we deliberately do not emulate

- **The disc answers at host speed.** <and the optional switch, if built>
- **No console slowdowns or hitches.**
- **No CRT, scanline or interlace simulation.**
- **No emulated hardware at run time.** Interpreters exist only in the test tools.

## Resolved and open policy questions

<numbered, each with the user's decision and date, or "open: see LAUNCHER_OPTIONS.md">

## Maintaining this list

Last updated: <DATE> (<lane: entry touched>).
