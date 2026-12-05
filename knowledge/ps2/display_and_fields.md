# Display, fields and presentation: from the GS framebuffer to a window

Use this when a native port has to show what a PS2 game's GS drew on a progressive
screen: which buffer is displayed when, how interlaced fields map to output lines, where
the picture sits, what to show on frames that draw nothing, and which presentation
choices belong to the "Original" profile versus an "Enhanced" one. Also when a pixel
comparison against the original is mysteriously only ~20 % exact (section 6).

Related: pixel-level read-circuit and framebuffer-format rules are in
[gs_exact.md](gs_exact.md); how reference frames are captured and compared is in
[gs_conformance_method.md](gs_conformance_method.md); the backend that presents the
field is in [../recomp/render_architecture.md](../recomp/render_architecture.md) and
[../recomp/platforms.md](../recomp/platforms.md); the draw lists that fill the buffers
are in [vu1_and_packets.md](vu1_and_packets.md).

Claim labels: **HW** = PS2 hardware/SDK fact (public documentation, confirmed by the
route named); **HW (measured)** = read from the emulator at stated points; **CODE** =
read from the game's decompiled code (Extermination example unless stated);
**CONV** = project convention or user decision; **TOOL** = emulator/tool behaviour;
**unverified** = not checked.
Nothing in this document was compared with a real console or a CRT.

---

## 1. The rule in one paragraph

Present **the exact framebuffer the GS displays**, decided from **the game's own
display and draw state per field** (never from a host counter), into the largest
centred 4:3 rectangle, with nearest-neighbour sampling: no smoothing, no CRT or
scanline simulation. Everything here is platform-layer presentation *after* the GS
field: the game code and the field's bytes are identical with any presentation choice,
so presentation can never be a reason for a fidelity regression in the game.

---

## 2. Hardware facts a port needs

| Fact | Label |
|---|---|
| NTSC output is interlaced: 59.94 fields per second, odd and even fields half a line apart; the game's logic counts fields | HW; CODE (the vblank handler counts every vblank) |
| The GS CSR FIELD bit says which field is being scanned; games latch it in their vblank handler | HW; CODE |
| SMODE2 bit 0 (INT) = interlaced; bit 1 (FFMD) selects how the framebuffer feeds the fields: FFMD 1 reads **every** framebuffer line in each field (a buffer of half the picture height per field); FFMD 0 reads every other line of a full-height buffer | HW (public GS documentation). **Naming caution:** the source project's docs call INT 1 + FFMD 1 "interlaced field mode"; the public SDK naming calls FFMD 1 "FRAME mode". Go by the bit values. **unverified** which name the reader's documentation uses |
| PMODE EN1/EN2 enable read circuits 1 and 2; the SDK's display helpers use circuit 2 alone unless an early GS revision is detected | HW; CODE (the SDK routine tests the GS revision against 1) |
| DISPFBn: FBP (page of the displayed buffer), FBW, PSM, DBX/DBY | HW |
| DISPLAYn: DX bits 0..11, DY 12..22, MAGH 23..26, MAGV 27..28, DW 32..43, DH 44..54. DX and DW count video clocks: one framebuffer pixel covers MAGH + 1 clocks; DY and DH count lines | HW; CODE (the SDK computes DX = 636 + (MAGH + 1) * x and DY = 50 + y for interlaced NTSC, 25 for non-interlaced) |
| BGCOLOR is shown wherever the read circuit shows nothing | HW |
| XYOFFSET (OFX/OFY, 12.4 fixed point) is subtracted from vertex coordinates; primitives are usually centred on 2048, 2048 | HW |
| The standard interlace trick with half-height buffers: draw alternate fields with OFY half a pixel apart (the SDK's "half offset"), so the two fields sample scene lines half a row apart | HW/SDK idiom; CODE and HW (measured) below |

Extermination example (HW measured at 19 route points in the emulator's software
renderer, and CODE): two 512 x 224 PSMCT32 buffers alternate (FBP 0 and 0x38);
PMODE 0x66 (circuit 2 only); SMODE2 3; DISPLAY2 = DX 636, DY 50, MAGH 4, MAGV 0,
DW 2559, DH 447 (512 pixels x 5 clocks; 448 lines); BGCOLOR 0; the draw environment's
XYOFFSET is (1792.0, 1936.0) on one field and (1792.0, 1936.5) on the other: 2048
minus half the buffer size, plus half a pixel when (1 - field) is non-zero.

Capture caveat (TOOL behaviour): framebuffer pixels exist in an emulator save state's
GS memory only when the frame was drawn by the **software** renderer; hardware-renderer
states hold no rendered frame. Switch the renderer for capture jobs only and restore
it afterwards (see `../emulator/`).

---

## 3. From a field to output lines (the presentation the Original profile uses)

CONV (user decision; alternatives listed in section 8).

Inputs, all the game's own state:
- the display registers as the game's display step stores them (PMODE, SMODE2,
  DISPFB, DISPLAY, BGCOLOR);
