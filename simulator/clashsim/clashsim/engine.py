"""Deterministic Clash Royale simulator (blocks with real stats, simplified mechanics).

Modelled: elixir and the card cycle, deploy rules (own side, pockets, Miner/Goblin Drill anywhere),
movement with bridges and Hog-style river jumps, sight/range targeting, melee and projectile attacks,
splash, kamikaze units (Ice Spirit) and freeze, Tesla hiding, building lifetime decay, spawners,
death damage and death spawns, mass-weighted collisions, area spells, barrels, Fireball and The Log with knockback and
reduced crown-tower damage, king-tower activation, crowns, overtime and the tiebreak, Bandit-style
dashes (immune while dashing), Mega Knight-style leaps (splash and knockback on landing), and
Prince-style charges (double speed and special damage, broken by freeze or knockback).

Not modelled yet: other spells, inferno ramp-up, most evolutions, heroes, champions' abilities (including
the Golden Knight's chain dash), the Fisherman's hook, shields, retarget subtleties and exact
pathfinding. See README.md.
"""
from __future__ import annotations

import math
import random

from . import stats
from .rules import (BRIDGES, BRIDGE_HALF, DT, H, KING_HALF, KING_POS, PRINCESS_HALF, PRINCESS_POS,
                    RIVER_HI, RIVER_LO, W, Config)

TEAMS = ('blue', 'red')
OTHER = {'blue': 'red', 'red': 'blue'}
# Measured from the untouched level-16 towers in IL_Replay shard 0, row 4254.
TOWER_HP_BY_LEVEL = {16: {'king': 7728, 'princess': 4858}}


def clamp_x(x):
    return min(W - 0.4, max(0.4, x))


def clamp_y(y):
    return min(H - 0.4, max(0.4, y))


def side_of(y):
    return 'b' if y < RIVER_LO else 't' if y > RIVER_HI else 'r'


class Entity:
    __slots__ = ('id', 'uid', 'u', 'team', 'x', 'y', 'hp', 'max', 'dmg', 'ddmg', 'level', 'deploy',
                 'cd', 'in_range', 'target', 'locked', 'tower', 'active', 'wake', 'spawn_t', 'r', 'fly',
                 'm', 'jit', 'frozen', 'hidden', 'hide_timer', 'dead', 'card', 'dash', 'dash_cd',
                 'immune', 'land', 'slow_until', 'walked', 'charging', 'special', 'dash_dmg')

    def __init__(self, eid, uid, team, x, y, level, tower=None, deploy=True, card=None):
        u = stats.unit(uid)
        self.id, self.uid, self.u, self.team, self.x, self.y = eid, uid, u, team, x, y
        self.level, self.tower, self.card = level, tower, card
        self.hp = self.max = float(stats.at_level(u['hp'], u['rar'], level))
        if tower in TOWER_HP_BY_LEVEL.get(level, {}):
            self.hp = self.max = float(TOWER_HP_BY_LEVEL[level][tower])
        self.dmg = float(stats.at_level(u['dmg'], u['rar'], level))
        self.ddmg = float(stats.at_level(u['dd'], u['rar'], level))
        self.deploy = u['dt'] if deploy else 0.0
        self.cd = u['hs'] if uid == 'ZapMachine' else 0.0
        self.in_range, self.target, self.locked = False, None, False
        self.active = tower != 'king'
        self.wake = -1.0
        self.slow_until = 0
        self.spawn_t = u['spt']
        self.r = KING_HALF if tower == 'king' else PRINCESS_HALF if tower else u['r']
        self.fly = u['fly']
        self.m = math.inf if (u['bld'] or tower) else max(u['m'], 1)
        self.jit = ((eid * 7919) % 100) / 100 - 0.5
        self.frozen, self.hidden, self.hide_timer, self.dead = 0.0, False, 0.0, False
        # Dash and charge state. Special damages have no per-level table in the files, so they are
        # scaled by the same factor as the unit's normal damage.
        base = u['dmg'][0] if u['dmg'] and u['dmg'][0] else 0
        scale = self.dmg / base if base else 1.0
        self.dash_dmg, self.special = u['ddash'] * scale, u['dspec'] * scale
        self.dash, self.dash_cd, self.immune, self.land = None, 0.0, 0.0, 0.0
        self.walked, self.charging = 0.0, False

    @property
    def is_building(self):
        return bool(self.tower or self.u['bld'])

    @property
    def name(self):
        if self.tower:
            return 'King Tower' if self.tower == 'king' else 'Princess Tower'
        return self.u['n']


