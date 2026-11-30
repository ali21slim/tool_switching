"""Generate the root report and figures from the investigation tables."""
from collections import Counter
from math import exp, log, sqrt
from statistics import mean

import analyze as a

def f(x, digits=2):
    return "—" if x is None else f"{x:,.{digits}f}"

def pct(x, n=1):
    return "—" if not n else f"{x/n:.1%}"

def wilson(k, n):
    if not n:
        return "—"
    p, z = k/n, 1.96
    center = (p + z*z/(2*n))/(1 + z*z/n)
    radius = z*sqrt(p*(1-p)/n + z*z/(4*n*n))/(1 + z*z/n)
    return f"{pct(center-radius)}–{pct(center+radius)}"

def table(lines, headers, rows):
    lines.extend(["", "| " + " | ".join(headers) + " |",
                  "| " + " | ".join(["---"] * len(headers)) + " |"])
    lines.extend("| " + " | ".join(str(x) for x in row) + " |" for row in rows)
    lines.append("")

def archive(r, learned=False):
    return r["historical_" + ("learned" if learned else "published") + "_cbb"]

def matrix(lines, points, keys, display, title):
    counts = Counter(tuple(r[k] for k in keys) for r in points)
    values = [k for k in display if any(k in pair for pair in counts)]
    table(lines, [title, *(display[k] for k in values)],
          [[display[x], *(counts[x,y] for y in values)] for x in values])

def arm_text(arm):
    if arm is None:
        return "—"
    return ("proof" if arm["proof"] else "timeout") + f" {f(arm['wall'],3)}"

def swaps(rows):
    out = []
    for route, items in a.groups(rows, lambda r:r["route"]):
        old = "pe" if route == "PE" else "mlp"
        alt = "mlp" if route == "PE" else "pe"
        selected = [r for r in items if a.preference(r[alt], r[old]) == "first"]
        out.append((route, len(items), len(selected), sum(a.preference(r[alt], r[old], True)=="first" for r in selected),
                    sum(a.saving(r[old], r[alt]) for r in selected),
                    sum(r[alt]["proof"] and not r[old]["proof"] for r in selected)))
    return out