- the XYOFFSET of the context that **drew the field being shown**.

Mapping (pure C, port `src/gs/em_gs_display.{h,c}`, copied to
`../../runtime/gs/`; every backend's presenter and the tests use the same expression):

1. *The field's line.* `line` = 0 when the drawing OFY has a whole pixel value, 1 when
   its fraction is one half; any other fraction is a fault.
2. *The picture point.* For a point (px, py) of the game rectangle, in framebuffer
   pixels (0..W) and output lines (0..2H):
   x = px - (DX - DX0) / (MAGH + 1), y = py - (DY - DY0) - line.
3. Outside 0..W x 0..2H the point shows BGCOLOR; inside, it shows field texel
   (floor(x), floor(y) / 2).

So each field row covers two output lines (line doubling), and a field drawn with the
half-line offset is placed **one output line lower**: its rows sample the scene half a
field row lower, so the shift cancels the draw offset and the picture as a whole
stays put. The line it uncovers at the top shows BGCOLOR; its last row's second line
is cropped by the game rectangle.

Rules:

- **Decide per field from the state that drew it, never from a frame counter or the
  buffer index.** A load of a different length, a movie or a start from a save changes
  which buffer gets which half line (section 6); a counter-based rule is right until
  the first such event. The presenter reads the XYOFFSET when the frame is handed to
  the GS model and, once drawn, checks the field was drawn with that value (mismatch =
  fault).
- **Validate the configuration, refuse anything else.** The mapping was measured for
  one configuration (circuit 2 alone, INT 1 + FFMD 1, one MAGH, MAGV 0, one DW/DH).
  Any other register value faults with a reason instead of presenting a guess; so
  does presenting before the display registers were first stored. A new game starts
  by replacing the constants (W, lines, DX0, DY0, MAGH) with its own measured values.
- **Sample at pixel centres.** For output pixel (i, j): px = (i + 0.5 - origin_x) *
  scale_x, likewise py. The shader and the C mapping must use the same float
  operations, or a checker comparing them needs an edge tolerance (the checker in
  section 9 accepts either side within 1e-3 of a texel edge and counts those).
- **What it looks like** (preview made for the decision): the picture stays put and
  motion is smooth; each field carries every other line's detail, so a horizontal
  edge still flickers by one line per field, centred where it is. Only the
  whole-picture bob of plain line doubling is gone.

### 3.1 Anything drawn outside the field must move with the field

If any pass is drawn by the GPU on top of the field (text, letterbox bands, fades in
a hybrid renderer), its viewport is the game rectangle moved by the **same shift and
the same `line`** as the field, so its canvas lines 2r and 2r + 1 fall on field row r
in both parities. The original draws those elements *into* the field through the same
XYOFFSET, in whole field rows, so on screen they move with it.

- Symptom of forgetting `line`: on half-line fields the bands sit one output line
  above the picture; the band-edge rows are half band, half picture. Found by a
  side-by-side video comparison, not by any state check.
- Better: draw those elements through the GS model too, in the original's order, and
  retire the GPU pass for the Original profile (the source project did this later).

---

## 4. Picture position (the game's "screen adjust" option)

CODE (Extermination example): the options screen stores an offset (clamped to
-20..+20 per axis); each iteration a display step rebuilds both display environments
with the SDK helper (width, height, x, 2y) and a later step stores the environment
selected by the frame index into the GS registers. The helper turns the offset into
DISPLAY's DX = 636 + 5x and DY = 50 + 2y.

CONV (user decision): the Original profile moves the 4:3 picture inside the window by
that offset exactly as the registers say: x framebuffer pixels right, 2y lines down;
BGCOLOR where the picture uncovers the game rectangle; the far edge cropped. On a TV
the bezel hid the edges, so the setting centred the picture; in a window it can only
uncover an edge and crop the opposite one.

- **The direction is inferred, not observed.** It follows from the register meaning
  (DX/DY say where the picture starts); no recording shows a picture at a non-zero
  offset. **unverified on a screen.**
- Translate the SDK display helpers and bind them at their main-loop positions; then
  the port's register values can be compared byte for byte with captured environments
  (the source project: equal at all route captures; 7,306 helper cases against the
  original instructions).
- Frames a GPU path draws whole take their placement when the frame begins, i.e. from
  the previous iteration's registers: one frame late after a change. A field frame
  shows the new position at once.

---

## 5. Who owns the display: movies and frames that draw nothing

### 5.1 Movies

CODE (Extermination example): the blocking movie player runs inside one main-loop
iteration and owns the display while it runs. It builds **its own** display
environment with offset 0, so a movie shows at the default position with BGCOLOR 0
whatever the screen-adjust setting holds, and its per-field pump only flips the
displayed page. Port rule: drop the stored registers when the movie takes the
iteration (present the movie over the unshifted game rectangle) until the game's
display step stores again.

**Pace movies by the game's fields, not by a host media clock.** The original paces a
movie by vblanks alone: opening waits, a display gate that opens only after a field-0
vblank, each picture sent on a field-0 and then a field-1 vblank, closing waits. The
port plays it as pure state driven by one "vblank" per step, with disc, decoder and
DMA at host speed.
- Why: the field relation after the movie (section 6) and every later tick depend on
  how many vblanks the movie took; a host media player's clock gives a different
  count each run. The source project first used the platform's media player clock and
  later replaced it; that clock also produced a 17-minute stall in an automated run.
- Two per-movie measured numbers were still needed (how many pictures the decoder
  holds back at the end, and how many vblanks after the gate the feed loop ends,
  which depends on audio playing at its real rate). Measure them per movie on the
  emulator; label them as measurements.
- Not reproduced, by policy: the emulator's occasional one-vblank-late movie end
  (its IOP/disc timing).

### 5.2 An iteration whose list draws no picture

HW (measured on the emulator's per-vblank displayed field) and CODE: every iteration
kicks its list into the buffer the next display step shows. When the list is only the
Z-only clear, that buffer still holds what was drawn into it **two iterations
earlier**, and the display scans that again.

- Port rule: keep, per display buffer, the last frame presented from it (the field's
  bytes, its drawing state, the registers it was placed under). A frame whose list
  head, run alone through the GS model, writes no colour presents that buffer's kept
  picture again, after checking the model's memory still holds those bytes.
- Symptom when missing: one or two black frames at screen transitions (the source
  project had three port-only black frames before loading screens).
- A list can be empty of packets and still draw: Extermination example, a menu's
  closing iteration CALLs only the background list after a black clear, so the field
  is the flat background colour, neither black nor the old picture. Decide from the
  list, not from "nothing was queued".
- Test: a per-frame presenter log (field hash, buffer, drawing state, whether shown
  again, hash of the committed picture read back from the GPU) checked against the
  tick log: every such entry must equal the picture presented two frames before
  (`tools/gs/check_present_again.py`, reference). A mutant that presents black again
  must fail it.

### 5.3 The clear

CODE: the frame list REFs either a Z-only clear or a colour+Z clear chosen by a
one-frame flag. A port whose renderer clears colour every frame equals the original
only where the frame is fully drawn over or the flag was set. With an exact GS model
the port simply runs the list's own clear; do that.

---

## 6. Field parity versus buffer index (the half-line trap)

CODE and HW (measured: about 13,000 loop tops of an emulator route):

- The frame/buffer index flips once per main-loop iteration.
- The field bit is latched at every vblank and alternates at every vblank.
- Every iteration outside a movie takes exactly one vblank (loads and no-draw
  iterations included), so outside movies **the relation between field and buffer
  index never changes**. The boot waits for a particular field before the first
  iteration, which fixes the initial relation.
- A load of another length shifts which tick gets which buffer and half line, both
  together, never the relation.
- **Only a movie changes the relation**: it takes its own number of vblanks inside one
  iteration and (at host speed) always ends on the same field, so the relation
  afterwards depends on the buffer index at the movie's entry.
- A rule once written down as "the movie adapts so index equals field afterwards" was
  wrong; it had fit four runs by accident (one of them only because the emulator's
  teardown spanned a vblank). Read the player's waits; do not fit runs.

Consequences for a port:

- Model the field as a per-vblank toggle with its own state; do not derive it from
  the buffer index. The source project hard-coded the derivation first and had to
  replace it. A small shared rule module keeps tests honest
  (`tools/gs/field_rule.py`, reference: boot relation, per-iteration flip,
  per-vblank alternation, the movie rule).
- **A comparison started from a save or a level card can sit on the other relation
  than the recording.** Then every line is half a row off and only ~20 % of pixels
  are exact (source project: 23,841 of 114,688; after aligning the relation, 114,278).
  Give comparison runs a switch that sets the starting relation from the source
  state; label it comparison-only.
- Presentation (section 3) is immune because it places each field by its own draw
  offset. Pixel comparison is not: pair like with like (same buffer, same half line),
  capturing a second phase of the reference where needed (`tools/gs/fb2_phase_refs.py`,
  reference).
- The emulator may drop or add a vblank right after loading a save state; those are
  emulator artifacts, not game behaviour.

---

## 7. Timing policy: the code is the oracle, the hardware is not

CONV (user decisions):

- Reproduce what the game's **code** does, including its field-counted tick (one game
  iteration per field at 59.94 Hz). Do not reproduce timing that came from hardware:
  the disc answers at host speed, no slowdown emulation, no CRT.
- Hardware-derived timing that affects what the player perceives (drive seek times
  that decide on which frame a voiced line starts) is an **optional switch, off by
  default**, built from measured values and labelled so; unmeasured cases under the
  switch stay at host speed and are counted.
- Enhanced display rates: logic and streamed audio stay on the field clock; rendering
  is decoupled.
- Claims of accuracy are relative to the emulator used as reference; say so publicly.

---

## 8. Original versus Enhanced: presentation rules

CONV (user decisions; one codebase, two profiles).

| | Original (default; the only thing fidelity work measures) | Enhanced (opt-in switches over the same logic) |
|---|---|---|
| Frame | the exact GS field, word for word | host-resolution GPU renderer may differ |
| Aspect | 4:3: the largest centred 4:3 rectangle of the drawable; black outside | wider ratios need the projection widened (rendering-only) |
| Scaling | nearest neighbour; aspect-correct (non-integer scales allowed: PS2 pixels are not square, 512 x 448 at 4:3 here) | filtering, anti-aliasing of the user's choice |
| Fields | each field line-doubled and placed at its interlaced height (section 3) | plain line doubling, or combining each field with the previous one, could be switches; neither was built |
| CRT / scanlines / interlace simulation | none | not planned |
| Picture position | follows the game's display registers (section 4) | may keep the picture fixed |
| Frame rate | the field tick | higher display rates, logic unchanged |

Rules that keep the two from contaminating each other:

1. With every switch at its Original value, Enhanced **is** Original.
2. Rendering-only switches (resolution, filtering, widescreen) are separate from
   gameplay switches.
3. Never "improve" the Original path. A presentation element the GPU draws in the
   Enhanced path (overlay text at host resolution) must have a GS-exact counterpart in
   the Original path.
4. Keep a registry of every option with its Original value and every pending user
   decision; presentation choices are user decisions, shown with a preview before
   they are built.
5. Backends that cannot present the field yet must refuse to start in the Original
   profile rather than silently substitute the GPU renderer.

---

## 9. Tools and tests

| Tool (source repo path; library copy under `tools/gs/` where its README lists it) | What it checks | Status for a new game |
|---|---|---|
| port `src/gs/em_gs_display.{h,c}` (library: `runtime/gs/`) | the mapping of section 3; register decode with refusals; overlay viewport | needs-config: the measured constants |
| port `tests/gs_display_test.c` | both parities, shifts on each axis, crop and background lines, pixel-centre sampling at a 3.75x scale, the overlay bands covering whole field rows; the viewport *without* `line` must split the band-edge rows | pattern to copy |
| port `tools/check_present_capture.py` | a captured presented frame against its own field under the placement, every pixel, using sidecar files (the field, its XYOFFSET, the shader's constants, the overlay viewport); `--bands=N` for letterbox frames | reference (sidecar format is the port's) |
| port `tools/check_present_again.py` | no-draw iterations show the kept picture (section 5.2) | reference |
| port `tools/field_rule.py` | the field/buffer-index rule over loop-top rows and the run log's movie lines (section 6) | reference; the rule itself is per game |
| port `tools/test_display_env_reference.py` | translated SDK display helpers against the original instructions over mode sets and offsets | pattern |
| port `tools/test_movie_field_live.py`, `tests/movie_field_test.c` | the movie's field pacing; a movie entered on either buffer index (the old-rule mutant must fail) | pattern |
| decomp `tools/fb2_phase_refs.py` | reference frames captured on the port's field phase | reference |

All of these run natively on arm64 macOS (Python 3 with numpy; the C tests under
ASan/UBSan). Presented-frame captures are headless: no window is needed.

---

## 10. Checklist for a new game

1. Capture the display registers and both draw environments at several points with
   the software renderer: buffer size and pages, PMODE, SMODE2, DISPLAY, BGCOLOR,
   XYOFFSET per field. Do not assume 512 x 224 or circuit 2.
2. Find the vblank handler (where the field bit is latched), the frame-index flip, the
   display step and the kick step in the main loop; write down the order.
3. Establish the boot's initial field relation and what can change it (movies, any
   routine that waits for vblanks inside an iteration).
