# Models, skinning, animation and collision: decode, export, edit

Use this when you need to decode a PS2 game's 3D data (static level geometry, skinned
characters, keyframe animation, collision), export it to glTF or to a port-side format,
or write edited geometry back. It gives the method and the pitfalls; the Extermination
layouts appear only as labelled examples. VU1 microcode and packet mechanics are in
`knowledge/ps2/vu1_and_packets.md`; link there for the hardware side.

Tools: `tools/assets/extract_models.py`, `anim_decoder.py`, `export_gltf.py`,
`export_collision.py`, `collision_probe.py`, `placements.py`; `tools/repack/models.py`.

## 1. First question: is the geometry VIF-packed?

*PS2 practice; confirmed for one game.* PS2 engines commonly store meshes as **ready-made
VIF packets**: the file is the DMA payload, sent to VU1 unchanged. Signs:

- repeating 8-byte patterns that decode as VIF codes (`STCYCL`, then `UNPACK` with a
  count and a destination, later `MSCAL`/`MSCNT`);
- fixed-size blocks (a fixed number of vertex records per batch, because the VU1 program
  has a fixed input buffer), padded by repeating the last record;
- floats in rows of four (16-byte quadwords).

If so, the vertex layout is **the input contract of a VU1 program**, and the only
authoritative description is that program plus the VIF state that feeds it. Decode order:

1. Find the block signature and walk blocks with a tolerant walker that **validates each
   record** (for example `|w| ≈ 1`, expected zero tails, expected constants) and resyncs
   by one quadword. Count what you skip.
2. Find which VU1 program draws them (the DMA chain in a live frame shows the microcode
   upload before the mesh reference) and read its input layout: record size, which row
   is position, normal or colour, texture coordinates, and what the spare bits mean.
3. Confirm with a GS dump: the kernel's outputs (vertex counts, TEX0 per draw) must match
   your decode.

Extermination example (one actor packet class): header {block count, total quadwords,
node count, byte size, bounds}; per block `STCYCL(4,4)` + `UNPACK V4-32` of 32 records of
four quadwords `[TEX0][ST][normal][position + W]`.

If it is **not** VIF-packed (index/vertex buffers with a custom header), look for the
function that builds the packets at run time; the method is the same from step 2.

## 2. Things the spare bits carry

*Project findings on one engine; check each on yours.*

| Carrier | What it held | Consequence |
|---|---|---|
| Position **W** read as an integer | low bits = the VU1 data-memory address of the vertex's matrix set (so `node = address / stride`), one bit = "do not draw a triangle with this vertex" (strip restart / ADC), sign = winding parity | rigid, single-influence skinning with no bone-index table anywhere; strips are implicit |
| First quadword of the record | the draw's complete **TEX0** (texture, format, size, palette) | material and palette binding are static disc data ([textures_clut_gs.md](textures_clut_gs.md) section 4) |
| ST row | normalized texture coordinates with REPEAT semantics (values beyond 1) | they are per-texture coordinates, not atlas coordinates |
| Third row | a unit normal for lit meshes, or a baked vertex colour for static level geometry | tell them apart by the packet class / kernel, not by vector length alone |

Always suspect float fields of carrying integers in their low bits. A "sign flag" with a
"small quantized offset" was the first reading of the W field; the real meaning came
from the kernel reading it as an integer.

## 3. Vertices are usually bone-local

With per-vertex matrix selection, positions are stored in the **bone's local space** and
the pose comes entirely from the matrix palette. A file therefore has no rest pose: a
viewer that draws positions unposed shows parts piled at the origin, and header bounds
are not the bounds of the stored vertex list.

- To view: evaluate one animation frame and transform.
- For glTF: make a skin with one joint per node and identity inverse-bind matrices for an
  *editing* view, or bake a chosen pose. Say which in the file's extras.
- Runtime-only channels (per-bone scale written by gameplay code) are not on disc;
  default them to identity.

## 4. Skeleton and animation

Method that worked:

1. **Find the node tree first.** A strict parent table (`parent < index`, −1 for the
   root) is easy to validate. The node count ties meshes, rigs and clips together: the
   rig for a mesh is the container whose node count equals the mesh's highest node + 1.
2. **Identify the evaluator** (the function that turns keys into the per-node local
   transform and concatenates parents) and the sampler chain above it. Read the storage
   format from the functions that read the stream.
3. **Decode against live memory.** Pause the game, read the node structs, and compare a
   decoded channel with the live local rotation. Accept on exact equality.

Formats to expect (*Extermination example, but the idioms are common*):

- Per node, separate tracks for rotation (quaternion), translation and scale, each a
  list of **sparse keys with a hold time**: fixed-size records ending in a u16 frame
  index, `0xFFFF` terminating the track.
