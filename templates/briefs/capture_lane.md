<!--
BRIEF TEMPLATE: capture lane (record the original: routes, pixels, sound, per-tick tables)
Use when: a question can only be answered by the original running.
Model tier: strong for capture/route design; mid for repeating a designed capture.
Fill every <PLACEHOLDER>, delete this comment, keep the whole brief under ~1,500 words.
Only ONE lane may hold the emulator at a time. Check the run lock before launching it.
How to write briefs and why each part exists: knowledge/agents/lane_briefs.md.
-->

# Brief: <LANE NAME> — capture on the original

**Goal:** <ONE LINE: record <WHAT> on the original so that <WHICH QUESTION / PORT ROWS>
can be decided>.
**The user's instruction:** "<QUOTE>"
**How this project records:** everything kept as a recording is a take of the project's
boot-rooted chain `<CHAIN FOLDER>`: made with the fork's own recording from power-on
(the fork's `agent/docs/RECIPES.md` section 15), under the reference configuration with
its fingerprint recorded, reachable from boot by recorded inputs alone, and regenerated
after every emulator update. A capture (table, probe, picture, sound) starts from a state
on that chain. <LEGACY, only if the project has them: its state-rooted takes, where they
are, and how each is proven after an emulator update>.

## State
- Decomp `<hash>`, port `<hash>` (main). Last verified: <reference counts / gate result>.
- Other lanes running now: <NAME: what, which files>. Do not touch their files.
- The emulator run lock `<LOCK PATH>` is <free / held by NAME until ...>.
- Start state(s): `<REFERENCE STATE or KEPT TAKE>`.

## Read first
- `docs/INDEX.md`; the fork's `AGENTS.md` (its own top section) and, under its
  `agent/docs/`, <`AGENT_GUIDE.md`, `SAFETY.md`, the recipe you need in `RECIPES.md`>;
  `<CAPTURES DOC>` for the format of existing captures.
- The game's profile `config/pcsx2-agent-profile.json` (tick PC, loop counter, pad word
  and latency): take addresses from it, do not retype them.
- The code that decides what you are capturing: decomp `src/<func>.c` for <FUNCTIONS>.
  Read it before designing the capture, so the capture samples the words the code reads.

## Rules for the emulator
- Launch only through `<EMULATOR DRIVER>` (hidden, scratch data folder, run lock, your
  own session). Identify your session by the id / PID your own command printed. Stop
  only that one. Never leave an emulator running.
- The run lock is `<LOCK PATH>` for every tool. If you use the fork's MCP tools or its
  Python client directly, pass that path (`lock` / `PCSX2_AGENT_LOCK`): the fork's own
  default is a different lock, and then two emulators run at once.
