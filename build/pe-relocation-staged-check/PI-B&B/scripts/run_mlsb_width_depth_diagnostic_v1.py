"""Fixed eight-capture, 200-width, 80-depth MLSB discrimination diagnostic."""
from __future__ import annotations
import argparse,csv,hashlib,json,math,os,platform,statistics,subprocess,sys,tempfile,time
from pathlib import Path
import run_mlsb_scoring_disagreement_v1 as prior
import run_mlsb_gap_scoring_v1 as base
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'results/mlsb_width_depth_diagnostic_v1'
PREV=ROOT/'results/mlsb_scoring_disagreement_v1'
BUCKETS=('ALL_EQUAL','BEST_TIE_ONLY','UNIQUE_BEST')
WIDTH_TARGET=(15,5,5)
DEPTH_TARGET=(6,2,2)
MAX_MISSES=25000000
def sha(p):return base.sha(p)
def read(p):return base.read(p)
def need(c,m):base.require(c,m)
def now():return base.now()
def atomic(p,b):
    for k in range(8):
        try:base.atomic(p,b);return
        except PermissionError:
            if k==7:raise
            time.sleep(0.08*(k+1))
def save(p,o):atomic(p,(json.dumps(o,indent=2,allow_nan=False,sort_keys=True)+'\n').encode())
def lines(p):return [base.decode(x) for x in p.read_text(encoding='utf-8').splitlines() if x.strip()] if p.exists() else []
def jsonl_bytes(v):return (''.join(json.dumps(x,separators=(',',':'),allow_nan=False,sort_keys=True)+'\n' for x in v)).encode()
def csv_save(name,rows):
    need(rows,'Empty CSV '+name)
    atomic(OUT/name,base.csv_bytes(list(rows[0]),rows))
def original():
    audit=read(OUT/'input_audit.json');base.verify_hashes(audit['protected_files'])
    m=read(PREV/'manifest.json');v=read(PREV/'verification.json')
    need(sha(PREV/'manifest.json')==audit['prior_manifest_sha256'] and sha(PREV/'verification.json')==audit['prior_verification_sha256'],'Prior lock changed')
    need(v['complete'] and v['state']['valid']==8 and v['total_scored_decisions']==19607 and v['totals']['all_agree']==19326,'Prior control totals changed')
    base.verify_hashes({p:h for p,h in audit['baseline_sources'].items() if p not in audit['authorized_instrumentation_sources'] and (ROOT/p).exists()})
    state,wrappers=prior.status_data(m);need(state['valid']==8 and state['errors']==0,'Prior wrapper validation failed')
    need([p['instance']['instance_id'] for p in m['plan']]==[p['instance']['instance_id'] for p in audit['plan']],'Prior fixed plan changed')
    for p,w in zip(m['plan'],wrappers,strict=True):
        ident=p['instance']['instance_id'];need(sha(PREV/'runs'/(ident+'.json'))==audit['control_wrapper_hashes'][ident],'Control wrapper changed')
        need((p['node_limit'],p['time_limit_s'],p['watchdog_s'])==(audit['plan'][p['seq']-1]['node_limit'],90,150),'Original settings mismatch')
        need(sha(ROOT/p['instance']['incumbent']['path'])==p['instance']['incumbent']['sha256'],'Incumbent changed')
    return m,wrappers,audit
def codehashes():
    paths=[ROOT/'CMakeLists.txt',ROOT/'CODEX_SSP_MLSB_WIDTH_DEPTH_DISCRIMINATION_V1.md']
    paths += [p for d in ('src','scripts','tests') for p in (ROOT/d).rglob('*') if p.is_file() and p.suffix in ('.cpp','.hpp','.py','.ssp')]
    return {p.relative_to(ROOT).as_posix():sha(p) for p in sorted(paths)}
def binary(name):return base.describe(base.executable(name))
def prepared():
    m=read(OUT/'manifest.json');d=dict(m);h=d.pop('fingerprint');need(base.digest(d)==h,'Manifest fingerprint')
    base.verify_hashes(m['sources']);base.verify_hashes(m['reference_hashes'])
    for b in m['binaries'].values():need(sha(ROOT/b['path'])==b['sha256'],'Binary changed')
    original();return m
def checked(cmd):
    print('Check:',subprocess.list2cmdline(list(map(str,cmd))),flush=True)
    p=subprocess.run(list(map(str,cmd)),cwd=ROOT,capture_output=True,text=True)
    print(p.stdout+p.stderr,flush=True);need(p.returncode==0,'Build/test failure '+str(cmd))
    return dict(argv=list(map(str,cmd)),exit_code=p.returncode,stdout=p.stdout,stderr=p.stderr)
def prepare():
    old,wrappers,audit=original()
    if (OUT/'manifest.json').exists():prepared();print('Preparation already verified.');return
    tests=[checked(x) for x in (["cmake","-S",".","-B","build","-DCMAKE_BUILD_TYPE=Release"],["cmake","--build","build","--config","Release","-j","4"],["ctest","--test-dir","build","-C","Release","--output-on-failure","--verbose"],[sys.executable,"-m","unittest","discover","-s","tests","-p","test_mlsb_width_depth.py","-v"])]
    base.verify_hashes(audit['protected_files'])
    save(OUT/'preparation_verification.json',dict(schema_version=1,passed=True,tests=tests,benchmark_runs=0,verified_control_wrappers=8,prepared_utc=now()))
    refs={name:sha(ROOT/name) for name in ('data/catalog.csv','results/initializer_research_v2/selection_bb.csv','results/mlsb_gap_scoring_v1/manifest.json','results/mlsb_gap_scoring_v1/verification.json','results/mlsb_scoring_disagreement_v1/manifest.json','results/mlsb_scoring_disagreement_v1/verification.json','results/mlsb_scoring_disagreement_v1/REPORT.md','results/mlsb_width_depth_diagnostic_v1/input_audit.json')}
    manifest=dict(schema_version=1,plan=old['plan'],sources=codehashes(),binaries={x:binary(x) for x in ('ssp_solver','ssp_gap_verify','ssp_lookahead_probe')},reference_hashes=refs,environment=base.environment(),prepared_utc=now(),settings=dict(capture_time_s=90,capture_watchdog_s=150,width_per_instance=25,depth_per_instance=10,width_budget_per_state=50000,depth_budget_per_state=200000,arm_time_s=45,probe_watchdog_s=2100,global_miss_cap=MAX_MISSES),preparation_verification_sha256=sha(OUT/'preparation_verification.json'))
    manifest['fingerprint']=base.digest(manifest);save(OUT/'manifest.json',manifest)
    for d in ('capture','probes'):(OUT/d).mkdir(exist_ok=True)
    (OUT/'BLOCKER.md').unlink(missing_ok=True)
    print('PREPARED; no capture/probe benchmark process launched.')
