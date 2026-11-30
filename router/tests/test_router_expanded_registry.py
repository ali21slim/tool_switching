"""Regression checks for strict PI enrollment and the isolated v3 campaign."""
import unittest
from collections import Counter
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import run_router_readiness as runner
from router_readiness_data import development_partition
from router_readiness_collection import job_band
from train_router_xgboost import load

class ExpandedRegistryTests(unittest.TestCase):
    def test_trainer_accepts_approved_extension_and_preserves_split_gate(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            row = dict(fingerprint="p", original_id="original", model_split="train",
                       frozen_split="train_extension", gap="7")

            def write(kind, value):
                with (root / f"train_{kind}.csv").open("w", encoding="utf-8", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=list(value))
                    writer.writeheader()
                    writer.writerow(value)

            write("features", row)
            write("labels", row)
            self.assertEqual(load(root, "train", ["gap"]), [(row, {"gap": "7"})])
            write("labels", dict(row, frozen_split="test"))
            with self.assertRaisesRegex(ValueError, "frozen split"):
                load(root, "train", ["gap"])

    def test_exact_pi_enrollment_and_no_leakage(self):
        budget = SimpleNamespace(check=lambda: None)
        split = runner.base.targeted.DEFAULT_SPLIT
        inputs = runner.base.router.balanced.scan_inputs(split, budget)
        verified, registry, evidence = runner.expanded_registry(split, budget)
        self.assertEqual(registry, {**inputs['original'], **inputs['extension']})
        self.assertEqual(evidence, inputs['evidence'])
        self.assertFalse(set(registry) & verified['blocked_ids'])
        self.assertTrue(all(row['n'] >= 15 for row in inputs['extension'].values()))
        self.assertTrue(all(row['catalog_split']=='train' for row in registry.values()))
        plan = runner.stratified_plan({'seed':42}, verified, registry)
        selectable = [r for r in plan if r['status']=='SELECTABLE']
        self.assertEqual({r['instance_id'] for r in selectable}, set(registry))
        self.assertEqual(len({r['fingerprint'] for r in selectable}), len(registry))
        partition = development_partition(plan,42,job_band)['assignments']
        self.assertEqual(Counter(r['frozen_split'] for r in partition), Counter(r['split'] for r in selectable))
        self.assertEqual(len({r['fingerprint'] for r in partition}), len(partition))
        self.assertGreater(max(r['n_jobs'] for r in selectable),15)

    def test_new_campaign_defaults_and_watchdog_override(self):
        _, args = runner.parse_args(['--hours','15'])
        self.assertEqual(args.output_dir.name,'readiness_enriched_v3')
        args.command = "start"
        req, _, _, _ = runner.settings(args)
        self.assertEqual(req['campaign_format'],4)
        self.assertEqual(req['options']['preprocess_cap_seconds'],60.)
        self.assertEqual(req['options']['workers'],1)
        self.assertEqual(req['caps'],[10.,30.,120.])
        _, args = runner.parse_args(['--hours','15','--preprocess-cap-seconds','120'])
        args.command = "start"
        self.assertEqual(runner.settings(args)[0]['options']['preprocess_cap_seconds'],120.)
