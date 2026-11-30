"""Short C-B&B diagnostics and exact replay from a post-preprocessing snapshot."""
from __future__ import annotations

import time

ENTRY = time.monotonic()

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent
PI = ROOT.parent / "PI-B&B"
sys.path.insert(0, str(PI / "scripts"))
import run_pi_depth1_balanced_15h_v1 as balanced

targeted = balanced.targeted
VARIANT = "CBB_independent_enriched_HGS"
DIAGNOSTIC_VARIANT = "CBB_without_HGS"
VERSION = 2
PAPER_T_MAX = .001
PAPER_DELTA = 4
MEMO_LIMIT = targeted.campaign.MEMO_LIMIT
STAGES = ("PE_short", "PIH_short", "HGS")
INPUT_FIELDS = ("n", "m", "c", "requirements")
HGS_DEFAULTS = dict(seed=42, population=20, offspring_batch=40, elite=10, closest=3, no_improvement=0)
SNAPSHOT_FIELDS = {
    "schema_version", "variant", "published_fidelity", "fidelity_reasons", "status", "instance",
    "witness", "UB", "LB", "root_L3_empty", "gap", "baseline_route", "proving_stage", "stages",
    "PIH_TIMED_OUT", "PIH_NONEXACT_RULE_USED", "preprocessing_wall_seconds", "config", "feature_names",
    "features", "author_parity_verified",
}
EXECUTED_STAGE_FIELDS = {
    "status", "termination_reason", "UB", "witness", "nodes", "nonexact_prunes", "root_LB",
    "certified_LB", "wall_seconds", "cpu_seconds", "valid_LB_promoted", "proves_optimality", "first_candidate",
}
HGS_STAGE_FIELDS = {
    "status", "wall_seconds", "initial_UB", "initial_witness", "UB", "witness", "best_secondary", "seed",
    "no_improvement_limit", "seed_injected", "initial_population_size", "full_population_size",
    "survivor_population_size", "offspring", "iga_evaluations", "local_search_evaluations", "accepted_moves",
    "cache_hits", "valid_LB_promoted", "certified_LB", "profile_seconds", "closes_existing_bound", "cpu_seconds",
}
ROUTER_FEATURES = (
    "n", "m", "c", "requirements_sha256", "UB", "LB", "gap", "preprocessing_wall_seconds",
    "PE_short_status", "PE_short_wall_seconds", "PIH_short_status", "PIH_short_wall_seconds",
    "PIH_NONEXACT_RULE_USED", "HGS_status", "HGS_wall_seconds",
)
FIDELITY_REASONS = (
    "Section 7 and Algorithm 2 define the reproduced stage order, proof rules and threshold.",
    "PE evaluates the input-order first candidate inside its short stage when no incumbent exists.",
    "Unspecified HGS conventions: raw IGA matrix for 0-blocks, 20n consecutive non-improving offspring, seed 42.",
    "PI-H uses positional DFS after the preferred child and reports certified root bounds on timeout.",
)


class Budget(balanced.Deadline):
    def __init__(self, seconds, *, start=None):
        super().__init__(time.monotonic() if start is None else start, seconds)
        self.work_deadline = self.deadline - min(.05, seconds / 10)

    def left(self):
        return max(0., self.work_deadline - self.clock())


def fingerprint(value):
    return targeted.a1.digest(value)


def identity(parent):
    instance = {key: parent[key] for key in INPUT_FIELDS}
    return dict(instance_id=parent["parent_id"], family=parent["family"], **instance,
                fingerprint=fingerprint(instance), requirements_sha256=fingerprint(instance["requirements"]))


def catalog_training(budget, extension_path=None):
    scanned = balanced.scan_inputs(targeted.DEFAULT_SPLIT, budget)
    eligible = dict(scanned["original"])
    if extension_path is not None:
        approved = targeted.a1.read(extension_path)
        if approved["evidence"] != scanned["evidence"]:
            raise ValueError("Training extension approval does not match the current frozen evidence")
        for row in approved["originals"]:
            key = row["parent_id"]
            original = scanned["extension"].get(key)
            if original is None or row != balanced.manifest_parent(original) or key in eligible:
                raise ValueError(f"Ineligible or repeated training extension original: {key}")
            eligible[key] = original
    return eligible


