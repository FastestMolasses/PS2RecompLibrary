# Running the emulator safely: locks, ownership, hidden windows, data

Use this when any script or agent starts the original game in the emulator, especially
when several agents share one machine with the user. These rules exist because each was
broken once. They are encoded in `../../tools/emulator/pcsx2_session.py` and in the
fork's launcher; paste the short block of section 10 into every brief that touches the
emulator. Facts marked **tool** are the fork's behaviour at version 0.11.0.

All rules here are **project conventions** unless marked **tool** (PCSX2 / fork
behaviour) or **macOS**.

## 1. One run lock, with an owner

- One lock path per project (source project: `build/.pcsx2.lock`), taken with `mkdir`
  (atomic), holding an `owner.json` that names the holder: owner PID, start time, a
  caller label, the hash of a session token, the session id (**tool**: the fork's
  `agent/docs/SAFETY.md`).
- **Set the lock path yourself, everywhere** (**tool**). The fork's client defaults to
  one lock per user in the temp folder (`<temp dir>/pcsx2-agent.lock`); the variable
  `PCSX2_AGENT_LOCK` (or the `lock` launch argument) names another. Tools with different
  lock paths do not exclude each other, so a project gives its own path
  (`[emulator] run_lock`) to *all* of its tools: the MCP server's registration
  (`env` in `.mcp.json`), every script, every ad-hoc shell. The library's drivers export
  it; a hand-written script that imports the client must set the variable before the
  import or pass `Session(lock=...)`. Symptom of a split lock: two emulators running at
  once although "the lock was free".
- **Only the holder removes it.** `release()` refuses a lock it did not take. Because
  the folder is not empty, a stray `rmdir` cannot remove an owned lock.
- A session takes the lock for exactly as long as an emulator of its own runs, and
  waits for it like any job (`lock_wait`). Recorders take it per take, so other lanes
  get turns between takes.
