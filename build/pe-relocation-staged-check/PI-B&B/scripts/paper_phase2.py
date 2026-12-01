"""Phase 2 implementation behind run_paper_pi_oracle_phased_v1.py --phase 2."""
from __future__ import annotations
import collections,csv,hashlib,json,os,random,statistics,subprocess,sys,time
from pathlib import Path
import run_paper_pi_oracle_phased_v1 as base
ROOT=base.ROOT
OUT=ROOT/'results/paper_pi_oracle_phased_v1/phase_2'
EXE=base.EXE
need,sha,read,save=base.need,base.sha,base.read,base.save
SETTINGS=dict(full_original_n=[11,12],remaining_n=[9,10],m_offset=3,c=4,seed_base=4902026,seed_offset=500000,synth_scan_max=500,synth_group_seconds=480,parent_max=24,parent_seconds=720,parent_cert_seconds=60,capture_nodes=30000,capture_seconds=30,prefix_limit=100,prefix_seconds=10,fallback_seconds=300,baseline_min=20,oracle_seconds=2700,memo_entries=10000000,phase_seconds=21600,HGS_seed=42,external_watchdog_extra=90)
def relative(path):return Path(path).relative_to(ROOT).as_posix()
def jsonl(path,rows):base.util.atomic(path,(''.join(json.dumps(r,sort_keys=True,allow_nan=False)+'\n' for r in rows)).encode())
def csvsave(name,rows):
 fields=list(dict.fromkeys(k for r in rows for k in r)) if rows else ['status']
 base.util.atomic(OUT/name,base.util.csv_bytes(fields,rows))
def verify_hashes(files):
 for path,h in files.items():need((ROOT/path).is_file() and sha(ROOT/path)==h,'Protected/frozen file changed: '+path)
def source_hashes():
 paths=[ROOT/'CMakeLists.txt',ROOT/'CODEX_SSP_PAPER_ORACLE_PHASE2_CORRECTIONS_AND_PILOT.md',ROOT/'scripts/run_paper_pi_oracle_phased_v1.py',Path(__file__),ROOT/'tests/test_paper_ssp.py',ROOT/'tests/test_paper_phase2.py',ROOT/'src/instance.cpp',ROOT/'src/instance.hpp',ROOT/'src/diagnostic_json.hpp']+list((ROOT/'src/paper_ssp').glob('*.hpp'))+list((ROOT/'src/paper_ssp').glob('*.cpp'))
 return {relative(p):sha(p) for p in paths}
def refcheck():
 lock=read(OUT/'reference_lock.json');verify_hashes(lock['protected_files']);return lock
def clock_start():
 path=OUT/'phase_clock.json'
 if not path.exists():save(path,dict(start_epoch=time.time(),limit_seconds=21600))
def phase_remaining():
 path=OUT/'phase_clock.json'
 return max(0.,21600-(time.time()-read(path)['start_epoch'])) if path.exists() else 21600.
def launch(request,seconds):
 seconds=max(0.,min(seconds,phase_remaining()));req=dict(request,seconds=seconds,memo_limit=10000000);started=base.util.now();begin=time.perf_counter();process=subprocess.Popen([str(EXE)],cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True);payload=json.dumps(req)+'\n';limit=base.memory_limit();peak=0;reason=None
 while True:
  peak=max(peak,base.peak_rss(process) or 0)
  if peak>limit:reason='MEMORY_LIMIT'
  if time.perf_counter()-begin>seconds+90:reason='WATCHDOG_TIMEOUT'
  if reason:
   process.kill();stdout,stderr=process.communicate();output=dict(status=reason,tree_nodes=None);break
  try:stdout,stderr=process.communicate(input=payload,timeout=.2);break
  except subprocess.TimeoutExpired:payload=None
 peak=max(peak,base.peak_rss(process) or 0)
 if not reason:
  try:output=json.loads(stdout)
  except ValueError:output=dict(status='RUN_ERROR',tree_nodes=None,error='Invalid/missing JSON')
  if process.returncode not in (0,2):output=dict(status='RUN_ERROR',tree_nodes=None,error=stdout+stderr)
 return dict(schema_version=1,request=req,argv=[str(EXE)],cwd=str(ROOT),started_utc=started,ended_utc=base.util.now(),exit_code=process.returncode,stdout=stdout,stderr=stderr,output=output,external_seconds=time.perf_counter()-begin,peak_RSS=peak,memory_limit_bytes=limit,binary_sha256=sha(EXE))
def sealed_save(path,wrapper):
 need(not path.exists(),'Refusing to overwrite attempted slot '+str(path));wrapper=dict(wrapper);wrapper['payload_sha256']=base.util.digest(wrapper);save(path,wrapper)
def load_wrapper(path):
 w=read(path);copy=dict(w);h=copy.pop('payload_sha256',None);need(h==base.util.digest(copy),'Corrupt wrapper '+str(path))
 if w['output']['status']=='COMPLETE':need(json.loads(w['stdout'])==w['output'] and w['exit_code']==0,'Saved stdout/status mismatch '+str(path))
 return w
def evidence(path,request,seconds):
 if path.exists():
  w=load_wrapper(path);need(all(w['request'].get(k)==v for k,v in request.items()),'Saved screening request mismatch '+str(path));need(w['binary_sha256']==sha(EXE),'Screening binary changed');return w
 w=launch(request,seconds);sealed_save(path,w);return load_wrapper(path)
