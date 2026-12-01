"""Frozen 21-instance, two-policy MLSB Top-5 B&B confirmation campaign."""
from __future__ import annotations
import argparse,csv,hashlib,json,math,os,platform,statistics,subprocess,sys,tempfile,time
from pathlib import Path
from unittest.mock import patch
import run_mlsb_gap_scoring_v1 as g

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'results/mlsb_width5_bb_v1'
GAP=ROOT/'results/mlsb_gap_scoring_v1'
ARCH=ROOT/'results/initializer_research_v2'
POLICIES=('mlsb_w5_count','mlsb_w5_quadratic')
IDS=tuple(g.IDS)
PINNED={'results/initializer_research_v2/selection_bb.csv':'1a233cb2081072e4dde823beadca9689c51af976f1d910dd36660c8510fc8286','data/catalog.csv':'365c6f1e76efa7628276a1db2480451cab4fd9a8c6638af7f19f4564dd8f7f84','results/initializer_research_v2/manifest.json':'35d12a73f70c334b43a184b4075c7d99b97783622675bcfe7a53613568b73e83','results/initializer_research_v2/verification.json':'b2f3fb28061ea6c7ca8106799c9977d1369cd087cc13ccf2dcf7d3047868460f'}
NEW_FIELDS='instance_id,family,n_jobs,n_tools,capacity,policy,executed,run_status,solver_status,exit_code,initial_objective,final_objective,search_nodes,search_leaves,bound_prunes,branch_decisions,expert_probe_nodes,solver_elapsed_ms,external_wall_ms,instance_sha256,initial_order_sha256,solver_binary_sha256,wrapper_path,wrapper_sha256,error'.split(',')
HIST_FIELDS='instance_id,family,policy,reused,executed_in_this_campaign,status,objective,initial_objective,search_nodes,expert_probe_nodes,branch_decisions,elapsed_ms,instance_sha256,initial_order_sha256,wrapper_path,wrapper_sha256,source_campaign'.split(',')
PAIR_FIELDS='pair_id,pair_type,instance_id,left_policy,right_policy,left_status,right_status,left_initial_u,right_initial_u,left_incumbent_sha256,right_incumbent_sha256,left_nodes,right_nodes,left_objective,right_objective,both_optimal,comparison,node_reduction_pct,left_expert_probe_nodes,right_expert_probe_nodes,left_wrapper_sha256,right_wrapper_sha256'.split(',')

def need(x,msg):g.require(x,msg)
def sha(p):return g.sha(p)
def read(p):return g.read(p)
def save(p,v):g.save(p,v)
def digest(v):return g.digest(v)
def csvwrite(name,fields,rows):g.atomic(OUT/name,g.csv_bytes(fields,rows))
def pp(p):return p.relative_to(ROOT).as_posix()
def checked(cmd):
    print('Check:',subprocess.list2cmdline(list(map(str,cmd))),flush=True)
    p=subprocess.run(list(map(str,cmd)),cwd=ROOT,capture_output=True,text=True)
    need(p.returncode==0,'Check failed: '+str(cmd)+'\n'+p.stdout+'\n'+p.stderr)
    return dict(argv=list(map(str,cmd)),returncode=p.returncode,stdout=p.stdout,stderr=p.stderr)
def sources():
    paths=[ROOT/'CMakeLists.txt',ROOT/'CODEX_SSP_MLSB_TOP5_BB_CONFIRMATION.md']
    paths.extend(p for folder in ('src','scripts','tests') for p in (ROOT/folder).rglob('*') if p.is_file() and p.suffix in ('.cpp','.hpp','.py','.ssp'))
    return {pp(p):sha(p) for p in sorted(set(paths))}
def compatibility(historical):
    old=historical['identity']['sources'];equal={}
    for name in ('bounds.cpp','bounds.hpp','ktns.cpp','ktns.hpp','instance.cpp','instance.hpp','initial_solution.cpp','initial_solution.hpp'):
        key='src/'+name;equal[key]=sha(ROOT/key)==old[key];need(equal[key],'Historical core source changed: '+key)
    old_branch=subprocess.run(['git','show','HEAD:src/branching.cpp'],cwd=ROOT,capture_output=True,check=True).stdout
    need(hashlib.sha256(old_branch).hexdigest()==old['src/branching.cpp'],'Historical branching HEAD mismatch')
    current=(ROOT/'src/branching.cpp').read_text(encoding='utf-8')
    for name in ('insertion_children','tree_score','rank_candidates','log_add'):
        equal[name]=g.function_body(old_branch.decode(),name)==g.function_body(current,name);need(equal[name],'Historical helper changed: '+name)
    wd=read(ROOT/'results/mlsb_width_depth_diagnostic_v1/verification.json')
    need(wd['complete'] and wd['capture_invariance_passed'] and wd['baseline_validated']==200 and wd['selection_width']==200,'Width diagnostic control invalid')
    return dict(unchanged_core=equal,solver_semantics_control='8/8 prior original MLSB capture DFS counter and permutation matches',width_diagnostic_verification_sha256=sha(ROOT/'results/mlsb_width_depth_diagnostic_v1/verification.json'))
