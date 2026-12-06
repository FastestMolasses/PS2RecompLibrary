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

Steps marked **USER** need the project's owner: an agent cannot do them and must ask.
Every command below was run on a scaffold with a made-up game; none needs a compiler or
an emulator. Paths assume the library at `~/Developer/PS2RecompLibrary`.

1. **See what the machine has** (installs nothing; every gap names its doc):
   ```bash
   python3 ~/Developer/PS2RecompLibrary/tools/doctor.py
   ```
2. **Scaffold both repositories** (they are created; nothing links back to the library):
   ```bash
   python3 ~/Developer/PS2RecompLibrary/tools/new_project.py --name "<Game>" --serial <SLUS-12345> --dest ~/Developer/<game>-decomp --library-access
   ```
   ```bash
   python3 ~/Developer/PS2RecompLibrary/tools/new_project.py --kind port --name "<Game>" --serial <SLUS-12345> --dest ~/Developer/<game>-port --library-access
   ```
   This copies the templates (project instructions, docs skeleton, strict `.gitignore`,
   `ps2project.toml`, toolchain container files, the orchestrator skill, lane briefs),
   the leak guard and the tool folders, and fills in the names. `--library-access` links
   the library's skills into the project and grants its sessions the library folder
   ([USING.md](USING.md) has the other ways and the token cost). Then `git init` in
   each. The scaffolded `.gitignore` already ignores the skill links and the local
   settings file, which hold a path on this machine.
3. **USER: the disc image.** The owner's own dump goes to `iso/game.iso` in the decomp
   repository (`[paths] iso`; ignored by git). A `.bin/.cue` or compressed image is
   converted to `.iso` first.
