"""Render the Router E11 summary and its optional local figures."""

from pathlib import Path

import router_e11_metrics as stats

PLOTS = ("cap_regret_hist", "regret_by_gap", "proof_counts_by_n", "baseline_vs_oracle_charged",
         "route_eligibility_by_n", "censoring_by_n")


def make_plots(directory, protocols, summaries):
    try:
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_agg import FigureCanvasAgg
    except ImportError:
        return []
    if not protocols:
        return []
    for name in PLOTS:
        figure = Figure(figsize=(7.2, 3.4 * len(protocols)), layout="constrained")
        FigureCanvasAgg(figure)
        for index, (protocol, rows) in enumerate(sorted(protocols.items()), 1):
            ax = figure.add_subplot(len(protocols), 1, index)
            sizes = sorted((s for s in summaries if s["protocol"] == protocol and s["stratum"] == "n_jobs"),
                           key=lambda s: int(s["value"]))
            ax.set_title(f"{name.replace('_', ' ').capitalize()} | {protocol[:8]} | {len(rows)} paired originals")
            if name == "cap_regret_hist":
                ax.hist([r["cap_regret"] for r in rows], bins="auto")
                ax.set(xlabel="Cap regret (s)", ylabel="Originals")
            elif name == "regret_by_gap":
                ax.scatter([r["gap"] for r in rows], [r["cap_regret"] for r in rows])
                ax.axvline(4, linestyle="--", color="gray", label="Published threshold")
                ax.set(xlabel="Published gap", ylabel="Cap regret (s)")
                ax.legend()
            elif name == "baseline_vs_oracle_charged":
                aggregate = stats.aggregate(rows)
                ax.bar(["Published baseline", "Fixed-cap oracle"],
                       [aggregate["end_to_end_baseline_seconds"], aggregate["end_to_end_oracle_seconds"]])
                ax.set_ylabel("End-to-end charged seconds")
            else:
                series = {
                    "proof_counts_by_n": ("baseline_proofs", "extra_proofs"),
                    "route_eligibility_by_n": ("preprocess_proven", "route_eligible", "preprocess_timeout", "preprocess_error"),
                    "censoring_by_n": ("both_proven", "PI_only", "PE_only", "neither_proven"),
                }[name]
                labels = [s["value"] for s in sizes]
                bottoms = [0] * len(labels)
                for field in series:
                    values = [s[field] for s in sizes]
                    ax.bar(labels, values, bottom=bottoms, label=field.replace("_", " "))
                    bottoms = [a+b for a, b in zip(bottoms, values)]
                ax.set(xlabel="Jobs", ylabel="Originals")
                ax.legend()
        figure.savefig(directory / f"{name}.png", dpi=135)
    return list(PLOTS)


def table(fields, rows):
    def display(item):
        if item is None:
            return "—"
        return f"{item:.6g}" if isinstance(item, float) else str(item).replace("|", "\\|")
    rendered = ["| " + " | ".join(map(display, row)) + " |" for row in rows]
    if not rendered:
        return "None observed."
    return "\n".join(["| " + " | ".join(fields) + " |", "| " + " | ".join("---" for _ in fields) + " |", *rendered])


