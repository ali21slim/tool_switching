"""Compare published and learned branching inside the same C-B&B pipeline."""
from __future__ import annotations

import argparse
from collections import Counter
import math
import random
import sys

from run_ssp_students import (METHODS, OUTPUTS, PI, ROOT, benchmark_table, frozen_test, read,
                              require, sha, students)

sys.path.insert(0, str(ROOT / "router"))
import run_cbb as cbb

OUT = ROOT / "router/results/cbb_students_v1"
PREPROCESS_CAP = 60.
FINAL_CAP = 60.
ARMS = ("published_cbb", "learned_cbb")
CROSS_SIZE = PI / "results/pi_depth1_cross_size_2h_v1"


def select_models():
    selected = {}
    for solver, methods in METHODS.items():
        out = OUTPUTS[solver]
        records = {m: read(out / f"training_{m}.json") for m in methods}
        # Freeze selection using offline validation alone, before opening solver test results.
        method = max(methods, key=lambda m: (
            records[m]["validation"]["gain_mean"],
            records[m]["validation"]["exact_minimum_hit_rate"],
            -methods.index(m)))
        path = out / "models" / f"{method}.sspmodel"
        expect = records[method]["portable_sha256"]
        require(sha(path) == expect, f"Invalid learned {solver.upper()} artifact")
        selected[solver.upper()] = dict(method=method, path=path, sha256=expect,
            validation_gain=records[method]["validation"]["gain_mean"],
            validation_exact_minimum=records[method]["validation"]["exact_minimum_hit_rate"])
    return selected


def cohort():
    catalog = students.catalog_instances()
    cross = students.read_csv(CROSS_SIZE / "cohort.csv") + students.read_csv(CROSS_SIZE / "cohort_extension.csv")
    cross_ids = [r["instance_id"] for r in cross]
    held = frozen_test()
    require(len(set(held + cross_ids)) == len(held) + len(cross_ids), "C-B&B evaluation IDs overlap")
    require(all(catalog[r["instance_id"]]["canonical_sha256"] == r["canonical_sha256"] for r in cross),
            "Cross-size cohort differs from frozen records")
    result = []
    for label, ids in (("frozen_e11", held), ("cross_size", cross_ids)):
        for name in ids:
            result.append(dict(catalog[name], cohort=label))
    keys = {r["instance_id"] for r in result}
    hashes = {r["canonical_sha256"] for r in result}
    require(len(hashes) == len(result), "Duplicate normalized original in C-B&B cohort")
    require(all(sha(PI / p["normalized_path"]) == p["canonical_sha256"] for p in result),
            "Evaluation instance bytes changed")
    pi_evidence = read(PI / "results_1/pi_depth1_dataset_v1/online/balanced_15h_v1/parent_eligibility.json")
    pe_partitions = read(OUTPUTS["pe"] / "data_manifest.json")["internal_partitions"]
    enrolled = pi_evidence["original_train"] + pi_evidence["train_extension"]
    require(not hashes & {r["parent_sha"] for r in enrolled}
            and not keys & {r["parent_id"] for r in enrolled}, "Evaluation overlaps expanded PI enrollment")
    for p in result:
        n, m, c, requirements = students.a1.requirements(PI / p["normalized_path"])
        p["instance"] = cbb.identity(dict(parent_id=p["instance_id"], family=p["family"],
                                             n=n, m=m, c=c, requirements=requirements))
        require(p["instance"]["fingerprint"] not in pe_partitions, "Evaluation overlaps PE enrollment")
    return result


