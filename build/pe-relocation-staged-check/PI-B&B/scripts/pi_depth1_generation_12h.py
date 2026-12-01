"""Twelve-hour campaign controller around the verified online Depth-1 solver.

No work runs at import. Only generate() launches a solver. Report/status read
saved artifacts. Scientific selection, rollouts, features and ties remain native.
"""
from __future__ import annotations
import collections
import csv
import json
import math
import os
import platform
import re
import statistics
import time
from pathlib import Path
import run_pi_depth1_online_data_v1 as online
import pi_depth1_instance_calibration as calibration

a1,a2=online.a1,online.a2
ROOT=online.ROOT
OUT=online.OUT/'generation_12h_v1'
BUILD=ROOT/'build/online_generation_12h_release'
FAMILIES=('Yanasse','Crama','Catanzaro')
ALLOCATIONS={'SMALL':12960.,'MEDIUM':30240.}
PARENT_CAPS={'SMALL':60.,'MEDIUM':900.}
TOTAL=43200.
RESERVE=60.
MEMO_LIMIT=10000000


def pool_for(n):
    return 'SMALL' if 8<=n<=10 else 'MEDIUM' if 11<=n<=15 else None


def vector_cap(r):
    a1.need(r>=2,'No meaningful decision below r=2')
    return 30. if r<=8 else 60. if r==9 else 120. if r<=11 else 180.


def canonical(p):
    return a1.digest(dict(n=p['n'],m=p['m'],c=p['c'],requirements=p['requirements']))


def historical_index(archives):
    """Index existing evolving-incumbent sources without copying their labels."""
    attempted=set();states=set();sources=[]
    for archive in map(Path,archives):
        records=a1.lines(archive/'parents.jsonl')
        count=0;local=set()
        for p in records:
            raw=archive/'raw'/p['parent_id']
            if not any((raw/phase/name).exists() for phase in ('online','baseline') for name in ('request.json','result.json')):
                continue
            if 'requirements' not in p:
                n,m,c,requirements=a1.requirements(ROOT/p['path'])
                p=dict(p,n=n,m=m,c=c,requirements=requirements)
            key=canonical(p);attempted.add(key);local.add(key)
        path=archive/'completed_labels.jsonl'
        for row in a1.lines(path):
            a1.need(row.get('incumbent_mode')=='evolving' and row.get('source')=='online_depth1_trajectory',
                    'Historical index may include evolving online labels only')
            a1.need('Q1' in row and not row['fallback'],'Invalid historical complete label')
            count+=1;states.add(row['state_sha256'])
        sources.append(dict(path=a1.rel(archive),complete_labels=count,attempted_distinct_parents=len(local),
                            labels_sha256=a1.sha(path) if path.exists() else None))
    return attempted,dict(sources=sources,unique_complete_states=len(states),
                          distinct_attempted_parents=len(attempted),fixed_optimum_labels_included=0)


def prepare_pool(catalog,excluded):
    """Inspect every eligible row with the existing normalized instance loader."""
    selected=[];seen=set();audit=collections.Counter();errors=[]
    def order(meta):
        return (int(meta['n_jobs']),int(meta['n_tools']),int(meta['capacity']),meta['instance_id'],meta['normalized_path'])
    for meta in sorted(catalog,key=order):
        audit['catalog_rows']+=1
        if meta['family'] not in FAMILIES or not pool_for(int(meta['n_jobs'])):
            audit['outside_campaign_scope']+=1;continue
        audit['eligible_catalog_rows']+=1
        try:
            p=online.parent(meta)
            a1.need((p['n'],p['m'],p['c'])==(int(meta['n_jobs']),int(meta['n_tools']),int(meta['capacity'])),
                    'Catalog dimensions do not match loader')
        except (OSError,ValueError) as ex:
            errors.append(dict(parent_id=meta['instance_id'],path=meta['normalized_path'],error=str(ex)))
            audit['load_errors']+=1;continue
        key=canonical(p)
        if key in seen:
            audit['duplicate_normalized_parents']+=1;continue
        seen.add(key)
        if key in excluded:
            audit['historical_attempts_excluded']+=1;continue
        p.update(canonical_parent_id=key,pool=pool_for(p['n']),normalized_path=meta['normalized_path'])
        selected.append(p)
    return selected,dict(counts=dict(audit),load_errors=errors,eligible_new_distinct_parents=len(selected))


