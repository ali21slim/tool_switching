"""Censor-aware descriptive metrics for authenticated Router E11 observations."""

from collections import Counter, defaultdict
import math
from random import Random
from statistics import fmean

from paired_metrics import FEATURES, percentile

EPSILON = 1e-12
REGRET_CUTS = (0, 1, 10, 60)
DELTAS = range(13)
BOOTSTRAP_MIN = 30
BOOTSTRAP_REPEATS = 2000


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def metrics(meta, pair, observations, spec):
    snapshot = meta["snapshot"]
    result = {k: meta[k] for k in ("source", "protocol", "instance_id", "family", "n_jobs", "split",
                                  "fingerprint", "gap_bucket")}
    result.update(snapshot_sha256=snapshot["sha256"], specification_sha256=spec["sha256"],
                  worker_sha256=spec["worker_sha256"], solver_cap_seconds=spec["solver_cap_seconds"],
                  pipeline_variant=snapshot["variant"], solver_commit=spec.get("solver_commit"),
                  model_split=meta.get("model_split", "train"), pair_finalized=meta.get("pair_finalized", True),
                  replicate_id=pair.get("replicate_id"), t_pre=pair["t_pre"],
                  collection_seconds=pair["collection_service_seconds"], baseline=pair["baseline_choice"],
                  timing_eligible=pair["timing_eligible"], gap=snapshot["gap"], UB=snapshot["UB"], LB=snapshot["LB"],
                  m_tools=snapshot["instance"]["m"], capacity=snapshot["instance"]["c"],
                  HGS_used=pair["features"]["hgs_invoked"], sharing=pair["features"]["compatible_pair_fraction"],
                  order="/".join(pair["order"]), proof_comparison=pair["proof_comparison"])
    for key, stage in snapshot["stages"].items():
        result[f"{key}_status"] = stage["status"]
        result[f"{key}_wall_seconds"] = stage["wall_seconds"]
    for name, observation in observations.items():
        native, state = observation["native"], observation["status"]
        diagnostic = native["diagnostics"]
        result.update({f"{key}_{name}": value for key, value in dict(
            status=state, T=pair[f"T_{name}"], charge=pair[f"charged_cost_{name}"],
            observed_wall=observation["observed_wall_seconds"], nodes=native.get("nodes"),
            UB=native["UB"], LB=native["valid_LB"], objective=native["optimal_objective"],
            native_wall=native.get("wall_seconds"), native_cap=diagnostic["native_cap_seconds"],
            effective_cap=diagnostic["effective_watchdog_cap_seconds"], watchdog=diagnostic["watchdog"],
            reason=native["termination_reason"], censored=pair[f"censored_{name}"],
            partial_telemetry=observation["partial_telemetry"]).items()})
    pi, pe = (result[f"charge_{name}"] for name in ("PI", "PE"))
    base = result["baseline"]
    opposite = "PI" if base == "PE" else "PE"
    choice = "TIE" if pi == pe else ("PI" if pi < pe else "PE")
    current, oracle = result[f"charge_{base}"], min(pi, pe)
    proofs = sum(result[f"status_{name}"] == "PROVEN" for name in ("PI", "PE"))
    baseline_proof = result[f"status_{base}"] == "PROVEN"
    regret = current - oracle
    return dict(result, charge_baseline=current, charge_oracle=oracle, cap_choice=choice,
                proof_choice=pair["winner_proof"], proofs=proofs, baseline_proof=baseline_proof,
                oracle_proof=proofs > 0, extra_proof=(proofs > 0 and not baseline_proof),
                routing_disagreement=None if choice == "TIE" else choice != base,
                identifiable=choice != "TIE" and proofs > 0, cap_regret=regret,
                cost_base=pair["t_pre"] + current, cost_oracle_cap=pair["t_pre"] + oracle,
                cap_oracle_gain=regret / max(EPSILON, pair["t_pre"] + current),
                final_gain=regret / max(EPSILON, current),
                opposite_effect_seconds=current - result[f"charge_{opposite}"])


def distribution(values):
    values = sorted(v for v in values if v is not None)
    if not values:
        return dict(n=0, mean=None, p50=None, p90=None, p95=None, max=None)
    return dict(n=len(values), mean=fmean(values), p50=percentile(values, .50),
                p90=percentile(values, .90), p95=percentile(values, .95), max=values[-1])


