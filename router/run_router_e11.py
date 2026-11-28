"""Build a read-only Router E11 audit from saved C-B&B campaign directories."""

import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path

import router_e11_inputs as inputs
import router_e11_metrics as stats
from router_e11_report import PLOTS, build_report, make_plots
from router_readiness_data import export_schema, label_row
from router_policy_comparison import compare

ROOT = Path(__file__).resolve().parent
DATASET = ROOT / "results/cbb_router_dataset_v1"
ARCHIVE = DATASET / "online/pilot_v1"
OUTPUT = DATASET / "e11_audit"


def write_csv(path, rows, empty_fields):
    fields = list(dict.fromkeys(key for row in rows for key in row)) or empty_fields
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def candidates_for_analysis(candidates, events, exclusions):
    """Retain distinct snapshots and use one timing observation per original and protocol."""
    rows, selected, features, seen = [], {}, {}, {}
    for row, pair, arms, spec in sorted(candidates, key=lambda item: (
            item[0]["protocol"], item[0]["fingerprint"], item[0]["source"], item[1]["snapshot_sha256"])):
        record = stats.metrics(row, pair, arms, spec)
        key = row["protocol"], row["fingerprint"]
        observation = key + (record["snapshot_sha256"], record["replicate_id"])
        comparable = {k: v for k, v in pair.items() if k not in ("key", "specification_sha256", "arms")}
        if observation in seen:
            first, previous = seen[observation]
            same = previous == comparable and all(
                first[f"{k}_{a}"] == record[f"{k}_{a}"] for k in ("status", "UB", "LB", "objective")
                for a in inputs.ALGORITHMS)
            reason = "DUPLICATE_SNAPSHOT" if same else "HARD_ERROR_CONFLICTING_SNAPSHOT_OBSERVATION"
            exclusions.append(dict(source=row["source"], instance_id=row["instance_id"], stream=inputs.PAIRS,
                                   key=pair["key"], reason=reason))
            if not same:
                first["conflicting_observation"] = True
            continue
        seen[observation] = record, comparable
        record.update(analysis_included=False, conflicting_observation=False)
        rows.append(record)
    for record in rows:
        key = record["protocol"], record["fingerprint"]
        if not record["conflicting_observation"] and record["timing_eligible"] and key not in selected:
            selected[key] = record
            record["analysis_included"] = True
    by_origin = {}
    for event in sorted(events, key=lambda row: (row["protocol"], row["fingerprint"], row["source"])):
        key = event["protocol"], event["fingerprint"]
        snapshot = event["snapshot"]
        picked = selected.get(key)
        if key not in by_origin or (snapshot and picked and picked["source"] == event["source"] and
                                    picked["snapshot_sha256"] == snapshot["sha256"]):
            by_origin[key] = dict(event, analysis_key=key)
    for key in selected:
        features[key] = by_origin[key]["features"]
    return [row for row in rows if not row["conflicting_observation"]], selected, features, list(by_origin.values())


def split_coverage(source, roster, assignments, events):
    statuses = Counter((row["instance_id"], row["status"]) for row in events)
    attempted = Counter(row["instance_id"] for row in events)
    groups = defaultdict(Counter)
    for row in roster:
        name = row["instance_id"]
        split = row["split"] or assignments.get(name, "unassigned")
        group = groups[split, row["family"], row["n_jobs"]]
        group["catalog_originals"] += 1
        group["selectable"] += row["status"] == "SELECTABLE"
        group["excluded_evaluation_or_alias"] += row["status"] == "EVALUATION_OR_ALIAS_EXCLUDED"
        group["attempted"] += attempted[name]
        group["prep_proved"] += statuses[name, "PREPROCESS_PROVEN"]
    for (split, family, size), counts in sorted(groups.items()):
        yield dict(source=source, frozen_split=split, family=family, n_jobs=size, **counts)