def standalone(lines, e11, buckets, matched):
    total = sum(r["gross"] for r in buckets)
    reg = sum(r["regression"] for r in buckets)
    bypass = sum(r["gross"] for r in buckets if r["route"]!="PI")
    lines.extend(["## Question 1: Where do standalone PI improvements go?", ""])
    table(lines, ["Historical destination","n","Wins","Material wins","Regressions","Material regressions",
                  "Gross savings s","Regression costs s","Net savings s"],
          [[r["route"],r["n"],r["wins"],r["material_wins"],r["regressions"],r["material_regressions"],
            f(r["gross"]),f(r["regression"]),f(r["net"])] for r in buckets] +
          [["All",100,57,27,43,sum(r["material_regressions"] for r in buckets),f(total),f(reg),f(total-reg)]])
    interval = a.ci(e11, lambda rs: sum(max(r["standalone_saving_s"],0) for r in rs if archive(r)["route"]!="PI")
                    / sum(max(r["standalone_saving_s"],0) for r in rs))
    pe = next(r for r in buckets if r["route"]=="PE")
    lines += [f"PE and preprocessing destinations accounted for 38/57 wins (Wilson 95% interval {wilson(38,57)}), "
              f"13/27 material wins, 30/43 regressions, and {pct(bypass,total)} of the gross positive seconds "
              f"(paired bootstrap interval {pct(interval[0])}–{pct(interval[1])}). "
              "The gross share measures standalone savings that the published control flow cannot directly realize.", "",
              f"Published standalone PE was faster than learned standalone PI on {pe['pe_wins']}/{pe['n']} PE routes, "
              f"materially faster on {pe['pe_material_wins']}, and materially faster on "
              f"{pe['pe_material_wins_on_pi_standalone_winners']}/22 of the PE-routed standalone PI winners. "
              f"The geometric mean PE speedup over learned standalone PI on PE routes was {f(pe['pe_mlp_geomean_speedup'])}×. "
              "These are descriptive cross-run wall ratios. The matched three-way results provide the relevant routing counterfactual.",
              "", "### All frozen E11 originals with 15 jobs", "",
              "All three standalone arms and both historical C-B&B arms proved all 12. The final-time column compares published and learned-both C-B&B. "
              "On PE routes the PI-only variant shares the published PE execution."]
    fifteen = sorted((r for r in e11 if r["n"]==15), key=lambda r:-r["standalone_saving_s"])
    table(lines, ["Original","Tools / slots","Standalone PI / MLP / PE s","Saving s (%)","Route","Prep s","UB / LB","Final published / learned s"],
          [[r["id"],f"{r['m']} / {r['c']}", " / ".join(f(r[k]["wall"],3) for k in ("standalone_pi","standalone_mlp","standalone_pe")),
            f"{f(r['standalone_saving_s'])} ({pct(r['standalone_relative_saving'])})",archive(r)["route"],f(archive(r)["prep"],3),
            f"{archive(r)['initial_ub']} / {archive(r)['initial_lb']}" if archive(r)["initial_lb"] is not None
            else f"{archive(r)['objective']} / {archive(r)['objective']}*",
            f"{f(archive(r)['final'],3)} / {f(archive(r,True)['final'],3)}"] for r in fifteen])
    lines += ["\\* Terminal preprocessing certificate.", "",
              f"The 12 contributed {f(sum(r['standalone_saving_s'] for r in fifteen))} s net. Six reached PI, four went to PE, and two proved during preprocessing. "
              "The next table shows the largest standalone gains and the new counterfactuals at 12 s. A preprocessing proof has no final arm."]
    now = {r["id"]:r for r in matched}
    table(lines, ["Original","Standalone saving s","Historical route","Matched route","New PI / learned PI / PE"],
          [[r["id"],f(r["standalone_saving_s"]),archive(r)["route"],now.get(r["id"],{}).get("route","—"),
            " · ".join(arm_text(now.get(r["id"],{}).get(k)) for k in ("pi","mlp","pe"))]
           for r in sorted(e11,key=lambda r:-r["standalone_saving_s"])[:8]])
    crama = now.get("Crama__Tabela2__s2n009", {})
    if "pe" in crama and a.preference(crama["mlp"], crama["pe"])=="first":
        lines += [f"Crama `s2n009` illustrates the scale difference. Its 117.47 s standalone saving bypassed final PI, "
                  f"while the same-snapshot saving over PE was {f(a.saving(crama['pe'],crama['mlp']))} s. "
                  "For Catanzaro `datB4`, the archived PE proof took over 40 s. Its matched 12 s run above shows what the competing arms deliver at a much shorter cap.", ""]
    strata = []
    for dimension,key in (("family",lambda r:r["family"]),("size",lambda r:r["n"])):
        for group, items in a.groups(e11,key):
            values = [r["standalone_saving_s"] for r in items]
            strata.append(dict(dimension=dimension, group=group, n=len(items),
                wins=sum(r["standalone_outcome"]=="first" for r in items),
                material_wins=sum(r["standalone_material_outcome"]=="first" for r in items),
                regressions=sum(r["standalone_outcome"]=="second" for r in items),
                gross_s=sum(max(s,0) for s in values), regression_s=sum(max(-s,0) for s in values), net_s=sum(values)))
    a.save("standalone_subgroups",strata)
    lines += ["[Destination CSV](investigation/tables/standalone_destinations.csv) · "
              "[Family and size breakdowns](investigation/tables/standalone_subgroups.csv) · "
              "[All 12 fifteen-job rows](investigation/tables/frozen_15_jobs.csv) · "
              "[Largest standalone improvements](investigation/tables/top_standalone_improvements.csv)", ""]

