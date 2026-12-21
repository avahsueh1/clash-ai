# clashsim

A deterministic Clash Royale simulator for training and evaluating policies. Cards are blocks with
their real stats (from RoyaleAPI's cr-api-data), and the mechanics that aren't in the game files are
exposed as knobs to fit from video. Pure Python standard library; no dependencies.

## Quick start

```
python scripts/demo_match.py                 # X-Bow 3.0 vs Hog 2.6, writes logs/demo.json
python tests/test_engine.py                  # mechanic tests (or: pytest)
python -m http.server 8000                   # then open http://localhost:8000/viewer/index.html?log=../logs/demo.json
```

You can also open `viewer/index.html` directly and drag a log onto it.

```python
from clashsim import Game, DECKS, HeuristicPolicy, Recorder

g = Game(DECKS['xbow-3.0'], DECKS['hog-2.6'], seed=0)
g.play('blue', 'x-bow', 3.5, 13.0)          # returns (ok, reason); checks hand, elixir and deploy rules
g.step()                                     # one tick = 0.05 s
obs = g.observe('blue')                      # public information only: no enemy hand or elixir
g.run({'blue': HeuristicPolicy(), 'red': HeuristicPolicy(seed=1)}, recorder=Recorder())
```

## Layout

| Path | What it is |
| :--- | :--- |
| `clashsim/engine.py` | The simulator: units, towers, spells, elixir, cycle, collisions, scoring |
| `clashsim/rules.py` | Arena geometry, match rules (`Rules`) and physics guesses (`Knobs`) |
| `clashsim/stats.py` | Stats loading, rarity-aware level lookup, the card cycle |
| `clashsim/policies.py` | Decks and baseline policies (random-legal, simple heuristic) |
| `clashsim/recorder.py` | Writes matches as compact JSON for the viewer |
| `clashsim/data/card_stats.json` | Built by `scripts/build_stats.py` from cr-api-data |
| `viewer/index.html` | Replay viewer with scrubbing, hands, elixir and a play feed |
| `tests/test_engine.py` | One test per mechanic (19 tests) |

Coordinates are tiles: x 0–18, y 0–32, blue at the bottom, river at y 15–17.

## Modelled

Elixir (1x, 2x, 3x) and the 4-card hand with cycle; deploy rules (own side, pockets after a tower falls,
Royal Recruits needing both, Miner and Goblin Drill anywhere, spells anywhere); sight and range
targeting with building-only units; melee, projectiles and splash; Ice Spirit's kamikaze freeze; Tesla
hiding and popping up; X-Bow's 3.5 s deploy and 11.5-tile range; building lifetime decay; spawners;
death damage and death spawns; mass-weighted collision pushing; bridges and the Hog Rider's river jump;
Fireball (flies from your king tower, splash, knockback, 25% replay-era crown-tower damage) and The Log (rolls
10.1 tiles, ground only, hits each unit once, pushback, 20% crown-tower damage); king activation on
damage or on losing a princess tower; crowns, overtime and the lowest-tower tiebreak.

Dashes and charges: the Bandit dashes at a target 3.5–6 tiles away, takes no damage while dashing and
deals dash damage on arrival (0.8 s cooldown); the Mega Knight leaps at a target 3.5–5 tiles away,
lands after 0.8 s with splash damage and knockback, then pauses 0.3 s; the Prince, Dark Prince,
Battle Ram and Ram Rider's ram charge after walking a set distance, move at double speed and deal
special damage on the next hit, and lose the charge when frozen or knocked back. The files give dash
and charge damage only at level 1, so the engine scales them by the same factor as the unit's normal
damage.

## Not modelled yet

Remaining spells, inferno ramp-up, most evolutions, heroes and champion abilities (including the Golden Knight's
chain dash), the Fisherman's hook, shields, the king tower's start-up time (a knob, default 0), real
pathfinding and retarget subtleties.

## Knobs to fit from video (`clashsim.rules.Knobs`)

`push` (overlap resolved per tick), `mass_weighted`, `range_edge_to_edge`, `king_wake_delay`,
`bridge_jitter`, `collision_passes`, and for dashes and charges:

| Knob | Current value | What to measure |
| :--- | :--- | :--- |
| `dash_speed` | 8.3 tiles/s (files' `jump_speed` / 60, unverified) | How fast the Bandit crosses the gap: time from dash start to hit over the distance covered |
| `dash_crosses_river` | False | Whether a Bandit on one side ever dashes to a target across the river |
| `charge_distance` | 3.0 tiles (files' `charge_range` / 100, unverified) | How far a Prince walks before the charge visibly starts |

Also worth checking in the same clips: how long the Bandit stays immune (the engine assumes the whole
dash, plus the files' 0.1 s after landing), and whether the Mega Knight's leap can cross the river
(the engine allows it).

## Check against the current game

- Stats come from cr-api-data, which stopped updating in October 2023: balance changes since then and
  newer cards are missing. Card HP/damage at level 11 match known values in the tests; tower HP has
  not been checked.
- Projectile and Log speeds use the same conversion as walking speed (game units / 60 = tiles per
  second). Fireball therefore takes about 2.3 s from king tower to the enemy princess tower. Measure it.
- Overtime length, when triple elixir starts, and the pocket's depth are marked VERIFY in `rules.py`.

## Next steps

1. `data/`: download VanguardX101/IL_Replay, filter games with X-Bow 3.0, replay their actions in the
   engine and compare recorded tower damage and results with the simulation.
2. `policy/`: imitation model (play or wait, which card, which tile) trained on those replays.
3. `selfplay/`: PPO against a pool of past policies with a leash to the imitation policy that loosens
   where the simulator has been verified.
4. Speed: vectorise the engine (NumPy or JAX) once the rules settle.


## Replay calibration

The supplemental card tables in `clashsim/replay_stats.py` apply to all games.
The engine also supports Rocket, Lightning, Freeze, Earthquake, Goblin Barrel and Berserker.
Use `Game.deploy_recorded(..., evolved=True)` for evolved Goblin Barrel or Skeletons.
The replay validator handles form inference. Ordinary hand play uses base forms.
See [the offline audit](../../PHYSICS_AUDIT.md) for the balance assumptions and test results.