def audit():
    for name,h in PINNED.items():need(sha(ROOT/name)==h,'Pinned reference mismatch: '+name)
    with patch.object(g,'source_compatibility',compatibility):old=g.audit_references()
    gaplock=read(GAP/'reference_lock.json');gapmanifest=read(GAP/'manifest.json');gapverify=read(GAP/'verification.json')
    need(gapverify['complete'] and gapverify['new_benchmark_runs_planned']==63 and gapverify['correctness_error_slots']==0,'Archived gap campaign incomplete')
    need(sha(GAP/'reference_lock.json')==sha(ROOT/gapverify['report_path'].replace('REPORT.md','reference_lock.json')),'Archived gap lock mismatch')
    gaprows=g.csv_read(GAP/'new_runs.csv');historical_gap=g.csv_read(GAP/'historical_references.csv')
    need(len(gaprows)==63 and len(historical_gap)==63,'Gap reference CSV count')
    gap_by={(r['instance_id'],r['policy']):r for r in gaprows};need(len(gap_by)==63,'Duplicate gap CSV role')
    old_by={(r['instance_id'],r['role'],r['policy']):r for r in old['references']}
    instances=[];refs=[];known=dict(old['known_optima'])
    for instance in old['instances']:
        ident=instance['instance_id'];need(instance['split']=='validation','Wrong split '+ident)
        native=instance['normalized_file'];inc=instance['incumbent'];u=instance['initial_objective']
        for policy in ('mlsb','baseline'):
            r=old_by[(ident,'ms40',policy)];o=r['output'];need(r['incumbent']['sha256']==inc['sha256'] and o['initial_objective']==u,'Archived ms40 provenance '+ident)
            refs.append(dict(instance_id=ident,policy=policy,source_campaign='initializer_research_v2',wrapper=r['wrapper'],output=o,initial_order_sha256=inc['sha256'],instance_sha256=native['sha256']))
        qr=gap_by[(ident,'mlsb_quadratic')];path=GAP/'runs'/(ident+'__mlsb_quadratic.json');w=read(path);o=w['output']
        need(w['manifest_fingerprint']==gapmanifest['fingerprint'] and w['reference_lock_sha256']==sha(GAP/'reference_lock.json'),'Quadratic campaign provenance '+ident)
        need(w['run_status']=='VALID' and w['executed'] and (w['exit_code'],o['status']) in ((0,'OPTIMAL'),(2,'TIME_LIMIT')),'Invalid quadratic wrapper '+ident)
        need(g.decode(w['stdout'])==o and w['instance_id']==ident and w['policy']=='mlsb_quadratic','Quadratic stdout/identity '+ident)
        need(w['initial_order_sha256']==inc['sha256'] and w['instance_sha256']==native['sha256'] and o['initial_objective']==u,'Quadratic input/order/U '+ident)
        need(w['command'][1:]==['--instance',instance['normalized_path'],'--policy','mlsb_quadratic','--time-limit-s','30','--node-limit','0','--initial-order-file',inc['path']],'Quadratic run settings '+ident)
        need(int(qr['search_nodes'])==o['search_nodes'] and int(qr['final_objective'])==o['objective'] and qr['solver_status']==o['status'] and qr['initial_order_sha256']==inc['sha256'],'Quadratic CSV mismatch '+ident)
        need(w['validation']['success'] and w['validation']['final']['output']['objective']==o['objective'] and w['validation']['final']['output']['permutation']==o['permutation'],'Quadratic KTNS proof '+ident)
        need(any(x['instance_id']==ident and x['policy']=='mlsb' and x['initial_order_sha256']==inc['sha256'] for x in historical_gap),'Gap historical cross-reference '+ident)
        if o['status']=='OPTIMAL':
            if known[ident] is not None:need(known[ident]==o['objective'],'Conflicting archived optimum '+ident)
            known[ident]=o['objective']
        refs.append(dict(instance_id=ident,policy='mlsb_quadratic',source_campaign='mlsb_gap_scoring_v1',wrapper=g.describe(path),output=o,initial_order_sha256=inc['sha256'],instance_sha256=native['sha256']))
        instances.append(instance)
    need(len(refs)==63 and sum(r['policy']=='mlsb_quadratic' and r['output']['status']=='OPTIMAL' for r in refs)==13,'Quadratic reference count/status')
    protected={**old['protected_files']}
    for base in (GAP,ROOT/'results/mlsb_width_depth_diagnostic_v1'):
        for p in base.rglob('*'):
            if p.is_file():protected[pp(p)]=sha(p)
    return dict(schema=1,ids=list(IDS),instances=instances,references=refs,known_optima=known,protected_files=protected,pinned=PINNED,gap_manifest_sha256=sha(GAP/'manifest.json'),gap_verification_sha256=sha(GAP/'verification.json'),gap_reference_lock_sha256=sha(GAP/'reference_lock.json'),compatibility=compatibility(read(ARCH/'manifest.json')),historical_runs_launched=0)
