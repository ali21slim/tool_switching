"""Collect with an optimized teacher, deterministic quota order, and bounded workers."""

from collections import Counter, defaultdict, deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, as_completed, wait
import os
import time

import psutil

from audit import OUT, freeze, read, require, run_cbb, sha
from campaign import balanced_order, invoke, select_labels
from campaign_resources import CampaignMemory
from collection import (
    AUDIT, BUCKETS, CAPS, EXT, MEMORY, QUOTAS, ROSTERS,
    Budget, BudgetExpired, final_result, parent_instance, stage, state_key, verify_vector,
)
from run_pi_depth1_dataset_a2_v1 import writer

BASE = OUT / "dataset/deployment_aware"
DATASET = OUT / "dataset/deployment_aware_optimized"
WORKER = OUT / f"verification/build-collector-fast/ssp_deployment_pi_fast{EXT}"
PARITY = OUT / "verification/optimized-collector-parity.json"
CONFIG = OUT / "configs/collection-optimized-frozen.json"
REPLAY_MEMORY = 2 * 1024**3


def legacy_plan():
    return read(OUT / "configs/collection-frozen.json")


def freeze_config():
    evidence = read(PARITY)
    require(evidence["worker_sha256"] == sha(WORKER) and evidence["status"] == "pass",
            "Optimized teacher lacks verified parity")
    cfg = legacy_plan()
    resources = psutil.virtual_memory()
    if CONFIG.is_file():
        plan = read(CONFIG)
        require(plan["worker_sha256"] == sha(WORKER) and plan["parity_sha256"] == sha(PARITY)
                and plan["original_config_sha256"] == sha(OUT / "configs/collection-frozen.json")
                and plan["scheduler_sha256"] == sha(OUT / "fast_campaign.py"),
                "Optimized campaign resume identity differs")
        return plan
    cores = psutil.cpu_count()
    available = int(resources.available * .72)
    workers = min(8, max(1, cores - 4), max(1, (available - 1024**3) // REPLAY_MEMORY))
    require(workers >= 2, "Insufficient resources for the optimized campaign")
    plan = dict(worker_sha256=sha(WORKER), parity_sha256=sha(PARITY),
                scheduler_sha256=sha(OUT / "fast_campaign.py"),
                original_config_sha256=sha(OUT / "configs/collection-frozen.json"),
                rosters_sha256=sha(ROSTERS), workers=workers, replay_memory_bytes=REPLAY_MEMORY,
                discovered_train_reused=True,
                scheduling="fixed bucket order, continuous dispatch, round-robin originals, deterministic reservations",
                bucket_order=[13, 12, 11, 10, *range(2, 10)],
                machine=dict(cores=cores, memory_total=resources.total, memory_available=resources.available),
                original_start=read(BASE / "train/start.json")["utc_epoch"])
    freeze(CONFIG, plan)
    return plan


def unchanged_discovery(output, roster, config, budget):
    evidence = {}
    missing = []
    for row in roster:
        name = row["instance_id"]
        old = BASE / output.name / name
        folder = output / name
        if (old / "coverage.json").is_file():
            evidence[name] = {}
            for filename in ("coverage.json", "preprocess.json", "discovery.json"):
                path = old / filename
                if path.is_file():
                    freeze(folder / filename, read(path))
                    evidence[name][filename] = sha(path)
        elif not (folder / "coverage.json").exists():
            missing.append(row)
    freeze(output / "reused-discovery.json", evidence)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = {executor.submit(invoke, original, output, config, budget):
                   original["instance_id"] for original in missing}
        for future in as_completed(futures):
            freeze(output / futures[future] / "coverage.json", future.result())


def queue_states(output, roster, config):
    parents = {}
    work = defaultdict(dict)
    charged = 0.
    for row in roster:
        name = row["instance_id"]
        original = output / name
        for filename in ("preprocess.json", "discovery.json"):
            path = original / filename
            if path.is_file():
                charged += read(path)["diagnostics"]["wall_seconds"]
        if not (original / "discovery.json").exists():
            continue
        instance = parent_instance(row)
        prep = read(original / "preprocess.json")
        discovery = read(original / "discovery.json")
        snapshot = run_cbb.validate_snapshot(prep["snapshot"], instance, config["preprocessing"])
        require(discovery["snapshot_id"] == snapshot["sha256"], "Reused discovery evidence differs")
        remaining = config["parent_seconds"] - prep["diagnostics"]["wall_seconds"] - discovery["diagnostics"]["wall_seconds"]
        parents[name] = dict(path=original, instance=instance, snapshot=snapshot, remaining=remaining)
        keys = set()
        for state in discovery["states"]:
            key, _ = state_key(state, row, snapshot, instance)
            require(key not in keys, "Duplicate discovered state")
            keys.add(key)
            work[state["remaining_n"]].setdefault(name, deque()).append((key, state))
    return parents, work, charged


def evaluate_label(parent, name, key, state, cap, budget):
    path = parent["path"] / "labels" / f"{key}.json"
    if path.exists():
        record = read(path)
        require(record["worker_sha256"] == sha(WORKER) and record["state"] == state
                and record["instance_id"] == name and record["state_key"] == key
                and record["snapshot_id"] == parent["snapshot"]["sha256"],
                "Optimized label provenance changed")
        if record["label"]["status"] == "COMPLETE":
            verify_vector(record["label"], state)
        return record["label"]["status"] == "COMPLETE", record["diagnostics"]["wall_seconds"]
    if cap <= .03:
        return False, 0.
    r = state["remaining_n"]
    request = dict(mode="evaluate_deployment", instance=parent["instance"], snapshot=state, vector_cap=CAPS[r])
    try:
        events, diagnostics = stage(WORKER, request, parent["path"] / "raw/teacher", cap,
                                    time.monotonic() + parent["remaining"], budget, memory=REPLAY_MEMORY)
    except BudgetExpired:
        return False, 0.
    require(diagnostics["memory_bytes"] == REPLAY_MEMORY, "Teacher worker memory admission changed")
    result = final_result(events, diagnostics)
    require(result.get("status") in ("COMPLETE", "CENSORED"), f"Optimized teacher failed: {name}/{key}")
    candidates = [row for row in events if row.get("status") == "CANDIDATE_COMPLETE"]
    if result["status"] == "COMPLETE":
        verify_vector(result, state)
        require([{"job": row["job"], "Q1": row["Q1"]} for row in candidates] == result["Q1"],
                "Optimized teacher candidate stream differs")
    freeze(path, dict(state_key=key, state=state, label=result, candidates=candidates,
                      diagnostics=diagnostics, instance_id=name, snapshot_id=parent["snapshot"]["sha256"],
                      worker_sha256=sha(WORKER)))
    return result["status"] == "COMPLETE", diagnostics["wall_seconds"]


def execute_bucket(r, work, parents, quota, workers, budget, remaining_work, executor):
    queue = deque(work)
    active = {}
    active_parents = set()
    complete = attempted = 0
    reserved = 0.
    while queue or active:
        while (queue and len(active) < workers and complete + len(active) < quota
               and time.monotonic() < budget.work_deadline):
            name = queue[0]
            if name in active_parents:
                break
            parent = parents[name]
            available = remaining_work - reserved
            if available <= .03:
                break
            key, state = work[name].popleft()
            queue.popleft()
            if work[name]:
                queue.append(name)
            cap = min(CAPS[r], max(0., parent["remaining"]), available)
            future = executor.submit(evaluate_label, parent, name, key, state, cap, budget)
            active[future] = (name, cap)
            active_parents.add(name)
            reserved += cap
        if not active:
            break
        done, _ = wait(active, return_when=FIRST_COMPLETED)
        for future in done:
            name, cap = active.pop(future)
            active_parents.remove(name)
            accepted, elapsed = future.result()
            parents[name]["remaining"] -= elapsed
            remaining_work -= elapsed
            reserved -= cap
            complete += accepted
            attempted += 1
            if attempted % 100 == 0:
                print(f"r={r} complete={complete}/{quota} visited={attempted}", flush=True)
    print(f"r={r} complete={complete}/{quota} visited={attempted}", flush=True)
    return remaining_work


def run_split(split, plan):
    roster_file = read(ROSTERS)
    roster = balanced_order(roster_file["cohorts"][split])
    output = DATASET / split
    if (output / "selection.json").exists():
        return read(output / "selection.json")
    config = dict(legacy_plan()["campaigns"][split], preprocessing=read(AUDIT)["active_preprocessing"])
    start_file = output / "start.json"
    if not start_file.exists():
        freeze(start_file, {"utc_epoch": plan["original_start"] if split == "train" else time.time(),
                            "config_sha256": sha(CONFIG)})
    start = read(start_file)
    require(start["config_sha256"] == sha(CONFIG), "Optimized split configuration changed")
    left = config["wall_seconds"] - max(0., time.time() - start["utc_epoch"])
    if left > .05:
        budget = Budget(time.monotonic(), left)
        budget.campaign_memory = CampaignMemory(2 * MEMORY + 1024**3, workers=2)
        unchanged_discovery(output, roster, config, budget)
        parents, work, charged = queue_states(output, roster, config)
        prior_teacher = sum(read(path)["diagnostics"]["wall_seconds"]
                            for path in (BASE / split).glob("*/labels/*.json"))
        available = config["worker_seconds"] - charged - prior_teacher
        workers = plan["workers"]
        budget.campaign_memory = CampaignMemory(REPLAY_MEMORY * workers + 1024**3, workers=workers)
        print(f"{split}: {workers} optimized workers, wall budget remaining {left / 3600:.2f} h", flush=True)
        with ThreadPoolExecutor(max_workers=workers) as executor:
            for r in plan["bucket_order"]:
                available = execute_bucket(r, work[r], parents, QUOTAS[split][r], workers,
                                           budget, available, executor)
        freeze(output / "budget-summary.json", dict(preprocess_and_discovery_worker_seconds=charged,
               legacy_teacher_worker_seconds=prior_teacher, remaining_worker_seconds=available))
    coverage = {row["instance_id"]: read(path) if (path := output / row["instance_id"] / "coverage.json").is_file()
                else {"status": "CAMPAIGN_NOT_ENROLLED"} for row in roster}
    freeze(output / "coverage.json", coverage)
    result = select_labels(output, roster, split, config)
    freeze(output / "selection.json", result)
    return result


def main():
    with writer(DATASET):
        plan = freeze_config()
        reports = {split: run_split(split, plan) for split in QUOTAS}
        require(reports["train"]["counts"] == reports["train"]["requested"],
                "Optimized campaign ended with a training quota shortfall")
        freeze(DATASET / "manifest.json", dict(rosters_sha256=sha(ROSTERS),
               preprocessing=read(AUDIT)["active_preprocessing"], optimized_config_sha256=sha(CONFIG),
               splits={name: reports[name]["selected"] for name in QUOTAS},
               counts={name: reports[name]["counts"] for name in QUOTAS}))


if __name__ == "__main__":
    main()
