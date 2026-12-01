"""Run a frozen quota campaign after the readiness gate has passed."""

import argparse
from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, as_completed
import os
from pathlib import Path
import time

from audit import OUT, freeze, read, require, run_cbb, sha
from collection import (
    AUDIT, BUCKETS, CAPS, COLLECTOR, MEMORY, QUOTAS, ROSTERS, ROUTER_WORKER,
    Budget, BudgetExpired, duration, final_result, parent_instance, stage, state_key, uint, verify_vector,
)
from campaign_resources import CampaignMemory

DATASET = OUT / "dataset/deployment_aware"
READINESS = OUT / "verification/readiness.json"


def guarded_plan():
    gate = read(READINESS)
    require(gate.get("status") == "pass", "Phase 2 readiness has not passed")
    path = OUT / "configs/collection-frozen.json"
    require(sha(path) == gate["collection_config_sha256"], "Approved collection configuration changed")
    config = read(path)
    require(config["rosters_sha256"] == sha(ROSTERS) and config["audit_sha256"] == sha(AUDIT)
            and config["collector_sha256"] == sha(COLLECTOR) and config["router_sha256"] == sha(ROUTER_WORKER),
            "Frozen collection input changed")
    require(config["vector_caps"] == {str(r): CAPS[r] for r in BUCKETS}, "Vector cap changed")
    require(config["memory_bytes"] == MEMORY, "Worker memory limit differs")
    return config


def balanced_order(roster):
    queues = defaultdict(deque)
    for original in roster:
        queues[original["family"], original["n_jobs"]].append(original)
    result = []
    for _ in range(max(map(len, queues.values()))):
        result.extend(queues[key].popleft() for key in sorted(queues) if queues[key])
    return result


def invoke(original, output, config, budget):
    parent = output / original["instance_id"]
    instance = parent_instance(original)
    parent_deadline = time.monotonic() + config["parent_seconds"]
    prep_path = parent / "preprocess.json"
    discovery_path = parent / "discovery.json"
    try:
        if not prep_path.exists():
            request = dict(mode="preprocess", instance=instance,
                           t_max=config["preprocessing"]["t_max"], hgs=config["preprocessing"]["hgs"])
            events, diagnostics = stage(ROUTER_WORKER, request, parent / "raw/preprocess",
                                        60., parent_deadline, budget)
            native = final_result(events, diagnostics)
            snapshot = None
            no_incumbent = (native.get("status"), native.get("termination_reason")) == (
                "ERROR", "NO_VERIFIED_PREPROCESS_INCUMBENT")
            require(no_incumbent or native.get("status") in (
                    "PREPROCESS_COMPLETE", "PREPROCESS_PROVEN", "CENSORED", "TIME_LIMIT"),
                    f"Preprocessing validation or worker failure: {parent}")
            if native["status"] in ("PREPROCESS_COMPLETE", "PREPROCESS_PROVEN"):
                native["stages"].setdefault("PIH_short", dict(status="NOT_RUN", wall_seconds=0.))
                native["stages"].setdefault("HGS", dict(status="NOT_REQUIRED", wall_seconds=0.))
                snapshot = run_cbb.snapshot_from(instance, native, diagnostics["wall_seconds"],
                                                 config["preprocessing"])
                run_cbb.validate_snapshot(snapshot, instance, config["preprocessing"])
            freeze(prep_path, dict(native=native, snapshot=snapshot, diagnostics=diagnostics))
        prep = read(prep_path)
        snapshot = prep["snapshot"]
        if snapshot is None:
            reason = prep["native"].get("termination_reason", prep["native"].get("failure_reason"))
            status = "NO_ROUTABLE_SNAPSHOT" if reason == "NO_VERIFIED_PREPROCESS_INCUMBENT" else prep["native"]["status"]
            return dict(status=status, reason=reason, states=0)
        run_cbb.validate_snapshot(snapshot, instance, config["preprocessing"])
        if snapshot["status"] == "PREPROCESS_PROVEN":
            return dict(status="PREPROCESS_PROVEN", states=0)
        if not discovery_path.exists():
            request = dict(mode="discover_deployment", instance=instance, snapshot=snapshot,
                           discovery_cap=config["discovery_seconds"], capture_limits=config["capture_limits"])
            events, diagnostics = stage(COLLECTOR, request, parent / "raw/discovery",
                                        config["discovery_seconds"], parent_deadline, budget)
            native = final_result(events, diagnostics)
            require(native.get("status") in ("PROVEN", "CENSORED", "TIME_LIMIT"),
                    f"Discovery validation or worker failure: {parent}")
            states = [event for event in events if event.get("event") == "branching_state"]
            freeze(discovery_path, dict(result=native, states=states, diagnostics=diagnostics,
                                        snapshot_id=snapshot["sha256"]))
        discovered = read(discovery_path)
        require(discovered["snapshot_id"] == snapshot["sha256"], "Resumed snapshot differs")
        return dict(status=discovered["result"]["status"], route=snapshot["baseline_route"],
                    states=len(discovered["states"]))
    except BudgetExpired:
        return dict(status="BUDGET_EXHAUSTED", states=0)