def choose_parent(parents,attempts,spent):
    used={p['canonical_parent_id'] for p in attempts}
    queues={pool:{f:[] for f in FAMILIES} for pool in ALLOCATIONS}
    for p in parents:
        if p['canonical_parent_id'] not in used:queues[p['pool']][p['family']].append(p)
    available=[pool for pool in ALLOCATIONS if any(queues[pool].values())]
    if not available:return None,False
    pool=min(available,key=lambda k:(spent.get(k,0.)/ALLOCATIONS[k],0 if k=='MEDIUM' else 1))
    counts=collections.Counter(p['family'] for p in attempts if p['pool']==pool)
    family=min((f for f in FAMILIES if queues[pool][f]),key=lambda f:(counts[f],FAMILIES.index(f)))
    p=min(queues[pool][family],key=lambda v:(v['n'],v['m'],v['c'],v['parent_id'],v['normalized_path']))
    return p,len(available)==2


def launch_cap(pool,global_remaining,spent,both_available):
    cap=min(PARENT_CAPS[pool],max(0.,global_remaining-RESERVE))
    if both_available:cap=min(cap,max(0.,ALLOCATIONS[pool]-spent.get(pool,0.)))
    return cap


class CampaignBudget(a2.Budget):
    """A2 monotonic/recovery budget with durable pool spending and a light observer."""
    def __init__(self,out,entry=None):
        previous=a1.read(Path(out)/'budget.json') if (Path(out)/'budget.json').exists() else {}
        self.observer=None;self.watch_time=0.
        super().__init__(out,hours=12,entry=entry)
        recovered=self.data.get('recovery_charge_seconds',0.)-previous.get('recovery_charge_seconds',0.)
        if previous.get('active_pool') in ALLOCATIONS:
            self.data['pool_seconds'][previous['active_pool']]+=recovered
        self.data['active_pool']=None;self.tick()

    def tick(self,phase=None):
        current=time.monotonic();delta=max(0.,current-self.last);self.last=current
        self.data['charged_seconds']+=delta
        self.data.setdefault('pool_seconds',{p:0. for p in ALLOCATIONS})
        pool=self.data.get('active_pool')
        if pool in ALLOCATIONS:self.data['pool_seconds'][pool]+=delta
        self.data['phases'][self.phase]=self.data['phases'].get(self.phase,0.)+delta
        if phase is not None:self.phase=phase
        self.data.update(active=True,heartbeat_epoch=time.time(),heartbeat_utc=a1.now(),
                         monotonic_ns=time.monotonic_ns(),remaining_seconds=max(0.,TOTAL-self.data['charged_seconds']),
                         allocated_pool_seconds=ALLOCATIONS,reserve_seconds=RESERVE)
        a1.save(self.path,self.data)
        if self.observer and current-self.watch_time>=.5:
            self.watch_time=current;self.observer()

    def set_pool(self,pool):
        self.tick();self.data['active_pool']=pool;self.tick()


