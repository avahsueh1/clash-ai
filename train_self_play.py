"""Tune a small policy against earlier policies in the offline simulator."""

import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "simulator" / "clashsim"))
from clashsim import DECKS, Game, HeuristicPolicy

BASELINE = (9.0, 0.0, 0.0, 0.5)
BOUNDS = ((5.0, 10.0), (-2.0, 2.0), (-2.0, 2.0), (0.2, 1.0))
PARAMETERS = ("push_threshold", "crown_gap_weight", "late_game_weight", "decision_interval")


class AdaptivePolicy(HeuristicPolicy):
    def __init__(self, parameters, seed):
        self.threshold, self.crown_weight, self.late_weight, interval = parameters
        super().__init__(think_every=interval, seed=seed)

    def act(self, game, team):
        opponent = "red" if team == "blue" else "blue"
        crown_gap = game.crowns[team] - game.crowns[opponent]
        progress = min(1.0, game.t / game.rules.regulation)
        self.push_at = max(0.0, min(10.0, self.threshold + self.crown_weight * crown_gap
                                   + self.late_weight * progress))
        return super().act(game, team)


def score(candidate, opponent, seed):
    """Play both seats on the same seed, with the deck attached to its seat."""
    points = 0.0
    for seat in ("blue", "red"):
        game = Game(DECKS["hog-2.6"], DECKS["xbow-3.0"], seed=seed)
        policies = {
            team: AdaptivePolicy(candidate if team == seat else opponent, seed * 2 + i)
            for i, team in enumerate(("blue", "red"))
        }
        winner = game.run(policies)
        points += 0.5 if winner is None else float(winner == seat)
    return points


def mutate(parameters, rng):
    return tuple(
        max(low, min(high, value + rng.gauss(0, (high - low) / 5)))
        for value, (low, high) in zip(parameters, BOUNDS)
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--generations", type=int, default=4)
    parser.add_argument("--output", type=Path, default=ROOT / "self-play-results.json")
    args = parser.parse_args()
    if args.generations < 1:
        parser.error("--generations must be positive")

    rng = random.Random(42)
    pool = [BASELINE]
    history = []
    games = 0
    for generation in range(args.generations):
        parent = pool[-1]
        candidates = [parent] + [mutate(parent, rng) for _ in range(4)]
        opponents = pool[-3:]
        seeds = range(2 * generation, 2 * generation + 2)
        scores = [
            sum(score(candidate, opponent, seed) for opponent in opponents for seed in seeds)
            for candidate in candidates
        ]
        match_count = len(opponents) * len(seeds) * 2
        games += match_count * len(candidates)
        best = max(range(len(candidates)), key=scores.__getitem__)
        champion = candidates[best]
        if champion not in pool:
            pool.append(champion)
        history.append({"generation": generation + 1, "matches_per_candidate": match_count,
                        "selected_score": scores[best], "updated": champion != parent})

    held_out_seeds = range(2 * args.generations + 1000, 2 * args.generations + 1012)
    result = {
        "policy": dict(zip(PARAMETERS, pool[-1])),
        "training_matches": games,
        "generations": history,
        "held_out_matches_vs_baseline": 2 * len(held_out_seeds),
        "held_out_points_vs_baseline": sum(score(pool[-1], BASELINE, seed) for seed in held_out_seeds),
        "scope": "Simulation only. The policy tunes decision timing and aggression over scripted actions.",
    }
    output = json.dumps(result, indent=2)
    args.output.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
