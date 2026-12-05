# Assembler prelude for building objdiff target objects and link filler objects from
# splat's per-function disassembly. Our own generic macro file: no game data.
# Pass it to the assembler BEFORE splat's generated macro.inc and the .s file:
#     mipsel-linux-gnu-as -march=r5900 config/asm_prelude.inc build/macro.inc <file.s>
#
# splat writes branch-delay-slot instructions literally (the instruction physically
# after the branch). GNU as defaults to reordering mode, which would re-fill delay
# slots and corrupt the encoding, so the assembler must run in literal mode.
# Target the EE (R5900): this enables the 64-bit MIPS-III instructions and the
# EE-specific extensions. Without it the assembler runs in mips1 mode and expands
# 64-bit stores into two 32-bit stores, breaking every match.
# `-march=r5900` on the command line additionally sets the ELF header flag objdiff
# uses to choose its EE disassembler.
.set arch=r5900
.set noat
.set noreorder
.set nomacro
