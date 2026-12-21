import unittest

from validate_replays import ROOT, load_cases, mirrored_lanes, resolve_play, stats


class TestVariants(unittest.TestCase):
    def resolve(self, form='unknown', number=3, strict=False):
        event = dict(kind='play_card', card_key='goblin-barrel', card_play_number=number,
                     deck_card_key_candidates=['goblin-barrel-ev1'], form_at_play=form)
        return resolve_play(event, {'goblin-barrel-ev1': 16}, stats.cards(), not strict)

    def test_recorded_form_overrides_cycle(self):
        self.assertFalse(self.resolve('base')[3])
        self.assertTrue(self.resolve('evolved', 1)[3])

    def test_inference_and_strict_mode(self):
        self.assertEqual(self.resolve()[1:], (16, 'goblin-barrel-ev1', True, 'inferred evolution'))
        self.assertFalse(self.resolve(number=2)[3])
        self.assertIsNone(self.resolve(strict=True))

    def test_hero_fallback_and_ambiguity(self):
        event = dict(kind='play_card', card_key='berserker')
        deck = {'berserker-hero': 16}
        self.assertEqual(resolve_play(event, deck, stats.cards(), True),
                         ('berserker', 16, 'berserker-hero', False, 'base approximation'))
        deck['berserker'] = 11
        self.assertIsNone(resolve_play(event, deck, stats.cards(), True))
        self.assertIsNone(resolve_play(dict(kind='activate_ability', card_key=None),
                                       deck, stats.cards(), True))


class TestOrientation(unittest.TestCase):
    def test_horizontal_transform_on_recorded_commands(self):
        for name in ('replay-validation.json', 'replay-diagnostic-input.json'):
            for case in load_cases(ROOT/name):
                flip = mirrored_lanes(case)
                for e in case['events']:
                    pos = e.get('coordinates')
                    if pos:
                        x = pos['native_world_units']['x']
                        self.assertEqual(18000-x if flip else x, pos['raw_royaleapi_units']['x'])

    def test_reject_mixed_orientation(self):
        with self.assertRaises(ValueError):
            mirrored_lanes({'events': [{'coordinates': {'inversion_applied': b}}
                                       for b in (True, False)]})
