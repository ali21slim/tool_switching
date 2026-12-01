"""Frozen quota selection, native probe reconstruction, budget and capture CLI checks."""
import io,json,sys,tempfile,subprocess,unittest
from pathlib import Path
from contextlib import redirect_stdout,redirect_stderr
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import run_mlsb_width_depth_diagnostic_v1 as d
class WidthDepthTests(unittest.TestCase):
    def test_selection_strata_and_order(self):
        def state(category,i,depth=4):
            scores={'ALL_EQUAL':[2,2,2],'BEST_TIE_ONLY':[2,2,3],'UNIQUE_BEST':[1,2,3]}[category]
            r=dict(instance_id='tiny',prefix=[i],incumbent_U=7,parent_LB=4,depth=depth,decision_ordinal=i,top3_records=[dict(N2=x) for x in scores]);r['state_id'],r['selection_rank']=d.rank_key(r);r['category']=d.category(r);return r
        records=[state('ALL_EQUAL',i) for i in range(17)]+[state('BEST_TIE_ONLY',i) for i in range(20,29)]+[state('UNIQUE_BEST',i) for i in range(30,40)]
        a,short=d.choose(records,d.WIDTH_TARGET,25)
        b,again=d.choose(list(reversed(records)),d.WIDTH_TARGET,25)
        self.assertEqual([r['state_id'] for r in a],[r['state_id'] for r in b]);self.assertEqual(len(a),25)
        self.assertEqual(short,dict.fromkeys(d.BUCKETS,0))
        dep,short=d.choose(a,d.DEPTH_TARGET,10)
        self.assertEqual(len(dep),10);self.assertTrue({r['state_id'] for r in dep}<={r['state_id'] for r in a})
        a,short=d.choose(records[:4],d.WIDTH_TARGET,25)
        self.assertEqual(len(a),4);self.assertEqual(sum(short.values()),21)
        x=state('ALL_EQUAL',999,9);self.assertNotEqual(x['state_id'],state('ALL_EQUAL',998,9)['state_id'])
    def test_cli_capture_and_native_probe(self):
        solver=d.base.executable('ssp_solver');probe=d.base.executable('ssp_lookahead_probe')
        with tempfile.TemporaryDirectory(dir=d.ROOT/'build') as folder:
            root=Path(folder);instance=d.ROOT/'data/normalized/Yanasse/Tabela5/L1-3.ssp';order=d.ROOT/'results/initializer_research_v2/incumbents/Yanasse__Tabela5__L1-3__ms40.txt';cap=root/'capture.jsonl';output=root/'probe.jsonl';states=root/'selected.jsonl'
            args=[str(solver),'--instance',str(instance),'--policy','mlsb','--initial-order-file',str(order),'--time-limit-s','45','--node-limit','300']
            plain=subprocess.run(args,capture_output=True,text=True);self.assertEqual(plain.returncode,3,plain.stderr)
            captured=subprocess.run(args+['--capture-mlsb-states',str(cap)],capture_output=True,text=True);self.assertEqual(captured.returncode,3,captured.stderr)
            a,b=json.loads(plain.stdout),json.loads(captured.stdout)
            for k in ('status','objective','permutation','search_nodes','search_leaves','bound_prunes','branch_decisions','expert_probe_nodes'):
                self.assertEqual(a[k],b[k])
            self.assertNotIn('mlsb_state_capture',a)
            observations=d.lines(cap);self.assertGreaterEqual(len(observations),10)
            selected=[]
            for r in observations[:10]:
                r['state_id'],r['selection_rank']=d.rank_key(r);r['category']=d.category(r);r['source_checksum']=d.sha(cap);r['depth_selected']=True;selected.append(r)
            selected.sort(key=lambda r:r['state_id']);states.write_bytes(d.jsonl_bytes(selected))
            argv=[str(probe),'--instance',str(instance),'--states-jsonl',str(states),'--output-jsonl',str(output),'--width-budget-per-state','50000','--depth-budget-per-state','200000','--state-time-limit-s','45','--global-misses-remaining','25000000']
            run=subprocess.run(argv,capture_output=True,text=True);self.assertEqual(run.returncode,0,run.stderr)
            results=d.lines(output);self.assertEqual(len(results),10)
            for result,r in zip(results,selected,strict=True):d.validate_probe_row(result,r)
            result,r=results[0],selected[0]
            self.assertEqual(result['arms']['D2W3']['status'],'COMPLETE')
            self.assertEqual(result['arms']['D2W5']['status'],'COMPLETE')
            self.assertEqual(result['arms']['D3W3']['status'],'COMPLETE')
            self.assertEqual(result['arms']['D2W3']['selectors']['count2']['selected_job'],r['original_chosen_job'])
            self.assertEqual(result['arms']['D2W3']['candidates'][0]['N2'],r['top3_records'][0]['N2'])
            self.assertEqual(result['arms']['D2W3']['candidates'][0]['TSB'],r['top3_records'][0]['TSB'])
            self.assertEqual(result['arms']['D2W5']['checkpoint_misses'],result['arms']['D3W3']['checkpoint_misses'])
            self.assertEqual(result['arms']['D2W5']['incremental_misses'],result['arms']['D2W5']['misses']-result['arms']['D2W3']['misses'])
            output.unlink()
            for policy in ('baseline','tsb','mlsb_linear','mlsb_quadratic','mlsb_balanced'):
                q=subprocess.run([str(solver),'--instance',str(instance),'--policy',policy,'--initial-order-file',str(order),'--capture-mlsb-states',str(cap)],capture_output=True,text=True)
                self.assertNotEqual(q.returncode,0)
            for extra in (['--capture-mlsb-states'],['--capture-mlsb-states',str(cap),'--diagnose-mlsb-scoring',str(root/'trace.jsonl')],['--capture-mlsb-states',str(root)],['--capture-mlsb-states',str(root/'missing'/'trace.jsonl')]):
                q=subprocess.run(args+extra,capture_output=True,text=True);self.assertNotEqual(q.returncode,0)
            q=subprocess.run([str(solver),'--instance',str(instance),'--policy','mlsb','--capture-mlsb-states',str(cap)],capture_output=True,text=True);self.assertNotEqual(q.returncode,0)
            for name,budget in (('D2W5','0'),('D3W3','0')):
                output.unlink(missing_ok=True);low=argv[:];low[low.index('--width-budget-per-state' if name=='D2W5' else '--depth-budget-per-state')+1]=budget
                q=subprocess.run(low,capture_output=True,text=True);self.assertEqual(q.returncode,0,q.stderr)
                arm=d.lines(output)[0]['arms'][name];self.assertIn(arm['status'],('INCOMPLETE_BUDGET','COMPLETE'))
                if arm['status']=='INCOMPLETE_BUDGET':self.assertIsNone(arm['selectors'])
            output.unlink(missing_ok=True);limited=argv[:];limited[limited.index('--state-time-limit-s')+1]='0'
            q=subprocess.run(limited,capture_output=True,text=True);self.assertNotEqual(q.returncode,0)
    def test_no_default_and_report_read_only(self):
        with redirect_stdout(io.StringIO()):self.assertEqual(d.main([]),0)
        with patch.object(d,'prepared',return_value={}),patch.object(d,'generate_report') as report,patch.object(d.subprocess,'run',side_effect=AssertionError('report launched solver')):
            with redirect_stdout(io.StringIO()):
                pass
        self.assertEqual(d.MAX_MISSES,25000000)
if __name__=='__main__':unittest.main()
