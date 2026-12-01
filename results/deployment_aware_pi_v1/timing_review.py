"""Audit interrupted measurements and create an immutable correction overlay."""

from collections import defaultdict
from pathlib import Path

from audit import OUT, freeze, read, require, sha
from collection import AUDIT, ROSTERS
from evaluate import ARMS, COHORTS, measure, models, reconstruct
from timing_safety import keep_awake, timing_fault

EVALUATION = OUT / "evaluation"
CORRECTIONS = EVALUATION / "timing_corrected"
EVIDENCE = OUT / "verification/continuation-timing"


def primary_location(cohort, name):
    corrected = CORRECTIONS / cohort / name
    return corrected if (corrected / "correction.json").is_file() else EVALUATION / cohort / name


def primary_rows(cohort):
    original = EVALUATION / cohort / "reconstructed.json"
    corrected = CORRECTIONS / cohort / "reconstructed.json"
    return read(corrected if corrected.is_file() else original)


def repeat_location(cohort, name, run):
    corrected = CORRECTIONS / cohort / name / run
    return corrected if (corrected / "correction.json").is_file() else EVALUATION / cohort / "repeats" / name / run


def audit():
    results = []
    for cohort in ("validation", *COHORTS):
        folder = EVALUATION / cohort
        scopes = list(folder.glob("*/*.json")) + list((folder / "repeats").glob("*/run-*/*.json"))
        for path in sorted(scopes):
            if path.stem not in (*ARMS, "preprocess"):
                continue
            row = read(path)
            diagnostics = row["diagnostics"]
            if not (failure := timing_fault(diagnostics)):
                continue
            raw = OUT / diagnostics["raw_dir"]
            pieces = path.relative_to(folder).parts
            results.append(dict(cohort=cohort, original=pieces[-2] if len(pieces) == 2 else pieces[1],
                                run=pieces[2] if len(pieces) > 2 else "primary",
                                arm=path.stem, path=path.relative_to(OUT).as_posix(), sha256=sha(path),
                                reason=failure, cap=diagnostics["process_cap"], elapsed=diagnostics["wall_seconds"],
                                watchdog=diagnostics["watchdog"], exit_code=diagnostics["exit_code"],
                                stdout_bytes=(raw / "stdout.jsonl").stat().st_size,
                                stderr_bytes=(raw / "stderr.txt").stat().st_size,
                                request_mtime=(raw / "request.json").stat().st_mtime,
                                result_mtime=path.stat().st_mtime))
    return results


def correct(destination, source, original, invalid, config, artifacts):
    if (destination / "correction.json").exists():
        saved = read(destination / "correction.json")
        require(saved["invalid"] == invalid and all(sha(destination / name) == digest
                for name, digest in saved["valid_records"].items()), "Corrected source or output changed")
        return
    fresh_snapshot = "preprocess" in invalid
    roles = ("preprocess", "routing", *ARMS)
    if not fresh_snapshot:
        for role in roles:
            path = source / f"{role}.json"
            if path.is_file() and role not in invalid:
                freeze(destination / path.name, read(path))
    # Verify all available matched arms. Only missing or disqualified
    # files invoke a solver, except following a replacement snapshot.
    order = list(ARMS)
    measure(original, destination, config, artifacts, order)
    outputs = {p.name: sha(p) for p in destination.glob("*.json")}
    freeze(destination / "correction.json", dict(invalid=invalid, new_snapshot=fresh_snapshot,
           original_records={p.name: sha(p) for p in source.glob("*.json") if p.stem in roles},
           valid_records=outputs))
    print(f"Corrected {source.relative_to(OUT)}", flush=True)


def main():
    gate = read(EVIDENCE / "qualification.json")
    require(gate["decision"].startswith("isolated_"), "Timing isolation decision missing")
    evidence = audit()
    initial = EVIDENCE / "anomalies.json"
    if not initial.exists():
        freeze(initial, evidence)
    else:
        require(evidence == read(initial), "Source anomaly inventory changed")
    require(not any(row["cohort"] == "validation" for row in evidence), "Validation timing requires separate review")
    records = read(ROSTERS)["cohorts"]
    groups = defaultdict(list)
    for row in evidence:
        groups[row["cohort"], row["original"], row["run"]].append(row["arm"])
    config, artifacts = read(AUDIT)["active_preprocessing"], models()
    with keep_awake():
        for (cohort, name, run), invalid in sorted(groups.items()):
            parent = next(row for row in records[cohort] if row["instance_id"] == name)
            source = EVALUATION / cohort
            destination = CORRECTIONS / cohort / name
            if run == "primary":
                source /= name
            else:
                source = source / "repeats" / name / run
                destination /= run
            correct(destination, source, parent, sorted(invalid), config, artifacts)
    for cohort in COHORTS:
        old = read(EVALUATION / cohort / "reconstructed.json")
        updates = {row["instance_id"]: reconstruct(row, primary_location(cohort, row["instance_id"]))
                   for row in records[cohort] if (cohort, row["instance_id"], "primary") in groups}
        revised = [row for row in old if row["original"] not in updates]
        for rows in updates.values():
            revised.extend(rows)
        require(len(revised) == len(old), "Corrected cohort size changed")
        freeze(CORRECTIONS / cohort / "reconstructed.json", revised)
    freeze(CORRECTIONS / "complete.json", dict(anomalies_sha256=sha(initial), groups=len(groups),
           rows_sha256={c: sha(CORRECTIONS / c / "reconstructed.json") for c in COHORTS}))


if __name__ == "__main__":
    main()
