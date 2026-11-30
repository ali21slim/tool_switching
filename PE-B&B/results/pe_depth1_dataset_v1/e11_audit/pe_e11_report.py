"""Generate numeric Markdown and fixed-size PNGs from verified audit summaries."""
from collections import Counter
import math

from pe_e11_inputs import path_id


def number(value):
    if value is None:
        return "UNAVAILABLE"
    if isinstance(value, int):
        return f"{value:,}"
    return f"{value:,.5g}"


def percent(value):
    return f"{value:.1%}" if value is not None else "UNAVAILABLE"


def table(head, rows):
    def line(row):
        return "| " + " | ".join(str(item).replace("|", r"\|").replace("\n", " ") for item in row) + " |"
    return [line(head), line(["---"] * len(head)), *(line(row) for row in rows), ""]


def render(directory, study, states, groups, features, census, coverage, exclusions, issues, training,
           plotted, plot_error, *, balanced=None):
    overall = next(row for row in groups if row["dimension"] == "overall")
    reasons = Counter(row["reason"] for row in exclusions)
    cohort_counts = Counter(row["cohort"] for row in states)
    originals = overall["originals"]
    overlap = overall["overlap_first_matches_min_mean"]
    sections = [
        "# PE E11 Depth-1 dataset audit", "",
        f"**{study}.** The committed PE archives yielded **{len(states):,} unique complete states "
        f"from {originals:,} original instances**. Cohort counts are {dict(sorted(cohort_counts.items()))}. "
        "There are insufficient real PE data for a training-readiness decision. The study needs broader parent, depth and held-out coverage "
        "before drawing conclusions about learnability or starting student training." if study.startswith("PENDING")
        else f"**{study}.** The archives yielded {len(states):,} unique complete states from {originals:,} originals.",
        "",
        "## Target and provenance", "",
        "Q_PE counts visited nodes in a complete parent-subtree continuation, including the captured parent. "
        "Each candidate forces one legal prefix-extension child to go first exactly once. Remaining siblings "
        "and descendants follow the frozen published PE order under the same exact pruning rules. Each replay "
        "starts from the captured feasible incumbent and can improve it as search proceeds. PI E11 optimizes "
        "the choice of the job that defines insertion branches.",
        "",
        "The audit pinned each commit ledger, parsed only newline-terminated committed records, independently "
        "checked KTNS witnesses and pre-child features, and matched labels and snapshots to their collection "
        "and evaluation operations. The published first child is the first legal job in the saved reference "
        "order. The archived native collector calls published PE with the original input order as its initial "
        "incumbent. No verified post-preprocessing C-B&B trajectories are represented by this schema and collector. "
        "A source with unsupported reference initialization is quarantined, and its baseline statistics are unavailable.",
        *(["", "For the balanced union, native source provenance allows a match after LF/CRLF conversion. "
           "Archive hashes and committed offsets use the original bytes. The audit checks the saved "
           "node-count vectors and witnesses without recomputing native continuation counts."] if balanced else []),
        "",
        "Replay IDs cover normalized original content, ordered prefix, full incumbent objective and sequence, "
        "frozen reference order, rule configuration and counting convention. Duplicate semantic payloads collapse "
        "across runs. Costs, schema-paired features, proofs and final incumbent witnesses must agree. Timing "
        "observations remain attached to their runs. Source and cohort groups include each state once per group. "
        "The overall count deduplicates across both. Recovered records with no saved originating command are "
        "labeled unclassified and supply no evidence of production coverage.",
        "",
        "The historical PI E11 report provides the audit "
        "comparison. The standalone E11 instructions and standalone PI audit analysis code were unavailable in "
        "this checkout. This run uses the repository's committed archive and PE validation helpers. "
        "[PI E11 report](../../../../PI-B%26B/results/pi_depth1_dataset_v1/e11_audit/REPORT.md) · "
        "[Native selector](../../../src/pe_bb.cpp) · "
        "[Independent PE validators](../../../scripts/pe_depth1_data.py) · "
        "[Input hashes and offsets](audit_manifest.json)",
        "",
        "## Source census and exclusions", "",
    ]
    sections += table(("Run", "Cohort", "Complete rows", "Censored rows", "Valid unique", "Retained here",
                       "Invalid", "Stop / pool exhausted"),
                     ([c["source"], c["cohort"], c["committed_complete_rows"], c["committed_censored_rows"],
                       c["distinct_valid_states"], c["representatives"], c["invalid_records"],
                       f"{c['stop_reason']} / {c['source_pool_exhausted']}"] for c in census))
    sections += table(("Run", "Family", "Original n", "Remaining r", "Exclusion", "Detail", "Records"),
                      ([*key, count] for key, count in sorted(Counter(
                          (row["source"], str(row["family"] or "unknown"), str(row["n"] or "unknown"),
                           str(row["r"] or "unknown"),
                           row["reason"], row["detail"] if row["reason"] == "censored" else "")
                          for row in exclusions).items())))
    if not exclusions:
        sections += ["No exclusions were observed.", ""]
    sections += [
        f"The ledgers contain {sum(row['committed_complete_rows'] for row in census):,} complete rows and "
        f"{sum(row['committed_censored_rows'] for row in census):,} censored rows. "
        f"Exclusion totals are {dict(sorted(reasons.items()))}. Censored attempts and unfinished candidates "
        "remain in the attempt accounting. "
        + ("The historical fixed-quota archive contributes only states verified under the balanced enrollment "
           "policy. The separate pilot is outside this union. "
           if balanced else "The forced-censor pilot deliberately used a microsecond vector cap. "
           "Its outcomes do not estimate the censor rate of the ordinary pilots. ")
        + "[Source census](source_census.csv) · "
        "[Record-level exclusions](invalid_or_excluded_records.csv)",
        "",
        "## Teacher gain and ambiguity", "",
        "Each unique state has equal weight. Gain is (q_PE − q*) / max(1, q_PE). Agreement includes ties. "
        "Percentile interpolation is linear. Near-best membership and strict gain cutoffs use integer comparisons. "
        "The second order statistic counts exact ties and is undefined for a sole candidate.", "",
    ]
    metrics = [
        ("Exact published PE agreement", "pe_agrees", True),
        ("Baseline strictly suboptimal", "baseline_strictly_suboptimal", True),
        ("All costs equal", "all_equal", True), ("Multiple exact minimizers", "multiple_minimizers", True),
        *((f"Gain > {p}%", f"gain_gt_{p}", True) for p in (0, 5, 10, 25, 50)),
        ("Gain", "gain", True), ("Best/second gap", "second_gap", True),
        ("Baseline cost", "q_pe", False), ("Minimum cost", "q_star", False),
        ("Maximum cost", "q_max", False), ("Cost range", "candidate_range", False),
        ("Candidate count", "candidate_count", False),
    ]
    sections += table(("Metric", "Mean or fraction", "p10", "Median", "p90", "Defined", "Undefined"),
                     ([label, fmt(overall.get(f"{key}_mean")), *(fmt(overall[f"{key}_p{q}"])
                       if f"{key}_p{q}" in overall else "—" for q in (10, 50, 90)),
                       overall[f"{key}_defined"], overall[f"{key}_undefined"]]
                      for label, key, rate in metrics for fmt in (percent if rate else number,)))
    sections += table(("Within", "Mean candidates", "Mean state fraction", "Defined", "Undefined"),
                     ([f"{t}%", number(overall[f"near_{t}_count_mean"]), percent(overall[f"near_{t}_fraction_mean"]),
                       overall[f"near_{t}_count_defined"], overall[f"near_{t}_count_undefined"]]
                      for t in (0, 5, 10, 20)))
    if balanced:
        sections += ["### Teacher signal by collection source", ""]
        sections += table(("Source", "States", "PE exact-minimum agreement", "All costs equal",
                           "Mean gain", "Gain >10%"),
                          ([row["group"], row["states"], percent(row["pe_agrees_mean"]),
                            percent(row["all_equal_mean"]), percent(row["gain_mean"]),
                            percent(row["gain_gt_10_mean"])]
                           for row in groups if row["dimension"] == "source"))
        sections += [
            "The campaigns used different parent rosters, depth ranges and sampling policies. "
            "The source comparison describes the sampled states under each policy.", "",
        ]
    sections += [
        f"The sum of counterfactual parent continuations is {number(overall['q_pe_sum'])} nodes for "
        f"published PE and {number(overall['q_star_sum'])} for the best forced choice. The saved states can "
        "cover overlapping tree work, so these sums cannot estimate end-to-end runtime savings.", "",
        "## Coverage, selection and efficiency", "",
        "Recorded attempts reflect the configured quotas, visited branching states and the evaluation caps. "
        + ("The balanced collector allocates worker time across 10–13 remaining jobs. "
           if balanced else "The pilot collector prioritizes lower remaining-job counts in the pending queue. ")
        + "Missing depths and families "
        "are unobserved. A zero censor count among attempted states cannot "
        "account for earlier states never reached or outside the configured sampling range. Charged run wall "
        "includes overhead and censored work. Group vector times use saved measurements and can overlap across "
        "workers. They cannot substitute for charged run wall.", "",
    ]
    subsections = [
        ("Remaining jobs", {"r", "r_bin", "cohort_r"}),
        ("Family, original size and cohort", {"family", "n", "cohort", "trajectory_source"}),
        ("Incumbent quality and reference order", {"incumbent_ub_minus_m_minus_c", "first_absolute_reference_rank"}),
    ]
    if balanced:
        subsections.insert(1, ("Remaining jobs by source", {"source_r"}))
    for label, dimensions in subsections:
        sections += [f"### {label}", ""]
        sections += table(("Dimension", "Group", "States", "Attempts", "Censored / rate", "PE agreement [n]",
                           "Mean gain", "Gain >10%", "All equal", "Median vector s [n]"),
                         ([row["dimension"], row["group"], row["states"], row["attempted"],
                           f"{row['censored']} / {percent(row['censor_rate'])}",
                           f"{percent(row['pe_agrees_mean'])} [{row['pe_agrees_defined']}]",
                           percent(row["gain_mean"]), percent(row["gain_gt_10_mean"]), percent(row["all_equal_mean"]),
                           f"{number(row['attempt_native_vector_wall_s_p50'])} "
                           f"[{row['attempt_native_vector_wall_s_defined']}]"]
                          for row in groups if row["dimension"] in dimensions))
    sections += ["### Capture and evaluation coverage", "",
                 "Capture slots sum the quotas for legal depths across launched collection operations. Capture "
                 "observations include repeated runs. The final column counts distinct captured keys within each "
                 "run that have no verified evaluation attempt.", ""]
    sections += table(("Remaining r", "Requested capture slots", "Verified captures", "Captured without attempt"),
                      ([row["group"], row.get("requested_capture_slots", 0),
                        row.get("verified_capture_observations", 0), row.get("captured_without_verified_attempt", 0)]
                       for row in groups if row["dimension"] == "r"))
    no_signal_group = overall["attempt_native_search_cpu_s_defined"]
    cpu_zero_group = overall["cpu_zero_recorded"]
    sections += [
        "The incumbent buckets compare a saved feasible objective to static inference-time quantities. "
        "Absolute reference rank is the position of the first remaining job in the original frozen order. "
        "Depth, incumbent quality and reference order covary here, so their marginal summaries cannot establish "
        "whether stronger incumbents or different reference ordering shrink the teacher advantage.", "",
        "### Run accounting", "",
    ]
    sections += table(("Run", "Charged wall s", "Unique/hour", "Attempted probes", "Vector p50/p75/p90/p95 s [n]",
                       "CPU s/probe median [n]", "Median vector/cap", "Parents collected/enrolled", "Pending", "Outcomes"),
                     ([c["source"], number(c["charged_wall_s"]), number(c["unique_per_charged_wall_hour"]),
                       row["attempted_candidates_observed"],
                       " / ".join(number(row[f"attempt_native_vector_wall_s_p{p}"]) for p in (50, 75, 90, 95))
                       + f" [{row['attempt_native_vector_wall_s_defined']}]",
                       f"{number(row['attempt_cpu_per_probe_s_p50'])} [{row['attempt_cpu_per_probe_s_defined']}]",
                       percent(row["attempt_vector_cap_usage_p50"]),
                       f"{c['collected_parents']}/{c['enrolled_parents']}", number(c["pending_snapshots"]),
                       c["collection_outcomes"]] for c in census
                      for row in groups if row["dimension"] == "source" and row["group"] == c["source"]))
    sections += table(("Run", "Setup s", "Queue wait s", "Collection search s", "Serialize s", "Commit s", "Dispatch s"),
                     ([row["source"], *(number(row[key]) for key in ("setup_wall_s", "queue_wait_s",
                        "collection_search_wall_s", "collection_serialize_s", "archive_commit_wall_s",
                        "dispatch_wall_s"))] for row in census))
    sections += [
        f"Across the saved runs, {overall['attempted_candidates_observed']:,} candidate probes were recorded, "
        f"including {overall['unproven_candidates_observed']:,} unfinished probes. The runs charged "
        f"{number(overall['charged_wall_s'])} wall seconds in total, or "
        f"{number(overall['unique_per_charged_wall_hour'])} retained complete states per charged hour.",
        "",
        "Probe counts are the emitted trial counts, including unfinished trials. A missing trial list provides "
        "no count. CPU per probe divides the saved total native CPU time by emitted trials. This can be coarse "
        f"for short probes. Recorded native CPU time was zero in {cpu_zero_group}/{no_signal_group} timed attempts. "
        "Vector/cap uses native whole-vector wall divided by its recorded limit. Use the "
        "per-source/depth rows to compare campaigns with different caps and enrollment policies. "
        "[Full group and timing summaries](group_summary.csv)", "",
        "## Inference-time feature informativeness", "",
        "Only fields in the verified pre-child schema enter the rank analysis. Within each state, Spearman "
        "ranks average exact ties. Eligibility requires three or more candidates with variation in costs and "
        "the feature. Undefined reasons are exclusive in that order. A state-only feature has no within-state "
        "variation and can still explain differences across states. Negative rho means higher feature values "
        "align with lower node costs. Candidate rank increases down the published reference order.", "",
    ]
    sections += table(("Feature", "Category", "Eligible", "<3", "Constant Q", "Constant feature",
                       "Median rho", "Median |rho|", "Negative"),
                     ([row["feature"], row["category"], row["eligible"], row["undefined_fewer_than_three"],
                       row["undefined_constant_cost"], row["undefined_constant_feature"], number(row["median_rho"]),
                       number(row["median_abs_rho"]), percent(row["negative_fraction"])]
                      for row in features if row["cohort"] == "all"))
    sections += [
        f"The descriptive reference-first heuristic hits an exact minimum in {percent(overall['pe_agrees_mean'])} "
        f"of {overall['pe_agrees_defined']} comparable states. Highest last-magazine overlap, with reference-first "
        f"tie-breaking, hits an exact minimum in {percent(overlap)} of "
        f"{overall['overlap_first_matches_min_defined']} states. The offline teacher hits every exact minimum "
        "by construction. These descriptive correlations do not establish out-of-sample performance. "
        "[Full feature analysis](feature_correlations.csv)", "",
        "## Frozen split coverage and leakage", "",
    ]
    sections += table(("Split", "Frozen original IDs", "PE IDs", "PE fingerprints", "PE states", "Production states"),
                     ([row["split"], number(row["frozen_originals"]), row["pe_originals"], row["pe_fingerprints"],
                       row["pe_states"], row["production_states"]] for row in coverage))
    sections += [
        f"The training union contains **{len(training):,} train/train_extension rows** and has **{len(issues)} "
        f"integrity issues**. Manifest status is **{'FAIL_CLOSED' if issues else 'VERIFIED_TRAINING_ONLY'}**. "
        "Split checks cover original IDs, aliases, normalized content fingerprints, parent traces, canonical "
        "state keys and reference contexts. The authoritative cross-size exclusions and optional reserved "
        "originals are applied during enrollment. Older exploratory participation alone does not change a "
        "frozen TRAIN assignment. The audit rechecks input hashes after analysis.",
        "",
        *([*(f"- {issue}" for issue in issues), ""] if issues else [
            "Cross-split overlaps across verified PE identities and verified frozen PI identities were zero.", ""]),
        "Exact committed files and end-exclusive byte ranges appear in the union. "
        "[Split coverage](split_coverage.csv) · [Training-only union](training_union_manifest.json)", "",
        "## Next collection and modeling experiment", "",
    ]
    if study.startswith("PENDING"):
        ordinary_depths = sorted((row for row in groups if row["dimension"] == "cohort_r"
                                  and str(row["group"]).startswith("pilot/") and row["gain_defined"]),
                                 key=lambda row: int(row["group"].split("/")[-1]))
        if ordinary_depths:
            low, high = ordinary_depths[0], ordinary_depths[-1]
            sections += [
                "For the next calibration, sample across more independent originals and families with a quota per "
                "original and depth. Retain cheaper later depths as controls and prioritize a stepped cap experiment "
                "at the scarce earlier depths before committing collection wall time. In these ordinary pilot rows, "
                "counts of states with gain above 10% by observed depth were "
                + ", ".join(f"r={row['group'].split('/')[-1]} {row['gain_gt_10_sum']}/{row['gain_defined']}"
                            for row in ordinary_depths) + ". "
                f"Median complete-vector time was {number(low['attempt_complete_vector_wall_s_p50'])} s at "
                f"r={low['group'].split('/')[-1]} and {number(high['attempt_complete_vector_wall_s_p50'])} s at "
                f"r={high['group'].split('/')[-1]}. Start with comparable quotas across r=4–9 where feasible, "
                "then use measured censoring and material gain to adjust. Measure complete, unique and materially improvable states per charged "
                "hour under realistic caps. Probe r=10–13 with a bounded initial quota and establish feasibility "
                "before expanding to r=14+. Keep input-order and independently verified post-preprocessing "
                "incumbent cohorts explicit.", "",
            ]
    if balanced and training:
        sections += [
            "Use the verified union to train initial PE students. For tuning, reserve whole original-instance "
            "fingerprints from the eligible training pool. Benchmark learned PE and published PE on the same "
            "frozen held-out originals, with the same initial incumbent and limits. Compare proof counts, "
            "elapsed time including inference, and visited nodes. Offline teacher agreement and regret on "
            "the frozen holdouts require PE labels for those originals.", "",
            "Compare a tie-aware target with a cost-aware target such as log1p(Q_PE). Exact ties and material "
            "gains can coexist, so measure regret and gain on improvable states alongside exact-minimum "
            "agreement. XGBoost and a small MLP are candidate students. Neither training nor solver replay "
            "was performed during this audit.", "",
        ]
    else:
        sections += [
            "Collect genuine PE labels for distinct frozen VALIDATION and TEST originals using a prespecified depth "
            "and family design. Preserve the same cross-size and reserved registry. Use VALIDATION for policy choices "
            "and leave TEST for the final evaluation. If training proceeds after coverage grows, start with "
            "tie-aware classification and a reference-order fallback. Compare 10%-near-best ranking if near ties "
            "are frequent, and pairwise/cost-aware ranking or log1p(Q_PE) regression if held-out cost differences "
            "justify modeling their size. XGBoost and a small MLP are candidate students at that point. "
            "No student was trained and no new solver continuations were run.", "",
        ]
    if overall["multiple_minimizers_defined"]:
        sections += [
            f"In the audited sample, {percent(overall['multiple_minimizers_mean'])} of states had multiple exact "
            f"minimizers and {percent(overall['near_10_fraction_mean'])} of candidates per state were within 10% "
            f"of best on average. Mean teacher gain was {percent(overall['gain_mean'])} with "
            f"{percent(overall['gain_gt_10_mean'])} of states above 10% gain. These observations favor retaining "
            "all exact ties in an initial target and checking whether relaxed labels dilute the useful ordering "
            "signal on improvable states.", "",
        ]
    command = "python -B 'PE-B&B/results/pe_depth1_dataset_v1/e11_audit/run_pe_e11.py'"
    if balanced:
        command += f" --balanced-train '{balanced}' --output-dir '{path_id(directory)}'"
    sections += [f"Rerun from the repository root with `{command}`. Install Pillow for PNG output if needed.", ""]
    if plotted:
        sections += ["## Figures", "", *(f"![{name.removesuffix('.png').replace('_', ' ')}]({name})" for name in plotted), ""]
    if plot_error:
        sections += [f"Plot dependency unavailable ({plot_error}). The state and group CSVs contain plot-ready data.", ""]
    directory.joinpath("REPORT.md").write_text("\n".join(sections), encoding="utf-8")


