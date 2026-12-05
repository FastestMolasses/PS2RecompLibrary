#!/usr/bin/env python3
# Origin: <decomp>/tools/decomp/build.py @ edcd99d9
# Status: needs-config
# Adapt: game identity moved to ps2project.toml ([paths], [container], [tool.build]);
#        the build-tree layout (src/, build/obj, build/expected, build/.asmnorm) is fixed.
#        Function names and addresses left in comments are Extermination examples.
#        Untested on a second game.
"""Build driver for a PS2 matching decompilation (splat + objdiff, per-file compilers).

Commands:
  setup                 run splat over the boot ELF + write objdiff.json   [macOS]
  expected              assemble splat disassembly -> build/expected/*.o    [container]
  compile               compile src/*.c -> build/obj/*.o                    [container]
  build                 expected + compile                                 [container]
  objdiff               (re)write objdiff.json from src/                    [macOS]
  --single-file PATH    compile one object (objdiff custom-make hook)        [container]

The period-correct compiler (Metrowerks mwccmips, a 32-bit Windows PE) cannot
run under Rosetta on Apple Silicon, so the toolchain steps run inside the
project's toolchain container ([container] in ps2project.toml): a 32-bit wibo
executes mwccmips under qemu-i386 emulation, while the MIPS assembler is
arm64-native. Run setup with the project venv's Python (for splat):
    .venv/bin/python tools/decomp/build.py setup
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _project import P  # noqa: E402  (ps2project.toml access)

ROOT = P.root
CONFIG = ROOT / "config"
SRC = ROOT / "src"
BUILD = ROOT / "build"
OBJDIFF_JSON = ROOT / "objdiff.json"

# ---- PROJECT block: everything game-specific comes from ps2project.toml ----
# [paths] splat_yaml, original_elf, asm_code; [container] runtime, image;
# [tool.build] (all optional except where a file uses the feature):
#   default_cflags       flags of the default compiler ("-O4,p")
#   runner               what runs a Windows compiler ("qemu-i386 tools/bin/wibo32")
#   default_compiler_exe the default (unmarked file) compiler
#   [tool.build.compiler_exes]  "// COMPILER: <key>" -> exe path
#   eegcc_script, eegcc_tree, eegcc_alt_as_tree   the ee-gcc wrapper and installs
#   asm_literal_fixups   [[text, replacement], ...] invented-symbol repairs
#   literal_extern_addrs ["0x7000....", ...] scratchpad words the C names as externs
#   [tool.build.libcalls]       runtime helper name -> original address
_T = P.tool("build")
SPLAT_YAML = P.splat_yaml
# splat writes each auto-detected function's disassembly here.
ASM_DIR = P.asm_code_rel
# Default compiler flags; expect to tune per translation unit as matching
# proceeds (Extermination: mwccmips "-O4,p").
CFLAGS = str(_T.get("default_cflags", "-O4,p"))
RUNNER = str(_T.get("runner", "qemu-i386 tools/bin/wibo32"))
DEFAULT_COMPILER_EXE = str(_T.get("default_compiler_exe", "tools/mwccps2/mwccmips.exe"))
COMPILER_EXES = {str(k): str(v) for k, v in _T.get("compiler_exes", {}).items()}
EEGCC_SCRIPT = str(_T.get("eegcc_script", "tools/eegcc/ee-compile.sh"))
EEGCC_TREE = str(_T.get("eegcc_tree", "tools/eegcc"))
EEGCC_ALT_AS_TREE = str(_T.get("eegcc_alt_as_tree", ""))


def is_asm_stub(path: Path) -> bool:
    """True if src/<name>.c's bytes come from the splat .s, not from compiling it.

    Two kinds qualify, both marked by a first-line comment:
      • `// INCLUDE_ASM` — undecompiled placeholder (no readable C body).
      • `// NEARMISS`    — readable decompilation that is NOT byte-identical (a
        genuine compiler artifact: register coloring / scheduling / branch-likely
        / etc. that no source change can fix). The readable C body IS present as
        faithful ground truth for the port, but the linker fills the function from
        the splat .s (byte-identical), and it is NOT compiled or counted as an
        objdiff unit (so matched_code measures only true byte-match attempts).
        Each NEARMISS file documents its objdiff % and the precise divergence; the
        global registry is docs/NEARMISS.md.
    Both are skipped by compile/expected/objdiff; the linker assembles their .s.

    The marker test exists in four places that must agree: here,
    fill_unmatched.py (twice), audit_link_provenance.py source_kind() and
    tools/overlay/compile_overlay_src.py is_nearmiss(). All read the FIRST
    NON-EMPTY line. The rule for authors is stricter (the marker is line 1,
    nothing above it): a comment above the marker makes the file compile as C
    and breaks the link.

    This file is one of the inputs of every unit's cache key (_TOOL_CODE), so any
    edit to it, comments included, rebuilds every unit once.
    """
    try:
        with path.open() as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                return line.startswith("// INCLUDE_ASM") or line.startswith("// NEARMISS")
    except OSError:
        pass
    return False


def units() -> list[str]:
    """Function names with real C source in src/ AND a splat .s in build/asm/.

    Skips (a) orphan src files whose corresponding splat function has been
    renamed (no .s with that name exists), and (b) INCLUDE_ASM stubs (see
    is_asm_stub) — stubs are undecompiled placeholders the linker fulfils from
    the local .s, so they must not be compiled or treated as objdiff units.
    """
    asm_dir = ROOT / ASM_DIR
    available = {p.stem for p in asm_dir.glob("*.s")} if asm_dir.exists() else None
    out = []
    for p in SRC.glob("*.c"):
        if available is not None and p.stem not in available:
            continue
        if is_asm_stub(p):
            continue
        out.append(p.stem)
    return sorted(out)


# Parallel compile/assemble jobs (docs/PIPELINE_PERF.md): the units are
# independent, each writes only its own object (ee-compile.sh's temporary .s
# is per output), so they run JOBS at a time in one container.
# PS2_BUILD_JOBS=1 restores the one-at-a-time chunked run.
JOBS = int(os.environ.get("PS2_BUILD_JOBS", "0") or 0) or max(1, min(8, (os.cpu_count() or 4) - 2))


def container(script: str, cpus: int | None = None) -> None:
    """Run a shell script inside the toolchain container, repo bind-mounted.
    cpus: the container's CPU count (the CLI's default is 4)."""
    # An empty MWCIncludes silences mwcc's two-line "Environment variable
    # 'MWCIncludes' not found" warning, printed once per unit (4,300 of a
    # build's 6,700 log lines); the objects are the same (docs/PIPELINE_PERF.md).
    script = f"mkdir -p build/.mwcincludes; export MWCIncludes=build/.mwcincludes; {script}"
    subprocess.run(P.container_argv(script, cpus), check=True)


def assemble_cmd(name: str) -> str:
    """Assemble splat's disassembly of `name` into an objdiff target object.

    `-march=r5900` sets the EE flag in the resulting ELF header — objdiff uses
    that flag to pick its disassembler (5900 vs generic mips1), and without it
    coprocessor-2/VU instructions show as `ldc2`/`sdc2` instead of `lqc2`/`sqc2`,
    confusing the per-instruction comparison even when the bytes match.

    Normalization itself runs host-side in normalize_asm(); this only assembles
    the already-normalized file, which keeps the batched container command short.
    """
    return (f"mipsel-linux-gnu-as -march=r5900 config/asm_prelude.inc "
            f"build/macro.inc build/.asmnorm/{name}.s -o build/expected/{name}.o")


# splat emits the VU0 accumulator and divide registers bare (ACC / Q); binutils
# accepts only $ACC / $Q, so the VU0 units otherwise fail to assemble — and since
# `as` deletes its output on error, a full build silently destroys their
# build/expected/*.o and the match gate then skips with "expected stale".
# Every pattern is
# anchored to a `v<op>` mnemonic or a full `%hi(...)`/`%lo(...)` form so it cannot
# touch the many labels and constants that merely contain the same characters
# (.L0015ACC0, 0xC26ACCCD, func_001CACC0, D_0026ACC0).
_ASM_FIXUPS = [
    (re.compile(r'(v[a-z]+\.[a-z]+[ \t]+)ACC,'), r'\1$ACC,'),
    (re.compile(r'(v[a-z]+[ \t]+)Q,'), r'\1$Q,'),
    (re.compile(r',[ \t]*Q[ \t]*$', re.M), r', $Q'),
]

# Invented-symbol repairs, per game: [tool.build] asm_literal_fixups =
# [["%hi(D_FFFFF)", "0x10"], ["%lo(D_FFFFF)", "-1"], ...]. Each undoes a splat
# symbolization that invented a symbol for what the real code encodes as a plain
# immediate, which left a relocation in the target that no C source can
# reproduce. Extermination had three kinds: a delay loop's counter paired with
# the loop body's decrement (0xFFFFF: below the load address), the same in a
# pad library countdown (0xFFFF), and uncached-mirror offsets (D_2000xxxx used
# as small immediates). Write the FULL %hi(...)/%lo(...) form so a replacement
# cannot touch a label that merely contains the same characters.
_ASM_LITERAL_FIXUPS = [(str(a), str(b)) for a, b in _T.get("asm_literal_fixups", [])]



# splat prefixes every instruction with a `/* vram encoding */` comment, so the
# mnemonic is NOT at line start — anchoring on ^ silently matches nothing.
_HOIST_LUI = re.compile(r'^(.*?\blui\s+)\$(\w+),(\s*)\((0x[0-9A-Fa-f]+)\s*>>\s*16\)\s*$', re.M)
_HOIST_LO_ADD = re.compile(r'\b(?:addiu|addu|ori)\s+\$\w+,\s*\$(\w+),\s*%lo\((D_[0-9A-Fa-f]+)\)')
_HOIST_LO_MEM = re.compile(r'%lo\((D_[0-9A-Fa-f]+)\)\(\$(\w+)\)')


def _symbolize_hoisted_hi(src: str) -> str:
    """Re-symbolize a hoisted `lui $r, (0xNNNNNN >> 16)` back to `%hi(D_...)`.

    WHY (s86). splat pairs a `%hi`/`%lo` couple by proximity. When the compiler
    HOISTS the `%hi` far from its `%lo` — out of a loop, or above a branch — splat
    gives up and writes the raw immediate instead of the symbol. The expected
    object then holds a bare constant where our compiled object correctly holds an
    R_MIPS_HI16 relocation. Both assemble to the SAME word, so the linked binary is
    byte-identical either way, but objdiff compares relocations and scores the
    function a permanent near-miss it can never source-fix: func_0010FC38 sat at
    99.9919% on exactly one such instruction, while the two nearby `%hi`s of the
    same symbol WERE paired correctly.

    This is the playbook's §2a rule — build the expected object the way the
    original object was built. Rewriting the source to emit a bare literal would
    "fix" the one site and break the two that splat got right.

    The rewrite is deliberately conservative: only when a LATER instruction uses
    `%lo(D_xxxxxxxx)` through the SAME register and that symbol's `%hi` equals the
    hoisted immediate. Anything else (hardware register bases like 0x10000000,
    genuine constants) is left alone. Validated against func_0010FC38 before being
    generalized; it fires on 11 sites across 10 functions.
    """
    def hi_of(addr: int) -> int:
        return ((addr >> 16) + (1 if (addr & 0xFFFF) & 0x8000 else 0)) & 0xFFFF

    lines = src.splitlines(keepends=True)
    los: list[tuple[int, str, str]] = []   # (line, reg, symbol)
    for i, l in enumerate(lines):
        m = _HOIST_LO_ADD.search(l)
        if m:
            los.append((i, m.group(1), m.group(2)))
            continue
        m = _HOIST_LO_MEM.search(l)
        if m:
            los.append((i, m.group(2), m.group(1)))

    changed = False
    for i, l in enumerate(lines):
        m = _HOIST_LUI.match(l.rstrip("\n"))
        if not m:
            continue
        reg, imm = m.group(2), int(m.group(4), 16) >> 16
        for lj, lreg, sym in los:
            if lreg != reg or lj <= i:
                continue
            if hi_of(int(sym[2:], 16)) == imm:
                lines[i] = f"{m.group(1)}${reg},{m.group(3)}%hi({sym})\n"
                changed = True
                break
    return "".join(lines) if changed else src


# The two PS2 scratchpad globals that are in no symbol list, so splat renders
# them as address literals. See tools/match/spad_symbolize.py for the full
# argument; in brief, the original build referenced them as ordinary externs, so
# every access carries a %hi/%lo relocation, and handing mwcc a plain constant
# instead lets it CSE the `lui` and speculate it into delay slots the target
# leaves as `nop`.
# The list is per game: [tool.build] literal_extern_addrs = ["0x70003B6C", ...]
# (splat's spelling: "0x" + 8 upper-case hex digits). Add an address only after
# measuring every file that mentions it; one that regresses a matched file
# stays out and is opted in per file with // SPAD: instead.
_SPAD_SYMS = tuple(str(a) for a in _T.get("literal_extern_addrs", []))

# TESTED AND REJECTED (s86) — do not retry without new evidence. splat leaves
# `lui`+`sw` pairs as literals even for addresses it symbolizes in the adjacent
# `lui`+`addiu` pair, so func_001BF6B0 carries both spellings of D_700038A0 and
# shows a 4-row residual there. It looks like the same fix as above, and a wave
# agent predicted symbolizing those pairs would clear it. Generalizing this
# function to symbolize ANY 0x7000xxxx literal whose D_ symbol the C references
# was measured on that exact function: 99.9577 -> 99.7531. It makes things
# WORSE — symbolizing the store sites introduces more mismatches than the four
# it resolves. The residual is also harmless: both forms relocate to the same
# bytes, so the linked ELF is already byte-identical there.


_SPAD_DIRECTIVE = re.compile(r"^//\s*(SPAD|NOSPAD):(.*)$")
_SPAD_ADDR = re.compile(r"^0[xX](7000[0-9A-Fa-f]{4})$")


def _spad_directives(c: str) -> tuple[set[str], set[str]]:
    """Parse '// SPAD: 0x7000xxxx ...' / '// NOSPAD: 0x7000xxxx ...' lines.

    Read from the file's LEADING COMMENT BLOCK only, like // CFLAGS: and
    // COMPILER:, so an address quoted in prose further down cannot opt a file
    in. Addresses are normalized to splat's spelling ('0x' + upper-case hex).
    Anything that is not a 0x7000xxxx scratchpad address is a hard error: a
    typo here would otherwise silently measure the file without its opt-in.
    """
    add: set[str] = set()
    drop: set[str] = set()
    for line in c.splitlines():
        line = line.strip()
        if not line:
            continue
        if not line.startswith("//"):
            break
        m = _SPAD_DIRECTIVE.match(line)
        if not m:
            continue
        for tok in m.group(2).replace(",", " ").split():
            a = _SPAD_ADDR.match(tok)
            if not a:
                raise ValueError(f"bad // {m.group(1)}: address {tok!r} "
                                 "(expected 0x7000xxxx)")
            (add if m.group(1) == "SPAD" else drop).add("0x" + a.group(1).upper())
    return add, drop


def _symbolize_scratchpad(name: str, src: str) -> str:
    """Rewrite scratchpad literals to %hi/%lo, but ONLY where the C opted in.

    PER-FILE BY DESIGN. 35 already-matched functions still spell these
    addresses as literals and match precisely because BOTH sides do: the
    expected object and the compiled object each carry a bare constant and no
    relocation. Symbolizing every .s unconditionally would give the expected
    objects relocations their C cannot produce and break all 35 at once. So a
    function's target is symbolized only once its own source references the
    symbol, which makes the migration incremental and self-consistent.

    Naming the symbol is not always enough (s87). Some matched files name a
    scratchpad symbol for one access (an `&D_x` argument, one load) yet spell
    other accesses to the same address as literals, and they match only while
    the target keeps its literals: 0x700031D0 fixes func_0013D220/func_0018A1F0
    but breaks func_001787B0 (100 -> 99.88), and 0x700036xx breaks ~20 files.
    Such addresses stay OUT of the global _SPAD_SYMS and are opted in per file
    with a leading-comment directive:

        // SPAD: 0x700031D0 0x700031D8     symbolize these for this file too
        // NOSPAD: 0x70003B8A              never symbolize these for this file

    The C must still name D_<addr> IN CODE (comments are ignored) for either
    list to take effect; the directive only widens or narrows which named
    symbols are symbolized.
    """
    csrc = SRC / f"{name}.c"
    try:
        c = csrc.read_text(errors="ignore")
    except OSError:
        return src
    add, drop = _spad_directives(c)
    # Match the symbol in CODE only. A comment that merely names D_<addr> (a
    # semantics note quoting the address) used to opt the file in, which gave
    # func_001BF6B0's expected object relocations for 0x70003B8A that its C,
    # still spelling literals, cannot produce (99.993 -> 99.929, s87).
    code = re.sub(r"//[^\n]*|/\*.*?\*/", " ", c, flags=re.S)
    for lit in sorted((set(_SPAD_SYMS) | add) - drop):
        sym = "D_" + lit[2:]
        if not re.search(r'\b' + sym + r'\b', code):
            continue
        src = src.replace(f"({lit} >> 16)", f"%hi({sym})")
        src = src.replace(f"({lit} & 0xFFFF)", f"%lo({sym})")
    return src


# ee-gcc lowers native double arithmetic to its soft-float runtime and emits the
# calls BY NAME; the symbol map knows the same functions by address. Name ->
# original address (boot ELF). link.py defines the names absolutely from this
# table; normalize_asm() spells the expected object's calls the same way for a
# unit that relies on them.
# Per game: [tool.build.libcalls] dpadd = 0x........ etc. (ee-gcc 2.9 names:
# dpadd dpsub dpmul dpdiv dpcmp litodp dptoli; find each by its behaviour).
EEGCC_SOFTFLOAT = {str(k): int(v) for k, v in _T.get("libcalls", {}).items()}


def _symbolize_softfloat(name: str, src: str) -> str:
    """Spell soft-float runtime calls by libcall name in an ee-gcc unit's expected asm.

    Applies per helper, only when the unit's C is `// COMPILER: eegcc` and its
    code does NOT name func_<addr> itself (a unit that calls the helper
    explicitly keeps the address spelling on both sides).
    """
    if file_compiler(name) != "eegcc":
        return src
    try:
        c = (SRC / f"{name}.c").read_text(errors="ignore")
    except OSError:
        return src
    code = re.sub(r"//[^\n]*|/\*.*?\*/", " ", c, flags=re.S)
    if not re.search(r"\bdouble\b", code):
        return src
    for lib, addr in EEGCC_SOFTFLOAT.items():
        sym = f"func_{addr:08X}"
        if re.search(r"\b" + sym + r"\b", code):
            continue
        src = re.sub(r"(\bjal\s+)" + sym + r"\b", r"\g<1>" + lib, src)
    return src


def normalize_asm(name: str) -> None:
    """Write build/.asmnorm/<name>.s: splat's disassembly, fixed up and with the
    function's own jump table appended.

    A switch dispatcher's jump table is .rodata of the SAME translation unit as its
    function. Proven s85: across 159 adjacent function->table pairs, table addresses
    are monotonic in function addresses with ZERO inversions — exactly what you get
    when the linker gathers each object's .text and .rodata into separate output
    regions. Assembling a function WITHOUT its table left the jtbl symbol
    undefined-external in the expected object, so its dispatch relocation could never
    match the local table mwcc necessarily emits. That artifact — not any compiler
    limitation — is what was recorded for two sessions as the "jr-table
    external-dispatch wall". Appending the table gives both sides a local one.
    """
    src = (ROOT / ASM_DIR / f"{name}.s").read_text(errors="ignore")
    for pat, rep in _ASM_FIXUPS:
        src = pat.sub(rep, src)
    for old, new in _ASM_LITERAL_FIXUPS:
        src = src.replace(old, new)
    src = _symbolize_hoisted_hi(src)
    src = _symbolize_scratchpad(name, src)
    src = _symbolize_softfloat(name, src)
    jtbl = ROOT / "build" / "jtblrodata" / f"{name}.s"
    if jtbl.exists():
        src += "\n" + jtbl.read_text(errors="ignore")
    out = ROOT / "build" / ".asmnorm" / f"{name}.s"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(src)


def file_cflags(name: str) -> str:
    """Read per-file CFLAGS from a '// CFLAGS: ...' comment in src/<name>.c.

    If a C++ comment starting with '// CFLAGS:' appears anywhere in the file's
    LEADING COMMENT BLOCK, the remainder of that line replaces the default
    CFLAGS. Otherwise the global CFLAGS constant is used.

    Scan the whole leading comment block, exactly as file_compiler() does (s86).
    This used to `break` on the first comment line that was neither '// CFLAGS:'
    nor '// COMPILER:' — which is every NEARMISS file, since those open with a
    '// NEARMISS <func> ...' banner. 628 files silently fell back to the global
    '-O4,p' and lost their declared '-sdatathreshold 0'. It stayed invisible
    because NEARMISS files are not compiled by the canonical build and because
    integrate_nearmiss.py has its own (correct) directive parser, so the two
    disagreed only when a NEARMISS was re-measured through build.py.
    """
    src = SRC / f"{name}.c"
    try:
        with src.open() as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                if line.startswith("// CFLAGS:"):
                    return line[len("// CFLAGS:"):].strip()
                if line.startswith("//"):
                    continue  # keep scanning the leading comment block
                break
    except OSError:
        pass
    return "-O2" if file_compiler(name) == "eegcc" else CFLAGS


def file_compiler(name: str) -> str:
    """Per-file compiler from a '// COMPILER: ...' comment in the leading block.

    Returns 'eegcc' for Sony-SDK/crt0 functions built with the period EE GNU
    compiler (Extermination: ee-gcc 2.9-991111-01; "2.96" names only the alternative
    assembler of `// EEGCC_AS: 2.96`), or 'mwcc' (default) for the CodeWarrior game code.
    """
    src = SRC / f"{name}.c"
    try:
        with src.open() as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                if line.startswith("// COMPILER:"):
                    return line[len("// COMPILER:"):].strip()
                if line.startswith("//"):
                    continue
                break
    except OSError:
        pass
    return "mwcc"


def compile_cmd(name: str) -> str:
    """Compile src/<name>.c into an objdiff base object.

    CodeWarrior game code uses mwccmips (via wibo); Sony-SDK functions marked
    '// COMPILER: eegcc' use ee-gcc via tools/eegcc/ee-compile.sh (Extermination:
    2.9-991111-01; EE_AS=2.96 swaps in the 2.96 assembler only, the compiler stays 2.9).
    """
    flags = file_cflags(name)
    comp = file_compiler(name)
    if comp == "eegcc":
        env = "EE_AS=2.96 " if file_eegcc_as(name) == "2.96" else ""
        return f"{env}{EEGCC_SCRIPT} src/{name}.c build/obj/{name}.o {flags}"
    # Per-file CodeWarrior build selection. byte-identity is what matters, not the
    # .comment string (which isn't in the loadable region) — so a later build that
    # reproduces a function's exact bytes is a valid match (same principle as the
    # eegcc SDK funcs). All user-supplied at tools/mwccps2*/ (gitignored). 991202 is
    # the default; 2.3.3 cracks the idiom-13 delay-slot family; 2.4 gave the same
    # bytes as 2.3.3 on the classes it was tried on. 3.0 / 3.0.1 (the next codegen
    # core) were swept over the regalloc-order / branch-lowering near-misses, scored
    # far below 2.3.3 (a different register save and copy code generation) and were
    # removed: an older comment here claimed they crack ties 2.3.x misses; no file
    # ever used them. Extermination's table: mwcc233/mwcc24 ->
    # tools/mwccps2-<v>/mwccps2.exe (its mwcc30/mwcc301 entries are leftovers).
    exe = COMPILER_EXES.get(comp, DEFAULT_COMPILER_EXE)
    cmd = (f"{RUNNER} {exe} "
           f"-c {flags} -o build/obj/{name}.o src/{name}.c")
    # `// TU_STATIC: callee ...`: the file includes static copies of same-TU
    # callees (the original compiler's register knowledge across those calls);
    # tu_static.py removes the copies after checking each equals the original
    # callee, or deletes the object (see tools/decomp/tu_static.py).
    statics = file_tu_statics(name)
    if statics:
        cmd = (f"rm -f build/obj/{name}.o; {cmd} && python3 tools/decomp/tu_static.py "
               f"build/obj/{name}.o {name} {' '.join(statics)}")
    return cmd


def file_eegcc_as(name: str) -> str:
    """`// EEGCC_AS: 2.96` in the leading comment block selects the 2.96 gas
    for an ee-gcc file (see tools/eegcc/ee-compile.sh); default is the 2.9 gas."""
    try:
        text = (SRC / f"{name}.c").read_text(errors="replace")
    except OSError:
        return ""
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if not line.startswith("//"):
            break
        m = re.match(r"^//\s*EEGCC_AS:\s*(\S+)", line)
        if m:
            if m.group(1) != "2.96":
                raise ValueError(f"src/{name}.c: unknown // EEGCC_AS: {m.group(1)}")
            return m.group(1)
    return ""


def file_tu_statics(name: str) -> list[str]:
    """Callee names from the file's `// TU_STATIC:` lines (tools/decomp/tu_static.py)."""
    try:
        text = (SRC / f"{name}.c").read_text(errors="replace")
    except OSError:
        return []
    out = []
    for m in re.finditer(r"^//\s*TU_STATIC:(.*)$", text, re.M):
        out += [t for t in m.group(1).split() if re.fullmatch(r"[A-Za-z_]\w*", t)]
    return out


