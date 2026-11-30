"""Durable balanced dispatch for the existing PE collector and evaluator."""
from collections import Counter, defaultdict
import time
import sys
import uuid

import pe_depth1_data as data
from pe_depth1_store import Store, COMPLETE, CENSORED, SNAPSHOTS, OPERATIONS
from run_pe_depth1 import worker_directory
from pe_e11_inputs import validate_snapshot, validate_label, payload_digest, trajectory_id
from pe_e11_metrics import quantities

shared, a1 = data.shared, data.a1
SCHEMA_VERSION = "pe_depth1_expanded_v1"
SOURCE = "original_order"
PIPELINE = "standalone_published_PE"
QUARANTINE = "quarantine.jsonl"
DEPTHS = (10, 4, 11, 5, 12, 6, 13, 7, 10, 8, 11, 9, 12, 13)
EVALUATION_CONFIG = dict(policy=data.POLICY, dominance5=True, dominance6=True,
                         node_convention=data.COUNT, feature_schema_sha256=data.SCHEMA["sha256"])


def snapshot_hash(snapshot):
    return a1.digest(snapshot)


def semantic_key(parent, snapshot):
    return "pe-expanded:" + a1.digest(dict(parent_id=parent["parent_id"],
        original_instance_id=parent["original_instance_id"], state_id=data.state_id(parent, snapshot),
        trajectory_source=SOURCE, pipeline_variant=PIPELINE))


def label_fields(row):
    costs = [entry["Q_PE"] for entry in row["candidates"]]
    stats = quantities(costs, 0)
    return dict(minimum_cost=stats["q_star"], second_best_cost=sorted(costs)[1] if len(costs) > 1 else None,
                baseline_cost=stats["q_pe"], teacher_gain=stats["gain"], baseline_agreement=stats["pe_agrees"])


class CampaignStore(Store):
    ledger = "commit_ledger.json"
    streams = (*Store.streams, QUARANTINE)

    def __init__(self, *args, **kwargs):
        self.by_bucket = defaultdict(dict)
        self.latest = {}
        self.valid = {}
        self.quarantined = set()
        self.bucket_attempts = Counter()
        self.bucket_complete = Counter()
        self.parent_complete = Counter()
        self.collections = {}
        self.scheduler = {}
        self.dispatch_s = 0.
        super().__init__(*args, **kwargs)

    def index(self, name, row):
        if name in {SNAPSHOTS, COMPLETE, CENSORED}:
            key = row["state_id"]
            bucket = row["parent"]["parent_id"], row["r"]
            if name == SNAPSHOTS:
                self.by_bucket[bucket].setdefault(key, row)
            else:
                self.latest[key] = row
                self.bucket_attempts[bucket] += 1
                if name == COMPLETE:
                    self.valid[key] = row
                    self.bucket_complete[bucket] += 1
                    self.parent_complete[bucket[0]] += 1
        elif name == OPERATIONS:
            if row["event"] == "begin":
                self.scheduler = row["scheduler"]
            elif row["mode"] == "collect" and row.get("collection", {}).get("status") in {
                    "QUOTA", "PROVEN", "TIME_LIMIT", "NODE_LIMIT", "ERROR"}:
                for depth in row["depths"]:
                    self.collections[row["original_instance_id"], depth] = row
        elif name == QUARANTINE and row["reason"] == "CONFLICT":
            key = row["state_id"]
            self.quarantined.add(key)
            previous = self.valid.pop(key, None)
            if previous:
                self.bucket_complete[previous["parent"]["parent_id"], previous["r"]] -= 1
                self.parent_complete[previous["parent"]["parent_id"]] -= 1
        super().index(name, row)

    def classify(self, row):
        key = row["state_id"]
        if key not in self.complete_keys and key not in self.quarantined:
            return COMPLETE, row
        previous = self.valid.get(key)
        reason = ("DUPLICATE" if previous and
                  previous["evaluation_configuration"] == row["evaluation_configuration"] and
                  payload_digest(previous, previous["baseline_job"]) == payload_digest(row, row["baseline_job"])
                  else "CONFLICT")
        return QUARANTINE, dict(state_id=key, reason=reason, observation=row, previous=previous)


