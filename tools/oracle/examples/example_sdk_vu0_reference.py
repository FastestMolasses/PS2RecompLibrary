#!/usr/bin/env python3
# Origin: extermination-port/tools/test_sdk_vu0_reference.py @ aaa50ba1
# Status: reference (the four entry addresses are Extermination's; the native side is this library's runtime/eefloat/em_sdk_vu0.h, whose function names carry those addresses)
# Adapt: the guarded-window shape for routines that take pointers: random bytes around the operands, the whole window compared, every aliasing the callers use. Re-address for your SDK build.
"""Execute the original SDK VU0 leaves (Extermination: 001026D0, 00102900,
00102948 and 00102738) and compare the one translation of each,
runtime/eefloat/em_sdk_vu0.h.

The user's pinned ELF supplies every instruction; none are embedded here.
Arithmetic: tools/eefloat/ee_float_model.py through ee_core.EE (the VU0 macro
ops on raw bit patterns).

Each case writes its operands into a guarded window of EE RAM, runs the
original routine, and compares the whole window (the destination and the
guard words around it) with the native leaf over the same bytes. Aliasing is
covered as the callers use it: 001026D0 with dst = a, dst = b and a separate
dst; 00102900 with dst = v; 00102948 with dst = src. 00102738 returns its
dot in f0 and stores nothing: its result and the unchanged window are
compared, with a = b (the squared length) and a separate b.

Default run (~1 s): a fixed-seed sample with every special value;
EM_TEST_FULL=1: the exhaustive random sweep.
"""
import ctypes as C
import random
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import oracle_project as P  # noqa: E402
import reference_mode  # noqa: E402  (tools/testing)
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'eefloat'))
import eefloat_paths  # noqa: E402

PRODUCT, SCALE, COPY, DOT = 0x1026D0, 0x102900, 0x102948, 0x102738
U32 = C.c_uint32
WINDOW, SIZE = 0x01F00000, 0x200     # a (0x40), b (0x80), dst (0x100), guards between
A, B, D = WINDOW + 0x40, WINDOW + 0x80, WINDOW + 0x100

SPECIALS = (0x00000000, 0x80000000, 0x3F800000, 0xBF800000, 0x7F7FFFFF, 0xFF7FFFFF, 0x7F800000,
            0xFF800000, 0x7FC00000, 0x00000001, 0x00800000, 0x807FFFFF, 0x3F7FFFFF)


# The header is header-only (static inline); this bridge exports each leaf
# unchanged under its own name for ctypes.
BRIDGE = """#include "em_sdk_vu0.h"
int vu0_001026D0(uint32_t *d, const uint32_t *a, const uint32_t *b) { return em_sdk_vu0_001026D0(d, a, b); }
int vu0_00102900(uint32_t *d, const uint32_t *v, uint32_t s) { return em_sdk_vu0_00102900(d, v, s); }
void vu0_00102948(void *d, const void *s) { em_sdk_vu0_00102948(d, s); }
int vu0_00102738(uint32_t *out, const uint32_t *a, const uint32_t *b) { return em_sdk_vu0_00102738(out, a, b); }
"""


class Leaves:
    def __init__(self, lib):
        self.em_sdk_vu0_001026D0 = lib.vu0_001026D0
        self.em_sdk_vu0_00102900 = lib.vu0_00102900
        self.em_sdk_vu0_00102948 = lib.vu0_00102948
        self.em_sdk_vu0_00102738 = lib.vu0_00102738


def build():
    n = P.build_shared('sdk_vu0_reference', bridge=BRIDGE, extra=[f'-I{eefloat_paths.runtime_dir()}'])
    n.vu0_001026D0.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p]
    n.vu0_00102900.argtypes = [C.c_void_p, C.c_void_p, U32]
    n.vu0_00102948.argtypes = [C.c_void_p, C.c_void_p]
    n.vu0_00102948.restype = None
    n.vu0_00102738.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p]
    return Leaves(n)


def word(rng):
    if rng.random() < 0.15:
        return rng.choice(SPECIALS)
    return struct.unpack('<I', struct.pack('<f', rng.uniform(-1e3, 1e3)))[0]