def capture_command(m,p,tmp):
    i=p['instance'];return [str(ROOT/m['binaries']['ssp_solver']['path']),'--instance',i['normalized_path'],'--policy','mlsb','--time-limit-s','90','--node-limit',str(p['node_limit']),'--initial-order-file',i['incumbent']['path'],'--capture-mlsb-states',tmp.relative_to(ROOT).as_posix()]
def capture_paths(p):
    ident=p['instance']['instance_id'];return OUT/'capture'/(ident+'.jsonl'),OUT/'capture'/(ident+'.wrapper.json')
def check_capture(m,p,w):
    path,_=capture_paths(p);old=p['reference'] if 'reference' in p else None
    need(w['manifest_fingerprint']==m['fingerprint'] and w['instance_id']==p['instance']['instance_id'],'Capture fingerprint')
    need(w['capture_sha256']==sha(path),'Capture file SHA')
    need(w['output']==base.decode(w['stdout']),'Capture stdout JSON')
    o=w['output'];control=prior_slot(p['instance']['instance_id'])['output']
    for k in ('status','objective','permutation','initial_objective','search_nodes','search_leaves','bound_prunes','branch_decisions','expert_probe_nodes'):
        need(o[k]==control[k],'Capture DFS invariant '+p['instance']['instance_id']+' '+k)
    need((w['exit_code'],o['status']) in ((0,'OPTIMAL'),(2,'TIME_LIMIT'),(3,'NODE_LIMIT')),'Capture status/exit')
    need(o['mlsb_state_capture']['eligible_state_count']==len(lines(path)),'Capture line count')
    ordinal=0
    for r in lines(path):
        need(r['schema_version']==1 and r['instance_id']==p['instance']['instance_id'] and r['decision_ordinal']>ordinal,'Capture ordinal/instance');ordinal=r['decision_ordinal']
        prefix=r['prefix'];remaining=r['remaining'];need(len(remaining)>=5 and len(prefix)==r['depth'] and r['incumbent_U']>r['parent_LB'],'Capture eligibility')
        base.permutation(sorted(prefix+remaining),int(p['instance']['n_jobs']))
        need(remaining==sorted(remaining) and len(r['tsb_top5_ids'])==len(r['tsb_top5_scores'])==5 and len(r['top3_records'])==3,'Capture ranking shape')
        need(r['tsb_top5_ids'][:3]==[x['id'] for x in r['top3_records']],'Capture top-three order')
        need(all(r['top3_records'][k]['TSB']==r['tsb_top5_scores'][k] for k in range(3)),'Capture first-three TSB roundtrip')
        from decimal import Decimal
        keys=[(x['N2'],x['L1'],x['N1'],Decimal(x['TSB']),x['id']) for x in r['top3_records']]
        need(r['original_chosen_job']==r['top3_records'][min(range(3),key=lambda k:keys[k])]['id'],'Capture original choice')
def prior_slot(ident):
    return read(PREV/'runs'/(ident+'.json'))
def capture():
    m=prepared()
    for p in m['plan']:
        path,wrapper=capture_paths(p);ident=p['instance']['instance_id']
        if wrapper.exists():check_capture(m,p,read(wrapper));continue
        need(not path.exists(),'Unpaired capture exists '+ident)
        tmp=path.with_suffix('.jsonl.tmp');tmp.unlink(missing_ok=True)
        argv=capture_command(m,p,tmp);start=time.perf_counter();result=subprocess.run(argv,cwd=ROOT,capture_output=True,text=True,timeout=150)
        need(result.returncode in (0,3),'Capture process failed '+ident+': '+result.stdout+result.stderr)
        output=base.decode(result.stdout)
        w=dict(schema_version=1,manifest_fingerprint=m['fingerprint'],instance_id=ident,argv=argv,cwd=str(ROOT),exit_code=result.returncode,stdout=result.stdout,stderr=result.stderr,output=output,external_wall_ms=(time.perf_counter()-start)*1000,capture_sha256=sha(tmp),eligible_state_count=len(lines(tmp)),status='VALID',solver_binary_sha256=m['binaries']['ssp_solver']['sha256'],incumbent_sha256=p['instance']['incumbent']['sha256'])
        # Verify against frozen control and the temporary data before commit.
        path.parent.mkdir(exist_ok=True);os.replace(tmp,path)
        try:check_capture(m,p,w)
        except Exception:
            os.replace(path,tmp);raise
        save(wrapper,w);print('Captured',ident,w['eligible_state_count'],'states',flush=True)
    print('Eight capture traversals authenticated.')
def rank_key(r):
    prefix=json.dumps(r['prefix'],separators=(',',':'))
    tag='MLSB-WD-v1|'+r['instance_id']+'|'+prefix+'|'+str(r['incumbent_U'])
    state_id=hashlib.sha256(tag.encode()).hexdigest()
    return state_id,(0 if 3<=r['depth']<=8 else 1,state_id,r['decision_ordinal'])
def category(r):
    scores=[x['N2'] for x in r['top3_records']]
    return 'ALL_EQUAL' if len(set(scores))==1 else 'BEST_TIE_ONLY' if scores.count(min(scores))>=2 else 'UNIQUE_BEST'
def choose(records,targets,total):
    by={k:sorted((r for r in records if r['category']==k),key=lambda r:r['selection_rank']) for k in BUCKETS}
    selected=[r for bucket,q in zip(BUCKETS,targets) for r in by[bucket][:q]]
    if len(selected)<total:
        ids={r['state_id'] for r in selected}
        selected+=sorted((r for r in records if r['state_id'] not in ids),key=lambda r:r['selection_rank'])[:total-len(selected)]
    return sorted(selected,key=lambda r:r['state_id']),{k:max(0,q-len(by[k])) for k,q in zip(BUCKETS,targets)}
def selection_rows():
    out=[]
    for p in read(OUT/'manifest.json')['plan']:
        path,wrapper=capture_paths(p);need(wrapper.exists(),'Missing capture '+p['instance']['instance_id'])
        r=read(wrapper);check_capture(read(OUT/'manifest.json'),p,r)
        seen={}
        for record in lines(path):
            key=(tuple(record['prefix']),record['incumbent_U'],record['parent_LB'])
            if key not in seen:seen[key]=record
        entries=[]
        for record in seen.values():
            state_id,rank=rank_key(record)
            entry=dict(record,state_id=state_id,selection_rank=rank,category=category(record),source_checksum=r['capture_sha256'])
            entries.append(entry)
        out.append((p,entries,len(lines(path))))
    return out
