# tools/gs — GS reference capture, conformance and comparison tools

Use this when you need pixel references for an exact GS rasterizer (designed-primitive
conformance captures, per-frame comparisons against the original), when you must read
GS memory out of an emulator save state or GS dump, or when you want a first look at a
game's VU1 microcode. Method and lessons: [knowledge/ps2/gs_conformance_method.md](../../knowledge/ps2/gs_conformance_method.md).
The GS rules these tools measured: [knowledge/ps2/gs_exact.md](../../knowledge/ps2/gs_exact.md).

Everything these tools read or write that comes from a game (save states, GS memory,
GS dumps, decoded frames, microcode listings) is disc-derived: it stays in ignored
build folders and is never committed. The tools themselves contain no game data.

Origins: decomp repo @ 61be81f3, port repo @ aaa50ba1 (see each file's header).

## Files

Status meanings: **generic** (no game knowledge), **needs-config** (game constants moved
to `ps2project.toml` or arguments; untested on a second game), **reference** (tied to
Extermination; a worked example of the technique).

### Conformance harness (designed packets through the emulator's software renderer)

| File | Purpose | Status | Inputs | Adapt |
|---|---|---|---|---|
| `gs_conformance.py` | The harness: GS register encoders, GIF/DMA tag builders, the `Test`/`Batch` model (own buffers, full state reset, clear, fence), the capture driver (injected DMA kick routine, register restore, snapshot) and the decoder through measured swizzle maps. `capture` / `decode` / `list`. | needs-config | `[tool.gs_conformance]`; an emulator session (`gs_emu.py`); numpy | kick-point PCs, free EE RAM, source state (below) |
| `gs_emu.py` | The one seam to the emulator session (written for this library; replaces the source project's game-specific driver). | needs-config, never run | `tools/emulator/pcsx2_session.py` (owned by the emulator tooling) | `open_session()` if your session class differs |
| `gs_conformance_suite.py` | The seven base batches (252 tests): layout, raster, shade, texture, pixel, frame, probe2. Fixed seeds. | generic | harness | swap the tests that reproduce Extermination's render states |
| `gs_conformance_analyse.py` | Candidate models and their scores per rule; writes `analysis.json`. No emulator. | generic | decoded captures | add a model + scorer per new rule |
| `gs_conformance_probe3.py` | Follow-up: attribute interpolation with exact gradients (colour / fog row starts, Z, STQ through an address texture). Also the shared capture/decode driver of probes 4–9. | reference | harness | design your own follow-ups this way |
| `gs_conformance_probe4.py` | The perspective divide (constant-STQ over a 1024x1 address texture), Z row starts with exact dZ/dx, lines and UV triangles with exact gradients, non-dyadic shared edges. | reference | harness | — |
| `gs_conformance_probe5.py` | S planes with Q = 1 and Q planes over a 1024x1 U16 address texture (binade crossings). | reference | harness | — |
| `gs_conformance_probe6.py` | 288 triangles with an edge through pixel centres; every texture function x TCC on exact colour planes with and without fog; apex-top Z triangles in four vertex orders. | reference | harness | — |
| `gs_conformance_probe7.py` | Which state decides the reference's "STQ vertex grid" and which writes end the span the decision covers (one feature changed per test). Reference-renderer behaviour, not a GS property. | reference | harness | — |
| `gs_conformance_probe8.py` | A review's open claims: dithered points, every span boundary, CLD 0..5, PACKED / REGLIST paths and the Q of a PACKED RGBAQ. `discriminate` runs the C model with two marker registers to prove each test can decide its question before capturing. | reference | harness; `runtime/gs` for `discriminate` | follows `em_gs_raster.c`'s function names |
| `gs_conformance_probe9.py` | One difference between two emulator builds isolated as a probe: lines and points starting 0..1 px past each scissor edge; `report [--legacy DIR]` lists lit pixels and the other build's differences. | reference | harness | put your failing primitives in `p9_game` |
| `test_gs_raster_reference.py` | The consumer: the same `packet.bin` through the C rasterizer (`runtime/gs/em_gs_raster.c`) in strict mode, compared with the captures; open residue pinned by exact counts (a source project's own `OPEN` table is now empty after its binary32 Z/STQ rounds; `Z24_OPEN` pins one remaining Z32 rounding item); strict-mode refusals; row-band equivalence; the scissor-edge set. | needs-config, not run here | `GSCAP_ROOT`, `GS_RUNTIME_ROOT`, a C compiler, numpy | `OPEN` table and batch lists follow your captures |

### GS memory, dumps and layout

| File | Purpose | Status | Inputs | Adapt |
|---|---|---|---|---|
| `gs_layout.py` | Page/block/column tables (CT32, T8), `gs_word_map`, the CSM1 CLUT index exchange, the local-memory offset inside a PCSX2 GS freeze, a PNG writer. Gathered from three game-specific tools. | generic | — | — |
| `gs_vram.py` | Resident CLUTs out of a save state's GS freeze: scan, dump a CLUT swatch, cross-reference against palette blobs found on disc. | needs-config | `--gs <GS.bin>`; `--crossref` needs `tools/assets` (`clut_bruteforce.collect_clut_pool`) | palette heuristics in `characterise()` |
| `parse_gsdump.py` | PCSX2 GS dump (`.gs`, uncompressed) parser: per-draw TEX0 pairing table with ST/UV extents; optional coloured texture export. | generic (table); `--textures` needs `tools/assets` (`clut`, `clut_pair`) | a GS dump | check the no-continuation-across-transfers limit |
| `gs_dump_prims.py` | Every drawing kick of a GS dump (`.gs.zst`) with the state it drew under (PRIM, FRAME/FBMSK, TEST, ALPHA, TEX0, ZBUF, SCISSOR); filters `--field`, `--big`, `--pixel X,Y`. | generic | a GS dump; `zstd` on PATH | `--field-pixels` |
| `vram_residency.py` | Disc-wide map DBP -> every static GS upload found in extracted files, so a material's texture resolves even when another file uploads it. | reference | `tools/assets` (`extract_subtextures`) | the material -> DBP relation is Extermination's |
| `export_gs_memory.py` | Writes a boot-time texture upload as an "EMGM" image: runs of uploaded 256-byte GS blocks (unwritten blocks absent, so the runtime refuses a texture that reads one). | reference | `tools/assets` upload replay | the container is reusable |

### Frame comparison against the original

| File | Purpose | Status | Inputs | Adapt |
|---|---|---|---|---|
| `compare_gs_frame.py` | The port's dumped GS field against the original's GS memory at the same row: exact-pixel counts, max channel error, bounding box, a three-panel diff picture; tries the other stops and buffers and reports the exact alignment (`--orig-take` names a differently named original folder). | needs-config | `[tool.compare_gs_frame]`; numpy | folders, field size, field buffers, expected stop |
| `capture_gs_original.py` | Replays a recorded take on the emulator (software renderer) and keeps GS memory + display registers at loop tops R+1..R+3 of chosen rows, each checked against the take's trace; `--gs-dump`, `--ram`, `--write` (constructed start). | reference | emulator session + take recorder of the source project | addresses and take format |
| `gsstrip_capture.py` | The same from a constructed save: boot, LOAD GAME, a pad script with the measured input latency, GS memory at three loop tops per frame. | reference | source-project drivers | — |
| `fork_pixel_refs.py` | Re-records every pixel reference set on a new emulator build into a parallel tree, compares set by set with the old build, writes a manifest per set (tick, field phase, drawing buffer, build, cause of each difference). | reference | source-project drivers | — |
| `fb2_phase_refs.py` | Records the same game state on the other frame-index / field phase: boot-variant scan, origin, open-loop chain replay, capture, manifest. | reference | source-project drivers | — |

### Presentation and VU1

| File | Purpose | Status | Inputs | Adapt |
|---|---|---|---|---|
| `field_rule.py` | The code's rule relating the field bit to the buffer index (boot, per-iteration flip, per-vblank alternation, movies), as assertions over loop-top rows and run logs. | reference | a run log | the rule is one game's |
| `check_present_capture.py` | Recomputes every pixel of a presented frame from its GS field with the shader's own placement expression and compares; checks the overlay viewport moves with the field's half line; letterbox band rows. | reference | the port's capture side-files | field 512x224 shown as 448 lines |
| `check_present_again.py` | Proves from the presenter's log that an iteration which draws nothing re-presents the picture of two frames before, pixel for pixel. | reference | the port's present log + tick log | log formats |
| `vu1_vm.py` | A bounded VU1 machine that executes the original microcode words (the oracle for translated VU1 programs): in-order issue, delayed MAC/clip flags, Q latency, kick addresses, the R register | reference | the user's boot ELF bytes (set `vu1_vm.ELF`), a data-memory image | `PROGRAM_START`, the two-fragment layout, `LOAD_VADDR` / `LOAD_FOFF`, the operation subset |
| `disasm_vu.py` | VU1 microcode disassembler and MPG-packet scanner: `disasm`, `catalog`, `profile` (per-program op-frequency table to classify kernels). | needs-config | `[paths] boot_elf`, `[target] load_vaddr`, `[tool.disasm_vu]` | ELF offsets, scan range |
| `scan_vu1_erleng_margin.py` | Before deciding how to treat a hardware zero-operand case in a microcode program, scans every captured input of that program and reports the smallest operand. | reference | a port reference test's run finder | — |

## Configuration

All through `ps2project.toml` (`tools/common/ps2project.py`). Addresses may be `"0x..."`
strings or integers.

```toml
[tool.gs_conformance]
source_state  = "build/states/in_game.p2s"  # the game in its main loop (gs_emu.py)
vsync_wait_pc = "0x001AAFF0"   # PC where the main loop starts waiting for vsync
vsync_isr_pc  = "0x001AB140"   # PC of the vsync interrupt handler's entry: the kick point
packet_base   = "0x01C00000"   # free EE RAM for the GIF packets (never touched by the game)
tag_base      = "0x01BF0000"   # free EE RAM for the DMA tag list
code_base     = "0x01A00000"   # free EE RAM for the injected kick routine
out           = "build/gscap"  # main suite folder; probes write gscap3..gscap9 beside it
# record = { counter = "0x70003B64" }      # optional words read at the kick point
# stock emulator only (--stock): live_ini, sstates_dir, state_prefix

[tool.compare_gs_frame]
port_dumps  = "build/gspics"
orig        = "build/gspics/orig"
field       = [512, 224]
field_fbps  = [0, 0x38]
expect_stop = 2

[tool.disasm_vu]
load_file_offset = "0x300"     # file offset of the LOAD segment in the boot ELF
# scan_start / scan_end: the address range `catalog` scans (default: the whole segment)
```

The values shown are Extermination's, as an example. Environment: `GSCAP_OUT` (one
capture set's folder), `GSCAP_ROOT`, `GS_RUNTIME_ROOT`, `GS_TEST_OUT`,
`GSCAP_OTHER_BUILD`, `EM_TEST_FULL` (the rasterizer test).

## How these fit together

1. **Measure the reference.** `gs_conformance.py capture` sends each batch of
   `gs_conformance_suite.py` into the emulator's software renderer and snapshots GS
   memory; `decode` turns each test into colour / Z arrays through the maps the `layout`
   batch measured; `gs_conformance_analyse.py` scores candidate rules. Open questions
   become follow-up probes (`probe3` .. `probe9` share probe 3's driver).
2. **Pin the model.** `test_gs_raster_reference.py` sends the same packets through the
   C rasterizer and requires bit equality, except the residue recorded by exact count.
3. **Compare real frames.** `capture_gs_original.py` / `gsstrip_capture.py` keep the
   original's GS memory at chosen rows; the port dumps its field for the same rows;
   `compare_gs_frame.py` pairs them. When a frame differs, `gs_dump_prims.py --pixel`
   names the primitives that can write the pixel, and `parse_gsdump.py` gives the
   texture pairing.
4. **Change emulator builds safely.** `fork_pixel_refs.py` re-records every set on the
   new build and explains each difference; a renderer difference becomes a probe
   (`probe9`); a phase difference becomes a same-phase sibling set (`fb2_phase_refs.py`).
5. **Presentation.** `field_rule.py`, `check_present_capture.py` and
   `check_present_again.py` check what happens after the field is drawn (which field,
   where it is placed, what is shown when nothing is drawn).

## What was checked in this library

- Every `.py` here passes `python3 -m py_compile`.
- Run (no emulator, no disc data, seconds each): `gs_conformance.py list` and
  `gs_conformance_probe3..9.py list` (all batches build; 252 tests in the base suite,
  the probes' counts as documented); `disasm_vu.py`'s decoders on synthetic words;
  `compare_gs_frame.py` end to end on a synthetic random field (its address table agrees
  with `gs_layout.gs_word_map`).
- Not run: anything that needs an emulator, captures, a disc or the runtime C sources
  (`capture`, `decode`, the analysis, `test_gs_raster_reference.py`, `discriminate`,
  every reference tool). `gs_emu.py` was written for the library and has never run.

## Provenance notes (read before reusing the tables)

- **GS register and field positions** (`gs_conformance.py` encoders): they follow the
  register map of Sony's GS User's Manual, as the source file's comments say (console
  SDK manuals are a permitted source: cite manual and section). Public descriptions
  (ps2tek, the open-source PS2SDK headers) give the same layouts. The fields the
  suite's tests vary are also exercised by captures (a wrong position would fail its
  test); the others rest on the manual alone.
- **The VU random-number register** in `vu1_vm.py` follows Sony's VU User Manual
  (v6.0, sections 1.1.2 and 4), as its docstring says.
- **VU opcode tables** (`disasm_vu.py`): written from public VU documentation, then
  corrected by cross-checking PCSX2's VU opcode tables (the source file says so). The
  numbering is a hardware fact; no emulator code is in the file. The source describes
  it as sized to classify programs, not to round-trip every encoding: treat rarely used
  opcodes as unverified.
- **GS freeze offset 425 / trailer 84 and the GS dump container** (`gs_layout.py`,
  `parse_gsdump.py`, `gs_dump_prims.py`): container facts of PCSX2 (save-state format
  v9; the public GS dump layout). The offset was first found by reading the emulator's
  save-state code in an early session, then re-validated by measurement (every upload
  and fence page of 30 batches decodes exactly at it). Re-check on another build.
- **The injected kick routine** in `gs_conformance.py` is our own 16-instruction EE
  routine (register stores and a poll loop), not code from any game.

## The VU1 machine (`vu1_vm.py`, added 2026-12-05)

A bounded VU1 interpreter over the original microcode words, used in the source
project as the oracle of several translated-program tests. Status **reference**: one
game's ELF layout and MPG fragment gap, and only the operations those programs use
(its header says what to adapt). It was left out of the first distillation because its
docstring cites Sony's VU manual; that source rule was withdrawn by the owner. The
method: execute the ORIGINAL microcode words in a small interpreter (in-order issue,
delayed flags and Q, XGKICK addresses), run the translation from the same data memory
with every register the program does not write randomised, and require equal kick
addresses, kicked GIF bytes and data memory. See
[knowledge/ps2/vu1_and_packets.md](../../knowledge/ps2/vu1_and_packets.md). Not run in
this library (it needs a boot ELF); `python3 -m py_compile` only.

## Not copied (and why)

- The other port reference tests (`test_gs_blocks_reference`, `test_gs_memory_reference`,
  `test_gs_texture_reference`, `test_gs_second_half_reference`,
  `test_gs_fog_conformance`, `test_gs_gpu`, `test_vu1_*_reference`): each binds one
  game function or asset path to its oracle. Their shared pattern is in the method doc
  ("Port-side reference tests").
- The source project's emulator drivers these tools import (`pcsx2_session`,
  `route_capture`, `fork_states`, `c7cap_partb`, `record_guided_run`, ...): see
  `tools/emulator/`. The reference tools keep their imports and will not run without
  equivalents.

## Emulator fork client (2026-12-05)

`gs_emu.py`, `capture_gs_original.py` and `gsstrip_capture.py` follow the general fork's client 23474dc19 (fork version 0.8.0). Not run against an emulator.
What that means here: a file the emulator wrote is taken from the session's `root`
(`pcsx2_session.ForkSession.root`: the write root the fork's client reports, under the
project's keep root, `[emulator] keep_root`), never from a path built out of the scratch
folder; a replay of a recorded take launches under the timing model the take's `start.json`
records (`pcsx2_session.probe_blocks_for`: a take without `timing` was recorded before fork
0.8.0, so with split probe blocks); and a session failure is a
`pcsx2_session.TransportError` (`EmulatorBusyError`: wait or halt; `EmulatorGoneError`: a
new session), never a statement about the picture. `fb2_phase_refs.py` and
`fork_pixel_refs.py` still clear their own output folder before a re-capture (their own
derived references under the project's `build/`, not a fork session or keep folder); on a
new game write a re-capture to a new folder instead.
