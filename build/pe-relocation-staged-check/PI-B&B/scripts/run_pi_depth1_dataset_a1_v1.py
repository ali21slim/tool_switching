"""Stage A1 only: frozen, parent-aware, sequential cold-cache Q1 calibration.

Python 3.11+, standard library. Existing solvers and archives are read-only.
Report/status never launch a solver; report writes derived artifacts only.
"""
from __future__ import annotations
import argparse, collections, csv, datetime, hashlib, io, json, os, platform
import random, shutil, statistics, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'results/pi_depth1_dataset_v1/a1'
BUILD = ROOT / 'build/a1_release'
PAPER = BUILD / 'ssp_paper.exe'
D1 = BUILD / 'ssp_pi_depth1.exe'
SEED = 4902026
FAMILIES = ('Yanasse', 'Crama', 'Catanzaro', 'SYNTHETIC')
LIMITS = dict(real_parents_per_family=30, new_synthetic=80, certifications=20,
              certification_seconds=600, certification_total=1800,
              screened_states=4000, baseline_seconds=120, selection_seconds=2700,
              q1_seconds=2700, watchdog_grace=90, memo_entries=10000000,
              overall_seconds=14400, memory_GiB=8, available_RAM_fraction=.8)
ACTIVE_SELECTION = None
ACTIVE_RUNTIME = None
sys.path.insert(0, str(ROOT / 'scripts'))
import run_paper_pi_oracle_phased_v1 as common

def need(ok, message):
    if not ok: raise ValueError(message)

def rel(p): return Path(p).resolve().relative_to(ROOT.resolve()).as_posix()
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
    return h.hexdigest()
def digest(x): return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def read(p): return json.loads(Path(p).read_text(encoding='utf-8'))
def lines(p): return [json.loads(s) for s in Path(p).read_text(encoding='utf-8').splitlines() if s.strip()] if Path(p).exists() else []
def atomic(p, data):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    temp=p.with_name(p.name+'.tmp');temp.write_bytes(data);os.replace(temp,p)
def save(p,x): atomic(p,(json.dumps(x,sort_keys=True,indent=2,allow_nan=False)+'\n').encode())
def jsonl(p,x): atomic(p,''.join(json.dumps(v,sort_keys=True,allow_nan=False)+'\n' for v in x).encode())
def now(): return datetime.datetime.now(datetime.timezone.utc).isoformat()
def binof(b): return '2-49' if b<50 else '50-199' if b<200 else '200-999' if b<1000 else '1000+'
def source_hashes():
    files=[Path(__file__),ROOT/'scripts/report_pi_depth1_dataset_a1_v1.py',ROOT/'tests/a1_depth1_checks.cpp',ROOT/'tests/test_pi_depth1_dataset_a1.py',ROOT/'CMakeLists.txt',ROOT/'CODEX_SSP_DEPTH1_DATASET_STAGE_A1_CALIBRATION_ONLY.md']
    files += list((ROOT/'src').rglob('*.hpp'))+list((ROOT/'src').rglob('*.cpp'))
    return {rel(p):sha(p) for p in files}
def verify_hashes(mapping):
    for p,h in mapping.items(): need((ROOT/p).is_file() and sha(ROOT/p)==h,'Protected file changed or missing: '+p)

def archive_lock():
    path=OUT/'reference_lock.json'
    if path.exists(): return read(path)
    protected={}
    # Every prior result, catalog, normalized input and existing source. Exclude only new A1.
    for folder in ('results','data/normalized','src','scripts','tests'):
        for p in sorted((ROOT/folder).rglob('*')):
            if p.is_file() and OUT not in p.parents and '__pycache__' not in p.parts and p.suffix!='.pyc':
                if folder in ('scripts','tests') and (p.name in ('run_pi_depth1_dataset_a1_v1.py','report_pi_depth1_dataset_a1_v1.py','test_pi_depth1_dataset_a1.py','a1_depth1_checks.cpp')): continue
                protected[rel(p)]=sha(p)
    for name in ('data/catalog.csv','data/source.lock.json','CMakeLists.txt','README.md'):
        p=ROOT/name
        if p.exists():protected[name]=sha(p)
    value=dict(created_utc=now(),protected_files=protected,policy='No pre-existing scientific artifact or production source may change')
    save(path,value);return value

def ledger():
    p=OUT/'execution_clock.json'
    return read(p) if p.exists() else dict(total_seconds=0.,selection_seconds=0.,certification_seconds=0.,label_seconds=0.,checks_seconds=0.,certifications=0,screened_states=0,new_synthetic=0)
def charge(duration,kind):
    value=ledger();value['total_seconds']+=duration;value[kind+'_seconds']+=duration
    if kind=='certification':value['selection_seconds']+=duration
    save(OUT/'execution_clock.json',value)
def increment(name):
    v=ledger();v[name]+=1;save(OUT/'execution_clock.json',v)
def selection_available():
    b=ledger();selection=b['selection_seconds']
    if ACTIVE_SELECTION is not None:selection=max(selection,ACTIVE_SELECTION[1]+time.perf_counter()-ACTIVE_SELECTION[0])
    return total_elapsed()<LIMITS['overall_seconds'] and selection<LIMITS['selection_seconds'] and b['screened_states']<LIMITS['screened_states']
def total_elapsed():
    total=ledger()['total_seconds']
    if ACTIVE_RUNTIME is not None:total=max(total,ACTIVE_RUNTIME[1]+time.perf_counter()-ACTIVE_RUNTIME[0])
    return total

def tools_env():
    paths=[r'C:\msys64\ucrt64\bin',r'C:\Program Files\Microsoft Visual Studio\2022\Community\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin']
    os.environ['PATH']=os.pathsep.join([p for p in paths if Path(p).exists()]+[os.environ.get('PATH','')])

