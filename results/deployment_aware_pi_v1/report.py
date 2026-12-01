"""Build the V1 report from the completed data, solver, and robustness evidence."""

from collections import Counter, defaultdict
import csv
from html import escape
import io
import math
from pathlib import Path
import statistics

from analysis import paired, verify_test_gate
from audit import OUT, freeze, read, require, sha
from collection import AUDIT, QUOTAS, ROSTERS
from dataset_summary import summarize
from evaluate import ARMS, COHORTS, PROTOCOL, TEST_GATE, THRESHOLDS
from train import DATASET, METHODS, SEEDS
from robustness import REPEAT_SUMMARIES
from timing_review import CORRECTIONS, EVIDENCE, primary_location, primary_rows


def write_csv(path, rows):
    if not rows:
        return
    stream = io.StringIO(newline="")
    columns = list(dict.fromkeys(key for row in rows for key in row))
    writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(stream.getvalue(), encoding="utf-8", newline="")


def table(headers, records):
    return ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |",
            *("| " + " | ".join(map(str, line)) + " |" for line in records), ""]


def plot(path, curves, title, y_label):
    colors = ["#222222", "#295c9b", "#b45120", "#147949", "#83388c"]
    values = [number for series in curves.values() for number in series]
    lo, hi = min(values), max(values)
    padding = max((hi - lo) * .08, .005 * max(hi, 1.))
    lo, hi = lo - padding, hi + padding
    x = lambda t: 92 + t * 67
    y = lambda v: 348 - 275 * (v - lo) / (hi - lo)
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="810" height="450" viewBox="0 0 810 450">',
             '<rect width="100%" height="100%" fill="white"/>',
             '<g font-family="Arial" font-size="13" fill="#222">',
             f'<text x="92" y="35" font-size="20">{escape(title)}</text>',
             f'<text x="15" y="212" transform="rotate(-90 15 212)">{escape(y_label)}</text>',
             '<text x="333" y="413">Routing threshold</text>']
    for i in range(6):
        value = lo + (hi - lo) * i / 5
        parts.append(f'<path d="M92,{y(value):.1f} H628" stroke="#dedede"/>')
        parts.append(f'<text x="85" y="{y(value) + 4:.1f}" text-anchor="end">{value:.4g}</text>')
    for t in range(9):
        parts.append(f'<text x="{x(t)}" y="371" text-anchor="middle">{t}</text>')
    for index, (arm, series) in enumerate(curves.items()):
        color = colors[index % len(colors)]
        points = " ".join(f"{x(t):.1f},{y(value):.1f}" for t, value in enumerate(series))
        parts.append(f'<polyline points="{points}" stroke="{color}" fill="none" stroke-width="2"/>')
        for t, value in enumerate(series):
            parts.append(f'<circle cx="{x(t)}" cy="{y(value):.1f}" r="3" fill="{color}"/>')
        parts.append(f'<text x="675" y="{94 + 27 * index}" fill="{color}">{escape(arm)}</text>')
    parts.append("</g></svg>")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(parts), encoding="utf-8")


def raw_arms(cohort, originals):
    result = []
    for original in originals:
        location = primary_location(cohort, original["instance_id"])
        prep = read(location / "preprocess.json")
        snapshot = prep["snapshot"]
        if snapshot is None or snapshot["status"] != "ROUTE_ELIGIBLE":
            continue
        for arm in ARMS:
            measured = read(location / f"{arm}.json")
            native, diagnostic = measured["native"], measured["diagnostics"]
            proof = native["status"] == "PROVEN"
            actual = diagnostic["wall_seconds"]
            row = dict(original=original["instance_id"], sha256=original["canonical_sha256"],
                       family=original["family"], size=original["n_jobs"], arm=arm,
                       baseline_route=snapshot["baseline_route"], routing_gap=snapshot["gap"],
                       certified_gap=snapshot["UB"] - snapshot["LB"], initial_UB=snapshot["UB"],
                       initial_LB=snapshot["LB"], status=native["status"], proven=proof,
                       actual_seconds=actual, charged_seconds=actual if proof else max(actual, measured["cap"]))
            for field in ("UB", "nodes", "bound_evaluations", "mst_evaluations", "memo_hits",
                          "feature_seconds", "inference_seconds", "model_load_setup_seconds",
                          "branching_decisions", "scored_decisions"):
                row[field] = native.get(field)
            row["nodes_are_censored"] = not proof
            for band in native.get("inference_bands", []):
                key = band["remaining"]
                for field in ("scored_decisions", "feature_seconds", "inference_seconds"):
                    row[f"r{key}_{field}"] = band[field]
            result.append(row)
    return result


def subtotals(rows, basis):
    summaries = []
    groups = defaultdict(list)
    for row in rows:
        groups[row["family"], row["size"], row["config"], row["threshold"]].append(row)
    for (family, size, model, threshold), subset in groups.items():
        references = [basis[row["sha256"]] for row in subset]
        charged = sum(row["charged_seconds"] for row in subset)
        baseline = sum(row["charged_seconds"] for row in references)
        summaries.append(dict(family=family, size=size, config=model, threshold=threshold,
                              originals=len(subset), charged_seconds=charged,
                              baseline_charged_seconds=baseline, reduction_pct=100 * (1 - charged / baseline),
                              verified_proofs=sum(row["proven"] for row in subset),
                              reference_proofs=sum(row["proven"] for row in references),
                              timeouts=sum(row["status"] == "TIME_LIMIT" for row in subset)))
    return summaries


def difficulty_tables(rows, basis):
    records = []
    bands = defaultdict(list)
    for row in rows:
        reference = basis[row["sha256"]]
        if reference["status"] == "PREPROCESS_PROVEN":
            difficulty = "preprocessing_proof"
        elif not reference["proven"]:
            difficulty = "reference_unproved"
        elif reference["final_seconds"] < .1:
            difficulty = "under_0.1s"
        elif reference["final_seconds"] < 1.:
            difficulty = "0.1_to_1s"
        else:
            difficulty = "at_least_1s"
        bands[difficulty].append(row)
    for band, states in sorted(bands.items()):
        for model in ARMS[:-1]:
            for threshold in THRESHOLDS:
                subset = [row for row in states if row["config"] == model and row["threshold"] == threshold]
                totals = [basis[row["sha256"]] for row in subset]
                baseline = sum(row["charged_seconds"] for row in totals)
                trial = sum(row["charged_seconds"] for row in subset)
                records.append(dict(difficulty=band, config=model, threshold=threshold, originals=len(subset),
                                    reduction_pct=100. * (1. - trial / baseline), charged_seconds=trial,
                                    reference_charged_seconds=baseline, proofs=sum(row["proven"] for row in subset),
                                    reference_proofs=sum(row["proven"] for row in totals)))
    return records


