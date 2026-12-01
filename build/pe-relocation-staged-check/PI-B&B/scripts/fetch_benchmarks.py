"""Acquire and verify the pinned classical HGS-SSP benchmark source."""
import datetime
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = "https://github.com/jordanamecler/HGS-SSP.git"
FAMILIES = ("Yanasse", "Crama", "Catanzaro", "Mecler")
CHECKOUT = ROOT / "data/raw/hgs_ssp"
LOCK = ROOT / "data/source.lock.json"


def git(*args, cwd=None):
    if not shutil.which("git"):
        raise RuntimeError("git is unavailable; install git and put it on PATH")
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip() or result.stdout.strip()}")
    return result.stdout.strip()


def read_lock():
    data = json.loads(LOCK.read_text(encoding="utf-8"))
    if data.get("upstream_url") != UPSTREAM or not re.fullmatch(r"[0-9a-f]{40}", data.get("commit", "")):
        raise ValueError(f"invalid provenance lock: {LOCK}")
    if not data.get("retrieved_utc"):
        raise ValueError("provenance lock lacks retrieval timestamp")
    return data


def verify_checkout(lock=None):
    if not (CHECKOUT / ".git").exists():
        raise RuntimeError(f"not a git checkout: {CHECKOUT}")
    if git("rev-parse", "--show-toplevel", cwd=CHECKOUT).replace("\\", "/").lower() != CHECKOUT.as_posix().lower():
        raise RuntimeError("benchmark checkout resolves to a different repository")
    origin = git("remote", "get-url", "origin", cwd=CHECKOUT)
    if origin != UPSTREAM:
        raise RuntimeError(f"benchmark origin mismatch: expected {UPSTREAM}, found {origin}")
    commit = git("rev-parse", "HEAD", cwd=CHECKOUT)
    if lock and commit != lock["commit"]:
        raise RuntimeError(f"benchmark HEAD mismatch: expected {lock['commit']}, found {commit}")
    dirty = git("status", "--porcelain=v1", "--untracked-files=all", "--ignored", "--", "Instances/", cwd=CHECKOUT)
    if dirty:
        raise RuntimeError(f"benchmark directories contain modified, staged, deleted, untracked or ignored files:\n{dirty}")
    missing = [family for family in FAMILIES if not (CHECKOUT / "Instances" / family).is_dir()]
    if missing:
        raise RuntimeError("missing required benchmark directories: " + ", ".join(missing))
    return commit


def fetch():
    lock = read_lock() if LOCK.exists() else None
    if not CHECKOUT.exists():
        CHECKOUT.parent.mkdir(parents=True, exist_ok=True)
        git("clone", "--depth", "1", UPSTREAM, str(CHECKOUT))
        if lock:
            try:
                git("fetch", "--depth", "1", "origin", lock["commit"], cwd=CHECKOUT)
                git("checkout", "--detach", lock["commit"], cwd=CHECKOUT)
            except RuntimeError as error:
                raise RuntimeError(f"cannot restore locked commit {lock['commit']}: {error}") from error
    commit = verify_checkout(lock)
    if lock is None:
        lock = {"upstream_url": UPSTREAM, "commit": commit,
                "retrieved_utc": datetime.datetime.now(datetime.timezone.utc).isoformat()}
        LOCK.parent.mkdir(parents=True, exist_ok=True)
        LOCK.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Verified {UPSTREAM} at {commit}")
    print("Family file counts (before format inspection): " + ", ".join(
        f"{family}={sum(p.is_file() for p in (CHECKOUT / 'Instances' / family).rglob('*'))}" for family in FAMILIES))
    return lock


if __name__ == "__main__":
    try:
        fetch()
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Acquisition failed: {error}", file=sys.stderr)
        sys.exit(1)
