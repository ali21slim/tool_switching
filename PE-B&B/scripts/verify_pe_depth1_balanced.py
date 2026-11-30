"""Read-only structural/provenance verification of the balanced PE training union.
Does not recompute native Q_PE costs or change any journals.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
sys.dont_write_bytecode = True
import run_pe_depth1_expanded  # sets the existing PE audit import path
import pe_depth1_data as data
from pe_depth1_store import COMPLETE, OPERATIONS, SNAPSHOTS, writer
from pe_expanded_campaign import CampaignStore, QUARANTINE, EVALUATION_CONFIG, label_fields, semantic_key, snapshot_hash
from pe_balanced_scheduler import BUCKETS
from pe_expanded_sources import roster
from pe_balanced_legacy import load
from pe_e11_inputs import validate_snapshot, validate_label


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def verify(out, legacy_path=None):
    manifest = data.a1.read(out / 'manifest.json')
    config = manifest['config']
    require(config['schema'] == 'pe_depth1_balanced_v1' and config['split'] == 'train'
            and config['feature_schema_sha256'] == data.SCHEMA['sha256'], 'Incompatible campaign schema')
    enrolled = roster('train', [Path(p) for p in config['reserved_manifests']], balanced=True)
    parents = {p['parent_id']: p for p in enrolled['parents'] if p['n'] >= 12}
    require(enrolled['inputs'] == manifest['frozen']['inputs'] and list(parents.values()) == manifest['frozen']['parents'],
            'Frozen roster differs')
    legacy_path = legacy_path or data.ROOT / config['legacy_archive']
    legacy = load(legacy_path, enrolled['parents'], enrolled['inputs'])
    require(legacy['manifest'] == manifest['frozen']['legacy'], 'Historical archive differs')
    store = CampaignStore(out, recover=False)
    require(not store.active, 'Unrecovered native operations; resume generation first')
    require(not store.records[QUARANTINE], 'Quarantined observations require review before training')
    build = manifest['solver_build']
    for name, sha in build['source_sha256'].items():
        require(data.a1.sha(data.ROOT / name) == sha, f'Native source differs: {name}')
    begins = {row['operation_id']:row for row in store.records[OPERATIONS] if row['event']=='begin'}
    ends = {row['operation_id']:row for row in store.records[OPERATIONS] if row['event']=='end'}
    require(len(begins)+len(ends)==len(store.records[OPERATIONS]) and begins.keys()==ends.keys(), 'Invalid operation ledger')
    for sid, row in store.snapshots.items():
        parent = parents[row['parent']['parent_id']]
        op = row['operation_id']
        require(row['parent']==parent and row['r'] in BUCKETS and parent['n']>=row['r']+2,
                f'Invalid enrollment/depth: {sid}')
        require(row['snapshot_sha256']==snapshot_hash(row['snapshot']) and row['state_key']==semantic_key(parent,row['snapshot']),
                f'Invalid snapshot hash: {sid}')
        validate_snapshot(row,parent,begins[op],ends[op])
    for sid,row in store.valid.items():
        op = row['evaluation_operation_id']
        saved = store.snapshots[sid]
        request = next(r for r in begins[op]['request']['states'] if r['state_id']==sid)
        validate_label(row,saved,begins[op],ends[op],COMPLETE,request,require_teacher_job=False)
        require(row['solver_build']==begins[op]['solver_build']==build and row['evaluation_configuration']==EVALUATION_CONFIG
                and row['validation_status']=='VERIFIED' and all(c['Q_PE']>=1 for c in row['candidates'])
                and 0<=row['native_vector_total_wall_s']<row['vector_cap_s']
                and all(row[field]==value for field,value in label_fields(row).items()), f'Invalid complete vector: {sid}')
    require(not legacy['keys'] & store.snapshots.keys(),'Duplicate historical/new states')
    union = data.a1.read(out/'training_union_manifest.json')
    require(union['legacy']==legacy['manifest'] and union['new']['ledger_sha256']==data.a1.sha(out/CampaignStore.ledger)
            and union['new']['eligible_state_ids']==sorted(store.valid)
            and union['total_unique']==len(legacy['keys'])+len(store.valid), 'Training union does not match current committed data')
    return dict(status='STRUCTURE_AND_PROVENANCE_VERIFIED', legacy_eligible=len(legacy['keys']),
                new_complete=len(store.valid), total_unique=union['total_unique'],
                new_by_r=dict(Counter(row['r'] for row in store.valid.values())),
                pending_snapshots=len(set(store.snapshots)-set(store.latest)), note='Native Q_PE costs were not recomputed; full E11 research review remains separate.')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output-dir',type=Path,default=data.PE_ROOT/'online/balanced_v1')
    p.add_argument('--legacy-dir',type=Path)
    a=p.parse_args()
    out=a.output_dir.resolve()
    if not (out/'manifest.json').is_file():
        p.error('No balanced campaign manifest')
    try:
        with writer(out/'.campaign.lock'):
            print(json.dumps(verify(out,a.legacy_dir.resolve() if a.legacy_dir else None),indent=2))
        return 0
    except (OSError,ValueError,KeyError,TypeError,StopIteration) as exc:
        print(f'[PE verify] {exc}',file=sys.stderr)
        return 2

if __name__=='__main__':
    sys.exit(main())
