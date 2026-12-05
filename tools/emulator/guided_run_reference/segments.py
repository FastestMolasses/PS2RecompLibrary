"""segments.py - the guided run's segments, one per take (REFERENCE COPY, stripped).

Origin: <decomp>/tools/guided_run/segments.py @ 61be81f3
Status: reference
Adapt: write your own beats and SEGMENTS for your game; keep Segment, beats(), mark(), the
       done helpers, the guard / calm pattern and the registry shape (EXTRA_BEATS, OBJECTIVES,
       SEGMENTS, PLAN). Not run after stripping (py_compile and a name check only).

Each segment drives a route_capture.Route (in practice threats.GuidedRoute) over the live
session (one main-loop tick per step, pad only) and decides from emulated memory only, so a
take plays the same hidden or visible. Sources (src) are the project's own: route_capture's
beat functions and path constants (closed loop: re-steered live from wherever the chain
stands), the title driver, the route docs, code reads, or "new" (scouted by this run).
Nothing comes from a human's recordings.

The beat functions are reused unchanged except for their counter pins (br_pin, dmg_pin,
opt_pin): those wait for the main-loop counter of the source snapshot a beat was first
recorded from, which means nothing in the continuous chain, so they are no-ops here.

How the pieces fit:
  - Segment(name, stretch, src, run, done, floor): one take. The recorder calls
    seg.run(r, info), then seg.done(r, session) -> (ok, reason), then seg.floor(checkpoint)
    (minimum health, maximum infection at the take's end: a take that reaches its goal in
    too poor a state is not kept, because the next takes inherit it). `src` is mandatory: the
    recorder refuses a segment that does not say where its inputs come from.
  - beats(*variants, lead_in, guard, heal_below) builds a run function from beat names. Try n
    of a take plays variant min(n, last), so a safer or shorter line can follow a richer one
    (seg.varied records which). Before each beat the row list is reset to one fresh row and
    mark() notes (beat, main-loop counter) for the timeline. With `guard`, every beat runs
    inside r.guarded(allow=guard, heal_below=...): the threat monitor may act between the
    beat's own ticks; precise parts inside a beat use `with r.calm():`.
  - A beat is a function fn(r). Beats registered in route_capture's *_BEATS lists are found
    by name; beats written here are registered in EXTRA_BEATS under a name with a leading
    underscore. OBJECTIVES gives each beat one plain caption line for the video.
  - SEGMENTS maps segment names to Segment objects; PLAN is the chain's order (take name,
    segment name).
  - Constants a scout searched (a wait before a walk, a jump's press line) are module
    globals so a scout can set them from outside (see G41_WAIT / G41_SEARCH and
    scouts.g17_search / scouts.g86_search).

What was removed (source: 9,221 lines, 369 functions, 216 constants):
  - about 330 beat and helper functions for 80 takes: door and lift beats, item and dog-tag
    pickups, ladders, ledge climbs and jumps, crawl ducts, four boss fights with searched
    shot plans, a mounted-gun fight, escort and timing puzzles, the ending and the save;
  - their waypoint lists, Use points, searched wait constants and fight plans (about 200);
  - 80 of the 84 SEGMENTS entries, 75 of the 79 PLAN pairs, about 410 OBJECTIVES captions
    and about 250 EXTRA_BEATS registrations.
Kept as labelled Extermination examples: the title-to-first-control segment, a healing-menu
driver, a console beat walked under a threat answer, and a beat whose wait was found by a
checkpoint search.
"""
from __future__ import annotations

import math
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import route_capture as rc  # noqa: E402

for _pin in ('br_pin', 'dmg_pin', 'opt_pin'):
    setattr(rc, _pin, lambda r, beat: r.set_pad(0))


def health(r) -> float:
    import struct
    return struct.unpack('<f', r.s.read(rc.PLAYER + 0x220, 4))[0]


class Segment:
    attempt = 0
    varied = ''

    def __init__(self, name, stretch, src, run, done, floor=(0.0, 100.0)):
        self.name, self.stretch, self.src = name, stretch, src
        self._run, self._done, self._floor = run, done, floor

    def run(self, r, info):
        return self._run(self, r, info)

    def done(self, r, s):
        return self._done(self, r, s)

    def floor(self, cp):
        hp_min, inf_max = self._floor
        if cp.get('hp', 0) < hp_min:
            return False, f'health {cp.get("hp")} < {hp_min}'
        if cp.get('inf', 0) > inf_max:
            return False, f'infection {cp.get("inf")} > {inf_max}'
        return True, ''


# -- S01: the title, New Game, the opening, first control ----------------------------

