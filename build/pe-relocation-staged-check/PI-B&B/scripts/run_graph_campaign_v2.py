"""Frozen SSP graph campaign: preparation, sequential execution and analysis."""
import argparse
from collections import Counter, defaultdict
import csv
import datetime
import hashlib
import io
import json
import math
from pathlib import Path
import platform
import re
import statistics
import subprocess
import sys
import time

from prepare_benchmarks import canonical_bytes, read_canonical
from run_branching_campaign import (atomic_write, csv_bytes, decode_json, digest,
                                    save_json, validate_solver, valid_number,
                                    COUNTERS, RUN_COLUMNS, EXIT_STATUS)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results/graph_campaign_v2"
SPEC = ROOT / "CODEX_SSP_GRAPH_CAMPAIGN_V2_PREP_ONLY.md"
SELECTION_SHA = "1f3d506a62b3d462fb623630716fd1bd85db7672df76d54ae09c722a42e71315"
CATALOG_SHA = "365c6f1e76efa7628276a1db2480451cab4fd9a8c6638af7f19f4564dd8f7f84"
UPSTREAM_COMMIT = "075705c5463c26a48a8f812153aad747fe15ce6b"
FAMILIES = ("Yanasse", "Crama", "Catanzaro")
POLICIES = ("baseline", "tsb", "mlsb")
QUOTAS = {"Yanasse": {10: 16, 15: 16, 20: 8}, "Crama": {10: 20, 15: 20}, "Catanzaro": {10: 20, 15: 20}}
PLANNED = 360
TIME_LIMIT = 120
WATCHDOG = 240
IDENTITY_COLUMNS = ["instance_id", "family", "n_jobs", "n_tools", "capacity", "normalized_path", "canonical_sha256", "split"]
APPENDIX_FEATURES = ["bip_density", "job_overlap_clustering", "mean_jaccard", "pair_cofit_fraction", "job_utilization"]
FEATURES = APPENDIX_FEATURES + ["c_per_m", "c_per_n", "overlap_edge_fraction", "mean_forced_pair_inserts",
                               "job_degree_cv", "tool_degree_cv", "mst_switch_per_edge"]
STATUSES = ("OPTIMAL", "TIME_LIMIT", "NODE_LIMIT", "WATCHDOG_KILLED", "RUN_ERROR")


def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def fixed_selection():
    companion = ROOT / "SSP_GRAPH_CAMPAIGN_V2_SELECTION.csv"
    if companion.exists():
        content = companion.read_bytes().replace(b"\r\n", b"\n")
    elif SPEC.exists():
        blocks = re.findall(r"```csv\s*\n(.*?)```", SPEC.read_text(encoding="utf-8-sig"), re.S)
        if len(blocks) != 1:
            raise ValueError("specification must contain exactly one frozen CSV appendix")
        content = blocks[0].replace("\r\n", "\n").encode("utf-8")
    elif (OUT / "selection.csv").exists():
        content = (OUT / "selection.csv").read_bytes()
    else:
        raise ValueError("frozen Appendix A or companion CSV is missing; selection cannot be recreated by sampling")
    if hashlib.sha256(content).hexdigest() != SELECTION_SHA:
        raise ValueError("frozen selection SHA-256 mismatch")
    reader = csv.DictReader(io.StringIO(content.decode("utf-8")))
    if reader.fieldnames != IDENTITY_COLUMNS + APPENDIX_FEATURES:
        raise ValueError("unexpected frozen selection columns")
    rows = list(reader)
    if len(rows) != 120 or len({r["instance_id"] for r in rows}) != 120 or len({r["canonical_sha256"] for r in rows}) != 120:
        raise ValueError("selection must contain exactly 120 unique IDs and canonical hashes")
    for family in FAMILIES:
        if Counter(int(r["n_jobs"]) for r in rows if r["family"] == family) != Counter(QUOTAS[family]):
            raise ValueError(f"fixed size quota mismatch: {family}")
    return content, rows


def validate_inputs(rows):
    catalog = ROOT / "data/catalog.csv"
    lock = ROOT / "data/source.lock.json"
    if not catalog.is_file() or digest(catalog) != CATALOG_SHA:
        raise ValueError("expected catalog missing or SHA-256 differs; do not substitute data")
    if not lock.is_file() or decode_json(lock.read_text(encoding="utf-8")).get("commit") != UPSTREAM_COMMIT:
        raise ValueError("expected pinned source.lock.json missing or commit differs")
    with catalog.open(encoding="utf-8", newline="") as stream:
        catalog_rows = {r["instance_id"]: r for r in csv.DictReader(stream)}
    old = ROOT / "results/branching_campaign_v1/selection.csv"
    old_hashes, old_ids = set(), set()
    if old.exists():
        with old.open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                old_hashes.add(row["canonical_sha256"])
                old_ids.add(row["instance_id"])
    instances = {}
    for row in rows:
        ident = row["instance_id"]
        original = catalog_rows.get(ident)
        if not original or any(row[k] != original[k] for k in IDENTITY_COLUMNS) or row["split"] != "train":
            raise ValueError(f"{ident}: selection conflicts with catalog or train-only rule")
        if ident in old_ids or row["canonical_sha256"] in old_hashes:
            raise ValueError(f"{ident}: overlaps v1 ID or canonical hash")
        parsed = read_canonical((ROOT / row["normalized_path"]).read_bytes())
        if parsed[:3] != tuple(int(row[k]) for k in ("n_jobs", "n_tools", "capacity")):
            raise ValueError(f"{ident}: normalized dimensions conflict")
        # Compare the canonical representation, not a raw-file-byte digest.
        if hashlib.sha256(canonical_bytes(*parsed)).hexdigest() != row["canonical_sha256"]:
            raise ValueError(f"{ident}: canonical content mismatch")
        instances[ident] = parsed
    return instances


