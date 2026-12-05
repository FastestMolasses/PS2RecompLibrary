# The principles (read this first, it is short)

Use this when you start work on any PS2 decomp or recomp, or when you are about to
write down a conclusion. Each principle below cost the Extermination project days or
weeks before it was a rule. The detail lives in the linked docs.

## About evidence

1. **One failed source shape is not a proof of impossibility.** Every "the compiler
   cannot emit this" verdict the project recorded was later overturned (mwcc
   branch-likely, ee-gcc forward branch-likely, jump-table dispatchers, three "proven
   impossible" functions). Write a wall as a *mechanism with preconditions*, and grep
   your own matched corpus for the pattern before recording it.
   → [compilers/walls_and_overturned_walls.md](compilers/walls_and_overturned_walls.md)

2. **A label is not evidence.** A comment that says DECODED / VERIFIED / "original" is a
   claim. Read the definition (the original function), not the description. Behaviour
   counts as original only when an original-instruction oracle or an original capture
   exercises it. Audits of the port's own comments found hundreds of wrong claims,
   including features earlier agents had invented.
   → [recomp/fidelity_method.md](recomp/fidelity_method.md)

3. **Suspect your pipeline before the compiler.** When a whole category of functions
   resists (all float users, all jump tables, everything touching one symbol), the cause
   is almost always a tooling artifact: an invented or missing symbol, a flag that did
   not reach one stage, an expected object built differently from how the original
   object was built. Seven input defects each looked like a compiler wall.
   → [decomp/playbook.md](decomp/playbook.md), [decomp/splat_and_symbols.md](decomp/splat_and_symbols.md)

4. **Trust no metric until you have audited it.** A 100% object can still link to the
   wrong binary; an oversized function can read 100%; a stale object can stand in for a
   compiled one; a skipped gate is a failure, not a pass. Gate on bytes (the linked ELF),
   sizes and provenance, and run a clean build before quoting a number.
   → [decomp/metrics_and_gates.md](decomp/metrics_and_gates.md)

5. **When two measurements of the same thing disagree, the disagreement is the
   finding.** Do not average, do not take the pessimistic one. Keep exactly one function
   that builds "the expected object" and make every tool call it.

6. **Re-measure everything an agent reports.** Agents inflate scores and silently drop
   work. The integrator recomputes every percentage; the input list is diffed against
   the returned list and the gap is requeued.
   → [agents/lane_briefs.md](agents/lane_briefs.md)

## About the port (recomp)

7. **The original code is the oracle; hardware timing is not.** Reproduce exactly what
   the game's code does (including the 59.94 Hz tick its logic counts). Do not reproduce
   disc seek times, slowdown or CRT behaviour by default; make them optional switches.

8. **Missing things fail-stop.** An original worker that is not translated yet faults.
   It never silently succeeds and is never replaced by an invented stand-in. Unfinished
   modules stay built and tested but unwired until every worker they call is bound.

9. **A drift that looks like wrong data is usually a missing input.** Before suspecting
   an exporter or a translation, tabulate every word the original reads at that point
   (scratchpad words, globals written by another module, the random-number order, the
   pad block) from a per-tick emulator table.

10. **Compare against recordings every frame, from New Game.** Per-beat checks that
    start from save cards cannot see state carried from earlier in the game. The
    continuous chain from the title screen is the test that catches it.
    → [emulator/determinism_and_replay.md](emulator/determinism_and_replay.md)

11. **Enhancements are switches over the verified translation.** The Original profile is
    the default and the only thing fidelity work measures; every enhancement has an
    Original value that reproduces it exactly.

## About assets

12. **Every extractor needs a repacker, and byte-identical round trip is the proof.**
    A format is understood when loose files rebuild the original container, and the
    containers rebuild the original disc image, bit for bit.
    → [assets/re_method.md](assets/re_method.md)

## About process

13. **Build the instruments first.** The debugging emulator fork (exact frame stepping,
    per-tick tables, probes without observer effect, deterministic replay) and the
    original-instruction oracle paid for themselves many times over, and both arrived
    late. On the next project they exist on day one. Audit the instruments too: a
    passing suite had proved that runs agreed with each other, not with the unobserved
    machine (section 19 there; [emulator/exactness.md](emulator/exactness.md)).
    → [lessons/what_paid_off.md](lessons/what_paid_off.md)

14. **Nothing may live only in chat history.** State, decisions and lessons go into
    files in the same session: a short HANDOFF that is replaced (not appended), an INDEX
    that says which doc answers what, and registries generated by tools rather than
    edited by hand.
    → [agents/docs_system.md](agents/docs_system.md)

15. **Restore green before exploring.** Revert to the verified state first, then pursue
    a lead as its own scoped change with its own verification. Validate a build-wide
    change by rebuilding every already-matched object both ways and comparing hashes.

16. **Bound open-ended sweeps.** "Sweep until dry" never converged (mutation testing,
    claim audits). Close out on named survivors and exact claims.

17. **Disc-derived material never enters a repository, a doc, a comment or an external
    service.** The repo holds only original code and tooling; every user generates the
    rest locally from their own legal copy. This is what keeps the work shareable.
    → [agents/legal_and_safety_rules.md](agents/legal_and_safety_rules.md)

18. **Get the user's standing decisions on day one.** Profiles, what "faithful" means,
    recording rules, deletion rules, dependency policy, test length, who may push. Each
    of these was decided mid-project here, after work had been done the other way.
    → [agents/memory_lessons.md](agents/memory_lessons.md)

## Sources

Extermination decomp `CLAUDE.md`, `docs/PS2_DECOMP_PLAYBOOK.md`,
`.claude/skills/orchestrator/SKILL.md`; port `CLAUDE.md`; the project memory index.