4. Translate the SDK display helpers; bind them at their positions; compare
   environments with captures.
5. Parameterise the mapping with the measured constants; keep the refusals.
6. Decide the field presentation with the user from a preview; record the decision
   and the alternatives.
7. Add the presenter log and the three checkers (placement, shown-again, field rule)
   before comparing pictures.
8. For comparisons, pin the starting field relation and pair like with like.

---

## Sources

Port repo (`extermination-port`):
- `docs/GS_EXACT.md` section 11 ("Presentation: the field and the picture position"),
  sections 9 and 10.4; `docs/PORT_PROFILES.md`; `docs/LAUNCHER_OPTIONS.md`
  ("Graphics and display", "Timing and authenticity");
  `docs/FIDELITY_FEATURES.md` ("What we deliberately do not emulate");
  `docs/RENDER_CONTEXT.md` section 9 (steps V and W, the field model);
  `docs/DRAW_LIST_AUDIT.md` section 4 ("The half line")
- `src/gs/em_gs_display.{h,c}`, `src/gs/em_gs_frame.{h,c}`, `src/em_gfx.h`
  (field presentation, display store/release), `src/game/em_movie_field.h`,
  `src/game/em_frame.h`
- `tools/field_rule.py`, `tools/check_present_capture.py`,
  `tools/check_present_again.py`

Decomp repo (`Extermination`):
- `docs/FINDINGS.md`: "Vsync ISR", "The field D_00810E88 across the main loop, movies
  and empty lists", "No framebuffer in a HW-renderer .p2s"

Project memory: `port-two-profiles.md`, `faithful-experience-not-hardware.md`,
`frame-timing-before-video.md`, `pcsx2-software-renderer-for-captures.md`.
