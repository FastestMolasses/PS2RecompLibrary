<!--
SKELETON: docs/NEARMISS.md.
Rules of use
- Rows are written by the integrator tool with the RE-MEASURED score of the plain
  committed C. Never an agent's reported number, never a permuter variant's score.
- "Reason" is a working diagnosis, not a verdict. Before calling a residual a compiler
  limitation, check callee prototypes, source spelling and the expected object's
  relocations; each of those has explained functions that were parked as walls.
- Promote a row by making the C byte-exact, deleting the marker, passing the LINKED gate
  and the provenance audit, then deleting the row.
Delete this comment in the project copy.
-->

# Near-miss decompilations (readable C, NOT byte-identical)

This registry lists readable C that is **not** verified as byte-identical compiled code
in the linked game. The C aims to preserve the original logic and remains subject to
review and correction.

## Why these exist

For functions whose compiled output still differs, an opaque stub gives byte identity but
no readable source. A `// NEARMISS` file commits the readable, logically faithful C
**and** keeps the boot ELF byte-identical:

- The file's first line is `// NEARMISS <func> (...)`; the build treats it like a stub:
  not compiled into the link, not counted as a matched unit.
- The linker fills the function's bytes from the locally split original.
- Each file's header documents its real objdiff %, the compiler and flags that reproduce
  it, and the precise divergence.

## Registry

| Function | Address | Bytes | % | Compiler | Reason (working diagnosis) |
|---|---|---|---|---|---|
| func_<ADDR> | 0x<ADDR> | <N> | <NN.NN> | <compiler> | <one line> |
