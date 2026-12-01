"""Pilot the published PI trajectory and the existing evolving-incumbent teacher."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import math
import os
from pathlib import Path
import random
import time
from uuid import uuid4

from audit import OUT, PI, freeze, read, read_canonical, require, run_cbb, sha
from pi_mlp_training import FEATURE_NAMES
from run_pi_depth1_targeted_11_13 import Budget, BudgetExpired, Process
from campaign_resources import CampaignMemory

BUCKETS = range(2, 14)
CAPS = dict(zip(BUCKETS, [30.] * 7 + [60., 30., 45., 120., 180.]))
QUOTAS = {
    "train": dict(zip(BUCKETS, (3000, 5000, 6000, 6000, 6000, 5000, 5000, 4000, 300, 400, 200, 100))),
    "validation": dict(zip(BUCKETS, (300, 500, 600, 600, 600, 500, 500, 400, 60, 80, 40, 20))),
}
MEMORY = 8 * 1024**3
MEMO = 10_000_000
EXT = ".exe" if os.name == "nt" else ""
ROUTER_WORKER = OUT / f"verification/build-router/ssp_router{EXT}"
COLLECTOR = OUT / f"verification/build-collector/ssp_deployment_pi{EXT}"
TARGETED = OUT / f"verification/build-pi/ssp_pi_depth1_targeted{EXT}"
ROSTERS = OUT / "manifests/rosters-v1.json"
AUDIT = OUT / "manifests/audit-v1.json"


def uint(value, *, positive=False, maximum=(1 << 63) - 1):
    require(type(value) is int and (1 if positive else 0) <= value <= maximum,
            "Invalid raw unsigned integer")
    return value


def duration(value):
    require(type(value) in (int, float) and 0 < value <= 7 * 86400 and math.isfinite(value),
            "Invalid wall duration")
    return value


def parent_instance(record):
    path = PI / record["normalized_path"]
    require(sha(path) == record["canonical_sha256"], "Original file changed")
    n, m, c, requirements = read_canonical(path.read_bytes())
    require((n, m, c) == (record["n_jobs"], record["n_tools"], record["capacity"]),
            "Original dimensions changed")
    instance = run_cbb.identity(dict(parent_id=record["instance_id"], family=record["family"],
                                     n=n, m=m, c=c, requirements=requirements))
    require(instance["fingerprint"] == record["fingerprint"], "Original fingerprint changed")
    return instance


def state_key(state, record, snapshot, instance):
    n = instance["n"]
    prefix, remaining, witness = (state[key] for key in ("prefix", "remaining", "incumbent_solution"))
    for job in prefix + remaining + witness:
        uint(job, maximum=n - 1)
    r = uint(state["remaining_n"], maximum=n)
    require(r in BUCKETS and r == len(remaining) and remaining == sorted(remaining)
            and sorted(prefix + remaining) == list(range(n))
            and sorted(witness) == list(range(n)) and state["trajectory_policy"] == "published_PI",
            "Invalid branching-state partition or provenance")
    visit = uint(state["state_visit_id"], positive=True)
    bounds = state["bounds"]
    require(isinstance(bounds, list) and len(bounds) == 4, "Wrong PI bound dimensions")
    for bound in bounds:
        uint(bound)
    upper = uint(state["U"])
    require(snapshot["LB"] <= upper <= snapshot["UB"] and bounds[-1] < upper
            and run_cbb.balanced.witness_objective(instance, witness) == upper,
            "Invalid captured incumbent or bound")
    require(uint(state["PI_job"], maximum=n - 1) in remaining, "Published job is unavailable")
    identity = dict(original=record["canonical_sha256"], prefix=prefix, remaining=remaining,
                    incumbent=witness, upper=upper, bounds=bounds,
                    initial_ub=snapshot["UB"], initial_lb=snapshot["LB"],
                    initial_witness=snapshot["witness"])
    return run_cbb.fingerprint(identity), visit


def verify_vector(final, state):
    costs = final["Q1"]
    remaining = state["remaining"]
    require(final["status"] == "COMPLETE" and type(costs) is list
            and len(costs) == len(remaining), "Incomplete teacher vector")
    require(all(type(item) is dict and set(item) == {"job", "Q1"} for item in costs),
            "Invalid candidate record")
    ids = [uint(item["job"], maximum=max(remaining)) for item in costs]
    values = [uint(item["Q1"], positive=True) for item in costs]
    require(ids == remaining and len(set(ids)) == len(ids), "Candidate coverage or ordering differs")
    features = final["features"]
    require(final["feature_names"] == FEATURE_NAMES and isinstance(features, list)
            and len(features) == len(remaining), "Feature schema differs")
    for row in features:
        require(isinstance(row, list) and len(row) == len(FEATURE_NAMES)
                and all(type(v) in (int, float) and abs(v) <= 1.7976931348623157e308
                        and math.isfinite(v) for v in row), "Invalid feature cell")
    pi = state["PI_job"]
    minimum = min(values)
    ties = [job for job, value in zip(ids, values) if value == minimum]
    expected = dict(Q1_min=minimum, minimizing_jobs=ties, tie_count=len(ties),
                    B_PI=values[ids.index(pi)], PI_job=pi,
                    selected_job=pi if pi in ties else ties[0])
    for field, value in expected.items():
        actual = final[field]
        if type(value) is list:
            require(type(actual) is list and all(type(entry) is int for entry in actual),
                    f"Invalid teacher tie list: {field}")
        else:
            uint(actual)
        require(actual == value, f"Teacher label mismatch: {field}")
    return final


def stage(worker, request, directory, cap, parent_deadline, budget,
          *, native_time_field="native_seconds", memory=MEMORY):
    grace = min(.020, cap / 10)
    allowed, reason = budget.cap(duration(cap), max(0., parent_deadline - time.monotonic()),
                                 "STAGE_TIME_LIMIT")
    if allowed <= 0.030:
        raise BudgetExpired
    started = time.monotonic()
    proc = Process([str(worker)], directory / uuid4().hex, {
        **request, native_time_field: allowed - min(grace, allowed / 10), "memo_limit": MEMO,
    }, allowed, reason, budget, memory)
    child = proc.child
    try:
        while (outcome := proc.poll()) is None:
            time.sleep(min(.002, max(0., proc.deadline - time.monotonic())))
    finally:
        proc.stop()
    diagnostics = dict(wall_seconds=time.monotonic() - started, requested_cap=cap,
                       process_cap=allowed, watchdog=outcome.reason, exit_code=child.returncode,
                       memory_bytes=proc.memory_bytes, peak_tree_rss_bytes=proc.peak_tree_rss_bytes,
                       peak_campaign_rss_bytes=proc.memory.peak, raw_dir=str(proc.output.parent.relative_to(OUT)))
    events = outcome.events
    if not outcome.reason:
        require(proc.output.read_bytes().count(b"\n") == len(events),
                f"Native worker returned malformed JSONL: {proc.output}")
    if proc.exited_before_watchdog not in (None, 0) and outcome.final.get("status") != "ERROR":
        diagnostics["watchdog"] = "PROCESS_ERROR"
    return events, diagnostics


def final_result(events, diagnostics):
    if diagnostics["watchdog"]:
        return {"status": "CENSORED", "failure_reason": diagnostics["watchdog"]}
    return next((event for event in reversed(events) if event.get("event") == "result"), {})


def pilot_roster(rosters, count):
    pool = defaultdict(list)
    for record in rosters["cohorts"]["train"]:
        n = record["n_jobs"]
        if 8 <= n <= 25:
            target = n if n in (15, 20, 25) else 10 if n <= 10 else 14
            pool[target, record["family"]].append(record)
    rng = random.Random(42)
    for records in pool.values():
        rng.shuffle(records)
    selected = []
    while len(selected) < count and pool:
        for key in sorted(pool):
            selected.append(pool[key].pop())
            if not pool[key]:
                del pool[key]
            if len(selected) == count:
                break
    return selected


def collect_original(record, directory, config, budget):
    parent = directory / record["instance_id"]
    deadline = time.monotonic() + config["parent_seconds"]
    instance = parent_instance(record)
    pre_path = parent / "preprocess.json"
    if not pre_path.exists():
        request = dict(mode="preprocess", instance=instance, t_max=config["preprocessing"]["t_max"],
                       hgs=config["preprocessing"]["hgs"])
        events, diagnostics = stage(ROUTER_WORKER, request, parent / "raw/preprocess",
                                    60., deadline, budget, memory=config["memory_bytes"])
        native = final_result(events, diagnostics)
        verified = None
        if native.get("status") in ("PREPROCESS_COMPLETE", "PREPROCESS_PROVEN"):
            native["stages"].setdefault("PIH_short", dict(status="NOT_RUN", wall_seconds=0.))
            native["stages"].setdefault("HGS", dict(status="NOT_REQUIRED", wall_seconds=0.))
            verified = run_cbb.snapshot_from(instance, native, diagnostics["wall_seconds"],
                                             config["preprocessing"])
            run_cbb.validate_snapshot(verified, instance, config["preprocessing"])
        freeze(pre_path, dict(native=native, snapshot=verified, diagnostics=diagnostics))
    prep = read(pre_path)
    snapshot = prep["snapshot"]
    if snapshot is None:
        return dict(instance_id=record["instance_id"], status=prep["native"].get("status", "ERROR"),
                    route=None, states=0, labels={})
    run_cbb.validate_snapshot(snapshot, instance, config["preprocessing"])
    if snapshot["status"] == "PREPROCESS_PROVEN":
        return dict(instance_id=record["instance_id"], status=snapshot["status"],
                    route=None, states=0, labels={})

    discovery_path = parent / "discovery.json"
    if not discovery_path.exists():
        request = dict(mode="discover_deployment", instance=instance, snapshot=snapshot,
                       capture_limits=config["capture_limits"], discovery_cap=config["discovery_seconds"])
        events, diagnostics = stage(COLLECTOR, request, parent / "raw/discovery",
                                    config["discovery_seconds"], deadline, budget,
                                    memory=config["memory_bytes"])
        discovery = final_result(events, diagnostics)
        states = [event for event in events if event.get("event") == "branching_state"]
        freeze(discovery_path, dict(result=discovery, states=states, diagnostics=diagnostics))
    discovered = read(discovery_path)
    credited = Counter()
    visits = set()
    states_seen = set()
    for state in sorted(discovered["states"], key=lambda state: (state["remaining_n"], state["state_visit_id"])):
        key, visit = state_key(state, record, snapshot, instance)
        require(key not in states_seen and visit not in visits, "Duplicate state in discovery")
        states_seen.add(key)
        visits.add(visit)
        r = state["remaining_n"]
        label_path = parent / "labels" / f"{key}.json"
        if not label_path.exists():
            try:
                request = dict(mode="evaluate_deployment", instance=instance, snapshot=state, vector_cap=CAPS[r])
                events, diagnostics = stage(COLLECTOR, request, parent / "raw/teacher",
                                            CAPS[r], deadline, budget, memory=config["memory_bytes"])
            except BudgetExpired:
                credited[f"{r}:not_attempted"] += 1
                continue
            final = final_result(events, diagnostics)
            partial = [event for event in events if event.get("status") == "CANDIDATE_COMPLETE"]
            if final.get("status") == "COMPLETE":
                verify_vector(final, state)
                require([{"job": x["job"], "Q1": x["Q1"]} for x in partial] == final["Q1"],
                        "Teacher candidate stream and completed vector differ")
            freeze(label_path, dict(state_key=key, state=state, label=final, candidates=partial,
                                   diagnostics=diagnostics, instance_id=record["instance_id"],
                                   snapshot_id=snapshot["sha256"]))
        labeled = read(label_path)
        require(labeled["state_key"] == key and labeled["state"] == state
                and labeled["instance_id"] == record["instance_id"]
                and labeled["snapshot_id"] == snapshot["sha256"], "Resumed teacher provenance differs")
        if labeled["label"].get("status") == "COMPLETE":
            verify_vector(labeled["label"], state)
        credited[f"{r}:{labeled['label'].get('status', 'ERROR')}"] += 1
    return dict(instance_id=record["instance_id"], status=discovered["result"].get("status", "ERROR"),
                route=snapshot["baseline_route"], states=len(states_seen), labels=dict(credited))


def pilot(count, name):
    rosters = read(ROSTERS)
    audit = read(AUDIT)
    roster = pilot_roster(rosters, uint(count, positive=True, maximum=96))
    require(len(roster) == count, "Insufficient training originals for the pilot")
    output = OUT / "verification" / name
    config = dict(preprocessing=audit["active_preprocessing"], workers=2, wall_seconds=420.,
                  parent_seconds=125., discovery_seconds=8., capture_limits=[2] * len(BUCKETS),
                  memory_bytes=MEMORY, rosters_sha256=sha(ROSTERS),
                  caps={str(key): value for key, value in CAPS.items()},
                  sources={path.name: sha(path) for path in (Path(__file__).resolve(), OUT / "native/collector.cpp")},
                  workers_sha256={path.name: sha(path) for path in (ROUTER_WORKER, COLLECTOR, TARGETED)})
    freeze(output / "config.json", config)
    freeze(output / "roster.json", roster)
    budget = Budget(time.monotonic(), config["wall_seconds"])
    budget.campaign_memory = CampaignMemory(2 * MEMORY + 1024**3, workers=2)
    with ThreadPoolExecutor(max_workers=config["workers"]) as workers:
        futures = [workers.submit(collect_original, record, output, config, budget) for record in roster]
        reports = []
        for record, future in zip(roster, futures):
            try:
                reports.append(future.result())
            except BudgetExpired:
                reports.append(dict(instance_id=record["instance_id"], status="BUDGET_EXHAUSTED",
                                    route=None, states=0, labels={}))
    freeze(output / "summary.json", reports)
    counts = Counter()
    for report in reports:
        counts.update(report["labels"])
    print("Status", dict(Counter((row["status"], row["route"]) for row in reports)))
    print("Teacher", dict(sorted(counts.items())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("phase", choices=("pilot",))
    parser.add_argument("--count", default=12, type=int)
    parser.add_argument("--name", default="pilot-initial")
    args = parser.parse_args()
    require(args.name.isascii() and args.name.replace("-", "").isalnum(), "Invalid run name")
    pilot(args.count, args.name)
