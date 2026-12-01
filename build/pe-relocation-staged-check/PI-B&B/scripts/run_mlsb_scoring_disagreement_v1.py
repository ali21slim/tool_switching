"""Eight fixed original-MLSB shadow diagnostics; no default action or tuning flags."""
from __future__ import annotations
import argparse
from collections import Counter
from decimal import Decimal
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time

import run_mlsb_gap_scoring_v1 as old

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'results/mlsb_scoring_disagreement_v1'
GAP=ROOT/'results/mlsb_gap_scoring_v1'
PLAN=list(zip(('Yanasse__Tabela3__L1-5','Yanasse__Tabela5__L1-3','Yanasse__Tabela3__L31-8','Crama__Tabela2__s1n010','Yanasse__Tabela5__L3-6','Catanzaro__Tabela2__datB5','Crama__Tabela2__s2n006','Yanasse__Tabela4__L13-7'),(150000,10000,20000,40000,20000,10000,10000,10000)))
POLICIES=('original','linear','quadratic','balanced')
PAIRS=tuple((POLICIES[i],POLICIES[j]) for i in range(4) for j in range(i+1,4))
BUCKETS=('0-2','3-5','6-8','9-11','12+')
FULL_NODES=(121473,1545,9248,18766,8220)
FIELDS=(*old.COUNTERS,'objective','permutation')
require=old.require
sha=old.sha
read=old.read
digest=old.digest


def atomic(path,data):
    # Windows indexing can briefly hold a destination without delete sharing.
    for attempt in range(6):
        try:
            old.atomic(path,data)
            return
        except PermissionError:
            if attempt==5:raise
            time.sleep(0.05*(attempt+1))


def save(path,value):
    atomic(path,(json.dumps(value,indent=2,allow_nan=False)+'\n').encode())


def immutable(path,value):
    if path.exists():require(read(path)==value,'Frozen diagnostic lock differs: '+str(path))
    else:save(path,value)


def sources():
    files=[ROOT/'CMakeLists.txt',ROOT/'README.md',ROOT/'CODEX_SSP_MLSB_SCORING_DISAGREEMENT_DIAGNOSTIC.md']
    files += [p for d in ('src','scripts','tests') for p in (ROOT/d).rglob('*') if p.is_file() and p.suffix in ('.cpp','.hpp','.py','.ssp')]
    return {p.relative_to(ROOT).as_posix():sha(p) for p in sorted(files)}


def authenticate_inputs():
    audit=read(OUT/'input_audit.json')
    old.verify_hashes(audit['protected_files'])
    require(sha(ROOT/'data/catalog.csv')==old.CATALOG_SHA,'Catalog mismatch')
    require(sha(ROOT/'results/initializer_research_v2/selection_bb.csv')==old.SELECTION_SHA,'Selection mismatch')
    lock=read(GAP/'reference_lock.json');manifest=read(GAP/'manifest.json')
    require(sha(GAP/'reference_lock.json')==manifest['reference_lock_sha256'],'Prior reference lock changed')
    verification=read(GAP/'verification.json')
    require(sha(GAP/'REPORT.md')==verification['report_sha256'],'Prior report changed')
    for name,h in audit['helper_body_sha256'].items():
        body=old.function_body((ROOT/'src/branching.cpp').read_text(),name)
        require(hashlib.sha256(body.encode()).hexdigest()==h,'Historical helper changed: '+name)
    allowed={'src/branching.cpp','src/branching.hpp','src/solver.cpp','src/solver.hpp','src/main.cpp','tests/test_mlsb_gap.cpp','tests/test_solver.cpp','CMakeLists.txt','README.md'}
    for path,h in audit['source_hashes_before_instrumentation'].items():
        if path not in allowed:require(sha(ROOT/path)==h,'Unapproved source change: '+path)
    rows,wrappers=old.saved_slots(manifest,lock)
    require(len(rows)==63 and all(r['run_status']=='VALID' for r in rows),'Prior scoring evidence incomplete')
    require({p:sum(r['search_nodes'] for r in rows if r['policy']==p and r['solver_status']=='OPTIMAL') for p in old.POLICIES}==audit['prior_node_totals'],'Prior node totals changed')
    selected={i['instance_id']:i for i in lock['instances']}
    refs={(r['instance_id'],r['role'],r['policy']):r for r in lock['references']}
    plan=[]
    for seq,(ident,cap) in enumerate(PLAN):
        instance=selected[ident]
        reference=refs[(ident,'ms40','mlsb')]
        require(sha(ROOT/instance['incumbent']['path'])==instance['incumbent']['sha256'],'Incumbent mismatch')
        if seq<5:require(reference['output']['status']=='OPTIMAL' and reference['output']['search_nodes']==FULL_NODES[seq],'Historical complete tree target mismatch')
        plan.append(dict(seq=seq+1,instance=instance,node_limit=cap,time_limit_s=90,watchdog_s=150,expected_full=seq<5,reference=reference,known_optimum=lock['known_optima'][ident]))
    return plan,audit


def checked(command):
    print('Check: '+subprocess.list2cmdline(list(map(str,command))),flush=True)
    p=subprocess.run(list(map(str,command)),cwd=ROOT,capture_output=True,text=True)
    record=dict(command=list(map(str,command)),exit_code=p.returncode,stdout=p.stdout,stderr=p.stderr)
    print(p.stdout+p.stderr,flush=True)
    require(p.returncode==0,'Build/test failed: '+str(command))
    return record


