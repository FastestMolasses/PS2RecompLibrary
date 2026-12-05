# Runtime overlays and module loading in a native port

Use this when the game loads code or data at run time (per-level code overlays into a
fixed arena, archive "modules" streamed by a loader task) and the port must represent
that natively: which loader steps to keep, how translated overlay code is bound by
original address, where overlay data and BSS live, and what breaks when the second
level comes up. This is the PORT side; how overlays are split, linked and byte-matched
is in [../decomp/](../decomp/).

Claim labels: **[HW]** PS2 hardware/SDK fact, **[Tool]** tool behaviour, **[Conv]**
project convention, **[Ex]** Extermination example. **unverified** marks open items.

Related: [iop_and_disc_streams.md](iop_and_disc_streams.md) (the drive, timing, replay),
[frame_timing_and_boot.md](frame_timing_and_boot.md),
[../recomp/architecture.md](../recomp/architecture.md) (scene coordinator, bindings,
fail-stop), [../recomp/fidelity_method.md](../recomp/fidelity_method.md),
[../recomp/original_instruction_oracle.md](../recomp/original_instruction_oracle.md).
Code: [../../runtime/core/module_loader/](../../runtime/core/module_loader/),
[../../runtime/core/overlay_pattern/](../../runtime/core/overlay_pattern/overlay_binding_pattern.h);
tools: [../../tools/iop/README.md](../../tools/iop/README.md) (exporters) and
[../../tools/overlay/](../../tools/overlay/) (decomp side: split, link, pack).

## 1. What there is to represent (pattern)

| Original thing | What it is | Native representation |
|---|---|---|
| Code overlay file per area, loaded to one fixed arena address | header + text + data, BSS after it | text: translated C modules named by runtime address; data and BSS: the loader's delivered bytes, viewed by original address |
| Archive module (index sector + data spans) | header with chunk entries, a resident payload, relocation words | the original loader's steps run natively over exported sectors; uploads go to a consumer hook |
| Loader task | a per-frame state machine in a task slot, reporting "busy" through one byte | the translated state machine + a host "drive" behind an SDK-leaf interface |
| Function pointers in records and tables | 32-bit original addresses | stay addresses; a dispatcher keyed by (loaded area, address) resolves them |
| Boot-ELF functions first reached by a later area | ordinary game code | translated modules bound through a generated fallback dispatch |

- **[Ex]** 19 overlay files (`MWo3` format: magic, id, load address, text size, data
  size, BSS size, static-init range, name), all loading at one arena address above the
  boot ELF's BSS. A boot function selects the area's init routine by an area/sub key
  and calls into the arena. The archive is an index file whose sector *i* is module
  *i*'s header, plus one data file.
- Every overlay loads at the same address, so **the same address means a different
  function in every area**. Any table keyed by address alone is wrong for overlays.

## 2. The original loader, in the terms a port needs

Read the loader before porting any level; it defines what "loaded" means.

- **Request [Ex].** A request function registers the loader task in a task slot and
  writes two bytes into the slot record: the kind (0 = module/bank load, 1 = area load,
  2 = a bank-set streamer) and the module id. The caller sets a global busy byte to 1
  first and then polls it.