def run_splat() -> None:
    if not P.original_elf.exists():
        sys.exit(f"error: {P.original_elf} (boot ELF) is missing — extract it "
                 "from your own disc first ([paths] original_elf).")
    # Run splat as a module of this interpreter: the venv's `splat` launcher
    # keeps the shebang of wherever the venv was created, which can point at
    # another checkout (one in an iCloud folder hung on a file read).
    cmd = [sys.executable, "-m", "splat", "split", str(SPLAT_YAML)]
    print("[splat]", " ".join(cmd))
    subprocess.run(cmd, cwd=ROOT, check=True, stdin=subprocess.DEVNULL)


def objdiff_config(*, absolute_paths: bool = False) -> dict:
    """Build a fresh configuration from sources, never a cached unit list.

    Report tools use absolute paths in a build-directory project so validation
    stays read-only with respect to the checked-in interactive configuration.
    """
    def path(relative: str) -> str:
        return str(ROOT / relative) if absolute_paths else relative

    unit_cfgs = [{
        "name": n,
        "target_path": path(f"build/expected/{n}.o"),
        "base_path": path(f"build/obj/{n}.o"),
        "metadata": {"source_path": path(f"src/{n}.c")},
    } for n in units()]
    return {
        "$schema": "https://raw.githubusercontent.com/encounter/objdiff/main/config.schema.json",
        "min_version": "2.0.0",
        "custom_make": "python3",
        "custom_args": ["tools/decomp/build.py", "--single-file"],
        "build_target": False,
        "watch_patterns": ["*.c", "*.h", "*.s"],
        "units": unit_cfgs,
    }


