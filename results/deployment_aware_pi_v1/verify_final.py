"""Check final tables, solver coverage and immutable timing evidence."""

from collections import Counter
import csv
from xml.etree import ElementTree

from analysis import verify_test_gate
from audit import OUT, freeze, read, require, sha
from collection import ROSTERS
from evaluate import ARMS, COHORTS, PROTOCOL, TEST_GATE, THRESHOLDS
from robustness import REPEAT_SUMMARIES
from timing_review import CORRECTIONS, EVIDENCE, primary_rows, repeat_location
from timing_safety import timing_fault


def csv_count(path):
    with path.open(encoding="utf-8", newline="") as source:
        return sum(1 for _ in csv.DictReader(source))


def main():
    gate = read(TEST_GATE)
    verify_test_gate(gate, sha(PROTOCOL))
    roster = read(ROSTERS)["cohorts"]
    corrections = read(CORRECTIONS / "complete.json")
    inventory = EVIDENCE / "anomalies.json"
    require(sha(inventory) == corrections["anomalies_sha256"], "Timing inventory changed")
    anomalies = read(inventory)
    for item in anomalies:
        require(sha(OUT / item["path"]) == item["sha256"], "Original anomaly record changed")
        location = CORRECTIONS / item["cohort"] / item["original"]
        if item["run"] != "primary":
            location /= item["run"]
        correction = read(location / "correction.json")
        require(item["arm"] in correction["invalid"], "Recorded anomaly lacks a qualified replacement")
        diagnostics = read(location / f"{item['arm']}.json")["diagnostics"]
        require("awake_seconds" in diagnostics and timing_fault(diagnostics) is None,
                "Replacement lacks qualified awake timing")
        require(all(sha(location / name) == digest for name, digest in correction["valid_records"].items()),
                "Timing replacement changed")
    repeat_arms = 0
    all_primary = 0
    for cohort in COHORTS:
        corrected = CORRECTIONS / cohort / "reconstructed.json"
        require(sha(corrected) == corrections["rows_sha256"][cohort], "Corrected table changed")
        rows = primary_rows(cohort)
        expected = {row["instance_id"]: row["canonical_sha256"] for row in roster[cohort]}
        policies = {(arm, threshold) for arm in ARMS[:-1] for threshold in THRESHOLDS}
        observed = Counter((row["original"], row["sha256"], row["config"], row["threshold"]) for row in rows)
        require(observed == Counter((name, digest, arm, threshold) for name, digest in expected.items()
                                    for arm, threshold in policies), f"Invalid primary coverage for {cohort}")
        all_primary += len(expected)
        table_path = OUT / "tables" / cohort
        require(csv_count(table_path / "paired_policy_rows.csv") == len(rows), "Primary table coverage changed")
        require(len(read(table_path / "paired_summary.json")) == len(policies), "Paired sweep is incomplete")
        for figure in ("charged_seconds.svg", "proofs.svg", "standalone_and_deployment_aware.svg"):
            require(ElementTree.parse(OUT / "figures" / cohort / figure).getroot().tag.endswith("}svg"),
                    f"Invalid figure {figure}")
        plan = read(OUT / "evaluation" / cohort / "repeats/plan.json")["flags"]
        summary = REPEAT_SUMMARIES / cohort
        committed = read(summary / "complete.json")
        require(set(committed) == set(plan), "Repeat coverage differs from the frozen plan")
        for name, digest in committed.items():
            require(sha(summary / name / "median.json") == digest, "Repeat median changed")
            for repeat in range(2, gate["repeat"]["total_runs"] + 1):
                location = repeat_location(cohort, name, f"run-{repeat}")
                snapshot = read(location / "preprocess.json")["snapshot"]
                for arm in ARMS:
                    row = read(location / f"{arm}.json")
                    require(row["snapshot_id"] == snapshot["sha256"] and row["arm"] == arm,
                            "Repeat arm is mismatched")
                    repeat_arms += 1
    require(all_primary == 170 and repeat_arms == 912, "Expected coverage differs from signed-off totals")
    seed_sizes = {}
    selected = {arm: entry["chosen"] for arm, entry in read(PROTOCOL)["selections"].items()}
    for seed in gate["robustness"]["seeds"]:
        seed_sizes[str(seed)] = {}
        for cohort, names in gate["robustness"]["cohorts"].items():
            path = OUT / f"evaluation/seed_robustness/seed_{seed}/{cohort}/reconstructed.json"
            rows = read(path)
            observed = Counter((row["original"], row["config"], row["threshold"]) for row in rows)
            expected = Counter((name, arm, threshold) for name in names for arm in ("C0", "C3", "C4")
                               for threshold in {4, selected[arm]})
            require(observed == expected, "Seed robustness coverage differs from the frozen plan")
            seed_sizes[str(seed)][cohort] = len(names)
    artifacts = [OUT / "REPORT.md", *sorted((OUT / "tables").rglob("*")), *sorted((OUT / "figures").rglob("*"))]
    freeze(OUT / "verification/final-results.json", dict(status="pass", primary_originals=all_primary,
           additional_repeats=repeat_arms, timing_corrections=len(anomalies), seed_coverage=seed_sizes,
           artifacts={p.relative_to(OUT).as_posix(): sha(p) for p in artifacts if p.is_file()}))


if __name__ == "__main__":
    main()
