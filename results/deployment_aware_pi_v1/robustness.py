"""Execute the validation-frozen repeat and seed robustness protocols."""

import argparse
import random
import statistics

from audit import OUT, freeze, read, require, sha
from collection import AUDIT, ROSTERS
from evaluate import ARMS, COHORTS, PROTOCOL, TEST_GATE, measure, models, reconstruct
from timing_review import CORRECTIONS, primary_location, primary_rows, repeat_location
from timing_safety import keep_awake

REPEAT_SUMMARIES = CORRECTIONS / "repeat_summaries"


def flagged(rows, contract):
    if not rows:
        return []
    charges = [row["charged_seconds"] for row in rows]
    proven = {row["proven"] for row in rows}
    rules = []
    if any(row["status"] == "PROVEN" and row["final_seconds"] < contract["short_proof_seconds"] for row in rows):
        rules.append("short_measurement")
    if (max(charges) - min(charges) >= contract["regression_seconds"]
            and max(charges) >= contract["regression_ratio"] * min(charges)):
        rules.append("major_regression")
    if len(proven) > 1 and contract["flag_proof_status_disagreements"]:
        rules.append("proof_disagreement")
    return rules


def repeats(cohort, roster, config, contract):
    primary = OUT / "evaluation" / cohort
    records = primary_rows(cohort)
    output = primary / "repeats"
    summaries = REPEAT_SUMMARIES / cohort
    if (summaries / "complete.json").exists():
        for name, digest in read(summaries / "complete.json").items():
            require(sha(summaries / name / "median.json") == digest, "Committed repeat summary differs")
        return
    plan = {}
    for original in roster:
        name = original["instance_id"]
        prep = read(primary / name / "preprocess.json")
        if not prep["snapshot"] or prep["snapshot"]["status"] != "ROUTE_ELIGIBLE":
            continue
        preparation = (prep["diagnostics"]["wall_seconds"] + prep["original_load_seconds"]
                       + prep["snapshot_verification_seconds"])
        rows = []
        for arm in ARMS:
            result = read(primary / name / f"{arm}.json")
            status = result["native"]["status"]
            final = result["diagnostics"]["wall_seconds"]
            proven = status == "PROVEN"
            charge = final if proven else max(final, result["cap"])
            rows.append(dict(status=status, final_seconds=final, proven=proven,
                             charged_seconds=preparation + charge))
        if reasons := flagged(rows, contract):
            plan[name] = reasons
    freeze(output / "plan.json", dict(primary_sha256=sha(primary / "reconstructed.json"), flags=plan))
    artifacts = models()
    by_name = {}
    for row in records:
        by_name.setdefault(row["original"], []).append(row)
    for index, original in enumerate(roster):
        name = original["instance_id"]
        if name not in plan:
            continue
        if (summaries / name / "median.json").exists():
            continue
        measurements = list(by_name[name])
        for repeat in range(2, contract["total_runs"] + 1):
            location = repeat_location(cohort, name, f"run-{repeat}")
            if not all((location / f"{arm}.json").is_file() for arm in ARMS):
                order = list(ARMS)
                random.Random(42 + index + repeat * 100_000).shuffle(order)
                measure(original, location, config, artifacts, order,
                        existing_preprocess=primary_location(cohort, name) / "preprocess.json")
            measurements.extend(reconstruct(original, location))
        group = {}
        for row in measurements:
            group.setdefault((row["config"], row["threshold"]), []).append(row)
        summary = [dict(config=config_id, threshold=threshold,
                        charged_median=statistics.median(row["charged_seconds"] for row in rows),
                        wall_median=statistics.median(row["wall_seconds"] for row in rows),
                        proof_runs=sum(row["proven"] for row in rows), runs=len(rows))
                   for (config_id, threshold), rows in group.items()]
        freeze(summaries / name / "median.json", summary)
        print(f"Repeat median {cohort} {name}", flush=True)
    freeze(summaries / "complete.json", {name: sha(summaries / name / "median.json") for name in plan})


def seeded(rosters, config, gate, protocol):
    for seed in gate["robustness"]["seeds"]:
        artifacts = models(seed)
        for cohort, names in gate["robustness"]["cohorts"].items():
            main = OUT / "evaluation" / cohort
            require((main / "reconstructed.json").is_file(), f"Missing primary seed records for {cohort}")
            output = OUT / f"evaluation/seed_robustness/seed_{seed}/{cohort}"
            rows = []
            for index, original in enumerate(rosters[cohort]):
                name = original["instance_id"]
                if name not in names:
                    continue
                location = output / name
                baseline = primary_location(cohort, name)
                snapshot = read(baseline / "preprocess.json")["snapshot"]
                controls = ("C0", "C1", "C2", "PE")
                if snapshot is not None and snapshot["status"] == "ROUTE_ELIGIBLE":
                    for arm in controls:
                        filename = f"{arm}.json"
                        freeze(location / filename, read(baseline / filename))
                order = ["C3", "C4"]
                random.Random(42 + index + seed * 10).shuffle(order)
                measure(original, location, config, artifacts, [*controls, *order],
                        existing_preprocess=baseline / "preprocess.json")
                for row in reconstruct(original, location):
                    rule = protocol["selections"][row["config"]]["chosen"]
                    if row["config"] in ("C0", "C3", "C4") and row["threshold"] in (4, rule):
                        rows.append(row)
                print(f"Seed {seed} {cohort} {name}", flush=True)
            require({row["original"] for row in rows} == set(names), "Seed robustness roster differs")
            freeze(output / "reconstructed.json", rows)


def main(mode):
    gate = read(TEST_GATE)
    protocol = read(PROTOCOL)
    require(gate["status"] == "pass" and gate["thresholds_sha256"] == sha(PROTOCOL), "Test gate differs")
    rosters = read(ROSTERS)["cohorts"]
    config = read(AUDIT)["active_preprocessing"]
    require((CORRECTIONS / "complete.json").is_file(), "Timing correction audit is required")
    with keep_awake():
        if mode == "repeats":
            for cohort in COHORTS:
                repeats(cohort, rosters[cohort], config, gate["repeat"])
        else:
            seeded(rosters, config, gate, protocol)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("repeats", "seeds"))
    main(parser.parse_args().mode)
