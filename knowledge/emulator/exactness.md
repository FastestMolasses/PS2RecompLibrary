# What a capture of the original proves: instruments, observer effects, configuration

Use this before you cite the emulator as ground truth ("the original does X, the capture
shows it"), when two captures of "the same" run differ, when you choose how to compare
two runs, or when you set up the configuration a project's captures are taken under. It
says what each comparison can and cannot see, which observations change the run, and
which settings are part of "the same machine".

Related: [debug_fork.md](debug_fork.md) (the features),
[determinism_and_replay.md](determinism_and_replay.md) (recordings and replays),
[capture_recipes.md](capture_recipes.md) (how to capture),
[../lessons/what_paid_off.md](../lessons/what_paid_off.md) section 19 (how the audit
behind this page was run; the method applies to a port too).

Claim kinds: **tool** = behaviour of the debugging fork at engine 0.11.0 (base PCSX2
v2.9.217), **measured** = from the fork's exactness audit (0.10.0) and its follow-up
(0.11.0) (its `agent/docs/EXACTNESS.md`, the ledger this page summarises: 111 claims,
each with a status and the test behind it), **convention** = a project rule. Both ran on
one machine (Apple Silicon, the x86_64 build under Rosetta 2), on the fork's test
program, on a BIOS boot and on one commercial game: from a gameplay state, and over one
scripted run from power-on. No emulator test runs in CI. Rerun the fork's
`agent/tests/test_exactness.py` (your game, profile and a state) and `test_moments.py`
(your game and the script of a route from power-on) before you rely on a row for that
game.

## 1. What "exact" means here

- PCSX2 is not cycle-accurate hardware: it runs code in blocks and takes events at block
  ends ([determinism_and_replay.md](determinism_and_replay.md) section 1). Whether its
  machine equals the console is outside this page.
- The property that matters for a decomp or a port is narrower and checkable: **the tool
  reports the emulated machine without changing it, and reproduces it.**
- **Convention:** cite a capture with its engine version, its configuration fingerprint
  (section 4) and, for anything beyond a memory value at a stop, the ledger row that
  covers the way it was observed. A sentence in a doc is a claim; only a check that would
  fail if the claim were false is proof.

## 2. What each comparison can see

| Instrument | Sees | Does not see |
|---|---|---|
| **Root hash** (`hash_regions`, a frame store's per-frame hash) | EE RAM, scratchpad, the EE and IOP hardware-register backing arrays, GS privileged registers, VU0 memory, IOP RAM, SPU2 registers and sound RAM, EE and IOP CPU registers (VU1 memory only when asked for) | the **cycle counters**, GS local memory (VRAM) and GS drawing state, VU1 registers, the event schedule, timer internals, DMA / GIF / VIF / SIF / IPU FIFO state, CDVD, SIO, pads, memory cards, SPU2 voice and reverb internals |
| **Cycle counts** (`ee_cycle`, `iop_cycle`, reported beside every hash) | the emulated instant | anything else |
| **Whole end state**: a save state taken at the end, compared with the baseline's entry by entry, plus a hash of GS local memory | everything the emulator itself needs to continue the machine (the widest view it offers, at one instant) | history between the two instants |
| **A run with no stop inside** against the same run stopped at every vsync | whether stopping and hashing themselves change the run | |

Rules that follow (**tool**, **measured**):

- **Equal root hashes mean equal contents of the hashed regions, not equal machines.**
  Always compare `ee_cycle` and `iop_cycle` too. A replay can reach the recorded memory
  at another emulated instant; before 0.10.0 `restore_frame` reported such a replay as
  `verified`, and the divergence finder ignored `iop_cycle` and a store that ended early
  (both fixed: `cycles_verified`, `same_length`).
- **Compare states entry by entry, and only states saved by engine 0.11.0 or later.** A
  PCSX2 state also holds host-side values no load reads back: three host addresses (GIF
  path buffers, SPU2 voice buffers, a PS1 CD-ROM pointer), a GIF packet counter that a
  save itself changes, and a recompiler scratch word. Until 0.10.0 two states of one
  emulated instant therefore differed between two processes, and between a run that had
  loaded a state and one that had not, with every cycle count and hash equal
  (**measured**; it was why nobody could compare end states across processes). Since
  0.11.0 the fork writes those fields as zero when it saves: equal machines give equal
  state entries, across processes too, with the scratch word left for the comparing
  tool to leave out. States saved by older engines or by upstream still hold the
  addresses: for those, use the hashes plus cycles.
- **A frame-store record is not a stop.** A store's per-frame record is taken inside the
  vsync start, before that vsync's interrupt bits are raised; a `run {vsyncs}` stop is
  parked after. At the same vsync and cycle counts they differ in the EE and IOP
  hardware-register regions (the interrupt status words) and the EE CPU region; RAM
  regions are equal. Compare stores with stores and stops with stops; a per-vsync table
  from a store and one from stepping disagree about interrupt status words.
- **A stop's `exact` field is a constant** (true for every stop but a timed-out halt). It
  is not a measurement; rely on the ledger's rows.
- **An input log holds no end hash**, and its header holds a count and a hash of the
  armed stop probes, not the set. Record the end machine yourself (our takes do:
  `end.json`), or replay under a capture.

## 3. What observing costs

Measured against the run that used nothing, from one checkpoint, in three views: every
vsync's cycle counts and all-region root hash, the whole end state, and the run with no
stop inside (**measured**: test program 40 vsyncs, one game 120 vsyncs).

| Observation | Effect on the run |
|---|---|
| Stops at vsyncs, the run cut into pieces, `halt` or v1 `pause` at random host times | none |
| Inline `count` and `log` probes (EE and IOP), watch tables on tick, vsync or a PC | none |
| Captures: hash-only, with contents and fields, with state keyframes; free running or stepped | none |
| Memory reads of any region (hardware-register arrays included), hashes, status queries, a memory search; at every stop, and on a **second connection** during another connection's blocking `run` | none |
| `activity` (what the devices are in the middle of) asked at every vsync of a whole run | none |
| The audio tap, a GS dump, symbols loaded, presentation on | none |
| GS field and VRAM reads, **software renderer** | none |
| GS field and VRAM reads or a capture with fields, **hardware renderer** | cycles and memory hashes equal, but the **GS state differs afterwards** (the read downloads render targets into GS memory): approximate pixels and not neutral for the GS |
| The tick PC armed or disarmed mid-run, at a branch target | none |
| A stop probe at a PC some path **runs through** | that path's block ends there; no difference was measured on the two programs, no bound is proven. Since 0.10.0 arming one is flagged in the reply (`path_may_run_through`, `run_through_pcs`) |
| A checkpoint, a state saved mid-run and never restored; `restore_frame`, then on | none |
| **A state saved at an awkward moment** (0.11.0: the middle of a disc read, the IPU decoding a movie, a memory card being addressed, voices sounding), restored in the same process (`state_load`, `checkpoint_restore`) or loaded by a **fresh process**, then run on | none: equal to the process that never restored, at every vsync for 240 vsyncs after each moment and in the whole end state (a BIOS boot: 3 moments; one game from power-on: 6 moments), and from the earliest moment to the end of the route (8,475 vsyncs) |
| An input due on the first vsync after a load; an input log with sticks and two pad slots replayed (0.11.0) | none: the replay equals the uninterrupted run; the same inputs one vsync late show within 2 vsyncs (the control) |
| **A memory watch**, even log-only on bytes that are never written | **changes timing**: 2 EE cycles (test program) and 5 (game) at the first vsync, then another path. Never armed during a run you compare |
| v1 breakpoints, memchecks, v1 IOP reads, the v1 `watch_change` poller | perturbing or host-timed: keep them out of compared runs |
| Host load (10 busy processes), the frame limiter on | none (**measured**, one game) |

Controls that must fail, and did: one flipped RAM bit, split probe blocks with the tick
armed, a store with one recorded cycle count off by one, a recording made under another
configuration, inputs applied one vsync late after a load.

**Know what a stop is in the middle of** (**tool**, 0.11.0): `activity` (MCP
`pcsx2_state_info {activity: true}`) reports, read-only, a disc read in flight, the IPU
busy, DMA channels started, a memory card being addressed and upstream's write guard,
voices sounding and pending events. Use it to choose where a state is saved, to tell a
quiet stop from the middle of a load, and to pick the moments for the fork's
`test_moments.py` on your own game. Every such instant is still a vsync boundary or a
tick stop: a stop in the middle of a compiled block does not exist in this engine.

Still untested at 0.11.0 (do not cite as proven; the ledger says what experiment would
decide each): a second game and other routes (everything above about a game is one game
and one route); **a route that writes a memory card** (by the fork's reading of the
code upstream refuses a state load for 300 vsyncs after a card write, and a state does
not carry the card image); a program
that reads two controllers; the audio tap's sample exactness and its marks, and the
mixed samples across a load; field parity in GS replies; card re-seats; host controller
input; a visible window; MTVU; a hardware renderer beyond the one measurement above;
any host other than the one above.

## 4. The configuration is part of the machine

**The defect** (**measured**; the audit's highest-severity finding): no recording said
which machine made it. Speed hacks, clamp and round modes, the game database's per-game
fixes, patches and the BIOS were unrecorded, and a replay across two settings failed
with nothing to say why.

What changes the machine history (**measured**, one game, one state, 120 vsyncs; "same"
= every vsync's cycle counts and all-region hashes equal to the baseline):

| Changed setting | Result |
|---|---|
| a second process, host load, the frame limiter, MTVU on, a hardware renderer, VU flag hack off, game fixes off, full FPU mode | same in this window (not a guarantee for another game; MTVU is host-timed by design; a game that reads pixels back differs under a hardware renderer) |
| PCSX2's default-on speed settings turned **off**: wait-loop fast-forward, INTC status fast-forward, instant VU1 | **different** cycle counts and hashes: they are part of PCSX2's timing |
| fast CDVD on | same cycles, **different memory** (disc data arrives at other times) |
| EE cycle rate changed | different (the control) |

So "PCSX2 defaults" is itself a configuration, and a default that changes in a later
PCSX2 changes captures silently unless it is recorded.

What the fork does since 0.10.0 (**tool**; its `API.md` "Configuration provenance",
`FORMATS.md` section 10):

- `config` reports the effective emulation-affecting configuration **after the game
  database was applied**, as flat keys with one fingerprint; `hello.emulator` carries
  `config_fingerprint` and `reference_config`.
- Every recording carries it: a frame store's `run.json`, a `<state>.json` beside a saved
  state, a `<log>.json` beside an input log, with the game's serial and CRC and a count
  of writes made to the machine from outside. `restore_frame`, `state_load` and the
  client's `replay()` compare and **name the differing keys**; a difference is a
  warning, never a refusal. `pcsx2dbg.provenance` compares recordings offline.
- **The reference configuration `reference-1`**: what a ground-truth capture runs with.
  Timing model 3; EE and IOP recompilers; EE cycle rate and skip 0; fast CDVD off; MTVU
  off; patches, cheats and widescreen or no-interlacing patches off; host file system
  off; the game database's fixes **on** (and recorded by name with the clamp and round
  modes they select); a fixed clock; the software renderer. Recorded but not judged: the
  default-on speed settings above, clamp and floating-point control words, fast boot,
  frame rates and the BIOS identity (two BIOS versions are two machines).
- **The launcher**: with its generated minimal ini it now writes the reference values
  explicitly and fixes the clock (2026-01-01 00:00:00) unless one is given; with a base
  ini of your own it forces nothing unless the launch asks for `preset="reference"`.
  The values equal PCSX2's defaults on this base, so no existing recording's timing moved.
- **The fingerprint changes once, when the game's executable starts** (**measured**,
  0.11.0, one game: one key, the game fixes). PCSX2 forces one fix on while the BIOS
  runs and applies the game database's fixes when the game boots, so a fingerprint taken
  at power-on names the BIOS phase and one taken in the game names the game's. Compare
  fingerprints taken in the same phase. A boot-rooted recording stores both (at `begin`
  and at `finish`), and regeneration compares both.
- A GS read under any renderer but the software one says so in its reply
  (`renderer_warning`, 0.11.0), and the reference check names the renderer.

What a project does (**convention**):

- Take ground-truth captures under the reference configuration, with the software
  renderer; when a game needs another setting, record why, once, in the project's docs.
- Store the fingerprint with every capture and take. The library's drivers write
  `config` (fingerprint and whether it is the reference) into `launch.log`,
  `snapshot.json` and each take's `start.json`, and a verify reports a replay whose
  fingerprint differs from the take's (`../../tools/emulator/README.md`; the session
  driver's part was run against a BIOS boot, the recorders' was not). A recording made before 0.10.0 has none: treat its configuration as
  unknown, keep the ini it was made with, and on the first launch with that ini under a
  0.10.0 engine record the fingerprint once, so later runs can be checked against it.
- Compare captures only within one fingerprint, one BIOS and one timing model; when two
  people's captures differ, compare their configurations before the game.

## 5. Statements this overturned (so nobody repeats them)

| Was said | What holds |
|---|---|
| "Memory watches have no observer effect" | they change timing while armed (section 3); inline probes and tables do not |
| "Equal root hashes mean equal machine state" | equal hashed regions; cycles, GS memory and device internals are outside the hash |
| "`restore_frame` verified = the replay is the recording" | true since 0.10.0, when cycle counts are compared too |
| "A replay arms the recording's stop probes" | it compares and warns; arm them yourself |
| "With no client attached the fork behaves like upstream" | the fork's timing model is always on; that timing model 1 with the engine idle equals unmodified upstream is an assumption, never measured |
| "GS reads are exact" | the bytes of GS local memory, with the software renderer; nothing compares a pixel with an independent reference |
| "A state restores the whole run" | a state does not carry the card image: a replay across a save to the card starts from a different card unless the card file travels with it |
| "A blocking `run` does not answer a second connection" (the audit's own finding, 0.10.0) | it does: the test had shared one connection (in Python `Instance.client()` always returns the same `Client`); with `Instance.new_client()` the server answered throughout a blocking run. Three of the ledger's rows had claimed more than was run |
| "Two state files of one machine differ, so states cannot be compared" | true until 0.10.0 across processes; since 0.11.0 equal machines save equal entries (section 2) |
| "Check that a tick PC is exact: every stop says `exact: true`" (the fork's own profile instructions) | `exact` is a constant; the check is `path_may_run_through: false` in the reply that arms the PC |

## Sources

- fork (general fork, branch `agent-debug`, at `484716df6`, engine 0.11.0; documentation only): fork `agent/docs/EXACTNESS.md` (instruments, the measured table, "Awkward moments, measured", defects, the reference configuration, the status of every claim, where the next audit continues), fork `agent/docs/API.md` ("Configuration provenance", `activity`, a second connection), fork `agent/docs/FORMATS.md` ("The instant of a frame record", sections 9 and 10), fork `agent/docs/DETERMINISM.md` ("State bytes do not depend on the process"), fork `agent/docs/AGENT_GUIDE.md`, fork `agent/docs/CHANGELOG.md` (0.10.0, 0.11.0), fork `agent/docs/TESTS.md` (`test_exactness.py`, `test_moments.py`), fork `agent/docs/PROFILES.md` (the tick PC check)
- decomp `docs/PCSX2_FORK.md` (a boot-rooted route replays identically on the newer base; settings are part of the machine: record an old recording's fingerprint once at migration)