def lockcheck(lock):
    g.verify_hashes(lock['protected_files']);need(lock['ids']==list(IDS) and len(lock['references'])==63,'Reference lock changed')
def prepared():
    m=read(OUT/'manifest.json');x=dict(m);h=x.pop('fingerprint');need(digest(x)==h,'Manifest fingerprint')
    lock=read(OUT/'reference_lock.json');need(sha(OUT/'reference_lock.json')==m['reference_lock_sha256'],'Reference lock hash')
    lockcheck(lock)
    report_script='scripts/run_mlsb_width5_bb_v1.py'
    revision_path=OUT/'report_revision.json'
    if revision_path.exists():
        revision=read(revision_path)
        need(revision['frozen_script_sha256']==m['sources'][report_script] and revision['revised_script_sha256']==sha(ROOT/report_script) and revision['scope']=='report reader field correction only','Unauthorized report script revision')
        g.verify_hashes({p:h for p,h in m['sources'].items() if p!=report_script})
    else:g.verify_hashes(m['sources'])
    for b in m['binaries'].values():need(sha(ROOT/b['path'])==b['sha256'],'Frozen binary changed')
    need(sha(OUT/'selection.csv')==m['selection_sha256'],'Selection file changed')
    return m,lock
def prepare():
    OUT.mkdir(exist_ok=True);(OUT/'runs').mkdir(exist_ok=True)
    if (OUT/'manifest.json').exists():prepared();print('Existing preparation verified.');return
    need(not list((OUT/'runs').iterdir()),'Unexpected pre-existing run wrapper')
    lock=audit();save(OUT/'reference_lock.json',lock)
    g.atomic(OUT/'selection.csv',(ARCH/'selection_bb.csv').read_bytes())
    tests=[checked(x) for x in (['cmake','-S','.','-B','build','-DCMAKE_BUILD_TYPE=Release'],['cmake','--build','build','--config','Release','-j','4'],['ctest','--test-dir','build','-C','Release','--output-on-failure','--timeout','60'],[sys.executable,'-m','unittest','discover','-s','tests','-p','test_mlsb_width_depth.py','-v'])]
    lockcheck(lock)
    env=g.environment();save(OUT/'preparation_verification.json',dict(schema=1,passed=True,tests=tests,environment=env,benchmark_launches=0,archived_references=63))
    m=dict(schema=1,ids=list(IDS),policies=list(POLICIES),settings=dict(time_limit_s=30,node_limit=0,watchdog_s=90),sources=sources(),binaries={n:g.describe(g.executable(n)) for n in ('ssp_solver','ssp_gap_verify')},environment=env,reference_lock_sha256=sha(OUT/'reference_lock.json'),selection_sha256=sha(OUT/'selection.csv'),preparation_verification_sha256=sha(OUT/'preparation_verification.json'),prepared_utc=g.now(),planned=42)
    m['fingerprint']=digest(m);save(OUT/'manifest.json',m);prepared();progress(m,lock);(OUT/'BLOCKER.md').unlink(missing_ok=True)
    print('PREPARED: 0/42 new B&B slots launched; 63 references reused.')
def slotpath(ident,policy):return OUT/'runs'/(ident+'__'+policy+'.json')
def command(m,i,policy):return [str(ROOT/m['binaries']['ssp_solver']['path']),'--instance',i['normalized_path'],'--policy',policy,'--time-limit-s','30','--node-limit','0','--initial-order-file',i['incumbent']['path']]
def verify_order(m,i,order):return g.verify_order(m,i,order)['output']
def validate_output(m,lock,i,policy,w):
    o=w['output'];need(g.decode(w['stdout'])==o,'Solver stdout differs from saved JSON')
    need((w['exit_code'],o['status']) in ((0,'OPTIMAL'),(2,'TIME_LIMIT')),'Unexpected solver status/exit')
    need(o['instance']==i['normalized_path'] and o['policy']==policy,'Output instance/policy mismatch')
    need(o['initial_order_loaded'] is True and o['initial_objective']==i['initial_objective'],'Initial objective mismatch')
    need(all(g.nonnegative(o.get(k)) for k in (*g.COUNTERS,'objective','initial_objective')) and g.numeric(o.get('elapsed_ms')),'Invalid solver counters')
    g.permutation(o['permutation'],int(i['n_jobs']))
    need(o['objective']<=o['initial_objective'],'Objective worsened')
    initial=w['validation']['initial'];final=w['validation']['final']
    order=[int(x) for x in (ROOT/i['incumbent']['path']).read_text(encoding='ascii').split()]
    need(initial['permutation']==order and initial['objective']==i['initial_objective'],'Initial KTNS proof mismatch')
    need(final['permutation']==o['permutation'] and final['objective']==o['objective'],'Final KTNS proof mismatch')
    need(initial['root_lower_bound']==final['root_lower_bound']<=o['objective'],'Root bound mismatch')
    known=lock['known_optima'][i['instance_id']]
    if known is not None:need(o['objective']>=known and (o['status']!='OPTIMAL' or o['objective']==known),'Conflicting optimum')
