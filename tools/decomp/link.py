#!/usr/bin/env python3
# Origin: <decomp>/tools/decomp/link.py @ edcd99d9
# Status: needs-config
# Adapt: Metrowerks mwldmips + .lcf only (a GNU-ld game needs a new script generator;
#        tools/overlay/link_overlay.py shows the GNU ld form). ELF paths, linker argv,
#        stack/heap scalars and extra absolute symbols come from ps2project.toml
#        ([paths], [target], [tool.link]). Untested on a second game.
"""Link the boot ELF from filler + matched objects via mwldmips (CodeWarrior).

This script:
  1. (Optionally) runs fill_unmatched.py to ensure build/filler/ is current.
  2. Generates the linker command file ([paths] linker_script) with the exact per-function link order
     derived from vram addresses in the splat .s files.
  3. Generates build/link_objects.txt with the path to each .o file
     (mwldmips accepts @file to read a list of objects).
  4. Invokes mwldmips.exe via qemu-i386 + wibo32 inside the container.
  5. Compares the loadable region of the output ELF against the original
     (a short link, or a longer one whose extra bytes are not zero, fails).

Run this INSIDE the toolchain container (repo at /work), or via:
    <container runtime> run --rm -v "$PWD:/work" -w /work <image> \\
        python3 tools/decomp/link.py [--no-fill] [--dry-run]

Flags:
  --no-fill       skip fill_unmatched.py (use existing build/filler/)
  --dry-run       generate LCF + object list but don't invoke mwldmips
  --verify        compare linked ELF loadable bytes vs original (default on)
  --no-verify     skip byte comparison
"""
from __future__ import annotations

import argparse
import struct
import subprocess
import sys
from pathlib import Path

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _project import P  # noqa: E402  (ps2project.toml access)

ROOT = P.root
CONFIG = ROOT / "config"
BUILD = ROOT / "build"
OBJ_LIST = BUILD / "link_objects.txt"
ASM_DIR = P.asm_code
FILLER_DIR = BUILD / "filler"

# ---- PROJECT block (ps2project.toml) ----
# [paths]  rebuilt_elf, original_elf, linker_script
# [target] gp, load_vaddr/load_filesz (or read from the original ELF)
# [tool.link]
#   linker        argv prefix of the linker (default: mwldmips under qemu-i386 + wibo)
#   linker_flags  default ["-map", "-nostdlib", "-m", "_start", "-nodead"]
#   title         one line for the LCF banner
#   stack, stack_size, heap_size, align_segment   LCF scalars (strings)
#   memory_regions   [[name, attrs, origin], ...] extra MEMORY lines
#   [tool.link.extra_abs_symbols]   name -> address: symbols nothing defines
#       (Extermination: EE kernel vector entry points named func_0000000X)
_T = P.tool("link")
ELF_OUT = P.rebuilt_elf
ORIG_ELF = P.original_elf
LCF = P.linker_script
MWLD = [str(x) for x in _T.get("linker", ["qemu-i386", "tools/bin/wibo32",
                                           "tools/mwccps2/mwldmips.exe"])]
LINK_FLAGS = [str(x) for x in _T.get("linker_flags",
                                      ["-map", "-nostdlib", "-m", "_start", "-nodead"])]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _vram_from_asm(path: Path) -> int:
    for line in path.read_text(errors="replace").splitlines()[:20]:
        if "/*" in line:
            try:
                comment = line.split("/*")[1].split("*/")[0].strip()
                parts = comment.split()
                if len(parts) >= 2:
                    return int(parts[1], 16)
            except (ValueError, IndexError):
                pass
    stem = path.stem
    if stem.startswith("func_"):
        try:
            return int(stem[5:], 16)
        except ValueError:
            pass
    return 0


