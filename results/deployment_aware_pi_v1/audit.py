"""Recover and verify experiment identities without reading evaluation outcomes."""

from collections import Counter, defaultdict, deque
import csv
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import random
import shutil
import subprocess
import sys
import tempfile

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[1]
PI = ROOT / "PI-B&B"
RESULTS = PI / "results"
STUDENTS = RESULTS / "pi_depth1_students_v1"
EXPANDED = RESULTS / "pi_depth1_students_expanded_v1"
BALANCED = PI / "results_1/pi_depth1_dataset_v1/online/balanced_15h_v1"
ROUTER = ROOT / "router"
SPEC_HASH = "e60c04b01306f8eb80aee1b0b171e9c28eb40b846356efd6fdcfc5acd4a0361e"

sys.path[:0] = [str(PI / "scripts"), str(ROUTER)]
from prepare_benchmarks import canonical_bytes, read_canonical
from run_pi_depth1_cross_size_2h_v1 import exclusions as prior_exclusions
from run_pi_depth1_students_v1 import archive_paths
import run_cbb


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def freeze(path, value):
    content = (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()
    if path.exists():
        require(path.read_bytes() == content, f"Frozen evidence differs: {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        pending = Path(stream.name)
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.replace(pending, path)
    finally:
        pending.unlink(missing_ok=True)


def checked_catalog():
    catalog = {}
    group_index = defaultdict(set)
    for row in rows(PI / "data/catalog.csv"):
        name = row["instance_id"]
        content = (PI / row["normalized_path"]).read_bytes()
        n, m, c, requirements = read_canonical(content)
        canonical = canonical_bytes(n, m, c, requirements)
        canonical_hash = hashlib.sha256(canonical).hexdigest()
        require(name not in catalog and content == canonical
                and canonical_hash == row["canonical_sha256"]
                and (n, m, c) == tuple(int(row[key]) for key in ("n_jobs", "n_tools", "capacity")),
                f"Canonical catalog identity mismatch: {name}")
        raw = ROOT / row["source_relative_path"]
        if raw.is_file():
            require(sha(raw) == row["raw_sha256"], f"Raw source mismatch: {name}")
        native = run_cbb.identity(dict(parent_id=name, family=row["family"],
                                       n=n, m=m, c=c, requirements=requirements))
        record = dict(row, n_jobs=n, n_tools=m, capacity=c, fingerprint=native["fingerprint"])
        catalog[name] = record
        group_index[canonical_hash].add(name)
    return catalog, group_index


def checked_cohort(entries, catalog, expected):
    names = []
    for row in entries:
        name = row["instance_id"]
        require(catalog[name]["canonical_sha256"] == row["canonical_sha256"],
                f"Historical benchmark identity mismatch: {name}")
        names.append(name)
    require(len(names) == len(set(names)) == expected, f"Expected {expected} distinct benchmark IDs")
    return names


def historical_models(preferred):
    models = {}
    for variant in (EXPANDED, STUDENTS):
        metadata = read(variant / "data_manifest.json")
        benchmark = read(variant / "solver_benchmark_manifest.json")
        families = {}
        for method, filenames in (
            ("mlp", ("mlp.pt", "mlp_scaler.joblib", "mlp.sspmodel")),
            ("xgboost", ("xgboost.xgb.json", "xgboost.sspmodel")),
        ):
            training = read(variant / f"training_{method}.json")
            artifacts = {filename: sha(variant / "models" / filename) for filename in filenames}
            require(artifacts[f"{method}.sspmodel"] == training["portable_sha256"]
                    == benchmark["model_sha256"][method]
                    and training["feature_names"] == metadata["feature_names"]
                    and len(metadata["feature_names"]) == 31
                    and training["seed"] == 42,
                    f"Historical artifact or feature mismatch: {variant.name}/{method}")
            families[method] = {"artifacts": artifacts, "training_parameters": training["parameters"],
                                "direction": training["direction"],
                                "train_only_standard_scaling": training["train_only_standard_scaling"]}
        models[variant.name] = {"models": families, "data": metadata["split_counts"],
                                "path": variant.relative_to(ROOT).as_posix()}
    method = preferred["method"]
    require(models[EXPANDED.name]["models"][method]["artifacts"][f"{method}.sspmodel"]
            == preferred["sha256"], "Expanded historical export differs from C-B&B history")
    return models


def available(path, expected=None):
    if not path.is_file():
        parts = archive_paths(path) if path.name == "completed_labels.jsonl" else []
        if not parts:
            return {"status": "missing", "expected_sha256": expected}
        digest = hashlib.sha256()
        for part in parts:
            with part.open("rb") as stream:
                while block := stream.read(1024 * 1024):
                    digest.update(block)
        return {"status": "present_as_parts" if digest.hexdigest() == expected else "hash_differs",
                "sha256": digest.hexdigest(), "expected_sha256": expected,
                "parts": {part.name: sha(part) for part in parts}}
    digest = sha(path)
    return {"status": "present" if not expected or digest == expected else "hash_differs",
            "sha256": digest, "expected_sha256": expected, "bytes": path.stat().st_size}


def choose_fresh(catalog, excluded, groups):
    """Round-robin metadata strata, starting with 15, 20, 25 and 30+ jobs."""
    excluded_groups = {catalog[name]["canonical_sha256"] for name in excluded}
    buckets = defaultdict(list)
    for digest, names in sorted(groups.items()):
        if digest in excluded_groups:
            continue
        name = min(names)
        row = catalog[name]
        n = row["n_jobs"]
        size = 30 if n >= 30 else n
        if size in (15, 20, 25, 30):
            buckets[size, row["family"]].append(name)
    rng = random.Random(42)
    for names in buckets.values():
        rng.shuffle(names)
    order = deque((key, deque(names)) for key, names in sorted(buckets.items()))
    selected = []
    while order and len(selected) < 40:
        key, names = order.popleft()
        selected.append(names.popleft())
        if names:
            order.append((key, names))
    return selected


def main():
    catalog, groups = checked_catalog()
    cbb_path = ROUTER / "results/cbb_students_v1/benchmark_manifest.json"
    solo_path = ROUTER / "results/cbb_pi_only_v1/benchmark_manifest.json"
    old_cbb, old_solo = read(cbb_path), read(solo_path)
    require(sha(cbb_path) == old_solo["previous_cbb_manifest_sha256"],
            "Historical C-B&B and PI-only manifests disagree")
    early_benchmark = read(STUDENTS / "solver_benchmark_manifest.json")
    roster = {}
    for label, count in (("frozen_e11", 100), ("cross_size", 14)):
        roster[label] = checked_cohort(
            [row for row in old_cbb["cohort"] if row["cohort"] == label], catalog, count)
    roster["independent_holdout"] = checked_cohort(
        [row for row in old_solo["cohort"] if row["cohort"] == "fresh_holdout"], catalog, 16)
    require(set(roster["frozen_e11"]) == set(early_benchmark["original_instances"]),
            "Historical E11 roster differs across manifest versions")
    cross_path = RESULTS / "pi_depth1_cross_size_2h_v1"
    cross_rows = rows(cross_path / "cohort.csv") + rows(cross_path / "cohort_extension.csv")
    require(set(checked_cohort(cross_rows, catalog, 14)) == set(roster["cross_size"]),
            "Cross-size membership differs across manifests")

    split_path = RESULTS / "pi_depth1_dataset_v1/e11_audit/split_assignments.csv"
    splits = {}
    for row in rows(split_path):
        name, split = row["original_instance_id"], row["split"]
        require(name in catalog and splits.setdefault(name, split) == split,
                f"Conflicting frozen original assignment: {name}")
    require(Counter(splits.values()) == {"train": 472, "validation": 102, "test": 100}
            and {name for name, split in splits.items() if split == "test"} == set(roster["frozen_e11"]),
            "Unexpected historical E11 split")

    enrollment_path = BALANCED / "parent_eligibility.json"
    enrollment = read(enrollment_path)
    historical_train = set()
    for key in ("original_train", "train_extension"):
        for row in enrollment[key]:
            name = row["parent_id"]
            record = catalog[name]
            require(row["parent_sha"] == record["canonical_sha256"]
                    and row["input_fingerprint"] == record["fingerprint"],
                    f"Enrolled historical PI identity mismatch: {name}")
            historical_train.add(name)
    old_ids, old_hashes, sources = prior_exclusions(catalog, early_benchmark)
    inspected_ids = (set(old_ids) & catalog.keys()) | set(splits) | historical_train
    inspected_ids.update(name for name, row in catalog.items()
                         if row["canonical_sha256"] in old_hashes or row["fingerprint"] in old_hashes)
    for path in sorted((ROOT / "investigation").glob("*/manifest.json")):
        for row in read(path)["originals"]:
            name = row["instance_id"]
            require(catalog[name]["canonical_sha256"] == row["canonical_sha256"],
                    f"Investigation identity mismatch: {path.name}/{name}")
            inspected_ids.add(name)
        sources[path.relative_to(ROOT).as_posix()] = sha(path)
    pe_data = ROOT / "PE-B&B/results/pe_depth1_students_v1/data_manifest.json"
    pe_roles = read(pe_data)["internal_partitions"]
    pe_seen = set(pe_roles)
    inspected_ids.update(name for name, row in catalog.items() if row["fingerprint"] in pe_seen)
    older_split_path = RESULTS / "pi_depth1_mlp_campaign_v1/split_manifest.json"
    older_split = read(older_split_path)
    older_roles = older_split["parent_assignments"]
    older_protected = {digest for digest, role in older_roles.items() if role != "TRAIN"}
    older_protected.update(older_split["historical_quarantine"])
    inspected_ids.update(name for name, row in catalog.items() if row["canonical_sha256"] in older_roles)
    observed_test = set().union(*map(set, roster.values()))
    roster["fresh_holdout"] = choose_fresh(catalog, inspected_ids | observed_test, groups)
    all_test = observed_test | set(roster["fresh_holdout"])
    test_groups = {catalog[name]["canonical_sha256"] for name in all_test}
    test_groups.update(digest for digest, role in older_roles.items() if role == "TEST")
    test_groups.update(row["canonical_sha256"] for row in catalog.values()
                       if pe_roles.get(row["fingerprint"]) == "test")
    valid_ids = {name for name, split in splits.items() if split == "validation"}
    roster["validation"] = sorted(name for name in valid_ids
                                  if catalog[name]["canonical_sha256"] not in test_groups)
    protected = test_groups | {catalog[name]["canonical_sha256"] for name, row in catalog.items()
                               if name in valid_ids or row["split"] in ("validation", "test")
                               and splits.get(name) != "train"}
    protected.update(older_protected)
    protected.update(row["canonical_sha256"] for row in catalog.values()
                     if pe_roles.get(row["fingerprint"]) == "validation")
    training = historical_train | {name for name, split in splits.items() if split == "train"}
    train_groups = set()
    roster["train"] = []
    excluded_train = {}
    for name in sorted(training, key=lambda name: (splits.get(name) != "train", name)):
        digest = catalog[name]["canonical_sha256"]
        if digest in protected or digest in train_groups:
            excluded_train[name] = "protected_role" if digest in protected else "canonical_duplicate"
        else:
            roster["train"].append(name)
            train_groups.add(digest)
    require(not train_groups & protected and len(roster["validation"]) == len({
        catalog[name]["canonical_sha256"] for name in roster["validation"]}), "Split alias leak")

    recorded = old_cbb["preprocessing"]
    active = run_cbb.source_config(recorded["t_max"], recorded["hgs"])
    require(active["memo_limit"] == recorded["memo_limit"] == 10_000_000
            and old_cbb["memory_limit_bytes"] == 8 * 1024**3
            and {k: v for k, v in active.items() if k != "source_sha256"}
            == {k: v for k, v in recorded.items() if k != "source_sha256"},
            "Active preprocessing configuration differs from historical configuration")
    fitted = historical_models(old_cbb["models"]["PI"])
    data_path = EXPANDED / "data_manifest.json"
    historical_data = read(data_path)
    archives = {str(path): available(PI / path, digest)
                for path, digest in historical_data["hashes"].items()}
    for name, expected in (("training_union_manifest.json", historical_data["union_sha256"]),
                           ("parent_eligibility.json", historical_data["enrollment_sha256"])):
        archive = available(BALANCED / name, expected)
        require(archive["status"] == "present", f"Pinned historical input differs: {name}")
        archives[(BALANCED / name).relative_to(ROOT).as_posix()] = archive
    archived_pair = ROUTER / "results/cbb_students_v1/pairs"
    updated_sources = {str(path.relative_to(ROOT).as_posix()): sha(path) for path in (
        PI / "data/catalog.csv", cbb_path, solo_path, split_path, enrollment_path,
        pe_data, older_split_path, cross_path / "cohort.csv", cross_path / "cohort_extension.csv")}
    for folder in (ROUTER / "native", PI / "src/paper_ssp", ROOT / "PE-B&B/src"):
        updated_sources.update({path.relative_to(ROOT).as_posix(): sha(path)
                                for path in folder.rglob("*") if path.is_file()})
    for path in (ROUTER / "run_cbb.py", ROOT / "investigation/replay.py",
                 ROOT / "investigation/verify.py", PI / "scripts/run_pi_depth1_students_v1.py",
                 ROOT / "scripts/run_ssp_students.py", PI / "scripts/campaign_resources.py"):
        updated_sources[path.relative_to(ROOT).as_posix()] = sha(path)
    freeze(OUT / "manifests/rosters-v1.json", {
        "cohorts": {label: [catalog[name] for name in names] for label, names in roster.items()},
        "historical_e11_roles": splits, "excluded_training": excluded_train,
        "excluded_historical_validation": sorted(valid_ids - set(roster["validation"])),
        "protected_canonical_sha256": sorted(protected), "fresh_seed": 42,
        "fresh_pool_rule": "40 originals in round-robin size/family strata, excluding inspected IDs and aliases",
        "cohort_overlaps": {f"{left}/{right}": sorted(
            {catalog[name]["canonical_sha256"] for name in roster[left]}
            & {catalog[name]["canonical_sha256"] for name in roster[right]})
            for left in roster for right in roster if left < right},
        "canonical_duplicate_groups": {digest: sorted(names) for digest, names in groups.items() if len(names) > 1},
    })
    freeze(OUT / "manifests/audit-v1.json", {
        "revision": git("rev-parse", "HEAD"), "spec_sha256": SPEC_HASH,
        "tracked_diff": git("status", "--porcelain=v1", "--untracked-files=no"),
        "catalog_count": len(catalog), "roster_counts": {label: len(names) for label, names in roster.items()},
        "historical_data_availability": archives, "historical_cbb_pair_count": len(list(archived_pair.glob("*.json"))),
        "historical_models": fitted, "historical_preprocessing": recorded, "active_preprocessing": active,
        "artifact_sha256": {**sources, **updated_sources},
        "environment": {"platform": platform.platform(), "machine": platform.machine(),
                        "cpu": os.environ.get("PROCESSOR_IDENTIFIER"),
                        "logical_cpus": os.cpu_count(), "python": platform.python_version(),
                        "compiler": subprocess.check_output(["g++", "--version"], text=True).splitlines()[0],
                        "dependencies": {package: importlib.metadata.version(package)
                                         for package in ("cmake", "ninja", "torch", "xgboost", "numpy", "psutil")}},
    })
    print({label: len(names) for label, names in roster.items()})
    print(f"Free disk: {shutil.disk_usage(ROOT).free:,} bytes")


if __name__ == "__main__":
    main()
