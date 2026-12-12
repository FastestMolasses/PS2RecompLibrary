# An exact GS model on the GPU (compute)

Use this when you consider moving an exact software Graphics Synthesizer (GS)
rasterizer to the GPU without giving up byte-identical output: to save CPU time and
energy, to reach low-core-count machines, or to bring the faithful picture to a GPU
API where no CPU worker path exists. It records the Extermination design, the demo
that was built, what was measured, and what is still open.

Status in one line: **an experiment that works and is byte-identical on every frame
tried, cuts CPU time 5-7x, is slower in wall time than six CPU workers on an M1 Pro,
and has no energy measurement yet.** It is off by default and must stay
pixel-identical to the CPU model.

Read first: [render_architecture.md](render_architecture.md) (the CPU model, the
recorder, the parse-once span list), [../ps2/gs_exact.md](../ps2/gs_exact.md) (the
rules), [../ps2/gs_conformance_method.md](../ps2/gs_conformance_method.md).
The code: `runtime/gs/gpu/` ([../../runtime/README_GRAPHICS.md](../../runtime/README_GRAPHICS.md)).

Claim labels: **[TOOL]** host API / compiler behaviour (Metal on Apple silicon unless
said otherwise), **[MEAS]** measured on the Extermination port (M1 Pro, macOS,
headless), **[CONV]** project convention, **[DESIGN]** designed but not built.
**unverified** = nobody checked.

---

## 1. Principles

- **The reference is the CPU model, not the PS2.** The GPU path must reproduce the
  CPU model byte for byte, *including its known open items* (the residues it still
  has against the reference renderer). Same counts, not "no worse". [CONV]
- **Bit-exact means all 4 MiB of GS local memory after every frame**: fields, Z,
  render targets, textures. The presented field follows from memory. [CONV]
- **Faults stay on the CPU.** Parsing, strict-mode refusals, residency and ordering
  checks are unchanged; the GPU only replaces the pixel work. A failed GPU buffer or
  pipeline must latch a fault through the same wait call, never trigger a silent CPU
  redraw. [CONV]
- **No relaxed step.** Anything that changes a byte belongs to the non-faithful
  profile. [CONV]