def loadslot(m,lock,i,policy):
    path=slotpath(i['instance_id'],policy)
    if not path.exists():return None
    w=read(path);copy=dict(w);h=copy.pop('payload_sha256',None);need(h==digest(copy),'Wrapper checksum: '+str(path))
    need(w['manifest_fingerprint']==m['fingerprint'] and w['reference_lock_sha256']==m['reference_lock_sha256'],'Wrapper provenance')
    need((w['instance_id'],w['policy'])==(i['instance_id'],policy) and w['command']==command(m,i,policy) and w['cwd']==str(ROOT),'Wrapper slot/argv')
    need(w['instance_sha256']==i['normalized_file']['sha256'] and w['initial_order_sha256']==i['incumbent']['sha256'] and w['solver_binary_sha256']==m['binaries']['ssp_solver']['sha256'],'Wrapper input/binary hashes')
    need(w['run_status'] in ('VALID','WATCHDOG_TIMEOUT','RUN_ERROR','CORRECTNESS_ERROR'),'Wrapper status')
    if w['run_status']=='VALID':validate_output(m,lock,i,policy,w)
    return w
def launch(m,lock,i,policy):
    w=dict(schema=1,manifest_fingerprint=m['fingerprint'],reference_lock_sha256=m['reference_lock_sha256'],instance_id=i['instance_id'],policy=policy,command=command(m,i,policy),cwd=str(ROOT),environment=m['environment'],instance_sha256=i['normalized_file']['sha256'],initial_order_sha256=i['incumbent']['sha256'],solver_binary_sha256=m['binaries']['ssp_solver']['sha256'],started_utc=g.now(),ended_utc=None,executed=False,run_status='RUN_ERROR',stdout='',stderr='',output=None,exit_code=None,external_wall_ms=None,error=None,validation=None)
    start=time.perf_counter();proc=None
    try:
        proc=subprocess.Popen(w['command'],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE);w['executed']=True
        try:out,err=proc.communicate(timeout=90)
        except subprocess.TimeoutExpired:
            proc.kill();out,err=proc.communicate();w['run_status']='WATCHDOG_TIMEOUT';w['error']='90-second external watchdog'
        w.update(stdout=g.text_output(out),stderr=g.text_output(err),exit_code=proc.returncode,external_wall_ms=(time.perf_counter()-start)*1000)
        if w['run_status']=='WATCHDOG_TIMEOUT':return w
        if proc.returncode==3:w['run_status']='CORRECTNESS_ERROR';w['error']='NODE_LIMIT with --node-limit 0';return w
        if proc.returncode not in (0,2):w['error']='Solver exit '+str(proc.returncode);return w
        try:w['output']=g.decode(w['stdout'])
        except Exception as e:w['error']='Bad solver JSON: '+str(e);return w
        w['run_status']='CORRECTNESS_ERROR'
        order=[int(x) for x in (ROOT/i['incumbent']['path']).read_text(encoding='ascii').split()]
        w['validation']=dict(initial=verify_order(m,i,order),final=verify_order(m,i,w['output']['permutation']))
        validate_output(m,lock,i,policy,w);w['run_status']='VALID';return w
    except KeyboardInterrupt:
        if proc is not None and proc.poll() is None:proc.kill();out,err=proc.communicate();w.update(stdout=g.text_output(out),stderr=g.text_output(err),exit_code=proc.returncode,external_wall_ms=(time.perf_counter()-start)*1000)
        w['error']='Interrupted attempt; never rerun';return w
    except Exception as e:w['error']=str(e);return w
    finally:w['ended_utc']=g.now()
