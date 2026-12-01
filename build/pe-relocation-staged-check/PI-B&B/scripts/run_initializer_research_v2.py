"""Frozen SSP research V2: screen, train-only freeze, confirmation and exact B&B."""
import argparse
from collections import Counter
import csv
import datetime as dt
import hashlib
import io
import json
import math
import os
from pathlib import Path
import platform
import re
import statistics as stats
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'results/initializer_research_v2'
TRAIN=ROOT/'results/initializer_experiment_A/selection.csv'
VALIDATION_IDS='''Catanzaro__Tabela2__datB5
Catanzaro__Tabela3__datB4
Catanzaro__Tabela1__datC6
Catanzaro__Tabela4__datC9
Crama__Tabela1__s1n010
Crama__Tabela2__s1n010
Crama__Tabela3__s1n008
Crama__Tabela4__s1n007
Crama__Tabela2__s2n006
Crama__Tabela4__s3n004
Yanasse__Tabela5__L1-3
Yanasse__Tabela5__L1-7
Yanasse__Tabela5__L2-10
Yanasse__Tabela5__L3-6
Yanasse__Tabela3__L1-5
Yanasse__Tabela3__L25-1
Yanasse__Tabela3__L31-8
Yanasse__Tabela5__L8-9
Yanasse__Tabela4__L1-1
Yanasse__Tabela4__L13-7
Yanasse__Tabela4__L18-8
Yanasse__Tabela4__L9-8
Yanasse__Tabela4__L20-10
Yanasse__Tabela4__L26-7
'''
KS=(3,5,8,12);WS=(16,32,64)
ANCHORS=('baseline','dijkstra_full','astar_full','ms40','ms_corrected_time_dijkstra','ms_corrected_time_astar')
METHODS=ANCHORS+tuple(f'{c}_depth_k{k:02}' for c in ('d','a') for k in KS)+tuple(f'{c}_width_w{w}' for c in ('d','a') for w in WS)+tuple(f'{c}_combo_k{k:02}_w{w}' for c in ('d','a') for k in KS for w in WS)+tuple(f'p_ktns_k{k:02}_w{w}' for k in KS for w in WS)
ROLES=('baseline','ms40','astar_full','winner_dijkstra','winner_astar','winner_prefix')
POLICIES=('baseline','mlsb')
STATES=('VALID','TIMEOUT','RUN_ERROR','CORRECTNESS_ERROR','DEPENDENCY_ERROR','NOT_RUN')
PREPARATION=[]


class FatalRegression(RuntimeError): pass


def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def decode(text):
    def bad(value): raise ValueError('nonfinite JSON: '+value)
    return json.loads(text,parse_constant=bad)
