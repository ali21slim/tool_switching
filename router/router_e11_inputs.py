"""Authenticate archived Router snapshots and exact attempts without executing a solver."""

from collections import Counter, defaultdict
import csv
import hashlib
import io
import json
from math import isclose, isfinite
from pathlib import Path

import run_cbb as cbb
import run_paired_labels as collector
from paired_journal import ARMS, CUTS, LEDGER, PAIRS, PRE, STREAMS
from paired_metrics import compute_features, feature_schema, gap_bucket
from router_readiness_collection import cap_spec, job_band, paired_schema, parse_caps, state_for, tier_index
from router_readiness_data import development_partition

ALGORITHMS = ("PI", "PE")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def archive(directory, ledger_path):
    """Pin a ledger and read only its committed prefix for each stream."""
    raw = ledger_path.read_bytes()
    state = json.loads(raw)
    require(state["version"] == 1 and set(state["offsets"]) == set(STREAMS), "UNSUPPORTED_LEDGER")
    provenance = {LEDGER: dict(path=str(ledger_path), sha256=digest(raw))}
    records, malformed = {}, []
    for name in STREAMS:
        offset = state["offsets"][name]
        path = directory / name
        require(type(offset) is int and offset >= 0, f"INVALID_OFFSET:{name}")
        if path.is_file():
            with path.open("rb") as stream:
                data = stream.read(offset)
                size = stream.seek(0, 2)
        else:
            data, size = b"", 0
        require(len(data) == offset and (not data or data.endswith(b"\n")), f"INVALID_COMMITTED_BOUNDARY:{name}")
        records[name] = []
        lines = data.splitlines()
        required = {PRE: ("key", "instance_id"), ARMS: ("key", "algorithm", "observation"),
                    PAIRS: ("key",), CUTS: ("event",)}[name]
        for number, line in enumerate(lines, 1):
            try:
                row = json.loads(line)
                require(isinstance(row, dict) and all(isinstance(row.get(field), str) if field != "observation"
                                                      else field in row for field in required),
                        "MISSING_RECORD_IDENTITY")
            except (UnicodeError, ValueError) as error:
                malformed.append(dict(stream=name, row=number, reason=f"MALFORMED_COMMITTED_ROW:{error}"))
            else:
                records[name].append(row)
        provenance[name] = dict(path=str(path), committed_bytes=offset, ignored_tail_bytes=size-offset,
                                committed_sha256=digest(data), rows=len(lines))
    return state, records, provenance, malformed


def sidecar(directory, name, provenance):
    path = directory / name
    data = path.read_bytes()
    provenance[name] = dict(path=str(path), sha256=digest(data))
    return data


class Offline:
    def check(self):
        pass


