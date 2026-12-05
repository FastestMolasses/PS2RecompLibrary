# PS2 disc images: ISO9660 + UDF, lossless unpack and rebuild

Use this when you need to list what is on a PS2 DVD image, take it apart into loose
files, and rebuild an image that is byte-identical when nothing changed and correct when
a file grows or shrinks. Tooling: [tools/repack](../../tools/repack/README.md) (`iso.py`,
`udf.py`). The in-place ELF/overlay patcher for the daily decomp loop is a different tool
(`tools/decomp/repack_iso.py`, see `knowledge/decomp/`).

## 1. What is on the disc

*PS2 fact* (public: ISO9660 / ECMA-119, UDF / ECMA-167; observed on the Extermination
disc):

- A PS2 DVD is a single-volume ISO9660 file system with 2,048-byte logical blocks and,
  usually, a **UDF bridge**: a second file system (UDF 1.02) whose file entries point at
  the same extents. Both must agree after any change.
- `SYSTEM.CNF` in the root names the boot executable (`BOOT2 = cdrom0:\SLUS_xxx.xx;1`),
  the version and the video mode. The boot file is a plain ELF32 little-endian MIPS
  executable named after the serial.
- Typical contents: the boot ELF, IOP modules (`*.IRX`, an `IOPRP*.IMG` replacement
  image), one or more asset archives, code overlays, streamed audio, movies (`*.PSS`,
  MPEG program streams), and often a large **dummy file** of filler (commonly explained as
  pushing the real data to the outer, faster part of the disc; the purpose is
  **unverified** here, the file's presence and content are measured).
- The game may address files by name through the CD/DVD file system calls, or by
  **sector number** (LBA) computed from a table. Find out which, per file, before
  moving anything (section 5).

Extermination example: 43 files; a 1 GiB dummy file first on disc; a two-file archive;
19 overlays; two cue streams whose cue tables live in the boot ELF; nine PSS movies
found by file name at run time.

## 2. Inventory first

Do this on day one: `python3 -m tools.repack inventory --iso <image>`.

Record for every file: path, ISO name with version, LBA, byte length, padding to the next
sector and whether it is all zero, SHA-256, and a class (source-built executable, known
archive, stream, opaque). Record for the image: size, SHA-256, descriptor sectors, path
tables, directories, and the UDF structure locations.

Why: it tells you what must be rebuilt from source, what gets an editor, what stays
opaque, and which bytes are not file content at all.

Layout facts the inventory checks (*ISO9660 fact*; offsets as implemented in `iso.py`):

| Structure | Fields used |
|---|---|
| Primary volume descriptor (LBA 16; terminator follows) | +80 volume sectors (u32 little then big endian); +120/+124 set size and sequence, +128 block size (u16 both-endian); +132 path-table byte size; +140/+144 little-endian and +148/+152 big-endian path-table LBAs; +156 root directory record |
| Directory record | byte 0 record length (0 = skip to next sector); +2 extent LBA and +10 byte length (u32 both-endian); +25 flags (bit 1 = directory); +28 volume sequence; +32 name length; +33 name (`NAME.EXT;1`) |
| Path table entry | u8 name length, u8 extended-attribute length, u32 directory LBA, u16 parent index, name, pad to even; one little-endian and one big-endian copy, each optionally duplicated |

Refuse what you have not characterized: supplementary or boot descriptors, multi-volume
sets, interleaved or multi-extent files, extended attributes, duplicate or aliased
extents. `iso.py` fails closed on each.

## 3. The UDF bridge

*UDF fact* (ECMA-167; offsets as implemented in `udf.py`, measured on one disc):

- Volume recognition records `BEA01` / `NSR02` / `TEA01` follow the ISO descriptors.
  Anchor volume descriptor pointers sit at LBA 256 and in the **last sector** of the
  image. Main and reserve descriptor sequences hold the partition descriptor(s) and the
  logical volume descriptor; a logical volume integrity descriptor holds size tables.
- Inside the partition: file set descriptor, directory data (file identifier
  descriptors that point at file entries), then one **file entry** per file and
  directory. Names keep their original case; match them to ISO names case-insensitively.
- Fields that change when a file moves or resizes:

| Record | Fields |
|---|---|
| Descriptor tag (16 bytes, on every descriptor) | u16 id +0; u8 tag checksum +4; u16 descriptor CRC +8; u16 CRC length +10; u32 tag location +12 |
| Partition descriptor (main and reserve copy) | u32 start LBA +188; u32 sector count +192 |
| Logical volume integrity descriptor | free-space table then size table after +80 (one u32 each per partition) |
| File entry | u64 information length +56; u64 recorded blocks +64; u32 extended-attribute length +168; u32 allocation-descriptor length +172; descriptors from +176 + extended-attribute length |
| Short allocation descriptor | u32 length (low 30 bits; top 2 bits = extent type) +0; u32 partition-relative LBA +4 |
| Anchor | main sequence length +16 and LBA +20; reserve +24 / +28; its tag location is its own sector |

- Every changed descriptor needs both checks recomputed: the body CRC is CRC-16/CCITT
  with initial value 0 over the declared length starting at +16; the tag checksum is the
  byte sum of the other 15 tag bytes modulo 256.
- A read-only pressed disc advertises no free space; keep the free count zero and do not
  describe vacated extents as reusable.

**Pitfall — the oversized dummy file.** *Observed on one retail disc.* A 1 GiB dummy file
had a short allocation descriptor whose raw length was `0x40000000`, which overflows the
30-bit length into the type bits. A standard UDF library reported its allocation length
as zero yet read the file through the information length. Preserve such an entry
verbatim and never resize that file (`[tool.repack] udf_verbatim_files`).

**Pitfall — the trailer is not padding.** The last sector holds a UDF anchor. An image
writer that "pads the end with zeros" destroys it. When the image grows, the trailing
anchor must move to the new last sector and its tag location must be updated.

## 4. Lossless unpack and pack

Do this: partition the image into **files** and **spans**. A span is every byte range
that is not a file's content (system area, descriptors, path tables, directories, UDF
metadata, gaps, per-file sector padding, trailer). Files and spans together must tile
every byte of the image exactly; the manifest stores the hash of each.

