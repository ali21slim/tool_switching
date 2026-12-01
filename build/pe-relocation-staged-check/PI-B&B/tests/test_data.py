"""Canonical validation, provenance checks, full-dataset and CLI contracts."""
from contextlib import redirect_stdout
import csv
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_benchmarks as fetch
import prepare_benchmarks as prepare


class CanonicalTests(unittest.TestCase):
    def test_round_trip(self):
        instance = (3, 4, 2, [[1, 0, 0, 1], [0, 0, 0, 0], [0, 1, 1, 0]])
        data = prepare.canonical_bytes(*instance)
        self.assertEqual(prepare.read_canonical(data), instance)
        self.assertEqual(data, prepare.canonical_bytes(*prepare.read_canonical(data)))

    def test_malformed(self):
        for data in [b"SSP1\n1 2 1\n1\n", b"SSP1\n1 2 1\n2 0\n", b"SSP1\n1 2 3\n0 0\n",
                     b"SSP1\n1 2 1\n1 1\n", b"SSP1\n2 2 1\n0 0\n", b"SSP1\n1 2 1\n0 0\nextra\n",
                     b"SSP1\n1 2 1\n0 0\n\n", b"SSP1\n1 2 1\n0_0 0\n", b"SSP1\n0 2 1\n"]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                prepare.read_canonical(data)

    def test_raw_orientation_and_headers(self):
        expected = (2, 3, 2, [[1, 0, 1], [0, 1, 0]])
        rows = b"1 0\n0 1\n1 0\n"
        self.assertEqual(prepare.parse_raw(b"2 3 2\n" + rows, "Yanasse"), expected)
        for family in ("Crama", "Catanzaro", "Mecler"):
            self.assertEqual(prepare.parse_raw(b"2\n3\n2\n" + rows, family), expected)
        with self.assertRaises(ValueError):
            prepare.parse_raw(b"2 3 2\n1 0 1\n0 1 0\n", "Yanasse")

    def test_duplicate_content_split(self):
        data = prepare.canonical_bytes(1, 2, 1, [[1, 0]])
        with tempfile.TemporaryDirectory() as directory:
            left, right = Path(directory) / "left.ssp", Path(directory) / "right.ssp"
            left.write_bytes(data)
            right.write_bytes(data)
            self.assertEqual(prepare.split_for_hash(prepare.sha256(left.read_bytes())),
                             prepare.split_for_hash(prepare.sha256(right.read_bytes())))
        for bucket in range(10):
            expected = "train" if bucket <= 6 else "validation" if bucket == 7 else "test"
            self.assertEqual(prepare.split_for_hash(f"{bucket:016x}" + "0" * 48), expected)

    def test_collisions_and_paths(self):
        record = dict(instance_id="Crama__a", normalized_path="data/normalized/Crama/a.ssp", source_relative_path="data/raw/a")
        with self.assertRaisesRegex(ValueError, "collision"):
            prepare.unique_records([record, record.copy()])
        for path in ["../escape", "/absolute", "data\\file", "data/../file"]:
            with self.assertRaises(ValueError):
                prepare.checked_path(path)


