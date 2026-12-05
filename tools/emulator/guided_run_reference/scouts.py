"""scouts.py - hidden scouting scripts of the guided run (REFERENCE COPY, stripped).

Origin: <decomp>/tools/guided_run/scouts.py @ 61be81f3
Status: reference
Adapt: write your own scouts; keep the shape FN(r, res, args), the checkpoint-search pattern
       (g17_search, g86_search, g18_jumps) and the generic probes (survey, g17_run, g17_items,
       g18_watch, track / stepping, try_climb). Not run after stripping (py_compile and a name
       check only).

A scout answers one question about the game before a take is recorded: what is in this room,
can this ledge be climbed, which wait gets past this patrol, which press line makes this
jump. The recorder runs it as `record_guided_run.py scout NAME --state S --script FN
[--arg TEXT]`: FN(r, res, args) gets a threats.GuidedRoute on a hidden session started from
one of the project's own states (a kept take's end, a recorded beat, an earlier scout's
saved end) and fills `res` with what it found; the recorder adds the player's vitals, the
monitor's statistics and last 300 events and every 15th row, and writes result.json. Scratch
only: the output folder is deleted once its findings are written into the run plan.
Sources: the project's own route beats (route_capture), its code reads, and what these
scouts measure ("new").

Patterns kept here:
  - survey / g17_items / g18_watch / track: read the actor pool and the player, log on
    change or every N ticks, never act. The first scout of any new room.
  - g17_run: play named segments.beats from the state, exactly as a take would, with the
    traceback kept: a rehearsal of a beat before it is put in a take.
  - try_climb / jump_dir / g18_jumps: one physical question, a small grid of candidates,
    each tried from the same emulator checkpoint, the outcome logged per candidate.
  - g20_paths / g22_search: a grid given on the command line (paths, waits), every outcome
    recorded, no early stop: the data a decision is made from.
  - g17_search / g86_search: a search over one integer (a wait) of a segments constant,
    each try from the same checkpoint; a try fails on any health loss or exception; the
    first clean value is res['found']. After every checkpoint restore the route's row list is
    cut back, one fresh row is read (g15_refresh), and the monitor's tick, last snapshot,
    near set, cooldowns and events are put back, so the Python side matches the machine.
  - args.arg is free text per scout ('step,count', 'a,b|guard1,guard2', ...): a scout is
    re-run with other numbers without editing code.

What was removed (source: 11,259 lines, 307 functions, 46 constants):
  - about 290 scouts and their helpers, written for one question each: room and pool
    surveys per area, door / ladder / duct probes, jump and ledge grids, patrol-wait searches,
    four boss-fight controllers with per-decision checkpoint searches (the decision list a
    search finds becomes a fixed plan constant in segments.py), aim solvers, a mounted-gun
    controller, and small op languages for multi-step probes ('walk', 'idle:n',
    'save:name' / 'load:name' of emulator checkpoints, ...);
  - their path and candidate tables.
"""
from __future__ import annotations

import json
import math

import route_capture as rc
from threats import POLICY


def actors(r) -> list:
    sn = r.monitor.read()
    return [dict(slot=s, what=POLICY[b][0], beh=hex(b), hp=h, pos=[round(v, 1) for v in p],
                 d=round(math.dist((p[0], p[2]), (sn.pos[0], sn.pos[2])), 1)) for s, b, h, p in sn.actors]


def where(r) -> dict:
    row = r.rows[-1]
    return dict(f=row['f'], pos=[round(v, 2) for v in row['pos']], m=row['m1F0'], hp=row.get('hp'),
                area=row.get('area4', row.get('area')))


def survey(r, res, args) -> None:
    """The actors and the player where the state stands, then N idle ticks (monitor on)."""
    rc.use_sixteenth_sampler(r)
    res['actors0'] = actors(r)
    res['at0'] = where(r)
    with r.guarded():
        r.idle(int(args.arg or 300))
    res['actors1'] = actors(r)
    res['at1'] = where(r)


