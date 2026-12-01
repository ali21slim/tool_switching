"""Bounded, resumable collection of published PE Depth-1 labels."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
import json
import math
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import time
import uuid

import pe_depth1_data as data
from pe_depth1_store import (Budget, Store, writer, report, percentile,
                             COMPLETE, CENSORED, SNAPSHOTS, OPERATIONS, INVOCATIONS)

shared, a1 = data.shared, data.a1
DEFAULT_OUT = data.PE_ROOT / "online/optimized_v1"
DEFAULT_WORKER = data.ROOT / "build/pe-depth1" / ("ssp_pe_depth1.exe" if os.name == "nt" else "ssp_pe_depth1")


def windows_processes():
    import ctypes as ct
    from ctypes import wintypes as win

    class Entry(ct.Structure):
        _fields_ = [("size", win.DWORD), ("usage", win.DWORD), ("pid", win.DWORD),
                    ("heap", ct.c_size_t), ("module", win.DWORD), ("threads", win.DWORD),
                    ("parent", win.DWORD), ("priority", win.LONG), ("flags", win.DWORD),
                    ("name", win.WCHAR * 260)]

    class UnicodeString(ct.Structure):
        _fields_ = [("length", win.USHORT), ("capacity", win.USHORT), ("text", ct.c_void_p)]

    kernel = ct.WinDLL("kernel32", use_last_error=True)
    snapshot = kernel.CreateToolhelp32Snapshot
    snapshot.argtypes, snapshot.restype = (win.DWORD, win.DWORD), win.HANDLE
    first, next_entry = kernel.Process32FirstW, kernel.Process32NextW
    first.argtypes = next_entry.argtypes = (win.HANDLE, ct.POINTER(Entry))
    open_process = kernel.OpenProcess
    open_process.argtypes, open_process.restype = (win.DWORD, win.BOOL, win.DWORD), win.HANDLE
    close = kernel.CloseHandle
    close.argtypes = (win.HANDLE,)
    query = ct.WinDLL("ntdll").NtQueryInformationProcess
    query.argtypes = (win.HANDLE, win.ULONG, ct.c_void_p, win.ULONG, ct.POINTER(win.ULONG))
    query.restype = win.LONG
    handle = snapshot(2, 0)
    if handle == ct.c_void_p(-1).value:
        raise ct.WinError(ct.get_last_error())
    try:
        row = Entry()
        row.size = ct.sizeof(row)
        available = first(handle, ct.byref(row))
        while available:
            cmd = ""
            if row.name.lower().startswith("python") and row.pid != os.getpid():
                process = open_process(0x1000, False, row.pid)
                if process:
                    try:
                        size = win.ULONG()
                        query(process, 60, None, 0, ct.byref(size))
                        if 0 < size.value <= 131072:
                            buffer = ct.create_string_buffer(size.value)
                            if query(process, 60, buffer, size, None) == 0:
                                value = UnicodeString.from_buffer(buffer)
                                if value.length:
                                    cmd = ct.wstring_at(value.text, value.length // 2)
                    finally:
                        close(process)
            yield row.pid, row.name, cmd
            available = next_entry(handle, ct.byref(row))
    finally:
        close(handle)


def active_campaigns(timeout, owned=()):
    if os.name == "nt":
        rows = windows_processes()
    else:
        output = subprocess.check_output(["ps", "-eo", "pid=,comm=,args="], timeout=timeout, text=True)
        rows = ((int(parts[0]), parts[1], " ".join(parts[2:])) for line in output.splitlines()
                if len(parts := line.split(None, 2)) >= 2)
    pattern = re.compile(r"(?:run_(?:pi_|pe_|branching_|graph_|initializer_|mlsb_|paper_pi_)|pi_depth1_)"
                         r"[^\s\"']*\.py", re.I)
    conflicts = []
    for pid, name, cmd in rows:
        if pid in owned or pid == os.getpid():
            continue
        if name.lower().startswith("ssp_"):
            conflicts.append(pid)
        elif name.lower().startswith("python") and (script := pattern.search(cmd)):
            args = cmd[script.end():].lstrip("\"' \t")
            if not re.match(r"(?:dry-run|report)(?=\s|$)", args) and not re.search(
                    r"(?:^|\s)--dry-run(?=\s|$)", args):
                conflicts.append(pid)
    return conflicts


def finish(store, operation, events, reason, worker_s, invocation):
    begun = time.monotonic()
    parent = operation["parent"]
    op_id = operation["operation_id"]
    rows = {name: [] for name in (SNAPSHOTS, COMPLETE, CENSORED, OPERATIONS)}
    end = dict(event="end", mode=operation["mode"], operation_id=op_id, worker_s=worker_s,
               invocation_id=invocation, original_instance_id=parent["original_instance_id"],
               reason=reason, terminal=False)
    error_event = next((event for event in events if event["event"] == "error"), None)
    if error_event:
        end["error"] = error_event["error"]
    retry = []
    if operation["mode"] == "collect":
        for event in events:
            if event["event"] == "snapshot":
                snapshot = event["snapshot"]
                data.validate_snapshot(parent, snapshot)
                if len(snapshot["remaining"]) not in operation["request"]["remaining_sizes"]:
                    raise ValueError("Collector emitted an out-of-scope state")
                rows[SNAPSHOTS].append(dict(state_id=data.state_id(parent, snapshot), parent=parent,
                    snapshot=snapshot, r=len(snapshot["remaining"]), trajectory_id=operation["trajectory_id"],
                    invocation_id=operation["invocation_id"], operation_id=op_id,
                    seed=operation["seed"], source_policy="published_PE", objective_convention=data.OBJECTIVE))
            elif event["event"] == "collection":
                end["collection"] = event
                end["terminal"] = event["status"] in {"QUOTA", "PROVEN", "TIME_LIMIT", "NODE_LIMIT"}
                if event["status"] == "ERROR":
                    end["reason"] = "NATIVE_ERROR"
        end["terminal"] |= reason == "PARENT_CONTROLLER_TIMEOUT"
    else:
        started = {event["state_id"] for event in events if event["event"] == "started"}
        vectors = {}
        for event in events:
            if event["event"] == "vector":
                key = event["state_id"]
                if key in vectors or key not in started:
                    raise ValueError("Worker emitted duplicate or unstarted vector")
                vectors[key] = event
        if started - set(operation["state_ids"]):
            raise ValueError("Worker emitted an unrequested vector")
        for key in operation["state_ids"]:
            saved = store.snapshots[key]
            event = vectors.get(key)
            if event is None:
                if key not in started:
                    retry.append(key)
                    continue
                event = dict(status="CENSORED", failure_reason=reason or "MISSING_NATIVE_RESULT")
            record = dict(saved, evaluation_operation_id=op_id, evaluation_invocation_id=operation["invocation_id"],
                          attempt=store.attempts[key] + 1, started=key in started,
                          vector_cap_s=operation["caps"][key],
                          candidate_cap_s=operation["request"]["candidate_seconds"])
            for field, value in event.items():
                if field in {"state_id", "event"}:
                    continue
                if field in record:
                    raise ValueError(f"Native result overwrote provenance {field}")
                record[field] = value
            if record["status"] == "COMPLETE":
                data.validate_vector(record, saved)
                rows[COMPLETE].append(record)
            elif record["status"] == "CENSORED":
                rows[CENSORED].append(record)
                if record["failure_reason"] in {"NATIVE_BATCH_TIME_LIMIT", "VECTOR_CONTROLLER_TIMEOUT"}:
                    retry.append(key)
            else:
                raise ValueError("Invalid native vector status")
    end["validation_s"] = time.monotonic() - begun
    rows[OPERATIONS].append(end)
    store.commit(**rows)
    return len(rows[COMPLETE]) + len(rows[CENSORED]), retry


def worker_directory(store, operation_id):
    return store.directory / "workers" / operation_id


def recover(store, invocation, budget):
    for operation in list(store.active.values()):
        budget.check()
        output = worker_directory(store, operation["operation_id"]) / "stdout.jsonl"
        finish(store, operation, shared.read_events(output), "CONTROLLER_INTERRUPTED", None, invocation)


def vector_cap(store, row, config):
    n, r = row["parent"]["n"], row["r"]
    ceiling = config["vector_cap"]
    if str(r) in config["caps"]:
        return config["caps"][str(r)]
    samples = store.calibration[n, r]
    nominal = min(ceiling, .10 * 2 ** min(20, r - 2))
    if any(item["r"] == r and item["parent"]["n"] == n and
           item["failure_reason"] == "VECTOR_TIME_LIMIT" for item in store.records[CENSORED][-64:]):
        return min(ceiling, nominal * 2)
    if len(samples) >= 5:
        return min(ceiling, max(.025, 3 * percentile(samples[-64:], .90)))
    return nominal


def schedule(store, parents, config, budget, args, invocation, workers, memory):
    active = []
    attempted = 0
    retry_counts = Counter()
    pending = defaultdict(deque)
    loaded = set()
    queued_at = {}
    dispatch_s = 0.
    peak = 0
    discovery = deque(parent for parent in parents if parent["original_instance_id"] not in store.collected)

    def queue(rows):
        changed = set()
        for row in rows:
            key = row["state_id"]
            if key in loaded or key in store.finished:
                continue
            loaded.add(key)
            queued_at[key] = budget.clock()
            original = row["parent"]["original_instance_id"]
            pending[original].append(row)
            changed.add(original)
        for original in changed:
            pending[original] = deque(sorted(pending[original], key=lambda row: (row["r"], row["snapshot"]["visit_index"])))

    def launch(parent, mode, request, cap, batches=()):
        nonlocal dispatch_s, peak
        budget.check()
        begin = time.monotonic()
        if a1.sha(data.SOURCE / parent["normalized_path"]) != parent["canonical_sha256"]:
            raise ValueError(f"Instance changed after enrollment {parent['original_instance_id']}")
        op_id = uuid.uuid4().hex
        trajectory = "pe:" + a1.digest(dict(parent=parent["fingerprint"], seed=config["seed"],
                                             policy=data.POLICY, reference=data.REFERENCE))
        operation = dict(event="begin", mode=mode, operation_id=op_id, invocation_id=invocation,
                         parent=parent, original_instance_id=parent["original_instance_id"],
                         trajectory_id=trajectory, seed=config["seed"], request=request, cap_s=cap,
                         snapshot_queue_wait_s=sum(begin - queued_at.pop(row["state_id"]) for row in batches),
                         state_ids=[row["state_id"] for row in batches],
                         caps={state["state_id"]: state["seconds"] for state in request.get("states", [])})
        store.commit(**{OPERATIONS: [operation]})
        try:
            worker = shared.Process([str(args.worker)], worker_directory(store, op_id), request, cap,
                                    "PARENT_CONTROLLER_TIMEOUT" if mode == "collect" else "VECTOR_CONTROLLER_TIMEOUT",
                                    budget, memory)
        except (OSError, shared.BudgetExpired):
            finish(store, operation, [], "PROCESS_START_ERROR", time.monotonic() - begin, invocation)
            raise
        active.append((operation, worker))
        dispatch_s += time.monotonic() - begin
        peak = max(peak, len(active))

    queue(store.snapshots.values())
    reason = "QUEUE_EXHAUSTED"
    next_conflict_check = budget.clock() + 10.
    try:
        while True:
            budget.tick()
            if budget.clock() >= next_conflict_check and budget.clock() < budget.work_deadline:
                conflicts = active_campaigns(min(2., budget.work_deadline - budget.clock()),
                    {worker.child.pid for _, worker in active if worker.child is not None})
                if conflicts:
                    reason = "CONTROLLER_INTERRUPTED"
                    raise RuntimeError(f"Another label campaign or solver became active (PIDs {conflicts})")
                next_conflict_check = budget.clock() + 10.
            for operation, worker in tuple(active):
                outcome = worker.poll()
                if outcome is None:
                    continue
                active.remove((operation, worker))
                cursor = len(store.records[SNAPSHOTS])
                committed, retry = finish(store, operation, outcome.events, outcome.reason, outcome.wall, invocation)
                attempted += committed
                queue(store.records[SNAPSHOTS][cursor:])
                if outcome.reason in {"PROCESS_ERROR", "MEMORY_LIMIT"} or any(
                        event["event"] == "error" or event.get("status") == "ERROR" for event in outcome.events):
                    raise RuntimeError(f"Native worker failed. See {worker.error.parent}")
                if outcome.reason != "GLOBAL_DEADLINE":
                    for state in retry:
                        retry_counts[state] += 1
                        if retry_counts[state] == 1:
                            loaded.remove(state)
                            queue([store.snapshots[state]])
            if budget.clock() >= budget.work_deadline:
                reason = "GLOBAL_DEADLINE"
                break
            reserved = sum(len(operation["state_ids"]) for operation, _ in active)
            allowance = args.batch_size if args.stop_after is None else min(
                args.batch_size, args.stop_after - attempted - reserved)
            if allowance <= 0:
                if not active:
                    reason = "STOP_AFTER"
                    break
            elif len(active) < workers:
                busy = {op["original_instance_id"] for op, _ in active}
                ready = [key for key, rows in pending.items() if rows and key not in busy]
                if ready:
                    key = min(ready, key=lambda k: (pending[k][0]["r"], k))
                    queue_for_parent = pending[key]
                    count = 1 if queue_for_parent[0]["state_id"] in retry_counts else allowance
                    rows = [queue_for_parent.popleft() for _ in range(min(count, len(queue_for_parent)))]
                    if not queue_for_parent:
                        del pending[key]
                    parent = rows[0]["parent"]
                    caps = [vector_cap(store, row, config) for row in rows]
                    request = dict(mode="evaluate", instance=parent["normalized_path"], parity=args.parity,
                        candidate_seconds=config["candidate_cap"], states=[
                            dict(state_id=row["state_id"], snapshot=row["snapshot"], seconds=cap)
                            for row, cap in zip(rows, caps)])
                    launch(parent, "evaluate", request, sum(caps) + .5, rows)
                    continue
                if discovery:
                    parent = discovery.popleft()
                    request = dict(mode="collect", instance=parent["normalized_path"],
                                   remaining_sizes=config["remaining"], per_r=config["per_r"],
                                   node_limit=config["parent_nodes"], search_seconds=config["parent_cap"])
                    launch(parent, "collect", request, config["parent_cap"] + .5)
                    continue
                if not active:
                    if any(key not in store.finished for key in retry_counts):
                        reason = "RETRY_PENDING"
                    break
            time.sleep(.005)
    except (KeyboardInterrupt, shared.BudgetExpired):
        reason = "CONTROLLER_INTERRUPTED" if budget.clock() < budget.work_deadline else "GLOBAL_DEADLINE"
    finally:
        for operation, worker in active:
            worker.stop()
            if not store.poisoned:
                events = shared.read_events(worker.output)
                finish(store, operation, events, reason if reason != "QUEUE_EXHAUSTED" else "CONTROLLER_INTERRUPTED",
                       budget.clock() - worker.begun, invocation)
    return reason, dispatch_s, peak


def sizes(value):
    values = sorted(set(map(int, value.split(","))))
    if not values or values[0] < 2:
        raise argparse.ArgumentTypeError("use comma-separated sizes >= 2")
    return values


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("dry-run", "pilot", "smoke", "run", "resume", "report"))
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--split-file", type=Path, default=data.DEFAULT_SPLIT)
    parser.add_argument("--train-extension", type=Path)
    parser.add_argument("--reserved-manifest", type=Path)
    parser.add_argument("--worker", type=Path, default=DEFAULT_WORKER)
    parser.add_argument("--workers", type=int)
    parser.add_argument("--global-wall-cap", type=float)
    parser.add_argument("--candidate-wall-cap", type=float, default=1.)
    parser.add_argument("--vector-wall-cap", type=float, default=2.)
    parser.add_argument("--parent-wall-cap", type=float, default=1.)
    parser.add_argument("--cap-by-r", action="append", default=[], metavar="R=SECONDS")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--original-sizes", type=sizes, default=[10, 15])
    parser.add_argument("--remaining-sizes", type=sizes, default=[4, 5, 6])
    parser.add_argument("--per-r", type=int, default=4)
    parser.add_argument("--parent-nodes", type=int, default=100_000)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--max-parents", type=int)
    parser.add_argument("--stop-after", type=int)
    parser.add_argument("--parity", action="store_true", help="compare complete vectors against cold candidate replays")
    args = parser.parse_args(argv)
    memory = shared.memory_limit()
    cpu_count = getattr(os, "process_cpu_count", os.cpu_count)() or 1
    max_workers = min(cpu_count, memory // (256 * 1024 ** 2))
    args.workers = args.workers if args.workers is not None else min(2, max_workers)
    if (not 1 <= args.workers <= max_workers or any(value < 1 for value in (args.per_r, args.parent_nodes, args.batch_size))
            or any(value is not None and value < 1 for value in (args.stop_after, args.max_parents))):
        parser.error("invalid worker count or nonpositive work limit")
    args.memory = memory // args.workers
    args.caps = {}
    for item in args.cap_by_r:
        try:
            r, cap = item.split("=")
            args.caps[str(int(r))] = float(cap)
        except ValueError:
            parser.error("use --cap-by-r R=SECONDS")
    if args.mode in {"pilot", "smoke"}:
        args.global_wall_cap = 20. if args.global_wall_cap is None else args.global_wall_cap
        args.stop_after = 8 if args.stop_after is None else args.stop_after
        args.max_parents = 4 if args.max_parents is None else args.max_parents
        if args.global_wall_cap > 60 or args.stop_after > 100 or args.max_parents > 30:
            parser.error("pilot/smoke limits are 60 seconds, 100 vectors and 30 originals")
    if args.mode == "run" and args.global_wall_cap is None:
        parser.error("run requires an explicit --global-wall-cap")
    for cap in [args.candidate_wall_cap, args.vector_wall_cap, args.parent_wall_cap,
                *args.caps.values(), *([] if args.global_wall_cap is None else [args.global_wall_cap])]:
        if not math.isfinite(cap) or cap <= 0:
            parser.error("wall limits must be positive and finite")
    if not all(int(r) in args.remaining_sizes and cap <= args.vector_wall_cap for r, cap in args.caps.items()):
        parser.error("per-r cap must apply to a requested size and fit within --vector-wall-cap")
    args.output_dir = args.output_dir.resolve()
    if data.PE_ROOT.resolve() not in args.output_dir.parents:
        parser.error(f"output directory must be inside {data.PE_ROOT}")
    return args


def initial_manifest(args, check):
    parents, evidence = data.parent_catalog(args.split_file.resolve(), args.train_extension,
                                            args.reserved_manifest, check)
    groups = defaultdict(list)
    rng = random.Random(args.seed)
    for parent in parents:
        if parent["n"] in args.original_sizes and parent["n"] >= min(args.remaining_sizes):
            groups[parent["n"]].append(parent)
    for group in groups.values():
        rng.shuffle(group)
    selected = []
    for index in range(max(map(len, groups.values()), default=0)):
        selected.extend(group[index] for group in groups.values() if index < len(group))
    optional_defaults = ((args.train_extension, data.DEFAULT_EXTENSION),
                         (args.reserved_manifest, data.DEFAULT_RESERVED))
    absent = [str(path.resolve()) for explicit, path in optional_defaults
              if explicit is None and not path.is_file()]
    return dict(parents=selected[:args.max_parents], inputs=evidence, absent_optional_inputs=absent,
        config=dict(seed=args.seed, original_sizes=args.original_sizes, remaining=args.remaining_sizes,
                    caps=args.caps, vector_cap=args.vector_wall_cap, candidate_cap=args.candidate_wall_cap,
                    parent_cap=args.parent_wall_cap, parent_nodes=args.parent_nodes, per_r=args.per_r,
                    policy=data.POLICY, schema_sha256=data.SCHEMA["sha256"]))


def selection_options(args):
    paths = dict(split_file=args.split_file, train_extension=args.train_extension,
                 reserved_manifest=args.reserved_manifest)
    settings = {key: str(path.resolve()) if path else None for key, path in paths.items()}
    for key in ("seed", "original_sizes", "remaining_sizes", "caps", "vector_wall_cap",
                "candidate_wall_cap", "parent_wall_cap", "parent_nodes", "per_r", "max_parents"):
        settings[key] = getattr(args, key)
    return settings


def main(argv=None):
    began = time.monotonic()
    args = parse(argv)
    out = args.output_dir
    manifest_file = out / "parent_manifest.json"
    budget_file = out / "budget.json"
    startup_file = out / "startup.json"
    if args.mode == "dry-run":
        manifest = initial_manifest(args, lambda: None)
        print(json.dumps(dict(eligible=len(manifest["parents"]), config=manifest["config"],
                              originals=dict(Counter(p["n"] for p in manifest["parents"]))), indent=2))
        return 0
    if args.mode == "report":
        if not budget_file.is_file():
            raise ValueError("No saved campaign")
        with writer(out / ".writer.lock"):
            store = Store(out)
            history = store.records[INVOCATIONS]
            state = "RECOVERY_PENDING" if store.active else history[-1]["reason"] if history else "REPORT"
            print(json.dumps(report(store, a1.read(budget_file), state)))
        return 0
    if not args.worker.is_file():
        raise ValueError(f"Build ssp_pe_depth1 in Release mode and pass --worker: {args.worker}")
    args.worker = args.worker.resolve()
    with writer(data.PE_ROOT / ".campaign.lock"), writer(out / ".writer.lock"):
        resuming = args.mode == "resume"
        if not resuming and any(path.exists() for path in (manifest_file, budget_file, startup_file)):
            raise ValueError("Output already contains a campaign. Use resume or a new output directory.")
        if resuming and not budget_file.exists():
            raise ValueError("No saved campaign")
        budget = Budget(budget_file, args.global_wall_cap, began=began)
        if budget.deadline <= budget.start:
            raise ValueError("The saved campaign wall budget is exhausted. Use report to read committed results.")
        with budget:
            if not startup_file.exists():
                if resuming:
                    raise ValueError("Campaign stopped before saving its selection options")
                shared.durable_save(startup_file, selection_options(args))
            conflicts = active_campaigns(min(2., max(.01, budget.work_deadline - budget.clock())))
            if conflicts:
                raise ValueError(f"Another label campaign or solver is active (PIDs {conflicts})")
            budget.check()
            binary_hash = a1.sha(args.worker)
            if manifest_file.exists():
                manifest = a1.read(manifest_file)
                if manifest["worker_sha256"] != binary_hash or manifest["config"]["schema_sha256"] != data.SCHEMA["sha256"]:
                    raise ValueError("Worker or feature schema changed since the original run")
                for path, digest in manifest["inputs"].items():
                    budget.check()
                    if a1.sha(Path(path)) != digest:
                        raise ValueError(f"Frozen campaign input changed {path}")
                for path in manifest.get("absent_optional_inputs", ()):
                    if Path(path).is_file():
                        raise ValueError(f"An optional eligibility input appeared since enrollment: {path}")
            else:
                selection = a1.read(startup_file)
                for key in ("split_file", "train_extension", "reserved_manifest"):
                    if selection[key] is not None:
                        selection[key] = Path(selection[key])
                manifest = initial_manifest(argparse.Namespace(**selection), budget.check)
                if not manifest["parents"]:
                    raise ValueError("No eligible originals match the requested sizes")
                manifest["worker_sha256"] = binary_hash
                shared.durable_save(manifest_file, manifest)
            shared.durable_save(out / "feature_schema.json", data.SCHEMA)
            store = Store(out, recover=True, check=budget.check)
            invocation = uuid.uuid4().hex
            recover(store, invocation, budget)
            setup_s = budget.clock() - budget.start
            reason, dispatch_s, peak = schedule(store, manifest["parents"], manifest["config"], budget, args,
                                                  invocation, args.workers, args.memory)
            budget.tick()
            store.commit(**{INVOCATIONS: [dict(invocation_id=invocation, command=sys.argv, reason=reason,
                workers=args.workers, peak_worker_slots=peak, setup_wall_s=setup_s, dispatch_wall_s=dispatch_s,
                archive_commit_wall_s=store.commit_s)]})
            started_report = time.monotonic()
            summary = report(store, {"charged_s": budget.base + started_report - budget.start}, reason, budget.tick)
            shared.durable_save(out / "last_timing.json", dict(invocation_id=invocation, command=sys.argv,
                workers=args.workers, commit_wall_s=store.commit_s, report_wall_s=time.monotonic() - started_report))
            print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, RuntimeError, shared.BudgetExpired, subprocess.SubprocessError) as error:
        print(f"PE Depth-1: {error or 'global wall deadline reached'}", file=sys.stderr)
        sys.exit(2)
