"""Compare reconstructed results with independent native C-B&B executions."""

from pathlib import Path

from audit import OUT, freeze, read, require, run_cbb, sha
from collection import AUDIT, EXT, ROSTERS, parent_instance
from evaluate import ARMS, PROTOCOL, TEST_GATE, final_cap, measured_stage, models

WORKER = OUT / f"verification/ssp_deployment_cbb{EXT}"


def representative(records):
    cohorts = {}
    for row in records:
        if row["status"] == "PREPROCESS_PROVEN":
            family = "preprocessing_proof"
        elif row["status"] == "PROVEN":
            family = "pe_proof" if row["arm"] == "PE" else "pi_proof"
        elif row["status"] == "TIME_LIMIT":
            family = "timeout"
        else:
            continue
        old = cohorts.get(family)
        if old is None or (row["size"], row["charged_seconds"], row["original"]) < (
                old["size"], old["charged_seconds"], old["original"]):
            cohorts[family] = row
    return cohorts.items()


def verify(original, choice, expected, config, parameters, destination, group):
    folder = destination / group / original["instance_id"]
    source = OUT / "evaluation" / "validation" / original["instance_id"]
    path = folder / "comparison.json"
    if path.exists():
        return read(path)
    instance = parent_instance(original)
    cap = final_cap(instance["n"])
    request = dict(instance=instance, threshold=choice, t_max=parameters["t_max"],
                   hgs=parameters["hgs"], preprocessing_cap=60., final_cap=cap)
    if config:
        request.update(branching_policy=config["method"], model_path=str(config["path"]), strict_learned=True)
    native, diagnostics = measured_stage(request, folder / "raw", 60. + cap, worker=WORKER)
    require(native.get("status") in ("PREPROCESS_PROVEN", "PROVEN", "TIME_LIMIT"), "Native end-to-end error")
    matched = read(source / "preprocess.json")["snapshot"]
    prep = native.get("preprocess")
    same = bool(matched and prep and all(matched[field] == prep[field] for field in ("UB", "LB", "witness")))
    if prep and prep.get("status") in ("PREPROCESS_PROVEN", "PREPROCESS_COMPLETE"):
        require(run_cbb.balanced.witness_objective(instance, prep["witness"]) == prep["UB"],
                "Native preprocessing witness invalid")
        if prep["status"] == "PREPROCESS_PROVEN":
            require(prep["LB"] == prep["UB"] and native["route"] is None, "Native preprocessing proof invalid")
        else:
            route = ("PI" if choice == "always_pi" else "PE" if choice == "always_pe"
                     else run_cbb.threshold(prep["UB"], instance["m"], instance["c"], choice))
            require(route == native["route"], "Native threshold does not agree with canonical routing")
    if same:
        expected_route = None if expected["arm"] is None else "PE" if expected["arm"] == "PE" else "PI"
        require(native["route"] == expected_route, "Reconstructed and native routes differ at the same snapshot")
        if native["status"] == expected["status"] == "PROVEN":
            matched_final = read(source / f"{expected['arm']}.json")["native"]
            require(all(native["final"][field] == matched_final[field]
                        for field in ("optimal_objective", "witness", "nodes", "valid_LB")),
                    "Native and reconstructed proof or search work differs for a matched snapshot")
        elif native["status"] != expected["status"]:
            require("TIME_LIMIT" in (native["status"], expected["status"]),
                    "Native and reconstructed proof states disagree")
    result = dict(original=original["instance_id"], threshold=choice, same_snapshot=same,
                  native=native, diagnostics=diagnostics, reconstructed=expected,
                  wall_difference_seconds=diagnostics["wall_seconds"] - expected["wall_seconds"])
    freeze(path, result)
    return result


def main():
    gate = read(TEST_GATE)
    require(gate["status"] == "pass" and gate["thresholds_sha256"] == sha(PROTOCOL), "Threshold gate differs")
    choices = read(PROTOCOL)["selections"]
    ar = models()
    config = read(AUDIT)["active_preprocessing"]
    roster = {row["instance_id"]: row for row in read(ROSTERS)["cohorts"]["validation"]}
    rows = read(OUT / "evaluation/validation/reconstructed.json")
    output = OUT / "evaluation/native_parity"
    reports = []
    for model in ARMS[:-1]:
        for threshold in tuple(dict.fromkeys((4, choices[model]["chosen"]))):
            scoped = [row for row in rows if row["config"] == model and row["threshold"] == threshold]
            for group, row in representative(scoped):
                reports.append(verify(roster[row["original"]], threshold, row, ar.get(model), config,
                                      output / model / str(threshold), group))
    require(any(item["same_snapshot"] for item in reports), "No directly comparable snapshots")
    freeze(output / "complete.json", dict(worker_sha256=sha(WORKER), tests=reports,
                                          direct_comparisons=sum(item["same_snapshot"] for item in reports)))


if __name__ == "__main__":
    main()
