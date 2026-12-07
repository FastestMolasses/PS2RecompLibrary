"""tools/iop/iop_disc_image.py on synthetic IRX modules built here (no disc data).

Status: generic (library-internal). Two made-up modules: one exports a two-entry
library, the other imports slot 1 of it and carries one relocation of each kind,
including a HI16/LO16 pair whose low half has its sign bit set (the carry case).
"""
from __future__ import annotations

import struct
import unittest

from _util import load_tool

M = load_tool("tools/iop/iop_disc_image.py")

JR_RA = 0x03E00008


def sx16(v):
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


def irx(text: bytes, rodata: bytes, bss: int, rels: list[tuple[int, int]]) -> bytes:
    """A minimal relocatable IRX: ELF header, one PT_LOAD at 0, sections
    null/.text/.rodata/.bss/.rel.text/.shstrtab."""
    names = b"\0.text\0.rodata\0.bss\0.rel.text\0.shstrtab\0"
    off = {n: names.index(n.encode()) for n in (".text", ".rodata", ".bss", ".rel.text", ".shstrtab")}
    seg = text + rodata
    rel = b"".join(struct.pack("<II", o, k) for o, k in rels)
    ehsize, phsize = 52, 32
    seg_off = ehsize + phsize
    rel_off = seg_off + len(seg)
    str_off = rel_off + len(rel)
    sh_off = (str_off + len(names) + 3) & ~3
    sections = [
        (0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
        (off[".text"], 1, 6, 0, seg_off, len(text), 0, 0, 16, 0),
        (off[".rodata"], 1, 2, len(text), seg_off + len(text), len(rodata), 0, 0, 16, 0),
        (off[".bss"], 8, 3, len(seg), 0, bss, 0, 0, 16, 0),
        (off[".rel.text"], 9, 0, 0, rel_off, len(rel), 0, 1, 4, 8),
        (off[".shstrtab"], 3, 0, 0, str_off, len(names), 0, 0, 1, 0),
    ]
    header = bytearray(ehsize)
    header[:7] = b"\x7fELF\x01\x01\x01"
    struct.pack_into("<HHI", header, 16, 0xFF80, 8, 1)
    struct.pack_into("<IIII", header, 24, 0, ehsize, sh_off, 0)
    struct.pack_into("<HHHHHH", header, 40, ehsize, phsize, 1, 40, len(sections), 5)
    ph = struct.pack("<8I", 1, seg_off, 0, 0, len(seg), len(seg) + bss, 7, 16)
    body = bytes(header) + ph + seg + rel + names
    body += bytes(sh_off - len(body))
    return body + b"".join(struct.pack("<10I", *s) for s in sections)


def exporter() -> bytes:
    """.text: two functions (one word each), then the export table of 'libtest'."""
    words = [JR_RA, JR_RA]                                        # functions at 0x0 and 0x4
    table = len(words) * 4
    words += [0x41C00000, 0, 0x0101]
    name = b"libtest\0"
    words += list(struct.unpack("<2I", name))
    entries_at = len(words) * 4
    words += [0x0, 0x4, 0]                                        # entries, relocated by R_MIPS_32
    text = struct.pack(f"<{len(words)}I", *words)
    rels = [(entries_at, 2), (entries_at + 4, 2)]
    assert table == 8
    return irx(text, b"\0" * 16, 32, rels)


def importer():
    """.text: a HI16/LO16 pair for data at 0x8010 (low half negative), a jump to
    0x40, a pointer word to 0x44, and an import table for slot 1 of 'libtest' and
    slot 0 of 'absent'. The segment is padded so 0x8010 lies inside it."""
    target = 0x8010
    hi, lo = (target - sx16(target)) >> 16, target & 0xFFFF
    words = [0x3C020000 | hi, 0x24420000 | lo, 0x0C000000 | (0x40 >> 2), 0x44]
    imp = len(words) * 4
    words += [0x41E00000, 0, 0x0101, *struct.unpack("<2I", b"libtest\0"), JR_RA, 0x24000001, 0, 0]
    imp2 = len(words) * 4
    words += [0x41E00000, 0, 0x0101, *struct.unpack("<2I", b"absent\0\0"), JR_RA, 0x24000000, 0, 0]
    text = struct.pack(f"<{len(words)}I", *words)
    rodata = bytes(0x8020 - len(text))
    rels = [(0, 5), (4, 6), (8, 4), (12, 2)]
    return irx(text, rodata, 0, rels), target, imp, imp2


class IrxTests(unittest.TestCase):
    def test_relocation_every_kind_at_several_bases(self):
        raw, target, _, _ = importer()
        mod = M.Irx(raw, "B")
        for base in (0x10000, 0x17FF0, 0x1A0000, 0x56330, 0x100010):
            seg = mod.relocated(base)
            w = [struct.unpack_from("<I", seg, i)[0] for i in range(0, 16, 4)]
            self.assertEqual(((w[0] & 0xFFFF) << 16) + sx16(w[1]), target + base, hex(base))
            self.assertEqual((w[2] & 0x3FFFFFF) << 2, (0x40 + base) & 0x0FFFFFFF)
            self.assertEqual(w[3], 0x44 + base)

    def test_hi16_needs_the_carry(self):
        """Adding base >> 16 to the high half alone is wrong when the low half's sign flips."""
        raw, target, _, _ = importer()
        base = 0x1FFF0                       # low half 0xFFF0: the paired low half wraps
        seg = M.Irx(raw, "B").relocated(base)
        hi = struct.unpack_from("<I", seg, 0)[0] & 0xFFFF
        naive = (struct.unpack_from("<I", raw, 52 + 32)[0] & 0xFFFF) + (base >> 16)
        self.assertNotEqual(hi, naive)
        self.assertEqual(hi, (target + base - sx16(target + base)) >> 16)

    def test_link_by_slot_and_unresolved(self):
        raw_b, _, imp, imp2 = importer()
        image = M.build_image([(exporter(), "A", 0x20000), (raw_b, "B", 0x40000)])
        stub = 0x40000 + imp + 20
        word = struct.unpack_from("<I", image.ram, stub)[0]
        self.assertEqual(word >> 26, 2)
        self.assertEqual((word & 0x3FFFFFF) << 2, 0x20000 + 4)      # slot 1 = second function
        self.assertEqual([(m, lib) for m, lib, _ in image.linked], [("B", "libtest")])
        self.assertEqual([(m, lib, a) for m, lib, a in image.unresolved], [("B", "absent", 0x40000 + imp2 + 20)])
        self.assertEqual(struct.unpack_from("<I", image.ram, 0x40000 + imp2 + 20)[0], JR_RA)

    def test_overlap_refused(self):
        raw_b, _, _, _ = importer()
        with self.assertRaises(AssertionError):
            M.build_image([(raw_b, "B", 0x40000), (exporter(), "A", 0x40010)])

    def test_static_differences_against_itself(self):
        raw_b, _, _, _ = importer()
        image = M.build_image([(exporter(), "A", 0x20000), (raw_b, "B", 0x40000)])
        diff = image.static_differences(bytes(image.ram))
        self.assertTrue(all(not d for d, _ in diff.values()))
        moved = M.build_image([(exporter(), "A", 0x20000), (raw_b, "B", 0x50000)])
        self.assertTrue(moved.static_differences(bytes(image.ram))["B"][0])


class FakeCpu:
    def __init__(self, ram):
        self.ram, self.mask = ram, 0x1FFFFF

    def load(self, a, n=4):
        return int.from_bytes(self.ram[a & self.mask:(a & self.mask) + n], "little")

    def save(self, a, v, n=4):
        self.ram[a & self.mask:(a & self.mask) + n] = (v & ((1 << 8 * n) - 1)).to_bytes(n, "little")

    def fetch(self, pc):
        return int.from_bytes(self.ram[pc & self.mask:(pc & self.mask) + 4], "little")


class FootprintTests(unittest.TestCase):
    def test_live_in_excludes_written_first(self):
        ram = bytearray(M.IOP_RAM)
        cpu = M.Footprint()
        fake = cpu.attach(FakeCpu(ram), is_mmio=lambda a: (a & 0x1FFFF800) == 0x1F900000)
        cpu.begin()
        fake.fetch(0x1000)
        fake.save(0x2000, 7)
        fake.load(0x2000)            # written first: not live-in
        fake.load(0x3000, 2)         # read first: live-in
        fake.load(0x1F900010, 2)     # MMIO: ignored
        self.assertEqual(cpu.fetched, set(range(0x1000, 0x1004)))
        self.assertEqual(cpu.live_in, {0x3000, 0x3001})
        other = bytearray(ram)
        other[0x2000] = 9            # outside the footprint
        self.assertEqual(cpu.differences(ram, other), [])
        other[0x3001] = 1
        self.assertEqual(cpu.differences(ram, other), [0x3001])


if __name__ == "__main__":
    unittest.main()