def execute(directory, command, request=None, seconds=120, kind='selection'):
    """Immutable one-attempt transaction. A persisted interrupted start is censored on resume."""
    directory=Path(directory);result=directory/'result.json'
    if result.exists():
        w=read(result);copy=dict(w);h=copy.pop('payload_sha256');need(h==digest(copy),'Raw checksum mismatch: '+str(result));return w
    directory.mkdir(parents=True,exist_ok=True)
    if (directory/'request.json').exists():
        initial=read(directory/'request.json');elapsed=min(seconds+LIMITS['watchdog_grace'],max(0,(datetime.datetime.now(datetime.timezone.utc)-datetime.datetime.fromisoformat(initial['started_utc'])).total_seconds()))
        w=dict(request=initial,output=dict(status='INTERRUPTED',complete=False),exit_code=None,external_wall_seconds=elapsed,peak_RSS_bytes=None,memory_limit_bytes=initial['memory_limit_bytes'],failure_reason='Persisted start has no atomic result; conservatively charged watchdog budget; not retried')
        for name in ('stdout.txt','stderr.txt'):
            if not (directory/name).exists():atomic(directory/name,b'')
        charge(elapsed,kind);w['payload_sha256']=digest(w);save(result,w);return w
    memory=common.memory_limit()
    initial=dict(argv=list(map(str,command)),stdin=request,started_utc=now(),seconds=seconds,memory_limit_bytes=memory,binary_sha256=sha(command[0]))
    save(directory/'request.json',initial)
    start=time.perf_counter();payload=(json.dumps(request)+'\n') if request is not None else None
    peak=0;reason=None
    with (directory/'stdout.txt').open('w',encoding='utf-8') as stdout, (directory/'stderr.txt').open('w',encoding='utf-8') as stderr:
        p=subprocess.Popen(list(map(str,command)),cwd=ROOT,stdin=subprocess.PIPE if payload is not None else subprocess.DEVNULL,stdout=stdout,stderr=stderr,text=True)
        if payload is not None:
            try:p.stdin.write(payload);p.stdin.close()
            except BrokenPipeError:pass
        while True:
            sample=common.peak_rss(p);peak=max(peak,sample or 0)
            elapsed=time.perf_counter()-start
            if peak>memory: reason='MEMORY_LIMIT'
            if elapsed>seconds+LIMITS['watchdog_grace']:reason='WATCHDOG_TIMEOUT'
            if reason:p.kill();p.wait();break
            if p.poll() is not None:break
            time.sleep(.01)
        peak=max(peak,common.peak_rss(p) or 0)
    elapsed=time.perf_counter()-start
    try:output=json.loads((directory/'stdout.txt').read_text(encoding='utf-8'))
    except (ValueError,OSError):output=dict(status='PROCESS_ERROR',complete=False)
    if reason:output=dict(status=reason,complete=False,partial_native_output=output)
    if output.get('status') in ('TIMEOUT','TIME_LIMIT'):output['status']='TIME_LIMIT'
    if p.returncode not in (0,2) and not reason:output=dict(status='PROCESS_ERROR',complete=False,diagnostic=output)
    w=dict(request=initial,output=output,exit_code=p.returncode,external_wall_seconds=elapsed,peak_RSS_bytes=peak or None,memory_limit_bytes=memory,failure_reason=reason,ended_utc=now())
    w['payload_sha256']=digest(w);save(result,w);charge(elapsed,kind);return w

def paper(directory, request, seconds=120, kind='selection'):
    return execute(directory,[PAPER],dict(request,seconds=seconds,memo_limit=LIMITS['memo_entries']),seconds,kind)
def qcommand(state,parent,seconds=2700,memo=10000000):
    return [D1,'--mode','pi_depth1_q1','--instance',ROOT/parent['path'],'--instance-id',parent['parent_id'],'--case-id',state['case_id'],'--U',str(parent['U']),'--prefix',json.dumps(state['prefix'],separators=(',',':')),'--seconds',str(seconds),'--memo-limit',str(memo)]

def canonical(parent,prefix):
    # Identity includes every original row/tool, their numeric ordering, capacity and U.
    return digest(dict(instance=parent['canonical_instance_sha256'],U=parent['U'],ordered_prefix=prefix))
def requirements(path):
    return parse_requirements(Path(path).read_text(encoding='ascii'))
def parse_requirements(text):
    rows=text.splitlines();need(rows[0]=='SSP1','Noncanonical SSP header')
    n,m,c=map(int,rows[1].split());matrix=[list(map(int,row.split())) for row in rows[2:]]
    need(len(matrix)==n and all(len(row)==m and all(v in (0,1) for v in row) and sum(row)<=c for row in matrix),'Bad parent incidence')
    return n,m,c,matrix
def parent_record(metadata):
    p=dict(metadata);path=ROOT/p['path'];n,m,c,matrix=requirements(path)
    h=sha(path);need(p.get('parent_sha',p.get('instance_sha256',h))==h,'Parent file hash mismatch')
    cert=ROOT/p['certificate_path'];certsha=p.get('certificate_sha',p.get('certificate_sha256',sha(cert)))
    need(sha(cert)==certsha,'Parent certificate changed')
    w=read(cert);o=w.get('output',w.get('solver_result',w));U=p['U'];order=p['optimal_order']
    if 'payload_sha256' in w:
        unsigned=dict(w);stored=unsigned.pop('payload_sha256')
        need(stored in (digest(unsigned),common.util.digest(unsigned)),'Certificate wrapper checksum mismatch')
    need((o.get('status')=='OPTIMAL' or (o.get('status')=='COMPLETE' and o.get('exact') is True)) and o['objective']==U,'No independent exact parent certificate: '+str(cert))
    need(sorted(order)==list(range(n)),'Certificate order invalid')
    jobs=[{t for t,v in enumerate(row) if v} for row in matrix]
    need(common.independent_ktns(jobs,m,c,order)==U,'Independent feasible optimum witness mismatch')
    if 'request' in w and isinstance(w['request'],dict) and w['request'].get('instance'):
        ref=Path(w['request']['instance']);ref=ref if ref.is_absolute() else ROOT/ref
        need(ref.is_file() and sha(ref)==h,'Certificate is for another instance')
    if isinstance(w.get('request'),dict) and isinstance(w['request'].get('stdin'),dict):
        ref=Path(w['request']['stdin']['instance']);ref=ref if ref.is_absolute() else ROOT/ref
        need(ref.is_file() and sha(ref)==h,'A1 certificate is for another instance')
    p.update(parent_sha=h,n=n,m=m,c=c,requirements=matrix,jobs=[sorted(s) for s in jobs],certificate_sha=certsha,
             canonical_instance_sha256=digest(dict(n=n,m=m,c=c,original_job_ids=list(range(n)),original_tool_ids=list(range(m)),requirements=matrix)),original_job_ids=list(range(n)),original_tool_ids=list(range(m)))
    return p