# Extermination example (a menu driven by tick count and one fade word).
def title_to_new_game(r, info, budget=None):
    """fork_states.title_inputs (route_census's title driver), closed loop: Cross
    when the fade is clear, every 120 ticks, released at n % 120 == 9, until the
    area byte leaves 0 (NEW GAME committed). `budget` caps the ticks (the probe)."""
    info['target'] = 'title: NEW GAME'
    n = 0
    while r.rows[-1]['area'][:2] == '00':
        if n % 120 == 5 and r.rows[-1]['fade'][:8] == '00000000':
            r.set_pad(rc.PAD['CROSS'])
        elif n % 120 == 9:
            r.set_pad(0)
        r.step(1)
        n += 1
        if budget is not None and n >= budget:
            return False
        if n > 4000:
            raise TimeoutError('NEW GAME not committed in 4000 ticks')
    r.set_pad(0)
    return True


def s01_run(seg, r, info):
    mark(r, info, '_title')
    title_to_new_game(r, info)
    info['target'] = 'the New Game movie and the AREA11 opening (the movie plays inside one tick)'
    mark(r, info, '_opening')
    r.until(rc.cutscene, 4000)
    r.until(rc.in_control, 8000)
    info['target'] = 'first control'
    mark(r, info, '_first_control')
    r.idle(30)


def s01_done(seg, r, s):
    row = r.rows[-1]
    ok = row['area'][:2] == '0b' and rc.in_control(row)
    return ok, 'first control in AREA11' if ok else f'not in control: {rc.summary(row)}'


# -- the probe (FULL_RUN_PLAN 9 step 1): a scripted pad for N seconds ---------------


def probe_run(seg, r, info):
    budget = int(seg.seconds * 59.94)
    if not title_to_new_game(r, info, budget):
        return
    # past NEW GAME: a varied pad (sticks, buttons) for the rest, ignored by the
    # opening's cutscene where it runs but logged like any input
    while len(r.rows) < budget:
        k = len(r.rows)
        a = k / 37.0
        r.set_pad(rc.PAD['SQUARE'] if k % 97 < 3 else 0, int(128 + 100 * math.sin(a)), int(128 + 100 * math.cos(a)))
        r.step(1)
    r.set_pad(0)


def probe_done(seg, r, s):
    return True, 'probe'


# -- beats(): a run function from beat names; marks; the settle beat ---------------------


def beats(*variants, lead_in=0, guard=None, heal_below=50.0):
    """route_capture beat functions by name, in order (closed loop). With several
    variants, try n plays variant min(n, last) (seg.varied records which).
    lead_in: neutral ticks first (after the opening the player cannot move until
    about 72 ticks past first control, measured: a walk started earlier reads as
    stuck)."""
    table = {}
    for _name in dir(rc):                    # every route group's beat list (BEATS, A01_BEATS, ...)
        group = getattr(rc, _name)
        if _name.endswith('BEATS') and isinstance(group, list):
            table.update({b[0]: b[2] for b in group if isinstance(b, tuple) and len(b) == 3 and callable(b[2])})
    table['_settle'] = settle_beat
    # [reference copy: 15 more `table['_name'] = function` lines for the first nine segments' own beats]
    table.update(EXTRA_BEATS)                # S10 on: registered next to their beats

    def run(seg, r, info):
        names = variants[min(seg.attempt, len(variants) - 1)]
        seg.varied = f'variant {min(seg.attempt, len(variants) - 1)}: ' + ','.join(names)
        if lead_in:
            info['target'] = f'{lead_in} idle ticks'
            mark(r, info, '_lead_in')
            r.idle(lead_in)
        for n in names:
            info['target'] = n
            seg.at = n
            # as route_capture.run_beat: each beat starts with one fresh row (its
            # sampler switch re-reads rows[0]); main-line beats on the default sampler
            sampler = rc.Sampler(r.s)
            r.sampler, r.now = sampler, (lambda sm=sampler: rc.decode(sm.raw()))
            r.rows = [dict(r.now(), f=r.frame_index)]
            mark(r, info, n)
            if guard is not None and hasattr(r, 'guarded'):
                with r.guarded(heal_below=heal_below, allow=guard):
                    table[n](r)
            else:
                table[n](r)
    return run


def mark(r, info, beat: str) -> None:
    """The timeline (timeline.py): a beat starts at the main-loop counter of the
    route's newest row. It reads nothing and sends nothing, so the take's pad is
    the same with or without it."""
    info.setdefault('marks', []).append((beat, r.rows[-1]['counter']))


