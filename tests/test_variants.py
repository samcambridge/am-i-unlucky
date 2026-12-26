"""Synthetic tests for explicit build labels and comparison reporting."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_reliability import HEADER, start, outcome, event, pool, submit

ROOT = Path(__file__).resolve().parents[1]


class VariantTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)
        self.out = self.dir / 'games.json'

    def replay(self, name, records):
        path = self.dir / name
        path.write_text(''.join(json.dumps(r) + '\n' for r in [HEADER, *records]))

    def export(self, *args):
        return subprocess.run([sys.executable, str(ROOT / 'scripts/games.py'), str(self.dir),
                               '--numbered', '-o', str(self.out), *args],
                              capture_output=True, text=True)

    def test_prefix_groups_by_declared_build_not_postboard_deck(self):
        # Identical postboard game decks can belong to different registered builds.
        common = [start(), outcome('Tester'), pool(['Mountain', 'Plains']),
                  submit([0]), start('Opponent'), outcome('Opponent')]
        self.replay('A_001.jsonl', common)
        self.replay('B_002.jsonl', common)
        self.replay('old.jsonl', [start(), event('GAME_OUTCOME', 'Draw')])
        result = self.export('--build-prefix')
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = json.loads(self.out.read_text())
        self.assertEqual([r['build'] for r in rows], ['A', 'A', 'B', 'B', None])
        self.assertEqual(rows[1]['deck'], rows[3]['deck'])
        self.assertEqual(rows[0]['match'], 'match_001')
        self.assertEqual(rows[-1]['build_source'], 'unknown')
        report = subprocess.run([sys.executable, str(ROOT / 'scripts/stats.py'), str(self.out),
                                 '--by-build'], capture_output=True, text=True, check=True).stdout
        self.assertIn('A: 2 recorded / 2 decided games, 1 replay(s)', report)
        self.assertIn('B: 2 recorded / 2 decided games, 1 replay(s)', report)
        self.assertIn('Unlabelled: 1 recorded / 0 decided games', report)
        self.assertIn('games within a match are related', report)

    def test_manifest_adds_matchup_without_guessing_unlabelled(self):
        self.replay('one.jsonl', [start(), outcome('Tester')])
        self.replay('two.jsonl', [start(), outcome('Opponent')])
        manifest = self.dir / 'manifest.csv'
        manifest.write_text('replay,build,matchup\none.jsonl,Challenger,Spy\n')
        result = self.export('--manifest', str(manifest))
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = json.loads(self.out.read_text())
        self.assertEqual(rows[0]['build'], 'Challenger')
        self.assertEqual(rows[0]['matchup'], 'Spy')
        self.assertEqual(rows[0]['build_source'], 'manifest')
        self.assertIsNone(rows[1]['build'])

    def test_manifest_rejects_duplicate_and_missing_replays(self):
        self.replay('one.jsonl', [start(), outcome('Tester')])
        manifest = self.dir / 'manifest.csv'
        manifest.write_text('replay,build\none.jsonl,A\none.jsonl,B\n')
        self.assertIn('duplicate replay', self.export('--manifest', str(manifest)).stderr)
        manifest.write_text('replay,build\nmissing.jsonl,A\n')
        self.assertIn('missing replay', self.export('--manifest', str(manifest)).stderr)

    def test_duplicate_prefix_keys_are_rejected(self):
        self.replay('A_001.jsonl', [start(), outcome('Tester')])
        self.replay('A_001.esreplay', [start(), outcome('Tester')])
        result = self.export('--build-prefix')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('duplicate build-prefixed replay keys', result.stderr)


if __name__ == '__main__':
    unittest.main()
