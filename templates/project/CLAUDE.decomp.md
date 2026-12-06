<!--
TEMPLATE: project instructions for the MATCHING DECOMP repository of a new PS2 game.
Derived from the Extermination decomp's CLAUDE.md (the sections that proved their worth).

How to use
1. Copy to <decomp repo>/CLAUDE.md. Replace every <PLACEHOLDER>. Delete these comments.
2. Before filling it in, get the user's answers to the day-one questions in
   knowledge/agents/memory_lessons.md (section 6). Lines marked DECIDE below depend on them.
3. The file is written in the USER's voice ("I own a legal copy..."), because agents weigh
   the user's words above anything else. Keep it that way; quote and date later decisions.
4. It is loaded on every turn: keep it lean. State lives in docs/, not here.
-->

# CLAUDE.md — <GAME> (PS2) Matching Decompilation

Persistent project instructions. Load these every session.

## What this project is

A matching decompilation of the PlayStation 2 game **<GAME>** (<PUBLISHER>, <YEAR>),
with the long-term goal of <LONG GOAL: e.g. a clean, moddable, native port for macOS,
Windows and Linux>. This is a PS2 / Emotion Engine (EE, MIPS R5900) matching-decomp
effort. Study the structure and conventions of existing PS2 decomp projects and of the
PS2 recomp library (`<PATH TO LIBRARY>`, start at its `INDEX.md`) rather than inventing
our own.

The realistic scope is a multi-month, possibly multi-person effort. Do not pretend
otherwise, and help me prioritize accordingly (see "Scope & priorities").

## Project state & documentation

The repository's `docs/` folder is the living record of project state and findings.
**Read it at the start of every session, and keep it up to date.**

- `docs/HANDOFF.md` — the short, current entry point (goal, toolkit, state, next steps).
  Replace its state paragraphs; never append. Update it at the end of every session.
- `docs/INDEX.md` — which doc answers what, with sizes. Open only what you need.
- `docs/PROGRESS.md` — dated history and roadmap, newest first.
- `docs/FINDINGS.md` — technical reference for reverse-engineered formats and engine
  behavior (large; grep it).
- `docs/CURIOSITIES.md` — cut, hidden and unused content and engine quirks. When work
  finds or decodes one, or proves an entry wrong, update it in the same session, with
  its evidence and decode status; keep it clean (no stale labels, duplicates or
  unsupported claims).
- `docs/NEARMISS.md`, `docs/FUNCTIONS.csv` — registries written by tools; never hand-edit
  the generated columns.
- Delete docs that are obsolete or superseded (fix every reference to them); git history
  keeps them. Don't let outdated docs linger.
- The native port (`../<PORT REPO>`) keeps its roadmap in its own docs (see its CLAUDE.md).

Whenever you reach a milestone, learn or revise a finding, or change the roadmap, update
these files **in the same session** so the next person or agent can pick up cleanly.
Treat keeping `docs/` current as part of finishing any task.

## The PS2 recomp library

`<PATH TO LIBRARY>` is my reusable library for PS2 decomps, recomps and their agents:
lessons, tools, runtime code and templates from earlier projects. This project was
scaffolded from it. Look there before investigating from scratch (its skills route you;
start at its `INDEX.md`, open only the doc you need). It holds nothing disc-derived, and
this project copies from it, never from another game's repository.

- **Keep it current.** When work here teaches something that would help a *different*
  game (a compiler or tool behaviour, a PS2 rule, a pipeline bug and how it hid, a
  process pitfall, a generic tool or module), append one line to `docs/LIBRARY_INBOX.md`
  (what, where the evidence is). No library reading needed.
- **Transfer.** At checkpoints, or when I give commit hashes, follow the library's
  `UPDATING.md` (skill `ps2-library-sync`), then clear the absorbed inbox lines here.
- A lane that already has a library doc open and finds it wrong or incomplete may fix it
  directly (skill `ps2-library-contribute`), under the library's `AUTHORING_RULES.md`.
- A library tool marked `needs-config` has not run on a second game: when one fails here,
  fix this project's copy **and** queue the fix for the library.
- **Second-project log.** The library was proven on one game. As we go, record which of
  its rules held here, which did not, and which tools ran first time, in the library's
  `knowledge/lessons/second_project_log.md` (one dated line each, with the evidence).