class Scheduler:
    def __init__(self, parents, store, quotas, caps, retry_censored=False):
        self.parents = parents
        self.store = store
        self.quotas = quotas
        self.caps = caps
        self.retry_censored = retry_censored
        self.by_depth = {r: [p for p in parents if p["n"] >= r] for r in quotas}
        self.indices = {int(r): index for r, index in store.scheduler.get("parents", {}).items()}
        self.index = store.scheduler.get("index", 0)
        self.phase = store.scheduler.get("phase", "weighted")
        self.initial = {(p["parent_id"], r) for r in (10, 11, 12, 13) for p in self.by_depth[r]}
        self.initial = {key for key in self.initial if self.phase != "equal" and not self.initial_done(key)}

    def initial_done(self, key):
        collection = self.store.collections.get(key, {}).get("collection", {})
        return (self.store.bucket_attempts[key] >= self.quotas[key[1]] or
                (collection.get("status") in {"PROVEN", "TIME_LIMIT", "NODE_LIMIT", "ERROR"}
                 and all(state in self.store.latest for state in self.store.by_bucket.get(key, {}))))

    def observe(self, key):
        if key in self.initial and self.initial_done(key):
            self.initial.remove(key)

    def pending(self, key):
        for state_id, snapshot in self.store.by_bucket.get(key, {}).items():
            if state_id in self.store.quarantined or state_id in self.store.complete_keys:
                continue
            previous = self.store.latest.get(state_id)
            if previous is None or (self.retry_censored and previous["vector_cap_s"] < self.caps[key[1]]):
                yield snapshot

    def action(self, key):
        shortfall = self.quotas[key[1]] - self.store.bucket_complete[key]
        if shortfall <= 0:
            return None
        pending = list(self.pending(key))
        if pending:
            return "evaluate", pending[:shortfall]
        end = self.store.collections.get(key, {})
        if end.get("collection", {}).get("status") in {"PROVEN", "ERROR"}:
            return None
        return "collect", shortfall

    def pick(self, busy):
        phase = "weighted" if self.initial else "equal"
        if phase != self.phase:
            self.index, self.phase = 0, phase
        extras = tuple(r for r in self.quotas if r >= 14)
        slots = (DEPTHS + extras) if phase == "weighted" else tuple(self.quotas)
        for move in range(len(slots)):
            r = slots[(self.index + move) % len(slots)]
            group = self.by_depth[r]
            start = self.indices.get(r, 0)
            fallback = None
            priority = None
            for offset in range(len(group)):
                pos = (start + offset) % len(group)
                parent = group[pos]
                key = parent["parent_id"], r
                if key[0] in busy:
                    continue
                action = self.action(key)
                if action is None:
                    continue
                rank = self.store.parent_complete[key[0]] > 0, action[0] != "evaluate"
                if priority is None or rank < priority:
                    fallback = parent, pos, action
                    priority = rank
                if rank == (False, False):
                    break
            if fallback is not None:
                parent, pos, action = fallback
                self.indices[r] = (pos + 1) % len(group)
                self.index = (self.index + move + 1) % len(slots)
                checkpoint = dict(index=self.index, parents=self.indices.copy(), phase=self.phase)
                return parent, r, action, checkpoint
        return None

    def all_quotas_met(self):
        return any(self.by_depth.values()) and all(
            self.store.bucket_complete[p["parent_id"], r] >= self.quotas[r]
            for r, group in self.by_depth.items() for p in group)


