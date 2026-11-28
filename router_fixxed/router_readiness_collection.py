"""Sequential, durable paired-cap escalation from an immutable preprocessing snapshot."""

from collections import Counter, defaultdict, deque
from math import isfinite
import sys

import run_paired_labels as base
from paired_journal import ARMS, CUTS, PAIRS, PRE
from paired_metrics import compute_features, gap_bucket

CAPS = (10., 30., 120.)
POLICIES = ("PI", "PE")
TARGET_PAIRS, TARGET_PREFERENCES = 100, 50
MAX_RETRIES = 1


def tier_index(rows, caps):
    """Replay a finite retry history. Only the last committed attempt of an arm is active."""
    latest = defaultdict(dict)
    for row in rows:
        tier = row["tier"]
        if type(tier) is not int or not 0 <= tier < len(caps):
            raise ValueError("Invalid exact tier in committed history")
        key = row["key"], tier
        arm = row["algorithm"]
        if arm not in POLICIES:
            raise ValueError("Unknown exact solver in committed history")
        expected = 1 + latest[key][arm]["attempt"] if arm in latest[key] else 1
        if row["attempt"] != expected or row["observation"]["solver_cap_seconds"] != caps[tier]:
            raise ValueError("Broken exact retry history")
        if arm in latest[key] and (latest[key][arm]["observation"]["status"] != "ERROR" or
                                   expected > 1 + MAX_RETRIES):
            raise ValueError("Unexpected exact retry")
        latest[key][arm] = row
    return latest


def state_for(pre, latest, caps):
    for tier, cap in enumerate(caps):
        saved = latest.get((pre["key"], tier), {})
        for name in pre["order"]:
            previous = saved.get(name)
            if previous is None or (previous["observation"]["status"] == "ERROR" and
                                    previous["attempt"] <= MAX_RETRIES):
                return tier, name, 1 + previous["attempt"] if previous else 1
        statuses = {entry["observation"]["status"] for entry in saved.values()}
        if statuses != {"TIME_LIMIT"} or cap == caps[-1]:
            return None
    return None


def cap_spec(spec, tier):
    return dict(spec, solver_cap_seconds=spec["paired_caps_seconds"][tier])


def paired_schema(variant=None):
    schema = base.schema("router_example_schema.json")
    schema["title"] = "Router readiness observation with authoritative common-cap tier"
    schema["required"].extend(("paired_tier", "pipeline_variant"))
    schema["properties"].update(paired_tier=dict(type="integer", minimum=0, maximum=2),
                                pipeline_variant={"const": variant or base.router.VARIANT})
    if variant == base.router.DIAGNOSTIC_VARIANT:
        schema["properties"]["published_fidelity"] = {"const": False}
    arm = schema["$defs"]["arm"]
    arm["required"].append("timeout_origin")
    arm["properties"]["timeout_origin"] = {"enum": [None, "NATIVE", "EXTERNAL_WATCHDOG"]}
    return schema


def decisive(pair):
    return pair["pair_status"] == "OBSERVED_PAIR" and pair["winner_proof"] in POLICIES


def record_tick(budget, job, cap, action, save):
    budget.book([job], cap)
    result = action()
    budget.checkpoint(active=[], records=save(result), lease=min(2., budget.left()))


def preprocessing(worker, original, budget, spec, attempt):
    cbb = base.router
    started = budget.clock()
    try:
        snapshot, diagnostic = cbb.prepare(worker, original, budget, spec["preprocess"],
                                           cap=spec["preprocess_cap_seconds"],
                                           memory_bytes=spec["memory_limit_bytes_per_worker"])
    except (OSError, ValueError, KeyError, TypeError) as error:
        snapshot, diagnostic = None, dict(status="ERROR", termination_reason=type(error).__name__, error=str(error))
    return attempt, snapshot, diagnostic, budget.clock() - started


def exact_arm(worker, original, budget, spec, row, name, cap):
    cbb = base.router
    try:
        result = cbb.run_exact_from_snapshot(worker, row["snapshot"], name, cap, budget, original, spec["preprocess"],
                                             memory_bytes=spec["memory_limit_bytes_per_worker"])
        observation = base.validate_arm(result, row["snapshot"], name, cap)
    except (OSError, ValueError, TypeError, KeyError) as error:
        return dict(status="ERROR", error_reason=f"{type(error).__name__}:{error}", observed_wall_seconds=None,
                    solver_cap_seconds=cap, partial_telemetry=False, native={})
    if observation["status"] == "TIME_LIMIT":
        diag = result.get("diagnostics") or {}
        observation["timeout_origin"] = "EXTERNAL_WATCHDOG" if diag.get("watchdog") == "TIME_LIMIT" else "NATIVE"
    return observation


def verify_cross_bound(pair, observations):
    for name, other in (("PI", "PE"), ("PE", "PI")):
        a, b = observations[name], observations[other]
        if a["status"] == "PROVEN" and b["status"] == "TIME_LIMIT":
            if not b["native"]["valid_LB"] <= a["native"]["optimal_objective"] <= b["native"]["UB"]:
                pair.update(pair_status="UNUSABLE_PAIR", proof_comparison="UNUSABLE_PAIR",
                            winner_proof="UNKNOWN", integrity_error="PROOF_OUTSIDE_OTHER_ARM_BOUNDS")
    return pair


