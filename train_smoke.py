"""Train a small win-probability model on bundled heuristic matches."""

import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "simulator" / "clashsim"))
from clashsim import DECKS, Game, HeuristicPolicy

FEATURES = ["bias", "time_fraction", "elixir_fraction", "crown_gap", "tower_hp_gap"]


def probability(weights, features):
    score = sum(weight * feature for weight, feature in zip(weights, features))
    return 1 / (1 + math.exp(-score))


def simulate(seed):
    blue, red = ("hog-2.6", "xbow-3.0") if seed % 2 else ("xbow-3.0", "hog-2.6")
    game = Game(DECKS[blue], DECKS[red], seed=seed)
    policies = {
        side: HeuristicPolicy(seed=seed * 2 + index, push_at=8 + (seed + index) % 3)
        for index, side in enumerate(("blue", "red"))
    }
    rows = []
    tick = 0
    while not game.over:
        if tick % 100 == 0:
            obs = game.observe("blue")
            hp_gap = sum(
                (1 if unit["team"] == "blue" else -1) * unit["hp"] / unit["max"]
                for unit in obs["units"] if unit["tower"]
            ) / 3
            rows.append([
                1, obs["t"] / (game.rules.regulation + game.rules.overtime),
                obs["elixir"] / 10, (obs["crowns"]["blue"] - obs["crowns"]["red"]) / 3,
                hp_gap,
            ])
        for side, policy in policies.items():
            action = policy.act(game, side)
            if action:
                game.play(side, *action)
        game.step()
        tick += 1
    return [(features, int(game.winner == "blue")) for features in rows] if game.winner in policies else []


def main():
    train = [row for seed in range(16) for row in simulate(seed)]
    test = [row for seed in range(16, 24) for row in simulate(seed)]
    weights = [0.0] * len(FEATURES)
    rng = random.Random(0)
    for _ in range(60):
        rng.shuffle(train)
        for features, target in train:
            error = probability(weights, features) - target
            for index, feature in enumerate(features):
                weights[index] -= 0.05 * error * feature
    prior = sum(target for _, target in train) / len(train)
    result = {
        "feature_names": FEATURES,
        "weights": weights,
        "train_seeds": [0, 15],
        "test_seeds": [16, 23],
        "train_snapshots": len(train),
        "test_snapshots": len(test),
        "test_brier": sum((probability(weights, x) - y) ** 2 for x, y in test) / len(test),
        "constant_baseline_brier": sum((prior - y) ** 2 for _, y in test) / len(test),
    }
    output = ROOT / "training-smoke.json"
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