def try_climb(r, yaw: float, push: int = 40) -> dict:
    """Push along body yaw `yaw` for `push` ticks, face it, Cross (twice at most): a
    ledge grab (action 8 / 0x10) is followed to its end. Reports the height change."""
    y0 = r.rows[-1]['pos'][1]
    px, _py, pz = r.rows[-1]['pos']
    tx, tz = px + 60 * math.sin(yaw), pz + 60 * math.cos(yaw)
    for _ in range(push):
        r.stick_toward(tx, tz, 0.5)
        r.step(1)
    r.set_pad(0)
    r.step(4)
    grabbed = False
    for _ in range(2):
        r.press('CROSS', 2)
        for _ in range(30):
            r.step(1)
            if r.rows[-1]['m1F0'] in (8, 0x10, 0x11):
                grabbed = True
                break
        if grabbed:
            break
    if grabbed:
        for _ in range(300):
            if r.rows[-1]['m1F0'] == 0x10:      # hanging: the stick toward the wall pulls up
                r.stick_toward(tx, tz, 1.0)
            r.step(1)
            if r.rows[-1]['m1F0'] not in (8, 0x10, 0x11):
                break
        r.set_pad(0)
        r.idle(20)
    return dict(yaw=round(yaw, 2), grabbed=grabbed, y0=y0, at=where(r))


def track(r, res, key: str, beh=(0x147390, 0x13D2D0), every: int = 30):
    """Log the actors of `beh` (default: gunners, leapers) every `every` ticks into res[key]
    while the caller steps: returns a step hook to call once a tick."""
    log = res.setdefault(key, [])
    n = [0]

    def hook():
        n[0] += 1
        if n[0] % every == 0:
            sn = r.monitor.read()
            log.append(dict(f=r.rows[-1]['f'], me=[round(v, 1) for v in sn.pos], hp=sn.hp,
                            a=[(s_, hex(b)[2:5], h, [round(p[0]), round(p[1]), round(p[2])])
                               for s_, b, h, p in sn.actors if b in beh]))
    return hook


def stepping(r, res, key='tracks'):
    """Wrap r.step with track(): returns the original step (restore it after)."""
    hook = track(r, res, key)
    orig = r.step

    def step(n=1):
        out = None
        for _ in range(n):
            out = orig(1)
            hook()
        return out
    r.step = step
    return orig


def jump_dir(r, res, key: str, sx: float, sz: float, yaw: float, press, tx: float, tz: float) -> dict:
    """jump_south in any direction: from (sx, sz) face `yaw`, run toward (tx, tz), press Cross when
    press(row) holds; the stick held through the jump and a hang's pull-up, released at landing."""
    log = []
    with r.calm():
        rc.sixteenth_run(r, [(sx, sz)], tol=0.6, limit=200, soft=True)
        r.set_pad(0)
        rc.a13_settle(r, 3)
        rc.a13_face(r, yaw, tol=0.05)
        start = where(r)
        run = []
        for _ in range(200):
            if press(r.rows[-1]):
                break
            r.stick_toward(tx, tz, 1.0)
            row = r.step(1)
            run.append((row['f'], [round(v, 2) for v in row['pos']], hex(row['m1F0']), row.get('p5'),
                        r.s.read(rc.PLAYER + 0x25C, 4).hex()))     # +0x25C byte 0: the gait tier (3 = run)
        res[key + '_run'] = run[::4] + run[-3:]
        pressed = where(r)
        r.set_pad(rc.PAD['CROSS'], r.pad_state[1], r.pad_state[2])
        r.step(2)
        r.set_pad(0, r.pad_state[1], r.pad_state[2])
        for _ in range(400):
            row = r.rows[-1]
            m = row['m1F0']
            log.append((row['f'], [round(v, 2) for v in row['pos']], hex(m)))
            if m == 0x0F or (len(log) > 20 and rc.in_control(row) and m not in (0x0C, 8, 0x10, 0x11)):
                r.set_pad(0)
            else:
                r.stick_toward(tx, tz, 1.0)
            if len(log) > 30 and rc.in_control(row) and m == 0 and row['clip'] == 0:
                break
            r.step(1)
        r.set_pad(0)
        r.idle(10)
    out = dict(start=start, pressed=pressed, log=log[::3] + [log[-1]] if log else [], at=where(r))
    res[key] = out
    return out


# -- checkpoint searches --------------------------------------------------------------------


def g15_refresh(r) -> None:
    """After a checkpoint restore: one fresh row (the controller reads rows[-1])."""
    r.rows.append(dict(r.now(), f=r.frame_index))


