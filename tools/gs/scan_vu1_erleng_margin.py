#!/usr/bin/env python3
"""Origin: <port>/tools/scan_vu1_erleng_margin.py @ aaa50ba1
Status: reference (tied to Extermination; kept as a worked example)
Adapt:  imports a port reference test's run finder; keep the technique: before deciding how to treat a zero-operand hardware case, scan every captured input of that microcode program and report how close the operand ever comes to it.

R06: how close do the floor / ripple programs' ERLENG operands come to zero?

The floor-field and ripple VU1 programs (docs/LEVEL2_RENDER.md) take, per
vertex, d = point - VF16 (VF16 = the packet's 4th constant qword, UNPACK
0x3FB) and P = ERLENG(d); the port fail-stops on d = (0, 0, 0)
(em_vu1_page_programs.h emvup_efu_zero without `drops`).  This walks every
floor-field and ripple run of each AREA01 capture's latest page (the
reference test's own run finder), forms d for every point of every batch in
float32 and reports the number of vertices and the smallest |d|.  Reads the
decomp's local captures; prints counts and distances only.
"""
import struct
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import test_level2_floor_vu_reference as T  # noqa: E402


def scan(path):
    ram = (path / 'eeMemory.bin').read_bytes()
    out = {}
    for program in T.SHAPE:
        runs = T.floor_runs(ram, program)
        size, n = T.SHAPE[program][1], T.SHAPE[program][2]
        best, count, zero = None, 0, 0
        for run in runs:
            light = None
            for data, qwc in run[1:]:
                tag = struct.unpack_from('<I', ram, data + 12)[0]
                if qwc == 9 and tag == 0x6C0803F8:
                    light = np.frombuffer(ram, '<f4', 3, data + 16 + 16 * 3 + 0)  # VF16 = 0x3FB
                    continue
                if qwc == size and light is not None:
                    pts = np.frombuffer(ram, '<f4', 4 * n, data + 16).reshape(n, 4)[:, :3]
                    d = pts - light
                    r = np.sqrt((d.astype(np.float64) ** 2).sum(axis=1))
                    count += len(r)
                    zero += int((r == 0).sum())
                    m = float(r.min())
                    best = m if best is None else min(best, m)
        out[program] = (len(runs), count, zero, best)
    return out


def main():
    paths = [T.ARRIVAL] + sorted(p for p in T.ROUTE.glob('a01_*') if (p / 'eeMemory.bin').exists())
    total = {p: [0, 0, 0, None] for p in T.SHAPE}
    for path in paths:
        try:
            res = scan(path)
        except Exception as e:  # a capture without a page of that program
            print(f'{path.name}: skipped ({type(e).__name__})')
            continue
        for p, (runs, count, zero, best) in res.items():
            t = total[p]
            t[0] += runs; t[1] += count; t[2] += zero
            if best is not None:
                t[3] = best if t[3] is None else min(t[3], best)
    names = {T.FLOOR: 'floor', T.RIPPLE: 'ripple'}
    for p, (runs, count, zero, best) in total.items():
        print(f'{names[p]}: {len(paths)} captures, {runs} runs, {count} vertices, '
              f'zero operands {zero}, smallest |d| {best}')


main()