def transfer(lines, points, stats):
    lines += ["## Question 2: Do improvements survive preprocessing?", "",
              "### Archived and matched four-way comparisons", "",
              f"On the 32 archived E11 PI routes, **13/19 ({pct(13,19)})** standalone winners stayed winners (95% interval {wilson(13,19)}). "
              f"**5/13 ({pct(5,13)})** standalone losers became winners (95% interval {wilson(5,13)}). "
              "Of the 14 standalone material winners, ten remained material winners and four fell inside the practical tie band. "
              "The 19 standalone-winner routes saved 29.58 final seconds, while the other 13 cost 1.96 seconds. "
              "Their sum is the result for the full archived E11 PI route cohort. "
              "The matched experiment reran both PI arms from input order and from verified preprocessing with a common cap and worker. "
              "Within the tables, win and loss refer to learned PI."]
    display = dict(first="Win",second="Loss",tie="Tie",censored="Double timeout")
    for dataset, rows in a.groups(points, lambda r:r["dataset"]):
        for suffix in ("","_material"):
            label = "material" if suffix else "raw"
            lines.append(f"**{dataset.replace('_',' ')} · {len(rows)} originals · {label}**")
            matrix(lines, rows, ("standalone"+suffix,"post"+suffix), display, "Standalone → post")
    overall = [r for r in stats if r["dimension"]=="all"]
    archived = next(r for r in overall if r["dataset"]=="historical_frozen_e11")
    archived_rows = [r for r in points if r["dataset"]=="historical_frozen_e11"]
    jointly_winning = [r for r in archived_rows if r["standalone"]==r["post"]=="first"]
    stronger = sum(r["post_time_ratio"]>r["standalone_time_ratio"] for r in jointly_winning)
    table(lines, ["Comparison","n / four proofs","Standalone / post geometric speedup","Time r [95% CI]","Node r [95% CI]","Post net savings s"],
          [[r["dataset"].replace("_"," "), f"{r['n']} / {r['joint']}",
            f"{f(r['standalone_geomean'],3)}× / {f(r['post_geomean'],3)}×",
            f"{f(r['speedup_correlation'])} [{f(r['time_ci_low'])}, {f(r['time_ci_high'])}]",
            f"{f(r['node_correlation'])} [{f(r['node_ci_low'])}, {f(r['node_ci_high'])}]",f(r["post_savings"])] for r in overall])
    lines += ["![Standalone and post-preprocessing PI speedups](investigation/figures/transfer_speedups.svg)", "",
              "![Standalone and post-preprocessing PI node reductions](investigation/figures/transfer_nodes.svg)", "",
              f"Archived published PI visited **{archived['standalone_node_count']:,} standalone nodes** and "
              f"**{archived['post_node_count']:,} post-preprocessing nodes** across the 32 joint proofs. "
              f"The mean post-preprocessing saving was {f(archived['post_savings']/32,3)} s "
              f"(paired 95% interval {f(archived['post_mean_ci_low'],3)} to {f(archived['post_mean_ci_high'],3)} s). "
              "A tighter feasible incumbent can eliminate work and suppress learned decisions on pruned branches. "
              "Persistent runtime and node wins show that useful branch rankings survive. "
              f"Among {len(jointly_winning)} wins that survived, the relative speedup increased on {stronger} and was lower or equal on "
              f"{len(jointly_winning)-stronger}. The correlations are descriptive for paired proofs.", ""]
    table(lines, ["Comparison","MLP profiles","Feature s","Inference s","Load s","Non-model wall s","Median model share"],
          [[r["dataset"].replace("_"," "),r["overhead_n"],f(r["feature"],3),f(r["inference"],3),f(r["load"],3),
            f(r["non_model_wall_residual"],3),pct(r["median_overhead_fraction"]) if r["median_overhead_fraction"] is not None else "—"] for r in overall])
    lines += ["The non-model wall residual includes search, validation, process startup and orchestration. Native stage wall time is exported for the matched runs. "
              "Feature extraction dominates measured model costs. Total model overhead is too small to explain most of the drop in absolute standalone savings. "
              "The shorter workloads expose raw comparisons to Windows process timing noise.", ""]
    lines += ["The MLP scores a job from the instance and current PI prefix. Its input omits the incumbent and certified bound. "
              "For a fixed prefix, a tighter incumbent cannot modify the MLP's choice. It can prune the prefix before scoring, "
              "which changes which branch decisions are reached and when a new incumbent is found. This explains how the trajectory can change while the scoring function stays fixed. "
              "A distribution-specific objective would need to be tested on post-preprocessing trajectories. "
              "[PI feature extraction](PI-B%26B/src/paper_ssp/mlp.hpp) · [PI DFS](PI-B%26B/src/paper_ssp/core.hpp)", ""]
    for dataset, samples in a.groups(points, lambda r:r["dataset"]):
        losses = [r for r in samples if r["post"]=="second" and r["post_time_ratio"] is not None]
        flips = sum(r["non_model_wall_residual"] is not None and r["non_model_wall_residual"] < r["pub_post_wall"] for r in losses)
        more_nodes = sum(r["post_node_reduction"] is not None and r["post_node_reduction"]<0 for r in losses)
        if losses:
            lines += [f"Of {len(losses)} jointly proven runtime losses in {dataset.replace('_',' ')}, {more_nodes} visited more nodes and "
                      f"{flips} would reverse if measured model costs were removed arithmetically with the same search path. "
                      "This subtraction isolates recorded costs and leaves actual selective-inference behavior open.", ""]
    group_rows = [r for r in stats if r["dataset"]=="historical_frozen_e11" and r["dimension"] in ("family","size","final_difficulty")]
    table(lines, ["Archived stratum","n","Post wins","Standalone / post geometric speedup","Median model share"],
          [[str(r["dimension"])+" "+str(r["group"]),r["n"],r["post_wins"],f"{f(r['standalone_geomean'],3)}× / {f(r['post_geomean'],3)}×",
            pct(r["median_overhead_fraction"])] for r in group_rows])
    fifteen = next(r for r in group_rows if r["dimension"]=="size" and r["group"]==15)
    lines += [f"The six 15-job PI routes contributed {pct(fifteen['standalone_node_count'],archived['standalone_node_count'])} of all archived standalone PI visits in this comparison. "
              f"They fell from {fifteen['standalone_node_count']:,} to {fifteen['post_node_count']:,} visits, accounting for "
              f"{pct(fifteen['standalone_node_count']-fifteen['post_node_count'],archived['standalone_node_count']-archived['post_node_count'])} "
              "of the aggregate node reduction under published PI.", ""]
    lines += ["The subgroup CSV also stratifies by incumbent gain (input-order UB minus snapshot UB) and certified gap (snapshot UB minus LB). "
              "Correlations in groups with only a few observations are unstable.", "",
              "[Four-way instance rows](investigation/tables/transfer_instances.csv) · "
              "[Transition counts](investigation/tables/transfer_transitions.csv) · [Transfer strata](investigation/tables/transfer_subgroups.csv)", ""]