def protocol_report(protocol, rows, summaries, thresholds, intervals):
    summary = stats.aggregate(rows)
    n = len(rows)
    counts = ("both_proven", "PI_only", "PE_only", "neither_proven", "baseline_PE", "baseline_PI",
              "baseline_proofs", "oracle_proofs", "extra_proofs")
    cap = f" · {rows[0]['solver_cap_seconds']:g} s per arm" if rows else ""
    lines = [f"### Protocol {protocol[:12]}{cap}", "",
             f"**{n} independent paired originals**. The baseline agrees on "
             f"**{summary['baseline_agrees']}/{summary['informative']}** identifiable decisions"
             + (". " if summary["informative"] else " (undefined). ")
             + f"Charged-cost ties are {summary['cap_ties']}/{n}, including "
             f"{summary['unknown_proof_winner']}/{n} with unknown proof winner.", "",
             table(("Both proved", "PI only", "PE only", "Neither proved", "Baseline PE", "Baseline PI",
                    "Baseline proofs", "Oracle proofs", "Extra proofs"), [[summary[k] for k in counts]]), "",
             table(("Scope", "Baseline seconds", "Oracle seconds", "Reduction", "Originals"),
                   [(label, summary[f"{k}_baseline_seconds"], summary[f"{k}_oracle_seconds"],
                     None if summary[f"{k}_gain"] is None else f"{100*summary[f'{k}_gain']:.3f}%", n)
                    for label, k in (("End to end", "end_to_end"), ("Final stage only", "final"))]), "",
             table(("Mean regret s", "Median / p50", "p90", "p95", "Max", ">0 s", ">1 s", ">10 s", ">60 s"),
                   [[*(summary[f"regret_{k}"] for k in ("mean", "p50", "p90", "p95", "max")),
                     *(f"{summary[f'regret_gt_{cut}s']}/{n}" for cut in stats.REGRET_CUTS)]]), ""]
    sweep = [row for row in thresholds if row["protocol"] == protocol]
    if sweep and sweep[0]["n"]:
        baseline = next(row for row in sweep if row["delta"] == 4)
        best = min(row["end_to_end_seconds"] for row in sweep)
        ties = [row["delta"] for row in sweep if row["end_to_end_seconds"] == best]
        savings = baseline["end_to_end_seconds"] - best
        share = stats.ratio(savings, summary["regret_seconds"])
        lines.append(f"Best TRAIN threshold(s) in 0–12: {', '.join(map(str, ties))}. "
                     f"Retrospective savings against Δ=4 are {savings:.6g} s, "
                     + (f"{share:.1%} of the oracle gap. " if share is not None else "with zero oracle gap on this sample. ")
                     + "This threshold sweep is tuned on TRAIN.")
    elif rows:
        lines.append("This timing protocol has no internal training rows for a threshold sweep.")
    if n and 2 * summary["neither_proven"] >= n:
        lines.append("Heavy censoring applies to this protocol. At least half the pairs timed out on both arms.")
    if intervals:
        lines.extend(["", "The 95% percentile intervals resample by original. Scale extra-proof fraction bounds "
                      "by the sample size for extra-proof counts.", "",
                      table(("Metric", "Lower", "Upper", "Draws"),
                            [(k, b["low"], b["high"], b["draws"]) for k, b in intervals.items()])])
    if n < stats.BOOTSTRAP_MIN:
        lines.append(f"Uncertainty is descriptive with {n} originals. Bootstrap intervals require "
                     f"{stats.BOOTSTRAP_MIN} independent originals per protocol.")
    lines.extend(["", table(("Stratum", "Value", "Preprocessed", "Prep proofs", "Route eligible", "Pairs",
                             "Informative", "Both timed out", "Regret s"),
                            [(s["stratum"], s["value"], s["attempted_originals"], s["preprocess_proven"],
                              s["route_eligible"], s["n"], s["informative"], s["neither_proven"], s["regret_seconds"])
                             for s in summaries if s["protocol"] == protocol and
                             s["stratum"] in ("family_n", "n_jobs", "gap", "gap_bucket")]), "",
                  table(("Measurement", "n", "Mean", "p50", "p90", "p95", "Max"),
                        [(label, *stats.distribution(values).values()) for label, values in [
                            ("Preprocessing wall s on valid pairs", [r["t_pre"] for r in rows]),
                            ("PI final charge s", [r["charge_PI"] for r in rows]),
                            ("PE final charge s", [r["charge_PE"] for r in rows]),
                            ("End-to-end regret fraction", [r["cap_oracle_gain"] for r in rows]),
                            ("Final-stage regret fraction", [r["final_gain"] for r in rows]),
                            ("PI nodes on joint proofs", [r["nodes_PI"] for r in rows if r["proofs"] == 2]),
                            ("PE nodes on joint proofs", [r["nodes_PE"] for r in rows if r["proofs"] == 2]),
                            ("Pair collection service wall s", [r["collection_seconds"] for r in rows]),
                            ("Pair service minus preprocessing s",
                             [r["collection_seconds"]-r["t_pre"] for r in rows if r["collection_seconds"] is not None]),
                        ]]), ""])
    positive = sorted((r for r in rows if r["cap_regret"] > 0), key=lambda r: (-r["cap_regret"], r["instance_id"]))[:10]
    negative = sorted((r for r in rows if r["opposite_effect_seconds"] < 0),
                      key=lambda r: (r["opposite_effect_seconds"], r["instance_id"]))[:10]
    extra = [r for r in rows if r["extra_proof"]]
    for title, sample, score in (("Positive regret", positive, "cap_regret"),
                                 ("Higher cost from switching to the opposite arm", negative, "opposite_effect_seconds"),
                                 ("Extra oracle proofs", extra, "cap_regret")):
        lines.extend([f"**{title}**", "",
                      table(("Original", "Family", "PI", "PE", "Baseline", "Cap s", "Effect s"),
                            [(r["instance_id"], r["family"], r["status_PI"], r["status_PE"], r["baseline"],
                              r["solver_cap_seconds"], r[score]) for r in sample]), ""])
    if positive:
        lines.extend([f"Top 10 regret cases account for "
                      f"{100*sum(r['cap_regret'] for r in positive)/summary['regret_seconds']:.1f}% of summed regret.", ""])
    return lines