def prepare():
    plan,audit=authenticate_inputs()
    if (OUT/'manifest.json').exists():
        prepared();print('Existing preparation verified unchanged.');return
    tests=[checked(c) for c in (["cmake","-S",".","-B","build","-DCMAKE_BUILD_TYPE=Release"],
        ["cmake","--build","build","--config","Release","-j","4"],
        ["ctest","--test-dir","build","-C","Release","--output-on-failure","--verbose"],
        [sys.executable,"-m","unittest","discover","-s","tests","-p","test_mlsb_diagnostic.py","-v"])]
    old.verify_hashes(audit['protected_files'])
    env=old.environment()
    verification=dict(schema_version=1,tests=tests,passed=True,benchmark_processes_launched=0,prior_files_unchanged=True,preparation_utc=old.now())
    save(OUT/'preparation_verification.json',verification)
    manifest=dict(schema_version=1,campaign='mlsb_scoring_disagreement_v1',plan=plan,sources=sources(),environment=env,
        binaries={name:old.describe(old.executable(name)) for name in ('ssp_solver','ssp_gap_verify')},
        input_audit_sha256=sha(OUT/'input_audit.json'),preparation_verification_sha256=sha(OUT/'preparation_verification.json'),
        catalog_sha256=old.CATALOG_SHA,selection_sha256=old.SELECTION_SHA,
        prior_reference_paths={p.relative_to(ROOT).as_posix():sha(p) for p in (GAP/'reference_lock.json',GAP/'manifest.json',GAP/'verification.json',GAP/'selection.csv',GAP/'new_runs.csv',GAP/'REPORT.md')},
        prepared_utc=old.now(),diagnostic_policy='mlsb',sample_rule='first 100 any-disagreement decisions',traversals_planned=8)
    manifest['fingerprint']=digest(manifest)
    immutable(OUT/'manifest.json',manifest)
    for name in ('runs','traces'):(OUT/name).mkdir(exist_ok=True)
    (OUT/'BLOCKER.md').unlink(missing_ok=True)
    print('Prepared eight diagnostic traversals; no benchmark launched during prepare.')


def prepared():
    m=read(OUT/'manifest.json');copy=dict(m);fingerprint=copy.pop('fingerprint')
    require(digest(copy)==fingerprint,'Manifest fingerprint mismatch')
    require([(p['instance']['instance_id'],p['node_limit']) for p in m['plan']]==PLAN,'Plan mismatch')
    require(all((p['time_limit_s'],p['watchdog_s'])==(90,150) for p in m['plan']),'Budget mismatch')
    old.verify_hashes(m['sources']);old.verify_hashes(m['prior_reference_paths'])
    require(sha(OUT/'input_audit.json')==m['input_audit_sha256'],'Input audit changed')
    require(sha(OUT/'preparation_verification.json')==m['preparation_verification_sha256'],'Preparation verification changed')
    for b in m['binaries'].values():require(sha(ROOT/b['path'])==b['sha256'],'Binary changed')
    old.verify_hashes(read(OUT/'input_audit.json')['protected_files'])
    return m


def validate_counts(c):
    n=c['total_scored_decisions']
    require(old.nonnegative(n),'Invalid decision count')
    require(c['all_agree']+c['any_disagreement']==n,'Agreement partition')
    require(sum(c['shortlist_size'])==sum(c['four_distinct_choice_count'])==n,'Shortlist/choice histogram partition')
    require(c['shortlist_size'][0]==c['four_distinct_choice_count'][0]==0,'Invalid zero shortlist/choices')
    require(c['four_distinct_choice_count'][1]==c['all_agree'],'Unique-choice agreement')
    for name,p in c['policies'].items():
        require(p['primary_best_tie']+p['primary_unique_best']==n,'Primary partition')
        require(0<=p['all_primary_equal']<=p['primary_best_tie']+c['shortlist_size'][1],'All primary equal count')
        require(sum(p['selected_tsb_ranks'])==sum(p['distinct_primary_scores'])==sum(p['selected_job_ids'].values())==n,'Rank/score/job histogram partition')
        require(p['selected_tsb_ranks'][0]==p['distinct_primary_scores'][0]==0,'Invalid histogram rank')
        require(p['selected_tsb_ranks'][3]<=c['shortlist_size'][3],'Rank outside shortlist')
    for policy,a in c['alternatives'].items():
        require(a['strict_primary_preference']+a['primary_tie_broken_differently']==c['pairwise_disagreements']['original_vs_'+policy],'Disagreement classification partition')
        require(a['original_not_primary_best']==a['strict_primary_preference'],'Original primary dominance mismatch')
    def ints(x):
        if isinstance(x,dict):return all(ints(v) for v in x.values())
        if isinstance(x,list):return all(ints(v) for v in x)
        return old.nonnegative(x)
    require(ints(c),'Noninteger/negative counter')
    require(all(d<=n for d in c['pairwise_disagreements'].values()),'Pair count exceeds decisions')
    return n


def add_counts(values):
    if not values:return None
    def combine(items):
        if isinstance(items[0],dict):
            keys=sorted(set().union(*(i.keys() for i in items)))
            return {k:combine([i.get(k,0) for i in items]) for k in keys}
        if isinstance(items[0],list):return [combine([i[k] for i in items]) for k in range(len(items[0]))]
        return sum(items)
    # selected-job maps have keys absent on some instances/depths.
    def merge(a,b):
        if isinstance(a,dict):
            return {k:merge(a[k],b[k]) if k in a and k in b else a.get(k,b.get(k)) for k in sorted(a.keys()|b.keys())}
        if isinstance(a,list):return [merge(x,y) for x,y in zip(a,b,strict=True)]
        return a+b
    result=values[0]
    for v in values[1:]:result=merge(result,v)
    return result


def candidate_keys(c,G):
    b=c['N2']*G*G+c['L2'];require(c['B']==b,'Trace balanced algebra')
    require(all(old.nonnegative(c[k]) for k in ('N1','N2','L1','L2','B','job_id')),'Trace integer statistics')
    require(isinstance(c['TSB'],str),'TSB must preserve long-double value as string')
    t=Decimal(c['TSB']);require(t.is_finite(),'Nonfinite TSB')
    return ((c['N2'],c['L1'],c['N1'],t,c['job_id']),
        (c['L1'],c['N2'],c['N1'],t,c['job_id']),
        (c['L2'],c['L1'],c['N2'],c['N1'],t,c['job_id']),
        (b,c['N2'],c['L1'],c['N1'],t,c['job_id']))


