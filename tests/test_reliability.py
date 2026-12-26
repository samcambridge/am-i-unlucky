"""Synthetic replay fixtures: no real player's data is stored."""
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from endstep.replay import Replay, apply_patch, game_result
from scripts.games import analyse
from scripts.stats import wilson_interval
from scripts.to_markdown import convert

ROOT = Path(__file__).resolve().parents[1]
HEADER = {'format': 'endstep-replay', 'formatVersion': 1, 'seat': 0,
          'players': [{'seat': 0, 'name': 'Tester'}, {'seat': 1, 'name': 'Opponent'}],
          'formatId': 'Pauper'}


def event(kind, message='', **fields):
    return {'k': 'event', 'event': {'type': kind, 'message': message, **fields}}


def pool(cards):
    return {'k': 'key', 'state': {'pendingAction': {
        'contextType': 'sideboard', 'message': 'Sideboard for Tester',
        'cardOptions': [{'name': name} for name in cards]}}}


def submit(indexes):
    return {'k': 'action', 'action': {'type': 'SIDEBOARD_SUBMIT', 'orderedCards': indexes}}


def start(player='Tester'):
    return event('GAME_STARTED', f'Game started. {player} goes first.')


def outcome(player):
    return event('GAME_OUTCOME', f'Winner: {player}', turnNumber=10, endReason='concede')


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)

    def write(self, records, compressed=False):
        path = self.dir / ('sample.esreplay' if compressed else 'sample.jsonl')
        opener = gzip.open if compressed else open
        with opener(path, 'wt', encoding='utf-8') as handle:
            for row in [HEADER, *records]:
                handle.write(json.dumps(row) + '\n')
        return path

    def test_plain_and_gzip_yield_identical_records(self):
        records = [start(), outcome('Tester')]
        self.assertEqual(Replay(self.write(records)).lines,
                         Replay(self.write(records, compressed=True)).lines)

    def test_array_patch_reuses_moved_card(self):
        card = {'id': '1', 'name': 'Plains', 'zone': 'Hand', 'tapped': False}
        patch = {'a': [{'id': '1', 'p': {'o': {'zone': {'s': 'Battlefield'}}}}]}
        result = apply_patch([], patch, {'1': card})
        self.assertEqual(result[0]['name'], 'Plains')
        self.assertEqual(result[0]['zone'], 'Battlefield')
        self.assertEqual(card['zone'], 'Hand')

    def test_outcome_labels_do_not_guess_losses(self):
        self.assertEqual(game_result({'message': 'Winner: Tester'}, 'Tester', 'Opponent'), ('win', True))
        self.assertEqual(game_result({'message': 'Winner: Opponent'}, 'Tester', 'Opponent'), ('loss', False))
        self.assertEqual(game_result({'message': 'Draw'}, 'Tester', 'Opponent'), ('draw', None))
        self.assertEqual(game_result({'message': 'Connection lost'}, 'Tester', 'Opponent'), ('unknown', None))

    def test_deck_is_resolved_against_each_current_pool(self):
        first = [f'Main {i}' for i in range(60)] + [f'Side {i}' for i in range(15)]
        second = list(reversed(first))
        indexes = list(range(1, 61))
        g = analyse(self.write([start(), outcome('Tester'), pool(first), submit(indexes),
                                start('Opponent'), outcome('Opponent'), pool(second), submit(indexes),
                                start(), event('GAME_OUTCOME', 'Draw')]))
        self.assertEqual(g[0]['deck'], first[:60])
        self.assertEqual(g[0]['deck_source'], 'inferred_first_60_of_75')
        self.assertEqual(g[1]['deck'], [first[i] for i in indexes])
        self.assertEqual(g[2]['deck'], [second[i] for i in indexes])
        self.assertEqual(g[2]['result'], 'draw')
        self.assertIsNone(g[2]['win'])
        self.assertTrue(g[0]['on_play'])
        self.assertFalse(g[1]['on_play'])

    def test_missing_submission_never_inherits_previous_deck(self):
        cards = [f'Card {i}' for i in range(75)]
        g = analyse(self.write([start(), outcome('Tester'), pool(cards), submit(list(range(60))),
                                start(), outcome('Opponent'), start(), outcome('Opponent')]))
        self.assertNotIn('deck', g[2])
        self.assertEqual(g[2]['deck_source'], 'unknown')

    def test_nonstandard_pool_not_silently_sliced(self):
        cards = [f'Card {i}' for i in range(76)]
        g = analyse(self.write([start(), outcome('Tester'), pool(cards), submit(list(range(61))),
                                start(), outcome('Tester')]))
        self.assertNotIn('deck', g[0])
        self.assertEqual(len(g[1]['deck']), 61)

    def test_invalid_indices_do_not_crash_or_guess(self):
        cards = [f'Card {i}' for i in range(75)]
        g = analyse(self.write([start(), outcome('Tester'), pool(cards), submit([999]), start()]))
        self.assertEqual(g[1]['deck_source'], 'unknown')
        self.assertEqual(g[1]['result'], 'unfinished')

    def test_markdown_and_game_table_agree_on_fresh_pool(self):
        path = self.write([start(), outcome('Tester'), pool(['Mountain', 'Plains']),
                           submit([0]), start(), outcome('Opponent'), submit([1]), start()])
        rows = analyse(path)
        markdown = convert(path)
        self.assertEqual(rows[1]['deck'], ['Mountain'])
        self.assertIn('[MY DECK FOR GAME 2] (1) 1 Mountain', markdown)
        self.assertEqual(rows[2]['deck_source'], 'unknown')
        self.assertIn('[MY DECK FOR GAME 3] unknown', markdown)
        self.assertNotIn('1 Plains', markdown)

    def test_markdown_invalid_sideboard_indices_never_crash_or_guess(self):
        for indexes in ([2], [-1], [0, 0], [True], ['0'], None):
            with self.subTest(indexes=indexes):
                path = self.write([start(), outcome('Tester'), pool(['Mountain', 'Plains']),
                                   submit(indexes), start()])
                self.assertEqual(analyse(path)[1]['deck_source'], 'unknown')
                self.assertIn('[MY DECK FOR GAME 2] unknown', convert(path))

    def test_unrelated_diff_does_not_reopen_consumed_pool(self):
        diff = {'k': 'diff', 'patch': {'o': {'life': {'s': 20}}}}
        path = self.write([start(), outcome('Tester'), pool(['Mountain', 'Plains']),
                           submit([0]), start(), diff, outcome('Opponent'), submit([1]), start()])
        self.assertEqual(analyse(path)[2]['deck_source'], 'unknown')
        self.assertIn('[MY DECK FOR GAME 3] unknown', convert(path))

    def test_markdown_uses_new_pool_order_for_each_game(self):
        path = self.write([start(), outcome('Tester'), pool(['Mountain', 'Plains']),
                           submit([0]), start(), outcome('Opponent'),
                           pool(['Plains', 'Mountain']), submit([0]), start()])
        self.assertEqual(analyse(path)[2]['deck'], ['Plains'])
        self.assertIn('[MY DECK FOR GAME 3] (1) 1 Plains', convert(path))

    def test_cli_json_and_stats_integration(self):
        self.write([start(), outcome('Tester'), start(), event('GAME_OUTCOME', 'Draw')])
        out = self.dir / 'games.json'
        subprocess.run([sys.executable, str(ROOT / 'scripts/games.py'), str(self.dir),
                        '--numbered', '-o', str(out)], check=True, capture_output=True, text=True)
        rows = json.loads(out.read_text())
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['match'], 'match_001')
        self.assertIsNone(rows[1]['win'])
        result = subprocess.run([sys.executable, str(ROOT / 'scripts/stats.py'), str(out)],
                                check=True, capture_output=True, text=True)
        self.assertIn('1 decided games', result.stdout)
        self.assertIn('95% CI', result.stdout)
        cards = subprocess.run([sys.executable, str(ROOT / 'scripts/card_usage.py'), str(self.dir)],
                               check=True, capture_output=True, text=True)
        self.assertIn('1 games (0 lost)', cards.stdout)


    def test_wilson_bounds_for_perfect_and_zero_records(self):
        low, high = wilson_interval(1, 1)
        self.assertAlmostEqual(high, 1)
        self.assertLess(low, 0.5)
        low, high = wilson_interval(0, 1)
        self.assertAlmostEqual(low, 0)
        self.assertGreater(high, 0.5)
        self.assertAlmostEqual(wilson_interval(50, 100)[0], 0.4038, places=3)


if __name__ == '__main__':
    unittest.main()