def sorted_functions() -> list[str]:
    """Return deduplicated function names in vram order.

    When two .s files share the same vram (e.g. the named syscall stub
    RFU000_FullReset and its alias func_0010B400), only one entry is kept.
    The non-func_ (named) form is preferred; the func_ alias is dropped.
    This matches the deduplication in fill_unmatched.all_asm_functions().
    """
    entries: list[tuple[int, str]] = []
    for f in ASM_DIR.glob("*.s"):
        vram = _vram_from_asm(f)
        entries.append((vram, f.stem))
    entries.sort()

    seen: dict[int, str] = {}
    for vram, name in entries:
        if vram not in seen:
            seen[vram] = name
        else:
            existing = seen[vram]
            if existing.startswith("func_") and not name.startswith("func_"):
                seen[vram] = name
    return [name for _, name in sorted(seen.items())]


# ---------------------------------------------------------------------------
# LCF generation
# ---------------------------------------------------------------------------

LCF_HEADER = """\
#\t===========================================================================
#\t{lcf_name} -- Metrowerks CodeWarrior linker command file
#\t{title}
#\tGENERATED by tools/decomp/link.py -- do not edit by hand.
#\t===========================================================================

MEMORY
{{
\t#\tMain segment: one PROGBITS LOAD from the boot ELF's load address.
\t#\tLENGTH = 0 lets mwldmips auto-size.
\tmain  (RWX) : ORIGIN = 0x{origin:08X}, LENGTH = 0
{extra_memory}
\theap  (RW)  : ORIGIN = AFTER(main), LENGTH = 0
}}

KEEP_SECTION
{{
\t.vutext,
\t.vudata,
\t.vubss
}}

SECTIONS
{{
\t#\t---- ELF scalars ----
\t_stack      = {stack};
\t_stack_size = {stack_size};
\t_heap_size  = {heap_size};
\t_align_segment = {align_segment};

\t#\t$gp as the original crt0 sets it ([target] gp)
\t_gp = 0x{gp:08X};

\t#\t---- Absolute address symbols (splat-auto undefined symbols) ----
\t#\tThese are BSS, IOP, and hardware addresses referenced in the code.
{abs_syms}
\t.main :
\t{{
\t\t#\t============================================================
\t\t#\tTEXT -- all {n_funcs} boot-ELF functions in vram order
\t\t#\tNo alignment directives: section starts at ORIGIN
\t\t#\twhich is already instruction-aligned.  Any ALIGN() or ALIGNALL()
\t\t#\there causes mwldmips to insert padding words before the first
\t\t#\tfunction, shifting all subsequent vram addresses.
\t\t#\t============================================================
"""

LCF_MIDDLE = """\
\t\t#\t============================================================
\t\t#\tDATA / RODATA / SDATA / LITERALS
\t\t#\t============================================================
\t\t__data_start = .;

\t\t. = ALIGN(0x80);
\t\tALIGNALL(8);
\t\t*  (.data)

\t\t. = ALIGN(0x80);
\t\tALIGNALL(8);
\t\t*  (.vudata)

\t\t. = ALIGN(0x80);
\t\tALIGNALL(8);
\t\t*  (.rodata)

\t\t. = ALIGN(0x80);
\t\tALIGNALL(8);
\t\t*  (.rdata)

\t\t. = ALIGN(0x80);
\t\tALIGNALL(8);
\t\t*  (.lit4)

\t\t. = ALIGN(0x80);
\t\tALIGNALL(8);
\t\t*  (.lit8)

\t\t. = ALIGN(0x10);
\t\tALIGNALL(4);
\t\t*  (.init)

\t\t. = ALIGN(0x10);
\t\tALIGNALL(4);
\t\t__static_init     = .;
\t\t*  (.ctor)
\t\t__static_init_end = .;

\t\t. = ALIGN(0x10);
\t\tALIGNALL(4);
\t\t*  (.vtables)

\t\t. = ALIGN(0x10);
\t\t__exception_table_start__ = .;
\t\tEXCEPTION
\t\t__exception_table_end__   = .;

\t\t__data_end  = .;
\t\t__data_size = __data_end - __data_start;

\t\t#\t============================================================
\t\t#\tLITERAL POOL / SDATA
\t\t#\t============================================================
\t\t. = ALIGN(0x80);
\t\tALIGNALL(8);
\t\tLITERAL

\t\t. = ALIGN(0x80);
\t\tALIGNALL(4);
\t\t*  (.sdata)

\t\t#\t============================================================
\t\t#\tBSS / SBSS
\t\t#\t============================================================
\t\t. = ALIGN(0x80);
\t\t_fbss = .;
\t\tALIGNALL(4);
\t\t*  (.sbss)
\t\tALIGNALL(4);
\t\t*  (.scommon)
\t\tALIGNALL(4);
\t\t*  (SCOMMON)

\t\t__bss_start = .;
\t\t. = ALIGN(0x80);
\t\tALIGNALL(8);
\t\t*  (.bss)
\t\tALIGNALL(8);
\t\t*  (.common)
\t\tALIGNALL(8);
\t\t*  (COMMON)
\t\t. = ALIGN(0x80);
\t\tALIGNALL(8);
\t\t*  (.vubss)
\t\tALIGNALL(8);
\t\t__bss_end  = .;
\t\t__bss_size = __bss_end - __bss_start;

\t\t. = ALIGN(_align_segment);

\t}} > main

\t.heap :
\t{{
\t\tend  = .;
\t\t_end = .;
\t}} > heap
}}

#\t===========================================================================
#\tend of the linker command file
#\t===========================================================================
"""


