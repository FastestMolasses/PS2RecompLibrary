# runtime/eefloat: bit-exact EE FPU / VU0 arithmetic for native code

Use this when native C has to compute what an original COP1 or VU0-macro instruction
computes, bit for bit, on any host (x86-64, arm64) and under any compiler flags.
Rules and evidence: [knowledge/ps2/ee_float_model.md](../../knowledge/ps2/ee_float_model.md).
Python twin, tests and measurement tools: [tools/eefloat](../../tools/eefloat/README.md).

**Scope of the claim.** The model reproduces PCSX2 with its default EE/VU round and
clamp settings on 33,800 recorded instruction results and 800 free-running block runs
of one game (Extermination). Real PS2 hardware was not measured. A new game re-records
(same tools) before relying on it, and adds the VU forms it uses.

## Files

| File | What it is | Status | Depends on | What to adapt |
|---|---|---|---|---|
| `em_ee_float.h` | Header-only, integer-only model: `em_ee_add/sub/mul/div`, `em_ee_madd/msub(acc, fs, ft)`, `em_ee_adda/suba/mula`, `em_ee_neg/mov/cvt_w_s/cvt_s_w`, `em_ee_c_eq/lt/le`; `em_vu_form_lookup`, `em_vu_form_lane_bits`, `em_vu_lane`, `em_vu_vec` (broadcast, Q, the outer-product swizzle, dest mask), `em_vu_div`, `em_vu_sqrt`, `em_vu_ftoi0/4`, `em_vu_itof0/4`, `em_vu_max/min/abs`. Every name has a `_bits` form on raw `uint32_t` patterns | generic rules; the VU0 form table and VDIV form list are reference data (only the forms Extermination executes) | C11, `<stdint.h>`, `<string.h>`, `<float.h>` | Add measured forms to the form table (`EM_VU_FORM_ROW` rows); unknown forms return `EM_EE_FLOAT_UNMEASURED` |
| `em_vu_host_lanes.h` | The same VU lane results for finite operands computed by the host FPU inside a bracketed environment (round toward zero, flush-to-zero, denormals-are-zero): one host instruction per lane operation, for hot VU kernels | generic (arm64 and x86-64 with GNU inline asm; integer fallback elsewhere) | `em_ee_float.h` | Nothing. Keep host lanes inside a noinline function bracketed by `em_vu_host_enter` / `em_vu_host_leave` |
| `em_sdk_vu0.h` | Four leaves of the SDK's VU0 vector library as one translation each (4x4 product, vector scale, quadword copy, xyz dot), built only from `em_vu_vec_bits` calls | reference (the addresses in the names are Extermination's boot ELF) | `em_ee_float.h` | Locate the same leaves in your ELF; re-address; confirm with `tools/oracle/examples/example_sdk_vu0_reference.py` |
| `sdk_reference/em_sdk_math_original.{h,c}` | The boot ELF's float math library (the EE toolchain's fdlibm-derived sinf / cosf / tanf / atanf / atan2f / sqrtf with their kernels and argument reduction), every float step an `em_ee_*_bits` call; tables are loaded from the user's ELF at run time, none are stored | reference (tied to the library build linked into Extermination) | `em_ee_float.h` | Only if your game links the same library build: compare the routines, re-address, re-run its oracle |
| `sdk_reference/em_sdk_soft_float.{h,c}` | The soft-float helpers that library's error paths call (float to double, double to float, the double compare, matherr, the errno cell): integer code only | reference (same) | `em_sdk_math_original.h`, `em_ee_float.h` | Same |

## Generic PS2 (emulator-measured) behaviour vs tied to one SDK build

- **Generic**: `em_ee_float.h`'s COP1 functions and VU lane arithmetic, the VDIV / VSQRT /
  FTOI / ITOF / MAX / MINI / ABS rules, and `em_vu_host_lanes.h`. They describe
  instructions, not a game.
- **Generic, but a measured subset**: the VU0 form table (which operands are clamped
  depends on op, dest mask and broadcast lane). A form absent from the table is refused,
  not guessed. The list is whatever Extermination's code contains (60 lane forms and
  three VDIV forms).
- **Tied to an SDK build**: `em_sdk_vu0.h` and `sdk_reference/`. They are translations of
  library routines as linked into one ELF, named by that ELF's addresses. The same
  toolchain libraries appear in many games of the period, so they are likely reusable,
  but that is **unverified** for any second game: prove it with an oracle run first.

## Using it

- Translate each original float instruction to one call, in the original order, with
  the original operand order (`em_ee_msub(acc, fs, ft)` is ACC minus the product).
  Never fold two instructions into one host expression.
- Treat every nonzero status (`EM_EE_FLOAT_UNMEASURED`, `EM_EE_FLOAT_NO_OPERAND`) as a
  fault: fail-stop at the original address, never a fallback to host floats.
- Compile game code with `-ffp-contract=off` (MSVC: `/fp:precise` without
  `/fp:contract`; clang-cl: `/clang:-ffp-contract=off`). The header itself does not
  need it (it performs no host float arithmetic), but everything around it does:
  arm64 compilers fuse `a * b + c` into one rounding by default.
- Use the `_bits` form wherever a value may be a signalling NaN and the ABI returns
  floats through x87.

## Checks run for this copy

- `tools/eefloat/test_vu_host_lanes.py`: PASS (187,909 boundary + 400,000 random lane
  operations equal the integer model; the environment check is not vacuous).
- `EEFLOAT_NO_RECORDINGS=1 tools/eefloat/test_ee_float_header.py`: the header equals
  the Python model on 1,678 form/refusal checks and 105,000 random cases; strict
  warning set clean; no rounding host FP instruction in the compiled shim (arm64).
  The recorded-vector proof needs a project's recordings and was not repeated here.
- `sdk_reference/*.c` and the headers pass `-std=c11 -Wall -Wextra -Werror -fsyntax-only`.
  `em_sdk_vu0.h` passed its oracle example against the source project's ELF
  (1,564 cases). The `sdk_reference` oracles (the source project's
  `test_sdk_math_original_reference.py`, `test_sdk_soft_float_reference.py`) were not
  copied or re-run.

## Not copied (and why)

- `em_item_sdk_math.c`, the interaction module's atan helpers: duplicates of the SDK
  math over a narrower domain (the source docs list them as debt).
- `em_pose_math.h`: thin game-named wrappers over `em_ee_*`.
- `em_math.h`: host matrix helpers plus one game's projection constants, not an EE model.
- `em_area*_math_*`, `em_aim_fire_soft_float.c`: game logic.
