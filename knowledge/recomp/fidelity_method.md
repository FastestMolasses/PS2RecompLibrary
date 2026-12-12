# Fidelity method: how a native port earns the word "original"

Use this when you start a native port of a decompiled PS2 game, when you review a
translation or a claim that something is "verified", or when you inherit port code
whose provenance you do not know. It states the rules that made the Extermination port
trustworthy and the history of what went wrong before they existed.

All rules here are **project conventions** unless marked otherwise. The evidence is the
source project's own record (docs and memory notes listed under Sources).

## 1. The standard

> Nothing counts as original until an original-instruction oracle or an original
> capture confirms it.

"Original-instruction oracle": an interpreter executes the original code and the test
compares the native translation with it ([original_instruction_oracle.md](original_instruction_oracle.md)).
"Original capture": a recording of the original game running (RAM, per-frame trace,
GS memory, audio state), compared row for row or byte for byte with the port.

Everything else (a comment, a doc, a function name, a passing build, a screenshot that
looks right, a test that passes without executing the original) is a claim.

## 2. The rules

### R1. The original code is the oracle; hardware timing is not

- **Do**: reproduce exactly what the game's code does, including the tick its logic
  counts (59.94 Hz fields in the example game). Do not reproduce timing that comes
  from the hardware rather than from the code: the disc drive answers at host speed
  (loads, module loads and streamed audio alike), the console's slowdowns and hitches
  are not emulated, and there is no CRT / scanline / interlace simulation.
- **Why**: the port runs natively; it is not an emulator. The code is what can be
  measured exactly; hardware latency can only be recorded from an emulator's model.
- **But keep measured hardware timing as an optional switch**, off by default, where
  the choreography visibly depends on it. *Extermination example*: the recorded
  per-read disc-drive timing reproduces the original's dialogue timing (an opening
  ends 21 frames earlier at host speed); it is a switch, and comparisons against
  recordings turn it on.
- **Symptom that sends you here**: a row-for-row comparison that is exact for hundreds
  of frames and then shifts by a constant number of frames after a load or a stream
  request. That is drive timing, not a logic bug.
