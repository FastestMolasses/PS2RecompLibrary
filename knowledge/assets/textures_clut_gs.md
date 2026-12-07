# PS2 textures as assets: uploads, swizzle, CLUTs, PNG round trip, upgrades

Use this when you need to find a PS2 game's textures on disc, decode them (indices and
colour), export them to PNG, write them back losslessly, or replace them with larger
ones. It covers storage and editing. How the GS **draws** with them (exact sampling,
alpha tests, blending) is in `knowledge/ps2/` (GS docs); runtime palette effects are a
port concern.

Tools: `tools/assets/extract_textures.py` (address functions), `clut.py`, `gs_vram.py`,
`clut_pair.py`, `tools/repack/textures.py`, `png.py`.

## 1. How textures reach the GS

*PS2 hardware fact (public GS documentation and homebrew references; exercised by the
tools' round trips).*

- GS local memory is 4 MB, addressed in 256-byte **blocks** (a block pointer times 256 is
  a byte address) and 8 KB **pages**. A texture is not a file format: it is whatever a
  host→local transfer wrote there, read later through a `TEX0` register value.
- An upload is four register writes then pixel data: `BITBLTBUF` (0x50: destination
  block pointer DBP, buffer width DBW in 64-pixel units, destination format),
  `TRXPOS` (0x51), `TRXREG` (0x52: width, height), `TRXDIR` (0x53: 0 = host to local),
  then a GIF tag in IMAGE mode whose NLOOP counts 16-byte quadwords of pixel data.
- On disc those usually sit inside a DMA/VIF envelope (a DMA tag, a VIF DIRECT code, the
  GIF A+D packet, the IMAGE tag, the payload). The envelope's counts (DMA QWC, VIF
  DIRECT count, IMAGE NLOOP) all depend on the payload size.
- `TEX0` names what to sample: TBP0 (bits 0–13, block pointer), TBW (14–19, width in 64
  texel units), PSM (20–25: 0x13 = PSMT8, 0x14 = PSMT4, 0 = PSMCT32), TW/TH (26–29,
  30–33: log2 size), then colour function bits, CBP (37–50: palette block pointer), CPSM
  (51–54), CSM (55), CSA (56–60), CLD (61–63: palette load control).

- Container formats: the first project's game used raw upload packets, no TIM2 (`TIM2`
  magic, a Sony container with a header per picture and optional mipmaps) and no other
  wrapper. **Unverified here:** TIM2 handling; if your game has it, the header gives
  size, formats and palette directly, and sections 2–3 still describe the pixel data
  whenever it is stored pre-swizzled.

## 2. Swizzle: the upload format and the texture format differ

*PS2 hardware fact; verified here because the address functions are exact permutations of
a page and the PSMT8 path equals the standard combined unswizzle byte for byte.*

- Each pixel format has its own page/block/column arrangement of GS memory.
  `psmct32_word(x, y, pages_per_row)`, `psmt8_byte(...)` and `psmt4_nibble(...)` in
  `extract_textures.py` give the memory address of a pixel in each format.
- Games commonly **upload indexed textures through a PSMCT32 transfer** (the fastest
  path) and sample them as PSMT8 or PSMT4. The file then holds the indices in a
  scrambled order. To decode: place the transfer's 32-bit words at their PSMCT32
  addresses, then read each texel at its PSMT8/PSMT4 address.
- Footprint: a `w × h` PSMCT32 transfer covers the same memory as a `2w × 2h` PSMT8
  image (a PSMCT32 page is 64×32 pixels, a PSMT8 page 128×64, a PSMT4 page 128×128).
- To encode, build the permutation once per (width, height, DBW) and scatter; assert it
  covers every byte exactly once (`textures.py` `_permutation`).

*Symptom of a wrong swizzle:* blocky shuffled tiles with correct local detail.
*Symptom of the right swizzle on an atlas:* a clean sheet that looks like a jumble of
unrelated images, some flipped or rotated. That is a packed atlas, not a decode error.

## 3. Palettes (CLUT)

*PS2 hardware fact unless marked.*

- A PSMT8 texture samples a 256-entry palette, a PSMT4 texture a 16-entry one, at block
  CBP. With a PSMCT32 palette in CSM1 mode, the 256 entries occupy a 16×16 PSMCT32
  region whose entries **8–15 and 16–23 of every 32 are swapped**; a 16-entry palette is
  the first 8×2 region. Since the region is itself PSMCT32 memory, entry `i` of a
  16-entry palette sits at word `[0,1,4,5,8,9,12,13,2,3,6,7,10,11,14,15][i]`.
  `palette_address` in `tools/repack/textures.py` implements both.
