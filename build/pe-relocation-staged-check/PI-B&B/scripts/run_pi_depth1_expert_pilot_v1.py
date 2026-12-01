"""Fixed five-case depth-1 PI-continuation pilot; sequential CPU execution only."""
from __future__ import annotations
import argparse,collections,csv,hashlib,json,os,statistics,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'results/pi_depth1_expert_pilot_v1'
PHASE2=ROOT/'results/paper_pi_oracle_phased_v1/phase_2'
import run_paper_pi_oracle_phased_v1 as base
IDS=('phase2_residual_n9_Yanasse_Yanasse__Tabela3__L1-10_p000003','phase2_residual_n10_Yanasse_Yanasse__Tabela3__L1-1_p000003','phase2_residual_n9_Yanasse_Yanasse__Tabela3__L1-1_p000012','phase2_residual_n10_Yanasse_Yanasse__Tabela3__L1-10_p000002','phase2_full_n11_candidate001')
EXPECTED=((24,8),(21,7),(77,32),(92,21),(1290,898))
MODES=('pi_depth1_root_only','pi_depth1_online')
EXE=ROOT/'build/ssp_pi_depth1.exe'
SETTINGS=dict(case_ids=list(IDS),modes=list(MODES),seconds_per_mode=2700,memo_limit=10000000,watchdog_extra_seconds=90,max_memory_GiB=8,available_memory_fraction=.8,sequential=True)
need,sha,read,save=base.need,base.sha,base.read,base.save
def rel(p):return Path(p).relative_to(ROOT).as_posix()
def verify_hashes(items):
 for path,h in items.items():need((ROOT/path).is_file() and sha(ROOT/path)==h,'Frozen file changed/missing: '+path)
def jsonl(path,rows):base.util.atomic(path,(''.join(json.dumps(x,sort_keys=True,allow_nan=False)+'\n' for x in rows)).encode())
def csvsave(name,rows):
 fields=list(dict.fromkeys(k for row in rows for k in row)) if rows else ['status']
 base.util.atomic(OUT/name,base.util.csv_bytes(fields,rows))
def codehashes():
 files=[ROOT/'CMakeLists.txt',ROOT/'CODEX_SSP_DEPTH1_PI_CONTINUATION_EXPERT_PILOT.md',Path(__file__),ROOT/'tests/test_pi_depth1.py',ROOT/'tests/test_pi_depth1_runner.py',ROOT/'tests/test_pi_depth1_native.cpp',ROOT/'src/instance.cpp',ROOT/'src/instance.hpp',ROOT/'src/diagnostic_json.hpp']+list((ROOT/'src/paper_ssp').glob('*.hpp'))+list((ROOT/'src/paper_ssp').glob('*.cpp'))
 return {rel(p):sha(p) for p in files}
def sealed(path,value):
 need(not path.exists(),'Refusing to overwrite raw attempt: '+str(path));value=dict(value);value['payload_sha256']=base.util.digest(value);save(path,value)
def loadraw(path):
 value=read(path);copy=dict(value);h=copy.pop('payload_sha256',None);need(base.util.digest(copy)==h,'Raw wrapper checksum '+str(path))
 if value['output'].get('status')=='COMPLETE':need(value['exit_code']==0 and json.loads(value['stdout'])==value['output'],'Raw stdout/JSON mismatch')
 return value
def audit_cases():
 selected={r['instance_id']:r for r in (json.loads(line) for line in (PHASE2/'selected_states.jsonl').read_text().splitlines())};pairs={r['case_id']:r for r in base.util.csv_read(PHASE2/'paired_oracle_results.csv')};cases=[]
 qcsv=base.util.csv_read(PHASE2/'per_candidate_Q.csv')
 for ident,(expectedB,expectedV) in zip(IDS,EXPECTED,strict=True):
  need(ident in selected and ident in pairs,'MISSING_INPUT: Phase 2 case '+ident);state=dict(selected[ident]);path=ROOT/state['path'];need(path.is_file(),'MISSING_INPUT: '+state['path']+'; consult frozen Phase 2 original request and archived_input_path')
  need(sha(path)==state['instance_sha256'],'Original full-instance SHA mismatch '+ident)
  record=read(PHASE2/'runs'/(ident+'_oracle.json'));oracle=record['output'];need(oracle['status']=='COMPLETE' and pairs[ident]['status']=='COMPLETE','Missing completed reference '+ident)
  need(oracle['tree_nodes']==int(pairs[ident]['V_opt'])==expectedV and int(pairs[ident]['V_PI'])==state['baseline_nodes']==expectedB,'Archived contract mismatch '+ident)
  need(oracle['prefix']==state['prefix'] and oracle['objective']==state['U'] and oracle['original_n']==state['original_n'],'Archived state/context mismatch '+ident)
  q=oracle['Q'];need(sorted(x['job'] for x in q)==sorted(set(range(state['original_n']))-set(state['prefix'])),'Incomplete archived Q*')
  need({int(r['job']):int(r['Q']) for r in qcsv if r['case_id']==ident}=={x['job']:x['cost'] for x in q},'Archived Q* CSV mismatch')
  need(min(x['cost'] for x in q)==expectedV,'Oracle minimum/root counting mismatch')
  certificate=read(ROOT/state['certificate_path']);need(sha(ROOT/state['certificate_path'])==state['certificate_sha256'] and certificate['output']['status']=='COMPLETE' and certificate['output']['objective']==state['U'],'Certified U provenance mismatch')
  state.update(B_PI_reference=expectedB,V_opt=expectedV,Qstar=q,oracle_optimal_jobs=sorted(x['job'] for x in q if x['cost']==expectedV),oracle_raw_path=rel(PHASE2/'runs'/(ident+'_oracle.json')),oracle_raw_sha256=sha(PHASE2/'runs'/(ident+'_oracle.json')),phase2_oracle_wall_seconds=record['external_seconds'],phase2_oracle_native_seconds=oracle['elapsed_seconds'])
  cases.append(state)
 return cases
