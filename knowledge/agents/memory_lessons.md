# Memory lessons: the standing decisions and durable lessons, catalogued

Use this when you start a new project (ask the user the questions in section 6 on day
one), when you set up the project's memory, or when you wonder "did the last project's
user already decide this kind of thing?". It distills every file of the Extermination
project memory (72 entries plus the index) into the lesson that survives the game.

Each row: the memory's name (so the source can be found), the durable lesson, and
where the library develops it. "Project-specific" means the entry recorded state or a
game fact with no general rule beyond what its row says. Lessons are **project
convention** or **user preference** unless a compiler/tool is named.

## 1. How to keep a project memory (lessons about memory itself)

- One short file per decision or lesson, with **why** and **how to apply**; an index
  with one line each. The index is loaded on every turn, so keep lines short and true.
- **Agents read index lines as the user's intent.** A stale line ("merge only when
  asked") made chain steps refuse work. When a decision is superseded, rewrite the line
  to say so and point at the successor.
- Overturned technical verdicts stay in the file, marked OVERTURNED at the top with the
  counterexample, so the reasoning trail and the correction are both visible. Four
  entries here carry such a banner.
- Quote the user's words with the date for every standing decision; lanes weigh quoted
  user words above paraphrase.
- Standing decisions are mirrored in the project instructions and the orchestrator
  skill, because memory is per user account and may not be loaded by another agent.
- Progress state ("goal reached at commit X") belongs in HANDOFF, not memory; several
  entries here became stale ledgers. Keep memory for decisions and lessons.
- A dangling cross-reference existed (an entry cited a memory file that was never
  written). Check links when consolidating.

## 2. User-collaboration preferences (ask these up front next time)

