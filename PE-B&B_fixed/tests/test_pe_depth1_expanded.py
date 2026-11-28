"""Expanded PE campaign contract with an isolated four-job native fixture."""
from collections import Counter, defaultdict
from contextlib import redirect_stdout, redirect_stderr
from copy import deepcopy
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("pe_expanded_cli", ROOT / "PE-B&B/scripts/run_pe_depth1_expanded.py")
cli = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cli)

import pe_depth1_data as data
import pe_expanded_campaign as campaign
from pe_expanded_sources import partition, roster
from pe_depth1_store import Budget, writer
import run_pe_e11 as audit


class EnrollmentAndScheduling(unittest.TestCase):
    def test_second_order_statistic_includes_ties(self):
        def labels(costs):
            return campaign.label_fields(dict(candidates=[dict(Q_PE=cost) for cost in costs]))

        self.assertIsNone(labels([5])["second_best_cost"])
        result = labels([10, 5, 5, 6])
        self.assertEqual((result["minimum_cost"], result["second_best_cost"], result["teacher_gain"]), (5, 5, .5))
        self.assertFalse(result["baseline_agreement"])

    def test_frozen_split_precedence_reservations_and_transitive_aliases(self):
        groups = dict(train={"train", "x"}, duplicate={"train", "duplicate"}, transitive={"x", "y"},
                      test={"test"}, unsafe={"train2", "test"}, reserve={"held", "held_alias"},
                      cross_size={"cross_size"}, val={"val"})
        catalog = {key: dict(original_instance_id=key, hashes={sha for sha, ids in groups.items() if key in ids},
            fingerprint=key, family="Fixture", n=13, catalog_split="test")
            for key in set().union(*groups.values())}
        folds = dict(train="train", duplicate="train", train2="train", test="test",
                     held="train", cross_size="train", val="validation")
        exclusions = {"reserved@manifest": {"held_alias"}, "cross_size@cohort": {"cross_size"}}
        enrolled, census = partition(catalog, groups, folds, exclusions, "train", "split.csv")
        self.assertEqual([row["parent_id"] for row in enrolled], ["duplicate"])
        self.assertEqual(enrolled[0]["aliases"], ["duplicate", "train", "x", "y"])
        reasons = {row["original_instance_id"]: row["reason"] for row in census}
        self.assertIn("cross_split_alias", reasons["train2"])
        self.assertIn("reserved@manifest", reasons["held"])
        self.assertIn("cross_size@cohort", reasons["cross_size"])
        self.assertEqual([row["parent_id"] for row in partition(
            catalog, groups, folds, exclusions, "validation", "split.csv")[0]], ["val"])

    def test_weighted_first_pass_then_equal_and_restored_cursor(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = campaign.CampaignStore(Path(tmp), recover=True)
            parents = [dict(parent_id=key, n=13) for key in ("a", "b", "c")]
            quota, caps = cli.configuration(cli.parse(["--max-wall-hours", "15"]), parents)
            scheduler = campaign.Scheduler(parents, store, quota, caps)
            selections = [scheduler.pick(set()) for _ in campaign.DEPTHS]
            self.assertEqual(Counter(item[1] for item in selections),
                             Counter({r: 2 if r >= 10 else 1 for r in range(4, 14)}))
            self.assertEqual([item[0]["parent_id"] for item in selections if item[1] == 10], ["a", "b"])
            store.scheduler = selections[5][-1]
            restored = campaign.Scheduler(parents, store, quota, caps)
            self.assertEqual(restored.pick(set())[:2], selections[6][:2])
            for parent in parents:
                for r in (10, 11, 12, 13):
                    key = parent["parent_id"], r
                    store.bucket_attempts[key] = quota[r]
                    scheduler.observe(key)
            self.assertEqual([scheduler.pick(set())[1] for _ in range(10)], list(range(4, 14)))
            store.bucket_complete["a", 4] = quota[4]
            self.assertIsNone(scheduler.action(("a", 4)))
            store.collections["b", 4] = dict(collection=dict(status="PROVEN"))
            self.assertIsNone(scheduler.action(("b", 4)))

    def test_parser_deadline_and_r14_opt_in(self):
        for hours in ("0", "-1", "nan", "inf", "1e308"):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                cli.parse(["--max-wall-hours", hours])
        for hours in ("1", "3.5", "15", "24"):
            args = cli.parse(["--max-wall-hours", hours])
            self.assertEqual(args.seconds, float(hours) * 3600)
        for flags in (["--split", "test"], ["--include-r14-plus"],
                      ["--trajectory-source", "cbb_without_hgs"]):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                cli.parse(["--max-wall-hours", "1", *flags])
        args = cli.parse(["--max-wall-hours", "1", "--split", "test", "--confirm-final-test-collection"])
        self.assertIn("expanded_test", args.output_dir.name)
        base = cli.parse(["--max-wall-hours", "1"])
        self.assertNotIn(14, cli.configuration(base, [{"n": 20}])[0])
        extras = cli.parse(["--max-wall-hours", "1", "--include-r14-plus", "--quota-r14-plus", "4"])
        self.assertEqual(cli.configuration(extras, [{"n": 14}])[0][14], 4)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "budget.json"
            self.assertEqual(cli.reserve(50), 5)
            self.assertEqual(cli.reserve(3600), 120)
            budget = Budget(path, 3600, began=100., reserve=cli.reserve(3600))
            self.assertEqual((budget.work_deadline, budget.deadline), (3580., 3700.))
            budget.clock = lambda: 3580.
            with self.assertRaises(data.shared.BudgetExpired):
                budget.check()

    def test_pi_tool_discovery_precedes_path_lookup(self):
        called = []
        def prepare():
            called.append("prepare")
        def which(name, **kwargs):
            self.assertEqual(called, ["prepare"])
            return f"found/{name}"
        with patch.object(cli.a1, "tools_env", side_effect=prepare), patch.object(cli.shutil, "which", side_effect=which):
            self.assertEqual(cli.discover_tools(), ("found/cmake", "found/g++"))

    def test_invocation_budget_reopens_exhausted_campaign(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "budget.json"
            data.shared.durable_save(path, dict(limit_s=100., charged_s=100., active=False))
            budget = Budget(path, 200., began=1000., reserve=20., per_invocation=True)
            self.assertEqual((budget.base, budget.limit, budget.deadline, budget.work_deadline),
                             (100., 300., 1200., 1180.))

    def test_roster_and_copy_paste_dry_run(self):
        names = lambda split: {row["fingerprint"] for row in roster(split)["parents"]}
        train, validation, test = map(names, ("train", "validation", "test"))
        self.assertTrue(train and validation and test)
        self.assertFalse(train & validation or train & test or validation & test)
        selected = roster("train")
        self.assertTrue(any(row["catalog_split"] != "train" for row in selected["parents"]))
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "empty"
            process = subprocess.run([sys.executable, str(ROOT / "PE-B&B/scripts/run_pe_depth1_expanded.py"),
                "--split", "train", "--trajectory-source", "original_order", "--max-wall-hours", "15",
                "--workers", "0", "--vector-cap-r4-9", "5", "--vector-cap-r10-13", "60",
                "--output-dir", str(out), "--dry-run"], check=True, capture_output=True, text=True, timeout=20)
            plan = json.loads(process.stdout)
            self.assertEqual(plan["enrolled"], len(train))
            self.assertEqual(plan["shutdown_reserve_s"], 120)
            self.assertFalse(out.exists())

    def test_archive_lock_and_real_replace(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            lock = out / ".campaign.lock"
            with writer(lock):
                store = campaign.CampaignStore(out, recover=True)
                unc = subprocess.run([sys.executable, "-B", "-c",
                    "import sys; sys.path.insert(0,sys.argv[1]); from pe_depth1_store import writer; "
                    "writer(__import__('pathlib').Path(sys.argv[2])).__enter__()",
                    str(cli.PE / "scripts"), str(lock)], capture_output=True, timeout=15)
                self.assertNotEqual(unc.returncode, 0)
                self.assertIn(b"lock", unc.stderr.lower())
                store.commit(**{campaign.QUARANTINE: [dict(reason="DUPLICATE_CAPTURE", state_id="test")]})
                committed = (out / campaign.QUARANTINE).stat().st_size
                with (out / campaign.QUARANTINE).open("ab") as stream:
                    stream.write(b"partial")
                restarted = campaign.CampaignStore(out, recover=True)
                self.assertEqual((out / campaign.QUARANTINE).stat().st_size, committed)
                self.assertEqual(len(restarted.records[campaign.QUARANTINE]), 1)
            with writer(lock):
                pass

    @unittest.skipUnless(shutil.which("cmake") or shutil.which("g++"), "needs a native compiler")
    def test_default_release_build_is_reused(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            args = cli.parse(["--max-wall-hours", "1"])
            with Budget(out / "budget.json", 90., reserve=5.) as budget:
                first = cli.worker_path(args, budget, out)
                self.assertTrue(first[0].is_file())
                self.assertTrue("Release" in first[1] or "-O3" in first[1])
                self.assertEqual(cli.worker_path(args, budget, out), first)


@unittest.skipUnless(os.environ.get("PE_DEPTH1_WORKER"), "set PE_DEPTH1_WORKER to the Release worker")
class SyntheticNativeCampaign(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "expanded_train_v1"
        path = self.root / "alternating.ssp"
        path.write_text("SSP1\n4 2 1\n1 0\n0 1\n1 0\n0 1\n", encoding="ascii")
        n, m, c, req = data.verified_requirements(path, data.a1.sha(path))
        self.parent = dict(parent_id="fixture", original_instance_id="fixture", split="train",
            family="Fixture", canonical_sha256=data.a1.sha(path), normalized_path=path.as_posix(),
            n=n, m=m, c=c, fingerprint=data.a1.digest(dict(n=n, m=m, c=c, requirements=req)))
        self.source = dict(parents=[self.parent], source_census=[], frozen_originals={"train": 1}, inputs={})
        self.args = ["--max-wall-hours", ".005", "--output-dir", str(self.out), "--workers", "1",
                     "--worker", os.environ["PE_DEPTH1_WORKER"]]

    def run_fixture(self, args):
        with patch.object(cli, "roster", return_value=self.source), redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main([*self.args, *args]), 0)
        return campaign.CampaignStore(self.out)

    def test_censor_retry_resume_and_audit(self):
        store = self.run_fixture(["--vector-cap-r4-9", "0.000000001"])
        self.assertFalse(store.valid)
        self.assertEqual(len(store.records[campaign.CENSORED]), 1)
        censored = store.records[campaign.CENSORED][0]
        self.assertEqual(censored["failure_reason"], "VECTOR_TIME_LIMIT")
        self.assertEqual(censored["stopped_candidate"], censored["snapshot"]["remaining"][0])
        self.assertNotIn("Q_PE", censored["candidates"][-1])
        self.assertEqual(store.collections["fixture", 4]["collection"]["status"], "PROVEN")
        self.assertFalse(self.run_fixture(["--resume", "--vector-cap-r4-9", "0.000000001"]).valid)
        store = self.run_fixture(["--resume", "--retry-censored", "--vector-cap-r4-9", "1"])
        self.assertEqual(len(store.valid), 1)
        key, row = next(iter(store.valid.items()))
        self.assertEqual(row["attempt"], 2)
        self.assertEqual(row["snapshot_sha256"], censored["snapshot_sha256"])
        self.assertEqual(row["state_key"], censored["state_key"])
        self.assertEqual([candidate["job"] for candidate in row["candidates"]], row["snapshot"]["remaining"])
        self.assertTrue(all(candidate["Q_PE"] >= 1 for candidate in row["candidates"]))
        self.assertEqual(row["minimizers"], [candidate["job"] for candidate in row["candidates"]
                                             if candidate["Q_PE"] == row["minimum_cost"]])
        self.assertNotIn("teacher_job", row)
        if len(row["minimizers"]) > 1:
            self.assertEqual(row["second_best_cost"], row["minimum_cost"])
        if os.name == "nt":
            self.assertGreater(row["native_search_cpu_cycles"], 0)
            self.assertNotEqual(row["native_search_cpu_s"], 0)
        resumed = self.run_fixture(["--vector-cap-r4-9", "1"])
        self.assertEqual(resumed.valid[key], row)
        self.assertEqual(len(resumed.records[campaign.CENSORED]), 1)
        complete, attempts, exclusions = defaultdict(list), [], []
        with patch("pe_expanded_sources.roster", return_value=self.source):
            summary = audit.read_run(self.out, None, {}, complete, attempts, exclusions,
                                     [name for name, _ in data.SCHEMA["features"]], expanded=True)
        self.assertEqual(summary["committed_complete_rows"], 1)
        self.assertEqual(summary["committed_censored_rows"], 1)
        self.assertEqual([item["reason"] for item in exclusions], ["censored"])
        self.assertEqual(complete[key][0]["payload"], campaign.payload_digest(row, row["baseline_job"]))
        report = self.root / "e11_expanded"
        with patch("pe_expanded_sources.roster", return_value=self.source), redirect_stdout(io.StringIO()), \
                patch.object(audit, "OUTPUT", audit.OUTPUT), patch.object(sys, "argv",
                ["run_pe_e11.py", "--expanded-train", str(self.out), "--output-dir", str(report)]):
            self.assertEqual(audit.main(), 0)
        union = data.a1.read(report / "training_union_manifest.json")
        self.assertEqual(union["status"], "VERIFIED_TRAINING_ONLY")
        self.assertTrue(any(item["state_id"] == key for item in union["records"]))

        stream, duplicate = store.classify(dict(row, worker_vector_wall_s=0))
        self.assertEqual((stream, duplicate["reason"]), (campaign.QUARANTINE, "DUPLICATE"))
        changed = deepcopy(row)
        changed["candidates"][0]["Q_PE"] += 1
        stream, conflict = store.classify(changed)
        self.assertEqual((stream, conflict["reason"]), (campaign.QUARANTINE, "CONFLICT"))
        store.commit(**{stream: [conflict]})
        self.assertNotIn(key, campaign.CampaignStore(self.out).valid)

    def test_recover_flushed_native_vector_without_replaying(self):
        finished = self.run_fixture(["--vector-cap-r4-9", "1"])
        row = next(iter(finished.valid.values()))
        recovered_dir = self.root / "recovery"
        recovered_dir.mkdir()
        recovered = campaign.CampaignStore(recovered_dir, recover=True)
        evaluate = row["evaluation_operation_id"]
        operations = [entry for entry in finished.records[campaign.OPERATIONS]
                      if entry["operation_id"] != evaluate or entry["event"] == "begin"]
        recovered.commit(**{campaign.OPERATIONS: operations, campaign.SNAPSHOTS: list(finished.snapshots.values())})
        target = campaign.worker_directory(recovered, evaluate)
        target.mkdir(parents=True)
        shutil.copyfile(campaign.worker_directory(finished, evaluate) / "stdout.jsonl", target / "stdout.jsonl")
        args = cli.parse(self.args)
        quotas, caps = cli.configuration(args, [self.parent])
        scheduler = campaign.Scheduler([self.parent], recovered, quotas, caps)
        with Budget(recovered_dir / "budget.json", 10.) as budget, \
                patch.object(data.shared, "Process", side_effect=AssertionError("replayed committed work")):
            status = campaign.run(recovered, scheduler, budget, args, "restart", row["solver_build"])
        self.assertEqual(status, "SOURCE_EXHAUSTED")
        self.assertEqual(recovered.records[campaign.COMPLETE], [row])
        self.assertFalse(recovered.active)


if __name__ == "__main__":
    unittest.main()