- **A polled lock starves a waiter** (**measured**, source project 2026-12-06): when one
  tool re-takes the lock back to back (a batch of short sessions), a second tool that
  polls for it can wait indefinitely; one lane's items waited up to 35 minutes behind a
  chain of short sessions. A batch driver pauses a few seconds between takes (longer
  than the waiters' poll interval), or the lock queues its waiters; the fork's lock
  does not queue (**unverified** for versions after 0.11.0).
- **"Is an emulator running?" is asked by process name** (`pgrep -x PCSX2`; the
  library's `pcsx2_session.emulator_running()`, `[emulator] process_name`), never by
  command line: a command-line pattern also matched a shell whose text merely named the
  emulator's path (another lane waiting for the lock).
- Parallel instances: a parent takes the lock once and gives workers a *lane number*
  and the held-lock path; a worker accepts the held lock only if an ancestor process
  holds it. Each lane gets its own debug port and PINE slot.
- The lock is a transient runtime path. Never commit it, never list it as a receipt,
  and never "clean" it.
- Symptom of a violation: "run lock held" when nothing of yours runs. Do not remove
  it. List sessions first (section 2). A lock is stale only when its owner process is
  dead *and* no emulator it recorded is alive; the reaper decides that, not you.

Cost: before ownership existed, an agent cleaning up "its" run killed another agent's
emulator (picked from a process listing), deleted that session's scratch folder and
removed and recreated the shared lock. The other run retried; nothing else was hit,
but only by luck.

## 2. Owned sessions only: never stop what you did not start

- Every session writes an **owner record** beside its scratch folder
  (`<scratch base>/<session id>.session.json`): the creating process's PID, start time
  and parent PID, a label, the token hash, and every emulator's PID, start time and
  port. Written at launch, removed at close.
- Close runs only in the creating process. Another process may stop a session only by
  **session id**, from the owner's process tree or with the session's token.
- Signals go only to a recorded PID **whose start time still matches** (PID reuse
  guard). A shutdown command goes only to a debug server that reports the recorded PID.
- The reaper removes only sessions whose owner is dead **and** whose emulators are
  gone, and then only the session's record and the **disposable** part of its scratch
  (section 5). An orphan (owner dead, emulator alive) is left to its lease.
- **No cleaning command deletes a recording** (**tool**, since 0.7.0; fork `SAFETY.md`
  section 6). Before 0.7.0 `sessions reap` and `sessions stop --rm-scratch` deleted a
  session's whole scratch folder, captures included, against the fork's own rule that
  recordings are never deleted. If a project pins an engine older than 0.7.0, that
  hazard is still there: move every keeper out of scratch as soon as it is complete.
- Never `kill`, `pkill` or `killall` an emulator process. Never identify "your"
  emulator from a process listing: use the session id / PID your own command printed.
- Commands (our driver; they start no emulator):
  `pcsx2_session.py --sessions`, `--reap --dry-run`, `--reap [--reap-lock]`,
  `--stop <session id> [--token T]`. The fork's own, after `pip install -e agent/python`
  in its checkout: `python3 -m pcsx2dbg.sessions list | lock | reap --dry-run |
  reap --locks | clean --dry-run | clean | stop <session id> --token T`; MCP:
  `pcsx2_sessions {}` lists, `{reap: true}` and `{clean: true}` (with `dry_run`) remove
  only what is disposable, and there is no tool to stop another owner's session.
- When a subagent is flagged for interfering with another workload, read its
  transcript for kill / rm / lock actions before using its output.
- The user may be the other holder (recording their own play). A lane that finds the
  lock held waits or reports; it never negotiates by force.

## 3. Lease and shutdown

- **A launch refuses what cannot work** (**tool**): an engine the client cannot drive
  (another MAJOR version, or older than 0.5; override `allow_incompatible_engine`), and
  a profile whose `serial` / `crc` names another game than the one running (override
  `allow_profile_mismatch`, only for another pressing of the same program). In both
  cases the instance is shut down again and the error says why. Do not override to
  "get going": a profile for another game sets a tick PC that is never passed, or worse,
  one that is.
- Every instance has a **lease**: it exits by itself after N seconds without a request
  (source defaults 900 s for tools, 1,800 s in our driver, a day for a visible play).
  A crashed client therefore leaves nothing running. Long idle stretches inside a tool
  need a heartbeat (the human-play recorder polls state every 5 s).
- Shutdown order (**tool**): the shutdown command first (VM stops, emulator exits, about
  0.5 s, no dialog possible), SIGTERM only after 20 s, then SIGKILL; then check no
  process is left. A SIGTERM during the VM's own shutdown can abort the emulator and
  leave a crash report.
- Every tool run ends by proving "no emulator process of mine is left".
- Never leave an emulator running at the end of a task. Never leave background wait
  loops: a `pgrep -f "<cmd>"` loop matches its own command line and never ends; wait
  on a PID instead.

## 4. Hidden windows (and the two exceptions)

- Automated runs never put a window in front of the user. macOS launch pattern:
  `open -g -j -n` (no activation, hidden, new instance), then hide the process again
  through System Events while it boots; `-nogui`; presentation off. Hidden is the
  default; the launch option `visible` shows the window and is for when the user asks.
- Other systems (**tool**, the fork's docs; **unverified**, nobody has run them): on
  Linux a hidden launch needs a virtual X display that you start yourself and name in
  `PCSX2_AGENT_DISPLAY` (for example an Xvfb server), and is refused without one; on
  Windows the process starts with a hidden start-up window and the client needs the
  `psutil` package.
- Never take over the user's screen. A full-screen computer-use takeover to click an
  emulator menu was stopped by the user at its first action. If a step truly needs UI
  control: ask first, use background app control only. Note (**tool**, 2.6.3): menu
  items report disabled when pressed from the background; a temporary hotkey binding
  (restored afterwards) does reach the app.
- Exceptions, each granted explicitly by the user for one purpose:
  1. recording the user's own play (a visible window is the point);
  2. a guided run the user wants to watch live (later relaxed to hidden + watch later).
  Even then: scratch data, the run lock, the lease, and the window is shown once, with
  no later focus stealing.
- Decide every input from emulated state, never from wall time, and a hidden run plays
  exactly like a visible one ([determinism_and_replay.md](determinism_and_replay.md)).

## 5. Scratch data roots and protected paths

- **A session writes two trees** (**tool**, since 0.7.0; fork `SAFETY.md` "Where a
  session's files are"), so that everything a tool may delete is in one and everything
  worth keeping is in the other:

  | Tree | Holds | Lifetime |
  |---|---|---|
  | **Scratch**: `<scratch base>/<session id>/` | the emulator's data folder (generated ini, **BIOS copies** and their NVRAM, blank cards, caches), cloned disc images, the launcher's copies of a state file or ELF | removed when the instance shuts down, BIOS copies first; after a crash by `sessions reap` or `sessions clean` |
  | **Keep**: `<keep root>/<session id>/` | `<instance>/` = the **write root** (every capture, state, input log, table, picture, audio file the emulator wrote because somebody asked), `<instance>.log` and `<instance>.stderr.log` (why the emulator exited), `<instance>.json`, `session.json` | **never deleted by a tool**; a session that wrote nothing leaves no folder |

- **Name a durable keep root** (**tool** + **convention**). The default keep root is
  `<scratch base>/keep`, in the temp folder, which the operating system clears by itself
  (macOS after about three days without access; many Linux systems at every boot). Set
  `[emulator] keep_root` in `ps2project.toml` (the library's drivers export it as
  `PCSX2_AGENT_KEEP`; `Session(keep_base=...)`, `pcsx2_launch {keep}`): a folder outside
  any repository that must stay free of game data, on macOS not under `~/Documents`.
  `python3 tools/doctor.py --project <repo>` warns when a project names none.
- **Take the write root from the client, never build it by hand** (**tool**):
  `Instance.root`, the launch reply, `hello.instance.root`; in the library's driver
  `ForkSession.root`. It moved in 0.7.0 (it was `<scratch>/<session>/<instance>/root`,
  with `emulator.log` beside it), and code that had built the path broke.
- Every launch builds a fresh scratch tree: a **copy** of the BIOS folder (the BIOS
  writes its NVRAM files beside the image), the base ini rewritten so every folder
  entry points into scratch, empty card and state folders, host input sources off,
  hotkeys off, null audio output, no patches, no updater. The sources are only read;
  tests hash them before and after.
- Default scratch base (**tool**): `<temp dir>/pcsx2-agent`, or `PCSX2_AGENT_SCRATCH`.
  The session list scans every `<temp dir>/pcsx2-agent*` folder plus
  `PCSX2_AGENT_SCRATCH_BASES`, so name a private scratch base accordingly or list it.
  The session id `keep` is reserved.
- **Scratch and keep root outside `~/Documents`** (**macOS**): a rebuilt app needs
  permission for Documents files, and a hidden app blocks forever on that prompt.
  Symptom: the debug server never listens; the app sits in a file open. The launcher
  refuses both there and APFS-clones (`cp -c`: instant, no extra disk) a disc image that
  lives there; state files and ELFs are copied the same way.
- Scratch is never inside the references folder.
- **Write root** (**tool**): the emulator refuses every file write outside its
  instance root (`..`, symlink escapes and existing symlinks rejected). With no root,
  all writes are refused. Give paths relative to the root.
- **States by path, never by slot.** A slot save would replace a user's slot file. The
  legacy driver saved only into free slots 16+ and moved the file out.
- **Protected paths** (never scratch, never keep root, never written or deleted from):
  the user's emulator data folder (BIOS, cards, their save slots), the system-wide
  emulator data folder, installed emulator apps, the references folder. The fork's
  launcher always refuses PCSX2's own data folders, the home folder and the file-system
  root; add the project's (`PCSX2_AGENT_PROTECTED`, separated like `PATH`).
- The BIOS folder is required and has no default (`PCSX2_AGENT_BIOS_DIR` or the launch
  argument): the user's own dump, in a folder the tools only read.
- Never move, mount, restore or "recover" the user's emulator install or its backups.
  Retiring an old app is the user's decision; it goes to the Trash, not `rm`.
- **Cleaning up is the fork's job, through its own commands** (**tool**). Shutdown
  removes the instance's scratch. For what crashes and older versions left behind:

  | Command | Removes | Never removes |
  |---|---|---|
  | `sessions clean --dry-run` | nothing: lists every leftover with owner, age, size and contents (also the answer to "what is on this disk") | |
  | `sessions clean`, `sessions reap` | what is provably disposable (BIOS copies, emulator data, disc clones) of closed and dead sessions, and scratch folders without a record that no process uses | keepers; anything of a live or orphaned session; a folder it does not recognise |
  | `sessions clean --session ID --delete-keepers` | that one ended session's keepers too, after printing each path and size. Command line only: there is no MCP equivalent | anything of a live session |

  A keeper found inside scratch (a memory card that holds data, the write root of a
  session made before 0.7.0, any file the tools do not recognise) stays where it is and
  keeps its session record. **A driver never deletes a fork session folder or a keep
  folder itself**, and nobody deletes by hand under a scratch base or keep root while a
  session is listed as alive. (The library's driver used to remove the session's scratch
  folder at close; since 0.7.0 that is the launcher's work and the driver deletes
  nothing.) Deleting keepers is the human's decision.
- A tool that gives the game a memory card puts the card file in a temp folder of its
  own and removes it itself: a card with a save, left in the fork's scratch, counts as
  a keeper and holds the session record open.
- On close, re-hash the source state: a tool must never have changed its input.

## 6. Renderer choice

| Need | Renderer | Why |
|---|---|---|
| Pixel captures, fields, GS memory, states that must contain pixels | **Software** | Only it keeps rendered pixels in GS local memory (**tool**). States saved under a hardware or Null renderer hold fill values where the picture should be |
| Verify-exact replays of a person's takes | Software, uncapped | Fast and enough: play was Metal + window + sound, the replay software and hidden, and all region hashes and the EE cycle were equal |
| Live guided takes and their replays | The **same** renderer for take and replay (the source project settled on Metal for both) | From one late area on, a software-renderer replay of a Metal take differed in EE RAM (a buffer list's order) and IOP timestamps, with nothing shown differing. Earlier takes replayed exact on either |
| Speed only, no pixels | Software with presentation off | The Null renderer aborts on the fork's current base at the first primitive that asks for coverage alpha (**tool**, 0.11.0: an upstream assertion); the source project used it on the earlier base |

Rules:

- **Never assume the renderer is invisible to the machine.** It was for hours of
  recordings, then it was not. Record the renderer in every take's start record and
  replay with it. The fork's audit agrees from the other side (**measured**, 0.10.0, one
  game): with a hardware renderer the per-vsync cycle counts and memory hashes equalled
  the software run's, but a GS field or VRAM read **changed the GS's state** for what
  followed, and a game that reads pixels back can differ. The fork's reference
  configuration for ground truth is the software renderer, the renderer is one of
  the keys in a recording's configuration fingerprint, and since 0.11.0 a GS read under
  any other renderer carries `renderer_warning` ([exactness.md](exactness.md)
  sections 3 and 4).
- Pixel references: VU1 on the EE thread (MTVU off). With VU1 on its own thread, two
  runs with identical EE state and identical displayed field differed in 221,348 bytes
  of GS memory (letterbox rows and two other areas).
- Take pixel references **at loop tops**. A GS read at the vsync wait can still depend
  on host timing (one of three identical runs lacked a frame's last text line).
- Changing the user's own emulator settings for a capture (renderer, audio recording)
  is allowed only inside that capture job: hash the ini and cards before, restore the
  setting after. With the fork's scratch ini this is no longer needed: prefer it.
- The emulator rewrites some of its own settings on exit (window geometry, play time).
  That is expected; it is why sessions run on a scratch copy.

More: [../ps2/display_and_fields.md](../ps2/display_and_fields.md),
[../ps2/gs_conformance_method.md](../ps2/gs_conformance_method.md).

## 7. Audio capture rules

- Record the original's sound only for comparison captures (sound tests, comparison
  videos); restore any setting afterwards.
- Use the emulated-time tap. Stock PCSX2 2.6.3 offered no recording a hidden session
  could start: the debug WAV log is compiled out of release builds (it kept the ini
  keys and wrote nothing), the built-in media capture starts only from a menu or hotkey,
  asks for a path, and needs an FFmpeg of the emulator's own CPU architecture.
- A visible play with sound uses the normal audio backend; hidden runs use null output
  (the tap does not need an output device).

Details: [../ps2/spu2_audio.md](../ps2/spu2_audio.md).

## 8. Memory card files

- Never use the user's cards or slots. Each take gets its own card file
  (`card_start.ps2`, copied to `card_end.ps2` at the end); a replay starts from a
  scratch copy of `card_start.ps2`.
- The emulator's fresh card files look unformatted and the game's own Format failed
  on them in the source project. Write a formatted empty card with
  `../../tools/emulator/ps2_card.py`, card in slot 1, slot 2 off.
- A card that holds a real save you want to keep (a clear save, a test fixture) is a
  recording: never delete it.
- Why a chain of state-loaded takes cannot save without a re-seat:
  [determinism_and_replay.md](determinism_and_replay.md) section 8 and
  [../ps2/memory_card_and_saves.md](../ps2/memory_card_and_saves.md).

## 9. Never-delete lists and cleanup

Never delete (name them in the project instructions *and* in every brief):

- the references folder (original captures and named states = oracle inputs);
- every recording: reference route captures, the user's takes, the kept chain of a
  guided run, drive/rand replay tables, start saves, fight recordings;
- the user's disc image, ELF, config and extracted assets;
- receipts a committed doc cites.

Where recordings live (**tool**, since 0.7.0): the emulator writes every capture into
the instance root, which is under the keep root, and no cleaning command removes it
(section 5). With a durable keep root named, a recording is safe where it was written;
with the default keep root (in the temp folder) the operating system removes it within
days, so move it into the project's durable (ignored) folder at once. Move, do not
copy, and move a state's side file (`<state>.json`, the fork's provenance, 0.10.0+) with
it: a write root left empty lets the launcher drop the keep folder, and a copy leaves a
second one under the keep root for good (the library's drivers:
`record_original_play.collect`, `ForkSession.snapshot`). Leftovers are removed only with
the client's `sessions clean`, never `rm` (**convention**, source project 2026-12-06,
`docs/LIBRARY_INBOX.md`). A crashed session's files stay under
`<keep root>/<session id>/`; collect them from there. Write
new captures to new folders: a single file written to an existing path (a state, a
table, a WAV) is overwritten without a question, and `capture_start` refuses a folder
that is not empty. Keep folders hold data derived from the BIOS and the disc: never
commit or publish one.

May delete (generated, unreferenced): failed tries of a guided stretch once its kept
take is verified; scout scratch; byte-identical duplicate attempts (keep the digests
in the manifest); intermediate screenshots and trial objects.

How to delete:

- Absolute literal paths only. Never wildcards, never an unguarded variable. Use a
  checked remover (our recorders: the path must be absolute, inside the expected
  scratch folder, not a symlink).
- Prefer a new output folder to clearing an old one.
- Removing a git worktree with force deletes its untracked scratch too: move what you
  need out first, as a separate checked step.
- One folder per task under the ignored build tree, so it can be removed as a unit.
- **The disk budget of a capture** (**tool**, 0.7.0; fork `API.md`). A capture stops
  cleanly at `max_bytes` (8 GiB), at `max_frames`, or when free space falls under the
  floor `min_free_gb`: **2 GiB** unless given, per machine through
  `PCSX2_AGENT_MIN_FREE_GB`. A capture that names `max_frames` is estimated before
  anything is written (planning figures, not a measurement of the scene) and refused
  unless it fits above the floor with a margin of one half; the error gives the free
  space, the estimate and how many frames fit. Ask first with
  `capture_start {dry_run: true}`. The floor was a fixed 20 GiB before 0.7.0: on a
  nearly full disk every capture, however short, was refused, and so was every test
  that captures. Whole-run video loops keep a disk floor as well
  ([video_compare.md](video_compare.md)).
- Fork outputs never mix with an older emulator's captures: mirror the old layout
  under a new root with a manifest per set.

A tool-argument pitfall worth a guard: a card tool once wrote an 8.6 MB card named
`--help`. Flag-like path arguments print usage.

## 10. Block to paste into every brief that touches the emulator

```
- The original runs only through the project's emulator tools, under the run lock;
  never while someone else holds it (the user may be recording). Wait or report.
- Never stop, kill or clean an emulator, session folder or lock you did not create in
  this task; identify yours by the session id / PID your own command printed.
- Hidden only; no windows, no screen takeover. Shut your session down; leave nothing
  running; no background wait loops.
- Scratch outside ~/Documents; never write the user's emulator data, cards or slots.
- One run lock: the project's path (PCSX2_AGENT_LOCK = <path>) in every tool you start.
- Never delete recordings or references (list: ...). The emulator writes under the
  project's keep root (PCSX2_AGENT_KEEP = <path>); take an instance's write root from
  the client, never build the path. Clean leftovers only with the fork's
  `sessions clean` (never --delete-keepers, never by hand under a scratch base or keep
  root). Deletions of your own files: absolute literal paths, checked remover, no wildcards.
- No reply is not a game answer: "busy" = the emulator is alive (wait for the run or
  halt it; do not repeat the command), "gone" = this session is over (read the cause,
  relaunch).
- Everything the emulator writes is disc-derived: ignored folders only, never docs
  or commits. No disassembly in docs/comments.
- Firewall: if you read emulator source you do not write port or decomp code.
```

## 11. No reply: busy or gone

A request that gets no reply is a **host condition, never the game's answer**. Since
0.7.0 the client says which one (**tool**, fork `API.md` "No reply: busy or gone"):

| | Means | Carries | Do |
|---|---|---|---|
| `EmulatorBusy` (a `TimeoutError`); MCP `{error: "busy", next: [...]}` | no reply within the timeout, and the process is alive | the command, the time waited, the VM's state, whether it advances, for a run its `run_seq` | after `run`, `step_ticks` or `restore_frame` the run **goes on inside the emulator**: `run_wait {run_seq}` returns its stop, `halt` ends it at the next vsync. After any other command, check its effect before repeating it |
| `EmulatorGone` (a `ConnectionError`); MCP `{error: "gone", next: [...]}` | nothing listens and the process is not alive | exit status where the system gives one, the cause (the lease ran out, a shutdown command, a crash report, a signal), the last log lines | this session is over: read the cause, relaunch, never retry on it. The bridge drops the instance and releases the run lock |

- **Never reuse a connection with an outstanding reply** (**tool**): replies carry no
  request id, so the late reply would be read as the answer to the next request. The
  client closes the connection after a timeout, a failed read or an interruption; a raw
  socket client must do the same. (Before 0.7.0 the client kept the connection, and a
  reply sent in pieces to a closed connection could end the emulator with a broken-pipe
  signal; both are fixed in the fork.)
- The client's default timeout is 600 s per request; the MCP bridge waits `timeout_s`
  plus `PCSX2_AGENT_REPLY_SLACK_S` (30 s) for tools that run the emulator. For long
  runs use `run {async}` and `run_wait`.
- **The library's driver** maps these to `EmulatorBusyError` and `EmulatorGoneError`,
  both under `TransportError` (a `BaseException`, so a beat's `except Exception` or
  `except TimeoutError` can never read one as "the game did not get there"), each with
  the fork's `.info`. A retry wrapper relaunches on gone, waits on busy, and records
  which it was.

## Sources

- `<decomp>/docs/PCSX2_FORK.md` ("Rules that come with it", "Never stop what you did not start", VU1 thread, pixel references), `CLAUDE.md` ("Verification toolkit", "Temporary artifacts and cleanup"), `docs/CAPTURES_AUDIO.md`, `docs/CAPTURES_C7.md` (common rules), `.claude/skills/orchestrator/SKILL.md` (sections 5, 8)
- fork (general fork, branch `agent-debug`, at version 0.11.0; documentation only; first distilled from the same docs in the fork's earlier game-named layout): fork `agent/docs/SAFETY.md`, fork `agent/docs/SETUP.md`, fork `agent/docs/API.md`, fork `agent/docs/CHANGELOG.md`, fork `agent/docs/TROUBLESHOOTING.md`, fork `agent/docs/ROADMAP.md`, fork `agent/docs/AGENT_GUIDE.md`, fork `agent/docs/EXACTNESS.md` (the renderer rows)
- `<decomp>/tools/pcsx2_session.py`, `tools/record_original_play.py`, `tools/record_guided_run.py`, `tools/ps2_card.py`; decomp `docs/LIBRARY_INBOX.md` (2026-12-06: the polled lock, process detection by name), decomp commit bfc66380
- project memory: `stop-only-own-emulator`, `no-fullscreen-takeover`, `pcsx2-software-renderer-for-captures`, `pcsx2-audio-recording-for-comparisons`, `keep-all-recordings`