def development_exports(partition, selected, events, census):
    from router_readiness_collection import job_band
    labels = [label_row(row) for row in selected.values()]
    features = {}
    for item in sorted(events, key=lambda item: (item["fingerprint"], not item["paired"])):
        if item["features"] is not None:
            features.setdefault(item["fingerprint"], dict(original_id=item["instance_id"],
                                 fingerprint=item["fingerprint"], model_split=item["model_split"], **item["features"]))
    schema = export_schema()
    label_fields = list(labels[0]) if labels else ["original_id", "fingerprint", "model_split",
                                                 "identifiable_preference", "preferred_solver_under_cap"]
    schema["label_columns"] = label_fields
    tables, sizes = {}, {}
    for split in ("train", "validation"):
        subset = [row for row in labels if row["model_split"] == split]
        tables[f"{split}_labels"] = (subset, label_fields)
        tables[f"{split}_features"] = ([r for r in features.values() if r["model_split"] == split],
                                       ["original_id", "fingerprint", "model_split",
                                        *(field["name"] for field in schema["feature_dictionary"]["features"])])
        counts = Counter(row["preferred_solver_under_cap"] for row in subset)
        sizes[split] = dict(valid_pairs=len(subset), informative=counts["PI"]+counts["PE"],
                           PI=counts["PI"], PE=counts["PE"])
    n = len(labels)
    informative = sum(r["identifiable_preference"] for r in labels)
    families = sorted({r["family"] for r in labels})
    bands = sorted({job_band(r["n_jobs"]) for r in labels})
    sides = Counter(r["published_router_choice"] for r in labels)
    preferred = n >= 100 and informative >= 50 and len(families) >= 3 and len(bands) >= 2 and len(sides) == 2
    fallback = n >= 50 and informative >= 30
    readiness = dict(status="PREFERRED" if preferred else "PROTOTYPE_FALLBACK" if fallback else "BELOW_TARGET",
                     valid_pairs=n, identifiable_preferences=informative, by_development_split=sizes,
                     families=families, job_bands=bands, baseline_sides=dict(sides),
                     terminal_pairs=sum(r["pair_finalized"] for r in labels),
                     provisional_pairs=sum(not r["pair_finalized"] for r in labels),
                     pipeline_variant=census[0].get("pipeline_variant") if census else None,
                     campaign_stops=[s.get("stop_reason") for s in census])
    return tables, dict(training_readiness=readiness, training_schema=schema, development_partition=partition)


