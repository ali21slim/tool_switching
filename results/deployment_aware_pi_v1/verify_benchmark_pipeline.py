"""Exercise benchmark orchestration without using protected outcomes."""

from audit import EXPANDED, OUT, freeze, read, require, sha
from collection import AUDIT, ROSTERS, parent_instance
from evaluate import ARMS, THRESHOLDS, choose, measure, measured_stage, reconstruct
from verify_end_to_end import WORKER


def main():
    audit = read(AUDIT)
    config = audit["active_preprocessing"]
    rosters = read(ROSTERS)["cohorts"]
    fixtures = {"Catanzaro__Tabela2__datA1", "Yanasse__Tabela2__L13-1",
                "Catanzaro__Tabela4__datB10"}
    records = [row for row in rosters["train"] if row["instance_id"] in fixtures]
    require(len(records) == len(fixtures), "Integration fixtures left the training roster")
    output = OUT / "verification/benchmark-integration"
    # The two additional plumbing slots use the same saved artifacts only
    # within this fixture. Evaluation always loads the six new model outputs
    # through the exact Phase 4 manifest.
    fit = {arm: dict(method=method, path=EXPANDED / "models" / f"{method}.sspmodel")
           for arm, method in (("C1", "mlp"), ("C2", "xgboost"), ("C3", "mlp"), ("C4", "xgboost"))}
    rows = []
    native = []
    for record in records:
        name = record["instance_id"]
        location = output / name
        measure(record, location, config, fit, ARMS)
        one = reconstruct(record, location)
        require(len(one) == 5 * len(THRESHOLDS) and one == reconstruct(record, location),
                "Threshold reconstruction is incomplete or nondeterministic")
        rows.extend(one)
        expected = next(row for row in one if row["config"] == "C0" and row["threshold"] == 4)
        request = dict(instance=parent_instance(record), threshold=4, preprocessing_cap=8., final_cap=8.,
                       hgs=config["hgs"], t_max=config["t_max"])
        pipeline, diagnostics = measured_stage(request, location / "raw/native-end-to-end", 16., worker=WORKER)
        require(pipeline["status"] in ("PREPROCESS_PROVEN", "PROVEN"), "Native end-to-end fixture failed")
        if pipeline["route"] is not None:
            require(pipeline["route"] in ("PI", "PE"), "Invalid native fixture route")
        native.append(dict(original=name, expected=expected["status"], actual=pipeline["status"],
                           diagnostics=diagnostics))
    require(set(choose(rows)) == set(ARMS[:-1]), "Threshold selection did not cover all configurations")
    freeze(output / "report.json", dict(rows=len(rows), fixtures=records, native=native,
                                        end_to_end_worker_sha256=sha(WORKER)))
    print(f"Verified {len(rows)} reconstructed rows and {len(native)} native pipelines on training-only fixtures.")


if __name__ == "__main__":
    main()
