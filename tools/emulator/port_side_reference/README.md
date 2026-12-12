# tools/emulator/port_side_reference — take tools that lived in the port

Use this when your native port can already replay inputs and you need to (a) feed it the
original's recorded timing and random stream so a tick-by-tick comparison stays
meaningful, (b) start it anywhere through the game's real load path, or (c) compare what
it did per tick / per frame with the original. These are the port repository's tools for
that, kept as **worked examples**.

Parent folder (the emulator drivers these build on): [`../README.md`](../README.md).
Method and rules: [`determinism_and_replay.md`](../../../knowledge/emulator/determinism_and_replay.md),
[`capture_recipes.md`](../../../knowledge/emulator/capture_recipes.md),
[`human_takes.md`](../../../knowledge/emulator/human_takes.md).

## Status of everything here: `reference`

Every file is tied to one game's addresses, one port's developer switches (`EM_*`
environment variables) and one project's recording folders. Each file's header says in a
few lines what the technique is and what to adapt. What was changed while copying:

- Header block (`Origin: <port>/tools/<file> @ aaa50ba1`, `Status: reference`, technique,
  what to adapt). The logic is otherwise verbatim.
- Hard-coded checkout paths became environment variables: `PORT_DIR` (the port checkout,
  default: the current directory), `DECOMP_DIR` (the decomp checkout, default
  `<PORT_DIR>/../decomp`), `PORT_BIN`, `ISO_PATH`, `BOOT_ELF`. `sys.path` now points at this
  library's `tools/emulator` for the emulator drivers.
- Long game-specific tables were cut to a few labelled entries (`# Extermination example`),
  with a note of what was removed: the beat / chain / route-set tables and per-beat
  exception lists of `mid_route_beats.py`, the start-point and constructed-start tables of
  `build_start_saves.py`, the chain table of `guided_chain.py`, the anchor table of
  `record_rand_replay.py`.
- No recorded data is included. Every output these tools write is disc-derived timing or
  state (ignored `build/` folders in the source project, never committed, recordings never
  deleted).

Checked here: `python3 -m py_compile` on every file. **Nothing was run**: they need the
emulator, the port binary and the recordings. They also import port modules that are not in
this library (`reference_root`, `drive_replay`, `export_module_loader`, `test_save_reference`,
`test_load_reference`, `test_memcard_host`, `test_area01_render_reference`,
`test_player_slide_reference`), and they call the emulator modules (`route_capture`,
`pcsx2_session`, `record_original_play`, `record_guided_run`) by the names those had in the
source repository; the generalized copies in `../` may have moved some names behind their
config object.

## Files

