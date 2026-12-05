#!/usr/bin/env python3
# Origin: extermination-port/tools/test_player_spawn_contact_reference.py @ aaa50ba1
# Status: reference (the record address, offsets, callees, capture set and the bridged module are
#         Extermination's)
# Adapt: the shape of a test over captured RAM with recorded boundaries. Swap the entry, the
#        hooked callees, the seeded fields and the bridge; keep the claim as narrow as the check.
"""One field of a spawn routine over captured RAM, callees as recorded boundaries.

Extermination example: 0015C420 sets up the player record; the live port
translates only a subset, and this test proves exactly one thing about it: the
contact status byte the original publishes for six spawn kinds from four
initial states. The docstring says so, and the result file repeats the scope:
a narrow honest claim, not "the spawn is verified".

Pattern points
  * the oracle runs over each capture's own RAM and scratchpad, so every table
    and pointer the routine reads is the real one;
  * the callees that reach the model, slot and effect systems are hooked:
    recorded, given the result a successful call returns, never simulated as a
    claim about the callee;
  * the bridge #includes the whole native module so the test can reach a static
    function and supply the module's one global itself;
  * the test asserts the path it meant to take (the effect callee was reached,
    the routine returned success) before comparing anything.
"""
import ctypes as C
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import oracle_project as P  # noqa: E402

PLAYER, SIZE = 0x8102B0, 0x320                       # Extermination: the player record
ENTRY, SLOT_COUNT = 0x15C420, 0x275BCC
BOUNDARIES = (0x1CA6F0, 0x1AF780, 0x1CB5B0, 0x1C63E0, 0x1C68C0, 0x18A880, 0x15C310, 0x1F0120, 0x1EFE00)
ALLOCATOR, EFFECT = 0x1AF780, 0x1F0120
CAPTURES = 'route_a01/a01_*'                         # capture folders under [paths] references
BRIDGE = r'''
#include "game/em_player.c"
EmGameState g;
unsigned spawn_contact(const uint8_t *raw) {
    memcpy(live.a.bytes,raw,EM_PLAYER_ACTOR_SIZE);
    player_states_spawn_values();
    return live.a.bytes[0];
}
'''


def main():
    native = P.build_shared('spawn_contact_reference', bridge=BRIDGE,
                            extra=['-Wl,-dead_strip', '-Wl,-undefined,dynamic_lookup',
                                   '-Wl,-exported_symbol,_spawn_contact'])
    native.spawn_contact.argtypes = [C.c_void_p]
    records, cases = P.captures(CAPTURES), 0
    for cap in records:
        for initial in (0, 1, 3, 255):
            for kind in range(6):
                o = P.new_ee(cap.ram, cap.spad)
                o.save(PLAYER, initial, 1)
                o.save(PLAYER + 0xE, kind, 1)
                o.save(SLOT_COUNT, 256, 2)           # a successful model-slot allocation
                raw = o.read(PLAYER, SIZE)
                events = []

                def boundary(fn):
                    def call(ee):
                        events.append(fn)
                        ee.r[2] = 0x01E00000 if fn == ALLOCATOR else 0
                    return call
                for fn in BOUNDARIES:
                    o.hooks[fn] = boundary(fn)
                o.call(ENTRY, (PLAYER,))
                assert o.r[2] == 0 and EFFECT in events
                assert native.spawn_contact(C.create_string_buffer(raw)) == o.load(PLAYER, 1) == 1
                cases += 1
    report = dict(status='PASS', captures=len(records), cases=cases,
                  scope='successful spawn status for six spawn kinds and four initial states')
    (P.out_dir('spawn_contact_reference') / 'result.json').write_text(json.dumps(report, indent=2) + '\n')
    print('spawn contact original reference PASS', report)


if __name__ == '__main__':
    main()
