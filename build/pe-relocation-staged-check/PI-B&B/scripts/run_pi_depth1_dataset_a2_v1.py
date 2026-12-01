"""Small A2 extension of the verified A1 generator. PREPARE ONLY during development.

User launch: all --duration-hours 7. No ML splits, training, or solver changes.
"""
from __future__ import annotations
import argparse, collections, contextlib, ctypes, datetime, json, os, signal
import subprocess, sys, time
from pathlib import Path
import run_pi_depth1_dataset_a1_v1 as a1
import report_pi_depth1_dataset_a1_v1 as tables

ROOT=a1.ROOT;OUT=ROOT/'results/pi_depth1_dataset_v1/a2'
CAPS={7:30,8:30,9:60,10:120,11:120,12:180};MARGIN=60
read,save,sha,digest,atomic,jsonl,lines,rel,need,now=a1.read,a1.save,a1.sha,a1.digest,a1.atomic,a1.jsonl,a1.lines,a1.rel,a1.need,a1.now
OWN=('scripts/run_pi_depth1_dataset_a2_v1.py','tests/test_pi_depth1_dataset_a2.py')

@contextlib.contextmanager
def destination(out):
    """A1 helpers write to the A2 namespace; A1 files/code remain unchanged."""
    previous=a1.OUT;a1.OUT=Path(out)
    try:yield
    finally:a1.OUT=previous

@contextlib.contextmanager
def writer(out):
    path=Path(out)/'.writer.lock';path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a+b') as f:
        f.seek(0);f.write(b'0');f.flush();f.seek(0)
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:yield
        finally:
            f.seek(0)
            if os.name=='nt':msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(f,fcntl.LOCK_UN)

class Budget:
    def __init__(self,out,hours=7,entry=None):
        self.path=Path(out)/'budget.json';self.phase='setup';self.last=time.monotonic()
        if self.path.exists():
            self.data=read(self.path);need(abs(self.data['limit_seconds']-hours*3600)<1e-6,'Resume cannot change the original budget')
            if entry is not None:self.data['charged_seconds']+=max(0,self.last-entry)
            if self.data.get('active'):
                op=self.data.get('operation');gap=max(0,time.time()-self.data['heartbeat_epoch'])
                uncertain=min(gap,max(0,op['cap']+2-op['elapsed'])) if op else min(gap,2)
                self.data['charged_seconds']+=uncertain;self.data['recovery_charge_seconds']=self.data.get('recovery_charge_seconds',0)+uncertain
        else:self.data=dict(limit_seconds=hours*3600,charged_seconds=max(0,self.last-entry) if entry is not None else 0.,phases={},created_utc=now(),active=False,operation=None)
        self.tick()
    def tick(self,phase=None):
        current=time.monotonic();delta=current-self.last;self.last=current;self.data['charged_seconds']+=delta
        self.data['phases'][self.phase]=self.data['phases'].get(self.phase,0)+delta
        if phase is not None:self.phase=phase
        self.data.update(active=True,heartbeat_epoch=time.time(),heartbeat_utc=now(),monotonic_ns=time.monotonic_ns());save(self.path,self.data)
    def remaining(self):return self.data['limit_seconds']-self.data['charged_seconds']-(time.monotonic()-self.last)
    def can_start(self,cap,margin=MARGIN):return self.remaining()>=cap+2+margin
    def finish(self,reason):
        self.tick('report');self.data.update(active=False,operation=None,stop_reason=reason,ended_utc=now());save(self.path,self.data)