| Memory | Durable lesson | See |
|---|---|---|
| orchestrator-authority | The user may grant the orchestrator full control of housekeeping and sequencing ("you drive everything, you don't need to ask me"). Hard rules stay absolute; pushes, outward actions and policy still go to the user. Get this statement explicitly. | [orchestration.md](orchestration.md) §8 |
| orchestrator-optimize-pipeline | Standing duty: keep finding bottlenecks and improving or forking tools without being asked; record orchestration know-how as a skill so any agent can take over. | [orchestration.md](orchestration.md) §11 |
| efficiency-and-model-tiers | Optimize for work per CPU/RAM and per plan limit; trial cheaper tiers on a fixed set before switching a lane class; name the model tier explicitly for every subagent. | [model_tiers_and_costs.md](model_tiers_and_costs.md) |
| performance-energy-principle | "Works on my machine" is not the bar: faithful performance is always taken, measured in energy/CPU, RAM, load time, disk, latency, low-end machines. Exactness is never traded. A specific optimization the user declined once (platform SIMD) needs asking again later, not assuming. The most important performance decisions go to the strongest model; policy calls to the user. | [model_tiers_and_costs.md](model_tiers_and_costs.md) §6, [../recomp/gs_on_gpu.md](../recomp/gs_on_gpu.md) |
| first-level-fidelity-priority | The user set a narrow fidelity goal first (one level, exactly original) and distrusted all earlier port code ("don't assume anything is correct unless you verify it yourself"; "do not invent any code"). Scope the first goal small and provable. | [../recomp/fidelity_method.md](../recomp/fidelity_method.md) |
| matching-is-the-priority (superseded) | Earlier the user wanted only byte-matched C because port agents struggled without ground-truth C. Lesson: matched C is what makes the port possible; do not pitch the port as an *alternative* to matching. Priorities change: record the supersession. | [../lessons/next_project_plan.md](../lessons/next_project_plan.md) |
| nearmiss-readable-c | The user chose to commit body-correct readable near-miss C (marked, not linked) as ground truth for the port. Each such file documents its real re-measured %, compiler and exact divergence. | [../decomp/nearmiss_mechanism.md](../decomp/nearmiss_mechanism.md) |
| vu0-inline-asm-approved | The user approved a narrow exception: inline statements for vector-unit macro instructions that have no C spelling, one instruction per statement; not for interrupt control, sync, SIMD string code or raw words. Exceptions to "honest C only" are the user's, itemised. | [../compilers/matching_triage.md](../compilers/matching_triage.md) |
| asm-bodies-decision | Offered clean-up options for committed assembler function bodies (generate locally at build time; history purge); the user chose "leave as is for now". Do not push, rewrite history or move them unless asked. On a new project, avoid the problem: never commit assembler bodies in the first place. | [legal_and_safety_rules.md](legal_and_safety_rules.md) §2 |
| port-two-profiles | The port ships Original (default, exact, the only thing fidelity measures) and Enhanced (switches over the same logic, each with an Original value). Never "improve" the Original path. Presentation choices (how fields are shown) are the user's, decided after seeing options. | [../recomp/architecture.md](../recomp/architecture.md) |
| faithful-experience-not-hardware | The original **code** is the oracle; hardware timing (disc seeks, slowdown, CRT) is not reproduced by default and becomes optional switches. Keep a public, evidence-backed fidelity list and an options registry current in the same commit; never overclaim; state what claims are relative to. Future goals shape architecture now (keep game logic separable from platform code). | [../recomp/fidelity_method.md](../recomp/fidelity_method.md) |
| tests-headless-short-first-level | No windows from automated runs, ever; tests only for the current scope; ~10 s default runs; written test-retirement rules; cleanup of screenshots and scratch at checkpoints. | [../recomp/tests_and_sweeps.md](../recomp/tests_and_sweeps.md) |
| no-long-tests-by-default | Long smokes and full sweeps only after major milestones; per change: build, the module's quick test, one control test. The decomp gate stays mandatory. | [orchestration.md](orchestration.md) §6 |
| docs-hygiene | Keep the curiosities registry current and clean; delete obsolete docs (git rm + fix references); archive untracked ones; do not touch docs a running chain edits. | [docs_system.md](docs_system.md) §5 |
| keep-all-recordings | Never delete any gameplay recording, agent-made or the user's; they will be watched again in the port. Cleanup lists the recording folders as untouchable. | [legal_and_safety_rules.md](legal_and_safety_rules.md) §7 |
| continuous-runs | Reference runs are ONE continuous play from New Game, not beats restarted from saves: watchable, no constructed state, proves the port end to end, and per-beat cards hide drift. Start cards stay as test fixtures only. | [../emulator/ai_guided_play.md](../emulator/ai_guided_play.md) |
| human-play-recording | The user's own takes on the original are the routes and the QA. Recordings carry every input the port needs (pad, rand order, world clock, card). Read a fault before naming it. | [../emulator/human_takes.md](../emulator/human_takes.md) |
| guided-run-rules | Rules for the agent's own full run: 100% agent gameplay (nothing from the user's takes), completion goals, where it ends, story scenes play out, headless allowed, survive smartly (fork back to an earlier kept take), failed tries deleted once the stretch's kept take is verified. Ask for these rules before recording. | [../emulator/ai_guided_play.md](../emulator/ai_guided_play.md) |
| comparison-video-format | One lossless master with the original's sound; no extra subtitle line; no compressed copies (the user encodes). Ask the output format once and default to it. | [../emulator/video_compare.md](../emulator/video_compare.md) |
| youtube-commentary-video | A public video was planned from the kept run: per-beat objective lines, an events timeline and chapters are logged at record time so no re-recording is needed; captions are honest that play is scripted controllers, not per-frame model reasoning; UI assets are read locally, never committed; later the user wanted it recorded from the port. Log timelines from the first take. | [../emulator/video_compare.md](../emulator/video_compare.md) |
| pcsx2-software-renderer-for-captures | Emulator setting changes are allowed **only during capture jobs** and restored after (config hashed before and after). Pixels come from the software renderer. | [../emulator/capture_recipes.md](../emulator/capture_recipes.md) |
| pcsx2-audio-recording-for-comparisons | Same scoping for audio capture; a visible session and a dedicated memory-card file were separately approved; "finished" for an area meant one platform only. Ask the platform scope of "done". | [../emulator/capture_recipes.md](../emulator/capture_recipes.md) |
| area-start-switch | The user wanted an instant developer start in any area and chose "through the original's own load-game path" over a fast-forward replay or a whole-port snapshot; building it also delivered real save/load. Prefer developer conveniences that reuse original code paths. | [../recomp/architecture.md](../recomp/architecture.md) |
| port-watch-from-take | "Watch the run from take N" meant **in the port**, not the emulator; the first tool built was the wrong one. Confirm which program a viewing request refers to. | - |
| streak-decision-open | A parked decision: the port's handling of one degenerate vector-unit case is the orchestrator's choice, not original. Record such choices in the decisions registry and raise them again at a pause. | [docs_system.md](docs_system.md) §2 |
| pause-2026-11-04, pause-2026-11-19 | Pause on request: finish running lanes at a clean boundary, launch nothing until "resume"; record the pause and the next candidates. | [orchestration.md](orchestration.md) §9 |
| finish-line-goal | Near the end the user defined "finish line" (everything but other platforms and the launcher), then their own thorough run as final QA, then performance; plus a from-source disc rebuild as a show of correctness. Write the remaining-work list as a doc and fan lanes out from it. | [../recomp/census_and_completion.md](../recomp/census_and_completion.md) |
| overnight-area-porting | Scope changed three times in four days (all areas → only areas in progress → all areas). Record each scope statement with its date; the latest governs; do not launch outside it. | - |
| finish-to-drawbridge, first-boss-goal | Intermediate goals stated in the user's game terms ("until the drawbridge lowers", "the first boss") must be mapped to code-level beats and the mapping confirmed when ambiguous. The entries also record several one-line user answers (keep commits after a firewall slip; any exact speedup is welcome; cleanup deferred; cutscenes must be skippable). | - |
| level2-side-track, side-lanes | The user asked for look-ahead work on later levels "without interfering", later paused it, later re-enabled it. Side work writes only new files; "I have compute to spare, add things on the side" is an invitation to queue independent lanes. | [orchestration.md](orchestration.md) §3 |
| codex-aim-fire-branch | Work handed over from another agent system "didn't finish it correctly, just finish it off": audit, merge, finish to the project's evidence bar; never modify that worktree unless asked. | [orchestration.md](orchestration.md) §12 |
| public-walkthrough | The user allowed public guides as **leads** for route order (names → areas); verify on the code and the original; cite and paraphrase, never copy. | [legal_and_safety_rules.md](legal_and_safety_rules.md) §5 |