def jobs_from_ssp(path):
 lines=Path(path).read_text().splitlines();need(lines[0]=='SSP1','Unexpected normalized parser format');n,m,c=map(int,lines[1].split());jobs=[[t for t,v in enumerate(map(int,line.split())) if v] for line in lines[2:]];need(len(jobs)==n,'Instance dimension mismatch');return n,m,c,jobs
def verify_solution(output,state):
 order=output.get('optimal_order');need(isinstance(order,list) and sorted(order)==list(range(state['original_n'])),'Invalid solution permutation')
 cost=base.independent_ktns(list(map(set,state['jobs'])),state['m'],state['c'],order);need(cost==output['objective'],'Independent KTNS objective mismatch');return cost
def conformance():
 return '''# Phase 2 conformance and source audit

Sources: [PI/PE/C-B&B paper, v1](https://arxiv.org/html/2609.03219v1); [HGS paper](https://arxiv.org/pdf/1910.10021); [HGS public repository](https://github.com/jordanamecler/HGS-SSP). The inspected repository listing has no explicit license; no author source was copied or linked. This is an independent implementation from the published algorithm, labeled INDEPENDENT_PAPER_CONFORMANT, not author-code reproduction.

PI retains the two-job seed, exact L1/L2/L3, numeric-ID tie rules and increasing insertion positions. Residual requests retain the full original instance and ordered prefix. IGA and KTNS are checked against magazine DP and exhaustive tiny SSP tests. The oracle counts logical unmemoized DFS tree visits with checked uint64 arithmetic; ordered vectors identify memo states in a fixed-instance/fixed-U context.

HGS uses population 20, offspring allowance 40, elite rank parameter 10 and three nearest neighbors for diversity, as documented in the public defaults. It implements binary tournaments, OX, random first-improvement 2-opt/relocate/swap, zero-block tie costs and broken-pairs diversity, clone-first survivor removal and diversification. Every generated candidate and tested move receives an IGA primary cost, independently checked against KTNS. The PI-H incumbent is injected once; other initial members are random before education. The verified public main.cpp termination is min(20*n,1000) iterations without primary improvement; no 1-second fallback was used.

Differences from author source: C++ mt19937 seed 42 (user experimental choice); stable numeric tie rules; mathematical broken-pairs distance and interior zero blocks from the paper rather than reproducing incidental source loop bounds. KTNS has a deterministic next-use/tool-ID tie rule. The set-based IGA implements the interval algorithm without claiming the author's O(cn) storage layout. These differences do not supply exact certificates.

C-B&B follows PE preliminary, PI-H preliminary, HGS only if PI-H times out, then final PE when ub-(m-c)<=4 and final PI otherwise. Delta=4 and preliminary wall budget 0.001s are fixed. Feasible input-order initialization replaces infinity without changing valid exact certification. Heuristics update upper bounds only. A completed exact preliminary run or exact final traversal can certify optimality; unsafe PI-H pruning never supplies a global certificate. Preprocessing and final proof counters are separate. Clock resolution can affect which preliminary path occurs.

REGRESSION_CHANGE: PE now holds its reference incumbent order fixed throughout a traversal, as the paper specifies; Phase 1 used the evolving incumbent at each node for that reference. Phase 1 artifacts are preserved; all four saved PI/oracle counts and Q vectors are unchanged in regression tests. No Phase 1 scientific run was repeated.

Sampling correction authorized by the user: full synthetic n=11 and n=12, m=n+3, c=4, RNG seed 4902026+10007*n+500000; the two-job root leaves 9/10 remaining. Four benchmark residual slots remain unchanged. Oracle ceiling 2700 seconds per case. No case is replaced after oracle results or a timeout. Only Phase 2 is authorized.

The old Phase 1 task MD is no longer present at the root; its frozen SHA remains in the Phase 1 manifest and its instructions were read in the preceding task. The present corrected plan and Phase 1 raw records are used; no old catalog or result file was reconstructed or modified.
'''
def prechecked():
 m=read(OUT/'manifest.json');need(m['phase']==2 and m['settings']==SETTINGS,'Phase 2 settings mismatch');verify_hashes(m['sources']);verify_hashes(read(OUT/'reference_lock.json')['protected_files']);need(sha(EXE)==m['binary_sha256'],'Frozen paper binary changed');lock=read(OUT/'selection.lock.json');verify_hashes(lock['files']);need(sha(OUT/'selection.lock.json')==m['selection_lock_sha256'],'Selection lock changed');return m
