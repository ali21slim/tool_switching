"""Frozen roster partition and router feature/label export."""

from collections import defaultdict
from math import floor
from random import Random

from paired_metrics import feature_schema

SCHEMA_VERSION = 1


def development_partition(plan, seed, job_band):
    groups = defaultdict(list)
    for row in plan:
        if row["status"] == "SELECTABLE":
            if row["split"] not in ("train", "train_extension"):
                raise ValueError("Readiness collection is restricted to frozen or approved training originals")
            groups[row["family"], job_band(row["n_jobs"])].append(row)
    quotas = {key: floor(len(rows) / 5) for key, rows in groups.items()}
    target = (sum(map(len, groups.values())) + 2) // 5
    remaining = target - sum(quotas.values())
    for key in sorted(groups, key=lambda k: (-(len(groups[k]) % 5), k)):
        if remaining and quotas[key] < len(groups[key]) - 1:
            quotas[key] += 1
            remaining -= 1
    rng = Random(seed)
    assignments = []
    for key, rows in sorted(groups.items()):
        shuffled = sorted(rows, key=lambda row: row["fingerprint"])
        rng.shuffle(shuffled)
        for i, row in enumerate(shuffled):
            assignments.append(dict(original_id=row["instance_id"], fingerprint=row["fingerprint"],
                                    family=row["family"], n_jobs=row["n_jobs"], job_band=key[1],
                                    frozen_split=row["split"], model_split="validation" if i < quotas[key] else "train"))
    if len({row["fingerprint"] for row in assignments}) != len(assignments):
        raise ValueError("Duplicate original fingerprint in development partition")
    return dict(schema_version=SCHEMA_VERSION, target_validation_fraction=.20, seed=seed,
                strata=["family", "job_band"], assignments=sorted(assignments, key=lambda row: row["original_id"]))


def label_row(row):
    proof_preference = row["proof_choice"] if row["proof_choice"] in ("PI", "PE") else None
    cap_choice = row["cap_choice"] if row["cap_choice"] in ("PI", "PE") else None
    return dict(
        original_id=row["instance_id"], parent_id=row["instance_id"], fingerprint=row["fingerprint"],
        family=row["family"], n_jobs=row["n_jobs"], gap=row["gap"], frozen_split=row["split"],
        model_split=row["model_split"], pipeline_variant=row["pipeline_variant"], solver_commit=row["solver_commit"],
        protocol=row["protocol"], snapshot_sha256=row["snapshot_sha256"], pair_finalized=row["pair_finalized"],
        pi_runtime_observed=row["T_PI"], pe_runtime_observed=row["T_PE"], pi_censored=row["censored_PI"],
        pe_censored=row["censored_PE"], common_cap_seconds=row["solver_cap_seconds"],
        pi_proved=row["status_PI"] == "PROVEN", pe_proved=row["status_PE"] == "PROVEN",
        identifiable_preference=proof_preference is not None, preferred_solver_under_cap=proof_preference,
        pi_charged_seconds=row["charge_PI"], pe_charged_seconds=row["charge_PE"],
        published_router_choice=row["baseline"], oracle_choice_under_cap=cap_choice,
        preprocessing_seconds=row["t_pre"], end_to_end_pi_charged_seconds=row["t_pre"]+row["charge_PI"],
        end_to_end_pe_charged_seconds=row["t_pre"]+row["charge_PE"])


def export_schema():
    return dict(schema_version=SCHEMA_VERSION,
                keys=["original_id", "fingerprint"], feature_dictionary=feature_schema(),
                feature_missing="Blank represents unavailable. Numeric values use raw units, with no imputation.",
                label_time_unit="seconds, wall clock",
                raw_elapsed_fields="Per-arm actual elapsed and watchdog provenance are in paired_instance_metrics.csv",
                preference="PI/PE for an observed faster proof or a single proof at the common cap, blank otherwise",
                oracle_choice="Strict minimum of capped charges, blank for equal charges",
                model_input="Only fields named in the feature_dictionary are predictors. IDs and split are join metadata.",
                pair_finalized="False marks the last full common tier from an interrupted or budget-limited escalation.")
