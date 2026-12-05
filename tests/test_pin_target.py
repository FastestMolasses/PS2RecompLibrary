"""tools/common/pin_target.py on a synthetic ELF and a synthetic ISO9660 image.

The fixtures are built here from nothing: no disc, no game. They exercise the ISO
directory walk (a sub-folder, a version suffix), SYSTEM.CNF parsing, the ELF header,
segments, sections, `.comment` counting, `$gp` from `.reginfo`, the symbol table and the
git-ignore guard on --extract."""
from __future__ import annotations

import json
import shutil
import struct
import tempfile
import unittest
from pathlib import Path

from _util import git, load_tool, run_tool

pin = load_tool("tools/common/pin_target.py", "_t_pin_target")
SECTOR = 2048


def make_elf(*, symbols: bool = True, debug: bool = False, comment: bytes | None = None) -> bytes:
    names = [b"", b".text", b".comment", b".reginfo", b".symtab", b".strtab", b".shstrtab"]
    if debug:
        names.append(b".debug")
    shstr, offsets = b"", {}
    for n in names:
        offsets[n] = len(shstr)
        shstr += n + b"\0"
    text = b"\0" * 0x40
    comment = comment if comment is not None else (b"\0MW MIPS C Compiler (2.3.1.01)\0" * 3
                                                    + b"GCC: (GNU) 2.9-ee-991111\0")
    reginfo = struct.pack("<IIIIII", 0, 0, 0, 0, 0, 0x0027D370)
    strtab = b"\0main\0file.c\0table\0"
    symtab = struct.pack("<IIIBBH", 0, 0, 0, 0, 0, 0)
    if symbols:
        symtab += struct.pack("<IIIBBH", 1, 0x00100008, 0x20, 0x12, 0, 1)     # FUNC
        symtab += struct.pack("<IIIBBH", 6, 0, 0, 0x04, 0, 0xFFF1)            # FILE
        symtab += struct.pack("<IIIBBH", 13, 0x00200000, 4, 0x11, 0, 1)       # OBJECT
    blobs = [(b".text", 1, text, 0x00100000, 0), (b".comment", 1, comment, 0, 0),
             (b".reginfo", 0x70000006, reginfo, 0, 0), (b".symtab", 2, symtab, 0, 16),
             (b".strtab", 3, strtab, 0, 0), (b".shstrtab", 3, shstr, 0, 0)]
    if debug:
        blobs.append((b".debug", 1, b"\1" * 8, 0, 0))
    body, pos, headers = b"", 0x54, [struct.pack("<IIIIIIIIII", *([0] * 10))]
    for name, kind, blob, addr, entsize in blobs:
        headers.append(struct.pack("<IIIIIIIIII", offsets[name], kind, 0, addr, pos, len(blob), 0, 0, 4, entsize))
        body += blob
        pos += len(blob)
    shoff = pos
    ident = b"\x7fELF\x01\x01\x01" + b"\0" * 9
    header = ident + struct.pack("<HHIIIIIHHHHHH", 2, 8, 1, 0x00100008, 0x34, shoff, 0x20924001,
                                 0x34, 0x20, 1, 0x28, len(headers), len(headers) - (2 if debug else 1))
    phdr = struct.pack("<IIIIIIII", 1, 0x54, 0x00100000, 0x00100000, len(text), 0x1000, 7, 0x10)
    return header + phdr + body + b"".join(headers)


def record(name: bytes, lba: int, size: int, is_dir: bool = False) -> bytes:
    rec = bytearray(33 + len(name) + (1 - len(name) % 2))
    rec[0] = len(rec)
    struct.pack_into("<I", rec, 2, lba)
    struct.pack_into("<I", rec, 10, size)
    rec[25] = 2 if is_dir else 0
    rec[32] = len(name)
    rec[33:33 + len(name)] = name
    return bytes(rec)


def make_iso(files: dict[str, bytes], sub: dict[str, bytes]) -> bytes:
    """Sector 16 PVD, 18 root directory, 19 the MODULES directory, files from 20 on."""
    image = bytearray(20 * SECTOR)
    lba, root, subdir = 20, record(b"\x00", 18, SECTOR, True) + record(b"\x01", 18, SECTOR, True), \
        record(b"\x00", 19, SECTOR, True) + record(b"\x01", 18, SECTOR, True)

    def place(blob: bytes) -> int:
        nonlocal lba
        at = lba
        image.extend(blob + b"\0" * (-len(blob) % SECTOR))
        lba += (len(blob) + SECTOR - 1) // SECTOR or 1
        if not blob:
            image.extend(b"\0" * SECTOR)
        return at

    for name, blob in files.items():
        root += record(name.encode() + b";1", place(blob), len(blob))
    root += record(b"MODULES", 19, SECTOR, True)
    for name, blob in sub.items():
        subdir += record(name.encode() + b";1", place(blob), len(blob))
    image[18 * SECTOR:18 * SECTOR + len(root)] = root
    image[19 * SECTOR:19 * SECTOR + len(subdir)] = subdir
    pvd = bytearray(SECTOR)
    pvd[0:6] = b"\x01CD001"
    pvd[156:190] = record(b"\x00", 18, SECTOR, True)
    image[16 * SECTOR:17 * SECTOR] = pvd
    return bytes(image)


class PinTargetTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.work = Path(self.tmp.name).resolve()
        self.elf = make_elf()
        self.iso = self.work / "game.iso"
        self.iso.write_bytes(make_iso(
            {"SYSTEM.CNF": b"BOOT2 = cdrom0:\\SLUS_999.99;1\r\nVER = 1.01\r\nVMODE = NTSC\r\n",
             "SLUS_999.99": self.elf, "AREA01.BIN": b"MWo3" + b"\0" * 60, "DATA.DAT": b"\x55" * 5000},
            {"SOUND.IRX": b"\x7fELF" + b"\0" * 28, "PAD.IRX": b"\x7fELF" + b"\0" * 28}))

    def test_elf_facts(self):
        info = pin.analyze_elf(self.elf)
        self.assertEqual(info["entry"], 0x00100008)
        self.assertEqual(info["gp"], 0x0027D370)
        self.assertEqual(info["segments"], [{"offset": 0x54, "vaddr": 0x00100000, "filesz": 0x40,
                                             "memsz": 0x1000, "flags": 7}])
        self.assertEqual(info["comment"], {"MW MIPS C Compiler (2.3.1.01)": 3, "GCC: (GNU) 2.9-ee-991111": 1})
        self.assertEqual(info["symbols"], {"entries": 3, "functions": 1, "files": 1, "objects": 1})
        self.assertEqual(info["debug_sections"], [])
        self.assertEqual([s["name"] for s in info["sections"]],
                         [".text", ".comment", ".reginfo", ".symtab", ".strtab", ".shstrtab"])
        self.assertIn("Symbol table present (1 functions", pin.symbol_verdict(info))

    def test_stripped_and_debug_verdicts(self):
        stripped = pin.analyze_elf(make_elf(symbols=False))
        self.assertIn("Stripped", pin.symbol_verdict(stripped))
        with_debug = pin.analyze_elf(make_elf(debug=True))
        self.assertEqual(with_debug["debug_sections"], [".debug"])
        self.assertIn("Debug sections present", pin.symbol_verdict(with_debug))

    def test_compiler_verdicts(self):
        both = " ".join(pin.compiler_verdict({"MW MIPS C Compiler (2.3.1.01)": 3, "GCC: (GNU) 2.9": 1}))
        self.assertIn("CodeWarrior", both)
        self.assertIn("ee-gcc", both)
        self.assertIn("new compiler family", " ".join(pin.compiler_verdict({"Some Other Compiler 9": 1})))
        self.assertIn("absent or empty", pin.compiler_verdict({})[0])

    def test_not_an_elf_or_not_an_iso_is_a_readable_error(self):
        with self.assertRaises(pin.TargetError):
            pin.analyze_elf(b"MZ" + b"\0" * 100)
        bad = self.work / "bad.iso"
        bad.write_bytes(b"\0" * (20 * SECTOR))
        proc = run_tool("tools/common/pin_target.py", "--iso", str(bad))
        self.assertEqual(proc.returncode, 1)
        self.assertIn("not an ISO9660 image", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        missing = run_tool("tools/common/pin_target.py", "--iso", str(self.work / "none.iso"))
        self.assertIn("put your own disc image there", missing.stderr)

    def test_iso_report_json(self):
        proc = run_tool("tools/common/pin_target.py", "--iso", str(self.iso), "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(report["serial"], "SLUS-99999")
        self.assertEqual(report["system_cnf"]["boot_file"], "SLUS_999.99")
        self.assertEqual(report["system_cnf"]["VMODE"], "NTSC")
        self.assertEqual(report["elf"]["size"], len(self.elf))
        disc = report["disc"]
        self.assertEqual(disc["file_count"], 6)
        self.assertEqual(disc["irx_modules"], ["MODULES/PAD.IRX", "MODULES/SOUND.IRX"])
        self.assertEqual(disc["other_executables"],
                         [{"path": "AREA01.BIN", "size": 64, "kind": "CodeWarrior overlay module"}])
        self.assertEqual(disc["largest_files"][0]["path"], "DATA.DAT")

    def test_text_report_has_the_paste_blocks(self):
        proc = run_tool("tools/common/pin_target.py", "--iso", str(self.iso))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for needle in ('serial        = "SLUS-99999"', "gp            = 0x0027D370",
                       "load_vaddr    = 0x00100000", "has_symtab    = true",
                       "## Paste into CLAUDE.md", "IOP modules (.IRX): 2"):
            self.assertIn(needle, proc.stdout)

    def test_elf_argument_alone(self):
        path = self.work / "BOOT.ELF"
        path.write_bytes(self.elf)
        proc = run_tool("tools/common/pin_target.py", "--elf", str(path), "--json")
        self.assertEqual(json.loads(proc.stdout)["elf"]["entry"], 0x00100008)

    @unittest.skipUnless(shutil.which("git"), "git is not on PATH")
    def test_extract_refuses_a_tracked_location(self):
        repo = self.work / "repo"
        repo.mkdir()
        git(repo, "init", "-q")
        proc = run_tool("tools/common/pin_target.py", "--iso", str(self.iso), "--extract", str(repo / "config"))
        self.assertEqual(proc.returncode, 1)
        self.assertIn("git would track it", proc.stderr)
        self.assertFalse((repo / "config" / "SLUS_999.99").exists())
        (repo / ".gitignore").write_text("SLUS_*\n", encoding="utf-8")
        proc = run_tool("tools/common/pin_target.py", "--iso", str(self.iso), "--extract", str(repo / "config"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual((repo / "config" / "SLUS_999.99").read_bytes(), self.elf)


if __name__ == "__main__":
    unittest.main()
