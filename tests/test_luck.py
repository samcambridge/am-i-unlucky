"""Regression: a fetched land is not a random draw."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.luck import library_delta

ROOT = Path(__file__).resolve().parents[1]
HEADER = {'format': 'endstep-replay', 'formatVersion': 1, 'seat': 0,
          'players': [{'seat': 0, 'name': 'Tester'}, {'seat': 1, 'name': 'Other'}],
          'formatId': 'Pauper'}


def event(kind, message='', **fields):
    return {'k': 'event', 'event': {'type': kind, 'message': message, **fields}}


def card(id_, name, land=False):
    return {'id': id_, 'name': name, 'types': ['Land' if land else 'Creature']}


def fixture(path, fetched, classify_all=True):
    lands = [card(i, 'Plains', land=True) for i in range(20)]
    spells = [card(i, 'Novice Inspector') for i in range(20, 60)]
    if not classify_all:
        spells[-1] = {'id': 59, 'name': 'Unseen card'}
    board = [lands[3]] if fetched else []
    opening = lands[:2] + spells[:5]
    records = [HEADER, event('GAME_STARTED', 'Game started. Tester goes first.'),
               {'k': 'key', 'state': {'players': [{'name': 'Tester', 'hand': opening,
                'battlefield': [], 'librarySize': 53}]}},
               event('HAND_KEPT', 'Tester kept 7.', playerName='Tester', amount=7)]
    for own_turn in range(1, 6):
        hand = opening if own_turn < 5 else opening + [lands[2]] + spells[5:8]
        lib = 53 if own_turn < 5 else 49 - int(fetched)
        records += [
            {'k': 'key', 'state': {'players': [{'name': 'Tester', 'hand': hand,
              'battlefield': board if own_turn == 5 else [], 'librarySize': lib}]}},
            event('TURN_BEGAN', playerName='Tester', turnNumber=2 * own_turn - 1),
            event('TURN_PHASE', phase='MAIN1'),
        ]
    if fetched:
        records.append(event('CARD_ZONE_CHANGE', 'Plains Library -> Battlefield'))
    records += [event('GAME_OUTCOME', 'Winner: Tester', turnNumber=10),
                {'k': 'key', 'state': {'pendingAction': {'contextType': 'sideboard',
                'message': 'Sideboard for Tester', 'cardOptions': lands + spells + spells[:15]}}}]
    path.write_text(''.join(json.dumps(row) + '\n' for row in records))


class LuckTests(unittest.TestCase):
    def test_fetch_changes_library_depletion_but_not_random_draw_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            fixture(directory / 'draw_only.jsonl', fetched=False)
            fixture(directory / 'fetch.jsonl', fetched=True)
            result = subprocess.run([sys.executable, str(ROOT / 'scripts/luck.py'), tmp,
                                     '--library-delta'], check=True, capture_output=True, text=True)
            output = result.stdout
            self.assertIn('Opening 7s: 2', output)
            self.assertIn('Post-keep draw luck not estimated: 2 eligible windows', output)
            self.assertIn('library depletion 9, visible-land change 3', output)
            self.assertNotIn('SD)', output)
            self.assertNotIn('Lands drawn after keeping 7', output)

    def test_unknown_card_type_skips_opening_hand_estimate(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture(Path(tmp) / 'unknown.jsonl', fetched=False, classify_all=False)
            output = subprocess.run([sys.executable, str(ROOT / 'scripts/luck.py'), tmp],
                                    check=True, capture_output=True, text=True).stdout
            self.assertIn('Opening 7s: 0 (skipped for unknown deck card types: 1)', output)

    def test_library_delta_returns_descriptive_not_statistical_data(self):
        base = {'deck': ['Card'] * 60, 'mulls': 0,
                'turns': [{'main1': {'lib': 53, 'lands_seen': 2}} for _ in range(5)]}
        base['turns'][-1]['main1'] = {'lib': 49, 'lands_seen': 3}
        self.assertEqual(library_delta(base, 2), (4, 1))
        base['turns'][-1]['main1'] = {'lib': 48, 'lands_seen': 4}
        self.assertEqual(library_delta(base, 2), (5, 2))


if __name__ == '__main__':
    unittest.main()
