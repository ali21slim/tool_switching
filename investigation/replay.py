"""Run comparable PI and PE searches sequentially using the repository router."""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import sys
import types

OUT = Path(__file__).resolve().parent
ROOT = OUT.parent
PI = ROOT / "PI-B&B"
sys.path.insert(0, str(ROOT / "router"))
# run_cbb uses targeted.Process. The balanced collector's psutil-only CPU
# sampler and campaign conflict detector are outside this replay path.
try:
    import psutil
except ModuleNotFoundError:
    sys.modules["psutil"] = types.ModuleType("psutil")

import run_cbb as cbb

ARCHIVE = ROOT / "router/results/cbb_students_v1"
TARGET = "Yanasse__Tabela4__L12-5"
SEED = 42861
CAP = 12.
PREPROCESS_CAP = 60.
MEMORY = 8 * 1024**3
COUNTERS = {"prunes", "bound_evals", "mst_evals", "cache_hits", "branching_decisions"}

def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def records(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def write(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf-8")
    temporary.replace(path)

def catalog():
    return {r["instance_id"]: r for r in records(PI / "data/catalog.csv")}

def identity(entry, row):
    path = PI / row["normalized_path"]
    if digest(path) != entry["canonical_sha256"] or digest(path) != row["canonical_sha256"]:
        raise ValueError(f"Original bytes differ: {row['instance_id']}")
    n, m, c, requirements = cbb.targeted.a1.requirements(path)
    if (n, m, c) != tuple(int(row[key]) for key in ("n_jobs", "n_tools", "capacity")):
        raise ValueError(f"Dimension mismatch: {row['instance_id']}")
    return cbb.identity(dict(parent_id=row["instance_id"], family=row["family"], n=n, m=m, c=c,
                             requirements=requirements))

def native(worker, request, cap):
    with cbb.Budget(cap + .15) as budget:
        result, diagnostics = cbb.native_call(worker, budget, request, cap=cap, memory_bytes=MEMORY)
        return dict(result, diagnostics=diagnostics, charged_seconds=budget.clock() - budget.start,
                    cap_seconds=cap)

def preprocess(worker, instance, config):
    result = native(worker, dict(mode="preprocess", instance=instance, t_max=config["t_max"],
                                 hgs=config["hgs"]), PREPROCESS_CAP)
    if result["status"] not in ("PREPROCESS_PROVEN", "PREPROCESS_COMPLETE"):
        return None, result
    clean = dict(result, stages={name: ({k: v for k, v in stage.items() if k not in COUNTERS}
                                   if name != "HGS" else stage)
                                  for name, stage in result["stages"].items()})
    clean["stages"].setdefault("PIH_short", dict(status="NOT_RUN", wall_seconds=0.))
    clean["stages"].setdefault("HGS", dict(status="NOT_REQUIRED", wall_seconds=0.))
    snapshot = cbb.snapshot_from(instance, clean, result["charged_seconds"], config)
    return cbb.validate_snapshot(snapshot, instance, config), result

def solve(worker, instance, snapshot, arm, cap, model, trace=False):
    standalone = arm.startswith("standalone")
    algorithm = "PE" if arm == "pe" else "PI"
    learned = arm.endswith("mlp")
    request = dict(mode="standalone" if standalone else "solve", algorithm=algorithm,
                   instance=instance, final_cap=cap - 1 if trace else cap, trace=trace)
    if not standalone:
        request["snapshot"] = snapshot
    if learned:
        request.update(branching_policy="mlp", model_path=str(model))
    result = native(worker, request, cap)
    if result["status"] not in ("PROVEN", "TIME_LIMIT"):
        raise ValueError(result)
    if "initial_witness" not in result:
        if result["status"] != "TIME_LIMIT":
            raise ValueError(result)
        result["native_attested"] = False
        return result
    result["native_attested"] = True
    if standalone:
        expected = list(range(instance["n"]))
        if result["initial_witness"] != expected or result["initial_UB"] != cbb.balanced.witness_objective(instance, expected):
            raise ValueError(result)
    elif (result["snapshot_sha256"], result["initial_witness"], result["initial_UB"], result["initial_LB"]) != (
            snapshot["sha256"], snapshot["witness"], snapshot["UB"], snapshot["LB"]):
        raise ValueError(result)
    if (result["algorithm"] != algorithm or learned != (result.get("branching_policy") == "mlp")
            or cbb.balanced.witness_objective(instance, result["witness"]) != result["UB"]
            or not result["initial_LB"] <= result["valid_LB"] <= result["UB"] <= result["initial_UB"]
            or (result["status"] == "PROVEN" and (not result["optimality_proven"] or
                not result["optimal_objective"] == result["valid_LB"] == result["UB"]))):
        raise ValueError(result)
    for event in result.get("incumbent_progression", []):
        if cbb.balanced.witness_objective(instance, event["witness"]) != event["UB"]:
            raise ValueError(event)
    return result

def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--pilot", action="store_true")
    mode.add_argument("--diagnostic", action="store_true")
    mode.add_argument("--development", action="store_true")
    args = parser.parse_args()
    historical = read(ARCHIVE / "benchmark_manifest.json")
    all_entries = historical["cohort"]
    model = ROOT / historical["models"]["PI"]["path"]
    assert digest(model) == historical["models"]["PI"]["sha256"]
    worker = OUT / "build/ssp_investigation.exe"
    config = cbb.source_config(cbb.PAPER_T_MAX)
    rows = catalog()
    assert len({e["canonical_sha256"] for e in all_entries}) == len(all_entries) == 114
    assert {e["instance_id"] for e in all_entries if e["cohort"] == "frozen_e11"} == {
        r["original_instance_id"] for r in records(PI / "results/pi_depth1_dataset_v1/e11_audit/split_assignments.csv")
        if r["split"] == "test"}
    historical_pi = {r["original_instance_id"] for r in records(ARCHIVE / "solver_results.csv") if r["route"] == "PI"}
    tag = "pilot" if args.pilot else "diagnostic" if args.diagnostic else "development" if args.development else "matched"
    runpath = OUT / tag
    runpath.mkdir(exist_ok=True)
    manifest_path = runpath / "manifest.json"
    entries = [e for e in all_entries if e["instance_id"] == TARGET] if args.diagnostic else all_entries
    if args.pilot:
        entries = list(filter(lambda e: e["instance_id"] in ("Catanzaro__Tabela1__datA10", "Yanasse__Tabela2__L3-2"), entries))
    elif args.development:
        # Scope fixed by the existing validation split and job count only.
        # Include every 15-job original and six at each smaller size.
        validation = {r["original_instance_id"] for r in records(PI / "results/pi_depth1_dataset_v1/e11_audit/split_assignments.csv")
                      if r["split"] == "validation"}
        rng = random.Random(SEED)
        held_ids = {e["instance_id"] for e in all_entries}
        held_hashes = {e["canonical_sha256"] for e in all_entries}
        entries = []
        for n in (8, 9, 10, 15):
            pool = [rows[name] for name in sorted(validation - held_ids)
                    if int(rows[name]["n_jobs"]) == n and rows[name]["canonical_sha256"] not in held_hashes]
            rng.shuffle(pool)
            for row in pool if n == 15 else pool[:6]:
                entries.append(dict(instance_id=row["instance_id"], canonical_sha256=row["canonical_sha256"],
                                    cohort="routing_development"))
        assert len({e["canonical_sha256"] for e in entries}) == len(entries)
    else:
        entries = sorted(entries, key=lambda e: (e["cohort"] != "frozen_e11", e["instance_id"] != TARGET))
    cap = 60. if args.diagnostic else CAP
    manifest = dict(tag=tag, start_utc=datetime.now(timezone.utc).isoformat(), final_cap=cap,
                    preprocessing_cap=PREPROCESS_CAP, solver_order_seed=SEED,
                    solver_order="Shuffle per original using seed + index; one active solver",
                    memory_limit_bytes=MEMORY, threads=1, model_sha256=digest(model),
                    model_path=model.relative_to(ROOT).as_posix(), worker_sha256=digest(worker),
                    generated_sources={p.name: digest(p) for p in worker.parent.iterdir() if p.suffix in (".hpp", ".cpp")},
                    preprocess_config=config, platform=platform.platform(), cpu=os.environ.get("PROCESSOR_IDENTIFIER"),
                    python=sys.version, command=sys.argv, originals=entries)
    if args.diagnostic:
        manifest["internal_search_cap"] = cap - 1
    if args.development:
        manifest["selection"] = "Existing E11 validation originals, all at 15 jobs plus six per size at 8, 9 and 10, seed 42861; frozen test and cross-size excluded by ID and hash."
    if manifest_path.exists():
        existing = read(manifest_path)
        assert dict(manifest, start_utc=existing["start_utc"]) == existing
    else:
        write(manifest_path, manifest)
    for index, entry in enumerate(entries):
        name = entry["instance_id"]
        snapshot_path = runpath / f"{index:03}_preprocess.json"
        result_path = runpath / f"{index:03}_results.json"
        if result_path.exists():
            continue
        instance = identity(entry, rows[name])
        if snapshot_path.exists():
            saved = read(snapshot_path)
            snapshot, preprocessing = saved["snapshot"], saved["preprocessing"]
        elif args.diagnostic:
            matched = OUT / "matched"
            path = next(path for path in matched.glob("*_preprocess.json") if read(path)["entry"]["instance_id"] == name)
            saved = read(path)
            snapshot, preprocessing = saved["snapshot"], saved["preprocessing"]
        else:
            snapshot, preprocessing = preprocess(worker, instance, config)
        if snapshot:
            cbb.validate_snapshot(snapshot, instance, config)
        write(snapshot_path, dict(entry=entry, snapshot=snapshot, preprocessing=preprocessing))
        arms = ["pi", "mlp", "pe"] if snapshot and snapshot["status"] == "ROUTE_ELIGIBLE" else []
        if args.diagnostic:
            if not arms:
                raise ValueError("Diagnostic has no route-eligible snapshot")
            arms = ["pi", "mlp"]
        elif not args.development and (name in historical_pi or (arms and snapshot["baseline_route"] == "PI")):
            arms += ["standalone_pi", "standalone_mlp"]
        random.Random(SEED + index).shuffle(arms)
        results = {}
        for arm in arms:
            results[arm] = solve(worker, instance, snapshot, arm, cap, model, trace=args.diagnostic)
        proven = {r["UB"] for r in results.values() if r["status"] == "PROVEN"}
        if snapshot and snapshot["status"] == "PREPROCESS_PROVEN":
            proven.add(snapshot["UB"])
        if len(proven) > 1:
            raise ValueError((name, proven))
        write(result_path, dict(entry=entry, order=arms, results=results))
        print(f"{index + 1}/{len(entries)} {name} {snapshot['baseline_route'] if snapshot else preprocessing['status']} "
              + " ".join(f"{key}={val['status']}:{val['charged_seconds']:.3f}" for key, val in results.items()), flush=True)

if __name__ == "__main__":
    main()