- **Judge by energy and CPU time, not by "fits the tick".** If it does not save
  energy it stops. [CONV; project owner's rule]
- **The CPU model stays** as reference, fallback for unsupported states and hosts,
  and the readable specification. Rule changes land in the CPU model first.

---

## 2. Host-GPU float facts that shape everything

All [TOOL], Metal Shading Language on an M1 Pro, each measured with a probe unless a
spec section is cited.

| Fact | Evidence | Consequence |
|---|---|---|
| No 64-bit float type in MSL | MSL spec 2.1 | The model's binary64 chains (triangle STQ, triangle Z) need integer emulation |
| Fast math is the compile default; fast `a/b` differs from IEEE on about 31 % of normal quotients (up to 2 ulp); fast `sqrt` and `1/y` are off too | probe, 1e7 cases | Never keep a hardware float result |
| Even "safe" math contracts `a*b+c` inside one statement; only `#pragma METAL fp contract(off)` or an offline build with `-ffp-contract=off` stops it | probe: runtime compile with safe math fused 1,000,000 of 1,000,000 cases | Build kernels offline with strict flags *and* carry the pragma |
| Subnormal operands/results of mul, div, fma flush to zero in every math mode; there is no API to query or set rounding or denormal mode | probe; vendor forum answer | Do not rely on hardware float near zero |
| Normal add, mul and precise divide round to nearest even | probe | Usable only as an *estimate* that integer arithmetic corrects |
| 64-bit integers and emulated 128-bit division are exact | 0 mismatches in 1e7 per operation | Integer-only kernels are portable in principle |
| 64-bit integer division is slow on the GPU | probe timings | Keep per-row divides on the CPU or do them once per row |
| A float-float (double-binary32) STQ chain is **not** exact | 10,448 of 1e8 pixels differ | Refuted shortcut; do not retry |
| Hazard tracking orders dependent dispatches only on the classic command queue; the serial-dispatch documentation promises order, not memory visibility | vendor docs | Always issue an explicit buffer memory barrier between dependent dispatches |
| 64-bit atomics exist only on newer GPU families (not the M1); raster order groups exist but their ordering of buffer writes is unmeasured | feature tables | Design with one writer per pixel, no atomics, no raster-order features |
| A command buffer costs about 0.23-0.56 ms commit-to-completion | probe | Bound the number of CPU/GPU switches per frame |
| The runtime shader compile used elsewhere in the port (`options:nil`) means fast math | port source | The GS kernels must not follow that pattern |

Open, and deliberately not depended on: two probes disagreed on subnormal binary32
*add* (0 of 1,048,576 differ vs 833,203 of 833,203 flushed); different input sets,
unresolved.

---

## 3. Where the CPU model uses floats (the only hard part)

[MEAS: a grep of the rasterizer for `double`, `float`, `floorf`, `ldexp`, `frexp`]
The pixel pipeline is integer except:

- **Per pixel:** triangle Z (`floor` of a binary64 row start plus a binary64 product)
  and triangle STQ (binary64 barycentric quotients, three binary64 dot products
  rounded to binary32, then the STQ divide in binary32).
- **Per primitive / row / column:** the binary32 inverse area and binary64 Z
  gradients, the Z row start, the STQ vertex grid, sprite STQ per row and column, the
  UV sprite's sequential binary32 V accumulation, a point's STQ.

Everything else (coverage and edges, colour and fog DDAs, UV coordinates, swizzled
fetch, CLUT, wrap, bilinear, texture function, fog, alpha test, destination alpha
test, Z test, blend, dither, clamp, masks) is integer and exact on any GPU with 32-
and 64-bit integers. The "128-bit" divisions fit int64 on the GS's input widths; write
the bound per site and refuse (route to the CPU) outside it rather than wrap:

| Site | Bound from input widths (RGBA/F 8 bit, UV 14, Z 32, window X/Y differences under 2^17) |
|---|---|
| Colour/fog row start | under 2^51 |
| Colour/fog step and lane | under 2^39 |
| UV-triangle numerator | under 2^50 |

An early revision of the port's performance doc called the pixel pipeline "integer
arithmetic"; that is close but not true (the sites above). The port corrected it to
"mostly integer" in the research pass that produced this table (its commit 2f9cf6cc).

---

## 4. The exact arithmetic layer (the reusable component)

One header shared by C and the shader language, integer-only, depending on nothing
(`em_gs_gpu_fx.h`). In C it needs `<stdint.h>` and a 128-bit multiply for the high
half of a 64x64 product; in MSL `mulhi(ulong)` and `clz`. The single hardware float
(a quotient estimate) is corrected by an exact integer midpoint test, so rounding
mode, flush-to-zero and fast math cannot change a bit.

| Function | Gives exactly |
|---|---|
| `uf_unpack`, `ud_unpack64` | A binary32 / binary64 word as (sign, significand, exponent) |
| `ud_round`, `ud_add`, `ud_mul_f`, `ud_to_f32` | Round-to-nearest binary64 of a sum and of a binary64 x binary32 product; binary32 rounding of a binary64 (normal range) |
| `ud_div_int(N, Recip)` | Round-to-nearest binary64 of N / A for integers below 2^37, from a per-primitive reciprocal plus an exact remainder correction |
| `fx_chain(w0, w1, w2, s0, s1, s2)` | `(float)(w0*s0 + w1*s1 + w2*s2)` as C evaluates it in binary64 without contraction |
| `fx_stq_div(S, Q, size_log2)` | `floor(RN32(S / Q) * 2^(4 + size))`, clamped; 0 for Q not above 0 or a non-finite operand |
| `fx_zpix(zrow, zstep, k)` | `floor(RN64(zrow + RN64(k * zstep)))` clamped to 32 bits, k up to 2047 (the scissor width guarantees it) |
| `fx_cert`, `fx_ypix`, `floordiv128_recip` | The certified fixed-point path (below); present, not used by the kernel yet |

Three formulations of the triangle STQ chain [MEAS: spike, CPU and GPU, 0 differences
on every domain listed]:

| Name | Idea | GPU cost (coherent spans) |
|---|---|---|
| FX-E | Exact integer emulation of the binary64 chain with unpacked significands | 1.74-1.83 ns/pixel |
| FX-C | Certified fixed point: an int64 value per channel as row constant + k x step; a written error bound decides when the binary32 rounding is settled, FX-E handles the rest (0.01 % of realistic channels) | 0.39-0.45 ns/pixel |
| FX-P | FX-C without the per-row table | 0.87-0.93 ns/pixel |

For scale: the model's own double chain costs 8.6 ns/pixel on one CPU core.

Proof status of the layer:
- Random (1e8 CPU, 1e7 GPU), adversarial and **exhaustive slices**: all 2^32 S words
  for 10 (Q, size) pairs and all 2^32 Q words for 5 S words for the STQ divide; every
  covered triangle with area up to 256 (22.9M chains); every triangle on a 9x9
  half-pixel lattice. All 0 differences. The exhaustive slices ran on the CPU only.
- **Not proven:** FX-C's error bound is a hand-written argument, not machine-checked.
  The Z row start as a GPU unit was never tested (the demo computes it on the CPU).
  The divide's slow path never ran on the GPU. The UV-triangle division was not
  tested in its final form.
- "Fast math does not matter" holds for these integer-carried kernels only: a probe
  kernel that kept a hardware binary32 divide differed on 14 of 114,688 pixels under
  the default library.

Caller contract per triangle: the area's reciprocal record, the edge differences, and
each vertex value as a 24-bit significand, exponent, sign and class (zero / finite /
non-finite). A value with more than 24 significant bits, or a triangle whose area
needs more than 37 bits, is refused by the packer (never met on the route).

---

## 5. Architecture

### 5.1 Options considered

| Option | Verdict |
|---|---|
| A. Tile-ordered compute: a thread per pixel walks the tile's primitive list in list order | **Chosen.** Per-pixel order without atomics; deterministic; integer-only; maps to D3D12 / Vulkan compute |
| B. Render pipeline + raster order groups, exact coverage test in the fragment shader | Later experiment only: ordering of buffer writes under raster order groups unmeasured; fragment interlock uneven on Vulkan |
| C. One dispatch per primitive, or order by atomics | Rejected: thousands of dispatches, or 64-bit atomics the M1 lacks |
| D. Change the CPU model's arithmetic to something cheaper for both | Not now: changes the reference; made unnecessary by the arithmetic layer |
| E. SIMD in the CPU loops instead | Declined by the project owner (see render_architecture.md 7.4) |

### 5.2 What was built (the demo)

| Stage | Where | What |
|---|---|---|
| Parse | CPU, unchanged | The frame's span list (primitives with their draw state, CLUT snapshots, dither matrix, row ranges, written pages) and all faults |
| Pack | CPU | Walks the list once and computes, **with the CPU model's own code**, each triangle's setup, every drawn row's start (edge solve, colour and fog row starts, the binary64 Z row start) and each sprite's texel coordinate per column and per row. Bins primitives into 16x16-pixel tiles. Refuses what the kernel does not take |
| Kernel | GPU compute, one thread per pixel | Walks its tile's primitive list in list order and runs the whole fragment pipeline in integers: SCANMSK, Z test, destination alpha test, texture, texture function, fog, alpha test, blend, clamp, FBA, frame mask, the frame word, then the Z word |
| Memory | One shared buffer | The 4 MiB local memory is one buffer in shared storage (unified memory): the CPU parse, CPU spans, uploads and test reads use the same bytes with no copy; the CPU touches it only between draws |
| Dispatches | One command buffer of 5-17 dispatches per frame | A new dispatch starts where the target (frame base, width, Z base) changes, where a span samples pages the open dispatch wrote, or writes pages it sampled; an explicit buffer memory barrier separates them |
| CPU spans | In list order on the same memory | Points and lines, a span that samples pages it writes itself, 16-bit frame or Z targets |

The trick that made it exact at the first run [MEAS: no GPU mismatch ever had to be
fixed]: the packer **compiles the CPU rasterizer's source into itself under renamed
symbols**, so every setup value handed to the kernel is computed by the reference's
own functions; the kernel only repeats integer arithmetic. The float steps with no
closed form (the sequential V accumulation, the Z row start) never reach the GPU.

Differences from the paper design, and why:

| Design | Demo | Reason |
|---|---|---|
| Per-row setup cooperatively inside each tile (threadgroup memory) | Per-row setup once on the CPU | Row setup would repeat in every tile a row crosses; threadgroup memory near its limit |
| FX-C for triangle STQ | FX-E | Simpler inputs; exact immediately. FX-C is the first optimization left |
| CPU prefix + one GPU suffix per frame ("suffix rule") | Dispatch boundaries inside one command buffer; CPU spans break it | Works when few spans need the CPU (30 of 46,493 spans) |
| GPU de-swizzle of the field into the presentation texture | CPU read-out after the wait | Not built |

### 5.3 Ordering, aliasing and feedback rules

- **One writer per pixel.** A pixel's frame word and Z word are written only by the
  thread owning that pixel: no atomics, no races, results equal run to run.
- **Row anchors are the row's, never the tile's.** [MEAS: planted mutant] The colour
  and fog DDA blocks, the Z step and the STQ row constant are anchored at the row's
  first drawn pixel (clipped to the scissor), with 4-pixel blocks aligned to it. A
  tile in the middle of a row must use the whole row's start. Anchoring at the tile
  edge changes colour bytes silently.
- **A span that samples pages it writes (self-feedback) goes to the CPU**, drawn by
  one sequential model. The recorder's barriers order a read against *earlier*
  primitives, not a span against itself, and the CPU model explicitly supports a
  primitive sampling its own frame or Z. On the GPU, pixel order inside a primitive
  is undefined.
- **A sprite's sampled pages come from its real texel rectangle**, not the texture's
  whole extent. Extermination example: the depth-of-field copies sample 224 of a
  texture's 256 rows; using the extent made them look like self-feedback.
- **Aliasing.** Tile ownership is exact only if no two pixels in different tiles
  write the same 32-bit word in one dispatch. True for 32-bit targets. 16-bit targets
  put two pixels in one word: needs whole-word writes (not built; CPU). Two targets in
  one dispatch that alias the same blocks with different geometry: split or CPU. A
  primitive whose own frame and Z buffers overlap: CPU.
  Extermination example: the route is *not* alias-free (a 256x256 copy buffer and a
  128x128 render target share blocks at different buffer widths), but they are drawn
  in different segments.
- **Every wait must include the GPU part**: the frame wait, the early parse's wait
  before a CLUT load from a page the running frame draws, uploads, memory restore,
  the field read-out. The design lists six such waits; each needs a negative control.
  [DESIGN]
- **CPU workers' texture caches must be stamped with pages the GPU drew**, or a
  later CPU span samples a stale decoded copy. [DESIGN; the demo runs one CPU model
  with the cache off]
- **Failover is exact only from a snapshot.** A command buffer that fails may have
  run in part; "fall back to the CPU" needs the 4 MiB memory as it was before the
  commit, or the frame must fail-stop. The demo fail-stops. iOS refuses GPU work in
  the background, so that platform needs the snapshot or a pause. [DESIGN]
- **Open question for the CPU path too:** row bands of one self-feedback primitive
  run concurrently, and the random sweeps draw bands in lockstep, which hides such a
  race. No check exists in the recorder. Not claimed as a bug; **unverified**.

---

## 6. How it is proven

Built [MEAS]:
- **Frame stream dumps + replay.** The game dumps every Nth frame's recorded stream
  with the memory before and after (disc-derived: ignored build folder only). A
  replay tool draws each frame on the GPU and on the CPU model and compares all
  4 MiB three ways: GPU = CPU model = the memory the live game had. A bisect mode
  finds the first differing primitive.
- **Negative controls in the kernel** (compile-time mutants): a bilinear weight bit,
  colour blocks anchored at the row's start instead of x mod 4, GEQUAL as GREATER, a
  tile's list walked backwards: each reported on 63-64 of 66 frames. A fifth (GREATER
  as GEQUAL) was **not** caught: no dumped frame uses that Z test, so that path is
  unproven. A mutant that survives names a coverage hole.
