#!/usr/bin/env python3
# Origin: extermination-port/tools/test_stick_ring_reference.py @ aaa50ba1
# Status: reference (the two addresses, the native module and its function are Extermination's)
# Adapt: the smallest shape of a reference test. Swap the entry, its leaf, the inputs and the
#        native function; keep the closed world, the outcome-coverage assert and the banner.
"""A pure leaf against the original instructions: the stick ring of a pad axis byte.

Extermination example: 001B5DC0 maps an axis byte to a ring 0..3; its only
callee is the library's integer abs (0011E860). The oracle executes the user's
pinned boot ELF with a closed world (any other call target fails the test), so
the comparison cannot pass by running something else. Inputs: every low byte
0..255 under several high bit patterns (only the low byte may matter), which
takes every ring boundary on both sides. No original bytes are embedded or
printed.

Pattern points
  * closed world: `ee.allowed = {the leaves that run as original code}`;
  * a small step limit: a pure leaf that runs long is a bug in the case;
  * exhaustive where the domain is small (here 256 x 6 inputs);
  * an outcome assert (every ring reached) so the sweep cannot be vacuous;
  * one banner line naming the mode and the counts that ran.
"""
import ctypes as C
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import oracle_project as P  # noqa: E402
import reference_mode  # noqa: E402  (tools/testing)
from ee_core import s32  # noqa: E402

RING, ABS = 0x1B5DC0, 0x11E860                      # Extermination addresses
HIGH = (0, 0x100, 0xFFFFFF00, 0x7FFFFF00, 0x80000000, 0x12345600)
NATIVE_SOURCE, NATIVE_NAME = 'src/game/em_effect_original.c', 'em_effect_original_001B5DC0'


def build_native():
    lib = P.build_shared('stick_ring_reference', [NATIVE_SOURCE])
    fn = getattr(lib, NATIVE_NAME)
    fn.argtypes, fn.restype = [C.c_int32], C.c_int32
    return fn


def main():
    started = time.time()
    ee = P.new_ee()
    ee.allowed = {ABS}
    ee.limit = 1000
    native = build_native()
    inputs = [(high | low) & 0xFFFFFFFF for high in HIGH for low in range(256)]
    rings = {}
    for a0 in inputs:
        ee.r, ee.rh = [0] * 32, [0] * 32
        ee.r[29] = 0x01F00000
        ee.call(RING, (a0,))
        want = s32(ee.r[2])
        got = native(s32(a0))
        assert want == got, (hex(RING), hex(a0), want, got)
        rings[want] = rings.get(want, 0) + 1
    assert sorted(rings) == [0, 1, 2, 3], ('a ring never reached', rings)
    reference_mode.banner('all %d cases (every low byte under %d high patterns)' % (len(inputs), len(HIGH)))
    print('stick ring vs original instructions: PASS %d cases, rings %s (%.1fs)' % (
        len(inputs), ', '.join('%d: %d' % kv for kv in sorted(rings.items())), time.time() - started))


if __name__ == '__main__':
    main()
