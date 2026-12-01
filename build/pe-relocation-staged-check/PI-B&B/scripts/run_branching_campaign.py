"""Fixed, sequential 80-instance / 240-run SSP branching campaign."""
import csv
import datetime
import hashlib
import io
import json
import math
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results/branching_campaign_v1"
FAMILIES = ("Yanasse", "Crama", "Catanzaro", "Mecler")
QUOTAS = {
    "Yanasse": {8: 4, 9: 4, 10: 3, 15: 3, 20: 3, 25: 3},
    "Crama": {10: 7, 15: 7, 30: 3, 40: 3},
    "Catanzaro": {10: 7, 15: 7, 30: 3, 40: 3},
    "Mecler": {50: 8, 60: 6, 70: 6},
}
POLICIES = ("baseline", "tsb", "mlsb")
TIME_LIMIT = 30
WATCHDOG = 90
SELECTION_COLUMNS = ["instance_id", "family", "n_jobs", "n_tools", "capacity", "split", "canonical_sha256", "normalized_path"]
COUNTERS = ["search_nodes", "search_leaves", "bound_prunes", "branch_decisions", "expert_probe_nodes"]
METRICS = ["objective", *COUNTERS, "elapsed_ms"]
RUN_COLUMNS = ["instance_id", "family", "n_jobs", "n_tools", "capacity", "policy", "run_status", "objective",
               "search_nodes", "search_leaves", "bound_prunes", "branch_decisions", "expert_probe_nodes",
               "elapsed_ms", "wall_elapsed_ms", "exit_code", "error"]
EXIT_STATUS = {0: "OPTIMAL", 2: "TIME_LIMIT", 3: "NODE_LIMIT"}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as stream:
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def save_json(path, value):
    atomic_write(path, (json.dumps(value, indent=2, ensure_ascii=True, allow_nan=False) + "\n").encode("utf-8"))


def decode_json(value):
    def invalid_constant(token):
        raise ValueError(f"non-finite JSON number: {token}")
    return json.loads(value, parse_constant=invalid_constant)


def csv_bytes(columns, rows):
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode("utf-8")


def checked_command(command):
    print("Preparation: " + " ".join(map(str, command)), flush=True)
    result = subprocess.run(list(map(str, command)), cwd=ROOT)
    if result.returncode:
        raise RuntimeError(f"preparation failed (exit {result.returncode}): {command}")