def write_objdiff() -> None:
    """Regenerate objdiff.json from the translation units in src/."""
    cfg = objdiff_config()
    OBJDIFF_JSON.write_text(json.dumps(cfg, indent=2) + "\n")
    print(f"[objdiff] wrote {OBJDIFF_JSON.relative_to(ROOT)} ({len(cfg['units'])} unit(s))")


def cmd_setup(_a: argparse.Namespace) -> None:
    BUILD.mkdir(exist_ok=True)
    run_splat()
    # splat regenerates every .s from scratch, which would undo the VU /
    # endlabel-trailer fixups. Re-apply them so the target objects stay
    # assemblable.
    subprocess.run([sys.executable, str(ROOT / "tools/decomp/asm_fixup.py")],
                   cwd=ROOT, check=True)
    write_objdiff()


CHUNK = 200  # container exec arg-length limit ~1MB; ~200 cmds * ~250 chars fits


def _run_chunked(setup: str, cmds: list[str]) -> None:
    """Run `setup; cmd1; cmd2; ...` in container, batched by CHUNK.

    Uses `;` rather than `&&` so one failing compile (e.g. an asm-void file with
    syntax mwcc rejects) doesn't kill the whole batch — the link step's
    fill_unmatched.py falls back to the splat-assembled .s for missing .o files.
    """
    if JOBS > 1 and cmds:
        # One container, JOBS commands at a time; the list goes through a
        # file, so there is no argument-length limit and no CHUNK batching.
        BUILD.mkdir(exist_ok=True)
        listing = BUILD / f".build_cmds_{os.getpid()}.txt"
        listing.write_text("\n".join(cmds) + "\n")
        try:
            container(f"{setup}; tr '\\n' '\\0' < build/{listing.name} "
                      f"| xargs -0 -n 1 -P {JOBS} sh -c; true", cpus=JOBS)
        finally:
            listing.unlink()
        return
    for i in range(0, len(cmds), CHUNK):
        batch = cmds[i:i + CHUNK]
        container("; ".join([setup, *batch]) + "; true")