def authenticate(directory, specification, files, overrides):
    unsigned = dict(specification)
    saved_hash = unsigned.pop("sha256")
    require(saved_hash == cbb.fingerprint(unsigned), "BAD_SPECIFICATION_HASH")
    require(json.loads(sidecar(directory, "training_provenance.json", files)) == specification,
            "CONFLICTING_TRAINING_PROVENANCE")
    modern = specification.get("campaign_format") in (3, 4)
    diagnostic = modern and specification.get("pipeline_variant") == cbb.DIAGNOSTIC_VARIANT
    config = specification["preprocess"]
    valid_variant = (config["HGS"] == "disabled" and config["t_max"] == cbb.PAPER_T_MAX and
                     specification["delta"] == cbb.PAPER_DELTA) if diagnostic else cbb.paper_configuration(
                         config, specification["delta"])
    require(specification["schema_version"] == collector.VERSION and
            specification["exact_algorithms"] == list(ALGORITHMS) and specification["native_threads"] == 1 and
            valid_variant, "UNSUPPORTED_PIPELINE_VARIANT")
    for field in ("worker_sha256", "sha256"):
        require(len(specification[field]) == 64 and all(c in "0123456789abcdef" for c in specification[field]),
                f"INVALID_HASH:{field}")
    require(isfinite(specification["solver_cap_seconds"]) and specification["solver_cap_seconds"] > 0 and
            type(specification["workers"]) is int and specification["workers"] > 0 and
            specification["memory_limit_bytes_per_worker"] > 0, "INVALID_SOLVER_PROTOCOL")
    options = specification["options"]
    require(all(specification[k] == options[k] for k in collector.CONFIG_FIELDS), "CONFLICTING_SAVED_OPTIONS")
    split = overrides.split_file or Path(options["split_file"])
    if not split.is_file() and not overrides.split_file:
        split = collector.targeted.DEFAULT_SPLIT
    extension = overrides.approved_train_extension or options["approved_train_extension"]
    reserved = overrides.reserved_manifest or options["reserved_manifest"]
    if specification.get("campaign_format") == 4:
        from run_router_readiness import expanded_registry
        require(not extension and not reserved, "EXPANDED_REGISTRY_OVERRIDE_NOT_ALLOWED")
        verified, eligible, evidence = expanded_registry(split, Offline())
    else:
        verified, eligible, evidence = collector.audit_registry(
            split, Path(extension) if extension else None, list(map(Path, reserved)), Offline())
    require(Counter(evidence.values()) == Counter(specification["registry_evidence"].values()), "FROZEN_EVIDENCE_CHANGED")
    files["frozen_registry"] = evidence
    tiered = specification.get("campaign_format") in (2, 3, 4)
    if tiered:
        from run_router_readiness import stratified_plan, make_plan
        parse_caps(specification["paired_caps_seconds"])
        require(specification["compile_mode"] == "Release" and
                specification["pipeline_variant"] == cbb.pipeline_variant(config)
                and specification["workers"] == 1 and extension is None, "INVALID_READINESS_PROVENANCE")
        plan = (stratified_plan if modern else make_plan)(options, verified, eligible)
        partition = development_partition(plan, specification["seed"], job_band)
        require(json.loads(sidecar(directory, "development_partition.json", files)) == partition and
                cbb.fingerprint(partition) == specification["development_partition_sha256"],
                "DEVELOPMENT_PARTITION_MISMATCH")
        files["development_partition.json"]["partition"] = partition
    else:
        plan = collector.candidate_plan(verified, eligible, specification["families"], specification["sizes"],
                                        specification["seed"])
    require(cbb.fingerprint(plan) == specification["plan_sha256"], "FROZEN_CANDIDATE_PLAN_CHANGED")
    stored_csv = sidecar(directory, "candidate_originals.csv", files)
    require(list(csv.DictReader(io.StringIO(stored_csv.decode("utf-8")))) ==
            list(csv.DictReader(io.StringIO(collector.plan_csv(plan).decode("utf-8")))), "CANDIDATE_CSV_MISMATCH")
    for name in ("feature_schema.json", "router_example_schema.json"):
        data = sidecar(directory, name, files)
        expected = (feature_schema() if name == "feature_schema.json" else
                    paired_schema(specification["pipeline_variant"]) if tiered else collector.schema(name))
        require(json.loads(data) == expected, f"UNSUPPORTED_SCHEMA:{name}")
    return verified, eligible, plan


def protocol(spec):
    fields = ("preprocess", "preprocess_cap_seconds", "solver_cap_seconds", "exact_algorithms",
              "worker_sha256", "memory_limit_bytes_per_worker", "native_threads", "workers", "platforms")
    return cbb.fingerprint({field: spec[field] for field in fields})


def check_pre(row, catalog, eligible, plan, spec):
    name = row["instance_id"]
    require(name in catalog["catalog"], "UNKNOWN_ORIGINAL")
    require(name not in catalog["blocked_ids"], "FROZEN_EVALUATION_OR_ALIAS")
    require(name in eligible, "MISSING_TRAIN_ASSIGNMENT")
    pick = plan[name]
    require(pick["status"] == "SELECTABLE", "AMBIGUOUS_ALIAS_OR_FILTERED_ORIGINAL")
    require(all(row[k] == pick[k] for k in ("fingerprint", "family", "n_jobs", "split", "preprocess_priority")),
            "ORIGINAL_FINGERPRINT_OR_SPLIT_CONFLICT")
    expected_key = collector.campaign_keys([pick], spec["sha256"])[name]
    require(row["key"] == expected_key, "BAD_RECORD_KEY")
    if spec.get("campaign_format") in (3, 4):
        require(row["pipeline_variant"] == spec["pipeline_variant"], "BAD_PREPROCESS_VARIANT")
    snapshot = row["snapshot"]
    if snapshot is None:
        require(row["status"] in ("TIME_LIMIT", "ERROR") and row["features"] is None,
                "MISSING_PREPROCESS_SNAPSHOT")
        return
    cbb.validate_snapshot(snapshot, cbb.identity(eligible[name]), spec["preprocess"])
    require(snapshot["published_fidelity"] == cbb.paper_configuration(spec["preprocess"], spec.get("delta", cbb.PAPER_DELTA)) and
            row["gap_bucket"] == gap_bucket(snapshot["gap"]) and
            row["t_pre"] >= snapshot["preprocessing_wall_seconds"] and isfinite(row["t_pre"]),
            "BAD_PREPROCESS_TIME_OR_GAP")
    require(row["order"] == collector.arm_order(row["preprocess_priority"]), "UNVERIFIED_EXECUTION_ORDER")
    if snapshot["status"] == "PREPROCESS_PROVEN":
        require(row["status"] == "PREPROCESS_PROVEN" and row["features"] is None, "BAD_PREPROCESS_PROOF_STRATUM")
    else:
        expected = "READY" if not spec["gaps"] or row["gap_bucket"] in spec["gaps"] else "FILTERED_GAP"
        require(row["status"] == expected and row["features"] == compute_features(snapshot) and
                isfinite(row["feature_wall_seconds"]) and row["feature_wall_seconds"] >= 0,
                "PRE_ROUTE_FEATURE_OR_SELECTION_MISMATCH")