def measure(worker, parent, config, selected, index, memory, *,
            preprocess_cap=PREPROCESS_CAP, final_cap=FINAL_CAP, shared_routes=()):
    instance = parent["instance"]
    with cbb.Budget(preprocess_cap + .1) as budget:
        snapshot, prep = cbb.prepare(worker, instance, budget, config, cap=preprocess_cap, memory_bytes=memory)
    order = ARMS if index % 2 == 0 else ARMS[::-1]
    rows = []
    if snapshot and snapshot["status"] == "ROUTE_ELIGIBLE":
        route = snapshot["baseline_route"]
        spent = snapshot["preprocessing_wall_seconds"]
        arms = ARMS[:1] if route in shared_routes else order
        for arm in arms:
            model = selected[route] if arm == "learned_cbb" else None
            with cbb.Budget(final_cap + .1) as budget:
                exact = cbb.run_exact_from_snapshot(worker, snapshot, route, final_cap, budget, instance,
                                                    config, memory_bytes=memory, student=model)
            require(exact["status"] in {"PROVEN", "TIME_LIMIT"} and exact["snapshot_sha256"] == snapshot["sha256"]
                    and exact["algorithm"] == route and exact["initial_witness"] == snapshot["witness"]
                    and exact["initial_LB"] == snapshot["LB"] and exact["initial_UB"] == snapshot["UB"],
                    f"C-B&B native state or execution mismatch for {parent['instance_id']}/{arm}: {exact}")
            proven = exact["status"] == "PROVEN"
            require(cbb.balanced.witness_objective(instance, exact["witness"]) == exact["UB"]
                    and snapshot["LB"] <= exact["valid_LB"] <= exact["UB"] <= snapshot["UB"]
                    and (not proven or exact["optimality_proven"] and
                         exact["optimal_objective"] == exact["UB"] == exact["valid_LB"])
                    and (not proven or model is None or exact["branching_policy"] == model["method"]),
                    f"Invalid C-B&B proof or witness for {parent['instance_id']}/{arm}")
            final = exact["end_to_end_wall_seconds"]
            rows.append(dict(method=arm, route=route, status=exact["status"], proven_optimal=proven,
                             termination_reason=exact["status"], objective=exact["UB"], nodes=exact.get("nodes"),
                             initial_objective=snapshot["UB"], initial_lower=snapshot["LB"],
                             snapshot_sha256=snapshot["sha256"], preprocessing_seconds=spent,
                             final_seconds=final, wall_seconds=spent + final,
                             solver_limit_seconds=spent + final_cap, policy=model["method"] if model else route,
                             feature_seconds=exact.get("feature_seconds"), inference_seconds=exact.get("inference_seconds"),
                             model_load_setup_seconds=exact.get("model_load_setup_seconds"),
                             scored_decisions=exact.get("scored_decisions"), exact=exact))
        if route in shared_routes:
            rows.append(dict(rows[0], method=ARMS[1]))
    else:
        status = snapshot["status"] if snapshot else prep["status"]
        spent = snapshot["preprocessing_wall_seconds"] if snapshot else prep["preprocessing_wall_seconds"]
        proven = status == "PREPROCESS_PROVEN"
        for arm in order:
            rows.append(dict(method=arm, route="PREPROCESS", status=status, proven_optimal=proven,
                             termination_reason=status, objective=snapshot["UB"] if proven else prep.get("UB"),
                             nodes=0 if proven else None, preprocessing_seconds=spent, final_seconds=0,
                             solver_limit_seconds=preprocess_cap, wall_seconds=spent))
    for row in rows:
        row.update(round=1, original_instance_id=parent["instance_id"], original_n=int(parent["n_jobs"]),
                   family=parent["family"], cohort=parent["cohort"], normalized_sha256=parent["canonical_sha256"])
    students.check_objectives([dict(row, initial_objective=row.get("initial_objective")) for row in rows])
    return dict(snapshot=snapshot, preprocessing=prep, rows=rows)


def benchmark():
    students.a1.tools_env()
    worker = cbb.worker_at(ROOT / "_student_build/router")
    selected = select_models()
    parents = cohort()
    config = cbb.source_config(cbb.PAPER_T_MAX)
    memory = cbb.targeted.memory_limit()
    OUT.mkdir(parents=True, exist_ok=True)
    ledger = OUT / "benchmark_manifest.json"
    manifest = dict(worker_sha256=sha(worker), preprocessing=config, memory_limit_bytes=memory,
        solver_threads=1, delta=cbb.PAPER_DELTA, preprocessing_cap_seconds=PREPROCESS_CAP,
        final_cap_seconds=FINAL_CAP, paired_order="Alternating published first and learned first",
        selection_rule="Highest mean validation gain, with exact-minimum agreement as tie-breaker",
        models={k: dict(v, path=v["path"].relative_to(ROOT).as_posix()) for k, v in selected.items()},
        cohort=[{k:p[k] for k in ("instance_id", "canonical_sha256", "cohort")} for p in parents])
    if ledger.exists():
        saved = read(ledger)
        memory = saved["memory_limit_bytes"]
        require(manifest["memory_limit_bytes"] >= memory, "Available memory below original benchmark allowance")
        require(dict(manifest, memory_limit_bytes=memory) == saved, "C-B&B benchmark configuration changed")
    else:
        students.save(ledger, manifest)
    journal = OUT / "pairs"
    journal.mkdir(exist_ok=True)
    for index, parent in enumerate(parents):
        path = journal / f"{index:03d}.json"
        if not path.exists():
            students.save(path, measure(worker, parent, config, selected, index, memory))
        if index == 0 or (index + 1) % 10 == 0 or index + 1 == len(parents):
            print(f"C-B&B pairs: {index + 1}/{len(parents)}", flush=True)
    report()


