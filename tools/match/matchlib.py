"""Shared project access for the tools/match scripts.

Origin: new for the library. Factored out of the path / compile / measure code that
        every script under <decomp>/tools/match/*.py @ 61be81f3 repeated with
        hard-coded Extermination paths.
Status: needs-config (reads ps2project.toml; untested on a second game)
Adapt:  fill the [paths], [container] and [tool.match] keys listed in README.md.

Importing this module changes the working directory to the project root, because
every match script addresses the tree with root-relative paths (the same strings are
handed to the toolchain container, where the project is mounted at /work).

One rule this module exists to enforce: there is ONE way to build a target object
and ONE way to score it. Scripts that hand-copied an assemble command measured
genuine matches as 99.9% (they skipped the build's normalization). Use
``expected_from_build()`` when the project's build module is importable, and
``assemble_cmd()`` on an already-normalized file otherwise.
"""
from __future__ import annotations

import json
import os
import re
import struct
import subprocess
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
for _cand in (_HERE.parent / "common", _HERE / "common", _HERE):
    if (_cand / "ps2project.py").is_file() and str(_cand) not in sys.path:
        sys.path.insert(0, str(_cand))
        break
import ps2project  # noqa: E402

ConfigError = ps2project.ConfigError
CFG = ps2project.load()
ROOT: Path = CFG.root
os.chdir(ROOT)

_M = CFG.tool("match")
_B = CFG.tool("build")      # tools/decomp/build.py keys; used as fallbacks below


def _path(key: str, default: str) -> str:
    """A root-relative path string from [paths] (absolute values are kept)."""
    return str(CFG.paths.get(key, default))


# ---- layout (root-relative strings; defaults are the convention of tools/decomp) ----
SRC = _path("src", "src")
BUILD = _path("build", "build")
OBJ = _path("obj", "build/obj")
EXPECTED = _path("expected", "build/expected")
DOCS = _path("docs", "docs")
ASM = _path("asm_code", "build/asm/matchings/main/code")   # splat's per-function .s
ASMNORM = _path("asmnorm", "build/.asmnorm")                # normalized target .s
JTBL_RODATA = _path("jtblrodata", "build/jtblrodata")       # per-function jump tables
SYMBOL_ADDRS = _path("symbol_addrs", "config/symbol_addrs.txt")
FUNCTIONS_CSV = _path("functions_csv", "docs/FUNCTIONS.csv")
OBJDIFF = _path("objdiff_cli", "tools/bin/objdiff-cli")

# ---- match-specific settings: the [tool.match] table ----
SCRATCH = str(_M.get("scratch", "build/match"))             # ignored scratch tree
REGISTRY = str(_M.get("nearmiss_registry", "docs/NEARMISS.md"))
PYTHON = str(_M.get("python", sys.executable))              # interpreter that has m2c's deps
M2C = str(_M.get("m2c", "tools/m2c/m2c.py"))                # your own m2c checkout
M2C_TARGET = str(_M.get("m2c_target", "mipsee-mwcc-c"))
M2C_PRELUDE = str(_M.get("m2c_prelude", "tools/match/m2c_support/prelude.h"))
PRELUDE_GUARD = str(_M.get("prelude_guard", "PS2_M2C_PRELUDE_H"))
PERMUTER = str(_M.get("permuter_dir", "tools/permuter"))    # your own permuter checkout
BUILD_MODULE_DIR = str(_M.get("build_module_dir", "tools/decomp"))
ASSEMBLER = str(_M.get("as", "mipsel-linux-gnu-as -march=r5900"))
# Files assembled ahead of every target .s (register aliases, splat's macro.inc).
ASM_PRELUDES = list(_M.get("asm_preludes", ["config/asm_prelude.inc", "build/macro.inc"]))
# How a 32-bit Windows compiler is started inside the container.
PE_RUNNER = str(_M.get("pe_runner", _B.get("runner", "qemu-i386 tools/bin/wibo32")))
DEFAULT_COMPILER = str(_M.get("default_compiler", "mwcc"))
DEFAULT_FLAGS = str(_M.get("default_flags", _B.get("default_cflags", "-O4,p")))
GCC_DEFAULT_FLAGS = str(_M.get("gcc_default_flags", "-O2"))
FUNC_PREFIX = str(_M.get("func_prefix", "func_"))           # splat's auto-name prefix

# [tool.match.compilers.<directive>]: exe = "..." (a PE run through PE_RUNNER) or
# wrapper = "..." (a script called as: wrapper <in.c> <out.o> <flags>), long = "...".
# When that table is absent the compilers come from [tool.build], so one config
# serves the build and the waves: default_compiler_exe (under DEFAULT_COMPILER),
# compiler_exes (one entry per directive), eegcc_script (directive "eegcc").
COMPILERS: dict[str, dict] = {k: dict(v) for k, v in _M.get("compilers", {}).items()}
if not COMPILERS:
    if _B.get("default_compiler_exe"):
        COMPILERS[DEFAULT_COMPILER] = {"exe": str(_B["default_compiler_exe"])}
    for _k, _v in _B.get("compiler_exes", {}).items():
        COMPILERS[str(_k)] = {"exe": str(_v)}
    if _B.get("eegcc_script"):
        COMPILERS["eegcc"] = {"wrapper": str(_B["eegcc_script"])}
