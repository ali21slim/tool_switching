"""Audit every catalog/source record, normalized byte stream and split."""
from collections import Counter
import csv
import sys

from fetch_benchmarks import FAMILIES, ROOT, read_lock, verify_checkout
from prepare_benchmarks import (CATALOG, COLUMNS, checked_path, read_canonical,
                                record_for, sha256, source_files, split_for_hash, unique_records)


def audit():
    verify_checkout(read_lock())
    with CATALOG.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != COLUMNS:
            raise ValueError("catalog columns do not match the required schema/order")
        records = list(reader)
    if any(set(record) != set(COLUMNS) or any(value is None for value in record.values()) for record in records):
        raise ValueError("malformed catalog row")
    unique_records(records)
    discovered = {source.relative_to(ROOT).as_posix(): family for family, source in source_files()}
    cataloged = {record["source_relative_path"] for record in records}
    if cataloged != set(discovered):
        raise ValueError(f"catalog coverage mismatch: missing={sorted(set(discovered) - cataloged)}, unexpected={sorted(cataloged - set(discovered))}")
    contents = Counter()
    content_splits = {}
    normalized_paths = set()
    for record in records:
        source_name = record["source_relative_path"]
        source = checked_path(source_name)
        expected, content = record_for(discovered[source_name], source)
        if record != expected:
            mismatched = [key for key in COLUMNS if record.get(key) != expected[key]]
            raise ValueError(f"{source_name}: catalog discrepancy in {mismatched}")
        target = checked_path(record["normalized_path"])
        normalized_paths.add(target.resolve())
        data = target.read_bytes()
        read_canonical(data)
        digest = sha256(data)
        if data != content or digest != record["canonical_sha256"]:
            raise ValueError(f"{record['normalized_path']}: canonical content/hash mismatch")
        if record["split"] != split_for_hash(digest):
            raise ValueError(f"{source_name}: incorrect deterministic split")
        if digest in content_splits and content_splits[digest] != record["split"]:
            raise ValueError("duplicate content crosses splits")
        content_splits[digest] = record["split"]
        contents[digest] += 1
    actual = {p.resolve() for p in (ROOT / "data/normalized").rglob("*") if p.is_file()}
    if actual != normalized_paths:
        raise ValueError("normalized tree contains uncataloged or missing files")
    counts = Counter(record["family"] for record in records)
    print("Family counts: " + ", ".join(f"{f}={counts[f]}" for f in FAMILIES))
    print(f"Total instances: {len(records)}")
    splits = Counter(record["split"] for record in records)
    print("Split counts: " + ", ".join(f"{split}={splits[split]}" for split in ("train", "validation", "test")))
    print(f"Duplicate canonical contents: {sum(count > 1 for count in contents.values())} groups, "
          f"{sum(count - 1 for count in contents.values())} additional records")
    return records


if __name__ == "__main__":
    try:
        audit()
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Audit failed: {error}", file=sys.stderr)
        sys.exit(1)
