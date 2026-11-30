"""PE dataset contract, recovery, and native JSON integration."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import pe_depth1_data as data
import pe_depth1_store as archive
import run_pe_depth1 as runner


class Durability(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.out = Path(directory.name)
        self.store = archive.Store(self.out, recover=True)
        self.row = {"state_id": "pe:first"}

    def test_uncommitted_partial_tail_and_commit_boundary(self):
        self.store.commit(**{archive.SNAPSHOTS: [self.row]})
        path = self.out / archive.SNAPSHOTS
        saved = path.read_bytes()
        with path.open("ab") as stream:
            stream.write(b'{"state_id":"pe:uncommitted"}\n{"state')
        read_only = archive.Store(self.out)
        self.assertEqual(list(read_only.snapshots), ["pe:first"])
        self.assertGreater(path.stat().st_size, len(saved))
        resumed = archive.Store(self.out, recover=True)
        self.assertEqual(path.read_bytes(), saved)
        resumed.commit(**{archive.SNAPSHOTS: [self.row]})
        self.assertEqual(list(resumed.snapshots), ["pe:first"])
        self.assertEqual(len(resumed.records[archive.SNAPSHOTS]), 2)
        path.write_bytes(saved[:-2])
        with self.assertRaisesRegex(ValueError, "offset"):
            archive.Store(self.out)

    def test_kill_before_and_after_ledger_commit(self):
        child = """
import os
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
from pe_depth1_store import Store, SNAPSHOTS, shared
store = Store(Path(sys.argv[2]), recover=True)
save = shared.durable_save
def die(path, value):
    if sys.argv[3] == "after":
        save(path, value)
    os._exit(47)
