"""Unit and saved-archive regression tests for the read-only PE E11 audit."""
from copy import deepcopy
import csv
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import run_pe_e11 as audit
from pe_e11_inputs import META, SplitPolicy, archive_files, coalesce, count_overlaps, data, decode_object, identify, records, validate_label
from pe_e11_metrics import quantities, spearman


class MetricsTests(unittest.TestCase):
    def test_integer_cutoffs_and_order_statistic(self):
        row = quantities([100, 100, 105, 110, 120, 121], 5)
        self.assertEqual((row["q_star"], row["q_pe"], row["exact_ties"]), (100, 121, 2))
        self.assertAlmostEqual(row["gain"], 21 / 121)
        self.assertEqual(row["second_gap"], 0)
        self.assertEqual([row[f"near_{p}_count"] for p in (0, 5, 10, 20)], [2, 3, 4, 5])
        self.assertTrue(row["gain_gt_10"])
        self.assertFalse(row["gain_gt_25"])
        self.assertFalse(quantities([90, 100], 1)["gain_gt_10"])

    def test_zero_one_and_unknown_baseline(self):
        row = quantities([0], 0)
        self.assertEqual(row["gain"], 0)
        self.assertTrue(row["all_equal"])
        self.assertIsNone(row["second_gap"])
        row = quantities([0, 1], 1)
        self.assertEqual(row["gain"], 1)
        self.assertEqual(row["second_gap"], 1)
        self.assertEqual(row["near_20_count"], 1)
        row = quantities([5], None)
        self.assertIsNone(row["q_pe"])
        self.assertIsNone(row["gain"])
        self.assertIsNone(row["pe_agrees"])

    def test_spearman_ties_and_sign(self):
        self.assertEqual(spearman([0, 0, 3, 4], [4, 4, 3, 0]), (-1, None))
        self.assertEqual(spearman([0, 0, 3, 4], [1, 1, 2, 3]), (1, None))
        self.assertAlmostEqual(spearman([1, 2, 2], [3, 3, 1])[0], -.5)
        self.assertEqual(spearman([1, 1, 1], [1, 2, 3]), (None, "constant_feature"))
        self.assertEqual(spearman([1, 2, 3], [0, 0, 0]), (None, "constant_cost"))
        self.assertEqual(spearman([1, 2], [3, 1]), (None, "fewer_than_three"))


