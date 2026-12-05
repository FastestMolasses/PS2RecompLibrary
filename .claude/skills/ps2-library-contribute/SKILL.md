---
name: ps2-library-contribute
description: Write a lesson, tool or template back into the PS2 recomp library (~/Developer/PS2RecompLibrary) so the next project benefits. Use when a PS2 decomp/recomp session learns something that would help a different game — a compiler idiom, an overturned wall, a pipeline bug, a PS2 hardware rule, an emulator recipe, an agent-process pitfall — or generalizes a script, and at the end of a milestone to harvest lessons.
---

# Contributing back to the library

Library root: `~/Developer/PS2RecompLibrary` (or `$PS2LIB`).

## What belongs

Only what would help a **different** game: compiler behaviour, tool behaviour, PS2
hardware/SDK behaviour, methods, process rules, generic tools and runtime code.
Game-specific findings (formats, addresses, routes) stay in the game's own repo; they
may appear here only as a short labelled example that makes a rule concrete.

## How

1. Read `AUTHORING_RULES.md` (what may never enter, how to write, how to copy a tool).
2. Find the doc that owns the topic through `INDEX.md`. Add to it; create a new doc
   only for a new topic, and add it to `INDEX.md`.
3. Write the entry as: what to do, why (one sentence), the symptom that sends a reader
   there, the evidence (how it was measured, which game, which compiler/tool version),
   and the cost if it hid for long. Mark anything unconfirmed **unverified**.
4. If the new finding overturns an existing entry, edit that entry and say what
   overturned it. Do not leave both. A second game confirming a rule is worth recording:
   change "untested on a second game" to the confirmation.
5. Tools: copy with the `Origin:` / `Status:` header, read the project config instead of
   hard-coding, update the folder README.
6. Run `python3 tools/selfcheck.py` (links, headers, forbidden files, no disassembly,
   no personal data) before committing. Commit only when the user asks.

## Harvest points

At each milestone of a project (first function matched, boot ELF byte-identical, first
level playable, whole game playable) ask: what did we rediscover that the library should
have told us, and what in the library was wrong or stale? Fix both.
