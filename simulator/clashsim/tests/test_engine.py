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
    # Level 11 Knight HP 1766, Hog Rider HP 1696, Fireball damage 689, Log damage 290.
    assert stats.at_level(stats.unit('Knight')['hp'], 'Common', 11) == 1766
    assert stats.at_level(stats.unit('HogRider')['hp'], 'Rare', 11) == 1696
    assert stats.at_level(stats.card('fireball')['dmg'], 'Rare', 11) == 689
    assert stats.at_level(stats.card('the-log')['dmg'], 'Legendary', 11) == 290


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
    assert abs((hp_t - t.hp) - dmg * 0.3) < 1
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
