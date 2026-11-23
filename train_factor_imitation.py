"""Train separate play/wait, card, and placement heads on simulator decisions."""

import argparse
import json
from pathlib import Path

from train_neural_self_play import (
    CARDS, CATALOG, ROOT, SIDES, HeuristicPolicy, Network, new_game, np, options, own_y,
)

VERSION = "clash-decision-v1"
TRAIN_SEEDS = range(30000, 30012)
TUNE_SEEDS = range(30100, 30104)
AUDIT_SEEDS = range(30200, 30206)
MATCH_SEEDS = range(10000, 10016)


def decision(game, team, choice=None):
    actions, _ = options(game, team)
    return {
        "schema": VERSION, "tick": game.tick_n, "state": game.observe(team),
        "legal_plays": actions[1:], "target": choice,
    }


def examples(seeds):
    for seed in seeds:
        game = new_game(seed)
        teachers = {side: HeuristicPolicy(seed=seed * 2 + i) for i, side in enumerate(SIDES)}
        while not game.over:
            for side, teacher in teachers.items():
                if game.t < teacher.next_t:
                    continue
                action = teacher.act(game, side)
                if action is not None and not game.legal(side, *action)[0]:
                    action = None
                yield {"match_seed": seed, **decision(game, side, action)}
                if action is not None:
                    game.play(side, *action)
            game.step()


def encode(record):
    state = record["state"]
    team = state["team"]
    units = state["units"]
    enemies = [u for u in units if u["team"] != team and not u["tower"] and u["hp"] > 0]
    threats = [u for u in enemies if own_y(team, u["y"]) < 18]
    nearest = min(threats, key=lambda u: own_y(team, u["y"]), default=None)
    visible = []
    for friendly in (True, False):
        group = [u for u in units if (u["team"] == team) == friendly]
        for lane in (False, True):
            lane_units = [u for u in group if (u["x"] >= 9) == lane]
            visible.extend([
                sum(u["hp"] / u["max"] for u in lane_units if u["tower"] == "princess"),
                min(sum(u["hp"] for u in lane_units if not u["tower"]) / 3000, 2),
            ])
    plays = [tuple(action) for action in record["legal_plays"]]
    cards = list(dict.fromkeys(action[0] for action in plays))
    state_features = [
        state["elixir"] / 10, state["t"] / 300, float(bool(threats)),
        (state["crowns"][team] - state["crowns"]["red" if team == "blue" else "blue"]) / 3,
        len(threats) / 8, own_y(team, nearest["y"]) / 32 if nearest else 1,
        float(nearest is not None and nearest["unit"] in {"HogRider", "Xbow"}),
        *visible, *[float(key in state["hand"]) for key in CARDS[1:]],
        *[float(key == state["next"]) for key in CARDS[1:]],
    ]
    timing = np.asarray([[*state_features, 0], [*state_features, 1]])
    card_rows = np.asarray([
        [*state_features, CATALOG[key]["e"] / 10, *[float(key == name) for name in CARDS[1:]]]
        for key in cards
    ])
    placement = np.asarray([
        [*card_rows[cards.index(key)], x / 18, own_y(team, y) / 32,
         abs(x - nearest["x"]) / 18 if nearest else 1,
         abs(y - nearest["y"]) / 32 if nearest else 1,
         min((abs(x - u["x"]) + abs(y - u["y"]) for u in enemies), default=32) / 32]
        for key, x, y in plays
    ])
    target = tuple(record["target"]) if record["target"] is not None else None
    return timing, cards, card_rows, plays, placement, target


def build_head(rng, width):
    hidden = 24
    return Network(rng, [rng.normal(0, 0.2, (width, hidden)), np.zeros(hidden),
                         rng.normal(0, 0.2, hidden)])


def fit(rows, rng):
    sample = next(row for row in rows if row[3])
    heads = [build_head(rng, sample[i].shape[1]) for i in (0, 2, 4)]
    for epoch in range(12):
        rate = 0.035 / (1 + epoch / 5)
        for index in rng.permutation(len(rows)):
            timing, cards, card_rows, plays, placements, target = rows[index]
            heads[0].learn_example(timing, int(target is not None), rate)
            if target is None or target[0] not in cards:
                continue
            heads[1].learn_example(card_rows, cards.index(target[0]), rate)
            if target in plays:
                same_card = [i for i, play in enumerate(plays) if play[0] == target[0]]
                heads[2].learn_example(placements[same_card], same_card.index(plays.index(target)), rate)
    return heads


def play_probability(head, timing):
    logits = head.forward(timing)[1]
    return float(1 / (1 + np.exp(np.clip(logits[0] - logits[1], -40, 40))))


