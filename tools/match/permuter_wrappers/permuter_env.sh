# permuter_env.sh: the project-specific values every wrapper in this folder reads.
#
# Origin: new for the library (the constants were inline in
#         <decomp>/tools/match/permuter/*.sh @ 61be81f3)
# Status: needs-config
# Adapt:  every value below. The wrappers run INSIDE the toolchain container with the
#         project mounted at /work, so all paths are relative to the project root.
#         Keep these in step with ps2project.toml ([paths], [tool.match]).

: "${PS2_PERMUTER:=tools/permuter}"                        # your decomp-permuter checkout
: "${PS2_ASM_DIR:=build/asm/matchings/main/code}"          # splat's per-function .s
: "${PS2_ASMNORM:=build/.asmnorm}"                         # the build's normalized target .s
: "${PS2_AS:=mipsel-linux-gnu-as -march=r5900}"
: "${PS2_ASM_PRELUDES:=config/asm_prelude.inc build/macro.inc}"
: "${PS2_PE_RUNNER:=qemu-i386 tools/bin/wibo32}"           # how a Windows-PE compiler starts
: "${PS2_CC_DEFAULT:=<<path/to/default/mwcc.exe>>}"        # the project-wide default build
: "${PS2_CC_TUNED:=<<path/to/the/point-release/most/near-misses/use.exe>>}"
: "${PS2_CC_FLAGS:=-O4,p}"                                 # without -sdatathreshold (an argument)
: "${PS2_EECC:=tools/eegcc/ee-compile.sh}"                 # ee-gcc wrapper: <in.c> <out.o> <flags>
: "${PS2_BUILD_MODULE_DIR:=tools/decomp}"                  # where build.py (normalize_asm) lives
: "${PS2_HOST_PYTHON:=.venv/bin/python3}"                  # host venv; unusable in the container
