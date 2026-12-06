---
name: ps2-capture-original
description: Capture ground truth from the original PlayStation 2 game running in the debugging PCSX2 fork (pcsx2-agent): exact frame stepping, per-tick memory tables, probes, GS/audio captures, save states, recordings and deterministic replays, safely alongside other sessions. Use when you need an original capture, a per-tick table, a recording or replay of the original game, when a replay is not exact, when setting up the fork or a game's profile, or before starting, stopping or attaching to any emulator.
---

# Capturing from the original

Library root: `~/Developer/PS2RecompLibrary` (or `$PS2LIB`). Paths are relative to it.

## Recording: from power-on, with the fork's own recorder

A new project records with the fork's **boot-rooted recording** from the first day
(`pcsx2_launch {boot_recording: true}` and the `record_*` actions of `pcsx2_capture`, or
`pcsx2dbg.recording`; the fork's `agent/docs/RECIPES.md` section 15):

- one chain from power-on under the reference configuration, its fingerprint recorded;
- every kept take reachable from boot by recorded inputs (states are accelerators);
- the words the port compares named in the profile's `memory` (they become the
  recording's per-tick table);
- the whole chain regenerated (`regenerate`) after every emulator update.

The cost: proving or regenerating a chain replays it from power-on (about 4.6 times
real time at best); daily probes and searches start from a state on it. The
recorders in `tools/emulator/` make **state-rooted** takes: the first project's legacy
path, for reference and for projects that already have such takes; a state-rooted take
cannot be regenerated on a newer emulator build.
`knowledge/emulator/determinism_and_replay.md` sections 0 and 14.

## Safety first (these were learned from incidents)

- One emulator user at a time: take the project's run lock, and never run while someone
  else holds it. Only stop sessions you started. Never leave an emulator running.
- The project's lock is `[emulator] run_lock`; every tool that starts the fork must use
  that path (`PCSX2_AGENT_LOCK`, or the launch argument `lock`). The fork's own default
  is a different, per-user lock, and tools on different locks do not exclude each other.
- Hidden windows only, unless the user asked to watch. No full-screen control.
- Recordings and original captures are never deleted. The emulator writes them under
  its **keep root** (`[emulator] keep_root`, exported as `PCSX2_AGENT_KEEP`; a durable
  folder outside every repository), which no tool deletes; its scratch (BIOS copies) is
  disposable and removed at shutdown. Take an instance's write root from the client
  (`ForkSession.root`, the launch reply), never build the path. Never `rm` under scratch
  or keep by hand: `python3 -m pcsx2dbg.sessions clean --dry-run`, then `clean`.
- No reply is not a game answer: the client says **busy** (alive: wait with `run_wait`,
  or `halt`; never repeat the command blindly) or **gone** (the session is over:
  relaunch). Neither means "the game did not get there".
- The fork is a separate program (emulator GPL-3; its `agent/` folder with the docs and
  the Python client is MIT): an agent that reads the emulator's source does not write
  port or decomp code. Full rules: `knowledge/emulator/session_safety.md`.

## What to read

| Need | Doc |
|---|---|
| getting the fork for a new project (clone, build, the user's BIOS, first-run check) | `START_HERE.md` ("The emulator"), `knowledge/emulator/debug_fork.md` section 12 |
| what the fork can do, its tools, its environment variables, the per-game profile and how to find each value for a new game | `knowledge/emulator/debug_fork.md` (section 5), then the fork's own `AGENTS.md` and `agent/docs/` |
| a recipe (one-frame step, per-tick table, probe, GS frame, aligned audio, drive timing, random order, a boot-rooted recording) | `knowledge/emulator/capture_recipes.md` |
| recording from power-on, why a replay differs, take boundaries, chains from New Game, regeneration after an emulator update | `knowledge/emulator/determinism_and_replay.md` |
| before a capture is cited as ground truth: what a hash does and does not prove, which observations change the run, the reference configuration | `knowledge/emulator/exactness.md` |
| an agent playing the game (routes, scouts, checkpoint searches) | `knowledge/emulator/ai_guided_play.md` |
| recording the user's own play | `knowledge/emulator/human_takes.md` |
| comparison and commentary videos | `knowledge/emulator/video_compare.md` |

Driver scripts: `tools/emulator/` (adapted to the fork's client at version 0.8.0, plus
the 0.10.0 configuration fingerprint). The session driver ran against the 0.11.0
emulator on a BIOS boot (`tools/emulator/test_pcsx2_session_fork.py --bios`: run it
first on a new machine); nothing ran with a game, and the recorders not at all: prove
each on first use. Game addresses (tick PC, loop
counter, pad word, input latency) come from the game's profile file (`[emulator] profile`
in `ps2project.toml`, schema `pcsx2-agent-profile/1`), never from the scripts. The user's
BIOS folder, the base ini, the keep root and the fork's checkout are named in
`[emulator]` too.

## Setting up (fork 0.11.0)

- After building, run the fork's own tests before the game: the emulator-free ones, the
  BIOS suite, then `agent/tests/test_game.py`, `test_step.py`, `test_restore.py`,
  `test_observer.py`, `test_discover.py`, `test_exactness.py` and `test_regen.py` with
  no `--iso`, and `test_moments.py`. They run on the fork's generated test program (the
  last on the BIOS) and prove the install without a game (a BIOS is still required).
  Then the same tests with the game and its profile (the fork's `agent/docs/TESTS.md`).
- No profile yet: bring the game to a menu or to gameplay and run the fork's
  `pcsx2_profile {action: "discover"}`. It writes a draft with evidence and applies
  nothing. **Then run `pcsx2_profile {action: "verify"}` on the edited profile** (pass or
  fail per field; again after every emulator update) and check by hand what it cannot
  decide (`knowledge/emulator/debug_fork.md` section 5.3; where the search stands: the
  fork's `agent/docs/PROFILES.md`). Arming the tick PC must reply `path_may_run_through: false`.
- The profile's `serial` and optional `crc` are compared with the running disc and a
  mismatch is refused: copy `game.serial` and `game.crc` from the first launch reply.
- Ground truth is captured under the fork's reference configuration with the software
  renderer (`hello.emulator.reference_config`); store the configuration fingerprint
  with every capture and compare captures only within one fingerprint.
- Record boot-rooted from the first take (top of this skill): an emulator update then
  regenerates every state instead of stranding them.
- Timing model: a new project leaves the profile's `timing` and `[emulator] blocks` out
  (whole probe blocks, canonical blocks: arming the tick PC changes no timing). A
  recording replays exactly only under the model that made it; the fork records the
  model in run metadata and input-log headers and selects it on replay, and the
  library's takes record it as `timing`. A project with recordings made by fork engines
  0.4.0 to 0.7.x pins `"timing": {"probe_blocks": "split"}` in its profile
  (`knowledge/emulator/determinism_and_replay.md`).

## Habits that save hours

- Read the game's code before scouting or searching; cap the number of scouts.
- Measure the tick PC and the pad latency for the new game on day one and write them
  into the profile; after loading it, check the loop counter advances by 1 per tick.
  Pick a tick PC that every path reaches by a branch (a loop top): arming it is then
  free, and a stop there is exact.
- Before a long capture, ask for its disk budget (`capture_start {dry_run: true}`).
- Prefer exact mid-segment states for searches, and confirm any found timing with a
  straight run. A wait found by a checkpoint search holds only for that timeline.
- When two runs differ, use the divergence finder before reading logs, and compare
  their configurations before the game.
- Equal hashes are not equal machines: compare both cycle counts too. No memory watch,
  v1 breakpoint or hardware-renderer GS read inside a run you compare (a GS reply with
  `renderer_warning` is such a read).
- `pcsx2_state_info {activity: true}` says what a stop is in the middle of (a disc read,
  a movie, a card access); a state saved there restores exactly (measured on one game
  and the BIOS). Not measured: a load soon after a card write, which upstream refuses.
- A second thread needs its own connection (`Instance.new_client()`): `Instance.client()`
  is one shared connection and waits for the other thread's `run`.