## 3. Verification lessons

| Memory | Durable lesson | See |
|---|---|---|
| label-is-not-evidence | The highest-yield habit: read the **definition**, not the description. It recovered 33 "impossible" functions and 207 wrong port claims. Corollaries: validate a detector on a known positive; never size a class by raw pattern count; run audits twice; a wrong fix is worse than an honest unknown. | [../recomp/fidelity_method.md](../recomp/fidelity_method.md) |
| port-claims-unreliable | Audit the port's DECODED/VERIFIED comments, not its placeholders: 110 corrections in two rounds, including real gameplay bugs. Case-insensitive extraction; a single agent's CORRECTED can be a regression. | [tools/agents/](../../tools/agents/README.md) |
| walls-are-usually-our-bugs | Distrust recorded walls: seven input defects each looked like a compiler wall; three "proven impossible" verdicts were false; four times the counterexample was already in the matched corpus. Wrong prototypes manufacture fictitious walls. Measure the control through the same harness. | [../compilers/walls_and_overturned_walls.md](../compilers/walls_and_overturned_walls.md) |
| hundred-percent-wrong-binary | A 100% object can link to the wrong binary (un-pinned local data). Gate on the linked ELF; guards belong in the filler, not in a hand-kept offender list. | [../decomp/metrics_and_gates.md](../decomp/metrics_and_gates.md) |
| cleanbuild-byteid-broken | "Byte-identical" passed only on stale objects; a clean build exposed empty committed sources and an oversized function. Periodic clean build; mandatory size guard. | [../decomp/metrics_and_gates.md](../decomp/metrics_and_gates.md) |
| verify-all-match-stage-stale | The gate's match stage measures whatever objects exist; rebuild before quoting counts; compare per-unit results, not the headline %. | [../decomp/metrics_and_gates.md](../decomp/metrics_and_gates.md) |
| functions-csv-unreliable | A hand-edited status column drifted twice (1,881 of 2,957 rows wrong); it is now derived by a tool. Generate registries. | [docs_system.md](docs_system.md) §7 |
| stale-renamed-symbols | Renames leave callers on old names: latent until compiled, and they fake sub-1% residuals. Sweep after every rename pass. | [../decomp/splat_and_symbols.md](../decomp/splat_and_symbols.md) |
| hoisted-hi-symbolization | A splitter artefact produced a permanent 99.9x% that no source change fixes; fix the expected side, never the C. | [../decomp/splat_and_symbols.md](../decomp/splat_and_symbols.md) |
| include-asm-first-line | Stub markers are load-bearing syntax on line 1; gate every source change, comment-only included. | [pitfalls.md](pitfalls.md) §1 |
| mutation-sweeps-bounded | Open-ended "sweep until dry" loops do not converge; bound them and state exact claims. | [orchestration.md](orchestration.md) §13 |
| first-level-census | "The level is done" needs a measurable definition: a census of every original function the route executes, classified live / verified-unbound / unverified / stand-in / missing, re-run after each binding step. | [../recomp/census_and_completion.md](../recomp/census_and_completion.md) |
| whole-world-ee-harness | An interpreter that runs the ORIGINAL code over captured RAM gives ground truth without the emulator, and a closed-loop check; oracles record every byte the original writes and fail if one is outside the compared set. | [../recomp/original_instruction_oracle.md](../recomp/original_instruction_oracle.md) |
| a5b-roundtrip-proven | Prove the whole loop (decompile → 100% → byte-identical ELF) on one function before the grind. | [../decomp/playbook.md](../decomp/playbook.md) |
| legacy-suite-needs-skip-startup | A legacy fixture suite is a regression tripwire, not a fidelity certificate; compare verdicts before/after. (Historical: the fixtures were retired.) | [pitfalls.md](pitfalls.md) §7 |
| frame-timing-before-video | Before publishing a side-by-side video, trace and fix every timing difference from the code's own field rules; tolerance floors are reset only with the user's explicit approval, as exact counts. Mostly project-specific detail. | [../emulator/video_compare.md](../emulator/video_compare.md) |

