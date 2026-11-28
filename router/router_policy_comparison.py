"""Threshold selection and charged-cost/proof evaluation within one fixed-cap cohort."""

DELTAS = range(13)


def score(rows, actions):
    pairs = list(zip(rows, actions))
    final = sum(float(row[f"charge_{action}"]) for row, action in pairs)
    return dict(n=len(pairs), final_seconds=final,
                end_to_end_seconds=final+sum(float(row["t_pre"]) for row, _ in pairs),
                proofs=sum(row[f"status_{action}"] == "PROVEN" for row, action in pairs))


def threshold_actions(rows, delta):
    return ["PE" if int(row["gap"]) <= delta else "PI" for row in rows]


def select_threshold(rows):
    """Select by charged cost; break equal-cost ties by proofs, proximity to 4, then delta."""
    if not rows:
        return None
    def rank(delta):
        result = score(rows, threshold_actions(rows, delta))
        return result["final_seconds"], -result["proofs"], abs(delta-4), delta
    return min(DELTAS, key=rank)


def compare(protocol, rows):
    validation = [row for row in rows if row["model_split"] == "validation"]
    common = dict(protocol=protocol, common_cap_seconds=rows[0]["solver_cap_seconds"] if rows else None,
                  validation_originals=len(validation))
    if not validation:
        return [dict(common, policy="NO_VALIDATION_DATA")]
    delta = select_threshold(validation)
    baseline = score(validation, threshold_actions(validation, 4))
    tuned = score(validation, threshold_actions(validation, delta))
    oracle = score(validation, [min(("PI", "PE"), key=lambda arm: (
        row[f"charge_{arm}"], row[f"status_{arm}"] != "PROVEN")) for row in validation])
    if len(validation) >= 2:
        held_out_actions = [threshold_actions([row], select_threshold(validation[:i] + validation[i+1:]))[0]
                            for i, row in enumerate(validation)]
        cross_fit = score(validation, held_out_actions)
    else:
        cross_fit = None
    oracle_gap = baseline["end_to_end_seconds"] - oracle["end_to_end_seconds"]
    results = [("PUBLISHED", 4, baseline), ("VALIDATION_SELECTED_IN_SAMPLE", delta, tuned),
               ("VALIDATION_LEAVE_ONE_ORIGINAL_OUT", None, cross_fit), ("CAP_ORACLE", None, oracle)]
    return [dict(common, policy=policy, selected_delta=threshold, **result,
                 oracle_seconds_recovered=(baseline["end_to_end_seconds"]-result["end_to_end_seconds"])/oracle_gap
                 if oracle_gap > 0 else None)
            for policy, threshold, result in results if result is not None]
