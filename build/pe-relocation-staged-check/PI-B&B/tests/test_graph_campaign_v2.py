"""Fast temporary mocks; never write mock attempts to the actual campaign."""
from contextlib import redirect_stdout, redirect_stderr
import csv
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import run_graph_campaign_v2 as graph


class GraphMathTests(unittest.TestCase):
    def test_graph_definitions(self):
        # Three jobs form a path, not a triangle. Pair unions have sizes 2,3,3.
        f = graph.graph_features((3, 3, 2, [[1, 0, 0], [1, 1, 0], [0, 1, 1]]))
        self.assertAlmostEqual(f["bip_density"], 5 / 9)
        self.assertEqual(f["job_overlap_clustering"], 0)
        self.assertAlmostEqual(f["mean_jaccard"], (1 / 2 + 0 + 1 / 3) / 3)
        self.assertAlmostEqual(f["pair_cofit_fraction"], 1 / 3)
        self.assertAlmostEqual(f["mean_forced_pair_inserts"], 2 / 3)
        self.assertEqual(f["mst_switch_per_edge"], .5)
        empty = graph.graph_features((3, 2, 1, [[0, 0], [0, 0], [0, 0]]))
        self.assertEqual(empty["mean_jaccard"], 1)
        self.assertEqual(empty["job_degree_cv"], 0)
        self.assertEqual(empty["tool_degree_cv"], 0)
        clique = graph.graph_features((3, 2, 1, [[1, 0], [1, 0], [1, 0]]))
        self.assertEqual(clique["job_overlap_clustering"], 1)

    def test_average_rank_spearman(self):
        self.assertEqual(graph.average_ranks([3, 1, 1, 4]), [3, 1.5, 1.5, 4])
        self.assertAlmostEqual(graph.spearman([1, 1, 2, 3, 4], [4, 4, 3, 2, 1]), -1)
        self.assertIsNone(graph.spearman([1] * 5, list(range(5))))
        self.assertIsNone(graph.spearman([1, 2, 3], [3, 2, 1]))