def compatibility():
 old=(OUT/'references/core.hpp').read_text();new=(ROOT/'src/paper_ssp/core.hpp').read_text();checks={}
 for function in ('seed','job','iga','ktns','mst','l3','dominated','dfs','insert'):
  old_part=old[old.index('static P insert('):] if function=='insert' else old;new_part=new[new.index('static P insert('):] if function=='insert' else new
  checks[function]=base.util.function_body(old_part,function)==base.util.function_body(new_part,function);need(checks[function],'Changed paper function '+function)
 value=base.util.function_body(new,'value').replace('if(profile_pi_continuations)pi_value_calls=add(pi_value_calls,1);','').replace('if(profile_pi_continuations)pi_value_cache_hits=add(pi_value_cache_hits,1);','').replace('return note_pi_value(it->second);','return it->second;').replace('return note_pi_value(v);','return v;')
 checks['value_after_removing_counter_hooks']=value==base.util.function_body(old,'value');need(checks['value_after_removing_counter_hooks'],'Changed PI continuation recurrence')
 bounds=base.util.function_body(new,'bounds').replace('bound_calls=add(bound_calls,1);','').replace('bound_cache_hits=add(bound_cache_hits,1);','')
 checks['bounds_after_removing_counter_hooks']=bounds==base.util.function_body(old,'bounds');need(checks['bounds_after_removing_counter_hooks'],'Changed PI bound formulas')
 return checks
def prepared():
 m=read(OUT/'manifest.json');x=dict(m);h=x.pop('fingerprint');need(base.util.digest(x)==h,'Manifest checksum')
 verify_hashes(m['sources']);verify_hashes(read(OUT/'reference_lock.json')['protected_files']);need(sha(OUT/'reference_lock.json')==m['reference_lock_sha256'],'Reference lock changed');need(sha(OUT/'selected_cases.jsonl')==m['selection_sha256'],'Selected cases changed')
 for b in m['binaries'].values():need(sha(ROOT/b['path'])==b['sha256'],'Prepared binary changed')
 need(m['settings']==SETTINGS,'Pilot settings changed');return m
def run_plain_baseline(state):
 request=dict(instance=str(ROOT/state['path']),mode='frozen_dfs',prefix=state['prefix'],U=state['U'],order=state['optimal_order'],seconds=60)
 p=subprocess.run([str(ROOT/'build/ssp_paper.exe')],input=json.dumps(request)+'\n',cwd=ROOT,capture_output=True,text=True,timeout=150);o=json.loads(p.stdout);need(p.returncode==0 and o['status']=='COMPLETE' and o['objective']==state['U'] and o['tree_nodes']==state['B_PI_reference'],'Recomputed uncached PI B mismatch '+state['instance_id']);need(o['prefix']==state['prefix'] and o['original_n']==state['original_n'],'Baseline reset residual context')
 return dict(request=request,argv=[str(ROOT/'build/ssp_paper.exe')],exit_code=p.returncode,stdout=p.stdout,stderr=p.stderr,output=o)
