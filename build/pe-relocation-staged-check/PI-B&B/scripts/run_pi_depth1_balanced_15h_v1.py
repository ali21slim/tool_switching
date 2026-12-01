"""Expand the evolving-incumbent Depth-1 training set with balanced PI sampling."""
from __future__ import annotations

import time

ENTRY = time.monotonic()

import argparse
from collections import Counter, defaultdict, deque
from contextlib import suppress
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import signal
import sys
import threading

import psutil

import run_pi_depth1_targeted_11_13 as targeted

a1, a2, online = targeted.a1, targeted.a2, targeted.online
ROOT = targeted.ROOT
OUT = online.OUT / "balanced_15h_v1"
MAX_SECONDS = 54_000
BUCKETS = (11, 12, 13, 10)
CAPS = {10: 30., 11: 45., 12: 120., 13: 180.}
WEIGHTS = {10: 15, 11: 40, 12: 25, 13: 20}
ATTEMPTS = "attempts.jsonl"
SCHEDULER = "scheduler.jsonl"
REPORT_INTERVAL = 300.
TARGETED_ARCHIVES = (targeted.DEFAULT_OUTPUT, targeted.OPTIMIZED_OUTPUT)
E11_PARENT_COUNTS = {"train": 472, "validation": 102, "test": 100}


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def input_fingerprint(parent):
    return a1.digest({k: parent[k] for k in ("n", "m", "c", "requirements")})


def enrollment(catalog, folds, reserved_ids, reserved_hashes, *, e11_train_precedence=False):
    """Return eligible E11 IDs and one deterministic ID per new input."""
    blocked_ids = set(reserved_ids)
    blocked_ids.update(key for key, split in folds.items() if split != "train")
    blocked_hashes = set(reserved_hashes)

    def fingerprints(row):
        return {row["parent_sha"], row["input_fingerprint"], row["raw_sha256"]}

    frozen_train = set()
    if e11_train_precedence:
        frozen_train.update(*(fingerprints(catalog[key]) for key, fold in folds.items() if fold == "train"))
    blocked_ids.update(key for key, row in catalog.items()
                       if row["catalog_split"] != "train" and not fingerprints(row) & frozen_train)

    # Close aliases transitively across every available identity.
    previous = None
    while (len(blocked_ids), len(blocked_hashes)) != previous:
        previous = len(blocked_ids), len(blocked_hashes)
        for key, row in catalog.items():
            hashes = fingerprints(row)
            if key in blocked_ids or hashes & blocked_hashes:
                blocked_ids.add(key)
                blocked_hashes.update(hashes)
    seen = set().union(*(fingerprints(catalog[key]) for key in folds))
    original, extension = {}, {}
    for key, row in sorted(catalog.items()):
        if key in blocked_ids:
            continue
        if folds.get(key) == "train":
            original[key] = dict(row, split="train")
        elif key not in folds and row["n"] >= 15 and not fingerprints(row) & seen:
            extension[key] = dict(row, split="train_extension")
            seen.update(fingerprints(row))
    return original, extension, blocked_ids, blocked_hashes


def scan_inputs(split_file, budget, *, e11_train_precedence=False, reserved_manifests=()):
    results = ROOT / "results"
    catalog_path = ROOT / "data/catalog.csv"
    evidence = {}

    def freeze(path):
        digest = a1.sha(path)
        location = a1.rel(path) if ROOT in path.resolve().parents else str(path.resolve())
        evidence[location] = digest
        budget.check()
        return digest

    split_hash = freeze(split_file)
    benchmark = results / "pi_depth1_students_v1/solver_benchmark_manifest.json"
    freeze(benchmark)
    prior = a1.read(benchmark)
    old_test = set(prior["original_instances"])
    if len(old_test) != 100 or prior["input_hashes"][a1.rel(targeted.DEFAULT_SPLIT)] != split_hash:
        raise ValueError("The frozen E11 split or 100-instance benchmark manifest differs")

    assignments, folds = {}, {}
    for row in csv_rows(split_file):
        key, original, fold = row["state_id"], row["original_instance_id"], row["split"]
        if key in assignments or fold not in E11_PARENT_COUNTS or folds.setdefault(original, fold) != fold:
            raise ValueError(f"Duplicate state or contradictory assignment in the E11 split: {key}")
        assignments[key] = row
    if Counter(folds.values()) != E11_PARENT_COUNTS or old_test != {key for key in folds if folds[key] == "test"}:
        raise ValueError("E11 and the 100-instance benchmark disagree on original assignments")

    reserved_ids, reserved_hashes = set(old_test), set()
    cross = results / "pi_depth1_cross_size_2h_v1"
    cross_manifest = cross / "benchmark_manifest.json"
    freeze(cross_manifest)
    cross_info = a1.read(cross_manifest)
    if freeze(cross / "cohort.csv") != cross_info["cohort_sha256"]:
        raise ValueError("The frozen cross-size cohort has changed")
    catalog_hash = freeze(catalog_path)
    if catalog_hash != cross_info["catalog_sha256"]:
        raise ValueError("The catalog differs from the frozen cross-size manifest")
    for filename in ("cohort.csv", "cohort_extension.csv", "solver_results.csv"):
        path = cross / filename
        if not path.is_file():
            if filename != "cohort_extension.csv":
                raise ValueError(f"Missing mandatory frozen exclusion source: {path}")
            continue
        freeze(path)
        for row in csv_rows(path):
            reserved_ids.add(row["instance_id"])
            reserved_hashes.update(row[k] for k in ("canonical_sha256", "normalized_sha256",
                                                    "ordered_requirements_sha256") if row.get(k))

    old_split = results / "pi_depth1_mlp_campaign_v1/split_manifest.json"
    freeze(old_split)
    older = a1.read(old_split)
    reserved_hashes.update(h for h, fold in older["parent_assignments"].items()
                           if fold in {"VALIDATION", "TEST"})
    reserved_hashes.update(older["historical_quarantine"])
    for path in reserved_manifests:
        freeze(path)
        explicit = a1.read(path)
        if set(explicit) != {"original_ids", "fingerprints"} or any(
            not isinstance(explicit[field], list) or any(not isinstance(item, str) or not item for item in explicit[field])
            for field in explicit
        ):
            raise ValueError(f"Invalid explicit evaluation reservation manifest: {path}")
        reserved_ids.update(explicit["original_ids"])
        reserved_hashes.update(explicit["fingerprints"])

    catalog = {}
    for row in csv_rows(catalog_path):
        budget.check()
        parent = online.parent(row)
        key = parent["parent_id"]
        if (key in catalog or parent["parent_sha"] != row["canonical_sha256"]
                or (parent["n"], parent["m"], parent["c"]) !=
                tuple(int(row[field]) for field in ("n_jobs", "n_tools", "capacity"))
                or row["split"] not in E11_PARENT_COUNTS):
            raise ValueError(f"Catalog identity or split cannot be verified for {key}")
        catalog[key] = dict(parent, catalog_split=row["split"], raw_sha256=row["raw_sha256"],
                            source_relative_path=row["source_relative_path"],
                            input_fingerprint=input_fingerprint(parent))
    if (folds.keys() | reserved_ids) - catalog.keys():
        raise ValueError("A frozen E11 or cross-size original is missing from the catalog")
    original, extension, blocked_ids, blocked_hashes = enrollment(
        catalog, folds, reserved_ids, reserved_hashes, e11_train_precedence=e11_train_precedence)
    return dict(catalog=catalog, assignments=assignments, folds=folds, original=original, extension=extension,
                evidence=evidence, blocked_ids=blocked_ids, blocked_hashes=blocked_hashes)


