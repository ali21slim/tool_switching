"""Frozen 48 x 11 initializer experiment. Standard library; sequential only."""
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
import shutil
import statistics as stats
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'results/initializer_experiment_A'
V1=ROOT/'results/initializer_campaign_v1'
METHODS=('baseline','dijkstra_full','astar_full','dijkstra_no_anytime','dijkstra_goal_only',
         'astar_no_anytime','astar_goal_only','ms_count_dijkstra','ms_time_dijkstra','ms_count_astar','ms_time_astar')
SETTINGS=dict(max_expansions=3000,frontier_cap=256,eviction_limit=3,greedy_completion_stride=100)
EXPLORATION=('pop_digest','expansions','popped_states','generated_successors','deduplicated_states',
             'discarded_frontier_states','maximum_frontier_size','goal_states_found','maximum_popped_depth','zero_cost_successors')
PHASES=('baseline','prefix','completion','goal','refinement','verification')
COUNTERS=tuple(k for k in EXPLORATION if k!='pop_digest')+(
    'anytime_greedy_completions','terminal_greedy_completions','frontier_completion_candidates',
    'anytime_greedy_improvements','multistart_completions','multistart_improvements','prefix_candidates_examined',
    'prefix_duplicates_skipped','unique_prefixes_emitted','total_ktns_calls')+tuple(p+'_ktns_calls' for p in PHASES)
TIMES=('baseline_elapsed_ms','search_elapsed_ms','total_elapsed_ms','candidate_generation_elapsed_ms','completion_elapsed_ms','time_budget_overrun_ms')
REGRESSION=('baseline_U','baseline_permutation','method_raw_U','method_refined_U','returned_U','returned_permutation','method_best_permutation','method_best_source')
OBJECTIVES=('baseline_U','method_raw_U','method_refined_U','returned_U')
PREPARATION=[]


class CorrectnessError(RuntimeError):
    pass


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atomic(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+'.tmp')
    with tmp.open('wb') as f:
        f.write(data); f.flush(); os.fsync(f.fileno())
    os.replace(tmp,path)


def save(path,value):
    atomic(path,(json.dumps(value,indent=2,allow_nan=False)+'\n').encode())


def decode(text):
    def reject(token): raise ValueError('Nonfinite JSON: '+token)
    return json.loads(text,parse_constant=reject)


def read_json(path): return decode(path.read_text(encoding='utf-8'))


def csv_rows(path):
    with path.open(encoding='utf-8',newline='') as f: return list(csv.DictReader(f))


def v1_hashes():
    return {p.relative_to(ROOT).as_posix():digest(p) for p in sorted(V1.rglob('*')) if p.is_file()}


def selection():
    # Preserve the original identity computation, independently hash CSV bytes.
    import run_initializer_campaign as original
    content=(V1/'selection.csv').read_bytes()
    identity=hashlib.sha256(original.SELECTION_CSV.encode()).hexdigest()
    old=read_json(V1/'manifest.json')
    if identity!='619e1fd366aa39f1ce4af88b3a92e52148a451b911febfa7f90a318ab51add8d' or old['identity']['selection_sha256']!=identity:
        raise ValueError('V1 selection identity mismatch')
    if content!=original.SELECTION_CSV.encode(): raise ValueError('V1 frozen CSV bytes differ')
    if digest(ROOT/'data/catalog.csv')!='365c6f1e76efa7628276a1db2480451cab4fd9a8c6638af7f19f4564dd8f7f84':
        raise ValueError('catalog hash mismatch')
    rows=list(csv.DictReader(io.StringIO(content.decode())))
    catalog={r['instance_id']:r for r in csv_rows(ROOT/'data/catalog.csv')}
    if len(rows)!=48 or len({r['instance_id'] for r in rows})!=48 or len({r['canonical_sha256'] for r in rows})!=48:
        raise ValueError('selection must contain exactly 48 unique IDs/hashes')
    for r in rows:
        actual=catalog.get(r['instance_id'],{})
        if actual.get('split')!='train' or any(actual.get(k)!=v for k,v in r.items()): raise ValueError('catalog metadata mismatch: '+r['instance_id'])
        path=ROOT/r['normalized_path']
        if not path.is_file() or digest(path)!=r['canonical_sha256']: raise ValueError('missing or incorrect frozen input: '+str(path))
        lines=path.read_text().splitlines()
        if lines[0]!='SSP1' or list(map(int,lines[1].split()))!=[int(r[k]) for k in ('n_jobs','n_tools','capacity')]: raise ValueError('dimensions mismatch')
    # Read report/CSV as requested; wrappers remain authoritative for exact orders.
    (V1/'REPORT.md').read_text(encoding='utf-8')
    if (V1/'runs.csv').exists(): csv_rows(V1/'runs.csv')
    for method,total in [('baseline',5518),('dijkstra',5330),('astar',5329)]:
        old_total=sum(history(r,method)['returned_U'] for r in rows)
        if old_total!=total: raise ValueError('historical aggregate mismatch: '+method)
    return content,rows


