"""Run the public certificate and input contracts against a fresh native build."""
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import unittest

from test_paper_ssp import dp, write_instance

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from verify_pi_checkpoint import journal_rows, verify


class CheckpointTests(unittest.TestCase):
    def test_offsets_hashes_and_interrupted_tail(self):
        from hashlib import sha256
        data = b'{"x":1}\n'
        digest = sha256(data).hexdigest()
        self.assertEqual(journal_rows(data + b'{"x"', len(data), digest), [{"x": 1}])
        for raw, offset, expected in ((data, -1, None), (data, 1, None),
                                      (data, len(data), "bad"), (b"{}\r\n", 4, None)):
            with self.subTest(raw=raw, offset=offset, expected=expected):
                with self.assertRaises(ValueError):
                    journal_rows(raw, offset, expected)

    def test_recovery_requires_attested_bytes_and_does_not_modify_original(self):
        from hashlib import sha256
        row = dict(state_sha256="test", original_n=2, m=2, c=1, requirements=[[1, 0], [0, 1]],
                   prefix=[0], remaining=[1], remaining_n=1, incumbent_solution=[0, 1], U=1,
                   status="COMPLETE", fallback=False, Q1=[dict(job=1, Q1=1)], Q1_min=1,
                   minimizing_jobs=[1], tie_count=1, selected_job=1, features=[[0] * 31])
        lf = (json.dumps(row) + "\n").encode()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            completed = root / "completed_labels.jsonl"
            original = lf.replace(b"\n", b"\r\n")
            completed.write_bytes(original)
            ledger = root / "label_commit.json"
            ledger.write_text(json.dumps({"config": {}, completed.name: len(lf), "attempts.jsonl": 5}))
            report, copy = verify(root, sha256(lf).hexdigest())
            self.assertFalse(report["journal_validation_passed"])
            self.assertIn("attempts.jsonl: missing journal", report["errors"])
            self.assertEqual(report["completed_rows"], 1)
            self.assertEqual(copy, lf)
            self.assertEqual(completed.read_bytes(), original)
            with self.assertRaisesRegex(ValueError, "trusted bytes"):
                verify(root, "0" * 64)
            completed.write_bytes(lf + lf)
            ledger.write_text(json.dumps({"config": {}, completed.name: len(lf) * 2}))
            report, _ = verify(root)
            self.assertTrue(any("duplicate" in error for error in report["errors"]))


