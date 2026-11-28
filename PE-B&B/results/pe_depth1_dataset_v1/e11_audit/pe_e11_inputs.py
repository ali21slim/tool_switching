"""Read-only verification of the PE archive and frozen original-instance policy."""
from collections import Counter, defaultdict
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path

import pe_depth1_data as data
from pe_depth1_store import CENSORED, COMPLETE, INVOCATIONS, OPERATIONS, SNAPSHOTS, STREAMS

ROOT = data.ROOT
SOURCE = data.SOURCE
TRAIN = {"train", "train_extension"}
ERRORS = (ValueError, TypeError, KeyError, IndexError, AttributeError, OSError)
META = ("state_id", "parent", "snapshot", "r", "trajectory_id", "invocation_id",
        "operation_id", "seed", "source_policy", "objective_convention")


def path_id(path):
    absolute = path.absolute()
    try:
        return absolute.relative_to(ROOT).as_posix()
    except ValueError:
        return absolute.as_posix()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_object(path):
    return decode_object(path.read_bytes())


def decode_object(content):
    def unique_fields(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "Duplicate JSON object field")
        return result

    def invalid_constant(value):
        raise ValueError(f"Nonfinite JSON number {value}")

    def finite_float(value):
        parsed = float(value)
        if not math.isfinite(parsed):
            invalid_constant(value)
        return parsed

    result = json.loads(content, object_pairs_hook=unique_fields, parse_float=finite_float,
                        parse_constant=invalid_constant)
    require(isinstance(result, dict), "Expected JSON object")
    return result


def identify(key, identity_aliases, folds, eligible, reserved, cross_size):
    """Require an explicit enrollment and agreement across all known content aliases."""
    if not identity_aliases or key not in identity_aliases:
        raise ValueError(f"Uncertain original identity {key}")
    matches = {folds[alias] for alias in identity_aliases if alias in folds}
    if len(matches) > 1:
        raise ValueError(f"Cross-split original aliases {key}: {sorted(identity_aliases)}")
    if matches and not matches <= TRAIN:
        return matches.pop()
    if identity_aliases & (reserved | cross_size):
        return "reserved_or_cross_size"
    if key in eligible:
        return eligible[key]
    if matches:
        return "training_excluded_by_policy"
    raise ValueError(f"Original {key} has no frozen assignment or approved enrollment")


