"""Collect independent online Depth-1 labels from a resumable published-PI DFS."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
from statistics import mean, median
import subprocess
import sys
import tempfile
import threading
import time

ENTRY = time.monotonic()
sys.dont_write_bytecode = True
import pi_depth1_generation_12h as campaign
from campaign_resources import CampaignMemory, initialization_lock, setting
import run_pi_depth1_online_data_v1 as online
from pi_mlp_training import FEATURE_NAMES

a1, a2 = online.a1, online.a2
ROOT = online.ROOT
DEFAULT_SPLIT = online.OUT.parent / "e11_audit/split_assignments.csv"
DEFAULT_OUTPUT = online.OUT / "target_11_13_v1"
OPTIMIZED_OUTPUT = online.OUT / "target_11_13_optimized_v1"
ARCHIVES = (online.OUT, online.OUT / "instance_cap_calibration", campaign.OUT)
REMAINING = (11, 12, 13)
TURNS = (11,) * 6 + (12,) * 2 + (13,)
COMPLETE = "completed_labels.jsonl"
CENSORED = "censored.jsonl"
SNAPSHOTS = "snapshots.jsonl"
STREAMS = (COMPLETE, CENSORED, SNAPSHOTS)
POLICY = "published_PI"
WORKERS = 2
WORKER_PROTOCOL = "targeted_depth1_v2"
RETRYABLE_INTERRUPTS = {"GLOBAL_DEADLINE", "CONTROLLER_INTERRUPTED", "PROCESS_START_ERROR"}
DISCOVERY_BATCH = len(TURNS)
DISCOVERY_SLICE = 5.0
KEEP_QUEUED = 2 * len(TURNS)
WINDOWS_REPLACE_ERRORS = {5, 32, 33}  # Access denied, sharing violation, lock violation.
REPLACE_RETRY_SECONDS = 10.


def replace_with_retry(temporary, path):
    deadline = time.monotonic() + REPLACE_RETRY_SECONDS
    delay = .05
    while True:
        try:
            os.replace(temporary, path)
            return
        except OSError as error:
            remaining = deadline - time.monotonic()
            if getattr(error, "winerror", None) not in WINDOWS_REPLACE_ERRORS or remaining <= 0:
                raise
            # Retry the same flushed file without removing the current destination.
            time.sleep(min(delay, remaining))
            delay = min(2 * delay, .5)


def durable_save(path, value):
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(value, stream, sort_keys=True, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        replace_with_retry(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    if os.name != "nt":
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


def archive_paths(path):
    """Resolve the original file or its ordered, byte-for-byte repository parts."""
    if path.is_file():
        return (path,)
    parts = tuple(sorted(path.parent.glob(f"{path.stem}.part-*{path.suffix}")))
    for index, part in enumerate(parts, 1):
        if part.name != f"{path.stem}.part-{index:04d}{path.suffix}":
            raise ValueError(f"Missing or misnumbered archive part for {path}")
    return parts


def committed_extent(directory, name, *, legacy=False, ledger="label_commit.json"):
    """Resolve the files and their shared durable byte offset."""
    ledger = directory / ledger
    path = directory / name
    parts = archive_paths(path)
    size = sum(part.stat().st_size for part in parts)
    if ledger.exists():
        offset = a1.read(ledger)[name]
    elif legacy and parts:
        offset = size
    elif not parts:
        offset = 0
    else:
        raise ValueError(f"Committed offset missing for {path}")
    if offset and not parts:
        raise ValueError(f"Missing committed journal {path}")
    if type(offset) is not int or not 0 <= offset <= size:
        raise ValueError(f"Invalid committed offset for {path}")
    return parts, offset


def committed_lines(parts, offset):
    remaining = offset
    for part in parts:
        with part.open("rb") as stream:
            while remaining:
                line = stream.readline()
                if not line:
                    break
                remaining -= len(line)
                if remaining < 0 or not line.endswith(b"\n"):
                    raise ValueError(f"Committed boundary cuts a JSONL row in {part}")
                yield line
        if not remaining:
            return
    if remaining:
        raise ValueError("Committed archive was truncated while it was being read")


def committed(directory, name, *, legacy=False, ledger="label_commit.json"):
    """Read through the durable byte offset. The two legacy archives use EOF."""
    for line in committed_lines(*committed_extent(directory, name, legacy=legacy, ledger=ledger)):
        yield json.loads(line)


def exact_vector(vector, remaining):
    return (isinstance(vector, list) and len(vector) == len(remaining)
            and all(isinstance(item, dict) and type(item.get("job")) is int
                    and type(item.get("Q1")) is int and item["Q1"] >= 0 for item in vector)
            and [item["job"] for item in vector] == remaining)


def target_keys(archives=ARCHIVES, check=lambda: None):
    keys = {}
    for directory in archives:
        for index, row in enumerate(committed(directory, COMPLETE, legacy=directory != campaign.OUT)):
            if index % 128 == 0:
                check()
            r = row.get("remaining_n")
            if r not in REMAINING:
                continue
            remaining = row.get("remaining")
            if (row.get("status") != "COMPLETE" or row.get("incumbent_mode") != "evolving"
                    or row.get("source") != "online_depth1_trajectory" or row.get("fallback") is not False
                    or not isinstance(remaining, list) or len(remaining) != r
                    or remaining != sorted(set(remaining)) or not exact_vector(row.get("Q1"), remaining)):
                raise ValueError(f"Invalid historical target label in {directory}")
            parent = dict(n=row["original_n"], m=row["m"], c=row["c"], requirements=row["requirements"])
            key = online.state_key(parent, row)
            if row.get("state_sha256") != key:
                raise ValueError(f"Invalid historical canonical state key in {directory}")
            keys[key] = r
    return keys


def eligible_parents(split_file, minimum, catalog_file=ROOT / "data/catalog.csv"):
    folds, families = {}, {}
    with split_file.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            instance, fold = row["original_instance_id"], row["split"]
            if (not instance or fold not in ("train", "validation", "test")
                    or folds.setdefault(instance, fold) != fold
                    or families.setdefault(instance, row["family"]) != row["family"]):
                raise ValueError(f"Missing or contradictory E11 split for {instance!r}")
    with catalog_file.open(encoding="utf-8-sig", newline="") as stream:
        catalog = {}
        for row in csv.DictReader(stream):
            key = row["instance_id"]
            if key in catalog:
                raise ValueError(f"Duplicate catalog instance ID {key}")
            catalog[key] = row
    parents = []
    # The published PI root places two jobs and can only decrease r.
    for instance, fold in sorted(folds.items()):
        row = catalog.get(instance)
        if row is None or row["family"] != families[instance]:
            raise ValueError(f"Split original {instance} cannot be verified in the benchmark catalog")
        if fold == "train" and int(row["n_jobs"]) >= minimum + 2:
            parent = online.parent(row)
            if row["canonical_sha256"] != parent["parent_sha"]:
                raise ValueError(f"Normalized benchmark no longer matches catalog for {instance}")
            parents.append(parent)
    # An identical normalized instance in a held-out fold cannot be sampled.
    held_out = {catalog[key]["canonical_sha256"] for key, fold in folds.items() if fold != "train"}
    if any(parent["parent_sha"] in held_out for parent in parents):
        raise ValueError("An eligible train original has an identical normalized instance in a held-out fold")
    return parents


class Scheduler:
    def __init__(self, cursor=0):
        self.cursor = cursor
        self.queues = {r: deque() for r in REMAINING}

    def add(self, row):
        self.queues[row["remaining_n"]].append(row)

    def pop(self, available=lambda row: True):
        preferred = TURNS[self.cursor]
        for r in (preferred, *(r for r in REMAINING if r != preferred)):
            for index, row in enumerate(self.queues[r]):
                if available(row):
                    del self.queues[r][index]
                    self.cursor = (self.cursor + 1) % len(TURNS)
                    return row
        return None

    def size(self, available=lambda row: True):
        return sum(available(row) for queue in self.queues.values() for row in queue)


class BudgetExpired(Exception):
    pass


def wall_seconds(value):
    if type(value) not in (int, float):
        raise ValueError("Wall duration must be finite and nonnegative")
    try:
        value = float(value)
    except OverflowError as error:
        raise ValueError("Wall duration exceeds the supported range") from error
    if not math.isfinite(value) or value < 0:
        raise ValueError("Wall duration must be finite and nonnegative")
    return value


class Budget:
    def __init__(self, start, seconds, clock=time.monotonic):
        self.clock = clock
        self.start = start
        self.deadline = wall_seconds(start + wall_seconds(seconds))
        self.work_deadline = self.deadline - min(campaign.RESERVE, seconds / 10)

    def check(self):
        if self.clock() >= self.work_deadline:
            raise BudgetExpired

    def cap(self, requested, parent_remaining, reason):
        left = self.work_deadline - self.clock()
        return min((max(0., left), "GLOBAL_DEADLINE"), (parent_remaining, "PARENT_TIME_LIMIT"),
                   (requested, reason), key=lambda pair: pair[0])


def tagged_snapshot(parent, row, config):
    n, remaining = parent["n"], row["remaining"]
    r = len(remaining)
    prefix, witness = row["prefix"], row["incumbent_solution"]
    if (not config["min_remaining"] <= r <= config["max_remaining"] or r != row["remaining_n"]
            or remaining != sorted(remaining) or sorted(prefix + remaining) != list(range(n))
            or sorted(witness) != list(range(n)) or any(type(j) is not int for j in prefix + remaining + witness)
            or type(row["U"]) is not int or row["U"] < 0 or row.get("PI_job") not in remaining
            or row.get("trajectory_policy") != POLICY):
        raise ValueError("Malformed or off-window published PI snapshot")
    return dict(row, state_sha256=online.state_key(parent, row), parent_id=parent["parent_id"],
                original_instance_id=parent["parent_id"], family=parent["family"], split="train",
                original_n=n, m=parent["m"], c=parent["c"], requirements=parent["requirements"],
                parent_sha=parent["parent_sha"], trajectory_id=f"{parent['parent_id']}__targeted_published_PI",
                trajectory_policy=POLICY, source="online_depth1_trajectory", incumbent_mode="evolving",
                fallback=False, mixed_trajectory=False, mixed_trajectory_before_decision=False)


def acceptable_completion(final, snapshot):
    vector = final.get("Q1")
    remaining = snapshot["remaining"]
    if final.get("status") != "COMPLETE" or not exact_vector(vector, remaining):
        return False
    features = final.get("features")
    if (final.get("feature_names") != FEATURE_NAMES or not isinstance(features, list)
            or len(features) != len(remaining) or any(
                not isinstance(row, list) or len(row) != len(FEATURE_NAMES)
                or any(type(v) not in (int, float) or not math.isfinite(v) for v in row)
                for row in features
            )):
        return False
    q = {item["job"]: item["Q1"] for item in vector}
    pi = snapshot["PI_job"]
    minimum = min(q.values())
    ties = [j for j in remaining if q[j] == minimum]
    expected = {"Q1_min": minimum, "B_PI": q[pi], "minimizing_jobs": ties, "tie_count": len(ties),
                "selected_job": pi if pi in ties else ties[0], "PI_job": pi}
    return all(final.get(k) == v for k, v in expected.items())


def partial_information(events, final, snapshot):
    remaining = snapshot["remaining"]
    exact = []
    for event in events:
        if event.get("status") != "CANDIDATE_COMPLETE":
            continue
        item = {k: event.get(k) for k in ("job", "Q1")}
        if len(exact) == len(remaining) or not exact_vector([item], [remaining[len(exact)]]):
            break
        exact.append(item)
    bounds, orders = [], []
    next_job = len(exact)
    lower = final.get("lower_bound")
    if (isinstance(lower, dict) and next_job < len(remaining) and type(lower.get("job")) is int
            and lower["job"] == remaining[next_job] and type(lower.get("nodes")) is int and lower["nodes"] > 0
            and lower.get("certification") == "counted_online_continuation_nodes"):
        bounds.append(lower)
        orders = [{"better_job": item["job"], "worse_job": lower["job"]} for item in exact
                  if item["Q1"] < lower["nodes"]]
    return dict(finished_candidate_costs=exact, certified_lower_bounds=bounds, proven_pairwise_orderings=orders)


def elapsed_or_none(value):
    if type(value) in (int, float) and math.isfinite(value) and value >= 0:
        return value
    return None


class Store:
    """One locked writer process and a serialized transaction for every batch/result."""
    complete_stream = COMPLETE
    censored_stream = CENSORED
    snapshot_stream = SNAPSHOTS
    remaining = REMAINING
    extra_streams = ()

    def __init__(self, out, history, config):
        self.out = out
        self.config = config
        self.optimized = config.get("evaluator") == "optimized"
        self.lock = threading.Lock()
        self.write_failed = False
        self.path = out / "label_commit.json"
        self.keys = dict(history)
        self.snapshots, self.evaluated = {}, set()
        self.rows = {self.complete_stream: [], self.censored_stream: []}
        streams = (self.snapshot_stream, self.complete_stream, self.censored_stream, *self.extra_streams)
        if self.path.exists():
            self.ledger = a1.read(self.path)
            if self.ledger["config"] != config:
                raise ValueError("Targeted output was created from a different evaluator, split or remaining-job window")
        else:
            if any((out / name).exists() for name in streams):
                raise ValueError("Targeted streams exist without a commit ledger")
            self.ledger = {**dict.fromkeys(streams, 0), "config": config, "cursor": 0,
                           "journal_sha256": dict.fromkeys(streams, hashlib.sha256().hexdigest()),
                           "active": {}, "parents": {}, "serial": 0, "parent_cursor": 0, "invocation": 0}
            durable_save(self.path, self.ledger)
        self.journal_hashes = {}
        saved_hashes = self.ledger.get("journal_sha256", {})
        if "journal_sha256" in self.ledger and set(saved_hashes) != set(streams):
            raise ValueError("Incorrect journal hash manifest")
        for name in streams:
            digest = hashlib.sha256()
            self.journal_hashes[name] = digest
            for line in committed_lines(*committed_extent(out, name)):
                if line.endswith(b"\r\n"):
                    raise ValueError(f"CRLF conversion in committed journal {name}")
                digest.update(line)
                row = json.loads(line)
                if name in self.extra_streams:
                    self.load_extra(name, row)
                    continue
                key = row["state_sha256"]
                if name == self.snapshot_stream:
                    if key in self.snapshots:
                        raise ValueError("Duplicate committed snapshot")
                    parent = dict(n=row["original_n"], m=row["m"], c=row["c"], requirements=row["requirements"],
                                  parent_id=row["parent_id"], family=row["family"], parent_sha=row["parent_sha"])
                    if self.tag_snapshot(parent, row) != row:
                        raise ValueError("Committed snapshot differs from its original instance or canonical key")
                    self.snapshots[key] = row
                    continue
                retryable = name == self.censored_stream and self.retryable(row.get("failure_reason"))
                if key not in self.snapshots or (key in self.evaluated and not retryable):
                    raise ValueError("Invalid or duplicate committed evaluation")
                if not retryable:
                    self.evaluated.add(key)
                self.rows[name].append(row)
                r = row["remaining_n"]
                if (name == self.complete_stream and (not self.completion_valid(row, self.snapshots[key])
                                          or row.get("evaluator", "legacy") != config.get("evaluator", "legacy")
                                          or any(row.get(k) != value for k, value in self.snapshots[key].items())
                                          or r not in self.remaining or not config["min_remaining"] <= r <= config["max_remaining"])):
                    raise ValueError("Invalid committed targeted complete label")
                if name == self.complete_stream:
                    self.keys[key] = r
            if name in saved_hashes and digest.hexdigest() != saved_hashes[name]:
                raise ValueError(f"Incorrect hash for committed journal {name}")
        # Validate every committed stream before changing any uncommitted tail.
        for name in streams:
            path = self.out / name
            with path.open("ab") as stream:
                if stream.tell() != self.ledger[name]:
                    stream.truncate(self.ledger[name])
                    stream.flush()
                    os.fsync(stream.fileno())

    def tag_snapshot(self, parent, row):
        return tagged_snapshot(parent, row, self.config)

    def completion_valid(self, row, snapshot):
        return acceptable_completion(row, snapshot)

    def save(self, name=None, rows=(), *, extra=()):
        if self.write_failed:
            raise RuntimeError("A prior commit failed. Reopen the store from its durable ledger.")
        offsets = {}
        updated = {}
        try:
            for name, rows in ((name, rows), *extra):
                if name is None or not rows:
                    continue
                digest = updated.get(name, self.journal_hashes[name]).copy()
                expected = offsets.get(name, self.ledger[name])
                with (self.out / name).open("ab") as stream:
                    if stream.tell() != expected:
                        raise ValueError(f"Unrecovered JSONL tail in {name}")
                    for row in rows:
                        line = (json.dumps(row, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")
                        stream.write(line)
                        digest.update(line)
                    stream.flush()
                    os.fsync(stream.fileno())
                    offsets[name] = stream.tell()
                updated[name] = digest
            hashes = {name: digest.hexdigest()
                      for name, digest in {**self.journal_hashes, **updated}.items()}
            durable_save(self.path, {**self.ledger, **offsets, "journal_sha256": hashes})
        except (OSError, ValueError):
            self.write_failed = True
            raise
        self.ledger.update(offsets, journal_sha256=hashes)
        self.journal_hashes.update(updated)

    def retryable(self, reason):
        return self.optimized and reason in RETRYABLE_INTERRUPTS

    def begin(self, mode, parent, cap, cap_reason, *, row=None, cursor=None, metadata=None):
        if row is not None:
            key = row["state_sha256"]
            if (key in self.keys or key in self.evaluated or key not in self.snapshots
                    or any(a.get("key") == key for a in self.ledger["active"].values())):
                raise ValueError("Duplicate, unknown, or in-flight snapshot")
        self.ledger["serial"] += 1
        number = str(self.ledger["serial"])
        self.parent_state(parent)["last_attempt_serial"] = self.ledger["serial"]
        attempt = dict(mode=mode, parent=parent, cap=cap, cap_reason=cap_reason,
                       invocation=self.ledger["invocation"], **(metadata or {}))
        if row is not None:
            attempt["key"] = row["state_sha256"]
        if cursor is not None:
            self.ledger["cursor"] = cursor
        self.ledger["active"][number] = attempt
        self.save()
        return number

    def parent_state(self, parent):
        return self.ledger["parents"].setdefault(parent, {
            "charged": 0., "discovery_seconds": 0., "discovery_done": False, "checkpoint": None,
        })

    def parent_left(self, parent, *, reserve_active=True):
        used = self.parent_state(parent)["charged"]
        if reserve_active:
            used += sum(a["cap"] for a in self.ledger["active"].values() if a["parent"] == parent)
        return max(0., campaign.PARENT_CAPS["MEDIUM"] - used)

    def settle_parent(self, number, wall):
        attempt = self.ledger["active"].pop(number)
        recorded = self.parent_state(attempt["parent"])
        recorded["charged"] += wall
        if attempt["mode"] == "discover":
            recorded["discovery_seconds"] += wall
        return attempt, recorded

    def finish_discovery(self, number, parent, outcome):
        attempt, recorded = self.settle_parent(number, outcome.wall)
        saved = []
        if outcome.final.get("status") == "DISCOVERY" and not outcome.reason:
            final = outcome.final
            recorded["checkpoint"] = final["checkpoint"]
            recorded["discovery_done"] = final["reason"] in ("SOURCE_EXHAUSTED", "MEMORY_LIMIT")
            for row in final["snapshots"]:
                row = self.tag_snapshot(parent, dict(row, initial_incumbent=final["initial_incumbent"]))
                key = row["state_sha256"]
                if key not in self.keys and key not in self.snapshots:
                    self.snapshots[key] = row
                    saved.append(row)
        elif outcome.reason not in ("GLOBAL_DEADLINE", "DISCOVERY_SLICE", "CONTROLLER_INTERRUPTED",
                                     "TARGET_REACHED", "PROCESS_START_ERROR"):
            recorded["discovery_done"] = True
        recorded["last_discovery_reason"] = outcome.reason or outcome.final.get("reason")
        self.save(self.snapshot_stream, saved)
        return saved

    def finish_evaluation(self, number, outcome, budget, target):
        with self.lock:
            attempt, _ = self.settle_parent(number, outcome.wall)
            key = attempt["key"]
            snapshot = self.snapshots[key]
            if key in self.evaluated:
                self.save()
                return
            reason = outcome.reason
            final = outcome.final
            if not reason:
                if budget.clock() >= budget.deadline:
                    reason = "GLOBAL_DEADLINE"
                elif outcome.wall >= attempt["cap"]:
                    reason = attempt["cap_reason"]
                elif key in self.keys:
                    reason = "DUPLICATE"
                elif target is not None and len(self.keys) >= target:
                    reason = "TARGET_REACHED"
                elif (not self.completion_valid(final, snapshot)
                      or final.get("evaluator", "legacy") != self.config.get("evaluator", "legacy")):
                    reason = final.get("failure_reason", "INVALID_VECTOR")
                    if reason == "TIME_LIMIT":
                        reason = attempt["cap_reason"]
            probe_seconds = elapsed_or_none(final.get("probe_seconds"))
            probe_lower_bound = None
            if probe_seconds is None:
                timings = [elapsed_or_none(event.get("probe_seconds")) for event in outcome.events]
                probe_lower_bound = max((v for v in timings if v is not None), default=None)
            row = dict(snapshot, attempt_id=int(number), invocation=attempt["invocation"],
                       attempt_wall_seconds=outcome.wall, probe_seconds=probe_seconds,
                       probe_seconds_lower_bound=probe_lower_bound,
                       effective_vector_cap_seconds=attempt["cap"], timing_is_estimate=outcome.estimated)
            if "evaluator" in self.config:
                row["evaluator"] = self.config["evaluator"]
            if reason:
                row.update(status="CENSORED", failure_reason=reason,
                           **partial_information(outcome.events, final, snapshot))
                name = self.censored_stream
            else:
                for field in ("Q1", "Q1_min", "B_PI", "minimizing_jobs", "tie_count", "selected_job",
                              "features", "feature_names"):
                    row[field] = final[field]
                row["status"] = "COMPLETE"
                name = self.complete_stream
                self.keys[key] = row["remaining_n"]
            if not self.retryable(reason):
                self.evaluated.add(key)
            self.rows[name].append(row)
            self.save(name, [row])


class Outcome:
    def __init__(self, wall, events=(), reason=None, *, estimated=False):
        self.wall = wall
        self.events = events
        self.final = next((event for event in reversed(events) if event.get("status") != "CANDIDATE_COMPLETE"), {})
        self.reason = reason
        self.estimated = estimated


def read_events(path):
    if not path.is_file():
        return []
    events = []
    with path.open("rb") as stream:
        for line in stream:
            if not line.endswith(b"\n"):
                break
            try:
                row = json.loads(line)
            except (UnicodeError, ValueError):
                break
            if not isinstance(row, dict):
                break
            events.append(row)
    return events


class Process:
    """An independently cancellable process contained by the existing watchdog."""
    def __init__(self, command, directory, request, cap, cap_reason, budget, memory):
        self.output = directory / "stdout.jsonl"
        self.error = directory / "stderr.txt"
        self.cap_reason = cap_reason
        self.clock = budget.clock
        self.budget = budget
        self.begun = self.clock()
        self.deadline = min(budget.work_deadline, wall_seconds(self.begun + wall_seconds(cap)))
        if self.deadline == budget.work_deadline:
            self.cap_reason = "GLOBAL_DEADLINE"
        self.child = self.job = None
        self.memory = None
        self.resource_reason = None
        self.peak_tree_rss_bytes = 0
        cap = self.deadline - self.begun
        if cap <= 0:
            raise BudgetExpired
        directory.mkdir(parents=True, exist_ok=True)
        options = {"creationflags": 0x4} if os.name == "nt" else {"start_new_session": True}
        input_path = directory / "request.json" if request is not None else Path(os.devnull)
        try:
            with initialization_lock:
                if not hasattr(budget, "campaign_memory"):
                    headroom = 0 if os.environ.get("SSP_MEMORY_HEADROOM_PERCENT") == "0" else setting("SSP_MEMORY_HEADROOM_PERCENT", 20)
                    budget.campaign_memory = CampaignMemory(memory_limit(), headroom_percent=headroom,
                        workers=setting("SSP_MAX_WORKERS", None))
            self.memory = budget.campaign_memory
            memory = self.memory.acquire(self, memory)
            self.memory_bytes = memory
            if request is not None:
                # The watchdog includes launch and request preparation.
                native = dict(request, seconds=cap - min(.25, cap / 8), memory_bytes=memory)
                durable_save(directory / "request.json", native)
            if self.clock() >= self.deadline:
                raise BudgetExpired
            with input_path.open("rb") as stdin, self.output.open("wb") as stdout, self.error.open("wb") as stderr:
                self.child = subprocess.Popen(command, cwd=ROOT, stdin=stdin, stdout=stdout, stderr=stderr, **options)
                if hasattr(budget, "track"):
                    budget.track(self)
                self.job = a2.process_tree(self.child, memory)
        except BaseException:
            self.stop()
            raise

    def stop(self):
        try:
            if self.child is not None:
                a2.kill_tree(self.child, self.job)
        finally:
            if self.child is not None:
                if self.job:
                    self.job[0].CloseHandle(self.job[1])
                    self.job = None
                self.child = None
                if hasattr(self.budget, "untrack"):
                    self.budget.untrack(self)
            if self.memory is not None:
                self.memory.release(self)

    def poll(self):
        now = self.clock()
        returncode = self.child.poll()
        pressure = self.memory.check(self)
        if now < self.deadline and returncode is None and pressure is None:
            return None
        self.exited_before_watchdog = returncode
        reason = pressure or (self.cap_reason if now >= self.deadline else None)
        self.stop()
        events = read_events(self.output)
        outcome = Outcome(now - self.begun, events, reason)
        if reason is None:
            if (outcome.final.get("status") == "CENSORED"
                    and outcome.final.get("failure_reason") == "TIME_LIMIT"):
                outcome.reason = self.cap_reason
            elif returncode != 0 and outcome.final.get("status") not in ("CENSORED", "ERROR"):
                error = self.error.read_text(encoding="utf-8", errors="replace")
                memory_failure = returncode & 0xffffffff in (0xc0000017, 0xc000012d) or "bad_alloc" in error
                outcome.reason = "MEMORY_LIMIT" if memory_failure else "PROCESS_ERROR"
        return outcome


def memory_limit():
    limit = min(a1.common.memory_limit(), setting("SSP_CAMPAIGN_MEMORY_BYTES", (1 << 63) - 1))
    proc = Path("/proc/meminfo")
    if proc.is_file():
        for line in proc.read_text().splitlines():
            if line.startswith("MemAvailable:"):
                limit = min(limit, int(line.split()[1]) * 1024 * 4 // 5)
                break
    return limit


def build_worker(out, budget, memory, *, generator=None, platform=None, logs=None):
    """Build only the new target, counting build time in invocation wall time."""
    if generator is None:
        a1.tools_env()
    cmake = shutil.which("cmake")
    if cmake is None:
        try:
            from cmake import CMAKE_BIN_DIR
        except ImportError:
            pass
        else:
            cmake = shutil.which("cmake", path=str(CMAKE_BIN_DIR))
    if cmake is None:
        raise RuntimeError("CMake is required to build the targeted PI worker")
    generator = generator or os.environ.get("CMAKE_GENERATOR")
    # CMake binds a build tree to its generator and platform.
    build = out / (f"build-{a1.digest([generator, platform])[:12]}" if generator else "build")
    configure = [cmake, "-S", str(ROOT), "-B", str(build), "-DCMAKE_BUILD_TYPE=Release"]
    if not generator and os.name == "nt" and shutil.which("mingw32-make"):
        generator = "MinGW Makefiles"
    if generator:
        configure += ["-G", generator]
    if platform:
        configure += ["-A", platform]
    logs = logs or out / "build_logs"
    for name, command in (
        ("configure", configure),
        ("compile", [cmake, "--build", str(build), "--config", "Release", "--target", "ssp_pi_depth1_targeted"]),
    ):
        budget.check()
        process = Process(command, logs / name, None, budget.work_deadline - budget.clock(),
                          "GLOBAL_DEADLINE", budget, memory)
        try:
            child = process.child
            while (outcome := process.poll()) is None:
                time.sleep(.01)
            if outcome.reason == "GLOBAL_DEADLINE":
                raise BudgetExpired
            if child.returncode != 0:
                raise RuntimeError(f"Targeted native build {name} failed. See {process.error} and {process.output}")
        finally:
            process.stop()
    path = build / ("ssp_pi_depth1_targeted.exe" if os.name == "nt" else "ssp_pi_depth1_targeted")
    if not path.is_file():
        path = build / "Release" / path.name
    if not path.is_file():
        raise RuntimeError("Targeted native executable missing after build")
    return path


def check_optimized_worker(binary, out, budget, memory, *, selective=False):
    process = Process([str(binary)], out / "worker_check", {"mode": "capabilities"},
                      5., "WORKER_CHECK_TIMEOUT", budget, memory)
    try:
        while (outcome := process.poll()) is None:
            time.sleep(.01)
        if outcome.reason == "GLOBAL_DEADLINE":
            raise BudgetExpired
        evaluators = outcome.final.get("evaluators")
        if (outcome.reason or outcome.final.get("status") != "CAPABILITIES"
                or outcome.final.get("protocol") != WORKER_PROTOCOL
                or not isinstance(evaluators, list) or "optimized" not in evaluators
                or (selective and outcome.final.get("selective_snapshot_quotas") is not True)):
            raise RuntimeError(f"Worker does not support the optimized evaluator. Rebuild {binary} from this checkout.")
    finally:
        process.stop()


def recover(store, budget, target):
    # A previous invocation cannot safely infer the exact completion instant of
    # its uncommitted process. Keep the attempt as censored evidence.
    for number, attempt in list(store.ledger["active"].items()):
        events = read_events(store.out / "raw" / number / "stdout.jsonl")
        outcome = Outcome(attempt["cap"], events, "CONTROLLER_INTERRUPTED", estimated=True)
        if attempt["mode"] == "evaluate":
            store.finish_evaluation(number, outcome, budget, target)
        else:
            store.finish_discovery(number, None, outcome)


def run_workers(store, parents, budget, target, caps, launch, *, workers=WORKERS):
    parent_by_id = {parent["parent_id"]: parent for parent in parents}
    scheduler = Scheduler(store.ledger["cursor"])
    for key, row in store.snapshots.items():
        if key not in store.keys and key not in store.evaluated:
            scheduler.add(row)
    processes = {}
    evaluation_count = 0
    discovery_running = False

    def has_parent_capacity(parent, requested):
        available = store.parent_left(parent)
        if available <= 0:
            return False
        if not store.optimized:
            return True
        # A concurrent worker's reserved cap may be returned when it finishes.
        # Avoid spending a snapshot on an artificially short cap in that case.
        return available >= min(requested, store.parent_left(parent, reserve_active=False),
                                budget.work_deadline - budget.clock())

    def parent_available(row):
        return has_parent_capacity(row["parent_id"], caps[row["remaining_n"]])

    def next_parent():
        for index in range(len(parents)):
            slot = (store.ledger["parent_cursor"] + index) % len(parents)
            parent = parents[slot]["parent_id"]
            if not store.parent_state(parent)["discovery_done"] and has_parent_capacity(parent, DISCOVERY_SLICE):
                store.ledger["parent_cursor"] = (slot + 1) % len(parents)
                return parent
        return None

    def dispatch(mode, parent, cap, cap_reason, snapshot=None):
        budget.check()
        number = store.begin(mode, parent, cap, cap_reason, row=snapshot,
                             cursor=scheduler.cursor if snapshot is not None else None)
        begun = budget.clock()
        try:
            process = launch(mode, number, parent_by_id[parent], snapshot,
                             store.parent_state(parent)["checkpoint"], cap, cap_reason)
        except (BudgetExpired, OSError) as error:
            outcome = Outcome(budget.clock() - begun, reason="GLOBAL_DEADLINE" if isinstance(error, BudgetExpired)
                              else "PROCESS_START_ERROR")
            if mode == "discover":
                store.finish_discovery(number, parent_by_id[parent], outcome)
            else:
                store.finish_evaluation(number, outcome, budget, target)
            raise
        processes[number] = (process, mode, parent)

    try:
        while True:
            for number, (process, mode, parent) in list(processes.items()):
                outcome = process.poll()
                if outcome is None:
                    continue
                del processes[number]
                if mode == "evaluate":
                    evaluation_count -= 1
                    store.finish_evaluation(number, outcome, budget, target)
                else:
                    discovery_running = False
                    for snapshot in store.finish_discovery(number, parent_by_id[parent], outcome):
                        scheduler.add(snapshot)

            if len(store.keys) >= target:
                return "TARGET_REACHED"
            if budget.clock() >= budget.work_deadline:
                return "TIME_LIMIT"

            outstanding = target - len(store.keys)
            while evaluation_count < min(workers, outstanding):
                row = scheduler.pop(parent_available)
                if row is None:
                    break
                parent = row["parent_id"]
                cap, reason = budget.cap(caps[row["remaining_n"]], store.parent_left(parent), "VECTOR_TIME_LIMIT")
                dispatch("evaluate", parent, cap, reason, row)
                evaluation_count += 1

            desired = min(max(KEEP_QUEUED, 2 * workers), max(0, outstanding - evaluation_count))
            if not discovery_running and scheduler.size(parent_available) < desired:
                parent = next_parent()
                if parent is not None:
                    cap, reason = budget.cap(DISCOVERY_SLICE, store.parent_left(parent), "DISCOVERY_SLICE")
                    dispatch("discover", parent, cap, reason)
                    discovery_running = True
            if not processes:
                return "SOURCE_EXHAUSTED"
            time.sleep(.01)
    except BudgetExpired:
        return "TIME_LIMIT"
    finally:
        stopped = {}
        for number, (process, _, _) in processes.items():
            process.stop()
            stopped[number] = budget.clock()
        for number, (process, mode, parent) in processes.items():
            if store.write_failed:
                break
            wall = max(0., stopped[number] - process.begun)
            if len(store.keys) >= target:
                reason = "TARGET_REACHED"
            elif budget.clock() >= budget.work_deadline:
                reason = "GLOBAL_DEADLINE"
            else:
                reason = "CONTROLLER_INTERRUPTED"
            outcome = Outcome(wall, read_events(process.output), reason)
            if mode == "discover":
                store.finish_discovery(number, parent_by_id[parent], outcome)
            else:
                store.finish_evaluation(number, outcome, budget, target)


def counts_by_r(keys):
    counts = Counter(keys.values())
    return {str(r): counts[r] for r in REMAINING}


def statistics(store, start_parents, invocation, elapsed):
    complete = defaultdict(list)
    censored = defaultdict(list)
    for name, groups in ((COMPLETE, complete), (CENSORED, censored)):
        for row in store.rows[name]:
            if row["invocation"] == invocation:
                groups[str(row["remaining_n"])].append(row)
    result = {}
    for r in map(str, REMAINING):
        done, failed = complete[r], censored[r]
        attempts = done + failed
        reasons = Counter(row["failure_reason"] for row in failed)
        worker_time = math.fsum(row["attempt_wall_seconds"] for row in attempts)
        durations = sorted(row["probe_seconds"] for row in done if row["probe_seconds"] is not None)
        probe_times = [row["probe_seconds"] for row in attempts if row["probe_seconds"] is not None]
        failed_probe = [row["probe_seconds"] for row in failed if row["probe_seconds"] is not None]
        result[r] = dict(
            attempted=len(attempts), completed=len(done), censored=len(failed),
            timed_out=sum(reasons[k] for k in ("VECTOR_TIME_LIMIT", "PARENT_TIME_LIMIT", "GLOBAL_DEADLINE")),
            canceled=sum(reasons[k] for k in ("CONTROLLER_INTERRUPTED", "TARGET_REACHED")),
            vector_wall_seconds=worker_time, measured_probe_seconds=math.fsum(probe_times),
            completed_vector_wall_seconds=math.fsum(row["attempt_wall_seconds"] for row in done),
            censored_vector_wall_seconds=math.fsum(row["attempt_wall_seconds"] for row in failed),
            completed_probe_seconds=math.fsum(durations), measured_censored_probe_seconds=math.fsum(failed_probe),
            additional_probe_seconds_lower_bound=math.fsum(
                row.get("probe_seconds_lower_bound") or 0. for row in attempts),
            probe_seconds_unavailable=len(attempts) - len(probe_times),
            completed_probe_sample_count=len(durations),
            completed_probe_mean=mean(durations) if durations else None,
            completed_probe_median=median(durations) if durations else None,
            completed_probe_p90=durations[math.ceil(.9 * len(durations)) - 1] if durations else None,
            completion_rate=len(done) / len(attempts) if attempts else None,
            new_per_eval_worker_hour=len(done) * 3600 / worker_time if worker_time else None,
            new_per_charged_invocation_hour=len(done) * 3600 / elapsed if elapsed else None,
            censor_reasons=dict(reasons),
        )
    discovery = sum(state["discovery_seconds"] - start_parents.get(key, 0.)
                    for key, state in store.ledger["parents"].items())
    all_new = sum(item["completed"] for item in result.values())
    return result, discovery, all_new


def write_review(store, budget, initial, target, reason, start_parents, start_serial, caps, workers=WORKERS):
    elapsed = max(0., budget.clock() - budget.start)
    invocation = store.ledger["invocation"]
    by_r, discovery, new = statistics(store, start_parents, invocation, elapsed)
    initial_counts, final_counts = counts_by_r(initial), counts_by_r(store.keys)
    invocation_hour_rate = new * 3600 / elapsed if elapsed else None
    attempted_parents = {
        key for key, state in store.ledger["parents"].items()
        if state.get("last_attempt_serial", 0) > start_serial
    }
    evaluator = store.config.get("evaluator", "legacy")
    status = dict(trajectory_policy=POLICY, evaluator=evaluator, evaluation_workers=workers,
                  stop_reason=reason, invocation=invocation,
                  initial_distinct_by_r=initial_counts, final_distinct_by_r=final_counts,
                  initial_distinct=len(initial), final_distinct=len(store.keys),
                  new_unique_complete=new, target_total=target, target_met=len(store.keys) >= target,
                  max_wall_seconds=budget.deadline - budget.start, whole_vector_caps_seconds=caps,
                  attempted_parents=len(attempted_parents),
                  attempted_states=sum(item["attempted"] for item in by_r.values()),
                  elapsed_wall_seconds=elapsed, discovery_worker_seconds=discovery,
                  total_new_per_charged_invocation_hour=invocation_hour_rate, statistics_by_r=by_r)

    def show(x):
        return "—" if x is None else f"{x:.2f}"

    lines = [
        "# Targeted online Depth-1 run review", "",
        f"The trajectory policy was `{POLICY}`. Stop reason was **{reason}**.",
        f"The `{evaluator}` evaluator used up to {workers} evaluation workers.",
        f"The cumulative union contains **{len(store.keys):,}** distinct complete labels. "
        f"This invocation added **{new:,}**. The {target:,}-label target "
        f"{'was achieved' if status['target_met'] else 'was not achieved'}.", "",
        f"Invocation wall time was **{elapsed:.3f} seconds** as of final reporting. "
        f"It includes startup, shutdown and discovery. {len(attempted_parents):,} parents and "
        f"{status['attempted_states']:,} evaluation states were attempted. "
        f"Discovery charged {discovery:.3f} worker seconds.", "",
        f"Whole-vector caps were {caps[11]:g}, {caps[12]:g}, and {caps[13]:g} seconds for 11, 12, and "
        f"13 jobs remaining. They were also clipped to the remaining parent allowance and the invocation deadline "
        f"with {budget.deadline - budget.work_deadline:g} seconds reserved for shutdown and reporting.", "",
        "| Jobs remaining | Initial union | Final union | Attempted | New complete | Timed out | Canceled | Censored | Completion rate |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r, item in by_r.items():
        rate = item["completion_rate"]
        lines.append(f"| {r} | {initial_counts[r]} | {final_counts[r]} | {item['attempted']} | {item['completed']} | "
                     f"{item['timed_out']} | {item['canceled']} | {item['censored']} | "
                     f"{'—' if rate is None else format(rate, '.2%')} |")
    lines += [
        "",
        "| Jobs remaining | Complete worker s | Censored worker s | Complete probe s | Measured censored probe s | Missing probe time | Complete timing n | Complete mean s | Median s | p90 s | New per eval worker hour | New per charged invocation hour |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r, item in by_r.items():
        lines.append(f"| {r} | {show(item['completed_vector_wall_seconds'])} | {show(item['censored_vector_wall_seconds'])} | "
                     f"{show(item['completed_probe_seconds'])} | {show(item['measured_censored_probe_seconds'])} | "
                     f"{item['probe_seconds_unavailable']} | {item['completed_probe_sample_count']} | "
                     f"{show(item['completed_probe_mean'])} | {show(item['completed_probe_median'])} | "
                     f"{show(item['completed_probe_p90'])} | {show(item['new_per_eval_worker_hour'])} | "
                     f"{show(item['new_per_charged_invocation_hour'])} |")
    lines += [
        "",
        f"Overall throughput was **{show(invocation_hour_rate)}** new unique labels per charged invocation hour. "
        "Evaluation worker seconds include failed attempts and can overlap across workers. Native probe time is "
        "unavailable when a worker stops before publishing its final probe time. Any flushed probe-time lower "
        "bound for such an attempt is stored separately. Completed-vector p90 uses nearest rank.",
        "",
        "Censorship reasons by remaining-job count", "",
        *(f"- {r} jobs — " + (", ".join(f"{key} ({value})" for key, value in sorted(item["censor_reasons"].items()))
          or "none") for r, item in by_r.items()),
        "",
        "Labels describe candidate continuations from recorded incumbent states. "
        "End-to-end solver speedup was outside the scope of this run.", "",
    ]
    a1.atomic(store.out / "RUN_REVIEW.md", "\n".join(lines).encode("utf-8"))
    status["elapsed_wall_seconds"] = max(0., budget.clock() - budget.start)
    durable_save(store.out / "status.json", status)
    return status


def validate_output(path, split_file):
    path = path.resolve()
    protected = [ROOT / "data", ROOT / "src", ROOT / "scripts", ROOT / "tests",
                 online.OUT.parent / "a1", online.OUT.parent / "a2", online.OUT.parent / "e11_audit",
                 online.OUT / "raw", *ARCHIVES[1:]]
    if (path == online.OUT or path in online.OUT.parents or path == split_file
            or path in split_file.parents or any(path == item or item in path.parents for item in protected)):
        raise ValueError("Select a new targeted output directory outside the existing archives and inputs")
    if path.exists() and not (path / "label_commit.json").is_file():
        contents = {item.name for item in path.iterdir()}
        status = path / "status.json"
        if not contents <= {".writer.lock", "label_commit.tmp"} and not (
            contents <= {".writer.lock", "RUN_REVIEW.md", "status.json"} and status.is_file()
            and a1.read(status).get("initial_distinct", True) is None
            and a1.read(status).get("trajectory_policy") == POLICY
        ):
            raise ValueError("The output directory contains files from another run or has no targeted commit ledger")
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--min-remaining", type=int, default=11)
    parser.add_argument("--max-remaining", type=int, default=13)
    parser.add_argument("--target-total", type=int, default=1000)
    parser.add_argument("--max-wall-seconds", type=float, default=10800)
    parser.add_argument("--split-file", type=Path, default=DEFAULT_SPLIT)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--engine", choices=("legacy", "optimized"), default="legacy",
                        help="choose the exact evaluator (default: legacy)")
    parser.add_argument("--workers", type=int,
                        help="parallel label evaluations (default: 2 legacy, up to 4 optimized)")
    parser.add_argument("--cmake-generator", help="override the default CMake generator")
    parser.add_argument("--cmake-platform", help="CMake platform for generators supporting -A, e.g. ARM64")
    parser.add_argument("--worker-binary", type=Path, help="use a prebuilt ssp_pi_depth1_targeted executable")
    for r, cap in ((11, 45), (12, 120), (13, 180)):
        parser.add_argument(f"--vector-cap-{r}", type=float, default=cap)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if not 11 <= args.min_remaining <= args.max_remaining <= 13:
        parser.error("the remaining-job window must be within 11–13")
    if not 1 <= args.target_total <= 1000:
        parser.error("--target-total must be between 1 and 1000")
    if not math.isfinite(args.max_wall_seconds) or not 0 < args.max_wall_seconds <= 10800:
        parser.error("--max-wall-seconds must be positive and at most 10800")
    caps = {r: getattr(args, f"vector_cap_{r}") for r in REMAINING}
    if any(not math.isfinite(cap) or cap <= 0 for cap in caps.values()):
        parser.error("per-vector caps must be positive and finite")
    optimized = args.engine == "optimized"
    workers = args.workers
    if workers is None:
        workers = min(4, max(1, (os.cpu_count() or 1) - 1)) if optimized else WORKERS
    if workers < 1:
        parser.error("--workers must be positive")
    if args.cmake_platform and not args.cmake_generator:
        parser.error("--cmake-platform requires --cmake-generator")
    if args.worker_binary and args.cmake_generator:
        parser.error("--worker-binary cannot be combined with CMake options")
    binary_override = args.worker_binary.resolve() if args.worker_binary else None
    if binary_override and not binary_override.is_file():
        parser.error(f"worker executable does not exist: {binary_override}")

    budget = Budget(ENTRY if argv is None else time.monotonic(), args.max_wall_seconds)
    split_file = args.split_file.resolve()
    if not split_file.is_file():
        parser.error(f"E11 split file is missing: {split_file}. Restore it or use --split-file.")
    out = validate_output(args.output_dir or (OPTIMIZED_OUTPUT if optimized else DEFAULT_OUTPUT), split_file)
    config = dict(schema_version=1, trajectory_policy=POLICY, min_remaining=args.min_remaining,
                  max_remaining=args.max_remaining, split_sha256=a1.sha(split_file))
    if optimized:
        config["evaluator"] = args.engine
    if args.dry_run:
        keys = target_keys()
        if (out / "label_commit.json").exists():
            if a1.read(out / "label_commit.json")["config"] != config:
                raise ValueError("Targeted output has a different evaluator, split or remaining-job window")
            keys.update(target_keys((out,)))
        parents = eligible_parents(split_file, args.min_remaining)
        print(json.dumps(dict(trajectory_policy=POLICY, evaluator=args.engine, evaluation_workers=workers,
                              distinct_by_r=counts_by_r(keys), distinct_total=len(keys),
                              new_labels_needed=max(0, args.target_total - len(keys)),
                              eligible_training_parent_count=len(parents),
                              eligible_training_parents=[p["parent_id"] for p in parents]), indent=2))
        return

    with a2.writer(out):
        try:
            historic = target_keys(check=budget.check)
        except BudgetExpired:
            message = {"stop_reason": "TIME_LIMIT", "trajectory_policy": POLICY, "initial_distinct": None,
                       "evaluator": args.engine, "evaluation_workers": workers,
                       "elapsed_wall_seconds": budget.clock() - budget.start}
            a1.atomic(out / "RUN_REVIEW.md", b"# Targeted online Depth-1 run review\n\n"
                      b"TIME_LIMIT during startup. The historical recount is unavailable. No worker was started.\n")
            durable_save(out / "status.json", message)
            return
        store = Store(out, historic, config)
        recover(store, budget, args.target_total)
        store.ledger["invocation"] += 1
        store.save()
        initial = dict(store.keys)
        start_serial = store.ledger["serial"]
        start_parents = {key: state["discovery_seconds"] for key, state in store.ledger["parents"].items()}
        reason = "TARGET_REACHED" if len(initial) >= args.target_total else "SOURCE_EXHAUSTED"
        try:
            budget.check()
            if reason != "TARGET_REACHED":
                parents = eligible_parents(split_file, args.min_remaining)
                parent_ids = {parent["parent_id"]: parent for parent in parents}
                for snapshot in store.snapshots.values():
                    parent = parent_ids.get(snapshot["parent_id"])
                    if parent is None or parent["parent_sha"] != snapshot["parent_sha"]:
                        raise ValueError("Committed snapshot is outside the verified training parent pool")
                if parents:
                    memory = memory_limit()
                    binary = binary_override or build_worker(out, budget, memory, generator=args.cmake_generator,
                                                             platform=args.cmake_platform)
                    if optimized and binary_override:
                        check_optimized_worker(binary, out, budget, memory)

                    def launch(mode, number, parent, snapshot, checkpoint, cap, cap_reason):
                        request = dict(mode=mode, instance=str(ROOT / parent["path"]), checkpoint=checkpoint,
                                       snapshot=snapshot, min_remaining=args.min_remaining,
                                       max_remaining=args.max_remaining, batch_size=DISCOVERY_BATCH,
                                       memo_limit=campaign.MEMO_LIMIT)
                        if optimized:
                            request["evaluator"] = args.engine
                        return Process([str(binary)], out / "raw" / number, request, cap, cap_reason, budget,
                                       memory // (workers + 1))

                    reason = run_workers(store, parents, budget, args.target_total, caps, launch, workers=workers)
        except BudgetExpired:
            if reason != "TARGET_REACHED":
                reason = "TIME_LIMIT"
        except KeyboardInterrupt:
            reason = "CONTROLLER_INTERRUPTED"
            raise
        except Exception:
            reason = "CONTROLLER_ERROR"
            raise
        finally:
            if not store.write_failed:
                status = write_review(store, budget, initial, args.target_total, reason, start_parents, start_serial,
                                      caps, workers)
                print(f"{reason}: {status['final_distinct']} complete labels in the union.")


if __name__ == "__main__":
    main()
