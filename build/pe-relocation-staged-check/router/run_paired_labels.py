"""Bounded original-instance PI/PE runtime collection from shared C-B&B snapshots."""

import time

ENTRY = time.perf_counter()

import argparse
from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import io
import json
import math
import os
from pathlib import Path
import platform
import random
import sys

import psutil

import run_cbb as router
from paired_journal import ARMS, CUTS, LEDGER, PAIRS, PRE, STREAMS, CampaignBudget, Journal, atomic_bytes, atomic_json
from paired_metrics import compute_features, feature_schema, gap_bucket, pair_targets

PI = router.PI
targeted = router.targeted
ROOT = router.ROOT
DEFAULT_OUTPUT = ROOT / "results/cbb_router_dataset_v1/online/pilot_v1"
VERSION = 1
BUCKETS = ("<=2", "3-4", "5-6", "7-10", ">10", "undefined")


def schema(name):
    return targeted.a1.read(ROOT / name)


def audit_registry(split, extension, reserved, budget):
    verified = router.balanced.scan_inputs(split, budget, e11_train_precedence=True, reserved_manifests=reserved)
    eligible = dict(verified["original"])
    evidence = dict(verified["evidence"])
    if extension:
        approval = targeted.a1.read(extension)
        approved_records = approval.get("originals", approval.get("train_extension")) if isinstance(approval, dict) else None
        if not isinstance(approved_records, list):
            raise ValueError("Train extension requires evidence and an originals or train_extension array")
        # Previously approved extensions cite the compatible frozen inputs. Additional holds may only subtract.
        expected = approval["evidence"]
        if not isinstance(expected, dict) or set(expected) - evidence.keys() or any(
                evidence[path] != digest for path, digest in expected.items()):
            raise ValueError("Approved extension evidence disagrees with the frozen inputs")
        core = set(evidence) - {targeted.a1.rel(path) if PI in path.resolve().parents else str(path.resolve())
                                for path in reserved}
        if not core <= expected.keys():
            raise ValueError("Approved extension omits required frozen evidence")
        admitted = set()
        for row in approved_records:
            name = row["parent_id"]
            source = verified["catalog"].get(name)
            if (source is None or name in verified["folds"] or source["n"] < 15
                    or name in admitted or row != router.balanced.manifest_parent(dict(source, split="train_extension"))):
                raise ValueError(f"Ineligible or unauthenticated approved extension original: {name}")
            admitted.add(name)
            if name in verified["extension"]:
                eligible[name] = dict(source, split="train_extension")
        evidence[str(extension.resolve())] = targeted.a1.sha(extension)
    return verified, eligible, evidence


def candidate_plan(verified, eligible, families, sizes, seed):
    groups = defaultdict(list)
    observed_fingerprints = {}
    plan = []
    for name, catalog in sorted(verified["catalog"].items()):
        parent = eligible.get(name)
        group = catalog["family"], catalog["n"]
        reason, alias = None, None
        if name in verified["blocked_ids"]:
            reason = "EVALUATION_OR_ALIAS_EXCLUDED"
        elif parent is None:
            reason = "NO_TRAIN_APPROVAL"
        elif (families and group[0] not in families) or (sizes and group[1] not in sizes):
            reason = "FILTERED_FAMILY_OR_SIZE"
        elif catalog["input_fingerprint"] in observed_fingerprints:
            reason = "DUPLICATE_FINGERPRINT"
            alias = observed_fingerprints[catalog["input_fingerprint"]]
        row = dict(instance_id=name, family=group[0], n_jobs=group[1], split=parent["split"] if parent else
                   verified["folds"].get(name), fingerprint=catalog["input_fingerprint"],
                   source_relative_path=catalog["source_relative_path"], normalized_path=catalog["path"],
                   raw_sha256=catalog["raw_sha256"], parser="normalized_ssp_catalog_json",
                   status=reason or "SELECTABLE", alias_of=alias, preprocess_priority=None, gap_bucket="undefined")
        if reason is None:
            observed_fingerprints[catalog["input_fingerprint"]] = name
            groups[group].append(row)
        plan.append(row)
    # Start with larger groups, while each family and size gets one slot per rotation.
    rng = random.Random(seed)
    strata = sorted(groups, key=lambda key: (-key[1], key[0]))
    queues = []
    for key in strata:
        rng.shuffle(groups[key])
        queues.append(deque(groups[key]))
    priority = 0
    while any(queues):
        for queue in queues:
            if queue:
                priority += 1
                queue.popleft()["preprocess_priority"] = priority
    return plan


