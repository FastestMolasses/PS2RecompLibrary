#!/usr/bin/env python3
# Origin: extermination-port/tools/test_player_slide_reference.py @ 61ae64aa (class EE, helpers, record_writes)
# Origin: extermination-port/tools/test_coll_move_reference.py @ c0bbc187 (FloatEE.macro, invoke, watch_writes)
# Origin: extermination-port/tools/test_player_recovery_reference.py @ 61ae64aa (ModelEE.run: closed world, coverage)
#         (one Origin line per source file: tools/sync_sources.py reads them line by line)
# Status: generic (no game address inside; self-tested on synthetic code by selftest_ee_core.py;
#         untested on a second game)
# Adapt: pass your gp ([target] gp); extend the instruction subset when a fail-stop names an opcode.
"""A bounded EE (R5900) interpreter for original-instruction reference tests.

It executes the ORIGINAL game code (the user's own boot ELF, overlays and captured
RAM, read at run time; nothing original is embedded here) so that a native
translation can be compared with it field by field and call by call
(knowledge/recomp/original_instruction_oracle.md).

What it models
  * the integer core: 64-bit GPRs with the upper halves for the 128-bit loads,
    stores and the MMI subset the source game used; HI/LO; delay slots;
    branch-likely; jump-and-link through registers;
  * memory: 32 MB RAM (mirrored below 0x40000000), the 16 KB scratchpad at
    0x70000000 and a private stack at 0x7F000000 that no game address aliases;
  * COP1 and VU0 macro (COP2) arithmetic through the measured float model
    (tools/eefloat/ee_cop1.py, ee_float_model.py): raw bit patterns everywhere,
    ACC and Q included. An op or VU form the model has not measured raises;
  * hooks: `ee.hooks[address] = fn(ee)` replaces a callee by a recorded,
    scripted boundary (it reads arguments, logs them, sets the result);
  * closed world: with `ee.allowed` set, a call to a target that is neither
    hooked nor listed fails the test;
  * evidence helpers: record_writes / assert_covered (every byte the original
    writes must be one the test compares), watch_writes, `ee.cover` (executed
    pcs), `ee.outcomes` (both ways of every conditional branch), jal_targets /
    check_callee_set (every call target is either translated or hooked).

What it does not model (limits)
  * the IOP, the GS, DMA / VIF / GIF, VU1 micro mode, interrupts, threads and
    timing: code that reaches them is hooked at the function that does;
  * COP0 beyond "reads give 0, writes are ignored"; cache and pref are no-ops;
  * FCR31 flags other than the compare bit; VU status / MAC flags; Q timing;
  * unaligned loads / stores (lwl, lwr, ...), traps, syscalls: not implemented,
    so they raise. Most MMI ops are absent: add the ones your code uses.
"""
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'eefloat'))
import ee_cop1  # noqa: E402
import ee_float_model as M  # noqa: E402

RETURN = 0x0BADF00C             # the return address of a top-level call: run() stops there
RAM_SIZE = 0x2000000            # 32 MB (PS2 hardware fact)
SPAD_BASE, SPAD_SIZE = 0x70000000, 0x4000      # the scratchpad (PS2 hardware fact)
STACK_BASE, STACK_SIZE = 0x7F000000, 0x100000  # harness convention: outside RAM and scratchpad
STACK_TOP = 0x7F0F0000
FLT_MAX_BITS = 0x7F7FFFFF

BC_OPS = {0: 'vaddbc', 1: 'vsubbc', 2: 'vmaddbc', 3: 'vmsubbc', 6: 'vmulbc'}
OUTER_S, OUTER_T = (1, 2, 0), (2, 0, 1)   # the outer-product forms read fs.yzx and ft.zxy

import math  # noqa: E402

_F = struct.Struct('<f')
_I = struct.Struct('<I')


def bits(value):
    return _I.unpack(_F.pack(value))[0]


def number(value):
    return _F.unpack(_I.pack(value & 0xFFFFFFFF))[0]


def s32(value):
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value & 0x80000000 else value