- **Task.** Runs once per frame after the game task, same dispatch pass as the
  request. It does nothing while the stream sequencer has a read in flight (a gate on
  the sequencer's phase byte: keep it, it shifts loads by whole frames).
- **Module load steps:** read the one-sector header; read each chunk and send it as a
  DMA chain (texture uploads); read the payload; commit a cursor by module kind; send
  the section chains; store the relocation words. One step per dispatch plus one poll
  per read.
- **Relocation words [Ex].** `slot = e >> 24`, `value = base + (e & 0xFFFFFF)`, stored
  in one table of pointer slots. The loader's own allocation cursors are slots of the
  same table, so a relocation can move a cursor. Model the whole table as one storage;
  a first model that stopped at 68 words broke 14 real headers. A slot past the table
  faults at that address (the original would write into the next global).
- **Area load steps:** read the overlay file whole into the arena; clear its BSS; read
  the area header; hand the sound bank to the bank uploader (one state per call until
  it returns an address); send the "A" entries (texture uploads); read the resident
  region to the cursor; send section chains, store pointer words, send the player's
  texture packet; for areas with nested blocks repeat the open/read/relocate for the
  selected room. A poll that reports an error repeats the step before it.
- **Done.** The record's status becomes a terminal value; the task then clears the
  busy byte and frees its slot. Everything that waits (a load veil, a status page)
  waits on that byte, so the wait's length is the number of loader dispatches.
- **Chaining.** After an area load the task may restart itself on another module
  chosen from game state (**[Ex]** the equipped attachment's bank). Pin it with a
  test even if the first level never chains.
- Loads the port does not run still leave state: cursor values, relocation slots and
  resident data that later code reads. List them (section 9, "seeds").

## 3. The native loader service

Shape (see [em_module_loader.h](../../runtime/core/module_loader/em_module_loader.h)):

- **SDK-leaf interface.** The translated loader calls a struct of function pointers
  named by original address: drive ready, queue read, poll, drive error, DMA channel
  base, DMA wait, DMA send, plus one game upload. The host drive is one implementation;
  tests substitute scripted recorders. Game logic stays separable from the platform.
- **Host drive.** A read copies whole sectors from the local pack into a host region
  keyed by the destination's original address. Default: done at the first poll (host
  speed). Optional measured mode: busy for a measured number of fields per read,
  counted on a per-frame field clock; unmeasured reads are host speed and counted
  (rules in [iop_and_disc_streams.md](iop_and_disc_streams.md) section 6.4).
- **Regions.** `{original address, size, bytes, owning allocation}`. A later read
  that overlaps a region replaces only the overlapped interval; the untouched prefix
  and suffix keep their storage as regions of their own (they share the allocation,
  freed when no region uses it), so a reader's pointer into them stays the same
  bytes, as the original's memory does. See pitfall 1.
- **Memory accessors.** `memory(address, size)` (read-only), `memory_mutable` (for
  game-owned state inside a delivered region, e.g. overlay data and BSS; never
  allocates or clears) and `memory_rest(address)` (to the end of that read's region).
  **A pointer expires at the next load.** Binders reacquire after every module load,
  or re-resolve through the loader on each access.
- **Hooks**, each fail-stop when unset and reached:
  - chain consumer for module loads, and a separate one for area loads;
  - bank uploader (the sound bank hand-off, bound to the audio side);
  - area-done (runs inside the dispatch that completes an area load: the port loads
    its own renderer/collision assets there, where the original's data are all in
    memory);
  - read hook (tells the stream drive about loader reads);
  - trace hook (every SDK leaf entry with its arguments, for tests and logs).
- **Views (single storage).** The loader does not own the bytes other code reads:
  the busy byte, the stream phase gate, the area/room bytes and latches, the
  chaining inputs. The binder points the loader at the one canonical storage; the
  loader copies in before and out after each dispatch. **[Ex]** the busy byte had
  lived in more than one module; it had to be unified into one byte before the loader
  went live.
- **Faults.** A fault latches `{original address, code}` and stops every later
  dispatch. The frame loop checks it after every task dispatch and stops the run with
  the address; otherwise the stop shows only as a hung menu (busy byte stuck at 1).
  A task that runs with no loader bound latches an "orphan" fault.
- **Observability.** A fixed-size snapshot of the modelled original bytes (slot
  record, busy byte, gate, two descriptor words, the slot table, the header buffer),
  written into the per-tick log *after* the dispatch, and counters (dispatches, reads,
  unmeasured reads) printed at the end of a run. Sample after the loader's dispatch:
  a sample taken when the game task ends shows the busy byte one row late.

The consumer hooks are deliberately narrow **[Ex]**: the module consumer accepts only
a page module's proven upload (the loaded header names that module, one chunk, no
section, the delivered size covers the chunk) and applies that module's GS blocks from
the port's own export; a test proves the chain's transfer writes exactly those blocks.
The area consumer accepts exactly the known sends and applies nothing, because the
port's textures come from a disc export proved equal to what those uploads write.
Anything else is refused. Rule: a consumer accepts what a test proved and faults on
the rest; it never "handles" an unknown chain.

## 4. Export formats (our own interchange formats, as patterns)

- **Module pack** ([export_module_loader.py](../../tools/iop/export_module_loader.py)): header, the archive files'
  directory extents, the loader's cursor seeds, the boot tables the loader reads (the
  per-area file table, the arena address, sound-bank bases), then ranges
  `{lsn, sectors, file offset}` and data. Rules that generalize:
  - Derive every read from the archive's own headers with the loader's own rounding
    (sector count from byte size, start sector from byte offset), so the pack holds
    exactly the sectors the loader will ask for.
  - Keep original sector numbers; the native drive is addressed like the original.
  - Look files up in the user's disc directory the way the boot does (names from the
    boot ELF's table), so a re-laid-out image works.
  - The exporter needs only the user's disc image and pinned ELF. A `--capture`
    mode adds developer checks (captured descriptors, header buffer and delivered
    chunks equal the disc's) and must produce the same pack except for documented
    seed words.
  - A JSON receipt beside the pack: counts, hashes, each read's (what, lsn, sectors),
    check results. Never the bytes.
  - The game does not start without the pack; a read the pack lacks faults at the
    read call's address.
- **Per-level pack.** A second, opt-in pack for later areas kept separate from the
  installed one while those areas are unwired, checked sector by sector against the
  disc, and run through the unchanged loader oracle for every area/sub pair.
- **Stream container**: see [iop_and_disc_streams.md](iop_and_disc_streams.md) 5.1.
- All packs are disc-derived: ignored by version control, generated locally.
- Size **[Ex]**: 43 MB for the first three areas' loads, 211 MB for all areas.

## 5. How overlay code is represented

### 5.1 Translated modules

- One C module per overlay (or per coherent group), entries named by **runtime**
  address: `em_areaNN_ovl_<address>(hooks, self, ..., fault)`.
- The module owns no state. Every load and store of original memory goes through a
  view callback; pointers found in records are original addresses resolved through
  the view again. Callees are hooks named by original address; pointer arguments are
  original addresses; the module never simulates a callee.
- Fail-stop: an unmapped address, a NULL hook or a failing hook latches
  `{address, code}`; after that nothing runs and the entry returns -1.
- Shared plumbing per module family: view accessors for each width and direction, a
  fault latch, one inline wrapper per hook.
  [overlay_binding_pattern.h](../../runtime/core/overlay_pattern/overlay_binding_pattern.h)
  shows the shape.
- Each module has an original-instruction oracle over recorded RAM of its own area
  (calls and arguments, memory at every call, accesses between calls, final memory,
  coverage of reachable words). With no capture of an area, an oracle over *designed*
  states proves the translation against the instructions, not the behaviour in a run;
  say which one you have.

### 5.2 Generated tables

Hand-writing the glue does not scale past one level. Generate from the translated
modules' prototypes:

| Generated file | Content | Rule |
|---|---|---|
| per-overlay worker adapters (`*_runtime_overlay.inc`) | one typed adapter per hook that packs arguments into a call record and re-enters the dispatcher; one line per hook filling the hook table | argument lanes: integers from a0 on (sign-extended words), floats as binary32 bits, results back through `*result` |
| dispatch cases (`*_runtime_dispatch.inc`) | one `case <address>:` per translated entry: argument-count check, typed call, result store | a count mismatch faults |
| later-level fallback (`*_runtime_later.inc`) | boot-ELF functions translated for later levels, tried when no earlier owner takes an address, before the fail-stop | overlay addresses are left out: they mean another function in each area |
| hook bridges for those modules | adapters from each module's hook struct to the dispatcher | nested calls run below the entry's own frame (frame size read from the user's ELF by the generator; only the number lands in the output) |

- In the source project the later-level fallback and the hook bridges are generated
  (`gen_later_dispatch.py`, `gen_mid_route_bridge.py`; inputs: the modules' headers).
  The first overlays' adapters and dispatch cases have the same mechanical shape, but
  whether a generator produced them is **unverified** (some cases carry hand-written
  comments). Recommendation for a new project: generate all four from day one and
  never edit the output by hand.
- "Boot" files **[Ex]** (`em_levelNN_boot`, `em_areaNN_boot`, creature modules): boot
  ELF behaviours that only later areas' placements name. Each is a module with the
  same hook contract and its own oracle, bound through the fallback dispatch. They
  stay "verified, unbound" until a run reaches them.

### 5.3 The dispatcher

- One call record: `{function address, sp, integer lanes, float lanes, counts, v0,
  f0}`. One entry point: `call(runtime, record)`. Recursive module calls go through
  the same entry.
- Order: the loaded area's own overlay switch first for any address at or above the
  arena base; then shared boot translations; then the host's worker hook, which tries
  the generated fallback and finally fails with the address.
- **An unknown overlay address may reach only the loaded area's explicit workers,
  never another area's translation.**
- **Twins.** A function in one overlay whose words equal another overlay's with
  relocated fields masked is a lead, not a proof. Compare unmasked, then rerun the
  twin's oracle cases on the new overlay's bytes before binding the shared
  translation. **[Ex]** one "twin" differed only in a float immediate (40.0 and 8.0
  against 5.0): reusing the translation would have been wrong.
- **Stack.** Original callees sometimes read their caller's frame or take stack
  arguments. The call record carries the caller's sp; a nested call gets
  `sp - caller frame - margin` (margin 0x400 **[Ex]**), and stack memory is a mapped
  span that must stay valid through the nested call.
- **Actor callbacks.** The function word stored in an actor record is passed to the
  dispatcher as an address together with the actor's address. It is never converted
  to a host pointer and never stored as one.

## 6. Address-space model

- **[Conv] Single storage for original bytes.** Each original byte has exactly one
  native owner (scene state, actor pool, model owner, loader region, scratchpad
  owner). Translated code sees them through a resolver
  `view(ctx, original_address, size, write)` that returns the owner's bytes for the
  whole span or refuses. There is **no full-RAM arena**, no captured-state
  initializer and no fallback array.
- A refusal is authoritative: it faults at the accessed address even when some other
  array could have served it. `write` is exact (0 for loads, 1 for stores, also for a
  store of an unchanged value), so read-only resources and immutable assets can
  refuse stores, and write-first scratch becomes legal on its first full store.
- The resolver refuses empty spans, spans that wrap, and spans that cross two
  owners' fields. RAM mirror prefixes are normalised before lookup; scratchpad
  addresses keep theirs. Native scalar views assume a little-endian host.
- Views of typed native owners use begin/commit/refresh transactions around native
  workers (publish the bytes before a native worker runs, refresh after), see
  [../recomp/architecture.md](../recomp/architecture.md).
- Shared scratch addresses used by several owners must keep the *last original
  writer's* bytes; a per-module private copy of a scratch block is a bug.
- Appending a resolver field to an existing hook struct: every existing initializer
  must be zero-initialized or use designated fields, and every `ctypes` mirror in
  the tests must be updated in the same change.
- Tests may run the same oracle suites twice: once over linear test RAM, once with
  the resolver borrowing the very same buffers ("canonical view mode"). That proves
  the storage contract, not live behaviour.

## 7. Overlay data and BSS

- **Sizes come from the overlay header; bytes come from the loader.** Data spans
  `[arena + header + text, + data size)`, BSS follows for `bss size` bytes. The data
  section in the delivered file is the single copy.
- **BSS zeroing is the loader's, proved from the original.** **[Ex]** after a
  successful overlay read the loader's finish step flushes the cache (no host effect)
  and clears `bss size` bytes after the file. The native loader does the same in its
  region. Do not "also clear" at scene rebuild, and do not invent a zero-filled
  fallback when the region is missing: fault.
- **Init.** The boot's per-area dispatcher clears a handful of globals and calls the
  overlay's init for the area/sub key; the init stores pointers into the overlay's
  BSS and a few constants. Translate both; the port owns only those few globals;
  data and BSS alias the loader's region through `memory_mutable`.
- **Order at a rebuild [Ex]:** pool reset, effects attach, overlay state bind + init,
  then the spawn calls. A same-overlay scene rebuild rebinds without resetting the
  overlay's memory (scripts' modifications and BSS state persist, as in the
  original).
- **Overlay data is mutable.** Script commands modify records inside the data
  section. Every script host must resolve those records through the canonical view;
  loading a second, independently mutable copy of the script image diverges.
- Every query reacquires the loader span and checks the overlay header (right
  overlay still loaded). Detach the binding before closing the loader or replacing
  the scene.
- An overlay whose file ends inside a sector has its host allocation split by the
  BSS clear; anything that compares "one delivery = one host block" must join
  adjacent views (a test harness assumption that failed on 13 reads).

## 8. Area transitions and unloading

Contract measured on the original **[Ex]** (two modes behind one 4-byte request:
next area, next sub, entry index, mode):

- **Room move** (mode 2): fade out; at black set the entry byte and re-place the
  player from the spawn table; clear the request next frame; fade in. Keeps actors,
  overlay, audio, collision world. About 65 fields.
- **Area change** (mode 1): additionally fade the audio lanes at commit. At black:
  write area/sub/entry; load the new overlay over the arena; run its init (which
  registers the area's spawn, placement and destination descriptors); update the
  built-area latch; stream the area's assets; free the whole actor pool and respawn
  it from the new placement table; place the player; clear the request; fade in.
- A door stays in its "transit" state until it sees the request mode return to 0,
  then re-arms. Doors persist across room moves.

Port rules:
- The overlay "unload" is the next load overwriting the arena region. Everything
  holding a pointer into the old region, or a scratch alias owned by the old area's
  hosts, must **detach before** the port's area load unloads the old hosts. Make the
  detach idempotent and call it on both paths (new area load, and scene reset without
  a load).
- The port's own assets for the new area load in the area-done hook, inside the
  dispatch that finishes the original's load, so the frame count of the load is the
  loader's.
- An area not in the pack faults at the read call. A reload of the same area must
  be tested separately: it frees resources through paths a first load never runs
  (**[Ex]** freeing the sound bank's handle reads live voice records).
- Resident data addresses depend on load history. **[Ex]** the load cursors differed
  from run to run across recorded areas, and going from the second area straight
  back to the first relocates a model bank. Never bake a resident address into an
  export; take it from the loader's slot table at run time, and prove position
  independence where a bank is seated at a relocated address.
- A developer "start at area X" switch that feeds a start-point save through the
  original load-game path lets later areas be brought up without replaying earlier
  levels; you arrive as a loaded game does, so transient cross-area leftovers may
  differ and exact checks stay in route tests.

## 9. Level asset delivery and seeds

- **Profiles.** One export profile per recorded (area, sub) or reload variant; each
  exporter compares its bytes with every capture of that profile; an unrecorded sub
  is refused, not guessed.
- **Complete, or refused.** Texture catalogs, shadow receivers, SFX registries and
  module ranges are exported whole. When a catalog exceeds a native capacity the
  loader refuses the catalog; nothing is truncated. Then raise the capacity with a
  regression proof (byte-identical tick, random-number and presented-pixel traces
  before and after on the earlier levels).
- **Measure capacities from data**, per profile: texture keys, receiver objects,
  actor and effect occupancy, registry entries. Retained snapshots are not whole-route
  peaks; say so.
- **Seeds.** State left by loads the port does not run (the boot's synchronous
  loader, the title's loads) is supplied as a small block of addresses in the pack,
  recomputed from the disc with the loaders' rules and required to equal what every
  capture shows. They hold for the first area only; each seed is a debt that
  disappears when that load runs through the native loader. **[Ex]** the player's
  texture packets are resident data of a module loaded at boot: they exist in the
  port only if that module loads through the drive.
- Worktrees that symlink the installed pack: unlink before exporting, or the
  exporter writes through the link into the main checkout.

## 10. Crash classes when the second level came up, and how each was found

The first level's port had quietly specialized shared code. Bringing up the next
area with fail-stop everywhere produced these classes **[Ex]**:

| Class | Example | Found by |
|---|---|---|
| Unbound worker reached | a story-flag query, an SDK matrix transpose, a callback not registered for a spawned companion | fail-stop address at the first frame; 13 "connected probe" runs, one fault each |
| Unmapped original address in the view | a progress byte, a scratchpad block, the message request block | BAD_ADDRESS fault with the address |
| Loader table row never seeded | a model lookup read a zero slot: the area loader does not initialise a row the boot loader had set | fault with a nonsense address (the lookup's offset) |
| Asset absent from a sparse export | a library model, the next area's sectors, a voice cue's sectors | fault at the read call / "not exported" code |
| Region lifetime | an overlapping read freed resident data still in use | garbage geometry probe; ASan in a loader test |
| Overlay identity | a shared collision callback routed through the first area's handler | fault in the collision close-out before the intended target |
| Capacity sized for level one | 32 owner views against 39 needed; 512 texture slots against 580 | explicit refusal messages |
| Missing store in a shared translation | a status store after a successful spawn; a camera seed's fourth lane | recorded-route row comparison (damage did not apply; ending camera block differed) |
| Conditional branches no run reaches | crate children, reaction effects, a save path | static inventory: trigger, original path, status |
| Harness artefacts | a first-command lag stopped the checker at row 3; replay drift missed a trigger | classifying results (below) |
| Timing, not faults | voice lines one frame early, page loads at host speed | the drive rules of the IOP doc |

Methods that worked:
- **Fail-stop everywhere, then walk the faults.** Each fault names an original
  address: read that function, find the existing owner or translate it, rerun.
- **Do not probe one fault per run.** The first sweep cost about 2 minutes per probe
  for 13 probes. A private diagnostic build that logs every missing worker and keeps
  going (never committed) found four in one run. Cost: 13 build-and-run cycles where
  three or four would have done.
- **Exploration fixture.** Authored pad scripts (movement targets change pad input
  only, never game state) per risk: status screen, melee, aim and fire, each door,
  water, ladders, ducts, crates. Each run records binary hash, first fault, final
  state and what was *observed*. Results are classified `INPUT-COMPLETED`,
  `TARGET-NOT-OBSERVED` (the script missed its room) or `ROUTE-BLOCKED` (geometry
  stopped the navigation). The last two are not passes.
- **Recorded-route replays through the unchanged checker**, plus free-roam probes
  outside the fixture, plus a first-call census (which original functions the area's
  recordings ever ran).
- **Static inventory of the unreached.** A table "trigger, original path, current
  status and remaining scope" for every branch no run reaches; these stay fail-stops
  on purpose and are listed, not hidden.
- **Ledger discipline.** A standalone oracle makes a function "verified-unbound",
  not live. Promote only when a native run reaches the worker inside a compared
  recording window.

## 11. Verifying the loader itself

- Leaves as original instructions with every SDK callee hooked and scripted; the
  hooked set must equal the routine's call targets; a bounded script turns a wrong
  retry loop into a failure instead of a hang.
- Whole loads over captured RAM: at every callee entry and after every frame compare
  the callee, its arguments and the whole modelled memory; every original store must
  fall inside the modelled set; every drive store inside a delivered range. The
  oracle's drive reads sectors from the disc image, not from the pack under test.
- Assert that the captured code range equals the pinned ELF before "running the
  original".
- Sweep every self-naming module header on the disc, not only the ones the level
  uses (this found the 68-word table limit).
- Pinned cases that each killed a surviving mutant: the stream gate, a relocated
  pack (every LSN moved, ranges widened), a disc-only pack, the buffer-choice view,
  the orphan fault, a read sampled before versus after a callee changes a byte.
- Both drive modes; sanitizer runs of the native side; a consumer that reads every
  byte it is handed.

## 12. Pitfalls

1. **Region replacement freed live data (three times).** First a shorter same-base
   read kept the old extent, so a later overlapping read discarded resident data;
   then the untouched prefix was copied and its old storage freed (a collision view
   read freed memory); then the suffix (a pose host kept freed bytes). Fix: split
   regions, shared allocation freed when unused, ASan test of the split.
   Cost: three separate crashes over about six weeks, each surfacing only when a
   later area's read overlapped an earlier one.
2. **Address-only keys for overlay functions.** Symptom: a later area runs the first
   area's handler and faults somewhere unrelated. Key by (area, address).
3. **Link address versus runtime address.** **[Ex]** the overlay is linked 0x40 below
   where it runs, so the decomp's file names are 0x40 lower than the addresses in
   records and captures. Name port entries by runtime address and state the offset
   once at the top of the module.
4. **Captured-state initializers.** Seeding overlay BSS or globals from a RAM image
   makes the first frame work and hides every missing init. Initialise only by
   running the loader and the original init.
5. **Raw pointers kept across a load.** Any cached pointer into a loader region is
   stale after the next read to that address range.
6. **Busy byte in several places.** One module's copy clears, another's does not,
   and a menu hangs. Unify before going live.
7. **Latched loader fault unseen.** Without the per-frame check the only symptom is
   a wait that never ends. Cost: looks like a UI bug.
8. **Exports sized to the first level.** Every new area first faults at the read
   call. Make "export the area's module ranges, stream cues and catalogs" the first
   checklist item of an area lane, and keep the fault (it is the reminder).
9. **A consumer that applies "whatever arrives".** It hides a wrong chain address.
   Accept only proven sends.
10. **Comparing across a host-speed load by absolute frame.** See the IOP doc's
    load rule.
11. **Standalone proof claimed as live.** "Verified" in a module doc is not "bound".
    Keep the census/ledger status separate and conservative.
12. **Same-area reload untested.** The door back into the same area runs unload
    paths nothing else covers.
13. **Trusting a "twin".** See 5.3.
14. **Stray export folders.** The source repo ended with empty top-level folders
    named like packs (a directory called `modules.emml`) beside the real exports under
    `assets/`. Decide one location for local exports and delete strays.

## 13. Checklist for a new game

1. Find the loader: the request function, its task, the busy byte, every caller.
   Write its states as a table before translating.
2. Decode the archive header enough to enumerate every read of a load. Write the
   exporter from that enumeration; verify against a capture's descriptors.
3. Translate the loader's leaves and state machine; build the leaf and whole-load
   oracles; sweep every header on the disc.
4. Build the host drive with regions (split on overlap from day one), fault latch,
   per-frame check, snapshot in the tick log, counters.
5. Bind one small module load end to end (a menu page) at host speed; compare its
   rows with a capture minus the busy polls.
6. Put the first level's New Game loads on it; record which seeds remain.
7. Decide the overlay representation: module contract, view resolver, hook naming,
   call record, generators. Generate adapters and dispatch from prototypes.
8. Translate the overlay init and the boot's per-area init dispatcher; alias data and
   BSS to the loader region.
9. For the second area: export first, then run with fail-stop and a diagnostic
   "log all missing workers" build; fix by class (section 10).
10. Build the exploration fixture and the static inventory before claiming the area.
11. Add the area-start switch once saves load natively.
12. Only then consider load timing (the IOP doc, sections 6 and 7).

## Sources

- extermination-port `docs/MODULE_LOADER.md`, `docs/LEVEL_ASSET_DELIVERY.md`,
  `docs/LEVEL2_RUNTIME.md` (composition and probes; canonical memory callbacks; math
  views; overlay state and initialization), `docs/LEVEL2_BINDING.md` (census, binding
  ledger, integration topics), `docs/LEVEL2_CRASHES.md` (scope, exploration fixture,
  static inventory, status after merge, level-2 check), `docs/LEVEL2_SERVICES.md`
  (headings), `docs/SECOND_HALF_AREAS.md` (sections 1, 2, 4, 5, 6), `CLAUDE.md`
- extermination-port `src/game/em_module_loader.{c,h}`, `em_area01_overlay.h`,
  `em_area01_overlay_internal.h`, `em_area01_overlay.c` (header comment),
  `em_area01_runtime.{c,h}`, `em_area01_runtime_overlay.inc`,
  `em_area01_runtime_dispatch.inc`, `em_level17_boot.h`, `em_scene_bindings.h`,
  `em_task.h`; `tools/export_module_loader.py`, `tools/export_level_module_pack.py`,
  `tools/gen_later_dispatch.py` (docstring), `tools/test_module_loader_reference.py`
  and `tools/test_level_module_pack_reference.py` (docstrings)
- Extermination (decomp) `docs/FINDINGS.md` ("Disc layout", "OVERLAY/AREA*.BIN",
  "DATA.DAT / INDEX.IDX archive", "AREA TRANSITION LIFECYCLE"), `docs/STARTUP.md`
  ("Cold-boot sequence")
- project memory: `area-start-switch.md`, `no-ps2recomp.md`
