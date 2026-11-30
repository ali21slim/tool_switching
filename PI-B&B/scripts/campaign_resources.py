"""Admission and process-tree memory accounting for campaign watchdogs."""
import os
import threading
import time

import psutil

initialization_lock = threading.Lock()


def positive_size(value, name):
    if type(value) is not int or not 0 < value <= (1 << 63) - 1:
        raise ValueError(f"{name} must be a positive integer in range")
    return value


def setting(name, default):
    raw = os.environ.get(name)
    if raw is None:
        return default
    if not raw.isascii() or not raw.isdecimal():
        raise ValueError(f"{name} must be a positive decimal integer")
    return positive_size(int(raw), name)


class AdmissionError(OSError):
    """No worker can safely start with the requested budget."""


class CampaignMemory:
    def __init__(self, limit, *, headroom_percent=20, workers=None, sample_interval=.05):
        self.limit = positive_size(limit, "campaign memory")
        if type(headroom_percent) is not int or not 0 <= headroom_percent < 100:
            raise ValueError("Memory headroom must be an integer percent from 0 to 99")
        self.workers = None if workers is None else positive_size(workers, "workers")
        self.headroom = headroom_percent
        self.controller = psutil.Process()
        self.interval = sample_interval
        self.last_sample = float("-inf")
        self.peak = 0
        self.active = {}
        self.lock = threading.Lock()

    def acquire(self, worker, requested):
        positive_size(requested, "worker memory")
        with self.lock:
            reserved = sum(self.active.values())
            available = psutil.virtual_memory().available
            free = min(self.limit - self.controller.memory_info().rss,
                       available * (100 - self.headroom) // 100) - reserved
            if (self.workers is not None and len(self.active) >= self.workers) or free <= 0:
                raise AdmissionError("CAMPAIGN_MEMORY_ADMISSION")
            granted = min(requested, free)
            self.active[worker] = granted
            return granted

    def release(self, worker):
        with self.lock:
            self.active.pop(worker, None)

    @staticmethod
    def tree_rss(child):
        if child is None:
            return 0
        try:
            root = psutil.Process(child.pid)
            processes = [root, *root.children(recursive=True)]
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return 0
        total = 0
        for process in processes:
            try:
                total += process.memory_info().rss
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return total

    def check(self, worker):
        with self.lock:
            now = time.monotonic()
            if now - self.last_sample >= self.interval:
                total = self.controller.memory_info().rss
                for item, cap in self.active.items():
                    rss = self.tree_rss(item.child)
                    total += rss
                    item.peak_tree_rss_bytes = max(item.peak_tree_rss_bytes, rss)
                    if rss > cap:
                        item.resource_reason = "MEMORY_LIMIT"
                self.peak = max(self.peak, total)
                if total > self.limit:
                    # A controller overage leaves no safe capacity; stop all active workers.
                    for item in self.active:
                        item.resource_reason = "AGGREGATE_MEMORY_LIMIT"
                self.last_sample = now
            return worker.resource_reason