def validate_diagnostic(output,trace_path,ident=None):
    d=output['mlsb_scoring_diagnostic'];require(d['schema_version']==1,'Diagnostic schema')
    n=validate_counts(d['totals'])
    require(n==d['total_scored_decisions']<=output['branch_decisions'],'Scored decisions vs DFS counters')
    require(d['skipped_singleton_decisions']==0,'Singleton fast path changed')
    require(tuple(d['depth_buckets'])==BUCKETS,'Depth bucket labels/order')
    for c in d['depth_buckets'].values():validate_counts(c)
    require(add_counts(list(d['depth_buckets'].values()))==d['totals'],'Depth counter totals mismatch')
    lines=[old.decode(line) for line in Path(trace_path).read_text(encoding='utf-8').splitlines()]
    require(len(lines)==d['sample_lines']==min(100,d['totals']['any_disagreement']),'Trace count/sample cap')
    last=0
    for row in lines:
        require(row['schema_version']==1 and (ident is None or row['instance_id']==ident),'Trace instance/schema mismatch')
        require(last<row['decision_ordinal']<=n,'Trace ordinal order');last=row['decision_ordinal']
        require(row['depth']==len(row['prefix_job_ids']) and row['gap_G']==row['U']-row['LB_parent']>0,'Trace prefix/gap')
        require(len(set(row['prefix_job_ids']))==len(row['prefix_job_ids']) and not set(row['prefix_job_ids'])&set(row['remaining_job_ids']),'Trace state jobs')
        cs=row['candidates'];ids=[c['job_id'] for c in cs];require(ids==row['top3_candidate_ids'] and len(ids)==min(3,len(row['remaining_job_ids'])) and len(set(ids))==len(ids),'Trace shortlist')
        require(set(ids)<=set(row['remaining_job_ids']),'Trace candidate outside remaining jobs')
        keys=[candidate_keys(c,row['gap_G']) for c in cs]
        selected={p:cs[min(range(len(cs)),key=lambda k:keys[k][i])]['job_id'] for i,p in enumerate(POLICIES)}
        require(selected==row['selected_job_ids'],'Trace argmin mismatch')
        require(len(set(selected.values()))>1,'Trace includes an agreement-only state')
        require(sorted(range(len(cs)),key=lambda k:(Decimal(cs[k]['TSB']),cs[k]['job_id']))==list(range(len(cs))),'Trace TSB shortlist order')
        for a,b in PAIRS:require(row['pairwise_disagreement'][a+'_vs_'+b]==(selected[a]!=selected[b]),'Trace mismatch flag')
        for i,p in enumerate(POLICIES):
            first=[k[i][0] for k in keys];minimum=min(first)
            require(row['primary_best_tie_counts'][p]==first.count(minimum),'Trace primary tie')
            if i:
                orig=first[ids.index(selected['original'])]
                expected=None if selected[p]==selected['original'] else 'strict_primary_preference' if minimum<orig else 'primary_tie_broken_differently'
                require(row['disagreement_classification'][p]==expected,'Trace disagreement classification')
    return lines


def command(m,p,trace):
    i=p['instance']
    return [str(ROOT/m['binaries']['ssp_solver']['path']),'--instance',i['normalized_path'],'--policy','mlsb','--time-limit-s','90','--node-limit',str(p['node_limit']),'--initial-order-file',i['incumbent']['path'],'--diagnose-mlsb-scoring',str(trace.relative_to(ROOT)).replace('\\','/')]


def validate_result(w,m,p,trace,reevaluate=False):
    require(w['exit_code'] in (0,2,3),'Solver exit failure')
    o=w['output'];i=p['instance']
    require((w['exit_code'],o['status']) in ((0,'OPTIMAL'),(2,'TIME_LIMIT'),(3,'NODE_LIMIT')),'Exit/status mismatch')
    require(o['instance']==i['normalized_path'] and o['policy']=='mlsb','Instance/policy mismatch')
    old.permutation(o['permutation'],int(i['n_jobs']))
    require(o['initial_order_loaded'] is True and o['initial_objective']==i['initial_objective'],'Initial-order/U mismatch')
    require(all(old.nonnegative(o[k]) for k in (*old.COUNTERS,'objective','initial_objective')) and old.numeric(o['elapsed_ms']),'Bad counters/objective')
    require(o['objective']<=o['initial_objective'] and o['search_nodes']<=p['node_limit'],'Incumbent/node budget invariant')
    if o['status']=='NODE_LIMIT':require(o['search_nodes']==p['node_limit'],'Node-limit stopping count')
    ev=w['objective_verification']
    require(ev['exit_code']==0 and old.decode(ev['stdout'])==ev['output'],'KTNS verification evidence')
    require(ev['output']['objective']==o['objective'] and ev['output']['permutation']==o['permutation'] and ev['output']['root_lower_bound']<=o['objective'],'KTNS/lower-bound mismatch')
    require(ev['executable_sha256']==m['binaries']['ssp_gap_verify']['sha256'],'KTNS verifier hash')
    known=p['known_optimum']
    if known is not None:
        require(o['objective']>=known,'Objective contradicts archived proof')
        if o['status']=='OPTIMAL':require(o['objective']==known,'OPTIMAL contradicts archived proof')
    validate_diagnostic(o,trace,i['instance_id'])
    if p['expected_full']:
        require(o['status']=='OPTIMAL','INCOMPLETE_EXPECTED_FULL: '+i['instance_id'])
        for k in FIELDS:require(o[k]==p['reference']['output'][k],'Historical full-tree mismatch '+i['instance_id']+' field '+k)


def sealed(w):
    return dict(w,payload_sha256=digest(w))


def load_slot(m,p):
    ident=p['instance']['instance_id'];path=OUT/'runs'/f'{ident}.json'
    if not path.exists():return None
    w=read(path);payload=dict(w);h=payload.pop('payload_sha256',None)
    require(h==digest(payload),'Corrupt diagnostic wrapper: '+ident)
    require(w['schema_version']==1 and w['manifest_fingerprint']==m['fingerprint'] and w['instance_id']==ident,'Stale wrapper provenance')
    require(w['incumbent_sha256']==p['instance']['incumbent']['sha256'] and w['binary_sha256']==m['binaries']['ssp_solver']['sha256'],'Wrapper input/binary fingerprint')
    trace=OUT/'traces'/f'{ident}.jsonl'
    expected=command(m,p,trace.with_suffix('.jsonl.tmp'))
    require(w['command']==expected and w['cwd']==str(ROOT),'Wrapper command mismatch')
    require(w['node_limit']==p['node_limit'] and w['time_limit_s']==90 and w['watchdog_s']==150,'Wrapper budget mismatch')
    require(type(w['executed']) is bool and old.numeric(w['external_wall_ms']),'Wrapper timing/execution schema')
    if w['status']=='VALID':
        require(w['executed'] and sha(trace)==w['trace_sha256'] and old.decode(w['stdout'])==w['output'],'Committed trace/stdout mismatch')
        validate_result(w,m,p,trace)
    else:require(w['status'] in ('RUN_ERROR','WATCHDOG_TIMEOUT','CORRECTNESS_ERROR','INCOMPLETE_EXPECTED_FULL'),'Unknown wrapper status')
    return w


