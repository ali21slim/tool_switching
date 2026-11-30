"""Train and evaluate the expanded PI and audited PE Depth-1 students."""
from __future__ import annotations

import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
PI = ROOT / "PI-B&B"
PE = ROOT / "PE-B&B"
sys.path.insert(0, str(PI / "scripts"))
sys.path.insert(0, str(ROOT / ".student_deps"))
sys.dont_write_bytecode = True

import numpy as np
import run_pi_depth1_students_v1 as students

PI_BALANCED = PI / "results_1/pi_depth1_dataset_v1/online/balanced_15h_v1"
PE_AUDIT = PE / "results/pe_depth1_dataset_v1/e11_balanced_v1"
OUTPUTS = {"pi": PI / "results/pi_depth1_students_expanded_v1",
           "pe": PE / "results/pe_depth1_students_v1"}
METHODS = {"pi": ("xgboost", "mlp"), "pe": students.METHODS}
FOLDS = ("train", "validation", "test")
BUILD = ROOT / "_student_build/pe"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return students.a1.read(path)


def sha(path):
    return students.a1.sha(path)


def split_counts(splits):
    return {name: dict(states=len(rows), instances=len({s.instance for s in rows}))
            for name, rows in splits.items()}


def frozen_test():
    _, folds = students.assignment_index(students.E11 / "split_assignments.csv")
    return sorted(key for key, fold in folds.items() if fold == "test")


def pi_source_rows(source):
    rel = source["path"]
    files = [PI_BALANCED / rel] if rel == "completed_labels.jsonl" else [
        PI / p for p in source.get("parts", [rel])]
    remaining = source["committed_bytes"]
    digest = hashlib.sha256()
    wanted = set(source["state_sha256"])
    for path in files:
        with path.open("rb") as stream:
            while remaining:
                line = stream.readline(remaining)
                if not line:
                    break
                require(line.endswith(b"\n"), f"Commit cuts a PI record in {path}")
                remaining -= len(line)
                digest.update(line)
                row = json.loads(line)
                if row["state_sha256"] in wanted:
                    wanted.remove(row["state_sha256"])
                    yield row
    require(not remaining and not wanted and digest.hexdigest() == source["sha256_of_committed_prefix"],
            f"Expanded PI source does not match its pinned stream: {rel}")


def load_pi():
    start = time.perf_counter()
    original, meta = students.load_data()
    assignment, folds = students.assignment_index(students.E11 / "split_assignments.csv")
    manifest_path = PI_BALANCED / "training_union_manifest.json"
    union = read(manifest_path)
    require(union["feature_names"] == students.FEATURE_NAMES and not any(union["overlap"].values()),
            "Invalid expanded PI schema or holdout overlap")
    enrollment_path = PI_BALANCED / "parent_eligibility.json"
    enrollment = read(enrollment_path)
    approved = {row["parent_id"]: row for key in ("original_train", "train_extension")
                for row in enrollment[key]}
    reserved_ids = set(enrollment["blocked_original_ids"])
    reserved_fps = set(enrollment["blocked_fingerprints"])
    catalog = students.catalog_instances()
    blocked = {catalog[key]["canonical_sha256"] for key, fold in folds.items() if fold != "train"}
    train = []
    seen = set()
    for source in union["sources"]:
        for row in pi_source_rows(source):
            key = row["state_sha256"]
            instance = row["parent_id"]
            parent = catalog[instance]
            jobs = row["remaining"]
            require(key not in seen and instance in approved and instance not in reserved_ids
                    and approved[instance]["input_fingerprint"] not in reserved_fps
                    and folds.get(instance, "train") == "train"
                    and (key not in assignment or assignment[key]["split"] == "train")
                    and row["parent_sha"] == parent["canonical_sha256"] and row["parent_sha"] not in blocked,
                    f"Duplicate, unapproved or held-out PI state: {key}")
            require(row["incumbent_mode"] == "evolving" and row["source"] == "online_depth1_trajectory"
                    and row["status"] == "COMPLETE" and row["fallback"] is False
                    and row["feature_names"] == students.FEATURE_NAMES
                    and len(jobs) == row["remaining_n"] >= 2 and jobs == sorted(set(jobs))
                    and sorted(jobs + row["prefix"]) == list(range(row["original_n"]))
                    and row["PI_job"] in jobs and [item["job"] for item in row["Q1"]] == jobs,
                    f"Malformed complete PI state: {key}")
            matrix = np.asarray(row["features"], dtype=np.float64)
            costs = np.asarray([item["Q1"] for item in row["Q1"]], dtype=np.int64)
            identity = dict(n=row["original_n"], m=row["m"], c=row["c"], requirements=row["requirements"])
            require(key == students.state_key(identity, row) and np.isfinite(matrix).all()
                    and matrix.shape == (len(jobs), len(students.FEATURE_NAMES))
                    and costs.min() == row["Q1_min"] and costs.min() >= 0,
                    f"Invalid PI data for {key}")
            train.append(students.State(key, instance, row["family"], row["parent_sha"], row["prefix"],
                                        jobs, row["PI_job"], costs, matrix))
            seen.add(key)
    counts = union["expanded_train"]
    require((len(train), len({s.instance for s in train})) == (counts["states"], counts["original_ids"]),
            "Expanded PI training counts differ from manifest")
    splits = dict(original, train=train)
    return splits, dict(meta, split_counts=split_counts(splits), expanded_training=counts,
                        union_sha256=sha(manifest_path), enrollment_sha256=sha(enrollment_path),
                        data_preparation_seconds=time.perf_counter() - start)