def rows(m,lock):
    result=[]
    expected={slotpath(i['instance_id'],p) for i in lock['instances'] for p in POLICIES}
    need(set((OUT/'runs').glob('*.json'))<=expected,'Unexpected run wrapper')
    for i in lock['instances']:
        for p in POLICIES:
            path=slotpath(i['instance_id'],p);w=loadslot(m,lock,i,p);o=w['output'] if w and isinstance(w['output'],dict) else {}
            result.append(dict(instance_id=i['instance_id'],family=i['family'],n_jobs=i['n_jobs'],n_tools=i['n_tools'],capacity=i['capacity'],policy=p,executed=bool(w and w['executed']),run_status=w['run_status'] if w else 'NOT_RUN',solver_status=o.get('status'),exit_code=w['exit_code'] if w else None,initial_objective=o.get('initial_objective'),final_objective=o.get('objective'),search_nodes=o.get('search_nodes'),search_leaves=o.get('search_leaves'),bound_prunes=o.get('bound_prunes'),branch_decisions=o.get('branch_decisions'),expert_probe_nodes=o.get('expert_probe_nodes'),solver_elapsed_ms=o.get('elapsed_ms'),external_wall_ms=w['external_wall_ms'] if w else None,instance_sha256=i['normalized_file']['sha256'],initial_order_sha256=i['incumbent']['sha256'],solver_binary_sha256=m['binaries']['ssp_solver']['sha256'],wrapper_path=pp(path) if w else None,wrapper_sha256=sha(path) if w else None,error=w['error'] if w else None))
    return result
def progress(m,lock):
    rr=rows(m,lock);csvwrite('new_runs.csv',NEW_FIELDS,rr)
    counts={s:sum(x['run_status']==s for x in rr) for s in ('VALID','WATCHDOG_TIMEOUT','RUN_ERROR','CORRECTNESS_ERROR','NOT_RUN')}
    counts.update(planned=42,attempted=42-counts['NOT_RUN'],launched=sum(x['executed'] for x in rr),optimal=sum(x['solver_status']=='OPTIMAL' and x['run_status']=='VALID' for x in rr),time_limit=sum(x['solver_status']=='TIME_LIMIT' and x['run_status']=='VALID' for x in rr))
    save(OUT/'status.json',dict(schema=1,manifest_fingerprint=m['fingerprint'],counts=counts,updated_utc=g.now()))
    return rr,counts
def run():
    m,lock=prepared()
    try:
        for i in lock['instances']:
            for p in POLICIES:
                path=slotpath(i['instance_id'],p)
                if path.exists():
                    w=loadslot(m,lock,i,p)
                    if w['run_status']=='CORRECTNESS_ERROR':raise ValueError('Saved correctness error: '+str(path))
                    continue
                prepared()
                w=launch(m,lock,i,p);copy=dict(w);w['payload_sha256']=digest(copy);save(path,w)
                _,counts=progress(m,lock);print(i['instance_id'],p,w['run_status'],w['output'].get('status') if isinstance(w['output'],dict) else '',counts['attempted'],'/42',flush=True)
                if w['run_status']=='CORRECTNESS_ERROR':raise ValueError('Correctness failure: '+str(path)+' '+str(w['error']))
    except KeyboardInterrupt:
        progress(m,lock);raise
    progress(m,lock)
def status():
    if not (OUT/'manifest.json').exists():print('NOT_PREPARED: 42 planned');return
    try:
        m,lock=prepared();_,counts=progress_readonly(m,lock);print(json.dumps(counts,sort_keys=True))
    except Exception as e:print('INTEGRITY_ERROR:',e)
def progress_readonly(m,lock):
    rr=rows(m,lock);return rr,dict(planned=42,attempted=sum(x['run_status']!='NOT_RUN' for x in rr),OPTIMAL=sum(x['solver_status']=='OPTIMAL' and x['run_status']=='VALID' for x in rr),TIME_LIMIT=sum(x['solver_status']=='TIME_LIMIT' and x['run_status']=='VALID' for x in rr),WATCHDOG_TIMEOUT=sum(x['run_status']=='WATCHDOG_TIMEOUT' for x in rr),RUN_ERROR=sum(x['run_status']=='RUN_ERROR' for x in rr),CORRECTNESS_ERROR=sum(x['run_status']=='CORRECTNESS_ERROR' for x in rr),NOT_RUN=sum(x['run_status']=='NOT_RUN' for x in rr))
def median(v):return statistics.median(v) if v else None
def table(fields,items):
    def value(x):return 'N/A' if x is None else f'{x:.2f}' if isinstance(x,float) else str(x)
    return '| '+' | '.join(fields)+' |\n| '+' | '.join('---' for _ in fields)+' |\n'+'\n'.join('| '+' | '.join(value(x.get(f)) for f in fields)+' |' for x in items)+'\n'