- **A live switch** drawing real frames through the GPU, with the same dumps equal.

Designed, not built [DESIGN] (the bar for calling the path proven):
1. The conformance tests through the GPU with the same open counts value for value.
2. The random whole-memory differential with a GPU arm (CPU 1 band = CPU N bands =
   GPU) and planted kernel mutants per stage.
3. A dual-run developer mode: every live frame drawn by both, full compare, stop and
   dump on the first difference; run under the level smokes.
4. The captured original passes (whole-memory captures) through the GPU.
5. A permanent arithmetic test: every formulation against the copied model
   expressions; the exhaustive slices **on the GPU too** (the CPU slices prove the
   algorithm as the C compiler built it, not as the shader compiler did); a forced
   slow path; the C build under the undefined-behaviour sanitizer; a lint failing the
   build if a kernel uses `float`/`half` outside the one corrected estimate.
6. A start-up self-test on each device (fixed vectors + a few packets against the
   CPU model); on failure the GPU path is disabled. Covers untested drivers.

What is not claimed: random testing is not a proof; the exhaustive slices are proofs
on their slice only.

---

## 7. Measured results (the demo)

[MEAS] M1 Pro, headless; frames dumped from two play-throughs (first level; late
areas including a boss fight).

Exactness:

| Frames | Identical (all 4 MiB) | Spans left to the CPU |
|---|---|---|
| 34 late-game frames | 34 | 27 of 30,836 |
| 24 first-level frames (boot, title, level, UI pages) | 24 | 3 of 15,657 |
| The same 24, drawn live by the GPU switch | 24 | 3 of 15,657; the recorded take played to its end, no fault |