def pick_training(registry, name):
    try:
        return identity(registry[name])
    except KeyError as error:
        raise ValueError(f"Original is outside the authenticated training registry: {name}") from error


def threshold(upper, m, c, delta=4):
    return "PE" if upper - (m - c) <= delta else "PI"


def pre_route_features(instance, state, duration):
    stages = state["stages"]
    return dict(
        n=instance["n"], m=instance["m"], c=instance["c"],
        requirements_sha256=instance["requirements_sha256"], UB=state["UB"], LB=state["LB"],
        gap=state["UB"] - (instance["m"] - instance["c"]), preprocessing_wall_seconds=duration,
        PE_short_status=stages["PE_short"]["status"], PE_short_wall_seconds=stages["PE_short"]["wall_seconds"],
        PIH_short_status=stages["PIH_short"]["status"], PIH_short_wall_seconds=stages["PIH_short"]["wall_seconds"],
        PIH_NONEXACT_RULE_USED=state["PIH_NONEXACT_RULE_USED"],
        HGS_status=stages["HGS"]["status"], HGS_wall_seconds=stages["HGS"]["wall_seconds"],
    )


def snapshot_from(instance, state, duration, config):
    features = pre_route_features(instance, state, duration)
    proven = state["status"] == "PREPROCESS_PROVEN"
    encoded = dict(
        schema_version=VERSION, variant=pipeline_variant(config), published_fidelity=paper_configuration(config),
        author_parity_verified=False, fidelity_reasons=list(FIDELITY_REASONS) if uses_hgs(config) else
        ["Diagnostic preprocessing stops after PE-short and PI-H-short. HGS is disabled."],
        status="PREPROCESS_PROVEN" if proven else "ROUTE_ELIGIBLE", instance=instance,
        witness=state["witness"], UB=state["UB"], LB=state["LB"], root_L3_empty=state["root_L3_empty"],
        gap=features["gap"], baseline_route=None if proven else threshold(state["UB"], instance["m"], instance["c"]),
        proving_stage=state["proving_stage"], stages=state["stages"],
        PIH_TIMED_OUT=state["PIH_TIMED_OUT"], PIH_NONEXACT_RULE_USED=state["PIH_NONEXACT_RULE_USED"],
        preprocessing_wall_seconds=duration, config=config, feature_names=list(ROUTER_FEATURES), features=features,
    )
    return dict(encoded, sha256=fingerprint(encoded))


