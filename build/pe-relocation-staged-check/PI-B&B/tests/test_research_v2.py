"""Frozen grid/runner checks and tiny-fixture integrations; no benchmark campaigns."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import run_initializer_research_v2 as v

EXE=ROOT/'build'/('ssp_initializer.exe' if sys.platform=='win32' else 'ssp_initializer')
SOLVER=ROOT/'build'/('ssp_solver.exe' if sys.platform=='win32' else 'ssp_solver')

class ResearchTests(unittest.TestCase):
    def test_grid_and_selections(self):
        self.assertEqual(len(v.METHODS),56);self.assertEqual(len(set(v.METHODS)),56)
        self.assertEqual(sum(m.startswith('d_') for m in v.METHODS),19)
        self.assertEqual(sum(m.startswith('a_') for m in v.METHODS),19)
        self.assertEqual(sum(m.startswith('p_') for m in v.METHODS),12)
        s=v.selections();self.assertEqual([len(s[k]) for k in ('screen','confirm','bb')],[48,24,21])
        self.assertEqual([len(v.slots(k,s)) for k in ('screen','confirm','bb')],[2688,144,252])

    @unittest.skipUnless(EXE.exists(),'build initializer first')
    def test_modes_deadline_and_validation(self):
        row=dict(instance_id='fixture',family='fixture',n_jobs='4',n_tools='3',capacity='2',normalized_path='tests/fixtures/repeated_tools.ssp')
        for method in ('d_depth_k03','a_width_w16','p_ktns_k03_w16','ms40','ms_corrected_time_astar'):
            args=[str(EXE),'--instance',row['normalized_path'],'--method',method]
            target=1e-9 if method.startswith('ms_corrected') else None
            if target is not None:args+=['--target-search-ms',str(target)]
            o=json.loads(subprocess.check_output(args,cwd=ROOT,text=True));v.validate_initializer(o,row,method,target=target)
            for key,bad in [('returned_permutation',[0,0,1,2]),('total_elapsed_ms',-1),('returned_U',-1)]:
                corrupted=copy.deepcopy(o);corrupted[key]=bad
                with self.assertRaises(ValueError):v.validate_initializer(corrupted,row,method,target=target)
            if target is not None:
                self.assertEqual(o['multistart_completions'],1);self.assertTrue(o['budget_exceeded_while_inflight'])

    @unittest.skipUnless(EXE.exists(),'build initializer first')
    def test_dependency_resume_and_missing_rows(self):
        row=dict(instance_id='fixture',family='fixture',n_jobs='4',n_tools='3',capacity='2',normalized_path='tests/fixtures/repeated_tools.ssp')
        m={'signature':'fixture','winner_lock_sha256':None};executables={'ssp_initializer':EXE,'ssp_solver':SOLVER}
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder,patch.object(v,'OUT',Path(folder)):
            with patch.object(v.subprocess,'run',side_effect=AssertionError('dependency cannot launch')):
                w,_=v.run_initializer('screen',row,'ms_corrected_time_astar','ms_corrected_time_astar',m,executables)
                self.assertEqual(w['status'],'DEPENDENCY_ERROR');self.assertFalse(w['executed'])
                again,saved=v.run_initializer('screen',row,'ms_corrected_time_astar','ms_corrected_time_astar',m,executables)
                self.assertTrue(saved);self.assertEqual(w,again)
            w,saved=v.run_initializer('confirm',row,'ms40','ms40',m,executables)
            self.assertEqual(w['status'],'VALID');self.assertFalse(saved)
            original=v.path_for('confirm',row,'ms40').read_bytes()
            again,saved=v.run_initializer('confirm',row,'ms40','ms40',m,executables)
            self.assertTrue(saved);self.assertEqual(original,v.path_for('confirm',row,'ms40').read_bytes())
            bad_manifest=dict(m,signature='different')
            with self.assertRaises(ValueError):v.run_initializer('confirm',row,'ms40','ms40',bad_manifest,executables)
            bad=copy.deepcopy(w);bad['stdout']='{}';v.save(v.path_for('confirm',row,'ms40'),bad)
            with self.assertRaises(ValueError):v.run_initializer('confirm',row,'ms40','ms40',m,executables)
            rows=v.flattened('screen',{'screen':[row]});self.assertEqual(len(rows),56)
            self.assertEqual(sum(r['status']=='NOT_RUN' for r in rows),55)
            self.assertIsNone(next(r for r in rows if r['status']=='NOT_RUN')['returned_U'])

    @unittest.skipUnless(SOLVER.exists(),'build solver first')
    def test_warm_cli_and_bad_orders(self):
        path='tests/fixtures/repeated_tools.ssp'
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder:
            order=Path(folder)/'initial.txt';order.write_text('0 2 1 3\n')
            for policy in ('baseline','mlsb'):
                args=[str(SOLVER),'--instance',path,'--policy',policy]
                cold=json.loads(subprocess.check_output(args,cwd=ROOT,text=True))
                warm=json.loads(subprocess.check_output(args+['--initial-order-file',str(order)],cwd=ROOT,text=True))
                for key in ('objective','status','search_nodes','search_leaves','bound_prunes','expert_probe_nodes','branch_decisions'):self.assertEqual(cold[key],warm[key])
                self.assertNotIn('initial_order_loaded',cold);self.assertTrue(warm['initial_order_loaded'])
            for text in ('0 0 1 2\n','0 1 2\n','0 1 2 4\n','0 1 2 3\nBAD\n','0 1 x 3\n','0 1 2 3 99999999999999999999999\n'):
                order.write_text(text)
                p=subprocess.run([str(SOLVER),'--instance',path,'--initial-order-file',str(order)],cwd=ROOT,capture_output=True,text=True)
                self.assertEqual(p.returncode,4)

    def test_winner_rule(self):
        sets={'screen':[{'instance_id':str(i)} for i in range(48)]}
        m={'signature':'s','identity':{'selections':{'selection_train.csv':'x'}},'winner_lock_sha256':None}
        def fake(stage,row,method,policy=None):
            cost=10;elapsed=100.0 if method=='astar_full' else 40.0
            if method=='d_combo_k03_w16':cost=8;elapsed=49.0
            if method=='d_depth_k03':cost=7;elapsed=51.0
            return dict(status='VALID',output=dict(returned_U=cost,search_elapsed_ms=elapsed))
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder,patch.object(v,'OUT',Path(folder)),patch.object(v,'wrapper',side_effect=fake):
            lock=v.winner_lock(sets,m)
            self.assertEqual(lock['mapping']['winner_dijkstra'],'d_combo_k03_w16')
            self.assertEqual(lock['speed_threshold_ms'],50)
            again=v.winner_lock(sets,m);self.assertEqual(again,lock)
            bad=copy.deepcopy(lock);bad['mapping']['winner_dijkstra']='changed';v.save(Path(folder)/'winner_lock.json',bad)
            with self.assertRaises(ValueError):v.winner_lock(sets,m)

    def test_partial_report(self):
        from initializer_research_v2_report import write_report
        row=dict(instance_id='fixture',family='fixture',n_jobs='4',n_tools='3',capacity='2',normalized_path='tests/fixtures/repeated_tools.ssp')
        sets={stage:[row] for stage in ('screen','confirm','bb')}
        m=dict(signature='test-only',identity=dict(planned=dict(screen=2688,confirm=144,bb=252),catalog_sha256='test',selections={},compiler='test',os='test',cpu='test',python='test',settings={},binaries={}),preparation=[])
        verification=dict(counts={stage:{state:(56 if stage=='screen' else 6 if stage=='confirm' else 12) if state=='NOT_RUN' else 0 for state in v.STATES} for stage in sets},historical_regression_passed=0,optimal_objectives={},contradictory_optimal_results=[],sources_binaries_history_unchanged=True)
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder,patch.object(v,'OUT',Path(folder)):
            write_report(Path(folder),sets,m,verification,'fixture test interruption')
            self.assertTrue((Path(folder)/'PARTIAL_REPORT.md').exists())
            self.assertFalse((Path(folder)/'REPORT.md').exists())


if __name__=='__main__':unittest.main()
