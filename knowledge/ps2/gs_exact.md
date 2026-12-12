# GS exact: every rule a pixel-identical software Graphics Synthesizer had to get right

Use this when you write (or debug) a software GS rasterizer for a PS2 native port and
need it bit-identical to a reference: it is the checklist of rules, each with its
evidence and its status, in the order the pipeline applies them. Also use it to decide
what your game needs measured *before* you trust a pixel comparison, and to recognise a
residue ("off by one 1/16 texel on 1 % of pixels") as a known class instead of a new bug.

Related: how each rule was measured, and how to re-measure for a new game, is in
[gs_conformance_method.md](gs_conformance_method.md). Packets, VIF and VU1 are in
[vu1_and_packets.md](vu1_and_packets.md). Showing the framebuffer is in
[display_and_fields.md](display_and_fields.md). The code that implements this file is
`../../runtime/gs/em_gs_raster.{h,c}` (see `../../runtime/README_GRAPHICS.md`); how it
is bound into a port and made fast is in
[../recomp/render_architecture.md](../recomp/render_architecture.md).

## Index (jump to one section; do not read the file whole)

`grep -n "^## \|^### " knowledge/ps2/gs_exact.md` lists every heading with its line.

| Symptom or task | Section |
|---|---|
| what "exact" is measured against; evidence labels | 0 |
| a texture or framebuffer read comes back scrambled; page and block order | 1 Local memory |
| a primitive is missing, doubled or uses a stale vertex; register and GIF rules | 2 Registers, the vertex queue and GIF |
| an upload, a download or a palette is wrong | 3 Transfers and the CLUT buffer |
| edge pixels differ (which pixels a triangle, line or sprite covers) | 4 Coverage |
| colour, depth or fog is off by one across a primitive | 5 Attribute interpolation |
| a texel is off by a fraction of a texel | 6 Texture coordinates |
| filtering, wrapping or mip selection differs | 7 Texture sampling |
| alpha test, depth test, blending, dithering, write masks | 8 The pixel pipeline |
| the picture read for display differs from memory | 9 Display read circuits |
| the model stopped on something it does not implement | 10 What the model refuses |
| a small residue that will not go away | 11 Open residues |
| a rewrite or optimization changed bytes | 12 Implementation hazards |
| starting on a new game | 13 Checklist |

## 0. Read this first: what "exact" means here

- **The reference is an emulator's software renderer, not a console.** Every measured
  rule below reproduces what PCSX2's *software* renderer writes into GS local memory
  for designed packets (v2.6.3, and the project's fork of v2.9.114: bit-identical on
  all 906 conformance tests, one renderer difference on a 45-test probe, section 4.6).
  **Nothing here was measured on PS2 hardware.** Where a rule is very likely an
  artefact of that renderer (4-pixel lanes, spans, binary32 set-up), it says so.
- **Clean room.** No emulator source was read. Rules come from public GS documentation
  (register/field layouts, GIF formats, page/block/column tables, the documented
  texture-function, fog, alpha-test, blend and dither formulas) plus measurement.
- **Labels** used on every rule:

| Label | Meaning |
|---|---|
| **DOC+REF** | PS2 hardware fact per public documentation, and the reference reproduces it exactly on the named tests |
| **REF** | Measured on the reference only; documentation is silent or coarser. Hardware: **unverified** |
| **REF-ARTEFACT** | Measured, exact, and almost certainly specific to the reference renderer (hardware has no such notion). Needed only if that renderer is your pixel oracle |
| **DOC** | Documentation only; no capture exercised it. **Unverified**; the model refuses it in strict mode (section 10) |
| **MODEL** | A choice the model makes where nothing was measured or documented. **Unverified** |
| **OPEN** | A measured residue the model does not reproduce (section 11) |

- **Scale of the evidence** (project convention: counts are exact and pinned in the
  test): 906 designed tests in 30 batches, 8,056,832 colour and 1,884,160 Z values; 703
  tests bit-exact; 1,874 colour values and 16,569 Z values off, all listed in section
  11. Plus whole-frame proofs: the game's own GS lists replayed through the model
  against all 4 MiB of the original's local memory (51 frames of 2D pages and a
  depth-of-field pass, bit-exact).
- **Do first, in this order:** (1) memory layout and transfers, (2) coverage,
  (3) the pixel pipeline with flat primitives, (4) texturing with sprites,
  (5) attribute interpolation in triangles, (6) perspective. Each stage is testable
  alone, and a stage-1 error makes every later comparison meaningless. Why: the first
  rasterizer that reproduces sprites and flat primitives exactly needs only DOC+REF
  rules; the triangle interior is where the reference-specific arithmetic lives.

## 1. Local memory (4 MiB, "swizzled")

All formats address `base block + page * 32 + block-in-page`, then a column inside the
block; x and y are taken modulo 2048 and the block number wraps at 16384 (4 MiB). A
block is 256 bytes, a page 8 KiB (32 blocks). **MODEL** for the wraps (no capture
crosses them).

| Format | Page (pixels) | Block | Column | Block order | Label |
|---|---|---|---|---|---|
| PSMCT32, CT24, T8H, T4HL, T4HH | 64 x 32 | 8 x 8 | 8 x 2 | rows `0 1 4 5 16 17 20 21 / 2 3 6 7 18 19 22 23 / 8 9 12 13 24 25 28 29 / 10 11 14 15 26 27 30 31` | DOC+REF (CT32 measured as a full permutation; CT24 and the H formats DOC) |
| PSMZ32, Z24 | 64 x 32 | 8 x 8 | 8 x 2 | the CT32 order XOR 24 | DOC+REF (Z32 map measured, Z24 drawn sprites decode) |
| PSMCT16 | 64 x 64 | 16 x 8 | 16 x 2 | documented CT16 table | DOC+REF |
| PSMCT16S | 64 x 64 | 16 x 8 | 16 x 2 | documented CT16S table | DOC |
| PSMZ16 | 64 x 64 | 16 x 8 | 16 x 2 | documented Z16 table | DOC+REF |
| PSMZ16S | 64 x 64 | 16 x 8 | 16 x 2 | documented Z16S table | DOC |
| PSMT8 | 128 x 64 | 16 x 16 | 16 x 4 | the CT32 order | REF (every byte of identity and random uploads read back) |
| PSMT4 | 128 x 128 | 32 x 16 | 32 x 4 | the CT16 order | REF (every nibble) |