def _load_abs_syms() -> str:
    """Load absolute-address symbols from splat auto files for inclusion in the LCF.

    Reads build/undefined_syms_auto.txt and build/undefined_funcs_auto.txt, plus
    hard-codes a few EE exception-vector addresses that splat doesn't know about.

    Also auto-derives addresses for any symbol whose name encodes its address in
    the pattern D_XXXXXXXX or func_XXXXXXXX (hex suffix = vram address).  This
    handles data-table references that splat named with a D_ prefix and function
    references to addresses outside the boot ELF (EE kernel entry vectors, IOP RAM,
    overlay addresses).

    Returns a block of '\tNAME = 0xADDR;\n' lines for insertion into SECTIONS.
    """
    import re as _re

    syms: dict[str, str] = {}

    # Symbols nothing in the link defines and no auto file lists
    # ([tool.link.extra_abs_symbols]): low-memory kernel entry points the code
    # jumps to, named func_<addr> by splat.
    for name, addr in _T.get("extra_abs_symbols", {}).items():
        syms[str(name)] = "0x{:08X}".format(int(addr))

    # ee-gcc's soft-float runtime, called by libcall name from C that uses
    # native doubles (table and rationale: build.py EEGCC_SOFTFLOAT).
    if str(Path(__file__).resolve().parent) not in sys.path:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
    import build as _build
    for name, addr in _build.EEGCC_SOFTFLOAT.items():
        syms[name] = "0x{:08X}".format(addr)

    # Load splat's auto-generated undefined-symbol files.
    for auto_path in (
        BUILD / "undefined_syms_auto.txt",
        BUILD / "undefined_funcs_auto.txt",
    ):
        if not auto_path.exists():
            continue
        for line in auto_path.read_text().splitlines():
            m = _re.match(r"^(\S+)\s*=\s*(0x[0-9A-Fa-f]+);", line)
            if m:
                syms[m.group(1)] = m.group(2)

    # Auto-derive any D_XXXXXXXX or func_XXXXXXXX symbol whose address is encoded
    # in the name itself.  This covers symbols that appear as link-time references
    # but are absent from the auto files (often because they were "defined" by a
    # function that was renamed by splat, e.g. a data table named func_00230800).
    # We add ALL such deducible symbols rather than just the ones that errored,
    # because the set may change as more functions are matched.
    _name_re = _re.compile(r"^(?:D_|func_)([0-9A-Fa-f]{4,8})$")
    for auto_path in (
        BUILD / "undefined_syms_auto.txt",
        BUILD / "undefined_funcs_auto.txt",
    ):
        if not auto_path.exists():
            continue
        for line in auto_path.read_text().splitlines():
            m = _name_re.match(line.split()[0]) if line.split() else None
            if m:
                name = line.split()[0]
                addr = "0x{:08X}".format(int(m.group(1), 16))
                if name not in syms:
                    syms[name] = addr

    # Scan ALL .s files for D_XXXXXXXX and low-address func_XXXXXXXX references.
    # Any symbol whose name encodes its address can be provided as an absolute
    # definition — this covers thousands of BSS, IOP, hardware-register, and
    # data-table references that are absent from the auto files.
    _d_re = _re.compile(r"\bD_([0-9A-Fa-f]{7,8})\b")
    _f_re = _re.compile(r"\bfunc_([0-9A-Fa-f]{7,8})\b")
    # build/.asmnorm is scanned as well as the raw splat output because
    # normalize_asm() INTRODUCES symbols that splat never emitted — currently the
    # scratchpad globals D_70003B6C / D_70003B8D, which splat renders as address
    # literals (s86). Those names reach the compiled objects as undefined
    # externals, so without this the link fails on symbols that exist only in the
    # normalized asm.
    # Our own C can reference an address-encoding symbol that appears in NO .s
    # at all. splat symbolizes a scratchpad address only in `lui`+`addiu` pairs,
    # so a global it renders as a bare literal everywhere else (D_700038A4,
    # D_70003B7C, ...) never reaches the scans below, yet the compiled object
    # carries it as an undefined external and the link aborts. Same rule as for
    # the .s files: the name encodes the address, so it can be provided
    # absolutely. Anchored on `extern` so prose in comments cannot inject one.
    _ext_re = _re.compile(r"\bextern\b[^;\n]*?\bD_([0-9A-Fa-f]{7,8})\b")
    for c_file in (ROOT / "src").glob("*.c"):
        for m in _ext_re.finditer(c_file.read_text(errors="replace")):
            name = "D_" + m.group(1)
            if name not in syms:
                syms[name] = "0x{:08X}".format(int(m.group(1), 16))

    _asm_dirs = [ASM_DIR, BUILD / ".asmnorm"]
    _boot_lo, _boot_hi = P.load_vaddr, P.load_end
    for asm_file in [p for d in _asm_dirs if d.is_dir() for p in d.glob("*.s")]:
        content = asm_file.read_text(errors="replace")
        for m in _d_re.finditer(content):
            name = m.group(0)
            if name not in syms:
                syms[name] = "0x{:08X}".format(int(m.group(1), 16))
        for m in _f_re.finditer(content):
            name = m.group(0)
            addr = int(m.group(1), 16)
            # Only add func_ symbols that are OUTSIDE the boot ELF range —
            # those inside will be provided by the linked .o files.
            if addr < _boot_lo or addr > _boot_hi:
                if name not in syms:
                    syms[name] = "0x{:08X}".format(addr)

    if not syms:
        return ""
    lines = [f"\t{name} = {addr};\n" for name, addr in sorted(syms.items())]
    return "".join(lines)