def graph_features(instance):
    n, m, capacity, matrix = instance
    tools = [{t for t, entry in enumerate(row) if entry} for row in matrix]
    neighbors = [set() for _ in range(n)]
    weights = [[0] * n for _ in range(n)]
    jaccard, cofit, overlap, forced = [], [], [], []
    for i in range(n):
        for j in range(i + 1, n):
            union = len(tools[i] | tools[j])
            intersection = len(tools[i] & tools[j])
            jaccard.append(intersection / union if union else 1.0)
            cofit.append(int(union <= capacity))
            overlap.append(int(intersection > 0))
            weights[i][j] = weights[j][i] = max(0, union - capacity)
            forced.append(weights[i][j])
            if intersection:
                neighbors[i].add(j)
                neighbors[j].add(i)
    clustering = []
    for adjacent in neighbors:
        ordered = sorted(adjacent)
        triangles = sum(v in neighbors[u] for k, u in enumerate(ordered) for v in ordered[k + 1:])
        clustering.append(triangles / math.comb(len(ordered), 2) if len(ordered) >= 2 else 0.0)
    reached = set()
    distance = [math.inf] * n
    distance[0] = 0
    mst = 0
    for _ in range(n):
        vertex = min((i for i in range(n) if i not in reached), key=lambda i: (distance[i], i))
        mst += distance[vertex]
        reached.add(vertex)
        for j in range(n):
            if j not in reached:
                distance[j] = min(distance[j], weights[vertex][j])
    def average(values):
        return statistics.mean(values) if values else 0.0
    def cv(values):
        mean = average(values)
        return statistics.pstdev(values) / mean if mean else 0.0
    edges = sum(map(sum, matrix))
    return dict(zip(FEATURES, [edges / (n * m), average(clustering), average(jaccard), average(cofit),
                              edges / (n * capacity), capacity / m, capacity / n, average(overlap),
                              average(forced), cv(list(map(len, tools))),
                              cv([sum(row[t] for row in matrix) for t in range(m)]), mst / (n - 1) if n > 1 else 0.0]))


def executable_path():
    for name in ("build/Release/ssp_solver.exe", "build/ssp_solver.exe", "build/ssp_solver"):
        if (ROOT / name).is_file():
            return ROOT / name
    raise ValueError("Release executable missing: cmake -S . -B build -DCMAKE_BUILD_TYPE=Release; cmake --build build --config Release -j")


def environment():
    compiler = "unknown"
    cache = ROOT / "build/CMakeCache.txt"
    if cache.exists():
        for line in cache.read_text(encoding="utf-8").splitlines():
            if line.startswith("CMAKE_CXX_COMPILER:FILEPATH="):
                try:
                    result = subprocess.run([line.split("=", 1)[1], "--version"], capture_output=True, text=True, timeout=15)
                    if result.returncode == 0:
                        compiler = result.stdout.strip() or "unknown"
                except (OSError, subprocess.SubprocessError):
                    pass
    return dict(platform=platform.platform(), python=sys.version, python_executable=str(Path(sys.executable).resolve()),
                cpu=platform.processor() or "unknown", compiler=compiler)


def identity(rows, executable):
    files = [ROOT / "data/catalog.csv", ROOT / "data/source.lock.json", ROOT / "CMakeLists.txt",
             ROOT / "scripts/run_graph_campaign_v2.py", ROOT / "scripts/run_branching_campaign.py",
             ROOT / "scripts/prepare_benchmarks.py", ROOT / "scripts/audit_benchmarks.py", ROOT / "scripts/fetch_benchmarks.py",
             OUT / "selection.csv", OUT / "graph_features.csv", executable]
    files += [p for p in (ROOT / "src").glob("*") if p.is_file()]
    previous = ROOT / "results/branching_campaign_v1/selection.csv"
    if previous.exists():
        files.append(previous)
    hashes = {p.relative_to(ROOT).as_posix(): digest(p) for p in sorted(files, key=lambda p: p.relative_to(ROOT).as_posix())}
    return dict(settings=dict(instances=120, attempts=PLANNED, policies=list(POLICIES), internal_limit_s=TIME_LIMIT,
                              watchdog_s=WATCHDOG, node_limit=0, sequential=True, split="train",
                              quotas={f: {str(n): q for n, q in values.items()} for f, values in QUOTAS.items()},
                              feature_definition_version=1), hashes=hashes,
                executable_path=executable.relative_to(ROOT).as_posix(), environment=environment(),
                ordered_instance_ids=[r["instance_id"] for r in rows],
                v1_selection_available=previous.exists(), source_commit=UPSTREAM_COMMIT)


def identity_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def write_exact(path, content):
    if path.exists():
        if path.read_bytes() != content:
            raise ValueError(f"existing preparation asset differs: {path}; refusing to overwrite")
    else:
        atomic_write(path, content)


def handoff():
    python = "& '" + str(Path(sys.executable).resolve()).replace("'", "''") + "'"
    if sys.platform == "win32":
        setup = ("```powershell\nSet-Location -LiteralPath '" + str(ROOT).replace("'", "''") + "'\n"
                 "$env:Path = 'C:\\Program Files\\Microsoft Visual Studio\\2022\\Community\\Common7\\IDE\\CommonExtensions\\Microsoft\\CMake\\CMake\\bin;C:\\msys64\\ucrt64\\bin;' + $env:Path\n")
    else:
        python = "python3"
        setup = "```sh\ncd '" + str(ROOT) + "'\n"
    commands = [python + " scripts/audit_benchmarks.py", "cmake -S . -B build -DCMAKE_BUILD_TYPE=Release",
                "cmake --build build --config Release -j", "ctest --test-dir build -C Release --output-on-failure",
                python + " -m unittest discover -s tests -p 'test_*.py'",
                python + " scripts/run_graph_campaign_v2.py prepare", python + " scripts/run_graph_campaign_v2.py status",
                python + " scripts/run_graph_campaign_v2.py run", python + " scripts/run_graph_campaign_v2.py status",
                python + " scripts/run_graph_campaign_v2.py report"]
    return ("# Run graph campaign v2\n\nUse the exact commands below, in order. The run command starts the expensive experiment. "
            "No data downloads are needed: the verified pinned dataset is already present. Stop if audit/build/tests fail.\n\n" +
            setup + "\n".join(commands) + "\n```\n\n"
            "360 sequential attempts are planned on 120 fixed training inputs: 120-second internal limit, unlimited nodes, "
            "240-second external watchdog. The nominal internal-limit ceiling is 12 hours if every run reaches 120 seconds; "
            "this is not a wall-time prediction and watchdog overruns can make the worst case longer.\n\n"
            "After interruption, repeat the same run command to resume. Completed attempts, including timeouts/errors/watchdogs, "
            "are skipped, never retried automatically. Do not edit or rebuild the pinned executable, inputs, script, or graph features "
            "during the campaign. Hash mismatches and corrupt wrappers stop execution; preserve them and report the exact error.\n\n"
            "Status lists saved statuses and missing combinations. Generate the report only after 360/360 attempts are saved. "
            "If interrupted, no completed report is fabricated. Raw diagnostics are in runs/<instance_id>__<policy>.json; "
            "inspect stdout, stderr, error, exit_code and run_status. NODE_LIMIT with node limit zero is anomalous.\n\n"
            "All outputs are under results/graph_campaign_v2/: selection.csv, graph_features.csv, manifest.json, runs.csv, "
            "analysis_joined.csv (after report), and REPORT.md (after report). A complete campaign means all attempts exist, "
            "not all outcomes are optimal. TIME_LIMIT incumbents are not optimality proofs. Prior v1 outputs remain separate.\n")


