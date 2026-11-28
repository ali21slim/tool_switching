"""Router E11 accounting and validation using saved records and offline fixtures only."""

from argparse import Namespace
import copy
import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_paired_labels import fixture_snapshot
import paired_journal as journal
from paired_metrics import compute_features
import router_e11_inputs as inputs
import router_e11_metrics as metrics
import run_router_e11 as audit


def example(pi_status="PROVEN", pe_status="PROVEN", pi_wall=.25, pe_wall=.5):
    _, snapshot = fixture_snapshot()
    row = dict(snapshot=snapshot, source="fixture", protocol="config", instance_id="a", family="fixtures",
               n_jobs=5, split="train", fingerprint="original", gap_bucket="<=2",
               features=compute_features(snapshot), feature_wall_seconds=.001, order=["PI", "PE"], key="key")
    spec = dict(solver_cap_seconds=1., sha256="spec", worker_sha256="worker", workers=1,
                memory_limit_bytes_per_worker=10**6)
    arms = {}
    for action, status, wall in (("PI", pi_status, pi_wall), ("PE", pe_status, pe_wall)):
        proven = status == "PROVEN"
        native = dict(status=status, algorithm=action, snapshot_sha256=snapshot["sha256"], final_cap_seconds=1.,
                      initial_witness=snapshot["witness"], initial_UB=snapshot["UB"], initial_LB=snapshot["LB"],
                      optimality_proven=proven, optimal_objective=snapshot["UB"] if proven else None,
                      witness=snapshot["witness"], UB=snapshot["UB"],
                      valid_LB=snapshot["UB"] if proven else snapshot["LB"], nodes=12 if action == "PI" else 7,
                      termination_reason="TREE_COMPLETE" if proven else "TIME_LIMIT",
                      diagnostics=dict(watchdog=None if proven else "TIME_LIMIT", exit_code=0 if proven else 1,
                                       charged_wall_seconds=wall, effective_watchdog_cap_seconds=1.,
                                       native_cap_seconds=.98, memory_limit_bytes=10**6))
        arms[action] = inputs.collector.validate_arm(native, snapshot, action, 1.)
    return dict(row, status="READY"), inputs.collector.make_pair(row, arms, spec), arms, spec