class RunnerTests(unittest.TestCase):
    def setUp(self):
        (ROOT / "build").mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix="graph_mock_", dir=ROOT / "build")
        self.folder = Path(self.temp.name)
        self.assertTrue(self.folder.resolve().is_relative_to((ROOT / "build").resolve()))
        self.patch = patch.object(graph, "OUT", self.folder)
        self.patch.start()
        self.content, self.rows = graph.fixed_selection()
        self.row = self.rows[0]
        self.fingerprint = "test-only-fingerprint"

    def tearDown(self):
        self.patch.stop()
        self.temp.cleanup()

    def mock_attempt(self, row=None, policy="baseline", status="OPTIMAL", nodes=100, objective=10):
        row = row or self.row
        result = dict(instance=row["normalized_path"], policy=policy, status=status, objective=objective,
                      permutation=list(range(int(row["n_jobs"]))), search_nodes=nodes, search_leaves=0,
                      bound_prunes=max(0, nodes - 1), branch_decisions=1 if nodes else 0,
                      expert_probe_nodes=0 if policy == "baseline" else nodes * 5, elapsed_ms=2.0)
        process = subprocess.CompletedProcess([], {"OPTIMAL": 0, "TIME_LIMIT": 2, "NODE_LIMIT": 3}[status], json.dumps(result), "")
        with patch.object(graph.subprocess, "run", return_value=process):
            return graph.attempt(Path("mock-executable"), row, policy, self.fingerprint)

    def test_cli(self):
        for name in ("prepare", "status", "report", "run"):
            self.assertEqual(graph.parser().parse_args([name]).command, name)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            graph.parser().parse_args(["prepare", "--time-limit", "1"])
        with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as error:
            graph.parser().parse_args(["--help"])
        self.assertEqual(error.exception.code, 0)

    def test_prepare_idempotence_zero_status_and_hash_guard(self):
        with patch("audit_benchmarks.audit"), patch.object(graph, "environment", return_value={"mock": True}), redirect_stdout(io.StringIO()):
            graph.prepare()
            snapshot = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.folder.iterdir() if p.is_file()}
            graph.prepare()
            self.assertEqual(snapshot, {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.folder.iterdir() if p.is_file()})
            self.assertEqual(graph.status(), 0)
            self.assertFalse((self.folder / "REPORT.md").exists())
            with self.assertRaisesRegex(ValueError, "360 remain"):
                graph.report()
            (self.folder / "graph_features.csv").write_text("corrupt\n")
            with self.assertRaisesRegex(ValueError, "mismatch"):
                graph.load_prepared()

    def test_timeout_bad_json_and_invalid_permutation(self):
        with patch.object(graph.subprocess, "run", side_effect=subprocess.TimeoutExpired("mock", 240, output=b"partial", stderr=b"diagnostic")):
            killed = graph.attempt(Path("mock"), self.row, "mlsb", self.fingerprint)
        self.assertEqual(killed["run_status"], "WATCHDOG_KILLED")
        self.assertIsNone(killed["solver_result"])
        self.assertEqual(killed["stdout"], "partial")
        for output in ("{corrupt", "{}"):
            with patch.object(graph.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, output, "bad output")):
                bad = graph.attempt(Path("mock"), self.row, "tsb", self.fingerprint)
            self.assertEqual(bad["run_status"], "RUN_ERROR")
            self.assertEqual(bad["stdout"], output)
        valid = self.mock_attempt(status="TIME_LIMIT")
        self.assertEqual(valid["run_status"], "TIME_LIMIT")
        valid["solver_result"]["permutation"] = [0] * int(self.row["n_jobs"])
        with self.assertRaises(ValueError):
            graph.validate_wrapper(valid, self.row, "baseline", self.fingerprint)

    def test_resume_skip_corrupt_and_settings(self):
        initial = self.mock_attempt(status="TIME_LIMIT")
        graph.save_json(graph.record_path(self.row, "baseline"), initial)
        invoke = Mock(side_effect=lambda executable, row, policy, fingerprint: self.mock_attempt(row, policy))
        manifest = dict(identity_sha256=self.fingerprint, identity=dict(executable_path="mock"))
        with redirect_stdout(io.StringIO()):
            graph.execute_pending([self.row], manifest, invoke=invoke)
            self.assertEqual(invoke.call_count, 2)
            graph.execute_pending([self.row], manifest, invoke=invoke)
        self.assertEqual(invoke.call_count, 2)
        self.assertEqual(graph.decode_json(graph.record_path(self.row, "baseline").read_text()), initial)
        with self.assertRaisesRegex(ValueError, "identity mismatch"):
            graph.collect([self.row], "wrong identity")
        graph.record_path(self.row, "tsb").write_text("{broken")
        with self.assertRaisesRegex(ValueError, "corrupt"):
            graph.collect([self.row], self.fingerprint)

    def test_full_mock_report_deterministic_and_critical_checks(self):
        instances = graph.validate_inputs(self.rows)
        features = {ident: graph.graph_features(data) for ident, data in instances.items()}
        records = []
        for i, row in enumerate(self.rows):
            for policy in graph.POLICIES:
                status = "TIME_LIMIT" if i > 110 else "OPTIMAL"
                count = 0 if i < 5 else 100 if policy == "baseline" else 50 if i % 2 else 200
                records.append(self.mock_attempt(row, policy, status, count))
        (self.folder / "RUN_ME.md").write_text("```powershell\npython scripts/run_graph_campaign_v2.py status\n```\n")
        manifest = dict(identity_sha256=self.fingerprint, identity=dict(source_commit=graph.UPSTREAM_COMMIT,
                        executable_path="mock", hashes={"mock": "test-only"}, v1_selection_available=True,
                        environment=dict(platform="mock", python="mock", compiler="mock", cpu="unknown")))
        graph.generate_report(self.rows, features, manifest, records)
        first = (self.folder / "REPORT.md").read_bytes()
        graph.generate_report(self.rows, features, manifest, records)
        self.assertEqual(first, (self.folder / "REPORT.md").read_bytes())
        report = first.decode()
        self.assertIn("Spearman", report)
        self.assertIn("inconclusive", report)
        self.assertIn("regression", report)
        with (self.folder / "analysis_joined.csv").open(newline="") as stream:
            joined = list(csv.DictReader(stream))
        self.assertEqual(len(joined), 120)
        self.assertEqual(joined[0]["mlsb_node_ratio"], "")
        self.assertEqual(joined[-1]["mlsb_central_reduction_pct"], "")
        records[1]["solver_result"]["objective"] = 11
        self.assertTrue(graph.correctness(self.rows, records))
        graph.generate_report(self.rows, features, manifest, records)
        self.assertIn("CRITICAL CORRECTNESS FAILURE", (self.folder / "REPORT.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
