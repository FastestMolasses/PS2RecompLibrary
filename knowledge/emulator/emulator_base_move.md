# Moving to another emulator base: carrying recordings and tools across

Use this when the debugging emulator moves to another upstream PCSX2 base (or another
fork build whose save-state version differs) and the project's recordings, states and
tools must come along. It is one whole game's move, measured: what was regenerated and
how, what did not come out and why, the end state, and the tool changes that made it one
setting.

Related: [determinism_and_replay.md](determinism_and_replay.md) (sections 0, 13 and 14:
why power-on-rooted recordings outlive a base, timing models), [exactness.md](exactness.md),
[session_safety.md](session_safety.md), [debug_fork.md](debug_fork.md). Claim kinds:
**tool**, **measured**, **convention** as in determinism_and_replay.md.

## 1. What came out, and how (the regeneration)

**Measured** (source project, 2026-12-06: PCSX2 v2.9.114 to v2.9.217, the fork's engine
0.11.0; macOS, x86_64 under Rosetta 2; the fork's `UPSTREAM_SYNC.md` reports the same
run). Save states do not load across the base change, so every state was made again
by replay and proven. What came out:

| Set | Rooted in | Result on the new base |
|---|---|---|
| the title state (cold boot, no input, fixed clock) | power-on | identical: same EE cycle, region hashes, EE RAM |
| a chain of 79 takes, each from the previous take's end state (3 h 14 min, 676,625 ticks; 45 takes under model 1, 34 under model 2; a card save near the end) | the title state | **79 of 79 identical**: every per-tick row with its cycle count, the end machine, the card image |
| per-take drive, loader and sound-bank tables recorded on those replays | the takes | identical, row for row |
| 328 route beats recorded **closed loop** (a script read memory every tick) | slot states, one load per beat | 280 identical; 2 not reproducible on either base (below); 36 blocked behind them; 10 with no input path (memory writes, constructed cards) |
| two takes a person played on fresh, unformatted cards | the title state | leave their recordings at the game's card Format ([determinism_and_replay.md](determinism_and_replay.md) section 8): base-specific |

The procedure (**convention**, from that run; the origin's `tools/regen_chain.py` and
`tools/regen_routes.py`, not copied: they are bound to that project's trees, its title
boot and its trace fields, although the take layout they replay is the one this
library's recorders write, [determinism_and_replay.md](determinism_and_replay.md)
section 2):

1. **Remake the root first.** Only a root reproducible from power-on (no input, or
   inputs logged per vsync) carries a chain. **Count tick stops, not ticks:** a state
   recorded as "N ticks one at a time" from power-on needed N+1 tick stops (the first
   stop aligns to the tick PC without executing); one short gave a machine one tick
   early that looked like a base difference.
2. **Replay each take exactly as it was recorded:** a fresh process per take, from the
   state the NEW build saved for the take before it, under the take's own block model,
   renderer, MTVU and card, its input log installed as a timeline keyed by vsync. One
   straight run from power-on is a different run: under upstream blocks (model 1) a
   state load empties the code cache, and block shapes are part of the timing.
3. **Every replay selects its settings from the recording, never from a default.** A
   recording must carry its timing model, renderer, MTVU and card (`start.json`
   `timing`, `blocks`; `pcsx2_session.fork_identity`): that is what let 79 takes made
   under two models regenerate without a single decision at replay time.
4. **Compare every table row with its cycle count** and stop the chain at the first
   difference. Report the first timing difference and the first game-word difference
   apart: timing-only and game-visible are different findings ([determinism_and_replay.md](determinism_and_replay.md) section 14's verdicts).
   Raw probe logs that carry the emulator's own sequence numbers are information, not
   the verdict.
5. **Closed-loop recordings regenerate open loop** when what reached the emulator was
   logged per frame (the pad changes, in order). **Validate the replayer on the OLD
   build first:** two recordings did not reproduce there either (their trace held a pad
   read its input log did not), which separates an irreproducible recording from a
   base difference; their descendants are blocked, not "different".
6. **Pad input sent by a command between steps is host-timed:** run a differing replay
   again before counting it (one beat differed once, then matched). An input timeline
   keyed by vsync never needed a retry over 79 takes. Do not judge a raw GS-memory dump
   taken at a loop top (the old build does not repeat it); judge the displayed field.
   States saved in the middle of one recorded run must be regenerated in that same run:
   record which save points shared a session.
7. **When a replay differs, the control is the same debug layer built on the old base**
   (the fork keeps `base/v2.9.114`): it separates "our tooling changed" from "upstream
   changed" in one run. Then narrow by the first differing tick of timing, the first
   differing game word, and a per-tick table of the suspect subsystem's words on both
   builds. That is how the card Format difference was found.
8. **Judge a regenerated state on every memory image, not the game's.** 280 route
   states matched in rows, EE RAM and scratchpad, and 5 still differed in IOP memory
   (one byte a card probe sets differently on the two bases; IOP-side time words a
   recording does not repeat even on its own base). Compare the images inside the two
   state files (EE, IOP, scratchpad, SPU2) before calling a pair identical, and never
   hash a whole emulator-internal blob as "the machine": the older base wrote host
   addresses into the SPU2 voice structures (they differ between two saves of one
   machine; the newer base writes zero). Compare registers and sound RAM, and count
   such fields as the one allowed difference.
9. **End with one copy under the OLD names.** Many tools find a capture by its state
   file's path, existence or digest, so put each proven regenerated file in the old
   file's place (re-link hard links; keep a side file, `regen.json`, that says why the
   digest changed) instead of teaching every tool a second tree. Before that, run the
   project's proof suite with the regenerated copies preferred
   (`PS2_PREFER_REGENERATED=1`). Tool: `../../tools/emulator/adopt_regenerated.py`
   (report changes nothing; apply only on the owner's word: the old-format files are
   gone afterwards). Until then old names load their twins
   (`pcsx2_session.state_for_build`, `[emulator] regenerated_trees`). Outcome in the
   first project (2026-12-06): 362 states adopted, the four twin trees removed, the
   port's quick sweep 407/407 on the adopted states; about 350 old-format states with no
   regenerated copy stay as data (tests still read memory out of them). A test that
   needs "an old-version state" must then pick one with no adopted copy (decomp
   `tools/test_pcsx2_session_fork.py` at ff856206 switched its refusal check for that
   reason).
