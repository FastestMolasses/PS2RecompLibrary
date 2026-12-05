# Running the emulator safely: locks, ownership, hidden windows, data

Use this when any script or agent starts the original game in the emulator, especially
when several agents share one machine with the user. These rules exist because each was
broken once. They are encoded in `../../tools/emulator/pcsx2_session.py` and in the
fork's launcher; paste the short block of section 10 into every brief that touches the
emulator.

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
  gone. An orphan (owner dead, emulator alive) is left to its lease. A scratch folder
  with no owner record is reported and never removed.
- **The reaper deletes the whole session scratch folder, captures included** (**tool**,
  fork `SAFETY.md` section 6; so does `sessions stop --rm-scratch` on your own session).
  A recording left in the instance root of a crashed session is gone after the next
  reap. Copy or move every keeper out of scratch as soon as it is complete (section 9).
- Never `kill`, `pkill` or `killall` an emulator process. Never identify "your"
  emulator from a process listing: use the session id / PID your own command printed.
- Commands (our driver; they start no emulator):
  `pcsx2_session.py --sessions`, `--reap --dry-run`, `--reap [--reap-lock]`,
  `--stop <session id> [--token T]`. The fork's own, after `pip install -e agent/python`
  in its checkout: `python3 -m pcsx2dbg.sessions list | lock | reap --dry-run |
  reap --locks | stop <session id> --token T`; MCP: `pcsx2_sessions {}` lists, and there
  is no tool to stop another owner's session.
- When a subagent is flagged for interfering with another workload, read its
  transcript for kill / rm / lock actions before using its output.
- The user may be the other holder (recording their own play). A lane that finds the
  lock held waits or reports; it never negotiates by force.

## 3. Lease and shutdown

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

- Every launch builds a fresh scratch tree: a **copy** of the BIOS folder (the BIOS
  writes its NVRAM files beside the image), the base ini rewritten so every folder
  entry points into scratch, empty card and state folders, host input sources off,
  hotkeys off, null audio output, no patches, no updater. The sources are only read;
  tests hash them before and after.
- Default scratch base (**tool**): `<temp dir>/pcsx2-agent`, or `PCSX2_AGENT_SCRATCH`.
  The session list scans every `<temp dir>/pcsx2-agent*` folder plus
  `PCSX2_AGENT_SCRATCH_BASES`, so name a private scratch base accordingly or list it.
- **Scratch outside `~/Documents`** (**macOS**): a rebuilt app needs permission for
  Documents files, and a hidden app blocks forever on that prompt. Symptom: the debug
  server never listens; the app sits in a file open. The launcher refuses scratch
  there and APFS-clones (`cp -c`: instant, no extra disk) a disc image that lives
  there; state files and ELFs are copied the same way. The clone is deleted at close.
- Scratch is never inside the references folder.
- **Write root** (**tool**): the emulator refuses every file write outside its
  instance root (`..`, symlink escapes and existing symlinks rejected). With no root,
  all writes are refused. Give paths relative to the root.
- **States by path, never by slot.** A slot save would replace a user's slot file. The
  legacy driver saved only into free slots 16+ and moved the file out.
- **Protected paths** (never scratch, never written): the user's emulator data folder
  (BIOS, cards, their save slots), the system-wide emulator data folder, installed
  emulator apps, the references folder. The fork's launcher always refuses PCSX2's own
  data folders as scratch; add the project's (`PCSX2_AGENT_PROTECTED`, separated like
  `PATH`).
- The BIOS folder is required and has no default (`PCSX2_AGENT_BIOS_DIR` or the launch
  argument): the user's own dump, in a folder the tools only read.
- Never move, mount, restore or "recover" the user's emulator install or its backups.
  Retiring an old app is the user's decision; it goes to the Trash, not `rm`.
- Delete a session's scratch folder when done (it holds BIOS copies): absolute literal
  path, and only if it is a real directory inside the scratch base (our driver checks).
  **The fork does not do this for you** (**tool**): a cleanly closed session leaves its
  scratch folder in place, with the BIOS copy and everything the emulator wrote, and no
  tool removes it (the session list shows it as an unowned folder). A project that
  drives the client directly, or through MCP, removes those folders itself, after
  moving the keepers out.
- On close, re-hash the source state: a tool must never have changed its input.

## 6. Renderer choice

| Need | Renderer | Why |
|---|---|---|
| Pixel captures, fields, GS memory, states that must contain pixels | **Software** | Only it keeps rendered pixels in GS local memory (**tool**). States saved under a hardware or Null renderer hold fill values where the picture should be |
| Verify-exact replays of a person's takes | Software, uncapped | Fast and enough: play was Metal + window + sound, the replay software and hidden, and all region hashes and the EE cycle were equal |
| Live guided takes and their replays | The **same** renderer for take and replay (the source project settled on Metal for both) | From one late area on, a software-renderer replay of a Metal take differed in EE RAM (a buffer list's order) and IOP timestamps, with nothing shown differing. Earlier takes replayed exact on either |
| Speed only, no pixels | Null or software with presentation off | |

Rules:

- **Never assume the renderer is invisible to the machine.** It was for hours of
  recordings, then it was not. Record the renderer in every take's start record and
  replay with it.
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

Recordings do not live in scratch. The emulator writes every capture into the
instance root, which is scratch: the reaper and `--rm-scratch` delete it whole, and a
cleanup of old scratch folders would too. Move a finished recording into the project's
durable (ignored) folder before the session can be reaped, and write new captures to
new folders: a single file written to an existing path (a state, a table, a WAV) is
overwritten without a question.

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
- Captures stop cleanly at a byte cap and a free-disk floor; whole-run video loops keep
  a disk floor as well ([video_compare.md](video_compare.md)).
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
- Never delete recordings or references (list: ...). Move a finished capture out of
  the emulator's scratch at once; never run a reap or --rm-scratch over a session that
  still holds one. Deletions: absolute literal paths, checked remover, no wildcards.
- Everything the emulator writes is disc-derived: ignored folders only, never docs
  or commits. No disassembly in docs/comments.
- Firewall: if you read emulator source you do not write port or decomp code.
```

## Sources

- `<decomp>/docs/PCSX2_FORK.md` ("Rules that come with it", "Never stop what you did not start", VU1 thread, pixel references), `CLAUDE.md` ("Verification toolkit", "Temporary artifacts and cleanup"), `docs/CAPTURES_AUDIO.md`, `docs/CAPTURES_C7.md` (common rules), `.claude/skills/orchestrator/SKILL.md` (sections 5, 8)
- fork (general fork, branch `agent-debug`; documentation only; first distilled from the same docs in the fork's earlier game-named layout): `agent/docs/SAFETY.md`, `agent/docs/SETUP.md`, `agent/docs/TROUBLESHOOTING.md`, `agent/docs/ROADMAP.md`, `agent/docs/AGENT_GUIDE.md`
- `<decomp>/tools/pcsx2_session.py`, `tools/record_original_play.py`, `tools/record_guided_run.py`, `tools/ps2_card.py`
- project memory: `stop-only-own-emulator`, `no-fullscreen-takeover`, `pcsx2-software-renderer-for-captures`, `pcsx2-audio-recording-for-comparisons`, `keep-all-recordings`
