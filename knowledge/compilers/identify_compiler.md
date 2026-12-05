# Identify the compiler (and the build) behind each region of a PS2 executable

Use this when you start a PS2 matching decompilation, when a region or a single function
refuses to match and may be routed to the wrong compiler, or when you need to tell
compiled C from library code and from hand-written assembly. One retail executable
normally contains code from at least two compilers and several assemblers.

Claim kinds: *PS2 / toolchain fact*, *compiler behaviour*, *tool behaviour (splat,
objdiff)*, *project convention*. "Ext." = Extermination (SCUS-97112): game code by
Metrowerks CodeWarrior, SDK and C library by Sony's ee-gcc.

## 1. Procedure

1. **Read `.comment`** of the boot ELF (`readelf -p .comment`). `MW MIPS C Compiler
   (x.y.z.w)` = Metrowerks CodeWarrior for PS2; a `GCC:` string = ee-gcc. Also check for
   debug sections and a symbol table: a stripped ELF with only `.comment` / `.reginfo`
   is the hardest tier.
2. **Do not stop there.** `.comment` names the compiler *core* of the game's own
   objects. Two different CodeWarrior product builds (2.3 build 991202 and 2.3.3 build
   000906) both write `2.3.1.01`; 2.4 and 3.0.x write `2.4.1.01`
   ([mwccps2_versions.md](mwccps2_versions.md)). And the SDK / libc / libgcc objects
   linked into the same file were built by Sony with ee-gcc, whatever `.comment` says.
3. **Find the region boundary** with the tells in §2. Typical layout: start-up code and
   the Sony libraries (kernel glue, DMA / graphics / pad / CD / SIF RPC / MPEG / sound
   driver clients, newlib, libm, libgcc soft-float) first at low addresses, the game's
   own code after them. Ext.: libraries from the load address 0x00100000 up to the
   unit at 0x00128350, the first CodeWarrior unit at 0x00128390 (the boundary by the
   matched units' per-file compiler routing; about 710..930 functions depending on how
   they are counted), game code above.
4. **Route per file, not per project** (*project convention*): each source file
   carries its compiler and flags. Ext. end state: 1709 files on mwcc 2.3.3, about 570
   on mwcc 2.3 build 991202 (the default), 2 on mwcc 2.4, 660 on ee-gcc.
5. **Sweep before you spell.** For any unit that does not match, compile the unchanged C
   with every compiler and build on hand (and small-data thresholds 0 / 4 / 8) before
   editing it. Ext.: of 85 units stuck below 100% under the default build, 29 matched
   with no source change — all 19 in the library address range under ee-gcc `-O2`, and
   10 game functions under mwcc 2.3.3.
6. **Neighbours share a compiler and usually a build.** A function that needs another
   build than its neighbours is suspicious in both directions (Ext.: one function
   filed under 991202 was 2.3.3 like its neighbours; the tell was the order of its
   jump-table address build).

## 2. Tells in the code

| Feature | CodeWarrior `mwccps2` 2.3.x | ee-gcc 2.9x (Sony) |
|---|---|---|
| Saving the return address and callee-saved registers | **128-bit** stores, 16-byte stride | **64-bit** stores; 16-byte stride on 2.9-991111 (2.96 lays the saves out differently) |
| Register-to-register move | The EE byte-add of the source with zero (also used to zero a register) | 64-bit add of zero |
| Call delay slots | Filled (last-computed argument, a sunk constant store, a saved-register copy) | Often left empty by the 2.9 assembler; the 2.96 assembler fills call / return slots with the preceding instruction |
| Frame pointer | Not used | s8 used as frame pointer in some functions |
| Float constants | Integer bit-pattern build moved into a float register | Same form when the assembler gets `-G0`; a gp-relative literal pool otherwise (a build-flag trap, see [eegcc.md](eegcc.md)) |
| `switch` | Compare chain in reverse label order with branch-likely slots; dense tables in the function's own `.rodata` | Decision trees; tables in `.rodata` too |
| Tail calls | Direct jump for a final call in a `void` function; indirect jump for a pass-through pointer call | Sibling jump only when the caller returns `void` |
| `double` arithmetic | Calls to CodeWarrior runtime helpers | Calls to soft-float routines by libcall name |
| Small data | gp-relative for objects up to `-sdatathreshold` (default 8) | `-G` |
| Per-function object layout | One `.text` section per function plus a `.mwcats` catalog section; local data symbols named `@NN`; ELF flags mark EABI64 | One `.text` per file |

Notes:

- The byte-add-with-zero move is the single most misread instruction on this platform:
  it is a move, not vector code ([vu0_mmi_inline_asm.md](vu0_mmi_inline_asm.md) §1).
- A function with 64-bit saves that "cannot match under mwcc" is not a wall; it is
  ee-gcc code. Ext.: several soft-float routines sat mis-filed as mwcc (one even
  declared `void`); they matched at once in fp-bit's own source shape under ee-gcc.
- Four decoder error stubs scored 0% under mwcc and 100% under ee-gcc: a `void` call in
  tail position becoming a jump was the tell.
- A linker tell: the Metrowerks linker (`mwldmips` / `mwldps2`) produces overlay modules
  with their own header format; if the disc has such modules, the game code is
  CodeWarrior's even where `.comment` was stripped (Ext.: the `MWo3` overlay files).

## 3. Tells in the names and the disassembly