- **Alpha is 0..0x80**: 0x80 is opaque. For PNG, export `min(255, a * 2)`; on import
  accept even values and 255, map back with `(a + 1) // 2` capped at 0x80, and reject or
  explicitly quantize anything else.
- A palette-shaped blob heuristic (`clut.find_clut_candidates`): 1,024 bytes, every
  alpha byte ≤ 0x80, many entries at exactly 0x80, enough distinct colours. Useful for
  finding candidates; it does not tell you which texture uses which.
- *Project finding (one game):* indices were luminance-ordered, so an identity gray
  palette gives a faithful preview before any colour work. Check adjacent-index colour
  deltas on your game before relying on it.

## 4. Where the texture ⇄ palette binding lives

This is the question that costs the time. Look in this order:

1. **In the geometry**: the vertex or strip stream may carry the complete `TEX0` value
   per draw (texture pointer, format, size and palette pointer). Then the binding is
   static disc data. *Extermination example:* the first qword of every mesh record is
   the draw's TEX0; 102 distinct values in the player mesh gave 51 texture/palette pairs
   (each in two CLD variants), all confirmed in a GS dump.
2. **In code or tables**: sprite/UI code builds TEX0 from immediates or from a table in
   the executable. Find the sprite helper and read its callers.
3. **Only at run time**: an allocator assigns blocks as textures load. Then harvest the
   live values: scan EE RAM and VU1 data memory of a save state for qwords that decode
   as plausible TEX0 (expected PSM, TW/TH in range, TBW in {2,4,8,16}, zero CPSM/CSM/CSA
   as observed), or better, take a **one-frame GS dump**, which records every TEX0 write
   of the frame and contains its own VRAM snapshot.

Do the GS dump early. It answers "which TEX0 values exist, with what PSM" in one step.
*Extermination example:* a save-state harvest filtered on PSMT8 never saw the characters
because they are PSMT4; the dump showed it at once.

### False trails (recorded so they are not repeated)

| Attempt | Result | Why it fails |
|---|---|---|
| Find a palette upload next to each texture upload | none exist | palettes were never shipped as upload packets in that game; a disc-wide upload census proved it |
| A material field "indexes the palette" | disproved by test | per-material running counters correlate with palette counts by coincidence |
| Brute force: apply every palette-shaped blob to a sheet and rank by image coherence | **negative** (`clut_bruteforce.py`) | luminance-ordered indices make any monotone gray ramp win for every sheet; and an atlas has many sub-textures with different palettes, so "the sheet's palette" does not exist |
| Compare palettes resident in VRAM with disc blobs | zero exact matches, in a lit level and in flat menus | for the sprite/UI path the palette in VRAM is assembled per entry at run time; only its individual colours exist in RAM |
| Conclude "colour is not on disc" | **overturned** | true for the UI path, false for meshes (item 1 above). One path's answer is not the game's answer |

Write a wall as a mechanism with a scope ("the UI path builds its palettes at run time"),
never as a denial ("no disc binding exists").

## 5. Reading textures out of emulator state

- `parse_pcsx2_state.py` splits a save state; `gs_vram.py` reads the 4 MB local memory
  from the GS freeze blob.
- *Tool behaviour (PCSX2 save-state version 9, measured):* local memory starts at
  `len(blob) − 0x400000 − 84`, not at `len − 0x400000`. **Re-derive this for your
  emulator version** by anchoring: simulate one disc upload through the PSMCT32 swizzle
  and find its 8 KB pages byte-exactly in the blob. Keep the constant in one place and
  gate it (the first project's verify stage compares the formula with a content-scored
  detector).
- A one-frame GS dump holds the same freeze layout plus the packet stream. In the
  recorded frame every packet came through PATH1 (VU1), with no IMAGE uploads: all
  textures were already resident, so the dump's own snapshot was authoritative.
- A palette of 1,024 bytes spans four blocks; a block-granular scan reports each block
  as a hit. True palettes start on the allocator's alignment; neighbours are shifted
  views of the same data.

