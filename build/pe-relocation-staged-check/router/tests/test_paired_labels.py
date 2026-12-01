"""Paired targets, frozen input eligibility, and durable resumption."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from test_router import ROOT, replay_fixture
import paired_journal as journal
import run_cbb as router
import run_paired_labels as labels
from paired_metrics import compute_features, feature_schema, pair_targets


def arm(status, wall=None):
    return dict(status=status, observed_wall_seconds=wall)


def fixture_snapshot():
    cfg = router.source_config(.001)
    return replay_fixture([{0, 1}, {2, 3}, {0, 2}, {1, 3}, {0, 1}], 4, 2, cfg)


class Targets(unittest.TestCase):
    def test_proof_and_censoring_patterns(self):
        cases = [
            (arm("PROVEN", .1), arm("TIME_LIMIT", .495), "PI", (.1, None), (.1, .5)),
            (arm("TIME_LIMIT", .498), arm("PROVEN", .2), "PE", (None, .2), (.5, .2)),
            (arm("PROVEN", .1), arm("PROVEN", .1), "TIE", (.1, .1), (.1, .1)),
            (arm("PROVEN", .25), arm("PROVEN", .125), "PE", (.25, .125), (.25, .125)),
            (arm("TIME_LIMIT"), arm("TIME_LIMIT"), "UNKNOWN", (None, None), (.5, .5)),
            (arm("ERROR"), arm("PROVEN", .2), "UNKNOWN", (None, .2), (None, .2)),
        ]
        for pi, pe, winner, proof_times, charge in cases:
            with self.subTest(pi=pi, pe=pe):
                record = pair_targets(dict(PI=pi, PE=pe), .5, .25, "PE")
                self.assertEqual(record["winner_proof"], winner)
                self.assertEqual((record["T_PI"], record["T_PE"]), proof_times)
                self.assertEqual((record["charged_cost_PI"], record["charged_cost_PE"]), charge)
                self.assertEqual(record["pair_status"], "UNUSABLE_PAIR" if None in charge else "OBSERVED_PAIR")
                for i, name in enumerate(("PI", "PE")):
                    self.assertEqual(record[f"end_to_end_charged_{name}"],
                                     None if charge[i] is None else .25 + charge[i])
                self.assertEqual(record["cap_regret"], None if None in charge else charge[1]-min(charge))

    def test_arm_late_proof_and_wrong_snapshot(self):
        _, snapshot = fixture_snapshot()
        base = dict(status="PROVEN", algorithm="PI", snapshot_sha256=snapshot["sha256"],
                    initial_witness=snapshot["witness"], initial_UB=snapshot["UB"], initial_LB=snapshot["LB"],
                    witness=snapshot["witness"], UB=snapshot["UB"], valid_LB=snapshot["UB"],
                    optimality_proven=True, optimal_objective=snapshot["UB"],
                    diagnostics=dict(charged_wall_seconds=.51, effective_watchdog_cap_seconds=.5))
        self.assertEqual(labels.validate_arm(base, snapshot, "PI", .5)["error_reason"], "INVALID_OR_LATE_PROOF")
        self.assertEqual(labels.validate_arm(dict(base, initial_LB=-1), snapshot, "PI", .5)["error_reason"],
                         "SNAPSHOT_MISMATCH")
        timeout = dict(base, status="TIME_LIMIT", optimality_proven=False, optimal_objective=None,
                       valid_LB=snapshot["LB"])
        for watchdog in (None, "TIME_LIMIT"):
            observation = labels.validate_arm(dict(timeout, diagnostics=dict(
                effective_watchdog_cap_seconds=.5, charged_wall_seconds=.5, watchdog=watchdog)), snapshot, "PI", .5)
            self.assertEqual(observation["status"], "TIME_LIMIT")
        rejected = labels.validate_arm(dict(timeout, diagnostics=dict(
            effective_watchdog_cap_seconds=.5, charged_wall_seconds=.5, watchdog="GLOBAL_DEADLINE")), snapshot, "PI", .5)
        self.assertEqual(rejected["error_reason"], "INVALID_OR_GLOBAL_TIMEOUT")

    def test_features_reload_without_outcome(self):
        _, snapshot = fixture_snapshot()
        features = compute_features(snapshot)
        restored = json.loads(json.dumps(snapshot))
        restored.update(winner_proof="PI", T_PI=.5, T_PE=.9, route_result={"status": "PROVEN"})
        self.assertEqual(compute_features(restored), features)
        self.assertEqual(json.loads((ROOT / "feature_schema.json").read_text()), feature_schema())
        self.assertEqual(set(features), {field["name"] for field in feature_schema()["features"]})


class Registry(unittest.TestCase):
    def row(self, key, **extra):
        return dict(dict(parent_id=key, family="test_family", n=15, m=4, c=2,
                         catalog_split="train", input_fingerprint="input-" + key, path=key + ".json",
                         source_relative_path=key + ".txt",
                         parent_sha="parent-" + key, raw_sha256="raw-" + key), **extra)

    def test_frozen_train_precedes_generic_split_and_reserved_fingerprints_close_aliases(self):
        catalog = {key: self.row(key) for key in ("train", "val", "test", "cross", "alias", "deep_alias",
                                                   "extension", "duplicate")}
        catalog["train"]["catalog_split"] = "val"
        catalog["alias"]["input_fingerprint"] = catalog["cross"]["input_fingerprint"]
        catalog["deep_alias"]["raw_sha256"] = catalog["alias"]["raw_sha256"]
        catalog["duplicate"]["parent_sha"] = catalog["val"]["parent_sha"]
        folds = dict(train="train", val="val", test="test")
        original, extended, excluded, _ = router.balanced.enrollment(
            catalog, folds, {"cross"}, set(), e11_train_precedence=True)
        self.assertEqual(set(original), {"train"})
        self.assertEqual(set(extended), {"extension"})
        self.assertEqual(excluded, {"val", "test", "cross", "alias", "deep_alias", "duplicate"})
        self.assertEqual(router.balanced.enrollment(catalog, folds, {"cross"}, set())[0], {})
        verified = dict(catalog=catalog, blocked_ids=excluded, folds=folds)
        candidates = {row["instance_id"]: row for row in labels.candidate_plan(verified, original, [], [], 42)}
        self.assertEqual(candidates["extension"]["status"], "NO_TRAIN_APPROVAL")
        self.assertEqual(candidates["alias"]["status"], "EVALUATION_OR_ALIAS_EXCLUDED")

    def test_approved_extension_and_unknown_identity(self):
        row = self.row("extension")
        approved = dict(row, split="train_extension")
        verified = dict(original={}, evidence={"frozen": "sha"}, catalog=dict(extension=row),
                        folds={}, extension=dict(extension=approved))
        with tempfile.TemporaryDirectory() as directory, patch.object(
                router.balanced, "scan_inputs", return_value=verified):
            file = Path(directory) / "approval.json"
            record = router.balanced.manifest_parent(approved)
            journal.atomic_json(file, dict(evidence=verified["evidence"], originals=[record]))
            self.assertEqual(labels.audit_registry(None, file, [], None)[1], dict(extension=approved))
            journal.atomic_json(file, dict(evidence=verified["evidence"], originals=[dict(record, parent_id="unknown")]))
            with self.assertRaisesRegex(ValueError, "unauthenticated"):
                labels.audit_registry(None, file, [], None)

    def test_duplicate_fingerprint_and_order_rotation(self):
        first = dict(self.row("a"), split="train")
        second = dict(self.row("b", input_fingerprint=first["input_fingerprint"]), split="train")
        rows = dict(a=first, b=second, c=dict(self.row("c", family="second"), split="train"))
        verified = dict(catalog=rows, folds={}, blocked_ids=set())
        plan = labels.candidate_plan(verified, rows, [], [], 42)
        self.assertEqual(plan, labels.candidate_plan(verified, rows, [], [], 42))
        self.assertEqual(plan[1]["status"], "DUPLICATE_FINGERPRINT")
        self.assertEqual(labels.arm_order(plan[0]["preprocess_priority"]),
                         list(reversed(labels.arm_order(plan[2]["preprocess_priority"]))))


class Durability(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.store = journal.Journal(self.path, new_limit=30., request=dict(options={"seed": 75}, worker_path="custom"))

    def test_failed_append_and_atomic_replace_leave_committed_prefix(self):
        self.store.commit(records={journal.PRE: [{"value": 1}]})
        stream = self.path / journal.PRE
        before = stream.read_bytes()
        with patch.object(journal, "json_line", side_effect=ValueError("before append")):
            with self.assertRaises(ValueError):
                self.store.commit(records={journal.PRE: [{"value": 2}]})
        self.assertEqual(stream.read_bytes(), before)
        store = journal.Journal(self.path)
        with patch.object(journal, "atomic_json", side_effect=PermissionError("before replace")):
            with self.assertRaises(PermissionError):
                store.commit(records={journal.PRE: [{"value": 2}]})
        self.assertGreater(len(stream.read_bytes()), len(before))
        with stream.open("ab") as file:
            file.write(b'{"incomplete":')
        (self.path / ".label_commit.json.leftover.tmp").touch()
        repaired = journal.Journal(self.path, repair=True)
        self.assertEqual(stream.read_bytes(), before)
        self.assertEqual(repaired.rows[journal.PRE], [{"value": 1}])
        self.assertEqual(repaired.state["request"]["options"], {"seed": 75})

    def test_crash_after_commit_retains_both_committed_streams(self):
        def replacement(path, value):
            original(path, value)
            raise KeyboardInterrupt

        original = journal.atomic_json
        with patch.object(journal, "atomic_json", side_effect=replacement), self.assertRaises(KeyboardInterrupt):
            self.store.commit(records={journal.ARMS: [{"algorithm": "PE"}], journal.PAIRS: [{"complete": True}]})
        restored = journal.Journal(self.path, repair=True)
        self.assertEqual(restored.rows[journal.ARMS], [{"algorithm": "PE"}])
        self.assertEqual(restored.rows[journal.PAIRS], [{"complete": True}])

    @unittest.skipUnless(os.name == "nt", "Windows sharing semantics")
    def test_real_windows_replace_denial_and_bounded_retry(self):
        destination = self.path / journal.LEDGER
        original = os.replace
        denied = []
        with destination.open("rb") as held:
            def release_after_denial(source, target):
                try:
                    original(source, target)
                except PermissionError as error:
                    denied.append(error.winerror)
                    held.close()
                    raise
            with patch.object(os, "replace", side_effect=release_after_denial):
                self.store.commit({"marker": "after retry"})
        self.assertIn(denied[0], journal.targeted.WINDOWS_REPLACE_ERRORS)
        self.assertEqual(journal.Journal(self.path).state["marker"], "after retry")
        before = destination.read_bytes()
        with destination.open("rb"), patch.object(journal.targeted, "REPLACE_RETRY_SECONDS", .06):
            with self.assertRaises(PermissionError):
                self.store.commit({"marker": "must not commit"})
        self.assertEqual(destination.read_bytes(), before)

    def test_second_process_cannot_write_until_lock_is_released(self):
        code = ("import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); "
                "from run_cbb import targeted\n"
                "with targeted.a2.writer(Path(sys.argv[2])): print('acquired')")
        command = [sys.executable, "-B", "-c", code, str(ROOT), str(self.path)]
        with journal.targeted.a2.writer(self.path):
            blocked = subprocess.run(command, capture_output=True, timeout=15)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertRegex(blocked.stderr.decode(), r"(?:PermissionError|BlockingIOError|OSError)")
        unblocked = subprocess.run(command, capture_output=True, timeout=15, check=True)
        self.assertIn(b"acquired", unblocked.stdout)

    def test_budget_recovers_lease_without_charging_time_offline(self):
        now = [10.]
        clock = lambda: now[0]
        budget = journal.CampaignBudget(self.store, 10., clock)
        budget.begin()
        now[0] = 11.
        phases = [dict(key="same-original", phase="PI")]
        budget.book(phases, cap=2.)
        self.assertEqual(self.store.state["budget"]["reserved_through_seconds"], 5.)
        now[0] = 500.
        reopened = journal.Journal(self.path, repair=True)
        resumed = journal.CampaignBudget(reopened, 500., clock)
        self.assertEqual(resumed.prior, 5.)
        self.assertEqual(resumed.left(), 22.)
        resumed.begin()
        self.assertEqual([r["event"] for r in reopened.rows[journal.CUTS]],
                         ["INTERRUPTED_BEFORE_COMMIT", "UNCLEAN_BUDGET_RESERVATION"])
        now[0] = resumed.work_deadline - .1
        with self.assertRaises(journal.targeted.BudgetExpired):
            resumed.book([], cap=.2)
        resumed.finish({"stop_reason": "TIME_LIMIT"})
        self.assertEqual(reopened.state["budget"]["spent_seconds"], reopened.state["budget"]["reserved_through_seconds"])
        self.assertLess(reopened.state["budget"]["spent_seconds"], 30.)

    def test_collector_skips_preprocessing_proof_and_resumes_missing_arm(self):
        _, snapshot = fixture_snapshot()
        naming = [dict(instance_id=name, fingerprint=name, family="test", n_jobs=5, split="train",
                       preprocess_priority=rank, status="SELECTABLE")
                  for rank, name in enumerate(("prove", "route"), 1)]
        keys = labels.campaign_keys(naming, "config")
        spec = dict(sha256="config", worker_sha256="worker", workers=1, preprocess_cap_seconds=2.,
                    solver_cap_seconds=.5, memory_limit_bytes_per_worker=10**8, gaps=[],
                    preprocess=router.source_config(.001), max_originals=2, max_pairs=1)
        proof = dict(snapshot, status="PREPROCESS_PROVEN", LB=snapshot["UB"], proving_stage="PE_short")
        def prepared(worker, original, budget, config, **kwargs):
            return (proof if original == "prove" else snapshot), {}

        def timed_out(worker, frozen, algorithm, cap, *args, **kwargs):
            return dict(status="TIME_LIMIT", algorithm=algorithm, snapshot_sha256=frozen["sha256"],
                        initial_witness=frozen["witness"], initial_UB=frozen["UB"], initial_LB=frozen["LB"],
                        witness=frozen["witness"], UB=frozen["UB"], valid_LB=frozen["LB"],
                        diagnostics=dict(watchdog="TIME_LIMIT", charged_wall_seconds=cap,
                                         effective_watchdog_cap_seconds=cap))

        def abort_second(worker, frozen, algorithm, cap, *args, **kwargs):
            if algorithm == "PI":
                raise RuntimeError("interrupted")
            return timed_out(worker, frozen, algorithm, cap, *args, **kwargs)

        with patch.object(router, "pick_training", side_effect=lambda registry, name: name), patch.object(
                router, "prepare", side_effect=prepared) as preprocess, patch.object(
                router, "run_exact_from_snapshot", side_effect=abort_second):
            budget = journal.CampaignBudget(self.store, time.perf_counter())
            budget.begin()
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                labels.collect(None, naming, budget, spec, None)
            self.assertEqual(preprocess.call_count, 2)
        reopened = journal.Journal(self.path, repair=True)
        pre, arms, complete = labels.restore(reopened)
        self.assertEqual(pre[keys["prove"]]["status"], "PREPROCESS_PROVEN")
        self.assertEqual(set(arms[keys["route"]]), {"PE"})
        self.assertEqual(complete, {})
        with patch.object(router, "pick_training", side_effect=lambda registry, name: name), patch.object(
                router, "prepare") as preprocess, patch.object(
                router, "run_exact_from_snapshot", side_effect=timed_out) as solve:
            resume = journal.CampaignBudget(reopened, time.perf_counter())
            resume.begin()
            self.assertEqual(labels.collect(None, naming, resume, spec, None), "PAIR_LIMIT")
            preprocess.assert_not_called()
            self.assertEqual(solve.call_count, 1)
            self.assertEqual(solve.call_args.args[2], "PI")
        self.assertEqual(len(reopened.rows[journal.PAIRS]), 1)
        pair = reopened.rows[journal.PAIRS][0]
        self.assertEqual(pair["key"], keys["route"])
        self.assertEqual(pair["winner_proof"], "UNKNOWN")
        self.assertIsNone(pair["T_PI"])
        self.assertEqual(pair["charged_cost_PI"], .5)


if __name__ == "__main__":
    unittest.main()
