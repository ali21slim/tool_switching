"""Benchmark published PI and two frozen students on previously unseen large originals."""
from __future__ import annotations

import time

ENTRY = time.monotonic()

import argparse
from collections import Counter, defaultdict, deque
import csv
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import platform
import random
import shutil
from statistics import median
import subprocess
import sys

sys.dont_write_bytecode = True
import psutil

import run_pi_depth1_online_data_v1 as online
from pi_mlp_training import FEATURE_NAMES

a1, a2 = online.a1, online.a2
ROOT = online.ROOT
RESULTS = ROOT / "results"
OUT = RESULTS / "pi_depth1_cross_size_2h_v1"
STUDENTS = RESULTS / "pi_depth1_students_v1"
DATASET = RESULTS / "pi_depth1_dataset_v1"
TARGET = DATASET / "online/target_11_13_v1"
POLICIES = ("pi", "xgboost", "mlp")
CAPS = {20: 180, 25: 300, 30: 600}
PLANNED = {20: 5, 25: 2, 30: 1}
LIMIT = 7200
REPORT_RESERVE = 120
TRIPLET_OVERHEAD = 6
MEMO = 5_000_000
SEED = 42
COMMAND = "python -B scripts/run_pi_depth1_cross_size_2h_v1.py"
COHORT_FIELDS = ("selection_index", "stage", "instance_id", "family", "n_jobs", "source_relative_path",
                 "normalized_path", "canonical_sha256", "ordered_requirements_sha256", "seed")
RUN_FIELDS = ("run_index", "selection_index", "stage", "instance_id", "family", "n_jobs", "policy",
              "policy_order", "model_sha256", "status", "termination_reason", "elapsed_seconds",
              "native_solver_seconds", "objective", "initial_objective", "proven_optimal", "nodes",
              "branching_decisions", "scored_decisions", "feature_seconds", "inference_seconds",
              "model_load_setup_seconds", "engine_limit_seconds", "external_limit_seconds",
              "memo_limit", "solver_threads", "stdout_path", "stderr_path", "request_path",
              "exit_code", "error", "normalized_sha256", "started_utc")


def utc():
    return datetime.now(timezone.utc).isoformat()


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_csv(path, fields, rows):
    import io
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    a1.atomic(path, output.getvalue().encode("utf-8"))


def append_csv(path, fields, row):
    with path.open("a", encoding="utf-8", newline="") as stream:
        csv.DictWriter(stream, fields, extrasaction="ignore").writerow(row)
        stream.flush()
        os.fsync(stream.fileno())


class Budget:
    def __init__(self, start, clock=time.monotonic):
        self.clock = clock
        self.start = start
        self.deadline = start + LIMIT
        self.work_deadline = self.deadline - REPORT_RESERVE

    def can_fit(self, cap):
        return self.work_deadline - self.clock() >= 3 * cap + TRIPLET_OVERHEAD


def conflicts():
    """Find both solver executables and known campaign controllers between runs."""
    own = os.getpid()
    found = []
    for p in psutil.process_iter(("pid", "name", "cmdline"), ad_value=None):
        pid, name, args = (p.info[k] for k in ("pid", "name", "cmdline"))
        if pid == own:
            continue
        short = (name or "").lower()
        if short.endswith(".exe"):
            short = short[:-4]
        scripts = [Path(arg).name.lower() for arg in (args or []) if arg.lower().endswith(".py")]
        native = short.startswith("ssp_")
        controller = short.startswith("python") and any(
            s.startswith(("run_pi_", "pi_depth1_", "run_branching_campaign", "run_graph_campaign", "run_mlsb_",
                          "run_initializer_", "run_paper_pi_")) or s == Path(__file__).name for s in scripts
        )
        if native or controller:
            found.append(dict(pid=pid, name=name, scripts=scripts))
    return sorted(found, key=lambda row: row["pid"])


def model_paths():
    previous = a1.read(STUDENTS / "solver_benchmark_manifest.json")
    files = {}
    for policy in POLICIES[1:]:
        path = STUDENTS / "models" / f"{policy}.sspmodel"
        metadata = a1.read(STUDENTS / f"training_{policy}.json")
        digest = a1.sha(path)
        expected_direction = "lower" if policy == "xgboost" else "higher"
        if (digest != previous["model_sha256"][policy] or digest != metadata["portable_sha256"]
                or metadata["feature_names"] != FEATURE_NAMES or metadata["direction"] != expected_direction
                or metadata["seed"] != SEED or metadata["train_only_standard_scaling"] != (policy == "mlp")):
            raise ValueError(f"Frozen model or schema mismatch: {policy}")
        files[policy] = dict(path=a1.rel(path), sha256=digest, training_metadata=a1.rel(
            STUDENTS / f"training_{policy}.json"))
    if previous["memo_limit"] != MEMO or previous["solver_threads"] != 1:
        raise ValueError("Previous solver settings differ from this protocol")
    return files, previous


HISTORIC_COHORTS = (
    "branching_campaign_v1/selection.csv", "graph_campaign_v2/selection.csv",
    "initializer_research_v2/selection_bb.csv", "initializer_campaign_v1/selection.csv",
    "initializer_experiment_A/selection.csv", "mlsb_gap_scoring_v1/selection.csv",
    "mlsb_width5_bb_v1/selection.csv", "mlsb_width_depth_diagnostic_v1/selection_width.csv",
    "pi_depth1_expert_pilot_v1/paired_results.csv", "pi_depth1_large_batch_v1/parents.csv",
    "paper_pi_oracle_phased_v1/phase_1/instances.csv",
    "paper_pi_oracle_phased_v1/phase_2/full_instance_context.csv",
)