def process_tree(process,memory):
    """Contain a suspended Windows child before execution; POSIX uses a group."""
    if os.name!='nt':return None
    from ctypes import wintypes as w
    class Basic(ctypes.Structure):_fields_=[('t1',ctypes.c_int64),('t2',ctypes.c_int64),('flags',w.DWORD),('min',ctypes.c_size_t),('max',ctypes.c_size_t),('count',w.DWORD),('affinity',ctypes.c_size_t),('priority',w.DWORD),('class_',w.DWORD)]
    class IO(ctypes.Structure):_fields_=[('v'+str(i),ctypes.c_uint64) for i in range(6)]
    class Extended(ctypes.Structure):_fields_=[('basic',Basic),('io',IO),('process_memory',ctypes.c_size_t),('job_memory',ctypes.c_size_t),('peak_process',ctypes.c_size_t),('peak_job',ctypes.c_size_t)]
    k=ctypes.WinDLL('kernel32',use_last_error=True)
    k.CreateJobObjectW.restype=ctypes.c_void_p;k.CreateJobObjectW.argtypes=[ctypes.c_void_p,ctypes.c_wchar_p]
    for name,args in [('SetInformationJobObject',[ctypes.c_void_p,ctypes.c_int,ctypes.c_void_p,ctypes.c_ulong]),('AssignProcessToJobObject',[ctypes.c_void_p,ctypes.c_void_p]),('TerminateJobObject',[ctypes.c_void_p,ctypes.c_uint]),('CloseHandle',[ctypes.c_void_p])]:getattr(k,name).argtypes=args
    handle=k.CreateJobObjectW(None,None);need(bool(handle),'Cannot create process containment job')
    limits=Extended();limits.basic.flags=0x2000|0x100|0x200;limits.process_memory=memory;limits.job_memory=memory
    if not k.SetInformationJobObject(handle,9,ctypes.byref(limits),ctypes.sizeof(limits)) or not k.AssignProcessToJobObject(handle,ctypes.c_void_p(process._handle)):
        process.kill();process.wait();k.CloseHandle(handle);raise OSError('Cannot enforce process-tree limits')
    resume=ctypes.WinDLL('ntdll').NtResumeProcess;resume.argtypes=[ctypes.c_void_p];resume.restype=ctypes.c_long
    if resume(ctypes.c_void_p(process._handle))!=0:k.TerminateJobObject(handle,1);k.CloseHandle(handle);raise OSError('Cannot resume contained child')
    return k,handle

def kill_tree(p,job):
    if job:job[0].TerminateJobObject(job[1],137)
    elif os.name=='nt':
        if p.poll() is None:p.kill()
    else:
        with contextlib.suppress(ProcessLookupError):os.killpg(p.pid,signal.SIGKILL)
    with contextlib.suppress(subprocess.TimeoutExpired):p.wait(timeout=1)

