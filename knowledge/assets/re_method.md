# Asset format reverse-engineering: the method

Use this when you open a new PS2 disc and need to turn its files into understood,
extractable and re-packable formats quickly. It gives the order of attack, the three
sources of truth and when each one settles a question, the proofs that count, and the
mistakes that cost the first project days. Format specifics live in the sibling docs.

All claims are *project convention* (how the Extermination project worked) unless marked
*PS2 fact*. Evidence is named per rule.

## 1. The rules that matter most

1. **Read the loader, do not guess from bytes.** A table's fields are whatever the code
   that consumes it reads. Byte-pattern inference gives a parse that tiles and is still
   wrong.
   *Symptom:* extracted files that "mostly work", role labels that disagree between two
   tools, a field described as "flags" whose bits look like small counts.
   *Extermination example:* the first archive extractor read three count fields as flag
   bits and cut resident files from the region start; the loaders address them from a
   separate resident base. Every label was shifted for the regions with a non-zero base.
   **Cost:** the wrong labels lived for months in ~600 extracted files and in every doc
   that cited them, until port-side asset docs disagreed with them (decomp
   `docs/REPACK.md` "Archive format and corrected labels").
2. **Every extractor gets a matching repacker, and the proof of understanding is a
   byte-identical no-op round trip** (unpack → pack → same SHA-256), on the real disc,
   for every instance of the format. A decoder that only reads can hide a wrong field
   forever; an encoder cannot. See [archives_and_tables.md](archives_and_tables.md).
3. **Exact tiling proves the cuts, not the meaning.** "Regions tile the data file and
   files tile each region with no gap or overlap" is a strong structural proof and a
   cheap first gate. It says nothing about what each piece is (rule 1's example tiled
   perfectly).
4. **A label is not evidence.** A file id, a function name, a doc sentence or a comment
   is a lead. A finding counts when the decoded data matches the running original
   (memory, GS state, a capture) or an executed original routine.
5. **Record negative results with the reason they fail**, so nobody repeats them
   (example: palette recovery by image-coherence scoring, see
   [textures_clut_gs.md](textures_clut_gs.md) "False trails").
