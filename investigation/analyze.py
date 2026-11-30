"""Join archived experiments and analyze the new matched replays."""
from collections import Counter, defaultdict
import csv
from html import escape
import math
import random
from statistics import mean, median, correlation

from replay import OUT, ROOT, PI, ARCHIVE, read, records, catalog, digest, identity, cbb

DATA = OUT / "tables"
FIG = OUT / "figures"
EXPANDED = PI / "results/pi_depth1_students_expanded_v1"
CROSS = PI / "results/pi_depth1_cross_size_2h_v1"
PE = ROOT / "PE-B&B/results/pe_depth1_students_v1"
PI_ONLY = ROOT / "router/results/cbb_pi_only_v1"
MODES = ("pi", "mlp", "pe", "standalone_pi", "standalone_mlp")

def save(name, rows):
    if not rows:
        return
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with (DATA / f"{name}.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fields)
        writer.writeheader()
        writer.writerows(rows)

def number(value, kind=float):
    return kind(value) if value not in ("", None) else None

def packed(row, wall, cap, status):
    valid = status in ("PROVEN", "PROVEN_OPTIMAL", "PREPROCESS_PROVEN", "TIME_LIMIT", "ENGINE_TIME_LIMIT")
    proof = row["proven_optimal"] == "True"
    return dict(status=status, proof=proof, valid=valid, wall=wall, cap=cap, nodes=number(row.get("nodes"), int),
                objective=number(row.get("objective"), int),
                initial_ub=number(row.get("initial_objective"), int),
                initial_lb=number(row.get("initial_lower"), int),
                native=number(row.get("solver_wall_seconds", row.get("native_solver_seconds"))),
                feature=number(row.get("feature_seconds")), inference=number(row.get("inference_seconds")),
                load=number(row.get("model_load_setup_seconds")), decisions=number(row.get("scored_decisions"), int))

def joined():
    hist = read(ARCHIVE / "benchmark_manifest.json")
    expanded = read(EXPANDED / "solver_benchmark_manifest.json")
    cross = read(CROSS / "benchmark_manifest.json")
    pe_manifest = read(PE / "solver_benchmark_manifest.json")
    pi_manifest = read(PI_ONLY / "benchmark_manifest.json")
    roster = {x["instance_id"]: x for x in hist["cohort"]}
    assert len(roster) == 114 and len({x["canonical_sha256"] for x in roster.values()}) == 114
    assert {x for x in roster if roster[x]["cohort"] == "frozen_e11"} == set(expanded["original_instances"]) == set(pe_manifest["original_instances"])
    cross_roster = records(CROSS / "cohort.csv") + records(CROSS / "cohort_extension.csv")
    assert {x for x in roster if roster[x]["cohort"] == "cross_size"} == {r["instance_id"] for r in cross_roster}
    assert hist["models"]["PI"]["sha256"] == expanded["model_sha256"]["mlp"]
    for row in cross_roster:
        assert row["canonical_sha256"] == roster[row["instance_id"]]["canonical_sha256"]
    for entry in pi_manifest["cohort"]:
        if entry["instance_id"] not in roster:
            assert entry["cohort"] == "fresh_holdout"
            roster[entry["instance_id"]] = entry
        assert roster[entry["instance_id"]]["canonical_sha256"] == entry["canonical_sha256"]
    assert len({r["canonical_sha256"] for r in roster.values()}) == len(roster)
    source = catalog()
    result = {}
    for name, entry in roster.items():
        catalog_row = source[name]
        ins = identity(entry, catalog_row)
        result[name] = dict(id=name, cohort=entry["cohort"], sha256=entry["canonical_sha256"],
                            family=ins["family"], n=ins["n"], m=ins["m"], c=ins["c"])
    for path, prefix, allowed in (
        (EXPANDED / "solver_results.csv", "standalone_", {"pi", "mlp"}),
        (CROSS / "solver_results.csv", "cross_original_model_", {"pi", "mlp"}),
        (PE / "solver_results.csv", "standalone_", {"pe"}),
        (ARCHIVE / "solver_results.csv", "historical_", {"published_cbb", "learned_cbb"}),
        (PI_ONLY / "solver_results.csv", "pi_only_", {"published_cbb", "learned_cbb"})):
        for row in records(path):
            method = row.get("method", row.get("policy"))
            if method not in allowed or row.get("round", "1") != "1":
                continue
            name = row.get("original_instance_id", row.get("instance_id"))
            original = result[name]
            assert original["sha256"] == row["normalized_sha256"]
            assert original["family"] == row["family"]
            assert original["n"] == int(row.get("original_n", row.get("n_jobs")))
            key = prefix + method
            assert key not in original
            if prefix == "cross_original_model_" and method == "mlp":
                assert row["model_sha256"] == cross["models"]["mlp"]["sha256"] != expanded["model_sha256"]["mlp"]
            arm = packed(row, float(row.get("wall_seconds", row.get("elapsed_seconds"))),
                         float(row.get("solver_limit_seconds", row.get("external_limit_seconds"))),
                         row.get("status", row["termination_reason"]))
            if prefix in ("historical_", "pi_only_"):
                arm.update(route=row["route"], prep=float(row["preprocessing_seconds"]),
                           final=float(row["final_seconds"]), snapshot=row["snapshot_sha256"],
                           shared=row.get("shared_execution"), subcohort=row["cohort"])
            original[key] = arm
    for row in result.values():
        arms = list(v for v in row.values() if isinstance(v, dict))
        assert len({a["objective"] for a in arms if a["proof"]}) <= 1
        for prefix in ("historical_", "pi_only_"):
            a, b = [row.get(prefix + s) for s in ("published_cbb", "learned_cbb")]
            assert (a is None) == (b is None)
            if a:
                assert all(a[k] == b[k] for k in ("route", "prep", "snapshot", "initial_ub", "initial_lb"))
        baseline = row.get("historical_published_cbb") or row.get("pi_only_published_cbb")
        if baseline:
            certificate = baseline["route"] == "PREPROCESS" and baseline["proof"]
            row.update(cbb_route=baseline["route"],
                       cbb_preprocess_outcome=baseline["status"] if baseline["route"]=="PREPROCESS" else "ROUTE_ELIGIBLE",
                       cbb_preprocess_ub=baseline["objective"] if certificate else baseline["initial_ub"],
                       cbb_preprocess_lb=baseline["objective"] if certificate else baseline["initial_lb"])
            if row["cbb_preprocess_ub"] is not None:
                row["cbb_route_gap"] = row["cbb_preprocess_ub"] - (row["m"] - row["c"])
        if row["cohort"] == "cross_size":
            row["standalone_pi"] = row["cross_original_model_pi"]
    save("source_hashes", [dict(path=p.relative_to(ROOT).as_posix(), sha256=digest(p))
          for base in (EXPANDED, CROSS, PE, ARCHIVE, PI_ONLY) for p in sorted(base.iterdir())
          if p.is_file() and p.suffix in (".csv", ".json", ".md")] +
          [dict(path=p.relative_to(ROOT).as_posix(), sha256=digest(p)) for p in (
              PI / "data/catalog.csv", PI / "results/pi_depth1_dataset_v1/e11_audit/split_assignments.csv")])
    return list(result.values())

def load_runs(tag):
    loaded = []
    originals = catalog()
    for path in sorted((OUT / tag).glob("*_results.json")):
        row = read(path)
        prep = read(path.with_name(path.name.replace("_results", "_preprocess")))
        assert row["entry"] == prep["entry"]
        snapshot = prep["snapshot"]
        entry = row["entry"]
        if snapshot:
            cbb.validate_snapshot(snapshot, snapshot["instance"], snapshot["config"])
        name = entry["instance_id"]
        ins = originals[name]
        result = dict(id=name, cohort=entry["cohort"], sha256=entry["canonical_sha256"],
                      family=ins["family"], n=int(ins["n_jobs"]), m=int(ins["n_tools"]), c=int(ins["capacity"]),
                      prep=prep["preprocessing"]["charged_seconds"],
                      route=(snapshot["baseline_route"] if snapshot else None) or "PREPROCESS",
                      prep_status=snapshot["status"] if snapshot else prep["preprocessing"]["status"],
                      gap=snapshot["gap"] if snapshot else None, lb=snapshot["LB"] if snapshot else None,
                      ub=snapshot["UB"] if snapshot else None, snapshot=snapshot["sha256"] if snapshot else None,
                      order=" ".join(row["order"]))
        for arm, v in row["results"].items():
            result[arm] = dict(proof=v["status"] == "PROVEN", valid=v["status"] in ("PROVEN", "TIME_LIMIT"),
                               status=v["status"], wall=v["charged_seconds"], cap=v["cap_seconds"],
                               nodes=v.get("nodes"), objective=v.get("UB"), initial_ub=v.get("initial_UB"),
                               initial_lb=v.get("initial_LB"), native=v.get("wall_seconds"), feature=v.get("feature_seconds"),
                               inference=v.get("inference_seconds"), load=v.get("model_load_setup_seconds"),
                               decisions=v.get("scored_decisions"), native_attested=v["native_attested"],
                               bound_evals=v.get("bound_evals"), mst_evals=v.get("mst_evals"),
                               branching_decisions=v.get("branching_decisions"),
                               trace=json_compact(v.get("incumbent_progression")))
            if arm in ("pi", "mlp", "pe") and v["native_attested"]:
                assert v["snapshot_sha256"] == result["snapshot"]
        loaded.append(result)
    return loaded

def json_compact(value):
    import json
    return json.dumps(value, separators=(",", ":")) if value is not None else None

def flatten(row):
    merged = {}
    for key, value in row.items():
        if isinstance(value, dict):
            merged.update({key + "_" + k: v for k, v in value.items()})
        else:
            merged[key] = value
    return merged

def charge(arm):
    return arm["wall"] if arm["proof"] else max(arm["cap"], arm["wall"])

def preference(a, b, material=False):
    if not (a and b and a["valid"] and b["valid"]):
        return "missing"
    if a["proof"] != b["proof"]:
        return "first" if a["proof"] else "second"
    if not a["proof"]:
        return "censored"
    diff = a["wall"] - b["wall"]
    if diff == 0 or material and (abs(diff) < .05 or abs(diff) < .1 * max(a["wall"], b["wall"])):
        return "tie"
    return "first" if diff < 0 else "second"

def saving(a, b):
    if preference(a, b) in ("missing", "censored"):
        return None
    return charge(a) - charge(b)

def ci(values, statistic=mean):
    if len(values) < 2:
        return None, None
    rng = random.Random(42)
    boot = sorted(statistic(rng.choices(values, k=len(values))) for _ in range(3000))
    return boot[75], boot[2924]

def q1(history):
    for row in history:
        a, b = row.get("standalone_pi"), row.get("standalone_mlp")
        row["standalone_saving_s"] = saving(a, b)
        row["standalone_relative_saving"] = (row["standalone_saving_s"] / charge(a)
                                              if row["standalone_saving_s"] is not None else None)
        row["standalone_outcome"] = preference(b, a)
        row["standalone_material_outcome"] = preference(b, a, True)
    table = []
    e11 = [r for r in history if r["cohort"] == "frozen_e11"]
    for group, items in groups(e11, lambda r: r["historical_published_cbb"]["route"]):
        savings = [r["standalone_saving_s"] for r in items]
        pe_cmp = [(r["standalone_pe"], r["standalone_mlp"]) for r in items]
        table.append(dict(route=group, n=len(items),
            wins=sum(r["standalone_outcome"] == "first" for r in items),
            material_wins=sum(r["standalone_material_outcome"] == "first" for r in items),
            regressions=sum(r["standalone_outcome"] == "second" for r in items),
            material_regressions=sum(r["standalone_material_outcome"] == "second" for r in items),
            gross=sum(max(s, 0) for s in savings), regression=sum(max(-s, 0) for s in savings),
            net=sum(savings), pe_wins=sum(preference(a, b) == "first" for a, b in pe_cmp),
            pe_material_wins=sum(preference(a, b, True) == "first" for a, b in pe_cmp),
            pe_material_wins_on_pi_standalone_winners=sum(preference(r["standalone_pe"], r["standalone_mlp"], True) == "first"
                for r in items if r["standalone_outcome"] == "first"),
            pe_mlp_geomean_speedup=math.exp(mean(math.log(b["wall"] / a["wall"]) for a, b in pe_cmp))))
    save("joined_originals", [flatten(r) for r in history])
    save("standalone_destinations", table)
    save("frozen_15_jobs", [flatten(r) for r in e11 if r["n"] == 15])
    save("top_standalone_improvements", [flatten(r) for r in sorted(e11, key=lambda r: -r["standalone_saving_s"])[:12]])
    return e11, table

def groups(rows, key):
    result = defaultdict(list)
    for r in rows:
        result[key(r)].append(r)
    return sorted(result.items())

def final(arm):
    return dict(arm, wall=arm["final"], cap=arm["cap"] - arm["prep"])

def transfer(history, matched):
    datasets = defaultdict(list)
    for row in history:
        a = row.get("historical_published_cbb")
        if a and a["route"] == "PI" and row.get("standalone_mlp"):
            b = row["historical_learned_cbb"]
            datasets["historical_frozen_e11"].append((row, row["standalone_pi"], row["standalone_mlp"], final(a), final(b)))
    for row in matched:
        if row["route"] == "PI" and "standalone_pi" in row:
            datasets["matched_" + row["cohort"]].append((row, *(row[a] for a in ("standalone_pi", "standalone_mlp", "pi", "mlp"))))
    points = []
    for cohort, pairs in datasets.items():
        for r, a, b, c, d in pairs:
            joint = all(x["proof"] for x in (a, b, c, d))
            nodes = lambda x, y: 1 - y["nodes"] / x["nodes"] if x["nodes"] and y["nodes"] is not None else None
            overhead = sum(d[k] or 0 for k in ("feature", "inference", "load"))
            points.append(dict(id=r["id"], dataset=cohort, family=r["family"], n=r["n"],
                standalone=preference(b, a), post=preference(d, c),
                standalone_material=preference(b, a, True), post_material=preference(d, c, True),
                standalone_time_ratio=a["wall"] / b["wall"] if a["proof"] and b["proof"] else None,
                post_time_ratio=c["wall"] / d["wall"] if c["proof"] and d["proof"] else None,
                standalone_node_reduction=nodes(a, b) if a["proof"] and b["proof"] else None,
                post_node_reduction=nodes(c, d) if c["proof"] and d["proof"] else None,
                post_charge_saving=saving(c, d), standalone_charge_saving=saving(a, b),
                pub_standalone_nodes=a["nodes"], pub_post_nodes=c["nodes"], pub_post_wall=c["wall"],
                learned_standalone_nodes=b["nodes"], learned_post_nodes=d["nodes"], pub_post_native=c["native"],
                initial_ub=a["initial_ub"], post_ub=c["initial_ub"], post_lb=c["initial_lb"],
                incumbent_gain=a["initial_ub"] - c["initial_ub"] if None not in (a["initial_ub"], c["initial_ub"]) else None,
                certified_gap=c["initial_ub"] - c["initial_lb"] if None not in (c["initial_ub"], c["initial_lb"]) else None,
                learned_post_wall=d["wall"], learned_post_native=d["native"],
                feature=d["feature"], inference=d["inference"], load=d["load"],
                overhead_fraction=overhead / d["wall"] if d["load"] is not None else None,
                non_model_wall_residual=d["wall"] - overhead if d["load"] is not None else None,
                joint=joint))
    save("transfer_instances", points)
    transitions = []
    summaries = []
    for dataset, sample in groups(points, lambda r: r["dataset"]):
        for material in ("", "_material"):
            for (standalone, post), rows in groups(sample, lambda r: (r["standalone"+material], r["post"+material])):
                transitions.append(dict(dataset=dataset, material=bool(material), standalone=standalone, post=post, n=len(rows)))
        dimensions = (
            ("all", lambda r: "all"),
            ("family", lambda r: r["family"]),
            ("size", lambda r: r["n"]),
            ("incumbent_gain", lambda r: str(r["incumbent_gain"])),
            ("certified_gap", lambda r: str(r["certified_gap"])),
            ("final_difficulty", lambda r: "under_0.1s" if r["pub_post_wall"] < .1 else "0.1_to_1s" if r["pub_post_wall"] < 1 else "1s_or_more"),
        )
        for dimension, group_key in dimensions:
            for group, samples in groups(sample, group_key):
                jointly = [r for r in samples if r["joint"]]
                time = [(math.log(r["standalone_time_ratio"]), math.log(r["post_time_ratio"])) for r in jointly]
                nodes = [(r["standalone_node_reduction"], r["post_node_reduction"]) for r in jointly
                         if r["standalone_node_reduction"] is not None and r["post_node_reduction"] is not None]
                def corr(pairs):
                    try:
                        return correlation(*zip(*pairs)) if len(pairs) > 2 else math.nan
                    except ValueError:
                        return math.nan
                def safe_corr(pairs):
                    value = corr(pairs)
                    return value if math.isfinite(value) else None
                def corr_interval(pairs):
                    if len(pairs) < 5:
                        return None, None
                    return ci(pairs, lambda sample: safe_corr(sample) or 0)
                diffs = [r["post_charge_saving"] for r in samples if r["post_charge_saving"] is not None]
                overhead_rows = [r for r in samples if r["overhead_fraction"] is not None]
                proven_nodes = [r for r in jointly if r["pub_standalone_nodes"] and r["pub_post_nodes"] is not None]
                time_interval = corr_interval(time)
                node_interval = corr_interval(nodes)
                delta_interval = ci(diffs)
                summaries.append(dict(dataset=dataset, dimension=dimension, group=group, n=len(samples),
                    joint=len(jointly), post_wins=sum(r["post"] == "first" for r in samples),
                    speedup_correlation=safe_corr(time), time_ci_low=time_interval[0], time_ci_high=time_interval[1],
                    node_pairs=len(nodes), node_correlation=safe_corr(nodes),
                    node_ci_low=node_interval[0], node_ci_high=node_interval[1],
                    standalone_geomean=math.exp(mean(x[0] for x in time)) if time else None,
                    post_geomean=math.exp(mean(x[1] for x in time)) if time else None,
                    standalone_node_count=sum(r["pub_standalone_nodes"] for r in proven_nodes),
                    post_node_count=sum(r["pub_post_nodes"] for r in proven_nodes),
                    post_savings=sum(diffs), post_mean_ci_low=delta_interval[0], post_mean_ci_high=delta_interval[1],
                    overhead_n=len(overhead_rows), median_overhead_fraction=median(r["overhead_fraction"] for r in overhead_rows) if overhead_rows else None,
                    **{k:sum(r[k] or 0 for r in overhead_rows) for k in ("feature", "inference", "load", "non_model_wall_residual")}))
    save("transfer_transitions", transitions)
    save("transfer_subgroups", summaries)
    return points, transitions, summaries

def winner(a, b, key_a, key_b, material=False):
    return {"first": key_a, "second": key_b, "censored": "censored", "tie": "tie",
            "missing": "missing"}[preference(a, b, material)]

def oracle(row, order):
    best = order[0]
    for arm in order[1:]:
        if preference(row[arm], row[best]) == "first":
            best = arm
    return best

def summary(rows, select):
    selected = [r[select(r)] for r in rows]
    elapsed = sum(a["wall"] for a in selected)
    charged = sum(charge(a) for a in selected)
    return dict(n=len(rows), proofs=sum(a["proof"] for a in selected),
                elapsed=elapsed, charged=charged, end_to_end=charged + sum(r["prep"] for r in rows))

def routing(matched, development):
    def eligible(rows):
        return [r for r in rows if all(a in r for a in ("pi", "mlp", "pe"))]
    dev = eligible(development)
    def fixed(delta, arm):
        return lambda r: "pe" if r["gap"] <= delta else arm
    deltas = sorted({4, *(r["gap"] for r in eligible(matched) + dev),
                     *(r["gap"] - 1 for r in eligible(matched) + dev)})
    delta = None
    development_manifest = OUT / "development/manifest.json"
    if dev and development_manifest.exists() and len(development) == len(read(development_manifest)["originals"]):
        candidates = sorted({4, min(r["gap"] for r in dev) - 1, *(r["gap"] for r in dev)})
        def dev_score(d):
            choose = fixed(d, "mlp")
            arms = [r[choose(r)] for r in dev]
            return -sum(a["proof"] for a in arms), sum(a["wall"] if a["proof"] else a["cap"] for a in arms), abs(d-4), d
        delta = min(candidates, key=dev_score)
    triad = []
    for row in eligible(matched) + dev:
        a, b, p = [row[arm] for arm in ("pi", "mlp", "pe")]
        route = row["route"].lower()
        rule = "mlp" if route == "pi" else route
        triad.append(dict(**row,
            pub_preference=winner(a, p, "pi", "pe"),
            learned_preference=winner(b, p, "pi", "pe"),
            pub_preference_material=winner(a, p, "pi", "pe", True),
            learned_preference_material=winner(b, p, "pi", "pe", True),
            published_oracle=oracle(row, [route, "pe" if route == "pi" else "pi"]),
            learned_oracle=oracle(row, [rule, "pe" if rule == "mlp" else "mlp"]),
            full_oracle=oracle(row, [rule, "pi", "pe" if rule == "mlp" else "mlp"])))
    save("matched_all_originals", [flatten(r) for r in matched + development])
    save("matched_three_way", [flatten(r) for r in triad])
    selected = []
    preferences = []
    threshold = []
    strata = []
    for cohort, items in groups(triad, lambda r: r["cohort"]):
        for material in ("", "_material"):
            for (old, new), segment in groups(items, lambda r: (r["pub_preference"+material], r["learned_preference"+material])):
                preferences.append(dict(cohort=cohort, material=bool(material), before=old, after=new, n=len(segment)))
        policies = [
            ("published_threshold", fixed(4, "pi")),
            ("learned_pi_at_4", fixed(4, "mlp")),
            ("oracle_published_pi_pe", lambda r: r["published_oracle"]),
            ("oracle_learned_pi_pe", lambda r: r["learned_oracle"]),
            ("oracle_all", lambda r: r["full_oracle"]),
        ]
        if delta is not None:
            policies.insert(2, (f"learned_pi_at_dev_{delta}", fixed(delta, "mlp")))
        baseline = summary(items, fixed(4, "pi"))
        learned_baseline = summary(items, fixed(4, "mlp"))
        for policy, selector in policies:
            values = summary(items, selector)
            differences = [saving(r[fixed(4, "pi")(r)], r[selector(r)]) for r in items]
            intervals = ci([0 if s is None else s for s in differences])
            changes = [saving(r[fixed(4, "mlp")(r)], r[selector(r)]) for r in items]
            learned_intervals = ci([0 if s is None else s for s in changes])
            preprocessing_only = [r for r in matched + development if r["cohort"] == cohort and r["route"] == "PREPROCESS"]
            prep_charge = sum(max(r["prep"], 60) if r["prep_status"] == "TIME_LIMIT" else r["prep"]
                              for r in preprocessing_only)
            selected.append(dict(cohort=cohort, policy=policy, **values, proof_delta=values["proofs"]-baseline["proofs"],
                charged_savings=baseline["charged"]-values["charged"], paired_mean_ci_low=intervals[0],
                paired_mean_ci_high=intervals[1], switches=sum(selector(r) != fixed(4, "pi")(r) for r in items),
                total_originals=len(items)+len(preprocessing_only),
                total_proofs=values["proofs"]+sum(r["prep_status"]=="PREPROCESS_PROVEN" for r in preprocessing_only),
                total_end_to_end=values["end_to_end"]+prep_charge,
                savings_vs_learned_threshold_4=learned_baseline["charged"]-values["charged"],
                proofs_vs_learned_threshold_4=values["proofs"]-learned_baseline["proofs"],
                vs_learned_paired_mean_ci_low=learned_intervals[0], vs_learned_paired_mean_ci_high=learned_intervals[1]))
        for d in deltas:
            values = summary(items, fixed(d, "mlp"))
            threshold.append(dict(cohort=cohort, delta=d, dev_selected=d == delta, **values,
                                  learned_pi_routes=sum(r["gap"] > d for r in items)))
        dimensions = (("overall", lambda r: "all"), ("gap", lambda r: r["gap"]),
                      ("route", lambda r: r["route"]), ("size", lambda r: r["n"]), ("family", lambda r: r["family"]))
        for dimension, key in dimensions:
            for group, chunk in groups(items, key):
                for arm in ("pi", "mlp", "pe"):
                    arm_summary = summary(chunk, lambda r: arm)
                    fixed_alt = "mlp" if arm == "pe" else "pe"
                    outcomes = Counter(preference(r[arm], r[fixed_alt]) for r in chunk)
                    material = Counter(preference(r[arm], r[fixed_alt], True) for r in chunk)
                    joint = [r for r in chunk if r[arm]["proof"] and r[fixed_alt]["proof"]]
                    diffs = [saving(r[fixed_alt], r[arm]) for r in chunk]
                    strata.append(dict(cohort=cohort, dimension=dimension, group=group, arm=arm, **arm_summary,
                        comparison_arm=fixed_alt, wins=outcomes["first"], losses=outcomes["second"],
                        double_timeouts=outcomes["censored"], material_wins=material["first"], material_losses=material["second"],
                        joint=len(joint), comparative_net_saving=sum(d for d in diffs if d is not None),
                        geomean_vs_comparison=math.exp(mean(math.log(r[fixed_alt]["wall"]/r[arm]["wall"]) for r in joint)) if joint else None))
    save("routing_policies", selected)
    save("solver_preference_transitions", preferences)
    save("threshold_sensitivity", threshold)
    save("routing_subgroups", strata)
    return triad, selected, threshold, delta

def scatter(points, x, y, filename, title, xlabel, ylabel, log=False):
    wanted = [r for r in points if r[x] is not None and r[y] is not None]
    if not wanted:
        return
    transform = math.log2 if log else lambda v: v
    xs = [transform(r[x]) for r in wanted]
    ys = [transform(r[y]) for r in wanted]
    low, high = min(xs + ys + [0]), max(xs + ys + [0])
    margin = .08 * (high - low) or .1
    low, high = low - margin, high + margin
    width, height = 760, 660
    left, top, span = 98, 99, 475
    xpos = lambda a: left + span * (a-low)/(high-low)
    ypos = lambda a: top + span * (1-(a-low)/(high-low))
    txt = lambda x, y, value, extra="": f'<text x="{x}" y="{y}" {extra}>{escape(str(value))}</text>'
    line = lambda x1,y1,x2,y2,style: f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" {style}/>'
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img">',
           f'<title>{escape(title)}</title>', '<rect width="100%" height="100%" fill="#ffffff"/>',
           '<g font-family="Arial, sans-serif" fill="#17243a" font-size="14">',
           txt(left, 39, title, 'font-size="24" font-weight="bold"'),
           txt(left, 66, f"{len(wanted)} jointly proven observations across the shown series"),
           f'<rect x="{left}" y="{top}" width="{span}" height="{span}" fill="#fafbfd" stroke="#a4aebc"/>']
    for i in range(6):
        tick = low + i*(high-low)/5
        label = f"{2**tick:.2g}×" if log else f"{tick:.1%}"
        svg += [line(xpos(tick),top,xpos(tick),top+span,'stroke="#e3e8ef"'),
                line(left,ypos(tick),left+span,ypos(tick),'stroke="#e3e8ef"'),
                txt(xpos(tick),top+span+22,label,'text-anchor="middle"'),
                txt(left-8,ypos(tick)+5,label,'text-anchor="end"')]
    svg.extend([line(left,top+span,left+span,top,'stroke="#8c9ab0" stroke-dasharray="3 5"'),
                line(xpos(0),top,xpos(0),top+span,'stroke="#69829a" stroke-dasharray="5 5"'),
                line(left,ypos(0),left+span,ypos(0),'stroke="#69829a" stroke-dasharray="5 5"')])
    colors = {"historical_frozen_e11":"#2864ac", "matched_frozen_e11":"#c14a36", "matched_cross_size":"#28846a"}
    labels = {"historical_frozen_e11":"Archived E11", "matched_frozen_e11":"Matched E11", "matched_cross_size":"Matched cross-size"}
    for r, a, b in zip(wanted, xs, ys):
        color = colors[r["dataset"]]
        tooltip = escape(f'{r["id"]} · {r["dataset"]} · {r[x]:.3g}, {r[y]:.3g}')
        svg.append(f'<circle cx="{xpos(a):.2f}" cy="{ypos(b):.2f}" r="5" fill="{color}" fill-opacity=".62"><title>{tooltip}</title></circle>')
    for i, series in enumerate(sorted({r["dataset"] for r in wanted})):
        svg += [f'<circle cx="595" cy="{123+25*i}" r="5" fill="{colors[series]}"/>', txt(606,128+25*i,labels[series])]
    svg += [txt(left+span/2,626,xlabel,'text-anchor="middle"'),
            txt(22,top+span/2,ylabel,f'text-anchor="middle" transform="rotate(-90 22 {top+span/2})"'), '</g></svg>']
    (FIG / filename).write_text("\n".join(svg), encoding="utf-8")