def cmd_expected(_a: argparse.Namespace) -> None:
    names = units()
    if not names:
        print("[expected] no src/*.c — nothing to assemble")
        return
    for n in names:
        normalize_asm(n)
    _run_chunked("mkdir -p build/expected build/.asmnorm",
                 [assemble_cmd(n) for n in names])
    print(f"[expected] assembled {len(names)} target object(s)")


def cmd_compile(_a: argparse.Namespace) -> None:
    names = units()
    if not names:
        print("[compile] no src/*.c — nothing to compile")
        return
    _run_chunked("mkdir -p build/obj", [compile_cmd(n) for n in names])
    print(f"[compile] compiled {len(names)} base object(s)")
    # Post-process: inject gp_rel/hi/lo relocations derived from splat .s into
    # mwcc-emitted objects (asm-void .word references can't attach relocs from
    # the compiler).  See tools/decomp/inject_relocs.py for the rationale.
    subprocess.run([sys.executable, str(ROOT / "tools/decomp/inject_relocs.py")],
                   cwd=ROOT, check=False)
    renormalize_expected(names)
    write_objdiff()


def renormalize_expected(names: list[str]) -> None:
    """Respell each expected object's address references the way its compiled
    object does, where both resolve to the same address (reloc_normalize.py),
    and reassemble the changed ones. Runs after compile because the spelling
    is read from the compiled relocations; a real instruction difference is
    never touched."""
    sys.path.insert(0, str(ROOT / "tools/decomp"))
    import reloc_normalize
    changed = []
    for n in names:
        obj = ROOT / "build" / "obj" / f"{n}.o"
        s_path = ROOT / "build" / ".asmnorm" / f"{n}.s"
        if not obj.exists() or not s_path.exists():
            continue
        new = reloc_normalize.normalize(obj, n, s_path.read_text(errors="ignore"))
        if new is not None:
            s_path.write_text(new)
            changed.append(n)
    if changed:
        _run_chunked("mkdir -p build/expected", [assemble_cmd(n) for n in changed])
    print(f"[renormalize] respelled address references in {len(changed)} target object(s)")
    # Same .text bytes and the same relocation set, emitted in another order by
    # the other assembler: give the target the compiled order (rel_order.py).
    import rel_order
    ordered = [n for n in names
               if (ROOT / "build" / "obj" / f"{n}.o").exists()
               and (ROOT / "build" / "expected" / f"{n}.o").exists()
               and rel_order.align(ROOT / "build" / "expected" / f"{n}.o",
                                   ROOT / "build" / "obj" / f"{n}.o")]
    print(f"[rel-order] reordered relocations in {len(ordered)} target object(s)")


