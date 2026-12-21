"""Offline comparison of bundled replay commands and isolated physics probes."""
import json
from collections import Counter

from validate_replays import ROOT, SIDES, TOWERS, Game, load_cases, replay, stats
from clashsim import DECKS
from clashsim.rules import DT


def arena():
    return Game(DECKS["hog-2.6"], DECKS["xbow-3.0"],
                tower_levels={"blue": 16, "red": 16})


def compare(case, infer_cycles=True, *, follow_timeline=False):
    missing = any(case["battle"][s]["players"][0]["tower_card"]["level"] <= 0
                  for s in SIDES)
    if missing:
        return dict(source_row=case["source_row"], replay_tag=case["replay_tag"],
                    excluded="unknown starting tower level", recorded_actions=len(case["events"]))
    r = replay(case, allow_unsupported=True, infer_cycles=infer_cycles, follow_timeline=follow_timeline)
    r["hp_delta_sim_minus_recorded"] = {
        s: {k: r["observed"][s]["hp"][k] - r["expected"][s]["hp"][k] for k in TOWERS}
        for s in SIDES}
    r["first_skipped_seconds"] = next((a["tick"] / 20 for a in r["skipped_actions"]), None)
    assert r["actions_applied"] + len(r["skipped_actions"]) + r["actions_after_simulator_end"] == len(case["events"])
    return r


def fireball_probe(case):
    event, = [e for e in case["events"] if e["card_key"] == "fireball"]
    assert event["side"] == "opponent"
    player = case["battle"]["opponent"]["players"][0]
    level = next(c["level"] for c in player["deck"] if c["card_key"] == "fireball")
    xy = event["coordinates"]["native_world_units"]
    game = arena()
    king = next(e for e in game.towers("blue") if e.tower == "king")
    final = case["battle"]["team"]["players"][0]["final_tower_hitpoints"]["king"]
    game._cast("red", stats.card("fireball"), xy["x"]/1000, xy["y"]/1000, level)
    for _ in range(200):
        game.step()
        if king.hp < king.max:
            break
    return dict(row=case["source_row"], level=level, cast_seconds=event["time_seconds"],
                target=xy, assumed_start_hp=king.max, recorded_final_hp=final,
                recorded_total_loss=king.max-final, simulated_isolated_loss=round(king.max-king.hp, 3),
                simulated_travel_seconds=round(game.t, 3) if king.hp < king.max else None)


def death_probe(uid):
    game = arena()
    game.entities.clear()  # No tower shots or other sources of damage.
    parent = game.spawn(uid, "blue", 9, 10, deploy=False)
    target = game.spawn("Knight", "red", 10.5, 10, deploy=False)
    target.frozen = 10
    parent.hp = 0
    game._resolve_deaths()
    child = parent.u["ds"]
    spawned = any(e.uid == child for e in game.entities)
    hit = None
    for _ in range(80):
        game.step()
        if target.hp < target.max:
            hit = game.tick_n
            break
    return dict(parent=uid, child=child, spawned=spawned,
                configured_delay_ticks=round(stats.unit(child)["dt"] / DT),
                first_damage_tick=hit)


def collision_probe():
    game = arena()
    a = game.spawn("Knight", "blue", 8, 10, deploy=False)
    b = game.spawn("Knight", "red", 8.2, 10, deploy=False)
    a.frozen, b.hp = 1, 0
    game.step()
    return round(abs(a.x - 8), 5)


def chain_probe(victim_first):
    game = arena()
    pair = [("Knight", "blue"), ("IceGolemite", "red")]
    if not victim_first:
        pair.reverse()
    units = {uid: game.spawn(uid, team, 9 + (uid == "Knight") * 1.5, 10, deploy=False)
             for uid, team in pair}
    units["Knight"].hp = 1
    units["IceGolemite"].hp = 0
    game._resolve_deaths()
    return [e.uid for e in game.entities if e.hp <= 0]


def hp_error(rows):
    return sum(abs(v) for r in rows if "excluded" not in r
               for side in r["hp_delta_sim_minus_recorded"].values() for v in side.values())