def active_campaigns():
    """Check controller command lines as well as native workers between dispatches."""
    conflicts = []
    for process in psutil.process_iter(("pid", "name", "cmdline"), ad_value=None):
        if process.pid == os.getpid():
            continue
        name = (process.info["name"] or "").lower()
        args = process.info["cmdline"] or ()
        scripts = [Path(arg).name.lower() for arg in args if arg.lower().endswith(".py")]
        campaigns = [script for script in scripts if script.startswith((
            "run_pi_", "pi_depth1_", "run_branching_campaign", "run_graph_campaign", "run_initializer_",
            "run_mlsb_", "run_paper_pi_"))]
        if name.startswith("ssp_") or (name.startswith("python") and campaigns and "--dry-run" not in args):
            conflicts.append(dict(pid=process.pid, executable=name, scripts=campaigns))
    return sorted(conflicts, key=lambda row: row["pid"])


def archive_index(inputs, budget):
    records, sources, targeted_status, pending_keys = {}, {}, {}, set()
    audited = set()
    for directory in (*targeted.ARCHIVES, *TARGETED_ARCHIVES):
        historical = directory in targeted.ARCHIVES
        path = directory / targeted.COMPLETE
        ledger_path = directory / "label_commit.json"
        legacy = historical and directory != targeted.campaign.OUT
        if not historical:
            status_path = directory / "status.json"
            ledger = a1.read(ledger_path) if ledger_path.is_file() else {}
            status = a1.read(status_path) if status_path.is_file() else {}
            targeted_status[a1.rel(directory)] = dict(stop_reason=status.get("stop_reason"),
                                                       exists=bool(ledger), pending_attempts=len(ledger.get("active", {})))
            pending_keys.update(attempt["key"] for attempt in ledger.get("active", {}).values() if "key" in attempt)
        parts, offset = targeted.committed_extent(directory, targeted.COMPLETE, legacy=legacy)
        if not parts:
            if historical:
                raise ValueError(f"Missing audited archive: {path}")
            continue
        source = a1.rel(path)
        digest = hashlib.sha256()
        for line in targeted.committed_lines(parts, offset):
            budget.check()
            digest.update(line)
            row = json.loads(line)
            key, parent_id = row["state_sha256"], row["parent_id"]
            parent = inputs["catalog"][parent_id]
            assignment = inputs["assignments"].get(key)
            r = row["remaining_n"]
            remaining = row["remaining"]
            if (row["status"] != "COMPLETE" or row["fallback"] is not False
                    or row["source"] != "online_depth1_trajectory" or row["incumbent_mode"] != "evolving"
                    or r != len(remaining) or remaining != sorted(set(remaining))
                    or not targeted.exact_vector(row["Q1"], remaining)
                    or key != online.state_key(parent, row) or row["parent_sha"] != parent["parent_sha"]
                    or row["requirements"] != parent["requirements"] or row["family"] != parent["family"]
                    or row["original_n"] != parent["n"] or row["m"] != parent["m"] or row["c"] != parent["c"]
                    or sorted(row["prefix"] + remaining) != list(range(parent["n"]))):
                raise ValueError(f"Invalid complete label in {path}: {key}")
            if historical:
                if not assignment or assignment["original_instance_id"] != parent_id:
                    raise ValueError(f"Historical row differs from its frozen assignment: {key}")
                audited.add(key)
            elif (row.get("trajectory_policy") != targeted.POLICY or row.get("split") != "train"
                  or inputs["folds"].get(parent_id) != "train"
                  or not targeted.acceptable_completion(row, row)):
                raise ValueError(f"Invalid targeted archive row: {key}")
            # Prefer the original audited row when the same key is in several archives.
            records.setdefault(key, dict(r=r, n=parent["n"], family=parent["family"], parent=parent_id,
                                         source=source, historical=historical))
        sources[source] = dict(committed_bytes=offset, sha256_of_committed_prefix=digest.hexdigest(),
                               commit_ledger=a1.rel(ledger_path) if ledger_path.is_file() else None)
        if parts != (path,):
            sources[source]["parts"] = [a1.rel(part) for part in parts]
    if audited != inputs["assignments"].keys():
        raise ValueError("Historical archive union differs from the frozen split assignments")
    return records, sources, targeted_status, pending_keys


def verify_targeted_boundaries(sources, targeted_status):
    for directory in TARGETED_ARCHIVES:
        ledger_path = directory / "label_commit.json"
        if ledger_path.is_file() != targeted_status[a1.rel(directory)]["exists"]:
            raise RuntimeError(f"Targeted archive appeared during startup: {directory}")
        if ledger_path.is_file():
            ledger = a1.read(ledger_path)
            expected = sources.get(a1.rel(directory / targeted.COMPLETE), {})
            if (ledger[targeted.COMPLETE] != expected.get("committed_bytes", 0)
                    or len(ledger["active"]) != targeted_status[a1.rel(directory)]["pending_attempts"]):
                raise RuntimeError(f"Targeted archive changed during startup: {directory}")