def paired_uncertainty(rows):
    """Bootstrap over independent originals, with censored runs charged at least their cap."""
    pairs = {}
    for row in rows:
        pairs.setdefault(row["original_instance_id"], {})[row["method"]] = row
    differences = []
    proof_advantage = [0, 0]
    for pair in pairs.values():
        base, learned = (pair[method] for method in ARMS)
        a, b = (row["wall_seconds"] if row["proven_optimal"] else
                max(row["wall_seconds"], row["solver_limit_seconds"]) for row in (base, learned))
        differences.append(a - b)
        if base["proven_optimal"] != learned["proven_optimal"]:
            proof_advantage[int(learned["proven_optimal"])] += 1
    interval = None
    if len(differences) >= 30:
        rng = random.Random(students.SEED)
        means = sorted(math.fsum(rng.choices(differences, k=len(differences))) / len(differences)
                       for _ in range(2000))
        interval = means[50], means[1949]
    return len(differences), math.fsum(differences) / len(differences), interval, proof_advantage


def report():
    manifest = read(OUT / "benchmark_manifest.json")
    rows = []
    for path in sorted((OUT / "pairs").glob("*.json")):
        pair = read(path)["rows"]
        expected = manifest["cohort"][int(path.stem)]
        require({r["method"] for r in pair} == set(ARMS) and len(pair) == 2 and all(
            r["original_instance_id"] == expected["instance_id"] and
            r["normalized_sha256"] == expected["canonical_sha256"] for r in pair),
            "Pair journal disagrees with the frozen C-B&B cohort")
        for row in pair:
            row.pop("exact", None)
        rows.extend(pair)
    require(rows, "No completed C-B&B pairs")
    students.csv_save(OUT / "solver_results.csv", rows)
    fields = ("feature_seconds", "inference_seconds", "model_load_setup_seconds")
    rows = [dict(row, **{k: row.get(k) for k in fields}, nodes=row.get("nodes") or 0)
            for row in rows]
    scope = len(manifest["cohort"])
    status = Counter((r["route"], r["status"]) for r in rows if r["method"] == ARMS[0])
    full = students.paired_summary(rows, baseline=ARMS[0], methods=(ARMS[1],))
    lines = ["# C-B&B with learned PI and PE branching", "",
             f"**{len(rows)//2}/{scope}** frozen pairs have completed.",
             f"Published C-B&B proved **{full[0]['solved']}** originals in "
             f"**{students.fmt(full[0]['charged_seconds'])}** charged seconds. Learned C-B&B proved "
             f"**{full[1]['solved']}** in **{students.fmt(full[1]['charged_seconds'])}** charged seconds.", "",
             "Both arms use the published preprocessing stages, independent enriched HGS, and the "
             "published solver-selection threshold. Each original is preprocessed once. Both arms receive "
             "the same certified lower bound and feasible incumbent, and the measured preprocessing time is "
             "charged once to each arm. Learned C-B&B replaces only branching in the selected final solver. "
             "Search bounds, dominance, and route choice are shared. Both students were trained on "
             "standalone trajectories with input-order initialization. This experiment evaluates their "
             "transfer to post-preprocessing incumbents.", "",
             f"The selected PI model is **{manifest['models']['PI']['method']}** and the selected PE model is "
             f"**{manifest['models']['PE']['method']}**, using the highest mean gain on their respective "
             "offline validation splits. Models were frozen before any C-B&B benchmark outcome was opened.", "",
             f"The experiment uses the original 100 frozen E11 test instances and the separate 14-instance "
             f"cross-size cohort. Preprocessing and final search each have a {PREPROCESS_CAP:g}-second cap. "
             "Pairs run sequentially, alternating arm order. This C-B&B implementation has documented "
             "conventions where the published algorithm leaves details open.", "",
             "## Full pipeline", "",
             benchmark_table(full), "",
             "Preprocessing proofs are shared by construction and add no evidence about learned branching.", "",
             students.markdown_table(["Route", "Published outcome", "Originals"],
                                     [(route, outcome, count) for (route, outcome), count in sorted(status.items())]), "",
             "## Full pipeline by cohort", ""]
    for group in ("frozen_e11", "cross_size"):
        cohort_rows = [row for row in rows if row["cohort"] == group]
        if cohort_rows:
            lines.extend([f"### {group}", "", benchmark_table(students.paired_summary(
                cohort_rows, baseline=ARMS[0], methods=(ARMS[1],))), ""])
            _, mean, interval, _ = paired_uncertainty(cohort_rows)
            if interval:
                lines.extend([f"Learned branching saved a mean of {students.fmt(mean)} charged seconds per original "
                              f"across this cohort. The paired 95% bootstrap interval was "
                              f"[{students.fmt(interval[0])}, {students.fmt(interval[1])}] seconds.", ""])
    lines.extend(["## Final search by route", ""])
    for label, selected in [("All routed originals", [r for r in rows if r["route"] in ("PI", "PE")]),
                             *[(f"Routed to {route}", [r for r in rows if r["route"] == route])
                               for route in ("PI", "PE")],
                             *[(group, [r for r in rows if r["cohort"] == group and r["route"] in ("PI", "PE")])
                               for group in ("frozen_e11", "cross_size")]]:
        if selected:
            final = [dict(r, wall_seconds=r["final_seconds"], solver_limit_seconds=FINAL_CAP) for r in selected]
            lines.extend([f"### {label}", "", benchmark_table(students.paired_summary(
                final, baseline=ARMS[0], methods=(ARMS[1],))), ""])
            n, difference, interval, proof_advantage = paired_uncertainty(final)
            lines.extend([f"Across {n} originals, published-only and learned-only proof counts were "
                          f"{proof_advantage[0]} and {proof_advantage[1]}. Mean charged seconds saved "
                          f"by learned branching per original were {students.fmt(difference)}."
                          + (f" The paired 95% bootstrap interval was [{students.fmt(interval[0])}, "
                             f"{students.fmt(interval[1])}] seconds." if interval else ""), ""])
    cross = {row["original_instance_id"]: {} for row in rows if row["cohort"] == "cross_size"}
    for row in rows:
        if row["original_instance_id"] in cross:
            cross[row["original_instance_id"]][row["method"]] = row
    if cross:
        lines += ["## Cross-size instance outcomes", "",
                  students.markdown_table(["Original", "Jobs", "Route", "Published outcome / wall s",
                                           "Learned outcome / wall s"],
                      [(name, pair[ARMS[0]]["original_n"], pair[ARMS[0]]["route"],
                        *(f"{pair[arm]['status']} / {students.fmt(pair[arm]['wall_seconds'])}" for arm in ARMS))
                       for name, pair in cross.items()]), ""]
    lines += ["Timeouts are charged the applicable cap or observed elapsed time, whichever is greater. "
              "Paired speedup is the geometric mean over joint proofs. Node ratios use joint proofs with "
              "nonzero published node counts. The 1 ms short stages and operating system timing can affect "
              "the absolute preprocessing outcomes. Both arms for each original start from one shared snapshot.", "",
              "[Solver results](solver_results.csv) · [Frozen experiment manifest](benchmark_manifest.json)", "",
              "Rerun or resume from the repository root with `python -B scripts/run_cbb_students.py benchmark` "
              "after building the Release `ssp_router` target under `_student_build/router`.", ""]
    (OUT / "REPORT.md").write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("benchmark", "report"))
    args = parser.parse_args()
    (benchmark if args.phase == "benchmark" else report)()