10. **Recordings store absolute paths** (a take's start state, a trace's source state).
   Resolve them through one function that falls back to the same path under the
   repository (`pcsx2_session.recorded_path`) rather than rewriting recordings.

Cost of the move, accepted by the source project's owner: without an old-base build,
every state that has no proven twin (the person's takes' end states, the blocked beats,
sets made with memory writes) can no longer be continued from; its rows and images stay
readable. A new project avoids all of this by recording from power-on
([determinism_and_replay.md](determinism_and_replay.md) section 0).

## 2. The tools' side of a move (convention, from the same move)

- **The emulator's location lives in ONE hub module.** It exports the fork's settings
  (app, BIOS folder, base ini, profile, keep root, run lock, protected folders) under the
  client's variable names BEFORE the client is imported (the client reads its defaults at
  import), and every other tool, in every repository of the project, takes them from it.
  The move of the emulator, or of the repositories, is then one setting. The source
  project's hub is its `tools/pcsx2_session.py`; the library's is
  `../../tools/emulator/pcsx2_session.py` (`fork_environment`, `fork_python`,
  `fork_launch_defaults`, [emulator] in `ps2project.toml`).
- **Derive repository paths from the file's own location**, never an absolute path (the
  source project's tools named their checkout absolutely in fourteen places; a move of
  the folder broke each). A sibling repository is found as a sibling.
- **Register the MCP server with a script that derives its env the same way**, and run it
  again after a move: a local-scope registration is keyed by the project's absolute path
  and holds absolute paths. A server takes its settings from its own `env`, never from the
  shell's (the source project's `tools/register_pcsx2_agent_mcp.sh`; not copied: it is
  five lines of `claude mcp add -e ...` per repository).
- **Check the save version before a launch.** A state loads only in a build whose save
  version equals the state's (`hello.emulator.save_version`; `pcsx2dbg.states.state_info`
  reads a file's). Remember the version each build reported and refuse a state that
  cannot load before launching, with a message that names the base that can
  (`pcsx2_session.check_state_loads`); otherwise the VM never starts and the error is a
  timeout.
- **Ask "is an emulator running" by process name** (`pgrep -x PCSX2`), not by command
  line: `pgrep -f` with the app path also matched a shell whose command text mentioned it
  (another lane waiting for the lock).
- **Keep the hub importable without optional packages** (import them where first used).
  Other repositories' comparers import the hub under the system Python; a top-level
  import of a package only the project's virtual environment had turned one reference
  test red.
- **After changing a hub class, grep every subclass for the new names and smoke-run each
  subclass once.** An attribute added to the base class (`config`, the configuration
  fingerprint) hid a subclass's method of the same name (`config()`, which built its
  launch); the first failure was "NoneType is not callable" in a lane an hour later. The
  library's driver had the same collision and was fixed in this sync: the attribute is
  `emu_config`.
- **The emulator writes under its keep root, not where the tool asked.** Move every
  output out, a state AND its side file (`<state>.json`, the fork's provenance), with the
  client's collect helper; moved, not copied, because a write root left empty lets the
  launcher drop the keep folder. Clean leftovers only with the client's `sessions clean`,
  never `rm` ([session_safety.md](session_safety.md) section 9).
- **Inventory before the switch:** every place that reaches the emulator (hub, tools with
  a launch of their own, readers of the client's file formats, the other repository's
  scripts, the MCP registration, docs and skills that tell someone to run it), and every
  stored oracle input with what it is rooted in, its input path from power-on (yes / by
  code only / no) and the model, renderer, MTVU and card it was captured under. The "no"
  rows are what the move will cost.


## Sources

- decomp `docs/PCSX2_FORK.md` ("The move to pcsx2-agent": "Settings", "What was regenerated, and what came out", "The card Format", "Timing models", "The old-base build", "Migration inventory"), decomp `docs/LIBRARY_INBOX.md` (the fourteen lines of 2026-12-06), decomp `CLAUDE.md`, decomp `docs/HANDOFF.md`, decomp `.claude/skills/orchestrator/SKILL.md`
- decomp `tools/regen_chain.py`, `tools/regen_routes.py`, `tools/adopt_regenerated.py`, `tools/pcsx2_session.py`, `tools/register_pcsx2_agent_mcp.sh`; decomp commits 2eed53e6, 32491715, f82cbe06, d46eff3a, f7c86bb3, 694f77d1, 9a0d94c3, 337f63d0, 82b32604
- port `tools/reference_root.py`, `tools/drive_replay.py`, `tools/record_drive_replay_guided.py`, `tools/compare_drive_tables.py`, port `CLAUDE.md`; port commits 82154a56, 036a5fb9
- fork (`pcsx2-agent`, branch `agent-debug`; documentation only): fork `agent/docs/UPSTREAM_SYNC.md` ("A whole game, v2.9.114 to v2.9.217"), fork `agent/docs/API.md` ("Versions")
