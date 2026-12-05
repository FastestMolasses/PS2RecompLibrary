#!/usr/bin/env python3
"""Characterize a PS2 disc image's boot executable and print what a project must pin.

Origin: new for the library (the first project did this by hand on its first day).
Status: generic; tested on synthetic fixtures only (tests/test_pin_target.py). Not yet
        run on a second game's disc: check its output against `readelf` once.

Day one of a new project (START_HERE.md, step 1). Runs on macOS, Linux and Windows with
Python 3.11+ and nothing else: no MIPS binutils needed.

    python3 tools/common/pin_target.py --iso iso/game.iso                 # report only
    python3 tools/common/pin_target.py --iso iso/game.iso --extract config
    python3 tools/common/pin_target.py --elf config/SLUS_999.99           # an ELF already on disk
    python3 tools/common/pin_target.py --iso iso/game.iso --json          # machine-readable

It reads, never writes, the disc image. From the image: SYSTEM.CNF (boot file name,
version, video mode) and the directory tree (how many files, which look like IOP
modules, further executables or large containers). From the boot ELF: size and hashes,
header, load segments, section list, the `.comment` compiler strings with counts, SDK
library version idents, whether a symbol table or debug sections exist, and `$gp` from
`.reginfo`. It then prints a `[target]` block for ps2project.toml and a "Target
identity" block for the project's CLAUDE.md.

What it prints are facts about a build (names, sizes, hashes, addresses, version
strings). It prints no code and no asset bytes. `--extract DIR` copies the boot ELF out
of the image into DIR, and refuses when git would track that file: the ELF is
disc-derived and must stay ignored.

What it cannot tell you, and where to look: which compiler built each *region*
(knowledge/compilers/identify_compiler.md), how run-time code is loaded
(knowledge/decomp/overlays.md), and the tick PC or pad word (knowledge/emulator/debug_fork.md).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import subprocess
import sys
from collections import Counter
from pathlib import Path

SECTOR = 2048
DEBUG_SECTIONS = (".debug", ".line", ".mdebug", ".stab", ".stabstr")
SHT_SYMTAB, SHT_MIPS_REGINFO = 2, 0x70000006


class TargetError(RuntimeError):
    pass


# ------------------------------------------------------------------ ISO9660

def _dir_records(fh, lba: int, size: int):
    fh.seek(lba * SECTOR)
    data = fh.read(size)
    pos = 0
    while pos < len(data):
        length = data[pos]
        if length == 0:                       # records never cross a sector: skip the pad
            pos = (pos // SECTOR + 1) * SECTOR
            continue
        rec = data[pos:pos + length]
        name = rec[33:33 + rec[32]]
        if name not in (b"\x00", b"\x01"):
            yield (name.decode("ascii", "replace").split(";")[0],
                   struct.unpack_from("<I", rec, 2)[0], struct.unpack_from("<I", rec, 10)[0],
                   bool(rec[25] & 2))
        pos += length


def iso_tree(fh) -> dict[str, tuple[int, int]]:
    """path ('/'-separated, no version suffix) -> (first sector, size in bytes)."""
    fh.seek(16 * SECTOR)
    pvd = fh.read(SECTOR)
    if pvd[1:6] != b"CD001" or pvd[0] != 1:
        raise TargetError("not an ISO9660 image (no primary volume descriptor at sector 16); "
                          "a .bin/.cue or compressed image must be converted to .iso first")
    root = pvd[156:190]
    todo = [("", struct.unpack_from("<I", root, 2)[0], struct.unpack_from("<I", root, 10)[0])]
    files: dict[str, tuple[int, int]] = {}
    seen = set()
    while todo:
        prefix, lba, size = todo.pop()
        if lba in seen:
            continue
        seen.add(lba)
        for name, child_lba, child_size, is_dir in _dir_records(fh, lba, size):
            path = f"{prefix}{name}"
            if is_dir:
                todo.append((path + "/", child_lba, child_size))
            else:
                files[path] = (child_lba, child_size)
    return files


def read_file(fh, entry: tuple[int, int], limit: int | None = None) -> bytes:
    fh.seek(entry[0] * SECTOR)
    return fh.read(entry[1] if limit is None else min(limit, entry[1]))


def parse_system_cnf(text: str) -> dict[str, str]:
    out = {}
    for line in text.replace("\r", "").split("\n"):
        if "=" in line:
            key, value = line.split("=", 1)
            out[key.strip().upper()] = value.strip()
    boot = out.get("BOOT2") or out.get("BOOT") or ""
    m = re.search(r"[\\:/]([^\\:/;]+)(?:;\d+)?\s*$", boot)
    out["boot_file"] = m.group(1) if m else ""
    return out


def survey_disc(fh, files: dict[str, tuple[int, int]], boot_name: str) -> dict:
    """Counts and names that shape the plan: IOP modules, other executables, big files."""
    irx = sorted(p for p in files if p.upper().endswith(".IRX"))
    other_exec, containers = [], []
    for path, entry in sorted(files.items()):
        if path.upper() in ("SYSTEM.CNF", boot_name.upper()) or path.upper().endswith(".IRX"):
            continue
        magic = read_file(fh, entry, 4)
        if magic == b"\x7fELF":
            other_exec.append({"path": path, "size": entry[1], "kind": "ELF"})
        elif magic[:3] == b"MWo":
            other_exec.append({"path": path, "size": entry[1], "kind": "CodeWarrior overlay module"})
    for path, entry in sorted(files.items(), key=lambda kv: -kv[1][1])[:8]:
        containers.append({"path": path, "size": entry[1]})
    suffixes = Counter(Path(p).suffix.upper() or "(none)" for p in files)
    return {"file_count": len(files), "total_bytes": sum(e[1] for e in files.values()),
            "irx_modules": irx, "other_executables": other_exec, "largest_files": containers,
            "suffix_counts": dict(suffixes.most_common(12))}


# ---------------------------------------------------------------------- ELF

def analyze_elf(data: bytes) -> dict:
    if data[:4] != b"\x7fELF":
        raise TargetError("the boot file is not an ELF (magic differs); is the image scrambled or packed?")
    if data[4] != 1 or data[5] != 1:
        raise TargetError("expected a 32-bit little-endian ELF (the PS2's EE); this file is something else")
    (e_type, e_machine, _ver, entry, phoff, shoff, flags, _ehsize, phentsize, phnum,
     shentsize, shnum, shstrndx) = struct.unpack_from("<HHIIIIIHHHHHH", data, 16)
    segments = []
    for i in range(phnum):
        p_type, offset, vaddr, _paddr, filesz, memsz, p_flags, _align = struct.unpack_from(
            "<IIIIIIII", data, phoff + i * phentsize)
        if p_type == 1:
            segments.append({"offset": offset, "vaddr": vaddr, "filesz": filesz, "memsz": memsz,
                             "flags": p_flags})
    raw = [struct.unpack_from("<IIIIIIIIII", data, shoff + i * shentsize) for i in range(shnum)] if shoff else []
    strtab = b""
    if raw and shstrndx < len(raw):
        strtab = data[raw[shstrndx][4]:raw[shstrndx][4] + raw[shstrndx][5]]

    def name_of(offset: int) -> str:
        end = strtab.find(b"\0", offset)
        return strtab[offset:end if end >= 0 else None].decode("ascii", "replace")

    sections, comments, gp = [], Counter(), None
    symbols = {"entries": 0, "functions": 0, "files": 0, "objects": 0}
    for name_off, s_type, _f, addr, offset, size, _link, _info, _align, entsize in raw:
        name = name_of(name_off)
        if s_type == 0:
            continue
        sections.append({"name": name, "addr": addr, "offset": offset, "size": size})
        if name == ".comment":
            for piece in data[offset:offset + size].split(b"\0"):
                if piece.strip():
                    comments[piece.decode("ascii", "replace").strip()] += 1
        elif s_type == SHT_MIPS_REGINFO and size >= 24:
            gp = struct.unpack_from("<I", data, offset + 20)[0]
        elif s_type == SHT_SYMTAB and entsize:
            for i in range(1, size // entsize):
                info = data[offset + i * entsize + 12]
                symbols["entries"] += 1
                kind = info & 0xF
                symbols["functions"] += kind == 2
                symbols["objects"] += kind == 1
                symbols["files"] += kind == 4
    debug = sorted({s["name"] for s in sections if s["name"].startswith(DEBUG_SECTIONS) and s["size"]})
    idents = sorted({m.group(0).decode() for m in re.finditer(rb"PsII[A-Za-z0-9_]{2,16} +[0-9]{4}", data)})
    return {"size": len(data), "sha1": hashlib.sha1(data).hexdigest(),
            "sha256": hashlib.sha256(data).hexdigest(),
            "type": {2: "executable", 1: "relocatable"}.get(e_type, f"type {e_type}"),
            "machine": e_machine, "flags": flags, "entry": entry, "segments": segments,
            "sections": sections, "comment": dict(comments.most_common()), "gp": gp,
            "symbols": symbols, "debug_sections": debug, "sdk_idents": idents}


def compiler_verdict(comment: dict[str, int]) -> list[str]:
    if not comment:
        return ["`.comment` is absent or empty: identify the compiler from code tells "
                "(knowledge/compilers/identify_compiler.md section 2)."]
    out = []
    joined = " ".join(comment)
    if "MW MIPS" in joined or "Metrowerks" in joined:
        out.append("Metrowerks CodeWarrior (`mwccps2`) built at least the game's own objects: the "
                   "library's idiom catalogue applies (check the point release: mwccps2_versions.md).")
    if "GCC" in joined:
        out.append("A GCC wrote `.comment`: ee-gcc. The library's catalogue covers ee-gcc 2.9-991111; "
                   "for another version read identify_compiler.md section 6 before assuming it transfers.")
    if "SN" in joined.split() or "ProDG" in joined:
        out.append("SN Systems ProDG strings present: a GCC-derived compiler the library has not seen "
                   "(identify_compiler.md section 6).")
    if not out:
        out.append("No known compiler string: treat as a new compiler family "
                   "(identify_compiler.md section 6).")
    out.append("Whatever `.comment` says, the SDK and C library region was built by Sony with ee-gcc: "
               "route per file, not per project.")
    return out


def symbol_verdict(elf: dict) -> str:
    sym, dbg = elf["symbols"], elf["debug_sections"]
    if dbg:
        return (f"Debug sections present ({', '.join(dbg)}): names, source files and often types are "
                "recoverable. Read START_HERE.md \"When the ELF has symbols or debug data\" first.")
    if sym["functions"]:
        return (f"Symbol table present ({sym['functions']} functions, {sym['files']} file entries, "
                f"{sym['objects']} objects), no debug sections: function names and often file "
                "boundaries are known. Feed them to the splitter's symbol file on day one.")
    return ("Stripped (no function symbols, no debug sections): fully blind matching, the tier the "
            "first project had. Names come from strings, call graphs and library recognition.")


# ------------------------------------------------------------------- output

def git_tracks(path: Path) -> bool | None:
    """True when git would track `path`; None when it is not in a repository or git is absent."""
    try:
        inside = subprocess.run(["git", "-C", str(path.parent), "rev-parse", "--is-inside-work-tree"],
                                capture_output=True, text=True)
        if inside.returncode != 0:
            return None
        ignored = subprocess.run(["git", "-C", str(path.parent), "check-ignore", "-q", str(path)],
                                 capture_output=True)
        return ignored.returncode != 0
    except OSError:
        return None


def render(report: dict) -> str:
    elf, disc, cnf = report["elf"], report.get("disc"), report.get("system_cnf", {})
    seg = elf["segments"][0] if elf["segments"] else {"offset": 0, "vaddr": 0, "filesz": 0, "memsz": 0}
    lines = ["# Target report", ""]
    if cnf:
        lines += [f"SYSTEM.CNF: boot file `{cnf.get('boot_file', '?')}`, VER {cnf.get('VER', '?')}, "
                  f"VMODE {cnf.get('VMODE', '?')}", ""]
    lines += [f"Boot ELF: {elf['size']} bytes, ELF32 little-endian MIPS {elf['type']}",
              f"  SHA1    {elf['sha1']}", f"  SHA256  {elf['sha256']}",
              f"  entry   0x{elf['entry']:08X}",
              "  $gp     " + (f"0x{elf['gp']:08X} (from .reginfo; confirm against what crt0 loads)"
                              if elf["gp"] is not None else
                              "unknown: no .reginfo; read the value the start-up code loads into $gp")]
    for s in elf["segments"]:
        lines.append(f"  LOAD    file 0x{s['offset']:X} -> vaddr 0x{s['vaddr']:08X}, "
                     f"filesz 0x{s['filesz']:X}, memsz 0x{s['memsz']:X}")
    lines += ["", "Sections: " + (", ".join(f"{s['name'] or '(unnamed)'} 0x{s['size']:X}"
                                             for s in elf["sections"]) or "none (no section table)"), ""]
    lines.append("`.comment` strings (count = objects that carry it):")
    lines += [f"  {count:5d}  {text}" for text, count in elf["comment"].items()] or ["  none"]
    lines += [""] + [f"- {v}" for v in compiler_verdict(elf["comment"])]
    lines += ["", f"- {symbol_verdict(elf)}"]
    if elf["sdk_idents"]:
        lines += ["", "SDK library idents in the ELF (the four digits are the SDK version, e.g. 1600 = 1.6.0):",
                  "  " + ", ".join(elf["sdk_idents"])]
    if disc:
        lines += ["", f"Disc: {disc['file_count']} files, {disc['total_bytes'] / 1e6:.0f} MB; by suffix: "
                  + ", ".join(f"{k} {v}" for k, v in disc["suffix_counts"].items())]
        lines.append(f"  IOP modules (.IRX): {len(disc['irx_modules'])}"
                     + (": " + ", ".join(disc["irx_modules"][:40]) if disc["irx_modules"] else ""))
        if disc["other_executables"]:
            lines.append("  Other executable code on the disc (run-time modules: knowledge/decomp/overlays.md):")
            lines += [f"    {e['path']}  {e['size']} bytes  {e['kind']}" for e in disc["other_executables"][:40]]
        else:
            lines.append("  No other ELF or CodeWarrior module on the disc by magic number. Code may still be "
                         "loaded from inside a container: confirm in the loader before deleting [overlays].")
        lines.append("  Largest files (container candidates: knowledge/assets/re_method.md):")
        lines += [f"    {e['path']}  {e['size'] / 1e6:.1f} MB" for e in disc["largest_files"]]
    serial = report.get("serial", "")
    lines += ["", "## Paste into ps2project.toml", "", "```toml", "[target]",
              f'serial        = "{serial}"',
              f'boot_elf_name = "{cnf.get("boot_file", "")}"',
              f'boot_elf_sha1 = "{elf["sha1"]}"', f"boot_elf_size = {elf['size']}",
              f"load_vaddr    = 0x{seg['vaddr']:08X}", f"load_offset   = 0x{seg['offset']:X}",
              f"load_filesz   = 0x{seg['filesz']:X}", f"load_memsz    = 0x{seg['memsz']:X}",
              f"entry         = 0x{elf['entry']:08X}",
              f"gp            = 0x{(elf['gp'] or 0):08X}" + ("" if elf["gp"] is not None else "   # UNKNOWN: fill in"),
              f"has_dwarf     = {'true' if elf['debug_sections'] else 'false'}",
              f"has_symtab    = {'true' if elf['symbols']['functions'] else 'false'}", "```", "",
              "## Paste into CLAUDE.md (\"Target identity\"), then complete by hand", "",
              f"- Regional serial: `{serial}` (boot ELF `{cnf.get('boot_file', '')}`, VER {cnf.get('VER', '?')}, {cnf.get('VMODE', '?')})",
              f"- Boot ELF SHA1: `{elf['sha1']}`", f"- Boot ELF SHA256: `{elf['sha256']}`",
              f"- Boot ELF size: `{elf['size']}` bytes — ELF32 LSB MIPS {elf['type']}",
              "- Original compiler: " + ("; ".join(f"`{t}` x{c}" for t, c in elf["comment"].items()) or "no `.comment`"),
              f"- Debug data: {', '.join(elf['debug_sections']) or 'none'}; symbol table: "
              f"{elf['symbols']['functions']} functions",
              "- Layout: " + "; ".join(f"LOAD vaddr 0x{s['vaddr']:08X} filesz 0x{s['filesz']:X} memsz 0x{s['memsz']:X}"
                                       for s in elf["segments"]),
              f"- Entry point `0x{elf['entry']:08X}`; `$gp` = "
              + (f"`0x{elf['gp']:08X}`" if elf["gp"] is not None else "unknown"), ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--iso", type=Path, help="the user's own disc image (read only)")
    src.add_argument("--elf", type=Path, help="a boot ELF already extracted")
    ap.add_argument("--extract", type=Path, metavar="DIR",
                    help="with --iso: copy the boot ELF into DIR (must be ignored by git)")
    ap.add_argument("--force", action="store_true", help="extract even where git would track the file")
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    report: dict = {}
    try:
        if args.iso:
            if not args.iso.is_file():
                raise TargetError(f"{args.iso} does not exist: put your own disc image there "
                                  "(the path is [paths] iso in ps2project.toml)")
            with args.iso.open("rb") as fh:
                files = iso_tree(fh)
                lookup = {p.upper(): p for p in files}
                if "SYSTEM.CNF" not in lookup:
                    raise TargetError("no SYSTEM.CNF in the image's root: not a PS2 game disc")
                cnf = parse_system_cnf(read_file(fh, files[lookup["SYSTEM.CNF"]]).decode("ascii", "replace"))
                boot = cnf["boot_file"]
                if boot.upper() not in lookup:
                    raise TargetError(f"SYSTEM.CNF names `{boot}`, which is not on the disc")
                data = read_file(fh, files[lookup[boot.upper()]])
                report["system_cnf"] = cnf
                report["disc"] = survey_disc(fh, files, boot)
            m = re.match(r"([A-Z]{4})_(\d{3})\.(\d{2})$", boot.upper())
            report["serial"] = f"{m.group(1)}-{m.group(2)}{m.group(3)}" if m else ""
            if args.extract:
                out = args.extract / boot
                args.extract.mkdir(parents=True, exist_ok=True)
                if git_tracks(out) and not args.force:
                    raise TargetError(f"refusing to write {out}: git would track it. The boot ELF is "
                                      "disc-derived; add its name to .gitignore first (or --force)")
                out.write_bytes(data)
                report["extracted_to"] = str(out)
        else:
            data = args.elf.read_bytes()
        report["elf"] = analyze_elf(data)
    except (TargetError, OSError, struct.error) as exc:
        print(f"pin_target: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(render(report))
        if report.get("extracted_to"):
            print(f"Boot ELF written to {report['extracted_to']} (disc-derived: keep it ignored). "
                  f"Set [paths] original_elf to it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