## 4. Process lessons (matching campaign and pipeline)

| Memory | Durable lesson | See |
|---|---|---|
| branch-likely-unlock | A "wall" covering ~515 stubs was false: 73 matched functions already contained the pattern. Grep the matched corpus before recording a wall; put the overturned belief and exemplars in the prompt (58% on the first re-attack). Compiler: mwccps2 2.3.x. | [../compilers/walls_and_overturned_walls.md](../compilers/walls_and_overturned_walls.md) |
| eegcc-branch-likely-wall | The same over-generalization, twice: one failed shape was recorded as "uncrackable" for ee-gcc 2.9; a matched counterexample existed. Also: misdiagnoses spread (an "ABI mismatch" that was only register naming in the diff tool). | same |
| eegcc-sdk-compiler | Expect a second compiler for the SDK region; identify it from code shape; a point release matters (frame stride). SDK code is reported separately from game code. | [../compilers/identify_compiler.md](../compilers/identify_compiler.md) |
| matching-frontier-wall-bound | "Genuinely unmatchable" was partly falsified by systematic per-class experiments; a frontier is a moving target. The exact-version identification still matters. | [../compilers/walls_and_overturned_walls.md](../compilers/walls_and_overturned_walls.md) |
| mwcc-scheduler-model | A written model of the compiler's delay-slot and scheduling behaviour turned walls into idioms. Reference-type memory; compiler-specific. | [../compilers/mwccps2_idioms.md](../compilers/mwccps2_idioms.md) |
| mwcc233-idiom13-unlock | A neighbouring compiler point release, selected **per file**, matched a whole residual family the default build could not; a global switch regressed 41 functions. Also: the container daemon wedge (7.5 h); "no third compiler helps" after sweeping five builds. | [../compilers/mwccps2_versions.md](../compilers/mwccps2_versions.md) |
| m2c-permuter-pipeline | The decompiler → cleanup → compile → idiom fan-out pipeline scales reaching near-misses (~9% to 100%); a "proven unmatchable" class (jump-table dispatchers) was our pipeline's defect and later a linker limitation, overturned twice. | [../decomp/matching_waves.md](../decomp/matching_waves.md) |
| permuter-campaign-ready | Route by residual class: body-identical near-misses go to the permuter, not back to the producer; do not classify by a park note's keywords. The permuter's score is anti-correlated with objdiff on delay-slot residuals. | [../compilers/permuter.md](../compilers/permuter.md) |
| producer-vein-mined-out | Historical yield overestimates fresh yield; converting opaque assembler bodies to readable C was a safer vein; filter candidate classes first (vector-unit code, falsely split functions). | [../decomp/matching_waves.md](../decomp/matching_waves.md) |
| readable-c-frontier-exhausted | "Every lever exhausted" was declared and later superseded twice. A wall-aware ranking score predicted matchability; a reusable recipe merges functions the splitter cut in two. | [../decomp/splat_and_symbols.md](../decomp/splat_and_symbols.md) |
| matching-wave-end-2026-10-28 | End a wave with a class-by-class list of what is left and the open user decisions, so the next session does not re-sweep exhausted pools. | [../decomp/matching_waves.md](../decomp/matching_waves.md) |
| shared-index-commit-race | Two committers in one checkout race on the index; pathspec commits take the working-tree file. | [parallel_git.md](parallel_git.md) |
| subagents-follow-latest-user-message | Workflow agents check work against the latest user message. | [orchestration.md](orchestration.md) §10 |
| pcsx2-fork-debug-tool | Build the debugging emulator fork early as a separate GPL tool with a firewall; standing permission to extend it; states do not load across versions, so migrate every tool and regenerate states before retiring the old build; retire by moving to the Trash after the user confirms. | [../emulator/debug_fork.md](../emulator/debug_fork.md) |
| pcsx2-original-capture | Historical how-to for the retired emulator build. Lesson: document the capture entry point in one place and mark it historical when retired. | [../emulator/capture_recipes.md](../emulator/capture_recipes.md) |

