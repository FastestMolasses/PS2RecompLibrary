# EE float model: COP1 and VU0-macro arithmetic, measured

Use this when native code or an oracle must reproduce what the EE FPU (COP1) or VU0 in
macro mode (COP2) computes, when a translation is one ULP off, or when a new game uses
a float instruction or VU form that has not been measured. It gives the rules, how each
was measured, how the native header implements them, and what the SDK's float library
adds on top.

Code: Python model and measurement tools in [tools/eefloat](../../tools/eefloat/README.md);
C header in [runtime/eefloat](../../runtime/eefloat/README.md).

## 0. What kind of claim this is

- **Tool behaviour (PCSX2), not a PS2 hardware measurement.** Every rule was fitted to
  results recorded by single-stepping real instruction instances inside PCSX2 2.6.3
  under its default EE/VU settings (table in section 6). The project had no console.
  "The original computes X" below means "PCSX2 running the original computes X".
- **Unverified**: that real hardware agrees in every case; that a later PCSX2 version
  agrees (the re-recording on the project's 2.9-based fork was listed and not run).
  A new project re-records with the same tools before relying on the model.
- **Evidence**: 33,800 recorded instruction results and 800 free-running block runs of
  one game, all reproduced with 0 mismatches by the Python model and the C header.
- **Scope**: the ops and VU forms that game's code contains. Anything else is refused
  by the model (fail-stop), never guessed.

## 1. The short version: how it differs from IEEE 754

| Topic | EE FPU (COP1) | VU0 macro (COP2) |
|---|---|---|
| NaN / Inf | Never produced: results saturate to +/-MAX (0x7F7FFFFF). NaN becomes **+MAX** | Not produced from finite inputs (overflow gives +/-MAX), but an unclamped Inf/NaN *operand* propagates |
| Denormal operands | Read as zero of the same sign (DAZ) | Same |
| Tiny results | Below the smallest normal: flushed to a signed zero (FTZ) | Same |
| Rounding | **Truncation** for add, sub, mul, the multiply-adds and int-to-float; **round to nearest-even for DIV.S** | Truncation everywhere, including divide and square root |
| Add / subtract | The smaller-exponent operand is **pre-trimmed** before the exact sum | No pre-trim: exact sum truncated |
| Divide by zero | +/-MAX by the XOR of the signs, even for 0/0 and NaN/0 | Same |
| Multiply-add | Product truncated but **not saturated**, then the add rule. Not fused | Per-form operand clamps (section 4) |
| MSUB | **ACC minus product** | VOPMSUB: ACC minus product |
| Compare | DAZ then sign-keeping saturation: -0 == +0 == denormal; NaN compares as +/-MAX | VMAX/VMINI: raw sign-magnitude order, -0 below +0, no DAZ |
| Float to int | Truncate; out of range, Inf, NaN give 0x7FFFFFFF or 0x80000000 by the sign bit | Same (VFTOI0/4) |

Consequences worth remembering: there is no x for which `x != x`; `0/0` is +MAX; a
denormal pair looks like a zero vector to any routine that compares against zero.

## 2. EE FPU (COP1) rules

Values are binary32 bit patterns. "Saturate": NaN gives +0x7F7FFFFF whatever its sign;
+/-Inf gives +/-0x7F7FFFFF.

| Op | Rule | Discriminating evidence |
|---|---|---|
| ADD.S / SUB.S | DAZ both operands. Pre-trim the operand with the smaller exponent field: at exponent distance d = 1..24 clear its low d-1 bits (one guard bit is kept below the larger operand's last bit); at d >= 25 it becomes a signed zero. Exact sum, truncate toward zero, flush, saturate. With an Inf/NaN operand: the saturated IEEE result (max + (-Inf) = -MAX) | 2,241 + 2,241 vectors; plain truncation of the exact sum is wrong on 603 + 640 of them and all follow the pre-trim |
| MUL.S | DAZ; exact product truncated; flush; saturate. 0 x Inf and NaN give +MAX | 2,329 vectors; nearest rounding wrong on 533 |
| DIV.S | DAZ; **round to nearest-even**; flush; saturate. Zero divisor: +/-MAX by the sign XOR, checked before NaN. Inf/Inf and NaN: +MAX. x/Inf: signed zero | 2,116 vectors; truncation wrong on 569 |
| MADD.S | ACC + fs x ft. Product truncated, **not saturated** (Inf/NaN reach the add); sum by the ADD.S rule, pre-trim included | 1,400 vectors; a saturated product wrong on 148; a fused (single rounding) form wrong on 656 |
| MSUB.S | **ACC - fs x ft** (accumulator is the minuend) | 1,400 vectors; "product - ACC" wrong on 1,281 |
| ADDA.S / SUBA.S / MULA.S | ACC receives the ADD / SUB / MUL result, saturated | 646 / 646 / 777 vectors, read back through a multiply-subtract of +0 x +0 |
| CVT.W.S | Truncate toward zero; \|x\| >= 2^31, Inf, NaN: 0x7FFFFFFF if the sign bit is clear, else 0x80000000; denormal: 0 | 371 |
| CVT.S.W | int to float, **truncated** | 260; nearest wrong on 19 |
| NEG.S | Exponent-255 inputs saturate keeping their sign, then the sign flips; denormals negated raw | 47 |
| MOV.S | Raw copy | 47 |
| C.EQ / C.LT / C.LE | DAZ, sign-keeping saturation, then compare | 849 each |

Not present in that game (so neither measured nor modelled): SQRT.S, RSQRT.S, ABS.S,
MAX.S, MIN.S, MADDA.S, MSUBA.S. FCR31 flag bits other than the compare bit were not
recorded.

## 3. VU0 macro lane rules

Lane arithmetic: DAZ, exact result truncated, FTZ, finite overflow to +/-MAX. **No
pre-trim** (with the EE pre-trim applied, 591 add/sub lanes would disagree). **No result
saturation**: an unclamped Inf/NaN operand propagates; a NaN is quieted (bit 22 set)
and the first operand's NaN wins; 0 x Inf and Inf - Inf give 0xFFC00000. Where an
operand *is* clamped, NaN becomes +MAX and +/-Inf becomes +/-MAX.

| Op | Rule | Vectors |
|---|---|---|
| VADD / VADDbc / VADDq | no clamps | 775 + 1,586 + 813 |
| VSUB / VSUBbc | fs and ft clamped when dest = xyzw (and in two fs == ft partial-mask forms); other partial masks: none | 1,095 + 818 |
| VMUL / VMULbc / VMULq | fs clamped; ft / bc / Q also clamped when dest = xyzw | 797 + 1,465 + 1,069 |
| VMULAbc | fs clamped only | 862 |
| VMADDAbc | fs clamped only; ACC's NaN wins over the product's | 862 |
| VMADDbc | broadcast w: fs, ft and ACC clamped; broadcast x, z: fs only, product's NaN wins | 990 |
| VOPMULA / VOPMSUB | no clamps; fs.yzx x ft.zxy; VOPMSUB is ACC - product | 430 + 430 |
| VDIV | Truncated. Zero divisor: +/-MAX by sign XOR. General form: NaN operand or Inf/Inf gives +MAX. Reciprocal forms (dividend = the constant-one lane): a NaN divisor comes back quieted. Inf/x: +/-MAX; x/Inf: signed zero | 2,318; nearest wrong on 344 |
| VSQRT | sqrt(\|x\|) truncated; exponent-255 inputs read as MAX | 807; nearest wrong on 370 |
| VMAXbc / VMINIbc | raw sign-magnitude order, -0 below +0; no DAZ, no clamp; the operand's raw bits come back | 488 + 616 |
| VABS | clear the sign bit, raw | 115 |
| VFTOI0 / VFTOI4 | truncate x * 2^n; saturate by sign; denormal gives 0 | 115 + 115 |
| VITOF0 / VITOF4 | int * 2^-n to float, truncated | 83 + 83 |

Absent from that game: the VMSUB family, non-broadcast VMAX / VMINI, the non-broadcast
accumulator forms, q forms other than VMULq and VADDq, the I-register forms, VRSQRT,
VFTOI12/15, VITOF12/15. VU status / MAC flags and Q-pipeline timing were not modelled.
**VU1 (micro mode) was never measured**; the port's VU1 kernels *assume* the VU0 lane
rules and are proven only through whole-batch reference tests.

## 4. VU0 clamping depends on the instruction form

- In the measured emulator, which operands are clamped depends on **(op, destination
  mask, broadcast lane)**, not just on the op. The model therefore has a table with one
  entry per form found in the game's code: (clamp fs, clamp ft/bc/Q, clamp ACC, NaN
  order). 60 lane forms and 3 VDIV forms were recorded, each on one real instance.
- A form outside the table raises / returns "unmeasured". Do not extrapolate from a
  neighbouring mask.
- Where the recorded instance reads the constant register or the same register twice,
  one flag cannot be separated; if every other instance of that form in the game has
  the same register pattern, the choice cannot change a result. Such flags are marked
  "free" in the table: re-measure them if your game has an instance with a different
  register pattern.
- This only matters when an Inf or NaN reaches a VU operand. For finite, normal data
  every form computes the same lane result. The table is what makes the model exact on
  garbage inputs (uninitialized lanes are common in real code).

## 5. The wrong formulas, with measured error rates

A differential over 20,000 random pairs with nearby exponents (the audit tool):

| Formula people write first | Wrong vs the EE rule |
|---|---|
| truncate(double a + b), i.e. exact sum then chop | 27 % (add and sub) |
| round-to-nearest host float add / sub / mul | 22 % / 21 % / 52 % |
| truncated divide | 50 % (DIV.S rounds to nearest) |
| multiply-subtract as product - ACC | 1,281 of 1,400 recorded vectors |

- A truncated host **double** is exact for VU mul, div and sqrt on finite values. For
  VU add/sub it is exact only when the signs agree or the exponent distance is at most
  29: a tiny opposite-sign addend further below makes the double sum round back to the
  larger operand before the truncation, one ULP too large.
- **Symptom**: a translation that matches a host-float oracle and is one ULP off a
  capture, or a sign that "fits" (a term fitted to an oracle that had the
  multiply-subtract backwards).
- **Cost**: every oracle and translation written before the model had to be re-checked;
  67 of 116 interpreter classes disagreed with it.

## 6. How it was measured

**Emulator settings** (the values in effect; the game database set no override):

| Setting | Value | Governs |
|---|---|---|
| EE FPU round mode | chop | EE add/sub/mul/multiply-adds, int-to-float |
| EE FPU divide round mode | nearest | DIV.S |
| EE denormals-are-zero | on | DAZ operands; tiny results flush |
| EE clamp mode | "normal" (results saturate; operands not clamped) | saturation |
| VU0 round mode | chop | every VU0 macro op including divide and square root |
| VU0 denormals-are-zero | on | VU DAZ / FTZ |
| VU0 clamp mode | "normal" | the per-form operand clamps |
| multiply / add-sub hacks | off | none |

**Method**:

1. **Find instances** (`measure/scan.py`): scan the ELF's code for each COP1 and VU0
   macro op; keep addresses inside known functions; prefer an instance whose operand
   registers are distinct and not the constant register. Only the address is used.
2. **Single-step** (`measure/harness.py`, `battery.py`): with the game paused at a
   frame boundary, write the operand registers through the debugger, set the pc to the
   instance, step one instruction, read the registers back. Every step is checked to
   land on pc + 4. Nothing is saved; the session ends; the save state's hash is
   verified unchanged.
3. **The FPU accumulator has no debugger register**: set it with an accumulator product
   by 1.0 and read it back through a multiply-subtract of +0 x +0.
4. **Operand design**: exponent distances 0..45 in both orders and all sign
   combinations; boundary exponents; product and quotient exponents straddling overflow
   and underflow; a list of specials (zeros, denormals, smallest normal, max, Inf,
   signalling and quiet NaN, all-ones) in all pairs; random patterns; near-midpoint
   quotients and near-square roots for the divide and root rules.
5. **VU forms** (`measure/vusig.py`): record *every* (op, dest, bc) form the code
   contains, one instance each, with a sentinel in the destination (or a register image
   read just before the step when the destination aliases a source) so unwritten lanes
   are checked too.
6. **Fit** (`fit/`): enumerate rule variants (operand clamp, result clamp, operand
   order, NaN order) and count mismatches per op and per form; keep the variant with
   zero.
7. **Block cross-check** (`measure/blockcheck.py`): single-stepping compiles
   one-instruction blocks, so run two routines free (breakpoint only at the exit) over
   random and special inputs and compare with the model applied instruction by
   instruction: 800 runs, all equal.

## 7. Native implementation

- **Header-only, integer-only** (`em_ee_float.h`): significands in 64-bit integers; no
  host float operation is performed, so the host rounding mode, FTZ/DAZ state and FMA
  contraction cannot change a result. A test disassembles the compiled shim and fails
  on any host FP instruction that rounds (compares are allowed).
- **Exactness shortcuts, each proven**: the smaller addend is aligned exactly up to
  distance 39 and becomes a sticky bit beyond; the quotient is 39 bits with the
  remainder as the sticky bit; the root is taken of m x 2^38. The optimized header was
  compared with its predecessor on 50 million operand sets, and each test run compares
  it with the big-integer Python model on 105,000 (quick) to 4.2 million (full) cases.
- **API**: `_bits` functions on raw `uint32_t` patterns are primary; float forms convert
  with `memcpy`. Unmeasured forms return a status and write nothing; callers treat any
  nonzero status as a fault.
- **Speed**: bit length by count-leading-zeros; the VU form table indexed directly by
  (op, dest, bc); the lane path forced inline so a constant form folds away at the call
  site, with rare operands (denormal, Inf, NaN) on an out-of-line slow path.
- **Host lanes for hot VU kernels** (`em_vu_host_lanes.h`): for *finite* operands the VU
  lane rule equals IEEE binary32 arithmetic with rounding toward zero, flush-to-zero
  and denormals-are-zero, so a bracketed region may use one host instruction per lane
  operation. Rules: enter/leave the environment around a **noinline** function so no
  float operation crosses the switch; handle a zero divisor yourself (IEEE answers
  infinity); operands with exponent 255 are not handled (fault or fall back to the
  integer model); nothing else runs inside. A test proves equality on boundary classes
  and random operands and checks the environment is really in effect.
- **Compiler flags** (*compiler behaviour, measured in the port*): build everything with
  `-ffp-contract=off` and never `-ffast-math`. Apple clang contracts within an
  expression by default and fused 915 operations in 29 files on arm64; GCC contracts
  across statements; a baseline x86-64 target cannot fuse at all, so without the pin
  each host builds different arithmetic. MSVC: `/fp:precise` without `/fp:contract`;
  clang-cl: `/clang:-ffp-contract=off`.
- **x87**: a float *return value* keeps every bit on SSE and NEON ABIs; on a 32-bit x87
  host use the `_bits` form where a signalling NaN may pass through a return.
- **Translating**: one model call per original instruction, in the original order.
  Helpers that "combine" (a multiply-add written as mul then add) are a different
  instruction: they differ when the product overflows.

## 8. The SDK float library (soft-float and math routines)

*Extermination example; the libraries are the EE toolchain's and likely recur in other
games of the period, which is **unverified**.*

- **The game's `sinf`/`cosf`/`tanf`/`atanf`/`atan2f`/`sqrtf` are its own library code**
  (an fdlibm-derived float library) executed with EE arithmetic. They do **not** equal
  a host libm, and a reimplementation with a simpler rounding rule is not enough either:
  sine and cosine written with plain truncated adds differed on 67,390 and 66,955 of
  119,490 arguments, an atan2 variant on 37,246 of 89,981 pairs. Translate the routines
  (every float step through the model) or expect drift.
- **Behaviour that differs from a host libm** (oracle-verified):
  - denormal arguments are zero: `atan2(denormal, denormal)` divides 0 by 0, gets +MAX,
    and returns pi/2 from the kernel; a tiny ratio gives exactly +/-0; `scalbnf` cannot
    rescale a denormal;
  - `sinf`/`cosf`/`tanf` of Inf or NaN return x - x, which saturates to +MAX;
  - the square-root kernel of a negative returns (x-x)/(x-x) = +MAX.
- **Error paths are real and reached.** The wrappers' domain-error tails convert to
  double and back through the **soft-float** helpers (the EE has no double FPU), call
  the library's error handler and store an error number. A route measurement showed the
  error number stored during ordinary play (interacting with a panel), so the helpers
  are required, not optional. Results there: `atan2f` of a zero or denormal pair
  returns +0; `sqrtf` of a negative normal returns a specific NaN pattern produced by
  the double-to-float conversion; `sqrtf` of a negative denormal returns +MAX with the
  error number untouched (the compare sees zero).
- **Soft-float facts**: integer code only (the one float instruction is a register
  move); an "unpacked number" record (class, sign, exponent, fraction); a denormal
  unpacks as zero; the unpackers write only the fields a class needs and the packers
  mask every stale bit (prove it by varying the stack fill).
- **A label was wrong here too**: a slot named "cosine" was the tangent routine (used
  as `delta / tan`); the unit oracle had hooked it with a host cosine on both sides, so
  the test passed. Execute SDK math as original code in oracles.
- **Two trig families**: the vector/matrix SDK has its own polynomial sine/cosine for
  rotation matrices, distinct from the math library's. Check which one a call site
  uses.
- **Tables stay on the disc**: the reduction and polynomial tables are read from the
  user's ELF (or a local export with a checked header) at run time.
- **Reduce duplicates**: narrower private copies of sine, cosine, atan and square root
  accumulated in several modules; the docs list them as debt against the one
  translation.
- Files: `runtime/eefloat/sdk_reference/` (reference status).

## 9. SDK VU0 leaves

- The SDK's hand-written VU0 routines (matrix product, matrix times vector, vector
  scale, dot product, quadword copy and their relatives) have dozens to hundreds of
  callers (one matrix-times-vector leaf had 227).