def run(args):
    archives = sorted({p.resolve() for p in (args.archive or [ARCHIVE])})
    ledgers = [p.resolve() for p in args.ledger] if args.ledger else []
    if ledgers and len(archives) != 1:
        raise ValueError("--ledger is available for a single archive")
    output = args.output_dir.resolve()
    protected = [ROOT, ROOT.parent, ROOT.parent / ".git", inputs.cbb.PI, ROOT.parent / "PE-B&B"]
    if output in protected or any(p in output.parents for p in protected[2:]) or any(
            output == p or p in output.parents or output in p.parents
            for p in archives + [path.parent for path in ledgers]):
        raise ValueError("Choose a dedicated output directory separate from archives and protected project paths")
    census, exclusions, events, pairs, coverage, provenance = [], [], [], [], [], {}
    for directory in archives:
        source, files, issues, originals, observations, roster, assignments = inputs.read_source(
            directory, ledgers[0] if ledgers else directory / inputs.LEDGER, args)
        census.append(source)
        provenance[str(directory)] = files
        exclusions.extend(issues)
        events.extend(originals)
        pairs.extend(observations)
        coverage.extend(split_coverage(str(directory), roster, assignments, originals))
    rows, selected, features, unique_events = candidates_for_analysis(pairs, events, exclusions)
    partitions = [files["development_partition.json"]["partition"] for files in provenance.values()
                  if "development_partition.json" in files]
    if partitions and (len(partitions) != len(archives) or len({s.get("pipeline_variant") for s in census}) != 1):
        raise ValueError("Audit readiness records separately from earlier pilot protocols")
    if partitions and any(p != partitions[0] for p in partitions):
        raise ValueError("Readiness archives disagree on the frozen development partition")
    if partitions and len({row["fingerprint"] for row in selected.values()}) != len(selected):
        raise ValueError("Select one readiness campaign per original for model export")
    if (output / "REPORT.md").exists() and any(
            s.get("pipeline_variant") == inputs.cbb.DIAGNOSTIC_VARIANT for s in census):
        raise ValueError("Choose a new audit output directory to preserve the existing diagnostic report")
    protocols = {source["protocol"]: [] for source in census if "protocol" in source}
    for pair in selected.values():
        protocols.setdefault(pair["protocol"], []).append(pair)
    summaries = list(stats.groups(unique_events, selected))
    training = {name: [row for row in sample if row["model_split"] == "train"] for name, sample in protocols.items()}
    thresholds = [row for name, sample in sorted(training.items()) for row in stats.sweep(name, sample)]
    associations = [row for name, sample in sorted(training.items())
                    for row in stats.associations(name, sample, features)]
    intervals = {name: stats.bootstrap(sample) for name, sample in sorted(protocols.items())}
    ready = any(row["identifiable"] for row in selected.values()) and any(
        source.get("bounded_pilot_limits") is False for source in census)
    version_files = ("run_router_e11.py", "router_e11_inputs.py", "router_e11_metrics.py", "router_e11_report.py",
                     "run_cbb.py", "run_paired_labels.py", "paired_metrics.py", "router_policy_comparison.py")
    manifest = dict(audit_version=1, archive_inputs=provenance,
                    audit_code={name: inputs.digest((ROOT / name).read_bytes()) for name in version_files},
                    bootstrap_min_originals=stats.BOOTSTRAP_MIN, bootstrap_intervals=intervals,
                    fixed_cap_only=True, independent_originals=len(selected),
                    independent_selection="One accepted sequential observation per original and timing protocol",
                    readiness="DESCRIPTIVE" if ready else "INSUFFICIENT_REAL_DATA")
    artifacts = {
        "source_census": (census, ["source"]),
        "invalid_or_excluded": (exclusions, ["source", "stream", "key", "algorithm", "instance_id", "reason"]),
        "paired_instance_metrics": (rows, ["protocol", "instance_id", "snapshot_sha256", "cap_regret"]),
        "group_summary": (summaries, ["protocol", "stratum", "value", "attempted_originals", "n"]),
        "threshold_sweep_train": (thresholds, ["protocol", "delta", "n"]),
        "feature_associations": (associations, ["protocol", "feature", "target", "n_defined", "pearson"]),
        "split_coverage": (coverage, ["source", "frozen_split", "family", "n_jobs", "catalog_originals"]),
    }
    extras = {}
    comparison = []
    if partitions:
        tables, extras = development_exports(partitions[0], selected, unique_events, census)
        artifacts.update(tables)
        manifest["readiness"] = extras["training_readiness"]["status"]
        ready = manifest["readiness"] != "BELOW_TARGET"
        comparison = [row for name, sample in sorted(protocols.items()) for row in compare(name, sample)]
        artifacts["policy_comparison_validation"] = (comparison, ["protocol", "policy", "validation_originals"])
        artifacts["pair_reconciliation"] = ([
            dict(protocol=name, cap_seconds=sample[0]["solver_cap_seconds"] if sample else None,
                 unique_originals=len(sample), terminal=sum(r["pair_finalized"] for r in sample),
                 provisional=sum(not r["pair_finalized"] for r in sample))
            for name, sample in sorted(protocols.items())
        ], ["protocol", "cap_seconds", "unique_originals", "terminal", "provisional"])
    targets = [output / f"{name}.csv" for name in artifacts]
    targets.extend((output / "audit_manifest.json", output / "REPORT.md"))
    targets.extend(output / f"{name}.json" for name in extras)
    targets.extend(output / f"{name}.png" for name in PLOTS)
    if any(path.is_symlink() or (path.exists() and path.stat().st_nlink > 1) for path in targets):
        raise ValueError("Audit output files must be regular files without shared links")
    output.mkdir(parents=True, exist_ok=True)
    for name, (records, fields) in artifacts.items():
        write_csv(output / f"{name}.csv", records, fields)
    for name, content in extras.items():
        (output / f"{name}.json").write_text(json.dumps(content, sort_keys=True, indent=2, allow_nan=False) + "\n",
                                            encoding="utf-8")
    figures = make_plots(output, protocols, summaries)
    manifest["figures"] = figures
    (output / "audit_manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2, allow_nan=False) + "\n",
                                               encoding="utf-8")
    report = build_report(census, exclusions, summaries, protocols, thresholds, intervals, figures, ready)
    if extras:
        result = extras["training_readiness"]
        prep = Counter((e["family"], e["n_jobs"], e["status"]) for e in unique_events)
        summary_lines = []
        for family, size in sorted({(e["family"], e["n_jobs"]) for e in unique_events}):
            total = sum(n for (f, jobs, _), n in prep.items() if (f, jobs) == (family, size))
            proven = prep[family, size, "PREPROCESS_PROVEN"]
            routed = prep[family, size, "READY"] + prep[family, size, "FILTERED_GAP"]
            summary_lines.append(f"| {family} | {size} | {total} | {proven}/{total} | {routed}/{total} |")
        report += ("\n## Model-development artifacts\n\n"
                   f"Readiness **{result['status']}** with {result['valid_pairs']} valid original pairs and "
                   f"{result['identifiable_preferences']} proof preferences. Internal validation comes exclusively "
                   "from frozen E11 TRAIN. Threshold and feature selection tables use the internal training split. "
                   "Oracle summaries keep common caps separate. Pending escalations keep only the last complete "
                   "common tier and mark it provisional.\n\n"
                   "[Development split](development_partition.json) · [Training schema](training_schema.json) · "
                   "[Readiness counts](training_readiness.json)\n")
        report += ("\n### Preprocessing yield across all recorded caps\n\n"
                   "| Family | Jobs | Attempted | Preprocessing proved | Route eligible |\n"
                   "| --- | ---: | ---: | ---: | ---: |\n" + "\n".join(summary_lines) + "\n")
        from router_e11_report import table
        report += ("\n## Internal-validation comparison\n\n"
                   "Thresholds use internal validation only, within each fixed cap. In-sample selection is descriptive. "
                   "Leave-one-original-out selects on the remaining internal validation originals and evaluates the "
                   "omitted original. The oracle fraction is undefined when baseline and oracle have equal charges.\n\n"
                   + table(("Cap s", "Policy", "Delta", "Originals", "Charged s", "Proofs", "Fraction of oracle gap"),
                           [(r["common_cap_seconds"], r["policy"], r.get("selected_delta"), r["validation_originals"],
                             r.get("end_to_end_seconds"), r.get("proofs"), r.get("oracle_seconds_recovered"))
                            for r in comparison])
                   + "\n\n[Validation policies](policy_comparison_validation.csv) · "
                   "[Terminal and provisional reconciliation](pair_reconciliation.csv)\n")
    (output / "REPORT.md").write_text(report, encoding="utf-8")
    return output


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--archive", type=Path, action="append", help="Task 2 archive directory (repeatable)")
    cli.add_argument("--ledger", type=Path, action="append", help="Alternate committed-offset ledger for one archive")
    cli.add_argument("--output-dir", type=Path, default=OUTPUT)
    cli.add_argument("--split-file", type=Path)
    cli.add_argument("--approved-train-extension", type=Path)
    cli.add_argument("--reserved-manifest", type=Path, action="append")
    args = cli.parse_args()
    if args.ledger and len(args.ledger) != 1:
        cli.error("Provide only one --ledger")
    try:
        print(run(args) / "REPORT.md")
    except (OSError, RuntimeError, ValueError, KeyError, TypeError) as error:
        cli.exit(2, f"{type(error).__name__}: {error}\n")


if __name__ == "__main__":
    main()