def settle_beat(r):
    """Between two beats: out of a ledge or ladder action (8, 0x10, 0x11) and back to
    plain control (the ladder foot left the player in action 8 in g02's try 1)."""
    for _ in range(600):
        row = r.rows[-1]
        if rc.in_control(row) and row['clip'] == 0:
            break
        if row['m1F0'] in (8, 0x10):
            r.set_pad(0, 0x7F, 0xFF)             # stick back: let go of the ledge
        else:
            r.set_pad(0)
        r.step(1)
    r.set_pad(0)
    rc.settle(r, 20)


def nearest_bug(r) -> float:
    """The distance to the nearest live bug / leaping bug / worm (the monitor's last read)."""
    from threats import POLICY
    sn = r.monitor.last
    if sn is None:
        return 1e9
    d = [math.hypot(p[0] - sn.pos[0], p[2] - sn.pos[2]) for _s, b, hp, p in sn.actors
         if POLICY[b][2] == 'melee' and hp > 0 and abs(p[1] - sn.pos[1]) < 12]
    return min(d) if d else 1e9


def clear_bugs(r, radius: float = 14.0, quiet: int = 40, limit: int = 600) -> None:
    """Stand (the monitor melees what comes into reach) until no bug has been within
    `radius` for `quiet` ticks, or `limit` ticks: before a Use that a bite would take."""
    calm = 0
    with r.guarded(allow={'rock', 'melee'}):
        for _ in range(limit):
            r.set_pad(0)
            r.step(1)
            calm = calm + 1 if nearest_bug(r) > radius else 0
            if calm >= quiet:
                break


# -- items and the status menu -----------------------------------------------------------


def take_item(r, x: float, z: float, yaw: float, what: str, require: bool = False) -> bool:
    """Calm: approach (x, z), face `yaw`, Use (a04_use: a grab's press is retried), close the
    item page with Triangle. True when the inventory changed."""
    inv0 = r.s.read(0x810C60, 0x60)
    with r.calm():
        rc.a04_use(r, x, z, yaw, lambda row: not rc.in_control(row))
        # the take's page (ui byte 1 = 3) is closed with Triangle; then control must hold 40
        # ticks (a door Use right after the shells' take was refused five times, 2026-11-16)
        for _ in range(1200):
            row = r.step(1)
            if row['ui'][2:4] == '03':
                r.idle(90)
                r.press('TRIANGLE', 2)
            if len(r.rows) > 40 and all(rc.in_control(x) for x in r.rows[-40:]):
                break
        rc.settle(r, 10)
    got = r.s.read(0x810C60, 0x60) != inv0
    if require and not got:
        raise RuntimeError(f'{what} not taken: ' + rc.summary(r.rows[-1]))
    return got


HEAL_KINDS = {0x1E: 0, 0x1F: 1, 0x20: 2, 0x21: 3, 0x22: 4}


def settle_clips(r, frames: int, clips=(0,)) -> None:
    """rc.settle with the idle clips allowed (AREA14 at infection 96: standing plays clip 20, never 0)."""
    r.idle(frames)
    r.until(lambda row: rc.in_control(row) and row['clip'] in clips, 600)


# Extermination example (a menu / inventory beat): open the status screen, pick the page, move to
# the entry, confirm, and check in memory that exactly this item count dropped.
def use_healing(r, item: int, move: str = 'DOWN', clips=(0,), mounted: bool = False) -> tuple:
    """Use a healing item (C64 0x1E..0x22) from the status screen's HEALING page (002160B0, BM):
    the page lists kinds 0..4 whose counts D_00810C82..86 are not 0, cursor 0 first; `move` is
    pressed once per entry before the item's. Kind 3 (booster A, 0x21): health +30 and infection
    -30 (floored at 0; unchanged while the infected latch D_00810707 is 1); kind 4 (booster B):
    100 / 0. Then the confirm dialog (state 4: LEFT for yes, Cross) as sixteenth_heal_30.
    Returns (health, infection) before and after; raises if the count did not drop."""
    import struct
    def heal_counts():
        return r.s.read(0x810C80, 8)[2:7]
    counts = heal_counts()
    kinds = [k for k in range(5) if counts[k]]
    if HEAL_KINDS[item] not in kinds:
        raise RuntimeError(f'item {item:#x} not held')
    idx = kinds.index(HEAL_KINDS[item])

    def hi():
        return tuple(round(v, 1) for v in struct.unpack('<2f', r.s.read(rc.PLAYER + 0x220, 4) + r.s.read(rc.PLAYER + 0x228, 4)))
    before = hi()
    with r.calm():
        r.set_pad(0)
        if not mounted:
            settle_clips(r, 10, clips)
        rc.a15b_status_open(r)
        rc.a15b_status_pick(r, 0x00, 0x7F)            # ITEM
        rc.a15b_status_pick(r, 0x00, 0x7F)            # ITEM hover 5: HEALING
        r.step(20)
        for _ in range(idx):
            r.press(move, 2)
            r.step(20)
        r.press('CROSS', 2)
        r.until(lambda row: row['ui'][10:12] == '04', 200)
        r.step(30)
        r.press('LEFT', 2)
        r.step(20)
        r.press('CROSS', 2)
        for _ in range(900):
            r.step(1)
            if heal_counts()[HEAL_KINDS[item]] < counts[HEAL_KINDS[item]]:
                break
        r.step(150)
        for _ in range(8):
            if r.rows[-1]['ui'][2:4] == '00' and r.rows[-1]['t130'][2:4] == '00':
                break
            r.press('TRIANGLE', 2)
            r.step(30)
        if mounted:      # GUIDED-57: on the Gatling the page closes back to the seat (action 0x38)
            r.until(lambda row: row['m1F0'] == 0x38 and row['ui'][2:4] == '00' and row['spad'][2:4] == '00', 900)
        else:
            r.until(rc.in_control, 900)
            settle_clips(r, 5, clips)
    after = hi()
    now = heal_counts()
    if now[HEAL_KINDS[item]] >= counts[HEAL_KINDS[item]]:
        raise RuntimeError(f'item {item:#x} not used (counts {counts.hex()} -> {now.hex()}): {before} -> {after}')
    if any(now[k] != counts[k] for k in range(5) if k != HEAL_KINDS[item]):
        raise RuntimeError(f'another item used (counts {counts.hex()} -> {now.hex()})')
    return before, after


