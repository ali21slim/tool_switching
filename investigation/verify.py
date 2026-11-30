"""Verify cohort completeness, replay identities, CSV coverage, and native parity."""
import argparse
import csv
import random
import re
from urllib.parse import unquote
import xml.etree.ElementTree as ET

import analyze
from replay import OUT, ROOT, SEED, TARGET, catalog, cbb, digest, identity, native, read, solve

def verify_run(tag, size):
    archive = OUT / tag
    manifest = read(archive / "manifest.json")
    assert len(manifest["originals"]) == size
    paths = sorted(archive.glob("*_results.json"))
    assert len(paths) == size
    model = ROOT / manifest["model_path"]
    assert digest(model) == manifest["model_sha256"]
    assert digest(OUT/"build/ssp_investigation.exe") == manifest["worker_sha256"]
    tuned = {}
    rows = catalog()
    for index, (entry, result_path) in enumerate(zip(manifest["originals"], paths)):
        record = read(result_path)
        stored = read(archive / f"{index:03}_preprocess.json")
        assert entry == record["entry"] == stored["entry"]
        instance = identity(entry, rows[entry["instance_id"]])
        snapshot = stored["snapshot"]
        arms = set(record["results"])
        trio = {"pi", "mlp", "pe"}
        if snapshot:
            cbb.validate_snapshot(snapshot, instance, manifest["preprocess_config"])
            if snapshot["status"] == "ROUTE_ELIGIBLE":
                assert (trio if tag != "diagnostic" else {"pi","mlp"}) <= arms
            else:
                assert not trio & arms
        else:
            assert not trio & arms
            assert stored["preprocessing"]["status"] == "TIME_LIMIT"
        assert set(record["order"]) == arms
        canonical = (["pi", "mlp"] if tag=="diagnostic" else ["pi","mlp","pe"])
        canonical.extend(["standalone_pi","standalone_mlp"])
        canonical = [arm for arm in canonical if arm in arms]
        random.Random(SEED+index).shuffle(canonical)
        assert canonical == record["order"]
        for arm,value in record["results"].items():
            assert value["cap_seconds"] == manifest["final_cap"]
            assert value["status"] in ("PROVEN","TIME_LIMIT")
            if value["native_attested"]:
                if arm in trio:
                    assert value["snapshot_sha256"] == snapshot["sha256"]
                    assert (value["initial_UB"],value["initial_LB"],value["initial_witness"]) == (
                        snapshot["UB"],snapshot["LB"],snapshot["witness"])
                assert value["UB"] == cbb.balanced.witness_objective(instance,value["witness"])
                if value["status"] == "PROVEN":
                    assert value["optimality_proven"] and value["optimal_objective"] == value["valid_LB"] == value["UB"]
            else:
                assert value["status"] == "TIME_LIMIT" and value.get("nodes") is None
        tuned[entry["instance_id"]] = snapshot
    print(f"{tag}: {size}/{size} original records agree with manifests and attested snapshot inputs")
    return manifest,tuned

def check_report():
    path = ROOT / "REPORT.md"
    for link in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
        if "://" not in link:
            assert (ROOT / unquote(link)).exists(), link
    for figure in (OUT/"figures").glob("*.svg"):
        parsed = ET.parse(figure)
        assert parsed.getroot().tag.endswith("svg")
    for name,size in (("joined_originals",130),("frozen_15_jobs",12),("matched_all_originals",137)):
        with (OUT/"tables"/f"{name}.csv").open(encoding="utf-8",newline="") as stream:
            assert len(list(csv.DictReader(stream)))==size
    print("Report links, figure XML, and required joined CSV row counts verified")

def native_parity():
    existing = OUT / "build/ssp_reference.exe"
    local = OUT / "build/ssp_investigation.exe"
    if not existing.exists():
        print("Uninstrumented parity worker is unavailable")
        return
    manifest = read(OUT/"pilot/manifest.json")
    model = ROOT / manifest["model_path"]
    for path in sorted((OUT/"pilot").glob("*_preprocess.json")):
        snapshot = read(path)["snapshot"]
        for arm in ("pe", "pi", "mlp"):
            instance = snapshot["instance"]
            request = dict(mode="solve", instance=instance, snapshot=snapshot,
                           algorithm="PE" if arm=="pe" else "PI", final_cap=2)
            if arm=="mlp":
                request.update(branching_policy="mlp", model_path=str(model))
            reference = native(existing,request,2)
            replay = solve(local,instance,snapshot,arm,2,model)
            for key in ("status","UB","valid_LB","nodes","witness"):
                assert reference[key] == replay[key], (snapshot["instance"]["instance_id"],arm,key)
            print(f"Native parity: {instance['instance_id']} {arm} {reference['nodes']} nodes")
    print(f"Uninstrumented worker SHA-256 {digest(existing)}")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--native-parity",action="store_true")
    args = parser.parse_args()
    m, matched = verify_run("matched",114)
    d, development = verify_run("development",23)
    _, diagnostics = verify_run("diagnostic",1)
    assert not set(matched) & set(development)
    assert not {r["canonical_sha256"] for r in m["originals"]} & {r["canonical_sha256"] for r in d["originals"]}
    assert diagnostics[TARGET] == matched[TARGET]
    assert len(analyze.load_runs("matched")) == 114
    check_report()
    if args.native_parity:
        native_parity()

if __name__ == "__main__":
    main()
