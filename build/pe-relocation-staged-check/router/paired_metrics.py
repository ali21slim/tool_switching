"""Pre-route features and censoring-aware scoring for one PI/PE pair."""

from itertools import combinations
from math import isfinite, sqrt

PROVED, TIMEOUT = "PROVEN", "TIME_LIMIT"
STAT_NAMES = ("min", "mean", "max", "std")
STAGES = ("PE_short", "PIH_short", "HGS")
FEATURES = {
    "n_jobs": ("jobs", "Original dimension"), "m_tools": ("tools", "Declared tool count"),
    "magazine_capacity": ("tools", "Declared magazine capacity"),
    "mean_job_load_ratio": ("fraction", "Mean required tools divided by capacity"),
    "demand_p25": ("fraction", "25th percentile of jobs requiring each tool"),
    "demand_p50": ("fraction", "Median fraction of jobs requiring each tool"),
    "demand_p75": ("fraction", "75th percentile of jobs requiring each tool"),
    "demand_std": ("fraction", "Population standard deviation of tool demand fractions"),
    "compatible_pair_fraction": ("fraction", "Job pairs whose combined requirements fit one magazine"),
    "incumbent_prefix_load_ratio": ("ratio", "Union of first ceil(n/4) incumbent jobs divided by capacity"),
    "incumbent_adjacent_jaccard_mean": ("fraction", "Mean Jaccard overlap along the incumbent"),
    "incumbent_adjacent_union_excess_mean": ("tools", "Mean positive adjacent union minus capacity"),
    "incumbent_compatible_runs": ("runs", "Greedy contiguous segments whose union fits one magazine"),
    "incumbent_compatible_run_mean": ("jobs", "Mean greedy compatible segment length"),
    "incumbent_compatible_run_max": ("jobs", "Longest greedy compatible segment"),
    "UB": ("switches", "Verified incumbent objective"), "LB": ("switches", "Certified global bound"),
    "trivial_m_minus_c": ("tools", "Declared tool count minus capacity"),
    "certified_gap": ("switches", "UB minus certified LB"),
    "published_gap": ("switches", "UB minus declared m-c"),
    "preprocess_wall_seconds": ("seconds", "Preprocessing including worker launch and transport"),
    "hgs_invoked": ("boolean", "HGS executed during preprocessing"),
    "pih_nonexact_rule_used": ("boolean", "PI-H used its non-exact fathoming rule"),
}
for prefix, units, description in (
    ("tools_per_job", "tools", "Required tools per job"),
    ("pair_intersection", "tools", "Intersection across unordered job pairs"),
    ("pair_union", "tools", "Union across unordered job pairs"),
    ("pair_jaccard", "fraction", "Jaccard across unordered job pairs"),
):
    for stat in STAT_NAMES:
        FEATURES[f"{prefix}_{stat}"] = (units, f"{description}, {stat}")
for stage in STAGES:
    for suffix, units, description in (
        ("wall_seconds", "seconds", "Native elapsed wall time"),
        ("cpu_seconds", "seconds", "Native thread CPU time, null if unavailable"),
        ("status", "category", "Observed preprocessing stage status"),
        ("improvement", "switches", "Decrease from entering UB, null without comparable witnesses"),
    ):
        FEATURES[f"{stage}_{suffix}"] = (units, f"{stage}: {description}")


def feature_schema():
    return dict(schema_version=1, inference_boundary="immutable post-preprocessing snapshot",
                normalization=("Features use the stated raw units. Pair statistics and standard deviations "
                               "use the population denominator. Percentiles interpolate sorted tool demands. "
                               "Absent pair sets give zero summaries, and two empty jobs have Jaccard 1."),
                cost="O(n*m + n^2*m) from the instance; no search or incumbent re-evaluation",
                features=[dict(name=name, unit=unit, description=description)
                          for name, (unit, description) in FEATURES.items()],
                report_only=["instance_id", "family", "fingerprint", "split", "parser"])


def percentile(sorted_values, fraction):
    index = fraction * (len(sorted_values) - 1)
    low = int(index)
    high = min(low + 1, len(sorted_values) - 1)
    return sorted_values[low] + (index - low) * (sorted_values[high] - sorted_values[low])


def describe(values):
    if not values:
        return (0, 0., 0, 0.)
    average = sum(values) / len(values)
    return min(values), average, max(values), sqrt(sum((x - average) ** 2 for x in values) / len(values))


def overlap(left, right):
    shared = len(left & right)
    union = len(left) + len(right) - shared
    return shared, union, shared / union if union else 1.