class LabelStore:
    """Append-only JSONL transactions using existing atomic JSON checkpoints.

    On crash recovery only the uncommitted tail can be truncated. Already
    committed bytes never change. Native logs replay any interrupted append.
    """
    names=('completed_labels.jsonl','censored.jsonl')
    def __init__(self,out):
        self.out=Path(out);self.out.mkdir(parents=True,exist_ok=True)
        self.checkpoint=self.out/'label_commit.json'
        offsets=a1.read(self.checkpoint) if self.checkpoint.exists() else {n:0 for n in self.names}
        for name in self.names:
            path=self.out/name
            if not path.exists():path.touch()
            a1.need(path.stat().st_size>=offsets[name],'Committed label file truncated')
            if path.stat().st_size>offsets[name]:
                with path.open('r+b') as f:f.truncate(offsets[name])
        self.states={r['state_sha256'] for r in a1.lines(self.out/self.names[0])}
        self.events={(r['trajectory_id'],r['decision_ordinal']) for n in self.names for r in a1.lines(self.out/n)}
        self.offsets=offsets
        if not self.checkpoint.exists():a1.save(self.checkpoint,offsets)

    def append(self,parent,rows,feature_names):
        batches={n:[] for n in self.names};states=set(self.states);events=set(self.events)
        for raw in rows:
            row=dict(raw);event=(parent['canonical_parent_id'],row['decision_ordinal'])
            if event in events:continue
            complete=row['status']=='COMPLETE'
            if complete:
                a1.need(not row['fallback'] and row['remaining_n']>=2,'Invalid complete label')
                a1.need([v['job'] for v in row['Q1']]==row['remaining'],'Incomplete Q1 vector')
                a1.need(len(row['remaining'])==len(set(row['remaining']))==row['remaining_n'],'Invalid remaining jobs')
                a1.need(all(type(v['Q1']) is int and v['Q1']>=1 for v in row['Q1']),'Noninteger Q1')
                minimum=min(v['Q1'] for v in row['Q1']);ties=sorted(v['job'] for v in row['Q1'] if v['Q1']==minimum)
                chosen=row['PI_job'] if row['PI_job'] in ties else ties[0]
                a1.need(chosen==row['selected_job'] and ties==row['minimizing_jobs'] and row['Q1_min']==minimum,'Inconsistent teacher choice')
                a1.need(row['remaining']==sorted(set(range(parent['n']))-set(row['prefix'])),'Invalid original-job state')
            else:a1.need('Q1' not in row,'Censored vector cannot contain partial Q1')
            key=online.state_key(parent,row)
            row.update(state_sha256=key,parent_id=parent['parent_id'],canonical_parent_id=parent['canonical_parent_id'],
                       parent_sha=parent['parent_sha'],family=parent['family'],pool=parent['pool'],
                       original_n=parent['n'],m=parent['m'],c=parent['c'],requirements=parent['requirements'],
                       trajectory_id=parent['canonical_parent_id'],feature_names=feature_names,
                       campaign_id='generation_12h_v1',
                       raw_trace=a1.rel(self.out/'raw'/parent['canonical_parent_id']/'online/decisions.jsonl'),
                       source='online_depth1_trajectory',incumbent_mode='evolving')
            events.add(event)
            if complete and key in states:continue
            if complete:states.add(key)
            batches[self.names[0] if complete else self.names[1]].append(row)
        if not any(batches.values()):return
        offsets=dict(self.offsets)
        for name,records in batches.items():
            if not records:continue
            with (self.out/name).open('ab') as f:
                for r in records:f.write((json.dumps(r,sort_keys=True,allow_nan=False)+'\n').encode())
                f.flush();os.fsync(f.fileno());offsets[name]=f.tell()
        a1.save(self.checkpoint,offsets)
        self.offsets=offsets;self.states=states;self.events=events


class TraceCollector:
    def __init__(self,out,parent,store,features):
        self.out=Path(out);self.parent=parent;self.store=store;self.features=features
        self.directory=self.out/'raw'/parent['canonical_parent_id']/'online'
        self.offset=0;self.last_time=0.

    def poll(self):
        path=self.directory/'decisions.jsonl'
        if not path.exists():return
        rows=[]
        with path.open('rb') as f:
            f.seek(self.offset)
            while True:
                start=f.tell();line=f.readline()
                if not line or not line.endswith(b'\n'):break
                row=json.loads(line)
                a1.need(math.isfinite(row['online_wall_seconds']) and row['online_wall_seconds']>=self.last_time,
                        'Nonmonotone decision timestamps')
                self.last_time=row['online_wall_seconds'];rows.append(row);self.offset=f.tell()
        self.store.append(self.parent,rows,self.features)

    def finish(self,raw):
        self.poll()
        starts=online.trace_rows(self.directory/'decision_starts.jsonl')
        if not starts:return
        last=starts[-1];event=(self.parent['canonical_parent_id'],last['decision_ordinal'])
        if event in self.store.events:return
        row=dict(last);elapsed=max(row['online_wall_seconds'],raw.get('external_wall_seconds',0.))
        row.update(status='CENSORED',fallback=False,trajectory_ended=True,
                   failure_reason='EXTERNAL_'+raw['output'].get('status','ERROR'),
                   probe_seconds=max(0.,elapsed-row['online_wall_seconds']),probe_seconds_is_bound=True,
                   online_wall_seconds=elapsed)
        self.store.append(self.parent,[row],self.features)