def finalize(store, begin, events, reason, wall, invocation):
    if begin["operation_id"] not in store.active:
        return
    started = time.monotonic()
    parent, r = begin["parent"], begin["r"]
    op = begin["operation_id"]
    mode = begin["mode"]
    rows = defaultdict(list)
    error = next((event["error"] for event in events if event["event"] == "error"), None)
    end = dict(event="end", mode=mode, operation_id=op, r=r, invocation_id=invocation,
               original_instance_id=parent["parent_id"], worker_s=wall, reason=reason, terminal=False,
               reserved_cap_s=begin["cap_s"])
    if error:
        end["error"] = error
    if mode == "collect":
        end["search_seconds"] = begin["request"]["search_seconds"]
        end["after_visit"] = begin["request"].get("after_visit", 0)
        end["depths"] = begin["request"]["remaining_sizes"]
        collection = next((event for event in events if event["event"] == "collection"), None)
        if collection:
            end["collection"] = collection
        elif reason not in {"CONTROLLER_INTERRUPTED", "GLOBAL_DEADLINE", "PARENT_CONTROLLER_TIMEOUT"} or error:
            end["collection"] = dict(status="ERROR", error=error or reason or "Missing collection outcome")
        for event in events:
            if event["event"] != "snapshot":
                continue
            snapshot = event["snapshot"]
            depth = len(snapshot["remaining"])
            row = dict(state_id=data.state_id(parent, snapshot), state_key=semantic_key(parent, snapshot),
                       snapshot_sha256=snapshot_hash(snapshot), schema_version=SCHEMA_VERSION,
                       parent=parent, snapshot=snapshot, r=depth, trajectory_id=begin["trajectory_id"],
                       invocation_id=begin["invocation_id"], operation_id=op, seed=begin["seed"],
                       source_policy="published_PE", objective_convention=data.OBJECTIVE,
                       trajectory_source=SOURCE, pipeline_variant=PIPELINE)
            try:
                validate_snapshot(row, parent, begin, end)
            except (ValueError, TypeError, KeyError) as exc:
                rows[QUARANTINE].append(dict(state_id=row["state_id"], reason="INVALID_SNAPSHOT",
                                             observation=row, error=str(exc)))
            else:
                if row["state_id"] in getattr(store, "external_keys", set()):
                    rows[QUARANTINE].append(dict(state_id=row["state_id"], reason="DUPLICATE_LEGACY_CAPTURE"))
                elif row["state_id"] in store.snapshots:
                    rows[QUARANTINE].append(dict(state_id=row["state_id"], reason="DUPLICATE_CAPTURE"))
                else:
                    rows[SNAPSHOTS].append(row)
    else:
        started_keys = {event["state_id"] for event in events if event["event"] == "started"}
        results = {event["state_id"]: event for event in events if event["event"] == "vector"}
        if not results.keys() <= started_keys <= set(begin["state_ids"]) or len(results) != sum(
                event["event"] == "vector" for event in events):
            results = {}
            reason = "INVALID_NATIVE_EVENT_SEQUENCE"
        for request in begin["request"]["states"]:
            key = request["state_id"]
            if key not in started_keys and not error and reason in {
                    "CONTROLLER_INTERRUPTED", "GLOBAL_DEADLINE", "VECTOR_CONTROLLER_TIMEOUT"}:
                continue
            saved = store.snapshots[key]
            result = {field: value for field, value in results.get(key, {}).items()
                      if field not in {"event", "state_id"}}
            cap = request["seconds"]
            row = dict(saved, **result, evaluation_operation_id=op,
                       evaluation_invocation_id=begin["invocation_id"], attempt=store.attempts[key] + 1,
                       started=True, native_started=key in started_keys, vector_cap_s=cap,
                       candidate_cap_s=begin["request"]["candidate_seconds"],
                       evaluation_configuration=EVALUATION_CONFIG,
                       solver_build=begin["solver_build"])
            if not result:
                row.update(status="CENSORED", failure_reason=reason or "MISSING_NATIVE_RESULT",
                           error=error, controller_elapsed_s=wall, stopped_candidate=None)
            row.setdefault("stopped_candidate", None)
            stream = COMPLETE if row["status"] == "COMPLETE" else CENSORED
            try:
                validate_label(row, saved, begin, end, stream, request)
                if stream == COMPLETE:
                    if not 0 <= row["native_vector_total_wall_s"] < cap or any(c["Q_PE"] < 1 for c in row["candidates"]):
                        raise ValueError("Complete vector exceeded cap or omitted the parent visit")
                    row.update(label_fields(row), validation_status="VERIFIED")
                    del row["teacher_job"]
            except (ValueError, TypeError, KeyError) as exc:
                rows[QUARANTINE].append(dict(state_id=key, reason="INVALID_VECTOR", observation=row,
                                             error=str(exc)))
                row = dict(saved, **{field: row[field] for field in (
                    "evaluation_operation_id", "evaluation_invocation_id", "attempt", "started", "native_started",
                    "vector_cap_s", "candidate_cap_s", "evaluation_configuration", "solver_build")},
                    status="CENSORED", failure_reason="VALIDATION_FAILED", controller_elapsed_s=wall,
                    stopped_candidate=None)
                stream = CENSORED
            if stream == COMPLETE:
                stream, row = store.classify(row)
            elif stream == CENSORED:
                row["validation_status"] = "INCOMPLETE"
            rows[stream].append(row)
    end["validation_s"] = time.monotonic() - started
    rows[OPERATIONS].append(end)
    store.commit(**rows)
    return end


