# tools/eefloat: the measured EE / VU0 float model and how to measure it

Use this when a translation or an oracle has to reproduce EE FPU (COP1) or VU0 macro
(COP2) arithmetic bit for bit, or when a new game uses an op or a VU form nobody has
measured yet. Rules and evidence: [knowledge/ps2/ee_float_model.md](../../knowledge/ps2/ee_float_model.md).
The C form lives in [runtime/eefloat](../../runtime/eefloat/README.md).

**What the model is a model of:** PCSX2 with its default EE/VU round and clamp settings
(the emulator stood in for the console throughout the source project). Real PS2
hardware was not measured. Recordings (vectors) are machine-derived from the user's
own game and are never part of this library.

## Files

| File | Purpose | Status | Inputs | What to adapt |
|---|---|---|---|---|
| `ee_float_model.py` | The model: `ee_add/sub/mul/div/madd/msub/adda/suba/mula/neg/mov/cvt_w_s/cvt_s_w/c_eq/c_lt/c_le`, `vu_lane`, `vu_div`, `vu_sqrt`, `vu_ftoi/itof`, `vu_max/min/abs`, on raw binary32 bit patterns; self-test over recorded vectors | generic rules + reference data (`VU_FORMS`, `VU_DIV_FORMS`) | recorded vectors for the self-test only | Add measured forms to `VU_FORMS` |
| `ee_cop1.py` | One COP1 instruction word on the model: returns what it writes (`fd`, `acc`, `cond`); an unmeasured op raises | generic | none | Nothing |
| `eefloat_paths.py` | Lookup of the vectors folder, the runtime header folder and scratch output (env, then `ps2project.toml`, then defaults) | generic | optional config | Nothing |
| `test_ee_float_model.py` | Model vs every recorded vector (quick: all boundary vectors + a sample) and vs free-running block runs | needs-config | vectors, `blockcheck.json` | Add your own block check |
| `test_ee_float_header.py` | `em_ee_float.h` vs recordings and vs the Python model: hygiene compiles, no rounding host FP instruction in the compiled shim, form tables equal, refusals write nothing, seeded random differential | needs-config | header folder; vectors (or `EEFLOAT_NO_RECORDINGS=1`) | Point at your header copy |
| `sdk_math_host.py` | The SDK float math (sinf, cosf, tanf, atanf, atan2f, sqrtf) for oracle tests, answered by the translation in `runtime/eefloat/sdk_reference` over tables read from the user's ELF, instead of the host libm; `value()` for an oracle hook, `worker()` for a native workers struct, `fault` asserted 0. Lesson: a host-libm answer on both sides proves only the code around it, and differs from the original in the last place on real cases | reference (adapter names and table layout are that SDK library's; the technique is generic) | `[tool.oracle]` (native_root, include_dirs), pinned boot ELF | Rebuild `SDK_ADAPTERS` and the two ctypes structures from your SDK translation. **Not run here** (needs the ELF) |
| `test_vu_host_lanes.py` | `em_vu_host_lanes.h` (host FPU in round-toward-zero + FTZ + DAZ) equals the integer model on boundary classes and random finite operands; also proves the environment is really in effect | generic | a C compiler | Nothing |
| `measure/harness.py` | Drives single original instructions in the emulator: write operand registers, set pc, step, read back; checks every step lands on pc+4 | needs-config (untested on a second game) | `[paths] boot_elf`, `[target] load_vaddr`, `[tool.eefloat] code_file_offset, state, session` | Provide the session opener |
| `measure/scan.py` | Finds every FPU / VU0-macro op in the ELF's code and picks one usable instance per op | needs-config | `[paths] boot_elf, functions_csv`, `[target] load_vaddr, load_filesz` | Nothing else |
| `measure/battery.py` | Records the per-op vectors (`fpu_arith`, `fpu_acc`, `fpu_misc`, `vu`): operand generators for exponent distance, overflow / underflow edges, specials | reference (addresses) | emulator session | `FPU` / `VU` instance addresses, or `[tool.eefloat.instances]` |
| `measure/vusig.py` | Records every VU0 (op, dest mask, broadcast lane) form the ELF uses, one instance each | needs-config | emulator session | Nothing else |
| `measure/blockcheck.py` | Runs original routines free (compiled as whole blocks) and records in/out, to rule out single-step artefacts | reference (addresses) | emulator session | Routine addresses, registers, scratch RAM |
| `measure/audit.py` | Differential audit of the wrong formulas ports write first (truncated host double, round-to-nearest, product minus ACC) against the model | reference | `[tool.eefloat] port_src` | Your port's helpers in the shim |
| `fit/vufit.py`, `fit/sigfit.py` | Session scripts that enumerated clamp / NaN-order variants per VU op and per form and counted mismatches | reference (stale helper names fixed, not re-run) | vectors | Use as a starting point |

Run in this library (no game data): `test_vu_host_lanes.py` (587,909 operations, PASS)
and `EEFLOAT_NO_RECORDINGS=1 test_ee_float_header.py` (1,678 form/refusal checks,
105,000 random cases, header equals the Python model). Not run here: everything that
needs vectors or an emulator.

## How these fit together

1. `measure/scan.py pick` lists one instance address per op in your ELF.
2. With the emulator paused at any in-game state, `measure/battery.py` and
   `measure/vusig.py` write `<vectors>/*.jsonl`; `measure/blockcheck.py` writes
   `blockcheck.json` beside the vectors folder. Nothing is saved in the emulator.
3. `python3 ee_float_model.py` prints mismatches per op. For a new op or form, fit the
   rule (`fit/`), add it to the model, and re-run until 0 mismatches.
4. `test_ee_float_model.py` and `test_ee_float_header.py` are the standing tests;
   every oracle (`tools/oracle/ee_core.py`) and every native translation
   (`runtime/eefloat/em_ee_float.h`) then uses the one model.
5. `measure/audit.py` shows how often a port's ad-hoc float helpers disagree with the
   model, which is the argument for step 4.

## Config keys

```toml
[tool.eefloat]
vectors          = "build/startup-reference/ee_float/vectors"  # default: <paths.references>/ee_float/vectors
runtime_dir      = "src/game"            # where em_ee_float.h lives (default: this library's runtime/eefloat)
code_file_offset = 0x300                 # file offset of the code segment (vaddr load_vaddr)
state            = "04"                  # a paused in-game state the session opener understands
session          = "pcsx2_session:open_original"   # module:function(state, backend, log_dir) -> context manager
port_src         = "../my-port/src"      # measure/audit.py only

[tool.eefloat.instances.fpu]             # optional: replaces battery.py's Extermination addresses
"add.s" = 0x102a7c
[tool.eefloat.instances.vu]
"vadd" = 0x1028c0
```

Environment overrides: `EEFLOAT_VECTORS`, `EEFLOAT_RUNTIME`, `EEFLOAT_OUT`,
`EEFLOAT_NO_RECORDINGS=1` (header test only; the run then says it is not a proof).

The DebugServer wire commands used by `measure/harness.py` (`write_register`,
`set_pc`, `step`, `read_registers`, `write_memory`, `read_memory`, `resume`, `status`,
`set_breakpoint`) are those of the source project's emulator bridge; see
`knowledge/emulator/` for the emulator side.
