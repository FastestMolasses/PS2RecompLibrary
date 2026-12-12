# Every asset from the player's disc alone

Use this when a native port's exporters read emulator captures (EE RAM, GS memory, IOP
RAM, save states) and the port has to ship, or when you plan the asset pipeline of a new
port so that it never depends on captures. It gives the release gate, a triage of what a
capture really supplies, the patterns that replaced each kind, the one-command setup and
how the first project proved it.

Claims are *project convention* or *measured on the first project* (Extermination port,
2026-12-07, one day, about ten lanes) unless marked otherwise. The tools named are in
this library; the first project's file names are given as examples.

## 1. The release gate

**Every file the port opens is made from the player's disc alone, by one recorded
command, on empty checkouts.** Prove it like this (*project convention*):

1. Fresh checkouts of every repository involved: no `build/` (so no captures), no
   unpacked archives, no Python environment, no assets tree.
2. Run the whole composed recipe once, in order, with one command
   (`tools/assets/pipeline/setup_assets.py`, section 5).
3. Check the **required-file list**: every file a whole playthrough opens, logged with
   an open() interposer (`tools/testing/openlog/`), not the list the steps claim.
4. Compare with the installed tree: binary assets byte-identical; reports (JSON receipts,
   verification fields) may differ only in capture and verification fields.
5. Build the port in that tree and run one short game test.

Why the whole run and not per-step proofs: in the first project each lane proved its
steps on a clone of the installed assets and passed; the first run of the composed
recipe on truly empty checkouts found three ordering bugs and 18 files that no step
listed (hand-run movie exports, shadow proxies, two screens). **Cost:** none of that was
visible in any lane's proof.

Measured at the start (an audit of the step map): 120 of 195 export steps needed
emulator RAM captures, and about 240 installed files came from steps nobody had listed
(hand-run passes, seeded manifests). At the end: 244 of 244 steps exit 0 in 18 minutes
on empty checkouts; 412 of the 413 required files byte-identical, the 413th (a text
manifest) equal in every non-comment line; all 912 binary files the run makes
byte-identical; 277 JSON reports differ only in capture lists and verification fields;
the port builds without warnings and its New Game control test passes (port
`docs/DISC_ONLY.md` "The one command", port bf0e9d25).

**Keep verification out of the files the runtime reads.** The disc-only conversion was
cheap because every capture-dependent field lived in a report the game never opens.
A field the runtime requires that names a capture (the first project's sound-effect
table carried a digest of the reference IOP RAM in its header) has to be replaced by a
committed constant on the disc path: avoid such fields in new formats.

## 2. Triage: what does the capture give this exporter?

Read each capture access and put it in one class (*measured: the first project's 120
capture-dependent steps sorted into these four, with A and D the large majority*):

| Class | What the capture supplies | Replace it with | Section |
|---|---|---|---|
| **A** disc bytes the loader placed | resident files, sound-bank headers, an overlay, a descriptor buffer, at the addresses the load chose | the disc's descriptors plus the loader's placement rule: rebuild the same memory image | 3 |
| **B** a few run-time numbers | load cursors, which ids live owners bound, handle bindings, which runs of a boot image stay constant | a committed table of numbers (never bytes), derived from the captures once and asserted against them whenever they exist | 4 |
| **C** GS memory | texels and palettes resident at run time | replay the original upload chains from the disc | 6 |
| **D** verification only | a post-hoc equality between the output and RAM | make the check run only when recorded captures exist | 3.2 |

- **A "needs a capture" exporter often only verifies.** Check whether the capture feeds
  bytes into the output or only a comparison after it. The tell: a hard error such as
  "no capture to verify against" on a path whose output bytes all come from the disc.
  In the first project, seven library, run-time-table and boot-script exporters were
  class D throughout, and the eighth needed one number table (port `docs/DISC_ONLY.md`
  "disc-libs").
- **Most exporters need plumbing, not new reverse engineering.** With A and D dominant,
  a day of lanes converted all of them; only class B needed new facts.
- **Do D first, then A** (one shared stand-in serves every A exporter), **then B and C**.

## 3. The capture-shaped stand-in (class A)

### 3.1 Rebuild what the load leaves

