#!/usr/bin/env python3
"""heightmap.py - floor heights from exported collision, for route scouting (REFERENCE COPY, whole).

Origin: <decomp>/tools/guided_run/heightmap.py @ 61be81f3
Status: reference
Adapt: load() reads the source project's own collision container ("EMCL" v1: a header, vertices,
       polygons with a plane, a vertex ring and an attribute byte) or a live grid section through
       that project's export_collision.decode_grid; write a load() for your collision export that
       returns [(plane (nx, ny, nz, d), ring [(x, y, z), ...], attribute)]. floors(), at(), the ASCII
       map, wall_set() and grid_path() work on that list as they are. Not run after copying.
What was removed: nothing.

Original docstring: floor heights of a port EMCL (tools/export_collision.py's container) for
route scouting: every polygon facing up (normal y > 0.5) rasterised on an x/z grid.

  python3 tools/guided_run/heightmap.py ../extermination-port/assets/area02/sub0/area02.emcl \
      --box 280,20,440,110 --step 4 [--below 30]   # ASCII map: the highest floor per cell
  python3 tools/guided_run/heightmap.py EMCL --at 316,96.4      # every floor over a point

Reads only the port's own exported assets (generated locally from the user's disc; never
committed). Prints heights, no geometry dump. Source: export_collision.py's EMCL v1 layout.
"""
from __future__ import annotations

import argparse
import struct


def load(path):
    b = open(path, 'rb').read()
    if b[:4] != b'EMCL':
        # a live grid section copied from RAM (scouts.g18_grid's grid.bin: the header at offset 0)
        import sys
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from export_collision import decode_grid
        verts, gpolys = decode_grid(b, 0)
        return [(plane, [verts[i] for i in idxs], attr) for plane, idxs, _ens, attr in gpolys]
    magic, _ver, nv, npoly, nidx, _flags = struct.unpack_from('<4sIIIII', b, 0)
    o = 0x30
    verts = [struct.unpack_from('<3f', b, o + 12 * i) for i in range(nv)]
    o += 12 * nv
    polys = []
    for i in range(npoly):
        nx, ny, nz, d, first, vc, pset, attr, cls = struct.unpack_from('<4fIBBBB', b, o + 24 * i)
        polys.append(((nx, ny, nz, d), first, vc, attr))
    o += 24 * npoly
    idx = struct.unpack_from(f'<{nidx}H', b, o)
    out = []
    for (n, first, vc, attr) in polys:
        ring = [verts[idx[first + k]] for k in range(vc)]
        out.append((n, ring, attr))
    return out


def floors(polys):
    for n, ring, attr in polys:
        if n[1] > 0.5 and len(ring) >= 3:
            yield n, ring, attr


def inside(ring, x, z):
    c = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, zi = ring[i][0], ring[i][2]
        xj, zj = ring[j][0], ring[j][2]
        if (zi > z) != (zj > z) and x < (xj - xi) * (z - zi) / ((zj - zi) or 1e-9) + xi:
            c = not c
        j = i
    return c


def y_at(n, ring, x, z):
    # the plane through the ring (sign of d not assumed: use a vertex)
    vx, vy, vz = ring[0]
    return vy - (n[0] * (x - vx) + n[2] * (z - vz)) / n[1]


def at(polys, x, z):
    return sorted((round(y_at(n, r, x, z), 2), a) for n, r, a in floors(polys) if inside(r, x, z))


def wall_set(polys, x0, z0, step, w0, w1):
    cells = set()
    for n, r, _attr in polys:
        if abs(n[1]) >= 0.3 or len(r) < 3:
            continue
        ys = [p[1] for p in r]
        if max(ys) < w0 or min(ys) > w1:
            continue
        for i in range(len(r)):
            (ax, _ay, az), (bx, _by, bz) = r[i], r[(i + 1) % len(r)]
            steps = int(max(abs(bx - ax), abs(bz - az)) / (step / 3)) + 1
            for k in range(steps + 1):
                px, pz = ax + (bx - ax) * k / steps, az + (bz - az) * k / steps
                cells.add((round((px - x0) / step), round((pz - z0) / step)))
    return cells


