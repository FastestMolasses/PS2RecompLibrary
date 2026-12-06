# AI-guided play: how an agent played the whole game on the original

Use this when you want an agent to record a complete, continuous, replayable
playthrough of the original game: as an independent reference for the port, as QA that
reaches every area, and as raw material for a video. This is the method, the framework
pieces, and the pitfalls already paid for. Game tactics appear only as short labelled
examples.

Related: [determinism_and_replay.md](determinism_and_replay.md) (takes, chains,
verify-exact), [capture_recipes.md](capture_recipes.md), [human_takes.md](human_takes.md),
[video_compare.md](video_compare.md). Code: `../../tools/emulator/record_guided_run.py`,
`route_capture.py`, `guided_run_reference/` (reference, stripped of the game route).

Result in the source project (**measured**): 79 takes from the title to the end of the
credits and the clear save, 3 h 14 min 33 s of game time, 181 chapters, every take
verify-exact, all optional collectibles; about 70 short agent lanes over a few days.

**On a new project the kept run is a boot-rooted recording** (**convention**;
[determinism_and_replay.md](determinism_and_replay.md) section 0): one chain from
power-on made with the fork's `pcsx2dbg.recording` (the fork's `RECIPES.md` section 15),
a take per kept stretch, a state per take as an accelerator, the reference
configuration, regenerated after every emulator update. The source project's chain was
**state-rooted** (this library's `record_guided_run.py`, section 10): it replays on the
emulator base that made it and cannot be regenerated on a newer one. The method below
(controllers, scouts, searches, floors, tries) does not depend on which recorder keeps
the result. How tries fit a boot-rooted chain (each part is the fork's documented
behaviour; **unverified** as one workflow): play tries in throwaway sessions from the
chain's end state; when a stretch passes, run the same segment once more in a session
that resumes the recording there (`Recorder.resume`) and close the take; a restored
state followed by the same pad per tick equals the straight run (canonical blocks), so
the kept take repeats the passed try. The cost is the chain's length: proving or
regenerating it replays from power-on.

## 1. What "the agent plays" means (be honest about it)

- The play is **scripted closed-loop controllers written by the agent**, not per-frame
  model reasoning. Each tick the script reads emulated memory and sets the pad.
- The agent's work is: read the code to learn the rules, plan the route, write and
  rehearse controllers, scout blockers, search timings, judge results, and keep a plan
  document current.
- Everything is decided from **emulated memory and tick counts only, never wall time**,
  so a take plays the same hidden or visible and its pad log replays.
- Input is the pad only. The recording session refuses memory writes; teleports and
  pokes are for throwaway scouts' *information*, never for the chain.
- Say this plainly in any video or write-up.

## 2. Rules of the run (project conventions; adapt, but decide them up front)

1. One continuous play from New Game; the run may save but never loads.
2. The agent's run takes **nothing** from a person's recordings (no pad, paths,
   timings, positions). Enforce it in code: one path helper refuses those folders;
   every segment carries a `src` (a route beat, a doc section, a code read, or "new");
   a self-test greps the driver for the forbidden folder name.
3. Deaths, missed jumps and soft locks are failed tries, not part of the kept run. The
   chain must be continuous, not first-try.
4. Survive properly: floors on health/resources per stretch, answer threats, heal, go
   back for items when a later stretch needs them.
5. State the completion goal exactly (which collectibles, where the run ends, which
   save must survive).
6. Let story scenes play out if the recording feeds a video; advance text at a
   readable pace (**Extermination example**: one press per 120 ticks).
7. Failed tries are deleted once the stretch's kept take is verified; the kept chain
   is a recording and is never deleted.
8. Hidden recording is fine; watch later with a `show` command or in the port.

## 3. Plan the route before recording

One plan document (the source's `FULL_RUN_PLAN.md`) with:

- **Area map**: internal area ids -> in-game place names (read from the game's own
  title-card table in RAM; paraphrase, never quote) -> the public guide's section names.
- **Stretches**, each ending at a named checkpoint (tick, area bytes, vitals, key
  items). Mark the evidence for each stretch:

  | Mark | Meaning |
  |---|---|
  | played | a recorded route beat walked it; its waypoints are reusable (re-steered live) |
  | played: constructed | walked only from a constructed start; waypoints reusable, state is not |
  | unplayed: code | the decompiled C, world graph or collision grid covers it |
  | unplayed: guide | only a public walkthrough covers it: a lead, not evidence |

- **Gates**: for each door/switch/event, the code fact behind it (flag, item, counter).
- **Blockers** (B1, B2, ...): stretches nobody has crossed; each gets leads in order.
- **Survivability** per stretch (section 7), **collectibles** with positions, the
  ending and save flow from the code, guide-vs-code disagreements.
- A **public walkthrough is a lead only**: use it to aim code reads and scouts; verify
  on the code or the original; cite and paraphrase, never copy. It was wrong or vague
  often enough (which switch raises what) that every guide step was re-derived.
- Keep the plan's status paragraph *replaced*, not appended, each lane.

## 4. The layers

```
ForkSession (hidden emulator, one tick per step, pad only)
  -> Route: step, rows, set_pad/press, until(pred, limit), stick_toward/goto/walk_path
     -> helpers: face, settle, Use-with-retries, menu drivers, timed inputs
        -> beats: fn(route) plays one small stretch, ends in control
           -> Segment(name, stretch, src, run, done, floor): one take
              -> recorder: tries, verify-exact, keep, chain.json
scouts (hidden, throwaway) | threat monitor (every tick) | timeline (beats + events)
```

- **Route**: every tick is a row (one batched read; counter first and last). `set_pad`
  sends only on change and records after the send. **Every wait has a tick limit** and
  raises with a summary of the last row.
- **Per-area samplers**: add spans and an "owner" table for the area's actors. Pool
  addresses are stable for one load of an area only: find actors **live** by behaviour
  pointer and position, never by a remembered address.
- **Beat**: starts with one fresh row, ends with the player in control and settled. A
  beat that ends in a ledge or ladder action breaks the next beat's start; settle
  between beats.
- **Segment**: `run(route, info)`; `done(route, session) -> (ok, reason)` (area bytes,
  a flag, an item, in control); `floor(checkpoint)` rejects a take that reached its
  goal too weak, because later takes inherit that state.

## 5. Closed-loop movement and interaction

- **Steer** each tick from the live position and the live camera-forward vector toward
  a world point; stick components from dot and cross products; tolerance to arrive.
- **Stuck detection**: under a small distance over 30 to 45 ticks -> raise, skip to the
  next waypoint, or sidestep (a creature's body blocks like a wall: alternate sides).
- **Face** a heading with small stick taps until within a tolerance, then settle.
- **Settle** = idle N ticks, then wait for "in control" (no script, no action, UI
  closed) and the idle animation. The idle state can differ by area; parameterise it.
- **Use with retries**: press 2 ticks, wait up to 40 to 60 ticks on a predicate, else
  settle and press again (4 to 5 tries). A press right after settling is sometimes not
  taken; after an item page closes wait for control to hold 40 to 60 ticks.
- **A Use target is the object's live point**, not a remembered spot: read it just
  before the press when the object moves.
- **Menus**: wait on UI state bytes, move, verify the cursor, confirm, verify the
  effect in memory (exactly the intended item count dropped). Read codes to enter from
  emulated memory at run time.
- **Timed inputs**: press on the tick a live coordinate crosses a line.
- **Text that waits for a button**: gate presses on the script's own wait handshake,
  not on a proxy like "a script is running" (the proxy pressed on nothing).
- Recorded beat pads are **never replayed blind**: the chain's state differs from the
  beat's source (RNG, health, freed pool nodes). Reuse waypoints, re-steer live.
- **Counter pins are meaningless in a chain.** Stand-alone captures idled to a fixed
  main-loop counter because a loaded state ran free for a varying number of ticks;
  in a continuous chain replace them with no-ops.
- A beat's first row has index 0 inside a take; count ticks locally.
- Tick caps tuned on the source snapshot bite in the chain (a half-stick approach
  capped at 200 ticks stopped 5 units short).

## 6. Beats, variants, guards, marks

`beats(*variants, lead_in, guard, heal_below)` builds a segment's run function from
beat names:

- **Variants per try**: try n plays variant min(n, last). Put the rich line (optional
  pickups) first and the safe main line on later tries; record which was played.
- **lead_in**: idle ticks before the first beat (**Extermination example**: the player
  could not move until about 72 ticks after first control; a steering helper read
  that as "stuck").
- **guard**: the set of threat answers allowed during the beats (rock out of grabs,
  melee, stab, shoot, heal) and the heal threshold. Some beats run **calm** (watch, do
  not act): the monitor answering at a Use point made things worse.
- **mark(beat)**: appends (beat name, main-loop counter) for the timeline; it reads
  and sends nothing, so the pad log is identical with or without it.
- Each new beat gets a one-line plain-language objective (the caption).

## 7. Threat policies and survival planning

**Monitor** (every tick, one request): the actor pool's records (status, behaviour
function pointer, hit points, position) plus the player's vitals, action, ammunition
and healing items.

- **Classify by behaviour function**: `POLICY[behaviour address] = (name, reach,
  policy)` with policies melee / shoot / evade / hazard. Threats = actors within a
  multiple of reach, nearest first; dead ones skipped.
- **Log**: hits (health drop + nearest threats), status damage, action changes, first
  tick a threat comes near; minimum health; stats. This log later feeds captions.
- **Act**, in order, only when enabled and in free control: break a grab (rock the
  stick); answer the nearest threat by its policy (turn + melee swings, or lock + fire
  with caps: abort after N rounds without damage, on being hit, on the target leaving,
  on no ammunition); heal below a hard threshold at once, below a soft one only when
  nothing is near; cooldowns per actor.
- The monitor plays its own ticks, then re-sends the beat's pad.
- Things the monitor cannot see hurt: a projectile was not in the policy table
  (symptom: status damage with no damage, nothing near). Trace every pool record when
  the log makes no sense.

**Survival rules that generalize** (the earlier recordings took too much damage
because beats steered to a target with no threat model):

- Never stand still near a threat; waiting for a script or door with an enemy in range
  is a planning bug.
- Run past by default; fight only what blocks the line or chases. Standing and
  shooting often costs more than walking on.
- Read each enemy's rules from the code: attack range, cone, calm-down distance, the
  protection window after a hit, what damages it (an "immune" enemy was only immune to
  the wrong attack).
- The lock takes the nearest target: check the intended target is nearest by a margin
  before spending ammunition.
- A menu stops the game: healing there costs no exposure, but opening it can be
  interrupted.
- Plan the slow killer (a status meter, a latch that caps health) ahead of hard areas:
  enter with margin, use the cure before the area, or fork back for one.
- Floors: enter a boss stretch at full health with spare healing; a table per stretch
  of threats, plan, floor, and **which kept take to fork from** when it keeps failing.
- Take anything cheap that helps; go back for a weapon when the last fight needs it
  (the source run forked back once for exactly that).

## 8. Scouting: read the code first, cap the scouts

- **Read the code before scouting.** One lane spent about 20 scouts on a misread rule
  (a jump test that checks the gap's floor, not the landing); the next lane read the
  function and crossed with one jump. For every blocker: decompiled C, port docs,
  world graph, collision grid, *then* the emulator.
- A **scout** is a hidden run `FN(route, result, args)` from one of the project's own
  states (allowed roots enforced). It fills a result dict; the recorder adds vitals,
  monitor stats, the last events and sparse rows, with error strings capped.
- Kinds: read-only survey; rehearsal of a beat; a grid of candidates; a one-integer
  search (a wait); a path list given on the command line.
- **Cap scouts per lane** (about 10) and have the lane check its context budget after
  every kept take; lanes overran their hand-back mark several times.
- A **heightmap** from exported collision (floors per point, ASCII grid, breadth-first
  path with wall avoidance) gives waypoints as leads; live boxes and actors are not in
  the collision.
- `take --dry` rehearses a whole segment: not verified, not kept, chain untouched. Use
  `--tries 1` in rehearsal: silent retries of the same inputs hide the first failure.
  `--compare-with` compares pad logs with a kept take.
- Scout from the chain's **own** latest state: a scouting start at low health cannot
  answer whether a route works.
- Save states for later lanes with the exact save
  ([determinism_and_replay.md](determinism_and_replay.md) section 6), and list them in
  the plan with the timeline they belong to.

## 9. Checkpoint search for timing-sensitive actions

For a shot, a jump or a wait whose right tick cannot be derived:

1. Reach the decision point in a scout; release the pad; `checkpoint_save`.
2. For each candidate (delay 0..dmax, or a parameter tuple): `checkpoint_restore`,
   truncate the client's rows, refresh one row, restore the monitor's state, resend
   the pad, run the candidate, judge it (no exception, no health loss, target hit).
3. First clean candidate = the answer. For a fight, repeat at each decision point and
   collect the decision list.
4. **Bake** the found plan into the segment as a constant (or let the scout set a
   module global so the real beat code runs in search mode). The take replays the plan
   straight, **without** checkpoints. A take never searches.
5. Confirm with a straight dry run before recording.

Preconditions and limits:

- Restore-then-run must equal the straight run (canonical blocks). Before that, a
  searched shot fired two ticks late in the take.
- Restore before every candidate, the first too.
- A found value holds only on that timeline: after a fork-back, search again.
- A search that pre-steps ticks before its checkpoint must count from the same origin
  as the beat.

**Extermination example**: one boss was killed 6 of 6 searched shots after this
pattern; the last boss's phases became tracking controllers found by scouts, then
replayed straight.

## 10. The recorder loop (the first project's state-rooted recorder)

One try: start from the last kept take's end state and card -> run the segment on the
monitoring route -> `done` -> release pad, run to vsync -> end machine, exact save,
card copy -> checkpoint -> `floor` -> exact-replay verify (3 tries). **Kept only if
reached + above floor + exact**; then the try folder is renamed into the chain and the
other tries removed by a checked remover.

- The same input from the same state reproduces the same failure: each new try varies
  something, and the recorder records what.
- Exceptions inside a segment become a result record naming the beat, not a crash.
- Transport errors fail the try; they are never "not reached". The try records which
  kind it was: **busy** (the emulator was alive: host load, a long run) or **gone**
  (it exited: the try returns at once and says where its files were left)
  ([session_safety.md](session_safety.md) section 11).
- Every take's `start.json` records the timing model it was made under, and `replay`,
  `show` and verify launch under it (a different model than the running session means a
  relaunch) ([determinism_and_replay.md](determinism_and_replay.md) section 13).
- `fork TAKE` abandons later takes; `resume` continues the plan; a `PAUSE` file ends
  the current try cleanly.
- `show` plays kept takes back to back in a window; `backfill` re-runs a kept take's
  segment and compares each tick's position with the kept take.
- Visible pacing: run the emulator uncapped and sleep between ticks to hold the vsync
  rate (using the emulator's own limiter, stopped and restarted per tick, gave 13
  ticks/s). Hidden is 3 to 4 times faster (about 90 ticks/s vs about 26).
- Budget (**measured / estimated**): game time recorded in real time or faster, plus
  retries (+30 to 50%), plus verifies; the emulator is held exclusively while a take
  plays, so share it by taking the lock per take.

## 11. Timeline and chapters (log for the video while you play)

Every take writes `timeline.json`:

- **Beats**: `{beat, objective, start_tick, end_tick, start_vsync, end_vsync, source}`
  from the marks; a beat ends where the next starts.
- **Events**: location changes that hold, movies, story scenes (a script selector set
  for a minimum time), fights (start and end of listed fight beats), pickups / uses /
  heals from a per-tick in-emulator table of inventory and vitals, and saves (the card
  changed; tick unknown -> placed at the take's end and marked derived).
- **Two time bases**: tick (main-loop iterations) and vsync; video time is vsync over
  the field rate, because a movie or load runs many vsyncs inside one tick.
- **Sources per entry**: live, rerun (the segment replayed and its pad log matched
  byte for byte), derived (worked out offline), take. Never present derived as live.
- **Chapters** = events summed over the kept chain: minimum spacing, labels merged,
  repeated locations skipped.
- Add the logging **before** the first kept take. The source project added it mid-run
  and back-filled 38 of 39 takes by exact re-runs; one take's segment code had drifted
  (a shared helper changed) and its beats had to be derived.
- Captions come from beat objectives + monitor events + the plan's reasons
  ([video_compare.md](video_compare.md)).

## 12. Running it as agent lanes

- One short lane per stretch or blocker; each lane ends by updating the plan section
  for its stretch: what was read (code vs measured), what failed and why, what was
  kept, states left for the next lane, next step.
- Brief every lane: read the code first; cap scouts; `--dry --tries 1`; every new beat
  gets an objective line; hand back before the context fills.
- Controller code is repetitive: an edit meant for one near-identical function leaked
  into others and broke a back-fill. Edit one function at a time and re-run a
  back-fill on a take that uses it (a syntax check is not enough).
- Shared helpers must not change behaviour for kept takes: add a new helper instead of
  editing one a kept take used ("kept beats stay as recorded").
- Fork/emulator feature requests go to a separate firewalled lane, written as
  behaviour.
- One emulator at a time per lock; the user's own recording always wins the lock.

## 13. Pitfalls already paid for (checklist)

- [ ] Misread a rule and scouted instead of reading the function.
- [ ] Remembered a pool address across area visits.
- [ ] Waited with an enemy in range; let the monitor act at a Use point.
- [ ] Trusted a searched wait after forking back.
- [ ] Used a take-boundary save as a mid-segment search state.
- [ ] Read a socket timeout as "condition not reached".
- [ ] Rewrote a route for what was an outside write to the controller.
- [ ] A read that was not 32-bit aligned (first run of a never-run tool).
- [ ] A helper that waits for "in control" released a held stance button.
- [ ] Entered a hard area with the slow-killer meter high.
- [ ] Assumed an enemy immune instead of reading what damages it.
- [ ] Could not save at the end: the chain never re-read the card (needs a re-seat).
- [ ] Renderer changed between take and replay late in the game.
- [ ] `git add .` in a lane staged the user's untracked files; stage named paths only.

## 14. Starting the equivalent on a new game

Find these addresses first (they are the whole interface). The first two rows, and the
RNG state, belong in the game's emulator profile (`tick.pc`, `memory.loop_counter`,
`memory.pad`, `pad.latency_ticks`, `memory.rng`: [debug_fork.md](debug_fork.md) section
5); the rest are the run's own and can go in the profile's `memory` under the project's
names or stay in the run's modules:

| Need | Used by |
|---|---|
| main-loop top (tick PC), main-loop counter | stepping |
| processed pad block, pad latency | input, latency constant |
| player position, heading, action/animation state, "in control" predicate | steering, settle |
| camera forward vector | stick direction |
| area / room / entry bytes, load gate, fade, script selector | waits, `done`, phases |
| UI/menu state bytes, cursor, message handshake | menus, text |
| health, resources, inventory array | floors, healing, events |
| actor pool base, stride, slot count; behaviour pointer and position offsets | threats, live lookups |
| RNG state, world clock | rows for the port |
| movie flag | timeline, video |

Order of work:

1. Session + Route + sampler; measure pad latency; title driver to New Game.
2. A boot-rooted recording of that title drive, regenerated `identical` on the same
   build; hidden-vs-visible check. (State-rooted recorder: verify-exact on a 2-minute
   probe.)
3. Movement helpers and a first walk-and-interact beat; a first kept take.
4. Timeline logging and the per-tick event table.
5. Threat monitor before the first combat stretch; floors per stretch.
6. Scout framework and checkpoint search before the first boss.
7. Then the route, stretch by stretch, plan document current.

## Sources

- `<decomp>/docs/FULL_RUN_PLAN.md` (sections 0 to 3, 7 to 11, 38 and the per-lane "what failed and why" sections), `.claude/skills/orchestrator/SKILL.md` (sections 7, 8), `docs/PIPELINE_PERF.md` section 8
- `<decomp>/tools/record_guided_run.py`, `tools/route_capture.py`, `tools/guided_run/{segments,scouts,threats,timeline,heightmap}.py`
- project memory: `guided-run-rules`, `public-walkthrough`, `continuous-runs`, `youtube-commentary-video`
- fork (documentation only, at version 0.11.0): fork `agent/docs/RECIPES.md` (section 15), fork `agent/docs/DETERMINISM.md` ("Recordings across emulator versions", restore-then-run)
