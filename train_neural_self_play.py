"""Train and evaluate a neural card-and-placement policy in the offline simulator."""

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "simulator" / "clashsim"))
from clashsim import DECKS, Game, HeuristicPolicy, stats
from clashsim.policies import own_y

SIDES = ("blue", "red")
CARDS = ("wait", *sorted(set(DECKS["hog-2.6"] + DECKS["xbow-3.0"])))
CATALOG = stats.cards()
TILES = ((3.5, 13), (14.5, 13), (3.5, 14), (14.5, 14), (3.5, 9), (14.5, 9),
         (9, 10.5), (7.5, 11.5), (10.5, 11.5), (3.5, 4.5), (14.5, 4.5))
FEATURES = 14 + len(CARDS)
HIDDEN = 20


def options(game, team):
    """Build legal joint actions and features using only visible board information."""
    foe = "red" if team == "blue" else "blue"
    enemies = [unit for unit in game.entities if unit.team == foe and not unit.tower and unit.hp > 0]
    threats = [unit for unit in enemies if own_y(team, unit.y) < 18]
    nearest = min(threats, key=lambda unit: own_y(team, unit.y), default=None)
    friendly = sum(unit.hp for unit in game.entities if unit.team == team and not unit.tower)
    hp = {side: sum(unit.hp / unit.max for unit in game.towers(side)) / 3 for side in SIDES}
    state = (game.elixir[team] / 10, min(game.t / 300, 1), hp[team], hp[foe],
             (game.crowns[team] - game.crowns[foe]) / 3, min(friendly / 3000, 2),
             min(sum(unit.hp for unit in threats) / 3000, 2))
    actions = [None]
    rows = [[*state, *([0.0] * 7), *[float(key == "wait") for key in CARDS]]]
    for key in game.cycle[team].hand:
        card = CATALOG[key]
        if card["e"] > game.elixir[team]:
            continue
        if card["type"] == "spell":
            targets = sorted(enemies, key=lambda unit: own_y(team, unit.y))[:8] + game.towers(foe)
            offset = -2 if key == "the-log" else 0
            positions = [(unit.x, own_y(team, unit.y) + offset) for unit in targets]
        else:
            positions = list(TILES)
            if nearest is not None:
                lane = 3.5 if nearest.x < 9 else 14.5
                positions.append(((nearest.x + lane) / 2, 9))
        for x, y in dict.fromkeys(positions):
            world_y = own_y(team, y)
            if not game.can_deploy(team, key, x, world_y)[0]:
                continue
            enemy_distance = min((abs(unit.x - x) + abs(unit.y - world_y) for unit in enemies),
                                 default=32)
            lane_pressure = sum(unit.hp for unit in threats if (unit.x < 9) == (x < 9))
            rows.append([*state, x / 18, y / 32, card["e"] / 10, min(enemy_distance / 32, 1),
                         min(lane_pressure / 3000, 2), float(x < 9), 1.0,
                         *[float(name == key) for name in CARDS]])
            actions.append((key, x, world_y))
    return actions, np.asarray(rows)


class Network:
    def __init__(self, rng, weights=None):
        self.weights = weights if weights is not None else [
            rng.normal(0, 0.2, (FEATURES, HIDDEN)), np.zeros(HIDDEN), rng.normal(0, 0.2, HIDDEN)
        ]

    def forward(self, features):
        matrix, bias, head = self.weights
        hidden = np.tanh(features @ matrix + bias)
        return hidden, hidden @ head

    def learn_example(self, features, target, rate):
        hidden, logits = self.forward(features)
        error = np.exp(logits - logits.max())
        error /= error.sum()
        error[target] -= 1
        matrix, bias, head = self.weights
        delta = (error[:, None] * head) * (1 - hidden ** 2)
        matrix -= rate * (features.T @ delta)
        bias -= rate * delta.sum(axis=0)
        head -= rate * (hidden.T @ error)

    def mutate(self, rng, scale):
        return Network(rng, [weight + rng.normal(0, scale, weight.shape) for weight in self.weights])