# [tool.match.compiler_names]: directive -> the long name written into NEARMISS headers.
_NAMES = dict(_M.get("compiler_names", {}))

RUNTIME = str(CFG.get("container.runtime", "docker"))


def image(kind: str = "full") -> str:
    """The toolchain image. One image that holds everything is the normal setup;
    [tool.match] image_mwcc may name a leaner one for CodeWarrior-only batches."""
    full = CFG.get("container.image")
    if full is None:
        raise ConfigError("ps2project.toml: missing 'container.image' (needed by tools/match)")
    return str(_M.get("image_mwcc", full)) if kind == "mwcc" else str(full)


def code_range() -> tuple[int, int]:
    """[lo, hi) of addresses that are code: [tool.match] code_range = [lo, hi], else
    the boot ELF's load segment from [target]."""
    rng = _M.get("code_range")
    if rng:
        return int(rng[0]), int(rng[1])
    lo = CFG.require("target.load_vaddr")
    return int(lo), int(lo) + int(CFG.require("target.load_filesz"))


# ---------------------------------------------------------------------------
# per-file directives
# ---------------------------------------------------------------------------
def directives(text: str, comp: str | None = None, flags: str | None = None) -> tuple[str, str]:
    """(compiler, flags) from the leading comment block of a source file.

    Only the leading block of `//` lines counts, exactly as the build reads it, so an
    address or flag quoted in prose further down cannot change the measurement."""
    comp = comp or DEFAULT_COMPILER
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("// COMPILER:"):
            comp = s.split(":", 1)[1].strip()
        elif s.startswith("// CFLAGS:"):
            flags = s.split(":", 1)[1].strip()
        elif s and not s.startswith("//"):
            break
    if flags is None:
        flags = GCC_DEFAULT_FLAGS if is_gcc(comp) else DEFAULT_FLAGS
    return comp, flags


def tu_statics(text: str) -> list[str]:
    """Callee names from `// TU_STATIC:` lines (same-TU static callee includes)."""
    return [t for m in re.finditer(r"^//\s*TU_STATIC:(.*)$", text, re.M)
            for t in m.group(1).split() if re.fullmatch(r"[A-Za-z_]\w*", t)]


def is_gcc(comp: str) -> bool:
    return "wrapper" in COMPILERS.get(comp, {})


def compiler_long(comp: str) -> str:
    return str(COMPILERS.get(comp, {}).get("long") or _NAMES.get(comp, comp))


def pe_compilers() -> dict[str, str]:
    """directive -> exe path for the Windows-PE (CodeWarrior) builds that are configured."""
    return {k: str(v["exe"]) for k, v in COMPILERS.items() if "exe" in v}


# ---------------------------------------------------------------------------
# command strings (run inside the container, cwd = /work = project root)
# ---------------------------------------------------------------------------
def assemble_cmd(src_s: str, out_o: str) -> str:
    return f"{ASSEMBLER} {' '.join(ASM_PRELUDES)} {src_s} -o {out_o}"


def compile_cmd(comp: str, flags: str, src_c: str, out_o: str, text: str = "") -> str:
    """One compile. `text` (the source) is consulted for `// EEGCC_AS:` only."""
    entry = COMPILERS.get(comp) or COMPILERS.get(DEFAULT_COMPILER)
    if entry is None:
        raise ConfigError(f"ps2project.toml: no [tool.match.compilers.{comp}] entry")
    if "wrapper" in entry:
        env = ""
        m = re.search(r"^//\s*EEGCC_AS:\s*(\S+)", text, re.M)
        if m:
            env = f"EE_AS={m.group(1)} "
        return f"{env}{entry['wrapper']} {src_c} {out_o} {flags}"
    return f"{PE_RUNNER} {entry['exe']} -c {flags} -o {out_o} {src_c}"


def container(script: str, kind: str = "full", *, check: bool = False,
              timeout: int | None = None, cpus: int | None = None,
              capture: bool = True) -> subprocess.CompletedProcess:
    """Run `sh -c script` in the toolchain container with the project at /work.

    Batch: put every compile of a job into ONE call. Starting a container per compile
    is slow, and a storm of concurrent starts wedged the container service."""
    extra = ["--cpus", str(cpus)] if cpus and cpus > 1 else []
    return subprocess.run(
        [RUNTIME, "run", "--rm", *extra, "-v", f"{ROOT}:/work", "-w", "/work",
         image(kind), "sh", "-c", script],
        capture_output=capture, text=True, timeout=timeout, check=check)


# ---------------------------------------------------------------------------
# measurement (host side)
# ---------------------------------------------------------------------------
def objdiff_json(expected_o: str, our_o: str, func: str) -> dict | None:
    if not (os.path.exists(expected_o) and os.path.exists(our_o)):
        return None
    try:
        r = subprocess.run([OBJDIFF, "diff", "-1", expected_o, "-2", our_o, func,
                            "-o", "-", "--format", "json"], capture_output=True, text=True)
    except OSError:
        return None
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout)
    except ValueError:
        return None