class Deadline(targeted.Budget):
    """Reserve finalization time and enforce a last-resort controller cutoff."""

    def __enter__(self):
        self.finished = threading.Event()
        self.processes = set()

        def watchdog():
            if not self.finished.wait(max(0., self.deadline - self.clock())):
                for worker in tuple(self.processes):
                    child = worker.child
                    if child is not None:
                        with suppress(OSError):
                            if os.name == "nt":
                                if worker.job is None:
                                    child.kill()
                            else:
                                os.killpg(child.pid, signal.SIGKILL)
                os._exit(124)

        self.watchdog = threading.Thread(target=watchdog, daemon=True)
        self.watchdog.start()
        return self

    def __exit__(self, *_):
        self.finished.set()
        self.watchdog.join()

    def track(self, process):
        self.processes.add(process)

    def untrack(self, process):
        self.processes.discard(process)


def shares(buckets):
    weight = sum(WEIGHTS[r] for r in buckets)
    return {r: WEIGHTS[r] / weight for r in buckets} if weight else {}


def waterline(counts):
    level = 1000
    while all(counts[r] >= level for r in BUCKETS):
        level *= 2
    return level


class FairQueue:
    def __init__(self, counts):
        self.counts = counts
        self.queues = {r: deque() for r in BUCKETS}
        self.credit = dict.fromkeys(BUCKETS, 0.)
        self.active = ()

    def charge(self, seconds_by_bucket):
        total = sum(seconds_by_bucket.values())
        for r, fraction in shares(self.active or tuple(seconds_by_bucket)).items():
            self.credit[r] += total * fraction
        for r, seconds in seconds_by_bucket.items():
            self.credit[r] -= seconds

    def rank(self, buckets):
        return sorted(buckets, key=lambda r: (-self.credit[r], self.counts[r], BUCKETS.index(r)))


def witness_objective(parent, witness):
    """Independent KTNS cost for the exact original-job permutation."""
    jobs = [{t for t, used in enumerate(row) if used} for row in parent["requirements"]]
    occurrences = [deque() for _ in range(parent["m"])]
    n = parent["n"]
    for i, j in enumerate(witness):
        for t in jobs[j]:
            occurrences[t].append(i)

    def next_use(t):
        return occurrences[t][0] if occurrences[t] else n, t

    loaded = set(sorted(range(parent["m"]), key=next_use)[:parent["c"]])
    cost = 0
    for j in witness:
        required = jobs[j]
        for t in required:
            occurrences[t].popleft()
        for t in required - loaded:
            loaded.remove(max(loaded - required, key=next_use))
            loaded.add(t)
            cost += 1
    return cost


class Store(targeted.Store):
    remaining = BUCKETS
    censored_stream = "censored_labels.jsonl"
    extra_streams = (ATTEMPTS, SCHEDULER)

    def __init__(self, out, history, config, parents, pending_keys=()):
        self.parents = parents
        self.attempts = []
        self.schedule = []
        self.pending_attempt = None
        self.outcome = None
        self.blocked_keys = set(pending_keys)
        super().__init__(out, history, config)
        self.counts = Counter(self.keys.values())

    def tag_snapshot(self, parent, row):
        source = self.parents[parent["parent_id"]]
        if any(parent[k] != source[k] for k in ("n", "m", "c", "requirements", "family", "parent_sha")):
            raise ValueError("Snapshot original differs from the frozen parent manifest")
        tagged = targeted.tagged_snapshot(source, row, self.config)
        prefix, witness = tagged["prefix"], tagged["incumbent_solution"]
        jobs = [[t for t, used in enumerate(job) if used] for job in source["requirements"]]
        if (len(prefix) < 2 or tagged["depth"] != len(prefix) - 2
                or tagged["PI_job"] != a1.pi_job(dict(n=source["n"], jobs=jobs), prefix)
                or tagged["U"] != witness_objective(source, witness)):
            raise ValueError("Snapshot disagrees with published PI or its incumbent witness")
        return dict(tagged, split=source["split"], trajectory_id=f"{source['parent_id']}__balanced_published_PI",
                    input_fingerprint=source["input_fingerprint"])

    def load_extra(self, name, row):
        (self.attempts if name == ATTEMPTS else self.schedule).append(row)

    def completion_valid(self, row, snapshot):
        return super().completion_valid(row, snapshot) and all(item["Q1"] >= 1 for item in row["Q1"])

    def save(self, name=None, rows=(), *, extra=()):
        attempt = self.pending_attempt
        if attempt is not None:
            is_label = name in (self.complete_stream, self.censored_stream)
            attempt["status"] = rows[0]["status"] if is_label else "DISCOVERY"
            if name == self.censored_stream:
                attempt["reason"] = rows[0]["failure_reason"]
            if name == self.snapshot_stream:
                attempt["snapshots_saved"] = len(rows)
                attempt["reason"] = self.parent_state(attempt["parent"])["last_discovery_reason"]
            extra = (*extra, (ATTEMPTS, [attempt]))
        super().save(name, rows, extra=extra)
        if attempt is not None:
            self.attempts.append(attempt)
            self.pending_attempt = None
        if name == self.complete_stream:
            for row in rows:
                self.counts[row["remaining_n"]] += 1

    def settle_parent(self, number, wall):
        attempt, recorded = super().settle_parent(number, wall)
        outcome = self.outcome
        self.pending_attempt = dict(attempt, attempt_id=int(number), charged_wall_seconds=wall,
                                    cpu_seconds=outcome.sampled_cpu, timing_is_estimate=outcome.estimated,
                                    cpu_is_lower_bound=bool(outcome.reason or outcome.estimated))
        return attempt, recorded

    def finish(self, number, outcome, budget):
        attempt = self.ledger["active"][number]
        if getattr(outcome, "effective_cap", None) is not None:
            attempt.update(cap=outcome.effective_cap, cap_reason=outcome.cap_reason)
        cpu_samples = [targeted.elapsed_or_none(row.get("cpu_seconds")) for row in outcome.events]
        cpu_samples.append(getattr(outcome, "sampled_cpu", None))
        outcome.sampled_cpu = max((value for value in cpu_samples if value is not None), default=None)
        self.outcome = outcome
        try:
            if attempt["mode"] == "discover":
                if not outcome.reason:
                    counts = Counter(str(row["remaining_n"]) for row in outcome.final.get("snapshots", ()))
                    if any(count > attempt["quota"].get(r, 0) for r, count in counts.items()):
                        raise ValueError("Worker exceeded its eligible snapshot quotas")
                return self.finish_discovery(number, self.parents[attempt["parent"]], outcome)
            if not outcome.reason and outcome.final.get("status") == "COMPLETE":
                observed = [{"job": row.get("job"), "Q1": row.get("Q1")} for row in outcome.events
                            if row.get("status") == "CANDIDATE_COMPLETE"]
                if observed != outcome.final.get("Q1"):
                    outcome.reason = "INVALID_VECTOR"
            self.finish_evaluation(number, outcome, budget, None)
            return []
        finally:
            self.outcome = None

    def record_schedule(self, row):
        self.save(extra=((SCHEDULER, [row]),))
        self.schedule.append(row)


