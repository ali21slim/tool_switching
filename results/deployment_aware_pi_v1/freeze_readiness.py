"""Freeze reviewed pilot evidence and numerical collection limits."""

from collections import Counter
import math
from pathlib import Path

import psutil

from audit import OUT, freeze, read, require, sha
from collection import AUDIT, BUCKETS, CAPS, COLLECTOR, MEMORY, QUOTAS, ROUTER_WORKER, ROSTERS, TARGETED
from verify_timing import WORKER


def main():
    verify = OUT / "verification"
    checks = {name: verify / relative for name, relative in {
        "pilot_parity": "pilot-v1-checks/report.json",
        "supply": "pilot-supply/summary.json",
        "discovery_recovery": "recovery-discovery-v2/interruption.json",
        "teacher_recovery": "recovery-teacher/interruption.json",
        "worker_and_limits": "limits/report.json",
        "native_timing_and_root_proof": "timing-parity/report.json",
        "staged_scheduler": "campaign-integration/report.json",
        "historical_export_parity": "historical-export-check/native_parity.json",
        "router_ctest": "router-after.log",
        "pi_ctest": "pi-after.log",
        "python_tests": "python-after.log",
    }.items()}
    data = {name: read(path) for name, path in checks.items() if path.suffix == ".json"}
    parity = data["pilot_parity"]
    require(set(parity["historical_teacher_and_feature_parity"]) == {"10", "11", "12", "13"}
            and {x["route"] for x in parity["discovery_and_solver_parity"]} == {"PI", "PE"}
            and len(parity["rejected_label_mutations"]) >= 14, "Pilot parity checks are incomplete")
    supply = data["supply"]
    require(supply["profiles"] == 24 and set(supply["states"]) == {str(r) for r in BUCKETS}
            and set(supply["routing"]) == {"PI", "PE"}
            and supply["coverage"].get("PREPROCESS_PROVEN"), "Pilot coverage is incomplete")
    for name in ("discovery_recovery", "teacher_recovery"):
        checked = data[name]
        require(checked["orphan_count"] == 0 and checked["resumed_exit_code"] == 0 and checked["preserved"],
                "Incomplete process recovery evidence")
    require(len(data["native_timing_and_root_proof"]["parity"]) == 8
            and data["worker_and_limits"]["expired_parent_no_launch"], "Resource or timing verification incomplete")
    require({model for model in data["historical_export_parity"]["methods"]} == {"pi", "mlp", "xgboost"},
            "Historical model parity is incomplete")
    require(sum(data["staged_scheduler"]["selection"]["counts"].values()) > 0, "Staged scheduler was not exercised")
    for key, marker in (("router_ctest", "100% tests passed"),
                        ("pi_ctest", "100% tests passed"), ("python_tests", "67 passed")):
        require(marker in checks[key].read_text(encoding="utf-8-sig", errors="replace"),
                f"Native or Python regressions did not pass: {key}")

    sample_cost = Counter()
    complete = Counter()
    memory = Counter()
    for path in sorted((verify / "pilot-v1").glob("*/labels/*.json")):
        row = read(path)
        r = row["state"]["remaining_n"]
        sample_cost[r] += row["diagnostics"]["wall_seconds"]
        complete[r] += row["label"]["status"] == "COMPLETE"
        memory[row["diagnostics"]["memory_bytes"]] += 1
    require(sum(complete.values()) == 137 and set(complete) == set(BUCKETS) and set(memory) == {MEMORY},
            "Pilot sample cost or achieved memory allowance differs")
    per_group = {r: sample_cost[r] / complete[r] for r in BUCKETS}
    roster = read(ROSTERS)
    configs = {}
    projected = {}
    for split, quota in QUOTAS.items():
        estimate = sum(per_group[r] * quota[r] for r in BUCKETS) + len(roster["cohorts"][split]) * 12.
        # Includes censoring already observed. Round a doubled estimate up
        # to the next whole hour, then budget two equally contained workers.
        hours = math.ceil(2 * estimate / 3600)
        configs[split] = dict(workers=2, worker_seconds=hours * 3600,
                              wall_seconds=hours * 1800, parent_seconds=900.,
                              discovery_seconds=12.,
                              capture_limits=[128] * 8 + [48, 32, 24, 16])
        projected[split] = dict(worker_hours=estimate / 3600, hard_worker_hours=hours,
                                hard_wall_hours=hours / 2,
                                estimate_formula="sum(pilot all-attempt elapsed / complete vectors * target) + 12 s/original")
    resources = dict(total_memory_bytes=psutil.virtual_memory().total,
                     available_memory_at_freeze_bytes=psutil.virtual_memory().available,
                     logical_cpus=psutil.cpu_count())
    require(resources["available_memory_at_freeze_bytes"] * .8 >= 2 * MEMORY + 1024**3,
            "Host memory is too low for the planned two-worker campaign")
    config = dict(campaigns=configs, resources=resources, projections=projected,
                  memory_bytes=MEMORY, vector_caps={str(r): CAPS[r] for r in BUCKETS},
                  rosters_sha256=sha(ROSTERS), audit_sha256=sha(AUDIT),
                  collector_sha256=sha(COLLECTOR), router_sha256=sha(ROUTER_WORKER),
                  scheduling="all-original preprocessing/discovery first, fixed cyclic bucket order and parent rotation",
                  retries="compatible interrupted work only, no adaptive budget increases")
    path = OUT / "configs/collection-frozen.json"
    freeze(path, config)
    evidence = {name: dict(path=source.relative_to(OUT).as_posix(), sha256=sha(source))
                for name, source in checks.items()}
    executables = {path.name: sha(path) for path in (ROUTER_WORKER, COLLECTOR, TARGETED, WORKER)}
    freeze(verify / "readiness.json", dict(status="pass", phase=2, checks=evidence,
           collection_config_sha256=sha(path), executables=executables,
           pilot_cost_per_complete_vector_seconds=per_group, samples=complete,
           validation_unpruned_ceiling=parity["validation_nonpruned_ceilings"]))
    print("Readiness passed", projected)


if __name__ == "__main__":
    main()
