"""Parent-disjoint fixed-U Depth-1/MLP campaign. Sequential CPU; immutable attempts."""
from __future__ import annotations
import argparse,collections,csv,hashlib,json,math,os,random,statistics,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.campaign_deps'))
import run_paper_pi_oracle_phased_v1 as base
OUT=ROOT/'results/pi_depth1_mlp_campaign_v1'
NATIVE=ROOT/'build/ssp_pi_mlp.exe';PAPER=ROOT/'build/ssp_paper.exe';D1=ROOT/'build/ssp_pi_depth1.exe'
SEEDS=dict(hgs=42,generation=4902026,split=42,training=[17,42,2027],bootstrap=42)
LIMITS=dict(parents_per_family=24,synthetic_parents=60,new_certificates=20,certificate_seconds=300,certificate_total=2700,real_prefixes=200,synthetic_prefixes=25,baseline_evaluations=8000,baseline_seconds=120,baseline_total=2700,screening_total=5400,scientific_total=28800,policy_seconds=2700,memo_limit=10000000)
FAMILIES=['Yanasse','Crama','Catanzaro','SYNTHETIC'];FQUOTA=dict(zip(FAMILIES,[18,18,18,26]));RQUOTA=dict(zip(range(7,13),[10,14,16,16,12,12]))
sha,read,save,need=base.sha,base.read,base.save,base.need
def rel(p):return Path(p).relative_to(ROOT).as_posix()
def lines(p):return [json.loads(s) for s in Path(p).read_text().splitlines() if s.strip()] if Path(p).exists() else []
def jsonl(p,rows):base.util.atomic(p,(''.join(json.dumps(r,sort_keys=True,allow_nan=False)+'\n' for r in rows)).encode())
def csvsave(name,rows):base.util.atomic(OUT/name,base.util.csv_bytes(list(dict.fromkeys(k for r in rows for k in r)) or ['status'],rows))
def digest(v):return base.util.digest(v)
def key(parent,prefix):return digest(dict(parent=parent['parent_sha'],U=parent['U'],prefix=prefix))
def codehashes():return {rel(p):sha(p) for p in [Path(__file__),ROOT/'scripts/pi_mlp_training.py',ROOT/'scripts/pi_mlp_report.py',ROOT/'tests/test_pi_mlp.py',ROOT/'CMakeLists.txt',ROOT/'CODEX_SSP_DEPTH1_LARGE_BATCH_MLP_TEACHER_SELECTION.md']+list((ROOT/'src/paper_ssp').glob('*.*'))}
def check_prepared():
 m=read(OUT/'manifest.json');need(m['seeds']==SEEDS and m['limits']==LIMITS,'Campaign settings changed');need(m['sources']==codehashes(),'Frozen campaign sources changed')
 for path,h in m['binaries'].items():need(sha(ROOT/path)==h,'Frozen binary changed')
 return m
def check_protected():
 for p,h in read(OUT/'reference_lock.json')['protected_files'].items():need(sha(ROOT/p)==h,'Archived result changed: '+p)
def budget():return read(OUT/'execution_clock.json') if (OUT/'execution_clock.json').exists() else dict(seconds=0.,screening=0.,certification=0.,baseline=0.,certificates=0,baseline_evaluations=0)
def charge(seconds,stage):
 b=budget();b['seconds']+=seconds
 if stage in ('screening','certification','baseline'):b['screening']+=seconds
 if stage in ('certification','baseline'):b[stage]+=seconds
 save(OUT/'execution_clock.json',b)
def available(stage='policy'):
 b=budget();total_key='certificate_total' if stage=='certification' else 'baseline_total';return b['seconds']<LIMITS['scientific_total'] and (stage not in ('screening','certification','baseline') or b['screening']<LIMITS['screening_total']) and (stage not in ('certification','baseline') or b[stage]<LIMITS[total_key])
def loadraw(p):
 w=read(p);h=w.pop('payload_sha256');need(h==digest(w),'Corrupt raw wrapper '+str(p));w['payload_sha256']=h
 if w.get('trace_path'):need(sha(ROOT/w['trace_path'])==w['trace_sha'],'Trace checksum mismatch')
 return w