def routing(lines, triad, policies, thresholds, delta):
    lines += ["## Question 3: Does learned PI change optimal solver routing?", "",
              "### Three-way solver comparison", "",
              "The three arms independently replay the same verified bounds and full incumbent sequence for each original. "
              "The routing gap is UB − (m − c). It differs from the certified optimality gap UB − LB."]
    cohorts = a.groups(triad,lambda r:r["cohort"])
    table(lines, ["Cohort","n","Published PI proofs / final s","Learned PI proofs / final s","Published PE proofs / final s",
                  "Learned PI speedup over PE on joint proofs"],
          [[co,len(items),*(f"{v['proofs']} / {f(v['charged'])}"
            for v in (a.summary(items,lambda r:arm) for arm in ("pi","mlp","pe"))),
            f"{f(exp(mean(log(r['pe']['wall']/r['mlp']['wall']) for r in joint)),3)}× (n={len(joint)})" if joint else "—"]
            for co,items in cohorts for joint in [[r for r in items if r["mlp"]["proof"] and r["pe"]["proof"]]]])
    table(lines, ["Cohort","PI beats PE before → after","PE→PI","PI→PE","Material learned wins / losses","Double timeouts after"],
          [[co,f"{sum(r['pub_preference']=='pi' for r in items)} → {sum(r['learned_preference']=='pi' for r in items)}",
            sum((r["pub_preference"],r["learned_preference"])==("pe","pi") for r in items),
            sum((r["pub_preference"],r["learned_preference"])==("pi","pe") for r in items),
            f"{sum(r['learned_preference_material']=='pi' for r in items)} / {sum(r['learned_preference_material']=='pe' for r in items)}",
            sum(r["learned_preference"]=="censored" for r in items)] for co,items in cohorts])
    display = dict(pi="PI",pe="PE",tie="Tie",censored="Double timeout")
    for co,items in cohorts:
        lines.append(f"**{co.replace('_',' ')} preference transitions**")
        matrix(lines,items,("pub_preference","learned_preference"),display,"Published → learned PI vs PE")
    table(lines, ["Cohort","Threshold-4 route","n","Pairwise oracle switches","Material switches","Savings s","Additional proofs"],
          [[co,*v[:4],f(v[-2]),v[-1]] for co,items in cohorts for v in swaps(items)])
    e11 = [r for r in triad if r["cohort"]=="frozen_e11"]
    identifiable = [r for r in e11 if {r["pub_preference"],r["learned_preference"]} <= {"pi","pe"}]
    reversals = sum(r["pub_preference"] != r["learned_preference"] for r in identifiable)
    lines += [f"The preferred solver changed on {reversals}/{len(identifiable)} E11 originals where both comparisons identified a winner "
              f"(Wilson 95% interval {wilson(reversals,len(identifiable))}).", ""]
    for route,n,k,material,seconds,proofs in swaps(e11):
        lines += [f"The E11 oracle switch fraction on {route} routes was {k}/{n} ({wilson(k,n)} Wilson 95% interval). "
                  f"{material} switches were material.", ""]
    lines += ["### Policy and threshold comparison", "",
              "Oracle policies select using observed outcomes and give diagnostic upper bounds. "
              "Equivalent outcomes retain a default arm, including double timeouts. All policies charge the observed preprocessing once per original. "
              "Final charges and paired intervals use routed originals. Full end-to-end charges also include shared preprocessing-only outcomes.",
              ""]
    table(lines, ["Cohort","Policy","Routed proofs / n","All proofs / n","Final charge s","Full end-to-end s","Savings vs published s","Mean savings s [95% CI]"],
          [[r["cohort"],r["policy"].replace("_"," "),f"{r['proofs']} / {r['n']}",f"{r['total_proofs']} / {r['total_originals']}",
            f(r["charged"]),f(r["total_end_to_end"]),
            f(r["charged_savings"]),f"[{f(r['paired_mean_ci_low'],3)}, {f(r['paired_mean_ci_high'],3)}]"] for r in policies])
    if delta is not None:
        lines += [f"Development selected **{delta}** by maximizing proofs, then minimizing elapsed time charged at the common cap for each timeout, then preferring "
                  "the threshold closest to 4 and finally the lower threshold in an exact tie. "
                  "Candidates are the observed development gaps, the all-PI endpoint, and 4. "
                  "Frozen E11 and cross-size results at the selected threshold are held-out evaluations. "
                  "Other threshold rows are retrospective sensitivity points.", ""]
        dev_e11 = next(p for p in policies if p["cohort"]=="frozen_e11" and p["policy"]==f"learned_pi_at_dev_{delta}")
        lines += [f"For held-out E11, threshold {delta} changed the proof count by {dev_e11['proofs_vs_learned_threshold_4']:+d} and saved "
                  f"{f(dev_e11['savings_vs_learned_threshold_4'])} s versus learned PI at threshold 4. The paired 95% interval for mean savings was "
                  f"[{f(dev_e11['vs_learned_paired_mean_ci_low'],3)}, {f(dev_e11['vs_learned_paired_mean_ci_high'],3)}] s per routed original.", ""]
        lines += ["Threshold 1 recovered a proof on held-out E11, and the runtime interval includes zero. Learned PI and PE both timed out on all six cross-size routes. "
                  "The cross-size caps leave the case for changing hard-instance routing unresolved.", ""]
    table(lines, ["Cohort","Threshold","Learned PI routes","Proofs / n","Final charge s"],
          [[r["cohort"],r["delta"],r["learned_pi_routes"],f"{r['proofs']} / {r['n']}",f(r["charged"])]
           for r in thresholds if r["delta"] in (4,delta) or (r["cohort"]=="frozen_e11" and 0<=r["delta"]<=8)])
    table(lines, ["E11 routing gap","n","Learned PI wins","Published PE wins","Double timeouts"],
          [[gap,len(items),sum(r["learned_preference"]=="pi" for r in items),sum(r["learned_preference"]=="pe" for r in items),
            sum(r["learned_preference"]=="censored" for r in items)] for gap,items in a.groups(e11,lambda r:r["gap"])])
    lines += ["[Matched solver rows](investigation/tables/matched_three_way.csv) · "
              "[Preference transitions and material margins](investigation/tables/solver_preference_transitions.csv) · "
              "[Policy table](investigation/tables/routing_policies.csv) · [Threshold sensitivity](investigation/tables/threshold_sensitivity.csv) · "
              "[Routing strata and joint-proof speedups](investigation/tables/routing_subgroups.csv)", ""]

