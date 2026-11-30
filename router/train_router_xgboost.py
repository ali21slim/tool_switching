"""Train a fixed-cap Router baseline on validated development tables."""

import argparse
import csv
import json
import math
from pathlib import Path
from router_policy_comparison import compare, score


def load(directory, split, names):
    def read(kind):
        with (directory / f"{split}_{kind}.csv").open(encoding="utf-8", newline="") as source:
            return list(csv.DictReader(source))

    feature_rows = read("features")
    features = {r["fingerprint"]: r for r in feature_rows}
    labels = read("labels")
    if len(features) != len(feature_rows) or len({r["fingerprint"] for r in labels}) != len(labels):
        raise ValueError(f"Duplicate original in {split}")
    rows = []
    for label in labels:
        source = features[label["fingerprint"]]
        if ((label["model_split"], source["model_split"]) != (split, split)
                or label["frozen_split"] not in ("train", "train_extension")
                or source.get("frozen_split", label["frozen_split"]) != label["frozen_split"]):
            raise ValueError("Unexpected development or frozen split")
        if source["original_id"] != label["original_id"]:
            raise ValueError("Feature/label original mismatch")
        rows.append((label, {name: source[name] for name in names}))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--model", choices=("binary", "cost-sensitive", "runtime", "mlp"), default="binary")
    parser.add_argument("--cap-seconds", type=float, help="Required if labels contain more than one common cap")
    args = parser.parse_args()
    try:
        run(args.audit_dir, args.output_dir, args.model, args.cap_seconds)
    except (ValueError, OSError, KeyError, ImportError) as error:
        parser.exit(2, f"{error}\n")