def archived_metadata():
    found={}
    old=ROOT/'results/pi_depth1_mlp_campaign_v1/parents.json'
    if old.exists():
        for p in read(old).values():found[p['parent_id']]=p
    for p in lines(ROOT/'results/paper_pi_oracle_phased_v1/phase_2/parents_audit.jsonl'):
        if p.get('status')=='CERTIFIED':
            found[p['parent_id']]=dict(parent_id=p['parent_id'],family=p['family'],path=p['path'],parent_sha=p['instance_sha256'],n=p['original_n'],m=p['m'],c=p['c'],U=p['U'],optimal_order=p['optimal_order'],certificate_path=p['certificate_path'],certificate_sha=p.get('certificate_sha256'))
            if found[p['parent_id']]['certificate_sha'] is None:found[p['parent_id']].pop('certificate_sha')
    catalog={p['instance_id']:p for p in common.util.csv_read(ROOT/'data/catalog.csv')}
    for path in sorted((ROOT/'results/branching_campaign_v1/runs').glob('*.json')):
        w=read(path);o=w.get('solver_result',{});ident=w.get('instance_id')
        if o.get('status')=='OPTIMAL' and ident in catalog and ident not in found:
            p=catalog[ident]
            found[ident]=dict(parent_id=ident,family=p['family'],path=p['normalized_path'],n=int(p['n_jobs']),m=int(p['n_tools']),c=int(p['capacity']),U=o['objective'],optimal_order=o['permutation'],certificate_path=rel(path))
    return found,catalog

def certify(path,ident,family,extra=None):
    directory=OUT/'certification'/ident;b=ledger()
    if not (directory/'request.json').exists():
        if b['certifications']>=20 or b['certification_seconds']>=1800 or not selection_available():return None
        increment('certifications')
    ceiling=min(600,1800-ledger()['certification_seconds'],2700-ledger()['selection_seconds'])
    if ceiling<=0:return None
    w=paper(directory,dict(mode='paper_pi',instance=str(path)),ceiling,'certification');o=w['output']
    if o.get('status')!='COMPLETE' or not o.get('exact'):return None
    return parent_record(dict(parent_id=ident,family=family,path=rel(path),U=o['objective'],optimal_order=o['optimal_order'],certificate_path=rel(directory/'result.json'),**(extra or {})))

def pi_seed(parent):
    jobs=list(map(set,parent['jobs']));return list(min(((a,b) for a in range(parent['n']) for b in range(a+1,parent['n'])),key=lambda ab:(-len(jobs[ab[0]]^jobs[ab[1]]),ab)))
def pi_job(parent,prefix):
    jobs=list(map(set,parent['jobs']));return min((j for j in range(parent['n']) if j not in prefix),key=lambda j:(-min(len(jobs[j]|jobs[i]) for i in prefix),j))
def trajectory_candidates(parent):
    """Predetermined PI job paths plus random valid insertion paths, before Q1 exists."""
    seed=SEED+int(parent['canonical_instance_sha256'][:12],16)
    rng=random.Random(seed);root=pi_seed(parent)
    for trajectory in range(20):
        prefix=list(root);steps=[]
        while parent['n']-len(prefix)>=7:
            r=parent['n']-len(prefix)
            if r<=12:
                yield dict(prefix=list(prefix),remaining_n=r,trajectory=dict(kind='deterministic_PI_append' if trajectory==0 else 'random_PI_insertion' if trajectory%2 else 'random_valid_insertion',index=trajectory,seed=seed,seed_prefix=root,steps=list(steps)))
            rest=[j for j in range(parent['n']) if j not in prefix]
            j=pi_job(parent,prefix) if trajectory==0 or trajectory%2 else rng.choice(rest)
            pos=len(prefix) if trajectory==0 else rng.randrange(len(prefix)+1)
            prefix.insert(pos,j);steps.append(dict(job=j,position=pos))

def greedy_choose(pool):
    """Size is a hard quota; family, parent and bin diversity are soft priorities."""
    selected=[];pc=collections.Counter();fc=collections.Counter();bc=collections.Counter();rc=collections.Counter()
    available=list(pool)
    for round_index in range(10):
        for r in range(7,13):
            eligible=[s for s in available if s['remaining_n']==r and pc[s['parent_sha']]<(2 if s['family']=='SYNTHETIC' else 3)]
            if not eligible:continue
            family_rotation=FAMILIES[(round_index+r-7)%4:]+FAMILIES[:(round_index+r-7)%4]
            s=min(eligible,key=lambda s:(pc[s['parent_sha']]>0,fc[s['family']]>=15,bc[r,s['difficulty_bin']],fc[s['family']],family_rotation.index(s['family']),pc[s['parent_sha']],s['state_sha256']))
            selected.append(s);available.remove(s);pc[s['parent_sha']]+=1;fc[s['family']]+=1;bc[r,s['difficulty_bin']]+=1;rc[r]+=1
    return selected