def prepare():
    if sys.version_info < (3, 11):
        raise ValueError("Python 3.11+ is required")
    content, rows = fixed_selection()
    instances = validate_inputs(rows)
    from audit_benchmarks import audit
    audit()
    computed = []
    for row in rows:
        features = graph_features(instances[row["instance_id"]])
        for key in APPENDIX_FEATURES:
            if abs(features[key] - float(row[key])) > 1e-8:
                raise ValueError(f"{row['instance_id']}: {key} conflicts with appendix: {features[key]} vs {row[key]}")
        computed.append({**{key: row[key] for key in IDENTITY_COLUMNS}, **features})
    executable = executable_path()
    # Check all preexisting assets before writing any new ones.
    assets = {OUT / "selection.csv": content,
              OUT / "graph_features.csv": csv_bytes(IDENTITY_COLUMNS + FEATURES, computed),
              OUT / "RUN_ME.md": handoff().encode("utf-8")}
    for path, value in assets.items():
        if path.exists() and path.read_bytes() != value:
            raise ValueError(f"preparation asset differs: {path}; refusing to overwrite")
    for path, value in assets.items():
        write_exact(path, value)
    current = identity(rows, executable)
    path = OUT / "manifest.json"
    if path.exists():
        saved = decode_json(path.read_text(encoding="utf-8"))
        if saved.get("identity") != current or saved.get("identity_sha256") != identity_digest(current):
            raise ValueError("manifest identity mismatch; no measurements were overwritten")
    else:
        if any((OUT / "runs").glob("*.json")):
            raise ValueError("run records exist without a manifest")
        save_json(path, dict(identity=current, identity_sha256=identity_digest(current), prepared_utc=utc(), launches=[]))
    (OUT / "runs").mkdir(exist_ok=True)
    existing = collect(rows, identity_digest(current))
    if not (OUT / "runs.csv").exists():
        write_runs_csv(existing)
    print(f"Prepared 120 fixed training instances; {PLANNED} planned attempts. No solver runs executed by prepare.")
    for family in FAMILIES:
        print(f"{family}: {QUOTAS[family]} (40 instances)")
    print(f"Verified appendix SHA-256: {SELECTION_SHA}; existing attempts: {len(existing)}/{PLANNED}")


def load_prepared():
    _, rows = fixed_selection()
    path = OUT / "manifest.json"
    if not path.is_file():
        raise ValueError("run prepare first: manifest.json is missing")
    saved = decode_json(path.read_text(encoding="utf-8"))
    current = identity(rows, executable_path())
    if current != saved.get("identity") or identity_digest(current) != saved.get("identity_sha256"):
        raise ValueError("manifest/hash/provenance mismatch; refusing to mix or overwrite results")
    validate_inputs(rows)
    with (OUT / "graph_features.csv").open(encoding="utf-8", newline="") as stream:
        features = list(csv.DictReader(stream))
    if [r["instance_id"] for r in features] != [r["instance_id"] for r in rows]:
        raise ValueError("graph features order/coverage mismatch")
    return rows, {r["instance_id"]: {k: float(r[k]) for k in FEATURES} for r in features}, saved


def record_path(row, policy):
    return OUT / "runs" / (row["instance_id"] + "__" + policy + ".json")


def metadata(row, policy, fingerprint):
    return dict(instance_id=row["instance_id"], family=row["family"], n_jobs=int(row["n_jobs"]),
                n_tools=int(row["n_tools"]), capacity=int(row["capacity"]), split=row["split"],
                normalized_path=row["normalized_path"], canonical_sha256=row["canonical_sha256"], policy=policy,
                requested_time_limit_s=TIME_LIMIT, requested_node_limit=0, watchdog_s=WATCHDOG,
                manifest_identity_sha256=fingerprint)


def validate_wrapper(value, row, policy, fingerprint):
    if not isinstance(value, dict) or any(value.get(k) != v for k, v in metadata(row, policy, fingerprint).items()):
        raise ValueError("wrapper metadata/settings/identity mismatch")
    required = ["exit_code", "run_status", "wall_elapsed_ms", "solver_result", "stdout", "stderr", "error", "parsed_json", "attempted_at_utc"]
    if any(k not in value for k in required) or not valid_number(value["wall_elapsed_ms"]):
        raise ValueError("incomplete wrapper or invalid wall time")
    if not isinstance(value["stdout"], str) or not isinstance(value["stderr"], str):
        raise ValueError("invalid captured output")
    if value["exit_code"] is not None and type(value["exit_code"]) is not int:
        raise ValueError("invalid exit code")
    try:
        parsed = decode_json(value["stdout"])
    except ValueError:
        parsed = None
    if parsed != value["parsed_json"]:
        raise ValueError("decoded stdout was not preserved")
    if value["run_status"] in EXIT_STATUS.values():
        validate_solver(value["solver_result"], row, policy)
        if EXIT_STATUS.get(value["exit_code"]) != value["run_status"] or value["solver_result"]["status"] != value["run_status"]:
            raise ValueError("exit/status mismatch")
        if parsed != value["solver_result"] or value["error"] is not None:
            raise ValueError("accepted solver JSON/error mismatch")
    elif value["run_status"] in ("RUN_ERROR", "WATCHDOG_KILLED"):
        if value["solver_result"] is not None or not isinstance(value["error"], str) or not value["error"]:
            raise ValueError("invalid failed-attempt diagnostics")
        if value["run_status"] == "WATCHDOG_KILLED" and value["exit_code"] is not None:
            raise ValueError("watchdog exit code must be unavailable")
        if value["run_status"] == "RUN_ERROR":
            try:
                validate_solver(parsed, row, policy)
            except (ValueError, TypeError):
                pass
            else:
                if EXIT_STATUS.get(value["exit_code"]) == parsed["status"]:
                    raise ValueError("valid solver return mislabeled as RUN_ERROR")
    else:
        raise ValueError("unknown run status")


