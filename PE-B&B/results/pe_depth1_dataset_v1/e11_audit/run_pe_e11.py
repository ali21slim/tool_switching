#!/usr/bin/env python3
"""Audit committed native PE Depth-1 archives without invoking the solver."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
import math
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "scripts"))

from pe_e11_inputs import (
    CENSORED, COMPLETE, ERRORS, INVOCATIONS, OPERATIONS, ROOT, SNAPSHOTS, STREAMS, TRAIN,
    SplitPolicy, archive_files, coalesce, count_overlaps, data, decode_object, path_id, payload_digest,
    records, require, validate_label, validate_operation_end, validate_snapshot,
)
from pe_e11_metrics import make_groups, quantities, spearman, feature_summary
from pe_e11_report import render, plots

ONLINE = HERE.parent / "online"
OUTPUT = HERE
STATE_COLUMNS = ("state_id", "original_instance_id", "fingerprint", "trajectory_id", "trajectory_source",
                 "reference_context_id", "source", "sources", "cohort", "family", "n", "r",
                 "published_pe_first", "candidate_count", "q_star", "q_pe", "gain", "exact_ties",
                 "near_5_count", "near_10_count", "near_20_count", "second_gap", "feature_version", "split")
EXCLUSION_COLUMNS = ("source", "stream", "family", "n", "r", "original_instance_id", "state_id",
                     "file", "start_byte", "end_byte", "reason", "detail")


def write_csv(name, rows, first=()):
    columns = dict.fromkeys(first)
    for row in rows:
        columns.update(dict.fromkeys(row))
    with (OUTPUT / name).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(columns))
        writer.writeheader()
        writer.writerows(rows)


def write_json(name, obj):
    contents = json.dumps(obj, indent=2, sort_keys=True, allow_nan=False) + "\n"
    with NamedTemporaryFile(dir=OUTPUT, delete=False) as stream:
        temp = Path(stream.name)
        stream.write(contents.encode("utf-8"))
    try:
        temp.replace(OUTPUT / name)
    finally:
        temp.unlink(missing_ok=True)


def training_records(states, issues):
    if issues:
        return []
    return [dict(**{k: row[k] for k in ("state_id", "original_instance_id", "fingerprint",
                                       "source", "cohort", "split", "payload")},
                 trajectory_id=row.get("trajectory_id"), **row["location"])
            for row in states if row["split"] in TRAIN]


def exclude(exclusions, source, stream, pos, row, reason, detail=""):
    parent = row.get("parent")
    parent = parent if isinstance(parent, dict) else {}
    exclusions.append(dict(source=source, stream=stream, **pos, reason=reason, detail=detail,
                           original_instance_id=parent.get("original_instance_id"),
                           family=parent.get("family"), n=parent.get("n"), r=row.get("r"),
                           state_id=row.get("state_id")))


def timing(row, name):
    value = row.get(name)
    return value if type(value) in (int, float) and 0 <= value < math.inf else None


def attempt_metrics(row, first, source, cohort, trajectory_source, stream):
    p = row["parent"]
    snap = row["snapshot"]
    probes = row.get("candidates")
    counted = isinstance(probes, list)
    probes = probes if counted else []
    wall, cpu, cap = (timing(row, key) for key in ("native_vector_wall_s", "native_search_cpu_s", "vector_cap_s"))
    search_wall = timing(row, "native_search_wall_s")
    status = "complete" if stream == COMPLETE else "censored"
    return dict(source=source, cohort=cohort, n=p["n"], r=row["r"], family=p["family"],
                original_instance_id=p["original_instance_id"], state_id=row["state_id"],
                trajectory_id=row["trajectory_id"], trajectory_source=trajectory_source,
                archive_stream=stream, retained=False, probes=len(probes), probe_counts_available=counted,
                unproven_probes=sum(probe["proof_status"] != "SUBTREE_COMPLETE" for probe in probes),
                first_absolute_reference_rank=snap["reference_order"].index(first) if first is not None else None,
                incumbent_minus_m_minus_c=snap["incumbent_objective"] - (p["m"] - p["c"]),
                native_vector_wall_s=wall, worker_vector_wall_s=timing(row, "worker_vector_wall_s"),
                vector_cap_usage=wall / cap if wall is not None and cap else None,
                native_search_cpu_s=cpu, cpu_per_probe_s=cpu / len(probes) if cpu is not None and probes else None,
                wall_per_probe_s=search_wall / len(probes) if search_wall is not None and probes else None,
                **{f"{status}_vector_wall_s": wall})


def summarize_state(row, first, names, source, cohort, fold, trajectory_source, pos):
    p, snap = row["parent"], row["snapshot"]
    candidates = row["candidates"]
    jobs = [item["job"] for item in candidates]
    costs = tuple(item["Q_PE"] for item in candidates)
    metrics = quantities(costs, jobs.index(first) if first is not None else None)
    features = list(zip(*(item["features"] for item in candidates)))
    overlap = features[names.index("last_magazine_overlap")]
    overlap_choice = max(range(len(overlap)), key=overlap.__getitem__)
    q_pe, q_star, gain = (metrics[k] for k in ("q_pe", "q_star", "gain"))
    assert q_pe is None or (q_star <= q_pe and 0 <= gain <= 1 and first in jobs)
    return dict(state_id=row["state_id"], source=source, cohort=cohort, split=fold,
                **{k: p[k] for k in ("original_instance_id", "fingerprint", "family", "n")},
                r=row["r"], trajectory_id=row["trajectory_id"], trajectory_source=trajectory_source,
                collection_operation_id=row["operation_id"], evaluation_operation_id=row["evaluation_operation_id"],
                reference_context_id=data.a1.digest(dict(fingerprint=p["fingerprint"], order=snap["reference_order"],
                    policy=snap["policy"], reference=snap["reference_policy"], count=snap["node_convention"],
                    dominance5=snap["dominance5"], dominance6=snap["dominance6"], objective=data.OBJECTIVE)),
                feature_version=snap["feature_version"], published_pe_first=first,
                first_absolute_reference_rank=snap["reference_order"].index(first) if first is not None else None,
                earliest_minimizer_rank=costs.index(q_star),
                incumbent_minus_m_minus_c=snap["incumbent_objective"] - (p["m"] - p["c"]),
                incumbent_minus_root_l4=snap["incumbent_objective"] - features[names.index("root_l4")][0],
                overlap_first_matches_min=costs[overlap_choice] == q_star,
                payload=payload_digest(row, first), location=pos, **metrics,
                correlations=[spearman(feature, costs) for feature in features])


def invocation_modes(invocations, caps):
    """Resume preserves its campaign type. A missing launch command leaves it unclassified."""
    initial = {row["command"][1] for row in invocations.values()} & {"pilot", "smoke", "run"}
    require(len(initial) <= 1, "Conflicting campaign launch modes")
    campaign = next(iter(initial), None)
    cohorts = {}
    for key, row in invocations.items():
        mode = row["command"][1]
        mode = campaign if mode == "resume" else mode
        if mode in {"pilot", "smoke"}:
            limit = caps.get(key)
            cohorts[key] = "forced_censor_pilot" if limit is not None and limit <= 1e-6 else "pilot"
        else:
            cohorts[key] = "production" if mode == "run" else "unclassified"
    return cohorts


def read_run(directory, policy, hashes, complete, attempts, exclusions, names, *,
             expanded=False, balanced=False, eligible_fingerprints=None):
    source = directory.relative_to(ONLINE).as_posix() if ONLINE in directory.parents else path_id(directory)
    census = dict(source=source, cohort="unverified", stop_reason=None, charged_wall_s=None,
                  enrolled_parents=None, collected_parents=None, pending_snapshots=None, snapshot_states=0,
                  source_pool_exhausted=None, committed_complete_rows=0, committed_censored_rows=0)
    def pinned_object(file):
        content = file.read_bytes()
        sha = hashlib.sha256(content).hexdigest()
        require(file not in hashes or hashes[file]["sha256"] == sha, f"Input changed: {file}")
        hashes[file] = dict(sha256=sha)
        return decode_object(content)

    expected_parents = {}
    streams = STREAMS
    path = directory / "label_commit.json"
    if expanded:
        from pe_expanded_campaign import CampaignStore, QUARANTINE, SCHEMA_VERSION, SOURCE, PIPELINE
        from pe_expanded_campaign import EVALUATION_CONFIG, label_fields, semantic_key, snapshot_hash
        from pe_expanded_sources import roster
        path = directory / CampaignStore.ledger
        streams = CampaignStore.streams
        parent_file = directory / "manifest.json"
        manifest = pinned_object(parent_file)
        config = manifest["config"]
        require((config.get("schema") == "pe_depth1_balanced_v1" if balanced else
                 manifest["schema_version"] == SCHEMA_VERSION) and config["split"] == "train"
                and config["trajectory_source"] == SOURCE and config["pipeline_variant"] == PIPELINE,
                "Expanded E11 input must be a standalone TRAIN archive")
        enrollment = roster("train", [Path(item) for item in config["reserved_manifests"]], balanced=balanced)
        if balanced:
            enrollment["parents"] = [parent for parent in enrollment["parents"] if parent["n"] >= 12]
            require(enrollment["parents"] == manifest["frozen"]["parents"]
                    and enrollment["inputs"] == manifest["frozen"]["inputs"]
                    and config["min_prefix_jobs"] == 2 and set(config["depths"]) == {10, 11, 12, 13},
                    "Balanced frozen enrollment or depth policy does not match its evidence")
        else:
            require(enrollment == manifest["enrollment"], "Expanded frozen enrollment does not match its evidence")
        expected_parents = {parent["parent_id"]: parent for parent in enrollment["parents"]}
    offsets = pinned_object(path)
    hashes[path]["offsets"] = offsets
    require(set(offsets) == set(streams), "Unexpected PE commit ledger streams")
    extents = {name: archive_files(directory, name, offsets[name]) for name in streams}

    def rows(stream):
        for pos, row, error in records(extents[stream], hashes):
            if stream == COMPLETE:
                census["committed_complete_rows"] += 1
            if stream == CENSORED:
                census["committed_censored_rows"] += 1
            if error:
                exclude(exclusions, source, stream, pos, row, "invalid_jsonl", error)
            else:
                yield pos, row

    # Read reference metadata once and check enrolled originals before validating rows.
    schema = pinned_object(directory / "feature_schema.json")
    if not expanded:
        parent_file = directory / "parent_manifest.json"
        manifest = pinned_object(parent_file)
    schema_key = "feature_schema_sha256" if balanced else "schema_sha256"
    require(schema == data.SCHEMA and manifest["config"][schema_key] == schema["sha256"]
            and manifest["config"]["policy"] == data.POLICY, "Unrecognized PE schema or source policy")
    if expanded:
        census["worker_sha256"] = manifest["solver_build"]["sha256"]
        if balanced or eligible_fingerprints is not None:
            for name, sha in manifest["solver_build"]["source_sha256"].items():
                native_source = ROOT / name
                content = native_source.read_bytes()
                current_sha = hashlib.sha256(content).hexdigest()
                checkout = dict(sha256=current_sha, archived_source_sha256=sha)
                if current_sha != sha:
                    lf = content.replace(b"\r\n", b"\n")
                    matches = [style for style, text in (("LF", lf), ("CRLF", lf.replace(b"\n", b"\r\n")))
                               if hashlib.sha256(text).hexdigest() == sha]
                    require(matches, f"Native source differs beyond line endings: {name}")
                    checkout["archived_line_endings"] = matches[0]
                require(native_source not in hashes or hashes[native_source] == checkout,
                        f"Native source evidence differs across archives: {name}")
                hashes[native_source] = checkout
        for name, sha in enrollment["inputs"].items():
            path = data.SOURCE / name
            hashes[path] = dict(sha256=sha)
        parents = enrollment["parents"]
    else:
        census["worker_sha256"] = manifest["worker_sha256"]
        anchored = policy.historical_inputs
        for saved_path, sha in manifest["inputs"].items():
            key = saved_path.replace("\\", "/")
            require(anchored.get(key, anchored.get(key.split("/PI-B&B/")[-1])) == sha,
                    f"Unverified historical source input {saved_path}")
        required_inputs = ("data/catalog.csv", "results/pi_depth1_cross_size_2h_v1/benchmark_manifest.json",
                           "results/pi_depth1_students_v1/solver_benchmark_manifest.json")
        require(all(anchored[key] in manifest["inputs"].values() for key in required_inputs)
                and policy.evidence[policy.split] in manifest["inputs"].values(),
                "Required frozen source inputs are missing")
        parents = manifest["parents"]
    enrolled = {}
    for parent in parents:
        key = parent["original_instance_id"]
        require(key not in enrolled, f"Duplicate original enrolled {key}")
        try:
            if expanded:
                require(parent == expected_parents[key], "Expanded parent differs from the frozen roster")
            enrolled[key] = (parent, parent["split"] if expanded else policy.check_parent(parent))
        except ERRORS as exc:
            exclude(exclusions, source, "parent_manifest.json", {"file": path_id(parent_file)},
                    {"parent": parent}, "unsafe_original_identity", str(exc))
    census["enrolled_parents"] = len(parents)

    invocation_rows = {}
    for _, row in rows(INVOCATIONS):
        require(row["invocation_id"] not in invocation_rows, "Duplicate invocation ledger event")
        invocation_rows[row["invocation_id"]] = row
    operations = {"begin": {}, "end": {}}
    for _, row in rows(OPERATIONS):
        index = operations[row["event"]]
        require(row["operation_id"] not in index, "Duplicate operation ledger event")
        index[row["operation_id"]] = row
    begins, ends = operations["begin"], operations["end"]
    require(ends.keys() <= begins.keys(), "Operation ends without a matching begin")
    if balanced or eligible_fingerprints is not None:
        require(begins.keys() == ends.keys(), "Campaign has unfinished native operations")
    for key, end in ends.items():
        validate_operation_end(begins[key], end)
    invocation_caps = {}
    evaluation_states = {}
    for operation in begins.values():
        if operation["mode"] == "evaluate":
            for value in operation["caps"].values():
                require(type(value) in (float, int) and 0 < value < math.inf, "Invalid committed vector cap")
                key = operation["invocation_id"]
                invocation_caps[key] = max(invocation_caps.get(key, 0), value)
            requested = {state["state_id"]: state for state in operation["request"]["states"]}
            require(list(requested) == operation["state_ids"] and requested.keys() == operation["caps"].keys()
                    and len(requested) == len(operation["request"]["states"]), "Invalid evaluation request ledger")
            evaluation_states[operation["operation_id"]] = requested
    invocation_cohorts = (dict.fromkeys(invocation_rows, "production") if expanded else
                          invocation_modes(invocation_rows, invocation_caps))
    unlogged = {op["invocation_id"] for event in (begins, ends) for op in event.values()} - invocation_rows.keys()
    census["operations_invocations_without_command"] = len(unlogged)
    cohorts = {"production"} if expanded else set(invocation_cohorts.values()) | ({"unclassified"} if unlogged else set())
    cohort = next(iter(cohorts)) if len(cohorts) == 1 else "mixed" if cohorts else "unclassified"
    census["cohort"] = cohort
    summary_file, budget_file = directory / "summary.json", directory / "budget.json"
    for f in (directory / "startup.json", directory / "last_timing.json"):
        if f.is_file():
            hashes[f] = dict(sha256=data.a1.sha(f))
    if summary_file.is_file():
        overview = pinned_object(summary_file)
        census["stop_reason"] = overview["status"]
        census["source_pool_exhausted"] = overview["status"] in {"QUEUE_EXHAUSTED", "SOURCE_EXHAUSTED"}
        census["pending_snapshots"] = overview.get("pending")
    if budget_file.is_file():
        budget = pinned_object(budget_file)
        if budget.get("active") is False:
            census["charged_wall_s"] = timing(budget, "charged_s")
    collections = [row for row in ends.values() if row["mode"] == "collect"]
    census["collected_parents"] = len({row["original_instance_id"] for row in collections})
    census["collection_outcomes"] = json.dumps(dict(Counter(row.get("collection", {}).get("status",
                                  row.get("reason") or "UNKNOWN") for row in collections)), sort_keys=True)
    for field in ("worker_s", "validation_s"):
        census[field] = sum(row.get(field) or 0 for row in ends.values())
    for field in ("search_wall_s", "serialize_s", "snapshot_s"):
        census[f"collection_{field}"] = sum(row.get("collection", {}).get(field, 0) for row in collections)
    for field in ("setup_wall_s", "dispatch_wall_s", "archive_commit_wall_s"):
        census[field] = sum(row[field] for row in invocation_rows.values())
    census["queue_wait_s"] = sum(row.get("snapshot_queue_wait_s", 0) for row in begins.values())
    census["unfinished_operations"] = len(begins.keys() - ends.keys())

    snapshots = {}
    ambiguous_snapshots = set()
    if expanded:
        for pos, row in rows(QUARANTINE):
            if row["reason"] in {"CONFLICT", "INVALID_SNAPSHOT"}:
                ambiguous_snapshots.add(row["state_id"])
            if row["reason"] in {"CONFLICT", "INVALID_SNAPSHOT", "INVALID_VECTOR"}:
                exclude(exclusions, source, QUARANTINE, pos, row["observation"],
                        "invalid_snapshot" if row["reason"] == "INVALID_SNAPSHOT" else "invalid_vector",
                        row.get("error", row["reason"]))
    for pos, row in rows(SNAPSHOTS):
        try:
            parent, fold = enrolled[row["parent"]["original_instance_id"]]
            require(parent == row["parent"], "Snapshot parent differs from the source manifest")
            op = row["operation_id"]
            trajectory_source = validate_snapshot(row, parent, begins[op], ends[op])
            if expanded:
                require(row["schema_version"] == SCHEMA_VERSION and row["trajectory_source"] == SOURCE
                        and row["pipeline_variant"] == PIPELINE
                        and row["snapshot_sha256"] == snapshot_hash(row["snapshot"])
                        and row["state_key"] == semantic_key(parent, row["snapshot"]),
                        "Invalid expanded snapshot identity")
            if balanced:
                require(row["r"] in config["depths"] and parent["n"] >= row["r"] + config["min_prefix_jobs"],
                        "Snapshot falls outside the balanced depth and prefix policy")
            # Repeated capture of the same replay state can have different visit provenance.
            snap_key = row["state_id"], op
            require(snap_key not in snapshots, "Duplicate snapshot in a collection operation")
            snapshots[snap_key] = (row, fold, trajectory_source)
        except ERRORS as exc:
            if isinstance(row.get("state_id"), str):
                ambiguous_snapshots.add(row["state_id"])
            exclude(exclusions, source, SNAPSHOTS, pos, row, "invalid_snapshot", str(exc))
    census["snapshot_states"] = len({key for key, _ in snapshots})
    captures_by_depth = Counter(item[0]["r"] for item in snapshots.values())
    slots_by_depth = Counter()
    for operation in begins.values():
        if operation["mode"] == "collect":
            request = operation["request"]
            for r in set(request["remaining_sizes"]):
                if 2 <= r <= operation["parent"]["n"]:
                    slots_by_depth[r] += request["per_r"]
    attempted_snapshots = set()

    seen_attempts = set()
    for stream in (COMPLETE, CENSORED):
        for pos, row in rows(stream):
            try:
                key, op = row["state_id"], row["evaluation_operation_id"]
                require((key, op) not in seen_attempts, "Duplicate vector in an evaluation operation")
                seen_attempts.add((key, op))
                require(key not in ambiguous_snapshots, "Canonical state has an invalid snapshot observation")
                saved, fold, trajectory_source = snapshots[key, row["operation_id"]]
                first = validate_label(row, saved, begins[op], ends[op], stream, evaluation_states[op][key],
                                       require_teacher_job=not expanded)
                if expanded:
                    require(all(row[field] == saved[field] for field in ("schema_version", "trajectory_source",
                            "pipeline_variant", "state_key", "snapshot_sha256"))
                            and row["solver_build"] == begins[op]["solver_build"] == manifest["solver_build"]
                            and row["evaluation_configuration"] == EVALUATION_CONFIG,
                            "Invalid expanded vector provenance")
                    if stream == COMPLETE:
                        require(row["validation_status"] == "VERIFIED" and 0 <= row["native_vector_total_wall_s"] < row["vector_cap_s"]
                                and all(candidate["Q_PE"] >= 1 for candidate in row["candidates"])
                                and all(row[field] == value for field, value in label_fields(row).items()),
                                "Expanded label metrics or whole-vector cap failed verification")
                row_cohort = "production" if expanded else invocation_cohorts.get(row["evaluation_invocation_id"], "unclassified")
                first_or_reconstructed = first if first is not None else saved["snapshot"]["remaining"][0]
                attempt = attempt_metrics(row, first_or_reconstructed, source, row_cohort, trajectory_source, stream)
                if stream == CENSORED:
                    exclude(exclusions, source, stream, pos, row, "censored", row["failure_reason"])
                attempted_snapshots.add(key)
                if eligible_fingerprints is not None and (
                        (row["parent"]["fingerprint"], row["parent"]["canonical_sha256"]) not in eligible_fingerprints):
                    if stream == COMPLETE:
                        exclude(exclusions, source, stream, pos, row, "training_policy_excluded",
                                "Excluded by the balanced original and alias policy")
                    continue
                if stream == COMPLETE:
                    state = summarize_state(row, first, names, source, row_cohort, fold, trajectory_source, pos)
                    state["attempt_row"] = attempt
                    attempt["earliest_minimizer_rank"] = state["earliest_minimizer_rank"]
                    attempt["incumbent_minus_root_l4"] = state["incumbent_minus_root_l4"]
                    complete[key].append(state)
                attempts.append(attempt)
            except ERRORS as exc:
                exclude(exclusions, source, stream, pos, row, "invalid_vector", str(exc))
    census["archive_trailing_bytes"] = sum(size - included for parts in extents.values()
                                           for _, included, size in parts)
    unevaluated_by_depth = Counter()
    seen_capture_keys = set()
    for (key, _), (row, _, _) in snapshots.items():
        if key not in attempted_snapshots and key not in seen_capture_keys:
            unevaluated_by_depth[row["r"]] += 1
        seen_capture_keys.add(key)
    census["depth_selection"] = {r: dict(requested_capture_slots=slots_by_depth[r],
                                        verified_capture_observations=captures_by_depth[r],
                                        captured_without_verified_attempt=unevaluated_by_depth[r])
                                 for r in sorted(slots_by_depth.keys() | captures_by_depth.keys())}
    if summary_file.is_file() and any(overview.get(field) != census[key] for field, key in (
            ("completed", "committed_complete_rows"), ("censored", "committed_censored_rows"))):
        census["saved_summary_matches_commit"] = False
        # A cached summary may lag or lead the commit ledger. It cannot supply run-level rates in that case.
        for key in ("stop_reason", "pending_snapshots", "source_pool_exhausted", "charged_wall_s"):
            census[key] = None
    elif summary_file.is_file():
        census["saved_summary_matches_commit"] = True
    return census


def balanced_sources(directory, hashes):
    """Pin the balanced roster evidence and both sides of its campaign union."""
    from pe_expanded_sources import roster

    def pin(path):
        content = path.read_bytes()
        hashes[path] = dict(sha256=hashlib.sha256(content).hexdigest())
        return decode_object(content)

    manifest = pin(directory / "manifest.json")
    config = manifest["config"]
    require(config["schema"] == "pe_depth1_balanced_v1", "Unrecognized balanced PE campaign schema")
    union = pin(directory / "training_union_manifest.json")
    legacy = union["legacy"]
    require(legacy is not None and legacy == manifest["frozen"]["legacy"],
            "Balanced manifests disagree on the historical archive")
    legacy_dir = (ROOT / legacy["path"]).resolve()
    require(directory != legacy_dir, "Balanced and historical archives must be distinct")
    enrollment = roster("train", [Path(item) for item in config["reserved_manifests"]], balanced=True)
    require(enrollment["inputs"] == manifest["frozen"]["inputs"], "Balanced roster evidence differs")
    identities = {(parent["fingerprint"], parent["canonical_sha256"]) for parent in enrollment["parents"]}
    return union, legacy_dir, identities


def reconcile_balanced_union(directory, legacy_dir, union, hashes, keys, census):
    legacy, new = union["legacy"], union["new"]
    require(hashes[legacy_dir / "manifest.json"]["sha256"] == legacy["archive_manifest_sha256"]
            and hashes[legacy_dir / "commit_ledger.json"]["sha256"] == legacy["ledger_sha256"]
            and all(hashes[legacy_dir / name]["sha256"] == sha for name, sha in legacy["stream_sha256"].items())
            and hashes[directory / "commit_ledger.json"]["sha256"] == new["ledger_sha256"],
            "Campaign union archive hashes differ")
    old_keys, new_keys = keys[legacy_dir], keys[directory]
    require(sorted(old_keys) == legacy["eligible_state_ids"]
            and sorted(new_keys) == new["eligible_state_ids"] and not old_keys & new_keys
            and len(old_keys) == legacy["eligible_count"]
            and census[legacy_dir]["committed_complete_rows"] == legacy["original_count"]
            and legacy["original_count"] - len(old_keys) == legacy["excluded_by_pi_restrictions"]
            and len(old_keys) + len(new_keys) == union["total_unique"],
            "Verified states do not match the balanced campaign union")


def main():
    global OUTPUT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train-extension", type=Path, default=data.DEFAULT_EXTENSION)
    parser.add_argument("--reserved-manifest", type=Path, default=data.DEFAULT_RESERVED)
    parser.add_argument("--expanded-train", type=Path, action="append", default=[],
                        help="Also audit an expanded standalone TRAIN archive")
    parser.add_argument("--balanced-train", type=Path,
                        help="Audit the balanced TRAIN union and its eligible historical states")
    parser.add_argument("--output-dir", type=Path, default=HERE)
    args = parser.parse_args()
    OUTPUT = args.output_dir.resolve()
    expanded = {path.resolve() for path in args.expanded_train}
    balanced = args.balanced_train.resolve() if args.balanced_train else None
    if balanced and (expanded or OUTPUT == HERE):
        parser.error("--balanced-train requires a separate --output-dir and replaces pilot/expanded discovery")
    if expanded and OUTPUT == HERE:
        parser.error("--expanded-train requires a separate --output-dir")
    if OUTPUT in expanded or OUTPUT == balanced or any(
            (parent / ledger).exists() for parent in (OUTPUT, *OUTPUT.parents)
            for ledger in ("label_commit.json", "commit_ledger.json")):
        parser.error("Audit output cannot be a campaign archive")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for path, default in ((args.train_extension, data.DEFAULT_EXTENSION), (args.reserved_manifest, data.DEFAULT_RESERVED)):
        if path != default and not path.is_file():
            parser.error(f"Missing approval manifest {path}")
    extension = args.train_extension.resolve() if args.train_extension.is_file() else None
    reserved = args.reserved_manifest.resolve() if args.reserved_manifest.is_file() else None
    split = data.DEFAULT_SPLIT
    hashes, exclusions, census, issues = {}, [], [], []
    complete, attempts = defaultdict(list), []
    names = [field[0] for field in data.SCHEMA["features"]]
    policy = None
    try:
        policy = SplitPolicy(split, extension, reserved)
        hashes.update({path: dict(sha256=sha) for path, sha in policy.evidence.items()})
        issues.extend(policy.issues)
        mirror = ROOT / "results/pi_depth1_dataset_v1/e11_audit/split_assignments.csv"
        if mirror.is_file():
            hashes[mirror] = dict(sha256=data.a1.sha(mirror))
            require(hashes[mirror]["sha256"] == hashes[split]["sha256"], "E11 split mirror diverges from frozen split")
    except ERRORS as exc:
        issues.append(dict(kind="frozen_policy_verification_failed", detail=str(exc)))
        policy = None

    directories = set(path.parent for path in ONLINE.rglob("label_commit.json"))
    for stream in (COMPLETE, CENSORED, SNAPSHOTS):
        directories.update(path.parent for path in ONLINE.rglob(f"{Path(stream).stem}*.jsonl")
                           if path.name == stream or path.name.startswith(f"{Path(stream).stem}.part-"))
    directories = {directory for directory in directories if not (directory / "commit_ledger.json").exists()} | expanded
    legacy_dir, eligible_fingerprints, union = None, None, None
    keys_by_dir, census_by_dir = {}, {}
    if balanced:
        directories = set()
        try:
            union, legacy_dir, eligible_fingerprints = balanced_sources(balanced, hashes)
            directories = {balanced, legacy_dir}
        except ERRORS as exc:
            issues.append(dict(kind="unverified_balanced_union", detail=str(exc)))
    for directory in sorted(directories) if policy else ():
        run_complete, run_attempts = defaultdict(list), []
        try:
            census.append(read_run(directory, policy, hashes, run_complete, run_attempts, exclusions, names,
                                   expanded=bool(balanced) or directory in expanded, balanced=directory == balanced,
                                   eligible_fingerprints=eligible_fingerprints if directory == legacy_dir else None))
        except ERRORS as exc:
            issues.append(dict(kind="unverified_source", source=path_id(directory),
                               detail=str(exc)))
        else:
            if balanced:
                keys_by_dir[directory] = set(run_complete)
                census_by_dir[directory] = census[-1]
            attempts.extend(run_attempts)
            for key, observations in run_complete.items():
                complete[key].extend(observations)
    if balanced and union is not None:
        try:
            reconcile_balanced_union(balanced, legacy_dir, union, hashes, keys_by_dir, census_by_dir)
        except ERRORS as exc:
            issues.append(dict(kind="unreconciled_balanced_union", detail=str(exc)))

    states = []
    identity_observations = []
    tainted = {row["state_id"] for row in exclusions
               if row["reason"] in {"invalid_snapshot", "invalid_vector"} and isinstance(row["state_id"], str)}
    for key, members in sorted(complete.items()):
        members.sort(key=lambda state: (state["cohort"] != "production", state["source"],
                                        state["location"]["file"], state["location"]["start_byte"]))
        selected = coalesce(members)
        if not selected or len({state["split"] for state in members}) != 1:
            issues.append(dict(kind="canonical_state_conflict", state_id=key,
                               observations=[dict(source=row["source"], split=row["split"], digest=row["payload"],
                                                  **row["location"]) for row in members]))
            for row in members:
                exclude(exclusions, row["source"], COMPLETE, row["location"], dict(row, parent=row),
                        "conflicting_payload", "All observations of this key quarantined")
            continue
        if key in tainted:
            for row in members:
                exclude(exclusions, row["source"], COMPLETE, row["location"], dict(row, parent=row),
                        "quarantined_state", "Another committed observation failed validation")
            continue
        for row in members:
            row["attempt_row"]["retained"] = True
        selected["sources"] = sorted({row["source"] for row in members})
        selected["cohorts"] = sorted({row["cohort"] for row in members})
        identity_observations.extend(members)
        states.append(selected)
        for dupe in members[1:]:
            exclude(exclusions, dupe["source"], COMPLETE, dupe["location"], dict(dupe, parent=dupe),
                    "duplicate", f"Identical payload retained from {selected['source']}")
        if selected["split"] not in TRAIN | {"validation", "test"}:
            exclude(exclusions, selected["source"], COMPLETE, selected["location"], dict(selected, parent=selected),
                    "training_policy_excluded", selected["split"])

    issues.extend(count_overlaps(identity_observations, ("original_instance_id", "fingerprint", "trajectory_id",
                                          "state_id", "reference_context_id", "collection_operation_id")))
    if any(row["reason"] in {"invalid_jsonl", "unsafe_original_identity", "invalid_snapshot", "invalid_vector"}
           for row in exclusions):
        issues.append(dict(kind="invalid_committed_rows", evidence="invalid_or_excluded_records.csv"))
    for path, entry in sorted(hashes.items()):
        if not path.is_file() or data.a1.sha(path) != entry["sha256"]:
            issues.append(dict(kind="input_changed_during_audit", path=path_id(path)))
    attempt_counts = Counter(row["source"] for row in attempts)
    censor_counts = Counter(row["source"] for row in attempts if row["archive_stream"] == CENSORED)
    valid_counts = Counter(source for row in states for source in row["sources"])
    representative_counts = Counter(row["source"] for row in states)
    invalid_counts = Counter(row["source"] for row in exclusions
                             if row["reason"].startswith(("invalid", "unsafe")))
    for source in census:
        name = source["source"]
        source["attempts_with_verified_provenance"] = attempt_counts[name]
        source["censored_verified"] = censor_counts[name]
        source["distinct_valid_states"] = valid_counts[name]
        source["representatives"] = representative_counts[name]
        source["invalid_records"] = invalid_counts[name]
        source["unique_per_charged_wall_hour"] = (source["distinct_valid_states"] * 3600 / source["charged_wall_s"]
                                                   if source["charged_wall_s"] else None)
    assert len(states) == len({state["state_id"] for state in states})
    assert all(state["q_pe"] is None or state["q_star"] <= state["q_pe"] for state in states)

    groups = make_groups(states, attempts, census)
    if len(census) != len(directories) or not policy:
        overall = next(group for group in groups if group["dimension"] == "overall")
        overall["charged_wall_s"] = overall["unique_per_charged_wall_hour"] = None
    correlations = feature_summary(states, names)
    frozen_counts = Counter(policy.folds.values()) if policy else Counter()
    coverage = []
    for fold in sorted(set(frozen_counts) | {s["split"] for s in states} | TRAIN | {"validation", "test"}):
        subset = [s for s in states if s["split"] == fold]
        coverage.append(dict(split=fold, frozen_originals=frozen_counts[fold] if policy else None,
                             pe_originals=len({s["original_instance_id"] for s in subset}),
                             pe_fingerprints=len({s["fingerprint"] for s in subset}), pe_states=len(subset),
                             production_states=sum(s["cohort"] == "production" for s in subset)))
    training = training_records(states, issues)
    data_files = {path_id(p): entry for p, entry in sorted(hashes.items())}
    production_training = any(row["cohort"] == "production" and row["split"] in TRAIN for row in states)
    study = ("PENDING MORE REAL DATA" if not production_training or not all(any(
        row["production_states"] for row in coverage if row["split"] == split_name)
        for split_name in ("validation", "test")) else "PRODUCTION COVERAGE PRESENT / REVIEW SAMPLING")
    if balanced and training:
        study = "VERIFIED TRAINING DATA / NO FROZEN HOLDOUT LABELS"
    if issues:
        readiness = "FAIL_CLOSED"
    elif not training:
        readiness = "NO_TRAIN_LABELS"
    elif production_training:
        readiness = "REVIEW_REQUIRED"
    else:
        readiness = ("UNCLASSIFIED_TRAIN_LABELS" if any(row["cohort"] == "unclassified" for row in training)
                     else "PILOT_ONLY")
    write_json("training_union_manifest.json", dict(format="pe_e11_training_union_v1",
        status="FAIL_CLOSED" if issues else "VERIFIED_TRAINING_ONLY",
        study_status=study, training_readiness=readiness,
        frozen_split=dict(file=path_id(split), sha256=hashes.get(split, {}).get("sha256")),
        train_extension=path_id(extension) if extension else None, reserved_manifest=path_id(reserved) if reserved else None,
        provenance_manifest="audit_manifest.json", feature_schema=data.SCHEMA,
        source_policy="published_PE", replay_policy=data.POLICY, objective=data.OBJECTIVE,
        node_counting=data.COUNT, records=training, committed_files={
            row["file"]: data_files[row["file"]] for row in training}, issues=issues))
    write_csv("state_metrics.csv", [{**{k: v for k, v in row.items() if k not in
        {"correlations", "payload", "location", "attempt_row", "sources", "cohorts"}},
        "sources": "|".join(row["sources"]), "cohorts": "|".join(row["cohorts"]),
        **row["location"]} for row in states], STATE_COLUMNS)
    write_csv("invalid_or_excluded_records.csv", exclusions, EXCLUSION_COLUMNS)
    write_csv("source_census.csv", [dict(row, depth_selection=json.dumps(row["depth_selection"]))
                                    for row in census], ("source", "cohort"))
    write_csv("split_coverage.csv", coverage)
    write_csv("group_summary.csv", groups)
    write_csv("feature_correlations.csv", correlations)
    plotted, plot_error = plots(OUTPUT, states, groups, attempts)
    write_json("audit_manifest.json", dict(format="pe_e11_audit_v1", study_status=study, sources=census,
        inputs=data_files, input_hashes_rechecked=True, inputs_unchanged=not any(
            i["kind"] == "input_changed_during_audit" for i in issues), issues=issues, features=data.SCHEMA,
        settings=dict(online=path_id(ONLINE), frozen_split=path_id(split),
                      extension=path_id(extension) if extension else None,
                      reserved=path_id(reserved) if reserved else None, state_weighted=True,
                      percentiles="linear interpolation", baseline="first legal job in frozen PE order"),
        counts=dict(unique_complete=len(states), committed_complete=sum(s["committed_complete_rows"] for s in census),
                    committed_censored=sum(s["committed_censored_rows"] for s in census),
                    excluded=dict(Counter(row["reason"] for row in exclusions)), training_rows=len(training)),
        plots=plotted, plot_blocker=plot_error))
    render(OUTPUT, study, states, groups, correlations, census, coverage, exclusions, issues, training,
           plotted, plot_error, balanced=path_id(balanced) if balanced else None)
    print(f"{study} | {len(states)} unique complete | {len(training)} training rows | {len(issues)} integrity issues")
    return 2 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
