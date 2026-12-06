# Human takes: recording a person's play of the original as routes and QA

Use this when a person (the project owner) will play the original game and you want
that play as (a) the route the port must reproduce, (b) QA that reaches things no
script reaches, and (c) something they can watch again in the port. It covers the
recording procedure, the proof that a take replays, stitching, and port playback.

Related: [determinism_and_replay.md](determinism_and_replay.md) (the take format and
verify-exact), [session_safety.md](session_safety.md), [ai_guided_play.md](ai_guided_play.md).
Tool: `../../tools/emulator/record_original_play.py` (needs-config; untested on a
second game); port side: `../../tools/emulator/port_side_reference/watch_takes.py`.

**On a new project a person's take belongs to the boot-rooted chain** (**convention**;
[determinism_and_replay.md](determinism_and_replay.md) section 0): resume the fork's
recording at the chain's end state in a visible session (`pcsx2dbg.recording`,
`Recorder.resume`; the fork's `RECIPES.md` section 15), let the person play, close the
take, then regenerate the chain on the same build and keep the take only when the report
says `identical`. **Unverified:** nobody has recorded host-played input into a
boot-rooted recording, and host input is the one source the fork's replay rule was never
tested with (section 2, step 3). If the regeneration is not identical, record that take
with the recorder described below, started from a state on the chain: it measures its
own offset and proves the take by its verify, but such a take is **state-rooted** (the
first project's path) and must be proven again, or re-recorded, after an emulator
update. Sections 2 to 6 describe that recorder and what the first project measured.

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

## 2. Recording a take with the library's recorder (the first project's convention)

1. **Start** from the named title state, or from the state an earlier take ended on
   (`--after`): takes chain, and a failed take costs only itself.
2. **Visible window** with sound, the normal frame limiter, a hardware renderer, a
   controller bound beside the keyboard. This is the one exception to hidden-only
   launches and is granted by the user; the emulator still runs on scratch data and
   writes under the keep root ([session_safety.md](session_safety.md) section 5), under
   the run lock and a long lease. The controller binding is added to the project's **base ini**
   (`[emulator] ini`), so a played take needs a full ini with a pad section: the
   minimal ini the fork generates when none is given will not do. Such a session is
   **not** the fork's reference configuration (a base ini of your own, a hardware
   renderer, the frame limiter): its fingerprint is stored in the take's `start.json`
   (`config`, fork 0.10.0+), and the engine's `config` lists each deviation
   ([exactness.md](exactness.md) section 4).
3. The emulator logs the pad **applied at every vsync** (`input_log`: two files since
   fork 0.6.0, the one-port records and a `.ports` sidecar with every pad slot; the
   take keeps both), and the in-emulator tables record the per-tick rows and the
   per-vsync movie flag. Nothing is sampled over the network while the person plays.
   Input from a real keyboard or controller is the one source the fork's own replay
   rule was never tested with (**unverified**: a host-played record may belong one
   vsync later than a scripted one), so a person's take is accepted only by its verify
   ([determinism_and_replay.md](determinism_and_replay.md) section 4).
4. The tool polls state every 5 s (keeps the lease alive, notices a closed emulator)
   and copies a partial input log as a safety net.
5. **Enter in the terminal ends the take**: end machine recorded, exact state saved,
   and everything moved **into the take's folder**: the files the emulator wrote come
   out of the instance's write root (taken from the client; it lives under the keep
   root, which no tool deletes), and the card comes from a temp folder of the
   recorder's own (a card with a save left in the fork's scratch would count as a
   keeper and hold the session record open: [session_safety.md](session_safety.md)
   section 5). Closing the window loses the end state; a busy emulator is waited for,
   a gone one ends the take.
6. **Verify**: hidden, uncapped, software-renderer replay of the pad log as an input
   timeline (every pad slot that was used), launched under the timing model recorded
   in the take's `start.json`
   ([determinism_and_replay.md](determinism_and_replay.md) section 13); exact = all
   region hashes and the EE cycle equal at the last vsync. Three tries. The replay's
   configuration fingerprint differs from the take's by design (the renderer is one of
   its keys); `verify.json` records both.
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
- fork (documentation only, at version 0.11.0): fork `agent/docs/EXACTNESS.md` (REPLAY-08, the reference configuration), fork `agent/docs/RECIPES.md` (section 15), fork `agent/docs/SETUP.md` ("The base ini"), fork `agent/docs/SAFETY.md` section 6, fork `agent/docs/FORMATS.md` ("Input records")
- `<decomp>/tools/record_original_play.py`, `tools/ps2_card.py`; `<port>/tools/watch_takes.py`, `tools/take_clock.py`
- project memory: `human-play-recording`, `keep-all-recordings`, `continuous-runs`, `port-watch-from-take`
