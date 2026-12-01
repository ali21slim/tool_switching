"""Timing and cutoff analysis around the existing sequential online runner.

Importing this module never loads an instance or starts a solver. Execution is
only through the user's explicit `calibrate` command. Fixture tests use temp dirs.
"""
from __future__ import annotations
import collections
import csv
import io
import json
import math
import re
import time
from pathlib import Path
import run_pi_depth1_online_data_v1 as online

a1, a2 = online.a1, online.a2
ROOT = online.ROOT
OUT = online.OUT / 'instance_cap_calibration'
BUILD = ROOT / 'build/online_calibration_release'
CUTOFFS = (30, 60, 120, 180, 300, 600, 900)
CEILING = 900.
RESERVE = 5.
RECOMMENDATION_POLICY = 'conservative'
RECOMMENDATION_CRITERIA = dict(minimum_usable_records=24, minimum_group_observations=3,
                               minimum_retained_percent=90, preserve_remaining_job_coverage=True,
                               objective='maximum_observed_labels_per_hour')


def band(n):
    return 'small' if int(n)<=10 else 'medium' if int(n)<=15 else 'large'


def select_parents(catalog, count=24):
    """Round robin families and size bands, using ONLY catalog metadata.

    Mecler is supported through the same canonical SSP loader when present in
    this catalog. Unavailable size cells are recorded, not synthesized.
    """
    families = [f for f in ('Yanasse','Crama','Catanzaro','Mecler')
                if any(p['family']==f for p in catalog)]
    bands = ('small','medium','large')
    queues = {(f,b):sorted((dict(p) for p in catalog if p['family']==f and band(p['n_jobs'])==b),
                          key=lambda p:(int(p['n_jobs']),int(p['n_tools']),int(p['capacity']),p['instance_id']))
              for f in families for b in bands}
    available = {f:{b:len(queues[f,b]) for b in bands} for f in families}
    picked, seen = [], set()
    cursor = collections.Counter()
    while len(picked)<count:
        added = False
        for family in families:
            if len(picked)==count:
                break
            for offset in range(3):
                b = bands[(cursor[family]+offset)%3]
                queue = queues[family,b]
                while queue:
                    p = queue.pop(0)
                    identity = p.get('canonical_sha256') or p['instance_id']
                    if identity in seen:
                        continue
                    seen.add(identity);picked.append(p);added=True
                    cursor[family] = (bands.index(b)+1)%3
                    break
                else:
                    continue
                break
        if not added:
            break
    return picked, dict(requested=count, selected=len(picked), available=available,
                        family_counts=dict(collections.Counter(p['family'] for p in picked)),
                        band_counts=dict(collections.Counter(band(p['n_jobs']) for p in picked)),
                        missing_cells=[f+'/'+b for f in families for b in bands if not available[f][b]],
                        distinct_identity='canonical_sha256, or original ID if hash absent',
                        policy='family round robin; rotate small/medium/large cells; ascending n,m,capacity,ID within each cell')


def validate_timing(rows):
    last_time = last_probe = 0.
    for row in rows:
        t = row['online_wall_seconds'];probe = row['cumulative_probe_seconds']
        a1.need(isinstance(t,(float,int)) and math.isfinite(t) and t>=last_time,
                'Nonmonotone or nonfinite online timestamp')
        a1.need(math.isfinite(probe) and last_probe<=probe<=t+1e-6, 'Invalid cumulative probe timing')
        a1.need(row['remaining_n']>=2, 'Meaningless decision')
        if row['fallback']:
            a1.need('Q1' not in row, 'Incomplete vectors cannot be labels')
        else:
            remaining = row['remaining']
            q = row['Q1']
            a1.need(len(remaining)==len(set(remaining))==row['remaining_n'], 'Invalid remaining jobs')
            a1.need([v['job'] for v in q]==remaining, 'Incomplete candidate vector')
            a1.need(all(type(v['Q1']) is int and v['Q1']>=1 for v in q), 'Invalid logical node count')
        last_time,last_probe = t,probe


