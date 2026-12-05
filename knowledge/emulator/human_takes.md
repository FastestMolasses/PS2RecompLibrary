# Human takes: recording a person's play of the original as routes and QA

Use this when a person (the project owner) will play the original game and you want
that play as (a) the route the port must reproduce, (b) QA that reaches things no
script reaches, and (c) something they can watch again in the port. It covers the
recording procedure, the proof that a take replays, stitching, and port playback.

Related: [determinism_and_replay.md](determinism_and_replay.md) (the take format and
verify-exact), [session_safety.md](session_safety.md), [ai_guided_play.md](ai_guided_play.md).
Tool: `../../tools/emulator/record_original_play.py` (needs-config; untested on a
second game); port side: `../../tools/emulator/port_side_reference/watch_takes.py`.

## 1. Why a person's play

- **The original is the oracle**, so record on the original, not in the port.
- A continuous human run gives real pathing, real fights and real mistakes. In the
  source project two takes (17 k and 181 k vsyncs) found, among others: a menu page
  whose binding had been replaced, an on-demand table load, effects and boot tables
  gated to the wrong areas, a loader's region limit, a camera action, a stale
  scratchpad word. No scripted route had reached any of them.
- Agent-generated inputs came first and were disjointed; the user chose their own
  takes as the primary route, with the agent's guided run as an independent second
  reference that takes nothing from them.

## 2. Recording a take (project convention)

1. **Start** from the named title state, or from the state an earlier take ended on
   (`--after`): takes chain, and a failed take costs only itself.
2. **Visible window** with sound, the normal frame limiter, a hardware renderer, a
   controller bound beside the keyboard. This is the one exception to hidden-only
   launches and is granted by the user; data still lives in scratch, under the run
   lock and a long lease. The controller binding is added to the project's **base ini**
   (`[emulator] ini`), so a played take needs a full ini with a pad section: the
   minimal ini the fork generates when none is given will not do.
3. The emulator logs the pad **applied at every vsync** (`input_log`), and the
   in-emulator tables record the per-tick rows and the per-vsync movie flag. Nothing
   is sampled over the network while the person plays.
4. The tool polls state every 5 s (keeps the lease alive, notices a closed emulator)
   and copies a partial input log as a safety net.
5. **Enter in the terminal ends the take**: end machine recorded, exact state saved,
   card copied **into the take's folder, outside the emulator's scratch** (scratch
   folders are deleted whole by a session reap: [session_safety.md](session_safety.md)
   section 9). Closing the window loses the end state.
6. **Verify**: hidden, uncapped, software-renderer replay of the pad log as an input
   timeline; exact = all region hashes and the EE cycle equal at the last vsync. Three
   tries.
7. The port-side recording is derived from the take's own tables (no replay needed).

Each take has its own memory card (`card_start.ps2` / `card_end.ps2`), formatted by
`ps2_card.py`, slot 1 only. Early takes on the emulator's fresh (unformatted) cards
could not save: the game's Format failed on them, so "save at a terminal" ended in an
error in the original too.

## 3. What was measured (so you know what to expect)

- A person's take of 50 minutes replayed exact; so did every later take.
- The shift: the game reads a host pad one vsync before the log's record of it; the
  replay timeline's entries go one vsync earlier. Measure it on your recorder
  ([determinism_and_replay.md](determinism_and_replay.md) section 4).
- About once per replay a held key was read as released for one tick at a varying
  place; usually nothing survived, once the end hashes differed. Hence three tries,
  and replays with host input sources off and pad binds empty.
- **Unverified**: a real analog controller. The input record holds no button
  pressures, so a partly pressed analog trigger may not replay. The source takes were
  keyboard.

## 4. Rules around a person's takes

- **Never delete a take** (the person wants to watch it again later), and never let a
  cleanup pattern match the takes folder.
- The agent's own scripted run must not read them (path guard + self-test).
- The emulator belongs to the person while they record: other lanes wait on the lock.
- Do not "fix" a take. If it replays exact, it is the reference, including detours.
- Ask for takes that cover what scripts are bad at: free exploration, menus, saving,
  odd orders of events.

## 5. Stitching and playback in the port

`watch_takes.py` (reference) plays a chain of takes as **one run from the title with
no restart and no save load**:

- Chain order comes from each take's `after` link; a chain never mixes folders.
- Takes are stitched into one recording (boot lead-in, each take's rows, the shared
  boundary tick dropped once, movie rows kept, RNG and clock columns appended).
- The port is driven by its input-replay switch; every tick's position and heading
  are compared with the recording at the same (segment, offset). The first segment
  that leaves is the frontier; `--check` runs headless at full speed.
- `--from <take>` / `--at <time>` fast-forward headless and then show the window, with
  a warning when the point lies past the last check's frontier.
- The port follows the recording's RNG state and world clock per tick, and (for
  comparison only) recorded disc timing.
- A playback that ends prints where the recording was used up or where the port's
  content ran out.

Fix loop that worked: play the chain, stop at the first fault or frontier, **read the
fault before naming it** (the first one looked like a save terminal and was a map
page), fix the port from the decompiled code, re-run. Both source takes reached 100%
this way (17,212 of 17,212 and 170,833 of 170,833 ticks on the recording).

## 6. What to give the person

- One command to record, one to list takes, one to watch a take in the emulator, one
  to watch the chain in the port; a README section for each.
- Clear words on: Enter ends the take; do not close the window; where takes live;
  that takes are never deleted.

## Sources

- `<decomp>/docs/PCSX2_FORK.md` ("A person's play recorded on the original"), `docs/FULL_RUN_PLAN.md` sections 0, 8.1
- fork (documentation only): `agent/docs/SETUP.md` ("The base ini"), `agent/docs/SAFETY.md` section 6
- `<decomp>/tools/record_original_play.py`, `tools/ps2_card.py`; `<port>/tools/watch_takes.py`, `tools/take_clock.py`
- project memory: `human-play-recording`, `keep-all-recordings`, `continuous-runs`, `port-watch-from-take`
