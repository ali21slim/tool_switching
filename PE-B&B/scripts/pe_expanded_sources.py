"""Enroll one canonical original per frozen E11 identity."""
from collections import Counter, defaultdict, deque

import pe_depth1_data as data


def partition(catalog, aliases, folds, exclusions, split, split_path, *, balanced=False):
    parents, census, assigned = [], [], set()
    for key in sorted(catalog):
        if key in assigned:
            continue
        members = data.alias_closure({key}, (), catalog, aliases)
        assigned.update(members)
        frozen = {alias: folds[alias] for alias in sorted(members) if alias in folds}
        flags = set(frozen.values())
        reasons = [source for source, ids in exclusions.items() if members & ids]
        extension = False
        if balanced and any(catalog[alias]["catalog_split"] != "train" for alias in members):
            reasons.append("non_train_catalog_alias")
        if not flags:
            if balanced and split == "train" and all(catalog[alias]["n"] >= 15 for alias in members):
                extension = True
            else:
                reasons.append(f"no_frozen_assignment@{split_path}")
        elif len(flags) > 1:
            reasons.append(f"cross_split_alias@{split_path}")
        elif flags != {split}:
            reasons.append(f"frozen_{next(iter(flags))}@{split_path}")
        selected = min(members if extension else frozen) if not reasons else None
        selected_split = "train_extension" if extension else split
        eligibility_reason = "train_extension" if extension else f"frozen_{split}"
        for alias in sorted(members):
            row = catalog[alias]
            detail = "; ".join(reasons) or (
                f"{eligibility_reason}@{split_path}" if alias == selected else f"alias_of:{selected}@{split_path}")
            census.append(dict(original_instance_id=alias, parent_id=selected or key,
                fingerprint=row["fingerprint"], family=row["family"], n=row["n"],
                catalog_split=row["catalog_split"], frozen_split=folds.get(alias), enrolled=alias == selected,
                reason=detail, frozen_assignments=frozen, aliases=sorted(members)))
        if selected:
            parent = {name: value for name, value in catalog[selected].items() if name != "hashes"}
            parents.append(dict(parent, parent_id=selected, aliases=sorted(members), split=selected_split,
                eligibility=dict(source=split_path, reason=eligibility_reason, assignments=frozen)))
    return parents, sorted(census, key=lambda row: row["original_instance_id"])


def stratified(parents):
    """Round-robin family and n bands, then exact size and ID within each band."""
    groups = defaultdict(deque)
    for row in sorted(parents, key=lambda p: (p["n"], p["original_instance_id"])):
        n = row["n"]
        ceiling = next((high for high in (10, 15, 25, 40, 60) if n <= high), None)
        groups[row["family"], ceiling or float("inf")].append(row)
    ring = deque(groups[key] for key in sorted(groups))
    while ring:
        group = ring.popleft()
        yield group.popleft()
        if group:
            ring.append(group)


def roster(split, reserved=(), check=lambda: None, *, balanced=False):
    root = data.SOURCE
    results = root / "results"
    evidence = {}

    def freeze(path):
        check()
        sha = data.a1.sha(path)
        key = path.relative_to(root).as_posix() if root in path.parents else path.as_posix()
        evidence[key] = sha
        return sha

    split_path = data.DEFAULT_SPLIT.relative_to(root).as_posix()
    folds = data.frozen_folds(data.DEFAULT_SPLIT,
        results / "pi_depth1_students_v1/solver_benchmark_manifest.json", freeze)
    catalog_file = root / "data/catalog.csv"
    catalog_sha = freeze(catalog_file)
    catalog, aliases = {}, defaultdict(set)
    for row in data.csv_rows(catalog_file):
        check()
        key = row["instance_id"]
        path = root / row["normalized_path"]
        if root not in path.resolve().parents:
            raise ValueError(f"Catalog path escapes PI project: {path}")
        n, m, c, matrix = data.verified_requirements(path, row["canonical_sha256"])
        if key in catalog or (n, m, c) != tuple(int(row[k]) for k in ("n_jobs", "n_tools", "capacity")):
            raise ValueError(f"Invalid or duplicate catalog original {key}")
        payload = dict(n=n, m=m, c=c, requirements=matrix)
        fingerprint = data.a1.digest(payload)
        hashes = {fingerprint, row["canonical_sha256"], row["raw_sha256"],
                  data.a1.digest(dict(payload, original_job_ids=list(range(n)), original_tool_ids=list(range(m)))),
                  "parent:" + (row.get("parent_id") or key)}
        if row["source_relative_path"]:
            hashes.add("source:" + row["source_relative_path"])
        hashes.discard("")
        for value in hashes:
            aliases[value].add(key)
        catalog[key] = dict(original_instance_id=key, family=row["family"], n=n, m=m, c=c,
            normalized_path=row["normalized_path"], source_path=row["source_relative_path"],
            canonical_sha256=row["canonical_sha256"], raw_sha256=row["raw_sha256"],
            fingerprint=fingerprint, catalog_split=row["split"], hashes=hashes)
    if folds.keys() - catalog.keys():
        raise ValueError("Frozen E11 original missing from the catalog")

    excluded = {}

    def block(reason, path, ids, hashes):
        location = path.relative_to(root).as_posix() if root in path.parents else path.as_posix()
        excluded[f"{reason}@{location}"] = data.alias_closure(ids, hashes, catalog, aliases)

    cross = results / "pi_depth1_cross_size_2h_v1"
    benchmark = cross / "benchmark_manifest.json"
    freeze(benchmark)
    if balanced and catalog_sha != data.a1.read(benchmark)["catalog_sha256"]:
        raise ValueError("Catalog differs from the frozen cross-size manifest")
    if balanced and Counter(folds.values()) != {"train": 472, "validation": 102, "test": 100}:
        raise ValueError("Unexpected frozen E11 split counts")
    for name in ("cohort.csv", "cohort_extension.csv", "solver_results.csv"):
        path = cross / name
        sha = freeze(path)
        if name == "cohort.csv" and sha != data.a1.read(benchmark)["cohort_sha256"]:
            raise ValueError("Frozen cross-size cohort has changed")
        rows = list(data.csv_rows(path))
        block("cross_size", path, {row["instance_id"] for row in rows},
              {row[field] for row in rows for field in
               ("canonical_sha256", "normalized_sha256", "ordered_requirements_sha256") if row.get(field)})
    historical = results / "pi_depth1_mlp_campaign_v1/split_manifest.json"
    freeze(historical)
    manifest = data.a1.read(historical)
    block("historical_holdout", historical, (), set(manifest["historical_quarantine"]) |
          {sha for sha, fold in manifest["parent_assignments"].items() if fold in {"VALIDATION", "TEST"}})
    optional = data.DEFAULT_RESERVED
    for path in dict.fromkeys([*reserved, *([optional] if optional.is_file() else [])]):
        freeze(path)
        manifest = data.a1.read(path)
        ids = manifest.get("original_instances", manifest.get("original_ids"))
        hashes = manifest["fingerprints"]
        if any(not isinstance(items, list) or any(not isinstance(item, str) or not item for item in items)
               for items in (ids, hashes)):
            raise ValueError(f"Invalid reserved parent manifest: {path}")
        block("reserved", path, ids, hashes)

    parents, census = partition(catalog, aliases, folds, excluded, split, split_path, balanced=balanced)
    return dict(parents=list(stratified(parents)), source_census=census, inputs=evidence,
                frozen_originals=dict(Counter(folds.values())))
