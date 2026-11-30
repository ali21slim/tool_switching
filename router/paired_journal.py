"""Committed streams and cumulative wall-clock accounting for paired Router runs."""

import copy
from contextlib import suppress
import hashlib
import json
import os
from pathlib import Path
import tempfile
import threading
import time

import run_cbb as router

targeted = router.targeted
CLOCK = time.perf_counter
PRE = "preprocess_records.jsonl"
ARMS = "attempts.jsonl"
PAIRS = "paired_results.jsonl"
CUTS = "censored_or_failed.jsonl"
STREAMS = (PRE, ARMS, PAIRS, CUTS)
LEDGER = "label_commit.json"


def atomic_bytes(path, content):
    scratch = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp",
                                         delete=False) as stream:
            scratch = Path(stream.name)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        targeted.replace_with_retry(scratch, path)
        if os.name != "nt":
            fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    finally:
        if scratch is not None:
            try:
                scratch.unlink()
            except OSError:
                pass


def json_line(value):
    return (json.dumps(value, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def atomic_json(path, value):
    atomic_bytes(path, json_line(value))


class Journal:
    """The caller holds the directory writer lock for every mutation."""

    def __init__(self, directory, *, new_limit=None, request=None, repair=False):
        self.directory = directory
        self.path = directory / LEDGER
        self.write_failed = False
        if new_limit is not None:
            if self.path.exists() or any((directory / name).exists() for name in STREAMS):
                raise ValueError("Output already contains a campaign. Use resume.")
            self.state = dict(version=1, offsets=dict.fromkeys(STREAMS, 0), config=None,
                              journal_sha256=dict.fromkeys(STREAMS, hashlib.sha256().hexdigest()),
                              budget=dict(limit_seconds=new_limit, spent_seconds=0., reserved_through_seconds=0.),
                              active=[], stop_reason=None, invocation=0, request=request)
            atomic_json(self.path, self.state)
        else:
            self.state = targeted.a1.read(self.path)
        if self.state["version"] != 1 or set(self.state["offsets"]) != set(STREAMS):
            raise ValueError("Unknown paired journal version")
        self.rows = {}
        self.digests = {}
        sizes = {}
        saved_hashes = self.state.get("journal_sha256")
        if saved_hashes is not None and set(saved_hashes) != set(STREAMS):
            raise ValueError("Invalid journal hash manifest")
        for stream, offset in self.state["offsets"].items():
            path = directory / stream
            size = path.stat().st_size if path.exists() else 0
            if type(offset) is not int or not 0 <= offset <= size:
                raise ValueError(f"Invalid committed offset for {stream}")
            digest = hashlib.sha256()
            rows = []
            if offset:
                for line in targeted.committed_lines((path,), offset):
                    digest.update(line)
                    rows.append(json.loads(line))
            if saved_hashes is not None and digest.hexdigest() != saved_hashes[stream]:
                raise ValueError(f"Invalid committed journal hash for {stream}")
            self.rows[stream] = rows
            self.digests[stream] = digest
            sizes[stream] = size
        if repair:
            for stream, offset in self.state["offsets"].items():
                if sizes[stream] == offset:
                    continue
                path = directory / stream
                with path.open("r+b") as file:
                    file.truncate(offset)
                    file.flush()
                    os.fsync(file.fileno())

    def commit(self, changes=None, records=None):
        if self.write_failed:
            raise RuntimeError("Previous transaction failed. Reopen from durable offsets.")
        records = records or {}
        state = copy.deepcopy(self.state)
        state.update(changes or {})
        digests = self.digests.copy()
        try:
            for name, rows in records.items():
                if not rows:
                    continue
                offset = state["offsets"][name]
                payload = b"".join(map(json_line, rows))
                digests[name] = digests[name].copy()
                digests[name].update(payload)
                with (self.directory / name).open("ab") as stream:
                    if stream.tell() != offset:
                        raise ValueError(f"Unexpected uncommitted tail in {name}")
                    stream.write(payload)
                    stream.flush()
                    os.fsync(stream.fileno())
                    state["offsets"][name] = stream.tell()
            state["journal_sha256"] = {name: digest.hexdigest() for name, digest in digests.items()}
            atomic_json(self.path, state)
        except BaseException:
            self.write_failed = True
            raise
        self.state = state
        self.digests = digests
        for name, rows in records.items():
            self.rows[name].extend(rows)


class CampaignBudget(router.balanced.Deadline):
    """Charge live wall time and conservatively debit an unclean in-flight reservation."""

    def __init__(self, journal, began, clock=CLOCK, reserve_seconds=None, limit_seconds=None):
        self.journal = journal
        saved = journal.state["budget"]
        saved_limit = targeted.wall_seconds(saved["limit_seconds"])
        spent = targeted.wall_seconds(saved["spent_seconds"])
        leased = targeted.wall_seconds(saved["reserved_through_seconds"])
        if not spent <= leased <= saved_limit:
            raise ValueError("Invalid campaign wall-clock lease")
        self.limit = saved_limit if limit_seconds is None else targeted.wall_seconds(limit_seconds)
        self.prior = leased
        self.recovery_debit = self.prior - spent
        self.reserve = min(8., max(.15, self.limit * .10)) if reserve_seconds is None else targeted.wall_seconds(reserve_seconds)
        super().__init__(began, max(0., self.limit - self.prior), clock)
        self.work_deadline = self.deadline - self.reserve
        self.setup = True

    def __enter__(self):
        self.finished = threading.Event()
        self.processes = set()

        def watchdog():
            while (left := self.deadline - self.clock()) > 0:
                if self.finished.wait(min(left, threading.TIMEOUT_MAX)):
                    return
            try:
                for worker in tuple(self.processes):
                    child = worker.child
                    if child is not None:
                        with suppress(OSError):
                            targeted.a2.kill_tree(child, worker.job)
            finally:
                os._exit(124)

        self.watchdog = threading.Thread(target=watchdog, daemon=True)
        self.watchdog.start()
        return self

    def spent(self):
        return min(self.limit, self.prior + max(0., self.clock() - self.start))

    def __exit__(self, *_):
        try:
            for process in tuple(self.processes):
                process.stop()
        finally:
            super().__exit__(*_)

    def left(self):
        return max(0., self.work_deadline - self.clock())

    def checkpoint(self, *, lease=None, active=None, records=None, **changes):
        spent = self.spent()
        reserved = self.journal.state["budget"]["reserved_through_seconds"] if lease is None else spent + lease
        changes["budget"] = dict(limit_seconds=self.limit, spent_seconds=spent,
                                 reserved_through_seconds=min(self.limit, max(spent, reserved)))
        if active is not None:
            changes["active"] = active
        self.journal.commit(changes, records)

    def begin(self):
        prior = self.journal.state
        recovered = [dict(item, event="INTERRUPTED_BEFORE_COMMIT", invocation=prior["invocation"])
                     for item in prior["active"]]
        if self.recovery_debit:
            recovered.append(dict(event="UNCLEAN_BUDGET_RESERVATION", charged_seconds=self.recovery_debit,
                                  invocation=prior["invocation"]))
        self.checkpoint(lease=min(4., self.left()), active=[], invocation=prior["invocation"] + 1,
                        stop_reason=None, records={CUTS: recovered})

    def check(self):
        super().check()
        if self.setup and self.journal.state["budget"]["reserved_through_seconds"] - self.spent() < 1.:
            self.checkpoint(lease=min(4., self.left()))

    def book(self, phases, cap):
        # Dispatch/transport and stream flushes are included in charged time.
        if self.left() < cap + .20:
            raise targeted.BudgetExpired
        self.checkpoint(lease=min(self.left(), cap + 2.), active=phases)

    def finish(self, summary):
        atomic_json(self.journal.directory / "budget.json", dict(
            limit_seconds=self.limit, spent_seconds=self.spent(), reserved_through_seconds=0.,
            checkpoint="label_commit.json", measurement="before final durable ledger commit"))
        self.checkpoint(lease=0., active=[], stop_reason=summary["stop_reason"])