- Game-code steps that happen to take time (a loader's own state machine, a load veil)
  are code: they stay.

### R2. A label is not evidence

- **Do**: read the definition, not the description. Before trusting or writing
  anything about a function, read the function (the byte-matched decomp C; the
  disassembly listing locally for a near-miss, never pasted anywhere).
- Labels that were wrong in the source project: port comments saying DECODED /
  VERIFIED / CONFIRMED; decomp thunk headers ("a 0x1000-aligned allocation" was the
  sound id resolver; "Subsystem init" was the audio stop-all); tool classifications
  (the splitter's "handwritten function" tag fired on a compiler idiom); twelve callers
  passing arguments to a function declared `void f(void)`; a headline progress metric
  that excluded a whole class by construction (71 % reading as 95 %).
- **Corollaries**:
  1. Validate a detector against a known positive before generalizing. A detector that
     finds nothing looks exactly like a clean codebase.
  2. Never size a class by a raw pattern count (20,019 raw hits were 11 real sites).
  3. A test that names a function only as a hook, a stub or an entry in an "ignored"
     set does not verify it.
  4. A wrong "fix" is worse than an honest unknown: mark port-side choices explicitly
     instead of dressing them as decoded.
- **Cost**: the single most expensive class of mistake in the project. One false
  filter was repeated to the user for hours as a "~97 % structural ceiling"; re-running
  the candidates recovered 33 of 33 "impossible" functions.

### R3. What counts as proof (and what each kind proves)

| Evidence | Proves | Does not prove |
|---|---|---|
| Byte-matched decomp C for the function | The C text is the original function | Anything about the port's translation of it |
| Near-miss C (`// NEARMISS`) | A readable body believed correct | Correctness: 9 near-miss bodies were found wrong by oracle lanes in one wave. Follow the listing where they differ |
| Original-instruction oracle, unit cases | The native function equals the original on those inputs: every compared field, every worker call, every scratchpad word | Fields the test does not compare (guard with write recording); callees that were hooked; that the function is called live |
| Original-instruction oracle over captured RAM ("whole world") | The original and the native agree on real game state, many frames | Paths the capture never takes |
| Capture comparison, row for row, in the live game | The wired port reproduces a recorded play | Functions the recording never executed |
| Frame-order trace comparison | The live call order per frame equals the original's | Values |
| GS memory / pixel comparison | The picture | Logic state |
| Receipt with a dependency fingerprint | The suite passed on exactly these sources | Anything after a dependency changed |
| Sanitizer fixture (ASan/UBSan) | Memory safety and the module's own contract | Fidelity. In the census "tests/*.c fixtures do not count" |
| Comment, doc, name, "it looks right" | Nothing | |

A row in a status table gets its status from the weakest link that is actually true:
translated + oracle-tested + *called live* + *reached by a compared recording*.

### R4. Fail-stop for missing workers

- **Do**: every callee of a translated function is an explicit *worker* (a function
  pointer in a table, named by the original address). A NULL or failing worker makes
  the translation return a fault that latches the original address; from then on the
  owning task does nothing. Unported arms of a state machine fault when reached.
- **Never** let a missing piece silently succeed, return a plausible default, or call a
  stand-in. "Stand-ins that silently succeed" are how a port drifts into fabrication
  while every test stays green.
- **Why**: a fail-stop turns "unknown gap" into a finite list with addresses (the
  census's hidden-gap list, [census_and_completion.md](census_and_completion.md)).
- **Symptom**: the run stops and prints an original address. That is the system
  working: port that function, do not paper over it.
- Deliberate substitutions are faults too. *Example*: if a behaviour frees the node the
  list walk saved as "next", the original would walk into freed memory; the native walk
  faults with the owner's address and a test asserts it, instead of "skipping the dead
  node" (which would be an invention).

### R5. Inert, not invented

- When you remove a fabrication whose original replacement is not ready, leave the
  thing **inert / static** and name the original function plus the roadmap item that
  will replace it. Do not replace one invention with a better-looking one.
- *Example*: an invented constant-spin fan became a static prop until the original
  owner was bound; an invented "Found: NAME" message line was deleted, not reworded.

### R6. Unwired until fully bound

- Unfinished original modules stay **built and tested but unwired** (or gated off)
  until all their original workers are bound. Never ship a live path that degrades play
  relative to what it replaces.
- Status words make this visible: a translation can be *verified-unbound* for weeks.
  That is honest and fine; "live with three stand-in workers" is not.

### R7. "Blocked" is a status

- When binding a module needs a worker or datum that does not exist yet, the step
  reports **BLOCKED** with the list of blockers ("each a missing worker or datum rather
  than a stand-in to add") and changes nothing on the live path.
- The source audit has several such entries; each later landed in dependency order.
  Pressure to "make progress" by adding a temporary stand-in is exactly how the first
  version of the port went wrong.

### R8. One storage, one translation

- Every original byte a subsystem owns exists **exactly once** in the port (a canonical
  state struct or byte view); every other module reaches it through an accessor and
  keeps no shadow copy. A unit test greps for shadow storage.
- Every original function has **one** translation, shared by all callers (header-only
  when that removes link dependencies). Private copies drift: ten private copies of one
  SDK dot-product leaf, five of a matrix product, and several host-float variants were
  found and reduced.
- Details: [translation_patterns.md](translation_patterns.md).

### R9. Enhancements are patches on top

- Ship two profiles from one codebase: **Original** (default; the only thing fidelity
  work measures) and **Enhanced** (improvements as named switches whose Original value
  reproduces the Original profile).
- A gameplay enhancement is a patch applied on top of a verified translated function,
  behind its switch. It is never a rewrite of that function.
- Restored cut content comes from the disc only (documented, decoded entries), one
  switch each. Enhancement work waits until fidelity work is done.
- Keep a registry of every option with its Original value and every pending user
  decision.

### R10. Claims are narrow, exact and relative to the reference

- State exactly what a test covers and what it does not ("successful spawn status for
  six spawn kinds and four initial states"; "does not assert parity for the other
  fields"). Quote numbers only from the cited evidence.
- All accuracy claims are **relative to the emulator's recordings** when no console
  was measured. Say so in the public list.
- Keep a public, evidence-backed features list with status tags (VERIFIED: proven and
  live; PARTIAL: says what is and is not covered; PLANNED: not advertised), updated in
  the same commit as the work.

### R11. One status vocabulary

| Status | Meaning |
|---|---|
| live | bound, called from `main` with no test switch, exercised by a compared run |
| verified-unbound | translation passed an original-instruction oracle; the live path does not call it |
| unverified | a translation exists; no run executed the original against it |
| stand-in | the live path runs a substitute; the row names what runs instead |
| boundary | a named platform service replaces the original mechanism (SDK, driver, GS packet build, disc reads) |
| missing | nothing ported |

## 3. History: what went wrong, and how it was caught

*Extermination record; the numbers are from its memory notes and audit docs.*

1. **The port was written before the decompilation recovered the functions it cited.**
   Earlier sessions added features from observation and labelled them DECODED /
   VERIFIED. The project instructions file itself (~500 lines) was rewritten because
   its "feature claims were largely unverified or wrong".
2. **Claim audit.** `audit_claims.py` extracted every confidence claim and bucketed it.
   First run: 457 claims, 177 ungrounded (citing a stub or nothing). A case-sensitive
   regex undercounted by about 4.5x (half the code wrote "decoded" in lowercase). Two
   rounds over 671 claim-instances produced **110 corrections**; five rounds in total
   reached **207**. Real gameplay bugs among them: an invented idle wobble on a prop
   (the engine's idle state touches no transform), an enemy's "death" clip that was its
   knockdown reaction, a symmetric scatter where the engine draws one-sided, a missing
   hurt sound, aim panning 50 % too fast.
3. **Round 2 overturned a round-1 "correction".** Round 1 read one compare in a
   function and gated a gameplay rule on it; round 2 followed both branch targets and
   found the compare fed a different list entirely. Hence: at least two rounds, and
   verify a reversal yourself before accepting it.
4. **The first-level audit** (eight read-only slices plus an adversarial check of every
   high-severity finding) found: the pieces were largely verified, but *nothing in the
   live build called them*; after first control almost everything interactive ran on
   legacy stand-ins, many fabricated. The level could not be progressed. The fix was
   wiring (a live scene coordinator), not more translation.
5. **The census found overstated "live" rows.** Of 187 rows first classified live, a
   critic found 11 overstated; a later recount by reading moved 15 live rows down
   because the named test only hooked or modelled the address ("live copies that no
   oracle checks").
6. **Oracles can be wrong together with the code they test.** The first interpreters
   computed floats with host formulas; when the measured model arrived, 67 of 116
   interpreter classes disagreed with it. One translation had a sign error that had
   been *fitted to the old oracle* (accumulator minus product versus product minus
   accumulator). See [../ps2/ee_float_model.md](../ps2/ee_float_model.md).
7. **Tooling that silently produced confident wrong output**: wave scripts that
   interpolated objects into prompts (agents received `[object Object]` and
   self-selected targets); a detector that returned zero on the function it was written
   for; a multi-compiler sweep advertising builds that did not exist.

**Tell-tale**: when everything is green and the game is visibly wrong, the tests are
checking the port against itself.

### 3b. Translation defect classes found late (2026-12, port finish-line lanes)

Each hid behind green tests; each is a rule for the next port. Evidence: decomp inbox lines
`fin-caps4/6/14/16/18`, `baseline-zero`, `lside-fix`, `chain-fix`; port `docs/FINISH_LINE.md`.

- **A working copy stored back at the end must be published before any callee that reads the
  global** where the original's store comes first (a stale flag word made a spawn call pick an
  extra actor; nothing faulted, only the actor count showed it).
- **A gate the original reads as a live memory byte** during an object walk must not be replaced
  by a dispatch variant derived from that byte at the frame's start: a script earlier in the same
  walk can set it a tick sooner (symptom: a 1e-3 float drift growing over thousands of frames;
  bisect with RAM captures at spaced rows, fit the switch tick in a few lines of float32).
- **One original word in two storages** (a record field and a pose host's copy): every original
  routine that writes the record must write the record, not only the cache, and every host
  refresh that borrows a field for its own step must put it back when the original it stands for
  does not write it. A same-frame reader (a camera ceiling probe) sees the borrowed value. Find it
  with an emulator write watch (PC and return address) armed on the frame, then print the same
  points in a scratch port build.
- **Storage between stages:** a word that has its one storage elsewhere between engine stages (a
  stage loads it into the record and stores it after) must be written THERE by a writer running
  between stages, or the next load erases the write (a hit set the flag but never damaged).
- **Values copied from a per-call original read into a load-time asset** (a weather flag word
  baked into a scene manifest) are right on the exported visit and wrong on another visit: bind
  the original's live read. A callback-words store (a +0x34-style contact slot) needs a route
  audit (grep stores of address constants).
- **A value the translation reads but nothing assigns** (always 0) and **a value computed but
  dropped by the commit step ("no port storage")** are the two classes of false port.
- **Callee reorder claims** ("neither reads what the other writes") are claims: an oracle with
  symmetric scripted callee writes catches every reorder whether or not the real callees commute;
  restore the original order instead of proving commutation. A long continuous comparison exact on
  position, heading, rand and vitals says nothing about call order or scratch publication (a
  zeroed Euler X/Z at a scratch vector passed 676k exact ticks).
- **Caches keyed by original address that hold host pointers into a loader's storage** must not
  outlive it (a reload gets fresh memory; the cache reads freed bytes); a side beat that enters a
  screen, leaves and re-enters is the test that finds it.
- **A shared memory map that latches a miss as the caller's fault** poisons a caller that asks
  first and falls back to its own words: ask without latching, or clear only the miss you caused.
- **Check every translated store reaches the record later original routines read** (a byte kept
  only in a port-side copy left a pose-table index at 0); animation state leaks into other systems
  (the selected clip moves the hip, which feeds camera and collision probes).
- **Do not trust an expected-failure wrapper that pins a whole signature**: re-run a strict
  oracle's long-standing failure list two by two (old/new owner x old/new harness): one of six
  "confirmed" defects was the bridge's own gap. Observation patches kept as doc diffs rot:
  regenerate from a patched scratch copy with `diff -u` and keep each observation point's meaning.
- **Hooks that host libm on both sides prove nothing** about values (host sinf/atan2f/sqrtf differ
  from the EE SDK by 1 ulp on real cases): answer hooks with a translation proven against the
  original instructions and check with a last-bit mutation. A host I/O short count can hang
  original code: retry the remainder, then report failure. Overlays share addresses: count an
  overlay row only for a test naming it. A sitecustomize fetch tracer proves an oracle really
  executed the original entry. A boot/flow oracle should hook every callee and feed both sides the
  same scripted inputs, comparing the drawn-screen hint per frame; prove a dispatch arm
  unreachable by scanning every setter call site in ELF + overlays and resolving the argument
  register within the call's block. A scripted callee boundary (v0 only, no stores) can stand for
  an untranslated UI screen. Original SDK card code run from the ELF alone needs a boot RAM
  snapshot.
- **Static proofs for "does anything wait for a button?":** list the script handler table, check
  each handler and direct callees for pad reads, scan every script record for the one variant
  whose wait is not timed.
- **Before closing doors (or any entry path) as a class,** list every reader of the entry byte: a
  shared path proven equal does not cover rooms whose overlay or boot code reads it.
- **Post-movie / blocking-call frame ownership:** after a blocking call that consumed the vblank
  the original's loop reaches its next top in the same field, so a port starting every step on a
  new field adds one field after it.

## 4. Auditing claims (procedure)

1. Extract every claim mechanically (case-insensitive) with the function it cites and
   that function's real status in the decomp
   ([tools/testing/audit_claims.py](../../tools/testing/audit_claims.py)).
2. Bucket: CHECKABLE (cites recovered C: verify against it), UNGROUNDED (cites a stub
   or nothing: downgrade the wording, it rests on observation), DATA.
3. Fan out one reviewer per subsystem over disjoint files; the reviewer reads the
   cited original function end to end, including where branches go.
4. Run at least two rounds. Round 2 re-checks round 1's reversals.
5. Stamp audited claims (a dated marker in the comment) so the next run lists only
   unaudited ones.
6. Placeholders honestly marked "approximate" are not the audit surface. The confident
   labels are.

The same audit, turned on the **tests** instead of the comments, is what later found the
defects a passing suite had missed in the emulator tooling: for each claim name what its
test compares and over which ticks, compare against a reference the instrument does not
touch, compare whole end state where a digest or a few row words were compared, give
every check a control that must fail, and keep a status per claim (proven, proven with
limits, disproved, untested). Method and what it found:
[../lessons/what_paid_off.md](../lessons/what_paid_off.md) section 19.

## 5. Reviewing a translation adversarially

Ask of every translation and its test:

- **Callee set**: is every call target either executed as original code or hooked, on
  both sides the same way? (`check_callee_set`.) Any call through a register?
- **Write coverage**: does the test compare every byte the original writes?
  (`record_writes` + `assert_covered`.) Scratchpad words included?
- **Inputs**: which globals and scratchpad words does the routine *read*? Are they
  seeded from a capture or randomized? An unseeded input shows up later as "wrong
  data".
- **Branches**: does the default run take both outcomes of every conditional branch
  inside the translated routines? If one is unreachable by construction, is that
  stated?
- **Operand order and width**: minuend/subtrahend of multiply-subtract, signed versus
  unsigned loads, 16-bit stores, 64-bit registers in soft-float code.
- **Bits**: floats compared as bit patterns, not within a tolerance. A tolerance is
  allowed only where the *reference* was printed with limited precision, and then the
  bound is stated with its measured maximum.
- **Hook honesty**: does a hook only record and script, or does it compute something
  ("simulate") and thereby assert a claim about the callee?
- **Vacuity**: would the test still pass if the native function did nothing? (Counts
  per outcome class; a negative control; one deliberate mutation.)
- **Liveness**: is the function reachable from `main` in the shipped build, measured
  (an instrumented call-graph run), not inferred from the Makefile?
- **Near-miss sources**: if the decomp C is a near-miss, was the listing followed
  where the two differ?

Reviewer and author must be different contexts; give the reviewer the code and the
original, not the author's conclusion.

## 6. Mutation checks: useful, and they must be bounded

- **Use**: after a translation passes, apply a handful of deliberate single-operation
  mutations (swap operands of a cross product, flip a choice, change a row step) and
  confirm the oracle fails for each. Run once, record the list, revert.
- **Do not** loop "sweep until no non-equivalent survivor". *Measured*: three rounds on
  one wave (the last about 13 million subagent tokens) still left fresh survivors in
  every lane (33 of 56 in one sweep), default test runs grew to 15-60 s CPU, and **not
  one survivor was a mistranslation**: each was a test blind spot at a site reviewers
  had already confirmed. Each fresh sweep samples a new corner of an effectively
  unbounded mutant space.
- **Bounded close-out**: kill every survivor already *named* (reusing the sweeps'
  killing inputs); make the claim exact ("M tried, K killed, E proven equivalent;
  covers these mutants only"); keep the default budget by moving bulk behind the full
  switch; one verification pass; record new spot-check survivors as documented known
  gaps unless they reveal a real mistranslation.
- Template: [tools/testing/examples/mutate_bounded_example.py](../../tools/testing/examples/mutate_bounded_example.py)
  (a fixed 40-mutant list, 15 s bound each, JSON results).
- **Cost**: days of compute and reviewer attention with zero defects found.

## 7. Negative controls and pinned divergences

- Keep a **negative control** where a rule was contested: a variant of the oracle with
  the rejected rule that must *fail* on captured data (*example*: a truncating division
  that cannot reproduce a captured light colour, proving the round-to-nearest rule).
- **Pin known divergences**: a test that documents existing differences lists them as
  `EXPECTED` and fails both when a new divergence appears and when a pinned one
  disappears (then the doc and table are updated).
- **Expected-failure wrappers** pin the exact failure signature of a strict oracle
  that fails by design, so the sweep can still run it.

## 8. Checklist for a new project

1. Write R1-R11 into the port's standing instructions on day one.
2. Stand up the oracle before the first translation ([original_instruction_oracle.md](original_instruction_oracle.md)),
   on a measured float model ([../ps2/ee_float_model.md](../ps2/ee_float_model.md)).
3. Record a route of the original and run a census before estimating
   ([census_and_completion.md](census_and_completion.md)).
4. Give every translation the worker-table / fail-stop shape from the first one
   ([translation_patterns.md](translation_patterns.md)).
5. Schedule a claim audit whenever code predates the decomp of what it cites, and an
   audit of what the tests can see (section 4, last paragraph) before the fidelity list
   is published.
6. Keep the public fidelity list and the options registry from the first verified
   behaviour.

Related: capture recipes in `knowledge/emulator/`; port layering in
[architecture.md](architecture.md); agent review practice in `knowledge/agents/`.

## Sources

- extermination-port: `CLAUDE.md` ("Fidelity rules", "Two profiles", "Verification"),
  `docs/FIRST_LEVEL_AUDIT.md` (sections 1-4 and status updates), `docs/FIRST_LEVEL_CENSUS.md`
  (sections 1.2, 1.4), `docs/CENSUS_STANDINS.md`, `docs/CENSUS_UNVERIFIED.md`,
  `docs/PORT_PROFILES.md`, `docs/FIDELITY_FEATURES.md` (preamble, status tags),
  `docs/SCENE_COORDINATOR_DESIGN.md` (fail-stop and canonical-storage decisions),
  `docs/EE_FLOAT_MODEL.md` section 5, `docs/RAND_ORDER.md` section 3,
  `tools/audit_claims.py`, `tools/mutate_aim_fire_leaves.py`.
- Extermination (decomp): `CLAUDE.md` ("Current goal"), `docs/PROGRESS.md` (session 86
  notes on claim audits and tooling defects), `docs/HANDOFF_HISTORY.md` (mutation
  close-out, near-miss corrections).
- Project memory: `port-claims-unreliable.md`, `label-is-not-evidence.md`,
  `first-level-fidelity-priority.md`, `mutation-sweeps-bounded.md`,
  `faithful-experience-not-hardware.md`, `port-two-profiles.md`.
- Decomp inbox 2026-12-07/08 `fin-caps*`, `baseline-zero`, `lside-fix`, `macos-complete-4/5`.
