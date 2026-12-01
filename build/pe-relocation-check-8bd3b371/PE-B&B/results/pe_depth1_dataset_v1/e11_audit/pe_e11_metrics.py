"""State-weighted PE summaries and CPU-only rank analysis."""
from collections import Counter, defaultdict
from functools import lru_cache
import math

THRESHOLDS = (0, 5, 10, 25, 50)
NEAR = (0, 5, 10, 20)
DEPTH_BINS = ("1", "2-4", "5-6", "7-10", "11-13", "14+")
STATE_ONLY = {"n", "m", "c", "prefix_length", "r", "prefix_objective", "parent_l4",
              "incumbent_objective", "root_l4"}


def depth_bin(r):
    return next((name for upper, name in zip((1, 4, 6, 10, 13), DEPTH_BINS) if r <= upper), "14+")


def bucket(value):
    if value is None:
        return "UNAVAILABLE"
    return next(name for upper, name in ((0, "<=0"), (2, "1-2"), (5, "3-5"), (10, "6-10"),
                                         (math.inf, "11+")) if value <= upper)


def quantities(costs, baseline_index):
    best = min(costs)
    baseline = costs[baseline_index] if baseline_index is not None else None
    peak = max(costs)
    count = len(costs)
    gain = (baseline - best) / max(1, baseline) if baseline is not None else None
    second = sorted(costs)[1] if count >= 2 else None
    result = dict(candidate_count=count, q_star=best, q_pe=baseline, q_max=peak,
                  candidate_range=peak - best, gain=gain, all_equal=best == peak,
                  pe_agrees=(baseline == best) if baseline is not None else None,
                  baseline_strictly_suboptimal=(baseline > best) if baseline is not None else None,
                  second_gap=(second - best) / max(1, best) if second is not None else None)
    for percent in NEAR:
        near = sum(100 * q <= (100 + percent) * best for q in costs)
        result[f"near_{percent}_count"] = near
        result[f"near_{percent}_fraction"] = near / count
    result["exact_ties"] = result["near_0_count"]
    result["multiple_minimizers"] = result["exact_ties"] > 1
    for percent in THRESHOLDS:
        result[f"gain_gt_{percent}"] = ((baseline - best) * 100 > percent * max(1, baseline)
                                       if baseline is not None else None)
    return result


@lru_cache(maxsize=16384)
def centered_ranks(values):
    """Average ranks for ties, represented at twice scale to keep dot products exact."""
    order = sorted(range(len(values)), key=values.__getitem__)
    ranks = [0] * len(values)
    i = 0
    while i < len(order):
        end = i + 1
        while end < len(order) and values[order[end]] == values[order[i]]:
            end += 1
        rank = i + end - len(values)
        for j in order[i:end]:
            ranks[j] = rank
        i = end
    return tuple(ranks), sum(rank * rank for rank in ranks)


def spearman(feature, costs):
    if len(costs) < 3:
        return None, "fewer_than_three"
    ys, yvar = centered_ranks(tuple(costs))
    if not yvar:
        return None, "constant_cost"
    xs, xvar = centered_ranks(tuple(feature))
    if not xvar:
        return None, "constant_feature"
    return sum(x * y for x, y in zip(xs, ys)) / math.sqrt(xvar * yvar), None


def quantile(sorted_values, p):
    pos = (len(sorted_values) - 1) * p
    left = int(pos)
    lo, hi = sorted_values[left], sorted_values[min(left + 1, len(sorted_values) - 1)]
    return lo if pos == left else lo + (pos - left) * (hi - lo)


def summary(values, name, total, *, distribution=False, percentiles=(10, 50, 90), tally=False):
    values = [value for value in values if value is not None]
    n = len(values)
    total_value = sum(values) if n else None
    out = {f"{name}_defined": n, f"{name}_undefined": total - n,
           f"{name}_mean": total_value / n if n else None}
    if tally:
        out[f"{name}_sum"] = total_value
    if distribution:
        values.sort()
        ordered = values
        out[f"{name}_min"] = ordered[0] if n else None
        out[f"{name}_max"] = ordered[-1] if n else None
        for p in percentiles:
            out[f"{name}_p{p}"] = quantile(ordered, p / 100) if n else None
    return out


DISTRIBUTIONS = ("q_pe", "q_star", "q_max", "candidate_range", "candidate_count", "gain", "second_gap",
                 "exact_ties", "incumbent_minus_m_minus_c", "incumbent_minus_root_l4",
                 "first_absolute_reference_rank", "earliest_minimizer_rank")
RATES = ("pe_agrees", "baseline_strictly_suboptimal", "multiple_minimizers", "all_equal",
         "overlap_first_matches_min", *(f"gain_gt_{p}" for p in THRESHOLDS))
NEAR_FIELDS = tuple(f"near_{p}_{v}" for p in NEAR for v in ("count", "fraction"))


def describe_states(rows):
    out = dict(states=len(rows), originals=len({row["original_instance_id"] for row in rows}))
    for name in DISTRIBUTIONS + RATES + NEAR_FIELDS:
        out.update(summary((row.get(name) for row in rows), name, len(rows),
                           distribution=name in DISTRIBUTIONS,
                           tally=name in {"q_pe", "q_star"} or name in RATES))
    return out


