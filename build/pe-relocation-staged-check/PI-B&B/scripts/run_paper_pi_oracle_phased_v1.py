"""Paper PI proof-tree oracle with explicit Phase 1/2 dispatch; no automatic advancement."""
from __future__ import annotations
import argparse,ctypes,csv,hashlib,io,itertools,json,os,random,statistics,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'results/paper_pi_oracle_phased_v1/phase_1'
sys.path.insert(0,str(ROOT/'tests'))
from test_paper_ssp import write_instance,independent_ktns,dp
import run_mlsb_gap_scoring_v1 as util
EXE=ROOT/'build/ssp_paper.exe'
MODES=('paper_pi','paper_pe','paper_cbb','fixed','oracle')
PYTHON=sys.executable
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def read(p):return json.loads(Path(p).read_text(encoding='utf-8'))
def save(p,v):util.atomic(p,(json.dumps(v,sort_keys=True,indent=2,allow_nan=False)+'\n').encode())
def csvsave(name,rows):
 fields=list(dict.fromkeys(k for r in rows for k in r)) if rows else ['status']
 util.atomic(OUT/name,util.csv_bytes(fields,rows))
def need(x,msg):
 if not x:raise ValueError(msg)
def protected():
 return {p.relative_to(ROOT).as_posix():sha(p) for folder in ('data','results/initializer_research_v2','results/mlsb_gap_scoring_v1','results/mlsb_scoring_disagreement_v1','results/mlsb_width_depth_diagnostic_v1','results/mlsb_width5_bb_v1') for p in (ROOT/folder).rglob('*') if p.is_file()}
def sources():
 return {p.relative_to(ROOT).as_posix():sha(p) for p in [ROOT/'CMakeLists.txt',ROOT/'CODEX_SSP_PAPER_BASELINES_OPTIMAL_TREE_ORACLE_PHASED_STAGE1_ONLY.md',ROOT/'src/paper_ssp/core.hpp',ROOT/'src/paper_ssp/main.cpp',Path(__file__),ROOT/'tests/test_paper_ssp.py',ROOT/'src/instance.cpp',ROOT/'src/instance.hpp']}
def memory_limit():
 if os.name!='nt':return 8*1024**3
 class State(ctypes.Structure):_fields_=[('length',ctypes.c_ulong),('load',ctypes.c_ulong)]+[(x,ctypes.c_ulonglong) for x in ('total','available','page','available_page','virtual','available_virtual','extended')]
 state=State();state.length=ctypes.sizeof(state);ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(state));return min(8*1024**3,int(.8*state.available))
def peak_rss(process):
 if os.name!='nt':return None
 class Counters(ctypes.Structure):_fields_=[('cb',ctypes.c_ulong),('faults',ctypes.c_ulong)]+[(x,ctypes.c_size_t) for x in ('peak','working','paged_peak','paged','nonpaged_peak','nonpaged','page','page_peak')]
 c=Counters();c.cb=ctypes.sizeof(c)
 ok=ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(process._handle),ctypes.byref(c),c.cb)
 return c.peak if ok else None
def execute(request,seconds,cap=None):
 request=dict(request,seconds=seconds);start=time.perf_counter();p=subprocess.Popen([str(EXE)],cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True);peak=0;limit=cap or memory_limit();payload=json.dumps(request)+'\n';reason=None
 while True:
  rss=peak_rss(p);peak=max(peak,rss or 0)
  if peak>limit:reason='MEMORY_LIMIT'
  if time.perf_counter()-start>seconds+60:reason='WATCHDOG_TIMEOUT'
  if reason:
   p.kill();stdout,stderr=p.communicate();output={'status':reason};break
  try:stdout,stderr=p.communicate(input=payload,timeout=.1);break
  except subprocess.TimeoutExpired:payload=None
 else:raise AssertionError('unreachable')
 peak=max(peak,peak_rss(p) or 0)
 if not reason:
  output=json.loads(stdout);need(p.returncode in (0,2),'Paper executable failed: '+stdout+stderr)
 return dict(request=request,argv=[str(EXE)],cwd=str(ROOT),stdout=stdout,stderr=stderr,exit_code=p.returncode,output=output,external_seconds=time.perf_counter()-start,peak_RSS=peak,memory_limit_bytes=limit)