def validate_snapshot(snapshot, expected_instance, config):
    unsigned = dict(snapshot)
    digest = unsigned.pop("sha256", None)
    if (set(unsigned) != SNAPSHOT_FIELDS or digest != fingerprint(unsigned)
            or snapshot.get("schema_version") != VERSION):
        raise ValueError("Snapshot hash or schema version does not match")
    if (snapshot["instance"] != expected_instance or snapshot["config"] != config
            or snapshot["variant"] != pipeline_variant(config) or snapshot["published_fidelity"] is not paper_configuration(config)
            or snapshot["author_parity_verified"] is not False):
        raise ValueError("Snapshot mismatches the authorized instance or preprocessing configuration")
    if snapshot["status"] not in ("ROUTE_ELIGIBLE", "PREPROCESS_PROVEN"):
        raise ValueError("Snapshot stage is invalid")
    proven = snapshot["status"] == "PREPROCESS_PROVEN"
    low, upper, root = (snapshot[key] for key in ("LB", "UB", "root_L3_empty"))
    if (any(type(v) is not int for v in (low, upper, root)) or not 0 <= root <= low <= upper
            or (low == upper) != proven or bool(snapshot["proving_stage"]) != proven):
        raise ValueError("Invalid proof or bound interval")
    witness = snapshot["witness"]
    if any(type(job) is not int for job in witness) or sorted(witness) != list(range(expected_instance["n"])):
        raise ValueError("Snapshot witness is not an original-job permutation")
    if balanced.witness_objective(expected_instance, witness) != upper:
        raise ValueError("Snapshot objective does not match its KTNS witness")
    duration = snapshot["preprocessing_wall_seconds"]
    stages = snapshot["stages"]
    if (not math.isfinite(duration) or duration < 0 or set(stages) != set(STAGES)
            or snapshot["feature_names"] != list(ROUTER_FEATURES)):
        raise ValueError("Snapshot timing, stage or feature schema changed")
    for name, stage in stages.items():
        seconds = stage["wall_seconds"]
        if stage["status"] in ("NOT_RUN", "NOT_REQUIRED"):
            fields = {"status", "wall_seconds"}
        else:
            fields = HGS_STAGE_FIELDS if name == "HGS" else EXECUTED_STAGE_FIELDS
        if set(stage) != fields or not math.isfinite(seconds) or seconds < 0:
            raise ValueError("Invalid stage schema or timing")
    proving_stages = [name for name, stage in stages.items()
                      if stage.get("proves_optimality") or stage.get("closes_existing_bound")]
    if proving_stages != ([snapshot["proving_stage"]] if proven else []):
        raise ValueError("Snapshot proving stage differs from stage evidence")
    pih = stages["PIH_short"]
    pe = stages["PE_short"]
    pe_candidate = pe.get("first_candidate")
    if (pe_candidate is None) != (pe["UB"] is None):
        raise ValueError("Short PE incumbent lacks first-candidate provenance")
    if pe_candidate is not None:
        if (set(pe_candidate) != {"policy", "UB", "wall_seconds"} or pe_candidate["policy"] != "PE_INPUT_ORDER"
                or not math.isfinite(pe_candidate["wall_seconds"])
                or not 0 <= pe_candidate["wall_seconds"] <= config["t_max"]
                or pe["UB"] > pe_candidate["UB"]
                or pe_candidate["UB"] != balanced.witness_objective(expected_instance, list(range(expected_instance["n"])))):
            raise ValueError("Invalid timed PE first candidate")
    if pih.get("first_candidate") is not None:
        raise ValueError("Only the short PE stage may evaluate the input-order first candidate")
    if (snapshot["PIH_TIMED_OUT"] != (pih["status"] == "TIME_LIMIT")
            or snapshot["PIH_NONEXACT_RULE_USED"] != bool(pih.get("nonexact_prunes"))
            or (pih.get("nonexact_prunes") and (pih.get("valid_LB_promoted") or pih.get("certified_LB") is not None))):
        raise ValueError("Invalid PI-H timeout or non-exact bound evidence")
    hgs = stages["HGS"]
    if not uses_hgs(config) and hgs != dict(status="NOT_REQUIRED", wall_seconds=0.):
        raise ValueError("Diagnostic snapshot contains HGS work")
    if hgs["status"] != "NOT_REQUIRED":
        prior = pih if pih.get("UB") is not None else stages["PE_short"]
        if (not snapshot["PIH_TIMED_OUT"] or hgs["initial_UB"] != prior["UB"]
                or hgs["initial_witness"] != prior["witness"] or hgs["UB"] > hgs["initial_UB"]
                or hgs["valid_LB_promoted"] or hgs["certified_LB"] is not None or hgs["seed"] != config["hgs"]["seed"]):
            raise ValueError("Invalid HGS seed, upper bound or proof evidence")
    elif uses_hgs(config) and snapshot["PIH_TIMED_OUT"] and not proven:
        raise ValueError("A route-eligible PI-H timeout requires enriched HGS")
    evidence = [root]
    evidence.extend(stage["certified_LB"] for stage in (stages["PE_short"], pih)
                    if stage.get("certified_LB") is not None)
    if low != max(evidence):
        raise ValueError("Snapshot lower bound differs from the recorded certifiable evidence")
    if (snapshot["features"] != pre_route_features(expected_instance, snapshot, duration)
            or snapshot["gap"] != snapshot["features"]["gap"]
            or snapshot["baseline_route"] != (None if proven else threshold(upper, expected_instance["m"], expected_instance["c"]))):
        raise ValueError("Snapshot routing or feature projection differs from its preprocessing state")
    return snapshot


