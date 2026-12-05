# tools/emulator/guided_run_reference - an AI-played run of the original game (worked example)

Use this when you want an agent to play the original game inside the debugging emulator by
script: one main-loop tick per step, pad input only, every decision taken from emulated
memory. The files here are the stripped reference of the Extermination run (title to credits,
about 80 takes): the framework is verbatim, the game route is cut down to a few labelled examples.
The method, its rules and its lessons are in
[`../../../knowledge/emulator/ai_guided_play.md`](../../../knowledge/emulator/ai_guided_play.md);
the session wrapper and the recorder are described in [`../README.md`](../README.md).

Everything these tools write (rows, pad logs, save states, timelines, scout results) is
derived from the disc: keep it under a git-ignored `build/`.

## Files

| File | Purpose | Status | Inputs | What to adapt |
|---|---|---|---|---|
| [`../route_capture.py`](../route_capture.py) | The base layer. `Sampler` (one batched read of named address spans per tick, counter read first and last), `Route` (step one tick, set / press the pad, `until(pred, limit)`, closed-loop `stick_toward` / `goto`, trace + snapshot), walking / facing / Use helpers with retries, menu drivers, `run_beat` (beat from a source state, trace.json, a snapshot that is checked to resume), `events` (change log of a trace), the two emulator back ends, pad corrections and the phase lock (re-recording an older emulator's captures tick for tick). | reference | `pcsx2_session.py`, `fork_states.py`, `parse_pcsx2_state.py` beside it; a `ps2project.toml` (it imports config names from `pcsx2_session`); save states | every address and offset: `PLAYER`, `SPANS`, the decoders, `in_control`, the action codes, the grab codes, the UI bytes; write your own beats |
| `segments.py` | The guided run's take scripts. `Segment` (run / done / floor), `beats()` (beat names -> a run function; variants per try; guard set and heal threshold; marks for the timeline), the title driver, item and healing-menu helpers, walks that answer a threat, pool queries (`find_node`, `live_nodes`), the `done` helpers, and the registries `EXTRA_BEATS`, `OBJECTIVES`, `SEGMENTS`, `PLAN`. | reference | `../route_capture.py`; `threats.py` (the route object it is given is a `threats.GuidedRoute`); the recorder `../record_guided_run.py` | all beats, waypoints, constants, the four registries; keep the classes and the registry shape |
| `scouts.py` | Hidden scouting scripts `FN(r, res, args)` run by `record_guided_run.py scout`: read-only surveys, a beat rehearsal, grids of candidates and one-integer searches, each try from the same emulator checkpoint. | reference | `../route_capture.py`, `threats.py`, `segments.py`; one of your own save states | every scout body; keep the checkpoint-search pattern and the result shape |
| `threats.py` | The threat monitor. `Monitor` reads the actor pool and the player every tick, logs hits / infections / threats coming near, and (when a segment allows it) acts by policy: rock out of a grab, melee, lock and shoot, heal from the menu. `GuidedRoute` hooks it into `Route.step` and gives `calm()` and `guarded()`. | reference | `../route_capture.py` on `sys.path` (`segments.py` inserts it) | `POOL` / `STRIDE` / `SLOTS` / `FIELDS`, the player words, `POLICY`, the four action routines |
| `timeline.py` | Per take: `timeline.json` (beats with start / end ticks and a caption; events: locations, pickups, item uses, heals, movies, scenes, fights, saves). Over the chain: chapter timestamps for a video. Also the per-tick `ev` table definition the recorder arms. | reference | a take folder (`start.json`, `end.json`, `rows.tbl`, `movie.tbl`, `ev.tbl`, the cards); the fork's `pcsx2dbg.tables`; numpy | `EV_SPANS`, `take_ticks()`, the name tables; `GP` must be the recorder's output folder |
| `heightmap.py` | Offline floor heights and a grid path from exported collision: an ASCII map of the highest floor per cell, every floor over a point, walls in a height band, a breadth-first walk between two points that prints the turns as waypoints. | reference | an exported collision file of the source project's own format, or a live grid section copied by `scouts.g18_grid` (needs that project's `export_collision.decode_grid`, in the library under `../../assets/`) | `load()` only |

Checked: every file compiles (`python3 -m py_compile`), has no undefined names (ruff `F`),
and the six modules import together against a stub `pcsx2_session` (module-level code only:
the span tables, the registries, `beats()` resolving every kept beat name). **None of them was
run against an emulator after stripping**, and none was tested on a second game.

## How these fit together