def exclusions(catalog, previous):
    ids, hashes, evidence = defaultdict(set), defaultdict(set), {}
    by_path = {r["normalized_path"]: r["instance_id"] for r in catalog.values()}

    def save_source(path):
        evidence[a1.rel(path)] = a1.sha(path)
        return a1.rel(path)

    def add(row, source):
        for field in ("instance_id", "original_instance_id", "parent_id", "source_parent"):
            value = row.get(field)
            if value:
                ids[value].add(source)
        for field in ("normalized_path", "path", "instance"):
            value = row.get(field)
            if value:
                posix = str(value).replace("\\", "/")
                match = next((key for key in by_path if posix == key or posix.endswith("/" + key)), None)
                if match:
                    ids[by_path[match]].add(source)
        for field in ("canonical_sha256", "normalized_sha256", "parent_sha", "ordered_requirements_sha256"):
            value = row.get(field)
            if value:
                hashes[value].add(source)

    source = STUDENTS / "solver_benchmark_manifest.json"
    name = save_source(source)
    for instance in previous["original_instances"]:
        add({"instance_id": instance}, name)
    csv_paths = [
        DATASET / "e11_audit/split_assignments.csv", STUDENTS / "solver_results.csv",
        *(RESULTS / path for path in HISTORIC_COHORTS if (RESULTS / path).is_file()),
        *(path for path in sorted(TARGET.glob("*.csv")) if path.stem in ("cohort", "attempts", "parents", "selection")),
    ]
    for path in csv_paths:
        name = save_source(path)
        for row in read_csv(path):
            add(row, name)
    parent_paths = [DATASET / "a1/parents.jsonl", DATASET / "a2/parents.jsonl",
                    DATASET / "online/parents.jsonl", DATASET / "online/instance_cap_calibration/parents.jsonl",
                    DATASET / "online/generation_12h_v1/attempts.jsonl", TARGET / "attempts.jsonl",
                    TARGET / "parents.jsonl"]
    for path in parent_paths:
        if path.is_file():
            name = save_source(path)
            for row in a1.lines(path):
                add(row, name)
    for path in [*sorted(RESULTS.glob("*_baseline.json")), *sorted(TARGET.glob("raw/*/request.json"))]:
        name = save_source(path)
        add(a1.read(path), name)
    old_mlp = RESULTS / "pi_depth1_mlp_campaign_v1/parents.json"
    if old_mlp.is_file():
        name = save_source(old_mlp)
        for row in a1.read(old_mlp).values():
            add(row, name)
    ledger = TARGET / "label_commit.json"
    if ledger.is_file():
        name = save_source(ledger)
        target = a1.read(ledger)
        for instance in target["parents"]:
            add({"instance_id": instance}, name)
        for attempt in target["active"].values():
            add({"instance_id": attempt["parent"]}, name)
    status = TARGET / "status.json"
    if status.is_file():
        save_source(status)
    for instance, sources in ids.items():
        if instance in catalog:
            parent = catalog[instance]
            hashes[parent["canonical_sha256"]].update(sources)
            path = ROOT / parent["normalized_path"]
            if path.is_file():
                hashes[content_identity(path)].update(sources)
    return ids, hashes, evidence


def content_identity(path):
    n, m, c, matrix = a1.requirements(path)
    return a1.digest(dict(n=n, m=m, c=c, requirements=matrix))


def cohort_pool(catalog, excluded_ids, excluded_hashes):
    groups, rejected = defaultdict(lambda: defaultdict(list)), []
    # Deduplicate normalized instances within the fresh pool before randomization.
    seen = set()
    for key, row in sorted(catalog.items()):
        n = int(row["n_jobs"])
        if n not in CAPS:
            continue
        source_paths = set(excluded_ids.get(key, ())) | set(excluded_hashes.get(row["canonical_sha256"], ()))
        reason = ""
        identity = None
        if not source_paths:
            try:
                path = ROOT / row["normalized_path"]
                n_actual, m, c, matrix = a1.requirements(path)
                if n != n_actual or m != int(row["n_tools"]) or c != int(row["capacity"]) or a1.sha(path) != row["canonical_sha256"]:
                    raise ValueError("Catalog dimensions or file SHA-256 mismatch")
                identity = a1.digest(dict(n=n, m=m, c=c, requirements=matrix))
                source_paths.update(excluded_hashes.get(identity, ()))
            except (OSError, ValueError, IndexError) as exc:
                reason = f"invalid benchmark: {exc}"
        if source_paths:
            reason = "previously used/reserved original or identical normalized alias"
        elif not reason and identity in seen:
            reason = "duplicate normalized original within fresh catalog"
        if reason:
            rejected.append(dict(instance_id=key, n_jobs=n, family=row["family"], reason=reason,
                                 sources=" | ".join(sorted(source_paths))))
            continue
        seen.add(identity)
        groups[n][row["family"]].append(dict(row, n_jobs=n, ordered_requirements_sha256=identity, seed=SEED))

    rng = random.Random(SEED)
    ranked = {}
    for n in CAPS:
        buckets = []
        for family in sorted(groups[n]):
            rows = sorted(groups[n][family], key=lambda item: item["instance_id"])
            rng.shuffle(rows)
            buckets.append(deque(rows))
        ranked[n] = []
        while any(buckets):
            for bucket in buckets:
                if bucket:
                    ranked[n].append(bucket.popleft())
    return ranked, rejected