def history(row,method):
    return read_json(V1/'runs'/f"{row['instance_id']}__{method}.json")['output']


def checked(args):
    args=list(map(str,args)); print('Preparation: '+subprocess.list2cmdline(args),flush=True)
    p=subprocess.run(args,cwd=ROOT,capture_output=True,text=True)
    PREPARATION.append(dict(command=args,exit_code=p.returncode,stdout=p.stdout,stderr=p.stderr))
    if p.returncode: raise RuntimeError('Preparation failed: '+repr(args)+'\n'+p.stdout+p.stderr)


def prepare():
    if sys.version_info<(3,11): raise RuntimeError('Python 3.11+ required')
    if not shutil.which('cmake'): raise RuntimeError('CMake missing; use README Windows PATH setup')
    checked([sys.executable,'scripts/audit_benchmarks.py'])
    checked(['cmake','-S','.','-B','build','-DCMAKE_BUILD_TYPE=Release'])
    checked(['cmake','--build','build','--config','Release','-j','4'])
    checked(['ctest','--test-dir','build','-C','Release','--output-on-failure'])
    checked([sys.executable,'-m','unittest','discover','-s','tests','-p','test_*.py'])
    for name in ('build/Release/ssp_initializer.exe','build/ssp_initializer.exe','build/Release/ssp_initializer','build/ssp_initializer'):
        if (ROOT/name).is_file(): return ROOT/name
    raise RuntimeError('Release initializer executable missing')


def get_manifest(exe,content):
    paths=[ROOT/'CMakeLists.txt',ROOT/'README.md',ROOT/'CODEX_SSP_EXPERIMENT_A_GRAPH_VS_MULTISTART_ABLATIONS.md',ROOT/'SSP_GRAPH_CAMPAIGN_V2_SELECTION.csv']
    for folder in ('src','scripts','tests'):
        paths += [p for p in (ROOT/folder).rglob('*') if p.is_file() and p.suffix in ('.cpp','.hpp','.py','.ssp')]
    compiler_path=None
    for line in (ROOT/'build/CMakeCache.txt').read_text().splitlines():
        if line.startswith('CMAKE_CXX_COMPILER:FILEPATH='): compiler_path=line.split('=',1)[1]
    compiler=subprocess.run([compiler_path,'--version'],capture_output=True,text=True).stdout if compiler_path else 'unknown'
    git=subprocess.run(['git','rev-parse','HEAD'],cwd=ROOT,capture_output=True,text=True)
    identity=dict(settings=SETTINGS,depth_milestone=5,method_order=list(METHODS),watchdog_seconds=120,
                  prefix_depths=[1,2,3,5,8,13],duplicate_limit=20000,time_safety_cap=10000,
                  executable=exe.relative_to(ROOT).as_posix(),executable_sha256=digest(exe),
                  sources={p.relative_to(ROOT).as_posix():digest(p) for p in sorted(paths)},
                  selection_bytes_sha256=hashlib.sha256(content).hexdigest(),catalog_sha256=digest(ROOT/'data/catalog.csv'),
                  v1_manifest=read_json(V1/'manifest.json'),v1_files=v1_hashes(),
                  historical_returned_sums=dict(baseline=5518,dijkstra=5330,astar=5329),
                  git_revision=git.stdout.strip() if git.returncode==0 else None,
                  os=platform.platform(),cpu=platform.processor() or os.environ.get('PROCESSOR_IDENTIFIER','unknown'),
                  python=sys.version,compiler=compiler,compiler_path=compiler_path)
    signature=hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()
    path=OUT/'manifest.json'
    if path.exists():
        m=read_json(path)
        if m['identity']!=identity or m['signature']!=signature: raise ValueError('manifest provenance mismatch')
        return m
    m=dict(identity=identity,signature=signature,created_utc=dt.datetime.now(dt.timezone.utc).isoformat(),preparation=PREPARATION)
    save(path,m); return m


