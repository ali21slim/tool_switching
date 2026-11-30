"""PI-style launcher: invocation budgets, readiness semantics, provenance checks."""
import copy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import run_router_readiness as runner
import router_readiness_collection as collection
import router_generation_build as builder
import paired_journal as journal


class PIStyleTests(unittest.TestCase):
    def test_auto_resume_uses_only_new_invocation_budget(self):
        args = runner.parse_args(['--hours', '1'])[1]
        self.assertEqual(args.command, 'auto')
        self.assertTrue(args.auto_mode)
        args.command = 'resume'
        saved = SimpleNamespace(state=dict(request=dict(caps=[10., 30., 120.]),
                               budget=dict(limit_seconds=54000., spent_seconds=600., reserved_through_seconds=650.)))
        _, limit, reserve, delta = runner.settings(args, saved)
        self.assertEqual(limit, 4250.)
        self.assertEqual(reserve, 120.)
        self.assertEqual(delta, -49750.)

    def test_old_readiness_target_is_not_a_dataset_ceiling(self):
        pairs = [dict(key=k, pair_status='OBSERVED_PAIR', winner_proof=arm, baseline_choice=arm,
                      family='A', n_jobs=10) for k, arm in [('a','PI'),('b','PE')]]
        rows = dict.fromkeys(journal.STREAMS, [])
        rows[journal.PAIRS] = pairs
        budget = SimpleNamespace(journal=SimpleNamespace(rows=rows), clock=lambda:0., check=lambda:None, left=lambda:100.)
        spec = dict(paired_caps_seconds=[1.,3.,12.], sha256='fixture', available_families=1,
                    available_bands=1, eligible_count=2, preprocess_cap_seconds=6.)
        with patch.object(collection, 'TARGET_PAIRS', 2), patch.object(collection, 'TARGET_PREFERENCES', 2):
            self.assertEqual(collection.collect({}, [], spec, None, budget, stop_at_readiness=True), 'PREFERRED_TARGET')
            self.assertEqual(collection.collect({}, [], spec, None, budget), 'SOURCE_EXHAUSTED')

    def test_legacy_resume_rejects_unpinned_expanded_sources_and_worker_change(self):
        migration = runner.base.targeted.a1.read(Path(runner.__file__).with_name('generation_migration.json'))
        old = dict(source_sha256={k:v[0] for k,v in migration['previous'].items()}, worker_sha256='old')
        old['source_sha256']['run_cbb.py'] = 'unchanged'
        old['sha256'] = runner.base.router.fingerprint(old)
        new = copy.deepcopy(old)
        new['source_sha256'].update(migration['patched'])
        new.pop('sha256')
        new['sha256'] = runner.base.router.fingerprint(new)
        self.assertFalse(runner.legacy_compatible(new, old))
        self.assertFalse(runner.legacy_compatible(dict(new, worker_sha256='different'), old))
        new['source_sha256']['run_cbb.py'] = 'changed'
        self.assertFalse(runner.legacy_compatible(new, old))

    def test_multiconfig_release_cache(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root / 'CMakeCache.txt'
            cache.write_text('CMAKE_CONFIGURATION_TYPES:STRING=Debug;Release;RelWithDebInfo\n')
            worker = root / 'Release' / 'ssp_router.exe'
            self.assertEqual(builder.release_cache(worker), cache)
            with self.assertRaises(ValueError):
                builder.release_cache(root / 'Debug' / 'ssp_router.exe')
            cache.write_text('CMAKE_BUILD_TYPE:STRING=Release\n')
            self.assertEqual(builder.release_cache(root / 'ssp_router'), cache)

    def test_worker_fingerprint_tracks_pe_source_and_compiler_options(self):
        old = builder.source_fingerprint()
        original = builder.targeted.a1.sha

        def modified(path):
            return "replacement-pe-header" if path.name == "pe_students.hpp" else original(path)

        with patch.object(builder.targeted.a1, "sha", side_effect=modified):
            self.assertNotEqual(builder.source_fingerprint(), old)
        with TemporaryDirectory() as tmp:
            cache = Path(tmp) / "CMakeCache.txt"
            cache.write_text("CMAKE_CXX_FLAGS_RELEASE:STRING=-O2\n")
            old = builder.toolchain_fingerprint(cache)
            cache.write_text("CMAKE_CXX_FLAGS_RELEASE:STRING=-O3\n")
            self.assertNotEqual(builder.toolchain_fingerprint(cache), old)

    def test_auto_resume_after_preferred_target(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'campaign'; path.mkdir()
            request, limit, _, _ = runner.settings(runner.parse_args(['start'])[1])
            store = journal.Journal(path, new_limit=limit, request=request)
            store.commit(dict(stop_reason='PREFERRED_TARGET'))
            args = runner.parse_args(['--hours', '1', '--output-dir', str(path)])[1]
            with patch.object(runner.base.router.balanced, 'active_campaigns', return_value=[]), \
                    patch.object(runner, 'additional_active_campaigns', return_value=[]), \
                    patch.object(builder, 'ensure_worker', side_effect=ValueError('worker checked')):
                with self.assertRaisesRegex(ValueError, 'worker checked'):
                    runner.campaign(args)
            self.assertEqual(args.command, 'resume')
            self.assertEqual(journal.Journal(path).state['stop_reason'], 'PREFERRED_TARGET')
