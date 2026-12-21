"""Mechanic tests. Run with `pytest` or `python tests/test_engine.py`."""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from clashsim import DECKS, Game, HeuristicPolicy  # noqa: E402
from clashsim import stats  # noqa: E402

XB, HOG = DECKS['xbow-3.0'], DECKS['hog-2.6']


def new_game(**kw):
    g = Game(XB, HOG, seed=kw.pop('seed', 0), **kw)
    return g


def run(g, seconds):
    for _ in range(int(round(seconds / 0.05))):
        g.step()


def tower(g, team, kind, left=None):
    ts = [e for e in g.towers(team) if e.tower == kind]
    if left is not None:
        ts = [e for e in ts if (e.x < 9) == left]
    return ts[0]


def test_levels_match_known_values():
    # Level 11 Knight HP 1766, Hog Rider HP 1696, Fireball damage 689, Log damage 268.
    assert stats.at_level(stats.unit('Knight')['hp'], 'Common', 11) == 1766
    assert stats.at_level(stats.unit('HogRider')['hp'], 'Rare', 11) == 1696
    assert stats.at_level(stats.card('fireball')['dmg'], 'Rare', 11) == 689
    assert stats.at_level(stats.card('the-log')['dmg'], 'Legendary', 11) == 268


def test_elixir_regen_and_spend():
    g = new_game()
    assert g.elixir['blue'] == 5
    run(g, 2.8)
    assert abs(g.elixir['blue'] - 6) < 0.05
    key = next(k for k in g.cycle['blue'].hand if stats.card(k)['e'] <= 6 and stats.card(k)['type'] != 'spell')
    ok, why = g.play('blue', key, 9, 8)
    assert ok, why
    assert abs(g.elixir['blue'] - (6 - stats.card(key)['e'])) < 0.05


def test_calibrated_tower_hp_respects_each_seat_level():
    game = new_game(tower_levels={'blue': 11, 'red': 16})
    assert [entity.hp for entity in game.towers('red')] == [4858, 4858, 7728]
    assert all(entity.hp == entity.max for entity in game.towers('red'))
    assert [entity.hp for entity in game.towers('blue')] == [3584, 3584, 6144]


def test_cycle_moves_played_card_to_back():
    g = new_game()
    hand, nxt = list(g.cycle['blue'].hand), g.cycle['blue'].next
    g.elixir['blue'] = 10
    key = next(k for k in hand if stats.card(k)['type'] != 'spell')
    assert g.play('blue', key, 9, 8)[0]
    assert key not in g.cycle['blue'].hand and nxt in g.cycle['blue'].hand
    assert g.cycle['blue'].queue[-1] == key


def test_deploy_rules():
    g = new_game()
    assert g.can_deploy('blue', 'knight', 9, 10)[0]
    assert not g.can_deploy('blue', 'knight', 9, 20)[0]
    assert not g.can_deploy('red', 'knight', 9, 10)[0]
    assert g.can_deploy('blue', 'fireball', 9, 28)[0]          # spells anywhere
    assert not g.can_deploy('blue', 'knight', 3.5, 6.5)[0]     # not on a tower
    tower(g, 'red', 'princess', left=True).hp = 0
    g.step()
    assert g.can_deploy('blue', 'knight', 4, 22)[0]            # pocket opened on the left
    assert not g.can_deploy('blue', 'knight', 14, 22)[0]       # right lane still closed


def test_king_activates_on_princess_loss_and_on_damage():
    g = new_game()
    king = tower(g, 'red', 'king')
    assert not king.active
    tower(g, 'red', 'princess', left=True).hp = 0
    run(g, 0.1)
    assert king.active
    g2 = new_game()
    k2 = tower(g2, 'blue', 'king')
    k2.hp -= 1
    g2._damage(k2, 1)
    run(g2, 0.1)
    assert k2.active


def test_hog_is_pushed_sideways_by_giant():
    g = new_game()
    giant = g.spawn('Giant', 'blue', 3.5, 12.5)
    hog = g.spawn('HogRider', 'red', 3.8, 23)
    gx0 = giant.x
    max_hog_dx = 0
    for _ in range(140):
        g.step()
        max_hog_dx = max(max_hog_dx, abs(hog.x - 3.8))
    assert max_hog_dx > 0.4, 'hog should be shoved aside'
    assert abs(giant.x - gx0) < max_hog_dx, 'giant should move less than the hog'