# ---- incremental build (docs/PIPELINE_PERF.md P4) -------------------------------
#
# A unit's final objects (build/obj/<n>.o after inject_relocs, build/expected/<n>.o
# after renormalize + rel_order, and build/.asmnorm/<n>.s) are a pure function of
# the inputs hashed by unit_key(). `build` rebuilds only the units whose key
# differs from build/.unitcache.json, or whose recorded output hashes no longer
# match the files on disk (something else rewrote them, or they were deleted).
# `build --force` rebuilds every unit. `compile` and `expected` stay full runs.

CACHE_FILE = BUILD / ".unitcache.json"
CACHE_VERSION = 1
_TOOL_CODE = ["tools/decomp/build.py", "tools/decomp/inject_relocs.py",
              "tools/decomp/reloc_normalize.py", "tools/decomp/rel_order.py"]
_TU_CODE = ["tools/decomp/tu_static.py", "tools/decomp/rodata_pin.py"]


def _compiler_dir(comp: str) -> str:
    """The install directory of a // COMPILER: key (its exe's folder)."""
    return str(Path(COMPILER_EXES.get(comp, DEFAULT_COMPILER_EXE)).parent)


_hash_memo: dict[str, str] = {}


def _h_file(path: Path) -> str:
    """sha256 of a file ('-' if absent), memoized for the run."""
    k = str(path)
    if k not in _hash_memo:
        try:
            _hash_memo[k] = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            _hash_memo[k] = "-"
    return _hash_memo[k]