```
pcsx2_session.ForkSession          hidden (or visible) emulator stopped at the main-loop top;
   | step(1), pad(), read(), pine    one step = one main-loop iteration ("tick")
   v
route_capture.Route                rows[] (one decoded row per tick), inputs[] (pad changes with
   |                                their tick), until(pred, limit), stick_toward / goto
   v
threats.GuidedRoute(Route)         step() = monitor.before_step() + one tick; calm(), guarded()
   |
   v
beat  fn(r)                        one small stretch: walk, face, Use, wait for the script,
   |                                wait for control; raises on a timeout or a failed check
   v
segments.beats(names...)           run function of a Segment: per beat a fresh row, a mark
   |                                (beat, main-loop counter), the guard set around the beat
   v
segments.Segment                   run(r, info) -> done(r, session) -> floor(checkpoint)
   |
   v
record_guided_run.py take          from the last kept take's end state: one try = one emulator
   |                                session; kept only if done, above the floor, and a hidden
   |                                replay of the recorded pad log ends on the same machine;
   |                                else the next try (seg.attempt selects the variant)
   +--> take folder                 input.log, rows.tbl, ev.tbl, end.p2s, threats.json,
   |                                timeline.json; chain.json lists the kept takes in order
   +--> scout NAME --state S --script FN [--arg ...]
            scouts.FN(r, res, args) answers one question from a state; inside it,
            checkpoint_save / checkpoint_restore try a grid or search one number;
            the found constant goes into segments.py, the take replays it straight
timeline.py                        marks + rows.tbl + ev.tbl -> timeline.json; chapters over the chain
heightmap.py                       offline: floors and a grid path from collision -> waypoint leads
```

Rules the code relies on (project conventions of the source run; evidence: the modules'
docstrings and `record_guided_run.py`):

- **Emulated state only.** A decision reads emulated memory and counts ticks; never wall
  time, never the screen. Then a take plays the same hidden or visible, and its pad log
  replays exactly.
- **Closed loop.** Beats steer from the live position and camera every tick, so a beat
  recorded from one state still works from wherever the chain stands. Beats written against
  a snapshot's main-loop counter ("pins") mean nothing in a continuous chain; `segments.py`
  turns them into no-ops.
- **Every wait has a tick limit** and raises (`TimeoutError`); a failed try is a record with
  the beat's name and the last row, not a crash.
- **Calm and guarded.** The monitor may play its own ticks between a beat's ticks only inside
  `r.guarded(allow=...)`; anything precise (a jump, a ledge grab, a Use press, a menu) runs
  inside `r.calm()`.
- **Scouts search, takes replay.** A take never restores a checkpoint. A search runs in a
  scout and leaves a constant (a wait, a press line, a list of fire decisions) in
  `segments.py`.
- **A segment names its source** (`src`): a recorded beat, a doc section, a code read, or
  "new" (scouted). The recorder refuses a segment without one.

## How to start the equivalent for a new game

1. **Find the addresses** (emulator memory search, the decomp, a few probes). Minimum set:
   - the main-loop top (the tick stop) and a counter that goes up by one per iteration;
   - the player: position, facing yaw, an action / state byte, health (and any other meter
     that can end the run);
   - the area / room / spawn-entry bytes;
   - "a script or cutscene owns the game" (a selector, a flag) and "a menu is open" (the UI
     object's state bytes): together they define `in_control(row)`;
   - fade and load flags (a load in progress, a movie playing);
   - the pad block the game reads (to measure the latency from `pad()` to the game's own
     read; the source run measured a fixed few ticks, and that occasionally a read returns
     nothing for one tick);
   - the camera forward vector (the stick is camera-relative) or whatever your game steers by;
   - the entity list: base, record size, slot count, and per record a live flag, the
     behaviour function pointer (it identifies the kind), position, hit points;
   - inventory and resource counters (ammunition, healing items, keys);
   - UI / menu state: page id, cursor, prompt state.
2. **Write the row** (`route_capture.SPANS`, `decode`, `in_control`, `summary`): start small;
   add a span when a beat needs to wait on it.
3. **Calibrate movement**: which stick direction is "forward" relative to the camera
   (`RIGHT_SIGN`), how many ticks after a load the player can move (the source run measured
   about 72 after first control), the tolerance at which a walk stops.
4. **Write three helpers and trust nothing else yet**: walk to a point (`goto` /
   `walk_path`, with a stuck test), face a yaw, press Use until a predicate holds (retry: a
   press right after the player settles is sometimes not taken).
5. **Write the first beats and `run_beat` them** from a save state; read `events()` of the
   trace to learn what each interaction changes.
6. **Write the title-to-first-control segment** and the probe segment (a scripted pad for N
   seconds): the recorder uses the probe to measure the offset between the pad log and the
   replay timeline.
7. **Add the monitor** (`threats.py`) once something can hurt the player: first observe only
   (hits, what was near), then one policy at a time, each proven by a scout.
8. **Scout before every new room** (`survey`, `g17_items`, `heightmap.py`), rehearse the new
   beats from the last kept take's end (`g17_run`), then record the take.
9. **Mark beats and write captions** (`mark`, `OBJECTIVES`) from the start: the timeline costs
   nothing while recording and cannot be recovered exactly afterwards (a later rerun only
   works while the segment code still produces the same pad log).

## Sources

- `<decomp>/tools/route_capture.py` @ 61be81f3
- `<decomp>/tools/guided_run/segments.py`, `scouts.py`, `threats.py`, `timeline.py`,
  `heightmap.py` @ 61be81f3
- `<decomp>/tools/record_guided_run.py` @ 61be81f3 (how segments, scouts and the timeline are
  called; read for this README, copied separately as `../record_guided_run.py`)
