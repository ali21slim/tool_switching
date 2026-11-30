"""Compare published C-B&B with learned PI and the original PE."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import random

import run_cbb_students as study
from run_ssp_students import OUTPUTS, PI, ROOT, load_pi, read, require, sha, students

OUT = ROOT / "router/results/cbb_pi_only_v1"
HISTORICAL = study.OUT
FRESH_CAP = 30.
SIZES = (10, 15, 20, 25)
PER_SIZE = 4


def past_winners(model, old_manifest):
    data = OUTPUTS["pi"]
    path = data / "solver_results.csv"
    bench = read(data / "solver_benchmark_manifest.json")
    require(bench["model_sha256"][model["method"]] == model["sha256"] ==
            old_manifest["models"]["PI"]["sha256"], "Standalone and C-B&B PI models differ")
    rows = defaultdict(dict)
    for row in students.read_csv(path):
        if row["round"] == "1":
            rows[row["original_instance_id"]][row["method"]] = row
    require(set(rows) == set(bench["original_instances"]), "Standalone PI benchmark is incomplete")
    old = {p["instance_id"]: i for i, p in enumerate(old_manifest["cohort"])}
    winners = []
    for name, methods in sorted(rows.items()):
        base, learned = methods["pi"], methods[model["method"]]
        base_s, learned_s = (float(r["wall_seconds"]) for r in (base, learned))
        if students.is_solved(learned) and (not students.is_solved(base) or learned_s < base_s):
            source = HISTORICAL / "pairs" / f"{old[name]:03d}.json"
            winners.append(dict(instance_id=name, canonical_sha256=learned["normalized_sha256"],
                cohort="standalone_pi_winners", prior_pair=source.relative_to(ROOT).as_posix(),
                prior_pair_sha256=sha(source), standalone_pi_seconds=base_s,
                standalone_learned_seconds=learned_s,
                material_win=(not students.is_solved(base) or
                              base_s - learned_s >= .05 and learned_s <= .9 * base_s)))
    return winners


def fresh_originals(old_manifest):
    """Freeze a family-balanced holdout without using exact-solver outcomes."""
    catalog = students.catalog_instances()
    _, frozen = students.assignment_index(students.E11 / "split_assignments.csv")
    enrollment = read(PI / "results_1/pi_depth1_dataset_v1/online/balanced_15h_v1/parent_eligibility.json")
    splits, meta = load_pi()
    require(meta["union_sha256"] == read(OUTPUTS["pi"] / "data_manifest.json")["union_sha256"],
            "Expanded PI training union differs from the fitted model")
    used_pi = {s.instance for rows in splits.values() for s in rows}
    enrolled = enrollment["original_train"] + enrollment["train_extension"]
    blocked = set(frozen) | {p["instance_id"] for p in old_manifest["cohort"]} | used_pi
    pe_fingerprints = set(read(OUTPUTS["pe"] / "data_manifest.json")["internal_partitions"])
    pi_fingerprints = {p["input_fingerprint"] for p in enrolled if p["parent_id"] in used_pi}
    blocked_sha = {catalog[name][k] for name in blocked if name in catalog
                   for k in ("canonical_sha256", "raw_sha256")}
    buckets = defaultdict(lambda: defaultdict(list))
    for name, parent in sorted(catalog.items()):
        n = int(parent["n_jobs"])
        if (n not in SIZES or name in blocked or parent["canonical_sha256"] in blocked_sha
                or parent["raw_sha256"] in blocked_sha):
            continue
        path = PI / parent["normalized_path"]
        dimensions = students.a1.requirements(path)
        instance = study.cbb.identity(dict(zip(("n", "m", "c", "requirements"), dimensions),
                                           parent_id=name, family=parent["family"]))
        if instance["fingerprint"] in pe_fingerprints | pi_fingerprints:
            continue
        buckets[n][parent["family"]].append(dict(parent, instance=instance, cohort="fresh_holdout"))
    rng = random.Random(students.SEED)
    all_selected = []
    blocked_fingerprints = set()
    for n in SIZES:
        selected = []
        families = sorted(buckets[n])
        for family in families:
            rng.shuffle(buckets[n][family])
        while families and len(selected) < PER_SIZE:
            next_round = []
            for family in families:
                options = buckets[n][family]
                while options and (options[-1]["instance"]["fingerprint"] in blocked_fingerprints
                                   or options[-1]["raw_sha256"] in blocked_sha):
                    options.pop()
                if options:
                    item = options.pop()
                    selected.append(item)
                    blocked_fingerprints.add(item["instance"]["fingerprint"])
                    blocked_sha.add(item["raw_sha256"])
                    if len(selected) == PER_SIZE:
                        break
                if options:
                    next_round.append(family)
            families = next_round
        require(len(selected) == PER_SIZE, f"Insufficient independent holdouts with {n} jobs")
        all_selected.extend(selected)
    require(all(sha(PI / p["normalized_path"]) == p["canonical_sha256"] for p in all_selected),
            "A selected holdout differs from the catalog")
    return all_selected


def retrospective(entry, model):
    path = ROOT / entry["prior_pair"]
    require(sha(path) == entry["prior_pair_sha256"], "Saved C-B&B pair changed")
    pair = read(path)
    by_arm = {r["method"]: r for r in pair["rows"]}
    base, learned = (by_arm[arm] for arm in study.ARMS)
    route = base["route"]
    require(base["original_instance_id"] == learned["original_instance_id"] == entry["instance_id"]
            and base["normalized_sha256"] == learned["normalized_sha256"] == entry["canonical_sha256"]
            and route == learned["route"], "Historical comparison identity mismatch")
    if route == "PI":
        require(base["snapshot_sha256"] == learned["snapshot_sha256"] == pair["snapshot"]["sha256"]
                and learned["policy"] == model["method"], "Saved PI comparison conditions differ")
    else:
        learned = dict(base, method=study.ARMS[1])
    pair["rows"] = [base, learned]
    return pair


def add_pi_controls(model, old_manifest, winners):
    winner_ids = {entry["instance_id"] for entry in winners}
    entries = []
    for index, parent in enumerate(old_manifest["cohort"]):
        if parent["cohort"] != "frozen_e11" or parent["instance_id"] in winner_ids:
            continue
        source = HISTORICAL / "pairs" / f"{index:03d}.json"
        if read(source)["rows"][0]["route"] == "PI":
            entries.append(dict(parent, cohort="other_frozen_pi_routes",
                                prior_pair=source.relative_to(ROOT).as_posix(), prior_pair_sha256=sha(source)))
    manifest = dict(rule="All remaining frozen E11 cases routed to PI in saved C-B&B preprocessing",
                    original_manifest_sha256=sha(OUT / "benchmark_manifest.json"), cohort=entries)
    path = OUT / "pi_route_control_manifest.json"
    if path.exists():
        require(read(path) == manifest, "Frozen PI-route control has changed")
    else:
        students.save(path, manifest)
    journal = OUT / "pi_route_control_pairs"
    journal.mkdir(exist_ok=True)
    for index, entry in enumerate(entries):
        result = retrospective(entry, model)
        for row in result["rows"]:
            row.update(cohort=entry["cohort"], measurement="reused", shared_execution=False,
                       material_win=None, standalone_pi_seconds=None, standalone_learned_seconds=None)
        students.save(journal / f"{index:03d}.json", result)


def run():
    students.a1.tools_env()
    worker = study.cbb.worker_at(ROOT / "_student_build/router")
    old_path = HISTORICAL / "benchmark_manifest.json"
    old = read(old_path)
    config = study.cbb.source_config(study.cbb.PAPER_T_MAX)
    memory = old["memory_limit_bytes"]
    require(sha(worker) == old["worker_sha256"] and config == old["preprocessing"]
            and study.cbb.targeted.memory_limit() >= memory, "Cannot reproduce the saved C-B&B configuration")
    model = study.select_models()["PI"]
    winners = past_winners(model, old)
    fresh = fresh_originals(old)
    entries = winners + [{k: p[k] for k in ("instance_id", "canonical_sha256", "cohort")} for p in fresh]
    frozen = dict(cohort=entries, previous_cbb_manifest_sha256=sha(old_path),
                  standalone_benchmark_sha256=sha(OUTPUTS["pi"] / "solver_results.csv"),
                  model=dict(model, path=model["path"].relative_to(ROOT).as_posix()),
                  worker_sha256=sha(worker), holdout_seed=students.SEED, holdouts_per_size=PER_SIZE,
                  preprocessing=config, memory_limit_bytes=memory, fresh_preprocess_cap=FRESH_CAP,
                  fresh_final_cap=FRESH_CAP, historical_final_cap=old["final_cap_seconds"])
    OUT.mkdir(parents=True, exist_ok=True)
    ledger = OUT / "benchmark_manifest.json"
    if ledger.exists():
        require(read(ledger) == frozen, "Frozen comparison cannot be resumed with changed inputs")
    else:
        students.save(ledger, frozen)
    journal = OUT / "pairs"
    journal.mkdir(exist_ok=True)
    for index, entry in enumerate(entries):
        path = journal / f"{index:03d}.json"
        if path.exists():
            continue
        historical = index < len(winners)
        result = (retrospective(entry, model) if historical else
                  study.measure(worker, fresh[index - len(winners)], config, {"PI": model},
                                index - len(winners), memory, preprocess_cap=FRESH_CAP,
                                final_cap=FRESH_CAP, shared_routes=("PE",)))
        for row in result["rows"]:
            row.update(cohort=entry["cohort"], measurement="reused" if historical else "fresh",
                       shared_execution=row["route"] != "PI", material_win=entry.get("material_win"),
                       standalone_pi_seconds=entry.get("standalone_pi_seconds"),
                       standalone_learned_seconds=entry.get("standalone_learned_seconds"))
        students.save(path, result)
        if not historical:
            print(f"Fresh holdouts completed: {index - len(winners) + 1}/{len(fresh)}", flush=True)
    add_pi_controls(model, old, winners)
    report()


def report():
    manifest = read(OUT / "benchmark_manifest.json")
    sources = [(OUT / "pairs", manifest["cohort"])]
    controls = OUT / "pi_route_control_manifest.json"
    if controls.exists():
        control = read(controls)
        require(control["original_manifest_sha256"] == sha(OUT / "benchmark_manifest.json"),
                "Control manifest does not match the main comparison")
        sources.append((OUT / "pi_route_control_pairs", control["cohort"]))
    rows = []
    for directory, entries in sources:
        for i, entry in enumerate(entries):
            path = directory / f"{i:03d}.json"
            pair = read(path)["rows"]
            require(len(pair) == 2 and {r["method"] for r in pair} == set(study.ARMS)
                    and all(r["original_instance_id"] == entry["instance_id"]
                            and r["normalized_sha256"] == entry["canonical_sha256"]
                            and r["cohort"] == entry["cohort"] for r in pair)
                    and pair[0]["route"] == pair[1]["route"], "Invalid comparison pair")
            for row in pair:
                row.pop("exact", None)
            rows.extend(pair)
    require(len({r["normalized_sha256"] for r in rows}) * 2 == len(rows), "Cohorts overlap")
    students.csv_save(OUT / "solver_results.csv", rows)
    fields = ("feature_seconds", "inference_seconds", "model_load_setup_seconds")
    rows = [dict(r, **{k: r.get(k) for k in fields}, nodes=r.get("nodes") or 0) for r in rows]
    lines = ["# C-B&B with learned PI and published PE", "",
             f"Completed **{len(rows)//2}** paired originals. Both arms use the same published preprocessing "
             "and routing threshold. Only the final PI branch rule changes. The learned arm uses the "
             f"expanded PI **{manifest['model']['method'].upper()}**. PE routes and preprocessing proofs "
             "share one observed execution across the two arms.", "",
             "The main cohort contains all frozen E11 originals on which learned standalone PI proved "
             "optimality and beat published PI in proof status or measured first-round wall time. "
             "This deliberately favors standalone wins. The C-B&B measurements reuse the saved paired "
             "arms on PI routes, where the earlier learned arm already used this exact PI model. On PE "
             "routes this analysis uses the published arm for both policies. The historical final cap "
             "was 60 seconds.", "",
             "The fresh holdout was selected without using solver outcomes, with seed 42 and family "
             "rotation at 10, 15, 20 and 25 jobs. It excludes all originals used for either set of models, the frozen "
             "E11 originals and the earlier cross-size cohort by original ID or content identity. Each "
             "fresh original was preprocessed once under a 30-second cap. PI arms were replayed with "
             "matched 30-second final caps and alternating order.", "",
             "The other frozen PI routes are all remaining E11 originals that reached final PI in the "
             "saved C-B&B benchmark. This comparison reuses their 60-second paired runs. "
             "[PI-route comparison cohort](pi_route_control_manifest.json)", ""]
    cohorts = [("Standalone PI winners", [r for r in rows if r["cohort"] == "standalone_pi_winners"]),
               ("Fresh holdout", [r for r in rows if r["cohort"] == "fresh_holdout"]),
               ("Other frozen E11 PI routes", [r for r in rows if r["cohort"] == "other_frozen_pi_routes"]),
               ("Material standalone PI winners", [r for r in rows if r["material_win"]])]
    for name, subset in cohorts:
        if not subset:
            continue
        routes = Counter(r["route"] for r in subset if r["method"] == study.ARMS[0])
        lines += [f"## {name}", "",
                  f"{len(subset)//2} originals, with {routes['PI']} PI routes, {routes['PE']} PE routes "
                  f"and {routes['PREPROCESS']} preprocessing-only outcomes.", "",
                  study.benchmark_table(students.paired_summary(subset, baseline=study.ARMS[0],
                                                               methods=study.ARMS[1:])), ""]
        pi_only = [dict(r, wall_seconds=r["final_seconds"],
                        solver_limit_seconds=r["solver_limit_seconds"] - r["preprocessing_seconds"])
                   for r in subset if r["route"] == "PI"]
        if pi_only:
            n, mean, interval, (published, learned) = study.paired_uncertainty(pi_only)
            lines += ["### PI final search", "",
                      study.benchmark_table(students.paired_summary(pi_only, baseline=study.ARMS[0],
                                                                   methods=study.ARMS[1:])), "",
                      f"Among {n} PI routes, exclusive proof counts were {published} for published PI "
                      f"and {learned} for learned PI. Learned PI used {students.fmt(abs(mean))} "
                      f"{'fewer' if mean >= 0 else 'more'} charged seconds per PI route on average."
                      + (f" The paired 95% bootstrap interval was [{students.fmt(interval[0])}, "
                         f"{students.fmt(interval[1])}] seconds." if interval else ""), ""]
    lines += ["The material-win subset requires at least 50 ms and 10% standalone savings, or a "
              "standalone proof advantage. Cohorts use different selection rules and caps. Read their "
              "results separately. [Per-original results](solver_results.csv) · [Frozen cohort and model](benchmark_manifest.json)",
              "", "Reproduce or resume from the repository root with `python -B scripts/run_cbb_pi_only.py benchmark` "
              "using the existing Release C-B&B worker and prior paired archive.", ""]
    (OUT / "REPORT.md").write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("benchmark", "report"))
    args = parser.parse_args()
    (run if args.phase == "benchmark" else report)()
