"""Report audited deployment-aware and historical label composition."""

from collections import Counter, defaultdict
import csv
import io
from pathlib import Path
import sys

from audit import OUT, ROOT, freeze, read, require, sha
from collection import BUCKETS, QUOTAS, ROSTERS
from train import DATASET


def csv_table(destination, rows):
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    destination.write_text(output.getvalue(), encoding="utf-8", newline="")


def summarize():
    manifest = read(DATASET)
    rosters = read(ROSTERS)["cohorts"]
    table = []
    details = {}
    for split in ("train", "validation"):
        location = DATASET.parent / split
        selected = {OUT / item["path"]: item["instance_id"] for item in manifest["splits"][split]}
        coverage = read(location / "coverage.json")
        chosen = defaultdict(Counter)
        roles = Counter()
        parent_counts = Counter()
        label_status = Counter()
        strata = defaultdict(Counter)
        times = Counter()
        original_routes = Counter()
        for row in rosters[split]:
            name = row["instance_id"]
            folder = location / name
            roles[coverage[name]["status"]] += 1
            snapshot = None
            for stage in ("preprocess", "discovery"):
                path = folder / f"{stage}.json"
                if path.exists():
                    stage_record = read(path)
                    times[stage] += stage_record["diagnostics"]["wall_seconds"]
                    if stage == "preprocess":
                        snapshot = stage_record.get("snapshot")
            if snapshot and snapshot["status"] == "ROUTE_ELIGIBLE":
                original_routes[snapshot["baseline_route"]] += 1
            for path in (folder / "labels").glob("*.json"):
                sample = read(path)
                state, label = sample["state"], sample["label"]
                r = state["remaining_n"]
                label_status[r, label["status"]] += 1
                times["teacher"] += sample["diagnostics"]["wall_seconds"]
                if path not in selected:
                    continue
                require(selected.pop(path) == name and snapshot is not None, "Selected label parent differs")
                chosen[r]["groups"] += 1
                chosen[r]["candidate_rows"] += len(label["Q1"])
                chosen[r]["multiple_minima"] += label["tie_count"] > 1
                chosen[r]["published_is_minimal"] += label["B_PI"] == label["Q1_min"]
                chosen[r]["published_absolute_regret_total"] += label["B_PI"] - label["Q1_min"]
                parent_counts[r, name] += 1
                strata["route"][snapshot["baseline_route"]] += 1
                strata["routing_gap"][snapshot["gap"]] += 1
                strata["certified_gap"][snapshot["UB"] - snapshot["LB"]] += 1
                strata["incumbent_improvement"][snapshot["UB"] - state["U"]] += 1
                strata["depth"][state["depth"]] += 1
                strata["size"][snapshot["instance"]["n"]] += 1
                strata["family"][snapshot["instance"]["family"]] += 1
        require(not selected, f"Selected labels are absent from the {split} collection")
        for r in BUCKETS:
            parents = [count for (band, _), count in parent_counts.items() if band == r]
            stats = chosen[r]
            table.append(dict(split=split, remaining=r, target=QUOTAS[split][r],
                              accepted=stats["groups"], candidate_rows=stats["candidate_rows"],
                              shortfall=QUOTAS[split][r] - stats["groups"],
                              unique_parents=len(parents), max_from_one_parent=max(parents, default=0),
                              full_vectors_seen=label_status[r, "COMPLETE"], censored=label_status[r, "CENSORED"],
                              tie_groups=stats["multiple_minima"], published_is_minimal=stats["published_is_minimal"],
                              published_absolute_regret_total=stats["published_absolute_regret_total"]))
        details[split] = dict(originals=len(rosters[split]), outcomes=dict(roles), worker_seconds=dict(times),
                              routable_originals_by_baseline_route=dict(original_routes),
                              distributions={key: dict(counts) for key, counts in strata.items()},
                              per_original_groups={name: {str(r): parent_counts[r, name] for r in BUCKETS}
                                                   for name in sorted({name for _, name in parent_counts})})
    sys.path.insert(0, str(ROOT / "scripts"))
    from run_ssp_students import load_pi
    old, metadata = load_pi()
    historical = {}
    for split in ("train", "validation"):
        states = old[split]
        historical[split] = [
            dict(remaining=r, groups=len(subset), candidate_rows=r * len(subset),
                 original_count=len({row.instance for row in subset}),
                 tie_groups=sum(int((row.q == row.q.min()).sum()) > 1 for row in subset),
                 published_is_minimal=sum(row.q[row.remaining.index(row.pi)] == row.q.min() for row in subset))
            for r in BUCKETS if (subset := [row for row in states if len(row.remaining) == r])]
        for row in historical[split]:
            row["published_is_minimal"] = int(row["published_is_minimal"])
    summary = dict(dataset_manifest_sha256=sha(DATASET), buckets=table, deployment_aware=details,
                   historical=historical, historical_union_sha256=metadata["union_sha256"])
    freeze(DATASET.parent / "dataset_report.json", summary)
    csv_table(DATASET.parent / "quota_achievement.csv", table)
    heading = ["# Dataset report", "",
               "The unit is one unique branching-state group. Candidate counts report all legal moves in accepted groups. "
               "Censored or incomplete vectors appear in the raw records and do not contribute to targets.", "",
               "| Split | r | Accepted | Target | Candidates | Censored | Parents |",
               "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    heading.extend("| {split} | {remaining} | {accepted} | {target} | {candidate_rows} | {censored} | {unique_parents} |".format(**row)
                   for row in table)
    heading.extend(["", "Historical stands use archived evolving-incumbent vectors. "
                    "Their size and parent composition differ from the new corpus. The machine-readable summary records "
                    "the differences, captured incumbent changes, and estimates of parent concentration.", ""])
    (DATASET.parent / "DATASET_REPORT.md").write_text("\n".join(heading), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    summarize()
