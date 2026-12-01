"""Normalize the formats defined by upstream Parameters::readFile()."""
from collections import Counter
import csv
import hashlib
import io
from pathlib import Path, PurePosixPath
import re
import sys

from fetch_benchmarks import CHECKOUT, FAMILIES, LOCK, ROOT, read_lock, verify_checkout

COLUMNS = ["instance_id", "family", "source_relative_path", "normalized_path", "n_jobs",
           "n_tools", "capacity", "raw_sha256", "canonical_sha256", "split"]
CATALOG = ROOT / "data/catalog.csv"
# Directory documentation: this file contains only the original Crama source
# URL. Upstream getFiles() selects instance prefixes inside Tabela directories
# (README's example is Tabela1/s1n001), not this parent-directory link document.
EXCLUSIONS = {"Crama/LINK.txt": "http://www.econ.kuleuven.ac.be/public/NDBAE03/instancesIJFMS.htm"}


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def integers(line, count):
    tokens = line.split()
    if len(tokens) != count or any(not re.fullmatch(r"[+-]?[0-9]+", token) for token in tokens):
        raise ValueError(f"expected exactly {count} integer fields")
    return [int(token) for token in tokens]


def validate(n, m, c, matrix):
    if n < 1 or m < 1 or not 1 <= c <= m:
        raise ValueError("invalid dimensions or capacity")
    if len(matrix) != n or any(len(row) != m for row in matrix):
        raise ValueError("wrong matrix shape")
    for j, row in enumerate(matrix):
        if any(value not in (0, 1) for value in row):
            raise ValueError(f"nonbinary entries in job {j}")
        if sum(row) > c:
            raise ValueError(f"job {j} exceeds capacity")


def canonical_bytes(n, m, c, matrix):
    validate(n, m, c, matrix)
    text = f"SSP1\n{n} {m} {c}\n" + "".join(" ".join(map(str, row)) + "\n" for row in matrix)
    return text.encode("ascii")


def read_canonical(data):
    lines = data.decode("ascii").splitlines()
    if len(lines) < 2 or lines[0] != "SSP1":
        raise ValueError("expected SSP1 header and dimensions")
    n, m, c = integers(lines[1], 3)
    if n < 1 or m < 1 or not 1 <= c <= m:
        raise ValueError("invalid dimensions or capacity")
    if len(lines) != n + 2:
        raise ValueError("wrong row count or trailing data")
    matrix = [integers(line, m) for line in lines[2:]]
    validate(n, m, c, matrix)
    return n, m, c, matrix


def parse_raw(data, family):
    """Upstream lines[i][j]: raw row j is tool j, column i is job i.

    Yanasse has n m c on one header line; all other families have these
    values on three separate lines. Both formats have m rows of n entries.
    Reject malformed input rather than reproducing upstream's unchecked reads.
    """
    if family not in FAMILIES:
        raise ValueError(f"unknown family {family}")
    lines = data.decode("ascii").splitlines()
    header = 1 if family == "Yanasse" else 3
    if len(lines) < header:
        raise ValueError("missing raw header")
    if family == "Yanasse":
        n, m, c = integers(lines[0], 3)
    else:
        n, m, c = [integers(line, 1)[0] for line in lines[:3]]
    if n < 1 or m < 1 or not 1 <= c <= m:
        raise ValueError("invalid raw dimensions or capacity")
    if len(lines) != header + m:
        raise ValueError(f"expected exactly {m} tool rows")
    tools_by_jobs = [integers(line, n) for line in lines[header:]]
    matrix = [[tools_by_jobs[t][j] for t in range(m)] for j in range(n)]
    validate(n, m, c, matrix)
    return n, m, c, matrix


def split_for_hash(digest):
    bucket = int(digest[:16], 16) % 10
    return "train" if bucket <= 6 else "validation" if bucket == 7 else "test"


def source_files():
    files = []
    base = CHECKOUT / "Instances"
    for family in FAMILIES:
        directory = base / family
        if not directory.is_dir():
            raise ValueError(f"missing family directory: {directory}")
        for path in sorted(directory.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(base).as_posix()
            if relative in EXCLUSIONS:
                if path.read_text(encoding="ascii").strip() != EXCLUSIONS[relative]:
                    raise ValueError(f"excluded documentation changed unexpectedly: {relative}")
                continue
            files.append((family, path))
    return sorted(files, key=lambda item: item[1].as_posix())


def record_for(family, source):
    try:
        raw = source.read_bytes()
        n, m, c, matrix = parse_raw(raw, family)
        content = canonical_bytes(n, m, c, matrix)
        relative = source.relative_to(CHECKOUT / "Instances" / family)
        target = Path("data/normalized") / family / relative.with_suffix(".ssp")
        instance_id = family + "__" + relative.with_suffix("").as_posix().replace("/", "__")
        digest = sha256(content)
        return dict(zip(COLUMNS, [instance_id, family, source.relative_to(ROOT).as_posix(), target.as_posix(),
                                 str(n), str(m), str(c), sha256(raw), digest, split_for_hash(digest)])), content
    except (OSError, ValueError) as error:
        raise ValueError(f"{source.relative_to(ROOT).as_posix()}: {error}") from error


def checked_path(value):
    relative = PurePosixPath(value)
    if "\\" in value or relative.is_absolute() or ".." in relative.parts or relative.as_posix() != value:
        raise ValueError(f"not a repository-relative POSIX path: {value}")
    path = ROOT / value
    if not path.resolve().is_relative_to(ROOT.resolve()):
        raise ValueError(f"path escapes repository: {value}")
    return path


def unique_records(records):
    ids, paths, sources = set(), set(), set()
    for record in records:
        for key, seen in (("instance_id", ids), ("normalized_path", paths), ("source_relative_path", sources)):
            value = record[key].casefold()
            if value in seen:
                raise ValueError(f"catalog {key} collision: {record[key]}")
            seen.add(value)


def write_if_changed(path, content):
    if path.exists() and path.read_bytes() == content:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def prepare():
    if not LOCK.exists():
        raise ValueError("missing data/source.lock.json; run scripts/fetch_benchmarks.py first")
    verify_checkout(read_lock())
    prepared = [record_for(family, path) for family, path in source_files()]
    unique_records([record for record, _ in prepared])
    for record, content in prepared:
        write_if_changed(checked_path(record["normalized_path"]), content)
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(record for record, _ in prepared)
    write_if_changed(CATALOG, output.getvalue().encode("utf-8"))
    counts = Counter(record["family"] for record, _ in prepared)
    print(f"Normalized {len(prepared)} instances: " + ", ".join(f"{f}={counts[f]}" for f in FAMILIES))
    for family in FAMILIES:
        record = min((r for r, _ in prepared if r["family"] == family),
                     key=lambda r: (int(r["n_jobs"]), int(r["n_tools"]), int(r["capacity"]), r["normalized_path"]))
        print(f"{family}: {record['normalized_path']}")
    for path in EXCLUSIONS:
        print(f"Excluded documented source link: data/raw/hgs_ssp/Instances/{path}")


if __name__ == "__main__":
    try:
        prepare()
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Normalization failed: {error}", file=sys.stderr)
        sys.exit(1)