- **In a CT32 column**, pixel row 0 holds words `0 1 4 5 8 9 12 13`, row 1 holds
  `2 3 6 7 10 11 14 15`. In a 16-bit column row 0 holds halfwords
  `0 2 8 10 16 18 24 26 1 3 9 11 17 19 25 27`, row 1 the same plus 4. DOC+REF.
- **PSMT8 byte in block** = `column*64 + (j&1)*4 + (j>>1)*16 + ((x>>3)&1)*2 + (r&1)*8
  + (r>>1)` with `r = y & 3`, `j = (x & 7) XOR 4` when `((r>>1) XOR column) & 1`
  (column = `(y>>2)&3`). **PSMT4 nibble** is the same shape with 128, 8, 32,
  `((x>>3)&3)*2` and 16; low nibble first. REF.
- **Pages per buffer row**: `FBW`/`TBW` pages for 64-wide pages; `max(1, TBW >> 1)` for
  the 128-wide T8/T4 pages. A 128 x 64 CT32 buffer is row-major in pages. DOC+REF.
- **The Z buffer has no width of its own**: it uses the frame's FBW. DOC.
- **24-bit writes keep the top byte.** A Z24 write leaves bits 24..31 of the word as
  they were (REF: a 0x5A pre-fill survives every written pixel); a CT24 frame write
  likewise (DOC).
- **Do:** measure the layout before anything else by uploading index values and
  reading raw pages back; decode every later capture *through the measured maps*, not
  through your own addressing. Symptom of a layout error: textures look "scrambled in
  8-pixel tiles" or a comparison is exact only on some columns.
- **Speed without a second layout:** CT32/Z32/T8/T4 addresses are separable into
  `base + row[width][y] + col[x]` (T8/T4 pick one of two column tables by
  `((y>>1) XOR (y>>2)) & 1`). Sample the tables from the slow functions and prove the
  sum equal for every x, y, width and base block (the source project checked 2.15
  billion addresses). Project convention.

## 2. Registers, the vertex queue and GIF

### 2.1 Register fields the model reads (DOC; bit positions as implemented)

| Register | Fields used |
|---|---|
| PRIM / PRMODE | type 0..2, IIP 3, TME 4, FGE 5, ABE 6, AA1 7, FST 8, CTXT 9, FIX 10. PRMODECONT bit 0 (AC) selects PRIM (1) or PRMODE (0); reset value 1 |
| RGBAQ | R, G, B, A bytes; Q binary32 in bits 32..63 |
| ST / UV | S, T binary32; U bits 0..13, V bits 16..29 (10.4 texels) |
| XYZF2/3 | X 0..15, Y 16..31 (12.4), Z 32..55 (24 bits), F 56..63 |
| XYZ2/3 | X, Y as above, Z 32..63 |
| FOG | F bits 56..63 |
| TEX0 | TBP0 0..13, TBW 14..19, PSM 20..25, TW 26..29, TH 30..33, TCC 34, TFX 35..36, CBP 37..50, CPSM 51..54, CSM 55, CSA 56..60, CLD 61..63 |
| TEX2 | writes only PSM and the CLUT fields (bits 20..25 and 37..63) of TEX0, then loads the CLUT like TEX0 |
| TEX1 | MXL 2..4, MMAG 5, MMIN 6..8 (LCM, MTBA, L, K not used: no mipmapping modelled) |
| CLAMP | WMS 0..1, WMT 2..3, MINU 4..13, MAXU 14..23, MINV 24..33, MAXV 34..43 |
| TEXA | TA0 0..7, AEM 15, TA1 32..39 |
| FRAME | FBP 0..8 (pages: block = FBP * 32), FBW 16..21, PSM 24..29, FBMSK 32..63 |
| ZBUF | ZBP 0..8, PSM 24..27 (OR 0x30), ZMSK 32 |
| TEST | ATE 0, ATST 1..3, AREF 4..11, AFAIL 12..13, DATE 14, DATM 15, ZTE 16, ZTST 17..18 |
| ALPHA | A 0..1, B 2..3, C 4..5, D 6..7, FIX 32..39 |
| SCISSOR | X0 0..10, X1 16..26, Y0 32..42, Y1 48..58 (inclusive) |
| XYOFFSET | OFX 0..15, OFY 32..47 (12.4) |
| DIMX | sixteen signed 3-bit entries, entry [row i][col j] at bit `16*i + 4*j` |
| FOGCOL, COLCLAMP, DTHE, PABE, FBA, SCANMSK | low bits |
| BITBLTBUF / TRXPOS / TRXREG / TRXDIR / HWREG | transfers, section 3 |

SIGNAL, FINISH, LABEL and TEXFLUSH are accepted and do nothing to pixels. An unknown
register address is a fault, not a no-op (project convention: fail-stop).

### 2.2 The vertex queue

- XYZ2 / XYZF2 kick a vertex **and draw**; XYZ3 / XYZF3 kick a vertex **without
  drawing** (the queue still advances). A PRIM write empties the queue. DOC+REF.
- Assembly: point 1; line 2; line strip the last 2; triangle 3; strip the last 3
  (in arrival order: no re-winding of odd triangles is needed, coverage does not depend
  on vertex order); fan the first and the last 2; sprite 2. PRIM type 7 is a fault. DOC+REF.
- **The primitive takes the state in force at its kick** (attributes, both contexts'
  registers): copy the state with the queued primitive if you defer drawing. MODEL
  requirement that follows from deferring; the reference behaves the same on every
  capture.
- **Flat colour (IIP 0)**: triangle = its third vertex (so strips/fans take each
  triangle's last vertex); line = second vertex; point = its own. **A sprite always
  takes its second vertex's colour, Z, fog and Q, with IIP 0 or 1.** REF (flat-select
  tests, `z_small`).

### 2.3 GIF tags and PACKED data

