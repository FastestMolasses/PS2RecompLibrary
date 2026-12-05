# Second-project log (template: empty until a second game fills it)

Use this from day one of the **second** game that uses this library. Everything in the
library was proven on one game, and most tools say "needs-config, untested on a second
game". This file is where that changes: as you work, record which rules held, which did
not, and which tools ran first time. One line per item, at the moment it happens; the
sync agent turns the lines into edits of the owning docs (skill `ps2-library-sync` or
`ps2-library-contribute`) and leaves the line here as the evidence trail.

How to write a line: `- <date> <what> — <result> (evidence: commit, doc or command)`.
Name the compiler and tool versions wherever they matter. Game-specific facts stay in
the game's repository; here only what they prove about the library. Lanes that do not
have the library open write to the project's `docs/LIBRARY_INBOX.md` instead, and the
orchestrator copies the lines that belong here.

## 0. The project

- Game (title, serial), compilers found, symbols or not, run-time modules or not:
- Library commit the project was scaffolded from:
- Host systems used:

## 1. Rules confirmed

Library rules that a second game confirmed. Cite the doc and section; say how.

## 2. Rules overturned or narrowed

Library rules that were wrong, or true only for the first game's compiler, engine or
tools. Cite the doc and section, say what happened instead, and what the rule should say.

## 3. Tools: first run

One line per library tool the first time it is used: ran unchanged / ran after a config
change (which key) / needed a code change (what) / not usable (why). This is what turns
a README's "untested on a second game" into a status.

| Date | Tool | Result | What was needed | Library fixed? |
|---|---|---|---|---|

## 4. The first hour and the first week

What START_HERE.md, the `ps2-new-project` skill, `tools/doctor.py` and
`tools/common/pin_target.py` got wrong, left out or made slower than necessary. Times
for each first-week gate (pipeline byte-identical, first function matched and linked
from C, first exact replay, first oracle test).

## 5. What the library did not have

Things this game needed that no doc or tool covered (another compiler's idioms, a debug
format reader, an IOP module pipeline, a container kind). Say where the new material
went in the library, or that it is still missing.

## 6. Costs

Measured build seconds, test seconds and tokens per lane type, to compare with
[../agents/model_tiers_and_costs.md](../agents/model_tiers_and_costs.md) and
[../recomp/performance.md](../recomp/performance.md).

## Sources

- Written by the second project as it goes. Until then this is a template with no
  evidence in it.
