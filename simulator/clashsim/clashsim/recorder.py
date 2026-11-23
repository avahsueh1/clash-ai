"""Records a match as compact JSON for viewer/index.html.

Format (version 1):
  meta:   decks, levels, winner, crowns, duration, frame interval
  names:  unit display names; frames refer to them by index
  frames: [t, [elixir_blue, elixir_red], [crowns_blue, crowns_red], hands, entities, projectiles, logs]
     hands:       [[blue hand], blue next, [red hand], red next]
     entity:      [id, name_index, team(0 blue, 1 red), x, y, hp, max_hp, radius, flags]
     flags bits:  1 flying, 2 tower, 4 king, 8 building, 16 deploying, 32 frozen, 64 hidden, 128 inactive,
                  256 dashing or leaping, 512 charging
     projectile:  [x, y, team, kind(0 unit, 1 fireball)]
     log:         [x, y, half_width, half_depth, team]
  events: [t, kind, payload] for plays, splashes, deaths and the end of the match
"""
import json

from .engine import TEAMS


class Recorder:
    def __init__(self, every=2):
        self.every = every
        self.frames, self.names, self._idx = [], [], {}

    def _name(self, e):
        n = e.name
        if n not in self._idx:
            self._idx[n] = len(self.names)
            self.names.append(n)
        return self._idx[n]

    def capture(self, g):
        if g.tick_n % self.every and not g.over:
            return
        ents = []
        for e in g.entities:
            f = (1 if e.fly else 0) | (2 if e.tower else 0) | (4 if e.tower == 'king' else 0) \
                | (8 if e.is_building else 0) | (16 if e.deploy > 0 else 0) | (32 if e.frozen > 0 else 0) \
                | (64 if e.hidden else 0) | (128 if (e.tower and not e.active) else 0) \
                | (256 if e.dash is not None else 0) | (512 if e.charging else 0)
            ents.append([e.id, self._name(e), TEAMS.index(e.team), round(e.x, 2), round(e.y, 2),
                         round(max(e.hp, 0)), round(e.max), round(e.r, 2), f])
        projs = [[round(p.x, 2), round(p.y, 2), TEAMS.index(p.team), 1 if p.kind == 'fireball' else 0]
                 for p in g.projectiles]
        logs = [[round(l['x'], 2), round(l['y'], 2), l['hw'], l['hd'], TEAMS.index(l['team'])] for l in g.logs]
        hands = [list(g.cycle['blue'].hand), g.cycle['blue'].next, list(g.cycle['red'].hand), g.cycle['red'].next]
        self.frames.append([round(g.t, 2), [round(g.elixir['blue'], 2), round(g.elixir['red'], 2)],
                            [g.crowns['blue'], g.crowns['red']], hands, ents, projs, logs])

    def to_dict(self, g, decks=None):
        return dict(version=1, meta=dict(decks=decks, levels=g.level, winner=g.winner, crowns=g.crowns,
                                         duration=round(g.t, 2), dt=0.05 * self.every),
                    names=self.names, frames=self.frames,
                    events=[[round(t, 2), k, p] for t, k, p in g.events])

    def save(self, path, g, decks=None):
        with open(path, 'w') as f:
            json.dump(self.to_dict(g, decks), f, separators=(',', ':'))