- Tag: NLOOP 0..14, EOP 15, PRE 46, PRIM 47..57, FLG 58..59, NREG 60..63 (0 means 16),
  REGS 64..127 four bits each. FLG 0 PACKED, 1 REGLIST, 2 IMAGE (3 treated as IMAGE:
  DOC). EOP is the packet walker's business, not the rasterizer's. DOC+REF.
- PACKED descriptors: 0 PRIM (low 11 bits), 1 RGBAQ (R 0..7, G 32..39, B 64..71,
  A 96..103), 2 ST (S 0..31, T 32..63, Q 64..95), 3 UV (U 0..13, V 32..45), 4 XYZF2
  (X 0..15, Y 32..47, Z 68..91, F 100..107, ADC 111), 5 XYZ2 (Z 64..95, ADC 111),
  6..9 TEX0_1/2, CLAMP_1/2 (low 64 bits), A FOG (F 100..107), E A+D (data 0..63,
  address 64..71), F NOP. Only the documented bits are used: ones in every unused bit
  change nothing. DOC+REF (probe `p8_gif`, `p8_gif2`); descriptors 7 and 9 **DOC**.
- **ADC (bit 111) turns XYZF2/XYZ2 into the no-draw XYZF3/XYZ3.** DOC+REF.
- **Descriptors C and D (XYZF3/XYZ3) use the PACKED XYZ layout, not the 64-bit register
  layout, and never draw.** REF. Cost of guessing wrong: 4,320 values in one test;
  three plausible readings were tried.
- **The Q of a PACKED RGBAQ is 1.0 at the start of every GIF tag, then the Q of the
  last PACKED ST in that tag. A+D writes of RGBAQ or ST do not change it.** REF.
  Symptom: perspective textures correct in one packet shape and wrong after a tag
  without ST. The first model kept Q across tags: 1,024 values off per test.
- REGLIST: two 64-bit values per quadword, an odd count pads; descriptors E and F skip
  their word (they are *not* executed as A+D). REF.
- PRE with NLOOP 0: the model still writes PRIM. **MODEL** (not measured).

## 3. Transfers and the CLUT buffer

### 3.1 Host to local (uploads)

- TRXDIR 0 starts it; pixels arrive in raster order over the TRXREG rectangle from
  (DSAX, DSAY): 4, 3, 2 or 1 bytes a pixel, a nibble for T4/T4HL/T4HH (low nibble
  first), one byte for T8H. Data past the rectangle is ignored; a HWREG write feeds 8
  bytes. DOC+REF (every upload rectangle of every capture compared: CT32, T8, T4, CLUTs).
- **Do:** keep per-block "who wrote this" state in the port (upload vs drawn vs never
  written) and fault when a primitive samples blocks nothing wrote. It is the check
  that finds a missing upload instead of drawing garbage. Project convention
  ("residency", see [gs_conformance_method.md](gs_conformance_method.md) section 8).

### 3.2 Local to local, local to host (readback)

- Local to local: a per-pixel copy through both formats' addressing. **DOC**; no
  capture uses it; strict mode refuses it.
- Local to host: the GS sends the source rectangle (SBP/SBW/SPSM, SSAX/SSAY, RRW x RRH)
  rows top to bottom, 4 bytes a pixel for 32-bit formats, 3 packed bytes for 24-bit;
  coordinates wrap at 2048. **REF** only for small reads of the Z buffer
  (Extermination example: a light flare is drawn only if the 8 x 8 block of depth read
  back at its point is empty; 6,322 transfers compared with the original, every
  decision equal, 5,479 byte-exact, the rest the open Z residue of section 11). Other
  formats and colour reads **DOC**.
- **A game can branch on read-back pixels, so GS exactness is a gameplay dependency.**
  Serve readbacks from the model's memory *after* the frame they read is drawn (wait
  for worker threads). The emulator's hardware renderers read back different depth:
  only its software renderer is a reference for this (tool behaviour, PCSX2 fork).

### 3.3 The CLUT buffer

- **A CLUT is not read from memory when a pixel is drawn. It is copied into a 1 KiB
  buffer by a TEX0 or TEX2 write whose PSM is indexed, according to CLD**: 0 no load;
  1 load; 2 load and CBP0 = CBP; 3 load and CBP1 = CBP; 4 load only if CBP differs
  from CBP0, then CBP0 = CBP; 5 the same with CBP1. CBP0 and CBP1 are independent.
  DOC+REF (six designed tests with the CLUT memory rewritten between loads; loading on
  every CLD 4/5 leaves 256 values off).
- **Rewriting CLUT memory without a load changes nothing drawn.** REF. Symptom of
  getting this wrong: palette-animated textures change a frame early, or a texture
  drawn after an upload has the previous palette "by accident" in the original.
- CSM1 order: PSMT8 index i reads the 16 x 16 CLUT image at i with bits 3 and 4
  swapped; PSMT4 reads the 8 x 2 image row-major, placed at CSA * 16. DOC+REF
  (256 of 256 indices; T4 with CSA 1).
- A CT32 entry is kept as two halfwords (slot i and slot i + 256). REF-compatible
  MODEL of the 16-bit-wide buffer; mixing a CT16 load with a CT32 read is unmeasured.
- CT16 CLUTs, CSM2 (TEXCLUT), and T8 with CSA other than 0: **DOC** (CSM2 is refused in
  every mode).
- Bilinear filters the looked-up colours, not the indices. DOC+REF.

## 4. Coverage

Window coordinates = vertex (12.4) minus XYOFFSET. **Pixel (x, y) is sampled at the
integer point (x, y)**, not at a half-pixel centre. REF (a half-pixel sample offset
fails every fractional test).

### 4.1 Triangles — DOC+REF

- Covered when the sample is strictly inside all three edges; a sample exactly on an
  edge counts when that edge is a **left** edge (interior to its right) or a
  **horizontal top** edge. Zero-area triangles draw nothing; the result does not
  depend on vertex order; meshes are watertight.
- Evidence: 500 triangles, 38,809 pixels, 0 mismatches; the other 23 candidate rules
  (sample offset 0 or 1/2 per axis x six tie rules) miss 564..4,959. 288 more
  triangles with edges through pixel centres: exact.