- **One translation each**, header-only, built only from model calls
  (`em_sdk_vu0.h`), preserving the original order of loads and stores (a matrix
  product loads all rows of one operand first and stores each result row before
  loading the next row of the other, which defines what aliasing does).
- Private per-module copies were the main source of one-ULP disagreements between
  modules; ten copies of the dot product and five of the product were removed.

## 10. Checklist for a new game

1. Record the emulator settings that govern floats and pin them for every capture.
2. `measure/scan.py`: list the COP1 and VU0 ops and forms your code contains. Compare
   with sections 2-4: anything not listed there is unmeasured.
3. Record the battery, the form signatures and two block runs; run the model's
   self-test. Expect 0 mismatches for covered ops; fit and add the rest.
4. Put the one model under every oracle from the first test; put the one header under
   every translation from the first translation.
5. Pin `-ffp-contract=off` in every build line, including the reference tests'.
6. Find the float library and the VU0 leaves in your ELF early; give each one
   translation and an oracle; execute them as original code in other oracles.
7. If a console is available, repeat the battery on hardware and record the
   differences. That measurement does not exist yet.

## Sources

- extermination-port: `docs/EE_FLOAT_MODEL.md` (all sections), `docs/SDK_MATH_ORIGINAL.md`
  (sections 1, 2, 6), `docs/SDK_SOFT_FLOAT.md` (sections 1, 2, 5), `docs/SDK_VU0.md`,
  `docs/ITEM_SDK_MATH.md`, `tools/ee_float_model.py`, `tools/ee_cop1.py`,
  `tools/test_ee_float_model.py`, `tools/test_ee_float_header.py`, `tools/test_vu_host_lanes.py`,
  `src/game/em_ee_float.h`, `src/game/em_vu_host_lanes.h`, `src/game/em_sdk_vu0.h`,
  `src/game/em_pose_math.h`, `Makefile` (the contraction comment).
- Extermination (decomp): `tools/ee_float/` (`harness.py`, `scan.py`, `battery.py`,
  `vusig.py`, `blockcheck.py`, `audit.py`, `fit/`), `docs/PCSX2_FORK.md` (re-recording
  checklist rows for the float vectors: not run on the fork).
