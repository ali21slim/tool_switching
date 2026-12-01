"""Interrupt the real two-worker pilot controller and verify durable resume."""

import argparse
import os
import subprocess
import sys
import time

import psutil

from audit import OUT, freeze, read, require, sha


def saved(output):
    return {path.relative_to(output).as_posix(): sha(path)
            for pattern in ("*/preprocess.json", "*/discovery.json", "*/labels/*.json")
            for path in output.glob(pattern)}


def start(output):
    args = [sys.executable, "-B", str(OUT / "collection.py"), "pilot",
            "--count", "6", "--name", output.name]
    log = output / "controller.log"
    output.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as stream:
        return subprocess.Popen(args, stdout=stream, stderr=subprocess.STDOUT, cwd=OUT)


def children(process):
    try:
        return psutil.Process(process.pid).children(recursive=True)
    except psutil.NoSuchProcess:
        return []


def wait_for_active(process, output, target):
    end = time.monotonic() + 115.
    while time.monotonic() < end and process.poll() is None:
        for path in sorted(output.glob(f"*/raw/{target}/*/stdout.jsonl")):
            sample = path.read_bytes()
            if target == "discovery":
                started = b'"event":"branching_state"' in sample and b'"event":"result"' not in sample
            else:
                started = b'"status":"CANDIDATE_COMPLETE"' in sample and b'"event":"result"' not in sample
            if started:
                active = children(process)
                if active:
                    return path, active
        time.sleep(.02)
    raise RuntimeError(f"Could not observe a running {target} worker")


def run(target, version):
    output = OUT / "verification" / f"recovery-{target}-{version}"
    report = output / "interruption.json"
    if report.exists():
        return read(report)
    controller = start(output)
    try:
        path, active = wait_for_active(controller, output, target)
        before = saved(output)
        controller.kill()
        controller.wait(timeout=10)
        _, living = psutil.wait_procs(active, timeout=5)
        require(not living, f"Orphaned native workers: {[item.pid for item in living]}")
        require(b'"event":"result"' not in path.read_bytes(), "Selected native stage had already completed")
        require(all(sha(output / name) == digest for name, digest in before.items()),
                "A committed result changed during interruption")
    finally:
        if controller.poll() is None:
            controller.kill()
            controller.wait(timeout=10)
    resumed = start(output)
    try:
        status = resumed.wait(timeout=420)
        require(status == 0, f"Resumed controller failed: {output / 'controller.log'}")
    finally:
        if resumed.poll() is None:
            resumed.kill()
            resumed.wait(timeout=10)
    after = saved(output)
    require(all(after[name] == digest for name, digest in before.items()),
            "Resume changed existing committed results")
    labels = [read(output / name)["state_key"] for name in after if "/labels/" in name]
    require(len(labels) == len(set(labels)), "Resume committed duplicate labels")
    result = dict(stage=target, interrupted_raw=path.relative_to(output).as_posix(),
                  child_pids=[item.pid for item in active], orphan_count=0, preserved=len(before),
                  completed_after_resume=len(after), labels=len(labels), resumed_exit_code=status,
                  mode=os.name)
    freeze(report, result)
    print(result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=("discovery", "teacher"))
    parser.add_argument("--version", default="v2", choices=("v2", "v3"))
    args = parser.parse_args()
    run(args.stage, args.version)