def launch(command, directory, request, cap, budget, *, monitor=True):
    deadline_start = time.monotonic()
    deadline = min(deadline_start + cap, budget.work_deadline)
    directory.mkdir(parents=True, exist_ok=True)
    stdout, stderr = directory / "stdout.txt", directory / "stderr.txt"
    if request is not None:
        a1.atomic(directory / "request.json", (json.dumps(request, allow_nan=False) + "\n").encode("utf-8"))
    options = {"creationflags": 0x4} if os.name == "nt" else {"start_new_session": True}
    child = job = None
    active_conflicts = []
    reason, error = None, None
    code = None
    try:
        with stdout.open("wb") as out, stderr.open("wb") as err, (
            (directory / "request.json").open("rb") if request is not None else open(os.devnull, "rb")
        ) as inp:
            if time.monotonic() >= deadline:
                raise TimeoutError("No time remains to launch child")
            child = subprocess.Popen(list(map(str, command)), cwd=ROOT, stdin=inp, stdout=out, stderr=err, **options)
            job = a2.process_tree(child, 8 * 1024**3)
            next_check = time.monotonic() + 2
            while True:
                now = time.monotonic()
                code = child.poll()
                if now >= deadline:
                    reason = "TIME_LIMIT"
                    break
                if code is not None:
                    break
                if monitor and now >= next_check:
                    active_conflicts = [item for item in conflicts() if item["pid"] != child.pid]
                    if active_conflicts:
                        reason = "CONFLICT_INTERRUPTED"
                        break
                    next_check = now + 2
                time.sleep(min(.05, max(0., deadline - time.monotonic())))
    except OSError as exc:
        reason, error = "ERROR", str(exc)
    finally:
        if child is not None:
            try:
                a2.kill_tree(child, job)
                code = child.poll()
            finally:
                if job:
                    job[0].CloseHandle(job[1])
    elapsed = time.monotonic() - deadline_start
    return dict(reason=reason, error=error, code=code, elapsed=elapsed,
                conflicts=active_conflicts, stdout=stdout, stderr=stderr)


def binary_path(previous, out, budget):
    executable = "ssp_paper.exe" if os.name == "nt" else "ssp_paper"
    for path in (STUDENTS / "build" / executable, STUDENTS / "build/Release" / executable):
        if path.is_file() and a1.sha(path) == previous["binary_sha256"]:
            a1.tools_env()
            return path
    a1.tools_env()
    cmake = shutil.which("cmake")
    if not cmake:
        raise RuntimeError("CMake unavailable and prior binary is missing")
    build = out / "build"
    configure = [cmake, "-S", str(ROOT), "-B", str(build), "-DCMAKE_BUILD_TYPE=Release"]
    if os.name == "nt":
        configure.extend(("-G", "MinGW Makefiles"))
    for stage, command in (
        ("configure", configure),
        ("build", [cmake, "--build", str(build), "--config", "Release", "--target", "ssp_paper"]),
    ):
        result = launch(command, out / "build_logs" / stage, None, budget.work_deadline - time.monotonic(), budget)
        if result["reason"] or result["code"] != 0:
            raise RuntimeError(f"Native {stage} failed: {result['reason']}; logs in {result['stdout'].parent}")
    for path in (build / executable, build / "Release" / executable):
        if path.is_file():
            return path
    raise RuntimeError("Built ssp_paper executable missing")


def request_for(instance, policy, models, cap):
    request = dict(mode="paper_pi", instance=str(ROOT / instance["normalized_path"]),
                   branching_policy=policy, seconds=cap - .25, memo_limit=MEMO)
    if policy != "pi":
        request["model_path"] = str(ROOT / models[policy]["path"])
    return request


def run_policy(binary, out, instance, policy, position, run_index, models, budget, *, cap=None):
    cap = CAPS[int(instance["n_jobs"])] if cap is None else cap
    request = request_for(instance, policy, models, cap)
    started = utc()
    directory = out / "runs" / f"{run_index:03d}_{instance['instance_id']}_{policy}"
    observed = launch([binary], directory, request, cap, budget)
    native = {}
    try:
        native = a1.read(observed["stdout"])
    except (OSError, ValueError):
        pass
    reason = observed["reason"]
    proven = (reason is None and observed["elapsed"] < cap and observed["code"] == 0
              and native.get("status") == "COMPLETE" and native.get("proven_optimal") is True
              and native.get("branching_policy") == policy and type(native.get("objective")) is int)
    if proven:
        status, termination = "PROVEN", "PROVEN_OPTIMAL"
    elif reason == "TIME_LIMIT" or native.get("status") == "TIME_LIMIT":
        status, termination = "TIME_LIMIT", "EXTERNAL_WALL_LIMIT" if reason else "ENGINE_TIME_LIMIT"
    else:
        status, termination = "ERROR", reason or native.get("status", "PROCESS_ERROR")
    row = dict(
        run_index=run_index, selection_index=instance["selection_index"], stage=instance["stage"],
        instance_id=instance["instance_id"], family=instance["family"], n_jobs=instance["n_jobs"],
        policy=policy, policy_order=position, model_sha256=models.get(policy, {}).get("sha256"),
        status=status, termination_reason=termination, elapsed_seconds=observed["elapsed"],
        native_solver_seconds=native.get("solver_wall_seconds"), objective=native.get("objective"),
        initial_objective=native.get("initial_objective"), proven_optimal=proven,
        nodes=native.get("tree_nodes"), branching_decisions=native.get("branching_decisions"),
        scored_decisions=native.get("scored_decisions"), feature_seconds=native.get("feature_seconds"),
        inference_seconds=native.get("inference_seconds"), model_load_setup_seconds=native.get("model_load_setup_seconds"),
        engine_limit_seconds=request["seconds"], external_limit_seconds=cap, memo_limit=MEMO, solver_threads=1,
        stdout_path=a1.rel(observed["stdout"]), stderr_path=a1.rel(observed["stderr"]),
        request_path=a1.rel(directory / "request.json"), exit_code=observed["code"],
        error=observed["error"] or native.get("error"), normalized_sha256=instance["canonical_sha256"],
        started_utc=started,
    )
    a1.save(directory / "result.json", row)
    return row, observed["conflicts"]


