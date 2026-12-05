"""threats.py - the guided run's threat monitor (REFERENCE COPY, lightly trimmed).

Origin: <decomp>/tools/guided_run/threats.py @ 61be81f3
Status: reference
Adapt: the pool layout (POOL, STRIDE, SLOTS, FIELDS), the player words in _body() / read(), the
       POLICY table (behaviour function -> name, reach, policy) and the four action routines
       (rock, melee, shoot, heal) are this game's; the Monitor / GuidedRoute structure, the
       per-tick hook, the allow set, calm() and guarded() carry over. Not run after copying.
What was removed: 9 of the 14 POLICY entries. Nothing else.
Import note: `import route_capture` needs tools/emulator on sys.path (segments.py inserts it).

The original docstring follows (docs/FULL_RUN_PLAN.md 3.1, 3.2, 8.2 are the source project's).

Every main-loop tick the monitor reads, in one Pine request, the actor pool
(D_007A5640: 0x100 records of 0x2F0 bytes; +0x00 status, +0x10 the behaviour,
+0x34 the hit points halfword, +0xB0 the position) and the player (+0x220
health, +0x228 infection, +0x1F0 the action, the position, the yaw), the
magazine and the healing items, and keeps a log of the threats near the player.
When it is enabled and the player is in free control, it acts by the policy of
section 3.2: rock the stick out of a grab, melee a bug in front, lock (R1) and
fire (Circle) at a flyer or a leaper that closes in, heal from the status
screen's HEALING page under the floor when nothing is near. Everything it
decides comes from emulated memory and tick counts, never wall time, so a take
plays the same hidden or visible.

It runs inside GuidedRoute.step: a beat function steps the route as before; when
the monitor acts, it plays its own ticks (rows are appended as usual), then the
beat's pad is sent again and the beat continues. Precise sequences (jumps, ledge
grabs, Use presses) run with `with r.calm():`, which keeps the monitor watching
but not acting.

Sources: FULL_RUN_PLAN 3.1 / 3.2 (code reads and measured route captures);
route_capture's l18_shoot (R1 + Circle every 14 ticks), a19d_rock (the stick
rocked out of a grab), sixteenth_heal_30 (the HEALING page). Nothing from the
user's own recordings.
"""
from __future__ import annotations

import contextlib
import math
import os
import struct

import route_capture as rc

# Extermination example addresses - replace for your game: the actor pool (base, record size,
# slot count), the fields read per record, the player record, the grab action codes.
POOL, STRIDE, SLOTS = 0x7A5640, 0x2F0, 0x100
PLAYER = 0x8102B0
FIELDS = (0x00, 0x10, 0x34, 0xB0, 0xB4, 0xB8)
PAD = rc.PAD
GRABS = (0x3B, 0x3C, 0x3D)        # a bug on the back, a flyer's hold (0x3E, a bite, plays out)

# behaviour -> (name, reach, policy).  reach: the distance at which the policy acts
# (the attack range of 3.2, with margin).  Policies: melee (light melee when in
# front), shoot (R1 lock + Circle), evade (no stop: the beat runs on; logged),
# hazard (keep out; logged).
POLICY = {
    # Extermination example entries (keys are behaviour-function addresses of the original).
    0x12A5D0: ('bug', 7.0, 'melee'),
    0x128C10: ('leaping bug', 9.0, 'melee'),
    0x13D2D0: ('leaper', 22.0, 'shoot'),
    0x147390: ('gunner', 30.0, 'evade'),
    0x1BECC0: ('pod', 17.0, 'hazard'),
    # [reference copy: 9 more entries removed (one more melee, two shoot, one evade, five hazard)]
}
CREATURES = {b for b, (_n, _r, p) in POLICY.items() if p != 'hazard'}


