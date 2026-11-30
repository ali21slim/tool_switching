"""Frozen input policy, PE state encoding and the independent feature implementation."""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
from functools import lru_cache
import hashlib
from pathlib import Path
import sys

PE_PROJECT = Path(__file__).resolve().parents[1]
ROOT = PE_PROJECT.parent
SOURCE = ROOT / "PI-B&B"
sys.path.insert(0, str(SOURCE / "scripts"))

import run_pi_depth1_targeted_11_13 as shared

a1 = shared.a1
PE_ROOT = PE_PROJECT / "results/pe_depth1_dataset_v1"
# The tracked E11 audit is the source for the shared dataset validation rules.
sys.path.insert(0, str(PE_ROOT / "e11_audit"))
DEFAULT_SPLIT = shared.DEFAULT_SPLIT
DEFAULT_EXTENSION = SOURCE / "results/pi_depth1_dataset_v1/online/balanced_15h_v1/training_extension_manifest.json"
DEFAULT_RESERVED = SOURCE / "results/pi_depth1_dataset_v1/reserved_parents.json"
POLICY = "published_pe_depth1_v1"
REFERENCE = "initial_incumbent_or_input_order"
COUNT = "visited_parent_included_before_ktns_bound_or_dominance"
OBJECTIVE = "KTNS_insertions_after_free_initial_loading"
VERSION = "pe_state_candidate_v1"
SCHEMA = dict(version=VERSION, dtype="int64", normalization="none",
              row_order="remaining in published reference order", features=[
    ["n", "Original job count"],
    ["m", "Original tool count"],
    ["c", "Magazine capacity"],
    ["prefix_length", "Number of jobs in the ordered prefix"],
    ["r", "Number of remaining jobs"],
    ["tool_count", "Tools required by this candidate"],
    ["last_job_overlap", "Required tools shared with the last prefix job, zero at root"],
    ["prefix_union_overlap", "Required tools in the union of all prefix job requirements"],
    ["last_magazine_overlap", "Required tools loaded in the prefix-only KTNS last magazine, zero at root"],
    ["missing_tools", "Required tools absent from the prefix-only last magazine"],
    ["reference_rank", "Zero-based rank among remaining jobs in the fixed published reference order"],
    ["remaining_shared_uses", "Sum over required tools of their frequency in other remaining jobs"],
    ["prefix_objective", "KTNS objective of the current prefix"],
    ["parent_l4", "L4 at the branching parent"],
    ["incumbent_objective", "Current feasible incumbent objective before exploring children"],
    ["root_l4", "Distinct used tools minus capacity, floored at zero"],
])
SCHEMA["sha256"] = a1.digest(SCHEMA)
STATE_FIELDS = ("prefix", "remaining", "reference_order", "incumbent_witness", "incumbent_objective",
                "prefix_objective", "parent_bound", "dominance5", "dominance6", "policy",
                "reference_policy", "node_convention", "feature_version")


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def verified_requirements(path, expected_sha):
    contents = path.read_bytes()
    if hashlib.sha256(contents).hexdigest() != expected_sha:
        raise ValueError(f"Instance content differs from its catalog fingerprint: {path}")
    return a1.parse_requirements(contents.decode("ascii"))


def alias_closure(ids, hashes, catalog, aliases):
    found = set(ids)
    seen = set()
    pending = set(hashes)
    for key in found & catalog.keys():
        pending.update(catalog[key]["hashes"])
    while pending:
        value = pending.pop()
        seen.add(value)
        for key in aliases.get(value, ()):
            if key in found:
                continue
            found.add(key)
            pending.update(catalog[key]["hashes"] - seen)
    return found


def frozen_folds(split, benchmark, freeze):
    freeze(benchmark)
    bench = a1.read(benchmark)
    if freeze(split) != bench["input_hashes"][a1.rel(DEFAULT_SPLIT)]:
        raise ValueError("Split does not match the frozen E11 benchmark")
    folds, states = {}, set()
    for row in csv_rows(split):
        key, parent, fold = row["state_id"], row["original_instance_id"], row["split"]
        if (fold not in {"train", "validation", "test"} or key in states
                or folds.setdefault(parent, fold) != fold):
            raise ValueError("Invalid E11 state or conflicting original assignment")
        states.add(key)
    if not folds or {key for key, fold in folds.items() if fold == "test"} != set(bench["original_instances"]):
        raise ValueError("E11 test assignments differ from the frozen benchmark")
    return folds


