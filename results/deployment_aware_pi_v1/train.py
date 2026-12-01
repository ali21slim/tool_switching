"""Run one authorized deployment-aware training replica and verify its export."""

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time

import numpy as np

from audit import OUT, PI, freeze, read, require, run_cbb, sha
from collection import QUOTAS, ROSTERS, parent_instance, state_key, verify_vector
import run_pi_depth1_students_v1 as students

METHODS = ("mlp", "xgboost")
SEEDS = (42, 43, 44)
OPTIMIZED_RUN = os.environ.get("SSP_DEPLOYMENT_OPTIMIZED") == "1"
DATASET = OUT / "dataset" / ("deployment_aware_optimized" if OPTIMIZED_RUN else "deployment_aware") / "manifest.json"
PAPER = OUT / ("verification/build-pi/ssp_paper.exe" if os.name == "nt"
               else "verification/build-pi/ssp_paper")


def checked_dataset():
    manifest = read(DATASET)
    require(manifest["rosters_sha256"] == sha(ROSTERS), "Frozen dataset roster changed")
    if OPTIMIZED_RUN:
        require(manifest["optimized_config_sha256"] == sha(OUT / "configs/collection-optimized-frozen.json"),
                "Optimized collection configuration changed")
    roster_manifest = read(ROSTERS)
    protected = set(roster_manifest["protected_canonical_sha256"])
    originals = {}
    seen = set()
    result = {}
    counts = {}
    for split in ("train", "validation"):
        roster = {r["instance_id"]: r for r in roster_manifest["cohorts"][split]}
        counts[split] = Counter()
        states = []
        for item in manifest["splits"][split]:
            name = item["instance_id"]
            record = roster[name]
            relative = Path(item["path"])
            expected_directory = (DATASET.parent / split / name / "labels").relative_to(OUT)
            require(relative.parent == expected_directory
                    and relative.suffix == ".json" and len(relative.stem) == 64
                    and all(c in "0123456789abcdef" for c in relative.stem),
                    "Teacher record path differs from the frozen split")
            source = OUT / relative
            payload = source.read_bytes()
            require(item["sha256"] == hashlib.sha256(payload).hexdigest(), "Teacher record changed")
            loaded = json.loads(payload)
            require(loaded["instance_id"] == name, "Teacher original differs from frozen manifest")
            if name not in originals:
                require(split != "train" or record["canonical_sha256"] not in protected,
                        "Protected training original")
                instance = parent_instance(record)
                prep = read(source.parent.parent / "preprocess.json")["snapshot"]
                run_cbb.validate_snapshot(prep, instance, manifest["preprocessing"])
                originals[name] = instance, prep, split
            instance, snapshot, prior_split = originals[name]
            require(split == prior_split and loaded["snapshot_id"] == snapshot["sha256"],
                    "Split or snapshot mismatch")
            state = loaded["state"]
            label = verify_vector(loaded["label"], state)
            key, _ = state_key(state, record, snapshot, instance)
            require(key == loaded["state_key"] == source.stem and key not in seen, "Duplicate teacher state")
            seen.add(key)
            r = state["remaining_n"]
            counts[split][r] += 1
            states.append(students.State(key, name, record["family"], record["canonical_sha256"],
                                         state["prefix"], state["remaining"], state["PI_job"],
                                         np.array([c["Q1"] for c in label["Q1"]], dtype=np.int64),
                                         np.array(label["features"], dtype=np.float64)))
        require(counts[split] and all(counts[split][r] <= quota for r, quota in QUOTAS[split].items()),
                f"Invalid frozen quota accounting for {split}")
        result[split] = states
    require(counts["train"] == QUOTAS["train"], "Exact training quotas are required before training")
    return result, manifest


def report_training_splits(splits, models, *, destination, baseline="pi"):
    """Reuse the historical metrics without opening a solver test cohort."""
    records = []
    timings = {}
    for split in ("train", "validation"):
        states = splits[split]
        choices = {baseline: [state.pi for state in states],
                   "depth1_reference": [students.pick(state.remaining, state.pi, state.q, False)
                                        for state in states]}
        for method, (model, scaler) in models.items():
            choices[method], timings[f"{split}/{method}"] = students.actions(method, states, model, scaler)
        families = sorted({state.family for state in states})
        for band, lo, hi in (("all", 2, 13), ("2-4", 2, 4), ("5-6", 5, 6),
                             ("7-10", 7, 10), ("11-13", 11, 13)):
            for family in ("all", *families):
                indices = [i for i, state in enumerate(states)
                           if lo <= len(state.q) <= hi and (family == "all" or state.family == family)]
                for method, actions in choices.items():
                    records.append(dict(method=method, split=split, remaining_bin=band, family=family,
                                        **students.metrics([states[i] for i in indices],
                                                           [actions[i] for i in indices])))
    students.csv_save(destination / "offline_metrics.csv", records)
    students.save(destination / "offline_prediction_seconds.json", timings)