Not covered by those frames: the conformance set, the random sweep, UV triangles in
volume, 16-bit targets, a frame with a CLUT load from its own spans, a movie.

Cost per frame (ms, means):

| | Late areas | First level |
|---|---|---|
| CPU model, live: all workers' CPU | 33.2 | 24.3 |
| CPU model, one thread drawing the list | 24.1 | 18.4 |
| Parse (both paths) | 3.0 | 1.8 |
| GPU path: host CPU (pack, upload, encode, driver, CPU spans) | 5.0 | 3.3 |
| GPU path: GPU busy | 8.8 | 7.5 |
| GPU path: wall, pack to completion | 17.3 | 13.2 |
| Command buffers per frame (mean, max) | 1.6, 6 | 1.1, 2 |
| Per-frame GPU buffers, MiB (mean, max) | 5.8, 9.3 | 4.1, 6.3 |

Reading:
- **CPU time falls 5-7x** (live: 24.3 to 4.6 ms per frame of GS worker CPU, 81 %
  less; driver threads not in that figure).
- **GPU busy is about half a 16.7 ms tick** for 0.8-1.25 million drawn pixels, far
  above the spike's coherent-span floor. Cost probes (inexact kernel variants,
  measurement only): without the triangle STQ chain 6.2 of 9.6 ms; without the
  texture sample 5.2 of 9.6 ms. FX-E and the swizzled texel fetch are the two costs.