class RuntimeAccounting(unittest.TestCase):
    def test_published_boundary_ties_and_faster_policy(self):
        self.assertEqual(inputs.cbb.threshold(7, 5, 2), "PE")
        self.assertEqual(inputs.cbb.threshold(8, 5, 2), "PI")
        for pi, pe, expected in ((.25, .25, "TIE"), (.5, .25, "PE"), (.25, .5, "PI")):
            with self.subTest(pi=pi, pe=pe):
                pre, pair, arms, spec = example(pi_wall=pi, pe_wall=pe)
                inputs.check_pair(pair, pre, arms, spec)
                row = metrics.metrics(pre, pair, arms, spec)
                self.assertEqual(row["cap_choice"], expected)
                self.assertGreaterEqual(row["cap_regret"], 0.)
                self.assertLessEqual(row["cost_oracle_cap"], row["cost_base"])
                self.assertAlmostEqual(row["cost_oracle_cap"], pair["t_pre"] + min(pi, pe))
                self.assertTrue(all(0 <= row[f"charge_{action}"] <= 1. for action in inputs.ALGORITHMS))

    def test_censor_and_extra_proof_are_distinct(self):
        pre, pair, arms, spec = example(pe_status="TIME_LIMIT", pe_wall=1.01)
        row = metrics.metrics(pre, pair, inputs.check_pair(pair, pre, arms, spec), spec)
        self.assertEqual(row["baseline"], "PE")
        self.assertTrue(row["extra_proof"])
        self.assertIsNone(row["T_PE"])
        self.assertEqual(row["charge_PE"], 1.)
        pre, pair, arms, spec = example("TIME_LIMIT", "TIME_LIMIT", 1.01, 1.00)
        row = metrics.metrics(pre, pair, inputs.check_pair(pair, pre, arms, spec), spec)
        self.assertEqual(row["proof_choice"], "UNKNOWN")
        self.assertEqual(row["cap_choice"], "TIE")
        self.assertNotEqual(row["nodes_PI"], row["nodes_PE"])
        self.assertFalse(row["identifiable"])
        self.assertFalse(row["extra_proof"])

    def test_reject_wrong_snapshots_caps_errors_and_proof_objectives(self):
        checks = [
            ("SNAPSHOT_MISMATCH", "native", "snapshot_sha256", "different"),
            ("MISMATCHED_SOLVER_CAP", "native", "final_cap_seconds", .7),
            ("MISMATCHED_NATIVE_CAP", "diagnostics", "native_cap_seconds", .9),
            ("EXACT_SOLVER_ERROR", "arm", "status", "ERROR"),
        ]
        for reason, layer, key, value in checks:
            with self.subTest(reason=reason):
                pre, pair, arms, spec = example()
                arm = arms["PE"]
                target = {"arm": arm, "native": arm["native"], "diagnostics": arm["native"]["diagnostics"]}[layer]
                target[key] = value
                with self.assertRaisesRegex(ValueError, reason):
                    inputs.check_pair(pair, pre, arms, spec)
        pre, pair, arms, spec = example()
        arm = arms["PE"]["native"]
        arm["optimal_objective"] = arm["UB"] = arm["valid_LB"] = arm["UB"] - 1
        with patch.object(inputs.cbb.balanced, "witness_objective", side_effect=[arms["PI"]["native"]["UB"], arm["UB"]]):
            with self.assertRaisesRegex(ValueError, "HARD_ERROR_INCONSISTENT_PROOF"):
                inputs.check_pair(pair, pre, arms, spec)

    def test_threshold_sweep_uses_charges_for_censored_arms(self):
        pre, pair, arms, spec = example(pe_status="TIME_LIMIT", pe_wall=1.02)
        row = metrics.metrics(pre, pair, arms, spec)
        boundary = dict(row, gap=4)
        sweeps = {result["delta"]: result for result in metrics.sweep("fixture", [boundary])}
        self.assertEqual(sweeps[3]["final_seconds"], .25)
        self.assertEqual(sweeps[4]["final_seconds"], 1.)
        self.assertEqual(sweeps[4]["proofs"], 0)
        self.assertAlmostEqual(sweeps[4]["end_to_end_seconds"], 1. + row["t_pre"])
        self.assertEqual(metrics.bootstrap([row] * 29), {})

    def test_bootstrap_resamples_thirty_independent_originals(self):
        pre, pair, arms, spec = example(pe_status="TIME_LIMIT", pe_wall=1.02)
        row = metrics.metrics(pre, pair, arms, spec)
        observations = [dict(row, fingerprint=str(i)) for i in range(30)]
        with patch.object(metrics, "BOOTSTRAP_REPEATS", 20):
            bands = metrics.bootstrap(observations)
        self.assertEqual(set(bands), {"end_to_end_gain", "baseline_agreement", "extra_proof_fraction"})
        self.assertEqual(bands["extra_proof_fraction"], {"low": 1., "high": 1., "draws": 20})