def integer(x): return type(x) is int and x>=0


def targets(method,reference):
    if not method.startswith('ms_'): return None,None
    if reference is None: raise ValueError('Cannot derive a missing reference budget')
    if method.startswith('ms_count_'): return reference['anytime_greedy_completions']+reference['terminal_greedy_completions'],None
    return None,reference['search_elapsed_ms']


def validate(o,row,method,target=(None,None),baseline=None,full=None):
    if not isinstance(o,dict) or o.get('status')!='COMPLETED' or o.get('instance')!=row['normalized_path'] or o.get('method')!=method:
        raise ValueError('incorrect output identity/status')
    for k in ('n_jobs','n_tools','capacity'):
        if o.get(k)!=int(row[k]): raise ValueError('incorrect dimensions')
    for k in COUNTERS:
        if not integer(o.get(k)): raise ValueError('invalid counter: '+k)
    for k in TIMES:
        if type(o.get(k)) not in (int,float) or not math.isfinite(o[k]) or o[k]<0: raise ValueError('invalid time: '+k)
    for k in ('used_emergency_fallback','prefix_generator_exhausted','safety_cap_hit'):
        if type(o.get(k)) is not bool: raise ValueError('invalid boolean: '+k)
    emergency=o['used_emergency_fallback']
    for k in OBJECTIVES:
        if k not in o or (not integer(o[k]) and not (emergency and k in ('method_raw_U','method_refined_U') and o[k] is None)):
            raise ValueError('invalid objective: '+k)
    for k in ('baseline_permutation','returned_permutation','method_best_permutation','method_raw_permutation'):
        p=o.get(k)
        if emergency and k.startswith('method_') and p is None: continue
        if not isinstance(p,list) or any(type(j) is not int for j in p) or sorted(p)!=list(range(int(row['n_jobs']))): raise ValueError('invalid permutation: '+k)
    if (o.get('target_completions'),o.get('target_search_ms'))!=target: raise ValueError('wrong target budget')
    if emergency:
        if o['method_best_source']!='none' or o['method_raw_U'] is not None or o['method_refined_U'] is not None or o['method_best_permutation'] is not None or o['method_raw_permutation'] is not None:
            raise ValueError('invalid no-candidate fallback')
    elif o['method_refined_U']>o['method_raw_U']: raise ValueError('refinement increased cost')
    use_method=not emergency and o['method_refined_U']<o['baseline_U']
    if o['returned_U']!=(o['method_refined_U'] if use_method else o['baseline_U']) or o['returned_permutation']!=(o['method_best_permutation'] if use_method else o['baseline_permutation']):
        raise ValueError('incorrect baseline fallback')
    if baseline and any(o[k]!=baseline[k] for k in ('baseline_U','baseline_permutation')): raise ValueError('inconsistent baseline')
    if o['total_ktns_calls']!=sum(o[p+'_ktns_calls'] for p in PHASES): raise ValueError('KTNS phase sum mismatch')
    if o['verification_ktns_calls']!=(1 if emergency else 3): raise ValueError('missing executable KTNS checks')
    if o['popped_states']!=o['expansions'] or o['expansions']>3000 or o['maximum_frontier_size']>256: raise ValueError('graph budget mismatch')
    if o['terminal_greedy_completions']!=o['frontier_completion_candidates'] or len(o.get('terminal_prefixes',[]))!=o['terminal_greedy_completions'] or o['terminal_greedy_completions']>8:
        raise ValueError('terminal counters inconsistent')
    if o['anytime_greedy_completions']>31+int(row['n_jobs'])//5 or o['anytime_greedy_improvements']>o['anytime_greedy_completions']: raise ValueError('anytime counter mismatch')
    if o['anytime_greedy_completions']==0:
        if o.get('anytime_greedy_best_U') is not None or o['anytime_greedy_improvements']!=0: raise ValueError('disabled anytime metadata')
    elif not integer(o.get('anytime_greedy_best_U')): raise ValueError('missing anytime objective')
    if o['completion_elapsed_ms']>o['search_elapsed_ms'] or o['candidate_generation_elapsed_ms']>o['search_elapsed_ms'] or o['baseline_elapsed_ms']+o['search_elapsed_ms']>o['total_elapsed_ms']+.01:
        raise ValueError('time accounting mismatch')
    if method=='baseline':
        if emergency or o['method_best_source']!='none' or o['search_elapsed_ms']!=0 or any(o[k] for k in COUNTERS if k not in ('baseline_ktns_calls','verification_ktns_calls','total_ktns_calls')) or o['pop_digest'] is not None:
            raise ValueError('baseline performed extra work')
    elif method.startswith('ms_'):
        if o['method_best_source']!=('none' if emergency else 'multistart') or o['pop_digest'] is not None or any(o[k] for k in EXPLORATION if k!='pop_digest') or o['goal_ktns_calls'] or o['anytime_greedy_completions'] or o['terminal_greedy_completions']:
            raise ValueError('multistart graph contamination')
        if o['unique_prefixes_emitted']!=o['multistart_completions'] or o['prefix_candidates_examined']!=o['prefix_duplicates_skipped']+o['unique_prefixes_emitted'] or o['multistart_improvements']>o['multistart_completions']:
            raise ValueError('multistart counters mismatch')
        if target[0] is not None and o['multistart_completions']!=target[0] and not o['prefix_generator_exhausted']: raise ValueError('completion-count target mismatch')
        if target[0] is not None and o['multistart_completions']>target[0]: raise ValueError('too many completions')
        if target[1] is not None:
            if o['multistart_completions']<1 or o['multistart_completions']>10000: raise ValueError('time completion bounds')
            if o['candidate_generation_elapsed_ms']<target[1] and not o['prefix_generator_exhausted'] and not o['safety_cap_hit']: raise ValueError('early time stopping')
    else:
        if not isinstance(o.get('pop_digest'),str) or not re.fullmatch('[0-9a-f]{16}',o['pop_digest']): raise ValueError('invalid pop digest')
        if o['multistart_completions'] or o['prefix_ktns_calls'] or o['candidate_generation_elapsed_ms']: raise ValueError('graph multistart contamination')
        if o['method_best_source'] not in ('none','goal','anytime','terminal'): raise ValueError('invalid graph source')
        if not method.endswith('_full') and o['anytime_greedy_completions']: raise ValueError('anytime ablation violated')
        if method.endswith('_goal_only'):
            if o['terminal_greedy_completions'] or o['completion_elapsed_ms'] or o['completion_ktns_calls']: raise ValueError('goal-only ablation violated')
            if emergency!=(o['goal_states_found']==0) or (not emergency and o['method_best_source']!='goal'): raise ValueError('goal-only hidden candidate')
        if full:
            if any(o[k]!=full[k] for k in EXPLORATION): raise CorrectnessError('Graph exploration invariant mismatch: '+row['instance_id']+' '+method)
            if method.endswith('_no_anytime') and o['terminal_prefixes']!=full['terminal_prefixes']: raise CorrectnessError('Terminal prefix invariant mismatch')
    expected=max(0,o['search_elapsed_ms']-target[1]) if target[1] is not None else 0
    if not math.isclose(o['time_budget_overrun_ms'],expected,abs_tol=1e-7): raise ValueError('overrun mismatch')


