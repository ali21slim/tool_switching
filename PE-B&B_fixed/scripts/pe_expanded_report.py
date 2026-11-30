"""Write campaign summaries from committed data and frozen enrollment."""
from collections import Counter, defaultdict
import csv
import json
import os
from tempfile import NamedTemporaryFile

from pe_expanded_campaign import COMPLETE, CENSORED, OPERATIONS, QUARANTINE, SOURCE, PIPELINE, shared
from pe_depth1_store import percentile
import pe_depth1_data as data
from pe_e11_metrics import quantities


def atomic_text(path, write):
    with NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=path.parent, delete=False) as stream:
        temporary = path.with_name(os.path.basename(stream.name))
        try:
            write(stream)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        shared.replace_with_retry(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def csv_file(path, rows, fields):
    def write(stream):
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: json.dumps(value, sort_keys=True) if isinstance(value, (dict, list)) else value
                             for key, value in row.items()})
    atomic_text(path, write)


def distributions(values):
    return dict(n=len(values), **{f"p{p}": percentile(values, p / 100) if values else None for p in (50, 90, 95)})


def report(out, enrollment, store, quotas, status, charged):
    complete = list(store.valid.values())
    censored = store.records[CENSORED]
    quarantined = store.records[QUARANTINE]
    invocations = store.records["invocations.jsonl"]
    operations = store.records[OPERATIONS]
    begins = [row for row in operations if row["event"] == "begin"]
    collects = [row["collection"] for row in operations if row["event"] == "end" and "collection" in row]
    all_attempts = (store.records[COMPLETE] + [row for row in censored if row["failure_reason"] != "VALIDATION_FAILED"]
                    + [row["observation"] for row in quarantined
                       if row["reason"] in {"CONFLICT", "DUPLICATE", "INVALID_VECTOR"}])
    vectors_by_depth = defaultdict(list)
    for row in all_attempts:
        vectors_by_depth[row["r"]].append(row)
    stats = [quantities([candidate["Q_PE"] for candidate in row["candidates"]], 0) for row in complete]
    metrics = ("gain", "pe_agrees", "all_equal", "multiple_minimizers",
               "near_0_fraction", "near_5_fraction", "near_10_fraction", "near_20_fraction",
               "gain_gt_0", "gain_gt_5", "gain_gt_10", "gain_gt_25", "gain_gt_50")
    shares = {key: sum(row[key] for row in stats) / len(stats) if stats else None for key in metrics}
    shares["gain_distribution"] = distributions([row["gain"] for row in stats])
    depth_times = {}
    for depth in quotas:
        measured = vectors_by_depth[depth]
        depth_times[str(depth)] = {field: distributions([row[field] for row in measured if row.get(field) is not None])
            for field in ("native_vector_total_wall_s", "native_search_cpu_s", "native_search_cpu_cycles")}
    grouped = {}
    for dimension in ("family", "n", "r", "trajectory_source"):
        for name, rows in (("complete", complete), ("censored", censored)):
            grouped[f"{dimension}_{name}"] = dict(Counter(str(row.get(dimension, row["parent"].get(dimension)))
                                                           for row in rows))

    coverage = []
    for parent in enrollment["parents"]:
        key = parent["parent_id"]
        for r, quota in quotas.items():
            bucket = key, r
            applicable = r <= parent["n"]
            actual = store.bucket_complete[bucket]
            collection = store.collections.get(bucket, {}).get("collection", {})
            outcome = ("UNAVAILABLE" if not applicable else "QUOTA_MET" if actual >= quota else
                       collection.get("status") or "NOT_STARTED")
            coverage.append(dict(parent_id=key, family=parent["family"], n=parent["n"], r=r,
                                 quota=quota if applicable else 0, complete=actual,
                                 attempts=store.bucket_attempts[bucket], captured=len(store.by_bucket.get(bucket, {})),
                                 shortfall=quota - actual if applicable else 0, outcome=outcome))
    shortfalls = [row for row in coverage if row["shortfall"]]
    missing = {dimension: sorted({str(row[dimension]) for row in coverage if row["quota"]} -
                                  grouped[f"{dimension}_complete"].keys()) for dimension in ("family", "n", "r")}
    missing["r"] = sorted(set(missing["r"]) | (set(map(str, quotas)) - grouped["r_complete"].keys()), key=int)
    failures = dict(Counter(row["reason"] for row in quarantined))
    status_counts = dict(Counter(row["failure_reason"] for row in censored))
    timings = dict(collection_search_s=sum(row.get("search_wall_s", 0) for row in collects),
                   collection_snapshot_s=sum(row.get("snapshot_s", 0) for row in collects),
                   native_evaluation_wall_s=sum(row.get("native_vector_total_wall_s") or 0 for row in all_attempts),
                   native_candidate_search_s=sum(row.get("native_search_wall_s") or 0 for row in all_attempts),
                   native_accounted_search_cpu_s=sum(row.get("native_search_cpu_s") or 0 for row in all_attempts),
                   native_search_cpu_cycles=sum(row.get("native_search_cpu_cycles") or 0 for row in all_attempts),
                   unmeasured_native_cpu_intervals=sum(row.get("native_search_cpu_s") is None for row in all_attempts),
                   queue_wait_s=sum(row["snapshot_queue_wait_s"] for row in begins),
                   controller_dispatch_s=sum(row["dispatch_wall_s"] for row in invocations),
                   collection_serialization_s=sum(row.get("serialize_s", 0) for row in collects),
                   archive_serialization_s=sum(row["serialization_s"] for row in invocations),
                   archive_commit_s=sum(row["archive_commit_wall_s"] for row in invocations))
    eligible = len(enrollment["parents"])
    excluded = Counter(row["reason"] for row in enrollment["source_census"] if not row["enrolled"])
    independent = len({row["parent"]["parent_id"] for row in complete})
    readiness = ("NEEDS_MORE_COLLECTION_OR_INTEGRITY_REVIEW"
                 if not complete or shortfalls or any(failures.get(reason) for reason in
                     ("CONFLICT", "INVALID_VECTOR", "INVALID_SNAPSHOT"))
                 else "TRAIN_COVERAGE_TARGETS_MET_PENDING_E11_REVIEW")
    summary = dict(status=status, eligible_originals=eligible, excluded_catalog_originals=sum(excluded.values()),
        independent_complete_originals=independent, completed=len(complete), censored=len(censored),
        candidate_evaluations=sum(len(row.get("candidates", ())) for row in all_attempts),
        source=SOURCE, pipeline_variant=PIPELINE,
        shortfall_buckets=len(shortfalls), missing_coverage=missing, exclusion_reasons=dict(excluded),
        censor_reasons=status_counts, quarantine_counts=failures, groups=grouped,
        collection_outcomes=dict(Counter(row["status"] for row in collects)),
        teacher=shares, timing_by_r=depth_times, timing=timings, training_readiness=readiness)
    csv_file(out / "source_census.csv", enrollment["source_census"], (
        "original_instance_id", "parent_id", "fingerprint", "family", "n", "catalog_split", "frozen_split",
        "enrolled", "reason", "frozen_assignments", "aliases"))
    csv_file(out / "parent_depth_coverage.csv", coverage, (
        "parent_id", "family", "n", "r", "quota", "complete", "attempts", "captured", "shortfall", "outcome"))
    features = ["# PE E11 pre-child features", "", f"Feature version `{data.VERSION}`.",
                f"Schema SHA-256 `{data.SCHEMA['sha256']}`.",
                "Each row is an unnormalized int64 vector, aligned with the frozen reference order.", ""]
    features.extend(f"{index}. `{name}` — {definition}" for index, (name, definition) in enumerate(
        data.SCHEMA["features"], 1))
    atomic_text(out / "feature_dictionary.md", lambda stream: stream.write("\n".join(features) + "\n"))
    charged_s = charged()
    summary["charged_wall_s"] = charged_s
    lines = [
        "# Expanded PE Depth-1 run review", "",
        f"- Stop status `{status}`.",
        f"- {eligible} enrolled originals and {sum(excluded.values())} excluded catalog originals.",
        f"- {len(complete)} unique complete vectors from {independent} independent originals.",
        f"- {len(censored)} censored vectors and {summary['candidate_evaluations']} recorded candidate evaluations.",
        f"- {len(shortfalls)} applicable parent/depth buckets below quota.",
        f"- {charged_s:.3f} seconds of charged campaign wall time through report preparation.",
        f"- Training readiness `{readiness}`.", "",
        "Original-order trajectories use the input-order incumbent. They contain zero post-preprocessing C-B&B states.",
        "The historical pilot supplied 72 unique complete states from four independent originals.", "",
        "See `source_census.csv` for each original and its eligibility reason.",
        "See `parent_depth_coverage.csv` for quota completion and shortfalls.",
        "CPU seconds omit intervals below the Windows accounting resolution. CPU cycles are reported independently.",
        "Summed worker intervals can overlap. The final campaign charge is recorded in `budget.json`.", ""]
    for title, fields in (("Exclusion reasons", excluded), ("Coverage", grouped), ("Missing coverage", missing),
                          ("Censor reasons", status_counts), ("Duplicate and conflict counts", failures),
                          ("Teacher gain and agreement", shares), ("Timing by depth", depth_times),
                          ("Timing totals", timings)):
        lines += [f"## {title}", "", "| Group or metric | Value |", "| --- | --- |"]
        lines.extend(f"| {key} | `{json.dumps(value, sort_keys=True)}` |" for key, value in fields.items())
        lines.append("")
    atomic_text(out / "RUN_REVIEW.md", lambda stream: stream.write("\n".join(lines)))
    shared.durable_save(out / "summary.json", summary)
    return summary