def s64(value):
    value &= 0xFFFFFFFFFFFFFFFF
    return value - (1 << 64) if value >> 63 else value


def sx32(value):
    """Sign-extend a 32-bit result into the 64-bit register image."""
    value &= 0xFFFFFFFF
    return value | 0xFFFFFFFF00000000 if value & 0x80000000 else value


def fp(value):
    """EE single precision: truncate toward zero, clamp, flush denormals."""
    if value != value:
        raise AssertionError('NaN reached the EE model')
    magnitude = abs(value)
    if magnitude >= 3.4028234663852886e38:
        return math.copysign(number(FLT_MAX_BITS), value)
    if magnitude < 1.1754943508222875e-38:
        return math.copysign(0.0, value) if magnitude == 0 else 0.0
    rounded = _F.unpack(_F.pack(value))[0]
    if abs(rounded) > magnitude:
        rounded = number(bits(rounded) - 1)
    return rounded


def fbits(value):
    return bits(fp(value))


def flt(word):
    """Read a register image as an EE float (denormal inputs are zero)."""
    word &= 0xFFFFFFFF
    exponent = word & 0x7F800000
    if exponent == 0:
        return 0.0 if not word & 0x80000000 else -0.0
    if exponent == 0x7F800000:   # no Inf/NaN on the EE: a finite 2^128 range
        value = math.ldexp(1.0 + (word & 0x7FFFFF) / 8388608.0, 128)
        return -value if word & 0x80000000 else value
    return _F.unpack(_I.pack(word))[0]