def invoke(directory,command,cap,request=None,budget=None,memory=None):
    """A1 raw wrapper with a strict whole-process deadline and tree watchdog."""
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True);result=directory/'result.json'
    if result.exists():
        value=read(result);unsigned=dict(value);h=unsigned.pop('payload_sha256');need(h==digest(unsigned),'Raw checksum mismatch');return value
    if memory is None:
        memory=a1.common.memory_limit()
        if os.name!='nt' and Path('/proc/meminfo').exists():
            available=next(int(row.split()[1])*1024 for row in Path('/proc/meminfo').read_text().splitlines() if row.startswith('MemAvailable:'))
            memory=min(memory,int(.8*available))
    if (directory/'request.json').exists():
        initial=read(directory/'request.json');hb=read(directory/'heartbeat.json') if (directory/'heartbeat.json').exists() else {}
        value=dict(request=initial,output=dict(status='INTERRUPTED',complete=False),external_wall_seconds=hb.get('elapsed',0),elapsed_is_lower_bound=True,peak_RSS_bytes=hb.get('peak'),memory_limit_bytes=initial['memory_limit_bytes'],exit_code=None,failure_reason='Interrupted attempt retained, never retried; uncertainty charged in budget.json')
    else:
        initial=dict(argv=list(map(str,command)),stdin=request,seconds=cap,memory_limit_bytes=memory,binary_sha256=sha(command[0]),started_utc=now());save(directory/'request.json',initial)
        start=time.monotonic();peak=0;reason=None;p=None;job=None;code=None;last=start;last_print=start
        if budget:budget.data['operation']=dict(cap=cap,elapsed=0);budget.tick()
        try:
            with (directory/'stdout.txt').open('w',encoding='utf-8') as stdout,(directory/'stderr.txt').open('w',encoding='utf-8') as stderr:
                kwargs=dict(cwd=ROOT,stdout=stdout,stderr=stderr,stdin=subprocess.PIPE if request is not None else subprocess.DEVNULL,text=True)
                if os.name=='nt':kwargs['creationflags']=0x4
                else:
                    kwargs['start_new_session']=True
                    def limits():
                        import resource
                        resource.setrlimit(resource.RLIMIT_AS,(memory,memory))
                        if sys.platform.startswith('linux'):ctypes.CDLL(None).prctl(1,signal.SIGKILL,0,0,0)
                    kwargs['preexec_fn']=limits
                p=subprocess.Popen(list(map(str,command)),**kwargs);job=process_tree(p,memory)
                if request is not None:
                    try:p.stdin.write(json.dumps(request)+'\n');p.stdin.close()
                    except BrokenPipeError:pass
                while True:
                    elapsed=time.monotonic()-start;peak=max(peak,a1.common.peak_rss(p) or 0)
                    if elapsed>=cap:reason='TIME_LIMIT'
                    if peak>=memory:reason='MEMORY_LIMIT'
                    if reason:kill_tree(p,job);break
                    if p.poll() is not None:break
                    if time.monotonic()-last>=.5:
                        save(directory/'heartbeat.json',dict(elapsed=elapsed,peak=peak,utc=now()))
                        if budget:budget.data['operation']['elapsed']=elapsed;budget.tick()
                        last=time.monotonic()
                    if time.monotonic()-last_print>=20:print('A2 running',directory.name,round(elapsed,1),'/',cap,'seconds',flush=True);last_print=time.monotonic()
                    time.sleep(.005)
                peak=max(peak,a1.common.peak_rss(p) or 0);code=p.wait(timeout=1)
        except KeyboardInterrupt:reason='INTERRUPTED'
        except Exception as ex:reason='PROCESS_ERROR';atomic(directory/'controller_error.txt',repr(ex).encode())
        finally:
            if p:kill_tree(p,job)
            if job:job[0].CloseHandle(job[1])
        elapsed=time.monotonic()-start
        if elapsed>cap and reason is None:reason='TIME_LIMIT'
        try:native=json.loads((directory/'stdout.txt').read_text(encoding='utf-8'))
        except (OSError,ValueError):native={}
        error=(directory/'stderr.txt').read_text(encoding='utf-8') if (directory/'stderr.txt').exists() else ''
        if reason is None and (any(s in error+json.dumps(native) for s in ('MemoryError','bad_alloc','Cannot allocate memory')) or code is not None and code&0xffffffff in (0xc0000017,0xc000012d)):reason='MEMORY_LIMIT'
        if reason is None and native.get('status') in ('TIMEOUT','TIME_LIMIT'):reason='TIME_LIMIT'
        if reason is None and (native.get('status')!='COMPLETE' or code!=0):reason=native.get('status','PROCESS_ERROR')
        value=dict(request=initial,output=native if reason is None else dict(status=reason,complete=False,partial_diagnostics=native),external_wall_seconds=elapsed,peak_RSS_bytes=peak or None,memory_limit_bytes=memory,exit_code=code,failure_reason=reason,ended_utc=now())
    for name in ('stdout.txt','stderr.txt'):
        if not (directory/name).exists():atomic(directory/name,b'')
    value['payload_sha256']=digest(value);save(result,value)
    if budget:budget.data['operation']=None;budget.tick()
    return value

def sources():
    files=[ROOT/p for p in OWN]+[ROOT/'CODEX_SSP_DEPTH1_A2_SIMPLE_7H.md',ROOT/'scripts/run_pi_depth1_dataset_a1_v1.py',ROOT/'scripts/report_pi_depth1_dataset_a1_v1.py',ROOT/'scripts/run_paper_pi_oracle_phased_v1.py',ROOT/'scripts/run_mlsb_gap_scoring_v1.py',ROOT/'CMakeLists.txt']+list((ROOT/'src').rglob('*.cpp'))+list((ROOT/'src').rglob('*.hpp'))
    return {rel(p):sha(p) for p in files}

def protected(out):
    path=Path(out)/'reference_lock.json'
    if path.exists():return read(path)['protected_files']
    files={}
    for folder in ('results','data/normalized','src','scripts','tests'):
        for p in (ROOT/folder).rglob('*'):
            if p.is_file() and OUT not in p.parents and Path(out) not in p.parents and '__pycache__' not in p.parts and p.suffix!='.pyc' and rel(p) not in OWN:files[rel(p)]=sha(p)
    for p in (ROOT/'build').rglob('*.exe'):files[rel(p)]=sha(p)
    for p in (ROOT/'CMakeLists.txt',ROOT/'README.md',ROOT/'data/catalog.csv',ROOT/'data/source.lock.json'):files[rel(p)]=sha(p)
    save(path,dict(protected_files=files,created_utc=now()));return files

