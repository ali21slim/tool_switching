"""Synthetic paired escalation and campaign recovery checks."""
import unittest
from unittest.mock import patch
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from random import Random
import csv
import json

from test_router_e11 import example
from test_router import ROOT, fixture
import router_readiness_collection as campaign
import run_router_readiness as controller
from router_readiness_data import development_partition
import router_e11_metrics
import run_router_e11 as audit
from router_policy_comparison import compare


class EscalationTests(unittest.TestCase):
    def test_native_diagnostic_snapshot_skips_hgs_and_replays_both_routes(self):
        cbb = campaign.base.router
        worker = cbb.worker_at(ROOT / "build")
        rng = Random(42)
        original = fixture([set(rng.sample(range(18), 5)) for _ in range(12)], 18, 6)
        config = dict(cbb.source_config(.001), HGS="disabled")
        with cbb.Budget(3.) as budget:
            snapshot, diagnostic = cbb.prepare(worker, original, budget, config)
        self.assertIsNotNone(snapshot, diagnostic)
        self.assertEqual(snapshot["variant"], cbb.DIAGNOSTIC_VARIANT)
        self.assertFalse(snapshot["published_fidelity"])
        self.assertEqual(snapshot["stages"]["HGS"]["status"], "NOT_REQUIRED")
        with self.assertRaises(ValueError):
            cbb.fidelity_gate(True, config)
        if snapshot["status"] == "ROUTE_ELIGIBLE":
            for name in ("PI", "PE"):
                with cbb.Budget(1.) as budget:
                    result = cbb.run_exact_from_snapshot(worker, snapshot, name, .1, budget, original, config)
                self.assertEqual(result["snapshot_sha256"], snapshot["sha256"])
                self.assertEqual(result["initial_witness"], snapshot["witness"])
                self.assertEqual((result["initial_LB"], result["initial_UB"]), (snapshot["LB"], snapshot["UB"]))

    def test_shared_cap_escalates_only_after_two_timeouts(self):
        pre = {"key": "key", "order": ["PE", "PI"]}
        history = []
        for tier, cap in enumerate(campaign.CAPS):
            for arm in pre["order"]:
                latest = campaign.tier_index(history, campaign.CAPS)
                self.assertEqual(campaign.state_for(pre, latest, campaign.CAPS), (tier, arm, 1))
                history.append(dict(key="key", tier=tier, algorithm=arm, attempt=1,
                                    observation=dict(status="TIME_LIMIT", solver_cap_seconds=cap)))
        latest = campaign.tier_index(history, campaign.CAPS)
        self.assertIsNone(campaign.state_for(pre, latest, campaign.CAPS))

    def test_retry_is_bounded_and_resume_keeps_first_arm(self):
        pre = {"key": "key", "order": ["PE", "PI"]}
        latest = defaultdict(dict)
        for attempt in (1, 2):
            self.assertEqual(campaign.state_for(pre, latest, campaign.CAPS), (0, "PE", attempt))
            latest["key", 0]["PE"] = dict(observation=dict(status="ERROR"), attempt=attempt)
        self.assertEqual(campaign.state_for(pre, latest, campaign.CAPS), (0, "PI", 1))
        latest["key", 0]["PI"] = dict(observation=dict(status="TIME_LIMIT"), attempt=1)
        self.assertIsNone(campaign.state_for(pre, latest, campaign.CAPS))
        latest["key", 0]["PE"] = dict(observation=dict(status="PROVEN"), attempt=2)
        self.assertIsNone(campaign.state_for(pre, latest, campaign.CAPS))

    def test_partial_promotion_preserves_last_common_cap(self):
        pre, pair, arms, spec = example("TIME_LIMIT", "TIME_LIMIT", 1., 1.)
        spec["paired_caps_seconds"] = [1., 3., 12.]
        previous = {(pre["key"], 0): {name: dict(observation=arms[name]) for name in arms},
                    (pre["key"], 1): {"PI": dict(observation=dict(status="PROVEN"))}}
        tier, recorded = campaign.usable_tier(pre, previous, spec)
        self.assertEqual((tier, recorded["winner_proof"], recorded["T_PI"], recorded["charged_cost_PI"]),
                         (0, "UNKNOWN", None, 1.))

    def test_errors_keep_distinct_from_external_censor(self):
        pre, _, arms, spec = example("TIME_LIMIT", "TIME_LIMIT", 1., 1.)
        spec["preprocess"] = pre["snapshot"]["config"]
        with patch.object(campaign.base.router, "run_exact_from_snapshot", return_value=arms["PI"]["native"]):
            result = campaign.exact_arm(None, None, None, spec, pre, "PI", 1.)
            self.assertEqual(result["timeout_origin"], "EXTERNAL_WATCHDOG")
        with patch.object(campaign.base.router, "run_exact_from_snapshot", side_effect=OSError("crash")):
            result = campaign.exact_arm(None, None, None, spec, pre, "PI", 1.)
            self.assertEqual(result["status"], "ERROR")
            self.assertNotIn("timeout_origin", result)

    def test_nonzero_exit_observed_at_watchdog_is_not_censoring(self):
        fake = SimpleNamespace(child=SimpleNamespace(returncode=17), exited_before_watchdog=17,
                               deadline=10., begun=0., memory_bytes=100, peak_tree_rss_bytes=0,
                                   memory=SimpleNamespace(peak=0), stop=lambda: None,
                               poll=lambda: SimpleNamespace(reason="TIME_LIMIT", wall=10.))
        budget = SimpleNamespace(check=lambda: None, left=lambda: 10.)
        cbb = campaign.base.router
        with patch.object(cbb.targeted, "Process", return_value=fake):
            result, diagnostic = cbb.native_call(None, budget, {"mode": "solve"}, cap=10., memory_bytes=100)
        self.assertEqual(result["status"], "ERROR")
        self.assertEqual(result["termination_reason"], "PROCESS_EXIT_BEFORE_WATCHDOG")
        self.assertEqual(diagnostic["exit_code"], 17)

    def test_selection_spans_families_and_job_bands(self):
        rows = [dict(family="A", n_jobs=10, status="SELECTABLE", preprocess_priority=4),
                dict(family="A", n_jobs=20, status="SELECTABLE", preprocess_priority=2),
                dict(family="B", n_jobs=20, status="SELECTABLE", preprocess_priority=3),
                dict(family="A", n_jobs=21, status="SELECTABLE", preprocess_priority=1)]
        with patch.object(campaign.base, "candidate_plan", return_value=rows):
            plan = sorted(controller.make_plan({"seed": 42}, None, None), key=lambda r: r["preprocess_priority"])
        self.assertEqual([row["n_jobs"] for row in plan], [21, 20, 10, 20])

    def test_split_is_original_level_and_rejects_evaluation_membership(self):
        rows = [dict(family="A", n_jobs=15, status="SELECTABLE", fingerprint=f"fp{i}", instance_id=f"id{i}",
                     split="train") for i in range(10)]
        first = development_partition(rows, 42, campaign.job_band)
        self.assertEqual(first, development_partition(list(reversed(rows)), 42, campaign.job_band))
        self.assertEqual(sum(r["model_split"] == "validation" for r in first["assignments"]), 2)
        with self.assertRaisesRegex(ValueError, "restricted to frozen"):
            development_partition(rows + [dict(rows[0], split="test")], 42, campaign.job_band)
        with self.assertRaisesRegex(ValueError, "Duplicate original"):
            development_partition(rows + [dict(rows[0], instance_id="alias")], 42, campaign.job_band)

    def test_validation_threshold_uses_internal_validation_only(self):
        near = dict(model_split="validation", gap=5, t_pre=1., solver_cap_seconds=10.,
                    charge_PI=10., charge_PE=2., status_PI="TIME_LIMIT", status_PE="PROVEN")
        different = dict(near, model_split="train", charge_PI=1., charge_PE=10.)
        scores = {r["policy"]: r for r in compare("example", [different, near, near])}
        self.assertEqual(scores["PUBLISHED"]["proofs"], 0)
        self.assertEqual(scores["VALIDATION_SELECTED_IN_SAMPLE"]["selected_delta"], 5)
        self.assertEqual(scores["VALIDATION_LEAVE_ONE_ORIGINAL_OUT"]["end_to_end_seconds"], 6.)
        self.assertEqual(scores["CAP_ORACLE"]["oracle_seconds_recovered"], 1.)

    def test_export_features_and_labels_are_separate(self):
        pre, pair, arms, spec = example("TIME_LIMIT", "TIME_LIMIT", 1., 1.)
        pre.update(model_split="validation", paired=True, pair_finalized=False)
        observation = router_e11_metrics.metrics(pre, pair, arms, spec)
        exports, extras = audit.development_exports({}, {("p", "fp"): observation}, [pre], [])
        features = exports["validation_features"][0][0]
        labels = exports["validation_labels"][0][0]
        self.assertFalse({"pi_runtime_observed", "preferred_solver_under_cap", "collector_wall"} & features.keys())
        self.assertTrue(labels["pi_censored"])
        self.assertIsNone(labels["pi_runtime_observed"])
        self.assertIsNone(labels["preferred_solver_under_cap"])
        self.assertEqual(labels["pi_charged_seconds"], 1.)
        self.assertEqual(extras["training_readiness"]["status"], "BELOW_TARGET")

    def check_saved_campaign(self, archive):
        if not (archive / "summary.json").is_file():
            self.skipTest("Local saved expanded campaign is not present")
        from router_e11_inputs import digest
        from router_e11_report import PLOTS
        conserved = [p for p in archive.iterdir() if p.is_file()] + [campaign.base.targeted.DEFAULT_SPLIT]
        before = {path: digest(path.read_bytes()) for path in conserved}
        observed = json.loads((archive / "summary.json").read_bytes())
        with TemporaryDirectory() as directory, patch.object(audit, "make_plots", return_value=list(PLOTS)):
            out = audit.run(SimpleNamespace(archive=[archive], ledger=None, output_dir=Path(directory),
                                            split_file=None, approved_train_extension=None, reserved_manifest=None))
            actual = json.loads((out / "training_readiness.json").read_bytes())
            self.assertEqual(actual["valid_pairs"], observed["valid_pairs"])
            self.assertEqual(actual["identifiable_preferences"], observed["identifiable"])
            exported = {}
            for split in ("train", "validation"):
                with (out / f"{split}_labels.csv").open(newline="", encoding="utf-8") as file:
                    exported[split] = {r["fingerprint"] for r in csv.DictReader(file)}
            self.assertFalse(exported["train"] & exported["validation"])
            self.assertEqual(sum(map(len, exported.values())), actual["valid_pairs"])
        self.assertEqual({path: digest(path.read_bytes()) for path in conserved}, before)

    def test_saved_enriched_audit_reconciles_and_keeps_archive_unchanged(self):
        self.check_saved_campaign(controller.DEFAULT_OUTPUT)

    def test_saved_diagnostic_audit_reconciles_and_keeps_archive_unchanged(self):
        self.check_saved_campaign(controller.DIAGNOSTIC_OUTPUT)


if __name__ == "__main__":
    unittest.main()