def _h_tree(rel: str) -> str:
    """One hash over every file under a directory (a compiler's install)."""
    k = "tree:" + rel
    if k not in _hash_memo:
        h = hashlib.sha256()
        for p in sorted((ROOT / rel).rglob("*")):
            if p.is_file():
                h.update(str(p.relative_to(ROOT)).encode())
                h.update(_h_file(p).encode())
        _hash_memo[k] = h.hexdigest()
    return _hash_memo[k]


def _image_id() -> str:
    """The toolchain image's digest (qemu, wibo, binutils live in it)."""
    if "image" not in _hash_memo:
        try:
            out = subprocess.run([P.container_runtime, "image", "inspect", P.container_image],
                                 capture_output=True, text=True, check=True).stdout
            info = json.loads(out)[0]
            # Apple `container` reports index.digest, docker reports Id.
            _hash_memo["image"] = (info.get("index", {}).get("digest") or info.get("Id")
                                   or hashlib.sha256(out.encode()).hexdigest())
        except Exception:
            _hash_memo["image"] = "unknown-" + os.urandom(8).hex()  # never cache-hit
    return _hash_memo["image"]


def _source_closure(name: str) -> list[Path]:
    """src/<name>.c plus every file it #includes, transitively (quoted includes
    resolve against the repo root, as the compilers' cwd, then the includer's dir)."""
    seen: list[Path] = []
    todo = [SRC / f"{name}.c"]
    while todo:
        p = todo.pop()
        if p in seen:
            continue
        seen.append(p)
        try:
            text = p.read_text(errors="replace")
        except OSError:
            continue
        for m in re.finditer(r'^\s*#\s*include\s*["<]([^">]+)[">]', text, re.M):
            for base in (ROOT, p.parent):
                q = base / m.group(1)
                if q.is_file():
                    todo.append(q)
                    break
    return seen