- **Truncated floats**: components stored as the top N bits of an IEEE float in a packed
  bitstream (there 4 × 20 bits for a quaternion, 3 × 26 bits for a vector). Parsed at
  byte offsets this looks like "an i16, a strange float, a constant nibble".
- Interpolation is whatever the evaluator does (there normalized lerp between adjacent
  keys); export with the matching glTF interpolation.
- The same container layout appears under several ids; a clip header may carry
  follow-on links or categories instead of a sentinel. *Overturned:* "four unbakeable
  clips with unknown payloads" were ordinary chained clips whose header halfwords were
  populated.

Validation invariants for a decoder (`anim_decoder.py`): every decoded quaternion has
unit norm within float truncation; times are monotonically increasing; each track ends
with the terminator; root nodes hold identity.

**Clip ids:** gameplay code requests animations by id through a directory; map id →
container from that directory, not from file order. Identify clips by watching them
rendered and then tracing who requests them; a clip "nobody uses" needs a code search
before it is called unused ([cut_content_method.md](cut_content_method.md)).

## 5. Level geometry and what is actually drawn

Do not assume the largest level file is the drawn mesh. *Extermination example:* the
file first taken for level geometry was the **collision world**; the drawn level was a
separate VU1-ready mesh in another file whose role id differed per level. What settled
it was a GS dump of one frame matched against candidate files' TEX0 values (84 of 85
pairings found byte-exact in the right file).

- Static level meshes carry baked vertex colours (lighting) in the normal slot.
- Movable sub-objects (doors) share the level stream and select a non-zero matrix slot.
- Object instances come from **placement tables**, which are plain static data (there,
  inside per-area code overlays, found through a two-level registry indexed by area and
  sub-state). Parse them from the file and verify byte-identical against live RAM
  (`placements.py`). A table found only in RAM is still disc data somewhere.
- Texture residency per area decides what a TEX0 resolves to; export per load set.

## 6. glTF export

`export_gltf.py` shape (structure-validated with a strict parser; shape validated by
rendering):

- one mesh primitive per draw TEX0 (CLD-masked), each with its own material and embedded
  PNG; POSITION, NORMAL or COLOR_0, TEXCOORD_0, JOINTS_0/WEIGHTS_0 with a single
  influence of weight 1;
- a skin from the parent table; one glTF animation per clip container; rotation,
  translation, scale samplers per node;
- strips expanded to triangles honouring the restart bit and alternating winding;
  degenerate stitching triangles dropped for export.

Pitfalls:

- A structural validator passes garbage geometry. Keep one visual or numeric check
  against the original.
- Time base: key times are frame indices; record the assumed frame rate in the file.
- Quaternion convention: the stored local rotation may be the conjugate of what the
  composed matrices imply; settle it with one live pose, then never touch it.
- Textures need the area's VRAM state (a GS dump, a save state, or a disc-side replay of
  the uploads); without it, export gray and say so.

## 7. A port-side interchange format

Keep the port from parsing PS2 packets in its first phase: export to **your own**
documented binary format. *Extermination example (`EMDL`):* header counts; parent table;
texture table; clip table {source id, first frame, frame count, fps}; vertices
{position, normal-or-colour, uv, bone | flags, texture}; indices; a baked world-matrix
palette `[frame][bone][16]`; RGBA8 texels. Rules that held up:

- Version by magic; old files stay loadable (the loader synthesizes missing tables).
- Use spare bits and reserved words for later needs (a billboard flag in the bone word,
  the original GS draw-state code in a texture's reserved word) so the format does not
  fork.
- The loader validates every count and bound; the files are disc-derived and ignored.
- State in the header comment which tool produces the file and from which source.

Limit: a baked format is a **view**. Exactness work later made the port consume the
native packets through a translation of the original draw path, so two representations
of one model existed; every representation must be invalidated when the source changes
([modding_pipeline.md](modding_pipeline.md)). Plan for that hand-over instead of
extending the baked format forever.

## 8. Collision

Method (*Extermination example; three independent confirmations: static reading of the
query functions, decoding the disc file, comparing with RAM from save states*):

1. Find the **query API** first: the handful of functions the actor update calls to
   sweep a segment or move an actor (many distinct callers; they stage arguments in the
   scratchpad). Their inner loops tell you the data layout.
2. The collision data was stored **verbatim** on disc and used in place (runtime only
   set flag bits). So a disc decode can be checked byte for byte against RAM.
3. Expect several worlds behind one mask: static cells of convex polygons, a second
   static structure, movable-object hulls. Decode each from its own test function.
4. **Name structures after what the code does with them.** *Overturned:* a section
   first labelled "s16-grid heightfield" (from how its tables looked) was a polygon soup
   with a rank-table acceleration index; the s16 tables were sorted node lists, not
   heights. The label had already been written into the query-API notes.
5. Export to a simple port container (shared vertex pool + convex polygons with plane,
   vertex ring and outward edge normals, tagged with the world they belong to) and
   translate the query functions faithfully. Prove them by running the original query
   code over captured memory and comparing results, not by eye.

Acceleration tables are not always a pure prune: skipping or reordering them can change
which polygon answers first. Keep the original traversal order.

## 9. Editing models

### What works today: same-topology edits (`tools/repack/models.py`)

- The native file is the template. The glTF view exposes existing attributes only:
  positions, UVs, normals or colours, and reassignment to existing rigid joints.
- Every vertex carries a custom `_NATIVE_ID`; the importer matches by identity and
  meaning, not by accessor numbers, so re-packed buffers and harmless renames pass.
  Welded, split or reordered vertices, dropped ids, new materials, changed node
  transforms, sparse or compressed accessors, blended weights are **refused**.
- Records duplicated as block padding are linked to their original vertex and updated
  together.
- Positions must stay inside each joint's original local bounds, because culling bounds
  are not rebuilt.
- Unchanged input gives identical bytes (proven on a skinned actor and a static packet).

### What a topology-changing compiler needs (design only; decomp `docs/REPACK_MODELS.md`)

Not built. The requirements list is the useful part:

1. A **semantic intermediate representation** separate from transport packets: vertices
   with stable ids, native-space attributes, explicit rigid influence, triangles, draw
   order, material references, culling metadata, plus the provenance of original
   records and opaque spans.
2. Material identity kept apart from the **GS state** needed to draw it (TEX0, TEX1,
   CLAMP, PRIM, ALPHA, TEST); a glTF material is not a replacement for that state.
3. **One validated emitter per packet class**, each with an explicit VIF state contract
   (cycle, unpack format/count/address, TOPS/base/offset use, masking, program entry,
   scratch and output regions). Never treat all `UNPACK` data as one mesh format; never
   reuse a float emitter for quantized data.
4. A deterministic **stripifier** honouring restart and parity bits, carry vertices at
   batch boundaries, per-triangle material selection by the kicking vertex, and a proven
   padding pattern; batches checked against VU data memory, input/output overlap,
   double-buffer spacing and DMA counts.
5. Skinning: a joint maps to a palette slot explicitly; new nodes need the animation
   parent tables and every runtime user; fractional weights need a different kernel and
   must never be approximated silently by splitting vertices.
6. Bounds and culling traced into the runtime before geometry may grow; collision is a
   separate asset and is never rewritten by a graphics edit.
7. A **relocation table** for every internal offset, classified (file-relative,
   container-relative, load-address-relative, patched at run time). Unknown pointer-like
   words stay opaque; never shift "everything that looks like an address".
8. Acceptance: independent tests per rule; unchanged input still selects the original
   bytes; an edited mesh goes through the forward exporters, a rebuilt disc, a cold boot,
   a visible change and a culling test near the view edges.

## 10. Time sinks specific to models

- Building exporters on an unverified static decode (animation read as geometry).
- Looking for a bone-index table that does not exist (the binding was in W).
- Treating one file id as one format.
- Believing a "posed figure" screenshot of scrambled data; verify a claim that sounds
  like a milestone the same day.

## Sources

- decomp `docs/FINDINGS.md`: "glTF (.glb) export of the player rig" (superseded notice),
  "Anim decoder VALIDATED", "Per-bone animation evaluator", "Keyframe stream format",
  "Live bone-NODE array + vertex-record layout is WRONG", "id 0x74 prefix is ANIMATION,
  not geometry", "Skinned-character pipeline FULLY DECODED", "id 0x74 channel encodings
  FULLY DECODED", "LEVEL RENDER MESH" (v1 and v2), "COLLISION WORLD", "COLLISION s16-GRID
  SECTION FULLY DECODED", "PLACEMENT TABLES ARE DISC DATA", "NON-SENTINEL ANIM CONTAINER",
  "ANIM ID MAPPING"
- decomp `docs/REPACK_MODELS.md`, `docs/REPACK.md` "Same-topology models", `docs/MODDING.md`
  sections 3 and 6
- decomp `tools/extract_models.py`, `anim_decoder.py`, `export_gltf.py`,
  `export_collision.py`, `placements.py`, `repack/models.py`, `repack/test_models.py`
- port `src/em_model.h`, `docs/LEVEL_MATERIALS.md`
- project memory: `whole-world-ee-harness`
