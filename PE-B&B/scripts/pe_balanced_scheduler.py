"""PI-style weighted, growing PE collection. Native teacher is unchanged."""
from collections import Counter

BUCKETS = (11, 12, 13, 10)
CAPS = {10: 30., 11: 45., 12: 120., 13: 180.}
WEIGHTS = {10: 15, 11: 40, 12: 25, 13: 20}
PARENT_CAP = 900.
DISCOVERY_SLICE = 5.
BATCH = 9


class BalancedScheduler:
    def __init__(self, parents, store, legacy, *, initial_waterline=1000):
        self.parents, self.store, self.legacy = parents, store, legacy
        self.caps = CAPS.copy()
        self.quotas = dict.fromkeys(BUCKETS, max(initial_waterline, int(store.scheduler.get("waterline", initial_waterline))))
        self.initial_waterline = initial_waterline
        self.retry_censored = False
        self.by_depth = {r: [p for p in parents if p['n'] >= r + 2] for r in BUCKETS}
        self.indices = {int(r): i for r, i in store.scheduler.get('parents', {}).items()}
        self.spent = Counter()
        self.parent_spent = Counter()
        self._operation_index = 0
        self.refresh()

    def refresh(self):
        # Actual charged controller worker wall time, including discovery/censoring.
        from pe_depth1_store import OPERATIONS
        records = self.store.records[OPERATIONS]
        for row in records[self._operation_index:]:
            if row['event'] != 'end':
                continue
            seconds = row.get('worker_s')
            if seconds is None:
                # Crash recovery: charge the original reservation conservatively.
                seconds = row.get('reserved_cap_s', 0.)
            self.spent[row['r']] += seconds
            self.parent_spent[row['original_instance_id']] += seconds
        self._operation_index = len(records)

    def rebuild(self):
        return type(self)(self.parents, self.store, self.legacy, initial_waterline=self.initial_waterline)

    def observe(self, key):
        self.refresh()

    def counts(self):
        result = self.legacy['target_counts'].copy()
        for (_, r), count in self.store.bucket_complete.items():
            result[r] += count
        return result

    def parent_left(self, key):
        return max(0., PARENT_CAP - self.parent_spent[key])

    def cursor(self, key):
        end = self.store.collections.get(key, {})
        collection = end.get('collection', {})
        # A single-depth native TIME_LIMIT/NODE_LIMIT emits all captured states
        # before returning. Only the fully traversed prefix can be skipped.
        visited = max(0, collection.get('nodes', 0) - 1) if collection.get('status') in {
            'TIME_LIMIT', 'NODE_LIMIT'} else 0
        return max(visited, end.get('after_visit', 0), self.legacy['cursors'].get(key, 0), max((row['snapshot']['visit_index']
            for row in self.store.by_bucket.get(key, {}).values()), default=0))

    def retryable(self, last, key):
        return (last.get('failure_reason') in {'GLOBAL_DEADLINE', 'CONTROLLER_INTERRUPTED',
                'NATIVE_BATCH_TIME_LIMIT', 'VECTOR_CONTROLLER_TIMEOUT', 'VECTOR_TIME_LIMIT'}
                and last.get('vector_cap_s', self.caps[key[1]]) < self.caps[key[1]] - 1e-6
                and self.parent_left(key[0]) > last['vector_cap_s'] + .5)

    def action(self, key):
        if self.parent_left(key[0]) <= .05:
            return None
        for sid, row in self.store.by_bucket.get(key, {}).items():
            if sid in self.store.quarantined or sid in self.legacy['keys'] or sid in self.store.complete_keys:
                continue
            last = self.store.latest.get(sid)
            if last is None or self.retryable(last, key):
                return 'evaluate', [row]
        previous = self.store.collections.get(key, {}).get('collection', {}).get('status')
        if previous == 'PROVEN' or key in self.legacy['proven']:
            return None
        if previous == 'ERROR':
            raise RuntimeError(f'Native discovery failed for {key}; inspect worker logs')
        return 'collect', BATCH

    def pick(self, busy, workers=None):
        self.refresh()
        counts = self.counts()
        discovering = any(begin['mode'] == 'collect' for begin, _ in busy.values())
        evaluating = sum(begin['mode'] == 'evaluate' for begin, _ in busy.values())
        pending, inflight = Counter(), Counter()
        for begin, _ in busy.values():
            if begin['mode'] == 'evaluate':
                inflight[begin['r']] += len(begin.get('state_ids', ())) or 1
        # Compute demand and bounded ready queues. A parent with active work
        # cannot be launched again, but its pending work still counts.
        potential, candidates = set(), {}
        for r, group in self.by_depth.items():
            start = self.indices.get(r, 0)
            candidates[r] = []
            for offset in range(len(group)):
                pos = (start + offset) % len(group)
                parent = group[pos]
                key = parent['parent_id'], r
                action = self.action(key)
                if not action:
                    continue
                potential.add(r)
                if action[0] == 'evaluate':
                    # All ready states in this bucket, excluding active state IDs.
                    active_ids = set(busy[key[0]][0].get('state_ids', ())) if key[0] in busy else set()
                    for sid, row in self.store.by_bucket.get(key, {}).items():
                        if sid in active_ids or sid in self.store.complete_keys or sid in self.store.quarantined or sid in self.legacy['keys']:
                            continue
                        last = self.store.latest.get(sid)
                        if last is None or self.retryable(last, key):
                            pending[r] += 1
                if key[0] in busy:
                    continue
                candidates[r].append((offset, parent, pos, action))
        if not potential:
            return None
        level = next(iter(self.quotas.values()))
        while all(counts[r] >= level for r in potential):
            level *= 2
        self.quotas = dict.fromkeys(BUCKETS, level)
        active = [r for r in potential if counts[r] + inflight[r] < level]
        if not active:
            return None
        # Same PI queue bounds: at most 18 queued snapshots overall, and
        # max(2, evaluators) ready snapshots per active depth.
        workers = workers or 4
        queue_left = max(18, 2 * workers) - sum(pending[r] for r in active)
        choices = {}
        for r in active:
            for offset, parent, pos, action in candidates[r]:
                if action[0] == 'evaluate':
                    if evaluating >= workers:
                        continue
                else:
                    if discovering:
                        continue
                    quota = min(BATCH, level - counts[r] - inflight[r] - pending[r],
                                max(2, workers) - pending[r], queue_left)
                    if quota <= 0:
                        continue
                    action = ('collect', quota)
                rank = (action[0] != 'evaluate', offset)
                if r not in choices or rank < choices[r][0]:
                    choices[r] = (rank, parent, pos, action)
        work = self.spent.copy()
        for begin, worker in busy.values():
            work[begin['r']] += max(0., worker.clock() - worker.begun)
        ranked = sorted(choices, key=lambda r: (work[r] / WEIGHTS[r], counts[r], BUCKETS.index(r)))
        if not ranked:
            return None
        r = ranked[0]
        _, parent, pos, action = choices[r]
        self.indices[r] = (pos + 1) % len(self.by_depth[r])
        return parent, r, action, dict(parents=self.indices.copy(), waterline=level,
                                      worker_seconds=dict(work), counts=dict(counts))

    def all_quotas_met(self):
        return False  # Waterline is never a terminal fixed quota.
