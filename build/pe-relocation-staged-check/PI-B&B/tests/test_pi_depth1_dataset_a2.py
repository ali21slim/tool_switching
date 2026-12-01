"""Brief A2 smoke and wrapper tests; no production campaign is started."""
import collections,contextlib,ctypes,io,json,os,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
import run_pi_depth1_dataset_a2_v1 as a

class A2Tests(unittest.TestCase):
    def folder(self):return tempfile.TemporaryDirectory(prefix='a2_simple_smoke_',dir=ROOT/'build')
    def test_caps_and_user_command(self):
        self.assertEqual(a.CAPS,{7:30,8:30,9:60,10:120,11:120,12:180})
        with patch.object(a,'run') as launch:a.main(['all','--duration-hours','7']);self.assertEqual(launch.call_args.kwargs['hours'],7)
        with contextlib.redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):a.main(['all','--duration-hours','8'])
    def test_budget_resume_does_not_grant_another_seven_hours(self):
        with self.folder() as folder:
            b=a.Budget(folder,.001);time.sleep(.015);b.tick();b.finish('TEST');charged=b.data['charged_seconds']
            resumed=a.Budget(folder,.001);self.assertGreaterEqual(resumed.data['charged_seconds'],charged);self.assertEqual(resumed.data['limit_seconds'],3.6)
            with self.assertRaises(ValueError):a.Budget(folder,7)
            resumed.finish('TEST')
    def test_preparation_can_be_read_back_without_starting_solvers(self):
        with self.folder() as folder:
            out=Path(folder)
            def small_lock(destination):a.save(Path(destination)/'reference_lock.json',dict(protected_files={}));return {}
            with patch.object(a,'protected',side_effect=small_lock),patch.object(a.subprocess,'Popen',side_effect=AssertionError('Preparation started a solver')),contextlib.redirect_stdout(io.StringIO()):
                a.prepare(out);manifest=a.prepared(out);a.prepare(out)
            self.assertEqual(manifest['stage'],'a2');self.assertFalse((out/'budget.json').exists());self.assertFalse((out/'raw').exists())
            self.assertEqual({int(k):v for k,v in manifest['caps'].items()},a.CAPS)
    def test_timeout_kills_process_tree_and_never_retries(self):
        with self.folder() as folder:
            out=Path(folder);pidfile=out/'child.pid';code="import subprocess,sys,time,pathlib;p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(20)']);pathlib.Path(sys.argv[1]).write_text(str(p.pid));time.sleep(20)"
            raw=out/'forced';w=a.invoke(raw,[sys.executable,'-c',code,str(pidfile)],.4)
            self.assertEqual(w['output']['status'],'TIME_LIMIT');self.assertFalse(w['output']['complete']);self.assertLess(w['external_wall_seconds'],2);self.assertTrue(pidfile.exists())
            pid=int(pidfile.read_text())
            if os.name=='nt':
                k=ctypes.WinDLL('kernel32');k.OpenProcess.restype=ctypes.c_void_p;k.OpenProcess.argtypes=[ctypes.c_ulong,ctypes.c_int,ctypes.c_ulong];k.WaitForSingleObject.argtypes=[ctypes.c_void_p,ctypes.c_ulong];k.CloseHandle.argtypes=[ctypes.c_void_p];h=k.OpenProcess(0x100000,False,pid)
                if h:self.assertEqual(k.WaitForSingleObject(h,1000),0);k.CloseHandle(h)
            else:
                path=Path(f'/proc/{pid}/stat');self.assertTrue(not path.exists() or path.read_text().split()[2]=='Z')
            before=a.sha(raw/'result.json')
            with patch.object(a.subprocess,'Popen',side_effect=AssertionError('Attempt retried')):again=a.invoke(raw,[sys.executable],10)
            self.assertEqual(w,again);self.assertEqual(before,a.sha(raw/'result.json'))
    def test_memory_limit(self):
        with self.folder() as folder:
            w=a.invoke(folder,[sys.executable,'-c','x=bytearray(200*1024*1024)'],3,memory=48*1024**2)
            self.assertEqual(w['output']['status'],'MEMORY_LIMIT')
    def test_read_only_report_status(self):
        with self.folder() as folder:
            out=Path(folder)
            for name in ('completed_labels.jsonl','censored.jsonl'):a.jsonl(out/name,[])
            before={p.name:a.sha(p) for p in out.iterdir()}
            with patch.object(a.subprocess,'Popen',side_effect=AssertionError('Report executed a solver')),contextlib.redirect_stdout(io.StringIO()):a.report(out);a.status(out)
            self.assertTrue(all(a.sha(out/p)==h for p,h in before.items()))
    def test_short_run_stops_at_budget_and_resumes_without_solving(self):
        with self.folder() as folder:
            out=Path(folder);a.save(out/'manifest.json',{});a.jsonl(out/'parents.jsonl',[]);a.jsonl(out/'selected_states.jsonl',[dict(case_id='pending',remaining_n=12)])
            with patch.object(a,'prepare'),patch.object(a,'prepared'),patch.object(a,'reconcile',return_value=([],[])),patch.object(a,'integrity',return_value=dict(passed=True)),patch.object(a,'report'),patch.object(a.subprocess,'Popen',side_effect=AssertionError('Case dispatched without its full cap')):
                a.run(out,.0001,test_margin=.01);first=a.read(out/'budget.json');a.run(out,.0001,test_margin=.01)
            self.assertEqual(first['stop_reason'],'BUDGET_LIMIT');self.assertAlmostEqual(a.read(out/'budget.json')['limit_seconds'],.36)
    def test_short_native_smoke_three_exact_labels_and_one_timeout(self):
        with self.folder() as folder:
            smoke(Path(folder))