class Process(targeted.Process):
    """Capture CPU consumed by workers whose final record is cut off."""

    def stop(self):
        if self.child is not None:
            with suppress(psutil.Error):
                cpu = psutil.Process(self.child.pid).cpu_times()
                self.sampled_cpu = cpu.user + cpu.system
        super().stop()

    def poll(self):
        outcome = super().poll()
        if outcome is not None:
            self.timings(outcome)
        return outcome

    def timings(self, outcome):
        outcome.sampled_cpu = getattr(self, "sampled_cpu", None)
        outcome.effective_cap = self.deadline - self.begun
        outcome.cap_reason = self.cap_reason


def run_workers(store, parents, budget, caps, launch, workers, *, sleep=time.sleep, progress=print):
    queue = FairQueue(store.counts)
    for key, row in store.snapshots.items():
        if key not in store.keys and key not in store.evaluated and key not in store.blocked_keys:
            queue.queues[row["remaining_n"]].append(row)
    processes = {}
    charged = {}
    next_report = budget.clock() + REPORT_INTERVAL
    last_signature = None

    def capacity(parent, requested):
        return (store.parent_left(parent) > 0
                and store.parent_left(parent) >= min(requested, store.parent_left(parent, reserve_active=False),
                                                     budget.work_deadline - budget.clock()))

    def available(bucket):
        return [row for row in queue.queues[bucket] if capacity(row["parent_id"], caps[bucket])]

    def dispatch(mode, parent, cap, reason, *, row=None, quota=None):
        budget.check()
        allocation = shares(quota) if quota is not None else {row["remaining_n"]: 1.}
        number = store.begin(mode, parent, cap, reason, row=row, metadata=dict(
            allocation={str(r): value for r, value in allocation.items()}, waterline=waterline(store.counts),
            quota={str(r): value for r, value in quota.items()} if quota is not None else None,
        ))
        begun = budget.clock()
        try:
            process = launch(mode, number, parents[parent], row, store.parent_state(parent)["checkpoint"],
                             cap, reason, quota)
        except (targeted.BudgetExpired, OSError) as error:
            label = "GLOBAL_DEADLINE" if isinstance(error, targeted.BudgetExpired) else "PROCESS_START_ERROR"
            store.finish(number, targeted.Outcome(budget.clock() - begun, reason=label), budget)
            raise
        processes[number] = process, allocation
        charged[number] = 0.

    def quotas(level, pending):
        sizes = {r: sum(store.parent_left(row["parent_id"], reserve_active=False) > 0
                        for row in queue.queues[r]) for r in BUCKETS}
        quotas = Counter()
        parent_ids = tuple(parents)
        for index in range(len(parent_ids)):
            slot = (index + store.ledger["parent_cursor"]) % len(parent_ids)
            parent = parent_ids[slot]
            if store.parent_state(parent)["discovery_done"] or not capacity(parent, targeted.DISCOVERY_SLICE):
                continue
            needed = {r: min(level - store.counts[r] - pending[r] - sizes[r],
                             max(2, workers) - sizes[r])
                      for r in BUCKETS if parents[parent]["n"] >= r + 2}
            remaining = min(targeted.DISCOVERY_BATCH, max(targeted.KEEP_QUEUED, 2 * workers) - sum(sizes.values()))
            for r in queue.rank(r for r, count in needed.items() if count > 0):
                slots = min(remaining, needed[r])
                if slots > 0:
                    quotas[r] = slots
                    remaining -= slots
            if quotas:
                store.ledger["parent_cursor"] = (slot + 1) % len(parent_ids)
                return parent, quotas
        return None, quotas

    try:
        while True:
            now = budget.clock()
            work = Counter()
            for number, (process, allocation) in list(processes.items()):
                outcome = process.poll()
                total_seconds = outcome.wall if outcome is not None else budget.clock() - process.begun
                interval = max(0., total_seconds - charged[number])
                work.update({r: interval * fraction for r, fraction in allocation.items()})
                if outcome is None:
                    charged[number] = total_seconds
                    continue
                del processes[number]
                del charged[number]
                for row in store.finish(number, outcome, budget):
                    if row["state_sha256"] not in store.evaluated and row["state_sha256"] not in store.blocked_keys:
                        queue.queues[row["remaining_n"]].append(row)
                if outcome.final.get("status") == "ERROR" or outcome.reason == "PROCESS_ERROR":
                    error = outcome.final.get("failure_reason") or outcome.reason
                    raise RuntimeError(f"Worker {number} failed: {error}")
            queue.charge(work)
            budget.check()
            level = waterline(store.counts)
            pending = Counter(store.snapshots[attempt["key"]]["remaining_n"]
                              for attempt in store.ledger["active"].values() if attempt["mode"] == "evaluate")
            active = tuple(r for r in BUCKETS if store.counts[r] + pending[r] < level and available(r))
            queue.active = active
            signature = level, active
            if signature != last_signature:
                store.record_schedule(dict(invocation=store.ledger["invocation"], elapsed_wall_seconds=now-budget.start,
                                           waterline=level, counts=dict(store.counts), active=list(active),
                                           effective_shares=shares(active)))
                last_signature = signature
            while sum(pending.values()) < workers:
                choices = {r: available(r) for r in active if store.counts[r] + pending[r] < level}
                ranked = queue.rank(r for r, candidates in choices.items() if candidates)
                if not ranked:
                    break
                r = ranked[0]
                row = choices[r][0]
                parent = row["parent_id"]
                cap, reason = budget.cap(caps[r], store.parent_left(parent), "VECTOR_TIME_LIMIT")
                dispatch("evaluate", parent, cap, reason, row=row)
                queue.queues[r].remove(row)
                pending[r] += 1

            if not any(a["mode"] == "discover" for a in store.ledger["active"].values()):
                parent, quota = quotas(level, pending)
                if parent is not None:
                    cap, reason = budget.cap(targeted.DISCOVERY_SLICE, store.parent_left(parent), "DISCOVERY_SLICE")
                    dispatch("discover", parent, cap, reason, quota=quota)
            if now >= next_report:
                progress(json.dumps(dict(elapsed_wall_seconds=now-budget.start, waterline=level,
                                         by_r=statistics(store, now-budget.start))))
                next_report = now + REPORT_INTERVAL
            if not processes:
                return "SOURCE_EXHAUSTED"
            sleep(.01)
    except targeted.BudgetExpired:
        return "TIME_LIMIT"
    finally:
        reason = "GLOBAL_DEADLINE" if budget.clock() >= budget.work_deadline else "CONTROLLER_INTERRUPTED"
        budget.shutdown_started = budget.clock()
        # Stop every child before doing any recovery I/O.
        stopped = {}
        for number, (process, _) in processes.items():
            process.stop()
            stopped[number] = budget.clock()
        budget.workers_stopped = budget.clock()
        for number, (process, _) in processes.items():
            if store.write_failed:
                break
            outcome = targeted.Outcome(max(0., stopped[number] - process.begun),
                                       targeted.read_events(process.output), reason)
            if isinstance(process, Process):
                process.timings(outcome)
            store.finish(number, outcome, budget)


