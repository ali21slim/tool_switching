"""Summarize verified matched runs with canonical-original paired bootstrap intervals."""

import argparse
from collections import defaultdict
import csv
import io
import math
from statistics import median

import numpy as np

from audit import OUT, freeze, read, require, sha
from evaluate import ARMS, COHORTS, PROTOCOL, TEST_GATE, THRESHOLDS
from timing_review import primary_rows

BOOTSTRAP_SEED = 42
BOOTSTRAP_REPLICATES = 10_000


def paired(baseline, proposed, absolute, relative):
    ref = {row["sha256"]: row for row in baseline}
    variant = {row["sha256"]: row for row in proposed}
    require(len(ref) == len(baseline) and len(variant) == len(proposed)
            and ref.keys() == variant.keys() and ref, "Missing, duplicate, or mismatched pair")
    keys = sorted(ref)
    base = np.array([ref[key]["charged_seconds"] for key in keys])
    trial = np.array([variant[key]["charged_seconds"] for key in keys])
    proofs_ref = np.array([ref[key]["proven"] for key in keys])
    proofs_variant = np.array([variant[key]["proven"] for key in keys])
    require(np.all(base > 0) and np.all(trial > 0) and np.isfinite(base).all()
            and np.isfinite(trial).all(), "Invalid charged runtime")
    jointly = proofs_ref & proofs_variant
    ratios = base[jointly] / trial[jointly]
    differences = base - trial
    material = np.maximum(absolute, relative * np.minimum(base, trial))
    proof_deltas = proofs_variant.astype(int) - proofs_ref.astype(int)
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    boot = rng.integers(0, len(keys), size=(BOOTSTRAP_REPLICATES, len(keys)))
    speedup = base[boot].sum(axis=1) / trial[boot].sum(axis=1)
    reduction = 100. * (1. - 1. / speedup)
    proof_changes = proof_deltas[boot].sum(axis=1)
    ci = lambda data: np.quantile(data, [.025, .975]).tolist()
    worst = np.argsort(trial / base)[::-1][:5]
    return dict(originals=len(keys), estimates=dict(
        preprocessing_seconds=sum(row["preprocess_seconds"] for row in proposed),
        final_seconds=sum(row["final_seconds"] for row in proposed),
        wall_seconds=sum(row["wall_seconds"] for row in proposed),
        charged_seconds=float(trial.sum()), baseline_charged_seconds=float(base.sum()),
        reduction_pct=100. * float(differences.sum() / base.sum()),
        speedup=float(base.sum() / trial.sum()), proofs=int(proofs_variant.sum()),
        proof_pct=100. * float(proofs_variant.mean()),
        timeouts=sum(row["status"] == "TIME_LIMIT" for row in proposed),
        memory_limits=sum(row["status"] == "MEMORY_LIMIT" for row in proposed),
        exclusive_gains=int((proof_deltas == 1).sum()), exclusive_losses=int((proof_deltas == -1).sum()),
        jointly_proven=int(jointly.sum()),
        jointly_proven_geometric_speedup=math.exp(float(np.log(ratios).mean())) if len(ratios) else None,
        jointly_proven_median_speedup=median(ratios) if len(ratios) else None,
        jointly_proven_material_wins=int((jointly & (differences > material)).sum()),
        jointly_proven_material_losses=int((jointly & (differences < -material)).sum()),
        jointly_proven_material_ties=int((jointly & (np.abs(differences) <= material)).sum()),
        pi_routes=sum(row["arm"] not in (None, "PE") for row in proposed),
        pe_routes=sum(row["arm"] == "PE" for row in proposed),
        preprocessing_proofs=sum(row["status"] == "PREPROCESS_PROVEN" for row in proposed)),
        ci95=dict(speedup=ci(speedup), reduction_pct=ci(reduction), proof_differences=ci(proof_changes)),
        regressions=[dict(original=variant[keys[i]]["original"], charged_ratio=float(trial[i] / base[i]),
                          baseline_status=ref[keys[i]]["status"], proposed_status=variant[keys[i]]["status"])
                     for i in worst if trial[i] > base[i]])


def verify_test_gate(gate, threshold_hash):
    require(gate.get("status") == "pass" and gate.get("thresholds_sha256") == threshold_hash,
            "Frozen test protocol is required for final analysis")


def main(cohort):
    protocol = read(TEST_GATE)
    verify_test_gate(protocol, sha(PROTOCOL))
    tolerance = protocol["material_tolerance"]
    grouped = defaultdict(list)
    for row in primary_rows(cohort):
        grouped[row["config"], row["threshold"]].append(row)
    baseline = grouped["C0", 4]
    output = []
    for config in ARMS[:-1]:
        for threshold in THRESHOLDS:
            rows = grouped[config, threshold]
            summary = paired(baseline, rows, tolerance["absolute_seconds"], tolerance["relative"])
            output.append(dict(config=config, threshold=threshold, **summary))
    destination = OUT / "tables" / cohort
    freeze(destination / "paired_summary.json", output)
    flat = [dict(config=row["config"], threshold=row["threshold"], originals=row["originals"],
                 **row["estimates"]) for row in output]
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=flat[0])
    writer.writeheader()
    writer.writerows(flat)
    path = destination / "paired_summary.csv"
    if path.exists():
        require(path.read_bytes() == stream.getvalue().encode(), "Saved CSV differs from frozen results")
    else:
        path.write_bytes(stream.getvalue().encode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cohort", choices=COHORTS)
    main(parser.parse_args().cohort)