@unittest.skipUnless(os.environ.get("SSP_REMEDIATION_PAPER"), "set SSP_REMEDIATION_PAPER to a fresh native executable")
class PaperContractTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "tiny.ssp"
        self.jobs = [{0}, {1}, {0}]
        write_instance(self.path, self.jobs, 2, 1)

    def invoke(self, mode="paper_pi", **fields):
        request = dict(instance=str(self.path), mode=mode, **fields)
        process = subprocess.run([os.environ["SSP_REMEDIATION_PAPER"]], input=json.dumps(request),
                                 text=True, capture_output=True, timeout=15)
        return process.returncode, json.loads(process.stdout)

    def test_verified_global_incumbents_and_cutoffs(self):
        for mode in ("paper_pi", "paper_pe", "paper_cbb"):
            for fields in (dict(U=0), dict(U=-1), dict(order=[0, 1, 2], U=1),
                           dict(order=[0, 0, 1]), dict(order=[0, 1]), dict(order=[0, 1, 3])):
                with self.subTest(mode=mode, fields=fields):
                    code, result = self.invoke(mode, **fields)
                    self.assertNotEqual(code, 0)
                    self.assertEqual(result["status"], "INVALID")
            code, result = self.invoke(mode, order=[0, 1, 2], U=2, prefix=[])
            self.assertEqual(code, 0)
            self.assertTrue(result["global_optimality_proven"])
            self.assertEqual(result["objective"], 1)
            self.assertEqual(dp(self.jobs, 2, 1, result["optimal_order"]), result["objective"])
        _, result = self.invoke(cutoff=0)
        self.assertEqual(result["objective"], 2)
        self.assertTrue(result["cutoff_certified"])
        self.assertFalse(result["proven_optimal"])
        _, probe = self.invoke("frozen_dfs", U=1)
        self.assertEqual(probe["search_scope"], "fixed_bound_probe")
        self.assertEqual(probe["cutoff"], 1)
        self.assertFalse(probe["proven_optimal"])

    def test_residual_witness_scope(self):
        for mode in ("paper_pi", "paper_pe"):
            _, result = self.invoke(mode, prefix=[0, 1, 2])
            self.assertTrue(result["subtree_optimality_proven"])
            self.assertFalse(result["proven_optimal"])
            self.assertEqual(result["objective"], 2)
            _, result = self.invoke(mode, prefix=[0, 1, 2], order=[0, 2, 1], U=1)
            self.assertTrue(result["subtree_search_complete"])
            self.assertTrue(result["no_improvement_proven"])
            self.assertFalse(result["subtree_optimality_proven"])
        _, improved = self.invoke(prefix=[0, 1], order=[0, 1, 2], U=2)
        self.assertTrue(improved["subtree_optimality_proven"])
        self.assertEqual(improved["objective"], 1)

    def test_malformed_state_and_limits(self):
        for prefix in ([-1], [99], [0, 0], [0, 1, 2, 3], [1.5], ["1"], [2**80]):
            for mode in ("paper_pi", "paper_pe", "bounds"):
                with self.subTest(mode=mode, prefix=prefix):
                    code, result = self.invoke(mode, prefix=prefix)
                    self.assertNotEqual(code, 0)
                    self.assertEqual(result["status"], "INVALID")
        for fields in (dict(remaining=[2, 2]), dict(remaining=[1, 2]),
                       dict(remaining=[]), dict(remaining_n=2), dict(magazine=[-1])):
            code, _ = self.invoke(prefix=[0, 1], **fields)
            self.assertNotEqual(code, 0)
        code, bounds = self.invoke("bounds", prefix=[0], remaining=[2, 1], remaining_n=2)
        self.assertEqual(code, 0)
        self.assertEqual(bounds["remaining_n"], 2)
        for seconds in (-1, "1", "inf", float("nan"), float("inf"), -float("inf"), True, None):
            code, result = self.invoke(seconds=seconds)
            self.assertNotEqual(code, 0)
            self.assertEqual(result["status"], "INVALID")
        for prefix in ([], [0, 1, 2]):
            for fields, status in ((dict(seconds=0), "TIME_LIMIT"), (dict(memo_limit=0), "MEMORY_LIMIT")):
                code, result = self.invoke(prefix=prefix, **fields)
                self.assertEqual(code, 2)
                self.assertEqual(result["status"], status)
                self.assertFalse(result["search_complete"])
                self.assertFalse(result["proven_optimal"])
                self.assertEqual(dp(self.jobs, 2, 1, result["optimal_order"]), result["objective"])

    def test_missing_model_strict_vs_explicit_fallback(self):
        fields = dict(branching_policy="svmrank", model_path=str(self.path.with_suffix(".none")))
        self.assertNotEqual(self.invoke(**fields)[0], 0)
        code, learned = self.invoke(strict_learned=False, **fields)
        self.assertEqual(code, 0)
        self.assertTrue(learned["learned_policy_degraded"])
        self.assertEqual(learned["learned_fallback_count"], 1)
        self.assertEqual(learned["scored_decisions"], 0)
        self.assertTrue(learned["proven_optimal"])
        self.assertEqual(learned["objective"], 1)

    def test_rejects_overflow_and_extra_instance_fields(self):
        for content in (
                "SSP1\n1 1 1 9999999999999999999999999\n1\n",
                "SSP1\n1 1 1\n1 9999999999999999999999999\n",
                "SSP1\n1 1 0\n1\n",
                "SSP1\n1 1 1\n1.0\n"):
            with self.subTest(content=content):
                self.path.write_text(content, encoding="ascii")
                code, result = self.invoke()
                self.assertEqual(code, 4)
                self.assertEqual(result["status"], "INVALID")
                self.assertFalse(result.get("global_optimality_proven", False))

    def test_search_timings_bound_inclusive_subphases(self):
        code, result = self.invoke()
        self.assertEqual(code, 0)
        self.assertGreater(result["total_wall_seconds"], 0.)
        measured = sum(result[field] for field in ("instance_loading_seconds",
                       "initialization_including_incumbent_seconds", "native_search_seconds",
                       "model_load_setup_seconds"))
        self.assertLessEqual(measured, result["total_wall_seconds"] + 1e-12)
        self.assertLessEqual(result["feature_seconds"] + result["inference_seconds"],
                             result["native_search_seconds"] + 1e-12)