def checked(cmd):
 p=subprocess.run(cmd,cwd=ROOT,capture_output=True,text=True);need(p.returncode==0,'Build/test failure '+str(cmd)+'\n'+p.stdout+p.stderr);return dict(argv=cmd,exit_code=p.returncode,stdout=p.stdout,stderr=p.stderr)
def prechecked():
 m=read(OUT/'manifest.json');need(m['phase']==1 and m['HGS_seed']==42,'Phase/seed lock')
 for p,h in {**m['sources'],**m['protected_files'],**m['input_hashes']}.items():need(sha(ROOT/p)==h,'Frozen file changed: '+p)
 need(sha(EXE)==m['binary_sha256'],'Paper binary changed');return m
def conformance():
 return '''# Paper conformance

Authoritative source: https://arxiv.org/html/2609.03219v1 (Sections 3–8, Algorithms 1–2). IGA source: https://github.com/INFORMSJoC/2023.0474 and https://doi.org/10.1287/ijoc.2023.0474 (Algorithm 1). No third-party source was copied.

| Component | Status | Evidence / limitation |
| --- | --- | --- |
| PI seed / job selection / insertion order | IMPLEMENTED / TESTED | Symmetric-difference pair, max-min union, numeric-ID ties, increasing insertion position |
| PI L1 / L2 / L3 | IMPLEMENTED / TESTED | All size-0/1/2 Omega sets; deterministic Kruskal and Algorithm 1 deletions; separate bound records |
| PE L4 / Propositions 5 and 6 | IMPLEMENTED / TESTED | KTNS configurations, all positions p, dominance-enabled versus disabled exact tests |
| PI-H | IMPLEMENTED / HEURISTIC | Favored child, completion construction, local-swap fathoming; never used by the exact oracle |
| IGA / KTNS | IMPLEMENTED / TESTED | Interval insertion and next-use KTNS; free initial filling; independent exhaustive magazine DP checks |
| C-B&B with enriched HGS | NOT VERIFIED / NOT EXECUTED | No verified licensed enriched HGS integration. `paper_cbb` returns NOT_VERIFIED; no replacement is labeled C-B&B. This is a missing deliverable, not a successful full paper reproduction. |
| HGS parameters | FIXED | User-specified seed 42; Delta=4 and preliminary limit 0.001 s are specified but integration is unavailable |

The set implementation follows the published mathematical IGA interval rule, without claiming the published O(cn) storage implementation. For partial sequences using fewer than c tools, the free initial loading correction is min(c, number of used tools). For Algorithm 1 invoked on an empty PI prefix, a singleton/empty MST has weight zero; when no edge exists the sole remaining job is removed. This defines the otherwise empty w-star set without changing a bound value. Full tool universes are retained for PI bounds. PI/PE ordinary runs begin with input-order incumbents, while the proof-tree pair uses the independently certified optimum and the same root. C-B&B certification is never fabricated from heuristic pruning.

All results are Phase 1 only. Legacy sources, catalogs, and archived campaigns are protected by hashes.
'''
def prepare():
 OUT.mkdir(parents=True,exist_ok=True);(OUT/'instances').mkdir(exist_ok=True);(OUT/'runs').mkdir(exist_ok=True)
 if (OUT/'manifest.json').exists():prechecked();print('Existing Phase 1 preparation verified.');return
 initial=protected();setup=time.perf_counter()
 tests=[checked(c) for c in (['cmake','-S','.','-B','build','-DCMAKE_BUILD_TYPE=Release'],['cmake','--build','build','--config','Release','-j','4'],['ctest','--test-dir','build','-C','Release','--output-on-failure','--timeout','60'],[PYTHON,'-m','unittest','discover','-s','tests','-p','test_paper_ssp.py','-v'])]
 audit=[];selected=[];screening=[]
 for n in (6,7,8):
  start=time.perf_counter();rng=random.Random(4902026+10007*n);accepted=0;m=n+3;c=(m+1)//2
  for idx in range(300):
   if time.perf_counter()-start>=600:break
   jobs=[sorted(rng.sample(range(m),rng.randint(2,min(c,4)))) for _ in range(n)]
   ident=f'phase1_n{n}_candidate{idx:03d}';raw=dict(instance_id=ident,n=n,m=m,c=c,jobs=jobs,candidate_idx=idx);raw['canonical_sha256']=util.digest(raw)
   record=dict(raw,reason='PENDING');audit.append(record)
   util.atomic(OUT/'candidate_audit.jsonl',(''.join(json.dumps(x,sort_keys=True)+'\n' for x in audit)).encode())
   if set().union(*map(set,jobs))!=set(range(m)):record['reason']='UNUSED_TOOL';continue
   path=OUT/'instances'/(ident+'.ssp');write_instance(path,list(map(set,jobs)),m,c)
   evidence=execute(dict(instance=str(path),mode='screen'),max(.01,600-(time.perf_counter()-start)))
   o=evidence['output'];record['screen']=evidence
   if o['status']!='COMPLETE':record['reason']='SCREENING_INCOMPLETE';break
   record.update(U=o['objective'],root_bounds=o['root_bounds'],baseline_nodes=o['baseline_nodes'])
   if o['root_bounds'][3]>=o['objective']:record['reason']='ROOT_PROOF_NO_BRANCH_LABEL';continue
   if o['baseline_nodes']<(10 if n==6 else 20):record['reason']='BASELINE_BELOW_THRESHOLD';continue
   # Independent exhaustive objective check and a magazine-state DP check of the winning order.
   sets=list(map(set,jobs));opt=min(independent_ktns(sets,m,c,p) for p in itertools.permutations(range(n)))
   need(opt==o['objective']==dp(sets,m,c,o['optimal_order']),'Independent selected-instance objective mismatch '+ident)
   check=execute(dict(instance=str(path),mode='frozen_dfs',order=o['optimal_order'],U=opt),300)
   need(check['output']['status']=='COMPLETE' and check['output']['tree_nodes']==o['baseline_nodes'],'Frozen baseline traversal mismatch '+ident)
   record['reason']='ACCEPTED';record['independent_verification']=dict(exhaustive_KTNS_optimum=opt,magazine_DP_optimum=opt,frozen_DFS=check)
   selected.append(dict(raw,path=path.relative_to(ROOT).as_posix(),U=opt,optimal_order=o['optimal_order'],root_bounds=o['root_bounds'],baseline_nodes=o['baseline_nodes'],instance_sha256=sha(path)));accepted+=1
   print('Selected',ident,'U',opt,'baseline',o['baseline_nodes'],flush=True)
   if accepted==2:break
  screening.append(dict(n=n,accepted=accepted,scanned=sum(r['n']==n for r in audit),seconds=time.perf_counter()-start,status='COMPLETE' if accepted==2 else 'SCREENING_INCOMPLETE' if time.perf_counter()-start>=600 else 'QUOTA_SHORTFALL'))
 util.atomic(OUT/'candidate_audit.jsonl',(''.join(json.dumps(x,sort_keys=True)+'\n' for x in audit)).encode())
 save(OUT/'selection.json',dict(phase=1,target=6,instances=selected,screening=screening,seed=4902026,HGS_seed=42))
 csvsave('instances.csv',[{k:v for k,v in r.items() if k not in ('jobs','optimal_order','root_bounds')} for r in selected])
 util.atomic(OUT/'PAPER_CONFORMANCE.md',conformance().encode())
 need(initial==protected(),'Protected archive modified during preparation')
 inputfiles=[OUT/'selection.json',OUT/'candidate_audit.jsonl',OUT/'instances.csv',OUT/'PAPER_CONFORMANCE.md']+[ROOT/r['path'] for r in selected]
 save(OUT/'manifest.json',dict(schema_version=1,phase=1,HGS_seed=42,sources=sources(),binary_sha256=sha(EXE),protected_files=initial,input_hashes={p.relative_to(ROOT).as_posix():sha(p) for p in inputfiles},tests=tests,environment=util.environment(),setup_seconds=time.perf_counter()-setup,screening=screening,oracle_seconds=900,phase_seconds=10800,memo_limit=5000000))
 print('Phase 1 frozen:',len(selected),'selected; no scientific oracle invoked.',flush=True)