class EE:
    """Bounded EE core: GPR (128-bit via hi halves), FPU, VU0 macro, MMI subset.

    Its COP1 (tools/eefloat/ee_cop1.py) and VU0 macro arithmetic
    (ee_float_model vu_lane / vu_div / vu_sqrt / vu_max / ...) are the measured
    EE model, with raw bit patterns in the FPRs, VFs, ACC and Q.

    elf   the boot ELF's bytes; its PT_LOAD segments are copied into RAM when no
          RAM image is given.
    ram   a captured EE RAM image (the emulator's eeMemory dump). It already
          holds the boot code, the resident overlay and every table, so the ELF
          is not loaded over it.
    spad  the captured 16 KB scratchpad (zeros when omitted).
    gp    the global pointer the game's code expects in r28 ([target] gp).

    Anything the core does not implement raises AssertionError naming the
    opcode and pc: a fail-stop. Add the instruction, never a guess."""

    def __init__(self, elf=None, ram=None, spad=None, gp=0, ram_size=RAM_SIZE):
        self.mem = bytearray(ram) if ram is not None else bytearray(ram_size)
        self.ram_mask = len(self.mem) - 1
        assert len(self.mem) & self.ram_mask == 0, 'RAM size must be a power of two'
        if ram is None and elf is not None:
            self.load_elf(elf)
        self.spad = bytearray(spad) if spad is not None else bytearray(SPAD_SIZE)
        self.stack = bytearray(STACK_SIZE)
        self.r = [0] * 32
        self.rh = [0] * 32
        self.hi = self.lo = 0
        self.f = [0] * 32
        self.acc = 0            # EE FPU accumulator (bit pattern)
        self.cond = False
        self.vf = [[0, 0, 0, 0] for _ in range(32)]
        self.vf[0][3] = bits(1.0)
        self.vacc = [0] * 4     # VU0 ACC (bit patterns)
        self.q = 0              # VU0 Q (bit pattern)
        self.hooks = {}             # address -> callable(ee): a recorded boundary
        self.log = []
        self.steps = 0
        self.limit = 50_000_000     # instructions per run(): the stopping rule for a runaway case
        self.allowed = None         # closed world: a set of call targets that may run unhooked
        self.cover, self.cover_range = None, (0, 0)   # a set collecting executed pcs in [lo, hi)
        self.outcomes = None        # a set collecting (pc, taken) of every conditional branch
        self.lo1 = self.hi1 = 0     # the MMI second HI/LO pair
        self.r[28] = gp
        self.r[29] = STACK_TOP

    # ---- memory -------------------------------------------------------
    def load_elf(self, elf):
        phoff = struct.unpack_from('<I', elf, 28)[0]
        size, count = struct.unpack_from('<HH', elf, 42)
        for i in range(count):
            kind, off, va, _, filesz, memsz, *_ = struct.unpack_from('<8I', elf, phoff + i * size)
            if kind == 1:
                self.mem[va:va + filesz] = elf[off:off + filesz]

    def load_blob(self, address, data):
        """Copy a module (an overlay's loaded image, a data file) into RAM at its
        runtime address, as the game's loader would have."""
        self.write(address, bytes(data))

    def _where(self, address):
        address &= 0xFFFFFFFF
        if SPAD_BASE <= address < SPAD_BASE + SPAD_SIZE:
            return self.spad, address - SPAD_BASE
        if STACK_BASE <= address < STACK_BASE + STACK_SIZE:
            return self.stack, address - STACK_BASE
        if address < 0x40000000:
            return self.mem, address & self.ram_mask
        raise AssertionError(('address', hex(address)))

    def load(self, address, size=4):
        buf, at = self._where(address)
        return int.from_bytes(buf[at:at + size], 'little')

    def save(self, address, value, size=4):
        buf, at = self._where(address)
        buf[at:at + size] = (value & ((1 << (8 * size)) - 1)).to_bytes(size, 'little')

    def read(self, address, size):
        buf, at = self._where(address)
        return bytes(buf[at:at + size])

    def write(self, address, data):
        buf, at = self._where(address)
        buf[at:at + len(data)] = data

    def getf(self, address):
        return flt(self.load(address))

    def putf(self, address, value):
        self.save(address, bits(value))

    def vector(self, address, count=3):
        return tuple(self.load(address + 4 * i) for i in range(count))

    # ---- helpers for hooks -------------------------------------------
    def ret_int(self, value):
        self.r[2] = sx32(value)

    def ret_float(self, value):
        self.f[0] = bits(value)

    def arg(self, n):
        return self.r[4 + n] & 0xFFFFFFFF

    def farg(self, n):
        return flt(self.f[12 + n])

    # ---- VU0 macro (COP2 with the CO bit) ---------------------------------
    def macro(self, word):
        op, fs, ft, fd = word & 63, word >> 11 & 31, word >> 16 & 31, word >> 6 & 31
        dest = word >> 21 & 15
        S, T = self.vf[fs], self.vf[ft]
        lanes = [k for k in range(4) if dest & (8 >> k)]
        if op < 60:
            out = list(self.vf[fd])
            if op < 16 or 24 <= op < 28:
                name, bc = BC_OPS[op >> 2], op & 3
                for k in lanes: out[k] = M.vu_lane(name, dest, bc, S[k], T[bc], self.vacc[k])
            elif op < 20:
                for k in lanes: out[k] = M.vu_max(S[k], T[op & 3])
            elif op < 24:
                for k in lanes: out[k] = M.vu_min(S[k], T[op & 3])
            elif op in (28, 32):
                name = 'vmulq' if op == 28 else 'vaddq'
                for k in lanes: out[k] = M.vu_lane(name, dest, None, S[k], self.q)
            elif op in (40, 42, 44):
                name = {40: 'vadd', 42: 'vmul', 44: 'vsub'}[op]
                for k in lanes: out[k] = M.vu_lane(name, dest, None, S[k], T[k])
            elif op == 46:
                for k in lanes:
                    out[k] = M.vu_lane('vopmsub', dest, None, S[OUTER_S[k]], T[OUTER_T[k]], self.vacc[k])
            else:
                raise AssertionError(('VU op outside the measured model', hex(word)))
            if fd: self.vf[fd] = out
            return
        special = (word >> 6 & 31) << 2 | (op & 3)
        if 0x08 <= special <= 0x0B or 0x18 <= special <= 0x1B or special == 0x2E:
            acc = list(self.vacc)
            for k in lanes:
                if special == 0x2E:
                    acc[k] = M.vu_lane('vopmula', dest, None, S[OUTER_S[k]], T[OUTER_T[k]])
                elif special <= 0x0B:
                    acc[k] = M.vu_lane('vmaddabc', dest, special & 3, S[k], T[special & 3], self.vacc[k])
                else:
                    acc[k] = M.vu_lane('vmulabc', dest, special & 3, S[k], T[special & 3])
            self.vacc = acc
            return
        if special in (0x10, 0x11, 0x14, 0x15, 0x1D, 0x30, 0x31):
            src = list(S)
            if special == 0x31: src = src[1:] + src[:1]
            out = list(self.vf[ft])
            for k in lanes:
                v = src[k]
                if special == 0x10: v = M.vu_itof(v, 0)
                elif special == 0x11: v = M.vu_itof(v, 4)
                elif special == 0x14: v = M.vu_ftoi(v, 0)
                elif special == 0x15: v = M.vu_ftoi(v, 4)
                elif special == 0x1D: v = M.vu_abs(v)
                out[k] = v
            if ft: self.vf[ft] = out
            return
        if special == 0x38:
            fsf, ftf = word >> 21 & 3, word >> 23 & 3
            self.q = M.vu_div(S[fsf], T[ftf], fsf, ftf); return
        if special == 0x39:
            self.q = M.vu_sqrt(T[word >> 23 & 3]); return
        if special in (0x3B, 0x2F):
            return
        raise AssertionError(('VU special outside the measured model', hex(word), hex(special)))

    # ---- one instruction (non-branch) ---------------------------------
    def execute(self, word, pc):
        r = self.r
        op = word >> 26
        rs, rt, rd = word >> 21 & 31, word >> 16 & 31, word >> 11 & 31
        imm = word & 0xFFFF
        simm = imm - 0x10000 if imm & 0x8000 else imm
        if op == 0:
            fn, sa = word & 63, word >> 6 & 31
            a, b = r[rs], r[rt]
            if fn == 0: v = sx32((b & 0xFFFFFFFF) << sa)
            elif fn == 2: v = sx32((b & 0xFFFFFFFF) >> sa)
            elif fn == 3: v = sx32(s32(b) >> sa)
            elif fn == 4: v = sx32((b & 0xFFFFFFFF) << (a & 31))
            elif fn == 6: v = sx32((b & 0xFFFFFFFF) >> (a & 31))
            elif fn == 7: v = sx32(s32(b) >> (a & 31))
            elif fn == 10: v = a if b == 0 else r[rd]                    # movz
            elif fn == 11: v = a if b != 0 else r[rd]                    # movn
            elif fn == 15: return                                        # sync
            elif fn == 16: v = self.hi
            elif fn == 18: v = self.lo
            elif fn == 20: v = (b << (a & 63)) & 0xFFFFFFFFFFFFFFFF      # dsllv
            elif fn == 22: v = (b & 0xFFFFFFFFFFFFFFFF) >> (a & 63)      # dsrlv
            elif fn == 23: v = (s64(b) >> (a & 63)) & 0xFFFFFFFFFFFFFFFF
            elif fn == 24:
                p = s32(a) * s32(b); self.lo = sx32(p); self.hi = sx32(p >> 32); v = self.lo
            elif fn == 25:
                p = (a & 0xFFFFFFFF) * (b & 0xFFFFFFFF)
                self.lo = sx32(p); self.hi = sx32(p >> 32); v = self.lo
            elif fn == 26:
                x, y = s32(a), s32(b)
                if y:
                    q = abs(x) // abs(y) * (1 if (x < 0) == (y < 0) else -1)
                    self.lo, self.hi = sx32(q), sx32(x - q * y)
                return
            elif fn == 27:
                x, y = a & 0xFFFFFFFF, b & 0xFFFFFFFF
                if y: self.lo, self.hi = sx32(x // y), sx32(x % y)
                return
            elif fn in (32, 33): v = sx32(a + b)
            elif fn in (34, 35): v = sx32(a - b)
            elif fn == 36: v = a & b
            elif fn == 37: v = a | b
            elif fn == 38: v = a ^ b
            elif fn == 39: v = ~(a | b) & 0xFFFFFFFFFFFFFFFF
            elif fn == 42: v = int(s64(a) < s64(b))
            elif fn == 43: v = int((a & 0xFFFFFFFFFFFFFFFF) < (b & 0xFFFFFFFFFFFFFFFF))
            elif fn in (44, 45): v = (a + b) & 0xFFFFFFFFFFFFFFFF
            elif fn in (46, 47): v = (a - b) & 0xFFFFFFFFFFFFFFFF
            elif fn == 56: v = (b << sa) & 0xFFFFFFFFFFFFFFFF
            elif fn == 58: v = (b & 0xFFFFFFFFFFFFFFFF) >> sa
            elif fn == 59: v = (s64(b) >> sa) & 0xFFFFFFFFFFFFFFFF
            elif fn == 60: v = (b << (sa + 32)) & 0xFFFFFFFFFFFFFFFF
            elif fn == 62: v = (b & 0xFFFFFFFFFFFFFFFF) >> (sa + 32)
            elif fn == 63: v = (s64(b) >> (sa + 32)) & 0xFFFFFFFFFFFFFFFF
            else: raise AssertionError(('SPECIAL', fn, hex(pc)))
            if rd: r[rd] = v & 0xFFFFFFFFFFFFFFFF
            return
        if op in (8, 9):
            v = sx32(r[rs] + simm)
        elif op == 10: v = int(s64(r[rs]) < simm)
        elif op == 11: v = int((r[rs] & 0xFFFFFFFFFFFFFFFF) < (simm & 0xFFFFFFFFFFFFFFFF))
        elif op == 12: v = r[rs] & imm
        elif op == 13: v = r[rs] | imm
        elif op == 14: v = r[rs] ^ imm
        elif op == 15: v = sx32(imm << 16)
        elif op in (24, 25): v = (r[rs] + simm) & 0xFFFFFFFFFFFFFFFF             # daddi(u)
        elif op == 32: v = self.load(r[rs] + simm, 1); v = v | ~0xFF if v & 0x80 else v
        elif op == 33: v = self.load(r[rs] + simm, 2); v = v | ~0xFFFF if v & 0x8000 else v
        elif op == 35: v = sx32(self.load(r[rs] + simm, 4))
        elif op == 36: v = self.load(r[rs] + simm, 1)
        elif op == 37: v = self.load(r[rs] + simm, 2)
        elif op == 39: v = self.load(r[rs] + simm, 4)
        elif op == 55: v = self.load(r[rs] + simm, 8)
        elif op == 30:                                                           # lq
            address = (r[rs] + simm) & ~15
            if rt:
                r[rt] = self.load(address, 8); self.rh[rt] = self.load(address + 8, 8)
            return
        elif op == 31:                                                           # sq
            address = (r[rs] + simm) & ~15
            self.save(address, r[rt], 8); self.save(address + 8, self.rh[rt], 8)
            return
        elif op == 40: self.save(r[rs] + simm, r[rt], 1); return
        elif op == 41: self.save(r[rs] + simm, r[rt], 2); return
        elif op == 43: self.save(r[rs] + simm, r[rt], 4); return
        elif op == 63: self.save(r[rs] + simm, r[rt], 8); return
        elif op == 49: self.f[rt] = self.load(r[rs] + simm); return            # lwc1
        elif op == 57: self.save(r[rs] + simm, self.f[rt]); return             # swc1
        elif op == 54:                                                           # lqc2
            address = (r[rs] + simm) & ~15
            self.vf[rt] = [self.load(address + 4 * i) for i in range(4)]
            if rt == 0: self.vf[0] = [0, 0, 0, bits(1.0)]
            return
        elif op == 62:                                                           # sqc2
            address = (r[rs] + simm) & ~15
            for i, value in enumerate(self.vf[rt]): self.save(address + 4 * i, value)
            return
        elif op == 47: return                                                    # cache
        elif op == 51: return                                                    # pref
        elif op == 17: self.cop1(word, pc); return
        elif op == 18: self.cop2(word, pc); return
        elif op == 28: self.mmi(word, pc); return
        elif op == 16:                                                           # cop0
            if rs == 0: v = 0
            else: return
        else:
            raise AssertionError(('opcode', op, hex(word), hex(pc)))
        if rt: r[rt] = v & 0xFFFFFFFFFFFFFFFF

    def cop1(self, word, pc):
        rs, rt = word >> 21 & 31, word >> 16 & 31
        fs, fd = word >> 11 & 31, word >> 6 & 31
        f = self.f
        if rs == 0:
            if rt: self.r[rt] = sx32(f[fs])
            return
        if rs == 4: f[fs] = self.r[rt] & 0xFFFFFFFF; return
        if rs == 2:
            if rt: self.r[rt] = 0
            return
        if rs == 6: return
        if rs not in (16, 20): raise AssertionError(('COP1', rs, hex(pc)))
        # The measured EE model (tools/ee_cop1.py); ACC holds a bit pattern.
        kind, value = ee_cop1.cop1(word, f[fs], f[rt], self.acc)
        if kind == 'fd': f[fd] = value
        elif kind == 'acc': self.acc = value
        else: self.cond = value

    def cop2(self, word, pc):
        rs, rt, rd = word >> 21 & 31, word >> 16 & 31, word >> 11 & 31
        if rs == 1:                                                               # qmfc2
            if rt:
                value = sum(v << (32 * i) for i, v in enumerate(self.vf[rd]))
                self.r[rt] = value & 0xFFFFFFFFFFFFFFFF; self.rh[rt] = value >> 64
            return
        if rs == 5:                                                               # qmtc2
            value = (self.r[rt] & 0xFFFFFFFFFFFFFFFF) | (self.rh[rt] << 64)
            if rd: self.vf[rd] = [(value >> (32 * i)) & 0xFFFFFFFF for i in range(4)]
            return
        if rs >= 16: self.macro(word); return
        raise AssertionError(('COP2', rs, hex(pc)))

    def mmi(self, word, pc):
        rs, rt, rd = word >> 21 & 31, word >> 16 & 31, word >> 11 & 31
        fn, sub = word & 63, word >> 6 & 31
        full = lambda n: (self.r[n] & 0xFFFFFFFFFFFFFFFF) | (self.rh[n] << 64)

        def put(value):
            if rd:
                self.r[rd] = value & 0xFFFFFFFFFFFFFFFF; self.rh[rd] = (value >> 64) & 0xFFFFFFFFFFFFFFFF
        a, b = full(rs), full(rt)
        if fn == 0x18:                                     # mult1
            product = s32(self.r[rs]) * s32(self.r[rt])
            self.lo1, self.hi1 = sx32(product), sx32(product >> 32)
            if rd: self.r[rd] = self.lo1 & 0xFFFFFFFFFFFFFFFF
        elif fn == 0x28 and sub == 0x18:                                          # paddub
            put(sum(min(255, ((a >> 8 * i) & 255) + ((b >> 8 * i) & 255)) << 8 * i for i in range(16)))
        elif fn == 0x29 and sub == 0x12:                                          # por
            put(a | b)
        elif fn == 0x29 and sub == 0x13:                                          # pnor
            put(~(a | b) & ((1 << 128) - 1))
        elif fn == 0x09 and sub == 0x12:                                          # pand
            put(a & b)
        elif fn == 0x09 and sub == 0x13:                                          # pxor
            put(a ^ b)
        elif fn == 0x09 and sub == 0x0E:                                          # pcpyld
            put(((a & 0xFFFFFFFFFFFFFFFF) << 64) | (b & 0xFFFFFFFFFFFFFFFF))
        elif fn == 0x29 and sub == 0x0E:                                          # pcpyud
            put((a >> 64) | ((b >> 64) << 64))
        else:
            raise AssertionError(('MMI', hex(fn), hex(sub), hex(pc)))

    # ---- control flow -----------------------------------------------------
    def branch(self, word, pc):
        """None for a plain instruction, else (taken, target, likely)."""
        op = word >> 26
        rs, rt = word >> 21 & 31, word >> 16 & 31
        imm = word & 0xFFFF
        target = pc + 4 + ((imm - 0x10000 if imm & 0x8000 else imm) << 2)
        r = self.r
        if op in (4, 5, 20, 21):
            taken = (r[rs] & 0xFFFFFFFFFFFFFFFF) == (r[rt] & 0xFFFFFFFFFFFFFFFF)
            if op in (5, 21): taken = not taken
            return taken, target, op >= 20
        if op in (6, 7, 22, 23):
            value = s64(r[rs])
            taken = value <= 0 if op in (6, 22) else value > 0
            return taken, target, op >= 22
        if op == 1:
            if rt not in (0, 1, 2, 3, 0x10, 0x11, 0x12, 0x13):
                raise AssertionError(('REGIMM', rt, hex(pc)))       # traps, mtsab/mtsah: not modelled
            value = s64(r[rs])
            kind = rt & 3
            taken = value < 0 if kind in (0, 2) else value >= 0
            if rt & 0x10: r[31] = pc + 8
            return taken, target, bool(rt & 2)
        if op == 17 and rs == 8:
            taken = self.cond == bool(rt & 1)
            return taken, target, bool(rt & 2)
        return None

    def nested(self, entry, args=(), floats=()):
        """Call an original routine from inside a hook; the interrupted
        context (all registers) is restored afterwards. Returns (v0, f0)."""
        saved = (list(self.r), list(self.rh), self.hi, self.lo, list(self.f), self.acc,
                 self.cond, [list(v) for v in self.vf], list(self.vacc), self.q)
        self.r[29] = (self.r[29] - 0x400) & ~15
        self.call(entry, args, floats)
        result = (self.r[2], self.f[0])
        (self.r, self.rh, self.hi, self.lo, self.f, self.acc, self.cond, self.vf,
         self.vacc, self.q) = saved
        return result

    def call(self, entry, args=(), floats=()):
        for i, value in enumerate(args): self.r[4 + i] = sx32(value)
        for i, value in enumerate(floats): self.f[12 + i] = bits(value)
        self.r[31] = RETURN
        self.run(entry)

    def invoke(self, entry, ints=(), fbits=(), wide=False):
        """Run an original routine with raw argument registers (float arguments
        as bit patterns; with `wide` the integer arguments are whole 64-bit
        values); the caller's registers are restored afterwards. Returns
        (v0, f0) as raw words."""
        saved = (list(self.r), list(self.rh), self.hi, self.lo, list(self.f), self.acc,
                 self.cond, [list(v) for v in self.vf], list(self.vacc), self.q)
        self.r[29] = (self.r[29] - 0x400) & ~15
        for i, value in enumerate(ints): self.r[4 + i] = value & 0xFFFFFFFFFFFFFFFF if wide else sx32(value)
        for i, value in enumerate(fbits): self.f[12 + i] = value & 0xFFFFFFFF
        self.r[31] = RETURN
        self.run(entry)
        result = (self.r[2] & 0xFFFFFFFFFFFFFFFF if wide else self.r[2] & 0xFFFFFFFF, self.f[0])
        (self.r, self.rh, self.hi, self.lo, self.f, self.acc, self.cond, self.vf,
         self.vacc, self.q) = saved
        return result

    def run(self, pc):
        hooks, allowed = self.hooks, self.allowed
        cover = self.cover
        if cover is None:
            load = self.load
        else:
            lo, hi = self.cover_range
            raw = self.load

            def load(address, size=4):
                if lo <= address < hi:
                    cover.add(address)
                return raw(address, size)
        steps, limit = 0, self.limit
        while True:
            if pc == RETURN:
                self.steps += steps
                return
            hook = hooks.get(pc)
            if hook is not None:
                hook(self)
                pc = self.r[31] & 0xFFFFFFFF
                continue
            word = load(pc)
            steps += 1
            if steps > limit:
                raise AssertionError(('step limit', hex(pc)))
            op = word >> 26
            if op in (2, 3):
                target = (pc & 0xF0000000) | ((word & 0x3FFFFFF) << 2)
                if op == 3:
                    self.r[31] = pc + 8
                    if allowed is not None and target not in hooks and target not in allowed:
                        raise AssertionError(('call outside the closed world', hex(target), hex(pc)))
                self.execute(load(pc + 4), pc + 4)
                pc = target
                continue
            if op == 0 and word & 63 in (8, 9):
                target = self.r[word >> 21 & 31] & 0xFFFFFFFF
                if word & 63 == 9:
                    rd = word >> 11 & 31
                    if rd: self.r[rd] = pc + 8
                    if allowed is not None and target not in hooks and target not in allowed:
                        raise AssertionError(('jalr outside the closed world', hex(target), hex(pc)))
                self.execute(load(pc + 4), pc + 4)
                pc = target
                continue
            b = self.branch(word, pc)
            if b is not None and self.outcomes is not None:
                self.outcomes.add((pc, b[0]))
            if b is None:
                self.execute(word, pc)
                pc += 4
                continue
            taken, target, likely = b
            if taken:
                self.execute(load(pc + 4), pc + 4)
                pc = target
            elif likely:
                pc += 8
            else:
                self.execute(load(pc + 4), pc + 4)
                pc += 8


def record_writes(ee, base, limit):
    """Record every byte offset in [base, base + limit) that ee stores to from
    now on (instructions and hooks alike). The unit oracles assert the result
    lies inside their compared field set, so a field the original writes but
    the native mirror lacks fails instead of passing silently."""
    written = set()
    save = ee.save

    def guarded(address, value, size=4):
        at = (address & 0xFFFFFFFF) - base
        for i in range(size):
            if 0 <= at + i < limit:
                written.add(at + i)
        save(address, value, size)
    ee.save = guarded
    return written


def assert_covered(written, covered, where):
    """Every recorded actor byte must be one the test compares."""
    missing = sorted(written - covered)
    assert not missing, (where, 'original writes actor bytes the test does not compare',
                         [hex(m) for m in missing])


def watch_writes(ee):
    """Log every store (address, bytes) the interpreter makes from now on."""
    log = []
    save, write = ee.save, ee.write

    def saved(address, value, size=4):
        log.append((address & 0xFFFFFFFF, (value & ((1 << (8 * size)) - 1)).to_bytes(size, 'little')))
        save(address, value, size)

    def wrote(address, data):
        log.append((address & 0xFFFFFFFF, bytes(data)))
        write(address, data)
    ee.save, ee.write = saved, wrote
    return log

def unwatch(ee):
    """Remove record_writes / watch_writes wrappers from an interpreter."""
    for name in ('save', 'write'):
        if name in ee.__dict__: del ee.__dict__[name]


# ---- call-set evidence ------------------------------------------------------

def jal_targets(ee, start, size):
    """Every direct call target inside [start, start + size)."""
    targets = set()
    for pc in range(start, start + size, 4):
        word = ee.load(pc)
        if word >> 26 == 3:
            targets.add((pc & 0xF0000000) | ((word & 0x3FFFFFF) << 2))
    return targets


def check_callee_set(ee, sizes, callees):
    """sizes: {entry: byte size} of the routines the native side translates (they
    run as original instructions); callees: the hooked addresses. Asserts that
    every direct call target is one or the other, and that no hook is unused, so
    neither side runs a callee the other replaces by a worker. Returns the
    number of distinct targets. (Calls through registers are not seen here: use
    ee.allowed for those.)"""
    targets = set()
    for start, size in sizes.items():
        targets |= jal_targets(ee, start, size)
    missing = sorted(t for t in targets if t not in callees and t not in sizes)
    assert not missing, ('callees neither hooked nor translated', [hex(t) for t in missing])
    unused = sorted(t for t in callees if t not in targets)
    assert not unused, ('hooked addresses no translated routine calls', [hex(t) for t in unused])
    return len(targets)


def in_ranges(sizes, pc):
    return any(start <= pc < start + size for start, size in sizes.items())
