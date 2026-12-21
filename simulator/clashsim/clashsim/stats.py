"""Card and unit stats, loaded from data/card_stats.json (see scripts/build_stats.py)."""
import json
from functools import lru_cache
from pathlib import Path

_PATH = Path(__file__).resolve().parent / 'data' / 'card_stats.json'


@lru_cache(maxsize=1)
def _data():
    from .replay_stats import supplement
    return supplement(json.loads(_PATH.read_text(encoding="utf-8")))


def units():
    return _data()['units']


def cards():
    return {c['k']: c for c in _data()['cards']}


def unit(uid):
    return units()[uid]


def card(key):
    try:
        return cards()[key]
    except KeyError:
        raise KeyError(f'Unknown card {key!r}. Card keys look like "hog-rider" or "the-log".') from None


def level_index(rarity, level):
    """Index into a per-level table. Tables start at each rarity's first level (Rare starts at 3)."""
    return max(0, level - _data()['level_start'].get(rarity, 1))


def at_level(table, rarity, level):
    if not table:
        return 0
    return table[min(level_index(rarity, level), len(table) - 1)]


class Cycle:
    """Deck cycle: 4 cards in hand, the rest queued; a played card goes to the back of the queue."""

    def __init__(self, deck, rng, hand_size=4):
        if len(deck) != 8 or len(set(deck)) != 8:
            raise ValueError('A deck needs 8 different cards.')
        for k in deck:
            card(k)
        order = list(deck)
        rng.shuffle(order)
        self.hand = order[:hand_size]
        self.queue = order[hand_size:]

    @property
    def next(self):
        return self.queue[0]

    def play(self, key):
        i = self.hand.index(key)
        self.hand[i] = self.queue.pop(0)
        self.queue.append(key)