def g17_run(r, res, args) -> None:
    """GUIDED-17: g16_run with the traceback kept (arg 'a,b,..[|guard1,guard2]')."""
    import traceback
    import segments
    names, _, guard = (args.arg or '').partition('|')

    class _Seg:
        attempt = 0
    res['at0'] = where(r)
    try:
        segments.beats(tuple(names.split(',')), guard=set(guard.split(',')) if guard else {'rock'})(_Seg, r, {'target': ''})
    except Exception as exc:  # noqa: BLE001
        res['err'] = str(exc)[:400]
        res['tb'] = traceback.format_exc()[-2500:]
    res['end'] = where(r)
    sn = r.monitor.read()
    res['hp_inf'] = (sn.hp, sn.inf)
    res['tags'] = r.s.read(0x810C64, 0x60)[0x2E]
    res['events'] = r.monitor.events[-30:]


def g17_items(r, res, args) -> None:
    """GUIDED-17: every pickup record (0015AFA0 / 0015B030 / 00219550) of the area with its type (+0x2E),
    take family (+3), position, state; the live pool's other records within 3000 (creatures)."""
    import struct
    rc.use_sixteenth_sampler(r)
    res['at0'] = where(r)
    items, other = [], []
    for i in range(0x100):
        b = r.s.read(0x7A5640 + i * 0x2F0, 0x2F0)
        if not b[0]:
            continue
        beh = struct.unpack_from('<I', b, 0x10)[0]
        x, y, z = struct.unpack_from('<3f', b, 0xB0)
        rec = dict(slot=i, beh=hex(beh), pos=[round(x, 1), round(y, 1), round(z, 1)], st=[b[0], b[2], b[4], b[5], b[8], b[0xB]])
        if beh in (0x15AFA0, 0x15B030, 0x219550):
            rec.update(type=hex(b[0x2E]), fam=b[3], b9a=b[0x9A])
            items.append(rec)
        else:
            rec['hp'] = struct.unpack_from('<h', b, 0x34)[0]
            other.append(rec)
    res['items'] = items
    res['other'] = other


# Extermination example: the wait of segments.g41_plane, searched from one checkpoint.
def g17_search(r, res, args) -> None:
    """GUIDED-17: from g[6] (g17_t14's end): segments.g41_plane after a wait of 0, step, 2 step, ... (arg
    'step,count'), each from a fork checkpoint; a try fails on any health loss or an error. The first clean wait wins."""
    import segments
    parts = (args.arg or '60,10').split(',')
    step, count = int(parts[0]), int(parts[1])
    args.state_need = parts[2] if len(parts) > 2 else 'clean'
    cli = r.s._client
    mon = r.monitor
    rc.use_sixteenth_sampler(r, owners=rc.A14_OWNERS)
    rc.a13_settle(r, 3)
    cli.call('checkpoint_save', name='g17s', timeout=60)
    ms = (mon.tick, mon.last, dict(mon.near), dict(mon.cool), list(mon.events))
    n0 = len(r.rows)
    tries = res.setdefault('tries', [])
    for k in range(count):
        wait = k * step
        cli.call('checkpoint_restore', name='g17s', timeout=60)
        del r.rows[n0:]
        g15_refresh(r)
        mon.tick, mon.last, mon.near, mon.cool, mon.events = ms[0], ms[1], dict(ms[2]), dict(ms[3]), list(ms[4])
        hp0 = mon.read().hp
        err = None
        class _Seg:
            attempt = 0
        segments.G41_WAIT = wait
        try:
            segments.beats(('_g41_plane',), guard={'rock'})(_Seg, r, {'target': ''})
        except Exception as exc:  # noqa: BLE001
            err = str(exc)[:160]
        sn = mon.read()
        hits = [e for e in mon.events[len(ms[4]):] if e['kind'] == 'hit']
        tries.append(dict(wait=wait, err=err, hp=sn.hp, inf=sn.inf, hits=len(hits), end=where(r),
                          ridge=[e for e in mon.events[len(ms[4]):] if e['kind'] == 'ridge'][-3:]))
        tries[-1]['events'] = [e for e in mon.events[len(ms[4]):] if e['kind'] in ('hull', 'cabin', 'ramp', 'hit')][:12]
        if err is None and (not hits and sn.hp >= hp0 or args.state_need == 'area' and sn.hp > 40):
            res['found'] = wait
            break


