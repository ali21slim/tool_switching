"""Plan, collect, resume or inspect a bounded PI/PE Router campaign."""

import time

ENTRY = time.perf_counter()

import argparse
from collections import Counter
import json
import math
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryFile

import run_paired_labels as base
from paired_journal import (ARMS, CUTS, LEDGER, PAIRS, PRE, STREAMS, CampaignBudget, Journal, atomic_bytes,
                            atomic_json, json_line)
from router_readiness_collection import CAPS, collect, decisive, job_band, paired_schema, parse_caps, tier_index, usable_tier
from router_readiness_data import development_partition

DEFAULT_BUDGET = 900.
DEFAULT_OUTPUT = base.ROOT / "results/cbb_router_dataset_v1/online/readiness_enriched_v1"
ENRICHED_OUTPUT = base.ROOT / "results/cbb_router_dataset_v1/online/readiness_enriched_v2"
DIAGNOSTIC_OUTPUT = base.ROOT / "results/cbb_router_dataset_v1/online/readiness_without_hgs_v2"


def native_provenance(worker):
    cache = worker.parent / "CMakeCache.txt"
    if not cache.exists():
        cache = worker.parent.parent / "CMakeCache.txt"
    if not cache.exists() or "CMAKE_BUILD_TYPE:STRING=Release" not in cache.read_text(errors="replace"):
        raise ValueError("Use the Router CMake Release worker. Run router/run_cbb.py smoke to build it.")
    commit = check_output(["git", "rev-parse", "HEAD"], cwd=base.ROOT.parent, text=True).strip()
    return dict(commit=commit, compile_mode="Release")


def make_plan(options, verified, eligible):
    plan = base.candidate_plan(verified, eligible, [], [], options["seed"])
    buckets = {}
    for row in plan:
        if row["status"] == "SELECTABLE":
            buckets.setdefault((row["family"], job_band(row["n_jobs"])), []).append(row)
    # Balance original bands and families, favoring larger instances within each band.
    queues = [sorted(rows, key=lambda r: (-r["n_jobs"], r["preprocess_priority"]))
              for _, rows in sorted(buckets.items(), key=lambda item: (
                  -max(r["n_jobs"] for r in item[1]), item[0]))]
    priority = 0
    for offset in range(max(map(len, queues), default=0)):
        for queue in queues:
            if offset < len(queue):
                priority += 1
                queue[offset]["preprocess_priority"] = priority
    if not priority:
        raise ValueError("No eligible frozen TRAIN originals")
    return plan


