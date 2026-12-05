# tools/repack — lossless disc, archive and asset repacking

Use this when a project needs to take a user's own PS2 disc apart into loose files and
put it back together **byte-identically**, then let edited files through in a controlled
way (resizes, new entries, shareable delta packs). The ISO/UDF, PNG, delta and scan
modules are game-independent; the archive, audio, stream, table and model modules are the
worked example of one game (Extermination, SCUS-97112) and show the design to copy.

Method and rules: [knowledge/assets/disc_iso_udf.md](../../knowledge/assets/disc_iso_udf.md),
[archives_and_tables.md](../../knowledge/assets/archives_and_tables.md),
[modding_pipeline.md](../../knowledge/assets/modding_pipeline.md).

Origin of every copied file: `<decomp>/tools/repack/` @ 61be81f3. Everything here is the
project's own code; nothing is disc-derived. All generated material is disc-derived and
must stay under the ignored output root (`build/repack/` by default).

## Configuration

`_project.py` reads `[tool.repack]` from `ps2project.toml` (`tools/common/ps2project.py`):

| Key | Meaning | Default |
|---|---|---|
| `output_root` | the only folder generated files may be written under | `build/repack` |
| `schema_prefix` | prefix of manifest schema tags (`<prefix>-iso-v1`) | `ps2` |
| `resizable_files` | ISO paths allowed to change size (archives) | none |
| `stream_files` | ISO paths that may resize only through a verified bundle | none |
| `udf_verbatim_files` | oversized dummy files whose odd UDF entry is kept verbatim | none |
| `[tool.repack.classes]` | label → glob list, for the inventory | everything `opaque` |
| `[tool.repack.texture_presets]` | name → TEX0 list for `textures.py --preset` | none |

Without a config the package runs rooted at the folder that contains `tools/`.

## Files

| File | Status | Purpose | Inputs | What to adapt |
|---|---|---|---|---|
| `_project.py` | generic | config, output-root guard (`safe_output`), schema tags | `ps2project.toml` | fill `[tool.repack]` |
| `iso.py` | generic | ISO9660 inventory, lossless unpack (files + every non-file span), pack with in-place or appended resizes, both-endian table patching, self-verification | a 2048-byte-sector single-volume ISO | config only; other layouts fail closed |
| `udf.py` | generic | UDF 1.02 bridge inspection and relocation (file entries, short allocation descriptors, partition/integrity sizes, CRC + tag checksum, trailing anchor) | called by `iso.py` | config only |
| `png.py` | generic | dependency-free PNG reader/writer (gray, gray-alpha, RGB, RGBA, indexed; all five filters) | PNG files | nothing |
| `delta.py` | generic | deterministic COPY / XOR / INSERT delta codec bound to base and result SHA-256 | two byte strings | rename the magic if wanted |
| `original_scan.py`, `original_scan.c` | generic | "no 65-byte run of the original disc in a distributed pack" scanner; C99 helper compiled once with host `cc` | the original ISO + pack payloads | nothing |
| `textures.py` | needs-config | GS upload packets ⇄ PNG: index sheets, TEX0 views (PSMT8/PSMT4, CSM1 PSMCT32 palettes), palette swatches, exact/nearest quantize, physical canvas resize of a characterized DMA/VIF/GIF envelope | one native file with GS IMAGE uploads | presets in config; the resize envelope check is one game's packet framing. **Untested on a second game** |
| `texture_upgrade.py` | reference (stub) | the design of a logical texture upgrade that needs a code patch; no profile implemented | — | implement per game |
| `archive.py` | reference | Extermination's two-file archive: descriptor parse, manifest + verbatim index template, sector-aligned relocation, `add-entry` into table slack | DATA + INDEX | replace the descriptor parser; keep the design |
| `tables.py` | reference | message tables ⇄ JSON with relocating string/style offsets and renderer limits | a native text table | format |
| `audio.py` | reference | sample banks ⇄ WAV; ADPCM encoder; unchanged PCM reuses the original frames; tone/bank relocation; SPU budget guards | a native bank / raw ADPCM / VAGp | bank format and budgets |
| `streams.py` | reference | sector-addressed music/voice cue streams ⇄ WAV; emits a bundle + cue-row patch for the boot ELF | stream file + boot ELF | table addresses, interleave |
| `disc_edits.py` | reference | minimal semantic build instructions (only changed cue lengths travel) | loose tree | tied to `streams.py` |
| `models.py` | reference | same-topology glTF view of native VIF packets (`_NATIVE_ID`, template, per-joint bounds) | a native model file | packet layout |
| `modpack.py` | reference | `.emmod` pack: canonical ZIP, deltas, declared FULL members, conflict detection, original-run scan | original ISO + edited loose tree | serial, schema, archive paths |
| `source_build.py`, `source_compile.py` | reference | fresh boot/overlay build in an isolated workspace, provenance receipt, ELF envelope repackaging | loose tree + the decomp checkout | your build driver |
| `build_disc.py` | reference | source build → archive pack → boot patches → ISO pack, one receipt | loose tree | orchestration order is reusable |
| `stream_proof.py` | reference | read-only proof that the original sound driver is playing the edited sectors | captured IOP/SPU state | driver state layout |
| `__main__.py` | reference | the CLI (`python3 -m tools.repack <command>`) | — | commands for modules you keep |
| `test_*.py` | see below | synthetic-fixture proofs | none | — |