def pe_partitions(index, catalog):
    groups = defaultdict(list)
    seen = set()
    for record in index:
        fingerprint = record["fingerprint"]
        if fingerprint not in seen:
            instance = catalog[record["original_instance_id"]]
            groups[instance["family"], int(instance["n_jobs"])].append(fingerprint)
            seen.add(fingerprint)
    rng = random.Random(students.SEED)
    folds = {}
    for key in sorted(groups):
        values = sorted(groups[key])
        rng.shuffle(values)
        held_out = max(1, round(.15 * len(values))) if len(values) >= 3 else 0
        for i, fingerprint in enumerate(values):
            folds[fingerprint] = "test" if i < held_out else "validation" if i < 2 * held_out else "train"
    return folds


def load_pe():
    start = time.perf_counter()
    path = PE_AUDIT / "training_union_manifest.json"
    union = read(path)
    require(union["status"] == "VERIFIED_TRAINING_ONLY" and not union["issues"],
            "PE training requires a verified audit union")
    features = [field[0] for field in union["feature_schema"]["features"]]
    catalog = students.catalog_instances()
    partitions = pe_partitions(union["records"], catalog)
    splits = {fold: [] for fold in FOLDS}
    locations = defaultdict(list)
    frozen_file = students.E11 / "split_assignments.csv"
    require(sha(frozen_file) == union["frozen_split"]["sha256"], "Frozen PE split evidence changed")
    _, frozen = students.assignment_index(frozen_file)
    blocked = {catalog[key]["canonical_sha256"] for key, fold in frozen.items() if fold != "train"}
    for record in union["records"]:
        require(record["split"] in {"train", "train_extension"}
                and frozen.get(record["original_instance_id"], "train") == "train",
                "Held-out PE original in training union")
        locations[record["file"]].append(record)
    file_hashes = {}
    for name, records in sorted(locations.items()):
        archive = ROOT / name
        expected = union["committed_files"][name]
        file_hashes[name] = sha(archive)
        require(file_hashes[name] == expected["sha256"], f"PE archive changed since audit: {name}")
        with archive.open("rb") as stream:
            end = 0
            for record in sorted(records, key=lambda item: item["start_byte"]):
                require(end <= record["start_byte"] < record["end_byte"] <= expected["committed_bytes"],
                        f"Invalid PE committed byte range: {name}")
                stream.seek(record["start_byte"])
                end = record["end_byte"]
                line = stream.read(end - record["start_byte"])
                row = json.loads(line)
                instance = record["original_instance_id"]
                parent = row["parent"]
                snapshot = row["snapshot"]
                remaining, candidates = snapshot["remaining"], row["candidates"]
                require(line.endswith(b"\n") and row["state_id"] == record["state_id"] and row["status"] == "COMPLETE"
                        and parent["original_instance_id"] == instance and parent["fingerprint"] == record["fingerprint"]
                        and parent["canonical_sha256"] == catalog[instance]["canonical_sha256"]
                        and parent["canonical_sha256"] not in blocked and [c["job"] for c in candidates] == remaining,
                        f"Invalid audited PE state: {record['state_id']}")
                costs = np.asarray([item["Q_PE"] for item in candidates], dtype=np.int64)
                matrix = np.asarray([item["features"] for item in candidates], dtype=np.float64)
                require(costs.min() >= 1 and remaining[0] == row["baseline_job"]
                        and matrix.shape == (len(remaining), len(features)) and np.isfinite(matrix).all(),
                        f"Invalid features or costs for {row['state_id']}")
                fold = partitions[record["fingerprint"]]
                state = students.State(row["state_id"], instance, parent["family"], parent["canonical_sha256"],
                                       snapshot["prefix"], remaining, row["baseline_job"], costs, matrix)
                splits[fold].append(state)
    require(len({s.key for rows in splits.values() for s in rows}) == len(union["records"]),
            "Duplicate PE replay state")
    return splits, dict(feature_names=features, split_counts=split_counts(splits), hashes=file_hashes,
                        audit_union_sha256=sha(path), frozen_split_sha256=sha(frozen_file),
                        internal_partitions=partitions, data_preparation_seconds=time.perf_counter() - start)