def choose_ready(ready, finished, arms, limit):
    counts = Counter(pair["gap_bucket"] for pair in finished)
    strata = Counter((pair["family"], pair["n_jobs"]) for pair in finished)
    selected = []
    remaining = list(ready)
    while remaining and len(selected) < limit:
        index = min(range(len(remaining)), key=lambda i: (
            -len(arms[remaining[i]["key"]]),
            counts[remaining[i]["gap_bucket"]],
            strata[remaining[i]["family"], remaining[i]["n_jobs"]],
            remaining[i]["preprocess_priority"],
        ))
        row = remaining.pop(index)
        counts[row["gap_bucket"]] += 1
        strata[row["family"], row["n_jobs"]] += 1
        selected.append(row)
    return selected


def arm_order(rank):
    return ["PI", "PE"] if rank % 2 else ["PE", "PI"]


def validate_arm(result, snapshot, algorithm, cap):
    diag = result.get("diagnostics") or {}
    wall = diag.get("charged_wall_seconds")
    status = result["status"]
    reason = None
    if (result.get("algorithm") != algorithm or result.get("snapshot_sha256") != snapshot["sha256"]
            or result.get("initial_witness") != snapshot["witness"]
            or result.get("initial_UB") != snapshot["UB"] or result.get("initial_LB") != snapshot["LB"]):
        reason = "SNAPSHOT_MISMATCH"
    elif status in ("PROVEN", "TIME_LIMIT"):
        instance = snapshot["instance"]
        witness, ub, lb = result.get("witness"), result.get("UB"), result.get("valid_LB")
        if (not witness or sorted(witness) != list(range(instance["n"]))
                or ub != router.balanced.witness_objective(instance, witness)
                or type(lb) is not int or not snapshot["LB"] <= lb <= ub <= snapshot["UB"]):
            reason = "UNVERIFIED_WITNESS_OR_BOUND"
        elif (wall is None or not math.isfinite(wall) or wall < 0
              or not math.isclose(diag.get("effective_watchdog_cap_seconds") or 0., cap, abs_tol=1e-6)):
            reason = "NO_EQUAL_CAP_OBSERVATION"
        elif status == "PROVEN" and (wall > cap or not result.get("optimality_proven")
                                     or result.get("optimal_objective") != ub or lb != ub):
            reason = "INVALID_OR_LATE_PROOF"
        elif status == "TIME_LIMIT" and (result.get("optimality_proven") or diag.get("watchdog") == "GLOBAL_DEADLINE"
                                        or result.get("optimal_objective") is not None):
            reason = "INVALID_OR_GLOBAL_TIMEOUT"
    else:
        reason = result.get("termination_reason") or "SOLVER_ERROR"
    return dict(status="ERROR" if reason else status, error_reason=reason, observed_wall_seconds=wall,
                solver_cap_seconds=cap, partial_telemetry=status == "TIME_LIMIT" and result.get("nodes") is not None,
                native=result)


def make_pair(pre, arms, spec):
    snapshot = pre["snapshot"]
    if snapshot["status"] != "ROUTE_ELIGIBLE":
        raise ValueError("A preprocessing proof cannot produce a pair")
    if arms["PI"]["status"] == arms["PE"]["status"] == "PROVEN":
        if arms["PI"]["native"]["optimal_objective"] != arms["PE"]["native"]["optimal_objective"]:
            arms = {name: dict(arm, status="ERROR", error_reason="OPTIMUM_DISAGREEMENT") for name, arm in arms.items()}
    cap = spec["solver_cap_seconds"]
    load = snapshot["preprocessing_wall_seconds"]
    observed = [arm["observed_wall_seconds"] for arm in arms.values()]
    return dict(schema_version=VERSION, key=pre["key"], instance_id=pre["instance_id"],
                family=pre["family"], n_jobs=pre["n_jobs"], split=pre["split"],
                fingerprint=pre["fingerprint"], gap_bucket=pre["gap_bucket"],
                snapshot_sha256=snapshot["sha256"], snapshot_schema_version=snapshot["schema_version"],
                solver_sha256=spec["worker_sha256"], specification_sha256=spec["sha256"],
                published_fidelity=snapshot["published_fidelity"], author_parity_verified=False,
                timing_eligible=spec["workers"] == 1, arms=arms, order=pre["order"],
                t_pre=load, feature_wall_seconds=pre["feature_wall_seconds"], features=pre["features"],
                collection_service_seconds=None if None in observed else load+sum(observed),
                **pair_targets(arms, cap, load, snapshot["baseline_route"]))