def run(directory, destination, algorithm="binary", cap=None):
    directory, destination = directory.resolve(), destination.resolve()
    if directory == destination or destination in directory.parents:
        raise ValueError("Save the model to a separate output directory")
    readiness = json.loads((directory / "training_readiness.json").read_text(encoding="utf-8"))
    allowed = ("PREFERRED",) if readiness.get("pipeline_variant") == "CBB_without_HGS" else (
        "PREFERRED", "PROTOTYPE_FALLBACK")
    if readiness["status"] not in allowed:
        raise ValueError(f"Training blocked: {readiness['valid_pairs']} pairs and "
                         f"{readiness['identifiable_preferences']} identifiable preferences are below the project minimum")
    definition = json.loads((directory / "training_schema.json").read_text(encoding="utf-8"))
    schema = definition["feature_dictionary"]["features"]
    names = [field["name"] for field in schema]
    training, validation = (load(directory, split, names) for split in ("train", "validation"))
    if {r["fingerprint"] for r, _ in training} & {r["fingerprint"] for r, _ in validation}:
        raise ValueError("Original leakage across model splits")
    caps = {float(row["common_cap_seconds"]) for row, _ in training+validation}
    if any(not math.isfinite(value) or value <= 0 for value in caps):
        raise ValueError("Observed measurement caps must be positive and finite")
    if cap is not None and (type(cap) not in (int, float) or not math.isfinite(cap) or cap <= 0):
        raise ValueError("Selected measurement cap must be positive and finite")
    if cap is None:
        if len(caps) != 1:
            raise ValueError("Select a single observed measurement cap with --cap-seconds")
        cap = next(iter(caps))
    training = [(r, f) for r, f in training if float(r["common_cap_seconds"]) == cap]
    validation = [(r, f) for r, f in validation if float(r["common_cap_seconds"]) == cap]
    if not training or not validation or len({r["protocol"] for r, _ in training+validation}) != 1:
        raise ValueError("Each fit requires one protocol with nonempty training and validation cohorts")
    decisive = [(r, f) for r, f in training if r["preferred_solver_under_cap"]]
    if algorithm != "runtime" and {r["preferred_solver_under_cap"] for r, _ in decisive} != {"PI", "PE"}:
        raise ValueError("Classifier training requires both PI and PE preferences at this cap")
    fit_rows = training if algorithm == "runtime" else decisive
    import numpy as np

    encoding = []
    for column in schema:
        name = column["name"]
        categories = sorted({f[name] for _, f in fit_rows if f[name]}) if column["unit"] == "category" else None
        encoding.append((name, categories))

    def matrix(rows):
        result = []
        for _, features in rows:
            encoded = []
            for name, categories in encoding:
                value = features[name]
                if categories is not None:
                    encoded.extend(float(value == item) for item in categories)
                else:
                    encoded.append({"True": 1., "False": 0., "": np.nan}.get(value)
                                   if value in ("True", "False", "") else float(value))
            result.append(encoded)
        return np.asarray(result)

    train_matrix, validation_matrix = matrix(fit_rows), matrix(validation)
    train_labels = [int(row["preferred_solver_under_cap"] == "PE") for row, _ in fit_rows]
    rounds = 60
    settings = dict(tree_method="hist", max_depth=3, eta=.1, seed=42, nthread=1)
    models = {}
    if algorithm == "mlp":
        from sklearn.impute import SimpleImputer
        from sklearn.neural_network import MLPClassifier
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler
        settings = dict(hidden_layer_sizes=(24,), max_iter=150, random_state=42)
        model = make_pipeline(SimpleImputer(strategy="constant", fill_value=0.), StandardScaler(),
                              MLPClassifier(**settings))
        model.fit(train_matrix, train_labels)
        predicted = ["PE" if value else "PI" for value in model.predict(validation_matrix)]
        models["router_mlp"] = model
    else:
        import xgboost as xgb
        target_matrix = xgb.DMatrix(validation_matrix)
        if algorithm == "runtime":
            settings.update(objective="reg:squarederror", eval_metric="mae")
            predictions = {}
            for arm in ("PI", "PE"):
                # Timeouts contribute the known cap charge. They supply no exact proof time.
                target = [float(r[f"{arm.lower()}_charged_seconds"]) for r, _ in fit_rows]
                models[f"charged_{arm.lower()}"] = xgb.train(
                    settings, xgb.DMatrix(train_matrix, label=target), num_boost_round=rounds)
                predictions[arm] = np.clip(models[f"charged_{arm.lower()}"].predict(target_matrix), 0., cap)
            predicted = ["PE" if pe <= pi else "PI" for pi, pe in zip(predictions["PI"], predictions["PE"])]
        else:
            settings.update(objective="binary:logistic", eval_metric="logloss")
            weights = [max(1e-6, abs(float(r["pi_charged_seconds"])-float(r["pe_charged_seconds"])))
                       for r, _ in fit_rows] if algorithm == "cost-sensitive" else None
            model = xgb.train(settings, xgb.DMatrix(train_matrix, label=train_labels, weight=weights),
                              num_boost_round=rounds)
            predicted = ["PE" if value >= .5 else "PI" for value in model.predict(target_matrix)]
            models["router_xgboost"] = model
    validation_rows = [dict(model_split="validation", gap=r["gap"], t_pre=float(r["preprocessing_seconds"]),
                            solver_cap_seconds=cap, **{
                               f"{key}_{arm}": float(r[f"{arm.lower()}_charged_seconds"]) if key == "charge" else
                               "PROVEN" if r[f"{arm.lower()}_proved"] == "True" else "TIME_LIMIT"
                               for arm in ("PI", "PE") for key in ("charge", "status")})
                       for r, _ in validation]
    comparisons = compare(validation[0][0]["protocol"], validation_rows)
    destination.mkdir(parents=True, exist_ok=False)
    for name, model in models.items():
        if algorithm == "mlp":
            from joblib import dump
            dump(model, destination / f"{name}.joblib")
        else:
            model.save_model(str(destination / f"{name}.json"))
    report = dict(readiness=readiness["status"], algorithm=algorithm, common_cap_seconds=cap,
                  training_originals=len(fit_rows), training_preference_count=len(decisive),
                  validation_originals=len(validation), validation_model=score(validation_rows, predicted),
                  validation_baselines=comparisons, protocol=validation[0][0]["protocol"],
                  pipeline_variant=training[0][0]["pipeline_variant"], solver_commit=training[0][0]["solver_commit"],
                  feature_encoding=encoding, settings=settings, rounds=rounds if algorithm != "mlp" else None)
    (destination / "results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(destination / "results.json")


if __name__ == "__main__":
    main()