def prepare():
 OUT.mkdir(exist_ok=True)
 for name in ('raw','checks','online_traces'):(OUT/name).mkdir(exist_ok=True)
 if (OUT/'manifest.json').exists():prepared();print('Existing fixed five-case preparation verified.');return
 need((OUT/'reference_lock.json').exists(),'Missing pre-edit reference snapshot')
 need(not list((OUT/'raw').glob('*.json')),'Unprepared scientific raw attempts exist')
 verify_hashes(read(OUT/'reference_lock.json')['protected_files']);cases=audit_cases();checks=compatibility()
 tests=[base.checked(cmd) for cmd in (['cmake','-S','.','-B','build','-DCMAKE_BUILD_TYPE=Release'],['cmake','--build','build','--config','Release','-j','4'],['ctest','--test-dir','build','-C','Release','--output-on-failure','--timeout','60'],[sys.executable,'-m','unittest','discover','-s','tests','-p','test_paper_ssp.py','-v'],[sys.executable,'-m','unittest','discover','-s','tests','-p','test_paper_phase2.py','-v'],[sys.executable,'-m','unittest','discover','-s','tests','-p','test_pi_depth1.py','-v'],[sys.executable,'-m','unittest','discover','-s','tests','-p','test_pi_depth1_runner.py','-v'])]
 for case in cases:
  path=OUT/'checks'/(case['instance_id']+'_uncached_PI.json');result=run_plain_baseline(case)
  if path.exists():need(read(path)['output']['tree_nodes']==result['output']['tree_nodes'],'Existing PI check differs')
  else:save(path,result)
  print('Verified archived B:',case['instance_id'],result['output']['tree_nodes'],flush=True)
 jsonl(OUT/'selected_cases.jsonl',cases);save(OUT/'tests.json',dict(passed=True,tests=tests,compatibility=checks,scientific_cases=5,scientific_modes_per_case=2,tests_distinct_from_pilot=True))
 verify_hashes(read(OUT/'reference_lock.json')['protected_files'])
 manifest=dict(schema_version=1,settings=SETTINGS,sources=codehashes(),binaries={n:base.util.describe(ROOT/'build'/(n+'.exe')) for n in ('ssp_pi_depth1','ssp_paper')},environment=base.util.environment(),reference_lock_sha256=sha(OUT/'reference_lock.json'),selection_sha256=sha(OUT/'selected_cases.jsonl'),tests_sha256=sha(OUT/'tests.json'),prepared_utc=base.util.now(),case_provenance={c['instance_id']:dict(instance_sha256=c['instance_sha256'],prefix_sha256=c['prefix_sha256'],U=c['U'],oracle_raw_sha256=c['oracle_raw_sha256']) for c in cases})
 manifest['fingerprint']=base.util.digest(manifest);save(OUT/'manifest.json',manifest);prepared();print('Prepared: five frozen cases; zero pilot modes executed.',flush=True)
def cases():return [json.loads(line) for line in (OUT/'selected_cases.jsonl').read_text().splitlines()]
def rawpath(case,mode):return OUT/'raw'/(case['instance_id']+'__'+mode+'.json')
def command(case,mode,trace=None):
 args=[str(EXE),'--mode',mode,'--instance',str(ROOT/case['path']),'--instance-id',case['source_instance'],'--case-id',case['instance_id'],'--U',str(case['U']),'--prefix',json.dumps(case['prefix'],separators=(',',':')),'--seconds','2700','--memo-limit','10000000']
 if trace:args+=['--decisions-jsonl',str(trace)]
 return args
def choose_q(q,pi):
 minimum=min(x['Q1'] for x in q);ties=sorted(x['job'] for x in q if x['Q1']==minimum);return (pi if pi in ties else ties[0]),minimum,ties
def validate(case,mode,w,m):
 need(w['case_id']==case['instance_id'] and w['mode']==mode and w['manifest_fingerprint']==m['fingerprint'],'Raw slot identity')
 need(w['instance_sha256']==case['instance_sha256'] and w['prefix_sha256']==case['prefix_sha256'] and w['U']==case['U'],'Raw original-state provenance')
 need(w['binary_sha256']==m['binaries']['ssp_pi_depth1']['sha256'],'Raw binary hash')
 expected_trace=OUT/'online_traces'/(case['instance_id']+'.inflight.jsonl') if mode==MODES[1] else None
 need(w['command']==command(case,mode,expected_trace) and w['cwd']==str(ROOT),'Raw command/cwd mismatch')
 o=w['output']
 if o['status']!='COMPLETE':return
 need(o['complete'] and o['mode']==mode and o['case_id']==case['instance_id'] and o['frozen_instance_verified'] and o['U']==case['U'] and o['original_n']==case['original_n'] and o['prefix']==case['prefix'] and o['instance_id']==case['source_instance'],'Frozen state mutation')
 need(not o['root_proof'] and o['root_bounds']==case['root_bounds'] and o['B_PI']==case['B_PI_reference'],'B/pruning regression')
 d=o['root_decision'];need(sorted(x['job'] for x in d['Q1'])==sorted(set(range(case['original_n']))-set(case['prefix'])),'Q1 omitted candidates')
 chosen,minimum,ties=choose_q(d['Q1'],d['PI_job']);need((chosen,minimum,ties)==(d['selected_job'],d['Q1_min'],d['minimizing_jobs']),'Q1 tie rule mismatch');need(d['tie_count']==len(ties),'Root tie count')
 need(next(x['Q1'] for x in d['Q1'] if x['job']==d['PI_job'])==case['B_PI_reference'],'Q1(PI) differs from B')
 need(case['V_opt']<=o['tree_nodes']<=o['V1_root_only']<=o['B_PI'],'CORRECTNESS_ERROR: V* <= H/V1 <= V1 <= B failed')
 if mode=='pi_depth1_root_only':need(o['tree_nodes']==minimum and o['root_only_actual_DFS_verified'],'Actual root-only DFS mismatch')
 need(o['tree_nodes']==o['terminal_main_nodes']+o['pruned_main_nodes']+o['expanded_main_nodes'],'Main tree partition counters')
 need(o['probe_B_unique_states']==o['max_B_cache_entries']<=10000000 and o['candidate_Q1_complete']==o['candidate_Q1_evaluations'],'Incomplete candidate was accepted')
 need(o['probe_B_calls']==o['probe_B_unique_states']+o['probe_B_cache_hits'],'PI continuation request accounting')
 need(o['lower_bound_calls']==o['lower_bound_cache_hits']+o['lower_bound_evaluations'],'Bound request accounting')
 if mode=='pi_depth1_online':
  path=ROOT/w['trace_path'];need(sha(path)==w['trace_sha256'],'Online stream hash');rows=[json.loads(s) for s in path.read_text().splitlines()];need(len(rows)==o['decision_count']==o['expanded_main_nodes'],'Missing active decision rows')
  last=0
  for index,row in enumerate(rows,1):
   need(row['decision_ordinal']==index and row['state_visit_id']>last,'Trace visit order');last=row['state_visit_id'];p=row['prefix'];need(row['U']==case['U'] and row['original_n']==case['original_n'] and row['instance_id']==case['source_instance'],'Trace context');need([j for j in p if j in case['prefix']]==case['prefix'],'Trace discarded ordered prefix');need(row['remaining']==sorted(set(range(case['original_n']))-set(p)),'Trace remaining jobs');need(row['relative_depth']==len(p)-len(case['prefix']),'Relative depth')
   need(sorted(x['job'] for x in row['Q1'])==row['remaining'],'Incomplete online Q1');choice,value,tied=choose_q(row['Q1'],row['PI_job']);need((choice,value,tied)==(row['selected_job'],row['Q1_min'],row['minimizing_jobs']),'Online tie selection')