## 5. Safety lessons

| Memory | Durable lesson | See |
|---|---|---|
| rm-absolute-paths-only | Deletion rules after a near-miss and two rejected/flagged commands: absolute literal paths, no wildcards, guarded variables, a checked remover for many files, new output folders instead of clearing; clean up as you go. | [legal_and_safety_rules.md](legal_and_safety_rules.md) §7 |
| stop-only-own-emulator | An agent killed another agent's emulator, deleted its scratch and removed the shared lock. Stop only what you started, by your own session id / PID. | [legal_and_safety_rules.md](legal_and_safety_rules.md) §6 |
| no-fullscreen-takeover | The user stopped a screen takeover at its first action. Background app control only; ask first; subagents never request full control. | [legal_and_safety_rules.md](legal_and_safety_rules.md) §8 |
| sony-manuals-allowed (replaced no-leaked-docs) | **The earlier note was withdrawn by the owner on 2026-12-05.** The note banned console SDK manuals as sources; it was an agent's inference from a project goal, not the owner's instruction, and it removed working code. Manuals are a permitted source (cite manual and section). Lesson: a memory note that states a rule must say whose rule it is. | [legal_and_safety_rules.md](legal_and_safety_rules.md) §4 |
| no-ps2recomp | A GPL-3.0 static recompiler was evaluated read-only and rejected: license entanglement with a permissively licensed release, plus technical gaps against the fidelity bar. Never link, vendor, copy, build or run it; do not read its runtime sources while writing port hardware code. A dependency decision is the user's, made once, recorded. | [legal_and_safety_rules.md](legal_and_safety_rules.md) §3 |
| prototype-findings-local-only | Material that is not from the user's own dumped disc (a downloaded prototype build) stays in one ignored local folder: never in docs, commits or registries; cite only retail evidence. | [legal_and_safety_rules.md](legal_and_safety_rules.md) §1 |