def regression(o,row,method):
    legacy={'baseline':'baseline','dijkstra_full':'dijkstra','astar_full':'astar'}.get(method)
    if legacy:
        prior=history(row,legacy)
        differences={k:dict(expected=prior[k],actual=o.get(k)) for k in REGRESSION if o.get(k)!=prior[k]}
        if differences: raise CorrectnessError('V1 regression mismatch: '+row['instance_id']+' '+method+' '+json.dumps(differences))


def run_one(exe,row,method,signature,baseline=None,reference=None,full=None):
    dependency=method.rsplit('_',1)[1]+'_full' if method.startswith('ms_') else None
    target=targets(method,reference) if not dependency or reference is not None else (None,None)
    args=[str(exe),'--instance',row['normalized_path'],'--method',method]
    for k,v in SETTINGS.items(): args+=['--'+k.replace('_','-'),str(v)]
    if target[0] is not None: args+=['--target-completions',str(target[0])]
    if target[1] is not None: args+=['--target-search-ms',repr(target[1])]
    path=OUT/'runs'/f"{row['instance_id']}__{method}.json"
    identity=dict(signature=signature,instance=row,method=method,target_completions=target[0],target_search_ms=target[1],dependency_method=dependency)
    if path.exists():
        w=read_json(path)
        if any(w.get(k)!=v for k,v in identity.items()): raise ValueError('wrapper provenance mismatch: '+str(path))
        expected_executed=dependency is None or reference is not None
        if w.get('executed')!=expected_executed or w.get('command')!=(args if expected_executed else None): raise ValueError('saved execution identity mismatch')
        if w['status']=='VALID':
            if w['exit_code']!=0 or decode(w['stdout'])!=w['output']: raise ValueError('corrupt saved wrapper')
            validate(w['output'],row,method,target,baseline,full); regression(w['output'],row,method)
        elif w['status'] not in ('TIMEOUT','ERROR','DEPENDENCY_ERROR'): raise CorrectnessError('saved correctness failure: '+str(path))
        if not expected_executed and w['status']!='DEPENDENCY_ERROR': raise ValueError('invalid dependency record')
        return w,True
    w=dict(**identity,status='ERROR',executed=False,command=None,stdout='',stderr='',exit_code=None,
           output=None,reason=None,wall_elapsed_ms=None,started_utc=dt.datetime.now(dt.timezone.utc).isoformat())
    if dependency and reference is None:
        w.update(status='DEPENDENCY_ERROR',reason='Reference run did not complete successfully')
        save(path,w); return w,False
    w.update(command=args,executed=True); start=time.perf_counter()
    try:
        p=subprocess.run(args,cwd=ROOT,capture_output=True,text=True,timeout=120)
        w.update(stdout=p.stdout,stderr=p.stderr,exit_code=p.returncode)
        if p.returncode: raise ValueError('executable exit '+str(p.returncode))
        o=decode(p.stdout); w['output']=o
        # Regression mismatches are fatal correctness failures even if another check would reject output.
        if method in ('baseline','dijkstra_full','astar_full') and isinstance(o,dict) and o.get('status')=='COMPLETED': regression(o,row,method)
        validate(o,row,method,target,baseline,full); w['status']='VALID'
    except CorrectnessError as error:
        w.update(status='CORRECTNESS_ERROR',reason=str(error),wall_elapsed_ms=(time.perf_counter()-start)*1000)
        save(path,w); raise
    except subprocess.TimeoutExpired as error:
        def text(value): return value.decode(errors='replace') if isinstance(value,bytes) else value or ''
        w.update(status='TIMEOUT',reason='120-second external watchdog',stdout=text(error.stdout),stderr=text(error.stderr))
    except (OSError,ValueError,TypeError,KeyError) as error:
        w.update(status='ERROR',reason=str(error))
    w['wall_elapsed_ms']=(time.perf_counter()-start)*1000
    save(path,w); return w,False