def run():
 m=prechecked();selection=read(OUT/'selection.json')['instances'];start=time.perf_counter()
 timing=OUT/'execution_clock.json'
 clock=read(timing) if timing.exists() else dict(accumulated_seconds=0)
 for i in selection:
  for mode in MODES:
   path=OUT/'runs'/(i['instance_id']+'__'+mode+'.json')
   if path.exists():
    old=read(path);need(old['instance_sha256']==i['instance_sha256'] and old['binary_sha256']==m['binary_sha256'],'Saved run provenance');continue
   if clock['accumulated_seconds']+time.perf_counter()-start>=10800:
    save(path,dict(instance_id=i['instance_id'],mode=mode,instance_sha256=i['instance_sha256'],binary_sha256=m['binary_sha256'],output={'status':'NOT_RUN_PHASE_CAP'}));continue
   prechecked();req=dict(instance=str(ROOT/i['path']),mode=mode)
   if mode in ('fixed','oracle'):req.update(order=i['optimal_order'],U=i['U'])
   r=execute(req,900 if mode=='oracle' else 300);r.update(instance_id=i['instance_id'],mode=mode,instance_sha256=i['instance_sha256'],binary_sha256=m['binary_sha256'])
   if r['output']['status']=='COMPLETE':
    need(r['output']['objective']==i['U'],'Objective mismatch '+i['instance_id']+' '+mode)
    if mode=='fixed':need(r['output']['tree_nodes']==i['baseline_nodes'],'Fixed-U comparator mismatch')
    if mode=='oracle':need(r['output']['tree_nodes']<=i['baseline_nodes'],'Oracle worse than baseline')
   save(path,r);print(i['instance_id'],mode,r['output']['status'],r['output'].get('tree_nodes'),flush=True)
   clock['accumulated_seconds']+=time.perf_counter()-start;save(timing,clock);start=time.perf_counter()
 clock['accumulated_seconds']+=time.perf_counter()-start;save(timing,clock)