class SplitPolicy:
    def __init__(self, split, extension, reserved):
        approved, evidence = data.parent_catalog(split, extension, reserved)
        self.evidence = {Path(path): sha for path, sha in evidence.items()}
        self.historical_inputs = {path.as_posix(): sha for path, sha in self.evidence.items()}
        self.historical_inputs.update({path.relative_to(SOURCE).as_posix(): sha
                                       for path, sha in self.evidence.items() if SOURCE in path.parents})
        self.split = split
        self.folds = {}
        self.issues = []
        traces = defaultdict(lambda: defaultdict(set))
        for row in data.csv_rows(split):
            key, fold = row["original_instance_id"], row["split"]
            self.folds[key] = fold
            if row.get("trajectory_id"):
                traces[row["trajectory_id"]][fold].add(key)
        for trace, assignments in sorted(traces.items()):
            if len(assignments) > 1:
                self.issues.append(dict(kind="frozen_pi_trace_overlap", identity=trace,
                                        assignments={fold: sorted(ids) for fold, ids in assignments.items()}))

        self.catalog = {}
        hash_to_ids = defaultdict(set)
        for row in data.csv_rows(SOURCE / "data/catalog.csv"):
            key = row["instance_id"]
            self.catalog[key] = row
            path = SOURCE / row["normalized_path"]
            self.evidence[path] = row["canonical_sha256"]
            n, m, c, matrix = data.verified_requirements(path, row["canonical_sha256"])
            payload = dict(n=n, m=m, c=c, requirements=matrix)
            fingerprint = data.a1.digest(payload)
            row["fingerprint"] = fingerprint
            hashes = {row["canonical_sha256"], row["raw_sha256"], fingerprint, data.a1.digest(dict(
                payload, original_job_ids=list(range(n)), original_tool_ids=list(range(m))))}
            row["hashes"] = hashes - {""}
            for sha in row["hashes"]:
                hash_to_ids[sha].add(key)
        # Close transitive aliases across raw, normalized and ordered-incidence hashes.
        self.aliases = {}
        for key in self.catalog:
            if key not in self.aliases:
                members = frozenset(data.alias_closure({key}, (), self.catalog, hash_to_ids))
                self.aliases.update(dict.fromkeys(members, members))
        cross = SOURCE / "results/pi_depth1_cross_size_2h_v1"
        cross_ids, cross_hashes = set(), set()
        for name in ("cohort.csv", "cohort_extension.csv", "solver_results.csv"):
            for row in data.csv_rows(cross / name):
                cross_ids.add(row["instance_id"])
                cross_hashes.update(value for field in ("canonical_sha256", "normalized_sha256",
                                    "ordered_requirements_sha256") if (value := row.get(field)))
        self.cross = data.alias_closure(cross_ids, cross_hashes, self.catalog, hash_to_ids)
        reservation = read_object(reserved) if reserved else None
        self.reserved = (data.alias_closure(reservation["original_instances"], reservation["fingerprints"],
                                           self.catalog, hash_to_ids) if reservation else set())
        self.approved = {}
        for parent in approved:
            for key in parent["aliases"]:
                if self.folds.get(key) == "train":
                    self.approved[key] = "train"
        if extension:
            # The shared loader validates all explicit enrollments before deduplicating its collector pool.
            keys = ([row["parent_id"] for row in read_object(extension)["originals"]]
                    if extension.suffix.lower() == ".json"
                    else [row["original_instance_id"] for row in data.csv_rows(extension)])
            require(not self.folds.keys() & set(keys), "Extension attempts to replace a frozen assignment")
            self.folds.update(dict.fromkeys(keys, "train_extension"))
            self.approved.update(dict.fromkeys(keys, "train_extension"))
        for members in sorted(set(self.aliases.values()), key=min):
            assignments = {key: self.folds[key] for key in sorted(members) if key in self.folds}
            if len(set(assignments.values())) > 1:
                self.issues.append(dict(kind="frozen_pi_content_overlap", identity=min(members),
                                        assignments=assignments))

    def check_parent(self, parent):
        key = parent["original_instance_id"]
        require(key in self.catalog, f"Unknown original {key}")
        row = self.catalog[key]
        for field, expected in dict(fingerprint=row["fingerprint"], canonical_sha256=row["canonical_sha256"],
                                    raw_sha256=row["raw_sha256"], normalized_path=row["normalized_path"],
                                    source_path=row["source_relative_path"], family=row["family"],
                                    catalog_split=row["split"], n=int(row["n_jobs"]), m=int(row["n_tools"]),
                                    c=int(row["capacity"])).items():
            require(type(parent[field]) is type(expected) and parent[field] == expected,
                    f"Catalog mismatch for {key} in {field}")
        aliases = parent["aliases"]
        require(isinstance(aliases, list) and len(set(aliases)) == len(aliases) and key in aliases
                and set(aliases) <= self.aliases[key], f"Unverified saved aliases for {key}")
        fold = identify(key, self.aliases[key], self.folds, self.approved, self.reserved, self.cross)
        require(parent["split"] == self.folds.get(key, fold), f"Saved split mismatch for {key}")
        return fold


def archive_files(directory, stream, offset):
    parts = [(part, part.stat().st_size) for part in data.shared.archive_paths(directory / stream)]
    size = sum(length for _, length in parts)
    require(type(offset) is int and 0 <= offset <= size, f"Invalid committed extent for {stream}")
    extents = []
    for part, length in parts:
        included = min(offset, length)
        extents.append((part, included, length))
        offset -= included
    return extents