def check_pair(pair, pre, attempts, spec):
    require(pre["status"] == "READY", "PAIR_WITHOUT_ROUTE_ELIGIBLE_SNAPSHOT")
    require(set(attempts) == set(ALGORITHMS), "MISSING_EXACT_ATTEMPT")
    snapshot = pre["snapshot"]
    cap = spec["solver_cap_seconds"]
    observations = {}
    for name in ALGORITHMS:
        arm = attempts[name]
        require(arm["status"] in ("PROVEN", "TIME_LIMIT"), f"EXACT_SOLVER_ERROR:{name}")
        native = arm["native"]
        diag = native["diagnostics"]
        require(all(type(job) is int for job in native["witness"]) and type(native["UB"]) is int and
                type(native["optimality_proven"]) is bool, "INVALID_EXACT_WITNESS_OR_STATUS")
        require(arm["solver_cap_seconds"] == cap and native["final_cap_seconds"] == cap and
                diag["memory_limit_bytes"] == spec["memory_limit_bytes_per_worker"] and
                0 < diag["native_cap_seconds"] <= cap, "MISMATCHED_SOLVER_CAP_OR_CONFIGURATION")
        require(native["termination_reason"] in (("TREE_COMPLETE",) if arm["status"] == "PROVEN" else ("TIME_LIMIT",)),
                "INVALID_TERMINATION_PROVENANCE")
        require(diag["watchdog"] in (None, "TIME_LIMIT") and
                (diag["watchdog"] is not None or diag["exit_code"] == 0), "INVALID_WATCHDOG_OR_EXIT")
        checked = collector.validate_arm(native, snapshot, name, cap)
        require(checked["status"] != "ERROR", checked["error_reason"])
        if spec.get("campaign_format") in (2, 3, 4):
            checked["timeout_origin"] = ("EXTERNAL_WATCHDOG" if diag["watchdog"] == "TIME_LIMIT" else "NATIVE"
                                         ) if arm["status"] == "TIME_LIMIT" else None
        require(arm == checked, "EXACT_ATTEMPT_METADATA_MISMATCH")
        observations[name] = arm
    diagnostics = [observations[name]["native"]["diagnostics"] for name in ALGORITHMS]
    require(isclose(diagnostics[0]["native_cap_seconds"], diagnostics[1]["native_cap_seconds"], abs_tol=1e-6),
            "MISMATCHED_NATIVE_CAP")
    pi, pe = (observations[name]["native"] for name in ALGORITHMS)
    for proven, other in ((pi, pe), (pe, pi)):
        if proven["status"] == "PROVEN":
            require(other["valid_LB"] <= proven["optimal_objective"] <= other["UB"],
                    "HARD_ERROR_INCONSISTENT_PROOF_OBJECTIVE_OR_BOUND")
    expected = collector.make_pair(pre, observations, spec)
    if spec.get("campaign_format") in (2, 3, 4):
        expected.update(paired_tier=spec["paired_caps_seconds"].index(cap), pipeline_variant=spec["pipeline_variant"])
    require(pair == expected, "PAIRED_RECORD_MISMATCH")
    return observations


