"""Independent oracle, registry and replay checks for the Router boundary."""
import copy
import itertools
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT.parent / "PI-B&B" / "tests")]
import run_cbb as router
from test_paper_ssp import independent_ktns, spanning_bound


def fixture(jobs, m, capacity):
    return router.identity(dict(parent_id="router_fixture", family="synthetic", n=len(jobs), m=m, c=capacity,
                                requirements=[[int(tool in job) for tool in range(m)] for job in jobs]))


def exhaustive_magazine_oracle(jobs, m, c):
    magazines = [set(selection) for selection in itertools.combinations(range(m), c)]

    def cost(order):
        possible = [(loaded, 0) for loaded in magazines]
        for job in order:
            possible = [(loaded, min(value + len(loaded - prior) for prior, value in possible))
                        for loaded in magazines if jobs[job] <= loaded]
        return min(value for _, value in possible)

    return min(cost(order) for order in itertools.permutations(range(len(jobs))))


def replay_fixture(jobs, m, c, config):
    instance = fixture(jobs, m, c)
    lower = spanning_bound(jobs, c, [])
    witness = list(range(len(jobs)))
    upper = independent_ktns(jobs, m, c, witness)
    assert lower < upper
    stage = dict(status="TIME_LIMIT", termination_reason="TIME_LIMIT", UB=upper, witness=witness,
                 nodes=5, nonexact_prunes=0, root_LB=lower, certified_LB=lower,
                 wall_seconds=config["t_max"], valid_LB_promoted=False, proves_optimality=False,
                 first_candidate=dict(policy="PE_INPUT_ORDER", UB=upper, wall_seconds=.0001), cpu_seconds=None)
    unsafe = dict(stage, status="TREE_COMPLETE", termination_reason="TREE_COMPLETE",
                  nonexact_prunes=1, certified_LB=None, first_candidate=None)
    state = dict(status="PREPROCESS_COMPLETE", root_L3_empty=lower, UB=upper, LB=lower,
                 witness=witness, proving_stage=None, PIH_TIMED_OUT=False, PIH_NONEXACT_RULE_USED=True,
                 stages=dict(PE_short=stage, PIH_short=unsafe,
                             HGS=dict(status="NOT_REQUIRED", wall_seconds=0.)))
    return instance, router.snapshot_from(instance, state, .01, config)


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.config = router.source_config(.001)
        self.jobs = [{0, 1}, {2, 3}, {0, 2}, {1, 3}, {0, 1}]
        self.instance, self.snapshot = replay_fixture(self.jobs, 4, 2, self.config)

    def test_canonical_replay_and_feature_boundary(self):
        encoded = json.dumps(dict(reversed(list(self.snapshot.items()))))
        restored = json.loads(encoded)
        self.assertEqual(restored["sha256"], self.snapshot["sha256"])
        self.assertEqual(restored, router.validate_snapshot(restored, self.instance, self.config))
        self.assertEqual(set(restored["features"]), set(router.ROUTER_FEATURES))
        modified = dict(restored, final_PI_nodes=100)
        modified.pop("sha256")
        modified["sha256"] = router.fingerprint(modified)
        with self.assertRaisesRegex(ValueError, "hash or schema"):
            router.validate_snapshot(modified, self.instance, self.config)

    def test_nonexact_pi_h_cannot_certify_bound(self):
        modified = copy.deepcopy(self.snapshot)
        modified["stages"]["PIH_short"]["certified_LB"] = modified["LB"]
        modified.pop("sha256")
        modified["sha256"] = router.fingerprint(modified)
        with self.assertRaisesRegex(ValueError, "non-exact"):
            router.validate_snapshot(modified, self.instance, self.config)

    def test_threshold_boundaries_and_same_gap(self):
        self.assertEqual([router.threshold(value, 8, 5) for value in (6, 7, 8)], ["PE", "PE", "PI"])
        self.assertEqual(router.threshold(5, 3, 2), router.threshold(9, 8, 3))
        self.assertEqual(router.select_route(self.snapshot, "force_pi", 100), ("PI", "PE"))
        self.assertEqual(router.select_route(self.snapshot, "force_pe", 0), ("PE", "PI"))

    def test_published_gate_pins_calibrated_parameters_and_records_author_parity_separately(self):
        router.fidelity_gate(True, self.config)
        self.assertTrue(self.snapshot["published_fidelity"])
        self.assertFalse(self.snapshot["author_parity_verified"])
        for config, delta in ((dict(self.config, t_max=.005), 4), (self.config, 5),
                              (dict(self.config, hgs=dict(router.HGS_DEFAULTS, no_improvement=1)), 4)):
            with self.assertRaisesRegex(ValueError, "Published baseline requires"):
                router.fidelity_gate(True, config, delta)

    def test_cap_and_timed_pe_provenance_are_validated(self):
        modified = copy.deepcopy(self.snapshot)
        modified["stages"]["PE_short"]["first_candidate"]["wall_seconds"] = .002
        modified.pop("sha256")
        modified["sha256"] = router.fingerprint(modified)
        with self.assertRaisesRegex(ValueError, "timed PE first candidate"):
            router.validate_snapshot(modified, self.instance, self.config)

    def test_registry_requires_approved_extension_and_excludes_held_out(self):
        family = dict(family="synthetic", n=1, m=1, c=1, requirements=[[1]], path="fixture",
                      source_relative_path="source", parent_sha="canonical", input_fingerprint="ordered",
                      raw_sha256="raw", catalog_split="train")
        original = dict(family, parent_id="original", split="train")
        extension = dict(family, parent_id="extension", split="train_extension")
        evidence = {"frozen": "hash"}
        registry = dict(original={"original": original}, extension={"extension": extension}, evidence=evidence)
        with patch.object(router.balanced, "scan_inputs", return_value=registry):
            self.assertEqual(set(router.catalog_training(None)), {"original"})
            with self.assertRaisesRegex(ValueError, "outside"):
                router.pick_training(router.catalog_training(None), "validation")
            with tempfile.TemporaryDirectory() as temp:
                manifest = Path(temp) / "extension.json"
                manifest.write_text(json.dumps(dict(evidence=evidence,
                                                   originals=[router.balanced.manifest_parent(extension)])),
                                    encoding="utf-8")
                self.assertEqual(set(router.catalog_training(None, manifest)), {"original", "extension"})
                manifest.write_text(json.dumps(dict(evidence={}, originals=[])), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "frozen evidence"):
                    router.catalog_training(None, manifest)


class NativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = router.worker_at(ROOT / "build")
        cls.config = router.source_config(.02)

    def test_small_oracle_and_exact_replay_order(self):
        cases = [
            ([{0, 1}, {2, 3}, {0, 2}, {1, 3}, {0, 1}], 4, 2),
            ([{0, 1}, {2, 3}, {0, 2}, {1, 2}, {0}, {3}], 4, 2),
            ([{0, 1}, {1, 2}, {2, 3}, {3, 4}, {0, 4}], 5, 3),
        ]
        for jobs, m, c in cases:
            with self.subTest(jobs=jobs):
                instance, snapshot = replay_fixture(jobs, m, c, self.config)
                opt = exhaustive_magazine_oracle(jobs, m, c)
                results = []
                for order in (("PI", "PE"), ("PE", "PI")):
                    replayed = {}
                    for algorithm in order:
                        with router.Budget(3.) as budget:
                            result = router.run_exact_from_snapshot(self.worker, snapshot, algorithm, 1., budget,
                                                                    instance, self.config)
                        self.assertEqual(result["status"], "PROVEN")
                        self.assertEqual((result["optimal_objective"], result["valid_LB"]), (opt, opt))
                        self.assertEqual(independent_ktns(jobs, m, c, result["witness"]), opt)
                        self.assertEqual(result["initial_witness"], snapshot["witness"])
                        self.assertEqual(result["initial_UB"], snapshot["UB"])
                        replayed[algorithm] = (result["witness"], result["nodes"])
                    results.append(replayed)
                self.assertEqual(*results)

    def test_preprocessing_proof_cannot_be_routed(self):
        jobs = [{0}, {1}, {2}, {3}]
        instance = fixture(jobs, 4, 2)
        with router.Budget(3.) as budget:
            snapshot, _ = router.prepare(self.worker, instance, budget, self.config)
        self.assertEqual(snapshot["status"], "PREPROCESS_PROVEN")
        self.assertEqual(snapshot["proving_stage"], "PE_short")
        self.assertEqual(snapshot["UB"], exhaustive_magazine_oracle(jobs, 4, 2))
        self.assertIsNone(snapshot["baseline_route"])
        with self.assertRaisesRegex(ValueError, "cannot be routed"):
            router.run_exact_from_snapshot(self.worker, snapshot, "PI", 1, None, instance, self.config)

    def test_exact_stage_timeout_and_forged_witness(self):
        jobs = [{0, 1}, {2, 3}, {0, 2}, {1, 3}, {0, 1}]
        instance, snapshot = replay_fixture(jobs, 4, 2, self.config)
        with router.Budget(3.) as budget:
            result = router.run_exact_from_snapshot(self.worker, snapshot, "PI", 1e-9, budget,
                                                    instance, self.config)
        self.assertEqual(result["status"], "TIME_LIMIT")
        self.assertFalse(result["optimality_proven"])
        self.assertEqual(result["UB"], snapshot["UB"])
        self.assertEqual(result["witness"], snapshot["witness"])
        forged = copy.deepcopy(snapshot)
        forged["UB"] += 1
        forged["gap"] += 1
        forged["features"].update(UB=forged["UB"], gap=forged["gap"])
        forged["baseline_route"] = router.threshold(forged["UB"], instance["m"], instance["c"])
        forged.pop("sha256")
        forged["sha256"] = router.fingerprint(forged)
        with self.assertRaisesRegex(ValueError, "objective"):
            router.run_exact_from_snapshot(self.worker, forged, "PE", 1., None, instance, self.config)


if __name__ == "__main__":
    unittest.main()