def group_runs(rows):
    groups = defaultdict(dict)
    critical = []
    for row in rows:
        ident = row["instance_id"]
        policy = row["policy"]
        if policy in groups[ident]:
            critical.append(f"{ident}: duplicate {policy} attempt")
        groups[ident][policy] = row
    for ident, by_policy in groups.items():
        objs = {r["objective"] for r in by_policy.values() if r["status"] == "PROVEN"}
        init = {r["initial_objective"] for r in by_policy.values() if r.get("initial_objective") not in (None, "")}
        if len(objs) > 1 or len(init) > 1:
            critical.append(f"{ident}: inconsistent proven objectives {sorted(objs)} or initial objectives {sorted(init)}")
    return groups, critical


def stats(paired):
    data = {}
    for policy in POLICIES:
        outcomes = Counter()
        elapsed, charged, features, inference, setup = [], [], [], [], []
        ratios, speedups = [], []
        wins = losses = ties = proof_wins = proof_losses = 0
        overhead_counts = Counter()
        for group in paired:
            row, pi = group[policy], group["pi"]
            outcomes[row["status"]] += 1
            wall = float(row["elapsed_seconds"])
            elapsed.append(wall)
            charged.append(float(row["external_limit_seconds"]) if row["status"] == "TIME_LIMIT" else wall)
            model_proven, pi_proven = row["status"] == "PROVEN", pi["status"] == "PROVEN"
            if model_proven and pi_proven:
                baseline = float(pi["elapsed_seconds"])
                speedups.append(baseline / wall)
                if pi["nodes"] not in (None, "") and int(pi["nodes"]) and row["nodes"] not in (None, ""):
                    ratios.append(int(row["nodes"]) / int(pi["nodes"]))
                wins += wall < baseline
                losses += wall > baseline
                ties += wall == baseline
            elif model_proven != pi_proven:
                proof_wins += model_proven
                proof_losses += pi_proven
                wins += model_proven
                losses += pi_proven
            else:
                ties += 1
            for field, values in (("feature_seconds", features), ("inference_seconds", inference),
                                  ("model_load_setup_seconds", setup)):
                if row.get(field) not in ("", None):
                    values.append(float(row[field]))
                    overhead_counts[field] += 1
        data[policy] = dict(attempts=len(paired), proven=outcomes["PROVEN"], timeouts=outcomes["TIME_LIMIT"],
                            errors=outcomes["ERROR"], elapsed_seconds=math.fsum(elapsed), charged_seconds=math.fsum(charged),
                            jointly_proven=len(speedups), geomean_speedup=math.exp(math.fsum(map(math.log, speedups))
                                                                                 / len(speedups)) if speedups else None,
                            node_ratio_count=len(ratios), median_node_ratio=median(ratios) if ratios else None,
                            wins=wins, losses=losses, ties=ties, proof_wins=proof_wins, proof_losses=proof_losses,
                            feature_seconds=math.fsum(features), inference_seconds=math.fsum(inference),
                            model_load_setup_seconds=math.fsum(setup), overhead_counts=dict(overhead_counts))
    return data


def formatted(value, digits=2):
    return "—" if value in (None, "") else f"{float(value):,.{digits}f}"


def table(header, rows):
    def line(values):
        return "| " + " | ".join(str(value).replace("|", "\\|") for value in values) + " |"
    return "\n".join((line(header), line(["---"] * len(header)), *(line(row) for row in rows)))