- splat names a function `sub_<text>` after a nearby string. Names that read like
  library messages ("... is not used", "Invalid macroblock type ...", "TTY receive
  error") identify Sony library code in the low address range: route to ee-gcc.
- splat's "handwritten function / instruction" comments are heuristics. A trapping
  add-immediate with a small constant is emitted by mwcc for switch-index
  normalisation. *A label is not evidence: read the definition.*
- Data mis-split as functions: a table whose words happen to decode as branch-and-link
  instructions, with zero references, is data (Ext.: an 8-entry, 36-byte-stride table
  and several microcode blobs were listed as functions for months).
- Functions split or merged at a false boundary (a head with a prologue and no return
  followed by a tail with no prologue and zero call references; or a tiny tail-jump stub
  merged with its successor) look like unmatchable code under any compiler: fix the
  symbol table first ([../decomp/pipeline.md](../decomp/pipeline.md)).

## 4. Recognising stock library code

Large parts of the library region are unmodified open-source or SDK sources.
Reconstructing the upstream implementation in its own shape (macros, statement order,
types) is usually an exact match and far faster than decompiling. Seen in one game:

| Family | Recognisable by | Notes |
|---|---|---|
| newlib libc: `__sfvwrite`, `__swsetup`, `__smakebuf`, `_vfprintf_r`, `__sread` / `__sseek` / `__sclose`, `fflush`, mprec / `_dtoa_r`, `_mbtowc_r`, dlmalloc 2.6 | FILE struct offsets, reentrancy pointer argument, CHECK_INIT blocks | `long` is 64-bit on the EE ABI; write prototypes accordingly |
| newlib libm (fdlibm float kernels: sin / cos / tan kernels, `__ieee754_sqrtf`, `asinf`, `acosf`, `floorf`, `scalbnf`, `modff`, rem_pio2) | Word access to float bits through union macros, magic polynomial constants | Spell constants as macros so no unused data is emitted |
| libgcc2 / fp-bit soft float (`__divdf3`, `__muldf3`, `__mulsf3`, `__divsf3`, pack / unpack, `__fixunssfsi`, 64-bit divide helpers) | Class-tagged unpacked number struct, bitfield unions | Often mis-filed as game "float helpers" |
| Sony SDK libraries (DMA channel waits, graphics environment setters, vector / matrix helpers with VU0 macro code, pad, CD, SIF RPC bind / call / reply, MPEG demux and bit reader, thread and semaphore wrappers) | Hardware register addresses as volatile bitfield structs, RPC client records | Use public SDK-shaped struct layouts you derive from the code; do not use leaked documentation |
| EE-specific assembly in libc (MMI memcpy, memset, strlen, strcpy, ...) and crt0 | MMI arithmetic, no frame | No C form: keep as assembly |

Assembler and compiler **versions can differ inside the library region**: Ext. needed
ee-gcc 2.9-991111 for most SDK code, the 2.96 assembler for 38 files, and two memory
routines appear to need a later compiler (not confirmed: **unverified**). Treat "a later build" as a per-file property there too
([eegcc.md](eegcc.md)).

## 5. When to suspect the label instead of the compiler

- 0% or a very low score on a small function with a correct-looking body: wrong
  compiler, wrong small-data threshold (first instruction's addressing mode), or a wrong
  function boundary.
- A whole category resists (all float users, all jump-table users, all functions that
  touch one global): a flag is not reaching a stage, or the expected objects are built
  wrongly — not a compiler limit ([matching_triage.md](matching_triage.md) step 0).
- A residual that only a different *point release* fixes: record the build per file;
  never switch the project default (a global switch regressed 41 of 1102 matched units
  in Ext.).

## 6. When the compiler is not one this library knows

The catalogues here cover CodeWarrior for PS2 2.3 to 3.0 (`mwccps2`) and ee-gcc
2.9-991111 with the 2.9 and 2.96 assemblers. For anything else:

- **Reading `.comment` for another family** (*toolchain fact; the counts are printed by
  `tools/common/pin_target.py`*). Each object contributes one string, so the counts say
  how many objects each compiler built. A `GCC: (GNU) <version>` string gives the GCC
  version: ee-gcc releases followed GCC 2.9 (two snapshots), 2.95.x, 2.96 and 3.x over
  the console's life, and the version usually tracks the SDK release the report's
  library idents show. A CodeWarrior string with a core version above the ones in
  [mwccps2_versions.md](mwccps2_versions.md) is a later product release. Any other
  vendor string (for example SN Systems) is a third family. No `.comment` at all:
  decide from section 2's tells, which separate CodeWarrior from GCC on any version
  (width of the register saves, the move idiom, delay-slot filling, one text section
  per function).
- **A later ee-gcc is not ee-gcc 2.9 with new flags.** The tells in section 2 marked
  2.9 and 2.96 were measured; for 2.95.x and 3.x they are **unverified**. Re-measure
  them on twenty leaf functions before routing a region.
- **What to do:** [../lessons/when_the_game_differs.md](../lessons/when_the_game_differs.md)
  section 1 (what transfers, what to build, where the new catalogue goes).

## Sources

- `docs/PS2_DECOMP_PLAYBOOK.md` §4, §6, §9; `docs/fanout/MATCHING_REFERENCE.md` §1, §2,
  §9(d), §10.
- `docs/fanout/MATCHING_GUIDE.md` (m3-matching round "Check the compiler before the
  source"; queue batches 35, 39, 52; fifth and sixth wave batches in git history).
- `docs/PROGRESS.md` (s82 ee-gcc finding; s84 SDK lane; "NOT A WALL — paddub register
  moves").
- `tools/decomp/build.py`; `tools/overlay/fill_overlay.py` (object ELF flags);
  `tools/decomp/test_tu_static.py` (`.mwcats`); `docs/OVERLAYS.md` (overlay module
  format); directive tallies counted over `src/*.c`.
- Project memory: `label-is-not-evidence.md`, `readable-c-frontier-exhausted.md`,
  `eegcc-sdk-compiler.md` (index entry), `mwcc-scheduler-model.md`.
