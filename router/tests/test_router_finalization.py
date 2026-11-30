"""Campaign CLI and Windows-safe startup/resume tests with no benchmark dispatch."""

from contextlib import ExitStack, redirect_stderr
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_router_e11 import example
import paired_journal as journal
import router_readiness_collection as collection
import run_router_readiness as runner


class FinalizationTests(unittest.TestCase):
    def test_hash_mismatch_is_rejected_before_repairing_other_streams(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            store = journal.Journal(directory, new_limit=30., request={})
            store.commit(records={journal.PRE: [{"value": 1}], journal.CUTS: [{"value": 2}]})
            preprocess = directory / journal.PRE
            tail = preprocess.read_bytes() + b'{"interrupted":'
            preprocess.write_bytes(tail)
            cuts = directory / journal.CUTS
            cuts.write_bytes(cuts.read_bytes().replace(b"2", b"3"))
            with self.assertRaisesRegex(ValueError, "Invalid committed journal hash"):
                journal.Journal(directory, repair=True)
            self.assertEqual(preprocess.read_bytes(), tail)

    def args(self, *argv):
        return runner.parse_args(list(argv))[1]

    def test_start_defaults_to_hgs_with_separate_output(self):
        args = self.args("start")
        self.assertEqual(args.output_dir, runner.ENRICHED_OUTPUT)
        self.assertEqual(runner.settings(args)[0]["variant"], runner.base.router.VARIANT)
        diagnostic = self.args("start", "--pipeline-variant", runner.base.router.DIAGNOSTIC_VARIANT)
        self.assertEqual(diagnostic.output_dir, runner.DIAGNOSTIC_OUTPUT)
        self.assertEqual(runner.settings(diagnostic)[0]["variant"], runner.base.router.DIAGNOSTIC_VARIANT)

    def test_hours_and_reserve(self):
        for value, seconds in ((1, 3600), (3.5, 12600), (15, 54000), (24, 86400), (.20, 720)):
            _, limit, reserve, _ = runner.settings(self.args("start", "--max-wall-hours", str(value)))
            self.assertEqual(limit, seconds)
            self.assertEqual(reserve, min(120., .05 * seconds))
        for value in ("0", "-1", "nan", "inf"):
            with self.subTest(value=value), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.args("start", "--max-wall-hours", value)
        start = runner.settings(self.args("start", "--max-wall-hours", "1"))[0]
        saved = SimpleNamespace(state={"request": start, "budget": {"limit_seconds": 3600.}})
        self.assertEqual(runner.settings(self.args("resume", "--max-wall-hours", "3.5"), saved)[1:], (16200., 120., 12600.))

    def test_dry_run_checks_destination_without_creating_it(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "new" / "campaign"
            spec = dict(pipeline_variant=runner.base.router.DIAGNOSTIC_VARIANT, worker_sha256="fixture",
                        compile_mode="Release", workers=1, paired_caps_seconds=[10., 30., 120.], eligible_count=1,
                        split_file="split", registry_evidence={})
            plan = [dict(instance_id="a", status="SELECTABLE", preprocess_priority=1)]
            args = self.args("start", "--output-dir", str(path), "--dry-run", "--max-wall-hours", "15")
            def configuration(_request, _worker, budget, _frozen):
                budget.check()
                return {}, plan, spec, {}
            with patch.object(runner.generation_build, "ensure_worker", return_value=Path("fixture")), \
                    patch.object(runner, "configuration", side_effect=configuration), \
                    patch.object(runner, "collect", side_effect=AssertionError("Dry run dispatched work")):
                result = runner.campaign(args)
            self.assertEqual(result["native_searches"], 0)
            self.assertEqual(result["shutdown_reserve_seconds"], 120.)
            self.assertEqual(result["first_preprocess"], ["a"])
            self.assertEqual(list(Path(tmp).iterdir()), [])
            path.mkdir(parents=True)
            (path / journal.LEDGER).touch()
            with self.assertRaisesRegex(ValueError, "outside existing"):
                runner.destination(path / "nested", "start")
            with self.assertRaisesRegex(ValueError, "new campaign"):
                runner.destination(path, "start")

    def test_resume_rejects_changed_config_without_repairing_or_extending_archive(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "campaign"
            path.mkdir()
            request, limit, _, _ = runner.settings(self.args("start"))
            store = journal.Journal(path, new_limit=limit, request=request)
            store.commit({"config": {"fixture": True}})
            tail = path / journal.ARMS
            tail.write_bytes(b'{"incomplete":')
            ledger = store.path.read_bytes()
            args = self.args("resume", "--output-dir", str(path), "--max-wall-hours", "1")
            with patch.object(runner.generation_build, "ensure_worker", return_value=Path("fixture")), \
                    patch.object(runner.base.router.balanced, "active_campaigns", return_value=[]), \
                    patch.object(runner, "configuration", side_effect=ValueError("Frozen input changed")):
                with self.assertRaisesRegex(ValueError, "Frozen input changed"):
                    runner.campaign(args)
            self.assertEqual(store.path.read_bytes(), ledger)
            self.assertEqual(tail.read_bytes(), b'{"incomplete":')

    def test_invalid_complete_line_is_not_watchdog_censoring(self):
        cbb = runner.base.router
        with TemporaryDirectory() as tmp:
            output = Path(tmp) / "result.jsonl"
            fake = SimpleNamespace(child=SimpleNamespace(returncode=137), exited_before_watchdog=None,
                                   deadline=10., begun=0., memory_bytes=100, peak_tree_rss_bytes=0,
                                   memory=SimpleNamespace(peak=0), error=Path(tmp) / "stderr", output=output,
                                   stop=lambda: None, poll=lambda: SimpleNamespace(reason="TIME_LIMIT", wall=10.,
                                                                                    events=[]))
            budget = SimpleNamespace(check=lambda: None, left=lambda: 10.)
            with patch.object(cbb.targeted, "Process", return_value=fake):
                output.write_bytes(b"bad-white-space\n")
                result, _ = cbb.native_call(None, budget, {"mode": "solve"}, cap=10., memory_bytes=100)
                self.assertEqual(result["termination_reason"], "INVALID_NATIVE_JSONL")
                output.write_bytes(b'{"partial":')
                result, _ = cbb.native_call(None, budget, {"mode": "solve"}, cap=10., memory_bytes=100)
                self.assertEqual(result["status"], "TIME_LIMIT")

    def test_resume_replays_only_missing_arm_and_keeps_completed_pair(self):
        pre, _, observations, spec = example()
        variant = runner.base.router.DIAGNOSTIC_VARIANT
        plan = [dict(instance_id=name, family="fixture", n_jobs=5, status="SELECTABLE", split="train",
                     fingerprint=name, preprocess_priority=i)
                for i, name in enumerate(("already_proved", "first", "second"), 1)]
        spec.update(paired_caps_seconds=[1., 3., 12.], pipeline_variant=variant, solver_commit="fixture",
                    compile_mode="Release", campaign_format=3, available_families=1, available_bands=1,
                    eligible_count=len(plan), preprocess_cap_seconds=.2)
        prepared = []
        launched = []

        def fake_pre(_worker, original, _budget, _spec, attempt):
            name = original["instance_id"]
            prepared.append(name)
            status = "PREPROCESS_PROVEN" if name == "already_proved" else "ROUTE_ELIGIBLE"
            return attempt, dict(pre["snapshot"], variant=variant, status=status), {}, .1

        def fake_arm(_worker, original, _budget, _spec, _row, arm, cap):
            self.assertEqual(cap, 1.)
            name = original["instance_id"]
            launched.append((name, arm))
            return dict(observations[arm])

        with TemporaryDirectory() as tmp, ExitStack() as stack:
            path = Path(tmp) / "campaign"
            mocks = ((runner, "ENTRY", time.perf_counter()), (runner.generation_build, "ensure_worker", lambda *args: Path("fixture")),
                     (runner.base.router.balanced, "active_campaigns", lambda: []),
                     (runner, "configuration", lambda *args: ({}, plan, spec, {})),
                     (runner.base.router, "pick_training", lambda _, name: {"instance_id": name}),
                     (collection, "preprocessing", fake_pre), (collection, "exact_arm", fake_arm))
            for obj, attribute, value in mocks:
                stack.enter_context(patch.object(obj, attribute, value))
            def interrupt(*args):
                if args[1]["instance_id"] == "second" and args[5] == "PE":
                    raise KeyboardInterrupt
                return fake_arm(*args)
            with patch.object(collection, "exact_arm", interrupt), self.assertRaises(KeyboardInterrupt):
                runner.campaign(self.args("start", "--output-dir", str(path), "--caps", "1", "3", "12"))
            stopped = journal.Journal(path)
            self.assertEqual(len(stopped.rows[journal.PAIRS]), 1)
            self.assertEqual(len(stopped.rows[journal.ARMS]), 3)
            prior_pair = stopped.rows[journal.PAIRS][0]
            with (path / journal.ARMS).open("ab") as stream:
                stream.write(b'{"uncommitted"')
            result = runner.campaign(self.args("resume", "--output-dir", str(path), "--max-wall-hours", "1"))
            resumed = journal.Journal(path)
            self.assertEqual(result["stop_reason"], "SOURCE_EXHAUSTED")
            self.assertEqual(resumed.rows[journal.PAIRS][0], prior_pair)
            self.assertEqual(len(resumed.rows[journal.PAIRS]), 2)
            self.assertEqual(prepared, ["already_proved", "first", "second"])
            self.assertEqual(launched, [("first", "PE"), ("first", "PI"), ("second", "PI"), ("second", "PE")])
            self.assertTrue(any(row["event"] == "INTERRUPTED_BEFORE_COMMIT" for row in resumed.rows[journal.CUTS]))
            self.assertEqual(runner.campaign(self.args("status", "--output-dir", str(path)))["finalized_pairs"], 2)


if __name__ == "__main__":
    unittest.main()
