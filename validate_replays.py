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


def load_cases(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["cases"] if isinstance(data, dict) else data


def resolve_play(event, deck, catalog, allow_unsupported, infer_cycles=True):
    """Return (base key, level, deck key, evolved, diagnostic assumption)."""
    key = event["card_key"]
    if event["kind"] != "play_card" or not key:
        return None
    base = key.removesuffix("-ev1").removesuffix("-hero")
    if base not in catalog:
        return None
    candidates = event.get("deck_card_key_candidates") or []
    matches = [k for k in deck if k in (base, base+"-ev1", base+"-hero")
               and (not candidates or k in candidates) and (key == base or k == key)]
    if len(matches) != 1:
        return None
    original = matches[0]
    form = event.get("form_at_play") or "unknown"
    if original == base and form in ("unknown", "base", "normal"):
        return base, deck[original], original, False, None
    if not allow_unsupported:
        return None
    evolved = False
    note = "base approximation"
    if form in ("base", "normal"):
        note = "recorded base"
    elif original in ("goblin-barrel-ev1", "skeletons-ev1"):
        if form in ("evolved", "evolution", "ev1") or key == original:
            evolved, note = True, "recorded evolution"
        elif form == "unknown" and infer_cycles and event.get("card_play_number", 0):
            evolved = event["card_play_number"] % 3 == 0
            note = "inferred evolution" if evolved else "inferred base"
    return base, deck[original], original, evolved, note


def mirrored_lanes(case):
    """Native coordinates mirror raw replay X only on inverted recordings."""
    flags = {e["coordinates"].get("inversion_applied", False)
             for e in case["events"] if e.get("coordinates")}
    if len(flags) > 1:
        raise ValueError("Inconsistent replay orientation")
    return True in flags


class TimelineGame(Game):
    """Diagnostic replay only. Keep the first verdict but allow later commands.

    A destroyed king is irreversible. A simulated crown lead can diverge from
    the recording, so only the diagnostic path can continue through it.
    """
    first_verdict = None

    def _finish(self, winner):
        if self.first_verdict is None:
            self.first_verdict = dict(tick=self.tick_n, winner=winner, crowns=dict(self.crowns))
        if max(self.crowns.values()) >= 3 or self.t >= self.rules.regulation + self.rules.overtime:
            super()._finish(winner)


def replay(case, allow_unsupported=False, *, infer_cycles=True, follow_timeline=False):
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
    engine = TimelineGame if follow_timeline else Game
    game = engine(*decks, tower_levels={team: tower_levels[side] for side, team in SIDES.items()})

    events = sorted(case["events"], key=lambda event: (event["replay_tick_20hz"], event["source_index"]))
    applied = 0
    skipped = []
    variants = []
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
        resolved = resolve_play(event, levels[side], catalog, allow_unsupported, infer_cycles)
        if resolved is None:
            if not allow_unsupported:
                raise ValueError(f"Unsupported recorded action: {event}")
            skipped.append({"tick": event["replay_tick_20hz"], "kind": event["kind"], "card": key})
            continue
        key, level, original, evolved, note = resolved
        if note:
            variants.append(dict(tick=event["replay_tick_20hz"], side=side, deck_card=original,
                                 level=level, handling=note))
        coord = event["coordinates"]["native_world_units"]
        x, y = coord["x"] / 1000, coord["y"] / 1000
        game.deploy_recorded(team, key, x, y, level, evolved=evolved)
        applied += 1

    end_tick = max(round(case["duration"]["timeline_seconds"] * 20), events[-1]["replay_tick_20hz"] + 1)
    while not game.over and game.tick_n < end_tick:
        game.step()

    mirrored = mirrored_lanes(case)
    observed = {}
    expected = {}
    for side, team in SIDES.items():
        hp = dict.fromkeys(TOWERS, 0)
        for tower in game.towers(team):
            key = "king" if tower.tower == "king" else ("princess_left" if (tower.x < 9) != mirrored else "princess_right")
            hp[key] = max(0, round(tower.hp))
        observed[side] = {"crowns": game.crowns[team], "hp": hp}
        expected[side] = {
            "crowns": battle[side]["crowns"],
            "hp": {key: players[side]["final_tower_hitpoints"][key] for key in TOWERS},
        }
    tower_losses = [
        dict(tick=round(t * 20) + 1, team=info["team"], tower=info["tower"], x=info["x"])
        for t, kind, info in game.events if kind == "death" and info.get("tower")
    ]
    return {
        "mode": "timeline" if follow_timeline else "natural",
        "first_verdict": game.first_verdict if follow_timeline else (
            dict(tick=game.tick_n, winner=game.winner, crowns=dict(game.crowns)) if game.over else None),
        "tower_losses": tower_losses,
        "source_row": case["source_row"], "source_shard": case.get("source_shard"),
        "replay_tag": case["replay_tag"],
        "mirrored_lanes": mirrored, "recorded_tower_levels": tower_levels,
        "unsupported_deck_cards": unsupported_decks, "skipped_actions": skipped,
        "variant_plays": variants,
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
    parser.add_argument("--follow-timeline", action="store_true",
                        help="Diagnostic only: continue after a simulated crown lead until the recorded endpoint")
    args = parser.parse_args()
    cases = load_cases(args.input)
    if not cases:
        raise SystemExit("No eligible replays were found.")
    results = [replay(case, args.allow_unsupported, follow_timeline=args.follow_timeline) for case in cases]
    output = json.dumps(results, indent=2)
    args.output.write_text(output + "\n", encoding="utf-8")
    print(output)