def synthetic_stream(remaining,quota,kind,progress,audit,deadline):
 n=remaining+2;key=str(n);stream=progress.setdefault('streams',{}).setdefault(key,dict(next_index=0,accepted=[]))
 rng=random.Random(4902026+10007*n+500000)
 for idx in range(stream['next_index']):
  for j in range(n):rng.sample(range(n+3),rng.randint(2,4))
 added=[]
 while len(added)<quota and stream['next_index']<500 and time.time()<deadline and phase_remaining()>0:
  idx=stream['next_index'];stream['next_index']+=1;jobs=[sorted(rng.sample(range(n+3),rng.randint(2,4))) for _ in range(n)]
  ident=f'phase2_full_n{n}_candidate{idx:03d}';record=dict(instance_id=ident,original_n=n,remaining_n=remaining,m=n+3,c=4,jobs=jobs,candidate_index=idx,status='PENDING');audit.append(record);jsonl(OUT/'candidate_audit_phase2.jsonl',audit);save(OUT/'screening_progress.json',progress)
  if set().union(*map(set,jobs))!=set(range(n+3)):record['status']='UNUSED_TOOL';continue
  path=OUT/'instances'/(ident+'.ssp');base.write_instance(path,list(map(set,jobs)),n+3,4)
  state=dict(record,path=relative(path),source_type=kind,source_family='SYNTHETIC',source_instance=ident,instance_sha256=sha(path));screenstart=time.time();candidate_deadline=min(deadline,screenstart+90)
  certificate_path=OUT/'screening'/(ident+'__certificate.json');w=evidence(certificate_path,dict(instance=str(path),mode='paper_pi'),max(0.,candidate_deadline-time.time()));o=w['output'];record['certificate_path']=relative(certificate_path)
  if o['status']!='COMPLETE':record['status']='UNCERTIFIED';continue
  U=verify_solution(o,state);prefix=o['original_seed'];record.update(U=U,prefix=prefix)
  fixedpath=OUT/'screening'/(ident+'__fixed.json');f=evidence(fixedpath,dict(instance=str(path),mode='fixed',prefix=prefix,U=U,order=o['optimal_order']),max(0.,candidate_deadline-time.time()));record['fixed_path']=relative(fixedpath);v=f['output']
  if v['status']!='COMPLETE':record['status']='PREFIX_SCREEN_INCOMPLETE';continue
  record.update(baseline_nodes=v['tree_nodes'],root_bounds=v['root_bounds'])
  if v['root_proof']:record['status']='ROOT_PROOF_NO_BRANCH_LABEL';continue
  if v['tree_nodes']<20:record['status']='BASELINE_BELOW_THRESHOLD';continue
  record['status']='ACCEPTED';state.pop('status',None);state.update(U=U,optimal_order=o['optimal_order'],prefix=prefix,prefix_length=2,prefix_sha256=base.util.digest(prefix),original_seed=prefix,root_bounds=v['root_bounds'],baseline_nodes=v['tree_nodes'],certificate_path=relative(certificate_path),certificate_sha256=sha(certificate_path),selection_reason='First eligible candidate in corrected deterministic stream');added.append(state);stream['accepted'].append(ident);print('Selected',ident,'remaining',remaining,'V_PI',v['tree_nodes'],flush=True)
  jsonl(OUT/'candidate_audit_phase2.jsonl',audit);save(OUT/'screening_progress.json',progress)
 jsonl(OUT/'candidate_audit_phase2.jsonl',audit);save(OUT/'screening_progress.json',progress);return added
def parent_screen(selected,progress):
 audit=[];start=time.time();deadline=start+720;priority={'Yanasse':0,'Crama':1,'Catanzaro':2};catalog=base.util.csv_read(ROOT/'data/catalog.csv');pool=sorted((i for i in catalog if i['family'] in priority and int(i['n_jobs'])==15),key=lambda i:(priority[i['family']],i['normalized_path'],i['instance_id']));seen=set();inspected=0
 for parent in pool:
  if inspected>=24 or time.time()>=deadline or phase_remaining()<=0:break
  path=ROOT/parent['normalized_path'];h=sha(path)
  if h in seen:continue
  seen.add(h);inspected+=1;ident=parent['instance_id'];n,m,c,jobs=jobs_from_ssp(path);record=dict(parent_id=ident,family=parent['family'],path=relative(path),instance_sha256=h,original_n=n,m=m,c=c,status='PENDING',prefix_screens=[]);audit.append(record);jsonl(OUT/'parents_audit.jsonl',audit)
  proofpath=OUT/'screening'/(ident+'__certificate.json');w=evidence(proofpath,dict(instance=str(path),mode='paper_pi'),min(60,max(0.,deadline-time.time())));record['certificate_path']=relative(proofpath);o=w['output']
  if o['status']!='COMPLETE':record['status']='PARENT_UNCERTIFIED';continue
  state=dict(original_n=n,m=m,c=c,jobs=jobs);U=verify_solution(o,state);record.update(U=U,optimal_order=o['optimal_order'],status='CERTIFIED')
  capturepath=OUT/'screening'/(ident+'__capture.json');capture=evidence(capturepath,dict(instance=str(path),mode='capture',U=U,order=o['optimal_order']),min(30,max(0.,deadline-time.time())));record['capture_path']=relative(capturepath)
  for prefix_index,row in enumerate(capture['output'].get('captures',[])):
   if time.time()>=deadline or phase_remaining()<=0:break
   remaining=row['remaining_n']
   if sum(i['source_type']=='BENCH_RESIDUAL' and i['remaining_n']==remaining for i in selected)>=2:continue
   if any(i['source_type']=='BENCH_RESIDUAL' and i['remaining_n']==remaining and i['source_instance']==ident for i in selected):continue
   if sum(x['remaining_n']==remaining for x in record['prefix_screens'])>=100:continue
   prefix=row['prefix'];case=f"phase2_residual_n{remaining}_{parent['family']}_{ident}_p{prefix_index:06d}";fixedpath=OUT/'screening'/(case+'__fixed.json');f=evidence(fixedpath,dict(instance=str(path),mode='fixed',prefix=prefix,U=U,order=o['optimal_order']),min(10,max(0.,deadline-time.time())));v=f['output'];entry=dict(remaining_n=remaining,prefix=prefix,prefix_index=prefix_index,visit_index=row['visit_index'],fixed_path=relative(fixedpath),status='PREFIX_SCREEN_INCOMPLETE' if v['status']!='COMPLETE' else 'ROOT_PROOF' if v['root_proof'] else 'BASELINE_BELOW_THRESHOLD' if v['tree_nodes']<20 else 'ACCEPTED');record['prefix_screens'].append(entry)
   if entry['status']!='ACCEPTED':continue
   # Keep the original full instance; never strip/reindex its prefix or tools.
   selected.append(dict(instance_id=case,source_type='BENCH_RESIDUAL',source_family=parent['family'],source_instance=ident,path=relative(path),instance_sha256=h,original_n=n,m=m,c=c,jobs=jobs,U=U,optimal_order=o['optimal_order'],original_seed=o['original_seed'],prefix=prefix,prefix_length=len(prefix),prefix_sha256=base.util.digest(prefix),remaining_n=remaining,root_bounds=v['root_bounds'],baseline_nodes=v['tree_nodes'],certificate_path=relative(proofpath),certificate_sha256=sha(proofpath),selection_reason='First qualifying captured prefix in original PI DFS order'))
   print('Selected residual',case,'V_PI',v['tree_nodes'],flush=True)
  jsonl(OUT/'parents_audit.jsonl',audit);save(OUT/'screening_progress.json',progress)
  if all(sum(i['source_type']=='BENCH_RESIDUAL' and i['remaining_n']==r for i in selected)>=2 for r in (9,10)):break
 jsonl(OUT/'parents_audit.jsonl',audit);return dict(parents_inspected=inspected,seconds=time.time()-start,selected_residual=sum(i['source_type']=='BENCH_RESIDUAL' for i in selected))