def sample():
    m=prepared();need(all(capture_paths(p)[1].exists() for p in m['plan']),'Capture incomplete')
    if (OUT/'selection_manifest.json').exists():validate_selection(m);print('Frozen sample verified.');return
    selected=[];depth=[];strata=[]
    for p,pool,captured in selection_rows():
        width,short=choose(pool,WIDTH_TARGET,25)
        subset,short_depth=choose(width,DEPTH_TARGET,10)
        chosen_depth={x['state_id'] for x in subset}
        for r in width:
            r['depth_selected']=r['state_id'] in chosen_depth
            selected.append(r)
        depth.extend(subset)
        strata.append(dict(instance_id=p['instance']['instance_id'],captured=captured,unique_eligible=len(pool),width_selected=len(width),depth_selected=len(subset),width_shortages=short,depth_shortages=short_depth))
    need(len({r['state_id'] for r in selected})==len(selected),'Duplicate state_id')
    rows=[dict(instance_id=r['instance_id'],state_id=r['state_id'],category=r['category'],depth=r['depth'],decision_ordinal=r['decision_ordinal'],incumbent_U=r['incumbent_U'],parent_LB=r['parent_LB'],prefix_json=json.dumps(r['prefix'],separators=(',',':')),depth_selected=r['depth_selected'],source_checksum=r['source_checksum']) for r in selected]
    csv_save('selection_width.csv',rows);atomic(OUT/'selection_width.jsonl',jsonl_bytes(selected));csv_save('selection_depth.csv',[x for x in rows if x['depth_selected']])
    sm=dict(schema_version=1,width_selected=len(selected),depth_selected=len(depth),selection_partial=len(selected)!=200 or len(depth)!=80,strata=strata,source_capture_sha256={p['instance']['instance_id']:sha(capture_paths(p)[0]) for p in m['plan']},selection_sha256={name:sha(OUT/name) for name in ('selection_width.csv','selection_width.jsonl','selection_depth.csv')},manifest_fingerprint=m['fingerprint'])
    save(OUT/'selection_manifest.json',sm);validate_selection(m)
    print('Frozen selection:',len(selected),'width;',len(depth),'depth')
def validate_selection(m):
    sm=read(OUT/'selection_manifest.json');need(sm['manifest_fingerprint']==m['fingerprint'],'Selection manifest mismatch')
    for name,h in sm['selection_sha256'].items():need(sha(OUT/name)==h,'Frozen selection changed '+name)
    for ident,h in sm['source_capture_sha256'].items():need(sha(OUT/'capture'/(ident+'.jsonl'))==h,'Capture changed')
    selected=lines(OUT/'selection_width.jsonl')
    need(len(selected)==sm['width_selected']==len(base.csv_read(OUT/'selection_width.csv')),'Width selection count')
    need(sum(r['depth_selected'] for r in selected)==sm['depth_selected']==len(base.csv_read(OUT/'selection_depth.csv')),'Depth selection count')
    need(len({r['state_id'] for r in selected})==len(selected),'Duplicate selection')
    originals={p['instance']['instance_id']:{r['state_id']:r for r in pool} for p,pool,captured in selection_rows()}
    for p in m['plan']:
        ident=p['instance']['instance_id'];pool=list(originals[ident].values());width,short=choose(pool,WIDTH_TARGET,25);subset,ds=choose(width,DEPTH_TARGET,10)
        actual=[r for r in selected if r['instance_id']==ident]
        need({r['state_id'] for r in actual}=={r['state_id'] for r in width},'Selection rank/quotas mismatch')
        need({r['state_id'] for r in actual if r['depth_selected']}=={r['state_id'] for r in subset},'Depth subset mismatch')
    return selected
def probe_command(m,p,states_file,output,remaining):
    return [str(ROOT/m['binaries']['ssp_lookahead_probe']['path']),'--instance',p['instance']['normalized_path'],'--states-jsonl',states_file.relative_to(ROOT).as_posix(),'--output-jsonl',output.relative_to(ROOT).as_posix(),'--width-budget-per-state','50000','--depth-budget-per-state','200000','--state-time-limit-s','45','--global-misses-remaining',str(remaining)]
def probe():
    m=prepared();selected=validate_selection(m)
    cumulative=0
    for p in m['plan']:
        ident=p['instance']['instance_id'];source=sorted((r for r in selected if r['instance_id']==ident),key=lambda r:r['state_id']);target=OUT/'probes'/(ident+'.jsonl')
        saved=lines(target);need([r['state_id'] for r in saved]==[r['state_id'] for r in source[:len(saved)]],'Probe resume order/identity')
        for r,s in zip(saved,source,strict=False):validate_probe_row(r,s)
        cumulative+=sum(r['new_misses'] for r in saved)
        need(cumulative<=MAX_MISSES,'Global miss budget overspent')
        if len(saved)==len(source):continue
        pending=source[len(saved):];state_file=OUT/'probes'/(ident+'.pending.jsonl');atomic(state_file,jsonl_bytes(pending));start=time.perf_counter()
        argv=probe_command(m,p,state_file,target,MAX_MISSES-cumulative)
        try:proc=subprocess.run(argv,cwd=ROOT,capture_output=True,text=True,timeout=2100)
        except subprocess.TimeoutExpired as e:
            completed=lines(target);need(len(completed)>=len(saved),'Probe watchdog lost committed lines')
            for r,s in zip(completed,source):validate_probe_row(r,s)
            missing=source[len(completed)];failed=dict(schema_version=1,state_id=missing['state_id'],capture_state_id=missing['state_id'],instance_id=ident,status='FAILED',error='External 35-minute watchdog; in-flight cost unknown; campaign stopped',new_misses=0)
            with target.open('a',encoding='utf-8') as f:f.write(json.dumps(failed,sort_keys=True)+'\n')
            save(OUT/'BLOCKER.json',dict(instance_id=ident,reason=failed['error'],argv=argv));raise
        elapsed=(time.perf_counter()-start)*1000
        completed=lines(target);need(proc.returncode==0,'Probe process failed: '+proc.stderr)
        need(len(completed)==len(source),'Probe batch incomplete')
        for r,s in zip(completed,source):validate_probe_row(r,s)
        spent=sum(r['new_misses'] for r in completed[len(saved):]);need(spent<=MAX_MISSES-cumulative,'Global miss allowance exceeded')
        cumulative+=spent
        save(OUT/'probes'/(ident+'.wrapper.json'),dict(schema_version=1,argv=argv,exit_code=proc.returncode,stdout=proc.stdout,stderr=proc.stderr,external_wall_ms=elapsed,previous_rows=len(saved),new_rows=len(completed)-len(saved),global_misses_before=MAX_MISSES-(cumulative-spent),global_misses_after=MAX_MISSES-cumulative,output_sha256=sha(target),manifest_fingerprint=m['fingerprint']))
        state_file.unlink(missing_ok=True);print('Probed',ident,len(completed),'states; global misses',cumulative,flush=True)
    print('All selected probe states processed; global misses',cumulative)
