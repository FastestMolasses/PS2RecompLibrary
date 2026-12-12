# GS conformance method: measuring a reference GS and pinning a rasterizer to it

Use this when you are about to write (or change) a software GS rasterizer that must be
pixel-identical to the original's framebuffer, when you need pixel references of the
original game, or when two emulator builds give different pictures and you must find
out why. It covers how references are captured, how a rule is isolated and measured,
how the model is pinned, and how captures of real frames are paired.

The rules that this method produced are in [gs_exact.md](gs_exact.md). The tools are in
[tools/gs](../../tools/gs/README.md). Emulator launch, run-lock and capture recipes are
in [knowledge/emulator](../emulator/); field and presentation rules in
[display_and_fields.md](display_and_fields.md).

Claim labels used below: **HW** = PS2 hardware fact, **TOOL** = emulator behaviour (the
build is named), **CONV** = project convention, **unverified** = not measured.

## 1. Ground rules

- **The reference is an emulator's software renderer, not a GS.** (CONV) Every rule
  measured this way is "what PCSX2's software renderer does". Nothing here establishes
  bit equality with real hardware; say so wherever a rule is written down. Some measured
  behaviour is clearly reference-specific (section 3.6, the "span" decision).
- **Clean room.** (CONV) No emulator source is opened for GS behaviour. Candidate
  models come from register/field layouts, the documented pixel-pipeline formulas and
  generic rasterization conventions. A candidate becomes a rule only where it reproduces
  **every** recorded pixel it covers.
- **Only designed inputs in the conformance sets.** (CONV) Packets are built from fixed
  seeds; nothing disc-derived goes in. The captures themselves are still local-only:
  a snapshot holds all 4 MiB of GS memory, including whatever the game left there.
- **A label is not evidence.** A rule that rests on documentation or analogy is marked
  "Doc", the model refuses that feature in strict mode (section 4.2), and a later probe
  measures it. Extermination example: a review found four such rules (points modelled as
  undithered, span boundaries "by the same rule", the CLD 4/5 compare, the PACKED/REGLIST
  paths); one probe set measured them all, and the model was wrong on two (points are
  dithered; two PACKED vertex descriptors use another layout than the model read).

## 2. Capture sources