def committed_rows(out,name):
    checkpoint=Path(out)/'label_commit.json'
    if not checkpoint.exists():return []
    size=a1.read(checkpoint)[name]
    with (Path(out)/name).open('rb') as f:data=f.read(size)
    a1.need(len(data)==size,'Committed label file is incomplete')
    return [json.loads(line) for line in data.splitlines() if line]


def summarize_parent(out,parent,raw):
    directory=Path(out)/'raw'/parent['canonical_parent_id']/'online'
    rows=online.trace_rows(directory/'decisions.jsonl')
    o=calibration.native_output(raw)
    finished=raw['output'].get('status')=='COMPLETE' and bool(o.get('complete'))
    status=('ROOT_PRUNED' if finished and o.get('actual_dfs_nodes')==0 else 'COMPLETE') if finished else (
        'INTERRUPTED' if raw['output'].get('status')=='INTERRUPTED' else
        'TIME_LIMIT' if raw['output'].get('status') in ('TIME_LIMIT','TIMEOUT') else 'ERROR')
    start=calibration.read_optional(directory/'run_start.json')
    initial=o.get('initial_incumbent',start.get('initial_incumbent',rows[0]['U'] if rows else None))
    raw_path=next((directory/name for name in ('result.json','recovery.json','controller_failure.json') if (directory/name).exists()),directory/'result.json')
    return dict(parent_id=parent['parent_id'],canonical_parent_id=parent['canonical_parent_id'],
                family=parent['family'],pool=parent['pool'],n=parent['n'],m=parent['m'],c=parent['c'],status=status,
                finished_bb=finished,initial_incumbent=initial,
                last_incumbent=o.get('objective',rows[-1]['U'] if rows else initial),
                last_incumbent_is_partial=not finished,
                incumbent_changes=o.get('incumbent_changes'),
                actual_dfs_nodes=o.get('actual_dfs_nodes') if finished else None,
                objective=o.get('objective') if finished else None,
                partial_actual_dfs_nodes=None if finished else o.get('actual_dfs_nodes',rows[-1]['state_visit_id'] if rows else 0),
                hypothetical_probe_nodes=o.get('probe_nodes'),native_complete_decisions=sum(r['status']=='COMPLETE' for r in rows),
                run_seconds=raw.get('external_wall_seconds',0.),run_seconds_is_lower_bound=raw.get('elapsed_is_lower_bound',False),
                termination_reason=raw['output'].get('status'),raw_output=a1.rel(raw_path))


def completed_costs(labels):
    values=sorted(r['probe_seconds'] for r in labels)
    return dict(count=len(values),mean=statistics.mean(values) if values else None,
                median=statistics.median(values) if values else None,
                p90=values[max(0,math.ceil(.9*len(values))-1)] if values else None)


