"""Print current progress without touching the running experiment."""

from collections import Counter
from datetime import datetime, timezone
import json

from audit import OUT, read


def continuation_status():
    evaluation = OUT / "evaluation"
    gate_path = evaluation / "validation/frozen-test-gate.json"
    if not gate_path.is_file():
        return {}
    gate = read(gate_path)
    cohorts = ("frozen_e11", "cross_size", "independent_holdout", "fresh_holdout")
    arms = {"C0", "C1", "C2", "C3", "C4", "PE"}
    repeats = {}
    for cohort in cohorts:
        root = evaluation / cohort / "repeats"
        plan_path = root / "plan.json"
        plan = read(plan_path)["flags"] if plan_path.is_file() else None
        repeats[cohort] = dict(committed=sum(path.stem in arms for path in root.glob("*/run-*/*.json")),
                               planned=len(plan) * len(arms) * (gate["repeat"]["total_runs"] - 1)
                               if plan is not None else None)
    correction_root = evaluation / "timing_corrected"
    inventory = OUT / "verification/continuation-timing/anomalies.json"
    replaced = 0
    for path in correction_root.glob("*/*/correction.json"):
        replaced += len(read(path)["invalid"])
    for path in correction_root.glob("*/*/run-*/correction.json"):
        replaced += len(read(path)["invalid"])
    seeds = {}
    for seed in gate["robustness"]["seeds"]:
        seeds[seed] = {}
        for cohort, names in gate["robustness"]["cohorts"].items():
            root = evaluation / f"seed_robustness/seed_{seed}/{cohort}"
            seeds[seed][cohort] = dict(originals_planned=len(names),
                pi_arms_committed=sum(path.stem in {"C3", "C4"} for path in root.glob("*/*.json")),
                reconstructed=(root / "reconstructed.json").is_file())
    return dict(invalid_measurements=len(read(inventory)) if inventory.is_file() else None,
                corrected_measurements=replaced, repeats=repeats, seeds=seeds)


def main():
    ledger_file = OUT / "run_ledger.json"
    ledger = read(ledger_file) if ledger_file.exists() else {}
    optimized = "optimized-collection" in ledger.get("operations", {})
    dataset = OUT / "dataset" / ("deployment_aware_optimized" if optimized else "deployment_aware")
    status = {}
    rosters = read(OUT / "manifests/rosters-v1.json")["cohorts"]
    for split in ("train", "validation"):
        folder = dataset / split
        reports = list(folder.glob("*/coverage.json"))
        label_status = Counter()
        completed_by_bucket = Counter()
        selection = folder / "selection.json"
        if selection.is_file():
            selected = read(selection)
            for key, count in selected["raw_status_counts"].items():
                r, state = key.split(":", 1)
                label_status[state] += count
                if state == "COMPLETE":
                    completed_by_bucket[int(r)] += count
        else:
            for path in folder.glob("*/labels/*.json"):
                row = read(path)
                state = row["label"]["status"]
                label_status[state] += 1
                if state == "COMPLETE":
                    completed_by_bucket[row["state"]["remaining_n"]] += 1
        status[split] = dict(originals_accounted=len(reports),
                             roster_originals=len(rosters[split]),
                             committed_vector_attempts=sum(label_status.values()),
                             vector_status=dict(label_status),
                             complete_vectors_by_r=dict(sorted(completed_by_bucket.items())),
                             coverage=dict(Counter(read(path)["status"] for path in reports)))
        if selection.is_file():
            status[split]["frozen_selected_groups"] = selected["counts"]
    evaluations = {}
    for cohort in ("validation", "frozen_e11", "cross_size", "independent_holdout", "fresh_holdout"):
        originals = {entry["instance_id"] for entry in rosters[cohort]}
        operation = ledger.get("operations", {}).get(cohort)
        recorded = set()
        if operation is not None:
            log = OUT / operation["log"]
            if log.is_file():
                recorded = set(log.read_text(encoding="utf-8", errors="replace").splitlines()) & originals
        evaluations[cohort] = dict(state=operation["state"] if operation else "pending",
                                   completed=len(recorded), total=len(originals))
    print(json.dumps(dict(checked_at_utc=datetime.now(timezone.utc).isoformat(),
                          dataset_variant=dataset.name,
                          operations={key: {"state": "superseded" if optimized and key == "collection"
                                           else value["state"], "log": value["log"]}
                                      for key, value in ledger.get("operations", {}).items()},
                          collection=status,
                          evaluation=evaluations,
                          continuation=continuation_status(),
                          report_exists=(OUT / "REPORT.md").exists()),
                     indent=2))


if __name__ == "__main__":
    main()
