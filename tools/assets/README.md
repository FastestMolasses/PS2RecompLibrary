# tools/assets — extractors, decoders, exporters and census tools

Use this when you start reverse-engineering a PS2 game's asset formats and want working
code for the PS2-generic parts (GS swizzle, CLUT layout, ADPCM, PCSX2 save-state
splitting, glTF writing) and worked examples of the game-specific parts (archive tiling,
VIF-packed meshes, keyframe streams, collision, fonts, placement tables, cut-content
censuses).

Method: [knowledge/assets/re_method.md](../../knowledge/assets/re_method.md) and the
per-topic docs next to it. Origin of every file: `<decomp>/tools/` @ 61be81f3 (the
project's own code). All of them read only files the user extracts from their own disc
or their own emulator states, and write only to ignored folders.

Status meanings: `generic` runs on any PS2 game; `needs-config` is parameterized through
CLI flags or `ps2project.toml` and is **untested on a second game**; `reference` is tied to
Extermination's formats and addresses and is kept for the technique.

## PS2-generic building blocks

| File | Status | Purpose | Inputs | What to adapt |
|---|---|---|---|---|
| `extract_textures.py` | needs-config | **GS memory address functions** `psmct32_word`, `psmt8_byte`, `psmt4_nibble` (+ the page/block/column tables) and `deswizzle` (PSMCT32 upload → PSMT8 sheet); a scanner for standalone upload packets | a folder of extracted files | import the functions as is; the packet signature (`find_packet_starts`) is one DMA framing |
| `clut.py` | generic | CLUT-shaped blob finder (alpha 0..0x80 rule), CSM1 entry swap, identity gray palette, minimal PNG writers | bytes | thresholds are arguments |
| `gs_vram.py` | needs-config | read textures/CLUTs out of a GS local-memory image inside a PCSX2 freeze blob; scan resident CLUTs; cross-reference them with disc blobs | `gs.bin` from a save state | `VRAM_TRAILER` (bytes after the 4 MB) is emulator-version specific: re-derive it (see textures_clut_gs.md) |
| `parse_pcsx2_state.py` | needs-config | split a `.p2s` (zip of zstd members) into EE RAM, IOP RAM, VU memories, scratchpad, GS blob; needs `zstandard` | a save state | member names follow the PCSX2 version; the bone-matrix helpers are one game's |
| `clut_pair.py` | needs-config | colour textures from a save state: harvest runtime TEX0 values from EE RAM / VU1 memory, pair TBP0 with CBP, decode PSMT8/PSMT4 through CSM1 palettes, write PNGs + a confidence manifest | a `.p2s` | the strip-allocator pairing rule is Extermination; the harvest filter and readers are generic |
| `test_clut_layout.py` | generic | synthetic regression of CLUT addressing (ran here: 3 tests pass) | none | — |
| `decode_sound.py` | needs-config | VAG/SPU ADPCM decode core, block splitting on end flags, silence-gap splitting of raw streams | bank or stream files | the container parse is Extermination's (and its "body offset" reading was later corrected, see audio_formats.md) |
| `scan_overlay_assets.py` | needs-config | count asset signatures (VAGp, bank magic, nested overlays, GS upload packets, CLUT-shaped blobs, ASCII runs) inside code overlays; prints counts only | overlay files (`--in`, `--glob`) | header size/magic of your overlay container |

## Worked examples (reference)

| File | Purpose | The reusable idea |
|---|---|---|
| `extract_data.py` | first-generation archive extractor | exact-tiling proof: regions tile the data file, files tile each region. Its count fields were later re-read correctly (`tools/repack/archive.py`): tiling proved the cuts, not the labels |
| `vram_residency.py` | disc-wide map "which file uploads which GS page" with a cache keyed by corpus signature | one residency map for every consumer instead of per-tool scans |
| `extract_subtextures.py` | bind each mesh material to its sheet and crop its UV box | material key → GS address → upload |
| `clut_bruteforce.py` | palette recovery by coherence scoring — a recorded **negative result** | keep the candidate collector; do not re-attempt the scoring (textures_clut_gs.md "False trails") |
| `extract_models.py` | level + model geometry, rig, keyframe containers (2,600 lines of history) | tolerant block walker that validates each record and resyncs; truncated-float bit readers |
| `anim_decoder.py` | one keyframe-stream container: per-bone directory, packed samples, hold times, 0xFFFF terminator, NLERP sampling | validate a decode by quaternion norm and end sentinel |
| `export_gltf.py` | glTF 2.0 `.glb` writer: skin from the parent table, one primitive per draw TEX0, single-influence joints, clips as animations | the writer (`accessors`, buffer packing, PNG embedding) is format-independent; readers are the game's |
| `export_collision.py`, `collision_probe.py` | bake the collision sections into a port container; locate sections by signature and by the runtime's pointers | decode from the query code, verify against RAM |
| `export_font.py` | 1bpp glyph strips → RGBA atlas + per-glyph table (the advance table was **removed**; read yours) | fonts may live in RAM-resident resources, not VRAM sheets |
| `placements.py` | object placement records from overlay data (two-level registry, 0x28-byte records) | "placement tables are disc data": parse them from the file, verify against live RAM |
| `audio_export.py` | consolidated audio exporter: streams split on the engine's cue tables (read from the user's ELF), interleave detection, bank tone records → exact per-tone rate, sound-id → bank → tone → WAV map | read tables from the user's ELF at run time; never embed them |
| `gen_sfx_registry.py` | sound-id registry for a port, from the sound map; evidence-tagged id groups (the id lists were **removed**) | every id carries how it is known: ROUTE / CONST / DATA |
| `character_census.py`, `cut_content_census.py` | static censuses: every mesh vs the mesh each scripted actor binds; every line/cue vs what a script can reach (game tables **removed** from the first) | cut_content_method.md |