def source_config(t_max, hgs=None):
    files = [Path(__file__).resolve(), *(ROOT / "native" / name for name in ("cbb.hpp", "main.cpp", "enriched_hgs.hpp"))]
    files.extend(PI / "src" / name for name in ("paper_ssp/core.hpp", "instance.hpp", "instance.cpp",
                                              "diagnostic_json.hpp"))
    hgs = HGS_DEFAULTS.copy() if hgs is None else dict(hgs)
    return dict(t_max=t_max, hgs=hgs, PE_first_candidate="PE_INPUT_ORDER",
                HGS="independent HGS, IGA scalar and partial trace",
                PE="paper_ssp Engine", PIH="paper_ssp PI-H DFS", memo_limit=MEMO_LIMIT,
                source_sha256={path.relative_to(ROOT.parent).as_posix():
                               hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
                               for path in files})


def native_call(worker, budget, request, cap=None, memory_bytes=None):
    budget.check()
    remaining = budget.left()
    if cap is not None:
        remaining = min(remaining, cap)
    native_seconds = remaining - min(.02, remaining / 10)
    request = dict(request, native_seconds=native_seconds, memo_limit=MEMO_LIMIT)
    memory = targeted.memory_limit() if memory_bytes is None else memory_bytes
    with tempfile.TemporaryDirectory(prefix="ssp-router-native-") as temporary:
        process = targeted.Process([str(worker)], Path(temporary), request, remaining, "TIME_LIMIT", budget, memory)
        child = process.child
        try:
            while (outcome := process.poll()) is None:
                time.sleep(min(.002, max(0., process.deadline - budget.clock())))
        finally:
            process.stop()
        diagnostics = dict(exit_code=child.returncode, memory_limit_bytes=process.memory_bytes, watchdog=outcome.reason,
                           peak_worker_tree_rss_bytes=process.peak_tree_rss_bytes,
                           peak_campaign_rss_bytes=process.memory.peak,
                           charged_wall_seconds=outcome.wall, native_cap_seconds=native_seconds,
                           effective_watchdog_cap_seconds=process.deadline-process.begun)
        exited = process.exited_before_watchdog
        if outcome.reason in ("TIME_LIMIT", "GLOBAL_DEADLINE") and exited not in (None, 0):
            diagnostics.update(watchdog="PROCESS_ERROR", exit_code=exited)
            return dict(status="ERROR", termination_reason="PROCESS_EXIT_BEFORE_WATCHDOG"), diagnostics
        if process.error.is_file() and process.error.stat().st_size:
            with process.error.open("rb") as error:
                diagnostics["stderr"] = error.read(4096).decode("utf-8", errors="replace")
        output = process.output.read_bytes()
        watchdog_killed = outcome.reason in ("TIME_LIMIT", "GLOBAL_DEADLINE") and exited is None
        if output.count(b"\n") != len(outcome.events) or (
                output and not output.endswith(b"\n") and not watchdog_killed):
            return dict(status="ERROR", termination_reason="INVALID_NATIVE_JSONL"), diagnostics
        last_stage = next((event for event in reversed(outcome.events) if event.get("event") in STAGES), {})
        for last in reversed(outcome.events):
            if last.get("event") == "result":
                if last.get("status") == "ERROR":
                    return {**last_stage, **last}, diagnostics
                if "status" not in last:
                    return dict(status="ERROR", termination_reason="INVALID_NATIVE_RESULT"), diagnostics
                if outcome.reason in ("TIME_LIMIT", "GLOBAL_DEADLINE") and last["status"] != "TIME_LIMIT":
                    break
                if outcome.reason not in (None, "TIME_LIMIT", "GLOBAL_DEADLINE"):
                    break
                return {**last_stage, **last}, diagnostics
        reason = outcome.reason or "MISSING_NATIVE_RESULT"
        return dict(last_stage, status="TIME_LIMIT" if reason in ("TIME_LIMIT", "GLOBAL_DEADLINE") else "ERROR",
                    termination_reason=reason), diagnostics