def build_report(census, exclusions, summaries, protocols, thresholds, intervals, figures, ready):
    diagnostic = any(source.get("pipeline_variant") == "CBB_without_HGS" for source in census)
    lines = ["# Router E11 oracle audit", "",
             "**PENDING REPRESENTATIVE DATA — INSUFFICIENT REAL DATA**" if not ready else
             "**Descriptive TRAIN audit. Held-out evaluation is pending.**", "",
             ("**Diagnostic variant CBB_without_HGS.** Both arms start after PE-short and PI-H-short. "
              "HGS was disabled. The threshold is the published Δ=4 rule applied to this diagnostic state. "
              if diagnostic else "One sample is one original SSP instance after shared published-specification "
              "C-B&B preprocessing. ") +
             "Author-executable parity is unverified. The audit read committed offsets, reapplied frozen eligibility, "
             "checked snapshot and witness consistency, and recomputed pre-route features and exact-result charges. "
             "Independent process context follows the saved Task 2 protocol. External watchdog cuts can preserve "
             "only the verified starting incumbent and bound when the worker emitted no final search telemetry.", "",
             "## Source census", "",
             table(("Archive", "Catalog", "Selectable", "Preprocess attempts", "Preprocess proofs", "Route eligible",
                    "Exact attempts", "Committed pairs", "Valid rows", "Spent s"),
                   [(Path(s["source"]).name, s.get("candidate_catalog"), s.get("SELECTABLE"), s["attempted_preprocessing"],
                     s.get("PREPROCESS_PROVEN", 0), s.get("route_eligible", 0), s["committed_attempts"],
                     s["complete_pair_rows"], s.get("valid_pair_rows", 0), s.get("spent_wall_seconds")) for s in census]), "",
             f"Logged exclusions or retries: **{len(exclusions)}**. Hard integrity findings: "
             f"**{sum('HARD_ERROR' in e['reason'] or 'OPTIMUM_DISAGREEMENT' in e['reason'] for e in exclusions)}**.",
             f"Catalog rows excluded by split, explicit reservation or alias across source plans: "
             f"**{sum(s.get('EVALUATION_OR_ALIAS_EXCLUDED', 0) for s in census)}**.",
             f"Route-eligible originals without a committed terminal pair: **{sum(s.get('without_full_pair', 0) for s in census)}**. "
             f"Provisional complete-cap observations: **{sum(s.get('budget_limited_observation_rows', 0) for s in census)}**. "
             f"Unusable pair rows: **{sum(s.get('unusable_pair_rows', 0) for s in census)}**. "
             f"Interrupted phases: **{sum(s.get('interrupted_phases', 0) for s in census)}**.",
             "The frozen E11 original roster is 472 TRAIN, 102 VALIDATION and 100 TEST. Cross-size and reserved "
             "identities and aliases are excluded. Sampling priorities are stratified by family and size.", "",
             "The PI E11 and PE E11 reports informed the treatment of provenance, deduplication and denominators. "
             "The standalone PI E11 instructions file was unavailable in the inspected checkout and GitHub main. "
             "[PI E11 report](../../../../PI-B%26B/results/pi_depth1_dataset_v1/e11_audit/REPORT.md) · "
             "[PE E11 report](https://github.com/ali21slim/tool_switching/blob/2d3e65edbf9f3c3a0e5bb171c023d4235b1df74d/results/pe_depth1_dataset_v1/e11_audit/REPORT.md)", "",
             "## Fixed-cap oracle and threshold", "",
             "A valid proof is charged its observed final-stage wall time including worker launch and transport. "
             "A timeout is charged the common cap "
             "and its proof time stays undefined. The threshold chooses PE at gap ≤ 4 and PI at gap > 4. "
             "The oracle retrospectively chooses the cheaper charge. It supplies a lower bound for fixed-cap "
             "charged decisions. Preprocessing is included once per hypothetical route. Per-instance percentages "
             "divide by baseline cost with a 10⁻¹²-second numerical floor. A double timeout has an unknown "
             "proof winner even though the charges tie. These comparisons provide no estimate of uncapped speedup.", ""]
    if diagnostic:
        lines.extend(["The cap cohorts are conditional on escalation. A later-tier observation replaces the "
                      "earlier pair in the original-level audit. Earlier attempts remain in the archived history.", ""])
    for protocol, sample in sorted(protocols.items()):
        lines.extend(protocol_report(protocol, sample, summaries, thresholds, intervals[protocol]))
    spent = sum(s.get("spent_wall_seconds", 0) for s in census)
    completed = sum(s.get("valid_pair_rows", 0) for s in census)
    attempted = sum(s["attempted_preprocessing"] for s in census)
    two_timeout_wall = sum(s.get("double_timeout_exact_wall_seconds", 0) for s in census)
    informative = sum(row["identifiable"] for sample in protocols.values() for row in sample)
    lines.extend(["## Coverage and learning readiness", "",
                  f"Valid archive pair rows per preprocessing attempt: **{completed}/{attempted}**. "
                  f"Recorded campaign wall: **{spent:.3f} s**. "
                  + (f"Throughput: **{3600*completed/spent:.1f} valid pair rows/hour**. " if spent else "")
                  + f"Exact-arm wall in double-timeout pairs: **{two_timeout_wall:.3f} s**"
                  + (f" ({two_timeout_wall/spent:.1%} of recorded campaign wall)." if spent else "."),
                  "", f"Identifiable charged preferences across the reported protocols: **{informative}**. "
                  "Jointly proved times, comparable preferences, and charged regret have distinct denominators in "
                  "the association CSV. It uses Pearson correlations for numeric and indicator-coded features. "
                  "Small samples, missing measurements and constant columns leave correlations undefined.", "",
                  "The group table and CSV give observed yield by size, family, gap and structural attributes. "
                  "Tool-sharing strata start at quartiles of the compatible job-pair fraction. Originals came from "
                  "frozen training eligibility, so the observed yield applies to this selection.", ""])
    if not ready:
        lines.extend(["The available observations cannot establish whether Δ=4 is good, whether alternatives "
                      "reduce material end-to-end regret on large instances, or whether mistakes cluster near gap 4 "
                      "or within the same gap. The observed threshold sweep cannot establish the value of retuning. "
                      "Representative TRAIN observations with measurable proof preferences across sizes, gap buckets, "
                      "families and both sides of the threshold are needed before choosing a production allocation.", ""])
    lines.extend(["If informative coverage grows, compare binary XGBoost on identifiable preferences with "
                  "cost-sensitive decisions weighted by avoidable seconds. Capped-cost regression predicts charges "
                  "under a fixed protocol. Survival objectives can use event indicators and censoring when enough "
                  "proofs exist. Uncapped proof times remain unobserved at timeouts.", "",
                  "For a first learning experiment, fit on frozen TRAIN, select hyperparameters and a scalar Δ on "
                  "held-out validation, and retain test and cross-size cohorts for final evaluation. Compare published "
                  "Δ=4, validation-tuned Δ and the retrospective cap oracle on end-to-end costs and proof counts. "
                  "Adding ML-PI and ML-PE requires matched counterfactual measurements after those solvers are frozen.", "",
                  "Plots: " + (", ".join(f"[{name}]({name}.png)" for name in figures) if figures else
                              "unavailable for this invocation. Plot-ready data are in the CSVs."), "",
                  "[Source census](source_census.csv) · [Exclusions](invalid_or_excluded.csv) · "
                  "[Paired observations](paired_instance_metrics.csv) · [Strata](group_summary.csv) · "
                  "[Threshold sweep](threshold_sweep_train.csv) · [Associations](feature_associations.csv) · "
                  "[Frozen coverage](split_coverage.csv) · [Audit provenance](audit_manifest.json)", ""])
    return "\n".join(lines)