def native_output(raw):
    result = raw.get('output',{})
    return result.get('partial_diagnostics',result)


def read_optional(path):
    if not path.exists():
        return {}
    try:
        return a1.read(path)
    except (ValueError,OSError):
        return {}  # the live writer may still be writing its first tiny metadata file


def refresh(out, selected, parents):
    """Atomic derived snapshots; native JSONL is flushed at each decision.

    Called by the existing process watchdog's budget heartbeat (every 2 s) and
    after each parent. Rebuilding uses the same state identity and vector checks
    as the existing online dataset collector.
    """
    for p in parents:
        validate_timing(online.trace_rows(out/'raw'/p['parent_id']/'online/decisions.jsonl'))
    labels, censored = online.collect(out,parents)
    summaries, counts = [], []
    for meta in selected:
        ident = meta['instance_id']; directory = out/'raw'/ident
        rows = online.trace_rows(directory/'online/decisions.jsonl')
        raw = read_optional(directory/'online/result.json')
        baseline = read_optional(directory/'baseline/result.json')
        start = read_optional(directory/'online/run_start.json')
        heartbeat = read_optional(directory/'online/heartbeat.json')
        load_error = read_optional(directory/'load_error.json')
        o = native_output(raw)
        matching = [r for r in labels if r['parent_id']==ident]
        cuts = [r for r in censored if r['parent_id']==ident]
        attempted = bool(raw or (directory/'online/request.json').exists())
        times = [r['online_wall_seconds'] for r in rows]
        observed = max(times+[0.])
        native_time = o.get('online_wall_seconds')
        elapsed = native_time if native_time is not None else max(observed,raw.get('external_wall_seconds',heartbeat.get('elapsed',0.)))
        status = 'LOAD_ERROR' if load_error else raw.get('output',{}).get('status','RUNNING' if attempted else 'NOT_ATTEMPTED')
        complete = bool(o.get('complete')) and status=='COMPLETE'
        initial = o.get('initial_incumbent',start.get('initial_incumbent',rows[0].get('initial_incumbent') if rows else None))
        last_u = rows[-1]['U'] if rows else initial
        probe = o.get('probe_seconds',rows[-1]['cumulative_probe_seconds'] if rows else 0.)
        summary = dict(parent_id=ident,family=meta['family'],n=int(meta['n_jobs']),band=band(meta['n_jobs']),
                       status=status,attempted=attempted,baseline_attempted=bool(baseline),
                       parent_attempted=attempted or bool(baseline) or bool(load_error),
                       complete=complete,right_censored=attempted and not complete,
                       initial_incumbent=initial,final_incumbent=o.get('objective',last_u),
                       final_incumbent_is_last_observed='objective' not in o,
                       online_seconds=elapsed,online_time_source='native_clock' if native_time is not None else 'controller_clock_bound',
                       online_duration_is_lower_bound=bool(raw.get('elapsed_is_lower_bound')),
                       baseline_seconds=baseline.get('external_wall_seconds',0.),
                       baseline_status=baseline.get('output',{}).get('status'),
                       actual_dfs_nodes=o.get('actual_dfs_nodes',rows[-1]['state_visit_id'] if rows else 0),
                       probe_nodes=o.get('probe_nodes'),probe_seconds=probe,
                       probe_seconds_is_lower_bound=not bool(o),
                       main_dfs_seconds=o.get('main_dfs_seconds',max(0.,observed-probe)),
                       main_dfs_seconds_is_lower_bound='main_dfs_seconds' not in o,
                       main_dfs_seconds_includes_instrumentation=True,
                       active_decisions=o.get('decision_count',len(rows)),complete_labels=len(matching),
                       active_decisions_is_lower_bound='decision_count' not in o,
                       labels_by_r=dict(sorted(collections.Counter(r['remaining_n'] for r in matching).items())),
                       fallback_count=o.get('fallback_count',len(cuts)),censored_labels=len(cuts),
                       load_error=load_error.get('error'),safety_ceiling_seconds=CEILING,
                       ceiling_scope='baseline_PI_plus_online',
                       raw_online=a1.rel(directory/'online/result.json'))
        summary['parent_right_censored']=summary['parent_attempted'] and not complete
        if not raw and attempted:
            summary['status']='RUNNING'
        summaries.append(summary)
        completed_so_far = 0
        fallback_so_far = 0
        label_keys = {r['state_sha256'] for r in matching}
        seen = set()
        parent_record = next((p for p in parents if p['parent_id']==ident),None)
        for row in rows:
            fallback_so_far += int(row['fallback'])
            key = online.state_key(parent_record,row)
            if not row['fallback'] and key in label_keys and key not in seen:
                completed_so_far+=1;seen.add(key)
                counts.append(dict(parent_id=ident,online_wall_seconds=row['online_wall_seconds'],
                                   cumulative_complete_labels=completed_so_far,remaining_n=row['remaining_n'],
                                   cumulative_fallbacks=fallback_so_far,cumulative_censored_labels=fallback_so_far,
                                   state_sha256=key))
        # Even a load failure gets its own explicit per-parent result.
        a1.save(out/'per_parent'/(ident+'.json'),summary)
    a1.jsonl(out/'per_parent_results.jsonl',summaries)
    a1.jsonl(out/'timestamped_label_counts.jsonl',counts)
    return summaries,labels