def postprocess_comparisons(rows, tolerance):
    index = {(row["original"], row["arm"]): row for row in rows}
    subset = sorted({row["original"] for row in rows})
    pairs = []
    for name in subset:
        comparisons = [("C0", model) for model in ARMS[1:]] + [("C1", "C3"), ("C2", "C4"), ("C3", "C4")]
        for reference, model in comparisons:
            ref = index[name, reference]
            observed = index[name, model]
            both = ref["proven"] and observed["proven"]
            speedup = ref["actual_seconds"] / observed["actual_seconds"] if both else None
            base_nodes, new_nodes = ref["nodes"], observed["nodes"]
            node_reduction = 100. * (1. - new_nodes / base_nodes) if both and base_nodes else None
            margin = max(tolerance["absolute_seconds"], tolerance["relative"] * min(
                ref["actual_seconds"], observed["actual_seconds"]))
            change = ref["actual_seconds"] - observed["actual_seconds"]
            outcome = ("win" if change > margin else "loss" if change < -margin else "tie") if both else None
            pairs.append(dict(original=name, family=observed["family"], size=observed["size"],
                              reference=reference, arm=model,
                              route=observed["baseline_route"], routing_gap=observed["routing_gap"],
                              certified_gap=observed["certified_gap"], baseline_proven=ref["proven"],
                              proposed_proven=observed["proven"], joint_proof=both,
                              exclusive_gain=observed["proven"] and not ref["proven"],
                              exclusive_loss=ref["proven"] and not observed["proven"],
                              baseline_nodes=base_nodes, proposed_nodes=new_nodes,
                              runtime_speedup=speedup, node_reduction_pct=node_reduction, material=outcome,
                              baseline_charged_seconds=ref["charged_seconds"],
                              proposed_charged_seconds=observed["charged_seconds"]))
    return pairs


def postprocess_summary(pairs):
    groups = defaultdict(list)
    for row in pairs:
        for dimension in ("all", "family", "size", "route", "routing_gap", "certified_gap"):
            groups[row["reference"], row["arm"], dimension,
                   "all" if dimension == "all" else row[dimension]].append(row)
    results = []
    for (baseline, arm, dimension, value), rows in groups.items():
        ratios = [row["runtime_speedup"] for row in rows if row["joint_proof"]]
        joint_nodes = [row for row in rows
                       if row["joint_proof"] and row["baseline_nodes"] is not None
                       and row["proposed_nodes"] is not None]
        reference_nodes = sum(row["baseline_nodes"] for row in joint_nodes)
        proposed_nodes = sum(row["proposed_nodes"] for row in joint_nodes)
        materials = Counter(row["material"] for row in rows)
        results.append(dict(reference=baseline, arm=arm, stratum=dimension, stratum_value=value,
                            originals=len(rows), reference_proofs=sum(row["baseline_proven"] for row in rows),
                            proofs=sum(row["proposed_proven"] for row in rows),
                            exclusive_gains=sum(row["exclusive_gain"] for row in rows),
                            exclusive_losses=sum(row["exclusive_loss"] for row in rows),
                            charged_seconds=sum(row["proposed_charged_seconds"] for row in rows),
                            reference_charged_seconds=sum(row["baseline_charged_seconds"] for row in rows),
                            joint_proofs=len(ratios),
                            geometric_speedup=math.exp(statistics.fmean(map(math.log, ratios))) if ratios else None,
                            median_speedup=statistics.median(ratios) if ratios else None,
                            joint_reference_nodes=reference_nodes, joint_proposed_nodes=proposed_nodes,
                            joint_node_reduction_pct=100. * (1. - proposed_nodes / reference_nodes)
                                if reference_nodes else None,
                            material_wins=materials["win"], material_ties=materials["tie"],
                            material_losses=materials["loss"]))
    return results


def repeated_measurements(cohort, primary_rows, contract):
    plan = OUT / "evaluation" / cohort / "repeats" / "plan.json"
    folder = REPEAT_SUMMARIES / cohort
    completed = read(folder / "complete.json")
    require(set(completed) == set(read(plan)["flags"]), "Repeat roster differs")
    primary = {(row["original"], row["config"], row["threshold"]): row for row in primary_rows}
    summaries = []
    for original, digest in completed.items():
        path = folder / original / "median.json"
        require(sha(path) == digest, f"Repeat summary changed for {original}")
        for row in read(path):
            first = primary[original, row["config"], row["threshold"]]
            require(row["runs"] == contract["total_runs"] and 0 <= row["proof_runs"] <= row["runs"],
                    f"Repeat count or proof accounting differs for {original}")
            summaries.append(dict(original=original, primary_charged_seconds=first["charged_seconds"],
                                  primary_proven=first["proven"],
                                  variable_proof=0 < row["proof_runs"] < row["runs"], **row))
    return len(completed), summaries


def timing_sensitivity(cohort, old, corrected, selected):
    def total(rows):
        result = {}
        for row in rows:
            key = row["config"], row["threshold"]
            perf = result.setdefault(key, Counter())
            perf["charged_seconds"] += row["charged_seconds"]
            perf["proofs"] += row["proven"]
        return result

    before, after = total(old), total(corrected)
    require(before.keys() == after.keys(), "Timing correction changed the routing sweep")
    return [dict(cohort=cohort, config=arm, threshold=threshold,
                 validation_selected=threshold == selected[arm],
                 original_charged_seconds=first["charged_seconds"],
                 corrected_charged_seconds=after[arm, threshold]["charged_seconds"],
                 original_proofs=first["proofs"], corrected_proofs=after[arm, threshold]["proofs"],
                 original_reduction_vs_C0_4_pct=100*(1-first["charged_seconds"]/before["C0", 4]["charged_seconds"]),
                 corrected_reduction_vs_C0_4_pct=100*(1-after[arm, threshold]["charged_seconds"]/
                                                    after["C0", 4]["charged_seconds"]))
            for (arm, threshold), first in before.items()]