def shells(r) -> int:
    return struct.unpack('<H', r.s.read(0x810CA8, 4)[:2])[0]


def shotgun_near(r, behs, radius: float = 20.0, keep: int = 2, per: int = 2, dy: float = 5.0) -> int:
    """While a live actor running one of `behs` is within `radius` (|dy| < `dy`: a scout's four
    shells at a leaper on the deck 10 below all missed) and more than
    `keep` shells are left: face it, R1 (the lock), Square (a shell; one pellet's damage lands:
    42 under 20 units, a 25 hit stuns a leaper ~24 frames, C), at most `per` shells an actor.
    Returns the shells fired."""
    fired, per_actor = 0, {}
    for _ in range(12):
        sn = r.monitor.read()
        near = sorted((math.hypot(p[0] - sn.pos[0], p[2] - sn.pos[2]), s_, b, hp, p) for s_, b, hp, p in sn.actors
                      if b in behs and hp > 0 and abs(p[1] - sn.pos[1]) < dy)
        near = [t for t in near if t[0] < radius and per_actor.get(t[1], 0) < per]
        if not near or shells(r) <= keep:
            break
        d, slot, beh, hp0, p = near[0]
        per_actor[slot] = per_actor.get(slot, 0) + 1
        with r.calm():
            if r.rows[-1]['m1F0'] in rc.A19D_GRABS:
                rc.a19d_rock(r, 200)
            rc.a13_face(r, math.atan2(p[0] - sn.pos[0], p[2] - sn.pos[2]), tol=0.25, limit=20)
            r.set_pad(rc.PAD['R1'])
            r.step(30)                          # the stance first (12 ticks fired nothing)
            r.set_pad(rc.PAD['R1'] | rc.PAD['SQUARE'])
            r.step(2)
            r.set_pad(rc.PAD['R1'])
            r.step(30)
            r.set_pad(0)
            r.step(4)
        fired += 1
        r.monitor.log('shotgun', slot=slot, d=round(d, 1), hp0=hp0,
                      hp=next((a[2] for a in r.monitor.read().actors if a[0] == slot), None))
    return fired


def push_run(r, points, tol: float = 1.5, limit: int = 300, side: float = 7.0) -> None:
    """sixteenth_run that steps round a body in the way (a bug stops the walk like a solid about
    5 units round): when 30 ticks bring the player less than 1 unit closer, a sidestep of `side`
    units to the left, then the right, then the point again; four sidesteps a point at most."""
    for x, z in points:
        steps, last, ticks = 0, None, 0
        while True:
            row = r.rows[-1]
            if row['m1F0'] in rc.A19D_GRABS:
                rc.a19d_rock(r, 200)
                continue
            px, _py, pz = row['pos']
            d = math.hypot(x - px, z - pz)
            if d <= tol:
                break
            if ticks % 30 == 0:
                if last is not None and last - d < 1.0:
                    if steps >= 4:
                        raise TimeoutError(f'not reached ({x}, {z}): ' + rc.summary(row))
                    ux, uz = (x - px) / d, (z - pz) / d
                    sgn = 1 if steps % 2 == 0 else -1
                    sx, sz = px - uz * side * sgn, pz + ux * side * sgn
                    rc.sixteenth_run(r, [(sx, sz)], tol=1.5, limit=40, soft=True)
                    steps += 1
                last = d
            ticks += 1
            if ticks > limit * 2:
                raise TimeoutError(f'not reached ({x}, {z}): ' + rc.summary(row))
            r.stick_toward(x, z, 1.0)
            r.step(1)
    r.set_pad(0)