def integrity(out,budget=None):
    files=read(Path(out)/'reference_lock.json')['protected_files'];count=0
    for path,h in files.items():
        if budget and budget.remaining()<10:return dict(passed=False,reason='Finalization budget reserved for report',checked=count,total=len(files))
        need((ROOT/path).exists() and sha(ROOT/path)==h,'Historical file changed: '+path);count+=1
        if budget and count%100==0:budget.tick()
    return dict(passed=True,checked=count,total=len(files))

def prepare(out=OUT,budget=None):
    out=Path(out);out.mkdir(parents=True,exist_ok=True);a1.tools_env()
    if (out/'manifest.json').exists():prepared(out);return
    protected(out)
    historical_manifest=read(ROOT/'results/pi_depth1_dataset_v1/a1/manifest.json')
    a1.verify_hashes(historical_manifest['binaries']);a1.verify_hashes({p:h for p,h in historical_manifest['sources'].items() if p.startswith('src/')})
    known,_=a1.archived_metadata()
    for p in lines(ROOT/'results/pi_depth1_dataset_v1/a1/parents.jsonl'):known[p['parent_id']]=p
    parents={};audit=[];counts=collections.Counter()
    for meta in sorted(known.values(),key=lambda p:(p['family'],p['parent_id'])):
        if meta['family'] not in a1.FAMILIES or meta['n']>24:continue
        if meta['family']!='SYNTHETIC' and counts[meta['family']]>=a1.LIMITS['real_parents_per_family']:continue
        try:p=a1.parent_record(meta)
        except (ValueError,KeyError,OSError) as ex:audit.append(dict(status='UNAVAILABLE_PARENT',parent_id=meta['parent_id'],reason=str(ex)));continue
        if p['parent_sha'] in parents:continue
        target=out/'instances'/(p['parent_sha']+'.ssp')
        if not target.exists():atomic(target,(ROOT/p['path']).read_bytes())
        p['source_path']=p['path'];p['path']=rel(target);parents[p['parent_sha']]=p;counts[p['family']]+=1
    # Reuse PI screens, never old Q1 labels. Canonical IDs remain A1's exact IDs.
    old_labels={s['state_sha256'] for s in lines(ROOT/'results/pi_depth1_dataset_v1/a1/completed_labels.jsonl')};pool=[]
    for s in lines(ROOT/'results/pi_depth1_dataset_v1/a1/eligible_pool.jsonl'):
        if s['parent_sha'] in parents and s['state_sha256'] not in old_labels:pool.append(dict(s,case_id='a2_'+s['state_sha256'][:24],label_cap_seconds=CAPS[s['remaining_n']],a2_source='verified A1 PI screen; Q1 not imported'))
    jsonl(out/'parents.jsonl',list(parents.values()));jsonl(out/'eligible_pool.jsonl',pool);jsonl(out/'candidate_audit.jsonl',audit)
    save(out/'screening_progress.json',dict(parent_index=0,cursors={},seen=sorted(old_labels|{s['state_sha256'] for s in pool})))
    for name in ('selected_states.jsonl','completed_labels.jsonl','censored.jsonl'):atomic(out/name,b'')
    block=a1.choose(pool);save_block(out,block)
    m=dict(stage='a2',sources=sources(),binaries={rel(p):sha(p) for p in (a1.D1,a1.PAPER)},caps={str(r):cap for r,cap in CAPS.items()},parent_registry_sha256=sha(out/'parents.jsonl'),reference_lock_sha256=sha(out/'reference_lock.json'),initial_selection_sha256=sha(out/'queue_blocks/000000.json'),created_utc=now(),reuse='A1 canonical identities, certified parents, PI trajectories, choose(), qcommand(), validate() and rebuild_datasets(); same native binaries and label schema',scope='No ML split/training; only known independently certified parents; stop on source exhaustion',standalone_preparation='Imports verified parents/PI screens and freezes a queue; no production Q1 or new native screening')
    m['fingerprint']=digest(m);save(out/'manifest.json',m);save(out/'environment.json',dict(python=sys.version,python_executable=sys.executable,build='Existing verified A1 Release binaries',label_caps=CAPS))
    print('A2 prepared:',len(parents),'parents;',len(pool),'PI candidates; zero newly generated production labels',flush=True)

