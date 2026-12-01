"""Deterministic Experiment A validation and failure/resume tests; tiny fixtures only."""
import copy
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import run_initializer_experiment_A as experiment

EXE=ROOT/'build'/('ssp_initializer.exe' if sys.platform=='win32' else 'ssp_initializer')


class SelectionTests(unittest.TestCase):
    def test_frozen_selection(self):
        content,rows=experiment.selection()
        self.assertEqual(len(rows),48)
        self.assertEqual(content,(experiment.V1/'selection.csv').read_bytes())
        self.assertEqual(hashlib.sha256(content).hexdigest(),'619e1fd366aa39f1ce4af88b3a92e52148a451b911febfa7f90a318ab51add8d')

    def test_duplicate_missing_selection(self):
        content=(experiment.V1/'selection.csv').read_bytes()
        manifest=(experiment.V1/'manifest.json').read_bytes()
        rows=content.splitlines(keepends=True)
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder,patch.object(experiment,'V1',Path(folder)):
            (Path(folder)/'manifest.json').write_bytes(manifest)
            for invalid in (b''.join(rows[:-1]),b''.join(rows+[rows[1]])):
                (Path(folder)/'selection.csv').write_bytes(invalid)
                with self.assertRaises(ValueError): experiment.selection()


@unittest.skipUnless(EXE.exists(),'build initializer first')
class ExperimentTests(unittest.TestCase):
    def setUp(self):
        self.row=dict(instance_id='tiny',family='tiny',n_jobs='4',n_tools='3',capacity='2',normalized_path='tests/fixtures/repeated_tools.ssp')

    def output(self,method,extra=()):
        args=[str(EXE),'--instance',self.row['normalized_path'],'--method',method,*extra]
        return json.loads(subprocess.check_output(args,cwd=ROOT,text=True))

    def test_all_variants_and_ablation_validation(self):
        base=self.output('baseline')
        for core in ('dijkstra','astar'):
            full=self.output(core+'_full'); experiment.validate(full,self.row,core+'_full',baseline=base)
            for suffix in ('no_anytime','goal_only'):
                method=core+'_'+suffix; o=self.output(method)
                experiment.validate(o,self.row,method,baseline=base,full=full)
                bad=copy.deepcopy(o); bad['pop_digest']='0'*16
                with self.assertRaises(experiment.CorrectnessError): experiment.validate(bad,self.row,method,full=full)
        for kind,flag,value in [('count','--target-completions','0'),('time','--target-search-ms','0.000000001')]:
            method='ms_'+kind+'_dijkstra'; o=self.output(method,[flag,value])
            target=(0,None) if kind=='count' else (None,1e-9)
            experiment.validate(o,self.row,method,target)
            if kind=='count': self.assertIsNone(o['method_raw_U']);self.assertTrue(o['used_emergency_fallback'])
            else: self.assertEqual(o['multistart_completions'],1);self.assertGreater(o['time_budget_overrun_ms'],0)

    def test_invalid_outputs_and_cli(self):
        o=self.output('dijkstra_full')
        for key,value in [('returned_permutation',[0,0,1,2]),('method_raw_U',-1),('method','other'),('instance','other'),
                          ('target_completions',3),('pop_digest','bad'),('goal_ktns_calls',-1)]:
            bad=copy.deepcopy(o);bad[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError): experiment.validate(bad,self.row,'dijkstra_full')
        cases=[['--method','ms_count_dijkstra'],['--method','ms_time_astar','--target-completions','1'],
               ['--method','ms_count_astar','--target-completions','-1'],['--method','dijkstra_full','--target-completions','0'],
               ['--method','ms_time_dijkstra','--target-search-ms','nan']]
        for args in cases:
            p=subprocess.run([str(EXE),'--instance',self.row['normalized_path'],*args],cwd=ROOT,capture_output=True,text=True)
            self.assertEqual(p.returncode,4)

    def test_fnv_encoding(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as directory:
            path=Path(directory)/'two.ssp';path.write_text('SSP1\n2 1 1\n1\n1\n')
            o=json.loads(subprocess.check_output([str(EXE),'--instance',str(path),'--method','dijkstra_goal_only','--max-expansions','1','--frontier-cap','1'],text=True))
        data=struct.pack('<I',1)+bytes([1,0])+bytes([1])+struct.pack('<Q',0)+struct.pack('<I',0)
        h=14695981039346656037
        for byte in data: h=((h^byte)*1099511628211)&((1<<64)-1)
        self.assertEqual(o['pop_digest'],f'{h:016x}')

    def test_manifest_and_report_failure_slots(self):
        from initializer_experiment_A_report import write_report
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder,patch.object(experiment,'OUT',Path(folder)):
            out=Path(folder);content=(experiment.V1/'selection.csv').read_bytes()
            manifest=experiment.get_manifest(EXE,content)
            self.assertEqual(experiment.get_manifest(EXE,content),manifest)
            bad=copy.deepcopy(manifest);bad['identity']['settings']['frontier_cap']=1
            experiment.save(out/'manifest.json',bad)
            with self.assertRaisesRegex(ValueError,'manifest provenance'): experiment.get_manifest(EXE,content)
            # Report remains available on failures; skipped dependencies carry no invented quality/time.
            (out/'selection.csv').write_text('instance_id,family,n_jobs,n_tools,capacity,normalized_path\n'+
                                            'tiny,tiny,4,3,2,tests/fixtures/repeated_tools.ssp\n')
            w,_=experiment.run_one(EXE,self.row,'ms_time_dijkstra','sig')
            verification=dict(launched_processes=0,status_counts={'DEPENDENCY_ERROR':1},regression_validated=0,actual_returned_sums={})
            write_report(out,[w],manifest,verification)
            report=(out/'REPORT.md').read_text()
            self.assertIn('DEPENDENCY_ERROR',report);self.assertIn('N/A',report)
            self.assertIn('No cases qualify.',report)

    def test_dependency_timeout_resume_and_regression_stop(self):
        with tempfile.TemporaryDirectory(dir=ROOT/'build') as folder,patch.object(experiment,'OUT',Path(folder)):
            with patch.object(experiment.subprocess,'run',side_effect=AssertionError('dependency must not launch')):
                w,saved=experiment.run_one(EXE,self.row,'ms_time_dijkstra','sig')
                self.assertEqual(w['status'],'DEPENDENCY_ERROR');self.assertFalse(w['executed'])
                self.assertIsNone(w['target_search_ms']);self.assertIsNone(w['target_completions'])
                w2,saved=experiment.run_one(EXE,self.row,'ms_time_dijkstra','sig');self.assertTrue(saved);self.assertEqual(w,w2)
            with patch.object(experiment.subprocess,'run',side_effect=subprocess.TimeoutExpired('fake',120,output=b'partial',stderr=b'diagnostic')):
                timeout,_=experiment.run_one(EXE,self.row,'dijkstra_full','sig')
            self.assertEqual(timeout['status'],'TIMEOUT');self.assertTrue(timeout['executed'])
            with patch.object(experiment.subprocess,'run',side_effect=AssertionError('timeout must not retry')):
                again,saved=experiment.run_one(EXE,self.row,'dijkstra_full','sig');self.assertTrue(saved);self.assertEqual(again,timeout)
            output=self.output('astar_full')
            fake_prior=copy.deepcopy(output);fake_prior['returned_U']+=1
            with patch.object(experiment,'history',return_value=fake_prior),self.assertRaises(experiment.CorrectnessError):
                experiment.run_one(EXE,self.row,'astar_full','sig')
            record=experiment.read_json(Path(folder)/'runs/tiny__astar_full.json')
            self.assertEqual(record['status'],'CORRECTNESS_ERROR')
            # A successful K=0 reference remains a normal, launched control.
            reference=dict(anytime_greedy_completions=0,terminal_greedy_completions=0,search_elapsed_ms=1)
            zero,_=experiment.run_one(EXE,self.row,'ms_count_astar','sig',reference=reference)
            self.assertTrue(zero['executed']);self.assertEqual(zero['status'],'VALID');self.assertEqual(zero['target_completions'],0)
            original=(Path(folder)/'runs/tiny__ms_count_astar.json').read_bytes()
            _,saved=experiment.run_one(EXE,self.row,'ms_count_astar','sig',reference=reference)
            self.assertTrue(saved);self.assertEqual(original,(Path(folder)/'runs/tiny__ms_count_astar.json').read_bytes())
            with self.assertRaisesRegex(ValueError,'provenance mismatch'):
                experiment.run_one(EXE,self.row,'ms_count_astar','other',reference=reference)
            path=Path(folder)/'runs/tiny__ms_count_astar.json';bad=experiment.read_json(path);bad['stdout']='{}';experiment.save(path,bad)
            with self.assertRaisesRegex(ValueError,'corrupt'): experiment.run_one(EXE,self.row,'ms_count_astar','sig',reference=reference)


if __name__=='__main__': unittest.main()