@unittest.skipUnless(os.environ.get("SSP_REMEDIATION_ROUTER"), "set SSP_REMEDIATION_ROUTER to a fresh worker")
class RouterContractTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.tools = [{0}, {1}, {2}, {0}, {1}]
        instance = dict(n=5, m=3, c=1, requirements=[[int(t in job) for t in range(3)] for job in self.tools])
        self.request = dict(instance=instance, native_seconds=5, memory_bytes=512 * 1024**2,
                            memo_limit=10000, final_cap=3)
        self.snapshot = dict(status="ROUTE_ELIGIBLE", UB=4, LB=2, witness=list(range(5)), sha256="fixture")

    def invoke(self, mode="solve", **changes):
        request = dict(self.request, mode=mode)
        if mode == "solve":
            request.update(algorithm="PI", snapshot=self.snapshot)
        request.update(changes)
        process = subprocess.run([os.environ["SSP_REMEDIATION_ROUTER"]], input=json.dumps(request),
                                 text=True, capture_output=True, timeout=15)
        return process.returncode, json.loads(process.stdout.splitlines()[-1])

    def model(self, algorithm, finite=True):
        root = Path(__file__).resolve().parents[2]
        header = (root / ("PE-B&B/src/pe_students.hpp" if algorithm == "PE" else "PI-B&B/src/paper_ssp/mlp.hpp"))
        names = re.findall(r'"([^"]+)"', re.search(r"names\s*=\s*\{([^}]+)", header.read_text())[1])
        artifact = bytearray(struct.pack("<8sII", b"SSPSTU1\0", 1, len(names)))
        for name in names:
            value = name.encode("ascii")
            artifact.extend(struct.pack("<I", len(value)) + value)
        for values in ([0.] * len(names), [1.] * len(names), [1. if finite else 1e308] * len(names)):
            artifact.extend(struct.pack(f"<{len(values)}d", *values))
        path = self.path / f"{algorithm}-{finite}.native"
        path.write_bytes(artifact)
        return str(path)

    def test_published_learned_and_nonfinite_scores(self):
        for algorithm in ("PI", "PE"):
            published = self.invoke(algorithm=algorithm)[1]
            path = self.model(algorithm)
            learned = self.invoke(algorithm=algorithm, branching_policy="svmrank", model_path=path)[1]
            self.assertGreater(learned["scored_decisions"], 0)
            self.assertFalse(learned["learned_policy_degraded"])
            path = self.model(algorithm, finite=False)
            strict = self.invoke(algorithm=algorithm, branching_policy="svmrank", model_path=path)[1]
            self.assertEqual(strict["status"], "ERROR")
            fallback = self.invoke(algorithm=algorithm, branching_policy="svmrank",
                                   model_path=path, strict_learned=False)[1]
            self.assertGreater(fallback["learned_fallback_count"], 0)
            for row in (published, learned, fallback):
                self.assertTrue(row["global_optimality_proven"])
                self.assertEqual(row["optimal_objective"], 2)
                self.assertEqual(sorted(row["witness"]), list(range(5)))
                self.assertEqual(dp(self.tools, 3, 1, row["witness"]), 2)

    def test_forged_snapshot_and_resource_limits(self):
        for changes in (dict(UB=0), dict(UB=3), dict(witness=[0, 0, 1, 2, 3]), dict(LB=3)):
            _, row = self.invoke(snapshot=dict(self.snapshot, **changes))
            self.assertEqual(row["status"], "ERROR")
            self.assertFalse(row.get("global_optimality_proven", False))
        _, prep = self.invoke("preprocess_without_hgs", t_max=.5)
        self.assertEqual(prep["status"], "PREPROCESS_PROVEN")
        for algorithm in ("PI", "PE"):
            _, memory = self.invoke(memo_limit=0, algorithm=algorithm)
            self.assertEqual(memory["termination_reason"], "MEMORY_LIMIT")
            self.assertFalse(memory.get("global_optimality_proven", False))
        for limits in (dict(native_seconds=0), dict(memory_bytes=False), dict(memory_bytes=0)):
            _, invalid = self.invoke(**limits)
            self.assertEqual(invalid["status"], "ERROR")