def parent_catalog(split, extension=None, reserved=None, check=lambda: None):
    """Verify the frozen E11 inputs and explicitly assigned new training originals."""
    evidence = {}
    extension = extension or (DEFAULT_EXTENSION if DEFAULT_EXTENSION.is_file() else None)
    reserved = reserved or (DEFAULT_RESERVED if DEFAULT_RESERVED.is_file() else None)

    def freeze(path):
        digest = a1.sha(path)
        evidence[str(path.resolve())] = digest
        check()
        return digest

    results = SOURCE / "results"
    benchmark = results / "pi_depth1_students_v1/solver_benchmark_manifest.json"
    folds = frozen_folds(split, benchmark, freeze)

    cross = results / "pi_depth1_cross_size_2h_v1"
    freeze(cross / "benchmark_manifest.json")
    cross_manifest = a1.read(cross / "benchmark_manifest.json")
    catalog_file = SOURCE / "data/catalog.csv"
    if (freeze(cross / "cohort.csv") != cross_manifest["cohort_sha256"] or
            freeze(catalog_file) != cross_manifest["catalog_sha256"]):
        raise ValueError("Cross-size cohort or benchmark catalog has changed")
    blocked_ids = {key for key, fold in folds.items() if fold != "train"}
    blocked_hashes = set()
    for name in ("cohort.csv", "cohort_extension.csv", "solver_results.csv"):
        path = cross / name
        freeze(path)
        for row in csv_rows(path):
            blocked_ids.add(row["instance_id"])
            blocked_hashes.update(row[field] for field in ("canonical_sha256", "normalized_sha256",
                                  "ordered_requirements_sha256") if row.get(field))
    old_split = results / "pi_depth1_mlp_campaign_v1/split_manifest.json"
    freeze(old_split)
    old = a1.read(old_split)
    blocked_hashes.update(old["historical_quarantine"])
    blocked_hashes.update(key for key, fold in old["parent_assignments"].items()
                          if fold in {"VALIDATION", "TEST"})
    if reserved:
        freeze(reserved)
        manifest = a1.read(reserved)
        blocked_ids.update(manifest["original_instances"])
        blocked_hashes.update(manifest["fingerprints"])

    catalog = {}
    aliases = defaultdict(set)
    for row in csv_rows(catalog_file):
        check()
        key = row["instance_id"]
        path = SOURCE / row["normalized_path"]
        n, m, c, requirements = verified_requirements(path, row["canonical_sha256"])
        fingerprint = a1.digest(dict(n=n, m=m, c=c, requirements=requirements))
        if (key in catalog or row["split"] not in {"train", "validation", "test"} or
                (n, m, c) != tuple(int(row[k]) for k in ("n_jobs", "n_tools", "capacity"))):
            raise ValueError(f"Unverified catalog entry {key}")
        hashes = {fingerprint, row["canonical_sha256"], row["raw_sha256"]}
        for value in hashes:
            aliases[value].add(key)
        catalog[key] = dict(original_instance_id=key, family=row["family"], n=n, m=m, c=c,
                            normalized_path=row["normalized_path"], source_path=row["source_relative_path"],
                            canonical_sha256=row["canonical_sha256"], raw_sha256=row["raw_sha256"],
                            fingerprint=fingerprint, catalog_split=row["split"], hashes=hashes)
        if row["split"] != "train":
            blocked_ids.add(key)
    if folds.keys() - catalog.keys():
        raise ValueError("Frozen E11 original missing from the catalog")
    blocked_ids = alias_closure(blocked_ids, blocked_hashes, catalog, aliases)

    assignments = {}
    if extension:
        frozen_aliases = alias_closure(folds, (), catalog, aliases)
        freeze(extension)
        if extension.suffix.lower() == ".json":
            manifest = a1.read(extension)
            rows = [dict(original_instance_id=row["parent_id"], fingerprint=row["input_fingerprint"],
                         split=row["split"]) for row in manifest["originals"]]
        else:
            rows = csv_rows(extension)
        for row in rows:
            key = row["original_instance_id"]
            if (key not in catalog or key in assignments or key in frozen_aliases or key in blocked_ids or
                    catalog[key]["n"] < 15 or row["split"] != "train_extension" or
                    row["fingerprint"] != catalog[key]["fingerprint"]):
                raise ValueError(f"Invalid or excluded train-extension assignment {key}")
            assignments[key] = "train_extension"
    eligible = defaultdict(list)
    for key, row in catalog.items():
        fold = folds.get(key, assignments.get(key))
        if key not in blocked_ids and fold in {"train", "train_extension"}:
            eligible[row["fingerprint"]].append(dict(row, split=fold))
    parents = []
    for group in eligible.values():
        row = min(group, key=lambda value: value["original_instance_id"]).copy()
        row["aliases"] = sorted(set().union(*(aliases[value] for item in group for value in item["hashes"])))
        del row["hashes"]
        parents.append(row)
    return sorted(parents, key=lambda row: row["original_instance_id"]), evidence


def state_id(parent, snapshot):
    identity = {key: snapshot[key] for key in STATE_FIELDS}
    return "pe:" + a1.digest(dict(identity, fingerprint=parent["fingerprint"], objective=OBJECTIVE))


@lru_cache(maxsize=16)
def tools(path, canonical_sha):
    _, _, _, requirements = verified_requirements(path, canonical_sha)
    return tuple(frozenset(i for i, present in enumerate(row) if present) for row in requirements)