def report_data(out):
    """Read committed snapshots only; no solver, locks, timers or raw mutations."""
    out=Path(out);manifest=a1.read(out/'manifest.json');budget=a1.read(out/'budget.json')
    labels=committed_rows(out,'completed_labels.jsonl');cuts=committed_rows(out,'censored.jsonl')
    attempts=attempts_saved(out)
    summaries=[]
    for attempt in attempts:
        path=out/'per_parent'/(attempt['canonical_parent_id']+'.json')
        if path.exists():summary=a1.read(path)
        else:summary=dict(parent_id=attempt['parent_id'],canonical_parent_id=attempt['canonical_parent_id'],
                          family=attempt['family'],pool=attempt['pool'],n=attempt['n'],status='UNRECOVERED_OR_ACTIVE',
                          finished_bb=False,objective=None,actual_dfs_nodes=None,initial_incumbent=None,last_incumbent=None)
        own=[r for r in labels if r['canonical_parent_id']==attempt['canonical_parent_id']]
        censored=[r for r in cuts if r['canonical_parent_id']==attempt['canonical_parent_id']]
        summaries.append(dict(summary,completed_decisions=len(own),censored_vectors=len(censored),
                              fallbacks=sum(r['fallback'] for r in censored)))
    def metrics(own,failed,parents):
        gaps=[next(q['Q1'] for q in r['Q1'] if q['job']==r['PI_job'])-r['Q1_min'] for r in own]
        return dict(distinct_parents=len(parents),complete_unique_labels=len(own),censored_vectors=len(failed),
                    fallbacks=sum(r['fallback'] for r in failed),
                    parent_statuses=dict(collections.Counter(p['status'] for p in parents)),
                    labels_by_remaining_jobs=dict(sorted(collections.Counter(r['remaining_n'] for r in own).items())),
                    disagreements=sum(r['PI_job']!=r['selected_job'] for r in own),
                    Q1_PI_minus_min_sum=sum(gaps),Q1_PI_minus_min_mean=statistics.mean(gaps) if gaps else None,
                    completed_vector_seconds=completed_costs(own),
                    censor_seconds=sum(r.get('probe_seconds',0.) for r in failed),
                    censor_cost_contains_bounds=any(r.get('probe_seconds_is_bound',False) for r in failed))
    families={f:metrics([r for r in labels if r['family']==f],[r for r in cuts if r['family']==f],
                         [p for p in summaries if p['family']==f]) for f in FAMILIES}
    pools={pool:metrics([r for r in labels if r['pool']==pool],[r for r in cuts if r['pool']==pool],
                        [p for p in summaries if p['pool']==pool]) for pool in ALLOCATIONS}
    summary=metrics(labels,cuts,summaries)
    summary.update(budget=budget,parents=summaries,by_family=families,by_pool=pools,
                   labels_per_charged_campaign_hour=len(labels)*3600/budget['charged_seconds'] if budget['charged_seconds'] else None,
                   duplicate_states_eliminated=max(0,sum(p.get('native_complete_decisions',0) for p in summaries)-len(labels)),
                   historical=manifest['historical'],source_audit=manifest['source_audit'])
    return summary