shared.durable_save = die
store.commit(**{SNAPSHOTS: [{"state_id": "pe:from_child"}]})
"""
        for when, expected in (("before", []), ("after", ["pe:from_child"])):
            result = subprocess.run([sys.executable, "-B", "-c", child, str(SCRIPTS), str(self.out), when],
                                    timeout=10)
            self.assertEqual(result.returncode, 47)
            resumed = archive.Store(self.out, recover=True)
            self.assertEqual(list(resumed.snapshots), expected)
            self.assertEqual((self.out / archive.SNAPSHOTS).stat().st_size, resumed.offsets[archive.SNAPSHOTS])

    def test_windows_shared_replace_retries_on_same_unique_temp(self):
        path = self.out / "ledger.json"
        shared = data.shared
        shared.durable_save(path, {"previous": True})
        other_writer_temp = path.with_suffix(".tmp")
        other_writer_temp.write_text("another writer's file")
        captured = []
        original_replace = os.replace

        def replace(src, dst):
            captured.append(src)
            self.assertEqual(data.a1.read(path), {"previous": True})
            self.assertEqual(data.a1.read(src), {"next": True})
            if len(captured) < 3:
                error = PermissionError("Windows sharing violation")
                error.winerror = 5 if len(captured) == 1 else 32
                raise error
            original_replace(src, dst)

        with patch.object(shared.os, "replace", side_effect=replace), patch.object(shared.time, "sleep"):
            shared.durable_save(path, {"next": True})
        self.assertEqual(len(set(captured)), 1)
        self.assertNotEqual(captured[0], other_writer_temp)
        self.assertFalse(captured[0].exists())
        self.assertEqual(other_writer_temp.read_text(), "another writer's file")

    def test_writer_lock_and_nonresetting_budget(self):
        lock = self.out / "lock"
        with archive.writer(lock):
            with self.assertRaises(OSError), archive.writer(lock):
                self.fail("concurrent writer acquired the lock")
        path = self.out / "budget.json"
        with archive.Budget(path, 20) as budget:
            self.assertGreater(data.a1.read(path)["charged_s"], 0)
        clean = data.a1.read(path)["charged_s"]
        lost = archive.Budget(path, None)
        lost.tick()
        after_kill = archive.Budget(path, None)
        self.assertGreater(after_kill.base, clean)
        self.assertLess(after_kill.deadline - after_kill.start, 20)
        with self.assertRaises(ValueError):
            archive.Budget(path, 21)

    def test_duplicate_complete_rejected_before_append(self):
        row = dict(state_id="pe:complete", parent={"n": 10}, r=4, worker_vector_wall_s=.1)
        self.store.commit(**{archive.COMPLETE: [row]})
        before = self.store.offsets.copy()
        with self.assertRaisesRegex(ValueError, "Duplicate complete vector"):
            self.store.commit(**{archive.COMPLETE: [row]})
        self.assertEqual(archive.Store(self.out).offsets, before)
        self.assertEqual((self.out / archive.COMPLETE).stat().st_size, before[archive.COMPLETE])


class Leakage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parents, cls.evidence = data.parent_catalog(data.DEFAULT_SPLIT)
        cls.folds = {row["original_instance_id"]: row["split"] for row in data.csv_rows(data.DEFAULT_SPLIT)}

    def test_e11_and_cross_size_exclusions(self):
        cross = data.SOURCE / "results/pi_depth1_cross_size_2h_v1"
        reject = {row["instance_id"] for p in ("cohort.csv", "cohort_extension.csv", "solver_results.csv")
                  for row in data.csv_rows(cross / p)}
        for parent in self.parents:
            self.assertEqual(self.folds[parent["original_instance_id"]], "train")
            self.assertTrue(all(self.folds.get(alias, "train") == "train" for alias in parent["aliases"]))
            self.assertFalse(reject.intersection(parent["aliases"]))
        self.assertTrue(self.parents)
        for path, digest in self.evidence.items():
            self.assertEqual(data.a1.sha(Path(path)), digest)

    def test_alias_closure_crosses_multiple_fingerprint_types(self):
        catalog = {key: {"hashes": hashes} for key, hashes in
                   {"frozen": {"a", "b"}, "bridge": {"b", "c"}, "extension": {"c", "d"},
                    "independent": {"e"}}.items()}
        aliases = {}
        for key, row in catalog.items():
            for value in row["hashes"]:
                aliases.setdefault(value, set()).add(key)
        self.assertEqual(data.alias_closure({"frozen"}, (), catalog, aliases),
                         {"frozen", "bridge", "extension"})

    def test_reserved_fingerprint_and_explicit_new_original(self):
        old = self.parents[0]
        candidates = [row for row in data.csv_rows(data.SOURCE / "data/catalog.csv")
                      if row["instance_id"] not in self.folds and row["split"] == "train" and
                      int(row["n_jobs"]) >= 15]
        new_parent = next(row for row in candidates if row["instance_id"] == "Yanasse__Tabela4__L15-1")
        n, m, c, requirements = data.a1.requirements(data.SOURCE / new_parent["normalized_path"])
        fingerprint = data.a1.digest(dict(n=n, m=m, c=c, requirements=requirements))
        with tempfile.TemporaryDirectory() as tmp:
            reserve = Path(tmp) / "reserve.json"
            extension = Path(tmp) / "assign.csv"
            reserve.write_text(json.dumps(dict(original_instances=[], fingerprints=[old["fingerprint"]])))
            extension.write_text("original_instance_id,fingerprint,split\n" +
                                 f"{new_parent['instance_id']},{fingerprint},train_extension\n")
            parents, evidence = data.parent_catalog(data.DEFAULT_SPLIT, extension, reserve)
            self.assertNotIn(old["fingerprint"], {p["fingerprint"] for p in parents})
            self.assertEqual(next(p["split"] for p in parents if p["fingerprint"] == fingerprint),
                             "train_extension")
            self.assertIn(str(extension.resolve()), evidence)
            reserve.write_text(json.dumps(dict(original_instances=[], fingerprints=[fingerprint])))
            with self.assertRaisesRegex(ValueError, "excluded train-extension assignment"):
                data.parent_catalog(data.DEFAULT_SPLIT, extension, reserve)


@unittest.skipUnless(os.environ.get("PE_DEPTH1_WORKER"), "set PE_DEPTH1_WORKER to the built native worker")
class Native(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.binary = Path(os.environ["PE_DEPTH1_WORKER"]).resolve()
        catalog = next(row for row in data.csv_rows(data.SOURCE / "data/catalog.csv")
                       if row["instance_id"] == "Catanzaro__Tabela1__datA1")
        n, m, c, requirements = data.a1.requirements(data.SOURCE / catalog["normalized_path"])
        cls.parent = dict(n=n, m=m, c=c, normalized_path=catalog["normalized_path"],
                          canonical_sha256=catalog["canonical_sha256"], original_instance_id=catalog["instance_id"],
                          fingerprint=data.a1.digest(dict(n=n, m=m, c=c, requirements=requirements)))

    def request(self, **payload):
        result = subprocess.run([str(self.binary)], cwd=data.SOURCE, text=True, timeout=8,
            input=json.dumps(dict(instance=self.parent["normalized_path"], **payload)),
            capture_output=True, check=True)
        return [json.loads(line) for line in result.stdout.splitlines()]

    def collect(self):
        rows = self.request(mode="collect", seconds=1, remaining_sizes=[1, 3, 4, 5], per_r=2)
        self.assertEqual(rows[-1]["status"], "QUOTA")
        snapshots = [row["snapshot"] for row in rows[:-1]]
        self.assertEqual(sorted(len(row["remaining"]) for row in snapshots), [3, 3, 4, 4, 5, 5])
        return snapshots

    def test_full_vector_parity_features_ties_and_identity(self):
        snapshots = self.collect()
        self.assertEqual(snapshots, self.collect())
        requested = [dict(snapshot=state, state_id=data.state_id(self.parent, state), seconds=.5)
                     for state in snapshots]
        rows = self.request(mode="evaluate", states=requested, candidate_seconds=.5, parity=True)
        has_ties = False
        for row, saved in zip(rows[1::2], requested, strict=True):
            data.validate_snapshot(self.parent, saved["snapshot"])
            data.validate_vector(row, dict(saved, parent=self.parent))
            self.assertTrue(row["parity"])
            has_ties |= len(row["minimizers"]) > 1
            malformed = dict(row, candidates=row["candidates"][:-1])
            with self.assertRaises(ValueError):
                data.validate_vector(malformed, dict(saved, parent=self.parent))
            snapshot = saved["snapshot"]
            self.assertEqual(saved["state_id"], data.state_id(self.parent, dict(snapshot, visit_index=500)))
            for field in ("incumbent_witness", "reference_order"):
                self.assertNotEqual(saved["state_id"], data.state_id(self.parent, dict(
                    snapshot, **{field: snapshot[field][::-1]})))
        self.assertTrue(has_ties)
        schema = data.SCHEMA.copy()
        self.assertEqual(schema.pop("sha256"), data.a1.digest(schema))

    def test_native_timeouts_and_invalid_snapshot(self):
        snapshot = self.collect()[0]
        for vector, candidate, reason in ((0, 1, "VECTOR_TIME_LIMIT"), (1, 0, "CANDIDATE_TIME_LIMIT")):
            row = self.request(mode="evaluate", candidate_seconds=candidate, states=[
                dict(snapshot=snapshot, state_id="timed", seconds=vector)])[-1]
            self.assertEqual(row["status"], "CENSORED")
            self.assertEqual(row["failure_reason"], reason)
            self.assertNotIn("Q_PE", row["candidates"][-1])
        snapshot["incumbent_objective"] += 1
        row = self.request(mode="evaluate", candidate_seconds=1., states=[
            dict(snapshot=snapshot, state_id="bad", seconds=1.)])[-1]
        self.assertEqual(row["failure_reason"], "NATIVE_ERROR")
        rows = self.request(mode="collect", seconds=0, remaining_sizes=[4], per_r=2)
        self.assertEqual([row["status"] for row in rows], ["TIME_LIMIT"])
        rows = self.request(mode="collect", seconds=1, search_seconds=0, remaining_sizes=[4], per_r=2)
        self.assertEqual([row["status"] for row in rows], ["TIME_LIMIT"])

    def test_contained_worker_timeout_stops_process_tree(self):
        import psutil

        code = """import json, os, subprocess, sys, time
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
print(json.dumps({"event": "started", "parent": os.getpid(), "descendant": child.pid}), flush=True)
sys.stdout.write('{"interrupted":')
sys.stdout.flush()
time.sleep(60)
"""
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            with archive.Budget(out / "budget.json", 30.) as budget:
                now = [budget.clock()]
                budget.clock = lambda: now[0]
                worker = data.shared.Process([sys.executable, "-c", code], out / "worker",
                    None, .35, "CONTROLLER_TIMEOUT", budget, 1024 ** 3)
                try:
                    synchronize_by = time.monotonic() + 10
                    while time.monotonic() < synchronize_by:
                        if worker.output.read_bytes().endswith(b'{"interrupted":'):
                            break
                        self.assertIsNone(worker.child.poll(), worker.error.read_text())
                        time.sleep(.01)
                    else:
                        self.fail("Worker never flushed the startup event and partial record")
                    started, = data.shared.read_events(worker.output)
                    self.assertEqual(started["event"], "started")
                    parent = psutil.Process(started["parent"])
                    descendant = psutil.Process(started["descendant"])
                    self.assertEqual(descendant.ppid(), parent.pid)
                    now[0] = worker.deadline
                    outcome = worker.poll()
                    self.assertEqual(outcome.reason, "CONTROLLER_TIMEOUT")
                    self.assertEqual(outcome.events, [started])
                    self.assertIsNone(worker.child)
                    for process in (parent, descendant):
                        stopped_by = time.monotonic() + 5
                        while process.is_running() and time.monotonic() < stopped_by:
                            try:
                                if process.status() == psutil.STATUS_ZOMBIE:
                                    break
                            except psutil.NoSuchProcess:
                                break
                            time.sleep(.01)
                        else:
                            self.assertFalse(process.is_running(), f"PID {process.pid} survived termination")
                finally:
                    worker.stop()

    def test_cli_snapshot_queue_resume_and_report(self):
        catalog = dict(self.parent, family="Catanzaro", split="train")
        with tempfile.TemporaryDirectory() as tmp, patch.object(data, "PE_ROOT", Path(tmp)), \
                patch.object(data, "parent_catalog", return_value=([catalog], {})), redirect_stdout(io.StringIO()):
            out = Path(tmp) / "campaign"
            common = ["--output-dir", str(out), "--worker", str(self.binary), "--workers", "1"]
            self.assertEqual(runner.main(["dry-run", *common]), 0)
            self.assertFalse(out.exists())
            self.assertEqual(runner.main(["pilot", *common, "--global-wall-cap", "20", "--original-sizes", "10",
                                         "--remaining-sizes", "3,4", "--per-r", "2", "--stop-after", "2"]), 0)
            store = archive.Store(out)
            self.assertEqual((len(store.snapshots), len(store.complete_keys)), (4, 2))
            first_budget = data.a1.read(out / "budget.json")["charged_s"]
            self.assertEqual(runner.main(["resume", *common, "--stop-after", "2"]), 0)
            resumed = archive.Store(out)
            self.assertEqual((len(resumed.snapshots), len(resumed.complete_keys)), (4, 4))
            self.assertLess(first_budget, data.a1.read(out / "budget.json")["charged_s"])
            with (out / archive.COMPLETE).open("ab") as stream:
                stream.write(b"uncommitted")
            self.assertEqual(runner.main(["report", *common]), 0)
            self.assertEqual(data.a1.read(out / "summary.json")["completed"], 4)

    def test_cli_vector_censors_are_never_completed(self):
        catalog = dict(self.parent, family="Catanzaro", split="train")
        with tempfile.TemporaryDirectory() as tmp, patch.object(data, "PE_ROOT", Path(tmp)), \
                patch.object(data, "parent_catalog", return_value=([catalog], {})), redirect_stdout(io.StringIO()):
            out = Path(tmp) / "campaign"
            self.assertEqual(runner.main(["smoke", "--output-dir", str(out), "--worker", str(self.binary),
                "--workers", "1", "--stop-after", "2", "--per-r", "2", "--remaining-sizes", "4",
                "--cap-by-r", "4=0.000001"]), 0)
            store = archive.Store(out)
            self.assertFalse(store.complete_keys)
            self.assertEqual(len(store.records[archive.CENSORED]), 2)
            self.assertTrue(all(row["failure_reason"] == "VECTOR_TIME_LIMIT"
                                for row in store.records[archive.CENSORED]))

    def test_cli_requeues_an_unstarted_batch_tail(self):
        catalog = dict(self.parent, family="Catanzaro", split="train")
        process = data.shared.Process
        batch_sizes = []

        def start(command, directory, request, *limits):
            if request["mode"] == "evaluate":
                batch_sizes.append(len(request["states"]))
                if len(batch_sizes) == 1:
                    request = dict(request, states=request["states"][:1])
            return process(command, directory, request, *limits)

        with tempfile.TemporaryDirectory() as tmp, patch.object(data, "PE_ROOT", Path(tmp)), \
                patch.object(data, "parent_catalog", return_value=([catalog], {})), \
                patch.object(data.shared, "Process", side_effect=start), redirect_stdout(io.StringIO()):
            out = Path(tmp) / "campaign"
            self.assertEqual(runner.main(["smoke", "--output-dir", str(out), "--worker", str(self.binary),
                "--workers", "1", "--stop-after", "2", "--per-r", "2", "--remaining-sizes", "4"]), 0)
            self.assertEqual(batch_sizes, [2, 1])
            store = archive.Store(out)
            self.assertEqual(len(store.complete_keys), 2)
            self.assertEqual(dict(store.attempts), dict.fromkeys(store.complete_keys, 1))

    def test_global_deadline_is_the_outer_worker_cutoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            with archive.Budget(out / "budget.json", 1.5) as budget:
                worker = data.shared.Process([sys.executable, "-c", "import time; time.sleep(20)"],
                    out / "worker", None, 10., "CANDIDATE_CONTROLLER_TIMEOUT", budget, 1024 ** 3)
                while (outcome := worker.poll()) is None:
                    time.sleep(.01)
                self.assertEqual(outcome.reason, "GLOBAL_DEADLINE")
                self.assertIsNone(worker.child)
            self.assertLessEqual(data.a1.read(out / "budget.json")["charged_s"], 1.5)


if __name__ == "__main__":
    unittest.main()