- **Wall time is worse than the CPU path** (six workers: busiest worker 3.7-5.1 ms).
  The frame fits a tick with no margin; the pack is serial.
- **Energy is not measured.** CPU seconds fall, the GPU is busy half the time;
  whether that nets a saving needs the protocol in section 9.
- **RAM:** the shared 4 MiB plus 2-9 MiB of per-frame buffers, against up to
  10.2 MiB of decoded texture copies *per CPU worker*.
- A tile holds 3.7 primitives on average; 8x8 tiles measured the same as 16x16.
- Frame shape for sizing: 610-796 spans per frame on average (max 2,353), 10-12
  segments, about 10,700-13,400 primitives (max 23,400).

---

## 8. What a general GPU GS still needs

The frame architecture leans on properties Extermination has and many PS2 games do
not [MEAS for Extermination; **unverified** elsewhere]:

| Property relied on | A game without it needs |
|---|---|
| No transfer (texture upload) inside a recorded frame; uploads only during loads | Transfers as ordered GPU operations |
| No CLUT load from the frame's own drawing on the route | A GPU CLUT-load kernel at that point, or a mid-frame wait |
| Self-feedback spans and same-segment target aliases are rare (1 span in 46,493) | GPU handling instead of CPU routing, or the CPU/GPU switch cost explodes |
| Only 32-bit colour and 24/32-bit Z targets on the route | Whole-word writes for 16-bit targets |
| Points and lines are rare | Kernels for them (each is a command-buffer break today) |