def prepare():
 OUT.mkdir(parents=True,exist_ok=True)
 if (OUT/'manifest.json').exists():prechecked();print('Phase 2 preparation verified.');return
 need((OUT/'reference_lock.json').exists(),'Missing initial pre-edit reference lock');ref=refcheck()
 for folder in ('instances','runs','screening'):(OUT/folder).mkdir(exist_ok=True)
 # Archive the new source audit before tests; legacy source identities are independent of paper-mode changes.
 protected_code={p:h for p,h in ref['initial_sources'].items() if not p.startswith('src/paper_ssp/') and p!='scripts/run_paper_pi_oracle_phased_v1.py'};verify_hashes(protected_code)
 save(OUT/'implementation_audit.json',dict(initial_sources=ref['initial_sources'],current_sources=source_hashes(),allowed_changes=['src/paper_ssp/','scripts/run_paper_pi_oracle_phased_v1.py','scripts/paper_phase2.py','tests/test_paper_phase2.py'],legacy_source_hashes_unchanged=True))
 tests=[base.checked(c) for c in (['cmake','-S','.','-B','build','-DCMAKE_BUILD_TYPE=Release'],['cmake','--build','build','--config','Release','-j','4'],['ctest','--test-dir','build','-C','Release','--output-on-failure','--timeout','60'],[sys.executable,'-m','unittest','discover','-s','tests','-p','test_paper_ssp.py','-v'],[sys.executable,'-m','unittest','discover','-s','tests','-p','test_paper_phase2.py','-v'])]
 save(OUT/'tests.json',dict(passed=True,tests=tests,test_fixtures_only=True,phase1_scientific_reruns=0));clock_start();progress=dict(streams={},selected=[]);audit=[]
 for remaining in (9,10):progress['selected'].extend(synthetic_stream(remaining,1,'FULL_SYNTH',progress,audit,time.time()+480));save(OUT/'screening_progress.json',progress)
 parent_summary=parent_screen(progress['selected'],progress)
 deadline=time.time()+300
 for remaining in (9,10):
  missing=3-sum(i['remaining_n']==remaining for i in progress['selected'])
  if missing>0:progress['selected'].extend(synthetic_stream(remaining,missing,'SYNTH_FALLBACK',progress,audit,deadline))
 selected=sorted(progress['selected'],key=lambda i:(i['remaining_n'],0 if i['source_type']=='FULL_SYNTH' else 1 if i['source_type']=='BENCH_RESIDUAL' else 2,progress['selected'].index(i)))
 need(len(selected)<=6,'More than six selected cases')
 for i in selected:need(i['original_n']-len(i['prefix'])==i['remaining_n'] and i['remaining_n'] in (9,10),'Remaining-job context mismatch')
 for remaining in (9,10):
  parents=[i['source_instance'] for i in selected if i['remaining_n']==remaining and i['source_type']=='BENCH_RESIDUAL'];need(len(parents)==len(set(parents)),'Duplicate parent within group')
 for i in selected:
  if i['source_type']=='BENCH_RESIDUAL':
   archived=OUT/'instances'/(i['source_instance']+'.ssp')
   if not archived.exists():base.util.atomic(archived,(ROOT/i['path']).read_bytes())
   need(sha(archived)==i['instance_sha256'],'Archived full parent differs');i['archived_input_path']=relative(archived)
 save(OUT/'selection_phase2.json',dict(phase=2,target=6,settings=SETTINGS,correction='Full original synthetic n=11/12, root length 2, remaining 9/10; no timeout replacement',instances=selected,parent_summary=parent_summary,shortfall=6-len(selected)))
 jsonl(OUT/'selected_states.jsonl',selected);jsonl(OUT/'candidate_audit_phase2.jsonl',audit);base.util.atomic(OUT/'PAPER_CONFORMANCE_PHASE2.md',conformance().encode())
 files=[OUT/name for name in ('selection_phase2.json','selected_states.jsonl','candidate_audit_phase2.jsonl','parents_audit.jsonl','PAPER_CONFORMANCE_PHASE2.md')]+[ROOT/i['path'] for i in selected]+[ROOT/i['certificate_path'] for i in selected]+[ROOT/i['archived_input_path'] for i in selected if 'archived_input_path' in i]
 save(OUT/'selection.lock.json',dict(phase=2,oracle_calls_before_freeze=0,files={relative(p):sha(p) for p in files},selected_ids=[i['instance_id'] for i in selected],settings=SETTINGS))
 refcheck();save(OUT/'manifest.json',dict(schema_version=1,phase=2,settings=SETTINGS,sources=source_hashes(),binary_sha256=sha(EXE),reference_lock_sha256=sha(OUT/'reference_lock.json'),selection_lock_sha256=sha(OUT/'selection.lock.json'),tests_sha256=sha(OUT/'tests.json'),environment=base.util.environment(),phase1_reexecuted=False,scientific_oracles_planned=len(selected),test_oracles_separate=True));prechecked();print('Phase 2 selection frozen:',len(selected),'cases. No selected oracle executed.',flush=True)