def prepare_environment():
    if sys.version_info < (3, 11):
        raise RuntimeError("Python 3.11+ is required")
    if not shutil.which("cmake"):
        raise RuntimeError("CMake is missing from PATH; use the README setup instructions")
    catalog = ROOT / "data/catalog.csv"
    missing = not catalog.is_file()
    if not missing:
        with catalog.open(encoding="utf-8", newline="") as stream:
            missing = any(not (ROOT / row["normalized_path"]).is_file() for row in csv.DictReader(stream))
    if missing:
        for script in ("fetch_benchmarks.py", "prepare_benchmarks.py", "audit_benchmarks.py"):
            checked_command([sys.executable, "scripts/" + script])
    else:
        checked_command([sys.executable, "scripts/audit_benchmarks.py"])
    checked_command(["cmake", "-S", ".", "-B", "build", "-DCMAKE_BUILD_TYPE=Release"])
    checked_command(["cmake", "--build", "build", "--config", "Release", "-j"])
    checked_command(["ctest", "--test-dir", "build", "-C", "Release", "--output-on-failure"])
    checked_command([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"])
    for name in ("build/Release/ssp_solver.exe", "build/ssp_solver.exe", "build/ssp_solver"):
        if (ROOT / name).is_file():
            return ROOT / name
    raise RuntimeError("no Release solver executable exists in the prescribed locations")


def select_instances():
    with (ROOT / "data/catalog.csv").open(encoding="utf-8", newline="") as stream:
        eligible = [r for r in csv.DictReader(stream) if r["split"] == "train" and r["family"] in FAMILIES]
    eligible.sort(key=lambda r: (FAMILIES.index(r["family"]), r["normalized_path"]))
    unique, seen = [], set()
    for row in eligible:
        if row["canonical_sha256"] not in seen:
            seen.add(row["canonical_sha256"])
            unique.append(row)
    selected = []
    for family in FAMILIES:
        family_rows = []
        for n, quota in QUOTAS[family].items():
            bucket = sorted((r for r in unique if r["family"] == family and int(r["n_jobs"]) == n),
                            key=lambda r: (int(r["n_tools"]), int(r["capacity"]), r["normalized_path"]))
            count = len(bucket)
            if count < quota:
                raise RuntimeError(f"insufficient unique training data for {family}, n={n}: {count} < {quota}")
            family_rows.extend(bucket[((2 * i + 1) * count) // (2 * quota)] for i in range(quota))
        family_rows.sort(key=lambda r: (int(r["n_jobs"]), int(r["n_tools"]), int(r["capacity"]), r["normalized_path"]))
        selected.extend({key: row[key] for key in SELECTION_COLUMNS} for row in family_rows)
    if len(selected) != 80 or len({r["instance_id"] for r in selected}) != 80 or len({r["canonical_sha256"] for r in selected}) != 80:
        raise RuntimeError("selection is not exactly 80 unique instance IDs and canonical hashes")
    for row in selected:
        path = ROOT / row["normalized_path"]
        if not path.is_file() or digest(path) != row["canonical_sha256"]:
            raise RuntimeError(f"selected file missing or hash differs: {path}")
    return selected


def optional_output(command):
    try:
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=15)
        return result.stdout.strip() if result.returncode == 0 and result.stdout.strip() else "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def make_manifest(executable, selected):
    lock = ROOT / "data/source.lock.json"
    compiler = "unknown"
    cache = ROOT / "build/CMakeCache.txt"
    if cache.exists():
        for line in cache.read_text(encoding="utf-8").splitlines():
            if line.startswith("CMAKE_CXX_COMPILER:FILEPATH="):
                compiler = optional_output([line.split("=", 1)[1], "--version"])
    source_files = sorted((ROOT / "src").glob("*")) + [ROOT / "CMakeLists.txt"]
    return {
        "campaign": "branching_campaign_v1",
        "source_lock": decode_json(lock.read_text(encoding="utf-8")),
        "source_lock_sha256": digest(lock),
        "catalog_sha256": digest(ROOT / "data/catalog.csv"),
        "executable_path": executable.relative_to(ROOT).as_posix(),
        "executable_absolute_path": str(executable.resolve()),
        "executable_sha256": digest(executable),
        "solver_source_sha256": {p.relative_to(ROOT).as_posix(): digest(p) for p in source_files if p.is_file()},
        "repository_git_commit": optional_output(["git", "rev-parse", "HEAD"]),
        "operating_system": platform.platform(),
        "cpu_model": platform.processor() or "unknown",
        "python_version": sys.version,
        "compiler_version": compiler,
        "build_configuration": "Release",
        "utc_start_time": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "constants": {"instances": 80, "planned_runs": 240, "policies": list(POLICIES),
                      "time_limit_s": TIME_LIMIT, "node_limit": 0, "watchdog_s": WATCHDOG,
                      "sequential": True, "split": "train", "family_order": list(FAMILIES)},
        "quotas": {f: {str(n): q for n, q in QUOTAS[f].items()} for f in FAMILIES},
        "selection_algorithm": "global canonical de-duplication; sorted-bucket midpoint indices floor((2*i+1)*N/(2*q))",
        "selected_instance_ids": [r["instance_id"] for r in selected],
        "preparation_checks": "benchmark audit, Release build, CTest and Python unittest all passed",
    }


def check_manifest_and_selection(manifest, selected):
    OUT.mkdir(parents=True, exist_ok=True)
    selection_path = OUT / "selection.csv"
    content = csv_bytes(SELECTION_COLUMNS, selected)
    if selection_path.exists() and selection_path.read_bytes() != content:
        raise RuntimeError("selection.csv differs from the exact recomputed selection")
    manifest_path = OUT / "manifest.json"
    if manifest_path.exists():
        saved = decode_json(manifest_path.read_text(encoding="utf-8"))
        candidate = dict(manifest, utc_start_time=saved.get("utc_start_time"))
        if not saved.get("utc_start_time") or saved != candidate:
            differing = sorted(k for k in set(saved) | set(candidate) if saved.get(k) != candidate.get(k))
            raise RuntimeError(f"manifest differs; refusing to mix experiments: {differing}")
        if not selection_path.exists():
            raise RuntimeError("manifest exists but selection.csv is missing")
    else:
        if any((OUT / "runs").glob("*.json")):
            raise RuntimeError("saved runs exist without a manifest; refusing to mix experiments")
        atomic_write(selection_path, content)
        save_json(manifest_path, manifest)
    (OUT / "runs").mkdir(exist_ok=True)


def metadata(row, policy):
    return {"instance_id": row["instance_id"], "family": row["family"],
            "n_jobs": int(row["n_jobs"]), "n_tools": int(row["n_tools"]), "capacity": int(row["capacity"]),
            "split": row["split"], "normalized_path": row["normalized_path"], "policy": policy,
            "requested_time_limit_s": TIME_LIMIT, "watchdog_s": WATCHDOG}


def valid_number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def validate_solver(value, row, policy):
    if not isinstance(value, dict) or value.get("instance") != row["normalized_path"] or value.get("policy") != policy:
        raise ValueError("solver instance/policy mismatch or non-object JSON")
    if value.get("status") not in EXIT_STATUS.values():
        raise ValueError(f"unexpected solver status: {value.get('status')}")
    for key in ["objective", *COUNTERS]:
        if type(value.get(key)) is not int or value[key] < 0:
            raise ValueError(f"missing/invalid nonnegative integer: {key}")
    if not valid_number(value.get("elapsed_ms")):
        raise ValueError("missing/invalid elapsed_ms")
    permutation = value.get("permutation")
    if not isinstance(permutation, list) or any(type(j) is not int for j in permutation) or sorted(permutation) != list(range(int(row["n_jobs"]))):
        raise ValueError("invalid full permutation")


def record_path(row, policy):
    return OUT / "runs" / (row["instance_id"] + "__" + policy + ".json")


def validate_wrapper(wrapper, row, policy):
    if not isinstance(wrapper, dict) or any(wrapper.get(k) != v for k, v in metadata(row, policy).items()):
        raise ValueError("wrapper metadata/settings mismatch")
    required = ["exit_code", "run_status", "wall_elapsed_ms", "solver_result", "stdout", "stderr", "error"]
    if any(k not in wrapper for k in required) or not valid_number(wrapper.get("wall_elapsed_ms")):
        raise ValueError("incomplete wrapper or invalid wall time")
    if not isinstance(wrapper["stdout"], str) or not isinstance(wrapper["stderr"], str):
        raise ValueError("stdout/stderr must be strings")
    if wrapper["exit_code"] is not None and type(wrapper["exit_code"]) is not int:
        raise ValueError("invalid exit_code")
    status = wrapper["run_status"]
    if status in EXIT_STATUS.values():
        validate_solver(wrapper["solver_result"], row, policy)
        if EXIT_STATUS.get(wrapper["exit_code"]) != status or wrapper["solver_result"]["status"] != status:
            raise ValueError("exit/status mismatch")
        if decode_json(wrapper["stdout"]) != wrapper["solver_result"] or wrapper["error"] is not None:
            raise ValueError("solver JSON not preserved exactly, or successful wrapper contains an error")
    elif status in ("RUN_ERROR", "WATCHDOG_KILLED"):
        if wrapper["solver_result"] is not None or not isinstance(wrapper["error"], str) or not wrapper["error"]:
            raise ValueError("invalid failure diagnostic/solver_result")
        if status == "WATCHDOG_KILLED" and wrapper["exit_code"] is not None:
            raise ValueError("watchdog exit code must be unavailable")
        if status == "RUN_ERROR":
            # An accepted, validated result must never be relabeled as a failure.
            try:
                value = decode_json(wrapper["stdout"])
                validate_solver(value, row, policy)
            except (ValueError, TypeError):
                pass
            else:
                if EXIT_STATUS.get(wrapper["exit_code"]) == value["status"]:
                    raise ValueError("RUN_ERROR contains a valid accepted solver return")
    else:
        raise ValueError("invalid run_status")


def attempted_run(executable, row, policy):
    wrapper = dict(metadata(row, policy), exit_code=None, run_status="RUN_ERROR", wall_elapsed_ms=0,
                   solver_result=None, stdout="", stderr="", error=None)
    start = time.perf_counter()
    try:
        result = subprocess.run([str(executable), "--instance", row["normalized_path"], "--policy", policy,
                                 "--time-limit-s", str(TIME_LIMIT), "--node-limit", "0"],
                                cwd=ROOT, timeout=WATCHDOG, capture_output=True, text=True)
        wrapper.update(exit_code=result.returncode, stdout=result.stdout, stderr=result.stderr)
        try:
            value = decode_json(result.stdout)
            validate_solver(value, row, policy)
            if EXIT_STATUS.get(result.returncode) != value["status"]:
                raise ValueError(f"unexpected exit/status pair {result.returncode}/{value['status']}")
            wrapper.update(run_status=value["status"], solver_result=value)
        except (ValueError, TypeError) as error:
            wrapper["error"] = str(error)
    except subprocess.TimeoutExpired as error:
        def captured(value):
            return value.decode(errors="replace") if isinstance(value, bytes) else value or ""
        wrapper.update(run_status="WATCHDOG_KILLED", stdout=captured(error.stdout), stderr=captured(error.stderr),
                       error=f"external watchdog exceeded {WATCHDOG} seconds")
    except OSError as error:
        wrapper["error"] = str(error)
    wrapper["wall_elapsed_ms"] = (time.perf_counter() - start) * 1000
    validate_wrapper(wrapper, row, policy)
    return wrapper


def collect(selected):
    expected = {record_path(row, p) for row in selected for p in POLICIES}
    unexpected = set((OUT / "runs").glob("*.json")) - expected
    if unexpected:
        raise RuntimeError(f"unexpected run files: {sorted(map(str, unexpected))}")
    records = []
    for row in selected:
        for policy in POLICIES:
            path = record_path(row, policy)
            if path.exists():
                try:
                    wrapper = decode_json(path.read_text(encoding="utf-8"))
                    validate_wrapper(wrapper, row, policy)
                except (ValueError, TypeError) as error:
                    raise RuntimeError(f"corrupt/inconsistent saved wrapper {path}: {error}") from error
                records.append(wrapper)
    return records


def write_runs_csv(records):
    rows = []
    for record in records:
        row = {key: record.get(key) for key in RUN_COLUMNS}
        for key in METRICS:
            row[key] = (record["solver_result"] or {}).get(key)
        rows.append(row)
    atomic_write(OUT / "runs.csv", csv_bytes(RUN_COLUMNS, rows))


def main():
    executable = prepare_environment()
    selected = select_instances()
    check_manifest_and_selection(make_manifest(executable, selected), selected)
    previous = collect(selected)
    write_runs_csv(previous)
    print(f"Campaign: {len(previous)}/240 attempted; {240 - len(previous)} remain", flush=True)
    try:
        for row in selected:
            for policy in POLICIES:
                if record_path(row, policy).exists():
                    continue
                wrapper = attempted_run(executable, row, policy)
                save_json(record_path(row, policy), wrapper)
                records = collect(selected)
                write_runs_csv(records)
                result = wrapper["solver_result"] or {}
                print(f"[{len(records)}/240] {row['instance_id']} {policy}: {wrapper['run_status']} "
                      f"objective={result.get('objective')} nodes={result.get('search_nodes')} "
                      f"probes={result.get('expert_probe_nodes')} wall_ms={wrapper['wall_elapsed_ms']:.1f}", flush=True)
    finally:
        records = collect(selected)
        write_runs_csv(records)
        print(f"Saved completion count: {len(records)}/240; CSV rebuilt from validated wrappers", flush=True)
    if len(records) != 240:
        raise RuntimeError("campaign incomplete; resume the same command")
    print("All 240 attempts recorded. Analyze the saved data and write REPORT.md.", flush=True)


if __name__ == "__main__":
    os.chdir(ROOT)
    try:
        main()
    except KeyboardInterrupt:
        print("Interrupted; saved attempts are preserved. Resume the same command.", file=sys.stderr)
        sys.exit(130)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Campaign stopped: {error}", file=sys.stderr)
        sys.exit(1)