def test_fireball_reduced_on_towers_and_knocks_back():
    g = new_game()
    t = tower(g, 'red', 'princess', left=True)
    knight = g.spawn('Knight', 'red', 3.5, 23.5, deploy=False)
    knight.frozen = 10.0                      # hold it still while the Fireball flies
    hp_t, hp_k, y0 = t.hp, knight.hp, knight.y
    g.elixir['blue'] = 10
    g.cycle['blue'].hand[0] = 'fireball'
    assert g.play('blue', 'fireball', 3.5, 25.0)[0]
    run(g, 3.0)
    dmg = 689
    assert hp_t - t.hp == 172
    assert hp_k - knight.hp >= dmg - 1
    assert knight.y < y0 - 0.5, 'knocked back away from the blast centre'


def test_log_hits_ground_only_once_and_pushes():
    g = new_game()
    skel = g.spawn('Skeleton', 'red', 9, 20, deploy=False)
    minion = g.spawn('Minion', 'red', 9, 20.5, deploy=False)
    g.elixir['blue'] = 10
    g.cycle['blue'].hand[0] = 'the-log'
    assert g.play('blue', 'the-log', 9, 18)[0]
    g.step()
    assert minion.hp == minion.max
    run(g, 2.0)
    assert skel.dead or skel.hp <= 0
    assert minion.hp == minion.max


def test_ice_spirit_freezes_and_dies():
    g = new_game()
    spirit = g.spawn('IceSpirits', 'blue', 9, 14, deploy=False)
    knight = g.spawn('Knight', 'red', 9, 16.5, deploy=False)
    frozen_seen = False
    for _ in range(60):
        g.step()
        frozen_seen |= knight.frozen > 0
    assert frozen_seen
    assert spirit.dead or spirit not in g.entities


def test_tesla_hides_and_pops_up():
    g = new_game()
    tesla = g.spawn('Tesla', 'blue', 9, 10, deploy=False)
    run(g, 1.5)
    assert tesla.hidden
    g.spawn('Knight', 'red', 9, 14, deploy=False)
    popped = False
    for _ in range(80):
        g.step()
        popped |= not tesla.hidden
    assert popped


def test_xbow_outranges_princess_tower_from_bridge():
    g = new_game()
    xb = g.spawn('Xbow', 'blue', 3.5, 13.0)
    t = tower(g, 'red', 'princess', left=True)
    hp0 = t.hp
    run(g, 8.0)
    assert t.hp < hp0, 'X-Bow at the bridge should reach the princess tower'
    assert xb.hp == xb.max or xb.hp > 0


def test_building_retargets_after_target_leaves_range():
    g = new_game()
    t = tower(g, 'blue', 'princess', left=True)
    g.spawn('Knight', 'red', 3.5, 13.5, deploy=False)
    run(g, 1.0)
    assert t.target is not None
    first = t.target
    first.hp = 0
    g.spawn('Knight', 'red', 4.0, 12.0, deploy=False)
    run(g, 1.0)
    assert t.target is not None and t.target is not first


def test_full_match_is_deterministic():
    def play(seed):
        g = Game(XB, HOG, seed=seed)
        g.run({'blue': HeuristicPolicy(seed=1), 'red': HeuristicPolicy(seed=2)})
        return g.winner, dict(g.crowns), round(g.t, 2), len(g.events)
    assert play(3) == play(3)


def _dash_setup(**kw):
    g = new_game(**kw)
    bandit = g.spawn('Assassin', 'blue', 9, 8, deploy=False)
    knight = g.spawn('Knight', 'red', 9, 13, deploy=False)
    knight.frozen = 20.0                      # hold the target still
    return g, bandit, knight


def test_bandit_dashes_with_immunity_and_dash_damage():
    g, bandit, knight = _dash_setup()
    hp0 = knight.hp
    dashed_at, immune_checked = None, False
    for _ in range(40):
        g.step()
        if bandit.dash is not None and not immune_checked:
            before = bandit.hp
            g._damage(bandit, 500)
            assert bandit.hp == before, 'Bandit should take no damage mid-dash'
            immune_checked = True
        if dashed_at is None and any(e[1] == 'dash' for e in g.events):
            dashed_at = g.t
    assert dashed_at is not None and immune_checked
    assert abs((hp0 - knight.hp) - bandit.dash_dmg) < 1 or hp0 - knight.hp >= bandit.dash_dmg
    assert bandit.dash_dmg > stats.unit('Assassin')['ddash']   # scaled up from the level-1 value