def launch(case,mode,m):
 trace=OUT/'online_traces'/(case['instance_id']+'.inflight.jsonl') if mode=='pi_depth1_online' else None
 if trace:need(not trace.exists(),'Unpaired in-flight decision stream; inspect before resuming')
 argv=command(case,mode,trace);started=base.util.now();begin=time.perf_counter();process=subprocess.Popen(argv,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True);peak=0;memory_limit=base.memory_limit();reason=None
 while True:
  peak=max(peak,base.peak_rss(process) or 0)
  if peak>memory_limit:reason='OOM_LIMIT'
  if time.perf_counter()-begin>2790:reason='WATCHDOG_TIMEOUT'
  if reason:process.kill();stdout,stderr=process.communicate();o=dict(status=reason,complete=False,tree_nodes=None);break
  try:stdout,stderr=process.communicate(timeout=.2);break
  except subprocess.TimeoutExpired:pass
 peak=max(peak,base.peak_rss(process) or 0)
 if not reason:
  try:o=json.loads(stdout)
  except ValueError:o=dict(status='RUN_ERROR',complete=False,tree_nodes=None,error='Process returned no valid JSON')
 wrapper=dict(schema_version=1,case_id=case['instance_id'],mode=mode,manifest_fingerprint=m['fingerprint'],binary_sha256=m['binaries']['ssp_pi_depth1']['sha256'],instance_sha256=case['instance_sha256'],prefix_sha256=case['prefix_sha256'],U=case['U'],command=argv,cwd=str(ROOT),started_utc=started,ended_utc=base.util.now(),exit_code=process.returncode,stdout=stdout,stderr=stderr,output=o,external_wall_seconds=time.perf_counter()-begin,peak_RSS_bytes=peak,memory_limit_bytes=memory_limit,trace_path=None,trace_sha256=None)
 if trace and trace.exists():
  raw=trace.read_text();valid=[];fragment=''
  for line in raw.splitlines(keepends=True):
   try:json.loads(line);valid.append(line if line.endswith('\n') else line+'\n')
   except ValueError:fragment+=line
  if fragment:base.util.atomic(trace.with_suffix('.fragment.txt'),fragment.encode());base.util.atomic(trace,''.join(valid).encode())
  final=trace.with_name(case['instance_id']+'.jsonl');need(not final.exists(),'Existing online trace would be overwritten');os.replace(trace,final);wrapper.update(trace_path=rel(final),trace_sha256=sha(final))
 return wrapper
def run():
 m=prepared()
 for case in cases():
  outputs={}
  for mode in MODES:
   prepared();path=rawpath(case,mode)
   if path.exists():w=loadraw(path)
   else:
    w=launch(case,mode,m);sealed(path,w);w=loadraw(path)
   validate(case,mode,w,m);outputs[mode]=w['output'];o=w['output'];print(case['instance_id'],mode,o['status'],'tree',o.get('tree_nodes'),'wall_s',round(w['external_wall_seconds'],3),flush=True)
   need(o['status'] not in ('ERROR','OVERFLOW'),'CORRECTNESS_ERROR in '+str(path)+': '+str(o.get('error',o['status'])))
  if all(o['status']=='COMPLETE' for o in outputs.values()):need(case['V_opt']<=outputs[MODES[1]]['tree_nodes']<=outputs[MODES[0]]['tree_nodes']<=case['B_PI_reference'],'Cross-mode inequality failed')
