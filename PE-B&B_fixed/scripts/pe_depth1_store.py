"""Transactional PE archive and cumulative wall budget."""
from __future__ import annotations

from collections import Counter, defaultdict
from contextlib import contextmanager
import json
import os
import signal
import threading
import time
import uuid

from pe_depth1_data import shared, a1

COMPLETE, CENSORED, SNAPSHOTS, OPERATIONS = (
    "completed_labels.jsonl", "censored_labels.jsonl", "snapshots.jsonl", "operations.jsonl")
INVOCATIONS = "invocations.jsonl"
STREAMS = (COMPLETE, CENSORED, SNAPSHOTS, OPERATIONS, INVOCATIONS)
RETRY = {"CONTROLLER_INTERRUPTED", "GLOBAL_DEADLINE", "PROCESS_START_ERROR",
         "NATIVE_BATCH_TIME_LIMIT", "VECTOR_CONTROLLER_TIMEOUT"}


@contextmanager
def writer(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        stream.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


class Store:
    """One atomic offset ledger commits all affected append-only streams."""

    ledger = "label_commit.json"
    streams = STREAMS

    def __init__(self, directory, *, recover=False, check=lambda: None):
        self.directory = directory
        self.path = directory / self.ledger
        if not self.path.exists():
            if not recover or any((directory / name).exists() for name in self.streams):
                raise ValueError("Missing label commit ledger")
            shared.durable_save(self.path, dict.fromkeys(self.streams, 0))
        self.offsets = a1.read(self.path)
        if self.offsets.keys() != set(self.streams):
            raise ValueError("Unexpected commit ledger streams")
        self.poisoned = False
        self.commit_s = 0.
        self.serialization_s = 0.
        self.records = {}
        for name in self.streams:
            rows = self.records[name] = []
            for index, row in enumerate(shared.committed(directory, name, ledger=self.ledger)):
                if index % 256 == 0:
                    check()
                rows.append(row)
            path = directory / name
            if recover:
                with path.open("a+b") as stream:
                    if stream.tell() != self.offsets[name]:
                        stream.truncate(self.offsets[name])
                        stream.flush()
                        os.fsync(stream.fileno())
        self.snapshots = {}
        self.finished = set()
        self.complete_keys = set()
        self.attempts = Counter()
        self.active = {}
        self.collected = set()
        self.calibration = defaultdict(list)
        for name in self.streams:
            for index, row in enumerate(self.records[name]):
                if index % 256 == 0:
                    check()
                self.index(name, row)

    def index(self, name, row):
        if name == SNAPSHOTS:
            self.snapshots.setdefault(row["state_id"], row)
        elif name == OPERATIONS:
            if row["event"] == "begin":
                self.active[row["operation_id"]] = row
            else:
                self.active.pop(row["operation_id"])
                if row["mode"] == "collect" and row["terminal"]:
                    self.collected.add(row["original_instance_id"])
        elif name == COMPLETE:
            if row["state_id"] in self.complete_keys:
                raise ValueError("Duplicate committed complete vector")
            self.complete_keys.add(row["state_id"])
            self.finished.add(row["state_id"])
            self.calibration[row["parent"]["n"], row["r"]].append(row["worker_vector_wall_s"])
            self.attempts[row["state_id"]] += 1
        elif name == CENSORED:
            if row["failure_reason"] not in RETRY:
                self.finished.add(row["state_id"])
            self.attempts[row["state_id"]] += 1

    def commit(self, **records):
        if self.poisoned:
            raise RuntimeError("Previous commit failed. Resume from the durable ledger.")
        complete = [item["state_id"] for item in records.get(COMPLETE, ())]
        if self.complete_keys.intersection(complete) or len(set(complete)) != len(complete):
            raise ValueError("Duplicate complete vector in archive transaction")
        start = time.monotonic()
        offsets = self.offsets.copy()
        self.poisoned = True
        for name, rows in records.items():
            if not rows:
                continue
            with (self.directory / name).open("ab") as stream:
                if stream.tell() != offsets[name]:
                    raise ValueError("Archive changed outside its writer lock")
                for row in rows:
                    serialize = time.monotonic()
                    encoded = (json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n").encode()
                    self.serialization_s += time.monotonic() - serialize
                    stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
                offsets[name] = stream.tell()
        shared.durable_save(self.path, offsets)
        self.offsets = offsets
        for name, rows in records.items():
            self.records[name].extend(rows)
            for row in rows:
                self.index(name, row)
        self.commit_s += time.monotonic() - start
        self.poisoned = False


class Budget:
    """A renewable prepaid wall-time lease survives process termination."""

    def __init__(self, path, limit, *, began=None, reserve=None, extend=False, per_invocation=False):
        self.path = path
        self.clock = time.monotonic
        self.start = self.clock() if began is None else began
        previous = a1.read(path) if path.exists() else {"limit_s": limit, "charged_s": 0.}
        if limit is not None:
            shared.wall_seconds(limit)
        self.limit = shared.wall_seconds(previous["limit_s"])
        self.base = shared.wall_seconds(previous["charged_s"])
        if self.base > self.limit:
            raise ValueError("Charged time exceeds the saved wall budget")
        if per_invocation:
            if limit is None:
                raise ValueError("An invocation wall budget is required")
            self.limit = shared.wall_seconds(self.base + limit)
        elif extend and limit is not None and limit > self.limit:
            self.limit = limit
        if not per_invocation and limit is not None and limit != self.limit:
            raise ValueError("Resume must keep the original global wall budget")
        self.deadline = shared.wall_seconds(self.start + max(0., self.limit - self.base))
        reserve = min(3., (self.deadline - self.start) / 5) if reserve is None else reserve
        self.reserve = shared.wall_seconds(reserve)
        self.work_deadline = max(self.start, self.deadline - reserve)
        self.processes = set()
        self.finished = threading.Event()
        self.lease = self.start

    def save(self, until, active):
        shared.durable_save(self.path, dict(limit_s=self.limit,
            charged_s=min(self.limit, self.base + max(0., until - self.start)), active=active))

    def tick(self):
        now = self.clock()
        if self.lease != self.deadline and self.lease - now < 10.5:
            lease = min(self.deadline, now + 12.)
            self.save(lease, True)
            self.lease = lease

    def check(self):
        self.tick()
        if self.clock() >= self.work_deadline:
            raise shared.BudgetExpired

    def prepare_shutdown(self):
        """Keep the prepaid watchdog lease open for final commits and reporting."""
        until = min(self.deadline, self.clock() + self.reserve)
        if until > self.lease:
            self.save(until, True)
            self.lease = until

    def track(self, process):
        self.processes.add(process)

    def untrack(self, process):
        self.processes.discard(process)

    def __enter__(self):
        self.tick()

        def watchdog():
            while not self.finished.wait(.05):
                if self.clock() < self.lease:
                    continue
                for worker in tuple(self.processes):
                    child = worker.child
                    if child is None:
                        continue
                    try:
                        if os.name != "nt":
                            os.killpg(child.pid, signal.SIGKILL)
                        elif worker.job is None:
                            child.kill()
                        # Windows closes the kill-on-close job on controller exit.
                    except OSError:
                        pass
                os._exit(124)

        self.watchdog = threading.Thread(target=watchdog, daemon=True)
        self.watchdog.start()
        return self

    def __exit__(self, *_):
        try:
            for process in tuple(self.processes):
                process.stop()
            self.save(self.clock(), False)
        finally:
            self.finished.set()
            self.watchdog.join()


def percentile(samples, fraction):
    values = sorted(samples)
    pos = (len(values) - 1) * fraction
    left = int(pos)
    return values[left] + (pos - left) * (values[min(len(values) - 1, left + 1)] - values[left])


def report(store, budget, reason, tick=lambda: None):
    report_start = time.monotonic()
    vectors = store.records[COMPLETE] + store.records[CENSORED]
    grouped = defaultdict(list)
    for index, row in enumerate(vectors):
        if index % 256 == 0:
            tick()
        grouped[row["parent"]["n"], row["r"]].append(row)
    operations = [row for row in store.records[OPERATIONS] if row["event"] == "end"]
    begins = [row for row in store.records[OPERATIONS] if row["event"] == "begin"]
    invocations = store.records[INVOCATIONS]
    charged = budget["charged_s"]
    summary = dict(status=reason, snapshots=len(store.snapshots), snapshot_observations=len(store.records[SNAPSHOTS]),
        pending=sum(key not in store.finished for key in store.snapshots),
        attempted=len(vectors), completed=len(store.records[COMPLETE]), censored=len(store.records[CENSORED]),
        in_flight_operations=len(store.active), charged_wall_s=charged,
        complete_vectors_per_charged_hour=len(store.records[COMPLETE]) * 3600 / charged if charged else 0,
        censor_reasons=dict(Counter(row["failure_reason"] for row in store.records[CENSORED])),
        overhead=dict(worker_wall_s=sum(row["worker_s"] or 0 for row in operations),
                      collection_search_wall_s=sum(row.get("collection", {}).get("search_wall_s", 0) for row in operations),
                      snapshot_s=sum(row.get("collection", {}).get("snapshot_s", 0) for row in operations),
                      collection_serialize_s=sum(row.get("collection", {}).get("serialize_s", 0) for row in operations),
                      validation_s=sum(row.get("validation_s", 0) for row in operations),
                      snapshot_queue_wait_s=sum(row.get("snapshot_queue_wait_s", 0) for row in begins),
                      archive_commit_wall_s=sum(row["archive_commit_wall_s"] for row in invocations),
                      controller_setup_wall_s=sum(row["setup_wall_s"] for row in invocations),
                      controller_dispatch_wall_s=sum(row["dispatch_wall_s"] for row in invocations)),
        peak_worker_slots=max((row["peak_worker_slots"] for row in invocations), default=0),
        calibration=[])
    for key in ("native_search_cpu_s", "native_search_wall_s", "native_vector_wall_s", "feature_s", "worker_vector_wall_s"):
        summary["overhead"][key] = sum(row.get(key, 0) for row in vectors)
    parity = [row for row in store.records[COMPLETE] if "naive_wall_s" in row]
    summary["parity_unfinished"] = dict(Counter(row["parity_status"] for row in store.records[COMPLETE]
                                               if "parity_status" in row))
    if parity:
        native = sum(row["native_vector_wall_s"] for row in parity)
        naive = sum(row["naive_wall_s"] for row in parity)
        summary["parity"] = dict(vectors=len(parity), optimized_wall_s=native, naive_wall_s=naive,
                                 naive_over_optimized=naive / native if native else None)
    for (n, r), rows in sorted(grouped.items()):
        complete = [row for row in rows if row["status"] == "COMPLETE"]
        times = [row["native_vector_wall_s"] for row in complete]
        evaluation_wall = sum(row.get("worker_vector_wall_s", row["vector_cap_s"]) for row in rows)
        summary["calibration"].append(dict(n=n, r=r, attempted=len(rows), completed=len(complete),
            censor_rate=1 - len(complete) / len(rows),
            complete_vectors_per_eval_hour=len(complete) * 3600 / evaluation_wall if evaluation_wall else 0,
            complete_vectors_per_charged_hour=len(complete) * 3600 / charged if charged else 0,
            **{f"p{p}_s": percentile(times, p / 100) if times else None for p in (50, 75, 90, 95)}))
    summary["overhead"]["report_compute_s"] = time.monotonic() - report_start
    shared.durable_save(store.directory / "summary.json", summary)
    lines = ["# PE Depth-1 run review", "", f"- Stop reason {reason}",
             f"- Committed vectors {summary['attempted']} attempted, {summary['completed']} complete, {summary['censored']} censored",
             f"- Charged wall time {charged:.3f} seconds",
             f"- Complete vectors per charged hour {summary['complete_vectors_per_charged_hour']:.1f}",
             "", "| Original n | Remaining r | Attempted | Complete | Censor rate | p50 s | p75 s | p90 s | p95 s |",
             "|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for row in summary["calibration"]:
        cells = [row[key] for key in ("n", "r", "attempted", "completed", "censor_rate", "p50_s", "p75_s", "p90_s", "p95_s")]
        lines.append("| " + " | ".join("—" if cell is None else f"{cell:.6g}" for cell in cells) + " |")
    lines += ["", "Each cost counts the captured parent and its full continuation. The forced child goes first once. "
              "The remaining siblings and all descendants use published PE reference order. Censor times count "
              "toward charged wall time. Percentiles use completed vectors.", ""]
    path = store.directory / "RUN_REVIEW.md"
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temp.write_text("\n".join(lines), encoding="utf-8")
        shared.replace_with_retry(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    return summary