def test_dash_speed_knob_changes_arrival_time():
    def arrival(speed):
        g, bandit, knight = _dash_setup()
        g.knobs.dash_speed = speed
        hp0 = knight.hp
        for k in range(200):
            g.step()
            if knight.hp < hp0:
                return k
        return None
    fast, slow = arrival(10.0), arrival(2.0)
    assert fast is not None and slow is not None and slow > fast


def test_bandit_does_not_dash_over_river_by_default():
    g = new_game()
    g.spawn('Assassin', 'blue', 3.5, 13.0, deploy=False)
    k = g.spawn('Knight', 'red', 3.5, 18.5, deploy=False)
    k.frozen = 20.0
    run(g, 0.5)
    assert not any(e[1] == 'dash' for e in g.events)
    g2 = new_game()
    g2.knobs.dash_crosses_river = True
    g2.spawn('Assassin', 'blue', 3.5, 13.0, deploy=False)
    k2 = g2.spawn('Knight', 'red', 3.5, 18.5, deploy=False)
    k2.frozen = 20.0
    run(g2, 0.5)
    assert any(e[1] == 'dash' for e in g2.events)


def test_mega_knight_leap_splashes_and_knocks_back():
    g = new_game()
    mk = g.spawn('MegaKnight', 'blue', 9, 8, deploy=False)
    skels = [g.spawn('Skeleton', 'red', 9 + dx, 13, deploy=False) for dx in (-0.6, 0.0, 0.6)]
    for sk in skels:
        sk.frozen = 20.0
    run(g, 1.5)
    assert any(e[1] == 'dash' for e in g.events)
    assert all(sk.hp <= 0 or sk not in g.entities for sk in skels), 'leap should kill the Skeletons'
    assert mk.y > 11.0, 'Mega Knight should land at the target'


def test_prince_charges_doubles_speed_and_hits_harder():
    g = new_game()
    prince = g.spawn('Prince', 'blue', 9, 7.5, deploy=False)    # clear of the king tower
    knight = g.spawn('Knight', 'red', 9, 14.8, deploy=False)    # outside both princess towers' range
    knight.frozen = 30.0
    y_prev, walk_step, charge_step = prince.y, None, None
    hp0 = knight.hp
    for _ in range(200):
        g.step()
        dy = prince.y - y_prev
        y_prev = prince.y
        if dy > 0:
            if prince.charging:
                charge_step = max(charge_step or 0.0, dy)
            elif walk_step is None:
                walk_step = dy
        if knight.hp < hp0:
            break
    assert walk_step and charge_step and charge_step > 1.8 * walk_step
    assert any(e[1] == 'charge_hit' for e in g.events)
    assert abs((hp0 - knight.hp) - prince.special) < 1


def test_freeze_breaks_charge():
    g = new_game()
    prince = g.spawn('Prince', 'blue', 9, 7.5, deploy=False)
    g.spawn('Knight', 'red', 9, 14.8, deploy=False).frozen = 30.0
    for _ in range(80):
        g.step()
        if prince.charging:
            break
    assert prince.charging
    prince.frozen = 0.5
    g.step()
    assert not prince.charging and prince.walked == 0


def test_delayed_death_effects():
    for parent, ticks in [('GiantSkeleton', 60), ('BombTower', 60), ('SkeletonBalloon', 12), ('Balloon', 60)]:
        g = new_game()
        g.entities.clear()
        source = g.spawn(parent, 'blue', 9, 10, deploy=False)
        target = g.spawn('Knight', 'red', 10.5, 10, deploy=False)
        target.frozen = 10
        source.hp = 0
        g.step()
        child = next(e for e in g.entities if e.uid == source.u['ds'])
        for _ in range(ticks - 1):
            g.step()
        assert target.hp == target.max, parent
        assert child in g.entities and not any(e.uid == 'Skeleton' for e in g.entities)
        g.step()
        assert target.hp < target.max and child not in g.entities
        if parent == 'SkeletonBalloon':
            assert sum(e.uid == 'Skeleton' for e in g.entities) == 7
        g.step()
        assert sum(k == 'death' and d['unit'] == child.uid for _, k, d in g.events) == 1


