"""Measure matched solver arms and reconstruct the predeclared routing policies."""

import argparse
import random
import time

from audit import EXPANDED, OUT, freeze, read, require, run_cbb, sha
from collection import AUDIT, MEMORY, ROUTER_WORKER, ROSTERS, Budget, final_result, parent_instance, stage
from campaign_resources import CampaignMemory
from train import DATASET
from verify_timing import WORKER, check_time
from timing_safety import TIMING_ATTEMPTS, awake_seconds, timing_fault

CAP_PREPROCESS = 60.
THRESHOLDS = (4, 0, 1, 2, 3, 5, 6, 7, 8, "always_pi", "always_pe")
ARMS = ("C0", "C1", "C2", "C3", "C4", "PE")
COHORTS = ("frozen_e11", "cross_size", "independent_holdout", "fresh_holdout")
PROTOCOL = OUT / "evaluation/validation/thresholds.json"
TEST_GATE = OUT / "evaluation/validation/frozen-test-gate.json"


def final_cap(n):
    return 60. if n <= 15 else 180. if n <= 20 else 300. if n <= 25 else 600.


def models(seed=42):
    result = {}
    audit = read(AUDIT)["historical_models"][EXPANDED.name]["models"]
    for historical, learned, method in (("C1", "C3", "mlp"), ("C2", "C4", "xgboost")):
        filename = f"{method}.sspmodel"
        old = EXPANDED / "models" / filename
        require(sha(old) == audit[method]["artifacts"][filename], "Historical model hash differs")
        result[historical] = dict(method=method, path=old)
        location = OUT / f"models/deployment_aware/{method}/seed_{seed}"
        completed = read(location / "complete.json")
        require(read(location / "inputs.json")["dataset_sha256"] == sha(DATASET), "Learned dataset hash differs")
        path = location / completed["attempt"] / "models" / filename
        require(sha(path) == completed["outputs"][path.relative_to(location).as_posix()],
                "Learned model hash differs")
        result[learned] = dict(method=method, path=path)
    return result


def measured_stage(request, directory, cap, worker=WORKER, *, campaign_memory=None):
    # The campaign budget reserves up to sixty seconds for accounting.
    # Keep that reserve outside the approved per-invocation watchdog.
    memory = campaign_memory or CampaignMemory(MEMORY + 1024**3, workers=1)
    for attempt in range(1, TIMING_ATTEMPTS + 1):
        budget = Budget(time.monotonic(), cap + 72.)
        budget.campaign_memory = memory
        awake = awake_seconds()
        events, diagnostics = stage(worker, request, directory, cap, budget.work_deadline, budget)
        diagnostics["awake_seconds"] = awake_seconds() - awake
        failure = timing_fault(diagnostics)
        if failure is None:
            break
        path = OUT / diagnostics["raw_dir"] / "invalid_timing.json"
        freeze(path, dict(reason=failure, diagnostics=diagnostics))
        print(f"Rejected timing attempt {attempt}/{TIMING_ATTEMPTS}: {path}", flush=True)
    else:
        raise RuntimeError(f"No qualified timing after {TIMING_ATTEMPTS} attempts: {directory}")
    require(diagnostics["memory_bytes"] == MEMORY, "Host could not enforce a full, matched 8 GiB allowance")
    result = final_result(events, diagnostics)
    if result.get("status") == "CENSORED":
        reason = result["failure_reason"]
        mapping = {"STAGE_TIME_LIMIT": "TIME_LIMIT", "GLOBAL_DEADLINE": "TIME_LIMIT",
                   "MEMORY_LIMIT": "MEMORY_LIMIT", "AGGREGATE_MEMORY_LIMIT": "MEMORY_LIMIT"}
        result["status"] = mapping.get(reason, "ERROR")
        result["termination_reason"] = reason
    return result, diagnostics


def verify_arm(record, arm, cap, snapshot, instance, location):
    native, diagnostics = record["native"], record["diagnostics"]
    algorithm = "PE" if arm == "PE" else "PI"
    require(record["arm"] == arm and record["snapshot_id"] == snapshot["sha256"]
            and record["cap"] == cap and diagnostics["memory_bytes"] == MEMORY
            and diagnostics["requested_cap"] == cap and diagnostics["process_cap"] == cap,
            f"Solver arm identity or resources changed: {location}/{arm}")
    require(native.get("status") in ("PROVEN", "TIME_LIMIT", "MEMORY_LIMIT"),
            f"Final arm correctness failure: {location}/{arm}")
    if "witness" in native or native["status"] == "PROVEN":
        for field, expected in (("algorithm", algorithm), ("snapshot_sha256", snapshot["sha256"]),
                                ("initial_UB", snapshot["UB"]), ("initial_LB", snapshot["LB"]),
                                ("initial_witness", snapshot["witness"])):
            require(native[field] == expected, f"Native state attestation differs: {location}/{arm}/{field}")
        bound, upper = native["valid_LB"], native["UB"]
        require(snapshot["LB"] <= bound <= upper <= snapshot["UB"]
                and run_cbb.balanced.witness_objective(instance, native["witness"]) == upper,
                f"Final witness or bound is invalid: {location}/{arm}")
        if native["status"] == "PROVEN":
            require(native["global_optimality_proven"] and bound == upper == native["optimal_objective"],
                    "Native result lacks a verified proof")
            check_time(native, diagnostics)


