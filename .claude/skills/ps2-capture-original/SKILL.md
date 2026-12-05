---
name: ps2-capture-original
description: Capture ground truth from the original PlayStation 2 game running in the debugging PCSX2 fork (pcsx2-agent): exact frame stepping, per-tick memory tables, probes, GS/audio captures, save states, recordings and deterministic replays, safely alongside other sessions. Use when you need an original capture, a per-tick table, a recording or replay of the original game, when a replay is not exact, when setting up the fork or a game's profile, or before starting, stopping or attaching to any emulator.
---

# Capturing from the original

Library root: `~/Developer/PS2RecompLibrary` (or `$PS2LIB`). Paths are relative to it.

## Safety first (these were learned from incidents)

- One emulator user at a time: take the project's run lock, and never run while someone
  else holds it. Only stop sessions you started. Never leave an emulator running.
- The project's lock is `[emulator] run_lock`; every tool that starts the fork must use
  that path (`PCSX2_AGENT_LOCK`, or the launch argument `lock`). The fork's own default
  is a different, per-user lock, and tools on different locks do not exclude each other.
- Hidden windows only, unless the user asked to watch. No full-screen control.
- Recordings and original captures are never deleted. Outputs go in `build/<task>/`.
  The emulator writes into its own scratch folder, which a session reap deletes whole:
  move a finished capture out of it at once.
- The fork is a separate program (emulator GPL-3; its `agent/` folder with the docs and
  the Python client is MIT): an agent that reads the emulator's source does not write
  port or decomp code. Full rules: `knowledge/emulator/session_safety.md`.

## What to read

| Need | Doc |
|---|---|
| getting the fork for a new project (clone, build, the user's BIOS, first-run check) | `START_HERE.md` ("The emulator"), `knowledge/emulator/debug_fork.md` section 12 |
| what the fork can do, its tools, its environment variables, the per-game profile and how to find each value for a new game | `knowledge/emulator/debug_fork.md` (section 5), then the fork's own `AGENTS.md` and `agent/docs/` |
| a recipe (one-frame step, per-tick table, probe, GS frame, aligned audio, drive timing, random order) | `knowledge/emulator/capture_recipes.md` |
| why a replay differs, take boundaries, chains from New Game | `knowledge/emulator/determinism_and_replay.md` |
| an agent playing the game (routes, scouts, checkpoint searches) | `knowledge/emulator/ai_guided_play.md` |
| recording the user's own play | `knowledge/emulator/human_takes.md` |
| comparison and commentary videos | `knowledge/emulator/video_compare.md` |

Driver scripts: `tools/emulator/` (adapted to the general fork's client; not run against
an emulator since: prove each on first use). Game addresses (tick PC, loop counter, pad
word, input latency) come from the game's profile file (`[emulator] profile` in
`ps2project.toml`, schema `pcsx2-agent-profile/1`), never from the scripts. The user's
BIOS folder, the base ini and the fork's checkout are named in `[emulator]` too.

## Habits that save hours

- Read the game's code before scouting or searching; cap the number of scouts.
- Measure the tick PC and the pad latency for the new game on day one and write them
  into the profile; after loading it, check the loop counter advances by 1 per tick
  (nothing checks that a profile belongs to the running disc).
- Prefer exact mid-segment states for searches, and confirm any found timing with a
  straight run. A wait found by a checkpoint search holds only for that timeline.
- When two runs differ, use the divergence finder before reading logs.