def cutoff_analysis(summaries, labels):
    """Reconstruct observed prefixes only; no extrapolation beyond censoring."""
    observed = [r for r in labels if r['online_wall_seconds']<=CEILING]
    per_parent, aggregate = [], []
    scopes = [('overall',summaries)]
    scopes.extend((b,[s for s in summaries if s['band']==b]) for b in ('small','medium','large'))
    for scope, runs in scopes:
        ids = {s['parent_id'] for s in runs}
        data = [r for r in observed if r['parent_id'] in ids]
        for cutoff in CUTOFFS:
            kept = [r for r in data if r['online_wall_seconds']<=cutoff]
            used = sum(min(cutoff,s['online_seconds']) for s in runs if s['attempted'])
            completed = sum(s['complete'] and s['online_seconds']<=cutoff for s in runs)
            row = dict(scope=scope,cutoff_seconds=cutoff,selected_parents=len(runs),
                       attempted_parents=sum(s['attempted'] for s in runs),
                       completed_parents=completed,
                       unfinished_parents=sum(s['attempted'] for s in runs)-completed,
                       right_censored_observed=sum(s['right_censored'] for s in runs),
                       unattempted_parents=sum(not s['attempted'] for s in runs),
                       retained_labels=len(kept),observed_labels=len(data),
                       retained_percent=100*len(kept)/len(data) if data else None,
                       online_wall_seconds_used=used,
                       labels_per_hour=3600*len(kept)/used if used else None,
                       labels_by_r=dict(sorted(collections.Counter(r['remaining_n'] for r in kept).items())),
                       labels_by_family=dict(sorted(collections.Counter(r['family'] for r in kept).items())),
                       baseline_seconds=sum(s['baseline_seconds'] for s in runs))
            aggregate.append(row)
            if scope=='overall':
                for s in runs:
                    own = [r for r in data if r['parent_id']==s['parent_id']]
                    retained = [r for r in own if r['online_wall_seconds']<=cutoff]
                    seconds = min(cutoff,s['online_seconds']) if s['attempted'] else 0.
                    per_parent.append(dict(parent_id=s['parent_id'],family=s['family'],band=s['band'],
                                           cutoff_seconds=cutoff,retained_labels=len(retained),observed_labels=len(own),
                                           retained_percent=100*len(retained)/len(own) if own else None,
                                           online_wall_seconds_used=seconds,
                                           labels_per_hour=3600*len(retained)/seconds if seconds else None,
                                           completed=s['complete'] and s['online_seconds']<=cutoff,
                                           attempted=s['attempted'],right_censored_observed=s['right_censored'],
                                           labels_by_r=dict(sorted(collections.Counter(r['remaining_n'] for r in retained).items()))))
    overall = [r for r in aggregate if r['scope']=='overall']
    retaining = [r for r in overall if r['retained_percent'] is not None and r['retained_percent']>=90]
    throughputs = [r for r in overall if r['labels_per_hour'] is not None and r['observed_labels']>0]
    aids = dict(smallest_90_percent_cutoff=min((r['cutoff_seconds'] for r in retaining),default=None),
                throughput_maximizing_cutoff=max(throughputs,key=lambda r:(r['labels_per_hour'],-r['cutoff_seconds']))['cutoff_seconds'] if throughputs else None)
    return dict(aggregate=aggregate,per_parent=per_parent,decision_aids=aids)