def g17_s28(r, res, args) -> None:
    """GUIDED-17: S28's beats from g39's end exactly as the take plays them (guard rock), with segments.G41_SEARCH =
    (step, count) from arg 'step,count': the checkpoint search for the plane's wait."""
    import segments
    step, count = (int(v) for v in (args.arg or '40,10').split(','))
    segments.G41_SEARCH = (step, count)
    args.arg = '_g41_plateau,_g41_plane|rock'
    g17_run(r, res, args)
    res['search'] = [e for e in r.monitor.events if e['kind'] in ('g41-try', 'g41-found')]


# Extermination example: the live collision grid copied to the scout folder for heightmap.py
# (scratch, derived from the disc: never committed).
def g18_grid(r, res, args) -> None:
    """GUIDED-18: the live area's grid collision section (world-section directory [0] at 0x28A598) copied to
    the scout folder as grid.bin (scratch; export_collision.py reads it: the header is at offset 0), plus
    every pickup and creature of the pool (g17_items)."""
    import struct
    base = struct.unpack('<I', r.s.read(0x28A598, 4))[0]
    hb = r.s.read(base, 0x28)
    h = struct.unpack_from('<9I', hb)
    n = struct.unpack_from('<h', hb, 0x24)[0]
    end = (max(h[0] + 12 * h[1], h[8] + 64 * n, h[4] + 2 * h[5], h[6] + 24 * n) + 64 + 3) & ~3
    blob = b''.join(r.s.read(base + o, min(0x8000, end - o)) for o in range(0, end, 0x8000))
    from pathlib import Path
    out = Path(__file__).resolve().parents[3] / 'build/guided_scout' / args.name   # [reference copy: parents[2] in the source layout]
    res['grid'] = dict(base=hex(base), size=len(blob), nodes=n)
    (out / 'grid.bin').write_bytes(blob)
    g17_items(r, res, args)


def g18_watch(r, res, args) -> None:
    """GUIDED-18: N idle ticks (arg 'N[,x,z]': then a stick toward (x, z)), m1F0 / clip / spad logged on change."""
    rc.use_sixteenth_sampler(r)
    parts = (args.arg or '300').split(',')
    n = int(parts[0])
    log = res.setdefault('log', [])
    last = None
    with r.calm():
        for k in range(n):
            if len(parts) == 3:
                r.stick_toward(float(parts[1]), float(parts[2]), 1.0)
            row = r.step(1)
            key = (row['m1F0'], row['clip'], row['spad'], row['ui'])
            if key != last:
                log.append((k, [round(v, 1) for v in row['pos']], hex(row['m1F0']), row['clip'], row['spad'], row['ui']))
                last = key
        r.set_pad(0)
    res['end'] = where(r)


# Extermination example: a small grid of jump candidates, each from the same checkpoint.
G18_JUMPS = [
    # (sx, sz, tx, tz, press when z <=)
    (452.0, 233.0, 452.0, 175.0, 213.5),
    (406.0, 233.0, 455.0, 180.0, 213.5),
    (420.0, 218.0, 460.0, 178.0, 213.5),
    (452.0, 233.0, 452.0, 175.0, 211.5),
]


def g18_jumps(r, res, args) -> None:
    """GUIDED-18: from the south deck, each G18_JUMPS candidate from one fork checkpoint (jump_dir), the landing
    logged (arg: indices 'a,b,..' or all)."""
    rc.use_sixteenth_sampler(r)
    cli, mon = r.s._client, r.monitor
    cli.call('checkpoint_save', name='g18j', timeout=60)
    n0 = len(r.rows)
    idx = [int(v) for v in args.arg.split(',')] if args.arg else range(len(G18_JUMPS))
    out = res.setdefault('jumps', [])
    first = True
    for i in idx:
        cli.call('checkpoint_restore', name='g18j', timeout=60)
        del r.rows[n0:]
        g15_refresh(r)
        first = False
        sx, sz, tx, tz, pz = G18_JUMPS[i]
        err = None
        try:
            rc.a04_go(r, [(sx, sz)], tol=1.0, limit=300)
            o = jump_dir(r, {}, 'j', sx, sz, math.atan2(tx - sx, tz - sz), lambda row: row['pos'][2] <= pz, tx, tz)
        except Exception as exc:  # noqa: BLE001
            err = str(exc)[:200]
            o = {}
        out.append(dict(i=i, err=err, start=o.get('start'), pressed=o.get('pressed'), at=where(r),
                        hp=mon.read().hp))