def attempt(executable, row, policy, fingerprint):
    value = dict(metadata(row, policy, fingerprint), exit_code=None, run_status="RUN_ERROR", wall_elapsed_ms=0,
                 solver_result=None, parsed_json=None, stdout="", stderr="", error=None, attempted_at_utc=utc())
    start = time.perf_counter()
    try:
        result = subprocess.run([str(executable), "--instance", row["normalized_path"], "--policy", policy,
                                 "--time-limit-s", "120", "--node-limit", "0"],
                                timeout=WATCHDOG, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=ROOT)
        value.update(exit_code=result.returncode, stdout=result.stdout, stderr=result.stderr)
    except subprocess.TimeoutExpired as error:
        def text(data):
            return data.decode("utf-8", errors="replace") if isinstance(data, bytes) else data or ""
        value.update(run_status="WATCHDOG_KILLED", stdout=text(error.stdout), stderr=text(error.stderr),
                     error=f"external watchdog exceeded {WATCHDOG} seconds")
    except OSError as error:
        value["error"] = str(error)
    value["wall_elapsed_ms"] = (time.perf_counter() - start) * 1000
    try:
        value["parsed_json"] = decode_json(value["stdout"])
        if value["run_status"] != "WATCHDOG_KILLED" and value["error"] is None:
            validate_solver(value["parsed_json"], row, policy)
            if EXIT_STATUS.get(value["exit_code"]) != value["parsed_json"]["status"]:
                raise ValueError("unexpected solver exit-code/status pair")
            value.update(run_status=value["parsed_json"]["status"], solver_result=value["parsed_json"])
    except (ValueError, TypeError) as error:
        if value["run_status"] != "WATCHDOG_KILLED":
            value["error"] = value["error"] or str(error)
    validate_wrapper(value, row, policy, fingerprint)
    return value


def collect(rows, fingerprint):
    expected = {record_path(row, p) for row in rows for p in POLICIES}
    extra = set((OUT / "runs").glob("*.json")) - expected
    if extra:
        raise ValueError(f"unexpected wrappers: {sorted(map(str, extra))}")
    records = []
    for row in rows:
        for policy in POLICIES:
            path = record_path(row, policy)
            if path.exists():
                try:
                    value = decode_json(path.read_text(encoding="utf-8"))
                    validate_wrapper(value, row, policy, fingerprint)
                except (ValueError, TypeError) as error:
                    raise ValueError(f"corrupt/inconsistent wrapper {path}: {error}") from error
                records.append(value)
    return records


def write_runs_csv(records):
    rows = []
    for value in records:
        row = {k: value.get(k) for k in RUN_COLUMNS}
        for key in ["objective", *COUNTERS, "elapsed_ms"]:
            row[key] = (value["solver_result"] or {}).get(key)
        rows.append(row)
    atomic_write(OUT / "runs.csv", csv_bytes(RUN_COLUMNS, rows))


def correctness(rows, records):
    by = {(r["instance_id"], r["policy"]): r for r in records}
    issues = []
    for row in rows:
        group = [by[row["instance_id"], p] for p in POLICIES if (row["instance_id"], p) in by]
        optima = {v["solver_result"]["objective"] for v in group if v["run_status"] == "OPTIMAL"}
        if len(optima) > 1:
            issues.append((row["instance_id"], "conflicting OPTIMAL objectives"))
        if optima and any(v["solver_result"] and v["solver_result"]["objective"] < min(optima) for v in group):
            issues.append((row["instance_id"], "incumbent below a certified optimum"))
    return issues


def status():
    rows, _, manifest = load_prepared()
    records = collect(rows, manifest["identity_sha256"])
    counts = Counter(v["run_status"] for v in records)
    print(f"Completed attempts: {len(records)}/{PLANNED}; missing combinations: {PLANNED - len(records)}")
    for outcome in STATUSES:
        print(f"{outcome}: {counts[outcome]}")
    present = {(r["instance_id"], r["policy"]) for r in records}
    for row in rows:
        missing = [p for p in POLICIES if (row["instance_id"], p) not in present]
        if missing:
            print(f"Missing {row['instance_id']}: {', '.join(missing)}")
    issues = correctness(rows, records)
    for ident, error in issues:
        print(f"CRITICAL correctness error: {ident}: {error}")
    print(f"Report readiness: {'complete attempts; report may be generated' if len(records) == PLANNED else 'not ready; campaign incomplete'}")
    if counts["NODE_LIMIT"]:
        print("ANOMALY: NODE_LIMIT occurred with unlimited requested nodes")
    return len(records)


def execute_pending(rows, manifest, invoke=attempt):
    fingerprint = manifest["identity_sha256"]
    records = collect(rows, fingerprint)
    present = {(r["instance_id"], r["policy"]) for r in records}
    executable = ROOT / manifest["identity"]["executable_path"]
    try:
        for row in rows:
            for policy in POLICIES:
                if (row["instance_id"], policy) in present:
                    continue
                value = invoke(executable, row, policy, fingerprint)
                validate_wrapper(value, row, policy, fingerprint)
                save_json(record_path(row, policy), value)
                records.append(value)
                present.add((row["instance_id"], policy))
                write_runs_csv(records)
                print(f"[{len(records)}/{PLANNED}] {row['instance_id']} {policy}: {value['run_status']} "
                      f"objective={(value['solver_result'] or {}).get('objective')} wall_ms={value['wall_elapsed_ms']:.2f}", flush=True)
    finally:
        records = collect(rows, fingerprint)
        write_runs_csv(records)
        print(f"Saved {len(records)}/{PLANNED} attempts; {PLANNED - len(records)} remain", flush=True)
    return records


def run():
    rows, _, manifest = load_prepared()
    launch = dict(started_utc=utc(), initial_attempts=len(collect(rows, manifest["identity_sha256"])), finished_utc=None)
    manifest["launches"].append(launch)
    save_json(OUT / "manifest.json", manifest)
    try:
        execute_pending(rows, manifest)
    finally:
        launch.update(finished_utc=utc(), saved_attempts=len(collect(rows, manifest["identity_sha256"])))
        save_json(OUT / "manifest.json", manifest)


def average_ranks(values):
    result = [0.0] * len(values)
    ordered = sorted(range(len(values)), key=lambda i: values[i])
    first = 0
    while first < len(ordered):
        last = first + 1
        while last < len(ordered) and values[ordered[last]] == values[ordered[first]]:
            last += 1
        for i in ordered[first:last]:
            result[i] = (first + 1 + last) / 2
        first = last
    return result