class Projectile:
    __slots__ = ('x', 'y', 'target', 'tx', 'ty', 'speed', 'dmg', 'splash', 'team', 'air', 'gnd',
                 'ctp', 'freeze', 'push', 'homing', 'kind', 'done', 'src_id')

    def __init__(self, **kw):
        for s in self.__slots__:
            setattr(self, s, kw.get(s))
        self.done = False


class Game:
    def __init__(self, deck_blue, deck_red, level_blue=11, level_red=11, config=None, seed=0,
                 *, tower_levels=None):
        self.cfg = config or Config()
        self.rules, self.knobs = self.cfg.rules, self.cfg.knobs
        self.rng = random.Random(seed)
        self.t, self.tick_n, self._next_id = 0.0, 0, 1
        self.entities: list[Entity] = []
        self.projectiles: list[Projectile] = []
        self.spell_ticks = []
        self.logs = []             # rolling Log effects
        self.events = []           # (t, kind, payload) for recorders and analysis
        self.level = {'blue': level_blue, 'red': level_red}
        self.elixir = {tm: self.rules.start_elixir for tm in TEAMS}
        self.cycle = {'blue': stats.Cycle(deck_blue, self.rng, self.rules.hand_size),
                      'red': stats.Cycle(deck_red, self.rng, self.rules.hand_size)}
        self.crowns = {tm: 0 for tm in TEAMS}
        self.winner = None
        self.over = False
        self._place_towers(tower_levels)

    # ------------------------------------------------------------------ setup
    def _mirror(self, team, y):
        return y if team == 'blue' else H - y

    def _place_towers(self, tower_levels=None):
        for tm in TEAMS:
            lv = tower_levels[tm] if tower_levels is not None else self.rules.tower_level
            for x, y in PRINCESS_POS:
                self._add('PrincessTower', tm, x, self._mirror(tm, y), lv, tower='princess', deploy=False)
            self._add('KingTower', tm, KING_POS[0], self._mirror(tm, KING_POS[1]), lv, tower='king',
                      deploy=False)

    def _add(self, uid, team, x, y, level, **kw):
        e = Entity(self._next_id, uid, team, x, y, level, **kw)
        self._next_id += 1
        self.entities.append(e)
        return e

    def spawn(self, uid, team, x, y, level=None, deploy=True):
        """Place a unit directly, ignoring elixir and deploy rules (for tests and scenarios)."""
        return self._add(uid, team, clamp_x(x), clamp_y(y), level or self.level[team], deploy=deploy)

    # ------------------------------------------------------------------ queries
    def towers(self, team=None):
        return [e for e in self.entities if e.tower and (team is None or e.team == team)]

    def _on_tower(self, x, y):
        return any(abs(e.x - x) < e.r and abs(e.y - y) < e.r for e in self.entities if e.tower)

    def can_deploy(self, team, key, x, y):
        c = stats.card(key)
        if not (0 <= x <= W and 0 <= y <= H):
            return False, 'outside the arena'
        if c['type'] == 'spell':
            return True, ''
        if self._on_tower(x, y):
            return False, 'on top of a tower'
        if key in ('miner', 'goblin-drill'):
            return True, ''
        if (y < RIVER_LO) if team == 'blue' else (y > RIVER_HI):
            return True, ''
        foe = OTHER[team]
        up = {left: any(e.tower == 'princess' and e.team == foe and ((e.x < 9) == left)
                        for e in self.entities) for left in (True, False)}
        margin = self.rules.pocket_back_margin
        in_depth = (RIVER_HI < y < H - margin) if team == 'blue' else (margin < y < RIVER_LO)
        if not in_depth:
            return False, 'not on your side'
        if key == 'royal-recruits':
            ok = not up[True] and not up[False]
        else:
            ok = not up[x < 9]
        return (True, '') if ok else (False, 'not on your side; take that lane\'s tower to open a pocket')

    def legal(self, team, key, x, y):
        if self.over:
            return False, 'the match is over'
        if key not in self.cycle[team].hand:
            return False, f'{key} is not in hand'
        if self.elixir[team] < stats.card(key)['e']:
            return False, 'not enough elixir'
        return self.can_deploy(team, key, x, y)

    # ------------------------------------------------------------------ actions
    def play(self, team, key, x, y):
        """Play a card from hand. Returns (ok, reason)."""
        ok, why = self.legal(team, key, x, y)
        if not ok:
            return False, why
        c = stats.card(key)
        self.elixir[team] -= c['e']
        self.cycle[team].play(key)
        lv = self.level[team]
        self.events.append((self.t, 'play', dict(team=team, card=key, x=x, y=y)))
        self.deploy_recorded(team, key, x, y, lv)
        return True, ''

    def deploy_recorded(self, team, key, x, y, lv, *, evolved=False):
        """Apply an accepted command without guessing the recorded hand or elixir."""
        if evolved and key not in ('goblin-barrel', 'skeletons'):
            raise ValueError(f'Unsupported evolution: {key}')
        c = stats.card(key)
        if c['type'] == 'spell':
            self._cast(team, c, x, y, lv, evolved=evolved)
        else:
            tag = key + '-ev1' if evolved else key
            self._summon(team, c['u'], c['c'], x, y, lv, tag)
            if c.get('u2') and c.get('c2'):
                self._summon(team, c['u2'], c['c2'], x, y, lv, tag, ring=1.0)

    def _summon(self, team, uid, n, x, y, lv, key, ring=None):
        u = stats.unit(uid)
        rad = ring if ring is not None else max(0.5, u['r'] * 1.4 * math.sqrt(n))
        for k in range(n):
            a = 0 if n == 1 else k / n * 2 * math.pi + 0.3
            d = 0 if n == 1 else rad
            unit = self._add(uid, team, clamp_x(x + math.cos(a) * d), clamp_y(y + math.sin(a) * d), lv, card=key)
            if key == 'goblin-barrel':
                unit.deploy = 1.1

    def _cast(self, team, c, x, y, lv, *, evolved=False):
        dmg = float(stats.at_level(c['dmg'], c['rar'], lv))
        kind = c['kind']
        if kind == 'freeze':
            self._area(team, x, y, c['radius'], dmg, True, True, -70, freeze=4)
        elif kind in ('lightning', 'earthquake', 'goblin-barrel'):
            if kind == 'goblin-barrel':
                distance = math.hypot(x - KING_POS[0], y - self._mirror(team, KING_POS[1]))
                offsets = [max(1, math.ceil(distance / c['speed'] / DT))]
            else:
                offsets = [1, 10, 20] if kind == 'lightning' else [1, 21, 41]
            hit = set()
            for ticks in offsets:
                self.spell_ticks.append((self.tick_n + ticks, kind, team, x, y, lv,
                                         dmg, c['radius'], hit, evolved))
        elif kind in ('fireball', 'rocket'):
            king = next((e for e in self.entities if e.tower == 'king' and e.team == team), None)
            sx, sy = (king.x, king.y) if king else (KING_POS[0], self._mirror(team, KING_POS[1]))
            self.projectiles.append(Projectile(
                x=sx, y=sy, target=None, tx=x, ty=y, speed=c['speed'], dmg=dmg, splash=c['radius'],
                team=team, air=True, gnd=True, ctp=c['ctp'], freeze=0, push=c['push'], homing=False,
                kind=kind, src_id=0))
        elif c['kind'] == 'log':
            direction = 1 if team == 'blue' else -1
            self.logs.append(dict(team=team, x=x, y=y, dy=direction, left=c['range'], speed=c['speed'],
                                  hw=c['radius'], hd=c['radius_y'], dmg=dmg, ctp=c['ctp'],
                                  push=c['push'], hit=set()))

    # ------------------------------------------------------------------ combat helpers
    def _gap(self, a, b):
        d = math.hypot(a.x - b.x, a.y - b.y)
        return d - (a.r + b.r if self.knobs.range_edge_to_edge else 0)

    def _can_hit(self, a, b):
        if b.team == a.team or b.hp <= 0 or b.hidden:
            return False
        if (not a.u['air']) if b.fly else (not a.u['gnd']):
            return False
        if a.u['bo'] and not b.is_building:
            return False
        return True

    def _damage(self, e, amount, ctp=0):
        if e.immune > 0 or (e.dash is not None and e.u['dimm'] > 0):
            return
        if e.tower and ctp:
            amount *= 1 + ctp / 100
        e.hp -= amount
        if e.tower == 'king' and not e.active and e.wake < 0:
            e.wake = self.knobs.king_wake_delay

    def _area(self, team, cx, cy, radius, dmg, air, gnd, ctp=0, freeze=0.0, push=0.0, tower_damage=None):
        for e in self.entities:
            if e.team == team or e.hp <= 0:
                continue
            if (not air) if e.fly else (not gnd):
                continue
            d = math.hypot(e.x - cx, e.y - cy)
            if d <= radius + e.r:
                if e.tower and tower_damage is not None:
                    self._damage(e, tower_damage)
                else:
                    self._damage(e, dmg, ctp)
                if freeze:
                    e.frozen = max(e.frozen, freeze)
                if push and e.m != math.inf:
                    ux, uy = ((e.x - cx) / d, (e.y - cy) / d) if d > 1e-6 else (0.0, 1.0)
                    e.x, e.y = clamp_x(e.x + ux * push), clamp_y(e.y + uy * push)
                    e.walked, e.charging = 0.0, False

    def _fire(self, a, t):
        u = a.u
        if a.dmg <= 0:
            return
        if a.card == 'skeletons-ev1':
            count = sum(e.team == a.team and e.card == a.card and e.hp > 0 for e in self.entities)
            if count < 8:
                self._add('Skeleton', a.team, a.x, a.y, a.level, card=a.card)
        dmg = a.dmg
        if a.charging:
            dmg = a.special or a.dmg
            self.events.append((self.t, 'charge_hit', dict(team=a.team, unit=a.uid, x=t.x, y=t.y)))
        a.walked, a.charging = 0.0, False
        if u['kam']:
            self.projectiles.append(Projectile(
                x=a.x, y=a.y, target=t, tx=t.x, ty=t.y, speed=u['ps'] or 6.0, dmg=dmg, splash=u['spl'],
                team=a.team, air=u['air'], gnd=u['gnd'], ctp=u['ctp'], freeze=u['frz'], push=0,
                homing=True, kind='unit', src_id=a.id))
            a.hp = 0
            return
        if u['ps'] > 0 and u['rng'] > 1.5:
            self.projectiles.append(Projectile(
                x=a.x, y=a.y, target=t, tx=t.x, ty=t.y, speed=u['ps'], dmg=dmg, splash=u['spl'],
                team=a.team, air=u['air'], gnd=u['gnd'], ctp=u['ctp'], freeze=u['frz'], push=0,
                homing=a.uid not in ('Princess', 'Firecracker'),
                kind='Firecracker' if a.uid == 'Firecracker' else 'unit', src_id=a.id))
            if a.uid == 'Firecracker':
                angle = math.atan2(t.y - a.y, t.x - a.x)
                a.x = clamp_x(a.x - 2 * math.cos(angle))
                a.y = clamp_y(a.y - 2 * math.sin(angle))
        elif u['spl'] > 0:
            self_centred = u['rng'] < 2
            cx, cy = (a.x, a.y) if self_centred else (t.x, t.y)
            self._area(a.team, cx, cy, u['spl'], dmg, u['air'], u['gnd'], u['ctp'], u['frz'])
        else:
            self._damage(t, dmg, u['ctp'])
            if u['frz']:
                t.frozen = max(t.frozen, u['frz'])

    # ------------------------------------------------------------------ movement
    def _waypoint(self, a, tx, ty):
        if a.fly:
            return tx, ty
        sa, st = side_of(a.y), side_of(ty)
        if not a.u['jump'] and (sa != st or sa == 'r'):
            # Stay on the current bridge. Otherwise minimize the complete route
            # to and from the two banks, instead of horizontal travel alone.
            if sa == 'r':
                bx = min(BRIDGES, key=lambda b: abs(a.x - b))
                if st == 'r' and abs(tx - bx) <= BRIDGE_HALF:
                    return tx, ty
                ty = RIVER_LO - 0.6 if st == 'b' else RIVER_HI + 0.6
                return bx + a.jit * self.knobs.bridge_jitter, ty
            near, far = (RIVER_LO, RIVER_HI) if sa == 'b' else (RIVER_HI, RIVER_LO)
            bx = min(BRIDGES, key=lambda b: math.hypot(a.x-b, a.y-near)
                     + math.hypot(tx-b, ty-far))
            direction = 1 if sa == 'b' else -1
            tx = bx + a.jit * self.knobs.bridge_jitter
            ty = near - direction * 0.4 if abs(a.x-bx) > BRIDGE_HALF-0.25 else far + direction * 0.6
        return self._avoid_buildings(a, tx, ty)

    def _avoid_buildings(self, a, tx, ty):
        # Steer along a tangent to the first solid obstacle in the next few
        # tiles. Collision resolution alone can pin a unit behind its own tower.
        dx, dy = tx-a.x, ty-a.y
        length = math.hypot(dx, dy)
        if length < 1e-9:
            return tx, ty
        ux, uy = dx/length, dy/length
        closest = min(length, 3.0)
        waypoint = (tx, ty)
        for b in self.entities:
            if not b.is_building or b is a.target or b.hp <= 0:
                continue
            x, y = b.x-a.x, b.y-a.y
            along, lateral = x*ux + y*uy, x*uy - y*ux
            radius = b.r + a.r + 0.03
            if not 0 < along < closest or abs(lateral) >= radius:
                continue
            closest = along
            dist = math.hypot(x, y)
            sine = min(1.0, radius/dist)
            cosine = math.sqrt(max(0.0, 1 - sine*sine))
            sign = 1 if lateral > 0 or (lateral == 0 and a.team == 'blue') else -1
            waypoint = (a.x + (x*cosine - sign*y*sine)/dist,
                        a.y + (y*cosine + sign*x*sine)/dist)
        return waypoint

    def _acquire_target(self, a):
        # Release an invalid lock before scanning, so defenders can switch this tick.
        sight = a.u['rng'] if a.is_building else a.u['sight']
        old = a.target
        if a.locked and old is not None and self._can_hit(a, old):
            if self._gap(a, old) <= max(sight, a.u['rng']):
                return
        a.locked = False
        best, distance = None, math.inf
        for candidate in self.entities:
            if not self._can_hit(a, candidate):
                continue
            gap = self._gap(a, candidate)
            if gap <= sight and (gap < distance or (gap == distance and candidate is old)):
                best, distance = candidate, gap
        if best is None and not a.is_building:
            best = min((b for b in self.entities if b.tower and self._can_hit(a, b)),
                       key=lambda b: math.hypot(a.x - b.x, a.y - b.y), default=None)
        if best is not old:
            a.in_range = False
        a.target = best

    def _think(self, a):
        dt, u = DT, a.u
        if a.tower and not a.active:
            return
        if a.frozen > 0:
            a.frozen -= dt
            a.walked, a.charging = 0.0, False
            return
        if a.deploy > 0:
            a.deploy = max(0.0, a.deploy - dt)
            if a.deploy < 1e-9:
                a.deploy = 0.0
            return
        if u['life'] > 0 and not a.tower:
            a.hp -= a.max / u['life'] * dt
        if u['sc'] and u['sn'] and u['spt'] > 0:
            a.spawn_t -= dt
            if a.spawn_t <= 0:
                a.spawn_t = u['spt']
                for k in range(u['sn']):
                    an = k / u['sn'] * 2 * math.pi
                    self._add(u['sc'], a.team, clamp_x(a.x + math.cos(an) * 0.9),
                              clamp_y(a.y + math.sin(an) * 0.9), a.level)
        if a.dash is None:
            self._acquire_target(a)

        if u['hide']:
            self._tesla(a)
            if a.hidden or a.hide_timer < 0:
                return

        if a.immune > 0:
            a.immune -= dt
        if a.dash is not None:
            self._dash_step(a)
            return
        if a.land > 0:
            a.land -= dt
            return
        a.dash_cd = max(0.0, a.dash_cd - dt)

        t = a.target
        if t is not None and u['dmax'] > 0 and a.dash_cd <= 0 and self._can_dash(a, t):
            self._start_dash(a, t)
            return
        if t is None:
            a.cd = max(0.0, a.cd - dt)
            a.in_range = False
            return
        g = self._gap(a, t)
        if g <= u['rng']:
            a.locked = True
            if not a.in_range:
                a.in_range = True
                # Exported load time is prepaid attack time. Sparky starts empty.
                first = max(0.0, u['hs'] - u['lt'])
                a.cd = max(a.cd, first)
            a.cd -= dt
            if a.cd <= 1e-9:
                self._fire(a, t)
                a.cd = u['hs'] or 1.0
            return
        a.in_range = False
        a.cd = max(0.0, a.cd - dt)
        if a.is_building:
            a.target, a.locked = None, False
            return
        if u['sp'] <= 0:
            return
        wx, wy = self._waypoint(a, t.x, t.y)
        dx, dy = wx - a.x, wy - a.y
        d = math.hypot(dx, dy) or 1.0
        speed = u['sp'] * (u['cmult'] if a.charging else 1.0)
        if self.tick_n < a.slow_until:
            speed *= 0.5
        s = min(d, speed * dt)
        a.x += dx / d * s
        a.y += dy / d * s
        if u['crange'] > 0 and not a.charging:
            a.walked += s
            need = self.knobs.charge_distance if self.knobs.charge_distance is not None else u['crange']
            if a.walked >= need:
                a.charging = True

    # ------------------------------------------------------------------ dashes and leaps
    def _can_dash(self, a, t):
        u = a.u
        if t.fly or t.hp <= 0 or t.hidden:
            return False
        g = self._gap(a, t)
        if not (u['dmin'] <= g <= u['dmax']):
            return False
        leap = u['dtime'] > 0
        if not leap and not self.knobs.dash_crosses_river and side_of(a.y) != side_of(t.y):
            return False
        return True

    def _start_dash(self, a, t):
        a.dash = dict(target=t, x0=a.x, y0=a.y, elapsed=0.0)
        a.locked, a.in_range = True, False
        a.walked, a.charging = 0.0, False
        self.events.append((self.t, 'dash', dict(team=a.team, unit=a.uid, x=a.x, y=a.y, tx=t.x, ty=t.y)))

    def _dash_step(self, a):
        u, d = a.u, a.dash
        t = d['target']
        if u['dtime'] > 0:
            # Leap: fixed flight time, lands where the target is, splash and knockback on landing.
            d['elapsed'] += DT
            f = min(1.0, d['elapsed'] / u['dtime'])
            tx, ty = (t.x, t.y) if t.hp > 0 else (d.get('lx', t.x), d.get('ly', t.y))
            d['lx'], d['ly'] = tx, ty
            a.x, a.y = d['x0'] + (tx - d['x0']) * f, d['y0'] + (ty - d['y0']) * f
            if f >= 1.0:
                a.dash = None
                self._area(a.team, a.x, a.y, u['drad'], a.dash_dmg, u['air'], True, u['ctp'], 0.0, u['dpush'])
                self.events.append((self.t, 'splash', dict(team=a.team, x=a.x, y=a.y, r=u['drad'],
                                                           kind='leap')))
                a.land, a.dash_cd, a.cd = u['dland'], u['dcool'], u['hs']
            return
        # Dash: straight line at dash speed, immune while dashing, damage on arrival.
        if t.hp <= 0:
            a.dash, a.dash_cd = None, u['dcool']
            return
        speed = self.knobs.dash_speed if self.knobs.dash_speed is not None else (u['jspd'] or 8.0)
        dx, dy = t.x - a.x, t.y - a.y
        dist = math.hypot(dx, dy) or 1.0
        reach = a.r + t.r + u['rng'] * 0.5
        step = min(speed * DT, max(0.0, dist - reach))
        a.x, a.y = a.x + dx / dist * step, a.y + dy / dist * step
        if dist - step <= reach + 1e-6:
            a.dash = None
            self._damage(t, a.dash_dmg, u['ctp'])
            a.immune = u['dimm']
            a.dash_cd, a.in_range, a.cd = u['dcool'], True, u['hs']

    def _tesla(self, a):
        """Hidden buildings pop up when a target comes into range and hide again after idling.
        hide_timer < 0 means emerging (cannot attack yet); > 0 counts idle time toward hiding."""
        threat = a.target is not None and self._gap(a, a.target) <= a.u['rng']
        if a.hidden:
            if threat:
                a.hidden, a.hide_timer, a.in_range = False, -a.u['up_t'], False
            return
        if a.hide_timer < 0:
            a.hide_timer = min(0.0, a.hide_timer + DT)
            return
        if threat:
            a.hide_timer = 0.0
        else:
            a.hide_timer += DT
            if a.hide_timer >= a.u['hide_t']:
                a.hidden, a.hide_timer = True, 0.0

    def _collide(self):
        ents, kn = [e for e in self.entities if e.hp > 0], self.knobs
        for _ in range(kn.collision_passes):
            for i in range(len(ents)):
                a = ents[i]
                for j in range(i + 1, len(ents)):
                    b = ents[j]
                    if a.fly != b.fly or (a.m == math.inf and b.m == math.inf):
                        continue
                    if a.dash is not None or b.dash is not None:
                        continue
                    dx, dy = b.x - a.x, b.y - a.y
                    d = math.hypot(dx, dy)
                    ov = a.r + b.r - d
                    if ov <= 0:
                        continue
                    if d < 1e-4:
                        dx, dy = (a.jit - b.jit) or 0.01, 0.01
                        d = math.hypot(dx, dy)
                    nx, ny, mv = dx / d, dy / d, ov * kn.push
                    if a.m == math.inf:
                        fa, fb = 0.0, 1.0
                    elif b.m == math.inf:
                        fa, fb = 1.0, 0.0
                    elif kn.mass_weighted:
                        fa, fb = b.m / (a.m + b.m), a.m / (a.m + b.m)
                    else:
                        fa = fb = 0.5
                    a.x -= nx * mv * fa; a.y -= ny * mv * fa
                    b.x += nx * mv * fb; b.y += ny * mv * fb
        for e in ents:
            if e.m == math.inf or e.dash is not None:
                continue
            e.x, e.y = clamp_x(e.x), clamp_y(e.y)
            if not e.fly and not e.u['jump'] and RIVER_LO < e.y < RIVER_HI:
                if not any(abs(e.x - b) <= BRIDGE_HALF for b in BRIDGES):
                    nb = min(BRIDGES, key=lambda b: abs(e.x - b))
                    if abs(e.x - nb) < BRIDGE_HALF + e.r:
                        e.x = nb + math.copysign(BRIDGE_HALF, e.x - nb)
                    else:
                        e.y = RIVER_LO if e.y < 16 else RIVER_HI

    # ------------------------------------------------------------------ projectiles and spells
    def _step_spells(self):
        pending = []
        for effect in self.spell_ticks:
            due, kind, team, x, y, level, damage, radius, hit, evolved = effect
            if due > self.tick_n + 1:
                pending.append(effect)
                continue
            if kind == 'goblin-barrel':
                self._summon(team, 'Goblin', 3, x, y, level, kind, ring=radius)
                if evolved:
                    self._summon(team, 'DecoyGoblin', 3, W-x, y, level, kind, ring=radius)
                continue
            targets = [e for e in self.entities if e.team != team and e.hp > 0
                       and math.hypot(e.x-x, e.y-y) <= radius + e.r]
            if kind == 'lightning':
                target = max((e for e in targets if e.id not in hit and not e.hidden),
                             key=lambda e: e.hp, default=None)
                if target:
                    hit.add(target.id)
                    self._damage(target, math.ceil(damage / 4) if target.tower else damage)
                    target.frozen = max(target.frozen, 0.5)
            elif kind == 'earthquake':
                for e in targets:
                    if e.fly:
                        continue
                    factor = 0.6 if e.tower else 3.5 if e.is_building else 1
                    self._damage(e, round(damage * factor))
                    e.slow_until = self.tick_n + 21
        self.spell_ticks = pending

    def _step_projectiles(self):
        for p in self.projectiles:
            if p.homing and p.target is not None and p.target.hp > 0:
                p.tx, p.ty = p.target.x, p.target.y
            dx, dy = p.tx - p.x, p.ty - p.y
            d, s = math.hypot(dx, dy), p.speed * DT
            if d > s:
                p.x += dx / d * s; p.y += dy / d * s
                continue
            p.done = True
            if p.kind == 'Firecracker':
                # Five fragments fan out from the impact. Each can hit a given
                # victim once, including the unit at the point of impact.
                angle = math.atan2(dy, dx)
                for offset in (-40, -20, 0, 20, 40):
                    theta = angle + math.radians(offset)
                    ux, uy = math.cos(theta), math.sin(theta)
                    for e in self.entities:
                        if e.team == p.team or e.hp <= 0:
                            continue
                        x, y = e.x-p.tx, e.y-p.ty
                        dist = min(5.0, max(0.0, x*ux + y*uy))
                        if math.hypot(x-dist*ux, y-dist*uy) <= e.r + p.splash:
                            self._damage(e, round(p.dmg/3) if e.tower else p.dmg)
            elif p.splash > 0:
                crown = None
                if p.kind in ('rocket', 'fireball'):
                    scaled = p.dmg * (100 + p.ctp) / 100
                    crown = math.ceil(scaled) if p.kind == 'rocket' else math.floor(scaled + 0.5)
                self._area(p.team, p.tx, p.ty, p.splash, p.dmg, p.air, p.gnd,
                           p.ctp, p.freeze, p.push, tower_damage=crown)
                self.events.append((self.t, 'splash', dict(team=p.team, x=p.tx, y=p.ty, r=p.splash,
                                                           kind=p.kind)))
            elif p.target is not None and p.target.hp > 0:
                self._damage(p.target, p.dmg, p.ctp)
                if p.freeze:
                    p.target.frozen = max(p.target.frozen, p.freeze)
        self.projectiles = [p for p in self.projectiles if not p.done]

        for lg in self.logs:
            step = min(lg['speed'] * DT, lg['left'])
            lg['y'] += lg['dy'] * step
            lg['left'] -= step
            for e in self.entities:
                if e.team == lg['team'] or e.fly or e.hp <= 0 or e.id in lg['hit']:
                    continue
                if abs(e.x - lg['x']) <= lg['hw'] + e.r and abs(e.y - lg['y']) <= lg['hd'] + e.r:
                    lg['hit'].add(e.id)
                    damage = lg['dmg']
                    if e.tower:
                        damage = round(damage * (100 + lg['ctp']) / 100)
                    self._damage(e, damage)
                    if e.m != math.inf:
                        e.y = clamp_y(e.y + lg['dy'] * lg['push'])
                        e.walked, e.charging = 0.0, False
        self.logs = [lg for lg in self.logs if lg['left'] > 1e-9]

    # ------------------------------------------------------------------ main loop
    def _elixir_rate(self):
        r = self.rules
        if self.t >= r.triple_at:
            mult = 3
        elif self.t >= r.double_at:
            mult = 2
        else:
            mult = 1
        return mult / r.elixir_period

    def step(self):
        if self.over:
            return
        dt = DT
        rate = self._elixir_rate()
        for tm in TEAMS:
            self.elixir[tm] = min(self.rules.max_elixir, self.elixir[tm] + rate * dt)
        for e in list(self.entities):
            if e.tower == 'king' and not e.active and e.wake >= 0:
                e.wake -= dt
                if e.wake <= 0:
                    e.active = True
            # Bombs and drop containers have no HP. Their deploy time is a fuse.
            if e.max == 0 and e.deploy > 0:
                e.deploy = max(0.0, e.deploy - dt)
            elif e.hp > 0:
                self._think(e)
        if self.spell_ticks:
            self._step_spells()
        self._step_projectiles()
        self._collide()
        self._resolve_deaths()
        self.tick_n += 1
        self.t = self.tick_n * dt
        self._check_end()

    def _resolve_deaths(self):
        # Resolve all damage in each wave before adding any death spawns.
        # A blast may kill an entity already visited, including a scoring tower.
        while True:
            wave = [e for e in self.entities if e.hp <= 0 and
                    not (e.max == 0 and e.deploy > 1e-9)]
            if not wave:
                return
            for e in wave:
                e.dead = True
                if e.ddmg and e.u['ddr']:
                    self._area(e.team, e.x, e.y, e.u['ddr'], e.ddmg, True, True)
            for e in wave:
                self._on_death(e)
            self.entities = [e for e in self.entities if not e.dead]

    def _on_death(self, e):
        u = e.u
        if u['ds'] and u['dsc']:
            for k in range(u['dsc']):
                if u['ds'] == 'BalloonBomb':
                    self._add('BalloonBomb', e.team, e.x, e.y, e.level)
                    continue
                an = k / u['dsc'] * 2 * math.pi + 0.8
                self._add(u['ds'], e.team, clamp_x(e.x + math.cos(an) * 0.6),
                          clamp_y(e.y + math.sin(an) * 0.6), e.level)
        self.events.append((self.t, 'death', dict(team=e.team, unit=e.uid, x=e.x, y=e.y,
                                                  tower=e.tower)))
        if e.tower:
            foe = OTHER[e.team]
            if e.tower == 'king':
                self.crowns[foe] = 3
            else:
                self.crowns[foe] = min(3, self.crowns[foe] + 1)
                king = next((k for k in self.entities if k.tower == 'king' and k.team == e.team), None)
                if king and not king.active and king.wake < 0:
                    king.wake = self.knobs.king_wake_delay

    def _check_end(self):
        r, cb, cr = self.rules, self.crowns['blue'], self.crowns['red']
        if cb >= 3 or cr >= 3:
            return self._finish('blue' if cb > cr else 'red')
        if self.t >= r.regulation and cb != cr:
            return self._finish('blue' if cb > cr else 'red')
        if self.t >= r.regulation + r.overtime:
            if cb != cr:
                return self._finish('blue' if cb > cr else 'red')
            low = {tm: min((e.hp for e in self.towers(tm)), default=0) for tm in TEAMS}
            if abs(low['blue'] - low['red']) < 1e-6:
                return self._finish(None)
            return self._finish('blue' if low['blue'] > low['red'] else 'red')

    def _finish(self, winner):
        self.over, self.winner = True, winner
        self.events.append((self.t, 'end', dict(winner=winner, crowns=dict(self.crowns))))

    # ------------------------------------------------------------------ observation
    def observe(self, team):
        """What a player can see: everything on the board, own hand and elixir, not the enemy's hand."""
        return dict(
            t=self.t, team=team, elixir=self.elixir[team], hand=list(self.cycle[team].hand),
            next=self.cycle[team].next, crowns=dict(self.crowns),
            units=[dict(id=e.id, unit=e.uid, team=e.team, x=e.x, y=e.y, hp=e.hp, max=e.max,
                        tower=e.tower, deploying=e.deploy > 0, frozen=e.frozen > 0, hidden=e.hidden)
                   for e in self.entities])

    def run(self, policies, recorder=None, max_time=None):
        """Play until the match ends. `policies` maps team -> object with act(game, team)."""
        limit = max_time or (self.rules.regulation + self.rules.overtime + 1)
        if recorder:
            recorder.capture(self)
        while not self.over and self.t < limit:
            for tm in TEAMS:
                act = policies[tm].act(self, tm) if policies.get(tm) else None
                if act:
                    self.play(tm, *act)
            self.step()
            if recorder:
                recorder.capture(self)
        return self.winner
