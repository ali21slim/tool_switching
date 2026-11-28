"""Regression coverage for the PI-aligned balanced collector."""
import sys
import tempfile
from pathlib import Path
from collections import Counter
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'PE-B&B/scripts'))
import run_pe_depth1_balanced as cli
from pe_balanced_scheduler import BalancedScheduler, BUCKETS, CAPS, WEIGHTS, PARENT_CAP
from pe_expanded_sources import roster
from pe_expanded_campaign import CampaignStore


def empty_legacy():
    return dict(target_counts=Counter(), cursors={}, proven=set(), keys=set())


class BalancedTests(unittest.TestCase):
    def test_exact_pi_roster(self):
        import run_pi_depth1_balanced_15h_v1 as pi
        class Budget:
            def check(self): pass
        inputs = pi.scan_inputs(pi.targeted.DEFAULT_SPLIT, Budget())
        expected = {**inputs['original'], **inputs['extension']}
        actual = {p['parent_id']: p['split'] for p in roster('train', balanced=True)['parents']}
        self.assertEqual(actual, {key: row['split'] for key, row in expected.items()})
        self.assertEqual(CAPS, pi.CAPS)
        self.assertEqual(WEIGHTS, pi.WEIGHTS)
        self.assertEqual(BUCKETS, pi.BUCKETS)
        self.assertEqual(PARENT_CAP, 900.)

    def test_legacy_read_only(self):
        args = cli.parse(['--hours', '15'])
        if not args.legacy_dir.exists():
            self.skipTest('no historical archive available')
        ledger = args.legacy_dir / CampaignStore.ledger
        before = ledger.read_bytes()
        enrolled, parents, legacy = cli.enrollment(args)
        self.assertEqual(ledger.read_bytes(), before)
        self.assertEqual(len(legacy['keys']) + legacy['excluded'], legacy['manifest']['original_count'])
        self.assertTrue(legacy['target_keys'] <= legacy['keys'])
        self.assertTrue(all(p['n'] >= 12 for p in parents))
        self.assertEqual(sum(legacy['target_counts'].values()), len(legacy['target_keys']))

    def test_waterline_raises_and_root_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CampaignStore(Path(tmp), recover=True)
            parents = [dict(parent_id='small', n=13), dict(parent_id='large', n=15)]
            legacy = empty_legacy()
            legacy['target_counts'] = Counter(dict.fromkeys(BUCKETS, 1000))
            scheduler = BalancedScheduler(parents, store, legacy)
            self.assertEqual([p['parent_id'] for p in scheduler.by_depth[13]], ['large'])
            self.assertEqual([p['parent_id'] for p in scheduler.by_depth[12]], ['large'])
            self.assertIsNotNone(scheduler.pick({}))
            self.assertEqual(set(scheduler.quotas.values()), {2000})
            self.assertFalse(scheduler.all_quotas_met())

    def test_parent_cap_and_proven_exhaustion(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CampaignStore(Path(tmp), recover=True)
            parents = [dict(parent_id='a', n=15), dict(parent_id='b', n=15)]
            legacy = empty_legacy()
            legacy['proven'] = {('b', r) for r in BUCKETS}
            scheduler = BalancedScheduler(parents, store, legacy)
            scheduler.parent_spent['a'] = 900.
            self.assertIsNone(scheduler.pick({}))

    def test_worker_time_not_count_ranking(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CampaignStore(Path(tmp), recover=True)
            scheduler = BalancedScheduler([dict(parent_id='a', n=15)], store, empty_legacy())
            scheduler.spent.update({10: 15., 11: 40., 12: 25., 13: 1.})
            self.assertEqual(scheduler.pick({})[1], 13)
            from types import SimpleNamespace
            worker = SimpleNamespace(clock=lambda: 2., begun=1.)
            self.assertIsNone(scheduler.pick({'a': (dict(mode='collect', r=13), worker)}))

    def test_legacy_cursor_and_pending_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CampaignStore(Path(tmp), recover=True)
            legacy = empty_legacy()
            legacy['cursors'][('a',10)] = 100
            scheduler = BalancedScheduler([dict(parent_id='a', n=15)], store, legacy)
            store.collections['a',10] = {'collection': {'status':'TIME_LIMIT','nodes':201}}
            self.assertEqual(scheduler.cursor(('a',10)), 200)
            store.by_bucket['a',10]['state'] = {'snapshot':{'visit_index':220}}
            self.assertEqual(scheduler.cursor(('a',10)), 220)
            store.latest['state'] = {'failure_reason':'GLOBAL_DEADLINE','vector_cap_s':2.}
            self.assertEqual(scheduler.action(('a',10))[0], 'evaluate')
            store.latest['state']['vector_cap_s'] = CAPS[10]
            self.assertEqual(scheduler.action(('a',10))[0], 'collect')


if __name__ == '__main__':
    unittest.main()