def choose(heads, row, threshold, *, force_play=False):
    timing, cards, card_rows, plays, placements, _ = row
    if not plays or (not force_play and play_probability(heads[0], timing) < threshold):
        return None
    key = cards[int(heads[1].forward(card_rows)[1].argmax())]
    candidates = [i for i, action in enumerate(plays) if action[0] == key]
    return plays[candidates[int(heads[2].forward(placements[candidates])[1].argmax())]]


def calibration(head, rows):
    labels = np.asarray([row[-1] is not None for row in rows])
    probs = np.asarray([play_probability(head, row[0]) if row[3] else 0 for row in rows])

    def f1(threshold):
        predicts = probs >= threshold
        return 2 * (predicts & labels).sum() / (predicts.sum() + labels.sum())

    return float(max(np.arange(0.05, 1, 0.025), key=f1))


def audit(heads, rows, threshold):
    counts = dict(teacher_waits=0, teacher_plays=0, plays_on_wait=0, plays_on_play=0,
                  candidate_coverage=0, card_correct_given_play=0, placement_correct_given_teacher_card=0,
                  exact_given_play=0)
    for row in rows:
        _, _, _, plays, placements, target = row
        predicted = choose(heads, row, threshold)
        if target is None:
            counts["teacher_waits"] += 1
            counts["plays_on_wait"] += predicted is not None
            continue
        forced = choose(heads, row, threshold, force_play=True)
        counts["teacher_plays"] += 1
        counts["plays_on_play"] += predicted is not None
        counts["candidate_coverage"] += target in plays
        counts["card_correct_given_play"] += forced is not None and forced[0] == target[0]
        counts["exact_given_play"] += forced == target
        candidates = [i for i, action in enumerate(plays) if action[0] == target[0]]
        if candidates:
            location = candidates[int(heads[2].forward(placements[candidates])[1].argmax())]
            counts["placement_correct_given_teacher_card"] += plays[location] == target
    return counts


class Policy:
    def __init__(self, heads, threshold):
        self.heads, self.threshold = heads, threshold
        self.next_tick = 0

    def act(self, game, team):
        if game.tick_n < self.next_tick:
            return None
        self.next_tick = game.tick_n + 10
        return choose(self.heads, encode(decision(game, team)), self.threshold)


def evaluate(heads, threshold):
    results = {side: {"win": 0, "draw": 0, "loss": 0} for side in SIDES}
    for seed in MATCH_SEEDS:
        for seat in SIDES:
            game = new_game(seed)
            winner = game.run({
                side: Policy(heads, threshold) if side == seat else HeuristicPolicy(seed=seed * 2 + i)
                for i, side in enumerate(SIDES)
            })
            results[seat]["win" if winner == seat else "draw" if winner is None else "loss"] += 1
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "factor-imitation-results.json")
    parser.add_argument("--train-jsonl", type=Path, help="Use labeled v1 records for the training split")
    parser.add_argument("--example", type=Path, help="Write one labeled training decision as JSON")
    args = parser.parse_args()
    if args.train_jsonl:
        with args.train_jsonl.open(encoding="utf-8") as source:
            records = [json.loads(line) for line in source if line.strip()]
    else:
        records = list(examples(TRAIN_SEEDS))
    if not records or any(record["schema"] != VERSION for record in records):
        parser.error(f"training data must contain {VERSION} records")
    rows = [encode(record) for record in records]
    if not any(row[-1] is None for row in rows) or not any(row[-1] in row[3] for row in rows):
        parser.error("training data needs wait decisions and at least one play in its legal candidates")
    heads = fit(rows, np.random.default_rng(42))
    threshold = calibration(heads[0], [encode(record) for record in examples(TUNE_SEEDS)])
    metrics = audit(heads, [encode(record) for record in examples(AUDIT_SEEDS)], threshold)
    print(f"Threshold {threshold:.3f}, held-out decisions {metrics}", flush=True)
    result = {
        "schema": VERSION, "train_decisions": len(rows),
        "split_seeds": {"train": list(TRAIN_SEEDS) if not args.train_jsonl else None,
                        "tune": list(TUNE_SEEDS), "audit": list(AUDIT_SEEDS), "matches": list(MATCH_SEEDS)},
        "play_threshold": threshold, "decision_audit": metrics, "vs_scripted": evaluate(heads, threshold),
        "decks_by_seat": {"blue": "hog-2.6", "red": "xbow-3.0"},
        "weights": {name: [weight.tolist() for weight in head.weights]
                    for name, head in zip(("timing", "card", "placement"), heads)},
    }
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    if args.example:
        example = next(record for record, row in zip(records, rows) if row[-1] in row[3])
        args.example.write_text(json.dumps(example, indent=2) + "\n", encoding="utf-8")
    print(result["vs_scripted"], flush=True)


if __name__ == "__main__":
    main()