def summarize(out):
    load_path = out / "benchmark_manifest.json"
    manifest = a1.read(load_path) if load_path.exists() else {}
    ledger = a1.read(out / "budget.json")
    cohort = read_csv(out / "cohort.csv") if (out / "cohort.csv").exists() else []
    extension = read_csv(out / "cohort_extension.csv") if (out / "cohort_extension.csv").exists() else []
    rows = read_csv(out / "solver_results.csv")
    groups, critical = group_runs(rows)
    paired = [groups[r["instance_id"]] for r in cohort + extension
              if set(groups[r["instance_id"]]) == set(POLICIES)
              and all(item["termination_reason"] != "CONFLICT_INTERRUPTED"
                      for item in groups[r["instance_id"]].values())]
    breakdown = {}
    for field in ("n_jobs", "family", "stage"):
        selected = {r[field] for r in cohort + extension}
        if field == "n_jobs":
            selected |= {str(n) for n in CAPS}
        breakdown[field] = {key: stats([group for group in paired if group["pi"][field] == key])
                            for key in sorted(selected)}
    overall = stats(paired)
    winners = []
    base = overall["pi"]
    if paired and not critical:
        for p in POLICIES[1:]:
            candidate = overall[p]
            if candidate["proven"] > base["proven"] or (
                candidate["proven"] == base["proven"] and candidate["proven"] > 0
                and candidate["errors"] <= base["errors"] and candidate["charged_seconds"] < base["charged_seconds"]
            ):
                winners.append(p)
    all_unproven = bool(paired) and not any(x["proven"] for x in overall.values())
    all_timeouts = sum(all(item["status"] == "TIME_LIMIT" for item in group.values()) for group in paired)
    summary = dict(full_triplets=len(paired), total_attempts=len(rows), all_timeout_triplets=all_timeouts,
                   paired_by_size={n: value["pi"]["attempts"] for n, value in breakdown["n_jobs"].items()},
                   policies=overall, breakdown=breakdown, beating_pi=winners, critical_failures=critical,
                   stop_reason=ledger["stop_reason"], partial_attempts=len(rows) - len(paired) * len(POLICIES))
    a1.save(out / "summary.json", summary)

    if ledger["stop_reason"] == "CONFLICT_BLOCKED":
        verdict = "The benchmark did not launch because another solver campaign was active."
    elif critical:
        verdict = "The benchmark detected a critical correctness disagreement. No runtime winner is reported."
    elif not paired:
        verdict = "No full policy triplet was recorded. Cross-size generalization remains unmeasured."
    elif all_unproven:
        verdict = ("No policy proved optimality on the fully paired cases. The benchmark gives no proof-speedup "
                   "conclusion and does not establish cross-size generalization under these caps.")
    elif winners:
        verdict = ("The results support cross-size generalization on this cohort for **" + ", ".join(winners)
                   + "** when ranking proof count first and then charged wall time. "
                   "Evidence is limited to the sizes with observed proofs under these caps.")
    else:
        verdict = "Neither learned policy beat PI by proof count and charged time on the fully paired cohort."
    lines = [
        "# Cross-size generalization benchmark", "", verdict, "",
        "## Frozen inputs and environment", "",
        f"Selection seed **{SEED}**. Each size uses a sorted family round-robin after shuffling sorted IDs within "
        "each family. Selection checks numeric job counts and original-instance fingerprints before any solves.",
        "",
    ]
    if manifest:
        lines += [
            f"Host {manifest['environment']['platform']}, CPU {manifest['environment']['cpu']}, "
            f"{manifest['environment']['logical_cpus']} logical CPUs. Native solves ran sequentially with one thread. "
            "The published PI seed, feasible original-order incumbent, bounds, pruning, and insertion order "
            "were shared across policies. The model load is part of end-to-end wall time.",
            "",
            "The XGBoost and MLP binary artifacts matched both training metadata and the prior benchmark manifest. "
            "No retraining or labeling took place. The exclusion manifest includes E11 original IDs and aliases, "
            "prior solver cohorts, targeted parent reservations and attempt metadata.",
            "",
            table(["Policy", "Frozen model SHA-256"],
                  [(p, manifest["models"][p]["sha256"]) for p in POLICIES[1:] if p in manifest.get("models", {})]),
            "",
        ]
    if ledger.get("conflicts"):
        lines += ["Observed workload conflicts", "",
                  *(f"- PID {p['pid']} · {p['name']} · {' '.join(p['scripts'])}" for p in ledger["conflicts"]), ""]
    else:
        lines += ["Process checks found no conflicting solver or label-generation campaign during this run.", ""]
    if cohort + extension:
        lines += [
            table(["Order", "Stage", "Original", "Family", "Jobs", "Cap per policy"],
                  [(r["selection_index"], r["stage"], r["instance_id"], r["family"], r["n_jobs"],
                    f"{CAPS[int(r['n_jobs'])]} s") for r in cohort + extension]),
            "",
            "The recorded sample is small. Family availability at each size and any shortfall are listed below.",
            "",
            table(["Jobs", "Requested", "Eligible by family", "Initial shortfall"],
                  [(n, count, manifest.get("eligible_counts", {}).get(str(n), {}),
                    manifest.get("shortfalls", {}).get(str(n), "—")) for n, count in PLANNED.items()]),
            "",
        ]
    lines += [
        "## Time and outcomes", "",
        f"Stop reason **{ledger['stop_reason']}**. Start {ledger['start_timestamp']}. "
        f"Monotonic elapsed {formatted(ledger['elapsed_seconds'], 3)} s of {LIMIT:,} s. "
        f"Solver calls {formatted(ledger['solver_seconds'], 3)} s, setup {formatted(ledger['setup_seconds'], 3)} s, "
        f"final validation/reporting {formatted(ledger['reporting_seconds'], 3)} s, "
        f"and unspent time {formatted(ledger['unspent_seconds'], 3)} s. Overrun {formatted(ledger['overrun_seconds'], 3)} s.",
        "",
        f"Recorded **{len(rows)} attempts** and **{len(paired)} fully paired triplets**. "
        f"Attempts outside fully paired triplets total **{summary['partial_attempts']}**. "
        f"All three policies timed out on **{all_timeouts}** triplets.",
        "",
        table(["Policy", "Proven", "Timeouts", "Errors", "Elapsed s", "Charged s", "Joint PI proofs",
               "Paired speedup", "Median nodes / PI (n)", "Wins / losses / ties", "Proof wins / losses"],
              [(p, r["proven"], r["timeouts"], r["errors"], formatted(r["elapsed_seconds"]),
                formatted(r["charged_seconds"]), r["jointly_proven"], formatted(r["geomean_speedup"], 3),
                f"{formatted(r['median_node_ratio'], 3)} ({r['node_ratio_count']})",
                f"{r['wins']} / {r['losses']} / {r['ties']}", f"{r['proof_wins']} / {r['proof_losses']}")
               for p, r in overall.items()]),
        "",
        "Timeouts are charged their full size-specific cap, including engine timeouts that saved partial telemetry. "
        "Errors are charged the elapsed time observed and remain separate from timeouts. Paired speedups and node "
        "ratios use joint proofs only. A win means a proof-status advantage or a faster joint proof. "
        "Two unproven outcomes are a comparison tie.",
        "",
        table(["Cohort", "Policy", "Full triplets", "Proven", "Timeouts", "Errors", "Elapsed s", "Charged s"],
              [(f"{field} {key}", p, r["attempts"], r["proven"], r["timeouts"], r["errors"],
                formatted(r["elapsed_seconds"]), formatted(r["charged_seconds"]))
               for field in ("n_jobs", "family", "stage") for key, group in breakdown[field].items()
               for p, r in group.items()]),
        "",
        "### Per-instance outcome and joint-proof speedup", "",
    ]
    unresolved = [n for n, group in breakdown["n_jobs"].items()
                  if group["pi"]["attempts"] and not any(row["proven"] for row in group.values())]
    if unresolved:
        position = lines.index("### Per-instance outcome and joint-proof speedup")
        lines[position:position] = [
            "No solver proved optimality on any fully paired instance at " + ", ".join(unresolved)
            + " jobs. These sizes provide no proof-speedup evidence.", "",
        ]

    def outcome(row):
        if not row:
            return "—"
        objective = f", objective {row['objective']}" if row.get("objective") not in (None, "") else ""
        return f"{row['status']} {formatted(row['elapsed_seconds'])} s{objective}"

    def speed(ref, learned):
        if not ref or not learned or ref["status"] != "PROVEN" or learned["status"] != "PROVEN":
            return "—"
        return f"{float(ref['elapsed_seconds']) / float(learned['elapsed_seconds']):.3f}×"

    lines += [
        table(["Original", "PI", "XGBoost", "MLP", "PI / XGB", "PI / MLP"],
              [(r["instance_id"], *(outcome(groups[r["instance_id"]].get(p)) for p in POLICIES),
                *(speed(groups[r["instance_id"]].get("pi"), groups[r["instance_id"]].get(p)) for p in POLICIES[1:]))
               for r in cohort + extension]),
        "",
        table(["Policy", "Measured feature s (n)", "Measured inference s (n)", "Measured setup s (n)"],
              [(p, *(f"{formatted(r[k], 3)} ({r['overhead_counts'].get(k, 0)})"
                     for k in ("feature_seconds", "inference_seconds", "model_load_setup_seconds")))
               for p, r in overall.items()]),
        "",
        "An external timeout can leave no native output. Missing telemetry stays blank in the raw results. "
        "Node ratios omit unfinished searches and cases with zero PI nodes. Short end-to-end times include "
        "process startup and up to one roughly 50 ms watchdog polling interval.",
        "",
    ]
    if ledger.get("setup_retry"):
        lines += [
            "The first non-cohort smoke failed because the runner wrote formatted JSON to a single-line native input. "
            "The controller accepted the corrected smoke before attempting the frozen cohort. Setup recovery and "
            "both smoke attempts were charged inside the original deadline. "
            "[First smoke records](setup_failure_1_smoke.json) · [Passing smoke records](smoke.json)", "",
        ]
    if critical or ledger.get("error"):
        lines += ["Failures", "", *(f"- {item}" for item in critical),
                  *([f"- {ledger['error']}"] if ledger.get("error") else []), ""]
    lines += [
        "## Reproduction", "", "```powershell", f"{COMMAND} run", f"{COMMAND} report", "```", "",
        "The runner uses Python with `psutil` and the previously trained portable models. A matching prior "
        "`ssp_paper` executable is reused when present, and CMake builds the existing native solver otherwise.", "",
        "To collect independent timings from the same frozen initial cohort into a new directory, pass "
        "`--output-dir results/pi_depth1_cross_size_2h_repeat` and "
        "`--frozen-cohort results/pi_depth1_cross_size_2h_v1/cohort.csv` on the run command.", "",
        "[Raw solver rows](solver_results.csv) · [Summary](summary.json) · [Budget](budget.json)",
    ]
    a1.atomic(out / "REPORT.md", ("\n".join(lines) + "\n").encode("utf-8"))
    return summary