4. **Characterize the target and pin it:**
   ```bash
   python3 tools/common/pin_target.py --iso iso/game.iso --extract config
   ```
   It prints the boot file name, hashes, size, load segments, entry, `$gp`, the section
   list, the `.comment` compiler strings with counts, whether symbols or debug data
   exist, the disc's IOP modules and further executables, and two paste-ready blocks.
   Paste the `[target]` block into `ps2project.toml`, set `[paths] original_elf` to the
   extracted file, and fill "Target identity" in `CLAUDE.md`. Check `$gp` against the
   value the start-up code loads. The tool was checked on one real disc (the first
   project's: boot file name, serial, hashes, size, entry, `$gp`, compiler string and the
   empty symbol table all equal that project's pinned values); on a new game compare one
   run with `readelf` anyway and record the result
   ([second_project_log.md](knowledge/lessons/second_project_log.md)).
5. **Read what the report means for the plan.** Symbols or not, and which compilers,
   set the whole matching budget:
   - which compiler built which region:
     [identify_compiler.md](knowledge/compilers/identify_compiler.md);
   - **a compiler this library has no catalogue for, an ELF with symbols or debug data,
     no run-time modules, custom IOP modules, another archive scheme, PAL:**
     [when_the_game_differs.md](knowledge/lessons/when_the_game_differs.md) says what
     transfers, what you must build and where it goes.
6. **USER: compilers.** Which point releases of the game's compiler and of the SDK
   compiler can be obtained is the owner's call (question 7 above); the container and
   the wrappers are in [toolchain_setup.md](knowledge/compilers/toolchain_setup.md).
7. **Replace the placeholders** in both `CLAUDE.md` files and `docs/` (every
   `<PLACEHOLDER>` and every `DECIDE` comment maps to a day-one answer), then check
   again, now with the project:
   ```bash
   python3 ~/Developer/PS2RecompLibrary/tools/doctor.py --project .
   ```
8. **Before the first commit:** nothing disc-derived is tracked (`git status` shows no
   image, executable or extracted file), and the leak guard is part of every commit:
   ```bash
   python3 tools/agents/check_no_disassembly.py --staged
   ```
   ([knowledge/agents/legal_and_safety_rules.md](knowledge/agents/legal_and_safety_rules.md)).
9. **Open the second-project log.** This library was proven on one game. From the first
   day, note which of its rules held, which did not and which tools ran first time, in
   [knowledge/lessons/second_project_log.md](knowledge/lessons/second_project_log.md)
   (lanes without the library open use the project's `docs/LIBRARY_INBOX.md`).

### The emulator (lane B's first day)

The debugging emulator is a separate program in its own repository
(<https://github.com/FastestMolasses/pcsx2-agent>, branch `agent-debug`). The short path,
with the section of each doc that carries the detail
([debug_fork.md section 12](knowledge/emulator/debug_fork.md#12-where-the-fork-lives-and-getting-it-for-a-new-project)):

| Step | Who | Where it is written |
|---|---|---|
| Clone next to the project; `git switch agent-debug` | agent | the fork's `agent/docs/BUILD.md` "Clone" |
| Build (dependencies once, about half an hour; then minutes). A long build: ask first | agent, **USER** agrees | `BUILD.md` "Prerequisites" to "Check the build"; [fork_history_lessons.md section 5](knowledge/emulator/fork_history_lessons.md) |
| The BIOS: the owner's own dump, in a folder outside every repository | **USER** | the fork's `agent/docs/SETUP.md` section 1 |
| Python client, environment variables, one base ini, the MCP server | agent | `SETUP.md` sections 3 to 5 |
| First-run check (boots the BIOS, no game) | agent, under the run lock | `SETUP.md` section 6 |
| **Prove the install without a game**: the fork's emulator-free tests, then its game tests with no `--iso` (they run on the fork's own generated test program; a BIOS is still required). Tick stepping, exact save/load (also at awkward moments and in a fresh process), replay, observation without observer effect, profile discovery and boot-rooted recordings shown on this machine before the game is involved. Then the library's driver on the BIOS: `python3 tools/emulator/test_pcsx2_session_fork.py --bios --fork <the fork's checkout>` (in the project, with `PCSX2_AGENT_BIOS_DIR` and the project's run lock as `PCSX2_AGENT_LOCK`) | agent, under the run lock | the fork's `agent/docs/TESTS.md` "Running them" and "The test program"; [PLATFORMS.md](PLATFORMS.md); [tools/emulator/README.md](tools/emulator/README.md) |
| `[emulator]` in `ps2project.toml`: `fork_repo`, `bios_dir`, `ini`, `profile`, `run_lock`, and **`keep_root`**: a durable folder outside every repository where the emulator writes captures, states and input logs (exported as `PCSX2_AGENT_KEEP`; no tool deletes it; the default is under the temp folder, which the system clears). Set it before the first capture worth keeping. Leave `blocks` out | agent | [debug_fork.md section 5](knowledge/emulator/debug_fork.md), [session_safety.md](knowledge/emulator/session_safety.md) |
| The game's profile: tick PC, loop counter, pad word and latency. **Draft it with the fork's `profile discover`** (game in a menu or in gameplay; about a minute; a draft with evidence, nothing applied), **then run its `profile verify` and check by hand what that cannot decide** (which of several true counters you mean; a counter's kind when no state lags): the draft is right on the one game it is scored on, which is one game. The tick PC in every mode (arming it must reply `path_may_run_through: false`), the counters and the processed pad word by the fork's "By hand" steps, the latency in gameplay. `serial` and `crc` are copied from the first launch reply (`game.serial`, `game.crc`): the fork compares them with the running disc and refuses a profile for another game. A new project leaves `timing` out (whole probe blocks, canonical blocks: timing model 3) | agent | [debug_fork.md section 5.3](knowledge/emulator/debug_fork.md); the fork's `agent/docs/PROFILES.md` "The automated way: profile discover", "By hand", "The profile is checked against the running game" |
| Ground truth runs under the fork's **reference configuration** with the software renderer; the configuration fingerprint is stored with every capture, and captures are compared only within one fingerprint | agent | [exactness.md](knowledge/emulator/exactness.md) |
| **Record from power-on, from the first day**, with the fork's own boot-rooted recording (`pcsx2_launch {boot_recording: true}`, the `record_*` actions of `pcsx2_capture`, or `pcsx2dbg.recording`): one chain from power-on under the reference configuration, the fingerprint recorded, every kept take reachable from boot by recorded inputs, the words the port compares named in the profile's `memory`. Regenerate the chain after every emulator update. The cost: a replay from boot is as long as the chain, fast-forwarded; states along it are accelerators. The recorders in `tools/emulator` make state-rooted takes: the first project's legacy path, not the way to start | agent, under the run lock | the fork's `agent/docs/RECIPES.md` section 15; [determinism_and_replay.md](knowledge/emulator/determinism_and_replay.md) (sections 0 and 14); [capture_recipes.md](knowledge/emulator/capture_recipes.md) (section 19) |
| Record the fork commit and version with the first recording; never change base mid-project without regenerating. Every recording carries its timing model and is replayed under it | agent | [debug_fork.md section 12](knowledge/emulator/debug_fork.md) ("Pin the fork commit") |

The emulator with the debugging layer has only ever been run on macOS (x86_64 under
Rosetta 2). The fork's CI passes its emulator-free tests on Linux, macOS and Windows and
builds the emulator on Linux and, since 2026-12-05, on Windows; no CI job starts an
emulator ([PLATFORMS.md](PLATFORMS.md)). The scaffolded profile holds placeholder
addresses and the tools refuse to run on it until they are replaced (`tools/doctor.py`
also reports a profile that is still a discovery draft). The library's session driver
(`tools/emulator/pcsx2_session.py`) follows the fork's client at 0.8.0, records the
0.10.0 configuration fingerprint and was run against the 0.11.0 emulator on a BIOS boot
only; nothing in `tools/emulator` has run with a game since that adaptation, so the
first live run on a new project is also its check
([tools/emulator/README.md](tools/emulator/README.md)).

## 2. Week one: four lanes in parallel

| Lane | Do | Exit gate | Read / copy |
|---|---|---|---|
| **A. Pipeline** | toolchain container; splat; expected objects through one normalized builder; compile; objdiff; link with assembly fill; run-time modules; one-command gate; a source unit per function; status table derived from the build. Then **audit the pipeline before any matching wave**. | boot ELF and every module byte-identical from a *clean* build; one trivial function at 100% that the linker really takes from compiled C; honest counts (matched / near-miss / stub) against the whole population; one-unit rebuild under 10 s | [toolchain_setup](knowledge/compilers/toolchain_setup.md), [pipeline](knowledge/decomp/pipeline.md), [metrics_and_gates](knowledge/decomp/metrics_and_gates.md), [splat_and_symbols](knowledge/decomp/splat_and_symbols.md), `tools/decomp`, `tools/overlay` |
| **B. Reference** | clone and build the debugging emulator fork (its repository: [debug_fork.md section 12](knowledge/emulator/debug_fork.md#12-where-the-fork-lives-and-getting-it-for-a-new-project)); draft the game's profile with the fork's `profile discover` and check it (main-loop top, loop counter, pad word and latency, RNG state: `config/pcsx2-agent-profile.json`, [debug_fork.md section 5](knowledge/emulator/debug_fork.md)) and fill `[emulator]` in `ps2project.toml` (the checkout, the user's BIOS folder, one base ini, the project's run lock, a durable keep root); run the fork's game tests on its own test program, then on the game with the profile; a boot-rooted recording from power-on through the first area (the fork's recorder), with states along it; ask the user for a continuous take of the first hour; coverage probes over each take | the boot-rooted chain through the first area regenerates `identical` twice, also under load; RAM snapshots exist for the oracle; the main loop's per-frame call order is measured | [knowledge/emulator/](knowledge/emulator/debug_fork.md), `tools/emulator` |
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

Write it back: one line in
[knowledge/lessons/second_project_log.md](knowledge/lessons/second_project_log.md) as it
happens (which rule held or broke, which tool ran first time), then the skill
`ps2-library-contribute` or [CLAUDE.md](CLAUDE.md) "Contributing back" for the edit to
the owning doc. A second game confirming or overturning a rule here is the most valuable
contribution there is, because everything in this library was proven on one game.