def prepared(out=OUT):
    out=Path(out);m=read(out/'manifest.json');unsigned=dict(m);h=unsigned.pop('fingerprint');need(h==digest(unsigned),'Manifest checksum mismatch')
    need({int(k):v for k,v in m['caps'].items()}==CAPS,'A2 cap policy changed');a1.verify_hashes(m['sources']);a1.verify_hashes(m['binaries'])
    for file,key in [('parents.jsonl','parent_registry_sha256'),('reference_lock.json','reference_lock_sha256'),('queue_blocks/000000.json','initial_selection_sha256')]:need(sha(out/file)==m[key],'Frozen A2 input changed: '+file)
    return m

def save_block(out,states):
    out=Path(out);blocks=sorted((out/'queue_blocks').glob('*.json'));path=out/'queue_blocks'/f'{len(blocks):06d}.json'
    value=dict(index=len(blocks),states=states,PI_only_selection=True);value['sha256']=digest(value);save(path,value)
    all_states=lines(out/'selected_states.jsonl')+states;jsonl(out/'selected_states.jsonl',all_states)

def reconcile(out):
    states=[]
    for path in sorted((Path(out)/'queue_blocks').glob('*.json')):
        block=read(path);unsigned=dict(block);h=unsigned.pop('sha256');need(h==digest(unsigned),'Frozen queue block changed');states+=block['states']
    need(len({s['state_sha256'] for s in states})==len(states),'Duplicate state in A2 queue');jsonl(Path(out)/'selected_states.jsonl',states)
    with destination(out):
        try:return a1.rebuild_datasets()
        except (ValueError,KeyError):
            # A1's normal index builder is reused unchanged. If a completed
            # native output fails its invariants, preserve it as a censored
            # error instead of accepting a label or rewriting the raw result.
            parents={p['parent_sha']:p for p in lines(Path(out)/'parents.jsonl')};complete=[];censored=[]
            for state in states:
                raw=Path(out)/'raw'/state['case_id']/'result.json'
                if not raw.exists():continue
                w=read(raw);unsigned=dict(w);h=unsigned.pop('payload_sha256');need(h==digest(unsigned),'Raw checksum failure')
                reason=w['output'].get('status','ERROR')
                if reason=='COMPLETE':
                    try:complete.append(a1.validate(state,parents[state['parent_sha']],w));continue
                    except (ValueError,KeyError) as ex:reason='VALIDATION_ERROR';detail=str(ex)
                else:detail=w.get('failure_reason')
                censored.append(dict(state,status=reason,completion_status='CENSORED',failure_reason=detail,process_wall_seconds=w['external_wall_seconds'],peak_RSS_bytes=w['peak_RSS_bytes'],memory_limit_bytes=w['memory_limit_bytes'],partial_diagnostics=w['output'],raw=rel(raw)))
            jsonl(Path(out)/'completed_labels.jsonl',complete);jsonl(Path(out)/'censored.jsonl',censored);return complete,censored

def append_attempt(out,state,parent,w,complete,censored):
    """Reuse A1's exact validator; checkpoint only the updated dataset index."""
    raw=Path(out)/'raw'/state['case_id']/'result.json';reason=w['output'].get('status','ERROR');detail=w.get('failure_reason')
    if reason=='COMPLETE':
        try:
            with destination(out):record=a1.validate(state,parent,w)
            complete.append(record);jsonl(Path(out)/'completed_labels.jsonl',complete);return
        except (ValueError,KeyError) as ex:reason='VALIDATION_ERROR';detail=str(ex)
    censored.append(dict(state,status=reason,failure_reason=detail,process_wall_seconds=w['external_wall_seconds'],peak_RSS_bytes=w['peak_RSS_bytes'],memory_limit_bytes=w['memory_limit_bytes'],partial_diagnostics=w['output'],raw=rel(raw)))
    jsonl(Path(out)/'censored.jsonl',censored)

