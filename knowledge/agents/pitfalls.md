# Pitfalls already paid for

Use this when something odd happens while running lanes (a merge loses files, a replay
drifts, a 100% does not link, a lane goes quiet), and before you write a brief: grep this
file for the symptom first. Every row cost the Extermination project real time; rows
marked **Cost** hid for a day or more.

Format: **symptom → cause → rule**. Kinds of claim: *convention* (project practice),
*tool* (behaviour of git / shell / the emulator / objdiff / the container runtime),
*compiler* (named where it applies). Game-specific rows are kept only where they teach
a general rule; they are labelled "Example". Grep by keyword; do not read whole.

## Index (grep the symptom; read one table, not the file)

| Your trouble is with | Section |
|---|---|
| commits, staging, worktrees, merges, a gate that broke after a "harmless" commit | 1 Git and worktrees |
| several lanes or heavy jobs at once; timeouts; the container service | 2 Parallel load |
| exported or generated assets that are stale or wrong | 3 Exporters and generated assets |
| starting, stopping or reading the emulator; captures; save states | 4 Emulator sessions and captures |
| a replay that drifts; the port differing from the original; comparison videos | 5 Replay and port comparison |
| matching, the integrator, objdiff numbers, the link | 6 Matching and integration |
| tests that pass wrongly, hang or are too long | 7 Tests |
| shell commands and macOS behaviour | 8 Shell and macOS |
| what agents themselves do wrong (claims, labels, scope) | 9 Agent behaviour |
| an agent playing the game | 10 AI-driven play |

## 1. Git and worktrees

| Symptom | Cause | Rule |
|---|---|---|
| A lane's scratch (test cards, probe output) is gone after cleanup | `git worktree remove --force` deletes the worktree's untracked files with it (*tool*) | Move the scratch to main's `build/` first, as a separate command, check the move, then remove. Two lanes' scratch was lost this way (regenerable, no recordings). |
| `worktree remove` says the path does not exist | `git -C <repo> worktree remove <path>` resolves `<path>` from `<repo>` (*tool*) | Pass an absolute path. |
| The user's untracked files appear staged | a lane ran `git add .` or `git add -N .` "to inspect status" | Never `git add .`, `-A` or `-N .`; stage named paths only. |
| Your files appear in another job's commit, under its message | two committers share one working tree and index ([parallel_git.md](parallel_git.md)) | Check `git diff --cached --name-only` is empty before staging; never stage while a chain's commit agent is active. |
| A pathspec commit swept another job's unfinished edits | `git commit -- <path>` takes the **working-tree** file, not your hunks (*tool*) | Pathspec commits only for files nobody else touches; for shared files stage hunks from HEAD ([parallel_git.md](parallel_git.md)). |
| A "comment-only" source commit breaks the byte-identical gate | the build recognises a stub by the file's **first non-empty line**; a note above the marker made it compile the stub as C | Markers are syntax: nothing above them. Gate every `src/` change, comments included. |
| The clean build fails though the incremental one passes (**Cost: most of a session**) | 22 source files had been committed empty; stale objects masked it | Run a periodic clean build + gate; never trust an incremental pass alone. |
| A chain step is "approved" but main does not have it | its commit agent found nothing to stage | Check `git log` per step, not the chain summary. |
| A build tool fails with a file-lock error, or two trees disagree | the repo sat in a cloud-synced folder (evicted files; a second stale copy existed) | Keep the repos outside synced folders; name the one canonical checkout in HANDOFF. |
| A lane edits a doc another chain maintains | no file fence in the brief | List owned files and forbidden files in every brief; apply doc hygiene after the chain finishes. |
| A reverted step's saved patch is gone | the revert step deleted the blocked step's patch | A revert saves the diff first; never delete another step's patches, receipts or captures. |

## 2. Parallel load

| Symptom | Cause | Rule |
|---|---|---|
| Tests time out, lanes hand back incomplete sweeps | two lanes' sweeps plus replay chains pushed load to ~50 on 10 cores | One sweep at a time across worktrees (a lock in the shared git dir); at most ~3 heavy lanes; stagger gates. |
| An oracle test hangs under load | its forked workers can deadlock | Rerun serial (one job). |
| A background compile task makes no progress for hours (**Cost: 7.5 h once**) | the container daemon wedges under rapid sequential or concurrent runs (*tool*: the Apple container runtime; unverified for others) | Batch a wave's compiles into ONE container invocation; one container workflow at a time; poll actively; restart the container service if wedged. |
| A port exporter fails with "address not covered by any segment" | it read the decomp's relinked ELF while a decomp gate was relinking it | No port exports during a matching lane's gate; retry after. |
| Two decomp builds corrupt each other's objects | no build lock | Parallel builds hold a build lock (a `mkdir` lock or `flock`). |
| A scripted replay differs between two runs at load 20-30 | the driver read host/socket timeouts as "game condition not reached" | Transport timeouts are their own exception class that no beat handler can catch; a retry is a recorded retry, not a silent one ([../emulator/determinism_and_replay.md](../emulator/determinism_and_replay.md)). |
| A wave "took 3.6 hours" | a permission prompt waited for an absent user | Pre-approve the command shapes before unattended runs. |