class ArchiveTests(unittest.TestCase):
    def test_rejects_ambiguous_json_fields_and_nonfinite_values(self):
        for value in (b'{"Q_PE":1,"Q_PE":2}', b'{"Q_PE":NaN}', b'{"Q_PE":Infinity}', b'{"time":1e9999}'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                decode_object(value)

    def test_resume_inherits_campaign_mode(self):
        def commands(*modes):
            return {str(i): dict(command=["run_pe_depth1.py", mode]) for i, mode in enumerate(modes)}
        self.assertEqual(audit.invocation_modes(commands("smoke", "resume"), {"0": 1e-6}),
                         {"0": "forced_censor_pilot", "1": "pilot"})
        self.assertEqual(audit.invocation_modes(commands("run", "resume"), {})["1"], "production")
        self.assertEqual(audit.invocation_modes(commands("resume"), {})["0"], "unclassified")
    def test_corrupt_final_record_and_uncommitted_tail(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.jsonl"
            good, damaged, tail = b'{"x":1}\n', b'{oops}\n', b'{"x":'
            path.write_bytes(good + damaged + tail)
            original = data.a1.sha(path)
            hashes = {}
            result = list(records(archive_files(path.parent, path.name, len(good + damaged)), hashes))
            self.assertEqual(result[0][1], {"x": 1})
            self.assertEqual(result[0][0]["end_byte"], len(good))
            self.assertIsNotNone(result[1][2])
            self.assertEqual(len(result), 2)
            self.assertEqual(hashes[path]["trailing_bytes"], len(tail))
            result = list(records(archive_files(path.parent, path.name, len(good + damaged + tail)), hashes))
            self.assertIn("cuts a JSONL row", result[-1][2])
            self.assertEqual(data.a1.sha(path), original)

    def test_multipart_boundaries(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            (path / "stream.part-0001.jsonl").write_bytes(b'{"x":0}\n')
            (path / "stream.part-0002.jsonl").write_bytes(b'{"x":1}\n{"x":')
            hashes = {}
            result = list(records(archive_files(path, "stream.jsonl", 16), hashes))
            self.assertEqual([row["x"] for _, row, _ in result], [0, 1])
            self.assertEqual([loc["start_byte"] for loc, _, _ in result], [0, 0])

    def test_duplicate_key_payload_policy(self):
        a = dict(state_id="same", payload="a", source="first")
        self.assertIs(coalesce([a, dict(a, source="second")]), a)
        self.assertIsNone(coalesce([a, dict(a, payload="b")]))

    def test_balanced_union_rejects_unlisted_states_and_archive_changes(self):
        legacy, balanced = Path("legacy"), Path("balanced")
        ledger = "commit_ledger.json"
        hashes = {
            legacy / "manifest.json": {"sha256": "historical-manifest"},
            legacy / ledger: {"sha256": "historical-ledger"},
            legacy / audit.COMPLETE: {"sha256": "historical-stream"},
            balanced / ledger: {"sha256": "balanced-ledger"},
        }
        union = dict(total_unique=2, legacy=dict(
            archive_manifest_sha256="historical-manifest", ledger_sha256="historical-ledger",
            stream_sha256={audit.COMPLETE: "historical-stream"}, eligible_state_ids=["older"],
            eligible_count=1, original_count=2, excluded_by_pi_restrictions=1),
            new=dict(ledger_sha256="balanced-ledger", eligible_state_ids=["newer"]))
        keys = {legacy: {"older"}, balanced: {"newer"}}
        census = {legacy: {"committed_complete_rows": 2}}
        audit.reconcile_balanced_union(balanced, legacy, union, hashes, keys, census)
        with self.assertRaisesRegex(ValueError, "Verified states"):
            audit.reconcile_balanced_union(balanced, legacy, union, hashes,
                                           keys | {legacy: {"older", "excluded"}}, census)
        hashes[legacy / audit.COMPLETE]["sha256"] = "changed"
        with self.assertRaisesRegex(ValueError, "archive hashes"):
            audit.reconcile_balanced_union(balanced, legacy, union, hashes, keys, census)


class VectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = audit.ONLINE / "optimized_v1"
        cls.row = next(data.shared.committed(cls.directory, audit.COMPLETE))
        cls.saved = {key: cls.row[key] for key in META}
        cls.ops = {(row["event"], row["operation_id"]): row
                   for row in data.shared.committed(cls.directory, audit.OPERATIONS)}

    def check(self, row, *, stream=audit.COMPLETE, saved=None, operations=None):
        op = row["evaluation_operation_id"]
        ops = operations or self.ops
        return validate_label(row, self.saved if saved is None else saved, ops["begin", op], ops["end", op], stream)

    def test_valid_and_reconstructed_baseline(self):
        self.assertEqual(self.check(self.row), self.row["baseline_job"])
        row = dict(self.row)
        del row["baseline_job"]
        self.assertEqual(self.check(row), self.row["baseline_job"])

    def test_recovered_evaluation_end_links_to_original_attempt(self):
        op = self.row["evaluation_operation_id"]
        ops = dict(self.ops)
        ops["end", op] = dict(ops["end", op], invocation_id="recovery",
                               reason="CONTROLLER_INTERRUPTED", worker_s=None)
        self.assertEqual(self.check(self.row, operations=ops), self.row["baseline_job"])
        ops["end", op]["reason"] = "STOP_AFTER"
        with self.assertRaisesRegex(ValueError, "recovery provenance"):
            self.check(self.row, operations=ops)

    def test_one_candidate_complete_replay_fixture(self):
        row = deepcopy(self.row)
        parent, snap = row["parent"], row["snapshot"]
        full = row["candidates"][0]["final_witness"]
        snap["prefix"], snap["remaining"] = full[:-1], full[-1:]
        jobs = data.tools(data.SOURCE / parent["normalized_path"], parent["canonical_sha256"])
        c, m = parent["c"], parent["m"]
        prefix_cost, _ = data.ktns(jobs, c, m, tuple(snap["prefix"]))
        union = frozenset().union(*(jobs[j] for j in snap["prefix"]))
        active = jobs[full[-2]] | jobs[full[-1]]
        snap["prefix_objective"] = prefix_cost
        snap["parent_bound"] = prefix_cost + len(active) - min(c, len(union & active) + max(c - len(union), 0))
        row["r"], row["state_id"] = 1, data.state_id(parent, snap)
        first = full[-1]
        row["baseline_job"], row["teacher_job"], row["minimizers"] = first, first, [first]
        row["candidates"] = [dict(row["candidates"][0], job=first, Q_PE=2,
                                  features=data.features(parent, snap)[0])]
        op = row["operation_id"]
        begin = dict(self.ops["begin", op], request=dict(self.ops["begin", op]["request"], remaining_sizes=[1]))
        self.assertEqual(audit.validate_snapshot(row, parent, begin, self.ops["end", op]), "original_order")
        op = row["evaluation_operation_id"]
        begin = self.ops["begin", op]
        request_state = dict(state_id=row["state_id"], snapshot=snap, seconds=row["vector_cap_s"])
        begin = dict(begin, caps={row["state_id"]: row["vector_cap_s"]})
        self.assertEqual(validate_label(row, row, begin, self.ops["end", op], audit.COMPLETE, request_state), first)
        self.assertIsNone(quantities([2], 0)["second_gap"])

    def test_reversed_candidates_wrong_features_missing_candidate_and_wrong_baseline(self):
        for edit in (lambda row: row["candidates"].reverse(),
                     lambda row: row["candidates"].pop(),
                     lambda row: row["candidates"][0]["features"].pop(),
                     lambda row: row["candidates"][0].update(Q_PE=True),
                     lambda row: row["candidates"][0].update(Q_PE=1 << 64),
                     lambda row: row["candidates"][0].update(proof_status="TIME_LIMIT"),
                     lambda row: row.update(baseline_job=row["candidates"][1]["job"]),
                     lambda row: row.update(r=row["r"] + 1)):
            row = deepcopy(self.row)
            edit(row)
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.check(row)

    def test_wrong_snapshot_incumbent_witness(self):
        row = deepcopy(self.row)
        snap = row["snapshot"]
        witness = snap["incumbent_witness"]
        parent = row["parent"]
        jobs = data.tools(data.SOURCE / parent["normalized_path"], parent["canonical_sha256"])
        for i in range(1, len(witness)):
            alternative = list(witness)
            alternative[0], alternative[i] = alternative[i], alternative[0]
            if data.ktns(jobs, parent["c"], parent["m"], tuple(alternative))[0] != snap["incumbent_objective"]:
                break
        else:
            self.fail("Fixture needs a valid permutation with a different objective")
        snap["incumbent_witness"] = alternative
        row["state_id"] = data.state_id(parent, snap)
        op = row["operation_id"]
        with self.assertRaisesRegex(ValueError, "incumbent witness objective"):
            audit.validate_snapshot(row, parent, self.ops["begin", op], self.ops["end", op])

    def test_censored_vector_never_validates_as_complete(self):
        directory = self.directory / "pilot_censor"
        row = next(data.shared.committed(directory, audit.CENSORED))
        saved = next(item for item in data.shared.committed(directory, audit.SNAPSHOTS)
                     if item["state_id"] == row["state_id"])
        ops = {(item["event"], item["operation_id"]): item
               for item in data.shared.committed(directory, audit.OPERATIONS)}
        self.assertIsNone(self.check(row, stream=audit.CENSORED, saved=saved, operations=ops))
        with self.assertRaises(ValueError):
            self.check(row, saved=saved, operations=ops)


class SplitTests(unittest.TestCase):
    def test_real_frozen_policy_and_extension_file(self):
        policy = SplitPolicy(data.DEFAULT_SPLIT, None, None)
        pool = [key for key, row in policy.catalog.items()
                if int(row["n_jobs"]) >= 15 and row["split"] == "train"
                and not policy.aliases[key] & (policy.folds.keys() | policy.cross)]
        with tempfile.TemporaryDirectory() as folder:
            extension = Path(folder) / "approved.csv"
            for key in pool:
                fingerprint = policy.catalog[key]["fingerprint"]
                extension.write_text("original_instance_id,fingerprint,split\n"
                                     f"{key},{fingerprint},train_extension\n", encoding="utf-8")
                try:
                    extended = SplitPolicy(data.DEFAULT_SPLIT, extension.resolve(), None)
                except ValueError as exc:
                    if "Invalid or excluded train-extension assignment" not in str(exc):
                        raise
                else:
                    break
            else:
                self.fail("No eligible original in frozen catalog for the extension fixture")
            self.assertEqual(extended.approved[key], "train_extension")
            self.assertEqual(extended.folds[key], "train_extension")
            for old in policy.folds:
                self.assertEqual(extended.folds[old], policy.folds[old])
            reserved = Path(folder) / "reserved.json"
            reserved.write_text(json.dumps(dict(original_instances=[], fingerprints=[fingerprint])), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Invalid or excluded train-extension assignment"):
                SplitPolicy(data.DEFAULT_SPLIT, extension.resolve(), reserved.resolve())

    def test_frozen_explicit_and_unassigned(self):
        folds = dict(original="train", held="validation", test="test", new="train_extension")
        eligible = dict(original="train", new="train_extension")
        for original, fold in folds.items():
            self.assertEqual(identify(original, {original}, folds, eligible, set(), set()), fold)
        with self.assertRaisesRegex(ValueError, "no frozen assignment"):
            identify("unknown", {"unknown"}, folds, eligible, set(), set())
        with self.assertRaisesRegex(ValueError, "Uncertain"):
            identify("unknown", {"original"}, folds, eligible, set(), set())

    def test_content_aliases_reservation_and_cross_size(self):
        catalog = {key: {"hashes": {stratum}} for key, stratum in (
            ("t", "canonical-t"), ("alias", "canonical-t"), ("extra", "ordered-u"), ("cross", "ordered-u"))}
        by_hash = {"canonical-t": {"t", "alias"}, "ordered-u": {"extra", "cross"}}
        reserved = data.alias_closure((), {"canonical-t"}, catalog, by_hash)
        cross = data.alias_closure({"cross"}, (), catalog, by_hash)
        self.assertEqual(identify("t", {"t"}, {"t": "train"}, {"t": "train"}, reserved, cross),
                         "reserved_or_cross_size")
        self.assertEqual(identify("extra", {"extra"}, {}, {"extra": "train_extension"}, reserved, cross),
                         "reserved_or_cross_size")
        with self.assertRaisesRegex(ValueError, "Cross-split"):
            identify("t", {"t", "alias"}, {"t": "train", "alias": "test"}, {"t": "train"}, set(), set())

    def test_conflicting_reference_context_fails_closed(self):
        fold = dict(state_id="t", original_instance_id="one", fingerprint="f", source="a", payload="p",
                    cohort="pilot", reference_context_id="context", split="train", location={})
        held = dict(fold, state_id="v", original_instance_id="two", split="validation")
        entries = [fold, held]
        conflicts = count_overlaps(entries, ("reference_context_id",))
        self.assertEqual(conflicts[0]["identity"], "context")
        self.assertEqual(len(audit.training_records(entries, [])), 1)
        self.assertEqual(audit.training_records(entries, conflicts), [])


class SavedArchiveTests(unittest.TestCase):
    def test_corrupt_committed_row_fails_closed_end_to_end(self):
        with tempfile.TemporaryDirectory() as output:
            root = Path(output)
            online, artifacts = root / "online", root / "audit"
            artifacts.mkdir()
            source = online / "optimized_v1"
            source.mkdir(parents=True)
            for path in (audit.ONLINE / "optimized_v1").iterdir():
                if path.is_file():
                    shutil.copyfile(path, source / path.name)
            corrupt = b'{"state_id":"broken"'
            with (source / audit.COMPLETE).open("ab") as stream:
                stream.write(corrupt)
            ledger = source / "label_commit.json"
            offsets = json.loads(ledger.read_bytes())
            offsets[audit.COMPLETE] += len(corrupt)
            ledger.write_text(json.dumps(offsets), encoding="utf-8")
            with patch.object(audit, "ONLINE", online), patch.object(audit, "HERE", artifacts), \
                    patch("sys.argv", ["run_pe_e11.py"]):
                self.assertEqual(audit.main(), 2)
            union = json.loads((artifacts / "training_union_manifest.json").read_bytes())
            self.assertEqual(union["status"], "FAIL_CLOSED")
            self.assertEqual(union["records"], [])
            self.assertTrue(any(issue["kind"] == "invalid_committed_rows" for issue in union["issues"]))
            with (artifacts / "invalid_or_excluded_records.csv").open(encoding="utf-8", newline="") as stream:
                invalid = list(csv.DictReader(stream))
            self.assertEqual(len(invalid), 1)
            self.assertEqual(invalid[0]["reason"], "invalid_jsonl")
            self.assertIn("cuts a JSONL row", invalid[0]["detail"])

    def test_saved_audit_hashes_offsets_and_no_spawn(self):
        inputs = [path for path in audit.ONLINE.rglob("*") if path.is_file()]
        inputs += [data.DEFAULT_SPLIT, data.SOURCE / "data/catalog.csv"]
        before = {path: data.a1.sha(path) for path in inputs}
        with patch("subprocess.Popen", side_effect=AssertionError("Audit must not launch native work")), \
                patch("sys.argv", ["run_pe_e11.py"]), tempfile.TemporaryDirectory() as output, \
                patch.object(audit, "HERE", Path(output)):
            self.assertEqual(audit.main(), 0)
            result = Path(output)
            manifest = json.loads((result / "training_union_manifest.json").read_bytes())
            provenance = json.loads((result / "audit_manifest.json").read_bytes())
            with (result / "state_metrics.csv").open(encoding="utf-8", newline="") as csv_file:
                states = list(csv.DictReader(csv_file))
            self.assertEqual(len(states), len({row["state_id"] for row in states}))
            self.assertTrue(all(int(row["q_star"]) <= int(row["q_pe"]) and 0 <= float(row["gain"]) <= 1
                                for row in states))
            self.assertEqual(provenance["issues"], [])
            self.assertTrue(provenance["inputs_unchanged"])
            self.assertEqual(manifest["study_status"], "PENDING MORE REAL DATA")
            self.assertEqual(manifest["training_readiness"], "PILOT_ONLY")
            self.assertEqual(len(states), 72)
            self.assertEqual(provenance["counts"]["excluded"], {"censored": 4, "duplicate": 48})
            self.assertEqual(sum(counts["verified_capture_observations"] for source in provenance["sources"]
                                 for counts in source["depth_selection"].values()), 124)
            self.assertTrue(all(counts["captured_without_verified_attempt"] == 0 for source in provenance["sources"]
                                for counts in source["depth_selection"].values()))
            self.assertEqual(len(manifest["records"]), len(states))
            for row in manifest["records"]:
                self.assertIn(row["split"], {"train", "train_extension"})
                self.assertLessEqual(row["end_byte"], manifest["committed_files"][row["file"]]["committed_bytes"])
                with (audit.ROOT / row["file"]).open("rb") as f:
                    f.seek(row["start_byte"])
                    label = json.loads(f.read(row["end_byte"] - row["start_byte"]))
                self.assertEqual(label["state_id"], row["state_id"])
                self.assertEqual(label["status"], "COMPLETE")
                self.assertIn(label["baseline_job"], label["snapshot"]["remaining"])
                self.assertTrue(all(c["proof_status"] == "SUBTREE_COMPLETE" for c in label["candidates"]))
            first_output = {p.name: data.a1.sha(p) for p in result.iterdir()}
            self.assertEqual(audit.main(), 0)
            self.assertEqual({p.name: data.a1.sha(p) for p in result.iterdir()}, first_output)
        self.assertEqual({path: data.a1.sha(path) for path in inputs}, before)


if __name__ == "__main__":
    unittest.main()