def recover(store, budget):
    for number, attempt in list(store.ledger["active"].items()):
        events = targeted.read_events(store.out / "raw" / number / "stdout.jsonl")
        store.finish(number, targeted.Outcome(attempt["cap"], events, "CONTROLLER_INTERRUPTED", estimated=True),
                     budget)


def counts(records):
    by_r = Counter(row["r"] for row in records.values())
    return {r: by_r[r] for r in range(2, 14)}


def statistics(store, elapsed):
    invocation = store.ledger["invocation"]
    report = {r: dict(attempted_states=0, attempted_parents=set(), completed=0, censored=0,
                      censor_reasons=Counter(), probe_wall_seconds=0., discovery_wall_seconds=0.,
                      measured_cpu_seconds=0., cpu_missing_attempts=0, cpu_lower_bound_attempts=0,
                      effective_caps_seconds=[]) for r in BUCKETS}
    for attempt in store.attempts:
        if attempt["invocation"] != invocation:
            continue
        for bucket, fraction in attempt["allocation"].items():
            row = report[int(bucket)]
            row["attempted_parents"].add(attempt["parent"])
            cpu = attempt.get("cpu_seconds")
            if cpu is not None:
                row["measured_cpu_seconds"] += fraction * cpu
                row["cpu_lower_bound_attempts"] += attempt["cpu_is_lower_bound"]
            else:
                row["cpu_missing_attempts"] += 1
            wall = fraction * attempt["charged_wall_seconds"]
            if attempt["mode"] == "discover":
                row["discovery_wall_seconds"] += wall
            else:
                row["probe_wall_seconds"] += wall
                row["attempted_states"] += 1
                row["effective_caps_seconds"].append(attempt["cap"])
                if attempt["status"] == "COMPLETE":
                    row["completed"] += 1
                else:
                    row["censored"] += 1
                    row["censor_reasons"][attempt["reason"]] += 1
    for row in report.values():
        success, attempts = row["completed"], row["attempted_states"]
        charged = row["probe_wall_seconds"] + row["discovery_wall_seconds"]
        caps = row.pop("effective_caps_seconds")
        row.update(attempted_parents=len(row["attempted_parents"]), charged_worker_seconds=charged,
                   complete_per_charged_worker_hour=3600 * success / charged if charged else None,
                   complete_per_invocation_hour=3600 * success / elapsed if elapsed else None,
                   completion_rate=success / attempts if attempts else None,
                   effective_cap_range_seconds=[min(caps), max(caps)] if caps else None)
    return report


def coverage(initial, added):
    groups = {}
    for phase, records in (("initial", initial), ("added", added)):
        for row in records.values():
            group = groups.setdefault((row["n"], row["family"]), (Counter(), Counter()))
            group[phase == "added"][row["r"]] += 1
    return [dict(original_jobs=n, family=family,
                 counts=[dict(r=r, initial=old[r], added=new[r], final=old[r] + new[r]) for r in range(2, 14)])
            for (n, family), (old, new) in sorted(groups.items())]


def manifest_parent(row):
    return {k: row[k] for k in ("parent_id", "split", "family", "n", "path", "source_relative_path",
                                "parent_sha", "input_fingerprint", "raw_sha256", "catalog_split")}


def eligible_manifest(inputs):
    return dict(evidence=inputs["evidence"], blocked_original_ids=sorted(inputs["blocked_ids"]),
                blocked_fingerprints=sorted(inputs["blocked_hashes"]),
                original_train=[manifest_parent(row) for row in inputs["original"].values()],
                train_extension=[manifest_parent(row) for row in inputs["extension"].values()])


def resume_records(out, records, budget):
    path = out / "label_commit.json"
    if not path.is_file():
        return {}
    output = {}
    for row in targeted.committed(out, targeted.COMPLETE):
        budget.check()
        key = row["state_sha256"]
        if key in output:
            raise ValueError(f"Duplicate balanced commit: {key}")
        if key not in records:
            output[key] = dict(r=row["remaining_n"], n=row["original_n"], family=row["family"],
                               parent=row["parent_id"], source=targeted.COMPLETE, historical=False)
    return output