def generate_lcf(funcs: list[str],
                 region_layouts: dict[str, list[tuple[str, str]]] | None = None,
                 pinned_abs: dict[str, int] | None = None) -> str:
    """Generate the full LCF content.

    region_layouts: data-region units split for local .rodata pinning (see
        plan_rodata_layout); each is emitted as its pieces' .text with the
        pinned objects' .rodata in between, at the original addresses.
    pinned_abs: region symbols that sat inside a pinned span, defined absolutely.
    """
    # LCF_HEADER uses {{/}} to escape braces for .format(); LCF_MIDDLE uses
    # single braces and is appended after a simple replace to avoid double-
    # brace confusion.
    abs_syms = _load_abs_syms()
    if pinned_abs:
        abs_syms += "\t#\tregion symbols inside pinned local .rodata spans (rodata_pin.py)\n"
        abs_syms += "".join(f"\t{n} = 0x{a:08X};\n" for n, a in sorted(pinned_abs.items()))
    extra_memory = "".join(
        f"\n\t{n} ({a}) : ORIGIN = 0x{int(o):08X}, LENGTH = 0\n"
        for n, a, o in _T.get("memory_regions", []))
    header = LCF_HEADER.format(
        n_funcs=len(funcs), abs_syms=abs_syms, lcf_name=LCF.name,
        title=str(_T.get("title", P.get("target.name", "PS2 boot ELF"))),
        origin=P.load_vaddr, gp=P.gp, extra_memory=extra_memory,
        stack=str(_T.get("stack", "0x01F00000")),
        stack_size=str(_T.get("stack_size", "0x00080000")),
        heap_size=str(_T.get("heap_size", "-1")),
        align_segment=str(_T.get("align_segment", "0x80")))
    # LCF_MIDDLE was written with {{ }} so it can share a .format() call;
    # normalize it here so the output has literal single-brace LCF syntax.
    middle = LCF_MIDDLE.replace("{{", "{").replace("}}", "}")
    region_layouts = region_layouts or {}
    obj_lines = []
    for name in funcs:
        layout = region_layouts.get(name)
        if layout is None:
            obj_lines.append(f"\t\t{name}.o (.text)\n")
            continue
        obj_lines.append(f"\t\t#\t{name}: split around pinned local .rodata\n")
        for kind, payload in layout:
            if kind == "piece":
                obj_lines.append(f"\t\t{Path(payload).name} (.text)\n")
            else:
                obj_lines.append(f"\t\t{payload}.o (.rodata)\n")
    return header + "".join(obj_lines) + "\n" + middle


