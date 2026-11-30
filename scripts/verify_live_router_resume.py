"""Run a bounded POSIX interruption experiment against the real Router CLI."""
import argparse
import errno
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import psutil

ROOT = Path(__file__).resolve().parents[1]
ROUTER = ROOT / "router/run_router_readiness.py"


def read(path):
    until = time.monotonic() + .25
    while True:
        try:
            return json.loads(path.read_bytes())
        except OSError as error:
            # A Windows-backed WSL mount can briefly hide the name during replacement.
            if error.errno not in (errno.ENOENT, errno.ENODATA) or time.monotonic() >= until:
                raise
            time.sleep(.001)


def committed(directory):
    state = read(directory / "label_commit.json")
    streams = {}
    raw = {}
    for name, count in state["offsets"].items():
        path = directory / name
        payload = path.read_bytes()[:count] if count else b""
        assert len(payload) == count and (not payload or payload.endswith(b"\n"))
        assert hashlib.sha256(payload).hexdigest() == state["journal_sha256"][name]
        raw[name] = payload
        streams[name] = [json.loads(line) for line in payload.splitlines()]
    return state, streams, raw


def projected_labels(streams):
    pairs = streams["paired_results.jsonl"]
    keys = [row["key"] for row in pairs]
    assert len(set(keys)) == len(keys)
    result = {}
    for row in pairs:
        assert set(row["arms"]) == {"PI", "PE"}
        assert row["instance_id"] not in result
        result[row["instance_id"]] = {
            "fingerprint": row["fingerprint"],
            "key": row["key"],
            "arms": {arm: [entry["status"], entry["native"].get("optimal_objective")]
                     for arm, entry in row["arms"].items()},
        }
        assert all(status == "PROVEN" and type(objective) is int
                   for status, objective in result[row["instance_id"]]["arms"].values())
    return result


def alive(process):
    try:
        return process.is_running() and process.status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("original_ids", nargs="+")
    args = parser.parse_args()
    if os.name != "posix":
        parser.error("The fixture uses POSIX stop and interrupt signals")
    assert 2 <= len(args.original_ids) <= 8
    worker = args.worker.resolve(strict=True)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    reference, interrupted = (output / name for name in ("reference", "interrupted"))

    def launch(command, dest, extra, log):
        with (output / log).open("wb") as stream:
            return subprocess.Popen([sys.executable, "-B", str(ROUTER), command,
                                     "--worker", str(worker), "--output-dir", str(dest), *extra],
                                    cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)

    start = ["--budget-seconds", "45", "--pipeline-variant", "CBB_without_HGS",
             "--preprocess-cap-seconds", "3", "--caps", "1", "2", "4"]
    for name in args.original_ids:
        start += ["--original-id", name]

    with launch("start", reference, start, "reference.log") as process:
        assert process.wait(timeout=50) == 0
    ref_state, ref_streams, _ = committed(reference)
    ref_labels = projected_labels(ref_streams)
    assert len(ref_labels) >= 2, "At least two actual paired results are required"

    process = launch("start", interrupted, start, "interrupt.log")
    stopped = []
    try:
        controller = psutil.Process(process.pid)
        until = time.monotonic() + 45.
        ledger = interrupted / "label_commit.json"
        while process.poll() is None and time.monotonic() < until:
            if ledger.is_file():
                try:
                    state = read(ledger)
                except OSError as error:
                    if error.errno in (errno.ENOENT, errno.ENODATA):
                        continue
                    raise
                if (state["active"] and state["active"][0]["phase"] in ("PI", "PE")
                        and state["offsets"]["paired_results.jsonl"]):
                    for child in controller.children():
                        try:
                            if Path(child.exe()) != worker or not alive(child):
                                continue
                            os.kill(child.pid, signal.SIGSTOP)
                            stopped = [child, *child.children(recursive=True)]
                            before, _, prefix = committed(interrupted)
                            assert before["active"] == state["active"]
                            process.send_signal(signal.SIGINT)
                            break
                        except (psutil.NoSuchProcess, ProcessLookupError):
                            continue
            if stopped:
                break
            time.sleep(.001)
        if not stopped:
            raise RuntimeError("No in-flight native worker observed after a completed pair")
        assert process.wait(timeout=10) == 130
        assert not any(alive(p) for p in stopped)
    finally:
        if process.poll() is None:
            process.send_signal(signal.SIGINT)
            for child in stopped:
                if alive(child):
                    child.kill()
            process.wait(timeout=10)

    with launch("resume", interrupted, [], "resume.log") as process:
        assert process.wait(timeout=50) == 0
    state, streams, raw = committed(interrupted)
    labels = projected_labels(streams)
    assert state["config"] == ref_state["config"] == before["config"]
    assert not state["active"]
    assert all(raw[name].startswith(payload) for name, payload in prefix.items())
    cuts = [entry for entry in streams["censored_or_failed.jsonl"]
            if entry["event"] == "INTERRUPTED_BEFORE_COMMIT"]
    assert any(all(entry.get(key) == value for key, value in before["active"][0].items()) for entry in cuts)
    assert labels == ref_labels
    report = dict(labels=labels, terminated_pids=[p.pid for p in stopped],
                  interrupt_record=before["active"], recovery_events=cuts,
                  configuration_sha256=state["config"]["sha256"],
                  worker_sha256=state["config"]["worker_sha256"],
                  before_offsets=before["offsets"], final_offsets=state["offsets"],
                  journal_sha256=state["journal_sha256"], reference_budget=ref_state["budget"],
                  resumed_budget=state["budget"])
    (output / "verified.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