- Solve each row's span exactly from the integer edge equations (64-bit); do not step
  edges in floating point.
- **OPEN:** 3 pixels where two triangles share a non-dyadic edge below a far middle
  vertex (covered twice / not at all in the reference).

### 4.2 Sprites — DOC+REF

- `x0 <= x < x1` and `y0 <= y < y1` on the sorted corners, whichever order the corners
  come in. Zero width or height draws nothing. 93 sprites, 5,704 pixels, exact.

### 4.3 Points — REF

- Lights pixel `(floor(x + 1/2), floor(y + 1/2))`. Textured (UV or STQ) and dithered
  like any primitive. 24 + 8,192 designed points exact.

### 4.4 Lines — REF (the "diamond" rule)

- Major axis = the larger extent; 45 degrees is x-major. Zero-length draws nothing.
- For every pixel-centre line on the major axis from the start (inclusive) to the end
  (exclusive), light the pixel at the minor coordinate rounded half up, unless the
  **end** point lies inside that pixel's diamond (`|dx| + |dy| < 1/2`).
- The pixel just before a start that is not on a centre line is lit only when the
  start lies inside its diamond.
- A point exactly on the diamond boundary counts as inside when its minor-axis offset
  is negative.
- Evidence: 136 lines, 1,931 pixels, 40 boundary cases, 0 mismatches; plain half-open
  stepping misses 33, other boundary conventions 5..70.
- Textured lines: **DOC** (strict mode refuses; the model draws them untextured and
  flags it).

### 4.5 XYOFFSET and the half line — REF

- A half-line OFY (x.5) is a **resampling** of the primitive at shifted sample
  positions, not a one-row shift of the picture: 18,841 of a 512 x 224 field's pixels
  differ between OFY 1936.0 and 1936.5. Coverage rules hold under both.
- Consequence for a port: record the frame and draw it only when the final XYOFFSET is
  known (games write the field's half line late), or re-draw.

### 4.6 Scissor — DOC+REF, with one renderer difference

- Bounds are inclusive. The scissor is a **per-pixel** test after rasterization; no
  primitive is rejected whole because its box lies outside.
- **Tool behaviour difference (PCSX2 2.6.3 vs 2.9.x):** the older build dropped a line
  or point starting within half a pixel outside the scissor; the newer one draws the
  in-scissor pixels. Public documentation describes only the per-pixel test, so the
  newer build is *inferred* closer to hardware (**unverified**). 45 designed tests
  discriminate the two (24 differ). Symptom in a game: a few pixels of thin lines on
  the last scissor row differ between emulator builds.
- SCANMSK (2 skips even rows, 3 odd rows): **DOC**.

## 5. Attribute interpolation

### 5.1 Colour, alpha and fog weight in triangles — REF-ARTEFACT (the arithmetic), exact

The interpolators carry **8.7 fixed point** and the texture function and fog consume
that precision (section 8). Per row:

1. `xd` = the first covered pixel, or the scissor's left bound if further right.
2. Pixels go in 4-pixel blocks aligned to window `x mod 4`; `jd = xd mod 4`.
3. With E the exact plane value and g = dC/dx: start `V7 = floor(128 * E(xd, y))`;
   block step `s = trunc(512 * g)` (toward zero); lane offset
   `L(d) = trunc(128 * d * g)`, d = -3..3.
4. Pixel x in block k after the start block, lane j: `V7 + k*s + L(j - jd)`, clamped to
   0..0x7FFF. The 8-bit value is that `>> 7`.

- Evidence: 23 colour tests (376,832 values) and 8 fog tests (131,072) built so that
  dC/dx = k/512 exactly: all exact. Earlier models: floor(exact) 41,607 of 42,072; "row
  start plus a 2^-9 step" 99.88 %.
- **Do:** treat "99.88 %" as an open item, never as a rule. That model looked finished
  and still left the game's main surface class at 52 % once MODULATE and fog were
  applied on top (the multiply amplifies the missing 7 bits).
- The 4-pixel lanes aligned to window x are almost certainly the reference's SIMD
  pipeline. Hardware: **unverified**.
- **OPEN:** 5 values at rows whose first pixel lies exactly on a non-dyadic left edge.
- Sprites and flat shading use `value << 7`.

### 5.2 Z in triangles — REF, with the largest open residue

- Row start from the **top vertex** (least Y, then least X), gradients' exact
  numerators times the **binary32 reciprocal of the area**, in double:
  `Zs = z_top + (xd - x_top) * Nx * f32(1/A) + (y - y_top) * Ny * f32(1/A)`.
- In the row: `z(x) = floor(Zs + (x - xd) * dZ/dx)` with the exact gradient; negative
  values become 0.
- Clamp to the format's maximum (Z24: 0xFFFFFF, Z16: 0xFFFF); colour is still written.
  DOC+REF.
- Evidence: with f32(1/A) 22 values off on the designed set; with the exact reciprocal
  27,239. Independent of vertex order, as the reference is.
- **OPEN:** 0.9 % of Z values, almost all one LSB (apex-top and general triangles);
  Z32 values above 2^24 off by up to 120 (binary32 has no integer resolution there).
  The reference's set-up is neither form tried. A one-LSB Z error shows up as isolated
  wrong pixels where two surfaces nearly coincide and in exact read-back bytes.

### 5.3 Lines

- Colour and fog `floor(128 * exact)` along the major axis; Z `floor(exact)`. REF
  (exact gradients exact). **OPEN:** 9 values of general Gouraud lines.

## 6. Texture coordinates

All texel coordinates are carried in **1/16 texel** (`U16`).

### 6.1 UV (FST 1) sprites — REF-ARTEFACT (binary32 set-up), exact

The two axes use *different* arithmetic. Each operation below is rounded to binary32
separately (never fused); `h = 0.5` for bilinear, 0 for nearest.

- **Rows (V):** from the **top** corner whatever the corner order; `ys` = first row
  drawn (first covered row, or the scissor's top row).
  `d = (vB - vT) / (yB - yT)`; `v = (vT - h) + (ys - yT) * d`; each next row
  `v += d`; `V16 = floor(16 * v)` (+8 for bilinear, which the filter removes again).
- **Columns (U):** 16.16 fixed point from the **left** corner; `xs` = first column
  drawn. `d = (uR - uL) / (xR - xL)`; `W0 = trunc(((uL - h) + (xs - xL) * d) * 2^16)`
  (toward zero); four-column step `G = trunc(d * 2^18)`; lane offsets
  `L_k = trunc((k * d) * 2^16)`, k = -3..3; columns in groups of four aligned to
  **window** x mod 4 (not GS x); `U16 = floor(W / 2^12)` (+8 for bilinear).
- Where the gradient is dyadic and the start exact, both equal the floor of the exact
  value, which is why simple 1:1 and 2:1 sprites never show the difference.
- Evidence: 2,880 designed sprites over six probes (two held out, captured after the
  rule was written), every pixel; the game's depth-of-field pass and 2D pages bit-exact
  over all of local memory. Rejected on the same data: double-precision start, start
  from the first-given corner, floored start, no half-texel shift, fused
  multiply-add, exact-integer steps, the other sum order `uL + (p*d - h)`.
- Symptom: a full-screen scaled blit (8/7 texel per row) is off by one 1/16 texel on a
  few rows; under bilinear that is a faint horizontal banding in a blurred pass.
- Cost: the floor-of-exact rule passed all 906 designed tests and still failed live
  frames; the non-dyadic gradients only occurred in the game. **Replay real frames
  early.**

### 6.2 UV triangles — REF, small residue

- U and V interpolated exactly and floored in 1/16 texel. Exact for slow exact
  gradients. **OPEN:** 24 values in 5 tests (a neighbouring 1/16 texel or texel at
  isolated pixels).

### 6.3 STQ: the divide — REF

- Triangles: barycentric weights in binary64; S, T and Q each interpolated
  screen-linearly as a binary64 sum then **rounded to binary32**; the texel coordinate
  is `floor(f32(S / Q) * size * 16)`: the quotient is a binary32 division.
- Sprites: S and T affine between the corners as given; **both corners use the second
  vertex's Q**. Alternative (each corner's own S/Q) leaves 4,066..5,580 values off.
- Points: their own S, T, Q.
- Q <= 0 or non-finite gives coordinate 0, and coordinates beyond 2^40 are clamped:
  **MODEL** (found by a sanitizer on absurd inputs, not measured).
- Evidence for the binary32 quotient: three sprites whose exact S/Q*16384 lies 0.0005
  below an integer read the next step; a binary32 reciprocal times S is worse.
- **OPEN:** on the grid path (6.4) a relative noise of about 2^-19 remains: up to 2 %
  of pixels of varying-Q triangles are one 1/16 texel of bilinear weight off.

### 6.4 The STQ vertex grid and the "span" — REF-ARTEFACT

The reference decides one thing over a **span** of consecutive primitives, not per
primitive: whether vertex S, T, Q are first snapped to a grid.

- **Grid:** S and T floored to `2^-(14 - E)`, Q to 16 significant bits
  (`2^-(15 - E)`), E = binary exponent of that vertex's Q (a sprite: the second
  vertex's Q for both corners).
- **When:** triangles and points use the grid exactly when **every vertex of every
  primitive in the span has the same Z**; a span of sprites always uses it. Whether Z
  is tested or written, and every other state, plays no part.
- A real GS has no notion of a span. Model it only because the pixel oracle is this
  renderer; expect it to be irrelevant on hardware (**unverified**).
- **What ends a span (measured):** a primitive of another class (point / line /
  triangle / sprite) or other attribute bits (IIP, TME, FGE, ABE, FST); a TEX0/TEX2
  write that changes TBP0, TCC or TFX; a change of TEX1, CLAMP or TEXA while TME;
  ALPHA or PABE while ABE; FOGCOL while FGE; DIMX while DTHE; any change of TEST,
  COLCLAMP, DTHE, XYOFFSET, SCISSOR, FRAME, ZBUF, FBA; a CLUT load that changes the
  buffer or loads from another CBP (even with equal bytes) while textured; a
  host-to-local transfer into the span's frame, Z or texture pages (even with equal
  bytes); reading memory.