def training_union(inputs, records, sources, store):
    eligible = {**inputs["original"], **inputs["extension"]}
    keys = defaultdict(list)
    training_parents = set()
    old_train_states, targeted_states, balanced_states = 0, 0, 0
    for key, row in records.items():
        if row["parent"] not in eligible:
            continue
        keys[row["source"]].append(key)
        training_parents.add(row["parent"])
        if row["historical"]:
            old_train_states += 1
        elif row["source"] == targeted.COMPLETE:
            balanced_states += 1
        else:
            targeted_states += 1
    validation = Counter(row["split"] for row in inputs["assignments"].values())
    manifest = dict(
        schema_version=1, feature_names=targeted.FEATURE_NAMES,
        key="state_sha256", selection=("Read the committed prefix for each source and select its listed keys. "
                                       "For a source with parts, read those files in the listed order."),
        source_path_base="Repository root, except completed_labels.jsonl which is adjacent to this manifest.",
        sources=[dict(path=path, state_sha256=sorted(ids), **sources[path]) for path, ids in sorted(keys.items())],
        frozen_e11={fold: dict(original_ids=E11_PARENT_COUNTS[fold], states=validation[fold])
                    for fold in E11_PARENT_COUNTS},
        expanded_train=dict(original_ids=len(training_parents), original_train_states=old_train_states,
                            targeted_train_states=targeted_states, balanced_train_states=balanced_states,
                            states=old_train_states + targeted_states + balanced_states),
        excluded_frozen_train_original_ids=sorted(
            key for key, fold in inputs["folds"].items() if fold == "train" and key not in eligible),
        overlap=dict(original_ids=len(eligible.keys() & inputs["blocked_ids"]),
                     input_fingerprints=sum(parent["input_fingerprint"] in inputs["blocked_hashes"]
                                            for parent in eligible.values())),
        balanced_commit_ledger=store.path.name,
    )
    if any(manifest["overlap"].values()):
        raise ValueError("Expanded training references held-out originals or aliases")
    return manifest


def validate_output(path, split_file):
    path = path.resolve()
    if path == OUT:
        return path
    protected = (
        ROOT / "data", ROOT / "scripts", ROOT / "src", ROOT / "tests", ROOT / ".git",
        online.OUT.parent / "a1", online.OUT.parent / "a2", online.OUT.parent / "e11_audit",
        ROOT / "results/pi_depth1_cross_size_2h_v1", ROOT / "results/pi_depth1_students_v1",
        ROOT / "results/pi_depth1_mlp_campaign_v1",
        *targeted.ARCHIVES[1:], *TARGETED_ARCHIVES, online.OUT / "raw", OUT,
    )
    if (path in OUT.parents or path in split_file.parents
            or path == split_file or any(path == source or source in path.parents or path in source.parents
                                         for source in protected)):
        raise ValueError("Choose a new balanced output directory outside all historical archives and inputs")
    return path