def status_data(m):
    slots=[load_slot(m,p) for p in m['plan']]
    expected={p['instance']['instance_id']+'.json' for p in m['plan']}
    require({p.name for p in (OUT/'runs').glob('*.json')}<=expected,'Unexpected diagnostic slot')
    return dict(schema_version=1,planned=8,valid=sum(w is not None and w['status']=='VALID' for w in slots),missing=slots.count(None),
        errors=sum(w is not None and w['status']!='VALID' for w in slots),
        scored_decisions=sum(w['output']['mlsb_scoring_diagnostic']['total_scored_decisions'] for w in slots if w and w['status']=='VALID'),
        trace_lines=sum(w['output']['mlsb_scoring_diagnostic']['sample_lines'] for w in slots if w and w['status']=='VALID'),
        instances=[dict(instance_id=p['instance']['instance_id'],run_status=w['status'] if w else 'MISSING',solver_status=w['output'].get('status') if w and w.get('output') else None) for p,w in zip(m['plan'],slots,strict=True)]),slots


def run():
    m=prepared();state,slots=status_data(m)
    require(state['errors']==0,'Existing failed diagnostic slot; inspect blocker, do not rerun')
    try:
        for p,w in zip(m['plan'],slots,strict=True):
            if w is not None:continue
            ident=p['instance']['instance_id'];trace=OUT/'traces'/f'{ident}.jsonl';temp=trace.with_suffix('.jsonl.tmp')
            require(not trace.exists(),'Unpaired committed trace; refusing overwrite: '+ident)
            temp.unlink(missing_ok=True)
            w=dict(schema_version=1,manifest_fingerprint=m['fingerprint'],instance_id=ident,incumbent_sha256=p['instance']['incumbent']['sha256'],
                binary_sha256=m['binaries']['ssp_solver']['sha256'],command=command(m,p,temp),cwd=str(ROOT),environment=m['environment'],
                node_limit=p['node_limit'],time_limit_s=90,watchdog_s=150,started_utc=old.now(),ended_utc=None,executed=False,exit_code=None,
                stdout='',stderr='',output=None,status='RUN_ERROR',error=None,trace_sha256=None,objective_verification=None)
            t=time.perf_counter()
            try:
                w['executed']=True
                proc=subprocess.run(w['command'],cwd=ROOT,capture_output=True,text=True,timeout=150)
                w.update(exit_code=proc.returncode,stdout=proc.stdout,stderr=proc.stderr,external_wall_ms=(time.perf_counter()-t)*1000)
                if proc.returncode not in (0,2,3):raise RuntimeError('Solver failed: '+proc.stdout+proc.stderr)
                w['status']='CORRECTNESS_ERROR';w['output']=old.decode(proc.stdout)
                w['objective_verification']=old.verify_order(m,p['instance'],w['output']['permutation'])
                validate_result(w,m,p,temp)
                w['trace_sha256']=sha(temp);os.replace(temp,trace);w['status']='VALID'
            except subprocess.TimeoutExpired as exc:
                w.update(status='WATCHDOG_TIMEOUT',stdout=old.text_output(exc.stdout),stderr=old.text_output(exc.stderr),error='150-second diagnostic watchdog')
            except Exception as exc:
                w['error']=str(exc)
                if 'INCOMPLETE_EXPECTED_FULL' in str(exc):w['status']='INCOMPLETE_EXPECTED_FULL'
            finally:
                w['ended_utc']=old.now()
                w.setdefault('external_wall_ms',(time.perf_counter()-t)*1000)
                # Failed traces are uncommitted evidence, never accepted as successful samples.
                if w['status']!='VALID' and temp.exists():w['uncommitted_trace_sha256']=sha(temp)
                save(OUT/'runs'/f'{ident}.json',sealed(w))
            state,_=status_data(m);save(OUT/'status.json',state)
            print(ident,w['status'],w['output'].get('status') if w['output'] else None,flush=True)
            if w['status']!='VALID':
                atomic(OUT/'BLOCKER.md',('# Diagnostic validation blocker\n\n'+ident+': '+str(w['error'])+'\n').encode());raise ValueError(w['error'])
    finally:
        state,_=status_data(m);save(OUT/'status.json',state)
    print(json.dumps(state,indent=2))


def percent(num,den):return 100*num/den if den else None


def table(fields,rows):
    def cell(v):
        if v is None:return 'N/A'
        if isinstance(v,float):return f'{v:.2f}'
        return str(v).replace('|','\\|').replace('\n',' ')
    return '| '+' | '.join(fields)+' |\n| '+' | '.join('---' for _ in fields)+' |\n'+'\n'.join('| '+' | '.join(cell(r.get(k)) for k in fields)+' |' for r in rows)+'\n'


def csv_save(name,rows):
    require(rows,'No rows for '+name)
    formatted=[{k:(f'{v:.2f}' if isinstance(v,float) and k.endswith('_pct') else v) for k,v in r.items()} for r in rows]
    atomic(OUT/name,old.csv_bytes(list(rows[0]),formatted))


