<!--
SKELETON: port docs/FINISH_LINE.md. Create it when the user defines the finish line.
Rules of use
- It lists what a player can reach that NO kept recording has proven, or that the port
  does not do yet (still fail-stops). It is written by one read-only lane; that lane
  fixes nothing.
- Each row: a stable id (C01, L01, R01 = critical / likely / rare), what the player can
  do, the original addresses behind it, how a player gets there, the port's state, the
  effort, how to prove it, the lane.
- Addresses, behaviour and counts only: no original code, data or disassembly.
- Each fixing lane edits ONLY its own rows and adds ONE results section at the end, so
  merges resolve mechanically (tools/agents/resolve_table_conflict.py). Rows are struck, not
  deleted, when a lane lands them, with the commit and the evidence.
- Say what the list was NOT derived from (what was not run), so nobody over-trusts it.
Delete this comment in the project copy.
-->

# Finish line: what is not yet ported or not yet proven, across the whole game

Lane <NAME>, <DATE>, against port main `<hash>`. The user's goal (<DATE>): "<QUOTE>".

## 1. Where the list comes from

1. **The whole-game census** (<doc>, <N> kept recordings): every reachable original
   function and whether the port translates or binds it. Functions that are ported but
   were executed by NO recording are the core of this list (Appendix A).
2. **Per-recording hit lists:** which recording ran a function. <Findings: e.g. no
   recording dies; none loads a game; a weapon is never fired.>
3. **Static reading of the port's fail-stop sites.**
4. **The area and subsystem docs' open items.**
5. **The disc-only release gate:** export steps that still read emulator captures, and
   files the game opens that no recipe step makes (library
   `knowledge/assets/disc_only_assets.md`).

Not run for this list: <the original; the port beyond reading its source>.

## 2. Counts

| Priority | Meaning | Rows |
|---|---|---:|
| Critical | a normal playthrough will very likely hit it: a fail-stop, or core behaviour no recording has proven | |
| Likely | a thorough run can hit it | |
| Rare | off the normal path, by-design boundaries, or decisions | |

## 3. Critical

| Id | What the player can do | Original addresses | How to get there | Port state | Effort | Proof | Lane |
|---|---|---|---|---|---|---|---|
| C01 | | | | | | | |

## 4. Likely

| Id | What | Addresses | How | Port state | Effort | Proof | Lane |
|---|---|---|---|---|---|---|---|
| L01 | | | | | | | |

## 5. Rare

| Id | What | Addresses | How | Port state | Effort | Proof | Lane |
|---|---|---|---|---|---|---|---|
| R01 | | | | | | | |

## 6. Suggested lanes (no file overlap)

| Lane | Rows | Files it owns |
|---|---|---|

## 7. Captures to make on the original (short takes for the user)

| Id | What to do in the game | Proves rows |
|---|---|---|
| K1 | | |

## 8. Appendix A: ported, never executed by any recording

<generated list: address, size, subsystem>

## 9. Re-running this list

<the commands that regenerate the census and the hit lists>

## 10. Lane <NAME> results (<DATE>)

<rows closed, with commit and evidence lines; rows found unreachable, with the proof;
new rows added>
