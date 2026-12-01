"""Measure attainable pilot state supply without launching all candidate replays."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import time

from audit import OUT, freeze, read, sha, run_cbb
from collection import (
    AUDIT, BUCKETS, COLLECTOR, MEMORY, ROUTER_WORKER, ROSTERS,
    Budget, BudgetExpired, final_result, parent_instance, pilot_roster, stage, state_key,
)
from campaign_resources import CampaignMemory


def profile(record, output, config, budget):
    instance = parent_instance(record)
    parent = output / record["instance_id"]
    result_path = parent / "profile.json"
    if result_path.exists():
        return read(result_path)
    prior = OUT / "verification/pilot-v1" / record["instance_id"] / "preprocess.json"
    snapshot = read(prior)["snapshot"] if prior.is_file() else None
    diagnostics = {"reused_prior_preprocessing": snapshot is not None}
    try:
        deadline = time.monotonic() + 70.
        if snapshot is None:
            request = dict(mode="preprocess", instance=instance, t_max=config["preprocessing"]["t_max"],
                           hgs=config["preprocessing"]["hgs"])
            events, diagnostics = stage(ROUTER_WORKER, request, parent / "raw/preprocess",
                                        60., deadline, budget)
            native = final_result(events, diagnostics)
            if native.get("status") in ("PREPROCESS_PROVEN", "PREPROCESS_COMPLETE"):
                native["stages"].setdefault("PIH_short", dict(status="NOT_RUN", wall_seconds=0.))
                native["stages"].setdefault("HGS", dict(status="NOT_REQUIRED", wall_seconds=0.))
                snapshot = run_cbb.snapshot_from(instance, native, diagnostics["wall_seconds"],
                                                 config["preprocessing"])
        if snapshot is not None:
            run_cbb.validate_snapshot(snapshot, instance, config["preprocessing"])
        if snapshot is None or snapshot["status"] != "ROUTE_ELIGIBLE":
            report = dict(status=snapshot["status"] if snapshot else "NO_SNAPSHOT",
                          snapshot=snapshot, preprocessing=diagnostics, counts={})
        else:
            request = dict(mode="discover_deployment", instance=instance, snapshot=snapshot,
                           capture_limits=config["capture_limits"], discovery_cap=config["discovery_seconds"])
            events, discovery = stage(COLLECTOR, request, parent / "raw/discovery",
                                       config["discovery_seconds"], deadline, budget)
            result = final_result(events, discovery)
            unique = set()
            counts = Counter()
            for state in events:
                if state.get("event") == "branching_state":
                    key, _ = state_key(state, record, snapshot, instance)
                    if key in unique:
                        raise ValueError("Duplicate captured state")
                    unique.add(key)
                    counts[str(state["remaining_n"])] += 1
            report = dict(status=result["status"], result=result, route=snapshot["baseline_route"],
                          snapshot=snapshot, preprocessing=diagnostics, discovery=discovery, counts=counts)
    except BudgetExpired:
        report = dict(status="BUDGET_EXHAUSTED", counts={})
    freeze(result_path, report)
    return report


def main():
    output = OUT / "verification/pilot-supply"
    rosters = read(ROSTERS)
    roster = pilot_roster(rosters, 24)
    config = dict(preprocessing=read(AUDIT)["active_preprocessing"], capture_limits=[60] * len(BUCKETS),
                  discovery_seconds=6., wall_seconds=300., workers=2, rosters_sha256=sha(ROSTERS),
                  pilot_preprocessing_config_sha256=sha(OUT / "verification/pilot-v1/config.json"),
                  worker_sha256=sha(COLLECTOR))
    freeze(output / "config.json", config)
    freeze(output / "roster.json", roster)
    budget = Budget(time.monotonic(), config["wall_seconds"])
    budget.campaign_memory = CampaignMemory(2 * MEMORY + 1024**3, workers=2)
    with ThreadPoolExecutor(max_workers=2) as executor:
        reports = list(executor.map(lambda row: profile(row, output, config, budget), roster))
    by_bucket = Counter()
    for report in reports:
        by_bucket.update(report["counts"])
    summary = dict(coverage=Counter(report["status"] for report in reports),
                   routing=Counter(report["route"] for report in reports if "route" in report),
                   states=by_bucket, profiles=len(reports))
    freeze(output / "summary.json", summary)
    print(summary)


if __name__ == "__main__":
    main()