# Extermination example: a beat constant that a scout run can override from the environment
# (its beat, a searched jump line, is removed).
JUMP_TZ = float(__import__('os').environ.get('GUIDED_JUMP_TZ', '-586.5'))   # the route beat aimed at -584


# -- S02: two variants of one segment ----------------------------------------------------
# The first try plays the pickup line, later tries the main line (beats(S02_PICKUPS, S02_MAIN)).
# [reference copy: the tuples named 14 and 21 beats; the pickup line put side beats and '_settle'
# between main-line beats.]


S02_MAIN = ('01_battery', '02_elevator_refusal', '03_panel_power')
S02_PICKUPS = ('01_battery', '02_elevator_refusal', '03_panel_power', '_settle')


def s02_done(seg, r, s):
    row = r.rows[-1]
    ok = row['area'][:2] == '01' and rc.in_control(row)
    return ok, 'AREA01 arrival' if ok else f'not at the AREA01 arrival: {rc.summary(row)}'


def find_node(r, beh: int, x: float, z: float, radius: float = 6.0) -> int:
    """The live pool node running `beh` nearest (x, z) (within `radius`)."""
    import struct
    from threats import POOL, STRIDE
    best = None
    for node in range(POOL, POOL + STRIDE * 256, STRIDE):
        if r.s.u32(node + 0x10) != beh:
            continue
        px, _py, pz = struct.unpack('<3f', r.s.read(node + 0xB0, 12))
        d = math.hypot(px - x, pz - z)
        if d <= radius and (best is None or d < best[0]):
            best = (d, node)
    if best is None:
        raise RuntimeError(f'no node running {beh:#x} near ({x}, {z})')
    return best[1]


def live_nodes(r, beh: int) -> list:
    """Every live pool node running `beh`, with its position."""
    import struct
    from threats import POOL, STRIDE
    out = []
    for node in range(POOL, POOL + STRIDE * 256, STRIDE):
        if r.s.u32(node + 0x10) == beh:
            out.append((node, struct.unpack('<3f', r.s.read(node + 0xB0, 12))))
    return out


# -- walking under a threat answer (Extermination example: a hall with a leaping creature) ----
# b1_walk steps the route itself and, each tick, lets b1_answer decide whether the creature is
# near enough (and the nearest target, since the lock takes the nearest) to spend ammunition;
# b1_use retries a Use with the answer between tries; the status-screen heal runs where the game
# is stopped anyway.


def heal_a(r, below: float = 70.0, clips=(0,)) -> None:
    """Recovery A (C64 0x1E, +30) when health is at or under `below` (else B, if no A). `clips`: the idle clips
    the settle accepts (hurt: 10 / 20)."""
    hp = r.monitor.read().hp
    if hp > below:
        return
    counts = r.s.read(0x810C80, 8)[2:7]
    item = 0x1E if counts[0] else (0x1F if counts[1] else None)
    if item is not None:
        use_healing(r, item, clips=clips)


B1_LEAPERS = {0x13D2D0}
POLICY_ANSWERED = {0x13D2D0, 0x147390, 0x12A5D0, 0x128C10}   # leaper, gunners, bugs


B1_SHOOT = False   # g20 try 1 fired 7 shells at the leaper for one hit (42): standing costs more


def b1_answer(r, radius: float = 15.0) -> bool:
    """The hall's leaper (0013D2D0, 100 HP; a hit -10 and +15 infection) inside `radius` on the
    player's level and the nearest creature by 3 or more: the shotgun (shotgun_near: up to three
    shells, none kept). The R1 lock takes the nearest target: a scout's shells with a gunner
    (00147390) nearer than the leaper all missed it (one of four landed, 42). True when fired."""
    if not B1_SHOOT or shells(r) <= 0:
        return False
    sn = r.monitor.read()
    near = sorted((math.hypot(p[0] - sn.pos[0], p[2] - sn.pos[2]), b) for _s, b, hp, p in sn.actors
                  if hp > 0 and abs(p[1] - sn.pos[1]) < 8.0 and b in POLICY_ANSWERED)
    if not near or near[0][1] not in B1_LEAPERS or near[0][0] > radius:
        return False
    if len(near) > 1 and near[1][0] - near[0][0] < 3.0:
        return False
    return shotgun_near(r, B1_LEAPERS, radius, keep=0, per=1) > 0