@lru_cache(maxsize=4096)
def ktns(jobs, c, m, order):
    """Independent forward simulation with explicit next-use lists and paper tie order."""
    never = len(order)
    future = [[] for _ in range(m)]
    for position in reversed(range(never)):
        for tool in jobs[order[position]]:
            future[tool].append(position)
    loaded = set(sorted(range(m), key=lambda t: (future[t][-1] if future[t] else never, t))[:c])
    cost = 0
    for job in order:
        for t in jobs[job]:
            future[t].pop()
        required = jobs[job]
        missing = required - loaded
        if missing:
            victims = sorted(loaded - required, key=lambda t: (future[t][-1] if future[t] else never, t),
                             reverse=True)
            loaded.difference_update(victims[:len(missing)])
            loaded.update(missing)
            cost += len(missing)
    return cost, frozenset(loaded)


def features(parent, snapshot):
    n, m, c = (parent[key] for key in ("n", "m", "c"))
    jobs = tools(SOURCE / parent["normalized_path"], parent["canonical_sha256"])
    prefix, remaining = snapshot["prefix"], snapshot["remaining"]
    union = frozenset().union(*(jobs[j] for j in prefix))
    last = jobs[prefix[-1]] if prefix else frozenset()
    cost, magazine = ktns(jobs, c, m, tuple(prefix)) if prefix else (0, frozenset())
    active = last.union(*(jobs[j] for j in remaining))
    bound = cost + len(active) - min(c, len(union & active) + max(c - len(union), 0))
    if (cost, bound) != (snapshot["prefix_objective"], snapshot["parent_bound"]):
        raise ValueError("Saved PE prefix objective or L4 differs from the independent calculation")
    frequency = Counter(tool for j in remaining for tool in jobs[j])
    root = max(0, len(frozenset().union(*jobs)) - c)
    return [[n, m, c, len(prefix), len(remaining), len(jobs[j]), len(jobs[j] & last),
             len(jobs[j] & union), len(jobs[j] & magazine), len(jobs[j] - magazine), rank,
             sum(frequency[t] - 1 for t in jobs[j]), cost, bound, snapshot["incumbent_objective"], root]
            for rank, j in enumerate(remaining)]


def validate_snapshot(parent, snapshot):
    n = parent["n"]
    prefix, remaining, ref, witness = (snapshot[key] for key in (
        "prefix", "remaining", "reference_order", "incumbent_witness"))
    legal = list(range(n))
    prefix_jobs = set(prefix)
    if (any(type(job) is not int for seq in (prefix, remaining, ref, witness) for job in seq) or
            sorted(prefix + remaining) != legal or sorted(ref) != legal or sorted(witness) != legal or
            len(remaining) < 2 or remaining != [j for j in ref if j not in prefix_jobs] or
            ref != legal or snapshot["policy"] != POLICY or snapshot["reference_policy"] != REFERENCE or
            snapshot["node_convention"] != COUNT or snapshot["feature_version"] != VERSION or
            snapshot["dominance5"] is not True or snapshot["dominance6"] is not True or
            type(snapshot["visit_index"]) is not int or snapshot["visit_index"] < 1 or
            any(type(snapshot[field]) is not int for field in ("prefix_objective", "parent_bound", "incumbent_objective")) or
            not 0 <= snapshot["prefix_objective"] <= snapshot["parent_bound"] < snapshot["incumbent_objective"]):
        raise ValueError("Malformed published PE snapshot")


def validate_vector(row, saved, *, require_teacher_job=True):
    parent, snapshot = saved["parent"], saved["snapshot"]
    remaining = snapshot["remaining"]
    candidates = row["candidates"]
    if (row["status"] != "COMPLETE" or row["state_id"] != saved["state_id"] or
            row["baseline_job"] != remaining[0] or [item["job"] for item in candidates] != remaining or
            any(type(item["job"]) is not int or type(item["Q_PE"]) is not int or item["Q_PE"] < 0 or
                item["proof_status"] != "SUBTREE_COMPLETE" for item in candidates) or
            row.get("parity") is False):
        raise ValueError("Invalid complete candidate vector or replay parity failure")
    costs = [item["Q_PE"] for item in candidates]
    ties = sorted(j for j, cost in zip(remaining, costs) if cost == min(costs))
    expected_teacher = remaining[0] if remaining[0] in ties else ties[0]
    if row["minimizers"] != ties or (require_teacher_job and row.get("teacher_job") != expected_teacher):
        raise ValueError("Invalid exact minimizer set")
    expected = features(parent, snapshot)
    jobs = tools(SOURCE / parent["normalized_path"], parent["canonical_sha256"])
    legal = list(range(parent["n"]))
    for item, values in zip(candidates, expected):
        witness = item["final_witness"]
        objective = item["final_objective"]
        if (item["features"] != values or any(type(x) is not int for x in item["features"]) or
                any(type(x) is not int for x in witness) or sorted(witness) != legal or
                type(objective) is not int or objective > snapshot["incumbent_objective"] or
                ktns(jobs, parent["c"], parent["m"], tuple(witness))[0] != objective or
                (objective == snapshot["incumbent_objective"] and witness != snapshot["incumbent_witness"]) or
                (objective < snapshot["incumbent_objective"] and
                 witness[:len(snapshot["prefix"])] != snapshot["prefix"])):
            raise ValueError("Native feature mismatch or invalid replay incumbent witness")
    if len({item["final_objective"] for item in candidates}) != 1:
        raise ValueError("Forced orders reached different final objectives")