def expected_inputs(name: str) -> str:
    """Hash of everything build/.asmnorm/<n>.s and build/expected/<n>.o (before
    the compiled object's respelling) are made from."""
    h = hashlib.sha256()
    for p in (ROOT / ASM_DIR / f"{name}.s", ROOT / "build" / "jtblrodata" / f"{name}.s",
              ROOT / "build" / "macro.inc", CONFIG / "asm_prelude.inc"):
        h.update(_h_file(p).encode())
    return h.hexdigest()


def unit_key(name: str) -> str:
    comp = file_compiler(name)
    h = hashlib.sha256()
    def add(*xs: str) -> None:
        for x in xs:
            h.update(x.encode())
            h.update(b"\0")
    add(f"v{CACHE_VERSION}", _image_id(), comp, file_cflags(name), file_eegcc_as(name),
        *file_tu_statics(name))
    add(*(_h_file(ROOT / t) for t in _TOOL_CODE))
    for p in _source_closure(name):
        add(str(p.relative_to(ROOT)), _h_file(p))
    if comp == "eegcc":
        add(_h_file(ROOT / EEGCC_SCRIPT), _h_tree(EEGCC_TREE),
            _h_tree(EEGCC_ALT_AS_TREE) if EEGCC_ALT_AS_TREE and file_eegcc_as(name) == "2.96" else "")
    else:
        add(_h_tree(_compiler_dir(comp)),
            *(_h_file(ROOT / tok) for tok in RUNNER.split() if (ROOT / tok).is_file()))
    statics = file_tu_statics(name)
    if statics:
        add(*(_h_file(ROOT / t) for t in _TU_CODE), _h_file(P.original_elf))
        for c in statics:  # the callee's expected object is read at compile time
            add(c, expected_inputs(c), _h_file(SRC / f"{c}.c"))
    add(expected_inputs(name))
    return h.hexdigest()