def grid_path(polys, a):
    """BFS on the --box grid from the path's start to its end: a cell is open when a floor within
    1.5 of the start's floor covers it and neither it nor a neighbour is a --walls cell. The
    waypoints are the path's turns (scouting leads, not evidence: live boxes are not in the EMCL)."""
    from collections import deque
    bx0, bz0, bx1, bz1 = (float(v) for v in a.box.split(','))
    sx, sz, tx, tz = (float(v) for v in a.path.split(','))
    st = a.step
    w0, w1 = (float(v) for v in (a.walls or '-1e9,1e9').split(','))
    walls = wall_set(polys, bx0, bz0, st, w0, w1)
    fy = max((y for y, _a in at(polys, sx, sz) if y <= a.below), default=None)
    if fy is None:
        return 'no floor at the start'
    nx, nz = int((bx1 - bx0) / st) + 1, int((bz1 - bz0) / st) + 1
    fl = [(n, r, min(p[0] for p in r), max(p[0] for p in r), min(p[2] for p in r), max(p[2] for p in r))
          for n, r, _attr in floors(polys)]

    def heights(i, j):
        x, z = bx0 + i * st, bz0 + j * st
        return [y_at(n, r, x, z) for n, r, ax0, ax1, az0, az1 in fl
                if ax0 <= x <= ax1 and az0 <= z <= az1 and inside(r, x, z) and y_at(n, r, x, z) <= a.below]
    hy = {}

    def open_(i, j, frm=None):
        if any((i + di, j + dj) in walls for di in (-1, 0, 1) for dj in (-1, 0, 1)):
            return False
        ys = heights(i, j)
        if not a.slope:
            return any(abs(y - fy) <= 1.5 for y in ys)
        ref = hy.get(frm, fy)
        ok = [y for y in ys if abs(y - ref) <= a.slope]
        if ok:
            hy[(i, j)] = min(ok, key=lambda y: abs(y - ref))
        return bool(ok)
    s = (round((sx - bx0) / st), round((sz - bz0) / st))
    t = (round((tx - bx0) / st), round((tz - bz0) / st))
    prev, q, cache = {s: None}, deque([s]), {}
    while q:
        c = q.popleft()
        if c == t:
            break
        for d in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            n_ = (c[0] + d[0], c[1] + d[1])
            if n_ in prev or not (0 <= n_[0] < nx and 0 <= n_[1] < nz):
                continue
            if a.slope:
                if not (open_(*n_, frm=c) or n_ == t):
                    continue
            elif n_ not in cache:
                cache[n_] = open_(*n_) or n_ == t
            if a.slope or cache[n_]:
                prev[n_] = c
                q.append(n_)
    if t not in prev:
        return f'no path (floor {fy:.1f}, {len(prev)} cells reached)'
    cells, c = [], t
    while c is not None:
        cells.append(c)
        c = prev[c]
    cells.reverse()
    pts = [cells[0]] + [cells[k] for k in range(1, len(cells) - 1)
                        if (cells[k][0] - cells[k - 1][0], cells[k][1] - cells[k - 1][1])
                        != (cells[k + 1][0] - cells[k][0], cells[k + 1][1] - cells[k][1])] + [cells[-1]]
    return ' '.join(f'({bx0 + i * st:.1f}, {bz0 + j * st:.1f}' + (f', y {hy[(i, j)]:.1f})' if (i, j) in hy else ')')
                    for i, j in pts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('emcl')
    ap.add_argument('--box', help='x0,z0,x1,z1')
    ap.add_argument('--step', type=float, default=4.0)
    ap.add_argument('--below', type=float, default=1e9, help='ignore floors above this y (ceilings, upper levels)')
    ap.add_argument('--at', help='x,z')
    ap.add_argument('--walls', help='y0,y1: mark cells crossed by a wall (normal y < 0.3) spanning that band as #')
    ap.add_argument('--slope', type=float, default=0.0,
                    help='with --path: follow floors whose height changes at most this much per cell (slopes)')
    ap.add_argument('--path', help='x0,z0,x1,z1: a grid walk (BFS inside --box at --step) on floors within 1.5 of the '
                                   'start\'s floor, avoiding --walls cells and their neighbours; prints waypoints')
    a = ap.parse_args()
    polys = load(a.emcl)
    if a.path:
        print(grid_path(polys, a))
        return
    if a.at:
        x, z = (float(v) for v in a.at.split(','))
        print(at(polys, x, z))
        return
    x0, z0, x1, z1 = (float(v) for v in a.box.split(','))
    fl = [(n, r, attr, min(p[0] for p in r), max(p[0] for p in r), min(p[2] for p in r), max(p[2] for p in r))
          for n, r, attr in floors(polys)]
    wall_cells = set()
    if a.walls:
        w0, w1 = (float(v) for v in a.walls.split(','))
        for n, r, _attr in polys:
            if abs(n[1]) >= 0.3 or len(r) < 3:
                continue
            ys = [p[1] for p in r]
            if max(ys) < w0 or min(ys) > w1:
                continue
            for i in range(len(r)):
                (ax, _ay, az), (bx, _by, bz) = r[i], r[(i + 1) % len(r)]
                steps = int(max(abs(bx - ax), abs(bz - az)) / (a.step / 3)) + 1
                for k in range(steps + 1):
                    px, pz = ax + (bx - ax) * k / steps, az + (bz - az) * k / steps
                    wall_cells.add((round((px - x0) / a.step), round((pz - z0) / a.step)))
    z = z1
    print('z \\ x ' + ' '.join(f'{x0 + i * a.step:>4.0f}' for i in range(int((x1 - x0) / a.step) + 1)))
    while z >= z0:
        cells = []
        x = x0
        while x <= x1 + 1e-6:
            ys = [y_at(n, r, x, z) for n, r, _at, ax0, ax1, az0, az1 in fl
                  if ax0 <= x <= ax1 and az0 <= z <= az1 and inside(r, x, z)]
            ys = [y for y in ys if y <= a.below]
            if (round((x - x0) / a.step), round((z - z0) / a.step)) in wall_cells:
                cells.append('   #')
            else:
                cells.append(f'{max(ys):>4.0f}' if ys else '   .')
            x += a.step
        print(f'{z:>6.0f} ' + ' '.join(cells))
        z -= a.step


if __name__ == '__main__':
    main()