def native_pe(binary, instance, method, out, **request):
    payload = dict(instance=str(instance), branching_policy=method, **request)
    if method != "pe":
        payload["model_path"] = str(out / "models" / f"{method}.sspmodel")
    start = time.perf_counter()
    try:
        call = subprocess.run([str(binary)], input=json.dumps(payload) + "\n", encoding="utf-8",
                              capture_output=True, timeout=request.get("seconds", 900) + 5)
        result = json.loads(call.stdout)
        require(call.returncode in (0, 2, 4), f"Native PE abnormal exit: {call.returncode}")
    except subprocess.TimeoutExpired:
        result = dict(status="TIME_LIMIT", error="External watchdog")
    except (ValueError, OSError) as error:
        result = dict(status="PROCESS_ERROR", error=str(error))
    return result, time.perf_counter() - start


def verify_pe_native(binary, splits, catalog, models, out):
    sample = []
    for r in range(2, 14):
        pool = [s for name in ("validation", "train") for s in splits[name] if len(s.q) == r]
        sample.extend(pool[i] for i in np.linspace(0, len(pool) - 1, min(20, len(pool)), dtype=int))
    expected = {s.key for s in sample}
    snapshots = {}
    for record in read(PE_AUDIT / "training_union_manifest.json")["records"]:
        if record["state_id"] in expected:
            with (ROOT / record["file"]).open("rb") as stream:
                stream.seek(record["start_byte"])
                snapshots[record["state_id"]] = json.loads(stream.readline())["snapshot"]
    require(len(sample) >= 100 and snapshots.keys() == expected, "Insufficient saved PE parity sample")
    grouped = defaultdict(list)
    for s in sample:
        grouped[s.instance].append(s)
    parity = {}
    for method in ("pe", *models):
        score_error = 0.
        for instance, states in grouped.items():
            response, _ = native_pe(binary, PI / catalog[instance]["normalized_path"], method, out,
                                    validation_states=[snapshots[s.key] for s in states])
            require(response["status"] == "COMPLETE" and len(response["states"]) == len(states),
                    f"PE native parity failed for {method}/{instance}: {response.get('error')}")
            for state, row in zip(states, response["states"]):
                require(row["remaining"] == state.remaining and np.array_equal(row["features"], state.x),
                        f"PE feature parity failure: {state.key}")
                chosen = state.pi
                if method != "pe":
                    scores = students.framework_scores(method, *models[method], state.x)
                    native_scores = np.asarray(row["scores"])
                    score_error = max(score_error, float(np.max(np.abs(scores - native_scores))))
                    tolerance = 1e-6 if method == "xgboost" else 1e-9
                    require(np.allclose(scores, native_scores, atol=tolerance, rtol=tolerance),
                            f"PE score parity failure: {method}/{state.key}")
                    chosen = students.pick(state.remaining, state.pi, scores, method in ("svmrank", "mlp"))
                require(row["chosen"] == chosen, f"PE action parity failure: {method}/{state.key}")
        parity[method] = dict(states=len(sample), max_feature_error=0, max_score_error=score_error)
        print(f"{method} PE parity passed on {len(sample)} states", flush=True)
    students.save(out / "native_parity.json", dict(methods=parity, state_ids=sorted(expected)))