def label_vectors(output, roster, split, config, budget, executor):
    parents = {}
    work = defaultdict(dict)
    for original in roster:
        path = output / original["instance_id"]
        pending = path / "discovery.json"
        if not pending.exists():
            continue
        prep, discovery = read(path / "preprocess.json"), read(pending)
        snapshot = prep["snapshot"]
        instance = parent_instance(original)
        run_cbb.validate_snapshot(snapshot, instance, config["preprocessing"])
        require(discovery["snapshot_id"] == snapshot["sha256"], "Discovery snapshot differs")
        parents[original["instance_id"]] = dict(path=path, instance=instance, snapshot=snapshot,
            remaining=config["parent_seconds"] - prep["diagnostics"]["wall_seconds"]
                - discovery["diagnostics"]["wall_seconds"])
        seen = set()
        for state in discovery["states"]:
            key, _ = state_key(state, original, snapshot, instance)
            require(key not in seen, "Duplicate discovery state")
            seen.add(key)
            r = state["remaining_n"]
            work[r].setdefault(original["instance_id"], deque()).append((key, state))
        parent = parents[original["instance_id"]]
        for label in sorted((path / "labels").glob("*.json")):
            parent["remaining"] -= read(label)["diagnostics"]["wall_seconds"]

    def label(r, record, state):
        name, key = record
        parent = parents[name]
        path = parent["path"] / "labels" / f"{key}.json"
        if path.exists():
            saved = read(path)
            require(saved["state"] == state and saved["snapshot_id"] == parent["snapshot"]["sha256"]
                    and saved["state_key"] == key, "Committed label identity differs")
            if saved["label"]["status"] == "COMPLETE":
                verify_vector(saved["label"], state)
            return saved["label"]["status"] == "COMPLETE"
        if parent["remaining"] <= .03:
            return False
        request = dict(mode="evaluate_deployment", instance=parent["instance"], snapshot=state, vector_cap=CAPS[r])
        try:
            events, diagnostics = stage(COLLECTOR, request, parent["path"] / "raw/teacher", CAPS[r],
                                        time.monotonic() + parent["remaining"], budget)
        except BudgetExpired:
            return False
        parent["remaining"] -= diagnostics["wall_seconds"]
        result = final_result(events, diagnostics)
        require(result.get("status") in ("COMPLETE", "CENSORED"), f"Teacher correctness failure: {name}/{key}")
        candidates = [row for row in events if row.get("status") == "CANDIDATE_COMPLETE"]
        if result["status"] == "COMPLETE":
            verify_vector(result, state)
            require([{"job": x["job"], "Q1": x["Q1"]} for x in candidates] == result["Q1"],
                    "Teacher candidate stream and completed vector differ")
        freeze(path, dict(state_key=key, state=state, label=result, candidates=candidates,
                          diagnostics=diagnostics, instance_id=name, snapshot_id=parent["snapshot"]["sha256"]))
        return result["status"] == "COMPLETE"

    # A fixed bucket cycle and fixed parent rotation define the dispatch order.
    # Joining each small batch before scheduling the next makes quota stopping
    # independent of parallel completion order. One parent runs at a time.
    ordered = {r: deque(work[r]) for r in BUCKETS}
    accepted = Counter()
    visited = 0
    while time.monotonic() < budget.work_deadline:
        progress = False
        for r in BUCKETS:
            allowance = QUOTAS[split][r] - accepted[r]
            take = min(config["workers"], len(ordered[r]), allowance)
            batch = []
            for _ in range(take):
                name = ordered[r].popleft()
                key, state = work[r][name].popleft()
                if work[r][name]:
                    ordered[r].append(name)
                batch.append(executor.submit(label, r, (name, key), state))
            if batch:
                progress = True
                accepted[r] += sum(future.result() for future in batch)
                visited += len(batch)
                if visited % 100 < len(batch):
                    print(split, "visited", visited, "accepted", dict(accepted), flush=True)
        if not progress:
            break