def report_saved(out=OUT):
    """Write derived reports only, without charging/resetting a campaign budget."""
    out=Path(out);data=report_data(out);budget=data['budget']
    text=['# Online Depth-1 12-hour generation campaign','',
          f"Stop reason: **{budget.get('stop_reason','RUNNING_OR_UNRECOVERED')}**. Charged controller wall time: {budget['charged_seconds']:.3f} / {TOTAL:.0f} seconds; remaining: {max(0.,TOTAL-budget['charged_seconds']):.3f} seconds. Final reserve: {RESERVE:.0f} seconds.",
          f"New unique complete labels: **{data['complete_unique_labels']}**; distinct attempted parents: {data['distinct_parents']}; censored vectors: {data['censored_vectors']}; PI fallbacks: {data['fallbacks']}.",
          f"Labels per charged campaign hour: {data['labels_per_charged_campaign_hour']}. This denominator includes controller, loading, checkpoint and report work; it is not CPU-probe time.",
          '', '| Pool | Allocation s | Charged s | Parents | Labels | Censored vectors | Fallbacks |',
          '|---|---:|---:|---:|---:|---:|---:|']
    for pool,stats in data['by_pool'].items():
        text.append(f"| {pool} | {ALLOCATIONS[pool]:.0f} | {budget['pool_seconds'][pool]:.3f} | {stats['distinct_parents']} | {stats['complete_unique_labels']} | {stats['censored_vectors']} | {stats['fallbacks']} |")
    text.extend(['',f"Unallocated setup/selection/report seconds: {max(0.,budget['charged_seconds']-sum(budget['pool_seconds'].values())):.3f}.",
                 '', '| Family | Parents | Labels | Censored vectors | Fallbacks | Parent statuses |',
                 '|---|---:|---:|---:|---:|---|'])
    for family,s in data['by_family'].items():
        text.append(f"| {family} | {s['distinct_parents']} | {s['complete_unique_labels']} | {s['censored_vectors']} | {s['fallbacks']} | {s['parent_statuses']} |")
    text.extend(['',f"Labels by remaining-job count (no depth quotas or r filter): `{data['labels_by_remaining_jobs']}`.",
                 f"Complete-vector computation seconds: `{data['completed_vector_seconds']}`. p90 uses the nearest-rank 90th percentile of completed vectors only.",
                 f"Separate censored-vector cost: {data['censor_seconds']:.6f} s; includes controller bounds: {data['censor_cost_contains_bounds']}.",
                 f"Complete-vector PI/teacher disagreements: {data['disagreements']}; sum Q1(PI)-min Q1: {data['Q1_PI_minus_min_sum']}; mean: {data['Q1_PI_minus_min_mean']}.",
                 f"Duplicate complete states eliminated: {data['duplicate_states_eliminated']}.",
                 '', '| Parent | Family / pool | n | Status | Initial / last incumbent | New labels | Censored / fallback | Finished actual DFS nodes | Finished objective |',
                 '|---|---|---:|---|---|---:|---|---:|---:|'])
    for p in data['parents']:
        text.append(f"| {p['parent_id']} | {p['family']} / {p['pool']} | {p['n']} | {p['status']} | {p['initial_incumbent']} / {p['last_incumbent']} | {p['completed_decisions']} | {p['censored_vectors']} / {p['fallbacks']} | {p['actual_dfs_nodes']} | {p['objective']} |")
    text.extend(['',f"Initial/updated incumbent statistics (per parent, including native improvement counts when available): `{[dict(parent=p['parent_id'],initial=p['initial_incumbent'],last=p['last_incumbent'],changes=p.get('incumbent_changes'),partial=not p['finished_bb']) for p in data['parents']]}`.",
                 'Actual DFS nodes and objective above are completed-tree results only for finished B&B trajectories. Last incumbents of censored parents are partial observations. Hypothetical probe nodes and partial actual node counts are stored separately in summary.json and per-parent raw outputs.',
                 '', '## Historical online data (read-only; not newly generated)', '',
                 f"Historical provenance/counts: `{data['historical']}`. Historical label files are indexed only, never copied or counted as campaign output. Fixed-U* labels are excluded.",
                 '', '## Source coverage and exhaustion', '',
                 f"Complete-catalog audit: `{data['source_audit']}`.",
                 'SOURCE_EXHAUSTED means no unattempted eligible canonical parent remains in either pool, after scope restrictions, historical-attempt exclusions, normalized duplicates and recorded loading failures. It does not mean a 24-parent quota or legacy trajectory list ended.',
                 '', '## Limitations', '',
                 'Sampling favors 8–15 original jobs and decisions whose entire Q1 vectors finish. Parent/vector censoring and early termination affect depth coverage. No claims are made about >15-job instances, optimal branching beyond the PI rollout, or MLP performance. Complete labels from censored trajectories remain valid; unfinished Q1 vectors are never training labels.',
                 'Full family/pool metrics, completed-vector timing, Q1 gaps, native improvement counts and distinct parent records are in summary.json. Streaming raw decisions and starts are retained per parent.'])
    a1.atomic(out/'REPORT.md',('\n'.join(text)+'\n').encode())
    a1.save(out/'summary.json',data);a1.jsonl(out/'parents.jsonl',data['parents'])
    return data


def status_saved(out=OUT):
    data=report_data(out)
    print(json.dumps(dict(budget=data['budget'],distinct_parents=data['distinct_parents'],
                          new_labels=data['complete_unique_labels'],censored_vectors=data['censored_vectors']),indent=2))
    return data


def source_identifiers():
    paths=[Path(__file__),ROOT/'scripts/run_pi_depth1_online_data_v1.py',ROOT/'scripts/pi_depth1_instance_calibration.py',
           ROOT/'scripts/run_pi_depth1_dataset_a1_v1.py',ROOT/'scripts/run_pi_depth1_dataset_a2_v1.py',
           ROOT/'src/paper_ssp/online_depth1.hpp',ROOT/'src/paper_ssp/online_depth1_main.cpp',
           ROOT/'src/paper_ssp/core.hpp',ROOT/'src/paper_ssp/depth1.hpp',ROOT/'src/paper_ssp/mlp.hpp',
           ROOT/'src/instance.cpp',ROOT/'CMakeLists.txt']
    return {a1.rel(p):a1.sha(p) for p in paths}