`character_census.py` imports project modules that were not copied (`export_native`,
`export_level`, `export_opening_faces`, numpy) and `cut_content_census.py` expects
`repack.iso` importable from `tools/`; they compile but do not run as they stand. Every
other file's imports resolve inside this folder. That is acceptable for `reference` files:
read them for the method.

## Removed on copy (disc-derived or game text)

- `export_font.py`: the per-character advance table (read from the game's text routine).
- `gen_sfx_registry.py`: per-scene sound-id presets, the surface → id-block table, the
  ~40 evidence-tagged id groups, and a jump-table case map. Shapes kept with made-up values.
- `character_census.py`: face-attachment and talk-slot tables and the speaker names.
- Nothing else carried embedded game data; the GS swizzle tables in `extract_textures.py`
  and `extract_subtextures.py` describe the hardware memory layout, not a game.

## Checks run for this library

`python3 -m py_compile` passes for every file. `test_clut_layout` ran (3 pass). The three
swizzle address functions were checked to be exact permutations of one page (2,048 words,
8,192 bytes, 16,384 nibbles). Nothing else was run: every other tool needs disc data.

## How these fit together

```
disc ─ extract_data ─> extract/<region>/<file>            (later: tools/repack/archive.py, corrected labels)
   textures: extract_textures (sheets) ─ vram_residency (who uploads what)
             clut (find palette blobs) ─ parse_pcsx2_state + gs_vram + clut_pair (colour from a live frame)
             extract_subtextures (per-material crops)
   models:   extract_models (records, rigs, keys) ─ anim_decoder ─ export_gltf (.glb)
             export_collision / collision_probe ─> port collision container
   audio:    decode_sound (core) ─ audio_export (streams, banks, sound map) ─ gen_sfx_registry
   code-side tables: placements, scan_overlay_assets
   censuses: cut_content_census, character_census
pipeline/  asset_freshness (stale exports), level_asset_audit (export + verify receipts)
```

## One copy per module

`gs_vram.py`, `vram_residency.py`, `parse_pcsx2_state.py` and `cut_content_census.py` here are **shims**: the one copy of each lives in `tools/gs`, `tools/emulator` and `tools/testing/census`. Copy those folders too when you copy this one (`tools/new_project.py` does).