## Hard rules (non-negotiable — these protect the project legally)

I own a legal copy of the game. These rules are absolute; do not relax them even if I
seem to ask you to in a moment of convenience.

- **Never commit, upload, paste, print in full, or otherwise redistribute** the ISO, the
  boot ELF, disassembly of the original binary, extracted assets, or any original game
  code/data. Treat all disc-derived material as: *user-supplied, generated locally on the
  end user's machine from their own copy, never shipped.*
- The repository contains **only my own original code, build scripts, and tooling.**
- **No disassembly in comments or docs either.** Code and docs cite original addresses
  and describe behaviour; they never reproduce the instruction stream (per-line
  "mnemonic operands" comments, pasted objdump/splitter blocks). A single mnemonic named
  in prose to explain a rule is fine. `python3 tools/agents/check_no_disassembly.py --staged`
  is part of every pre-commit leak scan (both repos have it).
  <!-- DECIDE: functions with no C form (vector-unit, SIMD, privileged). Recommended: keep
       them as locally generated includes and commit NO instruction text. If the user
       approves a narrow inline-statement exception, write its exact terms here. -->
- **Before any `git add` / commit, verify nothing disc-derived is included.** If a planned
  commit might contain disc-derived material, stop and warn me. When in doubt, ask.
- Maintain a strict `.gitignore` covering at least: `iso/`, `*.iso`, the boot ELF
  (`SLUS_*`, `SLES_*`, `SCUS_*`, `*.elf`, ...), extracted assets, `*.bin` dumped from the
  disc, the splitter's output, `build/`, toolchain binaries, and local scratch dumps. Add
  to it proactively as new disc-derived artifacts appear.
- **Do not help circumvent disc copy protection or facilitate piracy.** The supported
  workflow is always "the user supplies their own legally-dumped disc."
- **Keep this project completely isolated from my other code.** Never reference, import
  from, link against, or copy from any of my other repositories.