## 6. The questions to ask a new project's user on day one

Each was decided mid-project on Extermination, after work had been done the other way.
Record each answer, dated and quoted, in the project instructions, the skill and memory.

**Scope and goals**
1. What is the first provable goal (one level exactly original?) and the long goal?
2. Is the port in scope now, or matching first? What does the port need from the decomp?
3. Which platform counts as "done" for the first goal?
4. Is a from-source rebuild of the whole disc image a target?
5. Are look-ahead lanes on later levels wanted while the first goal runs?

**Fidelity policy**
6. Is "the original code is the oracle; hardware timing is not reproduced by default"
   the rule? Which hardware timings become optional switches?
7. Two profiles (Original default and measured; Enhanced as switches)? How should the
   Original profile present interlaced fields (show the options)?
8. May readable near-miss C be committed (marked, not linked)?
9. Which exceptions to "honest C only" are acceptable for byte matching (inline
   vector-unit statements, padding, hand-written SDK shapes)?
10. What is the evidence bar for "original" (oracle or capture), and what are accuracy
    claims relative to (emulator vs real hardware)?
11. Who approves tolerance floors in pixel/audio comparisons?

**Legal and dependencies**
12. Confirm the hard rules (nothing disc-derived committed, no disassembly in docs or
    comments, isolation from the user's other repositories). Is the repo public?
13. Are assembler function bodies ever committed? (Recommend: never; generate locally.)
14. Dependency policy for the port (zero third-party? which licenses are acceptable?)
    and the intended release license.
15. May public walkthroughs be used as leads? May non-retail builds be examined at all,
    and where do such findings stay?
16. The emulator: fork it as a separate debugging tool? May the orchestrator extend it
    and pull upstream? May old builds be retired, and by whom?

**Operations**
17. What may the orchestrator decide alone (lanes, merges, cleanup)? Who pushes?
18. How many heavy jobs may run; when is the machine needed for other work; how to
    signal pause/resume?
19. Test policy: windows never? default run length? long smokes only at milestones?
20. Deletion policy: which folders are never deleted (recordings, references, user
    files)? When is disk cleanup wanted?
21. May emulator settings be changed during capture jobs (renderer, audio, memory
    cards)? May a visible session or background app control be used? Never the screen.
22. Which uncommitted or untracked user files exist that agents must leave alone?
23. Model tiers and usage limits: which lanes may use the strongest tier?

**Recordings and media**
24. Will the user record their own play as the reference? Keep every recording?
25. Rules for an agent-played run (independence from the user's takes, completion
    goals, story scenes, visible or headless, where it ends, what is kept).
26. Continuous runs from New Game, or per-beat?
27. Video format for comparisons and any public video (lossless master, sound, on-screen
    text, look), and whether videos come from the emulator or the port.

**Later**
28. Performance goals (energy, low-end machines) and any optimization the user does not
    want (ask before platform SIMD and similar).
29. Enhancement wish list and cut-content policy (disc-sourced only, decoded only).
30. Future targets that constrain architecture now (a console compile target, a
    launcher, other platforms).

## Sources

All 72 entry files and the index of the Extermination project memory (names as listed in
the tables above), cross-checked against decomp `CLAUDE.md`, port `CLAUDE.md` and
decomp `.claude/skills/orchestrator/SKILL.md` (section 7).
