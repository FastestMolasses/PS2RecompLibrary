# Decompile brief (asm-bodied function -> readable C): template

Origin: `<decomp>/build/agentkit/DECOMP_BRIEF.md` @ 61be81f3 working tree (our own
text, generalized). Status: template. Replace every `<<PLACEHOLDER>>`.

For functions that currently link from an opaque body (raw instruction words or an
`asm` function): byte-exact, but useless as documentation or as ground truth for a
port. Measured (Extermination): re-running such functions through a decode wave
converted about 64% of a first batch (16 of 25) to readable matched C, and it is
byte-safe by construction, because the bytes are already known to be reproducible.

---

Project root: `<<REPO>>`. Goal: readable C that is the function's real logic, ideally
byte-matched (objdiff 100%), otherwise an honest NEARMISS that is body-correct.

Read `BRIEF_one_function.md` (matching rules, trial.py, compilers, hard rules) and
`<<IDIOM_GUIDE>>`.

## Per function
1. Target: `<<ASMNORM_DIR>>/<FUNC>.s`. First draft: run m2c on it into your scratch
   folder, then rewrite it into clean readable C: real types (structs for records,
   pointers not ints), named locals, callee prototypes taken from their definitions in
   `src/`, constants as their float/int values, comments that describe what the
   function does (in prose; never instruction listings). Grep `src/` for siblings and
   callers that already describe the same records.
2. Header: `// COMPILER:` (`<<ROUTING_RULE>>`: which compiler owns which address range
   or library) and `// CFLAGS:` (copy from a byte-matched neighbour; the small-data
   threshold matters).
3. Match with trial.py (about 10 trials), applying the guide's levers.
4. Deliverable in `build/agent_<AGENT>/`:
   - 100%: `<FUNC>.c` in matched format (a "Byte-matched" note + what it does).
   - Not 100: `<FUNC>.near.c` with a NEARMISS banner exactly in the project's format
     (copy the first lines of any existing NEARMISS file): objdiff %, compiler, CFLAGS,
     "Remaining differences:" in prose. It must be BODY-CORRECT: same calls, same
     stores, same conditions as the original; only scheduling / register colouring may
     differ.
   - If the body cannot be written as C (hand-written assembly: interrupt masking,
     128-bit SIMD, mid-function entry labels, vector-unit microcode or data in the
     code section), say so and skip it.
5. Run the project's no-disassembly guard on the deliverables.

## Report
Per function: %, path, what it is (one line), any behaviour note the port should know.
Leave no background processes; do not edit `src/`, `docs/`, `tools/`.