def extend_queue(out,budget):
    out=Path(out);parents=lines(out/'parents.jsonl');pool=lines(out/'eligible_pool.jsonl');selected=lines(out/'selected_states.jsonl');used={s['state_sha256'] for s in selected}
    block=a1.choose([s for s in pool if s['state_sha256'] not in used])
    if block:save_block(out,block);return True
    progress=read(out/'screening_progress.json');seen=set(progress['seen']);generated={p['parent_sha']:list(a1.trajectory_candidates(p)) for p in parents}
    audit=lines(out/'candidate_audit.jsonl');budget.tick('screening');exhausted=0;attempted=0
    while budget.can_start(120) and exhausted<len(parents):
        index=progress['parent_index']%len(parents);progress['parent_index']+=1;p=parents[index];h=p['parent_sha'];entries=generated[h];cursor=progress['cursors'].get(h,0)
        while cursor<len(entries) and a1.canonical(p,entries[cursor]['prefix']) in seen:cursor+=1
        if cursor>=len(entries):exhausted+=1;continue
        exhausted=0;entry=entries[cursor];progress['cursors'][h]=cursor+1;key=a1.canonical(p,entry['prefix']);seen.add(key);progress['seen']=sorted(seen);save(out/'screening_progress.json',progress)
        directory=out/'screening'/key;w=invoke(directory,[a1.PAPER],120,dict(mode='frozen_dfs',instance=str(ROOT/p['path']),prefix=entry['prefix'],U=p['U'],order=p['optimal_order'],seconds=120),budget)
        o=w['output'];b=o.get('tree_nodes');status='ELIGIBLE' if o.get('status')=='COMPLETE' and isinstance(b,int) and b>=2 else 'INACTIVE_OR_INCOMPLETE'
        if status=='ELIGIBLE' and budget.can_start(2):
            bounds=invoke(out/'bounds'/key,[a1.PAPER],2,dict(mode='bounds',instance=str(ROOT/p['path']),prefix=entry['prefix'],U=p['U'],seconds=2),budget)['output'].get('bounds')
            if bounds and bounds[3]<p['U']:
                r=entry['remaining_n'];pool.append(dict(case_id='a2_'+key[:24],state_sha256=key,parent_sha=h,canonical_instance_sha256=p['canonical_instance_sha256'],parent_id=p['parent_id'],family=p['family'],original_n=p['n'],m=p['m'],c=p['c'],U=p['U'],prefix=entry['prefix'],remaining=[j for j in range(p['n']) if j not in entry['prefix']],remaining_n=r,root_bounds=bounds,B=b,difficulty_bin=a1.binof(b),baseline_raw=rel(directory/'result.json'),baseline_raw_sha256=sha(directory/'result.json'),trajectory=entry['trajectory'],label_cap_seconds=CAPS[r],a2_source='fresh A1 PI trajectory screen'))
        audit.append(dict(state_sha256=key,parent_id=p['parent_id'],remaining_n=entry['remaining_n'],status=status,B=b,raw=rel(directory/'result.json')));jsonl(out/'candidate_audit.jsonl',audit);jsonl(out/'eligible_pool.jsonl',pool);attempted+=1
        if w['output'].get('status')=='INTERRUPTED':raise KeyboardInterrupt()
        if attempted>=60:
            block=a1.choose([s for s in pool if s['state_sha256'] not in used])
            if block:break
            attempted=0
    progress['seen']=sorted(seen);save(out/'screening_progress.json',progress);block=a1.choose([s for s in pool if s['state_sha256'] not in used])
    if block:save_block(out,block);return True
    return False