def window(rng):
    return bytearray(struct.pack(f'<{SIZE // 4}I', *(rng.getrandbits(32) for _ in range(SIZE // 4))))


def compare(label, ee, before, native_call):
    """ee has run the original over `before`; run the native over a copy."""
    want = ee.read(WINDOW, SIZE)
    buf = (C.c_ubyte * SIZE).from_buffer_copy(before)
    status = native_call(C.addressof(buf))
    assert status in (None, 0), (label, 'native refused', status)
    got = bytes(buf)
    assert got == want, (label, [(i, want[i:i + 4].hex(), got[i:i + 4].hex())
                                 for i in range(0, SIZE, 4) if want[i:i + 4] != got[i:i + 4]][:6])


def case_copy(ee, n, rng, alias):
    before = window(rng)
    ee.write(WINDOW, bytes(before))
    target = (D, A)[alias]
    ee.invoke(COPY, (target, A))
    off = lambda address: address - WINDOW
    compare(f'00102948 alias {alias}', ee, before,
            lambda base: n.em_sdk_vu0_00102948(base + off(target), base + off(A)))


def case_dot(ee, n, before, same):
    """00102738(A, A or B): the f0 result, and no store into the window."""
    ee.write(WINDOW, bytes(before))
    other = A if same else B
    _, f0 = ee.invoke(DOT, (A, other))
    assert ee.read(WINDOW, SIZE) == bytes(before), ('00102738 stored into the window', same)
    buf = (C.c_ubyte * SIZE).from_buffer_copy(before)
    out = U32(0xDEADBEEF)
    base = C.addressof(buf)
    status = n.em_sdk_vu0_00102738(C.byref(out), base + 0x40, base + (other - WINDOW))
    assert status == 0, ('00102738 native refused', status)
    assert out.value == f0, ('00102738', same, hex(out.value), hex(f0))
    assert bytes(buf) == bytes(before), ('00102738 native stored into the window', same)


def main():
    n = build()
    ee = P.new_ee()
    rng = random.Random(0x1026D0)
    counts = {'001026D0': 0, '00102900': 0, '00102948': 0, '00102738': 0}
    # Every special value in every lane of a and b at least once.
    for i, special in enumerate(SPECIALS):
        for lane in range(16):
            before = window(rng)
            words = [word(rng) for _ in range(32)]
            words[lane] = special
            words[16 + (lane * 7 + i) % 16] = special
            before[0x40:0xC0] = struct.pack('<32I', *words)
            ee.write(WINDOW, bytes(before))
            ee.invoke(PRODUCT, (D, A, B))
            compare('001026D0 special', ee, before,
                    lambda base: n.em_sdk_vu0_001026D0(base + 0x100, base + 0x40, base + 0x80))
            counts['001026D0'] += 1
        for lane in range(4):
            before = window(rng)
            v = [word(rng) for _ in range(4)]
            v[lane] = special
            before[0x40:0x50] = struct.pack('<4I', *v)
            for s in (special, word(rng)):
                ee.write(WINDOW, bytes(before))
                ee.invoke(SCALE, (D, A), (s,))
                compare('00102900 special', ee, before,
                        lambda base: n.em_sdk_vu0_00102900(base + 0x100, base + 0x40, s))
                counts['00102900'] += 1
        for lane in range(4):
            before = window(rng)
            words = [word(rng) for _ in range(8)]
            words[lane] = special
            words[4 + (lane + i) % 4] = special
            before[0x40:0x50] = struct.pack('<4I', *words[:4])
            before[0x80:0x90] = struct.pack('<4I', *words[4:])
            case_dot(ee, n, before, lane & 1)
            counts['00102738'] += 1
    for index in range(reference_mode.pick(3000, 300)):
        before = window(rng)
        before[0x40:0xC0] = struct.pack('<32I', *(word(rng) for _ in range(32)))
        alias = index % 3
        ee.write(WINDOW, bytes(before))
        target = (D, A, B)[alias]
        ee.invoke(PRODUCT, (target, A, B))
        compare(f'001026D0 alias {alias}', ee, before,
                lambda base: n.em_sdk_vu0_001026D0(base + target - WINDOW, base + 0x40, base + 0x80))
        counts['001026D0'] += 1
        before = window(rng)
        before[0x40:0x50] = struct.pack('<4I', *(word(rng) for _ in range(4)))
        s, alias = word(rng), index % 2
        target = (D, A)[alias]
        ee.write(WINDOW, bytes(before))
        ee.invoke(SCALE, (target, A), (s,))
        compare(f'00102900 alias {alias}', ee, before,
                lambda base: n.em_sdk_vu0_00102900(base + target - WINDOW, base + 0x40, s))
        counts['00102900'] += 1
        case_copy(ee, n, rng, index % 2)
        counts['00102948'] += 1
        before = window(rng)
        before[0x40:0x50] = struct.pack('<4I', *(word(rng) for _ in range(4)))
        before[0x80:0x90] = struct.pack('<4I', *(word(rng) for _ in range(4)))
        case_dot(ee, n, before, index % 2)
        counts['00102738'] += 1
    reference_mode.banner(*('%s %d' % kv for kv in counts.items()))
    print('sdk vu0 reference: PASS (original 001026D0 / 00102900 / 00102948 / 00102738)')


if __name__ == '__main__':
    main()
