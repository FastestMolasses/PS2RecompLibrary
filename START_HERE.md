# Start here: a new PS2 game

Use this on day one of a new PS2 decomp/recomp. It is the short operational checklist;
the reasoning, the gates for every later phase and the effort estimate are in
[knowledge/lessons/next_project_plan.md](knowledge/lessons/next_project_plan.md).

The rule behind the order: **build the things that execute the original (the
byte-identical link, the oracle, the scriptable emulator, continuous recordings) before
the things that imitate it (the port)**, and measure against the whole game from week
one. In the first project the port's correctness rested on tools that arrived on days
124 to 164 of 198; everything built before them was audited or redone.

## 0. Before any code: decisions from the user

Ask the 14 questions in
[next_project_plan.md section 2](knowledge/lessons/next_project_plan.md#2-day-one-decisions-to-get-from-the-user)
(scope and finish line, evidence bar, profiles, legal posture, assembly bodies, near-miss
C, compilers, recordings, emulator permissions, tests, compute, deletion, docs,
third-party code). Write the answers into the project's `CLAUDE.md`. The standing
decisions the first project accumulated are catalogued in
[knowledge/agents/memory_lessons.md](knowledge/agents/memory_lessons.md).

## 1. Create the project (day 1)

```bash
python3 ~/Developer/PS2RecompLibrary/tools/new_project.py --name "<Game>" --serial <SLUS-12345> --dest ~/Developer/<game>-decomp --library-access
```

This copies the templates (project instructions, docs skeleton, strict `.gitignore`,
`ps2project.toml`, toolchain container files, the orchestrator skill, lane briefs), the
leak guard and the decomp tool folders into a new folder, and fills in the names. It
copies; nothing links back to the library. Then:

1. Put the user's own disc image where `ps2project.toml` says (`iso/`, ignored by git).
2. Characterize the target and **pin it** in `CLAUDE.md` and `ps2project.toml`: serial,
   boot ELF name, SHA1/SHA256, size, load address, entry, `gp`, sections, whether
   `.symtab`/DWARF exist, the `.comment` compiler string, how run-time code is loaded
   (overlays/modules). Guide: [knowledge/compilers/identify_compiler.md](knowledge/compilers/identify_compiler.md).
   Symbols present or absent, and which compilers, set the whole matching budget.
3. Wire the project to the library (skills and folder access): pass `--library-access`
   to `new_project.py`, or see [USING.md](USING.md) for the other ways and the token cost.
4. Confirm the leak guard runs before every commit and that nothing disc-derived is
   tracked ([knowledge/agents/legal_and_safety_rules.md](knowledge/agents/legal_and_safety_rules.md)).

## 2. Week one: four lanes in parallel

| Lane | Do | Exit gate | Read / copy |
|---|---|---|---|
| **A. Pipeline** | toolchain container; splat; expected objects through one normalized builder; compile; objdiff; link with assembly fill; run-time modules; one-command gate; a source unit per function; status table derived from the build. Then **audit the pipeline before any matching wave**. | boot ELF and every module byte-identical from a *clean* build; one trivial function at 100% that the linker really takes from compiled C; honest counts (matched / near-miss / stub) against the whole population; one-unit rebuild under 10 s | [toolchain_setup](knowledge/compilers/toolchain_setup.md), [pipeline](knowledge/decomp/pipeline.md), [metrics_and_gates](knowledge/decomp/metrics_and_gates.md), [splat_and_symbols](knowledge/decomp/splat_and_symbols.md), `tools/decomp`, `tools/overlay` |
| **B. Reference** | clone and build the debugging emulator fork (its repository: [debug_fork.md section 12](knowledge/emulator/debug_fork.md#12-where-the-fork-lives-and-getting-it-for-a-new-project)); write the game's profile for it (main-loop top, loop counter, pad word and latency, RNG state: `config/pcsx2-agent-profile.json`, [debug_fork.md section 5](knowledge/emulator/debug_fork.md)) and fill `[emulator]` in `ps2project.toml` (the checkout, the user's BIOS folder, one base ini, the project's run lock); base save states; the recorder; ask the user for a continuous take of the first hour; coverage probes over each take | a take of the first area replays exactly twice, also under load; RAM snapshots exist for the oracle; the main loop's per-frame call order is measured | [knowledge/emulator/](knowledge/emulator/debug_fork.md), `tools/emulator` |
| **C. Oracle** | bring up the EE interpreter and float model on one snapshot; an oracle for a pure function, then one with callbacks, then a per-frame stage | an original function runs unmodified over captured RAM in seconds, and the test fails when the translation is perturbed | [original_instruction_oracle](knowledge/recomp/original_instruction_oracle.md), [ee_float_model](knowledge/ps2/ee_float_model.md), `tools/oracle`, `tools/eefloat` |
| **D. Assets** (low priority) | survey the disc; decode containers from the loader code and live RAM; each extractor with its inverse | byte-identical round trip of the first container | [knowledge/assets/re_method.md](knowledge/assets/re_method.md), `tools/repack`, `tools/assets` |

The port's platform shell and exact GS model can start in week one too (they need no
game knowledge: `runtime/`, [knowledge/ps2/gs_exact.md](knowledge/ps2/gs_exact.md)).
**Game behaviour in the port waits** until lanes A to C have passed their gates.

## 3. Then

- **Match in executed order**, not address order: boot, main loop, frame machine, player
  stage, then areas along the route. The coverage list from lane B is the queue. Route
  compilers per file from the first day, commit near-misses from the first wave, and
  oracle-test near-miss bodies that the game executes.
  ([matching_waves](knowledge/decomp/matching_waves.md), [matching_triage](knowledge/compilers/matching_triage.md))
- **Port foundation**, then **areas in route order on continuous recordings**, then
  **whole-game closure** by census, then performance and platforms. Gates:
  [next_project_plan.md section 3](knowledge/lessons/next_project_plan.md#3-phases-with-entry-and-exit-gates).
- Run lanes with the orchestrator skill from `templates/skills/orchestrator/` and the
  briefs in `templates/briefs/` ([knowledge/agents/orchestration.md](knowledge/agents/orchestration.md)).
- Keep a cost ledger from the first day (build seconds, test seconds, tokens per lane):
  the first project measured its costs on day 179 and cut builds from 625 s to 4.6 s.

## 4. Things not to do (each was done once)

- Do not write port behaviour from notes or from a function's name. No oracle or
  capture, no live behaviour.
- Do not count inline-assembly bodies, or anything the linker did not take from compiled
  C, as matched. Do not express a gate as a percentage of compiled units.
- Do not record a compiler "wall" without grepping the matched corpus and writing the
  mechanism ([walls_and_overturned_walls](knowledge/compilers/walls_and_overturned_walls.md)).
- Do not switch the project-wide compiler default to win a few functions.
- Do not let two tools build the expected object in two ways.
- Do not start a second emulator, stop one you did not start, or delete a recording.
- Do not let the hand-off doc grow; replace it.

## 5. When the project teaches you something general

Write it back: skill `ps2-library-contribute`, or [CLAUDE.md](CLAUDE.md) "Contributing
back". A second game confirming or overturning a rule here is the most valuable
contribution there is, because everything in this library was proven on one game.