def _body() -> bytes:
    ops = [struct.pack('<BI', 2, POOL + i * STRIDE + o) for i in range(SLOTS) for o in FIELDS]
    ops += [struct.pack('<BI', 2, a) for a in (
        PLAYER + 0x220, PLAYER + 0x228, PLAYER + 0x1F0, 0x810350, 0x810354, 0x810358, PLAYER + 0xC4,
        0x70003B8C, 0x810130, 0x810C60, 0x810CB4, 0x810C80, 0x810C84, 0x70003B64)]
    return b''.join(ops)


class Snapshot:
    __slots__ = ('actors', 'hp', 'inf', 'action', 'pos', 'yaw', 'selector', 'ui', 'mag', 'reserve',
                 'heal_a', 'heal_b', 'vaccine', 'counter')


class Monitor:
    def __init__(self, s, heal_below: float = 50.0, heal_now: float = 35.0):
        self.s = s
        self.body = _body()
        self.off = bool(os.environ.get('GUIDED_NO_MONITOR'))
        self.enabled = False
        self.allow = {'rock', 'melee', 'shoot', 'heal'}   # the actions a segment permits
        self.calm_depth = 0
        self.heal_below, self.heal_now = heal_below, heal_now
        self.events: list[dict] = []
        self.near: dict[int, float] = {}         # slot -> distance, last tick
        self.cool: dict[int, int] = {}           # slot -> tick before which no action on it
        self.tick = 0
        self.last = None
        self.acting = False
        self.min_hp = None
        self.stats = dict(melee=0, shots=0, heals=0, rocks=0, hits_taken=0)

    # -- reading ------------------------------------------------------------
    def read(self) -> Snapshot:
        data = self.s.pine.request(self.body)
        n = len(FIELDS) * 4
        sn = Snapshot()
        sn.actors = []
        for i in range(SLOTS):
            st, beh, hp, x, y, z = struct.unpack_from('<IIi3f', data, i * n)
            if st & 0xFF and beh in POLICY:
                sn.actors.append((i, beh, struct.unpack('<h', struct.pack('<H', hp & 0xFFFF))[0], (x, y, z)))
        o = SLOTS * n
        (sn.hp, sn.inf, act, px, py, pz, sn.yaw, spad, ui, c60, cb4, c80, c84, sn.counter) = struct.unpack_from(
            '<2fI4fIIIIIII', data, o)
        sn.action = act & 0xFF
        sn.pos = (px, py, pz)
        sn.selector = (spad >> 8) & 0xFF
        sn.ui = (ui >> 8) & 0xFF
        sn.mag = (c60 >> 16) & 0xFF
        sn.reserve = struct.unpack('<h', struct.pack('<H', cb4 & 0xFFFF))[0]
        sn.heal_a, sn.heal_b = (c80 >> 16) & 0xFF, (c80 >> 24) & 0xFF
        sn.vaccine = c84 & 0xFF
        return sn

    def threats(self, sn: Snapshot) -> list[tuple]:
        """(distance, slot, behaviour, hp, pos) of every creature / hazard within 1.6x
        its reach and 20 units of height, nearest first."""
        out = []
        px, py, pz = sn.pos
        for slot, beh, hp, (x, y, z) in sn.actors:
            _name, reach, pol = POLICY[beh]
            if pol != 'hazard' and hp <= 0:
                continue
            if abs(y - py) > 20:
                continue
            d = math.hypot(x - px, z - pz)
            if d <= reach * 1.6:
                out.append((d, slot, beh, hp, (x, y, z)))
        return sorted(out)

    def free(self, sn: Snapshot) -> bool:
        return sn.selector == 0 and sn.ui == 0 and sn.action == 0

    def log(self, kind: str, **kw) -> None:
        self.events.append(dict(t=self.tick, c=self.last.counter if self.last else None, kind=kind, **kw))

    # -- the per-tick hook ----------------------------------------------------
    def observe(self) -> Snapshot:
        sn = self.read()
        if self.last is not None and sn.hp < self.last.hp - 0.01:
            self.stats['hits_taken'] += 1
            self.log('hit', hp=round(sn.hp, 1), lost=round(self.last.hp - sn.hp, 1), inf=round(sn.inf, 1),
                     at=[round(v) for v in sn.pos],
                     near=[(POLICY[b][0], round(d, 1)) for d, _s, b, _h, _p in self.threats(sn)[:3]])
        if self.last is not None and sn.inf > self.last.inf + 0.01:
            self.log('infected', inf=round(sn.inf, 1), at=[round(v) for v in sn.pos],
                     near=[(POLICY[b][0], round(d, 1)) for d, _s, b, _h, _p in self.threats(sn)[:3]])
        if self.last is not None and sn.action != self.last.action and (sn.action >= 0x30 or self.last.action >= 0x30):
            self.log('action', a=hex(sn.action), was=hex(self.last.action))
        self.min_hp = sn.hp if self.min_hp is None else min(self.min_hp, sn.hp)
        near = {t[1]: t[0] for t in self.threats(sn)}
        for slot, d in near.items():
            if slot not in self.near:
                beh = next(b for s_, b, _h, _p in sn.actors if s_ == slot)
                self.log('near', what=POLICY[beh][0], beh=hex(beh), slot=slot, d=round(d, 1))
        self.near = near
        self.last = sn
        return sn

    def before_step(self, r) -> None:
        """Called by GuidedRoute before each of the beat's ticks."""
        if self.off:
            return
        self.tick += 1
        sn = self.observe()
        if not self.enabled or self.calm_depth or self.acting:
            return
        self.acting = True
        try:
            self.act(r, sn)
        finally:
            self.acting = False

    def act(self, r, sn: Snapshot) -> None:
        if sn.action in GRABS and 'rock' in self.allow:
            self.rock(r)
            return
        if not self.free(sn):
            return
        threats = self.threats(sn)
        for d, slot, beh, hp, pos in threats:
            name, reach, pol = POLICY[beh]
            if self.cool.get(slot, 0) > self.tick or d > reach:
                continue
            if pol == 'melee' and 'shoot_bugs' in self.allow and sn.mag + max(sn.reserve, 0) > 0:
                self.shoot(r, slot, beh, reach)       # bugs by the pistol lock (3 rounds each)
                return
            if pol == 'melee' and 'stab' in self.allow and beh == 0x12A5D0:
                self.melee(r, slot, beh, pos, button='SQUARE', swings=3, wait=40)   # GUIDED-48: the heavy stab
                return
            if pol == 'melee' and 'melee' in self.allow:
                self.melee(r, slot, beh, pos)
                return
            if pol == 'shoot' and 'shoot' in self.allow and sn.mag + max(sn.reserve, 0) > 0:
                self.shoot(r, slot, beh, reach)
                return
        creatures = [t for t in threats if POLICY[t[2]][2] != 'hazard' and t[0] < 40]
        if 'heal' in self.allow and (sn.hp < self.heal_now or sn.hp < self.heal_below and not creatures) \
                and (sn.heal_a or sn.heal_b):
            if self.cool.get(-1, 0) <= self.tick:
                self.heal(r, sn)

    # -- actions (their own ticks) --------------------------------------------
    def _tick(self, r, buttons=0, lx=0x7F, ly=0x7F) -> Snapshot:
        r.s.pad(buttons, lx=lx, ly=ly)
        r.raw_step()
        self.tick += 1
        return self.observe()

    def _done(self, r) -> None:
        b, lx, ly = r.pad_state
        r.s.pad(b, lx=lx, ly=ly)

    def rock(self, r) -> None:
        self.stats['rocks'] += 1
        self.log('rock', action=hex(self.last.action))
        for i in range(300):
            sn = self._tick(r, 0, 0x00 if (i // 2) % 2 else 0xFF, 0x7F)
            if sn.action not in GRABS:
                break
        self._done(r)

    def _stick_to(self, sn: Snapshot, x: float, z: float, r) -> tuple[int, int]:
        row = r.rows[-1]
        fx, _fy, fz = row['fwd']
        px, _py, pz = sn.pos
        dx, dz = x - px, z - pz
        dist = math.hypot(dx, dz) or 1.0
        norm = math.hypot(fx, fz) or 1.0
        fx, fz = fx / norm, fz / norm
        up = (dx * fx + dz * fz) / dist
        right = (dx * rc.RIGHT_SIGN * fz - dz * rc.RIGHT_SIGN * fx) / dist
        return (max(0, min(255, int(round(0x80 + 0x7F * 0.4 * right)))),
                max(0, min(255, int(round(0x80 - 0x7F * 0.4 * up)))))

    def melee(self, r, slot: int, beh: int, pos, button: str = 'CIRCLE', swings: int = 4, wait: int = 22) -> None:
        """Turn toward it (a few ticks of a light stick), then Circle; up to four swings. GUIDED-48 (FULL_RUN_PLAN 50):
        with button 'SQUARE' it is the heavy stab (00173E60: 15 a hit, two kill a 30-HP bug; the light combo's 3 a hit
        is what the bugs outlast)."""
        self.log('melee', what=POLICY[beh][0], slot=slot, **({} if button == 'CIRCLE' else dict(button=button)))
        for _swing in range(swings):
            sn = self.last
            for _ in range(8):
                want = math.atan2(pos[0] - sn.pos[0], pos[2] - sn.pos[2])
                if abs((want - sn.yaw + math.pi) % (2 * math.pi) - math.pi) < 0.35:
                    break
                sn = self._tick(r, 0, *self._stick_to(sn, pos[0], pos[2], r))
            sn = self._tick(r, PAD[button])
            sn = self._tick(r, PAD[button])
            for _ in range(wait):
                sn = self._tick(r)
                if sn.action in GRABS:
                    self.rock(r)
            self.stats['melee'] += 1
            a = next((a for a in sn.actors if a[0] == slot), None)
            if a is None or a[2] <= 0:
                self.log('melee-down', slot=slot)
                break
            pos = a[3]
            if math.hypot(pos[0] - sn.pos[0], pos[2] - sn.pos[2]) > POLICY[beh][1]:
                break
        self.cool[slot] = self.tick + 60
        self._done(r)

    def shoot(self, r, slot: int, beh: int, reach: float, limit: int = 8) -> None:
        """R1 held (the lock on the nearest target in sight), Circle every 14 ticks until
        it is down, out of 2.5x reach, `limit` rounds, the player hit, or three rounds
        without damage (l18_shoot; a burst, never a stand: rule 3.1.1)."""
        self.log('shoot', what=POLICY[beh][0], slot=slot)
        hold = PAD['R1']
        for _ in range(20):
            sn = self._tick(r, hold)
        shots = 0
        hp_player = sn.hp
        a = next((a for a in sn.actors if a[0] == slot), None)
        hp_last, dry = (a[2] if a else 0), 0
        while shots < limit:
            a = next((a for a in sn.actors if a[0] == slot), None)
            if a is None or a[2] <= 0:
                self.log('shoot-down', slot=slot, shots=shots)
                break
            if a[2] < hp_last:
                hp_last, dry = a[2], 0
            elif shots:
                dry += 1
            if dry >= 3 or sn.hp < hp_player - 0.01:
                self.log('shoot-abort', slot=slot, shots=shots, hp=a[2], dry=dry)
                break
            if math.hypot(a[3][0] - sn.pos[0], a[3][2] - sn.pos[2]) > reach * 2.5 or sn.mag + max(sn.reserve, 0) <= 0:
                break
            if sn.action in GRABS:
                self.rock(r)
            sn = self._tick(r, hold | PAD['CIRCLE'])
            sn = self._tick(r, hold | PAD['CIRCLE'])
            for _ in range(12):
                sn = self._tick(r, hold)
            shots += 1
        self.stats['shots'] += shots
        for _ in range(10):
            sn = self._tick(r, 0)
        self.cool[slot] = self.tick + 240
        self._done(r)

    def heal(self, r, sn: Snapshot) -> None:
        """The status screen (START), ITEM, HEALING, the first entry (LEFT, Cross)
        (sixteenth_heal_30); Triangle back out."""
        hp0 = sn.hp
        self.log('heal', hp=round(hp0, 1), a=sn.heal_a, b=sn.heal_b)
        self.cool[-1] = self.tick + 600

        def status_bytes():
            return r.s.read(0x810130, 8)

        opened = False
        for _ in range(6):
            self._tick(r, PAD['START'])
            self._tick(r, PAD['START'])
            for _ in range(40):
                self._tick(r)
                if status_bytes()[1:3] == b'\x01\x01':
                    opened = True
                    break
            if opened:
                break
        if not opened:
            self.log('heal-failed', why='hub not opened')
            self._done(r)
            return
        for _ in range(20):
            self._tick(r)
        for _ in range(2):                                     # ITEM, then HEALING (hover 5)
            for _ in range(10):
                self._tick(r, 0, 0x00, 0x7F)
            self._tick(r, PAD['CROSS'], 0x00, 0x7F)
            self._tick(r, PAD['CROSS'], 0x00, 0x7F)
            for _ in range(50):
                self._tick(r)
        self._tick(r, PAD['CROSS'])
        self._tick(r, PAD['CROSS'])
        for _ in range(200):
            self._tick(r)
            if status_bytes()[5] == 4:
                break
        for _ in range(30):
            self._tick(r)
        for b in ('LEFT', 'CROSS'):
            self._tick(r, PAD[b])
            self._tick(r, PAD[b])
            for _ in range(20):
                self._tick(r)
        for _ in range(240):
            sn = self._tick(r)
            if sn.hp > hp0 + 5:
                break
        for _ in range(120):
            sn = self._tick(r)
        for _ in range(10):
            if status_bytes()[1] == 0 and self.free(self.last):
                break
            self._tick(r, PAD['TRIANGLE'])
            self._tick(r, PAD['TRIANGLE'])
            for _ in range(30):
                self._tick(r)
        for _ in range(900):
            if self.free(self.last):
                break
            self._tick(r)
        healed = self.last.hp > hp0 + 5
        self.stats['heals'] += healed
        self.log('healed' if healed else 'heal-failed', hp=round(self.last.hp, 1))
        self._done(r)


class GuidedRoute(rc.Route):
    """route_capture.Route with the monitor hooked into every tick."""

    def __init__(self, session, monitor: Monitor | None = None):
        super().__init__(session)
        self.monitor = monitor or Monitor(session)

    def raw_step(self) -> dict:
        self.s.step(1)
        self.frame_index += 1
        row = dict(self.now(), f=self.frame_index)
        self.rows.append(row)
        return row

    def step(self, n: int = 1) -> dict:
        row = None
        for _ in range(n):
            self.monitor.before_step(self)
            row = self.raw_step()
        return row

    @contextlib.contextmanager
    def calm(self):
        """The monitor watches but does not act (precise sequences)."""
        self.monitor.calm_depth += 1
        try:
            yield
        finally:
            self.monitor.calm_depth -= 1

    @contextlib.contextmanager
    def guarded(self, heal_below: float | None = None, allow=None):
        """The monitor acts (free walks between the precise parts)."""
        m = self.monitor
        was, hb, al = m.enabled, m.heal_below, m.allow
        m.enabled = True
        if heal_below is not None:
            m.heal_below = heal_below
        if allow is not None:
            m.allow = set(allow)
        try:
            yield
        finally:
            m.enabled, m.heal_below, m.allow = was, hb, al
