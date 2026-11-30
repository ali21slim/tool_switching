"""Real process-tree memory pressure and hard-watchdog regressions."""
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from campaign_resources import AdmissionError, CampaignMemory
from run_pi_depth1_targeted_11_13 import Budget, Process, read_events

MIB = 1024**2


class ResourceTests(unittest.TestCase):
    def test_two_workers_under_controller_memory_pressure(self):
        started = [0.]
        budget = Budget(started[0], 25., lambda: started[0])
        controller_rss = psutil.Process().memory_info().rss
        budget.campaign_memory = CampaignMemory(controller_rss + 140 * MIB, workers=2)
        code = (
            "import time; payload=bytearray(24*1024*1024); "
            "print('{\"event\":\"ready\"}', flush=True); time.sleep(60)"
        )
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            workers = []
            try:
                for index in range(2):
                    workers.append(Process([sys.executable, "-c", code], root / str(index), None,
                                           10., "TIME_LIMIT", budget, 56 * MIB))
                pids = [psutil.Process(worker.child.pid) for worker in workers]
                with self.assertRaisesRegex(AdmissionError, "CAMPAIGN_MEMORY_ADMISSION"):
                    Process([sys.executable, "-c", code], root / "denied", None, 10.,
                            "TIME_LIMIT", budget, 56 * MIB)
                due = time.monotonic() + 10.
                while not all(read_events(worker.output) for worker in workers):
                    self.assertLess(time.monotonic(), due, "Workers failed to allocate their payloads")
                    self.assertTrue(all(worker.child.poll() is None for worker in workers))
                    time.sleep(.01)
                # Simulate growth after admission in the real controller process.
                pressure = bytearray(112 * MIB)
                for index in range(0, len(pressure), 4096):
                    pressure[index] = 1
                for worker in workers:
                    result = worker.poll()
                    self.assertEqual(result.reason, "AGGREGATE_MEMORY_LIMIT")
                    self.assertEqual(result.events, [{"event": "ready"}])
                    self.assertIsNone(worker.child)
                self.assertGreater(budget.campaign_memory.peak, budget.campaign_memory.limit)
                self.assertFalse(any(process.is_running() for process in pids))
                self.assertFalse(budget.campaign_memory.active)
            finally:
                for worker in workers:
                    worker.stop()

    def test_deadline_before_first_event(self):
        now = [0.]
        budget = Budget(now[0], 25., lambda: now[0])
        with tempfile.TemporaryDirectory() as folder:
            gate = str(Path(folder) / "never-released")
            code = ("from pathlib import Path; import sys,time\n"
                    "while not Path(sys.argv[1]).exists(): time.sleep(.01)\n"
                    "print('{}', flush=True)")
            process = Process([sys.executable, "-c", code, gate], Path(folder) / "run",
                              None, .35, "WORKER_DEADLINE", budget, 128 * MIB)
            try:
                now[0] = process.deadline
                result = process.poll()
                self.assertEqual(result.reason, "WORKER_DEADLINE")
                self.assertEqual(result.events, [])
            finally:
                process.stop()

    @unittest.skipUnless(sys.platform.startswith("linux") and os.environ.get("SSP_REMEDIATION_PAPER"),
                         "requires Linux FIFO support and a fresh paper worker")
    def test_watchdog_terminates_native_model_open(self):
        now = [0.]
        budget = Budget(now[0], 25., lambda: now[0])
        binary = os.environ["SSP_REMEDIATION_PAPER"]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            instance = root / "tiny.ssp"
            instance.write_text("SSP1\n2 2 1\n1 0\n0 1\n", encoding="ascii")
            fifo = root / "model.pipe"
            os.mkfifo(fifo)
            common = {"mode": "paper_pi", "instance": str(instance)}
            baseline = Process([binary], root / "published", common, 1., "MODEL_WATCHDOG",
                               budget, 256 * MIB)
            try:
                until = time.monotonic() + 10.
                while (finished := baseline.poll()) is None:
                    self.assertLess(time.monotonic(), until)
                    time.sleep(.01)
                self.assertTrue(finished.final["global_optimality_proven"])
            finally:
                baseline.stop()
            request = dict(common, branching_policy="svmrank", model_path=str(fifo))
            learned = Process([binary], root / "learned", request, 1., "MODEL_WATCHDOG",
                              budget, 256 * MIB)
            try:
                pid = learned.child.pid
                until = time.monotonic() + 10.
                while "wait_for_partner" not in Path(f"/proc/{pid}/wchan").read_text():
                    self.assertLess(time.monotonic(), until, "Native worker did not block in model open")
                    self.assertIsNone(learned.child.poll())
                    time.sleep(.01)
                self.assertEqual(learned.deadline, baseline.deadline)
                now[0] = learned.deadline
                finished = learned.poll()
                self.assertEqual(finished.reason, "MODEL_WATCHDOG")
                self.assertFalse(finished.final.get("global_optimality_proven", False))
                self.assertFalse(psutil.pid_exists(pid))
            finally:
                learned.stop()