def status():
 if not (OUT/'manifest.json').exists():print('NOT_PREPARED; five cases, ten planned modes');return
 m=prepared()
 for case in cases():
  row={}
  for mode in MODES:
   path=rawpath(case,mode)
   if path.exists():w=loadraw(path);validate(case,mode,w,m);row[mode]=w['output']['status']
   else:row[mode]='NOT_RUN'
  print(case['instance_id'],row)
def table(rows,fields=None):
 if not rows:return 'No completed rows.\n'
 fields=fields or list(rows[0])
 def fmt(x):return 'N/A' if x is None else f'{x:.2f}' if isinstance(x,float) else str(x).replace('|','\\|').replace('\n',' ')
 return '| '+' | '.join(fields)+' |\n| '+' | '.join('---' for _ in fields)+' |\n'+'\n'.join('| '+' | '.join(fmt(row.get(k)) for k in fields)+' |' for row in rows)+'\n'
def summarize(rows,label):
 good=[r for r in rows if r['status']=='COMPLETE'];result=dict(group=label,cases=len(rows),complete=len(good))
 for key,node in (('root_only','V1_root_only'),('online','H_online')):
  reductions=[100*(1-r[node]/r['B_PI']) for r in good];retention=[r[key+'_oracle_retention'] for r in good if r[key+'_oracle_retention'] is not None];base_nodes=sum(r['B_PI'] for r in good);new_nodes=sum(r[node] for r in good)
  result.update({key+'_wins':sum(r[node]<r['B_PI'] for r in good),key+'_ties':sum(r[node]==r['B_PI'] for r in good),key+'_losses':sum(r[node]>r['B_PI'] for r in good),key+'_median_reduction_pct':statistics.median(reductions) if reductions else None,key+'_mean_reduction_pct':statistics.mean(reductions) if reductions else None,key+'_base_nodes':base_nodes,key+'_tree_nodes':new_nodes,key+'_aggregate_nodes_saved':base_nodes-new_nodes,key+'_aggregate_reduction_pct':100*(1-new_nodes/base_nodes) if base_nodes else None,key+'_median_oracle_retention':statistics.median(retention) if retention else None})
 return result