def plan_rodata_layout(funcs: list[str]) -> tuple[dict[str, list[tuple[str, str]]],
                                                   dict[str, int], list[str]]:
    """Split data-region filler objects around the pinned local .rodata spans.

    Reads build/rodata_pins.json (written by fill_unmatched) and RE-PROVES every
    pin against the object that will actually be linked (build/filler/<f>.o):
    a stale or wrong plan aborts the link instead of silently shifting data.
    Returns (region layouts, absolute symbols, pinned function names).
    """
    import json
    import shutil
    import fill_unmatched as filler
    import rodata_pin

    if rodata_pin.PIECE_DIR.exists():
        shutil.rmtree(rodata_pin.PIECE_DIR)
    if not rodata_pin.PINS_JSON.exists():
        return {}, {}, []
    plan = json.loads(rodata_pin.PINS_JSON.read_text())
    pins = plan.get("pins", [])
    if not pins:
        return {}, {}, []
    slots = filler.compute_slot_sizes()
    regions = filler.data_region_units(funcs, slots)
    by_region: dict[str, list[dict]] = {}
    for pin in pins:
        name = pin["name"]
        linked = FILLER_DIR / f"{name}.o"
        again, reason = rodata_pin.plan_object(name, linked, pin["vram"], regions)
        if again is None or any(again[k] != pin[k] for k in ("region", "start", "end", "vram")):
            raise SystemExit(f"[link] pinned .rodata of {name} no longer proves out "
                             f"({reason}); rerun fill_unmatched.py")
        by_region.setdefault(pin["region"], []).append(pin)
    region_vram = {name: lo for lo, hi, name in regions}
    layouts: dict[str, list[tuple[str, str]]] = {}
    absolute: dict[str, int] = {}
    for region, carves in by_region.items():
        layout, syms = rodata_pin.split_region(FILLER_DIR / f"{region}.o", region,
                                               region_vram[region], carves,
                                               rodata_pin.PIECE_DIR)
        layouts[region] = layout
        absolute.update(syms)
    return layouts, absolute, sorted(p["name"] for p in pins)


# ---------------------------------------------------------------------------
# ELF comparison
# ---------------------------------------------------------------------------

def find_load_segment(elf_path: Path) -> tuple[int, int, int]:
    """Return (file_offset, vaddr, filesz) of the first PT_LOAD segment."""
    data = elf_path.read_bytes()
    # ELF32 little-endian header
    e_phoff = struct.unpack_from("<I", data, 0x1c)[0]
    e_phentsize = struct.unpack_from("<H", data, 0x2a)[0]
    e_phnum = struct.unpack_from("<H", data, 0x2c)[0]
    PT_LOAD = 1
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        p_type = struct.unpack_from("<I", data, off)[0]
        if p_type == PT_LOAD:
            p_offset = struct.unpack_from("<I", data, off + 4)[0]
            p_vaddr = struct.unpack_from("<I", data, off + 8)[0]
            p_filesz = struct.unpack_from("<I", data, off + 16)[0]
            return p_offset, p_vaddr, p_filesz
    raise ValueError(f"No PT_LOAD segment found in {elf_path}")


