"""Arena geometry, match rules and tunable physics knobs.

Coordinates are in tiles. x runs 0..18 left to right; y runs 0..32 from the blue (bottom) player's
back edge to the red (top) player's back edge. The river covers 15 <= y <= 17.

Everything in `Knobs` is a guess that is NOT in the game files; these are the values to fit from video.
Everything in `Rules` is believed correct but should be re-checked against the current game, because
Supercell changes match rules from time to time (the values marked VERIFY especially).
"""
from __future__ import annotations

from dataclasses import dataclass, field

W, H = 18.0, 32.0
RIVER_LO, RIVER_HI = 15.0, 17.0
BRIDGES = (3.5, 14.5)       # bridge centre x
BRIDGE_HALF = 1.0           # half-width of a bridge in tiles
DT = 0.05                   # seconds per tick (20 ticks/s)

# Tower centres for blue; red mirrors y -> H - y. Half-size of the square footprint in tiles.
PRINCESS_POS = ((3.5, 6.5), (14.5, 6.5))
KING_POS = (9.0, 3.0)
PRINCESS_HALF, KING_HALF = 1.5, 2.0


@dataclass
class Rules:
    start_elixir: float = 5.0
    max_elixir: float = 10.0
    elixir_period: float = 2.8          # seconds per elixir at 1x
    double_at: float = 120.0            # double elixir starts (seconds elapsed)
    regulation: float = 180.0
    overtime: float = 120.0             # VERIFY: overtime length
    triple_at: float = 240.0            # VERIFY: when overtime switches to 3x elixir
    hand_size: int = 4
    tower_level: int = 11
    pocket_back_margin: float = 6.0     # VERIFY: pocket stops this many tiles from the enemy back edge


@dataclass
class Knobs:
    push: float = 0.5                   # fraction of an overlap resolved per tick
    mass_weighted: bool = True          # heavier unit gets pushed less
    range_edge_to_edge: bool = True     # attack range measured between collision edges
    king_wake_delay: float = 0.0        # seconds from activation trigger to the king's first shot
    bridge_jitter: float = 0.6          # spread of units across the bridge width
    collision_passes: int = 2
    # Dashes and charges. None means "use the value derived from the game files", which is unverified.
    dash_speed: float | None = None       # MEASURE: Bandit dash speed in tiles/s (files: jump_speed/60 = 8.3)
    dash_crosses_river: bool = False      # MEASURE: can a Bandit dash over the river?
    charge_distance: float | None = None  # MEASURE: tiles walked before a charge starts (files: 3.0 for Prince)


@dataclass
class Config:
    rules: Rules = field(default_factory=Rules)
    knobs: Knobs = field(default_factory=Knobs)