def write_csv(path, rows):
    if not rows:
        a1.atomic(path,b'');return
    buffer = io.StringIO(newline='')
    writer = csv.DictWriter(buffer,fieldnames=list(rows[0]))
    writer.writeheader()
    for row in rows:
        writer.writerow({k:json.dumps(v,sort_keys=True) if isinstance(v,dict) else v for k,v in row.items()})
    a1.atomic(path,buffer.getvalue().encode())


def recommend(analysis, summaries, labels, policy=RECOMMENDATION_POLICY):
    """Apply the user's practical screening rule, without extrapolation.

    One observation is one distinct parent timing record, including a censored
    run with a known observation duration. Labels are not independent parent
    observations. Sparse groups are reported but do not impose retention tests.
    Efficiency uses usable durations; coverage includes all valid observed labels.
    """
    result=dict(status='INCONCLUSIVE',cap_seconds=None,reason='Measurements only; no recommendation requested.',
                criteria=dict(RECOMMENDATION_CRITERIA),policy=policy,
                interpretation='Practical screening criteria, not statistical guarantees.')
    if policy is None or policy=='measurements_only':
        return result
    a1.need(policy=='conservative','Unknown recommendation policy')
    observed=[r for r in labels if r['online_wall_seconds']<=CEILING]
    latest=collections.defaultdict(float)
    for r in observed:
        latest[r['parent_id']]=max(latest[r['parent_id']],r['online_wall_seconds'])
    usable={}
    for s in summaries:
        duration=s['online_seconds']
        if (s['attempted'] and isinstance(duration,(int,float)) and math.isfinite(duration) and duration>0
                and duration>=latest[s['parent_id']] and not s.get('online_duration_is_lower_bound',False)
                and s.get('status') not in ('RUNNING','LOAD_ERROR','NOT_ATTEMPTED','INTERRUPTED','PROCESS_ERROR','INVALID')):
            usable.setdefault(s['parent_id'],s)
    measured=[r for r in observed if r['parent_id'] in usable]
    measured_analysis=cutoff_analysis(list(usable.values()),measured)
    groups=[];group_rows=[]
    for dimension in ('family','band'):
        for name in sorted({s[dimension] for s in summaries}):
            ids={ident for ident,s in usable.items() if s[dimension]==name}
            own=[r for r in measured if r['parent_id'] in ids]
            sufficient=len(ids)>=RECOMMENDATION_CRITERIA['minimum_group_observations']
            status='INSUFFICIENTLY_SAMPLED' if not sufficient else 'MEANINGFUL' if own else 'NO_COMPLETE_LABELS'
            groups.append(dict(dimension=dimension,name=name,observations=len(ids),status=status))
            for cutoff in CUTOFFS:
                retained=sum(r['online_wall_seconds']<=cutoff for r in own)
                group_rows.append(dict(dimension=dimension,name=name,observations=len(ids),status=status,
                                       cutoff_seconds=cutoff,observed_labels=len(own),retained_labels=retained,
                                       retained_percent=100*retained/len(own) if own else None,
                                       retention_required=sufficient))
    minimum=RECOMMENDATION_CRITERIA['minimum_usable_records']
    enough=len(usable)>=minimum
    # At least one meaningful family and band estimate must exist. Groups with
    # three or more usable records but no labels cannot supply a retention estimate.
    estimable=(all(any(g['dimension']==dimension and g['status']=='MEANINGFUL' for g in groups)
                   for dimension in ('family','band'))
               and not any(g['status']=='NO_COMPLETE_LABELS' for g in groups))
    evaluations=[]
    coverage={r['remaining_n'] for r in observed}
    for row in measured_analysis['aggregate']:
        if row['scope']!='overall':
            continue
        cutoff=row['cutoff_seconds']
        tested=[g for g in group_rows if g['cutoff_seconds']==cutoff and g['retention_required']]
        retention_ok=bool(tested) and all(g['retained_percent'] is not None and
                                         g['retained_percent']>=RECOMMENDATION_CRITERIA['minimum_retained_percent'] for g in tested)
        missing=sorted(coverage-{r['remaining_n'] for r in observed if r['online_wall_seconds']<=cutoff})
        evaluations.append(dict(cutoff_seconds=cutoff,usable_timing_records=len(usable),
                                retained_labels=row['retained_labels'],observed_labels=row['observed_labels'],
                                retained_percent=row['retained_percent'],online_wall_seconds_used=row['online_wall_seconds_used'],
                                labels_per_hour=row['labels_per_hour'],group_retention_passes=retention_ok,
                                coverage_preserved=not missing,missing_remaining_job_counts=missing,
                                eligible=enough and estimable and bool(measured) and retention_ok and not missing))
    result.update(usable_timing_records=len(usable),total_timing_records=len(summaries),
                  excluded_parent_ids=sorted({s['parent_id'] for s in summaries}-set(usable)),
                  group_observations=groups,group_retention=group_rows,
                  insufficiently_sampled_groups=[g for g in groups if g['status']=='INSUFFICIENTLY_SAMPLED'],
                  candidate_evaluations=evaluations,efficiency_population='usable_timing_records',
                  observed_remaining_job_counts=sorted(coverage),
                  throughput_maximizing_cutoff=analysis['decision_aids']['throughput_maximizing_cutoff'])
    eligible=[r for r in evaluations if r['eligible'] and r['labels_per_hour'] is not None]
    if eligible:
        best=max(eligible,key=lambda r:(r['labels_per_hour'],-r['cutoff_seconds']))
        result.update(status='MEASURED_RECOMMENDATION',cap_seconds=best['cutoff_seconds'],
                      reason='Best observed labels/hour among cutoffs retaining >=90% in every family and size band with >=3 usable parent observations and preserving all observed remaining-job counts. Equal efficiencies prefer the shorter cutoff. Censoring limits the result to observed prefixes.',
                      retained_percent=best['retained_percent'],labels_per_hour=best['labels_per_hour'],
                      online_wall_seconds_used=best['online_wall_seconds_used'],
                      labels_by_r=dict(sorted(collections.Counter(r['remaining_n'] for r in measured if r['online_wall_seconds']<=best['cutoff_seconds']).items())))
    elif not enough:
        result['reason']=f'Only {len(usable)} usable timing records; at least {minimum} are required.'
    elif not estimable or not measured:
        result['reason']='Insufficient meaningful group retention estimates or no completed labels.'
    else:
        result['reason']='No tested cutoff satisfies the retention and remaining-job coverage requirements.'
    return result


