"""Initializer campaign validation/resume checks, without benchmark execution."""
import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('initializer_campaign', ROOT / 'scripts/run_initializer_campaign.py')
campaign = importlib.util.module_from_spec(spec)
spec.loader.exec_module(campaign)


class CampaignTests(unittest.TestCase):
    def test_literal_selection(self):
        rows = campaign.selection()
        self.assertEqual(len(rows), 48)
        self.assertEqual({r['family'] for r in rows}, {'Yanasse', 'Crama', 'Catanzaro', 'Mecler'})

    @unittest.skipUnless((ROOT / 'build/ssp_initializer.exe').exists() or (ROOT / 'build/ssp_initializer').exists(), 'build initializer first')
    def test_validation_and_resume(self):
        exe = ROOT / 'build' / ('ssp_initializer.exe' if sys.platform == 'win32' else 'ssp_initializer')
        row = dict(instance_id='fixture', family='fixture', n_jobs='4', n_tools='3', capacity='2',
                   normalized_path='tests/fixtures/repeated_tools.ssp', canonical_sha256='fixture')
        output = json.loads(subprocess.check_output([str(exe), '--instance', row['normalized_path'], '--method', 'dijkstra'], cwd=ROOT, text=True))
        campaign.validate(output, row, 'dijkstra')
        for key, bad_value in [('returned_permutation', [0, 0, 1, 2]), ('returned_U', output['baseline_U']+1),
                               ('expansions', 3001), ('anytime_greedy_completions', 1000), ('search_elapsed_ms', float('inf')),
                               ('method_best_source', 'invented'), ('hybrid_switched_at_expansion', 500)]:
            bad = copy.deepcopy(output); bad[key] = bad_value
            with self.subTest(key=key), self.assertRaises(ValueError):
                campaign.validate(bad, row, 'dijkstra')
        with tempfile.TemporaryDirectory(dir=ROOT / 'build') as directory, patch.object(campaign, 'OUT', Path(directory)):
            first, skipped = campaign.run_one(exe, row, 'dijkstra', 'signature', None)
            self.assertFalse(skipped); self.assertEqual(first['run_status'], 'VALID')
            with patch.object(campaign.subprocess, 'run', side_effect=AssertionError('saved run must not execute')):
                second, skipped = campaign.run_one(exe, row, 'dijkstra', 'signature', None)
            self.assertTrue(skipped); self.assertEqual(first, second)
            with self.assertRaisesRegex(ValueError, 'provenance mismatch'):
                campaign.run_one(exe, row, 'dijkstra', 'changed', None)
            with patch.object(campaign.subprocess, 'run', side_effect=subprocess.TimeoutExpired('mock', 120, output=b'partial', stderr=b'diagnostic')):
                timeout, skipped = campaign.run_one(exe, row, 'astar', 'signature', None)
            self.assertEqual(timeout['run_status'], 'TIMEOUT')
            self.assertEqual(timeout['stdout'], 'partial'); self.assertEqual(timeout['stderr'], 'diagnostic')
            with patch.object(campaign.subprocess, 'run', side_effect=AssertionError('timeout must be preserved')):
                again, skipped = campaign.run_one(exe, row, 'astar', 'signature', None)
            self.assertTrue(skipped); self.assertEqual(again, timeout)


if __name__ == '__main__':
    unittest.main()
