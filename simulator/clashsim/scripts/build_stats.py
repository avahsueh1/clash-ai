"""Build clashsim/data/card_stats.json from RoyaleAPI cr-api-data's cards_stats.json.

Source: https://github.com/RoyaleAPI/cr-api-data (docs/json/cards_stats.json). That repo stopped
updating in October 2023, so newer cards and balance changes are missing.

Units: distances in tiles (game units / 1000), speeds in tiles/s (game speed / 60), times in seconds.
HP and damage are kept as per-level tables; clashsim.stats picks the entry for a given card level.

usage: python scripts/build_stats.py path/to/cards_stats.json
"""
import json
import sys
from pathlib import Path

START = {'Common': 1, 'Rare': 3, 'Epic': 6, 'Legendary': 9, 'Champion': 11}

# Spell cards are not linked to their projectiles in cards_stats.json, so supported ones are listed here.
SPELLS = {
    'fireball': dict(n='Fireball', e=4, rar='Rare', proj='FireballSpell', kind='fireball'),
    'the-log': dict(n='The Log', e=2, rar='Legendary', proj='LogProjectileRolling', kind='log'),
}


def main(src):
    d = json.load(open(src))
    ch = {e['name']: e for e in d['characters']}
    bl = {e['name']: e for e in d['building']}
    pr = {e['name']: e for e in d['projectile']}

    def proj_info(p):
        if not p:
            return {}
        buff = p.get('target_buff')
        return dict(ps=(p.get('speed') or 0) / 60, pspl=(p.get('radius') or 0) / 1000,
                    pdmg=p.get('damage_per_level') or ([p['damage']] if p.get('damage') else None),
                    ctp=p.get('crown_tower_damage_percent') or 0,
                    frz=(p.get('buff_time') or 0) / 1000 if buff in ('Freeze', 'ZapFreeze') else 0,
                    push=(p.get('pushback') or 0) / 1000)

    def unit(name, rarity):
        e = ch.get(name) or bl.get(name)
        if not e:
            return None
        p = pr.get(e.get('projectile')) if e.get('projectile') else None
        pi = proj_info(p)
        hp = e.get('hitpoints_per_level') or ([e['hitpoints']] if e.get('hitpoints') else None)
        dmg = e.get('damage_per_level') or pi.get('pdmg') or [e.get('damage') or 0]
        splash = (e.get('area_damage_radius') or 0) / 1000 or pi.get('pspl', 0)
        return dict(
            n=e.get('name_en') or name, id=name, rar=e.get('rarity') or rarity, bld=name in bl,
            hp=hp, dmg=dmg, hs=(e.get('hit_speed') or 0) / 1000, lt=(e.get('load_time') or 0) / 1000,
            sp=(e.get('speed') or 0) / 60, rng=(e.get('range') or 0) / 1000,
            sight=(e.get('sight_range') or 0) / 1000, r=(e.get('collision_radius') or 500) / 1000,
            m=e.get('mass') or 0, air=bool(e.get('attacks_air')), gnd=bool(e.get('attacks_ground')),
            fly=bool(e.get('flying_height')), bo=bool(e.get('target_only_buildings')),
            spl=splash, ps=pi.get('ps', 0),
            ctp=e.get('crown_tower_damage_percent') or pi.get('ctp', 0),
            frz=pi.get('frz', 0), dt=(e.get('deploy_time') or 1000) / 1000,
            life=(e.get('life_time') or 0) / 1000, jump=bool(e.get('jump_enabled')),
            kam=bool(e.get('kamikaze')), hide=bool(e.get('hides_when_not_attacking')),
            hide_t=(e.get('hide_time_ms') or 0) / 1000, up_t=(e.get('up_time_ms') or 0) / 1000,
            ds=e.get('death_spawn_character'), dsc=e.get('death_spawn_count') or 0,
            dd=e.get('death_damage_per_level') or ([e['death_damage']] if e.get('death_damage') else None),
            ddr=(e.get('death_damage_radius') or 0) / 1000,
            sc=e.get('spawn_character'), sn=e.get('spawn_number') or 0,
            spt=(e.get('spawn_pause_time') or 0) / 1000,
            # Dashes (Bandit) and leaps (Mega Knight). Damage is a level-1 value; the engine scales it
            # with the unit's normal damage because the files have no per-level table for it.
            dmin=(e.get('dash_min_range') or 0) / 1000, dmax=(e.get('dash_max_range') or 0) / 1000,
            ddash=e.get('dash_damage') or 0, drad=(e.get('dash_radius') or 0) / 1000,
            dpush=(e.get('dash_push_back') or 0) / 1000, dcool=(e.get('dash_cooldown') or 0) / 1000,
            dimm=(e.get('dash_immune_to_damage_time') or 0) / 1000,
            dtime=(e.get('dash_constant_time') or 0) / 1000, dland=(e.get('dash_landing_time') or 0) / 1000,
            jspd=(e.get('jump_speed') or 0) / 60,
            # Charges (Prince, Dark Prince, Battle Ram, Ram Rider). charge_range's unit is unclear;
            # /100 (tiles) is a guess, see Knobs.charge_distance.
            crange=(e.get('charge_range') or 0) / 100, cmult=(e.get('charge_speed_multiplier') or 0) / 100,
            dspec=e.get('damage_special') or 0)

    units, cards = {}, []

    def need(name, rarity):
        if name and name not in units:
            u = unit(name, rarity)
            if u:
                units[name] = u
                need(u['ds'], rarity)
                need(u['sc'], rarity)

    sources = d['troop'] + [b for b in d['building']
                            if b.get('key') and (b.get('elixir') or b.get('mana_cost'))]
    seen = set()
    for t in sources:
        k, n, u = t.get('key'), t.get('name_en') or t.get('name'), t.get('summon_character')
        if not k or not u or k in seen or n in seen or n.startswith(('Super ', 'Santa ')) or n == 'Terry':
            continue
        need(u, t.get('rarity'))
        if u not in units or not units[u]['hp'] or units[u]['hp'][0] <= 0:
            continue
        seen.update((k, n))
        c = dict(k=k, n=n, e=t.get('elixir') or t.get('mana_cost'), rar=t.get('rarity'),
                 type='building' if t in d['building'] else 'troop', u=u, c=t.get('summon_number') or 1,
                 u2=t.get('summon_character_second'), c2=t.get('summon_character_second_count') or 0)
        if c['u2']:
            need(c['u2'], t.get('rarity'))
        cards.append(c)

    for k, s in SPELLS.items():
        p = pr[s['proj']]
        cards.append(dict(
            k=k, n=s['n'], e=s['e'], rar=s['rar'], type='spell', kind=s['kind'],
            dmg=p.get('damage_per_level') or [p['damage']], ctp=p.get('crown_tower_damage_percent') or 0,
            push=(p.get('pushback') or 0) / 1000, speed=(p.get('speed') or 0) / 60,
            radius=(p.get('radius') or p.get('projectile_radius') or 0) / 1000,
            radius_y=(p.get('projectile_radius_y') or 0) / 1000,
            range=(p.get('projectile_range') or 0) / 1000))

    for tw in ('KingTower', 'PrincessTower'):
        need(tw, 'Common')
    cards.sort(key=lambda c: c['n'])
    out = Path(__file__).resolve().parents[1] / 'clashsim' / 'data' / 'card_stats.json'
    json.dump(dict(source='RoyaleAPI cr-api-data cards_stats.json (last updated 2023-10)',
                   level_start=START, units=units, cards=cards), open(out, 'w'), separators=(',', ':'))
    print(f'{len(cards)} cards, {len(units)} units -> {out}')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'cards_stats.json')
