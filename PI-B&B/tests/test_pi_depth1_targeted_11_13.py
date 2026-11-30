"""Controller tests and optional parity checks using the built native worker."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import run_pi_depth1_targeted_11_13 as targeted


CONFIG = dict(min_remaining=11, max_remaining=13, trajectory_policy=targeted.POLICY)
CAPS = {11: 45, 12: 120, 13: 180}


class Clock:
    def __init__(self, now=0.):
        self.now = now

    def __call__(self):
        return self.now


def parent(name="train-parent", n=16):
    return dict(parent_id=name, family="Example", n=n, m=1, c=1,
                requirements=[[1]] * n, parent_sha=f"hash-{name}", path=f"{name}.ssp")


def snapshot(r=11, rolled=0):
    n = 16
    order = list(range(n))
    prefix = order[:n-r]
    rolled %= len(prefix)
    prefix = prefix[rolled:] + prefix[:rolled]
    rest = order[n-r:]
    return dict(prefix=prefix, remaining=rest, remaining_n=r, U=0, incumbent_solution=order,
                state_visit_id=rolled + 1, PI_job=rest[0], trajectory_policy=targeted.POLICY)


def completion(snapshot):
    r = snapshot["remaining"]
    result = dict(status="COMPLETE", Q1=[dict(job=job, Q1=i + 2) for i, job in enumerate(r)],
                  Q1_min=2, B_PI=2, minimizing_jobs=[r[0]], tie_count=1, selected_job=r[0],
                  PI_job=r[0], feature_names=targeted.FEATURE_NAMES, probe_seconds=.5)
    result["features"] = [[0] * len(targeted.FEATURE_NAMES) for _ in r]
    return result


def enqueue(store, original, states):
    state = {"incumbent_solution": list(range(original["n"])), "U": 0, "frontier": []}
    out = targeted.Outcome(.1, [dict(status="DISCOVERY", reason="SOURCE_EXHAUSTED",
                                    snapshots=states, initial_incumbent=0, checkpoint=state)])
    number = store.begin("discover", original["parent_id"], 5, "DISCOVERY_SLICE")
    return store.finish_discovery(number, original, out)


def denied_replace(code=5):
    error = PermissionError("simulated Windows replacement failure")
    error.winerror = code
    return error


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.clock = Clock()
        self.budget = targeted.Budget(0., 10800., self.clock)
        self.parent = parent()

    def store(self, history=None):
        return targeted.Store(self.directory, history or {}, CONFIG)

    def test_windows_ledger_replace_retries_without_rewriting_or_removing_files(self):
        path = self.directory / "label_commit.json"
        targeted.durable_save(path, {"committed": 1})
        replace = os.replace
        delays = []
        errors = iter((5, 32, 33))

        def intermittent(source, destination):
            self.assertEqual(json.loads(path.read_bytes()), {"committed": 1})
            self.assertEqual(json.loads(source.read_bytes()), {"committed": 2})
            code = next(errors, None)
            if code is not None:
                raise denied_replace(code)
            replace(source, destination)

        def sleep(delay):
            delays.append(delay)
            self.clock.now += delay

        with patch.object(targeted.os, "replace", side_effect=intermittent), \
                patch.object(targeted.time, "monotonic", self.clock), patch.object(targeted.time, "sleep", sleep):
            targeted.durable_save(path, {"committed": 2})
        self.assertEqual(delays, [.05, .1, .2])
        self.assertEqual(json.loads(path.read_bytes()), {"committed": 2})
        self.assertFalse(path.with_suffix(".tmp").exists())

    def test_persistent_windows_error_preserves_committed_prefix_on_restart(self):
        store = self.store()
        parent_id = self.parent["parent_id"]
        first, second = enqueue(store, self.parent, [snapshot(11), snapshot(11, 1)])
        attempt = store.begin("evaluate", parent_id, 45, "VECTOR_TIME_LIMIT", row=first)
        store.finish_evaluation(attempt, targeted.Outcome(.2, [completion(first)]), self.budget, 1000)
        attempt = store.begin("evaluate", parent_id, 45, "VECTOR_TIME_LIMIT", row=second)
        saved_ledger = store.path.read_bytes()
        complete = self.directory / targeted.COMPLETE
        saved_labels = complete.read_bytes()

        def sleep(delay):
            self.clock.now += delay

        with patch.object(targeted.os, "replace", side_effect=denied_replace()), \
                patch.object(targeted.time, "monotonic", self.clock), patch.object(targeted.time, "sleep", sleep):
            with self.assertRaises(PermissionError):
                store.finish_evaluation(attempt, targeted.Outcome(.2, [completion(second)]), self.budget, 1000)
        self.assertEqual(self.clock.now, targeted.REPLACE_RETRY_SECONDS)
        self.assertTrue(store.write_failed)
        self.assertEqual(store.path.read_bytes(), saved_ledger)
        self.assertGreater(complete.stat().st_size, len(saved_labels))
        with self.assertRaisesRegex(RuntimeError, "prior commit failed"):
            store.save()
        resumed = self.store()
        self.assertEqual(complete.read_bytes(), saved_labels)
        self.assertEqual(list(resumed.keys), [first["state_sha256"]])
        self.assertIn(attempt, resumed.ledger["active"])

    def test_resume_rejects_hash_mismatch_before_truncating_any_tail(self):
        store = self.store()
        enqueue(store, self.parent, [snapshot(11)])
        store.ledger["journal_sha256"][targeted.COMPLETE] = "0" * 64
        targeted.durable_save(store.path, store.ledger)
        snapshots = self.directory / targeted.SNAPSHOTS
        original = snapshots.read_bytes() + b'{"interrupted":'
        snapshots.write_bytes(original)
        with self.assertRaisesRegex(ValueError, "Incorrect hash"):
            self.store()
        self.assertEqual(snapshots.read_bytes(), original)

    def test_budget_rejects_invalid_wall_values(self):
        for value in (True, None, "1", -1, float("nan"), float("inf"), 10**400):
            with self.subTest(value=value), self.assertRaises(ValueError):
                targeted.Budget(0., value, self.clock)

    def test_unrelated_windows_replace_error_fails_immediately(self):
        path = self.directory / "label_commit.json"
        with patch.object(targeted.os, "replace", side_effect=denied_replace(112)) as replace, \
                patch.object(targeted.time, "sleep") as sleep:
            with self.assertRaises(PermissionError):
                targeted.durable_save(path, {"committed": 1})
        replace.assert_called_once()
        sleep.assert_not_called()

    def test_optimized_results_keep_evaluator_on_resume(self):
        config = dict(CONFIG, evaluator="optimized")
        store = targeted.Store(self.directory, {}, config)
        first, second = enqueue(store, self.parent, [snapshot(), snapshot(rolled=1)])
        for row, evaluator in ((first, "optimized"), (second, "legacy")):
            attempt = store.begin("evaluate", self.parent["parent_id"], 45, "VECTOR_TIME_LIMIT", row=row)
            result = dict(completion(row), evaluator=evaluator)
            store.finish_evaluation(attempt, targeted.Outcome(1, [result]), self.budget, 1000)
        resumed = targeted.Store(self.directory, {}, config)
        self.assertEqual(resumed.keys, {first["state_sha256"]: 11})
        self.assertEqual(resumed.rows[targeted.COMPLETE][0]["evaluator"], "optimized")
        self.assertEqual(resumed.rows[targeted.CENSORED][0]["failure_reason"], "INVALID_VECTOR")

    def test_optimized_resume_retries_interrupted_snapshots(self):
        config = dict(CONFIG, evaluator="optimized")
        store = targeted.Store(self.directory, {}, config)
        deadline, interrupted = enqueue(store, self.parent, [snapshot(), snapshot(rolled=1)])
        attempt = store.begin("evaluate", self.parent["parent_id"], 45, "VECTOR_TIME_LIMIT", row=deadline)
        store.finish_evaluation(attempt, targeted.Outcome(1, reason="GLOBAL_DEADLINE"), self.budget, 2)
        store.begin("evaluate", self.parent["parent_id"], 45, "VECTOR_TIME_LIMIT", row=interrupted)
        resumed = targeted.Store(self.directory, {}, config)
        targeted.recover(resumed, self.budget, 2)

        def launch(mode, _, original, row, checkpoint, cap, reason):
            self.assertEqual(mode, "evaluate")
            result = dict(completion(row), evaluator="optimized")
            return Mock(**{"poll.return_value": targeted.Outcome(1, [result])})

        self.assertEqual(targeted.run_workers(resumed, [self.parent], self.budget, 2, CAPS, launch, workers=4),
                         "TARGET_REACHED")
        reopened = targeted.Store(self.directory, {}, config)
        self.assertEqual(set(reopened.keys), {row["state_sha256"] for row in (deadline, interrupted)})
        self.assertEqual([row["failure_reason"] for row in reopened.rows[targeted.CENSORED]],
                         ["GLOBAL_DEADLINE", "CONTROLLER_INTERRUPTED"])

    def test_optimized_waits_for_reserved_parent_budget(self):
        store = targeted.Store(self.directory, {}, dict(CONFIG, evaluator="optimized"))
        enqueue(store, self.parent, [snapshot(11), snapshot(11, rolled=1)])
        store.parent_state(self.parent["parent_id"])["charged"] = targeted.campaign.PARENT_CAPS["MEDIUM"] - 55
        caps = []

        def launch(mode, _, original, row, checkpoint, cap, reason):
            self.assertEqual(mode, "evaluate")
            caps.append(cap)
            result = dict(completion(row), evaluator="optimized")
            return Mock(**{"poll.return_value": targeted.Outcome(1, [result])})

        self.assertEqual(targeted.run_workers(store, [self.parent], self.budget, 2, CAPS, launch, workers=4),
                         "TARGET_REACHED")
        self.assertEqual(caps, [45, 45])

    def test_optimized_prebuilt_worker_must_advertise_protocol(self):
        for final in ({"status": "ERROR"}, {"status": "CAPABILITIES", "protocol": targeted.WORKER_PROTOCOL,
                                           "evaluators": ["legacy"]}):
            process = Mock(**{"poll.return_value": targeted.Outcome(.1, [final])})
            with patch.object(targeted, "Process", return_value=process):
                with self.assertRaisesRegex(RuntimeError, "does not support the optimized evaluator"):
                    targeted.check_optimized_worker("old-worker", self.directory, self.budget, 4096)
                process.stop.assert_called_once()

    def test_optimized_launch_error_leaves_snapshot_retryable(self):
        config = dict(CONFIG, evaluator="optimized")
        store = targeted.Store(self.directory, {}, config)
        row, = enqueue(store, self.parent, [snapshot()])
        launch = Mock(side_effect=OSError("worker could not start"))
        with self.assertRaisesRegex(OSError, "could not start"):
            targeted.run_workers(store, [self.parent], self.budget, 2, CAPS, launch)
        reopened = targeted.Store(self.directory, {}, config)
        self.assertFalse(reopened.ledger["active"])
        self.assertNotIn(row["state_sha256"], reopened.evaluated)
        self.assertEqual(reopened.rows[targeted.CENSORED][0]["failure_reason"], "PROCESS_START_ERROR")

    def test_preferred_turns_and_redistribution(self):
        scheduler = targeted.Scheduler()
        for r in targeted.REMAINING:
            for _ in range(12):
                scheduler.add({"remaining_n": r})
        self.assertEqual([scheduler.pop()["remaining_n"] for _ in targeted.TURNS], list(targeted.TURNS))
        scheduler = targeted.Scheduler()
        for r in (12, 13):
            for _ in range(12):
                scheduler.add({"remaining_n": r})
        self.assertEqual([scheduler.pop()["remaining_n"] for _ in targeted.TURNS], [12] * 8 + [13])
        self.assertEqual(scheduler.pop(lambda row: row["remaining_n"] == 13)["remaining_n"], 13)

    def test_window_and_reservations_reject_wrong_or_duplicate_states(self):
        for r in (10, 14):
            with self.subTest(r=r), self.assertRaises(ValueError):
                targeted.tagged_snapshot(self.parent, snapshot(r), CONFIG)
        first, second = snapshot(11), snapshot(12)
        known = targeted.online.state_key(self.parent, first)
        store = self.store({known: 11})
        added = enqueue(store, self.parent, [first, second, second])
        self.assertEqual([r["remaining_n"] for r in added], [12])
        row = added[0]
        attempt = store.begin("evaluate", self.parent["parent_id"], 120, "VECTOR_TIME_LIMIT", row=row)
        with self.assertRaisesRegex(ValueError, "in-flight"):
            store.begin("evaluate", self.parent["parent_id"], 120, "VECTOR_TIME_LIMIT", row=row)
        result = completion(row)
        result["Q1"].pop()
        store.finish_evaluation(attempt, targeted.Outcome(.5, [result]), self.budget, 1000)
        self.assertEqual(store.keys, {known: 11})
        self.assertEqual(len(store.rows[targeted.CENSORED]), 1)

    def test_partial_costs_and_strict_certified_pairs(self):
        store = self.store()
        row, = enqueue(store, self.parent, [snapshot()])
        attempt = store.begin("evaluate", self.parent["parent_id"], 45, "VECTOR_TIME_LIMIT", row=row)
        j, k, next_job = row["remaining"][:3]
        events = [
            {"status": "CANDIDATE_COMPLETE", "job": j, "Q1": 7},
            {"status": "CANDIDATE_COMPLETE", "job": k, "Q1": 8},
            {"status": "CENSORED", "failure_reason": "TIME_LIMIT", "probe_seconds": 44,
             "lower_bound": {"job": next_job, "nodes": 8, "certification": "counted_online_continuation_nodes"}},
        ]
        store.finish_evaluation(attempt, targeted.Outcome(44.5, events), self.budget, 1000)
        self.assertEqual(store.keys, {})
        saved, = list(targeted.committed(self.directory, targeted.CENSORED))
        self.assertEqual(saved["failure_reason"], "VECTOR_TIME_LIMIT")
        self.assertEqual(saved["proven_pairwise_orderings"], [{"better_job": j, "worse_job": next_job}])
        self.assertEqual(len(saved["finished_candidate_costs"]), 2)
        self.assertNotIn("Q1", saved)
        uncertified = dict(events[-1]["lower_bound"], certification="not certified")
        result = targeted.partial_information(events, {"lower_bound": uncertified}, row)
        self.assertEqual(result["proven_pairwise_orderings"], [])
        self.assertEqual(result["certified_lower_bounds"], [])

    def test_concurrent_completions_cannot_exceed_1000(self):
        history = {f"history-{i}": 11 for i in range(999)}
        store = self.store(history)
        rows = enqueue(store, self.parent, [snapshot(11), snapshot(12)])
        attempts = [store.begin("evaluate", self.parent["parent_id"], 40, "VECTOR_TIME_LIMIT", row=row)
                    for row in rows]
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(store.finish_evaluation, attempt, targeted.Outcome(1, [completion(row)]),
                            self.budget, 1000)
                for attempt, row in zip(attempts, rows)
            ]
            for future in futures:
                future.result()
        self.assertEqual(len(store.keys), 1000)
        self.assertEqual(len(list(targeted.committed(self.directory, targeted.COMPLETE))), 1)
        censored, = list(targeted.committed(self.directory, targeted.CENSORED))
        self.assertEqual(censored["failure_reason"], "TARGET_REACHED")

    def test_restart_discards_uncommitted_tails_and_recovers_pending_attempt(self):
        store = self.store()
        first, second = enqueue(store, self.parent, [snapshot(11), snapshot(12)])
        one = store.begin("evaluate", self.parent["parent_id"], 45, "VECTOR_TIME_LIMIT", row=first, cursor=1)
        store.finish_evaluation(one, targeted.Outcome(.6, [completion(first)]), self.budget, 1000)
        two = store.begin("evaluate", self.parent["parent_id"], 120, "VECTOR_TIME_LIMIT", row=second, cursor=2)
        raw = self.directory / "raw" / two
        raw.mkdir(parents=True)
        progress = {"status": "CANDIDATE_COMPLETE", "job": second["remaining"][0], "Q1": 9}
        (raw / "stdout.jsonl").write_text(json.dumps(progress) + '\n{"interrupted":', encoding="utf8")
        for name in targeted.STREAMS:
            with (self.directory / name).open("ab") as stream:
                stream.write(b'{"uncommitted":')
        resumed = self.store()
        self.assertEqual(resumed.ledger["cursor"], 2)
        targeted.recover(resumed, self.budget, 1000)
        self.assertEqual(resumed.ledger["active"], {})
        self.assertEqual(set(resumed.keys), {first["state_sha256"]})
        failed, = resumed.rows[targeted.CENSORED]
        self.assertEqual(failed["failure_reason"], "CONTROLLER_INTERRUPTED")
        self.assertTrue(failed["timing_is_estimate"])
        self.assertEqual(failed["finished_candidate_costs"], [{"job": progress["job"], "Q1": 9}])
        self.assertEqual(self.store().keys, resumed.keys)

    def test_r_specific_caps_and_controller_stop(self):
        store = self.store()
        enqueue(store, self.parent, [snapshot(11), snapshot(12), snapshot(13)])
        calls = []

        def launch(mode, _, original, row, checkpoint, cap, reason):
            self.assertEqual(mode, "evaluate")
            self.assertEqual(reason, "VECTOR_TIME_LIMIT")
            calls.append((row["remaining_n"], cap))
            process = Mock()
            process.poll.return_value = targeted.Outcome(cap, [completion(row)])
            return process

        reason = targeted.run_workers(store, [self.parent], self.budget, 1000, CAPS, launch)
        self.assertEqual(reason, "SOURCE_EXHAUSTED")
        self.assertEqual(dict(calls), CAPS)
        self.assertEqual(store.keys, {})
        self.assertEqual(Counter(r["failure_reason"] for r in store.rows[targeted.CENSORED]),
                         {"VECTOR_TIME_LIMIT": 3})

    def test_monotonic_deadline_cancels_active_worker_and_blocks_late_commit(self):
        store = self.store()
        row, = enqueue(store, self.parent, [snapshot(13)])
        budget = targeted.Budget(0., 10., self.clock)
        self.clock.now = 8.5
        process = Mock(begun=8.5, output=self.directory / "missing")

        def still_running():
            self.clock.now = 9.
            return None

        process.poll.side_effect = still_running
        launch = Mock(return_value=process)
        self.assertEqual(targeted.run_workers(store, [self.parent], budget, 1000, CAPS, launch), "TIME_LIMIT")
        self.assertEqual(launch.call_args.args[-2:], (.5, "GLOBAL_DEADLINE"))
        process.stop.assert_called_once()
        self.assertEqual(store.rows[targeted.CENSORED][0]["failure_reason"], "GLOBAL_DEADLINE")
        second, = enqueue(store, self.parent, [snapshot(11)])
        attempt = store.begin("evaluate", self.parent["parent_id"], 45, "VECTOR_TIME_LIMIT", row=second)
        self.clock.now = 10.
        store.finish_evaluation(attempt, targeted.Outcome(1, [completion(second)]), budget, 1000)
        self.assertEqual(store.rows[targeted.CENSORED][-1]["failure_reason"], "GLOBAL_DEADLINE")
        self.assertFalse(store.keys)

    def test_process_watchdog_uses_outer_whole_vector_deadline(self):
        child = Mock(pid=123456789)
        child.poll.return_value = None
        with patch.object(targeted.subprocess, "Popen", return_value=child), \
             patch.object(targeted.a2, "process_tree", return_value=None), \
             patch.object(targeted.a2, "kill_tree") as kill:
            process = targeted.Process(["fake-worker"], self.directory / "worker", {"mode": "evaluate"},
                                       45., "VECTOR_TIME_LIMIT", self.budget, 4096)
            request = targeted.a1.read(self.directory / "worker" / "request.json")
            self.assertLess(request["seconds"], 45.)
            self.clock.now = 44.99
            self.assertIsNone(process.poll())
            self.clock.now = 45.
            self.assertEqual(process.poll().reason, "VECTOR_TIME_LIMIT")
            kill.assert_called_once_with(child, None)

    def test_discovery_checkpoint_resumes_and_quota_stops_dispatch(self):
        store = self.store({f"history-{i}": 11 for i in range(999)})
        first = snapshot(11)
        saved_cursor = {"frontier": [[0, 1]], "state_visit_id": 37}
        calls = []

        def launch(mode, _, original, row, checkpoint, cap, reason):
            calls.append(mode)
            if mode == "discover":
                if checkpoint is None:
                    output = dict(status="DISCOVERY", reason="BATCH_LIMIT", initial_incumbent=0,
                                  checkpoint=saved_cursor, snapshots=[])
                else:
                    self.assertEqual(checkpoint, saved_cursor)
                    output = dict(status="DISCOVERY", reason="BATCH_LIMIT", initial_incumbent=0,
                                  checkpoint=saved_cursor, snapshots=[first])
            else:
                self.assertEqual(row["incumbent_solution"], first["incumbent_solution"])
                output = completion(row)
            return Mock(**{"poll.return_value": targeted.Outcome(.5, [output])})

        self.assertEqual(targeted.run_workers(store, [self.parent], self.budget, 1000, CAPS, launch),
                         "TARGET_REACHED")
        self.assertEqual(calls, ["discover", "discover", "evaluate"])

    def test_train_only_and_enough_original_jobs(self):
        catalog = self.directory / "catalog.csv"
        split = self.directory / "split.csv"
        catalog.write_text("instance_id,family,n_jobs,canonical_sha256\n"
                           "A,Example,15,hash-A\nB,Example,15,hash-B\nC,Example,18,hash-C\nD,Example,12,hash-D\n",
                           encoding="utf-8")
        split.write_text("original_instance_id,family,split\n"
                         "A,Example,train\nB,Example,test\nC,Example,validation\nD,Example,train\n",
                         encoding="utf-8")
        with patch.object(targeted.online, "parent", side_effect=lambda row: parent(row["instance_id"])) as loader:
            self.assertEqual([p["parent_id"] for p in targeted.eligible_parents(split, 11, catalog)], ["A"])
            self.assertEqual(loader.call_count, 1)

    def test_historical_117_and_dry_run_is_read_only(self):
        for source in targeted.ARCHIVES:
            if not (source / targeted.COMPLETE).exists() or not targeted.DEFAULT_SPLIT.exists():
                self.skipTest("E11 source archives or split unavailable")
        output = self.directory / "new-campaign"
        stdout = io.StringIO()
        with patch.object(targeted, "Process", side_effect=AssertionError("dry run launched a worker")), \
             patch.object(targeted, "build_worker", side_effect=AssertionError("dry run built a worker")), \
             contextlib.redirect_stdout(stdout):
            targeted.main(["--dry-run", "--output-dir", str(output)])
        summary = json.loads(stdout.getvalue())
        self.assertEqual(summary["distinct_by_r"], {"11": 85, "12": 25, "13": 7})
        self.assertEqual(summary["new_labels_needed"], 883)
        self.assertEqual(summary["eligible_training_parent_count"], 43)
        self.assertFalse(output.exists())

    def test_archive_union_honors_offsets_and_ignores_off_window_rows(self):
        original = self.parent
        row = targeted.tagged_snapshot(original, snapshot(11), CONFIG)
        row.update(completion(row))
        other = targeted.tagged_snapshot(original, snapshot(12), CONFIG)
        other.update(completion(other))
        legacy, later = self.directory / "legacy", self.directory / "later"
        legacy.mkdir()
        later.mkdir()
        first = (json.dumps(row) + "\n").encode()
        legacy_rows = first + b'{"remaining_n":10}\n{"remaining_n":14}\n'
        (legacy / targeted.COMPLETE).write_bytes(legacy_rows)
        (later / targeted.COMPLETE).write_bytes(first + (json.dumps(other) + "\n").encode())
        targeted.durable_save(later / "label_commit.json", {targeted.COMPLETE: len(first)})
        with patch.object(targeted.campaign, "OUT", later):
            self.assertEqual(targeted.target_keys((legacy, later)), {row["state_sha256"]: 11})

    def test_main_writes_resumable_review_with_fake_workers(self):
        output = self.directory / "campaign"
        split = self.directory / "fake-split.csv"
        split.write_text("fake", encoding="utf-8")
        calls = []

        def launch(command, directory, request, cap, reason, budget, memory):
            calls.append(request["mode"])
            if request["mode"] == "discover":
                events = [dict(status="DISCOVERY", reason="SOURCE_EXHAUSTED", snapshots=[snapshot(11)],
                               initial_incumbent=0, checkpoint={"frontier": []})]
            else:
                events = [completion(request["snapshot"])]
            return Mock(**{"poll.return_value": targeted.Outcome(.5, events)})

        command = ["--target-total", "118", "--output-dir", str(output), "--split-file", str(split)]
        historic = {f"prior-{i}": 11 for i in range(117)}
        with patch.object(targeted, "target_keys", return_value=historic), \
             patch.object(targeted, "eligible_parents", return_value=[self.parent]), \
             patch.object(targeted, "Process", side_effect=launch), \
             patch.object(targeted, "build_worker", return_value="fake-binary") as build, \
             contextlib.redirect_stdout(io.StringIO()):
            targeted.main(command)
            first = targeted.a1.read(output / "status.json")
            self.assertEqual(first["stop_reason"], "TARGET_REACHED")
            self.assertEqual(first["new_unique_complete"], 1)
            self.assertEqual(first["initial_distinct"], 117)
            self.assertEqual(first["final_distinct"], 118)
            self.assertEqual(first["statistics_by_r"]["11"]["completed_probe_sample_count"], 1)
            self.assertEqual(first["attempted_parents"], 1)
            self.assertIn("published_PI", (output / "RUN_REVIEW.md").read_text(encoding="utf-8"))
            targeted.main(command)
        self.assertEqual(calls, ["discover", "evaluate"])
        self.assertEqual(build.call_count, 1)
        latest = targeted.a1.read(output / "status.json")
        self.assertEqual(latest["initial_distinct"], 118)
        self.assertEqual(latest["new_unique_complete"], 0)
        self.assertEqual(latest["attempted_parents"], 0)
        self.assertEqual(latest["invocation"], 2)

    def test_invalid_window_is_rejected_before_start(self):
        for flag, value in (("--min-remaining", "10"), ("--max-remaining", "14")):
            with self.subTest(flag=flag), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                targeted.main([flag, value, "--dry-run"])


class NativeParityTests(unittest.TestCase):
    def test_discovery_checkpoint_and_exact_label_parity(self):
        filename = "ssp_pi_depth1_targeted.exe" if os.name == "nt" else "ssp_pi_depth1_targeted"
        binary = Path(os.environ.get("SSP_TARGETED_TEST_WORKER", targeted.ROOT / "build" / filename)).resolve()
        if not binary.is_file():
            self.skipTest("Build the targeted worker or set SSP_TARGETED_TEST_WORKER")
        with tempfile.TemporaryDirectory() as temp:
            instance = Path(temp) / "parity.ssp"
            instance.write_text(
                "SSP1\n13 4 2\n1 0 0 0\n1 0 1 0\n0 0 0 1\n0 1 0 1\n0 1 0 1\n0 0 1 0\n"
                "0 0 1 0\n0 1 0 0\n0 1 0 0\n0 0 1 0\n0 0 0 1\n0 0 1 0\n1 1 0 0\n",
                encoding="ascii",
            )

            def run(mode, evaluator, expected_exit=0, **params):
                request = dict(mode=mode, evaluator=evaluator, instance=str(instance), seconds=20,
                               memory_bytes=1024**3, memo_limit=10000, min_remaining=11, max_remaining=13)
                request.update(params)
                result = subprocess.run([str(binary)], input=json.dumps(request), text=True,
                                        capture_output=True, timeout=25)
                self.assertEqual(result.returncode, expected_exit, result.stderr)
                return [json.loads(line) for line in result.stdout.splitlines()]

            checkpoint = None
            snapshots = []
            for expected_nodes in (64, 128):
                params = dict(checkpoint=checkpoint, batch_size=20, node_limit=64)
                legacy, = run("discover", "legacy", **params)
                optimized, = run("discover", "optimized", **params)
                self.assertEqual(optimized, legacy)
                self.assertEqual(legacy["reason"], "NODE_LIMIT")
                checkpoint = legacy["checkpoint"]
                self.assertEqual(checkpoint["state_visit_id"], expected_nodes)
                snapshots.extend(legacy["snapshots"])

            self.assertTrue(snapshots)
            legacy = run("evaluate", "legacy", snapshot=snapshots[0])
            optimized = run("evaluate", "optimized", snapshot=snapshots[0])
            self.assertEqual(optimized[-1]["status"], "COMPLETE")
            self.assertEqual(optimized[-1].pop("evaluator"), "optimized")
            for events in (legacy, optimized):
                for event in events:
                    event.pop("probe_seconds")
            self.assertEqual(optimized, legacy)
            for overrides, reason, exit_code in (
                    (dict(seconds=0), "TIME_LIMIT", 2), (dict(memo_limit=0), "MEMORY_LIMIT", 2)):
                events = run("evaluate", "optimized", expected_exit=exit_code, snapshot=snapshots[0], **overrides)
                self.assertEqual(events[-1]["status"], "CENSORED")
                self.assertEqual(events[-1]["failure_reason"], reason)
                self.assertFalse(any(event["status"] == "COMPLETE" for event in events))


if __name__ == "__main__":
    unittest.main()
