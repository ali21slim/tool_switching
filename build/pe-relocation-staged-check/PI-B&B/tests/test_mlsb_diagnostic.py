"""Diagnostics-only tiny fixtures, arithmetic/trace validation and command safety."""
from contextlib import redirect_stdout,redirect_stderr
import copy
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import run_mlsb_scoring_disagreement_v1 as d


class DiagnosticsTests(unittest.TestCase):
    def test_cli_and_whole_tree(self):
        solver=d.old.executable('ssp_solver')
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);fixture=root/'tiny.ssp';order=root/'order.txt';trace=root/'trace.jsonl'
            fixture.write_text('SSP1\n5 6 3\n1 1 0 0 0 0\n0 1 1 0 0 0\n0 0 1 1 0 0\n0 0 0 1 1 0\n1 0 0 0 0 1\n')
            order.write_text('0 2 4 1 3\n')
            base=[str(solver),'--instance',str(fixture),'--policy','mlsb','--initial-order-file',str(order),'--time-limit-s','0','--node-limit','0']
            def call(args):return subprocess.run(args,capture_output=True,text=True)
            plain=call(base);self.assertEqual(plain.returncode,0);self.assertFalse(trace.exists())
            observed=call(base+['--diagnose-mlsb-scoring',str(trace)])
            self.assertEqual(observed.returncode,0,observed.stdout+observed.stderr)
            a,b=json.loads(plain.stdout),json.loads(observed.stdout)
            for key in ('status',*d.FIELDS,'initial_objective','initial_order_loaded'):self.assertEqual(a[key],b[key])
            self.assertNotIn('mlsb_scoring_diagnostic',a)
            d.validate_diagnostic(b,trace)
            for policy in ('baseline','tsb','mlsb_linear','mlsb_quadratic','mlsb_balanced'):
                args=[str(solver),'--instance',str(fixture),'--policy',policy,'--diagnose-mlsb-scoring',str(trace)]
                invalid=call(args);self.assertNotEqual(invalid.returncode,0);self.assertIn('requires --policy mlsb',invalid.stdout)
            for extra in (['--diagnose-mlsb-scoring'],['--diagnose-mlsb-scoring','--node-limit','0'],['--diagnose-mlsb-scoring',str(root)],['--diagnose-mlsb-scoring',str(root/'missing'/'trace.jsonl')],['--diagnose-mlsb-scoring=bad']):
                invalid=call(base+extra);self.assertNotEqual(invalid.returncode,0,extra)

    def test_manual_argmins(self):
        cs=[dict(job_id=0,N1=1,N2=3,L1=27,L2=243,B=543,TSB='0'),dict(job_id=1,N1=1,N2=4,L1=4,L2=4,B=404,TSB='0')]
        keys=[d.candidate_keys(c,10) for c in cs]
        self.assertEqual([cs[min(range(2),key=lambda k:keys[k][p])]['job_id'] for p in range(4)],[0,1,1,1])
        empty=dict(job_id=1,N1=0,N2=0,L1=0,L2=0,B=0,TSB='0')
        self.assertEqual(d.candidate_keys(empty,1)[3][0],0)
        bad=dict(cs[0],B=0)
        with self.assertRaises(ValueError):d.candidate_keys(bad,10)

    def test_safe_commands_and_resume(self):
        with redirect_stdout(io.StringIO()):self.assertEqual(d.main([]),0)
        with redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):d.main(['all'])
        import ast
        functions={n.name:n for n in ast.parse(Path(d.__file__).read_text()).body if isinstance(n,ast.FunctionDef)}
        def reachable(name,seen=None):
            seen=set() if seen is None else seen
            if name not in functions or name in seen:return seen
            seen.add(name)
            for n in ast.walk(functions[name]):
                if isinstance(n,ast.Call) and isinstance(n.func,ast.Name):reachable(n.func.id,seen)
            return seen
        self.assertNotIn('run',reachable('prepare'));self.assertNotIn('run',reachable('report'))
        for name in reachable('report'):
            for n in ast.walk(functions[name]):
                self.assertFalse(isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and isinstance(n.func.value,ast.Name) and n.func.value.id=='subprocess')
        with patch.object(d,'prepared',return_value={'plan':[{}]*8}),patch.object(d,'status_data',return_value=({'errors':0},[{'status':'VALID'}]*8)),patch.object(d,'save'),patch.object(d.subprocess,'run') as launch,redirect_stdout(io.StringIO()):
            d.run();launch.assert_not_called()

    def test_corruption_fails(self):
        with tempfile.TemporaryDirectory() as directory,patch.object(d,'OUT',Path(directory)):
            (Path(directory)/'runs').mkdir()
            p=dict(instance=dict(instance_id='fixture'))
            path=Path(directory)/'runs/fixture.json'
            d.save(path,dict(payload_sha256='wrong',status='VALID'))
            with self.assertRaises(ValueError):d.load_slot({},p)


if __name__=='__main__':unittest.main()