| Source | What you get | Use for | Label |
|---|---|---|---|
| Save state taken under the **software renderer**; its GS freeze | all 4 MiB of local memory + GS registers | conformance batches; any "what is in VRAM now" question | TOOL (PCSX2 2.6.3 and 2.9.x) |
| Direct GS memory read through a debugging build (`gs_vram`), plus the displayed field and privileged registers (`gs_field`) | the same memory without a save | per-tick frame references | TOOL (the project's fork of 2.9.114) |
| GS dump (`.gs`): initial GS state + every GIF transfer + vsync marks | the exact GS input stream of N fields | replaying one stream on several renderer builds; per-primitive forensics; texture pairing | TOOL (PCSX2 GS dump format) |
| Host screenshot / presented frame | the emulator's presentation (scaled, deinterlaced, filtered) | never as a pixel reference | TOOL |

Rules:

- **Use the software renderer for every pixel reference.** (TOOL, PCSX2 2.6.3: measured)
  With a hardware renderer the drawn pixels are not in the save state's GS memory: route
  snapshots saved under Metal held no GS pixels, only their host screenshot showed the
  frame.
- **The renderer does not change game state.** (TOOL, fork: a recorded take replayed
  under renderer 13 and 17 gave four exact replays with the same EE RAM hash.) Record
  gameplay under any renderer; replay it under the software renderer to capture pixels.
- **Stock emulator: switch the renderer by hand, around the capture job only, and prove
  you restored it.** (CONV; `[EmuCore/GS] Renderer`, 13 = software, 17 = Metal: TOOL,
  PCSX2 2.6.3 on macOS.) With the emulator stopped: copy the live ini, play-time file and
  memory cards with their sha256; change that one line; verify the diff shows only that
  line; capture; stop; change it back; diff again. Expected noise: the emulator rewrites
  a window-geometry / header-state key and the play-time counter on exit. The capture
  tool refuses to start unless the live ini says software.
- **Better: a session that launches with its own scratch configuration** (software
  renderer, hidden, no user file touched). Then no ini procedure exists at all. This is
  what the debugging fork's session does.
- **Decode local memory yourself; never the emulator's presented picture.** Upstream
  presentation changes (anti-blur, CRTC offsets, deinterlacing, background colour) move
  the presented picture between versions and never touch local memory (TOOL: 9 upstream
  commits of that class changed no local-memory byte on the measured stream).
- **Run VU1 on the EE thread for captures.** (TOOL, fork of 2.9.114: measured) With
  multi-threaded VU1, two runs with identical EE state differed in GS memory at a loop
  top; EE state was the same either way.
- **A direct read equals a save state at the same stop.** (TOOL, fork: 1,268 of 1,268
  captures.) Both flush the GS first. So per-tick references do not need a save per tick.
- **The freeze layout is a container fact, not GS behaviour.** (TOOL, PCSX2 save-state
  format v9) header 425 bytes, 4 MiB local memory, 84 trailing bytes
  (`tools/gs/gs_layout.py`). Re-validate on a new build by decoding a known upload. Cost
  of trusting `len - 4 MiB`: every palette read was 84 bytes (21 entries) off until a
  known texture was anchored byte for byte.

## 3. The designed-packet harness

`tools/gs/gs_conformance.py` + `gs_conformance_suite.py` + `gs_conformance_analyse.py`.

### 3.1 Getting a designed GIF packet drawn inside a running game

No emulator change and no GS dump replayer is needed; debugger commands suffice.

1. **Load a state with the game in its normal main loop; stop where the GS is yours.**
   Run to the main loop's vsync-wait start, then to the vsync interrupt handler's entry.
   Verify for your game that nothing reaches the GS from there to the next loop top
   (the last writes of a frame can land *after* the wait starts, so the wait start
   alone is too early: measured on Extermination).
2. **A debugger memory write does not start DMA.** (TOOL, PCSX2 2.6.3 DebugServer:
   measured) Writing D2_QWC / D2_MADR / D2_CHCR through the debugger left all three
   unchanged on read-back and nothing was drawn.
3. **So the EE does it.** A 16-instruction routine of our own in free EE RAM sets
   D2_QWC = 0, D2_TADR = the tag list, D2_CHCR = 0x105 (from memory, source chain, STR),
   polls D2_CHCR until STR clears and stops on a breakpoint. Enter it with `set_pc`;
   afterwards restore the PC and the four GPRs it used and assert all 32 GPRs are back.
   - Keep the routine's words constant across batches and read the tag-list address from
     a data word beside it, so a rewrite never meets a stale recompiled block.
   - The tag list is REF tags ending in REFE; packets and tags go in RAM that is zero in
     every capture of the game.
4. **Evidence per batch** (kept in `kick.json`): CHCR has STR clear, QWC is 0, MADR is at
   the packet end; and a **fence**, a small sprite with a known word into a reserved
   page as the last thing in the packet, proves the whole packet was processed.
5. **Snapshot, keep only the GS freeze**, decode, let the game run on. The game's next
   frame draws with whatever state the batch left; that is harmless because every test
   resets all state (3.2).

Cost: about 1 s of host time per batch including breakpoint round trips, plus the
emulator start (Extermination: 252 tests in 7 batches, later 906 tests in 30).

### 3.2 Every test is self-contained

- Its own colour buffer, and its own Z buffer when Z is read back (pages allocated per
  test; textures and CLUTs in a separate page range).
- It writes the **whole** state first: XYOFFSET, SCISSOR, PRMODECONT, COLCLAMP, DTHE,
  DIMX, PABE, FBA, SCANMSK, TEXA, FOGCOL, FOG, ALPHA, TEX1, CLAMP, TEST, ZBUF.
- It pre-fills its Z buffer **through a CT32 view of the same pages**, so even the byte
  a 24-bit Z format never writes holds a known value (this is how "Z24 never writes the
  top byte" was measured). Then it clears its colour buffer.
- Its inputs are stored as data, not only as packet bytes: every register write in
  order, every upload with its sha256, every primitive with its vertex attributes
  (`batch.json`), the uploaded arrays (`inputs.npz`), the exact packet (`packet.bin`).
  The analysis and the model's test both read these; nobody re-derives an input.

### 3.3 Measure the memory layout first

The first batch uploads index values (pixel = its own linear index) in each format and
reads the raw pages back. That yields the swizzle permutation per format as a
**measurement**; all later decoding goes through the measured maps, and the documented
tables are checked against them (equal for CT32 and Z32; Z uses the CT32 block order
XOR 24; a multi-page buffer is row-major in pages). A drawn-sprite check through the
maps closes the loop. The model's own address tables are later compared with the same
measured maps (4.1), so a layout bug cannot hide behind a matching decode.

### 3.4 Design patterns that make a capture decide a question

| Pattern | What it shows | Example |
|---|---|---|
| **Coverage ids**: each primitive draws one colour bit through an additive blend (Cs*0x80>>7 + Cd) | exactly which primitives covered each pixel, overlaps included | fill rules, shared edges, scissor |
| **Coverage count**: every primitive adds 1 | watertightness of meshes, strips, fans (every inside pixel = 1) | jittered 72-triangle meshes |
| **Exact gradients**: two vertices 1024 px apart whose attribute differs by 2k, so the per-pixel step k/512 is exact | the row's start value to 1/512, with no stepping error of its own | colour, fog weight, Z row starts |
| **Address textures**: texel (u, v) holds its own coordinates in R, G (16x16, or 1024x1 for one axis) | the texel index and the 1/16 filter weight each pixel actually used | bilinear rounding, the perspective divide |
| **Attribute through a known function**: fog weight seen through FOGCOL 255/0, colour through a constant 0xFF texture | an internal value at more than 8-bit precision | texture function and fog at the interpolator's precision |
| **One feature changed per test** against a control | which state takes part in a decision | which register writes end a span |
| **All vertex orders / corner orders** of the same primitive | order independence, or which vertex supplies a flat attribute | flat colour, sprite Z and Q |
| **Boundary sweeps** in 1/16 steps across a suspected threshold | the threshold and its tie rule | line diamond boundaries, the scissor edge |
| **Inner scissor inside a larger buffer** | pixels just outside the scissor are observable and must stay clear | the half-pixel scissor edge |
| **Columns of one-pixel sprites** each with a different input value | a whole function table in one test | fog for 64 F values, alpha test around AREF, Z test around the clear value |
| **The game's own state as a composite** | whether the isolated rules compose | Extermination's "level class": fogged Gouraud perspective strip, T8+CLUT, MODULATE, alpha test, Z test |

Random inputs use fixed seeds and 1/16 positions, with deliberately included special
cases (zero area, zero length, half and quarter pixels, slivers 1/16 px wide, values
beyond the format).

### 3.5 Analysis: candidates, scores, exactness

- Write every plausible candidate as code and score **all** of them against all covered
  pixels; record the losers with their scores. A rule is "measured" only at 100 %.
  Extermination example: triangles, exact top-left rule 0 mismatches over 38,809 pixels;
  the other 23 candidates (sample offsets x tie rules) miss 564 to 4,959.
- **A 99.88 % model is an open item, not a rule.** The misses are the information: where
  they lie (near integers, growing over long spans) designs the next probe. The colour
  interpolation went from "floor of the exact barycentric value" (99.88 %) to an exact
  fixed-point row-start-and-block-step rule only after an exact-gradient probe. A
  composite that reaches 52 % while each part reaches ~100 % says the parts exchange
  values at a higher precision than you modelled.
- Record corrections explicitly. The first analysis contradicted a formula two port
  docs already stated for fog ((F*C + (255-F)*FOGCOL) >> 8 matched 1,040 of 4,096; the
  256-complement form matched all): measurement outranks an earlier document.
- Keep exact counts for what stays open ("1,874 colour and 16,569 Z values in 203 of 906
  tests"), so progress and regressions are numbers.

### 3.6 Reference-specific behaviour: say it is one

Some of what the reference does is not a GS property. Extermination example (TOOL,
PCSX2 2.6.3 = fork 2.9.114, software renderer): perspective texture coordinates are
snapped to a per-vertex grid only when every vertex of the whole run of queued
primitives has the same Z, and a list of register writes ends that run. A probe changed
one thing per test to find the deciding state and the run boundaries. The model
reproduces it because the reference is the oracle; the doc labels it "behaviour of the
reference". When such behaviour depends on a boundary nobody measured, the model counts
a fault instead of guessing silently (4.2).

### 3.7 Prove a probe can decide before you capture it

Before capturing, run the **model** on every probe packet in each hypothesis (for a
boundary question: as is, forced to end the run, forced not to) and require the
predictions to differ in pixels. A test whose variants predict the same picture decides
nothing and is redesigned. Model-only marker registers do the forcing; they are never
in a captured packet (`gs_conformance_probe8.py discriminate`). Extermination example:
every boundary test differed by 19 to 49 values between the hypotheses before the
emulator ran.

### 3.8 Hold-out sets

After a rule is written down from probes, capture a **new** probe designed afterwards
(random cases of every kind plus cases found by search where two candidate orderings
of the arithmetic differ) and require the rule to predict every pixel. Extermination
example: the sprite column rule was fitted on three probes and confirmed on a held-out
fourth (55,000 columns, all predicted); the row rule's hold-out included sprites found
by search where two sum orders differ (the other orders left 512 and 72 pixels off).
A rule fitted and tested on the same data has only been fitted.

### 3.9 Repeatability

- Repeat the whole suite in a separate session on different game frames: identical
  packets and identical decoded arrays (293 of 293 arrays).
- Re-capture on every emulator build you adopt (section 6): 906 of 906 tests bit-exact
  between 2.6.3 and the fork, colour and Z.

## 4. Pinning the model

### 4.1 The model's conformance test

`tools/gs/test_gs_raster_reference.py` (the port side):

- The **same `packet.bin`** goes through the C rasterizer from zeroed local memory; the
  result is compared with the capture's local memory test by test, through the measured
  maps (colour and Z), plus every uploaded rectangle and the fence page.
- The drawing path's address tables are compared with the measured maps over several
  buffer shapes (including widths and pages the tests never used).
- **Open residue is pinned by exact count** per test (`OPEN`: colour words, Z words). A
  count that changes in either direction fails, so every improvement or regression must
  be recorded in the same change.
- A Z16 buffer shorter than its page is compared only where the test drew (its clear
  cannot reach the rest of the page): know what your reset actually covers.
- Parallel paths must be equal to the serial one: the same packets through row bands in
  lockstep must leave exactly the same memory and drawn-pixel total.
- Runs in a few seconds (Extermination: 906 tests in 30 batches), so it runs on every change.

### 4.2 Strict mode: refuse what was never measured

The model has a strict mode that draws nothing for a primitive needing a feature no
capture has settled (unmeasured formats, mipmapping, AA1, unmeasured transfer
directions, ...), counts it and names the reason; the faithful profile runs strict and
fails the scene on any refusal. Two consequences for method:

- The conformance packets must pass strict mode with **no** refusal: a refusal there
  means the model's own list of "measured" is wrong.
- A census of what the game really uses (section 6.3) tells you which features need
  probes at all. In 112 dumped first-level fields Extermination never set AA1,
  mipmapping, CSM2 or local-to-local transfers, so those stayed refused rather than
  guessed.

Test strict mode itself with synthetic packets that must be refused strictly and draw
in the permissive mode, plus controls that must draw in both.

### 4.3 Live-list replay: a whole frame's GS input as a test

Designed primitives cannot enumerate what a real frame combines. So for chosen frames:

1. Capture GS memory **before and after** one display list of the original (the fork
   can cut the DMA chain at a list's boundaries; a second run with the list's first tag
   made END gives the "before"), plus the EE image the list is walked from and the
   register values the previous list left.
2. Walk the original's list out of the EE image (DMA tags, VIF codes, GIF data), send it
   through the model from the "before" memory, and require **every word of the 4 MiB**
   to equal the "after" memory, in strict mode.

Extermination example: a status page whose background layer left 7, 222 and 709 words
off under the then-current sprite rule; that residue, found only by a live list, led to
the column and row probes of 3.8.

### 4.4 Port-side reference tests (the shared pattern)

Each test binds one mechanism to one oracle and compares exhaustively:

| Mechanism | Oracle | Compared |
|---|---|---|
| Rasterizer rules | conformance captures | local memory per test, exact residue counts |
| A whole pass or list | live-list capture (before/after memory) | all 4 MiB, drawn buffers, untouched buffers |
| Fog / blend arithmetic in a GPU shader | the conformance capture of the isolated rule | every pixel, for the CPU mirror and the shader |
| GS register blocks the game's boot builds | the original function executed over captured RAM | every byte, with the known stale bits asserted |
| Texture residency / uploads | a replay of the original upload sequence from the disc | every uploaded block, and that no other block is resident |
| Translated VU1 programs | an interpreter executing the original microcode words | kick address, kicked GIF bytes, data memory (see [vu1_and_packets.md](vu1_and_packets.md)) |
| GPU rasterizer | the CPU rasterizer on recorded frame streams | all 4 MiB per frame; planted wrong rules must be reported |

Common rules: quick mode in seconds with a fixed-seed sample, an exhaustive mode behind
a switch; skip with a clear message when the local captures are absent; kill mutants
(revert a rule, shift a mark, change a constant) to prove the test can fail.

## 5. Frames of the real game: pairing captures

Equal tick numbers are not enough. Two captures (original vs original, or original vs
port) are comparable only when all four hold:

1. **Same tick** (game state). Align by the game's own counters and check state words,
   including the random-number state, not by wall time or frame count.
2. **Same field phase**: the same vertical half-line offset (the game draws alternate
   fields half a line apart). Otherwise every edge and vertical gradient moves:
   1,161 to 100,812 differing pixels per frame, correlated with the vertical gradient.
3. **Each run's own drawing buffer is decoded** (the FRAME of that run's GS state, or
   the buffer the display is *not* showing). Decoding the other run's buffer number
   shows the neighbouring tick; differences then follow horizontal edges in pans.
4. **The field was complete at the capture point.** Check the DMA channel state: the
   next field's chain should be active at its head, not finished. A capture taken with
   the chain already finished held the *next* tick's scene with the late 2D writes
   (letterbox, fade) missing.

Why phase is not game state (Extermination example, generalizes to any double-buffered
interlaced game): the buffer follows the main-loop iteration count, the half line
follows the vsync count; any extra iteration or vsync before the compared point (a load
that takes a different number of iterations, a movie skipped on a host-timed poll)
flips one or both with the game state unchanged. Details: [display_and_fields.md](display_and_fields.md).

Practice:

- **Record per capture**: the game's frame index and field words, the drawing FRAME and
  XYOFFSET, the display registers, the DMA channel state, the random-number state.
- **Which stop holds the frame** is a property of the game's pipeline; measure it once
  and let the comparison tool report the best alignment over neighbouring stops and
  buffers instead of assuming (`compare_gs_frame.py`). Extermination: the list built in
  iteration R is drawn in R+1 and whole at loop top R+2.
- **Like for like.** If the port draws a point on the other phase than the reference
  (it runs loads at host speed), record the *same game state on the port's phase* as a
  sibling reference set instead of comparing across phases. A boot variant (inputs
  delayed by a few ticks) reaches the same state with a different iteration/vsync
  parity; replaying the canonical inputs open loop from it and checking every row
  against the canonical row proves it is the same game (`fb2_phase_refs.py`).
- **The buffer address alone changes no pixel** (measured: same tick and half line drawn
  into either buffer is bit-exact), so a same-half-line reference in the other buffer
  is valid.
- **Random effects need no masking once phase and tick match**: with the random-number
  state equal, snow and other random sprites reproduced exactly.
- **Timing measured in iterations or vsyncs is emulator-version specific** (load
  lengths differed by 4 to 5 iterations between builds). Never treat it as a fact about
  the game; press inputs at fixed emulated vsyncs or record the phase and pair by it.

Case study (TOOL, fork vs 2.6.3): a route replay with per-tick state equal showed 82
identical and 1,091 different frames. Cause: frame and field phase, not rendering. With
phase matched: 1,152 of 1,173 identical; 13 of the rest were a 4-tick longer load
(different moments of a fade), 8 were the one renderer difference of section 6.
Cost: a full investigation lane; the first reading was "the new build renders
differently".

## 6. Diagnosing a difference between emulator builds

Do these in order; each step removes a class of cause.

### 6.1 Same GS input, both builds

Replay identical GS input through both renderers and compare all 4 MiB.

- **Conformance batches as GS dumps.** Each batch's packet becomes a dump whose initial
  state is a live capture's freeze with local memory filled with 0xA5 in one copy and
  0x5A in the other. Bytes equal in both fills are the bytes the batch wrote; compare
  those between builds. (Extermination: 30 of 30 batches identical, 40 MB written.)
- **Validate the method first**: the old build's replayer must reproduce the old
  build's own live captures (30 of 30).
- **The game's own stream**: dump fields from the live game in several kinds of scene,
  replay on both builds (100 fields identical; one stretch differed by 15 to 18 bytes
  per field).
- Tooling note: a headless dump replayer built from each version with one scratch-only
  change (write local memory after each field) is a separate GPL tool; keep it out of
  the port and describe the change in words.

### 6.2 Localize, then bisect

Find where the differing bytes are (which buffer, rows, pixels) and which primitives
draw there (`gs_dump_prims.py --pixel`). Then bisect the upstream commits that touch GS
code with the dump as the test. Extermination: 9 replayer builds over 432 commits found
one commit, an early scissor/bounding-box rejection whose rectangle grew by half a
pixel; restoring only that rectangle made all 112 dumped fields identical again.

### 6.3 Census: why the other upstream changes do not matter

Walk every GIF tag and register write of the dumps and tabulate what the game uses
(primitive kinds, PRIM flags, texture formats, CLUT modes, filters, wrap modes, alpha
tests, Z formats and tests, blend settings, transfer directions, render targets). Then
each upstream change class can be dismissed with a reason ("the game never sets AA1",
"draw buffering is an off-by-default option", "local-to-local fixes: the game uses
none") rather than by hope. The census also scopes the rasterizer (4.2).

### 6.4 Turn the difference into a probe, then decide

- No designed test had placed a primitive where the builds differ (the suite passed on
  both). Add one that does: sweep the distance of the first vertex past each scissor
  edge in 1/16 steps for lines and points, plus the game's own failing shape
  (`gs_conformance_probe9.py`). Capture on both builds; the report lists per test the
  lit pixels and the other build's differences.
- **Decide which build is the reference and record it.** Here: the newer build (it has
  no whole-primitive rejection inside the half-pixel band, only the per-pixel scissor;
  "probably closer to hardware" is an inference, **unverified**). The model follows
  it; the older build's capture is kept as *evidence* that the test discriminates, and
  the model's test requires the model to differ from the old build in exactly the tests
  where the new build does.

### 6.5 Legacy captures are references of the run that made them

A re-run of the old build with a few extra per-tick reads and saves matched the old
references in only 26 of 1,174 captures (it caught the drawing buffer one tick ahead),
with identical game state. The cause was not traced (**unverified**; that build ran
VU1 on its own thread). Lesson: a capture pipeline is trustworthy only if repeated runs
agree; the newer pipeline was stable across four runs. Before retiring an emulator
build, re-record every reference set on the new one into a **parallel tree** with a
manifest per set (tick, phase, buffer, build, comparison with the old frame and the
cause of every difference), and switch consumers by a path (`fork_pixel_refs.py`).

## 7. Per-frame and per-primitive tooling

| Question | Tool | Notes |
|---|---|---|
| Does the port's field equal the original's at this row? | `compare_gs_frame.py` | exact-pixel count, max channel error, box, three-panel diff; best alignment over stops and buffers |
| What did the original have in GS memory at rows R+1..R+3? | `capture_gs_original.py`, `gsstrip_capture.py` | replays a recorded take or a constructed save; every stop checked against the take's trace, a replay that leaves the take is not a reference |
| Which primitives can write this pixel, under which state? | `gs_dump_prims.py --pixel X,Y` | lists each kick with FRAME/FBMSK, TEST, ALPHA, TEX0, ZBUF, SCISSOR |
| Which texture does each draw sample (incl. VU1-built TEX0)? | `parse_gsdump.py` | TEX0 built in VU1 buffers does not survive in a save state; the dump has every draw's |
| Is the difference renderer or phase? | section 5 conditions | heuristic: a difference confined to the field's last row was the scissor rule; one that follows every edge and vertical gradient was phase |
| Pin a per-point expectation | exact-pixel floors per point | "any loss fails", raise the floor in the change that gains pixels |

Reading a diff picture: geometry in place with a +-1 floor over every surface means
interpolation precision (the DDA), not a wrong draw; a missing, extra or wrong draw
differs by far more than 3 per channel. Extermination pinned its late-game points at
"exact count may not drop, max channel difference <= 3".

## 8. VRAM residency

Two complementary views of "what is in GS memory and who put it there".

- **Static, disc-wide** (`vram_residency.py`): scan every extracted file for GS upload
  packets (BITBLTBUF + TRXREG [+ TRXPOS] + image data) and index them by destination
  block pointer. Why: a material names its texture by a VRAM address, and the texture
  is often uploaded by a *different* file (shared sheets, sibling carriers), which a
  per-file exporter cannot see. The same address is reused across areas (4 MiB only),
  so each address maps to a list; rank by format, size and directory. Palette-shaped
  uploads are tagged, not discarded.
- **Live** (`gs_vram.py`, `parse_gsdump.py`): read the resident CLUTs and textures out
  of a captured freeze and cross-reference them with blobs on disc; that recovers a
  texture-to-palette binding the engine makes at run time. Un-swizzle in two steps:
  physical PSMCT32 addresses first, then the CSM1 index exchange (applying only the
  second was a bug that produced plausible but wrong palettes).
- **In the port**: keep the set of blocks some upload actually wrote, and refuse (fail
  loudly) a texture read that touches a block no upload wrote. The exported image of a
  boot-time upload stores only written block runs for that reason (`export_gs_memory.py`).
  A test replays the original upload sequence from the disc and requires the port's
  resident blocks to be exactly those blocks.

## 9. Checklist for a new game

1. Get a session that runs the software renderer on scratch config, VU1 on the EE
   thread, hidden, with exact frame stepping (knowledge/emulator).
2. Find the kick point (vsync-wait start, then the vsync handler entry) and prove the
   game sends nothing to the GS after it; find free EE RAM; fill `[tool.gs_conformance]`.
3. Capture the `layout` batch; confirm the measured maps equal the tables and the fence
   decodes. This also re-validates the freeze offset on your emulator build.
4. Capture the base suite, then the probes; run the analysis; run the model's test
   against the captures. Expect the shipped rasterizer's `OPEN` counts to reproduce if
   the emulator build renders like the measured ones; if not, section 6.
5. Take a GS dump of a few fields in different scene kinds; run the census (6.3). Every
   feature the game uses that strict mode refuses needs a probe before it is drawn.
6. Establish the game's frame pipeline once: which buffer and half line a tick draws,
   at which stop the field is whole; write it as a checkable rule (`field_rule.py`).
7. Record per-capture phase data from the first capture on (section 5).
8. Add live-list replay tests for the frame classes the game is made of.

## 9b. Lessons from the residue-closing rounds (2026-12)

- **Check what the capture recorded.** A hardware-renderer stop turned into ~38k one-level
  differences that looked like a missing model rule: record the renderer per capture and force
  the software renderer whenever a job reads GS memory. A snapshot can catch the software
  renderer mid-primitive: check a fence page. Compare model vs emulator only at a stop where the
  target buffer is finished (mid-draw buffers differed by 60k-105k pixels).
- **Replay from the dump's own state.** A replay of the original's GS stream must start from the
  dump's registers (not reset values) and its captured VRAM to reach 0 pixels; state where the
  harness flushes (per transfer vs per field changed counts ~40x on a model with span rules).
  Commit the in-game replay harness and pin its residue counts: rebuilding it in scratch each
  round gave different counts twice.
- **Locate the writer before blaming the sampler.** An in-game "texture" residue pixel is often
  not the texture: perturb each quantity of the pixel's last writer in a scratch replay (U/V,
  colour start, fog, or leave the pixel out; under additive overlays walk back to the first
  writer that differs). Record the LAST primitive that changed the pixel's colour (a no-op blend
  hides the real writer) and skip field-wide overlays in a "last writer" report.
- **Split list difference from model difference.** Replaying the captured list through the CPU
  model alone and with the port's bytes substituted separates a port display-list difference
  from model residue in seconds; swap one input class (ST coords, uploads) from the port into the
  original's stream to prove which input causes a pixel. Re-encoding register writes as one A+D
  GIF tag must be chunked (NLOOP is 15 bits: one tag silently drops primitives); bisect on RGB
  only (full-screen alpha passes rewrite alpha last); force field parity to the capture or half
  the field differs. To test a full-screen pass alone, patch its DMA CALL to END in the emulator,
  read GS memory at the next kick and run the pass from the original's memory.
- **Frame pairing.** A dump taken at loop top R+1 replays to the port's frame R+2; a port GS
  stream dump numbers frames by GS kick, not script frame, and a file named after a kick can hold
  the next frame: pair by content, check the FRAME buffer parity and index before splitting. A
  per-frame full-screen pass can fall outside a "memory after" stream snapshot.
- **A frame presented without a GS field** leaves the model's memory stale, and "frames that draw
  nothing" must still run their kicked lists on the model (a clear's Z, a slot-1 fade at far Z):
  a later local-to-host transfer (a Z read-back) reads what they wrote. A bisect can land on the
  commit that removed an accidental agreement: read what the failing read actually reads.
- **Bisecting a sweep-baseline failure.** Do not file a failure under the lane that last touched
  the subsystem: `git bisect run --first-parent` over the merges with a script that extracts only
  the disputed count (not pass/fail, whose pins move) found one in 6 steps. Pin only
  improvements; bisect a new mismatch before assigning it.
- **Walker coverage.** A DMA-list walker that refuses tag kinds "this segment never holds"
  encodes a label: walk every source-chain tag the channel accepts (VIF1: CALL/RET with the
  two-deep stack, END) and refuse only what the port truly cannot run; decide whether a per-frame
  path applies to a frame before doing its expensive or fail-stopping work.
- **A title or boot screen drawn through the model** before the draw context is bound: let the
  same builders run on the loaded context and send the screen module's own GS upload to the
  model; a composed picture matched 65.7 % of pixels, the model's draw 100 %.
- **Detail traps.** A dropped field in the original's matrix uploader (a collapsed bone gets a
  zeroed matrix with only the translation row) shows as a vertex group collapsing to a point;
  glyph uploads that write part of their cell sample leftover buffer bytes, so exact text needs
  byte-identical scratch history; a strip mesh's source order must be kept in exported triangle
  lists (winding normalisation breaks vertex-for-vertex comparisons); a one-ulp float difference
  is often an INPUT difference (trace the producer's inputs first). A frame-index bank mismatch
  turned 1.5 % equal into 100 %: check the bank before reading pixel counts.

## 10. Pitfalls (symptom -> cause)

| Symptom | Cause | Section |
|---|---|---|
| Decoded buffers do not hold the frame the screenshot shows | hardware renderer; pixels never reached GS memory | 2 |
| Every palette entry shifted by ~21 | freeze trailer ignored | 2 |
| Debugger wrote DMA registers, nothing drew | memory writes do not reach the DMAC | 3.1 |
| Batch ran but late tests are empty | packet not fully processed; check the fence | 3.1 |
| (Preventive, never observed) a later batch runs an old kick routine | rewritten injected code meeting a stale recompiled block; keep the code constant, vary a data word | 3.1 |
| A rule at 99.9 % | not a rule; the misses design the next probe | 3.5 |
| Suite passes on two builds, game frames differ | no designed test covers the case; census + dump + bisect | 6 |
| Most frames differ between runs with equal game state | frame/field phase or wrong buffer decoded | 5 |
| Frame shows the next tick without letterbox/fade | captured after the next field's chain finished | 5 |
| Re-run of a reference pipeline does not match itself | host-timing-dependent capture; do not treat as reference | 6.5 |
| Model matches every probe, a live frame is off by a few words | untested combination; add a live-list replay, then probes | 4.3 |
| Emulator refuses to boot an overridden ELF from a temp folder | scratch path contains a symlink; pass real paths (TOOL, fork launcher, fixed there) | emulator docs |

## Sources

- decomp `docs/GS_CONFORMANCE.md` (harness, suite, measured rules, probes 3 to 9, ini procedure)
- decomp `docs/PCSX2_FORK_GS_DIFF.md` (phase, renderer comparison, bisect, census, pairing rules)
- decomp `docs/PCSX2_FORK.md` ("Pixel references re-recorded on the fork", "fb2 points on the port's field phase"; documentation only)
- decomp `docs/PIPELINE_PERF.md` (renderer 13 vs 17 in replays)
- decomp `tools/gs_conformance.py`, `gs_conformance_suite.py`, `gs_conformance_analyse.py`, `gs_conformance_probe3.py` .. `probe9.py`, `gs_vram.py`, `parse_gsdump.py`, `vram_residency.py`, `fork_pixel_refs.py`, `fb2_phase_refs.py`
- port `docs/GS_EXACT.md` (intro, 3.4 probes and hold-outs, 6 strict mode, 7 verification, 10 pixel harness)
- port `tools/test_gs_raster_reference.py`, `compare_gs_frame.py`, `capture_gs_original.py`, `gsstrip_capture.py`, `gs_dump_prims.py`, `export_gs_memory.py`, `check_present_capture.py`, `check_present_again.py`, `field_rule.py`, and the docstrings of `test_gs_*_reference.py`, `test_gs_fog_conformance.py`, `test_gs_gpu.py`, `test_vu1_*_reference.py`
- project memory `pcsx2-software-renderer-for-captures.md`