Model the memory image that one level load leaves, from the disc alone: the boot
ELF's load segment, every resident region the boot, title and New Game loads place,
the level's blocks and sound-bank headers at their read addresses, the pointer table
and its cursors, the level bytes the loader latches, the descriptor buffer, the code
overlay (and its zeroed BSS). Everything the game writes after the load (actor pools,
records, overlay data the scripts rewrite, the scratchpad, GS memory) is **not**
modelled.

Give the stand-in the same interface as a capture object, plus a flag:

```python
class DiscCapture:                       # made-up names; the shape is the point
    disc = True
    path = None                          # no file behind it
    spad = None                          # scratchpad: not modelled -> a read fails loudly
    gs = None                            # GS memory: not modelled -> a read fails loudly
    def __init__(self, level, sub=0, cursor=None):
        self.name = f"disc:{level}.{sub}"
        self.ram = build_load_image(level, sub, cursor)    # the loader's rule over disc bytes
        self.ranges = [...]              # (label, lo, hi, kind): what each byte last received
```

`ranges` separates **claimed** kinds (resident, bank, table, descriptor, overlay: the
model asserts these bytes) from **background** it carries without a claim (the ELF
segment as loaded, BSS). A `verify` command compares every claimed range with every
capture whose last completed load is the same (level, sub) and explains every
differing byte. First project: 724 captures in 60 load states, about 10 s; every
difference had a named cause (hulls re-transformed at run time, a later page module
over the same region, a run-time flag byte in bank headers, a rewrite after boot whose
writer is unknown); overlay code byte-equal in all 724 (port `docs/DISC_ONLY.md`
"disc-foundation").

### 3.2 One split for the checks

- `recorded(caps)` = the captures that are real recordings. **Every RAM comparison runs
  over `recorded(caps)`**; with only the stand-in it runs over nothing and the
  exporter prints one line saying the checks were skipped.
- Pointer words come from `caps[0].ram` in both modes (the model's words on the disc
  path).
- One environment switch forces the disc path while captures exist (the first project:
  `EM_DISC_ONLY=1`), so the disc path can be compared with the capture path on the
  same machine.
- The fallback is three lines in each level's configuration module: no capture folder
  holds a RAM file, or the switch is set, then return the stand-in. Put the helper in one
  shared module.

The byte path of the exporter is not touched: that is why the conversion is safe.

### 3.3 Cursors that grow with play

A load address can depend on the route. First project: an allocation cursor grows with
every flat area visited (each area's bank header stays allocated), so one area loads at
different addresses after different routes. An export that writes load addresses must
use the cursor its captures had. Pin it per (level, sub, export profile) in a committed
table: a `derive` command (needs the captures) runs each profile in its own process,
records the value and checks that every capture of the profile agrees; a missing key is
an error, never a guess (port `tools/disc_cursors.json`, ten distinct values).

## 4. Run-time numbers (class B)

### 4.1 Committed number tables

Numbers only: ids, offsets, sizes, handle values, capture folder names, hashes. Never
disc bytes, never RAM bytes. The pattern (*project convention*):

- `derive` regenerates the table from the captures and is the only writer.
- With captures present the exporter recomputes the facts and **asserts** the table
  (or warns that it is stale); without them it reads the table.
- The output is byte-identical either way.

First-project examples: the (offset, size) runs of the boot image that no recorded
state changed (97 pairs; the disc path fills their bytes from the ELF); sound-bank slots
the driver refuses, with the reason wording the registry prints; load cursors (3.3).

### 4.2 A rule instead of a table, when one holds

Prefer a rule over the disc when one fits every recording. First project: which sound
banks an area registers had been read from the driver's tables in RAM; one rule over
the level container's rows held in all 35 recorded scopes, so the disc rule binds and
the capture runs assert rule = capture for every scope; only the few refusals needed a
facts table (port `tools/sfx_disc_rule.py`).

### 4.3 A census with a digest guard

When an asset's content is **chosen** by run-time state (which models live owners bound,
which texture keys a page replay drew), a table alone is not enough: a disc path that
silently loses facts still writes a plausible file. Do all three:

1. **Pin the facts per capture** in a committed census (ids, owners, keys, capture
   names; numbers only).
