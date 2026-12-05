# VIF, VU1 and GIF in a native port: packets, microcode, draw lists

Use this when a native port has to turn the display lists a PS2 game builds (DMA chains
of VIF codes, VU1 microcode uploads and GIF packets) into the primitives the GS draws,
exactly. It covers what each stage does, how the Extermination port reproduced VU1
microcode without an interpreter at run time, what was measured and what is only a
model, and a step-by-step method for the next game.

Related: pixel rules after the GIF are in [gs_exact.md](gs_exact.md); the float rules
every lane operation follows are in [ee_float_model.md](ee_float_model.md); how the
primitives reach a backend is in [../recomp/render_architecture.md](../recomp/render_architecture.md);
fields and presentation are in [display_and_fields.md](display_and_fields.md); capture
recipes are in `../emulator/`.

Claim labels used below: **HW** = PS2 hardware/SDK fact from public documentation,
confirmed here by the route named; **HW (measured)** = measured in the emulator's
software GS or interpreter by our own probe; **MODEL** = an interpreter assumption that
no capture confirms; **CONV** = project convention; **TOOL** = tool behaviour;
**unverified** = not checked by anything.

---

## 1. What the port did, in one table

| Stage | Original | Port (Original profile) | Proof |
|---|---|---|---|
| Packet builders (EE code) | game functions append DMA tags, VIF codes, GIF data to buffers | the same functions translated to C, writing the same bytes at the same original addresses ("views" of EE memory) | original-instruction oracle per function, byte compare of memory |
| DMA source chain | DMAC walks tags | one generic walker (`em_chain_page.c`: page, list and call modes) | synthetic and captured lists, fuzzed corrupt lists under ASan/UBSan |
| VIF1 | unpacks to VU1 memory, uploads microcode, starts it | the walker executes the VIF codes the game uses; any other code faults | same |
| VU1 microcode | runs on VU1 | **hand-translated C per program** (header-only kernels), never interpreted at run time | kick-for-kick equality with a Python VU1 machine (`tools/gs/vu1_vm.py`, reference) that executes the ORIGINAL microcode words read from the user's own ELF |
| GIF | PATH1 (XGKICK), PATH2 (DIRECT) | the walker decodes PACKED/REGLIST tags into a GS vertex queue and hands each primitive, with its state, to the GS model | independent GIF decode in the tests; pixel compare of whole fields against the emulator's software GS |
| Kick of the frame list | DMAC/VIF1 registers | renderer boundary: the list address is handed to the walker | list bytes compared; pictures compared |

CONV: nothing interprets PS2 machine code at run time. Interpreters exist only in test
tools, as the oracle for the translations.

---

## 2. DMA source chains

HW (public DMAC documentation; every rule below is exercised by the port's walker over
captured lists):

- A DMA tag is one quadword. Low word: QWC bits 0..15, PCE 26..27, ID 28..30, IRQ 31;
  second word: ADDR (31 bits) and SPR (bit 31 of that word = scratchpad address).
- IDs: 0 REFE, 1 CNT, 2 NEXT, 3 REF, 4 REFS, 5 CALL, 6 RET, 7 END.
  - CNT: data follows the tag; next tag follows the data.
  - NEXT: data follows the tag; next tag at ADDR.
  - REF: data at ADDR; next tag follows this tag.
  - CALL: data follows the tag; next tag at ADDR; the return address (after the data)
    is pushed. The stack is two levels deep.
  - RET: data follows; pop. END: data follows; the transfer stops.
- **TTE decides whether the tag's upper 64 bits reach the peripheral.** With TTE off
  only the data is transferred.

Rules that cost time:

- **Check TTE before reading VIF codes out of a tag.** Extermination example: the
  builders never write a tag's upper 64 bits; captured pages hold stale bytes there
  that decode as plausible VIF codes (an STCYCL and an UNPACK). Transferred, they would
  derail VIF1, so tags are not transferred, and two microcode packets "carry" a FLUSHA
  and an STCYCL in their own tag that are therefore never sent. Symptom: a replay that
  honours tag-embedded VIF codes writes rows to the wrong VU addresses.
- **Mask addresses the way the DMAC does** (the engine wrote 28-bit addresses) and
  fault on what the game never uses (IRQ, PCE, SPR tags, a third CALL level) instead of
  guessing.
- **Know where each walk ends.** Three walk modes were needed: *page* (ends where the
  chain reaches a known address at the top level), *list* (ends at the top-level END,
  whose data is transferred) and *call* (a sub-list a frame list CALLs; ends at its own
  top-level RET). The wrong terminator faults.