def choose(pool):
    """Repair greedy quotas with residual alternating paths before freezing.

    Size -> parent edges add an unused state; full parent -> size edges
    release an existing state. An augmenting path fills one missing slot
    without losing an already filled size slot or exceeding any parent cap.
    No teacher output or timing enters this allocation.
    """
    selected=greedy_choose(pool)
    while True:
        ids={s['state_sha256'] for s in selected};rc=collections.Counter(s['remaining_n'] for s in selected)
        pc=collections.Counter(s['parent_sha'] for s in selected);fc=collections.Counter(s['family'] for s in selected)
        augmented=False
        for missing in range(12,6,-1):
            if rc[missing]>=10:continue
            start=('r',missing);previous={start:None};queue=collections.deque([start]);end=None
            while queue and end is None:
                node=queue.popleft()
                if node[0]=='r':
                    options=sorted((s for s in pool if s['remaining_n']==node[1] and s['state_sha256'] not in ids),key=lambda s:(pc[s['parent_sha']]>0,fc[s['family']]>=15,fc[s['family']],s['state_sha256']))
                    for state in options:
                        target=('p',state['parent_sha'])
                        if target in previous:continue
                        previous[target]=(node,'add',state)
                        if pc[state['parent_sha']]<(2 if state['family']=='SYNTHETIC' else 3):end=target;break
                        queue.append(target)
                else:
                    for state in sorted((s for s in selected if s['parent_sha']==node[1]),key=lambda s:(s['remaining_n'],s['state_sha256'])):
                        target=('r',state['remaining_n'])
                        if target not in previous:previous[target]=(node,'remove',state);queue.append(target)
            if end is not None:
                add=[];remove=set();node=end
                while previous[node] is not None:
                    prev,operation,state=previous[node]
                    if operation=='add':add.append(state)
                    else:remove.add(state['state_sha256'])
                    node=prev
                selected=[s for s in selected if s['state_sha256'] not in remove]+add
                augmented=True;break
        if not augmented:break
    # Improve the soft 15/family target with same-size swaps. Hard size quotas,
    # parent caps and the 24-parent diversity target remain protected.
    while True:
        ids={s['state_sha256'] for s in selected};pc=collections.Counter(s['parent_sha'] for s in selected);fc=collections.Counter(s['family'] for s in selected);distinct_parents=len(pc)
        swaps=[]
        for old in selected:
            if fc[old['family']]<=15:continue
            for new in pool:
                if new['state_sha256'] in ids or new['remaining_n']!=old['remaining_n'] or fc[new['family']]>=15:continue
                if pc[new['parent_sha']] >= (2 if new['family']=='SYNTHETIC' else 3):continue
                new_distinct=distinct_parents-(pc[old['parent_sha']]==1)+(pc[new['parent_sha']]==0)
                if new_distinct<min(24,distinct_parents):continue
                priority=(pc[new['parent_sha']]>0,pc[old['parent_sha']]==1,old['difficulty_bin']!=new['difficulty_bin'],fc[new['family']],old['state_sha256'],new['state_sha256'])
                swaps.append((priority,old,new))
        if not swaps:break
        _,old,new=min(swaps,key=lambda x:x[0]);selected.remove(old);selected.append(new)
    # Freeze a balanced size/family execution order after quota repair.
    ordered=[];remaining=list(selected)
    for round_index in range(10):
        for r in range(7,13):
            options=[s for s in remaining if s['remaining_n']==r]
            if not options:continue
            rotation=(round_index+r-7)%4
            families=FAMILIES[rotation:]+FAMILIES[:rotation]
            state=min(options,key=lambda s:(families.index(s['family']),s['state_sha256']))
            ordered.append(state);remaining.remove(state)
    need(not remaining,'Quota allocation exceeded a size cap')
    return ordered