def stratified_plan(options, verified, eligible):
    plan = base.candidate_plan(verified, eligible, [], [], options["seed"])
    groups = {}
    for row in plan:
        if row["status"] != "SELECTABLE":
            continue
        parent = eligible[row["instance_id"]]
        job_masks = [sum(1 << k for k, needed in enumerate(job) if needed) for job in parent["requirements"]]
        pairs = [bin(first | second).count("1") <= parent["c"] for i, first in enumerate(job_masks)
                 for second in job_masks[i+1:]]
        sharing = min(3, 4 * sum(pairs) // len(pairs)) if pairs else 0
        row["sharing_quartile"] = sharing
        groups.setdefault((row["n_jobs"], row["family"], sharing), []).append(row)
    for row in plan:
        row.setdefault("sharing_quartile", None)
    queues = [sorted(rows, key=lambda row: row["preprocess_priority"])
              for _, rows in sorted(groups.items(), key=lambda item: (-item[0][0], item[0][1], item[0][2]))]
    priority = 0
    for offset in range(max(map(len, queues), default=0)):
        for queue in queues:
            if offset < len(queue):
                priority += 1
                queue[offset]["preprocess_priority"] = priority
    if not priority:
        raise ValueError("No eligible frozen TRAIN originals")
    return plan


def snapshot_summary(journal, spec):
    latest = tier_index(journal.rows[ARMS], spec["paired_caps_seconds"])
    pre = journal.rows[PRE]
    finalized = {p["key"]: p for p in journal.rows[PAIRS]}
    failed = {r["key"] for r in journal.rows[CUTS] if r["event"] == "UNUSABLE_PAIR"}
    provisional = {}
    for row in pre:
        if row["status"] == "READY" and row["key"] not in finalized and row["key"] not in failed:
            available = usable_tier(row, latest, spec)
            if available:
                provisional[row["key"]] = available
    return dict(pipeline_variant=spec["pipeline_variant"], solver_commit=spec["solver_commit"],
                eligible=spec["eligible_count"], preprocessed=len(pre), pre_status=dict(Counter(r["status"] for r in pre)),
                exact_attempts=len(journal.rows[ARMS]), exact_stage_status=dict(Counter(
                    f'{r["tier"]}/{r["observation"]["status"]}' for r in journal.rows[ARMS])),
                finalized_pairs=len(finalized), budget_limited_complete_pairs=len(provisional),
                valid_pairs=len(finalized)+len(provisional), unusable_pairs=len(failed),
                identifiable=sum(decisive(p) for p in finalized.values()))


def destination(directory, command):
    base.protected_output(directory)
    if any((p / LEDGER).is_file() or (p / "audit_manifest.json").is_file() for p in directory.parents):
        raise ValueError("Choose a separate directory outside existing campaigns and audits")
    if directory.exists() and not directory.is_dir():
        raise ValueError("The campaign output is not a directory")
    if command == "start" and directory.exists() and any(p.name != ".writer.lock" for p in directory.iterdir()):
        raise ValueError("Choose a new campaign directory or use resume")
    if command != "start" and not (directory / LEDGER).is_file():
        raise ValueError("No committed campaign ledger in this output directory")


def settings(args, journal=None):
    hours = 3600 * args.max_wall_hours if args.max_wall_hours is not None else None
    if hours is not None and not math.isfinite(hours):
        raise ValueError("Wall hours are too large to express as seconds")
    if args.command == "start":
        caps = parse_caps(args.caps or CAPS)
        limit = hours or args.budget_seconds or DEFAULT_BUDGET
        options = dict(base.DEFAULTS, solver_cap_seconds=caps[0], max_pairs=100, max_originals=173000,
                       global_budget_seconds=limit, seed=args.seed if args.seed is not None else 42)
        request = dict(options=options, caps=caps, variant=args.pipeline_variant or base.router.VARIANT)
        extension = 0.
    else:
        request = journal.state["request"]
        if not request or "caps" not in request:
            raise ValueError("This archive is not a readiness campaign")
        extension = hours or args.extend_budget_seconds or 0.
        limit = journal.state["budget"]["limit_seconds"] + extension
    if not math.isfinite(limit):
        raise ValueError("Cumulative campaign budget is too large")
    reserve = min(120., max(.15, .05 * limit))
    return request, limit, reserve, extension


def configuration(request, native, budget, frozen):
    options, caps = request["options"], request["caps"]
    variant = request.get("variant", base.router.VARIANT)
    diagnostic = variant == base.router.DIAGNOSTIC_VARIANT
    verified, registry, evidence = base.audit_registry(Path(options["split_file"]), None, [], budget)
    campaign_format = frozen["campaign_format"] if frozen else 3
    plan = (stratified_plan if campaign_format == 3 else make_plan)(options, verified, registry)
    original = base.specification(options, native, evidence, plan, frozen)
    original.pop("sha256")
    provenance = native_provenance(native)
    module_paths = (Path(__file__), Path(__file__).with_name("router_readiness_collection.py"),
                    Path(__file__).with_name("router_readiness_data.py"))
    original["source_sha256"].update({p.name: base.targeted.a1.sha(p) for p in module_paths})
    selectable = [row for row in plan if row["status"] == "SELECTABLE"]
    partition = development_partition(plan, options["seed"], job_band)
    if diagnostic:
        original["preprocess"]["HGS"] = "disabled"
    original.update(campaign_format=campaign_format, paired_caps_seconds=caps, pipeline_variant=variant,
                    author_parity_verified=False, solver_commit=frozen["solver_commit"] if frozen else provenance["commit"],
                    compile_mode=provenance["compile_mode"], eligible_count=len(selectable),
                    development_partition_sha256=base.router.fingerprint(partition),
                    available_families=len({r["family"] for r in selectable}),
                    available_bands=len({job_band(r["n_jobs"]) for r in selectable}))
    spec = dict(original, sha256=base.router.fingerprint(original))
    if frozen and spec != frozen:
        raise ValueError("Resume requires the frozen worker, roster, platform and generator revision")
    return registry, plan, spec, partition


def protocol_files(directory, spec, plan, partition, *, initialize):
    files = {
        "candidate_originals.csv": base.plan_csv(plan),
        "feature_schema.json": json_line(base.schema("feature_schema.json")),
        "router_example_schema.json": json_line(paired_schema(spec["pipeline_variant"])),
        "development_partition.json": json_line(partition),
        "training_provenance.json": json_line(spec),
    }
    for name, expected in files.items():
        path = directory / name
        if initialize:
            atomic_bytes(path, expected)
        elif not path.exists() or path.read_bytes() != expected:
            raise ValueError(f"Frozen campaign manifest changed or is missing: {name}")


def preview(args, directory, native):
    journal = Journal(directory) if args.command == "resume" else None
    request, limit, reserve, extension = settings(args, journal)
    ancestor = next(p for p in (directory, *directory.parents) if p.exists())
    if not ancestor.is_dir():
        raise ValueError("A campaign output ancestor is not a directory")
    # Exercise actual permissions without creating a campaign directory, lock or journal.
    with TemporaryFile(dir=ancestor) as stream:
        stream.write(b"router dry run")
        stream.flush()
    frozen = journal.state["config"] if journal else None
    if journal and frozen:
        reserved = journal.state["budget"]["reserved_through_seconds"]
    else:
        reserved = 0.
    budget = base.targeted.Budget(ENTRY, max(0., limit - reserved), time.perf_counter)
    if reserve is not None:
        budget.work_deadline = budget.deadline - reserve
    _, plan, spec, partition = configuration(request, native, budget, frozen)
    if frozen:
        protocol_files(directory, spec, plan, partition, initialize=False)
    completed_pre = {row["instance_id"] for row in journal.rows[PRE]} if journal else set()
    upcoming = sorted((r for r in plan if r["status"] == "SELECTABLE" and r["instance_id"] not in completed_pre),
                      key=lambda row: row["preprocess_priority"])
    return dict(dry_run=True, command=args.command, native_searches=0, campaign_written=False,
                output_dir=str(directory), ledger=str(directory / LEDGER), streams=list(STREAMS),
                writer_lock=str(directory / ".writer.lock"), pipeline_variant=spec["pipeline_variant"],
                hgs_enabled=spec["pipeline_variant"] == base.router.VARIANT,
                worker=str(native), worker_sha256=spec["worker_sha256"], compile_mode=spec["compile_mode"],
                workers=spec["workers"], paired_caps_seconds=spec["paired_caps_seconds"],
                cumulative_wall_seconds=limit, additional_wall_seconds=extension,
                shutdown_reserve_seconds=budget.deadline-budget.work_deadline,
                eligible_originals=spec["eligible_count"], catalog_decisions=dict(Counter(r["status"] for r in plan)),
                frozen_split=spec["split_file"], eligibility_manifest=str(directory / "candidate_originals.csv"),
                source_sha256=spec["registry_evidence"],
                first_preprocess=[r["instance_id"] for r in upcoming[:8]],
                resume_state=progress(journal) if journal else None)


def progress(journal):
    state = journal.state
    spec = state["config"]
    return dict(snapshot_summary(journal, spec) if spec else {},
                stop_reason=state["stop_reason"], invocation=state["invocation"], active=state["active"],
                committed_offsets=state["offsets"], **state["budget"])


def campaign(args):
    directory = args.output_dir.resolve()
    destination(directory, args.command)
    if args.command == "status":
        return progress(Journal(directory))
    native = base.router.worker_at(base.ROOT / "build")
    if args.dry_run:
        return preview(args, directory, native)
    with base.targeted.a2.writer(directory.parent / ".router_readiness_host_lock"), base.targeted.a2.writer(directory):
        destination(directory, args.command)
        conflicts = base.router.balanced.active_campaigns()
        if conflicts:
            raise ValueError(f"Stop other solver campaigns before collecting paired timings: {conflicts}")
        journal = Journal(directory) if args.command == "resume" else None
        request, limit, reserve, extension = settings(args, journal)
        frozen = journal.state["config"] if journal else None
        if journal is None:
            journal = Journal(directory, new_limit=limit, request=request)
        if journal.state["stop_reason"] in ("SOURCE_EXHAUSTED", "PREFERRED_TARGET"):
            return progress(journal)
        budget = CampaignBudget(journal, ENTRY, reserve_seconds=reserve, limit_seconds=limit)
        if budget.prior >= budget.limit:
            return progress(journal)
        with budget:
            if args.command == "resume":
                # Validate all frozen inputs before truncating tails, resetting status or charging an extension.
                budget.setup = False
                registry, plan, spec, partition = configuration(request, native, budget, frozen)
                if frozen:
                    protocol_files(directory, spec, plan, partition, initialize=False)
                budget.journal = journal = Journal(directory, repair=True)
                if extension:
                    journal.commit(dict(budget=dict(journal.state["budget"], limit_seconds=limit)),
                                   {CUTS: [dict(event="BUDGET_EXTENDED", seconds=extension)]})
            budget.begin()
            reason = "BUDGET_NO_FULL_CAP"
            try:
                if args.command == "start":
                    registry, plan, spec, partition = configuration(request, native, budget, frozen)
                if not frozen:
                    protocol_files(directory, spec, plan, partition, initialize=True)
                    budget.checkpoint(config=spec)
                budget.setup = False
                reason = collect(registry, plan, spec, native, budget)
            except base.targeted.BudgetExpired:
                spec = journal.state["config"]
                reason = "TIME_BUDGET_REACHED"
            for name in STREAMS:
                if not (directory / name).exists():
                    atomic_bytes(directory / name, b"")
            result = dict(snapshot_summary(journal, spec) if spec else {}, stop_reason=reason,
                          spent_seconds=budget.spent(), budget_seconds=budget.limit)
            atomic_json(directory / "summary.json", result)
            atomic_bytes(directory / "RUN_REVIEW.md", ("# Router readiness collection\n\n" + json.dumps(
                result, indent=2, sort_keys=True) + "\n").encode("utf-8"))
            budget.finish(result)
            return result


def parse_args(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("command", choices=("start", "resume", "status"))
    cli.add_argument("--output-dir", type=Path)
    durations = cli.add_mutually_exclusive_group()
    durations.add_argument("--budget-seconds", type=base.router.positive)
    durations.add_argument("--extend-budget-seconds", type=base.router.positive)
    durations.add_argument("--max-wall-hours", type=base.router.positive,
                           help="Wall hours when starting, or additional wall hours when resuming")
    cli.add_argument("--pipeline-variant", choices=(base.router.VARIANT, base.router.DIAGNOSTIC_VARIANT),
                     help="Defaults to the existing enriched HGS")
    cli.add_argument("--caps", type=base.router.positive, nargs=3)
    cli.add_argument("--seed", type=int)
    cli.add_argument("--dry-run", action="store_true", help="Validate the real configuration without starting any worker")
    args = cli.parse_args(argv)
    if args.output_dir is None:
        args.output_dir = DIAGNOSTIC_OUTPUT if args.pipeline_variant == base.router.DIAGNOSTIC_VARIANT else ENRICHED_OUTPUT
    if args.command == "start" and args.extend_budget_seconds is not None:
        cli.error("Use --max-wall-hours or --budget-seconds when starting")
    if args.command != "start" and any(getattr(args, key) is not None for key in
                                       ("caps", "seed", "pipeline_variant", "budget_seconds")):
        cli.error("Only start accepts changes to the caps, seed, variant and initial budget")
    if args.command == "status" and (args.dry_run or args.max_wall_hours or args.extend_budget_seconds):
        cli.error("Status accepts only --output-dir")
    return cli, args


def main():
    cli, args = parse_args()
    try:
        print(json.dumps(campaign(args), indent=2, sort_keys=True))
    except base.targeted.BudgetExpired:
        cli.exit(2, "Wall budget insufficient for preflight. No work was launched.\n")
    except KeyboardInterrupt:
        cli.exit(130, "Interrupted. Resume from the committed campaign ledger.\n")
    except (ValueError, OSError, RuntimeError, KeyError) as error:
        cli.exit(2, f"{type(error).__name__}: {error}\n")


if __name__ == "__main__":
    main()