- **What does not (measured):** the same value written again; those registers while
  their enabling bit is 0; TEXFLUSH; a PRIM rewrite; strip to list; MIPTBP1;
  TEXCLUT; TEX0/TEX2 writes changing only CLUT fields; a reload of the same CBP with
  the same contents; a transfer into unused memory or into CLUT memory without a load.
- **Not measured** (the model ends the span and *records* it): TEX0 changes of only
  TBW/PSM/TW/TH; SCANMSK; a CLUT load differing only in CPSM/CSM/CSA; local-to-local
  and local-to-host transfers; page-edge precision of the transfer overlap. If merging
  spans across such a boundary would change a grid decision, strict mode faults.
- The rule is not "the pixels would change" (TEXA ends a span of CT32 textures that
  ignore it; MIPTBP1 does not): list measured cases, do not guess a principle.
- Evidence: seven probes (p7, p8), each a varying-Z half and a constant-Z half with
  one write between; the model run with the boundary forced both ways predicts 19..49
  differing values per test and the reference matches one prediction exactly.
- Symptom: perspective textures on *constant-Z* geometry (2D layers drawn with STQ,
  billboards) off by 1/16 texel while the world geometry is exact.
- Cost: the game's main surface class looked unreproducible (35..73 values per test)
  until the grid was found to be *off* for it because its Z varies.

## 7. Texture sampling

- **Nearest:** texel `(U16 >> 4, V16 >> 4)`. DOC+REF (1:1, magnified, fractional,
  minified).
- **Bilinear:** `Ub = U16 - 8`; index `Ub >> 4`, weight `fu = Ub & 15` (4 bits, not 8).
  Horizontal first: `a = t00 + ((t10 - t00) * fu >> 4)`, same for the next row, then
  `a + ((b - a) * fv >> 4)`; every shift arithmetic (floor), per channel including
  alpha. REF: 14,651 of 14,651 pixels. Eight-bit weights, vertical-first, a single
  weighted sum and truncation each fail.
