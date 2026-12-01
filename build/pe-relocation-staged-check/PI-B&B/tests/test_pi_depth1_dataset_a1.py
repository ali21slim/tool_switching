"""A1 quota, context, censor/resume and derived-only reporting regressions."""
import contextlib, io, json, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'scripts'))
import run_pi_depth1_dataset_a1_v1 as a
import report_pi_depth1_dataset_a1_v1 as report

class A1Tests(unittest.TestCase):
    def test_quota_parent_caps_and_no_small_backfill(self):
        pool=[]
        for r in range(7,13):
            for i in range(24):
                family=a.FAMILIES[i%4];parent=f'{family}_{i}'
                pool.append(dict(case_id=f'{r}_{i}',state_sha256=f'{r}_{i:03}',remaining_n=r,parent_sha=parent,family=family,difficulty_bin=('2-49','50-199','200-999','1000+')[i%4]))
        selected=a.choose(pool);self.assertEqual(len(selected),60)
        self.assertTrue(all(sum(s['remaining_n']==r for s in selected)==10 for r in range(7,13)))
        for s in selected:self.assertLessEqual(sum(x['parent_sha']==s['parent_sha'] for x in selected),2 if s['family']=='SYNTHETIC' else 3)
        fewer=a.choose([s for s in pool if s['remaining_n']!=12]);self.assertEqual(len(fewer),50)
        self.assertEqual(a.choose(pool),selected)
    def test_canonical_order_and_incumbent_context(self):
        parent=dict(canonical_instance_sha256='full_incidence_hash',U=12)
        self.assertNotEqual(a.canonical(parent,[0,2,1]),a.canonical(parent,[0,1,2]))
        self.assertNotEqual(a.canonical(parent,[0,1]),a.canonical(dict(parent,U=13),[0,1]))
    def test_augmenting_paths_reserve_scarce_high_r_capacity(self):
        pool=[]
        for i in range(10):
            for kind,family,sizes in [('high','Yanasse',range(7,13)),('low','Crama',range(7,10))]:
                for r in sizes:
                    ident=f'{kind}_{i:02}_{r}'
                    pool.append(dict(case_id=ident,state_sha256=ident,remaining_n=r,parent_sha=f'{kind}_{i}',family=family,difficulty_bin='2-49'))
        self.assertLess(len(a.greedy_choose(pool)),60)
        selected=a.choose(pool)
        self.assertEqual(len(selected),60)
        self.assertTrue(all(sum(s['remaining_n']==r for s in selected)==10 for r in range(7,13)))
        self.assertTrue(all(sum(s['parent_sha']==h for s in selected)<=3 for h in {s['parent_sha'] for s in selected}))
    def test_trajectory_is_reachable_from_seed(self):
        parent=dict(n=10,jobs=[[0,1],[1,2],[2,3],[3,4],[4,5],[0,5],[0,2],[1,3],[2,4],[3,5]],canonical_instance_sha256='a'*64)
        for row in a.trajectory_candidates(parent):
            trajectory=row['trajectory'];p=list(trajectory['seed_prefix'])
            for step in trajectory['steps']:p.insert(step['position'],step['job'])
            self.assertEqual(row['prefix'],p);self.assertEqual(len(p),len(set(p)))
    def test_forced_failure_raw_resume_is_immutable(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
            out=Path(folder)
            with patch.object(a,'OUT',out):
                code="import json;print(json.dumps({'status':'MEMO_LIMIT','complete':False,'root_decision':None}));raise SystemExit(2)"
                first=a.execute(out/'raw/test',[sys.executable,'-c',code],seconds=1,kind='checks');before=a.sha(out/'raw/test/result.json')
                with patch.object(a.subprocess,'Popen',side_effect=AssertionError('Resume launched process')):second=a.execute(out/'raw/test',[sys.executable,'-c',code],seconds=1,kind='checks')
                self.assertEqual(first,second);self.assertEqual(before,a.sha(out/'raw/test/result.json'));self.assertTrue((out/'raw/test/stdout.txt').is_file())
    def test_report_status_launch_no_solver_and_preserve_evidence(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
            out=Path(folder);a.jsonl(out/'selected_states.jsonl',[]);a.jsonl(out/'completed_labels.jsonl',[]);a.jsonl(out/'censored.jsonl',[])
            before={p.name:a.sha(p) for p in out.iterdir()}
            with patch.object(a,'OUT',out),patch.object(a.subprocess,'Popen',side_effect=AssertionError('Read-only command launched a process')),contextlib.redirect_stdout(io.StringIO()):
                report.build(out);first=a.sha(out/'REPORT.md');report.build(out);self.assertEqual(first,a.sha(out/'REPORT.md'));a.status()
            self.assertTrue(all(a.sha(out/name)==h for name,h in before.items()))
    def test_quantiles_do_not_invent_high_quantiles(self):
        self.assertIsNone(report.quantile([1,2],.9,10));self.assertEqual(report.quantile([1,3],.5),2)
    def test_stage_a2_rejected(self):
        with patch.object(sys,'argv',['runner','status','--stage','a2']),contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as error:a.main()
        self.assertNotEqual(error.exception.code,0)

if __name__=='__main__':unittest.main()