def aggregate(rows):
    scores = [row for row in rows if row["identifiable"]]
    full_base = sum(row["cost_base"] for row in rows)
    full_oracle = sum(row["cost_oracle_cap"] for row in rows)
    final_base = sum(row["charge_baseline"] for row in rows)
    final_oracle = sum(row["charge_oracle"] for row in rows)
    regret = sum(row["cap_regret"] for row in rows)
    proof_states = Counter((row["status_PI"], row["status_PE"]) for row in rows)
    return dict(n=len(rows), informative=len(scores),
                strict_proof_preferences=sum(row["proof_choice"] in ("PI", "PE") for row in rows),
                baseline_agrees=sum(not row["routing_disagreement"] for row in scores),
                baseline_disagrees=sum(row["routing_disagreement"] for row in scores),
                cap_ties=sum(row["cap_choice"] == "TIE" for row in rows),
                jointly_proven_ties=sum(row["proof_choice"] == "TIE" for row in rows),
                unknown_proof_winner=proof_states["TIME_LIMIT", "TIME_LIMIT"],
                both_proven=proof_states["PROVEN", "PROVEN"], PI_only=proof_states["PROVEN", "TIME_LIMIT"],
                PE_only=proof_states["TIME_LIMIT", "PROVEN"], neither_proven=proof_states["TIME_LIMIT", "TIME_LIMIT"],
                baseline_PE=sum(row["baseline"] == "PE" for row in rows),
                baseline_PI=sum(row["baseline"] == "PI" for row in rows),
                baseline_proofs=sum(row["baseline_proof"] for row in rows), oracle_proofs=sum(row["oracle_proof"] for row in rows),
                extra_proofs=sum(row["extra_proof"] for row in rows), regret_seconds=regret,
                end_to_end_baseline_seconds=full_base, end_to_end_oracle_seconds=full_oracle,
                end_to_end_gain=ratio(regret, full_base), final_baseline_seconds=final_base,
                final_oracle_seconds=final_oracle, final_gain=ratio(regret, final_base),
                **{f"regret_gt_{cut}s": sum(row["cap_regret"] > cut for row in rows) for cut in REGRET_CUTS},
                **{f"regret_{key}": value for key, value in distribution(r["cap_regret"] for r in rows).items()})


def groups(events, rows):
    slices = defaultdict(lambda: ([], []))
    for event in events:
        snapshot = event["snapshot"]
        features = event["features"] or {}
        dimensions = dict(all="all", family=event["family"], n_jobs=event["n_jobs"],
                          family_n=f'{event["family"]}/{event["n_jobs"]}', gap_bucket=event["gap_bucket"])
        if snapshot:
            dimensions.update(gap=snapshot["gap"], UB=snapshot["UB"], LB=snapshot["LB"],
                              m_tools=snapshot["instance"]["m"], capacity=snapshot["instance"]["c"],
                              baseline=snapshot["baseline_route"] or "PREPROCESS_PROVEN",
                              HGS_used=snapshot["stages"]["HGS"]["status"] not in ("NOT_RUN", "NOT_REQUIRED"))
            dimensions.update({f"{key}_status": s["status"] for key, s in snapshot["stages"].items()})
            if features:
                sharing = features["compatible_pair_fraction"]
                dimensions["sharing"] = f"{math.floor(sharing * 4)}/4" if sharing < 1 else "1"
        for group, value in dimensions.items():
            slices[event["protocol"], group, str(value)][0].append(event)
        if event["analysis_key"] in rows:
            for group, value in dimensions.items():
                slices[event["protocol"], group, str(value)][1].append(rows[event["analysis_key"]])
    for (protocol, stratum, value), (originals, pairs) in sorted(slices.items()):
        statuses = Counter(event["status"] for event in originals)
        yield dict(protocol=protocol, stratum=stratum, value=value, attempted_originals=len(originals),
                   preprocess_proven=statuses["PREPROCESS_PROVEN"], preprocess_error=statuses["ERROR"],
                   preprocess_timeout=statuses["TIME_LIMIT"], route_eligible=statuses["READY"]+statuses["FILTERED_GAP"],
                   filtered_gap=statuses["FILTERED_GAP"], exact_arm_errors=sum(
                       a["status"] == "ERROR" for event in originals for a in event["attempts"].values()),
                   route_eligible_without_comparable_pair=statuses["READY"]+statuses["FILTERED_GAP"]-len(pairs),
                   **aggregate(pairs))


