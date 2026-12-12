# Performance of a faithful native port, and of the pipeline that builds it

Use this when the port runs too slowly, uses too much CPU or energy, or when the
edit-build-test loop itself is the bottleneck. It records how the Extermination port
was profiled, what was changed without changing one computed value, what was measured
and declined, and the rules that kept "faster" from ever meaning "different".

Claim labels: **[Meas]** measured in the source project (Apple M1 Pro, 8 performance +
2 efficiency cores, `-O2 -ffp-contract=off`, headless unless stated; the machine was
often loaded by other work, so wall times are upper bounds), **[Conv]** project
convention, **[Est]** an estimate, **[Ex]** Extermination example. **unverified** marks
what was not measured.

Related: the software rasterizer's own optimization ladder and threading rules are in
[render_architecture.md](render_architecture.md) section 7 (not repeated here); the
exact GS on the GPU and the energy protocol in [gs_on_gpu.md](gs_on_gpu.md); the EE/VU
float model whose fast paths are mentioned below in `runtime/eefloat/`; tests and
sweeps in [tests_and_sweeps.md](tests_and_sweeps.md); orchestration cost in
[../agents/model_tiers_and_costs.md](../agents/model_tiers_and_costs.md).

---

## 1. Principles

1. **Exactness is never traded.** In the Original profile every optimization must
   compute the same values: same bytes in the framebuffer, same game state per tick,
   same random draws. Anything that changes what is shown or computed is an Enhanced
   switch and an owner decision. [Conv]