def measure(original, location, config, models_by_arm, order, *, existing_preprocess=None):
    loading = time.monotonic()
    instance = parent_instance(original)
    original_loading = time.monotonic() - loading
    pre_path = location / "preprocess.json"
    if existing_preprocess is not None:
        if not pre_path.exists():
            freeze(pre_path, read(existing_preprocess))
        else:
            require(sha(pre_path) == sha(existing_preprocess), "Resumed preprocessing record differs")
    if not pre_path.exists():
        request = dict(mode="preprocess", instance=instance, t_max=config["t_max"], hgs=config["hgs"])
        native, diagnostics = measured_stage(request, location / "raw/preprocess", CAP_PREPROCESS,
                                             worker=ROUTER_WORKER)
        snapshot = None
        validation_began = time.monotonic()
        if native.get("status") in ("PREPROCESS_COMPLETE", "PREPROCESS_PROVEN"):
            native["stages"].setdefault("PIH_short", dict(status="NOT_RUN", wall_seconds=0.))
            native["stages"].setdefault("HGS", dict(status="NOT_REQUIRED", wall_seconds=0.))
            snapshot = run_cbb.snapshot_from(instance, native, diagnostics["wall_seconds"], config)
            run_cbb.validate_snapshot(snapshot, instance, config)
        freeze(pre_path, dict(snapshot=snapshot, native=native, diagnostics=diagnostics,
                              original_load_seconds=original_loading,
                              snapshot_verification_seconds=time.monotonic() - validation_began))
    prep = read(pre_path)
    snapshot = prep["snapshot"]
    if snapshot is None:
        no_incumbent = (prep["native"].get("status"), prep["native"].get("termination_reason")) == (
            "ERROR", "NO_VERIFIED_PREPROCESS_INCUMBENT")
        require(no_incumbent or prep["native"]["status"] in ("TIME_LIMIT", "MEMORY_LIMIT"),
                f"Preprocessing correctness failure: {location}")
        return
    run_cbb.validate_snapshot(snapshot, instance, config)
    if snapshot["status"] == "PREPROCESS_PROVEN":
        return
    routing = location / "routing.json"
    if not routing.exists():
        began = time.monotonic()
        _ = run_cbb.threshold(snapshot["UB"], instance["m"], instance["c"], 4)
        dispatch_seconds = time.monotonic() - began
        policies = {}
        for policy in THRESHOLDS:
            arm = "PE" if policy == "always_pe" or (type(policy) is int and snapshot["gap"] <= policy) else "PI"
            policies[str(policy)] = {"route": arm, "wall_seconds": dispatch_seconds}
        freeze(routing, policies)
    cap = final_cap(instance["n"])
    proved = set()
    for arm in order:
        path = location / f"{arm}.json"
        if path.exists():
            record = read(path)
            verify_arm(record, arm, cap, snapshot, instance, location)
            if record["native"]["status"] == "PROVEN":
                proved.add(record["native"]["optimal_objective"])
            continue
        algorithm = "PE" if arm == "PE" else "PI"
        request = dict(mode="solve", algorithm=algorithm, instance=instance, snapshot=snapshot,
                       final_cap=cap)
        if arm in models_by_arm:
            model = models_by_arm[arm]
            request.update(branching_policy=model["method"], model_path=str(model["path"]), strict_learned=True)
        native, diagnostics = measured_stage(request, location / f"raw/{arm}", cap)
        if native.get("termination_reason") == "MEMORY_LIMIT":
            native["status"] = "MEMORY_LIMIT"
        record = dict(arm=arm, snapshot_id=snapshot["sha256"], native=native, diagnostics=diagnostics, cap=cap)
        verify_arm(record, arm, cap, snapshot, instance, location)
        if native["status"] == "PROVEN":
            proved.add(native["optimal_objective"])
        freeze(path, record)
    require(len(proved) <= 1, f"Matched optimal objectives disagree for {location}")