def attempts_saved(out):
    return sorted((a1.read(p) for p in (Path(out)/'attempts').glob('*.json')),key=lambda r:r['attempt_ordinal'])


def recover_or_finish(out,parent,store,features):
    """Reconcile a reservation exactly once, never relaunch it."""
    out=Path(out);key=parent['canonical_parent_id'];directory=out/'raw'/key/'online'
    final=out/'per_parent'/(key+'.json')
    collector=TraceCollector(out,parent,store,features)
    if final.exists():
        collector.poll();return a1.read(final)
    if (directory/'result.json').exists() or (directory/'request.json').exists():
        raw=a2.invoke(directory,[BUILD/'ssp_pi_depth1_online.exe'],.01,memory=1)
    else:
        directory.mkdir(parents=True,exist_ok=True)
        raw=dict(output=dict(status='INTERRUPTED',complete=False),external_wall_seconds=0.,
                 elapsed_is_lower_bound=True,failure_reason='Persisted attempt reservation without a committed result; never rerun')
        a1.save(directory/'recovery.json',raw)
    collector.finish(raw);summary=summarize_parent(out,parent,raw)
    a1.save(final,summary);return summary


def generate(duration_hours=12.,out=OUT):
    """User launches this entry point; tests must inject fixtures and clocks."""
    a1.need(duration_hours==12,'Campaign budget is exactly twelve cumulative running hours')
    out=Path(out);entry=time.monotonic();out.mkdir(parents=True,exist_ok=True)
    with a2.writer(out):
        sources=source_identifiers()
        if (out/'manifest.json').exists():
            manifest=a1.read(out/'manifest.json')
            a1.need(manifest['sources']==sources,'Campaign code changed; committed campaign will not be reinterpreted')
        else:manifest=None
        budget=CampaignBudget(out,entry=entry);reason='ERROR';store=None
        try:
            # A separate build preserves archived pilot/calibration binaries.
            online.build(BUILD)
            binary=BUILD/'ssp_pi_depth1_online.exe';binary_sha=a1.sha(binary)
            if manifest is None:
                historical,history=historical_index([online.OUT,online.OUT/'instance_cap_calibration'])
                with (ROOT/'data/catalog.csv').open(newline='',encoding='utf-8') as f:catalog=list(csv.DictReader(f))
                parents,audit=prepare_pool(catalog,historical)
                manifest=dict(schema_version=1,campaign_id='generation_12h_v1',created_utc=a1.now(),
                              sources=sources,binary_sha256=binary_sha,binary_path=a1.rel(binary),
                              platform=platform.platform(),seeds=None,duration_seconds=TOTAL,
                              allocated_pool_seconds=ALLOCATIONS,parent_online_caps=PARENT_CAPS,reserve_seconds=RESERVE,
                              vector_caps={str(r):vector_cap(r) for r in range(2,16)},memo_limit=MEMO_LIMIT,
                              vector_cap_rule='r=2..8:30; r=9:60; r=10..11:120; r>=12:180; truncate at parent/campaign deadline',
                              memory_rule='min(8 GiB, 80% of available RAM)',historical=history,source_audit=audit,
                              family_order=list(FAMILIES),pool_tie='MEDIUM',
                              family_rule='fewest attempted in the pool, then fixed family order',
                              parent_sort=['n','m','capacity','instance_id','normalized_path'],
                              parent_identity='sha256(n,m,c,original ordered requirements); original numeric row/tool IDs',
                              catalog_sha256=a1.sha(ROOT/'data/catalog.csv'))
                a1.jsonl(out/'catalog_pool.jsonl',parents)
                header=(ROOT/'src/paper_ssp/mlp.hpp').read_text()
                a1.save(out/'feature_names.json',re.findall(r'"([^"]+)"',header.split('names={',1)[1].split('};',1)[0]))
                a1.save(out/'manifest.json',manifest)
            else:
                a1.need(manifest['binary_sha256']==binary_sha,'Campaign binary changed on resume')
                a1.need(manifest['catalog_sha256']==a1.sha(ROOT/'data/catalog.csv'),'Benchmark catalog changed since immutable campaign selection')
                parents=a1.lines(out/'catalog_pool.jsonl')
            features=a1.read(out/'feature_names.json');store=LabelStore(out)
            attempts=attempts_saved(out)
            for previous in attempts:recover_or_finish(out,previous,store,features)
            a1.jsonl(out/'attempts.jsonl',attempts)
            while True:
                budget.tick('selection')
                p,both=choose_parent(parents,attempts,budget.data['pool_seconds'])
                if p is None:reason='SOURCE_EXHAUSTED';break
                if budget.remaining()<=RESERVE:reason='TOTAL_BUDGET';break
                cap=launch_cap(p['pool'],budget.remaining(),budget.data['pool_seconds'],both)
                if cap<=0:reason='TOTAL_BUDGET';break
                budget.set_pool(p['pool'])
                p=dict(p,attempt_ordinal=len(attempts)+1,parent_online_cap_seconds=cap,started_utc=a1.now())
                a1.save(out/'attempts'/(p['canonical_parent_id']+'.json'),p)
                attempts.append(p);a1.jsonl(out/'attempts.jsonl',attempts)
                directory=out/'raw'/p['canonical_parent_id']/'online';directory.mkdir(parents=True,exist_ok=True)
                collector=TraceCollector(out,p,store,features);budget.observer=collector.poll
                try:
                    a1.need(a1.sha(ROOT/p['path'])==p['parent_sha'],'Normalized parent changed since catalog snapshot')
                    # Recalculate after reservations/checkpoint work so native probes
                    # cannot consume the campaign's final report reserve.
                    cap=min(cap,launch_cap(p['pool'],budget.remaining(),budget.data['pool_seconds'],both))
                    if cap<=0:
                        raw=dict(output=dict(status='TIME_LIMIT',complete=False),external_wall_seconds=0.)
                        a1.save(directory/'recovery.json',raw)
                    else:
                        request=dict(instance=str(ROOT/p['path']),trace=str(directory/'decisions.jsonl'),
                                     seconds=max(0.,cap-.5),memo_limit=MEMO_LIMIT,small_cap=30.,large_cap=180.,
                                     timing_metadata=True,timing_start_path=str(directory/'run_start.json'),
                                     campaign_deadlines=True,decision_starts=str(directory/'decision_starts.jsonl'))
                        print('Online generation:',p['pool'],p['parent_id'],f'{cap:.3f}s',flush=True)
                        raw=a2.invoke(directory,[binary],cap,request,budget=budget)
                    collector.finish(raw);summary=summarize_parent(out,p,raw)
                except KeyboardInterrupt:
                    reason='INTERRUPTED';raise
                except (OSError,ValueError) as ex:
                    raw=dict(output=dict(status='ERROR',complete=False),external_wall_seconds=0.,failure_reason=str(ex))
                    a1.save(directory/'controller_failure.json',raw)
                    collector.finish(raw);summary=summarize_parent(out,p,raw)
                finally:budget.observer=None
                a1.save(out/'per_parent'/(p['canonical_parent_id']+'.json'),summary)
                budget.set_pool(None)
                if summary['status']=='INTERRUPTED':reason='INTERRUPTED';break
            budget.data['stop_reason']=reason;budget.tick('report')
        except KeyboardInterrupt:
            reason='INTERRUPTED';budget.observer=None
            if store is not None:
                for p in attempts_saved(out):recover_or_finish(out,p,store,features)
                a1.jsonl(out/'attempts.jsonl',attempts_saved(out))
        finally:
            budget.observer=None;budget.set_pool(None);budget.data['stop_reason']=reason
            if (out/'manifest.json').exists() and (out/'label_commit.json').exists():report_saved(out)
            budget.finish(reason)