- Unpack writes `files/<disc path>`, `metadata/spanNNNN.bin`, and `manifest.json`.
- Pack reads only that tree (never the original image), checks every span's length and
  hash, writes spans then files, patches what moved, re-reads its own output through the
  inventory code, hashes each file against its loose input, and only then renames the
  temporary file into place.
- An unchanged tree must give the original SHA-256. That is the gate; run it before
  touching any format.

Why spans instead of regenerating the file system: gaps and padding are not always zero,
timestamps and system-use bytes matter for identity, and you do not need to understand
bytes you only have to preserve. *Evidence:* the first project's 2.06 GB image has
748,440 non-file bytes; the round trip reproduces the image hash (decomp
`docs/REPACK_INVENTORY.md`, `docs/REPACK.md` "Verification").

Guards worth copying from `iso.py`: destinations must be empty; outputs must live under
one ignored output root; the output may not alias the original image, a loose input, or
a symlink/hardlink of either; unknown manifest schema is refused.

## 5. When a file changes size

Rules implemented and proven on the real disc (grow by 37 bytes, shrink by 13, whole
sectors, independent UDF read-back):

1. **Fits in its sector allocation** (new length ≤ old length rounded up to a sector, and
   no protected range follows sooner): stay at the same LBA; patch the byte length in
   both endian copies of the directory record and in the UDF file entry (information
   length, recorded blocks, allocation length).
2. **Does not fit**: append the file at the next sector boundary after the current end
   of the image; zero its old extent; patch the extent LBA and length (ISO, both
   endians; UDF allocation descriptor); grow the ISO volume sector count (both endians),
   both UDF partition descriptors' sector counts, the integrity size table, every
   affected CRC and checksum; move the trailing anchor.
3. Directories and path tables never move, so their pointers and counts are untouched.
   Do not add, remove or rename files in v1; that changes directory topology and both
   name spaces.
4. A file below 1 GiB keeps one short allocation descriptor. Larger resizes need another
   allocation scheme; refuse them.
5. **Only resize a file whose every reference you control.** Before allowing a file to
   move, answer: does the game find it by name (safe) or by a sector number stored in
   the executable or in another file (must be patched in the same build)?
   Extermination example: the archive files are opened by name, so they may move; the
   music and voice streams are addressed by cue rows inside the boot ELF, so a stream may
   resize only together with a verified patch of those rows on the freshly linked ELF
   (`streams.py`, [audio_formats.md](audio_formats.md)); a loose stream resize is refused.
