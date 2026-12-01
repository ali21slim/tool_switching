"""Cohort, frozen artifacts and watchdog checks without a production solve."""
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import run_pi_depth1_cross_size_2h_v1 as cross


class CrossSizeTests(unittest.TestCase):
    def test_catalog_uses_ids_hash_aliases_sizes_and_family_cycle(self):
        table = {}
        for key, family, size, sha in [
            ("a", "A", 30, "a"), ("b", "A", 30, "b"), ("c", "B", 30, "c"),
            ("historical", "A", 30, "old"), ("renamed", "A", 30, "same"),
            ("original", "B", 30, "identical"), ("wrong_size", "B", 15, "other"),
        ]:
            table[key] = dict(instance_id=key, normalized_path=sha, canonical_sha256=sha,
                              family=family, n_jobs=str(size), n_tools="2", capacity="2")
        with patch.object(cross.a1, "sha", side_effect=lambda path: path.name), patch.object(
            cross.a1, "requirements", side_effect=lambda path: (30, 2, 2, path.name)
        ):
            known = cross.a1.digest(dict(n=30, m=2, c=2, requirements="identical"))
            pool, excluded = cross.cohort_pool(table, {"historical": {"E11"}}, {"same": {"prior"}, known: {"alias"}})
            self.assertEqual((len(pool[20]), len(pool[25]), len(pool[30])), (0, 0, 3))
            self.assertEqual([row["family"] for row in pool[30]], ["A", "B", "A"])
            self.assertEqual({row["instance_id"] for row in excluded}, {"historical", "renamed", "original"})

    def test_real_frozen_models_and_common_request(self):
        if not (cross.STUDENTS / "solver_benchmark_manifest.json").is_file():
            self.skipTest("Frozen model metadata unavailable")
        models, previous = cross.model_paths()
        one = {"normalized_path": "same.ssp"}
        for policy in cross.POLICIES:
            self.assertEqual(models.get(policy, {}).get("sha256"), previous["model_sha256"].get(policy))
            args = cross.request_for(one, policy, models, 180)
            self.assertEqual(args["memo_limit"], 5_000_000)
            self.assertEqual(args["seconds"], 179.75)
            self.assertEqual(args["mode"], "paper_pi")
            self.assertEqual("model_path" in args, policy != "pi")
        with patch.object(cross.a1, "sha", return_value="wrong"), self.assertRaisesRegex(ValueError, "mismatch"):
            cross.model_paths()

    def test_joint_proof_distinct_from_timeout_and_critical_objective(self):
        def make(policy, status, elapsed, obj):
            return dict(instance_id="one", policy=policy, status=status, elapsed_seconds=elapsed,
                        external_limit_seconds=180, objective=obj, initial_objective=12, nodes=30)
        rows = [make("pi", "TIME_LIMIT", 179.8, 10), make("xgboost", "PROVEN", 12, 9),
                make("mlp", "PROVEN", 25, 9)]
        groups, errors = cross.group_runs(rows)
        self.assertFalse(errors)
        stats = cross.stats(groups.values())
        self.assertEqual(stats["pi"]["charged_seconds"], 180)
        self.assertEqual(stats["mlp"]["proof_wins"], 1)
        self.assertIsNone(stats["mlp"]["geomean_speedup"])
        self.assertIsNone(stats["mlp"]["median_node_ratio"])
        rows[0].update(status="PROVEN", objective=9, elapsed_seconds=48)
        groups, errors = cross.group_runs(rows)
        self.assertFalse(errors)
        self.assertAlmostEqual(cross.stats(groups.values())["xgboost"]["geomean_speedup"], 4)
        rows[1]["objective"] = 8
        self.assertTrue(cross.group_runs(rows)[1])

    def test_fit_must_include_whole_triplet_and_reserve(self):
        now = [0.]
        budget = cross.Budget(0, lambda: now[0])
        now[0] = cross.LIMIT - cross.REPORT_RESERVE - (3 * 600 + cross.TRIPLET_OVERHEAD)
        self.assertTrue(budget.can_fit(600))
        now[0] += .01
        self.assertFalse(budget.can_fit(600))
        self.assertTrue(budget.can_fit(300))

    def test_external_timeout_cleans_child_and_descendant(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            marker = path / "descendant-ran"
            grandchild = f"import time;from pathlib import Path;time.sleep(1.5);Path({str(marker)!r}).touch()"
            code = ("import subprocess,sys,time; "
                    f"subprocess.Popen([sys.executable, '-c', {grandchild!r}]); "
                    "print('started', flush=True); time.sleep(30)")
            result = cross.launch([sys.executable, "-c", code], path, None, .65,
                                  cross.Budget(time.monotonic()), monitor=False)
            self.assertEqual(result["reason"], "TIME_LIMIT", result)
            self.assertIn("started", result["stdout"].read_text())
            time.sleep(1.7)
            self.assertFalse(marker.exists(), "descendant escaped timeout cleanup")

    def test_native_request_is_one_complete_json_line(self):
        with tempfile.TemporaryDirectory() as directory:
            code = "import json,sys;print(json.loads(sys.stdin.readline())['mode'])"
            result = cross.launch([sys.executable, "-c", code], Path(directory), {"mode": "paper_pi"}, 3,
                                  cross.Budget(time.monotonic()), monitor=False)
            self.assertEqual(result["code"], 0, result)
            self.assertEqual(result["stdout"].read_text().strip(), "paper_pi")


if __name__ == "__main__":
    unittest.main()
