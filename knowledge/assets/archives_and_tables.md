# Container archives and index tables: decode, repack, relocate

Use this when a game keeps its assets in one or a few big container files with an index
(in a separate file, in the container header, or inside the executable) and you need to
extract every member, then rebuild the container so the game still loads it, including
after members change size. Reference implementation: `tools/repack/archive.py`,
`tables.py`, `streams.py` ([README](../../tools/repack/README.md)).

## 1. Patterns to expect on PS2

*Project experience from one game plus general PS2 practice; treat as a checklist of
hypotheses, each to be confirmed against the loader.*

| Pattern | How to recognize it | What it implies for repacking |
|---|---|---|
| Index file + data file (`*.IDX` + `*.DAT`) | index size is a multiple of 2,048; one fixed-size descriptor per sector or per row | keep the index layout fixed; rewrite offsets/sizes only |
| Sector-addressed members | offsets are multiples of 2,048, or stored as LBA + sector count | every member start stays sector-aligned; pad between |
| Offset/size pairs with 24-bit or 16-bit fields | `offset` packed with a role byte in one word | hard growth limits; check them before writing |
| Role/ID tags | a small ID per entry | an ID names a **role** in the load set, not a format; the same ID holds different formats in different regions |
| Nested descriptors | sub-blocks at a fixed stride inside the index sector | nesting depth is fixed by the loader; do not invent levels |
| Load-time sections vs resident files | separate lists: data uploaded and discarded (sound to the SPU, textures to the GS) and data that stays in RAM | different addressing rules and different alignment per list |
| Tables in the executable | cue tables, LBA tables, file-name tables in `.data`/`.rodata` | a resize needs a patch of the freshly built ELF in the same build (section 6) |
| Compression | **none found in the first project** (*measured: every member round-trips raw*); other games use LZ variants per member | **unverified here**: if present, keep the original compressed bytes for unchanged members and only compress edited ones, because a re-compressor rarely reproduces the original stream |

## 2. Decode order

1. **Tile first.** Parse the index into regions, assert the regions cover the data file
   in physical order with no gap or overlap, then assert each region's members cover it.
   Any gap gets an explicit padding member; never assume trailing zeros are expendable.
2. **Then read the loader** for the meaning of every field (see
   [re_method.md](re_method.md) rule 1). Check in particular:
   - which base each offset is relative to (file, region, a "resident start" inside the
     region);
   - which fields are counts and which are flags;
   - whether an offset field is actually used (some stored offsets are ignored and the
     loader walks consecutively);
   - where the last member ends (region end, not "base + region length").
3. **Name loose files by structure, not by guess**: region, table ordinal and role ID
   (`f00_id43.bin`), separate names for upload sections (`sound00.bin`,
   `transient00.bin`). A name that encodes a guessed format will be wrong later.
4. **Write the manifest** with everything needed to rebuild: for each region its
   descriptor location, original offset/size and counts; for each member its table
   location, offsets, size, role and SHA-256; the physical order of regions and gaps.

Extermination example (decomp `docs/REPACK.md` "Archive format and corrected labels"):
56 index sectors, 85 descriptors (81 non-empty regions) covering all 246 MB of the data
file; 674 loose spans (583 resident files, 35 sound sections, 56 transient upload
sections). Address rule: `data address = descriptor offset + resident start + entry
offset`. The first extractor had 603 "files" from a different, wrong reading of the same
bytes, and both readings tiled.

## 3. The repack design that worked

**Keep a verbatim template of the index and patch only the fields you understand.**

- The unpacker stores the complete original index as `index.template.bin` (ignored,
  hash-checked). The packer re-parses it, checks the manifest against it, and writes
  offsets, sizes and counts into a copy. Unknown descriptor bytes, table slack and
  padding survive exactly.
- Users edit payload files, never the template or the manifest.
- A no-op pack reproduces both files byte for byte, including non-zero padding.
- The packer re-parses the index it just built (structure, bounds, tiling) and publishes
  both files atomically only if that passes. Member-level read-back (re-unpack and
  compare every loose file) is done by the tests, not on every pack.

Why not regenerate the index from a schema: you would have to understand every byte to
reproduce it; the template needs only the fields that move.

## 4. Relocation rules when a member changes size

Implemented and proven (+37 bytes, −13 bytes, whole sectors, second-generation repack
identical; decomp `docs/REPACK.md` "Editing boundaries", "Verification"):

1. Members may change by **individual bytes**. Record exact byte lengths in the index;
   keep alignment by inserting explicit zero padding **outside** the member spans.
2. Alignment is per boundary kind, taken from what the loader requires: each physical
   region start, each upload-section start and the resident base at 2,048 bytes there.
3. After a size change, update every later absolute offset, each affected region's
   length and resident start, section offsets and sizes, and the anchors of empty
   descriptors that mark a boundary.
4. Existing padding bytes stay in order; a padding member may grow to absorb new
   alignment.
5. **Aliases**: when a section describes bytes that already belong to a member (a
   "resident upload" that aliases a file), do not export it twice; resizing the member
   updates the section. If a section boundary falls *inside* a resized member, reject
   the edit as ambiguous.