Not copied (deliberately): `proof.py` / `test_proof.py` / `port_proof.py` (emulator and
port launch glue; described in `knowledge/assets/disc_iso_udf.md` "Boot test"), the
original `texture_upgrade.py` and its test (see the stub's header), and the three tests
that only run against a real disc (`test_full.py`, `test_modpack_full.py`,
`test_completed_stream_build.py`).

## Tests

All fixtures are built in the test files; none needs disc data. Run from the folder that
contains `tools/` (temporary trees go under the output root; a few small scratch folders,
such as the compiled scan helper in `native-delta/`, stay there):

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tools/repack -p 'test_*.py'
```

Run for this library (macOS arm64, Python 3.13, 2026-12-05), in the library layout
(whole suite: 142 tests, 128 pass, 14 skipped, about 3 s):
`test_iso`, `test_stream_iso`, `test_delta` pass (23 tests); `test_udf` skips without
`pycdlib` (3 tests, **not run**); the reference suites `test_archive`, `test_tables`,
`test_audio`, `test_streams`, `test_models`, `test_disc_edits`, `test_stream_proof`,
`test_source_compile`, `test_source_build`, `test_modpack`, `test_build_disc` pass with
their disc-gated classes skipped (`EM_TEST_FULL=1` + `EM_TEST_ISO=<your disc>` enable
them; not run here). One model test skips because its independent decoder was not copied.

## How these fit together

```
original.iso
  └─ iso.unpack ─> tree/iso/{manifest.json, files/<disc path>, metadata/*.bin}
                   (files + spans tile every image byte; spans are immutable, hash-checked)
       └─ archive.unpack_archive ─> tree/archive/{manifest.json, index.template.bin, <region>/<leaf>}
            └─ format editors (textures / audio / tables / models): native leaf ⇄ PNG / WAV / JSON / glTF,
               each keeping a hash-checked native template; unchanged input ⇒ identical bytes
  edit loose leaves
  ├─ pack-disc:  archive.pack_archive ─> iso.pack(overrides)            (assets only)
  └─ build-disc: source_build (fresh ELF + overlays) ─> archive pack ─> verified boot patches ─> iso.pack
modpack.make_modpack(original.iso, tree) ─> pack (delta.py + original_scan) ─> apply = rebuild from the original
```

The order to build them for a new game: `iso.py` round trip first (it needs no format
knowledge), then the archive layer, then one editor per format.