def write_report(store, budget, inputs, initial, archives, caps, workers, reason, native_sha):
    reporting_started = budget.clock()
    out = store.out
    invocation = store.ledger["invocation"]
    directory = out / "invocations" / f"{invocation:04d}"
    directory.mkdir(parents=True, exist_ok=True)
    added = {}
    for row in store.rows[store.complete_stream]:
        key = row["state_sha256"]
        if key not in initial:
            added[key] = dict(r=row["remaining_n"], n=row["original_n"], family=row["family"],
                              parent=row["parent_id"], source=targeted.COMPLETE, historical=False)
    final = {**initial, **added}
    byte_count = store.ledger[store.complete_stream]
    combined_sources = dict(archives, **{targeted.COMPLETE: dict(committed_bytes=byte_count,
                           sha256_of_committed_prefix=a1.sha(out / store.complete_stream),
                           commit_ledger=store.path.name)})
    manifest = training_union(inputs, final, combined_sources, store)
    targeted.durable_save(directory / "training_union_manifest.json", manifest)
    targeted.durable_save(out / "training_union_manifest.json", manifest)
    elapsed = budget.clock() - budget.start
    by_r = statistics(store, elapsed)
    counts_by_r = [dict(r=r, initial=old, added=new, final=old + new)
                   for (r, old), new in zip(counts(initial).items(), counts(added).values())]
    attempts = [row for row in store.attempts if row["invocation"] == invocation]
    eligible_parent_count = Counter(row["split"] for row in store.parents.values())
    summary = dict(
        invocation=invocation, stop_reason=reason, trajectory_policy=targeted.POLICY,
        evaluator="optimized", native_binary_sha256=native_sha, eval_workers=workers,
        max_wall_seconds=budget.deadline-budget.start, reserved_shutdown_report_seconds=budget.deadline-budget.work_deadline,
        elapsed_wall_seconds_as_of_summary=elapsed, coverage_by_r=counts_by_r,
        coverage_by_original_jobs_and_family=coverage(initial, added), active_waterline=waterline(store.counts),
        effective_caps=requested_cap_summary(caps, by_r), configured_weights=WEIGHTS,
        scheduler_ledger=SCHEDULER, attempt_ledger=ATTEMPTS,
        committed_offsets={name: store.ledger[name] for name in (
            store.snapshot_stream, store.complete_stream, store.censored_stream, *store.extra_streams)},
        attempted_parents=len({row["parent"] for row in attempts}),
        attempted_states=sum(row["attempted_states"] for row in by_r.values()),
        completed_vectors=len(added), censored_probes=sum(row["censored"] for row in by_r.values()),
        by_r=by_r, frozen_e11=manifest["frozen_e11"], expanded_train=manifest["expanded_train"],
        eligible_parents=dict(eligible_parent_count), overlap=manifest["overlap"],
    )

    def table(headers, rows):
        lines = [headers, ["---"] * len(headers), *rows]
        return "\n".join("| " + " | ".join(map(str, row)) + " |" for row in lines)

    def number(value):
        return f"{value:.3f}" if value is not None else "—"

    review = [
        "# Balanced online Depth-1 training expansion",
        f"Invocation {invocation} stopped with **{reason}**. The active cumulative waterline was "
        f"**{summary['active_waterline']:,}** per bucket. This invocation completed **{len(added):,}** "
        f"new distinct vectors and censored **{summary['censored_probes']:,}** probes.",
        f"The invocation limit was {summary['max_wall_seconds']:g} s, including startup, collection, "
        "evaluation, worker shutdown and reporting. The final timing ledger is `budget.json`.",
        "## Cumulative coverage",
        table(["r", "Initial", "Added", "Final"],
              [[row[k] for k in ("r", "initial", "added", "final")] for row in counts_by_r]),
        "## Coverage by original size and family",
        table(["Original jobs", "Family", "r", "Initial", "Added", "Final"],
              [[group["original_jobs"], group["family"], row["r"], row["initial"], row["added"], row["final"]]
               for group in summary["coverage_by_original_jobs_and_family"] for row in group["counts"]]),
        "## Training and held-out partitions",
        table(["Frozen E11 split", "Original IDs", "States"],
              [[fold, values["original_ids"], values["states"]] for fold, values in manifest["frozen_e11"].items()]),
        f"The expanded training manifest references {manifest['expanded_train']['states']:,} states across "
        f"{manifest['expanded_train']['original_ids']:,} original IDs. These include "
        f"{manifest['expanded_train']['original_train_states']:,} eligible original training states, "
        f"{manifest['expanded_train']['targeted_train_states']:,} eligible targeted states and "
        f"{manifest['expanded_train']['balanced_train_states']:,} balanced states from all invocations. "
        "The reserved-original and input-fingerprint overlap checks both returned zero.",
        "Use `training_union_manifest.json` with its referenced complete JSONL sources, committed byte "
        "prefixes and canonical key lists. The frozen eligibility and extension evidence is in "
        "`parent_eligibility.json` and `training_extension_manifest.json`.",
        "## Charged work and completion",
        f"Attempted {summary['attempted_parents']:,} distinct parents and {summary['attempted_states']:,} states.",
        table(["r", "Parents", "Attempts", "Complete", "Censored", "Rate", "CPU s observed", "Probe wall s",
               "Discovery wall s", "Complete per charged hour", "Effective cap range s"],
              [[r, row["attempted_parents"], row["attempted_states"], row["completed"], row["censored"],
                number(row["completion_rate"]), number(row["measured_cpu_seconds"]), number(row["probe_wall_seconds"]),
                number(row["discovery_wall_seconds"]), number(row["complete_per_charged_worker_hour"]),
                row["effective_cap_range_seconds"] or "—"] for r, row in sorted(by_r.items())]),
        "Worker wall time includes timed-out probes. Discovery time is apportioned using the active "
        "snapshot quotas and their scheduling weights. Invocation-hour rates include all controller overhead. "
        "CPU coverage and lower-bound counts are in `summary.json`. Exact effective caps and outcomes are "
        "in `attempts.jsonl`. Waterline, bucket availability and share changes are in `scheduler.jsonl`.",
        "Only completed candidate vectors enter training. Censored probes and any certified partial "
        "information are stored in `censored_labels.jsonl`. Q1 node differences compare continuations "
        "from saved states and do not measure full-solver speedups.",
    ]
    content = ("\n\n".join(review) + "\n").encode("utf-8")
    for destination in (directory, out):
        a1.atomic(destination / "RUN_REVIEW.md", content)
        targeted.durable_save(destination / "summary.json", summary)
    now = budget.clock()
    timing = dict(invocation=invocation, stop_reason=reason, max_wall_seconds=budget.deadline-budget.start,
                  startup_seconds=getattr(budget, "startup_finished", reporting_started)-budget.start,
                  elapsed_wall_seconds=now-budget.start, reporting_seconds=now-reporting_started,
                  worker_shutdown_seconds=getattr(budget, "workers_stopped", reporting_started)
                  - getattr(budget, "shutdown_started", reporting_started),
                  unspent_seconds=max(0., budget.deadline-now),
                  controller_cpu_seconds=time.process_time()-budget.controller_cpu_started)
    targeted.durable_save(directory / "budget.json", timing)
    targeted.durable_save(out / "budget.json", timing)
    return summary


def requested_cap_summary(caps, by_r):
    return {r: dict(configured=cap, observed_range=by_r[r]["effective_cap_range_seconds"])
            for r, cap in caps.items()}


def freeze_manifest(path, manifest):
    if path.is_file():
        if a1.read(path) != manifest:
            raise ValueError(f"Frozen training eligibility changed since the previous invocation: {path}")
    else:
        targeted.durable_save(path, manifest)


def refuse_conflicts():
    conflicts = active_campaigns()
    if conflicts:
        raise RuntimeError(f"Another collection or benchmark is active: {json.dumps(conflicts)}")


def record_startup_timeout(out, budget):
    elapsed = budget.clock() - budget.start
    message = dict(stop_reason="TIME_LIMIT", stage="startup", completed_vectors=0,
                   max_wall_seconds=budget.deadline-budget.start, elapsed_wall_seconds=elapsed)
    directory = out / "startup_timeouts" / str(time.time_ns())
    directory.mkdir(parents=True)
    review = ("# Balanced online Depth-1 training expansion\n\n"
              "TIME_LIMIT expired during input verification. No evaluation worker was started.\n")
    for destination in (directory, out) if not (out / "label_commit.json").exists() else (directory,):
        targeted.durable_save(destination / "summary.json", message)
        a1.atomic(destination / "RUN_REVIEW.md", review.encode("utf-8"))
        targeted.durable_save(destination / "budget.json", dict(message, startup_seconds=elapsed))