def reconstruct(original, location):
    prep = read(location / "preprocess.json")
    orchestration = prep["original_load_seconds"] + prep["snapshot_verification_seconds"]
    prep_wall = prep["diagnostics"]["wall_seconds"] + orchestration
    snapshot = prep["snapshot"]
    arms = {}
    if snapshot is not None and snapshot["status"] != "PREPROCESS_PROVEN":
        arms = {arm: read(location / f"{arm}.json") for arm in ARMS}
    routing = read(location / "routing.json") if arms else {}
    result = []
    for config in ARMS[:-1]:
        for policy in THRESHOLDS:
            selected = None
            final = final_charge = 0.
            preprocessing_charge = prep_wall
            if snapshot is None:
                preprocessing_charge = max(CAP_PREPROCESS, prep["diagnostics"]["wall_seconds"]) + orchestration
                status = prep["native"]["status"]
                if prep["native"].get("termination_reason") == "NO_VERIFIED_PREPROCESS_INCUMBENT":
                    status = "NO_ROUTABLE_SNAPSHOT"
            elif not arms:
                status = "PREPROCESS_PROVEN"
            else:
                # Use exactly the canonical inequality, including negative
                # routing gaps and a separate always-PI endpoint.
                route = routing[str(policy)]
                selected = "PE" if route["route"] == "PE" else config
                routing_seconds = route["wall_seconds"]
                payment = arms[selected]
                require(payment["snapshot_id"] == snapshot["sha256"], "Reconstructed snapshot mismatch")
                final = payment["diagnostics"]["wall_seconds"]
                status = payment["native"]["status"]
                final_charge = final if status == "PROVEN" else max(final, payment["cap"])
            if selected is None:
                routing_seconds = 0.
            result.append(dict(original=original["instance_id"], sha256=original["canonical_sha256"],
                               size=original["n_jobs"], family=original["family"], config=config,
                               threshold=policy, arm=selected, status=status,
                               proven=status in ("PROVEN", "PREPROCESS_PROVEN"),
                               wall_seconds=prep_wall + final + routing_seconds,
                               preprocess_seconds=prep_wall, routing_seconds=routing_seconds,
                               final_seconds=final, charged_seconds=preprocessing_charge + final_charge + routing_seconds))
    return result


def choose(rows):
    totals = {config: {} for config in ARMS[:-1]}
    result = {}
    for config, values in totals.items():
        for threshold in THRESHOLDS:
            paired_rows = [r for r in rows if r["config"] == config and r["threshold"] == threshold]
            values[str(threshold)] = dict(proofs=sum(r["proven"] for r in paired_rows),
                                          charged_seconds=sum(r["charged_seconds"] for r in paired_rows))
        best = min(THRESHOLDS, key=lambda t: (-values[str(t)]["proofs"],
                                             values[str(t)]["charged_seconds"], THRESHOLDS.index(t)))
        result[config] = {"chosen": best, "totals": values}
    return result


def main(cohort):
    gated = read(OUT / "verification/readiness.json")
    require(gated["status"] == "pass", "Pre-experiment readiness has not passed")
    rosters = read(ROSTERS)
    config = read(AUDIT)["active_preprocessing"]
    artifacts = models()
    identity = dict(rosters_sha256=sha(ROSTERS), data_sha256=sha(DATASET),
                    router_sha256=sha(ROUTER_WORKER), timing_worker_sha256=sha(WORKER), config=config,
                    model_sha256={arm: sha(model["path"]) for arm, model in artifacts.items()},
                    threshold_order=list(THRESHOLDS), arm_order_seed=42,
                    final_cap_by_size=[60, 180, 300, 600])
    if cohort != "validation":
        frozen = read(PROTOCOL)
        gate = read(TEST_GATE)
        require(frozen["identity"] == identity and gate["thresholds_sha256"] == sha(PROTOCOL)
                and gate["status"] == "pass",
                "Frozen validation results and test readiness are required before test access")
    destination = OUT / "evaluation" / cohort
    freeze(destination / "inputs.json", identity)
    result = []
    for index, original in enumerate(rosters["cohorts"][cohort]):
        order = list(ARMS)
        random.Random(42 + index).shuffle(order)
        directory = destination / original["instance_id"]
        measure(original, directory, config, artifacts, order)
        result.extend(reconstruct(original, directory))
        print(original["instance_id"], flush=True)
    freeze(destination / "reconstructed.json", result)
    if cohort == "validation":
        freeze(PROTOCOL, dict(identity=identity, selections=choose(result),
                              rows_sha256=sha(destination / "reconstructed.json")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cohort", choices=("validation", *COHORTS))
    main(parser.parse_args().cohort)
