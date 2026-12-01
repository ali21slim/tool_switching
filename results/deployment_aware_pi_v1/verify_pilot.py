"""Check complete pilot outputs against the canonical deployment and teacher."""

import argparse
from collections import Counter
import copy
from pathlib import Path
import time

from audit import OUT, PI, freeze, read, require, run_cbb, sha
from collection import (
    CAPS, MEMORY, ROUTER_WORKER, ROSTERS, TARGETED, Budget, final_result,
    parent_instance, stage, state_key, verify_vector,
)


def rejected_mutations(label, state):
    mutations = {
        "fractional_cost": ("Q1", 0, "Q1", 1.5),
        "boolean_cost": ("Q1", 0, "Q1", True),
        "string_cost": ("Q1", 0, "Q1", "10"),
        "negative_cost": ("Q1", 0, "Q1", -1),
        "zero_cost": ("Q1", 0, "Q1", 0),
        "overflow_cost": ("Q1", 0, "Q1", 1 << 63),
        "infinite_cost": ("Q1", 0, "Q1", float("inf")),
        "duplicate_job": ("Q1", 1, "job", label["Q1"][0]["job"]),
        "bad_job": ("Q1", 0, "job", -1),
        "nonfinite_feature": ("features", 0, 0, float("nan")),
        "wrong_minimum": ("Q1_min", label["Q1_min"] + 1),
        "invalid_tie_count": ("tie_count", False),
        "incomplete": ("Q1", label["Q1"][:-1]),
        "censored": ("status", "CENSORED"),
    }
    for name, mutation in mutations.items():
        probe = copy.deepcopy(label)
        obj = probe
        for field in mutation[:-2]:
            obj = obj[field]
        obj[mutation[-2]] = mutation[-1]
        try:
            verify_vector(probe, state)
        except (ValueError, KeyError):
            continue
        raise ValueError(f"Strict validation accepted {name}")
    return sorted(mutations)


def proof_constraints(result, instance, snapshot):
    witness = result["witness"]
    require(run_cbb.balanced.witness_objective(instance, witness) == result["UB"],
            "Pilot returned an infeasible final witness")
    require(snapshot["LB"] <= result["valid_LB"] <= result["UB"] <= snapshot["UB"],
            "Final proof bounds are inconsistent")
    if result["status"] == "PROVEN":
        require(result["valid_LB"] == result["UB"], "Proof did not close the gap")


def main(run, output_name):
    pilot = OUT / "verification" / run
    rosters = read(ROSTERS)
    protected = set(rosters["protected_canonical_sha256"])
    config = read(pilot / "config.json")
    require(config["rosters_sha256"] == sha(ROSTERS), "Pilot roster provenance differs")
    records = {entry["instance_id"]: entry for entry in rosters["cohorts"]["train"]}
    root = OUT / "verification" / output_name
    exclusions = set(records)
    observed = set()
    discoveries = []
    checked_label = {}
    mutants = []
    counts = Counter()
    for path in sorted(pilot.glob("*/discovery.json")):
        name = path.parent.name
        require(name in exclusions, f"Unexpected original in pilot: {name}")
        record = records[name]
        require(record["canonical_sha256"] not in protected, "Protected pilot original")
        instance = parent_instance(record)
        snapshot = read(path.parent / "preprocess.json")["snapshot"]
        run_cbb.validate_snapshot(snapshot, instance, config["preprocessing"])
        saved = read(path)
        result = saved["result"]
        if result.get("status") == "PROVEN":
            proof_constraints(result, instance, snapshot)
            budget = Budget(time.monotonic(), 12.)
            request = dict(mode="solve", algorithm="PI", snapshot=snapshot, instance=instance, final_cap=10.)
            events, diagnostics = stage(ROUTER_WORKER, request, root / "raw/solver",
                                        10., budget.work_deadline, budget)
            reference = final_result(events, diagnostics)
            proof_constraints(reference, instance, snapshot)
            fields = ("status", "UB", "valid_LB", "witness", "nodes", "root_LB")
            require(all(result[field] == reference[field] for field in fields),
                    f"Discovery and published solver disagree for {name}")
            for field in ("initial_UB", "initial_LB", "initial_witness", "snapshot_sha256"):
                require(result["initialization"][field] == reference[field], f"Initialization mismatch: {field}")
            discoveries.append(dict(instance_id=name, route=snapshot["baseline_route"], nodes=result["nodes"],
                                    states=len(saved["states"]), raw_dir=diagnostics["raw_dir"]))
        for label_path in sorted((path.parent / "labels").glob("*.json")):
            item = read(label_path)
            state, label = item["state"], item["label"]
            key, _ = state_key(state, record, snapshot, instance)
            require(key == item["state_key"] == label_path.stem and key not in observed,
                    "Duplicate or inconsistent state identity")
            observed.add(key)
            r = state["remaining_n"]
            counts[f"{r}:{label['status']}"] += 1
            if label["status"] != "COMPLETE":
                continue
            verify_vector(label, state)
            if not mutants:
                mutants = rejected_mutations(label, state)
            if r >= 10 and r not in checked_label:
                budget = Budget(time.monotonic(), CAPS[r] + 30.)
                request = dict(mode="evaluate", evaluator="legacy", min_remaining=10, max_remaining=13,
                               instance=str(PI / record["normalized_path"]), snapshot=state)
                events, diagnostics = stage(TARGETED, request, root / "raw/teacher",
                                            CAPS[r], budget.work_deadline, budget,
                                            native_time_field="seconds", memory=MEMORY)
                reference = next((event for event in reversed(events)
                                  if event.get("status") == "COMPLETE"), None)
                if reference is not None and not diagnostics["watchdog"]:
                    verify_vector(reference, state)
                    fields = ("Q1", "minimizing_jobs", "selected_job", "features", "feature_names")
                    require(all(label[field] == reference[field] for field in fields),
                            f"Deployment teacher differs from targeted teacher for {name}/{r}")
                    checked_label[r] = dict(instance_id=name, state_key=key, raw_dir=diagnostics["raw_dir"])

    # PI starts from a two-job seed. Even a completely unpruned tree has only
    # one root and then 3, 12 and 60 states at the next three depths.
    ceilings = Counter()
    for row in rosters["cohorts"]["validation"]:
        n = row["n_jobs"]
        width = 1
        for prefix_size in range(2, n - 1):
            ceilings[n - prefix_size] += width
            width *= prefix_size + 1
    report = dict(pilot=run, discovery_and_solver_parity=discoveries,
                  historical_teacher_and_feature_parity=checked_label,
                  rejected_label_mutations=mutants, verified_label_counts=dict(counts),
                  validation_nonpruned_ceilings={r: ceilings[r] for r in range(10, 14)})
    freeze(root / "report.json", report)
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("run", default="pilot-v1", nargs="?")
    parser.add_argument("--output")
    args = parser.parse_args()
    require(args.run.isascii() and args.run.replace("-", "").isalnum(), "Invalid pilot name")
    output_name = args.output or f"{args.run}-checks"
    require(output_name.isascii() and output_name.replace("-", "").isalnum(), "Invalid output name")
    main(args.run, output_name)