def build_report(m,state,valid):
    totals=add_counts([w['output']['mlsb_scoring_diagnostic']['totals'] for p,w in valid])
    n=validate_counts(totals)
    instance_rows=[];depth_rows=[];tie_rows=[];samples=[];outcomes=[]
    for p,w in valid:
        ident=p['instance']['instance_id'];o=w['output'];d=o['mlsb_scoring_diagnostic'];c=d['totals'];den=c['total_scored_decisions']
        row=dict(instance_id=ident,status=o['status'],expected_full=p['expected_full'],node_limit=p['node_limit'],search_nodes=o['search_nodes'],branch_decisions=o['branch_decisions'],scored_decisions=den,K2plus_scored=den-c['shortlist_size'][1],all_agree=c['all_agree'],any_disagreement=c['any_disagreement'],all_agree_pct=percent(c['all_agree'],den),any_disagreement_pct=percent(c['any_disagreement'],den),trace_lines=d['sample_lines'])
        for policy in POLICIES[1:]:
            mismatch=c['pairwise_disagreements']['original_vs_'+policy];a=c['alternatives'][policy]
            row.update({policy+'_disagreements':mismatch,policy+'_disagreement_pct':percent(mismatch,den),policy+'_K2plus_pct':percent(mismatch,den-c['shortlist_size'][1]),policy+'_strict_primary':a['strict_primary_preference'],policy+'_strict_share_pct':percent(a['strict_primary_preference'],mismatch),policy+'_tie_break':a['primary_tie_broken_differently'],policy+'_tie_break_share_pct':percent(a['primary_tie_broken_differently'],mismatch)})
        instance_rows.append(row)
        for bucket in BUCKETS:
            b=d['depth_buckets'][bucket];bn=b['total_scored_decisions']
            for policy in POLICIES[1:]:depth_rows.append(dict(scope='instance',instance_id=ident,depth_bucket=bucket,policy=policy,scored_decisions=bn,K2plus_scored=bn-b['shortlist_size'][1],disagreements=b['pairwise_disagreements']['original_vs_'+policy],disagreement_pct=percent(b['pairwise_disagreements']['original_vs_'+policy],bn),all_agree=b['all_agree'],any_disagreement=b['any_disagreement']))
        for policy in POLICIES:
            b=c['policies'][policy]
            tie_rows.append(dict(scope='instance',instance_id=ident,policy=policy,scored_decisions=den,primary_best_tie=b['primary_best_tie'],primary_best_tie_pct=percent(b['primary_best_tie'],den),primary_unique_best=b['primary_unique_best'],primary_unique_best_pct=percent(b['primary_unique_best'],den),all_primary_equal=b['all_primary_equal'],all_primary_equal_pct=percent(b['all_primary_equal'],den),distinct_primary_scores_1=b['distinct_primary_scores'][1],distinct_primary_scores_2=b['distinct_primary_scores'][2],distinct_primary_scores_3=b['distinct_primary_scores'][3]))
        records=validate_diagnostic(o,OUT/'traces'/f'{ident}.jsonl',ident)
        samples.extend((p['seq'],r) for r in records)
        outcomes.append(dict(instance_id=ident,status=o['status'],search_nodes=o['search_nodes'],scored_decisions=den,full_tree_fields_match=(all(o[k]==p['reference']['output'][k] for k in FIELDS) if p['expected_full'] else None),trace_lines=len(records),wrapper_sha256=sha(OUT/'runs'/f'{ident}.json'),trace_sha256=sha(OUT/'traces'/f'{ident}.jsonl')))
    for bucket in BUCKETS:
        b=add_counts([w['output']['mlsb_scoring_diagnostic']['depth_buckets'][bucket] for p,w in valid]);bn=b['total_scored_decisions']
        for policy in POLICIES[1:]:depth_rows.append(dict(scope='overall',instance_id='ALL',depth_bucket=bucket,policy=policy,scored_decisions=bn,K2plus_scored=bn-b['shortlist_size'][1],disagreements=b['pairwise_disagreements']['original_vs_'+policy],disagreement_pct=percent(b['pairwise_disagreements']['original_vs_'+policy],bn),all_agree=b['all_agree'],any_disagreement=b['any_disagreement']))
    for policy in POLICIES:
        b=totals['policies'][policy]
        tie_rows.append(dict(scope='overall',instance_id='ALL',policy=policy,scored_decisions=n,primary_best_tie=b['primary_best_tie'],primary_best_tie_pct=percent(b['primary_best_tie'],n),primary_unique_best=b['primary_unique_best'],primary_unique_best_pct=percent(b['primary_unique_best'],n),all_primary_equal=b['all_primary_equal'],all_primary_equal_pct=percent(b['all_primary_equal'],n),distinct_primary_scores_1=b['distinct_primary_scores'][1],distinct_primary_scores_2=b['distinct_primary_scores'][2],distinct_primary_scores_3=b['distinct_primary_scores'][3]))
    comparison=[]
    for group in ('all','completed','capped'):
        members=[(p,w) for p,w in valid if group=='all' or (group=='completed')==(w['output']['status']=='OPTIMAL')]
        if not members:continue
        c=add_counts([w['output']['mlsb_scoring_diagnostic']['totals'] for p,w in members]);den=c['total_scored_decisions']
        for a,b in PAIRS:
            key=a+'_vs_'+b;num=c['pairwise_disagreements'][key]
            eligible=[w['output']['mlsb_scoring_diagnostic']['totals'] for p,w in members if w['output']['mlsb_scoring_diagnostic']['total_scored_decisions']>0]
            alt=c['alternatives'][b] if a=='original' else None
            comparison.append(dict(group=group,policy_a=a,policy_b=b,instances=len(members),macro_instances=len(eligible),scored_decisions=den,K2plus_scored=den-c['shortlist_size'][1],disagreements=num,micro_disagreement_pct=percent(num,den),K2plus_disagreement_pct=percent(num,den-c['shortlist_size'][1]),macro_disagreement_pct=statistics.mean(percent(x['pairwise_disagreements'][key],x['total_scored_decisions']) for x in eligible) if eligible else None,strict_primary=alt['strict_primary_preference'] if alt else None,strict_share_pct=percent(alt['strict_primary_preference'],num) if alt else None,tie_break=alt['primary_tie_broken_differently'] if alt else None,tie_break_share_pct=percent(alt['primary_tie_broken_differently'],num) if alt else None))
    for name,rows in (('per_instance.csv',instance_rows),('per_depth.csv',depth_rows),('primary_ties.csv',tie_rows),('comparison_summary.csv',comparison)):csv_save(name,rows)
    # Re-read generated raw counts, independently reconstruct aggregate numerators.
    reread=old.csv_read(OUT/'per_instance.csv')
    require(sum(int(r['scored_decisions']) for r in reread)==n,'CSV decision sum')
    for policy in POLICIES[1:]:require(sum(int(r[policy+'_disagreements']) for r in reread)==totals['pairwise_disagreements']['original_vs_'+policy],'CSV disagreement sum')
    require(all(sum(int(r['scored_decisions']) for r in old.csv_read(OUT/'per_depth.csv') if r['scope']=='instance' and r['policy']==policy)==n for policy in POLICIES[1:]),'CSV depth denominator sum')
    overall=[r for r in comparison if r['group']=='all' and r['policy_a']=='original']
    q=next(r for r in overall if r['policy_b']=='quadratic');linear=next(r for r in overall if r['policy_b']=='linear')
    strict=sum(totals['alternatives'][p]['strict_primary_preference'] for p in POLICIES[1:]);tie=sum(totals['alternatives'][p]['primary_tie_broken_differently'] for p in POLICIES[1:])
    reason='strict improvement in the alternative primary score' if strict>tie else 'different tie-breaking among equal primary scores' if tie>strict else 'equal numbers of strict-primary and tie-breaking changes'
    def pct(x):return f'{x:.2f}%' if x is not None else 'N/A'
    summary=f"{state['valid']} / 8 intended diagnostic runs validated; {state['missing']} missing and {state['errors']} failed. The original-MLSB traversals scored **{n:,} decisions** (singleton states excluded). Original versus quadratic disagreed on **{q['disagreements']:,}/{n:,} ({pct(q['micro_disagreement_pct'])})**; original versus linear on **{linear['disagreements']:,}/{n:,} ({pct(linear['micro_disagreement_pct'])})**. All four agreed on {totals['all_agree']:,}/{n:,} ({pct(percent(totals['all_agree'],n))}); any pair disagreed on {totals['any_disagreement']:,}/{n:,} ({pct(percent(totals['any_disagreement'],n))}). "
    summary+=('Most scored nodes select the same job under all four rules. ' if totals['all_agree']>totals['any_disagreement'] else 'At least half the scored nodes have some scoring-choice disagreement. ')
    summary+=f"Across the three original-versus-alternative comparisons, the most common changed-decision explanation is **{reason}** ({strict:,} strict-primary versus {tie:,} primary-tie changes; a state may contribute to more than one comparison). These are choices on original-MLSB visited states only, not counterfactual subtree measurements or a representative instance sample."
    ranks=[dict(policy=p,scored_decisions=n,rank_1=totals['policies'][p]['selected_tsb_ranks'][1],rank_2=totals['policies'][p]['selected_tsb_ranks'][2],rank_3=totals['policies'][p]['selected_tsb_ranks'][3]) for p in POLICIES]
    matrix=[]
    for a in POLICIES:
        r=dict(policy=a)
        for b in POLICIES:
            if a==b:num=0
            else:
                i,j=sorted((POLICIES.index(a),POLICIES.index(b)));num=totals['pairwise_disagreements'][POLICIES[i]+'_vs_'+POLICIES[j]]
            r[b]=f'{num}/{n} ({pct(percent(num,n))})'
        matrix.append(r)
    selected_examples=[]
    ordered=sorted(samples,key=lambda item:(item[0],item[1]['decision_ordinal']))
    def choose(predicate):
        for item in ordered:
            if predicate(item[1]) and item not in selected_examples:selected_examples.append(item);break
    for lo,hi in ((0,2),(3,8),(9,10**9)):choose(lambda r,lo=lo,hi=hi:lo<=r['depth']<=hi and r['pairwise_disagreement']['original_vs_quadratic'])
    choose(lambda r:not r['pairwise_disagreement']['original_vs_quadratic'] and (r['pairwise_disagreement']['original_vs_linear'] or r['pairwise_disagreement']['original_vs_balanced']))
    for item in ordered:
        if len(selected_examples)>=5:break
        if item not in selected_examples:selected_examples.append(item)
    example_text=[]
    for seq,r in selected_examples:
        example_text.append(f"### {r['instance_id']}, scored decision {r['decision_ordinal']}\n\nDepth {r['depth']}; prefix `{r['prefix_job_ids']}`; remaining `{r['remaining_job_ids']}`; U={r['U']}, LB(parent)={r['LB_parent']}, G={r['gap_G']}. Ordered TSB shortlist: `{r['top3_candidate_ids']}`.\n\n"+table(['job_id','N1','N2','L1','L2','B','TSB'],r['candidates'])+'\nSelected IDs: `'+json.dumps(r['selected_job_ids'],sort_keys=True)+'`. Classification against original: `'+json.dumps(r['disagreement_classification'],sort_keys=True)+'`. Primary-minimum multiplicities: `'+json.dumps(r['primary_best_tie_counts'],sort_keys=True)+'`. The exact keys above explain the different selected IDs; no subtree under a shadow choice was traversed here.')
    if not example_text:example_text=['No disagreeing decisions were sampled; there are no concrete disagreement examples to show.']
    previous=old.csv_read(GAP/'paired_comparisons.csv');association=[]
    for p,w in valid:
        if not p['expected_full']:continue
        ident=p['instance']['instance_id'];prior=next(r for r in previous if (r['instance_id'],r['new_policy'],r['reference_id'])==(ident,'mlsb_quadratic','mlsb'))
        row=next(r for r in instance_rows if r['instance_id']==ident)
        association.append(dict(instance_id=ident,scored_decisions=row['scored_decisions'],original_vs_quadratic=row['quadratic_disagreements'],disagreement_pct=row['quadratic_disagreement_pct'],previous_original_nodes=int(prior['reference_nodes']),previous_quadratic_nodes=int(prior['new_nodes']),previous_completed_tree_reduction_pct=float(prior['node_reduction_pct']) if prior['node_reduction_pct'] else None))
    prior_totals=read(OUT/'input_audit.json')['prior_node_totals']
    prior_rows=[dict(policy='original',matched_optimal_instances=13,completed_nodes=169995,node_reduction_pct=0)]+[dict(policy=p,matched_optimal_instances=13,completed_nodes=prior_totals['mlsb_'+p],node_reduction_pct=100*(1-prior_totals['mlsb_'+p]/169995)) for p in POLICIES[1:]]
    metadata=read(OUT/'preparation_verification.json')
    protected=read(OUT/'input_audit.json')['protected_files'];old.verify_hashes(protected)
    evidence=[dict(instance_id=x['instance_id'],wrapper_sha256=x['wrapper_sha256'],trace_sha256=x['trace_sha256']) for x in outcomes]
    unique_hist=totals['four_distinct_choice_count']
    zero=[r['instance_id'] for r in instance_rows if r['scored_decisions']==0]
    hypothesis=('Explanation (a) is better supported on the observed original-MLSB nodes: the scoring rules usually choose the same shortlisted job. The reported disagreements identify exceptions, not a causal estimate of alternate-subtree quality.' if totals['all_agree']>totals['any_disagreement'] else 'Explanation (b) is better supported as a descriptive account of these observed nodes: alternative rules often select a different shortlisted job while the previous campaign showed localized completed-tree gains. This association does not establish that any particular changed decision helps or harms a subtree.')
    sections=[
        ('Executive summary',summary),
        ('Implementation and invariance','Original key `(N2,L1,N1,TSB,id)`; linear `(L1,N2,N1,TSB,id)`; quadratic `(L2,L1,N2,N1,TSB,id)`; balanced `(B,N2,L1,N1,TSB,id)`, with B=N2*G^2+L2 and G=U-LB(parent)>0. Checked uint64 arithmetic preserves overflow failures. Top-three TSB ranking, second-level selection, ordered-vector bound reuse, terminal exclusion, multiplicities, child order, pruning, KTNS and incumbent updates are unchanged. One original-MLSB traversal supplies all four choices from stored candidate records; no fourth-ranked lookahead or extra KTNS/bound probes are used. A null diagnostics sink opens no files or diagnostic arrays.\n\nRelease CTest plus focused Python checks passed; real synthetic decisions match independent historical statistics/argmins and exact probe/KTNS counts. Tiny full-tree tests compare every original search counter and permutation, excluding elapsed time. The five intended completed diagnostic traversals must exactly match archived nodes, leaves, prunes, decisions, expert probes, objective and permutation.\n\n'+table(['instance_id','full_tree_fields_match'],[x for x in outcomes if x['full_tree_fields_match'] is not None])),
        ('Instance list and run status',table(['instance_id','run_status','solver_status'],state['instances'])+'\n'+table(['instance_id','status','expected_full','node_limit','search_nodes','branch_decisions','scored_decisions','trace_lines'],instance_rows)+'\nOPTIMAL is a completed traversal; NODE_LIMIT is a DFS-capped partial traversal; TIME_LIMIT is time-censored. No capped node count is treated as a complete tree.'),
        ('Per-instance disagreement',table(['instance_id','scored_decisions','K2plus_scored','linear_disagreements','linear_disagreement_pct','quadratic_disagreements','quadratic_disagreement_pct','balanced_disagreements','balanced_disagreement_pct','any_disagreement','any_disagreement_pct','all_agree','all_agree_pct'],instance_rows)+'\nEach rate is mismatch count divided by that row\'s scored-decision denominator. K2plus rates are also saved in per_instance.csv; singleton states are excluded.'),
        ('Overall and depth-wise results',table(['group','policy_a','policy_b','instances','macro_instances','scored_decisions','K2plus_scored','disagreements','micro_disagreement_pct','K2plus_disagreement_pct','macro_disagreement_pct'],[r for r in comparison if r['policy_a']=='original'])+'\nMicro averages sum counts before dividing. Macro averages give each nonzero-decision instance equal weight. Zero-decision instances excluded from macro denominators: '+(', '.join(zero) if zero else 'none')+'. Micro rates can be dominated by the largest traversal; neither rate estimates unseen-instance performance without bias. Completed and capped subgroups are reported separately.\n\nThese depths describe ORIGINAL MLSB visited nodes, not alternate-policy traversals. Every depth row retains its own denominator.\n\n'+table(['depth_bucket','policy','scored_decisions','disagreements','disagreement_pct','all_agree','any_disagreement'],[r for r in depth_rows if r['scope']=='overall'])+'\nFull per-instance depth distributions are in per_depth.csv.\n\n'+table(['instance_id','depth_bucket','policy','scored_decisions','disagreements','disagreement_pct'],[r for r in depth_rows if r['scope']=='instance'])),
        ('Pairwise agreement matrix and shortlist-rank outcomes','Entries are **disagreement count / matched-state denominator (percentage)**, with diagonal zero; agreement is the denominator minus that cell count.\n\n'+table(['policy',*POLICIES],matrix)+'\n'+table(['policy','scored_decisions','rank_1','rank_2','rank_3'],ranks)+f'\nDistinct selected-job histogram: one={unique_hist[1]}, two={unique_hist[2]}, three={unique_hist[3]}; four is impossible with a top-three shortlist. Per-instance rank and selected-ID histograms are retained in wrappers.'),
        ('Tie/discrimination analysis','A primary-best tie counts at least two candidates attaining the minimum first score. All-primary-equal is a subset; primary-unique-best complements the best-tie count. These are not ties of full lexicographic keys, which include distinct job IDs. Distinct-primary-score histograms for 1/2/3 values are included below.\n\n'+table(list(tie_rows[0]),tie_rows)+'\nChanged-decision classifications use each alternative\'s primary score relative to the original selection. N/A means no disagreements; denominator is the disagreement count, not all decisions.\n\n'+table(['group','policy_b','disagreements','strict_primary','strict_share_pct','tie_break','tie_break_share_pct'],[r for r in comparison if r['policy_a']=='original'])+'\nPer-instance classifications:\n\n'+table(['instance_id','linear_disagreements','linear_strict_primary','linear_strict_share_pct','linear_tie_break','linear_tie_break_share_pct','quadratic_disagreements','quadratic_strict_primary','quadratic_strict_share_pct','quadratic_tie_break','quadratic_tie_break_share_pct','balanced_disagreements','balanced_strict_primary','balanced_strict_share_pct','balanced_tie_break','balanced_tie_break_share_pct'],instance_rows)),
        ('Representative decision examples','The first 100 any-disagreement states per run form a deterministic DFS-order sample, not a random sample. Examples prioritize earliest original-versus-quadratic disagreements in depth bands 0–2, 3–8 and 9+, then a nonquadratic-only mismatch when present. At most five actual records follow. TSB strings retain the platform long-double decimal value.\n\n'+'\n\n'.join(example_text)),
        ('Relation to the previous 63-run results',table(list(prior_rows[0]),prior_rows)+'\nThose totals come from the previous 13 jointly solved trees, not from these eight diagnostic traversals. Eight diagnostically selected instances are not a new representative sample or a revised tree-reduction estimate.\n\nDescriptive association on the five intended complete-tree diagnostic instances:\n\n'+table(list(association[0]),association) if association else 'No complete-tree association rows available.'),
        ('Conclusion and next experimentally testable step',hypothesis+'\n\nThe top-three limitation remains untested: no second-level scores for fourth-or-worse candidates were evaluated. These observations cannot establish whether the shortlist excludes better decisions. '+('A shortlist-probe study is the more direct next hypothesis to test whether the present candidate restriction is binding, because changing among these three often leaves the selected job unchanged. That proposal is not evidence that an excluded candidate is superior.' if totals['all_agree']>totals['any_disagreement'] else 'A structural score is the more direct next hypothesis to test whether alternate choices predict actual subtree quality better, because changing the existing score already changes many decisions without broad prior tree reductions.')+' This is a recommendation only; no follow-on implementation or run was performed. No causality test, AI training, test-split evaluation, runtime-policy ranking or out-of-sample claim is made. Diagnostic arithmetic/trace overhead is not a policy-performance metric.'),
        ('Reproduction and integrity','Commands from the repository root:\n\n```sh\npython3 scripts/run_mlsb_scoring_disagreement_v1.py prepare\npython3 scripts/run_mlsb_scoring_disagreement_v1.py run\npython3 scripts/run_mlsb_scoring_disagreement_v1.py status\npython3 scripts/run_mlsb_scoring_disagreement_v1.py report\n```\n\nOptional solver flag: `--diagnose-mlsb-scoring OUTPUT.jsonl`, valid only with `--policy mlsb`. Run uses precisely the eight fixed instances, 90-second solver limit, fixed DFS caps and 150-second watchdog; temporary traces are committed only after validation. No 21/63-run campaign or initializer was executed. No diagnostic successful slot is silently retried.\n\nArtifacts: manifest.json, input_audit.json, preparation_verification.json, status.json, runs/<ID>.json, traces/<ID>.jsonl, per_instance.csv, per_depth.csv, primary_ties.csv, comparison_summary.csv, verification.json and REPORT.md in results/mlsb_scoring_disagreement_v1/. All original benchmark/result files retain their audited SHA-256. The earlier prepare-only instruction MD was superseded by the current diagnostic instructions; saved experimental evidence was authenticated independently.\n\nCatalog SHA `'+old.CATALOG_SHA+'`; selection SHA `'+old.SELECTION_SHA+'`. Current environment:\n\n```json\n'+json.dumps(m['environment'],indent=2)+'\n```\n\nFrozen executable hashes:\n\n```json\n'+json.dumps(m['binaries'],indent=2)+'\n```\n\nEvidence hashes:\n\n'+table(list(evidence[0]),evidence)+'\nWarnings/failures: '+('none; all eight traversals validated.' if state['valid']==8 else 'INCOMPLETE: inspect status.json and BLOCKER.md; conclusions use validated observations only.')+' Sources, prior reference hashes, compiler metadata and test output are recorded in manifest.json/preparation_verification.json. verification.json records final report and CSV hashes without a self-referential report hash.')]
    text='# MLSB scoring-decision disagreement diagnostic'+(' — INCOMPLETE' if state['valid']!=8 else '')+'\n\n'+'\n\n'.join(f'## {i}. {title}\n\n{body}' for i,(title,body) in enumerate(sections,1))+'\n'
    atomic(OUT/'REPORT.md',text.encode())
    verification=dict(schema_version=1,generated_utc=old.now(),complete=state['valid']==8,state=state,total_scored_decisions=n,totals=totals,
        counter_integrity_passed=True,depth_sums_passed=True,trace_argmins_and_classifications_verified=True,generated_csv_count_sums_verified=True,
        outcomes=outcomes,comparison_summary=comparison,previous_results_authenticated=True,protected_files_unchanged=True,
        manifest_sha256=sha(OUT/'manifest.json'),source_hashes=m['sources'],binary_hashes=m['binaries'],preparation_verification=metadata,
        artifact_hashes={name:sha(OUT/name) for name in ('REPORT.md','per_instance.csv','per_depth.csv','primary_ties.csv','comparison_summary.csv')})
    save(OUT/'verification.json',verification)
    print('Report saved: '+str(OUT/'REPORT.md'))


def report():
    m=prepared();state,slots=status_data(m)
    valid=[(p,w) for p,w in zip(m['plan'],slots,strict=True) if w and w['status']=='VALID']
    require(valid,'No validated diagnostic observations to report')
    build_report(m,state,valid)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command')
    for name in ('prepare','run','status','report'):sub.add_parser(name)
    args=parser.parse_args(argv)
    if args.command is None:parser.print_help();return 0
    try:
        require(sys.version_info>=(3,11),'Python 3.11+ required')
        if args.command=='prepare':prepare()
        elif args.command=='run':run()
        elif args.command=='status':print(json.dumps(status_data(prepared())[0],indent=2))
        elif args.command=='report':report()
        return 0
    except (Exception,KeyboardInterrupt) as exc:
        if args.command=='prepare':atomic(OUT/'BLOCKER.md',('# Preparation blocker\n\n'+str(exc)+'\n').encode())
        print('ERROR: '+str(exc),file=sys.stderr);return 1


if __name__=='__main__':raise SystemExit(main())