class NeuralPolicy:
    def __init__(self, network):
        self.network = network
        self.next_tick = 0

    def act(self, game, team):
        if game.tick_n < self.next_tick:
            return None
        self.next_tick = game.tick_n + 10
        actions, features = options(game, team)
        return actions[int(self.network.forward(features)[1].argmax())]


def new_game(seed):
    return Game(DECKS["hog-2.6"], DECKS["xbow-3.0"], seed=seed)


def demonstrations():
    samples = []
    for seed in range(6):
        game = new_game(seed)
        policies = {team: HeuristicPolicy(seed=seed * 2 + i) for i, team in enumerate(SIDES)}
        while not game.over:
            for team, policy in policies.items():
                if game.t < policy.next_t:
                    continue
                choice = policy.act(game, team)
                actions, features = options(game, team)
                if choice in actions:
                    samples.append((features, actions.index(choice)))
                if choice is not None:
                    game.play(team, *choice)
            game.step()
    return samples


def matches(candidate, opponent, seeds):
    results = Counter()
    for seed in seeds:
        for seat in SIDES:
            game = new_game(seed)
            policies = {
                team: NeuralPolicy(candidate) if team == seat else (
                    NeuralPolicy(opponent) if opponent is not None else HeuristicPolicy(seed=seed * 2 + i)
                )
                for i, team in enumerate(SIDES)
            }
            winner = game.run(policies)
            results[f"{seat}_{'win' if winner == seat else 'draw' if winner is None else 'loss'}"] += 1
    return {team: {outcome: results[f"{team}_{outcome}"] for outcome in ("win", "draw", "loss")}
            for team in SIDES}


def points(results):
    return sum(record["win"] + 0.5 * record["draw"] for record in results.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--generations", type=int, default=6)
    parser.add_argument("--eval-seeds", type=int, default=16)
    parser.add_argument("--output", type=Path, default=ROOT / "neural-self-play-results.json")
    args = parser.parse_args()
    if min(args.generations, args.eval_seeds) < 1:
        parser.error("generation and evaluation counts must be positive")
    rng = np.random.default_rng(42)
    initial = Network(rng)
    examples = demonstrations()
    for _ in range(10):
        for i in rng.permutation(len(examples)):
            features, target = examples[i]
            initial.learn_example(features, target, 0.025 if target else 0.01)
    pool = [initial]
    history = []
    training_matches = 0
    for generation in range(args.generations):
        parent = pool[-1]
        opponents = (parent, pool[max(0, len(pool) - 3)]) if len(pool) > 1 else (parent, None)
        seeds = range(100 + 2 * generation, 102 + 2 * generation)
        candidates = [parent] + [parent.mutate(rng, scale) for scale in (0.06, 0.12, 0.20, 0.30)]
        scores = [sum(points(matches(candidate, opponent, seeds)) for opponent in opponents)
                  for candidate in candidates]
        training_matches += len(candidates) * len(opponents) * len(seeds) * 2
        selected = int(np.argmax(scores))
        if selected:
            pool.append(candidates[selected])
        history.append({"generation": generation + 1, "parent_points": scores[0],
                        "selected_points": scores[selected], "updated": bool(selected)})
        print(json.dumps(history[-1]), flush=True)
    seeds = range(10000, 10000 + args.eval_seeds)
    result = {
        "training_matches": training_matches, "demonstration_decisions": len(examples),
        "training_history": history, "evaluation_seed_start": seeds.start,
        "evaluation_seed_count": len(seeds), "decks_by_seat": dict(zip(SIDES, ("hog-2.6", "xbow-3.0"))),
        "imitation_vs_scripted": matches(initial, None, seeds),
        "self_play_vs_scripted": matches(pool[-1], None, seeds),
        "card_order": CARDS, "weights": [weight.tolist() for weight in pool[-1].weights],
    }
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print({key: value for key, value in result.items() if key != "weights"}, flush=True)


if __name__ == "__main__":
    main()