def run(store, scheduler, budget, args, invocation, build):
    # Reconcile already flushed native stdout before scheduling any replay.
    for begin in list(store.active.values()):
        finalize(store, begin, shared.read_events(worker_directory(store, begin["operation_id"]) / "stdout.jsonl"),
                 "CONTROLLER_INTERRUPTED", None, invocation)
    balanced = hasattr(scheduler, "rebuild")
    scheduler = scheduler.rebuild() if balanced else Scheduler(scheduler.parents, store, scheduler.quotas, scheduler.caps, scheduler.retry_censored)
    active = {}
    queue_times = {key: budget.clock() for key in store.snapshots if key not in store.complete_keys}
    stop = "INTERRUPTED"
    next_progress = budget.clock()
    try:
        while True:
            budget.tick()
            now = budget.clock()
            if now >= next_progress:
                depths = scheduler.counts() if balanced else Counter(row["r"] for row in store.valid.values())
                buckets = " ".join(f"r{r}={depths[r]}" for r in sorted(scheduler.quotas))
                print(f"[PE] elapsed={now-budget.start:.0f}s remaining={max(0.,budget.deadline-now):.0f}s "
                      f"active={len(active)}/{args.workers + int(balanced)} valid={len(store.valid)} "
                      f"censored={len(store.records[CENSORED])} snapshots={len(store.snapshots)} {buckets}"
                      + (f" waterline={next(iter(scheduler.quotas.values()))}" if balanced else ""),
                      file=sys.stderr, flush=True)
                next_progress = now + getattr(args, "progress_seconds", 30.)
            for key, (begin, worker) in list(active.items()):
                result = worker.poll()
                if result is None:
                    continue
                end = finalize(store, begin, result.events, result.reason, result.wall, invocation)
                del active[key]
                if balanced and (end.get("error") or end.get("collection", {}).get("status") == "ERROR"
                                 or result.reason in {"PROCESS_ERROR", "MEMORY_LIMIT"}):
                    raise RuntimeError(f"Native worker {begin['operation_id']} failed; inspect worker logs")
                if begin["mode"] == "collect":
                    for depth in end["depths"]:
                        bucket = key, depth
                        scheduler.observe(bucket)
                        for state in store.by_bucket[bucket]:
                            queue_times.setdefault(state, budget.clock())
                else:
                    scheduler.observe((key, begin["r"]))
            if budget.clock() >= budget.work_deadline:
                stop = "TIME_BUDGET_REACHED"
                break
            pick = (scheduler.pick(active, args.workers) if balanced else
                    scheduler.pick(active) if len(active) < args.workers else None)
            if pick is None:
                if not active:
                    stop = "QUOTAS_MET" if scheduler.all_quotas_met() else "SOURCE_EXHAUSTED"
                    break
                time.sleep(.005)
                continue
            parent, r, (mode, work), checkpoint = pick
            key = parent["parent_id"]
            if a1.sha(data.SOURCE / parent["normalized_path"]) != parent["canonical_sha256"]:
                raise ValueError(f"Instance changed after enrollment: {key}")
            request = dict(mode=mode, instance=parent["normalized_path"])
            begun = budget.clock()
            keys, caps, queue_wait = [], {}, 0.
            if mode == "collect":
                previous = store.collections.get((key, r), {})
                seconds = previous.get("search_seconds", 5. if balanced else 1.)
                if previous.get("collection", {}).get("status") in {"TIME_LIMIT", "NODE_LIMIT"}:
                    seconds *= 2
                seconds = min(seconds, max(.001, budget.work_deadline - begun))
                if balanced:
                    seconds = min(seconds, max(.001, scheduler.parent_left(key) - .5))
                cursor = max((row["snapshot"]["visit_index"] for row in store.by_bucket.get((key, r), {}).values()),
                             default=0)
                if balanced:
                    cursor = scheduler.cursor((key, r))
                depths = [r]
                if not balanced and not previous and not cursor:
                    # Prime untouched depths in the same quota band during one published trajectory search.
                    low, high = (4, 9) if r < 10 else (10, 13) if r < 14 else (14, parent["n"])
                    depths += [other for other in range(low, min(high, parent["n"]) + 1)
                               if other != r and (key, other) not in store.collections
                               and (key, other) not in store.by_bucket]
                request.update(remaining_sizes=sorted(depths), per_r=work, after_visit=cursor, search_seconds=seconds)
                cap = seconds + .5
            else:
                seconds = scheduler.caps[r]
                keys = [row["state_id"] for row in work]
                caps = dict.fromkeys(keys, seconds)
                queue_wait = sum(begun - queue_times.pop(state, begun) for state in keys)
                request.update(candidate_seconds=seconds, expanded_timing=True, states=[
                    dict(state_id=row["state_id"], snapshot=row["snapshot"], seconds=seconds) for row in work])
                cap = seconds * len(keys) + .5
            if balanced:
                cap = min(cap, scheduler.parent_left(key), budget.work_deadline - begun)
                if cap <= .05:
                    stop = "TIME_BUDGET_REACHED"
                    break
                if mode == "evaluate":
                    seconds = min(seconds, max(.001, cap - min(.5, cap / 4)))
                    request["candidate_seconds"] = seconds
                    for state in request["states"]:
                        state["seconds"] = seconds
                    caps = dict.fromkeys(keys, seconds)
            op = uuid.uuid4().hex
            begin = dict(event="begin", mode=mode, operation_id=op, invocation_id=invocation, r=r,
                         parent=parent, original_instance_id=key, trajectory_id=trajectory_id(parent, 0), seed=0,
                         request=request, cap_s=cap, snapshot_queue_wait_s=queue_wait,
                         state_ids=keys, caps=caps, scheduler=checkpoint, solver_build=build)
            store.commit(**{OPERATIONS: [begin]})
            try:
                worker = shared.Process([str(args.worker)], worker_directory(store, op), request, cap,
                          "PARENT_CONTROLLER_TIMEOUT" if mode == "collect" else "VECTOR_CONTROLLER_TIMEOUT",
                          budget, args.memory)
            except (OSError, RuntimeError) as exc:
                finalize(store, begin, [{"event": "error", "error": str(exc)}],
                         "PROCESS_START_ERROR", budget.clock() - begun, invocation)
                raise
            except BaseException:
                finalize(store, begin, [], "CONTROLLER_INTERRUPTED", budget.clock() - begun, invocation)
                raise
            active[key] = begin, worker
            store.dispatch_s += budget.clock() - begun
    except KeyboardInterrupt:
        stop = "INTERRUPTED"
    except shared.BudgetExpired:
        stop = "TIME_BUDGET_REACHED"
    finally:
        # Stop the whole worker set before committing any last output.
        budget.prepare_shutdown()
        stopped = {}
        for key, (_, worker) in active.items():
            worker.stop()
            stopped[key] = budget.clock()
        if not store.poisoned:
            for key, (begin, worker) in active.items():
                finalize(store, begin, shared.read_events(worker.output),
                         "GLOBAL_DEADLINE" if stop == "TIME_BUDGET_REACHED" else "CONTROLLER_INTERRUPTED",
                         stopped[key] - worker.begun, invocation)
    return stop