- **Find the kick through indirection.** Extermination example: only one function in
  the boot ELF contained the VIF1 channel's register addresses as literals (the GS
  readback driver); everything else fetched the channel base from a table of ten DMAC
  channel bases and called one generic kick (wait for STR clear, write MADR and QWC,
  set STR). Greps for the channel address found nothing. Search for the table of
  channel bases and its accessor instead.
- **A REF chains static data without copying it.** Microcode packets, GS state blocks
  and model blobs stay where they are loaded; the per-frame list only points at them.
  A model file can therefore *be* a VIF stream (header, then per block STCYCL + UNPACK
  + vertex records + MSCAL/MSCNT), sent verbatim by one REF.

Tool note (TOOL): an early finding labelled the CALL tag (ID 5) as "CNT continuation";
it was wrong and the later packet-chain work corrected it. Decode IDs from the table
above, not from an older note.

---

## 3. VIF1

HW (public VIF documentation; the listed codes are the ones the port's walker executes
and its tests cover):

| Code | Name | Effect the port models |
|---|---|---|
| 0x00 | NOP | nothing |
| 0x01 | STCYCL | CL = imm bits 0..7, WL = bits 8..15 |
| 0x02 | OFFSET | OFST = imm; DBF = 0; TOPS = BASE |
| 0x03 | BASE | BASE = imm |
| 0x04 | ITOP | (refused: the game's lists never use it) |
| 0x05 | STMOD | only mode 0 accepted |
| 0x10 / 0x11 / 0x13 | FLUSHE / FLUSH / FLUSHA | no effect in a sequential model (section 6) |
| 0x14 | MSCAL | start microcode at imm; TOP = TOPS; DBF flips; TOPS = BASE + (DBF ? OFST : 0) |
| 0x17 | MSCNT | continue at the instruction after the last end; same buffer swap |
| 0x20 | STMASK | one data word |
| 0x4A | MPG | NUM instructions (0 = 256) of 8 bytes to micro address imm |
| 0x50 | DIRECT | imm quadwords of GIF data on PATH2 |
| 0x60..0x7F | UNPACK | vn = bits 2..3, vl = bits 0..1 of the code; bit 4 = mask; imm bits 0..9 = address, bit 14 = USN, bit 15 = FLG (add TOPS); NUM 0 = 256 |

- **UNPACK write cycle.** With CL >= WL (skipping write) record k lands at
  address + (k / WL) * CL + k % WL. Only V4-32 and V1-32 (one word copied to all four
  lanes) occurred; mask, USN, WL > CL (filling write) and STMOD offsets never did, so
  the walker faults on them. CONV: implement what the game uses, refuse the rest.
- **The double buffer.** A batch UNPACKs to TOPS-relative addresses (FLG), MSCAL makes
  that buffer the program's TOP and swaps TOPS, so the next batch unpacks while the
  program's output of the previous one is still being read by the GIF. Programs
  alternate their *output* area the same way. A port that runs each program to
  completion can ignore the overlap but must keep the TOP arithmetic exact: programs
  address inputs and outputs relative to TOP.
- **MSCAL vs MSCNT.** MSCAL enters at an address and usually runs set-up (load constant
  rows into registers); MSCNT resumes after the previous end and may skip that set-up.
  Whether a later upload of a constant row reaches an MSCNT batch depends on the
  program: Extermination example, the object kernel loads its colour/fog/guard rows on
  MSCAL only, while the level kernel's end is followed by a branch to micro 0, so every
  batch re-reads them. Read each program's tail.
- **The inherited cycle.** A program's first UNPACK can come before the list's first
  STCYCL (when the STCYCL sat in an untransferred tag). The cycle is then whatever the
  previous list left. Extermination treated it as CL == WL, the only setting under
  which the program finds its constant rows in one block: a **premise**, counted every
  time it is used (15 UNPACKs over the captured pages), not a measurement.
- **Identify a program by its upload**, not by guess: the walker recognises each MPG by
  the original address of its data, its instruction count and its target address, and
  an unknown MPG faults. A program split over several MPGs (each carries at most 256
  instructions) is accepted only as the complete, ordered set.
- **A cold-start primer may bypass DMA.** Extermination example: boot wrote two
  quadwords of VIF codes (STCYCL, STMASK, MSKPATH3, FLUSH and NOPs) straight to the
  VIF1 FIFO after resetting VIF1. A port needs nothing from it, but it explains state
  the first list inherits.

---

## 4. VU1 microcode

### 4.1 Approach: translate each program to C, prove it against the original words

CONV, and the main lesson of this area:

1. Each microcode program becomes one C routine ("kernel") working on a 1024-quadword
   data-memory array and an explicit register file (32 VF, 16 VI, ACC, Q, I, R, P, the
   24-bit clip history). The translation keeps the program's own order of loads,
   stores and kicks and cites micro addresses (instruction indices) in comments; it
   contains no original bytes.
2. A reference test runs the **original** instructions, read at test time from the
   user's own ELF, on a small VU1 machine written in Python, over (a) every batch of
   every captured display list and (b) synthetic batches built to take every
   conditional branch both ways and to hit zero and negative w, denormals, +-0,
   overflow, saturating conversions and wrap-around addresses.
3. Required equal on every batch: each XGKICK's address, in order; the kicked GIF
   packet bytes; all 16 KiB of data memory afterwards; every register.
4. Registers are randomised before each MSCAL in the test, so anything a program reads
   from a register it did not write shows up. Data memory is seeded only from uploads
   the replay saw ("no unknown input").

Why not ship the interpreter: the per-program C has no decode loop, can be specialised
(host FPU lanes, section 4.3), and the proof is stronger than trust in an interpreter
because the interpreter stays as an independent oracle (speed gain not measured: no
run-time interpreter was ever built to compare). Why not emulator code: the
project is clean-room; the VU1 machine was written from public instruction
documentation and checked against captures.

Extermination scale, for planning: 48 MPG packets in the boot ELF formed about 25
logical programs. The port translated the ones its routes run: an object kernel
(62 instructions), a level kernel (79), a face-morph program (80), sprite/snow/streak/
line particle programs (322..386 each, variants of one another), a background grid
program (79), floor/ripple/surface programs (142..153), three object "method" programs
(119..131), and three guard-band clip programs (910, 1183 and 1235 instructions). Variants that differ by a few
instructions share one translation with a switch, and each variant is still tested
against its own microcode.

### 4.2 Execution model (what the VU1 machine in the tests implements)

| Rule | Label |
|---|---|
| An instruction is 64 bits: lower word (integer, load/store, branch, EFU, XGKICK) first, upper word (float ops, and the I/E/M/D/T flag bits) second | HW; confirmed empirically (the end bit and a known XGKICK encoding anchor the order) |
| In one pair the lower op reads its registers before the upper op writes them | MODEL; every translation and capture agrees |
| A VF operand still in the pipeline stalls issue, so every VF read sees the program-order value | MODEL |
| Q is visible 7 cycles after a DIV issues; it is not interlocked | MODEL; the programs' own spacing matches (a filler instruction sits exactly where the 7th cycle needs it) |
| MAC/status and CLIP flags are visible 4 cycles after their producer; not interlocked | MODEL; see the caution below |
| P is written 12 cycles after ERCPR and 24 after ERLENG; WAITP and a following EFU op stall for it, MFP does not | MODEL |
| A DIV in the same pair as a Q read starts after that read | MODEL |
| The end bit lets one more instruction run (delay slot), like branches | HW |
| The random unit: RINIT loads a 23-bit state from a mantissa, RXOR XORs a mantissa in, RNEXT steps it (shift left, new bit = bit 22 XOR bit 4) and yields 1.state | MODEL shared by the test machine and the translation; supported by the emulator: fields with about 70 snow sprites match its software GS to 114,664 of 114,688 pixels. Re-derive it from public documentation in a new project (section 10, step 6) |
| XGKICK is a snapshot of data memory at the kick | MODEL with a stated premise (below) |

- **Make the timing auditable.** For every read of Q, P or a flag, the test logs which
  producer the read saw and asserts the same producer on every run. That turns
  "latency N" from a global assumption into a per-read table that a later measurement
  can confirm or break.
- **Caution on flag latency.** The clip-flag window that sets a vertex's "do not draw"
  bit (the judgements of vertices i-2..i) rests on the 4-cycle latency. With 5 cycles
  it would be i-3..i-1, and oracle and translation would still agree with each other.
  What supports 4: the program masks exactly three 6-bit judgements, the window then
  matches the triangle the vertex completes, and the program is scheduled exactly that
  far apart. No original capture decided it. Record such boundaries explicitly.
- **Kicks as snapshots.** On hardware PATH1 reads VU memory while the program runs on.
  The snapshot model holds only if no kicked quadword is rewritten before its transfer
  ends; an XGKICK waits for the previous transfer, which covers most cases. For the
  rest, trace the cycle gap between a kick and the next write to its packet
  (Extermination: the smallest gap in the synthetic sweep was 266 cycles for a
  2-quadword packet) and write the premise down.
- **Software-pipelined loops carry registers across batches.** A loop that stores
  vertex i-1 while computing vertex i stores, in its first iteration, whatever the
  previous run left in those registers. Usually those quadwords are overwritten or
  ignored by the GS (an unused lane of ST), but the translation must carry the
  registers to stay byte-equal, and the test must compare them.

### 4.3 Arithmetic

- VU1 lane arithmetic was **never measured**; the port assumes the rules measured for
  VU0 macro operations (operands with denormals as zero, results truncated toward
  zero, flush to zero, finite overflow to the largest finite value, multiply-add as a
  truncated product added to the accumulator, divide by zero giving the signed largest
  value, saturating float-to-fixed, MAX/MINI in raw sign-magnitude order). Details and
  evidence: [ee_float_model.md](ee_float_model.md). **unverified on hardware.**
- Partial evidence that the assumption is right: (1) an emulator save state that held
  VU1 memory after its own VU1 had run the object kernel: the translation reproduced
  all 480 of 480 output lanes per block (ordinary values only); (2) whole GS fields
  drawn from the translated programs match the emulator's software GS at about 25
  pinned points across the game (114,1xx to 114,688 of 114,688 pixels exact; the
  residue is mostly one-LSB texels, a few untraced patches). Both are the emulator's
  VU1, not hardware.
- Where host double arithmetic and the truncating model differ, it shows: over 16,713
  captured batches, a host-double interpreter differed in 50 saturated fixed-point
  words (all on non-drawing vertices) and in 6 texture-coordinate words where a tiny
  addend changes a sum by one ulp. One ulp in w becomes two ulps in Q. Do not
  "simplify" lane arithmetic to host floats without a differential test.
- **Host-FPU fast path, proven equal.** The live kernels run multiplies, adds,
  subtracts and divides of finite operands on the host FPU set to round-toward-zero
  and flush-to-zero, inside one non-inlined function bracketed by enter/leave of that
  environment; any operand with exponent 255 takes the integer model; double-precision
  helpers and kick consumers run outside the environment through trampolines. A
  differential test runs both paths over captures, synthetic cases and a fuzz of
  special operands and requires identical words, faults included. (Performance
  context: [../recomp/render_architecture.md](../recomp/render_architecture.md).)

### 4.4 Idioms seen in the programs (recognise them in the next game)

Extermination examples; expect the same shapes from any engine of the period:

- **Matrix selected per vertex by bits of the position's w.** The position's fourth
  lane is not a float: its low bits are a data-memory address of that vertex's matrix
  set, bit 15 is "no kick" (strip restart). Cost: this was first read as a small float
  ("a 4-bone weight selector"), which sent the model-format work the wrong way for two
  weeks.
- **The "no draw" bit rides in the fog lane.** The program adds 2048 to the fog value
  before a 4-fraction-bit float-to-fixed conversion; 2048 x 16 is bit 15 of that word,
  which is the ADC bit (bit 111) of a PACKED XYZF2. So a clipped or restart vertex is
  kicked with ADC set and the GS queues it without drawing.
- **Guard-band test, then a separate clip program.** The fast kernel scales clip
  coordinates by guard rows and uses CLIP to mark vertices; a unit whose bounding test
  fails is sent again through a large clip program that re-triangulates against the
  near plane (in clip space, interpolating position, ST and colour) and then against
  the four screen planes, with a triangle-count limit and collapse rules. Clipped
  triangles re-enter the GIF stream as triangle lists whose coordinates sit on the
  guard planes (x or y of 4 or 4088 in GS units).
- **Back-face cull by a status flag read cycles later**: the sign of a screen-space
  cross product times a per-strip winding sign, read through the 4-cycle flag latency.
- **Every block is emitted, visible or not.** Culled blocks stream as runs of parked
  vertices with ADC set, so vertex totals in a GS dump roughly match the file's.
- **Colour bias constants.** Colours are produced as floats near 2^23 (or + 65536) so
  that the low byte of the stored word is the colour; a clamp at 2^23 + 255 is the
  0..255 clamp.
- **Fog** is a row of (cap, ADC addend, A, B): F = clamp(A + B * w, 0, cap).
- **Particles** draw two pseudo-random lookups per particle from the VU random unit
  seeded by an uploaded parameter; to reproduce a picture the port must reproduce the
  seed and the call order, not only the program.
- **EFU use** (reciprocal, reciprocal length) appears in quad/line "streak" programs
  that extrude a screen-space segment.

### 4.5 Operands whose hardware result is not established: fail-stop, then a decision

CONV. Three classes had no measured result: an exponent-255 word (Inf/NaN pattern) on a
live lane, a float-to-fixed conversion outside int32 in a clip program, and **an EFU
operation on zero**.

- Default: **fail-stop.** The kernel returns a fault naming the micro address; the unit
  is not drawn; the run stops in strict mode. A word of that kind in a dead lane (one
  the program never uses) does not fault; the tests cover both.
- The **zero-operand "streak" class** is what happens when normal play reaches such a
  fault. Extermination example: a streak particle's head exactly on the camera plane
  gives the reciprocal a zero operand (the exact w was 2.2e-5; the truncating sum makes
  it 0). It occurred in ordinary play in several rooms. The emulator's interpreter was
  probed with a tiny program of our own and returned IEEE infinity patterns, but those
  are the emulator's values, the rest of the primitive's path was never measured, and
  no hardware measurement exists.
- The port's choice: drop that one primitive, lower the batch's NLOOP, draw the rest
  (a batch left empty kicks nothing); the test runs the original microcode with the
  operand's result forced and compares the kicked packets with that primitive removed.
  Programs that never met the case keep the fail-stop.
- This is **not original behaviour** and is recorded as an open user decision with the
  alternatives: keep the drop; use the emulator's values; measure a real console;
  another rule. Rule for the next project: when a fail-stop is reachable in play, make
  the smallest contained choice, label it as the port's, put it in the decisions
  registry, and never present emulator values as the original's.
- Before choosing, measure how close normal data comes: a small scanner over captured
  batches reports the smallest operand magnitude per program (the reference version is
  `tools/gs/scan_vu1_erleng_margin.py`), which tells whether the fail-stop is
  theoretical or a matter of time.

---

## 5. GIF

HW (public GS/GIF documentation); rows marked *measured* were probed in the emulator's
software GS with our conformance packets ([gs_conformance_method.md](gs_conformance_method.md)).

- **Tag**: NLOOP bits 0..14, EOP 15, PRE 46, PRIM 47..57, FLG 58..59 (0 PACKED,
  1 REGLIST, 2 IMAGE), NREG 60..63 (0 means 16), then 16 four-bit register
  descriptors in the upper 64 bits.
- **PACKED descriptors**: 0 PRIM, 1 RGBAQ, 2 ST, 3 UV, 4 XYZF2, 5 XYZ2, 6 TEX0_1,
  7 TEX0_2, 8 CLAMP_1, 9 CLAMP_2, 0xA FOG, 0xC XYZF3, 0xD XYZ3, 0xE A+D (address in
  the upper half), 0xF NOP.
- **REGLIST**: two 64-bit register values per quadword in descriptor order; an odd
  total leaves the last half unused.
- **PRE** writes PRIM from the tag before the data. Writing PRIM (by PRE or A+D)
  empties the vertex queue.
- **Q** (*measured*): the GS's internal Q is 1.0 at the start of every GIF tag, then
  the Q of the last PACKED ST in that tag; a PACKED RGBAQ copies the internal Q into
  the vertex. A+D writes of RGBAQ or ST do not change the internal Q. Consequence: in
  a register order RGBAQ, ST, XYZ the colour takes the *previous* vertex's Q (or 1.0
  for the tag's first). Cost: a walker that carried Q across tags had 1,024 values
  wrong in each of three probe tests; it happened not to change a drawn pixel on the
  captured pages, which is why captures alone did not show it.
- **ADC**: bit 111 of a PACKED XYZF2/XYZ2 queues the vertex without drawing
  (equivalent to XYZF3/XYZ3). TOOL: our first GS-dump parser read it from the wrong
  byte and miscounted kicks; check a parser against a packet with known ADC vertices.
- **A DIRECT can hold several GIF packets**: after an EOP, PATH2 reads the next tag
  until the DIRECT's count is used up.
- **Drawing kick**: lists complete every 1/2/3/2 vertices (point, line, triangle,
  sprite), strips from the last vertices, fans from the first and the last two; a
  line list of two vertices and a two-vertex line strip are the same segment
  (*measured*, see gs_exact.md).
- The walker **records, per primitive**, the PRIM value, the state registers set
  before it (with a mask saying which were set by the list) and its raw vertex words.
  The GS model replays them; a state the list never set is a fault, not a default.

---

## 6. PATH1, PATH2, PATH3

HW (public documentation; **not measured in this project**): the GIF serves three
inputs: PATH1 = XGKICK from VU1, PATH2 = VIF1 DIRECT/DIRECTHL, PATH3 = the GIF DMA
channel (or the FIFO); priority is PATH1 over PATH2 over PATH3; a packet is not
interrupted before its EOP (except PATH3 IMAGE data under DIRECTHL rules); VIF1 can
mask PATH3 (MSKPATH3) and the FLUSH codes wait for PATH1/PATH2 to end.

What the port does (CONV): **one sequential consumer.** The walker executes VIF codes
in list order; an MSCAL runs the translated program to completion on the spot and its
kicks are consumed immediately; a DIRECT's packets follow. This equals hardware order
when (a) every list reaches the GS through VIF1 (PATH1 and PATH2 only, already
serialised by VIF1 waiting on the VU), and (b) texture and CLUT uploads on another path
are complete before the frame list that samples them is kicked.

- Check (b) per game. Extermination example: uploads were issued and waited for
  synchronously by the loaders, so no interleaving with a frame list existed; the
  port models uploads as immediate writes to GS memory at the call.
- If the next game streams textures on PATH3 while VU1 draws, the sequential model
  needs an explicit order: capture the GS-side order (a GS dump lists packets in
  arrival order) and reproduce that order, do not assume priorities resolve it.
- **unverified / contradictory in the sources:** one early finding calls the engine's
  texture-page uploaders "PATH3 via the VIF1 channel", which cannot both be true
  (VIF1 is PATH2). Which channel they used was never pinned because the port models
  the upload's effect. Pin it early in a new project: it decides whether (b) holds.

---

## 7. Engine structures on top of the packets (Extermination example)

Expect an equivalent of each in any engine; find them before translating draw code.

- **Render context**: one block (reached through a pointer global) holding the packet
  cursors per channel, the current frame's list addresses, projection matrices, fog
  coefficients and presets, point-light slots, render flags. Port rule: there is **one
  canonical context**; every translated routine addresses it through views of
  original memory, so captured context bytes can be compared directly.
- **Channels**: separate packet arenas for world geometry, a 2D layer and background/
  weather lists; each has a base and a cursor in the context, and each frame's arena
  is double-buffered by the frame index.
- **Depth-bucket chain page**: a table of 0x1000 slot words plus head words. A builder
  appends a small block (a NEXT-tagged packet, a REF block or a CALL block) to the
  slot given by a depth key (key >> 12, floored and capped; one reserved slot for
  "last" passes). Each slot is a list from newest to oldest. At the frame close a
  splice walks the slots in order, links each list into one chain and clears the slot
  words. So draw order = slot order, and within a slot **newest first**: a state block
  appended *after* a packet is sent *before* it.
- **State presets as REF blocks**: a boot-built bank of small GIF packets (PRIM,
  TEX1, TEST, ALPHA, CLAMP, COLCLAMP per blend mode) that draw code REFs by mode
  number. Run the boot builder (or its translation) once and compare the bank with
  every capture.
- **Frame render heads**: per frame, in main-loop order: frame set-up (choose the
  buffer, start the chain), the render head (projection from the camera, per-slot
  constant fill, fog), producers, the frame close (splice the page), then the step
  that builds the frame's main list and kicks it. The main list REFs the draw
  environment and a clear (Z-only normally; colour+Z when a "black clear" flag was
  set for one frame), CALLs background lists, then NEXTs through world, page and 2D
  channels in an order that depends on the game mode (world frames vs menu frames).
- **Projection**: built per frame from a zoom value; screen centre 2048, 2048 in GS
  coordinates; a second projection with explicit screen/near parameters serves
  offscreen passes (shadows, reflections); guard-band constants and frustum planes
  come from the same step. The translation keeps the original's operation order and
  float forms (raw bits through the float model), so matrices are bit-equal.
- **Half-pixel offset per field** is written into the draw environment by the kick
  step (see [display_and_fields.md](display_and_fields.md)).

Port conventions that made these tractable (CONV):

- *Views*: translated routines read and write original addresses resolved through
  host-owned ranges; an unmapped address, a store to a read-only view or a misaligned
  access latches a fault before the first write.
- *Workers*: every callee outside the unit under translation is a slot named by its
  original address; a missing worker faults before anything runs.
- *Fail-stop everywhere*: a refused GIF register, VIF code, primitive state or operand
  stops the frame with the address; nothing is approximated silently.
- *The hardware half of the kick* (DMAC/VIF1 registers, cache flush) is the renderer
  boundary; only the list address crosses it.

---

## 8. Audit the draw lists: state checks cannot see a missing picture

Do this once the port draws through the GS model. Game state does not depend on a
picture-only list, so tick-exact state comparisons pass while a list is built every
frame and never drawn.

Method (CONV):

1. From the decompiled C, enumerate **every place the original links a list into a
   frame's DMA chain** (every caller of the tag-appending helpers and of the splice),
   with the condition under which each link is live (flags, areas).
2. For each link record: builder, linker, where it is live, the port's builder, and
   whether the port's renderer *walks* it. Check the live conditions against the
   original's own end states (context words in save states along the route).
3. Compare pictures at points chosen to exercise each link
   ([gs_conformance_method.md](gs_conformance_method.md): the original's GS memory
   from the software renderer against the port's field, pixel for pixel).
4. For the residue, dump the original's GS stream for that frame and list its
   primitives with their state (`tools/gs/gs_dump_prims.py`) to see *order*.

Extermination results, as a calibration of what this finds: 8 top-level links; 2 were
built and never drawn (a sea grid and the weather list in areas where it is linked
from the main list instead of the page); a snow variant drew the wrong rows because
the port tested the wrong flag word; a texture packet sent twice at an area load was
sent once; a shadow drawn *at its call time* inside the actor walk was drawn after all
units, so later units no longer overwrote its alpha (RGB exact, alpha wrong on 70 % of
the field). Cost: the weather link stayed hidden until this audit; a seven-week-old
note had recorded it as "unreached" from first-level evidence true of one area only.

Open in the source project: a dynamic census of the world channel (walk the port's
channel at each kick and match primitives against what the modules drew) was designed
but not built.

---

## 9. GS readback through VIF1 (local to host)

HW/SDK idiom, read from the game's synchronous readback driver (an SDK routine): build
a small GIF packet (BITBLTBUF, TRXPOS, TRXREG, TRXDIR = local to host), clear the GS
FINISH flag, send the packet on the VIF1 channel, wait for FINISH, switch VIF1 to
reverse FIFO, DMA the pixel data **from** the GS into memory on the same channel with
the direction bit clear, drain the tail quadwords from the VIF1 FIFO by polling its
count, restore, and write one terminating tag to the FIFO. Sizes come from a per-format
table (bytes per pixel 4, 3, 2, 1, 0.5).

Why it matters to a port: a game can read drawn pixels or depth back and act on them
(Extermination example: a light flare's brightness follows the drawn depth at a point).
That makes GS exactness a *gameplay* dependency, not only a visual one, and the model
must serve readbacks in every format the game requests (rules in
[gs_exact.md](gs_exact.md)). Symptom of missing it: a mislabelled "microcode upload
driver"; the tell is a DMA with the direction bit clear and loads (not stores) from
the VIF1 FIFO address.

---

## 10. Method for a new game

1. **Locate the microcode.** Scan the boot ELF and overlays for MPG codes with
   plausible counts and targets (`tools/gs/disasm_vu.py catalog`). Each hit is usually
   wrapped as a ready-made VIF packet (a few set-up codes, MPG, the body, sometimes a
   DMA tag before and a RET after). Group multi-MPG programs by contiguous target
   addresses. Expect false positives: an instruction word inside a body can look like
   an MPG code; a real packet's count matches the distance to the next code.
2. **Profile, do not classify yet** (`profile`): per program, counts of XGKICK,
   loads/stores, multiply-adds, conversions, branches. Every real program has at least
   one XGKICK; that is the decoder's sanity anchor. Use profiles only to order the
   work. Cost: classifications made from op-frequency profiles ("skinner", "world
   renderer") were all wrong.
3. **Validate the disassembler before believing a listing** (`disasm <address>
   <size>`). Anchors: the end bit sits in the upper word of the last-but-one
   instruction; a known NOP pattern; loads must name plausible registers (if every
   load targets the constant register, a field mapping is swapped); stores encode
   their source and base asymmetrically to loads; an immediate-load flag takes its
   value from the same pair's lower word. Cost: five systematic decode bugs voided
   every kernel reading for two weeks, including a "fixed-point vertex format" that
   was animation data.
4. **Find who CALLs/REFs each packet** in the EE code (data references to the packet
   address), and from there the builders, the context and the kick (section 7). Search
   for the DMAC channel-base table, not for register literals.
5. **Capture display lists**: EE RAM snapshots at a loop top (emulator paused; never
   read animated state in several requests while it runs) and, for order, GS dumps.
   Replay the lists with a DMA/VIF walker in a test tool; assert the exact VIF
   sequence of each program packet.
6. **Write the VU1 machine** for the opcodes the programs use (public instruction
   documentation; section 4.2's model), run each captured batch, and decode the kicked
   GIF packets. This already yields correct geometry for tools and exporters.
7. **Document each program in words**: inputs by data-memory address, per-vertex
   formulas with micro addresses, outputs, entry points, what it carries between
   batches. No listings in docs or comments.
8. **Translate to C**, one program at a time, smallest and most-used first; share
   translations between variants. Compare kick for kick (section 4.1) on captures and
   synthetic batches. Add the per-read timing table.
9. **Translate the EE builders** against an original-instruction oracle so the port
   builds the same lists at the same addresses; bind them to the one render context.
10. **Walk the port's own lists** with the DMA/VIF/GIF walker and feed the GS model.
    Fault on everything unseen.
11. **Audit the links** (section 8) and compare pictures.
12. Keep a table of **premises** (inherited cycle, flag latency, snapshot kicks, float
    model, undefined operands) with how often each is used and what capture would
    settle it.

Where each tool runs: all Python tools are native on arm64 macOS (and anywhere Python
3 runs); the emulator fork used for captures is an x86_64 build under Rosetta; see
`../../tools/gs/README.md` and `../emulator/`.

---

## 11. Verification ladder (weakest to strongest)

1. Packet shape: the program packet's VIF sequence is exactly the documented one in
   every capture.
2. Translation = original microcode on the VU1 machine, kick for kick, over captures
   and synthetic batches, from randomised registers.
3. Walker = an independent GIF decode in the test, field by field.
4. The port's own lists re-walked with the original microcode on sampled live frames
   (catches a wrong upload that step 2 cannot, because step 2 feeds both sides the
   same memory).
5. Emulator-executed evidence where it exists (VU1 memory in a save state).
6. Whole fields against the emulator's software GS at pinned points
   (RGB and alpha; alpha found the shadow-order bug that RGB did not).
7. Hardware: nothing in this ladder was measured on a console. Say so.

Mutation checks belong here too: break one rule in the translation (a clamp, a
latency, an NLOOP) and require a named test to fail.

---

## 12. Pitfalls, with what they cost

| Pitfall | Tell-tale | Cost |
|---|---|---|
| Trusting an unvalidated VU disassembler | "every load goes to the zero register"; conversions where none make sense | two weeks of void findings |
| Classifying programs by op profile | names like "skinner #1" in notes, no data-memory map | wrong asset-format work |
| Reading the selector word as a float | "weights" that take four fixed values in every block | two weeks |
| Honouring VIF codes in untransferred DMA tags | constant rows land at shifted addresses | hours; found by reading the builders |
| Carrying Q across GIF tags | probe tests off by whole rows; captured pages unaffected | found only by a designed probe |
| Calling a list "unreached" from one area's evidence | a builder runs every frame, nothing walks its output | hidden until a dedicated audit (the note was seven weeks old) |
| Drawing "all units, then all shadows" | RGB exact, alpha wrong | found by RGBA comparison and a GS dump |
| Reading animated state in two requests while the emulator runs | limbs from another animation frame | one session |
| Assuming host float arithmetic | 1..2 ulp in Q, saturated conversions wrap | caught by the differential oracle |
| Taking emulator values for undefined operands as original | a "fix" with no hardware evidence | kept out by the decision rule (4.5) |

---

## Sources

Port repo (`extermination-port`):
- `docs/CHAIN_PAGE.md`, `docs/PACKET_CHAIN.md`, `docs/RENDER_CONTEXT.md`,
  `docs/FRAME_RENDER_HEADS.md`, `docs/DRAW_LIST_AUDIT.md`, `docs/RENDER_VERIFY_REST.md`,
  `docs/VU1_OBJECT_KERNEL.md`, `docs/VU1_OBJECT_CLIP.md`, `docs/LEVEL2_RENDER.md`,
  `docs/AREA01_RENDER.md`, `docs/AREA19_PORT.md` ("Open items" 1),
  `docs/LAUNCHER_OPTIONS.md` ("Decisions for the user to review"),
  `docs/FIDELITY_FEATURES.md` ("What we deliberately do not emulate"),
  `docs/EE_FLOAT_MODEL.md`, `docs/GS_EXACT.md` (2.1, 3.0, 9)
- `src/game/em_chain_page.{h,c}`, `src/game/em_vu1_page_programs.h`,
  `src/game/em_vu1_object_kernel.h`, `src/game/em_vu1_object_clip.h`,
  `src/game/em_vu1_level_kernel.h`, `src/game/em_vu1_shadow_clip.h`,
  `src/game/em_vu1_face_morph.h`, `src/game/em_packet_chain_original.{h,c}`,
  `src/gs/em_gs_frame.{h,c}`
- `tools/vu1_vm.py` (copied as `tools/gs/vu1_vm.py` of this library on 2026-12-05), `tools/chain_page_model.py`, `tools/scan_vu1_erleng_margin.py`,
  `tools/test_vu1_object_kernel_reference.py`, `tools/test_vu1_object_clip_reference.py`,
  `tools/test_vu1_face_morph_reference.py`, `tools/test_chain_page_reference.py`

Decomp repo (`Extermination`):
- `docs/FINDINGS.md`: "VU1 microcode (boot ELF static)", "VU1 disassembler corrected",
  "Skinned-character pipeline FULLY DECODED", "VU1 microcode upload path —
  generic-DMA pump architecture", "func_00100EB8 — GS-VRAM-to-EE readback driver",
  "The per-model DRAW UNIT", "GS-dump streaming behavior", "Projection path"
- `tools/disasm_vu.py`

Project memory: `streak-decision-open.md`, `sony-manuals-allowed.md` (it replaced `no-leaked-docs.md`).