def audit():
    cases = load_cases(ROOT/"replay-validation.json") + load_cases(ROOT/"replay-diagnostic-input.json")
    rows = [compare(c) for c in cases]
    valid = [r for r in rows if "excluded" not in r]
    skipped = Counter(a["card"] or a["kind"] for r in valid for a in r["skipped_actions"])
    prior = json.loads((ROOT/"physics-pre-movement.json").read_text(encoding="utf-8"))["matches"]
    assert [(r["replay_tag"], r.get("expected")) for r in rows] == [
        (r["replay_tag"], r.get("expected")) for r in prior]
    base_only = [compare(c, infer_cycles=False) for c in cases]
    counts = Counter(v["handling"] for r in valid for v in r["variant_plays"])
    # Re-score the frozen baseline in the same lane convention as the new run.
    corrected = {}
    paired = []
    for old, new in zip(prior, rows):
        if "excluded" in new:
            continue
        total = 0
        for side in SIDES:
            hp = old["observed"][side]["hp"].copy()
            if new["mirrored_lanes"]:
                hp["princess_left"], hp["princess_right"] = hp["princess_right"], hp["princess_left"]
            total += sum(abs(hp[k] - old["expected"][side]["hp"][k]) for k in TOWERS)
        corrected[new["replay_tag"]] = total
        new["old_actions_applied"] = old["actions_applied"]
        if (old["actions_applied"] == new["actions_applied"] and
                old["skipped_actions"] == new["skipped_actions"] and
                old["actions_after_simulator_end"] == new["actions_after_simulator_end"]):
            paired.append(new)
        new["old_error"] = hp_error([old])
        new["old_error_corrected_lanes"] = total
        new["new_error"] = hp_error([new])
    # Keep post-verdict commands separate from the normal gameplay metrics.
    diagnostic = []
    for case, row in zip(cases, rows):
        if "excluded" in row:
            continue
        if row["actions_after_simulator_end"]:
            extended = compare(case, follow_timeline=True)
            assert extended["first_verdict"] == row["first_verdict"]
            row["timeline_diagnostic"] = {k: extended[k] for k in (
                "actions_applied", "actions_after_simulator_end", "skipped_actions",
                "tower_losses", "first_verdict", "simulated_end_tick", "observed")}
            diagnostic.append(extended)
        else:
            diagnostic.append(row)
    return dict(timeline_diagnostic=dict(
                    applied=sum(r["actions_applied"] for r in diagnostic),
                    after_end=sum(r["actions_after_simulator_end"] for r in diagnostic),
                    skipped=sum(len(r["skipped_actions"]) for r in diagnostic),
                    hp_error=hp_error(diagnostic)),
                same_coverage_rows=[r["source_row"] for r in paired],
                same_coverage_previous_error=sum(r["old_error_corrected_lanes"] for r in paired),
                same_coverage_new_error=hp_error(paired),
                orientation_only_error=sum(corrected.values()), previous_hp_error=hp_error(prior), hp_error=hp_error(rows),
                hp_error_without_cycle_inference=hp_error(base_only),
                mean_absolute_hp_error=hp_error(rows)/(len(valid)*len(SIDES)*len(TOWERS)),
                variants=counts, partial_replays=len(valid), crown_matches=sum(r["crowns_match"] for r in valid),
                hp_matches=sum(r["tower_hp_match"] for r in valid),
                applied=sum(r["actions_applied"] for r in valid),
                recorded=sum(r["recorded_actions"] for r in valid),
                skipped_by_action=skipped.most_common(),
                after_end=sum(r["actions_after_simulator_end"] for r in valid),
                fireball=fireball_probe(next(c for c in cases if c["source_row"] == 1365)),
                death_effects=[death_probe(u) for u in ("GiantSkeleton", "BombTower", "SkeletonBalloon", "Balloon")],
                dead_collision_displacement_tiles=collision_probe(),
                zero_hp_after_resolution=dict(victim_first=chain_probe(True), victim_last=chain_probe(False)),
                matches=rows)


if __name__ == "__main__":
    result = audit()
    (ROOT/"physics-audit.json").write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "matches"}, indent=2))
    for r in result["matches"]:
        if "excluded" not in r:
            print(r["source_row"], len(r["skipped_actions"]), r["actions_after_simulator_end"],
                  r["first_skipped_seconds"])