def select_labels(output, roster, split, config):
    selected, surplus = [], []
    trace_counts = Counter()
    seen = set()
    groups = defaultdict(lambda: defaultdict(deque))
    for original in roster:
        parent = output / original["instance_id"]
        paths = sorted(parent.glob("labels/*.json"))
        if not paths:
            continue
        instance = parent_instance(original)
        prep = read(parent / "preprocess.json")["snapshot"]
        run_cbb.validate_snapshot(prep, instance, config["preprocessing"])
        eligible = []
        for path in paths:
            record = read(path)
            state, label = record["state"], record["label"]
            key, visit = state_key(state, original, prep, instance)
            require(key == path.stem == record["state_key"] and key not in seen
                    and record["instance_id"] == original["instance_id"]
                    and record["snapshot_id"] == prep["sha256"], "Final teacher provenance mismatch")
            seen.add(key)
            r = state["remaining_n"]
            trace_counts[f"{r}:{label['status']}"] += 1
            if label["status"] == "COMPLETE":
                verify_vector(label, state)
                eligible.append((r, visit, dict(path=path.relative_to(OUT).as_posix(),
                                               sha256=sha(path), instance_id=original["instance_id"])))
        for r, _, record in sorted(eligible):
            groups[r][original["instance_id"]].append(record)
    counts = Counter()
    for r in BUCKETS:
        parents = deque(original["instance_id"] for original in roster
                        if groups[r][original["instance_id"]])
        while parents:
            parent = parents.popleft()
            states = groups[r][parent]
            record = states.popleft()
            if counts[r] < QUOTAS[split][r]:
                selected.append(record)
                counts[r] += 1
            else:
                surplus.append(record)
            if states:
                parents.append(parent)
    return dict(selected=selected, surplus=surplus, counts={str(r): counts[r] for r in BUCKETS},
                raw_status_counts=trace_counts,
                requested={str(r): quota for r, quota in QUOTAS[split].items()})


def run(split, config):
    roster_file = read(ROSTERS)
    roster = balanced_order(roster_file["cohorts"][split])
    output = DATASET / split
    start_path = output / "start.json"
    campaign = config["campaigns"][split]
    workers = uint(campaign["workers"], positive=True, maximum=64)
    wall = duration(campaign["wall_seconds"])
    worker_cap = duration(campaign["worker_seconds"])
    parent_cap = duration(campaign["parent_seconds"])
    require(parent_cap > 60., "The per-original budget must include the full preprocessing cap")
    duration(campaign["discovery_seconds"])
    require(len(campaign["capture_limits"]) == len(BUCKETS), "Incomplete capture limits")
    for limit in campaign["capture_limits"]:
        uint(limit)
    shared = dict(campaign, preprocessing=read(AUDIT)["active_preprocessing"], memory_bytes=MEMORY)
    if not start_path.exists():
        freeze(start_path, dict(utc_epoch=time.time(), configuration_sha256=sha(OUT / "configs/collection-frozen.json")))
    opened = read(start_path)
    require(opened["configuration_sha256"] == sha(OUT / "configs/collection-frozen.json"), "Resume config differs")
    left = min(wall, worker_cap / workers) - max(0., time.time() - opened["utc_epoch"])
    if not (output / "selection.json").exists() and left > .05:
        budget = Budget(time.monotonic(), left)
        budget.campaign_memory = CampaignMemory((workers + 1) * MEMORY, workers=workers)
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {executor.submit(invoke, original, output, shared, budget): original
                       for original in roster if not (output / original["instance_id"] / "coverage.json").exists()}
            try:
                for future in as_completed(futures):
                    original = futures[future]
                    path = output / original["instance_id"] / "coverage.json"
                    freeze(path, future.result())
            except BaseException:
                for pending in futures:
                    pending.cancel()
                raise
            label_vectors(output, roster, split, shared, budget, executor)
    coverage = {}
    for original in roster:
        name = original["instance_id"]
        record = output / name / "coverage.json"
        coverage[name] = read(record) if record.exists() else {"status": "CAMPAIGN_NOT_ENROLLED"}
    freeze(output / "coverage.json", coverage)
    selected = select_labels(output, roster, split, shared)
    freeze(output / "selection.json", selected)
    print(split, selected["counts"], flush=True)
    return selected


def main(split):
    plan = guarded_plan()
    for subset in (("train", "validation") if split == "all" else (split,)):
        run(subset, plan)
    if all((DATASET / name / "selection.json").exists() for name in QUOTAS):
        available = {name: read(DATASET / name / "selection.json") for name in QUOTAS}
        if available["train"]["counts"] != available["train"]["requested"]:
            raise RuntimeError("Frozen campaign ended with an exact training quota shortfall")
        freeze(DATASET / "manifest.json", dict(rosters_sha256=sha(ROSTERS),
               preprocessing=read(AUDIT)["active_preprocessing"],
               splits={name: available[name]["selected"] for name in QUOTAS},
               counts={name: available[name]["counts"] for name in QUOTAS}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("split", choices=("train", "validation", "all"))
    main(parser.parse_args().split)