## 3. Exporters and generated assets

| Symptom | Cause | Rule |
|---|---|---|
| After a merge, an asset lost keys a later step adds | exporters form chains; the orchestrator re-ran one middle step for every profile | At merges re-export only what the lane listed, in its order; then run the freshness check (it flags a file last made by an earlier step of its chain). |
| A lane's change works only in its own copy | an exporter refuses to change an installed table, by design | At merge: export to a private build dir, check nothing is dropped and every changed entry keeps the old bytes as a prefix, copy over the installed asset, rerun the export to confirm. |
| Tests pass in the lane, fail on main | main's assets were made by the old exporter | Stamp every asset with its exporter's code hash; the sweep ends with a staleness warning ([../recomp/tests_and_sweeps.md](../recomp/tests_and_sweeps.md)). |
| A running smoke fails mid-way for no code reason | another lane re-exported through shared links | Freeze the running lane's links to real files first; re-export to a new path and `mv` (atomic rename). |
| An asset was never loaded at all and nobody noticed | no audit of installed assets against what the code reads | Run an asset freshness / usage audit at milestones. |
| An exporter writes into main from a worktree | assets were linked as one directory symlink | Link assets per file inside real directories so exporters refuse to write through a link ([tools/agents/worktree_link.py](../../tools/agents/worktree_link.py)). |
| Every lane proved its export steps from the disc alone; the first whole run on empty checkouts failed | each lane proved on a clone of the installed assets, where ordering bugs and files no step lists are invisible (three ordering bugs, 18 unlisted files) | Prove the release gate with one run of the whole composed recipe on empty checkouts of every repository ([../assets/disc_only_assets.md](../assets/disc_only_assets.md) section 1). |
| A later lane's run of an older wrapper fails after a merge that passed | a shared exporter helper's signature changed; five per-area wrappers that call or monkeypatch it by name broke silently | After changing a shared helper, grep every caller and monkeypatch by name and run them. |
| An exporter "needs the emulator" | usually it only verifies, or reads disc bytes the loader placed | Triage the capture accesses into four classes before planning work ([../assets/disc_only_assets.md](../assets/disc_only_assets.md) section 2). |

## 4. Emulator sessions and captures