def repeat_adjusted_rows(primary, repeats):
    index = {(row["original"], row["config"], row["threshold"]): row for row in repeats}
    adjusted = []
    for row in primary:
        measurement = index.get((row["original"], row["config"], row["threshold"]))
        if measurement is None:
            adjusted.append(row)
            continue
        # Primary proof and status are retained. Repeat proof variation is
        # represented explicitly in the median table, independent of runtime.
        adjusted.append(dict(row, charged_seconds=measurement["charged_median"],
                             wall_seconds=measurement["wall_median"]))
    return adjusted


def policy_case_rows(reference, proposed, diagnostics, tolerance):
    baseline_rows = {row["sha256"]: row for row in reference}
    nodes = {(row["original"], row["arm"]): row["nodes"] for row in diagnostics}
    for row in proposed:
        baseline = baseline_rows[row["sha256"]]
        previous = baseline["charged_seconds"]
        observed = row["charged_seconds"]
        margin = max(tolerance["absolute_seconds"], tolerance["relative"] * min(previous, observed))
        if row["proven"] and baseline["proven"]:
            difference = previous - observed
            outcome = "win" if difference > margin else "loss" if difference < -margin else "tie"
        elif row["proven"]:
            outcome = "proof_gain"
        elif baseline["proven"]:
            outcome = "proof_loss"
        else:
            outcome = "both_unproved"
        yield dict(original=row["original"], family=row["family"], size=row["size"],
                   reference=f"{baseline['config']}@{baseline['threshold']}",
                   proposed=f"{row['config']}@{row['threshold']}", reference_status=baseline["status"],
                   proposed_status=row["status"], reference_route=baseline["arm"], proposed_route=row["arm"],
                   reference_nodes=nodes.get((row["original"], baseline["arm"])),
                   proposed_nodes=nodes.get((row["original"], row["arm"])), outcome=outcome,
                   reference_charged_seconds=previous, proposed_charged_seconds=observed,
                   proposed_to_reference_ratio=observed / previous)


def branching_regressions(diagnostics, contract):
    by_arm = defaultdict(list)
    reference = {}
    for row in diagnostics:
        if row["arm"] == "C0":
            reference[row["original"]] = row
        elif row["arm"] != "PE":
            by_arm[row["arm"]].append(row)
    results = []
    for arm, rows in by_arm.items():
        major = []
        proof_losses = 0
        node_ratios = []
        for row in rows:
            baseline = reference[row["original"]]
            charge, base = row["charged_seconds"], baseline["charged_seconds"]
            if charge - base >= contract["regression_seconds"] and charge >= contract["regression_ratio"] * base:
                major.append(row["original"])
            if baseline["proven"] and not row["proven"]:
                proof_losses += 1
            if baseline["proven"] and row["proven"] and baseline["nodes"] and row["nodes"] is not None:
                node_ratios.append(row["nodes"] / baseline["nodes"])
        results.append(dict(arm=arm, routable_originals=len(rows), major_regressions=len(major),
                            originals_with_major_regression=major, proof_losses=proof_losses,
                            jointly_proved_node_pairs=len(node_ratios),
                            largest_joint_node_ratio=max(node_ratios, default=None)))
    return results


def decomposition(groups, diagnostics, choice, arm):
    baseline = {row["original"]: row for row in groups["C0", 4]}
    fixed = {row["original"]: row for row in groups[arm, 4]}
    selected = {row["original"]: row for row in groups[arm, choice]}
    indexed = {(row["original"], row["arm"]): row for row in diagnostics}
    totals = Counter()
    for name, first in baseline.items():
        fixed_row = fixed[name]
        final = selected[name]
        totals["baseline_charged_seconds"] += first["charged_seconds"]
        totals["final_charged_seconds"] += final["charged_seconds"]
        totals["replacement_at_four"] += first["charged_seconds"] - fixed_row["charged_seconds"]
        totals["adjusted_routing"] += fixed_row["charged_seconds"] - final["charged_seconds"]
        totals["preprocess_measured"] += final["preprocess_seconds"]
        arm_name = final["arm"]
        if arm_name is None:
            totals["preprocess_charge"] += final["charged_seconds"]
            continue
        totals["preprocess_charge"] += final["preprocess_seconds"]
        totals["routing_overhead"] += final["routing_seconds"]
        native = indexed[name, arm_name]
        if arm_name == "PE":
            totals["pe_charge"] += native["charged_seconds"]
        else:
            totals["pi_charge_inclusive"] += native["charged_seconds"]
            model_overhead = sum(native[key] or 0. for key in (
                "feature_seconds", "inference_seconds", "model_load_setup_seconds"))
            totals["observed_model_overhead"] += model_overhead
            totals["removable_pi_upper_bound_seconds"] += max(0., native["charged_seconds"] - model_overhead)
        if fixed_row["arm"] != arm_name:
            totals["route_change_savings"] += fixed_row["charged_seconds"] - final["charged_seconds"]
        elif fixed_row["arm"] not in (None, "PE"):
            totals["fixed_pi_route_replacement_savings"] += first["charged_seconds"] - fixed_row["charged_seconds"]
    totals["pi_only_upper_bound_pct"] = 100. * totals["removable_pi_upper_bound_seconds"] / totals["final_charged_seconds"]
    return dict(totals)


