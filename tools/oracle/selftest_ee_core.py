#!/usr/bin/env python3
"""Self-test of ee_core.py on synthetic code (no game data, runs in well under a second).

Status: generic (written for this library).

Every program below is made up for this test and assembled here from instruction
fields; nothing comes from a game. The test checks the mechanics a reference
test relies on: delay slots, branch-likely annulment, calls and hooks, the
closed world, write recording, branch-outcome and pc coverage, the measured
COP1 / VU0 paths, register restoring, the callee-set check and the fail-stops.

    python3 selftest_ee_core.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ee_core as E  # noqa: E402
from ee_core import M  # noqa: E402  (the measured float model)

CODE, DATA, HOOKED, HELPER = 0x00100000, 0x00200000, 0x00180000, 0x00101000
ZERO, V0, A0, A1, T0, T1, RA = 0, 2, 4, 5, 8, 9, 31


# ---- a few instruction encoders (fields only) -------------------------------
def i_type(op, rs, rt, imm): return (op << 26) | (rs << 21) | (rt << 16) | (imm & 0xFFFF)
def r_type(rs, rt, rd, sa, fn): return (rs << 21) | (rt << 16) | (rd << 11) | (sa << 6) | fn
def addiu(rt, rs, imm): return i_type(9, rs, rt, imm)
def addu(rd, rs, rt): return r_type(rs, rt, rd, 0, 33)
def lui(rt, imm): return i_type(15, 0, rt, imm)
def ori(rt, rs, imm): return i_type(13, rs, rt, imm)
def sw(rt, base, off): return i_type(43, base, rt, off)
def lw(rt, base, off): return i_type(35, base, rt, off)
def bne(rs, rt, words): return i_type(5, rs, rt, words)
def beql(rs, rt, words): return i_type(20, rs, rt, words)
def jal(target): return (3 << 26) | ((target >> 2) & 0x3FFFFFF)
def jr(rs): return r_type(rs, 0, 0, 0, 8)
def mtc1(rt, fs): return (17 << 26) | (4 << 21) | (rt << 16) | (fs << 11)
def mfc1(rt, fs): return (17 << 26) | (rt << 16) | (fs << 11)
def fpu_s(fn, fd, fs, ft): return (17 << 26) | (16 << 21) | (ft << 16) | (fs << 11) | (fd << 6) | fn
def lqc2(vt, base, off): return i_type(54, base, vt, off)
def sqc2(vt, base, off): return i_type(62, base, vt, off)
def vu_macro(fn, dest, fd, fs, ft): return (18 << 26) | (1 << 25) | (dest << 21) | (ft << 16) | (fs << 11) | (fd << 6) | fn
NOP = 0


def machine(*programs):
    ee = E.EE(gp=0x00280000)
    for address, words in programs:
        for i, word in enumerate(words):
            ee.save(address + 4 * i, word)
    return ee


def check(condition, what):
    if not condition:
        raise SystemExit('FAIL: ' + what)


def test_loop_and_evidence():
    # v0 = 1 + 2 + ... + a0, then stored at a1+8. The add sits in the branch's delay slot.
    words = [addiu(V0, ZERO, 0), addiu(T0, ZERO, 0),
             addiu(T0, T0, 1),                    # loop:
             bne(T0, A0, -2),                     #   while t0 != a0 (target: loop)
             addu(V0, V0, T0),                    #   delay slot: runs on every pass
             sw(V0, A1, 8), jr(RA), NOP]
    ee = machine((CODE, words))
    ee.outcomes, ee.cover, ee.cover_range = set(), set(), (CODE, CODE + 4 * len(words))
    written = E.record_writes(ee, DATA, 0x40)
    ee.call(CODE, (10, DATA))
    check(E.s32(ee.r[V0]) == 55 and ee.load(DATA + 8) == 55, 'loop sum / delay slot')
    check(written == {8, 9, 10, 11}, 'record_writes saw exactly the stored word')
    E.assert_covered(written, set(range(8, 12)), 'loop')
    try:
        E.assert_covered(written, {8, 9}, 'loop')
    except AssertionError:
        pass
    else:
        check(False, 'assert_covered must reject a written byte the test does not compare')
    branch = CODE + 12
    check({(branch, True), (branch, False)} <= ee.outcomes, 'both outcomes of the loop branch recorded')
    check(ee.cover == {CODE + 4 * i for i in range(len(words))}, 'pc coverage')
    check(0 < ee.steps < 100, 'step accounting')


def test_branch_likely_annuls():
    # beql not taken must skip its delay slot; taken must run it.
    words = [beql(A0, A1, 2), addiu(V0, ZERO, 7), addiu(V0, V0, 100), jr(RA), NOP]
    for a0, a1, want in ((1, 2, 100), (3, 3, 7)):
        ee = machine((CODE, words))
        ee.call(CODE, (a0, a1))
        check(E.s32(ee.r[V0]) == want, f'branch-likely {a0} {a1}')


def test_hooks_and_closed_world():
    # v0 = hooked(a0 + 1) + helper(); ra saved on the private stack.
    words = [addiu(29, 29, -16), sw(RA, 29, 0), jal(HOOKED), addiu(A0, A0, 1),
             addu(T1, V0, ZERO), jal(HELPER), NOP, addu(V0, V0, T1),
             lw(RA, 29, 0), jr(RA), addiu(29, 29, 16)]
    helper = [jr(RA), addiu(V0, ZERO, 5)]
    log = []

    def hooked(ee):
        log.append(ee.arg(0))
        ee.ret_int(40)
    ee = machine((CODE, words), (HELPER, helper))
    ee.hooks[HOOKED] = hooked
    ee.allowed = {HELPER}
    sp = ee.r[29]
    ee.call(CODE, (9,))
    check(log == [10] and E.s32(ee.r[V0]) == 45 and ee.r[29] == sp, 'hooked call, real call, stack')
    check(E.check_callee_set(ee, {CODE: 4 * len(words), HELPER: 8}, {HOOKED}) == 2, 'callee set')
    for sizes, callees in (({CODE: 4 * len(words)}, {HOOKED}), ({CODE: 4 * len(words), HELPER: 8}, {HOOKED, 0x123450})):
        try:
            E.check_callee_set(ee, sizes, callees)
        except AssertionError:
            continue
        check(False, 'check_callee_set must reject an unhooked callee and an unused hook')
    ee = machine((CODE, words), (HELPER, helper))
    ee.hooks[HOOKED] = hooked
    ee.allowed = set()                             # the helper is now outside the closed world
    try:
        ee.call(CODE, (9,))
    except AssertionError as error:
        check('closed world' in str(error), 'closed-world message')
    else:
        check(False, 'a call outside the closed world must fail')


def test_measured_float_paths():
    # f0 = f12 + f13 through the measured COP1 model (one case where a host float add differs).
    words = [fpu_s(0, 0, 12, 13), jr(RA), NOP]
    ee = machine((CODE, words))
    for a, b in ((0x3FC00000, 0x40100000), (0x3F800000, 0xB3000001), (0x7F7FFFFF, 0x7F7FFFFF), (1, 0x80000001)):
        _, f0 = ee.invoke(CODE, fbits=(a, b))
        check(f0 == M.ee_add(a, b), f'COP1 add {a:#x} {b:#x}')
    check(ee.invoke(CODE, fbits=(0x3F800000, 0xB3000001))[1] != E.bits(E.number(0x3F800000) + E.number(0xB3000001)),
          'the pre-trimmed EE sum differs from the host sum on this pair')
    # vf3 = vf1 + vf2 in all four lanes, loaded and stored as quadwords.
    words = [lqc2(1, A0, 0), lqc2(2, A0, 16), vu_macro(40, 15, 3, 1, 2), sqc2(3, A0, 32), jr(RA), NOP]
    ee = machine((CODE, words))
    s = [0x3F800000, 0xC0000000, 0x00000001, 0x7F7FFFFF]
    t = [0x40400000, 0x40000000, 0x3F000000, 0x7F7FFFFF]
    for i in range(4):
        ee.save(DATA + 4 * i, s[i])
        ee.save(DATA + 16 + 4 * i, t[i])
    ee.call(CODE, (DATA,))
    want = [M.vu_lane('vadd', 15, None, s[i], t[i]) for i in range(4)]
    check([ee.load(DATA + 32 + 4 * i) for i in range(4)] == want, 'VU0 add, four lanes')
    # A form the model has not measured is refused, never guessed.
    ee = machine((CODE, [vu_macro(40, 5, 3, 1, 2), jr(RA), NOP]))
    try:
        ee.call(CODE)
    except M.UnmeasuredCase:
        pass
    else:
        check(False, 'an unmeasured VU form must raise')


def test_fail_stops_and_restore():
    ee = machine((CODE, [r_type(0, 0, 0, 0, 12), jr(RA), NOP]))          # a system call
    try:
        ee.call(CODE)
    except AssertionError:
        pass
    else:
        check(False, 'an unimplemented instruction must raise')
    ee = machine((CODE, [bne(ZERO, ZERO, -1), NOP]))                      # falls through into zeroed RAM for ever
    ee.limit = 1000
    try:
        ee.call(CODE)
    except AssertionError as error:
        check('step limit' in str(error), 'step limit message')
    else:
        check(False, 'the step limit must stop a runaway case')
    ee = machine((CODE, [addiu(T0, ZERO, 77), mtc1(T0, 4), jr(RA), addiu(V0, ZERO, 3)]))
    ee.r[T0], ee.f[4] = 1234, 0x11111111
    v0, _ = ee.invoke(CODE)
    check(v0 == 3 and ee.r[T0] == 1234 and ee.f[4] == 0x11111111, 'invoke restores the caller registers')
    try:
        ee.load(0x80001000)
    except AssertionError:
        pass
    else:
        check(False, 'an address outside RAM, scratchpad and stack must raise')
    ee.save(0x70000010, 0xCAFEF00D)
    check(ee.load(0x70000010) == 0xCAFEF00D and ee.load(0x00100000 + E.RAM_SIZE) == ee.load(0x00100000), 'scratchpad, RAM mirror')


def main():
    for test in (test_loop_and_evidence, test_branch_likely_annuls, test_hooks_and_closed_world,
                 test_measured_float_paths, test_fail_stops_and_restore):
        test()
    print('PASS: ee_core self-test (synthetic code only)')


if __name__ == '__main__':
    main()