def _outputs(name: str) -> dict[str, str]:
    return {k: _h_file(p) for k, p in (("obj", ROOT / "build" / "obj" / f"{name}.o"),
                                       ("expected", ROOT / "build" / "expected" / f"{name}.o"),
                                       ("asmnorm", ROOT / "build" / ".asmnorm" / f"{name}.s"))}


def _load_cache() -> dict:
    try:
        d = json.loads(CACHE_FILE.read_text())
        return d if d.get("version") == CACHE_VERSION else {}
    except (OSError, ValueError):
        return {}


def _unlink_own(path: Path) -> None:
    """Remove one generated object (literal path under build/)."""
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def cmd_build(a: argparse.Namespace) -> None:
    names = units()
    if not names:
        print("[build] no src/*.c — nothing to build")
        return
    cache = _load_cache().get("units", {})
    keys = {n: unit_key(n) for n in names}
    dirty = []
    for n in names:
        ent = cache.get(n)
        if (getattr(a, "force", False) or not ent or ent.get("key") != keys[n]
                or "-" in (outs := _outputs(n)).values() or ent.get("outs") != outs):
            dirty.append(n)
    if not dirty:
        print(f"[build] {len(names)} unit(s) up to date (cache {CACHE_FILE.name}); nothing rebuilt")
        write_objdiff()
        return
    # A TU_STATIC compile reads each callee's freshly assembled (not yet
    # respelled) expected object, exactly as a full build provides: rebuild the
    # callees' expected objects too, from scratch, so the result is the same.
    exp = set(dirty)
    for n in dirty:
        exp.update(c for c in file_tu_statics(n) if c in keys)
    exp_names = sorted(exp)
    print(f"[build] {len(dirty)} of {len(names)} unit(s) changed"
          + (f" (+{len(exp_names) - len(dirty)} TU_STATIC callee target(s))" if len(exp_names) > len(dirty) else ""))
    for n in exp_names:
        normalize_asm(n)
    _run_chunked("mkdir -p build/expected build/.asmnorm", [assemble_cmd(n) for n in exp_names])
    for n in dirty:
        _unlink_own(ROOT / "build" / "obj" / f"{n}.o")  # a failed compile must not leave a stale object
    _run_chunked("mkdir -p build/obj", [compile_cmd(n) for n in dirty])
    subprocess.run([sys.executable, str(ROOT / "tools/decomp/inject_relocs.py"), *dirty],
                   cwd=ROOT, check=False)
    renormalize_expected(exp_names)
    write_objdiff()
    _hash_memo.clear()  # outputs changed on disk
    new = dict(cache)
    for n in exp_names:
        outs = _outputs(n)
        if n in keys and "-" not in outs.values():
            new[n] = {"key": keys[n], "outs": outs}
        else:
            new.pop(n, None)
    new = {n: v for n, v in new.items() if n in keys}
    CACHE_FILE.write_text(json.dumps({"version": CACHE_VERSION, "units": new}, indent=0, sort_keys=True) + "\n")
    print(f"[build] cache updated ({len(new)} unit(s))")


def cmd_objdiff(_a: argparse.Namespace) -> None:
    write_objdiff()


def single_file(obj: str) -> None:
    """objdiff custom-make hook: compile the base object for one unit."""
    name = Path(obj).stem
    if not (SRC / f"{name}.c").exists():
        sys.exit(f"error: no src/{name}.c for {obj}")
    container(f"mkdir -p build/obj && {compile_cmd(name)}")
    if file_compiler(name) != "eegcc":  # ee-gcc emits standard ELF relocs; no raw-cast injection
        subprocess.run([sys.executable, str(ROOT / "tools/decomp/inject_relocs.py"), name],
                       cwd=ROOT, check=False)


def main(argv: list[str]) -> int:
    if argv and argv[0] == "--single-file":
        if len(argv) < 2:
            sys.exit("error: --single-file needs an object path")
        single_file(argv[1])
        return 0

    p = argparse.ArgumentParser(description="PS2 matching-decomp build driver")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup", help="run splat over the boot ELF + write objdiff.json")
    sub.add_parser("expected", help="assemble splat disassembly -> target objects")
    sub.add_parser("compile", help="compile src/*.c -> base objects")
    pb = sub.add_parser("build", help="incremental: rebuild only units whose inputs changed")
    pb.add_argument("--force", action="store_true", help="rebuild every unit (ignore the cache)")
    sub.add_parser("objdiff", help="(re)write objdiff.json from src/")

    args = p.parse_args(argv)
    {"setup": cmd_setup, "expected": cmd_expected, "compile": cmd_compile,
     "build": cmd_build, "objdiff": cmd_objdiff}[args.cmd](args)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
