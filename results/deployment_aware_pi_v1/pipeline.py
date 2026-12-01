"""Continue the approved experiment between acceptance gates and record attempts."""

import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import sys
import time

from audit import OUT, ROOT, read, require, sha
from evaluate import COHORTS
from paired_journal import atomic_json
from run_pi_depth1_dataset_a2_v1 import writer

LEDGER = OUT / "run_ledger.json"


def utc():
    return datetime.now(timezone.utc).isoformat()


def inputs():
    paths = [
        OUT / "configs/collection-frozen.json", OUT / "manifests/rosters-v1.json",
        OUT / "verification/readiness.json", OUT / "dataset/deployment_aware/manifest.json",
        OUT / "evaluation/validation/thresholds.json", OUT / "evaluation/validation/frozen-test-gate.json",
        *sorted(OUT.glob("models/deployment_aware/*/seed_*/complete.json")),
    ]
    return {path.relative_to(OUT).as_posix(): sha(path) for path in paths if path.is_file()}


def invoke(ledger, phase, name, script, arguments, artifacts):
    path = OUT / script
    outputs = [OUT / item for item in artifacts]
    record = ledger["operations"].get(name, {})
    if record.get("state") == "complete":
        require(all(restored.is_file() and sha(restored) == record["artifacts"][relative]
                    for restored, relative in zip(outputs, artifacts)), f"Committed phase result changed: {name}")
        return
    if record:
        previous = dict(record)
        if previous.get("state") == "running":
            previous["state"] = "interrupted"
        ledger.setdefault("prior_attempts", {}).setdefault(name, []).append(previous)
    cmd = [sys.executable, "-u", "-B", str(path), *arguments]
    logs = OUT / "logs"
    logs.mkdir(exist_ok=True)
    log = logs / f"{name}-{time.time_ns()}.log"
    entry = dict(phase=phase, state="running", command=cmd, source_sha256=sha(path),
                 inputs=inputs(), seed=int(arguments[-1]) if phase == 4 else None,
                 started_utc=utc(), log=log.relative_to(OUT).as_posix(), artifacts=artifacts)
    ledger["operations"][name] = entry
    atomic_json(LEDGER, ledger)
    start = time.monotonic()
    exit_code = None
    print(f"Phase {phase} {name}", flush=True)
    try:
        with log.open("w", encoding="utf-8") as output:
            result = subprocess.run(cmd, cwd=ROOT, stdout=output, stderr=subprocess.STDOUT)
            exit_code = result.returncode
        require(exit_code == 0, f"{name} exited with {exit_code}. See {log}")
        entry["artifacts"] = {relative: sha(artifact) for artifact, relative in zip(outputs, artifacts)}
        entry["state"] = "complete"
    except BaseException as failure:
        entry["state"] = "failed" if exit_code is not None else "blocked"
        entry["error"] = str(failure)
        raise
    finally:
        entry.update(finished_utc=utc(), duration_seconds=time.monotonic() - start, exit_status=exit_code)
        atomic_json(LEDGER, ledger)


def operations(optimized=False):
    if optimized:
        yield 3, "optimized-collection", "fast_campaign.py", [], ["dataset/deployment_aware_optimized/manifest.json"]
    else:
        yield 3, "collection", "campaign.py", ["all"], ["dataset/deployment_aware/manifest.json"]
    for method in ("mlp", "xgboost"):
        for seed in (42, 43, 44):
            yield 4, f"{method}-{seed}", "train.py", [method, str(seed)], [
                f"models/deployment_aware/{method}/seed_{seed}/complete.json"]
    yield 5, "validation", "evaluate.py", ["validation"], ["evaluation/validation/thresholds.json"]
    yield 5, "freeze-threshold-protocol", "qualify_test.py", [], ["evaluation/validation/frozen-test-gate.json"]
    for cohort in COHORTS:
        yield 6, cohort, "evaluate.py", [cohort], [f"evaluation/{cohort}/reconstructed.json"]
    yield 6, "native-parity", "verify_end_to_end.py", [], ["evaluation/native_parity/complete.json"]
    yield 6, "timing-qualification", "qualify_timing.py", [], ["verification/continuation-timing/qualification.json"]
    yield 6, "timing-corrections", "timing_review.py", [], ["evaluation/timing_corrected/complete.json"]
    yield 6, "corrected-repeats", "robustness.py", ["repeats"], [
        f"evaluation/timing_corrected/repeat_summaries/{cohort}/complete.json" for cohort in COHORTS]
    yield 6, "seed-robustness", "robustness.py", ["seeds"], [
        f"evaluation/seed_robustness/seed_{seed}/{cohort}/reconstructed.json"
        for seed in (43, 44) for cohort in ("frozen_e11", "fresh_holdout")]
    for cohort in COHORTS:
        yield 7, f"analyze-{cohort}", "analysis.py", [cohort], [f"tables/{cohort}/paired_summary.json"]
    yield 7, "generalization", "generalization.py", [], ["tables/generalization.json"]
    yield 7, "final-report", "report.py", [], ["REPORT.md", "tables/comparisons.json"]
    yield 7, "verify-final", "verify_final.py", [], ["verification/final-results.json"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--from-phase", type=int, choices=range(3, 8), default=3)
    parser.add_argument("--optimized", action="store_true")
    args = parser.parse_args()
    with writer(OUT):
        if args.optimized:
            os.environ["SSP_DEPLOYMENT_OPTIMIZED"] = "1"
        else:
            os.environ.pop("SSP_DEPLOYMENT_OPTIMIZED", None)
        readiness_path = OUT / "verification/readiness.json"
        require(read(readiness_path)["status"] == "pass", "Run and verify the pre-experiment readiness phases first")
        digest = sha(readiness_path)
        ledger = read(LEDGER) if LEDGER.exists() else dict(protocol="Deployment-aware PI V1",
                                                        readiness_sha256=digest, operations={})
        require(ledger["readiness_sha256"] == digest, "Readiness manifest changed")
        for op in operations(args.optimized):
            if op[0] >= args.from_phase:
                invoke(ledger, *op)


if __name__ == "__main__":
    main()