Then replace the capture: rebuild the same memory image from the disc and prove the
exports byte-identical ([re_method.md](re_method.md) section 6). When run-time state
chooses which textures a catalog holds (live owners, a page replay's keys), pin those
facts in a census with a digest of the final key set
([disc_only_assets.md](disc_only_assets.md) section 4.3).

## 6. Residency: one address, many textures

*Project finding, likely general.* VRAM is small, so the same destination block is reused
by many files at different sizes (one destination appeared with six different heights).
A block pointer alone does not identify a texture. Resolve it with the **load set**: the
uploads that are resident together for a given area, in load order (later uploads win).
Build one residency map for the whole disc and let every exporter use it, with
same-directory preference only as a fallback.

Cutting an atlas sheet into individual textures needs each texture's rectangle from its
consumer: the UV bounding box of the geometry that samples it
(`extract_subtextures.py`), or the TEX0 size when every texture has its own TBP0. Do not
segment sheets by image analysis.

A texture referenced by a material but uploaded by no file on disc is resident from
somewhere you have not modelled (boot data, a shared bank): leave it gray and count it,
do not guess.

## 7. PNG round trip that is lossless

Design used by `tools/repack/textures.py` (proven on 63 native files / 113 uploads:
identical bytes on no-op):

- **Index view by default.** With no known palette, export each upload as a grayscale
  PNG whose values are the native indices. Never invent colours.
- **TEX0 views when known**: an RGBA PNG per TEX0 plus a palette swatch PNG per
  (CBP, PSM). Views may overlap in memory.
- Keep a hash-checked **native template**; packing patches only the native bits that an
  edited pixel maps to. Unchanged pixels keep their original index even when several
  indices decode to the same colour (otherwise a no-op would rewrite duplicates).
- Overlapping views: collect bit-level patches and reject two edits that want different
  values for the same native bits.
- Quantization is explicit: `exact` (default) refuses a colour that is not in the
  palette and alpha that is not representable; `nearest` maps to the closest entry and
  reports how many pixels changed and the largest channel error. New colours go in by
  editing the palette swatch.
- The PNG codec needs no dependency (`png.py`); it stores channel values untouched (no
  gamma or colour-space conversion). Accept 8-bit non-interlaced only; reject the rest.

## 8. Resizing and replacing textures

Three different operations; keep them apart.

| Operation | What changes | Needs |
|---|---|---|
| Recolour / repaint at the same size | indices, palette entries | nothing else (section 7) |
| **Physical** canvas resize of an upload | the transfer's width/height and every envelope count: DMA QWC, VIF DIRECT count, IMAGE NLOOP, BITBLTBUF DBW, TRXREG, and the position of later packets in the file | a fully characterized envelope; limits: IMAGE NLOOP is 15 bits (32,767 qwords), DMA/VIF counts 16 bits, 4 MB memory, no new overlap with another upload of the same file; page-multiple sizes. It adds atlas space; no consumer uses it by itself |
| **Logical** upgrade (bigger texture or 16→256 colours on screen) | TEX0 values at every consumer, the layout of textures and palettes inside the owned VRAM range | a closed reference set of consumers, the footprint, the consumer's own limits (a sprite helper that computes UV = size×16 overflows the 14-bit UV at 1,024), and a code or table patch. Method: `tools/repack/texture_upgrade.py` docstring |

Rules for the logical case (*project convention; proven once, on a title menu: 256×128
16-colour → 512×256 256-colour, cold boot and live read-back*):

- Stay inside the VRAM range the module already owns; pay for growth by shrinking
  something else explicitly (there: four backgrounds reduced from 256 to 16 colours).
- The upload's physical size and the file size can stay unchanged while the logical
  layout inside it changes.
- If a profile's consumers cannot be closed (actor materials, textures resident across
  files), refuse the logical upgrade. In a native port the cheaper route is a
  replacement-texture hook keyed by the original TEX0 or content hash, which leaves the
  PS2 data alone (**unverified**: designed, not built, in the first project).

## 9. Fonts and UI atlases

Not every "texture" is in VRAM as a sheet. *Extermination example:* both fonts are 1-bit
glyph bitmaps resident in main RAM; the text routine expands the glyphs of each string
into a staging strip in VRAM and draws one batched sprite. The exporter builds its own
atlas from the glyph resources and takes advances from the text routine. Find the text
function before looking for a font sheet.

## Sources

- decomp `docs/FINDINGS.md`: "Textures" and its subsections ("Material → texture
  binding", "Global GS VRAM residency map", "Brute-force CLUT recovery — NEGATIVE
  RESULT", "Resident CLUTs from a live PCSX2 capture", "Neutral-lit MENU capture"),
  "Texture COLOR recovered — CLUT pairing rule + GS-VRAM offset fix", "CHARACTER TEXTURES
  SOLVED — marker qword IS TEX0", "LEVEL RENDER MESH", "UI FONT"
- decomp `docs/REPACK.md`: "Textures", "Texture size changes", "Logical title texture
  upgrades"
- decomp `tools/extract_textures.py`, `clut.py`, `clut_pair.py`, `clut_bruteforce.py`,
  `gs_vram.py`, `vram_residency.py`, `test_clut_layout.py`, `repack/textures.py`,
  `repack/png.py`, `repack/test_textures.py`
- port `docs/DISC_TEXTURES.md`
- port `docs/DISC_ONLY.md` ("disc-textures", "disc-shadows"), `tools/texture_census.py`