| File | Purpose | Inputs | Output | What to adapt |
|---|---|---|---|---|
| `record_drive_replay.py` | Record the original's per-read disc-drive time for route beats | beat folders (source state, inputs, rows) | `<beat>.reads` ("counter sector count fields"), `receipt.json` | where your game keeps its read sequencer state |
| `record_drive_replay_guided.py` | The same for whole takes; `--loader` module-loader reads + busy polls, `--bank` sound-bank transfer answers | kept takes (start state, pad log, card events, end hashes) | `<take>.reads`, `<take>.loader` ("L ..."), `<take>.bank` ("B ..."), raw tables, receipts | read / loader / transfer call sites; keep "key = the issuing tick's counter" |
| `record_rand_replay.py` | Record rand()'s state word just before a named anchor call (an area entry) | beats that cross the anchor | `table.txt` ("key state"), `receipt.json` | rand()'s address, the anchor's return address |
| `record_beat_rands.py` | Record rand()'s state word after every row of a beat | beats | `<beat>.txt` ("script frame, state") | the state word's address |
| `take_clock.py` | Back-fill one per-tick value (the world clock) for takes recorded before the recorder sampled it | a take | `clock.txt` ("counter clock") | the span list |
| `capture_from_take.py` | Turn kept takes into route-capture folders, offline (unpack each take's end save state; rows and inputs from the take's record) | kept takes | `<set>/<take>/` RAM / scratchpad / GS dumps, `snapshot.json`, `trace.json`, `manifest.json` | save-state entry names, trace columns |
| `build_start_saves.py` | Build a memory card per start point by running the ORIGINAL save writer over a recording's RAM; verify with the original loader and the port's translations | route captures, the user's ELF, an EE interpreter harness | `start_saves/<name>/` (a host card folder + `start.json`) | writer / reader addresses, progress block, save directory name |
| `mid_route_beats.py` | Run any beat alone in the port from its start card (pad + path steering); check no fail-stop, end progress block, end position; a run named in `CARD_PROOF` is checked against the ORIGINAL loading the same card with the same pad (a card that misses the recording's end is no regression when the original misses it the same way; `CARD_LIMITS` names beats that still fail and why) | start cards, beat traces | `<beat>.log`, pass / fail per beat | beat table, progress-block "owned" bytes, fault patterns |
| `guided_chain.py` | Play several consecutive takes from ONE start card with no reload; compare every frame with the takes' rows; `--branch` replaces the last take by a constructed original capture and feeds its memory writes to the port (`--poke-shift`); `--gs-dump c<n>` dumps by engine counter | a start card, takes as a route set, drive tables | `run.log`, `trace.jsonl`, pad / anchor files, `report.txt` | chain table, the port's start-at switches |
| `watch_takes.py` | Stitch a take chain into one input recording, play it in the port from boot (window or `--check`), compare every tick; `--from` / `--at` fast-forward | take chain (`take.rec`, `input.log`, `rows.tbl`), drive tables | stitched `.rec`, the port's playback log, per-segment comparison, the frontier | EMREC columns, phase rule, the one-vsync pad shift between recorders |
| `compare_frame_order.py` | Compare the per-frame order of coordinator calls and behaviour callbacks, original vs port, with a shrinking allow-list and a mutation self-test | the original's frame traces, the port's frame-trace JSONL, an allow-list | PASS / FAIL with each frame's first divergence | scope list, alignment state |

## How these fit together

```
ORIGINAL (debugging emulator)                               PORT (native)
-----------------------------                               -------------
record a take / a beat  ───────────────►  take files: start state, input.log (pad per vsync),
(../record_original_play.py,              rows.tbl / take.rec (one row per game tick: counter,
 ../record_guided_run.py)                 pad read, area, position, heading, rand word, clock),
        │                                 end state + machine hashes
        │ exact replay of the take, with one more table / probe
        ├─ record_drive_replay*.py ─►  .reads / .loader / .bank   ─►  served by the port's drive
        ├─ record_rand_replay.py   ─►  anchors "key state"        ─►  port sets its rand state
        ├─ record_beat_rands.py    ─►  per-row rand words         ─►  port takes the word per frame
        ├─ take_clock.py           ─►  per-tick world clock       ─►  port follows it
        └─ (frame traces)          ─►  per-frame event lists      ─►  compare_frame_order.py

capture_from_take.py  : take end states ─► capture folders (route sets)
build_start_saves.py  : capture folder  ─► a memory card made by the ORIGINAL save code
                                                         │
mid_route_beats.py    : card + one beat's pad + path ────┤  discovery: does it fault? does the
                                                         │  progress block end right?
guided_chain.py       : card + several takes' pads ──────┤  frame-exact: rows vs the port's trace
watch_takes.py        : all takes from boot, stitched ───┘  tick-exact: (segment, offset) compare,
                                                            the frontier = first segment that leaves
```

Read it as three levels of strictness, used in this order as an area matures:

1. **Does it run?** (`mid_route_beats.py`) A loaded game is not the recording's machine, so
   only fail-stops, the progress block and the end position are checked.
2. **Is a stretch frame-exact from a card?** (`guided_chain.py`) One card before an area
   change, then pads only; the recording's rand word, clock, load ends and drive timing are
   supplied so that a difference comes from logic.
3. **Is the whole run tick-exact from boot?** (`watch_takes.py --check`) Every tick of every
   take, in one process, no reload. The frontier it prints is the project's progress metric.

The comparison aids (drive replay, rand replay, clock, load anchors) are never game
behaviour: in the source port they are developer switches, off by default and not offered in
the launcher. The default port answers disc reads at host speed.

## One copy per module

`record_drive_replay.py`, `record_drive_replay_guided.py` and `build_start_saves.py` here are **shims**: the one copy of each lives in `tools/iop` and `tools/services`.

## Emulator fork client (2026-12-05)

`take_clock.py` and `record_rand_replay.py` follow the general fork's client 23474dc19 (fork version 0.8.0). Not run against an emulator.
They take the write root from the client (`record_original_play.instance_root`,
`ForkSession.root`), and `take_clock.py` replays under the take's own timing model
(`replay_config_for(start)`) with every pad slot (`timeline_args(take)`). `watch_takes.py`
reads the 32-byte input records of one port (all the source project's takes used one
controller); a take with a second controller also has `input.log.ports`, read with
`record_original_play.pad_tracks()`.