def records(extents, hashes):
    """Parse only the pinned extent and hash all bytes for the read-only check."""
    for part, included, size in extents:
        full_hash, committed_hash = hashlib.sha256(), hashlib.sha256()
        filename = path_id(part)
        with part.open("rb") as stream:
            offset = 0
            while offset < included:
                line = stream.readline(included - offset)
                require(line, f"Truncated archive {part}")
                start = offset
                offset += len(line)
                full_hash.update(line)
                committed_hash.update(line)
                location = dict(file=filename, start_byte=start, end_byte=offset)
                try:
                    require(line.endswith(b"\n"), "Committed boundary cuts a JSONL row")
                    row = decode_object(line)
                except ValueError as exc:
                    yield location, {}, str(exc)
                else:
                    yield location, row, None
            # Hash uncommitted bytes for the read-only check without parsing them.
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                full_hash.update(block)
            require(stream.tell() == size, f"Archive size changed while reading {part}")
        hashes[part] = dict(sha256=full_hash.hexdigest(), committed_sha256=committed_hash.hexdigest(),
                            committed_bytes=included, size_bytes=size, trailing_bytes=size - included)


@lru_cache(maxsize=256)
def native_fingerprint(jobs, n, m, c):
    value = 14695981039346656037
    incidence = bytes(t in job for job in jobs for t in range(m))
    for byte in b"".join(i.to_bytes(4, "little") for i in (n, m, c)) + incidence:
        value = ((value ^ byte) * 1099511628211) & ((1 << 64) - 1)
    return value


def trajectory_id(parent, seed):
    return "pe:" + data.a1.digest(dict(parent=parent["fingerprint"], seed=seed, policy=data.POLICY,
                                      reference=data.REFERENCE))


def validate_operation_end(begin, end):
    require(begin["operation_id"] == end["operation_id"] and begin["mode"] == end["mode"]
            and begin["original_instance_id"] == end["original_instance_id"]
            and (begin["invocation_id"] == end["invocation_id"]
                 or (end.get("reason") == "CONTROLLER_INTERRUPTED" and end["worker_s"] is None)),
            "Operation end disagrees with launch or recovery provenance")


def validate_snapshot(row, parent, operation, end):
    snap = row["snapshot"]
    r = row["r"]
    require(type(r) is int and r == len(snap["remaining"]) and r >= 1, "Remaining count mismatch")
    request = operation["request"]
    validate_operation_end(operation, end)
    require(operation["mode"] == "collect" and operation["parent"] == parent
            and operation["original_instance_id"] == parent["original_instance_id"]
            and row["invocation_id"] == operation["invocation_id"]
            and type(row["seed"]) is int and row["seed"] == operation["seed"]
            and row["trajectory_id"] == operation["trajectory_id"] == trajectory_id(parent, row["seed"])
            and request["instance"] == parent["normalized_path"] and request["mode"] == "collect"
            and r in request["remaining_sizes"]
            and ("collection" in end or end.get("reason") in
                 {"CONTROLLER_INTERRUPTED", "GLOBAL_DEADLINE", "PARENT_CONTROLLER_TIMEOUT"})
            and row["source_policy"] == "published_PE"
            and row["objective_convention"] == data.OBJECTIVE, "Unverified published_PE collection provenance")
    # This archived collector calls solve(opts) with no preprocessed incumbent.
    reference = list(range(parent["n"]))
    require(snap["reference_order"] == reference, "Unverified initialization of frozen PE order")
    if r >= 2:
        data.validate_snapshot(parent, snap)
    else:
        # The generator omits r=1. The audit's metric/validation contract also covers it.
        prefix, remaining, witness = (snap[k] for k in ("prefix", "remaining", "incumbent_witness"))
        require(all(type(j) is int for j in prefix + remaining + witness + snap["reference_order"])
                and sorted(prefix + remaining) == sorted(witness) == reference
                and snap["policy"] == data.POLICY and snap["reference_policy"] == data.REFERENCE
                and snap["node_convention"] == data.COUNT and snap["feature_version"] == data.VERSION
                and snap["dominance5"] is True and snap["dominance6"] is True
                and type(snap["visit_index"]) is int and snap["visit_index"] >= 1
                and all(type(snap[k]) is int for k in ("prefix_objective", "parent_bound", "incumbent_objective"))
                and 0 <= snap["prefix_objective"] <= snap["parent_bound"] < snap["incumbent_objective"],
                "Malformed one-candidate PE snapshot")
    jobs = data.tools(SOURCE / parent["normalized_path"], parent["canonical_sha256"])
    n, m, c = (parent[key] for key in ("n", "m", "c"))
    require(type(snap["native_instance_fingerprint"]) is int
            and snap["native_instance_fingerprint"] == native_fingerprint(jobs, n, m, c),
            "Wrong native instance fingerprint")
    require(data.ktns(jobs, c, m, tuple(snap["incumbent_witness"]))[0] == snap["incumbent_objective"],
            "Wrong saved incumbent witness objective")
    require(row["state_id"] == data.state_id(parent, snap), "Wrong canonical state key")
    return "original_order"