def exact_pe_controls(pe_binary, pi_binary, catalog, splits, methods, out):
    original = next(s.instance for s in splits["train"] if int(catalog[s.instance]["n_jobs"]) == 8)
    path = PI / catalog[original]["normalized_path"]
    certificate, _ = students.native(pi_binary, "certify", path, "pi")
    require(certificate["status"] == "COMPLETE", "Independent exhaustive PE control failed")
    checks = []
    for target, optimum in ((PI / "tests/fixtures/zero_switch.ssp", 0), (path, certificate["objective"])):
        for method in ("pe", *methods):
            result, elapsed = native_pe(pe_binary, target, method, out)
            require(result["optimality_proven"] and result["best_objective"] == optimum,
                    f"PE small exact control failed: {method}/{target.name}: {result}")
            if method != "pe" and target == path:
                require(result["scored_decisions"] > 0, f"PE control did not exercise {method}")
            checks.append(dict(instance=target.name, seconds=elapsed, **result))
    students.save(out / "small_solver_checks.json", checks)


def solver_measurement(solver, binary, parent, policy, round_number, out):
    instance = PI / parent["normalized_path"]
    cap = students.SOLVER_LIMIT_SECONDS
    if solver == "pi":
        result, elapsed = students.native(binary, "paper_pi", instance, policy,
                                          destination=out, seconds=cap, memo_limit=students.MEMO_LIMIT)
    else:
        result, elapsed = native_pe(binary, instance, policy, out, seconds=cap)
        result = dict(result, objective=result.get("best_objective"),
                      proven_optimal=result.get("optimality_proven", False), tree_nodes=result.get("search_nodes"),
                      branching_decisions=result.get("branched_nodes"), solver_wall_seconds=result.get("elapsed_wall_s"))
    return dict(round=round_number, original_instance_id=parent["instance_id"], family=parent["family"],
                original_n=int(parent["n_jobs"]), method=policy, objective=result.get("objective"),
                initial_objective=result.get("initial_objective"), proven_optimal=result.get("proven_optimal", False),
                termination_reason=result.get("termination_reason", result.get("status", "PROCESS_ERROR")),
                wall_seconds=elapsed, solver_wall_seconds=result.get("solver_wall_seconds"), nodes=result.get("tree_nodes"),
                feature_seconds=result.get("feature_seconds"), inference_seconds=result.get("inference_seconds"),
                model_load_setup_seconds=result.get("model_load_setup_seconds"), scored_decisions=result.get("scored_decisions"),
                branching_decisions=result.get("branching_decisions"), solver_limit_seconds=cap,
                memo_limit=students.MEMO_LIMIT if solver == "pi" else None, solver_threads=1,
                normalized_sha256=parent["canonical_sha256"], error=result.get("error"))


def benchmark(solver, out):
    students.a1.tools_env()
    suffix = ".exe" if os.name == "nt" else ""
    pi_binary = BUILD / ("shared/ssp_paper" + suffix)
    binary = pi_binary if solver == "pi" else BUILD / ("ssp_pe" + suffix)
    methods = METHODS[solver]
    splits, meta = load_pi() if solver == "pi" else load_pe()
    saved = read(out / "data_manifest.json")
    require(all(saved[key] == value for key, value in meta.items() if key != "data_preparation_seconds"),
            "Dataset or partitions changed after training")
    models = students.load_models(destination=out, methods=methods)
    require(tuple(models) == methods, "Required trained models are missing")
    catalog = students.catalog_instances()
    ids = frozen_test()
    parents = [catalog[instance] for instance in ids]
    require(all(sha(PI / row["normalized_path"]) == row["canonical_sha256"] for row in parents),
            "Frozen test original changed")
    require(not {s.sha for s in splits["train"]} & {p["canonical_sha256"] for p in parents},
            "Training fingerprints overlap solver evaluation")
    ledger, results = (out / name for name in ("solver_benchmark_manifest.json", "solver_results.csv"))
    manifest = dict(binary_sha256=sha(binary), model_sha256={m: sha(out / "models" / f"{m}.sspmodel") for m in methods},
                    input_hashes=meta["hashes"], original_instances=ids, methods=[solver, *methods],
                    solver_limit_seconds=students.SOLVER_LIMIT_SECONDS, solver_threads=1)
    if ledger.exists():
        require(read(ledger) == manifest, "Cannot resume a changed benchmark")
    else:
        require(not results.exists(), "Benchmark results have no frozen manifest")
        if solver == "pi":
            students.compare_native(binary, splits, catalog, models, destination=out)
            students.small_solver_checks(binary, catalog, splits, models, destination=out)
        else:
            verify_pe_native(binary, splits, catalog, models, out)
            exact_pe_controls(binary, pi_binary, catalog, splits, methods, out)
        students.save(ledger, manifest)
    rows = students.read_csv(results) if results.exists() else []

    def run_one(worker, parent, policy, round_number):
        row = solver_measurement(solver, worker, parent, policy, round_number, out)
        if not row["proven_optimal"] and row["termination_reason"] != "TIME_LIMIT":
            raise RuntimeError(f"Solver failure for {parent['instance_id']}/{policy}: {row}")
        return row

    policies = (solver, *methods)
    students.run_round(binary, parents, policies, 1, rows, destination=out, run_one=run_one)
    first = [r for r in rows if r["round"] == "1"]
    if all(students.is_solved(r) for r in first) and sum(float(r["wall_seconds"]) for r in first) < students.SOLVER_LIMIT_SECONDS:
        students.run_round(binary, list(reversed(parents)), tuple(reversed(policies)), 2,
                           rows, destination=out, run_one=run_one)
    report(solver, out)