def validate_probe_row(row,state):
    need(row['schema_version']==1 and row['state_id']==state['state_id'] and row['capture_state_id']==state['state_id'] and row['source_checksum']==state['source_checksum'],'Probe state/source fingerprint')
    need(row['instance_id']==state['instance_id'] and row['original_U']==state['incumbent_U'] and row['LB']==state['parent_LB'],'Probe original state')
    arms=row['arms'];need(arms['D2W3']['status']=='COMPLETE' or arms['D2W3']['status']=='NOT_RUN_GLOBAL_BUDGET','Mandatory baseline status')
    need(arms['D3W3']['status']!='COMPLETE' or state['depth_selected'],'Depth state outside frozen subset')
    need(row['new_misses']==arms['D2W3']['misses']+arms['D2W5']['incremental_misses']+arms['D3W3']['incremental_misses'],'Probe miss accounting')
    for name in ('D2W3','D2W5','D3W3'):
        a=arms[name];need(a['requests']==a['hits']+a['misses'],'Probe request/hit/miss identity')
        if a['status']=='COMPLETE':
            cs=a['candidates'];need(len(cs)==(5 if name=='D2W5' else 3),'Complete candidate count')
            keys=selector_keys(cs,name=='D3W3')
            for selector,k in keys.items():
                sel=a['selectors'][selector];winner=min(range(len(cs)),key=lambda j:k[j])
                need(sel['selected_job']==cs[winner]['job_id'] and sel['tsb_rank']==winner+1,'Probe selector algebra')
                primary=[x[0] for x in k];need(sel['primary_min']==min(primary) and sel['best_tie_count']==primary.count(min(primary)) and sel['distinct_primary_values']==len(set(primary)),'Probe primary score/tie algebra')
        else:need(a['candidates'] is None and a['selectors'] is None,'Incomplete arm contains score')
def selector_keys(cs,depth):
    from decimal import Decimal
    r={}
    for selector in (('count3','quad3') if depth else ('count2','quad2')):
        keys=[]
        for c in cs:
            tail=(Decimal(c['TSB']),c['job_id']);
            if selector=='count2':key=(c['N2'],c['L1'],c['N1'])+tail
            elif selector=='quad2':key=(c['L2'],c['L1'],c['N2'],c['N1'])+tail
            elif selector=='count3':key=(c['N3'],c['L3'],c['N2'],c['L1'],c['N1'])+tail
            else:key=(c['L3sq'],c['L3'],c['N3'],c['L2'],c['L1'],c['N2'],c['N1'])+tail
            keys.append(key)
        r[selector]=keys
    return r
def status():
    if not (OUT/'manifest.json').exists():print('NOT_PREPARED');return
    m=prepared();print('PREPARED',len(list((OUT/'capture').glob('*.wrapper.json'))),'/8 captures')
    sm=OUT/'selection_manifest.json'
    if sm.exists():print('SELECTION',read(sm)['width_selected'],'width',read(sm)['depth_selected'],'depth')
    for p in m['plan']:
        path=OUT/'probes'/(p['instance']['instance_id']+'.jsonl');print(p['instance']['instance_id'],len(lines(path)),'probe rows')
def pct(n,d):return 100*n/d if d else None
def value(v):
    if v is None:return 'N/A'
    if isinstance(v,float):return f'{v:.2f}'
    return str(v).replace('|','\\|').replace('\n',' ')
def table(rows,fields=None):
    if not rows:return 'No eligible rows.\n'
    fields=list(rows[0]) if fields is None else fields
    return '| '+' | '.join(fields)+' |\n| '+' | '.join('---' for _ in fields)+' |\n'+'\n'.join('| '+' | '.join(value(r.get(k)) for k in fields)+' |' for r in rows)+'\n'
def quantile90(v):return sorted(v)[math.ceil(.9*len(v))-1] if v else None
def summarize(rows,name):
    arms=[r['arms'][name] for r in rows];complete=[a for a in arms if a['status']=='COMPLETE']
    times=[a['elapsed_ms'] for a in complete]
    return dict(arm=name,selected=len(rows),completed=len(complete),censored=len(rows)-len(complete),incomplete_budget=sum(a['status']=='INCOMPLETE_BUDGET' for a in arms),incomplete_time=sum(a['status']=='INCOMPLETE_TIME' for a in arms),not_run_global=sum(a['status']=='NOT_RUN_GLOBAL_BUDGET' for a in arms),not_selected=sum(a['status']=='NOT_SELECTED' for a in arms),full_misses=sum(a['misses'] for a in arms),incremental_misses=sum(a['incremental_misses'] for a in arms),median_full_misses=statistics.median([a['misses'] for a in complete]) if complete else None,p90_full_misses=quantile90([a['misses'] for a in complete]),max_full_misses=max([a['misses'] for a in complete],default=None),median_incremental_misses=statistics.median([a['incremental_misses'] for a in complete]) if complete else None,p90_incremental_misses=quantile90([a['incremental_misses'] for a in complete]),max_incremental_misses=max([a['incremental_misses'] for a in complete],default=None),median_elapsed_ms=statistics.median(times) if times else None,p90_elapsed_ms=quantile90(times),max_elapsed_ms=max(times,default=None))