def materialized_dataset():
    """Share one audited training input between the six independent fits."""
    cache = DATASET.parent / "verified-training-input"
    metadata = cache / "metadata.json"
    tensors = cache / "features-and-costs.npz"
    identity = dict(manifest_sha256=sha(DATASET), rosters_sha256=sha(ROSTERS),
                    validator_sha256=sha(Path(__file__).resolve()))
    if not metadata.exists():
        splits, manifest = checked_dataset()
        cache.mkdir(exist_ok=True)
        arrays = {}
        records = {}
        for split, states in splits.items():
            arrays[f"{split}_x"], arrays[f"{split}_q"] = students.flat(states)
            records[split] = [dict(key=record.key, instance=record.instance, family=record.family,
                                   sha=record.sha, prefix=record.prefix, remaining=record.remaining,
                                   pi=record.pi) for record in states]
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as scratch:
            staging = Path(scratch.name)
            np.savez(scratch, **arrays)
            scratch.flush()
            os.fsync(scratch.fileno())
        try:
            os.replace(staging, tensors)
        finally:
            staging.unlink(missing_ok=True)
        freeze(metadata, dict(identity=identity, arrays_sha256=sha(tensors), records=records))
        return splits, manifest
    saved = read(metadata)
    require(saved["identity"] == identity and saved["arrays_sha256"] == sha(tensors),
            "Materialized training input or verification source changed")
    splits = {}
    with np.load(tensors, allow_pickle=False) as arrays:
        for split, items in saved["records"].items():
            features, costs = arrays[f"{split}_x"], arrays[f"{split}_q"]
            states = []
            position = 0
            for item in items:
                end = position + len(item["remaining"])
                states.append(students.State(**item, q=costs[position:end], x=features[position:end]))
                position = end
            require(position == len(features) == len(costs), "Cached training input dimensions differ")
            splits[split] = states
    return splits, read(DATASET)


def run(method, seed):
    started = time.perf_counter()
    splits, dataset = materialized_dataset()
    students.SEED = seed
    historical = read(OUT / "manifests/audit-v1.json")["historical_models"]["pi_depth1_students_expanded_v1"]
    if method == "xgboost":
        students.THREADS = historical["models"][method]["training_parameters"]["n_jobs"]
    output = OUT / f"models/deployment_aware/{method}/seed_{seed}"
    config = dict(method=method, seed=seed, dataset_sha256=sha(DATASET), trainer_sha256=sha(Path(students.__file__)),
                  wrapper_sha256=sha(Path(__file__).resolve()), native_verifier_sha256=sha(PAPER))
    freeze(output / "inputs.json", config)
    finished = output / "complete.json"
    if finished.exists():
        require(all(sha(output / path) == digest for path, digest in read(finished)["outputs"].items()),
                "A completed training artifact changed")
        return
    # The training command runs one replica per interpreter so PyTorch's
    # inter-op threading setup and all random seeds start in a clean process.
    attempt = output / f"attempt-{time.time_ns()}"
    data_description = dict(feature_names=students.FEATURE_NAMES, dataset_sha256=sha(DATASET),
                            split_counts={split: {"states": len(rows), "instances": len({s.instance for s in rows})}
                                          for split, rows in splits.items()})
    # Historical fitting and checkpoint selection are reused. Its offline
    # report expects a historical test split, so this experiment emits metrics
    # only for the two frozen training-stage splits.
    students.offline = report_training_splits
    failures = students.train(splits, data_description, destination=attempt, methods=(method,))
    require(not failures, f"Training failed: {failures}")
    trained = read(attempt / f"training_{method}.json")
    actual = dict(trained["parameters"])
    expected = dict(historical["models"][method]["training_parameters"])
    for name in ("seed", "random_state", "best_epoch"):
        actual.pop(name, None)
        expected.pop(name, None)
    require(trained["seed"] == seed and actual == expected, "Authoritative training recipe drifted")
    models = students.load_models(destination=attempt, methods=(method,))
    catalog = students.catalog_instances()
    students.compare_native(PAPER, splits, catalog, models, destination=attempt)
    # Check the unchanged inference policy beyond the label collection window
    # using shortened prefixes of training originals only.
    extrapolation = []
    for state in splits["train"]:
        prefix = state.prefix[:2]
        row = catalog[state.instance]
        if int(row["n_jobs"]) - len(prefix) <= 13 or any(
                sample["original"] == state.instance for sample in extrapolation):
            continue
        response, _ = students.native(PAPER, "student_validate", PI / row["normalized_path"], method,
                                      destination=attempt, states=[prefix])
        require(response["status"] == "COMPLETE", "Extrapolation verification failed")
        native = response["states"][0]
        scores = students.framework_scores(method, *models[method], np.asarray(native["features"]))
        tolerance = 1e-6 if method == "xgboost" else 1e-9
        require(np.allclose(scores, native["scores"], rtol=tolerance, atol=tolerance)
                and native["chosen"] == students.pick(native["remaining"], native["PI_job"], scores,
                                                      method == "mlp"), "Extrapolation score or action differs")
        extrapolation.append(dict(original=state.instance, r=len(native["remaining"]), chosen=native["chosen"]))
        if len(extrapolation) == 12:
            break
    require(extrapolation, "A training-only extrapolation sample is required")
    freeze(attempt / "extrapolation_parity.json", extrapolation)
    freeze(finished, dict(attempt=attempt.name, duration_seconds=time.perf_counter() - started,
                          outputs={p.relative_to(output).as_posix(): sha(p) for p in attempt.rglob("*") if p.is_file()}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("method", choices=METHODS)
    parser.add_argument("seed", choices=SEEDS, type=int)
    args = parser.parse_args()
    run(args.method, args.seed)