def compare_elf(linked: Path, original: Path) -> bool:
    """Compare the loadable content of linked vs original.  Return True if identical."""
    if not original.exists():
        print("[verify] original ELF not found — skip comparison")
        return True

    try:
        link_off, link_vaddr, link_filesz = find_load_segment(linked)
        orig_off, orig_vaddr, orig_filesz = find_load_segment(original)
    except (ValueError, struct.error) as e:
        print(f"[verify] could not parse ELF headers: {e}")
        return False

    print(f"[verify] linked  LOAD: offset=0x{link_off:x}, vaddr=0x{link_vaddr:x}, filesz=0x{link_filesz:x}")
    print(f"[verify] original LOAD: offset=0x{orig_off:x}, vaddr=0x{orig_vaddr:x}, filesz=0x{orig_filesz:x}")

    link_data = linked.read_bytes()
    orig_data = original.read_bytes()

    # A SHORT link is a failure: comparing only the bytes both files have would
    # pass a link that lost its tail. A LONG link passes only when every extra
    # byte is zero: the original loads zeros there (its memsz covers them), so
    # the load image is the same. mwld pads the segment's end to its alignment,
    # which is why the linked filesz is normally a little larger.
    if link_filesz < orig_filesz:
        print(f"[verify] FAIL — linked LOAD is short: filesz 0x{link_filesz:x} "
              f"vs orig 0x{orig_filesz:x}")
        return False
    compare_size = min(link_filesz, orig_filesz)
    link_content = link_data[link_off: link_off + compare_size]
    orig_content = orig_data[orig_off: orig_off + compare_size]
    if any(link_data[link_off + compare_size: link_off + link_filesz]):
        print(f"[verify] FAIL — linked LOAD has non-zero bytes past the original's "
              f"filesz (linked 0x{link_filesz:x} vs orig 0x{orig_filesz:x})")
        return False

    if link_content == orig_content:
        print(f"[verify] PASS — 0x{compare_size:x} loadable bytes are identical")
        if link_filesz != orig_filesz:
            print(f"[verify] NOTE: filesz differs (linked 0x{link_filesz:x} vs orig 0x{orig_filesz:x})")
        return True
    else:
        diffs = sum(1 for a, b in zip(link_content, orig_content) if a != b)
        print(f"[verify] FAIL — {diffs} byte(s) differ in 0x{compare_size:x}-byte loadable region")
        # Show first difference
        for i, (a, b) in enumerate(zip(link_content, orig_content)):
            if a != b:
                vram = (orig_vaddr + i) if orig_vaddr else i
                print(f"[verify]   first diff at 0x{vram:08x}: linked=0x{a:02x} orig=0x{b:02x}")
                break
        return False