def generate_report():
    m=prepared();selected=validate_selection(m);byid={r['state_id']:r for r in selected};rows=[]
    audit=read(OUT/'input_audit.json')
    save(OUT/'reference_lock.json',dict(schema_version=1,prior_manifest_sha256=audit['prior_manifest_sha256'],prior_verification_sha256=audit['prior_verification_sha256'],catalog_sha256=sha(ROOT/'data/catalog.csv'),selection_bb_sha256=sha(ROOT/'results/initializer_research_v2/selection_bb.csv'),control_wrappers=audit['control_wrapper_hashes'],incumbents={p['instance']['instance_id']:p['instance']['incumbent']['sha256'] for p in m['plan']}))
    for p in m['plan']:
        ident=p['instance']['instance_id'];source=sorted((r for r in selected if r['instance_id']==ident),key=lambda r:r['state_id'])
        saved=lines(OUT/'probes'/(ident+'.jsonl'))
        need([r['state_id'] for r in saved]==[r['state_id'] for r in source[:len(saved)]],'Probe result order/frozen sample mismatch')
        for r in saved:
            if r.get('status')=='FAILED':continue
            validate_probe_row(r,byid[r['state_id']])
        rows.extend(saved)
    covered={r['state_id'] for r in rows};need(len(covered)==len(rows),'Duplicate probe rows')
    missing=[r for r in selected if r['state_id'] not in covered]
    need(not any(r.get('status')=='FAILED' for r in rows),'FAILED probe row requires blocker; no confident report')
    depthselected=[r for r in selected if r['depth_selected']]
    widthok=[r for r in rows if r['arms']['D2W5']['status']=='COMPLETE']
    depthok=[r for r in rows if r['arms']['D3W3']['status']=='COMPLETE']
    paired=[r for r in rows if r['depth_selected'] and r['arms']['D2W5']['status']==r['arms']['D3W3']['status']=='COMPLETE']
    baselineok=[r for r in rows if r['arms']['D2W3']['status']=='COMPLETE']
    need(len(baselineok)==len(rows) or all(r['arms']['D2W3']['status']=='NOT_RUN_GLOBAL_BUDGET' for r in rows[len(baselineok):]),'Mandatory D2W3 validation failure')
    cost=sum(r['new_misses'] for r in rows);need(cost<=MAX_MISSES,'Global budget violated')
    coverage=[summarize(rows,'D2W3'),summarize(rows,'D2W5'),summarize([r for r in rows if r['depth_selected']],'D3W3')]
    for arm,total in (('D2W3',len(selected)),('D2W5',len(selected)),('D3W3',len(depthselected))):
        records=rows if arm!='D3W3' else [r for r in rows if r['depth_selected']]
        missing_count=total-len(records)
        coverage[next(k for k,x in enumerate(coverage) if x['arm']==arm)]['missing']=missing_count
    width=[];depth=[];matched=[];raw=[]
    def primary(r,arm,key):return r['arms'][arm]['selectors'][key]
    for r in rows:
        s=byid[r['state_id']];common=dict(instance_id=s['instance_id'],state_id=s['state_id'],category=s['category'],depth=s['depth'],depth_bucket=('0-2' if s['depth']<3 else '3-5' if s['depth']<6 else '6-8' if s['depth']<9 else '9-11' if s['depth']<12 else '12+'),depth_selected=s['depth_selected'],D2W3_status=r['arms']['D2W3']['status'],D2W5_status=r['arms']['D2W5']['status'],D3W3_status=r['arms']['D3W3']['status'],checkpoint_misses=r['arms']['D2W3']['misses'],width_full_misses=r['arms']['D2W5']['misses'],width_incremental_misses=r['arms']['D2W5']['incremental_misses'],depth_full_misses=r['arms']['D3W3']['misses'],depth_incremental_misses=r['arms']['D3W3']['incremental_misses'])
        raw.append(common)
        if r in widthok:
            for selector in ('count2','quad2'):
                a=primary(r,'D2W3',selector);b=primary(r,'D2W5',selector)
                need(b['primary_min']<=a['primary_min'],'W5 primary minimum worsened')
                rankout=b['tsb_rank']>3;strict=b['primary_min']<a['primary_min'];changed=b['selected_job']!=a['selected_job']
                width.append(dict(**common,selector=selector,old_selected=a['selected_job'],new_selected=b['selected_job'],choice_changed=changed,rank_4_or_5=rankout,rank_4_or_5_strict=rankout and strict,rank_4_or_5_tie_break=rankout and not strict,strict_primary_improvement=strict,primary_equal=b['primary_min']==a['primary_min'],old_min=a['primary_min'],new_min=b['primary_min'],old_best_tie=a['best_tie_count'],new_best_tie=b['best_tie_count'],old_distinct=a['distinct_primary_values'],new_distinct=b['distinct_primary_values'],new_best_tie_fraction=b['best_tie_count']/5,width_elapsed_ms=r['arms']['D2W5']['elapsed_ms']))
        if r in depthok:
            for s2,s3 in (('count2','count3'),('quad2','quad3')):
                a=primary(r,'D2W3',s2);b=primary(r,'D3W3',s3)
                depth.append(dict(**common,selector=s3,old_selected=a['selected_job'],new_selected=b['selected_job'],choice_changed=a['selected_job']!=b['selected_job'],historical_choice_changed=primary(r,'D2W3','count2')['selected_job']!=b['selected_job'],old_best_tie=a['best_tie_count'],new_best_tie=b['best_tie_count'],old_distinct=a['distinct_primary_values'],new_distinct=b['distinct_primary_values'],old_all_equal=a['best_tie_count']==3,new_all_equal=b['best_tie_count']==3,new_unique=a['best_tie_count']>1 and b['best_tie_count']==1,all_equal_to_unique=a['best_tie_count']==3 and b['best_tie_count']==1,best_tie_only_to_unique=a['best_tie_count']==2 and b['best_tie_count']==1,depth_elapsed_ms=r['arms']['D3W3']['elapsed_ms']))
        if r in paired:
            for s2,s3 in (('count2','count3'),('quad2','quad3')):
                a=primary(r,'D2W3',s2);w=primary(r,'D2W5',s2);z=primary(r,'D3W3',s3)
                wideinfo=w['tsb_rank']>3 and w['primary_min']<a['primary_min']
                deepinfo=(a['best_tie_count']>1 and z['best_tie_count']==1) or z['selected_job']!=a['selected_job']
                matched.append(dict(**common,selector=s2,old_unique=a['best_tie_count']==1,width_unique=w['best_tie_count']==1,depth_unique=z['best_tie_count']==1,width_new_unique=a['best_tie_count']>1 and w['best_tie_count']==1,depth_new_unique=a['best_tie_count']>1 and z['best_tie_count']==1,width_strict_outside=wideinfo,width_cannot_break_original_three_tie=a['best_tie_count']>1,width_informative=wideinfo,depth_informative=deepinfo))
    coverage_rows=[dict(arm=c['arm'],selected=c['selected']+c['missing'],processed=c['selected'],completed=c['completed'],censored=c['censored'],missing=c['missing'],incomplete_budget=c['incomplete_budget'],incomplete_time=c['incomplete_time'],not_run_global=c['not_run_global'],full_misses=c['full_misses'],incremental_misses=c['incremental_misses'],median_full_misses=c['median_full_misses'],p90_full_misses=c['p90_full_misses'],max_full_misses=c['max_full_misses'],median_incremental_misses=c['median_incremental_misses'],p90_incremental_misses=c['p90_incremental_misses'],max_incremental_misses=c['max_incremental_misses'],median_elapsed_ms=c['median_elapsed_ms'],p90_elapsed_ms=c['p90_elapsed_ms'],max_elapsed_ms=c['max_elapsed_ms']) for c in coverage]
    for name,records in (('coverage.csv',coverage_rows),('width_results.csv',width),('depth_results.csv',depth),('matched_80.csv',matched)):
        if records:csv_save(name,records)
        else:atomic(OUT/name,(name.replace('.csv','')+',status\n').encode())
    def aggregate(group):
        selected_states=[s for s in selected if group(s)]
        processed=[r for r in rows if group(byid[r['state_id']])]
        wc=[r for r in widthok if group(byid[r['state_id']])];dc=[r for r in depthok if group(byid[r['state_id']])];pc=[r for r in paired if group(byid[r['state_id']])]
        return dict(selected=len(selected_states),processed=len(processed),width_completed=len(wc),depth_selected=sum(s['depth_selected'] for s in selected_states),depth_completed=len(dc),paired_completed=len(pc),incremental_width_misses=sum(r['arms']['D2W5']['incremental_misses'] for r in wc),incremental_depth_misses=sum(r['arms']['D3W3']['incremental_misses'] for r in dc),width_count_strict=sum(x['selector']=='count2' and x['rank_4_or_5_strict'] for x in width if group(byid[x['state_id']])),width_count_strict_pct=pct(sum(x['selector']=='count2' and x['rank_4_or_5_strict'] for x in width if group(byid[x['state_id']])),len(wc)),depth_count_tie_resolved=sum(x['selector']=='count3' and x['new_unique'] for x in depth if group(byid[x['state_id']])),depth_count_tie_resolved_pct=pct(sum(x['selector']=='count3' and x['new_unique'] for x in depth if group(byid[x['state_id']])),len(dc)),any_incomplete=sum(r['arms']['D2W5']['status'] in ('INCOMPLETE_BUDGET','INCOMPLETE_TIME') or (r['depth_selected'] and r['arms']['D3W3']['status'] in ('INCOMPLETE_BUDGET','INCOMPLETE_TIME')) for r in processed))
    inst=[dict(instance_id=p['instance']['instance_id'],**aggregate(lambda s,i=p['instance']['instance_id']:s['instance_id']==i)) for p in m['plan']]
    cat=[dict(category=c,**aggregate(lambda s,c=c:s['category']==c)) for c in BUCKETS]
    depthgroups=[dict(depth_bucket=b,**aggregate(lambda s,b=b:('0-2' if s['depth']<3 else '3-5' if s['depth']<6 else '6-8' if s['depth']<9 else '9-11' if s['depth']<12 else '12+')==b)) for b in ('0-2','3-5','6-8','9-11','12+')]
    for name,records in (('per_instance.csv',inst),('per_category.csv',cat),('per_depth.csv',depthgroups)):csv_save(name,records)
    def counts(items,selector,field):return sum(bool(x[field]) for x in items if x['selector']==selector)
    def nsel(items,selector):return sum(x['selector']==selector for x in items)
    width_summary=[]
    for selector in ('count2','quad2'):
        w=[x for x in width if x['selector']==selector];n=len(w)
        width_summary.append(dict(selector=selector,selected=len(selected),completed=n,changed_pct=pct(sum(x['choice_changed'] for x in w),n),rank_outside_strict_pct=pct(sum(x['rank_4_or_5_strict'] for x in w),n),old_unique_pct=pct(sum(x['old_best_tie']==1 for x in w),n),new_unique_pct=pct(sum(x['new_best_tie']==1 for x in w),n),old_best_tie_pct=pct(sum(x['old_best_tie']>1 for x in w),n),new_best_tie_pct=pct(sum(x['new_best_tie']>1 for x in w),n),changed=counts(w,selector,'choice_changed'),rank_4_or_5=counts(w,selector,'rank_4_or_5'),rank_outside_strict=counts(w,selector,'rank_4_or_5_strict'),rank_outside_tie_break=counts(w,selector,'rank_4_or_5_tie_break'),strict_primary_improved=counts(w,selector,'strict_primary_improvement'),primary_equal=counts(w,selector,'primary_equal'),old_unique=sum(x['old_best_tie']==1 for x in w),new_unique=sum(x['new_best_tie']==1 for x in w),old_all_equal=sum(x['old_best_tie']==3 for x in w),new_all_equal=sum(x['new_best_tie']==5 for x in w),old_distinct_1=sum(x['old_distinct']==1 for x in w),old_distinct_2=sum(x['old_distinct']==2 for x in w),old_distinct_3=sum(x['old_distinct']==3 for x in w),new_distinct_1=sum(x['new_distinct']==1 for x in w),new_distinct_2=sum(x['new_distinct']==2 for x in w),new_distinct_3=sum(x['new_distinct']==3 for x in w),new_distinct_4=sum(x['new_distinct']==4 for x in w),new_distinct_5=sum(x['new_distinct']==5 for x in w),mean_best_tie_fraction=statistics.mean(x['new_best_tie_fraction'] for x in w) if w else None))
    depth_summary=[]
    for selector in ('count3','quad3'):
        d=[x for x in depth if x['selector']==selector];n=len(d)
        depth_summary.append(dict(selector=selector,selected=len(depthselected),completed=n,old_unique_pct=pct(sum(x['old_best_tie']==1 for x in d),n),new_unique_pct=pct(sum(x['new_best_tie']==1 for x in d),n),all_equal_to_unique_pct=pct(sum(x['all_equal_to_unique'] for x in d),sum(x['old_all_equal'] for x in d)),best_tie_only_to_unique_pct=pct(sum(x['best_tie_only_to_unique'] for x in d),sum(x['old_best_tie']==2 for x in d)),choice_changed=counts(d,selector,'choice_changed'),historical_choice_changed=counts(d,selector,'historical_choice_changed'),old_unique=sum(x['old_best_tie']==1 for x in d),new_unique=sum(x['new_best_tie']==1 for x in d),all_equal_old=sum(x['old_all_equal'] for x in d),all_equal_new=sum(x['new_all_equal'] for x in d),all_equal_to_unique=counts(d,selector,'all_equal_to_unique'),best_tie_only_to_unique=counts(d,selector,'best_tie_only_to_unique'),new_unique_from_tie=counts(d,selector,'new_unique'),old_distinct_1=sum(x['old_distinct']==1 for x in d),old_distinct_2=sum(x['old_distinct']==2 for x in d),old_distinct_3=sum(x['old_distinct']==3 for x in d),new_distinct_1=sum(x['new_distinct']==1 for x in d),new_distinct_2=sum(x['new_distinct']==2 for x in d),new_distinct_3=sum(x['new_distinct']==3 for x in d)))
    match_summary=[]
    for selector in ('count2','quad2'):
        x=[r for r in matched if r['selector']==selector];n=len(x);winfo=sum(r['width_informative'] for r in x);dinfo=sum(r['depth_informative'] for r in x)
        probe_rows=[r for r in paired if byid[r['state_id']]['state_id'] in {a['state_id'] for a in x}]
        wc=sum(r['arms']['D2W5']['incremental_misses'] for r in probe_rows);dc=sum(r['arms']['D3W3']['incremental_misses'] for r in probe_rows)
        match_summary.append(dict(selector=selector,depth_selected=len(depthselected),paired_completed=n,old_unique_pct=pct(sum(r['old_unique'] for r in x),n),width_unique_pct=pct(sum(r['width_unique'] for r in x),n),depth_unique_pct=pct(sum(r['depth_unique'] for r in x),n),old_unique=sum(r['old_unique'] for r in x),width_unique=sum(r['width_unique'] for r in x),depth_unique=sum(r['depth_unique'] for r in x),width_new_unique=sum(r['width_new_unique'] for r in x),depth_new_unique=sum(r['depth_new_unique'] for r in x),width_strict_outside=winfo,width_original_tie_unresolved=sum(r['width_cannot_break_original_three_tie'] for r in x),width_informative=winfo,depth_informative=dinfo,width_incremental_misses=wc,depth_incremental_misses=dc,width_misses_per_informative=wc/winfo if winfo else None,depth_misses_per_informative=dc/dinfo if dinfo else None))
    def example(predicate):
        for r in sorted(paired,key=lambda z:z['state_id']):
            if predicate(r):return r
        return None
    examples=[];used=set()
    conditions=[('strict width rank 4/5 primary win',lambda r:any(w['state_id']==r['state_id'] and w['rank_4_or_5_strict'] for w in width)),('width change on tied primary',lambda r:any(w['state_id']==r['state_id'] and w['rank_4_or_5_tie_break'] and w['choice_changed'] for w in width)),('D3 count primary tie resolved',lambda r:any(x['state_id']==r['state_id'] and x['selector']=='count3' and x['new_unique'] for x in depth)),('D3 quadratic primary tie resolved',lambda r:any(x['state_id']==r['state_id'] and x['selector']=='quad3' and x['new_unique'] for x in depth)),('D3 changed choice without resolving original tie',lambda r:any(x['state_id']==r['state_id'] and x['choice_changed'] and not x['new_unique'] for x in depth)),('both interventions remain tied',lambda r:any(x['state_id']==r['state_id'] and x['selector']=='count2' and x['old_best_tie']>1 and x['new_best_tie']>1 for x in width) and any(x['state_id']==r['state_id'] and x['selector']=='count3' and x['new_best_tie']>1 for x in depth))]
    for label,condition in conditions:
        r=example(lambda r:condition(r) and r['state_id'] not in used)
        if r:used.add(r['state_id']);examples.append(dict(label=label,state_id=r['state_id'],instance_id=r['instance_id'],capture=byid[r['state_id']],arms=r['arms']))
        else:examples.append(dict(label=label,state_id=None,reason='No distinct complete example available for this category'))
    save(OUT/'representative_examples.json',examples)
    wcount=width_summary[0];wquad=width_summary[1];dcount=depth_summary[0];dquad=depth_summary[1]
    def fmtpct(k,n):return f'{pct(k,n):.2f}%' if n else 'N/A'
    summary=f"Frozen sample: {len(selected)} width states and {len(depthselected)} depth states, with {len(paired)} matched complete pairs. Width completed {coverage_rows[1]['completed']}/{len(selected)}; depth completed {coverage_rows[2]['completed']}/{len(depthselected)}. Width count2 selected TSB rank 4/5 on {wcount['rank_4_or_5']}/{wcount['completed']} ({fmtpct(wcount['rank_4_or_5'],wcount['completed'])}); depth converted {dcount['new_unique_from_tie']}/{dcount['completed']-dcount['old_unique']} original top-three count-score ties to unique best ({fmtpct(dcount['new_unique_from_tie'],dcount['completed']-dcount['old_unique'])}; {dcount['new_unique_from_tie']}/{dcount['completed']} of all completed depth states). Additional probe cost was {cost:,}/{MAX_MISSES:,} global misses; matched cost efficiency is below. These are offline heuristic discrimination results, not completed DFS tree-size or policy-quality measurements."
    example_md=[]
    for x in examples:
        if x['state_id'] is None:example_md.append('### '+x['label']+'\n\n'+x['reason']);continue
        s=x['capture'];a=x['arms'];example_md.append('### '+x['label']+' — '+x['state_id']+'\n\nInstance `'+x['instance_id']+'`, prefix `'+str(s['prefix'])+'`, U='+str(s['incumbent_U'])+', LB='+str(s['parent_LB'])+', old shortlist `'+str(s['tsb_top5_ids'][:3])+'`. Width five-candidate and depth three-candidate records, selected keys and exact probes:\n\n```json\n'+json.dumps({k:{'status':z['status'],'misses':z['misses'],'incremental_misses':z['incremental_misses'],'candidates':z['candidates'],'selectors':z['selectors']} for k,z in a.items()},indent=2,sort_keys=True)+'\n```\nThe scored lookahead does not reveal the future subtree size under the shadow choice.')
    limits='States come from original MLSB trajectories and were deliberately enriched for tied N2 scores. They are not IID or representative of all SSP states or unseen instances. Incomplete probes are censored, with selected and completed denominators shown separately. More score discrimination does not imply a smaller DFS tree. Insertion branching has multiple positional children, so full-depth deployment may be expensive. Offline probes freeze U at the captured decision; the live solver evolves U during DFS. No alternate-policy full-tree test or model training occurred.'
    if len(paired)<len(depthselected):conclusion='Matched coverage is incomplete, so the width-versus-depth comparison is inconclusive at the planned sample size.'
    else:
        count_eff=match_summary[0];quad_eff=match_summary[1]
        conclusion='On these selected states, the observed unique-primary-best gains and incremental probes are summarized in the matched table. '+('Width creates more new informative count-score states per additional probe in this sample.' if count_eff['width_misses_per_informative'] is not None and count_eff['depth_misses_per_informative'] is not None and count_eff['width_misses_per_informative']<count_eff['depth_misses_per_informative'] else 'Depth creates more new informative count-score states per additional probe in this sample.' if count_eff['width_misses_per_informative'] is not None and count_eff['depth_misses_per_informative'] is not None and count_eff['depth_misses_per_informative']<count_eff['width_misses_per_informative'] else 'The count-score proxy does not distinguish a cheaper intervention conclusively.')+' This is an engineering proxy, not a branch-quality result.'
    conclusion+=' A future completed-tree confirmation would be required before replacing the original policy; none is launched here. '+limits
    sections=[('Executive summary',summary),('What was compared','D2W3 reconstructs the existing top-three depth-two MLSB scores. D2W5 adds two TSB-ranked candidates and uses the same count2 `(N2,L1,N1,TSB,id)` and quad2 `(L2,L1,N2,N1,TSB,id)` keys. D3W3 retains the top three, extends each surviving nonterminal grandchild via one-step TSB, then uses count3 `(N3,L3,N2,L1,N1,TSB,id)` or quad3 `(L3sq,L3,N3,L2,L1,N2,N1,TSB,id)`. The same frozen ms40 incumbent U and original prefix apply to every arm. The fixed per-instance quota is 25 width states with 10 matched depth states. Budgets are 50,000 incremental width misses, 200,000 incremental depth misses, 45 seconds per arm and 25,000,000 global misses. The first five captures completed; the last three reached their DFS node caps.'),('Integrity/provenance','Eight capture traversals exactly reproduce every prior non-time solver counter, objective and permutation. D2W3 reconstructs all selected top-three records, including lossless TSB strings. Source and binary hashes, eight incumbent hashes, the archived selection/catalog fingerprints, Release compiler and tests are in manifest.json, reference_lock.json and preparation_verification.json. Protected historical files were rehashed and unchanged.\n\n'+table([dict(instance_id=p['instance']['instance_id'],prior_status=prior_slot(p['instance']['instance_id'])['output']['status'],prior_nodes=prior_slot(p['instance']['instance_id'])['output']['search_nodes'],captured_status=read(capture_paths(p)[1])['output']['status'],captured_nodes=read(capture_paths(p)[1])['output']['search_nodes'],all_non_time_fields_match=True) for p in m['plan']])),('Coverage and overhead',table(coverage_rows)+'\nCosts count actual cache misses. Full misses include D2W3 ranking/reconstruction. Width and depth incremental misses each start from an independent clone of the D2W3 cache. Medians, nearest-rank p90 and maxima are descriptive timing/cost statistics. Incomplete arms carry no selected score. Global consumed: '+str(cost)+' / '+str(MAX_MISSES)+' misses.'),('Width diagnostic',table(width_summary)+'\nWidth comparisons use the same 3/5-candidate shortlist roots. A rank-4/5 selection with strict primary improvement is distinct from selection by a secondary tie-break. W5 cannot worsen the minimum primary score or break a tie among unchanged scores of the original three; it may select a strictly better candidate outside them. See width_results.csv for every complete state and candidate score.'),('Depth diagnostic',table(depth_summary)+'\nAll-equal→unique and best-tie-only→unique denominators are their respective original categories among completed depth states. Great-grandchildren are counted with positional multiplicity and exclude terminal/pruned orders. The third insertion uses the unchanged TSB job choice; it is not recursive MLSB.'),('Matched-state width vs depth',table(match_summary)+'\nThese rows use only depth-selected states where both interventions completed. Width informative means a TSB rank-4/5 choice with strictly better primary score. Depth informative means an original primary best tie became unique or the selected job changed. Incremental misses per informative state are engineering proxies; N/A means zero informative states. Width cannot distinguish unchanged tied scores among its original three.'),('Per-instance, depth and category tables','Selection is intentionally enriched for original N2 ties; actual category quotas and shortages are in selection_manifest.json. Columns retain selected/processed/completed/paired denominators.\n\n'+table(inst)+'\n'+table(cat)+'\n'+table(depthgroups)),('Representative real states','At most six examples, sorted by state_id for each requested criterion. Categories without a distinct complete example are stated.\n\n'+'\n\n'.join(example_md)),('Conclusion and next experiment decision',conclusion),('Reproduction','Commands: `python3 scripts/run_mlsb_width_depth_diagnostic_v1.py prepare`, `capture`, `sample`, `probe`, `report`, or `all`; `status` reads current progress. The capture set is eight original MLSB runs with the exact prior incumbents and limits. The 200/80 sample is frozen before probing. Outputs: manifest.json, preparation_verification.json, reference_lock.json, capture/, selection_width.csv, selection_width.jsonl, selection_depth.csv, selection_manifest.json, probes/, coverage.csv, width_results.csv, depth_results.csv, matched_80.csv, per_instance.csv, per_category.csv, per_depth.csv, representative_examples.json, verification.json and REPORT.md. No prior 21/63-run campaign was rerun.')]
    text='# MLSB width and depth discrimination diagnostic\n\n'+'\n\n'.join('## '+str(k)+'. '+title+'\n\n'+body for k,(title,body) in enumerate(sections,1))+'\n'
    atomic(OUT/'REPORT.md',text.encode())
    need(sum(r['selected'] for r in inst)==len(selected) and sum(r['width_completed'] for r in inst)==len(widthok),'Per-instance denominator check')
    need(sum(r['depth_completed'] for r in inst)==len(depthok) and sum(r['paired_completed'] for r in inst)==len(paired),'Depth/paired denominator check')
    verification=dict(schema_version=1,complete=len(rows)==len(selected),selection_width=len(selected),selection_depth=len(depthselected),width_completed=len(widthok),depth_completed=len(depthok),paired_completed=len(paired),global_misses=cost,global_cap=MAX_MISSES,baseline_validated=len(baselineok),invalid_selected_states=0,protected_files_unchanged=True,capture_invariance_passed=True,width_summary=width_summary,depth_summary=depth_summary,matched_summary=match_summary,coverage=coverage_rows,missing_state_ids=[r['state_id'] for r in missing],manifest_sha256=sha(OUT/'manifest.json'),selection_manifest_sha256=sha(OUT/'selection_manifest.json'),artifact_hashes={n:sha(OUT/n) for n in ('REPORT.md','coverage.csv','width_results.csv','depth_results.csv','matched_80.csv','per_instance.csv','per_category.csv','per_depth.csv','representative_examples.json','reference_lock.json')})
    save(OUT/'verification.json',verification);print('Report saved:',OUT/'REPORT.md')
def report():generate_report()
def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command')
    for n in ('prepare','capture','sample','probe','report','status','all'):sub.add_parser(n)
    args=parser.parse_args(argv)
    if args.command is None:parser.print_help();return 0
    try:
        need(sys.version_info>=(3,11),'Python 3.11+ required')
        if args.command=='prepare':prepare()
        elif args.command=='capture':capture()
        elif args.command=='sample':sample()
        elif args.command=='probe':probe()
        elif args.command=='report':report()
        elif args.command=='status':status()
        else:prepare();capture();sample();probe();report()
        return 0
    except Exception as exc:
        if args.command in ('prepare','capture','sample','probe','all'):
            atomic(OUT/'BLOCKER.md',('# Diagnostic blocker\n\n'+str(exc)+'\n').encode())
        print('ERROR: '+str(exc),file=sys.stderr);return 1
if __name__=='__main__':raise SystemExit(main())
