import unittest
from unittest.mock import patch

from analysis import verify_test_gate
from evaluate import MEMORY, measured_stage
from timing_safety import timing_fault


class TestGate(unittest.TestCase):
    def test_accepts_status_with_pinned_thresholds(self):
        verify_test_gate({"status": "pass", "thresholds_sha256": "actual"}, "actual")

    def test_rejects_missing_failed_legacy_or_mismatched_gate(self):
        for gate in ({}, {"status": "fail", "thresholds_sha256": "actual"},
                     {"test_readiness": "pass", "thresholds_sha256": "actual"},
                     {"status": "pass", "thresholds_sha256": "stale"}):
            with self.subTest(gate=gate), self.assertRaises(ValueError):
                verify_test_gate(gate, "actual")


class TestTiming(unittest.TestCase):
    def test_normal_watchdog_grace(self):
        self.assertIsNone(timing_fault({"wall_seconds": 60.03, "process_cap": 60., "awake_seconds": 60.02}))

    def test_timeout_overrun_is_invalid(self):
        self.assertEqual(timing_fault({"wall_seconds": 300., "process_cap": 60.}),
                         "watchdog_elapsed_above_cap")

    def test_sleep_detected_below_cap(self):
        self.assertEqual(timing_fault({"wall_seconds": 50., "process_cap": 60., "awake_seconds": 5.}),
                         "wall_clock_exceeded_awake_clock")

    @patch("evaluate.freeze")
    @patch("evaluate.final_result", return_value={"status": "TIME_LIMIT"})
    @patch("evaluate.stage", side_effect=[
        ([], {"wall_seconds": 360., "process_cap": 60., "memory_bytes": MEMORY, "raw_dir": "first"}),
        ([], {"wall_seconds": 60., "process_cap": 60., "memory_bytes": MEMORY, "raw_dir": "second"}),
    ])
    @patch("evaluate.awake_seconds", side_effect=[0., 40., 40., 100.])
    def test_invalid_timing_is_archived_before_retry(self, clock, stage, final_result, archive):
        result, diagnostics = measured_stage({}, "unused", 60.)
        self.assertEqual(result["status"], "TIME_LIMIT")
        self.assertEqual(diagnostics["raw_dir"], "second")
        self.assertEqual(stage.call_count, 2)
        final_result.assert_called_once()
        archive.assert_called_once()
        self.assertEqual(archive.call_args.args[1]["diagnostics"]["raw_dir"], "first")

    @patch("evaluate.freeze")
    @patch("evaluate.final_result")
    @patch("evaluate.stage")
    @patch("evaluate.awake_seconds", return_value=0.)
    def test_no_qualified_attempt_stops_the_arm(self, clock, stage, final_result, archive):
        stage.side_effect = [
            ([], {"wall_seconds": 70., "process_cap": 60., "raw_dir": f"invalid-{index}"})
            for index in range(3)
        ]
        with self.assertRaisesRegex(RuntimeError, "No qualified timing after 3 attempts"):
            measured_stage({}, "unused", 60.)
        self.assertEqual(archive.call_count, 3)
        final_result.assert_not_called()
