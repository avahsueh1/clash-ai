"""Compare recorded match outcomes with the bundled simulator's physics."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "simulator" / "clashsim"))
from clashsim import Game, stats

SIDES = {"team": "blue", "opponent": "red"}
TOWERS = ("king", "princess_left", "princess_right")


def replay(case, allow_unsupported=False):
    battle = case["battle"]
    players = {side: battle[side]["players"][0] for side in SIDES}
    tower_levels = {side: player["tower_card"]["level"] for side, player in players.items()}
    if any(level <= 0 for level in tower_levels.values()) and not allow_unsupported:
        raise ValueError(f"Missing recorded tower levels: {tower_levels}")
    levels = {
        side: {card["card_key"]: card["level"] for card in players[side]["deck"]}
        for side in SIDES
    }
    catalog = stats.cards()
    unsupported_decks = {side: sorted(cards.keys() - catalog.keys()) for side, cards in levels.items()}
    if any(unsupported_decks.values()) and not allow_unsupported:
        raise ValueError(f"Unsupported deck cards: {unsupported_decks}")
    decks = []
    for cards in levels.values():
        supported = [key for key in cards if key in catalog]
        # Placeholder cards initialize the unused hand and never enter the arena.
        decks.append((supported + [key for key in catalog if key not in supported])[:8])
    game = Game(*decks, tower_levels={team: tower_levels[side] for side, team in SIDES.items()})

    events = sorted(case["events"], key=lambda event: (event["replay_tick_20hz"], event["source_index"]))
    applied = 0
    skipped = []
    reached = 0
    for event in events:
        while not game.over and game.tick_n < event["replay_tick_20hz"]:
            game.step()
        if game.over:
            break
        reached += 1
        # Recorded commands supply the placements and timing. The simulator's
        # random starting hand and guessed elixir must not veto those inputs.
        side = event["side"]
        team = SIDES[side]
        key = event["card_key"]
        if event["kind"] != "play_card" or key not in catalog or key not in levels[side]:
            if not allow_unsupported:
                raise ValueError(f"Unsupported recorded action: {event}")
            skipped.append({"tick": event["replay_tick_20hz"], "kind": event["kind"], "card": key})
            continue
        card = stats.card(key)
        level = levels[side][key]
        coord = event["coordinates"]["native_world_units"]
        x, y = coord["x"] / 1000, coord["y"] / 1000
        if card["type"] == "spell":
            game._cast(team, card, x, y, level)
        else:
            game._summon(team, card["u"], card["c"], x, y, level, key)
            if card.get("u2") and card.get("c2"):
                game._summon(team, card["u2"], card["c2"], x, y, level, key, ring=1.0)
        applied += 1

    end_tick = max(round(case["duration"]["timeline_seconds"] * 20), events[-1]["replay_tick_20hz"] + 1)
    while not game.over and game.tick_n < end_tick:
        game.step()

    observed = {}
    expected = {}
    for side, team in SIDES.items():
        hp = dict.fromkeys(TOWERS, 0)
        for tower in game.towers(team):
            key = "king" if tower.tower == "king" else ("princess_left" if tower.x < 9 else "princess_right")
            hp[key] = max(0, round(tower.hp))
        observed[side] = {"crowns": game.crowns[team], "hp": hp}
        expected[side] = {
            "crowns": battle[side]["crowns"],
            "hp": {key: players[side]["final_tower_hitpoints"][key] for key in TOWERS},
        }
    return {
        "source_row": case["source_row"], "source_shard": case.get("source_shard"),
        "replay_tag": case["replay_tag"],
        "recorded_tower_levels": tower_levels,
        "unsupported_deck_cards": unsupported_decks, "skipped_actions": skipped,
        "actions_applied": applied, "recorded_actions": len(events),
        "actions_after_simulator_end": len(events) - reached,
        "simulated_end_tick": game.tick_n, "comparison_tick": end_tick,
        "simulator_ended": game.over, "expected": expected, "observed": observed,
        "crowns_match": all(expected[side]["crowns"] == observed[side]["crowns"] for side in SIDES),
        "tower_hp_match": all(expected[side]["hp"] == observed[side]["hp"] for side in SIDES),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "supported-replays.json")
    parser.add_argument("--output", type=Path, default=ROOT / "replay-comparison.json")
    parser.add_argument("--allow-unsupported", action="store_true", help="Run an incomplete diagnostic")
    args = parser.parse_args()
    cases = json.loads(args.input.read_text(encoding="utf-8"))
    if not cases:
        raise SystemExit("No eligible replays were found.")
    results = [replay(case, args.allow_unsupported) for case in cases]
    output = json.dumps(results, indent=2)
    args.output.write_text(output + "\n", encoding="utf-8")
    print(output)
