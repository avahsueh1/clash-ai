"""Play one match between two baseline policies and save a log for viewer/index.html.

usage: python scripts/demo_match.py [--blue xbow-3.0] [--red hog-2.6] [--seed 1] [--out logs/demo.json]
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clashsim import DECKS, Game, HeuristicPolicy, Recorder  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument('--blue', default='xbow-3.0', choices=DECKS)
ap.add_argument('--red', default='hog-2.6', choices=DECKS)
ap.add_argument('--seed', type=int, default=1)
ap.add_argument('--out', default='logs/demo.json')
a = ap.parse_args()

g = Game(DECKS[a.blue], DECKS[a.red], seed=a.seed)
rec = Recorder()
t0 = time.time()
g.run({'blue': HeuristicPolicy(seed=a.seed), 'red': HeuristicPolicy(seed=a.seed + 1)}, recorder=rec)
Path(a.out).parent.mkdir(parents=True, exist_ok=True)
rec.save(a.out, g, decks={'blue': DECKS[a.blue], 'red': DECKS[a.red]})
print(f'{a.blue} (blue) vs {a.red} (red): winner {g.winner}, crowns {g.crowns}, '
      f'{g.t:.1f}s of match in {time.time() - t0:.2f}s -> {a.out}')
