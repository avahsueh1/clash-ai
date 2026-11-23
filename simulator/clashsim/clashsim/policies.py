"""Baseline policies. A policy is any object with act(game, team) -> (card_key, x, y) or None.

These exist to exercise the engine and to serve as fixed opponents, not to play well.
"""
import math
import random

from . import stats
from .engine import OTHER
from .rules import BRIDGES, RIVER_HI, RIVER_LO

DECKS = {
    'xbow-3.0': ['x-bow', 'tesla', 'knight', 'archers', 'ice-spirit', 'skeletons', 'fireball', 'the-log'],
    'hog-2.6': ['hog-rider', 'musketeer', 'cannon', 'ice-golem', 'ice-spirit', 'skeletons', 'fireball',
                'the-log'],
}


def own_y(team, y):
    """Convert a y measured from the team's own back edge into arena coordinates."""
    return y if team == 'blue' else 32.0 - y


class RandomPolicy:
    """Plays a random affordable card at a random legal spot, on average every `mean_wait` seconds."""

    def __init__(self, seed=0, mean_wait=3.0):
        self.rng, self.p = random.Random(seed), 0.05 / mean_wait

    def act(self, g, team):
        if self.rng.random() > self.p:
            return None
        hand = [k for k in g.cycle[team].hand if stats.card(k)['e'] <= g.elixir[team]]
        if not hand:
            return None
        key = self.rng.choice(hand)
        if stats.card(key)['type'] == 'spell':
            foes = [e for e in g.entities if e.team != team]
            e = self.rng.choice(foes)
            return key, e.x, e.y
        for _ in range(20):
            x, y = self.rng.uniform(0.5, 17.5), own_y(team, self.rng.uniform(0.5, 14.5))
            if g.can_deploy(team, key, x, y)[0]:
                return key, x, y
        return None


class HeuristicPolicy:
    """A simple rule-based player: defends threats on its side, spells clumps, pushes at high elixir."""

    WIN_CONDITIONS = ('x-bow', 'hog-rider', 'giant', 'golem', 'balloon', 'royal-giant', 'miner')

    def __init__(self, think_every=0.5, push_at=9.0, seed=0):
        self.every, self.push_at = think_every, push_at
        self.next_t = 0.0
        self.rng = random.Random(seed)

    def act(self, g, team):
        if g.t < self.next_t:
            return None
        self.next_t = g.t + self.every
        hand = [k for k in g.cycle[team].hand if stats.card(k)['e'] <= g.elixir[team]]
        if not hand:
            return None
        foe = OTHER[team]
        mine = (lambda y: y < RIVER_HI + 1) if team == 'blue' else (lambda y: y > RIVER_LO - 1)
        threats = [e for e in g.entities if e.team == foe and not e.tower and mine(e.y) and e.hp > 0]

        spell = self._spell(g, team, hand)
        if spell:
            return spell
        if threats:
            return self._defend(g, team, hand, threats)
        if g.elixir[team] >= self.push_at:
            return self._push(g, team, hand)
        return None

    def _spell(self, g, team, hand):
        foes = [e for e in g.entities if e.team != team and not e.tower and e.deploy <= 0]
        if 'fireball' in hand and foes:
            best = max(foes, key=lambda c: sum(e.max for e in foes if math.hypot(e.x - c.x, e.y - c.y) < 2.5))
            value = sum(e.max for e in foes if math.hypot(e.x - best.x, e.y - best.y) < 2.5)
            if value >= 900:
                return 'fireball', best.x, best.y
        if 'the-log' in hand:
            small = [e for e in foes if not e.fly and e.max <= 300]
            if len(small) >= 2:
                c = small[0]
                back = -2.0 if team == 'blue' else 2.0
                return 'the-log', c.x, c.y + back
        return None

    def _defend(self, g, team, hand, threats):
        th = min(threats, key=lambda e: abs(e.y - own_y(team, 0)))
        troops = [k for k in hand if stats.card(k)['type'] != 'spell' and k not in self.WIN_CONDITIONS]
        if not troops:
            return None
        buildings = [k for k in troops if stats.card(k)['type'] == 'building']
        if th.u['bo'] and buildings:
            key = buildings[0]
            x, y = 9.0, own_y(team, 10.5)
        else:
            key = min(troops, key=lambda k: stats.card(k)['e'])
            tx = 3.5 if th.x < 9 else 14.5
            x, y = (th.x + tx) / 2, own_y(team, 9.0)
        if g.can_deploy(team, key, x, y)[0]:
            return key, x, y
        return None

    def _push(self, g, team, hand):
        foe = OTHER[team]
        towers = [e for e in g.towers(foe) if e.tower == 'princess']
        lane = min(towers, key=lambda e: e.hp).x if towers else 9.0
        bx = min(BRIDGES, key=lambda b: abs(b - lane))
        if 'x-bow' in hand:
            return 'x-bow', bx, own_y(team, 13.0)
        if 'hog-rider' in hand:
            return 'hog-rider', bx, own_y(team, 14.0)
        troops = [k for k in hand if stats.card(k)['type'] == 'troop']
        if troops:
            return self.rng.choice(troops), bx, own_y(team, 12.0)
        return None