def b1_walk(r, pts, tol: float = 1.5, limit: int = 1500) -> None:
    """The hall's floor walks under the monitor (rock, heal, shoot): the leaper answered by the
    shotgun when it closes, a grab rocked, and a body in the way stepped round (a dry run stood
    700 ticks at (382, 187) against one, 60 -> 0, the walk calm). Ticks are counted here: a
    beat's first row carries f = 0 in a take, so rows' f cannot time a beat's first walk."""
    for x, z in pts:
        n, side, last, mark = 0, 1.0, None, 0
        while True:
            row = r.rows[-1]
            if row['hp'] <= 0:
                raise RuntimeError('dead: ' + rc.summary(row))
            px, _py, pz = row['pos']
            d = math.hypot(x - px, z - pz)
            if d <= tol:
                break
            if n > limit:
                raise TimeoutError(f'not reached ({x}, {z}): ' + rc.summary(row))
            if b1_answer(r):
                n += 20
                continue
            if row['m1F0'] in rc.A19D_GRABS:
                rc.a19d_rock(r, 200)
                n += 30
                continue
            if n - mark >= 40:
                if last is not None and last - d < 1.0:      # stuck: a sidestep of 7, alternating
                    ux, uz = (x - px) / d, (z - pz) / d
                    sx, sz = px - uz * 7.0 * side, pz + ux * 7.0 * side
                    side = -side
                    for _ in range(25):
                        r.stick_toward(sx, sz, 1.0)
                        r.step(1)
                    n += 25
                last, mark = d, n
            r.stick_toward(x, z, 1.0)
            r.step(1)
            n += 1
        r.set_pad(0)


def b1_wait(r, pred, limit: int) -> None:
    """Stand until `pred` (rows), the leaper answered meanwhile."""
    for _ in range(limit):
        if pred(r.rows[-1]):
            return
        if not b1_answer(r):
            r.set_pad(0)
            r.step(1)


def b1_use(r, x: float, z: float, yaw: float, tries: int = 3) -> None:
    """l18_use at a console, retried with the leaper answered between (a dry run stood 1,000
    ticks at the console [37] under the creatures when one Use was not taken: 70 -> 0)."""
    for k in range(tries):
        try:
            with r.calm():
                rc.l18_use(r, x, z, yaw, lambda row: row['spad'][2:4] != '00')
                r.until(lambda row: rc.in_control(row), 900)
            return
        except (TimeoutError, RuntimeError):
            if k == tries - 1:
                raise
            b1_answer(r)
            b1_walk(r, [(x, z)], tol=1.0, limit=200)


# Extermination example (walk and interact under a threat answer).
def b1_console37(r):
    """East of the pit (the raised platform leaves it open) north to the console [37] (0x825880
    at (368.1, 29.9, 151.8)): the lift [36] rises 10 after its countdown (0x825B00, C)."""
    rc.use_sixteenth_sampler(r)
    b1_walk(r, [(345, 330), (362, 300), (362, 240), (365, 205), (360, 178), (357, 160)])
    b1_use(r, 362.5, 151.8, math.pi / 2)
    heal_a(r, 60.0)
    b1_wait(r, lambda row: r.s.read(0x810834, 4)[0] == 1, 400)


def c64(r, item: int) -> int:
    """The inventory byte C64 + item (read 32-bit aligned from D_00810C64)."""
    return r.s.read(0x810C64, 0x60)[item]


EXTRA_BEATS = {
    '_b1_console37': b1_console37,
    # [reference copy: 90 more name -> beat function entries removed]
}


S20 = ('_b1_console37',)     # [reference copy: 8 beats in the source]


# -- a wait found by a checkpoint search (Extermination example) -----------------------------
# The beat's line crosses two patrolling creatures. Its only free parameter is how long to stand
# before starting (G41_WAIT). A scout (scouts.g17_search / g17_s28) set G41_SEARCH = (step,
# count): the beat then saves an emulator checkpoint, tries wait = 0, step, 2 step, ... from it
# (rows and the monitor's state restored each time), and takes the first wait with no hit. The
# found value is written into G41_WAIT; the take itself never searches (G41_SEARCH stays None),
# so its pad log replays straight.


G41_TO_HULL = [(600, 990), (650, 985), (700, 975), (702, 930), (696, 900), (705, 880), (716, 868)]
G41_HULL_YAW = math.atan2(0.88, 0.47)
G41_CABIN = [(745, 860), (765, 840), (775, 825), (780, 815)]
G41_WAIT = 200    # scouts.g17_s28 from g40_area14_booster (GUIDED-19): 0 two hits, 40 died, 80 / 120 knocked down the ramp, 160 hits, 200 none (GUIDED-17 from the old g40 found 40)