Left for a full live path: the energy gate; FX-C in place of FX-E; texel addresses
through separable tables or a GPU-made linear copy; early rejection by a per-tile row
mask; packing straight into the shared buffers, in parallel or during the early
parse; GPU de-swizzle for presentation; pipelining (the live switch runs one worker
that parses, packs, commits and waits; the early parse is off); the proof set of
section 6; failure snapshots; every non-Metal backend.

### Portability to D3D12 and Vulkan [DESIGN, **unverified** on any device]

- Compute only, integer only: no dependence on rounding modes, denormals,
  contraction, raster order or fragment interlock.
- 64-bit integers in shaders are optional features on both APIs (Vulkan
  `shaderInt64`; D3D12 `Int64ShaderOps`, Shader Model 6.0+); without them a 32x32
  emulation path or the CPU model.
- No 64-bit `mulhi` intrinsic in HLSL / GLSL: build it from 32-bit pieces (cost
  unmeasured).
- Discrete GPUs have no unified memory: uploads and CPU spans need explicit copies of
  the touched blocks or the whole 4 MiB.
- Barriers become UAV barriers / pipeline barriers between dispatches.
- One kernel source: keep the arithmetic header compilable as C (the CPU test runs
  it) and add a macro layer for HLSL.
- No effort estimate is recorded: an earlier "3-6 weeks per API" had no basis and
  was withdrawn.

Weak GPUs: 64-bit integer shader math is slow or missing on old integrated GPUs and
the kernel is long and branchy. The CPU model stays the default; a machine turns the
GPU path on only if it passes the self-test and wins the measurement. The case it is
most worth finishing for is a two-core machine with a compute-capable GPU, where the
CPU path ran at 49-78 % speed.

---

## 9. Energy and time measurement protocol

Meters that worked without privileges [TOOL: macOS on Apple silicon, MEAS]:

| Meter | Status |
|---|---|
| Per-process CPU energy from the process resource-usage call (`ri_energy_nj`) | Works; it is the kernel's estimate, not a meter, and excludes DRAM |
| System GPU energy from the IOReport "GPU Energy" channel | Works (idle 0.45-0.91 W); includes the window server's GPU use |
| Command-buffer GPU start/end times | Works: GPU busy time |
| Per-process GPU time from the kernel; IOReport CPU energy without root | Read 0 |
| `powermetrics` | Needs sudo: cross-check only |

Trap: resource-usage times on Apple silicon are mach ticks, not nanoseconds; a probe
that scaled them as nanoseconds read 0.012 s for a 1 s spin. Convert with the mach
timebase.

Protocol [DESIGN; no run made]:
1. **Paced, not uncapped.** Run the game at its own field rate; uncapped runs measure
   work, not energy.
2. Fixed scenes, at least 60 s each; a replayer looping dumped frames removes the
   game thread from the measurement.
3. Quiet gate (70 % idle), same display state, arms interleaved A B B A.
4. Report per tick: process CPU energy, system GPU energy, their sum, CPU-ms over all
   threads, GPU-busy ms, ticks over the period.
5. Compare arms on **raw totals** (the GPU path changes how long the GPU stays
   awake, so subtracting a fixed idle baseline biases it). Noise = the difference
   between the two A arms; a saving passes when it exceeds twice the noise in each of
   two sets.
6. First compare the CPU path against itself at different worker counts: more workers
   cost 17-54 % more CPU for the same bytes, so the default count may not be the
   energy-optimal one.

Break-even arithmetic (not measured; the only receipt for a spinning core is 0.84 W
at a low clock, 3.6 W per busy core on a loaded machine; full-load GPU power of about
16 W was reported without a saved receipt): the GPU wins only if its busy time stays
under roughly 0.8-4.3 ms per frame in the lighter scenes. The demo's 7.5-8.8 ms is
above that range at full-load power; its bursts may have run at a lower, more
efficient clock state (**unverified**), which is why the energy gate is still open
rather than failed.

Stop rules [CONV]: stop if the cheapest regular class (a full-screen feedback pass)
does not save energy; stop on any exactness difference that cannot be fixed without
changing the CPU model's output; stop on unexplained run-to-run differences; stop if
the fixed per-frame overhead alone outweighs the saving.