def _g19_vit(r, tag: str) -> dict:
    sn = r.monitor.read()
    return dict(at=tag, hp=sn.hp, inf=sn.inf, pos=[round(v, 1) for v in sn.pos])


# A path grid from the command line: run some beats, walk to a point, save a checkpoint, then walk
# each ';'-separated variant from it and log where every step ended.
def g20_paths(r, res, args) -> None:
    """GUIDED-20: run segment beats (arg 'beat,beat|...'), then the walk 'x:z,...' (before the first ';'), a fork
    checkpoint, then each variant (';'): points 'x:z' walked in turn (a04_go, tol 1.5, 300 ticks each; 'U' = one
    Cross where the player stands, 'Fyaw' = face yaw), with where each point ended and the live actors within 60."""
    import segments
    rc.use_sixteenth_sampler(r, owners=getattr(rc, 'A14_OWNERS', None))
    beats, _, rest = (args.arg or '').partition('|')
    for b in [b for b in beats.split(',') if b]:
        segments.EXTRA_BEATS[b](r)
        res.setdefault('beats', []).append(_g19_vit(r, b))
    walk, *variants = rest.split(';')
    for pt in [p for p in walk.split(',') if p]:
        x, z = (float(v) for v in pt.split(':'))
        how = rc.a04_go(r, [(x, z)], tol=1.5, limit=300)
        res.setdefault('walk', []).append(dict(to=pt, how=how, at=_g19_vit(r, pt)))
    sn = r.monitor.read()
    res['actors'] = [dict(slot=s, beh=hex(b), hp=h, pos=[round(v, 1) for v in p],
                          d=round(math.dist((p[0], p[2]), (sn.pos[0], sn.pos[2])), 1))
                     for s, b, h, p in sn.actors if math.dist((p[0], p[2]), (sn.pos[0], sn.pos[2])) < 60]
    cli, mon = r.s._client, r.monitor
    cli.call('checkpoint_save', name='g20p', timeout=60)
    ms = (mon.tick, mon.last, dict(mon.near), dict(mon.cool), len(mon.events))
    n0 = len(r.rows)
    out = res.setdefault('variants', [])
    for k, var in enumerate(variants):
        cli.call('checkpoint_restore', name='g20p', timeout=60)
        del r.rows[n0:]
        g15_refresh(r)
        mon.tick, mon.last, mon.near, mon.cool = ms[0], ms[1], dict(ms[2]), dict(ms[3])
        rec = dict(var=var, steps=[])
        try:
            for pt in var.split(','):
                if pt == 'U':
                    r.press('CROSS', 2)
                    r.step(60)
                elif pt.startswith('F'):
                    with r.calm():
                        r.set_pad(0)
                        r.step(3)
                        rc.a13_face(r, float(pt[1:]), tol=0.1)
                else:
                    x, z = (float(v) for v in pt.split(':'))
                    how = rc.a04_go(r, [(x, z)], tol=1.5, limit=300)
                    rec['steps'].append(dict(to=pt, how=how))
                rec['steps'].append(where(r))
        except Exception as exc:  # noqa: BLE001
            rec['err'] = str(exc)[:200]
        out.append(rec)


# Extermination example: a grid of waits where every outcome is recorded (no early stop).
G22_TO_HULL = [(702.0, 930.0), (696.0, 900.0), (705.0, 880.0), (716.0, 868.0)]