def validate_state_output(state,mode,w):
 need(w['request']['instance']==str(ROOT/state['path']),'Wrong original instance request')
 o=w['output']
 if mode in ('fixed','oracle','frozen_dfs'):
  need(w['request']['prefix']==state['prefix'] and w['request']['U']==state['U'] and w['request']['order']==state['optimal_order'],'Wrong frozen prefix/U/incumbent')
  if o['status']=='COMPLETE':
   need(o['prefix']==state['prefix'] and o['original_seed']==state['original_seed'] and o['original_n']==state['original_n'] and o['remaining_n']==state['remaining_n'],'Residual context was altered')
   need(o['objective']==state['U'],'Frozen incumbent mutated')
   if mode in ('fixed','oracle'):need(o['root_bounds']==state['root_bounds'] and not o['root_proof'],'Changed bound/root proof')
   need(type(o['tree_nodes']) is int and o['tree_nodes']>0,'Invalid completed active-tree count')
   if mode in ('fixed','frozen_dfs'):need(o['tree_nodes']==state['baseline_nodes'],'Comparator regression against selection')
   if mode=='oracle':
    need(o['tree_nodes']<=state['baseline_nodes'],'CORRECTNESS_ERROR: oracle worse than frozen PI')
    q=o['Q'];remaining=set(range(state['original_n']))-set(state['prefix']);need({x['job'] for x in q}==remaining and len(q)==len(remaining),'Missing/duplicate root candidate Q')
    need(min(x['cost'] for x in q)==o['tree_nodes'] and all(x['cost']>=o['tree_nodes'] for x in q),'Invalid candidate minimum')
    labels={tuple(r['prefix']):r for r in o['exact_labels']};need(len(labels)==o['label_states'],'Duplicate label states')
    for prefix,row in labels.items():
     need(len(prefix)==len(set(prefix)) and set(prefix)<=set(range(state['original_n'])),'Invalid internal state')
     need(tuple(j for j in prefix if j in set(state['prefix']))==tuple(state['prefix']),'Internal label lost ordered parent prefix')
     need(len(row['Q'])==state['original_n']-len(prefix),'Incomplete internal candidate Q')
     for candidate in row['Q']:
      j=candidate['job'];need(j not in prefix,'Scheduled candidate in Q');expected=1+sum(labels.get(prefix[:k]+(j,)+prefix[k:],dict(value=1))['value'] for k in range(len(prefix)+1));need(candidate['cost']==expected,'Independent Q recursion arithmetic mismatch')
     best=min(row['Q'],key=lambda x:(x['cost'],x['job']));need(row['value']==best['cost'] and row['winning_job']==best['job'],'Wrong exact label argmin')
 return True
def scientific_slot(state,mode,m):
 suffix={'fixed':'frozen_pi','frozen_dfs':'frozen_dfs','oracle':'oracle'}[mode];path=OUT/'runs'/(state['instance_id']+'_'+suffix+'.json');req=dict(instance=str(ROOT/state['path']),mode=mode,prefix=state['prefix'],U=state['U'],order=state['optimal_order'])
 if path.exists():w=load_wrapper(path)
 else:
  if phase_remaining()<=0:w=dict(schema_version=1,request=req,output={'status':'NOT_RUN_PHASE_CAP'},binary_sha256=m['binary_sha256'],peak_RSS=None,external_seconds=0)
  else:w=launch(req,2700 if mode=='oracle' else 300)
  w.update(case_id=state['instance_id'],instance_sha256=state['instance_sha256'],prefix_sha256=state['prefix_sha256'],selection_lock_sha256=m['selection_lock_sha256']);sealed_save(path,w);w=load_wrapper(path)
 need(w['binary_sha256']==m['binary_sha256'] and w['instance_sha256']==state['instance_sha256'] and w['prefix_sha256']==state['prefix_sha256'] and w['selection_lock_sha256']==m['selection_lock_sha256'],'Scientific wrapper provenance changed');validate_state_output(state,mode,w)
 return w