def restore(journal):
    pre, complete, arms = {}, {}, defaultdict(dict)
    for row in journal.rows[PRE]:
        if row["key"] in pre:
            raise ValueError("Duplicate committed preprocessing")
        pre[row["key"]] = row
    for row in journal.rows[ARMS]:
        key, name = row["key"], row["algorithm"]
        if key not in pre or name in arms[key]:
            raise ValueError("Duplicate or orphan committed exact arm")
        arms[key][name] = row["observation"]
    for row in journal.rows[PAIRS] + [r for r in journal.rows[CUTS] if r["event"] == "UNUSABLE_PAIR"]:
        if row["key"] in complete:
            raise ValueError("Duplicate committed pair")
        complete[row["key"]] = row
    return pre, arms, complete


def plan_csv(plan):
    contents = io.StringIO(newline="")
    writer = csv.DictWriter(contents, fieldnames=list(plan[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(plan)
    return contents.getvalue().encode("utf-8")


def campaign_keys(plan, dataset):
    return {row["instance_id"]: router.fingerprint({"original_fingerprint": row["fingerprint"],
                                                     "specification_sha256": dataset})
            for row in plan if row["status"] == "SELECTABLE"}


def work_batch(executor, jobs, budget, cap, handler, commit):
    durable = [dict(key=job["key"], instance_id=job["instance_id"], phase=job["phase"]) for job in jobs]
    budget.book(durable, cap)
    futures = {executor.submit(handler, job): job for job in jobs}
    for future in as_completed(futures):
        job = futures[future]
        value = future.result()
        durable = [item for item in durable if item["key"] != job["key"]]
        records = commit(job, value)
        budget.checkpoint(active=durable, records=records, lease=None if durable else min(2., budget.left()))


def collect(registry, plan, budget, spec, worker):
    pre, arms, complete = restore(budget.journal)
    keys = campaign_keys(plan, spec["sha256"])
    selectable = sorted((dict(row, key=keys[row["instance_id"]]) for row in plan if row["status"] == "SELECTABLE"),
                        key=lambda row: row["preprocess_priority"])
    todo = deque(row for row in selectable if row["key"] not in pre)
    workers, pcap, solver_cap = (spec[name] for name in ("workers", "preprocess_cap_seconds", "solver_cap_seconds"))
    memory = spec["memory_limit_bytes_per_worker"]
    gaps, config = set(spec["gaps"]), spec["preprocess"]
    def instance(row):
        return router.pick_training(registry, row["instance_id"])

    def prepare(row):
        started = budget.clock()
        original = instance(row)
        try:
            snapshot, diagnostic = router.prepare(worker, original, budget, config, cap=pcap, memory_bytes=memory)
        except (OSError, targeted.BudgetExpired) as error:
            snapshot, diagnostic = None, dict(status="ERROR", termination_reason=type(error).__name__, error=str(error))
        duration = budget.clock()-started
        features, feature_seconds = None, None
        bucket = gap_bucket(snapshot["gap"] if snapshot else None)
        status = snapshot["status"] if snapshot else diagnostic["status"]
        if status == "ROUTE_ELIGIBLE":
            if not snapshot["published_fidelity"]:
                raise ValueError("Published collection rejected a non-published snapshot")
            before = budget.clock()
            features = compute_features(snapshot)
            feature_seconds = budget.clock()-before
            status = "READY" if not gaps or bucket in gaps else "FILTERED_GAP"
        return dict(row, status=status, snapshot=snapshot, preprocessing=diagnostic, t_pre=duration,
                    feature_wall_seconds=feature_seconds, features=features, gap_bucket=bucket,
                    order=arm_order(row["preprocess_priority"]))

    def save_pre(job, row):
        pre[row["key"]] = row
        return {PRE: [row], CUTS: [] if row["status"] in ("READY", "PREPROCESS_PROVEN") else [
            dict(event=row["status"], key=row["key"], instance_id=row["instance_id"])]}

    def exact(job):
        algorithm = job["phase"]
        snapshot = job["snapshot"]
        try:
            result = router.run_exact_from_snapshot(worker, snapshot, algorithm, solver_cap, budget, instance(job),
                                                     config, memory_bytes=memory)
        except OSError as error:
            return dict(status="ERROR", error_reason="WORKER_LAUNCH_OR_IO", observed_wall_seconds=None,
                        solver_cap_seconds=solver_cap, partial_telemetry=False, native=dict(error=str(error)))
        return validate_arm(result, snapshot, algorithm, solver_cap)

    def save_arm(job, observation):
        key, name = job["key"], job["phase"]
        arms[key][name] = observation
        records = {ARMS: [dict(key=key, algorithm=name, observation=observation,
                              dispatch_gap_rank=job["dispatch_gap_rank"], preprocess_priority=job["preprocess_priority"],
                              gap_bucket=job["gap_bucket"], invocation=budget.journal.state["invocation"])], CUTS: []}
        if observation["status"] != "PROVEN":
            records[CUTS].append(dict(event=observation["status"], key=key, algorithm=name,
                                      error_reason=observation["error_reason"]))
        if len(arms[key]) == 2:
            result = make_pair(pre[key], arms[key], spec)
            complete[key] = result
            if result["pair_status"] == "OBSERVED_PAIR":
                records[PAIRS] = [result]
            else:
                records[CUTS].append(dict(result, event="UNUSABLE_PAIR"))
        return records

    with ThreadPoolExecutor(max_workers=workers) as executor:
        while len(complete) < spec["max_pairs"]:
            budget.check()
            pending = [row for key, row in pre.items() if row["status"] == "READY" and key not in complete]
            pool_target = max(3, 2*workers)
            to_sample = min(workers, len(todo), spec["max_originals"]-len(pre),
                            max(0, pool_target-len(pending)))
            if to_sample and budget.left() >= pcap + .20:
                batch = [dict(todo.popleft(), phase="preprocess") for _ in range(to_sample)]
                work_batch(executor, batch, budget, pcap, prepare, save_pre)
                continue
            if not pending:
                if todo and len(pre) < spec["max_originals"]:
                    return "TIME_LIMIT"
                return "ORIGINAL_LIMIT" if todo else "SOURCE_EXHAUSTED"
            batch = choose_ready(pending, complete.values(), arms, min(workers, spec["max_pairs"]-len(complete)))
            jobs = [dict(row, phase=next(name for name in row["order"] if name not in arms[row["key"]]),
                         dispatch_gap_rank=index+1) for index, row in enumerate(batch)]
            work_batch(executor, jobs, budget, solver_cap, exact, save_arm)
    return "PAIR_LIMIT"


def summarize(journal, reason, spent):
    pre, arms, finalized = restore(journal)
    paired = journal.rows[PAIRS]
    groups = defaultdict(Counter)
    for row in pre.values():
        group = groups[(row["family"], row["n_jobs"], row["gap_bucket"])]
        group["preprocessed"] += 1
        group[row["status"]] += 1
        group["attempted_pairs"] += bool(arms[row["key"]])
    for row in paired:
        group = groups[(row["family"], row["n_jobs"], row["gap_bucket"])]
        group["observed_pairs"] += 1
        group[row["proof_comparison"]] += 1
    services = [row["collection_service_seconds"] for row in paired if row["collection_service_seconds"] is not None]
    pre_wall = sum(row["t_pre"] for row in pre.values())
    arm_wall = sum(arm["observed_wall_seconds"] or 0 for values in arms.values() for arm in values.values())
    feature_wall = sum(row["feature_wall_seconds"] or 0 for row in pre.values())
    both_proved = sum(row["proof_comparison"] == "BOTH_PROVED" for row in paired)
    arm_proofs = sum(arm["status"] == "PROVEN" for values in arms.values() for arm in values.values())
    spec = journal.state["config"]
    independent_clock = not spec or spec["workers"] == 1
    return dict(stop_reason=reason, invocation=journal.state["invocation"],
                published_fidelity=True if spec else None, timing_eligible=independent_clock,
                spent_budget_seconds=spent, budget_limit_seconds=journal.state["budget"]["limit_seconds"],
                invocation_count=journal.state["invocation"], preprocessed=len(pre),
                preprocessing_status=dict(Counter(row["status"] for row in pre.values())),
                published_routes=dict(Counter(row["snapshot"]["baseline_route"] for row in pre.values()
                                             if row["snapshot"] and row["snapshot"]["status"] == "ROUTE_ELIGIBLE")),
                pairs_attempted=sum(bool(values) for values in arms.values()), pairs_finalized=len(finalized),
                complete_pairs=len(paired), unusable_pairs=len(finalized)-len(paired),
                both_proved=both_proved, both_timed_out=sum(row["proof_comparison"]=="BOTH_CENSORED" for row in paired),
                proof_combinations=dict(Counter("/".join(row["arms"][name]["status"] for name in ("PI","PE"))
                                                for row in finalized.values())),
                winners=dict(Counter(row["winner_proof"] for row in paired)),
                exact_arm_status=dict(Counter(arm["status"] for values in arms.values() for arm in values.values())),
                average_pair_collection_service_seconds=sum(services)/len(services) if services else None,
                solver_proofs=arm_proofs, feature_work_seconds=feature_wall,
                preprocessing_work_seconds=pre_wall, exact_arm_work_seconds=arm_wall,
                external_setup_and_scheduling_seconds=max(0., spent-pre_wall-arm_wall-feature_wall)
                if independent_clock else None,
                pairs_per_hour=3600*len(paired)/spent if spent else None,
                both_proved_pairs_per_hour=3600*both_proved/spent if spent else None,
                by_stratum=[dict(family=f, n_jobs=n, gap_bucket=g, **counts)
                            for (f,n,g),counts in sorted(groups.items())])


def write_report(journal, budget, reason):
    budget.checkpoint(lease=max(0., budget.deadline-budget.clock()), active=[])
    for name in STREAMS:
        path = journal.directory / name
        if not path.exists():
            atomic_bytes(path, b"")
    summary = summarize(journal, reason, budget.spent())
    atomic_json(journal.directory / "summary.json", summary)
    lines = [
        "# Bounded C-B&B paired timing review", "",
        f"Stop reason **{reason}**. The controller preprocessed **{summary['preprocessed']}** originals "
        f"and attempted **{summary['pairs_attempted']}** pairs. It committed **{summary['complete_pairs']}** "
        f"valid observations and **{summary['unusable_pairs']}** unusable pairs.",
        "", f"**{summary['both_proved']}** pairs proved both arms. **{summary['both_timed_out']}** pairs "
        "were censored on both arms. A censored arm has a null time-to-proof target.",
        "", f"Charged cumulative wall time at report construction was **{summary['spent_budget_seconds']:.3f} s**. "
        "The finalized budget ledger includes reporting and shutdown.",
        "", f"Preprocessing statuses {json.dumps(summary['preprocessing_status'], sort_keys=True)}.",
        f"PI/PE proof combinations {json.dumps(summary['proof_combinations'], sort_keys=True)}.",
        f"Proof winners {json.dumps(summary['winners'], sort_keys=True)}.",
        "", "| Family | Jobs | Gap bucket | Preprocessed | Preprocess proofs | Attempted pairs | Observed pairs |",
        "| --- | ---: | --- | ---: | ---: | ---: | ---: |",
    ]
    for row in summary["by_stratum"]:
        lines.append(f"| {row['family']} | {row['n_jobs']} | {row['gap_bucket']} | {row['preprocessed']} | "
                     f"{row.get('PREPROCESS_PROVEN',0)} | {row['attempted_pairs']} | {row.get('observed_pairs',0)} |")
    lines.extend(["", "The label journal stores observed proof times separately from capped charged costs. "
                  "Ordinal rotation balances PI-first and PE-first trials in preprocessing order. "
                  "Parallel timing is diagnostic because independent workers contend for CPU and memory. "
                  "Production allocation remains pending the Router oracle audit.", ""])
    atomic_bytes(journal.directory / "RUN_REVIEW.md", "\n".join(lines).encode("utf-8"))
    budget.finish(summary)
    return summarize(journal, reason, journal.state["budget"]["spent_seconds"])


CONFIG_FIELDS = ("split_file", "approved_train_extension", "reserved_manifest", "families", "sizes", "gaps",
                 "workers", "seed", "solver_cap_seconds", "preprocess_cap_seconds", "max_pairs", "max_originals")
DEFAULTS = dict(split_file=str(targeted.DEFAULT_SPLIT), approved_train_extension=None, reserved_manifest=[],
                families=[], sizes=[], gaps=[], workers=1, seed=42, solver_cap_seconds=.5,
                preprocess_cap_seconds=6., global_budget_seconds=120., max_pairs=4, max_originals=6)


def absolute_options(options):
    for name in ("split_file", "approved_train_extension"):
        if options[name]:
            options[name] = str(Path(options[name]).resolve())
    options["reserved_manifest"] = sorted({str(Path(path).resolve()) for path in options["reserved_manifest"]})
    for name in ("families", "sizes", "gaps"):
        options[name] = sorted(set(options[name]))
    return options


def options_for(args, saved=None):
    options = {name: value for name, value in DEFAULTS.items()}
    if saved:
        options.update(saved["options"])
    options.update({name: getattr(args, name) for name in options if getattr(args, name, None) is not None})
    options = absolute_options(options)
    if saved and options != saved["options"]:
        raise ValueError("Resume requires exactly the frozen campaign options and cumulative budget.")
    physical = psutil.cpu_count(logical=False) or 1
    if not 1 <= options["workers"] <= min(physical, 8):
        raise ValueError(f"Use between 1 and {min(physical,8)} physical-core workers.")
    if min(options["max_pairs"], options["max_originals"], *options["sizes"]) < 1:
        raise ValueError("Pair count, sample count and original sizes must be positive.")
    if args.command in ("pilot", "smoke") and (options["global_budget_seconds"] > 180 or options["max_originals"] > 12):
        raise ValueError("Pilot is bounded to 180 seconds and at most 12 originals.")
    return options


def audit(options, budget):
    split = Path(options["split_file"])
    extension = Path(options["approved_train_extension"]) if options["approved_train_extension"] else None
    reserved = list(map(Path, options["reserved_manifest"]))
    verified, eligible, evidence = audit_registry(split, extension, reserved, budget)
    plan = candidate_plan(verified, eligible, options["families"], options["sizes"], options["seed"])
    if not any(row["status"] == "SELECTABLE" for row in plan):
        raise ValueError("No audited originals match the selected family and size filters.")
    return eligible, evidence, plan


def dry_run(options):
    with router.Budget(options["global_budget_seconds"]) as budget:
        _, evidence, plan = audit(options, budget)
    eligible = Counter((row["family"], row["n_jobs"]) for row in plan if row["status"] == "SELECTABLE")
    return dict(published_fidelity=True, native_searches=0, counts_by_decision=dict(Counter(row["status"] for row in plan)),
                by_family_and_size=[dict(family=family, n_jobs=size, eligible=count)
                                    for (family,size),count in sorted(eligible.items())],
                expected_route_coverage=dict(PI=None, PE=None, preprocessing_proven=None,
                    undefined_gap=sum(eligible.values()), reason="Gap and route are observed only after native preprocessing."),
                selection_options=options, frozen_evidence=evidence)


def specification(options, worker, evidence, plan, frozen=None):
    config = router.source_config(router.PAPER_T_MAX)
    router.fidelity_gate(True, config)
    memory = targeted.memory_limit() // options["workers"]
    if frozen:
        if memory < frozen["memory_limit_bytes_per_worker"]:
            raise ValueError("Available worker memory is below the frozen per-worker limit.")
        memory = frozen["memory_limit_bytes_per_worker"]
    source_paths = [ROOT / name for name in ("run_paired_labels.py", "paired_journal.py", "paired_metrics.py",
                    "run_cbb.py", "feature_schema.json", "router_example_schema.json")]
    source_paths.extend(Path(module.__file__) for module in (router.balanced, targeted, targeted.a2))
    spec = dict(options=options, **{key: options[key] for key in CONFIG_FIELDS},
                preprocess=config, worker_sha256=targeted.a1.sha(worker),
                memory_limit_bytes_per_worker=memory,
                exact_algorithms=["PI", "PE"], delta=router.PAPER_DELTA, native_threads=1,
                platforms=dict(system=platform.system(), machine=platform.machine(), processor=platform.processor(),
                               python=platform.python_version()),
                registry_evidence=evidence, plan_sha256=router.fingerprint(plan),
                schema_version=VERSION,
                source_sha256={path.relative_to(ROOT.parent).as_posix(): targeted.a1.sha(path) for path in source_paths})
    return dict(spec, sha256=router.fingerprint(spec))


def protected_output(directory):
    if directory in (PI, ROOT, ROOT.parent, ROOT.parent / "PE-B&B") or any(
            path in directory.parents for path in (PI, ROOT.parent / "PE-B&B", ROOT.parent / ".git")):
        raise ValueError("Choose a dedicated Router output directory outside PI, PE and Git metadata.")
    if directory == Path(directory.anchor):
        raise ValueError("Choose a dedicated campaign directory.")


def run_campaign(args, directory):
    protected_output(directory)
    if args.command != "resume" and directory.exists() and any(
            item.name != ".writer.lock" and not (item.name.startswith(".label_commit.json.") and item.suffix == ".tmp")
            for item in directory.iterdir()):
        raise ValueError("Output is nonempty. Resume an existing paired journal or choose a new directory.")
    if args.command == "resume" and not (directory / LEDGER).is_file():
        raise ValueError("No paired campaign exists at this output directory.")
    with targeted.a2.writer(directory):
        resume = args.command == "resume"
        existing = Journal(directory) if resume else None
        # A timeout during initial setup may leave the ledger without a specification.
        request = existing.state.get("request") if resume else None
        saved = (existing.state["config"] or request) if resume else None
        if resume and saved is None and (directory / "requested_options.json").is_file():
            saved = {"options": targeted.a1.read(directory / "requested_options.json")}
        if resume and saved is None:
            saved = {"options": dict(DEFAULTS, global_budget_seconds=existing.state["budget"]["limit_seconds"])}
        options = options_for(args, saved)
        worker_path = str(args.worker.resolve()) if args.worker else (request or {}).get("worker_path")
        journal = Journal(directory, repair=True) if resume else Journal(
            directory, new_limit=options["global_budget_seconds"],
            request=dict(options=options, worker_path=worker_path))
        budget = CampaignBudget(journal, ENTRY)
        if budget.prior >= budget.limit or (resume and journal.state["stop_reason"] in
                                          ("PAIR_LIMIT", "SOURCE_EXHAUSTED", "ORIGINAL_LIMIT")):
            return summarize(journal, journal.state["stop_reason"] or "TIME_LIMIT", budget.prior)
        reason = "TIME_LIMIT"
        with budget:
            budget.begin()
            try:
                if not (directory / "requested_options.json").exists():
                    atomic_json(directory / "requested_options.json", options)
                worker = Path(worker_path) if worker_path else router.worker_at(ROOT / "build")
                if not worker.is_file():
                    raise ValueError("The Task 1 native worker is missing.")
                registry, evidence, plan = audit(options, budget)
                frozen = journal.state["config"]
                spec = specification(options, worker, evidence, plan, frozen)
                if frozen and spec != frozen:
                    raise ValueError("Resume differs from the frozen worker, registry, configuration or host context.")
                if not frozen:
                    atomic_bytes(directory / "candidate_originals.csv", plan_csv(plan))
                    for name in ("feature_schema.json", "router_example_schema.json"):
                        atomic_json(directory / name, schema(name))
                    atomic_json(directory / "training_provenance.json", spec)
                    budget.checkpoint(config=spec)
                budget.setup = False
                reason = collect(registry, plan, budget, spec, worker)
            except targeted.BudgetExpired:
                reason = "TIME_LIMIT"
            return write_report(journal, budget, reason)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("dry-run", "pilot", "smoke", "run", "resume", "report"):
        sub = commands.add_parser(command)
        sub.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
        if command == "report":
            continue
        sub.add_argument("--worker", type=Path)
        sub.add_argument("--split-file", type=Path)
        sub.add_argument("--approved-train-extension", type=Path)
        sub.add_argument("--reserved-manifest", action="append", type=Path)
        sub.add_argument("--families", nargs="+")
        sub.add_argument("--sizes", nargs="+", type=int)
        sub.add_argument("--gaps", nargs="+", choices=BUCKETS)
        for name in ("workers", "seed", "max_pairs", "max_originals"):
            sub.add_argument("--" + name.replace("_", "-"), type=int)
        for name in ("solver_cap_seconds", "preprocess_cap_seconds", "global_budget_seconds"):
            sub.add_argument("--" + name.replace("_", "-"), type=router.positive)
    args = parser.parse_args()
    try:
        if args.command == "dry-run":
            result = dry_run(options_for(args))
        elif args.command == "report":
            journal = Journal(args.output_dir.resolve())
            result = summarize(journal, journal.state["stop_reason"] or "UNCLEAN_OR_ACTIVE",
                               journal.state["budget"]["spent_seconds"])
        else:
            result = run_campaign(args, args.output_dir.resolve())
    except (KeyError, ValueError, OSError, RuntimeError, targeted.BudgetExpired) as error:
        parser.exit(2, f"{type(error).__name__}: {error}\n")
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
