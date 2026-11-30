"""Verify PI journal bytes and recover a digest-attested completed-only dataset."""
import argparse
import hashlib
import json
import math
from pathlib import Path


COMPLETED = "completed_labels.jsonl"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def journal_rows(data, offset, expected=None):
    require(type(offset) is int and 0 <= offset <= len(data), "invalid committed offset")
    prefix = data[:offset]
    require(not prefix or prefix.endswith(b"\n"), "committed offset cuts a record")
    require(b"\r\n" not in prefix, "CRLF in byte-addressed journal")
    require(expected is None or sha256(prefix) == expected, "journal hash mismatch")
    rows = [json.loads(line) for line in prefix.splitlines()]
    require(all(isinstance(row, dict) for row in rows), "journal row must be an object")
    return rows


def witness_cost(requirements, order, capacity, tool_count):
    needs = [requirements[job] for job in order]
    future = [[len(order)] * tool_count for _ in range(len(order) + 1)]
    for k in range(len(order) - 1, -1, -1):
        future[k] = future[k + 1].copy()
        for tool in needs[k]:
            future[k][tool] = k
    loaded = set(sorted(range(tool_count), key=lambda t: (future[0][t], t))[:capacity])
    cost = 0
    for k, required in enumerate(needs):
        for tool in sorted(required - loaded):
            victim = max(loaded - required, key=lambda t: (future[k + 1][t], t))
            loaded.remove(victim)
            loaded.add(tool)
            cost += 1
    return cost


def validate_completed(rows):
    keys = set()
    for row in rows:
        key = row["state_sha256"]
        require(isinstance(key, str) and key not in keys, "duplicate or invalid completed state")
        keys.add(key)
        n, m, c = (row[name] for name in ("original_n", "m", "c"))
        matrix = row["requirements"]
        require(all(type(x) is int for x in (n, m, c)) and 0 < n and 0 < c <= m and len(matrix) == n
                and all(len(req) == m and all(type(x) is int and x in (0, 1) for x in req)
                        and sum(req) <= c for req in matrix), "invalid requirements")
        prefix, remaining, order = (row[name] for name in ("prefix", "remaining", "incumbent_solution"))
        for seq in (prefix + remaining, order):
            require(all(type(job) is int for job in seq) and sorted(seq) == list(range(n)),
                    "invalid job partition or witness")
        require(row["remaining_n"] == len(remaining), "invalid remaining count")
        needs = [{t for t, needed in enumerate(req) if needed} for req in matrix]
        require(type(row["U"]) is int and witness_cost(needs, order, c, m) == row["U"],
                "invalid incumbent objective")
        vector = row["Q1"]
        require(row["status"] == "COMPLETE" and row["fallback"] is False and bool(vector) and
                [item["job"] for item in vector] == remaining and
                all(type(item["Q1"]) is int and item["Q1"] > 0 for item in vector),
                "invalid candidate-cost vector")
        minimum = min(item["Q1"] for item in vector)
        winners = [item["job"] for item in vector if item["Q1"] == minimum]
        require(row["Q1_min"] == minimum and row["minimizing_jobs"] == winners and
                row["tie_count"] == len(winners) and row["selected_job"] in winners,
                "invalid minimum-cost label")
        require(len(row["features"]) == len(remaining) and all(
            len(features) == 31 and all(type(x) in (int, float) and math.isfinite(x) for x in features)
            for features in row["features"]), "invalid feature matrix")


def verify(directory, trusted_completed=None):
    ledger = json.loads((directory / "label_commit.json").read_bytes())
    require(isinstance(ledger.get("config"), dict), "missing campaign configuration")
    offsets = {name: offset for name, offset in ledger.items() if name.endswith(".jsonl")}
    require(COMPLETED in offsets, "missing completed journal offset")
    hashes = ledger.get("journal_sha256", {})
    require("journal_sha256" not in ledger or set(hashes) == set(offsets), "invalid hash manifest")
    report = {"journals": {}, "errors": [], "completed_rows": None}
    standalone = None
    for name, offset in offsets.items():
        require(Path(name).name == name, "invalid journal name")
        path = directory / name
        item = {"committed_offset": offset}
        report["journals"][name] = item
        try:
            if not path.is_file() and offset != 0:
                raise ValueError("missing journal")
            raw = path.read_bytes() if path.is_file() else b""
            item.update(bytes=len(raw), sha256=sha256(raw), crlf=raw.count(b"\r\n"))
            rows = journal_rows(raw, offset, hashes.get(name))
            item["uncommitted_bytes"] = len(raw) - offset
            if name == COMPLETED:
                validate_completed(rows)
                report["completed_rows"] = len(rows)
        except (OSError, TypeError, ValueError, KeyError) as error:
            report["errors"].append(f"{name}: {error}")
            if name == COMPLETED and item.get("crlf") and trusted_completed:
                lf = raw.replace(b"\r\n", b"\n")
                require(len(lf) == offset and sha256(lf) == trusted_completed,
                        "normalized completed stream does not match the trusted bytes")
                rows = journal_rows(lf, offset, hashes.get(name))
                validate_completed(rows)
                report["completed_rows"] = len(rows)
                item["verified_lf_sha256"] = sha256(lf)
                standalone = lf
    summary_path = directory / "summary.json"
    if summary_path.is_file():
        summary = json.loads(summary_path.read_bytes())
        report["historical_stop_reason"] = summary.get("stop_reason")
        if summary.get("committed_offsets", offsets) != offsets:
            report["errors"].append("summary and commit journal offsets disagree")
        if summary.get("completed_vectors", report["completed_rows"]) != report["completed_rows"]:
            report["errors"].append("summary and verified completed count disagree")
    report["journal_validation_passed"] = not report["errors"]
    return report, standalone


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--trusted-completed-sha256")
    parser.add_argument("--completed-copy", type=Path)
    args = parser.parse_args()
    try:
        report, standalone = verify(args.directory, args.trusted_completed_sha256)
        if args.completed_copy is not None:
            require(standalone is not None, "a verified normalized completed stream is required")
            with args.completed_copy.open("xb") as output:
                output.write(standalone)
            report["completed_copy"] = str(args.completed_copy)
    except (OSError, TypeError, ValueError, KeyError) as error:
        parser.exit(2, f"{error}\n")
    print(json.dumps(report, indent=2))
    return 0 if report["journal_validation_passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