6. **Nothing disc-derived leaves the user's machine.** Tools read the user's own files at
   run time (including tables inside the user's ELF); outputs go to ignored folders;
   docs describe layouts and cite addresses, never bytes or game text.

## 2. Order of attack

Cheapest and most enabling first. Each step unblocks the next.

| # | Target | Why now | Tool to start from |
|---|---|---|---|
| 1 | Disc inventory: every file, LBA, size, padding, both file systems | minutes; names the archive, streams, overlays, dummy file | `tools/repack` `inventory` ([disc_iso_udf.md](disc_iso_udf.md)) |
| 2 | Lossless ISO unpack/pack round trip | needs no format knowledge; everything later plugs into it | `tools/repack/iso.py` |
| 3 | Main archive: index → regions → files, exact tiling | everything else is inside it | `tools/assets/extract_data.py` as a pattern |
| 4 | Signature census over the extracted files and the overlays | tells you which formats exist and where (and where they do not) | `scan_overlay_assets.py`, a `vram_residency`-style scan |
| 5 | Textures as index sheets (grayscale) | swizzle is hardware, provable without the engine | `extract_textures.py` |
| 6 | Streamed audio (music/voice) | raw ADPCM, self-verifying interleave test | `audio_export.py detect-interleave` |
| 7 | Static geometry, then skinned geometry | record validators make walkers robust | `extract_models.py` patterns |
| 8 | Animation containers | need the skeleton and a live pose to confirm | `anim_decoder.py` |
| 9 | Sound banks (tone records, pitch) | needs the sound driver's loader in the decomp | `audio_export.py sfx` |
| 10 | Texture **colour** (which palette goes with which texture) | needs the runtime TEX0 values, i.e. the engine | `clut_pair.py`, a GS dump |
| 11 | Collision, placements, fonts, UI, text tables | each needs its consumer function read first | per tool |
| 12 | Repackers per format, then mod packs | only after the forward decoders are trusted | `tools/repack` |

Flag the cheaper parallel win at every planning point: extraction and viewer tools give
modding value long before the code is matched, and steps 1 to 6 need no decompiled code.

## 3. Three sources of truth

| Source | Good for | Limits |
|---|---|---|
| **Static bytes** (the files) | tiling, signatures, censuses, invariants (unit quaternions, permutation tables) | cannot tell roles; ambiguous strides |
| **The consumer code** (decomp C, or the function's behaviour read from the user's local split) | field meaning, counts vs flags, addressing rules, limits (buffer sizes, bit widths) | the function must be found first: search for the magic, the table address, or the file-open call |
| **The running original** (emulator memory, GS state, GS dump, save state) | confirming a field byte-for-byte; runtime-built data that is not on disc (palettes, matrices) | one frame, one state; offsets inside emulator files must themselves be verified |

Use them in that order of cost, and close each finding with the strongest one available:

- Find the table from the loader: locate the function that reads the index (file-name
  string, sector-read call, magic compare), read which fields it uses and how it adds
  them. Extermination example: the corrected archive rule "address = descriptor offset +
  resident start + entry offset" came from four loader functions, not from the file.
- Confirm against memory: load the file through the game, read the consumer's struct in
  EE RAM, compare with your decode. Extermination example: a keyframe channel was
  accepted when its decoded value equalled the live node's quaternion component
  byte-exactly on nodes with clean channels (decomp `docs/FINDINGS.md` "id 0x74 prefix
  is ANIMATION, not geometry").
- When data is built at run time, capture the output and reproduce it from the disc
  later (section 6).

## 4. Tell-tale signatures of a wrong parse

*Project experience; each one hid for at least a session.*

| What you see | What it usually is |
|---|---|
| Decoded coordinates saturate the whole numeric range, with one thin coherent line in the noise | wrong stride or field offset (misaligned records) |
| One byte is the same value (e.g. `0x3F`) in every record | the exponent byte of a float in a narrow range; your integer fields overlap a float |
| A "vertex id" that steps by +2 and restarts irregularly | key times of a sparse keyframe track |
| A structure that needs "warm-up" or "stitch" records to explain | you are reading a different kind of data (animation read as geometry) |
| A field that works as a selector only "within ±2 of the count" | a coincidence; test it by rendering or by the consumer code |
| A count that fits only if a table is "28 entries for 317 blocks" | the table belongs to another structure straddling the region |
| One candidate wins a scoring search for every unrelated input | the score measures a generic property, not the binding |
| Reads from an emulator blob that are "plausible but never exact" | wrong base offset into the blob (section 5) |

Extermination example of the worst case: a "per-bone object-space vertex stream" was
documented as CONFIRMED, exported to glTF and "seen posed in Blender", and was in fact
animation keyframes misread at byte offsets. **Cost:** about two weeks passed before it was overturned, and the exporter work
built on it was void. The fix came from reading the live node structs, not from more static
analysis.

## 5. Verify your instruments

- **Emulator file offsets are findings too.** *Tool behaviour (PCSX2 v9 save state):* the
  GS local memory inside the GS freeze blob is followed by 84 bytes of state; the first
  tool assumed it ended at EOF, so every VRAM read was skewed by 84 bytes. Because 84 is
  a multiple of the 4-byte palette entry, palettes still "looked right". **Cost:** a week
  of colour conclusions measured on shifted windows; all had to be re-verified.
  Fix that generalizes: anchor the base by simulating a known disc upload through the
  swizzle and finding it byte-exactly in the blob; keep one constant as the single source
  of truth; add a regression gate that scores the formula against a content-based
  detector.
- **Keep tool output out of the corpus you scan.** A disc-wide blob collector that also
  walked the tools' own output folders matched its own exports (fixed by an explicit
  skip list).
- **Validate a table before trusting it.** The PSMT4 swizzle tables were accepted only
  after checking they form an exact permutation of a page; the PSMT8 path was checked
  byte-identical against the standard combined unswizzle.
- **A structural test is not a shape test.** The glTF gate checked accessor bounds and
  unit normals; it passed while the geometry was garbage. Add one check that looks at
  the result (a render compared with a capture, or a decoded value compared with RAM).

## 6. Capture first, disc second

Runtime-built assets (palettes, composed atlases, font strips, first-frame object state)
are quickest to obtain from an emulator capture. End users do not have captures, so a
port that ships needs each one re-derived from the disc.

Do it in two passes (*project convention; evidence: port `docs/DISC_TEXTURES.md`*):

1. **Capture-derived exporter** first: decode from GS memory / EE RAM of a recorded
   state. Fast, and it gives a reference file.
2. **Disc-only exporter** later: model what the original does between the disc and that
   memory (which index descriptor, which sections, which upload order, which resource
   slot) and rebuild the same memory image from the disc. Accept it only when its output
   is **byte-identical** to every capture-derived file.

Keep the capture path afterwards only as a check that runs over recorded captures when
they exist. What a capture supplies sorts into four classes (placed disc bytes, a few
run-time numbers, GS memory, verification only); the patterns that replaced each one,
the release gate "every asset from the disc alone" and its one-command proof are in
[disc_only_assets.md](disc_only_assets.md).

Attribution rule used there: a texture belongs to an upload when its decode reads only
that upload's blocks and equals the full decode. The disc-only model is itself checked by
running the original loader routines, unmodified, under an instruction-level oracle over
recorded memory, including synthetic index descriptors built at test time to exercise
the branches the real data never takes (two sections, non-zero resident offset, nested
blocks, gaps). Every section size differs in those fixtures so an index slip moves a
section and fails.

## 7. Proof ladder for an asset pipeline

Each rung is cheaper than the next; none replaces the one above it.

1. Synthetic fixtures authored in the test (no disc data): parser, relocation, rejection
   paths. Seconds. These are the only tests that can be committed and run anywhere.
2. Real-disc no-op: every instance of the format unpacks and repacks to identical bytes
   (opt-in, behind an environment switch that names the user's disc).
3. Real edit, re-read through the **independent** forward decoder that existed before
   the repacker (the old extractor is the oracle for the new encoder).
4. Controls: a one-byte edit changes exactly one output byte; grow/shrink moves only
   what it should; a second-generation unpack/pack is identical.
5. Cold boot of the rebuilt disc in the emulator: the edited data is observed loaded
   (read the live resource) and visible (screenshot diff confined to the expected
   rectangle). See [disc_iso_udf.md](disc_iso_udf.md) "Boot test".
6. The port: re-export from the edited disc and run its headless capture.

State what a proof does not show ("a WAV round trip is not playback"; "a viewer render
is not runtime compatibility").

## 8. Census tools

Counting everything once ends arguments and finds outliers.

- Upload census: every GS upload on the disc with destination, format and size.
  Extermination example: 113 uploads at 5 destinations, all PSMCT32, zero palette
  uploads, which settled that palettes are never shipped as upload packets.
- Overlay scan: signatures inside code modules (counts only). Result there: none, so all
  assets live in the archive and streams.
- Residency map: which file uploads which GS page, cached, shared by every exporter.
- Reference censuses for cut content: [cut_content_method.md](cut_content_method.md).

A census is a tool with a cache key (corpus size/mtime signature), not a one-off script.

## 9. One doc per area or asset group

When the same exporters run for many levels, each level gets a short doc with the same
sections: outputs, tools, how each asset is derived and checked, checker/controls,
findings, binding (what the port loads), known gaps, reproduce commands.
Extermination example (port `docs/AREA00_ASSETS.md`): the doc starts by proving *which*
sub-state the captures had loaded, by comparing each candidate load map with RAM (the
right one differed in a few hundred 16-byte rows, the wrong one in about 225,000).
Do that check before decoding anything from a capture.

## 10. Time sinks, ranked

Spans are calendar time between the dated entry that introduced the mistake and the one
that fixed it in the findings log (other work ran in between; they are not effort).

| Sink | Span | What would have avoided it |
|---|---|---|
| Wrong archive labels (counts read as flags) | ~4.5 months | read the loader before naming fields; write the repacker early |
| Palette binding hunted offline (disc blobs, brute force, lit/unlit captures) | ~16 days | search for where TEX0 is built or stored first; capture a GS dump early |
| Animation read as geometry ("confirmed" per-bone vertex stream) | ~15 days | read the live struct in emulator memory before building exporters on a static decode |
| Sound-bank "sample rate" searched in the header | ~14 days | the rate is a pitch computed by the driver; read the note-on path |
| 84-byte GS blob offset | ~7 days | anchor the instrument against known content |
| Rebuilt ISO assumed identical because the loadable code matched | found at the first whole-image hash | hash the whole image; see [disc_iso_udf.md](disc_iso_udf.md) |

## Sources

- decomp `docs/REPACK.md`, `docs/REPACK_INVENTORY.md`, `docs/MODDING.md`
- decomp `docs/FINDINGS.md`: "DATA.DAT / INDEX.IDX archive", "Textures" (all
  subsections), "Texture COLOR recovered", "CHARACTER TEXTURES SOLVED", "Live bone-NODE
  array + vertex-record layout is WRONG", "id 0x74 prefix is ANIMATION, not geometry",
  "Anim decoder VALIDATED", "OVERLAY/AREA*.BIN" (embedded-asset scan)
- port `docs/DISC_TEXTURES.md`, `docs/AREA00_ASSETS.md`, `docs/LEVEL_ASSET_DELIVERY.md`
- decomp `tools/extract_data.py`, `tools/vram_residency.py`, `tools/scan_overlay_assets.py`,
  `tools/repack/test_*.py`
- project memory: `label-is-not-evidence`, `walls-are-usually-our-bugs`
- port `docs/DISC_ONLY.md` (the disc-only conversion, 2026-12-07)