def index_unique(rows, key, excluded):
    result, conflicts = {}, set()
    for row in rows:
        identity = key(row)
        if identity in result:
            conflict = result[identity] != row
            excluded(row, "CONFLICTING_RETRY" if conflict else "DUPLICATE_RETRY")
            if conflict:
                conflicts.add(identity)
        else:
            result[identity] = row
    for identity in conflicts:
        del result[identity]
    return result


def read_source(directory, ledger_path, overrides):
    state, streams, files, malformed = archive(directory, ledger_path)
    spec = state["config"]
    name = str(directory)
    issues, events, pairs = [dict(row, source=name) for row in malformed], [], []
    pre_index = {row.get("key"): row.get("instance_id") for row in streams[PRE]}

    def omit(row, reason, stream):
        issues.append(dict(source=name, stream=stream, key=row.get("key"), algorithm=row.get("algorithm"),
                           instance_id=row.get("instance_id") or pre_index.get(row.get("key")), reason=str(reason)))

    counts = Counter(attempted_preprocessing=files[PRE]["rows"], committed_attempts=files[ARMS]["rows"],
                     complete_pair_rows=files[PAIRS]["rows"], status_records=files[CUTS]["rows"],
                     malformed_committed_rows=len(malformed),
                     unusable_pair_rows=sum(row.get("event") == "UNUSABLE_PAIR" for row in streams[CUTS]),
                     spent_wall_seconds=state["budget"]["spent_seconds"], invocations=state["invocation"],
                     budget_limit_seconds=state["budget"]["limit_seconds"],
                     interrupted_phases=sum(row.get("event") == "INTERRUPTED_BEFORE_COMMIT" for row in streams[CUTS]))
    for row in streams[CUTS]:
        counts[f"event_{row.get('event')}"] += 1
    for row in streams[ARMS]:
        observation = row["observation"]
        counts[f"{row['algorithm']}_{observation.get('status') if isinstance(observation, dict) else 'INVALID'}"] += 1
        if "tier" in row and isinstance(observation, dict):
            counts[f"tier_{row['tier']}_{observation.get('status')}"] += 1
    try:
        require(spec is not None, "NO_COMMITTED_SPECIFICATION")
        registry, eligible, roster = authenticate(directory, spec, files, overrides)
    except (KeyError, TypeError, ValueError, OSError) as error:
        omit({}, error, "source")
        return dict(source=name, **counts), files, issues, events, pairs, [], {}
    plan = {row["instance_id"]: row for row in roster}
    counts.update(Counter(row["status"] for row in roster))
    counts["candidate_catalog"] = len(roster)
    pre = index_unique(streams[PRE], lambda row: row["key"], lambda row, reason: omit(row, reason, PRE))
    tiered = spec.get("campaign_format") in (2, 3, 4)
    arms = defaultdict(dict)
    unique = index_unique(streams[ARMS], lambda row: (row["key"], row["algorithm"]),
                          lambda row, reason: omit(row, reason, ARMS)) if not tiered else {}
    for (key, policy), row in unique.items():
        if policy not in ALGORITHMS:
            omit(row, "UNKNOWN_SOLVER_ACTION", ARMS)
        elif not isinstance(row["observation"], dict):
            omit(row, "INVALID_EXACT_OBSERVATION", ARMS)
        elif key in pre:
            arms[key][policy] = row["observation"]
        else:
            omit(row, "ORPHAN_EXACT_ATTEMPT", ARMS)
    full = index_unique(streams[PAIRS], lambda row: row["key"], lambda row, reason: omit(row, reason, PAIRS))
    histories = defaultdict(list)
    partition_by_id = {}
    if tiered:
        partition = files["development_partition.json"]["partition"]["assignments"]
        partition_by_id = {row["original_id"]: row["model_split"] for row in partition}
        for entry in streams[ARMS]:
            if entry["key"] not in pre:
                omit(entry, "ORPHAN_EXACT_ATTEMPT", ARMS)
            else:
                histories[entry["key"]].append(entry)
    failed = {row.get("key"): row for row in streams[CUTS] if row.get("event") == "UNUSABLE_PAIR"}
    p_id = protocol(spec)
    for key, row in pre.items():
        try:
            check_pre(row, registry, eligible, plan, spec)
            meta = dict(source=name, protocol=p_id, paired=False, **{k: row[k] for k in
                        ("instance_id", "family", "n_jobs", "status", "gap_bucket", "fingerprint", "split")})
        except (KeyError, TypeError, ValueError) as error:
            omit(row, error, PRE)
            continue
        counts[row["status"]] += 1
        snapshot = row["snapshot"]
        counts["route_eligible"] += bool(snapshot and snapshot["status"] == "ROUTE_ELIGIBLE")
        counts["without_full_pair"] += row["status"] == "READY" and key not in full and key not in failed
        meta.update(snapshot=snapshot, attempts=arms[key], features=row["features"])
        if tiered:
            meta["model_split"] = partition_by_id[row["instance_id"]]
        events.append(meta)
        if key in failed:
            issue = failed[key]
            reasons = sorted({a["error_reason"] for a in issue.get("arms", {}).values() if a.get("error_reason")})
            omit(row, f"UNUSABLE_PAIR:{','.join(reasons)}", CUTS)
        if tiered and row["status"] == "READY" and key not in failed:
            try:
                history = histories[key]
                replayed = []
                for entry in history:
                    require(entry["algorithm"] in ALGORITHMS and entry["checkpoint_mode"] == "CLEAN_SNAPSHOT_REPLAY"
                            and entry["worker_sha256"] == spec["worker_sha256"] and
                            entry["pipeline_variant"] == spec["pipeline_variant"], "INVALID_ARM_PROVENANCE")
                    require(state_for(row, tier_index(replayed, spec["paired_caps_seconds"]), spec["paired_caps_seconds"])
                            == (entry["tier"], entry["algorithm"], entry["attempt"]), "INVALID_ARM_DISPATCH_ORDER")
                    replayed.append(entry)
                latest = tier_index(replayed, spec["paired_caps_seconds"])
                pending = state_for(row, latest, spec["paired_caps_seconds"])
                current = None
                for tier in range(len(spec["paired_caps_seconds"])):
                    saved = latest.get((key, tier), {})
                    if not saved:
                        continue
                    if tier:
                        prior = latest[(key, tier-1)]
                        require(set(prior) == set(ALGORITHMS) and all(
                            e["observation"]["status"] == "TIME_LIMIT" for e in prior.values()), "UNJUSTIFIED_ESCALATION")
                    meta["attempts"] = {name: e["observation"] for name, e in saved.items()}
                    if set(saved) != set(ALGORITHMS) or any(e["observation"]["status"] == "ERROR" for e in saved.values()):
                        continue
                    local_spec = cap_spec(spec, tier)
                    pair = collector.make_pair(row, meta["attempts"], local_spec)
                    pair.update(paired_tier=tier, pipeline_variant=spec["pipeline_variant"])
                    checked = check_pair(pair, row, meta["attempts"], local_spec)
                    current = pair, checked, local_spec
                if key in full:
                    require(pending is None and current and full[key] == current[0], "FINAL_TIER_MISMATCH")
                if current:
                    pair, checked, local_spec = current
                    meta.update(protocol=protocol(local_spec), paired=True, pair_finalized=key in full)
                    pairs.append((meta, pair, checked, local_spec))
            except (AssertionError, KeyError, TypeError, ValueError) as error:
                omit(row, error, PAIRS)
            continue
        if key in full:
            try:
                require(key not in failed, "CONFLICTING_PAIR_OUTCOME")
                observations = check_pair(full[key], row, arms[key], spec)
            except (KeyError, TypeError, ValueError) as error:
                omit(row, error, PAIRS)
                continue
            pairs.append((meta, full[key], observations, spec))
            meta["paired"] = True
    for key in full.keys() - pre.keys():
        omit(full[key], "ORPHAN_PAIR", PAIRS)
    counts["double_timeout_exact_wall_seconds"] = sum(
        sum(a["observed_wall_seconds"] for a in observations.values())
        for _, _, observations, _ in pairs if all(a["status"] == "TIME_LIMIT" for a in observations.values()))
    counts["valid_pair_rows"] = len(pairs)
    counts["budget_limited_observation_rows"] = sum(not r[0].get("pair_finalized", True) for r in pairs)
    counts["valid_terminal_pair_rows"] = counts["valid_pair_rows"]-counts["budget_limited_observation_rows"]
    source = dict(source=name, protocol=p_id, specification_sha256=spec["sha256"], stop_reason=state["stop_reason"],
                  pipeline_variant=spec.get("pipeline_variant", cbb.VARIANT),
                  bounded_pilot_limits=spec["max_originals"] <= 12 and state["budget"]["limit_seconds"] <= 180,
                  **counts)
    return source, files, issues, events, pairs, roster, registry["folds"]