def all_wrappers(rows):
    return [read_json(OUT/'runs'/f"{r['instance_id']}__{m}.json") for r in rows for m in METHODS if (OUT/'runs'/f"{r['instance_id']}__{m}.json").exists()]


def save_csv(wrappers):
    fields=['instance_id','family','n_jobs','n_tools','capacity','method','status','executed',*OBJECTIVES,
            'method_best_source','used_emergency_fallback',*TIMES,*COUNTERS,'pop_digest','target_completions',
            'target_search_ms','prefix_generator_exhausted','safety_cap_hit','dependency_method','wall_elapsed_ms','exit_code','reason','raw_json']
    stream=io.StringIO(newline=''); writer=csv.DictWriter(stream,fieldnames=fields,lineterminator='\n'); writer.writeheader()
    for w in wrappers:
        row={k:w['instance'][k] for k in ('instance_id','family','n_jobs','n_tools','capacity')}
        row.update({k:w.get(k) for k in ('method','status','executed','target_completions','target_search_ms','dependency_method','wall_elapsed_ms','exit_code','reason')})
        if w['status']=='VALID': row.update({k:v for k,v in w['output'].items() if k in fields})
        row['raw_json']=f"runs/{row['instance_id']}__{w['method']}.json"; writer.writerow(row)
    atomic(OUT/'runs.csv',stream.getvalue().encode())


