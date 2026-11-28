"""Read-only legacy import: never merge or rewrite old journal transactions."""
from collections import Counter, defaultdict
from pathlib import Path
import pe_depth1_data as data
from pe_expanded_campaign import CampaignStore, COMPLETE, SNAPSHOTS, OPERATIONS, QUARANTINE, CENSORED, EVALUATION_CONFIG
from pe_balanced_scheduler import BUCKETS


def load(path, parents, inputs, check=lambda: None):
    result = dict(target_counts=Counter(), cursors={}, proven=set(), keys=set(),
                  target_keys=set(), manifest=None, excluded=0)
    if not path.exists():
        return result
    if not (path / CampaignStore.ledger).is_file():
        raise ValueError(f'Legacy directory has no committed journal: {path}')
    manifest = data.a1.read(path / 'manifest.json')
    cfg = manifest['config']
    if (cfg['split'] != 'train' or cfg['trajectory_source'] != 'original_order' or
            cfg['pipeline_variant'] != 'standalone_published_PE' or cfg['policy'] != data.POLICY or
            cfg['schema_sha256'] != data.SCHEMA['sha256']):
        raise ValueError('Legacy PE archive has incompatible provenance')
    for key, value in manifest['enrollment']['inputs'].items():
        if inputs.get(key) != value:
            raise ValueError(f'Legacy frozen evidence differs: {key}')
    source_hashes = manifest['solver_build']['source_sha256']
    for name, sha in source_hashes.items():
        if data.a1.sha(data.ROOT / name) != sha:
            raise ValueError(f'Legacy native source differs: {name}')
    store = CampaignStore(path, recover=False, check=check)
    if store.active or store.records[QUARANTINE] or set(store.snapshots) != set(store.valid):
        raise ValueError('Legacy archive must be a settled, fully labeled, non-quarantined campaign; keep it intact for review')
    by_fp = {p['fingerprint']: p for p in parents}
    captured = Counter()
    for sid, row in store.valid.items():
        check()
        parent = by_fp.get(row['parent']['fingerprint'])
        if parent is None or parent['canonical_sha256'] != row['parent']['canonical_sha256']:
            result['excluded'] += 1
            continue
        saved = store.snapshots[sid]
        if (row['evaluation_configuration'] != EVALUATION_CONFIG or row['validation_status'] != 'VERIFIED'
                or row['snapshot'] != saved['snapshot'] or data.state_id(parent, row['snapshot']) != sid):
            raise ValueError(f'Invalid legacy identity: {sid}')
        data.validate_snapshot(row['parent'], row['snapshot'])
        data.validate_vector(row, saved, require_teacher_job=False)
        result['keys'].add(sid)
        r = row['r']
        captured[(saved['operation_id'], r)] += 1
        if r in BUCKETS and parent['n'] >= r + 2:
            result['target_keys'].add(sid)
            result['target_counts'][r] += 1
            bucket = parent['parent_id'], r
            result['cursors'][bucket] = max(result['cursors'].get(bucket, 0), row['snapshot']['visit_index'])
    begins = {row['operation_id']: row for row in store.records[OPERATIONS] if row['event'] == 'begin'}
    for end in store.records[OPERATIONS]:
        if end['event'] != 'end' or end['mode'] != 'collect' or end.get('collection', {}).get('status') != 'PROVEN':
            continue
        begin = begins[end['operation_id']]
        parent = by_fp.get(begin['parent']['fingerprint'])
        if parent is None or parent['canonical_sha256'] != begin['parent']['canonical_sha256']:
            continue
        for r in end['depths']:
            # A multi-depth PROVEN operation may have filled one bucket early, so that
            # bucket is NOT exhausted unless it captured strictly fewer than requested.
            if r in BUCKETS and parent['n'] >= r + 2 and captured[end['operation_id'], r] < begin['request']['per_r']:
                result['proven'].add((parent['parent_id'], r))
    result['manifest'] = dict(path=path.relative_to(data.ROOT).as_posix() if path.is_relative_to(data.ROOT) else str(path),
        archive_manifest_sha256=data.a1.sha(path / 'manifest.json'), ledger_sha256=data.a1.sha(path / CampaignStore.ledger),
        stream_sha256={name: data.a1.sha(path / name) for name in store.streams},
        original_count=len(store.valid), eligible_count=len(result['keys']), target_count=len(result['target_keys']),
        excluded_by_pi_restrictions=result['excluded'], eligible_state_ids=sorted(result['keys']),
        target_state_ids=sorted(result['target_keys']))
    return result