def affiliations(row, *, observed_source=False):
    groups = [("overall", "all"), ("r", row["r"]),
              ("r_bin", depth_bin(row["r"])), ("n", row["n"]), ("family", row["family"]),
              ("n_r", f"{row['n']}/{row['r']}"), ("trajectory_source", row["trajectory_source"]),
              ("original", row["original_instance_id"]), ("trace", row["trajectory_id"])]
    for cohort in ([row["cohort"]] if observed_source else row["cohorts"]):
        groups.extend([("cohort", cohort), ("cohort_r", f"{cohort}/{row['r']}")])
    sources = [row["source"]] if observed_source else row["sources"]
    for source in sources:
        groups.extend([("source", source), ("source_parent", f"{source}/{row['original_instance_id']}"),
                       ("source_r", f"{source}/{row['r']}")])
    for field, dimension in (("incumbent_minus_m_minus_c", "incumbent_ub_minus_m_minus_c"),
                             ("incumbent_minus_root_l4", "incumbent_ub_minus_root_l4")):
        if field in row:
            groups.append((dimension, bucket(row[field])))
    for field, dimension in (("first_absolute_reference_rank", "first_absolute_reference_rank"),
                             ("earliest_minimizer_rank", "earliest_minimizer_rank_outcome")):
        if field in row:
            groups.append((dimension, row[field] if row[field] is not None else "UNAVAILABLE"))
    return groups


def describe_attempts(rows):
    count = len(rows)
    censored = sum(row["archive_stream"] == "censored_labels.jsonl" for row in rows)
    out = dict(attempted=count, completed_records=count - censored, censored=censored,
               censor_rate=censored / count if count else None, censor_rate_defined=count,
               censor_rate_undefined=0, attempted_candidates_observed=sum(row["probes"] for row in rows),
               unproven_candidates_observed=sum(row["unproven_probes"] for row in rows),
               attempts_with_candidate_counts=sum(row["probe_counts_available"] for row in rows))
    for name in ("r", "native_vector_wall_s", "worker_vector_wall_s", "vector_cap_usage",
                 "complete_vector_wall_s", "censored_vector_wall_s", "native_search_cpu_s",
                 "wall_per_probe_s", "cpu_per_probe_s"):
        out.update(summary((row.get(name) for row in rows), f"attempt_{name}", count, distribution=True,
                           percentiles=(50, 75, 90, 95), tally=name.endswith("_s")))
    for name in ("native_vector_wall_s", "worker_vector_wall_s"):
        wall = out[f"attempt_{name}_sum"]
        out[f"unique_per_{name}_hour"] = (len({row["state_id"] for row in rows if row["retained"]}) * 3600 / wall
                                          if wall and out[f"attempt_{name}_undefined"] == 0 else None)
    out["cpu_zero_recorded"] = sum(row["native_search_cpu_s"] == 0 for row in rows)
    return out


def make_groups(states, attempts, census):
    state_groups, attempt_groups = defaultdict(list), defaultdict(list)
    selection = defaultdict(Counter)
    run_wall = {row["source"]: row["charged_wall_s"] for row in census}
    for source in census:
        for r, counts in source["depth_selection"].items():
            for group in (("overall", "all"), ("source", source["source"]), ("r", r),
                          ("r_bin", depth_bin(r)), ("source_r", f"{source['source']}/{r}")):
                selection[group].update(counts)
    for name in DEPTH_BINS:
        state_groups["r_bin", name]
    for row in states:
        for group in affiliations(row):
            state_groups[group].append(row)
    for row in attempts:
        for group in affiliations(row, observed_source=True):
            attempt_groups[group].append(row)
    result = []
    for dim, key in sorted(state_groups.keys() | attempt_groups.keys() | selection.keys() | {("overall", "all")},
                           key=lambda item: (item[0], type(item[1]).__name__, item[1])):
        selected = state_groups[dim, key]
        attempts_here = attempt_groups[dim, key]
        charged = None
        if dim == "overall":
            charged = sum(run_wall.values()) if run_wall and all(value is not None for value in run_wall.values()) else None
        if dim == "source":
            charged = run_wall[key]
        result.append(dict(dimension=dim, group=key, **describe_states(selected), **describe_attempts(attempts_here),
                           **selection.get((dim, key), {}),
                           charged_wall_s=charged,
                           unique_per_charged_wall_hour=len(selected) * 3600 / charged if charged else None))
    return result


def feature_category(name):
    if name in STATE_ONLY:
        return "state_only"
    if name == "reference_rank":
        return "published_reference_order"
    if name == "missing_tools":
        return "candidate_incremental_cost_proxy"
    return "tool_requirements_and_overlap"


def feature_summary(states, names):
    output = []
    groups = defaultdict(list, all=states)
    for row in states:
        for cohort in row["cohorts"]:
            groups[cohort].append(row)
    for cohort, rows in groups.items():
        for index, name in enumerate(names):
            reasons = Counter()
            rhos = []
            for row in rows:
                rho, reason = row["correlations"][index]
                if reason:
                    reasons[reason] += 1
                else:
                    rhos.append(rho)
            ordered = sorted(rhos)
            n = len(ordered)
            output.append(dict(cohort=cohort, feature=name, category=feature_category(name), states=len(rows),
                               eligible=n, undefined=len(rows) - n,
                               undefined_fewer_than_three=reasons["fewer_than_three"],
                               undefined_constant_cost=reasons["constant_cost"],
                               undefined_constant_feature=reasons["constant_feature"],
                               median_rho=quantile(ordered, .5) if n else None,
                               median_abs_rho=quantile(sorted(map(abs, ordered)), .5) if n else None,
                               negative_count=sum(x < 0 for x in ordered),
                               negative_fraction=sum(x < 0 for x in ordered) / n if n else None))
    return sorted(output, key=lambda row: (row["cohort"], row["median_abs_rho"] is None,
                                           -(row["median_abs_rho"] or 0), row["feature"]))