def verify_and_report(rows,manifest):
    wrappers=all_wrappers(rows); save_csv(wrappers)
    if v1_hashes()!=manifest['identity']['v1_files']: raise CorrectnessError('V1 files were modified')
    if any(digest(ROOT/k)!=v for k,v in manifest['identity']['sources'].items()): raise CorrectnessError('source changed after measurement')
    if digest(ROOT/manifest['identity']['executable'])!=manifest['identity']['executable_sha256']: raise CorrectnessError('executable changed')
    sums={m:sum(w['output']['returned_U'] for w in wrappers if w['method']==m and w['status']=='VALID') for m in ('baseline','dijkstra_full','astar_full')}
    counts=Counter(w['status'] for w in wrappers)
    verification=dict(planned_slots=528,preserved_slots=len(wrappers),launched_processes=sum(w['executed'] for w in wrappers),
                      status_counts={s:counts[s] for s in ('VALID','ERROR','TIMEOUT','DEPENDENCY_ERROR','CORRECTNESS_ERROR')},regression_validated=sum(w['status']=='VALID' and w['method'] in ('baseline','dijkstra_full','astar_full') for w in wrappers),
                      actual_returned_sums=sums,source_hashes_unchanged=True,executable_hash_unchanged=True,v1_files_unchanged=True,
                      selection_bytes_sha256=digest(OUT/'selection.csv'))
    save(OUT/'verification.json',verification)
    from initializer_experiment_A_report import write_report
    write_report(OUT,wrappers,manifest,verification)
    return verification


def main():
    content,rows=selection(); exe=prepare(); manifest=get_manifest(exe,content)
    selection_path=OUT/'selection.csv'
    if selection_path.exists() and selection_path.read_bytes()!=content: raise ValueError('copied selection mismatch')
    if not selection_path.exists(): atomic(selection_path,content)
    try:
        for row in rows:
            outputs={}; siblings={}
            for method in METHODS:
                reference=outputs.get(method.rsplit('_',1)[1]+'_full') if method.startswith('ms_') else None
                core=method.split('_')[0]
                full=siblings.get(core) if core in ('dijkstra','astar') else None
                w,skipped=run_one(exe,row,method,manifest['signature'],outputs.get('baseline'),reference,full)
                if w['status']=='VALID':
                    outputs[method]=w['output']
                    if core in ('dijkstra','astar') and core not in siblings: siblings[core]=w['output']
                print(f"{row['instance_id']} {method}: {w['status']}"+(' (saved)' if skipped else ''),flush=True)
                save_csv(all_wrappers(rows))
    except CorrectnessError:
        verify_and_report(rows,manifest); raise
    result=verify_and_report(rows,manifest)
    print(json.dumps(result,indent=2),flush=True)
    return 0 if result['status_counts']['VALID']==528 else 1


if __name__=='__main__':
    try: sys.exit(main())
    except (OSError,ValueError,RuntimeError,KeyError) as error:
        print('ERROR: '+str(error),file=sys.stderr); sys.exit(1)
