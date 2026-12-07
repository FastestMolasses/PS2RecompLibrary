#!/usr/bin/env python3
# Origin: extermination-port/tools/test_ee_float_model.py @ 6f123884
# Status: needs-config
# Adapt: needs the recorded vectors (eefloat_paths.vectors_dir); add your own block checks to check_blocks.
"""Check ee_float_model.py against the recorded ORIGINAL results.

The vectors were recorded by single-stepping instruction instances of the
original boot ELF in PCSX2 under the user's saved configuration
(knowledge/ps2/ee_float_model.md). They are machine-derived and live in the
project's ignored vectors folder (eefloat_paths.vectors_dir); a missing recording
is a hard failure, never a skip.

It also re-checks free-running (block-compiled, not single-stepped) runs of an
original routine recorded the same way (blockcheck.json): the SDK's matrix *
vector leaf (Extermination 001026A0: one accumulator product, two accumulator
multiply-adds and a final multiply-add). The source project also checked a
straight COP1 block of a second routine; write the equivalent for your game in
check_blocks (measure/blockcheck.py records it).

Default: every op's boundary vectors (any Inf/NaN/denormal/zero operand or
result, every overflow/underflow) plus a fixed-seed sample of the rest.
EM_TEST_FULL=1: every recorded vector.
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ee_float_model as model  # noqa: E402
from reference_mode import banner, part, select  # noqa: E402


def _boundary(rec) -> bool:
    words = []
    for key in ('fs', 'ft', 'acc', 'fd'):
        if isinstance(rec.get(key), int):
            words.append(rec[key])
    for key in ('vs', 'vt', 'acc_in', 'vd', 'acc'):
        if isinstance(rec.get(key), list):
            words.extend(rec[key])
    for key in ('q_in', 'q'):
        if isinstance(rec.get(key), int):
            words.append(rec[key])
    return any(((w >> 23) & 0xFF) in (0, 0xFF) or (w & 0x7FFFFFFF) == 0x7F7FFFFF for w in words)


def apply_matrix(mat, vec):
    """Matrix * vector: ACC = c0*v.x; ACC += c1*v.y; ACC += c2*v.z; out = ACC + c3*v.w."""
    col = [mat[0:4], mat[4:8], mat[8:12], mat[12:16]]
    acc = [model.vu_lane('vmulabc', 15, 0, col[0][k], vec[0]) for k in range(4)]
    acc = [model.vu_lane('vmaddabc', 15, 1, col[1][k], vec[1], acc[k]) for k in range(4)]
    acc = [model.vu_lane('vmaddabc', 15, 2, col[2][k], vec[2], acc[k]) for k in range(4)]
    return [model.vu_lane('vmaddbc', 15, 3, col[3][k], vec[3], acc[k]) for k in range(4)]


def check_blocks(failures) -> int:
    path = model.VECTORS.parent / 'blockcheck.json'
    if not path.exists():
        raise SystemExit(f'missing {path} (record it with measure/blockcheck.py)')
    runs = json.loads(path.read_text())
    count = 0
    for rec in select(runs['vu_apply_matrix'], 60, seed=0x1026A0):
        if apply_matrix(rec['M'], rec['v']) != rec['out']:
            failures.append(('matrix * vector', rec, apply_matrix(rec['M'], rec['v'])))
        count += 1
    # A second block (a straight COP1 sequence) belongs here: recompute it with
    # model.ee_* in program order and compare with the recorded registers.
    return count


def main() -> int:
    start = time.monotonic()
    recs = model.load_vectors()
    by_op = {}
    for rec in recs:
        by_op.setdefault(rec['op'], []).append(rec)
    ran = 0
    failures = []
    for op, group in sorted(by_op.items()):
        chosen = select(group, 400, seed=len(op) * 7919 + len(group),
                        keep=lambda _i, rec: _boundary(rec))
        for rec in chosen:
            want, got = model.measured(rec), model.predict(rec)
            if want != got:
                failures.append((op, rec, got))
        ran += len(chosen)
    blocks = check_blocks(failures)
    banner(part(ran, len(recs), 'recorded emulator vectors'),
           f'{len(by_op)} instructions', f'{blocks} free-running block runs')
    for op, rec, got in failures[:20]:
        print('MISMATCH', op, rec, 'model', got)
    elapsed = time.monotonic() - start
    if failures:
        print(f'FAIL: {len(failures)} vectors differ from the recorded original ({elapsed:.1f}s)')
        return 1
    print(f'PASS: ee_float_model matches every checked original result ({elapsed:.1f}s)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