def prepare(worker, instance, budget, config, cap=None, memory_bytes=None):
    began = budget.clock()
    mode = "preprocess" if uses_hgs(config) else "preprocess_without_hgs"
    state, diagnostics = native_call(worker, budget, dict(mode=mode, instance=instance, t_max=config["t_max"],
                                                         hgs=config["hgs"]), cap=cap, memory_bytes=memory_bytes)
    duration = budget.clock() - began
    if state["status"] in ("TIME_LIMIT", "ERROR"):
        return None, dict(state, diagnostics=diagnostics, preprocessing_wall_seconds=duration)
    state["stages"].setdefault("PIH_short", dict(status="NOT_RUN", wall_seconds=0.))
    state["stages"].setdefault("HGS", dict(status="NOT_REQUIRED", wall_seconds=0.))
    if state["UB"] is None:
        return None, dict(state, status="ERROR", termination_reason="NO_VERIFIED_PREPROCESS_INCUMBENT",
                          diagnostics=diagnostics, preprocessing_wall_seconds=duration)
    snapshot = snapshot_from(instance, state, duration, config)
    return validate_snapshot(snapshot, instance, config), diagnostics


def run_exact_from_snapshot(worker, snapshot, algorithm, cap, budget, instance, config, memory_bytes=None, *,
                            student=None):
    validate_snapshot(snapshot, instance, config)
    if snapshot["status"] != "ROUTE_ELIGIBLE":
        raise ValueError("A preprocessing proof cannot be routed")
    if algorithm not in ("PI", "PE"):
        raise ValueError("Unknown exact algorithm")
    diagnostic = None
    try:
        request = dict(mode="solve", instance=instance, snapshot=snapshot, algorithm=algorithm, final_cap=cap)
        if student is not None:
            request.update(branching_policy=student["method"], model_path=str(student["path"]))
        result, diagnostic = native_call(worker, budget, request, cap=cap, memory_bytes=memory_bytes)
    except targeted.BudgetExpired:
        result = dict(status="TIME_LIMIT", termination_reason="GLOBAL_DEADLINE" if not budget.left()
                      else "FINAL_STAGE_TIME_LIMIT")
    start_fields = (("algorithm", algorithm), ("initial_UB", snapshot["UB"]), ("initial_LB", snapshot["LB"]),
                    ("initial_witness", snapshot["witness"]), ("snapshot_sha256", snapshot["sha256"]))
    if result.get("status") == "PROVEN" or "witness" in result:
        required = {name for name, _ in start_fields} | {
            "witness", "UB", "valid_LB", "optimality_proven", "optimal_objective"}
        if not required <= result.keys():
            result.update(status="ERROR", termination_reason="INCOMPLETE_NATIVE_STATE_ATTESTATION")
    if "witness" not in result:
        result.update(witness=snapshot["witness"], UB=snapshot["UB"], valid_LB=snapshot["LB"],
                      nodes=None, wall_seconds=None, optimality_proven=False, optimal_objective=None)
    for name, value in start_fields:
        result.setdefault(name, value)
    return dict(result, final_cap_seconds=cap, diagnostics=diagnostic,
                end_to_end_wall_seconds=budget.clock()-budget.start)


def uses_hgs(config):
    return config["HGS"] != "disabled"


def pipeline_variant(config):
    return VARIANT if uses_hgs(config) else DIAGNOSTIC_VARIANT


def paper_configuration(config, delta=PAPER_DELTA):
    return uses_hgs(config) and config["t_max"] == PAPER_T_MAX and delta == PAPER_DELTA and config["hgs"] == HGS_DEFAULTS


def fidelity_gate(require_published, config, delta=PAPER_DELTA):
    if require_published and not paper_configuration(config, delta):
        raise ValueError("Published baseline requires t_max=0.001, Delta=4 and the frozen Router HGS defaults.")


def select_route(snapshot, mode, delta):
    if snapshot["status"] != "ROUTE_ELIGIBLE":
        raise ValueError("A preprocessing proof cannot be routed")
    published = threshold(snapshot["UB"], snapshot["instance"]["m"], snapshot["instance"]["c"], delta)
    actual = {"published": published, "force_pi": "PI", "force_pe": "PE"}[mode]
    return actual, published