- **Wrap** applies to the integer texel index, each of the four taps separately:
  REPEAT `i & (w - 1)`; CLAMP `0..w-1`; REGION_CLAMP `MINU..MAXU`; REGION_REPEAT
  `(i & MINU) | MAXU`. DOC+REF (8 of 8 tests, both filters).
- **Filter choice:** MMAG is used; with MXL 0 and MMAG equal to MMIN's linear bit the
  LOD is irrelevant. MMAG != MMIN, mipmap MMIN values, MXL > 0, LCM/K/L, MIPTBP: **DOC**
  (refused in strict mode). If your game mipmaps, this is your first measurement job.
- **Texel formats.** CT32, T8 and T4 with a CT32 CLUT: REF. All of these **DOC**
  (refused in strict mode): CT24 (alpha = TA0, or 0 when AEM and RGB is 0); CT16/CT16S
  (5-bit channels `<< 3`; alpha = TA1 when bit 15 is set, else TA0, or 0 when AEM and
  the colour bits are 0); T8H/T4HL/T4HH (index in bits 24..31 / 24..27 / 28..31 of a
  CT32 word); CT16 CLUTs. TEXA does not touch CT32 texels (but a TEXA change still
  ends a span, 6.4).
- **Sampling the frame being drawn** (render-to-texture feedback, a blur that reads
  the field it writes): the model reads memory as drawn so far, in primitive order,
  rows top to bottom, pixels left to right. REF only as far as the game's own passes
  were replayed bit-exact; any caching of decoded texels must be invalidated by draws
  into those pages and by transfers. See
  [../recomp/render_architecture.md](../recomp/render_architecture.md) section 7.

## 8. The pixel pipeline

Order per pixel: scissor (and SCANMSK), Z test, DATE (both read only the destination),
texture sample, texture function, fog, alpha test, blend, dither, COLCLAMP, format
conversion with FBA and FBMSK, Z write. Running Z and DATE before the texture sample
is an optimization that changes no byte (they read no texel and nothing is stored
before them); the alpha test must stay after the sample.

### 8.1 Texture function — DOC+REF at 8.7 precision

C7/A7 are the 8.7 interpolated colour/alpha (section 5.1); `Af = A7 >> 7`.

| TFX | RGB | A with TCC 1 | A with TCC 0 |
|---|---|---|---|
| MODULATE | `min(255, Ct * C7 >> 14)` | `min(255, At * A7 >> 14)` | `Af` |
| DECAL | `Ct` | `At` | `Af` |
| HIGHLIGHT | `min(255, (Ct * C7 >> 14) + Af)` | `min(255, At + Af)` | `Af` |
| HIGHLIGHT2 | as HIGHLIGHT | `At` | `Af` |
| untextured | `C7 >> 7` | `Af` | `Af` |

- With the 8-bit colour (`Ct * C >> 7`) 258,183 of 395,264 designed values are off:
  the documented formula is right, the *precision of its input* is not documented.

### 8.2 Fog — DOC+REF at 8.7 precision

- `C' = FOGCOL + ((C - FOGCOL) * F7 >> 15)`, arithmetic shift, RGB only, after the
  texture function. With a constant F: `FOGCOL + ((C - FOGCOL) * F >> 8)`. F = 0 gives
  FOGCOL exactly; F = 255 leaves 1/256 of FOGCOL.
- **`(F*C + (255 - F)*FOGCOL) >> 8` is wrong** (matches 1,040 and 640 of 4,096 pixels).
  Two port documents had stated that form from reading game code. Cost: every fogged
  pixel off by up to one until measured.

### 8.3 Alpha test — DOC+REF

- ATST NEVER, ALWAYS, LESS, LEQUAL, EQUAL, GEQUAL, GREATER, NOTEQUAL compare the
  alpha *after* the texture function with AREF.
- AFAIL for a failing pixel: KEEP writes nothing; FB_ONLY writes RGBA, no Z; ZB_ONLY
  writes Z only; RGB_ONLY writes RGB, keeps the destination alpha, no Z.

### 8.4 Destination alpha test and Z test — DOC+REF

- DATE: a pixel is written only where the destination alpha bit (bit 31 of CT32, bit
  15 of CT16) equals DATM, read before anything is written. DATE on 16- and 24-bit
  frames: **DOC** (the model treats a CT24 destination bit as 0).
- ZTST NEVER draws nothing (colour included); ALWAYS; GEQUAL passes when
  `z >= stored`; GREATER when `z > stored`; unsigned, against the stored value masked
  to the format. ZMSK 1 keeps Z and still writes colour. ZTE 0: **DOC** (public
  documentation advises against it; the model neither tests nor writes Z).

### 8.5 Blend — DOC+REF

- Per RGB channel `((A - B) * C >> 7) + D`, arithmetic shift (floor); A, B, D each Cs,
  Cd or 0; C is As, Ad or FIX. As and Ad enter unclamped (up to 0xFF, so more than
  1.0). 95 of 95 tests (all 81 equations). Truncation toward zero matches 65 of 95.
- Destination alpha read from the frame: CT32 its byte (REF); CT16 `0x80` when bit 15
  is set, else 0, and CT24 `0x80` (**DOC**: no blend with Ad on those frames was
  captured).
- **The alpha written is the source alpha, never a blended value.**
- PABE: blend only where As bit 7 is set; other pixels take the source unblended.
- COLCLAMP 1 clamps each channel to 0..255; COLCLAMP 0 keeps the low 8 bits (wraps:
  subtractive blends rely on this or on the clamp, so get it per draw).

### 8.6 Dither and 16-bit frames — REF

- Only on 16-bit frames with DTHE 1. **Triangles, lines and points dither; sprites do
  not** (IIP 0 or 1). A CT32 frame ignores DTHE.
- `C + DIMX[y & 3][x & 3]` (window coordinates, signed 3-bit entries), applied after
  the blend and before COLCLAMP's clamp or wrap, then `>> 3`.
- CT16 store: R, G, B `>> 3`; alpha bit = bit 7 of the written alpha.
- Cost of an untested assumption: the first write-up said points do not dither because
  no capture had drawn one; the capture showed they do (2,164 values in one test).

