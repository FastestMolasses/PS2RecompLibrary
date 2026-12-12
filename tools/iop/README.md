# tools/iop: disc-sector exporters and drive-timing recorders

Use this when the port needs (a) the disc sectors the game's stream lanes and module
loader read, exported locally with their original sector numbers, or (b) per-read
drive timing recorded from the emulator for frame-exact comparisons. Background:
[knowledge/ps2/iop_and_disc_streams.md](../../knowledge/ps2/iop_and_disc_streams.md)
and [knowledge/ps2/overlays_and_module_loading.md](../../knowledge/ps2/overlays_and_module_loading.md).

Nothing here was run for the library except `iop_disc_image.py` (its synthetic
tests): each other Python file was only compiled (`py_compile`, to a scratch `.pyc`). The recorders need the emulator fork and a
project's kept recordings; the exporters need the user's disc image.

Everything these tools write is disc-derived (sectors, or timing of reads of the
user's disc): it goes to ignored folders of the project and is never committed.

## Files

| File | Purpose | Status | Inputs | What to adapt |
|---|---|---|---|---|
| `_roots.py` | Resolves the two checkouts (`DECOMP` = the folder holding `ps2project.toml`; `PORT` = `[tool.iop] port_root`) for the other files | generic (new for the library) | `ps2project.toml` | nothing; add `[tool.iop] port_root = "../<port>"` to the config |
| `export_streams.py` | Writes the stream container (our `EMST` format): the clip tables from the boot ELF verbatim, the stream files' directory start sectors, and only the sectors of the cues the ported areas can play, as extents with original sector numbers; JSON receipt with each cue's provenance | reference | user's disc image (or the two stream files + their start sectors), pinned boot ELF | table addresses and row counts, the cue-selection walk (per-area stream table, spawn music words, message-record voice words, cues named by overlay code), file names, ELF hash. Imports the port's `export_spawn_table.py`, which is not in the library |
| `export_module_loader.py` | Writes the module pack (our `EMML` format): for each requested module and each (area, room), exactly the sector ranges the original loader reads, derived from the archive's headers with the loader's rounding; plus the archive files' extents, loader cursor seeds and the boot tables the loader reads; JSON receipt; optional `--capture` checks against a RAM capture | reference | user's disc image, pinned boot ELF, optionally a capture folder with `eeMemory.bin` | archive header layout (`module_reads`, `block_reads`, `area_reads`), module / area id lists, table addresses, seeds, ELF hash. `disc_seeds()` imports the port's `export_disc_textures_gs.py`, not in the library |
| `export_level_module_pack.py` | Thin wrapper: the same serializer for the full list of later-level (area, sub) pairs into a separate opt-in pack (a developer asset written under `build/levels/`, never read by the game); refuses symlinked output paths | reference | as above | the area list; needs `level_asset_audit.py` (`tools/assets/pipeline/`) on the import path |
| `iop_disc_image.py` | An IOP RAM image from the disc's IRX modules for oracle runs of original IOP code, no capture: loads each module's one segment, applies R_MIPS_32/26/HI16/LO16 (HI16 carry from the paired LO16), zeroes BSS, links import stubs by export slot, lists unlinked imports; `static_differences` compares with a captured IOP RAM once; `Footprint` records every fetched byte and every byte read before written (stack included) during an interpreter run | generic (`tests/test_iop_disc_image.py`: synthetic modules, every relocation kind at five bases, the carry case, linking, overlap refusal, footprint) | IRX bytes read from the user's disc, chosen bases, your IOP interpreter | nothing; see its docstring for base independence and the footprint proof |
| `drive_replay.py` | Library for the comparison-only drive replay: reads per-beat tables, refuses tables whose recording did not reproduce, merges tables along a path with one anchor per phase (`write_table`) or along a chain of takes without anchors (`guided_table`), derives loader reads from a recording's per-tick loader record (`loader_reads`), parses the run's report line | reference | the recorders' output folders; for `loader_reads` a recording trace and the disc image | `loader_reads` decodes this game's loader task record; the report regex matches this port's log line; table formats are reusable |
| `record_drive_replay.py` | Re-drives recorded route beats on the emulator and samples the game's stream read sequencer once per field to get each read's seek fields; writes `<beat>.reads` and a receipt; a re-drive that does not reproduce the recording is written as `.reads.diverged` | reference | the decomp repo's emulator harness (`route_capture`), recorded beats with source states and inputs | sampled addresses and byte offsets (main-loop counter, sequencer block, lane records), the harness import |
| `record_drive_replay_guided.py` | The same for whole kept takes replayed from their own start state, keyed by the issuing tick's counter; `--loader` adds inline log probes on the loader's read call and poll return (per-read busy polls); `--bank` adds probes on the sound-bank transfer's status and acknowledgement answers; `--reextract` re-derives tables from the kept raw samples | reference | the decomp repo's emulator harness (`record_guided_run`, `pcsx2_session`), kept takes (`start.json`, `end.json`, input records), the disc image for file ids | every address and probe PC, the call-record layout of the emulator's probe log, take folder names |

Config keys used: `[tool.iop] port_root` (path of the port checkout, absolute or
relative to the config's folder). The decomp root is the config's folder.

Game-tied constants were left in place on purpose (status `reference`): these files
are worked examples of the method, not drop-in tools. Nothing in them is disc bytes:
they hold addresses, ids, cue numbers with our own provenance notes, and seven loader
cursor addresses the exporter recomputes from the user's disc and requires to match.

Another copy of the two recorders lives in `tools/emulator/port_side_reference/`
(written by the emulator-tools pass; it finds the checkouts through the `PORT_DIR` /
`DECOMP_DIR` environment variables). The copies here use `ps2project.toml` through
`_roots.py`; the recording logic is the same. Keep one when the library is tidied.

## How these fit together

```
user's disc image + pinned boot ELF
   |-- export_streams.py -----------> <port>/assets/streams/streams.emst (+ .json)
   |                                     read by runtime/core/iop_stream (sector reader)
   |-- export_module_loader.py -----> <port>/assets/module_loader/modules.emml (+ .json)
   |      ^ export_level_module_pack.py (later areas, separate pack)
   |                                     read by runtime/core/module_loader (host drive)

kept emulator recordings (beats or takes)
   |-- record_drive_replay.py ----------> build/drive_replay/<run>/<beat>.reads
   |-- record_drive_replay_guided.py ---> build/drive_replay_guided/<take>/<take>.reads
   |        --loader -------------------> <take>.loader   (L lines)
   |        --bank ---------------------> <take>.bank     (B / O / C lines)
   v
drive_replay.py  write_table(...) / guided_table(...)
   --> one merged table file: optional "@ phase counter" anchors,
       "counter sector count fields", "L counter file sector sectors busy",
       "B counter end calls answers"
   --> the port reads it through its comparison-only developer switch
       (with the optional disc-drive timing switch on); stream reads go to the
       stream drive, L lines to the module loader's drive, B lines to the sound-bank
       transfer; every run reports served / near / differed / missed counts.
```

Order of work on a new game:
1. Write the two exporters first (the port cannot boot without the packs; a sector
   that was not exported is a fault, never silence).
2. Ship host speed. Add the optional drive model from a capture of the game's own
   read sequencer and the drive registers.
3. Only when long comparisons break on per-read drive noise, add the recorders and
   the replay table; record loader reads and bank-transfer answers as well as stream
   reads, and refuse every table whose recording replay did not reproduce.

Related tools elsewhere in the library: `tools/audio/iop_tick_align.py` (driver-tick
phase entries from an IOP-tick capture), `tools/audio/capture_sound_original.py`
(per-tick EE sound state and exchanges), `tools/overlay/` (decomp-side overlay
split / link / pack), `tools/emulator/` (session and capture harnesses the recorders
import from the decomp repo).

## Emulator fork client (2026-12-05)

`record_drive_replay_guided.py` follows the general fork's client 23474dc19 (fork version 0.8.0). Not run against an emulator.
Its replays go through `record_original_play.open_session()` (the project's run lock and
keep root), `replay_config_for(start)` (the take's block mode and probe-block shape),
`timeline_args(take)` (every pad slot the take used) and `instance_root(inst)` (the write
root the client reports).