- **Sources of hardware facts.** Console SDK manuals (Sony's GS, VU, SPU2, library references and the like) may be used as
  sources of hardware and library facts. Cite the manual and section where a table or rule
  comes from it, exactly like any other source.
  Our own C, captures from my disc and black-box measurement remain the evidence for
  what *this game* does.
- **Only my own retail dump is a source.** Findings from any other build stay in one
  ignored local folder and never reach docs or commits.
  <!-- DECIDE: dependency policy (which third-party code may be linked or read) and the
       intended release license; record any evaluated-and-rejected tool by name. -->
- **Never push** without my say-so.

## My environment

- **Primary machine:** <MACHINE, CPU ARCH, OS>. I do all interactive work here.
- Also available: <OTHER ENVIRONMENTS, e.g. an x86_64 Linux environment, a Windows machine>.
- The **period-correct PS2 build toolchain** (Windows and x86 Linux compiler binaries)
  runs in a **Linux container**: the image is built for the host architecture and the
  x86 tools run under qemu user mode + wibo inside it (the library's
  `knowledge/compilers/toolchain_setup.md`; on the first project this was an arm64 image,
  not an x86_64 one, whatever older notes say). Only fall back to Windows if something
  genuinely requires it — and say so explicitly.
- **For every tool you recommend, state where it runs** (native, under translation, or in
  the toolchain container). When a step has both a native and a container path, show both
  and recommend one.

## Toolchain & tooling conventions

- **objdiff** is the heart of the matching loop; run it natively.
- **splat** is the disassembler/splitter that produces target objects for objdiff.
- **Compilers (fill in once established):** game code is `<COMPILER + POINT RELEASES>`
  selected per file via `// COMPILER:`; SDK/low-memory code is `<SDK COMPILER>`. They run
  in `<CONTAINER RUNTIME>` image `<IMAGE>`; `tools/decomp/build.py` drives it.
- **Emulator:** the debugging PCSX2 fork (its own checkout, `../<FORK REPO>`; entry doc
  `AGENTS.md`, then `agent/docs/`) runs the original for captures and lockstep
  comparisons (see "Verification toolkit"). What it knows about this game is one file,
  `config/pcsx2-agent-profile.json` (tick PC, loop counter, pad word and latency, the
  disc's `serial` and `crc`, which the fork compares with the running disc);
  `[emulator]` in `ps2project.toml` names the checkout, my BIOS folder, the base ini,
  that profile, the run lock and the keep root.
- **Ghidra** (or another static tool) for reading; nothing from it is pasted into the repo.
- Prefer cloning a reference template repo and adapting it over building scaffolding from
  scratch. Check any cloned repo for a container file first.

## Target identity (PINNED — characterized <DATE>)

Decomp projects live or die on targeting exactly one build. Recorded below; never
silently change:

- Regional serial: `<SERIAL>` (<REGION>; boot ELF `<BOOT ELF NAME>`, VER <VERSION>, <VIDEO STANDARD>)
- Boot ELF SHA1: `<SHA1>`
- Boot ELF SHA256: `<SHA256>`
- Boot ELF size: `<BYTES>` bytes — <ELF CLASS / ENDIANNESS / LINKAGE>
- Original compiler: `<STRING FROM .comment>` → matching compiler `<COMPILER>`, run via
  `<RUNNER>` in the toolchain container. <NOTE IF A SECOND COMPILER BUILT THE SDK REGION>
- DWARF debug symbols present? `<Yes/No>` — <EVIDENCE: section list, symbol table state>.
  → <CONSEQUENCE: e.g. fully blind matching>
- Layout: <LOAD SEGMENTS: vaddr, filesz, memsz>; <RUNTIME OVERLAY ARENA AND MODULE FOLDER, IF ANY>.
- Entry point `<ENTRY>`; `$gp` = `<GP>` (describe how crt0 builds it, in words).
  <SECTION / FILE-OFFSET FACTS THE SPLITTER NEEDS; FUNCTION COUNT>

(The same values go in `ps2project.toml`; tools read them from there.)

## Scope & priorities

- A full matching decomp is the long game. Be honest about effort and never imply a 3D PS2
  game can be "ported in a weekend."
- Flag the **cheaper parallel win**: reverse-engineering the **asset file formats** and
  building extraction/viewer tools can deliver real modding value long before the code is
  matched. Help me weigh "advance the matching decomp" vs. "ship modding tools" at decision
  points.
- **End-state build architecture:** a user supplies their own legal disc, the build
  extracts the assets to loose files, compiles the decompiled code, and *repacks* the
  assets into the original containers — producing the same game. So every asset extractor
  needs a matching **repacker** (loose files → byte-identical container).
- <LONG-TERM GOAL, IF ANY>

## How to work with me

- <MY BACKGROUND>. Explain the *why* briefly — I want to understand the pipeline, not just
  run commands — but don't over-explain basics.
- <CHECKPOINT STYLE. Either "Proceed step by step; propose next steps; don't execute
  multi-step plans without checkpoints" (bootstrap phase) or the orchestrator authority I
  have granted (see the orchestrator skill).>
- Give exact, copy-pasteable commands, labeled by environment.
- When something needs a cross toolchain (e.g. a MIPS objdump or binutils), tell me how to
  get a build for my machine.

## Current goal (user, updated <DATE>)

<THE GOAL IN MY OWN WORDS, QUOTED. Then the measurable definition of done.>

<!-- DECIDE: the first provable goal; whether readable near-miss C may be committed
     (marked, not linked); what counts as evidence ("nothing counts as original until an
     original-instruction oracle or an original capture confirms it; a label is not
     evidence"). -->

**Orchestration:** whoever coordinates the work loads the project skill `orchestrator`
(`.claude/skills/orchestrator/SKILL.md`). Keep that skill, this file, the port's
CLAUDE.md, `docs/HANDOFF.md` and `docs/INDEX.md` current whenever the pipeline or a
standing decision changes — nothing may live only in chat history.

## Verification toolkit

- `tools/decomp/verify_all.py` — the gate (boot ELF byte-identical, every overlay identical,
  matched-code floor, <OTHER STAGES>). Its match stage measures whatever is already in the
  object folders: run `tools/decomp/build.py build` first before quoting counts or judging
  a build-config change. <MEASURED TIMES: cold build, incremental, gate>
- Promotions go through the integrator (its guards) and the link-provenance audit (the
  linked object must really be the compiled C, not an assembly fallback).
- `<EMULATOR DRIVER>` — drives the ORIGINAL game in the debugging fork, hidden: exact
  one-frame steps, pad input (reaches `<PAD BLOCK ADDRESS>` <N> frames later), memory
  reads, snapshots. Owned sessions only, under the run lock `<LOCK PATH>`; never stop what
  you did not start. Save states: `<REFERENCE FOLDER>`.
- **Recordings are boot-rooted.** What this project keeps as a recording is one chain
  from power-on at `<CHAIN FOLDER>`, made with the fork's own recording (its
  `agent/docs/RECIPES.md` section 15) under the reference configuration, every take
  reachable from boot by recorded inputs; states along it are accelerators. The chain is
  regenerated after every emulator update, before anything is cited from the new build.
  `<LEGACY: none | which state-rooted takes exist and how they are proven>`.
- **One run lock.** Everything that starts the fork uses `<LOCK PATH>`: the driver
  exports it as `PCSX2_AGENT_LOCK`; the fork's MCP server gets the same path in its
  registration's `env`. The fork's own default is a per-user lock elsewhere, and tools on
  different locks do not exclude each other.
- **Recordings live under the keep root** (`[emulator] keep_root` = `<KEEP ROOT>`, a
  durable folder outside this repository, exported as `PCSX2_AGENT_KEEP`): the emulator
  writes captures, states and input logs there and no tool deletes them; its scratch
  folder (BIOS copies) is disposable and removed at shutdown. Take an instance's write
  root from the client (`ForkSession.root`), never build the path by hand. Never `rm`
  under the scratch or keep folders: use the fork's `python3 -m pcsx2dbg.sessions clean`
  (`--dry-run` first). Kept takes are collected into `<RECORDING FOLDERS>`.
- **No reply is not a game answer.** The client reports *busy* (alive, still working:
  wait for the run or halt it; never repeat a command blindly) or *gone* (the session is
  over: relaunch). Neither is ever recorded as "the game did not get there".
- **Timing model.** Every take records the emulator version and timing model it was
  made under and is replayed under that model (the drivers do this from the take's
  metadata). `<TIMING: a new project leaves the profile's "timing" and [emulator] blocks
  out; a project with recordings from older fork engines names what it pins and why>`.
- Never move, mount, restore or "recover" the emulator install or its backups.
- The fork is a separate tool (emulator GPL-3; its `agent/` folder, docs and Python
  client, MIT): agents may read `agent/`; agents that read the emulator's source never
  write port code or decomp `src/`.

## Tests

- Decomp-side proof is the gate plus per-function objdiff; don't add long bespoke suites
  where a byte-matched function already proves the behavior.
- Automated runs never put windows in front of me: the emulator runs hidden through the
  driver; never leave an emulator running.
- <TEST SCOPE AND RETIREMENT RULES; see the port's CLAUDE.md for the port's tests>

## Temporary artifacts and cleanup

- Screenshots, captures, traces, emulator snapshots, scratch objects and lane builds go
  under ignored `build/<task>/` (or the session scratchpad) — never the repo root, `docs/`
  or `src/`. One folder per task so it can be removed as a unit.
- Never delete: `<REFERENCE FOLDER>/**` (original captures and save states = oracle
  inputs), my ISO/ELF/config, the extracted disc tree, and receipts that a committed doc
  cites.
- Never delete a recording: <RECORDING FOLDERS, BOTH REPOS>. Disk cleanup never touches
  them. <ANY EXCEPTION I GRANTED, e.g. failed tries of an agent-played run>
- Deletions use absolute literal paths, never wildcards; many files go through
  `tools/agents/safe_remove.py`.
- Clean up at checkpoints: (1) before a work package's final commit; (2) at session end —
  remove scratch trees, stray files in the repo root, and any running emulator, then
  update `docs/HANDOFF.md`; (3) whenever `build/` exceeds ~<N> GB or artifacts are older
  than 7 days and unreferenced.
- Keep only the latest before/after screenshot pair per comparison topic.
- Clean only generated artifacts; never my files. Leave these alone: <MY UNTRACKED OR
  UNCOMMITTED FILES, BY NAME>.