def objdiff_pct(expected_o: str, our_o: str, func: str) -> float | None:
    """objdiff's match percent for `func`, or None when it could not be measured.
    A failed objdiff run is None, never a percentage."""
    d = objdiff_json(expected_o, our_o, func)
    if d is None:
        return None
    try:
        for s in d["left"]["symbols"]:
            if s.get("name") == func:
                return s.get("match_percent")
    except (KeyError, TypeError):
        return None
    return None


def text_size(path: str) -> int | None:
    """Size of the ELF32-LE `.text` section, read from the section header.

    objdiff scores the EXPECTED symbol's instructions and ignores extra trailing
    compiled ones, so an oversized compile can read 100% and then shift every later
    function in the link. Every "match" is gated on this size as well."""
    try:
        with open(path, "rb") as fp:
            b = fp.read()
        if b[:4] != b"\x7fELF":
            return None
        shoff = struct.unpack_from("<I", b, 0x20)[0]
        shent = struct.unpack_from("<H", b, 0x2E)[0]
        shnum = struct.unpack_from("<H", b, 0x30)[0]
        shstr = struct.unpack_from("<H", b, 0x32)[0]
        stab = struct.unpack_from("<I", b, shoff + shstr * shent + 0x10)[0]
        for i in range(shnum):
            base = shoff + i * shent
            no = struct.unpack_from("<I", b, base)[0]
            name = b[stab + no:b.index(b"\0", stab + no)].decode("latin1")
            if name == ".text":
                return struct.unpack_from("<I", b, base + 0x14)[0]
    except Exception:  # noqa: BLE001  (a malformed object is "unknown", not a crash)
        return None
    return None


def is_true_match(pct: float | None, ours: int | None, expected: int | None) -> bool:
    """100% AND a known, non-zero compiled .text no larger than the target's.
    (GNU as pads the target's .text to its section alignment, so <= is right.)"""
    return (pct == 100.0 and ours is not None and expected is not None
            and 0 < ours <= expected)


# ---------------------------------------------------------------------------
# source classification
# ---------------------------------------------------------------------------
def first_line(path: str) -> str:
    try:
        with open(path, errors="ignore") as f:
            for line in f:
                if line.strip():
                    return line.strip()
    except OSError:
        pass
    return ""


def status(path: str) -> str:
    """'nearmiss' | 'stub' | 'matched' | 'missing' for src/<func>.c, by its first line."""
    if not os.path.exists(path):
        return "missing"
    head = first_line(path)
    if head.startswith("// NEARMISS"):
        return "nearmiss"
    if head.startswith("// INCLUDE_ASM"):
        return "stub"
    return "matched"


def vram_of(func: str) -> str:
    """The function's address as 8 hex digits: from the symbol list, else from an
    auto-generated name. (Slicing the name broke every renamed function.)"""
    try:
        with open(SYMBOL_ADDRS) as fp:
            for line in fp:
                m = re.match(r"\s*%s\s*=\s*0x([0-9A-Fa-f]+)\s*;" % re.escape(func), line)
                if m:
                    return "%08X" % int(m.group(1), 16)
    except OSError:
        pass
    m = re.fullmatch(re.escape(FUNC_PREFIX) + r"([0-9A-Fa-f]{8})", func)
    return m.group(1).upper() if m else "????????"


def func_size(func: str) -> str:
    """Byte size from splat's `nonmatching <name>, 0xSIZE` first line, or '?'."""
    try:
        with open(f"{ASM}/{func}.s") as fp:
            m = re.search(r"0x([0-9A-Fa-f]+)", fp.readline())
        if m:
            return f"0x{int(m.group(1), 16):X} bytes"
    except OSError:
        pass
    return "?"


# ---------------------------------------------------------------------------
# the project's build module (tools/decomp/build.py in this library's layout)
# ---------------------------------------------------------------------------
def build_module():
    """Import the project's build driver as a module.

    The match tools reuse its normalize_asm() / compile_cmd() / renormalize_expected()
    so that a wave measures exactly what the build measures."""
    for d in (str(ROOT / BUILD_MODULE_DIR), str(_HERE.parent / "decomp")):
        if d not in sys.path:
            sys.path.insert(0, d)
    import build  # noqa: PLC0415
    return build


def load_wave(path: str) -> list[dict]:
    """Rows of a wave result file. Accepts a bare list, {"results": [...]}, the
    workflow envelope {"result": ...} (also when that value is a JSON string), and
    the older {"batches": [{"results": [...]}]} shape."""
    with open(path) as fp:
        d = json.load(fp)
    res = d.get("result", d) if isinstance(d, dict) else d
    if isinstance(res, str):
        res = json.loads(res)
    if isinstance(res, list):
        return [r for r in res if isinstance(r, dict)]
    rows: list[dict] = []
    for b in list(res.get("batches", [])) + list(res.get("results", [])):
        if isinstance(b, dict) and "results" in b:
            rows += b["results"]
        elif isinstance(b, dict) and "func" in b:
            rows.append(b)
    return rows