def execute(path,exe,req=None,argv=None,seconds=2700,stage='policy'):
 if path.exists():return loadraw(path)
 if not available(stage):return dict(output={'status':'NOT_RUN_BUDGET','tree_nodes':None},external_seconds=None,peak_RSS=None)
 path.parent.mkdir(parents=True,exist_ok=True);start=time.perf_counter();payload=json.dumps(req)+'\n' if req is not None else None;command=argv or [str(exe)];p=subprocess.Popen(command,cwd=ROOT,stdin=subprocess.PIPE if req is not None else subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True);peak=0;limit=base.memory_limit();reason=None
 while True:
  peak=max(peak,base.peak_rss(p) or 0)
  if peak>limit:reason='OOM_LIMIT'
  if time.perf_counter()-start>seconds+90:reason='TIMEOUT'
  if reason:p.kill();stdout,stderr=p.communicate();break
  try:stdout,stderr=p.communicate(input=payload,timeout=.1);break
  except subprocess.TimeoutExpired:payload=None
 elapsed=time.perf_counter()-start;peak=max(peak,base.peak_rss(p) or 0)
 try:o=json.loads(stdout) if not reason else dict(status=reason,tree_nodes=None)
 except ValueError:o=dict(status='INVALID',tree_nodes=None,error=stdout+stderr)
 if o['status']=='TIME_LIMIT':o['status']='TIMEOUT';o['tree_nodes']=None
 if p.returncode not in (0,2) and not reason:o=dict(status='INVALID',tree_nodes=None,error=stdout+stderr)
 trace=req.get('trace') if req is not None else command[command.index('--decisions-jsonl')+1] if '--decisions-jsonl' in command else None
 w=dict(request=req,argv=command,cwd=str(ROOT),output=o,stdout=stdout,stderr=stderr,exit_code=p.returncode,external_seconds=elapsed,peak_RSS=peak,memory_limit_bytes=limit,binary_sha256=sha(exe),trace_path=rel(trace) if trace and Path(trace).exists() else None,trace_sha=sha(trace) if trace and Path(trace).exists() else None);w['payload_sha256']=digest(w);save(path,w);charge(elapsed,stage);return w
def native(path,req,seconds=2700,stage='policy'):return execute(path,NATIVE,dict(req,seconds=seconds),seconds=seconds,stage=stage)
def parent_record(path,ident,family,U,order,certificate):
 data=Path(path).read_text().splitlines();n,m,c=map(int,data[1].split());jobs=[[t for t,x in enumerate(line.split()) if x=='1'] for line in data[2:]]
 need(len(jobs)==n and sorted(order)==list(range(n)),'Certificate dimensions/order');need(base.independent_ktns(list(map(set,jobs)),m,c,order)==U,'Certificate KTNS mismatch')
 return dict(parent_id=ident,parent_sha=sha(path),family=family,path=rel(path),n=n,m=m,c=c,jobs=jobs,U=U,optimal_order=order,certificate_path=rel(certificate),certificate_sha=sha(certificate))
def archived_certificates():
 catalog={r['instance_id']:r for r in base.util.csv_read(ROOT/'data/catalog.csv')};found={}
 for p in sorted((ROOT/'results/branching_campaign_v1/runs').glob('*.json')):
  w=read(p);o=w.get('solver_result',{});ident=w.get('instance_id')
  if o.get('status')=='OPTIMAL' and ident in catalog and ident not in found:
   r=catalog[ident];found[ident]=parent_record(ROOT/r['normalized_path'],ident,r['family'],o['objective'],o['permutation'],p)
 for family in FAMILIES[:3]:
  p=ROOT/'results'/f'{family}_baseline.json'
  if p.exists():
   o=read(p)
   if o['status']=='OPTIMAL':
    r=next(r for r in catalog.values() if r['normalized_path']==o['instance']);found[r['instance_id']]=parent_record(ROOT/r['normalized_path'],r['instance_id'],family,o['objective'],o['permutation'],p)
 for p in sorted((ROOT/'results/paper_pi_oracle_phased_v1/phase_2/screening').glob('*__certificate.json')):
  w=read(p);o=w.get('output',{});ident=p.name.split('__certificate')[0]
  if o.get('status')=='COMPLETE' and o.get('exact') and ident in catalog:
   r=catalog[ident];found[ident]=parent_record(ROOT/r['normalized_path'],ident,r['family'],o['objective'],o['optimal_order'],p)
 return found
