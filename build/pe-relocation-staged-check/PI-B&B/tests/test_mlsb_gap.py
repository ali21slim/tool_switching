"""Tiny fixtures and pure runner checks only. No selected benchmark executions."""
from contextlib import redirect_stdout, redirect_stderr
import copy
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import run_mlsb_gap_scoring_v1 as gap


class GapTests(unittest.TestCase):
    def test_safe_dispatch(self):
        # No default action and no 'all'. Safe commands cannot reach either
        # campaign execution or report generation, even indirectly.
        with patch.object(gap, "run_campaign") as campaign, patch.object(gap, "report_campaign") as report:
            with redirect_stdout(io.StringIO()):
                self.assertEqual(gap.main([]), 0)
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                gap.main(["all"])
            self.assertEqual(error.exception.code, 2)
            for cmd, function in (("prepare", "prepare"), ("preflight", "preflight"), ("test", "run_tests"), ("status", "status_command")):
                with patch.object(gap, function) as safe:
                    self.assertEqual(gap.main([cmd]), 0)
                    safe.assert_called_once_with()
            campaign.assert_not_called()
            report.assert_not_called()

    def test_safe_call_graph(self):
        # Inspect the actual implementations, not just the dispatcher mocks.
        import ast
        tree = ast.parse(Path(gap.__file__).read_text(encoding="utf-8"))
        functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
        def calls(name, seen=None):
            seen = set() if seen is None else seen
            if name in seen or name not in functions:
                return seen
            seen.add(name)
            for node in ast.walk(functions[name]):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    calls(node.func.id, seen)
            return seen
        for name in ("prepare", "preflight", "run_tests", "status_command", "report_campaign"):
            self.assertNotIn("launch_slot", calls(name))
            self.assertNotIn("run_campaign", calls(name))
        for name in calls("report_campaign"):
            for node in ast.walk(functions[name]):
                self.assertFalse(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                                 and isinstance(node.func.value, ast.Name) and node.func.value.id == "subprocess")
        self.assertNotIn("report_campaign", calls("run_campaign"))

    def test_t4_cli_and_verifier(self):
        solver = gap.executable("ssp_solver")
        fixture = ROOT / "tests/fixtures/repeated_tools.ssp"
        help_output = subprocess.run([str(solver), "--help"], capture_output=True, text=True, check=True).stdout
        for policy in ("baseline", "tsb", "mlsb", *gap.POLICIES):
            self.assertIn(policy, help_output)
        n = int(fixture.read_text().splitlines()[1].split()[0])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "tiny_order.txt"
            path.write_text(" ".join(map(str, range(n))) + "\n", encoding="ascii")
            base = [str(solver), "--instance", str(fixture), "--time-limit-s", "0", "--node-limit", "0"]
            default = subprocess.run(base, capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(default.stdout)["policy"], "baseline")
            self.assertNotIn("initial_order_loaded", json.loads(default.stdout))
            for policy in ("baseline", "tsb", "mlsb", *gap.POLICIES):
                p = subprocess.run(base + ["--policy", policy, "--initial-order-file", str(path)], capture_output=True, text=True, check=True)
                o = json.loads(p.stdout)
                self.assertTrue(o["initial_order_loaded"])
                self.assertEqual(o["policy"], policy)
                self.assertEqual(o["status"], "OPTIMAL")
                for key in gap.COUNTERS:
                    self.assertGreaterEqual(o[key], 0)
            verified = subprocess.run([str(gap.executable("ssp_gap_verify")), str(fixture), str(path)], capture_output=True, text=True, check=True)
            self.assertEqual(json.loads(verified.stdout)["permutation"], list(range(n)))
            invalid = [list(range(n - 1)), [0] * n, list(range(n - 1)) + [n]]
            for order in invalid:
                path.write_text(" ".join(map(str, order)) + "\n", encoding="ascii")
                p = subprocess.run(base + ["--initial-order-file", str(path)], capture_output=True, text=True)
                self.assertEqual(p.returncode, 4)
                self.assertEqual(json.loads(p.stdout)["status"], "INVALID_INPUT")

    def test_pair_math_corner_cases(self):
        self.assertEqual(gap.pair_metrics("OPTIMAL", "OPTIMAL", 0, 0), dict(both_optimal=True, node_comparison="tie", node_reduction_pct=None))
        self.assertEqual(gap.pair_metrics("OPTIMAL", "OPTIMAL", 1, 0)["node_comparison"], "loss")
        self.assertEqual(gap.pair_metrics("OPTIMAL", "OPTIMAL", 0, 10)["node_reduction_pct"], 100)
        self.assertEqual(gap.pair_metrics("OPTIMAL", "OPTIMAL", 20, 10)["node_reduction_pct"], -100)
        for a, b in (("TIME_LIMIT", "OPTIMAL"), ("OPTIMAL", "TIME_LIMIT"), ("TIME_LIMIT", "TIME_LIMIT"), ("NOT_RUN", "OPTIMAL")):
            self.assertEqual(gap.pair_metrics(a, b, 1, 1000000), dict(both_optimal=False, node_comparison="NOT_COMPARABLE", node_reduction_pct=None))
        self.assertIsNone(gap.aggregate_pairs([])["node_weighted_reduction_pct"])
        def p(ident, a, b):
            return dict(instance_id=ident, new_status="OPTIMAL", reference_status="OPTIMAL", new_nodes=a, reference_nodes=b, **gap.pair_metrics("OPTIMAL", "OPTIMAL", a, b))
        pairs = [p("a", 0, 0), p("b", 50, 100), p("c", 15, 10)]
        a = gap.aggregate_pairs(pairs)
        self.assertEqual((a["win"], a["tie"], a["loss"]), (1, 1, 1))
        self.assertEqual(a["median_reduction_pct"], 0)
        self.assertEqual(a["median_count"], 2)
        self.assertEqual(a["reference_root_proofs"], 1)
        self.assertAlmostEqual(a["node_weighted_reduction_pct"], 100 * (1 - 65 / 110))

    def test_atomic_immutable_and_checksum(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "lock.json"
            gap.immutable(path, {"a": 1})
            gap.immutable(path, {"a": 1})
            with self.assertRaises(ValueError):
                gap.immutable(path, {"a": 2})
            self.assertEqual(gap.read(path), {"a": 1})
            self.assertEqual(list(Path(directory).glob("*.tmp")), [])
            value = gap.seal_wrapper(dict(status="RUN_ERROR", executed=True))
            checksum = value.pop("payload_sha256")
            self.assertEqual(checksum, gap.digest(value))
            value["executed"] = False
            self.assertNotEqual(checksum, gap.digest(value))

    def test_validation_rejects_corruption(self):
        i = dict(n_jobs="3", normalized_path="tiny_fixture.ssp", initial_objective=3)
        o = dict(instance=i["normalized_path"], policy=gap.POLICIES[0], initial_objective=3, initial_order_loaded=True,
                 status="OPTIMAL", objective=2, permutation=[0, 1, 2], elapsed_ms=0, **dict.fromkeys(gap.COUNTERS, 0))
        initial = dict(objective=3, root_lower_bound=1, permutation=[0, 1, 2])
        final = dict(objective=2, root_lower_bound=1, permutation=[0, 1, 2])
        def validate(result, code=0, optimum=2):
            gap.validate_output(result, code, i, gap.POLICIES[0], optimum, initial, final)
        validate(o)
        for key, value in (("status", "NODE_LIMIT"), ("initial_order_loaded", False), ("initial_objective", 4),
                           ("search_nodes", -1), ("expert_probe_nodes", True), ("permutation", [0, 0, 2]),
                           ("objective", 1), ("instance", "other"), ("elapsed_ms", float("nan"))):
            invalid = dict(o, **{key: value})
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(invalid)
        with self.assertRaises(ValueError):
            validate(o, optimum=1)

    def test_watchdog_and_interrupt_save_evidence(self):
        # Process is mocked: no actual solver or benchmark launch.
        manifest = dict(fingerprint="m", binaries={"ssp_solver": dict(path="fake", sha256="s")}, environment={}, reference_lock_sha256="r")
        i = dict(instance_id=gap.IDS[0], normalized_path="tiny_fixture.ssp", incumbent=dict(path="fake_order", sha256="i"), normalized_file=dict(sha256="d"))
        process = Mock(returncode=-9)
        process.communicate.side_effect = [subprocess.TimeoutExpired("mock", 90), (b"partial", b"watchdog")]
        with patch.object(gap.subprocess, "Popen", return_value=process) as launch:
            w = gap.launch_slot(manifest, {}, i, gap.POLICIES[0])
        self.assertEqual(w["run_status"], "WATCHDOG_TIMEOUT")
        self.assertTrue(w["executed"])
        self.assertIsNone(w["output"])
        self.assertEqual(w["stdout"], "partial")
        self.assertGreaterEqual(w["external_wall_ms"], 0)
        self.assertIsNotNone(w["ended_utc"])
        process.kill.assert_called_once()
        self.assertEqual(launch.call_count, 1)

    def test_unlimited_node_cap_anomaly(self):
        manifest = dict(fingerprint="m", binaries={"ssp_solver": dict(path="fake", sha256="s")}, environment={}, reference_lock_sha256="r")
        instance = dict(instance_id=gap.IDS[0], normalized_path="tiny_fixture.ssp", incumbent=dict(path="fake_order", sha256="i"), normalized_file=dict(sha256="d"))
        process = Mock(returncode=3)
        process.communicate.return_value = (b'{"status":"NODE_LIMIT"}', b"")
        with patch.object(gap.subprocess, "Popen", return_value=process):
            result = gap.launch_slot(manifest, {}, instance, gap.POLICIES[0])
        self.assertEqual(result["run_status"], "CORRECTNESS_ERROR")
        self.assertTrue(result["executed"])
        self.assertEqual(result["output"]["status"], "NODE_LIMIT")

    def test_resume_never_retries_saved_slots(self):
        instance = dict(instance_id=gap.IDS[0])
        wrappers = {(gap.IDS[0], p): dict(run_status=status) for p, status in
                    zip(gap.POLICIES, ("VALID", "RUN_ERROR", "WATCHDOG_TIMEOUT"))}
        with patch.object(gap, "verify_prepared", return_value=({}, dict(instances=[instance]))), \
             patch.object(gap, "saved_slots", return_value=([], wrappers)), \
             patch.object(gap, "update_progress", return_value=dict(attempted=63)), \
             patch.object(gap, "launch_slot") as launch, redirect_stdout(io.StringIO()):
            gap.run_campaign()
            launch.assert_not_called()
        with patch.object(gap, "verify_prepared", return_value=({}, {})), \
             patch.object(gap, "saved_slots", side_effect=ValueError("Corrupt/stale wrapper")), \
             patch.object(gap, "launch_slot") as launch, self.assertRaises(ValueError):
            gap.run_campaign()
        launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