def write_report(out, selected, parents, manifest, stop_reason):
    summaries,labels = refresh(out,selected,parents)
    analysis = cutoff_analysis(summaries,labels)
    recommendation=recommend(analysis,summaries,labels,RECOMMENDATION_POLICY)
    analysis['recommendation']=recommendation
    write_csv(out/'cutoff_comparison.csv',analysis['aggregate'])
    write_csv(out/'per_parent_cutoffs.csv',analysis['per_parent'])
    write_csv(out/'recommendation_candidates.csv',recommendation.get('candidate_evaluations',[]))
    write_csv(out/'group_retention.csv',recommendation.get('group_retention',[]))
    a1.save(out/'cutoff_analysis.json',analysis)
    attempted = sum(s['attempted'] for s in summaries)
    parents_attempted = sum(s['parent_attempted'] for s in summaries)
    censored = sum(s['right_censored'] for s in summaries)
    text = ['# Online Depth-1 instance timeout calibration','',
            f'Stop reason: {stop_reason}. Selected: {len(selected)}; parents attempted (including load/PI only): {parents_attempted}; online attempted: {attempted}; online right-censored: {censored}.',
            f'Catalog selection metadata: `{manifest["selection"]}`.',
            'The existing 900-second ceiling is shared by baseline PI and online teacher execution. Baseline PI is capped at 60 seconds, without screening out any selected parent. Both durations are recorded independently; the total execution budget is at most four hours.',
            'Online timestamps start just before loading the instance in the native teacher. Cumulative label counts include only validated, deduplicated complete Q1 vectors. The 30/60/120/180/300/600/900-second reconstructions use these timestamps.',
            'Throughput uses online teacher time only. Baseline time is a separate column. Main DFS timing includes logging and instrumentation overhead.',
            'Labels beyond 900 seconds are unobserved. A shared PI budget or the global budget may shorten observation further. Right-censored trajectories can bias retention and throughput; their durations are not completed-run durations. No completed-only runtime p90 is computed.',
            'Controller-derived times following external termination are marked as bounds; when interrupted between heartbeats, durations and probe work may be lower bounds. An unfinished in-flight vector is never a label. The last observed incumbent is marked when a final native result is unavailable.', '',
            '| Parent | Family | n / band | Status | Online s | PI s | Labels | Fallbacks | Initial / final incumbent |',
            '|---|---|---|---|---:|---:|---:|---:|---|']
    for s in summaries:
        text.append(f"| {s['parent_id']} | {s['family']} | {s['n']} / {s['band']} | {s['status']} | {s['online_seconds']:.3f} | {s['baseline_seconds']:.3f} | {s['complete_labels']} | {s['fallback_count']} | {s['initial_incumbent']} / {s['final_incumbent']} |")
    text.extend(['','| Scope | Cutoff s | Labels | Retained % | Online s used | Labels/hour | Completed / unfinished |',
                 '|---|---:|---:|---:|---:|---:|---|'])
    for r in analysis['aggregate']:
        retention = 'N/A' if r['retained_percent'] is None else f"{r['retained_percent']:.2f}"
        throughput = 'N/A' if r['labels_per_hour'] is None else f"{r['labels_per_hour']:.2f}"
        text.append(f"| {r['scope']} | {r['cutoff_seconds']} | {r['retained_labels']} | {retention} | {r['online_wall_seconds_used']:.3f} | {throughput} | {r['completed_parents']} / {r['unfinished_parents']} |")
    text.extend(['',f'Decision aids from observed labels: `{analysis["decision_aids"]}`.',
                 f'Recommendation: **{recommendation["status"]}**; cap seconds: {recommendation["cap_seconds"]}. {recommendation["reason"]}',
                 f'Usable timing records: {recommendation.get("usable_timing_records",0)}. Screening criteria: `{recommendation["criteria"]}`. These are practical screening criteria, not statistical guarantees.',
                 f'Insufficiently sampled groups (fewer than three usable parent observations): `{recommendation.get("insufficiently_sampled_groups",[])}`. Their measurements remain available, but their retention percentages do not constrain the recommendation.',
                 'Recommendation efficiency uses usable parent timing records. group_retention.csv reports group observation counts and retention at every cutoff; recommendation_candidates.csv records runtime, labels/hour, retention and coverage checks even when the recommendation is INCONCLUSIVE.',
                 'The smallest 90%-retention cutoff is contrasted with the throughput-maximizing cutoff above. A size-specific cap is not inferred from a sparse size band.',
                 'Coverage by remaining-job count and family is recorded for every cutoff in cutoff_comparison.csv; per-parent retention and coverage are in per_parent_cutoffs.csv. Counts in sparse size bands are descriptive only.',
                 f"Load failures (no silent replacements): `{[s['parent_id']+': '+s['load_error'] for s in summaries if s['load_error']]}`.",
                 'Unattempted parents remain listed. Completed, interrupted, and failed attempts are never silently rerun. Fixed-optimum archives and the correctness pilot remain separate.'])
    a1.atomic(out/'REPORT.md',('\n'.join(text)+'\n').encode())
    manifest.update(stop_reason=stop_reason,online_attempted=attempted,right_censored=censored,
                    parents_attempted=parents_attempted,parent_right_censored=sum(s['parent_right_censored'] for s in summaries),
                    complete_labels=len(labels),updated_utc=a1.now())
    a1.save(out/'manifest.json',manifest)


