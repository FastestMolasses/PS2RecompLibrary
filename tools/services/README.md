# tools/services: memory card, movies, pad tables

Tools for the three "PS2 service" areas a native port has to stand in for: the memory
card, full-motion video and the pad. Knowledge docs:
[../../knowledge/ps2/memory_card_and_saves.md](../../knowledge/ps2/memory_card_and_saves.md),
[../../knowledge/ps2/movie_playback.md](../../knowledge/ps2/movie_playback.md),
[../../knowledge/ps2/pad_input.md](../../knowledge/ps2/pad_input.md). The matching runtime
code is under `runtime/core/{memcard,movie,pad,replay}/`.

All tools are pure Python (standard library), run natively on arm64 macOS or Linux, and
read only the user's own disc-derived inputs. Every output is disc-derived: keep it in a
git-ignored folder.

## Files

| File | Purpose | Status | Inputs | What to adapt |
|---|---|---|---|---|
| `ps2_card.py` | Write a **formatted, empty 8 MB PS2 memory card image** (superblock, indirect FAT, FAT, root directory, per-page ECC); write a card holding one save directory built from a host folder; list (`ls`) and read files of a card image. Importable (`write`, `write_save`, `listing`, `read_file`). | `generic` | nothing, or a host save folder, or a card image | Nothing for an 8 MB card. Other card sizes: the geometry constants at the top. Untested on a second game. |
| `compare_card_image.py` | Compare **every file of a card image** (the emulator's card after the original saved) with a **port host card folder**; for a save block, list differing bytes by game-memory address. Exit 0 only when all files are equal. | `needs-config` | `<card image> <host slot folder>`; `--block-size N --block-base ADDR`, or `[tool.compare_card_image] block_size / block_base` in `ps2project.toml`; with neither, differences are listed by file offset | The save block's size and base address. Parameterized for the library; the parameter parser was called once in isolation, the tool itself was **not run** after the change. |
| `export_movie.py` | **Lossless remux of a PSS movie** (MPEG-2 video + PCM16 private stream) into a QuickTime file the OS decoder reads: access units copied verbatim, original PTS/DTS, sync samples, all PCM kept; prints picture count, durations and SHA-256 of video ES, PCM and source. Reads the file from an ISO9660 image (`--iso` + `--disc-path`) or an extracted file (`--pss`). | `generic` (one stream layout) | the user's ISO or an extracted `.PSS`; `--out` | Nothing for a PSS with video stream 0xE0 and one stereo PCM16 private stream whose payloads carry the 4-byte sub-stream prefix the project met. Extend `demux()` / `pcm_audio()` for ADPCM or other layouts. Changed here: `--disc-path` has no default. **Not run** after the change; untested on a second game. |
| `export_pad_tables.py` | Export a small ELF data window (the game's **rumble record table**) into a local asset: magic, version, base address, size, bytes; checks the ELF's pinned SHA-256 first. | `reference` | the user's boot ELF | The address span, ELF path, hash and the LOAD-segment file offset are Extermination's constants in the file; take them from `ps2project.toml` (`[target]`, `[paths] boot_elf`) when you adapt it. The runtime loader that reads the asset is `runtime/core/pad/em_pad_actuator.c`. |
| `build_start_saves.py` | Build **start-point saves** (cards that start the game at an area through the original LOAD path): run the ORIGINAL save writer over a recording's arrival RAM in the instruction oracle with the host card answering, require the port's translation to write a byte-identical card, read it back with the original load code, write the card + `start.json`. | `reference` | a recording's RAM/scratchpad snapshot with its hash, the route manifest, the user's ELF, the port's built card library | Does **not run** from the library: it imports the port's oracle harness modules (`reference_root`, `test_save_reference`, `test_load_reference`, `test_memcard_host`, the EE interpreter), which belong to the oracle tooling elsewhere in this library. The start-point table and the constructed-state table are cut to schematic rows (the constructed patches were game data); save file names are placeholders. |

`py_compile` passed for all five files (compiled to a scratch file; no `__pycache__` is
left here). No tool was run on real data from this folder. The port has a synthetic,
asset-free unit test for the movie exporter's parser (`tests/movie_export_test.py`,
port commit aaa50ba1); it was not copied and not run here.

## Config keys

Read through `tools/common/ps2project.py`:

```toml
[tool.compare_card_image]
block_size = 0x640        # the game's save block (Extermination example)
block_base = 0x00810700   # its address in game memory
```

`export_pad_tables.py` and `build_start_saves.py` do not read the config yet (they are
`reference`); the keys they would need are `[target] boot_elf_sha256`, `load_vaddr`, a
LOAD-segment file offset, `[paths] boot_elf` and a `[tool.export_pad_tables]` table with
the window's base and size.

## How these fit together

```
user's ISO ──export_movie.py──▶ assets/movies/<name>.mov ──▶ runtime movie decoder (em_movie.h)
                                                              (iOS: re-encode at build time;
                                                               Linux: decoded cache at export time)

user's ELF ──export_pad_tables.py──▶ assets/pad_rumble.<ext> ──▶ em_pad_actuator (rumble dispatch)

ps2_card.py ──▶ formatted card image ──▶ emulator session (the original saves on it)
                                              │
                                              ▼
                        card image after the take ──compare_card_image.py──▶ equal?
                                              ▲                                   ▲
port plays the same pad on a scratch host card folder (em_memcard) ───────────────┘

recording's arrival RAM ──build_start_saves.py (original writer in the oracle + host card)──▶
    build/start_saves/<name>/{slot1/<save dir>/..., slot2/, start.json}
        ├─▶ port: START_AT=<name> loads it through the game's own LOAD screen (em_start_at)
        └─▶ ps2_card.py <card.ps2> <save dir> ──▶ the ORIGINAL loads the same save in the emulator
```

1. **Cards for the emulator.** A fresh emulator card is unformatted and the game's own
   Format failed on it in our sessions; always hand a session a card from `ps2_card.py`
   and name it in the take's metadata.
2. **One byte-identical save.** Play the same pad on both sides, then
   `compare_card_image.py <take>/card_end.ps2 <port card folder>/slot1`.
3. **Start saves** make every later area testable without replaying the game, and
   `ps2_card.py`'s save-directory mode carries the same save back into the emulator so
   both sides start from one state.
4. **Movies** are exported once per file; the port asserts each asset's picture count
   against the original's.
5. **Pad tables** (and any other small ELF window a service needs) are exported, never
   embedded in source.

Note on copies elsewhere: `tools/emulator/ps2_card.py` and
`tools/emulator/port_side_reference/build_start_saves.py` are other copies of two of
these tools made for the emulator recipes (their headers and path handling may differ).
Keep one mechanism when you adopt them.

## One copy per module

`ps2_card.py` here is a **shim**: the one copy lives in `tools/emulator`. Copy that folder too when you copy this one.