def check_pinned_map(pinned: list[str]) -> bool:
    """Every pinned object's .rodata must sit inside its planned original span.

    The byte comparison already fails on a misplaced table (the relocated
    lui/addiu and the region bytes would both differ); this names the culprit.
    """
    import json
    import rodata_pin
    if not pinned:
        return True
    spans = {p["name"]: (p["start"], p["end"])
             for p in json.loads(rodata_pin.PINS_JSON.read_text())["pins"]}
    xmap = ELF_OUT.with_name(ELF_OUT.name + ".xMAP")
    seen: dict[str, int] = {}
    bad = []
    for line in xmap.read_text(errors="replace").splitlines():
        parts = line.split()
        if len(parts) < 5 or parts[2] != ".rodata" or not parts[-1].startswith("("):
            continue
        name = parts[-1].strip("()")
        name = name[:-2] if name.endswith(".o") else name
        if name not in spans:
            continue
        addr, size = int(parts[0], 16), int(parts[1], 16)
        lo, hi = spans[name]
        seen[name] = seen.get(name, 0) + 1
        if not (lo <= addr and addr + size <= hi):
            bad.append(f"{name} @0x{addr:08x}")
    missing = sorted(set(pinned) - set(seen))
    if bad or missing:
        print(f"[verify] FAIL — pinned .rodata misplaced: {bad[:5]} missing from map: {missing[:5]}")
        return False
    print(f"[verify] pinned local .rodata: {len(seen)} object(s) at their original addresses")
    return True


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Link the boot ELF via mwldmips")
    ap.add_argument("--no-fill", action="store_true",
                    help="skip fill_unmatched.py (use existing build/filler/)")
    ap.add_argument("--dry-run", action="store_true",
                    help="generate LCF + object list but don't invoke mwldmips")
    ap.add_argument("--no-verify", action="store_true",
                    help="skip comparison against original ELF")
    args = ap.parse_args(argv)

    # Step 1: fill unmatched
    if not args.no_fill:
        print("[link] running fill_unmatched.py ...")
        r = subprocess.run(
            [sys.executable,
             str(ROOT / "tools" / "decomp" / "fill_unmatched.py"),
             "--jobs", "8"],
            cwd=ROOT,
        )
        if r.returncode != 0:
            print("[link] fill_unmatched.py failed", file=sys.stderr)
            return 1

    # Step 2: generate LCF
    funcs = sorted_functions()
    print(f"[link] {len(funcs)} functions in link order")
    layouts, pinned_abs, pinned = plan_rodata_layout(funcs)
    if pinned:
        n_pieces = sum(1 for lay in layouts.values() for k, _ in lay if k == "piece")
        print(f"[link] local .rodata pinned for {len(pinned)} compiled object(s); "
              f"{len(layouts)} data region(s) split into {n_pieces} piece(s)")
    lcf_text = generate_lcf(funcs, layouts, pinned_abs)
    LCF.write_text(lcf_text)
    print(f"[link] wrote {LCF.relative_to(ROOT)}")

    # Step 3: generate object list
    missing = []
    obj_paths = []
    for name in funcs:
        if name in layouts:
            # A split data region links as its pieces (the pinned objects are
            # already listed under their own names).
            obj_paths.extend(str(Path(p).relative_to(ROOT))
                             for kind, p in layouts[name] if kind == "piece")
            continue
        obj = FILLER_DIR / f"{name}.o"
        if not obj.exists():
            missing.append(name)
        obj_paths.append(str(obj.relative_to(ROOT)))

    if missing:
        print(f"[link] WARNING: {len(missing)} objects missing from build/filler/:",
              file=sys.stderr)
        for m in missing[:10]:
            print(f"  {m}", file=sys.stderr)
        if len(missing) > 10:
            print(f"  ... and {len(missing) - 10} more", file=sys.stderr)

    OBJ_LIST.write_text("\n".join(obj_paths) + "\n")
    print(f"[link] wrote {OBJ_LIST.relative_to(ROOT)} ({len(obj_paths)} entries)")

    if args.dry_run:
        print("[link] dry-run: stopping before mwldmips invocation")
        return 0

    # Step 4: link
    ELF_OUT.parent.mkdir(parents=True, exist_ok=True)
    cmd = (MWLD + LINK_FLAGS + [
        "-o", str(ELF_OUT.relative_to(ROOT)),
        str(LCF.relative_to(ROOT)),
        f"@{OBJ_LIST.relative_to(ROOT)}",
    ])
    print(f"[link] invoking mwldmips: {' '.join(cmd)}")
    result = subprocess.run(cmd, cwd=ROOT)
    if result.returncode != 0:
        print(f"[link] mwldmips failed (exit {result.returncode})", file=sys.stderr)
        # Still try verify if output exists
        if not ELF_OUT.exists():
            return 1
    else:
        print(f"[link] mwldmips succeeded → {ELF_OUT.relative_to(ROOT)}")

    # Step 5: verify
    if not args.no_verify:
        ok = compare_elf(ELF_OUT, ORIG_ELF)
        ok = check_pinned_map(pinned) and ok
        return 0 if ok else 2

    return result.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