def run():
 m=prechecked();states=read(OUT/'selection_phase2.json')['instances']
 # Each oracle is attempted at most once, only after its complete baseline and independent frozen DFS agree.
 for state in states:
  prechecked();b=scientific_slot(state,'fixed',m);d=scientific_slot(state,'frozen_dfs',m)
  if b['output']['status']!='COMPLETE' or d['output']['status']!='COMPLETE':
   print('Comparator incomplete; oracle not launched:',state['instance_id'],flush=True);continue
  w=scientific_slot(state,'oracle',m);print(state['instance_id'],'oracle',w['output']['status'],w['output'].get('tree_nodes'),'elapsed',w.get('external_seconds'),flush=True)
 # Whole-instance context is kept separate; benchmark parents have one CBB execution each.
 sources={}
 for state in states:sources.setdefault(state['instance_sha256'],state)
 for h,state in sources.items():
  modes=('paper_cbb',) if state['source_type']=='BENCH_RESIDUAL' else ('paper_pi','paper_pe','paper_cbb')
  for mode in modes:
   prechecked();path=OUT/'runs'/('context_'+h[:16]+'_'+mode+'.json');req=dict(instance=str(ROOT/state['path']),mode=mode)
   if path.exists():w=load_wrapper(path)
   else:
    w=launch(req,180) if phase_remaining()>0 else dict(request=req,output={'status':'NOT_RUN_PHASE_CAP'},binary_sha256=m['binary_sha256'],external_seconds=0,peak_RSS=None)
    w.update(source_instance=state['source_instance'],instance_sha256=h,selection_lock_sha256=m['selection_lock_sha256']);sealed_save(path,w);w=load_wrapper(path)
   need(w['binary_sha256']==m['binary_sha256'] and w['instance_sha256']==h,'Context provenance')
   if w['output']['status']=='COMPLETE':
    need(verify_solution(w['output'],state)==state['U'],'Context disagrees with certified optimum')
    if mode=='paper_cbb':need(w['output']['valid_global_lb']==state['U'],'CBB lacks valid exact certificate')
   print('Context',state['source_instance'],mode,w['output']['status'],flush=True)
def status():
 if not (OUT/'manifest.json').exists():print('Phase 2 not frozen.');return
 prechecked();states=read(OUT/'selection_phase2.json')['instances'];print('Phase 2 target 6; selected',len(states))
 for state in states:
  print(state['instance_id'],{mode:load_wrapper(path)['output']['status'] if (path:=OUT/'runs'/(state['instance_id']+'_'+mode+'.json')).exists() else 'NOT_RUN' for mode in ('frozen_pi','frozen_dfs','oracle')})
def table(rows,fields=None):
 if not rows:return 'No rows.\n'
 fields=fields or list(rows[0])
 def fmt(x):return 'N/A' if x is None else f'{x:.2f}' if isinstance(x,float) else str(x).replace('|','\\|').replace('\n',' ')
 return '| '+' | '.join(fields)+' |\n| '+' | '.join('---' for _ in fields)+' |\n'+'\n'.join('| '+' | '.join(fmt(row.get(k)) for k in fields)+' |' for row in rows)+'\n'