def usable_tier(pre, latest, spec):
    """Find the best fully observed common cap; partial higher tiers cannot replace it."""
    for tier in reversed(range(len(spec["paired_caps_seconds"]))):
        saved = latest.get((pre["key"], tier), {})
        if set(saved) != set(POLICIES):
            continue
        arms = {arm: row["observation"] for arm, row in saved.items()}
        pair = verify_cross_bound(base.make_pair(pre, arms, cap_spec(spec, tier)), arms)
        if pair["pair_status"] == "OBSERVED_PAIR":
            return tier, pair
    return None


def collect(registry, plan, spec, worker, budget, *, stop_at_readiness=False, progress_seconds=30.):
    journal = budget.journal
    caps = spec["paired_caps_seconds"]
    latest = tier_index(journal.rows[ARMS], caps)
    previous = {row["key"]: row for row in journal.rows[PRE]}
    finalized = {row["key"]: row for row in journal.rows[PAIRS]}
    failed = {row["key"] for row in journal.rows[CUTS] if row["event"] == "UNUSABLE_PAIR"}
    prep_retries = {row["key"]: row["attempt"] for row in journal.rows[CUTS] if row["event"] == "PREPROCESS_RETRY"}
    keys = base.campaign_keys(plan, spec["sha256"])
    todo = deque(dict(row, key=keys[row["instance_id"]]) for row in sorted(
        (row for row in plan if row["status"] == "SELECTABLE"), key=lambda row: row["preprocess_priority"])
        if keys[row["instance_id"]] not in previous)
    pending = {key: row for key, row in previous.items() if row["status"] == "READY" and
               key not in finalized and key not in failed}
    stratified = spec.get("campaign_format") in (3, 4)
    sampled = Counter()
    for (key, tier), arms in latest.items():
        if tier == 0 and arms and key in previous:
            row = previous[key]
            sampled[row["family"], row["n_jobs"], row["gap_bucket"]] += 1

    next_progress = budget.clock()
    target_reported = False
    while True:
        valid_count = len(finalized)
        informative = sum(decisive(pair) for pair in finalized.values())
        final_sides = {p["baseline_choice"] for p in finalized.values() if decisive(p)}
        families = {p["family"] for p in finalized.values()}
        sizes = {job_band(p["n_jobs"]) for p in finalized.values()}
        if (valid_count >= TARGET_PAIRS and informative >= TARGET_PREFERENCES and
                len(families) >= min(3, spec["available_families"]) and
                len(sizes) >= min(2, spec["available_bands"]) and len(final_sides) == 2):
            if stop_at_readiness:
                return "PREFERRED_TARGET"
            if not target_reported:
                print("Preferred readiness target reached; continuing collection.", file=sys.stderr, flush=True)
                target_reported = True
        if budget.clock() >= next_progress:
            print(f"[router] preprocessed={len(previous)}/{spec['eligible_count']} pairs={valid_count} "
                  f"identifiable={informative} pending={len(pending)} remaining_originals={len(todo)} "
                  f"invocation_work_seconds_left={budget.left():.1f}", file=sys.stderr, flush=True)
            next_progress = budget.clock() + progress_seconds
        budget.check()
        prep_cap = spec["preprocess_cap_seconds"]
        ready = []
        for row in pending.values():
            need = state_for(row, latest, caps)
            if need is None:
                raise ValueError("Terminal observation lacks atomic finalization")
            tier, name, attempt = need
            saved = latest.get((row["key"], tier), {})
            remaining = sum(a not in saved for a in POLICIES) + (name in saved)
            if budget.left() > remaining * (caps[tier] + .3):
                ready.append((0 if saved else 1, tier, row["preprocess_priority"], name, attempt, row))
        usable_fresh = any(entry[1] == 0 for entry in ready)
        ready_fresh = sum(not latest.get((row["key"], 0)) for row in pending.values())
        fill_pool = ready_fresh < 4 and not any(entry[0] == 0 for entry in ready) if stratified else (
            ready_fresh < 2 and not usable_fresh)
        if todo and fill_pool and budget.left() > prep_cap + 2 * (caps[0] + .3):
            row = todo.popleft()
            instance = base.router.pick_training(registry, row["instance_id"])
            for attempt in range(1 + prep_retries.get(row["key"], 0), 2 + MAX_RETRIES):
                done = []

                def save_pre(outcome):
                    number, snapshot, diag, wall = outcome
                    if diag.get("status") == "ERROR" and number <= MAX_RETRIES:
                        return {CUTS: [dict(event="PREPROCESS_RETRY", key=row["key"], reason=diag, attempt=number)]}
                    status = snapshot["status"] if snapshot else diag["status"]
                    features, feature_seconds = None, None
                    if status == "ROUTE_ELIGIBLE":
                        started = budget.clock()
                        features = compute_features(snapshot)
                        feature_seconds = budget.clock() - started
                        status = "READY"
                    if snapshot and snapshot["variant"] != spec["pipeline_variant"]:
                        raise ValueError("Preprocessing returned an unexpected pipeline variant")
                    record = dict(row, snapshot=snapshot, status=status, t_pre=wall, preprocessing=diag, features=features,
                                  feature_wall_seconds=feature_seconds, order=base.arm_order(row["preprocess_priority"]),
                                  gap_bucket=gap_bucket(snapshot["gap"] if snapshot else None))
                    if stratified:
                        record["pipeline_variant"] = spec["pipeline_variant"]
                    done.append(record)
                    return {PRE: [record]}

                if budget.left() < prep_cap + .2:
                    return "BUDGET_NO_FULL_CAP"
                record_tick(budget, dict(key=row["key"], instance_id=row["instance_id"], phase="preprocess"),
                            prep_cap, lambda: preprocessing(worker, instance, budget, spec, attempt), save_pre)
                if done:
                    previous[row["key"]] = done[0]
                    if done[0]["status"] == "READY":
                        pending[row["key"]] = done[0]
                    print(f"preprocess {row['instance_id']} {done[0]['status']} ({len(previous)})",
                          file=sys.stderr, flush=True)
                    break
            continue
        if not ready:
            return "SOURCE_EXHAUSTED" if not todo and not pending else "BUDGET_NO_FULL_CAP"
        # Complete begun tiers first. Reserve periodic turns for longer tiers while fresh pairs remain.
        initial = sum(bool(arms) for (_, tier), arms in latest.items() if tier == 0)
        escalations = sum(bool(arms) for (_, tier), arms in latest.items() if tier > 0)
        promote = (initial + 1) // 3 > escalations
        if stratified:
            allowance = Counter(tier for (_, tier), arms in latest.items() if tier and arms)
            def priority(entry):
                underway, tier, rank, _, _, row = entry
                allowed = tier > 0 and allowance[tier] < initial // (5 if tier == 1 else 36)
                gap = row["snapshot"]["gap"]
                return (underway, 0 if allowed else 1 if tier == 0 else 2, tier,
                        sampled[row["family"], row["n_jobs"], row["gap_bucket"]],
                        not 3 <= gap <= 5, rank)
            ready.sort(key=priority)
        else:
            ready.sort(key=lambda entry: (entry[0], entry[1] == 0 if promote else entry[1] != 0, entry[1], entry[2]))
        _, tier, _, name, attempt, row = ready[0]
        cap = caps[tier]
        instance = base.router.pick_training(registry, row["instance_id"])

        def store(observation):
            observation.setdefault("timeout_origin", None)
            entry = dict(key=row["key"], algorithm=name, tier=tier, attempt=attempt, invocation=journal.state["invocation"],
                         checkpoint_mode="CLEAN_SNAPSHOT_REPLAY", observation=observation,
                         instance_id=row["instance_id"], parent_id=instance["instance_id"],
                         snapshot_sha256=row["snapshot"]["sha256"], worker_sha256=spec["worker_sha256"],
                         pipeline_variant=spec["pipeline_variant"], specification_sha256=spec["sha256"],
                         solver_commit=spec["solver_commit"], compile_mode=spec["compile_mode"])
            observations = latest[row["key"], tier]
            if tier == 0 and not observations:
                sampled[row["family"], row["n_jobs"], row["gap_bucket"]] += 1
            observations[name] = entry
            events = {ARMS: [entry], CUTS: []}
            if observation["status"] != "PROVEN":
                events[CUTS].append(dict(event=observation["timeout_origin"] or "EXACT_ERROR", key=row["key"],
                                        algorithm=name, tier=tier, attempt=attempt, reason=observation["error_reason"]))
            if state_for(row, latest, caps) is None:
                arms = {arm: item["observation"] for arm, item in observations.items()}
                pair = verify_cross_bound(base.make_pair(row, arms, cap_spec(spec, tier)), arms)
                pair.update(paired_tier=tier, pipeline_variant=spec["pipeline_variant"])
                if pair["pair_status"] == "OBSERVED_PAIR":
                    finalized[row["key"]] = pair
                    events[PAIRS] = [pair]
                else:
                    failed.add(row["key"])
                    events[CUTS].append(dict(pair, event="UNUSABLE_PAIR"))
                del pending[row["key"]]
            print(f"exact {row['instance_id']} {name} cap={cap:g} attempt={attempt}: {observation['status']}",
                  file=sys.stderr, flush=True)
            return events

        job = dict(key=row["key"], instance_id=row["instance_id"], phase=name, tier=tier, attempt=attempt)
        record_tick(budget, job, cap, lambda: exact_arm(worker, instance, budget, spec, row, name, cap), store)


def job_band(n):
    return "n<=10" if n <= 10 else "11-15" if n <= 15 else "16-25" if n <= 25 else "26+"


def parse_caps(caps):
    if len(caps) != 3 or any(not isfinite(cap) or cap <= 0 for cap in caps) or not caps[0] < caps[1] < caps[2]:
        raise ValueError("Specify three positive, strictly increasing common caps")
    return list(caps)