def spearman(x, y):
    if len(x) != len(y) or len(x) < 5 or len(set(x)) < 2 or len(set(y)) < 2:
        return None
    a, b = average_ranks(x), average_ranks(y)
    ma, mb = statistics.mean(a), statistics.mean(b)
    denominator = math.sqrt(sum((v - ma) ** 2 for v in a) * sum((v - mb) ** 2 for v in b))
    return sum((v - ma) * (w - mb) for v, w in zip(a, b)) / denominator if denominator else None


def comparison(baseline, expert):
    if not baseline or not expert or baseline["run_status"] != "OPTIMAL" or expert["run_status"] != "OPTIMAL":
        return None
    b, e = baseline["solver_result"], expert["solver_result"]
    outcome = "win" if e["search_nodes"] < b["search_nodes"] else "tie" if e["search_nodes"] == b["search_nodes"] else "loss"
    positive = b["search_nodes"] > 0
    return dict(outcome=outcome, reduction=100 * (b["search_nodes"] - e["search_nodes"]) / b["search_nodes"] if positive else None,
                ratio=e["search_nodes"] / b["search_nodes"] if positive else None,
                runtime=e["elapsed_ms"] / b["elapsed_ms"] if positive and b["elapsed_ms"] > 0 and e["elapsed_ms"] > 0 else None)