def test_collision_ignores_dead_units():
    for hp in (0, 1):
        g = new_game()
        a = g.spawn('Knight', 'blue', 8, 10, deploy=False)
        b = g.spawn('Knight', 'red', 8.2, 10, deploy=False)
        a.frozen = b.frozen = 1
        b.hp = hp
        g.step()
        assert (a.x == 8) == (hp == 0)


def test_death_chain_before_scoring():
    for reverse in (False, True):
        g = new_game()
        tower = next(e for e in g.towers('blue') if e.tower == 'princess')
        tower.hp = 1
        golem = g.spawn('IceGolemite', 'red', tower.x, tower.y + 2, deploy=False)
        golem.hp = 0
        if reverse:
            g.entities.reverse()
        g.tick_n = round(g.rules.regulation / 0.05) - 1
        g.t = g.tick_n * 0.05
        g.step()
        assert tower not in g.entities and golem not in g.entities
        assert g.crowns['red'] == 1 and g.winner == 'red'



def test_balloon_bomb_position_scaling_and_radius():
    for level, damage in [(11, 240), (16, 384)]:
        g = new_game()
        g.entities.clear()
        balloon = g.spawn('Balloon', 'blue', 8, 10, level, deploy=False)
        targets = [g.spawn('Knight', team, x, 10, deploy=False)
                   for x, team in [(10, 'red'), (13, 'red'), (6, 'blue')]]
        for e in targets:
            e.frozen = 10
        balloon.hp = 0
        g._resolve_deaths()
        bomb, = [e for e in g.entities if e.uid == 'BalloonBomb']
        assert (bomb.x, bomb.y) == (8, 10)
        run(g, 3.5)
        assert [e.max - e.hp for e in targets] == [damage, 0, 0]


def test_replay_spell_damage():
    for key, level, amount in [('fireball', 16, 275), ('rocket', 11, 342),
                               ('lightning', 11, 265), ('earthquake', 11, 147)]:
        g = new_game()
        target = tower(g, 'red', 'princess', left=True)
        g.deploy_recorded('blue', key, target.x, target.y, level)
        run(g, 6)
        assert target.max - target.hp == amount, key


def test_lightning_priority_and_unique_targets():
    g = new_game()
    g.entities.clear()
    troops = [g.spawn('Knight', 'red', 7+i, 10, deploy=False) for i in range(4)]
    for i, e in enumerate(troops):
        e.hp = 1600 + 10*i
        e.frozen = 5
    g.deploy_recorded('blue', 'lightning', 9, 10, 11)
    run(g, 2)
    assert [e.hp for e in troops] == [1600, 553, 563, 573]


def test_earthquake_ground_only_and_freeze():
    g = new_game()
    g.entities.clear()
    air = g.spawn('Balloon', 'red', 8, 10, deploy=False)
    ground = g.spawn('Knight', 'red', 10, 10, deploy=False)
    g.deploy_recorded('blue', 'earthquake', 9, 10, 11)
    run(g, 3)
    assert air.hp == air.max and ground.max - ground.hp == 243
    g.deploy_recorded('blue', 'freeze', 9, 10, 11)
    assert air.frozen == ground.frozen == 4 and air.max - air.hp == 115


def test_barrel_and_decoys():
    for evolved in (False, True):
        g = new_game()
        g.entities.clear()
        g.deploy_recorded('blue', 'goblin-barrel', 4, 12, 16, evolved=evolved)
        assert not g.entities
        run(g, 2)
        assert len([e for e in g.entities if e.uid == 'Goblin' and e.x < 9]) == 3
        assert sum(e.uid == 'DecoyGoblin' and e.x > 9 for e in g.entities) == 3*evolved


def test_evolved_skeleton_cap():
    g = new_game()
    g.entities.clear()
    g.deploy_recorded('blue', 'skeletons', 9, 10, 11, evolved=True)
    target = g.spawn('Knight', 'red', 10, 10, deploy=False)
    for _ in range(10):
        g._fire(g.entities[0], target)
    assert sum(e.card == 'skeletons-ev1' for e in g.entities) == 8