def sweep(protocol, rows):
    for delta in DELTAS:
        choices = [(row, "PE" if row["gap"] <= delta else "PI") for row in rows]
        final = sum(row[f"charge_{action}"] for row, action in choices)
        total = final + sum(row["t_pre"] for row in rows)
        yield dict(protocol=protocol, delta=delta, n=len(rows), chosen_PE=sum(a == "PE" for _, a in choices),
                   chosen_PI=sum(a == "PI" for _, a in choices), end_to_end_seconds=total, final_seconds=final,
                   proofs=sum(row[f"status_{action}"] == "PROVEN" for row, action in choices),
                   scope="TRAIN_DESCRIPTIVE")


def correlation(values):
    if len(values) < 2:
        return None
    xs, ys = zip(*values)
    x_mean, y_mean = fmean(xs), fmean(ys)
    denominator = math.sqrt(sum((x-x_mean)**2 for x in xs) * sum((y-y_mean)**2 for y in ys))
    return ratio(sum((x-x_mean)*(y-y_mean) for x, y in values), denominator)


def associations(protocol, rows, features):
    targets = {
        "log_PE_over_PI_joint_proof": lambda r: math.log(r["T_PE"]/r["T_PI"])
        if r["proofs"] == 2 and min(r["T_PE"], r["T_PI"]) > 0 else None,
        "cap_prefers_PE": lambda r: float(r["cap_choice"] == "PE") if r["identifiable"] else None,
        "cap_regret_seconds": lambda r: r["cap_regret"],
    }
    for target, score in targets.items():
        ys = [score(row) for row in rows]
        for name in FEATURES:
            xs = [features[(row["protocol"], row["fingerprint"])][name] for row in rows]
            values = [(x, y) for x, y in zip(xs, ys) if type(x) in (float, int, bool) and y is not None]
            missing = sum(y is not None and type(x) not in (float, int, bool) for x, y in zip(xs, ys))
            method = "NUMERIC_OR_BOOLEAN"
            if FEATURES[name][0] == "category":
                method = "CATEGORY_ONE_VS_REST"
                categories = sorted({x for x in xs if isinstance(x, str)}) or [None]
            else:
                categories = [None]
            for category in categories:
                measured = values
                omitted = missing
                if method == "CATEGORY_ONE_VS_REST":
                    measured = [(float(x == category), y) for x, y in zip(xs, ys)
                                if isinstance(x, str) and y is not None]
                    omitted = sum(y is not None and not isinstance(x, str) for x, y in zip(xs, ys))
                yield dict(protocol=protocol, feature=name, target=target, method=method, category=category,
                           n_total=len(rows), n_defined=len(measured), feature_missing=omitted,
                           target_unavailable=ys.count(None), both_censored=sum(r["proofs"] == 0 for r in rows),
                           proof_ties=sum(r["proof_choice"] == "TIE" for r in rows), pearson=correlation(measured))


def bootstrap(rows, seed=42):
    """Return percentile intervals by independent original within a common measurement protocol."""
    if len(rows) < BOOTSTRAP_MIN:
        return {}
    random = Random(seed)
    values = defaultdict(list)
    for _ in range(BOOTSTRAP_REPEATS):
        sample = random.choices(rows, k=len(rows))
        stats = aggregate(sample)
        for name, value in dict(end_to_end_gain=stats["end_to_end_gain"],
                                baseline_agreement=ratio(stats["baseline_agrees"], stats["informative"]),
                                extra_proof_fraction=ratio(stats["extra_proofs"], len(rows))).items():
            if value is not None:
                values[name].append(value)
    return {name: dict(low=percentile(sorted(series), .025), high=percentile(sorted(series), .975), draws=len(series))
            for name, series in values.items() if len(series) >= .95 * BOOTSTRAP_REPEATS
            and (name != "baseline_agreement" or sum(row["identifiable"] for row in rows) >= BOOTSTRAP_MIN)}