def generate_report(rows, features, manifest, records):
    """Deterministic analysis of complete, validated saved attempts only."""
    if len(records) != PLANNED:
        raise ValueError("cannot analyze an incomplete campaign")
    by = {(r["instance_id"], r["policy"]): r for r in records}
    issues = correctness(rows, records)
    invalid = {ident for ident, _ in issues}
    groups = {row["instance_id"]: [by[row["instance_id"], p] for p in POLICIES] for row in rows}
    all_opt = [r for r in rows if all(v["run_status"] == "OPTIMAL" for v in groups[r["instance_id"]])]
    any_opt = [r for r in rows if any(v["run_status"] == "OPTIMAL" for v in groups[r["instance_id"]])]
    comparable = [r for r in all_opt if r["instance_id"] not in invalid]
    roots = [r for r in comparable if all(v["solver_result"]["search_nodes"] == 0 for v in groups[r["instance_id"]])]
    active = [r for r in comparable if by[r["instance_id"], "baseline"]["solver_result"]["search_nodes"] > 0]
    def pair(row, policy):
        return None if row["instance_id"] in invalid else comparison(by[row["instance_id"], "baseline"], by[row["instance_id"], policy])
    def median(values):
        values = [v for v in values if v is not None]
        return statistics.median(values) if values else None
    def geometric(values):
        values = [v for v in values if v is not None and v > 0]
        return statistics.geometric_mean(values) if values else None
    def fmt(value):
        return "N/A" if value is None else f"{value:.6g}" if isinstance(value, float) else str(value)
    def quantified(value, values):
        return f"{fmt(value)} (n={len(values)})"
    def raw(row, policy, label=None):
        return f"[{label or row['instance_id']}](runs/{row['instance_id']}__{policy}.json)"
    def summary(subset, policy):
        pairs = [pair(r, policy) for r in subset]
        pairs = [p for p in pairs if p is not None]
        counts = Counter(p["outcome"] for p in pairs)
        reduction = [p["reduction"] for p in pairs if p["reduction"] is not None]
        ratios = [p["ratio"] for p in pairs if p["ratio"] is not None and p["ratio"] > 0]
        times = [p["runtime"] for p in pairs if p["runtime"] is not None]
        return [len(pairs), counts["win"], counts["tie"], counts["loss"], quantified(median(reduction), reduction),
                quantified(geometric(ratios), ratios), quantified(median(times), times)]
    joined = []
    root_ids = {r["instance_id"] for r in roots}
    active_ids = {r["instance_id"] for r in active}
    all_ids = {r["instance_id"] for r in comparable}
    for row in rows:
        ident = row["instance_id"]
        value = {k: row[k] for k in IDENTITY_COLUMNS}
        value.update(features[ident])
        value.update(all_three_optimal=ident in all_ids, all_three_root_proof=ident in root_ids,
                     active_comparison=ident in active_ids, critical_correctness_error=ident in invalid)
        for policy in POLICIES:
            record = by[ident, policy]
            value[policy + "_status"] = record["run_status"]
            for key in ["objective", *COUNTERS, "elapsed_ms"]:
                value[policy + "_" + key] = (record["solver_result"] or {}).get(key)
            value[policy + "_wall_elapsed_ms"] = record["wall_elapsed_ms"]
        for policy in ("tsb", "mlsb"):
            p = pair(row, policy)
            value[policy + "_pair_matched"] = p is not None
            for column, key in [("node_outcome", "outcome"), ("node_reduction_pct", "reduction"),
                                ("node_ratio", "ratio"), ("runtime_multiplier", "runtime")]:
                value[policy + "_" + column] = p[key] if p else None
            value[policy + "_central_reduction_pct"] = p["reduction"] if p and ident in active_ids else None
        joined.append(value)
    atomic_write(OUT / "analysis_joined.csv", csv_bytes(list(joined[0]), joined))
    lines = []
    def text(value=""):
        lines.extend([value, ""])
    def section(title):
        text("## " + title)
    def table(headers, values):
        lines.append("| " + " | ".join(headers) + " |")
        lines.append("| " + " | ".join("---" for _ in headers) + " |")
        for values_row in values:
            lines.append("| " + " | ".join(fmt(v).replace("|", "\\|").replace("\n", " ") for v in values_row) + " |")
        lines.append("")
    def correlations(subset):
        y = [pair(r, "mlsb")["reduction"] for r in subset]
        return {f: spearman([features[r["instance_id"]][f] for r in subset], y) for f in FEATURES}
    text("# SSP graph campaign v2 — actual saved results")
    if issues:
        text("**CRITICAL CORRECTNESS FAILURE: this campaign cannot be described as valid. Conflicting cases are excluded from comparative analysis below.**")
    section("Provenance and validation")
    identity = manifest["identity"]
    text(f"Fixed selection: {len(rows)} unique train-only inputs, 40 per family; {len(records)}/{PLANNED} attempts saved. "
         "The sample is systematic structural diversity, not a random sample or a validation/test split. "
         "It was frozen before v2 outcomes; neither selection nor solver scores were changed during this experiment.")
    text(f"Pinned upstream commit: {identity['source_commit']}. Internal limit: {TIME_LIMIT}s; watchdog: {WATCHDOG}s; "
         "node limit: 0. All processes ran sequentially, baseline then TSB then MLSB for each instance. "
         "No v1 or smoke measurements were imported. One attempt per pair means no timing confidence intervals or timing-reproducibility claims.")
    table(["Provenance", "Value"], [["Selection SHA-256", SELECTION_SHA], ["Catalog SHA-256", CATALOG_SHA],
          ["Executable", identity["executable_path"]], ["Executable SHA-256", identity["hashes"][identity["executable_path"]]],
          ["OS", identity["environment"]["platform"]], ["Python", identity["environment"]["python"]],
          ["Compiler", identity["environment"]["compiler"]], ["CPU description", identity["environment"]["cpu"]],
          ["v1 exclusion verified against available selection", identity["v1_selection_available"]],
          ["Manifest identity SHA-256", manifest["identity_sha256"]]])
    text("Input checks verified Appendix A bytes and order, catalog identities, train-only uniqueness, canonical parsing/hashes, "
         "size quotas and all five rounded appendix features. Existing canonical audit was used. Manifest checks pin script, helpers, "
         "selection, graph features, catalog, lock, solver and C++ sources. Accepted outputs were checked for requested instance/policy, "
         "nonnegative integer metrics, finite times, valid full permutations and exit/status pairing. No objective was recalculated or altered.")
    text("The exact PI-style solver is unchanged: KTNS after free initial loading; greedy append plus limited relocation initial incumbent; "
         "insertion branching at every position; max(KTNS(partial), distinct-tools minus capacity) bound. "
         "Baseline uses maximum job tool count, TSB its existing multiway log-space tree model, and MLSB its existing K=3 two-level tuple. "
         "Graph properties are observational only. This baseline is not the complete published C-B&B solver; published runtimes are not used here.")
    text(f"Critical objective-consistency errors: {len(issues)}. Each certified optimum was compared across policies, and every available incumbent "
         "was checked against any certified optimum. No agreement is inferred merely from equal time-limited incumbents.")
    for ident, error in issues:
        row = next(r for r in rows if r["instance_id"] == ident)
        text(f"**{ident}: {error}.** " + ", ".join(raw(row, p, p) for p in POLICIES))
    failures = [v for v in records if v["run_status"] in ("WATCHDOG_KILLED", "RUN_ERROR", "NODE_LIMIT")]
    text(f"Watchdogs/errors/unexpected NODE_LIMIT records: {len(failures)}. NODE_LIMIT is anomalous with unlimited requested nodes.")
    for value in failures:
        text(f"- {raw(value, value['policy'])} ({value['policy']}): {value['run_status']}; {value['error'] or 'unexpected node-limit status'}")
    section("Solving ability")
    table(["Scope", "Policy", *STATUSES, "Zero-node OPTIMAL"], [
        [scope, p, *[sum(v["run_status"] == s for v in records if v["policy"] == p and (scope == "Overall" or v["family"] == scope)) for s in STATUSES],
         sum(v["run_status"] == "OPTIMAL" and v["solver_result"]["search_nodes"] == 0 for v in records if v["policy"] == p and (scope == "Overall" or v["family"] == scope))]
        for scope in ("Overall", *FAMILIES) for p in POLICIES])
    text(f"All three reported OPTIMAL: {len(all_opt)}/{len(rows)}; at least one reported OPTIMAL: {len(any_opt)}/{len(rows)}. "
         f"Consistent all-three-optimal cases available for analysis: {len(comparable)}; all-three zero-node root proofs: {len(roots)}; "
         f"nontrivial active comparisons: {len(active)}. Complete campaign means all attempts exist, not that all inputs were solved.")
    table(["Family", "n_jobs", "Instances", "baseline optimal", "tsb optimal", "mlsb optimal", "All-three optimal"], [
        [family, n, sum(r["family"] == family and int(r["n_jobs"]) == n for r in rows),
         *[sum(v["family"] == family and v["n_jobs"] == n and v["policy"] == p and v["run_status"] == "OPTIMAL" for v in records) for p in POLICIES],
         sum(r["family"] == family and int(r["n_jobs"]) == n for r in all_opt)]
        for family in FAMILIES for n in sorted(QUOTAS[family])])
    section("Fair completed-tree comparisons")
    text("Pairwise population: both baseline and that expert must be OPTIMAL. Central graph population: all three OPTIMAL, "
         "and positive baseline DFS nodes for nontrivial comparisons. These populations are reported separately. "
         "For positive baseline nodes, reduction%=100*(baseline-expert)/baseline and ratio=expert/baseline. Root-zero pairs count as ties "
         "but have N/A percentages and ratios; a positive expert versus zero baseline would be a loss with N/A ratios. "
         "Runtime multipliers use positive solver elapsed times in the positive-baseline subset. Geometric means exclude nonpositive ratios. "
         "Each statistic states its sample count. Time-limited observed nodes never receive completed-tree win/loss labels.")
    headers = ["Population", "Scope", "Expert", "Matched", "Wins", "Ties", "Losses", "Median reduction %", "GM positive node ratio", "Median runtime multiplier"]
    table(headers, [[population, scope, p, *summary([r for r in subset if scope == "Overall" or r["family"] == scope], p)]
                    for population, subset in [("Pairwise optimal", rows), ("All-three optimal", comparable)]
                    for scope in ("Overall", *FAMILIES) for p in ("tsb", "mlsb")])
    section("Cost, benefit and incomplete-comparison incumbents")
    table(["Policy", "Available runs", "Total probes", "Median probes/run", "Defined probes/node n", "Median probes/node", "Observed DFS nodes (descriptive)"], [
        [p, len(valid), sum(v["expert_probe_nodes"] for v in valid), median([v["expert_probe_nodes"] for v in valid]),
         sum(v["search_nodes"] > 0 for v in valid), median([v["expert_probe_nodes"] / v["search_nodes"] for v in valid if v["search_nodes"] > 0]),
         sum(v["search_nodes"] for v in valid)]
        for p in POLICIES for valid in [[v["solver_result"] for v in records if v["policy"] == p and v["solver_result"]]]])
    text("Per-run probes and wall/solver times are in the full tables and analysis_joined.csv. Probes are temporary bound evaluations, "
         "not DFS nodes; probes/node is N/A when nodes are zero/unavailable. Observed node totals include censored searches and are descriptive only. "
         "Median runtime multipliers above one show where probe/selection overhead outweighed any completed-node savings; this is not a profiling study.")
    incumbent_rows = []
    for p in ("tsb", "mlsb"):
        counts = Counter()
        for row in rows:
            b, e = by[row["instance_id"], "baseline"], by[row["instance_id"], p]
            if b["run_status"] == e["run_status"] == "OPTIMAL":
                continue
            if not b["solver_result"] or not e["solver_result"]:
                counts["unavailable"] += 1
            else:
                x, y = b["solver_result"]["objective"], e["solver_result"]["objective"]
                counts["better" if y < x else "equal" if y == x else "worse"] += 1
        incumbent_rows.append([p, *[counts[k] for k in ("better", "equal", "worse", "unavailable")]])
    table(["Expert", "Better incumbent", "Equal incumbent", "Worse incumbent", "Unavailable (not both optimal)"], incumbent_rows)
    text("These are incumbent-quality comparisons only. Smaller feasible upper bounds are better; equality with a known optimum does not give "
         "a timed-out run an optimality certificate. Different solved subsets make unpaired runtime summaries non-comparable.")
    section("Graph-property comparisons")
    wins = [r for r in active if pair(r, "mlsb")["outcome"] == "win"]
    losses = [r for r in active if pair(r, "mlsb")["outcome"] == "loss"]
    ties = len(active) - len(wins) - len(losses)
    text(f"Strict central subset: {len(active)} nontrivial all-three-optimal cases; MLSB wins {len(wins)}, losses {len(losses)}, ties {ties}. "
         "No timeout, root-zero denominator, or pairwise-only completion enters these correlations or win/loss feature medians.")
    corr = correlations(active)
    table(["Feature", "MLSB-win median", "Win n", "MLSB-loss median", "Loss n", "Spearman rho vs reduction", "Correlation n"], [
        [f, median([features[r["instance_id"]][f] for r in wins]), len(wins), median([features[r["instance_id"]][f] for r in losses]),
         len(losses), corr[f], len(active)] for f in FEATURES])
    text("Spearman coefficients use standard-library average ranks for ties and Pearson correlation of those ranks. N/A means fewer than five "
         "observations or a constant feature/response. No p-values, significance, confidence interval, causality, or scoring improvement is inferred. "
         "Mean forced pair insertions and MST weight/edge are lower-bound relaxations, not KTNS transition costs or added solver bounds. "
         "c/n, c/m, incidence density and job utilization remain separate features. Clustering is the unweighted job-overlap projection.")
    section("Confounding, strata and censoring")
    buckets = defaultdict(list)
    for row in rows:
        buckets[tuple(int(row[k]) for k in ("n_jobs", "n_tools", "capacity"))].append(row)
    strata = [("Family " + f, [r for r in active if r["family"] == f]) for f in FAMILIES]
    strata += [("n/m/c=" + "/".join(map(str, key)), [r for r in members if r["instance_id"] in active_ids]) for key, members in sorted(buckets.items())]
    table(["Control stratum", "Active n", "MLSB wins", "Ties", "Losses", "Median reduction %", "Interpretation"], [
        [name, len(members), *[sum(pair(r, "mlsb")["outcome"] == kind for r in members) for kind in ("win", "tie", "loss")],
         median([pair(r, "mlsb")["reduction"] for r in members]), "exploratory, n>=5" if len(members) >= 5 else "inconclusive: n<5"]
        for name, members in strata])
    for name, members in strata:
        if len(members) < 5:
            continue
        text("### Controlled comparisons: " + name)
        coefficients = correlations(members)
        w = [r for r in members if pair(r, "mlsb")["outcome"] == "win"]
        l = [r for r in members if pair(r, "mlsb")["outcome"] == "loss"]
        table(["Feature", "Win median", "Win n", "Loss median", "Loss n", "Spearman rho", "n"], [
            [f, median([features[r["instance_id"]][f] for r in w]), len(w), median([features[r["instance_id"]][f] for r in l]),
             len(l), coefficients[f], len(members)] for f in FEATURES])
    family_coefficients = {f: correlations([r for r in active if r["family"] == f]) for f in FAMILIES}
    consistency = []
    for feature in FEATURES:
        values = [family_coefficients[f][feature] for f in FAMILIES if family_coefficients[f][feature] is not None]
        assessment = "insufficient cross-family observations" if len(values) < 2 else "same nonzero sign across assessed families" if all(v > 0 for v in values) or all(v < 0 for v in values) else "mixed/zero signs across assessed families"
        consistency.append([feature, *[family_coefficients[f][feature] for f in FAMILIES], len(values), assessment])
    table(["Feature", *FAMILIES, "Defined families", "Descriptive cross-family check"], consistency)
    text("Same-sign correlations are only descriptive persistence among eligible families, not independent validation. Missing families and small "
         "dimension buckets cannot support a persistence claim. Even fixed dimensions do not remove other confounding. "
         "The all-three-optimal restriction censors harder cases; the distributions below expose how its composition differs from the selected sample.")
    def quantile(values, fraction):
        if not values:
            return None
        ordered = sorted(values)
        pos = (len(ordered) - 1) * fraction
        low, high = math.floor(pos), math.ceil(pos)
        return ordered[low] + (ordered[high] - ordered[low]) * (pos - low)
    distribution = []
    for name, members in [("All selected", rows), ("Consistent all-three optimal", comparable), ("All-three zero-node roots", roots), ("Active comparisons", active)]:
        for feature in FEATURES:
            values = [features[r["instance_id"]][feature] for r in members]
            distribution.append([name, feature, len(values), *[quantile(values, q) for q in (0, .25, .5, .75, 1)]])
    table(["Population", "Feature", "n", "Min", "Q1", "Median", "Q3", "Max"], distribution)
    section("All raw results")
    text("Every policy cell links to the preserved wrapper. OPTIMAL objectives are solver-certified; TIME_LIMIT/NODE_LIMIT objectives are "
         "feasible incumbents only. Failed/watchdog metrics are N/A, never invented zeros. Times are milliseconds with no limit clipping.")
    for family in FAMILIES:
        text("### " + family)
        table(["instance_id", "n/m/c", "policy / raw JSON", "status", "incumbent/optimum", "DFS nodes", "expert probes", "solver elapsed_ms", "wall elapsed_ms"], [
            [v["instance_id"], f"{v['n_jobs']}/{v['n_tools']}/{v['capacity']}", raw(v, v["policy"], v["policy"]), v["run_status"],
             (v["solver_result"] or {}).get("objective"), (v["solver_result"] or {}).get("search_nodes"),
             (v["solver_result"] or {}).get("expert_probe_nodes"), (v["solver_result"] or {}).get("elapsed_ms"), v["wall_elapsed_ms"]]
            for v in records if v["family"] == family])
    section("Named case studies and conclusion")
    # Select illustrative cases from actual observations, not hypothetical examples.
    chosen = []
    def add(candidates, reason):
        for row in candidates:
            if row["instance_id"] not in {r["instance_id"] for r, _ in chosen}:
                chosen.append((row, reason))
                break
    add(sorted(wins, key=lambda r: pair(r, "mlsb")["reduction"], reverse=True), "Largest strict-subset MLSB reduction")
    add(sorted(losses, key=lambda r: pair(r, "mlsb")["reduction"]), "Largest strict-subset MLSB regression")
    add([r for r in rows if any(v["run_status"] != "OPTIMAL" for v in groups[r["instance_id"]])], "Incomplete/failed comparison: no completed-tree inference")
    for family in FAMILIES:
        add([r for r in active if r["family"] == family], "Nontrivial all-three-optimal case in " + family)
    for row in rows:
        if len(chosen) >= 5:
            break
        add([row], "Additional observed case (no unobserved pattern inferred)")
    for row, reason in chosen:
        ident = row["instance_id"]
        text("### " + ident)
        p = pair(row, "mlsb")
        text(reason + ". " + (f"Matched MLSB reduction {fmt(p['reduction'])}%; ratio {fmt(p['ratio'])}; runtime multiplier {fmt(p['runtime'])}. " if p else "Completed-tree metrics are N/A. ") +
             "Graph values: " + ", ".join(f"{f}={fmt(features[ident][f])}" for f in APPENDIX_FEATURES) + ".")
        table(["Policy / raw JSON", "Status", "Objective", "DFS nodes", "Probes", "elapsed_ms"], [
            [raw(row, v["policy"], v["policy"]), v["run_status"], (v["solver_result"] or {}).get("objective"),
             (v["solver_result"] or {}).get("search_nodes"), (v["solver_result"] or {}).get("expert_probe_nodes"),
             (v["solver_result"] or {}).get("elapsed_ms")] for v in groups[ident]])
    text(f"Observed central MLSB evidence: {len(wins)} wins, {len(losses)} losses and {ties} ties among {len(active)} active cases. "
         "The pairwise table separately includes cases where just baseline and the compared expert completed. "
         "This distinction prevents the graph analysis from comparing different policy-specific survivor subsets.")
    if issues:
        text("Critical correctness conflicts block any favorable expert or graph-scoring conclusion; investigate the named raw outputs before further research.")
    elif len(active) < 5:
        text("Fewer than five active cases make the central graph analysis inconclusive. This campaign does not support a graph-aware scoring claim; further nontrivial completions and separate validation are needed.")
    else:
        strongest = sorted([(abs(v), f, v) for f, v in corr.items() if v is not None], reverse=True)
        if strongest:
            _, feature, coefficient = strongest[0]
            text(f"The largest absolute pooled exploratory coefficient was {feature}: rho={fmt(coefficient)} (n={len(active)}). "
                 "The family and fixed-dimension tables show whether that association persists or is unassessable after controls; "
                 "the pooled coefficient alone does not establish a mechanism or improvement from adding that feature to scoring.")
        text("These results can motivate a separately specified graph-aware expert investigation only as a hypothesis, not demonstrate its benefit. "
             "Review regressions, family-specific sign differences, small strata, root-proof composition and censoring before designing a new score. "
             "Do not choose a universal teacher from completed MLSB runs alone: solved fraction, incomplete-run incumbent quality and probe cost remain relevant. "
             "Any future score requires fresh validation beyond this train-only systematic sample. No model was trained and no solver changes or labels were produced here.")
    section("Reproduction")
    text("Exact preparation/execution/recovery instructions are in [RUN_ME.md](RUN_ME.md). The verified commands, in order, follow:")
    instructions = (OUT / "RUN_ME.md").read_text(encoding="utf-8")
    block = re.search(r"```(?:powershell|sh)\n.*?```", instructions, re.S)
    text(block.group(0) if block else instructions)
    text("Outputs: [selection.csv](selection.csv), [graph_features.csv](graph_features.csv), [manifest.json](manifest.json), "
         "[runs.csv](runs.csv), [analysis_joined.csv](analysis_joined.csv), [REPORT.md](REPORT.md), and runs/<instance_id>__<policy>.json. "
         "Repeat run after interruption to skip previously attempted outcomes, including errors/timeouts. Report reads saved data only; "
         "it does not run solvers and refuses incomplete campaigns. Preparation and identities remain unchanged on restart. "
         "This report is deterministic from the saved preparation assets and wrappers; no generation timestamp or random analysis is added.")
    atomic_write(OUT / "REPORT.md", ("\n".join(lines) + "\n").encode("utf-8"))