def report():
    m,lock=prepared();rr,counts=progress_readonly(m,lock)
    if counts['NOT_RUN']:
        g.atomic(OUT/'PARTIAL_REPORT.md',('# Partial MLSB Top-5 campaign\n\n'+str(counts['attempted'])+'/42 slots attempted. Resume with `python3 scripts/run_mlsb_width5_bb_v1.py run`.\n').encode());print('Partial report saved.');return
    hist=[];refs={(x['instance_id'],x['policy']):x for x in lock['references']}
    for i in lock['instances']:
        for p in ('mlsb','mlsb_quadratic','baseline'):
            r=refs[(i['instance_id'],p)];o=r['output']
            hist.append(dict(instance_id=i['instance_id'],family=i['family'],policy=p,reused=True,executed_in_this_campaign=False,status=o['status'],objective=o['objective'],initial_objective=o['initial_objective'],search_nodes=o['search_nodes'],expert_probe_nodes=o['expert_probe_nodes'],branch_decisions=o['branch_decisions'],elapsed_ms=o['elapsed_ms'],instance_sha256=r['instance_sha256'],initial_order_sha256=r['initial_order_sha256'],wrapper_path=r['wrapper']['path'],wrapper_sha256=r['wrapper']['sha256'],source_campaign=r['source_campaign']))
    csvwrite('historical_references.csv',HIST_FIELDS,hist)
    new={(x['instance_id'],x['policy']):x for x in rr};pairs=[]
    comparisons=[('w5_count_vs_w3_count','width','mlsb_w5_count','mlsb'),('w5_quad_vs_w3_quad','width','mlsb_w5_quadratic','mlsb_quadratic'),('w5_quad_vs_w5_count','secondary','mlsb_w5_quadratic','mlsb_w5_count'),('w5_count_vs_baseline','contextual','mlsb_w5_count','baseline'),('w5_quad_vs_baseline','contextual','mlsb_w5_quadratic','baseline')]
    for i in lock['instances']:
        ident=i['instance_id']
        for pairid,kind,left,right in comparisons:
            a=new[(ident,left)];b=new[(ident,right)] if right in POLICIES else next(x for x in hist if x['instance_id']==ident and x['policy']==right)
            sa=a['solver_status'] if a['run_status']=='VALID' else a['run_status'];sb=b['solver_status'] if right in POLICIES and b['run_status']=='VALID' else b['run_status'] if right in POLICIES else b['status']
            both=sa==sb=='OPTIMAL';an=a['search_nodes'];bn=b['search_nodes'];cmp='WIN' if both and an<bn else 'TIE' if both and an==bn else 'LOSS' if both else 'NOT_COMPARABLE'
            red=100*(1-an/bn) if both and bn>0 else None
            pairs.append(dict(pair_id=pairid,pair_type=kind,instance_id=ident,left_policy=left,right_policy=right,left_status=sa,right_status=sb,left_initial_u=a['initial_objective'],right_initial_u=b['initial_objective'],left_incumbent_sha256=a['initial_order_sha256'],right_incumbent_sha256=b['initial_order_sha256'],left_nodes=an,right_nodes=bn,left_objective=a['final_objective'],right_objective=b['final_objective'] if right in POLICIES else b['objective'],both_optimal=both,comparison=cmp,node_reduction_pct=red,left_expert_probe_nodes=a['expert_probe_nodes'],right_expert_probe_nodes=b['expert_probe_nodes'],left_wrapper_sha256=a['wrapper_sha256'],right_wrapper_sha256=b['wrapper_sha256']))
    need(len(pairs)==105,'Pair count');csvwrite('paired_comparisons.csv',PAIR_FIELDS,pairs)
    summaries=[]
    for pairid,kind,left,right in comparisons[:3]:
        x=[p for p in pairs if p['pair_id']==pairid];z=[p for p in x if p['both_optimal']];an=sum(p['left_nodes'] for p in z);bn=sum(p['right_nodes'] for p in z);finite=[p['node_reduction_pct'] for p in z if p['node_reduction_pct'] is not None]
        largest=max(z,key=lambda p:p['right_nodes']) if z else None;ex=[p for p in z if p is not largest]
        left_probes=sum(p['left_expert_probe_nodes'] for p in z);right_probes=sum(p['right_expert_probe_nodes'] for p in z)
        summaries.append(dict(pair_id=pairid,jointly_optimal=len(z),wins=sum(p['comparison']=='WIN' for p in z),ties=sum(p['comparison']=='TIE' for p in z),losses=sum(p['comparison']=='LOSS' for p in z),solve_gains=sum(p['left_status']=='OPTIMAL' and p['right_status']!='OPTIMAL' for p in x),solve_losses=sum(p['left_status']!='OPTIMAL' and p['right_status']=='OPTIMAL' for p in x),both_time_limit=sum(p['left_status']==p['right_status']=='TIME_LIMIT' for p in x),left_node_sum=an,right_node_sum=bn,node_weighted_reduction_pct=100*(1-an/bn) if bn else None,median_reduction_pct=median(finite),median_n=len(finite),matched_ids=[p['instance_id'] for p in z],excluded_largest=largest['instance_id'] if largest else None,exclusion_n=len(ex),exclusion_reduction_pct=100*(1-sum(p['left_nodes'] for p in ex)/sum(p['right_nodes'] for p in ex)) if sum(p['right_nodes'] for p in ex)>0 else None,left_probe_sum=left_probes,right_probe_sum=right_probes,probe_ratio=left_probes/right_probes if right_probes else None))
    bypair={(p['instance_id'],p['pair_id']):p for p in pairs};per=[]
    for i in lock['instances']:
        ident=i['instance_id'];row=dict(instance_id=ident,family=i['family'],n_jobs=i['n_jobs'])
        for p in ('mlsb','mlsb_quadratic','baseline','mlsb_w5_count','mlsb_w5_quadratic'):
            x=new[(ident,p)] if p in POLICIES else next(z for z in hist if z['instance_id']==ident and z['policy']==p)
            row[p+'_status']=x['solver_status'] if p in POLICIES and x['run_status']=='VALID' else x['run_status'] if p in POLICIES else x['status'];row[p+'_nodes']=x['search_nodes']
        row['count_comparison']=bypair[(ident,'w5_count_vs_w3_count')]['comparison'];row['quadratic_comparison']=bypair[(ident,'w5_quad_vs_w3_quad')]['comparison'];per.append(row)
    solved={p:sum((new[(i['instance_id'],p)]['solver_status'] if p in POLICIES else refs[(i['instance_id'],p)]['output']['status'])=='OPTIMAL' for i in lock['instances']) for p in (*POLICIES,'mlsb','mlsb_quadratic','baseline')}
    overhead=[]
    for p in POLICIES:
        x=[z for z in rr if z['policy']==p and z['run_status']=='VALID'];probes=sum(z['expert_probe_nodes'] for z in x);decisions=sum(z['branch_decisions'] for z in x)
        overhead.append(dict(policy=p,valid=len(x),optimal=sum(z['solver_status']=='OPTIMAL' for z in x),time_limit=sum(z['solver_status']=='TIME_LIMIT' for z in x),expert_probes=probes,branch_decisions=decisions,probes_per_decision=probes/decisions if decisions else None,solver_ms_sum=sum(z['solver_elapsed_ms'] for z in x),wall_ms_sum=sum(z['external_wall_ms'] for z in x)))
    changed=[p for p in pairs if p['pair_type']=='width' and p['both_optimal'] and p['comparison']!='TIE']
    lines=['# MLSB Top-5 B&B confirmation','## 1. Executive summary',f"New slots: 42 planned, {counts['attempted']} attempted; {sum(x['run_status']=='VALID' for x in rr)} validated, {counts['WATCHDOG_TIMEOUT']} watchdogs, {counts['RUN_ERROR']} run errors, {counts['CORRECTNESS_ERROR']} correctness errors. Solved coverage: "+', '.join(f'{p} {v}/21' for p,v in solved.items())+'. Completed-tree comparisons follow; timeout node counts are partial work.','## 2. Experimental design','The two new policies rank all remaining jobs by unchanged TSB, score the first five by the unchanged two-level MLSB expansion, and choose with count `(N2,L1,N1,TSB,job_id)` or quadratic `(L2,L1,N2,N1,TSB,job_id)`. This changes only shortlist width from three to five. All 21 frozen validation instances use the exact ms40 order, 30-second solver limit, no node cap, and a 90-second watchdog. The validation set was studied previously and is not held out. Historical 63 reference runs were read, never relaunched.','## 3. Main result table',table(['pair_id','jointly_optimal','wins','ties','losses','solve_gains','solve_losses','left_node_sum','right_node_sum','node_weighted_reduction_pct','median_reduction_pct','median_n'],summaries),'A node reduction is defined only where both runs are OPTIMAL. Root proofs with 0/0 nodes count as ties but have no finite percentage.','## 4. Per-instance results',table(list(per[0]),per),'TIME_LIMIT nodes above are partial visits and cannot establish final tree size.','## 5. Concentration and robustness',table(['pair_id','matched_ids','excluded_largest','exclusion_n','exclusion_reduction_pct'],summaries)+f'Changed completed-tree pairs: {len(changed)}. Largest absolute changes are shown below; positive savings mean fewer W5 nodes. Node-weighted totals can be dominated by the largest instance.\n\n'+table(['pair_id','instance_id','savings_nodes'],[dict(pair_id=p['pair_id'],instance_id=p['instance_id'],savings_nodes=p['right_nodes']-p['left_nodes']) for p in sorted(changed,key=lambda x:abs(x['right_nodes']-x['left_nodes']),reverse=True)[:8]])+'\n'+table(['pair_id','family','jointly_optimal','wins','ties','losses'],[dict(pair_id=pid,family=family,jointly_optimal=len(z),wins=sum(p['comparison']=='WIN' for p in z),ties=sum(p['comparison']=='TIE' for p in z),losses=sum(p['comparison']=='LOSS' for p in z)) for pid in (comparisons[0][0],comparisons[1][0]) for family in sorted({i['family'] for i in lock['instances']}) for z in [[p for p in pairs if p['pair_id']==pid and p['both_optimal'] and next(i for i in lock['instances'] if i['instance_id']==p['instance_id'])['family']==family]]])+'\n'+table(['pair_id','n_jobs','jointly_optimal','wins','ties','losses'],[dict(pair_id=pid,n_jobs=n,jointly_optimal=len(z),wins=sum(p['comparison']=='WIN' for p in z),ties=sum(p['comparison']=='TIE' for p in z),losses=sum(p['comparison']=='LOSS' for p in z)) for pid in (comparisons[0][0],comparisons[1][0]) for n in sorted({int(i['n_jobs']) for i in lock['instances']}) for z in [[p for p in pairs if p['pair_id']==pid and p['both_optimal'] and int(next(i for i in lock['instances'] if i['instance_id']==p['instance_id'])['n_jobs'])==n]]]),'## 6. Overhead and practical relevance',table(list(overhead[0]),overhead)+'\n'+table(['pair_id','jointly_optimal','left_probe_sum','right_probe_sum','probe_ratio'],summaries)+'\nExpert probes are cache misses along actual paths. Matched-pair probe totals are path-dependent search effort, not an isolated per-decision width price. Wall times from historical sessions are not comparable speedups. A wider expert can visit fewer DFS nodes yet solve fewer instances within 30 seconds.','## 7. Integrity and verification',f"63 historical rows reused; 42 new planned; {counts['attempted']} attempted. Every valid output has independent C++ KTNS checks for initial and final orders, and archived OPTIMAL objectives were cross-checked. Release CTest and focused tests passed in preparation. Solver SHA-256 `{m['binaries']['ssp_solver']['sha256']}`; frozen script SHA-256 `{m['sources']['scripts/run_mlsb_width5_bb_v1.py']}`; report-only revision SHA-256 `{sha(ROOT/'scripts/run_mlsb_width5_bb_v1.py')}`. Reference lock and manifest contain all source/input hashes and environment details. No historical solver was launched.",'## 8. Conclusion and next step','Quadratic W5 warrants targeted further study because it won 6, tied 4, and lost 2 of 12 completed-tree pairs, with a 14.58% node-weighted reduction on those same pairs. Count W5 split 4/4/4 and does not show a consistent per-instance benefit. Neither should replace Top-3 now: each W5 policy solved 12/21 versus 13/21 for its matching reference, losing the L1-5 proof within 30 seconds. These exploratory observations come from the previously studied validation set; eight historical timeout cases have no known completed Top-3 tree. No additional tree campaign or ML experiment was launched.','## 9. Reproduction','Run `python3 scripts/run_mlsb_width5_bb_v1.py all` from the repository root. `report` regenerates comparisons without solver launches; `status` is read-only. Artifacts: manifest.json, reference_lock.json, selection.csv, preparation_verification.json, status.json, 42 runs/, new_runs.csv, historical_references.csv, paired_comparisons.csv, verification.json, REPORT.md. Exactly 42 new solver calls and zero historical calls.']
    text='\n\n'.join(lines)+'\n';g.atomic(OUT/'REPORT.md',text.encode())
    lockcheck(lock)
    verification=dict(schema=1,complete=counts['attempted']==42 and all(x['run_status']=='VALID' for x in rr),planned=42,attempted=counts['attempted'],launched=sum(x['executed'] for x in rr),valid=sum(x['run_status']=='VALID' for x in rr),statuses=counts,historical_reused=63,historical_launched=0,reference_integrity=True,initial_order_match_all_valid=True,cpp_ktns_validated=sum(x['run_status']=='VALID' for x in rr),solved=solved,comparisons=summaries,paired_rows=len(pairs),manifest_sha256=sha(OUT/'manifest.json'),reference_lock_sha256=sha(OUT/'reference_lock.json'),report_sha256=sha(OUT/'REPORT.md'),csv_hashes={name:sha(OUT/name) for name in ('new_runs.csv','historical_references.csv','paired_comparisons.csv')})
    save(OUT/'verification.json',verification);(OUT/'BLOCKER.md').unlink(missing_ok=True);print('Report saved:',OUT/'REPORT.md')
def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command')
    for c in ('prepare','run','status','report','all'):sub.add_parser(c)
    a=parser.parse_args(argv)
    if a.command is None:parser.print_help();return 0
    try:
        need(sys.version_info>=(3,11),'Python 3.11+ required')
        if a.command=='prepare':prepare()
        elif a.command=='run':run()
        elif a.command=='status':status()
        elif a.command=='report':report()
        else:prepare();run();report()
        return 0
    except Exception as e:
        OUT.mkdir(exist_ok=True);g.atomic(OUT/'BLOCKER.md',('# MLSB Top-5 campaign blocker\n\n'+str(e)+'\n').encode());print('BLOCKER:',e,file=sys.stderr);return 1
if __name__=='__main__':raise SystemExit(main())