def report():
 m=prechecked();selection=read(OUT/'selection_phase2.json');states=selection['instances'];pairs=[];candidates=[];context=[];coverage=[];hashes={}
 for state in states:
  results={}
  for suffix,mode in (('frozen_pi','fixed'),('frozen_dfs','frozen_dfs'),('oracle','oracle')):
   path=OUT/'runs'/(state['instance_id']+'_'+suffix+'.json')
   if path.exists():
    w=load_wrapper(path);need(w['binary_sha256']==m['binary_sha256'] and w['instance_sha256']==state['instance_sha256'] and w['prefix_sha256']==state['prefix_sha256'],'Result provenance');validate_state_output(state,mode,w);hashes[relative(path)]=sha(path)
   else:w=dict(output={'status':'NOT_RUN'},external_seconds=0,peak_RSS=None)
   results[suffix]=w;coverage.append(dict(case_id=state['instance_id'],mode=suffix,status=w['output']['status'],remaining_n=state['remaining_n'],source_type=state['source_type']))
  b=results['frozen_pi']['output'];o=results['oracle']['output'];d=results['frozen_dfs']['output'];complete=b['status']==o['status']==d['status']=='COMPLETE'
  status='COMPLETE' if complete else 'ORACLE_TIME_LIMIT' if o['status']=='TIME_LIMIT' else 'ORACLE_MEMORY_LIMIT' if o['status']=='MEMORY_LIMIT' else 'INCOMPLETE'
  q=o.get('Q',[]) if complete else [];best=min(q,key=lambda x:(x['cost'],x['job'])) if q else None
  for x in q:candidates.append(dict(case_id=state['instance_id'],job=x['job'],Q=x['cost'],is_argmin=x['cost']==best['cost'],chosen=x['job']==best['job']))
  pairs.append(dict(case_id=state['instance_id'],source_type=state['source_type'],source_family=state['source_family'],source_instance=state['source_instance'],original_n=state['original_n'],remaining_n=state['remaining_n'],prefix_length=state['prefix_length'],prefix_sha256=state['prefix_sha256'],m=state['m'],c=state['c'],U=state['U'],LB=state['root_bounds'][3],V_PI=b['tree_nodes'] if complete else None,V_opt=o['tree_nodes'] if complete else None,absolute_savings=b['tree_nodes']-o['tree_nodes'] if complete else None,reduction_pct=100*(1-o['tree_nodes']/b['tree_nodes']) if complete else None,PI_first_job=o.get('PI_first_job'),optimal_job=best['job'] if best else None,Q_vector=json.dumps(q,sort_keys=True) if complete else None,optimal_argmin_ties=sum(x['cost']==best['cost'] for x in q) if best else None,oracle_seconds=results['oracle'].get('external_seconds'),DP_states=o.get('unique_DP_states'),correlated_internal_labels=o.get('label_states'),bound_evaluations=o.get('bound_evals'),MST_evaluations=o.get('MST_evals'),cache_hits=o.get('cache_hits'),peak_RSS=results['oracle'].get('peak_RSS'),status=status,oracle_raw_status=o['status'],proof_provenance=state['certificate_path']))
 sources={}
 for state in states:sources.setdefault(state['instance_sha256'],state)
 for h,state in sources.items():
  if state['source_type']=='BENCH_RESIDUAL':
   certificate=load_wrapper(ROOT/state['certificate_path']);out=certificate['output'];need(out['status']=='COMPLETE' and verify_solution(out,state)==state['U'],'Parent certification invalid');context.append(dict(source=state['source_instance'],source_type='BENCH_PARENT',mode='paper_pi_certificate_reused',status=out['status'],objective=out['objective'],tree_nodes=out['tree_nodes'],preprocessing_nodes=None,proof_nodes=out['tree_nodes'],elapsed_seconds=certificate['external_seconds'],hgs_invoked=False,conformance_status='PAPER_PI'))
  for mode in (('paper_cbb',) if state['source_type']=='BENCH_RESIDUAL' else ('paper_pi','paper_pe','paper_cbb')):
   path=OUT/'runs'/('context_'+h[:16]+'_'+mode+'.json')
   if not path.exists():context.append(dict(source=state['source_instance'],source_type=state['source_type'],mode=mode,status='NOT_RUN'));continue
   w=load_wrapper(path);o=w['output'];hashes[relative(path)]=sha(path)
   if o['status']=='COMPLETE':need(verify_solution(o,state)==state['U'],'Context solution/proof mismatch')
   context.append(dict(source=state['source_instance'],source_type=state['source_type'],mode=mode,status=o['status'],objective=o.get('objective'),tree_nodes=o.get('tree_nodes'),preprocessing_nodes=o.get('preprocessing_nodes'),proof_nodes=o.get('proof_nodes') if mode=='paper_cbb' else o.get('tree_nodes'),elapsed_seconds=w['external_seconds'],hgs_invoked=o.get('hgs_invoked'),conformance_status=o.get('conformance_status','PAPER_PI_PE')))
 audit=[json.loads(line) for line in (OUT/'candidate_audit_phase2.jsonl').read_text().splitlines()];parents=[json.loads(line) for line in (OUT/'parents_audit.jsonl').read_text().splitlines()]
 screening=[dict(kind='SYNTHETIC',original_n=n,count=sum(a['original_n']==n for a in audit),statuses=json.dumps(dict(collections.Counter(a['status'] for a in audit if a['original_n']==n)),sort_keys=True)) for n in (11,12)]+[dict(kind='PARENTS',original_n=15,count=len(parents),statuses=json.dumps(dict(collections.Counter(a['status'] for a in parents)),sort_keys=True))]
 for name,rows in (('paired_oracle_results.csv',pairs),('per_candidate_Q.csv',candidates),('full_instance_context.csv',context),('coverage.csv',coverage),('screening_summary.csv',screening)):csvsave(name,rows)
 completed=[p for p in pairs if p['status']=='COMPLETE'];reductions=[p['reduction_pct'] for p in completed];wins=sum(p['absolute_savings']>0 for p in completed);median=statistics.median(reductions) if reductions else None;total_seconds=sum(p['oracle_seconds'] or 0 for p in pairs);solved_seconds=sum(p['oracle_seconds'] or 0 for p in completed)
 verdict='STRONG_PROMISE' if len(completed)>=4 and median>=20 and wins>=3 else 'SOME_PROMISE' if len(completed)>=3 and wins>=2 else 'WEAK_ON_SAMPLE' if len(completed)>=4 and median<5 and wins<=1 else 'INCONCLUSIVE'
 summary=dict(target=6,selected=len(states),FULL_SYNTH=sum(s['source_type']=='FULL_SYNTH' for s in states),BENCH_RESIDUAL=sum(s['source_type']=='BENCH_RESIDUAL' for s in states),SYNTH_FALLBACK=sum(s['source_type']=='SYNTH_FALLBACK' for s in states),certified=len(states),matched_active_pairs=len(completed),wins=wins,ties=len(completed)-wins,losses=0,median_reduction_pct=median,mean_reduction_pct=statistics.mean(reductions) if reductions else None,aggregate_reduction_pct=100*(1-sum(p['V_opt'] for p in completed)/sum(p['V_PI'] for p in completed)) if completed else None,largest_reduction_pct=max(reductions,default=None),missing_slots=6-len(states),censored_pairs=len(states)-len(completed),oracle_total_seconds=total_seconds,DP_states=sum(p['DP_states'] or 0 for p in pairs),full_evaluated_states=len(completed),correlated_internal_labels=sum(p['correlated_internal_labels'] or 0 for p in completed),seconds_per_completed_full_state=solved_seconds/len(completed) if completed else None,interpretation=verdict)
 p1=read(ROOT/'results/paper_pi_oracle_phased_v1/phase_1/verification.json')['summary'];scale=[dict(phase=1,remaining_jobs='4-5 at full root',completed=p1['completed_nontrivial_pairs'],native_seconds=p1['oracle_seconds'],note='Phase 1 native time and correlated internal labels; no independent label-rate extrapolation'),dict(phase=2,remaining_jobs='9-10',completed=len(completed),native_seconds=sum((load_wrapper(OUT/'runs'/(p['case_id']+'_oracle.json'))['output'].get('elapsed_seconds') or 0) for p in completed),note='Phase 2 reported oracle times include process/JSON overhead in main table')]
 best=max(completed,key=lambda p:p['reduction_pct']) if completed else None;worst=min(completed,key=lambda p:p['reduction_pct']) if completed else None
 text='# Phase 2: exact PI proof-tree branching pilot\n\n## 1. Executive decision\n\n'+table([summary])+'\nClassification applies only to this small difficulty-selected sample. Incomplete or absent trees do not enter reductions.\n\n## 2. Corrected sample and individual results\n\nFull synthetic original n=11/12, m=n+3, c=4; the two-job paper seed leaves 9/10 jobs. RNG seed is 4902026+10007*n+500000 using original n. Benchmark residuals preserve all original jobs, tools, IDs, U*, and prefix orientation. Four residual slots were retained, with the prescribed deterministic fallback only for screening shortfalls. No timeout replacements.\n\n'+table(pairs,['case_id','source_type','source_instance','original_n','remaining_n','prefix_length','m','c','U','LB','V_PI','V_opt','reduction_pct','PI_first_job','optimal_job','oracle_seconds','DP_states','peak_RSS','status'])+'\nFull prefix hashes, exact Q vectors, ties, proofs and counters are in paired_oracle_results.csv and per_candidate_Q.csv. The full original requirements are frozen in selected_states.jsonl.\n\n'+('Best: '+best['case_id']+'; worst: '+worst['case_id']+'.\n' if completed else 'No completed pair.\n')+'\n## 3. Selection and provenance\n\n'+table(screening)+'\nParent ordering is Yanasse, Crama, Catanzaro, then normalized path and instance ID. Exact normalized job/tool/capacity SHA deduplication retains job ID order. At most 24 parents and 12 minutes were screened. Root proofs, low-count baselines and failed certification are explicit audit records. Parent overlap across remaining-size groups is correlated and is visible in the source-instance column. All selected inputs were locked before any selected oracle execution.\n\n## 4. Paper solver context\n\n'+table(context)+'\nThese are whole-instance evolving-incumbent traversals, not paired residual oracle tree comparisons. C-B&B context runs occur once per unique selected source. The recorded complete parent PI certificate is reused rather than reexecuted.\n\n## 5. Conformance\n\n'+conformance().replace('# Phase 2 conformance and source audit\n','')+'\n## 6. Scale-up and label cost\n\n'+table(scale)+'\nThe main table records measured wall time, peak process RSS, memo states, bound/MST computations, cache hits and status. Independent full-state labels count completed selected cases; correlated internal DP labels are reported separately and are not multiplied into a million-example throughput claim. The oracle has a 2700-second internal ceiling, 10,000,000 memo-entry cap and an external watchdog 90 seconds longer. Process RSS is capped at 8 GiB or 80% available RAM.\n\n## 7. Interpretation and limitations\n\n'+verdict+'. STRONG_PROMISE requires at least four completed active pairs, median at least 20%, three wins and zero correctness errors; SOME_PROMISE requires three completed pairs and two wins. WEAK_ON_SAMPLE requires four pairs, median below 5% and at most one win; other outcomes are INCONCLUSIVE.\n\nSelection intentionally favors nontrivial baseline trees. Real residuals may share parents. Frozen optimal-U proof trees do not model evolving incumbents. Limited parent certification is not a benchmark comparison. This oracle is optimal within the defined PI branching family and bounds; it is not a globally minimal B&B formulation and does not establish superiority to PE/C-B&B.\n\n'+('Completed Phase 2 results justify considering a separately authorized Phase 3 scaling test, subject to the measured memory/time growth and stated conformance differences.' if verdict in ('STRONG_PROMISE','SOME_PROMISE') else 'The predeclared evidence is insufficient to recommend scaling without reviewing shortfalls/censoring and costs.')+' No Phase 3 or 4 process was executed.\n\n## 8. Reproduction and integrity\n\n`python3 scripts/run_paper_pi_oracle_phased_v1.py all --phase 2`\n\n`python3 scripts/run_paper_pi_oracle_phased_v1.py report --phase 2` regenerates these artifacts without solver calls; `status --phase 2` is read-only. Manifest/reference/selection locks record the initial and final code, binaries, inputs, tests, environment and protected Phase 1/historical hashes. Scientific wrappers preserve raw requests/stdout/stderr, memory and timing and are never overwritten on resume. User-specified HGS seed 42 and the full 11/12-job sampling correction are recorded before selection.\n'
 base.util.atomic(OUT/'REPORT.md',text.encode());prechecked();save(OUT/'verification.json',dict(schema_version=1,phase=2,summary=summary,scientific_oracle_attempts=sum((OUT/'runs'/(s['instance_id']+'_oracle.json')).exists() for s in states),selection_frozen_before_oracles=True,matched_context_verified=True,independent_Q_arithmetic_checked=True,protected_files_unchanged=True,phase1_scientific_reruns=0,phase3_processes=0,phase4_processes=0,result_hashes=hashes,report_sha256=sha(OUT/'REPORT.md'),csv_hashes={name:sha(OUT/name) for name in ('paired_oracle_results.csv','per_candidate_Q.csv','full_instance_context.csv','coverage.csv','screening_summary.csv')},manifest_sha256=sha(OUT/'manifest.json')));print(json.dumps(summary,sort_keys=True));print('Report:',OUT/'REPORT.md')
def dispatch(command):
 try:
  if command=='all':prepare();run();report()
  else:globals()[command]()
  return 0
 except Exception as ex:
  if command!='status':OUT.mkdir(parents=True,exist_ok=True);base.util.atomic(OUT/'BLOCKER.md',('# Phase 2 blocker\n\n'+str(ex)+'\n').encode())
  print('BLOCKER:',ex,file=sys.stderr);return 1