def status():
 if not (OUT/'manifest.json').exists():print('Phase 1 not prepared');return
 prechecked();s=read(OUT/'selection.json');print('Phase 1 target 6; selected',len(s['instances']))
 for i in s['instances']:
  print(i['instance_id'],{mode:read(p)['output']['status'] if (p:=OUT/'runs'/(i['instance_id']+'__'+mode+'.json')).exists() else 'NOT_RUN' for mode in MODES})
def report():
 m=prechecked();s=read(OUT/'selection.json');pairs=[];baselines=[];bounds=[]
 for i in s['instances']:
  results={mode:read(p) if (p:=OUT/'runs'/(i['instance_id']+'__'+mode+'.json')).exists() else {'output':{'status':'NOT_RUN'}} for mode in MODES}
  for mode,r in results.items():
   o=r['output'];baselines.append(dict(instance_id=i['instance_id'],mode=mode,status=o['status'],objective=o.get('objective') if o['status']=='COMPLETE' else None,tree_nodes=o.get('tree_nodes'),elapsed=o.get('elapsed_seconds'),peak_RSS=r.get('peak_RSS'),preprocessing_nodes=None,exact_proof_nodes=o.get('tree_nodes') if mode in ('paper_pi','paper_pe') else None))
  b=results['fixed']['output'];o=results['oracle']['output'];complete=b['status']==o['status']=='COMPLETE';n=b.get('tree_nodes');v=o.get('tree_nodes');q=o.get('Q',[]);win=min((x['cost'] for x in q),default=None);arg=[x['job'] for x in q if x['cost']==win]
  if complete:need(0<v<=n==i['baseline_nodes'],'Invalid completed pair')
  pairs.append(dict(instance_id=i['instance_id'],n=i['n'],m=i['m'],c=i['c'],U=i['U'],root_LB=i['root_bounds'][3],V_PI=n if complete else None,V_opt=v if complete else None,absolute_savings=n-v if complete else None,reduction_pct=100*(n-v)/n if complete else None,PI_first_job=o.get('PI_first_job'),optimal_job=min(arg) if arg else None,Q_vector=json.dumps(q,sort_keys=True),optimal_argmin_ties=len(arg),oracle_DP_states=o.get('unique_DP_states'),label_states=o.get('label_states'),bound_evals=o.get('bound_evals'),MST_evals=o.get('MST_evals'),cache_hits=o.get('cache_hits'),peak_RSS=results['oracle'].get('peak_RSS'),elapsed=o.get('elapsed_seconds'),status='COMPLETE' if complete else 'ORACLE_INCOMPLETE'))
  bounds.append(dict(instance_id=i['instance_id'],L1=i['root_bounds'][0],L2=i['root_bounds'][1],L3=i['root_bounds'][2],LB=i['root_bounds'][3],U=i['U']))
 csvsave('baseline_runs.csv',baselines);csvsave('paired_oracle_results.csv',pairs);csvsave('bounds_audit.csv',bounds)
 good=[r for r in pairs if r['status']=='COMPLETE'];reductions=[r['reduction_pct'] for r in good];median=statistics.median(reductions) if good else None;wins=sum(r['absolute_savings']>0 for r in good);weighted=100*(1-sum(r['V_opt'] for r in good)/sum(r['V_PI'] for r in good)) if good else None
 classification='PROMISING' if len(good)>=5 and median>=20 and wins>=3 else 'WEAK' if len(good)>=5 and median<5 and wins<=1 else 'MIXED / INCONCLUSIVE'
 def table(rows):
  if not rows:return 'No rows.\n'
  fields=list(rows[0]);fmt=lambda x:'N/A' if x is None else f'{x:.2f}' if isinstance(x,float) else str(x)
  return '| '+' | '.join(fields)+' |\n| '+' | '.join('---' for _ in fields)+' |\n'+'\n'.join('| '+' | '.join(fmt(r.get(k)) for k in fields)+' |' for r in rows)+'\n'
 count=sum(r.get('label_states',0) or 0 for r in good);elapsed=sum(r['elapsed'] for r in good);perlabel=elapsed/count if count else None
 summary=dict(target=6,selected=len(pairs),certified=len(pairs),completed_nontrivial_pairs=len(good),wins=wins,median_reduction_pct=median,aggregate_reduction_pct=weighted,min_reduction_pct=min(reductions,default=None),max_reduction_pct=max(reductions,default=None),classification=classification,exact_internal_labels=count,oracle_seconds=elapsed,seconds_per_internal_label=perlabel)
 text='# Phase 1: paper PI optimal proof-tree oracle\n\n## 1. Executive finding\n\n'+table([summary])+'\n## 2. Paper conformance\n\n'+conformance().replace('# Paper conformance\n','')+'\n## 3. Deterministic selection audit\n\nSeed 4902026 + 10007*n; n=6,7,8 only; m=n+3, c=(m+1)//2. First two eligible candidates per n, baseline thresholds 10/20/20, up to 300 candidates and 600 seconds per n. No oracle scores used in selection. All rejected inputs and accepted requirements/orders are in candidate_audit.jsonl and selection.json.\n\n'+table(s['screening'])+'\n## 4. Ordinary baselines and frozen comparator\n\n'+table(baselines)+'\nOrdinary PI/PE improve an input-order incumbent; frozen PI and oracle use the independently certified U*. C-B&B NOT_VERIFIED is a visible missing component. Its objective and node counts are not reported.\n\n## 5. Paired oracle results\n\n'+table(pairs)+'\n## 6. Completed-pair aggregates\n\n'+table([dict(n=n,completed=len(z),wins=sum(r['absolute_savings']>0 for r in z),PI_nodes=sum(r['V_PI'] for r in z),optimal_nodes=sum(r['V_opt'] for r in z)) for n in (6,7,8) for z in [[r for r in good if r['n']==n]]])+'\nRoot proofs and incomplete runs do not enter reductions. Losses invalidate a case. The sample is deliberately enriched for nontrivial PI trees and establishes no generalization or superiority to PE/C-B&B.\n\n## 7. Heavy-label feasibility\n\n'+table([dict(internal_exact_labels=count,oracle_seconds=elapsed,seconds_per_label=perlabel,extrapolated_seconds_10k=10000*perlabel if perlabel else None,extrapolated_seconds_1M=1000000*perlabel if perlabel else None)])+'\nThroughput is an explicit extrapolation from correlated internal states of n<=8 full-instance oracles, not measured scalability or independent-label sampling. Peak working-set RSS and actual memo/probe counts are saved per run.\n\n## 8. Predeclared pilot interpretation\n\n'+classification+'. PROMISING requires at least five completed active pairs, median reduction at least 20%, and at least three improvements; WEAK requires at least five pairs, median below 5%, and at most one improvement.\n\n## 9. Next-phase recommendation\n\n'+('Phase 2 appears justified for testing scale, subject to explicit user authorization.' if classification=='PROMISING' else 'The current evidence does not meet the predeclared promising threshold. Review the completed results and conformance gaps before considering Phase 2.')+' HGS/C-B&B conformance is unresolved; n<=8 timing does not establish larger-state oracle feasibility. No Phase 2 data or processes were generated.\n\n## 10. Reproduction and integrity\n\n`python3 scripts/run_paper_pi_oracle_phased_v1.py all --phase 1`\n\n`python3 scripts/run_paper_pi_oracle_phased_v1.py report --phase 1` regenerates this report without solver execution. `status --phase 1` is read-only. Inputs, tests, sources, binary, environment and protected archives are hashed in manifest.json. HGS seed 42 is frozen by user instruction. Each scientific slot is atomic and resumable. Screening/build duration is separate from scientific execution.\n'
 util.atomic(OUT/'REPORT.md',text.encode());prechecked()
 save(OUT/'verification.json',dict(schema_version=1,phase=1,summary=summary,legacy_integrity=True,phase2_processes=0,root_bounds_verified=True,selected_objectives_independently_verified=True,tests=m['tests'],report_sha256=sha(OUT/'REPORT.md'),data_sha256={p.name:sha(p) for p in (OUT/'baseline_runs.csv',OUT/'paired_oracle_results.csv',OUT/'bounds_audit.csv')},HGS_seed=42,full_paper_reproduction=False))
 print(json.dumps(summary,sort_keys=True));print('Report:',OUT/'REPORT.md')
def main():
 parser=argparse.ArgumentParser(description=__doc__,epilog='Phase 2: python3 scripts/run_paper_pi_oracle_phased_v1.py all --phase 2. Read-only status: status --phase 2. Stored-data report: report --phase 2. Phases 3/4 remain blocked.');parser.add_argument('command',nargs='?',choices=('prepare','run','status','report','all'));parser.add_argument('--phase',type=int,default=1,choices=(1,2,3,4));args=parser.parse_args()
 if not args.command:parser.print_help();return 0
 if args.phase==2:
  from paper_phase2 import dispatch
  return dispatch(args.command)
 if args.phase!=1:parser.error('Phases 3 and 4 require a separate explicit user instruction; only Phase 2 is currently authorized')
 try:
  if args.command=='all':prepare();run();report()
  else:globals()[args.command]()
  return 0
 except Exception as e:
  if args.command!='status':OUT.mkdir(parents=True,exist_ok=True);save(OUT/'BLOCKER.json',dict(error=str(e)))
  print('BLOCKER:',e,file=sys.stderr);return 1
if __name__=='__main__':raise SystemExit(main())