def g22_search(r, res, args) -> None:
    """GUIDED-22: from g42's end, a fork checkpoint, then for each wait (arg 'w,w,...'; default 0..600 by 50):
    the wait and g41_go along G22_TO_HULL into AREA18; the hits, the vitals and the beasts' places at the start."""
    import segments
    rc.use_sixteenth_sampler(r, owners=rc.A14_OWNERS)
    rc.a13_settle(r, 3)
    sn = r.monitor.read()
    res['beasts'] = [(s, hex(b), h, [round(v) for v in p]) for s, b, h, p in sn.actors
                     if h > 0 and math.dist((p[0], p[2]), (sn.pos[0], sn.pos[2])) < 200]
    cli, mon = r.s._client, r.monitor
    cli.call('checkpoint_save', name='g22', timeout=60)
    ms = (mon.tick, mon.last, dict(mon.near), dict(mon.cool), len(mon.events))
    n0 = len(r.rows)
    waits = [int(v) for v in (args.arg or ','.join(str(v) for v in range(0, 601, 50))).split(',')]
    out = res.setdefault('waits', [])
    for wait in waits:
        cli.call('checkpoint_restore', name='g22', timeout=60)
        del r.rows[n0:]
        g15_refresh(r)
        mon.tick, mon.last, mon.near, mon.cool = ms[0], ms[1], dict(ms[2]), dict(ms[3])
        n_ev = len(mon.events)
        rec = dict(wait=wait)
        try:
            segments.g41_go(r, wait, G22_TO_HULL)
        except Exception as exc:  # noqa: BLE001
            rec['err'] = str(exc)[:120]
        rec['end'] = _g19_vit(r, 'end')
        rec['area'] = r.rows[-1]['area4']
        rec['ticks'] = len(r.rows) - n0
        rec['bad'] = [(e['kind'], e.get('t'), e.get('lost'), e.get('at')) for e in mon.events[n_ev:] if e['kind'] in ('hit', 'infected')]
        out.append(rec)
        if not rec['bad'] and 'err' not in rec and rec['area'][:2] == '12':
            break


# The generic form: any segments wait constant, any beats, any guard set, from the command line.
def g86_search(r, res, args) -> None:
    """GUIDED-64: a checkpoint search of a segments wait constant (arg 'VAR,step,count,first,beat1,beat2..|guards'):
    for wait = first, first + step, ... set segments.VAR = wait - 2 (two pad-released ticks come before the
    checkpoint, so `wait` counts from the state's start; first >= 2), run the beats from one fork checkpoint; a try fails on any
    health loss or an error; every try is logged and the first clean wait is res['found'] (the search goes on to
    `count` tries only with a trailing '+' on the guards part)."""
    import segments
    spec, _, guard = (args.arg or '').partition('|')
    allt = guard.endswith('+')
    guard = guard.rstrip('+')
    parts = spec.split(',')
    var, step, count, first = parts[0], int(parts[1]), int(parts[2]), int(parts[3])
    names = tuple(parts[4:])
    cli = r.s._client
    mon = r.monitor
    rc.use_sixteenth_sampler(r)
    r.set_pad(0)                 # a restore puts the checkpoint's controller back: hold nothing across it
    r.step(2)                    # so a try's wait w is w - 2 ticks of the wait beat after these two
    cli.call('checkpoint_save', name='g86s', timeout=60)
    ms = (mon.tick, mon.last, dict(mon.near), dict(mon.cool), list(mon.events))
    n0 = len(r.rows)
    tries = res.setdefault('tries', [])
    for k in range(count):
        wait = first + k * step
        cli.call('checkpoint_restore', name='g86s', timeout=60)
        r.s.pad(0)               # the restore's controller is the state's carried hold: resend the released pad
        del r.rows[n0:]
        g15_refresh(r)
        mon.tick, mon.last, mon.near, mon.cool, mon.events = ms[0], ms[1], dict(ms[2]), dict(ms[3]), list(ms[4])
        hp0 = mon.read().hp
        err = None

        class _Seg:
            attempt = 0
        setattr(segments, var, max(0, wait - 2))
        try:
            segments.beats(names, guard=set(guard.split(',')) if guard else {'rock'})(_Seg, r, {'target': ''})
        except Exception as exc:  # noqa: BLE001
            err = str(exc)[:160]
        sn = mon.read()
        hits = [e for e in mon.events[len(ms[4]):] if e['kind'] == 'hit']
        tries.append(dict(wait=wait, err=err, hp=sn.hp, inf=sn.inf, hits=len(hits), end=where(r),
                          ticks=len(r.rows) - n0))
        if err is None and not hits and sn.hp >= hp0 and 'found' not in res:
            res['found'] = wait
            if not allt:
                break