def report_result(worker, snapshot, diagnostic, args, budget, instance, config):
    faithful = paper_configuration(config, args.delta)
    report = dict(variant=VARIANT, experiment_class="PUBLISHED_CBB_SPEC" if faithful else "CUSTOM_PARAMETERS_CBB",
                  published_fidelity=faithful, author_parity_verified=False,
                  fidelity_reasons=FIDELITY_REASONS, total_wall_seconds=budget.deadline-budget.start,
                  final_cap_seconds=args.final_wall_seconds, delta=args.delta, route_mode=args.route,
                  snapshot=snapshot, preprocess_diagnostics=diagnostic)
    if snapshot is None:
        report.update(status=diagnostic["status"], optimality_proven=False, route=None,
                      UB=diagnostic.get("UB"), LB=diagnostic.get("LB"), witness=diagnostic.get("witness"),
                      optimal_objective=None, termination_reason=diagnostic.get("termination_reason"))
    elif snapshot["status"] == "PREPROCESS_PROVEN":
        report.update(status="PREPROCESS_PROVEN", optimality_proven=True, route=None,
                      UB=snapshot["UB"], LB=snapshot["LB"], witness=snapshot["witness"],
                      optimal_objective=snapshot["UB"], proving_stage=snapshot["proving_stage"])
    elif args.command == "preprocess":
        report.update(status="ROUTE_ELIGIBLE", optimality_proven=False, route=None)
    else:
        actual, published = select_route(snapshot, args.route, args.delta)
        final = run_exact_from_snapshot(worker, snapshot, actual, args.final_wall_seconds, budget, instance, config)
        report.update(status=final["status"], optimality_proven=final["optimality_proven"], route=actual,
                      published_threshold_route=published, final=final, UB=final["UB"], LB=final["valid_LB"],
                      witness=final["witness"], optimal_objective=final["optimal_objective"])
    return dict(report, end_to_end_wall_seconds=budget.clock()-budget.start)


def build_worker(build):
    targeted.a1.tools_env()
    cmake = shutil.which("cmake")
    if cmake is None:
        try:
            from cmake import CMAKE_BIN_DIR
        except ImportError as error:
            raise RuntimeError("CMake is required to build the Router worker") from error
        cmake = shutil.which("cmake", path=str(CMAKE_BIN_DIR))
    if not cmake:
        raise RuntimeError("CMake executable was not found")
    configure = [cmake, "-S", str(ROOT), "-B", str(build), "-DCMAKE_BUILD_TYPE=Release"]
    if os.name == "nt" and "CMAKE_GENERATOR" not in os.environ and shutil.which("mingw32-make"):
        configure.extend(("-G", "MinGW Makefiles"))
    for command in (configure, [cmake, "--build", str(build), "--config", "Release", "--target", "ssp_router"]):
        build_result = subprocess.run(command, capture_output=True, text=True, timeout=90)
        if build_result.returncode:
            raise RuntimeError(build_result.stdout + build_result.stderr)
    return worker_at(build)


def worker_at(build):
    name = "ssp_router.exe" if os.name == "nt" else "ssp_router"
    path = build / name
    if not path.is_file():
        path = build / "Release" / name
    if not path.is_file():
        raise ValueError("Router worker missing. Run the smoke command to build it or supply --worker.")
    return path.resolve()


def smoke(args):
    config = source_config(args.t_max, hgs_args(args))
    fidelity_gate(args.require_published_fidelity, config, args.delta)
    worker = args.worker or build_worker(ROOT / "build")
    sample = identity(dict(parent_id="router_fixture_disjoint", family="synthetic", n=4, m=4, c=2,
                           requirements=[[int(j == t) for t in range(4)] for j in range(4)]))
    with Budget(args.total_wall_seconds) as budget:
        snapshot, diagnostic = prepare(worker, sample, budget, config)
        result = report_result(worker, snapshot, diagnostic, args, budget, sample, config)
        if result["status"] != "PREPROCESS_PROVEN" or result["optimal_objective"] != 2:
            raise RuntimeError(f"Smoke fixture did not produce the expected exact proof: {result}")
        jobs = ({0, 1}, {2, 3}, {0, 2}, {1, 3}, {0, 1})
        hgs_instance = identity(dict(parent_id="router_fixture_hgs", family="synthetic", n=len(jobs), m=4, c=2,
                                     requirements=[[int(t in job) for t in range(4)] for job in jobs]))
        seed = list(range(len(jobs)))
        upper = balanced.witness_objective(hgs_instance, seed)
        hgs, hgs_diagnostic = native_call(worker, budget, dict(mode="hgs_pilot", instance=hgs_instance,
                                            witness=seed, UB=upper, hgs=config["hgs"]))
        if (hgs["status"] != "COMPLETE" or hgs["initial_witness"] != seed or hgs["UB"] > upper
                or hgs["certified_LB"] is not None):
            raise RuntimeError(f"Smoke HGS stage did not preserve the incumbent contract: {hgs}")
        result.update(smoke_hgs=hgs, smoke_hgs_diagnostics=hgs_diagnostic)
    return result