def read(path): return decode(path.read_text(encoding='utf-8'))
def atomic(path,data):
    path.parent.mkdir(parents=True,exist_ok=True);temporary=path.with_suffix(path.suffix+'.tmp')
    with temporary.open('wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
    os.replace(temporary,path)
def save(path,value): atomic(path,(json.dumps(value,indent=2,allow_nan=False)+'\n').encode())
def csv_read(path):
    with path.open(encoding='utf-8',newline='') as f:return list(csv.DictReader(f))
def csv_data(fields,rows):
    s=io.StringIO(newline='');w=csv.DictWriter(s,fields,lineterminator='\n');w.writeheader();w.writerows({k:r.get(k) for k in fields} for r in rows);return s.getvalue().encode()
def require(condition,message):
    if not condition: raise ValueError(message)
def now():return dt.datetime.now(dt.timezone.utc).isoformat()
def valid_int(x):return type(x) is int and x>=0


def selections():
    from prepare_benchmarks import read_canonical,canonical_bytes
    require(sha(ROOT/'data/catalog.csv')=='365c6f1e76efa7628276a1db2480451cab4fd9a8c6638af7f19f4564dd8f7f84','catalog fingerprint mismatch')
    require(TRAIN.read_bytes()==(ROOT/'results/initializer_campaign_v1/selection.csv').read_bytes(),'training selection bytes differ')
    require(hashlib.sha256(VALIDATION_IDS.encode()).hexdigest()=='303afdd7e0324ecc1fc1f768d81a9ddac435c286387674bc590cccceda389594','validation literal identity mismatch')
    catalog={r['instance_id']:r for r in csv_read(ROOT/'data/catalog.csv')}
    original=csv_read(TRAIN);train=[catalog[r['instance_id']] for r in original]
    require(len(train)==48 and all(all(catalog[r['instance_id']][k]==v for k,v in r.items()) for r in original),'training selection metadata mismatch')
    validation=[catalog[i] for i in VALIDATION_IDS.splitlines()]
    bb=[r for r in validation if int(r['n_jobs'])<=25]
    require(len(validation)==24 and len(bb)==21,'validation/BB counts differ')
    require({r['instance_id'] for r in validation}-{r['instance_id'] for r in bb}=={'Catanzaro__Tabela1__datC6','Catanzaro__Tabela4__datC9','Crama__Tabela4__s3n004'},'BB exclusions differ')
    for collection,split in ((train,'train'),(validation,'validation')):
        require(len({r['instance_id'] for r in collection})==len(collection) and len({r['canonical_sha256'] for r in collection})==len(collection),'duplicate selected identity')
        for r in collection:
            require(r['split']==split,'wrong selected split')
            instance=read_canonical((ROOT/r['normalized_path']).read_bytes())
            require(tuple(instance[:3])==tuple(int(r[k]) for k in ('n_jobs','n_tools','capacity')),'selected dimensions mismatch')
            require(hashlib.sha256(canonical_bytes(*instance)).hexdigest()==r['canonical_sha256'],'selected semantic hash mismatch')
    require(not {r['canonical_sha256'] for r in train}&{r['canonical_sha256'] for r in validation},'train/validation overlap')
    lock=ROOT/'data/source.lock.json'
    if lock.exists():require(read(lock)['commit']=='075705c5463c26a48a8f812153aad747fe15ce6b','source lock mismatch')
    return dict(screen=train,confirm=validation,bb=bb)


def selection_bytes(sets):
    fields=('instance_id','family','n_jobs','n_tools','capacity','split','canonical_sha256','normalized_path')
    return {'selection_train.csv':TRAIN.read_bytes(),'selection_validation.csv':csv_data(fields,sets['confirm']),'selection_bb.csv':csv_data(fields,sets['bb'])}


def checked(args):
    args=list(map(str,args));print('Preparation: '+subprocess.list2cmdline(args),flush=True)
    p=subprocess.run(args,cwd=ROOT,capture_output=True,text=True)
    PREPARATION.append(dict(command=args,exit_code=p.returncode,stdout=p.stdout,stderr=p.stderr))
    require(p.returncode==0,'Preparation failed: '+repr(args)+'\n'+p.stdout+p.stderr)


def prepare():
    require(sys.version_info>=(3,11),'Python 3.11+ required')
    checked(['cmake','-S','.','-B','build','-DCMAKE_BUILD_TYPE=Release'])
    checked(['cmake','--build','build','--config','Release','-j','4'])
    checked(['ctest','--test-dir','build','-C','Release','--output-on-failure'])
    checked([sys.executable,'-m','unittest','discover','-s','tests','-p','test_*.py'])


def binaries():
    result={}
    for name in ('ssp_initializer','ssp_solver'):
        for location in (f'build/Release/{name}.exe',f'build/{name}.exe',f'build/{name}'):
            if (ROOT/location).is_file():result[name]=ROOT/location;break
        require(name in result,'missing Release executable: '+name)
    return result


def historical_hashes():
    return {p.relative_to(ROOT).as_posix():sha(p) for folder in ('initializer_campaign_v1','initializer_experiment_A','branching_campaign_v1','graph_campaign_v2') for p in sorted((ROOT/'results'/folder).rglob('*')) if p.is_file()}


def manifest(sets,executables):
    paths=[ROOT/'CMakeLists.txt',ROOT/'README.md',ROOT/'CODEX_SSP_REMAINING_INITIALIZER_EXPERIMENTS_AND_BB.md',ROOT/'CODEX_SSP_EXPERIMENT_A_GRAPH_VS_MULTISTART_ABLATIONS.md']
    for folder in ('src','scripts','tests'):
        paths += [p for p in (ROOT/folder).rglob('*') if p.is_file() and p.suffix in ('.cpp','.hpp','.py','.ssp')]
    compiler=None
    for line in (ROOT/'build/CMakeCache.txt').read_text().splitlines():
        if line.startswith('CMAKE_CXX_COMPILER:FILEPATH='):compiler=line.split('=',1)[1]
    version=subprocess.run([compiler,'--version'],capture_output=True,text=True).stdout if compiler else 'unknown'
    git=subprocess.run(['git','rev-parse','HEAD'],cwd=ROOT,capture_output=True,text=True)
    identity=dict(campaign='initializer_research_v2',sources={p.relative_to(ROOT).as_posix():sha(p) for p in sorted(paths)},
                  binaries={k:dict(path=p.relative_to(ROOT).as_posix(),sha256=sha(p)) for k,p in executables.items()},
                  catalog_sha256=sha(ROOT/'data/catalog.csv'),source_lock=read(ROOT/'data/source.lock.json') if (ROOT/'data/source.lock.json').exists() else None,
                  selections={name:hashlib.sha256(data).hexdigest() for name,data in selection_bytes(sets).items()},
                  selected_files={r['normalized_path']:sha(ROOT/r['normalized_path']) for rr in sets.values() for r in rr},
                  historical_files=historical_hashes(),methods=list(METHODS),roles=list(ROLES),policies=list(POLICIES),
                  settings=dict(pop_limit=3000,frontier=256,evictions=3,new_completion_limit=40,completion_stride=100,depth_milestone=5,
                                widths=list(WS),depths=list(KS),initializer_watchdog=120,solver_watchdog=90,solver_time_s=30,node_limit=0,
                                generator_duplicate_limit=20000,diagnostic_completion_cap=10000),
                  winner_rule='speed <= 0.5 * mean astar_full incremental; rank (sum returned U, median incremental, ID)',
                  planned=dict(screen=2688,confirm=144,bb=252),compiler=version,compiler_path=compiler,build_type='Release',
                  os=platform.platform(),cpu=platform.processor() or os.environ.get('PROCESSOR_IDENTIFIER','unknown'),python=sys.version,
                  git_revision=git.stdout.strip() if git.returncode==0 else None)
    signature=hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()
    path=OUT/'manifest.json'
    if path.exists():
        m=read(path);require(m['identity']==identity and m['signature']==signature,'manifest provenance mismatch; campaign cannot mix builds or sources')
        if m.get('winner_lock_sha256'):require(sha(OUT/'winner_lock.json')==m['winner_lock_sha256'],'winner lock fingerprint mismatch')
        return m
    m=dict(identity=identity,signature=signature,created_utc=now(),preparation=PREPARATION,winner_lock_sha256=None)
    save(path,m)
    for name,data in selection_bytes(sets).items():
        p=OUT/name
        if p.exists():require(p.read_bytes()==data,'selection output mismatch')
        else:atomic(p,data)
    return m


def slots(stage,sets,mapping=None):
    if stage=='screen':return [(r,m,None,m) for r in sets['screen'] for m in METHODS]
    if stage=='confirm':return [(r,role,None,(mapping or {}).get(role,None if role.startswith('winner_') else role)) for r in sets['confirm'] for role in ROLES]
    return [(r,role,p,(mapping or {}).get(role,None if role.startswith('winner_') else role)) for r in sets['bb'] for role in ROLES for p in POLICIES]
def path_for(stage,row,role,policy=None):return OUT/'runs'/stage/(row['instance_id']+'__'+role+('__'+policy if policy else '')+'.json')
def wrapper(stage,row,role,policy=None):
    p=path_for(stage,row,role,policy);return read(p) if p.exists() else None


def validate_initializer(o,row,method,baseline=None,target=None):
    require(isinstance(o,dict) and o.get('status')=='COMPLETED' and o.get('instance')==row['normalized_path'] and o.get('method')==method,'initializer output identity')
    for key in ('baseline_U','returned_U'):require(valid_int(o.get(key)),'invalid U: '+key)
    emergency=o.get('used_emergency_fallback');require(type(emergency) is bool,'invalid fallback flag')
    for key in ('baseline_permutation','returned_permutation','method_raw_permutation','method_best_permutation'):
        v=o.get(key)
        if emergency and key.startswith('method_'):require(v is None,'no-candidate order must be null');continue
        require(isinstance(v,list) and all(type(j) is int for j in v) and sorted(v)==list(range(int(row['n_jobs']))),'invalid permutation '+key)
    for key in ('method_raw_U','method_refined_U'):
        require(o.get(key) is None if emergency else valid_int(o.get(key)),'invalid method U')
    if not emergency:require(o['method_refined_U']<=o['method_raw_U'],'refinement regression')
    chosen=not emergency and o['method_refined_U']<o['baseline_U']
    require(o['returned_U']==(o['method_refined_U'] if chosen else o['baseline_U']) and o['returned_permutation']==(o['method_best_permutation'] if chosen else o['baseline_permutation']),'fallback rule violated')
    for key in ('baseline_elapsed_ms','search_elapsed_ms','total_elapsed_ms','completion_elapsed_ms','candidate_generation_elapsed_ms','time_budget_overrun_ms'):
        require(type(o.get(key)) in (int,float) and math.isfinite(o[key]) and o[key]>=0,'invalid timer '+key)
    counters=('pops','expansions','popped_states','cutoff_pops','generated_successors','goal_states_found','completed_prefix_count',
              'maximum_frontier_size','cutoff_greedy_completions','anytime_greedy_completions','terminal_greedy_completions','multistart_completions',
              'reject_depth','reject_pop_quota','discard_width','discard_global_frontier','discard_pop_quota','dominated','prefix_cache_hits','interrupted_rollouts','aborted_prefixes')
    for key in counters:require(valid_int(o.get(key)),'invalid counter '+key)
    phases=('baseline','prefix','prefix_scoring','completion','goal','refinement','verification')
    for phase in phases:require(valid_int(o.get(phase+'_ktns_calls')),'invalid KTNS phase counter')
    require(o['total_ktns_calls']==sum(o[phase+'_ktns_calls'] for phase in phases),'KTNS phase total mismatch')
    require(o['verification_ktns_calls']==(1 if emergency else 3),'independent executable KTNS verification missing')
    require(o['completion_elapsed_ms']<=o['search_elapsed_ms'] and o['baseline_elapsed_ms']+o['search_elapsed_ms']<=o['total_elapsed_ms']+.01,'timer accounting')
    if baseline:require(o['baseline_U']==baseline['baseline_U'] and o['baseline_permutation']==baseline['baseline_permutation'],'baseline changed between methods')
    legacy=method in ('baseline','dijkstra_full','astar_full')
    if not legacy:
        prefixes=o['completion_prefixes'];orders=o['completion_orders'];sources=o['completion_sources']
        require(len(prefixes)==len(orders)==len(sources)==o['completed_prefix_count'],'completion trace lengths')
        require(len(set(map(tuple,prefixes)))==len(prefixes),'duplicate completed prefix')
        require(len(prefixes)<=(10000 if method.startswith('ms_corrected_') else 40),'completion limit')
        for p,order in zip(prefixes,orders):require(order[:len(p)]==p and sorted(order)==list(range(int(row['n_jobs']))),'rollout prefix/permutation')
        if not method.startswith('ms'):
            require(o['pops']<=3000 and o['pops']==o['expansions']+o['cutoff_pops']==sum(o['per_depth_pops']),'pop accounting')
            require(o['maximum_frontier_size']<=256,'global frontier cap')
            require(len(o['per_depth_pops'])==int(row['n_jobs'])+1,'depth histogram length')
            require(all(valid_int(x) for x in o['per_depth_pops']+o['per_depth_waiting_max']),'invalid depth counters')
            if o['width_limit']:
                require(max(o['per_depth_pops'])<=o['width_limit'] and max(o['per_depth_waiting_max'])<=o['width_limit'],'width quota')
            require(o['maximum_popped_depth']<=o['depth_limit'],'depth restriction')
            require(Counter(sources)==Counter({k:v for k,v in [('cutoff',o['cutoff_greedy_completions']),('anytime',o['anytime_greedy_completions']),('terminal',o['terminal_greedy_completions'])] if v}),'completion source counters')
            require(re.fullmatch('[0-9a-f]{16}',o['pop_digest']) is not None,'pop digest')
        if method.startswith('p_'):require(o['prefix_scoring_ktns_calls']>0,'missing prefix scores')
        if method=='ms40':require(o['multistart_completions']==40 or o['prefix_generator_exhausted'],'ms40 count')
    if target is not None:
        require(o['target_search_ms']==target,'wrong time target')
        require(math.isclose(o['time_budget_overrun_ms'],max(0,o['search_elapsed_ms']-target),abs_tol=1e-7),'time overrun mismatch')
        require(o['multistart_completions']>=1,'first candidate exception violated')


def historical_regression(o,row,method):
    legacy={'baseline':'baseline','dijkstra_full':'dijkstra','astar_full':'astar'}.get(method)
    if not legacy:return
    prior=read(ROOT/'results/initializer_campaign_v1/runs'/f"{row['instance_id']}__{legacy}.json")['output']
    keys=('baseline_U','method_raw_U','method_refined_U','returned_U','returned_permutation','method_best_source')
    diff={k:dict(expected=prior[k],actual=o.get(k)) for k in keys if prior[k]!=o.get(k)}
    if diff:raise FatalRegression('Historical mismatch '+row['instance_id']+' '+method+' '+json.dumps(diff))


def write_incumbent(row,role,o):
    p=OUT/'incumbents'/f"{row['instance_id']}__{role}.txt"
    data=(' '.join(map(str,o['returned_permutation']))+'\n').encode('ascii')
    if p.exists():require(p.read_bytes()==data,'incumbent file corruption')
    else:atomic(p,data)
    return dict(path=p.relative_to(ROOT).as_posix(),sha256=sha(p),role=role)


def run_initializer(stage,row,role,method,m,executables,baseline=None,reference=None):
    dependency=None;target=None
    if method.startswith('ms_corrected_time_'):
        dependency=method.rsplit('_',1)[1]+'_full'
        if reference:target=reference['search_elapsed_ms']
    launch=not dependency or reference is not None
    args=[str(executables['ssp_initializer']),'--instance',row['normalized_path'],'--method',method]
    if target is not None:args+=['--target-search-ms',repr(target)]
    identity=dict(stage=stage,instance=row,role=role,method=method,policy=None,signature=m['signature'],dependency_method=dependency,target_search_ms=target,
                  winner_lock_sha256=m.get('winner_lock_sha256') if stage!='screen' else None)
    path=path_for(stage,row,role)
    if path.exists():
        w=read(path);require(all(w.get(k)==v for k,v in identity.items()),'stale wrapper '+str(path))
        require(w['executed']==launch and w['command']==(args if launch else None),'wrapper command/launch mismatch')
        if w.get('fatal_regression'):raise FatalRegression(w['reason'])
        if w['status']=='VALID':
            require(w['exit_code']==0 and decode(w['stdout'])==w['output'],'corrupt initializer wrapper')
            validate_initializer(w['output'],row,method,baseline,target)
            if stage=='screen':historical_regression(w['output'],row,method)
            if stage=='confirm':require(w['incumbent']==write_incumbent(row,role,w['output']),'saved incumbent differs')
        else:require(w['status'] in STATES and w['status']!='NOT_RUN','invalid saved status')
        return w,True
    w=dict(**identity,status='RUN_ERROR',executed=launch,command=args if launch else None,exit_code=None,stdout='',stderr='',output=None,
           reason=None,wall_elapsed_ms=None,started_utc=now())
    if not launch:w.update(status='DEPENDENCY_ERROR',reason='Reference run did not complete successfully');save(path,w);return w,False
    start=time.perf_counter()
    try:
        p=subprocess.run(args,cwd=ROOT,capture_output=True,text=True,timeout=120)
        w.update(exit_code=p.returncode,stdout=p.stdout,stderr=p.stderr)
        require(p.returncode==0,'initializer exit '+str(p.returncode))
        o=decode(p.stdout);w['output']=o
        if stage=='screen':historical_regression(o,row,method)
        validate_initializer(o,row,method,baseline,target)
        w['status']='VALID'
        if stage=='confirm':w['incumbent']=write_incumbent(row,role,o)
    except FatalRegression as error:
        w.update(status='CORRECTNESS_ERROR',fatal_regression=True,reason=str(error),wall_elapsed_ms=(time.perf_counter()-start)*1000);save(path,w);raise
    except subprocess.TimeoutExpired as error:
        def text(v):return v.decode(errors='replace') if isinstance(v,bytes) else v or ''
        w.update(status='TIMEOUT',reason='120-second watchdog',stdout=text(error.stdout),stderr=text(error.stderr))
    except (ValueError,TypeError,KeyError) as error:w.update(status='CORRECTNESS_ERROR',reason=str(error))
    except OSError as error:w['reason']=str(error)
    w['wall_elapsed_ms']=(time.perf_counter()-start)*1000;save(path,w);return w,False


def winner_lock(sets,m):
    all_rows={method:[wrapper('screen',r,method) for r in sets['screen']] for method in METHODS}
    require(all(all_rows[method][i] is not None for method in METHODS for i in range(48)),'screen incomplete; cannot select finalists')
    require(all(w['status']=='VALID' for w in all_rows['astar_full']),'astar_full reference not valid on all 48')
    threshold=.5*stats.mean(w['output']['search_elapsed_ms'] for w in all_rows['astar_full'])
    groups={};mapping=dict(baseline='baseline',ms40='ms40',astar_full='astar_full')
    for group,prefix in [('dijkstra','d_'),('astar','a_'),('prefix','p_')]:
        candidates={}
        for method in METHODS:
            if not method.startswith(prefix):continue
            ww=all_rows[method]
            if not all(w['status']=='VALID' for w in ww):continue
            objectives=[w['output']['returned_U'] for w in ww];times=[w['output']['search_elapsed_ms'] for w in ww]
            candidates[method]=dict(objectives=objectives,incremental_ms=times,mean_incremental=stats.mean(times),rank=[sum(objectives),stats.median(times),method],speed_eligible=stats.mean(times)<=threshold)
        require(candidates,'zero fully valid candidates: '+group)
        speed={k:v for k,v in candidates.items() if v['speed_eligible']};ranked=sorted(speed or candidates,key=lambda k:candidates[k]['rank'])
        chosen=ranked[0];mapping['winner_'+group]=chosen
        groups[group]=dict(winner=chosen,status='SPEED_ELIGIBLE' if speed else 'NO_SPEED_ELIGIBLE_CANDIDATE',ranked_ids=ranked,candidates=candidates)
    lock=dict(signature=m['signature'],train_selection_sha256=m['identity']['selections']['selection_train.csv'],speed_threshold_ms=threshold,groups=groups,mapping=mapping)
    path=OUT/'winner_lock.json'
    if path.exists():require(read(path)==lock,'recomputed winner lock differs; refusing reselection')
    else:save(path,lock)
    fingerprint=sha(path)
    require(m.get('winner_lock_sha256') in (None,fingerprint),'manifest winner linkage differs')
    if not m.get('winner_lock_sha256'):m['winner_lock_sha256']=fingerprint;save(OUT/'manifest.json',m)
    return lock


def evaluate_order(row,order,executables,label):
    p=OUT/'incumbents'/(label+'.verification.txt');atomic(p,(' '.join(map(str,order))+'\n').encode())
    args=[str(executables['ssp_initializer']),'--instance',row['normalized_path'],'--evaluate-order-file',str(p)]
    result=subprocess.run(args,cwd=ROOT,capture_output=True,text=True,timeout=30)
    require(result.returncode==0,'independent KTNS validator failed '+result.stderr)
    o=decode(result.stdout);require(o['permutation']==order,'validator permutation differs')
    return dict(command=args,stdout=result.stdout,objective=o['objective'])


def validate_bb(o,row,role,policy,confirmation,code):
    require(o.get('instance')==row['normalized_path'] and o.get('policy')==policy,'B&B identity')
    require((code,o.get('status')) in ((0,'OPTIMAL'),(2,'TIME_LIMIT')),'unexpected B&B exit/status, including unlimited NODE_LIMIT anomaly')
    require(o.get('initial_order_loaded') is True and o['initial_objective']==confirmation['output']['returned_U'],'B&B initial objective mismatch')
    require(sorted(o['permutation'])==list(range(int(row['n_jobs']))) and all(type(j) is int for j in o['permutation']),'invalid B&B permutation')
    require(valid_int(o['objective']) and o['objective']<=o['initial_objective'],'invalid B&B objective')
    require(type(o['elapsed_ms']) in (float,int) and math.isfinite(o['elapsed_ms']) and o['elapsed_ms']>=0,'invalid B&B time')
    for k in ('search_nodes','search_leaves','bound_prunes','expert_probe_nodes','branch_decisions'):require(valid_int(o.get(k)),'invalid B&B counter')


def run_bb(row,role,policy,method,m,executables,confirmation):
    available=confirmation is not None and confirmation['status']=='VALID'
    identity=dict(stage='bb',instance=row,role=role,policy=policy,method=method,signature=m['signature'],winner_lock_sha256=m['winner_lock_sha256'],
                  incumbent=confirmation.get('incumbent') if available else None)
    args=[str(executables['ssp_solver']),'--instance',row['normalized_path'],'--policy',policy,'--time-limit-s','30','--node-limit','0']
    if available:
        inc=identity['incumbent'];require(sha(ROOT/inc['path'])==inc['sha256'],'B&B input incumbent corruption');args+=['--initial-order-file',inc['path']]
    path=path_for('bb',row,role,policy)
    if path.exists():
        w=read(path);require(all(w.get(k)==v for k,v in identity.items()),'stale B&B wrapper')
        require(w['executed']==available and w['command']==(args if available else None),'B&B saved launch mismatch')
        if w['status']=='VALID':
            require(decode(w['stdout'])==w['output'],'corrupt B&B stdout');validate_bb(w['output'],row,role,policy,confirmation,w['exit_code'])
            require(w['objective_verification']['objective']==w['output']['objective'],'B&B saved objective verification mismatch')
        return w,True
    w=dict(**identity,status='RUN_ERROR',executed=available,command=args if available else None,exit_code=None,stdout='',stderr='',output=None,reason=None,wall_elapsed_ms=None,started_utc=now())
    if not available:w.update(status='DEPENDENCY_ERROR',reason='Validation initializer did not complete successfully');save(path,w);return w,False
    start=time.perf_counter()
    try:
        result=subprocess.run(args,cwd=ROOT,capture_output=True,text=True,timeout=90)
        w.update(exit_code=result.returncode,stdout=result.stdout,stderr=result.stderr,wall_elapsed_ms=(time.perf_counter()-start)*1000)
        o=decode(result.stdout);w['output']=o;validate_bb(o,row,role,policy,confirmation,result.returncode)
        if o['status']=='OPTIMAL':
            for other_role in ROLES:
                for other_policy in POLICIES:
                    previous=wrapper('bb',row,other_role,other_policy)
                    if previous and previous['status']=='VALID' and previous['output']['status']=='OPTIMAL':
                        require(previous['output']['objective']==o['objective'],'contradictory OPTIMAL objective for '+row['instance_id'])
        w['objective_verification']=evaluate_order(row,o['permutation'],executables,row['instance_id']+'__'+role+'__'+policy)
        require(w['objective_verification']['objective']==o['objective'],'B&B independent KTNS mismatch')
        w.update(status='VALID',initializer_total_ms=confirmation['output']['total_elapsed_ms'],combined_elapsed_ms=confirmation['output']['total_elapsed_ms']+o['elapsed_ms'],
                 initializer_wall_ms=confirmation['wall_elapsed_ms'],combined_wall_ms=confirmation['wall_elapsed_ms']+w['wall_elapsed_ms'])
    except subprocess.TimeoutExpired as error:
        def text(v):return v.decode(errors='replace') if isinstance(v,bytes) else v or ''
        w.update(status='TIMEOUT',reason='90-second external watchdog',stdout=text(error.stdout),stderr=text(error.stderr))
    except (ValueError,KeyError,TypeError) as error:w.update(status='CORRECTNESS_ERROR',reason=str(error))
    except OSError as error:w['reason']=str(error)
    if w['wall_elapsed_ms'] is None:w['wall_elapsed_ms']=(time.perf_counter()-start)*1000
    save(path,w);return w,False


def flattened(stage,sets,mapping=None):
    rows=[]
    for r,role,policy,method in slots(stage,sets,mapping):
        w=wrapper(stage,r,role,policy)
        row=dict(instance_id=r['instance_id'],family=r['family'],n_jobs=r['n_jobs'],n_tools=r['n_tools'],capacity=r['capacity'],role=role,method=method,policy=policy,status='NOT_RUN',executed=False)
        row.update({key:None for key in ('baseline_U','method_raw_U','method_refined_U','returned_U','baseline_elapsed_ms','search_elapsed_ms','total_elapsed_ms',
                                         'pops','expansions','cutoff_pops','goal_states_found','completed_prefix_count','method_best_source',
                                         'objective','search_nodes','search_leaves','bound_prunes','expert_probe_nodes','branch_decisions','elapsed_ms','initial_objective')})
        if w:
            if w['status']=='VALID':
                for key,value in w['output'].items():row[key]=json.dumps(value) if isinstance(value,(list,dict)) else value
            row.update({k:w.get(k) for k in ('status','executed','reason','wall_elapsed_ms','exit_code','initializer_total_ms','combined_elapsed_ms')})
            row['raw_json']=path_for(stage,r,role,policy).relative_to(OUT).as_posix()
        rows.append(row)
    return rows


def export_csvs(sets,mapping=None):
    for stage in ('screen','confirm','bb'):
        rows=flattened(stage,sets,mapping);fields=list(dict.fromkeys(k for row in rows for k in row));atomic(OUT/(stage+'.csv'),csv_data(fields,rows))


def verification(sets,m):
    evidence=[];incumbents={};optimal={};contradictions=[];counts={}
    for stage in ('screen','confirm','bb'):
        c=Counter()
        for r,role,p,method in slots(stage,sets):
            w=wrapper(stage,r,role,p);c[w['status'] if w else 'NOT_RUN']+=1
            if w and stage=='bb' and w['status']=='CORRECTNESS_ERROR' and 'contradictory OPTIMAL' in (w.get('reason') or ''):contradictions.append(w)
            if not w or w['status']!='VALID':continue
            if stage=='screen' and role in ('baseline','dijkstra_full','astar_full'):
                historical_regression(w['output'],r,role);evidence.append(dict(instance_id=r['instance_id'],method=role,returned_U=w['output']['returned_U']))
            if stage=='confirm':
                inc=w['incumbent'];require(sha(ROOT/inc['path'])==inc['sha256'],'incumbent changed');incumbents[inc['path']]=inc['sha256']
            if stage=='bb' and w['output']['status']=='OPTIMAL':
                old=optimal.setdefault(r['instance_id'],w['output']['objective'])
                if old!=w['output']['objective']:contradictions.append(w)
        counts[stage]={state:c[state] for state in STATES}
    require(historical_hashes()==m['identity']['historical_files'],'protected historical files changed')
    require(all(sha(ROOT/p)==v for p,v in m['identity']['sources'].items()),'source changed during campaign')
    require(all(sha(ROOT/b['path'])==b['sha256'] for b in m['identity']['binaries'].values()),'binary changed during campaign')
    require(all(sha(ROOT/p)==v for p,v in m['identity']['selected_files'].items()),'selected input changed during campaign')
    result=dict(planned=m['identity']['planned'],counts=counts,historical_regression_passed=len(evidence),historical_evidence=evidence,
                selected_input_hashes_verified=True,split_and_disjointness_verified=True,incumbents=incumbents,
                optimal_objectives=optimal,contradictory_optimal_results=contradictions,
                winner_mapping=read(OUT/'winner_lock.json')['mapping'] if (OUT/'winner_lock.json').exists() else None,
                sources_binaries_history_unchanged=True)
    save(OUT/'verification.json',result);return result


def screen(sets,m,executables):
    for r in sets['screen']:
        outputs={};base=None
        for method in METHODS:
            ref=outputs.get(method.rsplit('_',1)[1]+'_full') if method.startswith('ms_corrected_') else None
            w,saved=run_initializer('screen',r,method,method,m,executables,base,ref)
            if w['status']=='VALID':outputs[method]=w['output'];base=base or w['output']
            print(f"screen {r['instance_id']} {method}: {w['status']}"+(' (saved)' if saved else ''),flush=True)
        export_csvs(sets)


def confirm(sets,m,executables,lock):
    for r in sets['confirm']:
        base=None
        for role in ROLES:
            w,saved=run_initializer('confirm',r,role,lock['mapping'][role],m,executables,base)
            if w['status']=='VALID':base=base or w['output']
            print(f"confirm {r['instance_id']} {role}: {w['status']}"+(' (saved)' if saved else ''),flush=True)
        export_csvs(sets,lock['mapping'])


def bb(sets,m,executables,lock):
    for r in sets['bb']:
        for role in ROLES:
            for policy in POLICIES:
                w,saved=run_bb(r,role,policy,lock['mapping'][role],m,executables,wrapper('confirm',r,role))
                print(f"bb {r['instance_id']} {role} {policy}: {w['status']}"+('/'+w['output']['status'] if w['status']=='VALID' else '')+(' (saved)' if saved else ''),flush=True)
        export_csvs(sets,lock['mapping'])


def reports(sets,m,blocker=None):
    mapping=read(OUT/'winner_lock.json')['mapping'] if (OUT/'winner_lock.json').exists() else None
    export_csvs(sets,mapping);v=verification(sets,m)
    from initializer_research_v2_report import write_report
    write_report(OUT,sets,m,v,blocker)
    return v


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',nargs='?',default='all',choices=('all','screen','confirm','bb','report','status'))
    args=parser.parse_args();sets=selections()
    if args.command in ('all','screen') and not (OUT/'manifest.json').exists():prepare()
    executables=binaries();m=manifest(sets,executables)
    if args.command=='status':print(json.dumps(verification(sets,m)['counts'],indent=2));return 0
    if args.command=='report':reports(sets,m);return 0
    try:
        if args.command in ('all','screen'):screen(sets,m,executables)
        lock=winner_lock(sets,m)
        if args.command in ('all','confirm'):confirm(sets,m,executables,lock)
        if args.command in ('all','bb'):bb(sets,m,executables,lock)
        v=reports(sets,m);print(json.dumps(v['counts'],indent=2),flush=True)
    except Exception as error:
        reports(sets,m,str(error));raise
    return 0


if __name__=='__main__':
    try:sys.exit(main())
    except (OSError,ValueError,RuntimeError,KeyError) as error:print('ERROR: '+str(error),file=sys.stderr);sys.exit(1)
