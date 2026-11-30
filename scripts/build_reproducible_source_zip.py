"""Build and verify the source distribution from the Git working tree."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "tool_switching/"
MANIFEST = "SOURCE_MANIFEST.json"
PE_PROJECTS = {"PE-B&B", "PE-B&B_fixed", "PE-B&B_fixxed"}
E11_SOURCES = {
    f"{project}/results/pe_depth1_dataset_v1/e11_audit/{module}"
    for project in PE_PROJECTS
    for module in ("pe_e11_inputs.py", "pe_e11_metrics.py", "pe_e11_report.py", "run_pe_e11.py")
}
FROZEN_INPUTS = {
    "PI-B&B/results/pi_depth1_dataset_v1/e11_audit/split_assignments.csv",
    "PI-B&B/results/pi_depth1_students_v1/solver_benchmark_manifest.json",
    "PI-B&B/results/pi_depth1_cross_size_2h_v1/benchmark_manifest.json",
    "PI-B&B/results/pi_depth1_cross_size_2h_v1/cohort.csv",
    "PI-B&B/results/pi_depth1_cross_size_2h_v1/cohort_extension.csv",
    "PI-B&B/results/pi_depth1_cross_size_2h_v1/solver_results.csv",
    "PI-B&B/results/pi_depth1_mlp_campaign_v1/split_manifest.json",
    "PI-B&B/data/catalog.csv",
}
OPTIONAL_INPUTS = {
    "PI-B&B/results/pi_depth1_dataset_v1/reserved_parents.json",
    "PI-B&B/results/pi_depth1_dataset_v1/online/balanced_15h_v1/training_extension_manifest.json",
    "PI-B&B/results_1/pi_depth1_dataset_v1/online/balanced_15h_v1/training_extension_manifest.json",
}
OUTPUT_JOURNALS = {"completed_labels.jsonl", "label_commit.json", "summary.json"}
EXCLUDED_PARTS = {".git", ".agents", ".codex", ".aws", "__pycache__", "build", ".tools"}
EXCLUDED_SUFFIXES = {".exe", ".dll", ".obj", ".o", ".pyc", ".pyo", ".zip", ".a", ".lib"}


def sha(payload):
    return hashlib.sha256(payload).hexdigest()


def git_files(*args):
    raw = subprocess.check_output(["git", "ls-files", "-z", *args], cwd=ROOT)
    return {PurePosixPath(path) for path in raw.decode("utf-8").split("\0") if path}


def include(path):
    parts = path.parts
    if (set(parts) & EXCLUDED_PARTS or path.suffix.lower() in EXCLUDED_SUFFIXES
            or any(part.endswith("_host_lock") or part == ".writer.lock" for part in parts)):
        return False
    if path.as_posix() in FROZEN_INPUTS | OPTIONAL_INPUTS:
        return True
    if any(part == "results" or part.startswith("results_") for part in parts):
        return (len(parts) == 5 and parts[0] in PE_PROJECTS
                and parts[1:4] == ("results", "pe_depth1_dataset_v1", "e11_audit") and path.suffix == ".py")
    if parts[0] == "PI-B&B" and len(parts) == 2 and path.name in OUTPUT_JOURNALS:
        return False
    if parts[0] == "investigation":
        return len(parts) == 2 and path.suffix in {".py", ".md"}
    return path.suffix != ".log" or parts[:3] == ("docs", "solver_remediation", "evidence")


def collect():
    candidates = git_files() | git_files(
        "--others", "--exclude-standard", "--", "PI-B&B/scripts", "PI-B&B/tests", *sorted(PE_PROJECTS),
        "router", "router_fixed", "router_fixxed", "scripts", "docs/solver_remediation")
    # The root catalog and raw instances also serve repository-level scripts.
    for file in (ROOT / "data").rglob("*"):
        path = PurePosixPath(file.relative_to(ROOT).as_posix())
        if file.is_file() and not any(part.startswith(".") for part in path.parts):
            candidates.add(path)
    for file in (ROOT / "docs/solver_remediation/evidence").rglob("*"):
        if file.is_file():
            candidates.add(PurePosixPath(file.relative_to(ROOT).as_posix()))
    candidates.update(PurePosixPath(path) for path in FROZEN_INPUTS | OPTIONAL_INPUTS)
    paths = sorted(path for path in candidates if include(path) and (ROOT / path).is_file()
                   and (ROOT / path).resolve().is_relative_to(ROOT))
    missing = (FROZEN_INPUTS | E11_SOURCES) - {path.as_posix() for path in paths}
    if missing:
        raise ValueError(f"Required inputs or executable sources missing: {sorted(missing)}")
    return paths


def verify(archive):
    with zipfile.ZipFile(archive) as z:
        if z.testzip() is not None:
            raise ValueError("ZIP integrity check failed")
        manifest = json.loads(z.read(PREFIX + MANIFEST))
        names = z.namelist()
        if len(names) != len(set(names)) or set(names) != {PREFIX + MANIFEST, *(PREFIX + p for p in manifest["files"])}:
            raise ValueError("ZIP entries do not agree with the source manifest")
        for name, expected in manifest["files"].items():
            path = PurePosixPath(name)
            if path.is_absolute() or ".." in path.parts or not include(path):
                raise ValueError(f"Unexpected source entry: {name}")
            content = z.read(PREFIX + name)
            if expected != {"bytes": len(content), "sha256": sha(content)}:
                raise ValueError(f"Entry does not match the source manifest: {name}")
        if not (FROZEN_INPUTS | E11_SOURCES) <= set(manifest["files"]):
            raise ValueError("ZIP misses frozen inputs or executable sources")
    return manifest


def build(destination):
    paths = collect()
    if destination.exists():
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    manifest = {"version": 1, "base_revision": revision, "files": {}}

    def store(z, name, content):
        entry = zipfile.ZipInfo(PREFIX + name, date_time=(1980, 1, 1, 0, 0, 0))
        entry.create_system = 3
        entry.external_attr = 0o100644 << 16
        z.writestr(entry, content, zipfile.ZIP_DEFLATED, compresslevel=6)

    with tempfile.TemporaryDirectory(dir=destination.parent) as staging:
        pending = Path(staging) / destination.name
        with zipfile.ZipFile(pending, "w") as z:
            for path in paths:
                content = (ROOT / path).read_bytes()
                manifest["files"][path.as_posix()] = {"bytes": len(content), "sha256": sha(content)}
                store(z, path.as_posix(), content)
            store(z, MANIFEST, (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode())
        verify(pending)
        pending.rename(destination)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    result = verify(args.archive) if args.verify else build(args.archive)
    print(f"{len(result['files'])} files, SHA-256 {sha(args.archive.read_bytes())}")


if __name__ == "__main__":
    main()