- The emulator writes what you ask for under the project's keep root (`[emulator]
  keep_root`, exported as `PCSX2_AGENT_KEEP`), in the instance's write root: take that
  path from the client (`ForkSession.root`, the launch reply), never build it by hand.
  No tool deletes it. The scratch folder (BIOS copies) is disposable and removed when
  your session shuts down. Never `rm` under scratch or keep by hand: list leftovers with
  `python3 -m pcsx2dbg.sessions clean --dry-run`. Collect each finished capture into
  `build/<task>/`.
- No reply is not a game answer: *busy* (the emulator is alive; wait for the run with
  `run_wait`, or `halt`; never repeat the command blindly) and *gone* (your session is
  over; relaunch) are host conditions. Report them as such.
- Before a long capture ask for its disk budget (`capture_start {dry_run: true}`).
- Never touch the user's own emulator folders, save slots or memory cards; use dedicated
  files. Never move or "recover" the emulator install.
- Setting changes are scoped to this job and restored byte for byte (hash the config
  before and after): pixels need the software renderer; audio capture needs <SETTING>.
- Scripted sessions run with the pad unbound from the host's keyboard/controller.
- Every recording carries the emulator version, the timing model and the configuration
  fingerprint (a boot-rooted recording stores them itself) and is replayed under the
  model that made it. A state alone, with no recorded inputs leading to it from
  power-on, is not something to keep.
- You may read the fork's `agent/` folder (docs and the Python client). You do not read
  the emulator's source in this lane (firewall).
- The fork compares the profile's `serial` and `crc` with the running disc and refuses
  another game's profile; do not override that. After loading the profile, still step a
  few ticks and check the loop counter advances by 1.

## Scope (in order)
1. Design: which ticks, which addresses/fields, which frames; write it in the capture doc
   before recording.
2. Record: <per-tick table / frame fields / sound exchange / route beats>. Prefer played
   input over constructed state; a constructed start is labelled as constructed with
   every changed byte cited.
3. Verify the recording replays exactly (`<VERIFY COMMAND>`; for a take of the
   boot-rooted chain: `regenerate` on the same build reports `identical`), on the same
   renderer.
4. Compare with the port where a port tool exists (`<COMPARE COMMAND>`) and report the
   first difference; do not fix the port in this lane.

## Where to work
- Outputs: `build/<task>/` in the decomp (ignored). Recordings and captures that a doc
  will cite are KEPT and listed in the report; intermediates are removed at the end
  (`tools/agents/safe_remove.py`).
- You own: `<CAPTURE TOOL FILES>`, `<CAPTURES DOC>`. Edit shared capture tools only while
  holding the run lock.

## Checks before each commit
- Tools you wrote were RUN on a real session (memory reads are 4-byte aligned).
- `python3 tools/agents/check_no_disassembly.py --staged`; nothing from `build/` staged.

## Hard rules (non-negotiable)
- Never commit, print in full, or paste disc-derived material (ISO, ELF, disassembly,
  extracted assets, RAM dumps, captures, original code/data). No disassembly in comments
  or docs: cite addresses, describe behaviour in words or C.
  Run `python3 tools/agents/check_no_disassembly.py --staged` before every commit.
- Commit with `git commit -- <paths>` on files only you touch; never `git add .` / `-A`.
  Messages end with `<ATTRIBUTION LINE>`. Never push (pushes need the user).
- The original game runs only through `<EMULATOR DRIVER>` under the run lock
  `<LOCK PATH>`; never while someone else holds it (the user may be recording); never
  stop an emulator, session folder or lock you did not start; shut yours down. Firewall:
  an agent that reads the emulator fork's source never writes port code or decomp src/.
- Never delete recordings: <RECORDING FOLDERS>. Deletions: absolute literal paths only,
  never wildcards or unguarded variables; for many files use `tools/agents/safe_remove.py`.
  Scratch goes in `build/<task>/`.
- Leave untracked and uncommitted user files alone: <LIST>.
- Console SDK manuals may be used as sources of hardware and library facts (cite the
  manual and section); no <FORBIDDEN DEPENDENCIES>; the project stays
  isolated from the user's other repositories; public guides are leads only (cite and
  paraphrase, never copy).
- No background wait loops left running; no windows unless the user asked; tests and
  emulators run headless/hidden.
- A lesson that would help a *different* game (a compiler, tool or emulator behaviour, a
  PS2 rule, a pipeline bug and how it hid, a process pitfall): one line in
  `docs/LIBRARY_INBOX.md` (what, where the evidence is). Do not read the library for it.

## Budget and hand-back
- Hand back at a clean boundary before ~250k tokens of context. Check your context after
  every kept capture (or ~10 probes) and stop at ~180k: write the report, list what is left.
- Keep tool output small (`tail`, `grep -c`, `wc -l`; never `cat` a big file or a log).
  Read big docs by section (`grep -n '^## ' <doc>`, then that range).
- Do not wait idle on a long job in this context; start it, and check back with short
  commands.
- Cap probes: after ~10 probes without progress, read the code again.

## If it looks structurally impossible
Stop and report the structure; do not grind against it. Examples: "the state cannot be reached from any kept take" (needs the user's play), "the emulator differs from itself between renderers here", "the value depends on host timing". If the fix needs a
change in a file another lane owns, do not make it; describe it in the report.

## Report (keep it short; this is what the orchestrator merges from)
```text
RESULT: <DONE | PARTIAL | BLOCKED> <LANE NAME>
Commits: <hash> <one line> ...            (or "none; scratch at build/<lane>/")
Changed: files, one line per group
Evidence: each check run, its exact verdict line, and the reference it compares to
Kept captures: <absolute path, what it holds, which doc cites it>
Replay exactness: <verify lines>
First difference against the port (if compared): <take:row, field, original vs port, in words>
Emulator settings changed and restored: <which, hashes equal: yes/no>
Session stopped: <yes, id>
Docs updated: ...
Not done / open: ...
Not verified: every claim you could not check
Structural problems found: ...
Did you run every tool you wrote? On what input?
Scratch to keep / to delete: absolute paths
```