| Symptom | Cause | Rule |
|---|---|---|
| A capture run dies; its scratch and the run lock vanish | a parallel agent "cleaning up its run" killed the emulator by process listing | Stop only sessions you started, identified by the session id / PID your own command printed; ownership files in the lock. |
| Inputs after a saved state land one frame later than in a straight run | the save was made at a "take boundary" (pad released, run to the next vsync) | Distinguish boundary saves from exact mid-segment saves (pad hold and stop tick carried); use the exact kind for searches. |
| Old recordings stop replaying after an emulator update | block shapes / save-state format changed between versions (*tool*) | Record the emulator version and the **timing model** in each recording's metadata; replay under the model that made it (the fork records it in run metadata and input-log headers since 0.8.0 and selects it on replay; a recording that does not say predates 0.8.0). Save states do not load across save-state versions: regenerate them before retiring the old build ([../emulator/determinism_and_replay.md](../emulator/determinism_and_replay.md)). |
| A replay differs in RAM/IOP timestamps but nothing shown | verify used a different renderer than the take (*tool*: hardware vs software GS renderer) | Verify with the renderer the take used; use the software renderer only for pixel captures (it is the pixel reference). |
| A replay's pad row differs with an identical input log | the host input layer wrote to the controller (keyboard binds) | Run scripted sessions with the pad unbound; a strict mode ends a live try on any pad mismatch. Re-run; do not rewrite the route. |
| A memory read returns garbage or fails | the IPC read needs a 32-bit aligned start and a length multiple of 4 (*tool*) | Read the word and slice it. Tools that were written but never run fail on this first. |
| The game cannot save in a chained session | the IOP cached the title state's card as unformatted and a state load never reports a card change (*tool*) | A save needs a card re-seat command in the fork, recorded in the input log and re-scheduled by every replay. |
| The fork's shader build fails in a fresh build dir | an IDE update uninstalled a toolchain component (*tool*, macOS) | Check the component before blaming the tree; reinstalling is a large download, ask the user. |
| Two emulators run at once although each tool "took the run lock" | the tools used different lock paths: the fork's client defaults to a per-user lock in the temp folder, the project's tools to the project's lock (*tool*) | One lock path per project, given to every tool that starts the fork (`PCSX2_AGENT_LOCK`, the launch argument, the MCP server's registration). Set it before the client is imported. |
| A capture is gone after "cleaning up dead sessions" | a cleaning command contradicted the tool's own rule: the fork's safety doc said recordings are never deleted, while its reaper and `stop --rm-scratch` removed the whole session folder the emulator had written the capture into (*tool*, fork before 0.7.0) | Fixed in the fork by design, not by care: what must survive is written **outside** the disposable tree from the start (the keep root), so no step that can fail stands between a recording and safety (moving keepers out at the end was rejected: a crashed session never runs the move). Name a durable keep root (`[emulator] keep_root`, exported as `PCSX2_AGENT_KEEP`), never `rm` under scratch or keep by hand, list with `sessions clean --dry-run` ([../emulator/session_safety.md](../emulator/session_safety.md)). General: when a rule says "never deleted", check every command that deletes; a library driver's own `rmtree` of a session folder was the same defect. |
| Every capture, and so every test that captures, is refused on a nearly full disk; a long capture on a disk just above the limit starts and is cut off | a fixed free-disk floor (20 GiB whatever the capture's size) checked the wrong thing (*tool*, fork before 0.7.0) | A small floor plus an up-front estimate with a margin, and a dry run that prints it: budget the disk by what the job will write, not by a constant. Fork 0.7.0: floor 2 GiB (`PCSX2_AGENT_MIN_FREE_GB`), a capture that names `max_frames` is refused before it writes if it will not fit, `capture_start {dry_run:true}` ([../emulator/session_safety.md](../emulator/session_safety.md)). |
| After a timeout, the next request returns an answer that belongs to the previous one | the connection stayed open after the client stopped waiting, and replies carry no request id, so the late reply was read as the next answer (*tool*, the fork's client before 0.7.0) | Close the connection after any timeout, failed read or interruption; never reuse one with a reply outstanding. The fork's client does this since 0.7.0 and says **busy** (alive, still working) or **gone** (exited) instead of a bare timeout; the library's guarded client always closed. Neither is ever the game's answer ([../emulator/session_safety.md](../emulator/session_safety.md)). |
| The emulator vanishes right after a client timed out on a large read | the client closed its connection while a reply sent in several pieces was on its way, and the write to the closed socket raised the broken-pipe signal in the emulator process (*tool*, fork engine before 0.7.0) | A debugging server's sockets must not raise that signal; a client that gives up must not be able to end the process it debugs. Fixed in 0.7.0; on an older engine, raise the timeout for big reads instead of retrying. |
| Ticks never fire, or per-tick reads are nonsense, with a profile loaded | the profile is another game's or another build's | Since fork 0.6.0 a profile's `serial` and optional `crc` are compared with the running disc and a mismatch is refused: fill both from the first launch reply (`game.serial`, `game.crc`). A profile that names neither, a BIOS boot and an older engine are "not checked", so still step a few ticks and check the loop counter advances by exactly 1 ([../emulator/debug_fork.md](../emulator/debug_fork.md)). |
| A tool that drove the emulator stops working after a tool update | the tool's names carried its first project (folder, variables, server name) and were renamed without aliases | Keep a consumer's emulator settings in one config block and one driver module, so a rename is one edit; re-run one live check after any client update. |
| A wait found by a checkpoint search fails in the take | the search restored unevenly (no restore before the first candidate) or the timeline changed after a fork-back | Restore before EVERY candidate; a found wait holds only for that timeline; confirm with a straight dry run. |
| A dry run "passes" after a failure | the tool retried the same inputs silently (default tries 3) | Brief lanes to use one try for dry runs. |
| Route code breaks in a later area | fixed owner addresses; the allocation pool differs | Find owners in the live pool at run time. |
| The emulator's settings differ after a capture | a job changed a setting and did not restore it | Scope setting changes to the capture job; hash the config before and after; restore byte for byte. |
| Background menu clicks do nothing | the app's menu items report disabled from the background (*tool*) | Use a temporary hotkey binding, restored after; never take over the screen ([legal_and_safety_rules.md](legal_and_safety_rules.md)). |
| Extra fields appear in a capture right after a state load | emulator artefact, not the game | Do not model it; start comparisons a few frames after a load. |
| A periodic one-tick sound phase difference that drifts | the emulator's own driver tick drifts against the field (*tool*) | Emulator timing is not the game: a comparison-only alignment switch, never a player option. |
| Two runs "agree" by hash and still differ; a replay is reported verified and stands at another emulated instant | equal root hashes mean equal contents of the hashed regions only: the cycle counters, GS memory, the event schedule and device internals are outside the hash (*tool*, fork before 0.10.0: `restore_frame` verified by hash alone, the divergence finder ignored the IOP cycle and a store that ended early) | Compare both cycle counts beside every hash, and whole end state when it matters ([../emulator/exactness.md](../emulator/exactness.md) section 2). |
| Two captures of "the same" run differ, or a replay fails on another machine, with no visible cause | the recordings did not say which machine made them: PCSX2's default speed settings, clamp and round modes, the game database's fixes and the BIOS all change the machine history, and nothing recorded them (*tool*, fork before 0.10.0; *measured*: three default-on speed settings and fast CDVD each change one game's history) | Capture under one configuration (the fork's reference configuration), store its fingerprint with every capture, compare configurations before comparing games. |
| Two save-state files of the same machine differ by a few bytes, or by more between two processes | a state holds values that are not machine state: a host-side packet counter that saving itself changes, a recompiler scratch word and, until fork 0.10.0, three host addresses that differ per process and after any load (*tool*; fork 0.11.0 saves all but the scratch word as zero) | Compare parsed entries of states saved by fork 0.11.0 or later, leaving the scratch word out; for older states use hashes plus cycle counts. Never a byte comparison of whole files. |
| A test "from a second client" proves nothing about a second client | the fork's Python `Instance.client()` returns one shared connection, which sends one request at a time: a second thread on it waits for the first thread's `run` (*tool*; the fork's own audit measured its first connection twice and reported a server limit that did not exist) | A second connection is `Instance.new_client()`; a test of "while it runs" checks that its requests were answered during the run (a count above zero). |
| A per-vsync table from a frame store and one from stepping disagree about interrupt status words; a store's hash never equals a stop's | a store's record is taken before the vsync's interrupt bits are raised, a stop is parked after (*tool*) | Compare stores with stores and stops with stops. |
| A compared run drifts by a few cycles and the only extra thing was a "log-only" memory watch | memory watches change timing while armed, even on bytes that are never written (*measured*, 0.10.0: 2 to 5 EE cycles at the first vsync); the fork's README had said they did not | No memory watch, v1 breakpoint or v1 IOP read inside a run you compare; inline probes and tables are free. |
| A state taken after pixel captures differs from the run without them, memory equal | a GS read under a hardware renderer downloads render targets into GS memory: it changes the GS's state (*measured*, 0.10.0) | Ground-truth captures use the software renderer. |
| An emulator update strands every state and take | a state loads only in the save-state version that wrote it, and every recording rooted at a state dies with it (*tool*) | Record boot-rooted from the first day (one chain from power-on with the fork's own recording) and regenerate it on every new build; before an update, record reference recordings on the old base ([../emulator/determinism_and_replay.md](../emulator/determinism_and_replay.md) sections 0 and 14). A state-rooted chain whose root is reproducible from power-on still carries over, take by take in fresh processes ([../emulator/emulator_base_move.md](../emulator/emulator_base_move.md)). |
| Two saves of one machine differ in `SPU2.bin` on an older base; a regenerated state "differs" only there | the older PCSX2 base serialized host addresses inside its SPU2 voice structures (different on every save; the newer base writes zero) (*tool*, v2.9.114 against v2.9.217) | Never hash a whole emulator-internal blob as "the machine": compare the registers and sound RAM, and count such fields as the one allowed difference ([../emulator/emulator_base_move.md](../emulator/emulator_base_move.md) section 1, step 8). |
| A regenerated state is one tick early and looks like an emulator-base difference | a state recorded as "N ticks one at a time" needed N+1 tick stops: the first stop aligns to the tick PC without executing (*tool*) | Count tick stops, not ticks; take the count from the recording's own stop numbers. |
| Regenerated states equal in rows, EE RAM and scratchpad are called identical, and some are not | the comparison skipped IOP memory (five route states differed there: a card probe answered per base, IOP-side time words) | Compare every memory image inside the two state files (EE, IOP, scratchpad, SPU2) before calling a pair identical. |
| Tools fail after a regenerated state replaced the old file | they pinned the source state by its file's digest, which changes with the save format (*convention*) | Keep a side file beside the replaced state (`regen.json`, "identical") and let digest checks accept it; replace in place under the old name rather than teaching every tool a second tree. |
| A lane waits half an hour for the run lock that is "free" between sessions | another tool re-took the polled lock back to back (*tool*: the lock does not queue) | Batch drivers pause between takes, longer than a waiter's poll interval ([../emulator/session_safety.md](../emulator/session_safety.md) section 1). |
| A recorder subclass fails with "NoneType is not callable" an hour into a lane | an attribute added to the shared session class (`config`) hid the subclass's method of the same name (*convention*; the library's driver had the same collision until 2026-12-06: now `emu_config`) | After changing a hub class, grep every subclass for the new names and smoke-run each subclass once. |
| A reference test of the other repository turns red after a hub change | the hub imported a package at top level that only one virtual environment has | Keep a module other tools import free of optional packages at import time; import them where first used. |
| A profile drafted by the fork's `profile discover` drives tools with the wrong counter or pad word | on a real game the first version's tick PC was right and its counters and pad word were not the project's; the follow-up finds all of them on that one game (*measured*, fork 0.11.0 and its discovery follow-up) | Run the fork's `profile verify` on the edited profile and after every emulator update, and check by hand what it cannot decide; arming the tick PC must reply `path_may_run_through: false` ([../emulator/debug_fork.md](../emulator/debug_fork.md) section 5.3). |

## 5. Replay and port comparison

| Symptom | Cause | Rule |
|---|---|---|
| A port drift that looks like wrong data (**Example**: a 0.8% step, the wrong clip) | a missing input: a scratchpad word the original reads was never stored in the port's copy | Tabulate every word the original reads there (hidden replay, per-tick table) before suspecting clips or exporters. |
| Two runs of the original differ by a few cycles although "probes have no observer effect" | the claim was measured only armed-versus-armed: inline probes were free, but a stop probe (the tick PC) split its block, so an armed run never equalled an unarmed one, even at a branch target (*tool*, fork before 0.8.0; the commercial game's tick block happened to round the same either way, a generated test program showed 4 cycles at the first vsync) | State an exactness claim with what was compared and in which unit (cycles, not hashes of a lucky game). Fork 0.8.0 keeps the block whole and keeps the old shape as a selectable timing model; compare runs only under the same model ([../emulator/determinism_and_replay.md](../emulator/determinism_and_replay.md)). |
| A "port divergence" at one row | the comparison aid's own frame labelling (a start-at step ran before a loader slot) | Suspect the harness too; fix it with a hook at the frame tail, not by shifting rows. |
| Every gameplay segment runs one tick early | the pad's frame shift differs per recording type and was read from the wrong column | Store the shift in each recording's verify record; play back by it. |
| The chain from the title regressed unnoticed (**Cost: a day**) | a port-side request fired on a *state test* that stays true forever; per-take chains start from cards and cannot see state carried from New Game | Hook port-side requests to the original's **action** (the worker call), never to a state test. Run the title chain after every batch of source merges. |
| Comparison chains pass, the game faults when drawn | comparison runs skip rendering | Run each chain once with drawing on after render/frame changes. |
| Rows drift by a tick around disc reads | the real drive's busy polls vary read by read | A comparison-only recorded drive replay (developer switch, off by default, never a launcher option). |
| Only each save card's first take differs | the card's load restarts music/effect timers the continuous take carried | A comparison-start artefact; label it, do not "fix" area code. |
| A start state that never occurred in play is used as evidence | constructed starts (edited saves) | Label them as constructed, cite every changed byte; prefer played routes. |
| A position difference right after a fail-stop is blamed on physics | the fail-stop itself | Read the fault before naming it; the first one "looked like" another subsystem. |
| The census says "ported" but the function is not | a constant-only binding, or the census counted shims, bare tokens and unbuilt files | A census counts only built, called translations; re-derive it by tool ([../recomp/census_and_completion.md](../recomp/census_and_completion.md)). |
| A speed optimization is blocked by tests | tests poke internal records directly to prove a guard | Note it; do not weaken the guard for speed. |
| The port's movie looks a little smaller than the original's (**Cost: months unnoticed**) | the whole picture was fitted to the display; the original shows a central crop stretched per field. The fidelity list said "picture: not compared" | Measure the lit box of the capture at several instants (a constant box rules out a time offset), then fit crop and scale ([../ps2/movie_playback.md](../ps2/movie_playback.md) 4.3). A "not compared" row is a queue entry. |
| A comparison tool reports unrelated sound (correlation about 0.2) in one stretch, levels healthy on both sides | the stretch (a movie, a stream) has its own constant lag outside the tool's one narrow search window (*tool*, our scripts) | Search the lag per stretch with a window that contains it; report the lag beside the correlation ([../emulator/video_compare.md](../emulator/video_compare.md) 3.7). |
| A recorded video resumed part-way starts with two wrong fields | the recorder fast-forwarded the port (no drawing) to the resume point, so the screen held no earlier frame; when the resume point is a segment's first tick, effects that read the previous frame differ from the continuous run | Resume one take earlier and keep only the later take; prove each swapped-in take picture by picture (per-frame hashes) against the run's own copy. |
| A take's last sound samples are missing ("the sound ends at sample ...") | the capture window stopped exactly on the take's last frame | Give the window a couple of frames more; the stop then overruns into the next take, whose folder is written without a "partial" mark, so delete that folder before resuming there. |
| A difference report still shows a difference that was fixed and re-recorded | a cached measurement outlived the re-record (*tool*, our scripts) | Re-measure whenever either archive is newer than the measurement; never key a cache on existence alone. |

## 6. Matching and integration (decomp)

Short forms; the mechanics are in [../decomp/metrics_and_gates.md](../decomp/metrics_and_gates.md)
and [../decomp/splat_and_symbols.md](../decomp/splat_and_symbols.md).

| Symptom | Cause | Rule |
|---|---|---|
| objdiff 100%, linked ELF differs | the compiled object carries its own `.rodata` (jump table, constants) that is not address-pinned; per-object diffing cannot see it | Gate promotions on the linked binary; a compiled object may supply `.text` only unless its data is pinned. |
| objdiff 100%, function is too large | objdiff scores the expected symbol's instructions and ignores trailing compiled ones (*tool*) | Size guard: reject compiled `.text` larger than the slot. Do not require exact section-size equality (the assembler pads the reference; four real matches were wrongly rejected). |
| A promoted function still links from assembly | it sits on a force-assembly list in the filler tool | Grep the force lists at every promotion; run the link-provenance audit. |
| A near-miss % changes when rebuilt | scores came from stale objects | Rebuild before ranking or quoting. |
| A registry % is lower than the build's | the integrator scored without the build's relocation normalization | One definition of "the expected object", used by every tool. |
| A sub-1% residual that looks like register colouring | a renamed callee: callers still declare the old name, leaving an unresolved relocation | After any rename pass, sweep the sources against the symbol list. |
| A permanent 99.9x% on one relocation | the splitter did not pair a hoisted high-half with its low-half; the expected object holds a bare constant | Fix it in the expected-side normalization, never in the C. |
| The status table drifted (**Example**: 1,881 of 2,957 rows wrong) | a hand-edited status column | Generate it from the build; never hand-edit. |
| The metric reads 95% when 71% is true | matched over *compiled* units; near-misses excluded by construction | Report counts with their denominators. |
| The "wrong path" build script printed nothing and the report went stale all session | a script at a similar path silently no-oped | Tools fail loudly on a wrong root; check a report's timestamp before quoting it. |
| Non-compiling C sat on disk, invisible | the integrator's revert path failed silently; near-misses are never compiled | Tools verify their own post-conditions. |
| A residual on float helper calls that no source shape fixes | compiler **version** wall: the original MW build keeps two argument registers busy across the helper, mwccps2 2.3.3 does not (*compiler*) | Record as a version wall with its evidence; do not grind. |
| The integrator ignores a per-file assembler directive | it handles the common compilers only | Re-check such units with the single-file build; brief integration lanes on it. |
| A park note says one wall, the residual is another | the note describes what an earlier fix solved, then the real residual | Read the residual the note ends on, not its keywords. |

## 7. Tests

| Symptom | Cause | Rule |
|---|---|---|
| Mutation sweeps never finish | "kill every mutant, loop until dry" samples an unbounded space (3 rounds, ~13M tokens in the last, no mistranslation found) | Bounded close-out: kill the named survivors, state exact claims, one verification pass, record the rest as known gaps. |
| Default test runs grew to minutes | exhaustive cases in the default run | ~10 s default; exhaustive behind a full-mode variable; long smokes at milestones only. |
| A legacy suite gives "no verdict" or fails for the wrong reason | fixtures predate the real startup path; many encoded fabricated behaviour | Delete tests that encode non-original behaviour; never adjust them to keep passing; compare verdicts before/after on the same assets. |
| A test fails after an unrelated refactor | stale test seams | Fix the seam, add it to the sweep; never retire a test to make a change pass. |
| Windows pop up during test runs | the app or the emulator ran visible | Headless whenever a test/capture variable is set; emulator hidden through the driver; say so in every brief. |
| New failures hide among known ones | no baseline | The sweep exits non-zero only on failures not in a baseline file where each known failure has a reason and an owner. |

## 8. Shell and macOS

| Symptom | Cause | Rule |
|---|---|---|
| A wait loop never ends | `pgrep -f "<cmd>"` matches the loop's own command line (*tool*) | Wait on a PID. Leave no background loops. |
| "Another emulator is still running" when none is | `pgrep -f` with the emulator's path also matched a shell whose command text named it (another lane waiting for the lock) (*tool*) | Ask by process name (`pgrep -x PCSX2`; `pcsx2_session.emulator_running()`). |
| In-place edit fails or creates a backup file | macOS `sed -i` needs an explicit empty suffix argument (*tool*) | Prefer an editor tool; otherwise pass the empty suffix. |
| A reusable script is gone next session | the session scratchpad can be wiped | Keep reusable scripts in the repo's `tools/`. |
| `import dis` (or another stdlib module) breaks in a scratch dir | a scratch file named like the module shadows it (*tool*) | Do not name scratch files after stdlib modules. |
| A cleanup command is blocked or rejected by the user | `rm` with a wildcard, a relative `-rf`, or an unguarded variable | Absolute literal paths; guarded variables; a checked remover for many files ([tools/agents/safe_remove.py](../../tools/agents/safe_remove.py)); new output dirs instead of clearing old ones. |
| `rm -rf ../<name>` nearly deleted a repo | a scratch symlink was named after the real repo and the cwd was another directory | Never name scratch links after real repo directories; no relative recursive deletes. |
| The x86_64 emulator's days are numbered | it runs under the OS's translation layer (*tool*: Rosetta is announced as limited after macOS 27; **unverified** beyond the source note) | Plan an arm64 build of the debugging emulator early. |
| Compiles fail with "service not running" | the container service is off between sessions | Start it at need; do not stop one another lane uses. |
| A `DYLD_INSERT_LIBRARIES` logger records nothing | System Integrity Protection strips `DYLD_*` from programs under `/usr/bin`, `/bin`, `/sbin`, `/System` (`timeout`, `env`, the system `python3`) and from everything they start (*tool*: macOS) | Launch the program or a non-system interpreter directly ([tools/testing/openlog](../../tools/testing/openlog/openlog.py) refuses the system ones). |
| A child process never sees a variable you set | the test harness filters its own environment prefix (`EM_*`) from the child | Name a tool's switches outside the project prefix. |

## 9. Agent behaviour

| Symptom | Cause | Rule |
|---|---|---|
| Lanes blow the context budget (345-440k against a 200k brief) | they do not check | Brief them to check context after each kept unit / ~10 probes and stop at ~180k. |
| A lane vanishes mid-task | API or usage limit | Resume the same lane; check its worktree status first. |
| A finished lane keeps re-sending its report | it left background work running | Stop it by task id once merged. |
| Scores in reports do not reproduce | agents report their best variant, or a permuter-mangled one | Re-measure everything server-side ([lane_briefs.md](lane_briefs.md)). |
| Chain steps refuse work as "not requested" | agents see only the latest user message; stale memory index lines reinforced it | Launch under a covering user message; keep the memory index current ([orchestration.md](orchestration.md), section 10). |
| ~20 emulator probes on a misread rule | the lane probed before reading the code | "Read the code first" in the brief; cap probes. |
| An edit meant for one helper breaks another take | near-identical controller code copied three times; a syntax check passed | Edit one function at a time; re-run a recorded take that uses it, not just a parse. |
| A new tool fails on first real use | written, never run | Report format asks "did you run it, on what". |
| An audit "fix" is a regression | a single agent's verdict; it stopped reading at a compare | Two audit rounds minimum; verify reversals yourself. |
| A detector finds nothing | it never matched its own motivating case (two bugs in one detector) | Validate against a known positive before generalising; never size a class by raw pattern count (20,019 raw hits; 11 real sites). |
| The handoff grew to 18-31k tokens | lanes appended their status | Each status paragraph is REPLACED; history goes to the progress log ([docs_system.md](docs_system.md)). |
| The safety layer flags a subagent ("interfering with workloads") | it killed or deleted something it did not own | Read its transcript for kill / rm / lock actions before using its output. |
| A subagent tries to take over the screen | it called full-screen control on its own | Background app control only; ask the user first. |
| Port code written by an agent that had read emulator source | firewall slip in a lane | The firewall line goes in every brief; a slip is reported to the user, who decides whether the commits stay. |
| The same wrong "wall" is re-recorded by later agents | a wrong prototype made a plausible register residual, which was written into the file header as the wall | Treat recorded walls as hypotheses; audit prototypes across matched files first ([../compilers/walls_and_overturned_walls.md](../compilers/walls_and_overturned_walls.md)). |
| A feature "works" but was invented | earlier agents filled gaps with plausible behaviour and labelled it decoded | A label is not evidence; audit claims, not placeholders ([../recomp/fidelity_method.md](../recomp/fidelity_method.md)). |
| Working code is deleted and a subsystem is declared closed "for lack of a permitted source" | an agent inferred a source rule from a project goal (no console SDK manuals) and wrote it into memory and every brief as if it were the user's; nobody asked | A rule that removes work or blocks a subsystem is confirmed with the user first and recorded as theirs, with the date, their words and the cost. The user withdrew this one six weeks later ([legal_and_safety_rules.md](legal_and_safety_rules.md) §4, [../lessons/time_sinks.md](../lessons/time_sinks.md) §11). |

## 10. AI-driven play of the original (general rules from game-specific failures)

Detail: [../emulator/ai_guided_play.md](../emulator/ai_guided_play.md).

| Symptom | Cause | Rule |
|---|---|---|
| A scripted "use" misses after the object moved | the target was a remembered spot | Read the object's live point just before the press. |
| A dialogue press lands on nothing, twice | the press was gated on a proxy state | Gate inputs on the code's own handshake flag. |
| Every route through a hard area dies | a consumable budget was spent before it | Plan resources ahead of hard areas; fork back to an earlier kept take. |
| Damage with no visible cause | the threat monitor reads only listed behaviours | Trace every pool record when the monitor is blind. |
| A stance loop drops the held button | "armed stance" is not "in control" | Check the exact state the loop waits for. |
| A search's answer is taken as final | the search pre-steps or resends input after a restore | Search results are leads; confirm with a straight dry run. |
| Captions show events that were not play | a reset rewrote the inventory | Review generated timelines at state resets. |

## 11. Added by the 2026-12 sync (symptom -> cause)

| Symptom | Cause | Where |
|---|---|---|
| A shell wait loop `pgrep -f "<pattern>"` never ends / a batch never starts | the pattern matches the waiting shell's own command line | wait on a PID, or chain batches in one script |
| Recipe step wrote into the MAIN checkout from a worktree | output path hard-coded to a sibling checkout | make output roots a parameter (assets pipeline) |
| Restoring work by reverse-applying a removal commit brought unrelated hunks | `--3way` reverts the whole commit | restrict to a path list and review |
| Two lanes ported the same helper | no grep for an existing native function first | grep before porting a shared helper |
| Facts table inherited a leak from an exporter wrapper keyed only by slot | generated from the leaking run | check the generator before trusting generated facts |
| "Likely the GS model" regression was another lane's | filed under the last lane to touch the subsystem | bisect first-parent with a count-extracting script |
| A pass/fail oracle failure list has stood for months | an expected-failure wrapper pinned the whole signature | re-run two by two (old/new owner x harness) |
| Reproducing Python float results in C differs | Python 3.12+ `sum()` of floats is compensated; `x ** 0.5` calls libm pow (not sqrt) and clang folds pow(x,0.5) to sqrt | call pow through a volatile pointer; whole-bank self-checks, not the recipe's cases |
| `format(0,'#x')` vs C `%#x` | Python gives `0x0`, C gives `0` | compare formats in the self-check |
| Python `sorted(Path.rglob())` order differs from a C string sort | it orders part by part (`level/x` before `level.json`) | sort the same way on both sides |
| A native step's output differs only on a repeated key | Python dict semantics (first position, last value) leak into receipts | reproduce in the native writer |
| Native port of a weld key mismatches | `%.Nf` vs Python `round()`; "-0.000"; NaN | fold -0.000, never let NaN match, list cases on the Python side |
| A fread-per-2-bytes loader took 1.35 s | per-sample I/O + O(n^2) duplicate check | map the file, hash-check duplicates, measure each step |
| One-copy-per-data-folder lock must survive a self-restart | a flock fd opened without care across `execv` | open it with `O_CLOEXEC`: released across execv and retaken cleanly by the new image |
| WASD breaks on AZERTY/QWERTZ/Dvorak | keys mapped by character | map by physical keyCode |
| Stuck movement after alt-tab | key-ups went to another window; GCController stops in background | release all held keys and read the pad neutral on focus loss |
| macOS snapshot of an offscreen NSView has invisible text | no NSAppearance forced | force the appearance before drawing |
| Windows build fails on a big generated table | MSVC 64 KB string-literal limit | embed tables as one C string literal per line |
| A comparison's "port bug" disappears with a different start | start-artifact (a save does not carry hazard phase counters) | compare the original from the same start |
| Two headers via `__has_include` collided on enum names | stub compiled late | compile a stub against the real header early |

## Sources

- decomp `.claude/skills/orchestrator/SKILL.md` (section 8, all items; sections 4-6)
- decomp `docs/PIPELINE_PERF.md` (sections 6, 8), `docs/HANDOFF.md`
- decomp `docs/LIBRARY_INBOX.md` (three lines of 2026-12-05: movie framing, per-stretch sound lag, a resumed recording's cold screen; the 2026-12-06 migration lines: SPU2 host addresses, tick stops, IOP memory, adoption, the polled lock, a hub attribute hiding a method, optional imports), decomp `docs/FULL_RUN_PLAN.md` 8.9, decomp `docs/PCSX2_FORK.md` ("The move to pcsx2-agent"), decomp commits d46eff3a, f7c86bb3, bfc66380
- decomp `docs/PS2_DECOMP_PLAYBOOK.md` (sections 1-3, 7), `docs/fanout/MATCHING_REFERENCE.md` (sections 5, 11, 13)
- port `CLAUDE.md`
- fork `agent/docs/CHANGELOG.md` (0.6.0 to 0.11.0), fork `agent/docs/PROFILES.md` (discover on a game), fork `agent/docs/SAFETY.md` (section 6), fork `agent/docs/API.md` ("No reply: busy or gone", the disk budget), fork `agent/docs/DETERMINISM.md` (whole probe blocks, recordings across emulator versions), fork `agent/docs/EXACTNESS.md` (the defects table)
- project memory: shared-index-commit-race, rm-absolute-paths-only, stop-only-own-emulator,
  include-asm-first-line, cleanbuild-byteid-broken, hundred-percent-wrong-binary,
  stale-renamed-symbols, hoisted-hi-symbolization, functions-csv-unreliable,
  verify-all-match-stage-stale, nearmiss-readable-c, mutation-sweeps-bounded,
  legacy-suite-needs-skip-startup, tests-headless-short-first-level, label-is-not-evidence,
  port-claims-unreliable, walls-are-usually-our-bugs, permuter-campaign-ready,
  mwcc233-idiom13-unlock, producer-vein-mined-out, human-play-recording,
  pcsx2-fork-debug-tool, pcsx2-software-renderer-for-captures, no-fullscreen-takeover,
  subagents-follow-latest-user-message, finish-to-drawbridge, first-boss-goal
- port `docs/DISC_ONLY.md` ("disc-areas-b", "The one command"), port commits 9ce9932b,
  5bdee282; decomp `docs/LIBRARY_INBOX.md` (2026-12-07 disc-only lines)
- Decomp inbox 2026-12-07..10 lines `native-assets*`, `macos-app`, `macos-complete-*`, `fin-sweep2`, `gs-model7`.