def smoke(out):
    """Reuse A1's independent tiny cases and exact validation, under A2 caps."""
    out=Path(out);a.a1.tools_env();tiny=a.read(ROOT/'results/pi_depth1_dataset_v1/a1/checks/tiny_nonmemoized.json');cases=json.loads(tiny['stdout'])['cases'][:4]
    parents=[];states=[];complete=[];censored=[]
    for i,case in enumerate(cases):
        path=out/f'tiny_{i}.ssp';jobs=[{t for t,x in enumerate(row) if x} for row in case['requirements']];a.a1.common.write_instance(path,jobs,case['m'],case['c'])
        certificate=a.invoke(out/'proof'/str(i),[a.a1.PAPER],5,dict(mode='paper_pi',instance=str(path),seconds=5));o=certificate['output'];a.need(o['status']=='COMPLETE' and o['objective']==case['U'],'Tiny certificate mismatch')
        p=a.a1.parent_record(dict(parent_id=f'a2_smoke_{i}',family='SYNTHETIC',path=a.rel(path),U=o['objective'],optimal_order=o['optimal_order'],certificate_path=a.rel(out/'proof'/str(i)/'result.json')));parents.append(p)
        prefix=case['prefix'];baseline=a.invoke(out/'baseline'/str(i),[a.a1.PAPER],5,dict(mode='frozen_dfs',instance=str(path),U=p['U'],prefix=prefix,order=p['optimal_order'],seconds=5));bounds=a.invoke(out/'bounds'/str(i),[a.a1.PAPER],5,dict(mode='bounds',instance=str(path),prefix=prefix,U=p['U'],seconds=5))['output']['bounds'];key=a.a1.canonical(p,prefix);r=p['n']-len(prefix)
        state=dict(case_id='smoke_'+str(i),state_sha256=key,parent_sha=p['parent_sha'],canonical_instance_sha256=p['canonical_instance_sha256'],parent_id=p['parent_id'],family=p['family'],original_n=p['n'],m=p['m'],c=p['c'],U=p['U'],prefix=prefix,remaining=[j for j in range(p['n']) if j not in prefix],remaining_n=r,root_bounds=bounds,B=baseline['output']['tree_nodes'],difficulty_bin=a.a1.binof(baseline['output']['tree_nodes']),baseline_raw=a.rel(out/'baseline'/str(i)/'result.json'),baseline_raw_sha256=a.sha(out/'baseline'/str(i)/'result.json'),trajectory=dict(kind='A1 independent tiny fixture'),label_cap_seconds=5)
        states.append(state)
        # Fourth distinct state deliberately exceeds a whole-process deadline.
        w=a.invoke(out/'raw'/state['case_id'],a.a1.qcommand(state,p,seconds=5),5 if i<3 else 1e-9)
        if i<3:a.need(w['output'].get('root_decision')==case['decision'],'Tiny complete-vector mismatch')
        else:a.need(w['output']['status']=='TIME_LIMIT' and not w['output']['complete'],'Forced timeout accepted a label')
        a.append_attempt(out,state,p,w,complete,censored)
    a.jsonl(out/'parents.jsonl',parents);a.jsonl(out/'selected_states.jsonl',[]);a.save_block(out,states)
    a.need(a.reconcile(out)==(complete,censored),'Incremental checkpoints differ from A1 record reconstruction')
    a.need(len(complete)==3 and len(censored)==1,'Smoke timeout contaminated complete labels');raw_hashes={str(p):a.sha(p) for p in (out/'raw').glob('*/result.json')}
    a.atomic(out/'completed_labels.jsonl',b'')
    with patch.object(a.subprocess,'Popen',side_effect=AssertionError('Resume replayed native work')):again=a.reconcile(out)
    a.need(again==(complete,censored) and all(a.sha(p)==h for p,h in raw_hashes.items()),'Resume changed/replayed raw attempts')
    a.save(out/'smoke_verification.json',dict(passed=True,complete=3,forced_timeout=1,A1_validations_reused=True,raw_unchanged_on_reconcile=True,production_labels_generated=0))

if __name__=='__main__':unittest.main()