def compute_features(snapshot):
    if snapshot["status"] != "ROUTE_ELIGIBLE":
        raise ValueError("Only a route-eligible snapshot has router features.")
    instance = snapshot["instance"]
    n, m, c = (instance[name] for name in ("n", "m", "c"))
    jobs = [set(t for t, required in enumerate(row) if required) for row in instance["requirements"]]
    loads = [len(job) for job in jobs]
    demand = sorted(sum(row[t] for row in instance["requirements"]) / n for t in range(m))
    pairs = [overlap(left, right) for left, right in combinations(jobs, 2)]
    order = [jobs[j] for j in snapshot["witness"]]
    adjacent = [overlap(left, right) for left, right in zip(order, order[1:])]
    runs, used, length = [], set(), 0
    for job in order:
        if len(used | job) > c:
            runs.append(length)
            used, length = set(), 0
        used.update(job)
        length += 1
    runs.append(length)
    trivial = m - c
    stages = snapshot["stages"]
    hgs = stages["HGS"]
    ub, lb = snapshot["UB"], snapshot["LB"]
    feature = dict(n_jobs=n, m_tools=m, magazine_capacity=c, mean_job_load_ratio=sum(loads) / (n*c),
                   demand_p25=percentile(demand, .25), demand_p50=percentile(demand, .5),
                   demand_p75=percentile(demand, .75), demand_std=describe(demand)[-1],
                   compatible_pair_fraction=sum(u <= c for _, u, _ in pairs) / max(1, len(pairs)),
                   incumbent_prefix_load_ratio=len(set().union(*order[:(n+3)//4])) / c,
                   incumbent_adjacent_jaccard_mean=sum(j for _, _, j in adjacent) / max(1, len(adjacent)),
                   incumbent_adjacent_union_excess_mean=sum(max(0,u-c) for _,u,_ in adjacent) / max(1,len(adjacent)),
                   incumbent_compatible_runs=len(runs), incumbent_compatible_run_mean=n / len(runs),
                   incumbent_compatible_run_max=max(runs), UB=ub, LB=lb, trivial_m_minus_c=trivial,
                   certified_gap=ub-lb, published_gap=ub-trivial,
                   preprocess_wall_seconds=snapshot["preprocessing_wall_seconds"],
                   hgs_invoked=hgs["status"] != "NOT_REQUIRED",
                   pih_nonexact_rule_used=snapshot["PIH_NONEXACT_RULE_USED"])
    for name, values in (("tools_per_job", loads), *(
        (name, [row[i] for row in pairs]) for i, name in enumerate(("pair_intersection", "pair_union", "pair_jaccard"))
    )):
        feature.update({f"{name}_{stat}": value for stat, value in zip(STAT_NAMES, describe(values))})
    previous = None
    for name in STAGES:
        stage = stages[name]
        upper = stage.get("UB")
        entering = stage.get("initial_UB", previous)
        feature.update({f"{name}_wall_seconds": stage["wall_seconds"], f"{name}_cpu_seconds": stage.get("cpu_seconds"),
                        f"{name}_status": stage["status"], f"{name}_improvement":
                        entering - upper if entering is not None and upper is not None else None})
        if upper is not None:
            previous = upper
    return {name: feature[name] for name in FEATURES}


def gap_bucket(gap):
    if gap is None:
        return "undefined"
    for boundary, bucket in ((2, "<=2"), (4, "3-4"), (6, "5-6"), (10, "7-10")):
        if gap <= boundary:
            return bucket
    return ">10"


def pair_targets(arms, cap, preprocess, baseline):
    """Score a pair with validated observations. An error makes the pair unusable."""
    if not isfinite(cap) or cap <= 0 or not isfinite(preprocess) or preprocess < 0 or baseline not in ("PI", "PE"):
        raise ValueError("Invalid scoring budget or baseline")
    status = {a: arms[a]["status"] for a in ("PI", "PE")}
    observed, charged = {}, {}
    for a, state in status.items():
        wall = arms[a]["observed_wall_seconds"]
        if state == PROVED:
            if wall is None or not isfinite(wall) or not 0 <= wall <= cap:
                raise ValueError(f"{a} proof lies outside the common cap")
            observed[a] = wall
            charged[a] = min(wall, cap)
        else:
            observed[a] = None
            charged[a] = cap if state == TIMEOUT else None
    usable = all(cost is not None for cost in charged.values())
    winner, kind = "UNKNOWN", "UNUSABLE_PAIR" if not usable else "BOTH_CENSORED"
    if usable:
        if status["PI"] == status["PE"] == PROVED:
            winner = "TIE" if observed["PI"] == observed["PE"] else min(observed, key=observed.get)
            kind = "BOTH_PROVED"
        elif PROVED in status.values():
            winner = next(a for a in status if status[a] == PROVED)
            kind = "CAP_AWARE_PREFERENCE"
    baseline_cost = charged[baseline] if usable else None
    oracle = min(charged.values()) if usable else None
    return dict(pair_status="OBSERVED_PAIR" if usable else "UNUSABLE_PAIR", proof_comparison=kind,
                winner_proof=winner, T_PI=observed["PI"], T_PE=observed["PE"],
                censored_PI=status["PI"] == TIMEOUT, censored_PE=status["PE"] == TIMEOUT,
                charged_cost_PI=charged["PI"], charged_cost_PE=charged["PE"],
                end_to_end_charged_PI=None if charged["PI"] is None else preprocess+charged["PI"],
                end_to_end_charged_PE=None if charged["PE"] is None else preprocess+charged["PE"],
                baseline_choice=baseline, baseline_charged_cost=baseline_cost, oracle_cap_charged_cost=oracle,
                cap_regret=None if not usable else baseline_cost-oracle,
                charge_tie=charged["PI"] == charged["PE"] if usable else None)
