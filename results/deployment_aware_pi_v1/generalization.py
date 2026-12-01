"""Audit validation composition and compare teacher agreement with solver outcomes."""

from collections import Counter, defaultdict
import math
import os

import numpy as np

from audit import OUT, freeze, read
from collection import ROSTERS
from train import METHODS, SEEDS, materialized_dataset, students


def correlation(left, right):
    if len(left) < 3 or len(set(left)) < 2 or len(set(right)) < 2:
        return None
    return float(np.corrcoef(left, right)[0, 1])


def main():
    os.environ["OMP_NUM_THREADS"] = "1"
    roster = read(ROSTERS)["cohorts"]
    splits, _ = materialized_dataset()
    output = {}
    validation_routes = {}
    for split, rows in splits.items():
        accepted = Counter(row.instance for row in rows)
        instance_meta = {row["instance_id"]: row for row in roster[split]}
        routes = Counter()
        families = Counter()
        sizes = Counter()
        gaps = Counter()
        r_parents = defaultdict(Counter)
        for row in rows:
            r_parents[len(row.remaining)][row.instance] += 1
        for name, groups in accepted.items():
            snapshot = read(OUT / f"dataset/deployment_aware_optimized/{split}/{name}/preprocess.json")["snapshot"]
            routes[snapshot["baseline_route"]] += groups
            gaps[snapshot["gap"]] += groups
            families[instance_meta[name]["family"]] += groups
            sizes[instance_meta[name]["n_jobs"]] += groups
            if split == "validation":
                validation_routes[name] = (snapshot["gap"], snapshot["baseline_route"])
        output[split] = dict(groups=len(rows), originals=len(accepted), families=families, original_sizes=sizes,
                             baseline_routes=routes, routing_gaps=gaps, top_originals=accepted.most_common(10),
                             by_r={str(r): {"parents": len(counts), "groups": counts.total(),
                                            "largest_parent_share": max(counts.values())/counts.total()}
                                   for r, counts in r_parents.items()})
    metrics = []
    correlations = []
    states = splits["validation"]
    for method, arm in zip(METHODS, ("C3", "C4")):
        for seed in SEEDS:
            root = OUT / f"models/deployment_aware/{method}/seed_{seed}"
            model, scaler = students.load_models(destination=root / read(root / "complete.json")["attempt"],
                                                  methods=(method,))[method]
            chosen, _ = students.actions(method, states, model, scaler)
            buckets = defaultdict(list)
            for state, decision in zip(states, chosen):
                costs = dict(zip(state.remaining, state.q))
                best = min(costs.values())
                hit = decision in costs and costs[decision] == best
                regret = float(costs[decision] - best)
                buckets["remaining", len(state.remaining)].append((hit, regret))
                buckets["family", state.family].append((hit, regret))
                buckets["size", len(state.prefix) + len(state.remaining)].append((hit, regret))
                buckets["original", state.instance].append((hit, regret))
                gap, route = validation_routes[state.instance]
                buckets["routing_gap", gap].append((hit, regret))
                buckets["baseline_route", route].append((hit, regret))
            per_case = {}
            for (dimension, value), sample in buckets.items():
                count = len(sample)
                hit = float(sum(item[0] for item in sample) / count)
                regret = sum(item[1] for item in sample) / count
                metrics.append(dict(model=method, seed=seed, dimension=dimension, value=value,
                                    groups=count, hit_rate=hit, mean_absolute_regret=regret))
                if dimension == "original":
                    per_case[value] = (hit, regret)
            if seed != 42:
                continue
            observed = []
            for name, (agreement, regret) in per_case.items():
                folder = OUT / "evaluation/validation" / name
                if not all((folder / f"{a}.json").is_file() for a in ("C0", arm)):
                    continue
                reference, proposed = (read(folder / f"{a}.json") for a in ("C0", arm))
                if reference["native"]["status"] != "PROVEN" or proposed["native"]["status"] != "PROVEN":
                    continue
                elapsed = [row["diagnostics"]["wall_seconds"] for row in (reference, proposed)]
                observed.append((agreement, regret, math.log(elapsed[0] / elapsed[1])))
            x, y, z = zip(*observed) if observed else ((), (), ())
            correlations.append(dict(model=method, joint_proofs=len(observed),
                hit_vs_log_runtime_speedup=correlation(x,z), regret_vs_log_runtime_speedup=correlation(y,z)))
    freeze(OUT / "tables/generalization.json", dict(composition=output, validation_metrics=metrics,
           original_level_correlations=correlations,
           limitation="Teacher labels end at r=13. Native decision parity above r=13 does not establish accuracy there."))


if __name__ == "__main__":
    main()