6. **Field widths are limits**: check 24-bit offsets, 32-bit container fields and the
   file system's limits before writing; report the limit that failed.
7. **Adding a member**: only into existing table slack, only overwriting zero bytes,
   only a role the region does not already have; update the count. Removal, new
   regions, new upload groups and deeper nesting were not supported. Keep additions in a
   separate `edits.json` so the original manifest stays immutable; a re-unpack of the
   result yields an ordinary tree that needs no edit metadata.
8. A structurally valid new entry is not bound to anything: the game's code must know
   the role ID to use it.

**Container alignment is not asset validity.** The archive layer fixes offsets between
members. It cannot fix what is inside one: internal pointers, 16-byte DMA alignment,
internal length fields, memory budgets (SPU RAM, GS memory, heap) and the size
assumptions of the members that follow in RAM. Each format editor owns those
([textures_clut_gs.md](textures_clut_gs.md), [audio_formats.md](audio_formats.md),
[models_animation.md](models_animation.md)).

## 5. Text and other relocating tables

The same template design scales down to tables inside one member.

Message tables (`tables.py`): strings ⇄ JSON, with every offset the format stores
rewritten on pack (both copies of each string offset, native and terminated lengths,
total sizes, group offsets and their scaled copies, padded lengths).

Rules that generalize:

- **Bytes, not characters.** Export text through a one-to-one byte mapping (Latin-1 in
  JSON) and say so; it is not a Unicode promise. A new language needs glyphs in the font.
- **Preserve opaque control records**; expose only what you can relocate (there: style
  anchors as `segments`). Refuse conflicting edits (`text` and `segments` both changed).
- **Limits come from the consumer code, not from the data**: scratch-buffer sizes in the
  renderer bound a line (there 128 bytes including the terminator); a staging-strip
  width is a batch size, not a line cap. A decomp array declaration is not evidence of
  an engine limit; read the function.
- Relative bases differ per field ("offsets are relative to the table + its first word,
  not to the header"): verify each against the real tables with the no-op round trip.

## 6. Tables that live in the executable

When a table in the boot ELF describes disc content (cue start sectors, lengths), an
asset edit is also a code-side data edit.

Do this (*project convention; `streams.py`, `disc_edits.py`, `build_disc.py`*):

1. Read the table from the **user's ELF** at run time, through the ELF program headers
   (map the table's address to a file offset by finding the load segment that contains
   it; refuse ambiguous or truncated mappings). Never embed the table in a tool.
2. The format editor emits a **bundle**: the complete new stream plus a small JSON of
   row edits, bound to the original stream hash and the table hash.
3. The disc build compiles and links the executable fresh, verifies it still matches,
   **then** applies the row patch to the fresh ELF: only the approved fields of existing
   rows (there the first three words of each 16-byte row: sector, byte offset, length),
   never counts, flags or anything else. Baseline boot, patched boot and a
   changed-rows receipt are kept separately.
4. The ISO writer accepts the stream resize only when it arrives with that verified
   patch (see [disc_iso_udf.md](disc_iso_udf.md) rule 5).
5. A shareable pack carries only the changed lengths; offsets and unchanged rows are
   rebuilt from the recipient's own ELF.
6. Patches from different features must not overlap; the build refuses overlapping
   changed-byte ranges instead of choosing a winner.

Longer term the clean answer is `source_build`: the table is data in the decomp's C or
data sections, so a build that owns the table can regenerate it. Until the table is
matched as source, patch the linked output under a named, reviewed policy.

Consumer-side consequence: any other tool or port exporter that pins the whole ELF hash
will reject the patched ELF (correctly). It must switch to "original hash after
normalizing the approved fields" ([modding_pipeline.md](modding_pipeline.md) section 6).

## 7. Checklist before calling an archive "done"

- [ ] Regions and members tile the container exactly; padding is explicit.
- [ ] Every field's meaning cites the loader function that reads it.
- [ ] No-op unpack → pack gives identical SHA-256 for every container file.
- [ ] One-byte control changes one container byte and no index byte.
- [ ] Grow and shrink by odd byte counts; second-generation repack identical.
- [ ] Re-extraction through the older, independent extractor (where spans are equal).
- [ ] Limits enforced with a message that names the limit.
- [ ] The rebuilt disc boots and loads an edited member (boot test).
- [ ] Legacy extractor labels are marked superseded wherever docs cite them.

## Sources

- decomp `docs/REPACK.md` ("Archive format and corrected labels", "Manifest schema and
  preserved layout", "Editing boundaries", "Message tables", "Music, dialogue and
  movies", "Verification")
- decomp `docs/FINDINGS.md` "DATA.DAT / INDEX.IDX archive", "Asset taxonomy"
- decomp `tools/repack/archive.py`, `tables.py`, `streams.py`, `disc_edits.py`,
  `build_disc.py`, `test_archive.py`, `test_tables.py`; `tools/extract_data.py`
- decomp `docs/REPACK_PORT.md` "Boot acceptance and cue-table patches"
