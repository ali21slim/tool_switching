"""Verify instrumented stage accounting and native proof parity on training snapshots."""

from pathlib import Path
import time

from audit import EXPANDED, OUT, freeze, read, require, run_cbb, sha
from collection import (
    COLLECTOR, EXT, MEMORY, ROUTER_WORKER, Budget, final_result, parent_instance, stage,
)
from campaign_resources import CampaignMemory

WORKER = OUT / f"verification/ssp_deployment_router_timing{EXT}"


def run(worker, request, location, cap=12.):
    budget = Budget(time.monotonic(), cap + 4.)
    budget.campaign_memory = CampaignMemory(MEMORY + 1024**3, workers=1)
    events, diagnostics = stage(worker, request, location, cap, budget.work_deadline, budget)
    require(diagnostics["memory_bytes"] == MEMORY, "Configured memory allowance differs")
    return final_result(events, diagnostics), diagnostics


def check_time(result, diagnostics):
    total = result["total_wall_seconds"]
    stage = result["wall_seconds"]
    search = result["native_search_seconds"]
    restore = result["snapshot_restore_seconds"]
    load = result["instance_loading_seconds"]
    setup = result["search_setup_seconds"]
    verification = result["final_witness_verification_seconds"]
    root = result["root_bound_seconds"]
    feature = result.get("feature_seconds", 0.)
    inference = result.get("inference_seconds", 0.)
    model = result.get("model_load_setup_seconds", 0.)
    tolerance = 1e-9
    require(all(value >= 0. for value in (total, stage, search, restore, load, setup, verification,
                                         root, feature, inference, model))
            and load + restore + stage <= total + tolerance
            and setup + search + verification <= stage + tolerance
            and feature + inference + root <= search + tolerance and model <= setup + tolerance
            and total <= diagnostics["wall_seconds"] + tolerance,
            "Exclusive and inclusive timing phases do not reconcile")
    require(sum(band["scored_decisions"] for band in result["inference_bands"])
            == result.get("scored_decisions", 0), "Inference-band counts do not reconcile")


def main():
    output = OUT / "verification/timing-parity"
    pilot = OUT / "verification/pilot-v1"
    roster = {row["instance_id"]: row for row in read(pilot / "roster.json")}
    records = []
    for name in ("Catanzaro__Tabela2__datA1", "Yanasse__Tabela2__L13-1"):
        instance = parent_instance(roster[name])
        snapshot = read(pilot / name / "preprocess.json")["snapshot"]
        require(snapshot["status"] == "ROUTE_ELIGIBLE", "Timing fixture is not routable")
        for arm in ("PI", "PE", "mlp", "xgboost"):
            request = dict(mode="solve", instance=instance, snapshot=snapshot,
                           algorithm="PE" if arm == "PE" else "PI", final_cap=12.)
            if arm in ("mlp", "xgboost"):
                request.update(branching_policy=arm, model_path=str(EXPANDED / "models" / f"{arm}.sspmodel"))
            baseline, raw_baseline = run(ROUTER_WORKER, request, output / "raw/canonical")
            instrumented, raw_instrumented = run(WORKER, request, output / "raw/instrumented")
            fields = ("status", "optimal_objective", "nodes", "witness", "valid_LB",
                      "initial_UB", "initial_LB", "initial_witness", "snapshot_sha256")
            require(baseline["status"] == "PROVEN"
                    and all(baseline[field] == instrumented[field] for field in fields),
                    f"Instrumented search parity differs for {name}/{arm}")
            require(run_cbb.balanced.witness_objective(instance, instrumented["witness"])
                    == instrumented["optimal_objective"], "Instrumented result has an invalid witness")
            check_time(instrumented, raw_instrumented)
            records.append(dict(original=name, arm=arm, nodes=instrumented["nodes"],
                                route=snapshot["baseline_route"], reference=raw_baseline,
                                instrumented=raw_instrumented))
    n = 4
    fixture = dict(n=n, m=n, c=1, requirements=[[int(i == j) for i in range(n)] for j in range(n)])
    # Each job requires a distinct tool and capacity is one, so every order
    # needs exactly n-1 switches. The synthetic prior certified bound is valid
    # but deliberately weaker than PI's root bound.
    snapshot = dict(status="ROUTE_ELIGIBLE", LB=0, UB=n - 1, witness=list(range(n)), sha256="root-proof-fixture")
    request = dict(mode="discover_deployment", instance=fixture, snapshot=snapshot,
                   discovery_cap=3., capture_limits=[1] * 12)
    root, raw_root = run(COLLECTOR, request, output / "raw/root-proof", 4.)
    require(root["status"] == "PROVEN" and root["UB"] == root["valid_LB"] == n - 1
            and root["captured"] == root["nodes"] == 0, "Collector failed to attest a zero-label root proof")
    freeze(output / "report.json", dict(parity=records, root_proof=raw_root,
           canonical_sha256=sha(ROUTER_WORKER), instrumented_sha256=sha(WORKER)))
    print(f"{len(records)} verified native timing comparisons and one zero-label root proof")


if __name__ == "__main__":
    main()