def benchmark_table(summary):
    return students.markdown_table(
        ["Policy", "Proven / runs", "Timeouts", "Errors", "Elapsed s", "Charged s", "Joint proofs",
         "Paired speedup", "Median nodes / baseline", "Wins / losses / ties", "Feature + score s", "Model load s"],
        [(row["method"], f"{row['solved']} / {row['solves']}", row["timeouts"], row["failures"],
          students.fmt(row["elapsed_seconds"]), students.fmt(row["charged_seconds"]), row["jointly_solved"],
          students.fmt(row["geomean_speedup"]), students.fmt(row["median_node_ratio"]),
          f"{row['wins']} / {row['losses']} / {row['ties']}",
          students.fmt(row["feature_seconds"] + row["inference_seconds"]),
          students.fmt(row["model_load_setup_seconds"])) for row in summary])


def report(solver, out):
    name = solver.upper()
    data = read(out / "data_manifest.json")
    env = read(out / "environment.json")
    offline = students.read_csv(out / "offline_metrics.csv")
    timings = read(out / "offline_prediction_seconds.json")
    methods = METHODS[solver]
    info = {method: read(out / f"training_{method}.json") for method in methods}
    raw = out / "solver_results.csv"
    measured = students.read_csv(raw) if raw.exists() else []
    seen = defaultdict(set)
    for row in measured:
        seen[row["round"], row["original_instance_id"]].add(row["method"])
    paired = [row for row in measured if seen[row["round"], row["original_instance_id"]] == {solver, *methods}]
    summary = students.paired_summary(paired, baseline=solver, methods=methods)
    cohort_size = len(frozen_test())
    first_round = sum(round_id == "1" and policies == {solver, *methods}
                      for (round_id, _), policies in seen.items())
    lines = [f"# {name} Depth-1 student evaluation", "",
             f"Round one has **{first_round}/{cohort_size}** fully paired frozen E11 test originals.", ""]
    if first_round == cohort_size:
        winner = min(summary, key=lambda row: (-row["solved"], row["charged_seconds"]))
        lines += [f"**{winner['method']} ranked first** by proofs, then charged elapsed time. "
                  f"It proved {winner['solved']}/{winner['solves']} runs in "
                  f"{students.fmt(winner['charged_seconds'])} charged seconds.", ""]
    if solver == "pe":
        lines += ["The verified PE E11 union was divided by original fingerprint, stratified by family and "
                  "original job count, with seed 42. Validation and test in the offline tables are internal "
                  "holdouts from the eligible PE pool. The native benchmark uses the separate frozen PI E11 "
                  "test originals. That cohort has no saved PE teacher labels.", "",
                  "Each learned policy promotes one first child and visits the other siblings in reference order. "
                  "All methods use the same PE solver, input-order incumbent, bounds and dominance rules.", ""]
    else:
        counts = data["expanded_training"]
        lines += [f"The approved expanded training union contains {counts['original_train_states']:,} "
                  f"historical, {counts['targeted_train_states']:,} targeted and "
                  f"{counts['balanced_train_states']:,} balanced training states. It applies stricter "
                  "eligibility than the original student run. The historical validation and test cohorts "
                  "are identical across the two studies. Native inference changes only which job defines "
                  "insertion branches.", ""]
    lines += ["## Training and offline evaluation", "",
              students.markdown_table(["Partition", "States", "Originals"],
                                      [(s, data["split_counts"][s]["states"], data["split_counts"][s]["instances"])
                                       for s in FOLDS]), "",
              f"The models use {len(data['feature_names'])} ordered inference-time features, the original PI "
              f"training recipes and seed 42. Training ran on {env['platform']}. "
              "[Data manifest](data_manifest.json) · [Environment](environment.json)", "",
              students.markdown_table(["Model", "Fit s", "Validation hit", "Settings"],
                                      [(method, students.fmt(row["training_wall_seconds"]),
                                        students.proportion(row["validation"]["exact_minimum_hit_rate"]),
                                        f"[{method}](training_{method}.json)") for method, row in info.items()]), "",
              students.markdown_table(["Method", "Split", "States", "Exact-minimum hit", "Baseline agreement",
                                       "Mean regret", "Mean gain vs baseline", "Prediction s"],
                                      [(row["method"], row["split"], row["n_states"],
                                        students.proportion(row["exact_minimum_hit_rate"]),
                                        students.proportion(row["pi_agreement"]), students.proportion(row["regret_mean"]),
                                        students.proportion(row["gain_mean"]),
                                        students.fmt(timings.get(f"{row['split']}/{row['method']}")))
                                       for row in offline if row["remaining_bin"] == row["family"] == "all"]), "",
              "Candidate costs measure saved subtree continuations. [Offline metrics by depth and family](offline_metrics.csv)",
              "", "## Native solver evaluation", ""]
    if summary:
        lines += [benchmark_table(summary), "",
                  f"Solves are sequential and use the original {students.SOLVER_LIMIT_SECONDS:g}-second cap. "
                  "Wall time includes process startup and model loading. Paired speedup and node ratios use "
                  "joint proofs. Timed-out cases are charged their cap or observed elapsed time, whichever is greater. "
                  "[Individual solves](solver_results.csv) · [Frozen benchmark settings](solver_benchmark_manifest.json) "
                  "· [Native parity](native_parity.json) · [Small exact checks](small_solver_checks.json)", ""]
        for column, title in (("original_n", "Original job count"), ("family", "Family")):
            results = []
            for key in sorted({row[column] for row in paired}):
                cohort = [row for row in paired if row[column] == key]
                for row in students.paired_summary(cohort, baseline=solver, methods=methods):
                    results.append((key, row["method"], f"{row['solved']}/{row['solves']}",
                                    students.fmt(row["charged_seconds"]), students.fmt(row["geomean_speedup"]),
                                    students.fmt(row["median_node_ratio"])))
            lines += [f"### {title}", "",
                      students.markdown_table([title, "Policy", "Proofs", "Charged s", "Paired speedup",
                                               "Median nodes / baseline"], results), ""]
    if solver == "pi":
        historical = PI / "results/pi_depth1_students_v1"
        old = students.read_csv(historical / "solver_results.csv")
        old = [row for row in old if row["round"] == "1"]
        lines += ["## Historical PI comparison", "",
                  "The original and expanded studies use the same test originals. The prior timings came "
                  "from another machine. Compare proof counts and within-run ratios to published PI. "
                  "[Original PI report](../pi_depth1_students_v1/REPORT.md)", "",
                  benchmark_table(students.paired_summary(old, methods=methods)), ""]
    lines += ["## Reproduction", "",
              f"Run `python -B scripts/run_ssp_students.py {solver} train` and "
              f"`python -B scripts/run_ssp_students.py {solver} benchmark` from the repository root. "
              "Build the CMake Release targets `ssp_pe` and `ssp_paper` from `PE-B&B` under "
              "`_student_build/pe`. Training artifacts and model hashes are under `models/`.", ""]
    (out / "REPORT.md").write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("solver", choices=OUTPUTS)
    parser.add_argument("phase", choices=("train", "benchmark", "report"))
    args = parser.parse_args()
    out = OUTPUTS[args.solver]
    if args.phase == "benchmark":
        benchmark(args.solver, out)
        return 0
    if args.phase == "report":
        report(args.solver, out)
        return 0
    splits, metadata = load_pi() if args.solver == "pi" else load_pe()
    failures = students.train(splits, metadata, destination=out, methods=METHODS[args.solver],
                              baseline=args.solver)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
