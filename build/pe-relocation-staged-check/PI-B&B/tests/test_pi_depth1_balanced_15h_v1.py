"""Saved-fixture and fake-worker tests for the balanced Depth-1 controller."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import run_pi_depth1_balanced_15h_v1 as balanced
from test_pi_depth1_targeted_11_13 import Clock, completion, parent, snapshot

targeted = balanced.targeted
CONFIG = dict(min_remaining=10, max_remaining=13, trajectory_policy=targeted.POLICY, evaluator="optimized")


def individual(name, split="train", digest=None):
    row = parent(name)
    return dict(row, split=split, catalog_split=split, input_fingerprint=digest or f"content-{name}",
                raw_sha256=f"raw-{name}")


def state(r):
    row = snapshot(r)
    return dict(row, depth=len(row["prefix"]) - 2)


def complete(row):
    final = dict(completion(row), evaluator="optimized", cpu_seconds=.08)
    return [*(dict(item, status="CANDIDATE_COMPLETE") for item in final["Q1"]), final]


def discover(quota, rows=None):
    return dict(status="DISCOVERY", reason="SOURCE_EXHAUSTED", initial_incumbent=0,
                checkpoint=dict(frontier=[], U=0, incumbent_solution=list(range(16)), state_visit_id=4),
                snapshots=[state(r) for r in quota] if rows is None else rows, cpu_seconds=.05)


class FakeProcess:
    def __init__(self, clock, directory, outcome):
        self.begun = clock()
        self.output = directory / "fixture.jsonl"
        self.outcome = outcome
        self.stopped = False

    def poll(self):
        return self.outcome

    def stop(self):
        self.stopped = True


class BalancedTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name)
        self.clock = Clock()
        self.budget = balanced.Deadline(0., balanced.MAX_SECONDS, self.clock)
        self.original = individual("fresh-original")
        self.parents = {self.original["parent_id"]: self.original}

    def store(self, history=None):
        store = balanced.Store(self.out, history or {}, CONFIG, self.parents)
        store.ledger["invocation"] += 1
        store.save()
        return store

    def record_discovery(self, store, rows):
        quota = {r: 1 for r in balanced.BUCKETS}
        number = store.begin("discover", self.original["parent_id"], 5., "DISCOVERY_SLICE",
                             metadata=dict(quota={str(r): v for r, v in quota.items()},
                                           allocation={"11": 1.}, waterline=1000))
        return store.finish(number, targeted.Outcome(.1, [discover(quota, rows)]), self.budget)

    def evaluation(self, store, row, cap=30.):
        return store.begin("evaluate", self.original["parent_id"], cap, "VECTOR_TIME_LIMIT", row=row,
                           metadata=dict(quota=None, allocation={str(row["remaining_n"]): 1.}, waterline=1000))

    def test_eligibility_is_deterministic_and_blocks_all_aliases(self):
        catalog = {key: individual(key) for key in ["train", "validation", "known-benchmark", "z-new", "a-new",
                                                    "benchmark-alias", "val-alias", "catalog-test", "catalog-alias"]}
        catalog["known-benchmark"]["raw_sha256"] = "benchmark-raw-alias"
        catalog["benchmark-alias"]["raw_sha256"] = "benchmark-raw-alias"
        catalog["val-alias"]["input_fingerprint"] = catalog["validation"]["input_fingerprint"]
        catalog["catalog-test"]["catalog_split"] = "test"
        catalog["catalog-alias"]["parent_sha"] = catalog["catalog-test"]["parent_sha"]
        catalog["z-new"]["input_fingerprint"] = catalog["a-new"]["input_fingerprint"]
        folds = {"train": "train", "validation": "validation"}
        result = balanced.enrollment(catalog, folds, {"known-benchmark"}, set())
        shuffled = balanced.enrollment(dict(reversed(list(catalog.items()))), folds, {"known-benchmark"}, set())
        self.assertEqual(result, shuffled)
        original, extension, blocked, _ = result
        self.assertEqual(list(original), ["train"])
        self.assertEqual(list(extension), ["a-new"])
        self.assertEqual(extension["a-new"]["split"], "train_extension")
        self.assertEqual(blocked, {"validation", "val-alias", "catalog-test", "catalog-alias",
                                   "known-benchmark", "benchmark-alias"})

    def test_weighted_time_and_availability(self):
        counts = dict.fromkeys(balanced.BUCKETS, 999)
        fair = balanced.FairQueue(counts)
        self.assertEqual(fair.rank(balanced.BUCKETS), list(balanced.BUCKETS))
        fair.active = (11, 12, 13)
        self.assertAlmostEqual(balanced.shares(fair.active)[11], 40 / 85)
        fair.charge({13: 180.})
        self.assertEqual(fair.rank(fair.active), [11, 12, 13])
        self.assertEqual(fair.credit[10], 0.)
        self.assertAlmostEqual(sum(fair.credit.values()), 0.)
        counts[11] = 1000
        self.assertEqual(balanced.waterline(counts), 1000)
        self.assertEqual(balanced.waterline(dict.fromkeys(counts, 1000)), 2000)

    def test_fake_worker_advances_waterline_and_preserves_complete_vectors(self):
        history = {f"{r}-{i}": r for r in balanced.BUCKETS for i in range(999)}
        store = self.store(history)
        calls = []

        def launch(mode, number, original, row, checkpoint, cap, reason, quota):
            calls.append((mode, cap, tuple(quota or ()), row and row["remaining_n"]))
            events = [discover(quota)] if mode == "discover" else complete(row)
            return FakeProcess(self.clock, self.out, targeted.Outcome(.1, events))

        def sleep(duration):
            self.clock.now += duration

        self.assertEqual(balanced.run_workers(store, self.parents, self.budget, balanced.CAPS, launch, 2, sleep=sleep),
                         "SOURCE_EXHAUSTED")
        self.assertEqual(store.counts, dict.fromkeys(balanced.BUCKETS, 1000))
        self.assertEqual([row["waterline"] for row in store.schedule][-1], 2000)
        self.assertEqual(set(calls[0][2]), {10, 11, 12, 13})
        self.assertEqual({r: cap for mode, cap, _, r in calls if mode == "evaluate"}, balanced.CAPS)
        report = balanced.statistics(store, self.clock.now)
        self.assertEqual({r: item["completed"] for r, item in report.items()}, dict.fromkeys(balanced.BUCKETS, 1))
        self.assertTrue(all(row["charged_worker_seconds"] > row["probe_wall_seconds"] for row in report.values()))

    def test_partial_vectors_and_offsets_survive_resume(self):
        key = balanced.online.state_key(self.original, state(12))
        store = self.store({key: 12})
        rows = self.record_discovery(store, [state(10), state(11), state(12), state(13)])
        self.assertEqual([row["remaining_n"] for row in rows], [10, 11, 13])
        row10, row11, row13 = rows
        store.finish(self.evaluation(store, row10), targeted.Outcome(.1, complete(row10)), self.budget)
        store.finish(self.evaluation(store, row11),
                     targeted.Outcome(30., complete(row11)[:1], "VECTOR_TIME_LIMIT"), self.budget)
        self.evaluation(store, row13)
        label_path = self.out / store.complete_stream
        committed_bytes = label_path.read_bytes()
        with label_path.open("ab") as stream:
            stream.write(b'{"uncommitted": true}\n')
        same = balanced.Store(self.out, {key: 12}, CONFIG, self.parents)
        balanced.recover(same, self.budget)
        self.assertEqual(label_path.read_bytes(), committed_bytes)
        self.assertEqual(len(same.keys), 2)
        self.assertEqual(len(same.rows[same.censored_stream]), 2)
        self.assertEqual(same.rows[same.censored_stream][0]["finished_candidate_costs"], completion(row11)["Q1"][:1])
        self.assertIn(row11["state_sha256"], same.evaluated)
        self.assertNotIn(row13["state_sha256"], same.evaluated)
        self.assertFalse(same.ledger["active"])

    def test_off_window_or_wrong_witness_rejected_and_missing_candidate_censored(self):
        store = self.store()
        for r in (9, 14):
            with self.assertRaises(ValueError):
                store.tag_snapshot(self.original, state(r))
        with self.assertRaises(ValueError):
            store.tag_snapshot(self.original, dict(state(10), U=1))
        row, = self.record_discovery(store, [state(10)])
        store.finish(self.evaluation(store, row), targeted.Outcome(.1, complete(row)[1:]), self.budget)
        self.assertFalse(store.rows[store.complete_stream])
        self.assertEqual(store.rows[store.censored_stream][0]["failure_reason"], "INVALID_VECTOR")

    def test_global_cutoff_leaves_reserve_for_shutdown(self):
        store = self.store()
        self.record_discovery(store, [state(10)])
        self.clock.now = self.budget.work_deadline - 3.
        processes = []

        def launch(mode, number, original, row, checkpoint, cap, reason, quota):
            self.assertEqual((mode, cap, reason), ("evaluate", 3., "GLOBAL_DEADLINE"))
            process = FakeProcess(self.clock, self.out, None)
            processes.append(process)
            return process

        def sleep(_):
            self.clock.now += 3.

        self.assertEqual(balanced.run_workers(store, self.parents, self.budget, balanced.CAPS, launch, 1, sleep=sleep),
                         "TIME_LIMIT")
        self.assertTrue(processes[0].stopped)
        self.assertEqual(self.budget.deadline, 54000.)
        self.assertLess(self.budget.workers_stopped, self.budget.deadline)
        self.assertFalse(store.rows[store.complete_stream])
        self.assertEqual(store.rows[store.censored_stream][0]["failure_reason"], "GLOBAL_DEADLINE")

    def test_report_and_training_manifest_omit_reserved_and_leave_archives_read_only(self):
        store = self.store()
        row, = self.record_discovery(store, [state(10)])
        store.finish(self.evaluation(store, row), targeted.Outcome(.1, complete(row)), self.budget)
        archive = self.out / "fixture_archive.jsonl"
        archive.write_bytes(b"frozen archive\n")
        source = str(archive)
        key = self.original["parent_id"]
        inputs = dict(original=self.parents, extension={}, blocked_ids={"held-out"}, blocked_hashes={"held-out-hash"},
                      folds={key: "train", "held-out": "test"},
                      assignments={"old": {"split": "train"}, "held": {"split": "test"}})
        records = {"old": dict(r=9, n=16, family="Example", parent=key, source=source, historical=True),
                   "held": dict(r=13, n=16, family="Example", parent="held-out", source=source, historical=True)}
        sources = {source: dict(committed_bytes=archive.stat().st_size, commit_ledger=None,
                                sha256_of_committed_prefix=balanced.a1.sha(archive))}
        self.budget.controller_cpu_started = 0.
        self.clock.now = 2.
        report = balanced.write_report(store, self.budget, inputs, records, sources, balanced.CAPS, 1,
                                       "SOURCE_EXHAUSTED", None)
        self.assertEqual(report["coverage_by_r"][-1], dict(r=13, initial=1, added=0, final=1))
        self.assertEqual(report["completed_vectors"], 1)
        manifest = balanced.a1.read(self.out / "training_union_manifest.json")
        self.assertEqual(manifest["expanded_train"]["states"], 2)
        self.assertEqual(manifest["overlap"], dict(original_ids=0, input_fingerprints=0))
        self.assertEqual({key for src in manifest["sources"] for key in src["state_sha256"]},
                         {"old", row["state_sha256"]})
        self.assertEqual(archive.read_bytes(), b"frozen archive\n")

    def test_cli_freezes_extension_before_launch_and_resumes_committed_work(self):
        extension = dict(self.original, split="train_extension", path="fixture.ssp",
                         source_relative_path="fixture.ssp")
        key = extension["parent_id"]
        inputs = dict(original={}, extension={key: extension}, blocked_ids=set(), blocked_hashes=set(),
                      folds={}, assignments={}, evidence={})
        binary = self.out / "fake-worker"
        binary.write_bytes(b"fake executable")
        destination = self.out / "campaign"
        calls = []

        def launch(command, directory, request, cap, reason, budget, memory):
            manifest = balanced.a1.read(destination / "training_extension_manifest.json")
            self.assertEqual([row["parent_id"] for row in manifest["originals"]], [key])
            self.assertEqual(request["evaluator"], "optimized")
            calls.append(request["mode"])
            events = ([discover(request["snapshot_quotas"], [state(10)])]
                      if request["mode"] == "discover" else complete(request["snapshot"]))
            return FakeProcess(budget.clock, directory, targeted.Outcome(.1, events))

        args = ["--output-dir", str(destination), "--worker-binary", str(binary), "--workers", "1"]
        with patch.object(balanced, "scan_inputs", return_value=inputs), \
                patch.object(balanced, "archive_index", return_value=({}, {}, {}, set())), \
                patch.object(balanced, "verify_targeted_boundaries"), \
                patch.object(balanced, "active_campaigns", return_value=[]), \
                patch.object(targeted, "memory_limit", return_value=2 ** 30), \
                patch.object(targeted, "check_optimized_worker"), \
                patch.object(balanced, "Process", side_effect=launch):
            balanced.main([*args, "--dry-run"])
            self.assertFalse(destination.exists())
            balanced.main(args)
            self.assertEqual(calls, ["discover", "evaluate"])
            committed_bytes = (destination / "completed_labels.jsonl").read_bytes()
            first_summary = (destination / "invocations/0001/summary.json").read_bytes()
            balanced.main(args)
            self.assertEqual(calls, ["discover", "evaluate"])
        self.assertEqual((destination / "completed_labels.jsonl").read_bytes(), committed_bytes)
        self.assertEqual((destination / "invocations/0001/summary.json").read_bytes(), first_summary)
        summary = balanced.a1.read(destination / "summary.json")
        self.assertEqual(summary["invocation"], 2)
        self.assertEqual(summary["completed_vectors"], 0)
        self.assertEqual(summary["expanded_train"]["balanced_train_states"], 1)

    def test_active_campaign_refused_before_output_changes(self):
        destination = self.out / "campaign"
        with patch.object(balanced, "active_campaigns", return_value=[{"pid": 100, "scripts": ["targeted.py"]}]):
            with self.assertRaisesRegex(RuntimeError, "Another collection or benchmark is active"):
                balanced.main(["--output-dir", str(destination)])
        self.assertFalse(destination.exists())


class NativeCollectorTests(unittest.TestCase):
    def test_selective_capture_uses_same_pi_trajectory(self):
        binary = os.environ.get("SSP_TARGETED_TEST_WORKER")
        if not binary:
            self.skipTest("Set SSP_TARGETED_TEST_WORKER to the compiled targeted worker.")
        with tempfile.TemporaryDirectory() as folder:
            fixture = Path(folder) / "test.ssp"
            fixture.write_text(
                "SSP1\n13 4 2\n1 0 0 0\n1 0 1 0\n0 0 0 1\n0 1 0 1\n0 1 0 1\n0 0 1 0\n"
                "0 0 1 0\n0 1 0 0\n0 1 0 0\n0 0 1 0\n0 0 0 1\n0 0 1 0\n1 1 0 0\n",
                encoding="ascii",
            )
            request = dict(mode="discover", evaluator="optimized", instance=str(fixture), seconds=5,
                           memory_bytes=1024**3, memo_limit=10000, min_remaining=10, max_remaining=13,
                           checkpoint=None, batch_size=9)

            def run(**params):
                result = subprocess.run([binary], input=json.dumps(dict(request, **params)), text=True,
                                        capture_output=True, timeout=10, check=True)
                return json.loads(result.stdout)

            reference = run()
            selected = run(snapshot_quotas={"10": 1})
            self.assertEqual(len(selected["snapshots"]), 1)
            self.assertEqual(selected["snapshots"][0], next(row for row in reference["snapshots"] if row["remaining_n"] == 10))
            self.assertEqual(selected["checkpoint"]["state_visit_id"], selected["snapshots"][0]["state_visit_id"])
            self.assertTrue(all("Q1" not in row for row in selected["snapshots"]))


if __name__ == "__main__":
    unittest.main()