def experiments(lines, history, matched, development, diagnostic):
    lines += ["## Additional controlled experiments", "",
              "The historical pair journals and legacy router counterfactual archives referenced by manifests were unavailable in this checkout. "
              "I regenerated preprocessing snapshots with the existing enriched HGS, PE-short and PI-H stages, 60 s preprocessing cap, "
              "1 ms short stage limits and HGS seed 42. Each unresolved original received three final solves. Historical or current PI routes also received "
              "two standalone PI solves. One native executable handles all five modes. The arm order is seeded by 42861 plus the original’s manifest index. "
              "Only one native solve runs at a time. The study-local worker adds counters, standalone input-order initialization, and optional tracing. "
              "Snapshot schema, bound evidence and KTNS witnesses are verified by the existing router. The worker also validates the incumbent using KTNS and IGA. "
              "We check the native snapshot/initial-state attestation and final feasible witnesses. Watchdog timeouts may lack counters and native attestation."]
    old = {r["id"]:archive(r) for r in history if "historical_published_cbb" in r}
    table(lines, ["Cohort","Processed","Preprocessing proofs","Preprocessing timeouts","PI routes","PE routes","Changed destination"],
          [[co,len(items),sum(r["prep_status"]=="PREPROCESS_PROVEN" for r in items),
            sum(r["prep_status"]=="TIME_LIMIT" for r in items),sum(r["route"]=="PI" for r in items),sum(r["route"]=="PE" for r in items),
            sum(old[r["id"]]["route"]!=r["route"] for r in items) if co!="routing_development" else "—"]
           for co,items in a.groups(matched+development,lambda r:r["cohort"])])
    variants = []
    for co, items in a.groups([r for r in history if r["id"] in old], lambda r:r["cohort"]):
        for policy in ("published", "learned PI and PE", "learned PI only"):
            chosen = [archive(r, policy=="learned PI and PE" or
                              (policy=="learned PI only" and archive(r)["route"]=="PI")) for r in items]
            variants.append(dict(cohort=co, n=len(items), policy=policy, proofs=sum(v["proof"] for v in chosen),
                                 final_charge=sum(a.charge(a.final(v)) for v in chosen if v["route"]!="PREPROCESS"),
                                 end_to_end_charge=sum(a.charge(v) for v in chosen)))
    a.save("archived_pipeline_variants", variants)
    lines += ["The archived variant comparison charges the shared preprocessing once. The PI-only column uses the saved learned PI arm on PI routes and "
              "the published arm everywhere else, matching the historical PI-only study’s reuse rule."]
    table(lines, ["Archived cohort","Variant","Proofs / n","Final charge s","End-to-end charge s"],
          [[r["cohort"],r["policy"],f"{r['proofs']} / {r['n']}",f(r["final_charge"]),f(r["end_to_end_charge"])] for r in variants])
    lines += ["The development roster comes from the existing 102 PI validation originals. It includes all five 15-job originals and six each at 8, 9 and 10 jobs "
              "sampled by seed, with frozen evaluation and cross-size IDs and hashes excluded. "
              "The historical, outcome-blind fresh holdout had one PI route and zero PE routes. Its lone paired PI replay proved in 16.686 s with published PI "
              "and 21.096 s with learned PI, with 1.381× as many learned nodes. The primary matched replays cover both routing sides.", "",
              "The study-local worker and a fresh uninstrumented build agreed on proof status, objective, bound, nodes and final witness on all six pilot solver checks. "
              "[Verification log](investigation/verification.log)", "",
              "[Primary replay manifest](investigation/matched/manifest.json) · [Matched console](investigation/matched_console.log) · "
              "[Development manifest](investigation/development/manifest.json) · [All replay results](investigation/tables/matched_all_originals.csv)", "",
              "## Instance-level regression analysis", ""]
    target = next(r for r in history if r["id"]=="Yanasse__Tabela4__L12-5")
    pub, mlp = archive(target), archive(target,True)
    lines += [f"**{target['id']}**, 20 jobs, 25 tools, 15 slots. The archived starting UB and LB were {pub['initial_ub']} and {pub['initial_lb']}. "
              f"Published PI proved objective {pub['objective']} in {f(pub['final'],3)} s after visiting {pub['nodes']:,} nodes. "
              f"Expanded MLP PI timed out, costing {f(mlp['final']-pub['final'])} final seconds and one proof. "
              "The historical watchdog result has no native nodes or counters. The original standalone cross-size comparison timed out for both published PI "
              "and the earlier MLP at 180 s.", ""]
    if diagnostic:
        d = diagnostic[0]
        lines += [f"The targeted trace reused the newly verified snapshot `{d['snapshot']}` with UB {d['ub']} and LB {d['lb']}. "
                  "Both arms had a 60 s outer watchdog and a 59 s internal final-stage limit so the worker could return its diagnostics."]
        table(lines, ["Arm","Status","Final UB","Charged / native s","Nodes","Bound / MST evaluations","Feature / inference / load s","Strict incumbent changes (UB @ nodes)"],
              [[key,v["status"],v["objective"],f"{f(a.charge(v),3)} / {f(v['native'],3)}",v["nodes"],
                f"{v['bound_evals']} / {v['mst_evals']}", " / ".join(f(v[k] or 0,3) for k in ("feature","inference","load")),
                innovations(v)] for key,v in ((key,d[key]) for key in ("pi","mlp"))])
        da, db = d["pi"], d["mlp"]
        if da["nodes"] is not None and db["nodes"] is not None and da["nodes"]:
            overhead = sum(db[k] or 0 for k in ("feature", "inference", "load"))
            lines += [f"The published replay reproduced the archived {da['nodes']:,}-node proof. Learned PI visited {f(db['nodes']/da['nodes'],2)}× that count "
                      f"before timing out and spent {f(overhead,3)} s in measured model work. "
                      f"Its native stage after subtracting that work took {f(db['native']-overhead,3)} s. "
                      "Neither arm improved the starting UB of 15. The extra bound work at a fixed UB and small model cost implicate the branching trajectory. "
                      "The learned node count is a lower bound on its full proof effort. The original archived witness is unavailable, and the replay used the original fixed weights.", ""]
        lines += ["[Diagnostic manifest](investigation/diagnostic/manifest.json) · "
                  "[Full diagnostic trace](investigation/diagnostic/000_results.json) · [Diagnostic CSV](investigation/tables/regression_replay.csv)", ""]
    else:
        lines += ["The targeted trace is pending.", ""]