def prepare():
 OUT.mkdir(exist_ok=True)
 if (OUT/'manifest.json').exists():check_prepared();print('Preparation verified',flush=True);return
 need((OUT/'reference_lock.json').exists(),'Missing before-edit archive lock')
 for folder in ['raw','checks','logs','instances','data','models','splits']:(OUT/folder).mkdir(exist_ok=True)
 commands=[['cmake','-S','.','-B','build','-DCMAKE_BUILD_TYPE=Release'],['cmake','--build','build','--config','Release','-j','1'],['ctest','--test-dir','build','--output-on-failure','--timeout','60']]+[[sys.executable,'-m','unittest','discover','-s','tests','-p',test,'-v'] for test in ['test_paper_ssp.py','test_paper_phase2.py','test_pi_depth1.py','test_pi_depth1_runner.py','test_pi_mlp.py']]
 checks=[]
 for command in commands:
  print('Check:',command,flush=True);p=subprocess.run(command,cwd=ROOT,capture_output=True,text=True);checks.append(dict(command=command,returncode=p.returncode,stdout=p.stdout,stderr=p.stderr));save(OUT/'checks/tests.json',checks);need(p.returncode==0,'Required test failed: '+str(command))
 # Separately reproduce historical counts into this namespace; never run old runner.
 old=lines(ROOT/'results/pi_depth1_expert_pilot_v1/selected_cases.jsonl');reg=[]
 for case in old:
  argv=[str(D1),'--mode','pi_depth1_online','--instance',str(ROOT/case['path']),'--instance-id',case['source_instance'],'--case-id',case['instance_id'],'--U',str(case['U']),'--prefix',json.dumps(case['prefix'])]
  p=subprocess.run(argv,capture_output=True,text=True,timeout=120);o=json.loads(p.stdout);prior=read(ROOT/'results/pi_depth1_expert_pilot_v1/raw'/(case['instance_id']+'__pi_depth1_online.json'))['output'];need(o['tree_nodes']==prior['tree_nodes'] and o['B_PI']==prior['B_PI'],'Historical pilot regression failed');reg.append(dict(case=case['instance_id'],B=o['B_PI'],H=o['tree_nodes']))
 save(OUT/'checks/historical_regression.json',reg);check_protected()
 save(OUT/'manifest.json',dict(schema_version=1,seeds=SEEDS,limits=LIMITS,family_targets=FQUOTA,remaining_targets=RQUOTA,sources=codehashes(),binaries={rel(p):sha(p) for p in [NATIVE,PAPER,D1]},feature_normalization='TRAIN-only means/std; population variance; scale=1 if std<1e-12',training=dict(hidden=[64,64],loss='uniform-minimum masked cross entropy',dropout=0,epochs=100,patience=12,batch_states=16,lr=.001,weight_decay=.0001),model_selection='At least8 complete common VAL roots/3parents: sum(B-S), parent-balanced median reduction, parent-weighted Q1 regret, inference time, seed. Else regret, validation CE, seed.',timing='Sequential CPU; scientific ledger includes screening, labels, training, validation/test, excludes checks/report.',environment=base.util.environment()))
 print('Prepared and historical pilot regression verified.',flush=True)
def certify(path,ident,family):
 p=OUT/'raw'/('cert_'+ident+'.json');b=budget()
 if not p.exists():
  if b['certificates']>=20 or not available('certification'):return None
  b['certificates']+=1;save(OUT/'execution_clock.json',b)
 w=execute(p,PAPER,dict(mode='paper_pi',instance=str(path),seconds=300,memo_limit=10000000),seconds=300,stage='certification');o=w['output']
 if o['status']!='COMPLETE':return None
 return parent_record(path,ident,family,o['objective'],o['optimal_order'],p)