2. **"Fast enough on my machine" is not the goal.** It is a PS2 game: optimize every
   metric (CPU time, energy, GPU time, RAM, load time, disk footprint, frame-time
   consistency and input latency, low-end machines) while staying faithful. Measure
   CPU time and energy, not only "ticks over the period". [Conv, owner's decision]
3. **Order of work:** correctness and completeness first, then performance. The
   exceptions that were worth doing early were the ones that sped up *development*
   (build, headless runs, test time). [Conv]
4. **Measure before ranking, and have someone try to refute the ranking.** [Meas:
   section 3]
5. **Every optimization carries a same-result proof** stated with it: which outputs
   were compared, over how many ticks or cases, old binary against new. [Conv]
6. **Policy calls go to the owner.** [Hist] SIMD (NEON) in the exact rasterizer loops
   was proposed, estimated at 2-4x on those loops, and declined by the owner; it was
   not needed on the development machine after the scalar work, and the owner chose to
   explore an exact GPU model instead. Do not start a declined lever without asking
   again.

---

## 2. Where the time went (the shape to expect)

**[Meas]** In the source project the game itself was never the problem:

| Part | Cost per tick (16.68 ms budget) |
|---|---|
| Game logic, native, including the VU1 programs and the exact float model | 8.5-8.9 ms in the first level, 13.3-14.0 ms in a heavier one, before any work; about 6 ms and 10 ms after |
| Whole tick with a GPU renderer (not exact) | 6-8 ms / 13.2 ms; no tick over |
| Exact software GS, one core, before optimization | 52-60 ms per frame (about 36 ns per drawn pixel; the game overdraws the 512x224 field about 13 times, more with effects) |
| Exact software GS, one core, after the scalar ladder | 15.7-17.2 ms / 18.9-24.4 ms (about 10-12 ns per pixel) |
| Busiest raster worker at 6 workers, after | 3.7-5.1 ms; the game thread sets the tick |

- **The PS2's GS was a fill-rate machine and games use it freely.** A reference model
  written for exactness and readability is several times slower than an emulator's
  tuned software renderer (6-8x at first, 2.0-2.4x after the ladder, single core,
  against the emulator's black-box CPU figures [Meas]).
- **Slow means slow motion.** One logic tick per frame, never skipped: a 22 ms tick
  slows the game; frames are not dropped.
- **Effects multiply overdraw** (a full-screen depth-of-field pass in every in-level
  frame was 35 % of GS CPU; large transparent sprites pushed the pixel count up by
  40-80 %). They are original behaviour and stay.
- **After the renderer is tuned, the game thread is the bound**, and inside it the
  exact float model and the bookkeeping of the binding layer, not the game's logic.

---

## 3. How to investigate (the method that worked)

1. **Three inputs, kept separate:** a sampling profile of the port per scene; a code
   reading of the hot paths; a black-box benchmark of the emulator on the same scenes
   (launcher and debug protocol only, no emulator source). [Meas]
2. **Fixed scenes and scripts:** a cinematic, a calm scene, the heaviest effects in
   two levels, replayed from recordings so every run does the same work. Re-run all
   of them after every change, at more than one worker count, recording machine load.
3. **A per-step timing probe in the frame loop** (wall, main-thread CPU, the
   renderer's wall and busiest-worker CPU, time blocked on the display), written to a
   file with a percentile summary. [Ex] `EM_FRAME_TIMING`, see
   `runtime/core/frame/em_frame.c`.
4. **Counters before theories.** A feared cliff (a 1024-entry linear texture table
   with a clear on overflow) was never reached, but the linear search itself cost
   0.5-0.9 ms per tick and became a hash. A Z-fail counter decided whether testing Z
   before sampling was worth it. [Meas]
5. **An adversarial review of the report before acting.** A second pass with new runs
   and a code re-read found [Meas]:
   - the top-ranked quick wins did not shorten the tick the user complained about,
     because the main thread was not on the critical path in that scene;
   - the leading candidate was unmeasured: the windowed presentation path blocked
     2-5.5 ms per frame on a 120 Hz display waiting for a drawable (fixed: 0.04 ms);
   - the "slowness" was a recent regression (the exact CPU renderer had become the
     default days earlier), which explained why it "used to be fine";
   - an exactness hazard in the build flags (section 4.1);
   - a wording error (a pass "covers the screen eight times" was 6.3 times; eight was
     its number of barriers).
6. **Estimate, then measure, then write both down.** The plan's estimates (10-15 ns
   per pixel, 15-25 ms single-core) were recorded next to the measured results
   (9.7-11.7 ns, 15.7-17.2 ms), so the next estimate can be trusted or discounted.
7. **Profile recipe for a long recorded run** (macOS): start the playback, take the
   child process id, wait until its log reaches the stretch of interest, sample for
   30 s, sum the main thread's call graph into self and inclusive counts.

---

## 4. Exact speed-ups outside the rasterizer

### 4.1 Pin floating-point contraction off, everywhere, first

- **[Meas] Hazard.** With no `-ffp-contract` flag each compiler chooses: Apple clang
  fuses `a * b + c` within an expression on arm64, GCC fuses across statements, a
  baseline x86-64 target cannot fuse. The same source built different arithmetic per
  host: 915 fused instructions in 29 of 336 files, among them the rasterizer's
  interpolation and Z terms.
- **Do:** `-ffp-contract=off` for every build and every test library (MSVC:
  `/fp:precise` without `/fp:contract`); never `-ffast-math`. The PS2's FPU and VUs
  have no fused form, so "round twice" is also the original's arithmetic.
- **[Meas]** The whole proof set passed with and without the pin, so the tests could
  not tell the forms apart; the pin is a determinism decision, made before any
  performance refactor could change which expressions fuse.
- **Cost:** the port had been building host-dependent arithmetic for about four
  months (by commit dates) before a performance review noticed; only the reference
  tests had pinned it. [Hist]

### 4.2 Build flags: nothing to gain

**[Meas]** `-O3`, LTO and `-mcpu` tuning all drew the same bytes and none shortened
the tick (`-O3` cost the game thread about 0.3 ms, LTO the raster workers about
0.2 ms; `-mcpu=apple-m1` is already the default on that platform). The build stayed
`-O2 -ffp-contract=off`. Record the result in the build file so nobody re-tries it
blind.

### 4.3 Diagnostics that ran in normal play

**[Meas]** Per-frame digests (hashes of what each draw module had just produced,
consumed only by the comparison harnesses) cost about 1.5 ms of game thread per tick
in the heavier level. Gate them behind the variable the harnesses already set.
Rule: instrumentation never runs unless something will read it.

### 4.4 The exact float model's fast paths

The EE/VU float model (integer arithmetic reproducing the console's non-IEEE results)
was the largest single cost on the game thread: 22-47 % of main-thread samples
depending on the level. [Meas] What kept it exact and made it cheap:

- **Host floats where proven equal.** For finite, normal operands under
  round-toward-zero with flush-to-zero, a host multiply/add/subtract equals the
  model. VU1 kernels and page programs run on host lanes inside a bracketed
  no-inline function that sets and restores the FP environment; an operand with
  exponent 255 falls back to the model. Double-precision helper math and callbacks
  must run *outside* that environment (through trampolines), or they are silently
  wrong. Proof: a whole-program differential (host path against model path: result,
  all data memory, every register and every kick). [Meas] The level and object
  kernels went from 15.9 to 5.6 ms this way.
- **Fast path for normal operands** in the integer model (skip the denormal/Inf/NaN
  rules when both exponent fields are 1..254); operands ordered with selects instead
  of branches; the form table indexed directly instead of searched: about 50 ns to
  26 ns per vector call. Proof: 200 M differential cases over seven operations, drawn
  to hit zeros, denormals, Inf, NaN, max, near exponents and cancellation: 0
  differences. [Meas]
- **Force the lane path inline** so constant forms fold at each call site, and move
  the rare branches to cold out-of-line functions with the same bodies. [Meas]
- **Share partial products where a routine evaluates the same terms repeatedly**
  ([Ex] the eight corners of a clip test), computing each once with the form's own
  rule and then reading results in the original order so a fault comes from the same
  place.

### 4.5 Bookkeeping of the binding layer

Hot spots that were not game logic at all [Meas]:

| Cost | Fix (same first match, same order) |
|---|---|
| A region table scanned over all 128 slots on every guest access | pack live regions to the front; stop at the count |
| Begin/commit visiting all 256 record views per live call | a bitmap of touched records, visited in index order |
| Scans over all 256 equipment slots / world-owner boxes | high-water marks; a checked per-actor hint |
| Integrity loops testing every byte of a record against six owned ranges | walk the six ranges |

Left deliberately: a cache over the address-to-owner chain (about 60 region tests per
guest access, 42 % inclusive in one level) would need every earlier claim proven
disjoint at run time; a lifetime counter that would skip a guard, because tests poke
records directly to prove that guard. **A speed-up that blinds a guard is declined.**

Design consequence for the next port: if translations reach memory through an
address resolver ([architecture.md](architecture.md) section 6.3), build the resolver
as a sorted, non-overlapping interval map from the start.

### 4.6 Results of the game-thread work

**[Meas]** (no render, uncapped, muted; loaded machine): a 120,000-tick chain from
the title 697 s to 571 s (172 to 210 ticks/s); a 17,212-tick level 57.4 s to 47.9 s
(300 to 359 ticks/s); paced play with the raster drawn 168 % to 158 % of one core.
Identical per-segment results and per-frame state digests old against new.

---

## 5. Headless and fast-forward modes (development speed)

Three levels, each with its proof ([render_architecture.md](render_architecture.md)
section 5.2 has the renderer's side):

| Mode | Skips | Keeps | Proof | Gain [Meas] |
|---|---|---|---|---|
| Unpaced headless (default for headless runs) | the 59.94 Hz sleep | everything computed | tick log byte-identical paced/uncapped/default | the default test command 50.8 s to 11.0 s |
| Raster skip (headless, no variable that reads a picture) | drawing spans and uploading the field | recording and parsing every frame, residency and order checks, parser faults, uploads to local memory | same parsed primitives and faults in a unit test; tick logs identical | total CPU about 3x lower on the first level (72 to 25 CPU-s) |
| No-render state check (developer switch, headless, no picture/digest/tick-log variable) | picture-only work of the world flush: VU1 object kernels, static-world/background/page packet walks, shadow draws | every consume/reset a draw performs; the render context's own packet building (it owns scratch matrices and cursors) | per-frame digests of render-context storage, scene state, actor pool, views, rand(), player and camera, identical on and off over 18,875 frames | take checks 1.86x (102 s to 55 s) |

Rules [Conv]:

- A skip is legal only for work whose results no later tick reads; prove it with
  state digests, not by reasoning.
- Under a skip, a request that needs the skipped result (a picture read, a capture)
  **fail-stops**; the skip never silently returns stale data.
- The decision is made in `main`, not in the backend, so test programs that link the
  backend directly keep full behaviour. ([Hist] the first version decided in the
  graphics constructor and broke a test that captures frames.)
- A draw fault is not detected under the no-render switch: say so, and keep the full
  runs in the merge gate.
- Fast-forward for viewing ([Ex] "play this recording from tick N") is the same
  process and state running unpaced, silent and unpresented up to the point, then
  switching to normal presentation; audio rings drop what the skipped part left.

---

## 6. The pipeline: builds, tests, captures

**[Meas]** stage costs and what changed them:

| Stage | Before | After | Change | Proof of equal output |
|---|---|---|---|---|
| Port build after one edit | 73 s, one core (one compiler command for ~450 files) | 0.3-0.5 s (14-23 s clean at 8 jobs; 3.7 s for a header) | per-object rules with `-MMD` dependencies, objects linked in source order with the same flags | executable byte-identical (`cmp`) |
| Decomp build (2,765 units) | 625 s serial | 140-184 s at 8 jobs in one container; then incremental: no-op 1.5 s, one unit 4.6 s | parallel units; a content-keyed per-unit cache | every object identical to the serial build; gate passes |
| Decomp gate | 155 s | 91 s, later about 63 s | filler assembly at 8 jobs | filler objects identical; all stages pass |
| Lane setup (asset links for a worktree) | by hand | 0.2 s for ~1,280 links | a link script | same links |
| Test output | 18 KB for the level smoke | 4 KB | one PASS/FAIL line per check, full log in a file, first failing detail on failure | exit codes and checks unchanged |

Rules and findings:

- **Per-object incremental builds from day one**, with a lane-private binary and
  object directory so parallel agents can build in one checkout:
  `make -j8 INC=1 BIN=build/<lane>/app OBJ_DIR=build/<lane>/obj all`
  (`templates/config/port/Makefile.reference`). Before committing, build the staged
  index in isolation.
- **An incremental cache key must cover everything that can change the output:** the
  source and every included file (transitively), per-file compiler directives, the
  compiler install and container image digest, the build scripts themselves, and the
  expected-side inputs; and it must re-check that the outputs on disk still hash to
  what the cache recorded. Stale objects from units that no longer exist must be
  removed (the first cold build after the cache landed dropped about 300). [Meas]
- **A gate may keep a deliberately slow clean step.** Dropping the clean re-assembly
  would save time but trade a proof for an mtime test; fine for a local quick check,
  not for the gate. [Conv]
- **Oracle quick runs are seconds; full sweeps and mutation sweeps are the long
  ones.** Put exhaustive sweeps behind a FULL switch. A "19-minute test" figure that
  circulated did not reproduce (3.5-4.6 s). Measure before optimizing a test. [Meas]
- **Workers over-parallelize.** Eight forked oracle workers used 6.1 GB for no wall
  gain over two (9.4 s to 10.2 s) on short cases; cap jobs per test and by load.
  Sharing capture images by copy-on-write mmap instead of copying 32 MiB per case is
  the next step (**not implemented**). [Meas/Est]
- **Python oracle profile:** 44 % float model, 44 % interpreter loop. A C float model
  behind the same functions and a decode cache were estimated at about 3x together
  (**not implemented**). [Est]
- **Closed-loop emulator captures are bound by round trips, then by emulation.**
  4-6 requests per tick gave about 91 ticks/s against the emulator's ~200 ceiling;
  one combined "pad + N ticks + reads" request removed the client overhead
  (1.5 to 0.14 ms per tick) but emulation dominates on a loaded host (75 to 83
  ticks/s), not the 2x hoped for. Folding a thousand scattered reads into the request
  was *slower* (the server pays per read run). [Meas] Recipes: [../emulator/](../emulator/).
- **Host load must not change results.** Capture drivers treated transport timeouts
  as "game condition not reached", recorded a pad before it was confirmed sent, and
  restored unevenly between search candidates; under load two replays of one script
  differed. Fix: transport errors are a separate exception class that fails the try;
  state is recorded only after the send returns; restore before every candidate;
  a start mismatch is a hard failure. Proof: byte-identical logs idle and under 10
  CPU hogs. [Meas]
- **The largest cost was not CPU: it was LLM context.** 86 % of input-side tokens
  were spent in turns above 200k tokens of context. Quiet output, short docs, narrow
  lane briefs and seconds-long builds are performance work
  ([../agents/model_tiers_and_costs.md](../agents/model_tiers_and_costs.md)). [Meas]

---

## 7. Threads, cores and energy (non-renderer notes)

- **[Meas] More raster workers finish sooner but use more CPU for the same frames**
  (17-54 % more); an energy-optimal worker count is a candidate setting
  (**not built**; needs a paced baseline and a power measurement).
- **[Meas] Count performance cores, not cores.** Workers on efficiency cores put the
  slowest core on the critical path when work is split equally; choose the worker
  count from the core types, give workers the game thread's QoS, and hand out work
  from a queue rather than in fixed shares
  ([render_architecture.md](render_architecture.md) section 7.3).
- **[Meas] The audio device keeps its pull cadence when muted or headless**, so
  nothing game-side depends on whether sound is audible.
- **[Meas] A busy machine distorts everything.** The same run had 0-23 ticks over the
  period on a quiet machine and 78-740 on a busy one. Record load with every run;
  prefer main-thread CPU time to wall time on a shared machine.
- **Energy** was first only CPU time over all threads at paced speed; since round 2
  (section 7b) a proxy without sudo exists. The protocol is in
  [gs_on_gpu.md](gs_on_gpu.md) section 9. **unverified** on any device other than the
  development machine; a phone build was measured only by a 3-worker proxy.

---

## 7b. Round 2 on a finished port (2026-12; M1 Pro; numbers under load, A/B interleaved)

Lessons from a second performance round after every feature was done. Evidence: port
`docs/PERFORMANCE.md` section 8 and Progress P20-P39.

1. **Re-baseline after feature work, before optimizing anything.** The largest cost was a
   regression, not a hot loop: a late feature (subtitle glyph uploads in the GS stream) made
   29 % of all frames wait for the workers and run their last packets on the game thread.
   Handing that tail to the worker that ends the frame took those frames from 14.9 to 9.0 ms
   and missed 60 Hz periods from 164-255 per scene to 0. Split per-frame timings by a feature
   flag (text on screen or not): scene means hide it.
2. **Check what a "flush because memory may have changed" actually depends on.** A flushed
   table depended on two monotone flag tables, not on memory; keeping it was provably exact
   (-1.2 ms of game thread per frame). Prove such a claim with a build flag that recomputes on
   every hit and aborts on a difference (16.9 M hits equal).
3. **Sample the longest tick, not only the mean.** One area-load tick took 1.6 s: 1.35 s was a
   loader doing one fread per 2-byte sample (37.8 M calls) plus an O(n^2) duplicate check over
   34,500 entries. Parse from a mapping with a hash table: 20 ms. Removing the freads alone
   left 700 ms: measure after each step.
4. **mmap big read-only packs** instead of malloc+fread (resident size at first frame 574 ->
   98 MiB, launch 182 -> 131 ms, same bytes); keep a heap fallback for hosts without mmap
   (library `runtime/` `em_file_map`-style mapper; generic, not copied yet).
5. **Energy without sudo on macOS:** `proc_pid_rusage` `ri_energy_nj` plus IOReport GPU energy
   sampled at 10 Hz in a paced headless run is a usable proxy; say it is a proxy. Worker count
   barely moved energy per frame (6 workers 84.5 mJ, 2 workers 80.2 mJ, both holding 59.94 Hz):
   "fewest workers that hold the period" is a ~5 % lever; the rasterizer's total work is two
   thirds of it.
6. **One software-GS worker on the caller's thread is the worst shape.** Giving the single
   worker its own thread (frame drawn beside the game thread) took 24.8 -> 18.2 ms per tick with
   identical picture hashes; 2 workers held 60 Hz where 1 could not. A "cores minus three"
   default starves 4-core hosts. Write the worker count as a pure function of (performance,
   efficiency, online) cores so a test pins every host class: the default became the fewest
   workers that hold the period with margin (3 on >= 4 performance cores; a single worker gets
   its own thread wherever a second core exists; per-pixel cost rises with the worker count,
   and ticks were already set by the game thread).
7. **Exact SIMD, byte for byte** (approved by the owner once the picture stays exact; see
   [../ps2/gs_exact.md](../ps2/gs_exact.md) section "Exact SIMD span loops"): 1.6x on the span
   loops, workers' CPU -30 %, energy per tick -18 %.
8. **A GPU model that wins in replay can lose live** (4.6 ms CPU per frame in replay, 23 ms per
   tick live, equal energy) until the frame is pipelined and packing is parallel: measure the
   live path, not the kernel ([gs_on_gpu.md](gs_on_gpu.md) section 11).
9. **Memory-mapped sound registry / pack load from memory**: a registry parsed whole from memory
   with a hash duplicate check cut a 74 MiB load from ~1.4 s; a sound registry can be built from
   memory without a second file read.
10. **Asset size (texture-level dedup).** Per-variant texture packs (area x costume) are mostly
    the same textures: deduplicate at the texture (content) level, not by 4 KiB blocks
    (1,528 MiB of catalogs held 94 MiB of distinct textures but 794 MiB of distinct blocks,
    because no texture starts on a block boundary). Do it as ONE last build step that rewrites
    every pack as a small index (the old entry verbatim plus the texels' offset in a shared
    store, the old file size, the store's relative path and an 8-byte store id), not by
    changing every exporter: earlier steps, proofs and pins stay untouched, the step reads
    either version (re-runnable), and keeping every old byte makes the exactness proof a
    byte-for-byte rebuild of each old file. Map the store once per run and check the id at each
    index load (catalog load 0.9 -> 0.27 ms warm).
11. **Before removing an "unread" output, check readers with an `open()` interposer on a RENDERED
    run**: headless no-render runs skip whole classes of reads (every world texture catalog), so a
    no-render `open()` log under-reports (see [../assets/disc_only_assets.md](../assets/disc_only_assets.md)).
12. **Process.** A shell batch that waits with `pgrep -f other.sh` matches its own launcher's
    command line and never starts: wait on a PID, or chain batches in one script.

---

## 8. Declined, deferred, or allowed only outside Original

| Item | Decision | Why |
|---|---|---|
| SIMD in the exact rasterizer loops | declined at first; **approved 2026-12-10 if the picture stays byte-exact** and done (section 7b item 7) | first round: weeks of work, medium-high risk; second round: generic vectors + a proof kit made it cheap |
| Exact GS on the GPU | approved; must stay pixel-identical; live path measured 2026-12 (about 30 % less energy than six CPU workers) | demo: 5-7x less CPU per frame, wall time worse than six workers; live: see [gs_on_gpu.md](gs_on_gpu.md) section 11 |
| Skipping or cheapening an original effect pass | Enhanced/GPU renderer only | changes the picture |
| Decoupling drawing from the tick, frame skipping | Enhanced only | the original never shows a skipped frame |
| Lower or dynamic internal resolution | Enhanced only | changes the picture |
| Fewer particles | not recommended even for Enhanced | changes content |
| A cache that would bypass an ownership check | declined | blinds a guard |
| `-O3`, LTO, CPU tuning flags | measured, not kept | no gain |

---

## 9. Checklist

- [ ] `-ffp-contract=off` in every build and test library before the first float
      comparison; no fast-math.
- [ ] Per-object incremental build, lane build directories, quiet test output.
- [ ] A timing probe in the frame loop; fixed benchmark scenes replayed from
      recordings; load recorded with each run.
- [ ] Headless unpaced by default; a raster/picture skip with fail-stop reads; a
      no-render state-check mode proven by per-frame digests.
- [ ] Diagnostics gated behind what reads them.
- [ ] Profile by scene, read the code, benchmark the emulator black-box, then have
      the ranking attacked before acting.
- [ ] For each change: the same-result proof, the measured gain, and what was left.
- [ ] A table of declined levers with reasons, so they are not re-proposed blind.

## Sources

- Port `docs/PERFORMANCE.md` (sections 1, 3-7, Progress P1-P5, P8-P10, P16, P18, P19,
  the review appendix), `Makefile` (CFLAGS comment, `INC=1` rules),
  `src/game/em_frame.c` (pacing, timing probe), `src/game/em_fast.h`, `CLAUDE.md`.
- Port `docs/PERFORMANCE.md` section 8 and Progress P20-P39 (round 2), decomp inbox lines 2026-12-10 `perf-plan`, `perf-assetsize`, `perf-gpulive`, `perf-cpugs`.
- Decomp `docs/PIPELINE_PERF.md` (sections 1-9).
- Project memory `performance-energy-principle`, `finish-line-goal`.