def report(out=OUT):
    out=Path(out);complete=lines(out/'completed_labels.jsonl');censored=lines(out/'censored.jsonl');all_rows=complete+censored;budget=read(out/'budget.json') if (out/'budget.json').exists() else {}
    rows=[]
    for r in range(7,13):
        good=[s for s in complete if s['remaining_n']==r];bad=[s for s in censored if s['remaining_n']==r];times=[s['process_wall_seconds'] for s in good];attempts=good+bad
        rows.append(dict(r=r,cap=CAPS[r],complete=len(good),timeouts=sum(s['status']=='TIME_LIMIT' for s in bad),errors=sum(s['status']!='TIME_LIMIT' for s in bad),timeout_rate=sum(s['status']=='TIME_LIMIT' for s in bad)/len(attempts) if attempts else None,parents=len({s['parent_sha'] for s in attempts}),mean_complete_seconds=sum(times)/len(times) if times else None,median_complete_seconds=tables.quantile(times,.5),p90_complete_seconds=tables.quantile(times,.9,10),spent_seconds=sum(s['process_wall_seconds'] for s in attempts)))
    families=[dict(family=f,complete=sum(s['family']==f for s in complete),censored=sum(s['family']==f for s in censored),parents=len({s['parent_sha'] for s in all_rows if s['family']==f})) for f in a1.FAMILIES]
    with destination(out):
        tables.csvsave(out,'calibration_by_remaining_jobs.csv',rows);tables.csvsave(out,'calibration_by_family.csv',families)
    text='# SSP Depth-1 Stage A2\n\n'+f'Complete unique labels: **{len(complete)}**; timeouts: **{sum(s["status"]=="TIME_LIMIT" for s in censored)}**; other censored/error attempts: **{sum(s["status"]!="TIME_LIMIT" for s in censored)}**. Original parents: **{len({s["parent_sha"] for s in all_rows})}**. Stop reason: {budget.get("stop_reason","not launched")}.\n\n'
    text+=f'Cumulative execution wall time, including screening, labeling and reporting checkpoints: {budget.get("charged_seconds",0):.3f} seconds. Remaining original budget: {max(0,budget.get("limit_seconds",0)-budget.get("charged_seconds",0)):.3f} seconds. Final closing checkpoint is retained in budget.json.\n\n'+tables.table(rows)+'\n'+tables.table(families)+'\n'
    native=sum(s['native_Q1_wall_seconds'] for s in complete);disagree=sum(s['PI_regret']>0 for s in complete)
    text+=f'Native complete-vector time: {native:.6f} seconds. PI/Depth-1 disagreement (positive regret): {disagree}/{len(complete)}. Median PI regret: {tables.fmt(tables.quantile([s["PI_regret"] for s in complete],.5))}; sum PI regret: {sum(s["PI_regret"] for s in complete)}. This is a data-quality diagnostic, not learner accuracy.\n\n'
    if (out/'verification.json').exists():text+='Final historical integrity check: '+json.dumps(read(out/'verification.json')['historical_integrity'],sort_keys=True)+'.\n\n'
    text+='A2 calls the original A1 parent/provenance, canonical deduplication, PI trajectory, selection, Q1 command, label validation and reporting helpers. Every candidate value is required; Q1(PI)=independently screened B(P), fixed certified U, original instance/IDs, minimizers and tie rules are checked. A timeout/error contributes zero complete labels; raw attempts are immutable, retained and never silently retried. Selection blocks rotate sizes/families using only PI metadata. Known independently certified parents are reused; no uncertified state is accepted. Source exhaustion is an explicit stopping condition.\n\n'
    text+='Budget resumes use the same original allowance, not another seven hours. Half-second heartbeats checkpoint active runtime; uncertain unobserved work after an OS/process failure is conservatively charged up to the outstanding attempt ceiling, excluding offline downtime. A recovered interrupted duration is a heartbeat lower bound; budget.json records the uncertainty charge. The last 60 seconds plus cleanup are reserved before starting a label. Screening also respects remaining wall time. Report/status never start solvers.\n\n'
    text+='Native setup, full candidate computation and serialization are included in the external deadline. One shared native clock covers all candidates; no per-candidate reset. Windows uses a kill-on-close memory-limited process-tree Job Object; POSIX uses a process group and stricter address-space limits. Memo cap remains 10,000,000, memory cap min(8 GiB,80% available RAM). Complete-only timing summaries exclude censored cases; spent time includes them. n, tools, capacity, prefix and source difficulty vary, and caps induce selection bias. No 3,000-label promise, ML split/training, Depth-2 or unrelated campaign.\n\n'
    text+='Launch/resume: `python scripts/run_pi_depth1_dataset_a2_v1.py all --duration-hours 7`. `report` rebuilds derived outputs only; `status` writes nothing. Full raw vectors and states: completed_labels.jsonl; incomplete attempts: censored.jsonl; original parent context: parents.jsonl; provenance hashes: manifest.json/reference_lock.json.\n'
    atomic(out/'REPORT.md',text.encode());print(out/'REPORT.md',flush=True)