---

## 10. Pitfalls

- Compiling GS kernels at run time with default options (fast math).
- Trusting a serial dispatch to order memory: add the barrier.
- Anchoring interpolator state at the tile instead of the row.
- Treating a texture's whole extent as sampled (false self-feedback).
- Declaring "exact" from random tests: add exhaustive slices and mutants, and run
  them through the shader compiler, not only the C compiler.
- Letting the GPU be its own reference: every comparison is against the CPU model.
- Silent fallback after a failed command buffer.
- Estimating effort from the spike: coherent 1e7-pixel spans are a floor for the
  arithmetic, not a frame cost (0.4 ns/pixel in the spike, about 7-9 ns per drawn
  pixel in real frames).
- Planning by state class alone: with 600-800 spans a frame, a per-state router
  would switch between CPU and GPU hundreds of times; route by dispatch boundaries or
  a suffix.
- The original design's time plan (4-7 months for the Metal stages, 7 months the
  expected case) was written before the demo; the demo took a different, shorter
  route by keeping all setup on the CPU. Re-estimate from actuals at each gate.

---

## 11. The live path and its measured energy (2026-12; M1 Pro, paced 59.94 Hz, numbers under load, A/B interleaved)

Evidence: port `docs/PERFORMANCE.md` P30-P32, `docs/GS_GPU_DESIGN.md` 18.8.

1. **Step sequential float sums on the CPU, not in the shader.** When the reference steps an
   attribute as a sequential float sum (S, T, Q or Z along a row), do not emulate that sum per
   pixel on the GPU: step it on the CPU with the CPU model's own code and hand the kernel the
   stepped words (4-12 bytes a pixel). Keep in the kernel only what has an integer closed form
   (the divide, colour blocks, the fragment pipeline). Every frame was byte-identical on the
   first run and the kernel lost its two per-pixel loops.
2. **After any change to the CPU model's rules, check how much the GPU path still takes.** A
   rule change had silently routed every textured triangle back to one CPU thread; the "GPU
   path" was judged slow for a week of decisions. Print the spans-on-CPU count in every
   measurement.
3. **Pipelining around read-backs needs no new sync** if every game-side memory access already
   waits for "the running frame": list them once (field readout, store image, uploads, CLUT
   loads, direct frames) and make the GPU command buffer's completion the end of that frame.
4. **A prepare-ahead step on another thread must claim its buffer under a lock.** "The worker is
   past that stage by now" held for 22,000 frames and then deadlocked.
5. **A replay win is not a live win:** 4.6 ms of CPU per frame in replay became 23 ms per tick
   live with the same energy as the CPU path until the frame was pipelined and the packing
   parallelised.
6. **Measured result (paced):** process 43 mJ per tick on the GPU path against 83 with six CPU
   workers, the system GPU up 0.85 W (14 mJ a tick): about 30 % less in all. Energy meters are
   a proxy (section 9). Planted-mutant kernels (one bit of Q, one group, Z + 1) are the test of
   the frame comparison itself.

---

## Sources

Port repo (`extermination-port` @ aaa50ba1):
- `docs/GS_GPU_DESIGN.md` (sections 1-18 and the adversarial review notes)
- `src/gs/gpu/em_gs_gpu_fx.h`, `em_gs_gpu_types.h`, `em_gs_gpu_kern.metal`,
  `em_gs_gpu_pack.{c,h}`, `em_gs_gpu_model.h`, `em_gs_gpu.{m,h}`, `em_gs_gpu_live.m`
- `tools/test_gs_gpu.py`, the `gs-gpu-replay` / `test-gs-gpu` rules of `Makefile`
- `docs/PERFORMANCE.md` (section 4 "L1"/"L2", P16), `docs/STARTUP.md` (the
  `EM_GS_GPU` and `EM_GS_STREAM_DIR` switches)

Inbox 2026-12-10 `perf-gpulive`. Project memory: `performance-energy-principle.md`, `finish-line-goal.md`.

The research receipts the design cites (`build/l2_explore_1017/`, `build/gpugs/logs/`)
are git-ignored scratch in the port repo and were not read for this doc; numbers are
as the design doc records them.