def positive(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("expected a positive finite duration")
    return number


def hgs_args(args):
    config = {name: getattr(args, f"hgs_{name}") for name in HGS_DEFAULTS}
    if (not 0 <= config["seed"] <= 2 ** 32 - 1 or config["population"] < 2
            or not 1 <= config["elite"] <= config["population"] <= 1000
            or not 1 <= config["offspring_batch"] <= 1000 or config["closest"] < 1
            or config["no_improvement"] < 0):
        raise ValueError("Invalid HGS population, stopping rule or seed")
    return config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("smoke", "preprocess", "run", "replay"):
        options = commands.add_parser(command)
        options.add_argument("--worker", type=lambda value: Path(value).resolve())
        options.add_argument("--total-wall-seconds", default=8. if command == "smoke" else 60., type=positive)
        options.add_argument("--final-wall-seconds", default=1., type=positive)
        options.add_argument("--route", default="published", choices=("published", "force_pi", "force_pe"))
        options.add_argument("--delta", default=PAPER_DELTA, type=int)
        options.add_argument("--require-published-fidelity", action="store_true")
        if command != "replay":
            options.add_argument("--t-max", default=PAPER_T_MAX, type=positive)
            for name, default in HGS_DEFAULTS.items():
                options.add_argument(f"--hgs-{name.replace('_', '-')}", default=default, type=int)
        if command == "smoke":
            continue
        options.add_argument("--variant", choices=(VARIANT,), required=True)
        options.add_argument("--approved-train-extension", type=Path)
        if command == "replay":
            options.add_argument("--snapshot", required=True, type=Path)
        else:
            options.add_argument("--instance-id", required=True)
            options.add_argument("--snapshot-out", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "smoke":
            result = smoke(args)
        else:
            with Budget(args.total_wall_seconds, start=ENTRY) as budget:
                worker = args.worker or worker_at(ROOT / "build")
                registry = catalog_training(budget, args.approved_train_extension)
                if args.command == "replay":
                    snapshot = targeted.a1.read(args.snapshot)
                    instance = pick_training(registry, snapshot["instance"]["instance_id"])
                    config = source_config(snapshot["config"]["t_max"], snapshot["config"]["hgs"])
                    fidelity_gate(args.require_published_fidelity, config, args.delta)
                    validate_snapshot(snapshot, instance, config)
                    if snapshot["status"] != "ROUTE_ELIGIBLE":
                        raise ValueError("A preprocessing proof cannot be replayed as an exact route")
                    diagnostic = None
                else:
                    instance = pick_training(registry, args.instance_id)
                    config = source_config(args.t_max, hgs_args(args))
                    fidelity_gate(args.require_published_fidelity, config, args.delta)
                    snapshot, diagnostic = prepare(worker, instance, budget, config)
                    if snapshot is not None and args.snapshot_out:
                        destination = args.snapshot_out.resolve()
                        if (destination.exists() or PI in destination.parents
                                or ROOT.parent / "PE-B&B" in destination.parents):
                            raise ValueError("Snapshot output must be a new file outside the PI and PE projects")
                        targeted.durable_save(destination, snapshot)
                result = report_result(worker, snapshot, diagnostic, args, budget, instance, config)
                print(json.dumps(result, allow_nan=False, sort_keys=True))
                return
    except targeted.BudgetExpired:
        result = dict(status="TIME_LIMIT", termination_reason="GLOBAL_DEADLINE", optimality_proven=False,
                      published_fidelity=None, author_parity_verified=False, variant=VARIANT,
                      end_to_end_wall_seconds=time.monotonic()-ENTRY)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(2, f"{error}\n")
    print(json.dumps(result, allow_nan=False, sort_keys=True))


if __name__ == "__main__":
    main()
