"""Frozen E11 and native student contract checks."""
import csv
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import run_pi_depth1_students_v1 as students


class InputTests(unittest.TestCase):
    def test_rejects_original_instance_leakage(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "split.csv"
            path.write_text("state_id,original_instance_id,split\na,same,train\nb,same,test\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "cross-split"):
                students.assignment_index(path)

    def test_committed_rows_ignore_uncommitted_tail(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            payload = b'{"status":"COMPLETE"}\n'
            (root / "completed_labels.jsonl").write_bytes(payload + b'{"status":"CENSORED"}\n')
            (root / "label_commit.json").write_text(
                json.dumps({"completed_labels.jsonl": len(payload)}), encoding="utf-8")
            self.assertEqual(list(students.archive_rows(root)), [{"status": "COMPLETE"}])
            (root / "label_commit.json").write_text(
                json.dumps({"completed_labels.jsonl": len(payload) - 1}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "boundary"):
                list(students.archive_rows(root))

    def test_ordered_archive_parts_preserve_frozen_hash_and_commit_boundary(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "completed_labels.jsonl"
            first, second = b'{"row":1}\n', b'{"row":2}\n'
            tail = b'{"row":3}\n'
            (root / "completed_labels.part-0001.jsonl").write_bytes(first)
            (root / "completed_labels.part-0002.jsonl").write_bytes(second + tail)
            ledger = root / "label_commit.json"
            ledger.write_text(json.dumps({path.name: len(first + second)}), encoding="utf-8")
            self.assertEqual(list(students.archive_rows(root)), [{"row": 1}, {"row": 2}])
            self.assertEqual(students.archive_sha(path), hashlib.sha256(first + second + tail).hexdigest())
            ledger.write_text(json.dumps({path.name: len(first + second) - 1}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "boundary"):
                list(students.archive_rows(root))

    def test_loader_rejects_censored_record_in_complete_file(self):
        state = dict(status="CENSORED", remaining_n=2, remaining=[0, 1], original_n=2)
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            path = Path(directory)
            (path / "split_assignments.csv").write_text("state_id,original_instance_id,split\n", encoding="utf-8")
            (path / "completed_labels.jsonl").write_text(json.dumps(state) + "\n", encoding="utf-8")
            with patch.object(students, "E11", path), patch.object(students, "ARCHIVES", (path,)):
                with self.assertRaisesRegex(ValueError, "invalid provenance"):
                    students.load_data()

    def test_exact_score_ties_prefer_pi_then_original_id(self):
        self.assertEqual(students.pick([9, 4, 1], 4, [3., 3., 1.]), 4)
        self.assertEqual(students.pick([9, 4, 1], 1, [3., 3., 1.]), 4)
        self.assertEqual(students.pick([9, 4, 1], 4, [0., 0., 1.], False), 4)
        self.assertEqual(students.pick([9, 4, 1], 1, [0., 0., 1.], False), 4)
        self.assertEqual(students.pick([9, 4], 9, [1., np.nextafter(1., 2.)]), 4)

    def test_svm_pair_weights_and_threshold(self):
        rows = [
            students.State("a", "p", "f", "sha", [], [0, 1, 2], 0, np.array([10, 11, 12]),
                           np.array([[0.], [2.], [5.]])),
            students.State("b", "q", "f", "sha", [], [0, 1], 0, np.array([10, 12]), np.array([[0.], [4.]])),
            students.State("c", "r", "f", "sha", [], [0, 1], 0, np.array([10, 11]), np.array([[0.], [4.]])),
        ]
        x, _ = students.flat(rows)
        pairs, y, weights, contributing = students.pairwise(rows, x)
        np.testing.assert_array_equal(pairs.ravel(), [-5., -3., -4., 5., 3., 4.])
        np.testing.assert_array_equal(y, [1, 1, 1, -1, -1, -1])
        self.assertEqual(contributing, 2)
        self.assertEqual(weights[[0, 1, 3, 4]].sum(), 1)
        self.assertEqual(weights[[2, 5]].sum(), 1)


class FrozenArtifactTests(unittest.TestCase):
    def test_exact_original_split(self):
        for archive in students.ARCHIVES:
            if not (archive / "completed_labels.jsonl").is_file():
                self.skipTest("E11 archives unavailable")
        rows, manifest = students.load_data()
        for split, (n, parents) in students.SPLITS.items():
            self.assertEqual(len(rows[split]), n)
            self.assertEqual(len({s.instance for s in rows[split]}), parents)
            self.assertEqual(manifest["split_counts"][split], {"states": n, "instances": parents})

    def test_native_parity_and_small_objectives(self):
        paths = [students.OUT / name for name in ("native_parity.json", "small_solver_checks.json")]
        if not all(p.is_file() for p in paths):
            self.skipTest("Run the native benchmark phase to produce the verification evidence")
        parity, small = (json.loads(path.read_text(encoding="utf-8")) for path in paths)
        self.assertEqual(set(parity["methods"]), {"pi", *students.METHODS})
        self.assertEqual(set(map(int, parity["remaining_counts"])), set(range(2, 14)))
        for method, result in parity["methods"].items():
            self.assertGreaterEqual(result["states"], 100)
            self.assertLessEqual(result["max_feature_error"], 1e-6)
            self.assertEqual(result["synthetic_tie_checks"], 5)
            if method != "pi":
                self.assertGreater(result["exact_best_score_tie_states"], 0)
        self.assertEqual(len(small), 10)
        self.assertTrue(all(row["proven_optimal"] for row in small))
        students.check_objectives([
            dict(row, original_instance_id=row["instance"]) for row in small
        ])

    def test_benchmark_objective_equality_and_complete_cohort(self):
        path = students.OUT / "solver_results.csv"
        if not path.is_file():
            self.skipTest("Solver benchmark unavailable")
        with path.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        _, split = students.assignment_index(students.E11 / "split_assignments.csv")
        held_out = {key for key, partition in split.items() if partition == "test"}
        pairs = {(instance, method) for instance in held_out for method in ("pi", *students.METHODS)}
        for round_id in {r["round"] for r in rows}:
            found = [(r["original_instance_id"], r["method"]) for r in rows if r["round"] == round_id]
            self.assertEqual(len(found), len(pairs))
            self.assertEqual(set(found), pairs)
        students.check_objectives(rows)
        for row in rows:
            if row["method"] == "pi" and row["feature_seconds"] != "":
                self.assertEqual(float(row["feature_seconds"]), 0.)
                self.assertEqual(float(row["inference_seconds"]), 0.)
            self.assertGreater(float(row["wall_seconds"]), 0.)


if __name__ == "__main__":
    unittest.main()