### 8.7 FBA, FBMSK, format conversion — DOC+REF

- FBA 1 ORs 0x80 into the written alpha, with or without blending, after the alpha
  test.
- FBMSK bits keep the destination bits. On a 16-bit frame the mask is taken from the
  top five bits of each 8-bit channel mask and bit 31 (**DOC**; measured on CT32).
- RGB_ONLY / FB_ONLY interact with FBMSK as extra kept bits.

## 9. Display read circuits (pixel-level only)

Presentation rules live in [display_and_fields.md](display_and_fields.md). What a
pixel comparison needs:

- **Go by SMODE2's bit values, not its mode names** (INT bit 0, FFMD bit 1): source
  documents disagree on whether FFMD 1 is called "field" or "frame" mode. With INT 1
  and FFMD 1 every framebuffer line of a half-height buffer is read in each field
  (Extermination example: 512 x 224 buffers shown as 448 lines). DOC.
- The displayed buffer is the one DISPFBn names (FBP, FBW, PSM, DBX/DBY); DISPLAYn
  places it (DX/DW in video clocks, MAGH + 1 clocks per pixel; DY/DH in lines);
  BGCOLOR shows elsewhere. DOC; values confirmed in the reference at 19 points.
- **With one read circuit enabled, no framebuffer alpha reaches the picture**: compare
  RGB only. PMODE's blending of two circuits (MMOD, ALP, SLBG): **DOC**, not
  modelled; fault on any PMODE other than the one measured rather than guess.
- **A GS pixel (x, y) of a field drawn with OFY = base + 0.5 shows the scene point
  (x, y + 0.5)**: account for it when comparing against anything that is not the GS
  field itself (4.5).
- A frame is comparable only with: the same tick, the same field phase, each side's
  own drawing buffer, and a complete field. A field-phase mismatch looks exactly like
  "the renderer differs" (most pixels off by a little everywhere); numbers and the
  pairing method are in [gs_conformance_method.md](gs_conformance_method.md) section 5.

## 10. What the model refuses (strict mode)

Project convention: the faithful profile runs **strict** and faults the scene on any
refusal, so an unmeasured feature can never silently become "original" pixels. This
list is also your measurement backlog for a new game:

- PRIM AA1 and FIX; attributes from PRMODE (PRMODECONT.AC 0);
- MXL > 0, MMAG != MMIN, mipmap MMIN;
- T8H / T4HL / T4HH textures; CT24 / CT16 textures (TEXA); CT16 CLUTs; CSM2;
- textured lines; SCANMSK; CT16S / CT24 frames; Z16S; DATE on a non-CT32 frame; ZTE 0;
- local-to-local and local-to-host transfers (the port serves readback outside the
  rasterizer, 3.2);
- a span boundary no capture measured, where it could change a pixel (6.4).

Context 2 (the `_2` registers, PRIM CTXT 1) was refused until a game's own frames
drawn through it were compared bit-exact; the raster code is the same for both
contexts. PACKED descriptors 7 and 9 remain unmeasured.

## 11. Open residues (pin them by exact count)

| Class | Size | What is known |
|---|---|---|
| Triangle Z row start | 16,569 of 1,884,160 values; 14,694 are one LSB | Neither exact nor f32(1/A) set-up explains apex-top and flat-top triangles together; start offsets stay within 0.05 LSB |
| Z32 above 2^24 | 1,874 values off by 2..120 | binary32 has no integer resolution there |
| STQ on the grid path | up to 2 % of pixels of varying-Q triangles, 1/16 texel | relative noise about 2^-19, no structure by lane, block or row |
| UV triangles | 24 values in 5 tests | a neighbouring 1/16 texel; untried lead: binary32 accumulation along edges as for sprites |
| Gouraud start on an edge-exact row | 5 values | start one 1/128 low where the first pixel lies exactly on a non-dyadic left edge |
| Coverage below a far middle vertex | 3 pixels | shared non-dyadic edges not watertight in the reference |
| Gouraud lines | 9 values | within 0.002 of an integer, both directions |

Rule (project convention): record every open test with its exact count in the
conformance test, so *any* change of a count fails, improvements included. A game's
visible exactness then rests on which classes its draws use (Extermination example:
the world's surface class is colour-exact; its Z carries the one-LSB residue on
0.8..4.8 % of pixels).

### 11b. Status 2026-12: the table above is mostly closed

The port's `OPEN` residue table was emptied by the rules below, with one pin left (a Z24 / Z32
rounding item, `Z24_OPEN` in `tools/gs/test_gs_raster_reference.py`). Rules are compiler- and
emulator-specific: they describe the PCSX2 software renderer (the reference), measured by probes,
and are **unverified on a console**.

- **Binary32 triangle setup.** The apparent "noise" in STQ coordinates, Z and colour start is the
  renderer's binary32 triangle setup: factors over a binary32 determinant, a per-half base
  vertex, a stable Y sort, the left vertex of a top-tied pair; a binary64 stage after the
  factors; binary32 lane offsets with the 4-pixel block step added to each lane once per block
  (a drift that fits the block width's rounding, 4-lane vs 8-lane loops separate cleanly). Model
  the setup before calling residue random.
- **Triangle Z** uses the same binary32 setup factors as the texture coordinates (no step along
  the row when the three vertex Z are equal in binary32); **line colour** steps in binary32 one
  pixel at a time.
- **Short edge restart.** A rasterizer that restarts its long edge at the middle vertex's Y
  restarts the short edge too, from the top short edge's binary32 value there.
- **Q-constant STQ triangles** take the sprite path's fixed-point affine stepping (U and V in
  16.16, groups of four); the half-texel bias comes off the base vertex before the float sums
  (visible only just above a power of two). **STQ sprites** run the UV sprite fixed-point
  column/row machinery from f32(S/Q) x size at each corner (fixed-point truncation shows as
  errors up to ~0.01 of a 1/16 texel).
- **Address textures** (R = 16i & 255, G = i >> 4) under bilinear read S to 1/16 texel at Q = 1:
  a cheap sampler probe. Texture coordinates beyond 2^15 (1/16 texel) lose precision and from
  2^19 overflow an integer (every column reads texel 0): probe them.