class AcquisitionTests(unittest.TestCase):
    def test_checkout_integrity(self):
        with tempfile.TemporaryDirectory() as directory:
            checkout = Path(directory)
            (checkout / ".git").mkdir()
            for family in fetch.FAMILIES:
                (checkout / "Instances" / family).mkdir(parents=True)
            lock = {"commit": "a" * 40}
            for origin, commit, dirty, should_pass in [
                    (fetch.UPSTREAM, "a" * 40, "", True),
                    ("wrong", "a" * 40, "", False),
                    (fetch.UPSTREAM, "b" * 40, "", False),
                    (fetch.UPSTREAM, "a" * 40, " M Instances/Crama/a", False),
                    (fetch.UPSTREAM, "a" * 40, "D  Instances/Crama/a", False),
                    (fetch.UPSTREAM, "a" * 40, "M  Instances/Crama/a", False),
                    (fetch.UPSTREAM, "a" * 40, "?? Instances/Crama/new", False),
                    (fetch.UPSTREAM, "a" * 40, "!! Instances/Crama/ignored", False)]:
                def fake_git(*args, cwd=None):
                    if args[:2] == ("rev-parse", "--show-toplevel"):
                        return checkout.as_posix()
                    if args[0] == "remote":
                        return origin
                    if args[0] == "rev-parse":
                        return commit
                    self.assertEqual(args[-1], "Instances/")
                    self.assertIn("--untracked-files=all", args)
                    self.assertIn("--ignored", args)
                    return dirty
                with self.subTest(origin=origin, commit=commit, dirty=dirty), \
                        patch.object(fetch, "CHECKOUT", checkout), patch.object(fetch, "git", side_effect=fake_git):
                    if should_pass:
                        self.assertEqual(fetch.verify_checkout(lock), lock["commit"])
                    else:
                        with self.assertRaises(RuntimeError):
                            fetch.verify_checkout(lock)

    def test_locked_restore(self):
        with tempfile.TemporaryDirectory() as directory:
            checkout = Path(directory) / "raw"
            lock_path = Path(directory) / "source.lock.json"
            lock = {"upstream_url": fetch.UPSTREAM, "commit": "a" * 40, "retrieved_utc": "2026-10-30T00:00:00+00:00"}
            lock_path.write_text(json.dumps(lock))
            calls = []
            def fake_git(*args, cwd=None):
                calls.append(args)
                if args[0] == "clone":
                    for family in fetch.FAMILIES:
                        (checkout / "Instances" / family).mkdir(parents=True)
                return ""
            with patch.object(fetch, "CHECKOUT", checkout), patch.object(fetch, "LOCK", lock_path), \
                    patch.object(fetch, "git", side_effect=fake_git), patch.object(fetch, "verify_checkout", return_value=lock["commit"]), \
                    redirect_stdout(io.StringIO()):
                fetch.fetch()
                fetch.fetch()
            self.assertEqual(calls, [("clone", "--depth", "1", fetch.UPSTREAM, str(checkout)),
                                     ("fetch", "--depth", "1", "origin", lock["commit"]),
                                     ("checkout", "--detach", lock["commit"])])
            self.assertEqual(json.loads(lock_path.read_text()), lock)


@unittest.skipUnless(fetch.LOCK.exists() and fetch.CHECKOUT.exists(), "full benchmark acquisition required")
class FullDatasetTests(unittest.TestCase):
    def test_coverage_hashes_and_double_rerun(self):
        def snapshot():
            files = [fetch.LOCK, prepare.CATALOG]
            files += [p for p in (ROOT / "data/normalized").rglob("*") if p.is_file()]
            files += [p for p in (fetch.CHECKOUT / "Instances").rglob("*") if p.is_file()]
            return {p.relative_to(ROOT).as_posix(): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns) for p in files}
        before = snapshot()
        for _ in range(2):
            for script in ("fetch_benchmarks.py", "prepare_benchmarks.py", "audit_benchmarks.py"):
                result = subprocess.run([sys.executable, str(ROOT / "scripts" / script)], cwd=ROOT,
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(snapshot(), before, "rerun changed dataset contents or timestamps")
        with prepare.CATALOG.open(newline="", encoding="utf-8") as stream:
            records = list(csv.DictReader(stream))
        self.assertEqual({r["source_relative_path"] for r in records},
                         {p.relative_to(ROOT).as_posix() for _, p in prepare.source_files()})


SOLVER = ROOT / "build" / ("ssp_solver.exe" if sys.platform == "win32" else "ssp_solver")


@unittest.skipUnless(SOLVER.is_file(), "build ssp_solver first")
class CliTests(unittest.TestCase):
    def test_json_and_errors(self):
        for policy in ("baseline", "tsb", "mlsb"):
            result = subprocess.run([str(SOLVER), "--instance", "tests/fixtures/repeated_tools.ssp", "--policy", policy],
                                    cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(result.stdout)
            self.assertEqual(list(data), ["instance", "policy", "status", "objective", "permutation", "search_nodes",
                                          "search_leaves", "bound_prunes", "expert_probe_nodes", "branch_decisions", "elapsed_ms"])
            self.assertEqual((data["status"], data["objective"]), ("OPTIMAL", 1))
        for args in [["--instance", "tests/fixtures/invalid_capacity.ssp"], ["--instance", "missing.ssp"],
                     ["--policy", "unknown"], ["--time-limit-s", "nan"], ["--time-limit-s", "1junk"],
                     ["--node-limit", "-1"], ["--node-limit", "18446744073709551616"], []]:
            result = subprocess.run([str(SOLVER), *args], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(result.returncode, 4)
            self.assertEqual(json.loads(result.stdout)["status"], "INVALID_INPUT")


if __name__ == "__main__":
    unittest.main()