def report():
 m=prepared();selected=cases();paired=[];costs=[];root_rows=[];decisions=[];raw_hashes={};trace_schema={'label_kind':'Exact Q1 for published PI continuations; approximation to globally optimal branching','prefix_sha256':'SHA256 of canonical {instance_sha256,U,prefix}; original job IDs','state_visit_id':'Actual main DFS visit ordinal, including gaps for nondecision nodes','oracle_any_optimal':'Only populated by lookup of a stored exact Phase 2 internal label; never computed by inference','probe_delta':'Changes in calls/hits/states/bounds/MST counters and monotonic probe seconds for this complete decision'}
 for case in selected:
  bundle={}
  for mode in MODES:
   path=rawpath(case,mode)
   if path.exists():w=loadraw(path);validate(case,mode,w,m);raw_hashes[rel(path)]=sha(path)
   else:w=dict(output={'status':'NOT_RUN'},external_wall_seconds=None,peak_RSS_bytes=None)
   bundle[mode]=w;o=w['output'];cost=dict(case_id=case['instance_id'],mode=mode,status=o['status'],external_wall_seconds=w['external_wall_seconds'],peak_RSS_bytes=w['peak_RSS_bytes'])
   for field in ('tree_nodes','partial_main_tree_nodes','terminal_main_nodes','pruned_main_nodes','expanded_main_nodes','decision_count','candidate_Q1_evaluations','candidate_Q1_complete','probe_B_unique_states','probe_B_calls','probe_B_cache_hits','probe_B_logical_node_sum','lower_bound_calls','lower_bound_cache_hits','lower_bound_evaluations','mst_evaluations','max_B_cache_entries','probe_wall_seconds','main_dfs_wall_seconds','total_wall_seconds','setup_wall_seconds'):cost[field]=o.get(field)
   costs.append(cost)
   d=o.get('root_decision')
   if d:
    star={x['job']:x['cost'] for x in case['Qstar']}
    for candidate in sorted(d['Q1'],key=lambda x:x['job']):root_rows.append(dict(case_id=case['instance_id'],mode=mode,mode_status=o['status'],job=candidate['job'],Q1=candidate['Q1'],is_PI=candidate['job']==d['PI_job'],is_depth1_chosen=candidate['job']==d['selected_job'],is_Q1_minimizer=candidate['job'] in d['minimizing_jobs'],Qstar=star.get(candidate['job']),is_global_oracle_minimizer=candidate['job'] in case['oracle_optimal_jobs']))
  a=bundle[MODES[0]]['output'];b=bundle[MODES[1]]['output'];complete=a['status']==b['status']=='COMPLETE';d=a.get('root_decision');B=case['B_PI_reference'];vstar=case['V_opt'];v1=a.get('tree_nodes') if a['status']=='COMPLETE' else None;h=b.get('tree_nodes') if b['status']=='COMPLETE' else None
  if complete:need(vstar<=h<=v1<=B,'CORRECTNESS_ERROR: report tree inequality');need(a['root_decision']==b['root_decision'],'Root Q1 differs across cold modes')
  chosen=d['selected_job'] if d else None;qstar=next((q['cost'] for q in case['Qstar'] if q['job']==chosen),None);oracle_wall=case['phase2_oracle_wall_seconds']
  row=dict(case_id=case['instance_id'],type=case['source_type'],source_parent=case['source_instance'],remaining_jobs=case['remaining_n'],original_jobs=case['original_n'],U=case['U'],B_PI=B,V_opt=vstar,V1_root_only=v1,H_online=h,PI_root_job=d['PI_job'] if d else None,depth1_root_job=chosen,oracle_optimal_root_jobs=json.dumps(case['oracle_optimal_jobs']),root_Q1_min=d['Q1_min'] if d else None,root_Q1_vector=json.dumps(d['Q1'],sort_keys=True) if d else None,root_Qstar_selected_job=qstar,root_decision_regret=qstar-vstar if qstar is not None else None,root_any_optimal=chosen in case['oracle_optimal_jobs'] if d else None,root_equals_PI=chosen==d['PI_job'] if d else None,root_tie_count=d['tie_count'] if d else None,root_minimizing_jobs=json.dumps(d['minimizing_jobs']) if d else None,root_only_wall_s=bundle[MODES[0]]['external_wall_seconds'],online_wall_s=bundle[MODES[1]]['external_wall_seconds'],phase2_oracle_wall_s=oracle_wall,root_only_to_exact_oracle_time_ratio=bundle[MODES[0]]['external_wall_seconds']/oracle_wall if bundle[MODES[0]]['external_wall_seconds'] is not None else None,online_to_exact_oracle_time_ratio=bundle[MODES[1]]['external_wall_seconds']/oracle_wall if bundle[MODES[1]]['external_wall_seconds'] is not None else None,online_decision_count=b.get('decision_count'),online_candidate_evals=b.get('candidate_Q1_evaluations'),probe_B_unique_states=b.get('probe_B_unique_states'),peak_RSS=bundle[MODES[1]]['peak_RSS_bytes'],root_only_status=a['status'],online_status=b['status'],status='COMPLETE' if complete else 'INCOMPLETE',root_only_reduction_pct=100*(1-v1/B) if complete else None,online_reduction_pct=100*(1-h/B) if complete else None,exact_oracle_reduction_pct=100*(1-vstar/B) if complete else None,root_only_oracle_retention=(B-v1)/(B-vstar) if complete and B>vstar else None,online_oracle_retention=(B-h)/(B-vstar) if complete and B>vstar else None)
  paired.append(row)
  online=bundle[MODES[1]]
  if online.get('trace_path'):
   oracle=read(ROOT/case['oracle_raw_path'])['output'];labels={tuple(label['prefix']):label for label in oracle['exact_labels']}
   for line in (ROOT/online['trace_path']).read_text().splitlines():
    r=json.loads(line);r['prefix_sha256']=base.util.digest(dict(instance_sha256=case['instance_sha256'],U=case['U'],prefix=r['prefix']));label=labels.get(tuple(r['prefix']));r['exact_oracle_available']=label is not None
    if label:
     minimum=min(q['cost'] for q in label['Q']);ties=sorted(q['job'] for q in label['Q'] if q['cost']==minimum);r['exact_oracle_minimizing_jobs']=ties;r['oracle_any_optimal']=r['selected_job'] in ties;r['oracle_Qstar_chosen']=next(q['cost'] for q in label['Q'] if q['job']==r['selected_job']);r['oracle_regret']=r['oracle_Qstar_chosen']-minimum
    else:r.update(exact_oracle_minimizing_jobs=None,oracle_any_optimal=None,oracle_Qstar_chosen=None,oracle_regret=None)
    decisions.append(r)
 for name,rows in (('paired_results.csv',paired),('root_candidate_Q1.csv',root_rows),('cost_counters.csv',costs)):csvsave(name,rows)
 jsonl(OUT/'root_candidate_Q1.jsonl',root_rows);jsonl(OUT/'online_decisions.jsonl',decisions);save(OUT/'online_decisions_schema.json',trace_schema)
 summaries=[summarize(paired,'all five cases'),summarize([r for r in paired if r['type']=='BENCH_RESIDUAL'],'four correlated benchmark residuals'),summarize([r for r in paired if r['type']=='FULL_SYNTH'],'one full synthetic')]
 complete=[r for r in paired if r['status']=='COMPLETE'];known=[r for r in decisions if r['exact_oracle_available']];decision_stats=dict(active_visits=len(decisions),distinct_case_prefixes=len({(r['case_id'],r['prefix_sha256']) for r in decisions}),distinct_original_instance_U_prefixes=len({(r['instance_id'],r['U'],tuple(r['prefix'])) for r in decisions}),exact_oracle_labels_available=len(known),any_optimal_agreements=sum(r['oracle_any_optimal'] for r in known),equals_PI=sum(r['selected_job']==r['PI_job'] for r in decisions),Q1_tie_visits=sum(r['tie_count']>1 for r in decisions))
 probe_s=sum(c.get('probe_wall_seconds') or 0 for c in costs if c['mode']==MODES[1]);main_s=sum(c.get('main_dfs_wall_seconds') or 0 for c in costs if c['mode']==MODES[1]);online_s=sum(r['online_wall_s'] or 0 for r in paired);oracle_s=sum(r['phase2_oracle_wall_s'] for r in complete);root_s=sum(r['root_only_wall_s'] or 0 for r in paired)
 retention=summaries[0].get('online_median_oracle_retention');conclusion=('The online depth-1 rule is a promising candidate teacher on this fixed pilot: its completed-tree retention and recorded cost are shown above. Root-only labeling and full online deployment remain distinct uses.' if len(complete)==5 and retention is not None and retention>=.5 and online_s<oracle_s else 'The measured tree retention and probe overhead do not establish a general online-use win. Root-label extraction and full online deployment should be judged separately from these tables.')
 text='# Depth-1 PI-continuation expert pilot\n\n## 1. Findings\n\n'+f'{len(complete)}/5 cases completed in both modes. All cases were retained in the prescribed order, with no new screening.\n\n'+table(paired,['case_id','B_PI','V1_root_only','H_online','V_opt','root_only_reduction_pct','online_reduction_pct','root_only_oracle_retention','online_oracle_retention','status'])+'\n'+conclusion+'\n\n## 2. Exact definitions and implementation\n\nB is the published PI continuation under the archived certified fixed U. Q1(P,j)=1+sum of complete B(child) over every insertion position. All remaining jobs are evaluated. A Q1 tie retains the PI job if it is a minimizer, otherwise the smallest original ID. Root-only uses the selected job once then PI everywhere below it; online recomputes this depth-1 rule at every active visited state. Both main walks are uncached and include each pruned or terminal child as one visit. The existing root precheck reports zero visits for a root proof. Each mode uses a fresh process and fresh caches. No exact-oracle hint is passed to the native expert.\n\nThe existing Engine.value(optimal=false) recurrence is reused. Only optional call/hit/logical-sum counter hooks and bound request/hit counters were added to that core; source comparisons and tests verify that the formulas, pruning, PI job rule, seed, child order and old oracle remain unchanged. Ordered full original-job prefixes identify B and bound cache entries within a single instance/U context. PI-H, PE dominance, HGS and legacy TSB/MLSB are absent from this expert.\n\n## 3. Root-choice quality\n\n'+table(paired,['case_id','PI_root_job','depth1_root_job','oracle_optimal_root_jobs','root_tie_count','root_equals_PI','root_any_optimal','root_Qstar_selected_job','root_decision_regret'])+'\nFull Q1 and Q* values are in root_candidate_Q1.csv/jsonl. Q1 is an exact PI-continuation cost, not a globally optimal continuation Q*. Root regret is Q*(chosen)-V*, not V1-V*. Retention fractions use (B-new)/(B-V*) and are N/A if the oracle provides no improvement.\n\n## 4. Aggregate and source-group comparisons\n\n'+table(summaries)+'\nAggregate reductions use the same complete paired cases on both sides. The four residual states come from two Yanasse parents; they are correlated observations, not four independent benchmark instances. The synthetic case is reported separately. The V*<=H<=V1<=B inequalities are checked for every complete case.\n\n## 5. Runtime and work\n\n'+table(costs,['case_id','mode','tree_nodes','decision_count','candidate_Q1_evaluations','probe_B_unique_states','probe_B_calls','probe_B_cache_hits','lower_bound_evaluations','mst_evaluations','probe_wall_seconds','main_dfs_wall_seconds','external_wall_seconds','peak_RSS_bytes','status'])+'\n'+table(paired,['case_id','root_only_wall_s','online_wall_s','phase2_oracle_wall_s','root_only_to_exact_oracle_time_ratio','online_to_exact_oracle_time_ratio'])+f'\nTotal root-only process wall time: {root_s:.6f} s. Total online process wall time: {online_s:.6f} s; native online probe time {probe_s:.6f} s and main-DFS-exclusive-of-probes time {main_s:.6f} s.\n\nProbe states/calls and logical-return sums are computational work, never main-tree nodes. probe_B_logical_node_sum sums complete B values returned across all nested requests and cache hits; it is neither unique state count nor actual CPU work. lower_bound_calls counts requests, while lower_bound_evaluations counts uncached evaluations. Build/test work and runner provenance/hash audits occur outside the per-mode timer and are excluded from the native and process wall measurements. Native total time includes root bounds and decision streaming; setup_wall_seconds covers parsing/input/context setup outside that timer, and external wall time also includes process launch and JSON transfer.\n\nArchived exact-oracle times came from Phase 2 and a separate session/build. The exact oracle emitted all its internal labels, whereas this expert emits main visited decisions. Ratios describe the measured pipelines, not a universal controlled speedup. No million-label throughput is extrapolated from memo hits.\n\n## 6. Online decision streams\n\n'+table([decision_stats])+'\nEach native online trace logs every active visit, including visit ordinals, original IDs, relative depth, all Q1 values, ties and probe deltas. The aggregate stream adds SHA256 identities and agreement only by lookup of actually stored Phase 2 exact labels; unavailable labels have null agreement. These depth-1 labels approximate globally optimal branching and must not be described as exact optimal-oracle training targets. See online_decisions_schema.json.\n\n## 7. Validation and scientific limits\n\nRelease CTest, existing paper regression tests and focused independent forced-root/online recurrence tests passed before the pilot. Tests cover tiny n<=6 states, full Q1 vectors, terminal/root-pruned/singleton states, duplicate tool sets, PI-preserving/non-PI ties, overflow rejection, forced time/memo limits, repeat determinism, cache reuse and a real full-context Phase 2 residual. All five archived B values are independently recomputed by plain fixed-U DFS before preparation is frozen. Source/result/input/binary hashes and test stdout are archived. Censored modes have no completed main-tree count; no partial Q1 choice is used.\n\nThis is the fixed, deliberately nontrivial Phase 2 sample and not a new held-out benchmark. U is frozen to a certified global optimum, so the trees differ from evolving-incumbent search. Root decision agreement alone is not evidence of a smaller full online tree. All five cases are included even when tied or weak.\n\n## 8. Conclusion and reproduction\n\n'+conclusion+' The measured probe cost remains relevant for labeling versus repeatedly applying the expert online. No model was trained and no next experiment was launched.\n\n`python3 scripts/run_pi_depth1_expert_pilot_v1.py all`\n\nUse `prepare`, `run`, `status`, and `report` on the same runner. Stored valid raw attempts are never overwritten or silently rerun. `report` and `status` launch zero solvers. Native diagnostic interface: `ssp_pi_depth1 --mode pi_depth1_q1 --instance FILE --instance-id ORIGINAL_ID --case-id CASE --U OPTIMUM --prefix "[original,job,ids]"`; root-only and online use their explicit mode names.\n\nFiles: manifest.json, reference_lock.json, tests.json, selected_cases.jsonl, paired_results.csv, root_candidate_Q1.csv/jsonl, online_decisions.jsonl, online_decisions_schema.json, cost_counters.csv, raw/, checks/, online_traces/, verification.json and this report. The incomplete n=12 case and Phase 3/4 were not run.\n'
 base.util.atomic(OUT/'REPORT.md',text.encode());prepared();verification=dict(schema_version=1,complete_paired_cases=len(complete),planned_cases=5,planned_modes=10,attempted_modes=len(raw_hashes),complete_modes=sum(c['status']=='COMPLETE' for c in costs),censored_modes=sum(c['status'] not in ('COMPLETE','NOT_RUN') for c in costs),missing_modes=sum(c['status']=='NOT_RUN' for c in costs),tree_inequalities_verified=True,protected_results_unchanged=True,exact_Qstar_used_only_for_reporting=True,prohibited_n12_run=False,phase3_run=False,phase4_run=False,summaries=summaries,decision_statistics=decision_stats,total_root_only_external_seconds=root_s,total_online_external_seconds=online_s,total_online_native_probe_seconds=probe_s,total_online_native_main_seconds=main_s,raw_hashes=raw_hashes,report_sha256=sha(OUT/'REPORT.md'),artifact_hashes={name:sha(OUT/name) for name in ('paired_results.csv','root_candidate_Q1.csv','root_candidate_Q1.jsonl','online_decisions.jsonl','online_decisions_schema.json','cost_counters.csv')},manifest_sha256=sha(OUT/'manifest.json'));save(OUT/'verification.json',verification);print('Completed paired cases:',len(complete),'/5');print(json.dumps(summaries[0],sort_keys=True));print('Report:',OUT/'REPORT.md')
def main(argv=None):
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',nargs='?',choices=('prepare','run','status','report','all'));args=parser.parse_args(argv)
 if not args.command:parser.print_help();return 0
 try:
  if args.command=='all':prepare();run();report()
  else:globals()[args.command]()
  return 0
 except Exception as exc:
  if args.command!='status':OUT.mkdir(exist_ok=True);base.util.atomic(OUT/'BLOCKER.md',('# Depth-1 pilot blocker\n\n'+str(exc)+'\n').encode())
  print('BLOCKER:',exc,file=sys.stderr);return 1
if __name__=='__main__':raise SystemExit(main())