def run(args, out, split_file, budget, caps):
    if not args.dry_run:
        refuse_conflicts()
    inputs = scan_inputs(split_file, budget)
    records, sources, targeted_status, pending_keys = archive_index(inputs, budget)
    eligible = {**inputs["original"], **inputs["extension"]}
    parents = {key: row for key, row in eligible.items() if row["n"] >= 12}
    frozen_parents = eligible_manifest(inputs)
    initial = {**records, **resume_records(out, records, budget)}
    totals = counts(initial)
    level = waterline(totals)
    active = tuple(r for r in BUCKETS if totals[r] < level and any(p["n"] >= r + 2 for p in parents.values()))
    if args.dry_run:
        partition_counts = Counter(row["split"] for row in parents.values())
        print(json.dumps(dict(
            trajectory_policy=targeted.POLICY, evaluator="optimized", max_wall_seconds=args.max_wall_seconds,
            eval_workers=args.workers, distinct_by_r=totals, distinct_total=len(initial),
            distinct_audited_total=len(inputs["assignments"]), initial_waterline=level,
            eligible_parent_counts=dict(partition_counts), eligible_training_parents=len(parents),
            eligible_parent_counts_by_jobs=dict(sorted(Counter(p["n"] for p in parents.values()).items())),
            targeted_archives=targeted_status, concurrent_campaigns=active_campaigns(), requested_caps=caps,
            starting_time_shares=shares(active), nominal_work_budget_seconds={
                r: fraction * (budget.work_deadline - budget.start) for r, fraction in shares(active).items()},
        ), indent=2))
        return

    refuse_conflicts()
    verify_targeted_boundaries(sources, targeted_status)
    freeze_manifest(out / "parent_eligibility.json", frozen_parents)
    freeze_manifest(out / "training_extension_manifest.json",
                    dict(evidence=inputs["evidence"], originals=frozen_parents["train_extension"]))
    config = dict(schema_version=1, campaign="balanced_15h_v1", evaluator="optimized",
                  trajectory_policy=targeted.POLICY, min_remaining=10, max_remaining=13,
                  parent_manifest_sha256=a1.sha(out / "parent_eligibility.json"))
    store = Store(out, {key: row["r"] for key, row in records.items()}, config, parents, pending_keys)
    reason = "SOURCE_EXHAUSTED"
    native_sha = None
    try:
        recover(store, budget)
        store.ledger["invocation"] += 1
        store.save()
        source_manifest = dict(archives=sources, targeted_archives=targeted_status,
                               reserved_targeted_state_keys=sorted(pending_keys), frozen_inputs=inputs["evidence"])
        invocation_dir = out / "invocations" / f"{store.ledger['invocation']:04d}"
        invocation_dir.mkdir(parents=True, exist_ok=True)
        for destination in (out, invocation_dir):
            targeted.durable_save(destination / "source_manifest.json", source_manifest)
        budget.check()
        if parents:
            refuse_conflicts()
            memory = targeted.memory_limit()
            binary = args.worker_binary or targeted.build_worker(
                out, budget, memory, generator=args.cmake_generator, platform=args.cmake_platform,
                logs=invocation_dir / "build_logs",
            )
            targeted.check_optimized_worker(binary, invocation_dir, budget, memory, selective=True)
            native_sha = a1.sha(binary)
            refuse_conflicts()
            verify_targeted_boundaries(sources, targeted_status)
            budget.startup_finished = budget.clock()

            def launch(mode, number, parent, row, checkpoint, cap, reason, quota):
                request = dict(mode=mode, evaluator="optimized", instance=str(ROOT / parent["path"]),
                               snapshot=row, checkpoint=checkpoint, min_remaining=10, max_remaining=13,
                               batch_size=targeted.DISCOVERY_BATCH, memo_limit=targeted.campaign.MEMO_LIMIT,
                               report_cpu=True)
                if quota:
                    request["snapshot_quotas"] = quota
                return Process([str(binary)], out / "raw" / number, request, cap, reason, budget,
                               memory // (args.workers + 1))

            reason = run_workers(store, parents, budget, caps, launch, args.workers)
    except targeted.BudgetExpired:
        reason = "TIME_LIMIT"
    except KeyboardInterrupt:
        reason = "CONTROLLER_INTERRUPTED"
        raise
    except Exception:
        reason = "CONTROLLER_ERROR"
        raise
    finally:
        if not store.write_failed:
            summary = write_report(store, budget, inputs, initial, sources, caps, args.workers, reason, native_sha)
            print(f"{reason}: {summary['completed_vectors']} new distinct complete training vectors.", flush=True)


def main(argv=None):
    start = ENTRY if argv is None else time.monotonic()
    cpu_started = time.process_time()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-wall-seconds", type=float, default=MAX_SECONDS)
    parser.add_argument("--split-file", type=Path, default=targeted.DEFAULT_SPLIT)
    parser.add_argument("--output-dir", type=Path, default=OUT)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--workers", type=int, default=min(4, max(1, (os.cpu_count() or 1) - 1)))
    parser.add_argument("--worker-binary", type=Path)
    parser.add_argument("--cmake-generator")
    parser.add_argument("--cmake-platform")
    for r, cap in CAPS.items():
        parser.add_argument(f"--vector-cap-{r}", type=float, default=cap)
    args = parser.parse_args(argv)
    if not math.isfinite(args.max_wall_seconds) or not 0 < args.max_wall_seconds <= MAX_SECONDS:
        parser.error(f"--max-wall-seconds must be positive and at most {MAX_SECONDS}")
    caps = {r: getattr(args, f"vector_cap_{r}") for r in BUCKETS}
    if any(not math.isfinite(cap) or cap <= 0 for cap in caps.values()):
        parser.error("per-vector caps must be positive and finite")
    if args.workers < 1:
        parser.error("--workers must be positive")
    if args.cmake_platform and not args.cmake_generator:
        parser.error("--cmake-platform requires --cmake-generator")
    if args.worker_binary:
        args.worker_binary = args.worker_binary.resolve()
        if not args.worker_binary.is_file() or args.cmake_generator:
            parser.error("--worker-binary must name an existing executable and cannot be combined with CMake options")
    split_file = args.split_file.resolve()
    out = validate_output(args.output_dir, split_file)
    if out.exists():
        ledger = out / "label_commit.json"
        if ledger.is_file():
            if a1.read(ledger).get("config", {}).get("campaign") != "balanced_15h_v1":
                parser.error("the chosen output directory belongs to another campaign")
        else:
            allowed = {".writer.lock", "parent_eligibility.json", "training_extension_manifest.json",
                       "label_commit.tmp", "parent_eligibility.tmp", "training_extension_manifest.tmp",
                       "startup_timeouts", "summary.json", "budget.json", "RUN_REVIEW.md"}
            if any(path.name not in allowed for path in out.iterdir()):
                parser.error("the chosen output directory contains unrelated files")
    budget = Deadline(start, args.max_wall_seconds)
    budget.controller_cpu_started = cpu_started
    with budget:
        if args.dry_run:
            run(args, out, split_file, budget, caps)
        else:
            refuse_conflicts()
            with a2.writer(out):
                try:
                    run(args, out, split_file, budget, caps)
                except targeted.BudgetExpired:
                    record_startup_timeout(out, budget)
                    print("TIME_LIMIT during input verification. No worker was started.", flush=True)


if __name__ == "__main__":
    main()