class ObservedBudget(a2.Budget):
    """The existing watchdog remains the only execution loop."""
    def __init__(self,*args,**kwargs):
        self.observer=None;self.last_save=0.
        super().__init__(*args,**kwargs)

    def tick(self,phase=None):
        super().tick(phase)
        if self.observer and time.monotonic()-self.last_save>=2:
            self.last_save=time.monotonic();self.observer()


def calibrate(instances=24,budget_hours=4.,small_cap=30.,large_cap=180.,out=OUT):
    """User-run only. Tests inject fixture catalog/solver utilities explicitly."""
    a1.need(instances==24 and 0<budget_hours<=4,'Requires 24 parents and <=4 hours')
    a1.need(math.isfinite(small_cap) and math.isfinite(large_cap) and small_cap>=0 and large_cap>=0,'Invalid label caps')
    out=Path(out);entry=time.monotonic();out.mkdir(parents=True,exist_ok=True)
    with a2.writer(out):
        budget=ObservedBudget(out,hours=budget_hours,entry=entry)
        selected=[];parents=[];manifest=None;reason='ERROR'
        try:
            with (ROOT/'data/catalog.csv').open(newline='',encoding='utf-8') as f:
                catalog=list(csv.DictReader(f))
            selected,selection=select_parents(catalog,instances)
            settings=dict(instances=instances,budget_hours=budget_hours,small_cap=small_cap,large_cap=large_cap,
                          caps={str(k):v for k,v in a2.CAPS.items()},memo_limit=1000000,shared_parent_ceiling=CEILING,
                          baseline_cap_seconds=60.,selection=selected,recommendation_policy=RECOMMENDATION_POLICY,
                          recommendation_criteria=RECOMMENDATION_CRITERIA)
            sources=[Path(__file__),ROOT/'scripts/run_pi_depth1_online_data_v1.py',
                     ROOT/'scripts/run_pi_depth1_dataset_a2_v1.py',ROOT/'scripts/run_pi_depth1_dataset_a1_v1.py',
                     ROOT/'src/paper_ssp/online_depth1_main.cpp',ROOT/'src/paper_ssp/online_depth1.hpp',
                     ROOT/'src/paper_ssp/core.hpp',ROOT/'src/paper_ssp/depth1.hpp',ROOT/'src/paper_ssp/mlp.hpp']
            fingerprint=dict(settings=settings,sources={a1.rel(p):a1.sha(p) for p in sources})
            if (out/'manifest.json').exists():
                manifest=a1.read(out/'manifest.json')
                a1.need(manifest['fingerprint']==fingerprint,'Calibration resume source/configuration mismatch')
            else:
                manifest=dict(schema_version=1,created_utc=a1.now(),selection=selection,fingerprint=fingerprint)
                a1.save(out/'manifest.json',manifest);a1.jsonl(out/'selected_catalog.jsonl',selected)
            parents=a1.lines(out/'parents.jsonl')
            online.build(BUILD)
            budget.tick('setup')
            header=(ROOT/'src/paper_ssp/mlp.hpp').read_text()
            a1.save(out/'feature_names.json',re.findall(r'"([^"]+)"',header.split('names={',1)[1].split('};',1)[0]))
            budget.observer=lambda:refresh(out,selected,parents)
            reason='ALL_SELECTED_FINISHED'
            for meta in selected:
                directory=out/'raw'/meta['instance_id']
                if (directory/'load_error.json').exists():
                    continue
                p=next((p for p in parents if p['parent_id']==meta['instance_id']),None)
                if p is None:
                    if budget.remaining()<=RESERVE:
                        reason='TOTAL_BUDGET';break
                    try:
                        p=online.parent(meta)
                        a1.need(p['n']==int(meta['n_jobs']) and p['m']==int(meta['n_tools']) and p['c']==int(meta['capacity']), 'Catalog dimensions mismatch')
                    except (ValueError,OSError) as ex:
                        a1.save(directory/'load_error.json',dict(status='LOAD_ERROR',error=str(ex),parent_id=meta['instance_id']))
                        refresh(out,selected,parents);continue
                    parents.append(p);a1.jsonl(out/'parents.jsonl',parents)
                a1.need(a1.sha(ROOT/p['path'])==p['parent_sha'],'Parent changed on resume')
                # Existing invoke reconciles persisted interrupted starts without rerunning.
                baseline_dir=directory/'baseline'
                cached=(baseline_dir/'request.json').exists() or (baseline_dir/'result.json').exists()
                allowed=min(60.,max(0.,budget.remaining()-RESERVE))
                if not cached and allowed<=0:
                    reason='TOTAL_BUDGET';break
                baseline=a2.invoke(baseline_dir,[BUILD/'ssp_paper.exe'],max(.01,allowed),
                                   dict(instance=str(ROOT/p['path']),mode='paper_pi',seconds=max(0.,allowed-.5),memo_limit=1000000),budget=budget)
                if baseline['output'].get('status')=='INTERRUPTED':
                    if cached:
                        refresh(out,selected,parents);continue
                    reason='INTERRUPTED';break
                online_dir=directory/'online'
                cached=(online_dir/'request.json').exists() or (online_dir/'result.json').exists()
                allowed=min(max(0.,CEILING-baseline['external_wall_seconds']),max(0.,budget.remaining()-RESERVE))
                if not cached and allowed<=0:
                    reason='TOTAL_BUDGET';break
                online_dir.mkdir(parents=True,exist_ok=True)
                request=dict(instance=str(ROOT/p['path']),trace=str(online_dir/'decisions.jsonl'),seconds=max(0.,allowed-.5),
                             small_cap=small_cap,large_cap=large_cap,memo_limit=1000000,timing_metadata=True,
                             timing_start_path=str(online_dir/'run_start.json'))
                result=a2.invoke(online_dir,[BUILD/'ssp_pi_depth1_online.exe'],max(.01,allowed),request,budget=budget)
                refresh(out,selected,parents)
                if result['output'].get('status')=='INTERRUPTED':
                    if cached:
                        continue
                    reason='INTERRUPTED';break
                if budget.remaining()<=RESERVE:
                    reason='TOTAL_BUDGET';break
        except KeyboardInterrupt:
            reason='INTERRUPTED'
        finally:
            budget.observer=None
            # A configuration mismatch must not rewrite a prior experiment report.
            if manifest is not None and manifest.get('fingerprint')==locals().get('fingerprint'):
                write_report(out,selected,parents,manifest,reason)
            budget.finish(reason)