def screen():
 check_prepared()
 if (OUT/'split_manifest.json').exists():validate_splits();print('Selection and splits already locked.',flush=True);return
 old=lines(ROOT/'results/pi_depth1_expert_pilot_v1/selected_cases.jsonl');quarantined={c['instance_sha256'] for c in old};catalog=base.util.csv_read(ROOT/'data/catalog.csv');archive=archived_certificates();pool=lines(OUT/'eligible_pool.jsonl');audit=lines(OUT/'selection_audit.jsonl');parents=read(OUT/'parents.json') if (OUT/'parents.json').exists() else {};seen={r['state_key'] for r in audit if 'state_key' in r};rng=random.Random(SEEDS['generation'])
 def inspect(parent):
  if parent is None:return
  if parent['parent_sha'] in quarantined:audit.append(dict(parent=parent['parent_id'],status='HISTORICAL_QUARANTINE'));return
  if parent['parent_sha'] in parents:return
  parents[parent['parent_sha']]=parent;cap=25 if parent['family']=='SYNTHETIC' else 200
  request=dict(mode='capture',instance=str(ROOT/parent['path']),U=parent['U'],capture_limit=cap)
  w=native(OUT/'raw'/('capture_'+parent['parent_id']+'.json'),request,seconds=120,stage='screening');captures=w['output'].get('captures',[])
  # Capture is PI-only; allow prefixes collected before a traversal timeout.
  per_size=collections.Counter();ordered=[];by_size={r:[x for x in captures if x['remaining_n']==r] for r in range(7,13)}
  size_order=sorted(range(7,13),key=lambda r:(sum(s['remaining_n']==r for s in pool)/RQUOTA[r],-r))
  for index in range(max([len(v) for v in by_size.values()] or [0])):
   for r in size_order:
    if index<len(by_size[r]):ordered.append(by_size[r][index])
  for entry in ordered[:cap]:
   p=entry['prefix'];r=parent['n']-len(p);k=key(parent,p)
   if k in seen:audit.append(dict(parent=parent['parent_id'],prefix=p,status='DUPLICATE'));continue
   seen.add(k);b=budget()
   if b['baseline_evaluations']>=8000 or not available('baseline'):break
   b['baseline_evaluations']+=1;save(OUT/'execution_clock.json',b)
   w=native(OUT/'raw'/('screen_'+k+'.json'),dict(mode='baseline',instance=str(ROOT/parent['path']),prefix=p,U=parent['U']),seconds=120,stage='baseline');o=w['output'];B=o.get('tree_nodes');threshold=12 if r<=8 else 20 if r<=10 else 30
   status='ELIGIBLE' if o['status']=='COMPLETE' and B>=threshold else 'BASELINE_BELOW_THRESHOLD' if o['status']=='COMPLETE' else o['status']
   audit.append(dict(parent=parent['parent_id'],parent_sha=parent['parent_sha'],family=parent['family'],prefix=p,remaining_n=r,B=B,status=status,state_key=k))
   if status=='ELIGIBLE':pool.append(dict(case_id=k[:20],state_key=k,parent_sha=parent['parent_sha'],parent_id=parent['parent_id'],family=parent['family'],prefix=p,remaining_n=r,U=parent['U'],B=B,baseline_raw=rel(OUT/'raw'/('screen_'+k+'.json')),difficulty_bin='12-49' if B<50 else '50-199' if B<200 else '200-999' if B<1000 else '1000+'))
   if len([x for x in pool if x['parent_sha']==parent['parent_sha']])>= (2 if parent['family']=='SYNTHETIC' else 6):break
  jsonl(OUT/'selection_audit.jsonl',audit);save(OUT/'parents.json',parents);jsonl(OUT/'eligible_pool.jsonl',pool)
 def choose():
  selected=[];fc=collections.Counter();rc=collections.Counter();pc=collections.Counter();bins=collections.Counter();remaining=list(pool)
  while remaining and len(selected)<80:
   eligible=[s for s in remaining if fc[s['family']]<FQUOTA[s['family']] and pc[s['parent_sha']]<(2 if s['family']=='SYNTHETIC' else 6)]
   if not eligible:break
   s=min(eligible,key=lambda s:(rc[s['remaining_n']]>=RQUOTA[s['remaining_n']],fc[s['family']]/FQUOTA[s['family']],pc[s['parent_sha']],rc[s['remaining_n']]/RQUOTA[s['remaining_n']],bins[s['difficulty_bin']],s['state_key']))
   selected.append(s);remaining.remove(s);fc[s['family']]+=1;rc[s['remaining_n']]+=1;pc[s['parent_sha']]+=1;bins[s['difficulty_bin']]+=1
  return selected
 real_pools={}
 for family in FAMILIES[:3]:
  candidates=[r for r in catalog if r['family']==family and 9<=int(r['n_jobs'])<=15]
  candidates.sort(key=lambda r:(r['instance_id'] not in archive,abs(int(r['n_jobs'])-12),r['instance_id']))
  real_pools[family]=candidates[:24]
 # Round-robin family inspection; archived proofs first; new certification cap shared with synthetics.
 for index in range(24):
  for family in FAMILIES[:3]:
   if index>=len(real_pools[family]):continue
   r=real_pools[family][index]
   if len([s for s in pool if s['family']==family])>=18:continue
   if not available('screening'):break
   parent=archive.get(r['instance_id'])
   if parent is None and budget()['certificates']<6:parent=certify(ROOT/r['normalized_path'],r['instance_id'],family)
   audit.append(dict(parent=r['instance_id'],family=family,status='CERTIFIED' if parent else 'NOT_CERTIFIED'));inspect(parent)
 # Independent generation schedule spans r7..12 and different capacities/m; no outcomes used.
 for index in range(60):
  if len(choose())>=80 or len([s for s in pool if s['family']=='SYNTHETIC'])>=26 or not available('screening'):break
  r=[7,8,9,10,11,12][index%6];n=r+2;seed=SEEDS['generation']+1000003*(index+1);local=random.Random(seed);m=n+[0,2,4][(index//6)%3];c=[3,4,5][(index//3)%3];jobs=[set(local.sample(range(m),local.randint(max(1,c-2),c))) for _ in range(n)];ident=f'synth_{index:03d}_n{n}_m{m}_c{c}';path=OUT/'instances'/(ident+'.ssp');base.write_instance(path,jobs,m,c);parent=certify(path,ident,'SYNTHETIC');audit.append(dict(parent=ident,seed=seed,n=n,m=m,c=c,status='CERTIFIED' if parent else 'NOT_CERTIFIED'))
  if parent:parent['generator_seed']=seed;parent['generator']='Python random.Random MT19937 sample';inspect(parent)
  if budget()['certificates']>=20:break
 selected=choose();need(selected,'No eligible certified states');jsonl(OUT/'selected_states.jsonl',selected);jsonl(OUT/'selection_audit.jsonl',audit);save(OUT/'parents.json',parents)
 split(selected,parents,quarantined)
 print('Selected',len(selected),'states;',len({s['parent_sha'] for s in selected}),'parents. Targets/shortfalls retained.',flush=True)
def split(selected,parents,quarantined):
 rng=random.Random(42);groups=collections.defaultdict(list)
 for s in selected:groups[s['parent_sha']].append(s)
 # Greedy seeded group-stratification balances fold counts, family, size and difficulty.
 keys=sorted(groups);rng.shuffle(keys);keys.sort(key=lambda k:-len(groups[k]));assigned={};totals=collections.Counter();family=collections.Counter();sizes=collections.Counter();bins=collections.Counter();targets=dict(TRAIN=.6,VALIDATION=.2,TEST=.2)
 for k in keys:
  g=groups[k];f=g[0]['family']
  def score(fold):
   prop=targets[fold];return (totals[fold]+len(g))/(len(selected)*prop)+.5*(family[fold,f]+len(g))/(max(1,sum(s['family']==f for s in selected))*prop)+.15*sum((sizes[fold,s['remaining_n']]+1)/(max(1,sum(x['remaining_n']==s['remaining_n'] for x in selected))*prop) for s in g)/len(g)+.1*sum(bins[fold,s['difficulty_bin']] for s in g)/len(g)
  fold=min(targets,key=lambda f:(score(f),list(targets).index(f)));assigned[k]=fold;totals[fold]+=len(g);family[fold,f]+=len(g)
  for s in g:s['split']=fold;sizes[fold,s['remaining_n']]+=1;bins[fold,s['difficulty_bin']]+=1
 jsonl(OUT/'selected_states.jsonl',selected)
 for fold in targets:jsonl(OUT/'splits'/(fold.lower()+'.jsonl'),[s for s in selected if s['split']==fold])
 save(OUT/'split_manifest.json',dict(seed=42,parent_assignments=assigned,historical_quarantine=sorted(quarantined),files={rel(p):sha(p) for p in [OUT/'selected_states.jsonl',OUT/'parents.json']+list((OUT/'splits').glob('*.jsonl'))},secondary_cross_family_test=False,reason='Core parent-disjoint coverage prioritized; no entire family reserved.'))
 validate_splits()
def validate_splits():
 m=read(OUT/'split_manifest.json')
 for p,h in m['files'].items():need(sha(ROOT/p)==h,'Frozen split changed')
 rows=lines(OUT/'selected_states.jsonl');sets={f:{r['parent_sha'] for r in rows if r['split']==f} for f in ['TRAIN','VALIDATION','TEST']};need(not (sets['TRAIN']&sets['TEST'] or sets['TRAIN']&sets['VALIDATION'] or sets['TEST']&sets['VALIDATION']),'Parent leakage');need(not set().union(*sets.values())&set(m['historical_quarantine']),'Historical parent leakage')
 return rows
def context(s):return read(OUT/'parents.json')[s['parent_sha']]
def policy(s,mode,model=None,tag=None):
 parent=context(s);path=OUT/'raw'/f"{s['case_id']}__{tag or mode}.json";trace=OUT/'raw'/f"{s['case_id']}__{tag or mode}.jsonl"
 if mode=='teacher':
  args=[str(D1),'--mode','pi_depth1_online','--instance',str(ROOT/parent['path']),'--instance-id',s['parent_id'],'--case-id',s['case_id'],'--prefix',json.dumps(s['prefix']),'--U',str(s['U']),'--seconds','2700','--memo-limit','10000000','--decisions-jsonl',str(trace)]
  w=execute(path,D1,argv=args)
 else:
  req=dict(mode=mode,instance=str(ROOT/parent['path']),prefix=s['prefix'],U=s['U'])
  if model:req['model']=str(model)
  if mode=='baseline' and s['split']=='TRAIN':req['trace']=str(trace)
  w=native(path,req)
 o=w['output']
 need(o['status'] not in ('INVALID','ERROR','OVERFLOW'),'Correctness/execution failure: '+str(path)+' '+str(o))
 if o['status']=='COMPLETE':
  if mode=='teacher':need(o['frozen_instance_verified'] and o['U']==s['U'] and o['B_PI']==s['B'] and o['tree_nodes']<=s['B'],'Teacher context/tree mismatch')
  elif mode=='baseline':need(o['tree_nodes']==s['B'],'Baseline differs from screening')
 return w
def labels(fold):
 selected=[s for s in validate_splits() if s['split']==fold];selected.sort(key=lambda s:(s['remaining_n'],FAMILIES.index(s['family']),s['case_id']));rows={};costs=[]
 if fold=='TRAIN':
  canary=[];rest=list(selected);fc=collections.Counter();rc=collections.Counter()
  while rest and len(canary)<12:
   s=min(rest,key=lambda s:(fc[s['family']],rc[s['remaining_n']],s['remaining_n'],s['case_id']));canary.append(s);rest.remove(s);fc[s['family']]+=1;rc[s['remaining_n']]+=1
  save(OUT/'canary_manifest.json',dict(cases=[s['case_id'] for s in canary],sizes=sorted({s['remaining_n'] for s in canary}),families=sorted({s['family'] for s in canary})));selected=canary+rest
 for s in selected:
  if not available():break
  b=policy(s,'baseline');w=policy(s,'teacher');o=w['output'];parent=context(s)
  print(fold,s['case_id'],s['family'],'r',s['remaining_n'],'B',s['B'],'H',o.get('tree_nodes'),o['status'],flush=True)
  costs.append(dict(case_id=s['case_id'],split=fold,origin='teacher',status=o['status'],seconds=w['external_seconds'],probe_seconds=o.get('probe_wall_seconds'),probe_states=o.get('probe_B_unique_states')))
  if o['status']!='COMPLETE':continue
  trace=OUT/'raw'/f"{s['case_id']}__teacher.jsonl"
  inputs=lines(trace)
  if fold=='TRAIN' and b['output']['status']=='COMPLETE':inputs += [dict(r,origin='PI_TRAJECTORY') for r in lines(OUT/'raw'/f"{s['case_id']}__baseline.jsonl")]
  for row in inputs:
   k=key(parent,row['prefix'])
   if k in rows:
    if row.get('origin')=='PI_TRAJECTORY':rows[k]['origins']=sorted(set(rows[k]['origins']+['PI_TRAJECTORY']))
    continue
   if 'Q1' not in row:
    path=OUT/'raw'/('label_'+k+'.json');args=[str(D1),'--mode','pi_depth1_q1','--instance',str(ROOT/parent['path']),'--instance-id',parent['parent_id'],'--case-id',k,'--prefix',json.dumps(row['prefix']),'--U',str(parent['U']),'--seconds','2700','--memo-limit','10000000'];extra=execute(path,D1,argv=args);costs.append(dict(case_id=s['case_id'],split=fold,origin='PI_EXTRA',status=extra['output']['status'],seconds=extra['external_seconds'],probe_seconds=extra['output'].get('probe_wall_seconds'),probe_states=extra['output'].get('probe_B_unique_states')))
    if extra['output']['status']!='COMPLETE':continue
    d=extra['output']['root_decision']
    if not d:continue
    row=dict(row,**d)
   if 'features' not in row:
    fw=native(OUT/'raw'/('features_'+k+'.json'),dict(mode='features',instance=str(ROOT/parent['path']),U=parent['U'],prefix=row['prefix']));need(fw['output']['status']=='COMPLETE','Feature extraction failed');row['features']=fw['output']['features'];row['remaining']=fw['output']['remaining']
   rows[k]=dict(state_key=k,parent_sha=parent['parent_sha'],parent_id=parent['parent_id'],family=parent['family'],split=fold,U=parent['U'],prefix=row['prefix'],remaining=row['remaining'],features=row['features'],Q1=row['Q1'],minimizing_jobs=row['minimizing_jobs'],selected_job=row['selected_job'],PI_job=row['PI_job'],Q1_min=row['Q1_min'],tie_count=row['tie_count'],PI_regret=next(q['Q1'] for q in row['Q1'] if q['job']==row['PI_job'])-row['Q1_min'],origins=[row.get('origin','TEACHER_TRAJECTORY')],state_visit_id=row.get('state_visit_id'),relative_depth=len(row['prefix'])-len(s['prefix']))
  jsonl(OUT/'data'/(dict(TRAIN='train',VALIDATION='val',TEST='test')[fold]+'_decisions.jsonl'),sorted(rows.values(),key=lambda r:r['state_key']));jsonl(OUT/'data'/(fold.lower()+'_label_costs.jsonl'),costs)
 return rows
def label_train():check_prepared();validate_splits();labels('TRAIN');labels('VALIDATION')
def train():
 check_prepared();validate_splits();import pi_mlp_training;pi_mlp_training.train_campaign(sys.modules[__name__])
def evaluate():
 check_prepared();selected=validate_splits();freeze=read(OUT/'models/frozen.json');model=OUT/'models/selected.json';need(sha(model)==freeze['model_sha256'],'Frozen model changed')
 for s in sorted((s for s in selected if s['split']!='TEST'),key=lambda s:(s['remaining_n'],s['case_id'])):
  if not available():break
  policy(s,'pi_mlp_online',model,tag='student')
 for s in sorted((s for s in selected if s['split']=='TEST'),key=lambda s:(s['remaining_n'],FAMILIES.index(s['family']),s['case_id'])):
  if not available():break
  b=policy(s,'baseline');h=policy(s,'teacher');student=policy(s,'pi_mlp_online',model,tag='student');print('TEST',s['case_id'],'B/H/S',s['B'],h['output'].get('tree_nodes'),student['output'].get('tree_nodes'),flush=True)
 labels('TEST');need(sha(model)==freeze['model_sha256'],'Model mutated during TEST')
def report():
 import pi_mlp_report;pi_mlp_report.report(sys.modules[__name__])
def status():
 print(json.dumps(dict(selected=len(lines(OUT/'selected_states.jsonl')),budget=budget(),raw_statuses=dict(collections.Counter(read(p).get('output',{}).get('status') for p in (OUT/'raw').glob('*.json')))),indent=2))
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',nargs='?',choices=['prepare','screen','label_train','train','evaluate','report','status','all']);a=p.parse_args()
 if not a.command:p.print_help();return 0
 try:
  if a.command=='all':
   try:prepare();screen();label_train();train();evaluate()
   finally:report()
  else:globals()[a.command]()
  return 0
 except Exception as ex:
  OUT.mkdir(exist_ok=True);save(OUT/'BLOCKER.json',dict(error=str(ex),type=type(ex).__name__));print('BLOCKER:',ex,file=sys.stderr);raise
if __name__=='__main__':raise SystemExit(main())