def run(out=OUT,hours=7,entry=None,test_margin=None):
    out=Path(out);a1.tools_env();reason='SOURCE_EXHAUSTED';margin=MARGIN if test_margin is None else test_margin
    if test_margin is not None:need('smoke' in str(out) and out!=OUT,'Test margin requires an isolated smoke directory')
    with writer(out):
        budget=Budget(out,hours,entry)
        try:
            prepare(out,budget);prepared(out);complete,censored=reconcile(out)
            while budget.remaining()>margin:
                states=lines(out/'selected_states.jsonl');pmap={p['parent_sha']:p for p in lines(out/'parents.jsonl')}
                for s in states:
                    directory=out/'raw'/s['case_id']
                    if (directory/'result.json').exists():continue
                    cap=CAPS[s['remaining_n']]
                    if not budget.can_start(cap,margin):reason='BUDGET_LIMIT';break
                    prepared(out)
                    if not budget.can_start(cap,margin):reason='BUDGET_LIMIT';break
                    budget.tick('labeling');p=pmap[s['parent_sha']]
                    w=invoke(directory,a1.qcommand(s,p,seconds=cap),cap,budget=budget)
                    append_attempt(out,s,p,w,complete,censored)
                    print('A2',s['case_id'],'r',s['remaining_n'],w['output'].get('status'),'complete',len(complete),'censored',len(censored),'remaining_s',round(budget.remaining(),1),flush=True)
                    if w['output'].get('status')=='INTERRUPTED':reason='INTERRUPTED';break
                else:
                    if extend_queue(out,budget):continue
                    reason='BUDGET_LIMIT' if not budget.can_start(120,margin) else 'SOURCE_EXHAUSTED'
                    break
                break
            else:reason='BUDGET_LIMIT'
        except KeyboardInterrupt:reason='INTERRUPTED'
        except Exception as ex:reason='ERROR';save(out/'ERROR.json',dict(error=repr(ex),utc=now()));raise
        finally:
            budget.tick('report')
            check=integrity(out,budget) if (out/'reference_lock.json').exists() else dict(passed=False,reason='Preparation incomplete')
            save(out/'verification.json',dict(historical_integrity=check,stop_reason=reason));budget.finish(reason);report(out);budget.tick('report');budget.finish(reason);report(out);budget.tick('report');budget.finish(reason)

def verify(out=OUT):
    out=Path(out);out.mkdir(parents=True,exist_ok=True);a1.tools_env();protected(out)
    commands=[['ctest','--test-dir',a1.BUILD,'-C','Release','--output-on-failure','--timeout','60'],[a1.BUILD/'a1_depth1_checks.exe']]
    code="import sys,unittest;from pathlib import Path;sys.path.insert(0,'tests');import test_paper_ssp as p;p.EXE=Path('build/a1_release/ssp_paper.exe').resolve();import test_pi_depth1 as d;d.EXE=Path('build/a1_release/ssp_pi_depth1.exe').resolve();import test_paper_phase2 as q;q.EXE=p.EXE;import test_pi_depth1_runner as r;import test_pi_depth1_dataset_a1 as a;s=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(x) for x in [p,q,d,r,a]);v=unittest.TextTestRunner(verbosity=2).run(s);sys.exit(not v.wasSuccessful())"
    commands+=[[sys.executable,'-c',code],[sys.executable,'-m','unittest','discover','-s','tests','-p','test_pi_depth1_dataset_a2.py','-v']]
    results=[]
    for i,command in enumerate(commands):
        path=out/'checks'/f'test_{i}.json';previous=read(path) if path.exists() else {}
        if i<3 and previous.get('exit_code')==0 and previous.get('argv')==list(map(str,command)):
            # Historical dependencies/binaries are rehashed by integrity below.
            results.append(previous);continue
        p=subprocess.run(list(map(str,command)),cwd=ROOT,capture_output=True,text=True,timeout=600);value=dict(argv=list(map(str,command)),exit_code=p.returncode,stdout=p.stdout,stderr=p.stderr);save(path,value);results.append(value);need(p.returncode==0,'A2 prep check failed: '+p.stdout+p.stderr)
    check=integrity(out);save(out/'preparation_verification.json',dict(passed=True,checks=results,historical_integrity=check,production_A2_labels_generated=0,sources=sources()));print('A2 checks passed; production seven-hour run was not started.',flush=True)

def status(out=OUT):
    out=Path(out);print(json.dumps(dict(prepared=(out/'manifest.json').exists(),complete=len(lines(out/'completed_labels.jsonl')),censored=len(lines(out/'censored.jsonl')),budget=read(out/'budget.json') if (out/'budget.json').exists() else 'not launched'),indent=2))

def main(argv=None):
    entry=time.monotonic();parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=('prepare','verify','run','all','report','status'));parser.add_argument('--duration-hours',type=float,default=7);args=parser.parse_args(argv)
    if not 0<args.duration_hours<=7:parser.error('Duration must be >0 and <=7 hours; resumes cannot extend it')
    if args.command in ('all','run'):run(hours=args.duration_hours,entry=entry)
    elif args.command in ('prepare','verify'):
        with writer(OUT):globals()[args.command]()
    else:globals()[args.command]()

if __name__=='__main__':main()