def report():
    rows, features, manifest = load_prepared()
    records = collect(rows, manifest["identity_sha256"])
    if len(records) != PLANNED:
        raise ValueError(f"report refused: {len(records)}/{PLANNED} attempts saved; exactly {PLANNED - len(records)} remain")
    write_runs_csv(records)
    generate_report(rows, features, manifest, records)
    print(OUT / "REPORT.md")


def parser():
    result = argparse.ArgumentParser(description=__doc__)
    sub = result.add_subparsers(dest="command", required=True)
    for name, description in [("prepare", "Verify the frozen sample and write preparation assets; no solver runs"),
                              ("run", "Execute/resume 360 fixed sequential attempts (120s internal / 240s watchdog)"),
                              ("status", "Validate saved wrappers and list statuses and missing combinations; no solver runs"),
                              ("report", "Analyze saved results only after all 360 attempts exist; no solver runs")]:
        sub.add_parser(name, help=description, description=description)
    return result


def main(argv=None):
    args = parser().parse_args(argv)
    if sys.version_info < (3, 11):
        raise ValueError("Python 3.11+ is required")
    {"prepare": prepare, "run": run, "status": status, "report": report}[args.command]()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Interrupted; saved attempts are preserved. Repeat run to resume.", file=sys.stderr)
        sys.exit(130)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Graph campaign stopped: {error}", file=sys.stderr)
        sys.exit(1)