class ArchivedEvidence(unittest.TestCase):
    def test_committed_malformed_row_is_quarantined_and_uncommitted_tail_is_ignored(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            committed = b'{"key":"first"}\n{invalid}\n'
            tail = b'{"key":"interrupted"'
            (path / journal.PAIRS).write_bytes(committed + tail)
            ledger = path / journal.LEDGER
            ledger.write_bytes(journal.json_line(dict(version=1, offsets=dict(
                dict.fromkeys(journal.STREAMS, 0), **{journal.PAIRS: len(committed)}))))
            _, streams, files, malformed = inputs.archive(path, ledger)
            self.assertEqual(streams[journal.PAIRS], [{"key": "first"}])
            self.assertEqual(malformed[0]["row"], 2)
            self.assertEqual(files[journal.PAIRS]["ignored_tail_bytes"], len(tail))
            self.assertEqual((path / journal.PAIRS).read_bytes(), committed + tail)

    def test_dedup_duplicate_retry_and_conflicting_repeat(self):
        pre, pair, arms, spec = example()
        second = copy.deepcopy((pre, pair, arms, spec))
        second[0]["source"] = "later-fixture"
        issues = []
        rows, selected, _, _ = audit.candidates_for_analysis(
            [second, (pre, pair, arms, spec)], [pre, second[0]], issues)
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(selected), 1)
        self.assertEqual(issues[0]["reason"], "DUPLICATE_SNAPSHOT")
        second[1]["T_PI"] = .1
        issues = []
        rows, selected, _, _ = audit.candidates_for_analysis(
            [second, (pre, pair, arms, spec)], [pre, second[0]], issues)
        self.assertFalse(rows or selected)
        self.assertIn("HARD_ERROR", issues[0]["reason"])

    def test_valid_train_extension_and_excluded_or_conflicting_identity(self):
        pre, _, _, _ = example()
        snapshot = pre["snapshot"]
        authorized = dict(instance_id=snapshot["instance"]["instance_id"], status="SELECTABLE", family=pre["family"],
                          n_jobs=pre["n_jobs"], preprocess_priority=1, fingerprint=pre["fingerprint"],
                          split="train_extension")
        pre.update({k: authorized[k] for k in ("instance_id", "preprocess_priority", "split")})
        pre["key"] = inputs.collector.campaign_keys([authorized], "fixture")[pre["instance_id"]]
        pre["gap_bucket"] = inputs.gap_bucket(snapshot["gap"])
        pre["t_pre"] = snapshot["preprocessing_wall_seconds"]
        original = pre["instance_id"]
        registry = dict(catalog={original: {}}, blocked_ids=set())
        eligible = {original: {}}
        plan = {original: authorized}
        spec = dict(sha256="fixture", preprocess=snapshot["config"], gaps=[])
        with patch.object(inputs.cbb, "identity"), patch.object(inputs.cbb, "validate_snapshot") as validate:
            inputs.check_pre(pre, registry, eligible, plan, spec)
            validate.assert_called_once()
        for changes, reason in (
            (dict(blocked_ids={original}), "FROZEN_EVALUATION_OR_ALIAS"),
            (dict(catalog={}), "UNKNOWN_ORIGINAL"),
        ):
            with self.assertRaisesRegex(ValueError, reason):
                inputs.check_pre(pre, dict(registry, **changes), eligible, plan, spec)
        with self.assertRaisesRegex(ValueError, "MISSING_TRAIN_ASSIGNMENT"):
            inputs.check_pre(pre, registry, {}, plan, spec)
        with self.assertRaisesRegex(ValueError, "FINGERPRINT_OR_SPLIT"):
            inputs.check_pre(dict(pre, fingerprint="altered"), registry, eligible, plan, spec)
        with self.assertRaisesRegex(ValueError, "AMBIGUOUS_ALIAS"):
            inputs.check_pre(pre, registry, eligible, {original: dict(authorized, status="DUPLICATE_FINGERPRINT")}, spec)

    def test_audit_reads_only_committed_data_and_reconciles_real_pilot(self):
        archive = audit.ARCHIVE
        if not (archive / journal.LEDGER).exists():
            self.skipTest("Local saved Router pilot is not present")
        partitions = [inputs.collector.targeted.DEFAULT_SPLIT]
        paths = [archive / name for name in (*journal.STREAMS, journal.LEDGER)] + partitions
        before = {path: inputs.digest(path.read_bytes()) for path in paths}
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp)
            saved = destination / "copy"
            saved.mkdir()
            for source in archive.iterdir():
                if source.is_file():
                    (saved / source.name).write_bytes(source.read_bytes())
            stream = saved / journal.PRE
            with stream.open("ab") as file:
                file.write(b'{"unfinished":')
            with patch.object(inputs.cbb, "native_call", side_effect=AssertionError("Audit called native solver")), \
                    patch.object(audit, "make_plots", return_value=[]):
                output = audit.run(Namespace(archive=[saved], ledger=[saved / journal.LEDGER],
                                             output_dir=destination / "audit", split_file=None,
                                             approved_train_extension=None, reserved_manifest=None))
            self.assertTrue(stream.read_bytes().endswith(b'{"unfinished":'))
            source = str(saved.resolve())
            manifest = json.loads((output / "audit_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["archive_inputs"][source][journal.PRE]["ignored_tail_bytes"], 14)
            with (output / "group_summary.csv").open(encoding="utf-8", newline="") as file:
                rows = list(csv.DictReader(file))
            total = next(row for row in rows if row["stratum"] == "all")
            self.assertEqual((total["attempted_originals"], total["preprocess_proven"], total["n"],
                              total["neither_proven"], total["informative"]), ("6", "4", "2", "2", "0"))
            report = (output / "REPORT.md").read_text(encoding="utf-8")
            self.assertIn("PENDING REPRESENTATIVE DATA", report)
            self.assertIn("0/0", report)
        self.assertEqual({path: inputs.digest(path.read_bytes()) for path in paths}, before)


if __name__ == "__main__":
    unittest.main()