G41_SEARCH = None    # scouts set (step, count) to search the wait with fork checkpoints (the take never does)


def g41_go(r, wait: int, path=None) -> None:
    """`wait` idle ticks, G41_TO_HULL (or `path`) to the plane's west side, a ledge climb onto the cabin floor (y 705)
    facing G41_HULL_YAW, then south-east through the cabin onto the ramp and into the quad (AREA18)."""
    r.set_pad(0)
    r.idle(wait)
    rc.sixteenth_run(r, path or G41_TO_HULL, tol=2.5, limit=400)
    r.monitor.log('hull', pos=[round(v, 1) for v in r.rows[-1]['pos']])
    rc.l19_climb(r, 721.5, 868.0, G41_HULL_YAW)
    r.monitor.log('cabin', pos=[round(v, 1) for v in r.rows[-1]['pos']])
    for pt in G41_CABIN:
        rc.sixteenth_run(r, [pt], tol=2.5, limit=300, soft=True)
        r.monitor.log('ramp', at=pt, pos=[round(v, 1) for v in r.rows[-1]['pos']], area=r.rows[-1]['area4'])
        if r.rows[-1]['area4'][:2] != '0e':
            break
    r.set_pad(0)
    r.until(lambda row: row['area4'][:2] == '12' and rc.in_control(row), 3000)


# Extermination example (a timing-sensitive beat found by a checkpoint search).
def g41_plane(r):
    """From g[6]: g41_go after G41_WAIT ticks (found by the checkpoint search below, run only by scouts: a try fails
    on any hit; a beast's 30 at the climb otherwise)."""
    rc.use_sixteenth_sampler(r, owners=rc.A14_OWNERS)
    rc.a13_settle(r, 3)
    if not G41_SEARCH:
        g41_go(r, G41_WAIT)
        return
    import scouts as sc
    step, count = G41_SEARCH
    cli, mon = r.s._client, r.monitor
    cli.call('checkpoint_save', name='g41', timeout=60)
    ms = (mon.tick, mon.last, dict(mon.near), dict(mon.cool), len(mon.events))
    n0 = len(r.rows)
    for k in range(count):
        cli.call('checkpoint_restore', name='g41', timeout=60)
        del r.rows[n0:]
        sc.g15_refresh(r)
        mon.tick, mon.last, mon.near, mon.cool = ms[0], ms[1], dict(ms[2]), dict(ms[3])
        n_ev = len(mon.events)
        err = None
        try:
            g41_go(r, k * step)
        except Exception as exc:  # noqa: BLE001
            err = str(exc)[:120]
        hits = [e for e in mon.events[n_ev:] if e['kind'] == 'hit']
        mon.log('g41-try', wait=k * step, err=err, hits=len(hits), hp=mon.read().hp)
        if err is None and not hits:
            mon.log('g41-found', wait=k * step)
            return
    raise RuntimeError('g41: no clean wait')


EXTRA_BEATS.update({'_g41_plane': lambda r: g41_plane(r)})
S28A = ('_g41_plane',)     # [reference copy: 2 beats in the source]


def done_item(item: int, what: str):
    def done(seg, r, s):
        row = r.rows[-1]
        ok = c64(r, item) != 0 and rc.in_control(row)
        return ok, what if ok else f'not {what}: {rc.summary(row)}'
    return done


def walk_c(r, pts, tol: float = 1.5, limit: int = 600, floor: float = -1e9) -> None:
    """Walk each point (full stick, half within 6); raises when blocked 45 ticks, not reached or below `floor`."""
    for x, z in pts:
        hist = []
        for _ in range(limit):
            p = r.rows[-1]['pos']
            if p[1] < floor:
                raise RuntimeError(f'fell below {floor} toward ({x}, {z}): ' + rc.summary(r.rows[-1]))
            dd = math.hypot(p[0] - x, p[2] - z)
            if dd <= tol:
                break
            r.stick_toward(x, z, 1.0 if dd > 6 else 0.5)
            row = r.step(1)
            hist.append((row['pos'][0], row['pos'][2]))
            if len(hist) > 45 and math.dist(hist[-1], hist[-45]) < 0.3:
                raise RuntimeError(f'blocked toward ({x}, {z}): ' + rc.summary(r.rows[-1]))
        else:
            raise RuntimeError(f'({x}, {z}) not reached: ' + rc.summary(r.rows[-1]))
    r.set_pad(0)
    r.step(2)