6. Equal-length replacement of any other file is allowed; it changes only that file's
   bytes.

Controls to run: a one-byte edit must change exactly one image byte; after a resize every
other file must read back identical through **both** file systems.

## 6. "Byte-identical" has three levels

Keep them apart; each was confused with the next at least once.

| Level | What it compares | What it misses |
|---|---|---|
| Loadable content | the bytes the ELF loader places in memory | ELF headers, program-header layout, file offsets, trailing alignment |
| File | the whole boot file / overlay file | everything outside that file |
| Image | SHA-256 of the whole ISO | nothing |

Extermination example: the decomp gate proved the rebuilt ELF's load segment equal to the
original, and the docs said the rebuilt ISO was identical. A whole-image comparison found
1,246,308 differing bytes, all inside the boot file: the linker had placed the segment at
file offset 128 instead of 768 and appended 128 zero bytes of alignment. Fix: the
packager verifies the freshly linked load content against the original length, rejects
anything short, mis-addressed or with a non-zero tail, drops only the verified zero
tail, and places the fresh bytes inside the original file's non-loaded envelope (headers
and padding taken from the user's own file at build time). After that the source-built
image hash equals the original (decomp `docs/REPACK.md` "One-command build from source").

Rule: **state identity at the image level, with the hash, or say which level you mean.**

## 7. Source-built disc

The end state is one command: unpack the user's disc, compile and link every executable
fresh, pack the archive, pack the image, compare the hash.

- Build in an isolated workspace under the output directory; never write into the main
  checkout or its build products. Take the shared build lock.
- Fail before packing if any compiler command fails; never let the original executable
  stand in for a failed build.
- Write a provenance receipt: per function, whether it linked from C, inline assembly or
  retained original assembly. A byte-identical image is not a claim that the game is all
  C.
- `--require-original` makes the command fail unless the image hash equals the unpacked
  reference; use it for the baseline, drop it for edited builds.

Evidence: two recorded source builds reproduce the original image hash (about 6.5 minutes
after unpacking for ~2,800 boot units and 19 overlays on an M1). The driver needed two
fixes between them because the build had changed underneath it: compile commands had
gained shell prefixes, and a new build guard needed some callee objects staged first.
Lesson: the source-build driver must reuse the build's own unit selection and commands,
and be re-run after build-system changes.

## 8. Boot test of a rebuilt image

A round trip proves bytes; a mod has to boot. The proof used:

1. **Cold boot the image itself** in the emulator: no ELF override, no preloaded state,
   hidden window, memory cards disabled, a private configuration copy, the shared
   emulator run lock, confirmed shutdown.
2. Advance to a known frame (the interactive title) and take the displayed picture.
3. Compare with the same capture of the original image. The differing pixels must lie
   inside the rectangle the edit predicts (a recoloured menu word changed 2,895 pixels
   in one label; a smaller head changed 618 pixels in one box) and nowhere else.
4. For data that is not directly visible, read it back from the running game: the live
   resource pointer's vertices equal the edited asset; the loaded function and sampler
   fields equal the patch; for audio, the sound driver's playing buffer equals the
   edited stream's bytes and its play address advances between two captures.
5. Controller input only: no RAM writes, no teleports. The receipt records that.
6. Clean up: remove the private emulator copy, temporary images and trees; keep the
   screenshots and small receipts; verify the canonical loose tree still hashes clean.

A screenshot alone does not prove the edited bytes were loaded; a memory read alone does
not prove they are drawn. Use both. Emulator handling rules: `knowledge/emulator/`.

## 9. Delta, not image

Never distribute an image or extracted files. Distribute a pack of deltas against the
exact original, rebuilt locally from the user's own disc:
[modding_pipeline.md](modding_pipeline.md).

## Sources

- decomp `docs/REPACK_INVENTORY.md` (every structure and offset above)
- decomp `docs/REPACK.md` ("Reference image", "Manifest schema and preserved layout",
  "Editing boundaries", "One-command build from source", "Original-game proof",
  "Cold gameplay, model and stream proof", "Verification")
- decomp `tools/repack/iso.py`, `udf.py`, `test_iso.py`, `test_udf.py`, `source_build.py`,
  `proof.py`, `stream_proof.py`
- decomp `docs/FINDINGS.md` "Disc layout"
- ECMA-119 (ISO9660) and ECMA-167 (UDF), public standards