def screen():
    global ACTIVE_SELECTION
    if (OUT/'manifest.json').exists():return
    ACTIVE_SELECTION=(time.perf_counter(),ledger()['selection_seconds'])
    phase_total_start=ledger()['total_seconds']
    archive,catalog=archived_metadata();parents={p['parent_sha']:p for p in lines(OUT/'parents.jsonl')}
    audit=lines(OUT/'candidate_audit.jsonl');pool=lines(OUT/'eligible_pool.jsonl');seen={x['state_sha256'] for x in audit if 'state_sha256' in x}
    inspected={f:{x['parent_id'] for x in audit if x.get('event')=='PARENT' and x.get('family')==f} for f in FAMILIES}
    historical={p['parent_sha'] for p in read(ROOT/'results/pi_depth1_mlp_campaign_v1/parents.json').values()}
    pilot={p['instance_sha256'] for p in lines(ROOT/'results/pi_depth1_expert_pilot_v1/selected_cases.jsonl')}
    def persist():
        jsonl(OUT/'parents.jsonl',list(parents.values()));jsonl(OUT/'candidate_audit.jsonl',audit);jsonl(OUT/'eligible_pool.jsonl',pool)
    def inspect(meta,certified=None):
        ident=meta['parent_id'];family=meta['family']
        if ident in inspected[family]:return
        if family!='SYNTHETIC' and len(inspected[family])>=30:return
        if not selection_available():return
        inspected[family].add(ident)
        try:p=certified or parent_record(meta)
        except (ValueError,KeyError,OSError) as ex:
            audit.append(dict(event='PARENT',parent_id=ident,family=family,status='UNAVAILABLE_CERTIFICATE',reason=str(ex)));persist();return
        p.update(historical_teacher_parent_overlap=p['parent_sha'] in historical,historical_five_case_parent_overlap=p['parent_sha'] in pilot,quarantine_future_unseen_TEST=True)
        # Content-addressed immutable full parent representation.
        original=ROOT/p['path'];archived=OUT/'instances'/(p['parent_sha']+'.ssp')
        if not archived.exists():atomic(archived,original.read_bytes())
        need(sha(archived)==p['parent_sha'],'A1 parent copy differs')
        p['source_path']=p['path'];p['path']=rel(archived);parents[p['parent_sha']]=p
        audit.append(dict(event='PARENT',parent_id=ident,parent_sha=p['parent_sha'],family=family,status='CERTIFIED',n=p['n']))
        # Every parent is offered the same finite 20-trajectory schedule. Screen
        # at most four active examples per size/parent; do not use any Q1 outcome.
        per_size=collections.Counter();eligible_count=collections.Counter()
        candidates=list(trajectory_candidates(p))
        # Interleave high/low strata, rather than consuming all screens at r7.
        candidates.sort(key=lambda s:(s['trajectory']['index'],-s['remaining_n']))
        for entry in candidates:
            if not selection_available():break
            prefix=entry['prefix'];r=entry['remaining_n'];stateid=canonical(p,prefix)
            if stateid in seen:
                audit.append(dict(event='STATE_DUPLICATE',parent_id=ident,state_sha256=stateid,reason='Identical original context/U/ordered prefix'));continue
            if eligible_count[r]>=4:continue
            seen.add(stateid);increment('screened_states');per_size[r]+=1
            directory=OUT/'screening'/stateid
            w=paper(directory,dict(mode='frozen_dfs',instance=str(ROOT/p['path']),prefix=prefix,U=p['U'],order=p['optimal_order']),min(120,max(.001,2700-ledger()['selection_seconds'])))
            o=w['output'];b=o.get('tree_nodes');status='ELIGIBLE' if o.get('status')=='COMPLETE' and isinstance(b,int) and b>=2 else 'INACTIVE_OR_TERMINAL' if o.get('status')=='COMPLETE' else o.get('status','ERROR')
            row=dict(event='STATE',parent_id=ident,parent_sha=p['parent_sha'],family=family,state_sha256=stateid,prefix=prefix,remaining_n=r,B=b,status=status,baseline_raw=rel(directory/'result.json'),trajectory=entry['trajectory'])
            # frozen_dfs already runs the bound precheck. Store exact root bound
            # with a separate cheap endpoint, never a Q1 or another expert.
            if status=='ELIGIBLE':
                bw=paper(OUT/'bounds'/stateid,dict(mode='bounds',instance=str(ROOT/p['path']),prefix=prefix,U=p['U']),min(120,max(.001,2700-ledger()['selection_seconds'])))
                bounds=bw['output'].get('bounds')
                if bw['output'].get('status')!='COMPLETE' or not bounds or bounds[3]>=p['U']:row['status']='BOUND_CHECK_FAILED'
                else:
                    eligible_count[r]+=1
                    pool.append(dict(case_id='a1_'+stateid[:24],state_sha256=stateid,parent_sha=p['parent_sha'],canonical_instance_sha256=p['canonical_instance_sha256'],parent_id=ident,family=family,original_n=p['n'],m=p['m'],c=p['c'],U=p['U'],prefix=prefix,remaining=[j for j in range(p['n']) if j not in prefix],remaining_n=r,root_bounds=bounds,B=b,difficulty_bin=binof(b),baseline_raw=row['baseline_raw'],baseline_raw_sha256=sha(directory/'result.json'),trajectory=entry['trajectory']))
            audit.append(row)
            if len(audit)%10==0:persist()
        persist();print('Screened parent',ident,'pool',dict(collections.Counter(x['remaining_n'] for x in pool)),'selected',len(choose(pool)),flush=True)

    # Reuse independently certified parents first, including synthetic archives.
    # Catalog metadata enumeration is not solver screening; inspected parent IDs
    # and proof validation are explicitly audited and capped at 30/family.
    groups={f:sorted([p for p in archive.values() if p['family']==f and p['n']<=24],key=lambda p:(p['n']<14,abs(p['n']-14),p['parent_id']))[:(28 if f!='SYNTHETIC' else 80)] for f in FAMILIES}
    for index in range(max([len(v) for v in groups.values()] or [0])):
        for family in FAMILIES:
            if index<len(groups[family]):inspect(groups[family][index])
        if len(choose(pool))==60 and len({s['parent_sha'] for s in choose(pool)})>=24:break
    # Only missing size coverage triggers new certifications. Reserve a fair
    # share for real families, then generate synthetics for remaining deficits.
    for family in FAMILIES[:3]:
        if len(choose(pool))==60 or not selection_available():break
        candidates=[p for p in catalog.values() if p['family']==family and p['instance_id'] not in archive and p['instance_id'] not in inspected[family] and 14<=int(p['n_jobs'])<=20]
        candidates.sort(key=lambda p:(int(p['n_jobs']),int(p['n_tools']),int(p['capacity']),p['instance_id']))
        for item in candidates[:2]:
            if len(choose(pool))==60 or not selection_available():break
            if len(inspected[family])>=30:break
            meta=dict(parent_id=item['instance_id'],family=family)
            p=certify(ROOT/item['normalized_path'],item['instance_id'],family)
            if p:inspect(meta,p)
            else:inspected[family].add(meta['parent_id']);audit.append(dict(event='PARENT',**meta,status='NEW_CERTIFICATION_UNAVAILABLE'));persist()
    for index in range(80):
        if len(choose(pool))==60 or not selection_available() or ledger()['certifications']>=20:break
        counts=collections.Counter(s['remaining_n'] for s in choose(pool));r=min(range(7,13),key=lambda r:(counts[r],-r));n=r+2
        seed=SEED+1000003*(index+101);rng=random.Random(seed);m=n+(index%3)*2;c=(3,4,5)[(index//3)%3]
        jobs=[set(rng.sample(range(m),rng.randint(max(1,c-2),c))) for _ in range(n)]
        ident=f'a1_synth_{index:03d}_n{n}_m{m}_c{c}';path=OUT/'generated'/(ident+'.ssp')
        if not path.exists():path.parent.mkdir(parents=True,exist_ok=True);common.write_instance(path,jobs,m,c);increment('new_synthetic')
        p=certify(path,ident,'SYNTHETIC',dict(generator='Python random.Random MT19937 sample',generator_seed=seed,generation_parameters=dict(n=n,m=m,c=c,job_cardinality_min=max(1,c-2),job_cardinality_max=c),seed_derivation='4902026 + 1000003*(index+101)'))
        if p:inspect(dict(parent_id=ident,family='SYNTHETIC'),p)
        else:audit.append(dict(event='PARENT',parent_id=ident,family='SYNTHETIC',status='NEW_CERTIFICATION_UNAVAILABLE',seed=seed));persist()
    selected=choose(pool);ids={s['state_sha256'] for s in selected}
    for row in audit:
        if row.get('status')=='ELIGIBLE':row['selection_decision']='ACCEPTED' if row['state_sha256'] in ids else 'REJECTED_SIZE_PARENT_DIVERSITY_QUOTA'
    persist();jsonl(OUT/'selected_states.jsonl',selected)
    jsonl(OUT/'quarantine_future_unseen_TEST.jsonl',[dict(parent_id=p['parent_id'],parent_sha=p['parent_sha'],canonical_instance_sha256=p['canonical_instance_sha256'],reason='A1 inspected calibration parent; exclude future unseen TEST') for p in parents.values()])
    for r in range(7,13):
        if sum(s['remaining_n']==r for s in selected)<10:audit.append(dict(event='QUOTA',remaining_n=r,status='UNAVAILABLE',shortfall=10-sum(s['remaining_n']==r for s in selected),reason='Finite certified candidate pool / screening or certification budgets'))
    persist()
    overhead=max(0,time.perf_counter()-ACTIVE_SELECTION[0]-(ledger()['total_seconds']-phase_total_start))
    if overhead:charge(overhead,'selection')
    ACTIVE_SELECTION=None
    m=dict(stage='a1',created_utc=now(),limits=LIMITS,seeds=dict(candidate_sampling=SEED,hgs_if_needed=42),family_targets={f:15 for f in FAMILIES},remaining_targets={str(r):10 for r in range(7,13)},a2_projection_targets={str(r):500 for r in range(7,13)},sources=source_hashes(),binaries={rel(p):sha(p) for p in (PAPER,D1)},selection_sha256=sha(OUT/'selected_states.jsonl'),parents_sha256=sha(OUT/'parents.jsonl'),audit_sha256=sha(OUT/'candidate_audit.jsonl'),reference_lock_sha256=sha(OUT/'reference_lock.json'),checks_sha256=sha(OUT/'checks/verification.json'),evaluation_order=[s['case_id'] for s in selected],selection_rule='Greedy diversity/bin preferences plus residual paths maximizing hard size quotas; same-size family-balance swaps preserving parent caps and >=24 parents when available; balanced r7..12/family execution; fixed state hash ties',no_Q1_selection=True,scope='A1 only; no ML/A2/A3/Depth2/oracle campaign',build_settings='MinGW Makefiles; C++17; Release; sequential build -j1',screening_clock=ledger())
    m['fingerprint']=digest(m);save(OUT/'manifest.json',m)
    print('FROZEN:',len(selected),'states;',len({s['parent_sha'] for s in selected}),'parents',flush=True)

def checked(command,name):
    path=OUT/'checks'/name
    if path.exists():need(read(path)['exit_code']==0,'Saved check failed: '+name);return read(path)
    start=time.perf_counter();p=subprocess.run(list(map(str,command)),cwd=ROOT,capture_output=True,text=True,timeout=900)
    row=dict(argv=list(map(str,command)),exit_code=p.returncode,stdout=p.stdout,stderr=p.stderr,wall_seconds=time.perf_counter()-start)
    save(path,row);charge(row['wall_seconds'],'checks');need(p.returncode==0,'Required check failed: '+str(path)+'\n'+p.stdout+p.stderr);return row

def checks():
    tools_env();BUILD.mkdir(parents=True,exist_ok=True)
    checked(['cmake','-S',ROOT,'-B',BUILD,'-G','MinGW Makefiles','-DCMAKE_BUILD_TYPE=Release'],'configure.json')
    checked(['cmake','--build',BUILD,'--config','Release','--target','ssp_tests','ssp_depth1_tests','ssp_paper','ssp_pi_depth1','-j','1'],'build.json')
    checked(['ctest','--test-dir',BUILD,'-C','Release','--output-on-failure','--timeout','60'],'ctest.json')
    code="import sys,unittest;from pathlib import Path;sys.path.insert(0,'tests');import test_paper_ssp as p;p.EXE=Path('build/a1_release/ssp_paper.exe').resolve();import test_pi_depth1 as d;d.EXE=Path('build/a1_release/ssp_pi_depth1.exe').resolve();import test_paper_phase2 as q;q.EXE=p.EXE;import test_pi_depth1_runner as r;s=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(x) for x in [p,q,d,r]);v=unittest.TextTestRunner(verbosity=2).run(s);sys.exit(not v.wasSuccessful())"
    checked([sys.executable,'-c',code],'regressions.json')
    checked(['g++','-std=c++17','-O3','-DNDEBUG','-I',ROOT/'src',ROOT/'tests/a1_depth1_checks.cpp',ROOT/'src/instance.cpp','-o',BUILD/'a1_depth1_checks.exe'],'tiny_build.json')
    tiny=checked([BUILD/'a1_depth1_checks.exe'],'tiny_nonmemoized.json');v=json.loads(tiny['stdout']);need(v['passed'] and len(v['cases'])>=6 and v['ties'] and v['PI_disagreement'],'Tiny Q1 coverage insufficient')
    # Fixed fresh-process result reproducibility and forced-censor/resume path.
    samples=[]
    for i,case in enumerate(v['cases'][:3]):
        path=OUT/'checks'/f'tiny_{i}.ssp';jobs=[{t for t,x in enumerate(row) if x} for row in case['requirements']]
        if not path.exists():common.write_instance(path,jobs,case['m'],case['c'])
        parent=dict(path=rel(path),parent_id=f'A1_check_{i}',U=case['U']);state=dict(case_id=f'A1_check_{i}',prefix=case['prefix'])
        pair=[execute(OUT/'checks'/f'repeat_{i}_{k}',qcommand(state,parent),seconds=2700,kind='checks') for k in range(2)]
        need(pair[0]['output']['root_decision']==pair[1]['output']['root_decision']==case['decision'],'Fresh-process tiny nondeterminism')
        samples.append(dict(case=i,decision_sha256=digest(case['decision']),wall_seconds=[w['external_wall_seconds'] for w in pair]))
        if i==0:
            folder=OUT/'checks/forced_failure';w=execute(folder,qcommand(state,parent,memo=1),seconds=2700,kind='checks')
            need(w['output']['status']=='MEMO_LIMIT' and not w['output']['complete'] and w['output']['root_decision'] is None,'Forced censor did not fail safely')
            jsonl(OUT/'checks/censored.jsonl',[dict(case_id=state['case_id'],status='MEMO_LIMIT',raw=rel(folder/'result.json'))]);jsonl(OUT/'checks/completed_labels.jsonl',[])
            before=sha(folder/'result.json');again=execute(folder,qcommand(state,parent,memo=1),seconds=2700,kind='checks');need(sha(folder/'result.json')==before and again==w,'Censored resume overwrote an attempt')
    checked([sys.executable,'-m','unittest','discover','-s','tests','-p','test_pi_depth1_dataset_a1.py','-v'],'runner_tests.json')
    save(OUT/'checks/verification.json',dict(passed=True,tiny_cases=len(v['cases']),plain_nonmemoized=True,ties=True,PI_disagreement=True,repeated_fresh_process_samples=samples,forced_budget_censor_resume=True,existing_regressions_passed=True))

def prepared():
    m=read(OUT/'manifest.json');copy=dict(m);h=copy.pop('fingerprint');need(h==digest(copy),'Manifest checksum failed')
    need(m['stage']=='a1' and m['limits']==LIMITS,'Wrong stage or changed limits')
    verify_hashes(m['sources']);verify_hashes(m['binaries'])
    for filename,key in [('selected_states.jsonl','selection_sha256'),('parents.jsonl','parents_sha256'),('candidate_audit.jsonl','audit_sha256'),('reference_lock.json','reference_lock_sha256'),('checks/verification.json','checks_sha256')]:need(sha(OUT/filename)==m[key],'Frozen artifact changed: '+filename)
    return m

def prepare():
    OUT.mkdir(parents=True,exist_ok=True)
    if (OUT/'manifest.json').exists():prepared();print('Frozen A1 preparation verified',flush=True);return
    archive_lock();checks()
    if not (OUT/'environment.json').exists():
        environment=common.util.environment();environment.update(python=sys.version,platform=platform.platform(),cpu=platform.processor(),logical_CPU_count=os.cpu_count(),memory_limit_at_prepare=common.memory_limit(),sequential=True)
        save(OUT/'environment.json',environment)
    screen();verify_hashes(read(OUT/'reference_lock.json')['protected_files'])

def validate(state,parent,w):
    need(sha(ROOT/parent['path'])==parent['parent_sha'],'Full parent SHA mismatch')
    need(canonical(parent,state['prefix'])==state['state_sha256'],'Canonical state identity mismatch')
    need(sha(ROOT/parent['certificate_path'])==parent['certificate_sha'],'Certificate SHA mismatch')
    need(sha(ROOT/state['baseline_raw'])==state['baseline_raw_sha256'],'Baseline raw hash mismatch')
    base=read(ROOT/state['baseline_raw']);need(base['output']['status']=='COMPLETE' and base['output']['tree_nodes']==state['B'],'Independent baseline missing')
    o=w['output'];need(w['exit_code']==0 and o.get('complete') and o['status']=='COMPLETE' and not o['root_proof'],'Incomplete or pruned Q1')
    need(o['mode']=='pi_depth1_q1' and o['U']==parent['U']==state['U'] and o['prefix']==state['prefix'] and o['original_n']==parent['n'] and o['instance_id']==parent['parent_id'] and o['case_id']==state['case_id'],'Q1 original context mismatch')
    need(o['frozen_instance_verified'] and o['root_bounds']==state['root_bounds'] and state['root_bounds'][3]<state['U'],'Active bounds mismatch')
    remaining=sorted(set(range(parent['n']))-set(state['prefix']));need(o['remaining']==state['remaining']==remaining and len(remaining)==state['remaining_n'],'Original candidate IDs mismatch')
    d=o['root_decision'];q=d['Q1'];need(len(q)==len(remaining) and sorted(x['job'] for x in q)==remaining,'Missing or duplicate candidate')
    need(all(type(x['Q1']) is int and 0<x['Q1']<2**64 for x in q),'Noninteger/overflow Q1')
    minimum=min(x['Q1'] for x in q);ties=sorted(x['job'] for x in q if x['Q1']==minimum);pi=pi_job(parent,state['prefix'])
    need(d['PI_job']==pi and d['selected_job']==(pi if pi in ties else min(ties)) and d['minimizing_jobs']==ties and d['tie_count']==len(ties) and d['Q1_min']==minimum,'Tie/PI decision mismatch')
    need(next(x['Q1'] for x in q if x['job']==pi)==state['B']==d['B_PI']==o['B_PI'] and minimum<=state['B'],'Q1(PI) != independent B(P)')
    need(o['candidate_Q1_complete']==o['candidate_Q1_evaluations']==len(remaining),'Incomplete native candidate evaluations')
    need(o['probe_B_calls']==o['probe_B_unique_states']+o['probe_B_cache_hits'] and o['lower_bound_calls']==o['lower_bound_evaluations']+o['lower_bound_cache_hits'],'Cache counter mismatch')
    need(o['max_B_cache_entries']<=10000000,'Memo cap exceeded')
    levels=sorted(set(x['Q1'] for x in q));record=dict(state,decision=d,PI_regret=state['B']-minimum,second_distinct_Q1=levels[1] if len(levels)>1 else None,candidate_gap=levels[1]-minimum if len(levels)>1 else None,all_candidate_insertion_positions=len(state['prefix'])+1,
        process_wall_seconds=w['external_wall_seconds'],native_Q1_wall_seconds=o['probe_wall_seconds'],native_total_wall_seconds=o['total_wall_seconds'],setup_wall_seconds=o['setup_wall_seconds'],process_non_Q1_wall_seconds=max(0,w['external_wall_seconds']-o['probe_wall_seconds']),peak_RSS_bytes=w['peak_RSS_bytes'],memory_limit_bytes=w['memory_limit_bytes'],raw=rel(OUT/'raw'/state['case_id']/'result.json'),status='COMPLETE',integer_serialization='JSON uint64 literals; Python arbitrary precision; consumers must parse uint64/BigInt')
    record['Q1']=[dict(x,insertion_position_count=len(state['prefix'])+1) for x in q]
    record['counters']={k:o[k] for k in ('candidate_Q1_evaluations','probe_B_unique_states','probe_B_calls','probe_B_cache_hits','lower_bound_calls','lower_bound_cache_hits','lower_bound_evaluations','mst_evaluations','max_B_cache_entries')}
    return record

def rebuild_datasets():
    parents={p['parent_sha']:p for p in lines(OUT/'parents.jsonl')};complete=[];censored=[]
    for s in lines(OUT/'selected_states.jsonl'):
        path=OUT/'raw'/s['case_id']/'result.json'
        if not path.exists():continue
        w=read(path);copy=dict(w);h=copy.pop('payload_sha256');need(h==digest(copy),'Raw label checksum mismatch')
        if w['output'].get('status')=='COMPLETE':complete.append(validate(s,parents[s['parent_sha']],w))
        else:censored.append(dict(s,status=w['output'].get('status','ERROR'),failure_reason=w.get('failure_reason') or w['output'].get('error') or w.get('failure_reason_detail'),process_wall_seconds=w['external_wall_seconds'],peak_RSS_bytes=w['peak_RSS_bytes'],memory_limit_bytes=w['memory_limit_bytes'],partial_diagnostics=w['output'],raw=rel(path)))
    jsonl(OUT/'completed_labels.jsonl',complete);jsonl(OUT/'censored.jsonl',censored)
    return complete,censored

def run():
    m=prepared();tools_env();parents={p['parent_sha']:p for p in lines(OUT/'parents.jsonl')}
    for s in lines(OUT/'selected_states.jsonl'):
        prepared();parent=parents[s['parent_sha']];directory=OUT/'raw'/s['case_id']
        if (directory/'result.json').exists():
            print('Resume: immutable result',s['case_id'],flush=True);continue
        need(sha(ROOT/parent['path'])==parent['parent_sha'],'Parent input changed')
        if LIMITS['overall_seconds']-total_elapsed()<LIMITS['q1_seconds']+LIMITS['watchdog_grace']:
            # Do not silently shorten the promised full-Q1 ceiling. Stop at a
            # case boundary; preserve explicit overall-budget censor records.
            initial=dict(argv=list(map(str,qcommand(s,parent))),stdin=None,started_utc=now(),seconds=2700,memory_limit_bytes=common.memory_limit(),binary_sha256=sha(D1))
            save(directory/'request.json',initial);atomic(directory/'stdout.txt',b'');atomic(directory/'stderr.txt',b'')
            w=dict(request=initial,output=dict(status='NOT_RUN_OVERALL_BUDGET',complete=False),exit_code=None,external_wall_seconds=0.,peak_RSS_bytes=None,memory_limit_bytes=initial['memory_limit_bytes'],failure_reason='Less than full 2700s plus watchdog remains; stopped at case boundary')
            w['payload_sha256']=digest(w);save(directory/'result.json',w)
        else:
            w=execute(directory,qcommand(s,parent),seconds=2700,kind='label')
        complete,censored=rebuild_datasets()
        print('A1',s['case_id'],s['family'],'r',s['remaining_n'],w['output']['status'],'process_s',round(w['external_wall_seconds'],3),'complete',len(complete),'censored',len(censored),flush=True)
        need(w['output'].get('status') not in ('OVERFLOW','ERROR','PROCESS_ERROR'),'Correctness/process failure: '+str(directory))
    # Repeat first two committed calibration states in fresh processes. These
    # are reproducibility checks, not additional labels or selection evidence.
    complete,censored=rebuild_datasets();repeats=[]
    for rec in complete[:2]:
        s=next(s for s in lines(OUT/'selected_states.jsonl') if s['case_id']==rec['case_id']);parent=parents[s['parent_sha']]
        if total_elapsed()+2790>14400:break
        w=execute(OUT/'checks'/('calibration_repeat_'+s['case_id']),qcommand(s,parent),seconds=2700,kind='checks')
        checked_rec=validate(s,parent,w);need(checked_rec['decision']==rec['decision'] and checked_rec['state_sha256']==rec['state_sha256'],'Calibration fresh-process nondeterminism')
        repeats.append(dict(case_id=s['case_id'],original_Q1_seconds=rec['native_Q1_wall_seconds'],repeat_Q1_seconds=checked_rec['native_Q1_wall_seconds'],identical=True))
    verify_hashes(read(OUT/'reference_lock.json')['protected_files'])
    save(OUT/'verification.json',dict(passed=True,complete=len(complete),censored=len(censored),selected=len(lines(OUT/'selected_states.jsonl')),all_completed_invariants_verified=True,independent_baseline_per_state=True,protected_artifacts_unchanged=True,protected_file_count=len(read(OUT/'reference_lock.json')['protected_files']),repeated_calibration_states=repeats,checks=read(OUT/'checks/verification.json'),manifest_fingerprint=m['fingerprint'],final_clock=ledger()))

def report():
    # Derived-only rebuild; no raw, manifests, datasets or solver mutations.
    import report_pi_depth1_dataset_a1_v1 as reporting
    reporting.build(OUT)
def status():
    selected=lines(OUT/'selected_states.jsonl');done=lines(OUT/'completed_labels.jsonl');cens=lines(OUT/'censored.jsonl')
    print(json.dumps(dict(stage='a1',selected=len(selected),completed=len(done),censored=len(cens),by_r={r:dict(selected=sum(s['remaining_n']==r for s in selected),completed=sum(s['remaining_n']==r for s in done),censored=sum(s['remaining_n']==r for s in cens)) for r in range(7,13)},clock=ledger()),indent=2))
def main():
    global ACTIVE_RUNTIME
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=('prepare','run','report','status','all'));parser.add_argument('--stage',choices=('a1',),default='a1');args=parser.parse_args()
    if args.command in ('prepare','run','all'):ACTIVE_RUNTIME=(time.perf_counter(),ledger()['total_seconds'])
    if args.command=='all':
        prepare();run()
        overhead=max(0,total_elapsed()-ledger()['total_seconds'])
        if overhead:charge(overhead,'checks')
        report();status()
    else:globals()[args.command]()
if __name__=='__main__':main()
