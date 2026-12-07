# Census and completion: measuring "done"

Use this when someone asks "how much of the game is ported?", when you plan translation
and binding phases, or when a port fail-stops on a path nobody recorded. It describes
how the Extermination port turned "the level is done" into numbers: which original
functions can run, which did run in a recording, and what the port does for each.

Tools (all `reference`: worked examples to adapt): [tools/testing/census/](../../tools/testing/README.md)
(`route_census.py`, `game_census.py`, `cut_content_census.py`), `level_readiness.py`,
`level_oracle_audit.py`. Rules behind the status words: [fidelity_method.md](fidelity_method.md).

## 1. Why a census

- **Project convention**: completion is a ratio over *original functions*, each with one
  status word backed by named evidence. Labels and old claims are never counted.
- **Why**: before the census, "the first level works" was a belief. The first census
  showed 706 game functions on the first-level route and 187 of them live (an upper
  bound: a critic found 11 overstated). It also showed where the work was: 325 rows
  were *verified but not bound*; the missing work was wiring.
- **Tell-tale that you need one**: progress reports list modules ("camera done, doors
  done") instead of a denominator.

## 2. Three scopes, three tools

| Scope | Question | How the denominator is found | Tool |
|---|---|---|---|
| Route census (per level) | Which original functions execute on the recorded route through this level? | Dynamic: breakpoints over a replayed route | `route_census.py` |
| Whole-game census | Which functions can the game reach at all, did any kept recording run them, and are they ported? | Static reachability + dynamic coverage of every kept recording + port scan | `game_census.py` |
| Content census | Which data (dialogue, cues, scenes) can no code path request? | Static pairing of records with the only code that reads them | `cut_content_census.py` |

## 3. The route census (dynamic)

**Method** (*tool behaviour: the emulator's debugger; measured in the source project*):

- Candidates: every function entry of the boot ELF (from the decomp's function list)
  and of the resident overlay (at its *runtime* address; count overlay hits only while
  that overlay's id is the resident one).
- Each candidate gets a **one-shot exec breakpoint**: on a hit, record the address with
  the label and frame, remove the breakpoint. Every function costs one pause per label.
- **Re-arm all entries at the start of every label** (startup phases, then each route
  beat from its recorded source snapshot), so each label has its own complete set and
  you get a per-beat table for free.
- Only the EE is paused; no memory is written; no save state is written.
- **Determinism checks**: run the startup twice (pass A against a fresh pass B, same
  frame counts), replay each beat against its recorded trace, re-run two beats. Report
  the union over passes per label. *Measured*: pass B added a couple of dozen periodic
  SDK functions at the last frame of one label, all of which pass A also ran later.
- Result in the example game: 1,184 functions executed on the first-level route
  (447,056 bytes, 111,764 instructions); 478 were platform boundaries.

**Known gaps of the method** (write them into the census doc):

- A function whose entry ran *before* the first label started is missed (the main loop
  itself).
- Jump-table case coverage is not measured: a dispatcher counts as one function.
- Beats that leave the level (the exit) pull in the next area's code at overlapping
  overlay addresses: keep them out of the level's report and compute a *delta*.
- Later levels are censused as **deltas** ("what this route adds beyond every earlier
  label"); a delta-only inventory hides functions that ran in earlier transition work
  but were never translated. Use all rows, not just the new ones, when planning.

## 4. Classifying each row (what the port does)

For every executed function, find the port's evidence by its address in every spelling
(a function named after the address, worker names, addresses cited inside the body),
then **read** it:

- **Translation**: a port function named after the address or a translation header
  that cites the function's own internal addresses. A comment citing the address is not
  a translation.
- **Verification**: an original-instruction test (or a capture comparison) that names
  the function *and executes it*: an entry run, or an unhooked callee inside an
  executed caller that the native side also translates. Scan each named test for the
  address in hook tables, `ignored` sets, worker dicts and leaf models; a hit there
  means "not verified by this test". Sanitizer fixtures do not count.
- **Live**: *measured, not inferred*. Rebuild the live link line with function-entry
  instrumentation and a caller/callee edge recorder (scratch only), run the headless
  live checks, and call a translation live when it executed on a path from `main`
  with the test-only modules cut.
- Status words: live, verified-unbound, unverified, stand-in (name what runs instead),
  boundary, missing (see fidelity_method R11).

**Boundaries**: decide once, by address range, which original code a platform service
replaces (SDK/kernel/libc, pad, disc, memory card, movie decoder, sound driver
internals, GS/VIF packet build, IOP services). A function inside a boundary range that
nevertheless carries a translation is classified normally.

**Recount after every binding step**, and sample-check the recount (re-read ten changed
rows end to end: body, test case code, live call site). *Example*: one recount changed
226 rows; 15 went **down** from live because the named test only hooked the address.

## 5. Ledgers

- The census doc holds one row per function: address, name, status, port module,
  evidence (test + capture), and for stand-ins what runs instead. It is the reviewed
  ledger; the machine JSON is ignored local data.
- Focused ledgers for the uncomfortable classes:
  - **stand-ins**: each with the translation that will replace it, its oracle evidence
    and the binding plan. Target: zero.
  - **unverified**: each checked against the original; pin every known divergence
    (`EXPECTED`) so the test fails when one appears *or disappears*.
- Group gaps into **lanes** in dependency order (stage, then collision, then floor,
  then owners, then camera, then render). A lane is done only when its beats reproduce
  the recordings in the live comparison.
- *Progress in the example*: 187 live of 706 at the first census; 640 after the binding
  chain (90.8 % of non-boundary instructions); 703 with no stand-in and nothing missing
  two days later (96.4 %).

## 6. The whole-game census

Purpose: the port fail-stops at any unbound function, so the unknown gaps must become
a finite list **before** players find them.

**Static reachability** (*our method; over-approximating on purpose*):

- Functions: the decomp's list for the boot ELF; each overlay's functions at runtime
  addresses.
- Edges: direct calls; tail jumps and branches into another function; address constants
  built in code (a high/low pair whose value is a function entry).
- Roots: the entry point and **every data word equal to a function entry** (behaviour,
  script-op, effect, task, owner and spawn tables), scanning *all* boot data outside
  code bodies and each overlay's header and data. A boot data word inside the overlay
  arena is credited to every overlay with an entry there.
- **Validate the detector on known positives first.** Two bugs found that way: the
  first version scanned only an overlay's own data and missed three overlay functions
  referenced from *boot* spawn tables; it also missed a function reached only by a
  branch from another function and an interior piece of a larger function.
- Cross-check: every function the route censuses and the replays saw executing must be
  statically reachable (16 exceptions were explained).

**Dynamic coverage**: replay every kept recording with inline count probes on every
entry (no observer effect), stopping every N vsyncs to read the hit list and the
resident overlay id; compare each replay's end state with the recording's (the probes
must not change the replay). Resumable: one JSON per recording.

**Port coverage** (mechanical): *translated* = a function defined in the port whose
name ends in the address; *bound* = the address as a constant in code (dispatch cases,
binding tables); plus the reviewed ledgers. Comment-only citations and call shims do
not count.

**Classes**:

| Class | Meaning |
|---|---|
| P | ported (translated and/or bound) |
| A | executed by a recording, not ported |
| B | reachable, never executed by any recording, not ported: **the hidden-gap list** |
| C | reachable, handled another way (boundary, stand-in) |
| D | statically unreachable |
| X | not code |

*Example final table*: P 2,487, A 0, B 0, C 546, D 368 over 81 recordings (899,143
vsyncs, 4.17 h of game time, every replay exact).

**The mechanical scan can say "ported" falsely.** A hook's callee address appearing as
a constant counted as *bound* although the live host did not serve it; the run stopped
at "unbound worker". Fix: a reviewed ledger row (`missing`) overrides a mechanical
*bound*. Read the rows that matter.

## 7. After (B) is empty: the finish-line list

An empty hidden-gap list says every reachable function has port code. It does not say
the code was ever *run live against the original*. The finish-line list is built from:

1. **Ported but never executed by any recording** (a query over the census JSON:
   class P and not executed). *Example*: 191 functions, 99,280 bytes: oracle-tested at
   best.
2. **Per-recording hit lists**: what no recording does at all (nobody dies, nobody
   loads a save, a weapon class is never fired, a status effect never triggers).
3. **Static reading of the port's fail-stop sites**: fixed binding tables that fault on
   an unlisted callback, catalogue gates, explicitly untranslated arms.
4. **Worker slots no code fills**: ask the compiler for the AST of every built source;
   per worker struct, list slots some code reads and no initializer or store fills.
   Each must be in a ledger with a verdict (`dead:` or `boundary:` plus evidence); a
   new unfilled slot fails the check ([tools/testing/unfilled_slots.py](../../tools/testing/unfilled_slots.py)).
   *Lesson*: a name scan (`.w_X =`) missed positional
   initializers and produced 37 false leads out of 50; validate on a known case
   (remove one real store and expect the report).
5. Open items from the subsystem docs.
6. **The disc-only release gate**: every file the port opens, made from the player's
   disc alone by one command on empty checkouts
   ([../assets/disc_only_assets.md](../assets/disc_only_assets.md)). The first project
   found 120 of 195 export steps reading emulator captures when it first checked, late.

Each row: ID, what a player does to get there, original addresses, port status,
effort, **how to prove it** (a short capture of the original, named), lane.

| Priority | Meaning |
|---|---|
| Critical | a normal playthrough will very likely hit it: a fail-stop, or core behaviour no recording has proven |
| Likely | a thorough run can hit it |
| Rare | off the normal path, by-design boundaries, decisions |

- Keep a table of **captures to make on the original**, each a short take that proves
  named rows; a long thorough play can cover many on purpose.
- A **finder** (forced states, constructed starts, sweeps from every start card) is how
  you locate faults quickly. Mark its results "finder, not evidence": only a played
  original capture or an oracle closes a row.
- Strike rows as lanes land them; re-run the "never executed" query whenever a new
  recording is kept.

## 8. Evidence receipts and readiness maps

- **Receipt** (`level_oracle_audit.py`): run a fixed inventory of oracle suites
  serially in a clean environment; per suite store mode (quick/full), exit code, UTC
  time, elapsed time, private log path and a SHA-256 over the suite's whole local
  dependency closure (Python imports, native sources named in the test, transitive
  headers). The fingerprint is checked before and after the run; only a wholly passing
  run publishes; a changed dependency makes the receipt stale. The committed JSON
  contains no game bytes.
- **Readiness map** (`level_readiness.py`): joins route censuses, ledgers, source
  definitions and current receipts into L (live) / V (verified) / U (unverified) / M
  (missing) per level, with rules worth copying:
  - definitions only: calls, declarations and address comments do not count;
  - an entry gains "verified" only if its native definition is in a passing receipt's
    dependency closure; hooks, callee policies, size tables and labels grant nothing;
  - function keys include the resident overlay (the same address in two overlays is
    two functions);
  - "L in an earlier level" does not certify a new route;
  - a boundary never becomes verified through a hook or a range label;
  - "M" is a conservative audit queue, not proof that nothing exists.

## 9. Content census (cut and unreachable data)

- Pair each data record (message records, voice and stream cue tables, script records)
  with the *only* code paths that can request it, proven by scanning every call site of
  the requesting functions in the boot ELF and every overlay.
- Record each call's statically proven constant argument or "unknown" (a small
  constant tracer over the instructions before a call, honouring delay slots, branch
  targets and call clobbers; it has synthetic unit tests).
- State the limit: a call through a function pointer, or code writing a request block
  directly, is not excluded. Results feed the "cut content" list; only decoded entries
  may become switches.

## 10. Checklist for a new project

1. Record a route (closed-loop beats from snapshots) before translating in bulk.
2. Run the route census; classify by reading; write the ledger with the status words.
3. Plan lanes from *missing / unverified / stand-in* (translate) and *verified-unbound*
   (bind) in dependency order.
4. Recount after each binding step; measure liveness with an instrumented build.
5. When levels are done: static reachability + dynamic coverage of every kept
   recording; drive (B) to empty.
6. Then the finish-line list with proving captures; let the user's own thorough play be
   the last recording.

## Sources

- extermination-port: `docs/FIRST_LEVEL_CENSUS.md` (sections 1.1-1.6, 4), `docs/WHOLE_GAME_CENSUS.md`
  (sections 1-2), `docs/WHOLE_GAME_LEDGER.md` (header), `docs/CENSUS_STANDINS.md`,
  `docs/CENSUS_UNVERIFIED.md`, `docs/LEVEL_ORACLE_AUDIT.md`, `docs/LEVEL_READINESS.md`
  ("Evidence rules"), `docs/FINISH_LINE.md` (sections 1-3, 7, 9, 15, 19),
  `tools/level_oracle_audit.py`, `tools/level_readiness.py`, `CLAUDE.md` ("Where the
  state lives").
- Extermination (decomp): `tools/route_census.py`, `tools/game_census.py`,
  `tools/cut_content_census.py`, `tools/test_cut_content_census.py`.
- Project memory: `first-level-census.md`.
- port `docs/DISC_ONLY.md` ("The one command"); decomp `docs/LIBRARY_INBOX.md` (2026-12-07)
