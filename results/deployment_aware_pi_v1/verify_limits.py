"""Exercise the new collector's active interfaces and contained failure paths."""

import os
from pathlib import Path
import time

from audit import OUT, freeze, read, require, sha
from collection import COLLECTOR, MEMORY, MEMO, ROSTERS, Budget, BudgetExpired, Process, parent_instance, stage


def main():
    directory = OUT / "verification/limits"
    pilot = OUT / "verification/pilot-v1"
    sample = next(item for item in read(pilot / "roster.json")
                  if item["instance_id"] == "Catanzaro__Tabela1__datB9")
    instance = parent_instance(sample)
    snapshot = read(pilot / sample["instance_id"] / "preprocess.json")["snapshot"]
    base = dict(mode="discover_deployment", instance=instance, snapshot=snapshot,
                capture_limits=[2] * 12, discovery_cap=8.)
    invalid = {
        "nonbinary": dict(base, instance=dict(instance, requirements=[[-1] * instance["m"],
                                                                     *instance["requirements"][1:]])),
        "inconsistent_dims": dict(base, instance=dict(instance, n=instance["n"] + 1)),
        "bad_witness": dict(base, snapshot=dict(snapshot, witness=[0] * instance["n"])),
        "bad_upper": dict(base, snapshot=dict(snapshot, UB=snapshot["UB"] - 1)),
        "bad_lower": dict(base, snapshot=dict(snapshot, LB=snapshot["UB"])),
        "boolean_duration": dict(base, discovery_cap=True),
        "fractional_capture_limit": dict(base, capture_limits=[1.5] * 12),
    }
    responses = {}
    for name, request in invalid.items():
        budget = Budget(time.monotonic(), 5.)
        events, diagnostics = stage(COLLECTOR, request, directory / "raw" / name,
                                    4., budget.work_deadline, budget)
        result = events[-1]
        require(result["status"] == "ERROR" and diagnostics["exit_code"] != 0,
                f"Native collector accepted {name}")
        responses[name] = dict(result=result, diagnostics=diagnostics)

    budget = Budget(time.monotonic(), 5.)
    proc = Process([str(COLLECTOR)], directory / "raw/killed-worker",
                   dict(base, native_seconds=4., memo_limit=MEMO), 4., "STAGE_TIME_LIMIT", budget, MEMORY)
    try:
        child_pid = proc.child.pid
        proc.child.kill()
        proc.child.wait(timeout=2)
        failed = proc.poll()
        require(failed.reason == "PROCESS_ERROR" and not proc.memory.active,
                "Crash did not release the worker reservation")
    finally:
        proc.stop()

    expired = Budget(time.monotonic(), 3.)
    try:
        stage(COLLECTOR, base, directory / "raw/expired-parent", 2., time.monotonic() - 1., expired)
    except BudgetExpired:
        require(not (directory / "raw/expired-parent").exists(), "Expired deadline launched a native worker")
    else:
        raise ValueError("An expired parent deadline was ignored")
    report = dict(platform=os.name, native_worker=sha(COLLECTOR), roster=sha(ROSTERS),
                  malformed_requests=responses, forced_worker_failure=failed.reason,
                  killed_worker_pid=child_pid, expired_parent_no_launch=True)
    freeze(directory / "report.json", report)
    print(report)


if __name__ == "__main__":
    main()