2. **One code path:** the capture path and the disc path run the same key code over the
   same fact list (the capture path reads the facts from RAM and requires them to equal
   the census row of that capture's name; the disc path takes the rows).
3. **A digest of the final key set** per output (count + SHA-256). The disc path refuses
   an output whose digest differs, or that the census does not name.

A `check` mode (needs the captures) runs the census path over the disc-built image
beside the capture path and requires equal key lists, so every profile is proven before
its disc fallback exists. First project: a catalog that silently lost the owners' keys
(396 textures instead of 460) is refused; all 27 profiles passed `check` (port
`tools/texture_census.py`).

## 5. The one command

- **A setup tool** (`tools/assets/pipeline/setup_assets.py`): reads the ISO9660 image
  without mounting, checks the pinned boot ELF hash, prepares once (ELF in place, a link
  to the image, archives unpacked, a Python environment), runs the recipe in order with
  a log per step (`--from` after a failure, `--keep-going` to list every failure), then
  checks the required-file list.
- **A generated recipe** (`tools/assets/pipeline/build_asset_recipe.py`): a base recipe
  proven on an empty checkout (the first level), then the step map in order, changed by a
  committed rules file: producers before the step that copies their output, moves (a
  step that compares with another's side files runs after it), hand-run steps
  (movies, proxies, screens). One file, one writer; regenerate whenever the step map
  changes (`--check` in CI).
- **The required list** comes from an open() log of a whole playthrough
  (`tools/testing/openlog/`): successful opens under the assets folder. Files no run
  opens are not made (in the first project, 57 installed files no run opened: old
  stand-ins, legacy meshes, an old message bank).
- **Order-independent editors.** A tool that edits a shared manifest should replace its
  lines in place and skip a missing manifest, so its result does not depend on run
  order; one that appends moves lines and must run before the generator.
- **Report differences are expected** in disc mode: capture lists, verification
  results, absolute source paths, stale words of a previous load. Keep them in reports.

## 6. GS memory and run-time GS state (class C)

- **Texels: replay the original upload chains from the disc.** Prove the replay once by
  decoding every texture key against the capture's GS memory; on the disc path check
  that every TEX0 the model reads touches only blocks a disc upload writes (first
  project: 42 textures of one costume decode identically; port `docs/DISC_ONLY.md`
  "disc-shadows"). Method: [textures_clut_gs.md](textures_clut_gs.md) section 5,
  [../ps2/gs_conformance_method.md](../ps2/gs_conformance_method.md).
- **Draw state written only at run time: run the original builders.** Execute the
  original setup and builder routines (an instruction-level interpreter,
  [../recomp/original_instruction_oracle.md](../recomp/original_instruction_oracle.md))
  over the disc-built load image, in the order the game reaches them, and read the
  state at the kick you need. Stop at the builder's own end (when it returns or enters
  the next builder, whose list follows the one being read). Skip calls that need the
  run-time camera when they come after the kick being read, and print each such
  boundary. First project: eight area backgrounds (texture register, colour, clamp,
  filter, test, depth registers of one render channel) came out byte-identical; the
  state did not depend on the load cursor (port `tools/export_disc_state.py`).
  Without the stop, a later call reached a VU0 instruction the measured float model
  did not define: **stop as early as the output allows.**

## 7. IOP code from the disc's IRX files

For oracle runs of original IOP code (a sound driver's dispatcher, a library's
setters) the IOP RAM of a save state is not needed: load the modules from the disc
(`tools/iop/iop_disc_image.py`; rules and proofs in
[../ps2/iop_and_disc_streams.md](../ps2/iop_and_disc_streams.md) "IOP modules from the
disc"). The read-before-write footprint of the runs is the proof that nothing else in
IOP RAM matters, and it exposes original code that reads uninitialised stack.

## 7b. Rewriting the exporters natively, proven against the Python oracle (2026-12)

When the player's machine must build its own assets without Python, the first project rewrote
all 244 recipe steps in C (36 s against 22 min of Python). Evidence: port `docs/NATIVE_ASSETS.md`,
`tools/assetbuild/`; library `tools/assets/pipeline/` (`check_exporter_pins.py`, `compare_native.py`,
`trace_step.py`, `gen_data.py`, `recipe_steps.py`).

- **Prove each step against the Python oracle, per step**, with self-check hooks over far more
  cases than the recipe uses (74 resource-table cases in seconds; 879 model cases; 1,232
  animation cases). Differential self-checks are cheap: the native side writes random cases +
  hashes, the Python oracle replays them (400 IOP effect sequences in 3 s at original and moved
  load addresses). The self-check must list its own cases on the Python side (replaying only the
  native side's keys hides skipped cases); record refusals as "error" on both sides.
- **Steps that edit a file in place need prefix-chain proofs** (native vs fresh Python after every
  step of the chain) and a "run this step's Python fresh" mode. A flag that changes a shared
  function's behaviour must be cleared at call start or a failed step leaks it into the next.
- **Pin each exporter's digest at proof time** and fail cheaply when an exporter changes after
  its native step was proven. After an exporter changes, the shipped native builder must change
  with it. Before/after whole-build byte proofs must run from the same folder path when reports
  record absolute paths; exporters should write relative provenance, never machine paths. Check
  that the reference tree is not older than its exporter before blaming the port.
- **One full-semantics EE interpreter with hooks** reproduced every ad-hoc Python oracle executor
  (32-bit registers, simplified ops) byte for byte: prove equality against it instead of porting
  each executor.
- **Whole-bank self-checks beat recipe cases** for float code: Python 3.12+ `sum()` over floats is
  compensated (Neumaier); `x ** 0.5` calls libm `pow` (differs from sqrt on ~0.1 % of inputs;
  clang folds pow(x,0.5) to sqrt: call pow through a volatile pointer); `%.Nf` rounds the exact
  value like Python's `round()`; fold "-0.000" to "0.000" and never let NaN match.
- **Map the ISO and resolve archive members as views of the data file** instead of unpacking.
  Embed committed tables as C string literals, one per line, under MSVC's 64 KB literal limit.
  Scratch trees feeding later steps belong in an in-memory folder, never files outside `out_dir`.
  Parallel porting lanes must grep for an existing native function first.
- **Disc-only exporters can still read developer captures** on the machine: prove the whole recipe
  fresh into ONE empty folder against a fresh Python run, field by field for reports.
- **Texture-level deduplication of per-variant packs** as one last step: see
  [../recomp/performance.md](../recomp/performance.md) section 7b item 10; check an `open()` log
  from a RENDERED run before deleting an "unread" output.

## 8. Pitfalls

| Symptom | Cause | Rule |
|---|---|---|
| A lane's steps pass; a later lane's run of an older wrapper fails | a shared helper's signature changed and five per-area wrappers that call or monkeypatch it by name broke silently (port 9ce9932b, 5bdee282) | after changing a shared exporter helper, grep every caller and every monkeypatch by name and run them |
| Per-lane proofs all pass; the whole run on empty checkouts fails | each proof ran on a clone of the installed assets: ordering bugs and unlisted files are invisible there | section 1: one composed run on empty checkouts |
| The open() log is empty on macOS | the command went through `/usr/bin/timeout`, `env` or the system `python3`: System Integrity Protection strips `DYLD_*` from them and their children | launch the program or a non-system interpreter directly |
| The logger's switch never reaches the game | the test harness filters its own environment prefix from the child | name the logger's variables outside the project prefix (`OPENLOG_*`) |
| A disc-built catalog is smaller than the captured one | the run-time facts (owners) were not in the disc image | census + digest guard (4.3) |
| One level's assets differ only after a different route | a growing load cursor | pin it per profile (3.3) |
| A split/copy step copies an incomplete tree | its producers did not run first (they write an ignored build tree) | the rules file's `producers` |

## Sources

- port `docs/DISC_ONLY.md` (every section: "disc-libs", "disc-spu2", "disc-sfx",
  "disc-foundation", "disc-shadows", "disc-scene", "disc-areas-a", "disc-areas-b",
  "disc-textures", "disc-receivers", "The one command")
- port `tools/setup_assets.py`, `tools/build_asset_recipe.py`, `tools/disc_capture.py`,
  `tools/area_disc.py`, `tools/disc_cursors.py`, `tools/texture_census.py`,
  `tools/sfx_disc_rule.py`, `tools/export_disc_state.py`, `tools/iop_disc_image.py`,
  `tools/export_boot_constants.py`, port `CLAUDE.md` ("Assets")
- port commits 04061f87, 3b0db394, 7681131d, 9fa64b53, e54869ef, a8ecf166, 9ce9932b,
  5bdee282, 3c68eb0b, 517b519a, bdce50f9, bf0e9d25
- decomp `docs/LIBRARY_INBOX.md` (the ten lines of 2026-12-07)
- Decomp inbox 2026-12-07 `native-assets*`, 2026-12-10 `perf-assetsize`.