- **Probe design that settled each rule:** put the alternatives on different pixels: planes
  whose values sit within rounding of an integer so the floor reads the order of the sums; a
  fast gradient's moire cannot separate start error from drift, so leave a sub-ulp residue per
  pixel so each row's reading flips once ("flip probes": S = cQ + R, c on the sampling grid,
  pins the arithmetic to ~1/8 ulp). Once a step rule is known every pixel of a row bounds the
  row's start, so start hypotheses become millisecond interval checks and wrong step rules show
  as inconsistent rows. Score candidates with numpy over the suite's recorded register writes
  first, pin each row's unknown as an interval, port only the winner to C. Design a held-out
  capture by differential selection: render candidate packets through the C model and through
  each mutant, keep the ones that differ, add controls. ctypes caches dlopen by path: copy each
  variant build to a unique path.

## 12. Implementation hazards that change bytes


- **Pin floating-point contraction off** (`-ffp-contract=off`) for the rasterizer
  before measuring anything: several rules are defined by *separately rounded*
  binary32 operations, and a compiler that fuses `a*b+c` changes pixels without
  failing designed tests whose values happen to be dyadic. Compiler behaviour (Apple
  clang fuses by default; 13 sites in the draw path).
- Binary32 where the rule says binary32, binary64 where it says double, integer
  elsewhere. "Close enough" float set-up is exactly what the residues of section 11
  look like.
- Use 128-bit (or carefully split 64-bit) integers for edge and plane numerators:
  12.4 coordinates times 8.7 scales overflow 64 bits on large triangles.
- `>>` on negative values must be an arithmetic shift (floor) in blend, fog and
  bilinear; division in the lane/step rules truncates toward zero. Both conventions
  appear; mixing them up costs one LSB on negative gradients only.
- Optimizations must be proven byte-identical against the plain path (a random
  whole-memory differential plus planted mutants), never against "the tests still
  pass". Details and the list of what was safe:
  [../recomp/render_architecture.md](../recomp/render_architecture.md) section 7.
- A mutation check of the model (28 single-rule mutants, all killed) is what showed
  which rules the conformance set really pins; do one before trusting a green suite.

## 12b. Exact SIMD span loops (no byte may change)

Evidence: port `docs/PERFORMANCE.md` P24-P25, `GS_EXACT.md` 5.5; library `runtime/gs/em_gs_simd.h`.

1. Write the vector code once on the GCC / clang generic vector types (`vector_size`,
   `__builtin_convertvector`, `__builtin_shufflevector`): the same source is NEON on arm64 and
   SSE2/AVX on x86-64, a compiler without them keeps the scalar loops, and a `-D` that forces
   the portable form of every native intrinsic gives a second build for the test to compare.
2. **Vectorize the arithmetic only; keep memory scalar**: read the block's Z words, then frame
   words and texels, compute four lanes, write frame then Z. That reorders reads and writes
   inside a block, so prove no pixel's write is another's read (textures come from a decoded
   copy; a primitive whose frame and Z pages overlap keeps the scalar loop). Lanes outside the
   span compute on a clamped in-span address and write nothing.
3. Exactness recipes: `(x*y)>>n` in 16-bit lanes is the doubling multiply's high half (SQDMULH)
   with operands pre-shifted so 2ab/2^16 = xy/2^n; clamp a double to the integer range before
   converting (truncation is then the floor); floor of a float quotient = truncate, then
   subtract 1 where the truncated value is above it; keep a clamp's two tests in the scalar's
   order (crossed bounds); float lanes need `-ffp-contract=off` exactly as scalar code does.
4. Proof kit: a seeded random differential over all of VRAM (scalar = blocks = blocks under the
   per-primitive self-check, several band counts, both builds, sanitizers); planted mistakes
   (16 of 20 caught; the other 4 removed clamps no scalar pixel reaches, which a counter in the
   scalar loop showed); dumped real frames replayed in each form; picture hashes of whole
   routes. Keep the model struct's size fixed if frame dumps embed it (an off switch as a bit of
   an existing field, counters thread-local).
5. Result: 1.6x on the span loops (not the 2-4x guessed: swizzled gathers/scatters and exact
   triangle setup stay scalar), workers' CPU -30 %, energy a tick -18 %.

## 13. Checklist for a new game

1. Dump the GS state your game actually uses (a census over captured frames: PSMs,
   TEX1, TEST, ALPHA, PRIM bits, contexts, transfers). Everything outside the measured
   set above is a probe to write first.
2. Re-measure layout and transfers on your reference build (an afternoon with
   `../../tools/gs/`), then run the shipped conformance packets against the model.
3. Decide and record which emulator build is the pixel reference; re-run the suite on
   it. Record renderer differences as probes (4.6).
4. Replay whole captured GS lists of the game through the model against the
   original's memory before binding it into the port: live frames contain gradients
   and state orders no designed test thought of (6.1).
5. Keep strict mode on in the faithful profile; each refusal is a measurement task,
   not something to "allow".
6. If the game reads the GS back (3.2), find that first: it turns pixel exactness into
   game-logic exactness.

## Sources

- Port `docs/GS_EXACT.md` 3.1, 3.3, 3.6, 4.5, 5.5, 7 part L, 8.1; decomp inbox lines 2026-12-07/08 `gs-model` 1-7.

- port `docs/GS_EXACT.md` (sections 1-8, 9 "Strict mode, residency", 10 "Like with
  like", 11), `src/gs/em_gs_raster.h`, `src/gs/em_gs_raster.c`, `src/gs/em_gs_frame.c`,
  `src/gs/em_gs_display.{h,c}`, `src/gs/em_gs_world.{h,c}` (readback),
  `docs/FIDELITY_FEATURES.md` ("the flare follows the drawn depth"),
  `tools/test_gs_raster_reference.py`
- decomp `docs/GS_CONFORMANCE.md` (sections 4-6, 8-10), `docs/PCSX2_FORK_GS_DIFF.md`,
  `docs/FINDINGS.md` ("GS-VRAM-to-EE readback driver")