def validate_label(row, saved, evaluation, end, stream, request_state=None, *, require_teacher_job=True):
    require(all(row[key] == saved[key] for key in META) and type(row["r"]) is int,
            "Label disagrees with committed snapshot")
    status = "COMPLETE" if stream == COMPLETE else "CENSORED"
    validate_operation_end(evaluation, end)
    require(row["status"] == status and row["started"] is True
            and type(row["attempt"]) is int and row["attempt"] > 0
            and evaluation["mode"] == end["mode"] == "evaluate"
            and evaluation["parent"] == row["parent"]
            and evaluation["caps"][row["state_id"]] == row["vector_cap_s"]
            and evaluation["request"]["candidate_seconds"] == row["candidate_cap_s"]
            and evaluation["request"]["instance"] == row["parent"]["normalized_path"]
            and row["evaluation_invocation_id"] == evaluation["invocation_id"],
            "Attempt disagrees with committed evaluation operation")
    if request_state is None:
        request_state = next((record for record in evaluation["request"]["states"]
                              if record["state_id"] == row["state_id"]), {})
    require(request_state.get("snapshot") == saved["snapshot"]
            and request_state.get("seconds") == row["vector_cap_s"],
            "Evaluation request did not replay the committed snapshot and cap")
    snapshot = saved["snapshot"]
    prefix = set(snapshot["prefix"])
    first = next(j for j in snapshot["reference_order"] if j not in prefix)
    if "baseline_job" not in row:
        row = dict(row, baseline_job=first)
    require(type(row["baseline_job"]) is int and row["baseline_job"] == first,
            "Saved baseline disagrees with published PE reference order")
    if status == "CENSORED":
        require(isinstance(row["failure_reason"], str) and row["failure_reason"], "Censored attempt lacks a reason")
        if "candidates" in row:
            candidates = row["candidates"]
            require(isinstance(candidates, list) and all(type(c["job"]) is int
                    and isinstance(c["proof_status"], str) and c["proof_status"] for c in candidates)
                    and [c["job"] for c in candidates] == snapshot["remaining"][:len(candidates)],
                    "Invalid censored probe sequence")
            if len(candidates) == len(snapshot["remaining"]) and candidates[-1]["proof_status"] == "SUBTREE_COMPLETE":
                late = row["failure_reason"] == "NATIVE_BATCH_TIME_LIMIT" or (
                    row["failure_reason"] == "VECTOR_TIME_LIMIT" and
                    row["native_vector_total_wall_s"] >= row["vector_cap_s"])
                require(evaluation["request"].get("expanded_timing") is True and late,
                        "Censor record includes a complete vector within its cap")
        return None
    require(row["failure_reason"] == "" and row.get("parity", True) is True,
            "Complete vector reports a failure")
    data.validate_vector(row, saved, require_teacher_job=require_teacher_job)
    require(all(c["Q_PE"] < 1 << 64 for c in row["candidates"]), "Node count exceeds native uint64")
    return first


def payload_digest(row, first):
    # Timing and collection IDs can differ across repeated measurements.
    candidates = [{key: c[key] for key in ("job", "Q_PE", "features", "proof_status",
                                          "final_objective", "final_witness")} for c in row["candidates"]]
    return data.a1.digest(dict(first=first, candidates=candidates))


def coalesce(group, *, digest="payload"):
    if len({row[digest] for row in group}) != 1:
        return None
    return group[0]


def count_overlaps(states, fields):
    conflicts = []
    for field in fields:
        groups = defaultdict(lambda: defaultdict(set))
        for state in states:
            groups[state[field]][state["split"]].add(state["original_instance_id"])
        for identity, assignments in sorted(groups.items()):
            if len(assignments) > 1:
                conflicts.append(dict(kind=f"pe_{field}_overlap", identity=identity,
                                      assignments={fold: sorted(ids) for fold, ids in assignments.items()}))
    return conflicts