def innovations(arm):
    import json
    if arm["trace"] is None:
        return "Unavailable"
    events = json.loads(arm["trace"])
    return ", ".join(f"{e['UB']} @ {e['nodes']:,}" for e in events) or "None"

def main():
    a.DATA.mkdir(exist_ok=True)
    a.FIG.mkdir(exist_ok=True)
    history = a.joined()
    e11,buckets = a.q1(history)
    matched = a.load_runs("matched")
    development = a.load_runs("development")
    diagnostic = a.load_runs("diagnostic")
    known = {row["id"]: row for row in history}
    for row in matched:
        assert row["sha256"] == known[row["id"]]["sha256"]
        old_proofs = {arm["objective"] for arm in known[row["id"]].values() if isinstance(arm,dict) and arm.get("proof")}
        new_proofs = {arm["objective"] for arm in row.values() if isinstance(arm,dict) and arm.get("proof")}
        if row["prep_status"] == "PREPROCESS_PROVEN":
            new_proofs.add(row["ub"])
        assert len(old_proofs | new_proofs) <= 1, row["id"]
    a.save("regression_replay",[a.flatten(r) for r in diagnostic])
    points,_,stats = a.transfer(history,matched)
    a.scatter(points,"standalone_time_ratio","post_time_ratio","transfer_speedups.svg","PI runtime speedups",
              "Standalone published / learned time","Post-preprocessing published / learned time",True)
    a.scatter(points,"standalone_node_reduction","post_node_reduction","transfer_nodes.svg","PI node-count reductions",
              "Standalone node reduction","Post-preprocessing node reduction")
    triad,policies,thresholds,delta = a.routing(matched,development)
    background = next(r for r in stats if r["dataset"]=="historical_frozen_e11" and r["dimension"]=="all")
    gross = sum(r["gross"] for r in buckets)
    net = gross - sum(r["regression"] for r in buckets)
    bypass = sum(r["gross"] for r in buckets if r["route"]!="PI")
    e11_triad = [r for r in triad if r["cohort"]=="frozen_e11"]
    e11_policies = {r["policy"]:r for r in policies if r["cohort"]=="frozen_e11"}
    baseline = e11_policies.get("learned_pi_at_4")
    oracle = e11_policies.get("oracle_learned_pi_pe")
    alternate = e11_policies.get(f"learned_pi_at_dev_{delta}")
    routing_summary = "3. **Routing.** "
    if baseline:
        routes = {v[0]:v for v in swaps(e11_triad)}
        routing_summary += (
            f"Learned PI beat PE on {sum(r['learned_preference']=='pi' for r in e11_triad)}/{len(e11_triad)} "
            f"matched E11 routes at 12 s. The pairwise oracle would switch {routes['PE'][2]}/{routes['PE'][1]} PE routes to learned PI "
            f"and {routes['PI'][2]}/{routes['PI'][1]} PI routes to PE, saving {f(baseline['charged']-oracle['charged'])} s "
            f"and adding {oracle['proofs']-baseline['proofs']} to the proof count over learned PI at threshold 4. ")
        if alternate:
            routing_summary += (f"The development-selected threshold of {delta} gave {alternate['proofs']} proofs and "
                                f"{f(alternate['charged'])} final seconds on held-out E11. Threshold 4 gave "
                                f"{baseline['proofs']} proofs and {f(baseline['charged'])} seconds.")
    lines = ["# Standalone PI improvements, C-B&B transfer, and solver routing", "",
             "## Executive summary", "",
             f"1. **Where standalone savings go.** Expanded MLP PI saved **{f(net,1)} s net** across the frozen 100 E11 originals. "
             f"PE routing and preprocessing proofs accounted for **38/57 wins** and **{f(bypass,1)} of {f(gross,1)} s gross savings "
             f"({pct(bypass,gross)})**. At the material margin 13/27 wins bypassed final PI. The 12 fifteen-job originals contributed "
             f"{pct(sum(r['standalone_saving_s'] for r in e11 if r['n']==15),net)} of the net savings.",
             f"2. **Transfer after preprocessing.** On 32 archived E11 PI routes, **13/19** standalone winners stayed winners "
             f"and **5/13** standalone losers became winners. Geometric mean speedup went from **{f(background['standalone_geomean'],3)}×** "
             f"to **{f(background['post_geomean'],3)}×** with joint proofs. The final PI arms still saved "
             f"**{f(background['post_savings'],1)} s** while published PI visited **{pct(1-background['post_node_count']/background['standalone_node_count'])} fewer nodes** "
             "after preprocessing. The historical L12-5 proof loss is a separate tail regression.",
             routing_summary, "",
             "## Experimental methodology and data provenance", "",
             "The initial cohort is the 100 frozen E11 originals and 14 separate cross-size originals in the C-B&B manifest. "
             "The historical PI-only archive adds 16 outcome-blind fresh holdout originals selected by original identity and size/family with seed 42. "
             "The 57 standalone winners and 27 material winners are overlapping, outcome-selected subsets of frozen E11. "
             "The 19 standalone-winner PI routes and the other 13 frozen PI routes complete the historical four-way set.",
             "",
             "I joined on original ID and verified SHA-256 against canonical instance bytes, the catalog, cohort manifests and per-instance CSVs. "
             "Dimensions and family agree. Paired C-B&B rows agree on preprocessing time, route, starting bounds and snapshot hash where exported. "
             "Proven objectives agree for each original across joined arms. On historical preprocessing proofs the exported objective is the terminal certificate. "
             "The historical CSV omits a snapshot hash and starting bounds on these rows.", "",
             "The expanded standalone PI and separate published standalone PE runs use 900 s. Their recorded platform is Windows on Intel Family 6 Model 154. "
             "The archived 14 cross-size runs use 180/300/600 s external caps for 20/25/30 jobs and the earlier MLP. These provide published standalone PI but no expanded "
             "standalone MLP or published standalone PE archive. Historical C-B&B uses 60 s for preprocessing and 60 s for final search, with no host CPU metadata in its manifest. "
             "The separate PI-only fresh holdout uses 30 s per stage. Absolute time differences across protocols are descriptive. "
             "New same-worker comparisons use a 12 s cap for each arm, separate from the 60 s preprocessing cap. "
             "The archived standalone PI memo allowance was 5 million entries and the router allowance was 10 million. All new arms use the router allowance and an 8 GiB process memory limit. "
             "They ran on Windows 11 with a Qualcomm ARMv8 host and a MinGW x86-64 worker.", "",
             "A proof beats a timeout. Among jointly proven solves a lower wall time wins. A material win requires at least 50 ms and 10% saved, or an exclusive proof. "
             "Timeouts are charged the larger of cap and observed time. Double timeouts contribute to charged sums and are censored as preferences or savings evidence. "
             "Joint-proof geometric means omit all timeouts. Time correlations use log speedups, and node reduction equals 1 minus the learned/published node ratio. "
             "Uncertainty uses original-level Wilson intervals or 3,000 paired bootstrap draws with seed 42. These intervals reflect variation across originals. "
             "Timing repeatability, censoring at other caps and oracle optimism are outside their scope.", "",
             "[Project summary](PROJECT_SUMMARY.md) · [Experiment index](EXPERIMENTS.md) · "
             "[Expanded PI](PI-B%26B/results/pi_depth1_students_expanded_v1/REPORT.md) · "
             "[Standalone PE](PE-B%26B/results/pe_depth1_students_v1/REPORT.md) · "
             "[C-B&B](router/results/cbb_students_v1/REPORT.md) · [PI-only C-B&B](router/results/cbb_pi_only_v1/REPORT.md) · "
             "[Cross-size manifest](PI-B%26B/results/pi_depth1_cross_size_2h_v1/benchmark_manifest.json) · "
             "[Joined instance data](investigation/tables/joined_originals.csv) · [Source hashes](investigation/tables/source_hashes.csv)", ""]
    standalone(lines,e11,buckets,matched)
    transfer(lines,points,stats)
    routing(lines,triad,policies,thresholds,delta)
    experiments(lines,history,matched,development,diagnostic)
    lines += ["## Limitations and unresolved questions", "",
              "- The historic witness for L12-5 and the other archived pairs is unavailable. Timed short stages and different hardware can yield another snapshot. "
              "The new triples control the starting state within each original and preserve their own identities.",
              "- Each timing is a single observation. Very short raw differences are sensitive to startup and host variability. "
              "The 12 s cap censors several cases with longer-cap proofs in the archive. The cross-size route count is small.",
              "- The development sample has only five 15-job originals and no larger cases. It establishes a held-out threshold comparison at the tested cap. "
              "A better cutoff for hard cases or a different cap remains open.",
              "- The native stage timer includes work besides tree traversal. Subtracting measured feature, inference and setup costs does not identify the counterfactual "
              "effect of selective inference, a new training distribution, or a new learning objective.", "",
              "## Conclusions and recommended next experiments", "",
              "The strongest explanation combines bypassed PI branching with a much smaller search after preprocessing. "
              "Useful learned PI branching survives on many routes, and total measured inference costs explain little of the aggregate savings that disappear. "
              "The L12-5 proof loss and fresh holdout loss make difficult-case robustness a separate priority. "
              "The preference reversals support using learned PI versus published PE as the target for any router intended to dispatch learned PI. "
              "The held-out threshold comparison limits what can be claimed for a threshold change. "
              "The next comparison should measure higher-cap matched solves on independently selected unresolved routes. "
              "Evaluate a proof-first, cost-sensitive selector alongside a selective-inference gate, and measure tail proof losses before changing the PI training distribution or objective.", "",
              "## Reproduction instructions", "",
              "Run from the repository root with Python 3.13 and MinGW g++ on PATH. These commands write only inside the investigation directory except for the root report.",
              "", "```powershell", "python -B investigation/build_worker.py", "python -B investigation/replay.py --pilot",
              "python -B investigation/replay.py", "python -B investigation/replay.py --diagnostic",
              "python -B investigation/replay.py --development", "python -B investigation/report.py", "python -B investigation/verify.py --native-parity", "```",
              "", "Use a separate copy of the investigation output directories for a timing replication. The runner checks manifests before resuming and uses "
              "completed original records as its resume boundary. The manifests pin commands, worker, generated sources, model hashes, caps, roster, and seed. "
              "Per-original preprocessing and result JSON files record snapshot identities and executed order. "
              "[Worker generator](investigation/build_worker.py) · [Replay driver](investigation/replay.py) · "
              "[Analysis](investigation/analyze.py) · [Report generator](investigation/report.py) · [Compiler](investigation/compiler.txt) · "
              "[Verification script](investigation/verify.py)", ""]
    (a.ROOT/"REPORT.md").write_text("\n".join(lines),encoding="utf-8")

if __name__=="__main__":
    main()