def main():
    gate, protocol = read(TEST_GATE), read(PROTOCOL)
    verify_test_gate(gate, sha(PROTOCOL))
    roster = read(ROSTERS)["cohorts"]
    tolerance = gate["material_tolerance"]
    parity = read(OUT / "evaluation/native_parity/complete.json")
    corrections = read(CORRECTIONS / "complete.json")
    require(all(sha(CORRECTIONS / cohort / "reconstructed.json") == corrections["rows_sha256"][cohort]
                for cohort in COHORTS), "Corrected primary reconstruction changed")
    lines = ["# Deployment-aware PI V1", "",
             "The end-to-end comparisons keep the canonical exact PE branch and preprocessing fixed. "
             "The historical comparisons describe practical performance across training recipes and dataset composition.", "",
             "C0 is the repository's independent C-B&B implementation. It follows the published short PE, short PI-H, "
             "and enriched HGS stage order, proof rules and gap-4 routing. The implementation evaluates an input-order "
             "first PE candidate, specifies HGS conventions that the paper leaves open, and uses positional PI-H DFS "
             "after the preferred child. The canonical runner records that parity with the authors' implementation is "
             "unverified.", "",
             "The approved Updated specification uses the archived standalone MLP and XGBoost artifacts. "
             "The user intentionally excluded matched standalone data generation and retraining. Comparisons across "
             "training recipes therefore cannot isolate the effect of deployment-aware training. "
             "For the new data, the user authorized a switch to the existing optimized teacher after reference-vector parity. "
             "The migration kept the frozen rosters and deadlines and replayed all selected labels uniformly. "
             "The original collection records and superseded pilot remain available for audit.", "",
             "[Decisions and deviations](DECISIONS.md) · [Readiness](PRE_EXPERIMENT_READINESS.md) · "
             "[Efficiency measurements](verification/COLLECTION_EFFICIENCY.md)", ""]
    lines += table(("Configuration", "PI branch"),
                   [("C0", "Canonical PI"), ("C1", "Historical standalone-trained MLP"),
                    ("C2", "Historical standalone-trained XGBoost"), ("C3", "Deployment-aware MLP"),
                    ("C4", "Deployment-aware XGBoost")])
    dataset = read(DATASET)
    dataset_evidence_path = DATASET.parent / "dataset_report.json"
    if not dataset_evidence_path.is_file():
        summarize()
    dataset_evidence = read(dataset_evidence_path)
    require(dataset_evidence["dataset_manifest_sha256"] == sha(DATASET), "Dataset report input changed")
    from generalization import main as evaluate_generalization
    generalization_path = OUT / "tables/generalization.json"
    if not generalization_path.is_file():
        evaluate_generalization()
    generalization = read(generalization_path)
    audit = read(AUDIT)
    historic = audit["historical_models"]["pi_depth1_students_expanded_v1"]["data"]
    lines += ["## Dataset and training", ""]
    lines += table(("Dataset", "Train groups", "Validation groups"),
                   [("Historical expanded", historic["train"]["states"], historic["validation"]["states"]),
                    ("Deployment-aware", sum(dataset["counts"]["train"].values()),
                     sum(dataset["counts"]["validation"].values()))])
    lines += table(("Remaining", "Train actual", "Train target", "Validation actual", "Validation target"),
                   [(r, dataset["counts"]["train"][str(r)], q,
                     dataset["counts"]["validation"][str(r)], QUOTAS["validation"][r])
                    for r, q in QUOTAS["train"].items()])
    training = []
    for method in METHODS:
        for seed in SEEDS:
            location = OUT / f"models/deployment_aware/{method}/seed_{seed}"
            fit = read(location / read(location / "complete.json")["attempt"] / f"training_{method}.json")
            training.append((method, seed, f"{fit['training_wall_seconds']:.2f}",
                             f"{fit['validation']['exact_minimum_hit_rate']:.4f}"))
    lines += table(("Model", "Seed", "Training seconds", "Validation minimum hit rate"), training)
    lines += ["## Validation composition and generalization", ""]
    lines += table(("Split", "Roster originals", "Routable originals by route at 4"),
                   [(split, entry["originals"], ", ".join(f"{arm} {count}" for arm, count in
                        entry["routable_originals_by_baseline_route"].items()))
                    for split, entry in dataset_evidence["deployment_aware"].items()])
    lines += table(("Split", "Accepted groups", "Parent originals", "Groups by family", "Groups by parent route at 4"),
                   [(split, row["groups"], row["originals"],
                     ", ".join(f"{k} {v}" for k,v in row["families"].items()),
                     ", ".join(f"{k} {v}" for k,v in row["baseline_routes"].items()))
                    for split, row in generalization["composition"].items()])
    validation_buckets = {row["remaining"]: row for row in dataset_evidence["buckets"]
                          if row["split"] == "validation"}
    lines += table(("Model", "r", "Validation groups", "Originals represented", "Canonical PI hit rate",
                    "Model hit rate", "Mean absolute regret"),
                   [(row["model"], row["value"], row["groups"],
                     generalization["composition"]["validation"]["by_r"][str(row["value"])]["parents"],
                     f"{100*validation_buckets[row['value']]['published_is_minimal']/row['groups']:.2f}%",
                     f"{100*row['hit_rate']:.2f}%", f"{row['mean_absolute_regret']:.3f}")
                    for row in generalization["validation_metrics"]
                    if row["seed"] == 42 and row["dimension"] == "remaining" and row["value"] >= 11])
    lines += table(("Model", "Jointly proved originals", "Hit rate vs log speedup", "Regret vs log speedup"),
                   [(r["model"], r["joint_proofs"], r["hit_vs_log_runtime_speedup"], r["regret_vs_log_runtime_speedup"])
                    for r in generalization["original_level_correlations"]])
    lines += ["Validation fell short by 565 groups. The largest gaps occurred at r=6 and r=7. "
              "There were no censored validation label attempts. The frozen validation roster supplied too few "
              "eligible captured states in the shortfall buckets. "
              "The top four originals supplied 1,482 groups, about 41% of the validation set. "
              "Each r=11–13 bucket represents four originals, limiting generalization from the observed teacher agreement. "
              "The validation correlations use one mean per jointly proved original and describe associations. "
              + generalization["limitation"], "",
              "[Composition, original-level teacher results, and correlations](tables/generalization.json)", ""]
    selected = {arm: record["chosen"] for arm, record in protocol["selections"].items()}
    lines += ["## Validation-selected thresholds", ""]
    lines += ["The frozen selection rule maximized verified proofs on 102 validation originals, then minimized "
              "total charged runtime, with the predetermined policy order as the final tie breaker. "
              "Test sweeps are descriptive evidence about routing sensitivity.", ""]
    validation_table = []
    for arm, threshold in selected.items():
        totals = protocol["selections"][arm]["totals"]
        at_four = totals["4"]
        chosen = totals[str(threshold)]
        validation_table.append((arm, threshold, at_four["proofs"], chosen["proofs"],
                                 f"{at_four['charged_seconds']:.3f}", f"{chosen['charged_seconds']:.3f}"))
    lines += table(("Configuration", "Selected threshold", "Proofs at 4", "Selected proofs",
                    "Charged seconds at 4", "Selected charged seconds"), validation_table)
    all_results = []
    decompositions = {}
    repeat_evidence = []
    repeat_adjusted = []
    repeat_policy_results = []
    all_primary = []
    all_original = []
    all_diagnostics = []
    sensitivity = []
    classifications = [
        ("Replacement at 4", "C0", 4, arm, 4) for arm in ("C3", "C4")
    ] + [
        ("Optimized versus original", "C0", 4, arm, selected[arm]) for arm in ("C3", "C4")
    ] + [
        ("Independently optimized", "C0", selected["C0"], arm, selected[arm]) for arm in ("C3", "C4")
    ] + [
        ("Historical at 4", legacy, 4, proposal, 4) for legacy, proposal in (("C1", "C3"), ("C2", "C4"))
    ] + [
        ("Historical optimized", legacy, selected[legacy], proposal, selected[proposal])
        for legacy, proposal in (("C1", "C3"), ("C2", "C4"))
    ] + [("Architecture at 4", "C3", 4, "C4", 4),
         ("Architecture optimized", "C3", selected["C3"], "C4", selected["C4"])] + [
        ("Validation routing", arm, 4, arm, selected[arm]) for arm in ARMS[:-1]
    ]
    for cohort in COHORTS:
        rows_path = OUT / "evaluation" / cohort / "reconstructed.json"
        rows = primary_rows(cohort)
        original_rows = read(rows_path)
        all_primary.extend(rows)
        all_original.extend(original_rows)
        grouped = defaultdict(list)
        for row in rows:
            grouped[row["config"], row["threshold"]].append(row)
        diagnostics = raw_arms(cohort, roster[cohort])
        all_diagnostics.extend(dict(cohort=cohort, **row) for row in diagnostics)
        write_csv(OUT / "tables" / cohort / "matched_pi_pe.csv", diagnostics)
        pi_comparisons = postprocess_comparisons(diagnostics, tolerance)
        write_csv(OUT / "tables" / cohort / "paired_pi_diagnostics.csv", pi_comparisons)
        write_csv(OUT / "tables" / cohort / "paired_pi_summary.csv", postprocess_summary(pi_comparisons))
        basis = {row["sha256"]: row for row in grouped["C0", 4]}
        write_csv(OUT / "tables" / cohort / "by_family_and_size.csv", subtotals(rows, basis))
        write_csv(OUT / "tables" / cohort / "by_difficulty.csv", difficulty_tables(rows, basis))
        flagged_count, repeat_rows = repeated_measurements(cohort, rows, gate["repeat"])
        median_rows = repeat_adjusted_rows(rows, repeat_rows)
        repeat_adjusted.extend(median_rows)
        median_groups = defaultdict(list)
        for row in median_rows:
            median_groups[row["config"], row["threshold"]].append(row)
        write_csv(OUT / "tables" / cohort / "timing_repeats.csv", repeat_rows)
        repeat_evidence.append((cohort, flagged_count,
                                len({row["original"] for row in repeat_rows if row["variable_proof"]})))
        pairs = []
        case_comparisons = []
        lines += [f"## {cohort.replace('_', ' ').title()}", ""]
        for label, ref, ref_threshold, run, run_threshold in classifications:
            result = paired(grouped[ref, ref_threshold], grouped[run, run_threshold],
                            tolerance["absolute_seconds"], tolerance["relative"])
            values = result["estimates"]
            pairs.append((label, f"{ref}@{ref_threshold}", f"{run}@{run_threshold}",
                          f"{values['reduction_pct']:.2f}%", values["proofs"],
                          values["exclusive_gains"], values["exclusive_losses"]))
            all_results.append(dict(cohort=cohort, comparison=label, baseline=[ref, ref_threshold],
                                    proposed=[run, run_threshold], **result))
            case_comparisons.extend(dict(comparison=label, **row) for row in policy_case_rows(
                grouped[ref, ref_threshold], grouped[run, run_threshold], diagnostics, tolerance))
            repeat_policy_results.append(dict(cohort=cohort, comparison=label, baseline=[ref, ref_threshold],
                proposed=[run, run_threshold], **paired(median_groups[ref, ref_threshold],
                    median_groups[run, run_threshold], tolerance["absolute_seconds"], tolerance["relative"])))
        historical_sensitivity = []
        for ref, run in (("C1", "C3"), ("C2", "C4")):
            for threshold in THRESHOLDS:
                comparison = paired(grouped[ref, threshold], grouped[run, threshold],
                                    tolerance["absolute_seconds"], tolerance["relative"])
                historical_sensitivity.append(dict(reference=ref, proposed=run, threshold=threshold, **comparison))
        freeze(OUT / "tables" / cohort / "historical_threshold_comparisons.json", historical_sensitivity)
        write_csv(OUT / "tables" / cohort / "paired_policy_cases.csv", case_comparisons)
        lines += table(("Comparison", "Reference", "Proposed", "Charged reduction", "Proofs", "Gains", "Losses"), pairs)
        independent = []
        for arm in ARMS:
            subset = [row for row in diagnostics if row["arm"] == arm]
            jointly = [row for row in subset if row["proven"]]
            independent.append((arm, len(subset), len(jointly), f"{sum(r['charged_seconds'] for r in subset):.3f}",
                                sum(r["status"] == "TIME_LIMIT" for r in subset),
                                sum(row["nodes"] for row in jointly if row["nodes"] is not None)))
        lines += table(("Final arm", "Routable originals", "Proofs", "Charged seconds", "Timeouts",
                        "Nodes in proved runs"), independent)
        stages = {arm: decomposition(grouped, diagnostics, selected[arm], arm) for arm in ("C3", "C4")}
        decompositions[cohort] = stages
        lines += table(("Model", "PI replacement saving s", "Routing adjustment saving s",
                        "Preprocessing charge s", "PE charge s", "Inclusive PI charge s", "Model cost s",
                        "PI-only upper bound"),
                       [(arm, f"{stats.get('replacement_at_four', 0):.3f}",
                         f"{stats.get('adjusted_routing', 0):.3f}", f"{stats.get('preprocess_charge', 0):.3f}",
                         f"{stats.get('pe_charge', 0):.3f}", f"{stats.get('pi_charge_inclusive', 0):.3f}",
                         f"{stats.get('observed_model_overhead', 0):.3f}",
                         f"{stats['pi_only_upper_bound_pct']:.2f}%") for arm, stats in stages.items()])
        case = [item for item in diagnostics if item["original"] == "Yanasse__Tabela4__L12-5"]
        if case:
            lines += ["### L12-5 diagnostic", ""]
            lines += table(("Arm", "Status", "Initial UB", "Initial LB", "Final UB",
                            "Nodes visited", "Charged seconds"),
                           [(row["arm"], row["status"], row["initial_UB"], row["initial_LB"],
                             row["UB"], row["nodes"], f"{row['charged_seconds']:.3f}") for row in case])
            arms = {row["arm"]: row for row in case}
            if all(arms[key]["proven"] and arms[key]["nodes"] for key in ARMS[:-1]):
                lines += [f"All PI arms proved from the same certified input. The historical MLP and XGBoost "
                          f"visited {arms['C1']['nodes']/arms['C0']['nodes']:.2f}× and "
                          f"{arms['C2']['nodes']/arms['C0']['nodes']:.2f}× the canonical PI node count. "
                          f"The corresponding deployment-aware ratios were "
                          f"{arms['C3']['nodes']/arms['C0']['nodes']:.2f}× and "
                          f"{arms['C4']['nodes']/arms['C0']['nodes']:.2f}×. The common starting witness and bounds "
                          "place the difference within final search. This case shows mitigation of the historical "
                          "branching regression. The paired case tables show whether that mitigation extends to "
                          "other originals.", ""]
        cols = OUT / "figures" / cohort
        plot(cols / "charged_seconds.svg",
             {arm: [sum(row["charged_seconds"] for row in grouped[arm, t]) for t in range(9)]
              for arm in ARMS[:-1]}, f"{cohort.replace('_', ' ')} charged end-to-end runtime", "Charged seconds")
        plot(cols / "proofs.svg", {arm: [sum(row["proven"] for row in grouped[arm, t]) for t in range(9)]
                                  for arm in ARMS[:-1]}, f"{cohort.replace('_', ' ')} proofs", "Verified proofs")
        plot(cols / "standalone_and_deployment_aware.svg",
             {arm: [sum(row["charged_seconds"] for row in grouped[arm, t]) for t in range(9)]
              for arm in ARMS[1:-1]}, f"{cohort.replace('_', ' ')} historical and deployment-aware PI", "Charged seconds")
        write_csv(OUT / "tables" / cohort / "paired_policy_rows.csv", rows)
        sensitivity.extend(timing_sensitivity(cohort, original_rows, rows, selected))
    sensitivity.extend(timing_sensitivity("all_170", all_original, all_primary, selected))
    write_csv(OUT / "tables" / "timing_anomaly_sensitivity.csv", sensitivity)
    all_groups = defaultdict(list)
    for row in all_primary:
        all_groups[row["config"], row["threshold"]].append(row)
    decompositions["all_170"] = {arm: decomposition(all_groups, all_diagnostics, selected[arm], arm)
                                 for arm in ("C3", "C4")}
    aggregate = []
    pooled_medians = defaultdict(list)
    for row in repeat_adjusted:
        pooled_medians[row["config"], row["threshold"]].append(row)
    lines += ["## All 170 originals", "",
              "The pooled comparison sums each original's charged runtime. The paired bootstrap samples "
              "originals uniformly, and long originals contribute more to the summed time.", ""]
    for label, ref, ref_threshold, run, run_threshold in classifications:
        result = paired(all_groups[ref, ref_threshold], all_groups[run, run_threshold],
                        tolerance["absolute_seconds"], tolerance["relative"])
        values = result["estimates"]
        aggregate.append((label, f"{ref}@{ref_threshold}", f"{run}@{run_threshold}",
                          f"{values['reduction_pct']:.2f}%", values["proofs"],
                          values["exclusive_gains"], values["exclusive_losses"]))
        all_results.append(dict(cohort="all_170", comparison=label, baseline=[ref, ref_threshold],
                                proposed=[run, run_threshold], **result))
        repeat_policy_results.append(dict(cohort="all_170", comparison=label, baseline=[ref, ref_threshold],
            proposed=[run, run_threshold], **paired(pooled_medians[ref, ref_threshold],
                pooled_medians[run, run_threshold], tolerance["absolute_seconds"], tolerance["relative"])))
    lines += table(("Comparison", "Reference", "Proposed", "Charged reduction", "Proofs", "Gains", "Losses"), aggregate)
    sweep = [dict(config=arm, threshold=t, **paired(all_groups["C0", 4], all_groups[arm, t],
                 tolerance["absolute_seconds"], tolerance["relative"]))
             for arm, t in all_groups]
    freeze(OUT / "tables" / "aggregate_threshold_sweep.json", sweep)
    write_csv(OUT / "tables" / "aggregate_threshold_sweep.csv",
              [dict(config=row["config"], threshold=row["threshold"], **row["estimates"]) for row in sweep])
    lines += table(("Configuration", "Threshold", "Charged seconds", "Proofs", "Timeouts",
                    "Jointly proved", "Geometric speedup", "Median speedup"),
                   [(row["config"], row["threshold"], f"{v['charged_seconds']:.3f}", v["proofs"], v["timeouts"],
                     v["jointly_proven"], f"{v['jointly_proven_geometric_speedup']:.3f}×",
                     f"{v['jointly_proven_median_speedup']:.3f}×")
                    for row in sweep if row["threshold"] in (4, selected[row["config"]])
                    for v in (row["estimates"],)])
    write_csv(OUT / "tables" / "all_170_pi_pe.csv", all_diagnostics)
    regressions = branching_regressions(all_diagnostics, gate["repeat"])
    freeze(OUT / "tables" / "branching_regressions.json", regressions)
    lines += ["## Branching regressions after preprocessing", "",
              "The comparison uses the same frozen absolute and relative major-regression margins as the repeat flag. "
              "It compares each learned PI arm with canonical PI on the identical snapshot, independently of routing.",
              ""]
    lines += table(("Arm", "Matched originals", "Major charged-time regressions", "Lost proofs",
                    "Joint node pairs", "Largest jointly proved node ratio"),
                   [(row["arm"], row["routable_originals"], row["major_regressions"], row["proof_losses"],
                     row["jointly_proved_node_pairs"], row["largest_joint_node_ratio"]) for row in regressions])
    by_arm = {row["arm"]: row for row in regressions}
    for historical, current, model in (("C1", "C3", "MLP"), ("C2", "C4", "XGBoost")):
        prior, revised = by_arm[historical], by_arm[current]
        lines += [f"For {model}, the number of major PI-arm regressions against canonical PI changed from "
                  f"{prior['major_regressions']} to {revised['major_regressions']}, and lost proofs changed from "
                  f"{prior['proof_losses']} to {revised['proof_losses']}. These counts are conditional on the "
                  "routable originals and the matched final-arm budgets.", ""]
    lines += ["## Model overhead above 13 remaining jobs", ""]
    lines += table(("Cohort", "Model", "Routable originals", "Originals with scored decisions above 13",
                    "Scored decisions above 13", "Feature seconds", "Inference seconds"),
                   [(cohort, arm, len(samples), sum(r.get("r>13_scored_decisions", 0) > 0 for r in samples),
                     sum(r.get("r>13_scored_decisions", 0) for r in samples),
                     f"{sum(r.get('r>13_feature_seconds', 0) for r in samples):.3f}",
                     f"{sum(r.get('r>13_inference_seconds', 0) for r in samples):.3f}")
                    for cohort in COHORTS for arm in ("C3", "C4")
                    for samples in ([row for row in all_diagnostics
                                     if row["cohort"] == cohort and row["arm"] == arm],)])
    lines += ["Censored runs can lack emitted inference counters. The observed comparisons measure end-to-end "
              "effects and do not identify which individual extrapolated decisions helped or hurt.", ""]
    evidence = []
    seed_comparisons = []
    seed_arm_details = []
    for seed in (42, *gate["robustness"]["seeds"]):
        for cohort in gate["robustness"]["cohorts"]:
            names = set(gate["robustness"]["cohorts"][cohort])
            rows = (primary_rows(cohort) if seed == 42 else
                    read(OUT / f"evaluation/seed_robustness/seed_{seed}/{cohort}/reconstructed.json"))
            for arm in ("C3", "C4"):
                sample = [row for row in rows if row["original"] in names
                          and row["config"] == arm and row["threshold"] == selected[arm]]
                require(len(sample) == len(names), "Seed comparison roster differs")
                arm_records = []
                for name in sorted(names):
                    folder = (primary_location(cohort, name) if seed == 42 else
                              OUT / f"evaluation/seed_robustness/seed_{seed}/{cohort}/{name}")
                    if (path := folder / f"{arm}.json").is_file():
                        trial = read(path)
                        baseline = read(folder / "C0.json")
                        native = trial["native"]
                        arm_records.append(native)
                        seed_arm_details.append(dict(seed=seed, cohort=cohort, original=name, arm=arm,
                            canonical_status=baseline["native"]["status"], status=native["status"],
                            canonical_nodes=baseline["native"].get("nodes"), nodes=native.get("nodes"),
                            canonical_wall_seconds=baseline["diagnostics"]["wall_seconds"],
                            wall_seconds=trial["diagnostics"]["wall_seconds"], final_cap=trial["cap"]))
                evidence.append((seed, cohort, arm, len(sample), len(arm_records), sum(r["proven"] for r in sample),
                                 f"{sum(r['charged_seconds'] for r in sample):.3f}",
                                 sum(r.get("nodes") or 0 for r in arm_records if r["status"] == "PROVEN")))
                for threshold in dict.fromkeys((4, selected[arm])):
                    trial = [row for row in rows if row["original"] in names
                             and row["config"] == arm and row["threshold"] == threshold]
                    reference = [row for row in rows if row["original"] in names
                                 and row["config"] == "C0" and row["threshold"] == threshold]
                    seed_comparisons.append(dict(seed=seed, cohort=cohort, arm=arm, threshold=threshold,
                        **paired(reference, trial, tolerance["absolute_seconds"], tolerance["relative"])))
    lines += ["## Timing repeats", "",
              "Primary performance uses one qualified measurement per arm. The repeat sensitivity substitutes "
              "the median charges for the frozen flagged originals, keeps single measurements for other originals, "
              "and uses the corrected primary proof status. Per-original repeat tables give the proof count over "
              "all three executions.", ""]
    lines += table(("Cohort", "Flagged originals", "Originals with proof variability"), repeat_evidence)
    lines += table(("Comparison", "Reference", "Proposed", "Median sensitivity reduction", "Paired 95% interval"),
                   [(row["comparison"], "@".join(map(str, row["baseline"])), "@".join(map(str, row["proposed"])),
                     f"{row['estimates']['reduction_pct']:.2f}%",
                     " to ".join(f"{x:.2f}%" for x in row["ci95"]["reduction_pct"]))
                    for row in repeat_policy_results if row["cohort"] == "all_170"])
    lines += ["## Robustness seeds", ""]
    lines += table(("Seed", "Cohort", "Model", "Originals", "Routable with PI arm", "Proofs",
                    "Charged seconds", "PI nodes in proved arms"), evidence)
    lines += ["The 12 preselected largest fresh originals contribute their shared preprocessing outcome. "
              "A cohort with no routable PI arm cannot measure variation across training seeds.", ""]
    by_seed_policy = defaultdict(list)
    for row in seed_comparisons:
        if row["threshold"] == selected[row["arm"]]:
            by_seed_policy[row["cohort"], row["arm"]].append(row["estimates"])
    seed_ranges = []
    for (cohort, arm), estimates in by_seed_policy.items():
        reductions = [row["reduction_pct"] for row in estimates]
        gains = [row["exclusive_gains"] for row in estimates]
        losses = [row["exclusive_losses"] for row in estimates]
        seed_ranges.append((cohort, arm, selected[arm], f"{min(reductions):.2f}% to {max(reductions):.2f}%",
                            f"{min(gains)} to {max(gains)}", f"{min(losses)} to {max(losses)}"))
    lines += table(("Cohort", "Model", "Threshold", "Charged reduction range", "Proof gains range",
                    "Proof losses range"), seed_ranges)
    write_csv(OUT / "tables" / "seed_matched_pi_arms.csv", seed_arm_details)
    lines += ["[Paired seed comparisons and worst regressions](tables/seed_comparisons.json) · "
              "[Matched PI nodes and runtimes by seed and original](tables/seed_matched_pi_arms.csv)", ""]
    lines += ["## Timing audit", "",
              "The historical watchdog saw some elapsed times far outside the approved caps. "
              "Those attempts remain archived. The corrected comparison uses targeted replacement measurements. "
              "The pilot found material differences under concurrency, so all official continuation timings stayed isolated.",
              "", "[Original versus corrected sensitivity](tables/timing_anomaly_sensitivity.csv) · "
              "[Timing investigation](verification/continuation-timing/INVESTIGATION.md) · "
              "[Timing qualification](verification/continuation-timing/qualification.json) · "
              "[Anomaly inventory](verification/continuation-timing/anomalies.json) · "
              "[Continuation regression tests](verification/continuation-timing/continuation-tests.log)", ""]
    lines += table(("Configuration", "Threshold", "Original seconds", "Corrected seconds",
                    "Original proofs", "Corrected proofs"),
                   [(row["config"], row["threshold"], f"{row['original_charged_seconds']:.3f}",
                     f"{row['corrected_charged_seconds']:.3f}", row["original_proofs"], row["corrected_proofs"])
                    for row in sensitivity if row["cohort"] == "all_170" and
                    (row["threshold"] == 4 or row["validation_selected"])])
    lines += ["## Native parity and uncertainty", "",
              f"Independent native execution used {len(parity['tests'])} representative cases and "
              f"{parity['direct_comparisons']} reproduced the same preprocessing witness and bounds. "
              "The parity report records timing and snapshot differences.", "",
              "Paired 95% intervals resample the canonical original within a cohort with 10,000 replicates. "
              "Timeout charges and proof changes are reported alongside ratios. "
              "The fresh cohort was selected from metadata and is reported separately.", "",
              "See [all paired comparisons](tables/comparisons.json), [execution evidence](evaluation/), "
              "[model artifacts](models/), and [figures](figures/).", "",
              "[Reproducibility commands and budgets](EXPERIMENT_PROTOCOL.md) · [Run ledger](run_ledger.json) · "
              "[Frozen original rosters](manifests/rosters-v1.json) · "
              "[Dataset quotas and parent-level coverage](dataset/deployment_aware_optimized/DATASET_REPORT.md)", ""]
    pooled = {(entry["comparison"], entry["proposed"][0]): entry
              for entry in all_results if entry["cohort"] == "all_170"}
    headline = ["## Main findings", ""]
    headline += table(("Pooled comparison", "Reference", "Proposed", "Charged reduction", "Paired 95% interval",
                       "Proof gains", "Proof losses"),
                      [(entry["comparison"], "@".join(map(str, entry["baseline"])),
                        "@".join(map(str, entry["proposed"])), f"{entry['estimates']['reduction_pct']:.2f}%",
                        " to ".join(f"{x:.2f}%" for x in entry["ci95"]["reduction_pct"]),
                        entry["estimates"]["exclusive_gains"], entry["estimates"]["exclusive_losses"])
                       for entry in pooled.values()])
    for cohort in ("frozen_e11", "fresh_holdout"):
        for trial in ("C3", "C4"):
            name = "deployment-aware MLP" if trial == "C3" else "deployment-aware XGBoost"
            choices = [entry for entry in all_results
                       if entry["cohort"] == cohort and entry["comparison"] in (
                           "Replacement at 4", "Independently optimized") and entry["proposed"][0] == trial]
            for entry in choices:
                estimate = entry["estimates"]
                low, high = entry["ci95"]["reduction_pct"]
                definition = "at threshold 4" if entry["comparison"] == "Replacement at 4" else "at independently selected thresholds"
                direction = "fell" if estimate["reduction_pct"] >= 0 else "rose"
                headline.append(f"- On {cohort.replace('_', ' ')}, charged runtime for {name} {definition} "
                                f"{direction} {abs(estimate['reduction_pct']):.2f}% relative to canonical C-B&B. "
                                f"The paired 95% reduction interval was {low:.2f}% to {high:.2f}%, with "
                                f"{estimate['exclusive_gains']} exclusive proof gains and "
                                f"{estimate['exclusive_losses']} exclusive proof losses.")
    headline.append("")
    lines += ["## Deployment implications", ""]
    for arm in ("C3", "C4"):
        fixed = sum(row["charged_seconds"] for row in all_groups[arm, 4])
        chosen = sum(row["charged_seconds"] for row in all_groups[arm, selected[arm]])
        comparison = pooled["Independently optimized", arm]
        values = comparison["estimates"]
        low, high = comparison["ci95"]["reduction_pct"]
        support = ("The interval supports a reduction in charged runtime." if low > 0 else
                   "The interval supports an increase in charged runtime." if high < 0 else
                   "The interval includes zero, so the sign of the runtime effect remains uncertain.")
        lines += [f"For {arm}, validation-based routing changed pooled charged runtime by "
                  f"{100*(chosen/fixed-1):+.2f}% relative to its threshold-4 version. Compared with "
                  f"C0 at its validation-selected threshold, {arm} had {values['exclusive_gains']} "
                  f"exclusive proof gains and {values['exclusive_losses']} exclusive proof losses. "
                  f"{support} The largest observed charged-time regressions appear in the paired tables.", ""]
    supported = [arm for arm in ("C3", "C4")
                 if pooled["Independently optimized", arm]["ci95"]["reduction_pct"][0] > 0
                 and pooled["Independently optimized", arm]["estimates"]["exclusive_losses"] == 0]
    if supported:
        lines += [f"{', '.join(supported)} warrant prospective deployment evaluation at the frozen thresholds. "
                  "The cohort breakdown and proof stability should guide whether to deploy on new populations.", ""]
    else:
        lines += ["Retain canonical C0 as the deployment default. The paired evidence does not establish a "
                  "reliable runtime gain with no observed proof losses for either deployment-aware policy "
                  "against validation-optimized C0.", ""]
    worst = [item for arm in ("C3", "C4") for item in pooled["Independently optimized", arm]["regressions"]]
    lines += ["The most consequential follow-up is to diagnose the cases with lost proofs or large search-tree "
              "growth using the matched snapshots and node records, and to obtain broader original-level "
              "coverage at r=11 and above in a separate prospective experiment. The decomposition shows how much "
              "of the charged runtime the PI branch could affect while keeping preprocessing and PE fixed.", ""]
    if worst:
        lines += table(("Original", "Model", "Charged ratio", "Baseline status", "Proposed status"),
                       [(item["original"], arm, f"{item['charged_ratio']:.3f}×", item["baseline_status"],
                         item["proposed_status"]) for arm in ("C3", "C4")
                        for item in pooled["Independently optimized", arm]["regressions"]])
    lines[lines.index("## Dataset and training"):lines.index("## Dataset and training")] = headline
    freeze(OUT / "tables/comparisons.json", all_results)
    freeze(OUT / "tables/repeat_policy_comparisons.json", repeat_policy_results)
    freeze(OUT / "tables/seed_comparisons.json", seed_comparisons)
    freeze(OUT / "tables/decomposition.json", decompositions)
    (OUT / "REPORT.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