def test_preloaded_melee_and_repeat_cadence():
    for uid, first, period in [('Knight', 10, 24), ('HogRider', 12, 32), ('Berserker', 4, 12)]:
        g = new_game()
        g.entities.clear()
        attacker = g.spawn(uid, 'blue', 9, 10, deploy=False)
        victim = g.spawn('Cannon', 'red', 9, 11.5, deploy=False)
        victim.frozen = 20
        hits = []
        for _ in range(first + period):
            hp = victim.hp
            g.step()
            if victim.hp < hp:
                hits.append(g.tick_n)
        assert hits == [first, first + period], (uid, hits)


def test_tower_retargets_on_range_exit_and_reloads_while_idle():
    g = new_game()
    t = tower(g, 'blue', 'princess', True)
    first = g.spawn('Knight', 'red', 3.5, 11, deploy=False)
    first.frozen = 10
    run(g, 0.75)
    assert t.target is first and not g.projectiles
    g.step()
    assert any(p.src_id == t.id for p in g.projectiles)
    first.y = 20
    second = g.spawn('Knight', 'red', 4, 12, deploy=False)
    second.frozen = 10
    g.step()
    assert t.target is second
    second.hp = 0
    run(g, 1)
    assert t.target is None and t.cd < 1e-9


def test_building_only_and_hidden_target_filter():
    g = new_game()
    hog = g.spawn('HogRider', 'blue', 9, 12, deploy=False)
    g.spawn('Knight', 'red', 9, 13, deploy=False)
    tesla = g.spawn('Tesla', 'red', 9, 14, deploy=False)
    tesla.hidden = True
    g._acquire_target(hog)
    assert hog.target.tower
    tesla.hidden = False
    g._acquire_target(hog)
    assert hog.target is tesla


def test_bridge_route_and_staying_on_bridge():
    g = new_game()
    a = g.spawn('Knight', 'blue', 14.5, 14, deploy=False)
    assert g._waypoint(a, 3.5, 29)[0] > 13
    a.y = 16
    assert g._waypoint(a, 3.5, 21)[0] > 13
    assert g._waypoint(a, 14.5, 16.5) == (14.5, 16.5)
    hog = g.spawn('HogRider', 'blue', 9, 14, deploy=False)
    assert g._waypoint(hog, 9, 19) == (9, 19)


def test_walk_around_friendly_tower_from_either_end():
    for team, x, y in [('blue', 3.5, 3), ('red', 14.5, 29)]:
        g = new_game()
        knight = g.spawn('Knight', team, x, y, deploy=False)
        run(g, 10)
        assert abs(knight.y-y) > 7



def test_projectile_only_defenders_hit_air_and_ground():
    for uid, damage in [('Princess', 269), ('Firecracker', 510)]:
        g = new_game()
        g.entities.clear()
        attacker = g.spawn(uid, 'blue', 8, 8, 16, deploy=False)
        target = g.spawn('Balloon', 'red', 8, 12, 16, deploy=False)
        nearby = g.spawn('Knight', 'red', 8, 13.5, 16, deploy=False)
        ally = g.spawn('Knight', 'blue', 8, 10, 16, deploy=False)
        for e in (target, nearby, ally):
            e.frozen = 10
        run(g, 2)
        assert target.max - target.hp == damage, uid
        assert nearby.hp < nearby.max and ally.hp == ally.max
        if uid == 'Firecracker':
            assert attacker.y < 8


def test_log_replay_tower_damage_and_barrel_deployment():
    g = new_game()
    t = tower(g, 'red', 'princess', True)
    g.deploy_recorded('blue', 'the-log', t.x, t.y - 4, 16)
    run(g, 3)
    assert t.max - t.hp == 56
    g.entities.clear()
    g.deploy_recorded('blue', 'goblin-barrel', 9, 5, 16)
    run(g, 0.3)
    assert len(g.entities) == 3 and all(e.deploy == 1.1 for e in g.entities)


if __name__ == '__main__':
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith('test_'):
            try:
                fn()
                print('ok  ', name)
            except AssertionError as e:
                fails += 1
                print('FAIL', name, e)
    sys.exit(1 if fails else 0)