def sub_done(area4: str, what: str):
    """Success when the area bytes start with `area4` (area and sub, e.g. '0302') and the player is in control."""
    def done(seg, r, s):
        row = r.rows[-1]
        ok = row['area4'][:len(area4)] == area4 and rc.in_control(row)
        return ok, what if ok else f'not at {what}: {rc.summary(row)}'
    return done


def tag_done(item: int, what: str):
    """Success when the inventory byte C64 + `item` is set and the player is in control."""
    def done(seg, r, s):
        row = r.rows[-1]
        ok = bool(c64(r, item)) and rc.in_control(row)
        return ok, what if ok else f'not {what}: {rc.summary(row)}'
    return done


def area_done(area_hex: str, what: str):
    def done(seg, r, s):
        row = r.rows[-1]
        ok = row['area'][:2] == area_hex and rc.in_control(row)
        return ok, what if ok else f'not at {what}: {rc.summary(row)}'
    return done


# The timeline's objectives (timeline.py; FULL_RUN_PLAN 8.8): beat name -> one plain line, the
# caption a viewer reads while the beat plays. Every new beat gets a line here (a missing one
# falls back to a readable form of its name). Plain words: no addresses, no code.
OBJECTIVES = {
    '_title': 'Start a New Game', '_opening': 'Watch the opening', '_first_control': 'Take control',
    '_lead_in': 'Wait for control', '_settle': 'Steady the footing',
    # S02 AREA11
    '01_battery': 'Take the battery', '02_elevator_refusal': 'Try the elevator: no power',
    '03_panel_power': 'Power the panel with the battery',
    # S20 B1
    '_b1_console37': 'Use the second console',
    '_g41_plane': 'Climb into the plane',
    # [reference copy: about 410 more beat -> caption lines removed]
}


SEGMENTS = {
    'probe': Segment('probe', 'probe', 'fork_states.title_inputs + a synthetic pad', probe_run, probe_done),
    's01_title_newgame': Segment('s01_title_newgame', 'S01 title, New Game, first control',
                                 'fork_states.title_inputs; route_capture dmg_beat_new_game flow', s01_run, s01_done),
    's02_area11': Segment('s02_area11', 'S02 AREA11, the rear entrance',
                          'route_capture BEATS 01..08, 10..15 (FIRST_LEVEL_ROUTE.md) + BR_BEATS pickups (CAPTURES_C10.md); '
                          'plateau walk: 11_crevice_prompt\'s points',
                          beats(S02_PICKUPS, S02_MAIN, lead_in=60), s02_done,
                          floor=(80.0, 0.0)),
    's20_area04_b1': Segment('s20_area04_b1', 'S20 AREA04 sub 1, the hall to door [44] (B1) -> AREA03 sub 1 entry 0',
                             'route_capture A04E_BEATS (EIGHTEENTH a04e_00); B1 scouted hidden (FULL_RUN_PLAN 15, '
                             '16): 0x825510 / 0x825880 / 0x825B00 (C), 0015EC50 (C), the sub-1 EMCL, the live pool; '
                             'threats.py monitor',
                             beats(S20, guard={'rock', 'heal'}), area_done('03', 'AREA03 sub 1 entry 0'),
                             floor=(40.0, 95.0)),
    's28a_area14_area18': Segment('s28a_area14_area18', 'S28 (1) AREA14: recovery A g[6] in the box, round to the plane\'s '
                                  'west side, a ledge climb onto the cabin floor, down the cargo ramp into 00190F20\'s quad: '
                                  'AREA18 entry 0',
                                  'route_capture k01_beat_plateau (the box); the EMCL read (FULL_RUN_PLAN 25: the 0x53 '
                                  'fences, the hull walls 0x51 up to the floor 705); scouts.g17_s28 (the wait, fork '
                                  'checkpoints); 00190F20 / 001B1EA0 (C)',
                                  beats(S28A, guard={'rock'}), area_done('12', 'AREA18 entry 0'),
                                  floor=(50.0, 100.0)),
    # [reference copy: 79 more segments removed. Their guard sets ranged over 'rock', 'melee', 'stab', 'shoot',
    # 'shoot_bugs' and 'heal'; their floors from (30.0, 100.0) to (80.0, 0.0); some passed heal_below.]
}

# The chain's order (take name, segment); `resume` plays the first not yet kept.
PLAN = [('g01_title_newgame', 's01_title_newgame'), ('g02_area11', 's02_area11'),
        ('g20_area04_b1', 's20_area04_b1'), ('g41_area14_area18', 's28a_area14_area18')]
# [reference copy: 75 more (take, segment) pairs removed; a fork of the chain (a take re-recorded from an earlier
# kept take with a better line) simply replaced the pairs after the fork point.]
