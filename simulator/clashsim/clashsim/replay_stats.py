"""Replay-era corrections to the legacy export. See PHYSICS_AUDIT.md for sources."""


def supplement(data):
    units = data['units']
    # The old export left projectile-only attackers with a zero melee entry.
    units['Princess'].update(dmg=[139,153,168,185,203,223,245,269], spl=2.0, lt=2.7)
    units['Firecracker'].update(dmg=[25,27,30,33,36,40,44,48,53,58,64,70,77,84,93,102],
                                spl=0.4, ps=500/60)
    units['Balloon']['dsc'] = 1
    units['BalloonBomb']['dd'] = [150,165,181,199,219,240,264,290,318,349,384]
    units['Berserker'] = dict(units['Knight'], n='Berserker', id='Berserker',
        hp=[350,385,423,465,511,560,616,675,742,815,896,983,1081,1186,1302,1431],
        dmg=[40,44,48,53,58,64,70,77,84,93,102,112,123,135,148,163],
        hs=0.6, lt=0.4, sp=1.5, rng=0.8)
    units['DecoyGoblin'] = dict(units['Goblin'], n='Decoy Goblin', id='DecoyGoblin',
        rar='Epic', hp=[51,56,61,67,74,81,89,98,108,119,130],
        dmg=[55,61,67,74,81,89,98,108,118,130,143])
    cards = {c['k']: c for c in data['cards']}
    cards['the-log'].update(dmg=[222,244,268,295,324,355,390,429], ctp=-87)
    cards['fireball']['ctp'] = -75
    cards['berserker'] = dict(cards['knight'], k='berserker', n='Berserker', u='Berserker', e=2)

    def spell(key, cost, rarity, radius, damage, **extra):
        cards[key] = dict(k=key, n=key.replace('-', ' ').title(), type='spell', kind=key,
                          e=cost, rar=rarity, radius=radius, dmg=damage, **extra)

    spell('rocket', 6, 'Rare', 2, [700,770,847,931,1022,1120,1232,1351,1484,1631,1792,1967,2163,2373],
          speed=350/60, push=1.8, ctp=-77)
    spell('lightning', 6, 'Epic', 3.5, [660,726,797,875,962,1057,1160,1276,1400,1536,1690])
    spell('earthquake', 3, 'Rare', 3.5, [38,42,46,51,56,61,67,74,81,89,98,108,118,130])
    spell('freeze', 4, 'Epic', 3, [72,79,87,95,105,115,126,138,152,167,184])
    spell('goblin-barrel', 3, 'Epic', 1.5, [0], speed=400/60)
    data['cards'] = list(cards.values())
    return data