def plots(directory, states, groups, attempts):
    try:
        from PIL import Image, ImageDraw
    except ImportError as exc:
        return [], str(exc)
    drawn = []
    W, H = 880, 380

    def chart(name, title, subtitle, labels, series, y_title, ceiling=None):
        image = Image.new("RGB", (W, H), "#ffffff")
        draw = ImageDraw.Draw(image)
        draw.text((38, 22), title, fill="#152740", font_size=23)
        draw.text((39, 57), subtitle, fill="#455873", font_size=14)
        draw.text((22, 86), y_title, fill="#455873", font_size=11)
        left, base, right, top = 70, 307, 850, 110
        peak = ceiling or max((v or 0 for _, _, vals in series for v in vals), default=0) or 1
        for tick in range(5):
            y = base - (base - top) * tick / 4
            draw.line((left, y, right, y), fill="#dce4ec")
            draw.text((61, y), f"{peak * tick / 4:.2g}", fill="#455873", anchor="rm")
        step = (right - left) / max(1, len(labels))
        width = min(60, step * .75 / len(series))
        for i, label in enumerate(labels):
            center = left + (i + .5) * step
            draw.text((center, base + 12), str(label), fill="#152740", anchor="mt")
            for j, (_, color, values) in enumerate(series):
                val = values[i]
                if val is None:
                    continue
                x = center + (j - len(series) / 2) * width
                if val == 0:
                    draw.line((x, base, x + width - 1, base), fill=color, width=2)
                    continue
                draw.rectangle((x, base - (base - top) * val / peak, x + width - 1, base), fill=color)
        if not labels:
            draw.text(((left + right) / 2, (top + base) / 2), "No eligible committed observations",
                      fill="#455873", anchor="mm")
        x = left
        for label, color, _ in series:
            draw.rectangle((x, 346, x + 10, 356), fill=color)
            draw.text((x + 16, 344), label, fill="#152740")
            x += draw.textlength(label) + 55
        image.save(directory / name)
        drawn.append(name)

    blue, orange, green = "#235f9c", "#bd692d", "#238463"
    gains = [row["gain"] for row in states if row["gain"] is not None]
    gaps = [row["second_gap"] for row in states if row["second_gap"] is not None]
    gain_bins, gap_bins = [0] * 11, [0] * 11
    for gain in gains:
        gain_bins[0 if gain == 0 else max(1, math.ceil(gain * 10))] += 1
    for gap in gaps:
        gap_bins[0 if gap == 0 else min(10, max(1, math.ceil(math.log10(1 + gap) * 3)))] += 1
    chart("teacher_gain_hist.png", "Best possible PE override gain",
          "Zero has its own bin. Other labels show the upper percent cutoff.",
          [str(i * 10) for i in range(11)] if gains else [],
          [("Unique complete states", blue, gain_bins)], "States")
    chart("best_second_gap_hist.png", "Gap between best and second-best costs",
          "Zero includes exact ties. Positive bins have width 1/3 on the log10(1 + gap) scale.",
          [f"{i / 3:.2f}" for i in range(10)] + ["3+"] if gaps else [],
          [("Unique complete states", blue, gap_bins)], "States")
    depth = [row for row in groups if row["dimension"] == "r"]
    labels = [row["group"] for row in depth]
    chart("gain_by_remaining_jobs.png", "Teacher gain by remaining-job count",
          "X axis shows remaining jobs. Each state has equal weight.", labels,
          [("Mean gain", blue, [row["gain_mean"] for row in depth]),
           ("Share with gain >10%", green, [row["gain_gt_10_mean"] for row in depth])], "Fraction", 1)
    chart("state_count_by_remaining_jobs.png", "Depth imbalance and label availability",
          "X axis shows remaining jobs. Attempts include repeated runs and forced censoring.", labels,
          [("Unique complete", blue, [row["states"] for row in depth]),
           ("Attempted", green, [row["attempted"] for row in depth]),
           ("Censored", orange, [row["censored"] for row in depth])], "Records")
    chart("all_equal_rate_by_remaining_jobs.png", "PE child-order insensitivity by depth",
          "X axis shows remaining jobs. Denominator is unique complete states.", labels,
          [("All candidate costs equal", blue, [row["all_equal_mean"] for row in depth])], "Fraction", 1)
    if attempts:
        bins = Counter((row["r"], row["cohort"], row["archive_stream"]) for row in attempts)
        series = []
        colors = {"forced_censor_pilot": orange, "pilot": blue, "production": green}
        for cohort in sorted({row["cohort"] for row in attempts}):
            values = []
            for r in labels:
                censored = bins[r, cohort, "censored_labels.jsonl"]
                attempted = censored + bins[r, cohort, "completed_labels.jsonl"]
                values.append(censored / attempted if attempted else None)
            series.append((cohort.replace("_", " ").capitalize(), colors.get(cohort, "#57419c"), values))
        chart("censor_rate_by_remaining_jobs.png", "Censor rate by remaining jobs and cohort",
              "Rates are defined where there are observed attempts. See the group CSV for denominators.",
              labels, series, "Fraction", 1)
    return drawn, None