def persist_budget(out, budget, ledger):
    elapsed = max(0., budget.clock() - budget.start)
    ledger.update(elapsed_seconds=elapsed, unspent_seconds=max(0., LIMIT - elapsed),
                  overrun_seconds=max(0., elapsed - LIMIT),
                  controller_other_seconds=max(0., elapsed - ledger["solver_seconds"] - ledger["setup_seconds"]
                                               - ledger["reporting_seconds"]))
    a1.save(out / "budget.json", ledger)


def verify_frozen(path, initial):
    rows = read_csv(path)
    if len(rows) != len(initial) or any(
        any(str(actual[field]) != saved[field] for field in COHORT_FIELDS) for actual, saved in zip(initial, rows)
    ):
        raise ValueError("Frozen cohort differs from the deterministic leakage-checked selection")


def campaign(out, frozen=None):
    budget = Budget(ENTRY)
    out.mkdir(parents=True, exist_ok=True)
    with a2.writer(out):
        recovery = None
        prior_solver_seconds = 0.
        if (out / "solver_results.csv").exists():
            retired = a1.read(out / "budget.json")
            if read_csv(out / "solver_results.csv") or retired["stop_reason"] not in ("CONFLICT_BLOCKED", "CONTROLLER_ERROR"):
                raise ValueError("Existing benchmark is preserved. Use the report command or a fresh output directory.")
            if retired["stop_reason"] == "CONTROLLER_ERROR":
                if any(out.glob("runs/[0-9]*")):
                    raise ValueError("A cohort solver was previously attempted. The existing run is preserved.")
                recovery = 1 + int(retired.get("setup_retry", 0))
                start_wall = datetime.fromisoformat(retired["start_timestamp"]).timestamp()
                start = retired.get("monotonic_start", time.monotonic() - (time.time() - start_wall))
                budget = Budget(start)
                prior_solver_seconds = retired["solver_seconds"]
                a1.save(out / f"setup_failure_{recovery}_budget.json", retired)
                if (out / "smoke.json").is_file():
                    shutil.copyfile(out / "smoke.json", out / f"setup_failure_{recovery}_smoke.json")
        ledger = dict(start_timestamp=datetime.fromtimestamp(
            time.time() - (time.monotonic() - budget.start), timezone.utc).isoformat(), stop_reason="RUNNING",
                      monotonic_start=budget.start, setup_retry=recovery or 0,
                      wall_limit_seconds=LIMIT, reporting_reserve_seconds=REPORT_RESERVE, solver_seconds=prior_solver_seconds,
                      setup_seconds=0., reporting_seconds=0., conflicts=[], error=None)
        write_csv(out / "solver_results.csv", RUN_FIELDS, [])
        persist_budget(out, budget, ledger)
        attempted = []
        setup_finished = False
        try:
            ledger["conflicts"] = conflicts()
            if ledger["conflicts"]:
                ledger["stop_reason"] = "CONFLICT_BLOCKED"
                return
            a1.read(STUDENTS / "data_manifest.json")
            for file in (STUDENTS / "REPORT.md", DATASET / "e11_audit/split_assignments.csv"):
                if not file.is_file():
                    raise FileNotFoundError(file)
            models, previous = model_paths()
            catalog_path = ROOT / "data/catalog.csv"
            catalog = {r["instance_id"]: r for r in read_csv(catalog_path)}
            excluded_ids, excluded_hashes, evidence = exclusions(catalog, previous)
            pool, rejected = cohort_pool(catalog, excluded_ids, excluded_hashes)
            shortfalls = {n: max(0, count - len(pool[n])) for n, count in PLANNED.items()}
            chosen = [item for n, count in PLANNED.items() for item in pool[n][:count]]
            initial = [dict(item, stage="initial", selection_index=i) for i, item in enumerate(chosen, 1)]
            if frozen:
                verify_frozen(frozen, initial)
            if recovery and (out / "cohort.csv").exists():
                verify_frozen(out / "cohort.csv", initial)
            else:
                write_csv(out / "cohort.csv", COHORT_FIELDS, initial)
            write_csv(out / "cohort_extension.csv", COHORT_FIELDS, [])
            write_csv(out / "exclusions.csv", ("instance_id", "n_jobs", "family", "reason", "sources"), rejected)
            manifest = dict(models=models, feature_names=FEATURE_NAMES, catalog_sha256=a1.sha(catalog_path),
                            previous_benchmark_manifest_sha256=a1.sha(STUDENTS / "solver_benchmark_manifest.json"),
                            previous_report_sha256=a1.sha(STUDENTS / "REPORT.md"), exclusion_input_hashes=evidence,
                            excluded_ids=len(excluded_ids), rejected_catalog_entries=len(rejected),
                            cohort_sha256=a1.sha(out / "cohort.csv"),
                            eligible_counts={n: dict(Counter(row["family"] for row in pool[n])) for n in CAPS},
                            shortfalls=shortfalls, seed=SEED, caps=CAPS, policy_order_cycles=POLICIES,
                            memo_limit=MEMO, solver_threads=1, model_mode="paper_pi",
                            initialization="original_order", engine_margin_seconds=.25,
                            wall_limit_seconds=LIMIT, reporting_reserve_seconds=REPORT_RESERVE,
                            triplet_overhead_seconds=TRIPLET_OVERHEAD, windows_job_memory_bytes=8 * 1024**3,
                            environment=dict(platform=platform.platform(), cpu=platform.processor(),
                                             logical_cpus=os.cpu_count(), python=sys.version),
                            conflict_check="Process names and known Python campaign controllers checked before each run and during solver execution.")
            a1.save(out / "benchmark_manifest.json", manifest)
            ledger["conflicts"] = conflicts()
            if ledger["conflicts"]:
                ledger["stop_reason"] = "CONFLICT_BLOCKED"
                return
            if not initial or not budget.can_fit(CAPS[int(initial[0]["n_jobs"])]):
                ledger["stop_reason"] = "SOURCE_EXHAUSTED" if not initial else "BUDGET_RESERVE"
                return
            binary = binary_path(previous, out, budget)
            manifest.update(binary=a1.rel(binary), binary_sha256=a1.sha(binary), cohort_frozen_utc=utc())
            a1.save(out / "benchmark_manifest.json", manifest)
            fixture = ROOT / "tests/fixtures/repeated_tools.ssp"
            fixture_name = "smoke_repeated_tools" + (f"_retry{recovery}" if recovery else "")
            fixture_row = dict(instance_id=fixture_name, n_jobs=0, family="fixture", selection_index=0,
                               stage="smoke", normalized_path=a1.rel(fixture), canonical_sha256=a1.sha(fixture))
            smoke = []
            for i, policy in enumerate(POLICIES, 1):
                ledger["conflicts"] = conflicts()
                if ledger["conflicts"]:
                    ledger["stop_reason"] = "CONFLICT_BLOCKED"
                    return
                row, collision = run_policy(binary, out, fixture_row, policy, i, -i, models, budget, cap=8)
                smoke.append(row)
                ledger["solver_seconds"] += row["elapsed_seconds"]
                if collision:
                    ledger.update(conflicts=collision, stop_reason="CONFLICT_BLOCKED")
                    return
            a1.save(out / "smoke.json", smoke)
            _, critical = group_runs(smoke)
            if critical or any(row["status"] != "PROVEN" for row in smoke):
                raise RuntimeError(f"Non-cohort smoke failed: {critical or [(r['policy'], r['termination_reason']) for r in smoke]}")
            ledger["setup_seconds"] = time.monotonic() - budget.start - ledger["solver_seconds"]
            setup_finished = True
            persist_budget(out, budget, ledger)
            print(f"Frozen cohort {[(r['instance_id'], r['n_jobs']) for r in initial]}", flush=True)

            def triplet(instance):
                cap = CAPS[int(instance["n_jobs"])]
                if not budget.can_fit(cap):
                    return "BUDGET_RESERVE"
                instance_path = ROOT / instance["normalized_path"]
                if a1.sha(instance_path) != instance["canonical_sha256"]:
                    raise ValueError(f"Frozen instance changed: {instance['instance_id']}")
                shift = (instance["selection_index"] - 1) % len(POLICIES)
                order = POLICIES[shift:] + POLICIES[:shift]
                for position, policy in enumerate(order, 1):
                    blocked = conflicts()
                    if blocked:
                        ledger["conflicts"] = blocked
                        return "CONFLICT_INTERRUPTED" if attempted else "CONFLICT_BLOCKED"
                    if policy != "pi" and a1.sha(ROOT / models[policy]["path"]) != models[policy]["sha256"]:
                        raise ValueError(f"Frozen model changed during run: {policy}")
                    row, collision = run_policy(binary, out, instance, policy, position,
                                                len(attempted) + 1, models, budget)
                    append_csv(out / "solver_results.csv", RUN_FIELDS, row)
                    attempted.append(row)
                    ledger["solver_seconds"] += row["elapsed_seconds"]
                    persist_budget(out, budget, ledger)
                    print(f"{instance['instance_id']} | {policy} | {row['status']} | {row['elapsed_seconds']:.3f}s", flush=True)
                    if collision:
                        ledger["conflicts"] = collision
                        return "CONFLICT_INTERRUPTED"
                    _, critical = group_runs(attempted)
                    if critical:
                        ledger["error"] = "; ".join(critical)
                        return "CRITICAL_FAILURE"
                return None

            for instance in initial:
                reason = triplet(instance)
                if reason:
                    ledger["stop_reason"] = reason
                    return
            selection = len(initial)
            for n in (20, 25):
                for candidate in pool[n][PLANNED[n]:]:
                    if not budget.can_fit(CAPS[n]):
                        ledger["stop_reason"] = "BUDGET_RESERVE"
                        return
                    selection += 1
                    instance = dict(candidate, stage="extension", selection_index=selection)
                    append_csv(out / "cohort_extension.csv", COHORT_FIELDS, instance)
                    reason = triplet(instance)
                    if reason:
                        ledger["stop_reason"] = reason
                        return
            ledger["stop_reason"] = "SOURCE_EXHAUSTED"
        except KeyboardInterrupt:
            ledger["stop_reason"] = "CONTROLLER_INTERRUPTED"
        except (OSError, ValueError, RuntimeError) as error:
            ledger.update(stop_reason="CONTROLLER_ERROR", error=str(error))
        finally:
            if not setup_finished:
                ledger["setup_seconds"] = max(0., time.monotonic() - budget.start - ledger["solver_seconds"])
            report_start = time.monotonic()
            persist_budget(out, budget, ledger)
            summary = summarize(out)
            ledger["reporting_seconds"] = time.monotonic() - report_start
            persist_budget(out, budget, ledger)
            summarize(out)
            ledger["reporting_seconds"] = time.monotonic() - report_start
            persist_budget(out, budget, ledger)
            print(f"{ledger['stop_reason']} with {summary['full_triplets']} fully paired triplets", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "report"))
    parser.add_argument("--output-dir", type=Path, default=OUT)
    parser.add_argument("--frozen-cohort", type=Path)
    args = parser.parse_args()
    out = args.output_dir.resolve()
    if out.parent != RESULTS or out in (DATASET, STUDENTS):
        parser.error("output must be a new benchmark directory directly under results/")
    if args.mode == "run":
        if out.exists() and not (out / "budget.json").exists() and any(out.iterdir()):
            parser.error("output directory belongs to another experiment")
        campaign(out, args.frozen_cohort)
    else:
        summarize(out)


if __name__ == "__main__":
    main()
