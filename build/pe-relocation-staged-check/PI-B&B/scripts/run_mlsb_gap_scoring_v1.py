"""Prepare-only by default. The user explicitly invokes `run` for the 63 slots.

All historical artifacts are read-only. `report` consumes saved evidence only.
Python 3.11+, standard library only; no experimental tuning switches.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import datetime as dt
import hashlib
import io
import json
import math
import os
from pathlib import Path
import platform
import re
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results/mlsb_gap_scoring_v1"
ARCHIVE = ROOT / "results/initializer_research_v2"
POLICIES = ("mlsb_linear", "mlsb_quadratic", "mlsb_balanced")
REFS = (("ms40", "mlsb"), ("ms40", "baseline"), ("baseline", "mlsb"))
IDS = """Catanzaro__Tabela2__datB5
Catanzaro__Tabela3__datB4
Crama__Tabela1__s1n010
Crama__Tabela2__s1n010
Crama__Tabela3__s1n008
Crama__Tabela4__s1n007
Crama__Tabela2__s2n006
Yanasse__Tabela5__L1-3
Yanasse__Tabela5__L1-7
Yanasse__Tabela5__L2-10
Yanasse__Tabela5__L3-6
Yanasse__Tabela3__L1-5
Yanasse__Tabela3__L25-1
Yanasse__Tabela3__L31-8
Yanasse__Tabela5__L8-9
Yanasse__Tabela4__L1-1
Yanasse__Tabela4__L13-7
Yanasse__Tabela4__L18-8
Yanasse__Tabela4__L9-8
Yanasse__Tabela4__L20-10
Yanasse__Tabela4__L26-7""".splitlines()
CATALOG_SHA = "365c6f1e76efa7628276a1db2480451cab4fd9a8c6638af7f19f4564dd8f7f84"
SELECTION_SHA = "1a233cb2081072e4dde823beadca9689c51af976f1d910dd36660c8510fc8286"
COUNTERS = ("search_nodes", "search_leaves", "bound_prunes", "branch_decisions", "expert_probe_nodes")
STATUSES = ("OPTIMAL", "TIME_LIMIT", "WATCHDOG_TIMEOUT", "RUN_ERROR", "CORRECTNESS_ERROR", "NOT_RUN")
USER_COMMAND = "python3 scripts/run_mlsb_gap_scoring_v1.py run"
PROTECTED_DIRS = ("data", "results/initializer_research_v2", "results/initializer_campaign_v1",
                  "results/initializer_experiment_A", "results/branching_campaign_v1")
SEMANTIC_SOURCES = ("solver.cpp", "solver.hpp", "bounds.cpp", "bounds.hpp", "ktns.cpp", "ktns.hpp",
                    "instance.cpp", "instance.hpp", "initial_solution.cpp", "initial_solution.hpp")
NEW_FIELDS = """instance_id,family,n_jobs,n_tools,capacity,policy,executed,run_status,solver_status,exit_code,initial_objective,final_objective,search_nodes,search_leaves,bound_prunes,branch_decisions,expert_probe_nodes,solver_elapsed_ms,external_wall_ms,initial_order_sha256,solver_binary_sha256,wrapper_path,wrapper_sha256,error""".split(",")
PAIR_FIELDS = """instance_id,new_policy,reference_id,new_status,reference_status,new_nodes,reference_nodes,both_optimal,node_comparison,node_reduction_pct,new_initial_u,reference_initial_u,initial_order_sha256_match,new_final_objective,reference_final_objective,new_expert_probe_nodes,reference_expert_probe_nodes,new_solver_elapsed_ms,reference_historical_solver_elapsed_ms,new_wrapper_path,reference_wrapper_path""".split(",")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def decode(value):
    def invalid(v):
        raise ValueError("Nonfinite JSON: " + v)
    return json.loads(value, parse_constant=invalid)


def read(path):
    return decode(Path(path).read_text(encoding="utf-8"))


def atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def save(path, value):
    atomic(path, (json.dumps(value, indent=2, allow_nan=False) + "\n").encode())


def csv_read(path):
    with Path(path).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def csv_bytes(fields, rows):
    s = io.StringIO(newline="")
    w = csv.DictWriter(s, fields, lineterminator="\n")
    w.writeheader()
    w.writerows({k: r.get(k) for k in fields} for r in rows)
    return s.getvalue().encode()


def describe(path):
    p = Path(path).resolve()
    return dict(path=p.relative_to(ROOT).as_posix(), absolute_path=str(p), sha256=sha(p))


def immutable(path, value):
    if path.exists():
        require(read(path) == value, "Frozen lock differs; refusing overwrite: " + str(path))
    else:
        save(path, value)


def permutation(order, n):
    require(isinstance(order, list) and all(type(j) is int for j in order)
            and sorted(order) == list(range(n)), "Invalid zero-based full permutation")


def nonnegative(v):
    return type(v) is int and v >= 0


def numeric(v):
    return type(v) in (int, float) and math.isfinite(v) and v >= 0


def snapshot_protected():
    return {p.relative_to(ROOT).as_posix(): sha(p)
            for directory in PROTECTED_DIRS for p in sorted((ROOT / directory).rglob("*")) if p.is_file()}


def verify_hashes(files):
    for path, expected in files.items():
        require((ROOT / path).is_file() and sha(ROOT / path) == expected, "Frozen file changed/missing: " + path)


def code_files():
    files = [ROOT / "CMakeLists.txt", ROOT / "README.md", ROOT / "CODEX_SSP_GAP_AWARE_MLSB_SCORING_PREPARE_ONLY.md"]
    for directory in ("src", "tests", "scripts"):
        files.extend(p for p in (ROOT / directory).rglob("*")
                     if p.is_file() and p.suffix in (".cpp", ".hpp", ".py", ".ssp"))
    return {p.relative_to(ROOT).as_posix(): sha(p) for p in sorted(set(files))}


def function_body(source, name):
    start = re.search(r"\b" + re.escape(name) + r"\s*\(", source)
    require(start is not None, "Missing legacy function " + name)
    opening = source.index("{", start.start())
    depth = 1
    i = opening + 1
    while depth:
        require(i < len(source), "Unbalanced function " + name)
        depth += (source[i] == "{") - (source[i] == "}")
        i += 1
    return source[start.start():i].replace("\r\n", "\n")


def source_compatibility(historical):
    sources = historical["identity"]["sources"]
    for name in SEMANTIC_SOURCES:
        path = "src/" + name
        require(sha(ROOT / path) == sources[path], "Comparison-compatibility error: changed " + path)
    # HEAD is accepted only after its raw bytes authenticate against the archive.
    old = subprocess.run(["git", "show", "HEAD:src/branching.cpp"], cwd=ROOT, capture_output=True, check=True).stdout
    require(hashlib.sha256(old).hexdigest() == sources["src/branching.cpp"], "Cannot authenticate frozen historical branching source")
    current = (ROOT / "src/branching.cpp").read_text(encoding="utf-8")
    checks = {}
    for name in ("insertion_children", "tree_score", "rank_candidates", "log_add"):
        checks[name] = function_body(old.decode(), name) == function_body(current, name)
        require(checks[name], "Changed historical helper: " + name)
    return dict(unchanged_semantic_sources=list(SEMANTIC_SOURCES), unchanged_helpers=checks,
                archived_branching_sha256=sources["src/branching.cpp"],
                exception="Only the three scoring policies, policy parsing, checked arithmetic and test/verification entry points extend the historical solver.")


def check_csv_row(row, wrapper, output):
    require(row["status"] == wrapper["status"] == "VALID" and row["executed"] == "True" and wrapper["executed"] is True,
            "Historical execution/status mismatch")
    require(int(row["exit_code"]) == wrapper["exit_code"], "Historical exit-code mismatch")
    for key in (*COUNTERS, "objective", "initial_objective", "elapsed_ms", "permutation", "initial_order_loaded", "instance", "policy"):
        require(key in output and row.get(key, "") != "", "Required historical field absent: " + key)
        if key in (*COUNTERS, "objective", "initial_objective"):
            value = int(row[key])
        elif key == "elapsed_ms":
            value = float(row[key])
        elif key == "permutation":
            value = decode(row[key])
        elif key == "initial_order_loaded":
            require(row[key] in ("True", "False"), "Bad historical Boolean")
            value = row[key] == "True"
        else:
            value = row[key]
        require(value == output[key], "Historical CSV/wrapper mismatch: " + key)


def audit_references():
    from prepare_benchmarks import read_canonical, canonical_bytes
    require(sha(ROOT / "data/catalog.csv") == CATALOG_SHA, "Catalog SHA mismatch")
    require(sha(ARCHIVE / "selection_bb.csv") == SELECTION_SHA, "Selection SHA mismatch")
    selection = csv_read(ARCHIVE / "selection_bb.csv")
    require([r["instance_id"] for r in selection] == IDS, "Frozen selection identity/order mismatch")
    historical = read(ARCHIVE / "manifest.json")
    verification = read(ARCHIVE / "verification.json")
    require(isinstance(verification, dict) and verification, "Historical verification absent")
    settings = historical["identity"]["settings"]
    require(settings["solver_time_s"] == 30 and settings["node_limit"] == 0 and settings["solver_watchdog"] == 90,
            "Historical budget incompatibility")
    compatibility = source_compatibility(historical)
    catalog = {r["instance_id"]: r for r in csv_read(ROOT / "data/catalog.csv")}
    bb_rows = csv_read(ARCHIVE / "bb.csv")
    records, instances, optima, evidence = [], [], {}, []
    for r in selection:
        ident = r["instance_id"]
        n = int(r["n_jobs"])
        require(r["split"] == "validation" and n <= 25, "Invalid selection split/size")
        require(all(catalog[ident].get(k) == v for k, v in r.items()), "Catalog identity mismatch: " + ident)
        instance_path = ROOT / r["normalized_path"]
        parsed = read_canonical(instance_path.read_bytes())
        require(tuple(parsed[:3]) == tuple(int(r[k]) for k in ("n_jobs", "n_tools", "capacity")), "Dimension mismatch")
        require(hashlib.sha256(canonical_bytes(*parsed)).hexdigest() == r["canonical_sha256"], "Canonical instance mismatch")
        per = dict(r, normalized_file=describe(instance_path))
        for role, policy in REFS:
            matches = [b for b in bb_rows if (b["instance_id"], b["role"], b["policy"]) == (ident, role, policy)]
            require(len(matches) == 1, "Absent/duplicate historical CSV row: " + repr((ident, role, policy)))
            row = matches[0]
            path = ARCHIVE / f"runs/bb/{ident}__{role}__{policy}.json"
            require((ARCHIVE / row["raw_json"]).resolve() == path.resolve(), "Historical wrapper path mismatch")
            wrapper = read(path)
            output = wrapper["output"]
            require(wrapper["signature"] == historical["signature"], "Historical campaign signature mismatch")
            require(wrapper["instance"] == catalog[ident], "Historical instance identity mismatch")
            require((wrapper["role"], wrapper["policy"]) == (role, policy), "Historical role/policy mismatch")
            require(decode(wrapper["stdout"]) == output, "Historical stdout/JSON mismatch")
            require((wrapper["exit_code"], output["status"]) in ((0, "OPTIMAL"), (2, "TIME_LIMIT")), "Historical completion mismatch")
            require(all(nonnegative(output[k]) for k in (*COUNTERS, "objective", "initial_objective")) and numeric(output["elapsed_ms"]), "Bad historical counters")
            require(output["objective"] <= output["initial_objective"] and output["initial_order_loaded"] is True, "Historical incumbent mismatch")
            permutation(output["permutation"], n)
            incumbent = ARCHIVE / f"incumbents/{ident}__{role}.txt"
            inc = describe(incumbent)
            require(wrapper["incumbent"] == dict(path=inc["path"], sha256=inc["sha256"], role=role), "Historical order fingerprint mismatch")
            command = wrapper["command"]
            require(command[1:] == ["--instance", r["normalized_path"], "--policy", policy, "--time-limit-s", "30", "--node-limit", "0", "--initial-order-file", inc["path"]], "Historical argv/settings mismatch")
            confirm_path = ARCHIVE / f"runs/confirm/{ident}__{role}.json"
            confirm = read(confirm_path)
            require(confirm["status"] == "VALID" and confirm["executed"] is True and confirm["signature"] == historical["signature"], "Historical incumbent confirmation invalid")
            require(confirm["incumbent"] == wrapper["incumbent"], "Confirmation order SHA mismatch")
            order = [int(s) for s in incumbent.read_text(encoding="ascii").split()]
            permutation(order, n)
            require(order == confirm["output"]["returned_permutation"] and confirm["output"]["returned_U"] == output["initial_objective"], "Original initial-U/order evidence mismatch")
            require(decode(confirm["stdout"]) == confirm["output"], "Confirmation stdout mismatch")
            check_csv_row(row, wrapper, output)
            saved_verification = wrapper["objective_verification"]
            verified = decode(saved_verification["stdout"])
            require(verified["objective"] == saved_verification["objective"] == output["objective"] and verified["permutation"] == output["permutation"], "Historical KTNS verification mismatch")
            record = dict(instance_id=ident, role=role, policy=policy, exit_code=wrapper["exit_code"],
                          wrapper=describe(path), incumbent=inc, confirmation=describe(confirm_path),
                          output=output, csv_row=row, completion_status=output["status"],
                          command=command, source_signature=wrapper["signature"],
                          initial_u_evidence="Exact saved confirm returned_permutation/returned_U and incumbent SHA; no selected-instance execution during preparation")
            records.append(record)
            if role == "ms40":
                if "initial_objective" in per:
                    require(per["initial_objective"] == output["initial_objective"], "References use different initial U")
                per.update(initial_objective=output["initial_objective"], incumbent=inc)
        # All saved exact proofs, including roles not used for comparisons.
        values = set()
        for path in sorted((ARCHIVE / "runs/bb").glob(ident + "__*.json")):
            w = read(path)
            if w.get("status") == "VALID" and w.get("output", {}).get("status") == "OPTIMAL":
                o = w["output"]
                require(w["instance"]["instance_id"] == ident and w["signature"] == historical["signature"], "Conflicting known-optimum provenance")
                require(w["exit_code"] == 0 and decode(w["stdout"]) == o, "Bad saved optimum evidence")
                ev = decode(w["objective_verification"]["stdout"])
                require(ev["objective"] == o["objective"] and ev["permutation"] == o["permutation"], "Unverified historical optimum")
                values.add(o["objective"])
                evidence.append(describe(path))
        require(len(values) <= 1, "Conflicting historical OPTIMAL objectives: " + ident)
        optima[ident] = next(iter(values)) if values else None
        instances.append(per)
    require(len(records) == 63, "Reference count mismatch")
    lock = dict(schema=1, selection=describe(ARCHIVE / "selection_bb.csv"), catalog=describe(ROOT / "data/catalog.csv"),
                historical_manifest=describe(ARCHIVE / "manifest.json"), historical_verification=describe(ARCHIVE / "verification.json"),
                bb_csv=describe(ARCHIVE / "bb.csv"), historical_identity=historical["identity"],
                historical_signature=historical["signature"], settings=dict(time_limit_s=30, node_limit=0, watchdog_s=90),
                instances=instances, references=records, known_optima=optima, known_optimum_evidence=evidence,
                source_compatibility=compatibility, protected_files=snapshot_protected(),
                historical_reference_rows_read=63, historical_benchmark_runs_executed=0)
    return lock


def preflight():
    lock = audit_references()
    OUT.mkdir(parents=True, exist_ok=True)
    immutable(OUT / "reference_lock.json", lock)
    selected = (ARCHIVE / "selection_bb.csv").read_bytes()
    if (OUT / "selection.csv").exists():
        require((OUT / "selection.csv").read_bytes() == selected, "Prepared selection changed")
    else:
        atomic(OUT / "selection.csv", selected)
    print("Preflight: 21 instances, 63 archived references authenticated; no solver launched.", flush=True)
    return lock


def executable(name):
    suffix = ".exe" if os.name == "nt" else ""
    for path in (ROOT / "build" / (name + suffix), ROOT / "build/Release" / (name + suffix)):
        if path.is_file():
            return path
    raise ValueError("Missing Release executable: " + name)


def checked(command):
    args = list(map(str, command))
    print("Fixture/build check: " + subprocess.list2cmdline(args), flush=True)
    p = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
    result = dict(command=args, exit_code=p.returncode, stdout=p.stdout, stderr=p.stderr)
    print(p.stdout + p.stderr, flush=True)
    require(p.returncode == 0, "Build/fixture check failed: " + repr(args))
    return result


def run_tests():
    records = []
    for cmd in (["cmake", "-S", ".", "-B", "build", "-DCMAKE_BUILD_TYPE=Release"],
                ["cmake", "--build", "build", "--config", "Release", "-j", "4"],
                ["ctest", "--test-dir", "build", "-C", "Release", "--output-on-failure", "--verbose"],
                [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_mlsb_gap.py", "-v"]):
        records.append(checked(cmd))
    return records


def environment():
    cache = (ROOT / "build/CMakeCache.txt").read_text(encoding="utf-8")
    match = re.search(r"^CMAKE_CXX_COMPILER:FILEPATH=(.+)$", cache, re.M)
    require(match is not None, "Missing compiler metadata")
    compiler = match.group(1).strip()
    version = subprocess.run([compiler, "--version"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return dict(os=platform.platform(), cpu=platform.processor(), python=sys.version, compiler=version,
                compiler_path=compiler, build_type="Release", cmake_cache_sha256=sha(ROOT / "build/CMakeCache.txt"))


def prepare():
    lock = preflight()
    if (OUT / "manifest.json").exists():
        verify_prepared()
        require(not list((OUT / "runs").iterdir()), "Prepare requires the untouched zero-run preparation; use status/run for a started campaign")
        print("Existing preparation verified unchanged. " + USER_COMMAND)
        return
    require(not any((OUT / name).exists() for name in ("REPORT.md", "PARTIAL_REPORT.md", "new_runs.csv", "run_status.json")), "Non-preparation artifacts already exist")
    runs = OUT / "runs"
    runs.mkdir(exist_ok=True)
    require(not list(runs.iterdir()), "Preparation cannot accept experiment wrappers")
    tests = run_tests()
    require(snapshot_protected() == lock["protected_files"], "Historical results/data modified during preparation")
    env = environment()
    binaries = {name: describe(executable(name)) for name in ("ssp_solver", "ssp_gap_verify")}
    verification = dict(schema=1, phase="PREPARED", success=True, prepared_utc=now(), tests=tests,
                        source_compatibility=lock["source_compatibility"], protected_files_unchanged=True,
                        historical_reference_rows_read=63, selected_instances=21, verified_ms40_orders=21,
                        selected_benchmark_processes_launched=0, new_benchmark_runs_executed=0,
                        historical_benchmark_runs_executed=0, experiment_wrapper_count=0,
                        report_created=False, environment=env)
    save(OUT / "preparation_verification.json", verification)
    manifest = dict(schema=1, phase="PREPARED", prepared_utc=verification["prepared_utc"],
                    new_benchmark_runs_executed=0, new_benchmark_runs_planned=63,
                    historical_benchmark_runs_executed=0, historical_reference_rows_read=63,
                    instance_ids=IDS, policies=list(POLICIES), settings=lock["settings"],
                    prepared_command=USER_COMMAND, prepare_command="python3 scripts/run_mlsb_gap_scoring_v1.py prepare",
                    reference_lock_sha256=sha(OUT / "reference_lock.json"), selection_sha256=sha(OUT / "selection.csv"),
                    preparation_verification_sha256=sha(OUT / "preparation_verification.json"),
                    sources=code_files(), binaries=binaries, environment=env)
    manifest["fingerprint"] = digest(manifest)
    immutable(OUT / "manifest.json", manifest)
    (OUT / "PREPARATION_BLOCKER.md").unlink(missing_ok=True)
    verify_prepared()
    print("PREPARED. 0 / 63 benchmark runs executed; historical baseline/original MLSB runs executed: 0")
    print("User entry point: " + USER_COMMAND)


def verify_prepared():
    manifest = read(OUT / "manifest.json")
    fingerprint = dict(manifest)
    recorded = fingerprint.pop("fingerprint")
    require(recorded == digest(fingerprint) and manifest["phase"] == "PREPARED", "Invalid preparation manifest")
    require(manifest["instance_ids"] == IDS and manifest["policies"] == list(POLICIES)
            and manifest["settings"] == dict(time_limit_s=30, node_limit=0, watchdog_s=90), "Prepared campaign settings changed")
    for filename, key in (("reference_lock.json", "reference_lock_sha256"), ("selection.csv", "selection_sha256"),
                          ("preparation_verification.json", "preparation_verification_sha256")):
        require(sha(OUT / filename) == manifest[key], "Prepared metadata changed: " + filename)
    verify_hashes(manifest["sources"])
    for binary in manifest["binaries"].values():
        require(sha(ROOT / binary["path"]) == binary["sha256"], "Prepared binary changed: " + binary["path"])
    lock = read(OUT / "reference_lock.json")
    require(snapshot_protected() == lock["protected_files"], "Frozen historical results/data changed")
    require(sha(OUT / "selection.csv") == SELECTION_SHA and lock["catalog"]["sha256"] == CATALOG_SHA, "Selection/catalog changed")
    return manifest, lock


def solver_command(manifest, instance, policy):
    require(policy in POLICIES and instance["instance_id"] in IDS, "Only the fixed new slots may execute")
    return [str(ROOT / manifest["binaries"]["ssp_solver"]["path"]), "--instance", instance["normalized_path"],
            "--policy", policy, "--time-limit-s", "30", "--node-limit", "0", "--initial-order-file", instance["incumbent"]["path"]]


def verify_order(manifest, instance, order):
    # Only the user-triggered executor calls this; it never solves or initializes.
    permutation(order, int(instance["n_jobs"]))
    with tempfile.TemporaryDirectory(prefix="ssp_gap_verify_") as directory:
        path = Path(directory) / "order.txt"
        path.write_text(" ".join(map(str, order)) + "\n", encoding="ascii")
        args = [str(ROOT / manifest["binaries"]["ssp_gap_verify"]["path"]), instance["normalized_path"], str(path)]
        p = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=30)
    require(p.returncode == 0, "KTNS verifier failed: " + p.stderr)
    value = decode(p.stdout)
    require(value["permutation"] == order and nonnegative(value["objective"]) and nonnegative(value["root_lower_bound"]), "Invalid verifier result")
    return dict(output=value, stdout=p.stdout, stderr=p.stderr, exit_code=p.returncode,
                executable_sha256=manifest["binaries"]["ssp_gap_verify"]["sha256"])


def validate_output(output, exit_code, instance, policy, known_optimum, initial_check, final_check):
    require(isinstance(output, dict), "Output must be an object")
    require((exit_code, output.get("status")) in ((0, "OPTIMAL"), (2, "TIME_LIMIT")), "Unexpected exit/status (NODE_LIMIT with unlimited cap is an anomaly)")
    require(output.get("instance") == instance["normalized_path"] and output.get("policy") == policy, "Output instance/policy mismatch")
    require(output.get("initial_order_loaded") is True and output.get("initial_objective") == instance["initial_objective"], "Warm-start contract mismatch")
    require(all(nonnegative(output.get(k)) for k in (*COUNTERS, "objective", "initial_objective"))
            and numeric(output.get("elapsed_ms")), "Missing/negative/nonfinite counter or objective")
    permutation(output.get("permutation"), int(instance["n_jobs"]))
    require(initial_check["objective"] == instance["initial_objective"], "Actual incumbent KTNS differs from archive")
    require(final_check["permutation"] == output["permutation"] and final_check["objective"] == output["objective"], "Final KTNS mismatch")
    require(final_check["root_lower_bound"] == initial_check["root_lower_bound"] <= output["objective"] <= output["initial_objective"], "Objective/lower-bound invariant failed")
    if known_optimum is not None:
        require(output["objective"] >= known_optimum, "Objective beats an archived exact proof")
        if output["status"] == "OPTIMAL":
            require(output["objective"] == known_optimum, "Conflicting OPTIMAL objective")


def text_output(value):
    return value.decode(errors="replace") if isinstance(value, bytes) else (value or "")


def launch_slot(manifest, lock, instance, policy):
    """The single benchmark launch site. Called exclusively by command `run`."""
    command = solver_command(manifest, instance, policy)
    wrapper = dict(schema=1, manifest_fingerprint=manifest["fingerprint"], instance_id=instance["instance_id"],
                   policy=policy, executed=False, command=command, cwd=str(ROOT), environment=manifest["environment"],
                   initial_order_sha256=instance["incumbent"]["sha256"], instance_sha256=instance["normalized_file"]["sha256"],
                   solver_binary_sha256=manifest["binaries"]["ssp_solver"]["sha256"],
                   reference_lock_sha256=manifest["reference_lock_sha256"], started_utc=now(), ended_utc=None,
                   stdout="", stderr="", output=None, exit_code=None, external_wall_ms=None,
                   run_status="RUN_ERROR", error=None, validation=None)
    start = time.perf_counter()
    process = None
    try:
        process = subprocess.Popen(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        wrapper["executed"] = True
        try:
            stdout, stderr = process.communicate(timeout=90)
        except subprocess.TimeoutExpired:
            process.kill()
            stdout, stderr = process.communicate()
            wrapper.update(stdout=text_output(stdout), stderr=text_output(stderr), exit_code=process.returncode,
                           run_status="WATCHDOG_TIMEOUT", error="90-second external watchdog; captured output is untrusted")
            wrapper["solver_wall_ms"] = (time.perf_counter() - start) * 1000
            return wrapper
        wrapper.update(stdout=text_output(stdout), stderr=text_output(stderr), exit_code=process.returncode)
        wrapper["solver_wall_ms"] = (time.perf_counter() - start) * 1000
        if process.returncode == 3:
            wrapper.update(run_status="CORRECTNESS_ERROR", error="Unexpected node-limit exit with --node-limit 0")
            try:
                wrapper["output"] = decode(wrapper["stdout"])
            except ValueError:
                pass
            return wrapper
        if process.returncode not in (0, 2):
            wrapper["error"] = "Solver failed with exit code " + str(process.returncode)
            return wrapper
        wrapper["run_status"] = "CORRECTNESS_ERROR"
        output = decode(wrapper["stdout"])
        wrapper["output"] = output
        initial_order = [int(x) for x in (ROOT / instance["incumbent"]["path"]).read_text(encoding="ascii").split()]
        initial = verify_order(manifest, instance, initial_order)
        final = verify_order(manifest, instance, output.get("permutation"))
        validate_output(output, process.returncode, instance, policy, lock["known_optima"][instance["instance_id"]], initial["output"], final["output"])
        wrapper.update(run_status="VALID", validation=dict(success=True, initial=initial, final=final))
        return wrapper
    except KeyboardInterrupt:
        if process is not None:
            if process.poll() is None:
                process.kill()
            stdout, stderr = process.communicate()
            wrapper.update(stdout=text_output(stdout), stderr=text_output(stderr), exit_code=process.returncode)
            wrapper["solver_wall_ms"] = (time.perf_counter() - start) * 1000
        wrapper.update(run_status="RUN_ERROR", error="Interrupted; slot permanently recorded, not retried", interrupted=True)
        return wrapper
    except Exception as exc:
        wrapper["error"] = str(exc)
        return wrapper
    finally:
        # Solver wall time excludes the independent post-run verifier.
        if process is not None:
            wrapper["external_wall_ms"] = wrapper.get("solver_wall_ms", (time.perf_counter() - start) * 1000)
        wrapper["ended_utc"] = now()


def wrapper_path(ident, policy):
    return OUT / "runs" / f"{ident}__{policy}.json"


def seal_wrapper(wrapper):
    value = dict(wrapper)
    value["payload_sha256"] = digest(wrapper)
    return value


def load_wrapper(path, manifest, lock, instance, policy):
    w = read(path)
    payload = dict(w)
    checksum = payload.pop("payload_sha256", None)
    require(checksum == digest(payload), "Corrupt wrapper checksum: " + str(path))
    require(w.get("schema") == 1 and w.get("manifest_fingerprint") == manifest["fingerprint"], "Stale wrapper: " + str(path))
    require((w.get("instance_id"), w.get("policy")) == (instance["instance_id"], policy), "Wrapper identity mismatch")
    require(w.get("command") == solver_command(manifest, instance, policy) and w.get("cwd") == str(ROOT), "Wrapper command/cwd mismatch")
    for k, v in dict(initial_order_sha256=instance["incumbent"]["sha256"], instance_sha256=instance["normalized_file"]["sha256"],
                     solver_binary_sha256=manifest["binaries"]["ssp_solver"]["sha256"], reference_lock_sha256=manifest["reference_lock_sha256"]).items():
        require(w.get(k) == v, "Wrapper provenance mismatch: " + k)
    require(type(w.get("executed")) is bool and w.get("run_status") in ("VALID", "WATCHDOG_TIMEOUT", "RUN_ERROR", "CORRECTNESS_ERROR"), "Wrapper schema/status error")
    require(isinstance(w.get("stdout"), str) and isinstance(w.get("stderr"), str)
            and isinstance(w.get("started_utc"), str) and isinstance(w.get("ended_utc"), str), "Incomplete wrapper")
    if w["executed"]:
        require(numeric(w.get("external_wall_ms")), "Missing wall-time measurement")
    if w["run_status"] == "VALID":
        require(w["executed"] and decode(w["stdout"]) == w["output"] and w["validation"]["success"] is True, "Invalid saved successful result")
        for which in ("initial", "final"):
            check = w["validation"][which]
            require(check["exit_code"] == 0 and decode(check["stdout"]) == check["output"]
                    and check["executable_sha256"] == manifest["binaries"]["ssp_gap_verify"]["sha256"], "Invalid saved KTNS evidence")
        original_order = [int(x) for x in (ROOT / instance["incumbent"]["path"]).read_text(encoding="ascii").split()]
        require(w["validation"]["initial"]["output"]["permutation"] == original_order, "Saved initial KTNS evidence has the wrong order")
        validate_output(w["output"], w["exit_code"], instance, policy, lock["known_optima"][instance["instance_id"]],
                        w["validation"]["initial"]["output"], w["validation"]["final"]["output"])
    return w


def saved_slots(manifest, lock):
    expected = {wrapper_path(i, p) for i in IDS for p in POLICIES}
    actual = set((OUT / "runs").glob("*.json"))
    require(actual <= expected, "Unexpected experiment wrapper outside the 63-slot plan")
    rows, wrappers = [], {}
    for instance in lock["instances"]:
        for policy in POLICIES:
            ident = instance["instance_id"]
            path = wrapper_path(ident, policy)
            w = load_wrapper(path, manifest, lock, instance, policy) if path.exists() else None
            wrappers[(ident, policy)] = w
            valid = w is not None and w["run_status"] == "VALID"
            output = w["output"] if valid else {}
            row = {k: instance[k] for k in ("instance_id", "family", "n_jobs", "n_tools", "capacity")}
            row.update(policy=policy, executed=bool(w and w["executed"]), run_status=w["run_status"] if w else "NOT_RUN",
                       solver_status=output.get("status"), exit_code=w["exit_code"] if w else None,
                       initial_objective=instance["initial_objective"], final_objective=output.get("objective"),
                       solver_elapsed_ms=output.get("elapsed_ms"), external_wall_ms=w["external_wall_ms"] if w else None,
                       initial_order_sha256=instance["incumbent"]["sha256"], solver_binary_sha256=manifest["binaries"]["ssp_solver"]["sha256"],
                       wrapper_path=path.relative_to(ROOT).as_posix(), wrapper_sha256=sha(path) if w else None,
                       error=w["error"] if w else None)
            row.update({k: output.get(k) for k in COUNTERS})
            rows.append(row)
    # Saved new proofs must also agree with each other, including instances with no archived proof.
    for ident in IDS:
        valid = [w["output"] for (i, _), w in wrappers.items() if i == ident and w and w["run_status"] == "VALID"]
        proofs = {o["objective"] for o in valid if o["status"] == "OPTIMAL"}
        require(len(proofs) <= 1, "Conflicting new OPTIMAL proofs: " + ident)
        if proofs:
            require(all(o["objective"] >= next(iter(proofs)) for o in valid), "New output contradicts an exact proof: " + ident)
    return rows, wrappers


def counts(rows):
    result = {k: 0 for k in STATUSES}
    for r in rows:
        result[r["solver_status"] if r["run_status"] == "VALID" else r["run_status"]] += 1
    return dict(planned=63, executed=sum(r["executed"] for r in rows), attempted=sum(r["run_status"] != "NOT_RUN" for r in rows),
                historical_benchmark_runs_executed=0, statuses=result)


def update_progress(manifest, lock):
    rows, _ = saved_slots(manifest, lock)
    atomic(OUT / "new_runs.csv", csv_bytes(NEW_FIELDS, rows))
    status = dict(updated_utc=now(), manifest_fingerprint=manifest["fingerprint"], **counts(rows))
    save(OUT / "run_status.json", status)
    return status


def run_campaign():
    manifest, lock = verify_prepared()
    _, wrappers = saved_slots(manifest, lock)
    # A stored correctness failure is a stop condition, never a reason to rerun.
    require(not any(w and w["run_status"] == "CORRECTNESS_ERROR" for w in wrappers.values()), "Saved correctness error; campaign stopped, inspect evidence")
    try:
        for instance in lock["instances"]:
            for policy in POLICIES:
                ident = instance["instance_id"]
                if wrappers[(ident, policy)] is not None:
                    continue
                # Revalidate frozen inputs immediately before each launched process.
                verify_hashes(manifest["sources"])
                verify_hashes({instance["incumbent"]["path"]: instance["incumbent"]["sha256"],
                               instance["normalized_file"]["path"]: instance["normalized_file"]["sha256"],
                               manifest["binaries"]["ssp_solver"]["path"]: manifest["binaries"]["ssp_solver"]["sha256"]})
                path = wrapper_path(ident, policy)
                require(not path.exists(), "Slot appeared concurrently; refusing overwrite")
                w = launch_slot(manifest, lock, instance, policy)
                save(path, seal_wrapper(w))
                status = update_progress(manifest, lock)
                print(ident, policy, w["run_status"], status["attempted"], "/ 63", flush=True)
                if w["run_status"] == "CORRECTNESS_ERROR":
                    raise ValueError("Fatal correctness error; saved wrapper: " + str(path))
                if w.get("interrupted"):
                    print("Interrupted. Repeat the identical run command to continue missing slots.")
                    return
    finally:
        status = update_progress(manifest, lock)
        print(json.dumps(status, indent=2), flush=True)
    print("All 63 slots recorded. Ask Codex for analysis when ready; no report generated.")


def status_command():
    if not (OUT / "manifest.json").exists():
        print(json.dumps(dict(phase="NOT_PREPARED", **counts([dict(executed=False, run_status="NOT_RUN") for _ in range(63)])), indent=2))
        return
    manifest, lock = verify_prepared()
    rows, _ = saved_slots(manifest, lock)
    print(json.dumps(counts(rows), indent=2))


def pair_metrics(new_status, reference_status, new_nodes, reference_nodes):
    both = new_status == reference_status == "OPTIMAL"
    comparison, reduction = "NOT_COMPARABLE", None
    if both:
        require(nonnegative(new_nodes) and nonnegative(reference_nodes), "Invalid paired node count")
        comparison = "win" if new_nodes < reference_nodes else "loss" if new_nodes > reference_nodes else "tie"
        if reference_nodes > 0:
            reduction = 100 * (1 - new_nodes / reference_nodes)
    return dict(both_optimal=both, node_comparison=comparison, node_reduction_pct=reduction)


def aggregate_pairs(pairs):
    comparable = [p for p in pairs if p["both_optimal"]]
    finite = [p["node_reduction_pct"] for p in comparable if p["node_reduction_pct"] is not None]
    new_sum = sum(p["new_nodes"] for p in comparable)
    ref_sum = sum(p["reference_nodes"] for p in comparable)
    return dict(pairs=len(pairs), both_optimal=len(comparable), matched_ids=[p["instance_id"] for p in comparable],
                win=sum(p["node_comparison"] == "win" for p in comparable), tie=sum(p["node_comparison"] == "tie" for p in comparable),
                loss=sum(p["node_comparison"] == "loss" for p in comparable), new_node_sum=new_sum, reference_node_sum=ref_sum,
                node_weighted_reduction_pct=100 * (1 - new_sum / ref_sum) if ref_sum > 0 else None,
                median_reduction_pct=statistics.median(finite) if finite else None, median_count=len(finite),
                reference_root_proofs=sum(p["reference_nodes"] == 0 for p in comparable), new_root_proofs=sum(p["new_nodes"] == 0 for p in comparable),
                solved_status_gains=sum(p["new_status"] == "OPTIMAL" and p["reference_status"] == "TIME_LIMIT" for p in pairs),
                solved_status_losses=sum(p["new_status"] == "TIME_LIMIT" and p["reference_status"] == "OPTIMAL" for p in pairs),
                both_time_limit=sum(p["new_status"] == p["reference_status"] == "TIME_LIMIT" for p in pairs),
                status_combinations=dict(Counter(p["new_status"] + "/" + p["reference_status"] for p in pairs)))


def make_pairs(rows, lock):
    by_key = {(r["instance_id"], r["role"], r["policy"]): r for r in lock["references"]}
    result = []
    for row in rows:
        for old_policy, ref_id in (("mlsb", "mlsb"), ("baseline", "standard_bb")):
            ref = by_key[(row["instance_id"], "ms40", old_policy)]
            old = ref["output"]
            new_status = row["solver_status"] if row["run_status"] == "VALID" else row["run_status"]
            match = row["initial_order_sha256"] == ref["incumbent"]["sha256"]
            require(match and row["initial_objective"] == old["initial_objective"], "Invalid comparison incumbent")
            p = dict(instance_id=row["instance_id"], new_policy=row["policy"], reference_id=ref_id,
                     new_status=new_status, reference_status=old["status"], new_nodes=row["search_nodes"], reference_nodes=old["search_nodes"],
                     new_initial_u=row["initial_objective"], reference_initial_u=old["initial_objective"], initial_order_sha256_match=match,
                     new_final_objective=row["final_objective"], reference_final_objective=old["objective"],
                     new_expert_probe_nodes=row["expert_probe_nodes"], reference_expert_probe_nodes=old["expert_probe_nodes"],
                     new_solver_elapsed_ms=row["solver_elapsed_ms"], reference_historical_solver_elapsed_ms=old["elapsed_ms"],
                     new_wrapper_path=row["wrapper_path"], reference_wrapper_path=ref["wrapper"]["path"])
            p.update(pair_metrics(new_status, old["status"], row["search_nodes"], old["search_nodes"]))
            result.append(p)
    require(len(result) == 126, "Pair count mismatch")
    return result


def historical_rows(lock):
    rows = []
    for ref in lock["references"]:
        o = ref["output"]
        r = dict(instance_id=ref["instance_id"], role=ref["role"], policy=ref["policy"], reused=True, executed_in_this_campaign=False,
                 wrapper_path=ref["wrapper"]["path"], wrapper_sha256=ref["wrapper"]["sha256"],
                 initial_order_path=ref["incumbent"]["path"], initial_order_sha256=ref["incumbent"]["sha256"],
                 status=o["status"], objective=o["objective"], initial_objective=o["initial_objective"], exit_code=ref["exit_code"],
                 historical_solver_elapsed_ms=o["elapsed_ms"], historical_manifest_sha256=lock["historical_manifest"]["sha256"],
                 historical_campaign_signature=ref["source_signature"])
        r.update({k: o[k] for k in COUNTERS})
        rows.append(r)
    return rows


def markdown_table(fields, rows):
    def display(v):
        if v is None or v == "":
            return "N/A"
        if isinstance(v, float):
            return f"{v:.4f}"
        return str(v).replace("|", "\\|").replace("\n", " ")
    return "| " + " | ".join(fields) + " |\n| " + " | ".join("---" for _ in fields) + " |\n" + "\n".join(
        "| " + " | ".join(display(r.get(k)) for k in fields) + " |" for r in rows) + "\n"


def comparison_section(pairs, reference, lock):
    sections, summaries = [], {}
    meta = {i["instance_id"]: i for i in lock["instances"]}
    for policy in POLICIES:
        selected = [p for p in pairs if p["new_policy"] == policy and p["reference_id"] == reference]
        summary = aggregate_pairs(selected)
        summaries[policy] = summary
        sections.append("### " + policy + "\n\n" + markdown_table(
            ["pairs", "both_optimal", "win", "tie", "loss", "new_node_sum", "reference_node_sum", "node_weighted_reduction_pct", "median_reduction_pct", "median_count", "reference_root_proofs", "new_root_proofs", "solved_status_gains", "solved_status_losses", "both_time_limit"], [summary]))
        sections.append("Matched completed-tree instance IDs: " + (", ".join(summary["matched_ids"]) or "none") + ".\n\nStatus combinations (all 21): `" + json.dumps(summary["status_combinations"], sort_keys=True) + "`.\n")
        breakdown = []
        for dimension in ("family", "n_jobs"):
            for group in sorted({meta[p["instance_id"]][dimension] for p in selected}, key=lambda v: (int(v) if dimension == "n_jobs" else v)):
                subset = [p for p in selected if meta[p["instance_id"]][dimension] == group]
                a = aggregate_pairs(subset)
                breakdown.append(dict(dimension=dimension, group=group, small_group_descriptive="yes" if len(subset) < 5 else "descriptive", **a))
        sections.append(markdown_table(["dimension", "group", "small_group_descriptive", "pairs", "both_optimal", "win", "tie", "loss", "node_weighted_reduction_pct", "median_reduction_pct", "median_count", "solved_status_gains", "solved_status_losses", "both_time_limit"], breakdown))
    return "\n".join(sections), summaries


def report_campaign():
    """Deferred Phase C. No subprocess invocation anywhere in this call tree."""
    manifest, lock = verify_prepared()
    rows, wrappers = saved_slots(manifest, lock)
    pairs = make_pairs(rows, lock)
    historical = historical_rows(lock)
    atomic(OUT / "historical_references.csv", csv_bytes(list(historical[0]), historical))
    atomic(OUT / "paired_comparisons.csv", csv_bytes(PAIR_FIELDS, pairs))
    # Independently reconstruct typed CSV rows and recompute every paired aggregate.
    parsed = csv_read(OUT / "paired_comparisons.csv")
    reconstructed = []
    for r, expected in zip(parsed, pairs, strict=True):
        for key, value in expected.items():
            if value is None:
                require(r[key] == "", "CSV null handling mismatch")
            elif type(value) is bool:
                require(r[key] == str(value), "CSV Boolean mismatch")
            elif type(value) is int:
                require(int(r[key]) == value, "CSV integer mismatch")
            elif type(value) is float:
                require(float(r[key]) == value, "CSV numeric mismatch")
            else:
                require(r[key] == value, "CSV provenance mismatch")
        p = dict(expected, new_nodes=int(r["new_nodes"]) if r["new_nodes"] else None,
                 reference_nodes=int(r["reference_nodes"]), both_optimal=r["both_optimal"] == "True",
                 node_reduction_pct=float(r["node_reduction_pct"]) if r["node_reduction_pct"] else None)
        require(pair_metrics(p["new_status"], p["reference_status"], p["new_nodes"], p["reference_nodes"]) == {k: p[k] for k in ("both_optimal", "node_comparison", "node_reduction_pct")}, "Paired math verification failed")
        reconstructed.append(p)
    primary, primary_summaries = comparison_section(pairs, "mlsb", lock)
    secondary, secondary_summaries = comparison_section(pairs, "standard_bb", lock)
    for ref, summaries in (("mlsb", primary_summaries), ("standard_bb", secondary_summaries)):
        for policy in POLICIES:
            require(aggregate_pairs([p for p in reconstructed if p["new_policy"] == policy and p["reference_id"] == ref]) == summaries[policy], "Aggregate CSV recomputation failed")
    count = counts(rows)
    complete = count["attempted"] == 63 and not any(count["statuses"][k] for k in ("CORRECTNESS_ERROR", "RUN_ERROR", "WATCHDOG_TIMEOUT"))
    eligible = [(policy, s) for policy, s in primary_summaries.items() if s["median_count"]]
    strongest = max(eligible, key=lambda v: (v[1]["median_reduction_pct"], v[1]["win"] - v[1]["loss"]))[0] if eligible and not count["statuses"]["CORRECTNESS_ERROR"] else "undetermined"
    weakest = min(eligible, key=lambda v: (v[1]["median_reduction_pct"], v[1]["win"] - v[1]["loss"]))[0] if eligible and not count["statuses"]["CORRECTNESS_ERROR"] else "undetermined"
    consistent = bool(eligible) and len(eligible) == 3 and all(s["median_reduction_pct"] > 0 and s["win"] > s["loss"] and s["node_weighted_reduction_pct"] is not None and s["node_weighted_reduction_pct"] > 0 for _, s in eligible)
    summary = (f"{count['attempted']} / 63 slots attempted; {count['executed']} processes launched. Historical algorithms were not rerun (0 runs). "
               f"Descriptive strongest/weakest by median completed-tree reduction and W/T/L: {strongest} / {weakest}. "
               f"Consistent positive median, node-weighted reduction and W>L across all three policies: {consistent}. "
               "This description is conditional on completed pairs; inspect solved counts, individual instances and aggregates together.\n")
    by_reference = {(r["instance_id"], r["role"], r["policy"]): r for r in lock["references"]}
    evidence = []
    for ident in IDS:
        r = dict(instance_id=ident)
        for old_policy, label in (("mlsb", "historical_ms40_mlsb"), ("baseline", "historical_ms40_standard_bb")):
            o = by_reference[(ident, "ms40", old_policy)]["output"]
            r[label] = f"{o['status']} / {o['search_nodes']}"
        for policy in POLICIES:
            p = next(p for p in pairs if p["instance_id"] == ident and p["new_policy"] == policy and p["reference_id"] == "mlsb")
            r[policy] = f"{p['new_status']} / {p['new_nodes'] if p['new_nodes'] is not None else 'N/A'} / {p['node_comparison']}"
        evidence.append(r)
    diagnostics = []
    for policy in POLICIES:
        selected = [r for r in rows if r["policy"] == policy]
        valid = [r for r in selected if r["run_status"] == "VALID"]
        probes = sum(r["expert_probe_nodes"] for r in valid)
        decisions = sum(r["branch_decisions"] for r in valid)
        elapsed = [r["solver_elapsed_ms"] for r in valid]
        policy_statuses = dict.fromkeys(STATUSES, 0)
        policy_statuses.update(Counter(r["solver_status"] if r["run_status"] == "VALID" else r["run_status"] for r in selected))
        diagnostics.append(dict(policy=policy, executed=sum(r["executed"] for r in selected), **policy_statuses,
                                expert_probe_nodes=probes, branch_decisions=decisions, probes_per_decision=probes / decisions if decisions else None,
                                elapsed_min_ms=min(elapsed) if elapsed else None, elapsed_median_ms=statistics.median(elapsed) if elapsed else None,
                                elapsed_max_ms=max(elapsed) if elapsed else None))
    efforts = [dict(instance_id=r["instance_id"], policy=r["policy"], expert_probe_nodes=r["expert_probe_nodes"], branch_decisions=r["branch_decisions"],
                    probes_per_decision=r["expert_probe_nodes"] / r["branch_decisions"] if r["branch_decisions"] else None,
                    solver_elapsed_ms=r["solver_elapsed_ms"], external_wall_ms=r["external_wall_ms"]) for r in rows]
    prep = read(OUT / "preparation_verification.json")
    fixture_output = "\n".join(t["stdout"] for t in prep["tests"] if "ctest" in t["command"][0])
    fixture_line = next((line.strip() for line in fixture_output.splitlines() if "changed fixture decisions" in line), "Fixture diagnostics unavailable")
    reference_summary = [dict(role=role, policy=policy, count=21, optimal=sum(r["output"]["status"] == "OPTIMAL" for r in lock["references"] if (r["role"], r["policy"]) == (role, policy))) for role, policy in REFS]
    old_times = [dict(instance_id=r["instance_id"], role=r["role"], policy=r["policy"], historical_solver_elapsed_ms=r["output"]["elapsed_ms"]) for r in lock["references"]]
    parts = ["# Gap-aware MLSB scoring" + (" — INCOMPLETE" if not complete else ""),
             "## 1. Executive summary\n\n" + summary,
             "## 2. Problem/scoring\n\nN2 counts surviving nonterminal grandchildren with multiplicity; L1=sum(U-LB), L2=sum((U-LB)^2), G=U-LB(parent)>0, B=N2*G^2+L2. Lexicographic keys: historical `(N2,L1,N1,TSB,id)`; linear `(L1,N2,N1,TSB,id)`; quadratic `(L2,L1,N2,N1,TSB,id)`; balanced `(B,N2,L1,N1,TSB,id)`. TSB top three, second-level selection, bounds, pruning, ordered-state cache and DFS remain the historical algorithms. Only final candidate scoring and checked squared sums extend them.",
             "## 3. Provenance\n\nFixed 21 validation instances, 63 slots; catalog SHA `" + CATALOG_SHA + "`, selection SHA `" + SELECTION_SHA + "`. All reference/incumbent paths and hashes are in reference_lock.json. Exact incumbent SHA and initial U agree in all 126 comparisons. Sources and binaries are frozen in manifest.json. Source compatibility: `" + json.dumps(lock["source_compatibility"], sort_keys=True) + "`. Historical manifest: `" + json.dumps(lock["historical_manifest"]) + "`; verification: `" + json.dumps(lock["historical_verification"]) + "`. New environment: `" + json.dumps(manifest["environment"], sort_keys=True) + "`. Archived environment/build: `" + json.dumps({k: lock["historical_identity"].get(k) for k in ("os", "cpu", "compiler", "compiler_path", "build_type", "binaries")}, sort_keys=True) + "`. Solver budget 30 seconds, node cap 0, watchdog 90 seconds. Shared KTNS and lower-bound verifier authenticates every valid result; no historical runtime equivalence is assumed.",
             "## 4. New-run completeness\n\n" + markdown_table(["policy", "executed", *STATUSES], diagnostics) + "\n" + markdown_table(["instance_id", "policy", "executed", "run_status", "solver_status", "exit_code", "error"], rows) + "\nArchived solved counts:\n\n" + markdown_table(["role", "policy", "count", "optimal"], reference_summary),
             "## 5. Primary MLSB comparison\n\nOnly matched OPTIMAL pairs compare completed trees. Reductions with a reference root proof are N/A; W/T/L includes 0/0 ties. Solved-status gains do not measure tree reduction.\n\n" + primary,
             "## 6. Secondary standard B&B comparison\n\nSame ms40 incumbent; contextual baseline+MLSB starts from a different incumbent and is excluded from these pairings.\n\n" + secondary,
             "## 7. Instance-by-instance evidence\n\nEach new entry is status / DFS nodes / primary pairing. TIME_LIMIT nodes are partial effort.\n\n" + markdown_table(list(evidence[0]), evidence),
             "## 8. Search-effort and execution diagnostics\n\n" + markdown_table(list(diagnostics[0]), diagnostics) + "\n" + markdown_table(list(efforts[0]), efforts) + "\nTiny deterministic fixture result: " + fixture_line + ". Tests cover empty grandchildren, root proofs, all tie breakers and arithmetic overflow. These counts describe 12 decision states across three synthetic fixtures, not benchmark decisions. Whole-tree probes may differ because branching changes later states.\n\nHistorical timings below are descriptive, from archived executions; no controlled speedup ratio or runtime ranking is calculated.\n\n" + markdown_table(list(old_times[0]), old_times),
             "## 9. Conclusions and limitations\n\n" + summary + " Thirty-second censoring and noninterruptible expert evaluations can change solved counts; machine/compiler differences affect comparisons under limits. TIME_LIMIT and watchdog cases establish no completed-tree reduction. This is a follow-up on a previously analyzed validation subset, with no held-out test or generation-throughput claim. Interpret matched node sums alongside medians, W/T/L and instance evidence; one large instance can dominate the weighted result. These observations support interpretation only; no additional experiments are launched.",
             "## 10. Reproduction\n\nUser execution: `" + USER_COMMAND + "`. Deferred analysis: `python3 scripts/run_mlsb_gap_scoring_v1.py report`. Artifacts under results/mlsb_gap_scoring_v1/: reference_lock.json, manifest.json, preparation_verification.json, new_runs.csv, historical_references.csv, paired_comparisons.csv, verification.json and runs/. Exact wrapper and initial-order hashes accompany the CSV evidence; final report/script hashes are in verification.json."]
    report_path = OUT / ("REPORT.md" if complete else "PARTIAL_REPORT.md")
    atomic(report_path, ("\n\n".join(parts) + "\n").encode())
    verification = dict(schema=1, generated_utc=now(), complete=complete, selection_instances_checked=21, ms40_incumbent_hashes_checked=21,
                        historical_reference_rows_read=63, historical_benchmark_runs_executed=0, new_benchmark_runs_planned=63,
                        primary_pairs_planned=63, secondary_pairs_planned=63, primary_pairs_written=63, secondary_pairs_written=63,
                        catalog_sha256=CATALOG_SHA, preparation_verification=prep, manifest_sha256=sha(OUT / "manifest.json"),
                        reference_lock_sha256=sha(OUT / "reference_lock.json"), protected_files_unchanged=True,
                        slot_counts=count, slot_statuses=rows, valid_full_order_ktns_checks=sum(r["run_status"] == "VALID" for r in rows),
                        mathematical_aggregations_recomputed_from_csv=True, primary=primary_summaries, secondary=secondary_summaries,
                        known_optima_checked=lock["known_optima"], correctness_error_slots=count["statuses"]["CORRECTNESS_ERROR"],
                        all_saved_valid_proofs_consistent=True,
                        report_path=report_path.relative_to(ROOT).as_posix(), report_sha256=sha(report_path), script_sha256=sha(Path(__file__)),
                        paired_csv_sha256=sha(OUT / "paired_comparisons.csv"), historical_csv_sha256=sha(OUT / "historical_references.csv"))
    save(OUT / "verification.json", verification)
    print("Saved " + str(report_path))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command")
    for name in ("prepare", "preflight", "test", "run", "status", "report"):
        commands.add_parser(name)
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0
    try:
        require(sys.version_info >= (3, 11), "Python 3.11+ required")
        if args.command == "prepare":
            prepare()
        elif args.command == "preflight":
            preflight()
        elif args.command == "test":
            run_tests()
        elif args.command == "status":
            status_command()
        elif args.command == "report":
            report_campaign()
        elif args.command == "run":
            run_campaign()
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        if args.command in ("prepare", "preflight", "test"):
            atomic(OUT / "PREPARATION_BLOCKER.md", ("# Preparation blocker\n\n" + str(exc) + "\n\nNo benchmark/reference campaign or results report was launched.\n").encode())
        print("ERROR: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
